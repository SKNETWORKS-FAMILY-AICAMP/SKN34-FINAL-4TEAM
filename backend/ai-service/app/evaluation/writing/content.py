"""집필 v3 평가의 격리 작품(#1029): 작가 계정으로 공개 진입점(nginx)에 로그인해 Content 공개 API로 작품·회차·세계관을 만든다.

사용자 결정(2026-11-30): 기존 시드 작가 계정(WRITING_EVAL_EMAIL, 기본 writer@example.test)으로 비공개·Fork 불허 작품을 만들고 지우지 않는다.
CSRF 쿠키 때문에 로그인·변경 요청은 한 출처(WRITING_EVAL_BASE_URL, Compose 기본 http://web)로만 보낸다. 실패는 고정 문구 예외로 올린다(본문·토큰을 남기지 않는다).
세계관 적재 규칙은 시연 데이터 적재기(infrastructure/sample-data/simulation-demo/seed.py)와 같은 id·모양이다(이미지에 그 파일이 없어 필요한 부분만 옮겼다).
"""
import hashlib
import json
import os
import time
import uuid
from urllib.parse import urlparse

import httpx

NAMESPACE = uuid.UUID('03fd5631-9e70-4ff6-ab51-4f4e34c36413')  # seed.py와 같은 카드·관계 id 이름공간
TOKEN_TTL = 20 * 60  # 작가 토큰은 30분 뒤 끝난다: 그 전에 다음 요청에서 미리 다시 받는다(실패한 요청을 다시 보내지 않는다)
EVAL_NAMESPACE = uuid.UUID('3063a399-b65f-4a10-820b-39e1772052a9')  # v3 fixtures_v3.uid와 같다(관계 고정 자료 id)
PREDICATES = {'custom_relation_directed': ('structural', 'directed'), 'custom_emotion': ('emotional', 'directed'), 'wary_of': ('emotional', 'directed'),
              'trusts': ('emotional', 'directed'), 'likes': ('emotional', 'directed'), 'hostile_to': ('emotional', 'directed')}
KINDS = {'character': ('entity', 'character'), 'location': ('entity', 'location'), 'object': ('entity', 'object'), 'rule': ('rule', None),
         'event': ('event', None), 'organization': ('entity', 'organization'), 'ability': ('entity', 'ability')}


class ContentCallFailed(RuntimeError):
    """Content·Core 호출 실패. 메시지는 메서드·경로 끝 마디·상태만이다."""
    def __init__(self, method: str, path: str, status: int | None):
        super().__init__(f'{method} {urlparse(path).path.rsplit("/", 1)[-1]} HTTP {status}')
        self.status = status


def uid(name: str) -> str:
    return str(uuid.uuid5(EVAL_NAMESPACE, name))


class Session:
    """작가 세션. call은 4xx·5xx를 ContentCallFailed로 올리고, request는 (상태, JSON)을 돌려준다."""

    def __init__(self, http: httpx.Client | None = None):
        base = os.environ.get('WRITING_EVAL_BASE_URL', 'http://web').rstrip('/')
        self.http = http or httpx.Client(base_url=base, timeout=300, trust_env=False)
        self.login()

    def login(self) -> None:
        """작가로 로그인한다. 토큰은 30분 뒤 끝나므로 request가 TOKEN_TTL이 지난 토큰을 보내기 전에 다시 부른다."""
        email, password = os.environ.get('WRITING_EVAL_EMAIL', 'writer@example.test'), os.environ.get('WRITING_EVAL_PASSWORD', '')
        if not password:
            raise ContentCallFailed('POST', '/api/v1/auth/login', None)   # 비밀번호가 없으면 로그인하지 않고 실행을 실패로 끝낸다
        self.token = None
        self.token = self.call('POST', '/api/v1/auth/login', {'email': email, 'password': password})['accessToken']
        self.logged_in = time.monotonic()

    def request(self, method: str, path: str, body=None):
        if self.token and time.monotonic() - self.logged_in > TOKEN_TTL:
            self.login()
        headers = {'Accept': 'application/json'}
        if self.token:
            headers['Authorization'] = 'Bearer ' + self.token
        if method != 'GET':
            headers['X-CSRF-TOKEN'] = self.http.get('/api/v1/auth/csrf').raise_for_status().json()['csrfToken']
        try:
            response = self.http.request(method, path, json=body, headers=headers)
        except httpx.HTTPError:
            raise ContentCallFailed(method, path, None) from None
        try:
            return response.status_code, response.json() if response.content else None
        except ValueError:
            return response.status_code, None

    def call(self, method: str, path: str, body=None):
        status, data = self.request(method, path, body)
        if status >= 400:
            raise ContentCallFailed(method, path, status)
        return data


def make_work(session: Session, title: str, spec: dict) -> str:
    """제목이 같은 내 작품을 쓰고 없으면 비공개로 만든다(평가 작품은 지우지 않으므로 다시 돌릴 때 이어 쓴다)."""
    found = next((w for w in session.call('GET', '/api/v1/works') if w['title'] == title), None)
    if found is None:
        found = session.call('POST', '/api/v1/works', {'title': title, 'summary': '집필 AI 평가용 격리 작품', 'creationType': spec['creationType'],
                                                       'genres': spec['genres'], 'hashtags': [], 'rightsConfirmed': True})
    return found['id']


def store(session: Session, work: str, episodes: dict[int, tuple[str, str, bool]]) -> dict[int, dict]:
    """1화부터 가장 큰 번호까지 회차를 두고, 글이 있는 회차는 저장 버전으로 남기고 publish면 발행한다. 이미 같은 버전이 있으면 그대로 쓴다."""
    have = {e['number']: e for e in session.call('GET', f'/api/v1/works/{work}/episodes')}
    root = f'/api/v1/works/{work}/episodes'
    for number in range(1, max(episodes) + 1):
        title, text, publish = episodes.get(number, (f'평가용 제{number}화', '', False))
        if number not in have:
            have[number] = session.call('POST', root, {'title': title})
        if not text:
            continue
        episode = have[number]
        chosen = next((v for v in episode['versions'] if v['body'] == text and v['title'] == title), None)
        if chosen is None:
            episode = session.call('POST', f'{root}/{number}/versions', {'title': title, 'body': text, 'revision': episode['draft']['revision']})
            chosen = episode['versions'][-1]
        if publish and episode['publishedVersionId'] != chosen['id']:
            episode = session.call('POST', f'{root}/{number}/publish', {'revision': episode['draft']['revision'], 'versionId': chosen['id'], 'rightsConfirmed': True})
        have[number] = episode
    return have


def card_id(key: str, scope: str) -> str:
    return str(uuid.uuid5(NAMESPACE, 'card:' + scope + key))


def card_payload(card: dict, scope: str) -> dict:
    """world.json 카드 → 초안 저장 카드(seed.card_payload와 같다. 카드 링크 치환은 평가에 쓰지 않아 뺐다)."""
    kind, entity_type = KINDS[card['cardType']]
    cid = card_id(card['key'], scope)
    item = {'topics': [], 'entityType': entity_type, 'subjectId': None, 'targetId': None, 'predicate': None, 'polarity': 'asserted', 'relatedIds': [],
            'condition': '', 'timeText': card.get('timeText', ''), 'afterId': None, 'orderEvidence': [], 'evidence': [], 'origin': 'author_addition',
            'decision': 'approved', 'id': cid, 'kind': kind, 'title': card['title'], 'text': card['body'], 'category': card['areaCode'], 'authorText': card['body']}
    meta = {'studio': {'userCategory': card['classification'], 'tags': card['tags'], 'aliases': card['aliases'], 'item': item}}
    meta |= {key: card[key] for key in ('revealFromEpisode', 'characterDocs') if key in card}
    return {'id': cid, 'title': card['title'], 'body': card['body'], 'cardType': card['cardType'], 'areaCode': card['areaCode'],
            'classification': card['classification'], 'aliases': card['aliases'], 'tags': card['tags'], 'semanticMetadata': meta,
            'visibility': card['visibility'], 'lifecycle': 'active'}


def relations_at(world: dict, episode: int, scope: str) -> list[dict]:
    """episode 시점의 관계(관계 key마다 episode 이하의 가장 최근 값, DEC-51)."""
    latest = {}
    for rel in world['relationships']:
        if rel['from'] <= episode and rel['from'] >= latest.get(rel['key'], rel)['from']:
            latest[rel['key']] = rel
    out = []
    for rel in latest.values():
        category, direction = PREDICATES[rel['predicate']]
        rid = str(uuid.uuid5(NAMESPACE, 'relation:' + scope + rel['key']))
        source, target = card_id(rel['source'], scope), card_id(rel['target'], scope)
        out.append({'id': rid, 'sourceCardId': source, 'targetCardId': target, 'category': category, 'body': rel['body'], 'label': rel['label'],
                    'direction': direction, 'polarity': rel.get('polarity', 'asserted'), 'lifecycle': 'active', 'semanticMetadata': {}})
    return out


def seed_world(session: Session, world: dict, world_id: str, name: str, work: str) -> None:
    """해리 포터 세계관을 world_id로 적재하고(관계가 바뀌는 회차마다 초안 저장) 확정한 뒤 작품에 잇는다. 이미 같은 초안이면 저장을 건너뛴다."""
    scope = world_id + ':'
    cards = [card_payload(card, scope) for card in world['cards']]
    if session.request('GET', f'/api/v1/world-studios/{world_id}')[0] == 404:
        session.call('POST', '/api/v1/world-studios', {'id': world_id, 'name': name, 'description': world['world']['description']})
    for episode in sorted({1, *(rel['from'] for rel in world['relationships'])}):
        draft = session.call('GET', f'/api/v1/world-studios/{world_id}?episode={episode}')
        have = {c['id'] for c in draft['cards']}
        body = {'expectedDraftRevision': draft['draftRevision'], 'name': name, 'description': world['world']['description'],
                'cards': [c for c in cards if c['id'] not in have], 'relationships': relations_at(world, episode, scope), 'replace': False, 'episode': episode}
        digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
        session.call('PUT', f'/api/v1/world-studios/{world_id}/draft', {**body, 'key': f'writing-eval-{episode}-{digest}'})
    confirm(session, world_id)
    session.call('PUT', f'/api/v1/works/{work}/world-studio', {'worldId': world_id})


def confirm(session: Session, world_id: str) -> None:
    draft = session.call('GET', f'/api/v1/world-studios/{world_id}')
    session.call('POST', f'/api/v1/world-studios/{world_id}/revisions', {'expectedDraftRevision': draft['draftRevision'], 'key': f'writing-eval-confirm-{draft["draftRevision"]}'})


def prepare_world(session: Session, world: dict, namespace: str = '') -> str:
    """관계 고정 자료 세계관(fixtures_v3.prepare_world 그대로): 회차마다 관계 기록을 저장한다. namespace가 있으면 모든 id를 그 이름공간으로 바꾼다."""
    world = json.loads(json.dumps(world))
    parent = uid(f"{world['worldId']}:{namespace}") if namespace else world['worldId']
    path = f'/api/v1/world-studios/{parent}'
    if session.request('GET', path)[0] == 404:
        session.call('POST', '/api/v1/world-studios', {'id': parent, 'name': world['name'], 'description': world['description']})
    for episode, relations in sorted(world['history'].items(), key=lambda kv: int(kv[0])):
        draft = session.call('GET', f'{path}?episode={episode}')
        cards = world['cards'] if int(episode) == 1 else []
        if namespace:
            for card in cards:
                card['id'] = uid(f"{card['id']}:{namespace}")
            for rel in relations:
                for key in ('id', 'sourceCardId', 'targetCardId'):
                    rel[key] = uid(f'{rel[key]}:{namespace}')
        session.call('PUT', path + '/draft', {'expectedDraftRevision': draft['draftRevision'], 'name': world['name'], 'description': world['description'],
                                              'cards': cards, 'relationships': relations, 'replace': False, 'episode': int(episode), 'key': f'v3-{parent}-{episode}'})
    return parent


def prepare_public(session: Session, public: list[dict], details: dict) -> None:
    """고증 조사 S·G의 공개 세계관(seed_public_v3 그대로, 계정만 작가): 카드를 250개씩 넣고 확정해 공개한다. 이미 있는 카드는 건너뛴다."""
    types = ('character', 'location', 'event', 'object', 'other', 'rule', 'organization', 'ability')
    for world in public:
        wid, root = world['id'], f"/api/v1/world-studios/{world['id']}"
        cards = [{'id': c['id'], 'title': c['title'], 'body': (c['text'].strip() or c['title']).encode('utf-16-le')[:6000].decode('utf-16-le', errors='ignore'),
                  'cardType': c['cardType'] if c['cardType'] in types else 'other', 'areaCode': 'basic', 'classification': '', 'aliases': c['aliases'],
                  'tags': c['tags'], 'semanticMetadata': {}, 'visibility': 'public', 'lifecycle': 'active'} for c in details[wid]['cards'] if c['title']]
        if session.request('GET', root)[0] == 404:
            session.call('POST', '/api/v1/world-studios', {'id': wid, 'name': world['name'], 'description': world['description'] or ''})
        for start in range(0, len(cards), 250):
            draft = session.call('GET', root)
            loaded = {c['id'] for c in draft['cards']}
            pending = [c for c in cards[start:start + 250] if c['id'] not in loaded]
            if pending:
                session.call('PUT', root + '/draft', {'expectedDraftRevision': draft['draftRevision'], 'name': world['name'], 'description': world['description'] or '',
                                                      'cards': pending, 'relationships': [], 'replace': False, 'episode': 1, 'key': f'v3-public-{wid}-{start}'})
        current = session.call('GET', root)
        if current.get('visibility') != 'public':
            confirm(session, wid)
            genre = world.get('genre') if isinstance(world.get('genre'), str) and world['genre'].startswith('genre-') else None
            session.call('PUT', root + '/publication', {'visibility': 'public', 'genre': genre})
