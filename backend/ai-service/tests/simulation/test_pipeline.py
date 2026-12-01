"""검사 중에 다음 턴의 연출·생성을 먼저 시작한다(#1052).

통과한 턴만 장면·step에 남고, 검사가 실패하거나 통과 뒤 규칙이 받아들이지 않는 미리 만든 턴은 버린다.
다시 말하기·끼어들기·마무리·턴 한도는 겹치지 않는다(대화 안 pausing도 겹친다).
"""

import asyncio
import threading

from app.agent_runtime import UsageLedger
from app.simulation import scene_agent
from app.simulation.prompt import FEEDBACK

from .stubs import KAEL, LINA, PLAN_IF, Run, action, context, narration, seed, speech, staged, text, verdict
from .test_progress import reporting, run_with


def _block(started: threading.Event, gate: threading.Event):
    """검사 스레드가 들어왔음을 알리고, 다음 턴 생성이 문을 열 때까지 기다린다."""
    started.set()
    assert gate.wait(2), '검사가 도는 동안 다음 턴 생성이 시작되지 않았다'


def test_the_next_turn_is_generated_while_the_check_is_still_running(monkeypatch):
    started, gate = threading.Event(), threading.Event()

    def review(payload):
        _block(started, gate)
        return verdict(payload)

    def act(payload):
        assert started.wait(2)
        gate.set()
        return action()

    staged(monkeypatch, speech(KAEL), reviews=review, acts=act, verdicts=lambda payload: verdict(payload, scene_complete=True))
    scene = run_with_auto()
    assert [t.kind for t in scene.result.turns] == ['narration', 'character', 'narration']
    assert scene.result.status == 'completed'


def test_a_failed_check_drops_the_prebuilt_turn_and_rewrites_with_feedback(monkeypatch):
    started, gate = threading.Event(), threading.Event()
    written = []

    def character_check(payload):
        _block(started, gate)
        return verdict(payload, fail=('voice_mix',), detail='BAD-MIX')

    def act(payload):
        if not started.is_set():
            written.append('kept')
            return action()
        if not gate.is_set():
            gate.set()
            written.append('SPECULATIVE')
            return action(prose='"SPECULATIVE" 카엘이 물러섰다.')
        written.append('rewrite')
        return action()

    h = staged(monkeypatch, speech(KAEL), reviews=lambda payload: verdict(payload), acts=act, verdicts=character_check)

    async def collect():
        agent = scene_agent.build_scene_agent(False)
        return [chunk async for chunk in agent.astream(seed(PLAN_IF), {}, context=context(PLAN_IF), stream_mode='custom')]

    chunks = asyncio.run(collect())
    scene = scene_from_last(chunks)
    assert 'SPECULATIVE' in written
    assert all('SPECULATIVE' not in text(chunk) for chunk in chunks)
    assert all('SPECULATIVE' not in turn.prose for turn in scene.result.turns)
    assert (scene.result.status, scene.result.stopReason) == ('stopped', 'check_failed')
    rewritten = [call for call in h.calls.act if call.get('feedback')]
    assert rewritten and all(call['feedback'] == [FEEDBACK['voice_mix']] for call in rewritten)
    assert '말투 섞임' in scene.error


def test_pausing_chat_scene_also_generates_the_next_turn_during_the_check(monkeypatch):
    # 대화 안도 검사 중에 다음 턴을 만든다. 턴이 붙어 멈추면 그 턴은 장면에 남기지 않는다.
    started, gate = threading.Event(), threading.Event()

    def review(payload):
        _block(started, gate)
        return verdict(payload)

    def act(payload):
        assert started.wait(2)
        gate.set()
        return action()

    staged(monkeypatch, speech(KAEL), reviews=review, acts=act, verdicts=lambda payload: verdict(payload, scene_complete=True))
    run = Run().start()
    assert gate.is_set() and run.waiting['awaitingScene'] == 'character_simulation'
    assert [t.kind for t in run.scene.result.turns] == ['narration']


def test_the_closing_turn_and_the_turn_limit_do_not_overlap(monkeypatch):
    in_closing, overlapped = threading.Event(), threading.Event()

    def narrate(payload):
        if payload.get('purpose') == 'closing':
            in_closing.set()
        return narration()

    def review(payload):
        if in_closing.is_set():
            assert not overlapped.wait(0.2), '마무리 턴의 검사 중에 다음 턴 생성이 시작됐다'
        return verdict(payload)

    def act(payload):
        if in_closing.is_set():
            overlapped.set()
        return action()

    h = staged(monkeypatch, speech(KAEL), narrations=narrate, reviews=review, acts=act,
               verdicts=lambda payload: verdict(payload, scene_complete=True))
    scene = run_with_auto()
    assert [call['purpose'] for call in h.calls.narrate] == ['opening', 'closing']
    assert [t.kind for t in scene.result.turns] == ['narration', 'character', 'narration']

    def limited(state, allowed, cast, last):
        return speech(KAEL if state['spoken'] % 2 == 0 else LINA)

    h = staged(monkeypatch, limited, verdicts=lambda payload: verdict(payload))
    scene = run_with_auto()
    assert len(h.calls.act) == len([t for t in scene.result.turns if t.kind == 'character']) == 12
    assert scene.result.stopReason == 'turn_limit'


def test_passed_turns_keep_order_text_and_ledger_including_discarded_usage(monkeypatch):
    h = staged(monkeypatch, speech(KAEL), speech(LINA),
               acts=reporting(lambda payload: action(), 'act'),
               narrations=reporting(lambda payload: narration(), 'narrate', tokens=(20, 8)),
               verdicts=reporting(lambda payload: verdict(payload, scene_complete=len(h.calls.check) == 2), 'check', tokens=(30, 2)),
               reviews=reporting(lambda payload: verdict(payload), 'check', tokens=(30, 2)))
    usage = UsageLedger('simulation.turn', scene_agent.turn)
    scene = run_with([usage])
    assert [t.kind for t in scene.result.turns] == ['narration', 'character', 'character', 'narration']
    assert [t.characterName for t in scene.result.turns if t.kind == 'character'] == ['카엘', '리나']
    assert [t.prose for t in scene.result.turns if t.kind == 'character'] == [action().prose, action().prose]
    assert [(t.index, t.regenerated) for t in scene.result.turns] == [(0, 0), (1, 0), (2, 0), (3, 0)]
    opening = usage.records[0]
    assert [(c['name'], c['inputTokens']) for c in opening['calls']] == [('narrate', 20), ('check', 30)]
    logged = len(h.calls.narrate) + len(h.calls.act) + len(h.calls.check) + len(h.calls.review)
    assert sum(record['modelCalls'] for record in usage.records) == logged
    assert logged > 4  # 시작·대사 둘·마무리보다, 버린 다음 턴의 호출이 장부에 더 있다
    assert action().prose not in text(usage.records) and 'KAEL' not in text(usage.records)


def run_with_auto():
    from .stubs import run_auto
    return run_auto()


def scene_from_last(chunks):
    from app.simulation.models import Scene, SimulationResult
    last = chunks[-1]
    return Scene(result=SimulationResult.model_validate(last['result']), error=last.get('error'))
