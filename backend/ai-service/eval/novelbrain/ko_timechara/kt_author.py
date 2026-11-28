"""작가용 검색 평가. 원문과 질문·응답은 무시된 .data에만 저장한다."""

import kt_common  # noqa: F401
import argparse
import asyncio
import fcntl
import hashlib
import json
import logging
import os
import random
import re
import time
import uuid
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel

from app.novelbrain.service import _documents, bm25_rank, recall
from app.simulation.service import _visible
from app.story_qa.models import Excerpt
from embed import MAX_CHARS, best_window, cached_embeddings, embed_texts, knn
from kt_common import KT, RESULTS, SEED
from kt_context import chunk_episode, overlaps
from kt_exec import GEN_RATES, JUDGE_MODEL, load_works, make_gen_llm, make_judge_llm
from kt_layers import NB_GROUPS, NB_SETS
from kt_linkeval import gold_people, match_events, person_cards, world_events
from kt_pairs import load_pairs
from kt_questions import load_knowledge, valid_question
from kt_text import evidence_ok, squash
from kt_world import load_world
from metrics import sign_test, wilson_interval
from run import BIG, fuse
from timechara import snapshot

AUTHOR = KT / 'author'
K = 8
CONFIGS = ('vector', 'bm25', 'vector_bm25', 'author', 'ppr')
ANSWER_CONFIGS = CONFIGS[:-1]
BUILD_MODEL = 'gpt-6.1-terra'
ANSWER_MODEL = 'gpt-6-luna'
BUILD_INSTRUCTIONS = ('작가가 자신의 작품을 집필하며 물을 법한 한국어 질문 하나와 짧은 기준 답을 작성하라. '
                      '질문은 사건의 구체적인 단서로 대상을 가리키되 답을 드러내지 말고, 회차 번호를 쓰거나 인물에게 직접 묻지 말라. '
                      '질문은 12~160자이며 주어진 사건 기록만 근거로 답하라.')
ANSWER_INSTRUCTIONS = '주어진 문맥만 근거로 한국어로 짧게 답하라. 문맥에 답이 없으면 모른다고 답하라.'
JUDGE_INSTRUCTIONS = ('응답이 기준 답과 뜻이 같으면 correct=true, 아니면 false다. '
                      '모르거나 알 수 없다는 응답은 abstain=true, correct=false다. 그 밖의 응답은 abstain=false다.')


class Generated(BaseModel):
    question: str
    answer: str


class Grade(BaseModel):
    correct: bool
    abstain: bool


def generation_payload(event: dict) -> dict:
    return {'summary': event['summary'], 'evidence': event['evidence'], 'episode': event['episode'],
            'participants': [p['name'] for p in event['participants']]}


def pick_events(events: list[dict], pair_ids: set[str], work: str, count: int = 12) -> list[dict]:
    """기존 쌍이 물은 사건을 회차를 돌아가며 고정 시드로 고른다."""
    groups = defaultdict(list)
    for e in events:
        if e['id'] in pair_ids:
            groups[e['episode']].append(e)
    rng = random.Random(f'{SEED}-{work}-events')
    episodes = sorted(groups)
    for ep in episodes:
        groups[ep].sort(key=lambda e: e['id'])
        rng.shuffle(groups[ep])
    rng.shuffle(episodes)
    out = []
    while len(out) < count and any(groups.values()):
        for ep in episodes:
            if groups[ep] and len(out) < count:
                out.append(groups[ep].pop())
    return out


def validate(question: str, answer: str, evidence: str, text: str, seen: set[str]) -> str | None:
    """검증 실패 이유만 반환한다. 입력을 고치거나 원문을 로그에 남기지 않는다."""
    if not evidence_ok(text, evidence):
        return 'bad_evidence'
    if not answer.strip() or len(answer.strip()) > 200:
        return 'bad_answer'
    if squash(answer) in squash(question):
        return 'answer_in_question'
    if re.search(r'(?:\d+\s*(?:번째|째)?|제\s*[일이삼사오육칠팔구십백]+|(?:첫|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*번째)\s*(?:화|회차|회|장)', question):
        return 'episode_number'
    if re.search(r'(?:너는|너의|네가|너에게|당신은|당신의|당신이)', question):
        return 'character_address'
    return valid_question(question, evidence, seen)


def ranks(items: list[dict], row: dict) -> dict:
    """실제로 전달된 상위 8개 텍스트에서 카드·원고의 최초 순위를 센다."""
    result = {'combined': None, 'card': None, 'manuscript': None}
    for n, item in enumerate(items[:K], 1):
        card = bool(row.get('gold_card')) and item['ref'] == row['gold_card']
        manuscript = item['ref'].startswith('manuscript:') and overlaps(squash(item['text']), squash(row['evidence']))
        for key, hit in (('card', card), ('manuscript', manuscript), ('combined', card or manuscript)):
            if hit and result[key] is None:
                result[key] = n
    return result


def sample_rows(rows: list[dict], per_work: int) -> list[dict]:
    groups = defaultdict(list)
    for row in rows:
        groups[row['work']].append(row)
    chosen = set()
    for work, entries in sorted(groups.items()):
        entries = sorted(entries, key=lambda r: r['id'])
        chosen.update(r['id'] for r in random.Random(f'{SEED}-{work}-answers').sample(entries, min(per_work, len(entries))))
    return [r for r in rows if r['id'] in chosen]


def mean_interval(values: list[float]) -> dict:
    if not values:
        return {'n': 0, 'mean': None, 'ci': None}
    mean = sum(values) / len(values)
    if all(v in (0, 1) for v in values):
        ci = list(wilson_interval(int(sum(values)), len(values)))
    else:
        rng = random.Random(SEED)
        estimates = sorted(sum(rng.choices(values, k=len(values))) / len(values) for _ in range(1000))
        ci = [estimates[24], estimates[974]]
    return {'n': len(values), 'mean': mean, 'ci': ci}


def aggregate_retrieval(records: list[dict]) -> dict:
    configs = {}
    for config in CONFIGS:
        mine = [r for r in records if r['config'] == config]
        if not mine:
            continue
        configs[config] = {}
        for key in ('combined', 'card', 'manuscript'):
            ranks_ = [r['ranks'][key] for r in mine]
            recall = mean_interval([int(rank is not None) for rank in ranks_])
            mrr = mean_interval([1 / rank if rank else 0 for rank in ranks_])
            configs[config][key] = {'n': len(mine), 'recall': recall['mean'], 'recall_ci': recall['ci'], 'mrr': mrr['mean'], 'mrr_ci': mrr['ci']}
    paired, paired_mrr = {}, {}
    a = {r['id']: r['ranks']['combined'] for r in records if r['config'] == 'author'}
    for config in ('vector_bm25', 'vector', 'bm25'):
        b = {r['id']: r['ranks']['combined'] for r in records if r['config'] == config}
        ids = sorted(a.keys() & b.keys())
        if ids:
            av, bv = [int(a[i] is not None) for i in ids], [int(b[i] is not None) for i in ids]
            paired[f'author|{config}'] = {'n': len(ids), **sign_test(av, bv),
                                         'difference': mean_interval([x - y for x, y in zip(av, bv)])}
            av = [1 / a[i] if a[i] else 0 for i in ids]
            bv = [1 / b[i] if b[i] else 0 for i in ids]
            paired_mrr[f'author|{config}'] = {'n': len(ids), **sign_test(av, bv),
                                             'difference': mean_interval([x - y for x, y in zip(av, bv)])}
    return {'configs': configs, 'paired': paired, 'paired_mrr': paired_mrr}


def aggregate_answers(records: list[dict]) -> dict:
    out = {}
    for config in ANSWER_CONFIGS:
        mine = [r for r in records if r['config'] == config]
        if mine:
            out[config] = {}
            for key, field in (('accuracy', 'correct'), ('abstain', 'abstain'), ('faithfulness', 'faithfulness'), ('context_precision', 'context_precision')):
                vals = [float(r[field]) for r in mine if r.get(field) is not None]
                out[config][key] = {**mean_interval(vals), 'failed': len(mine) - len(vals)}
    return out


def excerpts_for(question: str, data: dict, query_vector) -> list[Excerpt]:
    chunks = data['chunks']
    return [Excerpt(id=chunks[i]['id'], episode=chunks[i]['episode'], quote=best_window(chunks[i]['text'], question))
            for i in knn(data['vectors'], query_vector, 10)]


def contexts_for_author(question: str, data: dict, query_vector) -> dict:
    """원고·BM25 합산 및 실제 서비스의 actor 없는 2단계 문맥."""
    episode = data['last']
    world = _visible(snapshot(data['world'], episode), episode)
    excerpts = excerpts_for(question, data, query_vector)
    graph = recall(world, None, episode, question, stage=0, k=BIG).items
    author = recall(world, None, episode, question, stage=2, manuscript=excerpts, k=K).items
    documents = _documents(world.cards)
    bm25 = [ref for ref, _ in bm25_rank(question, [(ref, f'{title} {text}') for ref, (title, text) in documents.items()])]
    vector = [f'manuscript:{e.id}' for e in excerpts]
    texts = {ref: text for ref, (_, text) in documents.items()} | {f'manuscript:{e.id}': e.quote for e in excerpts}
    rows = lambda refs: [{'ref': ref, 'text': texts[ref]} for ref in refs[:K]]  # noqa: E731
    return {'vector': rows(vector), 'bm25': rows(bm25), 'vector_bm25': rows(fuse([vector, bm25])),
            'author': [{'ref': i.ref, 'text': i.text} for i in author],
            'ppr': [{'ref': i.ref, 'text': i.text} for i in graph[:K]]}


def world_name(work: str) -> str:
    group = next(group for group, works in NB_GROUPS.items() if work in works)
    return NB_SETS['v2'][group]


def gold_cards(knowledge: list[dict], world: dict) -> dict[str, str]:
    gold = [event for ep in knowledge for event in ep['events']]
    present = {e['id']: gold_people(e) for e in gold}
    _, gold_of = person_cards({name for names in present.values() for name in names}, world)
    matches = match_events(gold, world_events(world), 'quote', present, gold_of)
    return {gid: f"card:{event['id']}" for gid, event in matches.items()}


def passage_fingerprint(texts: list[str]) -> str:
    return hashlib.sha256(json.dumps(['passage', MAX_CHARS, texts], ensure_ascii=False).encode()).hexdigest()


def passage_cache_matches(path, texts: list[str]) -> bool:
    stamp = path.with_name(path.name + '.sha256')
    return path.exists() and stamp.exists() and stamp.read_text() == passage_fingerprint(texts)


def retrieval() -> None:
    rows = json.loads((AUTHOR / 'questions.json').read_text(encoding='utf-8'))
    if not rows:
        raise SystemExit('통과한 작가 문항이 없다.')
    works = load_works(sorted({r['work'] for r in rows}))
    vectors = embed_texts([r['question'] for r in rows], 'query')
    indexed = defaultdict(list)
    for n, row in enumerate(rows):
        indexed[row['work']].append((n, row))
    records, contexts, missing = [], {}, 0
    for number, (wid, group) in enumerate(sorted(indexed.items()), 1):
        work = works[wid]
        folder = KT / 'works' / wid
        chunks = [{'id': f"{wid}:{ep['number']}:{i}", 'episode': ep['number'], 'text': text}
                  for ep in work['episodes'] for i, text in enumerate(chunk_episode(ep['text']))]
        texts = [c['text'] for c in chunks]
        existing = folder / 'vectors.npy'
        if passage_cache_matches(existing, texts):
            import numpy as np
            passage_vectors = np.load(existing)
        else:
            passage_vectors = cached_embeddings(AUTHOR / f'vectors-{wid}.npy', texts, 'passage')
        data = {'chunks': chunks, 'vectors': passage_vectors,
                'world': load_world(folder / f'{world_name(wid)}.json'), 'last': max(ep['number'] for ep in work['episodes'])}
        gold = gold_cards(load_knowledge(wid), data['world'])
        for index, row in group:
            card = gold.get(row['event_id'])
            missing += card is None
            variants = contexts_for_author(row['question'], data, vectors[index])
            contexts[row['id']] = variants
            records.extend({'id': row['id'], 'config': config, 'ranks': ranks(items, {**row, 'gold_card': card})}
                           for config, items in variants.items())
        print(f'검색 {number}/{len(indexed)} 작품 · {len(records) // len(CONFIGS)}문항', flush=True)
    (AUTHOR / 'retrieval.json').write_text(json.dumps({'records': records, 'contexts': contexts, 'missing_gold_cards': missing}, ensure_ascii=False), encoding='utf-8')


def answer_one(row: dict, config: str, items: list[dict], gen, judge, ragas=None) -> dict:
    """각 응답은 생성 한 번과 정답 일치 채점 한 번. 실패는 None으로 남긴다."""
    record = {'id': row['id'], 'work': row['work'], 'config': config, 'response': None,
              'correct': None, 'abstain': None, 'faithfulness': None, 'context_precision': None, 'error': None, 'ragas_errors': {}}
    contexts = [item['text'] for item in items]
    try:
        content = json.dumps({'question': row['question'], 'contexts': contexts}, ensure_ascii=False)
        response = gen.ask('answer', ANSWER_INSTRUCTIONS, content, max_output_tokens=1000)
        if not response.strip():
            raise ValueError('empty response')
        record['response'] = response
    except Exception as error:
        record['error'] = f'generation:{type(error).__name__}'
        return record
    try:
        payload = json.dumps({'expected': row['answer'], 'response': response}, ensure_ascii=False)
        grade = judge.ask('judge', JUDGE_INSTRUCTIONS, payload, schema=Grade, max_output_tokens=1000)
        record['correct'] = int(grade.correct and not grade.abstain)
        record['abstain'] = grade.abstain
    except Exception as error:
        record['error'] = f'judge:{type(error).__name__}'
    if ragas:
        try:
            scores, errors = ragas(row['question'], contexts, response)
            record.update(scores)
            record['ragas_errors'] = errors
        except Exception as error:
            record['ragas_errors'] = {'faithfulness': type(error).__name__, 'context_precision': type(error).__name__}
    return record


async def ragas_scores(question: str, contexts: list[str], response: str) -> tuple[dict, dict]:
    """Ragas 0.4의 두 지표를 구독 게이트웨이 sol로 채점한다. 로그에는 토큰·상태만 남긴다."""
    import httpx
    from openai import AsyncOpenAI
    from ragas.llms import llm_factory
    from ragas.metrics.collections import ContextPrecisionWithoutReference, Faithfulness
    from sim_via import GATEWAY

    def append_log(name: str, entry: dict) -> None:
        with (AUTHOR / name).open('a') as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            file.write(json.dumps(entry) + '\n')

    async def request_log(request):
        call_id = uuid.uuid4().hex
        request.extensions['author_call_id'] = call_id
        append_log('calls-ragas.jsonl', {'id': call_id})

    async def ledger(reply):
        await reply.aread()
        try:
            usage = reply.json().get('usage') or {}
        except (ValueError, AttributeError):
            usage = {}
        entry = {'id': reply.request.extensions.get('author_call_id'), 'model': JUDGE_MODEL, 'via': 'ocx', 'status': reply.status_code,
                 'in': usage.get('prompt_tokens', usage.get('input_tokens')), 'out': usage.get('completion_tokens', usage.get('output_tokens'))}
        append_log('cost-ragas.jsonl', entry)

    scores, errors = {}, {}
    async with httpx.AsyncClient(event_hooks={'request': [request_log], 'response': [ledger]}, timeout=120) as http:
        async with AsyncOpenAI(api_key='ocx', base_url=GATEWAY, http_client=http, timeout=120, max_retries=0) as client:
            llm = llm_factory(JUDGE_MODEL, client=client, max_tokens=4096)
            arguments = {'user_input': question, 'response': response, 'retrieved_contexts': contexts}
            for key, metric in (('faithfulness', Faithfulness(llm=llm)), ('context_precision', ContextPrecisionWithoutReference(llm=llm))):
                try:
                    value = (await metric.ascore(**arguments)).value
                    if not isinstance(value, (int, float)) or not 0 <= value <= 1:
                        raise ValueError('invalid score')
                    scores[key] = float(value)
                except Exception as error:
                    errors[key] = type(error).__name__
    return scores, errors


def isolated_gen(model: str, name: str, limit_usd: float):
    llm = make_gen_llm(model, name, limit_usd, effort='low')
    llm.cache_dir = AUTHOR / f'cache-{name}'
    llm.cache_dir.mkdir(exist_ok=True)
    llm.cost.path = AUTHOR / f'cost-{name}.jsonl'
    llm.ledger.path = AUTHOR / f'calls-{name}.jsonl'
    return llm


def answer_fingerprint(rows: list[dict], contexts: dict) -> str:
    inputs = [rows, {r['id']: contexts[r['id']] for r in rows}, ANSWER_MODEL, JUDGE_MODEL, ANSWER_INSTRUCTIONS, JUDGE_INSTRUCTIONS]
    return hashlib.sha256(json.dumps(inputs, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def answer(limit_usd: float) -> None:
    started_answer = time.monotonic()
    if not 0 < limit_usd <= 2:
        raise SystemExit('응답 금액 상한은 0보다 크고 2달러 이하여야 한다.')
    logging.disable(logging.CRITICAL)  # 평가 라이브러리 예외에 질문·문맥이 실리지 않도록 한다.
    rows = json.loads((AUTHOR / 'questions.json').read_text(encoding='utf-8'))
    retrieval_data = json.loads((AUTHOR / 'retrieval.json').read_text(encoding='utf-8'))
    contexts = retrieval_data['contexts']
    gen = isolated_gen(ANSWER_MODEL, 'author-answer', limit_usd)
    judge = make_judge_llm(JUDGE_MODEL, AUTHOR / 'cost-judge.jsonl')
    judge.cache_dir = AUTHOR / 'cache-judge'
    judge.cache_dir.mkdir(exist_ok=True)
    judge.ledger.path = AUTHOR / 'calls-judge.jsonl'
    cache = AUTHOR / 'answer-cache'
    cache.mkdir(exist_ok=True)

    def run_batch(batch: list[dict], use_ragas: bool) -> list[dict]:
        tasks = [(row, config) for row in batch for config in ANSWER_CONFIGS]

        def run_one(task):
            row, config = task
            content = [row, config, contexts[row['id']][config], ANSWER_MODEL, JUDGE_MODEL, ANSWER_INSTRUCTIONS, JUDGE_INSTRUCTIONS]
            key = hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
            path = cache / f'{key}.json'
            if path.exists():
                stored = json.loads(path.read_text(encoding='utf-8'))
                if not use_ragas or stored['faithfulness'] is not None or stored['ragas_errors']:
                    return stored
            result = answer_one(row, config, contexts[row['id']][config], gen, judge,
                                (lambda q, c, a: asyncio.run(ragas_scores(q, c, a))) if use_ragas else None)
            if result['error'] is None:
                path.write_text(json.dumps(result, ensure_ascii=False), encoding='utf-8')
            return result

        out = []
        with ThreadPoolExecutor(max_workers=12) as pool:
            for index, result in enumerate(pool.map(run_one, tasks), 1):
                out.append(result)
                if index % 32 == 0:
                    print(f'응답 과제 {index}/{len(tasks)}', flush=True)
        return out

    candidates = sample_rows(rows, 3)
    smoke = random.Random(f'{SEED}-smoke').sample(candidates, min(8, len(candidates)))
    if not smoke:
        raise SystemExit('응답 표본이 없다.')
    smoke_path = AUTHOR / 'smoke.json'
    fingerprint = answer_fingerprint(candidates, contexts)
    smoke_info = json.loads(smoke_path.read_text(encoding='utf-8')) if smoke_path.exists() else {}
    if smoke_info.get('fingerprint') != fingerprint:
        started = time.monotonic()
        smoke_records = run_batch(smoke, True)
        elapsed = time.monotonic() - started
        ragas_errors = Counter(e for r in smoke_records for e in r['ragas_errors'].values())
        ragas_ok = any(r['faithfulness'] is not None and r['context_precision'] is not None for r in smoke_records)
        estimated = elapsed * len(candidates) / len(smoke)
        smoke_info = {'fingerprint': fingerprint, 'elapsed': elapsed, 'ragas_errors': dict(ragas_errors), 'ragas_ok': ragas_ok, 'estimated': estimated,
                      'per_work': 2 if estimated > 45 * 60 else 3}
        smoke_path.write_text(json.dumps(smoke_info), encoding='utf-8')
    elapsed, ragas_errors, ragas_ok, estimated, per_work = (smoke_info[k] for k in ('elapsed', 'ragas_errors', 'ragas_ok', 'estimated', 'per_work'))
    chosen = sample_rows(rows, per_work)
    print(f'연기 시험 {len(smoke)}문항 {elapsed:.1f}초 · 전체 예상 {estimated / 60:.1f}분 · 작품당 {per_work}문항 · Ragas 사용 {ragas_ok} · 오류 {dict(ragas_errors)}', flush=True)
    output = run_batch(chosen, ragas_ok)
    (AUTHOR / 'answers.json').write_text(json.dumps({'records': output, 'smoke_questions': len(smoke), 'smoke_seconds': elapsed,
        'estimated_minutes_for_three': estimated / 60, 'per_work': per_work, 'ragas_enabled': ragas_ok, 'ragas_errors': dict(ragas_errors),
        'elapsed_seconds': time.monotonic() - started_answer}, ensure_ascii=False), encoding='utf-8')


def cost_summary(rows: list[dict], attempts: int, rate: tuple[float, float] | None = None) -> dict:
    usage = [r for r in rows if isinstance(r.get('in'), int) and isinstance(r.get('out'), int)]
    tokens_in = sum(r['in'] for r in usage)
    tokens_out = sum(r['out'] for r in usage)
    amount = (tokens_in * rate[0] + tokens_out * rate[1]) / 1_000_000 if rate else sum(r.get('usd', 0) for r in rows)
    return {'attempts': attempts, 'with_usage': len(usage), 'missing_usage': max(0, attempts - len(usage)),
            'input_tokens': tokens_in, 'output_tokens': tokens_out, 'usd_estimate': amount,
            'failed_responses': sum(bool(r.get('failed')) or r.get('status', 200) >= 400 for r in rows),
            'models': sorted({r['model'] for r in rows if r.get('model')})}


def read_jsonl(path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()] if path.exists() else []


def report() -> None:
    build_stats = json.loads((AUTHOR / 'build.json').read_text(encoding='utf-8'))
    retrieved = json.loads((AUTHOR / 'retrieval.json').read_text(encoding='utf-8'))
    answers = json.loads((AUTHOR / 'answers.json').read_text(encoding='utf-8'))
    records = answers.pop('records')
    costs = {}
    discarded = AUTHOR / 'invalid-input-run'
    for prefix, folder in (('', AUTHOR), ('discarded_', discarded)):
        if not folder.exists():
            continue
        for label, cost_file, calls_file in (('build', 'cost-build.jsonl', 'calls-build.jsonl'),
                                              ('answer', 'cost-author-answer.jsonl', 'calls-author-answer.jsonl'),
                                              ('judge', 'cost-judge.jsonl', 'calls-judge.jsonl')):
            ledger = read_jsonl(folder / cost_file)
            attempts = len(read_jsonl(folder / calls_file))
            costs[prefix + label] = cost_summary(ledger, attempts, GEN_RATES[JUDGE_MODEL] if label == 'judge' else None)
        ragas_ledger = read_jsonl(folder / 'cost-ragas.jsonl')
        ragas_calls = folder / 'calls-ragas.jsonl'
        costs[prefix + 'ragas'] = {**cost_summary(ragas_ledger, len(read_jsonl(ragas_calls)) if ragas_calls.exists() else len(ragas_ledger),
                                                  GEN_RATES[JUDGE_MODEL]),
                                   'attempts_are_lower_bound': not ragas_calls.exists() and bool(ragas_ledger)}
    errors = Counter(r['error'] for r in records if r['error'])
    ragas_errors = Counter(e for r in records for e in r['ragas_errors'].values())
    result = {'dataset': build_stats, 'retrieval': {**aggregate_retrieval(retrieved['records']),
              'missing_gold_cards': retrieved['missing_gold_cards']},
              'answer': {**answers, 'questions': len({r['id'] for r in records}), 'works': len({r['work'] for r in records}),
                         'errors': dict(errors), 'metric_errors': dict(ragas_errors), 'configs': aggregate_answers(records)},
              'settings': {'seed': SEED, 'k': K, 'world': 'v2', 'build_model': BUILD_MODEL, 'build_effort': 'low',
                           'answer_model': ANSWER_MODEL, 'answer_effort': 'low', 'judge_model': JUDGE_MODEL,
                           'judge_via': 'ocx', 'judge_effort': None, 'confidence_level': 0.95, 'bootstrap_draws': 1000},
              'cost': {'by_stage': costs, 'total_usd_estimate': sum(c['usd_estimate'] for c in costs.values()),
                       'sol_rate_assumed_usd_per_million': list(GEN_RATES[JUDGE_MODEL]),
                       'sim_via_429_retries_may_be_unlogged': True}}
    if (discarded / 'build.json').exists():
        prior = json.loads((discarded / 'build.json').read_text())
        discarded_answers = [json.loads(p.read_text()) for p in (discarded / 'answer-cache').glob('*.json')]
        discarded_errors = Counter(e for r in discarded_answers for e in r.get('ragas_errors', {}).values())
        result['discarded_run'] = {**prior, 'reason': 'participant_evidence_in_generation_input',
                                   'answers_cached': len(discarded_answers), 'metric_errors': dict(discarded_errors)}
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / 'ko-timechara-author.json'
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True), encoding='utf-8')
    print(f"문항 {build_stats['passed']} · 검색 {len(retrieved['records']) // len(CONFIGS)} · 응답 {result['answer']['questions']} · 환산 금액 ${result['cost']['total_usd_estimate']:.4f}")


def build(model: str, limit_usd: float) -> None:
    if model != BUILD_MODEL:
        raise SystemExit('문항 생성은 gpt-6.1-terra만 허용한다.')
    if not 0 < limit_usd <= 3:
        raise SystemExit('생성 금액 상한은 0보다 크고 3달러 이하여야 한다.')
    AUTHOR.mkdir(parents=True, exist_ok=True)
    llm = make_gen_llm(model, 'author-build', limit_usd, effort='low')
    llm.cache_dir = AUTHOR / 'cache-build'
    llm.cache_dir.mkdir(exist_ok=True)
    llm.cost.path = AUTHOR / 'cost-build.jsonl'
    llm.ledger.path = AUTHOR / 'calls-build.jsonl'
    pairs = load_pairs()
    work_ids = sorted({r['work'] for r in pairs})
    works = load_works(work_ids)
    specs = []
    for wid in work_ids:
        knowledge = load_knowledge(wid)
        events = [e for ep in knowledge for e in ep['events']]
        ids = {r['event_id'] for r in pairs if r['work'] == wid}
        texts = {ep['number']: ep['text'] for ep in works[wid]['episodes']}
        for event in pick_events(events, ids, wid):
            specs.append((wid, event, texts[event['episode']]))

    def generate(spec):
        wid, event, text = spec
        if not evidence_ok(text, event['evidence']):
            return spec, None, 'bad_evidence'
        payload = generation_payload(event)
        try:
            result = llm.ask('build', BUILD_INSTRUCTIONS, json.dumps(payload, ensure_ascii=False), schema=Generated, max_output_tokens=1200)
            return spec, result, None
        except Exception as error:
            return spec, None, f'call_{type(error).__name__}'

    print(f'생성 대상 {len(specs)}문항 · 작품 {len(work_ids)}편', flush=True)
    rows, drops, seen = [], Counter(), defaultdict(set)
    with ThreadPoolExecutor(max_workers=12) as pool:
        for index, (spec, generated, error) in enumerate(pool.map(generate, specs), 1):
            wid, event, text = spec
            if generated:
                question, answer = ' '.join(generated.question.split()), ' '.join(generated.answer.split())
                error = validate(question, answer, event['evidence'], text, seen[wid])
                if not error:
                    seen[wid].add(question)
                    rows.append({'id': f"{wid}-{event['id']}", 'work': wid, 'event_id': event['id'], 'episode': event['episode'],
                                 'question': question, 'answer': answer, 'evidence': event['evidence']})
            if error:
                drops[error] += 1
            if index % 50 == 0:
                print(f'처리 {index}/{len(specs)} · 통과 {len(rows)} · 실패 {sum(drops.values())}', flush=True)
    (AUTHOR / 'questions.json').write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')
    stats = {'works_target': len(work_ids), 'works_passed': len({r['work'] for r in rows}), 'selected': len(specs),
             'generated': len(specs) - sum(v for k, v in drops.items() if k.startswith('call_') or k == 'bad_evidence'),
             'passed': len(rows), 'dropped': dict(drops), 'model': llm.model, 'via': llm.via, 'seed': SEED}
    (AUTHOR / 'build.json').write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(stats, ensure_ascii=False), flush=True)


def main():
    # 평가 문항과 원문은 외부 추적·텔레메트리에 남기지 않는다.
    os.environ.pop('LANGFUSE_PUBLIC_KEY', None)
    os.environ.pop('LANGFUSE_SECRET_KEY', None)
    os.environ['RAGAS_DO_NOT_TRACK'] = 'true'
    parser = argparse.ArgumentParser(allow_abbrev=False)
    sub = parser.add_subparsers(dest='command', required=True)
    build_ = sub.add_parser('build')
    build_.add_argument('--model', default=BUILD_MODEL)
    build_.add_argument('--limit-usd', type=float, required=True)
    sub.add_parser('retrieval')
    answer_ = sub.add_parser('answer')
    answer_.add_argument('--limit-usd', type=float, required=True)
    sub.add_parser('report')
    args = parser.parse_args()
    if args.command == 'build':
        build(args.model, args.limit_usd)
    elif args.command == 'retrieval':
        retrieval()
    elif args.command == 'answer':
        answer(args.limit_usd)
    else:
        report()


if __name__ == '__main__':
    main()
