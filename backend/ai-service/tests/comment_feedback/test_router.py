"""배치 라우트는 단건과 같이 요청 trace 하나를 연다. TestClient 없이 함수로 확인한다."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.comment_feedback.models import BatchInput, BatchItem
from app.comment_feedback.router import classify_batch, multi_batch, router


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


@pytest.fixture
def multi_request(monkeypatch):
    monkeypatch.setenv("INTERNAL_TOKEN", "unit-test")
    binary = SimpleNamespace(threshold=0.5, probabilities=lambda texts: [0.9])
    aspect = SimpleNamespace(probabilities=lambda texts: [])
    direction = SimpleNamespace(probabilities=lambda pairs: [])
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        feedback_classifier=binary, feedback_multi=(aspect, direction))))


@pytest.fixture
def multi_data():
    return BatchInput(items=[BatchItem(id="1", text="문장")])


def test_multi_batch_rejects_invalid_token(monkeypatch, multi_request, multi_data):
    opened = []
    monkeypatch.setattr("app.comment_feedback.router.tracing.request", lambda *a, **k: opened.append(True))

    with pytest.raises(HTTPException) as error:
        multi_batch(multi_data, multi_request, "invalid")
    assert error.value.status_code == 403
    assert opened == []


@pytest.mark.parametrize("unavailable", ["binary", "multi", "threshold"])
def test_multi_batch_rejects_unavailable_models(monkeypatch, multi_request, multi_data, unavailable):
    opened = []

    @contextmanager
    def fake_request(feature, *, user_id):
        opened.append((feature, user_id))
        yield

    monkeypatch.setattr("app.comment_feedback.router.tracing.request", fake_request)
    monkeypatch.setattr("app.comment_feedback.router.tracing.member_id", lambda header: None)
    state = multi_request.app.state
    if unavailable == "binary":
        state.feedback_classifier = None
    elif unavailable == "multi":
        state.feedback_multi = None
    else:
        state.feedback_classifier.threshold = 0.4

    with pytest.raises(HTTPException) as error:
        multi_batch(multi_data, multi_request, "unit-test", "")
    assert error.value.status_code == 503
    assert error.value.detail == "다중 항목 분석 모델을 사용할 수 없습니다."
    assert opened == [("comment_feedback", None)]


def test_multi_batch_opens_trace_and_returns_classification(monkeypatch, multi_request, multi_data):
    opened = []
    headers = []
    result = [{"id": "1", "isFeedback": True}]

    @contextmanager
    def fake_request(feature, *, user_id):
        opened.append((feature, user_id))
        yield
        opened.append("closed")

    def member_id(header):
        headers.append(header)
        return "m-1"

    def classify(ids, texts, binary, aspect, direction):
        state = multi_request.app.state
        assert opened == [("comment_feedback", "m-1")]
        assert (ids, texts) == (["1"], ["문장"])
        assert binary is state.feedback_classifier.probabilities
        assert aspect is state.feedback_multi[0].probabilities
        assert direction is state.feedback_multi[1].probabilities
        return result

    monkeypatch.setattr("app.comment_feedback.router.tracing.request", fake_request)
    monkeypatch.setattr("app.comment_feedback.router.tracing.member_id", member_id)
    monkeypatch.setattr("app.comment_feedback.multi.classify", classify)

    assert multi_batch(multi_data, multi_request, "unit-test", "Bearer raw") is result
    assert headers == ["Bearer raw"]
    assert opened == [("comment_feedback", "m-1"), "closed"]


def test_multi_batch_returns_503_on_inference_failure(monkeypatch, multi_request, multi_data):
    failed = []

    @contextmanager
    def fake_request(feature, *, user_id):
        try:
            yield
        except HTTPException as error:
            failed.append((feature, user_id, error.status_code))
            raise

    def fail(*_):
        raise RuntimeError("internal details")

    monkeypatch.setattr("app.comment_feedback.router.tracing.request", fake_request)
    monkeypatch.setattr("app.comment_feedback.router.tracing.member_id", lambda header: None)
    monkeypatch.setattr("app.comment_feedback.multi.classify", fail)
    with pytest.raises(HTTPException) as error:
        multi_batch(multi_data, multi_request, "unit-test", "")
    assert error.value.status_code == 503
    assert error.value.detail == "다중 항목 배치 추론 실패"
    assert failed == [("comment_feedback", None, 503)]
