import json
import math
import random
import unicodedata
import zlib
from array import array

import pytest
from pydantic import ValidationError

from app.story_qa.models import Excerpt
from app.novelbrain import service as novelbrain
from app.novelbrain.models import Card, Gap, RecallItem, RecallResult, Relation, WorldSnapshot
from app.novelbrain.service import bm25_rank, context, filter_for_character, manuscript_passages, ppr, recall, rrf, seed_cards, tokenize
from traced import named, shown


KAEL = Card(id='kael', cardType='character', title='카엘', text='성문 수비대장이다.', soul='말투는 건조하고 짧다.', goal='리라의 오빠다.',
            episodes={1: '1화: 성문에서 리라를 만났다.', 3: '3화: 왕의 비밀을 알게 되었다.'}, revealFromEpisode=1)
LIRA = Card(id='lira', cardType='character', title='리라', text='마법사 견습생이다.', soul='활달하게 말한다.',
            goal='카엘의 동생이다. 왕의 사생아라는 비밀이 있다.', episodes={2: '2화: 비밀 문서를 훔쳤다.'}, revealFromEpisode=1)
SERA = Card(id='sera', cardType='character', title='세라', text='떠돌이 상인이다.', soul='능글맞게 말한다.', goal='리라와 거래한다.',
            revealFromEpisode=2)
GATE = Card(id='gate', cardType='location', title='성문', text='북쪽 성문이다. 밤에는 닫힌다.')
CROWN = Card(id='crown', cardType='object', title='왕관', text='왕의 비밀과 얽힌 왕관이다.', revealFromEpisode=5)
RELATIONS = [Relation(id='r-kl', source='kael', target='lira', label='남매', direction='symmetric'),
             Relation(id='r-kg', source='kael', target='gate', label='근무지', direction='directed'),
             Relation(id='r-ls', source='lira', target='sera', label='거래', direction='directed'),
             Relation(id='r-lc', source='lira', target='crown', label='훔침', direction='directed')]
WORLD = WorldSnapshot(worldId='w1', episode=2, cards=[KAEL, LIRA, SERA, GATE, CROWN], relations=RELATIONS)
M1 = Excerpt(id='m1', episode=1, quote='카엘이 성문 앞에서 리라를 불러 세웠다.')
M2 = Excerpt(id='m2', episode=2, quote='리라가 비밀 문서를 품에 숨겼다.')
M3 = Excerpt(id='m3', episode=3, quote='카엘은 왕의 비밀을 알아챘다.')


def item(ref, text='x', rank=1, source='bm25'):
    return RecallItem(ref=ref, source=source, text=text, rank=rank, score=1.0)


def refs(items):
    return [i.ref for i in items]


def with_card(world, id, **update):
    return world.model_copy(update={'cards': [c.model_copy(update=update) if c.id == id else c for c in world.cards]})


# --- tokenize -----------------------------------------------------------------------------------------------------------

def test_tokenize_lowercases_english_words_and_drops_punctuation():
    assert tokenize('Kael met LIRA, again!') == ['kael', 'met', 'lira', 'again']


def test_tokenize_keeps_each_korean_word_and_adds_syllable_bigrams_for_particles():
    assert tokenize('카엘이 말했다') == ['카엘이', '카엘', '엘이', '말했다', '말했', '했다']
    assert tokenize('카엘') == ['카엘']
    assert tokenize('왕') == ['왕']


def test_tokenize_splits_latin_from_hangul_and_normalizes_decomposed_hangul():
    assert tokenize('Kael이 왔다') == ['kael', '이', '왔다']
    assert tokenize(unicodedata.normalize('NFD', '카엘이')) == ['카엘이', '카엘', '엘이']


def test_tokenize_of_blank_text_is_empty():
    assert tokenize('  \n ') == []


# --- bm25_rank ----------------------------------------------------------------------------------------------------------

def test_bm25_ranks_an_exact_proper_noun_first_and_leaves_out_non_matches():
    docs = [('a', '리라는 마법사 견습생이다.'), ('b', '카엘은 성문을 지키는 수비대장이다.'), ('c', '성문 앞에 눈이 내린다.')]

    assert [ref for ref, _ in bm25_rank('카엘', docs)] == ['b']


def test_bm25_matches_a_korean_name_followed_by_particles():
    docs = [('a', '카엘이 칼을 들었다.'), ('b', '카엘에게 편지가 왔다.'), ('c', '리라가 웃었다.')]

    ranked = bm25_rank('카엘의 편지', docs)

    assert [ref for ref, _ in ranked] == ['b', 'a']
    assert ranked[0][1] > ranked[1][1] > 0


def test_bm25_weights_a_rare_term_above_a_term_most_documents_have():
    # 흔한 낱말을 네 번 되풀이한 문서보다 희귀한 낱말이 한 번 나온 문서가 앞선다(idf가 상수면 뒤집힌다).
    docs = [('a', '성문 성문 성문 성문'), ('b', '용사 마을'), ('c', '성문 마을'), ('d', '성문 검')]

    assert bm25_rank('성문 용사', docs)[0][0] == 'b'


def test_bm25_prefers_the_shorter_document_for_the_same_term_frequency():
    docs = [('long', '카엘 ' + '리라 ' * 30), ('short', '카엘')]

    assert [ref for ref, _ in bm25_rank('카엘', docs)] == ['short', 'long']


def test_bm25_keeps_input_order_for_equal_scores_and_returns_descending_scores():
    docs = [('a', '카엘'), ('b', '카엘'), ('c', '카엘 카엘 카엘 성문')]

    ranked = bm25_rank('카엘', docs)

    assert [s for _, s in ranked] == sorted((s for _, s in ranked), reverse=True)
    assert [ref for ref, _ in ranked if ref != 'c'] == ['a', 'b']


@pytest.mark.parametrize('query,docs', [('', [('a', '카엘')]), ('카엘', []), ('카엘', [('a', ''), ('b', '  ')])])
def test_bm25_with_nothing_to_match_is_empty(query, docs):
    assert bm25_rank(query, docs) == []


# --- ppr ----------------------------------------------------------------------------------------------------------------

CHAIN = ['a', 'b', 'c', 'd']
CHAIN_EDGES = [('a', 'b'), ('b', 'c'), ('c', 'd')]


def test_ppr_scores_fall_with_distance_from_the_seed_and_sum_to_one():
    scores = ppr(CHAIN, CHAIN_EDGES, {'a': 1})

    assert scores['a'] > scores['b'] > scores['c'] > scores['d'] > 0
    assert sum(scores.values()) == pytest.approx(1)


def test_ppr_a_node_two_relations_away_beats_a_node_with_no_relation_at_all():
    scores = ppr(['a', 'b', 'c', 'x'], [('a', 'b'), ('b', 'c')], {'a': 1})

    assert scores['c'] > scores['x'] == 0


def test_ppr_damping_is_the_chance_of_following_a_relation():
    near = ppr(CHAIN, CHAIN_EDGES, {'a': 1}, damping=0.5)
    far = ppr(CHAIN, CHAIN_EDGES, {'a': 1}, damping=0.9)

    assert far['d'] > near['d'] and far['a'] < near['a']


def test_ppr_walks_a_directed_relation_in_both_directions():
    assert ppr(['a', 'b'], [('a', 'b')], {'b': 1})['a'] > 0


def test_ppr_normalizes_seed_weights():
    scores = ppr(['a', 'b'], [('a', 'b')], {'a': 3, 'b': 1})

    assert scores['a'] > scores['b']
    assert sum(scores.values()) == pytest.approx(1)


def test_ppr_keeps_probability_mass_when_the_seed_has_no_relations():
    scores = ppr(['a', 'x'], [], {'a': 1})

    assert scores == {'a': pytest.approx(1), 'x': 0}


@pytest.mark.parametrize('nodes,edges,seeds', [
    (['a', 'b'], [('a', 'b')], {}),
    (['a', 'b'], [('a', 'b')], {'zz': 1}),
    (['a', 'b'], [('a', 'b')], {'a': 0}),
    ([], [], {'a': 1}),
])
def test_ppr_without_a_usable_seed_is_empty(nodes, edges, seeds):
    assert ppr(nodes, edges, seeds) == {}


def test_ppr_ignores_relations_to_unknown_nodes_and_self_loops():
    plain = ppr(CHAIN, CHAIN_EDGES, {'a': 1})
    noisy = ppr(CHAIN, CHAIN_EDGES + [('a', 'zz'), ('b', 'b'), ('zz', 'zz')], {'a': 1, 'zz': 5})

    assert noisy == pytest.approx(plain)
    assert sum(noisy.values()) == pytest.approx(1)


def test_signature_defaults_follow_the_contract():
    docs = [('a', '카엘이 칼을 들었다'), ('b', '카엘에게 편지가 왔다 카엘')]

    assert ppr(CHAIN, CHAIN_EDGES, {'a': 1}) == ppr(CHAIN, CHAIN_EDGES, {'a': 1}, damping=0.5, iters=50, tol=1e-8)
    assert bm25_rank('카엘', docs) == bm25_rank('카엘', docs, k1=1.5, b=0.75)
    assert rrf([['a', 'b']]) == rrf([['a', 'b']], k=60)


# --- seed_cards ---------------------------------------------------------------------------------------------------------

def test_seed_cards_uses_every_title_the_query_mentions_with_weight_one():
    assert seed_cards('카엘이 리라에게 뭐라고 했어?', WORLD.cards) == {'kael': 1.0, 'lira': 1.0}


def test_seed_cards_falls_back_to_the_top_three_bm25_cards_when_no_title_is_mentioned():
    bodies = ['왕국 지도', '왕국 지도 와 성', '왕국 지도 와 성 그리고 숲 과 강',
              '왕국 지도 와 성 그리고 숲 과 강 그리고 산 과 바다 와 사막', '바다 이야기']
    cards = [Card(id=f'c{i}', cardType='other', title=f'T{i}', text=text) for i, text in enumerate(bodies, 1)]

    assert seed_cards('왕국은 어떤 곳인가', cards) == {'c1': 1.0, 'c2': 1.0, 'c3': 1.0}


def test_seed_cards_without_any_match_is_empty():
    assert seed_cards('전혀 상관없는 질문', WORLD.cards) == {}


def test_seed_cards_ignores_blank_titles_and_ignores_latin_case():
    cards = [Card(id='a', cardType='other', title='', text='x'), Card(id='k', cardType='character', title='Kael', text='y')]

    assert seed_cards('Where is KAEL now?', cards) == {'k': 1.0}


@pytest.mark.parametrize('title,query,seeded', [
    # 라틴 문자·숫자로 시작하거나 끝나는 제목은 그쪽 끝이 낱말 경계(앞뒤가 라틴 문자·숫자가 아님)여야 한다.
    ('Hat', 'what is it', False),
    ('Hat', 'the Hat fell', True),
    ('Hat', 'what a hat', True),  # 낱말 안쪽의 첫 일치를 지나 다음 일치를 찾는다.
    ('Hat', 'THE HAT FELL', True),
    ('Hat', 'Hat?', True),  # 문장 시작·끝과 문장 부호는 경계다.
    ('Hat', 'He said "Hat".', True),
    ('Hat', 'Hat을 썼다', True),  # 한글 조사는 라틴 낱말의 경계다.
    ('Hat', '모자Hat', True),
    ('Doe', 'what does it do', False),
    ('Doe', 'Doe came back', True),
    ('R2', 'R2D2 beeped', False),  # 숫자로 끝나는 제목도 경계를 요구한다.
    ('R2', 'R2 beeped', True),
    ('7', 'chapter 17', False),
    ('7', 'chapter 7 begins', True),
    ('A.B', 'aXb', False),  # 제목의 특수문자는 글자 그대로다.
    ('A.B', 'what about a.b?', True),
    ('C++', 'abc++', False),
    ('C++', 'abc++ or c++', True),
    # 한글 제목은 조사가 붙어도 맞도록 부분 일치다.
    ('카엘', '카엘이 말했다', True),
    ('카엘', '리라가 카엘에게 말했다', True),
    ('카엘', 'Kael카엘', True),
])
def test_seed_cards_finds_a_latin_title_only_at_word_boundaries(title, query, seeded):
    cards = [Card(id='c', cardType='character', title=title, text='소개')]

    assert seed_cards(query, cards) == ({'c': 1.0} if seeded else {})


@pytest.mark.parametrize('title,query,seeded', [
    ('Kael의 검', 'the Kael의 검을 들었다', True),
    ('Kael의 검', 'xKael의 검을 들었다', False),
    ('왕 A', '왕 A는 누구인가', True),
    ('왕 A', '왕 Ab는 누구인가', False),
])
def test_seed_cards_asks_for_a_boundary_only_at_the_latin_end_of_a_mixed_title(title, query, seeded):
    # 다른 카드가 제목으로 먼저 걸리게 해 BM25 대체 경로가 끼어들지 않게 한다.
    cards = [Card(id='c', cardType='other', title=title, text='소개'), Card(id='anchor', cardType='other', title='앵커', text='닻')]

    assert ('c' in seed_cards(f'{query} 앵커', cards)) is seeded


# --- rrf ----------------------------------------------------------------------------------------------------------------

def test_rrf_ranks_an_item_first_that_is_near_the_top_of_every_list():
    fused = rrf([['a', 'b', 'c'], ['a', 'c', 'd']])

    assert [ref for ref, _ in fused] == ['a', 'c', 'b', 'd']


def test_rrf_score_is_the_sum_of_one_over_k_plus_rank():
    assert rrf([['a', 'b'], ['b']]) == [('b', pytest.approx(1 / 62 + 1 / 61)), ('a', pytest.approx(1 / 61))]
    assert rrf([['a']], k=10) == [('a', pytest.approx(1 / 11))]


def test_rrf_counts_a_repeated_item_once_per_list_and_handles_no_lists():
    assert rrf([['a', 'a', 'b']]) == [('a', pytest.approx(1 / 61)), ('b', pytest.approx(1 / 62))]
    assert rrf([]) == [] and rrf([[]]) == []


# --- filter_for_character -----------------------------------------------------------------------------------------------

def test_filter_without_a_character_keeps_everything():
    items = [item('card:lira#soul'), item('relation:r-ls'), item('whatever')]

    assert filter_for_character(items, WORLD, None, 2) == (items, [])


def test_filter_keeps_the_characters_own_identity_soul_goal_and_episodes_up_to_the_base_episode():
    items = [item('card:kael#identity'), item('card:kael#soul'), item('card:kael#goal'), item('card:kael#ep00'), item('card:kael#ep01'),
             item('card:kael#ep03')]

    kept, gaps = filter_for_character(items, WORLD, 'kael', 2)

    assert refs(kept) == ['card:kael#identity', 'card:kael#soul', 'card:kael#goal', 'card:kael#ep00', 'card:kael#ep01']  # 00회차는 이야기 시작 전부터 아는 것
    assert gaps == []  # 미래 회차 기억은 '모르는 것'이지 '확인할 수 없는 것'이 아니다.
    assert 'card:kael#ep03' in refs(filter_for_character(items, WORLD, 'kael', 3)[0])


def test_filter_never_lets_another_characters_soul_goal_or_episodes_through():
    items = [item('card:lira#soul'), item('card:lira#goal'), item('card:lira#ep02'), item('card:lira#ep00')]

    assert filter_for_character(items, WORLD, 'kael', 99) == ([], [])


def test_filter_keeps_an_unrevealed_character_only_when_a_relation_links_them_to_the_character():
    items = [item('card:lira#identity'), item('card:sera#identity')]

    kept, gaps = filter_for_character(items, WORLD, 'kael', 2)

    assert refs(kept) == ['card:lira#identity']
    assert [g.ref for g in gaps] == ['card:sera#identity'] and gaps[0].reason
    assert refs(filter_for_character(items, WORLD, 'lira', 2)[0]) == ['card:lira#identity', 'card:sera#identity']


def test_filter_allows_a_card_that_needs_no_link_unless_it_is_revealed_later():
    world = with_card(WORLD, 'gate', revealFromEpisode=5)  # 성문(장소)은 5화부터 공개한다.
    items = [item('card:gate')]

    assert filter_for_character(items, WORLD, 'sera', 4) == (items, [])  # 공개 회차가 없는 장소는 누구나 안다.
    assert filter_for_character(items, world, 'sera', 4) == ([], [])
    assert filter_for_character(items, world, 'sera', 5) == (items, [])


HERO = Card(id='hero', cardType='character', title='가이', text='주인공', revealFromEpisode=1)


@pytest.mark.parametrize('card_type,needs_link', [('character', True), ('event', True), ('object', True), ('location', False),
                                                  ('rule', False), ('organization', False), ('ability', False), ('other', False)])
@pytest.mark.parametrize('link', [None, 'asserted', 'denied'])
def test_filter_asks_for_a_relation_only_for_character_event_and_object_cards(card_type, needs_link, link):
    # 사건·물건도 인물이 겪거나 가진 것이 아니면 아는지 확인할 수 없다. 관계 이름은 자유이고 연결돼 있으면 아는 것으로 본다. 부정 관계는 연결이 아니다.
    other = Card(id='x', cardType=card_type, title='대상', text='본문')
    relations = [] if link is None else [Relation(id='r', source='hero', target='x', label='아는 사이', polarity=link)]
    world = WorldSnapshot(worldId='w', episode=3, cards=[HERO, other], relations=relations)
    target = item('card:x#identity' if card_type == 'character' else 'card:x')

    kept, gaps = filter_for_character([target], world, 'hero', 3)

    allowed = not needs_link or link == 'asserted'
    assert (kept == [target]) is allowed
    assert gaps == ([] if allowed else [Gap(ref=target.ref, reason='연결된 관계가 없어 이 인물이 아는지 확인할 수 없음')])


@pytest.mark.parametrize('card_type', ['event', 'object'])
@pytest.mark.parametrize('linked', [False, True])
def test_filter_silently_drops_a_future_event_or_object_whether_or_not_it_is_linked(card_type, linked):
    other = Card(id='x', cardType=card_type, title='대상', text='본문', revealFromEpisode=9)
    relations = [Relation(id='r', source='hero', target='x', label='아는 사이')] if linked else []
    world = WorldSnapshot(worldId='w', episode=3, cards=[HERO, other], relations=relations)

    assert filter_for_character([item('card:x')], world, 'hero', 3) == ([], [])


def test_filter_blocks_a_card_revealed_in_the_future_even_when_linked():
    world = with_card(WORLD, 'lira', revealFromEpisode=4)

    assert filter_for_character([item('card:lira#identity')], world, 'kael', 3) == ([], [])
    assert refs(filter_for_character([item('card:lira#identity')], world, 'kael', 4)[0]) == ['card:lira#identity']


def test_filter_keeps_only_relations_that_have_the_character_as_an_endpoint():
    items = [item(f'relation:{r.id}') for r in RELATIONS]

    kept, gaps = filter_for_character(items, WORLD, 'kael', 2)

    assert refs(kept) == ['relation:r-kl', 'relation:r-kg']
    assert [g.ref for g in gaps] == ['relation:r-ls', 'relation:r-lc']
    assert refs(filter_for_character(items, WORLD, 'lira', 5)[0]) == ['relation:r-kl', 'relation:r-ls', 'relation:r-lc']


def test_filter_holds_back_a_relation_whose_other_card_is_not_revealed_yet():
    # 관계 문장에 상대 카드의 제목이 드러난다: 리라–왕관(5화부터)은 2화의 리라에게 쓰지 않고 gap으로 남긴다.
    items = [item('relation:r-lc'), item('relation:r-ls')]

    kept, gaps = filter_for_character(items, WORLD, 'lira', 2)

    assert refs(kept) == ['relation:r-ls']
    assert [g.ref for g in gaps] == ['relation:r-lc'] and gaps[0].reason
    assert refs(filter_for_character(items, WORLD, 'lira', 5)[0]) == ['relation:r-lc', 'relation:r-ls']
    # 인물 자신의 공개 회차는 관계를 막지 않는다(세라는 2화부터 공개지만 1화의 세라에게 리라와의 관계는 보인다).
    assert refs(filter_for_character([item('relation:r-ls')], WORLD.model_copy(update={'episode': 1}), 'sera', 1)[0]) == ['relation:r-ls']


def test_filter_fails_closed_on_a_relation_whose_other_card_is_not_in_the_snapshot():
    ghost = Relation(id='r-ghost', source='kael', target='ghost', label='?', direction=None)
    world = WORLD.model_copy(update={'relations': RELATIONS + [ghost]})

    kept, gaps = filter_for_character([item('relation:r-ghost')], world, 'kael', 2)

    assert kept == [] and [g.ref for g in gaps] == ['relation:r-ghost']


def test_filter_keeps_only_excerpts_that_name_the_character():
    items = [item('manuscript:m1', M1.quote), item('manuscript:m2', M2.quote)]

    kept, gaps = filter_for_character(items, WORLD, 'kael', 2)

    assert refs(kept) == ['manuscript:m1']
    assert [g.ref for g in gaps] == ['manuscript:m2']


@pytest.mark.parametrize('name,text,named', [
    ('Doe', 'he does not know', False),  # 이름이 낱말 안쪽에만 있으면 목격으로 보지 않는다(seed_cards와 같은 낱말 경계).
    ('Doe', 'Doe knows', True),
    ('Doe', 'he does not know. Doe left', True),
    ('Hat', 'what a day', False),
    ('Hat', 'The HAT fell', True),
    ('Hat', 'Hat을 썼다', True),  # 한글 조사는 라틴 이름의 경계다.
    ('카엘', '카엘이 성문 앞에 섰다', True),  # 한글 이름은 조사가 붙어도 맞도록 부분 일치다.
    ('카엘', '리라가 웃었다', False),
    ('  ', '아무 글', False),  # 이름이 빈 인물은 어떤 발췌도 확인할 수 없다.
])
def test_filter_asks_for_a_word_boundary_when_checking_that_an_excerpt_names_the_character(name, text, named):
    world = WorldSnapshot(worldId='w', episode=3, relations=[], cards=[Card(id='c', cardType='character', title=name, text='소개')])
    target = item('manuscript:m', text)

    kept, gaps = filter_for_character([target], world, 'c', 3)

    assert (kept == [target]) is named
    assert gaps == ([] if named else [Gap(ref='manuscript:m', reason='발췌에 이 인물이 나오지 않아 목격 여부를 확인할 수 없음')])


@pytest.mark.parametrize('ref', ['card:ghost#identity', 'card:kael#nonsense', 'card:kael#ep', 'card:kael#epx1',
                                 'card:kael#memory', 'card:lira#memory',  # MEMORY.md는 없어졌다(DEC-47)
                                 'relation:ghost', 'weird:1', 'no-colon', ''])
def test_filter_fails_closed_on_a_reference_it_cannot_resolve(ref):
    kept, gaps = filter_for_character([item(ref, '카엘')], WORLD, 'kael', 2)

    assert kept == [] and [g.ref for g in gaps] == [ref]


def test_filter_gaps_keep_item_order_and_the_input_is_not_changed():
    items = [item('relation:r-lc'), item('card:kael#identity'), item('card:sera#identity'), item('manuscript:m2', M2.quote)]

    kept, gaps = filter_for_character(items, WORLD, 'kael', 2)

    assert refs(items) == ['relation:r-lc', 'card:kael#identity', 'card:sera#identity', 'manuscript:m2']
    assert refs(kept) == ['card:kael#identity']
    assert [g.ref for g in gaps] == ['relation:r-lc', 'card:sera#identity', 'manuscript:m2']
    assert all(isinstance(g, Gap) for g in gaps)


def test_filter_for_an_unknown_character_is_an_error():
    with pytest.raises(ValueError):
        filter_for_character([item('card:gate')], WORLD, 'nobody', 2)


# --- recall -------------------------------------------------------------------------------------------------------------

QUERY = '세라와 리라는 왕의 비밀을 아는가'
# 인물 회상(DEC-64) 시험 세계: WORLD에 한 다리 밖의 장소(검은 숲)와 이어지지 않은 사건(연회)을 더했다. 카엘의 한 다리는 리라·성문이다.
FOREST = Card(id='forest', cardType='location', title='검은 숲', text='마을 서쪽의 어두운 숲이다.')
FEAST = Card(id='feast', cardType='event', title='연회', text='왕궁에서 열린 연회다.')
RECALL_WORLD = WORLD.model_copy(update={'cards': [*WORLD.cards, FOREST, FEAST]})


def test_stage_0_is_the_ppr_graph_only_with_cards_and_relations():
    result = recall(WORLD, None, 2, '카엘이 성문에서 뭘 했나', stage=0, manuscript=[M1], k=100)

    by_ref = {i.ref: i for i in result.items}
    assert result.stage == 0 and result.gaps == []
    assert {i.source for i in result.items} == {'graph'}
    assert [i.rank for i in result.items] == list(range(1, len(result.items) + 1))
    assert [i.score for i in result.items] == sorted((i.score for i in result.items), reverse=True)
    assert by_ref['card:kael#identity'].text == KAEL.text  # 인물 카드의 본문은 #identity 문서이며 본문 그대로다.
    assert by_ref['card:gate'].text == GATE.text
    assert by_ref['relation:r-kl'].text == '카엘 ↔ 리라: 남매'
    assert by_ref['relation:r-kg'].text == '카엘의 근무지: 성문'  # 'A → B 「관계명」'은 'B는 A의 관계명'으로 읽는다(DEC-54)
    assert not [r for r in by_ref if '#soul' in r or '#goal' in r or '#ep' in r or r.startswith('manuscript:')]
    assert result.items[0].score > 1 / 61  # 0단계 점수는 RRF가 아니라 PPR 점수 그대로다.


def test_recall_defaults_are_stage_3_no_manuscript_and_eight_items():
    result = recall(WORLD, None, 2, '카엘 리라 세라 왕관 성문 왕의 비밀')

    assert result.stage == 3 and len(result.items) == 8 and result.gaps == []
    assert {i.source for i in result.items} <= {'graph', 'bm25'}


def test_stage_0_ranks_the_seed_card_first_and_cuts_to_k():
    result = recall(WORLD, None, 2, '카엘이 성문에서 뭘 했나', stage=0, k=3)

    assert len(result.items) == 3 and result.items[0].ref in {'card:kael#identity', 'card:gate'}


def test_stage_1_adds_the_manuscript_excerpts_in_the_order_given():
    stage0 = recall(WORLD, None, 2, '카엘이 성문에서 뭘 했나', stage=0, k=100)
    stage1 = recall(WORLD, None, 2, '카엘이 성문에서 뭘 했나', stage=1, manuscript=[M2, M1], k=100)

    manuscript = [i for i in stage1.items if i.source == 'manuscript']
    assert [(i.ref, i.text) for i in manuscript] == [('manuscript:m2', M2.quote), ('manuscript:m1', M1.quote)]
    assert set(refs(stage0.items)) <= set(refs(stage1.items))


def test_stage_2_adds_bm25_documents_the_graph_cannot_reach_and_rewards_agreement():
    kwargs = dict(manuscript=[M2], k=100)
    stage1 = {i.ref: i for i in recall(WORLD, None, 2, '왕의 비밀', stage=1, **kwargs).items}
    stage2 = {i.ref: i for i in recall(WORLD, None, 2, '왕의 비밀', stage=2, **kwargs).items}

    assert 'card:lira#goal' not in stage1 and stage2['card:lira#goal'].source == 'bm25'
    assert stage2['card:kael#ep03'].text == KAEL.episodes[3]
    assert stage2['card:crown'].source == 'graph'  # 처음 찾은 방식으로 표시한다.
    assert stage2['card:crown'].score > stage1['card:crown'].score  # 그래프와 BM25가 함께 올린 항목은 점수가 높다.


def test_stages_zero_to_two_accumulate():
    kwargs = dict(manuscript=[M1, M2, M3], k=100)
    stage = [set(refs(recall(WORLD, 'kael', 2, QUERY, stage=n, **kwargs).items)) for n in range(3)]

    assert stage[0] < stage[1] < stage[2]


def test_stage_3_for_a_character_pools_one_hop_non_character_cards_and_excerpts_but_not_the_characters_own_documents(fake_encoder):
    fake_encoder()

    result = recall(RECALL_WORLD, 'kael', 2, '카엘 리라 성문 검은 숲 연회 세라 왕관', stage=3, manuscript=[M1, M2, M3], k=100)

    # 한 다리 이웃(리라·성문)과 그 관계, 관계로 이어지지 않아도 되는 비인물 카드(검은 숲), 그 인물 이름이 나오는 원고 발췌만 든다.
    assert set(refs(result.items)) == {'card:lira#identity', 'card:gate', 'relation:r-kl', 'relation:r-kg', 'card:forest', 'manuscript:m1'}
    # 인물 자신의 문서는 입력의 known에 따로 있어 순위에 들지 않는다. 한 다리 밖 인물·관계, 미공개 카드, 기준 회차 뒤 발췌도 후보가 아니다.
    assert not any(ref.startswith('card:kael') for ref in refs(result.items))
    assert not set(refs(result.items)) & {'card:sera#identity', 'relation:r-ls', 'relation:r-lc', 'card:crown', 'manuscript:m2', 'manuscript:m3'}


def test_stage_3_fills_k_with_allowed_items_after_filtering_and_renumbers_ranks(fake_encoder):
    fake_encoder()
    result = recall(WORLD, 'kael', 2, QUERY, stage=3, manuscript=[M1, M2], k=3)

    assert [i.rank for i in result.items] == [1, 2, 3]
    assert not {i.ref for i in result.items} & {'card:lira#goal', 'card:sera#identity', 'relation:r-ls', 'manuscript:m2'}
    assert [i.score for i in result.items] == sorted((i.score for i in result.items), reverse=True)


def test_stage_3_gaps_are_the_blocked_candidates_the_question_matched(fake_encoder):
    fake_encoder()
    ring = Card(id='ring', cardType='object', title='반지', text='은으로 만든 반지다.')
    toward_crown = Relation(id='r-kc', source='kael', target='crown', label='탐냄', direction='directed')
    world = RECALL_WORLD.model_copy(update={'cards': [*RECALL_WORLD.cards, ring], 'relations': [*RECALL_WORLD.relations, toward_crown]})

    result = recall(world, 'kael', 2, '연회 왕관 리라가 비밀 문서를 숨겼다', stage=3, manuscript=[M1, M2], k=100)

    gaps = {g.ref: g.reason for g in result.gaps}
    # 질문과 낱말이 맞았지만 아는지 확인할 수 없어 뺀 것: 이어지지 않은 사건 카드, 상대가 미공개인 관계, 그 인물 이름이 없는 발췌.
    assert set(gaps) == {'card:feast', 'relation:r-kc', 'manuscript:m2'} and all(gaps.values())
    # 질문과 맞지 않은 막힌 후보(반지)와 조용히 빠지는 미공개 카드는 gap이 아니다.
    assert not set(refs(result.items)) & {'card:feast', 'relation:r-kc', 'card:ring', 'card:crown', 'manuscript:m2'}
    assert '왕관' not in ' '.join(i.text for i in result.items)


def test_stage_3_drops_excerpts_from_after_the_base_episode_for_a_character_but_not_for_the_main_agent(fake_encoder):
    fake_encoder()
    character = recall(WORLD, 'kael', 2, '카엘 왕의 비밀', manuscript=[M3], k=100)
    main = recall(WORLD, None, 2, '카엘 왕의 비밀', manuscript=[M3], k=100)

    assert 'manuscript:m3' not in refs(character.items) and 'manuscript:m3' not in [g.ref for g in character.gaps]
    assert 'manuscript:m3' in refs(main.items)


@pytest.mark.parametrize('kind,reason', [('relationship', 'relationship_current_not_episode'), ('setting', 'setting_via_retrieval')])
@pytest.mark.parametrize('excerpt_episode', [1, 3, 9])
def test_stage_3_uses_only_manuscript_excerpts_and_leaves_the_others_as_gaps(fake_encoder, kind, reason, excerpt_episode):
    fake_encoder()
    # Retrieval은 현재 Neo4j 관계(relationship)·설정(setting) 발췌도 돌려주고 episode에는 기준 회차를 적는다. 시점을 보증할 수 없어 쓰지 않는다.
    leaked = Excerpt(id='r', episode=excerpt_episode, kind=kind, quote='카엘 → 리라: 10화의 배신')

    result = recall(WORLD, 'kael', 3, '카엘과 리라의 관계', manuscript=[leaked, M1], k=100)

    assert 'manuscript:r' not in refs(result.items)
    assert '10화의 배신' not in ' '.join(i.text for i in result.items)
    assert 'manuscript:m1' in refs(result.items)  # 원고 발췌는 그대로 쓴다.
    assert Gap(ref='manuscript:r', reason=reason) in result.gaps
    # 순위에 들지 않은 발췌라 k로 자르는 윈도우와 무관하게 늘 gap으로 남는다.
    assert Gap(ref='manuscript:r', reason=reason) in recall(WORLD, 'kael', 3, '카엘과 리라의 관계', manuscript=[leaked, M1], k=1).gaps


def test_non_manuscript_excerpts_stay_in_the_stages_that_do_not_filter_for_a_character():
    relationship = Excerpt(id='r', episode=3, kind='relationship', quote='카엘 → 리라: 10화의 배신')

    assert 'manuscript:r' in refs(recall(WORLD, 'kael', 3, '카엘', stage=2, manuscript=[relationship], k=100).items)
    assert 'manuscript:r' in refs(recall(WORLD, None, 3, '카엘', manuscript=[relationship], k=100).items)


def test_stage_3_does_not_show_the_title_of_an_unrevealed_card_through_a_relation(fake_encoder):
    fake_encoder()
    result = recall(WORLD, 'lira', 2, '리라가 훔친 것', k=100)

    assert 'relation:r-lc' not in refs(result.items)
    assert '왕관' not in ' '.join(i.text for i in result.items)
    assert 'relation:r-lc' in [g.ref for g in result.gaps]
    assert 'relation:r-ls' in refs(result.items)  # 이미 공개된 상대(세라)와의 관계는 그대로 쓴다.


def test_stage_3_does_not_pool_a_denied_relation_and_does_not_treat_it_as_a_connection(fake_encoder):
    fake_encoder()
    denied = Relation(id='r-ks', source='kael', target='sera', label='동료', direction='symmetric', polarity='denied')
    world = WORLD.model_copy(update={'relations': RELATIONS + [denied]})

    result = recall(world, 'kael', 2, '세라는 카엘의 동료인가', k=100)

    # 부정 관계는 후보가 아니고(자기 관계 줄은 character_view가 따로 싣는다) 이어 준 것으로 치지도 않아 세라 카드는 후보가 아니다.
    assert not {'relation:r-ks', 'card:sera#identity'} & (set(refs(result.items)) | {g.ref for g in result.gaps})


@pytest.mark.parametrize('direction,label,expected', [('directed', '스승', '카엘의 스승: 리라 아님'),
                                                      ('directed', '', '카엘 → 리라 아님'),
                                                      ('symmetric', '남매', '카엘 ↔ 리라: 남매 아님'),
                                                      (None, '동료', '카엘 — 리라: 동료 아님'),
                                                      (None, '', '카엘 — 리라 아님')])
def test_a_denied_relation_item_shows_the_negation(direction, label, expected):
    world = WorldSnapshot(worldId='w', episode=1, cards=[KAEL, LIRA], relations=[
        Relation(id='r', source='kael', target='lira', label=label, direction=direction, polarity='denied')])

    assert {i.ref: i.text for i in recall(world, None, 1, '카엘', stage=0, k=100).items}['relation:r'] == expected


@pytest.mark.parametrize('direction,label,expected', [('directed', '스승', '카엘의 스승: 리라'), ('directed', '', '카엘 → 리라'),
                                                      ('symmetric', '남매', '카엘 ↔ 리라: 남매'), (None, '동료', '카엘 — 리라: 동료'), (None, '', '카엘 — 리라')])
def test_a_relation_item_reads_as_the_target_is_the_sources_label(direction, label, expected):
    # 관계 'A → B 「관계명」'은 화면(DEC-54)처럼 'B는 A의 관계명'으로 읽힌다. 'A → B: 관계명'은 'A가 B의 관계명'으로도 읽혀 반대일 수 있었다.
    world = WorldSnapshot(worldId='w', episode=1, cards=[KAEL, LIRA], relations=[
        Relation(id='r', source='kael', target='lira', label=label, direction=direction)])

    assert {i.ref: i.text for i in recall(world, None, 1, '카엘', stage=0, k=100).items}['relation:r'] == expected


def test_a_denied_relation_carries_no_ppr_mass_but_stays_a_relation_item():
    cards = [Card(id='a', cardType='character', title='가이', text='가이 소개'),
             Card(id='b', cardType='character', title='나이', text='나이 소개')]

    def stage0(polarity):
        world = WorldSnapshot(worldId='w', episode=1, cards=cards, relations=[
            Relation(id='r', source='a', target='b', label='스승', direction='directed', polarity=polarity)])
        return {i.ref: i.text for i in recall(world, None, 1, '가이', stage=0, k=100).items}

    assert 'card:b#identity' in stage0('asserted')
    denied = stage0('denied')
    assert 'card:b#identity' not in denied  # 부정 관계로는 이웃에 닿지 않는다.
    assert denied['relation:r'] == '가이의 스승: 나이 아님'


def test_stage_3_without_a_character_is_the_main_agent_view_and_filters_nothing():
    kwargs = dict(manuscript=[M1, M2, M3], k=100)

    main = recall(WORLD, None, 2, '왕의 비밀', **kwargs)

    assert main.stage == 3 and main.gaps == []
    assert main.items == recall(WORLD, None, 2, '왕의 비밀', stage=2, **kwargs).items


def test_stage_3_refuses_a_snapshot_whose_relations_are_newer_than_the_character_episode(fake_encoder):
    fake_encoder()
    later = WORLD.model_copy(update={'episode': 5})

    with pytest.raises(ValueError):
        recall(later, 'kael', 2, '카엘')
    recall(later, None, 2, '카엘')
    recall(later, 'kael', 2, '카엘', stage=2)
    recall(WORLD.model_copy(update={'episode': 1}), 'kael', 2, '카엘')  # 더 이른 시점의 관계는 덜 알려 줄 뿐이라 허용한다.


def test_recall_for_an_unknown_character_or_an_unknown_stage_is_an_error():
    with pytest.raises(ValueError):
        recall(WORLD, 'nobody', 2, '카엘')
    with pytest.raises(ValidationError):
        recall(WORLD, None, 2, '카엘', stage=4)


def test_blank_query_has_no_graph_or_bm25_hits_but_keeps_the_manuscript_ranking():
    assert recall(WORLD, None, 2, '   ', stage=0).items == []
    assert refs(recall(WORLD, None, 2, '   ', stage=2, manuscript=[M1], k=100).items) == ['manuscript:m1']


def test_episode_documents_are_named_with_a_two_digit_episode_number():
    world = WorldSnapshot(worldId='w', episode=1, cards=[
        Card(id='c', cardType='character', title='가이', text='소개', episodes={5: '다섯 번째 기억 용사', 100: '백 번째 기억 용사'})], relations=[])

    assert set(refs(recall(world, None, 1, '용사', stage=2, k=100).items)) == {'card:c#ep05', 'card:c#ep100'}


def test_blank_documents_and_relations_to_unknown_cards_are_not_items():
    world = WorldSnapshot(worldId='w', episode=1, cards=[
        Card(id='a', cardType='character', title='가이', text='', soul='  ', goal='기억 용사'),
        Card(id='b', cardType='location', title='성', text='성 용사')],
        relations=[Relation(id='r1', source='a', target='b', label='살다', direction=None),
                   Relation(id='r2', source='a', target='ghost', label='?', direction='directed')])

    result = recall(world, None, 1, '가이 용사', stage=2, k=100)

    assert set(refs(result.items)) == {'card:a#goal', 'card:b', 'relation:r1'}
    assert {i.ref: i.text for i in result.items}['relation:r1'] == '가이 — 성: 살다'


# --- 인물 회상(DEC-64) ---------------------------------------------------------------------------------------------------

def test_stage_3_fuses_bm25_and_the_card_cosine_with_rrf(fake_encoder):
    # 손으로 센 순위: BM25는 [베타, 알파], 코사인은 [감마, 알파, 베타]다. RRF(k=60): 베타 1/61+1/63 > 알파 2/62 > 감마 1/61.
    cards = [Card(id='a', cardType='character', title='가이아', text='가이아 소개'),
             Card(id='alpha', cardType='location', title='Alpha', text='sword hero'),
             Card(id='beta', cardType='location', title='Beta', text='magic hero'),
             Card(id='gamma', cardType='location', title='Gamma', text='beast')]
    by_name = {'Alpha': [0.6, 0.8], 'Beta': [0.0, 1.0], 'Gamma': [1.0, 0.0]}
    fake_encoder(lambda text: next((vector for name, vector in by_name.items() if name in text), [1.0, 0.0]))

    result = recall(WorldSnapshot(worldId='w', episode=1, cards=cards, relations=[]), 'a', 1, 'hero magic', k=100)

    assert refs(result.items) == ['card:beta', 'card:alpha', 'card:gamma']
    assert [i.score for i in result.items] == pytest.approx([1 / 61 + 1 / 63, 2 / 62, 1 / 61])
    assert [i.rank for i in result.items] == [1, 2, 3]


def test_stage_3_counts_the_characters_own_documents_in_the_bm25_statistics_and_nothing_outside_the_pool(fake_encoder):
    # 모든 문서가 두 낱말이라 idf만 순위를 가른다. 후보 안(인물 자신의 문서 포함)에서 alpha는 2개, beta는 3개 문서에 있어 알파 카드가 이긴다.
    # 인물 자신의 문서가 통계에서 빠지거나 후보 밖 문서(미공개 카드·이웃의 SOUL·인물 자신의 기준 회차 뒤 기억)가 들어오면 df가 같아져
    # (동점은 후보 순서) 베타 카드가 이긴다.
    fake_encoder()
    cards = [Card(id='a', cardType='character', title='Aya', text='alpha', soul='beta', goal='beta', episodes={5: 'alpha'}),
             Card(id='nia', cardType='character', title='Nia', text='intro', soul='alpha'),
             Card(id='y', cardType='location', title='Ycard', text='beta'),
             Card(id='x', cardType='location', title='Xcard', text='alpha'),
             Card(id='hid', cardType='location', title='Hid', text='alpha', revealFromEpisode=9)]
    world = WorldSnapshot(worldId='w', episode=1, cards=cards, relations=[Relation(id='r', source='a', target='nia', label='', direction='directed')])

    result = recall(world, 'a', 1, 'alpha beta', k=100)

    assert refs(result.items) == ['card:x', 'card:y', 'card:nia#identity', 'relation:r']


def test_stage_3_adds_documents_only_the_vector_finds(fake_encoder):
    # 질문과 낱말이 하나도 겹치지 않아도 벡터가 가까운 카드는 든다(BM25는 못 찾는다). 벡터가 찾은 설정도 화면 라벨 '설정 본문'인 bm25다.
    fake_encoder(lambda text: [1.0, 0.0] if 'XYZ' in text or '숲' in text else [0.0, 1.0])

    result = recall(RECALL_WORLD, 'kael', 2, 'XYZ', k=100)

    assert result.items[0].ref == 'card:forest' and result.items[0].score == pytest.approx(1 / 61)
    assert {i.source for i in result.items} == {'bm25'}


def test_stage_3_embeds_only_the_pooled_card_and_relation_documents_never_excerpts_and_only_once(fake_encoder):
    encoder = fake_encoder()

    recall(RECALL_WORLD, 'kael', 2, '성문', manuscript=[M1], k=100)
    first = len(encoder.calls)
    recall(RECALL_WORLD, 'kael', 2, '리라', manuscript=[M1], k=100)

    passages = {text.removeprefix('passage: ') for batch in encoder.calls for text in batch if text.startswith('passage: ')}
    assert passages == {'리라 마법사 견습생이다.', '성문 북쪽 성문이다. 밤에는 닫힌다.', '검은 숲 마을 서쪽의 어두운 숲이다.',
                        '카엘 ↔ 리라: 남매\n', '카엘의 근무지: 성문\n'}  # 인물 자신의 문서·원고 발췌·한 다리 밖 인물은 임베딩하지 않는다
    assert len(encoder.calls) == first + 1 and encoder.calls[-1][0].startswith('query: ')  # 두 번째 질문은 질문만 인코딩한다


def test_stage_3_does_not_walk_the_graph(monkeypatch, fake_encoder):
    fake_encoder()
    boom = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError('인물 회상은 PPR을 쓰지 않는다'))  # noqa: E731
    for name in ('_walk', 'seed_cards', '_graph'):
        monkeypatch.setattr(novelbrain, name, boom)

    assert recall(RECALL_WORLD, 'kael', 2, '카엘 성문', manuscript=[M1], k=100).items


def test_stage_3_without_query_terms_finds_nothing_and_needs_no_model(fake_encoder):
    encoder = fake_encoder()

    for query in ('   ', '...'):
        assert recall(RECALL_WORLD, 'kael', 2, query, manuscript=[M1], k=100).items == []
    assert encoder.calls == []


def test_the_narrator_and_the_earlier_stages_need_no_embedding_model(fake_encoder):
    encoder = fake_encoder()

    recall(WORLD, None, 2, '카엘 성문', manuscript=[M1], k=100)
    recall(WORLD, None, 2, '카엘 성문', stage=2, manuscript=[M1], k=100)
    recall(WORLD, 'kael', 2, '카엘 성문', stage=2, manuscript=[M1], k=100)

    assert encoder.calls == []


@pytest.mark.parametrize(('error', 'status', 'message'), [
    (RuntimeError('encoding failed'), 503, '로컬 원고 임베딩을 실행할 수 없습니다.'),
    (ValueError('too long'), 422, '원고 임베딩 입력 한도 초과'),
])
def test_stage_3_reports_encoder_failures_and_does_not_fall_back_to_bm25(monkeypatch, fake_encoder, error, status, message):
    from app.story_qa.errors import StoryQaFailure

    encoder = fake_encoder()
    monkeypatch.setattr(encoder, 'encode', lambda texts: (_ for _ in ()).throw(error))

    with pytest.raises(StoryQaFailure, match=message) as failure:
        recall(RECALL_WORLD, 'kael', 2, '카엘 성문', manuscript=[M1], k=100)
    assert failure.value.status == status


def test_stage_3_reports_a_missing_model_directory(monkeypatch):
    from app.story_qa import service as story_qa
    from app.story_qa.errors import StoryQaFailure

    monkeypatch.delenv('MANUSCRIPT_EMBEDDING_MODEL_DIR', raising=False)
    story_qa.get_encoder.cache_clear()
    with pytest.raises(StoryQaFailure, match='로컬 원고 임베딩을 실행할 수 없습니다.') as failure:
        recall(RECALL_WORLD, 'kael', 2, '카엘 성문', k=100)
    assert failure.value.status == 503


def _hash_vector(text):
    """E5 접두어를 뗀 글의 낱말(NovelBrain 토큰)을 64칸에 해시해 센 벡터. 첫 칸은 영벡터를 피하는 상수다."""
    vector = [1.0] + [0.0] * 64
    for token in tokenize(text.partition(': ')[2]):
        vector[1 + zlib.crc32(token.encode()) % 64] += 1.0
    return vector


def _slow_character_recall(world, actor, episode, query, manuscript, k, embed) -> RecallResult:
    """후보를 손으로 모으고 공개 함수(bm25_rank·rrf·filter_for_character)로 줄 세운 느린 기준(DEC-64). recall과 항목·gaps·stage가 같아야 한다."""
    if world.episode > episode:
        raise ValueError('관계 스냅샷이 인물의 기준 회차보다 늦은 시점입니다.')
    by_id = {c.id: c for c in world.cards}
    if actor not in by_id:
        raise ValueError('세계관에 없는 인물입니다.')
    kinds = {'relationship': 'relationship_current_not_episode', 'setting': 'setting_via_retrieval'}
    skipped = [Gap(ref=f'manuscript:{e.id}', reason=kinds[e.kind]) for e in manuscript if e.kind != 'manuscript']
    excerpts = [e for e in manuscript if e.kind == 'manuscript' and e.episode <= episode]
    shown = [c for c in world.cards if c.revealFromEpisode is None or c.revealFromEpisode <= episode]
    near_relations = [r for r in world.relations if r.polarity == 'asserted' and actor in (r.source, r.target) and r.source in by_id and r.target in by_id]
    near = {actor} | {end for r in near_relations for end in (r.source, r.target)}
    rows = []  # (ref, 검색 문서, 항목 본문): 한 다리 카드 → 한 다리 관계 → 그 밖의 비인물 카드 → 원고 발췌

    def add(ref, title, text):
        if text.strip():
            rows.append((ref, f'{title} {text}', text))

    for c in shown:
        if c.id in near:
            add(f'card:{c.id}#identity' if c.cardType == 'character' else f'card:{c.id}', c.title, c.text)
            if c.id == actor and c.cardType == 'character':
                add(f'card:{c.id}#soul', c.title, c.soul)
                add(f'card:{c.id}#goal', c.title, c.goal)
                for n, text in sorted(c.episodes.items()):
                    if n <= episode:
                        add(f'card:{c.id}#ep{n:02d}', c.title, text)
    for r in near_relations:
        said = novelbrain.relation_text(r, by_id)
        rows.append((f'relation:{r.id}', f'{said}\n{r.body}', said))
    for c in shown:
        if c.id not in near and c.cardType != 'character':
            add(f'card:{c.id}', c.title, c.text)
    for e in excerpts:
        if f'manuscript:{e.id}' not in {ref for ref, _, _ in rows}:
            rows.append((f'manuscript:{e.id}', e.quote, e.quote))
    if not tokenize(query):
        return RecallResult(items=[], gaps=skipped, stage=3)
    verdict = {}
    for ref, _, body in rows:
        kept, gaps = filter_for_character([RecallItem(ref=ref, source='bm25', text=body, rank=1, score=0.0)], world, actor, episode)
        verdict[ref] = (bool(kept), gaps[0].reason if gaps else '')
    pool = [ref for ref, _, _ in rows if verdict[ref][0] and ref.partition('#')[0] != f'card:{actor}']
    hits = bm25_rank(query, [(ref, doc) for ref, doc, _ in rows])  # idf·평균 길이는 필터 전 후보 전체(인물 자신의 문서 포함)
    bm25 = [ref for ref, _ in hits if ref in pool]

    def cosine(left, right):
        return sum(a * b for a, b in zip(left, right)) / (math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right)))

    asked = embed('query: ' + query)
    docs = {ref: doc for ref, doc, _ in rows}
    by_cosine = {ref: cosine(asked, array('f', embed('passage: ' + docs[ref]))) for ref in pool if not ref.startswith('manuscript:')}
    vector = sorted(by_cosine, key=lambda ref: -by_cosine[ref])
    body = {ref: text for ref, _, text in rows}
    items = [RecallItem(ref=ref, source='manuscript' if ref.startswith('manuscript:') else 'bm25', text=body[ref], rank=n, score=score)
             for n, (ref, score) in enumerate(rrf([bm25, vector])[:k], 1)]
    return RecallResult(items=items, gaps=[Gap(ref=ref, reason=verdict[ref][1]) for ref, _ in hits if verdict[ref][1]] + skipped, stage=3)


def test_stage_3_for_a_character_matches_a_slow_ranking_from_public_functions(fake_encoder):
    fake_encoder(_hash_vector)
    world = _synthetic_world()
    excerpts = [
        Excerpt(id='seen', episode=2, quote='영웅이 성문 앞에서 Doe를 불렀다.'),
        Excerpt(id='later', episode=5, quote='영웅이 나중에 왔다.'),
        Excerpt(id='hidden', episode=2, kind='setting', quote='비밀 설정'),
        Excerpt(id='rel', episode=2, kind='relationship', quote='영웅의 관계'),
        Excerpt(id='other', episode=1, quote='아무도 없는 골목.'),
    ]
    queries = ['Doe가 영웅에게 말했다', 'see Hero now', 'Heroic tale', 'he does not know', '성문 앞에서', '수정구는 어디에 있나', '   ', '사람1과 N00', '대관식 목격']
    for query in queries:
        for actor in ('doe', 'yeong', 'heroic', 'x0'):
            for k in (1, 3, 8, 10**6):
                got = recall(world, actor, 3, query, 3, excerpts, k)
                expected = _slow_character_recall(world, actor, 3, query, excerpts, k, _hash_vector)
                assert _recall_signature(got) == _recall_signature(expected), (query, actor, k)


# --- recall 추적(DEC-58) ------------------------------------------------------------------------------------------------

def test_recall_traces_its_question_and_only_the_ids_scores_and_card_titles_of_what_it_found(spans, fake_encoder):
    fake_encoder()
    result = recall(WORLD, 'kael', 2, QUERY, stage=3, manuscript=[M1, M2], k=100)

    [span] = named(spans, 'novelbrain.recall')
    traced = shown(span, 'output')
    by_ref = {e['ref']: e for e in traced['recalled']}
    assert span.attributes['langfuse.observation.type'] == 'retriever'
    assert shown(span, 'input') == {'actor_id': 'kael', 'episode': 2, 'stage': 3, 'query': QUERY}
    assert traced['count'] == len(result.items) and [(e['ref'], e['score']) for e in traced['recalled']] == [(i.ref, i.score) for i in result.items]
    assert {k: v for k, v in by_ref['card:lira#identity'].items() if k != 'score'} == {'ref': 'card:lira#identity', 'card_id': 'lira', 'title': '리라'}
    assert set(by_ref['relation:r-kl']) == set(by_ref['manuscript:m1']) == {'ref', 'score'}  # 카드가 아닌 항목은 id와 점수뿐이다
    assert not [i.text for i in result.items if i.text in str(traced)]  # 카드·관계·원고 본문은 남기지 않는다


def test_recall_for_the_narrator_traces_no_actor_and_names_a_plain_card_by_its_title(spans):
    recall(WORLD, None, 2, '카엘이 성문에서 뭘 했나', stage=0, k=100)

    [span] = named(spans, 'novelbrain.recall')
    gate = next(e for e in shown(span, 'output')['recalled'] if e['ref'] == 'card:gate')
    assert shown(span, 'input') == {'actor_id': None, 'episode': 2, 'stage': 0, 'query': '카엘이 성문에서 뭘 했나'}
    assert (gate['card_id'], gate['title']) == ('gate', '성문')


def test_recall_traces_only_the_first_500_characters_of_the_query(spans):
    recall(WORLD, None, 2, '카엘 ' * 300, stage=0)

    [span] = named(spans, 'novelbrain.recall')
    assert shown(span, 'input')['query'] == ('카엘 ' * 300)[:500]


def test_a_failed_recall_marks_its_span_as_an_error_and_still_raises(spans):
    with pytest.raises(ValueError):
        recall(WORLD, 'nobody', 2, '카엘')

    [span] = named(spans, 'novelbrain.recall')
    assert (span.attributes['langfuse.observation.level'], span.attributes['langfuse.observation.status_message']) == ('ERROR', 'ValueError')
    assert 'langfuse.observation.output' not in span.attributes


def test_paragraph_groups_are_slices_of_the_original_including_the_blank_line():
    from app.novelbrain import service

    body = '카엘은 왔다.\n\n리라는 떠났다.'
    assert service._paragraphs(body) == [body]
    long = '가' * 1500
    assert service._paragraphs(long) == [long[:1000], long[1000:]]
    assert all(chunk in long for chunk in service._paragraphs(long))


def test_manuscript_search_ranks_the_named_paragraph_drops_later_episodes_and_reuses_the_cache(monkeypatch):
    from app.novelbrain import service

    service._MANUSCRIPTS.clear()
    hit = '흰할만이 웃었다. ' + ('가' * 700)
    miss = '바람만 분다. ' + ('나' * 700)
    later = '흰할만의 배신. ' + ('다' * 700)
    rows = [{'number': 2, 'versionId': 'v2', 'title': '2화', 'body': f'{miss}\n\n{hit}'},
            {'number': 9, 'versionId': 'v9', 'title': '9화', 'body': later}]
    calls = []
    real = service._paragraphs

    def spy(body):
        calls.append(body)
        return real(body)

    monkeypatch.setattr(service, '_paragraphs', spy)
    first = manuscript_passages('cache-work', rows, 3, '흰할만')
    second = manuscript_passages('cache-work', rows, 3, '흰할만')
    manuscript_passages('cache-work', [{**rows[0], 'versionId': 'v3'}], 3, '흰할만')
    assert '흰할만' in first[0]['text'] and all(item['episode'] <= 3 and '배신' not in item['text'] for item in first)
    assert first == second and len(calls) == 2  # 같은 versionId 묶음은 한 번만 자르고, 판본이 바뀌면 다시 자른다


def test_context_keeps_a_large_world_inside_the_budget_and_a_small_world_whole(monkeypatch, fake_encoder):
    from app.content_mcp import service as content_mcp
    from app.novelbrain.service import episode_settings

    fake_encoder()
    who = Card(id='who', cardType='character', title='흰할만', text='주인공.', episodes={1: '1화의 약속', 200: '200화의 배신'}, revealFromEpisode=1)
    ally = Card(id='ally', cardType='character', title='나루', text='흰할만의 동료', revealFromEpisode=1)
    later = Card(id='later', cardType='location', title='나중', text='SPOILER_FUTURE_CARD', revealFromEpisode=200)
    pads = [Card(id=f'pad{i}', cardType='location', title=f'빈{i}', text='무관한 설정. ' + ('가' * 2000)) for i in range(40)]
    world = WorldSnapshot(worldId='w', episode=3, cards=[who, ally, later, *pads],
                          relations=[Relation(id='rw', source='who', target='ally', label='동료'),
                                     Relation(id='rlater', source='who', target='later', label='간다')])
    hit = '흰할만이 웃었다. ' + ('가' * 700)
    rows = [{'number': 2, 'versionId': 'v2', 'title': '2화', 'body': hit},
            {'number': 9, 'versionId': 'v9', 'title': '9화', 'body': '9화 초안이 아닌 발행본의 배신'}]
    monkeypatch.setattr(content_mcp, 'call', lambda tool, args: rows if tool == 'work_manuscript_read' else [])
    fitted = context('bulk-work', 3, '흰할만', 60_000, world=world, manuscripts='word')
    assert fitted is not None
    settings, excerpts, gaps, info = fitted
    blob = json.dumps({'settings': settings, 'excerpts': excerpts}, ensure_ascii=False)
    refs = {item['ref'] for item in settings}
    assert len(blob) <= 60_000 and 'card:who' in refs and 'relation:rw' in refs and 'card:later' not in refs
    assert any('흰할만이 웃었다' in item['text'] for item in excerpts)
    assert all('200화의 배신' not in item['text'] and 'SPOILER_FUTURE_CARD' not in item['text'] for item in settings)
    assert all(item['episode'] <= 3 and '배신' not in item['text'] for item in excerpts) and gaps and info['published'] == 1

    monkeypatch.setattr(content_mcp, 'call', lambda tool, args: [] if tool == 'work_manuscript_read' else [])
    small = context('small-work', 2, '카엘', 60_000, world=WORLD)
    assert small is not None and {item['ref'] for item in small[0]} == {item['ref'] for item in episode_settings(WORLD, 2)} and small[2] == []


def _found(*excerpts):
    from app.retrieval.models import RetrievalResult

    return RetrievalResult(status='found', excerpts=list(excerpts), gaps=[], steps=[],
                           coverage={'expected': [{'number': item.episode, 'versionId': 'v'} for item in excerpts],
                                     'withVerifiedExcerpt': [], 'withoutVerifiedExcerpt': []})


def test_context_uses_retrieval_excerpts_when_a_scope_token_is_present(monkeypatch):
    from app.content_mcp import service as content_mcp
    from app.retrieval import service as retrieval

    calls, reads = [], []

    def retrieve(scope, question):
        calls.append((scope.scopeToken, question))
        return _found(Excerpt(id='old', episode=2, quote='2화 문장'), Excerpt(id='now', episode=3, quote='카엘은 왔다.'),
                      Excerpt(id='later', episode=9, quote='나중 회차'), Excerpt(id='set', episode=3, quote='설정 문장', kind='setting'))

    monkeypatch.setattr(retrieval, 'retrieve', retrieve)
    monkeypatch.setattr(content_mcp, 'call', lambda tool, args: reads.append(tool) or [])
    monkeypatch.setattr(content_mcp, 'linked_world', lambda work_id, episode: None)
    fitted = context('w', 3, '이어서 써줘', 60_000, scope={'scopeToken': 'tok'})
    assert calls == [('tok', '이어서 써줘')] and reads == [] and fitted is not None
    texts = [item['text'] for item in fitted[1]]
    assert '카엘은 왔다.' in texts and '나중 회차' not in texts and '설정 문장' not in texts
    assert all(item['ref'].startswith('manuscript:') and item['episode'] <= 3 for item in fitted[1])


def test_context_pins_the_latest_in_range_excerpt_when_search_fills_the_budget(monkeypatch):
    from app.content_mcp import service as content_mcp
    from app.retrieval import service as retrieval

    monkeypatch.setattr(retrieval, 'retrieve', lambda scope, question: _found(
        Excerpt(id='old', episode=2, quote='2화 문장'), Excerpt(id='now', episode=3, quote='카엘은 왔다.')))
    monkeypatch.setattr(content_mcp, 'call', lambda tool, args: [])
    monkeypatch.setattr(content_mcp, 'linked_world', lambda work_id, episode: None)
    measure = lambda chosen, picked: 'x' * (10 if len(picked) <= 1 else 10_000)  # noqa: E731
    fitted = context('w', 3, '이어서 써줘', 100, world=None, measure=measure, scope={'scopeToken': 'tok'}, tail=True)
    assert fitted is not None and [item['text'] for item in fitted[1]] == ['카엘은 왔다.']
    plain = context('w', 3, '이어서 써줘', 100, world=None, measure=measure, scope={'scopeToken': 'tok'})
    assert plain is not None and [item['text'] for item in plain[1]] == ['2화 문장']  # anchor가 없으면 검색 순서 그대로다


def test_context_ranks_without_the_graph_but_keeps_relations(monkeypatch, fake_encoder):
    # 작가 경로에는 그래프 대신 E5를 사용한다(DEC-63).
    from app.novelbrain import service

    fake_encoder()
    monkeypatch.setattr(service, '_graph', lambda *args: (_ for _ in ()).throw(AssertionError('context는 PPR을 쓰지 않는다')))
    settings = service.episode_settings(WORLD, 2)
    order = service._ranked(WORLD, 2, '카엘', settings, [{'ref': 'manuscript:1:0', 'type': 'manuscript', 'title': '1화', 'text': '카엘이 왔다.', 'episode': 1}])
    refs = [item['ref'] for item in order]
    assert 'manuscript:1:0' in refs and any(r.startswith('relation:') for r in refs) and any(r.startswith('card:') for r in refs)


def test_ranked_finds_a_relation_by_its_body_as_well_as_its_ends(fake_encoder):
    # 관계 문서는 'A의 관계명: B'와 관계 본문이다(#1056).
    from app.novelbrain import service

    encoder = fake_encoder()
    world = WorldSnapshot(worldId='w', episode=2, cards=[Card(id='a', cardType='character', title='카엘', text='기사.'),
                                                         Card(id='b', cardType='character', title='리라', text='마법사.')],
                          relations=[Relation(id='r', source='a', target='b', label='동료', direction='directed', body='비밀 계약을 맺었다.')])
    settings = service.episode_settings(world, 2)
    assert 'relation:r' in [item['ref'] for item in service._ranked(world, 2, '계약', settings, [])]
    assert 'relation:r' in [item['ref'] for item in service._ranked(world, 2, '카엘 리라', settings, [])]
    assert any('카엘의 동료: 리라\n비밀 계약을 맺었다.' in text for batch in encoder.calls for text in batch)


def test_ranked_preserves_manuscript_slots_and_fills_other_slots_by_cosine(fake_encoder):
    from app.novelbrain import service

    def vector(text):
        if text.startswith('query:') or 'best-relation' in text:
            return [1.0, 0.0]
        if 'next-card' in text:
            return [3.0, 4.0]
        if 'middle-card' in text:
            return [1.0, 2.0]
        return [0.0, 1.0]

    fake_encoder(vector)
    world = WorldSnapshot(worldId='cosine', episode=2, cards=[
        Card(id='a', cardType='location', title='가', text='needle low-card'),
        Card(id='b', cardType='location', title='나', text='needle next-card'),
        Card(id='c', cardType='location', title='다', text='needle middle-card'),
    ], relations=[Relation(id='r', source='a', target='b', label='needle', body='best-relation')])
    passages = [{'ref': f'manuscript:{i}', 'type': 'manuscript', 'title': str(i), 'text': f'needle {i}', 'episode': 1}
                for i in (1, 2)]
    result = service._ranked(world, 2, 'needle', service.episode_settings(world, 2), passages)
    assert [item['ref'] for item in result] == ['manuscript:1', 'relation:r', 'manuscript:2', 'card:b', 'card:c', 'card:a']


def test_ranked_uses_the_best_character_document_once_and_excludes_future_data(fake_encoder):
    from app.novelbrain import service

    encoder = fake_encoder(lambda text: [1.0, 0.0] if text.startswith('query:') or 'soul-hit' in text else [0.0, 1.0])
    world = WorldSnapshot(worldId='scope', episode=5, cards=[
        Card(id='a', cardType='character', title='인물', text='identity', soul='soul-hit',
             episodes={1: 'old-memory', 4: 'future-memory'}),
        Card(id='b', cardType='location', title='장소', text='ordinary'),
        Card(id='future', cardType='location', title='미래', text='future-card', revealFromEpisode=4),
    ], relations=[Relation(id='future', source='a', target='future', label='future-relation')])
    result = service._ranked(world, 2, '질문', service.episode_settings(world, 5), [])
    assert [item['ref'] for item in result] == ['card:a', 'card:b']
    assert all('future' not in item['text'] for item in result)
    documents = [text for batch in encoder.calls for text in batch if text.startswith('passage:')]
    assert any('soul-hit' in text for text in documents)
    assert all('future' not in text for text in documents)


def test_ranked_reuses_embeddings_and_invalidates_same_length_content_changes(fake_encoder):
    from app.novelbrain import service

    encoder = fake_encoder(lambda text: [1.0, 0.0] if text.startswith('query:') or 'good' in text else [0.0, 1.0])
    world = WorldSnapshot(worldId='cache', episode=1, cards=[
        Card(id='a', cardType='location', title='가', text='good'),
        Card(id='b', cardType='location', title='나', text='poor'),
    ], relations=[])
    def ranked(snapshot):
        return [item['ref'] for item in service._ranked(snapshot, 1, '질문', service.episode_settings(snapshot, 1), [])]

    assert ranked(world) == ranked(world) == ['card:a', 'card:b']
    assert sum(text.startswith('passage:') for batch in encoder.calls for text in batch) == 2
    changed = with_card(with_card(world, 'a', text='poor'), 'b', text='good')
    assert ranked(changed) == ['card:b', 'card:a']
    assert sum(text.startswith('passage:') for batch in encoder.calls for text in batch) == 4


@pytest.mark.parametrize(('error', 'status', 'message'), [
    (RuntimeError('encoding failed'), 503, '로컬 원고 임베딩을 실행할 수 없습니다.'),
    (ValueError('too long'), 422, '원고 임베딩 입력 한도 초과'),
])
def test_ranked_reports_encoder_failures(monkeypatch, fake_encoder, error, status, message):
    from app.novelbrain import service
    from app.story_qa.errors import StoryQaFailure

    encoder = fake_encoder()
    monkeypatch.setattr(encoder, 'encode', lambda texts: (_ for _ in ()).throw(error))
    with pytest.raises(StoryQaFailure, match=message) as failure:
        service._ranked(WORLD, 2, '질문', service.episode_settings(WORLD, 2), [])
    assert failure.value.status == status


def test_ranked_reports_missing_model_directory(monkeypatch):
    from app.novelbrain import service
    from app.story_qa import service as story_qa
    from app.story_qa.errors import StoryQaFailure

    monkeypatch.delenv('MANUSCRIPT_EMBEDDING_MODEL_DIR', raising=False)
    story_qa.get_encoder.cache_clear()
    with pytest.raises(StoryQaFailure, match='로컬 원고 임베딩을 실행할 수 없습니다.') as failure:
        service._ranked(WORLD, 2, '질문', service.episode_settings(WORLD, 2), [])
    assert failure.value.status == 503


def test_ranked_truncates_long_inputs_before_encoding_without_changing_the_tokenizer(fake_encoder):
    from app.novelbrain import service

    encoder = fake_encoder()
    world = WorldSnapshot(worldId='long', episode=1,
                          cards=[Card(id='a', cardType='location', title='가', text='긴' * 2000)], relations=[])
    service._ranked(world, 1, '질' * 2000, service.episode_settings(world, 1), [])
    assert encoder.calls
    assert all(len(encoder.tokenizer.encode(text).offsets) <= 512 for batch in encoder.calls for text in batch)


def _small_cosine_world(*blank):
    return WorldSnapshot(worldId='small', episode=2, cards=[
        *blank,
        Card(id='a', cardType='location', title='가', text='plain'),
        Card(id='b', cardType='location', title='나', text='next'),
        Card(id='c', cardType='location', title='다', text='best'),
    ], relations=[Relation(id='r', source='a', target='b', label='동료', body='mid')])


def _cosine_vector(text):
    if text.startswith('query:') or 'best' in text:
        return [1.0, 0.0]
    if 'next' in text:
        return [3.0, 4.0]
    if 'mid' in text:
        return [1.0, 2.0]
    return [0.0, 1.0]


def test_context_orders_settings_inside_the_budget_by_cosine_only_when_asked(monkeypatch, fake_encoder):
    from app.content_mcp import service as content_mcp

    encoder = fake_encoder(_cosine_vector)
    rows = [{'number': 1, 'versionId': 'v1', 'title': '1화', 'body': 'needle 하나.\n\nneedle 둘.'}]
    monkeypatch.setattr(content_mcp, 'call', lambda tool, args: rows if tool == 'work_manuscript_read' else [])
    world = _small_cosine_world()
    plain = context('small-work', 2, 'needle', 60_000, world=world, manuscripts='word')
    assert [item['ref'] for item in plain[0]] == ['card:a', 'card:b', 'card:c', 'relation:r'] and encoder.calls == []
    ranked = context('small-work', 2, 'needle', 60_000, world=world, manuscripts='word', rank_settings=True)
    assert [item['ref'] for item in ranked[0]] == ['card:c', 'card:b', 'relation:r', 'card:a']
    assert plain[1] and ranked[1] == plain[1] and ranked[2:] == plain[2:]  # 원고 발췌의 위치·순서와 gaps·info는 그대로다


def test_context_rank_settings_keeps_settings_without_a_document_last(fake_encoder):
    fake_encoder(_cosine_vector)
    world = _small_cosine_world(Card(id='blank', cardType='location', title='빈 카드', text=''))
    fitted = context('small-work', 2, 'needle', 60_000, world=world, manuscripts=None, rank_settings=True)
    assert [item['ref'] for item in fitted[0]] == ['card:c', 'card:b', 'relation:r', 'card:a', 'card:blank']


def test_context_rank_settings_embeds_each_document_once_across_questions_and_ranking_paths(fake_encoder):
    encoder = fake_encoder(_cosine_vector)
    world = _small_cosine_world()
    context('small-work', 2, 'needle', 60_000, world=world, manuscripts=None, rank_settings=True)
    context('small-work', 2, '다른 질문', 60_000, world=world, manuscripts=None, rank_settings=True)
    novelbrain._ranked(world, 2, '또 다른 질문', novelbrain.episode_settings(world, 2), [])  # 예산을 넘을 때의 경로도 같은 문서·캐시를 쓴다
    assert sum(text.startswith('passage:') for batch in encoder.calls for text in batch) == 4  # 카드 3 + 관계 1


def test_context_rank_settings_needs_no_model_when_there_are_no_settings(monkeypatch):
    from app.story_qa import service as story_qa

    monkeypatch.delenv('MANUSCRIPT_EMBEDDING_MODEL_DIR', raising=False)
    story_qa.get_encoder.cache_clear()
    assert context('empty-work', 2, '질문', 60_000, world=None, manuscripts=None, rank_settings=True) == ([], [], [], {'published': 0, 'world': False})
    blank = WorldSnapshot(worldId='blank', episode=2, cards=[Card(id='x', cardType='location', title='빈', text='')], relations=[])
    assert [item['ref'] for item in context('empty-work', 2, '질문', 60_000, world=blank, manuscripts=None, rank_settings=True)[0]] == ['card:x']


def test_context_adds_the_latest_episode_tail_when_search_misses_it(monkeypatch):
    from app.content_mcp import service as content_mcp
    from app.retrieval import service as retrieval
    from app.retrieval.models import RetrievalResult

    monkeypatch.setattr(retrieval, 'retrieve', lambda scope, question: RetrievalResult(
        status='found', excerpts=[Excerpt(id='old', episode=1, quote='1화 문장')], gaps=[], steps=[],
        coverage={'expected': [{'number': n, 'versionId': 'v'} for n in (1, 2, 3)], 'withVerifiedExcerpt': [], 'withoutVerifiedExcerpt': []}))
    rows, reads = [{'number': n, 'versionId': 'v', 'title': f'{n}화', 'body': f'{n}화 끝 문장'} for n in (1, 2, 3)], []
    monkeypatch.setattr(content_mcp, 'call', lambda tool, args: reads.append(tool) or rows if tool == 'work_manuscript_read' else [])
    monkeypatch.setattr(content_mcp, 'linked_world', lambda work_id, episode: None)
    fitted = context('w', 3, '이어서 써줘', 60_000, scope={'scopeToken': 'tok'}, tail=True)
    assert fitted is not None
    texts = [item['text'] for item in fitted[1]]
    assert '3화 끝 문장' in texts and '1화 문장' in texts and reads == ['work_manuscript_read']
    plain = context('w', 3, '이어서 써줘', 60_000, scope={'scopeToken': 'tok'})
    assert plain is not None and [item['text'] for item in plain[1]] == ['1화 문장'] and reads == ['work_manuscript_read']


def test_context_without_a_scope_token_searches_no_manuscript(monkeypatch):
    # Content는 발행 회차가 없을 때만 범위 토큰을 주지 않는다(#729). Q&A·집필은 Elasticsearch만 쓰므로 낱말 검색으로 대신하지 않는다.
    from app.content_mcp import service as content_mcp
    from app.retrieval import service as retrieval

    called, reads = [], []
    rows = [{'number': 3, 'versionId': 'v', 'title': '3화', 'body': '카엘은 왔다.\n\n리라는 떠났다.'}]
    monkeypatch.setattr(retrieval, 'retrieve', lambda *args, **kwargs: called.append(1))
    monkeypatch.setattr(content_mcp, 'call', lambda tool, args: reads.append(tool) or rows if tool == 'work_manuscript_read' else [])
    monkeypatch.setattr(content_mcp, 'linked_world', lambda work_id, episode: None)
    fitted = context('w', 3, '카엘', 60_000)
    assert called == [] and reads == [] and fitted is not None and fitted[1] == [] and fitted[3]['published'] == 0
    with_tail = context('w', 3, '카엘', 60_000, tail=True)  # 토큰이 없으면 기준 회차 이하 발행 원고가 없어 집필도 읽을 끝이 없다
    assert with_tail is not None and with_tail[1] == [] and reads == []


def test_context_word_mode_ignores_the_scope_token(monkeypatch):
    # 원고 검수: 질의어가 초안 전체라 Elasticsearch(질문 앞 500자) 대신 낱말 검색만 쓴다.
    from app.content_mcp import service as content_mcp
    from app.retrieval import service as retrieval

    called = []
    rows = [{'number': 2, 'versionId': 'v', 'title': '2화', 'body': '카엘은 왔다.'},
            {'number': 3, 'versionId': 'v', 'title': '3화', 'body': '바람만 분다.'}]
    monkeypatch.setattr(retrieval, 'retrieve', lambda *args, **kwargs: called.append(1))
    monkeypatch.setattr(content_mcp, 'call', lambda tool, args: rows if tool == 'work_manuscript_read' else [])
    monkeypatch.setattr(content_mcp, 'linked_world', lambda work_id, episode: None)
    fitted = context('word-work', 3, '카엘', 60_000, scope={'scopeToken': 'tok'}, manuscripts='word')
    assert called == [] and fitted is not None and fitted[3]['published'] == 2
    assert [item['text'] for item in fitted[1]] == ['카엘은 왔다.']  # anchor(3화 끝)는 붙이지 않는다


def test_context_without_manuscripts_reads_and_searches_no_manuscript(monkeypatch):
    # 세계관 검토: 원고 발췌를 쓰지 않으므로 받지도 않는다(버려질 원고가 카드 예산을 차지하지 않게).
    from app.content_mcp import service as content_mcp
    from app.retrieval import service as retrieval

    called, reads = [], []
    monkeypatch.setattr(retrieval, 'retrieve', lambda *args, **kwargs: called.append(1))
    monkeypatch.setattr(content_mcp, 'call', lambda tool, args: reads.append(tool) or [])
    fitted = context('w', 2, '카엘', 60_000, world=WORLD, scope={'scopeToken': 'tok'}, manuscripts=None)
    assert called == [] and reads == [] and fitted is not None and fitted[1] == [] and fitted[0]


def test_context_falls_back_to_word_search_when_retrieval_is_unavailable(monkeypatch):
    from app.content_mcp import service as content_mcp
    from app.retrieval import service as retrieval
    from app.retrieval.errors import RetrievalUnavailable

    reads = []
    rows = [{'number': 3, 'versionId': 'v', 'title': '3화', 'body': '카엘은 왔다.'}]
    monkeypatch.setattr(retrieval, 'retrieve', lambda scope, question: (_ for _ in ()).throw(RetrievalUnavailable(503, '검색을 쓸 수 없어요')))
    monkeypatch.setattr(content_mcp, 'call', lambda tool, args: reads.append(tool) or rows if tool == 'work_manuscript_read' else [])
    monkeypatch.setattr(content_mcp, 'linked_world', lambda work_id, episode: None)
    fitted = context('w', 3, '카엘', 60_000, scope={'scopeToken': 'tok'})
    assert reads == ['work_manuscript_read'] and fitted is not None
    assert any('카엘은 왔다' in item['text'] for item in fitted[1])
    assert fitted[2] == ['원고 의미 검색을 쓸 수 없어 낱말 검색으로 찾았어요.']


def test_context_fallback_keeps_the_tail_only_for_writing(monkeypatch):
    # 503 낱말 대체(#1072): 질의 낱말은 2화에만 있다. 직전 회차 끝(manuscript:3:tail)은 집필(tail)만 받는다.
    from app.content_mcp import service as content_mcp
    from app.retrieval import service as retrieval
    from app.retrieval.errors import RetrievalUnavailable

    rows = [{'number': 2, 'versionId': 'v2', 'title': '2화', 'body': '카엘은 왔다.'},
            {'number': 3, 'versionId': 'v3', 'title': '3화', 'body': '바람만 분다.'}]
    monkeypatch.setattr(retrieval, 'retrieve', lambda scope, question: (_ for _ in ()).throw(RetrievalUnavailable(503, '검색을 쓸 수 없어요')))
    monkeypatch.setattr(content_mcp, 'call', lambda tool, args: rows if tool == 'work_manuscript_read' else [])
    monkeypatch.setattr(content_mcp, 'linked_world', lambda work_id, episode: None)
    quiet = context('fallback-tail', 3, '카엘', 60_000, scope={'scopeToken': 'tok'})
    writing = context('fallback-tail', 3, '카엘', 60_000, scope={'scopeToken': 'tok'}, tail=True)
    assert quiet is not None and writing is not None
    assert 'manuscript:3:tail' not in [item['ref'] for item in quiet[1]]
    assert 'manuscript:3:tail' in [item['ref'] for item in writing[1]]


def test_context_propagates_retrieval_failures_other_than_unavailable(monkeypatch):
    from app.content_mcp import service as content_mcp
    from app.retrieval import service as retrieval
    from app.retrieval.errors import RetrievalFailure

    reads = []
    monkeypatch.setattr(retrieval, 'retrieve', lambda scope, question: (_ for _ in ()).throw(RetrievalFailure(502, '실패')))
    monkeypatch.setattr(content_mcp, 'call', lambda tool, args: reads.append(tool) or [])
    monkeypatch.setattr(content_mcp, 'linked_world', lambda work_id, episode: None)
    with pytest.raises(RetrievalFailure):
        context('w', 3, '카엘', 60_000, scope={'scopeToken': 'tok'})
    assert reads == []


def test_context_keeps_the_latest_published_tail_when_the_query_matches_nothing(monkeypatch):
    from app.content_mcp import service as content_mcp

    body = '카엘은 왔다.\n\n리라는 떠났다.'
    rows = [{'number': 2, 'versionId': 'v2', 'title': '2화', 'body': '2화만의 문장'},
            {'number': 3, 'versionId': 'v3', 'title': '3화', 'body': body},
            {'number': 9, 'versionId': 'v9', 'title': '9화', 'body': '나중 회차 문장'}]
    monkeypatch.setattr(content_mcp, 'call', lambda tool, args: rows if tool == 'work_manuscript_read' else [])
    monkeypatch.setattr(content_mcp, 'linked_world', lambda work_id, episode: None)
    fitted = context('tail-work', 3, '이어서 써줘', 60_000, manuscripts='word', tail=True)  # 집필의 503 낱말 검색 대체
    assert fitted is not None
    excerpts = fitted[1]
    assert any(item['episode'] == 3 and item['text'] == body for item in excerpts)
    assert all(item['episode'] == 3 and '나중 회차' not in item['text'] and '2화만' not in item['text'] for item in excerpts)


def test_context_reads_published_episodes_only_and_auth_failure_propagates(monkeypatch):
    from app.content_mcp import service as content_mcp
    from app.content_mcp.errors import ContentMcpFailure

    calls = []

    def call(tool, args):
        calls.append((tool, args))
        if tool == 'work_manuscript_read':
            return [{'number': 2, 'versionId': 'v2', 'title': '2화', 'body': '발행된 문장. ' + ('가' * 700)},
                    {'number': 8, 'versionId': 'v8', 'title': '8화', 'body': '나중 회차 문장'}]
        raise AssertionError(tool)

    monkeypatch.setattr(content_mcp, 'call', call)
    monkeypatch.setattr(content_mcp, 'linked_world', lambda work_id, episode: None)
    fitted = context('auth-work', 3, '발행된', 60_000, manuscripts='word')
    assert fitted is not None and calls == [('work_manuscript_read', {'id': 'auth-work', 'episode': 3})]
    assert all('발행된 문장' in item['text'] and '나중 회차' not in item['text'] for item in fitted[1])
    assert all('초안만 있는 문장' not in item['text'] for item in fitted[1])

    def denied(tool, args):
        raise ContentMcpFailure(404, '작품을 찾을 수 없어요.')

    monkeypatch.setattr(content_mcp, 'call', denied)
    with pytest.raises(ContentMcpFailure) as error:
        context('auth-work', 3, '발행된', 60_000, manuscripts='word')
    assert error.value.status == 404


def _rows(result):
    return [(item.ref, item.rank, item.score) for item in result.items]


def test_repeated_queries_on_one_snapshot_reuse_the_index_and_keep_the_same_ranking(monkeypatch, fake_encoder):
    # 같은 스냅샷의 두 번째 질의는 문서 토큰화를 다시 하지 않는다(0~2단계). 순위·점수는 색인을 비운 뒤의 계산과 같다.
    fake_encoder()
    world = WORLD.model_copy(deep=True)
    calls = {'n': 0}
    real = novelbrain.tokenize

    def counting(text):
        calls['n'] += 1
        return real(text)

    monkeypatch.setattr(novelbrain, 'tokenize', counting)
    cached = [recall(world, who, 2, query, stage, [M1, M2]) for query, who, stage in (('카엘', 'kael', 3), ('성문', None, 2))]
    after_first = calls['n']
    recall(world, None, 2, '리라', 2)
    assert calls['n'] - after_first == 1  # 질의 문장만 토큰화한다
    novelbrain._RECALL_INDEX.clear()
    fresh = [recall(world, who, 2, query, stage, [M1, M2]) for query, who, stage in (('카엘', 'kael', 3), ('성문', None, 2))]
    assert [_rows(result) for result in cached] == [_rows(result) for result in fresh]
    other = world.model_copy(deep=True)
    before = calls['n']
    recall(other, None, 2, '카엘', 2)
    assert calls['n'] - before > 1  # 다른 스냅샷이면 문서 색인을 새로 만든다


def test_direct_filter_rejects_a_world_snapshot_later_than_the_character_episode():
    # recall만 막으면 filter_for_character를 바로 부르는 쪽은 미래 관계를 그대로 받는다.
    with pytest.raises(ValueError):
        filter_for_character([], WORLD, 'kael', 1)
    assert filter_for_character([], WORLD, None, 1) == ([], [])


def _synthetic_world() -> WorldSnapshot:
    """시드가 고정된 작은 세계. 라틴 경계·한글 조사·빈 제목·NFD·미래 공개·부정 관계가 섞여 있다."""
    rng = random.Random(11135)
    planted = [
        Card(id='doe', cardType='character', title='Doe', text='Doe lives by the gate.', soul='quiet', goal='find the 수정구',
             episodes={1: 'Doe saw the gate', 4: 'Doe left'}, revealFromEpisode=1),
        Card(id='hero', cardType='character', title='Hero', text='A hero.', soul='bold', goal='', episodes={0: 'before'}),
        Card(id='heroic', cardType='character', title='Heroic', text='Not the same person.', revealFromEpisode=1),
        Card(id='yeong', cardType='character', title='영웅', text='마을의 영웅.', soul='따뜻하다', goal='수정구를 지킨다',
             episodes={2: '영웅은 성문을 지켰다'}, revealFromEpisode=1),
        Card(id='blank', cardType='location', title='  ', text='이름 없는 곳 수정구'),
        Card(id='nfd', cardType='object', title=unicodedata.normalize('NFD', '성문'), text='북쪽 성문.'),
        Card(id='future', cardType='event', title='대관식', text='아직 없는 사건', revealFromEpisode=9),
        Card(id='rule', cardType='rule', title='통행금지', text='밤에는 성문을 닫는다'),
    ]
    extra = []
    for i in range(16):
        kind = ('character', 'event', 'object', 'location')[i % 4]
        title = f'N{i:02d}' if i % 2 == 0 else f'사람{i}'
        extra.append(Card(
            id=f'x{i}', cardType=kind, title=title,
            text=f'{title} 본문' + (' 수정구' if i % 3 == 0 else ''),
            soul='속마음' if kind == 'character' else '',
            goal='목표' if kind == 'character' else '',
            episodes={1: f'{title}의 기억'} if kind == 'character' else {},
            revealFromEpisode=1 if i % 4 == 0 else None,
        ))
    cards = planted + extra
    ids = [c.id for c in cards]
    relations = [
        Relation(id='r-doe-hero', source='doe', target='hero', label='동료', direction='symmetric'),
        Relation(id='r-yeong-gate', source='yeong', target='nfd', label='지킴', direction='directed'),
        Relation(id='r-denied', source='doe', target='heroic', label='형제', direction='directed', polarity='denied'),
        Relation(id='r-future', source='yeong', target='future', label='목격', direction='directed'),
    ]
    for j in range(30):
        a, b = rng.sample(ids, 2)
        relations.append(Relation(
            id=f'r{j}', source=a, target=b, label='관계' if j % 2 == 0 else '',
            direction=rng.choice(('directed', 'symmetric', None)),
            polarity='denied' if j % 7 == 0 else 'asserted'))
    return WorldSnapshot(worldId='synth', episode=3, cards=cards, relations=relations)


def _slow_recall(world, episode, query, stage=3, manuscript=(), k=8) -> RecallResult:
    """bm25_rank·ppr로 순위 전체를 만든다. 필터 없는 0~2단계(와 인물 없는 3단계)의 recall과 항목·stage가 같아야 하는 느린 기준."""
    manuscript = list(manuscript)
    by_id = {c.id: c for c in world.cards}
    docs = {}
    for c in world.cards:
        ref = f'card:{c.id}#identity' if c.cardType == 'character' else f'card:{c.id}'
        docs[ref] = (c.title, c.text)
        if c.cardType == 'character':
            docs[f'card:{c.id}#soul'] = (c.title, c.soul)
            docs[f'card:{c.id}#goal'] = (c.title, c.goal)
            for n, text in sorted(c.episodes.items()):
                docs[f'card:{c.id}#ep{n:02d}'] = (c.title, text)
    docs = {ref: pair for ref, pair in docs.items() if pair[1].strip()}
    relations = [r for r in world.relations if r.source in by_id and r.target in by_id]
    edges = [(r.source, r.target) for r in relations if r.polarity == 'asserted']
    scores = ppr(list(by_id), edges, seed_cards(query, world.cards))
    graph = []
    for i, c in by_id.items():
        if c.text.strip() and scores.get(i, 0) > 0:
            ref = f'card:{i}#identity' if c.cardType == 'character' else f'card:{i}'
            graph.append((ref, c.text, scores[i]))
    for r in relations:
        score = (scores.get(r.source, 0) + scores.get(r.target, 0)) / 2
        if score > 0:
            graph.append((f'relation:{r.id}', novelbrain.relation_text(r, by_id), score))
    graph.sort(key=lambda row: -row[2])
    rankings = [[ref for ref, _, _ in graph]]
    found = {ref: ('graph', text) for ref, text, _ in graph}
    if stage >= 1:
        rankings.append([f'manuscript:{e.id}' for e in manuscript])
        for e in manuscript:
            found.setdefault(f'manuscript:{e.id}', ('manuscript', e.quote))
    if stage >= 2:
        hits = bm25_rank(query, [(ref, f'{title} {text}') for ref, (title, text) in docs.items()])
        rankings.append([ref for ref, _ in hits])
        for ref, _ in hits:
            found.setdefault(ref, ('bm25', docs[ref][1]))
    ranked = [(ref, score) for ref, _, score in graph] if stage == 0 else rrf(rankings)
    items = [RecallItem(ref=ref, source=found[ref][0], text=found[ref][1], rank=n, score=score)
             for n, (ref, score) in enumerate(ranked[:k], 1)]
    return RecallResult(items=items, gaps=[], stage=stage)


def _recall_signature(result: RecallResult):
    return (result.stage,
            [(i.ref, i.source, i.text, i.rank, i.score) for i in result.items],
            [(g.ref, g.reason) for g in result.gaps])


def test_recall_matches_a_slow_ranking_from_public_bm25_and_ppr():
    # 새 구현(제목 패턴 재사용)이 공개 함수로 만든 느린 기준과 항목·stage가 같아야 한다. 인물의 3단계는 아래 DEC-64 기준이 따로 본다.
    world = _synthetic_world()
    excerpts = [
        Excerpt(id='seen', episode=2, quote='영웅이 성문 앞에서 Doe를 불렀다.'),
        Excerpt(id='later', episode=5, quote='영웅이 나중에 왔다.'),
        Excerpt(id='hidden', episode=2, kind='setting', quote='비밀 설정'),
        Excerpt(id='rel', episode=2, kind='relationship', quote='영웅의 관계'),
        Excerpt(id='other', episode=1, quote='아무도 없는 골목.'),
    ]
    queries = ['Doe가 영웅에게 말했다', 'see Hero now', 'Heroic tale', 'he does not know',
               '성문 앞에서', '수정구는 어디에 있나', '   ', '사람1과 N00']
    for query in queries:
        for actor in (None, 'doe', 'yeong', 'heroic', 'x0'):
            for stage in (0, 1, 2, 3):
                if stage == 3 and actor is not None:
                    continue
                for k in (1, 3, 8, 10**6):
                    got = recall(world, actor, 3, query, stage, excerpts, k)
                    expected = _slow_recall(world, 3, query, stage, excerpts, k)
                    assert _recall_signature(got) == _recall_signature(expected), (query, actor, stage, k)


def test_a_second_recall_on_the_same_snapshot_does_not_recompile_title_patterns(monkeypatch):
    world = _synthetic_world()
    recall(world, None, 3, '영웅', stage=0, k=3)
    seen = {'n': 0}
    real = novelbrain.re.search

    def counting(pattern, string, flags=0):
        seen['n'] += 1
        return real(pattern, string, flags)

    monkeypatch.setattr(novelbrain.re, 'search', counting)
    recall(world, None, 3, 'Doe', stage=0, k=3)
    assert seen['n'] == 0
