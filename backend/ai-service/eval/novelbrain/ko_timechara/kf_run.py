"""KoTimeChara v2(Claude 15편) 최종 판정: fable 한 모델이 kq_run의 감사 지시문·입력·허용 값 그대로 문항마다 판정한다. 집계·걸러 내기는 순수 함수."""

import argparse
import concurrent.futures
import csv
import json
import threading
from collections import Counter, defaultdict
from pathlib import Path

import kc_call
import kc_run
import kq_run as audit
from kq_quality import agreement, balanced_sample
from kt_common import KT, RESULTS
from kt_exec import load_works
from kv_build import SEED
from kv_pilot import TYPES
from metrics import wilson_interval

MODEL = 'fable'
FABLE = KT / 'v2c' / 'fable'
V2C, V2 = kc_run.V2C, kc_run.V2
PROGRESS = Path('/Users/yunseongho/.hermes/cache/scratch/nb-ko/w6-progress.log')
WORKERS = 3
GPT = ('gpt-6.2-sol', 'gpt-6.1-terra')
LOCK = threading.Lock()


def decide(lower):
    return '사용 가능' if lower >= 0.85 else '걸러서 사용' if lower >= 0.70 else '다시 만들기'


def verdict_of(store, qid):
    """미완료·누락은 None(타당에 넣지 않는다)."""
    v = (store.get(qid) or {}).get('verdict')
    return v if v in ('valid', 'defect', 'unknown') else None


def type_summary(ids, store):
    """ids(한 유형의 표본)에 대한 fable 타당 비율·Wilson 하한·판정·결함 분포·미완료 수."""
    n = len(ids)
    verdicts = Counter(verdict_of(store, i) or 'incomplete' for i in ids)
    valid = verdicts['valid']
    lower = wilson_interval(valid, n)[0] if n else None
    return {'n': n, 'valid': valid, 'rate': valid / n if n else None, 'wilson_lower': lower,
            'decision': decide(lower) if n else None, 'incomplete': verdicts['incomplete'],
            'verdicts': dict(verdicts),
            'defects': dict(Counter(d for i in ids for d in (store.get(i) or {}).get('defects', [])
                                    if verdict_of(store, i) == 'defect'))}


def pair_agreement(ids, left, right):
    """3분류 판정 일치·kappa와 타당/비타당 이진 일치·kappa. 어느 쪽이든 미완료면 제외."""
    pairs = [(left(i), right(i)) for i in ids]
    binary = [(None if a is None else a == 'valid', None if b is None else b == 'valid') for a, b in pairs]
    return {'verdict': agreement(pairs), 'valid_binary': agreement(binary)}


def majority_valid(auditors, qid):
    """세 감사자 중 2명 이상이 valid. 미완료는 valid가 아니다."""
    return sum(verdict_of(s, qid) == 'valid' for s in auditors) >= 2


def filter_valid(rows, store):
    return [r for r in rows if verdict_of(store, r['id']) == 'valid']


def count_table(rows):
    table = defaultdict(lambda: dict.fromkeys(TYPES, 0))
    for r in rows:
        table[r['work']][r['data_type']] += 1
    return {w: v | {'total': sum(v.values())} for w, v in sorted(table.items())}


def log(text):
    with LOCK, PROGRESS.open('a', encoding='utf-8') as file:
        file.write(text + '\n')


def ask_one(row, work, template, stage):
    """형식 밖(또는 호출 실패) 응답은 같은 입력으로 시도 번호만 바꿔 한 번 더 부른다."""
    prompt = audit.audit_input(row, work, template)
    for attempt in (1, 2):
        text = kc_call.ask(f'{stage}-try{attempt}', row['id'], MODEL, None, audit.AUDIT_SYSTEM, prompt, 3000)
        parsed = audit.parse_audit(text)
        if parsed or audit.STOP.is_set():
            break
    return row['id'], parsed or {'verdict': 'incomplete', 'checks': None, 'defects': []}


def run(rows, name, stage):
    """rows를 fable로 판정해 FABLE/name.json에 쌓는다(이미 판정 끝난 문항은 건너뜀). 동시 호출 WORKERS."""
    path = FABLE / name
    store = json.loads(path.read_text()) if path.exists() else {}
    todo = [r for r in rows if verdict_of(store, r['id']) is None]
    works = load_works(sorted({r['work'] for r in todo}))
    template = (KT.parent / 'timechara/data/spatiotemporal_consistency_evaluation_prompt.txt').read_text()
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = [pool.submit(ask_one, r, works[r['work']], template, stage) for r in todo]
        for future in concurrent.futures.as_completed(futures):
            qid, result = future.result()
            store[qid] = result
            audit.write_json(path, store)
            done += 1
            log(f'{name} {done}/{len(todo)} {qid} {result["verdict"]}')
    if audit.STOP.is_set():
        log(f'{name} 한도 오류 3회 연속: 캐시 보존 후 중단')
    return store


def load(name):
    path = FABLE / name
    return json.loads(path.read_text()) if path.exists() else {}


def sample_ids():
    stored = kc_run.read(V2C / 'audit-v2c.json')
    rows = kc_run.new_questions()
    return {k: [r['id'] for r in rows if r['id'] in stored and r['data_type'] == k] for k in TYPES}


def repro_rows():
    """표본에서 유형별 15개(합 60)."""
    rows = {r['id']: r for r in kc_run.new_questions()}
    return [r for k, ids in sample_ids().items()
            for r in balanced_sample([rows[i] for i in ids], 15, f'{SEED}-fable-repro-{k}')]


def human_ids():
    with (V2C / 'human-review.csv').open(encoding='utf-8', newline='') as file:
        return [r['id'] for r in csv.DictReader(file)]


def summarize():
    rows = kc_run.new_questions()
    by_id = {r['id']: r for r in rows}
    fable, repro, calib = load('audit.json'), load('audit-repro.json'), load('audit-calib.json')
    claude = kc_run.read(V2C / 'audit-v2c.json')
    sonnet, haiku = ({i: v[m] for i, v in claude.items()} for m in ('sonnet', 'haiku'))
    f, s, h = (lambda i: verdict_of(fable, i)), (lambda i: verdict_of(sonnet, i)), (lambda i: verdict_of(haiku, i))
    samples = sample_ids()
    every = [i for ids in samples.values() for i in ids]
    out = {'model': MODEL, 'actual_models': sorted({m for line in (FABLE / 'calls.jsonl').read_text().splitlines()
                                                    for m in json.loads(line)['actual']}),
           'by_type': {k: type_summary(ids, fable) for k, ids in samples.items()},
           'sample_total': type_summary(every, fable),
           'agreement': {name: {'overall': pair_agreement(every, f, other),
                                'by_type': {k: pair_agreement(ids, f, other) for k, ids in samples.items()}}
                         for name, other in (('fable~sonnet', s), ('fable~haiku', h))},
           'majority_valid': {k: {'valid': sum(majority_valid((fable, sonnet, haiku), i) for i in ids), 'n': len(ids)}
                              for k, ids in samples.items()},
           'all_486': {'judged': sum(f(i) is not None for i in by_id), 'verdicts': dict(Counter(f(i) or 'incomplete' for i in by_id)),
                       'valid_by_type': {k: sum(f(r['id']) == 'valid' for r in rows if r['data_type'] == k) for k in TYPES}}}
    if calib:
        ids = [r['id'] for r in kc_run.calibration_rows()]
        gpt = kc_run.read(V2 / 'audit-v2.json')
        fc = lambda i: verdict_of(calib, i)
        strict = {i: (fc(i) == 'valid', all(verdict_of({i: gpt.get(i, {}).get(g)}, i) == 'valid' for g in GPT))
                  for i in ids if fc(i) is not None and all(verdict_of({i: gpt.get(i, {}).get(g)}, i) for g in GPT)}
        out['calibration'] = {'n': len(ids), 'judged': sum(f2 is not None for f2 in map(lambda i: verdict_of(calib, i), ids)),
                              'by_gpt': {g: pair_agreement(ids, lambda i: verdict_of(calib, i), lambda i, g=g: verdict_of({i: gpt.get(i, {}).get(g)}, i)) for g in GPT},
                              'strict': {'n': len(strict), 'agreement': sum(a == b for a, b in strict.values()) / len(strict) if strict else None,
                                         **{'binary': agreement([(a, b) for a, b in strict.values()])}}}
    if repro:
        ids = [r['id'] for r in repro_rows()]
        out['repro'] = {'n': len(ids), 'by_type': {k: sum(i in set(ids) for i in v) for k, v in samples.items()},
                        **pair_agreement(ids, f, lambda i: verdict_of(repro, i))}
    calls = [json.loads(line) for line in (FABLE / 'calls.jsonl').read_text().splitlines()]
    out['calls'] = {'total': len(calls), 'failed': sum(c['status'] != 'success' for c in calls),
                    'by_status': dict(Counter(c['status'] for c in calls)),
                    'secs_mean_success': round(sum(c['secs'] for c in calls if c['status'] == 'success') / max(1, sum(c['status'] == 'success' for c in calls)), 1)}
    valid = filter_valid(rows, fable)
    audit.write_json(FABLE / 'questions-valid.json', valid)
    out['valid_set'] = {'n': len(valid), 'by_work': count_table(valid), 'all_by_work': count_table(rows)}
    human = human_ids()
    with (FABLE / 'human-review-verdicts.csv').open('w', encoding='utf-8', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['id', 'data_type', 'fable_verdict', 'fable_defects'])
        for i in human:
            writer.writerow([i, by_id[i]['data_type'] if i in by_id else '', f(i) or 'incomplete', ','.join((fable.get(i) or {}).get('defects', []))])
    out['human_review'] = {'n': len(human), 'verdicts': dict(Counter(f(i) or 'incomplete' for i in human))}
    audit.write_json(RESULTS / 'ko-timechara-v2-fable.json', out)
    print(json.dumps(out['by_type'], ensure_ascii=False)[:600])


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=('audit', 'calibrate', 'repro', 'summarize'))
    args = parser.parse_args()
    FABLE.mkdir(parents=True, exist_ok=True)
    kc_call.QUALITY = FABLE
    {'audit': lambda: run(kc_run.new_questions(), 'audit.json', 'audit'),
     'calibrate': lambda: run(kc_run.calibration_rows(), 'audit-calib.json', 'audit'),
     'repro': lambda: run(repro_rows(), 'audit-repro.json', 'audit-repro'),
     'summarize': summarize}[args.command]()
