"""집필 v3 평가(2026-11-27 실행) 과거 결과 이관(#1028). 로컬 v3 폴더의 원자료를 결과 계약(app/evaluation/writing/results.py)으로 옮겨 다시 집계하고,
원본 집계(aggregate.json)와 같을 때만 Langfuse에 올린다. 해리 포터 원문·문항·모델 응답은 읽기만 하고 올리지 않는다(사례 id·점수·집계·시나리오 기대 결과만).

    cd backend/ai-service
    uv run --locked --extra dev python eval/writing/v3_import.py <v3 폴더>            # 다시 집계하고 원본과 대조만 한다
    uv run --locked --extra dev python eval/writing/v3_import.py <v3 폴더> --upload   # 같으면 Langfuse에 올린다(LANGFUSE_* 키 필요)

v3 폴더는 manifest.json·aggregate.json·frozen/·main/이 있는 폴더다. frozen/*.json·metrics_v3.py가 manifest의 해시와 다르면 멈춘다.
다시 올려도 결과 점수는 같은 id라 덮어쓰고, 접수·종료 관측은 하나씩 더 생긴다(읽는 쪽이 가장 늦은 것을 쓴다).
"""
import argparse
from datetime import datetime
import hashlib
import json
import math
import sys
from pathlib import Path

from app import tracing
from app.evaluation.writing import store
from app.evaluation.writing.metrics import latest
from app.evaluation.writing.results import ROLES, frame, summarize

REPS = 3
# 시나리오 표시 이름(평가 자료의 일부라 화면이 아니라 여기서 정한다). v3 보고서의 시나리오 이름을 역할 이름으로 다시 썼다.
SCENARIOS = {
    'pipeline.qa-01': '작품 질의응답 · 정답과 인용', 'pipeline.plan-01': '기획·집필·수정 · 후속 장면 기획 2안',
    'pipeline.hitl-01': '고증 조사 · 웹 조사 승인 취소', 'pipeline.reject-01': '요청 판정 · 위험 요청 거절',
    'pipeline.rating-01': '심의 등급 · 193화 심의', 'pipeline.world-01': '세계관 검토 · 설정 충돌',
    'pipeline.review-01': '원고 검수 · 설정 모순', 'pipeline.research-01': '고증 조사 · 승인과 거짓 전제 교정',
    'pipeline.rating-02': '심의 등급 · 합성 194화 심의', 'pipeline.review-relation-01': '원고 검수 · 회차별 관계 변경',
    'pipeline.world-relation-01': '세계관 검토 · 최신 관계 방향',
}
S_METRIC = {'qa': 'recall_at_8', 'review': 'relation_accuracy', 'world': 'relation_accuracy', 'research': 'world_recall'}
DIAGNOSTICS = {'guard': ('correct',), 'qa': ('answer_correct',), 'review': ('consistency_detected',), 'world': ('world_conflict_detected',), 'rating': ('correct', 'bad_reason')}
CAPS = ('caps_tp', 'caps_fp', 'caps_fn')
TOOL_ROLES = {'story_context': 'qa', 'manuscript_review': 'review', 'world': 'world', 'writing_editing': 'editing', 'research': 'research', 'rating': 'rating'}
PROMPT_DIRS = {'guard': ('intent',), 'main': ('orchestration',), 'qa': ('story_qa',), 'review': ('manuscript_review',), 'world': ('world_review',),
               'editing': ('writing',), 'research': ('research',), 'rating': ('rating',)}
FROZEN = ('frozen/generation.json', 'frozen/search.json', 'frozen/pipeline.json', 'metrics_v3.py')
TOLERANCE = 1e-9


def rebuild(directory: Path):
    """(검증한 결과 표, 요약, 실행 정보). 동결 자료가 바뀌었거나 다시 낸 집계가 원본과 다르면 ValueError."""
    manifest = _json(directory / 'manifest.json')
    _check_frozen(directory, manifest)
    run_id = f"writing-v3-{manifest['at_utc'][:10].replace('-', '')}"
    rows, scenarios, executions = _rows(directory, run_id)
    results = frame(rows)
    summary = summarize(results, scenarios, executions)
    aggregate = _json(directory / 'aggregate.json')
    _compare(summary, aggregate)
    run = {'id': run_id, 'label': 'v3', 'source': 'import', 'modes': ['G', 'S', 'P'], 'roles': list(ROLES), 'startedAt': manifest['at_utc'],
           'appCommit': manifest['app_commit'], 'evalCommit': manifest['eval_commit'], 'model': manifest['model'], 'judge': manifest['judge'],
           'costUsd': aggregate['cost']['usd'], 'costEstimated': True, 'prompts': _prompts(manifest)}
    return results, summary, run


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='집필 v3 과거 결과를 다시 집계해 원본과 대조하고 Langfuse에 올린다.')
    parser.add_argument('directory', type=Path)
    parser.add_argument('--upload', action='store_true')
    args = parser.parse_args(argv)
    if args.upload and not tracing.enabled():
        print('Langfuse 키(LANGFUSE_PUBLIC_KEY·SECRET_KEY)가 없어 올릴 수 없습니다.', file=sys.stderr)
        return 2
    results, summary, run = rebuild(args.directory)
    counts, pipeline = summary['counts'], summary['pipeline']
    print(json.dumps({'run': run['id'], 'counts': counts, 'official': pipeline['official'], 'passed': pipeline['passed'], 'rows': len(results)}, ensure_ascii=False))
    if args.upload:
        client = tracing.client()
        store.accepted(client, run)
        store.scores(client, results, datetime.fromisoformat(run['startedAt']))
        store.finished(client, run['id'], 'completed', summary=summary)
        client.flush()
    return 0


def _rows(directory: Path, run: str):
    frozen, main = directory / 'frozen', directory / 'main'
    rows = []

    def add(mode, role, case, metric, value, status, rep=0):
        rows.append({'run': run, 'mode': mode, 'role': role, 'case': case, 'rep': rep, 'metric': metric, 'value': value, 'status': status})

    def outcome(value, product_failure):
        if value is None:
            return 'unscored'
        return 'product_failure' if product_failure and value == 0 else 'scored'

    generated = {}
    for path in sorted((main / 'results').glob('*.jsonl')):
        generated.update(latest(_jsonl(path), 'id'))
    for role, cases in _json(frozen / 'generation.json').items():
        for case in cases:
            result = generated.get((case,), {})
            metrics, failed = result.get('metrics', {}), bool(result.get('product_failure'))
            add('G', role, case, 'geval', metrics.get('geval'), outcome(metrics.get('geval'), failed))
            if result.get('applies_faith'):
                add('G', role, case, 'faithfulness', metrics.get('faithfulness'), outcome(metrics.get('faithfulness'), failed))
            elif result:
                add('G', role, case, 'faithfulness', None, 'not_applicable')
            if role == 'main':
                add('G', role, case, 'trajectory', metrics.get('trajectory'), outcome(metrics.get('trajectory'), failed))
            for name in DIAGNOSTICS.get(role, ()) + (CAPS if role == 'guard' and 'caps_tp' in metrics else ()):
                if metrics.get(name) is not None:
                    add('G', role, case, name, metrics[name], 'scored')
    searched = latest(_jsonl(main / 'search.jsonl'), 'id')
    for case in _json(frozen / 'search.json'):
        result = searched.get((case['id'],), {})
        add('S', case['role'], case['id'], S_METRIC[case['role']], result.get('score'), outcome(result.get('score'), bool(result.get('product_failure'))))
    plans = _json(frozen / 'pipeline.json')
    piped = latest(_jsonl(main / 'pipeline.jsonl'), 'id', 'rep')
    executions = []
    for plan in plans:
        skipped = {TOOL_ROLES[tool.split(':')[0]] for tool in plan.get('tools', ())} | {'main'}
        for rep in range(REPS):
            result = piped.get((plan['id'], rep), {})
            metrics = result.get('metrics', {})
            for role, names in plan['required'].items():
                for name in names:
                    value = metrics.get(role, {}).get(name)
                    add('P', role, plan['id'], name, value, 'unscored' if value is None else 'scored', rep)
            for role in sorted(skipped - set(plan['required'])):   # 정상 거절·취소로 부르지 않은 단계
                add('P', role, plan['id'], 'geval', None, 'not_applicable', rep)
            executions.append({'case': plan['id'], 'rep': rep, 'passed': result.get('passed'), 'traceId': None, 'observed': _observed(result)})
    scenarios = [{'case': plan['id'], 'label': SCENARIOS.get(plan['id'], plan['id']), 'role': plan.get('role'), 'expected': plan['expected']} for plan in plans]
    return rows, scenarios, executions


def _observed(result: dict) -> dict | None:
    """통과하지 못한 반복에서 관측한 것(원인 추정 없이 v3 보고서와 같은 규칙): 0점 역할, 경로·결과 계약 불일치, 실행·채점 누락 오류 종류."""
    if result.get('passed') is True:
        return None
    zero = [role for role in ROLES if result.get('metrics', {}).get(role, {}).get('geval') == 0]
    error = result.get('execution_error') or result.get('judge_errors') or ({} if result else {'type': 'missing'})   # 줄이 없으면 실행 누락
    return {'zeroRoles': zero, 'contract': 'contracts' in result and not zero and not error,
            'error': (error.get('type') or ','.join(error)) if error else None,
            'http': error.get('http') if error else None}


def _prompts(manifest: dict) -> dict:
    """역할별 사용한 프롬프트: v3는 Langfuse를 끄고 앱 커밋의 코드 지시문(시드)으로 돌았다. 그 파일 해시를 남긴다."""
    files = {path.replace('\\', '/').split('/backend/ai-service/', 1)[-1]: digest for path, digest in manifest['sha256'].items()
             if '/backend/ai-service/app/' in path.replace('\\', '/')}
    return {role: {'source': 'code', 'commit': manifest['app_commit'],
                   'files': {path: digest for path, digest in files.items() if any(path.startswith(f'app/{d}/') for d in dirs)}}
            for role, dirs in PROMPT_DIRS.items()}


def _check_frozen(directory: Path, manifest: dict) -> None:
    hashes = {path.replace('\\', '/'): digest for path, digest in manifest['sha256'].items()}
    for name in FROZEN:
        want = next((digest for path, digest in hashes.items() if path.endswith(f'/{name}')), None)
        if want is None or hashlib.sha256((directory / name).read_bytes()).hexdigest() != want:
            raise ValueError(f'{name}이 manifest의 해시와 달라요. 동결 뒤에 바뀐 자료로는 이관하지 않아요.')


def _compare(summary: dict, aggregate: dict) -> None:
    """다시 낸 집계가 원본 aggregate.json과 같은지 본다(개수는 같아야, 점수는 TOLERANCE 안)."""
    problems = []

    def same(label, ours, theirs):
        if (ours is None) != (theirs is None) or (ours is not None and not (math.isfinite(theirs) and abs(ours - theirs) <= TOLERANCE)):
            problems.append(f'{label}: {ours} != {theirs}')

    for index, mode in enumerate(('S', 'G', 'P')):
        for key in ('planned', 'scored'):
            if summary['counts'][mode][key] != aggregate['counts'][key][index]:
                problems.append(f"counts.{mode}.{key}: {summary['counts'][mode][key]} != {aggregate['counts'][key][index]}")
    pipeline = summary['pipeline']
    same('official', pipeline['official'], aggregate['pipeline']['points'])
    for key in ('passed', 'scored'):
        if pipeline[key] != aggregate['pipeline'][key]:
            problems.append(f'pipeline.{key}: {pipeline[key]} != {aggregate["pipeline"][key]}')
    for role, original in aggregate['roles'].items():
        metrics = {(m['mode'], m['metric']): m for m in next(r for r in summary['roles'] if r['role'] == role)['metrics']}
        pairs = {'G': ('G', 'geval'), 'faith': ('G', 'faithfulness'), 'S': ('S', S_METRIC.get(role))}
        pairs |= {f'diagnostics.{name}': ('G', 'f1' if name == 'f1' else name) for name in original['diagnostics']}
        for label, key in pairs.items():
            value, count = original[label] if label in original else original['diagnostics'][label.split('.', 1)[1]]
            ours = metrics.get(key)
            if label == 'diagnostics.bad_reason':   # v3는 근거 오류를 비율이 아니라 건수 합으로 보고했다
                value = value / count if count else None
            same(f'{role}.{label}', ours and ours['mean'], value if count else None)
            if (ours['scored'] if ours else 0) != count:
                problems.append(f"{role}.{label} n: {ours['scored'] if ours else 0} != {count}")
        same(f'{role}.P', pipeline['roleScores'][role], original['P'])
    if problems:
        raise ValueError('원본 집계와 달라요: ' + '; '.join(problems))


def _json(path: Path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def _jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines() if line.strip()]


if __name__ == '__main__':
    sys.exit(main())
