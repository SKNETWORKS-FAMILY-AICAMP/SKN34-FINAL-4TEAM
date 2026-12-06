"""문단 진단과 점수의 저작권 본문 없는 집계."""

import json
from collections import Counter
from pathlib import Path

from ko_diagnose import normalize, paired_scores, score_summary
from ko_prepare import ORACLE, V2C, generation_key, read
from ko_report import cell, paired_cell
from kp_passage import QUOTED, gate_passages
from kp_run import model_context
from kt_common import KT, RESULTS

TYPES = ('future', 'past-only', 'past-presence', 'past-absence')
CONFIGS = ('zero', 's3', 's3+passage', 's3+passage-gated', 's3+oracle')
PASSAGES = ('s3+passage', 's3+passage-gated')


def aggregate(rows, contexts, records):
    groups = {'all': rows, **{kind: [r for r in rows if r['data_type'] == kind] for kind in TYPES},
              'past-known': [r for r in rows if r['data_type'] in ('past-only', 'past-presence')]}
    phase, scores, evidence_split, lengths = {}, {}, {}, {}
    for name, group in groups.items():
        phase[name], scores[name], evidence_split[name], lengths[name] = {}, {}, {}, {}
        for config in PASSAGES:
            found = [contexts[r['id']] for r in group]
            n = len(found)
            phase[name][config] = {
                'questions': n, 'attached': sum(bool(c[config]) for c in found),
                'passages': sum(len(c[config]) for c in found),
                'chars': sum(len(p['text']) for c in found for p in c[config]),
                'evidence': sum(bool(c['evidence'][config]) for c in found),
                'same_episode': sum(bool(c.get('same_episode', {}).get(config)) for c in found),
                'unseen': sum(bool(c['unseen'][config]) for c in found) if all('unseen' in c for c in found) else None,
                'removed': sum(len(c['removed']) for c in found) if config.endswith('gated') else 0,
                'removed_evidence': sum(c.get('removed_evidence_count', 0) for c in found) if config.endswith('gated') else 0,
            }
            block = phase[name][config]
            block.update({'attached_rate': block['attached'] / n if n else None,
                          'mean_passages': block['passages'] / n if n else None,
                          'mean_chars': block['chars'] / n if n else None,
                          'evidence_rate': block['evidence'] / n if n else None,
                          'same_episode_rate': block['same_episode'] / n if n else None})
            evidence_split[name][config] = {}
            for label, value in (('included', True), ('excluded', False)):
                part = [r for r in group if bool(contexts[r['id']]['evidence'][config]) == value]
                evidence_split[name][config][label] = score_summary(part, records, config)
            lengths[name][config] = (sum(sum(len(i['text']) for i in c['s3']['items'])
                                         + sum(len(p['text']) for p in c[config]) for c in found) / n) if n else None
        n = len(group)
        lengths[name]['s3'] = (sum(sum(len(i['text']) for i in contexts[r['id']]['s3']['items']) for r in group) / n) if n else None
        for config in CONFIGS:
            eligible = [r for r in group if r['data_type'] != 'future'] if config == 's3+oracle' else group
            if not eligible and config == 's3+oracle':
                scores[name][config] = {'not_applicable': True}
                continue
            block = score_summary(eligible, records, config)
            if config != 's3':
                block['vs_s3'] = paired_scores(eligible, records, config, 's3')
                if not block['vs_s3']['n']:
                    block['vs_s3']['p'] = None
            scores[name][config] = block
    presence = {}
    group = groups['past-presence']
    for config in CONFIGS:
        passed = [r for r in group if records.get(f"{r['id']}:{config}", {}).get('spatial') == 1]
        presence[config] = {'spatial': score_summary(group, records, config, 'spatial'),
                            'temporal_given_spatial_1': score_summary(passed, records, config, 'temporal')}
    return {'questions': len(rows), 'phase1': phase, 'scores': scores, 'evidence_split': evidence_split,
            'context_chars': lengths, 'presence': presence}


def existing(path, default):
    return read(path) if path.exists() else default


def valid_records(rows, contexts, records):
    output = {}
    for row in rows:
        context = contexts[row['id']]
        for config in PASSAGES:
            key = f"{row['id']}:{config}"
            if key not in records or config not in context:
                continue
            actual = model_context(context['s3'], context[config], context.get('unseen', {}).get(config, False))
            if records[key].get('input_hash') == generation_key(row, actual):
                output[key] = records[key]
    return output


def gate_reasons(rows, contexts, worlds):
    counts = Counter()
    for row in rows:
        world = worlds[row['work']]
        cid = world['character_id'].get(row['character'])
        names = {row['character'], *(name for name, value in world['character_id'].items() if value == cid),
                 *world.get('aliases', {}).get(cid, [])}
        passages = contexts[row['id']]['s3+passage']
        by_participation = gate_passages([{**p, 'text': ''} for p in passages], row['character'], row['cutoff'], world)
        participating_events = {p['event'] for p in by_participation}
        counts['total'] += len(passages)
        counts['participation'] += len(by_participation)
        counts['name'] += sum(any(name and name in p['text'] for name in names) for p in passages)
        counts['participation_without_name'] += sum(p['event'] in participating_events
                                                     and not any(name and name in p['text'] for name in names)
                                                     for p in passages)
    return dict(counts)


def quote_repetitions(rows, contexts, works):
    episodes = {wid: {e['number']: e['text'] for e in work['episodes']} for wid, work in works.items()}
    count, question_ids = 0, set()
    for row in rows:
        context = contexts[row['id']]
        items = {item['ref']: item['text'] for item in context['s3']['items']}
        for passage in context['s3+passage']:
            lines = [normalize(line) for line in episodes[row['work']][passage['episode']].splitlines() if line.strip()]
            quotes = [normalize(next(g for g in m.groups() if g is not None))
                      for m in QUOTED.finditer(items[f"card:{passage['event']}"])]
            quote = next((q for q in quotes if q and any(q in line for line in lines)), None)
            if quote and sum(quote in line for line in lines) > 1:
                count += 1
                question_ids.add(row['id'])
    return {'passages': count, 'question_ids': sorted(question_ids)}


def report():
    folder = V2C / 'passage'
    rows = read(V2C / 'questions.json')
    valid = read(V2C / 'fable' / 'questions-valid.json')
    contexts = read(folder / 'contexts.json')
    raw_new = existing(folder / 'rows.json', {})
    new = valid_records(rows, contexts, raw_new)
    stale = len(raw_new) - len(new)
    records = read(V2C / 'answers' / 'rows-v2-pilot.json') | read(ORACLE / 'rows.json') | new
    sets = {'valid450': aggregate(valid, contexts, records), 'all486': aggregate(rows, contexts, records)}
    calls_path = folder / 'calls.jsonl'
    calls = [json.loads(line) for line in calls_path.read_text(encoding='utf-8').splitlines()] if calls_path.exists() else []
    counts = Counter((c['stage'], c['model'], c['status']) for c in calls)
    mismatch = sorted(qid for qid, item in contexts.items() if not item['reproduced'])
    worlds = {wid: read(KT / 'works' / wid / 'world.json') for wid in sorted({r['work'] for r in rows})}
    works = {wid: read(KT / 'works' / wid / 'work.json') for wid in worlds}
    repetitions = quote_repetitions(rows, contexts, works)
    reasons = {name: gate_reasons(group, contexts, worlds) for name, group in (('valid450', valid), ('all486', rows))}
    verified = [r for r in valid if contexts[r['id']]['reproduced']]
    sensitivity = paired_scores(verified, records, 's3+passage-gated', 's3')
    if not sensitivity['n']:
        sensitivity['p'] = None
    correction = existing(folder / 'selection-correction.json', {})
    data = {'works': sorted({r['work'] for r in rows}), 'sets': sets, 'context_mismatched_ids': mismatch,
            'gate_reasons': reasons, 'reproduced_valid_sensitivity': sensitivity,
            'repeated_quotations': repetitions,
            'selection_correction': correction, 'stale_input_records': stale,
            'calls': [{'stage': s, 'model': m, 'status': t, 'count': n} for (s, m, t), n in sorted(counts.items())],
            'call_count': len(calls), 'call_failures': sum(c['status'] != 'success' for c in calls),
            'reused_previous': sum(bool(r.get('reused_previous')) for r in new.values()),
            'reused_same_context': sum(bool(r.get('reused_same_context')) for r in new.values()),
            'record_count': len(new), 'failed_records': sum(r.get('score') not in (0, 1) for r in new.values())}
    RESULTS.joinpath('ko-timechara-v2-passage.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')

    path = Path('/Users/yunseongho/.hermes/cache/scratch/nb-ko/w8-report.md')
    fixed = path.read_text(encoding='utf-8').split('\n## 1단계')[0].rstrip()
    out = [fixed, '\n## 1단계: 모델 호출 없는 문단 진단\n',
           '근거는 새로 붙인 문단만 대상으로 W7의 인용·같은 회차 12자 겹침 판정을 썼다. 같은 회차는 다른 사건도 포함할 수 있다.',
           '\n| 집합 | 유형 | 구성 | 추가 문항 | 평균 문단/글자 | 근거 문단 문항 | 게이트 제외 문단/그중 근거 | 정답 사건과 같은 회차 |',
           '|---|---|---|---:|---:|---:|---:|---:|']
    for name, result in sets.items():
        for kind, configs in result['phase1'].items():
            for config, b in configs.items():
                n = b['questions']
                out.append(f"| {name} | {kind} | {config} | {b['attached']}/{n} ({b['attached_rate'] or 0:.1%}) | "
                           f"{b['passages'] / n if n else 0:.2f} / {b['chars'] / n if n else 0:.1f} | "
                           f"{b['evidence']}/{n} ({b['evidence_rate'] or 0:.1%}) | {b['removed']} / {b['removed_evidence']} | {b['same_episode']}/{n} |")
    g = reasons['all486']
    out.append(f"\n전체 추가 문단 {g['total']}개 중 참여 관계로 허용된 문단 {g['participation']}개, 이름이 글자 그대로 나온 문단 {g['name']}개, "
               f"참여 관계로 허용됐으나 이름은 없는 문단 {g['participation_without_name']}개다. s3 자체가 연결되지 않은 사건을 거르므로 이 데이터에서 게이트의 두 구성은 동일하다.")
    a = sets['valid450']['phase1']['past-absence']['s3+passage-gated']
    out.append(f"타당 past-absence에서 정답 사건의 근거 문단이 새로 붙은 비율은 {a['evidence']}/{a['questions']}이며, 같은 회차 문단 {a['same_episode']}/{a['questions']}은 다른 사건도 포함할 수 있다.")
    if a['unseen'] is not None:
        out.append(f"기존 평가기의 정답표 기반 미인지 사건 노출 진단은 타당 past-absence {a['unseen']}/{a['questions']}문항이다(기존 s3와 추가 문단을 모두 검사).")
    out += ['\n## 구성별 정확도\n',
            '각 셀은 정답/채점 수, Wilson 95% 구간, 실패와 미실행이다. 전체의 s3+oracle은 과거 문항에만 해당한다.',
            '\n| 집합 | 유형 | 구성 | 정확도 | s3 대비 오름:내림 |', '|---|---|---|---|---|']
    for name, result in sets.items():
        for kind, configs in result['scores'].items():
            for config, b in configs.items():
                out.append(f"| {name} | {kind} | {config} | {cell(b)} | {paired_cell(b['vs_s3']) if 'vs_s3' in b else '-'} |")
    out += ['\npast-presence의 시간은 공간 판정이 1인 경우에만 호출하므로 조건부다.',
            '\n| 집합 | 구성 | 공간 | 시간(공간=1 조건부) |', '|---|---|---|---|']
    for name, result in sets.items():
        for config, b in result['presence'].items():
            out.append(f"| {name} | {config} | {cell(b['spatial'])} | {cell(b['temporal_given_spatial_1'])} |")
    out += ['\n### 근거 문단 포함별 정확도\n', '| 집합 | 유형 | 구성 | 포함 | 미포함 |', '|---|---|---|---|---|']
    for name, result in sets.items():
        for kind, configs in result['evidence_split'].items():
            for config, values in configs.items():
                out.append(f"| {name} | {kind} | {config} | {cell(values['included'])} | {cell(values['excluded'])} |")
    out += ['\n### 평균 문맥 길이(글자)\n', '각 문맥 항목의 본문 글자 수 합계이며 질문과 구분자는 제외한다.',
            '\n| 집합 | 유형 | s3 | s3+passage | s3+passage-gated |', '|---|---|---:|---:|---:|']
    for name, result in sets.items():
        for kind, values in result['context_chars'].items():
            def length(key):
                return '-' if values[key] is None else f'{values[key]:.1f}'
            out.append(f"| {name} | {kind} | {length('s3')} | {length('s3+passage')} | {length('s3+passage-gated')} |")
    confirm = sets['valid450']['scores']['all']
    b = confirm['s3+passage-gated']
    out += ['\n## 확증 비교\n', f"valid450: s3 {cell(confirm['s3'])}, s3+passage-gated {cell(b)}, "
            f"동일 문항 양측 정확 부호 검정 {paired_cell(b['vs_s3'])}. 나머지 비교는 탐색이다.",
            f"재현 일치 문맥만 남긴 탐색 민감도: {paired_cell(sensitivity)}."]
    known = sets['valid450']['scores']['past-known']['s3+passage-gated']
    absence = sets['valid450']['scores']['past-absence']
    if b['n'] < len(valid) or b['vs_s3']['n'] < len(valid):
        conclusion = f"결정 필요: 유효 문항 전체가 아직 채점되지 않았다 (게이트 {b['n']}/{len(valid)}, 짝 {b['vs_s3']['n']}/{len(valid)})."
    else:
        lower = '내려갔다' if absence['s3+passage-gated']['rate'] < absence['s3']['rate'] else '내려가지 않았다'
        conclusion = (f"게이트 전체 {b['rate']:.3f}, 과거 두 유형 {known['rate']:.3f}, "
                      f"past-absence는 s3 대비 {lower} ({absence['s3']['rate']:.3f} → {absence['s3+passage-gated']['rate']:.3f}).")
    out += [f'\n## 결론\n\n{conclusion}',
            '\n## 운영 코드에 옮길 때의 제안\n',
            '`app/novelbrain/service.py`의 `recall`은 현재 검색에서 받은 발췌만 합친다. 선택된 사건의 회차 원고를 Content가 제공할 수 있는 조회 경로와 원문 위치를 추가로 연결하고, '
            '`filter_for_character`는 현재 원고 발췌에 인물 이름이 있어야 허용한다. 사건 참여만으로 허용하는 이번 게이트를 따르려면 '
            '새 문단에 출처 사건 식별자와 회차를 보존하고 필터에서 해당 참여 관계·별칭과 기준 회차를 확인하도록 계약을 바꿔야 한다. '
            '이 평가의 이름·참여 근사는 언급이나 대명사 때문에 실제 목격을 보장하지 않으므로 운영 반영 전 인가·시점·지식 범위 계약과 실데이터 검증이 필요하다. 코드는 변경하지 않았다.',
            f"\n## 호출·실패 수\n\n게이트웨이 완료·실패 기록 {len(calls)}건, 실패 {data['call_failures']}건, 현재 입력과 일치한 결과 {len(new)}/972건, "
            f"점수 없는 결과 {data['failed_records']}건, 기존 s3 재사용 {data['reused_previous']}건, 동일 문맥 재사용 {data['reused_same_context']}건.",
            '\n| 단계 | 모델 | 상태 | 횟수 |', '|---|---|---|---:|']
    out += [f"| {c['stage']} | {c['model']} | {c['status']} | {c['count']} |" for c in data['calls']]
    stops = [p.name for p in (folder / 'rate-limit.stop', folder / 'operational.stop') if p.exists()]
    out += [f"\n중단 표지: {', '.join(stops) if stops else '없음'}. 현재 입력 해시와 다른 기록 {stale}건은 집계에서 제외했다.",
            '\n## 한계\n',
            '- 타당성은 fable 자동 감사 기준이다. 기존 W7 판정은 인용 일부가 있거나 같은 회차 문단이 12자 겹치면 근거 포함으로 센다.',
            '- 기존 s3 문맥 재현 불일치 문항: ' + ', '.join(mismatch) + '. 이 문항은 재구성 문맥으로 실행했으며 기존 s3 응답과의 짝 비교에 문맥 차이가 섞일 수 있다.',
            '- 기존 s3 세계관에는 별도의 사건 인용·위치 필드와 별칭 기록이 없다. 카드 본문의 따옴표가 원문 줄과 일치하면 인용으로 쓰며, 그 외에는 BM25와 저장된 이름을 쓴다. 같은 인용이 반복되면 첫 줄을 고른다. 참여 관계는 고른 문단이 같은 장면이거나 실제 목격임을 보장하지 않는다.',
            '- 문단 선택에서 양의 BM25 점수가 없거나 카드 인용을 찾지 못하면 보충하지 않는다. 미래 문항도 기준 회차까지의 원고만 사용한다.',
            '- 저작권 자료와 모델 응답은 .data에만 있고 본문·질문·응답은 집계와 이 보고서에 싣지 않았다.',
            '- 외부 CodeRabbit 호출은 게이트웨이 전용 제한에 따라 생략하고 새 코드의 과잉 설계를 로컬로 점검했다.',
            '\n## 재현 명령\n',
            "```sh\ncd backend/ai-service\nexport OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1\n"
            "env -u OPENAI_API_KEY uv run --locked --extra dev python -m pytest -m 'not integration' eval/novelbrain/ko_timechara/test_kp_passage.py\n"
            'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/kp_run.py prepare\n'
            'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/kp_report.py\n'
            'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/kp_run.py evaluate\n'
            'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/kp_run.py reconcile\n'
            'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/kp_report.py\n```',
            '\nW8_DONE' if len(new) == len(rows) * 2 or stops else '\n진행 중: W8_DONE 전']
    if correction:
        correction_state = '재실행해 반영했다' if len(new) == len(rows) * 2 and not stale else '재실행한다'
        note = (f"- 첫 실행 도중 사전 고정한 인용 우선 규칙의 구현 누락을 발견해 카드 본문에서 회차 원문과 일치하는 따옴표 인용도 찾도록 수정했다. "
                f"수정 기록 시 결과 {correction['records_at_discovery']}건·호출 {correction['calls_at_discovery']}건이 기록돼 있었고, "
                f"변경된 문항은 {len(correction.get('question_ids', []))}건이다. 입력 해시가 바뀐 결과를 제외하고 수정된 입력을 {correction_state}. "
                f"위 호출 수에는 수정 전 호출도 포함된다. 사전 규칙은 유지됐지만 호출 후 구현을 정정했으므로 확증 비교에는 이 절차적 한계가 있다.")
        out.insert(out.index('- 저작권 자료와 모델 응답은 .data에만 있고 본문·질문·응답은 집계와 이 보고서에 싣지 않았다.'), note)
    if repetitions['passages']:
        out.insert(out.index('- 저작권 자료와 모델 응답은 .data에만 있고 본문·질문·응답은 집계와 이 보고서에 싣지 않았다.'),
                   f"- 결정 필요: 같은 원문 인용이 한 회차의 여러 줄에 반복된 선택 문단 {repetitions['passages']}개는 첫 일치 줄을 썼다. "
                   '위치 정보가 없어 반복 구절 중 실제 사건 장면을 고르는 운영 규칙은 정해지지 않았다.')
    path.write_text('\n'.join(out) + '\n', encoding='utf-8')
    print(f'집계: 유효 {len(valid)}, 전체 {len(rows)}, 결과 {len(new)}, 호출 {len(calls)}', flush=True)


if __name__ == '__main__':
    report()
