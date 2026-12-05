"""NovelBrain 조회: 0~2단계는 세계관 그래프(PPR) → 원고 발췌 → BM25 → RRF 합산을 쌓고, 인물 턴(3단계)은 확장 후보를 인물 시점 필터로 거른 뒤 BM25와 카드·관계 E5 코사인을 RRF로 줄 세운다(DEC-64).

`recall`은 DB를 부르지 않고 인물 3단계만 로컬 E5 모델을 부른다(0~2단계·나레이터는 모델이 없다). 작가 `context`는 Content MCP·검색을 읽고, 설정이 예산을 넘거나 Q&A(`rank_settings`)일 때 E5를 사용한다.
항목 ref 형식(필터가 이 형식을 읽는다):
- `card:<id>`: 인물이 아닌 카드의 본문
- `card:<id>#identity|soul|goal|ep<NN>`: 인물 카드의 IDENTITY(카드 본문)·SOUL·GOAL·회차별 기억(NN은 두 자리로 0을 채운 회차, `#ep00`은 이야기 시작 전부터 아는 것)
- `relation:<id>`: 관계, `manuscript:<발췌 id>`: 원고 발췌
"""

import hashlib
import json
import math
import re
import threading
import unicodedata
from array import array
from collections import Counter, OrderedDict, namedtuple
from collections.abc import Callable, Iterable, Sequence
from typing import Literal

from app import tracing
from app.story_qa.models import Excerpt
from app.novelbrain.models import Card, Gap, RecallItem, RecallResult, Relation, WorldSnapshot, world_snapshot

# 한글 음절 덩어리 | 그 밖의 글자·숫자 덩어리(밑줄·구두점은 경계)
_RUN = re.compile(r'[가-힣]+|[^\W_가-힣]+')
_EPISODE_DOC = re.compile(r'ep([0-9]+)')
_ARROWS = {'directed': '→', 'symmetric': '↔', None: '—'}
# 이 종류의 다른 카드는 그 인물과 관계로 연결돼 있어야 인물이 아는 것으로 본다(장소·규칙·조직·능력·기타는 누구나 아는 정보).
_LINKED_TYPES = ('character', 'event', 'object')
_UNKNOWN, _NOT_LINKED = '출처를 확인할 수 없음', '연결된 관계가 없어 이 인물이 아는지 확인할 수 없음'
_NOT_PARTY, _NOT_NAMED = '이 인물이 당사자가 아닌 관계라 아는지 확인할 수 없음', '발췌에 이 인물이 나오지 않아 목격 여부를 확인할 수 없음'
_NOT_REVEALED = '상대 설정이 아직 공개되지 않아 이 관계를 아는지 확인할 수 없음'
# Retrieval이 돌려주는 원고 아닌 발췌(kind)를 인물 시점에 쓰지 않는 이유: 관계는 기준 회차가 아닌 현재 Neo4j 값이고, 설정은 스냅샷 카드로 다룬다.
_EXCERPT_GAPS = {'relationship': 'relationship_current_not_episode', 'setting': 'setting_via_retrieval'}


def episode_settings(world: WorldSnapshot, episode: int) -> list[dict]:
    """그 회차까지 독자에게 공개된 카드(인물은 그 회차까지의 기억)와 두 끝이 모두 공개된 관계를 `{ref, type, title, text}`로 돌려준다.

    이후 회차 정보는 근거가 아니다. Review·Q&A가 같은 거르기를 쓴다. ref는 `card:<id>`·`relation:<id>`이고 관계의 type은 `relation`이다.
    """
    cards = {c.id: c for c in world.cards if c.revealFromEpisode is None or c.revealFromEpisode <= episode}
    settings = []
    for c in cards.values():
        memories = [f'{n}화: {t}' for n, t in sorted(c.episodes.items()) if n <= episode]
        text = '\n\n'.join(t for t in (c.text, c.soul, c.goal, *memories) if t.strip())
        settings.append({'ref': f'card:{c.id}', 'type': c.cardType, 'title': c.title, 'text': text})
    for r in world.relations:
        if r.source in cards and r.target in cards:
            label = f'{r.label}(아님)' if r.polarity == 'denied' else r.label
            settings.append({'ref': f'relation:{r.id}', 'type': 'relation',
                             'title': f'{cards[r.source].title} → {cards[r.target].title}', 'text': f'{label}\n{r.body}'.strip()})
    return settings


def _fold(text: str) -> str:
    # macOS 등에서 온 풀어쓴(NFD) 한글도 같은 글자로 맞춘다.
    return unicodedata.normalize('NFC', text).lower()


def tokenize(text: str) -> list[str]:
    """영어·숫자는 소문자 단어, 한글은 단어 하나와 음절 bigram(조사가 붙어도 이름이 일치하게)을 낸다.

    ponytail: 형태소 분석기 대신 bigram이라 한 음절 낱말(왕·검)은 조사가 붙으면 일치하지 않는다. 필요하면 형태소 분석을 붙인다.
    """
    tokens: list[str] = []
    for run in _RUN.findall(_fold(text)):
        tokens.append(run)
        if '가' <= run[0] <= '힣' and len(run) > 2:
            tokens.extend(run[i:i + 2] for i in range(len(run) - 1))
    return tokens


def _bm25_build(docs: list[tuple[str, str]]):
    """문서 토큰·문서 빈도·길이를 한 번 만든다. 질의 점수는 `_bm25_score`가 이 색인으로 계산한다."""
    counts = [(ref, Counter(tokenize(text))) for ref, text in docs]
    lengths = [sum(tf.values()) for _, tf in counts]
    total = sum(lengths)
    df: Counter[str] = Counter()
    for _, tf in counts:
        df.update(tf.keys())
    n = len(counts)
    return counts, lengths, df, n, (total / n if n else 0.0), total


def _bm25_score(index, query: str, k1: float = 1.5, b: float = 0.75) -> list[tuple[str, float]]:
    counts, lengths, df, n, average, total = index
    terms = set(tokenize(query))
    if not terms or not total:
        return []
    scored = []
    for (ref, tf), length in zip(counts, lengths):
        score = sum(math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) * tf[t] * (k1 + 1)
                    / (tf[t] + k1 * (1 - b + b * length / average)) for t in terms if t in tf)
        if score > 0:
            scored.append((ref, score))
    return sorted(scored, key=lambda pair: -pair[1])


def bm25_rank(query: str, docs: list[tuple[str, str]], k1: float = 1.5, b: float = 0.75) -> list[tuple[str, float]]:
    """Okapi BM25로 `(ref, text)` 문서를 질문에 맞춰 점수 내림차순으로 돌려준다. 질문 낱말이 하나도 없는 문서는 뺀다."""
    return _bm25_score(_bm25_build(docs), query, k1, b)


def _adjacency(nodes: Iterable[str], edges: Iterable[tuple[str, str]]):
    """PPR이 걷는 노드 순서와 이웃 목록. 질의(seed)와 무관하다."""
    names = list(dict.fromkeys(nodes))
    known = set(names)
    neighbours: dict[str, list[str]] = {n: [] for n in names}
    for a, b in edges:
        if a != b and a in known and b in known:
            neighbours[a].append(b)
            neighbours[b].append(a)
    return names, neighbours


def _walk(names: list[str], neighbours: dict[str, list[str]], seeds: dict[str, float], damping: float = 0.5,
          iters: int = 50, tol: float = 1e-8) -> dict[str, float]:
    known = set(names)
    restart = {n: w for n, w in seeds.items() if n in known and w > 0}
    total = sum(restart.values())
    if not total:
        return {}
    restart = {n: w / total for n, w in restart.items()}
    score = {n: restart.get(n, 0.0) for n in names}
    for _ in range(iters):
        nxt = {n: (1 - damping) * restart.get(n, 0.0) for n in names}
        stranded = 0.0
        for n in names:
            if neighbours[n]:
                share = damping * score[n] / len(neighbours[n])
                for m in neighbours[n]:
                    nxt[m] += share
            else:
                stranded += score[n]
        for n, w in restart.items():
            nxt[n] += damping * stranded * w
        moved = sum(abs(nxt[n] - score[n]) for n in names)
        score = nxt
        if moved < tol:
            break
    return score


def ppr(nodes: Iterable[str], edges: Iterable[tuple[str, str]], seeds: dict[str, float], damping: float = 0.5,
        iters: int = 50, tol: float = 1e-8) -> dict[str, float]:
    """Personalized PageRank(거듭제곱 반복). `damping`은 관계를 따라 걸을 확률이고 나머지는 seed로 돌아간다(HippoRAG와 같은 0.5).

    방향 관계도 양방향으로 걷는다. 알 수 없는 노드의 seed·관계와 자기 자신으로 가는 관계는 무시하고, 갈 곳 없는 노드의 몫은 seed로 돌린다.
    쓸 수 있는 seed가 없으면 빈 결과이며, 아니면 모든 노드의 점수(합 1)를 돌려준다.
    """
    names, neighbours = _adjacency(nodes, edges)
    return _walk(names, neighbours, seeds, damping, iters, tol)


def _mention_pattern(title: str) -> re.Pattern[str]:
    # 제목이 라틴 문자·숫자로 시작하거나 끝나면 그쪽 끝은 낱말 경계(앞뒤가 라틴 문자·숫자가 아님)여야 한다('Hat'이 'what'에, 'Doe'가 'does'에
    # 맞지 않게). 한글 제목은 조사가 붙어도 맞도록 부분 일치다. title은 _fold한 글이다.
    head = r'(?<![0-9a-z])' if re.match(r'[0-9a-z]', title) else ''
    tail = r'(?![0-9a-z])' if re.search(r'[0-9a-z]\Z', title) else ''
    return re.compile(head + re.escape(title) + tail)


def _mentions(title: str, asked: str) -> bool:
    return _mention_pattern(title).search(asked) is not None


def seed_cards(query: str, cards: list[Card], card_bm25=None, patterns=None) -> dict[str, float]:
    """PPR 출발점: 제목이 질문에 나오는 카드(가중치 1). 하나도 없으면 카드 BM25 상위 3개.

    `patterns`는 같은 스냅샷에서 한 번 컴파일한 `(카드 id, 제목 패턴)`이다. 없으면 질의마다 컴파일한다.
    ponytail: 한글 제목은 부분 문자열로 찾아 조사가 붙어도 맞지만 한 글자 제목은 다른 낱말 속에서도 일치한다. 라틴 문자는 ASCII만
    경계로 치고(é 같은 악센트 문자는 아님) 별칭은 지원하지 않는다.
    """
    asked = _fold(query)
    if patterns is None:
        named = {c.id: 1.0 for c in cards if c.title.strip() and _mentions(_fold(c.title.strip()), asked)}
    else:
        named = {card_id: 1.0 for card_id, pattern in patterns if pattern.search(asked)}
    if named:
        return named
    if card_bm25 is None:
        return {ref: 1.0 for ref, _ in bm25_rank(query, [(c.id, f'{c.title} {c.text}') for c in cards])[:3]}
    # 제목이 맞는 질의는 이 색인을 쓰지 않는다. 처음 필요할 때만 만든다.
    if card_bm25[0] is None:
        with _RECALL_LOCK:
            if card_bm25[0] is None:
                card_bm25[0] = _bm25_build([(c.id, f'{c.title} {c.text}') for c in cards])
    return {ref: 1.0 for ref, _ in _bm25_score(card_bm25[0], query)[:3]}


def rrf(rankings: list[list[str]], k: int = 60) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion: ref마다 순위별 1/(k+순위)를 더해 점수 내림차순으로 돌려준다. 한 목록 안의 중복 ref는 한 번만 센다."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, ref in enumerate(dict.fromkeys(ranking), 1):
            scores[ref] = scores.get(ref, 0.0) + 1 / (k + rank)
    return sorted(scores.items(), key=lambda pair: -pair[1])


def filter_for_character(items: list[RecallItem], world: WorldSnapshot, character_id: str | None,
                         episode: int) -> tuple[list[RecallItem], list[Gap]]:
    """계약 3단계: 인물이 `episode`화까지 아는 것만 남긴다. `character_id=None`(메인 에이전트)이면 거르지 않는다.

    - 그 인물 자신의 IDENTITY·SOUL·GOAL과 `episode` 이하 회차 기억은 허용한다.
    - 다른 인물의 SOUL·GOAL·회차 기억과 `revealFromEpisode`가 아직 안 온 카드는 아는 것이 아님이 확인되므로 조용히 뺀다.
    - 근거를 확인할 수 없는 것은 빼고 Gap으로 남긴다: 관계로 연결되지 않은 다른 인물·사건·물건 카드(부정 관계는 연결이 아니다),
      그 인물이 끝점이 아닌 관계,
      상대 카드가 아직 공개되지 않았거나 스냅샷에 없는 관계(관계 문장에 상대 제목이 드러난다), 그 인물 이름이 나오지 않는 원고 발췌,
      형식을 알 수 없는 ref(닫힌 쪽으로 실패).

    ponytail: 발췌에 이름이 나오면 목격으로 근사한다(라틴 이름은 낱말 경계, 한글 이름은 부분 일치. 별칭·호칭·대명사 미지원).
    GOAL.md는 회차 표시가 없어 자기 인물이면 항상 허용한다. 없어진 `#memory` ref(옛 MEMORY.md)는 형식을 알 수 없는 ref라 gap이다.
    """
    if character_id is None:
        return list(items), []
    judge = _character_judge(world, character_id, episode)
    kept, gaps = [], []
    for item in items:
        allowed, reason = judge(item.ref, item.text)
        if allowed:
            kept.append(item)
        elif reason:
            gaps.append(Gap(ref=item.ref, reason=reason))
    return kept, gaps


def _character_judge(world: WorldSnapshot, character_id: str, episode: int) -> Callable[[str, str], tuple[bool, str]]:
    """항목 하나(ref, 본문)가 이 인물이 `episode`화까지 아는 것인지. 이유는 비어 있으면 gap 없이 조용히 뺀다."""
    if world.episode > episode:
        raise ValueError('관계 스냅샷이 인물의 기준 회차보다 늦은 시점입니다.')
    cards = {c.id: c for c in world.cards}
    if character_id not in cards:
        raise ValueError('세계관에 없는 인물입니다.')
    name = _fold(cards[character_id].title.strip())
    named = _mention_pattern(name) if name else None
    ends = {r.id: (r.source, r.target) for r in world.relations}
    linked = {end for r in world.relations if r.polarity == 'asserted' and character_id in (r.source, r.target)
              for end in (r.source, r.target)}

    def future(card: Card) -> bool:
        return card.revealFromEpisode is not None and card.revealFromEpisode > episode

    def judge(ref: str, text: str) -> tuple[bool, str]:
        kind, _, rest = ref.partition(':')
        if kind == 'relation':
            if rest not in ends:
                return False, _UNKNOWN
            if character_id not in ends[rest]:
                return False, _NOT_PARTY
            others = [cards.get(end) for end in ends[rest] if end != character_id]
            if None in others:
                return False, _UNKNOWN
            return (False, _NOT_REVEALED) if any(future(c) for c in others) else (True, '')
        if kind == 'manuscript':
            return (True, '') if named is not None and named.search(_fold(text)) else (False, _NOT_NAMED)
        card_id, _, part = rest.partition('#')
        card = cards.get(card_id) if kind == 'card' else None
        if card is None:
            return False, _UNKNOWN
        if part in ('', 'identity'):
            if card_id == character_id:
                return True, ''
            if future(card):
                return False, ''
            return (False, _NOT_LINKED) if card.cardType in _LINKED_TYPES and card_id not in linked else (True, '')
        number = _EPISODE_DOC.fullmatch(part)
        if part not in ('soul', 'goal') and not number:
            return False, _UNKNOWN
        return (True, '') if card_id == character_id and (not number or int(number.group(1)) <= episode) else (False, '')

    return judge


def _body_ref(card: Card) -> str:
    return f'card:{card.id}#identity' if card.cardType == 'character' else f'card:{card.id}'


def _documents(cards: list[Card]) -> dict[str, tuple[str, str]]:
    # ref → (제목, 본문): 카드 본문과 인물 카드의 SOUL·GOAL·회차별 기억. 빈 문서는 뺀다.
    docs = {}
    for c in cards:
        docs[_body_ref(c)] = (c.title, c.text)
        if c.cardType == 'character':
            docs[f'card:{c.id}#soul'] = (c.title, c.soul)
            docs[f'card:{c.id}#goal'] = (c.title, c.goal)
            docs.update({f'card:{c.id}#ep{n:02d}': (c.title, text) for n, text in sorted(c.episodes.items())})
    return {ref: doc for ref, doc in docs.items() if doc[1].strip()}


def relation_text(r: Relation, cards: dict[str, Card]) -> str:
    """관계 한 줄. 관계 'A → B 「관계명」'은 'B는 A의 관계명'으로 읽히게 쓴다(DEC-54, 화면과 같다).

    방향 있는 관계는 'A의 관계명: B'이고, 대칭은 'A ↔ B: 관계명', 방향 미상은 'A — B: 관계명'이다(관계명이 없으면 'A → B'처럼 화살표만).
    부정(denied)이면 끝에 '아님'을 붙인다. 시뮬레이션의 인물 입력(`known`)도 이 함수를 써서 같은 읽기를 한다.
    """
    a, b, denied = cards[r.source].title, cards[r.target].title, ' 아님' if r.polarity == 'denied' else ''
    if r.direction == 'directed' and r.label:
        return f'{a}의 {r.label}: {b}{denied}'
    line = f'{a} {_ARROWS[r.direction]} {b}'
    return (f'{line}: {r.label}' if r.label else line) + denied


# ponytail: 스냅샷 객체 id 4칸. 같은 객체가 아니면(id가 재사용돼도) 버린다. 호출자가 그 스냅샷의 카드를 고치면 색인이 낡는다.
_RECALL_SLOTS = 4
_Prepared = namedtuple('_Prepared', 'docs bm25 card_bm25 names neighbours card_rows relation_rows patterns')
_RECALL_INDEX: OrderedDict[int, tuple[WorldSnapshot, _Prepared]] = OrderedDict()
_RECALL_LOCK = threading.Lock()


def _prepare(world: WorldSnapshot) -> _Prepared:
    docs = _documents(world.cards)
    cards = {c.id: c for c in world.cards}
    relations = [r for r in world.relations if r.source in cards and r.target in cards]
    edges = [(r.source, r.target) for r in relations if r.polarity == 'asserted']
    names, neighbours = _adjacency(list(cards), edges)
    patterns = [(c.id, _mention_pattern(_fold(c.title.strip()))) for c in world.cards if c.title.strip()]
    return _Prepared(
        docs,
        _bm25_build([(ref, f'{title} {text}') for ref, (title, text) in docs.items()]),
        [None],
        names, neighbours,
        [(i, _body_ref(cards[i]), cards[i].text) for i in names if cards[i].text.strip()],
        [(r.source, r.target, f'relation:{r.id}', relation_text(r, cards)) for r in relations],
        patterns)


def _prepared(world: WorldSnapshot) -> _Prepared:
    """같은 스냅샷의 BM25 색인과 PPR 인접을 재사용한다. 질의의 seed·점수만 매번 계산한다."""
    key = id(world)
    with _RECALL_LOCK:
        hit = _RECALL_INDEX.get(key)
        if hit is not None and hit[0] is world:
            _RECALL_INDEX.move_to_end(key)
            return hit[1]
        prepared = _prepare(world)
        _RECALL_INDEX[key] = (world, prepared)
        _RECALL_INDEX.move_to_end(key)
        while len(_RECALL_INDEX) > _RECALL_SLOTS:
            _RECALL_INDEX.popitem(last=False)
        return prepared


def _graph(world: WorldSnapshot, query: str) -> list[tuple[str, str, float]]:
    # 0단계: 질문에서 찾은 카드를 출발점으로 한 PPR 점수순 (ref, 본문, 점수). 관계의 점수는 두 끝점 점수의 평균이다.
    # 부정(denied) 관계는 PPR이 걷는 간선에서 빼지만 관계 항목으로는 남는다(문장에 부정임이 드러난다).
    prepared = _prepared(world)
    scores = _walk(prepared.names, prepared.neighbours, seed_cards(query, world.cards, prepared.card_bm25, prepared.patterns))
    found = [(ref, text, scores[i]) for i, ref, text in prepared.card_rows if scores.get(i, 0) > 0]
    for source, target, ref, text in prepared.relation_rows:
        score = (scores.get(source, 0) + scores.get(target, 0)) / 2
        if score > 0:
            found.append((ref, text, score))
    return sorted(found, key=lambda row: -row[2])


def _character_recall(world: WorldSnapshot, character_id: str, episode: int, query: str, manuscript: Sequence[Excerpt], k: int) -> RecallResult:
    """인물 회상(DEC-64): 확장 후보에 인물 시점 필터를 먼저 걸고, 허용된 후보를 BM25와 카드·관계 E5 코사인의 RRF로 줄 세운다. PPR·원고 벡터는 쓰지 않는다.

    후보(필터 전, 같은 점수는 이 순서): ① 인물 자신의 문서와 asserted 한 다리의 카드·관계 ② 그 밖의 비인물 카드 ③ 입력된 원고 발췌.
    공개 회차가 기준 회차 뒤인 카드와 그 뒤 기억은 후보가 아니다. 인물 자신의 문서는 인물 입력(`known`)에 따로 있어 순위에서 뺀다(BM25의 idf·평균 길이에는 든다).
    벡터는 카드·관계에만 쓰고 원고 발췌는 BM25 목록에만 든다. 인물의 기준 회차 뒤 원고 발췌는 입력에서 빼고, 원고(kind=manuscript)가 아닌 발췌는 시점을 보증할 수 없어 쓰지 않고 늘 gap으로 남긴다.
    gaps는 BM25 순위에 든 후보 중 필터가 이유를 남기며 뺀 것이다. 질문에 낱말이 없으면 모델 없이 빈 결과다.
    ponytail: BM25 색인을 호출마다 후보 문서로 다시 만들고, 임베딩 캐시 키가 인물의 허용 후보 목록이라 인물이 캐시 칸(4)보다 많으면 다시 임베딩한다.
    """
    judge = _character_judge(world, character_id, episode)  # 늦은 시점의 스냅샷·모르는 인물은 모델을 부르기 전에 ValueError
    skipped = [Gap(ref=f'manuscript:{e.id}', reason=_EXCERPT_GAPS[e.kind]) for e in manuscript if e.kind != 'manuscript']
    manuscript = [e for e in manuscript if e.kind == 'manuscript' and e.episode <= episode]
    if not tokenize(query):
        return RecallResult(items=[], gaps=skipped, stage=3)
    cards = {c.id: c for c in world.cards}
    shown = [c for c in world.cards if c.revealFromEpisode is None or c.revealFromEpisode <= episode]
    near_relations = [r for r in world.relations if r.polarity == 'asserted' and character_id in (r.source, r.target)
                      and r.source in cards and r.target in cards]
    near = {character_id, *(end for r in near_relations for end in (r.source, r.target))}

    def kept(ref: str) -> bool:  # 인물 자신의 문서(기준 회차 이하 기억까지)와 이웃의 본문
        owner, _, part = ref[5:].partition('#')
        memory = _EPISODE_DOC.fullmatch(part)
        return (not memory or int(memory.group(1)) <= episode) if owner == character_id else part in ('', 'identity')

    pool: dict[str, tuple[str, str]] = {}  # ref → (순위 문서, 항목 본문)
    for ref, (title, text) in _documents([c for c in shown if c.id in near]).items():
        if kept(ref):
            pool[ref] = (f'{title} {text}', text)
    for r in near_relations:
        said = relation_text(r, cards)
        pool[f'relation:{r.id}'] = (f'{said}\n{r.body}', said)
    for ref, (title, text) in _documents([c for c in shown if c.id not in near and c.cardType != 'character']).items():
        pool[ref] = (f'{title} {text}', text)
    for e in manuscript:
        pool.setdefault(f'manuscript:{e.id}', (e.quote, e.quote))
    verdicts = {ref: judge(ref, text) for ref, (_, text) in pool.items()}
    hits = _bm25_score(_bm25_build([(ref, doc) for ref, (doc, _) in pool.items()]), query)
    allowed = dict.fromkeys(ref for ref, (ok, _) in verdicts.items() if ok and ref.partition('#')[0] != f'card:{character_id}')
    bm25 = [ref for ref, _ in hits if ref in allowed]
    cosines = dict(_cosines(query, [(ref, pool[ref][0]) for ref in allowed if not ref.startswith('manuscript:')]))
    vector = sorted(cosines, key=lambda ref: -cosines[ref])
    items = [RecallItem(ref=ref, source='manuscript' if ref.startswith('manuscript:') else 'bm25', text=pool[ref][1], rank=n, score=score)
             for n, (ref, score) in enumerate(rrf([bm25, vector])[:k], 1)]
    return RecallResult(items=items, gaps=[Gap(ref=ref, reason=verdicts[ref][1]) for ref, _ in hits if verdicts[ref][1]] + skipped, stage=3)


def _recall(world: WorldSnapshot, character_id: str | None, episode: int, query: str, stage: Literal[0, 1, 2, 3] = 3,
            manuscript: Sequence[Excerpt] = (), k: int = 8) -> RecallResult:
    """한 번의 조회. 단계는 앞 단계에 하나씩 쌓인다(`stage`는 0~3, `k`는 1 이상).

    0 = PPR 그래프(카드·관계), 1 = + `manuscript` 발췌(받은 순서가 순위), 2 = + 카드·인물 문서 BM25, 3 = + 인물 시점 필터.
    1단계부터는 순위를 RRF로 합치고(source는 처음 찾은 방식) 0단계는 PPR 점수 그대로다. `character_id=None`이면 3단계도 2단계와 같다(거르지 않는다).
    `character_id`가 있는 3단계는 위 순서가 아니라 `_character_recall`(DEC-64)이 한다. 그때 `world`는 `episode` 이전 시점의 관계여야 한다(더 늦으면 ValueError).
    """
    if stage == 3 and character_id is not None:
        return _character_recall(world, character_id, episode, query, manuscript, k)
    graph = _graph(world, query)
    rankings = [[ref for ref, _, _ in graph]]
    found = {ref: ('graph', text) for ref, text, _ in graph}
    if stage >= 1:
        rankings.append([f'manuscript:{e.id}' for e in manuscript])
        for e in manuscript:
            found.setdefault(f'manuscript:{e.id}', ('manuscript', e.quote))
    if stage >= 2:
        prepared = _prepared(world)
        docs = prepared.docs
        hits = _bm25_score(prepared.bm25, query)
        rankings.append([ref for ref, _ in hits])
        for ref, _ in hits:
            found.setdefault(ref, ('bm25', docs[ref][1]))
    ranked = [(ref, score) for ref, _, score in graph] if stage == 0 else rrf(rankings)
    items = [RecallItem(ref=ref, source=found[ref][0], text=found[ref][1], rank=n, score=score) for n, (ref, score) in enumerate(ranked[:k], 1)]
    return RecallResult(items=items, gaps=[], stage=stage)


def _recalled(world: WorldSnapshot, items: list[RecallItem]) -> dict:
    """추적용 회상 결과: 항목의 ref·점수와, 카드 항목(`card:<id>[#문서]`)은 카드 id·제목. 본문(text)은 담지 않는다."""
    titles = {c.id: c.title for c in world.cards}
    recalled = []
    for i in items:
        kind, _, rest = i.ref.partition(':')
        card_id = rest.partition('#')[0]
        recalled.append({'ref': i.ref, **({'card_id': card_id, 'title': titles.get(card_id)} if kind == 'card' else {}), 'score': i.score})
    return {'recalled': recalled, 'count': len(items)}


CONTEXT_LIMIT = 60_000
SETTINGS_TRIMMED = '세계관이 커서 요청과 관련된 설정 {count}개만 참고했어요.'
SEARCH_FALLBACK = '원고 의미 검색을 쓸 수 없어 낱말 검색으로 찾았어요.'


def _as_of(world: WorldSnapshot, episode: int) -> WorldSnapshot:
    """`episode_settings`와 같은 거르기: 그 회차까지 공개된 카드, 그 회차까지의 기억, 양 끝이 공개된 관계."""
    cards = [c.model_copy(update={'episodes': {n: text for n, text in c.episodes.items() if n <= episode}})
             for c in world.cards if c.revealFromEpisode is None or c.revealFromEpisode <= episode]
    ids = {c.id for c in cards}
    relations = [r for r in world.relations if r.source in ids and r.target in ids]
    return world.model_copy(update={'cards': cards, 'relations': relations, 'episode': episode})


def _setting_ref(ref: str) -> str:
    # recall은 인물 카드를 `card:<id>#identity|soul|goal|epNN`으로 나누고, 설정 항목은 카드당 `card:<id>` 하나다.
    kind, _, rest = ref.partition(':')
    return f'card:{rest.partition("#")[0]}' if kind == 'card' else ref


# ponytail: 프로세스 안 LRU(작품·versionId·본문 길이, 최대 8). 프로세스가 다시 뜨면 비고, 길이가 같은 채 본문만 바뀌면 옛 문단을 쓴다.
_MANUSCRIPTS: OrderedDict[tuple, list[tuple[int, str, str, str]]] = OrderedDict()
_UNSET = object()


def _paragraphs(body: str) -> list[str]:
    """빈 줄로 나눈 문단을 1,000자 안 묶음으로 잇는다. 묶음과 1,000자 분할은 원문 슬라이스다."""
    spans, start = [], 0
    for sep in re.finditer(r'\n\s*\n', body):
        spans.append((start, sep.start()))
        start = sep.end()
    spans.append((start, len(body)))
    pieces = []
    for begin, end in spans:
        chunk = body[begin:end]
        if not chunk.strip():
            continue
        pieces.append((begin + len(chunk) - len(chunk.lstrip()), end - (len(chunk) - len(chunk.rstrip()))))
    chunks, buf = [], None

    def emit():
        nonlocal buf
        if buf:
            chunks.append(body[buf[0]:buf[1]])
            buf = None

    for begin, end in pieces:
        while end - begin > 1000:
            emit()
            chunks.append(body[begin:begin + 1000])
            begin += 1000
        if begin >= end:
            continue
        if buf and end - buf[0] > 1000:
            emit()
        buf = (begin, end) if buf is None else (buf[0], end)
    emit()
    return chunks


def manuscript_passages(work_id: str, episodes: list, episode: int, query: str) -> list[dict]:
    """기준 회차까지의 발행 본문을 문단 묶음으로 자르고 `bm25_rank` 순서로 `{ref,type,title,text,episode}`를 돌려준다.

    기준 회차보다 뒤 회차는 색인에도 넣지 않는다. 같은 작품·같은 versionId 묶음은 프로세스 안에서 다시 자르지 않는다.
    """
    visible = [row for row in episodes if isinstance(row, dict) and isinstance(row.get('number'), int) and not isinstance(row.get('number'), bool)
               and 1 <= row['number'] <= episode and isinstance(row.get('body'), str)]
    key = (work_id, tuple((row['number'], str(row.get('versionId') or ''), len(row['body'])) for row in visible))
    cached = _MANUSCRIPTS.get(key)
    if cached is None:
        cached = [(row['number'], str(row.get('versionId') or ''), row['title'] if isinstance(row.get('title'), str) else '', chunk)
                  for row in visible for chunk in _paragraphs(row['body'])]
        _MANUSCRIPTS[key] = cached
        while len(_MANUSCRIPTS) > 8:
            _MANUSCRIPTS.popitem(last=False)
    else:
        _MANUSCRIPTS.move_to_end(key)
    if not cached:
        return []
    ranked = bm25_rank(query, [(str(i), f'{title}\n{text}') for i, (_, _, title, text) in enumerate(cached)])
    return [{'ref': f'manuscript:{cached[int(ref)][0]}:{ref}', 'type': 'manuscript',
             'title': cached[int(ref)][2] or f'{cached[int(ref)][0]}화', 'text': cached[int(ref)][3], 'episode': cached[int(ref)][0]}
            for ref, _score in ranked]


def _setting_docs(snapshot: WorldSnapshot, by_ref: dict) -> list[tuple[str, str]]:
    """BM25와 E5가 같이 보는 문서: 카드(인물은 IDENTITY·SOUL·GOAL·회차별 기억을 따로)와 관계. `by_ref`에 있는 설정의 것만 남긴다."""
    cards = {c.id: c for c in snapshot.cards}
    docs = [(ref, f'{title} {text}') for ref, (title, text) in _documents(snapshot.cards).items()]
    docs += [(f'relation:{r.id}', f'{relation_text(r, cards)}\n{r.body}') for r in snapshot.relations if r.source in cards and r.target in cards]
    return [(ref, text) for ref, text in docs if _setting_ref(ref) in by_ref]


def _ranked(snapshot: WorldSnapshot, episode: int, query: str, settings: list[dict], passages: list[dict]) -> list[dict]:
    """기존 원고 위치를 보존하고 나머지는 허용된 설정·관계의 E5 코사인 순위로 채운다(DEC-63)."""
    snapshot = _as_of(snapshot, episode)
    allowed = {item['ref']: item for item in episode_settings(snapshot, episode)}
    by_ref = {item['ref']: allowed[item['ref']] for item in settings if item['ref'] in allowed}
    passages_by_ref = {item['ref']: item for item in passages if item['text'].strip()}
    docs = _setting_docs(snapshot, by_ref)
    order, seen = [], set()
    for ref, _ in rrf([list(passages_by_ref), [ref for ref, _ in bm25_rank(query, docs)]]):
        ref = ref if ref.startswith('manuscript:') else _setting_ref(ref)
        found = passages_by_ref.get(ref) if ref.startswith('manuscript:') else by_ref.get(ref)
        if found is not None and ref not in seen:
            seen.add(ref)
            order.append(found)
    candidates = iter(_by_cosine(query, docs, by_ref))
    filled = [item if item['ref'].startswith('manuscript:') else next(candidates) for item in order]
    return filled + list(candidates)


def _by_relevance(snapshot: WorldSnapshot, query: str, settings: list[dict]) -> list[dict]:
    """예산 안 설정 전부를 질문과의 E5 코사인 순으로 늘어놓는다. 문서가 없는(본문이 빈) 설정은 원래 순서로 뒤에 둔다."""
    by_ref = {item['ref']: item for item in settings}
    ranked = _by_cosine(query, _setting_docs(snapshot, by_ref), by_ref)
    ranked_refs = {item['ref'] for item in ranked}
    return ranked + [item for item in settings if item['ref'] not in ranked_refs]


def _by_cosine(query: str, docs: list[tuple[str, str]], by_ref: dict) -> list[dict]:
    """`docs`를 질문과의 E5 코사인 순으로 늘어놓고, 설정마다 한 번(인물은 가장 가까운 조각)씩 `by_ref`의 항목으로 돌려준다."""
    ranked, used = [], set()
    for ref, _ in sorted(_cosines(query, docs), key=lambda pair: -pair[1]):
        ref = _setting_ref(ref)
        if ref not in used:
            used.add(ref)
            ranked.append(by_ref[ref])
    return ranked


def _cosines(query: str, docs: list[tuple[str, str]]) -> list[tuple[str, float]]:
    """`docs`의 (ref, 질문과의 E5 코사인). 작가 검색(DEC-63)과 인물 회상(DEC-64)이 같이 쓴다. 문서가 없으면 모델을 부르지 않는다."""
    from app.story_qa import service as story_qa
    from app.story_qa.errors import StoryQaFailure

    if not docs:
        return []
    try:
        encoder = story_qa.get_encoder()
        query_vector = encoder.encode([_e5_input(encoder, 'query', query)])[0]
        vectors = _embeddings(encoder, docs)
        qnorm = math.sqrt(sum(value * value for value in query_vector))
        scored = []
        for (ref, _), vector in zip(docs, vectors, strict=True):
            norm = math.sqrt(sum(value * value for value in vector))
            scored.append((ref, sum(a * b for a, b in zip(query_vector, vector, strict=True)) / (qnorm * norm)))
        return scored
    except ValueError:
        raise StoryQaFailure(422, '원고 임베딩 입력 한도 초과') from None
    except Exception:
        raise StoryQaFailure(503, '로컬 원고 임베딩을 실행할 수 없습니다.') from None


def _e5_input(encoder, kind: str, text: str) -> str:
    """평가와 같이 접두어를 포함해 앞 512토큰, 본문 앞 1,800자만 쓴다."""
    prefix, value = f'{kind}: ', text[:1800]
    offsets = encoder.tokenizer.encode(prefix + value).offsets
    if len(offsets) > 512:
        end = max((end for _, end in offsets[:511]), default=len(prefix))  # 끝 특수 토큰 한 칸을 남긴다.
        value = value[:max(0, end - len(prefix))]
    return prefix + value


# ponytail: 최대 4개 문서 목록을 메모리에만 보관한다(작가 검색은 스냅샷별, 인물 회상은 인물의 허용 후보별). 요청마다 질문 1회 인코딩과 순수 파이썬 코사인(문서 수×384)이 들고(Q&A는 예산 안에서도, 인물 회상은 매 턴),
# 재시작 시 문서 임베딩을 다시 계산하며 대형 세계관의 첫 요청은 느리다; 필요하면 카드 임베딩을 영속화하고 코사인을 numpy로 옮긴다.
_EMBEDDINGS: OrderedDict[tuple, list[array]] = OrderedDict()


def _embeddings(encoder, docs: list[tuple[str, str]]) -> list[array]:
    key = (encoder, hashlib.sha256(json.dumps(docs, ensure_ascii=False).encode()).digest())
    with _RECALL_LOCK:
        cached = _EMBEDDINGS.get(key)
        if cached is not None:
            _EMBEDDINGS.move_to_end(key)
            return cached
    vectors = []
    for start in range(0, len(docs), 16):
        texts = [_e5_input(encoder, 'passage', text) for _, text in docs[start:start + 16]]
        vectors.extend(array('f', vector) for vector in encoder.encode(texts))
    with _RECALL_LOCK:
        _EMBEDDINGS[key] = vectors
        _EMBEDDINGS.move_to_end(key)
        while len(_EMBEDDINGS) > 4:
            _EMBEDDINGS.popitem(last=False)
    return vectors


def _latest_manuscript(rows: list, episode: int) -> dict | None:
    """기준 회차까지 발행본 중 가장 최근 회차의 끝 1,000자. 질문이 빗나가도 이어쓸 원고가 비지 않게 한다."""
    visible = [row for row in rows if isinstance(row, dict) and isinstance(row.get('number'), int) and not isinstance(row.get('number'), bool)
               and 1 <= row['number'] <= episode and isinstance(row.get('body'), str) and row['body'].strip()]
    if not visible:
        return None
    row = max(visible, key=lambda item: item['number'])
    title = row['title'] if isinstance(row.get('title'), str) else ''
    return {'ref': f'manuscript:{row["number"]}:tail', 'type': 'manuscript', 'title': title or f'{row["number"]}화',
            'text': row['body'][-1000:], 'episode': row['number']}


def _covers(anchor: dict, items: list[dict]) -> bool:
    return any(item.get('episode') == anchor['episode'] and (anchor['text'] in item.get('text', '') or item.get('text', '') in anchor['text'])
               for item in items)


def _word_manuscripts(content_mcp, work_id: str, episode: int, query: str, tail: bool):
    raw = content_mcp.call('work_manuscript_read', {'id': work_id, 'episode': episode})
    rows = [row for row in raw if isinstance(row, dict)] if isinstance(raw, list) else []
    published = sum(1 for row in rows if isinstance(row.get('number'), int) and not isinstance(row.get('number'), bool) and 1 <= row['number'] <= episode)
    passages = manuscript_passages(work_id, rows, episode, query)
    anchor = _latest_manuscript(rows, episode) if tail else None  # ponytail: 끝 1,000자. 질문이 안 맞아도 기준 회차의 발행 원고는 남긴다.
    if anchor is not None and not _covers(anchor, passages):
        passages = [anchor, *passages]
    return passages, published, anchor


def _search_manuscripts(scope: dict, query: str, episode: int):
    """범위 토큰의 Elasticsearch 발췌. Content 503이면 None. 다른 검색 오류는 그대로 올라간다."""
    from app.retrieval.errors import RetrievalUnavailable
    from app.retrieval.models import RetrievalScope
    from app.retrieval.service import retrieve

    try:
        result = retrieve(RetrievalScope.model_validate(scope), query)
    except RetrievalUnavailable:
        return None
    passages = [{'ref': item.id if item.id.startswith('manuscript:') else f'manuscript:{item.id}', 'type': 'manuscript',
                 'title': item.title, 'text': item.quote, 'episode': item.episode}
                for item in result.excerpts if item.kind == 'manuscript' and item.episode <= episode]
    numbers = {ref.number for ref in result.coverage.expected if 1 <= ref.number <= episode}
    latest = max((item['episode'] for item in passages), default=None)
    anchor = next((item for item in reversed(passages) if item['episode'] == latest), None)
    return passages, len(numbers or {item['episode'] for item in passages}), anchor, max(numbers, default=None)


def context(work_id: str, episode: int, query: str, budget: int, world: dict | WorldSnapshot | None = _UNSET,
            measure: Callable[[list[dict], list[dict]], str] | None = None, scope: dict | None = None, *,
            manuscripts: Literal['search', 'word'] | None = 'search', tail: bool = False, rank_settings: bool = False,
            ) -> tuple[list[dict], list[dict], list[str], dict] | None:
    """세계관 설정과 발행 원고 발췌를 한 예산(글자 수) 안에 고른다. `(설정, 발췌, gaps, {published, world})`.

    설정이 예산 안이면 그 회차 공개 설정을 전부 넣고 남은 자리에 원고를 검색 순서로 넣는다. 넘치면 recall 순위대로 섞어 넣는다.
    일부만 넣으면 gaps 한 줄. 설정을 비워도 예산을 넘으면 None이다. `world`를 넘기면 세계관은 다시 읽지 않는다.
    원고 후보(`manuscripts`, 업무 Agent별 결정 #1055):
    - `search`(Q&A·집필): `scope` 토큰의 Elasticsearch 발췌. Content가 검색을 쓸 수 없으면(503) 낱말 검색으로 돌아가고 gaps에 한 줄을 남긴다.
      토큰이 없으면 원고를 찾지 않는다: Content는 기준 회차 이하에 발행 판본이 없을 때만 토큰을 빼므로(#729) 읽을 원고도 없다.
    - `word`(원고 검수): 질의어가 초안 전체라 토큰과 관계없이 발행 원고 낱말 검색(BM25)만 쓴다.
    - `None`(세계관 검토): 원고를 읽지도 찾지도 않는다.
    `tail`(집필)이면 기준 회차까지 가장 최근 발행 회차의 끝 1,000자(anchor)를 질의와 관계없이 넣는다.
    `rank_settings`(Q&A)이면 설정이 예산 안이어도 질문과의 E5 코사인 순(DEC-63, 예산을 넘을 때의 설정 순서와 같다)으로 돌려준다.
    Q&A는 발췌 상한(16건) 때문에 순서가 선택을 정한다. 다른 업무는 예산 안이면 설정을 전부 넣어 순서가 선택을 바꾸지 않으므로 E5를 부르지 않는다.
    """
    from app.content_mcp import service as content_mcp

    if world is _UNSET:
        world = content_mcp.linked_world(work_id, episode)
    search_gap, passages, published, anchor = None, [], 0, None
    if manuscripts == 'word':
        passages, published, anchor = _word_manuscripts(content_mcp, work_id, episode, query, tail)
    elif manuscripts == 'search' and scope and scope.get('scopeToken'):
        found = _search_manuscripts(scope, query, episode)
        if found is None:
            passages, published, anchor = _word_manuscripts(content_mcp, work_id, episode, query, tail)
            search_gap = SEARCH_FALLBACK
        else:
            passages, published, anchor, newest = found
            if not tail:
                anchor = None
            elif newest is not None and (anchor is None or anchor['episode'] < newest):
                # ponytail: 검색이 직전 발행 회차를 놓친 이어쓰기만 원고를 한 번 더 읽어 끝 1,000자를 붙인다.
                raw = content_mcp.call('work_manuscript_read', {'id': work_id, 'episode': episode})
                latest = _latest_manuscript(raw if isinstance(raw, list) else [], episode)
                if latest is not None:
                    passages, anchor = [latest, *passages], latest
    try:
        snapshot = _as_of(world, episode) if isinstance(world, WorldSnapshot) else _as_of(world_snapshot(world, episode), episode) if isinstance(world, dict) else None
    except ValueError:
        raise
    settings = episode_settings(snapshot, episode) if snapshot is not None else []

    def size(chosen: list[dict], picked: list[dict]) -> int:
        if measure is not None:
            return len(measure(chosen, picked))
        return len(json.dumps({'settings': chosen, 'excerpts': picked}, ensure_ascii=False, separators=(',', ':')))

    if size(settings, []) <= budget:
        chosen = _by_relevance(snapshot, query, settings) if rank_settings and settings else settings
        picked, trimmed = [], False
        for item in passages:
            if size(chosen, picked + [item]) > budget:
                break
            picked.append(item)
    elif size([], []) > budget:
        return None
    else:
        chosen, picked = [], []
        for item in _ranked(snapshot, episode, query, settings, passages):
            nxt = (chosen + [item], picked) if not item['ref'].startswith('manuscript:') else (chosen, picked + [item])
            if size(*nxt) > budget:
                break
            chosen, picked = nxt
        trimmed = True
    if anchor is not None and not _covers(anchor, picked):
        trial, narrowed, before = [anchor, *picked], chosen, len(chosen)
        while len(trial) > 1 and size(narrowed, trial) > budget:
            trial.pop()
        while trial and size(narrowed, trial) > budget and narrowed:
            narrowed = narrowed[:-1]
        if trial and size(narrowed, trial) <= budget:
            chosen, picked = narrowed, trial
            trimmed = trimmed or len(chosen) < before
    gaps = [SETTINGS_TRIMMED.format(count=len(chosen))] if trimmed else (
        [SETTINGS_TRIMMED.format(count=len(chosen) + len(picked))] if passages and len(picked) < len(passages) else [])
    if search_gap:
        gaps = [search_gap, *gaps]
    return chosen, picked, gaps, {'published': published, 'world': snapshot is not None}


def recall(world: WorldSnapshot, character_id: str | None, episode: int, query: str, stage: Literal[0, 1, 2, 3] = 3,
           manuscript: Sequence[Excerpt] = (), k: int = 8) -> RecallResult:
    """`_recall`(단계·k 규칙은 그쪽 설명)의 한 번의 조회를 `novelbrain.recall` 추적 span(retriever)으로 감싼다(DEC-58). 결과는 그대로다. 인물 3단계는 로컬 E5 모델을 부르므로 모델이 없거나 인코딩이 실패하면 `StoryQaFailure`가 그대로 올라온다(DEC-64).

    input은 인물(`character_id`, 나레이터는 None)·기준 회차·단계와 질문 앞 500자, output은 찾은 항목의 ref·점수와 카드 제목뿐이다.
    카드·관계·원고 본문은 설정 본문 참조 규칙에 따라 남기지 않는다. 실패하면 span이 ERROR로 남고 예외는 그대로 올라간다.
    ponytail: 요청 밖(평가 하네스 `eval/novelbrain`)에서 LANGFUSE 키가 있으면 호출마다 루트 trace가 생긴다. 하네스는 키 없이 돌린다.
    """
    with tracing.observe('novelbrain.recall', as_type='retriever',
                         input={'actor_id': character_id, 'episode': episode, 'stage': stage, 'query': query[:500]}) as span:
        result = _recall(world, character_id, episode, query, stage, manuscript, k)
        span.update(output=_recalled(world, result.items))
    return result
