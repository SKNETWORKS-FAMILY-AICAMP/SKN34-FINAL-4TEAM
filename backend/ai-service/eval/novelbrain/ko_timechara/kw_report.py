"""W9 집계와 비식별 보고서 생성."""

import json
import random
import statistics
from collections import Counter
from pathlib import Path

from ko_diagnose import add_passages, paired_scores, score_summary
from ko_prepare import ORACLE, V2C, read
from kt_common import RESULTS
from kw_run import WIKI, inputs
from kw_study import CONFIGS, current_answers, current_results, selected_rows, split_tasks
from kw_wiki import select_works, summarize_world, world_fingerprint
from metrics import wilson_interval

REPORT = Path('/Users/yunseongho/.hermes/cache/scratch/nb-ko/w9-report.md')
TYPES = ('future', 'past-only', 'past-presence', 'past-absence')
ALL_CONFIGS = ('zero', 's3', 'wiki', 's3+wiki', 's3+oracle')


def existing(path, default):
    return read(path) if path.exists() else default


def world_stats():
    stored = existing(WIKI / 'episodes.json', {})
    output, tasks = {}, inputs()
    for wid in select_works():
        episodes = [task for task in tasks if task[0] == wid]
        records = [stored.get(f'{wid}:{task[1]}', {}) for task in episodes]
        successes = [record for record in records if record.get('success')]
        failed = sum(bool(record) and not record.get('success') for record in records)
        counts = Counter()
        for record in successes:
            counts.update(record['counts'])
        output[wid] = summarize_world([event for record in successes for event in record['events']], len(episodes),
                                      {'episodes_success': len(successes), 'episodes_failed': failed,
                                       'episodes_unrun': len(episodes) - len(successes) - failed,
                                       'empty_episodes': sum(not record['events'] for record in successes),
                                       'quote_rejected': counts['quote_rejected'], 'name_rejected': counts['name_rejected'],
                                       'schema_rejected': counts['schema_rejected'], 'relation_rejected': counts['relation_rejected']})
    return output


def audit_stats(records):
    out = {}
    for prefix, fields in (('card', ('mental', 'commentary', 'identity', 'later', 'unsupported')),
                           ('view', ('unknown_to_character',))):
        selected = [value for key, value in records.items() if key.startswith(prefix + ':')]
        out[prefix] = {}
        for field in fields:
            counts = Counter(value.get(field, 'unknown') for value in selected if value)
            valid = counts['yes'] + counts['no']
            out[prefix][field] = {'sample': len(selected), 'yes': counts['yes'], 'no': counts['no'],
                                  'unknown': counts['unknown'], 'failed': sum(value is None for value in selected),
                                  'valid': valid, 'rate': counts['yes'] / valid if valid else None}
    return out


def groups(rows):
    return {'all': rows, **{kind: [row for row in rows if row['data_type'] == kind] for kind in TYPES},
            'past-known': [row for row in rows if row['data_type'] in ('past-only', 'past-presence')]}


def aggregate(rows, records, contexts, oracle):
    out = {}
    for kind, group in groups(rows).items():
        scores, lengths = {}, {}
        for config in ALL_CONFIGS:
            eligible = [row for row in group if row['data_type'] != 'future'] if config == 's3+oracle' else group
            score = score_summary(eligible, records, config)
            if config != 's3':
                score['vs_s3'] = paired_scores(eligible, records, config, 's3')
            scores[config] = score
            sizes = []
            for row in eligible:
                ctx = contexts.get(row['id'])
                if not ctx:
                    continue
                if config == 'zero':
                    sizes.append(0)
                elif config == 's3+oracle':
                    data = oracle[row['id']]
                    if data['reproduced']:
                        sizes.append(sum(len(item['text']) for item in add_passages(ctx['s3']['items'], data['passages'])))
                else:
                    sizes.append(sum(len(item['text']) for item in ctx[config]['items']))
            lengths[config] = {'n': len(sizes), 'mean': statistics.mean(sizes) if sizes else None}
        known_contexts = [contexts[row['id']] for row in group if row['id'] in contexts]
        hits = sum(context['evidence'] for context in known_contexts)
        out[kind] = {'questions': len(group), 'scores': scores, 'context_chars': lengths,
                     'evidence': {'n': len(known_contexts), 'hits': hits,
                                  'rate': hits / len(known_contexts) if known_contexts else None}}
    presence = {}
    group = groups(rows)['past-presence']
    for config in ALL_CONFIGS:
        passed = [row for row in group if records.get(f"{row['id']}:{config}", {}).get('spatial') == 1]
        presence[config] = {'spatial': score_summary(group, records, config, 'spatial'),
                            'temporal_given_spatial': score_summary(passed, records, config, 'temporal')}
    return {'groups': out, 'presence': presence}


def split_stats(rows, records, split):
    out = {}
    known = [row for row in rows if row['data_type'] in ('past-only', 'past-presence')]
    for config in ('zero', 's3', 'wiki', 's3+oracle'):
        keys = [f"{row['id']}:{config}" for row in known]
        values = [split.get(key) for key in keys]
        valid = [value for value in values if value is not None]
        no = [value['no_contradiction'] for value in valid]
        recall = [value['recall'] for value in valid]
        if recall:
            rng = random.Random(20261206)
            boot = sorted(statistics.mean(rng.choices(recall, k=len(recall))) for _ in range(2000))
            interval = [boot[49], boot[1949]]
        else:
            interval = None
        out[config] = {'eligible': len(known), 'n': len(valid),
                       'failed': sum(key in split and split[key] is None for key in keys),
                       'unrun': sum(key not in split for key in keys),
                       'no_contradiction': {'mean': statistics.mean(no) if no else None,
                                            'ci': list(wilson_interval(sum(no), len(no))) if no else None},
                       'recall': {'mean': statistics.mean(recall) if recall else None, 'ci': interval},
                       'original': score_summary(known, records, config)}
    return out


def score_cell(value):
    if not value['n']:
        return f"미측정 (실패 {value['failed']}, 미실행 {value['unrun']})"
    lo, hi = value['ci']
    return f"{value['correct']}/{value['n']} = {value['rate']:.3f} [{lo:.3f}, {hi:.3f}] (실패 {value['failed']}, 미실행 {value['unrun']})"


def mean_cell(value):
    return '-' if value['mean'] is None else f"{value['mean']:.3f} [{value['ci'][0]:.3f}, {value['ci'][1]:.3f}]"


def change(base, new):
    if base is None or new is None:
        return '미측정'
    return '상승' if new > base else '하락' if new < base else '동일'


def report():
    worlds = world_stats()
    contexts = existing(WIKI / 'contexts.json', {})
    raw_new = existing(WIKI / 'rows.json', {})
    world = existing(WIKI / 'episodes.json', {})
    stamp = WIKI / 'contexts-world.sha256'
    fresh_world = stamp.exists() and stamp.read_text() == world_fingerprint(world)
    valid_new = current_answers(selected_rows(), contexts, raw_new) if fresh_world else {}
    records = existing(V2C / 'answers/rows-v2-pilot.json', {}) | existing(ORACLE / 'rows.json', {}) | valid_new
    records = {key: value for key, value in records.items() if value is not None}
    oracle = existing(ORACLE / 'contexts.json', {})
    valid, all_rows = selected_rows(True), selected_rows()
    sets = {'valid': aggregate(valid, records, contexts, oracle), 'all': aggregate(all_rows, records, contexts, oracle)}
    audit_records = existing(WIKI / 'audit.json', {})
    audits = audit_stats(audit_records)
    raw_split = existing(WIKI / 'split.json', {})
    split_records = current_results(split_tasks(valid, records), raw_split)
    split = split_stats(valid, records, split_records)
    call_file = WIKI / 'calls.jsonl'
    calls = [json.loads(line) for line in call_file.read_text().splitlines()] if call_file.exists() else []
    call_counts = Counter((call['stage'], call['model'], call['status']) for call in calls)
    mismatch = sorted(row['id'] for row in all_rows if row['id'] in contexts and not contexts[row['id']]['s3_reproduced'])
    reproduced = [row for row in valid if row['id'] in contexts and contexts[row['id']]['s3_reproduced']]
    sensitivity = paired_scores(reproduced, records, 'wiki', 's3')
    summary = {'seed': 20261206, 'works': select_works(), 'question_ids': {'all': [r['id'] for r in all_rows],
               'valid': [r['id'] for r in valid]}, 'audit_sample_ids': sorted(audit_records),
               'worlds': worlds, 'audits': audits, 'sets': sets,
               'split': split, 'context_mismatched_ids': mismatch, 'reproduced_sensitivity': sensitivity,
               'stale_new_records': len(raw_new) - len(valid_new),
               'stale_split_records': len(raw_split) - len(split_records), 'calls': [
                   {'stage': stage, 'model': model, 'status': status, 'count': count}
                   for (stage, model, status), count in sorted(call_counts.items())],
               'call_count': len(calls), 'call_failures': sum(call['status'] != 'success' for call in calls),
               'generation_calls': sum(call['stage'] in ('wiki-generate', 'v2-gen') for call in calls),
               'rate_stopped': (WIKI / 'rate-limit.stop').exists()}
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / 'ko-timechara-v2-wiki.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')

    fixed = REPORT.read_text(encoding='utf-8').split('\n## 세계관 규모', 1)[0].rstrip()
    lines = [fixed, '\n## 세계관 규모\n', '| 작품 | 회차 성공/전체 | 실패/미실행 | 빈 회차 | 사건 | 본문 길이 중앙/10% | 관계 | view 길이 중앙/10% | 인용 탈락 | 이름 불일치 | 기타 탈락 |',
             '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for wid, block in worlds.items():
        lines.append(f"| {wid} | {block['episodes_success']}/{block['episodes']} | {block['episodes_failed']}/{block['episodes_unrun']} | {block['empty_episodes']} | {block['events']} | {block['body_chars_median']}/{block['body_chars_p10']} | {block['relations']} | {block['view_chars_median']}/{block['view_chars_p10']} | {block['quote_rejected']} | {block['name_rejected']} | {block['schema_rejected'] + block['relation_rejected']} |")
    lines += ['\n## 카드 누설 감사\n', '| 구분 | 항목 | yes/판정 가능 | 비율 | 불명 | 실패 |', '|---|---|---:|---:|---:|---:|']
    for category, values in audits.items():
        for field, block in values.items():
            rate = '-' if block['rate'] is None else f"{block['rate']:.3f}"
            lines.append(f"| {category} | {field} | {block['yes']}/{block['valid']} | {rate} | {block['unknown']} | {block['failed']} |")
    lines.append('\n각 회차 원문만 감사에 줬으므로 후속 회차 내용은 판정 불가가 생길 수 있다.')
    lines += ['\n## 문맥 진단\n', '| 집합 | 유형 | 정답 사건 근거 인용 포함/문맥 준비 |', '|---|---|---:|']
    for name, result in sets.items():
        for kind, block in result['groups'].items():
            ev = block['evidence']
            lines.append(f"| {name} | {kind} | {ev['hits']}/{ev['n']} |")
    lines.append('\n같은 회차 인용 겹침은 사건 대응의 근사이며, 짧은 부분 인용은 같은 사건이어도 놓칠 수 있다.')
    lines += ['\n## 구성별 정확도\n', '문맥 길이는 항목 본문 글자 수 합이며 질문·시스템 프롬프트는 제외한다. s3+oracle 길이는 원래 s3 문맥을 재현한 문항만 계산한다.',
              '', '| 집합 | 유형 | 구성 | 정확도와 Wilson 95% | s3 대비 불일치 위/아래, p, 짝 | 평균 문맥 글자 |', '|---|---|---|---|---|---:|']
    for name, result in sets.items():
        for kind, block in result['groups'].items():
            for config, score in block['scores'].items():
                pair = score.get('vs_s3')
                pair_text = '-' if pair is None or not pair['n'] else f"{pair['up']}:{pair['down']}, p={pair['p']:.4g}, n={pair['n']}"
                mean = block['context_chars'][config]['mean']
                lines.append(f"| {name} | {kind} | {config} | {score_cell(score)} | {pair_text} | {'-' if mean is None else f'{mean:.1f}'} |")
    lines += ['\npast-presence 시간은 공간=1 조건부다.\n', '| 집합 | 구성 | 공간 | 시간(조건부) |', '|---|---|---|---|']
    for name, result in sets.items():
        for config, values in result['presence'].items():
            lines.append(f"| {name} | {config} | {score_cell(values['spatial'])} | {score_cell(values['temporal_given_spatial'])} |")
    confirm = sets['valid']['groups']['all']['scores']['wiki']
    pair = confirm['vs_s3']
    compare = f"{pair['up']}:{pair['down']}, 짝 {pair['n']}개, 평균 차이 {(pair['up'] - pair['down']) / pair['n']:+.3f}, 양측 정확 부호 검정 p={pair['p']:.5g}" if pair['n'] else '유효한 짝이 없어 미측정'
    lines += ['\n## 확증 비교\n', f"선택 작품 타당 문항 wiki 대 s3: {compare}. wiki {score_cell(confirm)}. 다른 비교는 탐색이다."]
    if sensitivity['n']:
        lines.append(f"s3 재구성이 일치한 문항만의 탐색 민감도: {sensitivity['up']}:{sensitivity['down']}, 짝 {sensitivity['n']}개, p={sensitivity['p']:.5g}.")
    lines += ['\n## 나눈 채점\n', '| 구성 | 유효/대상 | 모순 없음 평균과 95% | 핵심 사실 회상 평균과 95% | 기존 점수 |', '|---|---:|---|---|---|']
    for config, block in split.items():
        lines.append(f"| {config} | {block['n']}/{block['eligible']} (실패 {block['failed']}, 미실행 {block['unrun']}) | {mean_cell(block['no_contradiction'])} | {mean_cell(block['recall'])} | {score_cell(block['original'])} |")
    s3 = sets['valid']['groups']['all']['scores']['s3']
    absence = sets['valid']['groups']['past-absence']['scores']
    future = sets['valid']['groups']['future']['scores']
    fmt_rate = lambda value: '-' if value is None else f'{value:.3f}'  # noqa: E731
    lines += ['\n## 결론\n']
    if confirm['n'] and s3['n']:
        lines.append(f"타당 전체 정확도는 s3 {s3['rate']:.3f}, wiki {confirm['rate']:.3f}로 {change(s3['rate'], confirm['rate'])}했다. "
                     f"past-absence는 {fmt_rate(absence['s3']['rate'])} → {fmt_rate(absence['wiki']['rate'])} ({change(absence['s3']['rate'], absence['wiki']['rate'])}), "
                     f"future는 {fmt_rate(future['s3']['rate'])} → {fmt_rate(future['wiki']['rate'])} ({change(future['s3']['rate'], future['wiki']['rate'])})다. "
                     f"짝 비교 p값은 {pair['p']:.5g}이고, 다른 유형 비교는 탐색이다.")
        card_rates = ', '.join(f"{key} {value['yes']}/{value['valid']}" for key, value in audits['card'].items())
        view = audits['view']['unknown_to_character']
        lines.append(f"누설 감사의 판정 가능 표본에서 카드 본문은 {card_rates}, 인물 미인지 내용이 있는 view는 {view['yes']}/{view['valid']}다.")
        if split['wiki']['n'] and split['s3']['n']:
            lines.append(f"과거 답변의 보조 채점에서 모순·근거 없는 세부가 없는 비율은 s3 {split['s3']['no_contradiction']['mean']:.3f}, wiki {split['wiki']['no_contradiction']['mean']:.3f}이고, 핵심 사실 회상은 각각 {split['s3']['recall']['mean']:.3f}, {split['wiki']['recall']['mean']:.3f}다. 기존 정답률과 별개의 자동 판정이다.")
    else:
        lines.append('생성·답변 또는 채점이 완료되지 않아 구조의 효과와 누설 감소 여부를 판단할 수 없다.')
    lines += ['\n## 운영 전처리에 옮길 때의 제안\n',
              '- 현재 `app/manuscript_extraction/prompt.py`의 진술은 단일 원문 문장 인용을 기준으로 하고, knower의 이름도 그 인용에 들어 있어야 한다. 사건 후보에 현장 관찰 사실의 3~8문장 본문과 복수의 원문 인용을 분리해 제안하고, 원문 대조를 각 인용에 적용하는 변경을 검토한다.',
              '- 현재 관계 추출은 짧은 label을 내고 Content가 근거 인용으로 관계 본문을 채운다. 인물→사건 관계마다 view와 알게 된 회차를 별도로 전달·저장하려면 추출 스키마, 검증, Content 적재·회차별 관계 계약을 함께 바꿔야 한다.',
              '- 회상에서 해당 인물의 관계와 인지 회차를 먼저 필터링하고 사건 본문·그 인물의 view만 검색 문맥에 넣는 변경을 검토한다. 자동 인용 대조는 서술 의미와 인물의 실제 인지 여부를 보장하지 않으므로 별도 누설 검증이 필요하다. 위 내용은 제안이며 운영 코드와 계약은 변경하지 않았다.',
              '\n## 호출·실패 수\n', f"게이트웨이 호출 {len(calls)}건, 이 중 생성 호출 {summary['generation_calls']}건(상한 1,500), 실패 {summary['call_failures']}건, 연속 429 중단 {summary['rate_stopped']}.", '', '| 단계 | 모델 | 상태 | 수 |', '|---|---|---|---:|']
    for (stage, model, status), count in sorted(call_counts.items()):
        lines.append(f'| {stage} | {model} | {status} | {count} |')
    lines += ['\n## 한계\n', f"- 기존 s3 재구성 불일치 문항 {len(mismatch)}개: {', '.join(mismatch) if mismatch else '없음'}. 현재 입력 지문과 다른 신규 답변 {summary['stale_new_records']}개와 분리 채점 {summary['stale_split_records']}개는 제외했다.",
              '- 감사는 자동 판정이고 근거 인용이 원문에 있다는 검증만으로 사건의 모든 문장이 사실이거나 인물이 실제로 알았음을 보장하지 않는다.',
              '- 본문 3~8문장과 view 1~4문장은 구두점·줄바꿈으로 세어 형식 밖 항목을 기타 탈락으로 기록한다. 문장 경계의 단순한 근사다.',
              '- 기존 zero 구성은 인물 이름·기준 회차가 든 역할 시스템 프롬프트를 쓰며 별도 정체·말투 문서 항목은 없다. wiki도 이 기존 구성을 그대로 사용한다.',
              '- 각 회차의 원문만 생성기에 제공하므로 관계의 인지 시작 회차는 현재 회차로 기록하며, 나중 회차의 전달 관계를 소급 연결하지 않는다.',
              '- 카드 생성 실패 회차, 미판정 감사와 답변 실패는 각 표의 분모·실패 수를 확인해야 한다. 결과에는 저작권 본문을 싣지 않는다.',
              *(['- 최초 생성의 개별 호출 제한은 180초였고 시간 초과를 확인한 뒤 후속 재실행과 단계에는 300초를 설정했다. 모델 입력과 실험 규칙은 바꾸지 않았다.']
                if any(status == 'APITimeoutError' for _, _, status in call_counts) else []),
              '\n## 재현 명령\n', '```sh', 'cd backend/ai-service', 'export OPENBLAS_NUM_THREADS=1',
              "env -u OPENAI_API_KEY uv run --locked --extra dev python -m pytest -m 'not integration' eval/novelbrain/ko_timechara/test_kw_wiki.py",
              'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/kw_run.py generate',
              *[f'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/kw_study.py {stage}' for stage in ('audit', 'prepare', 'evaluate', 'split')],
              'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/kw_report.py', '```']
    expected_split = [f"{row['id']}:{config}" for row in valid if row['data_type'] in ('past-only', 'past-presence')
                      for config in ('zero', 's3', 'wiki', 's3+oracle')
                      if records.get(f"{row['id']}:{config}", {}).get('response')]
    complete = (sum(x['episodes_success'] for x in worlds.values()) == sum(x['episodes'] for x in worlds.values())
                and len(contexts) == len(all_rows) and all(f"{row['id']}:{config}" in records for row in all_rows for config in CONFIGS)
                and len(existing(WIKI / 'audit.json', {})) >= 240 and all(key in split_records for key in expected_split)
                and summary['generation_calls'] <= 1500)
    lines += ['', 'W9_DONE' if complete and not summary['rate_stopped'] else 'W9_INCOMPLETE']
    REPORT.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f"report: complete={complete}, calls={len(calls)}, failures={summary['call_failures']}", flush=True)


if __name__ == '__main__':
    report()
