"""집필 v3 평가 내부 API(#1029, docs/evaluation/writing-v3.md). 운영 서비스가 실행을 접수시키고 결과·상태를 읽는다. 실행은 jobs 큐의 ai-jobs-worker가 한다."""
from fastapi import APIRouter, Header, HTTPException

from app.evaluation.writing import runs as service
from app.evaluation.writing.models import WritingEvaluationRequest, WritingRunAccepted, WritingRunDetail, WritingRuns
from app.internal_auth import require_internal_token

router = APIRouter()


@router.post('/internal/v1/writing-evaluations', status_code=202)
def start(data: WritingEvaluationRequest, x_internal_token: str = Header(default='')) -> WritingRunAccepted:
    """role이 없으면 전체 파이프라인(P), 있으면 그 역할의 G·S를 접수한다. 같은 대상이 대기·실행 중이면 409, 큐에 올리지 못하면 503."""
    require_internal_token(x_internal_token)
    return _call(service.start, data)


@router.get('/internal/v1/writing-evaluations')
def runs(x_internal_token: str = Header(default='')) -> WritingRuns:
    """최근 실행 목록(최신 먼저, 요약 없음)."""
    require_internal_token(x_internal_token)
    return _call(service.list_runs)


@router.get('/internal/v1/writing-evaluations/{run_id}')
def run(run_id: str, x_internal_token: str = Header(default='')) -> WritingRunDetail:
    """실행 하나와 요약(끝난 실행만)."""
    require_internal_token(x_internal_token)
    return _call(service.get_run, run_id)


def _call(action, *args):
    try:
        return action(*args)
    except service.WritingEvaluationFailure as error:
        raise HTTPException(error.status, str(error)) from None
