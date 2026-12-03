"""NovelBrain 평가(N) 세트 생성기(novelbrain_set): Content 조각 규칙·정답 위치·검색 고정을 모델 없이 확인한다."""
import unicodedata

import novelbrain_set


def test_chunks_follow_the_content_rule_paragraphs_then_256_characters():
    body = '  첫 문단.  \n\n\n' + '가' * 300 + '\n \n끝'
    spans = novelbrain_set.chunks(body)

    # 앞뒤 공백을 빼고 빈 줄로 나눈 문단을 256자씩 자르되 NFKC 480바이트를 넘으면 반으로 줄인다(Content와 같다): 한글 300자는 128 → 남은 172자(516바이트)는 86·86
    assert [body[s:e] for s, e in spans] == ['첫 문단.', '가' * 128, '가' * 86, '가' * 86, '끝']
    assert [len(c) for c in (body[s:e] for s, e in novelbrain_set.chunks('a' * 300))] == [256, 44]


def test_a_paragraph_that_normalizes_too_long_is_halved_to_keep_the_original_positions():
    body = '㎏' * 200   # NFKC로 'kg'(2바이트)가 되어 256자를 넘는 바이트가 된다
    spans = novelbrain_set.chunks(body)

    assert all(len(unicodedata.normalize('NFKC', body[s:e]).encode()) <= 480 for s, e in spans)
    assert ''.join(body[s:e] for s, e in spans) == body


def test_reference_spans_find_the_quote_again_when_the_stored_position_drifted():
    text = '앞 문장. 해리는 헤드위그를 받았다.'
    refs = [{'episode': 3, 'start': 0, 'end': 5, 'text': '해리는 헤드위그를'}, {'episode': 3, 'start': 0, 'end': 5, 'text': '앞 문장.'}]

    assert novelbrain_set._reference_spans(refs, lambda n: text) == [['span', 3, 6, 15], ['span', 3, 0, 5]]


def test_korean_gold_turns_paragraph_ids_into_spans_and_card_ids_into_titles():
    material = {'works': {'샘플': {'2': ['첫째', '둘째 문단']}}, 'worlds': {'샘플': {'cards': [{'id': '1:리안', 'title': '리안'}]}}}

    assert novelbrain_set._ko_gold({'work': '샘플', 'kind': 'known', 'gold': ['1.2.1']}, material) == [['span', 2, 4, 9]]
    assert novelbrain_set._ko_gold({'work': '샘플', 'kind': 'setting', 'gold': ['1:리안']}, material) == [['card', '리안']]
    assert novelbrain_set._ko_gold({'work': '샘플', 'kind': 'future', 'banned': ['1.3.0']}, material) == []


def test_search_sends_only_the_first_500_characters_like_production_retrieval():
    seen = []

    class Encoder:
        def encode(self, texts):
            seen.extend(texts)
            return [[1.0, 0.0] for _ in texts]
    index = novelbrain_set.Index(Encoder(), {1: '본문'})
    index.search('가' * 800, published=1)

    assert seen[-1] == 'query: ' + '가' * 500


def test_contradiction_gold_names_whole_card_titles_only():
    titles = {'딱총나무 지팡이', '지팡이', '해리 포터'}
    assert novelbrain_set.named_cards('딱총나무 지팡이 카드와 「해리 포터」 카드에 따르면', titles) == ['딱총나무 지팡이', '해리 포터']


def test_search_keeps_the_eight_closest_chunks_published_by_the_basis_episode():
    class Encoder:   # 점수가 글자 수로 정해지는 가짜 인코더
        def encode(self, texts):
            return [[1.0, -len(t.split(': ', 1)[1]) / 100] for t in texts]
    bodies = {1: '\n\n'.join('가' * n for n in range(1, 12)), 2: '나나나'}
    index = novelbrain_set.Index(Encoder(), bodies)

    found = index.search('다다', published=1)
    assert len(found) == 8 and all(n == 1 for n, _, _ in found)   # 2화(미발행)는 찾지 않는다
    assert index.search('다', published=0) == []
