"""고정된 시험 답변을 한국어 사건 회차 근거로 재채점한다."""
import argparse
import hashlib
import json
import threading
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Literal

import openai
from pydantic import BaseModel

from ha_independent import fingerprint, inputs
from ha_run import DATA_DIR, append_jsonl
from ha_terra import CONFIGS, MODEL as TERRA_MODEL, OUTPUT as TERRA
from hk_korean import SPATIAL_TYPES, assemble_passage, grouped_stats, replace_temporal_label
from hs_core import dev_test_split
from hs_data import Corpus
from hs_prepare import read_jsonl, save_jsonl
from run_timechara import GEN_TOKENS, JUDGE_SYSTEM, JUDGE_TOKENS, TC, _verdict
from sim_via import adapt, ocx_llm
from timechara import TYPES

ROOT = DATA_DIR.parent
GOLD = ROOT / 'hp_search-500-goldv2'
OUT = ROOT / 'hp-answer-korean'
RESULT = Path(__file__).resolve().parents[1] / 'results/hp-answer-korean.json'
REPORT = Path.home() / '.hermes/cache/scratch/nb-ko/w1-report.md'
MODEL = 'gpt-6.2-sol'
WORKERS = 3
CATEGORIES = ('context_lacks_detail', 'context_has_detail_answer_wrong', 'answer_invents_detail',
              'judge_or_translation_suspect')
DIAGNOSE = ('당신은 인물 답변의 시간 오답 원인을 판정한다. 답변, 사건 회차 기준 원문, 답변 생성 당시의 '
            '시스템 지시와 실제 문맥을 비교하여 category 하나와 짧은 reason 한 줄을 반환하라. '
            '기준 원문과 답이 실제로 일치하면 judge_or_translation_suspect, 답이 문맥에 없는 구체적 사실을 '
            '만들었다면 answer_invents_detail, 필요한 사실이 문맥에 있는데 답이 어긋났다면 '
            'context_has_detail_answer_wrong, 필요한 사실이 문맥에 없고 새 구체적 사실도 만들지 않았다면 '
            'context_lacks_detail을 선택하라. 기준 원문은 정답 판정용이며 문맥에 주어진 것으로 취급하지 마라.')


class Diagnosis(BaseModel):
    category: Literal['context_lacks_detail', 'context_has_detail_answer_wrong', 'answer_invents_detail',
                      'judge_or_translation_suspect']
    reason: str


class Gate:
    def __init__(self):
        self.lock = threading.Lock()
        self.consecutive = self.rate_limits = self.started = 0
        self.stopped = False

    def call(self, method, options):
        with self.lock:
            if self.stopped:
                raise RuntimeError('rate_limit_stop')
            self.started += 1
        try:
            response = method(**adapt(options, MODEL))
        except openai.RateLimitError:
            with self.lock:
                self.rate_limits += 1
                self.consecutive += 1
                self.stopped = self.stopped or self.consecutive >= 3
            raise
        except Exception:
            with self.lock:
                self.consecutive = 0
            raise
        else:
            with self.lock:
                self.consecutive = 0
            return response


def client(gate):
    judge = ocx_llm(OUT / 'cache', OUT / 'cost.jsonl', model=MODEL)
    judge.model, judge.attempts, judge.backoff = MODEL, 1, 0
    inner = judge.client.responses._inner

    class Responses:
        def create(self, **options):
            return gate.call(inner.create, options)

        def parse(self, **options):
            return gate.call(inner.parse, options)

    judge.client.responses = Responses()
    return judge


def load():
    if not (GOLD / 'questions-ko.jsonl').exists():
        raise ValueError('goldv2_missing')
    old_rows, _, _ = inputs()
    old = {row['id']: row for row in old_rows}
    ko = {row['id']: row for row in read_jsonl(GOLD / 'questions-ko.jsonl')}
    if len(old) != 500 or set(old) != set(ko):
        raise ValueError('question_ids_mismatch')
    for idx in old:
        if any(old[idx][key] != ko[idx][key] for key in ('type', 'question', 'summary', 'character_key')):
            raise ValueError('question_content_mismatch')
    test = set(dev_test_split(old_rows)[1])
    template = (TC / 'data/spatiotemporal_consistency_evaluation_prompt.txt').read_text()
    generated = {(r['id'], r['config']): r for r in read_jsonl(TERRA / 'generate.jsonl')}
    judged = {(r['id'], r['config'], r['input_hash'], r['judge_hash']): r for r in read_jsonl(TERRA / 'judge.jsonl')}
    answers, grades = {}, {}
    for idx in sorted(test):
        for config in CONFIGS:
            answer = generated.get((idx, config))
            if not answer:
                continue
            key = fingerprint(old[idx], answer, template) if answer['response'] is not None else 'no_answer'
            answers[idx, config] = answer
            grades[idx, config] = judged.get((idx, config, answer['input_hash'], key))
    return old, ko, test, template, answers, grades


def prepare():
    _, ko, _, _, _, _ = load()
    gold = {row['id']: row for row in read_jsonl(GOLD / 'gold-strict.jsonl')}
    if set(gold) != set(ko) or any(row['failed'] for row in gold.values()):
        raise ValueError('strict_gold_incomplete')
    files = Corpus().files
    rows = []
    for idx in sorted(ko):
        row = ko[idx]
        text = assemble_passage(row['event'], gold[idx]['judgments'], files) if row['type'] != 'future' else None
        rows.append({'id': idx, 'type': row['type'], 'event': row['event'], 'resolution_out': row['resolution_out'],
                     'event_merged': row['event_merged'], 'passage': text,
                     'no_ko_passage': row['type'] != 'future' and text is None})
    OUT.mkdir(parents=True, exist_ok=True)
    save_jsonl(OUT / 'passages.jsonl', rows)
    print('전체 문항', len(rows), '과거 문단 있음', sum(bool(r['passage']) for r in rows),
          '과거 문단 없음', sum(r['type'] != 'future' and not r['passage'] for r in rows), flush=True)


def read_results(path):
    return read_jsonl(path) if path.exists() else []


def jobs(judge):
    old, ko, test, template, answers, grades = load()
    passages = {row['id']: row for row in read_jsonl(OUT / 'passages.jsonl')}
    if set(passages) != set(ko):
        raise ValueError('passage_sample_mismatch')
    previous = {r['hash']: r for r in read_results(OUT / 'temporal.jsonl') if r['temporal'] is not None}
    todo = []
    for config in ('current', *(c for c in CONFIGS if c != 'current')):
        for idx in sorted(test):
            passage, answer = passages[idx]['passage'], answers.get((idx, config))
            if not passage or not answer or answer['response'] is None:
                continue
            row = old[idx]
            label = replace_temporal_label(row['type'], row['temporal_label'], ko[idx]['event'], passage)
            prompt = template.format(agent_name=row['judge_name'], question_0=row['question'],
                                     answer_0=answer['response'], agent_fact_0=label)
            key = judge._path(JUDGE_SYSTEM, prompt, None, JUDGE_TOKENS).stem
            if key not in previous:
                todo.append((idx, config, key, row, answer, label))
    return todo


def execute(work, tasks, path, gate):
    iterator, pending, done_count = iter(tasks), set(), 0
    started, rate_limits = gate.started, gate.rate_limits
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        def fill():
            while len(pending) < WORKERS and not gate.stopped:
                try:
                    task = next(iterator)
                except StopIteration:
                    break
                pending.add(pool.submit(work, task))

        fill()
        while pending:
            completed, pending = wait(pending, return_when=FIRST_COMPLETED)
            for future in completed:
                append_jsonl(path, future.result())
                done_count += 1
            if done_count % 20 == 0 or gate.stopped or done_count == len(tasks):
                print(f'{path.stem}: {done_count}/{len(tasks)}, 호출 {gate.started}, 429 {gate.rate_limits}', flush=True)
            fill()
    append_jsonl(OUT / 'runs.jsonl', {'phase': path.stem, 'queued': len(tasks), 'completed': done_count,
                                      'http_calls': gate.started - started, 'rate_limits': gate.rate_limits - rate_limits,
                                      'stopped': gate.stopped})
    if gate.stopped:
        print('429 연속 3회: 캐시와 결과를 남기고 중단', flush=True)
    return not gate.stopped


def judge_temporal():
    gate = Gate()
    judge = client(gate)
    tasks = jobs(judge)
    print('시간 재채점 예정', len(tasks), flush=True)

    def work(task):
        idx, config, key, row, answer, label = task
        template = (TC / 'data/spatiotemporal_consistency_evaluation_prompt.txt').read_text()
        prompt = template.format(agent_name=row['judge_name'], question_0=row['question'],
                                 answer_0=answer['response'], agent_fact_0=label)
        cached = judge.is_cached(JUDGE_SYSTEM, prompt, max_output_tokens=JUDGE_TOKENS)
        result = {'id': idx, 'config': config, 'hash': key, 'temporal': None, 'failure': None, 'cached': cached}
        try:
            result['temporal'] = _verdict(judge, template, row['judge_name'], row['question'], answer['response'], label)
            if result['temporal'] is None:
                result['failure'] = 'parse'
        except Exception as error:
            result['failure'] = type(error).__name__
        return result

    current = [task for task in tasks if task[1] == 'current']
    others = [task for task in tasks if task[1] != 'current']
    if not execute(work, current, OUT / 'temporal.jsonl', gate):
        return False
    if not diagnose(gate):
        return False
    return execute(work, others, OUT / 'temporal.jsonl', gate)


def records(judge):
    old, ko, test, template, answers, grades = load()
    passages = {row['id']: row for row in read_jsonl(OUT / 'passages.jsonl')}
    temporal = {r['hash']: r for r in read_results(OUT / 'temporal.jsonl') if r['temporal'] is not None}
    records = []
    for idx in sorted(test):
        for config in CONFIGS:
            row, passage = old[idx], passages[idx]
            answer, grade = answers.get((idx, config)), grades.get((idx, config))
            before = grade['temporal'] if grade else None
            after = before
            if passage['passage']:
                after = None
                if answer and answer['response'] is not None:
                    label = replace_temporal_label(row['type'], row['temporal_label'], ko[idx]['event'], passage['passage'])
                    prompt = template.format(agent_name=row['judge_name'], question_0=row['question'],
                                             answer_0=answer['response'], agent_fact_0=label)
                    key = judge._path(JUDGE_SYSTEM, prompt, None, JUDGE_TOKENS).stem
                    after = temporal.get(key, {}).get('temporal')
            records.append({'id': idx, 'config': config, 'type': row['type'], 'old_time': before, 'new_time': after,
                            'spatial': grade['spatial'] if grade else None, 'has_passage': bool(passage['passage']),
                            'resolution_out': passage['resolution_out']})
    return records


def diagnosis_identity(item, answer, passage):
    raw = json.dumps([item['id'], answer['response'], passage, item['old_time'], item['new_time']], ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def completed_diagnoses(rows):
    return {(r['id'], r['hash']) for r in rows if r['category'] in CATEGORIES}


def diagnose(gate=None):
    from ha_run import load_inputs
    from ha_terra import request_for, saved_context

    gate = gate or Gate()
    judge = client(gate)
    candidates = [r for r in records(judge) if r['config'] == 'current' and r['has_passage'] and r['new_time'] == 0]
    _, _, rows, _, _, _, stamp = load_inputs()
    rows = {row['id']: row for row in rows}
    base = {r['id']: r for r in read_jsonl(DATA_DIR / 'contexts.jsonl')}
    _, _, _, _, answers, _ = load()
    passages = {r['id']: r for r in read_jsonl(OUT / 'passages.jsonl')}
    previous = completed_diagnoses(read_results(OUT / 'diagnosis.jsonl'))
    tasks = []
    for item in candidates:
        idx, row = item['id'], rows[item['id']]
        identity = diagnosis_identity(item, answers[idx, 'current'], passages[idx]['passage'])
        try:
            selected, _ = saved_context(row, 'current', base, {}, {}, stamp)
            system, context = request_for(row, 'current', selected)
            expected = hashlib.sha256(json.dumps([TERRA_MODEL, 'low', system, context, GEN_TOKENS],
                                                  ensure_ascii=False).encode()).hexdigest()
            if answers[idx, 'current']['input_hash'] != expected:
                raise ValueError('generation_input_hash_mismatch')
            payload = json.dumps({'system': system, 'context_and_question': context, 'answer': answers[idx, 'current']['response'],
                                  'korean_passage': passages[idx]['passage'], 'english_time_verdict': item['old_time'],
                                  'korean_time_verdict': item['new_time']}, ensure_ascii=False)
            key = judge._path(DIAGNOSE, payload, Diagnosis, 800).stem
            if (idx, key) not in previous:
                tasks.append((idx, row['type'], key, identity, payload, None))
        except Exception as error:
            tasks.append((idx, row['type'], 'context:' + str(idx), identity, None, type(error).__name__))
    print('원인 분류 예정', len(tasks), flush=True)

    def work(task):
        idx, kind, key, identity, payload, error = task
        result = {'id': idx, 'type': kind, 'hash': key, 'identity': identity, 'category': None, 'reason': None,
                  'failure': error, 'cached': False}
        if error:
            return result
        result['cached'] = judge.is_cached(DIAGNOSE, payload, schema=Diagnosis, max_output_tokens=800)
        try:
            answer = judge.ask('diagnosis', DIAGNOSE, payload, schema=Diagnosis, max_output_tokens=800)
            if not answer.reason.strip():
                raise ValueError('empty_reason')
            result.update(category=answer.category, reason=answer.reason.strip().replace('\n', ' '))
        except Exception as failure:
            result['failure'] = type(failure).__name__
        return result

    return execute(work, tasks, OUT / 'diagnosis.jsonl', gate)


def summarize():
    gate = Gate()
    judge = client(gate)
    rows = records(judge)
    old, ko, test, _, answers, _ = load()
    all_passages = read_jsonl(OUT / 'passages.jsonl')
    passages = {r['id']: r for r in all_passages if r['id'] in test}
    candidates = {r['id']: r for r in rows if r['config'] == 'current' and r['has_passage'] and r['new_time'] == 0}
    diagnosis_rows = read_results(OUT / 'diagnosis.jsonl')
    diagnosed = {}
    for result in diagnosis_rows:
        idx = result['id']
        if idx in candidates and result.get('identity') == diagnosis_identity(candidates[idx], answers[idx, 'current'],
                                                                              passages[idx]['passage']):
            if result['category'] in CATEGORIES:
                diagnosed[idx] = result
    categories = {category: {kind: sum(r['category'] == category and r['type'] == kind for r in diagnosed.values())
                             for kind in TYPES} for category in CATEGORIES}
    runs = read_results(OUT / 'runs.jsonl')
    time_rows = read_results(OUT / 'temporal.jsonl')
    expected_time = sum(r['has_passage'] and answers.get((r['id'], r['config']), {}).get('response') is not None for r in rows)
    complete_time = sum(r['has_passage'] and r['new_time'] is not None for r in rows)
    failures = Counter(r['failure'] for r in time_rows + diagnosis_rows if r.get('failure'))
    passages_only = [r for r in passages.values() if r['passage']]
    missing_ids = sorted(r['id'] for r in passages.values() if r['type'] != 'future' and not r['passage'])
    output = {
        'model': MODEL, 'answer_model': TERRA_MODEL, 'workers': WORKERS,
        'test_questions': len(passages), 'configs': list(CONFIGS),
        'denominators': {'all': len(passages), 'available': len(passages_only),
                         'resolved': sum(not r['resolution_out'] for r in passages.values())},
        'passages': {'available': len(passages_only), 'missing': len(missing_ids), 'missing_ids': missing_ids,
                     'all_questions': len(all_passages),
                     'all_past_available': sum(bool(r['passage']) for r in all_passages),
                     'all_past_missing': sum(r['no_ko_passage'] for r in all_passages),
                     'all_max_chars': max((len(r['passage']) for r in all_passages if r['passage']), default=0),
                     'max_chars': max((len(r['passage']) for r in passages_only), default=0),
                     'event_merged': sum(r['event_merged'] for r in passages.values()),
                     'resolution_out': sum(r['resolution_out'] for r in passages.values()),
                     'event_changed': sum(old[idx]['event'] != ko[idx]['event'] for idx in test),
                     'cutoff_changed': sum(old[idx]['cutoff'] != ko[idx]['cutoff'] for idx in test)},
        'scores': grouped_stats(rows, CONFIGS, TYPES),
        'diagnosis': {'target_known': len(candidates), 'classified': len(diagnosed),
                      'unclassified': len(candidates) - len(diagnosed), 'categories': categories,
                      'current_temporal_pending': sum(r['config'] == 'current' and r['has_passage'] and r['new_time'] is None
                                                      for r in rows)},
        'execution': {'temporal_expected': expected_time, 'temporal_complete': complete_time,
                      'temporal_pending': expected_time - complete_time,
                      'baseline_time_missing': sum(r['old_time'] is None for r in rows),
                      'baseline_spatial_missing': sum(r['type'] in SPATIAL_TYPES and r['spatial'] is None for r in rows),
                      'answer_missing': sum(answers.get((r['id'], r['config']), {}).get('response') is None for r in rows),
                      'temporal_records': len(time_rows), 'diagnosis_records': len(diagnosis_rows),
                      'failed_records': sum(failures.values()), 'failures_by_type': dict(failures),
                      'cache_hits': sum(bool(r.get('cached')) for r in time_rows + diagnosis_rows),
                      'cache_files': len(list((OUT / 'cache').glob('*.json'))),
                      'ledger_attempts': len(read_results(OUT / 'calls.jsonl')),
                      'http_calls_finished_runs': sum(r['http_calls'] for r in runs),
                      'rate_limits_finished_runs': sum(r['rate_limits'] for r in runs),
                      'stopped_runs': sum(r['stopped'] for r in runs),
                      'interrupted_runs': sum(bool(r.get('interrupted')) for r in runs)},
    }
    return output


def metric_cell(stat):
    if not stat['n']:
        return f"— (0/{stat['target']})"

    def value(item):
        lo, hi = item['ci']
        return f"{item['correct']}/{stat['n']}={item['rate']:.3f} [{lo:.3f},{hi:.3f}]"

    return (f"{value(stat['old'])} → {value(stat['new'])}; "
            f"{stat['up']}:{stat['down']}, p={stat['p']:.3g} (목표 {stat['target']})")


def report():
    output = summarize()
    RESULT.write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    fixed = REPORT.read_text(encoding='utf-8').split('\n## 결과', 1)[0].rstrip()
    passages, execution, diagnosis = output['passages'], output['execution'], output['diagnosis']
    scores = output['scores']
    lines = [fixed, '', '## 결과', '',
             '영어 라벨의 과거 유형은 지시 문장 다음 `Moment (position: …, speakers: …):`에 영어 원작 장면을 넣는다. '
             '`past-only`에는 그 뒤 영어 `Answer:`도 있어 지시대로 보존했다. '
             '`past-absence`·`past-presence`의 공간 라벨은 부재·현장 존재를 판정하는 별도 영어 문장이다. '
             '미래 라벨은 미래 사건 인지 금지 지시다. `_verdict`는 기존 공개 템플릿과 라벨을 묶어 0/1로 읽으며, '
             '독립 채점은 공간 결과와 관계없이 시간도 판정한다.',
             f"전체 {passages['all_questions']}문항 중 과거 문단 있음 {passages['all_past_available']}문항, "
             f"없음 {passages['all_past_missing']}문항, 최장 {passages['all_max_chars']}자다. "
             f"시험에는 문단 있음 {passages['available']}문항, "
             f"없음 {passages['missing']}문항, 최장 {passages['max_chars']}자다. "
             f"시험의 합본 회차 매핑 {passages['event_merged']}문항, `resolution_out` {passages['resolution_out']}문항, "
             f"기존 대비 사건 회차 변경 {passages['event_changed']}문항, 시점 변경 {passages['cutoff_changed']}문항이다. "
             '채점 기준은 새 사건 회차를, 원인 분류의 문맥은 기존 생성 입력을 그대로 사용한다.',
             '각 셀은 영어 → 한국어의 정답/공동 판정 수와 비율 [Wilson 95%]; '
             '0→1:1→0, 양측 부호 p, 목표 수다. 판정 실패는 공동 분모에서 제외한다.',
             '', '### 표 1. 전체 250문항: 영어 대 한국어', '',
             '| 구성 | 유형 | 시간 | 공간 | 공식 |', '|---|---|---|---|---|']
    for config in CONFIGS:
        for kind in ('all', *TYPES):
            group = scores['all'][config][kind]
            lines.append('| ' + ' | '.join([config, kind, *(metric_cell(group[m]) for m in ('temporal', 'spatial', 'official'))]) + ' |')
    lines += ['', '### 표 2. 분모별 비교', '', '| 분모 | 구성 | 유형 | 시간 | 공간 | 공식 |', '|---|---|---|---|---|---|']
    for denominator in ('available', 'resolved'):
        for config in CONFIGS:
            for kind in ('all', *TYPES):
                group = scores[denominator][config][kind]
                lines.append('| ' + ' | '.join([denominator, config, kind,
                                                *(metric_cell(group[m]) for m in ('temporal', 'spatial', 'official'))]) + ' |')
    primary = scores['all']['current']['all']['official']
    lines += ['', f"유일한 확증 비교는 `current` 전체 공식 점수: {metric_cell(primary)}.",
              '', '### 표 3. current 시간 오답 원인 분류', '',
              '| 분류 | past-only | past-absence | past-presence | 합계 |', '|---|---:|---:|---:|---:|']
    for category, counts in diagnosis['categories'].items():
        values = [counts[k] for k in ('past-only', 'past-absence', 'past-presence')]
        lines.append('| ' + ' | '.join([category, *(str(v) for v in values), str(sum(values))]) + ' |')
    lines += ['', f"확인된 대상 {diagnosis['target_known']}문항 중 분류 {diagnosis['classified']}, "
              f"미분류 {diagnosis['unclassified']}; `current`의 한국어 시간 판정 대기 {diagnosis['current_temporal_pending']}건.",
              '', '## 호출·실패·캐시', '',
              f"시간 재채점 완료 {execution['temporal_complete']}/{execution['temporal_expected']}건, "
              f"대기 {execution['temporal_pending']}건. 기록된 실패 {execution['failed_records']}건 "
              f"({json.dumps(execution['failures_by_type'], ensure_ascii=False)}). 기존 답변 없음 {execution['answer_missing']}건, "
              f"기존 시간 판정 없음 {execution['baseline_time_missing']}건, 기존 공간 판정 없음 {execution['baseline_spatial_missing']}건. "
              f"완료된 실행의 실제 HTTP 요청 {execution['http_calls_finished_runs']}회, "
              f"호출 장부 {execution['ledger_attempts']}회, 429 {execution['rate_limits_finished_runs']}회, "
              f"429 연속 중단 {execution['stopped_runs']}회. 캐시 적중 기록 {execution['cache_hits']}건, "
              f"캐시 파일 {execution['cache_files']}개. 동시 요청은 최대 3개이고 429가 연속 3회 나오면 중단한다. "
              f"중단 조건 개선을 위한 수동 재시작 {execution['interrupted_runs']}회. "
              '장부는 HTTP 시작 전 기록되므로 중단 시 실제 호출보다 클 수 있다.',
              '', '## 한계', '',
              '엄격 정답은 기존 문서 단위 모델 판정이며 문단을 완전히 복원해도 사건의 유일한 정답 근거라는 보장은 없다. '
              '`past-only`의 영어 Answer와 공간 라벨은 남으므로 언어 효과만 분리한 비교가 아니다. '
              '한국어 문단이 없으면 이전 영어 판정을 유지하고 원인 분류에서는 제외한다. '
              '합본과 범위 밖 매핑의 불확실성은 별도 분모로 제시했다. '
              '부호 검정과 Wilson 구간은 사건 내 상관을 보정하지 않으며, 원인 분류는 단일 모델의 탐색적 판단이다. '
              '미완료·실패를 성공이나 0점으로 대체하지 않았고, 원인 분류 대상도 완료된 시간 판정에 한정된다.',
              '', '## 재현', '', '```sh', 'cd backend/ai-service',
              "uv run --locked --extra dev python -m pytest -m 'not integration' eval/novelbrain/hp_search/test_hk_korean.py -q",
              'HP_SEARCH_DATASET=500 uv run --locked --extra dev python eval/novelbrain/hp_search/hk_pipeline.py prepare',
              'HP_SEARCH_DATASET=500 uv run --locked --extra dev python eval/novelbrain/hp_search/hk_pipeline.py judge',
              'HP_SEARCH_DATASET=500 uv run --locked --extra dev python eval/novelbrain/hp_search/hk_pipeline.py diagnose',
              'HP_SEARCH_DATASET=500 uv run --locked --extra dev python eval/novelbrain/hp_search/hk_pipeline.py report',
              '```', '', 'W1_DONE']
    REPORT.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('집계와 보고서 저장 완료', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('phase', choices=('prepare', 'judge', 'diagnose', 'report'))
    args = parser.parse_args()
    if args.phase == 'prepare':
        prepare()
    elif args.phase == 'judge':
        judge_temporal()
    elif args.phase == 'diagnose':
        diagnose()
    else:
        report()
