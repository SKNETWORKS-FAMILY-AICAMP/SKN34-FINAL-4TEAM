from fastapi import APIRouter, Header, HTTPException, Request

from app import tracing
from app.internal_auth import require_internal_token
from app.comment_feedback.models import BatchInput, PrimaryOutput
from app.comment_feedback.service import VERSION, G2_VERSION

router = APIRouter()


@router.get("/internal/v1/comments/feedback/ready")
def feedback_ready(request: Request, x_internal_token: str = Header(default="")):
    require_internal_token(x_internal_token)
    if (request.app.state.feedback_classifier is None or
            request.app.state.feedback_primary is None):
        raise HTTPException(503, "댓글 분석 모델을 사용할 수 없습니다.")
    return {"status": "ready"}


@router.post("/internal/v1/comments/feedback/batch", response_model=list[PrimaryOutput])
def classify_batch(data: BatchInput, request: Request, x_internal_token: str = Header(default=""),
                   x_user_authorization: str = Header(default="")) -> list[PrimaryOutput]:
    """댓글 묶음의 피드백 판정과 양성 행의 대표 항목을 반환한다. X-User-Authorization(선택)은 추적의 회원 식별에만 쓴다."""
    require_internal_token(x_internal_token)
    with tracing.request("comment_feedback", user_id=tracing.member_id(x_user_authorization)):
        binary = request.app.state.feedback_classifier
        if binary is None:
            raise HTTPException(503, "피드백 분류기를 사용할 수 없습니다.")
        try:
            scores = binary.probabilities([i.text for i in data.items])
            eligible = [i for i,p in zip(data.items, scores, strict=True) if p > binary.threshold]
            labels = {}
            if eligible:
                primary = request.app.state.feedback_primary
                labels = dict(zip((i.id for i in eligible), primary.labels([i.text for i in eligible]), strict=True))
            return [PrimaryOutput(id=i.id, isFeedback=p > binary.threshold, feedbackProbability=p,
                                  threshold=binary.threshold, modelVersion=VERSION, aspectVersion=G2_VERSION,
                                  primaryAspect=labels.get(i.id)) for i,p in zip(data.items,scores,strict=True)]
        except Exception:
            raise HTTPException(503, "댓글 배치 추론 실패") from None

@router.get("/internal/v2/comments/feedback/ready")
def multi_ready(request: Request, x_internal_token: str = Header(default="")):
    require_internal_token(x_internal_token)
    binary = request.app.state.feedback_classifier
    if binary is None or binary.threshold != 0.5 or not request.app.state.feedback_multi:
        raise HTTPException(503, "다중 항목 분석 모델을 사용할 수 없습니다.")
    return {"status": "ready"}


@router.post("/internal/v2/comments/feedback/batch")
def multi_batch(data: BatchInput, request: Request, x_internal_token: str = Header(default=""),
                x_user_authorization: str = Header(default="")):
    from app.comment_feedback.multi import classify
    require_internal_token(x_internal_token)
    with tracing.request("comment_feedback", user_id=tracing.member_id(x_user_authorization)):
        multi_ready(request, x_internal_token)
        aspect, direction = request.app.state.feedback_multi
        try:
            return classify([i.id for i in data.items], [i.text for i in data.items],
                            request.app.state.feedback_classifier.probabilities,
                            aspect.probabilities, direction.probabilities)
        except Exception:
            raise HTTPException(503, "다중 항목 배치 추론 실패") from None
