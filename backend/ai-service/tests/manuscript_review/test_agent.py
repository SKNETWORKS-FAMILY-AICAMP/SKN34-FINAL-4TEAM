import json

import pytest
from openai import OpenAIError

from app.manuscript_review import agent
from app.manuscript_review.errors import ReviewFailure
from app.manuscript_review.models import ReviewResult

from .stubs import fake_openai, finding


def test_review_sends_draft_and_settings_as_data_and_returns_meta(monkeypatch):
    parsed = ReviewResult(findings=[finding()], gaps=[])
    seen = fake_openai(monkeypatch, parsed)

    result, meta = agent.review('semantic', '서윤은 웃엇다.', [{'ref': 'card:seoyun', 'title': '서윤', 'text': '29세'}])

    assert seen['init']['store'] is False and seen['init']['model'] == 'test-model' and seen['init']['max_tokens'] == 16000
    assert seen['response_format']['json_schema']['name'] == 'ReviewResult'
    sent = json.loads(seen['messages'][-1].content)
    assert sent == {'check': 'semantic', 'draft': '서윤은 웃엇다.', 'settings': [{'ref': 'card:seoyun', 'title': '서윤', 'text': '29세'}]}
    assert result == parsed
    assert meta == {'model': 'resolved-model', 'providerResponseId': 'resp-1', 'usage': {'inputTokens': 10, 'outputTokens': 5}}


def test_review_is_traced_with_setting_refs_only(monkeypatch, spans):
    fake_openai(monkeypatch, ReviewResult(findings=[finding()], gaps=[]))

    agent.review('semantic', '서윤은 웃엇다.', [{'ref': 'card:seoyun', 'title': '서윤', 'text': '비밀 설정 본문'}])

    [span] = [s for s in spans() if s.name == 'manuscript_review.generation']
    recorded = json.loads(span.attributes['langfuse.observation.input'])
    # 원고 본문은 팀 결정으로 남기고, 설정 본문은 참조만 남긴다.
    assert recorded == {'check': 'semantic', 'draft': '서윤은 웃엇다.', 'settings': ['card:seoyun']}
    assert span.attributes['langfuse.observation.usage_details'] == '{"input": 10, "output": 5}'


def test_check_selects_its_own_instructions(monkeypatch):
    seen = fake_openai(monkeypatch, ReviewResult(findings=[], gaps=[]))
    agent.review('mechanical', '문장', [])
    mechanical = seen['messages'][0].content
    agent.review('semantic', '문장', [])
    assert mechanical != seen['messages'][0].content


def test_missing_model_settings_is_503(monkeypatch):
    fake_openai(monkeypatch)
    monkeypatch.delenv('OPENAI_MODEL')
    with pytest.raises(ReviewFailure) as error:
        agent.review('mechanical', '문장', [])
    assert error.value.status == 503


@pytest.mark.parametrize('kwargs, code', [
    ({'error': OpenAIError('down')}, 503),
    ({'text': '{"findings": "x"}'}, 502),
    ({'status': 'incomplete', 'parsed': ReviewResult(findings=[], gaps=[])}, 502),
    ({'text': ''}, 502),
])
def test_provider_failure_and_unreadable_output_are_errors(monkeypatch, kwargs, code):
    fake_openai(monkeypatch, **kwargs)
    with pytest.raises(ReviewFailure) as error:
        agent.review('mechanical', '문장', [])
    assert error.value.status == code


def test_spelling_is_no_longer_reviewed():
    # 맞춤법은 집필실 본문의 브라우저 맞춤법 밑줄이 맡는다(#1020). 검수 분류·지시·기능 설명에 남기지 않는다.
    from pydantic import ValidationError

    from app.intent.prompt import FEATURES
    from app.manuscript_review.prompt import INSTRUCTIONS
    from app.orchestration.tools import ask_manuscript_review

    with pytest.raises(ValidationError):
        finding(category='spelling')
    assert 'spelling' not in INSTRUCTIONS['mechanical'] and '맞춤법·띄어쓰기와 설정 충돌·감정·인과는 보지 않는다' in INSTRUCTIONS['mechanical']
    assert '맞춤법' not in FEATURES['manuscript_review'] and '맞춤법' not in ask_manuscript_review.description


def test_saved_spelling_findings_from_before_1020_still_load():
    # 저장된 대화의 검수 단계는 응답 모델로 다시 읽는다. 모델 출력(DraftFinding)만 spelling을 거절한다.
    from app.manuscript_review.models import Finding

    old = Finding(category='spelling', quote='웃엇다', reason='맞춤법', status='confirmed', evidenceRefs=[], suggestion='웃었다', start=0, end=3)
    assert old.category == 'spelling'
