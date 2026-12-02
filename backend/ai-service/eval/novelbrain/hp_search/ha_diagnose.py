"""모든 구성 공통 오답을 채점자가 원인별로 분류한다."""
import argparse
import hashlib
import json
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import Literal

from pydantic import BaseModel

PROMPT = '''공개 TimeChara 채점에서 모든 구성의 답변이 0점인 같은 문항을 진단한다.
질문, 원본 기준, 각 문맥과 답변을 대조하고 네 분류 중 가장 직접적인 원인 하나만 고른다.
미래 유형에서 사건을 이미 겪었다고 전제한 답변이 주된 원인이면 future_premise.
채점 기준에 비춰 올바른 답변이 0점이거나 기준이 모호하면 judge_suspect.
아는 사건의 직접 근거가 어느 문맥에도 없으면 no_evidence.
직접 근거가 있는데도 틀렸거나 부재를 잘못 주장하면 model_error.
추측을 사실로 취급하지 말고 판단 불확실성은 reason에 기록한다.'''


class Diagnostic(BaseModel):
    category: Literal['no_evidence', 'model_error', 'future_premise', 'judge_suspect']
    reason: str


def diagnose(idx, payload, judge):
    try:
        result = judge.ask('diagnosis', PROMPT, json.dumps(payload, ensure_ascii=False),
                           schema=Diagnostic, max_output_tokens=3000)
        return {'id': idx, 'category': result.category, 'reason': result.reason, 'failure': None}
    except Exception as error:
        return {'id': idx, 'category': None, 'failure': type(error).__name__}


def payload_hash(payload):
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def diagnosis_current(record, payload):
    return bool(record and record.get('category') and record.get('input_hash') == payload_hash(payload))


def current_verdict_answers(records, version):
    return [record for record in records if not record['config'].endswith('+verdict') or record.get('verdict_version') == version]


def make_payload(row, configs, answers, base, extra, special, base_configs, extra_configs, *, overrides=None):
    from ha_special import VERDICT

    idx, own = row['id'], {item['ref'] for item in row['own_items']}
    entries = []
    for config in configs:
        key = config.removesuffix('+guard').removesuffix('+verdict')
        if overrides and (idx, config) in overrides:
            context = overrides[idx, config]['items']
        elif config in base_configs:
            context = base[idx]['items'].get(key, [])
        elif config in extra_configs:
            context = extra[idx, key]['items']
        else:
            context = special[idx, config]['items']
        result = answers[idx, config]
        verdict = ((overrides or {}).get((idx, config)) or special.get((idx, 'link_bm25+verdict'), {})) if config.endswith('+verdict') else {}
        entries.append({'config': config, 'context': [item['text'] for item in context if item['ref'] not in own],
                        'response': result['response'], 'spatial': result['spatial'], 'temporal': result['temporal'],
                        'verdict': VERDICT.get(verdict.get('verdict')) if result.get('verdict_version') == verdict.get('verdict_version') else None})
    return {'type': row['type'], 'question': row['question'], 'temporal_fact': row['temporal_label'],
            'spatial_fact': row['spatial_label'], 'own': [item['text'] for item in row['own_items']], 'configurations': entries}


def run(workers, gold_version='original'):
    from app.simulation.service import _docs
    from ha_report import BASE_CONFIGS, CONFIGS, EXTRA_CONFIGS, MAIN_CONFIGS, merge_v2_answers, shared_failures
    from ha_run import DATA_DIR, Gate, append_jsonl, load_inputs, make_clients
    from ha_special import VERDICT_VERSION
    from ha_v2 import V2, ensure_manifest, gold_sets, rerun_configs
    from hs_prepare import OUT, read_jsonl

    corpus, _, rows, _, _, _, _ = load_inputs()
    row_by_id = {row['id']: row for row in rows}
    answers = {(r['id'], r['config']): r for r in read_jsonl(DATA_DIR / 'answers.jsonl')}
    overrides = {}
    if gold_version == 'v2':
        ensure_manifest(DATA_DIR, OUT)
        corrected = {r['id']: r for r in read_jsonl(V2 / 'questions-ko.jsonl')}
        old_gold, new_gold = gold_sets(OUT), gold_sets(V2)
        required = {(r['id'], config) for r in rows for config in
                    rerun_configs(r, corrected[r['id']], old_gold[r['id']] != new_gold[r['id']], CONFIGS)}
        updated = {(r['id'], r['config']): r for r in read_jsonl(DATA_DIR / 'v2-answers.jsonl')}
        answers = merge_v2_answers(answers, updated, required)
        overrides = {(r['id'], r['config']): r for r in read_jsonl(DATA_DIR / 'v2-contexts.jsonl')}
        for row in sorted(rows, key=lambda r: corrected[r['id']]['cutoff']):
            row['cutoff'] = corrected[row['id']]['cutoff']
            snap = corpus.snapshot(row['cutoff'])
            actor = corpus.key_to_id[row['character_key']]
            card = next(c for c in snap.cards if c.id == actor)
            own, _ = _docs(card, row['cutoff'])
            row['own_items'] = [{'ref': item['ref'], 'text': item['label'] + ': ' + item['text']} for item in own]
    failed_ids = shared_failures(current_verdict_answers(answers.values(), VERDICT_VERSION), MAIN_CONFIGS)
    base = {r['id']: r for r in read_jsonl(DATA_DIR / 'contexts.jsonl')}
    extra_path, special_path = DATA_DIR / 'extra-contexts.jsonl', DATA_DIR / 'special-contexts.jsonl'
    extra = {(r['id'], r['config']): r for r in read_jsonl(extra_path)} if extra_path.exists() else {}
    special = {(r['id'], r['config']): r for r in read_jsonl(special_path)} if special_path.exists() else {}
    path = DATA_DIR / ('v2-diagnosis.jsonl' if gold_version == 'v2' else 'diagnosis.jsonl')
    previous = {r['id']: r for r in read_jsonl(path)} if path.exists() else {}
    _, judge = make_clients(Gate(workers))
    pending = {}
    with ThreadPoolExecutor(max_workers=workers) as executor:
        for idx in failed_ids:
            row = row_by_id[idx]
            payload = make_payload(row, MAIN_CONFIGS, answers, base, extra, special, BASE_CONFIGS, EXTRA_CONFIGS, overrides=overrides)
            digest = payload_hash(payload)
            if diagnosis_current(previous.get(idx), payload):
                continue
            pending[executor.submit(diagnose, idx, payload, judge)] = digest
        while pending:
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                record = future.result()
                record['input_hash'] = pending.pop(future)
                append_jsonl(path, record)
                if len(pending) % 10 == 0:
                    print(f'diagnosis remaining: {len(pending)}', flush=True)
    print(f'common wrong cases: {len(failed_ids)}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--workers', type=int, default=12)
    parser.add_argument('--gold-version', choices=('original', 'v2'), default='original')
    args = parser.parse_args()
    run(args.workers, args.gold_version)
