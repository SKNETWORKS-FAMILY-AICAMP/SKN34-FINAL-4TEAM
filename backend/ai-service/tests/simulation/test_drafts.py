"""검사 전 글을 진행 스트림의 drafts로 보낸다(#1052 B안).

생성 중에는 writing, 검사 중에는 checking이다. 통과하면 초안이 빠지고 turns에 들어가고,
다시 쓰면 attempt가 오르며, 미리 만든 다음 턴을 버리면 그 초안이 빠진다. writer가 없으면 결과는 같다.
"""

import asyncio
import json
from types import SimpleNamespace

from langchain_core.messages import AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk
from langgraph.checkpoint.memory import InMemorySaver
from langchain_openai.chat_models.base import BaseChatOpenAI

from app.simulation import agent, tools
from app.simulation.models import Action
from app.simulation.scene_agent import build_scene_agent

from .stubs import KAEL, PLAN_IF, action, context, seed, speech, staged, verdict

FULL = '카엘이 낮게 말했다. "멈춰."'
MIDDLE = '카엘이 말'


def test_partial_prose_reads_escapes_and_an_unclosed_string():
    assert agent.partial_prose('') is None
    assert agent.partial_prose('{"observed": "아직') is None
    assert agent.partial_prose('{"prose": "성문') == '성문'
    assert agent.partial_prose('{"prose": "말\\"멈\\n가\\uac00') == '말"멈\n가가'
    assert agent.partial_prose('{"prose": "말\\"멈\\n\\uac00') == '말"멈\n가'
    assert agent.partial_prose('{"prose": "말\\') == '말'  # 끝의 미완성 이스케이프는 빼 둔다
    assert agent.partial_prose('{"prose": "말\\uac') == '말'
    assert agent.partial_prose('{"observed": "\\\\"prose\\\\": \\\\"가짜\\\\"", "prose": "실') == '실'
    assert agent.partial_prose('{"prose": "끝", "observed": "밤"}') == '끝'
    assert agent.partial_prose('{"prose": "') == ''


def test_streaming_act_emits_partial_prose_and_returns_the_validated_action(monkeypatch):
    made = Action(prose='성문 앞에서 카엘이 말했다.', observed='카엘이 막아섰다.', refusesBeat=False, refusalReason=None)
    body = made.model_dump_json()
    cut = body.index('성') + 1
    pieces = [body[:cut], body[cut:]]
    seen = []

    def fake_stream(self, messages, stop=None, run_manager=None, **kwargs):
        for piece in pieces:
            yield ChatGenerationChunk(message=AIMessageChunk(content=[{'type': 'text', 'text': piece, 'index': 0}]))
        yield ChatGenerationChunk(message=AIMessageChunk(
            content=[{'type': 'text', 'text': '', 'index': 0}], additional_kwargs={'parsed': made},
            response_metadata={'status': 'completed', 'model_name': 'm'},
            usage_metadata={'input_tokens': 10, 'output_tokens': 4, 'total_tokens': 14}))

    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    monkeypatch.setenv('OPENAI_MODEL', 'test-model')
    monkeypatch.setattr(BaseChatOpenAI, '_stream_responses', fake_stream)
    token = agent.prose_sink.set(lambda prose, force=False: seen.append((prose, force)))
    try:
        got = agent.act({'known': []})
    finally:
        agent.prose_sink.reset(token)
    assert got == made
    assert seen[0] == ('성', False) and any(force for _, force in seen)
    assert seen[-1][0] == made.prose


def test_partial_prose_is_drafted_while_writing_then_a_pass_moves_it_into_turns(monkeypatch):
    def act(payload):
        agent.emit_prose('카')
        agent.emit_prose(MIDDLE)
        agent.emit_prose(FULL)
        return action(prose=FULL)

    chunks = _chunks(monkeypatch, act, verdicts=lambda payload: verdict(payload, scene_complete=True)).chunks
    writing = [d['prose'] for c in chunks for d in _drafts(c) if d['index'] == 1 and d['status'] == 'writing']
    assert writing[0] == '카' and MIDDLE not in writing and writing[-1] == FULL  # 300ms 안이면 가운데는 빠지고 마지막은 간다
    assert any(d['status'] == 'checking' and d['prose'] == FULL and d['attempt'] == 0 for c in chunks for d in _drafts(c))
    passed = next(c for c in chunks if any(t['prose'] == FULL and t['kind'] == 'character' for t in c['result']['turns']))
    assert all(d['index'] != 1 for d in _drafts(passed))
    assert passed['result']['turns'][1]['prose'] == FULL


def test_a_failed_check_rewrites_the_same_draft_with_a_higher_attempt(monkeypatch):
    calls = []

    def act(payload):
        calls.append(payload)
        prose = '카엘이 낮게 말했다. "싫어."' if len(calls) == 1 else FULL
        agent.emit_prose(prose)
        return action(prose=prose)

    fails = {'n': 0}

    def verdicts(payload):
        fails['n'] += 1
        if fails['n'] == 1:
            return verdict(payload, fail=('voice_mix',))
        return verdict(payload, scene_complete=True)

    chunks = _chunks(monkeypatch, act, verdicts=verdicts).chunks
    attempts = [d['attempt'] for c in chunks for d in _drafts(c) if d['index'] == 1]
    assert 0 in attempts and 1 in attempts
    assert any(d['attempt'] == 1 and d['status'] == 'writing' and d['prose'] == FULL for c in chunks for d in _drafts(c))
    done = next(c for c in chunks if any(t['prose'] == FULL for t in c['result']['turns']))
    assert done['result']['turns'][1]['regenerated'] == 1


def test_a_discarded_prebuilt_turn_leaves_the_drafts(monkeypatch):
    seen = []

    def act(payload):
        seen.append(len(seen))
        prose = {0: '카엘이 낮게 말했다. "싫어."', 1: 'SPECULATIVE 다음 턴', 2: FULL}[min(len(seen) - 1, 2)]
        agent.emit_prose(prose)
        return action(prose=prose)

    chunks = _chunks(monkeypatch, act, verdicts=lambda payload: verdict(payload, fail=('voice_mix',))).chunks
    later = next(i for i, c in enumerate(chunks) if 'SPECULATIVE 다음 턴' in [d['prose'] for d in _drafts(c)])
    # 버린 뒤 다시 쓰는 초안만 남고, 미리 만든 턴은 확정 턴에도 없다
    assert any('SPECULATIVE 다음 턴' not in [d['prose'] for d in _drafts(c)] and any(d['index'] == 1 and d['attempt'] >= 1 for d in _drafts(c)) for c in chunks[later + 1:])
    assert all('SPECULATIVE' not in t['prose'] for c in chunks for t in c['result']['turns'])


def test_without_a_writer_the_scene_result_matches_and_drafts_stay_out_of_the_checkpoint(monkeypatch):
    def act(payload):
        agent.emit_prose('카')
        agent.emit_prose(FULL)
        return action(prose=FULL)

    live = _chunks(monkeypatch, act, verdicts=lambda payload: verdict(payload, scene_complete=True), saver=True)
    assert any(_drafts(c) for c in live.chunks)
    monkeypatch.setattr(tools, '_live_writer', lambda: None)
    quiet = _chunks(monkeypatch, act, verdicts=lambda payload: verdict(payload, scene_complete=True), saver=True)
    assert all('drafts' not in c['result'] for c in quiet.chunks)
    assert [t['prose'] for t in quiet.chunks[-1]['result']['turns']] == [t['prose'] for t in live.chunks[-1]['result']['turns']]
    assert quiet.chunks[-1]['result']['status'] == live.chunks[-1]['result']['status'] == 'completed'
    state = asyncio.run(live.graph.aget_state(live.config))
    assert 'drafts' not in json.dumps(state.values['scene'])


def _drafts(chunk):
    return chunk['result'].get('drafts') or []


def _chunks(monkeypatch, act, verdicts, saver=False):
    staged(monkeypatch, speech(KAEL), acts=act, verdicts=verdicts)
    graph = build_scene_agent(False, InMemorySaver() if saver else None)
    config = {'configurable': {'thread_id': 'drafts'}}

    async def collect():
        return [c async for c in graph.astream(seed(PLAN_IF), config, context=context(PLAN_IF), stream_mode='custom')]

    return SimpleNamespace(chunks=asyncio.run(collect()), graph=graph, config=config)
