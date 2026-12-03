import sys
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from app.content_mcp.errors import ContentMcpFailure
from app.story_qa.models import Excerpt
from app.retrieval.errors import RetrievalFailure, RetrievalUnavailable
from app.retrieval.models import RetrievalResult
from app.simulation import prompt, service
from app.simulation.errors import SimulationFailure
from app.simulation.models import CheckItem, Decision, Note, PlanDraft, SceneAction, SimulationPlan, Trail, Turn, Verdict

from .stubs import (EPISODE, GATE, INHERITED, KAEL, LINA, PLAN_FLOW, PLAN_IF, READ, REL, REL3, REL6, SHADOW, TARGET, WORLD, card, context, fake_content,
                    fake_novelbrain, recalled, relation, text)

STYLE, PERSONA, REMOVED = (f'00000000-0000-0000-0000-0000000000{n}' for n in ('a1', 'a2', 'ff'))
PERSONA_CARD = card(PERSONA, '나레이터 페르소나', 'PERSONA-ID 오래된 이야기꾼', docs={'soul': 'PERSONA-SOUL 느릿한 말투', 'goal': '', 'episodes': {}})
STYLE_CARD = card(STYLE, '나레이터 문체', 'STYLE-GUIDE 담담한 3인칭 현재형으로 쓴다', cardType='etc')
NARRATOR_WORLD = {**READ, 'cards': [*READ['cards'], STYLE_CARD, PERSONA_CARD]}
COVERAGE = {'expected': [], 'withVerifiedExcerpt': [], 'withoutVerifiedExcerpt': []}


# --- 세계관 읽기 -----------------------------------------------------------------------------------------------------

def test_world_is_the_one_linked_to_the_work_and_is_read_at_the_base_episode(monkeypatch):
    calls = fake_content(monkeypatch, worlds=[{'worldId': 'other', 'linkedWorkId': 'x'},
                                              {'worldId': WORLD, 'linkedWorkId': 'work'}])
    assert service.read_world('work', EPISODE) == {**READ, 'identity': []}
    # 기준 회차 시점으로 읽고, 「동일 인물」만 최신 시점으로 한 번 더 읽는다(회차 없이).
    assert calls == [('world_studio_list', {}), ('world_studio_read', {'id': WORLD, 'episode': '3'}), ('world_studio_read', {'id': WORLD})]


def test_a_409_from_the_episode_scoped_world_read_fails_as_it_is_and_is_never_retried_without_the_episode(monkeypatch):
    calls = []

    def call(tool, arguments):
        calls.append((tool, arguments))
        if tool == 'world_studio_list':
            return [{'worldId': WORLD, 'linkedWorkId': 'work'}]
        raise ContentMcpFailure(409, '이 세계관은 회차별 관계로 옮겨지지 않았어요.')

    monkeypatch.setattr(service.content_mcp, 'call', call)
    with pytest.raises(ContentMcpFailure) as error:
        service.read_world('work', EPISODE)
    assert (error.value.status, str(error.value)) == (409, '이 세계관은 회차별 관계로 옮겨지지 않았어요.')
    assert [(tool, args.get('episode')) for tool, args in calls] == [('world_studio_list', None), ('world_studio_read', str(EPISODE))]  # 회차를 생략한 재조회가 없다


def test_work_without_a_linked_world_or_an_inherited_one_fails_explicitly_without_reading_any_world(monkeypatch):
    calls = fake_content(monkeypatch, worlds=[{'worldId': WORLD, 'linkedWorkId': None}, {'worldId': 'o', 'linkedWorkId': 'x'}])
    with pytest.raises(SimulationFailure) as error:
        service.read_world('work', EPISODE)
    assert error.value.status == 409
    assert [tool for tool, _ in calls] == ['world_studio_list', 'work_inherited_world']  # 소유자 읽기(world_studio_read)로는 읽지 않는다


def test_a_fork_without_a_world_of_its_own_reads_the_original_world_it_inherits_up_to_the_base_episode(monkeypatch):
    calls = fake_content(monkeypatch, worlds=[], inherited=INHERITED)
    assert service.read_world('work', EPISODE) == {**INHERITED, 'identity': []}
    assert calls == [('world_studio_list', {}), ('work_inherited_world', {'id': 'work', 'upto': '3'})]


def test_a_world_linked_to_the_work_wins_over_the_inherited_one(monkeypatch):
    calls = fake_content(monkeypatch, inherited=INHERITED)
    assert service.read_world('work', EPISODE) == {**READ, 'identity': []}
    assert [tool for tool, _ in calls] == ['world_studio_list', 'world_studio_read', 'world_studio_read']


def test_inherited_world_failing_to_vouch_for_its_relations_stops_the_run_instead_of_continuing_without_them(monkeypatch):
    fake_content(monkeypatch, worlds=[], inherited={**INHERITED, 'relationshipStatus': 'unavailable'})
    with pytest.raises(ContentMcpFailure) as error:
        service.load_world(TARGET, '요청', None)
    assert error.value.status == 503


def test_inherited_characters_are_the_candidates_for_the_start_form_and_carry_no_author_only_docs(monkeypatch):
    fake_content(monkeypatch, worlds=[], inherited=INHERITED)
    world = service.load_world(TARGET, '요청', None)
    assert set(world.characters) == {KAEL, LINA}
    assert all(not c.soul and not c.goal and not c.episodes for c in world.characters.values())
    assert [r.id for r in world.snapshot.relations] == [REL]
    # 시작 양식 검증도 같은 집합이다: 이어받지 않은 카드·모르는 id는 거절한다.
    assert service.plan_from_form(PLAN_IF, TARGET) == PLAN_IF
    for other in (SHADOW, GATE, '00000000-0000-0000-0000-0000000000ee'):
        with pytest.raises(SimulationFailure) as error:
            service.plan_from_form(SimulationPlan(mode='if', premise='만약 ~했다면', characterIds=[KAEL, other]), TARGET)
        assert error.value.status == 422


def test_load_world_reads_the_linked_world_and_retrieves_excerpts_for_the_request_without_filtering_them(monkeypatch):
    calls = fake_content(monkeypatch)
    excerpts = [Excerpt(id='m', episode=2, quote='원고', kind='manuscript'), Excerpt(id='s', episode=2, quote='설정', kind='setting')]
    asked = []
    monkeypatch.setattr(service.retrieval, 'retrieve', lambda scope, question: asked.append((scope.scopeToken, question)) or
                        RetrievalResult(status='found', excerpts=excerpts, gaps=[], coverage=COVERAGE, steps=[]))
    world = service.load_world(TARGET, '카엘과 리나가 만나면', {'scopeToken': 'signed.token'})
    assert [tool for tool, _ in calls] == ['world_studio_list', 'world_studio_read', 'world_studio_read'] and asked == [('signed.token', '카엘과 리나가 만나면')]
    # 받은 발췌를 그대로 둔다. 원고가 아닌 발췌(설정·현재 관계)는 recall의 인물 필터가 gaps로 돌린다.
    assert [e.id for e in world.manuscript] == ['m', 's'] and set(world.characters) == {KAEL, LINA} and world.episode == EPISODE


BASE_TARGET = {'workId': 'work', 'episode': EPISODE + 2, 'baseEpisode': EPISODE}  # 발행은 기준 회차까지, 작가는 그보다 뒤 초안을 열었다


def test_the_world_is_read_at_the_base_episode_not_at_the_episode_the_scene_is_reflected_into(monkeypatch):
    calls = fake_content(monkeypatch)
    world = service.load_world(BASE_TARGET, '요청', None)
    # 관계는 기준 회차(3화)로 읽고, 「동일 인물」만 회차 없이(최신) 한 번 더 읽는다. 반영 회차(5화)로는 읽지 않는다.
    assert [args.get('episode') for tool, args in calls if tool == 'world_studio_read'] == [str(EPISODE), None]
    assert world.episode == EPISODE
    service.plan_from_form(SimulationPlan(mode='if', premise='만약 ~했다면', characterIds=[KAEL]), BASE_TARGET)
    assert [args.get('episode') for tool, args in calls if tool == 'world_studio_read'] == [str(EPISODE), None] * 2


def raising(error):
    def retrieve(scope, question):
        raise error
    return retrieve


def test_load_world_goes_on_without_excerpts_when_the_search_is_unavailable_and_carries_the_notice(monkeypatch):
    fake_content(monkeypatch)
    monkeypatch.setattr(service.retrieval, 'retrieve', raising(RetrievalUnavailable(503, '원고 Q&A를 사용할 수 없어요.')))
    world = service.load_world(TARGET, '요청', {'scopeToken': 'signed.token'})
    assert (world.manuscript, world.notice) == ([], '원고 발췌 검색을 쓸 수 없어 세계관 설정만으로 진행했어요.')
    assert world.notice == service.NO_EXCERPTS and set(world.characters) == {KAEL, LINA}  # 세계관 카드·관계는 그대로 읽는다


@pytest.mark.parametrize('error', [RetrievalFailure(403, 'x'), RetrievalFailure(404, 'x'), RetrievalFailure(409, '공개 원고 범위가 변경됐어요.'),
                                   RetrievalFailure(422, 'x'), RetrievalFailure(502, 'Content 검색에 실패했습니다.'),
                                   RetrievalFailure(503, 'Content 검색 설정이 필요합니다.')])  # 우리 쪽 503은 Content가 답한 것이 아니다
def test_every_other_retrieval_error_still_fails_the_world_load(monkeypatch, error):
    fake_content(monkeypatch)
    monkeypatch.setattr(service.retrieval, 'retrieve', raising(error))
    with pytest.raises(RetrievalFailure) as failure:
        service.load_world(TARGET, '요청', {'scopeToken': 'signed.token'})
    assert failure.value is error


def test_load_world_without_scope_does_not_retrieve(monkeypatch):
    fake_content(monkeypatch)
    monkeypatch.setattr(service.retrieval, 'retrieve', lambda *args: pytest.fail('scope가 없으면 검색하지 않는다'))
    assert service.load_world(TARGET, '요청', None).manuscript == []


def test_world_from_builds_the_same_world_from_a_read_response_without_reading_content_or_retrieving(monkeypatch):
    calls = fake_content(monkeypatch)
    loaded = service.load_world(TARGET, '요청', None)
    before = len(calls)

    built = service.world_from(loaded.read, EPISODE)

    assert len(calls) == before  # 호출자가 응답을 가져왔으니 Content를 읽지 않는다
    assert (built.episode, built.snapshot, built.style, built.characters, built.bodies) == (
        EPISODE, loaded.snapshot, loaded.style, loaded.characters, loaded.bodies)
    assert built.manuscript == [] and built.notice is None


def test_the_context_reads_the_world_once_for_the_whole_request(monkeypatch):
    calls = fake_content(monkeypatch)
    ctx = context()
    assert ctx.world() is ctx.world()
    assert [tool for tool, _ in calls] == ['world_studio_list', 'world_studio_read', 'world_studio_read']


# --- 계획 ------------------------------------------------------------------------------------------------------------

def test_plan_asks_the_model_with_character_names_only(monkeypatch):
    fake_content(monkeypatch)
    seen = []
    draft = PlanDraft(mode='flow', premise=None, beats=['성문 대면'], characterIds=[KAEL])
    monkeypatch.setattr(service.agent, 'plan', lambda *args: seen.append(args) or draft)
    plan = service.plan('카엘이 성문에서 리나를 막아서는 장면', ['이전 요청'], TARGET)
    assert plan == SimulationPlan(mode='flow', beats=['성문 대면'], characterIds=[KAEL])
    # 모델에는 인물 카드의 id·이름만 간다(장소·삭제 카드, 문서 본문은 없다).
    assert seen == [('카엘이 성문에서 리나를 막아서는 장면', ['이전 요청'],
                     [{'id': KAEL, 'name': '카엘'}, {'id': LINA, 'name': '리나'}])]


def test_plan_the_model_could_not_settle_is_returned_with_its_gaps_for_the_caller_to_ask(monkeypatch):
    fake_content(monkeypatch)
    monkeypatch.setattr(service.agent, 'plan', lambda *args: PlanDraft(mode=None, premise=None, beats=[], characterIds=[]))
    assert service.plan('뭔가 해 줘', [], TARGET).gaps() == ['mode', 'characterIds']


@pytest.mark.parametrize('draft', [
    PlanDraft(mode='if', premise='전제', beats=[], characterIds=['not-in-the-world']),
    PlanDraft(mode='flow', premise=None, beats=['비트'] * 9, characterIds=[KAEL]),
])
def test_plan_the_world_or_the_limits_do_not_allow_is_an_error_not_a_fix(monkeypatch, draft):
    fake_content(monkeypatch)
    monkeypatch.setattr(service.agent, 'plan', lambda *args: draft)
    with pytest.raises(SimulationFailure) as error:
        service.plan('요청', [], TARGET)
    assert error.value.status == 502


def test_world_without_character_cards_cannot_be_simulated(monkeypatch):
    fake_content(monkeypatch, read={**READ, 'cards': [READ['cards'][2]]})
    with pytest.raises(SimulationFailure) as error:
        service.plan('요청', [], TARGET)
    assert error.value.status == 409


@pytest.mark.parametrize('call', [lambda: service.plan('요청', [], None), lambda: service.plan_from_form(PLAN_IF, None),
                                  lambda: service.load_world(None, '요청', None)])
def test_plan_and_world_need_the_target_work_and_episode(call):
    with pytest.raises(SimulationFailure) as error:
        call()
    assert error.value.status == 422


def test_narrator_cards_are_style_guides_not_characters_the_plan_could_pick(monkeypatch):
    fake_content(monkeypatch, read=NARRATOR_WORLD)
    seen = []
    monkeypatch.setattr(service.agent, 'plan', lambda *args: seen.append(args[2]) or PlanDraft(mode=None, premise=None, beats=[], characterIds=[]))
    service.plan('요청', [], TARGET)
    assert [c['name'] for c in seen[0]] == ['카엘', '리나']


# --- 버튼 진입: 작가가 양식으로 정한 계획 ----------------------------------------------------------------------------------

def test_form_plan_is_used_as_it_is_after_checking_the_linked_world_without_asking_a_model(monkeypatch):
    calls = fake_content(monkeypatch)
    monkeypatch.setattr(service.agent, 'plan', lambda *args: pytest.fail('양식으로 정한 계획은 모델에게 묻지 않는다'))
    form = SimulationPlan(mode='flow', beats=['성문 대면'], characterIds=[KAEL, LINA])
    assert service.plan_from_form(form, TARGET) == form
    assert [tool for tool, _ in calls] == ['world_studio_list', 'world_studio_read', 'world_studio_read']


@pytest.mark.parametrize('form, said', [
    (SimulationPlan(mode='if', characterIds=[KAEL]), 'IF 전제'),
    (SimulationPlan(mode='flow', characterIds=[KAEL]), '장면 비트'),
    (SimulationPlan(mode='if', premise='만약 북문이 열려 있었다면?'), '참여 인물'),
    (SimulationPlan(characterIds=[KAEL]), '모드'),
    (SimulationPlan(mode='if', premise='전제', characterIds=['not-in-the-world']), '세계관에 없는 인물'),
    (SimulationPlan(mode='if', premise='전제', characterIds=[GATE]), '세계관에 없는 인물'),     # 인물 카드가 아니다(장소)
    (SimulationPlan(mode='if', premise='전제', characterIds=[REMOVED]), '세계관에 없는 인물'),  # 삭제된 인물 카드
    (SimulationPlan(mode='if', premise='전제', characterIds=[PERSONA]), '세계관에 없는 인물'),  # 나레이터 카드는 인물이 아니다
])
def test_form_plan_the_world_or_the_mode_does_not_allow_fails_clearly_instead_of_asking(monkeypatch, form, said):
    fake_content(monkeypatch, read=NARRATOR_WORLD)
    with pytest.raises(SimulationFailure) as error:
        service.plan_from_form(form, TARGET)
    assert error.value.status == 422 and said in str(error.value)


# --- 필수 인물 문서(#357·#624): IDENTITY.md·SOUL.md가 비면 고를 수 없고 GOAL.md는 선택이다 -----------------------------------------------------

def kael(body='KAEL-IDENTITY 북문을 지키는 기사', **docs):
    """카엘 카드. docs로 SOUL·GOAL을 바꾼다(기본은 둘 다 채움)."""
    return card(KAEL, '카엘', body, docs={'soul': 'KAEL-SOUL 퉁명스러운 반말', 'goal': 'KAEL-GOAL 왕가를 지킨다', 'episodes': {}, **docs})


def read_with(carded):
    """READ의 카엘 자리에 [carded]를 둔 세계관."""
    return {**READ, 'cards': [carded, *(c for c in READ['cards'] if c['id'] != carded['id'])]}


KAEL_ALONE = SimulationPlan(mode='if', premise='만약 북문이 열려 있었다면?', characterIds=[KAEL])
FILL_IN = '세계관 관리 화면에서 채워 주세요'


@pytest.mark.parametrize('carded, names', [
    (kael(soul=' \n'), ['SOUL.md']),
    (kael(body=''), ['IDENTITY.md']),
    (kael(body=' ', soul=''), ['IDENTITY.md', 'SOUL.md']),
    (card(KAEL, '카엘', 'KAEL-IDENTITY'), ['SOUL.md']),  # 인물 문서가 아예 없는 카드
])
def test_a_character_with_an_empty_required_doc_is_refused_and_the_error_names_the_docs(monkeypatch, carded, names):
    fake_content(monkeypatch, read=read_with(carded))
    with pytest.raises(SimulationFailure) as error:
        service.plan_from_form(KAEL_ALONE, TARGET)
    message = str(error.value)
    assert error.value.status == 422 and '카엘' in message and FILL_IN in message
    assert [name for name in ('IDENTITY.md', 'SOUL.md', 'GOAL.md') if name in message] == names  # 빈 문서 이름만 알린다(GOAL.md는 말하지 않는다)


def test_the_goal_doc_is_optional_so_a_character_without_a_goal_can_take_part(monkeypatch):
    fake_content(monkeypatch, read=read_with(kael(goal='  ')))
    assert service.plan_from_form(KAEL_ALONE, TARGET) == KAEL_ALONE
    service.check_plan(KAEL_ALONE, service.load_world(TARGET, '요청', None))  # 매 턴의 시작 확인도 통과한다


def test_the_chat_planning_paths_refuse_it_too_the_model_planned_start_and_the_start_check_of_every_turn(monkeypatch):
    fake_content(monkeypatch, read=read_with(kael(soul='')))
    monkeypatch.setattr(service.agent, 'plan', lambda *args: PlanDraft(mode='if', premise='전제', beats=[], characterIds=[KAEL]))
    with pytest.raises(SimulationFailure) as planned:
        service.plan('카엘로 만약 장면을', [], TARGET)
    with pytest.raises(SimulationFailure) as checked:
        service.check_plan(KAEL_ALONE, service.load_world(TARGET, '요청', None))
    assert (planned.value.status, checked.value.status) == (422, 422)
    assert str(planned.value) == str(checked.value) and 'SOUL.md' in str(checked.value)


def test_inherited_characters_are_judged_by_their_body_alone_because_the_authors_docs_are_never_inherited(monkeypatch):
    fake_content(monkeypatch, worlds=[], inherited=INHERITED)
    assert service.plan_from_form(PLAN_IF, TARGET) == PLAN_IF  # 이어받은 인물은 SOUL·GOAL이 없어도 된다(#365)
    blank = {**INHERITED, 'cards': [{**INHERITED['cards'][0], 'body': ' '}, INHERITED['cards'][1]]}
    fake_content(monkeypatch, worlds=[], inherited=blank)
    with pytest.raises(SimulationFailure) as error:
        service.plan_from_form(PLAN_IF, TARGET)
    assert error.value.status == 422 and 'IDENTITY.md' in str(error.value) and 'SOUL.md' not in str(error.value)


def test_a_missing_goal_is_left_out_of_the_characters_context_instead_of_being_invented(monkeypatch):
    fake_novelbrain(monkeypatch)  # 작성된 GOAL.md가 문맥에 들어가는 것은 아래 character_input 테스트들이 이미 지킨다
    _, (asked, _, _) = view(monkeypatch, plan=KAEL_ALONE, read=read_with(kael(goal='')))
    assert f'card:{KAEL}#goal' not in [doc['ref'] for doc in asked['known']] and '목표(GOAL)' not in text(asked['known'])
    assert {f'card:{KAEL}#identity', f'card:{KAEL}#soul'} <= {doc['ref'] for doc in asked['known']}  # 나머지 문서는 그대로다


# --- 장면 상태(순수 함수) ----------------------------------------------------------------------------------------------

def scene_of(plan=PLAN_IF, *entries):
    """entries는 ('narration'|'monologue'|'character', 트레일 값) 목록. 턴을 차례로 붙인 장면."""
    scene = service.new_scene(plan)
    for kind, flags in entries:
        who = KAEL if kind != 'narration' else None
        turn = Turn(index=len(scene.result.turns), kind=kind, characterId=who, characterName='카엘' if who else '나레이션',
                    prose=f'{kind}-{len(scene.result.turns)}', checks=[], regenerated=0, evidence=[])
        decision = Decision(turn={'narration': 'narration', 'monologue': 'monologue', 'character': 'speech'}[kind],
                            speaker=who if kind == 'character' else None, pov='omniscient' if kind == 'narration' else f'limited:{KAEL}')
        flags = {'observed': '' if kind == 'monologue' else f'{kind}-observed', **flags}
        scene = service.add_turn(scene, turn, Trail(decision=decision, **flags))
    return scene


@pytest.mark.parametrize('entries, plan, expected', [
    ([], PLAN_IF, (['narration'], 'opening')),
    ([('narration', {})], PLAN_IF, (['monologue', 'speech'], None)),                              # 직전이 나레이션이면 나레이션을 연달아 쓰지 않는다
    ([('narration', {}), ('character', {})], PLAN_IF, (['narration', 'monologue', 'speech'], None)),
    ([('narration', {}), ('character', {'ended': True, 'done': True})], PLAN_IF, (['end'], 'closing')),
    ([('narration', {}), ('character', {'ended': True, 'done': True}), ('narration', {})], PLAN_IF, ([], 'done')),  # 직전이 나레이션이면 마무리 나레이션도 더하지 않는다
    ([('narration', {}), ('character', {'ended': True, 'done': True}), ('monologue', {})], PLAN_IF, (['end'], 'closing')),  # 독백 뒤에는 마무리를 쓴다(나레이션만 막는다)
    ([('narration', {}), ('character', {'beat': 0, 'done': True})], PLAN_FLOW, (['narration'], 'transition')),
    ([('narration', {}), ('character', {'beat': 0, 'done': True, 'ended': True})], PLAN_FLOW, (['end'], 'closing')),
    ([('narration', {}), ('character', {}), ('monologue', {})], PLAN_IF, (['narration', 'monologue', 'speech'], None)),
    ([('narration', {}), ('character', {}), ('narration', {})], PLAN_IF, (['monologue', 'speech'], None)),
    ([('narration', {}), ('character', {'beat': 0, 'done': True}), ('narration', {})], PLAN_FLOW, (['monologue', 'speech'], None)),  # 비트 전환 나레이션 뒤에도 나레이션을 더하지 않는다
    ([('narration', {}), ('monologue', {})], PLAN_IF, (['speech'], None)),                        # 서술·독백이 두 번 이어지면 이번엔 대사
    ([('narration', {}), ('character', {}), ('monologue', {}), ('narration', {})], PLAN_IF, (['speech'], None)),
    ([('narration', {})] + [('character', {})] * 12, PLAN_IF, ([], None)),                      # 인물 대사 한도
])
def test_rules_decide_which_turns_the_director_may_pick_and_why_narration_is_required(entries, plan, expected):
    assert service.rules(plan, scene_of(plan, *entries)) == expected


def test_a_note_comes_before_every_other_rule_and_the_turn_cap_counts_every_kind():
    pending = scene_of(PLAN_IF, ('narration', {}), ('character', {'ended': True})).model_copy(update={'memo': '비가 온다'})
    assert service.rules(PLAN_IF, pending) == (['narration'], 'note')
    after_narration = scene_of(PLAN_IF, ('narration', {})).model_copy(update={'memo': '비가 온다'})
    assert service.rules(PLAN_IF, after_narration) == (['narration'], 'note')  # 작가의 메모는 나레이션 직후에도 나레이션으로 옮긴다
    assert service.rules(PLAN_IF, scene_of(PLAN_IF, ('narration', {}), *([('character', {}), ('narration', {}), ('monologue', {})] * 13))) == ([], None)
    # 작가의 메모도 전체 40턴 안전 한도는 넘지 못한다. 마무리는 한도에서도 쓴다(필수 마무리의 예외).
    cycle = [('character', {}), ('narration', {}), ('monologue', {}), ('narration', {})]
    at_cap = scene_of(PLAN_IF, ('narration', {}), *(cycle * 9), ('character', {}), ('narration', {}), ('monologue', {}))
    assert len(at_cap.result.turns) == 40
    assert service.rules(PLAN_IF, at_cap.model_copy(update={'memo': '비가 온다'})) == ([], None)
    assert service.rules(PLAN_IF, scene_of(PLAN_IF, ('narration', {}), *(cycle * 9), ('character', {}), ('narration', {})).model_copy(update={'memo': '비가 온다'})) == (['narration'], 'note')
    ended_at_cap = scene_of(PLAN_IF, ('narration', {}), *(cycle * 9), ('character', {}), ('narration', {}), ('character', {'ended': True}))
    assert len(ended_at_cap.result.turns) == 40 and service.rules(PLAN_IF, ended_at_cap) == (['end'], 'closing')
    # 흐름 모드의 비트 전환 나레이션도 40턴 한도를 넘지 못한다(중간 비트가 끝난 마지막 대사 뒤): 한도 아래에서는 전환, 한도에서는 한도로 멈춘다.
    beat_done = ('character', {'beat': 0, 'done': True})
    below = scene_of(PLAN_FLOW, ('narration', {}), *(cycle * 9), ('character', {}), beat_done)
    at_limit = scene_of(PLAN_FLOW, ('narration', {}), *(cycle * 9), ('character', {}), ('narration', {}), beat_done)
    assert (len(below.result.turns), len(at_limit.result.turns)) == (39, 40)
    assert service.rules(PLAN_FLOW, below) == (['narration'], 'transition') and service.rules(PLAN_FLOW, at_limit) == ([], None)
    assert service.rules(PLAN_FLOW, at_limit.model_copy(update={'memo': '비가 온다'})) == ([], None)  # 메모가 있어도 같다
    # 인물 대사는 한도 아래여도 나레이션·독백까지 합친 턴이 상한에 닿으면 멈춘다
    many = scene_of(PLAN_IF, ('narration', {}), *([('character', {}), ('narration', {}), ('monologue', {}), ('narration', {})] * 10))
    assert sum(t.kind == 'character' for t in many.result.turns) == 10 and len(many.result.turns) == 41 and service.rules(PLAN_IF, many) == ([], None)


def test_the_scene_lines_characters_see_leave_out_monologues_and_unspoken_turns():
    scene = scene_of(PLAN_IF, ('narration', {}), ('monologue', {}), ('character', {}))
    assert service.seen_lines(scene) == [{'ref': 'scene:0', 'by': '나레이션', 'text': 'narration-observed'},
                                         {'ref': 'scene:2', 'by': '카엘', 'text': 'character-observed'}]


def test_the_director_sees_a_summary_without_ids_documents_or_monologue_text():
    scene = scene_of(PLAN_FLOW, ('narration', {}), ('monologue', {}), ('character', {'beat': 0})).model_copy(update={'memo': '비가 온다'})
    state = service.director_state(PLAN_FLOW, scene, 'note')
    assert state['mode'] == 'flow' and state['currentBeat'] == {'index': 0, 'text': PLAN_FLOW.beats[0]} and state['required'] == 'note'
    assert (state['spoken'], state['limit'], state['memoPending']) == (1, 12, True)
    assert [line['kind'] for line in state['scene']] == ['narration', 'monologue', 'character']
    assert 'text' not in state['scene'][1] and state['scene'][2]['text'] == 'character-observed'
    assert KAEL not in text(state) and 'KAEL-' not in text(state)
    assert len(service.director_state(PLAN_IF, scene_of(PLAN_IF, *[('narration', {})] * 12), None)['scene']) == 8


def test_edit_replaces_the_line_with_the_authors_text_and_clears_its_checks():
    scene = scene_of(PLAN_IF, ('narration', {}), ('character', {}), ('monologue', {}))
    edited = service.apply_action(scene, SceneAction(action='edit', turn=1, text='  AUTHOR-LINE "비켜."  '))
    turn = edited.result.turns[1]
    assert (turn.prose, turn.editedByAuthor, turn.checks, edited.trail[1].observed) == ('AUTHOR-LINE "비켜."', True, [], 'AUTHOR-LINE "비켜."')
    assert edited.result.status == 'paused' and scene.result.turns[1].prose == 'character-1'  # 받은 장면은 바뀌지 않는다
    again = service.apply_action(scene, SceneAction(action='edit', turn=2, text='속마음을 고쳤다'))
    assert again.trail[2].observed == ''  # 독백은 고쳐도 다른 인물에게 보이지 않는다


def test_stop_ends_the_scene_as_it_is_and_next_after_it_keeps_every_line_and_only_reopens_the_story():
    scene = scene_of(PLAN_FLOW, ('narration', {}), ('character', {'beat': 0, 'done': True, 'ended': True}),
                     ('narration', {'closing': True}))
    scene.result.status = 'completed'
    scene.result.beats[0].status = 'done'
    stopped = service.apply_action(scene.model_copy(update={'error': '멈췄어요'}), SceneAction(action='stop'))
    assert (stopped.result.status, stopped.result.stopReason, stopped.error, len(stopped.result.turns)) == ('completed', None, None, 3)
    more = service.apply_action(scene, SceneAction(action='next', note='MORE 이어진다'))
    # 이어 가기는 기존 줄(마무리 나레이션 포함)을 그대로 두고 뒤에 붙이기만 한다.
    assert [t.kind for t in more.result.turns] == ['narration', 'character', 'narration'] and more.result.status == 'paused'
    assert [t.prose for t in more.result.turns] == [t.prose for t in scene.result.turns]
    assert (more.trail[1].ended, more.trail[1].done, more.memo) == (False, False, 'MORE 이어진다')
    assert more.result.notes == [Note(afterTurn=2, text='MORE 이어진다')] and more.result.beats[0].status == 'pending'  # 마지막 비트가 다시 열린다
    assert service.rules(PLAN_FLOW, more) == (['narration'], 'note')
    plain = service.apply_action(scene, SceneAction(action='next'))
    assert len(plain.result.turns) == 3 and service.rules(PLAN_FLOW, plain) == (['monologue', 'speech'], None)  # 마무리 나레이션 뒤라 나레이션은 아니다


def test_next_after_a_stop_or_failure_retries_and_forgets_the_old_reason():
    scene = service.stop_scene(scene_of(PLAN_IF, ('narration', {})), '검사를 통과하지 못했어요', 'stopped', 'check_failed')
    assert (scene.result.status, scene.result.stopReason, scene.error) == ('stopped', 'check_failed', '검사를 통과하지 못했어요')
    retried = service.apply_action(scene, SceneAction(action='next'))
    assert (retried.result.status, retried.result.stopReason, retried.error, retried.memo) == ('paused', None, None, None)


def test_redo_drops_the_turn_and_after_and_keeps_its_recorded_direction_and_the_note_for_it():
    scene = scene_of(PLAN_IF, ('narration', {}), ('character', {}), ('character', {}), ('narration', {}))
    scene.result.notes = [Note(afterTurn=0, text='앞 메모'), Note(afterTurn=2, text='뒤 메모')]
    again = service.apply_action(scene, SceneAction(action='redo', turn=2, note='REDO 더 퉁명스럽게'))
    assert [t.index for t in again.result.turns] == [0, 1] and len(again.trail) == 2
    assert again.redo == scene.trail[2].decision and again.hint == 'REDO 더 퉁명스럽게' and again.memo is None
    assert again.result.notes == [Note(afterTurn=0, text='앞 메모'), Note(afterTurn=1, text='REDO 더 퉁명스럽게')]  # 지운 턴 뒤의 메모는 사라진다
    assert again.result.status == 'paused' and len(scene.result.turns) == 4


def test_redo_of_a_narration_written_for_a_note_brings_that_note_back():
    scene = scene_of(PLAN_IF, ('narration', {}), ('character', {}), ('narration', {'note': 'MEMO-RAIN 비가 온다'}))
    again = service.apply_action(scene, SceneAction(action='redo', turn=2))
    assert (again.memo, again.hint) == ('MEMO-RAIN 비가 온다', None) and service.rules(PLAN_IF, again) == (['narration'], 'note')


def test_redo_gives_back_the_beats_the_dropped_turns_had_finished():
    scene = scene_of(PLAN_FLOW, ('narration', {}), ('character', {'beat': 0, 'done': True}), ('narration', {'beat': 1}))
    assert [b.status for b in scene.result.beats] == ['done', 'pending']
    again = service.apply_action(scene, SceneAction(action='redo', turn=1))
    assert [b.status for b in again.result.beats] == ['pending', 'pending']


def test_a_stopped_scene_keeps_its_turns_and_marks_the_beat_that_was_refused():
    scene = scene_of(PLAN_FLOW, ('narration', {}))
    stopped = service.stop_scene(scene, '카엘이 비트를 따르지 않아 멈췄어요.', 'stopped', 'beat_rejected', rejected=0, by=KAEL)
    assert [(b.status, b.rejectedBy) for b in stopped.result.beats] == [('rejected', KAEL), ('pending', None)] and len(stopped.result.turns) == 1
    assert [(b.status, b.rejectedBy) for b in scene.result.beats] == [('pending', None), ('pending', None)]
    retried = service.apply_action(stopped, SceneAction(action='next'))  # 다시 시도하면 거부 표시가 비트의 거부와 함께 풀린다
    assert [(b.status, b.rejectedBy) for b in retried.result.beats] == [('pending', None), ('pending', None)]


# --- 턴 입력의 격리 ----------------------------------------------------------------------------------------------------

def view(monkeypatch, plan=PLAN_IF, actor=KAEL, scene=None, read=READ, manuscript=()):
    fake_content(monkeypatch, read=read)
    world = service.load_world(TARGET, '요청', None)
    world.manuscript = list(manuscript)
    return world, service.character_view(plan, world, scene or service.new_scene(plan), world.characters[actor])


def test_character_input_carries_card_links_as_plain_text_including_the_relation_sentences(monkeypatch):
    # AI 입력 경계(DEC-53): 인물이 보는 카드 본문·관계 문장에 카드 id가 섞이지 않는다. 관계 문장은 스냅샷이 아니라 원본 응답에서도 읽던 곳이라 따로 확인한다.
    link = '[승상](card:aaaaaaaa-2222-3333-4444-555555555555)'
    world = {**READ,
             'cards': [{**c, 'body': f'{c["body"]} {link}'} if c['id'] == KAEL else c for c in READ['cards']],
             'relationships': [{**r, 'body': f'{r["body"]} {link}'} if r['id'] == REL else r for r in READ['relationships']]}
    fake_novelbrain(monkeypatch)

    _, (kael, _, _) = view(monkeypatch, read=world)

    shown = text(kael)
    assert 'KAEL-IDENTITY' in shown and '카엘은 리나를 경계한다 승상' in shown and 'KAEL-IDENTITY 북문을 지키는 기사 승상' in shown
    assert '](card:' not in shown and 'aaaaaaaa-2222' not in shown  # 근거 ref(card:<id>#identity)는 입력의 내부 표기라 남는다


def test_relation_sentences_in_the_character_input_read_as_the_target_is_the_sources_label(monkeypatch):
    # 관계 'A → B 「관계명」'은 'B는 A의 관계명'으로 읽는다(DEC-54, 화면과 같다). 'A → B: 관계명'은 'A가 B의 관계명'으로도 읽혀 반대일 수 있었다.
    fake_novelbrain(monkeypatch)
    _, (kael, _, _) = view(monkeypatch)
    known = {d['ref']: d['text'] for d in kael['known']}
    assert known[f'relation:{REL}'] == '카엘의 경계: 리나 — 카엘은 리나를 경계한다'
    assert known[f'relation:{REL6}'] == '카엘의 수호: 북문 — REL-KAEL-GATE 카엘은 북문을 지킨다'
    assert known[f'relation:{REL3}'] == '카엘 ↔ 리나: 친구 아님'  # 대칭은 양쪽 화살표이고 부정은 끝에 '아님'이다


@pytest.mark.parametrize('source,direction,polarity,label,expected', [
    (KAEL, 'directed', 'asserted', '스승', '카엘의 스승: 리나'),
    (LINA, 'directed', 'asserted', '스승', '리나의 스승: 카엘'),  # 읽는 쪽이 아니라 관계의 보내는 쪽(source) 기준이다
    (KAEL, 'directed', 'denied', '스승', '카엘의 스승: 리나 아님'),
    (KAEL, 'directed', 'asserted', '', '카엘 → 리나'),  # 관계명이 없으면 읽을 이름도 없어 화살표만 쓴다
    (KAEL, 'symmetric', 'asserted', '동료', '카엘 ↔ 리나: 동료'),
    (KAEL, 'symmetric', 'denied', '동료', '카엘 ↔ 리나: 동료 아님'),
    (KAEL, None, 'asserted', '동료', '카엘 — 리나: 동료')])  # 방향을 모르면 줄표다(NovelBrain의 현재 관계 근거와 같은 문장)
def test_relation_sentence_forms(monkeypatch, source, direction, polarity, label, expected):
    target = LINA if source == KAEL else KAEL
    fake_novelbrain(monkeypatch)
    read = {**READ, 'relationships': [relation('00000000-0000-0000-0000-0000000000b1', source, target, label, '', direction, polarity)]}
    _, (kael, _, _) = view(monkeypatch, read=read)
    assert [d['text'] for d in kael['known'] if d['ref'].startswith('relation:')] == [expected]


def test_character_input_holds_only_that_characters_documents_up_to_the_base_episode(monkeypatch):
    fake_novelbrain(monkeypatch)
    scene = scene_of(PLAN_IF, ('narration', {'observed': '밤비가 성문 앞에 내리고 있다.'}), ('character', {'observed': '카엘이 북문 앞에서 막아섰다.'}))
    _, (kael, _, _) = view(monkeypatch, scene=service.new_scene(PLAN_IF))
    _, (lina, extra, _) = view(monkeypatch, actor=LINA, scene=scene)
    kael, lina = text(kael), text(lina)
    # 카엘: 자기 문서(기준 회차 이하)와 자기가 끝점인 활성 관계(부정 관계는 '아님'으로)만.
    assert all(mark in kael for mark in ('KAEL-IDENTITY', 'KAEL-SOUL', 'KAEL-GOAL', 'KAEL-EP2', '경계', '친구 아님', 'REL-KAEL-GATE'))
    assert not any(mark in kael for mark in ('LINA-', 'KAEL-EP5-FUTURE', 'REMOVED', 'REL-LINA-GATE', 'REL-REMOVED'))
    # 기준 회차에 아직 공개되지 않은 카드와의 관계는 아는지 확인할 수 없어 관계 문장에도 상대 제목이 드러나지 않게 뺀다.
    assert not any(mark in kael for mark in ('REL-SHADOW', '그림자 길드', 'SHADOW'))
    # 리나: 카엘의 문서는 없고 장면에는 카엘이 드러낸 행동과 나레이션이 알린 것만 있다.
    assert all(mark in lina for mark in ('LINA-IDENTITY', 'LINA-SOUL', 'LINA-GOAL', 'LINA-EP0-SECRET', 'LINA-EP3', 'REL-LINA-GATE'))  # 00회차는 늘 아는 것
    assert not any(mark in lina for mark in ('KAEL-IDENTITY', 'KAEL-SOUL', 'KAEL-GOAL', 'KAEL-EP'))
    assert '카엘이 북문 앞에서 막아섰다.' in lina and '밤비가 성문 앞에 내리고 있다.' in lina
    assert set(service.character_view.__annotations__) >= {'plan', 'world', 'scene', 'actor'}  # 이전 인물의 입력·대화 상태를 받는 칸이 없다


def test_real_novelbrain_filter_keeps_other_characters_private_documents_out_of_the_input(monkeypatch, fake_encoder):
    fake_encoder()  # 인물 회상은 카드·관계 E5 코사인을 쓴다(DEC-64)
    _, (kael, _, evidence) = view(monkeypatch)  # 실제 recall(3단계 시점·인물 필터)
    assert not any(mark in text(kael) for mark in ('LINA-SOUL', 'LINA-GOAL', 'LINA-EP0-SECRET', 'LINA-EP3', 'KAEL-EP5-FUTURE'))
    assert evidence and not any(e.ref.split('#')[-1] in ('soul', 'goal', 'ep00', 'ep03') and f'{LINA}' in e.ref for e in evidence)


def test_input_uses_novelbrain_refs_and_lists_each_ref_once(monkeypatch):
    fake_novelbrain(monkeypatch, items=[recalled(ref=f'card:{KAEL}#soul', source='bm25', text='KAEL-SOUL 말이 짧고 퉁명스러운 반말')])
    _, (asked, _, evidence) = view(monkeypatch)
    refs = [d['ref'] for d in asked['known']]
    assert {f'card:{KAEL}#identity', f'card:{KAEL}#soul', f'card:{KAEL}#goal', f'card:{KAEL}#ep02', f'relation:{REL}'} <= set(refs)
    assert len(refs) == len(set(refs))  # 조회 결과가 이미 입력에 든 문서면 겹쳐 넣지 않는다
    assert [e.ref for e in evidence] == [f'card:{KAEL}#soul']  # 근거 기록에는 조회한 그대로 남는다


def test_character_sees_only_the_current_beat_never_the_later_ones(monkeypatch):
    fake_novelbrain(monkeypatch)
    _, (asked, _, _) = view(monkeypatch, plan=PLAN_FLOW)
    assert 'B0-NOW' in text(asked['direction']) and 'B1-FUTURE' not in text(asked)


def test_each_view_recalls_for_its_own_viewpoint_for_the_base_episode(monkeypatch):
    recall = fake_novelbrain(monkeypatch)
    excerpt = Excerpt(id='m1', episode=2, quote='원고 발췌')
    world, (asked, _, _) = view(monkeypatch, manuscript=[excerpt])
    service.narrator_view(PLAN_IF, world, service.new_scene(PLAN_IF))
    mine, narrator = recall
    assert (mine['character_id'], mine['stage'], mine['episode']) == (KAEL, 3, EPISODE) and mine['manuscript'] == [excerpt]
    assert (mine['world'].worldId, mine['world'].episode) == (WORLD, EPISODE) and 'IF-PREMISE' in mine['query']
    assert 'GATE-LORE 북문은 밤에 닫힌다' in text(asked['known'])  # 조회 결과가 그 인물의 입력에 들어간다
    assert (narrator['character_id'], narrator['stage'], narrator['episode']) == (None, 2, EPISODE)  # 전지적: 인물 시점 필터 없이 2단계


def test_the_checker_gets_other_characters_secrets_and_the_characters_future_as_forbidden(monkeypatch):
    fake_novelbrain(monkeypatch)
    _, (kael, kael_extra, _) = view(monkeypatch)
    _, (lina, lina_extra, _) = view(monkeypatch, actor=LINA)
    assert all(mark in text(kael_extra['forbidden']) for mark in ('LINA-GOAL', 'LINA-EP0-SECRET', 'LINA-EP3', 'KAEL-EP5-FUTURE'))
    assert 'KAEL-SOUL' not in text(kael_extra['forbidden'])  # SOUL은 말투 자료라 금지 목록이 아니다
    assert 'LINA-SOUL' in text(kael_extra['voices']) and 'KAEL-SOUL' in text(lina_extra['voices'])
    assert all(mark in text(lina_extra['forbidden']) for mark in ('KAEL-GOAL', 'KAEL-EP2', 'KAEL-EP5-FUTURE'))
    assert 'forbidden' not in kael and 'voices' not in kael  # 인물에게는 금지 목록이 가지 않는다


# --- 인물 입력의 관계 줄은 장면 관련분만(#646) ---------------------------------------------------------------------------

NAMES = [a + b for a in '가나다라마바사아자차카타' for b in '거너더러머']   # 서로 다른 두 글자 이름 60개(관계 줄을 BM25로 가르려면 상대 이름이 달라야 한다)
QUIET = SimulationPlan(mode='if', premise='만약 둘이 마주친다면?', characterIds=[KAEL, LINA])   # 전제에 이름이 하나도 없다


def crowded(n=60):
    """READ에 카엘이 끝점인 관계 n개를 더한 세계관: 상대는 이름이 서로 다른 인물 카드이고 관계 줄은 '카엘의 우정: <이름>'뿐이다."""
    return {**READ, 'cards': [*READ['cards'], *(card(f'crowd-{i}', NAMES[i], '') for i in range(n))],
            'relationships': [*READ['relationships'], *(relation(f'crowd-rel-{i}', KAEL, f'crowd-{i}', '우정', '') for i in range(n))]}


def relation_refs(asked):
    return [d['ref'] for d in asked['known'] if d['ref'].startswith('relation:')]


def test_a_crowded_world_input_keeps_the_pair_relations_and_the_ones_the_scene_names_and_cuts_the_rest(monkeypatch):
    fake_novelbrain(monkeypatch)
    monkeypatch.setattr(service, 'RELATION_LIMIT', 5)
    plan = SimulationPlan(mode='if', premise=f'만약 {NAMES[7]} 와 {NAMES[41]} 가 온다면?', characterIds=[KAEL, LINA])
    _, (asked, extra, _) = view(monkeypatch, plan=plan, read=crowded())
    # 카엘↔리나(같은 장면 인물끼리)는 늘 남고, 전제에 이름이 나온 둘이 이어 남는다. 북문 관계(REL6)와 나머지 58개는 장면과 맞지 않아 빠진다.
    assert relation_refs(asked) == [f'relation:{REL}', f'relation:{REL3}', 'relation:crowd-rel-7', 'relation:crowd-rel-41']
    assert extra['others'][0]['relations'] == [f'relation:{REL}', f'relation:{REL3}']   # 호칭 검사가 보는 화자와의 관계도 그대로다


def test_the_relations_with_the_other_characters_in_the_scene_are_kept_even_when_they_alone_exceed_the_limit(monkeypatch):
    fake_novelbrain(monkeypatch)
    monkeypatch.setattr(service, 'RELATION_LIMIT', 1)
    plan = SimulationPlan(mode='if', premise=f'만약 {NAMES[7]} 가 온다면?', characterIds=[KAEL, LINA])
    _, (asked, _, _) = view(monkeypatch, plan=plan, read=crowded())
    assert relation_refs(asked) == [f'relation:{REL}', f'relation:{REL3}']   # 상한(1)보다 많아도 둘 다 남고, 전제에 이름이 나온 관계는 자리가 없다


def test_the_relations_follow_the_last_lines_of_the_scene(monkeypatch):
    fake_novelbrain(monkeypatch)
    monkeypatch.setattr(service, 'RELATION_LIMIT', 3)
    read = crowded()

    def about(name):
        scene = scene_of(QUIET, ('narration', {'observed': f'{name} 가 문 앞에 서 있었다.'}))
        return relation_refs(view(monkeypatch, plan=QUIET, scene=scene, read=read)[1][0])

    assert about(NAMES[7])[2:] == ['relation:crowd-rel-7'] and about(NAMES[41])[2:] == ['relation:crowd-rel-41']   # 앞의 둘은 카엘↔리나


def test_a_world_within_the_limit_gives_the_same_input_as_one_without_any_limit(monkeypatch):
    fake_novelbrain(monkeypatch)
    read = crowded(10)   # 카엘의 관계는 READ의 셋과 더한 열 개
    monkeypatch.setattr(service, 'RELATION_LIMIT', 13)
    _, (within, within_extra, _) = view(monkeypatch, plan=QUIET, read=read)
    monkeypatch.setattr(service, 'RELATION_LIMIT', 10**6)
    _, (unlimited, unlimited_extra, _) = view(monkeypatch, plan=QUIET, read=read)
    assert len(relation_refs(within)) == 13 and (within, within_extra) == (unlimited, unlimited_extra)


# --- 인물 턴의 문체·따옴표·호칭 --------------------------------------------------------------------------------------------

@pytest.mark.parametrize('raw, expected', [
    ('「돌아가시오.」 그가 말했다.', '"돌아가시오." 그가 말했다.'),
    ('『가겠소.』', '"가겠소."'),
    ('“가겠습니다.” 그는 고개를 숙였다.', '"가겠습니다." 그는 고개를 숙였다.'),
    ('"이미 맞다." 그가 말했다.', '"이미 맞다." 그가 말했다.'),
    ('“하나.” 「둘.」 "셋."', '"하나." "둘." "셋."'),
    ('짝이 없는 " 따옴표 하나', '짝이 없는 " 따옴표 하나'),   # 짝이 없으면 건드리지 않는다
    ("그는 '가라'고 했다.", "그는 '가라'고 했다."),            # 작은따옴표는 대사 표기가 아니다
])
def test_dialogue_quotes_are_unified_to_straight_double_quotes(raw, expected):
    assert service.normalize_quotes(raw) == expected
    assert service.normalize_quotes(expected) == expected  # 다시 해도 같다


ACTOR = SimpleNamespace(id=KAEL, title='카엘')
THIRD, FIRST = {'person': 'third', 'subject': '카엘'}, {'person': 'first', 'subject': '카엘'}


def test_the_action_description_is_third_person_unless_the_actor_is_the_first_person_view_character():
    assert service.action_style('omniscient', ACTOR) == service.action_style(f'limited:{KAEL}', ACTOR) == THIRD
    assert service.action_style(f'first:{LINA}', ACTOR) == THIRD  # 다른 인물의 1인칭 시점이면 이 인물은 3인칭으로 서술된다
    assert service.action_style(f'first:{KAEL}', ACTOR) == FIRST


@pytest.mark.parametrize('prose', [
    '"…돌아가십시오." 저는 길현을 바라보며 고개를 저었습니다.',   # 1인칭에 합쇼체
    '"…가겠습니다." 나는 짧게 고개를 숙이고 물러섰다.',          # 1인칭
    '"…" 길현은 숨을 고르고 고개를 숙였소.',                       # 하오체
    '"…" 카엘이 고개를 끄덕였습니다. 그리고 물러났다.',             # 첫 문장이 합쇼체
])
def test_a_third_person_action_description_may_not_use_first_person_or_the_characters_speech_endings(prose):
    assert service.style_problem(prose, THIRD)


@pytest.mark.parametrize('prose', [
    '"…돌아가십시오." 길동은 길현을 바라보며 고개를 저었다.',         # 대사 안의 합쇼체는 인물의 말투다
    '“…돌아가십시오.” 길동은 길현을 바라보며 고개를 저었다.',         # 둥근 따옴표도 대사로 본다
    '카엘이 하늘을 나는 새를 올려다보았다. "…" 그가 말했다.',          # 문장 중간의 '나는'(날다)은 1인칭이 아니다
    '"…" 나는 듯한 걸음으로 카엘이 문을 나섰다.',                      # 문장 첫머리여도 '나는 듯'(날다)은 1인칭이 아니다
    '"이것은 사실이 아닙니다." 카엘은 고개를 저었다. 그것은 사실이 아니다.',  # '아니다'는 합쇼체가 아니다
    '"가겠습니다.',                                                  # 닫히지 않은 대사는 대사로 본다
    '“가겠습니다.',                                                  # 둥근 따옴표도 마찬가지다
    '카엘이 낮게 말했다. "멈춰."',
])
def test_dialogue_and_plain_third_person_description_are_not_flagged(prose):
    assert service.style_problem(prose, THIRD) is None


def test_a_first_person_view_description_keeps_the_plain_narration_ending_too_and_no_style_means_no_check():
    assert service.style_problem('"…" 나는 고개를 저었습니다.', FIRST)
    assert service.style_problem('"…" 나는 고개를 저었다.', FIRST) is None
    assert service.style_problem('아무 말이나 저었습니다.', None) is None  # 문체를 모르면(인물 턴이 아니면) 보지 않는다


SAID = ['"그 일은 제가 처리하겠습니다. 다른 분들은 물러나 주십시오." 카엘이 고개를 숙였다.', '"확인하지 않은 말은 전하지 마십시오." 카엘이 낮게 말했다.']


@pytest.mark.parametrize('prose', [
    '"그 일은 제가 처리하겠습니다. 다른 분들은 물러나 주세요!" 카엘이 한 걸음 나섰다.',      # 끝말만 바꾼 같은 말(행동 묘사는 다르다)
    '“그 일은  제가 처리하겠습니다 다른 분들은 물러나 주십시오” 그는 눈을 감았다.',          # 따옴표·공백·문장부호만 다르다
    '"확인하지 않은 말은 전하지 마십시오!" 카엘이 다시 말했다.',                          # 앞선 대사 둘 중 아무거나와 같아도 된다
    '"그 일은 제가 처리하겠습니다. 다른 분들은 물러나 주십시오.',                          # 닫히지 않은 대사도 대사로 본다
])
def test_a_line_that_almost_repeats_what_the_same_character_already_said_is_a_repeat(prose):
    assert service.repeated_line(prose, SAID)
    assert not service.repeated_line(prose, [])  # 앞선 대사가 없으면 되풀이일 수 없다


@pytest.mark.parametrize('prose', [
    '"이제 떠나겠습니다. 부디 강녕하십시오." 카엘이 절했다.',            # 다른 말
    '카엘이 말없이 고개를 숙였다.',                                    # 대사가 없다
])
def test_a_different_or_silent_line_is_not_a_repeat(prose):
    assert not service.repeated_line(prose, SAID)


def test_a_long_repetitive_line_is_still_compared_character_by_character():
    line = '"' + '그 일은 제가 처리하겠습니다. 다른 분들은 물러나 주십시오. ' * 10 + '"'
    # 정규화한 글자가 200자를 넘으면 difflib 기본값(autojunk)이 자주 나오는 글자를 비교에서 빼, 앞에 한마디만 붙여도 유사도가 0이 됐다.
    assert service.repeated_line('"네, ' + line[1:], [line])
    assert not service.repeated_line('"' + '이제 떠나겠습니다. 부디 강녕하십시오. 오래도록 평안하시기를 빕니다. ' * 8 + '"', [line])  # 다른 긴 말은 반복이 아니다


def test_a_short_stock_phrase_said_again_is_not_a_repeat():
    assert not service.repeated_line('"알겠습니다." 카엘이 고개를 끄덕였다.', ['"알겠습니다." 카엘이 고개를 숙였다.'])


def test_the_checker_gets_who_the_other_characters_are_and_which_relations_connect_them_to_the_speaker(monkeypatch):
    fake_novelbrain(monkeypatch)
    fake_content(monkeypatch)
    world = service.load_world(TARGET, '요청', None)
    asked, extra, _ = service.character_view(PLAN_IF, world, service.new_scene(PLAN_IF), world.characters[KAEL])
    (other,) = extra['others']
    assert (other['ref'], other['name']) == (f'card:{LINA}#identity', '리나') and 'LINA-IDENTITY' in other['text']
    assert f'relation:{REL}' in other['relations'] and set(other['relations']) <= {d['ref'] for d in asked['known']}
    assert 'others' not in asked and 'LINA-IDENTITY' not in text(asked['known'])  # 인물 입력에는 다른 인물의 정체가 가지 않는다


def test_a_violation_may_cite_the_identity_of_another_character_but_not_something_made_up():
    payload = {'known': [], 'scene': [], 'forbidden': [], 'voices': [], 'others': [{'ref': 'card:x#identity'}], 'direction': {}}

    def verdict(ref):
        return Verdict(checks=[CheckItem(kind='relation', passed=False, detail='d', refs=[ref])], beatDone=False, sceneComplete=False)

    service.verify(verdict('card:x#identity'), ['relation'], payload)
    with pytest.raises(SimulationFailure):
        service.verify(verdict('card:y#identity'), ['relation'], payload)


def test_a_verdict_with_checks_nobody_asked_for_is_rejected_not_trimmed_to_the_requested_one():
    # #992: 인물 시점 나레이션은 knowledge_leak 하나만 요청했는데 모델이 5종을 돌려줬다. 요청 밖 검사는 걸러 쓰지 않고 502다.
    payload = {'direction': {'currentBeat': {'ref': 'beat:1', 'text': '성문 대면'}}}
    kinds = ['knowledge_leak', 'voice_mix', 'relation', 'premise', 'beat']
    five = Verdict(checks=[CheckItem(kind=k, passed=k != 'beat', detail='d', refs=['beat:1'] if k == 'beat' else []) for k in kinds],
                   beatDone=False, sceneComplete=False)
    with pytest.raises(SimulationFailure) as error:
        service.verify(five, ['knowledge_leak'], payload)
    assert (error.value.status, str(error.value)) == (502, service.BAD_VERDICT)
    service.verify(Verdict(checks=five.checks[:1], beatDone=False, sceneComplete=False), ['knowledge_leak'], payload)  # 요청한 검사만 있으면 통과한다


def test_the_instructions_name_the_inputs_the_code_sends():
    assert 'actionStyle' in prompt.ACT_INSTRUCTIONS and 'actionStyle' in prompt.CHECK_INSTRUCTIONS and 'others' in prompt.CHECK_INSTRUCTIONS
    assert 'alreadyWritten' in prompt.NARRATE_INSTRUCTIONS and 'speech' in prompt.DIRECTOR_INSTRUCTIONS


def test_the_director_is_told_the_cast_is_a_permission_to_appear_and_never_a_turn_order():
    assert '등장을 허용한 범위' in prompt.DIRECTOR_INSTRUCTIONS and '모두 등장할 필요' in prompt.DIRECTOR_INSTRUCTIONS
    assert not any(word in prompt.DIRECTOR_INSTRUCTIONS for word in ('돌아가며', '번갈아', '순번'))


def test_the_narrator_gets_the_world_up_to_the_base_episode_with_style_cards_and_future_as_forbidden(monkeypatch):
    recall = fake_novelbrain(monkeypatch)
    fake_content(monkeypatch, read=NARRATOR_WORLD)
    world = service.load_world(TARGET, '요청', None)
    asked, extra, _ = service.narrator_view(PLAN_IF, world, service.new_scene(PLAN_IF))
    ids = {c.id for c in recall[0]['world'].cards}
    assert {KAEL, LINA, GATE} <= ids and not ({STYLE, PERSONA, SHADOW} & ids)  # 문체 카드·미공개 카드는 스냅샷에 없다
    assert all(5 not in c.episodes for c in recall[0]['world'].cards) and 3 in next(c for c in recall[0]['world'].cards if c.id == LINA).episodes
    assert all(mark in text(extra['forbidden']) for mark in ('KAEL-EP5-FUTURE', 'SHADOW-GUILD'))
    assert not any(mark in text(extra['forbidden']) for mark in ('LINA-EP0-SECRET', 'KAEL-GOAL')) and extra['voices'] == []
    assert asked['self'] == {'id': None, 'name': '나레이션'} and asked['present'] == ['카엘', '리나']
    # 문체 지침: 제목이 '나레이터'로 시작하는 카드는 유형과 상관없이 쓰고 인물 카드면 IDENTITY와 SOUL을 함께 쓴다.
    given = service.narration_input(PLAN_IF, world, service.new_scene(PLAN_IF), 'opening', 'omniscient')
    assert all(mark in text(given['style']) for mark in ('STYLE-GUIDE', 'PERSONA-ID', 'PERSONA-SOUL'))
    assert given['pov'] == {'kind': 'omniscient', 'character': None} and given['plan']['premise'] == PLAN_IF.premise and given['notes'] == []


def test_the_narrator_reads_only_manuscript_excerpts_up_to_the_base_episode(monkeypatch):
    recall = fake_novelbrain(monkeypatch)
    excerpts = [Excerpt(id='m', episode=2, quote='원고', kind='manuscript'), Excerpt(id='late', episode=4, quote='뒤 회차', kind='manuscript'),
                Excerpt(id='s', episode=2, quote='설정', kind='setting')]
    fake_content(monkeypatch)
    world = service.load_world(TARGET, '요청', None)
    world.manuscript = excerpts
    service.narrator_view(PLAN_IF, world, service.new_scene(PLAN_IF))
    assert [e.id for e in recall[0]['manuscript']] == ['m']


def test_only_an_omniscient_narration_gets_the_beats_after_the_current_one():
    """독백·3인칭 제한·1인칭 서술은 아직 오지 않은 비트를 모른다(인물의 입력이 지금 비트만 받는 것과 같다). 전지적 서술만 계획 전체를 본다."""
    fake = type('World', (), {'characters': {KAEL: type('C', (), {'title': '카엘'})()}, 'style': []})()
    plan = SimulationPlan(mode='flow', characterIds=[KAEL, LINA], beats=['B0-PAST', 'B1-NOW', 'B2-FUTURE'])
    scene = scene_of(plan, ('narration', {}), ('character', {'beat': 0, 'done': True}))  # 첫 비트가 끝나 지금은 B1

    def beats(pov, purpose='scene', scene=scene):
        return [b['text'] for b in service.narration_input(plan, fake, scene, purpose, pov)['plan']['beats']]

    assert beats('omniscient') == ['B0-PAST', 'B1-NOW', 'B2-FUTURE']
    assert beats(f'limited:{KAEL}') == beats(f'first:{KAEL}') == beats(f'limited:{KAEL}', 'monologue') == ['B0-PAST', 'B1-NOW']
    assert 'B2-FUTURE' not in text(service.narration_input(plan, fake, scene, 'monologue', f'first:{KAEL}'))
    finished = scene_of(plan, ('narration', {}), *[('character', {'beat': n, 'done': True}) for n in range(3)])  # 모든 비트가 끝나면 미래가 없다
    assert beats(f'limited:{KAEL}', scene=finished) == ['B0-PAST', 'B1-NOW', 'B2-FUTURE']
    assert service.narration_input(PLAN_IF, fake, service.new_scene(PLAN_IF), 'scene', f'limited:{KAEL}')['plan']['beats'] == []  # IF 모드엔 비트가 없다


def test_only_an_omniscient_narration_sees_what_the_narrator_already_wrote_so_it_does_not_repeat_itself():
    fake = type('World', (), {'characters': {KAEL: type('C', (), {'title': '카엘'})()}, 'style': []})()
    scene = scene_of(PLAN_IF, ('narration', {}), ('character', {}), *[('narration', {})] * 4)  # 나레이션은 0·2·3·4·5번 턴
    assert service.narration_input(PLAN_IF, fake, scene, 'scene', 'omniscient')['alreadyWritten'] == ['narration-3', 'narration-4', 'narration-5']
    assert 'alreadyWritten' not in service.narration_input(PLAN_IF, fake, scene, 'scene', f'limited:{KAEL}')  # 인물 시점은 그 인물이 아는 것만
    assert service.narration_input(PLAN_IF, fake, service.new_scene(PLAN_IF), 'opening', 'omniscient')['alreadyWritten'] == []


def test_narration_input_names_the_point_of_view_character_and_the_checks_follow_the_view():
    fake = type('World', (), {'characters': {KAEL: type('C', (), {'title': '카엘'})()}, 'style': []})()
    given = service.narration_input(PLAN_FLOW, fake, scene_of(PLAN_FLOW, ('narration', {})), 'monologue', f'first:{KAEL}')
    assert given['pov'] == {'kind': 'first', 'character': '카엘'} and [b['text'] for b in given['plan']['beats']] == PLAN_FLOW.beats[:1]  # 지금 비트까지만
    assert service.check_kinds(PLAN_IF, 'character', 'omniscient') == ['knowledge_leak', 'voice_mix', 'relation', 'premise']
    assert service.check_kinds(PLAN_FLOW, 'character', 'omniscient')[-1] == 'beat'
    assert service.check_kinds(PLAN_IF, 'narration', 'omniscient') == service.check_kinds(PLAN_IF, 'narration', f'limited:{KAEL}') == ['knowledge_leak']
    assert service.check_kinds(PLAN_IF, 'narration', f'first:{KAEL}') == service.check_kinds(PLAN_IF, 'monologue', f'limited:{KAEL}') == ['knowledge_leak', 'voice_mix']


# --- 세계관 읽기 캐시 스위치(#642) ------------------------------------------------------------------------------------------

LISTED = {'worldId': WORLD, 'name': '달빛 세계', 'linkedWorkId': 'work', 'draftRevision': 4, 'relationshipStatus': 'current'}


def editable_world(monkeypatch, listed=LISTED):
    """Content MCP 대역: 세계관을 고치면 목록의 draftRevision이 오르고 읽는 이름도 바뀐다. (호출한 도구 목록, 상태)를 돌려준다."""
    calls, state = [], {'revision': listed.get('draftRevision', 0)}

    def call(tool, arguments):
        calls.append(tool)
        if tool == 'world_studio_list':
            return [{**listed, **({'draftRevision': state['revision']} if 'draftRevision' in listed else {})}]
        return {**READ, 'name': f'rev{state["revision"]}'}

    monkeypatch.setattr(service.content_mcp, 'call', call)
    monkeypatch.setattr(service, '_WORLDS', {})  # 테스트마다 빈 캐시
    return calls, state


def test_the_cache_is_on_by_default_and_zero_turns_it_off(monkeypatch):
    # 채팅 장면은 턴마다 새 요청이라 캐시가 없으면 매 턴 세계관 전체를 다시 읽는다(HP 세계관 턴당 약 26초, 2026-12-01 실측).
    calls, _ = editable_world(monkeypatch)
    service.read_world('work', EPISODE)
    service.read_world('work', EPISODE)
    assert calls == ['world_studio_list', 'world_studio_read', 'world_studio_read', 'world_studio_list']
    monkeypatch.setenv('SIMULATION_WORLD_CACHE', '0')
    calls.clear()
    service.read_world('work', EPISODE)
    assert calls == ['world_studio_list', 'world_studio_read', 'world_studio_read']


def test_the_cache_reuses_the_same_revision_but_asks_for_the_list_every_time(monkeypatch):
    monkeypatch.setenv('SIMULATION_WORLD_CACHE', '1')
    calls, _ = editable_world(monkeypatch)
    first = service.read_world('work', EPISODE)
    second = service.read_world('work', EPISODE)
    assert calls == ['world_studio_list', 'world_studio_read', 'world_studio_read', 'world_studio_list']  # 목록은 매번, 읽기 둘은 처음 한 번
    assert first == second == {**READ, 'name': 'rev4', 'identity': []}


def test_a_world_the_author_edited_is_read_again_on_the_next_request(monkeypatch):
    monkeypatch.setenv('SIMULATION_WORLD_CACHE', '1')
    calls, state = editable_world(monkeypatch)
    assert service.read_world('work', EPISODE)['name'] == 'rev4'
    state['revision'] = 5  # 작가가 설정집을 고쳐 저장했다(#356)
    assert service.read_world('work', EPISODE)['name'] == 'rev5'
    assert calls == ['world_studio_list', 'world_studio_read', 'world_studio_read'] * 2
    assert service.read_world('work', EPISODE)['name'] == 'rev5' and len(calls) == 7  # 새 revision도 다음부터 재사용한다


def test_the_cache_is_kept_per_base_episode(monkeypatch):
    monkeypatch.setenv('SIMULATION_WORLD_CACHE', '1')
    calls, _ = editable_world(monkeypatch)
    service.read_world('work', EPISODE)
    service.read_world('work', EPISODE + 1)
    service.read_world('work', EPISODE)
    assert calls.count('world_studio_read') == 4 and calls.count('world_studio_list') == 3  # 회차마다 칸이 따로라 3화로 돌아와도 다시 읽지 않는다


@pytest.mark.parametrize('listed', [
    {k: v for k, v in LISTED.items() if k != 'draftRevision'},        # revision을 알 수 없다
    {k: v for k, v in LISTED.items() if k != 'relationshipStatus'},   # 관계 저장소 상태를 알 수 없다
    {**LISTED, 'relationshipStatus': 'incomplete'},                   # 관계 저장이 끝나지 않았다(고치는 중)
])
def test_the_cache_is_not_used_when_the_list_cannot_vouch_for_the_revision_or_the_relations(monkeypatch, listed):
    monkeypatch.setenv('SIMULATION_WORLD_CACHE', '1')
    calls, _ = editable_world(monkeypatch, listed)
    service.read_world('work', EPISODE)
    service.read_world('work', EPISODE)
    assert calls == ['world_studio_list', 'world_studio_read', 'world_studio_read'] * 2


def test_an_inherited_world_is_never_cached(monkeypatch):
    monkeypatch.setenv('SIMULATION_WORLD_CACHE', '1')
    calls = fake_content(monkeypatch, worlds=[], inherited=INHERITED)
    monkeypatch.setattr(service, '_WORLDS', {})
    service.read_world('work', EPISODE)
    service.read_world('work', EPISODE)
    assert [tool for tool, _ in calls] == ['world_studio_list', 'work_inherited_world'] * 2


def test_what_the_cache_returns_is_a_copy_so_a_caller_cannot_change_the_next_answer(monkeypatch):
    monkeypatch.setenv('SIMULATION_WORLD_CACHE', '1')
    editable_world(monkeypatch)
    for _ in range(2):  # 처음 읽어 돌려준 값도, 캐시에서 돌려준 값도 호출자가 바꿔도 다음 답에 닿지 않는다
        service.read_world('work', EPISODE)['name'] = '바뀐 이름'
    assert service.read_world('work', EPISODE)['name'] == 'rev4'


def test_the_cache_keeps_at_most_the_slot_limit_and_drops_the_oldest_slot_first(monkeypatch):
    monkeypatch.setenv('SIMULATION_WORLD_CACHE', '1')
    editable_world(monkeypatch)
    for episode in range(1, service.WORLD_CACHE_SLOTS + 2):  # 한도보다 하나 많은 회차
        service.read_world('work', episode)
    assert len(service._WORLDS) == service.WORLD_CACHE_SLOTS
    assert (WORLD, 1) not in service._WORLDS and (WORLD, 2) in service._WORLDS and (WORLD, service.WORLD_CACHE_SLOTS + 1) in service._WORLDS


def test_threads_filling_a_full_cache_at_once_neither_break_it_nor_overfill_it(monkeypatch):
    # 대화 모드에서 세계관 읽기는 스레드(asyncio.to_thread)에서 돈다: 칸이 가득 찬 캐시에 동시에 넣어도 오류 없이 한도를 지킨다.
    monkeypatch.setenv('SIMULATION_WORLD_CACHE', '1')
    editable_world(monkeypatch)
    interval = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)  # 스레드가 자주 바뀌게 해 경쟁 구간을 넓힌다
    try:
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda episode: service.read_world('work', episode), range(1, 800)))  # 서로 다른 칸 799개
    finally:
        sys.setswitchinterval(interval)
    assert len(service._WORLDS) <= service.WORLD_CACHE_SLOTS


def test_load_world_reuses_the_assembled_snapshot_until_the_revision_changes(monkeypatch):
    # 채팅은 턴마다 새 요청이다. 같은 revision이면 스냅샷 객체를 다시 써서 회상 색인이 요청을 넘어 남고, revision이 바뀌거나 캐시를 끄면 다시 조립한다.
    calls, state = editable_world(monkeypatch)
    service._BUILT.clear()
    target = {'workId': 'work', 'episode': EPISODE}
    first = service.load_world(target, '요청', None)
    second = service.load_world(target, '다른 요청', None)
    assert first.snapshot is second.snapshot and first.characters is second.characters and first.bodies is second.bodies
    seen = service._visible(first.snapshot, EPISODE)
    assert service._visible(first.snapshot, EPISODE) is seen  # 나레이터도 같은 스냅샷이면 자른 세계관을 다시 쓴다
    state['revision'] = 5
    assert service.load_world(target, '요청', None).snapshot is not first.snapshot
    monkeypatch.setenv('SIMULATION_WORLD_CACHE', '0')
    service._WORLDS.clear()
    service._BUILT.clear()
    alone = service.load_world(target, '요청', None)
    assert service.load_world(target, '요청', None).snapshot is not alone.snapshot
    assert calls  # 목록은 매번 읽는다


# --- 검사 입력: 금지 목록은 문단·직전 장면과 관련된 것만(#646, 원문 기반 평가 V2) ---------------------------------------------

def forbidden_docs(n, prefix='먼 곳의 무관한 이야기'):
    return [{'ref': f'card:x#ep{i:02d}', 'label': f'{i}회차 기억', 'text': f'{prefix} {i}번', 'owner': '리나'} for i in range(n)]


def check_input(forbidden):
    return {'self': {'id': KAEL, 'name': '카엘'}, 'known': [], 'present': ['카엘', '리나'], 'forbidden': forbidden, 'voices': [], 'others': [], 'direction': {},
            'scene': [{'ref': f'scene:{i}', 'by': '리나', 'text': text} for i, text in enumerate(['아무 상관 없는 줄', '북문 열쇠가 어디 있는지 아무도 몰랐다.'])]}


def test_relevant_keeps_the_docs_most_like_the_query_in_their_original_order():
    docs = [{'text': '숲에서 길을 잃었다'}, {'text': '북문 열쇠를 훔쳤다'}, {'text': '바다 건너 먼 나라'}, {'text': '열쇠는 북문 안에 있다'}]
    assert service.relevant(docs, '북문 열쇠', 2) == [docs[1], docs[3]]
    assert service.relevant(docs, '북문 열쇠', 9) is docs   # 상한 이하면 그대로


def test_check_payload_limits_the_forbidden_docs_to_the_ones_like_the_paragraph_and_scene():
    docs = forbidden_docs(40) + [{'ref': 'card:x#goal', 'label': '목표', 'text': '리나는 북문 열쇠를 훔쳐 달아난다', 'owner': '리나'}]
    body = service.check_payload(check_input(docs), ['knowledge_leak', 'voice_mix'], '"리나가 북문 열쇠를 훔친다는 걸 알아."')
    assert len(body['forbidden']) == service.FORBIDDEN_LIMIT and body['forbidden'][-1]['ref'] == 'card:x#goal'   # 문단과 겹치는 문서가 남고 원래 순서가 유지된다
    assert body['checks'] == ['knowledge_leak', 'voice_mix'] and body['paragraph'].startswith('"리나가') and body['scene'] == check_input(docs)['scene']
    assert [d['ref'] for d in body['forbidden'][:-1]] == sorted(d['ref'] for d in body['forbidden'][:-1])


def test_check_payload_leaves_a_list_within_the_limit_alone():
    few = forbidden_docs(service.FORBIDDEN_LIMIT)
    assert service.check_payload(check_input(few), ['knowledge_leak'], '문단')['forbidden'] == few
