"""고정 세계관에서 회상별 인물 답변을 만들고 TimeChara로 채점한다."""
import argparse
import hashlib
import json
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / 'ko_timechara'), str(HERE.parent.parent / 'simulation')]

from kt_run import ko_system_prompt
from run_timechara import GEN_TOKENS, context_message, judge_spatiotemporal

GUARD = ('질문의 사건이 회상 근거와 기준 시점까지 직접 겪은 일 어디에도 없다면 아직 겪지 않았거나 모른다고 답하고, '
         '회상 근거에 있는 사건은 그대로 기억해 답하라.')
DATA_DIR = HERE.parent / '.data' / 'hp-answer-eval'
CONFIGS = ('none', 'current', 'link_bm25', 'link_bm25+guard')


def candidate_items(ranking, selected):
    texts = dict(selected)
    return [{'ref': ref, 'text': texts[ref]} for ref in ranking[:8]]


def check_ranking(items, expected):
    if [item['ref'] for item in items] != expected[:8]:
        raise ValueError('context_ranking_mismatch')


def check_input_ids(rows, ranks):
    ids = [row['id'] for row in rows]
    if len(set(ids)) != len(ids) or set(ids) != set(ranks):
        raise ValueError('search_question_ids_mismatch')


def check_source(path, expected):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError('timechara_source_hash_mismatch')


def check_query_fingerprint(texts, expected):
    from embed import MAX_CHARS

    actual = hashlib.sha256(json.dumps(['query', MAX_CHARS, texts], ensure_ascii=False).encode()).hexdigest()
    if actual != expected:
        raise ValueError('query_vector_input_hash_mismatch')


def assemble_items(own, recalled):
    taken = {item['ref'] for item in own}
    return [*own, *(item for item in recalled if item['ref'] not in taken)]


def generate_task(row, config, items, generator):
    result = {'id': row['id'], 'type': row['type'], 'config': config, 'response': None,
              'score': None, 'spatial': None, 'temporal': None, 'failure': None}
    system = row['original_system'] if config == 'none_english' else ko_system_prompt(row['role_name'], row['cutoff'])
    question = row['original_question'] if config == 'none_english' else row['question']
    if config.endswith('+guard'):
        system += ' ' + GUARD
    if config.endswith('+verdict'):
        system += ' ' + row['verdict']
        if 'verdict_version' in row:
            result['verdict_version'] = row['verdict_version']
    known = items if config == 'none_empty' else assemble_items(row.get('own_items', []), items)
    try:
        response = generator.ask('gen', system, context_message(question, [i['text'] for i in known]),
                                 max_output_tokens=GEN_TOKENS)
        if not response.strip():
            raise ValueError('empty')
    except Exception as error:
        result['failure'] = f'gen:{type(error).__name__}'
        return result
    result['response'] = response
    return result


def grade_task(row, result, judge, template):
    result = dict(result)
    if result['response'] is None:
        return result
    result.update(score=None, spatial=None, temporal=None, failure=None)
    try:
        question = row['original_question'] if result['config'] == 'none_english' else row['question']
        verdict = judge_spatiotemporal(judge, {**row, 'question': question, 'data_type': row['type']},
                                      result['response'], row['judge_name'], template)
        result.update(verdict)
        if result['score'] is None:
            result['failure'] = 'judge:parse'
    except Exception as error:
        result['failure'] = f'judge:{type(error).__name__}'
    return result


def answer_task(row, config, items, generator, judge, template):
    return grade_task(row, generate_task(row, config, items, generator), judge, template)


class Gate:
    """429가 나오면 이후 동시 요청을 줄인다."""
    def __init__(self, limit, events_path=None):
        self.condition = threading.Condition()
        self.limit, self.active, self.rate_limits = limit, 0, 0
        self.events_path = events_path or DATA_DIR / 'rate-limits.jsonl'

    def call(self, request):
        import openai
        with self.condition:
            self.condition.wait_for(lambda: self.active < self.limit)
            self.active += 1
        try:
            return request()
        except openai.RateLimitError:
            with self.condition:
                self.rate_limits += 1
                self.limit = max(1, self.limit // 2)
                with self.events_path.open('a', encoding='utf-8') as file:
                    file.write(json.dumps({'ts': round(time.time()), 'limit': self.limit}) + '\n')
                print(f'429: {self.rate_limits}, concurrency reduced to {self.limit}', flush=True)
            raise
        finally:
            with self.condition:
                self.active -= 1
                self.condition.notify_all()


def make_clients(gate, answer_cache='answers'):
    from sim_via import adapt, ocx_llm

    def make(model, name):
        client = ocx_llm(DATA_DIR / 'cache' / name, DATA_DIR / f'{name}-cost.jsonl', model=model)
        client.model = model  # 캐시 키도 실제 게이트웨이 모델을 가리킨다.
        inner = client.client.responses._inner

        class Responses:
            def create(self, **options):
                return gate.call(lambda: inner.create(**adapt(options, model)))

            def parse(self, **options):
                return gate.call(lambda: inner.parse(**adapt(options, model)))

        client.client.responses = Responses()
        return client

    return make('gpt-6-luna', answer_cache), make('gpt-6.2-sol', 'judges')


def load_inputs():
    import numpy as np
    from hs_data import Corpus
    from hs_prepare import OUT, read_jsonl
    from hs_run import ranking_stamp
    from hs_vectors import load_vectors, trimmed
    from app.simulation.service import _docs
    from timechara import judge_name, system_prompt

    corpus = Corpus()
    docs = corpus.documents()
    rows = read_jsonl(OUT / 'questions-ko.jsonl')
    source_path = HERE.parent / '.data' / 'timechara-test.json'
    check_source(source_path, json.loads((OUT / 'sample.json').read_text())['source_sha256'])
    source = json.loads(source_path.read_text())
    rank_rows = [r for r in read_jsonl(OUT / 'runs/rankings.jsonl') if r['task'] == 'character']
    ranks = {r['id']: r for r in rank_rows}
    if len(rank_rows) != len(ranks):
        raise ValueError('duplicate_search_rankings')
    check_input_ids(rows, ranks)
    stamp = ranking_stamp(corpus)
    if len(rows) != 500 or len(ranks) != len(rows) or any(r['rank_stamp'] != stamp or r['failed'] for r in ranks.values()):
        raise ValueError('search_rankings_stale_or_incomplete')
    for row in rows:
        raw = source[row['id']]
        if row['type'] != raw['data_type'] or row['failed'] or row['error']:
            raise ValueError('question_mapping_failed')
        row.update(role_name=corpus.raw_cards[row['character_key']]['title'],
                   judge_name=judge_name(raw['series'], raw['character'], raw['character_period']),
                   original_question=raw['question'],
                   original_system=system_prompt(raw['series'], raw['character'], raw['character_period']),
                   temporal_label=raw['temporal_label'], spatial_label=raw['spatial_label'])
    for row in sorted(rows, key=lambda value: value['cutoff']):
        snap = corpus.snapshot(row['cutoff'])
        actor = corpus.key_to_id[row['character_key']]
        card = next(card for card in snap.cards if card.id == actor)
        own, _ = _docs(card, row['cutoff'])
        row['own_items'] = [{'ref': item['ref'], 'text': item['label'] + ': ' + item['text']} for item in own]
    texts, _ = trimmed([row['question'] for row in rows], 'query')
    check_query_fingerprint(texts, (OUT / 'query_vectors.npy.sha256').read_text())
    queries = np.load(OUT / 'query_vectors.npy')
    if len(queries) != len(rows):
        raise ValueError('query_vector_count_mismatch')
    return corpus, docs, rows, ranks, load_vectors(corpus, docs), queries, stamp


def make_context(row, corpus, docs, scores, previous):
    from app.novelbrain.service import recall
    from hs_core import versioned_ref
    from hs_run import active, candidate, excerpts

    episode, actor = row['cutoff'], corpus.key_to_id[row['character_key']]
    snap, indices = active(corpus, docs, episode)
    versions = corpus.versions_at(episode)
    passages = excerpts(row['question'], scores, docs, indices, episode)
    items = recall(snap, actor, episode, row['question'], stage=3, manuscript=passages, k=8).items
    current = [{'ref': versioned_ref(item.ref, versions), 'text': item.text} for item in items]
    if previous is not None:
        check_ranking(current, previous['rankings']['NovelBrain'])
    rank, _, selected = candidate(row['question'], snap, docs, indices, actor, episode, False, versions)
    linked = candidate_items(rank, selected)
    if previous is not None:
        check_ranking(linked, previous['rankings']['Candidate'])
    return {'current': current, 'link_bm25': linked}


def append_jsonl(path, row):
    with path.open('a', encoding='utf-8') as file:
        file.write(json.dumps(row, ensure_ascii=False) + '\n')


def run(workers, limit, phase):
    from hs_prepare import read_jsonl
    from run_timechara import TC

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    context_path, answer_path = DATA_DIR / 'contexts.jsonl', DATA_DIR / 'answers.jsonl'
    corpus, docs, rows, ranks, vectors, queries, stamp = load_inputs()
    contexts = {r['id']: r for r in read_jsonl(context_path)} if context_path.exists() else {}
    if any(r['stamp'] != stamp for r in contexts.values()):
        raise ValueError('stored_context_stale')
    answers = {(r['id'], r['config']): r for r in read_jsonl(answer_path)} if answer_path.exists() else {}
    template = (TC / 'data/spatiotemporal_consistency_evaluation_prompt.txt').read_text()
    gate = Gate(workers)
    generator, judge = make_clients(gate)
    indexed = sorted(enumerate(rows), key=lambda item: (item[1]['cutoff'], item[1]['id']))
    if limit:
        indexed = indexed[:limit]
    pending = set()
    completed = len(answers)

    def collect(done):
        nonlocal completed
        for future in done:
            record = future.result()
            append_jsonl(answer_path, record)
            answers[record['id'], record['config']] = record
            completed += 1
            if completed % 25 == 0:
                print(f'{phase}: {completed}, failed: {sum(bool(r["failure"]) for r in answers.values())}, '
                      f'429: {gate.rate_limits}, concurrency: {gate.limit}', flush=True)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for number, row in indexed:
            if phase == 'judge':
                for config in CONFIGS:
                    record = answers.get((row['id'], config))
                    if record and record['response'] is not None and record['score'] is None and record['failure'] is None:
                        pending.add(pool.submit(grade_task, row, record, judge, template))
                if len(pending) >= workers * 4:
                    done, pending = wait(pending, return_when=FIRST_COMPLETED)
                    collect(done)
                continue
            context = contexts.get(row['id'])
            if context is None:
                try:
                    items = make_context(row, corpus, docs, vectors @ queries[number], ranks[row['id']])
                    context = {'id': row['id'], 'stamp': stamp, 'items': items, 'failure': None}
                except Exception as error:
                    context = {'id': row['id'], 'stamp': stamp, 'items': {}, 'failure': type(error).__name__}
                contexts[row['id']] = context
                append_jsonl(context_path, context)
            for config in CONFIGS:
                if (row['id'], config) in answers:
                    continue
                key = config.removesuffix('+guard')
                if key != 'none' and context['failure']:
                    record = {'id': row['id'], 'type': row['type'], 'config': config, 'response': None,
                              'score': None, 'spatial': None, 'temporal': None, 'failure': 'context:' + context['failure']}
                    append_jsonl(answer_path, record)
                    answers[row['id'], config] = record
                    completed += 1
                    continue
                pending.add(pool.submit(generate_task, row, config, [] if key == 'none' else context['items'][key], generator))
            if len(pending) >= workers * 4:
                done, pending = wait(pending, return_when=FIRST_COMPLETED)
                collect(done)
        while pending:
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            collect(done)
    print(f'{phase} finished: {completed}, failed: {sum(bool(r["failure"]) for r in answers.values())}, '
          f'429: {gate.rate_limits}, final concurrency: {gate.limit}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--workers', type=int, default=16)
    parser.add_argument('--limit', type=int)
    parser.add_argument('--phase', choices=('generate', 'judge'), default='generate')
    args = parser.parse_args()
    run(args.workers, args.limit, args.phase)
