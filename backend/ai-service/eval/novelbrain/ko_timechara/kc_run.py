"""KoTimeChara v2 전체 재구축(Claude 구독 모델): 생성·검증·감사·보정·사람 검수 표본·집계. 규칙은 kv_build·kq_run 그대로다."""

import argparse
import concurrent.futures
import csv
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

import kv_build
import kq_run as audit
import kc_call
from kq_quality import agreement, balanced_sample
from kt_common import KT, RESULTS
from kt_exec import load_works
from kv_build import SEED
from kv_pilot import TYPES, yield_summary

V2C, V2 = kc_call.QUALITY, KT / 'v2'
PROGRESS = Path('/Users/yunseongho/.hermes/cache/scratch/nb-ko/w5-progress.log')
MODELS = ('sonnet', 'haiku')
WORKERS = 4


def allocate(counts, total):
    """유형 비율대로 total개를 나눈다(최대 잔여법, 동률은 입력 순서)."""
    total = min(total, sum(counts.values()))
    base = {k: total * v // sum(counts.values()) for k, v in counts.items()}
    rest = sorted(counts, key=lambda k: -(total * counts[k] % sum(counts.values())))
    for k in rest[:total - sum(base.values())]:
        base[k] += 1
    return base


def pending_rows(rows, stages):
    return [r for r in rows if stages.get(r['work'], {}).get('v2-' + r['id'], {}).get('stage') in (None, 'model_failure')]


def strict_binary(claude, gpt):
    """id -> (A 판정, B 판정). 양쪽 감사가 모두 끝난 문항만 '둘 다 valid'(엄격 타당) 여부를 비교한다."""
    ids = [i for i in claude if i in gpt and None not in claude[i] and None not in gpt[i]]
    c = {i: claude[i] == ('valid', 'valid') for i in ids}
    g = {i: gpt[i] == ('valid', 'valid') for i in ids}
    n = len(ids)
    return {'n': n, 'excluded': len(claude) - n, 'agreement': sum(c[i] == g[i] for i in ids) / n if n else None,
            'claude_strict': sum(c.values()), 'gpt_strict': sum(g.values())}


def progress_line(done, total, accepted, failed):
    return f'작품 {done}/{total}, 통과 문항 {accepted}, 실패 {failed}'


def read(path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def load_stages():
    return {p.stem: json.loads(p.read_text()) for p in sorted((V2C / 'stages').glob('*.json'))}


def build(only=None):
    rows = [json.loads(line) for line in (KT / 'questions.jsonl').read_text().splitlines()]
    ids = sorted({r['work'] for r in rows})
    rows = sorted((r for r in rows if not only or r['work'] in only), key=lambda r: r['work'])
    works = load_works(sorted({r['work'] for r in rows}))
    stages = load_stages()
    todo = pending_rows(rows, stages)
    per_work = Counter(r['work'] for r in rows)
    print(f'후보 {len(rows)}, 남음 {len(todo)}', flush=True)

    def safe(row):
        try:
            return kv_build.assess(row, works[row['work']])
        except Exception as error:
            return {'id': 'v2-' + row['id'], 'type': row['data_type'], 'stage': 'model_failure', 'error': type(error).__name__}

    def store(row, result):
        if audit.STOP.is_set() and result['stage'] == 'model_failure':
            return   # 한도로 멈추며 생긴 실패는 기록하지 않고 이어 하기에서 다시 한다
        mine = stages.setdefault(row['work'], {})
        mine[result['id']] = result
        audit.write_json(V2C / 'stages' / f"{row['work']}.json", mine)
        if all(mine.get('v2-' + r['id'], {}).get('stage', 'model_failure') != 'model_failure' for r in rows if r['work'] == row['work']) \
                and len(mine) == per_work[row['work']]:
            flat = [x for w in stages.values() for x in w.values()]
            line = progress_line(sum(len(w) == per_work.get(k) and all(x['stage'] != 'model_failure' for x in w.values())
                                     for k, w in stages.items()), len(ids) if not only else len(per_work),
                                 sum(x['stage'] == 'accepted' for x in flat), sum(x['stage'] == 'model_failure' for x in flat))
            with PROGRESS.open('a') as file:
                file.write(line + '\n')
            print(line, flush=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        iterator, pending = iter(todo), {}
        while not audit.STOP.is_set():
            while len(pending) < WORKERS:
                try:
                    row = next(iterator)
                except StopIteration:
                    break
                pending[pool.submit(safe, row)] = row
            if not pending:
                break
            done, _ = concurrent.futures.wait(pending, return_when=concurrent.futures.FIRST_COMPLETED)
            for future in done:
                store(pending.pop(future), future.result())
        for future in concurrent.futures.as_completed(list(pending)):
            store(pending.pop(future), future.result())
    stages = load_stages()
    flat = [x for w in stages.values() for x in w.values()]
    accepted = {x['id']: x['row'] for x in flat if x['stage'] == 'accepted'}
    audit.write_json(V2C / 'questions.json', [accepted['v2-' + r['id']] for r in sorted(rows, key=lambda r: r['idx'])
                                              if 'v2-' + r['id'] in accepted])
    audit.write_json(V2C / 'yield.json', yield_summary(flat))
    if audit.STOP.is_set():
        print('연속 한도 오류: 캐시를 보존하고 중단', flush=True)


def new_questions():
    return read(V2C / 'questions.json', [])


def audit_rows(rows, path, label):
    works = load_works(sorted({r['work'] for r in rows}))
    template = (KT.parent / 'timechara/data/spatiotemporal_consistency_evaluation_prompt.txt').read_text()
    tasks = [(r, works[r['work']], template, model, None) for r in rows for model in MODELS]
    audit.run_jobs(tasks, audit.audit_one, path, label)


def audit_new():
    from kv_analyze import sampled
    rows = [r for group in sampled(new_questions()).values() for r in group]
    audit_rows(rows, V2C / 'audit-v2c.json', '새 세트 감사')


def calibration_rows():
    pilot = read(V2 / 'questions.json')
    counts = {k: sum(r['data_type'] == k for r in pilot) for k in TYPES}
    quota = allocate(counts, 100)
    return [r for k in TYPES for r in balanced_sample([r for r in pilot if r['data_type'] == k], quota[k], f'{SEED}-calib-{k}')]


def calibrate():
    audit_rows(calibration_rows(), V2C / 'audit-calib.json', '보정 감사')


def verdicts(stored, ids, models):
    return {i: tuple((stored.get(i, {}).get(m) or {}).get('verdict') for m in models) for i in ids}


def calibration_summary():
    rows = calibration_rows()
    ids = [r['id'] for r in rows]
    claude = read(V2C / 'audit-calib.json', {})
    gpt = read(V2 / 'audit-v2.json', {})
    c, g = verdicts(claude, ids, MODELS), verdicts(gpt, ids, ('gpt-6.2-sol', 'gpt-6.1-terra'))
    per_model = {m: agreement([(c[i][k], g[i][k]) for i in ids]) for k, m in enumerate(('sonnet~sol', 'haiku~terra'))}
    return {'n': len(ids), 'by_type': dict(Counter(r['data_type'] for r in rows)), 'ids': ids,
            'per_model': per_model, 'strict': strict_binary(c, g)}


def human_review():
    rows = new_questions()
    fields = ['id', 'work', 'data_type', 'character', 'cutoff', 'event_episode', 'question', 'temporal_label',
              'spatial_label', 'evidence_episode', 'evidence', 'human_verdict', 'human_notes']
    with (V2C / 'human-review.csv').open('w', encoding='utf-8', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for kind in TYPES:
            group = sorted((r for r in rows if r['data_type'] == kind), key=lambda r: r['id'])
            for r in random.Random(f'{SEED}-human-{kind}').sample(group, min(10, len(group))):
                writer.writerow({k: r[k] for k in fields if k in r} | {
                    'evidence_episode': r['event_episode'], 'evidence': json.dumps(r['evidence_detail'], ensure_ascii=False),
                    'human_verdict': '', 'human_notes': ''})


def format_check(rows):
    """kt_run·kv_analyze evaluate가 읽는 필드가 모두 있는지."""
    missing = Counter(k for r in rows for k in audit.REQUIRED_FIELDS if k not in r)
    return {'rows': len(rows), 'missing_fields': dict(missing)}


def summarize():
    import kv_analyze
    kv_analyze.MODELS = MODELS
    rows = new_questions()
    stages = load_stages()
    flat = [x for w in stages.values() for x in w.values()]
    calls = [json.loads(line) for line in (V2C / 'calls.jsonl').read_text().splitlines()] if (V2C / 'calls.jsonl').exists() else []
    by = Counter((c['stage'].split('-')[0] + '-' + c['stage'].split('-')[1] if c['stage'].startswith('v2-') else c['stage'], c['model'], c['status']) for c in calls)
    out = {'seed': SEED, 'models': {'write_first_review_audit_a': 'sonnet', 'second_review_audit_b': 'haiku'},
           'actual_models': sorted({m for c in calls for m in c['actual']}),
           'works': len(stages), 'candidates': len(flat), 'v2c_ids': [r['id'] for r in rows],
           'yield': yield_summary(flat),
           'yield_by_work': {w: yield_summary(list(v.values())) for w, v in sorted(stages.items())},
           'audit': kv_analyze.audit_summary(rows, read(V2C / 'audit-v2c.json', {})) if rows else {},
           'calibration': calibration_summary() if (V2C / 'audit-calib.json').exists() else None,
           'format': format_check(rows),
           'calls': {'total': len(calls), 'failed': sum(c['status'] != 'success' for c in calls),
                     'by_stage_model_status': [{'stage': s, 'model': m, 'status': st, 'count': n} for (s, m, st), n in sorted(by.items())],
                     'secs_mean_success': round(sum(c['secs'] for c in calls if c['status'] == 'success') / max(1, sum(c['status'] == 'success' for c in calls)), 1)}}
    audit.write_json(RESULTS / 'ko-timechara-v2-claude.json', out)
    human_review()
    print(f"집계 저장: 후보 {len(flat)}, 통과 {len(rows)}", flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=('build', 'audit', 'calibrate', 'summarize'))
    parser.add_argument('works', nargs='*')
    args = parser.parse_args()
    kc_call.install()
    {'build': lambda: build(set(args.works) or None), 'audit': audit_new, 'calibrate': calibrate, 'summarize': summarize}[args.command]()
