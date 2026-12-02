"""집필 v3 평가 실행 기록(#1029, docs/evaluation/writing-v3.md): 접수·상태·조회와 워커 실행. 정본은 Langfuse(store의 trace·관측·점수)이고 따로 저장하지 않는다.

상태는 실행 trace의 관측에서 정한다: 종료(writing_eval.finished, 여럿이면 가장 늦은 것)의 status → completed|failed, 없고 시작(writing_eval.started)이 있으면 running,
접수(writing_eval.accepted)만 있으면 queued. 대기가 QUEUED_LIMIT·실행이 RUNNING_LIMIT을 넘기면 워커가 죽은 것으로 보고 failed(NO_WORKER)다.
"""
import logging
import os
import secrets
from datetime import datetime, timedelta, timezone

from app import tracing
from app.evaluation.writing import novelbrain, runner, store
from app.evaluation.writing.models import (Status, WritingEvaluationRequest, WritingRun, WritingRunAccepted, WritingRunDetail,
                                           WritingRuns)
from app.evaluation.writing.results import ROLES, summarize

logger = logging.getLogger(__name__)

LOOKBACK = timedelta(days=180)
QUEUED_LIMIT = timedelta(minutes=30)
RUNNING_LIMIT = timedelta(hours=6)  # P 33회와 반복별 격리 작품 시드가 한 실행이다
NO_WORKER = '평가 워커가 응답하지 않아 끝내지 못했어요.'
NOT_QUEUED = '평가를 큐에 올리지 못했어요.'
RUN_FAILED = '평가를 끝내지 못했어요.'
# 역할이 쓰는 프롬프트(app/prompts.py SEEDS). 실행 때 production 버전을 실행 기록에 남긴다.
ROLE_PROMPTS = {
    'guard': ('decision_guard.judge',), 'main': ('orchestration.main',), 'qa': ('story_context.answer',),
    'review': ('manuscript_review.mechanical', 'manuscript_review.semantic'),
    'world': ('world_review.check', 'world_review.enrich', 'world_review.impact'),
    'editing': ('writing_editing.plan', 'writing_editing.draft', 'writing_editing.patch', 'writing_editing.plan_pick', 'writing_editing.plan_revise'),
    'research': ('web_research.search', 'research.pick', 'research.refer'), 'rating': ('rating.assess',),
}


class WritingEvaluationFailure(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def start(request: WritingEvaluationRequest, now: datetime | None = None) -> WritingRunAccepted:
    """실행을 접수한다: 같은 대상(전체 또는 그 역할)이 대기·실행 중이면 409, 실행 정보를 Langfuse에 남긴 뒤 jobs 큐에 올린다(못 올리면 실패로 닫고 503)."""
    now = now or datetime.now(timezone.utc)
    client = _client()
    roles = [request.role] if request.role else list(ROLES)
    modes = ['P'] if request.role is None else ['G', 'N'] if request.role in novelbrain.ROLES else ['G']
    if any(run.status in ('queued', 'running') and run.source == 'run' and run.roles == roles and run.modes == modes for run in list_runs(now).items):
        raise WritingEvaluationFailure(409, '같은 평가가 이미 대기 중이거나 실행 중이에요.')
    run_id = f"writing-{request.role or 'pipeline'}-{now.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}"
    run = {'id': run_id, 'label': 'v3', 'source': 'run', 'modes': modes, 'roles': roles, 'startedAt': now.isoformat(),
           'model': os.environ.get('OPENAI_MODEL') or None, 'judge': os.environ.get('EVALUATION_JUDGE_MODEL') or os.environ.get('OPENAI_MODEL') or None,
           'appCommit': os.environ.get('APP_COMMIT') or None, 'costUsd': None, 'costEstimated': True, 'prompts': _prompts(client, roles)}
    store.accepted(client, run)
    try:
        _enqueue(run)
    except Exception as error:  # 브로커 연결·인증 실패 등. 메시지에 브로커 주소·자격이 섞일 수 있어 클래스만 남긴다
        logger.error('집필 평가 %s 큐 발행 실패: %s', run_id, type(error).__name__)
        store.finished(client, run_id, 'failed', error=NOT_QUEUED)
        client.flush()
        raise WritingEvaluationFailure(503, NOT_QUEUED) from None
    client.flush()
    return WritingRunAccepted(runId=run_id)


def list_runs(now: datetime | None = None) -> WritingRuns:
    """최근 LOOKBACK 안에 접수한 실행(최신 먼저). 요약은 싣지 않는다."""
    now = now or datetime.now(timezone.utc)
    client = _client()
    found = {name: _observations(client, name=name, from_start_time=now - LOOKBACK) for name in (store.ACCEPTED, store.STARTED, store.FINISHED)}
    views = [_view(accepted, [o for o in found[store.STARTED] if o.trace_id == accepted.trace_id],
                   [o for o in found[store.FINISHED] if o.trace_id == accepted.trace_id], now)
             for accepted in _latest_per_trace(found[store.ACCEPTED])]
    return WritingRuns(items=sorted(views, key=lambda run: run.startedAt, reverse=True))


def get_run(run_id: str, now: datetime | None = None) -> WritingRunDetail:
    now = now or datetime.now(timezone.utc)
    client, trace = _client(), store.trace_id(run_id)
    # trace id만으로 거르면 Langfuse가 전 기간을 훑어 수 분 걸린다(E2E): 목록과 같은 이름·기간으로 읽고 여기서 거른다
    seen = [o for name in (store.ACCEPTED, store.STARTED, store.FINISHED)
            for o in _observations(client, name=name, from_start_time=now - LOOKBACK) if o.trace_id == trace]
    accepted = _latest_per_trace([o for o in seen if o.name == store.ACCEPTED])
    if not accepted:
        raise WritingEvaluationFailure(404, '평가 실행을 찾을 수 없어요.')
    finished = [o for o in seen if o.name == store.FINISHED]
    view = _view(accepted[0], [o for o in seen if o.name == store.STARTED], finished, now)
    summary = (max(finished, key=lambda o: o.start_time).output or {}).get('summary') if finished else None
    return WritingRunDetail(**view.model_dump(), summary=_without_search(summary))


def run_job(run: dict) -> None:
    """워커의 실행(예외를 올리지 않는다): 시작을 남기고 실행기를 돌려 결과 점수와 요약을 남긴다. 실패는 고정 문구로 닫고 예외 이름만 로그에 남긴다."""
    client = _client()
    try:
        store.started(client, run['id'])
        results, scenarios, executions = runner.run(run)
        store.scores(client, results, datetime.fromisoformat(run['startedAt']))
        store.finished(client, run['id'], 'completed', summary=summarize(results, scenarios, executions))
    except Exception as error:  # 입력·응답 본문이 섞일 수 있어 메시지를 남기지 않는다
        logger.error('집필 평가 %s 실패: %s', run['id'], type(error).__name__)
        store.finished(client, run['id'], 'failed', error=RUN_FAILED)
    client.flush()


def _view(accepted, started: list, finished: list, now: datetime) -> WritingRun:
    run = dict(accepted.input or {})
    run['modes'] = [m for m in run.get('modes', []) if m != 'S']   # 2026-12-02 전 기록의 옛 검색(S)은 N으로 바뀌어 계약에 없다
    status: Status
    error = None
    finished_at = None
    if finished:
        last = max(finished, key=lambda o: o.start_time)
        status, error, finished_at = (last.output or {}).get('status', 'failed'), (last.output or {}).get('error'), last.start_time.isoformat()
    elif started:
        status = 'running' if now - max(o.start_time for o in started) <= RUNNING_LIMIT else 'failed'
    else:
        status = 'queued' if now - accepted.start_time <= QUEUED_LIMIT else 'failed'
    if status == 'failed' and not finished:
        error = NO_WORKER
    return WritingRun(**{**run, 'status': status, 'error': error, 'finishedAt': finished_at})


def _without_search(summary: dict | None) -> dict | None:
    """2026-12-02 전 요약에 남은 옛 검색(S) 집계를 뺀다(S는 NovelBrain N으로 바뀌어 계약에 없다)."""
    if not summary:
        return summary
    return {**summary, 'counts': {k: v for k, v in summary.get('counts', {}).items() if k != 'S'},
            'roles': [{**r, 'metrics': [m for m in r.get('metrics', []) if m.get('mode') != 'S']} for r in summary.get('roles', [])]}


def _latest_per_trace(observations: list) -> list:
    latest = {}
    for o in observations:
        if o.trace_id not in latest or o.start_time > latest[o.trace_id].start_time:
            latest[o.trace_id] = o
    return list(latest.values())


def _prompts(client, roles: list[str]) -> dict:
    """역할마다 그 역할 프롬프트의 production 버전(읽지 못하면 None: 코드 시드로 돈다)."""
    def version(name):
        try:
            return client.get_prompt(name, label='production').version
        except Exception:  # 없거나 읽지 못한 프롬프트는 버전을 모른다고 남긴다(실행을 막지 않는다)
            return None
    return {role: {'source': 'langfuse', 'versions': {name: version(name) for name in ROLE_PROMPTS[role]}} for role in roles}


def _enqueue(run: dict) -> None:
    from app.jobs.worker import run_writing_evaluation
    run_writing_evaluation.delay(run)


def _observations(client, **query) -> list:
    """Langfuse 관측(v2)을 끝까지 읽는다. 실패는 원인 메시지 없이 502다."""
    items, cursor = [], None
    try:
        while True:
            page = client.api.observations.get_many(fields='core,basic,io', limit=100, cursor=cursor, **query)
            items += [store.parsed(o) for o in page.data]
            cursor = page.meta.cursor if page.meta else None
            if not cursor:
                return items
    except Exception:  # 외부 SDK 예외 메시지는 입력을 담을 수 있다
        raise WritingEvaluationFailure(502, 'Langfuse 요청에 실패했습니다.') from None


def _client():
    if not tracing.enabled():
        raise WritingEvaluationFailure(503, 'Langfuse 설정이 필요합니다.')
    return tracing.client()
