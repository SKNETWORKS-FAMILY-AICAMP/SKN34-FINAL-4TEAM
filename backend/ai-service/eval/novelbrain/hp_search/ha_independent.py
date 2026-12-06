"""기존 답변과 판정을 재사용해 생략된 시간만 독립 채점한다."""
import argparse
import hashlib
import json
import random
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from fractions import Fraction
from pathlib import Path

from ha_extend import CONFIGS as EXTRA_CONFIGS
from ha_run import CONFIGS as BASE_CONFIGS, DATA_DIR, Gate, append_jsonl, check_source, make_clients
from ha_special import CONFIGS as SPECIAL_CONFIGS, VERDICT_VERSION
from hs_core import dev_test_split
from hs_prepare import read_jsonl
from metrics import parse_score, sign_test, wilson_interval
from run_timechara import JUDGE_SYSTEM, JUDGE_TOKENS, TC, judge_spatiotemporal_independent
from timechara import TYPES, judge_name

CONFIGS = (*BASE_CONFIGS, *SPECIAL_CONFIGS, *EXTRA_CONFIGS)
SOURCE_DIR = DATA_DIR.parent / 'hp_search-500'
OUTPUT = DATA_DIR.parent / 'hp-answer-independent'
SPATIAL_TYPES = ('past-absence', 'past-presence')
SIMPLICITY = ('none_empty', 'none', 'none_english', 'current', 'current+repeat', 'link_bm25',
              'link_bm25_nofilter', 'a1-b0', 'a1-recency05', 'link_bm25+guard', 'a1-b0+guard',
              'link_bm25+verdict', 'a1-b0+verdict', 'oracle')


def independent_record(old, recovered, cached=None):
    record = dict(old)
    if old['score'] is None and cached:
        record.update({key: value for key, value in cached.items() if value is not None and record[key] is None})
    if old['type'] in SPATIAL_TYPES and old['score'] == 0 and old['spatial'] == 0:
        record['temporal'] = recovered['temporal'] if recovered else None
    return record


def _stat(rows, field):
    values = [row[field] for row in rows if row[field] is not None]
    n, correct = len(values), sum(values)
    return {'target': len(rows), 'n': n, 'correct': correct, 'rate': correct / n if n else None,
            'ci': list(wilson_interval(correct, n)) if n else None}


def _parts(rows):
    spatial = [r for r in rows if r['type'] in SPATIAL_TYPES]
    cross = dict.fromkeys(('space_only', 'time_only', 'neither', 'both', 'unknown'), 0)
    for row in spatial:
        pair = row['spatial'], row['temporal']
        key = {(1, 0): 'space_only', (0, 1): 'time_only', (0, 0): 'neither', (1, 1): 'both'}.get(pair, 'unknown')
        cross[key] += 1
    return {'temporal': _stat(rows, 'temporal'), 'spatial': _stat(spatial, 'spatial'),
            'official': _stat(rows, 'score'), 'cross': cross}


def summarize(rows):
    return {**_parts(rows), 'types': {kind: _parts([r for r in rows if r['type'] == kind]) for kind in TYPES}}


def select_config(summaries):
    def score(config):
        entry = summaries[config]
        return sum(Fraction(entry[k]['correct'], entry[k]['n']) for k in ('temporal', 'spatial')) / 2

    return max((c for c in SIMPLICITY if c in summaries and all(summaries[c][k]['n'] for k in ('temporal', 'spatial'))),
               key=score)


def paired_compare(a, b, events, samples=2000, seed=20261202):
    left, right = {r['id']: r for r in a}, {r['id']: r for r in b}
    differences = []
    for idx in sorted(left.keys() & right.keys()):
        x, y = left[idx], right[idx]
        time = x['temporal'] - y['temporal'] if x['temporal'] is not None and y['temporal'] is not None else None
        space = x['spatial'] - y['spatial'] if x['spatial'] is not None and y['spatial'] is not None else None
        if time is not None or space is not None:
            differences.append((time, space, events[idx]))

    def estimate(items):
        times = [t for t, _, _ in items if t is not None]
        spaces = [s for _, s, _ in items if s is not None]
        return (sum(times) / len(times) + sum(spaces) / len(spaces)) / 2 if times and spaces else None

    nt = sum(t is not None for t, _, _ in differences)
    ns = sum(s is not None for _, s, _ in differences)
    clusters = defaultdict(list)
    for item in differences:
        clusters[item[2]].append(item)
    groups, rng, estimates = list(clusters.values()), random.Random(seed), []
    for _ in range(samples if groups else 0):
        value = estimate([item for group in rng.choices(groups, k=len(groups)) for item in group])
        if value is not None:
            estimates.append(value)
    estimates.sort()
    contributions = [(t or 0) * ns + (s or 0) * nt for t, s, _ in differences]
    signs = sign_test(contributions, [0] * len(contributions))
    return {'temporal_n': nt, 'spatial_n': ns,
            'temporal_delta': sum(t for t, _, _ in differences if t is not None) / nt if nt else None,
            'spatial_delta': sum(s for _, s, _ in differences if s is not None) / ns if ns else None,
            'delta': estimate(differences), 'clusters': len(groups),
            'interval': [estimates[int(.025 * (len(estimates) - 1))], estimates[int(.975 * (len(estimates) - 1))]]
            if estimates else None, 'bootstrap_n': len(estimates), **signs}


class ReuseJudge:
    """예전 캐시는 읽기만 하고 새 시간 판정은 별도 디렉터리에 저장한다."""
    def __init__(self, judge, old_cache):
        self.judge, self.old_cache = judge, old_cache

    def ask(self, kind, instructions, input, *, schema=None, max_output_tokens=4000):
        path = self.old_cache / self.judge._path(instructions, input, schema, max_output_tokens).name
        if path.exists():
            return json.loads(path.read_text())['result']
        return self.judge.ask(kind, instructions, input, schema=schema, max_output_tokens=max_output_tokens)


def cached_verdicts(row, answer, template, llm):
    """실패한 기존 채점에서 이미 캐시된 판정만 읽으며 호출하지 않는다."""
    result = {'spatial': None, 'temporal': None}
    if answer['response'] is None:
        return result
    question = row['original_question'] if answer['config'] == 'none_english' else row['question']
    fields = ['temporal'] + (['spatial'] if row['type'] in SPATIAL_TYPES else [])
    for field in fields:
        prompt = template.format(agent_name=row['judge_name'], question_0=question, answer_0=answer['response'],
                                 agent_fact_0=row[field + '_label'])
        path = llm._path(JUDGE_SYSTEM, prompt, None, JUDGE_TOKENS)
        if path.exists():
            result[field] = parse_score(json.loads(path.read_text())['result'], (0, 1))
    return result


def inputs():
    rows = read_jsonl(SOURCE_DIR / 'questions-ko.jsonl')
    sample = json.loads((SOURCE_DIR / 'sample.json').read_text())
    source_path = DATA_DIR.parent / 'timechara-test.json'
    check_source(source_path, sample['source_sha256'])
    source = json.loads(source_path.read_text())
    if len(rows) != 500 or len({r['id'] for r in rows}) != 500 or set(sample['selected_ids']) != {r['id'] for r in rows}:
        raise ValueError('question_sample_mismatch')
    for row in rows:
        raw = source[row['id']]
        if row['type'] != raw['data_type'] or row['failed'] or row['error']:
            raise ValueError('question_mapping_failed')
        row.update(judge_name=judge_name(raw['series'], raw['character'], raw['character_period']),
                   original_question=raw['question'], temporal_label=raw['temporal_label'], spatial_label=raw['spatial_label'])
    answers = {(r['id'], r['config']): r for r in read_jsonl(DATA_DIR / 'answers.jsonl')}
    return rows, source, answers


def fingerprint(row, answer, template):
    question = row['original_question'] if answer['config'] == 'none_english' else row['question']
    payload = [question, row['judge_name'], row['temporal_label'], row['spatial_label'], answer['response'], template]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode()).hexdigest()


def recover(row, answer, template, judge):
    question = row['original_question'] if answer['config'] == 'none_english' else row['question']
    record = {'id': row['id'], 'config': answer['config'], 'fingerprint': fingerprint(row, answer, template),
              'temporal': None, 'failure': None}
    try:
        result = judge_spatiotemporal_independent(judge, {**row, 'question': question, 'data_type': row['type']},
                                                 answer['response'], row['judge_name'], template, known_spatial=0)
        record['temporal'] = result['temporal']
        if record['temporal'] is None:
            record['failure'] = 'judge:parse'
    except Exception as error:
        record['failure'] = 'judge:' + type(error).__name__
    return record


def collect(workers):
    from llm import Ledger
    from sim_via import OcxCostLog

    rows, _, answers = inputs()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    result_path = OUTPUT / 'temporal.jsonl'
    previous = {(r['id'], r['config'], r['fingerprint']): r for r in read_jsonl(result_path)} if result_path.exists() else {}
    template = (TC / 'data/spatiotemporal_consistency_evaluation_prompt.txt').read_text()
    gate = Gate(workers, events_path=OUTPUT / 'rate-limits.jsonl')
    _, judge = make_clients(gate)
    old_cache, judge.cache_dir = judge.cache_dir, OUTPUT / 'cache'
    judge.cache_dir.mkdir(exist_ok=True)
    judge.ledger = Ledger(OUTPUT / 'calls.jsonl', cap=10 ** 9)
    judge.cost = OcxCostLog(OUTPUT / 'judges-cost.jsonl', 'gpt-6.2-sol')
    judge = ReuseJudge(judge, old_cache)
    dev, test = map(set, dev_test_split(rows))
    priority = {'none', 'current', 'link_bm25', 'link_bm25+guard', 'oracle', 'link_bm25+verdict', 'a1-b0'}
    tasks = []
    for row in rows:
        for config in CONFIGS:
            answer = answers.get((row['id'], config))
            if (not answer or answer['response'] is None or answer['spatial'] != 0 or answer['score'] != 0
                    or (config.endswith('+verdict') and answer.get('verdict_version') != VERDICT_VERSION)):
                continue
            if (row['id'], config, fingerprint(row, answer, template)) not in previous:
                tasks.append((row, answer))
    tasks.sort(key=lambda t: (0 if t[0]['id'] in test and t[1]['config'] in priority else 1,
                              0 if t[0]['id'] in dev else 1, t[0]['id'], CONFIGS.index(t[1]['config'])))
    print(f'누락 시간 판정 {len(tasks)}건, 이전 결과 {len(previous)}건', flush=True)
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(recover, row, answer, template, judge) for row, answer in tasks]
        for n, future in enumerate(as_completed(futures), 1):
            append_jsonl(result_path, future.result())
            if n % 25 == 0 or n == len(futures):
                print(f'시간 판정 {n}/{len(futures)}, 429 {gate.rate_limits}, 동시 {gate.limit}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args()
    collect(args.workers)
