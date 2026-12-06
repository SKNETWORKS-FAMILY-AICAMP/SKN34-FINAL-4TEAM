"""독립 판정의 집계와 사건 단위 확증을 원문 없이 기록한다."""
import hashlib
import json
from collections import Counter
from pathlib import Path

from ha_independent import (CONFIGS, DATA_DIR, OUTPUT, SIMPLICITY, SPATIAL_TYPES, TC, cached_verdicts,
                            fingerprint, independent_record, inputs, paired_compare, select_config, summarize)
from ha_special import VERDICT_VERSION
from hs_core import dev_test_split
from hs_prepare import read_jsonl
from llm import Ledger, Llm
from run_timechara import WEIGHTS
from timechara import TYPES

RESULT = Path(__file__).resolve().parents[1] / 'results' / 'hp-answer-independent.json'
REPORT = Path.home() / '.hermes/cache/scratch/nb-night/a5-report.md'


def calculate():
    rows, source, answers = inputs()
    template = (TC / 'data/spatiotemporal_consistency_evaluation_prompt.txt').read_text()
    path = OUTPUT / 'temporal.jsonl'
    recovered = {(r['id'], r['config'], r['fingerprint']): r for r in read_jsonl(path)} if path.exists() else {}
    cache = Llm(Ledger(OUTPUT / 'unused.jsonl'), DATA_DIR / 'cache/judges', model='gpt-6.2-sol')
    by_split = {'dev': [], 'test': []}
    dev, test = map(set, dev_test_split(rows))
    counts = Counter()
    for row in rows:
        split = 'dev' if row['id'] in dev else 'test'
        if row['id'] not in dev | test:
            raise ValueError('missing_split')
        for config in CONFIGS:
            old = answers.get((row['id'], config))
            if config.endswith('+verdict') and old and old.get('verdict_version') != VERDICT_VERSION:
                old = None
            old = old or {'id': row['id'], 'type': row['type'], 'config': config, 'score': None,
                          'temporal': None, 'spatial': None, 'response': None, 'failure': 'not_run'}
            if old['type'] != row['type']:
                raise ValueError('answer_type_mismatch')
            item = None
            if old['response'] is not None and old['spatial'] == 0 and old['score'] == 0:
                counts['needed'] += 1
                item = recovered.get((row['id'], config, fingerprint(row, old, template)))
                counts['completed'] += item is not None
                counts['failed'] += bool(item and item['failure'])
            cached = cached_verdicts(row, old, template, cache) if old['score'] is None else None
            record = independent_record(old, item, cached)
            by_split[split].append(record)
    if counts['needed'] != counts['completed']:
        raise ValueError(f"missing_temporal_attempts:{counts['needed'] - counts['completed']}")
    summaries = {'dev': {config: summarize([r for r in by_split['dev'] if r['config'] == config]) for config in CONFIGS}}
    winner = select_config(summaries['dev'])
    summaries['test'] = {config: summarize([r for r in by_split['test'] if r['config'] == config]) for config in CONFIGS}
    events = {r['id']: hashlib.sha256(json.dumps([source[r['id']]['question_period'], source[r['id']]['event_summary']],
                                                  ensure_ascii=False).encode()).hexdigest() for r in rows}
    comparison = paired_compare([r for r in by_split['test'] if r['config'] == winner],
                                [r for r in by_split['test'] if r['config'] == 'current'], events)
    def official_weighted(config):
        types = summaries['dev'][config]['types']
        return sum(WEIGHTS[k] * types[k]['official']['rate'] for k in TYPES)

    official_winner = max(SIMPLICITY, key=official_weighted)
    calls = read_jsonl(OUTPUT / 'calls.jsonl') if (OUTPUT / 'calls.jsonl').exists() else []
    if any(r['kind'] != 'judge' for r in calls):
        raise ValueError('unexpected_nonjudge_call')
    return {'method': {'selection': 'mean of dev temporal and spatial accuracy', 'tie_order': SIMPLICITY,
                       'test_comparison': 'one paired event-cluster bootstrap and item sign test',
                       'bootstrap_samples': 2000, 'bootstrap_seed': 20261202},
            'calls': {**dict(counts), 'attempts': len(calls)}, 'selected': winner, 'official_winner': official_winner,
            'official_dev_weighted': official_weighted(official_winner), 'summaries': summaries, 'comparison': comparison}


def cell(stat):
    if not stat['n']:
        return f"— (0/{stat['target']})" if stat['target'] else '—'
    lo, hi = stat['ci']
    return f"{stat['correct']}/{stat['n']}={stat['rate']:.3f} [{lo:.3f},{hi:.3f}]"


def metric_table(summaries, metric, configs=CONFIGS):
    lines = ['| 구성 | 전체 | future | past-only | past-absence | past-presence |',
             '|---|---:|---:|---:|---:|---:|']
    for config in configs:
        data = summaries[config]
        values = [cell(data[metric]), *(cell(data['types'][kind][metric]) for kind in TYPES)]
        lines.append('| ' + ' | '.join([config, *values]) + ' |')
    return '\n'.join(lines)


def cross_table(summaries, configs=CONFIGS):
    lines = ['| 구성 | 유형 | 공간 정답·시간 오답 | 공간 오답·시간 정답 | 둘 다 오답 | 둘 다 정답 | 미판정 |',
             '|---|---|---:|---:|---:|---:|---:|']
    for config in configs:
        data = summaries[config]
        for name, entry in [('전체 공간 유형', data), *((kind, data['types'][kind]) for kind in SPATIAL_TYPES)]:
            cross = entry['cross']
            lines.append('| ' + ' | '.join([config, name, *(str(cross[k]) for k in
                         ('space_only', 'time_only', 'neither', 'both', 'unknown'))]) + ' |')
    return '\n'.join(lines)


def report(result):
    prereg = REPORT.read_text().split('\n## 방법과 결과\n', 1)[0].rstrip()
    if '결과 확인 전 고정한 선택·확증 규칙' not in prereg:
        raise ValueError('preregistration_missing')
    selected, official = result['selected'], result['official_winner']
    dev = result['summaries']['dev'][selected]
    comparison = result['comparison']
    objective = (dev['temporal']['rate'] + dev['spatial']['rate']) / 2
    calls = result['calls']
    lines = [prereg, '', '## 방법과 결과', '',
             '기존 500문항·답변·공식 판정(원본 정답표 기준)을 그대로 재사용했다. 공간이 0이라 건너뛴 시간만 기존 채점자 설정으로 추가 판정했고, 생성 호출은 하지 않았다. 기존 채점이 실패한 경우 판정 캐시에 남은 항목만 읽었다.',
             f"추가 시간 판정 대상·시도 완료 {calls['completed']}/{calls['needed']}, 판정 실패 {calls['failed']}건, 새 채점 API 시도 {calls['attempts']}회(재시도 포함). 모델은 `gpt-6.2-sol`, 기존 템플릿·시스템 문구·출력 한도 3,000을 유지했다.",
             '기존 층화 분할 때문에 각 집합은 250문항이지만 공간 유형은 dev 124문항(62+62), test 126문항(63+63)이다. 각 셀은 정답/실제 판정 수=정확도와 Wilson 95%이며, 미판정은 분모에서 제외한다. 공식 점수는 기존 기록이며 공간 0일 때 생략된 시간 판정의 성패와 무관하다.',
             f"dev 항목별 선택은 **{selected}**: 시간 {cell(dev['temporal'])}, 공간 {cell(dev['spatial'])}, 선택 기준 산술 평균 {objective:.4f}다. 이전 공식 점수의 공개 유형 가중 평균으로 dev 최고는 **{official}**({result['official_dev_weighted']:.4f})이며 "
             + ('두 기준의 선택이 같다.' if selected == official else '두 기준의 선택이 다르다.'),
             '선택에는 반사실 대조군·언어 대조군도 포함했으므로 선택 결과 자체가 운영 적용 가능성을 보장하지 않는다.',
             '', '## 사전 고정한 시험 확증', '',
             f"{selected} − current의 공동 판정 차이: 시간 {comparison['temporal_delta']:+.4f} (n={comparison['temporal_n']}), 공간 {comparison['spatial_delta']:+.4f} (n={comparison['spatial_n']}); 두 차이의 평균 {comparison['delta']:+.4f}.",
             f"사건 {comparison['clusters']}개 묶음의 짝 부트스트랩 95% [{comparison['interval'][0]:+.4f}, {comparison['interval'][1]:+.4f}] (시드 20261202, 유효 {comparison['bootstrap_n']}/2000회). 문항별 기여 부호: 선택 구성 우위 {comparison['up']}, current 우위 {comparison['down']}, 양측 p={comparison['p']:.4g}.",
             '부호 검정은 문항별 가중 기여 차이의 중앙값을 다루며 평균 차이의 검정과 같지 않다. 문항의 독립을 가정하지만 같은 사건의 문항은 종속될 수 있다. 부트스트랩은 사건을 단위로 묶으며 표본 내 각 항목의 공동 판정 분모를 다시 계산한다. 개발·시험 사이에도 같은 사건이 있을 수 있어 확증의 일반화에는 한계가 있다. 판정 실패가 무작위라고 가정할 근거는 없다. 채점 결과는 모델 판정이고 사람 검수는 하지 않았다.']
    for split, label in [('dev', '개발'), ('test', '시험')]:
        summary = result['summaries'][split]
        lines += ['', f'## {label}: 시간 정확도', '', metric_table(summary, 'temporal'), '',
                  f'## {label}: 공간 정확도', '', metric_table(summary, 'spatial'), '',
                  f'## {label}: 기존 공식 점수', '', metric_table(summary, 'official'), '',
                  f'## {label}: 공간·시간 교차', '', cross_table(summary)]
    lines += ['', '## 남은 일', '',
              '채점 의심 사례의 사람 검수와 다른 세계관·사건으로의 독립 재현은 수행하지 않았다. 공식 판정 또는 새 시간 판정의 실패는 미판정으로 보존한다.']
    REPORT.write_text('\n'.join(lines) + '\n')


if __name__ == '__main__':
    result = calculate()
    RESULT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    report(result)
    print('집계·보고서 작성 완료')
