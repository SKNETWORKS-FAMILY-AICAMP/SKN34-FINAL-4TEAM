"""집필 평가 N(app/evaluation/writing/novelbrain.py): 작은 합성 작품으로 4역할의 운영 근거 선택 코드를 그대로 돌려 지표를 낸다. 모델·Content 호출 없음."""
import pytest

from app.evaluation.writing import novelbrain
from app.evaluation.writing.fixtures import Fixtures

EP1 = ['리안은 탑의 서고에서 오래된 지도를 펼쳤다.', '카엘은 서한을 읽고 표정을 바꾸지 않았다.']
EP2 = ['아침 종이 울리자 탑의 문이 열렸다.', '리안은 별빛 서약의 문장을 소리 내어 읽었다.']
EP3 = ['세라핀이 재의 사절로 탑에 도착했다.']


def card(cid, title, body, reveal=1, kind='character'):
    return {'id': cid, 'title': title, 'body': body, 'cardType': kind, 'areaCode': 'basic', 'lifecycle': 'active',
            'semanticMetadata': {'revealFromEpisode': reveal}}


WORLD = {'cards': [card('c-lian', '리안', '탑의 견습 기록관.'), card('c-kael', '카엘', '탑의 수호 기사.'),
                   card('c-seal', '별빛 서약', '탑을 지키는 맹세의 규칙.', kind='rule'), card('c-sera', '세라핀', '재의 사절.', reveal=3)],
         'relationships': [{'id': 'r-1', 'sourceCardId': 'c-kael', 'targetCardId': 'c-lian', 'label': '스승', 'direction': 'directed', 'lifecycle': 'active'},
                           {'id': 'r-2', 'sourceCardId': 'c-sera', 'targetCardId': 'c-lian', 'label': '적', 'direction': 'directed', 'lifecycle': 'active'}]}


def fixtures(role, cases):
    ko = {'works': {'샘플': {'1': EP1, '2': EP2, '3': EP3}}, 'worlds': {'샘플': WORLD}}
    return Fixtures({f'novelbrain/{role}.json': cases, 'novelbrain/ko.json': ko})


def span(episode, paragraphs, index):
    start = sum(len(p) + 2 for p in paragraphs[:index])
    return [episode, start, start + len(paragraphs[index])]


def case(**fields):
    return {'id': 'k1', 'work': 'ko:샘플', 'episode': 2, 'published': 2, 'search': [], 'gold': [], **fields}


def values(rows):
    return {r['metric']: (r['value'], r['status']) for r in rows}


def test_qa_scores_what_the_qa_step_sends_in_model_order_and_never_the_unrevealed_card():
    gold = span(2, EP2, 1)
    rows = novelbrain.run('r1', 'qa', fixtures('qa', [case(query='별빛 서약의 문장은 누가 읽었나요?', search=[gold, span(1, EP1, 0)],
                                                          gold=[['span', *gold], ['card', '별빛 서약']])]))

    got = values(rows)
    assert got['evidence_recall'] == (1.0, 'scored')
    assert got['evidence_mrr'] == (1.0, 'scored')   # 검색 발췌가 설정보다 먼저 간다
    assert got['future_leak'] == (0, 'scored')       # 3화에 공개되는 세라핀 카드·관계는 2화 기준에서 빠진다
    assert {r['mode'] for r in rows} == {'N'}


def test_editing_keeps_the_latest_published_episode_even_when_search_misses_it():
    rows = novelbrain.run('r1', 'editing', fixtures('editing', [case(query='다음 장면을 써 줘. 지도를 펼친 일을 이어받아야 해', search=[span(1, EP1, 0)],
                                                                    gold=[['span', *span(1, EP1, 0)]])]))

    got = values(rows)
    assert got['evidence_recall'] == (1.0, 'scored') and got['anchor_kept'] == (1, 'scored') and got['future_leak'] == (0, 'scored')


def test_review_finds_the_contradicted_paragraph_with_the_whole_draft_as_query():
    draft = '카엘은 서한을 읽자마자 크게 웃었다. 리안은 놀랐다.'
    rows = novelbrain.run('r1', 'review', fixtures('review', [case(episode=3, published=2, query=draft, gold=[['span', *span(1, EP1, 1)], ['card', '카엘']])]))

    assert values(rows)['evidence_recall'] == (1.0, 'scored')
    assert values(rows)['future_leak'] == (0, 'scored')   # 3화 초안 검수는 2화까지 발행된 원고만 본다


def test_world_sends_cards_and_relations_and_a_case_without_gold_is_not_applicable():
    cases = [case(id='w1', query='카엘과 리안의 관계가 맞는지 검토해 줘', gold=[['relation', 'r-1'], ['card', '카엘']]),
             case(id='w2', query='세라핀 설정을 검토해 줘', episode=2)]
    rows = novelbrain.run('r1', 'world', fixtures('world', cases))

    by_case = {(r['case'], r['metric']): (r['value'], r['status']) for r in rows}
    assert by_case[('w1', 'evidence_recall')] == (1.0, 'scored')
    assert by_case[('w2', 'evidence_recall')] == (None, 'not_applicable')
    assert by_case[('w2', 'future_leak')] == (0, 'scored')


def test_a_product_failure_scores_zero_but_leaves_the_leak_unscored_and_a_fixture_error_is_unscored():
    no_world = case(work='c01', episode=1, published=0, query='검토해 줘', gold=[['card', '카엘']])
    fx = fixtures('world', [no_world])
    fx.files['chara-sources/c01/work.json'] = {'episodes': []}
    got = values(novelbrain.run('r1', 'world', fx))   # 연결된 세계관이 없으면 세계관 검토는 409
    assert got['evidence_recall'] == (0, 'product_failure')
    assert got['future_leak'] == (None, 'not_applicable')   # 보낸 것이 없다: 누설 0(만점)으로 세지 않는다

    broken = case(work='ko:없는 작품', query='질문')
    assert set(values(novelbrain.run('r1', 'qa', fixtures('qa', [broken]))).values()) == {(None, 'unscored')}
    missing = case(query='질문', gold=[['card', '없는 카드']])   # 정답 카드가 세계관에 없으면 검색 실패가 아니라 자료 오류다
    assert set(values(novelbrain.run('r1', 'qa', fixtures('qa', [missing]))).values()) == {(None, 'unscored')}


def test_a_content_read_failure_from_bad_fixture_data_is_unscored_not_a_product_zero():
    fx = fixtures('qa', [case(query='질문', gold=[['card', '카엘']])])
    fx.files['novelbrain/ko.json']['worlds']['샘플'] = {'cards': [{'id': 'x', 'title': '카엘'}], 'relationships': []}   # cardType 없는 형식 오류 → 제품은 502

    assert set(values(novelbrain.run('r1', 'qa', fx)).values()) == {(None, 'unscored')}


def test_reading_the_world_without_the_basis_episode_or_another_world_is_a_product_failure():
    source = novelbrain.Source(case(), fixtures('qa', []))
    for args in ({'id': novelbrain.world_id(case())}, {'id': 'other', 'episode': '2'}, {'id': novelbrain.world_id(case()), 'episode': '3'}):
        try:
            source.call('world_studio_read', args)
        except Exception as error:
            assert type(error).__name__.endswith('Failure') and error.status == 409
        else:
            raise AssertionError(args)


def test_the_fixture_serves_later_published_episodes_so_a_wrong_episode_read_is_caught_as_a_leak():
    source = novelbrain.Source(case(episode=2, published=3), fixtures('qa', []))

    assert [r['number'] for r in source.call('work_manuscript_read', {'id': 'w', 'episode': '3'})] == [1, 2, 3]   # Content처럼 요청한 회차까지
    miss = source.span('manuscript:3:x', 3, '본문에 없는 글')
    assert source.episode_of(miss) == 3   # 본문에서 못 찾아도 회차는 남겨 누설을 센다
    assert novelbrain.score('qa', case(episode=2), [miss], source)['future_leak'] == 1


def test_a_search_hit_keeps_its_own_position_even_when_the_same_line_appears_twice():
    twice = ['“네.”', '리안이 답했다.', '“네.”']
    fx = fixtures('qa', [])
    fx.files['novelbrain/ko.json']['works']['샘플']['1'] = twice
    second = span(1, twice, 2)
    source = novelbrain.Source(case(episode=1, published=1), fx)

    assert source.span(f'manuscript:1:{second[1]}-{second[2]}', 1, '“네.”') == tuple(second)
    assert source.span('manuscript:1:tail', 1, '“네.”') == (1, 0, 4)   # 위치가 없는 발췌(끝 1,000자·낱말 검색)만 본문에서 찾는다


def test_a_relation_that_starts_after_the_basis_episode_counts_as_a_leak():
    rel = {'id': 'late', 'sourceCardId': 'a', 'targetCardId': 'b', 'label': '스승', 'direction': 'directed', 'lifecycle': 'active'}
    cards = [{'id': c, 'title': c, 'body': c, 'cardType': 'character', 'areaCode': 'basic', 'lifecycle': 'active'} for c in 'ab']
    fx = Fixtures({'frozen/relations.json': {'world': {'worldId': 'w', 'name': 'w', 'description': '', 'cards': cards, 'history': {'1': [], '2': [rel]}}}})
    source = novelbrain.Source(case(work='relations:world', episode=1, published=0), fx)

    assert source.episode_of('relation:late') == 2


@pytest.mark.parametrize('sent, leaked', [(['card:c-sera'], 1), (['relation:r-2'], 1), ([(3, 0, 5)], 1), (['card:c-lian', (2, 0, 5)], 0)])
def test_future_leak_counts_late_cards_relations_touching_them_and_later_manuscripts(sent, leaked):
    source = novelbrain.Source(case(), fixtures('qa', []))
    assert novelbrain.score('world', case(), sent, source)['future_leak'] == leaked
