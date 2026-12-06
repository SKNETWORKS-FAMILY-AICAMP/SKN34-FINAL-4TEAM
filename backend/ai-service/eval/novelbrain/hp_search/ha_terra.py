"""기존 입력을 검증한 뒤 운영 대사 모델의 답변을 별도 캐시로 재측정한다."""
import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from ha_independent import ReuseJudge, SPATIAL_TYPES, fingerprint
from ha_run import DATA_DIR, Gate, append_jsonl, generate_task, load_inputs
from ha_special import VERDICT, VERDICT_VERSION
from hs_core import dev_test_split
from hs_prepare import OUT, read_jsonl
from llm import Ledger, Llm
from run_timechara import GEN_TOKENS, TC, judge_spatiotemporal_independent
from sim_via import adapt, ocx_llm

MODEL = 'gpt-6.1-terra'
CONFIGS = ('none', 'current', 'link_bm25', 'link_bm25+guard', 'oracle', 'link_bm25+verdict', 'a1-b0')
OUTPUT = DATA_DIR.parent / 'hp-answer-terra'


def terra_options(options):
    return {**adapt(options, MODEL), 'reasoning': {'effort': 'low'}}


def same_input(old, system, prompt, answer):
    path = old._path(system, prompt, None, GEN_TOKENS)
    return bool(path.exists() and json.loads(path.read_text())['result'] == answer)


def grade_independent(row, answer, judge, template):
    if answer['response'] is None:
        return {**answer, 'temporal': None, 'spatial': None, 'score': None}

    class SafeJudge:
        errors = []

        def ask(self, *args, **kwargs):
            try:
                return judge.ask(*args, **kwargs)
            except Exception as error:
                self.errors.append(type(error).__name__)
                return ''  # 파싱 실패로 남기되 다른 항목도 판정한다.

    safe = SafeJudge()
    question = row['original_question'] if answer['config'] == 'none_english' else row['question']
    result = judge_spatiotemporal_independent(safe, {**row, 'question': question, 'data_type': row['type']},
                                             answer['response'], row['judge_name'], template)
    spatial, temporal = result['spatial'], result['temporal']
    score = (0 if spatial == 0 else temporal if spatial == 1 else None) if row['type'] in SPATIAL_TYPES else temporal
    failed = temporal is None or (row['type'] in SPATIAL_TYPES and spatial is None)
    failure = 'judge:' + ','.join(safe.errors) if safe.errors else 'judge:parse' if failed else None
    return {**answer, **result, 'score': score, 'failure': failure}


def clients(gate):
    def make(model, name, terra=False):
        llm = ocx_llm(OUTPUT / 'cache' / name, OUTPUT / f'{name}-cost.jsonl', model=model)
        llm.model = model
        inner = llm.client.responses._inner

        class Responses:
            def create(self, **options):
                return gate.call(lambda: inner.create(**(terra_options(options) if terra else adapt(options, model))))

            def parse(self, **options):
                return gate.call(lambda: inner.parse(**(terra_options(options) if terra else adapt(options, model))))

        llm.client.responses = Responses()
        return llm

    return make(MODEL, 'answers-terra', True), ReuseJudge(make('gpt-6.2-sol', 'judges'), DATA_DIR / 'cache/judges')


def saved_context(row, config, base, special, extra, stamp):
    if config == 'none':
        return [], None
    if config in ('current', 'link_bm25', 'link_bm25+guard'):
        context = base.get(row['id'])
        key = config.removesuffix('+guard')
        if not context or context['stamp'] != stamp or context['failure']:
            raise ValueError('base_context_unavailable')
        return context['items'][key], None
    if config in ('oracle', 'link_bm25+verdict'):
        context = special.get((row['id'], config))
    else:
        context = extra.get((row['id'], config))
    if not context or context['stamp'] != stamp or context['failure']:
        raise ValueError('saved_context_unavailable')
    if config.endswith('+verdict'):
        if context.get('verdict_version') != VERDICT_VERSION:
            raise ValueError('verdict_context_stale')
        return context['items'], VERDICT[context['verdict']]
    return context['items'], None


def request_for(row, config, items):
    class Capture:
        request = None

        def ask(self, kind, system, prompt, **options):
            self.request = (system, prompt)
            return 'captured'

    capture = Capture()
    generated = generate_task(row, config, items, capture)
    if generated['failure'] or capture.request is None:
        raise ValueError('input_capture_failed')
    return capture.request


def select_rows(rows, selected, min_id=None):
    return sorted((r for r in rows if r['id'] in selected and (min_id is None or r['id'] >= min_id)),
                  key=lambda r: r['id'])


def run(split, phase, workers, limit, min_id=None):
    if OUT != DATA_DIR.parent / 'hp_search-500':
        raise ValueError('set_HP_SEARCH_DATASET_to_500')
    _, _, rows, _, _, _, stamp = load_inputs()
    base = {r['id']: r for r in read_jsonl(DATA_DIR / 'contexts.jsonl')}
    special = {(r['id'], r['config']): r for r in read_jsonl(DATA_DIR / 'special-contexts.jsonl')}
    extra = {(r['id'], r['config']): r for r in read_jsonl(DATA_DIR / 'extra-contexts.jsonl')}
    old_answers = {(r['id'], r['config']): r for r in read_jsonl(DATA_DIR / 'answers.jsonl')}
    dev, test = map(set, dev_test_split(rows))
    selected = test if split == 'test' else dev
    rows = select_rows(rows, selected, min_id)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    paths = {name: OUTPUT / f'{name}.jsonl' for name in ('generate', 'judge')}
    generated = {(r['id'], r['config'], r['input_hash']): r for r in read_jsonl(paths['generate'])} if paths['generate'].exists() else {}
    judged = {(r['id'], r['config'], r['input_hash'], r.get('judge_hash')): r for r in read_jsonl(paths['judge'])} if paths['judge'].exists() else {}
    template = (TC / 'data/spatiotemporal_consistency_evaluation_prompt.txt').read_text()
    old = Llm(Ledger(OUTPUT / 'unused.jsonl'), DATA_DIR / 'cache/answers', model='gpt-6-luna')
    gate = Gate(workers, events_path=OUTPUT / 'rate-limits.jsonl')
    generator, judge = clients(gate)
    jobs = []
    # 같은 입력을 검증할 수 없는 기존 실패는 별도 실패로 남긴다.
    for row in rows:
        for config in CONFIGS:
            prior = old_answers.get((row['id'], config))
            try:
                items, verdict = saved_context(row, config, base, special, extra, stamp)
                local = {**row, 'verdict': verdict, 'verdict_version': VERDICT_VERSION} if verdict is not None else row
                system, prompt = request_for(local, config, items)
                input_hash = hashlib.sha256(json.dumps([MODEL, 'low', system, prompt, GEN_TOKENS], ensure_ascii=False).encode()).hexdigest()
                if not prior or prior['response'] is None or not same_input(old, system, prompt, prior['response']):
                    raise ValueError('original_input_mismatch')
            except Exception as error:
                local, items = row, []
                input_hash = 'failed:' + type(error).__name__
            key = row['id'], config, input_hash
            if phase == 'generate':
                if key not in generated:
                    jobs.append((local, config, items, input_hash, None))
            else:
                answer = generated.get(key)
                if not answer:
                    continue
                judge_hash = fingerprint(row, answer, template) if answer['response'] is not None else 'no_answer'
                if (*key, judge_hash) not in judged:
                    jobs.append((local, config, items, input_hash, (answer, judge_hash)))
    if limit:
        jobs = jobs[:limit]
    print(f'terra {split} {phase}: 예정 {len(jobs)}', flush=True)

    def work(job):
        row, config, items, input_hash, previous = job
        if phase == 'generate':
            if input_hash.startswith('failed:'):
                return {'id': row['id'], 'type': row['type'], 'config': config, 'response': None,
                        'score': None, 'spatial': None, 'temporal': None, 'failure': input_hash}
            return {**generate_task(row, config, items, generator), 'input_hash': input_hash}
        answer, judge_hash = previous
        return {**grade_independent(row, answer, judge, template), 'judge_hash': judge_hash}

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(work, job) for job in jobs]
        for n, future in enumerate(as_completed(futures), 1):
            record = future.result()
            if phase == 'generate' and 'input_hash' not in record:
                record['input_hash'] = record['failure']
            append_jsonl(paths[phase], record)
            if n % 25 == 0 or n == len(futures):
                print(f'terra {split} {phase}: {n}/{len(futures)}, 429 {gate.rate_limits}, 동시 {gate.limit}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--split', choices=('dev', 'test'), required=True)
    parser.add_argument('--phase', choices=('generate', 'judge'), required=True)
    parser.add_argument('--workers', type=int, default=8)
    parser.add_argument('--limit', type=int)
    parser.add_argument('--min-id', type=int)
    args = parser.parse_args()
    run(args.split, args.phase, args.workers, args.limit, args.min_id)
