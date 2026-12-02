"""샘플 작품의 WorldStudio 세계관 입력(sample-worlds.json)을 렌더한다(표준 라이브러리만, DB·네트워크 없음).

Fork는 세계관이 연결된 원작에서만 만든다(2026-11-27). 샘플 원작 가운데 분기를 허용하는 것(content/fork_policy_history.csv의 마지막 이력이 allow_creation)은
세계관이 없어 새 Fork를 만들 수 없었다. 관계 정본이 Neo4j라 SQL 마이그레이션으로는 세계관을 만들 수 없고, 구운몽·회색 도시의 소유자는 로그인이 꺼져 있어
seed.py(HTTP)로도 이을 수 없다. 기본 활성 SampleWorldSeeder가 새 샘플 예약에 한해 이 렌더 결과로 세계관을 만들고 아직 연결되지 않은 작품에 연결한다.

- 별빛 서약의 탑: simulation-demo/world.json의 세계관을 그대로 쓰고 옛 설정집도 별도 카드로 보존한다.
- 11작품 모두 옛 문서의 공개 회차에 보이는 속성을 본문에 넣고, 뒤에 공개되는 속성은 그 회차의 카드로, 비공개 속성과 근거는 작가 전용 카드로 분리한다.
  Fork의 원본 기준 회차를 넘어가 영원히 보이지 않았던 속성과 공개 구간이 없는 문서도 작가 전용으로 보존한다.
  같은 이름의 시점별 값은 기준 회차를 표시한다. 옛 연결은 양쪽 카드가 모두 보이는 회차의 관계로 옮긴다. 새로 지어내는 내용은 없다.

실행: python3 -I infrastructure/sample-data/sample_worlds.py  (CSV·시연 세계관을 바꾼 뒤 다시 렌더해 커밋. test_sample_worlds.py가 일치를 확인한다)
"""
import importlib.util
import json
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUTPUT = ROOT / 'backend/content-service/src/main/resources/sample-worlds.json'
NAMESPACE = uuid.UUID('3b4b1bc9-0005-43d3-8318-d3fd53080760')  # 옛 설정집에서 만드는 세계관·카드·관계 id의 결정적 시드(세계관 id는 옛 world·작품 id와 섞이지 않는다)
# 독자 위키 유형을 그대로 유지한다. 원래 설정 분류는 classification에 별도로 보존한다.
CARD_TYPES = {'char': 'character', 'place': 'location', 'event': 'event', 'org': 'organization', 'item': 'object', 'world': 'rule'}
BODY_MAX = 3000  # 카드 본문 한도. 샘플은 한참 아래라 넘으면 자르지 않고 멈춘다.


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


loader = _load('sample_loader', HERE / 'load.py')
demo = _load('simulation_demo_seed', HERE / 'simulation-demo' / 'seed.py')


def tables():
    return {name: loader.read_table(HERE / 'content' / (name + '.csv'), columns) for name, columns in loader.TABLES['content'].items()}


def designed_world(work_id):
    """simulation-demo가 이 작품(work.id)에 연결하려고 만든 세계관. 없으면 None."""
    data = json.loads((HERE / 'simulation-demo' / 'world.json').read_text(encoding='utf-8'))
    return data if data['work'].get('id') == work_id else None


def designed_steps(data):
    """seed.py가 빈 서버에 하는 순서 그대로: 첫 저장에 카드 전부, 회차마다 새로 생기거나 값이 바뀐 관계만(DEC-51)."""
    scope, keys = demo.scope_of(data), {card['key'] for card in data['cards']}
    cards = [demo.card_payload(card, scope, keys) for card in data['cards']]
    state, steps = {}, []
    for episode in demo.episodes(data):
        changed = [r for r in demo.relations_at(data, episode) if r['id'] not in state or any(r[f] != state[r['id']][f] for f in demo.RELATION_FIELDS)]
        sent = cards if not steps else []
        if sent or changed:
            steps.append({'episode': episode, 'cards': sent, 'relationships': changed, 'relationshipEpisodes': {}})
            state.update({r['id']: r for r in changed})
    return steps


def legacy_docs(t, work_id):
    """작품의 옛 설정집 문서와 독자 wiki 상세. 버전 하나와 공개 구간 0~1개인 샘플의 형태가 아니면 멈춘다."""
    world = max((row for row in t['work_world_history'] if row['work_id'] == work_id), key=lambda row: row['revision_no'])['world_id']
    sequence = {row['id']: row['sequence'] for row in t['episode']}
    ranges, detail, tags = {}, {row['setting_version_id']: row for row in t['setting_reading_detail']}, {row['id']: row['name'] for row in t['setting_tag']}
    for row in t['setting_visibility_range']:
        ranges.setdefault(row['visibility_history_id'], []).append(row)
    by_version = {name: {} for name in ('setting_reading_property', 'setting_reading_participant', 'setting_reading_link', 'setting_version_tag')}
    for name, grouped in by_version.items():
        for row in sorted(t[name], key=lambda row: row['position']):
            grouped.setdefault(row['setting_version_id'], []).append(row)
    docs = []
    for document in (d for d in t['setting_document'] if d['world_id'] == world):
        (version,) = [v for v in t['setting_version'] if v['setting_document_id'] == document['id']]
        spans = ranges.get(version['visibility_history_id'], [])
        if len(spans) > 1 or version['lifecycle'] != 'active':
            raise ValueError('지원하지 않는 설정 이력: ' + version['name'])
        span = spans[0] if spans else None
        if span and (span['visibility'] != 'public' or span['end_episode_id'] is not None or span['start_episode_id'] is None):
            raise ValueError('지원하지 않는 설정 이력: ' + version['name'])
        key = version['id']
        if any(row['setting_version_id'] == key for row in t['setting_reading_knowledge'] + t['setting_reading_alias']):
            raise ValueError('지식·별칭은 옮기지 않는다: ' + version['name'])
        docs.append(dict(
            id=document['id'], logical=document['logical_id'], name=version['name'], content=version['content'], evidence=version['evidence'],
            category=version['category_id'], start=sequence[span['start_episode_id']] if span else None, event=detail[key]['event_episode'],
            wiki_category=detail[key]['wiki_category'], event_line=detail[key]['event_line'], color=detail[key]['color'], source_key=detail[key]['source_key'], basis=detail[key]['source_basis_episode'],
            props=[dict(name=p['name'], value=p['value'], epoch=p['episode'], public=p['public_from_episode']) for p in by_version['setting_reading_property'].get(key, [])],
            participants=[p['name'] for p in by_version['setting_reading_participant'].get(key, [])],
            links=[(link['target_logical_id'], link['kind']) for link in by_version['setting_reading_link'].get(key, [])],
            tags=[tags[row['setting_tag_id']] for row in by_version['setting_version_tag'].get(key, [])]))
    return docs


def kept_properties(doc):
    """문서가 공개되는 시점에 이미 공개된 속성이다. 나머지는 별도 카드로 보존한다."""
    return [p for p in doc['props'] if property_reveal(doc, p) == doc['start'] and doc['start'] is not None]


def property_reveal(doc, prop):
    if doc['start'] is None or prop['public'] is None or (doc['basis'] is not None and max(prop['epoch'], prop['public']) > doc['basis']):
        return None
    return max(doc['start'], prop['epoch'], prop['public'])


def property_line(doc, prop):
    line = f"{prop['name']}: {prop['value']}"
    if sum(p['name'] == prop['name'] and p['public'] is not None for p in doc['props']) > 1:
        line += f" ({prop['epoch'] or doc['start']}화 기준)"
    return line


def legacy_card(doc, prefix=''):
    notes = [property_line(doc, p) for p in kept_properties(doc)]
    if doc['participants']:
        notes.append('참여: ' + ', '.join(doc['participants']))
    if doc['event'] is not None:
        notes.append(f"사건: {doc['event']}화")
    if doc['event_line'] is not None:
        notes.append('사건 구분: ' + doc['event_line'])
    body = '\n\n'.join(part for part in (doc['content'], '\n'.join(notes)) if part.strip())
    if len(body) > BODY_MAX:
        raise ValueError('카드 본문이 한도를 넘는다: ' + doc['name'])
    return {'id': card_id(doc), 'title': prefix + doc['name'], 'body': body, 'cardType': CARD_TYPES[doc['wiki_category']], 'areaCode': 'basic',
            'classification': doc['category'], 'aliases': [], 'tags': doc['tags'], 'semanticMetadata': {'revealFromEpisode': doc['start']} if doc['start'] is not None else {},
            'visibility': 'public' if doc['start'] is not None else 'private', 'lifecycle': 'active'}


def property_cards(doc):
    """뒤 회차에 공개되는 값과 작가 전용 값을 공개 시점마다 묶는다."""
    groups = {None: []}  # 독자 API에 없던 근거·원본 표시는 반드시 작가 전용으로 보존한다.
    for prop in doc['props']:
        reveal = property_reveal(doc, prop)
        if reveal is None or reveal != doc['start']:
            groups.setdefault(reveal, []).append(prop)
    cards = []
    for reveal, props in groups.items():
        key = f"public:{doc['id']}:{reveal}" if reveal is not None else f"private:{doc['id']}"
        title = f"{doc['name']} · {reveal}화 설정" if reveal is not None else f"{doc['name']} · 작가 전용"
        notes = ['근거: ' + doc['evidence'], '표시 색상: ' + doc['color'], '원본 키: ' + doc['source_key']] if reveal is None else []
        if reveal is None and doc['basis'] is not None:
            notes.append(f"원본 기준 회차: {doc['basis']}화")
        body = '\n'.join(notes + [property_line(doc, prop) for prop in props])
        if len(body) > BODY_MAX:
            raise ValueError('카드 본문이 한도를 넘는다: ' + title)
        cards.append({'id': str(uuid.uuid5(NAMESPACE, key)), 'title': title, 'body': body, 'cardType': 'other', 'areaCode': 'basic',
                      'classification': doc['category'], 'aliases': [], 'tags': [],
                      'semanticMetadata': {'revealFromEpisode': reveal} if reveal is not None else {},
                      'visibility': 'public' if reveal is not None else 'private', 'lifecycle': 'active'})
    return cards


def card_id(doc):
    return str(uuid.uuid5(NAMESPACE, 'card:' + doc['id']))


def legacy_relationships(docs):
    """옛 연결은 두 문서가 모두 보이는 회차부터 보이는 관계다(끝점 중 늦게 열리는 쪽의 공개 회차)."""
    by_logical = {doc['logical']: doc for doc in docs}
    relations, episodes = [], {}
    for doc in docs:
        for position, (target, kind) in enumerate(doc['links']):
            relation = str(uuid.uuid5(NAMESPACE, f"relation:{doc['id']}:{position}"))
            relations.append({'id': relation, 'sourceCardId': card_id(doc), 'targetCardId': card_id(by_logical[target]), 'category': 'structural', 'body': '',
                              'label': kind, 'direction': 'directed', 'polarity': 'asserted', 'semanticMetadata': {}, 'lifecycle': 'active'})
            episodes[relation] = max(doc['start'] or 1, by_logical[target]['start'] or 1)
    return relations, episodes


def worlds():
    t = tables()
    legacy_worlds = {row['id']: row for row in t['world']}
    result = []
    for work in t['work']:
        head = {'slug': work['slug'], 'workId': work['id'], 'ownerId': work['owner_id']}
        data = designed_world(work['id'])
        legacy = legacy_worlds[max((row for row in t['work_world_history'] if row['work_id'] == work['id']), key=lambda row: row['revision_no'])['world_id']]
        docs = legacy_docs(t, work['id'])
        relations, episodes = legacy_relationships(docs)
        cards = [legacy_card(doc, '옛 설정 · ' if data else '') for doc in docs]
        cards += [card for doc in docs for card in property_cards(doc)]
        if data:
            cards.append({'id': str(uuid.uuid5(NAMESPACE, 'legacy-world:' + work['id'])), 'title': '옛 세계관 정보',
                          'body': f"이름: {legacy['name']}\n설명: {legacy['description']}", 'cardType': 'other', 'areaCode': 'basic',
                          'classification': '', 'aliases': [], 'tags': [], 'semanticMetadata': {}, 'visibility': 'private', 'lifecycle': 'active'})
        legacy_step = {'episode': None, 'cards': cards, 'relationships': relations, 'relationshipEpisodes': episodes}
        if data:
            result.append({**head, 'worldId': data['world']['id'], 'name': data['world']['name'], 'description': data['world']['description'],
                           'steps': designed_steps(data) + [legacy_step]})
            continue
        result.append({**head, 'worldId': str(uuid.uuid5(NAMESPACE, 'world:' + work['id'])), 'name': legacy['name'], 'description': legacy['description'],
                       'steps': [legacy_step]})
    return result


def render():
    return json.dumps(worlds(), ensure_ascii=False, indent=1) + '\n'


if __name__ == '__main__':
    OUTPUT.write_text(render(), encoding='utf-8')
    print(f'wrote {OUTPUT.relative_to(ROOT)}')
