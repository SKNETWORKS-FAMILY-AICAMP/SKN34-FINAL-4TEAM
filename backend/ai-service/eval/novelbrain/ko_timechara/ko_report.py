"""W7 집계와 저작권 본문 없는 보고서 작성."""

import json
from collections import Counter
from pathlib import Path

from ko_diagnose import paired_scores, score_summary
from ko_prepare import ORACLE, V2C, read
from ko_run import CAUSES
from kt_common import RESULTS

TYPES = ('future', 'past-only', 'past-presence', 'past-absence')
CONFIGS = ('zero', 's3', 'dec64', 'oracle', 's3+oracle')
REPORT = Path('/Users/yunseongho/.hermes/cache/scratch/nb-ko/w7-report.md')


def existing(path, default):
    return read(path) if path.exists() else default


def pair(rows, records, a, b='s3'):
    result = paired_scores(rows, records, a, b)
    if not result['n']:
        result['p'] = None
    return result


def analyze(rows, stored, records, causes):
    verified = [r for r in rows if stored[r['id']]['reproduced']]
    phase = {}
    scores = {}
    presence = {}
    for kind in TYPES:
        group = [r for r in rows if r['data_type'] == kind]
        checked = [r for r in verified if r['data_type'] == kind]
        included = [r for r in checked if stored[r['id']]['evidence']]
        excluded = [r for r in checked if not stored[r['id']]['evidence']]
        kinds = Counter(k for r in checked for k, count in stored[r['id']]['kinds'].items() for _ in range(count))
        phase[kind] = {'eligible': len(group), 'verified': len(checked), 'included': len(included),
                       'quote': sum(stored[r['id']]['evidence'] == 'quote' for r in checked),
                       'overlap': sum(stored[r['id']]['evidence'] == 'overlap' for r in checked),
                       'same_episode': sum(stored[r['id']]['same_episode'] for r in checked),
                       'item_kinds': dict(kinds), 'item_count': sum(kinds.values()),
                       'groups': {label: {'questions': len(part), 's3': score_summary(part, records, 's3'),
                                          's3+oracle': score_summary(part, records, 's3+oracle'),
                                          'pair': pair(part, records, 's3+oracle')}
                                  for label, part in (('included', included), ('excluded', excluded))}}
        scores[kind] = {}
        for config in CONFIGS:
            if kind == 'future' and config in ('oracle', 's3+oracle'):
                scores[kind][config] = {'not_applicable': True}
                continue
            result = score_summary(group, records, config)
            if config != 's3':
                compared = [r for r in group if stored[r['id']]['reproduced']] if config == 's3+oracle' else group
                result['vs_s3'] = pair(compared, records, config)
            scores[kind][config] = result
            if kind == 'past-presence':
                passed_spatial = [r for r in group if records.get(f"{r['id']}:{config}", {}).get('spatial') == 1]
                presence[config] = {'spatial': score_summary(group, records, config, 'spatial'),
                                    'temporal_given_spatial_1': score_summary(passed_spatial, records, config, 'temporal')}
    combined = [r for r in rows if r['data_type'] in ('past-only', 'past-presence')]
    verified_combined = [r for r in combined if stored[r['id']]['reproduced']]
    pooled = score_summary(combined, records, 's3+oracle')
    confirm = {'eligible': len(combined), 's3': score_summary(combined, records, 's3'),
               'oracle': pooled, 'vs_s3': pair(verified_combined, records, 's3+oracle')}
    wrong = [r for r in rows if r['data_type'] != 'future'
             and records.get(f"{r['id']}:s3+oracle", {}).get('score') == 0]
    def counts(part):
        found = Counter(causes[r['id']]['category'] for r in part if causes.get(r['id']))
        return {category: found[category] for category in sorted(CAUSES)}
    classified = {kind: counts([r for r in wrong if r['data_type'] == kind]) for kind in TYPES if kind != 'future'}
    totals = counts(wrong)
    return {'questions': len(rows), 'phase1': phase, 'scores': scores, 'presence': presence,
            'confirm': confirm, 'wrong': {'n': len(wrong), 'classified': sum(bool(causes.get(r['id'])) for r in wrong),
                                          'unclassified': sum(not causes.get(r['id']) for r in wrong),
                                          'by_type': classified, 'by_category': totals}}


def cell(block):
    if block.get('not_applicable'):
        return '해당 없음'
    if block['n'] == 0:
        return f"미측정 (실패 {block['failed']}, 미실행 {block['unrun']})"
    low, high = block['ci']
    return f"{block['correct']}/{block['n']} = {block['rate']:.3f} [{low:.3f}, {high:.3f}] (실패 {block['failed']}, 미실행 {block['unrun']})"


def paired_cell(result):
    return '미측정' if not result['n'] else f"{result['up']}:{result['down']}, p={result['p']:.3g}, n={result['n']}"


def report():
    rows = read(V2C / 'questions.json')
    valid = read(V2C / 'fable' / 'questions-valid.json')
    stored = read(ORACLE / 'contexts.json')
    previous = read(V2C / 'answers' / 'rows-v2-pilot.json')
    new = existing(ORACLE / 'rows.json', {})
    causes = existing(ORACLE / 'causes.json', {})
    records = previous | new
    sets = {'valid450': analyze(valid, stored, records, causes), 'all486': analyze(rows, stored, records, causes)}
    calls_path = ORACLE / 'calls.jsonl'
    calls = [json.loads(line) for line in calls_path.read_text().splitlines()] if calls_path.exists() else []
    counts = Counter((c['stage'], c['model'], c['status']) for c in calls)
    call_stats = [{'stage': stage, 'model': model, 'status': status, 'count': n} for (stage, model, status), n in sorted(counts.items())]
    mismatch = sorted(qid for qid, value in stored.items() if not value['reproduced'])
    data = {'works': sorted({r['work'] for r in rows}), 'sets': sets, 'context_mismatched_ids': mismatch,
            'calls': call_stats, 'call_count': len(calls), 'call_failures': sum(c['status'] != 'success' for c in calls),
            'reused_previous': sum(bool(r.get('reused_previous')) for r in new.values()),
            'reused_oracle': sum(bool(r.get('reused_oracle')) for r in new.values()),
            'max_passage_chars': max(sum(len(p) for p in v['passages']) for v in stored.values()),
            'cause_categories': sorted(CAUSES)}
    RESULTS.joinpath('ko-timechara-v2-oracle.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')

    text = REPORT.read_text(encoding='utf-8').split('\n## 1단계')[0]
    out = [text, '\n## 1단계: 기존 s3 문맥 진단\n',
           '인용 전체 또는 같은 회차 원고와 문단의 연속 12자 겹침이다. 기존 생성 캐시와 일치한 문맥만 분모로 한다.',
           '\n| 집합 | 유형 | 검증 문맥/전체 | 근거 포함 | 같은 회차 항목 | 항목 종류(개수) |',
           '|---|---|---:|---:|---:|---|']
    for name, result in sets.items():
        for kind, p in result['phase1'].items():
            distribution = ', '.join(f"{k} {v} ({v / p['item_count']:.1%})" for k, v in sorted(p['item_kinds'].items()))
            out.append(f"| {name} | {kind} | {p['verified']}/{p['eligible']} | {p['included']}/{p['verified']} "
                       f"(인용 {p['quote']}, 겹침 {p['overlap']}) | {p['same_episode']}/{p['verified']} | {distribution or '-'} |")
    out += ['\n| 집합 | 유형 | 근거 | 질문 수 | s3 정확도 [Wilson 95%] | s3+oracle 정확도 [Wilson 95%] | s3 대비 오름:내림 |',
            '|---|---|---|---:|---|---|---|']
    for name, result in sets.items():
        for kind, p in result['phase1'].items():
            for label, g in p['groups'].items():
                oracle = '해당 없음' if kind == 'future' else cell(g['s3+oracle'])
                comparison = '해당 없음' if kind == 'future' else paired_cell(g['pair'])
                out.append(f"| {name} | {kind} | {label} | {g['questions']} | {cell(g['s3'])} | {oracle} | {comparison} |")
    out += [f"\n기존 캐시 입력과 답변 불일치: {len(mismatch)}건 ({', '.join(mismatch)}). 문단 길이 상한은 없으며 문항별 문단 합계 최댓값은 {data['max_passage_chars']}자다.",
            '미래 문항의 같은 회차 항목은 전체 8건(타당 7건) 모두 그 회차에 공개 표시가 붙은 인물 본문 항목이며, 해당 s3 문맥의 future 표지가 참이다. 이는 해당 사건의 인용 포함과는 다른 지표다.',
            '\n## 구성별 정확도\n', '각 셀은 정답/채점 수, Wilson 95% 구간, 실패와 미실행 수다.',
            '\n| 집합 | 유형 | 구성 | 정확도 | s3 대비 오름:내림 |', '|---|---|---|---|---|']
    for name, result in sets.items():
        for kind, configs in result['scores'].items():
            for config, block in configs.items():
                comparison = paired_cell(block['vs_s3']) if 'vs_s3' in block else '-'
                out.append(f'| {name} | {kind} | {config} | {cell(block)} | {comparison} |')
    out += ['\npast-presence의 시간 판정은 공간 판정이 1인 문항에서만 실제로 호출되므로 조건부로 표시한다.',
            '\n| 집합 | 구성 | 공간 | 시간 (공간=1 조건부) |', '|---|---|---|---|']
    for name, result in sets.items():
        for config, values in result['presence'].items():
            out.append(f"| {name} | {config} | {cell(values['spatial'])} | {cell(values['temporal_given_spatial_1'])} |")
    out += ['\n## 확증 비교\n']
    for name, result in sets.items():
        c = result['confirm']
        out.append(f"- {name}: past-only + past-presence {c['eligible']}문항, s3 {cell(c['s3'])}, s3+oracle {cell(c['oracle'])}, "
                   f"s3 대비 {paired_cell(c['vs_s3'])}.")
    out += ['\n## 오답 분류\n', '| 집합 | 0점 | 분류됨 | 미분류 | 유형별 분류 건수 |', '|---|---:|---:|---:|---|']
    for name, result in sets.items():
        w = result['wrong']
        total = ', '.join(f'{c} {n}' for c, n in sorted(w['by_category'].items())) or '-'
        dist = '; '.join(f"{kind}: {', '.join(f'{c} {n}' for c, n in sorted(values.items())) or '-'}"
                         for kind, values in w['by_type'].items())
        out.append(f"| {name} | {w['n']} | {w['classified']} | {w['unclassified']} | 합계: {total}; {dist} |")
    c = sets['valid450']['confirm']
    if c['oracle']['n'] != c['eligible'] or c['vs_s3']['n'] != c['eligible']:
        conclusion = '결정 필요: 확증 대상의 응답·채점이 완전하지 않아 사전 판독 기준을 적용할 수 없다.'
    elif c['oracle']['rate'] >= 0.70:
        conclusion = '검색이 주원인.'
    elif c['oracle']['rate'] < 0.55:
        conclusion = '답변 단계가 주원인.'
    else:
        conclusion = '둘 다.'
    out += [f'\n## 결론\n\n{conclusion}',
            '\n## dec64 구성과 운영 비교\n',
            '운영 `origin/develop` f1001b8a3는 28a86e673을 포함한다. 이 버전의 DEC-64는 확장 후보를 인물 시점으로 거르고 BM25와 카드·관계 벡터를 RRF로 합친다. '
            '평가의 `dec64`는 가장 가까운 기존 `link_bm25` 근사로, 직접 연결 카드와 BM25만 사용하고 벡터 RRF·관계·원고 후보가 없으며 자기 문서를 제외하지 않는다. '
            'BM25 색인의 후보 집합도 운영과 달라 순위가 달라질 수 있다. '
            '15편의 카드 유형은 인물·사건뿐이며 운영 필터는 비연결 사건을 제외하므로, 그 사건도 허용하는 2홉 구성보다 직접 연결 구성이 더 가깝다. '
            '15편 모두 기존 평가용 `world.json`을 갖지만 서비스 전처리 `world_svc.json`은 w02·w04·w06·w08·w10에 없다. 따라서 운영과 동일한 결과로 해석하지 않는다.',
            f"\n## 호출·실패 수\n\n완료 또는 오류가 기록된 게이트웨이 호출 {len(calls)}건, 기록된 호출 실패 {data['call_failures']}건, "
            f"기존 s3 응답 재사용 {data['reused_previous']}건, 동일 oracle 응답 재사용 {data['reused_oracle']}건.",
            '호출 수에는 초기 2홉 근사와 문단 중복 수정 전의 호출도 포함되며, 입력 해시가 다른 기록은 결과에서 제외했다. '
            '두 번의 실행 전환 때 진행 중이던 호출은 각 최대 6개씩 로그에 남지 않았을 수 있어 실제 발송 수는 기록보다 최대 12건 많을 수 있다.',
            '\n| 단계 | 모델 | 상태 | 횟수 |', '|---|---|---|---:|']
    out += [f"| {c['stage']} | {c['model']} | {c['status']} | {c['count']} |" for c in call_stats]
    stops = [p.name for p in (ORACLE / 'rate-limit.stop', ORACLE / 'operational.stop') if p.exists()]
    out += [f"\n중단 표지: {', '.join(stops) if stops else '없음'}.",
            '\n## 한계\n',
            '- 타당 판정은 fable 자동 감사 기준이다. 문단은 원문의 비어 있지 않은 줄 단위다. 인용이 반복되면 해당하는 모든 줄을 넣는다. 인용 일부만 일치해도 근거 포함으로 센다.',
            '- past-absence에 사건 근거를 주입하는 구성은 인물이 원래 몰랐어야 할 정보를 노출하는 탐색 실험이다.',
            '- 문맥 일치가 검증되지 않은 3건은 1단계와 s3+oracle 짝 비교에서 제외했다. 미래 2건은 원래 해당 없음이며 과거 1건은 원래 s3+oracle 입력을 재현하지 못해 미실행으로 남긴다. 미실행·실패는 0점으로 취급하지 않는다.',
            '- 오류 원인 분류는 단일 채점자의 판단이며 이유는 .data에만 저장한다. 결측 표본이 있으면 원인 비율과 결론은 확정할 수 없다.',
            '- CodeRabbit은 외부 모델에 코드를 전송하므로 실행하지 않고 새 평가 코드만 로컬에서 확인했다.',
            '\n## 재현 명령\n',
            '```sh\ncd backend/ai-service\nexport OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1\n'
            "env -u OPENAI_API_KEY uv run --locked --extra dev python -m pytest -m 'not integration' eval/novelbrain/ko_timechara/test_ko_diagnose.py\n"
            'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/ko_prepare.py\n'
            'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/ko_run.py evaluate\n'
            'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/ko_run.py classify\n'
            'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/ko_report.py\n```',
            '\nW7_DONE']
    REPORT.write_text('\n'.join(out) + '\n', encoding='utf-8')
    print(f"집계 저장: valid {len(valid)}, 전체 {len(rows)}, 신규 기록 {len(new)}, 호출 {len(calls)}", flush=True)


if __name__ == '__main__':
    report()
