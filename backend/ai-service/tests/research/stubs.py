from types import SimpleNamespace

from fake_chat import fake_chat

from app.research.models import PlatformDraft, Reference

REAL = 'https://example.org/joseon-travel'


def search_call(status='completed', urls=(REAL,)):
    """ChatOpenAI가 AIMessage content에 담는 web_search_call 블록."""
    return {'type': 'web_search_call', 'id': 'ws-1', 'status': status,
            'action': {'type': 'search', 'query': 'q', 'sources': [{'type': 'url', 'url': u} for u in urls]}}


def fake_openai(monkeypatch, output, parsed, status='completed'):
    """ChatOpenAI 대역(create_agent 실행). output은 web_search_call 블록, parsed는 구조화 결과다."""
    return fake_chat(monkeypatch, text=parsed.model_dump_json() if parsed else '', status=status, blocks=output)


# --- platform(#547) ---

def card(card_id, title=None, text='본문'):
    return {'id': card_id, 'title': title or f'카드 {card_id}', 'text': text, 'cardType': 'location', 'aliases': [], 'tags': []}


def public_world(world_id, cards=()):
    """`world_studio_public_read` 응답 모양."""
    return {'id': world_id, 'name': f'세계 {world_id}', 'description': f'{world_id} 설명', 'genre': 'fantasy', 'authorNickname': f'작가 {world_id}',
            'cards': list(cards)}


class FakeMcp:
    """Content MCP 대역: 작가 본인 세계관(own)과 공개 세계관(public, id → 상세)을 돌려준다. 호출 기록은 calls다."""

    def __init__(self, public, own=(), hits=None):
        self.public, self.own, self.hits, self.calls = public, list(own), hits, []

    def __call__(self, tool, arguments):
        self.calls.append((tool, arguments))
        if tool == 'world_studio_list':
            return [{'worldId': w, 'name': f'내 {w}'} for w in self.own]
        if tool == 'world_studio_public_card_search':
            items = self.hits[arguments['q']] if self.hits is not None else [
                {'worldId': w, 'worldName': world['name'], 'cardId': c['id'], 'title': c['title'],
                 'cardType': c['cardType'], 'aliases': c['aliases'], 'tags': c['tags']}
                for w, world in self.public.items() for c in world['cards']]
            return {'items': items[:50], 'page': 0, 'size': 50, 'total': len(items)}
        if tool == 'world_studio_public_read':
            world = self.public[arguments['id']]
            ids = set(arguments['cardIds'].split(','))
            return {**world, 'cards': [c for c in world['cards'] if c['id'] in ids]}
        raise AssertionError(f'platform이 부르면 안 되는 MCP 도구: {tool}')

    def reads(self):
        return [a['id'] for t, a in self.calls if t == 'world_studio_public_read']


def platform_models(monkeypatch, service, keywords=('학원',), refs=(), gaps=()):
    """platform의 검색어·참고안 모델 호출 대역."""
    seen = SimpleNamespace(keywords=[], refer=[])
    monkeypatch.setattr(service.agent, 'keywords', lambda request: seen.keywords.append(request) or SimpleNamespace(keywords=list(keywords)))
    monkeypatch.setattr(service.agent, 'refer', lambda request, worlds: seen.refer.append((request, worlds)) or PlatformDraft(
        references=[Reference(worldId=w, cardId=c, note=n) for w, c, n in refs], gaps=list(gaps)))
    return seen
