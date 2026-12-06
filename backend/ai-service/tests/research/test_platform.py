"""Research platform: 공개 카드 검색과 부분 읽기, 인용 대조."""

import pytest

from app.content_mcp.errors import ContentMcpFailure
from app.research import service
from app.research.errors import ResearchFailure
from app.research.models import PlatformReference

from .stubs import FakeMcp, card, platform_models, public_world

ASK = '마법 학원 설정 참고할 만한 세계관 찾아줘'


def platform(monkeypatch, public, own=(), hits=None, **models):
    mcp = FakeMcp(public, own, hits)
    monkeypatch.setattr(service.content_mcp, 'call', mcp)
    return mcp, platform_models(monkeypatch, service, **models)


def hit(world, card_id):
    return {'worldId': world, 'worldName': f'세계 {world}', 'cardId': card_id,
            'title': card_id, 'cardType': 'location', 'aliases': [], 'tags': []}


def test_searches_reads_only_matching_cards_and_fills_the_source_from_the_read_data(monkeypatch):
    public = {'w1': public_world('w1', [card('c1', '학원 기숙사'), card('c2', '교칙')]), 'w2': public_world('w2', [card('c3')])}
    mcp, seen = platform(monkeypatch, public, hits={'학원': [hit('w1', 'c2')]}, refs=[('w1', 'c2', '교칙 서술 방식을 참고')], gaps=['학원 위치는 못 찾음'])

    result = service.platform(ASK)

    assert result.references == [PlatformReference(worldId='w1', worldName='세계 w1', cardId='c2', cardTitle='교칙', authorNickname='작가 w1',
                                                   note='교칙 서술 방식을 참고')]
    assert result.gaps == ['학원 위치는 못 찾음']
    assert seen.keywords == [ASK] and [c['cardId'] for c in seen.refer[0][1][0]['cards']] == ['c2']
    assert mcp.calls == [('world_studio_list', {}), ('world_studio_public_card_search', {'q': '학원', 'page': '0', 'size': '50'}),
                         ('world_studio_public_read', {'id': 'w1', 'cardIds': 'c2'})]


def test_excludes_own_world_and_ranks_deduplicated_hits_with_limits(monkeypatch):
    public = {'large': public_world('large', [card(f'large-{i}') for i in range(3716)]),
              **{w: public_world(w, [card(f'{w}-{i}') for i in range(30)]) for w in ('mine', 'w2', 'w3', 'w4')}}
    first = [hit('mine', 'mine-0'), hit('w2', 'w2-0'), hit('w3', 'w3-0'), hit('w4', 'w4-0')]
    first += [hit('large', f'large-{i}') for i in range(25)] + [hit('w2', 'w2-1')]
    second = [hit('w2', 'w2-0'), hit('large', 'large-0'), hit('w3', 'w3-1')]
    mcp, seen = platform(monkeypatch, public, own=['mine'], hits={'학원': first, '마법': second}, keywords=[' 학원 ', '학원', '', '마법'])

    service.platform(ASK)

    searches = [args for name, args in mcp.calls if name == 'world_studio_public_card_search']
    reads = [args for name, args in mcp.calls if name == 'world_studio_public_read']
    assert searches == [{'q': q, 'page': '0', 'size': '50'} for q in ('학원', '마법')]
    assert [r['id'] for r in reads] == ['large', 'w2', 'w3']  # count desc, ties preserve first hit
    assert [len(r['cardIds'].split(',')) for r in reads] == [20, 2, 2]
    assert reads[0]['cardIds'].split(',') == [f'large-{i}' for i in range(20)]
    assert [w['worldId'] for w in seen.refer[0][1]] == ['large', 'w2', 'w3']
    assert 'world_studio_public_list' not in [name for name, _ in mcp.calls]


@pytest.mark.parametrize('cited', [('w1', 'c3'), ('w2', 'c1'), ('w1', 'nope')])
def test_rejects_a_citation_that_was_not_read(monkeypatch, cited):
    public = {'w1': public_world('w1', [card('c1')]), 'w2': public_world('w2', [card('c3')])}
    platform(monkeypatch, public, hits={'학원': [hit('w1', 'c1')]}, refs=[(*cited, '근거')])
    with pytest.raises(ResearchFailure) as error:
        service.platform(ASK)
    assert (error.value.status, error.value.retry) == (502, 'output')


@pytest.mark.parametrize('hits,own', [([], ()), ([hit('mine', 'm1')], ('mine',))])
def test_no_matching_other_world_returns_gaps_without_read_or_refer(monkeypatch, hits, own):
    mcp, seen = platform(monkeypatch, {'mine': public_world('mine', [card('m1')])}, own=own, hits={'학원': hits})
    result = service.platform(ASK)
    assert result.references == [] and result.gaps == [service.NO_MATCH]
    assert seen.keywords == [ASK] and seen.refer == [] and mcp.reads() == []


@pytest.mark.parametrize('keywords', [[], ['', '  '], ['가' * 31]])
def test_no_valid_keywords_is_a_retryable_output_failure(monkeypatch, keywords):
    mcp, seen = platform(monkeypatch, {}, keywords=keywords)
    with pytest.raises(ResearchFailure) as error:
        service.platform(ASK)
    assert (error.value.status, error.value.retry) == (502, 'output')
    assert seen.refer == [] and [name for name, _ in mcp.calls] == ['world_studio_list']


def test_limits_valid_keywords_to_five_after_trimming_deduplication_and_length_checks(monkeypatch):
    values = [' 가 ', '가', '', '나' * 31, '다', '라', '마', '바', '사']
    mcp, _ = platform(monkeypatch, {}, keywords=values, hits={k: [] for k in ('가', '다', '라', '마', '바')})
    service.platform(ASK)
    assert [args['q'] for name, args in mcp.calls if name == 'world_studio_public_card_search'] == ['가', '다', '라', '마', '바']


def test_cuts_long_cards_and_stops_sending_cards_once_the_total_is_used_up(monkeypatch):
    monkeypatch.setattr(service, 'CARD_CHARS', 10)
    monkeypatch.setattr(service, 'TOTAL_CHARS', 15)
    public = {'w1': public_world('w1', [card('c1', text='가' * 50), card('c2', text='나' * 8), card('c3', text='다' * 8), card('c4', text='라')])}
    _, seen = platform(monkeypatch, public)
    service.platform(ASK)
    [world] = seen.refer[0][1]
    cards = {c['cardId']: c for c in world['cards']}
    assert (cards['c1']['text'], cards['c1']['truncated']) == ('가' * 10, True)
    assert (cards['c2']['text'], cards['c2']['truncated']) == ('나' * 5, True)
    assert list(cards) == ['c1', 'c2'] and world['omittedCards'] == 2


def test_says_nothing_about_omitted_cards_while_every_card_fits(monkeypatch):
    _, seen = platform(monkeypatch, {'w1': public_world('w1', [card('c1'), card('c2')])})
    service.platform(ASK)
    [world] = seen.refer[0][1]
    assert len(world['cards']) == 2 and 'omittedCards' not in world


def test_rejects_a_citation_of_a_card_left_out_of_the_model_input(monkeypatch):
    monkeypatch.setattr(service, 'TOTAL_CHARS', 4)
    platform(monkeypatch, {'w1': public_world('w1', [card('c1', text='가나다라마'), card('c2')])}, refs=[('w1', 'c2', '근거')])
    with pytest.raises(ResearchFailure) as error:
        service.platform(ASK)
    assert error.value.status == 502


def test_keeps_short_cards_whole_and_hides_card_links_from_the_model(monkeypatch):
    link = '[학원](card:11111111-1111-4111-8111-111111111111) 옆 기숙사'
    _, seen = platform(monkeypatch, {'w1': public_world('w1', [card('c1', text=link)])})
    service.platform(ASK)
    [read] = seen.refer[0][1][0]['cards']
    assert read['text'] == '학원 옆 기숙사' and 'truncated' not in read


def test_surfaces_content_mcp_failures(monkeypatch):
    def broken(tool, arguments):
        raise ContentMcpFailure(503, 'Content MCP를 호출할 수 없습니다.')
    monkeypatch.setattr(service.content_mcp, 'call', broken)
    seen = platform_models(monkeypatch, service)
    with pytest.raises(ContentMcpFailure) as error:
        service.platform(ASK)
    assert error.value.status == 503 and seen.keywords == []


@pytest.mark.parametrize('bad', [{'unexpected': True}, {'items': None}, {'items': [{}]}, {'items': 'broken'}, {'items': [{'worldId': [], 'cardId': 'c1'}]}])
def test_rejects_an_unreadable_search_response(monkeypatch, bad):
    monkeypatch.setattr(service.content_mcp, 'call', lambda tool, arguments: [] if tool == 'world_studio_list' else bad)
    platform_models(monkeypatch, service)
    with pytest.raises(ContentMcpFailure) as error:
        service.platform(ASK)
    assert error.value.status == 502 and getattr(error.value, 'retry', None) is None


@pytest.mark.parametrize('bad', [
    {'id': 'w1', 'name': '세계', 'authorNickname': '작가', 'cards': None},
    {'id': 'w1', 'name': '세계', 'authorNickname': '작가', 'cards': {}},
    {'id': 'w1', 'name': '세계', 'authorNickname': '작가', 'cards': [{'id': 'c1', 'title': '제목', 'text': 123}]},
    {'id': 'w1', 'name': '세계', 'authorNickname': '작가', 'cards': [{'id': 'c1', 'title': '제목', 'text': 0}]},
    {'id': 'w1', 'name': '세계', 'authorNickname': '작가', 'cards': [{'id': 'c1', 'title': '제목', 'aliases': 0}]},
])
def test_rejects_an_unreadable_public_read(monkeypatch, bad):
    def broken_read(tool, arguments):
        if tool == 'world_studio_list':
            return []
        if tool == 'world_studio_public_card_search':
            return {'items': [hit('w1', 'c1')]}
        return bad
    monkeypatch.setattr(service.content_mcp, 'call', broken_read)
    platform_models(monkeypatch, service)
    with pytest.raises(ContentMcpFailure) as error:
        service.platform(ASK)
    assert error.value.status == 502 and getattr(error.value, 'retry', None) is None


@pytest.mark.parametrize('bad', [{}, [None], [{'worldId': []}], [{'worldId': ''}]])
def test_rejects_an_unreadable_own_world_list(monkeypatch, bad):
    monkeypatch.setattr(service.content_mcp, 'call', lambda tool, arguments: bad)
    platform_models(monkeypatch, service)
    with pytest.raises(ContentMcpFailure) as error:
        service.platform(ASK)
    assert error.value.status == 502 and getattr(error.value, 'retry', None) is None


def test_needs_a_request(monkeypatch):
    platform(monkeypatch, {})
    with pytest.raises(ResearchFailure) as error:
        service.platform('  ')
    assert error.value.status == 422
