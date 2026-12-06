"""W10의 본문 없는 검색·정확도 집계와 보고서."""

import json
import statistics
from collections import Counter
from itertools import combinations
from pathlib import Path

from ko_diagnose import paired_scores, score_summary
from ko_prepare import generation_key, read
from kt_common import RESULTS
from kw_algo import CONFIGS, compare_recommendation, overlap_summary
from kw_algo_run import ALGO
from kw_study import WIKI, complete_world, selected_rows
from kw_wiki import select_works, world_fingerprint

REPORT = Path('/Users/yunseongho/.hermes/cache/scratch/nb-ko/w10-report.md')
TYPES = ('future', 'past-only', 'past-presence', 'past-absence')


def existing(path, default):
    return read(path) if path.exists() else default


def groups(rows):
    return {'all': rows, **{kind: [row for row in rows if row['data_type'] == kind] for kind in TYPES},
            'past-known': [row for row in rows if row['data_type'] in ('past-only', 'past-presence')]}


def summarize(rows, contexts, records):
    output = {}
    for kind, part in groups(rows).items():
        mine = [row for row in part if row['id'] in contexts]
        retrieval = {}
        for config in CONFIGS:
            n, hits = len(mine), sum(contexts[row['id']]['evidence'][config] for row in mine)
            retrieval[config] = {'n': n, 'hits': hits, 'rate': hits / n if n else None}
        overlaps = {f'{a}|{b}': overlap_summary([(contexts[row['id']]['events'][a], contexts[row['id']]['events'][b])
                                                 for row in mine]) for a, b in combinations(CONFIGS, 2)}
        scores = {config: score_summary(part, records, config) for config in CONFIGS}
        pairs = {}
        for a, b in combinations(CONFIGS, 2):
            pair = paired_scores(part, records, a, b)
            pair['difference'] = (pair['up'] - pair['down']) / pair['n'] if pair['n'] else None
            if not pair['n']:
                pair['p'] = None
            pairs[f'{a}|{b}'] = pair
        lengths = {config: {'n': len(mine), 'mean': statistics.mean(
            sum(len(item['text']) for item in contexts[row['id']]['contexts'][config]['items']) for row in mine) if mine else None}
                   for config in CONFIGS}
        output[kind] = {'questions': len(part), 'retrieval': retrieval, 'overlaps': overlaps,
                        'scores': scores, 'pairs': pairs, 'context_chars': lengths}
    return output


def recommendation(group):
    raw = group['pairs']
    pairs = {}
    for a, b in combinations(CONFIGS, 2):
        pair = raw[f'{a}|{b}']
        pairs[(a, b)] = pair
        pairs[(b, a)] = {**pair, 'up': pair['down'], 'down': pair['up']}
    return compare_recommendation(group['scores'], pairs, group['questions'])


def score_cell(block):
    if not block['n']:
        return f"미측정 (실패 {block['failed']}, 미실행 {block['unrun']})"
    return (f"{block['correct']}/{block['n']}={block['rate']:.3f} "
            f"[{block['ci'][0]:.3f}, {block['ci'][1]:.3f}] (실패 {block['failed']}, 미실행 {block['unrun']})")


def report():
    rows, valid = selected_rows(), selected_rows(valid=True)
    contexts = existing(ALGO / 'contexts.json', {})
    world = complete_world()
    stamp = ALGO / 'contexts-world.sha256'
    fresh = stamp.exists() and stamp.read_text() == world_fingerprint(world)
    if not fresh:
        contexts = {}
    old, new = read(WIKI / 'rows.json'), existing(ALGO / 'rows.json', {})
    records = {}
    for row in rows:
        for config in CONFIGS:
            key = f"{row['id']}:{config}"
            ctx = contexts.get(row['id'], {}).get('contexts', {}).get(config)
            record = (old if config == 'wiki' else new).get(key)
            if record and ctx and record.get('input_hash') == generation_key(row, ctx):
                records[key] = record
    sets = {'valid199': summarize(valid, contexts, records), 'all204': summarize(rows, contexts, records)}
    recommended = recommendation(sets['valid199']['all'])
    path = ALGO / 'calls.jsonl'
    calls = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    counts = Counter((call['stage'], call['model'], call['status']) for call in calls)
    stale = sum(key not in records for key in new)
    result = {'works': select_works(), 'question_ids': {'valid199': [row['id'] for row in valid],
                                                       'all204': [row['id'] for row in rows]},
              'sets': sets, 'recommendation': recommended, 'calls': [
                  {'stage': stage, 'model': model, 'status': status, 'count': count}
                  for (stage, model, status), count in sorted(counts.items())],
              'call_count': len(calls), 'call_failures': sum(call['status'] != 'success' for call in calls),
              'w9_reused_calls': sum(record.get('reused_w9_calls', 0) for key, record in records.items() if not key.endswith(':wiki')),
              'wiki_reused_rows': sum(key.endswith(':wiki') for key in records), 'stale_new_records': stale,
              'rate_stopped': (ALGO / 'rate-limit.stop').exists()}
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / 'ko-timechara-v2-wiki-algo.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    fixed = REPORT.read_text(encoding='utf-8').split('\n## 1단계', 1)[0].rstrip()
    lines = [fixed, '\n## 1단계: 모델 호출 없는 검색 진단\n', '| 집합 | 유형 | 구성 | 정답 사건 포함 / 문맥 준비 | 비율 |', '|---|---|---|---:|---:|']
    for name, groups_ in sets.items():
        for kind, block in groups_.items():
            for config, hit in block['retrieval'].items():
                ratio = '-' if hit['rate'] is None else f"{hit['rate']:.3f}"
                lines.append(f"| {name} | {kind} | {config} | {hit['hits']}/{hit['n']} | {ratio} |")
    lines += ['', '| 집합 | 유형 | 구성 쌍 | 평균 공통 사건 수 | 평균 Jaccard | 같은 집합 / 문항 |',
              '|---|---|---|---:|---:|---:|']
    for name, groups_ in sets.items():
        for kind, block in groups_.items():
            for pair, value in block['overlaps'].items():
                common = '-' if value['mean_common'] is None else f"{value['mean_common']:.3f}"
                jaccard = '-' if value['mean_jaccard'] is None else f"{value['mean_jaccard']:.3f}"
                lines.append(f"| {name} | {kind} | {pair} | {common} | {jaccard} | {value['same']}/{value['n']} |")
    lines += ['\n## 2단계: 답변 정확도\n', '| 집합 | 유형 | 구성 | 정확도와 Wilson 95% | 평균 문맥 글자 |',
              '|---|---|---|---|---:|']
    for name, groups_ in sets.items():
        for kind, block in groups_.items():
            for config, score in block['scores'].items():
                length = block['context_chars'][config]['mean']
                lines.append(f"| {name} | {kind} | {config} | {score_cell(score)} | {'-' if length is None else f'{length:.1f}'} |")
    lines += ['', '| 집합 | 유형 | 구성 A 대 B | A만 정답 : B만 정답 | 짝 | 평균 차이 | 양측 p |', '|---|---|---|---:|---:|---:|---:|']
    for name, groups_ in sets.items():
        for kind, block in groups_.items():
            for name_pair, pair in block['pairs'].items():
                delta = '-' if pair['difference'] is None else f"{pair['difference']:+.3f}"
                p = '-' if pair['p'] is None else f"{pair['p']:.4g}"
                lines.append(f"| {name} | {kind} | {name_pair} | {pair['up']}:{pair['down']} | {pair['n']} | {delta} | {p} |")
    lines += ['\n## 판정 규칙에 따른 권고\n']
    if recommended['recommended']:
        best, chosen = recommended['best'], recommended['recommended']
        scores = sets['valid199']['all']['scores']
        pair = sets['valid199']['all']['pairs'].get(f'{chosen}|{best}')
        if pair is None and chosen != best:
            pair = sets['valid199']['all']['pairs'][f'{best}|{chosen}']
        comparison = '' if pair is None else f" 두 구성의 양측 정확 부호 검정은 p={pair['p']:.4g}다."
        lines.append(f"타당 199문항에서 최고 정확도는 {best} {scores[best]['correct']}/{scores[best]['n']}이며, 사전 규칙에 따른 권고는 {chosen} {scores[chosen]['correct']}/{scores[chosen]['n']}이다.{comparison} p≥0.05는 동등함을 증명하지 않는다.")
    else:
        lines.append('모든 구성의 타당 문항 점수 또는 필요한 짝 비교가 완전하지 않아 권고를 확정하지 않는다.')
    lines += ['\n## 호출·실패 수\n', f"W10 신규 게이트웨이 호출 {len(calls)}건, 실패 {result['call_failures']}건, W9 입력 캐시 재사용 {result['w9_reused_calls']}회, W9 wiki 결과 재사용 {result['wiki_reused_rows']}건, 연속 429 중단 {result['rate_stopped']}. 최초 호출에서 미완료였던 채점은 동일 입력으로 재시도했고 최종 점수 없는 과제는 0건이다.",
              '', '| 단계 | 모델 | 상태 | 수 |', '|---|---|---|---:|']
    for (stage, model, status), count in sorted(counts.items()):
        lines.append(f'| {stage} | {model} | {status} | {count} |')
    lines += ['\n## 한계\n', '- W9의 자동 생성 세계관과 자동 채점 결과를 그대로 사용한다. 원문 인용 겹침 진단은 사건 대응의 근사이며 관계의 인물 지식이 정확함을 보증하지 않는다.',
              '- 질문에 이름이 글자 그대로 포함됐는지 부분 문자열로 판단하므로 짧은 이름이 다른 단어에 포함되어 시작점으로 선택될 수 있다. W9의 각 관계 인지 시작 회차는 생성된 회차로 기록돼 있다.',
              '- 최고 구성을 같은 표본에서 고른 뒤 비교한 선택 규칙이며, 유의하지 않다는 결과는 실질적 동등성을 증명하지 않는다. 같은 작품·인물에서 나온 문항 간 상관도 고려하지 않았다.',
              f"- 새 결과 중 현재 입력 해시와 맞지 않는 기록 {stale}건을 제외했다. W9 wiki와 새 구성은 역할 지시·문맥 표현은 같지만 순위에 따라 문맥 순서와 내용이 달라질 수 있다.",
              '\n## 재현 명령\n', '```sh', 'cd backend/ai-service', 'export OPENBLAS_NUM_THREADS=1',
              "env -u OPENAI_API_KEY uv run --locked --extra dev python -m pytest -m 'not integration' eval/novelbrain/ko_timechara/kw_algo_test.py",
              'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/kw_algo_run.py prepare',
              'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/kw_algo_report.py',
              'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/kw_algo_run.py evaluate',
              'env -u OPENAI_API_KEY uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_timechara/kw_algo_report.py', '```']
    complete = (len(contexts) == len(rows) and all(f"{row['id']}:{config}" in records and
                records[f"{row['id']}:{config}"].get('score') in (0, 1) for row in rows for config in CONFIGS))
    lines += ['', 'W10_DONE' if complete and recommended['recommended'] and not result['rate_stopped'] else 'W10_INCOMPLETE']
    REPORT.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(f"report complete={complete}, recommendation={recommended['recommended']}, calls={len(calls)}, failures={result['call_failures']}", flush=True)


if __name__ == '__main__':
    report()
