"""인물 시뮬레이션의 모델 밖 로직(docs/design/character-simulation-contract.md): 세계관 읽기, 계획, 장면 상태, 턴 입력 조립.

장면은 턴 하나씩 이어 붙는다. 턴은 나레이션(전지적·3인칭 제한·1인칭), 독백(시점 인물의 속마음), 인물 대사다. 어느 턴을 쓸지는 연출 결정
(director.py)이 정하고, 이 모듈은 그 결정이 따라야 할 규칙(rules)과 턴을 쓰기 위한 입력을 만든다. 장면 에이전트(scene_agent.py)의
도구가 이 입력으로 모델을 부르고 미들웨어가 검사해 장면에 붙인다.
인물 호출마다 입력을 새로 조립하며 이전 인물의 입력·모델 대화 상태를 넘기지 않는다. 다른 인물에게는 인물이 겉으로 드러낸 행동·나레이션이
모두에게 알린 것(observed)만 장면 상태로 보이고 소설 문단(prose)의 속마음·독백은 가지 않는다. 근거 ref는 NovelBrain 형식
(`card:<id>#soul`·`relation:<id>`·`manuscript:<발췌 id>`)을 그대로 쓴다.
"""

import os
import re
import threading
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from pydantic import BaseModel, TypeAdapter, ValidationError

from app.content_mcp import service as content_mcp
from app.story_qa.models import Excerpt
from app.novelbrain import service as novelbrain
from app.novelbrain.models import Card, Relation, WorldSnapshot, world_snapshot
from app.retrieval import service as retrieval
from app.retrieval.errors import RetrievalUnavailable
from app.retrieval.models import RetrievalScope
from app.simulation import agent
from app.simulation.errors import SimulationFailure
from app.simulation.models import (GAP_LABELS, Action, Beat, Evidence, Narration, Note, Scene, SceneAction, SimulationPlan,
                                   SimulationResult, Trail, Turn, Verdict)

TURN_LIMIT = 12   # 인물 대사 턴 수 한도. 나레이션·독백은 세지 않는다.
MAX_TURNS = 40    # 나레이션·독백까지 합친 턴 수 안전 한도(연출이 서술만 되풀이하지 않게)
REGENERATIONS = 2
FORBIDDEN_LIMIT = 20  # 검사 입력의 금지 목록 상한(#646): 문단·직전 장면과 겹침이 큰 항목만 남긴다. 대사 검사는 원문 기반 평가(해리 포터 ④ 300문항)에서 입력 토큰이 77% 줄고 판정 정확도는 통계적으로 같았다. 독백·나레이션 검사도 같은 상한이다(평가 전)
SCENE_LINES = 6       # 금지 목록·관계를 고를 때 문단·전제와 함께 보는 직전 장면 줄 수
# 인물 입력(known)의 관계 줄 상한(#646). 같은 장면 인물과 이어진 관계는 상한과 무관하게 남기고 나머지는 장면과 BM25 점수가 높은 순으로 채운다.
# 48은 원문 기반 평가(simulation-original.md §11.3)에서 말투·의도가 유의하게 떨어지지 않은 V5의 값이다(24개인 V3는 입력이 바뀐 문항에서 말투가 떨어졌다). 상한 없는 세계관에서 다시 재기 전의 잠정값이다.
RELATION_LIMIT = 48
CUT = 200  # 모델이 쓴 이유·설명을 작가에게 보일 때 자르는 길이(Structured Outputs 스키마에는 길이 제약을 못 둔다)
KINDS = {'if': ['knowledge_leak', 'voice_mix', 'relation', 'premise'],
         'flow': ['knowledge_leak', 'voice_mix', 'relation', 'beat']}
NARRATOR = '나레이션'
NARRATOR_CARD = '나레이터'  # 제목이 이 말로 시작하는 카드(유형 무관)는 나레이션 문체 지침이다
NEEDS_TARGET = '시뮬레이션할 작품과 회차를 확인할 수 없어요.'
NO_LINKED_WORLD = '이 작품에 연결된 세계관이 없어 시뮬레이션을 실행할 수 없어요.'
NO_CHARACTERS = '연결된 세계관에 인물 카드가 없어 시뮬레이션을 실행할 수 없어요.'
BAD_WORLD = '세계관 응답을 확인할 수 없습니다.'
BAD_PLAN = '시뮬레이션 계획 모델 응답을 확인할 수 없습니다.'
BAD_ACTION = '시뮬레이션 모델 응답을 확인할 수 없습니다.'
BAD_NARRATION = '시뮬레이션 나레이션 모델 응답을 확인할 수 없습니다.'
BAD_VERDICT = '시뮬레이션 검사 모델 응답을 확인할 수 없습니다.'
INVALID_PLAN = '시뮬레이션 계획이 완성되지 않았거나 세계관에 없는 인물이 있어요.'
NOT_IN_WORLD = '연결된 세계관에 없는 인물이 있어요. 인물 카드를 다시 골라 주세요.'
NO_EXCERPTS = '원고 발췌 검색을 쓸 수 없어 세계관 설정만으로 진행했어요.'
SAME_PERSON = '같은 인물로 이어진 두 카드는 함께 고를 수 없어요. 다른 이름 카드와 본체 카드 중 하나만 골라 주세요.'
BAD_IDENTITY = '「동일 인물」 관계를 확인할 수 없어 시뮬레이션을 실행할 수 없어요. 인물 카드끼리, 다른 이름 카드 하나에 본체 하나로 한 방향으로만 이어 주세요.'

WORLD_CACHE = 'SIMULATION_WORLD_CACHE'  # 속도 스위치(#642): 기본 켜짐(#1052, 채팅은 턴마다 새 요청이라 꺼 두면 매 턴 세계관 전체를 다시 읽는다). 0이면 끈다
WORLD_CACHE_SLOTS = 32
# (세계관 id, 기준 회차) → (그때 목록의 draftRevision, read_world 결과).
# ponytail: 프로세스 안 dict이고 칸이 32개를 넘으면 가장 오래된 칸부터 버린다. 프로세스가 여럿이어도 목록(draftRevision)이 매번 맞춰 보니 낡은 값은 쓰지 않는다. LRU·TTL이 필요해지면 그때 바꾼다.
# read_world는 스레드(asyncio.to_thread)에서 돌아 칸을 비우고 채우는 구간만 락 하나로 지킨다(읽기는 dict.get 하나라 잠그지 않는다).
_WORLDS: dict[tuple[str, int], tuple[int, dict]] = {}
_WORLDS_LOCK = threading.Lock()
# (세계관 id, 기준 회차) → (revision, 읽기 응답의 cards 리스트, (스냅샷, 문체, 인물, 본체)).
# read_world가 같은 칸을 돌려줄 때만 쓴다. 호출자는 스냅샷·인물·본체를 고치지 않는다(고친 적이 없어 복사하지 않는다).
_BUILT: dict[tuple[str, int], tuple] = {}


class WorldLink(BaseModel):
    """`world_studio_list` 한 줄. linkedWorkId가 이 세계관에 연결된 작품이다(1:1, DEC-46). draftRevision은 저장·편집·복원마다 오르고
    relationshipStatus는 관계 저장이 끝나 있으면 'current'다. 세계관 읽기 캐시(#642)의 열쇠이고 목록이 주지 않으면 None이다."""
    worldId: str
    linkedWorkId: str | None = None
    draftRevision: int | None = None
    relationshipStatus: str | None = None


def read_world(work_id: str, episode: int) -> dict:
    """작품에 연결된 세계관을 기준 회차 시점으로 읽는다. 연결이 없으면 Fork가 이어받는 원작 세계관(읽기 전용, 공개 카드·Fork 기준 회차까지, #365)을 읽고,
    그것도 없으면 실패한다(대체 세계관을 찾지 않는다). 시작 양식의 인물 검증·장면 입력이 모두 이 한 곳의 카드 집합을 쓴다.

    「동일 인물」(identity) 관계만 최신 시점으로 한 번 더 읽어 `identity`로 덧붙인다(#485): 공개 회차 전에도 작가가 이어 둔 두 카드는 한 사람이라 기준 회차 시점으로는
    묶지 못한다. `relationships`는 기준 회차 시점 그대로라 나레이터·recall이 읽는 스냅샷에는 기준 회차 뒤의 정체가 섞이지 않고, `identity`는 한 사람으로 묶는 데(`_bodies`)만 쓴다.
    이어받은 세계관은 Content가 이미 Fork 기준 회차까지만 주므로 다시 읽지 않고 그 응답의 identity를 쓴다.
    연결된 세계관의 읽기 둘은 목록의 draftRevision이 같으면 재사용한다(기본 켜짐, `SIMULATION_WORLD_CACHE=0`이면 끈다)(이어받은 세계관은 캐시하지 않는다).
    """
    try:
        worlds = TypeAdapter(list[WorldLink]).validate_python(content_mcp.call('world_studio_list', {}))
    except ValidationError:
        raise SimulationFailure(502, BAD_WORLD) from None
    linked = next((w for w in worlds if w.linkedWorkId == work_id), None)
    if linked is not None:
        # 스위치가 켜져 있고 목록이 revision과 관계 저장 완료를 보증하면 같은 (세계관, 기준 회차)의 두 읽기를 재사용한다. 목록은 매번 읽어 고친 세계관은 다음 요청에 반영된다.
        slot = (linked.worldId, episode) if (os.environ.get(WORLD_CACHE) != '0' and linked.draftRevision is not None
                                             and linked.relationshipStatus == 'current') else None
        if slot and (hit := _WORLDS.get(slot)) and hit[0] == linked.draftRevision:
            return {**hit[1]}
        read = content_mcp.call('world_studio_read', {'id': linked.worldId, 'episode': str(episode)})
        found = {**read, 'identity': _identity_of(content_mcp.call('world_studio_read', {'id': linked.worldId}))}
        if slot:
            with _WORLDS_LOCK:
                if slot not in _WORLDS and len(_WORLDS) >= WORLD_CACHE_SLOTS:
                    del _WORLDS[next(iter(_WORLDS))]
                _WORLDS[slot] = (linked.draftRevision, found)
        return {**found}
    if (inherited := content_mcp.inherited_world(work_id, episode)) is None:
        raise SimulationFailure(409, NO_LINKED_WORLD)
    return {**inherited, 'identity': _identity_of(inherited)}


def _identity_of(read: dict) -> list:
    """응답의 「동일 인물」 관계 원본. 읽을 수 없는 응답은 BAD_WORLD다."""
    try:
        return [r for r in read.get('relationships') or [] if r.get('category') == 'identity']
    except (AttributeError, TypeError):
        raise SimulationFailure(502, BAD_WORLD) from None


def plan(request: str, history: list[str], target: dict | None) -> SimulationPlan:
    """작가 요청과 세계관 인물 목록(id·이름)으로 모드·전제·비트·참여 인물을 뽑는다.

    정하지 못한 값은 계획의 gaps()로 남기고 호출자가 작가에게 되묻는다. 모델이 세계관에 없는 인물 id나 한도 밖 값을 주면
    고치지 않고 실패한다.
    """
    work_id, episode = _target(target)
    read = read_world(work_id, episode)
    snapshot, _, identity = _world(read, episode)
    characters, bodies = _characters(snapshot, identity)
    cast = [{'id': c.id, 'name': c.title} for c in characters.values()]
    if not cast:
        raise SimulationFailure(409, NO_CHARACTERS)
    try:
        drafted = SimulationPlan.model_validate(agent.plan(request, history, cast).model_dump())
    except ValidationError:
        raise SimulationFailure(502, BAD_PLAN) from None
    if not set(drafted.characterIds) <= {c['id'] for c in cast}:
        raise SimulationFailure(502, BAD_PLAN)
    _one_person_each(drafted.characterIds, bodies)
    _filled(drafted.characterIds, characters, read)
    return drafted


def plan_from_form(form: SimulationPlan, target: dict | None) -> SimulationPlan:
    """[시뮬레이션] 버튼의 시작 양식을 계획으로 쓴다(계약 '버튼 진입'). 모델에게 묻지 않고 연결 세계관과 맞춰 보기만 한다.

    모드별 필수값이 빠졌거나 인물이 세계관의 활성 인물 카드가 아니면 되묻지 않고 실패한다(422).
    """
    if gaps := form.gaps():
        raise SimulationFailure(422, f'시뮬레이션 설정에 {", ".join(GAP_LABELS[g] for g in gaps)}이(가) 빠졌어요.')
    work_id, episode = _target(target)
    read = read_world(work_id, episode)
    snapshot, _, identity = _world(read, episode)
    characters, bodies = _characters(snapshot, identity)
    if not set(form.characterIds) <= set(characters):
        raise SimulationFailure(422, NOT_IN_WORLD)
    _one_person_each(form.characterIds, bodies)
    _filled(form.characterIds, characters, read)
    return form


# --- 세계관·원고 발췌 ---------------------------------------------------------------------------------------------------

@dataclass
class World:
    """한 요청이 읽은 세계관(기준 회차 시점)과 원고 발췌. 나레이터 문체 카드는 style로 따로 두고 스냅샷에서 뺐다.

    notice는 원고 발췌를 받지 못하고 진행한 이유다(장면 결과에 알려 숨기지 않는다).
    """
    episode: int
    read: dict
    snapshot: WorldSnapshot
    style: list[dict]
    characters: dict[str, Card]
    manuscript: list[Excerpt]
    notice: str | None = None
    bodies: dict[str, str] = field(default_factory=dict)  # 「동일 인물」: 다른 이름 카드 id → 본체 카드 id


def _assemble(read: dict, episode: int):
    """read_world 캐시가 같은 revision을 돌려주면 스냅샷·문체·인물·본체를 다시 만들지 않는다.

    목록 revision이 바뀌거나 캐시가 꺼져 있으면 지금처럼 새로 조립한다. 반환한 객체를 호출자가 고치면 다음 요청도 그 값을 본다.
    """
    world_id, cards = read.get('worldId'), read.get('cards')
    slot = ((world_id, episode) if os.environ.get(WORLD_CACHE) != '0' and isinstance(world_id, str)
            and isinstance(cards, list) else None)
    cached = _WORLDS.get(slot) if slot else None
    # read_world는 캐시 적중 때 얕은 복사라 cards 리스트 객체가 같다. revision은 목록 값(_WORLDS)을 따른다.
    if cached is not None and cards is cached[1].get('cards'):
        revision = cached[0]
        with _WORLDS_LOCK:
            hit = _BUILT.get(slot)
            if hit and hit[0] == revision and hit[1] is cards:
                return hit[2]
        snapshot, style, identity = _world(read, episode)
        packed = (snapshot, style, *_characters(snapshot, identity))
        with _WORLDS_LOCK:
            hit = _BUILT.get(slot)
            if hit and hit[0] == revision and hit[1] is cards:
                return hit[2]
            _BUILT[slot] = (revision, cards, packed)
            while len(_BUILT) > WORLD_CACHE_SLOTS:
                del _BUILT[next(iter(_BUILT))]
        return packed
    snapshot, style, identity = _world(read, episode)
    return (snapshot, style, *_characters(snapshot, identity))


def load_world(target: dict | None, request: str, scope: dict | None) -> World:
    """연결 세계관을 읽고 scope가 있으면 Retrieval 발췌를 받는다. 발췌는 받은 그대로 recall에 넘기고 인물 필터가 원고만 쓴다.

    원고 발췌는 보조 근거라, Content가 원고 검색을 쓸 수 없다고(503) 답하면 발췌 없이 세계관 설정만으로 진행하고 notice를 남긴다.
    그 밖의 검색 오류(권한·범위·형식·기타 서버 오류, 우리 쪽 설정·연결 실패)는 숨기지 않고 그대로 실패한다.

    ponytail: 검색어는 이번 요청 문장 하나다. 턴마다 다시 찾으려면 recall 호출 옆으로 옮긴다.
    """
    work_id, episode = _target(target)
    read = read_world(work_id, episode)
    snapshot, style, characters, bodies = _assemble(read, episode)
    manuscript, notice = [], None
    if scope:
        try:
            manuscript = retrieval.retrieve(RetrievalScope.model_validate(scope), request).excerpts
        except RetrievalUnavailable:
            notice = NO_EXCERPTS
    return World(episode, read, snapshot, style, characters, manuscript, notice, bodies)


def world_from(read: dict, episode: int) -> World:
    """이미 읽은 세계관 응답(read_world와 같은 모양: world_studio_read + identity)으로 World를 만든다. Content를 읽거나 원고 발췌를 찾지 않는다.

    Content가 응답을 요청에 실어 보내는 호출자(AI 자율 연재: 일정 실행이라 사용자 토큰이 없다)가 쓴다. load_world의 변환과 같다.
    """
    snapshot, style, identity = _world(read, episode)
    characters, bodies = _characters(snapshot, identity)
    return World(episode, read, snapshot, style, characters, [], None, bodies)


@dataclass
class SceneContext:
    """장면 에이전트 한 번의 실행(요청 하나)이 쓰는 값. 체크포인트에 넣지 않고 요청마다 바깥 그래프가 새로 만든다."""
    plan: SimulationPlan
    target: dict | None
    request: str
    scope: dict | None  # 재개마다 Content가 새로 서명한 조회 토큰으로 바뀐다
    steps: list[dict]   # 바깥 그래프의 단계 목록. 대기·이벤트 payload에 장면의 현재 결과를 끼워 넣는다
    pausing: bool       # 대화 안이면 턴 사이에서 멈춘다. 대화가 없으면 끝까지 한 번에 실행한다
    overlap: bool = True  # 검사 중 다음 턴을 미리 만든다. 자율 연재는 버린 턴도 크레딧에 남아 끈다.
    loaded: World | None = field(default=None, repr=False)
    views: dict = field(default_factory=dict, repr=False)  # 이번 요청에서 조립한 턴 입력. 같은 턴의 재생성이 다시 조회하지 않게 한다
    ahead: object | None = field(default=None, repr=False)  # 진행 중 검사(asyncio.Task). 체크포인트에 넣지 않는다(#1052).
    preview: Scene | None = field(default=None, repr=False)  # 검사 전 턴을 붙인 다음 턴 입력. 장면 결과·step에는 들어가지 않는다.
    ready_decision: object | None = field(default=None, repr=False)  # 검사가 통과하면 그대로 쓸 다음 턴의 연출.
    ready_made: dict | None = field(default=None, repr=False)  # 그 연출로 이미 쓴 다음 턴. 그래프가 다시 쓰지 않는다.
    hold: list | None = field(default=None, repr=False)  # 다음 턴의 모델 사용량. 노드를 넘어가도 같은 요청 객체가 가진다.
    drafts: list | None = field(default=None, repr=False)  # 진행 스트림으로만 보내는 초안. 그래프 상태·체크포인트에는 넣지 않는다.
    draft_attempt: int = field(default=0, repr=False)  # 지금 쓰는 턴의 다시 쓰기 횟수(0=첫 생성).
    draft_at: float | None = field(default=None, repr=False)  # 초안을 마지막으로 보낸 시각. 300ms 빈도 제한에 쓴다.
    draft_held: bool = field(default=False, repr=False)  # 빈도 제한으로 아직 못 보낸 초안이 있다. 마지막 글은 이어서 보낸다.

    def world(self) -> World:
        """첫 호출 때 한 번 읽는다. 한 요청 안의 재생성·검사가 같은 세계관을 쓴다."""
        if self.loaded is None:
            self.loaded = load_world(self.target, self.request, self.scope)
        return self.loaded

    def step(self, scene: Scene) -> dict:
        """장면의 현재 결과를 담은 단계 항목. 끝난 장면만 completed이고 멈춘 장면은 failed로 이유를 보인다."""
        status = {'completed': 'completed', 'paused': 'not_started', 'running': 'not_started'}.get(scene.result.status, 'failed')
        step = next(s for s in self.steps if s['feature'] == 'character_simulation')
        return {**{k: v for k, v in step.items() if k != 'error'}, 'status': status, 'result': scene.result.model_dump(mode='json'),
                **({'error': scene.error} if scene.error else {})}

    def live_steps(self, scene: Scene) -> list[dict]:
        return [self.step(scene) if s['feature'] == 'character_simulation' else s for s in self.steps]


def _world(read: dict, episode: int) -> tuple[WorldSnapshot, list[dict], list[Relation]]:
    """세계관 스냅샷(기준 회차 시점 관계뿐)과 나레이터 문체 지침, 한 사람으로 묶는 데만 쓰는 최신 시점의 「동일 인물」 관계.
    제목이 '나레이터'로 시작하는 카드는 유형과 상관없이 문체 지침이라 스냅샷에서 뺀다.

    인물 카드면 IDENTITY와 SOUL을 함께 지침으로 쓴다. 그래서 인물로 고를 수도 없고 인물의 입력에 들어가지도 않는다.
    """
    try:
        snapshot = world_snapshot(read, episode)
        identity = world_snapshot({**read, 'relationships': read.get('identity') or []}, episode).relations
    except ValueError:
        raise SimulationFailure(502, BAD_WORLD) from None
    narrators = {c.id: c for c in snapshot.cards if unicodedata.normalize('NFC', c.title).strip().startswith(NARRATOR_CARD)}
    style = [{'ref': f'card:{c.id}', 'title': c.title, 'text': '\n\n'.join(t for t in (c.text, c.soul) if t.strip())}
             for c in narrators.values()]
    rest = snapshot.model_copy(update={'cards': [c for c in snapshot.cards if c.id not in narrators],
                                       'relations': [r for r in snapshot.relations if not {r.source, r.target} & set(narrators)]})
    return rest, style, identity


# 나레이터 조회는 load_world 스냅샷이 아니라 여기서 자른 복사본을 쓴다. 같은 스냅샷·회차면 그 복사본을 다시 써 회상 색인이 남는다.
_VISIBLE_SLOTS = 4
_VISIBLE: OrderedDict[tuple, tuple] = OrderedDict()
_VISIBLE_LOCK = threading.Lock()


def _visible(snapshot: WorldSnapshot, episode: int) -> WorldSnapshot:
    """전지적 나레이터가 보는 세계관: 기준 회차에 공개된 카드와 그 회차까지의 기억만(인물 시점 필터는 없다)."""
    key = (id(snapshot), episode)
    with _VISIBLE_LOCK:
        hit = _VISIBLE.get(key)
        if hit is not None and hit[0] is snapshot:
            _VISIBLE.move_to_end(key)
            return hit[1]
    cards = [c.model_copy(update={'episodes': {n: t for n, t in c.episodes.items() if n <= episode}})
             for c in snapshot.cards if c.revealFromEpisode is None or c.revealFromEpisode <= episode]
    ids = {c.id for c in cards}
    built = snapshot.model_copy(update={'cards': cards, 'relations': [r for r in snapshot.relations if r.source in ids and r.target in ids]})
    with _VISIBLE_LOCK:
        hit = _VISIBLE.get(key)
        if hit is not None and hit[0] is snapshot:
            return hit[1]
        _VISIBLE[key] = (snapshot, built)
        _VISIBLE.move_to_end(key)
        while len(_VISIBLE) > _VISIBLE_SLOTS:
            _VISIBLE.popitem(last=False)
    return built


def _target(target: dict | None) -> tuple[str, int]:
    """작품과 세계관을 읽을 기준 회차. 반영 회차(episode)가 근거 회차와 다르면(발행 전 초안) 지식 상한은 근거 회차(baseEpisode)다."""
    if not target:
        raise SimulationFailure(422, NEEDS_TARGET)
    return target['workId'], target.get('baseEpisode') or target['episode']


def _characters(snapshot: WorldSnapshot, identity: list[Relation]) -> tuple[dict[str, Card], dict[str, str]]:
    """활성 인물 카드와 「동일 인물」(다른 이름 카드 id → 본체 카드 id). 삭제 카드·모양이 어긋난 characterDocs는 world_snapshot이 이미 걸러 냈다.

    다른 이름 카드는 이름과 본문(IDENTITY)이 자기 것이고 SOUL·GOAL·회차 기억은 본체 카드의 것이다(#485). 그러니 작가가 어느 쪽을 골라도 그 카드의 이름으로,
    본체의 문서로 연기한다. 관계를 기록하지 않은 두 카드는 두 사람이다.
    """
    people = {c.id: c for c in snapshot.cards if c.cardType == 'character'}
    bodies = _bodies(identity, {c.id for c in snapshot.cards}, people)
    return {i: c.model_copy(update=people[bodies[i]].model_dump(include={'soul', 'goal', 'episodes'})) if i in bodies else c
            for i, c in people.items()}, bodies


def _bodies(identity: list[Relation], known: set[str], people: dict[str, Card]) -> dict[str, str]:
    """최신 시점의 「동일 인물」 관계(다른 이름 카드 → 본체 카드)로 묶는다. 부정(denied)은 이은 것이 아니고, 스냅샷에서 뺀 카드(나레이터 카드)에 닿는 관계는 없던 것으로 본다.

    서버가 저장하지 않는 모양(인물이 아닌 카드, 방향 없음, 다른 이름 카드에 본체가 둘, 본체가 다시 다른 이름인 사슬·순환)이 오면 한 사람으로 묶을 수 없어
    고쳐 쓰지 않고 실패한다. 서버는 저장 회차 시점만 확인하므로 뒤 회차에 이은 관계와의 충돌이 여기서 드러날 수 있다.
    """
    bodies: dict[str, str] = {}
    for r in identity:
        if r.category != 'identity' or r.polarity == 'denied' or not {r.source, r.target} <= known:
            continue
        if r.direction != 'directed' or not {r.source, r.target} <= set(people) or r.source in bodies:
            raise SimulationFailure(409, BAD_IDENTITY)
        bodies[r.source] = r.target
    if any(body in bodies for body in bodies.values()):
        raise SimulationFailure(409, BAD_IDENTITY)
    return bodies


def _one_person_each(ids: list[str], bodies: dict[str, str]) -> None:
    """같은 사람의 카드를 두 장 고르면 거절한다(#485). 한 사람이 자기와 말하는 장면이 되기 때문이다."""
    people = [bodies.get(i, i) for i in dict.fromkeys(ids)]
    if len(set(people)) != len(people):
        raise SimulationFailure(422, SAME_PERSON)


def _filled(ids: list[str], characters: dict[str, Card], read: dict) -> None:
    """고른 인물의 필수 인물 문서가 모두 있는지 본다(#357). 빈 문서는 사실로 채우지 않고 시작 자체를 거절한다(화면의 `missingCharacterDocs`와 같은 규칙).

    필수는 IDENTITY.md(카드 본문)·SOUL.md이고 GOAL.md는 선택이다(#624): 목표가 없으면 인물은 성격·기억·장면 상황으로 연기하고 목표를 지어내지 않는다(`_docs`가 빈 문서를 뺀다).
    판정은 「동일 인물」을 합친 카드(`_characters`)의 문서로 한다. 이어받은 원작 세계관(`work_inherited_world` 응답에만 있는 `upto`가 있다)은 SOUL.md·GOAL.md가
    작가용이라 이어받지 않으므로(#365) IDENTITY.md만 본다.
    """
    inherited = 'upto' in read
    gaps = []
    for i in dict.fromkeys(ids):
        card = characters[i]
        docs = [('IDENTITY.md', card.text), *([] if inherited else [('SOUL.md', card.soul)])]
        if empty := [name for name, body in docs if not body.strip()]:
            gaps.append(f'{card.title}({", ".join(empty)})')
    if gaps:
        raise SimulationFailure(422, f'인물 문서가 비어 있어요: {", ".join(gaps)}. 세계관 관리 화면에서 채워 주세요.')


# --- 장면 상태(순수 함수) ----------------------------------------------------------------------------------------------

def new_scene(plan: SimulationPlan) -> Scene:
    flow = plan.mode == 'flow'
    beats = [Beat(index=i, text=t, status='pending') for i, t in enumerate(plan.beats)] if flow else []
    return Scene(result=SimulationResult(mode=plan.mode, premise=None if flow else plan.premise, beats=beats, turns=[],
                                         status='running', stopReason=None))


def check_plan(plan: SimulationPlan, world: World) -> None:
    """계획이 끝까지 정해졌고 인물이 지금 세계관의 활성 인물 카드인지 확인한다. 세계관은 요청마다 다시 읽으므로 그 사이 바뀔 수 있다."""
    if plan.gaps() or not set(plan.characterIds) <= set(world.characters):
        raise SimulationFailure(422, INVALID_PLAN)
    _one_person_each(plan.characterIds, world.bodies)
    _filled(plan.characterIds, world.characters, world.read)


def current_beat(result: SimulationResult) -> Beat | None:
    return next((b for b in result.beats if b.status == 'pending'), None)


def _sync_beats(scene: Scene) -> None:
    """비트의 끝남은 턴 기록에서 다시 센다. 지운 턴이 끝냈던 비트와 거부했던 비트는 다시 진행 중이 된다."""
    for beat in scene.result.beats:
        beat.status = 'done' if any(e.beat == beat.index and e.done for e in scene.trail) else 'pending'
        beat.rejectedBy = None


def apply_action(scene: Scene, action: SceneAction) -> Scene:
    """작가의 조작을 장면에 반영한다(모델 호출 없음). 턴 번호가 장면 안인지는 호출자가 확인한다.

    edit는 그 턴을 작가 글로 바꾸고, stop은 지금까지로 끝낸다. next·redo는 다음 턴을 쓰게 하며 redo는 그 턴부터 뒤를 지우고
    같은 연출(인물·시점)로 그 턴만 다시 쓴다. 끝난 장면에 next를 해도 기존 줄(마무리 나레이션 포함)은 그대로 두고 이야기만 다시 열어 뒤에 붙인다.
    """
    if action.action == 'stop':
        return finish_scene(scene)
    scene = scene.model_copy(deep=True)
    result, trail = scene.result, scene.trail
    note = (action.note or '').strip() or None
    if action.action == 'edit':
        turn = result.turns[action.turn]
        turn.prose, turn.editedByAuthor, turn.checks = action.text.strip(), True, []
        trail[action.turn].observed = '' if turn.kind == 'monologue' else turn.prose  # 독백은 다른 인물에게 보이지 않는다
        return scene
    if action.action == 'redo':
        k = action.turn
        kept = trail[k]
        scene.redo, scene.memo, scene.hint = kept.decision, kept.note, note
        del result.turns[k:], trail[k:]
        result.notes = [n for n in result.notes if n.afterTurn < k]
        if note:
            result.notes.append(Note(afterTurn=k - 1, text=note))
    else:
        if result.status == 'completed':  # 끝난 이야기를 다시 연다: 마지막 비트가 다시 진행 중이 된다(줄은 지우지 않는다)
            for entry in trail:
                if entry.ended:
                    entry.ended = entry.done = False
        if note:
            scene.memo = note
            result.notes.append(Note(afterTurn=len(result.turns) - 1, text=note))
    result.status, result.stopReason, scene.error = 'paused', None, None
    _sync_beats(scene)
    return scene


def finish_scene(scene: Scene) -> Scene:
    """장면을 지금까지로 끝낸다(completed, 이유·오류 없음). 작가의 stop과, 마무리 나레이션을 생략하는 끝이 같은 결과다."""
    scene = scene.model_copy(deep=True)
    scene.result.status, scene.result.stopReason, scene.error = 'completed', None, None
    return scene


def rules(plan: SimulationPlan, scene: Scene) -> tuple[list[str], str | None]:
    """다음 턴의 규칙: (연출이 고를 수 있는 턴, 나레이션이 정해진 이유). 고를 수 있는 턴이 없으면 한도에 닿았다.
    이야기가 끝났는데 직전 턴이 나레이션이면 마무리 나레이션을 더하지 않으니 턴 없이 끝내라는 뜻으로 ([], 'done')을 준다.

    장면 시작·작가의 메모·이야기의 끝·흐름 모드의 비트 전환에는 나레이션(마무리는 end)이 먼저다. 그 밖에는 나레이션·독백·대사 중에서
    고르되 직전 턴이 나레이션이면 나레이션을 연달아 쓰지 않고(독백·대사만) 나레이션·독백이 두 번 이어지면 이번엔 대사다.
    """
    turns, trail = scene.result.turns, scene.trail
    if not trail:
        return ['narration'], 'opening'
    if scene.memo and len(turns) < MAX_TURNS:  # 메모도 전체 턴 안전 한도는 넘지 못한다(마무리는 한도에서도 쓴다)
        return ['narration'], 'note'
    if any(e.ended for e in trail):
        return ([], 'done') if turns[-1].kind == 'narration' else (['end'], 'closing')  # 나레이션을 연달아 쓰지 않으니 직전이 나레이션이면 마무리는 생략한다
    if turns[-1].kind == 'character' and trail[-1].done and len(turns) < MAX_TURNS:  # 비트 전환 나레이션도 전체 턴 안전 한도는 넘지 못한다
        return ['narration'], 'transition'
    if sum(t.kind == 'character' for t in turns) >= TURN_LIMIT or len(turns) >= MAX_TURNS:
        return [], None
    quiet = len(turns) >= 2 and all(t.kind != 'character' for t in turns[-2:])
    if quiet:
        return ['speech'], None
    return (['monologue', 'speech'] if turns[-1].kind == 'narration' else ['narration', 'monologue', 'speech']), None


def seen_lines(scene: Scene) -> list[dict]:
    """장면 상태: 지금까지 드러난 것. 인물이 겉으로 드러낸 행동과 나레이션이 알린 것뿐이고 독백·속마음은 없다."""
    return [{'ref': f'scene:{t.index}', 'by': t.characterName, 'text': e.observed} for t, e in zip(scene.result.turns, scene.trail) if e.observed]


def director_state(plan: SimulationPlan, scene: Scene, required: str | None) -> dict:
    """연출 결정 모델에 보이는 장면 요약. 인물 id·설정 문서·독백 내용은 없다."""
    result, beat = scene.result, current_beat(scene.result)
    lines = [{'kind': t.kind, 'by': t.characterName, 'pov': t.pov, **({'text': e.observed} if e.observed else {})}
             for t, e in zip(result.turns, scene.trail)]
    return {'mode': plan.mode, 'premise': result.premise, 'beats': [b.model_dump() for b in result.beats],
            'currentBeat': beat and {'index': beat.index, 'text': beat.text}, 'scene': lines[-8:],
            'notes': [n.model_dump() for n in result.notes], 'memoPending': bool(scene.memo),
            'spoken': sum(t.kind == 'character' for t in result.turns), 'limit': TURN_LIMIT, **({'required': required} if required else {})}


def with_notice(scene: Scene, notice: str | None) -> Scene:
    """장면 결과에 알림을 붙인다. 알림이 없거나 이미 같은 알림이면 그대로 돌려준다. 한 번 붙은 알림은 지우지 않는다(앞 턴이 그 조건으로 쓰였다)."""
    if not notice or scene.result.notice == notice:
        return scene
    scene = scene.model_copy(deep=True)
    scene.result.notice = notice
    return scene


def add_turn(scene: Scene, turn: Turn, entry: Trail) -> Scene:
    """통과한 턴을 장면에 붙인다. 쓴 메모·지시는 비우고 마무리 나레이션이면 장면이 끝난다."""
    scene = scene.model_copy(deep=True)
    scene.result.turns.append(turn)
    scene.trail.append(entry)
    scene.memo = scene.hint = scene.redo = scene.error = None
    _sync_beats(scene)
    scene.result.status, scene.result.stopReason = ('completed' if entry.closing else 'paused'), None
    return scene


def stop_scene(scene: Scene, message: str, status: str, reason: str | None = None, rejected: int | None = None, by: str | None = None) -> Scene:
    """멈춘 장면: 쌓은 턴과 작가의 메모는 그대로 두고 상태·이유만 바꾼다. rejected는 따르지 않은 비트 번호, by는 따르지 않은 인물의 카드 id다."""
    scene = scene.model_copy(deep=True)
    scene.result.status, scene.result.stopReason, scene.error = status, reason, message
    for beat in scene.result.beats:
        if beat.index == rejected:
            beat.status, beat.rejectedBy = 'rejected', by
    return scene


# --- 턴 입력 조립 ------------------------------------------------------------------------------------------------------

def _doc(ref: str, label: str, text: str) -> dict:
    return {'ref': ref, 'label': label, 'text': text}


def _memory_ref(card: Card, number: int) -> str:
    return f'card:{card.id}#ep{number:02d}'


def _docs(card: Card, episode: int, body: Card | None = None) -> tuple[list[dict], list[dict]]:
    """그 인물의 문서를 (기준 회차 이하라 아는 것, 아직 오지 않은 회차라 모르는 미래 기억)으로 나눈다. 빈 문서는 뺀다.

    [body]는 [card]가 가면 카드일 때의 본체 카드다(#485, 사용자 결정): 본체 IDENTITY에 가면 카드의 IDENTITY(그 이름으로 행세할 때의 모습)를 더한다.
    본체 카드를 골랐으면 본체 문서만 쓴다. SOUL·GOAL·회차 기억은 [card]에 이미 본체의 것이 들어 있다(_characters).
    """
    memories = sorted(card.episodes.items())
    identity = ([(f'card:{body.id}#identity', '정체(IDENTITY)', body.text), (f'card:{card.id}#identity', '이 이름으로 행세할 때의 모습(IDENTITY)', card.text)]
                if body else [(f'card:{card.id}#identity', '정체(IDENTITY)', card.text)])
    known = [*identity, (f'card:{card.id}#soul', '말투·사고(SOUL)', card.soul),
             (f'card:{card.id}#goal', '목표(GOAL)', card.goal),
             *((_memory_ref(card, n), f'{n}회차 기억', t) for n, t in memories if n <= episode)]
    future = [(_memory_ref(card, n), f'{n}회차 기억', t) for n, t in memories if n > episode]
    return [_doc(*d) for d in known if d[2].strip()], [_doc(*d) for d in future if d[2].strip()]


def _private(card: Card) -> list[dict]:
    """다른 인물만 아는 것: 목표와 모든 회차 기억(00회차의 시작 전 비밀 포함). 검사가 누설을 판정하는 기준이며 인물 입력에는 가지 않는다."""
    docs = [(f'card:{card.id}#goal', '목표(GOAL)', card.goal),
            *((_memory_ref(card, n), f'{n}회차 기억', t) for n, t in sorted(card.episodes.items()))]
    return [{**_doc(*d), 'owner': card.title} for d in docs if d[2].strip()]


def _relations(snapshot: WorldSnapshot, person: set[str]) -> list[dict]:
    """기준 회차 시점의 관계 중 그 사람의 카드(「동일 인물」이면 이어진 카드들)가 끝점인 것(삭제·끝점 없는 관계는 스냅샷이 이미 뺐다).
    같은 사람의 두 카드 사이의 관계(identity)는 관계 문서가 아니라 한 사람이라는 뜻이라 넣지 않는다.

    상대 카드가 기준 회차에 아직 공개되지 않았으면 뺀다. 관계 문장에 상대 제목이 드러나기 때문이며 recall의 인물 필터와 같은 규칙이다.
    문장은 'A → B 「관계명」 = B는 A의 관계명'으로 읽히게 쓴다(DEC-54): 방향 있는 관계는 'A의 관계명: B', 부정이면 끝에 '아님'(`novelbrain.relation_text`, 화면과 같은 읽기).
    설명(body)과 부정 여부는 스냅샷의 것이다: 응답 원본이 아니라 스냅샷에서 읽어야 본문 링크(DEC-53)가 글자로 벗겨진 채 인물 입력에 든다.
    """
    cards = {c.id: c for c in snapshot.cards}
    items = []
    for r in snapshot.relations:
        mine = {r.source, r.target} & person
        if not mine or len(mine) == 2:
            continue
        other = cards[r.target if r.source in mine else r.source]
        if other.revealFromEpisode is not None and other.revealFromEpisode > snapshot.episode:
            continue
        said = novelbrain.relation_text(r, cards)
        items.append(_doc(f'relation:{r.id}', '관계', f'{said} — {r.body}' if r.body else said))
    return items


def _person(world: World, card_id: str) -> set[str]:
    """같은 사람의 카드 id 전부: 본체와 그 다른 이름 카드들(「동일 인물」)이다. 고른 카드가 어느 쪽이든 같고, 묶이지 않은 카드는 그 카드 하나다."""
    body = world.bodies.get(card_id, card_id)
    return {body, *(i for i, b in world.bodies.items() if b == body)}


def _scene_relations(snapshot: WorldSnapshot, person: set[str], together: set[str], query: str) -> list[dict]:
    """_relations 중 RELATION_LIMIT개까지만 싣는다(#646). together(같은 장면에 나오는 다른 인물들의 카드)가 끝점인 관계는 상한과 무관하게 모두 남기고,
    나머지는 query(장면의 전제·지금 비트·직전 줄)와 BM25 점수가 높은 순으로 상한까지 채운다(점수가 없는 관계는 채우지 않는다). 원래 순서를 지키고 상한 이하면 그대로 돌려준다.

    ponytail: 낱말·음절 bigram BM25(`novelbrain.bm25_rank`)라 같은 뜻의 다른 낱말로 가리킨 관계는 점수가 낮다. 필요하면 recall의 PPR 순위를 RRF로 합친다. 줄인 관계도 recall이 같은 장면으로 찾으면 조회 항목으로 다시 들어온다.
    """
    items = _relations(snapshot, person)
    if len(items) <= RELATION_LIMIT:
        return items
    ends = {f'relation:{r.id}': {r.source, r.target} for r in snapshot.relations}
    paired = {d['ref'] for d in items if ends[d['ref']] & together}
    ranked = novelbrain.bm25_rank(query, [(d['ref'], d['text']) for d in items if d['ref'] not in paired])
    keep = paired | {ref for ref, _ in ranked[:max(RELATION_LIMIT - len(paired), 0)]}
    return [d for d in items if d['ref'] in keep]


def _direction(plan: SimulationPlan, beat: Beat | None) -> dict:
    """인물에게는 지금 비트(흐름) 또는 IF 전제만 보인다. 뒤의 비트는 미래 정보라 넣지 않는다."""
    if plan.mode == 'if':
        return {'mode': 'if', 'premise': {'ref': 'premise', 'text': plan.premise}}
    return {'mode': 'flow', **({'currentBeat': {'ref': f'beat:{beat.index}', 'text': beat.text}} if beat else {})}


def _query(direction: dict, seen: list[dict], lines: int = 1) -> str:
    """recall 검색어: 지금 비트나 전제와 가장 최근에 드러난 일(lines줄). 관계를 고를 때는 직전 SCENE_LINES줄을 본다."""
    goal = direction.get('premise') or direction.get('currentBeat') or {'text': ''}
    return ' '.join([goal['text'], *(s['text'] for s in seen[-lines:])]).strip()


def character_view(plan: SimulationPlan, world: World, scene: Scene, actor: Card) -> tuple[dict, dict, list[Evidence]]:
    """그 인물이 아는 것만으로 조립한 모델 입력과 검사 보조 자료(금지 목록·다른 인물의 말투), 조회 근거.

    인물 대사와 그 인물 시점의 나레이션·독백이 같은 입력을 쓴다. 입력은 호출마다 새로 만들고 이전 인물의 입력은 넘기지 않는다.
    관계 줄은 RELATION_LIMIT개를 넘으면 장면 관련분만 싣는다(같은 장면에 나오는 다른 인물과의 관계는 늘 싣는다, _scene_relations).
    """
    direction, seen = _direction(plan, current_beat(scene.result)), seen_lines(scene)
    recalled = novelbrain.recall(world.snapshot, actor.id, world.episode, _query(direction, seen), stage=3, manuscript=world.manuscript)
    own, future = _docs(actor, world.episode, world.characters.get(world.bodies.get(actor.id, '')))
    cast = [world.characters[i] for i in plan.characterIds]
    together = {i for c in cast if c.id != actor.id for i in _person(world, c.id)}   # 장면에 함께 나오는 다른 인물들의 카드(「동일 인물」이면 이어진 카드 모두)
    # 자기 관계는 같은 사람(「동일 인물」: 본체와 그 다른 이름들)의 모든 카드가 끝점인 관계를 합친 것이다. 이름은 고른 카드의 것만 쓴다(self·present).
    # ponytail: recall은 고른 카드 기준이라 다른 쪽 카드에만 이어진 사건·물건 카드의 본문은 Gap으로 남는다(관계 문장은 위에서 합쳐 넣는다). 필요하면 filter_for_character에 같은 사람의 id 집합을 넘긴다.
    mine = [*own, *_scene_relations(world.snapshot, _person(world, actor.id), together, _query(direction, seen, SCENE_LINES))]
    taken = {d['ref'] for d in mine}
    known = [*mine, *({'ref': i.ref, 'label': f'조회({i.source})', 'text': i.text} for i in recalled.items if i.ref not in taken)]
    asked = {'self': {'id': actor.id, 'name': actor.title}, 'known': known, 'present': [c.title for c in cast],
             'scene': seen, 'direction': direction}
    refs = {d['ref'] for d in known}
    others = [{'ref': f'card:{c.id}#identity', 'name': c.title, 'text': c.text,
               'relations': [f'relation:{r.id}' for r in world.snapshot.relations if {r.source, r.target} == {actor.id, c.id} and f'relation:{r.id}' in refs]}
              for c in cast if c.id != actor.id and c.text.strip()]  # 호칭 검사용: 그 인물이 누구이고 화자와 어떤 관계인지(인물 입력에는 가지 않는다)
    extra = {'forbidden': [*future, *(d for c in cast if c.id != actor.id for d in _private(c))],
             'voices': [{'ref': f'card:{c.id}#soul', 'name': c.title, 'text': c.soul} for c in cast if c.id != actor.id and c.soul.strip()],
             'others': others}
    return asked, extra, [Evidence(ref=i.ref, source=i.source) for i in recalled.items]


def narrator_view(plan: SimulationPlan, world: World, scene: Scene) -> tuple[dict, dict, list[Evidence]]:
    """전지적 나레이터의 모델 입력: 기준 회차까지의 세계관(2단계 조회, 인물 시점 필터 없음)과 원고 발췌. 금지 목록은 미래 정보뿐이다."""
    direction, seen = _direction(plan, current_beat(scene.result)), seen_lines(scene)
    manuscript = [e for e in world.manuscript if e.kind == 'manuscript' and e.episode <= world.episode]
    recalled = novelbrain.recall(_visible(world.snapshot, world.episode), None, world.episode, _query(direction, seen), stage=2,
                                 manuscript=manuscript)
    asked = {'self': {'id': None, 'name': NARRATOR},
             'known': [{'ref': i.ref, 'label': f'조회({i.source})', 'text': i.text} for i in recalled.items],
             'present': [world.characters[i].title for i in plan.characterIds], 'scene': seen, 'direction': direction}
    future = [{**d, 'owner': c.title} for c in world.snapshot.cards if c.cardType == 'character' for d in _docs(c, world.episode)[1]]
    hidden = [{**_doc(f'card:{c.id}', '아직 공개되지 않은 설정', c.text), 'owner': c.title} for c in world.snapshot.cards
              if c.revealFromEpisode is not None and c.revealFromEpisode > world.episode]
    return asked, {'forbidden': [*future, *hidden], 'voices': []}, [Evidence(ref=i.ref, source=i.source) for i in recalled.items]


def narration_input(plan: SimulationPlan, world: World, scene: Scene, purpose: str, pov: str) -> dict:
    """나레이터 모델 입력에 더하는 값: 쓰는 이유, 시점, 장면 계획, 문체 지침, 작가의 끼어들기 기록.

    계획의 비트는 전지적 서술만 전체를 본다. 독백·3인칭 제한·1인칭 서술은 인물이 아직 모르는 뒤의 비트를 받지 않고 지금 비트까지만
    받는다(_direction이 인물에게 지금 비트만 주는 것과 같은 이유다). 모든 비트가 끝났으면 뒤의 비트가 없어 전체를 준다.
    """
    result = scene.result
    kind, _, who = pov.partition(':')
    beat = current_beat(result)
    beats = result.beats if kind == 'omniscient' or beat is None else result.beats[:beat.index + 1]
    written = [t.prose for t in result.turns if t.kind == 'narration'][-3:]  # 반복을 피하려고 전지적 서술에만 보인다(인물 시점은 그 인물이 아는 것만)
    return {'purpose': purpose, 'pov': {'kind': kind, 'character': world.characters[who].title if who in world.characters else None},
            'plan': {'mode': plan.mode, 'premise': result.premise, 'beats': [b.model_dump() for b in beats]},
            'style': world.style, 'notes': [n.model_dump() for n in result.notes], **({'alreadyWritten': written} if kind == 'omniscient' else {})}


def check_kinds(plan: SimulationPlan, kind: str, pov: str) -> list[str]:
    """턴에 거는 검사. 대사는 전 항목, 독백·1인칭 서술은 지식 범위와 말투, 그 밖의 서술은 지식 범위(전지적은 미래 누설)만 본다."""
    if kind == 'character':
        return KINDS[plan.mode]
    return ['knowledge_leak', 'voice_mix'] if kind == 'monologue' or pov.startswith('first:') else ['knowledge_leak']


DIALOGUE_QUOTES = ('"', '"')  # 통일할 대사 따옴표: 원고와 사용자 요구(지문 + "대사")에 맞춘 직선 큰따옴표(코디네이터 결정 2026-11-14). DEC-48은 정하지 않는다.
_QUOTED = re.compile(r'「([^」\n]*)」|『([^』\n]*)』|"([^"\n]*)"|“([^“”\n]*)”')
_DIALOGUE = re.compile(r'“[^”]*(?:”|$)|"[^"]*(?:"|$)')  # 둥근·직선 큰따옴표 모두 대사로 보고, 닫히지 않은 대사는 끝까지 대사로 본다
_FIRST_PERSON = re.compile(r'(?:^|[.!?…]\s+)(?:저는|제가|저도|나는(?!\s*(?:듯|새))|내가|나도)(?![가-힣])')  # '나는 듯한 걸음'의 나는(날다)은 뺀다
_PLAIN_FORMAL = re.compile(r'(?:[었았였겠있없]소|하오|시오)$')  # 하오체


def normalize_quotes(text: str) -> str:
    """대사 따옴표를 DIALOGUE_QUOTES(직선 큰따옴표)로 통일한다(「」·『』·둥근 큰따옴표). 짝이 없는 따옴표와 작은따옴표는 건드리지 않는다."""
    return _QUOTED.sub(lambda m: DIALOGUE_QUOTES[0] + next(g for g in m.groups() if g is not None) + DIALOGUE_QUOTES[1], text)


def action_style(pov: str, actor: Card) -> dict:
    """인물 턴의 행동 묘사(대사 밖의 서술)가 따를 인칭. 인물의 말투는 대사 안에서만 쓰고 행동 묘사는 서술체(-다)다.

    1인칭 시점이고 그 시점 인물이 이 인물일 때만 1인칭이고, 그 밖(전지적·3인칭 제한·다른 인물의 1인칭 시점)은 3인칭이다.
    """
    return {'person': 'first' if pov == f'first:{actor.id}' else 'third', 'subject': actor.title}


def style_problem(prose: str, style: dict | None) -> str | None:
    """행동 묘사(대사 밖의 글)가 인칭·문체를 확실히 어기면 이유를, 아니면 None. 모델 검사 앞에서 확실한 경우만 거른다.

    3인칭이어야 하는데 문장 첫머리가 저는·나는 같은 1인칭이거나, 문장이 합쇼체(-ㅂ니다)·하오체(-소)로 끝나는 경우다. 대사 안의 글은 보지 않는다.
    ponytail: 한국어 어미 휴리스틱이라 드문 거짓 양성이 있다. 그 턴은 재생성되고 계속 어기면 말투 섞임으로 멈춘다.
    """
    if not style:
        return None
    for part in _DIALOGUE.split(prose):
        part = part.strip()
        if style['person'] == 'third' and _FIRST_PERSON.search(part):
            return '3인칭으로 써야 하는 행동 묘사가 1인칭이에요.'
        for sentence in re.split(r'(?<=[.!?…])\s+', part):
            end = sentence.rstrip('.!?…\'" ')
            if _PLAIN_FORMAL.search(end) or (end.endswith('니다') and len(end) > 2 and '가' <= end[-3] <= '힣' and (ord(end[-3]) - 0xAC00) % 28 == 17):
                return '행동 묘사가 인물의 말투(합쇼체·하오체)로 쓰였어요. 서술체(-다)로 써야 해요.'
    return None


REPEAT_RATIO, REPEAT_MIN = 0.8, 10  # 같은 인물의 앞선 대사와 이만큼 비슷하면(공백·기호를 뺀 글자 기준) 되풀이다. 이보다 짧은 대사는 상투어라 보지 않는다


def _spoken(prose: str) -> str:
    """대사(큰따옴표 안)만 이어 붙이고 공백·문장부호를 뺀다. 행동 묘사는 보지 않는다."""
    return re.sub(r'[\W_]+', '', ''.join(m.group(0).strip('“”"') for m in _DIALOGUE.finditer(prose)))


def repeated_line(prose: str, earlier: list[str]) -> bool:
    """같은 인물이 앞서 한 대사(earlier는 그 인물의 앞선 턴 본문)와 거의 같은 대사를 되풀이했는지. 다른 인물의 대사와는 비교하지 않는다.

    ponytail: 정규화한 글자열의 단순 유사도(difflib)다. 말만 바꿔 같은 내용을 되풀이하는 것은 못 잡는다. 대사는 짧아 autojunk는 끈다(켜 두면 200자 넘는 글에서 자주 나오는 글자를 비교에서 뺀다).
    """
    now = _spoken(prose)
    return len(now) >= REPEAT_MIN and any(SequenceMatcher(None, now, before, autojunk=False).ratio() >= REPEAT_RATIO
                                          for before in map(_spoken, earlier) if len(before) >= REPEAT_MIN)


def acted(action: Action) -> Action:
    if not action.prose.strip() or not action.observed.strip():
        raise SimulationFailure(502, BAD_ACTION)
    return action


def narrated(narration: Narration, monologue: bool) -> Narration:
    """나레이션·독백 응답 확인: 본문이 있어야 하고, 나레이션은 모두에게 알릴 것(observed)도 있어야 한다."""
    if not narration.prose.strip() or (not monologue and not narration.observed.strip()):
        raise SimulationFailure(502, BAD_NARRATION)
    return narration


def _grams(text: str) -> set[str]:
    folded = re.sub(r'[\W_]+', '', text)
    return {folded[i:i + 2] for i in range(len(folded) - 1)}


def relevant(docs: list[dict], query: str, cap: int) -> list[dict]:
    """docs({text, …}) 중 query와 두 글자 조각이 많이 겹치는 cap개를 원래 순서대로. cap 이하면 그대로 돌려준다.

    ponytail: 두 글자 조각의 겹침 개수라 낱말을 바꿔 말한 누설은 점수가 낮다. 벡터·BM25가 필요해지면 recall 쪽 순위를 쓴다.
    """
    if len(docs) <= cap:
        return docs
    marks = _grams(query)
    keep = sorted(sorted(range(len(docs)), key=lambda i: -len(_grams(docs[i]['text']) & marks))[:cap])
    return [docs[i] for i in keep]


def check_payload(payload: dict, kinds: list[str], paragraph: str) -> dict:
    """검사 모델 입력: 턴 입력(payload)에 검사 종류와 검사할 문단을 더하고, 금지 목록(forbidden)은 문단·직전 장면 줄과 겹침이 큰 FORBIDDEN_LIMIT개로 줄인다(#646).
    대사·독백·나레이션 검사가 모두 이 입력을 쓴다(전지적 나레이션 검사의 금지 목록은 미공개 설정 전체라 가장 크다).
    줄인 범위 밖의 누설은 이 검사가 놓친다: 서버 규칙 검사(_problem)는 인칭·문체와 되풀이만 보고 누설은 판정하지 않는다. 대사 검사는 평가의 같은 문항 짝 비교에서
    정답 판정이 통계적으로 같았고(주입 거절 7↑12↓, p=0.36) 독백·나레이션 검사는 평가 전이다(#642 성적표로 다시 잰다)."""
    scene = ' '.join(line['text'] for line in payload.get('scene', [])[-SCENE_LINES:])
    return {**payload, 'checks': kinds, 'paragraph': paragraph, 'forbidden': relevant(payload.get('forbidden', []), f'{paragraph} {scene}', FORBIDDEN_LIMIT)}


def verify(verdict: Verdict, kinds: list[str], payload: dict) -> None:
    """요청한 검사가 정확히 한 번씩 있고, 위반 근거 ref가 검사 모델의 입력에 있는 것만 인정한다. 아니면 실패한다."""
    refs = {item['ref'] for key in ('known', 'scene', 'forbidden', 'voices', 'others') for item in payload.get(key, [])}
    refs |= {v['ref'] for v in payload['direction'].values() if isinstance(v, dict)}
    if sorted(c.kind for c in verdict.checks) != sorted(kinds) or any(r not in refs for c in verdict.checks for r in c.refs):
        raise SimulationFailure(502, BAD_VERDICT)
