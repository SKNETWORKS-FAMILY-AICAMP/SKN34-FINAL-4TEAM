"""집필 v3 평가의 격리 작품(app/evaluation/writing/content.py, #1029): 작가 로그인·CSRF·Bearer와 회차 저장·발행을 가짜 HTTP로 확인한다."""
import json

import httpx
import pytest

from app.evaluation.writing import content


def fake(routes, seen):
    def handle(request: httpx.Request):
        seen.append((request.method, request.url.path, request.headers.get('authorization'), request.headers.get('x-csrf-token'),
                     json.loads(request.content) if request.content else None))
        if request.url.path == '/api/v1/auth/csrf':
            return httpx.Response(200, json={'csrfToken': 'csrf-1'})
        if request.url.path == '/api/v1/auth/login':
            return httpx.Response(200, json={'accessToken': 'token-1'})
        status, body = routes(request)
        return httpx.Response(status, json=body)
    return httpx.Client(base_url='http://web', transport=httpx.MockTransport(handle))


def test_login_needs_a_password_and_changes_carry_csrf_and_bearer(monkeypatch):
    monkeypatch.delenv('WRITING_EVAL_PASSWORD', raising=False)
    with pytest.raises(content.ContentCallFailed):
        content.Session(fake(lambda r: (200, {}), []))

    monkeypatch.setenv('WRITING_EVAL_PASSWORD', 'pw')
    seen = []
    session = content.Session(fake(lambda r: (404, {'detail': '원고 본문'}), seen))
    with pytest.raises(content.ContentCallFailed) as error:
        session.call('POST', '/api/v1/works', {'title': 't'})

    login = next(s for s in seen if s[1] == '/api/v1/auth/login')
    assert login[3] == 'csrf-1' and login[4]['email'] == 'writer@example.test'
    assert seen[-1][:4] == ('POST', '/api/v1/works', 'Bearer token-1', 'csrf-1')
    assert str(error.value) == 'POST works HTTP 404' and '원고' not in str(error.value)


def test_store_creates_missing_episodes_saves_text_and_publishes_once(monkeypatch):
    monkeypatch.setenv('WRITING_EVAL_PASSWORD', 'pw')
    episodes = {1: {'number': 1, 'versions': [{'id': 'v1', 'title': '1화', 'body': '본문'}], 'publishedVersionId': 'v1', 'draft': {'revision': 3}}}

    def routes(request):
        path = request.url.path
        if request.method == 'GET':
            return 200, list(episodes.values())
        if path.endswith('/episodes'):
            episodes[2] = {'number': 2, 'versions': [], 'publishedVersionId': None, 'draft': {'revision': 0}}
            return 200, episodes[2]
        if path.endswith('/versions'):
            episodes[2] |= {'versions': [{'id': 'v2', 'title': '2화', 'body': '새 글'}], 'draft': {'revision': 1}}
            return 200, episodes[2]
        if path.endswith('/publish'):
            episodes[2] |= {'publishedVersionId': 'v2'}
            return 200, episodes[2]
        return 500, None
    seen = []
    session = content.Session(fake(routes, seen))

    stored = content.store(session, 'w1', {1: ('1화', '본문', True), 2: ('2화', '새 글', True)})

    changes = [(m, p) for m, p, *_ in seen if m != 'GET' and 'auth' not in p]
    assert changes == [('POST', '/api/v1/works/w1/episodes'), ('POST', '/api/v1/works/w1/episodes/2/versions'), ('POST', '/api/v1/works/w1/episodes/2/publish')]
    assert stored[2]['publishedVersionId'] == 'v2'


def test_world_cards_and_relations_follow_the_demo_seed_ids():
    world = {'relationships': [{'key': 'r1', 'from': 1, 'predicate': 'trusts', 'source': 'harry', 'target': 'ron', 'label': '신뢰', 'body': ''},
                               {'key': 'r1', 'from': 3, 'predicate': 'wary_of', 'source': 'harry', 'target': 'ron', 'label': '경계', 'body': ''}]}
    assert [r['label'] for r in content.relations_at(world, 2, 'w:')] == ['신뢰']
    assert [r['label'] for r in content.relations_at(world, 3, 'w:')] == ['경계']
    assert content.relations_at(world, 3, 'w:')[0]['sourceCardId'] == content.card_id('harry', 'w:')


def test_a_token_near_its_expiry_is_renewed_before_the_next_request_and_a_401_is_not_retried(monkeypatch):
    monkeypatch.setenv('WRITING_EVAL_PASSWORD', 'pw')
    logins, works = [], []

    def handle(request: httpx.Request):
        if request.url.path == '/api/v1/auth/csrf':
            return httpx.Response(200, json={'csrfToken': 'c'})
        if request.url.path == '/api/v1/auth/login':
            logins.append(1)
            return httpx.Response(200, json={'accessToken': f'token-{len(logins)}'})
        works.append(request.headers['authorization'])
        return httpx.Response(401 if len(works) == 1 else 200, json=[])
    session = content.Session(httpx.Client(base_url='http://web', transport=httpx.MockTransport(handle)))

    with pytest.raises(content.ContentCallFailed):   # 401은 다시 보내지 않고 실패로 올린다
        session.call('GET', '/api/v1/works')
    session.logged_in -= content.TOKEN_TTL + 1   # 토큰을 받은 지 오래됐다(Windows 시계 해상도로 같은 값이 나오지 않게 1초 더)
    assert session.call('GET', '/api/v1/works') == []
    assert works == ['Bearer token-1', 'Bearer token-2'] and len(logins) == 2
