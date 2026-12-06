"""v2 파일럿의 동일 기준 감사, 응답 평가 및 집계."""

import concurrent.futures
import csv
import hashlib
import json
import random
from collections import Counter

import kq_run as audit
import kt_run
from embed import MAX_CHARS
from kq_quality import agreement, balanced_sample, quality_summary
from kt_common import KT, RESULTS
from kt_context import chunk_episode
from kt_questions import load_knowledge
from kt_world import load_world
from kv_build import SEED, V2, candidates, read, write
from kv_pilot import TYPES, yield_summary
from llm import LlmFailure


MODELS = ('gpt-6.2-sol', 'gpt-6.1-terra')
audit.QUALITY = V2


def question_sets():
    old, works = candidates()
    staged = read(V2 / 'candidates.json') if (V2 / 'candidates.json').exists() else {}
    new = [staged['v2-' + row['id']]['row'] for row in old
           if staged.get('v2-' + row['id'], {}).get('stage') == 'accepted']
    return old, new, works


def sampled(rows):
    return {kind: balanced_sample([row for row in rows if row['data_type'] == kind],
                                  min(100, sum(row['data_type'] == kind for row in rows)),
                                  f'{SEED}-audit-{kind}') for kind in TYPES}


def audit_questions():
    old, new, works = question_sets()
    template = (KT.parent / 'timechara/data/spatiotemporal_consistency_evaluation_prompt.txt').read_text()
    previous = read(KT / 'quality/audit.json')
    for label, rows in (('v1', old), ('v2', new)):
        sample = sampled(rows)
        path = V2 / f'audit-{label}.json'
        results = read(path) if path.exists() else {}
        if label == 'v1':
            for row in (r for group in sample.values() for r in group):
                if row['id'] in previous:
                    results.setdefault(row['id'], previous[row['id']])
            write(path, results)
        tasks = [(row, works[row['work']], template, model, effort)
                 for group in sample.values() for row in group for model, effort in audit.MODELS]
        audit.run_jobs(tasks, audit.audit_one, path, f'{label} 감사')
        if audit.STOP.is_set():
            return


def data_readonly(works):
    import numpy as np

    out = {}
    for wid, work in works.items():
        folder = KT / 'works' / wid
        chunks = [{'id': f"{wid}:{ep['number']}:{i}", 'episode': ep['number'], 'text': text}
                  for ep in work['episodes'] for i, text in enumerate(chunk_episode(ep['text']))]
        expected = hashlib.sha256(json.dumps(['passage', MAX_CHARS, [c['text'] for c in chunks]],
                                             ensure_ascii=False).encode()).hexdigest()
        if (folder / 'vectors.npy.sha256').read_text() != expected:
            raise ValueError(f'{wid}: 기존 벡터 지문이 원문과 일치하지 않는다')
        out[wid] = {'chunks': chunks, 'vectors': np.load(folder / 'vectors.npy'),
                    'world': load_world(folder / 'world.json'), 'knowledge': load_knowledge(wid)}
    return out


class Gateway:
    def __init__(self, qid):
        self.qid = qid

    def ask(self, kind, instructions, text, *, max_output_tokens):
        model, effort = ('gpt-6.1-terra', 'low') if kind == 'gen' else ('gpt-6.2-sol', None)
        result = audit.ask(f'v2-{kind}', self.qid, model, effort, instructions, text, max_output_tokens)
        if result is None:
            raise LlmFailure('gateway_failed')
        return result


def pending_scores(rows, saved):
    return [(row, config) for row in rows for config in ('zero', 's3')
            if saved.get(f"{row['id']}:{config}", {}).get('score') not in (0, 1)]


def evaluate():
    _, rows, works = question_sets()
    if not rows:
        print('평가할 v2 문항 없음', flush=True)
        return
    data = data_readonly(works)
    contexts = kt_run.build_contexts(rows, data)
    worker = kt_run.make_work(contexts, kt_run.load_templates(), {})
    path = V2 / 'rows-v2-pilot.json'
    saved = read(path) if path.exists() else {}
    tasks = pending_scores(rows, saved)

    def one(task):
        row, config = task
        return worker(task, Gateway(row['id'])) | {'gen_model': 'gpt-6.1-terra@low', 'judge_model': 'gpt-6.2-sol',
                                                   'gen_via': 'ocx', 'judge_via': 'ocx'}

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        iterator, pending = iter(tasks), {}
        while not audit.STOP.is_set():
            while len(pending) < 6:
                try:
                    task = next(iterator)
                except StopIteration:
                    break
                pending[pool.submit(one, task)] = task
            if not pending:
                break
            done, _ = concurrent.futures.wait(pending, return_when=concurrent.futures.FIRST_COMPLETED)
            for future in done:
                row, config = pending.pop(future)
                saved[f"{row['id']}:{config}"] = future.result()
                write(path, saved)
                if len(saved) % 20 == 0:
                    print(f'응답·채점 {len(saved)}/{len(rows) * 2}', flush=True)
        for future in concurrent.futures.as_completed(pending):
            row, config = pending[future]
            saved[f"{row['id']}:{config}"] = future.result()
            write(path, saved)


def audit_summary(rows, stored):
    out = {}
    for kind, group in sampled(rows).items():
        records = [(stored.get(row['id'], {}).get(MODELS[0]), stored.get(row['id'], {}).get(MODELS[1])) for row in group]
        detail = quality_summary(records)
        detail['agreement'] = agreement([(a['verdict'] if a else None, b['verdict'] if b else None) for a, b in records])
        detail['defects'] = {model: dict(Counter(defect for pair in records for item in [pair[index]] if item
                                                for defect in item['defects'])) for index, model in enumerate(MODELS)}
        detail['verdicts'] = {model: dict(Counter(pair[index]['verdict'] if pair[index] else 'missing' for pair in records))
                              for index, model in enumerate(MODELS)}
        detail['ids'] = [row['id'] for row in group]
        out[kind] = detail
    return out


def scores(rows, records):
    ids = {row['id'] for row in rows}
    result = {}
    for config in ('zero', 's3'):
        result[config] = {}
        for kind in TYPES:
            selected = [row for row in records if row['id'] in ids and row['config'] == config and row['data_type'] == kind]
            valid = [row['score'] for row in selected if row['score'] in (0, 1)]
            eligible = sum(row['data_type'] == kind for row in rows)
            result[config][kind] = {'n': len(valid), 'correct': sum(valid), 'rate': sum(valid) / len(valid) if valid else None,
                                    'failed': len(selected) - len(valid), 'unrun': eligible - len(selected)}
    return result


def human_review(rows):
    fields = ['id', 'work', 'data_type', 'character', 'cutoff', 'question', 'temporal_label', 'spatial_label',
              'evidence_episode', 'evidence', 'verdict', 'notes']
    with (V2 / 'human-review.csv').open('w', encoding='utf-8', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        for kind in TYPES:
            group = sorted((row for row in rows if row['data_type'] == kind), key=lambda row: row['id'])
            chosen = random.Random(f'{SEED}-human-{kind}').sample(group, min(10, len(group)))
            for row in chosen:
                writer.writerow({key: row[key] for key in fields if key in row} |
                                {'evidence_episode': row['event_episode'],
                                 'evidence': json.dumps(row['evidence_detail'], ensure_ascii=False),
                                 'verdict': '', 'notes': ''})


def summarize():
    old, new, works = question_sets()
    stages = read(V2 / 'candidates.json') if (V2 / 'candidates.json').exists() else {}
    audits = {label: read(V2 / f'audit-{label}.json') if (V2 / f'audit-{label}.json').exists() else {}
              for label in ('v1', 'v2')}
    audits['v1'] = read(KT / 'quality/audit.json') | audits['v1']
    baseline = read(KT / 'runs/rows-terra-low.json')
    answers = list(read(V2 / 'rows-v2-pilot.json').values()) if (V2 / 'rows-v2-pilot.json').exists() else []
    output = {'seed': SEED, 'works': sorted(works), 'v2_ids': [row['id'] for row in new],
              'candidate_target': len(old), 'candidate_finished': len(stages),
              'yield': yield_summary(list(stages.values())),
              'yield_by_work': {wid: yield_summary([row for row in stages.values() if row['id'].startswith(f'v2-{wid}-')])
                                for wid in sorted(works)},
              'audit': {'v1': audit_summary(old, audits['v1']), 'v2': audit_summary(new, audits['v2'])},
              'accuracy': {'v1': scores(old, baseline), 'v2': scores(new, answers)}}
    RESULTS.mkdir(exist_ok=True)
    write(RESULTS / 'ko-timechara-v2-pilot.json', output)
    human_review(new)
    print(f"집계 저장: 후보 {len(stages)}/{len(old)}, v2 {len(new)}", flush=True)


if __name__ == '__main__':
    import sys
    {'audit': audit_questions, 'evaluate': evaluate, 'summarize': summarize}[sys.argv[1]]()
