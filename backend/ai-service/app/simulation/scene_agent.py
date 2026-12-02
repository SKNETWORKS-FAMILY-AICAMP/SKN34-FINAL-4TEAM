"""인물 시뮬레이션의 장면 에이전트(#362): LangChain `create_agent` + 미들웨어로 장면을 턴 하나씩 쓴다.

한 번 도는 루프는 이렇다. `ProgressMiddleware.before_model`(공통, 직전 턴이 상태에 남긴 단계 결과를 SSE step으로 알림) → `StageMiddleware.before_model`(작가의 조작을 기다리는 턴 사이 interrupt) → `DirectorMiddleware.before_model`
(연출 결정: 이번 턴·화자·시점) → 모델 노드(`DirectorMiddleware.wrap_model_call`이 결정대로 도구 호출을 만든다. 도구를 고르는 건 연출
결정이라 실제 모델은 부르지 않는다) → 도구(나레이션·독백·대사·마무리) → `SceneCheckMiddleware.wrap_tool_call`(검사, 위반이면 그 턴만 최대
2회 재실행, 통과한 턴을 장면에 붙임). 검사가 모델 호출이면 대화 안(pausing)에서도 그 검사가 도는 동안 다음 턴의 연출·생성을 먼저 한다(#1052). 자율 연재는 overlap을 꺼 겹치지 않는다.
장면이 멈춰 interrupt하기 전에는 그 턴을 쓰지 않는다.
통과하고 그 결정이 통과 뒤 규칙에도 맞으면 이어서 검사하고, 아니면 미리 만든 턴은 버린다. 생성 중·검사 중인 글은 진행 스트림의 drafts로만 보내고 체크포인트에는 넣지 않는다. 호출 한도는 라이브러리의 ModelCallLimit·ToolCallLimit이 안전망으로 지킨다. 한도에 닿으면
예외 없이 에이전트가 끝나(exit_behavior='end') 쌓은 장면이 상태에 그대로 남는다. 에이전트는 장면이 끝나거나 멈춰야만 끝나므로 이어 갈
장면(paused·running)인데 끝났다면 한도가 끊은 것이고, 바깥 오케스트레이션이 그 이유(call_limit)를 남긴다.
에이전트 상태는 체크포인트에 남는다: 바깥 오케스트레이션 노드 안에서 돌리면 interrupt가 바깥 그래프로 전달되고, 같은 대화의
resume이 이 에이전트를 멈춘 자리에서 이어 간다. 장면은 JSON(`Scene`)으로만 상태에 둔다.
"""

import asyncio
import os
from collections import namedtuple
from functools import lru_cache
from typing import Any, NotRequired

from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, ModelCallLimitMiddleware, ToolCallLimitMiddleware, hook_config
from langchain.agents.middleware.types import ModelResponse
from langchain_core.callbacks import adispatch_custom_event
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatResult
from langgraph.types import Command, interrupt

from app.agent_runtime import MODEL_EVENT, STEP_EVENT, ProgressMiddleware, StepState, usage_hold
from app.content_mcp.errors import ContentMcpFailure
from app.retrieval.errors import RetrievalFailure
from app.simulation import agent, director, service
from app.simulation.errors import SimulationFailure
from app.simulation.models import Check, Decision, Evidence, Scene, SceneAction, Trail, Turn, Verdict
from app.simulation.prompt import FEEDBACK, KIND_LABELS, NARRATION_FEEDBACK
from app.simulation.service import SceneContext
from app.simulation.tools import TOOLS, _drop_draft, _mark_draft, _settle_drafts, _write

FAILURES = (SimulationFailure, RetrievalFailure, ContentMcpFailure)
LOOP_LIMIT = service.MAX_TURNS * 2  # 모델·도구 호출 안전망. 정상 장면은 턴마다 한 번씩만 부른다
TOOL_OF = {'narration': 'narrate', 'monologue': 'monologue', 'speech': 'speak', 'end': 'end_scene'}
TURN_LIMIT_MESSAGE = f'인물 대사 턴 한도({service.TURN_LIMIT})까지 장면이 끝나지 않아 멈췄어요.'
SKIP_NARRATION_CHECK = 'SIMULATION_SKIP_NARRATION_CHECK'  # 속도 스위치(#642): 1이면 전지적 나레이션 턴은 검사 모델을 부르지 않고 통과로 붙인다
PASSED = Verdict(checks=[], beatDone=False, sceneComplete=False)  # 나레이션은 검사 결과를 장면에 내보이지 않고 비트·완결도 인물 턴만 따진다


Problem = namedtuple('Problem', 'kind detail')  # 모델 검사 앞에서 서버가 잡은 위반. 검사 모델의 항목처럼 kind·detail만 쓴다


def _problem(made: dict, scene: Scene) -> Problem | None:
    """모델 검사 앞에서 서버가 잡는 확실한 위반: 행동 묘사의 인칭·문체, 같은 인물이 앞서 한 대사와 거의 같은 대사. 걸리면 모델을 부르지 않고 다시 쓴다."""
    if reason := service.style_problem(made['prose'], made['check']['payload'].get('actionStyle')):
        return Problem('voice_mix', reason)
    earlier = [t.prose for t in scene.result.turns if t.kind == 'character' and t.characterId == made['characterId']]
    if made['kind'] == 'character' and service.repeated_line(made['prose'], earlier):
        return Problem('repetition', '같은 인물이 앞서 한 대사와 거의 같은 말을 되풀이했어요.')
    return None


class SceneState(StepState):
    """장면 에이전트 상태. scene은 장면 JSON이고, decision은 이번 반복의 연출 결정, pending은 턴이 만들어져 작가를 기다려야 한다는 표시다."""
    scene: NotRequired[dict]
    action: NotRequired[dict | None]  # 바깥 그래프가 이어 주는 작가의 조작(승인 대기에서 장면으로 돌아온 경우)
    decision: NotRequired[dict | None]
    pending: NotRequired[bool]


def _dump(scene: Scene) -> dict:
    return scene.model_dump(mode='json')


class StageMiddleware(AgentMiddleware):
    """턴 단위 사람 개입(HITL에 준하는 interrupt): 턴이 만들어지면 다음 반복 앞에서 멈춰 작가의 조작(next·edit·redo·stop)을 기다린다.

    next·redo는 장면에 반영하고 다음 턴으로 가며, edit는 글만 바꾸고 다시 멈춘다. stop(완결)·반려(declined)한 장면은 이어서
    DirectorMiddleware가 에이전트를 끝낸다. 쌓은 턴이 없으면(첫 턴 실패) 이어 갈 장면이 없어 멈추지 않는다. interrupt 앞에는 부수효과를
    두지 않는다(재개 때 이 훅이 처음부터 다시 실행된다).
    """
    state_schema = SceneState

    async def abefore_agent(self, state: SceneState, runtime) -> dict[str, Any] | None:
        """바깥 그래프가 이어 준 조작(승인 대기 중 edit·redo·next)을 새 실행의 시작에서 장면에 반영한다."""
        if not state.get('action'):
            return None
        scene = service.apply_action(Scene.model_validate(state['scene']), SceneAction.model_validate(state['action']))
        return {'scene': _dump(scene), 'action': None}

    async def abefore_model(self, state: SceneState, runtime) -> dict[str, Any] | None:
        if not state.get('pending'):
            return None
        context: SceneContext = runtime.context
        scene = Scene.model_validate(state['scene'])
        if scene.result.status == 'completed' or not scene.result.turns:  # 끝난 장면은 바깥 그래프의 승인으로 넘기고, 쌓은 턴이 없으면 이어 갈 장면이 없다
            return {'pending': False}
        while True:
            answer = interrupt({'steps': context.live_steps(scene), 'awaitingScene': 'character_simulation'})
            context.scope = answer.get('scope') or context.scope  # Content가 재개마다 새로 서명한 조회 토큰
            if answer.get('scene') is None:  # 장면 없는 거절: 반영하지 않고 끝낸다(승인은 서버가 이 대기에서 먼저 막았다)
                return {'scene': _dump(scene.model_copy(update={'declined': True})), 'pending': False}
            action = SceneAction.model_validate(answer['scene'])
            scene = service.apply_action(scene, action)
            if action.action != 'edit':
                return {'scene': _dump(scene), 'pending': False}


class DirectorMiddleware(AgentMiddleware):
    """연출: 인물이 말하기 전에 반드시 이번 턴(나레이션·독백·대사·마무리)·화자·시점을 정하고 그 결정대로 도구 호출을 만든다.

    장면 시작·메모·비트 전환·마무리처럼 규칙이 정한 턴(service.rules)은 선택지를 좁혀 묻는다. 다시 말하기는 기록된 결정을 그대로 쓴다.
    속도 스위치(`SIMULATION_SKIP_FORCED_DIRECTOR=1`, #642)가 켜져 있으면 고를 턴이 하나뿐이고 대사가 아닌 턴은 묻지 않고 직전 시점으로 정한다(`director.forced`).
    한도에 닿거나 결정이 실패하면 장면을 멈춘 상태로 두고(대화 안이면 작가가 이어 간다) 장면을 끝낼 수 없을 때만 에이전트를 끝낸다.
    """
    state_schema = SceneState

    @hook_config(can_jump_to=['end', 'model'])
    async def abefore_model(self, state: SceneState, runtime) -> dict[str, Any] | None:
        context: SceneContext = runtime.context
        await _release_hold(context)  # 직전 step을 알린 뒤라, 미리 만든 다음 턴의 사용량은 그 턴의 장부로 넘어간다
        if context.ready_decision is not None:
            decision, context.ready_decision = context.ready_decision, None
            scene = Scene.model_validate(state['scene'])
            if scene.declined or scene.result.status in ('completed', 'stopped', 'failed'):
                context.ready_made = None
                return {'jump_to': 'end'}
            return {'decision': decision.model_dump()}
        scene = Scene.model_validate(state['scene'])
        if scene.declined or scene.result.status in ('completed', 'stopped', 'failed'):
            return {'jump_to': 'end'}  # 멈춘 장면은 StageMiddleware가 작가의 조작으로 되살린 뒤에만 이어진다
        stop = 'model' if context.pausing else 'end'
        allowed, required = service.rules(context.plan, scene)
        if required == 'done':  # 이야기가 끝났고 직전이 나레이션이라 마무리 나레이션 없이 끝낸다
            return {'scene': _dump(service.finish_scene(scene)), 'jump_to': 'end'}
        if not allowed:
            return {'scene': _dump(service.stop_scene(scene, TURN_LIMIT_MESSAGE, 'stopped', 'turn_limit')), 'pending': True, 'jump_to': stop}
        try:
            world = await asyncio.to_thread(context.world)
            service.check_plan(context.plan, world)  # 다시 말하기도 참여 인물이 지금 세계관에 모두 있는지 먼저 본다(세계관은 요청마다 다시 읽는다)
            scene = service.with_notice(scene, world.notice)  # 원고 발췌를 못 쓰고 진행한다는 것을 장면 결과에 알린다(숨기지 않는다)
            if scene.redo:
                return {'scene': _dump(scene), 'decision': scene.redo.model_dump()}
            cast = [{'id': i, 'name': world.characters[i].title} for i in context.plan.characterIds]
            last = scene.result.turns[-1].pov if scene.result.turns else None
            # 속도 스위치(#642)가 켜져 있으면 규칙이 정한 턴(대사 아님)은 연출 모델을 묻지 않고 정한다(director.forced).
            decision = director.forced(allowed, last) or await director.decide(service.director_state(context.plan, scene, required), allowed, cast, last)
        except FAILURES as failure:
            stopped = service.stop_scene(scene, str(failure), 'failed')
            # 턴이 없어도 실패한 장면을 알리고, 그 알림에서 실패한 연출 호출의 사용량을 장부에 확정한다
            return {'scene': _dump(stopped), 'pending': True, 'step': context.step(stopped), 'jump_to': stop}
        return {'scene': _dump(scene), 'decision': decision.model_dump()}

    async def awrap_model_call(self, request, handler) -> ModelResponse:
        """결정대로 도구 호출을 만든다. 무엇을 쓸지는 연출 결정이 이미 정했으므로 모델을 다시 부르지 않는다."""
        decision = Decision.model_validate(request.state['decision'])
        scene = Scene.model_validate(request.state['scene'])
        purpose = service.rules(request.runtime.context.plan, scene)[1] or 'scene'
        args = {'narration': {'pov': decision.pov, 'purpose': purpose}, 'monologue': {'pov': decision.pov},
                'speech': {'character_id': decision.speaker, 'pov': decision.pov}, 'end': {'pov': decision.pov}}[decision.turn]
        call = {'name': TOOL_OF[decision.turn], 'args': args, 'id': f'turn-{len(scene.result.turns)}', 'type': 'tool_call'}
        return ModelResponse(result=[AIMessage(content='', tool_calls=[call])])


class SceneCheckMiddleware(AgentMiddleware):
    """장면 검사: 도구가 쓴 턴을 누설·말투·호칭(나레이션은 미래 누설)으로 검사하고, 위반이면 그 턴만 최대 2회 다시 쓰게 한다.

    통과하면 턴을 장면에 붙이고 끝내면 stopReason 없이 completed가 된다. 계속 위반하거나 비트를 따르지 않거나 호출이 실패하면 쌓은
    턴은 그대로 두고 stopped·failed와 이유를 남긴다. 턴이 끝날 때마다 장면의 현재 결과를 상태의 step에 남겨 공통 ProgressMiddleware가 SSE로 알리게 한다.
    속도 스위치(`SIMULATION_SKIP_NARRATION_CHECK=1`, #642)가 켜져 있으면 전지적 나레이션은 서버 규칙 검사만 하고 검사 모델은 부르지 않는다.
    """
    state_schema = SceneState

    async def awrap_tool_call(self, request, handler):
        context: SceneContext = request.runtime.context
        made = None
        if context.ready_made is not None:  # 검사가 통과한 뒤 규칙에도 맞는, 미리 쓴 다음 턴. 도구를 다시 부르지 않는다.
            made, context.ready_made = context.ready_made, None
        call = request.tool_call
        scene, decision = Scene.model_validate(request.state['scene']), Decision.model_validate(request.state['decision'])
        feedback: list[str] = []
        try:
            for attempt in range(service.REGENERATIONS + 1):
                context.draft_attempt = attempt
                if made is None:
                    again = request.override(tool_call={**call, 'args': {**call['args'], **({'feedback': feedback} if feedback else {})}})
                    made = (await handler(again)).artifact
                if made['refusal'] is not None:  # 인물이 성격상 비트를 따를 수 없다고 한다: 기획 쪽 문제라 다시 쓰지 않는다
                    beat = next(b for b in scene.result.beats if b.index == made['beat'])
                    message = (f'{made["characterName"]}이(가) 비트 “{beat.text}”을(를) 따르지 않아 멈췄어요. 인물 설정이나 흐름을 고친 뒤 다시 시도해 주세요. '
                               f'이유: {made["refusal"][:service.CUT]}')
                    return await self._done(call, context, service.stop_scene(scene, message, 'stopped', 'beat_rejected', made['beat'], made['characterId']), 'error')
                spec = made['check']
                if problem := _problem(made, scene):
                    failed = [problem]
                elif made['kind'] == 'narration' and decision.pov == 'omniscient' and os.environ.get(SKIP_NARRATION_CHECK) == '1':
                    return await self._added(call, context, scene, decision, made, PASSED, attempt)  # 서버 규칙(_problem)은 위에서 이미 봤다
                elif attempt == 0 and not feedback and _can_overlap(context, scene, decision):
                    _mark_draft(context, request.runtime, len(scene.result.turns), made['prose'], 'checking')
                    return await self._overlap(request, handler, call, context, scene, decision, made, spec)
                else:
                    _mark_draft(context, request.runtime, len(scene.result.turns), made['prose'], 'checking')
                    payload = service.check_payload(spec['payload'], spec['kinds'], made['prose'])
                    verdict = await asyncio.to_thread(agent.check, payload)
                    service.verify(verdict, spec['kinds'], payload)
                    failed = [c for c in verdict.checks if not c.passed]
                    if not failed:
                        return await self._added(call, context, scene, decision, made, verdict, attempt)
                notices = NARRATION_FEEDBACK if spec['notices'] == 'narration' else FEEDBACK
                feedback = [notices[c.kind] for c in failed]
                made = None
            labels = ', '.join(KIND_LABELS[c.kind] for c in failed)
            message = f'{spec["who"]}이(가) 검사를 통과하지 못해 멈췄어요: {labels}. {failed[0].detail[:service.CUT]}'
            return await self._done(call, context, service.stop_scene(scene, message, 'stopped', 'check_failed'), 'error')
        except FAILURES as failure:
            await _release_hold(context)
            return await self._done(call, context, service.stop_scene(scene, str(failure), 'failed'), 'error')

    async def _overlap(self, request, handler, call, context, scene, decision, made, spec):
        """모델 검사가 도는 동안 다음 턴의 연출·생성을 먼저 한다. 태스크는 체크포인트가 아니라 실행 컨텍스트에만 둔다."""
        payload = service.check_payload(spec['payload'], spec['kinds'], made['prose'])
        task = asyncio.create_task(self._checked(payload, spec['kinds']))
        context.ahead = task  # 재개(interrupt) 때는 이 컨텍스트가 새로 만들어져 겹침 없이 시작한다
        _arm_hold(context)
        speculative, spec_error = None, None
        try:
            speculative = await _speculate(request.runtime, context, scene, decision, made)
        except FAILURES as failure:
            spec_error = failure
        try:
            verdict = await task
        except FAILURES as failure:
            context.ahead = None
            await _release_hold(context)
            return await self._done(call, context, service.stop_scene(scene, str(failure), 'failed'), 'error')
        finally:
            context.ahead = None
            if not task.done():
                task.cancel()
        failed = [c for c in verdict.checks if not c.passed]
        if failed:
            _drop_draft(context, request.runtime, len(scene.result.turns) + 1)
            _drop_view(context, len(scene.result.turns) + 1)
            await _release_hold(context)  # 버린 턴의 사용량은 이번 멈춤·다시 쓰기의 장부에 남긴다
            if spec_error is None:
                return await self._retry(request, handler, call, context, scene, decision, spec, failed)
            await _note_tool_failure()
            return await self._done(call, context, service.stop_scene(scene, str(spec_error), 'failed'), 'error')
        added = _commit(context, scene, decision, made, verdict, 0)
        if spec_error is not None:  # 이 턴은 통과했다. 다음 턴을 만들지 못한 실패는 숨기지 않는다.
            _drop_draft(context, request.runtime, len(scene.result.turns) + 1)
            _drop_view(context, len(scene.result.turns) + 1)
            await _release_hold(context)
            await adispatch_custom_event(STEP_EVENT, context.step(added))  # 통과한 턴의 장부를 먼저 닫는다
            await _note_tool_failure()  # 그래프 도구가 아니라 여기서 죽었으므로 도구 실패 콜백이 안 울린다
            return await self._done(call, context, service.stop_scene(added, str(spec_error), 'failed'), 'error')
        if speculative and _still_valid(context.plan, added, speculative):
            context.ready_decision, context.ready_made = speculative  # 사용량은 다음 step까지 잡아 둔다
            return await self._done(call, context, added)
        _drop_draft(context, request.runtime, len(scene.result.turns) + 1)
        _drop_view(context, len(scene.result.turns) + 1)
        if speculative is None:
            await _release_hold(context)
        return await self._done(call, context, added)  # 규칙이 바뀌어 버린 턴의 사용량은 다음 턴 장부로 넘어간다

    async def _retry(self, request, handler, call, context, scene, decision, spec, failed):
        """미리 만든 다음 턴을 버리고, 어긋난 턴만 피드백을 붙여 최대 REGENERATIONS회 다시 쓴다. 다시 쓰는 동안은 겹치지 않는다."""
        notices = NARRATION_FEEDBACK if spec['notices'] == 'narration' else FEEDBACK
        feedback = [notices[c.kind] for c in failed]
        for attempt in range(1, service.REGENERATIONS + 1):
            context.draft_attempt = attempt
            again = request.override(tool_call={**call, 'args': {**call['args'], 'feedback': feedback}})
            made = (await handler(again)).artifact
            if made['refusal'] is not None:
                beat = next(b for b in scene.result.beats if b.index == made['beat'])
                message = (f'{made["characterName"]}이(가) 비트 “{beat.text}”을(를) 따르지 않아 멈췄어요. 인물 설정이나 흐름을 고친 뒤 다시 시도해 주세요. '
                           f'이유: {made["refusal"][:service.CUT]}')
                return await self._done(call, context, service.stop_scene(scene, message, 'stopped', 'beat_rejected', made['beat'], made['characterId']), 'error')
            spec = made['check']
            if problem := _problem(made, scene):
                failed = [problem]
            elif made['kind'] == 'narration' and decision.pov == 'omniscient' and os.environ.get(SKIP_NARRATION_CHECK) == '1':
                return await self._added(call, context, scene, decision, made, PASSED, attempt)
            else:
                _mark_draft(context, request.runtime, len(scene.result.turns), made['prose'], 'checking')
                payload = service.check_payload(spec['payload'], spec['kinds'], made['prose'])
                verdict = await asyncio.to_thread(agent.check, payload)
                service.verify(verdict, spec['kinds'], payload)
                failed = [c for c in verdict.checks if not c.passed]
                if not failed:
                    return await self._added(call, context, scene, decision, made, verdict, attempt)
            feedback = [notices[c.kind] for c in failed]
        labels = ', '.join(KIND_LABELS[c.kind] for c in failed)
        message = f'{spec["who"]}이(가) 검사를 통과하지 못해 멈췄어요: {labels}. {failed[0].detail[:service.CUT]}'
        return await self._done(call, context, service.stop_scene(scene, message, 'stopped', 'check_failed'), 'error')

    async def _checked(self, payload: dict, kinds: list[str]):
        verdict = await asyncio.to_thread(agent.check, payload)
        service.verify(verdict, kinds, payload)
        return verdict

    async def _added(self, call: dict, context: SceneContext, scene: Scene, decision: Decision, made: dict, verdict, attempt: int) -> Command:
        return await self._done(call, context, _commit(context, scene, decision, made, verdict, attempt))

    async def _done(self, call: dict, context: SceneContext, scene: Scene, status: str = 'success') -> Command:
        _settle_drafts(context, scene)
        message = ToolMessage(content=scene.error or '턴을 장면에 붙였어요.', tool_call_id=call['id'], name=call['name'], status=status)
        return Command(update={'scene': _dump(scene), 'pending': True, 'decision': None, 'step': context.step(scene), 'messages': [message]})

    async def aafter_agent(self, state: SceneState, runtime) -> dict[str, Any] | None:
        """에이전트가 끝날 때 결과를 정리한다: 턴 사이 표시를 비운다. 마지막 결과는 바깥 그래프의 단계 결과가 알린다."""
        return {'pending': False, 'decision': None}


def _can_overlap(context: SceneContext, scene: Scene, decision: Decision) -> bool:
    """검사와 다음 턴을 겹친다. 겹침을 끈 요청·다시 말하기·끼어들기·마무리·한도에 닿는 턴은 지금처럼 검사를 기다린다.

    대화 안(pausing)도 겹친다: pausing은 장면이 멈출 때만 작가를 기다리고 턴 사이에서는 멈추지 않는다. 자율 연재는 overlap을 끈다.
    """
    if not context.overlap or scene.redo or scene.memo or scene.hint or decision.turn == 'end':
        return False
    spoken = sum(t.kind == 'character' for t in scene.result.turns) + (decision.turn == 'speech')
    return spoken < service.TURN_LIMIT and len(scene.result.turns) + 1 < service.MAX_TURNS


def _provisional(scene: Scene, decision: Decision, made: dict) -> Scene:
    """검사 전 턴을 연출 입력에만 붙인다. 비트 완료·이야기 끝은 검사 결과라 여기에는 없다."""
    scene = scene.model_copy(deep=True)
    kind = made['kind']
    turn = Turn(index=len(scene.result.turns), kind=kind, characterId=made['characterId'], characterName=made['characterName'],
                prose=made['prose'], regenerated=0, pov=decision.pov, evidence=[Evidence(**e) for e in made['evidence']], checks=[])
    entry = Trail(decision=decision, observed=made['observed'], beat=made['beat'], done=False, ended=False, closing=False,
                  note=scene.memo if kind == 'narration' else None)
    scene.result.turns.append(turn)
    scene.trail.append(entry)
    return scene


async def _next_decision(context: SceneContext, scene: Scene) -> Decision | None:
    """미리 만들 다음 턴의 연출. 규칙이 턴을 두지 않으면 None(그래프가 이어서 끝낸다)."""
    allowed, required = service.rules(context.plan, scene)
    if required == 'done' or not allowed or scene.declined or scene.result.status in ('completed', 'stopped', 'failed'):
        return None
    world = await asyncio.to_thread(context.world)
    service.check_plan(context.plan, world)
    if scene.redo:
        return scene.redo
    cast = [{'id': i, 'name': world.characters[i].title} for i in context.plan.characterIds]
    last = scene.result.turns[-1].pov if scene.result.turns else None
    return director.forced(allowed, last) or await director.decide(service.director_state(context.plan, scene, required), allowed, cast, last)


async def _speculate(runtime, context: SceneContext, scene: Scene, decision: Decision, made: dict):
    """검사 전 내용으로 다음 턴을 연출하고 쓴다. 못 만들면 None."""
    preview = _provisional(scene, decision, made)
    context.preview = preview
    try:
        nxt = await _next_decision(context, preview)
        if nxt is None:
            return None
        purpose = 'closing' if nxt.turn == 'end' else (service.rules(context.plan, preview)[1] or 'scene')
        kind = {'narration': 'narration', 'monologue': 'monologue', 'speech': 'character', 'end': 'narration'}[nxt.turn]
        _, artifact = await _write(runtime, kind, nxt.pov, nxt.speaker, purpose)
        artifact['purpose'] = purpose
        return nxt, artifact
    finally:
        context.preview = None


def _still_valid(plan, scene: Scene, speculative) -> bool:
    """통과 뒤 규칙이 미리 정한 턴을 받아들이면 그 결정을 그대로 쓴다."""
    decision, made = speculative
    allowed, required = service.rules(plan, scene)
    if decision.turn not in allowed:
        return False
    return decision.turn not in ('narration', 'end') or made.get('purpose') == (required or 'scene')


def _commit(context: SceneContext, scene: Scene, decision: Decision, made: dict, verdict, attempt: int) -> Scene:
    turn_kind = made['kind']
    beat = next((b for b in scene.result.beats if b.index == made['beat']), None)
    done = turn_kind == 'character' and context.plan.mode == 'flow' and verdict.beatDone
    ended = turn_kind == 'character' and (
        verdict.sceneComplete if context.plan.mode == 'if' else done and all(b.status == 'done' or b is beat for b in scene.result.beats))
    turn = Turn(index=len(scene.result.turns), kind=turn_kind, characterId=made['characterId'], characterName=made['characterName'],
                prose=made['prose'], regenerated=attempt, pov=decision.pov, evidence=[Evidence(**e) for e in made['evidence']],
                checks=[Check(kind=c.kind, passed=c.passed, detail=c.detail[:service.CUT]) for c in verdict.checks] if turn_kind == 'character' else [])
    entry = Trail(decision=decision, observed=made['observed'], beat=made['beat'], done=done, ended=ended,
                  closing=decision.turn == 'end', note=scene.memo if turn_kind == 'narration' else None)
    return service.add_turn(scene, turn, entry)


def _drop_view(context: SceneContext, index: int) -> None:
    """버린 다음 턴이 모아 둔 입력을 지운다. 같은 번호의 실제 다음 턴이 그 입력을 다시 쓰지 않게."""
    context.views = {key: value for key, value in context.views.items() if key[0] != index}


def _arm_hold(context: SceneContext) -> None:
    context.hold = []  # 노드는 서로 다른 컨텍스트 사본이라 ContextVar만으로는 다음 노드가 이 목록을 못 본다
    usage_hold.set(context.hold)


async def _note_tool_failure() -> None:
    await adispatch_custom_event(MODEL_EVENT, {'name': 'tool', 'ms': 0, 'failed': True, 'inputTokens': None, 'outputTokens': None})


async def _release_hold(context: SceneContext) -> None:
    box, context.hold = context.hold, None
    usage_hold.set(None)
    for event in box or ():
        await adispatch_custom_event(MODEL_EVENT, event)


class DirectorModel(BaseChatModel):
    """create_agent가 요구해서 두는 자리 표시 모델. 도구 호출은 연출 결정이 만들어 모델 노드에서 호출되지 않는다."""

    @property
    def _llm_type(self) -> str:
        return 'director-decides'

    def _generate(self, *args: Any, **kwargs: Any) -> ChatResult:
        raise RuntimeError('장면 에이전트는 모델을 부르지 않는다. 도구 호출은 연출 결정이 만든다.')

    def bind_tools(self, tools, **kwargs: Any):
        return self


def build_scene_agent(pausing: bool, checkpointer=None):
    """장면 에이전트. pausing이면 턴 사이에서 멈춘다(대화 안, 체크포인터 필요). 아니면 장면이 끝날 때까지 한 번에 돈다."""
    return create_agent(
        DirectorModel(), tools=TOOLS, name='scene_agent', context_schema=SceneContext, checkpointer=checkpointer,
        middleware=[ProgressMiddleware(), *([StageMiddleware()] if pausing else []), DirectorMiddleware(),
                    ModelCallLimitMiddleware(thread_limit=LOOP_LIMIT, run_limit=LOOP_LIMIT, exit_behavior='end'),
                    ToolCallLimitMiddleware(thread_limit=LOOP_LIMIT, run_limit=LOOP_LIMIT, exit_behavior='end'), SceneCheckMiddleware()])


@lru_cache(maxsize=2)
def scene_agent(pausing: bool):
    """바깥 오케스트레이션 노드가 부르는 에이전트. 체크포인터는 바깥 그래프의 것을 이어받는다."""
    return build_scene_agent(pausing)


def turn(step: dict) -> dict:
    """사용량 장부(UsageLedger)가 턴 span에 남길 식별: 그때까지 쌓인 턴 수와 장면 상태."""
    return {'turn': len(step['result']['turns']), 'status': step['result']['status']}
