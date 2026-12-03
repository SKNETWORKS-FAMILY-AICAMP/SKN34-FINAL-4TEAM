"""검색 품질 평가(#825, #1056): 고정 스냅샷으로 운영 Q&A의 설정 발췌(`novelbrain.context(rank_settings=True)` → `orchestration.tools._qa_excerpts`)를 본다.

고정 세계관(`fixtures/ko_worlds.json`, 카드 17·13·8개)을 그 질문의 기준 회차로 읽어 한국어 62문항을 던진다(원고 후보는 범위 토큰이 없어 비운다). 설정 질문(`setting` 14문항)은
근거 카드가 상위 8건 안에 드는지(Recall@8·MRR@8), 모든 질문은 기준 회차 뒤에 공개되는 카드·관계가 한 건도 새지 않는지를 본다. 설정은 질문과의 E5 코사인 순(DEC-63)이고
발췌 상한(16건)까지 간다. CI에는 모델이 없어 E5 대신 낱말 겹침을 코사인으로 보게 하는 대역 인코더를 쓴다. 그래서 이 값은 순위 배선(문서 구성·코사인 순·인물 조각 묶기·
기준 회차 거르기)의 회귀 방지이지 E5의 정확도가 아니다. 실제 E5 값은 docs/evaluation/retrieval.md의 표다.
"""

import zlib
from statistics import mean

import pytest

from app.novelbrain.service import context, tokenize
from app.orchestration.tools import _qa_excerpts
from eval.novelbrain.metrics import recall_at_k, reciprocal_rank

TOP = 8


def lexical_vector(text: str) -> list[float]:
    """`query: `·`passage: ` 접두어를 뗀 글의 낱말(NovelBrain 토큰)을 512칸에 해시해 센 벡터. 코사인이 낱말 겹침과 같이 움직인다."""
    vector = [0.0] * 512
    for token in tokenize(text.partition(': ')[2]):
        vector[zlib.crc32(token.encode()) % 512] += 1.0
    return vector


@pytest.fixture
def excerpt_ids(worlds, fake_encoder):
    """질문 → 운영 Q&A가 모델에 보낼 설정·관계 발췌 ref 목록(순위 그대로)."""
    fake_encoder(lexical_vector)

    def ids(q):
        settings, passages, _, _ = context(q['work'], q['episode'], q['question'][:500], 60_000, world=worlds[q['work']], rank_settings=True)
        return [e.id for e in _qa_excerpts(settings, passages, q['episode'])]
    return ids


def test_setting_questions_find_their_card_among_the_top_eight_excerpts(questions, excerpt_ids):
    rows = [(q, excerpt_ids(q)) for q in questions if q['kind'] == 'setting']
    gold = lambda q: {f'card:{i}' for i in q['gold']}  # noqa: E731
    assert mean(recall_at_k(ids, gold(q), TOP) for q, ids in rows) >= 1.0
    assert mean(reciprocal_rank(ids, gold(q), TOP) for q, ids in rows) >= 0.90


def hidden(read: dict, episode: int) -> set[str]:
    """기준 회차 뒤에 공개되는 카드와 그 카드에 이어진 관계의 ref."""
    later = {c['id'] for c in read['cards'] if (c.get('semanticMetadata') or {}).get('revealFromEpisode', 0) > episode}
    return {f'card:{i}' for i in later} | {f"relation:{r['id']}" for r in read['relationships'] if {r['sourceCardId'], r['targetCardId']} & later}


def test_no_excerpt_is_revealed_after_the_question_episode(questions, worlds, excerpt_ids):
    guarded = 0
    for q in questions:
        ids, banned = excerpt_ids(q), hidden(worlds[q['work']], q['episode'])
        assert len(ids) <= 16 and not set(ids) & banned, q['id']
        guarded += bool(banned)
    assert guarded >= 20  # 막을 설정이 있는 질문이 충분히 있어야 이 검사가 뜻을 가진다(측정 시점 23문항)
