"""장면 에이전트의 도구: 나레이션·독백·인물 대사·장면 마무리 한 턴을 쓴다(#362).

도구는 연출 결정이 정한 인자(시점·인물·이유)로 그 턴의 모델 입력을 조립해 부르기만 하고 장면은 바꾸지 않는다. 결과 문단과 검사에
쓸 자료(artifact)를 돌려주면 SceneCheckMiddleware가 검사·재실행하고 통과한 턴을 장면에 붙인다. 입력 조립·모델 호출은 기존
service·agent 함수를 그대로 쓴다. 모델·Content·NovelBrain 호출은 막힘 없이 기다리도록 스레드에서 실행한다.
"""

import asyncio
import time

from langchain.tools import ToolRuntime, tool
from langgraph.config import get_stream_writer

from app.simulation import agent, service
from app.simulation.errors import SimulationFailure
from app.novelbrain.models import Card
from app.simulation.models import Scene
from app.simulation.service import NARRATOR, SceneContext

Runtime = ToolRuntime[SceneContext]  # 컨텍스트 타입을 알려 줘야 도구 인자 스키마가 SceneContext를 None으로 직렬화하려 하지 않는다
DRAFT_INTERVAL = 0.3  # 초안은 이 간격보다 자주 보내지 않는다. 마지막 글은 force로 항상 보낸다.


def _live_writer():
    """진행 스트림이 있을 때만 writer. 그래프가 스트림 없이 돌릴 때 두는 빈 함수(co_names가 비어 있다)는 없는 것으로 본다."""
    try:
        writer = get_stream_writer()
    except (RuntimeError, KeyError):
        return None
    code = getattr(writer, '__code__', None)
    if code is not None and not code.co_names:  # ponytail: no-op writer는 빈 함수. 큐에 넣는 writer로 바뀌면 이 판별을 바꾼다.
        return None
    return writer


def _publish(context: SceneContext, runtime: Runtime, force: bool = False) -> None:
    writer = _live_writer()
    if writer is None or context.drafts is None:
        return
    now = time.monotonic()
    if not force and context.draft_at is not None and now - context.draft_at < DRAFT_INTERVAL:
        context.draft_held = True
        return
    step = context.step(Scene.model_validate(runtime.state['scene']))
    writer({**step, 'result': {**step['result'], 'drafts': [dict(item) for item in context.drafts]}})
    context.draft_at, context.draft_held = now, False


def _open_draft(context: SceneContext, runtime: Runtime, *, index: int, kind: str, character_id: str | None, character_name: str, pov: str):
    """생성 중 부분 prose를 drafts(writing)로 보낸다. writer가 없으면 None이고 호출은 지금과 같다."""
    if _live_writer() is None:
        return None
    meta = {'index': index, 'kind': kind, 'characterId': character_id, 'characterName': character_name, 'pov': pov,
            'attempt': context.draft_attempt, 'status': 'writing'}
    box: dict = {}

    def sink(prose: str, force: bool = False) -> None:
        if context.drafts is None:
            context.drafts = []
        draft = box.get('draft')
        if draft is None:
            draft = {**meta, 'prose': prose}
            box['draft'] = draft
            context.drafts = [*[item for item in context.drafts if item['index'] != index], draft]
            context.drafts.sort(key=lambda item: item['index'])
        else:
            draft['prose'] = prose
        _publish(context, runtime, force)

    token = agent.prose_sink.set(sink)

    def close() -> None:
        agent.prose_sink.reset(token)
        if context.draft_held:
            _publish(context, runtime, force=True)

    return close


def _mark_draft(context: SceneContext, runtime: Runtime, index: int, prose: str, status: str) -> None:
    if not context.drafts:
        return
    for draft in context.drafts:
        if draft['index'] == index:
            draft['prose'], draft['status'] = prose, status
            _publish(context, runtime, force=True)
            return


def _drop_draft(context: SceneContext, runtime: Runtime, index: int) -> None:
    if context.drafts is None:
        return
    kept = [item for item in context.drafts if item['index'] != index]
    if len(kept) == len(context.drafts):
        return
    context.drafts = kept
    _publish(context, runtime, force=True)


def _settle_drafts(context: SceneContext, scene: Scene) -> None:
    """확정된 턴의 초안을 빼거나, 장면이 끝났으면 비운다. step 상태에는 넣지 않고 다음 스트림이 이 목록을 싣는다."""
    if context.drafts is None:
        return
    if scene.result.status in ('completed', 'stopped', 'failed'):
        context.drafts = []
        return
    if scene.result.turns:
        last = scene.result.turns[-1].index
        context.drafts = [item for item in context.drafts if item['index'] != last]


def _owner(world: service.World, plan, kind: str, pov: str, character_id: str | None) -> Card | None:
    """그 턴이 아는 것을 정하는 인물. 대사는 화자, 독백·인물 시점 나레이션은 시점 인물이고 전지적 나레이션은 없다.

    참여 인물이 아니면 연출이 잘못 고른 것이라 실패한다(연출 결정은 모델이 정한 값이라 인물 id를 믿지 않는다).
    """
    point, _, who = pov.partition(':')
    if kind == 'narration' and point == 'omniscient':
        return None
    owner = world.characters.get(character_id or who)
    if owner is None or owner.id not in plan.characterIds:
        raise SimulationFailure(502, service.BAD_ACTION)
    return owner


async def _write(runtime: Runtime, kind: str, pov: str, character_id: str | None = None, purpose: str = 'scene',
                 feedback: list[str] | None = None) -> tuple[str, dict]:
    """한 턴을 쓴다. kind는 character(대사)·monologue(독백)·narration(나레이션). 시점 인물이 있으면 그 인물이 아는 것만으로 쓴다."""
    context: SceneContext = runtime.context
    plan, scene = context.plan, context.preview or Scene.model_validate(runtime.state['scene'])
    world = await asyncio.to_thread(context.world)
    owner = _owner(world, plan, kind, pov, character_id)
    key = (len(scene.result.turns), kind, owner and owner.id)
    if key not in context.views:  # 같은 턴을 다시 쓸 때는 조회한 입력을 다시 만들지 않는다
        context.views[key] = await asyncio.to_thread(service.character_view if owner else service.narrator_view, plan, world, scene,
                                                     *([owner] if owner else []))
    asked, extra, evidence = context.views[key]
    beat, index = service.current_beat(scene.result), len(scene.result.turns)
    given = {**({'authorNote': scene.hint} if scene.hint else {}), **({'feedback': feedback} if feedback else {})}
    refusal, style = None, None
    named = owner if kind != 'narration' else None  # 나레이션은 어느 시점이든 인물이 없다. 시점 인물은 지식 범위일 뿐이다
    close = _open_draft(context, runtime, index=index, kind=kind, character_id=named.id if named else None,
                        character_name=named.title if named else NARRATOR, pov=pov)
    try:
        if kind == 'character':
            style = service.action_style(pov, owner)  # 대사만 인물의 말투, 행동 묘사는 시점에 맞는 인칭의 서술체
            action = service.acted(await asyncio.to_thread(agent.act, {**asked, 'actionStyle': style, **given}))
            prose, observed = action.prose.strip(), action.observed.strip()
            refusal = (action.refusalReason or '알 수 없어요.') if action.refusesBeat and plan.mode == 'flow' else None
            label = f'{owner.title}의 {index + 1}번째 장면'
        else:
            inner = kind == 'monologue'
            data = {**asked, **service.narration_input(plan, world, scene, 'monologue' if inner else purpose, pov), **given}
            written = service.narrated(await asyncio.to_thread(agent.narrate, data), monologue=inner)
            prose, observed = written.prose.strip(), '' if inner else written.observed.strip()
            label = f'{owner.title}의 {index + 1}번째 독백' if inner else f'{NARRATOR}의 {index + 1}번째 장면'
    finally:
        if close:
            close()
    artifact = {'kind': kind, 'characterId': named and named.id, 'characterName': named.title if named else NARRATOR,
                'prose': service.normalize_quotes(prose), 'observed': observed, 'refusal': refusal, 'beat': beat.index if beat else None,
                'evidence': [e.model_dump() for e in evidence],
                'check': {'payload': {**asked, **extra, **({'actionStyle': style} if style else {})}, 'kinds': service.check_kinds(plan, kind, pov),
                          'notices': 'character' if kind == 'character' else 'narration', 'who': label}}
    return f'{label}을(를) 썼어요.', artifact


@tool(response_format='content_and_artifact')
async def narrate(pov: str, purpose: str, runtime: Runtime, feedback: list[str] | None = None) -> tuple[str, dict]:
    """나레이터가 장면의 지문 한 문단을 쓴다. pov는 시점(omniscient·limited:<인물 id>·first:<인물 id>), purpose는 쓰는 이유다."""
    return await _write(runtime, 'narration', pov, purpose=purpose, feedback=feedback)


@tool(response_format='content_and_artifact')
async def monologue(pov: str, runtime: Runtime, feedback: list[str] | None = None) -> tuple[str, dict]:
    """시점 인물(limited:<인물 id>·first:<인물 id>)의 속마음을 나레이터가 그 인물이 아는 범위에서 쓴다. 인물의 대사와 따로 쓰는 턴이다."""
    return await _write(runtime, 'monologue', pov, feedback=feedback)


@tool(response_format='content_and_artifact')
async def speak(character_id: str, pov: str, runtime: Runtime, feedback: list[str] | None = None) -> tuple[str, dict]:
    """인물 한 명이 자기가 아는 것만으로 대사와 짧은 행동을 쓴다. 다른 인물의 속마음과 입력은 받지 않는다."""
    return await _write(runtime, 'character', pov, character_id=character_id, feedback=feedback)


@tool(response_format='content_and_artifact')
async def end_scene(pov: str, runtime: Runtime, feedback: list[str] | None = None) -> tuple[str, dict]:
    """장면을 맺는 마무리 지문을 쓴다. 통과하면 장면이 끝난다."""
    return await _write(runtime, 'narration', pov, purpose='closing', feedback=feedback)


TOOLS = [narrate, monologue, speak, end_scene]
