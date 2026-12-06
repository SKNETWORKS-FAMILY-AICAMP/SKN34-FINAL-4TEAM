"""운영 모델과 기존 모델의 동일 구성 짝 비교를 집계한다."""
import argparse
import hashlib
import json
from pathlib import Path

from ha_independent import cached_verdicts, fingerprint, independent_record, paired_compare, select_config, summarize
from ha_independent_report import cell, cross_table, metric_table
from ha_metrics import cluster_interval
from ha_terra import CONFIGS, DATA_DIR, OUTPUT, saved_context
from hs_core import dev_test_split, score_ref
from hs_prepare import read_jsonl
from llm import Ledger, Llm
from metrics import sign_test
from run_timechara import TC

RESULT = Path(__file__).resolve().parents[1] / 'results' / 'hp-answer-terra.json'
REPORT = Path.home() / '.hermes/cache/scratch/nb-night/a5-report.md'


def paired_metric(a, b, field, events):
    left, right = {r['id']: r for r in a}, {r['id']: r for r in b}
    differences = [(left[idx][field] - right[idx][field], events[idx]) for idx in sorted(left.keys() & right.keys())
                   if left[idx][field] is not None and right[idx][field] is not None]
    values = [d for d, _ in differences]
    return {'n': len(values), 'delta': sum(values) / len(values) if values else None,
            'interval': cluster_interval(differences), 'clusters': len({event for _, event in differences}),
            **sign_test(values, [0] * len(values))}


def hit_cross(rows, hits):
    result = dict.fromkeys(('hit_correct', 'hit_wrong', 'miss_correct', 'miss_wrong', 'unscored_or_no_context'), 0)
    for row in rows:
        if row['score'] is None or row['id'] not in hits:
            result['unscored_or_no_context'] += 1
            continue
        key = ('hit' if hits[row['id']] else 'miss') + ('_correct' if row['score'] else '_wrong')
        result[key] += 1
    return result


def current_grade(row, answer, grades, template):
    if not answer:
        return None
    judge_hash = fingerprint(row, answer, template) if answer['response'] is not None else 'no_answer'
    return grades.get((row['id'], answer['config'], answer['input_hash'], judge_hash))


def coverage(generated, graded):
    return {'generated': sum(r['response'] is not None for r in generated), 'generate_attempted': len(generated),
            'generate_failed': sum(r['response'] is None for r in generated),
            'judged': sum(r['failure'] != 'not_judged' for r in graded),
            'judge_failed': sum((r['failure'] or '').startswith('judge:') for r in graded)}


def calculate():
    from app.simulation.service import _docs
    from ha_run import load_inputs
    from ha_independent import inputs
    from hs_core import score_ref
    from hs_select import scoring_gold

    corpus, _, rows, _, _, _, stamp = load_inputs()
    _, source, old_answers = inputs()
    base = {r['id']: r for r in read_jsonl(DATA_DIR / 'contexts.jsonl')}
    special = {(r['id'], r['config']): r for r in read_jsonl(DATA_DIR / 'special-contexts.jsonl')}
    extra = {(r['id'], r['config']): r for r in read_jsonl(DATA_DIR / 'extra-contexts.jsonl')}
    strict = {r['id']: {ref for ref, correct in r['judgments'].items() if correct}
              for r in read_jsonl(DATA_DIR.parent / 'hp_search-500/gold-strict.jsonl')}
    recovered = {(r['id'], r['config'], r['fingerprint']): r
                 for r in read_jsonl(DATA_DIR.parent / 'hp-answer-independent/temporal.jsonl')}
    template = (TC / 'data/spatiotemporal_consistency_evaluation_prompt.txt').read_text()
    old_cache = Llm(Ledger(OUTPUT / 'unused.jsonl'), DATA_DIR / 'cache/judges', model='gpt-6.2-sol')
    generated = {(r['id'], r['config']): r for r in read_jsonl(OUTPUT / 'generate.jsonl')}
    judged = {(r['id'], r['config'], r['input_hash'], r['judge_hash']): r for r in read_jsonl(OUTPUT / 'judge.jsonl')}
    dev, test = map(set, dev_test_split(rows))
    characters = {c.id for c in corpus.snapshot(132).cards if c.cardType == 'character'}
    episodes = corpus.episodes()
    gold_by_row = {}
    for row in sorted(rows, key=lambda r: (r['cutoff'], r['id'])):
        if row['type'] not in ('past-only', 'past-presence'):
            continue
        actor = corpus.key_to_id[row['character_key']]
        card = next(c for c in corpus.snapshot(row['cutoff']).cards if c.id == actor)
        own, _ = _docs(card, row['cutoff'])
        gold_by_row[row['id']] = ({score_ref(item['ref']) for item in own},
                                  scoring_gold(strict[row['id']], 'character', row['cutoff'], episodes, actor, characters))
    events = {r['id']: hashlib.sha256(json.dumps([source[r['id']]['question_period'], source[r['id']]['event_summary']],
                                                  ensure_ascii=False).encode()).hexdigest() for r in rows}
    splits = {}
    for name, ids in [('dev', dev), ('test', test)]:
        records, old_records, hits = [], [], {config: {} for config in CONFIGS}
        for row in rows:
            if row['id'] not in ids:
                continue
            idx = row['id']
            if row['type'] in ('past-only', 'past-presence'):
                own_refs, gold = gold_by_row[idx]
            for config in CONFIGS:
                answer = generated.get((idx, config))
                record = current_grade(row, answer, judged, template)
                record = record or {'id': idx, 'type': row['type'], 'config': config, 'score': None,
                                    'temporal': None, 'spatial': None, 'failure': 'not_judged'}
                records.append(record)
                original = old_answers[idx, config]
                recovered_row = recovered.get((idx, config, fingerprint(row, original, template))) if original['response'] else None
                cached = cached_verdicts(row, original, template, old_cache) if original['score'] is None else None
                old_records.append(independent_record(original, recovered_row, cached))
                if row['type'] in ('past-only', 'past-presence'):
                    try:
                        items, _ = saved_context(row, config, base, special, extra, stamp)
                        refs = own_refs | {score_ref(item['ref']) for item in items}
                        hits[config][idx] = bool(refs & gold)
                    except (KeyError, ValueError):
                        pass
        configs = {}
        for config in CONFIGS:
            mine = [r for r in records if r['config'] == config]
            old = [r for r in old_records if r['config'] == config]
            known = [r for r in mine if r['type'] in ('past-only', 'past-presence')]
            attempted = [r for r in generated.values() if r['id'] in ids and r['config'] == config]
            configs[config] = {'summary': summarize(mine), 'paired_vs_luna':
                               {field: paired_metric(mine, old, field, events) for field in ('temporal', 'spatial', 'score')},
                               'known_hit_cross': hit_cross(known, hits[config]),
                               **coverage(attempted, mine)}
        splits[name] = {'configs': configs}
        if name == 'test':
            test_records = records
    complete_dev = all(splits['dev']['configs'][c]['judged'] == 250 for c in CONFIGS)
    selected = select_config({c: splits['dev']['configs'][c]['summary'] for c in CONFIGS}) if complete_dev else None
    if selected:
        selected_rows = [r for r in test_records if r['config'] == selected]
        current_rows = [r for r in test_records if r['config'] == 'current']
        splits['test']['selected_vs_current'] = paired_compare(selected_rows, current_rows, events)
    return {'models': {'answer': 'gpt-6.1-terra', 'reasoning_effort': 'low', 'judge': 'gpt-6.2-sol'},
            'configs': CONFIGS, 'dev_selected': selected, 'splits': splits}


def write_report(result):
    path = REPORT
    original = path.read_text().split('\n## 운영 대사 모델 재측정', 1)[0].rstrip()
    lines = [original, '', '## 운영 대사 모델 재측정', '',
             '`gpt-6.1-terra`와 `reasoning.effort=low`를 별도 캐시로 사용했다. 기존 생성 입력의 모델 외 구성은 저장된 답변 캐시와 일치할 때만 실행하며 불일치는 실패로 둔다. 채점자는 기존 sol 설정이며 시간·공간을 독립 판정하고 공식 점수도 별도로 계산한다.',
             '각 셀은 정답/판정 수=정확도와 Wilson 95%다. 공간 대상은 개발 124·시험 126문항이며, 미생성·미채점·파싱 실패는 각 항목에서 제외한다. 여기는 핵심 7개 구성만 재측정했다.']
    for split, label in [('dev', '개발'), ('test', '시험')]:
        configs = result['splits'][split]['configs']
        summaries = {c: configs[c]['summary'] for c in CONFIGS}
        lines += ['', f'### {label} 실행 분모', '', '| 구성 | 생성 시도 / 대상 | 생성 실패 | 채점 기록 / 대상 | 채점 실패 |',
                  '|---|---:|---:|---:|---:|']
        for config in CONFIGS:
            c = configs[config]
            lines.append(f"| {config} | {c['generate_attempted']}/250 | {c['generate_failed']} | {c['judged']}/250 | {c['judge_failed']} |")
        for metric, title in [('temporal', '시간'), ('spatial', '공간'), ('official', '공식 점수')]:
            lines += ['', f'### {label} {title}', '', metric_table(summaries, metric, configs=CONFIGS)]
        lines += ['', f'### {label} 공간·시간 교차', '', cross_table(summaries, configs=CONFIGS), '',
                  f'### {label} 동일 구성 terra − luna 짝 비교', '',
                  '| 구성 | 항목 | 공동 판정 | 차이 | 사건 묶음 95% | terra만 우위 | luna만 우위 | 부호 p |',
                  '|---|---|---:|---:|---|---:|---:|---:|']
        for config in CONFIGS:
            for field in ('temporal', 'spatial', 'score'):
                pair = configs[config]['paired_vs_luna'][field]
                interval = pair['interval']
                delta = f"{pair['delta']:+.3f}" if pair['delta'] is not None else '—'
                ci = f"[{interval[0]:+.3f}, {interval[1]:+.3f}]" if interval else '—'
                p = f"{pair['p']:.4g}" if pair['n'] else '—'
                lines.append(f"| {config} | {field} | {pair['n']} | {delta} | {ci} | {pair['up']} | {pair['down']} | {p} |")
        lines += ['', f'### {label} 아는 유형의 엄격 근거 적중과 공식 점수', '',
                  '| 구성 | 적중·정답 | 적중·오답 | 미적중·정답 | 미적중·오답 | 미판정·문맥 없음 |',
                  '|---|---:|---:|---:|---:|---:|']
        for config in CONFIGS:
            cross = configs[config]['known_hit_cross']
            lines.append('| ' + ' | '.join([config, *(str(cross[k]) for k in
                         ('hit_correct', 'hit_wrong', 'miss_correct', 'miss_wrong', 'unscored_or_no_context'))]) + ' |')
    if result['dev_selected']:
        comparison = result['splits']['test']['selected_vs_current']
        lines += ['', f"개발 집합에서 사전 고정한 기준으로 선택한 핵심 구성은 **{result['dev_selected']}**다.",
                  f"시험 current 대비 항목별 정확도 차이의 평균은 {comparison['delta']:+.3f}, "
                  f"사건 묶음 95% [{comparison['interval'][0]:+.3f}, {comparison['interval'][1]:+.3f}], "
                  f"문항 기여 부호 p={comparison['p']:.4g}다."]
    else:
        lines += ['', '개발 7개 구성의 250문항 채점이 완료되지 않아 사전 고정 선택과 시험 확증을 하지 않았다.']
    lines += ['', '동일 구성 luna 대비 표는 탐색적 다중 비교다. 부호 검정은 사건 내 상관을 고려하지 않으며, 신뢰구간은 사건별 복원 추출 2,000회다. 근거 교차는 아는 두 유형의 본인 문서 포함 ref 단위 엄격 정답이며 실제 발췌창의 근거 문장 포함을 보장하지 않는다.']
    path.write_text('\n'.join(lines) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', action='store_true')
    args = parser.parse_args()
    result = calculate()
    RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    if args.report:
        write_report(result)
    print('terra 집계 완료')
