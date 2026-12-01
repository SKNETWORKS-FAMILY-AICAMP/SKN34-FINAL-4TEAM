"""배치 라우트는 단건과 같이 요청 trace 하나를 연다. TestClient 없이 함수로 확인한다."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.comment_feedback.models import BatchInput, BatchItem
from app.comment_feedback.router import classify_batch, router


def test_single_feedback_route_is_removed():
    paths = {route.path for route in router.routes}
    assert "/internal/v1/comments/feedback" not in paths
    assert "/internal/v1/comments/feedback/batch" in paths


def test_batch_opens_comment_feedback_trace(monkeypatch):
    monkeypatch.setenv("INTERNAL_TOKEN", "unit-test")
    opened = []

    @contextmanager
    def fake_request(feature, *, user_id=None, **_):
        opened.append((feature, user_id))
        yield SimpleNamespace(status="success")

    monkeypatch.setattr("app.comment_feedback.router.tracing.request", fake_request)
    monkeypatch.setattr("app.comment_feedback.router.tracing.member_id", lambda header: "m-1" if header else None)
    binary = SimpleNamespace(threshold=0.5, probabilities=lambda texts: [0.5])
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        feedback_classifier=binary, feedback_primary=None)))
    data = BatchInput(items=[BatchItem(id="1", text="문장")])

    out = classify_batch(data, request, "unit-test", "Bearer raw")
    assert opened == [("comment_feedback", "m-1")]
    assert out[0].isFeedback is False and out[0].feedbackProbability == 0.5

    request.app.state.feedback_classifier = None
    with pytest.raises(HTTPException) as error:
        classify_batch(data, request, "unit-test", "")
    assert error.value.status_code == 503
    assert error.value.detail == "피드백 분류기를 사용할 수 없습니다."
    assert opened[-1] == ("comment_feedback", None)
