"""Research platform의 모델 호출 두 번(검색어·참고안). ChatOpenAI는 대역이다."""

import json

import pytest
from fake_chat import fake_chat

from app.research import agent
from app.research.errors import ResearchFailure
from app.research.models import PlatformDraft, Reference


def test_keywords_asks_for_short_card_search_terms_as_structured_output(monkeypatch):
    seen = fake_chat(monkeypatch, text='{"keywords":["마법", "학원"]}')

    result = agent.keywords('마법 학원 참고')

    assert result.keywords == ['마법', '학원']
    assert seen['init']['store'] is False and seen['init']['include'] is None and seen['tools'] == []
    assert json.loads(seen['messages'][-1].content) == {'request': '마법 학원 참고'}
    assert all(word in seen['messages'][0].content for word in ('제목', '별칭', '태그'))


def test_keywords_leaves_room_for_reasoning_tokens(monkeypatch):
    seen = fake_chat(monkeypatch, text='{"keywords":["학원"]}')
    agent.keywords('마법 학원 참고')
    assert seen['init']['max_tokens'] == 2000  # 추론 토큰도 한도에 포함돼 500에서는 간헐적으로 잘렸다(#867)


def test_new_keyword_prompt_is_registered_without_the_old_pick_prompt():
    from app.prompts import SEEDS
    assert 'research.platform_keywords' in SEEDS and 'research.pick' not in SEEDS


def test_refer_returns_the_draft_from_the_read_cards(monkeypatch):
    draft = PlatformDraft(references=[Reference(worldId='w1', cardId='c1', note='참고')], gaps=['빠진 것'])
    seen = fake_chat(monkeypatch, text=draft.model_dump_json())
    read = [{'worldId': 'w1', 'name': '달빛 세계', 'cards': [{'cardId': 'c1', 'title': '교칙', 'text': '본문'}]}]

    assert agent.refer('마법 학원 참고', read) == draft
    assert json.loads(seen['messages'][-1].content)['worlds'] == read
    assert '수정안은 쓰지 않는다' in seen['messages'][0].content


def test_traces_keep_only_the_request_and_ids_not_descriptions_or_card_text(monkeypatch):
    traced = []
    monkeypatch.setattr(agent.agent_runtime, 'run', lambda *args, trace, schema, **kw: traced.append(trace) or (None, schema.model_construct()))
    read = [{'worldId': 'w1', 'name': '달빛 세계', 'description': '설명', 'cards': [{'cardId': 'c1', 'title': '교칙', 'text': '본문'}]}]

    agent.keywords('요청')
    agent.refer('요청', read)

    assert traced == [{'request': '요청'}, {'request': '요청', 'worldIds': ['w1'], 'cardIds': ['c1']}]


@pytest.mark.parametrize('call', [lambda: agent.keywords('요청'), lambda: agent.refer('요청', [])])
def test_model_calls_fail_closed_on_an_incomplete_response(monkeypatch, call):
    fake_chat(monkeypatch, text='', status='incomplete')
    with pytest.raises(ResearchFailure) as error:
        call()
    assert error.value.status == 502
