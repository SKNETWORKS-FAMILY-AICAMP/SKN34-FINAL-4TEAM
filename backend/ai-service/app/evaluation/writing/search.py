"""집필 v3 S(검색) 실행(#1029): 동결 문항 193개(Q&A 130·검수 30·세계관 20·고증 13)를 모델 답 없이 검색·관계 결과로 채점한다.

v3 search_v3·seed_v3의 규칙을 옮겼다. 질문은 v3가 동결한 재표현 질문(questions-frozen.json)을 그대로 쓴다(재표현 호출 없음).
- Q&A 원고: 실제 집필 채팅 한 턴의 Content 검색 결과(그 대화의 Langfuse `retrieval` 관측 인용을 고정 회차 본문에서 찾아 UTF-16 구간으로)로 Recall@8.
  v3는 AI 컨테이너 안에서 Content 응답의 구간을 그대로 받았다. 인용이 회차 본문에 두 번 이상 있으면 첫 위치로 본다(한계).
- Q&A 설정 카드: `story_qa.world_excerpts`의 앞 8개 카드로 Recall@8.
- 검수·세계관 관계: 제품이 Content MCP로 읽은 세계관의 관계를 기대 관계와 대조(relation_accuracy).
- 고증 공개 세계관: 공개 세계관 목록에서 고른 세계관의 재현율.
"""
import logging
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app import tracing
from app.evaluation.writing import content, store
from app.evaluation.writing.content import Session, uid
from app.evaluation.writing.fixtures import Fixtures
from app.evaluation.writing.metrics import recall_at_8, relation_accuracy, utf16
from app.evaluation.writing.pipeline import TRACE_WAIT

logger = logging.getLogger(__name__)

METRIC = {'qa': 'recall_at_8', 'review': 'relation_accuracy', 'world': 'relation_accuracy', 'research': 'world_recall'}
PRODUCT = ('McpFailure', 'ReviewFailure', 'Unavailable')


def run(run_id: str, role: str, fx: Fixtures, session: Session) -> list[dict]:
    cases = [c for c in _cases(fx) if c['role'] == role]
    questions = {q['id']: q['question'] for q in fx.json('main/questions-frozen.json')}
    seeded = seed(session, role, fx)
    rows = []
    for case in cases:
        _authorize(session)   # 프로세스 안 MCP 읽기도 지금 토큰으로(토큰은 실행 도중 다시 받을 수 있다)
        try:
            result = _search(session, case, questions[case['id']], seeded, fx)
        except Exception as error:   # 제품이 실패로 끝낸 것은 0점, 그 밖(연결·제공사)은 미채점
            product = type(error).__name__.endswith(PRODUCT)
            logger.info('S %s %s 실패: %s', role, case['id'], type(error).__name__)
            result = {'score': 0 if product else None, 'product_failure': product}
        score = result.get('score')
        status = 'unscored' if score is None else 'product_failure' if result.get('product_failure') and score == 0 else 'scored'
        rows.append({'run': run_id, 'mode': 'S', 'role': role, 'case': case['id'], 'rep': 0, 'metric': METRIC[role], 'value': score, 'status': status})
    return rows


def _cases(fx: Fixtures) -> list[dict]:
    """v3 fixtures_v3.search_cases: 동결 S 문항(frozen/search.json)과 같다."""
    return fx.json('frozen/search.json')


def seed(session: Session, role: str, fx: Fixtures) -> dict:
    """역할의 검색 대상을 작가 계정에 준비한다(이미 있으면 이어 쓴다). 고증은 공개 세계관을 공개로 만든다(지우지 않는다)."""
    if role == 'qa':
        hp = fx.json('hp/world.json')
        work = content.make_work(session, 'STORYFORK v3 search novels', hp['work'])
        world_id = uid('s-search-qa')
        content.seed_world(session, hp, world_id, '평가용 해리 포터 설정', work)
        content.store(session, work, {n: (*fx.episode(n), True) for n in range(1, 199)})
        seeded = {'hp': {'work': work, 'scope': world_id + ':'}}
        for key in ('c01', 'c05'):
            source = fx.json(f'chara-sources/{key}/work.json')
            other = content.make_work(session, f'STORYFORK v3 search {key}', hp['work'])
            content.store(session, other, {r['number']: (r['title'] or f"평가용 제{r['number']}화", r['text'], True) for r in source['episodes']})
            seeded[key] = {'work': other, 'source': source}
        return seeded
    if role in ('review', 'world'):
        world = fx.json('frozen/relations.json')[role]
        world_id = content.prepare_world(session, world)
        work = content.make_work(session, f'STORYFORK v3 search {role}', fx.json('hp/world.json')['work'])
        session.call('PUT', f'/api/v1/works/{work}/world-studio', {'worldId': world_id})
        return {'work': work}
    content.prepare_public(session, fx.json('datasets/research-public-worlds.json'), fx.json('platform-cards.json'))
    return {}


def _authorize(session: Session) -> None:
    """프로세스 안의 Content MCP 읽기(world_excerpts·관계 읽기)를 작가 권한으로 한다."""
    from app.content_mcp import service as mcp
    mcp.AUTHORIZATION.set('Bearer ' + session.token)


def _search(session: Session, case: dict, question: str, seeded: dict, fx: Fixtures) -> dict:
    role = case['role']
    if role == 'qa':
        return _qa(session, case, question, seeded, fx)
    if role in ('review', 'world'):
        return _relations(case, seeded['work'])
    from app.research import agent, service
    worlds = service._candidates()
    gold = set(case['gold_worlds'])
    if not gold <= {w['id'] for w in worlds}:
        raise ValueError('gold public world missing from seeded candidates')
    picked = agent.pick(question, worlds).worldIds[:service.CANDIDATES]
    return {'score': len(gold & set(picked)) / len(gold)}


def _qa(session: Session, case: dict, question: str, seeded: dict, fx: Fixtures) -> dict:
    from app.story_qa.service import world_excerpts
    if case.get('family') == 'setting':
        card = next(c for c in fx.json('hp/world.json')['cards'] if c['title'] == case['gold_card'])
        excerpts, _ = world_excerpts(seeded['hp']['work'], case['basis'], question)
        return {'score': recall_at_8(['card:' + content.card_id(card['key'], seeded['hp']['scope'])], [e.id for e in excerpts[:8]])}
    key, bodies = 'hp', None
    if case.get('chara') and not case['id'].startswith('TC-'):
        key = next(k for k in ('c01', 'c05') if f'/{k}/' in case['references'][0]['file'])
        bodies = {r['number']: r['text'] for r in seeded[key]['source']['episodes']}
    body = (lambda n: bodies[n]) if bodies else (lambda n: fx.episode(n)[1])
    if case.get('chara'):
        expected = []
        for ref in case['references']:
            text, start, end = body(ref['episode']), ref['start'], ref['end']
            if text[start:end].strip() != ref['text'].strip() and ref['text'] in text:
                start = text.index(ref['text'])
                end = start + len(ref['text'])
            expected.append((ref['episode'], utf16(text, start), utf16(text, end)))
        basis = max(e[0] for e in expected)
        if key == 'hp':
            basis = fx.json('timechara-basis.json').get(case['id'], basis)
    else:
        basis = case['basis']
        expected = [(g['episode'], utf16(fx.episode(g['episode'])[1], g['start']), utf16(fx.episode(g['episode'])[1], g['end'])) for g in case['gold']]
    work = seeded[key]['work']
    root = f'/api/v1/works/{work}'
    episode = next(e for e in session.call('GET', root + '/episodes') if e['number'] == basis)
    thread = session.call('POST', root + '/chat/sessions')['threadId']
    session.call('POST', root + '/writing-ai/orchestrations', {'threadId': thread, 'episode': basis, 'episodeVersionId': episode['publishedVersionId'], 'request': question})
    found = _retrieved(thread)
    if found is None:
        return {'score': None}
    hits = []
    for excerpt in found:
        text = body(excerpt['episode']) if excerpt.get('kind', 'manuscript') == 'manuscript' and excerpt.get('quote') else None
        start = text.find(excerpt['quote']) if text else -1
        hits.append((excerpt['episode'], utf16(text, start), utf16(text, start + len(excerpt['quote']))) if start >= 0 else f"miss:{excerpt.get('id')}")
    return {'score': recall_at_8(expected, hits)}


def _retrieved(thread: str) -> list[dict] | None:
    """그 대화의 첫 Content 검색 결과 인용(Langfuse `retrieval` 관측 출력). 끝내 보이지 않으면 None(미채점)."""
    if not tracing.enabled():
        return None
    client = tracing.client()
    since = datetime.now(timezone.utc) - timedelta(hours=1)
    for wait in TRACE_WAIT:
        time.sleep(wait)
        try:
            found = client.api.observations.get_many(name='retrieval', session_id=thread, fields='core,basic,io', parse_io_as_json=True,
                                                     from_start_time=since, limit=10).data
        except Exception:   # 조회 장애는 빈 검색으로 바꾸지 않는다(문항은 미채점, 로그에 예외 이름)
            raise RuntimeError('Langfuse 검색 관측 조회 실패') from None
        if found:
            output = store.parsed(min(found, key=lambda o: o.start_time)).output
            if not isinstance(output, list):
                raise RuntimeError('검색 관측 출력 형식이 달라요')
            return output
    return None


def _relations(case: dict, work: str) -> dict:
    """제품(검수 _world·세계관 linked_world)이 Content MCP로 읽은 세계관과 남긴 관계를 기대 관계와 대조한다(v3 relation_capture)."""
    from app.content_mcp import service as mcp
    from app.manuscript_review import service as review
    from app.novelbrain.service import episode_settings
    from app.world_review import service as world
    real, read = mcp.call, []

    def meet(tool, args):
        out = real(tool, args)
        if tool == 'world_studio_read':
            read.append((args, out))
        return out
    with patch.object(mcp, 'call', side_effect=meet):
        if case['role'] == 'review':
            view = review._world(work, case['episode'])
            kept = {x['ref'].removeprefix('relation:') for x in episode_settings(view, case['episode']) if x['type'] == 'relation'}
        else:
            view, _, _ = world.linked_world(work)
            kept = {r.id for r in view.relationships}
    if not read:
        raise RuntimeError('MCP call not captured')
    args, snapshot = read[-1]
    if args.get('id') != case['worldId'] or snapshot['worldId'] != case['worldId']:
        return {'score': 0, 'product_failure': True}
    if case['role'] == 'review' and int(args.get('episode', -1)) != case['episode']:
        return {'score': 0, 'product_failure': True}
    if case['role'] == 'world' and 'episode' in args:
        return {'score': 0, 'product_failure': True}
    scope = set(case['scope'])
    if not scope <= {x['id'] for x in snapshot['cards'] if x['lifecycle'] == 'active'}:
        return {'score': 0, 'product_failure': True}
    rel = lambda r: tuple(r.get(k) for k in ('sourceCardId', 'targetCardId', 'label', 'direction', 'polarity'))  # noqa: E731
    got = [rel(r) for r in snapshot.get('relationships', []) if r['id'] in kept and {r['sourceCardId'], r['targetCardId']} == scope]
    return {'score': relation_accuracy([rel(r) for r in case['gold']], got, case['all_relations'], 'ok')}
