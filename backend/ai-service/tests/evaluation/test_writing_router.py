"""집필 v3 평가 내부 API(app/evaluation/writing/router.py, #1029): 내부 토큰과 실패의 HTTP 변환."""
import pytest
from fastapi import HTTPException

from app.evaluation.writing import router
from app.evaluation.writing import runs
from app.evaluation.writing.models import WritingEvaluationRequest, WritingRunAccepted, WritingRuns


@pytest.fixture(autouse=True)
def token(monkeypatch):
    monkeypatch.setenv('INTERNAL_TOKEN', 'eval-token')


def test_every_route_needs_the_internal_token(monkeypatch):
    monkeypatch.setattr(runs, 'start', lambda request: pytest.fail('토큰 없이 실행됐다'))
    for call in (lambda: router.start(WritingEvaluationRequest(), 'wrong'), lambda: router.runs('wrong'), lambda: router.run('r1', 'wrong')):
        with pytest.raises(HTTPException) as error:
            call()
        assert error.value.status_code == 403


def test_routes_pass_results_and_turn_failures_into_their_status(monkeypatch):
    monkeypatch.setattr(runs, 'start', lambda request: WritingRunAccepted(runId='writing-pipeline-1'))
    monkeypatch.setattr(runs, 'list_runs', lambda: WritingRuns(items=[]))

    def missing(run_id):
        raise runs.WritingEvaluationFailure(404, '평가 실행을 찾을 수 없어요.')
    monkeypatch.setattr(runs, 'get_run', missing)

    assert router.start(WritingEvaluationRequest(), 'eval-token').runId == 'writing-pipeline-1'
    assert router.runs('eval-token').items == []
    with pytest.raises(HTTPException) as error:
        router.run('nope', 'eval-token')
    assert (error.value.status_code, error.value.detail) == (404, '평가 실행을 찾을 수 없어요.')
