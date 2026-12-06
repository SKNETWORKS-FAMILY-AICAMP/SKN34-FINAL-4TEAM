import asyncio
import base64
import contextlib
import json
import re
import threading
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.content_mcp.errors import ContentMcpFailure
from app.intent.errors import IntentFailure
from app.intent.prompt import CLARIFY_MESSAGE
from app.story_qa import service as story_qa
from app.story_qa.errors import StoryQaFailure
from app.orchestration import prompt, service, tools
from app.orchestration.models import AppliedDraft, AttachmentRef, ChatTurn, OrchestrationRequest, QaStepResult
from app.rating.errors import RatingFailure
from app.research.errors import ResearchFailure

from app.retrieval.errors import RetrievalFailure, RetrievalUnavailable
from app.manuscript_review.models import Finding as ReviewFinding, ReviewResponse
from app.manuscript_review import service as manuscript_review
from app.manuscript_review.errors import ReviewFailure
from app.simulation import scene_agent, service as simulation
from app.simulation.errors import SimulationFailure
from app.simulation.models import SimulationPlan
from app.world_review import service as world_review
from app.world_review.errors import WorldReviewFailure
from app.world_review.models import Affected, EnrichResult, Finding as WorldFinding, Fix, ImpactResult, WorldReviewResult

from fake_chat import fake_chat
from traced import MEMBER, attrs, bearer, status_of

from app.writing.errors import WritingFailure
from app.writing.models import PatchResponse

from .stubs import (BEAT, CLOSING, CONTEXT, DRAFT, FORM, LINE, OPENING, PATCH, PLAN_READ, PLAN_REVISION, QA, RANGE_PATCH, REVIEW, SCENE_TEXT, SCOPE,
                    WEB, NO_WORLD, WORLD, WORLD_ENRICH, WORLD_PLANS, WORLD_REVIEW, WORLD_REVIEW_REQUEST, Step, fake_agents, fake_main, fake_scene, plan)

REAL_PATCH = tools.writing.patch  # fake_agents가 바꾸기 전의 실제 부분 수정
REAL_WORLD = {name: getattr(world_review, name) for name in ('linked_request', 'review', 'linked_world', 'enrich', 'impact')}  # fake_agents가 바꾸기 전의 실제 함수


def real_world(monkeypatch, *names):
    """fake_agents가 대역으로 바꾼 World 서비스 함수를 실제 함수로 되돌린다."""
    for name in names:
        monkeypatch.setattr(tools.world_review, name, REAL_WORLD[name])
# 연결 세계관을 읽은 응답(world_studio_read). 카드 하나(인물 카엘)가 있다.
WORLD_READ = {'worldId': 'w', 'draftRevision': 3, 'name': '달빛 세계', 'description': '', 'relationships': [], 'cards': [
    {'id': 'k', 'title': 'KAEL', 'body': '북문을 지키는 기사', 'cardType': 'character', 'areaCode': 'society', 'lifecycle': 'active',
     'semanticMetadata': {'characterDocs': {'soul': '말이 짧다', 'goal': '', 'episodes': {}}}}]}


def run(request='요청', **body):
    return asyncio.run(service.run(OrchestrationRequest(request=request, **body)))


def names(calls):
    return [name for name, *_ in calls]


def test_router_receives_request_operation_and_materials(monkeypatch):
    calls = fake_agents(monkeypatch, plan('story_context'))
    run('규칙 알려줘', operation='story_context', materials=['자료'], inputs={'story_context': QA})
    assert calls[0][1] == ('규칙 알려줘', 'story_context', ['자료'], [])


def test_missing_input_without_a_conversation_ends_as_needs_input_and_keeps_the_finished_steps(monkeypatch):
    calls = fake_agents(monkeypatch, plan('story_context', 'research'))
    result = run(inputs={'story_context': QA})
    assert (result.status, result.missingInputs) == ('needs_input', ['research'])
    assert names(calls) == ['judge', 'story_context'] and [s.feature for s in result.steps] == ['story_context']


def test_independent_steps_run_in_plan_order_with_own_inputs(monkeypatch):
    calls = fake_agents(monkeypatch, plan('research', 'story_context', 'writing_editing'))
    result = run(inputs={'story_context': QA, 'research': WEB, 'writing_editing': DRAFT})
    assert result.status == 'completed'
    assert names(calls) == ['judge', 'research', 'story_context', 'draft']
    assert [s.feature for s in result.steps] == ['research', 'story_context', 'writing_editing']
    assert result.steps[1].result.claims[0].sourceIds == ['a']
    assert calls[1][1][0].question == WEB['question']


def test_writing_patch_input_runs_patch(monkeypatch):
    calls = fake_agents(monkeypatch, plan('writing_editing'))
    result = run(inputs={'writing_editing': PATCH})
    assert names(calls) == ['judge', 'patch']
    assert result.steps[0].result.after == '그는 차갑게 웃었다.'


def test_failed_step_keeps_earlier_result_and_starts_no_new_step(monkeypatch):
    calls = fake_agents(monkeypatch, plan('story_context', 'research', 'writing_editing'),
                        fail={'research': ResearchFailure(503, '웹 검색에 실패했습니다.')})
    result = run(inputs={'story_context': QA, 'research': WEB, 'writing_editing': DRAFT})
    assert result.status == 'failed'
    assert [(s.status, s.error) for s in result.steps] == [
        ('completed', None), ('failed', '웹 검색에 실패했습니다.')]
    assert names(calls) == ['judge', 'story_context', 'research']


def test_router_failure_propagates(monkeypatch):
    fake_agents(monkeypatch, plan('story_context'), fail={'judge': IntentFailure()})
    with pytest.raises(IntentFailure):
        run(inputs={'story_context': QA})


def stream(request='요청', activities=False, on_event=None, **body):
    """SSE 이벤트 (이름, data). 진행 목록(activity, #784)은 activities=True일 때만 남긴다. on_event(이름, data)는 이벤트를 받는 즉시 부른다."""
    async def collect():
        events = []
        async for e in service.stream(OrchestrationRequest(request=request, **body)):
            on_event and on_event(e.event, e.data)
            if activities or e.event != 'activity':
                events.append((e.event, e.data))
        return events
    return asyncio.run(collect())


def rows(events):
    """activity는 (activity, 라벨, 상태), 나머지는 (이벤트, 기능)."""
    return [(name, data['label'], data['status']) if name == 'activity' else (name, data.get('feature')) for name, data in events]


def test_stream_reports_activities_for_the_guard_and_each_sub_agent_in_order(monkeypatch):
    fake_agents(monkeypatch, plan('story_context', 'research'), fail={'research': ResearchFailure(503, '웹 검색에 실패했습니다.')})
    events = stream(inputs={'story_context': QA, 'research': WEB}, activities=True)
    assert rows(events) == [
        ('activity', '요청 확인', 'running'), ('activity', '요청 확인', 'done'), ('plan', None),
        ('started', 'story_context'), ('activity', '작품 질문', 'running'), ('activity', '작품 질문', 'done'), ('step', 'story_context'),
        ('started', 'research'), ('activity', '고증 조사', 'running'), ('activity', '고증 조사', 'failed'), ('step', 'research'), ('done', None)]
    qa = [d for n, d in events if n == 'activity' and d['label'] == '작품 질문']
    assert qa[0]['id'] == qa[1]['id'] and qa[0]['feature'] == 'story_context' and set(qa[0]) == {'id', 'label', 'target', 'status', 'feature'}


def test_stream_shows_the_failed_guard_activity_before_the_error(monkeypatch):
    fake_agents(monkeypatch, plan('story_context'), fail={'judge': IntentFailure()})
    assert rows(stream(activities=True)) == [('activity', '요청 확인', 'running'), ('activity', '요청 확인', 'failed'), ('error', None)]


def test_stream_reports_plan_each_step_start_and_result_then_done(monkeypatch):
    fake_agents(monkeypatch, plan('story_context', 'research'))
    events = stream(inputs={'story_context': QA, 'research': WEB})
    assert [(name, data.get('feature')) for name, data in events] == [
        ('plan', None), ('started', 'story_context'), ('step', 'story_context'),
        ('started', 'research'), ('step', 'research'), ('done', None)]
    assert [s['feature'] for s in events[0][1]['steps']] == ['story_context', 'research']
    assert events[2][1]['status'] == 'completed' and events[2][1]['result']['claims'][0]['sourceIds'] == ['a']
    assert events[-1][1]['status'] == 'completed' and len(events[-1][1]['steps']) == 2


def test_stream_stops_starting_steps_after_failure(monkeypatch):
    fake_agents(monkeypatch, plan('story_context', 'research'),
                fail={'story_context': StoryQaFailure(502, 'Q&A 모델 응답을 확인할 수 없습니다.')})
    events = stream(inputs={'story_context': QA, 'research': WEB})
    assert [name for name, _ in events] == ['plan', 'started', 'step', 'done']
    assert events[2][1]['error'] == 'Q&A 모델 응답을 확인할 수 없습니다.'
    assert events[-1][1]['status'] == 'failed'


def test_stream_of_a_batch_sends_steps_as_they_finish_and_done_in_call_order(monkeypatch):
    fake_agents(monkeypatch, plan(['story_context', 'research']))
    research_sent, waited, qa = threading.Event(), [], tools.story_qa.answer

    def qa_after_research_step(data):  # Q&A는 research step을 소비자가 받은 뒤에야 끝난다. 5초 안에 못 받으면 waited에 False가 남는다
        waited.append(research_sent.wait(5))
        return qa(data)

    monkeypatch.setattr(tools.story_qa, 'answer', qa_after_research_step)
    events = stream(inputs={'story_context': QA, 'research': WEB},
                    on_event=lambda name, data: name == 'step' and data['feature'] == 'research' and research_sent.set())
    assert waited == [True], '순차 실행으로 돌아감?'  # 이벤트 단언보다 먼저: 시간 초과가 error 이벤트 뒤에 가려지지 않게 한다
    assert [name for name, _ in events] == ['plan', 'started', 'started', 'step', 'step', 'done']
    assert [data['feature'] for name, data in events if name == 'step'] == ['research', 'story_context']  # 먼저 끝난 결과가 먼저
    assert [s['feature'] for s in events[-1][1]['steps']] == ['story_context', 'research']  # 모델이 부른 순서


def test_batched_steps_are_overlapping_spans_of_the_same_trace(monkeypatch, spans):
    fake_agents(monkeypatch, plan(['story_context', 'research']))
    both_running, met = threading.Barrier(2), []  # 두 단계가 모두 실행에 들어와야 풀린다. 5초 안에 못 모이면 met에 False가 남는다

    def meet(module, name):
        real = getattr(module, name)

        def call(data):
            try:
                both_running.wait(5)
                met.append(True)
            except threading.BrokenBarrierError:
                met.append(False)
            return real(data)

        monkeypatch.setattr(module, name, call)

    meet(tools.story_qa, 'answer')
    meet(tools.research, 'research')
    run(inputs={'story_context': QA, 'research': WEB})
    assert met == [True, True], '순차 실행으로 돌아감?'  # 시간 초과가 BrokenBarrierError 추적으로 가려지지 않게 span 단언보다 먼저 확인한다
    found = {s.name: s for s in spans()}
    qa, web, root = found['step.story_context'], found['step.research'], found['orchestration']
    assert qa.parent.span_id == web.parent.span_id == root.context.span_id
    assert web.start_time <= qa.end_time and qa.start_time <= web.end_time  # 동시 실행은 Barrier가 보장한다. 바로 끝나는 두 구간은 시계 해상도 때문에 같은 시각일 수 있다


def test_stream_without_execution_ends_with_done_status(monkeypatch):
    fake_agents(monkeypatch, plan(status='clarify'))
    events = stream()
    assert [name for name, _ in events] == ['done']
    assert events[-1][1]['status'] == 'clarify'


def test_stream_router_failure_is_an_error_event(monkeypatch):
    fake_agents(monkeypatch, plan('story_context'), fail={'judge': IntentFailure()})
    assert stream() == [('error', {'message': '요청 분류에 실패했습니다.'})]


def test_stream_shows_the_provider_failure_message(monkeypatch):
    fake_agents(monkeypatch, plan('story_context'), fail={'judge': IntentFailure('AI 제공사 크레딧이 부족해 요청을 처리하지 못했습니다.')})
    assert stream() == [('error', {'message': 'AI 제공사 크레딧이 부족해 요청을 처리하지 못했습니다.'})]


def chat(thread, scope='user:1/work:1', **body):
    return run(conversation={'threadId': thread, 'scope': scope}, **body)


def test_follow_up_turn_gets_previous_requests_and_qa_history(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('story_context'))
    chat(thread, request='카이의 목표는?', inputs={'story_context': QA})
    chat(thread, request='그 목표가 바뀐 이유는?', inputs={'story_context': QA})
    route, qa = [c for c in calls if c[0] == 'judge'], [c for c in calls if c[0] == 'story_context']
    assert route[0][1][3] == [] and route[1][1][3] == [{'request': '카이의 목표는?', 'reply': '종합 답변', 'features': ['story_context']}]
    assert qa[0][1][0].history == []
    assert [(t.question, t.answer) for t in qa[1][1][0].history] == [(QA['question'], '밤에 닫는다')]


def test_the_guard_history_is_the_last_three_turns_with_a_short_reply_and_the_features_run():
    turns = [{'request': f'요청{i}', 'reply': {'message': '가' * 400, 'steps': [{'feature': 'web_research'}, {'feature': 'research'}, {'feature': 'content_action'}, {'feature': 'rating'}]}}
             for i in range(4)] + [{'request': '답 없음'}]
    sent = tools.guard_history({'turns': turns})
    assert [t['request'] for t in sent] == ['요청2', '요청3', '답 없음']
    assert sent[0] == {'request': '요청2', 'reply': '가' * 300, 'features': ['research', 'rating']}  # 옛 기능 키는 지금 키로, 중복·Content 쓰기 단계 없이
    assert sent[-1] == {'request': '답 없음', 'reply': '', 'features': []}
    assert tools.guard_history({'turns': turns, 'replaceHistory': True}) == []  # 메시지 수정 턴은 이전 턴을 보내지 않는다


def test_the_guard_history_leaves_out_the_turns_the_guard_rejected_and_keeps_the_others():
    turns = [{'request': '요청0', 'reply': {'status': 'completed'}},
             {'request': '내 이메일은 kim@example.com 이야', 'reply': {'status': 'rejected', 'message': '개인정보는 알려 드릴 수 없어요.'}},
             {'request': '요청2', 'reply': {'status': 'clarify', 'message': '어느 회차인가요?'}},
             {'request': '요청3', 'reply': {'status': 'completed'}}]
    sent = tools.guard_history({'turns': turns})
    assert [t['request'] for t in sent] == ['요청0', '요청2', '요청3']  # 거절 턴은 빼고 남은 턴의 최근 3턴이다. 되물음(clarify) 턴은 그대로 둔다


def test_each_turn_starts_without_previous_turn_results(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    assert chat(thread).status == 'waiting'
    second = chat(thread, inputs={'story_context': QA})  # 대기 중이어도 새 요청은 새 턴으로 시작한다.
    assert (second.status, second.missingInputs, second.message) == ('completed', [], '종합 답변')


def test_conversation_of_another_scope_is_refused(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('story_context'))
    chat(thread, inputs={'story_context': QA})
    with pytest.raises(service.ConversationMismatch):
        chat(thread, scope='user:2/work:1', inputs={'story_context': QA})
    assert len([c for c in calls if c[0] == 'judge']) == 1


def test_requests_without_conversation_share_no_history(monkeypatch):
    calls = fake_agents(monkeypatch, plan('story_context'))
    run('첫 질문', inputs={'story_context': QA})
    run('둘째 질문', inputs={'story_context': QA})
    assert [c[1][3] for c in calls if c[0] == 'judge'] == [[], []]


def resume(thread, approved=True, inputs=None, scope='user:1/work:1'):
    return chat(thread, scope=scope, request=None, resume={'approved': approved, 'inputs': inputs or {}})


def test_missing_input_in_conversation_waits_inside_the_tool_after_the_finished_steps(monkeypatch):
    calls = fake_agents(monkeypatch, plan('story_context', 'research'))
    result = chat(str(uuid4()), inputs={'story_context': QA})
    assert (result.status, result.missingInputs) == ('waiting', ['research'])
    assert [(s.feature, s.status) for s in result.steps] == [('story_context', 'completed'), ('research', 'not_started')]
    assert names(calls) == ['judge', 'story_context']


def test_resume_with_inputs_runs_saved_plan_without_routing_again(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('story_context', 'research'))
    chat(thread, inputs={'story_context': QA})
    result = resume(thread, inputs={'research': WEB})
    assert result.status == 'completed' and [s.status for s in result.steps] == ['completed', 'completed']
    assert names(calls) == ['judge', 'story_context', 'research']


def test_resume_still_missing_waits_again(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context', 'research'))
    chat(thread)
    again = resume(thread, inputs={'story_context': QA})
    assert (again.status, again.missingInputs) == ('waiting', ['research'])
    assert resume(thread, inputs={'research': WEB}).status == 'completed'


def test_rejected_resume_cancels_without_running(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('research'))
    chat(thread)
    assert resume(thread, approved=False).status == 'cancelled'
    assert names(calls) == ['judge']
    with pytest.raises(service.NothingToResume):
        resume(thread)


def test_resume_needs_a_waiting_run_of_the_same_scope(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('research'))
    with pytest.raises(service.NothingToResume):
        resume(thread)
    chat(thread)
    with pytest.raises(service.ConversationMismatch):
        resume(thread, scope='user:2/work:1', inputs={'research': WEB})


def test_conversation_without_configured_store_is_unavailable(monkeypatch):
    monkeypatch.setattr(service, 'CHAT', None)
    calls = fake_agents(monkeypatch, plan('story_context'))
    with pytest.raises(service.ConversationUnavailable):
        chat(str(uuid4()), inputs={'story_context': QA})
    assert calls == []


def test_stream_reports_waiting_then_resume_streams_steps(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('research'))
    conversation = {'threadId': thread, 'scope': 'user:1/work:1'}
    first = stream(conversation=conversation)
    assert [name for name, _ in first] == ['plan', 'waiting', 'done']
    assert first[1][1]['missingInputs'] == ['research'] and first[-1][1]['status'] == 'waiting'
    second = stream(request=None, conversation=conversation, resume={'approved': True, 'inputs': {'research': WEB}})
    assert [name for name, _ in second] == ['started', 'step', 'done']
    assert second[-1][1]['status'] == 'completed'


def test_run_id_is_the_trace_of_the_decision_main_agent_and_steps(monkeypatch, spans):
    fake_agents(monkeypatch, plan('story_context', 'research'))
    result = run(inputs={'story_context': QA, 'research': WEB})
    found = {s.name: s for s in spans()}
    assert {'orchestration', 'decision_guard', 'main_agent', 'step.story_context', 'step.research'} <= set(found)
    root = found['orchestration']
    assert result.runId == format(root.context.trace_id, '032x')
    assert all(found[n].parent.span_id == root.context.span_id
               for n in ('decision_guard', 'main_agent', 'step.story_context', 'step.research'))
    assert json.loads(found['decision_guard'].attributes['langfuse.observation.input']) == {'request': '요청'}  # 요청 루트에는 본문을 남기지 않는다
    assert len([s for s in spans() if s.name == 'main_agent']) == 3  # 도구 두 번 + 종합


def test_failed_step_is_traced_as_error(monkeypatch, spans):
    fake_agents(monkeypatch, plan('research'), fail={'research': ResearchFailure(503, '웹 검색에 실패했습니다.')})
    run(inputs={'research': WEB})
    step = next(s for s in spans() if s.name == 'step.research')
    assert step.attributes['langfuse.observation.level'] == 'ERROR'
    assert step.attributes['langfuse.observation.status_message'] == '웹 검색에 실패했습니다.'


def test_resumed_steps_join_the_trace_of_the_waiting_turn(monkeypatch, spans):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('research'))
    waiting = chat(thread)
    done = resume(thread, inputs={'research': WEB})
    step = next(s for s in spans() if s.name == 'step.research')
    assert done.runId == waiting.runId == format(step.context.trace_id, '032x')


def linked_world(monkeypatch, calls, read=WORLD, fail=None, manuscripts=()):
    """Q&A가 읽을 연결 세계관·발행 원고 대역. 읽기도 'mcp'로 calls에 남긴다. 설정이 있으면 Q&A가 E5 순서를 쓰므로(DEC-63) 끝까지 도는 테스트는 `fake_encoder`도 받는다."""
    def call(tool, args):
        calls.append(('mcp', (tool, args), {}))
        if fail:
            raise fail
        if tool == 'work_manuscript_read':
            return list(manuscripts)
        return {'world_studio_list': [{'worldId': 'w', 'linkedWorkId': TARGET['workId']}], 'world_studio_read': read}[tool]
    monkeypatch.setattr(tools.content_mcp, 'call', call)


def test_scope_lets_qa_retrieve_manuscript_and_read_world_settings(monkeypatch, fake_encoder):
    fake_encoder()
    from app.retrieval.models import RetrievalResult
    from app.story_qa.models import Excerpt

    calls = fake_agents(monkeypatch, plan('story_context'))
    linked_world(monkeypatch, calls)

    def retrieve(scope, question):
        calls.append(('retrieval', (scope, question), {}))
        return RetrievalResult(status='found', gaps=[], steps=[], excerpts=[
            Excerpt(id='2:0', episode=2, quote='길드는 밤에 문을 닫는다.'),
            Excerpt(id='later', episode=9, quote='9화에만 있는 배신'),
            Excerpt(id='set', episode=2, quote='설정 문장', kind='setting')],
            coverage={'expected': [{'number': 2, 'versionId': 'r4'}, {'number': 9, 'versionId': 'later'}],
                      'withVerifiedExcerpt': [], 'withoutVerifiedExcerpt': []})

    monkeypatch.setattr('app.retrieval.service.retrieve', retrieve)
    result = run('길드 규칙은?', scope=SCOPE, target=TARGET)
    assert result.status == 'completed'
    assert [(c[1][0].scopeToken, c[1][1]) for c in calls if c[0] == 'retrieval'] == [('signed.token', '길드 규칙은?')]
    assert ('mcp', ('work_manuscript_read', {'id': 'work', 'episode': 3}), {}) not in calls
    assert ('mcp', ('world_studio_read', {'id': 'w', 'episode': '3'}), {}) in calls
    asked = calls[-1][1][0]
    assert asked.question == '길드 규칙은?'
    assert any(e.kind == 'manuscript' and '밤에 문을 닫는다' in e.quote for e in asked.excerpts)
    assert any(e.id == 'card:k' and e.kind == 'setting' for e in asked.excerpts)
    assert all('배신' not in e.quote and '설정 문장' not in e.quote for e in asked.excerpts)
    assert result.steps[0].result.coverage is None


def test_qa_reads_the_world_at_the_basis_episode_not_the_open_draft(monkeypatch, fake_encoder):
    fake_encoder()
    calls = fake_agents(monkeypatch, plan('story_context'))
    linked_world(monkeypatch, calls)
    run('길드 규칙은?', scope=SCOPE, target={**TARGET, 'episode': 5, 'baseEpisode': 2})
    assert ('mcp', ('world_studio_read', {'id': 'w', 'episode': '2'}), {}) in calls


def test_world_evidence_alone_is_enough_to_answer(monkeypatch, fake_encoder):
    fake_encoder()
    calls = fake_agents(monkeypatch, plan('story_context'))
    linked_world(monkeypatch, calls)
    result = run('카엘은 누구?', scope=SCOPE, target=TARGET)
    assert 'retrieval' in names(calls)
    assert [e.id for e in calls[-1][1][0].excerpts] == ['card:k']
    assert result.steps[0].result.gaps == [tools.NO_PUBLISHED]


def test_insufficient_evidence_answers_with_gaps_without_model(monkeypatch):
    calls = fake_agents(monkeypatch, plan('story_context'))
    result = run('길드 규칙은?', scope=SCOPE, target=TARGET)
    assert 'story_context' not in names(calls) and 'retrieval' in names(calls)
    qa = result.steps[0].result
    assert (result.status, qa.claims, qa.gaps) == ('completed', [], [tools.NO_PUBLISHED, story_qa.NO_WORLD])


def test_qa_excerpts_keep_the_first_eight_manuscript_excerpts_and_the_given_settings_order_up_to_the_cap():
    # 설정 순서는 novelbrain.context(rank_settings=True)의 E5 순위다. 여기서 다시 줄 세우지 않는다.
    passages = [{'ref': f'manuscript:{i}', 'title': f'{i}화', 'text': f'원고 {i}', 'episode': 1} for i in range(10)]
    settings = [{'ref': f'card:{i}', 'title': str(i), 'text': f'설정 {i}', 'type': 'location'} for i in range(19, -1, -1)]
    settings.insert(1, {'ref': 'relation:r', 'title': '카엘 → 리라', 'text': '동료', 'type': 'relation'})
    settings.insert(2, {'ref': 'card:blank', 'title': '빈 카드', 'text': ' ', 'type': 'location'})
    found = tools._qa_excerpts(settings, passages, 3)
    assert [item.id for item in found] == [f'manuscript:{i}' for i in range(8)] + ['card:19', 'relation:r'] + [f'card:{i}' for i in range(18, 12, -1)]
    assert [item.kind for item in found[8:10]] == ['setting', 'relationship'] and {item.episode for item in found[8:]} == {3}


def test_qa_fills_the_settings_after_the_manuscript_excerpts_in_e5_order(monkeypatch, fake_encoder):
    # 질문과 겹치는 낱말이 없어도 E5가 가장 가깝다고 본 설정이 발췌 상한(16건) 안에서 원고 바로 뒤에 든다(DEC-63).
    from app.retrieval.models import RetrievalResult
    from app.story_qa.models import Excerpt

    fake_encoder(lambda text: [1.0, 0.0] if text.startswith('query:') or 'MATCH' in text else [0.0, 1.0])
    pads = [{'id': f'pad{i}', 'title': f'배경{i}', 'body': f'무관한 설정 {i}', 'cardType': 'location', 'lifecycle': 'active'} for i in range(20)]
    hit = {'id': 'hit', 'title': '문지기', 'body': 'MATCH 성문을 지킨다.', 'cardType': 'location', 'lifecycle': 'active'}
    calls = fake_agents(monkeypatch, plan('story_context'))
    linked_world(monkeypatch, calls, read={'worldId': 'w', 'relationships': [], 'cards': [*pads, hit]})
    monkeypatch.setattr('app.retrieval.service.retrieve', lambda scope, question: RetrievalResult(
        status='found', gaps=[], steps=[], excerpts=[Excerpt(id='2:0', episode=2, quote='길드는 밤에 문을 닫는다.')],
        coverage={'expected': [{'number': 2, 'versionId': 'r4'}], 'withVerifiedExcerpt': [], 'withoutVerifiedExcerpt': []}))
    run('그 사람 얘기', scope=SCOPE, target=TARGET)
    ids = [e.id for e in calls[-1][1][0].excerpts]
    assert ids[:3] == ['manuscript:2:0', 'card:hit', 'card:pad0'] and len(ids) == 16


@pytest.mark.parametrize(('error', 'message'), [
    (RuntimeError('model failure'), '로컬 원고 임베딩을 실행할 수 없습니다.'),
    (ValueError('input limit'), '원고 임베딩 입력 한도 초과'),
])
def test_qa_encoder_failure_is_a_failed_step_without_asking_the_answer_model(monkeypatch, fake_encoder, error, message):
    encoder = fake_encoder()
    monkeypatch.setattr(encoder, 'encode', lambda texts: (_ for _ in ()).throw(error))
    calls = fake_agents(monkeypatch, plan('story_context'))
    linked_world(monkeypatch, calls)
    result = run('카엘은 누구?', scope=SCOPE, target=TARGET)
    assert (result.status, result.steps[0].status, result.steps[0].error) == ('failed', 'failed', message)
    assert 'story_context' not in names(calls)


def test_qa_uses_only_manuscript_excerpts_from_novelbrain_so_worldstudio_stays_the_one_settings_source(monkeypatch, fake_encoder):
    fake_encoder()
    from app.retrieval.models import RetrievalResult
    from app.story_qa.models import Excerpt

    calls = fake_agents(monkeypatch, plan('story_context'))
    linked_world(monkeypatch, calls)
    monkeypatch.setattr('app.retrieval.service.retrieve', lambda scope, question: RetrievalResult(
        status='found', gaps=[], steps=[], excerpts=[Excerpt(id='2:0', episode=2, quote='길드는 밤에 문을 닫는다.'),
                                                     Excerpt(id='card', episode=2, quote='세계관 문장', kind='setting')],
        coverage={'expected': [{'number': 2, 'versionId': 'r4'}], 'withVerifiedExcerpt': [], 'withoutVerifiedExcerpt': []}))
    run('길드 규칙은?', scope=SCOPE, target=TARGET)
    assert ('mcp', ('work_manuscript_read', {'id': 'work', 'episode': 3}), {}) not in calls
    assert [e.id for e in calls[-1][1][0].excerpts] == ['manuscript:2:0', 'card:k']


def test_manuscript_read_failure_fails_the_qa_step_instead_of_answering_from_the_world(monkeypatch):
    calls = fake_agents(monkeypatch, plan('story_context'))
    linked_world(monkeypatch, calls, fail=ContentMcpFailure(403, '이 작품을 볼 수 없어요.'))
    result = run('카엘은 누구?', scope=SCOPE, target=TARGET)
    assert [(s.status, s.error) for s in result.steps] == [('failed', '이 작품을 볼 수 없어요.')]
    assert 'retrieval' not in names(calls) and 'story_context' not in names(calls)


def test_world_read_failure_fails_the_qa_step(monkeypatch):
    calls = fake_agents(monkeypatch, plan('story_context'))
    linked_world(monkeypatch, calls, fail=ContentMcpFailure(503, 'Content MCP를 호출할 수 없습니다.'))
    result = run(scope=SCOPE, target=TARGET)
    assert [(s.status, s.error) for s in result.steps] == [('failed', 'Content MCP를 호출할 수 없습니다.')]
    assert 'story_context' not in names(calls)


def test_qa_without_a_scope_answers_from_the_world_settings_instead_of_waiting(monkeypatch, fake_encoder):
    fake_encoder()
    # 발행 회차가 없으면 Content가 조회 토큰을 주지 않는다(#729): 원고 검색 없이 설정·관계로 답하고 그 사실을 gap으로 알린다
    calls = fake_agents(monkeypatch, plan('story_context'))
    linked_world(monkeypatch, calls)
    result = run('길드 규칙은?', target=TARGET)
    assert (result.status, result.missingInputs) == ('completed', []) and 'retrieval' not in names(calls)
    asked = calls[-1][1][0]
    assert [(e.id, e.kind) for e in asked.excerpts] == [('card:k', 'setting')]
    assert result.steps[0].result.gaps[0] == tools.NO_PUBLISHED


def test_qa_without_target_fails_instead_of_skipping_the_world(monkeypatch):
    calls = fake_agents(monkeypatch, plan('story_context'))
    result = run(scope=SCOPE)
    assert [(s.status, s.error) for s in result.steps] == [('failed', tools.NO_QA_TARGET)]
    assert names(calls) == ['judge']


def test_retrieval_failure_fails_the_qa_step(monkeypatch):
    calls = fake_agents(monkeypatch, plan('story_context', 'research'))
    linked_world(monkeypatch, calls, fail=ContentMcpFailure(409, '공개 원고 범위가 변경됐어요.'))
    result = run(scope=SCOPE, target=TARGET, inputs={'research': WEB})
    assert [(s.status, s.error) for s in result.steps] == [('failed', '공개 원고 범위가 변경됐어요.')]
    assert 'retrieval' not in names(calls) and 'research' not in names(calls)


def test_given_excerpts_win_over_scope_and_skip_retrieval(monkeypatch):
    calls = fake_agents(monkeypatch, plan('story_context'))
    run(scope=SCOPE, inputs={'story_context': QA})
    assert names(calls) == ['judge', 'story_context']


def test_scope_does_not_satisfy_other_features(monkeypatch):
    fake_agents(monkeypatch, plan('research'))
    assert run(scope=SCOPE).missingInputs == ['research']


def test_stream_unexpected_failure_still_ends_with_error_event(monkeypatch):
    fake_agents(monkeypatch, plan('story_context'), fail={'judge': RuntimeError('원고 본문이 담긴 메시지')})
    assert stream(inputs={'story_context': QA}) == [('error', {'message': '작업을 완료할 수 없습니다.'})]


def test_resume_uses_the_fresh_scope_token_from_content(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('research', 'story_context'))  # 웹 조사 입력을 기다린 뒤 Q&A가 검색한다
    conversation = {'threadId': thread, 'scope': 'user:1/work:1'}
    run(conversation=conversation, scope={'scopeToken': 'old.token'}, target=TARGET)
    resumed = run(None, conversation=conversation, resume={
        'approved': True, 'inputs': {'research': WEB}, 'scope': {'scopeToken': 'fresh.token'}})
    assert resumed.status == 'completed'
    assert [(c[1][0].scopeToken, c[1][1]) for c in calls if c[0] == 'retrieval'] == [('fresh.token', '요청')]


TARGET = {'workId': 'work', 'episode': 3}


def writer(monkeypatch, fail=None):
    """Content MCP 초안 반영 대역. 호출마다 (작품, 회차, 결과, 그때의 사용자 토큰)을 남긴다."""
    applied = []

    def apply_writing(work_id, number, result, *, expected_revision=None):
        applied.append((work_id, number, result, tools.content_mcp.AUTHORIZATION.get()))
        if fail:
            raise fail
        return {'episode': number, 'revision': 8}

    monkeypatch.setattr(tools.content_mcp, 'apply_writing', apply_writing)
    return applied


def write_turn(thread, authorization='Bearer user', **body):
    data = OrchestrationRequest(conversation={'threadId': thread, 'scope': 'user:1/work:1'}, **body)
    return asyncio.run(service.run(data, authorization))


def test_review_checks_the_target_draft_with_the_chosen_check_and_writes_nothing(monkeypatch):
    calls = fake_agents(monkeypatch, plan('manuscript_review'))
    applied = writer(monkeypatch)
    result = write_turn(str(uuid4()), request='맞춤법 봐줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    assert result.status == 'completed' and result.awaitingApproval is None
    [(_, (data,), _)] = [c for c in calls if c[0] == 'manuscript_review']
    assert (data.workId, data.episode, data.check) == ('work', 3, 'mechanical')
    found = result.steps[0].result.findings[0]
    assert (found.quote, found.start, found.end, found.status) == ('웃엇다', 3, 6, 'confirmed')
    assert applied == []  # 검수는 제안이라 승인·반영을 묻지 않는다


def test_review_without_a_target_fails_the_step_without_a_model_call(monkeypatch):
    calls = fake_agents(monkeypatch, plan('manuscript_review'))
    result = run('검수해줘', inputs={'manuscript_review': REVIEW})
    assert result.status == 'failed' and result.steps[0].error == tools.NO_REVIEW_TARGET
    assert names(calls) == ['judge']


def test_rating_rates_the_target_draft_without_inputs_or_approval(monkeypatch):
    calls = fake_agents(monkeypatch, plan('rating'))
    applied = writer(monkeypatch)
    # 대화 안이어도 단계 입력을 묻지 않는다. 판별 대상은 Content가 확인한 반영 대상 회차다.
    result = write_turn(str(uuid4()), request='이 회차 19세 이용가인지 봐줘', target=TARGET)
    assert result.status == 'completed' and result.awaitingApproval is None and result.missingInputs == []
    [(_, (data,), _)] = [c for c in calls if c[0] == 'rating']
    assert (data.workId, data.episodes) == ('work', [3])
    assert (result.steps[0].feature, result.steps[0].result.verdict) == ('rating', 'general')
    assert applied == []  # 판정은 제안이라 승인·반영을 묻지 않는다


def test_rating_failure_fails_only_the_step(monkeypatch):
    fake_agents(monkeypatch, plan('rating'), fail={'rating': RatingFailure(503, '심의 판별 모델 호출에 실패했습니다.')})
    result = run('19세 이용가인지 봐줘', target=TARGET)
    assert result.status == 'failed'
    assert (result.steps[0].status, result.steps[0].error) == ('failed', '심의 판별 모델 호출에 실패했습니다.')


def test_rating_without_a_target_fails_the_step_without_a_model_call(monkeypatch):
    calls = fake_agents(monkeypatch, plan('rating'))
    result = run('19세 이용가인지 봐줘')
    assert result.status == 'failed' and result.steps[0].error == tools.NO_RATING_TARGET
    assert names(calls) == ['judge']


def test_review_waits_for_the_check_kind_in_conversation(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('manuscript_review'))
    waiting = write_turn(thread, request='검수해줘', target=TARGET)
    assert (waiting.status, waiting.missingInputs) == ('waiting', ['manuscript_review'])
    done = write_turn(thread, resume={'approved': True, 'inputs': {'manuscript_review': {'check': 'semantic'}}})
    assert done.status == 'completed' and done.steps[0].result.check == 'semantic'
    assert names(calls) == ['judge', 'manuscript_review']


@pytest.mark.parametrize('check', ['semantic', 'both'])
def test_review_uses_the_check_kind_the_router_found_without_asking(monkeypatch, check):
    calls = fake_agents(monkeypatch, plan(Step('manuscript_review', check=check)))
    result = write_turn(str(uuid4()), request='설정이랑 맞춤법 다 봐줘', target=TARGET)
    assert result.status == 'completed' and result.missingInputs == []
    [(_, (data,), _)] = [c for c in calls if c[0] == 'manuscript_review']
    assert data.check == check


def test_author_chosen_check_kind_wins_over_the_router(monkeypatch):
    calls = fake_agents(monkeypatch, plan(Step('manuscript_review', check='semantic')))
    write_turn(str(uuid4()), request='검수해줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    [(_, (data,), _)] = [c for c in calls if c[0] == 'manuscript_review']
    assert data.check == 'mechanical'


def world_writer(monkeypatch, fail=None):
    """Content MCP 세계관 초안 반영 대역. 호출마다 (세계관, revision, 수정안, 그때의 사용자 토큰)을 남긴다."""
    applied = []

    def apply_world(world_id, revision, fixes):
        applied.append((world_id, revision, fixes, tools.content_mcp.AUTHORIZATION.get()))
        if fail:
            raise fail
        return {'worldId': world_id, 'revision': revision + 1}

    monkeypatch.setattr(tools.content_mcp, 'apply_world', apply_world)
    return applied


def test_world_check_reads_the_linked_world_of_the_target_work_and_shows_findings_without_approval(monkeypatch):
    calls = fake_agents(monkeypatch, plan(Step('world', task='check')))
    applied, written = writer(monkeypatch), world_writer(monkeypatch)
    result = write_turn(str(uuid4()), request='설정에 오류 없는지 봐줘', target=TARGET)
    # 단계 입력이 없어 대화에서도 되묻지 않고, 지적은 제안이라 승인·반영 단계도 없다.
    assert (result.status, result.awaitingApproval, result.missingInputs) == ('completed', None, [])
    assert names(calls) == ['judge', 'world_review_read', 'world_review']
    assert calls[1][1][0] == 'work' and calls[2][1] == (WORLD_REVIEW_REQUEST,)
    [step] = result.steps
    found = step.result.findings[0]
    assert (step.feature, step.task, step.status, found.cardIds, found.kind, found.fix.target) == ('world', 'check', 'completed', ['k'], 'doc_role', 'soul')
    assert step.result.reviewedCards == 1 and applied == [] and written == []


def test_world_operation_skips_classification_and_runs_without_a_conversation(monkeypatch):
    calls = fake_agents(monkeypatch, plan('world'))
    result = run('설정집 검토', operation='world', target=TARGET)
    assert calls[0][1] == ('설정집 검토', 'world', [], [])  # operation 경로(가드레일만)로 확정한다
    assert (result.status, result.steps[0].status) == ('completed', 'completed')


def test_world_check_step_runs_the_same_service_function_as_the_internal_route(monkeypatch):
    fake_agents(monkeypatch, plan(Step('world', task='check')))
    real_world(monkeypatch, 'linked_request', 'linked_world', 'review')
    read, sent = [], []

    def content(tool, arguments):
        read.append((tool, arguments, tools.content_mcp.AUTHORIZATION.get()))
        return [{'worldId': 'w', 'linkedWorkId': 'work'}] if tool == 'world_studio_list' else WORLD_READ

    def model(data):
        sent.append(data)
        found = WorldFinding(cardIds=['k'], kind='other', message='목표 문서가 비어 있어요.', fix=None)
        return WorldReviewResult(findings=[found]), {'model': 'm', 'providerResponseId': 'r', 'usage': None}

    monkeypatch.setattr(tools.content_mcp, 'call', content)
    monkeypatch.setattr(tools.world_review.agent, 'review', model)

    result = write_turn(str(uuid4()), request='설정 검토', target=TARGET)

    assert result.status == 'completed' and result.steps[0].result.findings[0].message == '목표 문서가 비어 있어요.'
    seen = [(tool, arguments) for tool, arguments, _ in read]
    assert ('world_studio_read', {'id': 'w', 'episode': '3'}) in seen and not any(tool == 'work_manuscript_read' for tool, _ in seen)
    assert {token for *_, token in read} == {'Bearer user'}  # 작가 권한으로 읽는다
    assert [c.id for c in sent[0].cards] == ['k'] and result.steps[0].result.reviewedCards == 1


@pytest.mark.parametrize('task', ['check', 'impact'])
def test_world_read_tasks_use_the_forks_inherited_cards(monkeypatch, task):
    fake_agents(monkeypatch, plan(Step('world', task=task)))
    real_world(monkeypatch, 'linked_request', task if task == 'impact' else 'review')
    inherited = {'workId': 'work', 'worldId': 'origin', 'upto': 3, 'relationshipStatus': 'current', 'relationshipVersion': 0,
                 'cards': [{**WORLD_READ['cards'][0], 'semanticMetadata': {'revealFromEpisode': 1}}], 'relationships': []}
    context = {'title': '달빛', 'summary': '', 'basisEpisode': 3, 'character': '', 'settings': [], 'draft': '', 'selection': {}, 'episodes': []}
    reads, sent = [], []

    def content(tool, arguments):
        reads.append((tool, arguments, tools.content_mcp.AUTHORIZATION.get()))
        return {'world_studio_list': [], 'work_inherited_world': inherited, 'work_context_read': context, 'story_plan_list': []}[tool]

    def review(data):
        sent.append(data)
        return WorldReviewResult(findings=[]), {'model': 'm'}

    def impact(request, data, manuscript, plans):
        sent.append(data)
        return ImpactResult(affected=[], conflicts=[], gaps=[]), {'model': 'm'}

    monkeypatch.setattr(tools.content_mcp, 'call', content)
    monkeypatch.setattr(tools.world_review.agent, 'review', review)
    monkeypatch.setattr(tools.world_review.agent, 'impact', impact)

    result = write_turn(str(uuid4()), request='설정을 살펴봐줘', target=TARGET)

    assert (result.status, result.steps[0].task, result.steps[0].status) == ('completed', task, 'completed')
    assert [(c.id, c.body, c.characterDocs) for c in sent[0].cards] == [('k', '북문을 지키는 기사', None)]
    assert ('work_inherited_world', {'id': 'work', 'upto': '3'}, 'Bearer user') in reads
    assert all(tool != 'world_studio_read' and token == 'Bearer user' for tool, _, token in reads)


@pytest.mark.parametrize('task', ['check', 'enrich', 'impact'])
def test_world_without_a_target_fails_the_step_without_reading_the_world(monkeypatch, task):
    calls = fake_agents(monkeypatch, plan(Step('world', task=task)))
    result = run('설정 검토해줘')
    assert result.status == 'failed' and (result.steps[0].task, result.steps[0].error) == (task, tools.NO_WORLD_TARGET)
    assert names(calls) == ['judge']


@pytest.mark.parametrize('task, where, failure', [
    ('check', 'world_review_read', ContentMcpFailure(404, '세계관을 찾을 수 없어요.')),
    ('check', 'world_review', WorldReviewFailure(502, '설정집 검토 모델 응답을 확인할 수 없습니다.')),
    ('enrich', 'world_enrich', WorldReviewFailure(502, '설정 보강 모델 응답의 카드·수정안을 확인할 수 없습니다.')),
    ('impact', 'mcp', ContentMcpFailure(422, '문맥 한도를 넘어요. 회차 또는 인물 범위를 좁혀 주세요.')),
    ('impact', 'world_impact', WorldReviewFailure(502, '설정 영향 분석 모델 응답의 참조를 확인할 수 없습니다.')),
])
def test_world_failure_fails_the_step_with_its_message_and_starts_no_new_step(monkeypatch, task, where, failure):
    fake_agents(monkeypatch, plan(Step('world', task=task), 'research'), fail={where: failure})
    result = run(target=TARGET, inputs={'research': WEB})
    assert result.status == 'failed'
    assert [(s.status, s.error) for s in result.steps] == [('failed', str(failure))]


NO_WORLD_FAILS = [
    (Step('world', task='check'), 'world_review_read', WorldReviewFailure(409, world_review.NO_LINKED_WORLD), '세계관'),
    (Step('world', task='enrich'), 'world_read', WorldReviewFailure(409, world_review.NO_LINKED_WORLD), '세계관'),
    (Step('world', task='impact'), 'world_review_read', WorldReviewFailure(409, world_review.NO_LINKED_WORLD), '세계관'),
    (Step('manuscript_review', check='semantic'), 'manuscript_review', ReviewFailure(409, manuscript_review.NO_LINKED_WORLD), '설정 검수'),
    ('character_simulation', 'sim_plan', SimulationFailure(409, simulation.NO_LINKED_WORLD), '인물 시뮬레이션'),
]
EXTRACT = {'label': '원고에서 세계관 추출하기', 'form': 'world'}
LINK = {'label': '내 세계관 연결하기', 'form': 'world'}


def no_world_choices(result):
    return [{'label': c.label, 'form': c.form} for c in result.choices]


def no_world_list(monkeypatch, listed):
    """세계관 목록 조회만 바꾼다(listed가 예외면 던진다). 다른 조회는 fake_agents 대역을 그대로 쓴다."""
    real = tools.content_mcp.call

    def call(tool, args):
        if tool != 'world_studio_list':
            return real(tool, args)
        if isinstance(listed, Exception):
            raise listed
        return listed

    monkeypatch.setattr(tools.content_mcp, 'call', call)


@pytest.mark.parametrize('step, where, failure, name', NO_WORLD_FAILS)
def test_a_task_that_needs_a_world_fails_with_the_guidance_and_choices_to_the_world_tab(monkeypatch, step, where, failure, name):
    # 턴을 멈추는 되묻기가 아니라 실패 단계다: 메인 에이전트가 다른 결과와 함께 답하고, 선택지만 응답에 덧붙는다(#910 리뷰)
    fake_agents(monkeypatch, plan(step, 'research'), fail={where: failure})
    result = run('요청', target=TARGET, inputs={'research': WEB})
    message = f'이 작품에 연결된 세계관이 없어 {name} 기능을 쓸 수 없어요. 원고로 세계관을 만들거나 내 세계관을 연결해 주세요.'
    assert (result.status, [(s.status, s.error) for s in result.steps]) == ('failed', [('failed', message)])
    assert no_world_choices(result) == [EXTRACT]  # 연결할 수 있는 내 세계관이 없다
    assert all(len(c.label) <= 20 for c in result.choices)


def test_other_results_of_the_turn_are_kept_next_to_the_no_world_guidance(monkeypatch):
    fake_agents(monkeypatch, plan(['story_context', Step('world', task='check')]),
                fail={'world_review_read': WorldReviewFailure(409, world_review.NO_LINKED_WORLD)})
    result = run('관계 알려주고 설정 검토해줘', target=TARGET, inputs={'story_context': QA})
    assert sorted((s.feature, s.status) for s in result.steps) == [('story_context', 'completed'), ('world', 'failed')]
    assert result.message == '종합 답변' and no_world_choices(result) == [EXTRACT]


def test_two_world_tasks_in_one_batch_without_a_world_show_the_choices_once(monkeypatch):
    fake_agents(monkeypatch, plan([Step('world', task='check'), Step('manuscript_review', check='semantic')]),
                fail={'world_review_read': WorldReviewFailure(409, world_review.NO_LINKED_WORLD),
                      'manuscript_review': ReviewFailure(409, manuscript_review.NO_LINKED_WORLD)})
    result = run('설정 검토하고 설정 검수해줘', target=TARGET)
    assert [s.status for s in result.steps] == ['failed', 'failed'] and no_world_choices(result) == [EXTRACT]


def test_a_fork_that_inherits_the_original_world_gets_no_guidance(monkeypatch):
    # World는 연결만 보고 409를 내므로 Fork 상속 세계관이 있으면 추출·연결로 보내지 않는다(Content가 Fork 상속 회차 추출을 거절한다)
    fake_agents(monkeypatch, plan(Step('world', task='check')), fail={'world_review_read': WorldReviewFailure(409, world_review.NO_LINKED_WORLD)})
    monkeypatch.setattr(tools.content_mcp, 'inherited_world', lambda work, episode: {'worldId': 'origin'})
    result = run('설정 검토해줘', target=TARGET)
    assert ([(s.status, s.error) for s in result.steps], result.choices) == ([('failed', world_review.NO_LINKED_WORLD)], [])


def test_the_link_choice_shows_only_when_the_author_has_a_world_linked_to_no_work(monkeypatch):
    fake_agents(monkeypatch, plan('character_simulation'), fail={'sim_plan': SimulationFailure(409, simulation.NO_LINKED_WORLD)})
    no_world_list(monkeypatch, [{'worldId': 'w1', 'linkedWorkId': 'other'}, {'worldId': 'w2', 'linkedWorkId': None}])
    assert no_world_choices(run(REQUEST, target=TARGET)) == [EXTRACT, LINK]
    no_world_list(monkeypatch, [{'worldId': 'w1', 'linkedWorkId': 'other'}])
    assert no_world_choices(run(REQUEST, target=TARGET)) == [EXTRACT]


def test_a_failing_world_list_still_offers_both_choices(monkeypatch):
    fake_agents(monkeypatch, plan('world'), fail={'world_review_read': WorldReviewFailure(409, world_review.NO_LINKED_WORLD)})
    no_world_list(monkeypatch, ContentMcpFailure(502, 'Content MCP 결과를 확인할 수 없습니다.'))
    result = run('설정 검토해줘', target=TARGET)
    assert (result.status, no_world_choices(result)) == ('failed', [EXTRACT, LINK])


def test_other_conflicts_and_failures_of_a_world_task_stay_failed_steps(monkeypatch):
    fake_agents(monkeypatch, plan('world'), fail={'world_review_read': WorldReviewFailure(409, '다른 충돌이에요.')})
    result = run('설정 검토해줘', target=TARGET)
    assert (result.status, [(s.status, s.error) for s in result.steps], result.choices) == ('failed', [('failed', '다른 충돌이에요.')], [])


def test_the_no_world_guidance_has_no_retry_mark_and_shows_every_time(monkeypatch):
    thread = str(uuid4())
    for _ in range(2):  # 대화에서 한 번만 보이는 상태는 없다
        fake_agents(monkeypatch, plan('world'), fail={'world_review_read': WorldReviewFailure(409, world_review.NO_LINKED_WORLD)})
        result = write_turn(thread, request='설정 검토해줘', target=TARGET)
        assert (result.status, no_world_choices(result)) == ('failed', [EXTRACT])
        assert 'retry' not in result.steps[0].model_dump()  # 다시 시도할 실패가 아니다(DEC-61)


def test_world_runs_in_plan_order_and_never_asks_for_an_input(monkeypatch):
    calls = fake_agents(monkeypatch, plan('world', 'story_context'))
    result = run(target=TARGET, inputs={'story_context': QA})
    assert result.status == 'completed' and names(calls) == ['judge', 'world_review_read', 'world_review', 'story_context']
    calls = fake_agents(monkeypatch, plan('world', 'research'))
    result = run(target=TARGET)
    assert (result.status, result.missingInputs) == ('needs_input', ['research'])
    assert names(calls) == ['judge', 'world_review_read', 'world_review']


def test_stream_reports_the_world_step_with_its_task(monkeypatch):
    fake_agents(monkeypatch, plan(Step('world', task='impact')))
    events = stream('설정 영향', target=TARGET)
    assert [(name, data.get('feature')) for name, data in events] == [('plan', None), ('started', 'world'), ('step', 'world'), ('done', None)]
    assert events[2][1]['task'] == 'impact' and events[2][1]['result']['affected'][0]['ref'] == 'k' and events[-1][1]['status'] == 'completed'


# World impact: 설정집 + Content가 허용한 원고 문맥 + 계획된 장면을 읽어 분석한다. 읽기만 하고 승인·반영이 없다.

def test_world_impact_reads_the_allowed_context_and_plans_with_the_authors_token_and_asks_no_approval(monkeypatch):
    calls = fake_agents(monkeypatch, plan(Step('world', task='impact')))
    written = world_writer(monkeypatch)
    result = write_turn(str(uuid4()), request='카엘의 나이를 바꾸면?', target={**TARGET, 'baseEpisode': 2})
    assert (result.status, result.awaitingApproval, result.missingInputs) == ('completed', None, [])
    assert names(calls) == ['judge', 'world_review_read', 'mcp', 'mcp', 'world_impact']
    # writing의 허용 문맥과 같은 방식(근거 회차가 있으면 그 회차까지)으로 읽고, 작품 id로 계획 목록을 읽는다.
    assert [args for name, args, _ in calls if name == 'mcp'] == [
        ('work_context_read', {'id': 'work', 'episode': 2, 'query': '카엘의 나이를 바꾸면?'}), ('story_plan_list', {'workId': 'work'})]
    [(_, (asked, data, context, plans), _)] = [c for c in calls if c[0] == 'world_impact']
    assert (asked, data, context, plans) == ('카엘의 나이를 바꾸면?', WORLD_REVIEW_REQUEST, CONTEXT, WORLD_PLANS)
    [step] = result.steps
    assert (step.feature, step.task, step.status, step.approval, step.applied) == ('world', 'impact', 'completed', None, None)
    assert (step.result.affected[0].ref, step.result.conflicts, step.result.gaps) == ('k', ['3화의 나이와 충돌한다.'], ['5화 계획의 나이를 알 수 없다.'])
    assert written == []


def test_world_impact_step_runs_the_real_service_with_the_content_the_tools_read(monkeypatch):
    fake_agents(monkeypatch, plan(Step('world', task='impact')))
    real_world(monkeypatch, 'linked_request', 'linked_world', 'impact')
    read, sent = [], []
    context = {'title': '달빛', 'summary': '', 'basisEpisode': 3, 'character': '', 'settings': [], 'draft': '', 'selection': {},
               'episodes': [{'number': 2, 'title': '2화', 'excerpts': []}]}

    def content(tool, arguments):
        read.append((tool, tools.content_mcp.AUTHORIZATION.get()))
        return {'world_studio_list': [{'worldId': 'w', 'linkedWorkId': 'work'}], 'world_studio_read': WORLD_READ, 'work_context_read': context,
                'story_plan_list': WORLD_PLANS, 'work_manuscript_read': []}[tool]

    def model(request, data, manuscript, plans):
        sent.append((request, [c.id for c in data.cards], manuscript, plans))
        found = [Affected(kind='card', ref='k', title='카엘', reason='나이가 바뀐다.', certainty='confirmed'),
                 Affected(kind='episode', ref='2', title='2화', reason='나이가 나온다.', certainty='inferred'),
                 Affected(kind='scene', ref='scene-1', title='재회', reason='만남의 전제가 바뀐다.', certainty='inferred')]
        return ImpactResult(affected=found, conflicts=[], gaps=[]), {'model': 'm', 'providerResponseId': 'r', 'usage': None}

    monkeypatch.setattr(tools.content_mcp, 'call', content)
    monkeypatch.setattr(tools.world_review.agent, 'impact', model)

    result = write_turn(str(uuid4()), request='카엘의 나이를 바꾸면?', target=TARGET)

    assert result.status == 'completed'
    assert [(a.kind, a.ref) for a in result.steps[0].result.affected] == [('card', 'k'), ('episode', '2'), ('scene', 'scene-1')]
    assert sent == [('카엘의 나이를 바꾸면?', ['k'], context, WORLD_PLANS)]
    assert {token for _, token in read} == {'Bearer user'}


# World enrich: 작가가 가리킨 카드의 칸을 보강한 제안. 작가 승인 뒤에만 Content MCP로 세계관 초안에 반영한다.

def test_world_enrich_waits_for_author_approval_before_any_write(monkeypatch):
    fake_agents(monkeypatch, plan(Step('world', task='enrich')))
    written = world_writer(monkeypatch)
    result = write_turn(str(uuid4()), request='카엘의 말투를 자세히 써줘', target=TARGET)
    # 응답 모양은 Writing 승인 대기와 같아 approvalEpisode는 채팅 대상 회차를 싣는다(world 반영에는 뜻이 없고 프런트도 쓰지 않는다).
    assert (result.status, result.awaitingApproval, result.approvalEpisode) == ('waiting', 'world', 3)
    assert result.message.startswith('종합 답변') and '세계관 초안에 반영' in result.message
    [step] = result.steps
    assert (step.feature, step.task, step.status, step.approval) == ('world', 'enrich', 'completed', None)
    assert (step.result.worldId, step.result.revision, step.result.fixes[0].target, step.result.fixes[0].cardTitle) == ('w', 7, 'soul', '카엘')
    assert written == []


def test_world_enrich_step_runs_the_real_service_with_the_world_id_and_revision_it_read(monkeypatch):
    fake_agents(monkeypatch, plan(Step('world', task='enrich')))
    real_world(monkeypatch, 'linked_world', 'enrich')
    read, sent = [], []

    def content(tool, arguments):
        read.append((tool, arguments, tools.content_mcp.AUTHORIZATION.get()))
        return [{'worldId': 'w', 'linkedWorkId': 'work'}] if tool == 'world_studio_list' else {**WORLD_READ, 'draftRevision': 5}

    def model(request, data):
        sent.append((request, [c.id for c in data.cards]))
        return EnrichResult(fixes=[Fix(cardId='k', target='soul', episode=None, text='말이 짧고 낮게 깔린다.')], note='보강했어요.'), {
            'model': 'm', 'providerResponseId': 'r', 'usage': None}

    monkeypatch.setattr(tools.content_mcp, 'call', content)
    monkeypatch.setattr(tools.world_review.agent, 'enrich', model)

    result = write_turn(str(uuid4()), request='카엘의 말투를 자세히 써줘', target=TARGET)

    assert (result.status, result.awaitingApproval) == ('waiting', 'world')
    [step] = result.steps
    assert (step.result.worldId, step.result.revision, step.result.fixes[0].cardTitle) == ('w', 5, 'KAEL') and step.result.model == 'm'
    assert sent == [('카엘의 말투를 자세히 써줘', ['k'])]
    assert [(tool, arguments) for tool, arguments, _ in read] == [('world_studio_list', {}), ('world_studio_read', {'id': 'w'})]


def test_world_enrich_approval_applies_the_same_fixes_with_the_resuming_users_token(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan(Step('world', task='enrich')))
    written = world_writer(monkeypatch)
    write_turn(thread, request='카엘의 말투를 자세히 써줘', target=TARGET)
    done = write_turn(thread, 'Bearer fresh', resume={'approved': True})
    assert (done.status, done.awaitingApproval) == ('completed', None)
    [step] = done.steps
    # applied는 회차 초안 반영과 같은 모양(AppliedDraft)이다: revision은 반영 뒤 세계관 초안 revision이고 episode는 채팅 대상 회차(world에서는 뜻 없음)다.
    assert (step.approval, step.applied) == ('approved', AppliedDraft(episode=3, revision=8))
    assert written == [('w', 7, [{'cardId': 'k', 'cardTitle': '카엘', 'target': 'soul', 'episode': None, 'text': '말이 짧고 낮게 깔린다.'}], 'Bearer fresh')]
    assert names(calls) == ['judge', 'world_read', 'world_enrich']  # 승인 뒤 모델을 다시 부르지 않는다


def test_declined_world_enrich_is_kept_but_never_written(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan(Step('world', task='enrich')))
    written = world_writer(monkeypatch)
    write_turn(thread, request='카엘의 말투를 자세히 써줘', target=TARGET)
    done = write_turn(thread, resume={'approved': False})
    assert done.status == 'completed' and (done.steps[0].approval, done.steps[0].applied) == ('declined', None)
    assert done.steps[0].result.fixes[0].text == '말이 짧고 낮게 깔린다.' and written == []


def test_failed_world_write_fails_the_step_and_keeps_the_proposal_and_the_earlier_steps(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan(Step('world', task='enrich'), 'research'))
    world_writer(monkeypatch, fail=ContentMcpFailure(409, '제안한 뒤 세계관 초안이 바뀌어 반영하지 않았어요. 다시 요청해 주세요.'))
    write_turn(thread, request='보강하고 조사해줘', target=TARGET, inputs={'research': WEB})
    done = write_turn(thread, resume={'approved': True})
    assert done.status == 'failed' and done.steps[0].error == '제안한 뒤 세계관 초안이 바뀌어 반영하지 않았어요. 다시 요청해 주세요.'
    assert done.steps[0].result.worldId == 'w' and done.steps[0].applied is None and done.steps[1].status == 'completed'
    assert names(calls).count('research') == 1


def test_world_enrich_without_a_conversation_or_target_only_returns_the_proposal(monkeypatch):
    fake_agents(monkeypatch, plan(Step('world', task='enrich')))
    written = world_writer(monkeypatch)
    first = run('카엘을 자세히 써줘', target=TARGET)  # 대화가 없으면 멈춰 승인을 받을 수 없다
    assert (first.status, first.awaitingApproval, first.steps[0].result.worldId) == ('completed', None, 'w')
    assert written == []


def test_world_enrich_and_a_writing_result_are_approved_one_by_one_in_step_order(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('writing_editing', Step('world', task='enrich')))
    applied, written = writer(monkeypatch), world_writer(monkeypatch)
    first = write_turn(thread, request='고치고 설정도 보강해줘', target=TARGET, inputs={'writing_editing': PATCH})
    assert (first.status, first.awaitingApproval) == ('waiting', 'writing_editing') and (applied, written) == ([], [])
    second = write_turn(thread, resume={'approved': True})
    assert (second.status, second.awaitingApproval) == ('waiting', 'world') and len(applied) == 1 and written == []
    done = write_turn(thread, resume={'approved': True})
    assert done.status == 'completed' and [(s.feature, s.approval) for s in done.steps] == [('writing_editing', 'approved'), ('world', 'approved')]
    assert len(applied) == 1 and len(written) == 1 and done.steps[1].applied.revision == 8


def test_apply_approves_the_step_pending_picked_even_when_an_earlier_step_has_the_same_feature(monkeypatch):
    # 같은 feature의 단계가 둘이어도(읽기뿐인 check 뒤의 enrich) 승인 대상은 _pending이 고른 단계다. feature로 첫 단계를 다시 찾으면 check 단계에 승인이 붙는다.
    check = {'feature': 'world', 'when': 'always', 'task': 'check', 'status': 'completed', 'result': WORLD_REVIEW.model_dump(mode='json')}
    enrich = {'feature': 'world', 'when': 'always', 'task': 'enrich', 'status': 'completed', 'result': WORLD_ENRICH.model_dump(mode='json')}
    asked = []
    monkeypatch.setattr(service, 'interrupt', lambda payload: asked.append(payload) or {'approved': True})
    written = world_writer(monkeypatch)

    done = service.apply({'steps': [check, enrich], 'scope': 'user:1/work:1', 'target': TARGET})

    assert [(s['task'], s.get('approval'), s.get('applied')) for s in done['steps']] == [
        ('check', None, None), ('enrich', 'approved', {'episode': 3, 'revision': 8})]
    assert asked[0]['awaitingApproval'] == 'world' and len(written) == 1


def test_stream_reports_the_world_enrich_approval_wait_then_the_applied_step(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan(Step('world', task='enrich')))
    world_writer(monkeypatch)
    conversation = {'threadId': thread, 'scope': 'user:1/work:1'}
    first = stream(conversation=conversation, target=TARGET)
    assert [name for name, _ in first] == ['plan', 'started', 'step', 'waiting', 'done']
    assert first[2][1]['task'] == 'enrich' and first[3][1]['awaitingApproval'] == 'world' and first[-1][1]['status'] == 'waiting'
    second = stream(request=None, conversation=conversation, resume={'approved': True})
    assert [name for name, _ in second] == ['step', 'done']
    assert second[0][1]['applied'] == {'episode': 3, 'revision': 8} and second[0][1]['approval'] == 'approved'
    assert second[-1][1]['status'] == 'completed'


BODY = '비가 왔다. 서윤은 웃엇다. 바람이 차가왔다.'


def found(quote, status='confirmed'):
    located = status == 'confirmed'
    return ReviewFinding(category='repetition', quote=quote, reason=f'{quote} 맞춤법', status=status, evidenceRefs=[], suggestion='고친 말',
                         start=0 if located else None, end=len(quote) if located else None)


def conditional(monkeypatch, *findings, revision=4, body=BODY):
    """검수 → 조건부 집필·수정 계획과 검수 결과·초안 읽기 대역. 호출 기록을 돌려준다."""
    calls = fake_agents(monkeypatch, plan('manuscript_review', ('writing_editing', 'if_issues_found')))
    monkeypatch.setattr(tools.manuscript_review, 'review', lambda data, scope=None: ReviewResponse(
        workId=data.workId, episode=data.episode, revision=4, check=data.check, gaps=[], model='m', providerResponseId='r', usage=None,
        findings=list(findings)))
    monkeypatch.setattr(tools.content_mcp, 'call', lambda tool, args: NO_WORLD.get(tool, {'draft': {'title': '3화', 'body': body, 'revision': revision}}))
    return calls


def test_one_confirmed_finding_becomes_the_patch_and_waits_for_approval(monkeypatch):
    calls = conditional(monkeypatch, found('서윤은 웃엇다.'), found('비가', status='suspected'))
    applied = writer(monkeypatch)
    result = write_turn(str(uuid4()), request='검수하고 틀리면 고쳐줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    assert (result.status, result.awaitingApproval) == ('waiting', 'writing_editing')
    [(_, (patch,), _)] = [c for c in calls if c[0] == 'patch']
    assert (patch.selection, patch.precedingText, patch.followingText) == ('서윤은 웃엇다.', '비가 왔다. ', ' 바람이 차가왔다.')
    assert '서윤은 웃엇다. 맞춤법' in patch.instruction and '고친 말' in patch.instruction
    assert patch.context == '' and applied == []  # 근거 설정이 없는 지적은 세계관을 읽지 않는다


def test_cited_settings_over_the_context_limit_fail_as_too_long_instead_of_breaking_the_patch_input(monkeypatch):
    # 인물 카드는 회차 기억이 본문에 붙어 길어질 수 있다. PatchRequest.context 한도(60,000자)를 넘기면 검증 오류 대신 422로 알린다.
    world = {**WORLD, 'cards': [{**WORLD['cards'][0], 'body': '가' * 61_000}]}
    monkeypatch.setattr(tools.content_mcp, 'linked_world', lambda work_id, episode: world)
    with pytest.raises(WritingFailure) as error:
        tools._cited_settings('work', 3, {'card:k'})
    assert (error.value.status, str(error.value)) == (422, tools.CONTEXT_TOO_LONG)


def test_a_fix_sends_only_the_settings_its_finding_cites_as_context(monkeypatch):
    # 검수 지적 고치기(#1057): 검수가 이미 고른 근거(evidenceRefs)의 설정 본문만 붙인다. 새로 검색하지 않는다.
    calls = fake_agents(monkeypatch, plan('manuscript_review', ('writing_editing', 'if_issues_found')))
    cited = found('서윤은 웃엇다.').model_copy(update={'category': 'setting', 'evidenceRefs': ['card:k', 'manuscript:2:0']})
    monkeypatch.setattr(tools.manuscript_review, 'review', lambda data, scope=None: ReviewResponse(
        workId=data.workId, episode=data.episode, revision=4, check=data.check, gaps=[], model='m', providerResponseId='r', usage=None,
        findings=[cited]))
    world = {**WORLD, 'cards': [*WORLD['cards'], {'id': 'o', 'title': '항구', 'body': 'OTHER-CARD', 'cardType': 'location', 'lifecycle': 'active'}]}
    read = {'world_studio_list': [{'worldId': 'w', 'linkedWorkId': 'work'}], 'world_studio_read': world}
    monkeypatch.setattr(tools.content_mcp, 'call', lambda tool, args: read.get(tool, {'draft': {'title': '3화', 'body': BODY, 'revision': 4}}))
    writer(monkeypatch)
    result = write_turn(str(uuid4()), request='검수하고 틀리면 고쳐줘', target=TARGET, inputs={'manuscript_review': {'check': 'semantic'}})
    assert (result.status, result.awaitingApproval) == ('waiting', 'writing_editing')
    [(_, (patch,), _)] = [c for c in calls if c[0] == 'patch']
    settings = json.loads(patch.context)['settings']
    assert [s['ref'] for s in settings] == ['card:k'] and 'KAEL-IDENTITY' in settings[0]['text'] and 'OTHER-CARD' not in patch.context


def test_a_fix_with_only_manuscript_evidence_does_not_read_the_world(monkeypatch):
    # 원고 ref만 있으면 card·relation 본문이 없어 세계관 조회(MCP 2회)를 하지 않는다(#1072).
    calls = fake_agents(monkeypatch, plan('manuscript_review', ('writing_editing', 'if_issues_found')))
    cited = found('서윤은 웃엇다.').model_copy(update={'evidenceRefs': ['manuscript:2:0']})
    monkeypatch.setattr(tools.manuscript_review, 'review', lambda data, scope=None: ReviewResponse(
        workId=data.workId, episode=data.episode, revision=4, check=data.check, gaps=[], model='m', providerResponseId='r', usage=None,
        findings=[cited]))
    monkeypatch.setattr(tools.content_mcp, 'call', lambda tool, args: {'draft': {'title': '3화', 'body': BODY, 'revision': 4}})
    monkeypatch.setattr(tools.content_mcp, 'linked_world', lambda work_id, episode: (_ for _ in ()).throw(RuntimeError('world')))
    writer(monkeypatch)
    result = write_turn(str(uuid4()), request='검수하고 틀리면 고쳐줘', target=TARGET, inputs={'manuscript_review': {'check': 'semantic'}})
    assert (result.status, result.awaitingApproval) == ('waiting', 'writing_editing')
    [(_, (patch,), _)] = [c for c in calls if c[0] == 'patch']
    assert patch.context == ''


@pytest.mark.parametrize('findings, reason', [
    ((), tools.NO_ISSUES),
    ((found('비가', status='suspected'),), tools.ONLY_SUSPECTED),
])
def test_review_without_confirmed_issues_skips_the_edit_with_the_reason(monkeypatch, findings, reason):
    calls = conditional(monkeypatch, *findings)
    result = write_turn(str(uuid4()), request='검수하고 틀리면 고쳐줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    assert result.status == 'completed'
    assert (result.steps[1].status, result.steps[1].error) == ('skipped', reason)
    assert 'patch' not in names(calls)


def test_several_confirmed_findings_wait_for_the_author_to_pick_one(monkeypatch):
    thread = str(uuid4())
    calls = conditional(monkeypatch, found('서윤은 웃엇다.'), found('바람이 차가왔다.'))
    waiting = write_turn(thread, request='검수하고 틀리면 고쳐줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    assert (waiting.status, waiting.missingInputs) == ('waiting', ['writing_editing'])
    assert waiting.steps[0].result.findings[1].quote == '바람이 차가왔다.'
    done = write_turn(thread, resume={'approved': True, 'inputs': {'writing_editing': {'fix': 1}}})
    assert (done.status, done.awaitingApproval) == ('waiting', 'writing_editing')
    [(_, (patch,), _)] = [c for c in calls if c[0] == 'patch']
    assert patch.selection == '바람이 차가왔다.'


def review_then_fix(monkeypatch, *findings, review_target=TARGET, fix_target=TARGET, fix=None, from_review=True):
    """한 대화의 첫 턴은 검수만, 둘째 턴은 검수 없는 ask_writing(task=patch) 호출(#873). 둘째 턴 결과와 호출 기록을 돌려준다."""
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('manuscript_review'))
    monkeypatch.setattr(tools.manuscript_review, 'review', lambda data, scope=None: ReviewResponse(
        workId=data.workId, episode=data.episode, revision=4, check=data.check, gaps=[], model='m', providerResponseId='r', usage=None,
        findings=list(findings)))
    write_turn(thread, request='검수해줘', target=review_target, inputs={'manuscript_review': REVIEW})
    planned = plan(Step('writing_editing', 'if_issues_found', fix=fix))
    name, args = planned.calls[0]
    calls = fake_agents(monkeypatch, planned._replace(calls=[(name, {**args, **({'from_review': True} if from_review else {})})]))
    monkeypatch.setattr(tools.content_mcp, 'call', lambda tool, args: {'draft': {'title': '3화', 'body': BODY, 'revision': 4}})
    return write_turn(thread, request='확정된 문제 고쳐줘', target=fix_target), calls


def test_a_fix_in_the_next_turn_lets_the_author_pick_among_the_last_reviews_findings(monkeypatch):
    result, calls = review_then_fix(monkeypatch, found('서윤은 웃엇다.'), found('바람이 차가왔다.'))
    assert (result.status, result.missingInputs) == ('waiting', ['writing_editing'])  # 지난 검수의 지적을 작가가 고른다
    # 화면은 이 응답의 검수 단계로 체크박스를 그리므로 지난 턴 검수를 이번 턴 단계 앞에 싣는다(#873 리뷰)
    assert [(s.feature, s.when) for s in result.steps] == [('manuscript_review', 'always'), ('writing_editing', 'if_issues_found')]
    assert result.steps[0].result.findings[1].quote == '바람이 차가왔다.'
    assert 'patch' not in names(calls)


def test_the_models_fix_number_is_ignored_for_a_review_of_an_earlier_turn(monkeypatch):
    """다음 턴 모델은 지난 검수의 fix 번호(0부터)를 받지 못해 추측한다. 지난 턴 검수는 작가가 고른 번호만 쓴다(#873 리뷰)."""
    result, calls = review_then_fix(monkeypatch, found('서윤은 웃엇다.'), found('바람이 차가왔다.'), fix=1)
    assert (result.status, result.missingInputs) == ('waiting', ['writing_editing'])
    assert 'patch' not in names(calls)


def test_the_review_shown_from_an_earlier_turn_is_marked_and_the_stored_one_is_untouched(monkeypatch):
    """#924: 화면용 복사본에만 source=previous_turn을 달고, 이번 턴 단계와 저장된 원본에는 달지 않는다."""
    result, _ = review_then_fix(monkeypatch, found('서윤은 웃엇다.'), found('바람이 차가왔다.'))
    assert [(s.feature, s.source) for s in result.steps] == [('manuscript_review', 'previous_turn'), ('writing_editing', None)]
    assert 'source' not in result.model_dump(mode='json', exclude_none=True)['steps'][1]


def test_a_failed_fix_of_an_earlier_review_still_lets_the_guard_run_the_requested_review(monkeypatch):
    """#924: 지난 턴 검수의 지적을 고치다 DRAFT_CHANGED로 실패해도 가드가 요청한 이번 턴 검수는 저장 초안으로 한 번 실행한다."""
    thread, reviews = str(uuid4()), []
    fake_agents(monkeypatch, plan('manuscript_review'))

    def review(data, scope=None):
        reviews.append(data.check)
        return ReviewResponse(workId=data.workId, episode=data.episode, revision=4, check=data.check, gaps=[], model='m', providerResponseId='r',
                              usage=None, findings=[found('서윤은 웃엇다.'), found('바람이 차가왔다.')])

    monkeypatch.setattr(tools.manuscript_review, 'review', review)
    write_turn(thread, request='검수해줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    planned = plan(Step('writing_editing', 'if_issues_found'), Step('manuscript_review', check='mechanical'))
    (name, args), check = planned.calls
    fake_agents(monkeypatch, planned._replace(calls=[(name, {**args, 'from_review': True}), check]))
    monkeypatch.setattr(tools.manuscript_review, 'review', review)  # fake_agents가 바꾼 검수 대역을 세는 대역으로 되돌린다
    monkeypatch.setattr(tools.content_mcp, 'call', lambda tool, args: {'draft': {'title': '3화', 'body': BODY, 'revision': 5}})
    result = write_turn(thread, request='확정된 문제 고치고 다시 검수해줘', target=TARGET, inputs={'writing_editing': {'fix': [0]}})
    assert [(s.feature, s.status, s.source) for s in result.steps] == [
        ('manuscript_review', 'completed', 'previous_turn'), ('writing_editing', 'failed', None), ('manuscript_review', 'completed', None)]
    assert result.steps[1].error == tools.DRAFT_CHANGED and reviews == ['mechanical', 'mechanical']


def test_a_turn_with_only_the_shown_copy_is_not_the_review_turn_for_the_guard_or_the_next_fix():
    done = {'feature': 'manuscript_review', 'status': 'completed', 'result': {'workId': 'work', 'episode': 3, 'findings': []}}
    copy = {**done, 'source': 'previous_turn'}
    turns = [{'request': '검수', 'reply': {'steps': [done]}}, {'request': '고쳐', 'reply': {'steps': [copy, {'feature': 'writing_editing', 'status': 'failed'}]}}]
    assert tools.last_review({'target': TARGET, 'turns': turns}, []) is done  # 복사본이 든 턴이 아니라 실제 검수를 한 턴을 찾는다
    assert tools.last_review({'target': TARGET, 'turns': turns[1:]}, [copy]) is None  # 이번 턴 복사본도 이번 턴 검수가 아니다
    assert [t['features'] for t in tools.guard_history({'turns': turns})] == [['manuscript_review'], ['writing_editing']]


def test_a_stored_review_without_the_field_is_still_read_as_the_last_review():
    done = {'feature': 'manuscript_review', 'status': 'completed', 'result': {'workId': 'work', 'episode': 3, 'findings': []}}
    assert tools.last_review({'target': TARGET, 'turns': [{'reply': {'steps': [done]}}]}, []) is done


def test_a_review_outside_the_turns_the_model_sees_is_not_used():
    done = {'feature': 'manuscript_review', 'status': 'completed', 'result': {'workId': 'work', 'episode': 3, 'findings': []}}
    other = {'request': '다른 일', 'reply': {'steps': []}}
    turn = {'target': TARGET, 'turns': [{'reply': {'steps': [done]}}, *[other] * tools.HISTORY_TURNS]}
    assert tools.last_review(turn, []) is None
    assert tools.last_review({**turn, 'turns': turn['turns'][1:][:-1] + [{'reply': {'steps': [done]}}]}, []) is done


def test_a_fix_in_the_next_turn_patches_the_one_confirmed_finding_of_the_last_review(monkeypatch):
    result, calls = review_then_fix(monkeypatch, found('서윤은 웃엇다.'))
    assert (result.status, result.awaitingApproval) == ('waiting', 'writing_editing')
    [(_, (patch,), _)] = [c for c in calls if c[0] == 'patch']
    assert patch.selection == '서윤은 웃엇다.'


def test_a_fix_in_the_next_turn_ignores_a_review_of_another_episode(monkeypatch):
    result, calls = review_then_fix(monkeypatch, found('서윤은 웃엇다.'), fix_target={'workId': 'work', 'episode': 4}, fix=0)
    assert (result.status, result.steps[0].error) == ('failed', tools.BAD_FIX)
    assert 'patch' not in names(calls)


def test_a_plain_patch_after_a_past_review_still_lets_the_author_pick_the_passage(monkeypatch):
    """검수 뒤 다른 턴의 '3문단 고쳐줘'(선택 글·fix·from_review 없음)는 지난 검수의 지적 고치기가 아니라 구간 수정이다(#873 리뷰)."""
    result, calls = review_then_fix(monkeypatch, found('서윤은 웃엇다.'), from_review=False)
    assert (result.status, result.missingInputs, result.steps[0].when) == ('waiting', ['writing_editing'], 'always')
    assert 'patch' not in names(calls)


def test_the_author_picks_one_of_the_last_reviews_findings_on_resume(monkeypatch):
    """#915 리뷰: 지난 턴 검수의 확정 지적이 여럿이면 작가가 고른 번호로 이어서 고친다."""
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('manuscript_review'))
    monkeypatch.setattr(tools.manuscript_review, 'review', lambda data, scope=None: ReviewResponse(
        workId=data.workId, episode=data.episode, revision=4, check=data.check, gaps=[], model='m', providerResponseId='r', usage=None,
        findings=[found('서윤은 웃엇다.'), found('바람이 차가왔다.')]))
    write_turn(thread, request='검수해줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    planned = plan(Step('writing_editing', 'if_issues_found'))
    name, args = planned.calls[0]
    calls = fake_agents(monkeypatch, planned._replace(calls=[(name, {**args, 'from_review': True})]))
    monkeypatch.setattr(tools.content_mcp, 'call', lambda tool, args: {'draft': {'title': '3화', 'body': BODY, 'revision': 4}})
    assert write_turn(thread, request='확정된 문제 고쳐줘', target=TARGET).missingInputs == ['writing_editing']
    done = write_turn(thread, resume={'approved': True, 'inputs': {'writing_editing': {'fix': 1}}})
    assert (done.status, done.awaitingApproval) == ('waiting', 'writing_editing')
    [(_, (patch,), _)] = [c for c in calls if c[0] == 'patch']
    assert patch.selection == '바람이 차가왔다.'


def test_a_review_after_fixing_the_last_reviews_finding_checks_the_fixed_candidate(monkeypatch):
    """#915 리뷰(CodeRabbit): 지난 턴 검수로 고친 뒤 같은 턴에 검수하면 저장 초안이 아니라 수정 후보를 검수한다."""
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('manuscript_review'))
    monkeypatch.setattr(tools.manuscript_review, 'review', lambda data, scope=None: ReviewResponse(
        workId=data.workId, episode=data.episode, revision=4, check=data.check, gaps=[], model='m', providerResponseId='r', usage=None,
        findings=[found('서윤은 웃엇다.')]))
    write_turn(thread, request='검수해줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    planned = plan(Step('writing_editing', 'if_issues_found'), Step('manuscript_review', check='mechanical'))
    (fix_name, fix_args), review_call = planned.calls
    fake_agents(monkeypatch, planned._replace(calls=[(fix_name, {**fix_args, 'from_review': True}), review_call]))
    monkeypatch.setattr(tools.content_mcp, 'call', lambda tool, args: {'draft': {'title': '3화', 'body': BODY, 'revision': 4}})
    seen = []

    def review_candidate(data, base, written, scope=None):
        seen.append(base)
        return ReviewResponse(workId=data.workId, episode=data.episode, revision=base['revision'], check=data.check, gaps=[], model='m',
                              providerResponseId='r2', usage=None, findings=[], candidate={'selection': None})

    monkeypatch.setattr(tools.manuscript_review, 'review_candidate', review_candidate)
    result = write_turn(thread, request='확정된 문제 고치고 다시 검수해줘', target=TARGET)
    assert seen == [{'body': BODY, 'revision': 4}]
    assert result.awaitingApproval == 'writing_editing'


def test_the_last_review_is_not_used_after_the_history_is_replaced():
    done = {'feature': 'manuscript_review', 'status': 'completed', 'result': {'workId': 'work', 'episode': 3, 'findings': []}}
    turn = {'target': TARGET, 'turns': [{'reply': {'steps': [done]}}]}
    assert tools.last_review(turn, []) is done
    assert tools.last_review({**turn, 'replaceHistory': True}, []) is None


def test_picking_a_finding_that_is_not_confirmed_fails_the_edit(monkeypatch):
    thread = str(uuid4())
    calls = conditional(monkeypatch, found('서윤은 웃엇다.'), found('바람이 차가왔다.'), found('비가', status='suspected'))
    write_turn(thread, request='검수하고 틀리면 고쳐줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    done = write_turn(thread, resume={'approved': True, 'inputs': {'writing_editing': {'fix': 2}}})
    assert done.status == 'failed' and done.steps[1].error == tools.BAD_FIX
    assert 'patch' not in names(calls)


def test_several_confirmed_findings_without_a_conversation_skip_with_guidance(monkeypatch):
    conditional(monkeypatch, found('서윤은 웃엇다.'), found('바람이 차가왔다.'))
    result = run('검수하고 틀리면 고쳐줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    assert (result.steps[1].status, result.steps[1].error) == ('skipped', tools.PICK_NEEDED)


def test_draft_changed_after_the_review_fails_the_edit_without_a_model_call(monkeypatch):
    calls = conditional(monkeypatch, found('서윤은 웃엇다.'), revision=5)
    result = write_turn(str(uuid4()), request='검수하고 틀리면 고쳐줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    assert result.status == 'failed' and result.steps[1].error == tools.DRAFT_CHANGED
    assert 'patch' not in names(calls)


def test_overlapping_quote_is_not_one_place_and_fails_the_edit(monkeypatch):
    # '하하하'의 '하하'는 겹쳐 두 곳이라 어느 쪽을 고칠지 정할 수 없다(#390).
    calls = conditional(monkeypatch, found('하하'), body='하하하')
    result = write_turn(str(uuid4()), request='검수하고 틀리면 고쳐줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    assert result.status == 'failed' and result.steps[1].error == tools.DRAFT_CHANGED
    assert 'patch' not in names(calls)


SELECTED_PAGE = {'path': '/studio/work?ep=3', 'kind': 'studio', 'episode': 3, 'selection': '비가 왔다.'}


@pytest.mark.parametrize('findings', [
    (),
    (found('비가', status='suspected'),),
    (found('서윤은 웃엇다.'),),
    (found('서윤은 웃엇다.'), found('바람이 차가왔다.')),
])
def test_a_selected_text_patch_after_a_same_turn_review_patches_the_selection(monkeypatch, findings):
    """같은 턴에 검수했어도 fix 없는 수정은 작가가 고른 글을 고친다. 검수 결과가 어떻든 건너뛰거나 지적 문장으로 바꾸지 않는다(#636)."""
    calls = conditional(monkeypatch, *findings)
    applied = writer(monkeypatch)
    result = write_turn(str(uuid4()), request='검수하고 고른 문장도 다듬어줘', target=TARGET, inputs={'manuscript_review': REVIEW}, page=SELECTED_PAGE)
    assert (result.status, result.awaitingApproval) == ('waiting', 'writing_editing')
    assert (result.steps[1].status, result.steps[1].when, result.steps[1].task) == ('completed', 'always', 'patch')
    assert [patch.selection for name, (patch, *_), _ in calls if name == 'patch'] == ['비가 왔다.']
    assert applied == []


def test_a_selected_text_patch_gets_the_allowed_context_with_the_selection_and_instruction_as_query(monkeypatch):
    # 편집기에서 고른 글 수정(#1057)도 채팅 구간 수정처럼 허용 문맥(설정·원고)을 받는다. 지시만으로는 고른 글의 인물을 찾지 못해 고른 글도 질의어에 넣는다.
    calls = fake_agents(monkeypatch, plan(writing_step('patch')))
    write_turn(str(uuid4()), request='더 차갑게 다듬어줘', target=TARGET, page=SELECTED_PAGE)
    [patch] = [patch for name, (patch, *_), _ in calls if name == 'patch']
    assert patch.selection == '비가 왔다.' and json.loads(patch.context) == {**CONTEXT, 'settings': []}
    asked = [args for name, (tool, args), _ in [c for c in calls if c[0] == 'mcp'] if tool == 'work_context_read']
    assert asked == [{'id': 'work', 'episode': 3, 'query': f'비가 왔다.\n{patch.instruction}', 'includeSettings': False}]


@pytest.mark.parametrize('fix, given', [(1, {}), (None, {'writing_editing': {'fix': 1}})], ids=['main-agent', 'author'])
def test_an_explicit_fix_patches_the_finding_even_with_a_selected_text(monkeypatch, fix, given):
    calls = fake_agents(monkeypatch, plan('manuscript_review', Step('writing_editing', task='patch', fix=fix)))
    monkeypatch.setattr(tools.manuscript_review, 'review', lambda data, scope=None: ReviewResponse(
        workId=data.workId, episode=data.episode, revision=4, check=data.check, gaps=[], model='m', providerResponseId='r', usage=None,
        findings=[found('서윤은 웃엇다.'), found('바람이 차가왔다.')]))
    monkeypatch.setattr(tools.content_mcp, 'call', lambda tool, args: {'draft': {'title': '3화', 'body': BODY, 'revision': 4}})
    result = write_turn(str(uuid4()), request='검수하고 틀리면 고쳐줘', target=TARGET, inputs={'manuscript_review': REVIEW, **given}, page=SELECTED_PAGE)
    assert (result.status, result.steps[1].when) == ('waiting', 'if_issues_found')
    assert [patch.selection for name, (patch, *_), _ in calls if name == 'patch'] == ['바람이 차가왔다.']


def test_writing_result_waits_for_author_approval_before_any_write(monkeypatch):
    fake_agents(monkeypatch, plan('writing_editing'))
    applied = writer(monkeypatch)
    result = write_turn(str(uuid4()), request='고쳐줘', target=TARGET, inputs={'writing_editing': PATCH})
    assert (result.status, result.awaitingApproval) == ('waiting', 'writing_editing')
    assert result.steps[0].status == 'completed' and result.steps[0].result.after == '그는 차갑게 웃었다.'
    assert applied == []


def test_approval_writes_the_same_result_with_the_resuming_users_token(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('writing_editing'))
    applied = writer(monkeypatch)
    write_turn(thread, request='고쳐줘', target=TARGET, inputs={'writing_editing': PATCH})
    done = write_turn(thread, 'Bearer fresh', resume={'approved': True})
    assert done.status == 'completed' and done.awaitingApproval is None
    assert (done.steps[0].approval, done.steps[0].applied.revision) == ('approved', 8)
    assert applied == [('work', 3, {'before': '그는 웃었다.', 'after': '그는 차갑게 웃었다.', 'model': 'm',
                                    'providerResponseId': 'r', 'usage': None}, 'Bearer fresh')]
    assert names(calls) == ['judge', 'patch']  # 승인 뒤 모델을 다시 부르지 않는다.


def test_declined_result_is_kept_but_never_written(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('writing_editing'))
    applied = writer(monkeypatch)
    write_turn(thread, request='써줘', target=TARGET, inputs={'writing_editing': DRAFT})
    done = write_turn(thread, resume={'approved': False})
    assert done.status == 'completed' and done.steps[0].approval == 'declined' and done.steps[0].applied is None
    assert applied == []


def test_failed_write_fails_the_step_and_keeps_its_result_and_the_earlier_steps(monkeypatch):
    from app.content_mcp.errors import ContentMcpFailure
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('writing_editing', 'research'))
    writer(monkeypatch, fail=ContentMcpFailure(409, '초안이 최신이 아니에요.'))
    write_turn(thread, request='고치고 조사해줘', target=TARGET, inputs={'writing_editing': PATCH, 'research': WEB})
    done = write_turn(thread, resume={'approved': True})
    assert done.status == 'failed' and done.steps[0].error == '초안이 최신이 아니에요.'
    assert done.steps[0].result.after == '그는 차갑게 웃었다.' and done.steps[1].status == 'completed'
    assert names(calls).count('research') == 1  # 승인은 메인 에이전트가 끝난 뒤라 앞선 도구를 다시 부르지 않는다


def test_writing_without_target_or_conversation_only_returns_a_proposal(monkeypatch):
    fake_agents(monkeypatch, plan('writing_editing'))
    applied = writer(monkeypatch)
    assert write_turn(str(uuid4()), request='써줘', inputs={'writing_editing': DRAFT}).status == 'completed'
    assert run('써줘', target=TARGET, inputs={'writing_editing': DRAFT}).status == 'completed'
    assert applied == []


def test_stream_reports_approval_wait_then_the_applied_step(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('writing_editing'))
    writer(monkeypatch)
    conversation = {'threadId': thread, 'scope': 'user:1/work:1'}
    first = stream(conversation=conversation, target=TARGET, inputs={'writing_editing': PATCH})
    assert [name for name, _ in first] == ['plan', 'started', 'step', 'waiting', 'done']
    assert first[3][1]['awaitingApproval'] == 'writing_editing' and first[-1][1]['status'] == 'waiting'
    second = stream(request=None, conversation=conversation, resume={'approved': True})
    assert [name for name, _ in second] == ['step', 'done']
    assert second[0][1]['applied'] == {'episode': 3, 'revision': 8} and second[-1][1]['status'] == 'completed'


# 인물 시뮬레이션(#58·#362): 계획 → 장면 에이전트가 턴마다 멈추며 쓴다 → 작가 승인 뒤 초안 반영. 장면은 실제 에이전트가 쓰고 바깥 의존만 대역이다.
REQUEST = '카엘이 북문에서 리나를 막으면?'
CONVERSATION = {'threadId': 'sim-thread', 'scope': 'user:1/work:1'}


def planned(calls):
    """Router·계획 호출 이름. 세계관을 읽을 때 부르는 조회(retrieval)는 요청마다 한 번씩 따로 센다."""
    return [name for name in names(calls) if name != 'retrieval']


def scene_turn(thread, action='next', approved=True, authorization='Bearer user', **fields):
    """장면 대기(또는 승인 대기)에서 작가가 보내는 resume.scene. approved는 함께 보내지만 서버는 장면 처리 뒤 다시 멈춘다."""
    return write_turn(thread, authorization, resume={'approved': approved, 'scene': {'action': action, **fields}})


def start_scene(monkeypatch, steps=('character_simulation',), **fake):
    """계획·장면 대역을 두고 첫 요청을 보낸다. (thread, 결과, Router·계획 호출 기록, 장면 대역 기록, 반영 기록)을 돌려준다."""
    calls = fake_agents(monkeypatch, plan(*steps))
    log = fake_scene(monkeypatch, **fake)
    applied = writer(monkeypatch)
    thread = str(uuid4())
    return thread, write_turn(thread, request=REQUEST, scope=SCOPE, target=TARGET), calls, log, applied


def finish_scene(thread):
    """시작한 장면을 끝까지 쓴다(카엘 두 번과 마무리 나레이션). 승인 대기 결과를 돌려준다."""
    for _ in range(3):
        result = scene_turn(thread)
    return result


def test_a_draft_after_the_base_episode_is_where_the_scene_is_reflected_while_the_world_is_read_at_the_base(monkeypatch):
    fake_agents(monkeypatch, plan('character_simulation'))
    log = fake_scene(monkeypatch)
    applied = writer(monkeypatch)
    thread = str(uuid4())
    write_turn(thread, request=REQUEST, scope=SCOPE, target={**TARGET, 'episode': 5, 'baseEpisode': 3})  # 3화까지 발행, 작가는 5화 초안을 열었다
    asked = finish_scene(thread)
    assert (asked.awaitingApproval, asked.approvalEpisode) == ('character_simulation', 5)  # 승인 질문은 반영 회차(5화)를 보인다
    done = write_turn(thread, 'Bearer fresh', resume={'approved': True})
    assert (done.status, done.steps[0].applied.episode) == ('completed', 5) and [a[1] for a in applied] == [5]
    assert {episode for _, episode in log.read} == {3}  # 세계관 지식 상한은 근거 회차 그대로다


def test_the_first_request_plans_writes_the_opening_turn_and_waits_for_the_author(monkeypatch):
    thread, result, calls, log, applied = start_scene(monkeypatch)
    assert (result.status, result.awaitingScene, result.awaitingApproval, result.message) == ('waiting', 'character_simulation', None, service.SCENE_MESSAGE)
    assert planned(calls) == ['judge', 'sim_plan'] and calls[1][1] == (REQUEST, [], TARGET)
    step = result.steps[0]
    assert (step.status, step.result.status, [t.kind for t in step.result.turns], step.result.turns[0].prose) == ('not_started', 'paused', ['narration'], OPENING)
    assert log.director == [['narration'], ['monologue', 'speech']] and applied == []  # 두 번째는 검사 중 겹친 다음 턴이라 멈출 때 버린다


def test_each_resume_writes_one_more_turn_and_the_finished_scene_waits_for_approval(monkeypatch):
    thread, _, calls, log, applied = start_scene(monkeypatch)
    second = scene_turn(thread)
    assert [t.characterName for t in second.steps[0].result.turns] == ['나레이션', '카엘'] and second.awaitingScene == 'character_simulation'
    assert len(scene_turn(thread).steps[0].result.turns) == 3
    done = scene_turn(thread)  # 마무리까지 쓰면 장면이 끝나 승인을 묻는다
    assert (done.status, done.awaitingApproval, done.awaitingScene, done.approvalEpisode) == ('waiting', 'character_simulation', None, 3)
    assert '시뮬레이션' in done.message and (done.steps[0].status, done.steps[0].result.status, len(done.steps[0].result.turns)) == ('completed', 'completed', 4)
    assert planned(calls) == ['judge', 'sim_plan'] and applied == []  # 승인 전에는 쓰지 않고 라우팅·계획을 다시 하지 않는다
    assert log.director == [['narration'], ['monologue', 'speech'], ['monologue', 'speech'], ['narration', 'monologue', 'speech'],
                            ['narration', 'monologue', 'speech'], ['narration', 'monologue', 'speech'], ['end']]  # 붙인 턴 사이사이에 검사 중 겹쳤다가 버린 연출이 있다


def test_a_scene_wait_and_the_history_that_restores_it_carry_the_reflection_episode_like_the_approval_question(monkeypatch):
    fake_agents(monkeypatch, plan('character_simulation'))
    fake_scene(monkeypatch)
    writer(monkeypatch)
    thread = str(uuid4())
    first = write_turn(thread, request=REQUEST, scope=SCOPE, target={**TARGET, 'episode': 5, 'baseEpisode': 3})
    assert (first.awaitingScene, first.awaitingApproval, first.approvalEpisode) == ('character_simulation', None, 5)  # 장면 대기도 반영 회차(5화)를 싣는다(#364)
    assert scene_turn(thread).approvalEpisode == 5
    restored = conversation('history', thread, ME).turns[-1].reply  # 새로 고침: 체크포인트에서 복원한 장면 대기
    assert (restored.awaitingScene, restored.approvalEpisode) == ('character_simulation', 5)


def test_the_conversation_of_a_scene_in_progress_keeps_its_title_in_the_session_list(monkeypatch):
    thread, *_ = start_scene(monkeypatch)
    scene_turn(thread)
    assert [(s.threadId, s.title) for s in conversation('sessions', ME)] == [(thread, REQUEST)]


def test_scene_approval_writes_all_turns_in_order_joined_by_blank_lines_with_the_resuming_users_token(monkeypatch):
    thread, _, calls, _, applied = start_scene(monkeypatch)
    finish_scene(thread)
    done = write_turn(thread, 'Bearer fresh', resume={'approved': True})
    assert (done.status, done.awaitingApproval) == ('completed', None) and (done.steps[0].approval, done.steps[0].applied.revision) == ('approved', 8)
    assert applied == [('work', 3, {'text': SCENE_TEXT}, 'Bearer fresh')]  # 나레이션도 순서대로 들어간다
    assert planned(calls) == ['judge', 'sim_plan']


def test_each_request_reads_the_excerpts_once_and_a_resume_brings_the_fresh_retrieval_token(monkeypatch):
    thread, _, calls, _, _ = start_scene(monkeypatch)
    scene_turn(thread)
    write_turn(thread, resume={'approved': True, 'scene': {'action': 'next'}, 'scope': {'scopeToken': 'fresh.token'}})
    tokens = [(c[1][0].scopeToken, c[1][1]) for c in calls if c[0] == 'retrieval']
    assert tokens == [('signed.token', REQUEST), ('signed.token', REQUEST), ('fresh.token', REQUEST)]


def test_declined_scene_is_kept_but_never_written(monkeypatch):
    thread, _, _, _, applied = start_scene(monkeypatch)
    finish_scene(thread)
    done = write_turn(thread, resume={'approved': False})
    assert (done.status, done.steps[0].approval, done.steps[0].applied) == ('completed', 'declined', None)
    assert len(done.steps[0].result.turns) == 4 and applied == []


def test_failed_scene_write_fails_the_step_and_keeps_the_scene(monkeypatch):
    from app.content_mcp.errors import ContentMcpFailure
    calls = fake_agents(monkeypatch, plan('character_simulation'))
    fake_scene(monkeypatch)
    writer(monkeypatch, fail=ContentMcpFailure(409, '초안이 최신이 아니에요.'))
    thread = str(uuid4())
    write_turn(thread, request=REQUEST, scope=SCOPE, target=TARGET)
    finish_scene(thread)
    done = write_turn(thread, resume={'approved': True})
    assert (done.status, done.steps[0].error, len(done.steps[0].result.turns)) == ('failed', '초안이 최신이 아니에요.', 4)
    assert planned(calls) == ['judge', 'sim_plan']


def test_stop_ends_the_scene_as_it_is_and_asks_for_approval_of_what_exists(monkeypatch):
    thread, _, _, log, applied = start_scene(monkeypatch)
    scene_turn(thread)
    asked = scene_turn(thread, 'stop')
    assert (asked.status, asked.awaitingApproval, asked.steps[0].result.status, len(asked.steps[0].result.turns)) == ('waiting', 'character_simulation', 'completed', 2)
    assert len(log.narrate) == 1  # 마무리 나레이션은 쓰지 않는다
    write_turn(thread, resume={'approved': True})
    assert applied[0][2] == {'text': f'{OPENING}\n\n{LINE}'}


def test_a_turn_that_cannot_pass_the_checks_stops_the_scene_but_it_waits_for_the_author_to_continue_or_end_it(monkeypatch):
    thread, _, _, log, applied = start_scene(monkeypatch, fail='speech')
    stopped = scene_turn(thread)  # 카엘의 대사가 검사를 세 번 모두 통과하지 못한다
    assert (stopped.status, stopped.awaitingScene, stopped.awaitingApproval) == ('waiting', 'character_simulation', None)
    step = stopped.steps[0]
    assert (step.status, step.result.status, step.result.stopReason, len(step.result.turns)) == ('failed', 'stopped', 'check_failed', 1)
    assert '검사를 통과하지 못해' in step.error and len(log.act) == 5  # 대사 3번과, 나레이션·첫 대사 검사 중에 만들었다가 버린 턴 2번
    asked = scene_turn(thread, 'stop')  # 멈춘 장면도 작가가 끝내면 지금까지를 승인할 수 있다
    assert (asked.awaitingApproval, asked.steps[0].result.status) == ('character_simulation', 'completed') and applied == []


def test_a_scene_that_fails_before_any_turn_ends_the_run_failed_with_the_partial_result_and_runs_nothing_else(monkeypatch):
    calls = fake_agents(monkeypatch, plan('character_simulation', 'research'))
    fake_scene(monkeypatch, fail='narration')
    applied = writer(monkeypatch)
    result = write_turn(str(uuid4()), request=REQUEST, scope=SCOPE, target=TARGET, inputs={'research': WEB})
    assert (result.status, result.awaitingScene, result.awaitingApproval) == ('failed', None, None)
    step = result.steps[0]
    assert (step.status, step.result.status, step.result.turns, step.result.stopReason) == ('failed', 'stopped', [], 'check_failed')
    assert '나레이션' in step.error and len(result.steps) == 1 and applied == [] and 'research' not in planned(calls)


@pytest.fixture
def small_call_limit(monkeypatch):
    """호출 한도 안전망을 3으로 줄인다. 에이전트는 만들 때 한도를 읽고 캐시되므로 앞뒤로 캐시를 비운다."""
    monkeypatch.setattr(scene_agent, 'LOOP_LIMIT', 3)
    scene_agent.scene_agent.cache_clear()
    yield
    scene_agent.scene_agent.cache_clear()


def test_a_scene_cut_by_the_call_limit_keeps_its_turns_and_says_why(monkeypatch, small_call_limit):
    fake_agents(monkeypatch, plan('character_simulation'))
    fake_scene(monkeypatch)
    result = run(REQUEST, target=TARGET)  # 한도 안에서 끝나지 못한다(마무리 전 네 번째 모델 호출에서 한도에 닿는다)
    step = result.steps[0]
    assert (result.status, step.status, step.error) == ('failed', 'failed', service.LIMIT_MESSAGE)  # 실패를 숨기지 않는다
    assert (step.result.status, step.result.stopReason, [t.kind for t in step.result.turns]) == ('stopped', 'call_limit', ['narration', 'character', 'character'])


def test_a_conversation_scene_cut_by_the_call_limit_keeps_the_turns_of_the_earlier_requests(monkeypatch, small_call_limit):
    thread, *_ = start_scene(monkeypatch)
    scene_turn(thread)
    scene_turn(thread)  # 나레이션·카엘·카엘 세 턴
    cut = scene_turn(thread)  # 이어 쓰려는 네 번째 모델 호출에서 한도에 닿는다
    step = cut.steps[0]
    assert (cut.status, cut.awaitingScene, cut.awaitingApproval, step.status, step.error) == ('failed', None, None, 'failed', service.LIMIT_MESSAGE)
    assert (step.result.status, step.result.stopReason, len(step.result.turns)) == ('stopped', 'call_limit', 3)


def test_declining_in_the_middle_of_a_scene_cancels_the_run_and_keeps_the_turns_without_a_limit_reason(monkeypatch):
    thread, *_ = start_scene(monkeypatch)
    scene_turn(thread)
    done = write_turn(thread, resume={'approved': False})  # 이어 쓰던 장면을 반영하지 않기로 한다
    step = done.steps[0]
    assert (done.status, done.message) == ('cancelled', service.CANCELLED_MESSAGE)
    assert (step.result.status, step.result.stopReason, len(step.result.turns)) == ('paused', None, 2) and step.error is None  # 호출 한도가 끊은 것이 아니다


def test_declining_a_scene_after_work_finished_in_the_same_turn_says_the_earlier_work_stays(monkeypatch):
    thread, *_ = start_scene(monkeypatch, steps=(Step('manuscript_review', check='mechanical'), 'character_simulation'))
    scene_turn(thread)
    done = write_turn(thread, resume={'approved': False})
    assert (done.status, done.message) == ('cancelled', service.DECLINED_AFTER_WORK_MESSAGE) and done.steps[0].status == 'completed'


def test_declining_a_scene_when_only_a_shown_copy_of_an_earlier_review_is_completed_is_a_plain_cancel(monkeypatch):
    # #1006: 지난 턴 검수 복사본(source=previous_turn)은 이번 턴에 끝낸 작업이 아니다. 같은 턴의 수정은 건너뛰어 끝난 작업이 없다.
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('manuscript_review'))
    monkeypatch.setattr(tools.manuscript_review, 'review', lambda data, scope=None: ReviewResponse(
        workId=data.workId, episode=data.episode, revision=4, check=data.check, gaps=[], model='m', providerResponseId='r', usage=None,
        findings=[found('비가', status='suspected')]))  # 확정 지적이 없어 다음 턴의 수정은 건너뛴다
    write_turn(thread, request='검수해줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    later = plan(Step('writing_editing', 'if_issues_found'), 'character_simulation')
    (name, args), simulate = later.calls
    fake_agents(monkeypatch, later._replace(calls=[(name, {**args, 'from_review': True}), simulate]))
    fake_scene(monkeypatch)
    opened = write_turn(thread, request='확정된 문제를 고치고 장면도 써줘', scope=SCOPE, target=TARGET)
    assert [(s.feature, s.status, s.source) for s in opened.steps[:2]] == [('manuscript_review', 'completed', 'previous_turn'), ('writing_editing', 'skipped', None)]
    scene_turn(thread)
    done = write_turn(thread, resume={'approved': False})
    assert (done.status, done.message) == ('cancelled', service.CANCELLED_MESSAGE)


def test_a_scene_goes_on_when_the_content_service_says_the_manuscript_search_is_unavailable_and_the_response_says_so(monkeypatch):
    calls = fake_agents(monkeypatch, plan('character_simulation'), fail={'retrieval': RetrievalUnavailable(503, '원고 Q&A를 사용할 수 없어요.')})
    fake_scene(monkeypatch)
    result = write_turn(str(uuid4()), request=REQUEST, scope=SCOPE, target=TARGET)
    step = result.steps[0]
    assert (result.status, result.awaitingScene, step.error) == ('waiting', 'character_simulation', None)  # 실패가 아니라 이어 간다
    assert (step.result.notice, [t.kind for t in step.result.turns]) == ('원고 발췌 검색을 쓸 수 없어 세계관 설정만으로 진행했어요.', ['narration'])
    assert names(calls).count('retrieval') == 1


def test_any_other_retrieval_error_still_fails_the_scene_run(monkeypatch):
    fake_agents(monkeypatch, plan('character_simulation'), fail={'retrieval': RetrievalFailure(409, '공개 원고 범위가 변경됐어요.')})
    fake_scene(monkeypatch)
    result = write_turn(str(uuid4()), request=REQUEST, scope=SCOPE, target=TARGET)
    assert (result.status, result.steps[0].status, result.steps[0].error, result.steps[0].result.notice) == ('failed', 'failed', '공개 원고 범위가 변경됐어요.', None)


@pytest.mark.parametrize('failure', [SimulationFailure(409, '이 작품에 연결된 세계관이 없어 시뮬레이션을 실행할 수 없어요.'),
                                     ContentMcpFailure(409, '이 세계관은 회차별 관계로 옮겨지지 않았어요.')])  # 회차를 지정한 조회가 409여도 같다
def test_world_failure_fails_the_scene_with_the_reason(monkeypatch, failure):
    fake_agents(monkeypatch, plan('character_simulation'))
    fake_scene(monkeypatch, read=failure)
    result = run(REQUEST, target=TARGET)
    assert (result.status, result.steps[0].status, result.steps[0].error) == ('failed', 'failed', str(failure))
    assert (result.steps[0].result.status, result.steps[0].result.turns) == ('failed', [])


def test_simulation_without_a_conversation_writes_the_whole_scene_at_once_without_approval(monkeypatch):
    fake_agents(monkeypatch, plan('character_simulation'))
    fake_scene(monkeypatch)
    applied = writer(monkeypatch)
    result = run(REQUEST, target=TARGET)  # 대화가 없으면 턴 사이에 멈출 수 없다
    assert (result.status, result.awaitingScene, result.awaitingApproval, result.steps[0].result.status) == ('completed', None, None, 'completed')
    assert [t.kind for t in result.steps[0].result.turns] == ['narration', 'character', 'character', 'narration'] and applied == []


@pytest.mark.parametrize('drafted, asked', [
    (SimulationPlan(characterIds=['k']), ['모드']),
    (SimulationPlan(mode='if', characterIds=['k']), ['IF 전제']),
    (SimulationPlan(mode='flow', beats=['성문 대면']), ['참여 인물']),
    (SimulationPlan(), ['모드', '참여 인물']),
])
def test_plan_the_request_does_not_settle_is_a_clarify_answer_and_runs_nothing(monkeypatch, drafted, asked):
    calls = fake_agents(monkeypatch, plan('character_simulation', 'research'), drafted=drafted)
    result = run(REQUEST, target=TARGET, inputs={'research': WEB})
    assert (result.status, result.steps, result.awaitingApproval) == ('clarify', [], None)
    assert all(label in result.message for label in asked) and '\n' not in result.message  # 빠진 것을 한 문장으로
    assert planned(calls) == ['judge', 'sim_plan']  # 다른 단계도 실행하지 않는다(축소 실행 금지)


def test_the_author_answers_a_clarify_in_the_next_chat_message(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('character_simulation'), drafted=SimulationPlan(mode='flow', beats=['성문 대면']))
    asked = write_turn(thread, request='장면 시뮬레이션', scope=SCOPE, target=TARGET)
    assert asked.status == 'clarify'
    calls = fake_agents(monkeypatch, plan('character_simulation'))
    fake_scene(monkeypatch)
    answered = write_turn(thread, request='카엘과 리나로 해 줘', scope=SCOPE, target=TARGET)
    assert answered.status == 'waiting' and answered.awaitingScene == 'character_simulation'
    assert [c[1][:2] for c in calls if c[0] == 'sim_plan'] == [('카엘과 리나로 해 줘', ['장면 시뮬레이션'])]  # 앞 요청이 history로 간다


def test_the_simulation_plan_history_counts_the_last_five_turns_without_the_ones_the_guard_rejected(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chats(thread, '요청1', '요청2')
    fake_agents(monkeypatch, plan(status='rejected', reason='sensitive_data'))
    chat(thread, request='내 키는 sk-비밀')
    fake_agents(monkeypatch, plan('character_simulation'), drafted=SimulationPlan(mode='flow', beats=['성문 대면']))
    assert write_turn(thread, request='장면 시뮬레이션', scope=SCOPE, target=TARGET).status == 'clarify'
    fake_agents(monkeypatch, plan('story_context'))
    chats(thread, '요청5', '요청6')
    calls = fake_agents(monkeypatch, plan('character_simulation'))
    fake_scene(monkeypatch)
    write_turn(thread, request='카엘과 리나로 해 줘', scope=SCOPE, target=TARGET)
    assert [c[1][1] for c in calls if c[0] == 'sim_plan'] == [['요청1', '요청2', '장면 시뮬레이션', '요청5', '요청6']]  # 막은 원문(sk-비밀)은 계획 모델에 다시 가지 않고(#887) 거절 턴을 뺀 최근 5턴이다. 되묻기 턴 요청은 남는다


def test_planning_failure_fails_the_step_without_running_anything(monkeypatch):
    message = '시뮬레이션 모델 응답을 확인할 수 없습니다.'
    calls = fake_agents(monkeypatch, plan('character_simulation', 'research'), fail={'sim_plan': SimulationFailure(502, message)})
    result = run(REQUEST, target=TARGET, inputs={'research': WEB})
    assert result.status == 'failed'
    assert [(s.status, s.error) for s in result.steps] == [('failed', message)]
    assert planned(calls) == ['judge', 'sim_plan']


def test_failed_planning_does_not_wait_for_the_other_steps_inputs(monkeypatch):
    calls = fake_agents(monkeypatch, plan('character_simulation', 'research'),
                        fail={'sim_plan': SimulationFailure(409, '연결된 세계관이 없어요.')})
    result = write_turn(str(uuid4()), request=REQUEST, scope=SCOPE, target=TARGET)  # 대화 안이고 웹 조사 입력은 없다
    assert (result.status, result.missingInputs) == ('failed', [])
    assert [s.status for s in result.steps] == ['failed'] and planned(calls) == ['judge', 'sim_plan']


def test_simulation_needs_no_step_input_but_an_earlier_tool_still_waits_for_its_own(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('research', 'character_simulation'))
    log = fake_scene(monkeypatch)
    writer(monkeypatch)
    waiting = write_turn(thread, request=REQUEST, scope=SCOPE, target=TARGET)
    assert (waiting.status, waiting.missingInputs, waiting.awaitingScene) == ('waiting', ['research'], None)
    assert planned(calls) == ['judge'] and log.director == []  # 입력이 모자라면 계획도 장면도 시작하지 않는다
    resumed = write_turn(thread, resume={'approved': True, 'inputs': {'research': WEB}})
    assert (resumed.status, resumed.awaitingScene) == ('waiting', 'character_simulation')
    assert len(resumed.steps[1].result.turns) == 1 and planned(calls) == ['judge', 'research', 'sim_plan']
    again = scene_turn(thread)
    assert len(again.steps[1].result.turns) == 2 and planned(calls) == ['judge', 'research', 'sim_plan']  # 계획은 다시 만들지 않는다


def test_no_tool_runs_after_the_simulation_plan_because_the_scene_comes_next(monkeypatch):
    calls = fake_agents(monkeypatch, plan('character_simulation', 'research'))
    fake_scene(monkeypatch)
    result = write_turn(str(uuid4()), request=REQUEST, scope=SCOPE, target=TARGET, inputs={'research': WEB})
    assert result.awaitingScene == 'character_simulation' and 'research' not in planned(calls)
    assert [s.feature for s in result.steps] == ['character_simulation']


def test_writing_and_scene_results_are_approved_one_after_the_other_after_the_scene(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('writing_editing', 'character_simulation'))
    fake_scene(monkeypatch)
    applied = writer(monkeypatch)
    first = write_turn(thread, request=REQUEST, scope=SCOPE, target=TARGET, inputs={'writing_editing': PATCH})
    assert first.awaitingScene == 'character_simulation' and applied == []
    assert finish_scene(thread).awaitingApproval == 'writing_editing'
    second = write_turn(thread, resume={'approved': True})
    assert (second.status, second.awaitingApproval) == ('waiting', 'character_simulation')
    done = write_turn(thread, resume={'approved': True})
    assert (done.status, [s.approval for s in done.steps]) == ('completed', ['approved', 'approved'])
    assert [a[2].get('text') or a[2].get('after') for a in applied] == ['그는 차갑게 웃었다.', SCENE_TEXT]


def test_edit_changes_a_line_without_calling_any_model_and_the_approval_writes_the_authors_text(monkeypatch):
    thread, _, _, log, applied = start_scene(monkeypatch)
    scene_turn(thread)
    seen = (len(log.act), len(log.narrate), len(log.director))
    edited = scene_turn(thread, 'edit', turn=1, text='AUTHOR-LINE "비켜."')
    turn = edited.steps[0].result.turns[1]
    assert edited.awaitingScene == 'character_simulation' and (turn.prose, turn.editedByAuthor, turn.checks) == ('AUTHOR-LINE "비켜."', True, [])
    assert (len(log.act), len(log.narrate), len(log.director)) == seen
    scene_turn(thread)  # 카엘의 두 번째 대사로 이야기가 끝난다
    asked = scene_turn(thread)  # 마무리 나레이션 뒤 승인을 묻는다
    assert asked.awaitingApproval == 'character_simulation' and asked.steps[0].result.turns[1].prose == 'AUTHOR-LINE "비켜."'
    write_turn(thread, resume={'approved': True})
    assert applied[0][2]['text'].split('\n\n')[1] == 'AUTHOR-LINE "비켜."'


def test_redo_writes_that_turn_again_and_everything_after_it_is_dropped(monkeypatch):
    thread, _, _, log, _ = start_scene(monkeypatch)
    scene_turn(thread)
    scene_turn(thread)
    again = scene_turn(thread, 'redo', turn=1, note='더 퉁명스럽게')
    assert [t.characterName for t in again.steps[0].result.turns] == ['나레이션', '카엘'] and again.awaitingScene == 'character_simulation'
    assert log.act[-1]['authorNote'] == '더 퉁명스럽게' and [n.text for n in again.steps[0].result.notes] == ['더 퉁명스럽게']


def test_a_note_makes_the_next_turn_a_narration(monkeypatch):
    thread, _, _, log, _ = start_scene(monkeypatch)
    scene_turn(thread)
    noted = scene_turn(thread, 'next', note='갑자기 정전이 된다')
    assert [t.kind for t in noted.steps[0].result.turns] == ['narration', 'character', 'narration']
    assert log.narrate[-1]['purpose'] == 'note' and log.narrate[-1]['notes'] == [{'afterTurn': 1, 'text': '갑자기 정전이 된다'}]


def test_a_note_after_the_story_ended_ends_the_scene_without_a_second_narration(monkeypatch):
    thread, _, _, log, _ = start_scene(monkeypatch)
    scene_turn(thread)
    scene_turn(thread)  # 시작 나레이션, 카엘 두 번(이야기가 끝났다고 판정)
    noted = scene_turn(thread, 'next', note='갑자기 정전이 된다')
    assert [t.kind for t in noted.steps[0].result.turns] == ['narration', 'character', 'character', 'narration']
    done = scene_turn(thread)  # 직전이 나레이션이라 마무리 나레이션 없이 끝나고 승인을 묻는다
    assert (done.awaitingApproval, done.steps[0].result.status) == ('character_simulation', 'completed')
    assert [t.kind for t in done.steps[0].result.turns] == ['narration', 'character', 'character', 'narration'] and len(log.narrate) == 2


def test_a_finished_scene_can_be_continued_from_the_approval_question_and_approved_later(monkeypatch):
    thread, _, _, log, applied = start_scene(monkeypatch)
    finish_scene(thread)
    more = scene_turn(thread, 'next', note='이야기가 이어진다')  # 승인 대기 중의 장면 조작은 장면으로 돌아가 이어 간다
    assert (more.status, more.awaitingScene, more.awaitingApproval) == ('waiting', 'character_simulation', None)
    assert [t.kind for t in more.steps[0].result.turns] == ['narration', 'character', 'character', 'narration', 'narration']  # 마무리 줄은 그대로, 메모 나레이션이 뒤에 붙었다
    assert (more.steps[0].status, more.steps[0].result.status) == ('not_started', 'paused') and log.narrate[-1]['purpose'] == 'note'
    assert applied == []
    asked = scene_turn(thread, 'stop')
    assert asked.awaitingApproval == 'character_simulation'
    write_turn(thread, resume={'approved': True})
    assert applied[0][2]['text'].split('\n\n')[-1] == OPENING  # 메모 나레이션(대역은 시작 문장을 쓴다)까지 반영된다


def test_editing_at_the_approval_question_returns_to_the_same_question_with_the_edited_text(monkeypatch):
    thread, _, _, log, applied = start_scene(monkeypatch)
    finish_scene(thread)
    seen = (len(log.act), len(log.narrate), len(log.director))
    asked = scene_turn(thread, 'edit', turn=2, text='AUTHOR-LINE')
    assert (asked.status, asked.awaitingApproval, asked.steps[0].result.status) == ('waiting', 'character_simulation', 'completed')
    assert asked.steps[0].result.turns[2].prose == 'AUTHOR-LINE' and (len(log.act), len(log.narrate), len(log.director)) == seen
    write_turn(thread, resume={'approved': True})
    assert applied[0][2]['text'] == '\n\n'.join([OPENING, LINE, 'AUTHOR-LINE', CLOSING])


def test_a_refusal_during_the_scene_ends_it_cancelled_and_writes_nothing(monkeypatch):
    thread, _, _, _, applied = start_scene(monkeypatch)
    scene_turn(thread)
    cancelled = write_turn(thread, resume={'approved': False})
    assert (cancelled.status, cancelled.message, cancelled.awaitingScene) == ('cancelled', service.CANCELLED_MESSAGE, None) and applied == []
    with pytest.raises(service.NothingToResume):
        scene_turn(thread)


def test_scene_actions_the_stage_cannot_take_are_refused_before_anything_runs(monkeypatch):
    thread, _, _, log, _ = start_scene(monkeypatch)
    seen = (len(log.act), len(log.narrate), len(log.director))
    with pytest.raises(service.SceneRejected, match='끝난 뒤에'):
        write_turn(thread, resume={'approved': True})  # 장면이 끝나기 전의 승인
    for bad in (dict(action='edit', turn=9, text='x'), dict(action='redo', turn=1)):
        with pytest.raises(service.SceneRejected, match='번호의 턴'):
            scene_turn(thread, **bad)
    assert (len(log.act), len(log.narrate), len(log.director)) == seen
    assert scene_turn(thread).awaitingScene == 'character_simulation'  # 멈춘 상태는 그대로라 올바른 조작은 이어진다
    finish = scene_turn(thread), scene_turn(thread)
    assert finish[-1].awaitingApproval == 'character_simulation'
    with pytest.raises(service.SceneRejected, match='번호의 턴'):
        scene_turn(thread, 'edit', turn=4, text='x')


def test_scene_actions_are_refused_while_waiting_for_something_else(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('research', 'character_simulation'))
    fake_scene(monkeypatch)
    write_turn(thread, request=REQUEST, scope=SCOPE, target=TARGET)  # 웹 조사 입력을 기다린다
    with pytest.raises(service.SceneRejected, match='조작할 수 없어요'):
        scene_turn(thread)
    events = stream(request=None, conversation={'threadId': thread, 'scope': 'user:1/work:1'}, resume={'approved': True, 'scene': {'action': 'next'}})
    assert events == [('error', {'message': '지금은 장면을 조작할 수 없어요.'})]


def test_the_waiting_scene_comes_back_with_the_conversation_history(monkeypatch):
    thread, _, _, _, _ = start_scene(monkeypatch)
    scene_turn(thread)
    history = conversation('history', thread, 'user:1/work:1')
    reply = history.turns[-1].reply
    assert (reply.status, reply.awaitingScene, reply.awaitingApproval) == ('waiting', 'character_simulation', None)
    assert [t.characterName for t in reply.steps[0].result.turns] == ['나레이션', '카엘'] and reply.steps[0].result.status == 'paused'


def test_a_new_request_starts_a_new_scene_instead_of_continuing_the_waiting_one(monkeypatch):
    thread, _, _, _, _ = start_scene(monkeypatch)
    scene_turn(thread)
    fresh = write_turn(thread, request=REQUEST, scope=SCOPE, target=TARGET)
    assert fresh.awaitingScene == 'character_simulation' and len(fresh.steps[0].result.turns) == 1


def test_a_new_request_after_a_finished_scene_starts_a_new_scene_instead_of_reusing_the_finished_one(monkeypatch):
    thread, _, _, _, applied = start_scene(monkeypatch)
    finish_scene(thread)
    write_turn(thread, resume={'approved': True})
    fresh = write_turn(thread, request=REQUEST, scope=SCOPE, target=TARGET)
    assert (fresh.status, fresh.awaitingScene, len(fresh.steps[0].result.turns)) == ('waiting', 'character_simulation', 1)
    assert len(applied) == 1


def test_the_button_form_is_the_plan_without_asking_a_model(monkeypatch):
    calls = fake_agents(monkeypatch, plan('character_simulation'))
    fake_scene(monkeypatch)
    writer(monkeypatch)
    result = write_turn(str(uuid4()), request='흐름 모드 시뮬레이션: 장면 계획 2개', operation='character_simulation', simulation=FORM,
                        scope=SCOPE, target=TARGET)
    assert planned(calls) == ['judge'] and calls[0][1] == ('흐름 모드 시뮬레이션: 장면 계획 2개', 'character_simulation', [], [])
    shown = result.steps[0].result
    assert (result.awaitingScene, shown.mode, shown.premise, [b.text for b in shown.beats]) == ('character_simulation', 'flow', None, FORM['beats'])


@pytest.mark.parametrize('form, said', [
    ({**FORM, 'characterIds': ['not-in-the-world']}, '세계관에 없는 인물'),
    ({'mode': 'if', 'characterIds': ['k']}, 'IF 전제'),
    ({'mode': 'flow', 'beats': [], 'characterIds': ['k']}, '장면 비트'),
])
def test_a_button_form_the_world_or_the_mode_does_not_allow_ends_failed_with_the_reason_instead_of_asking(monkeypatch, form, said):
    calls = fake_agents(monkeypatch, plan('character_simulation'))
    log = fake_scene(monkeypatch)
    result = write_turn(str(uuid4()), request='시뮬레이션', operation='character_simulation', simulation=form, scope=SCOPE, target=TARGET)
    assert (result.status, result.awaitingScene, result.steps[0].status) == ('failed', None, 'failed') and said in result.steps[0].error
    assert planned(calls) == ['judge'] and log.director == []


def stream_scene(thread, **body):
    return stream(conversation={'threadId': thread, 'scope': 'user:1/work:1'}, **body)


def test_stream_sends_each_finished_turn_as_a_cumulative_step_then_waits(monkeypatch):
    fake_agents(monkeypatch, plan('character_simulation'))
    fake_scene(monkeypatch)
    writer(monkeypatch)
    thread = str(uuid4())
    first = stream_scene(thread, request=REQUEST, scope=SCOPE, target=TARGET)
    assert [name for name, _ in first] == ['plan', 'started', 'step', 'waiting', 'done']
    running = first[2][1]
    assert (running['feature'], running['status'], running['result']['status'], len(running['result']['turns'])) == ('character_simulation', 'not_started', 'paused', 1)
    assert first[3][1]['awaitingScene'] == 'character_simulation' and first[-1][1]['status'] == 'waiting'
    second = stream_scene(thread, request=None, resume={'approved': True, 'scene': {'action': 'next'}})
    assert [name for name, _ in second] == ['step', 'waiting', 'done']
    assert len(second[0][1]['result']['turns']) == 2 and second[1][1]['steps'][0]['result']['turns'][1]['characterName'] == '카엘'


def test_stream_tells_an_edit_that_called_no_model_from_the_waiting_payload(monkeypatch):
    fake_agents(monkeypatch, plan('character_simulation'))
    fake_scene(monkeypatch)
    writer(monkeypatch)
    thread = str(uuid4())
    stream_scene(thread, request=REQUEST, scope=SCOPE, target=TARGET)
    stream_scene(thread, request=None, resume={'approved': True, 'scene': {'action': 'next'}})
    edited = stream_scene(thread, request=None, resume={'approved': True, 'scene': {'action': 'edit', 'turn': 1, 'text': 'AUTHOR-LINE'}})
    assert [name for name, _ in edited] == ['step', 'waiting', 'done']
    assert edited[0][1]['result']['turns'][1]['prose'] == 'AUTHOR-LINE' and edited[1][1]['awaitingScene'] == 'character_simulation'


def test_stream_reports_the_closing_turn_the_final_step_and_the_approval_wait_then_the_applied_step(monkeypatch):
    fake_agents(monkeypatch, plan('character_simulation'))
    fake_scene(monkeypatch)
    writer(monkeypatch)
    thread = str(uuid4())
    for body in (dict(request=REQUEST, scope=SCOPE, target=TARGET), *[dict(request=None, resume={'approved': True, 'scene': {'action': 'next'}})] * 2):
        stream_scene(thread, **body)
    last = stream_scene(thread, request=None, resume={'approved': True, 'scene': {'action': 'next'}})
    assert [name for name, _ in last] == ['step', 'step', 'waiting', 'done']  # 마무리 턴, 노드가 끝난 단계, 승인 대기
    assert (last[0][1]['result']['status'], last[0][1]['status']) == ('completed', 'completed') and last[2][1]['awaitingApproval'] == 'character_simulation'
    approved = stream_scene(thread, request=None, resume={'approved': True})
    assert [name for name, _ in approved] == ['step', 'done']
    assert (approved[0][1]['feature'], approved[0][1]['applied']) == ('character_simulation', {'episode': 3, 'revision': 8})
    assert approved[-1][1]['status'] == 'completed'


def test_stream_continuing_from_the_approval_question_starts_the_scene_again(monkeypatch):
    fake_agents(monkeypatch, plan('character_simulation'))
    fake_scene(monkeypatch)
    writer(monkeypatch)
    thread = str(uuid4())
    stream_scene(thread, request=REQUEST, scope=SCOPE, target=TARGET)
    for _ in range(3):
        stream_scene(thread, request=None, resume={'approved': True, 'scene': {'action': 'next'}})
    more = stream_scene(thread, request=None, resume={'approved': True, 'scene': {'action': 'next', 'note': '이어진다'}})
    assert [name for name, _ in more] == ['started', 'step', 'waiting', 'done'] and more[1][1]['result']['status'] == 'paused'
    assert more[2][1]['awaitingScene'] == 'character_simulation'


def test_stream_clarify_and_planning_failure_end_with_done(monkeypatch):
    fake_agents(monkeypatch, plan('character_simulation'), drafted=SimulationPlan())
    asked = stream(request=REQUEST, target=TARGET)
    assert [name for name, _ in asked] == ['plan', 'done'] and asked[-1][1]['status'] == 'clarify'
    fake_agents(monkeypatch, plan('character_simulation'), fail={'sim_plan': SimulationFailure(409, '연결된 세계관이 없어요.')})
    failed = stream(request=REQUEST, target=TARGET)
    assert [name for name, _ in failed] == ['plan', 'step', 'done']
    assert (failed[1][1]['status'], failed[1][1]['error'], failed[-1][1]['status']) == ('failed', '연결된 세계관이 없어요.', 'failed')


def test_simulation_planning_turns_and_apply_join_the_trace_of_the_turn(monkeypatch, spans):
    thread, waiting, _, _, _ = start_scene(monkeypatch)
    finish_scene(thread)
    done = write_turn(thread, resume={'approved': True})
    found = {s.name: s for s in spans()}
    assert {'step.character_simulation.plan', 'step.character_simulation', 'step.character_simulation.apply'} <= set(found)
    assert done.runId == waiting.runId == format(found['step.character_simulation'].context.trace_id, '032x')
    turns = [s for s in spans() if s.name == 'simulation.turn']
    assert len(turns) == 4 and all(format(s.context.trace_id, '032x') == waiting.runId for s in turns)  # 턴마다 사용량 장부가 같은 trace에 붙는다
    assert not any(s.attributes.get('langfuse.observation.level') == 'ERROR' for s in spans() if s.name == 'step.character_simulation')  # 턴 사이 대기는 실패가 아니다


# 대화 세션 CRUD(#331): 저장은 체크포인터 하나뿐이고 scope가 다른 대화는 없는 것으로 본다.
ME, OTHER = 'user:1/work:1', 'user:2/work:1'


def conversation(fn, *args):
    return asyncio.run(getattr(service, fn)(*args))


def test_sessions_lists_only_threads_of_the_scope_newest_first(monkeypatch):
    fake_agents(monkeypatch, plan('story_context'))
    first, second, others = str(uuid4()), str(uuid4()), str(uuid4())
    chat(first, request='카이의 목표는?', inputs={'story_context': QA})
    chat(second, request='길드 규칙은?', inputs={'story_context': QA})
    chat(others, scope=OTHER, inputs={'story_context': QA})
    sessions = conversation('sessions', ME)
    assert [(s.threadId, s.title) for s in sessions] == [(second, '길드 규칙은?'), (first, '카이의 목표는?')]


def test_history_reads_a_manuscript_review_step_from_an_old_checkpoint():
    thread = str(uuid4())
    result = {'workId': 'w', 'episode': 3, 'revision': 4, 'check': 'semantic', 'findings': [], 'gaps': [],
              'model': 'm', 'providerResponseId': 'provider-1', 'usage': None}
    old_step = {'feature': 'review', 'when': 'always', 'status': 'completed', 'result': result}
    turn = {'request': '원고 검수', 'qa': None, 'reply': {'status': 'completed', 'steps': [old_step]}}
    asyncio.run(service.CHAT.aupdate_state(service._config(thread, ME),
                                          {'scope': ME, 'turns': [turn]}, as_node='summarize'))

    [saved] = conversation('history', thread, ME).turns
    [step] = saved.reply.steps
    assert (step.feature, step.result.episode, step.result.check) == ('review', 3, 'semantic')


def test_history_reads_an_old_waiting_web_research_turn_that_still_has_the_removed_unsupported_key():
    thread = str(uuid4())
    old_step = {'feature': 'web_research', 'when': 'always', 'status': 'not_started'}
    reply = {'status': 'waiting', 'steps': [old_step], 'missingInputs': ['web_research'], 'unsupported': []}
    asyncio.run(service.CHAT.aupdate_state(service._config(thread, ME),
                                          {'scope': ME, 'turns': [{'request': '고증 조사', 'qa': None, 'reply': reply}]}, as_node='summarize'))
    [saved] = conversation('history', thread, ME).turns
    assert (saved.reply.status, saved.reply.steps[0].feature, saved.reply.missingInputs) == ('waiting', 'web_research', ['research'])


def test_history_has_each_turn_with_its_reply_and_the_waiting_turn(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chat(thread, request='첫 질문', inputs={'story_context': QA})
    fake_agents(monkeypatch, plan('research'))
    chat(thread, request='조사해 줘')
    history = conversation('history', thread, ME)
    assert [t.request for t in history.turns] == ['첫 질문', '조사해 줘']
    assert history.turns[0].reply.status == 'completed' and history.turns[0].reply.steps[0].result.claims
    assert (history.turns[1].reply.status, history.turns[1].reply.missingInputs) == ('waiting', ['research'])


@pytest.mark.parametrize('fn, args', [('history', ()), ('rename', ('새 제목',)), ('delete', ()), ('truncate', (0,))])
def test_thread_of_another_scope_or_unknown_is_not_found(monkeypatch, fn, args):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chat(thread, inputs={'story_context': QA})
    for target, scope in ((thread, OTHER), (str(uuid4()), ME)):
        with pytest.raises(service.ConversationNotFound):
            conversation(fn, target, scope, *args)
    assert conversation('history', thread, ME).turns


def test_rename_keeps_turns_and_waits_for_a_finished_run(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chat(thread, inputs={'story_context': QA})
    conversation('rename', thread, ME, '규칙 정리')
    history = conversation('history', thread, ME)
    assert (history.title, len(history.turns)) == ('규칙 정리', 1)
    fake_agents(monkeypatch, plan('research'))
    chat(thread)
    with pytest.raises(service.ConversationBusy):
        conversation('rename', thread, ME, '다른 제목')


@pytest.mark.parametrize('failure, message', [
    (IntentFailure(), '요청 분류에 실패했습니다.'),
    (IntentFailure('AI 제공사 크레딧이 부족해 요청을 처리하지 못했습니다.'), 'AI 제공사 크레딧이 부족해 요청을 처리하지 못했습니다.'),
])
def test_failed_new_message_is_saved_and_chat_can_be_renamed(monkeypatch, failure, message):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'), fail={'judge': failure})

    events = stream(request='카이의 목표는?', conversation={'threadId': thread, 'scope': ME})

    assert events[-1][0] == 'done'
    assert (events[-1][1]['status'], events[-1][1]['message']) == ('failed', message)
    conversation('rename', thread, ME, '실패한 집필 요청')
    history = conversation('history', thread, ME)
    assert history.title == '실패한 집필 요청'
    assert len(history.turns) == 1
    turn = history.turns[0]
    assert turn.request == '카이의 목표는?'
    assert (turn.reply.status, turn.reply.message) == ('failed', message)


def test_delete_removes_the_thread(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chat(thread, inputs={'story_context': QA})
    conversation('delete', thread, ME)
    assert conversation('sessions', ME) == []


def test_truncate_drops_the_turn_and_everything_after(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    for text in ('하나', '둘', '셋'):
        chat(thread, request=text, inputs={'story_context': QA})
    conversation('truncate', thread, ME, 1)
    assert [t.request for t in conversation('history', thread, ME).turns] == ['하나']
    calls = fake_agents(monkeypatch, plan('story_context'))
    chat(thread, request='넷', inputs={'story_context': QA})
    assert [[t['request'] for t in c[1][3]] for c in calls if c[0] == 'judge'] == [['하나']]  # 지운 턴은 Router 기록에도 없다.
    conversation('truncate', thread, ME, 0)
    assert conversation('sessions', ME) == []


def test_edited_turn_reruns_from_that_turn_and_replaces_the_rest(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    for text in ('하나', '둘', '셋'):
        chat(thread, request=text, inputs={'story_context': QA})
    events = stream(request='둘 고침', conversation={'threadId': thread, 'scope': ME}, fromTurn=1,
                    inputs={'story_context': QA})
    assert events[-1][1]['status'] == 'completed'
    assert [t.request for t in conversation('history', thread, ME).turns] == ['하나', '둘 고침']
    stream(request='처음부터', conversation={'threadId': thread, 'scope': ME}, fromTurn=0, inputs={'story_context': QA})
    history = conversation('history', thread, ME)
    assert ([t.request for t in history.turns], history.title) == (['처음부터'], '처음부터')


def test_edit_needs_an_existing_turn(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chat(thread, inputs={'story_context': QA})
    events = stream(conversation={'threadId': thread, 'scope': ME}, fromTurn=5, inputs={'story_context': QA})
    assert events == [('error', {'message': service.CONVERSATION_NOT_FOUND_MESSAGE})]


# 답변 좋아요·싫어요(#560): 정본은 그 턴의 feedback이고, 턴 trace가 있으면 Langfuse 점수를 맞춘다.
def scores(monkeypatch) -> list:
    sent = []
    monkeypatch.setattr(service.tracing, 'feedback', lambda run_id, value: sent.append((run_id, value)))
    return sent


def test_feedback_is_kept_on_the_turn_until_it_is_cleared(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    for text in ('하나', '둘'):
        chat(thread, request=text, inputs={'story_context': QA})
    sent = scores(monkeypatch)
    conversation('feedback', thread, ME, 1, 'down')
    history = conversation('history', thread, ME)
    assert ([t.feedback for t in history.turns], history.title) == ([None, 'down'], '하나')
    conversation('feedback', thread, ME, 1, None)
    assert [t.feedback for t in conversation('history', thread, ME).turns] == [None, None]
    assert sent == []  # 추적이 꺼진 턴(runId 없음)은 저장만 한다


def test_rating_an_older_conversation_keeps_its_place_and_time_in_the_list(monkeypatch):
    fake_agents(monkeypatch, plan('story_context'))
    first, second = str(uuid4()), str(uuid4())
    chat(first, request='카이의 목표는?', inputs={'story_context': QA})
    chat(second, request='길드 규칙은?', inputs={'story_context': QA})
    before = conversation('sessions', ME)
    conversation('feedback', first, ME, 0, 'up')
    assert conversation('sessions', ME) == before


def test_feedback_of_a_traced_turn_is_sent_as_its_score(monkeypatch):
    thread = str(uuid4())
    reply = {'status': 'completed', 'runId': 'trace-1', 'message': '답', 'steps': [], 'missingInputs': []}
    asyncio.run(service.CHAT.aupdate_state(service._config(thread, ME),
                                          {'scope': ME, 'turns': [{'request': '질문', 'qa': None, 'reply': reply}]}, as_node='summarize'))
    sent = scores(monkeypatch)
    conversation('feedback', thread, ME, 0, 'up')
    conversation('feedback', thread, ME, 0, None)
    assert sent == [('trace-1', 'up'), ('trace-1', None)]


def test_feedback_needs_a_saved_turn_of_the_scope_and_a_finished_run(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chat(thread, inputs={'story_context': QA})
    for target, scope, index in ((thread, OTHER, 0), (str(uuid4()), ME, 0), (thread, ME, 1), (thread, ME, -1)):
        with pytest.raises(service.ConversationNotFound):
            conversation('feedback', target, scope, index, 'up')
    fake_agents(monkeypatch, plan('research'))
    chat(thread)  # 입력을 기다리며 멈춘다
    with pytest.raises(service.ConversationBusy):
        conversation('feedback', thread, ME, 0, 'up')


def test_deleting_or_editing_a_later_turn_keeps_the_feedback_of_earlier_turns(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    for text in ('하나', '둘', '셋'):
        chat(thread, request=text, inputs={'story_context': QA})
    for index, value in ((0, 'up'), (1, 'down'), (2, 'down')):
        conversation('feedback', thread, ME, index, value)
    conversation('truncate', thread, ME, 2)
    assert [(t.request, t.feedback) for t in conversation('history', thread, ME).turns] == [('하나', 'up'), ('둘', 'down')]
    stream(request='둘 고침', conversation={'threadId': thread, 'scope': ME}, fromTurn=1, inputs={'story_context': QA})
    assert [(t.request, t.feedback) for t in conversation('history', thread, ME).turns] == [('하나', 'up'), ('둘 고침', None)]


def slow_first_read(monkeypatch):
    """첫 상태 읽기 뒤에 틈을 둔다. 먼저 읽은 쪽이 쓰기 전에 같은 대화의 다른 변경이 이 틈에 끝나면 그 변경을 덮는다."""
    read, reads = service.CHAT.aget_state, []

    async def read_then_wait(*args, **kwargs):
        first = not reads
        reads.append(args)
        snapshot = await read(*args, **kwargs)
        if first:
            await asyncio.sleep(0.1)
        return snapshot

    monkeypatch.setattr(service.CHAT, 'aget_state', read_then_wait)


def saved(thread, *requests):
    for text in requests:
        chat(thread, request=text, inputs={'story_context': QA})


def together(*calls):
    """같은 대화의 변경을 엇갈려 실행한다. 오류는 삼키지 않는다(삼키면 한쪽만 돌아도 결과가 맞아 통과한다)."""
    async def all_of():
        await asyncio.gather(*calls)
    asyncio.run(all_of())


def test_a_rating_that_read_a_turn_before_it_was_deleted_does_not_bring_it_back(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    saved(thread, '하나', '둘')
    slow_first_read(monkeypatch)
    together(service.feedback(thread, ME, 1, 'up'), service.truncate(thread, ME, 1))
    assert [t.request for t in conversation('history', thread, ME).turns] == ['하나']


def test_a_rating_that_read_a_conversation_before_it_was_deleted_does_not_bring_it_back(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    saved(thread, '하나', '둘')
    slow_first_read(monkeypatch)
    together(service.feedback(thread, ME, 1, 'up'), service.delete(thread, ME))
    # 평가가 삭제 뒤에 쓰면 scope 없는 checkpoint로 지운 턴이 저장소에 되살아난다(목록·이력에는 안 보여도 남는다).
    assert asyncio.run(service.CHAT.aget_state(service._config(thread, ME))).values == {}


def test_an_edit_that_read_the_turns_before_they_were_deleted_does_not_bring_them_back(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    saved(thread, '하나', '둘', '셋')
    history, slowed = service.CHAT.aget_state_history, []

    async def wait_then_history(*args, **kwargs):  # 메시지 수정이 턴을 읽은 뒤 갈라지기 전의 틈
        if not slowed:
            slowed.append(args)
            await asyncio.sleep(0.1)
        async for past in history(*args, **kwargs):
            yield past

    monkeypatch.setattr(service.CHAT, 'aget_state_history', wait_then_history)
    edit = OrchestrationRequest(request='셋 고침', conversation={'threadId': thread, 'scope': ME}, fromTurn=2)
    together(service._target(edit), service.truncate(thread, ME, 1))  # 셋을 고치려고 읽은 사이 둘부터 지운다
    assert [t.request for t in conversation('history', thread, ME).turns] == ['하나']


# 체크포인트 전용 DB(#337): Core·Content가 쓰는 DB와 섞이지 않게 AI가 시작할 때 storyfork_ai를 준비한다.
URL = 'postgresql://writer:secret@postgres:5432/storyfork_ai'


class FakeServer:
    """AsyncConnection.connect 대역. 접속 정보와 실행한 SQL을 남긴다."""

    def __init__(self, exists=False, create_error=None):
        self.exists, self.create_error, self.connected, self.queries = exists, create_error, [], []

    async def connect(self, conninfo, **kwargs):
        self.connected.append((conninfo, kwargs))
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def execute(self, query, params=None):
        self.queries.append((query, params))
        if 'create database' in repr(query).lower() and self.create_error:
            raise self.create_error
        return self

    async def fetchone(self):
        return (1,) if self.exists else None


def test_missing_checkpoint_database_is_created_from_the_maintenance_database(monkeypatch):
    server = FakeServer()
    monkeypatch.setattr(service.AsyncConnection, 'connect', server.connect)
    asyncio.run(service.ensure_database(URL))
    (conninfo, kwargs), = server.connected
    assert 'dbname=postgres' in conninfo and 'storyfork_ai' not in conninfo and kwargs == {'autocommit': True}
    assert server.queries[0][1] == ('storyfork_ai',)
    assert 'storyfork_ai' in repr(server.queries[1][0]) and 'create database' in repr(server.queries[1][0]).lower()


def test_existing_checkpoint_database_is_left_alone(monkeypatch):
    server = FakeServer(exists=True)
    monkeypatch.setattr(service.AsyncConnection, 'connect', server.connect)
    asyncio.run(service.ensure_database(URL))
    assert len(server.queries) == 1


def test_database_created_meanwhile_by_another_instance_is_fine(monkeypatch):
    server = FakeServer(create_error=service.errors.DuplicateDatabase())
    monkeypatch.setattr(service.AsyncConnection, 'connect', server.connect)
    asyncio.run(service.ensure_database(URL))


def test_missing_create_privilege_fails_with_the_manual_step(monkeypatch):
    server = FakeServer(create_error=service.errors.InsufficientPrivilege())
    monkeypatch.setattr(service.AsyncConnection, 'connect', server.connect)
    with pytest.raises(service.CheckpointDatabaseMissing, match='storyfork_ai'):
        asyncio.run(service.ensure_database(URL))

def test_tools_run_before_the_approval_so_retrieval_uses_the_token_of_the_turn(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('writing_editing', 'story_context'))
    writer(monkeypatch)
    pending = write_turn(thread, request='고친 뒤 설명해줘', target=TARGET,
                         scope={'scopeToken': 'old.token'}, inputs={'writing_editing': PATCH})
    assert pending.awaitingApproval == 'writing_editing'

    done = write_turn(thread, resume={'approved': True, 'scope': {'scopeToken': 'fresh.token'}})

    assert done.status == 'completed'
    assert [(c[1][0].scopeToken, c[1][1]) for c in calls if c[0] == 'retrieval'] == [('old.token', '고친 뒤 설명해줘')]

def test_failed_first_edit_keeps_existing_history(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chat(thread, request='기존 질문', inputs={'story_context': QA})
    def fail_route(*_):
        raise IntentFailure()

    monkeypatch.setattr(service.intent, 'judge', fail_route)

    events = stream(request='새 질문', conversation={'threadId': thread, 'scope': ME},
                    fromTurn=0, inputs={'story_context': QA})

    assert events[-1][0] == 'error'
    assert [turn.request for turn in conversation('history', thread, ME).turns] == ['기존 질문']

def test_approval_response_names_the_original_target_episode(monkeypatch):
    fake_agents(monkeypatch, plan('writing_editing'))
    result = write_turn(str(uuid4()), request='고쳐줘', target=TARGET, inputs={'writing_editing': PATCH})

    assert result.approvalEpisode == TARGET['episode']

@pytest.mark.parametrize(('target', 'basis'), [
    ({**TARGET, 'baseEpisode': 2, 'episodeVersionId': 'r2'}, {'episode': 2, 'episodeVersionId': 'r2'}),
    ({**TARGET, 'episodeVersionId': 'r3'}, {'episode': 3, 'episodeVersionId': 'r3'}),
    (TARGET, None),  # 판본을 저장하기 전에 멈춘 턴(#668)
])
@pytest.mark.parametrize('waits_for', ['input', 'approval', 'scene'])
def test_every_wait_hands_back_the_basis_of_the_stopped_turn(monkeypatch, waits_for, target, basis):
    fake_agents(monkeypatch, plan({'input': 'research', 'approval': 'writing_editing', 'scene': 'character_simulation'}[waits_for]))
    fake_scene(monkeypatch)
    writer(monkeypatch)
    thread = str(uuid4())
    waiting = write_turn(thread, request=REQUEST, scope=SCOPE, target=target,
                         inputs={'writing_editing': PATCH} if waits_for == 'approval' else {})

    assert waiting.status == 'waiting'
    saved = conversation('history', thread, 'user:1/work:1').turns[-1].reply
    assert waiting.model_dump()['basis'] == saved.model_dump()['basis'] == basis


def test_resume_without_a_token_keeps_the_token_of_the_stopped_turn(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('research', 'story_context'))
    write_turn(thread, request='조사하고 설명해줘', scope={'scopeToken': 'old.token'}, target=TARGET)

    done = write_turn(thread, resume={'approved': True, 'inputs': {'research': WEB}})

    assert (done.status, done.basis) == ('completed', None)
    assert [(c[1][0].scopeToken, c[1][1]) for c in calls if c[0] == 'retrieval'] == [('old.token', '조사하고 설명해줘')]


def test_reediting_a_waiting_first_turn_still_replaces_old_history(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chat(thread, request='기존 질문', inputs={'story_context': QA})
    waiting = chat(thread, request='입력 대기', fromTurn=0)
    assert waiting.status == 'waiting'

    history = conversation('history', thread, ME)
    assert [turn.request for turn in history.turns] == ['입력 대기']
    chat(thread, request='다시 수정', fromTurn=0, inputs={'story_context': QA})
    assert [turn.request for turn in conversation('history', thread, ME).turns] == ['다시 수정']


# Router가 되물은 뒤 작가가 CLARIFY_MESSAGE의 기능 보기 이름으로 답하면 모델이 다시 분류하지 않고 그 기능으로 확정한다.
# 이번 턴이 실행하는 요청은 되물음을 받은 직전 요청이고, 대화 기록에는 작가가 보낸 글이 남는다.
VAGUE = '5화를 흐름 모드로 시뮬레이션해줘. 등장인물은 길동과 길현이야.'
CLARIFY = plan(status='clarify')


def test_a_capability_name_answering_the_router_clarify_runs_the_earlier_request_as_that_feature(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, CLARIFY)
    fake_main(monkeypatch, answer=CLARIFY_MESSAGE)  # 옛 대화 기록의 고정 확인 질문(CLARIFY_MESSAGE)을 메인이 그대로 답한 턴
    asked = write_turn(thread, request=VAGUE, scope=SCOPE, target=TARGET)
    assert (asked.status, asked.message) == ('clarify', CLARIFY_MESSAGE)
    calls = fake_agents(monkeypatch, plan('character_simulation'))
    fake_scene(monkeypatch)
    writer(monkeypatch)
    answered = write_turn(thread, request='인물 시뮬레이션', scope=SCOPE, target=TARGET)
    assert (answered.status, answered.awaitingScene) == ('waiting', 'character_simulation')
    assert names(calls) == ['judge', 'sim_plan', 'retrieval']
    assert calls[0][1] == (VAGUE, 'character_simulation', [], [])  # operation 경로(가드레일만)로 되물음을 받은 요청을 확정
    assert calls[1][1][0] == VAGUE  # 시뮬레이션 계획도 그 요청으로 세운다
    assert calls[2][1][1] == VAGUE  # 장면이 읽는 원고 발췌의 검색어도 그 요청이다
    history = asyncio.run(service.history(thread, 'user:1/work:1'))
    assert [t.request for t in history.turns] == [VAGUE, '인물 시뮬레이션']  # 대화 기록에는 작가가 보낸 글


def test_the_clarified_request_does_not_leak_into_the_next_turn(monkeypatch, fake_encoder):
    fake_encoder()
    thread = str(uuid4())
    fake_agents(monkeypatch, CLARIFY)
    fake_main(monkeypatch, answer=CLARIFY_MESSAGE)
    write_turn(thread, request='길드 규칙은?', scope=SCOPE, target=TARGET)
    calls = fake_agents(monkeypatch, plan('story_context'))
    linked_world(monkeypatch, calls)
    result = write_turn(thread, request='작품 질문', scope=SCOPE, target=TARGET)
    assert result.status == 'completed' and calls[-1][0] == 'story_context'
    assert calls[-1][1][0].question == '길드 규칙은?'
    write_turn(thread, request='다른 질문은?', scope=SCOPE, target=TARGET)
    assert [c[1][0].question for c in calls if c[0] == 'story_context'] == ['길드 규칙은?', '다른 질문은?']
    assert [t['request'] for t in [c[1][3] for c in calls if c[0] == 'judge'][-1]] == ['길드 규칙은?', '작품 질문']


def test_a_capability_name_is_ordinary_text_unless_the_router_just_asked(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chat(thread, request='카이의 목표는?', inputs={'story_context': QA})
    calls = fake_agents(monkeypatch, plan('writing_editing'))
    chat(thread, request='기획·집필·수정', inputs={'writing_editing': PATCH})
    assert calls[0][1][:3] == ('기획·집필·수정', None, []) and [t['request'] for t in calls[0][1][3]] == ['카이의 목표는?']


def test_a_simulation_clarify_is_not_a_router_clarify(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('character_simulation'), drafted=SimulationPlan(mode='flow', beats=['성문 대면']))
    assert write_turn(thread, request='장면 시뮬레이션', scope=SCOPE, target=TARGET).status == 'clarify'
    calls = fake_agents(monkeypatch, plan('writing_editing'))
    write_turn(thread, request='기획·집필·수정', target=TARGET, inputs={'writing_editing': PATCH})
    assert calls[0][1][:3] == ('기획·집필·수정', None, []) and [t['request'] for t in calls[0][1][3]] == ['장면 시뮬레이션']


def test_an_explicit_operation_wins_over_a_clarify_answer(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, CLARIFY)
    chat(thread, request=VAGUE)
    calls = fake_agents(monkeypatch, plan('story_context'))
    chat(thread, request='기획·집필·수정', operation='story_context', inputs={'story_context': QA})
    assert calls[0][1][:3] == ('기획·집필·수정', 'story_context', []) and [t['request'] for t in calls[0][1][3]] == [VAGUE]


def test_cancelling_the_finding_pick_runs_no_edit(monkeypatch):
    thread = str(uuid4())
    calls = conditional(monkeypatch, found('서윤은 웃엇다.'), found('바람이 차가왔다.'))
    write_turn(thread, request='검수하고 틀리면 고쳐줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    done = write_turn(thread, resume={'approved': False})
    assert done.status == 'cancelled' and 'patch' not in names(calls)


def test_malformed_draft_read_fails_the_edit_step_instead_of_the_run(monkeypatch):
    conditional(monkeypatch, found('서윤은 웃엇다.'))
    monkeypatch.setattr(tools.content_mcp, 'call', lambda tool, args: {})
    result = write_turn(str(uuid4()), request='검수하고 틀리면 고쳐줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    assert result.status == 'failed' and result.steps[1].error == tools.BAD_DRAFT


def test_finding_pick_without_a_review_fails_the_edit_without_a_model_call(monkeypatch):
    calls = fake_agents(monkeypatch, plan('writing_editing'))
    result = run('고쳐줘', inputs={'writing_editing': {'fix': 0}})
    assert result.status == 'failed' and result.steps[0].error == tools.BAD_FIX
    assert names(calls) == ['judge']



def writing_step(task):
    return Step('writing_editing', task=task)


def test_plan_only_returns_beat_plans_with_allowed_context_and_never_asks_to_write(monkeypatch):
    calls = fake_agents(monkeypatch, plan(writing_step('plan')))
    applied = writer(monkeypatch)
    result = write_turn(str(uuid4()), request='11화 전개만 짜줘', target={**TARGET, 'episode': 5, 'baseEpisode': 3})
    assert result.status == 'completed' and result.awaitingApproval is None
    assert result.steps[0].result.plans[0].title == BEAT.title
    assert names(calls) == ['judge', 'mcp', 'mcp', 'mcp', 'writing_plan'] and applied == []
    # 허용 문맥은 Content가 근거 회차(지식 상한)까지 확인한 것이다. 반영 회차 5화를 기획한다. 설정은 WorldStudio로 바꾼다(#523): 연결 세계관이 없어 비어 있다. 옛 설정은 Content에서 뺀다(#602).
    assert calls[1][1] == ('work_context_read', {'id': 'work', 'episode': 3, 'query': '11화 전개만 짜줘', 'includeSettings': False})
    sent = calls[4][1][0]
    assert (sent.episodeNumber, sent.request) == (5, '11화 전개만 짜줘') and json.loads(sent.context) == {**CONTEXT, 'settings': []}


def test_draft_without_a_plan_plans_and_writes_in_one_step_then_waits_for_approval(monkeypatch):
    calls = fake_agents(monkeypatch, plan(writing_step('draft'), 'manuscript_review'))
    applied = writer(monkeypatch)
    result = write_turn(str(uuid4()), request='11화를 기획하고 써서 검수해줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    assert (result.status, result.awaitingApproval) == ('waiting', 'writing_editing')
    assert [(s.feature, s.status) for s in result.steps] == [('writing_editing', 'completed'), ('manuscript_review', 'completed')]
    assert result.steps[0].result.plan == BEAT and names(calls) == ['judge', 'mcp', 'mcp', 'mcp', 'mcp', 'plan_and_draft', 'manuscript_review'] and applied == []


@pytest.mark.parametrize('task, text, selection', [
    ('draft', '🧭 그는 웃었다.\n\n선장은 항구에 내렸다.', None),
    ('patch', '🧭 그는 차갑게 웃었다.', {'start': 3, 'end': 10}),
])
def test_same_turn_review_checks_writing_candidate_and_approval_checks_its_revision(monkeypatch, task, text, selection):
    from app.manuscript_review import service as review_service
    from manuscript_review.stubs import fake_agent, finding

    real_review = review_service.review_candidate
    check = Step('manuscript_review', check=None if task == 'draft' else 'mechanical')
    fake_agents(monkeypatch, plan([writing_step(task), check], check))
    monkeypatch.setattr(review_service, 'review_candidate', real_review)
    quote = '항구에 내렸다.' if task == 'draft' else '차갑게 웃었다.'
    seen = fake_agent(monkeypatch, finding(quote))
    before = {'title': '3화', 'body': '🧭 그는 웃었다.', 'revision': 4}
    mcp_calls = []

    def content(tool, args):
        mcp_calls.append(tool)
        return CONTEXT if tool == 'work_context_read' else NO_WORLD.get(tool, {'draft': dict(before)})

    monkeypatch.setattr(tools.content_mcp, 'call', content)
    thread = str(uuid4())
    opened = write_turn(thread, request='집필한 후보를 맞춤법 검수해 줘', target=TARGET,
                        inputs={'writing_editing': PATCH} if task == 'patch' else {})
    if task == 'draft':
        assert opened.status == 'waiting' and opened.missingInputs == ['manuscript_review']
        before.update(body='검수 대기 중에 저장된 새 초안', revision=5)
        opened = write_turn(thread, resume={'approved': True, 'inputs': {'manuscript_review': REVIEW}})
    assert opened.status == 'waiting' and opened.awaitingApproval == 'writing_editing'
    assert [s.feature for s in opened.steps] == ['writing_editing', 'manuscript_review']
    assert seen['draft'] == text and mcp_calls.count('episode_read') == 1
    review = opened.steps[1].result
    assert review.revision == 4 and review.candidate.model_dump() == {'selection': selection}
    found = review.findings[0]
    assert found.start == len(text[:text.index(quote)].encode('utf-16-le')) // 2
    assert 'episode_update_draft' not in mcp_calls

    before['revision'] += 1
    final = write_turn(thread, resume={'approved': True})
    assert final.status == 'failed' and final.steps[0].applied is None
    assert 'episode_update_draft' not in mcp_calls


def test_failed_candidate_review_does_not_let_approval_apply_against_a_newer_draft(monkeypatch):
    from app.manuscript_review.errors import ReviewFailure

    fake_agents(monkeypatch, plan('writing_editing', Step('manuscript_review', check='mechanical')),
                fail={'manuscript_review': ReviewFailure(503, '검수 실패')})
    draft = {'title': '3화', 'body': '원래 초안', 'revision': 4}

    def content(tool, args):
        assert tool != 'episode_update_draft'
        return CONTEXT if tool == 'work_context_read' else NO_WORLD.get(tool, {'draft': dict(draft)})

    monkeypatch.setattr(tools.content_mcp, 'call', content)
    thread = str(uuid4())
    waiting = write_turn(thread, request='쓰고 검수해 줘', target=TARGET)
    assert waiting.awaitingApproval == 'writing_editing' and waiting.steps[1].status == 'failed'
    draft['revision'] = 5
    done = write_turn(thread, resume={'approved': True})
    assert done.steps[0].status == 'failed' and done.steps[0].applied is None


def test_failed_writing_allows_only_the_planned_review_of_the_saved_draft(monkeypatch):
    from app.writing.errors import WritingFailure
    from manuscript_review.stubs import fake_agent

    real_review = tools.manuscript_review.review
    check = Step('manuscript_review', check='mechanical')
    calls = fake_agents(monkeypatch, plan('writing_editing', [check, 'story_context']),
                        fail={'plan_and_draft': WritingFailure(503, '집필 실패')})
    monkeypatch.setattr(tools.manuscript_review, 'review', real_review)
    seen = fake_agent(monkeypatch)
    monkeypatch.setattr(tools.content_mcp, 'call', lambda tool, args: {'draft': {'title': '3화', 'body': '원문', 'revision': 4}}
                        if tool == 'episode_read' else NO_WORLD.get(tool, CONTEXT))
    response = run('쓰고 검수해 줘', target=TARGET, scope=SCOPE)
    assert response.status == 'failed'
    assert [(s.feature, s.status) for s in response.steps] == [('writing_editing', 'failed'), ('manuscript_review', 'completed')]
    assert calls.main[1]['tools'] == ['ask_manuscript_review']
    assert seen['draft'] == '원문' and response.steps[1].result.candidate is None
    assert names(calls) == ['judge', 'retrieval', 'plan_and_draft']


def test_author_plan_still_wins_and_gets_the_allowed_context(monkeypatch):
    calls = fake_agents(monkeypatch, plan(writing_step('draft')))
    run('써줘', target=TARGET, inputs={'writing_editing': DRAFT})
    assert names(calls) == ['judge', 'mcp', 'mcp', 'mcp', 'draft'] and json.loads(calls[4][1][0].context) == {**CONTEXT, 'settings': []}


# 채팅 구간 입력(#497): Content가 구간만 검증해 patch로 바꿔 보내므로 허용 문맥은 AI가 Content MCP로 채운다.
def test_a_patch_input_without_context_gets_the_allowed_context_the_instruction_as_query(monkeypatch):
    calls = fake_agents(monkeypatch, plan(writing_step('patch')))
    run('다듬어줘', target=TARGET, inputs={'writing_editing': RANGE_PATCH})
    assert names(calls) == ['judge', 'mcp', 'mcp', 'mcp', 'patch']
    assert calls[1][1] == ('work_context_read', {'id': 'work', 'episode': 3, 'query': '더 차갑게', 'includeSettings': False})
    assert json.loads(calls[4][1][0].context) == {**CONTEXT, 'settings': []}


def test_a_patch_input_that_already_has_context_never_reads_it_again(monkeypatch):
    calls = fake_agents(monkeypatch, plan(writing_step('patch')))
    run('다듬어줘', target=TARGET, inputs={'writing_editing': PATCH})
    assert names(calls) == ['judge', 'patch'] and calls[1][1][0].context == '허용 문맥'


# Writing의 설정 근거는 Q&A·Review와 같은 WorldStudio다(#523). work_context_read의 settings(옛 설정 문서)는 버린다.
WRITING_WORLD = {'worldId': 'w', 'relationships': [{'id': 'r1', 'sourceCardId': 'k', 'targetCardId': 'g', 'label': '수호'}], 'cards': [
    {'id': 'k', 'title': '카엘', 'body': '북문을 지키는 기사', 'cardType': 'character', 'lifecycle': 'active'},
    {'id': 'g', 'title': '성문', 'body': '북쪽 성문', 'cardType': 'location', 'lifecycle': 'active'},
    {'id': 'f', 'title': '비밀 창고', 'body': '5화에 공개', 'cardType': 'location', 'lifecycle': 'active', 'semanticMetadata': {'revealFromEpisode': 5}}]}


def linked_writing_world(monkeypatch, calls, read=WRITING_WORLD, fail=None):
    def call(tool, args):
        calls.append(('mcp', (tool, args), {}))
        if tool == 'world_studio_read' and fail:
            raise fail
        return {'world_studio_list': [{'worldId': 'w', 'linkedWorkId': 'work'}], 'world_studio_read': read}.get(tool, CONTEXT)
    monkeypatch.setattr(tools.content_mcp, 'call', call)


def test_writing_context_replaces_the_old_settings_with_the_worldstudio_cards_known_at_the_basis_episode(monkeypatch):
    calls = fake_agents(monkeypatch, plan(writing_step('plan')))
    linked_writing_world(monkeypatch, calls)
    result = write_turn(str(uuid4()), request='전개 짜줘', target={**TARGET, 'episode': 5, 'baseEpisode': 3})
    assert ('mcp', ('world_studio_read', {'id': 'w', 'episode': '3'}), {}) in calls
    sent = json.loads(next(args[0] for name, args, _ in calls if name == 'writing_plan').context)
    assert [s['ref'] for s in sent['settings']] == ['card:k', 'card:g', 'relation:r1']  # 5화에 공개되는 카드 f는 근거 회차(3화)에 없다
    assert '항구' not in json.dumps(sent, ensure_ascii=False) and sent['title'] == CONTEXT['title']
    assert result.steps[0].result.gaps == []


@pytest.mark.parametrize('task, called', [('plan', 'writing_plan'), ('draft', 'plan_and_draft')])
def test_writing_without_a_world_runs_with_no_settings_and_tells_the_author(monkeypatch, task, called):
    calls = fake_agents(monkeypatch, plan(writing_step(task)))
    result = write_turn(str(uuid4()), request='전개 짜줘', target=TARGET)
    assert json.loads(next(args[0] for name, args, _ in calls if name == called).context)['settings'] == []
    assert (result.steps[0].status, result.steps[0].result.gaps) == ('completed', [tools.NO_WORLD_SETTINGS])


def test_the_no_world_gaps_of_writing_and_qa_point_to_the_world_tab():
    for gap in (tools.NO_WORLD_SETTINGS, story_qa.NO_WORLD):
        assert gap.endswith('작품 관리의 세계관 탭에서 원고로 세계관을 만들거나 내 세계관을 연결할 수 있어요.')


def test_a_world_without_settings_known_yet_writes_without_a_notice(monkeypatch):
    calls = fake_agents(monkeypatch, plan(writing_step('plan')))
    linked_writing_world(monkeypatch, calls, read={**WRITING_WORLD, 'cards': WRITING_WORLD['cards'][2:], 'relationships': []})
    result = write_turn(str(uuid4()), request='전개 짜줘', target=TARGET)
    assert (result.steps[0].status, result.steps[0].result.gaps) == ('completed', [])


@pytest.mark.parametrize('fail, read, error', [
    (ContentMcpFailure(503, 'Content MCP를 호출할 수 없습니다.'), WRITING_WORLD, 'Content MCP를 호출할 수 없습니다.'),
    (None, {'worldId': 'w', 'cards': 'x'}, tools.BAD_WORLD),
])
def test_a_failed_or_unreadable_world_fails_the_writing_step_instead_of_writing_without_settings(monkeypatch, fail, read, error):
    calls = fake_agents(monkeypatch, plan(writing_step('plan')))
    linked_writing_world(monkeypatch, calls, read=read, fail=fail)
    result = write_turn(str(uuid4()), request='전개 짜줘', target=TARGET)
    assert (result.status, result.steps[0].error) == ('failed', error)
    assert 'writing_plan' not in names(calls)


def test_an_unreadable_work_context_fails_the_writing_step_instead_of_crashing_the_run(monkeypatch):
    calls = fake_agents(monkeypatch, plan(writing_step('plan')))
    monkeypatch.setattr(tools.content_mcp, 'call', lambda tool, args: NO_WORLD.get(tool, ['not', 'an', 'object']))
    result = write_turn(str(uuid4()), request='전개 짜줘', target=TARGET)
    assert (result.status, result.steps[0].status) == ('failed', 'failed') and 'writing_plan' not in names(calls)


@pytest.mark.parametrize('task', ['plan', 'draft'])
def test_the_main_agent_is_told_the_writing_notice_so_the_answer_can_pass_it_on(monkeypatch, task):
    calls = fake_agents(monkeypatch, plan(writing_step(task)))
    write_turn(str(uuid4()), request='전개 짜줘', target=TARGET)
    sent = json.loads(next(m for m in calls.main[-1]['messages'] if m.type == 'tool').content)
    assert sent['gaps'] == [tools.NO_WORLD_SETTINGS]


def test_planning_without_a_target_fails_the_step(monkeypatch):
    calls = fake_agents(monkeypatch, plan(writing_step('plan')))
    result = run('전개 짜줘')
    assert result.status == 'failed' and result.steps[0].error == tools.NO_WRITING_TARGET
    assert names(calls) == ['judge']


def test_patch_task_without_selection_still_waits_for_input(monkeypatch):
    fake_agents(monkeypatch, plan(writing_step('patch')))
    thread = str(uuid4())
    result = chat(thread, target=TARGET)
    assert (result.status, result.missingInputs) == ('waiting', ['writing_editing'])
    # 구간 카드와 Content의 구간 검증은 열린 회차가 아니라 멈춘 턴의 반영 회차를 쓴다(#635)
    assert result.approvalEpisode == TARGET['episode']
    assert conversation('history', thread, 'user:1/work:1').turns[-1].reply.approvalEpisode == TARGET['episode']


UNSUPPORTED = '요청에 아직 실행할 수 없는 작업이 있어 아무 작업도 실행하지 않았어요.'  # 미구현 기능을 판정하던 때의 고정 문구(옛 기록에만 남는다)


@pytest.mark.parametrize('merged', ['story_development', 'world_plot'])
def test_a_reply_recorded_before_a_feature_was_merged_or_removed_still_loads(merged):
    # #387 전 대화에는 story_development, World Agent 전 대화에는 world_plot 미구현 응답이 남아 있다. 이력을 다시 읽을 때 형식 오류가 되면 안 된다.
    old = {'status': 'unsupported', 'message': UNSUPPORTED, 'unsupported': [merged],
           'steps': [{'feature': merged, 'when': 'always', 'status': 'not_started'}]}
    reply = ChatTurn(request='11화 사건을 추천해줘', reply=old).reply  # 없앤 unsupported 목록 키가 남아 있어도 읽는다(#545)
    assert (reply.status, reply.steps[0].feature) == ('unsupported', merged)


def test_a_reply_recorded_with_the_world_review_step_before_the_world_agent_still_loads_with_its_findings():
    old = {'status': 'completed', 'message': '지적이 있어요.', 'steps': [
        {'feature': 'world_review', 'when': 'always', 'status': 'completed', 'result': WORLD_REVIEW.model_dump(mode='json')}]}
    [step] = ChatTurn(request='설정 봐줘', reply=old).reply.steps
    assert (step.feature, step.task, step.result.findings[0].kind, step.result.findings[0].fix.text) == ('world_review', None, 'doc_role', '말이 짧다.')


def test_allowed_context_over_the_limit_fails_the_step_instead_of_breaking_the_run(monkeypatch):
    calls = fake_agents(monkeypatch, plan(writing_step('plan')))
    monkeypatch.setattr(tools.content_mcp, 'call', lambda tool, args: NO_WORLD.get(tool, {'draft': '가' * 60001}))
    result = write_turn(str(uuid4()), request='전개 짜줘', target=TARGET)
    assert result.status == 'failed' and result.steps[0].error == tools.CONTEXT_TOO_LONG
    assert 'writing_plan' not in names(calls)


def _bulky_world():
    """한도(60,000자)를 넘는 가짜 세계관. 요청에 나오는 흰할만·그 관계, 이후 회차 카드, 무관한 긴 카드."""
    who = {'id': 'who', 'title': '흰할만', 'body': '북방의 기사.', 'cardType': 'character', 'lifecycle': 'active',
           'semanticMetadata': {'characterDocs': {'soul': '과묵하다.', 'goal': '북방을 지킨다.',
                                                  'episodes': {'1': '1화에 왔다.', '200': '200화의 배신.'}}}}
    ally = {'id': 'ally', 'title': '나루', 'body': '흰할만의 동료.', 'cardType': 'character', 'lifecycle': 'active'}
    later = {'id': 'later', 'title': '미래성', 'body': 'SPOILER_FUTURE_CARD', 'cardType': 'location', 'lifecycle': 'active',
             'semanticMetadata': {'revealFromEpisode': 200}}
    pads = [{'id': f'pad{i}', 'title': f'배경{i}', 'body': '무관한 설정. ' + ('가' * 2000), 'cardType': 'location', 'lifecycle': 'active'}
            for i in range(40)]
    rels = [{'id': 'rw', 'sourceCardId': 'who', 'targetCardId': 'ally', 'label': '동료'},
            {'id': 'rlater', 'sourceCardId': 'who', 'targetCardId': 'later', 'label': '비밀'}]
    return {'worldId': 'w', 'cards': [who, ally, later, *pads], 'relationships': rels}


def test_a_large_world_keeps_the_most_relevant_settings_under_the_limit(monkeypatch, fake_encoder):
    fake_encoder()
    calls = fake_agents(monkeypatch, plan(writing_step('plan')))
    linked_writing_world(monkeypatch, calls, read=_bulky_world())
    result = write_turn(str(uuid4()), request='133화 작성으로 흰할만 IF 가 있나', target=TARGET)
    assert result.status == 'completed' and result.steps[0].error != tools.CONTEXT_TOO_LONG
    sent = json.loads(next(args[0] for name, args, _ in calls if name == 'writing_plan').context)
    refs = [s['ref'] for s in sent['settings']]
    assert 'card:who' in refs and 'relation:rw' in refs
    assert 'card:later' not in refs and 'card:pad0' in refs and 'card:pad39' not in refs
    blob = json.dumps(sent, ensure_ascii=False)
    assert '200화의 배신' not in blob and 'SPOILER_FUTURE_CARD' not in blob
    assert len(next(args[0] for name, args, _ in calls if name == 'writing_plan').context) <= 60000
    assert result.steps[0].result.gaps == [f'세계관이 커서 요청과 관련된 설정 {len(sent["settings"])}개만 참고했어요.']


@pytest.mark.parametrize(('error', 'message'), [
    (RuntimeError('model failure'), '로컬 원고 임베딩을 실행할 수 없습니다.'),
    (ValueError('input limit'), '원고 임베딩 입력 한도 초과'),
])
@pytest.mark.parametrize('feature', ['writing_editing', 'manuscript_review'])
def test_large_world_encoder_failure_is_a_failed_step(monkeypatch, fake_encoder, feature, error, message):
    encoder = fake_encoder()
    monkeypatch.setattr(encoder, 'encode', lambda texts: (_ for _ in ()).throw(error))
    real_review = tools.manuscript_review.review
    step = writing_step('plan') if feature == 'writing_editing' else Step('manuscript_review', check='semantic')
    calls = fake_agents(monkeypatch, plan(step))
    monkeypatch.setattr(tools.manuscript_review, 'review', real_review)
    monkeypatch.setattr(tools.manuscript_review.agent, 'review', lambda *args: pytest.fail('실패한 문맥으로 검수하지 않는다'))

    def call(tool, args):
        calls.append(('mcp', (tool, args), {}))
        return {'world_studio_list': [{'worldId': 'w', 'linkedWorkId': 'work'}], 'world_studio_read': _bulky_world(),
                'episode_read': {'draft': {'body': '흰할만은 웃었다.', 'revision': 4}},
                'work_manuscript_read': []}.get(tool, CONTEXT)

    monkeypatch.setattr(tools.content_mcp, 'call', call)
    result = write_turn(str(uuid4()), request='흰할만 검토', target=TARGET)
    assert result.status == 'failed' and result.steps[0].status == 'failed' and result.steps[0].error == message
    assert 'writing_plan' not in names(calls)


def test_a_small_world_still_sends_every_visible_setting_without_a_trim_notice(monkeypatch):
    calls = fake_agents(monkeypatch, plan(writing_step('plan')))
    linked_writing_world(monkeypatch, calls)
    result = write_turn(str(uuid4()), request='전개 짜줘', target=TARGET)
    sent = json.loads(next(args[0] for name, args, _ in calls if name == 'writing_plan').context)
    assert [s['ref'] for s in sent['settings']] == ['card:k', 'card:g', 'relation:r1']
    assert result.steps[0].result.gaps == []


def test_manuscript_over_the_limit_still_fails_when_the_world_is_large(monkeypatch):
    calls = fake_agents(monkeypatch, plan(writing_step('plan')))

    def call(tool, args):
        calls.append(('mcp', (tool, args), {}))
        if tool == 'world_studio_list':
            return [{'worldId': 'w', 'linkedWorkId': 'work'}]
        if tool == 'world_studio_read':
            return _bulky_world()
        return {'title': '작품', 'draft': '가' * 60001}
    monkeypatch.setattr(tools.content_mcp, 'call', call)
    result = write_turn(str(uuid4()), request='133화 작성으로 흰할만 IF 가 있나', target=TARGET)
    assert result.status == 'failed' and result.steps[0].error == tools.CONTEXT_TOO_LONG
    assert 'writing_plan' not in names(calls)


def test_waiting_patch_step_carries_its_task_so_the_screen_does_not_ask_for_a_plan(monkeypatch):
    fake_agents(monkeypatch, plan(writing_step('patch')))
    result = chat(str(uuid4()), target=TARGET)
    assert [(s.feature, s.task) for s in result.steps] == [('writing_editing', 'patch')]


def test_a_follow_up_writing_turn_gets_the_latest_plan_alternatives_of_the_conversation(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan(writing_step('plan')))
    write_turn(thread, request='다음 화 전개를 두 가지 안으로 짜줘', target=TARGET)
    fake_agents(monkeypatch, plan('story_context'))
    write_turn(thread, request='길드 규칙은?', inputs={'story_context': QA})  # 사이에 다른 작업이 있어도 가장 최근 기획을 쓴다
    calls = fake_agents(monkeypatch, plan(writing_step('draft')))
    write_turn(thread, request='그 중 첫 번째 안으로 바로 써줘', target=TARGET)
    sent = next(args[0] for name, args, _ in calls if name == 'plan_and_draft')
    assert sent.previousPlans == [BEAT]


def test_the_first_planning_turn_has_no_previous_plans(monkeypatch):
    calls = fake_agents(monkeypatch, plan(writing_step('plan')))
    write_turn(str(uuid4()), request='전개 짜줘', target=TARGET)
    assert next(args[0] for name, args, _ in calls if name == 'writing_plan').previousPlans == []


# --- 요청 trace(DEC-55): 한 HTTP 요청 = 요청 루트 하나, 같은 턴의 resume은 그 턴의 trace에 붙는다 ---------------------------------

TURN_TARGET = {'workId': 'work-1', 'episode': 3}


def member_run(request='요청', **body):
    return asyncio.run(service.run(OrchestrationRequest(request=request, **body), bearer()))


def member_resume(thread, inputs=None):
    return member_run(None, conversation={'threadId': thread, 'scope': 'user:1/work:1'}, resume={'approved': True, 'inputs': inputs or {}})


def member_stream(request='요청', **body):
    async def collect():
        return [(e.event, e.data) async for e in service.stream(OrchestrationRequest(request=request, **body), bearer()) if e.event != 'activity']
    return asyncio.run(collect())


def requests_of(spans):
    return [s for s in spans() if s.name == 'orchestration']


def test_a_turn_request_carries_member_session_work_and_success_through_the_whole_trace(monkeypatch, spans):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    result = member_run(conversation={'threadId': thread, 'scope': 'user:1/work:1'}, target={**TURN_TARGET, 'fork': True},
                        inputs={'story_context': QA})
    [request] = requests_of(spans)
    found = attrs(request)
    assert (found['user.id'], found['session.id']) == (MEMBER, thread)
    assert (found['langfuse.trace.metadata.work_id'], found['langfuse.trace.metadata.fork']) == ('work-1', 'true')
    assert attrs(request)['langfuse.trace.tags'] == ['feature:orchestration'] and status_of(request) == 'success'
    assert format(request.context.trace_id, '032x') == result.runId  # 턴의 trace의 루트다
    # 요청 루트 아래의 모든 observation도 같은 회원·세션을 갖는다
    steps = [s for s in spans() if s.name in ('decision_guard', 'main_agent', 'step.story_context')]
    assert len(steps) == 4 and all(attrs(s)['user.id'] == MEMBER and attrs(s)['session.id'] == thread for s in steps)


def test_the_request_without_a_conversation_has_no_session(monkeypatch, spans):
    fake_agents(monkeypatch, plan('story_context'))
    member_run(inputs={'story_context': QA})
    [request] = requests_of(spans)
    assert 'session.id' not in request.attributes and 'langfuse.trace.metadata.work_id' not in request.attributes


@pytest.mark.parametrize('where, failure', [('judge', IntentFailure()), ('research', ResearchFailure(503, '웹 검색에 실패했습니다.'))])
def test_a_router_failure_or_a_failed_step_marks_the_turn_failed_on_the_root(monkeypatch, spans, where, failure):
    fake_agents(monkeypatch, plan('research'), fail={where: failure})
    with contextlib.suppress(IntentFailure):  # 판정 실패는 예외로 올라오고, 실패한 단계는 응답 status=failed다
        member_run(inputs={'research': WEB})
    [request] = requests_of(spans)
    assert status_of(request) == 'failed' and request.attributes['langfuse.observation.level'] == 'ERROR'  # 응답 status가 failed여도 루트는 ERROR다


def test_a_waiting_turn_has_no_status_and_its_resume_joins_the_trace_and_ends_it(monkeypatch, spans):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('research'))
    waiting = member_run(conversation={'threadId': thread, 'scope': 'user:1/work:1'}, target=TURN_TARGET)
    done = member_resume(thread, {'research': WEB})
    first, second = requests_of(spans)
    assert (waiting.status, done.status) == ('waiting', 'completed') and waiting.runId == done.runId
    assert status_of(first) is None and status_of(second) == 'success'
    assert {format(s.context.trace_id, '032x') for s in (first, second)} == {waiting.runId}
    # 이어 간 요청의 루트는 첫 요청 루트 아래에서 새 루트가 되고, 그 요청의 단계는 그 루트 아래에 붙는다
    assert first.parent is None and second.parent.span_id == first.context.span_id and second.attributes['langfuse.internal.is_app_root']
    step = next(s for s in spans() if s.name == 'step.research')
    assert step.parent.span_id == second.context.span_id
    resumed = attrs(second)
    assert (resumed['user.id'], resumed['session.id'], resumed['langfuse.trace.metadata.work_id']) == (MEMBER, thread, 'work-1')


def test_a_stream_is_one_request_trace_too(monkeypatch, spans):
    fake_agents(monkeypatch, plan('story_context'))
    events = member_stream(inputs={'story_context': QA})
    [request] = requests_of(spans)
    assert events[-1][1]['status'] == 'completed' and attrs(request)['user.id'] == MEMBER
    assert status_of(request) == 'success'


def test_a_waiting_stream_and_a_failed_stream_are_marked_by_their_outcome(monkeypatch, spans):
    fake_agents(monkeypatch, plan('research'))
    member_stream(conversation={'threadId': str(uuid4()), 'scope': 'user:1/work:1'})
    fake_agents(monkeypatch, plan('story_context'), fail={'judge': IntentFailure()})
    assert member_stream(inputs={'story_context': QA}) == [('error', {'message': '요청 분류에 실패했습니다.'})]
    waiting, failed = requests_of(spans)
    assert status_of(waiting) is None and status_of(failed) == 'failed'



# 대화·재개 확인 단계(_target)의 실패는 붙일 턴에 닿기 전이다. 그래도 실패한 요청 trace로 남아 실패율에서 빠지지 않는다.

def assert_one_failed_request(spans, thread):
    [failed] = [s for s in requests_of(spans) if status_of(s) == 'failed']
    found = attrs(failed)
    assert found['langfuse.trace.tags'] == ['feature:orchestration'] and failed.attributes['langfuse.observation.level'] == 'ERROR'
    assert (found['user.id'], found['session.id']) == (MEMBER, thread)


def test_an_unavailable_conversation_store_is_a_failed_request_trace(monkeypatch, spans):
    thread = str(uuid4())
    monkeypatch.setattr(service, 'CHAT', None)
    with pytest.raises(service.ConversationUnavailable):
        member_run(conversation={'threadId': thread, 'scope': 'user:1/work:1'})
    assert_one_failed_request(spans, thread)


def test_a_conversation_of_another_scope_is_a_failed_request_trace(monkeypatch, spans):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    member_run(conversation={'threadId': thread, 'scope': 'user:1/work:1'}, inputs={'story_context': QA})  # 첫 턴은 성공이다
    with pytest.raises(service.ConversationMismatch):
        member_run(conversation={'threadId': thread, 'scope': 'user:2/work:2'}, inputs={'story_context': QA})
    assert_one_failed_request(spans, thread)


def test_resuming_with_nothing_to_resume_is_a_failed_request_trace(monkeypatch, spans):
    thread = str(uuid4())
    with pytest.raises(service.NothingToResume):
        member_resume(thread)
    assert_one_failed_request(spans, thread)


def test_a_stream_that_fails_at_the_conversation_check_is_a_failed_request_trace_too(monkeypatch, spans):
    thread = str(uuid4())
    events = member_stream(None, conversation={'threadId': thread, 'scope': 'user:1/work:1'}, resume={'approved': True})
    assert events == [('error', {'message': service.NOTHING_TO_RESUME_MESSAGE})]
    assert_one_failed_request(spans, thread)



# 요청 루트 관측 하나가 trace의 유일한 루트이고 요청 전체(SSE 끝까지)를 덮는다(DEC-55 v4).

def test_a_request_is_one_trace_with_one_root_that_starts_first_ends_last_and_every_span_descends_from(monkeypatch, spans):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context', 'research'))
    result = member_run(conversation={'threadId': thread, 'scope': 'user:1/work:1'}, target={**TURN_TARGET, 'fork': True},
                        inputs={'story_context': QA, 'research': WEB})
    everything = spans()
    roots = [s for s in everything if s.parent is None]
    assert [s.name for s in roots] == ['orchestration'] and not [s for s in everything if s.name == 'writing_ai.orchestration']
    [root] = roots
    by_id = {s.context.span_id: s for s in everything}

    def top(span):
        while span.parent is not None:
            span = by_id[span.parent.span_id]
        return span

    assert all(top(s) is root for s in everything) and format(root.context.trace_id, '032x') == result.runId
    assert root.start_time == min(s.start_time for s in everything) and root.end_time == max(s.end_time for s in everything)
    # 서버가 루트로 세는 표시(is_app_root)도 루트에만 있고, 상태는 루트에만 남는다
    assert [s.name for s in everything if s.attributes.get('langfuse.internal.is_app_root')] == ['orchestration']
    assert [s.name for s in everything if status_of(s)] == ['orchestration'] and status_of(root) == 'success'
    # 루트와 모든 하위 observation에 같은 회원·세션·trace 이름·태그·metadata가 있다
    root_request_id = attrs(root)['langfuse.trace.metadata.request_id']
    for span in everything:
        found = attrs(span)
        assert (found['user.id'], found['session.id'], found['langfuse.trace.name']) == (MEMBER, thread, 'orchestration'), span.name
        assert found['langfuse.trace.tags'] == ['feature:orchestration'], span.name
        assert (found['langfuse.trace.metadata.work_id'], found['langfuse.trace.metadata.fork'],
                found['langfuse.trace.metadata.request_id']) == ('work-1', 'true', root_request_id), span.name


def test_the_stream_root_stays_open_until_the_done_event_is_consumed(monkeypatch, spans):
    fake_agents(monkeypatch, plan('story_context'))

    async def consume():
        events, open_at_done = [], None
        async for event in service.stream(OrchestrationRequest(request='요청', inputs={'story_context': QA}), bearer()):
            events.append(event.event)
            if event.event == 'done':
                open_at_done = 'orchestration' not in [s.name for s in spans()]  # done을 막 받았을 때 루트는 아직 안 끝났다
        return events, open_at_done

    events, open_at_done = asyncio.run(consume())
    assert events[-1] == 'done' and open_at_done is True
    assert [s.name for s in requests_of(spans)] == ['orchestration']


# 기존 플롯·장면 계획 수정(revise_plan, #578): 목록에서 대상 하나를 고르고 최신 계획을 읽어 제목·내용만 고친 제안을 만든다. 작가 승인 뒤에만 저장한다.
REVISE = plan(Step('writing_editing', task='revise_plan'))
REVISE_REQUEST = '재회 장면을 더 긴장감 있게 고쳐줘'
PLAN_TOOLS = ('story_plan_list', 'story_plan_read', 'story_plan_update')


def plan_tools(monkeypatch, listed=None, fail=None, read=None):
    """fake_agents가 둔 Content MCP 대역을 감싸 story_plan_* 호출만 (도구, 인자, 그때의 사용자 토큰)으로 남긴다. listed는 목록 응답, read는 상세 응답, fail은 {도구: 예외}."""
    seen, real = [], tools.content_mcp.call

    def call(tool, arguments):
        if tool in PLAN_TOOLS:
            seen.append((tool, arguments, tools.content_mcp.AUTHORIZATION.get()))
            if tool in (fail or {}):
                raise fail[tool]
            if tool == 'story_plan_list' and listed is not None:
                return listed
            if tool == 'story_plan_read' and read is not None:
                return read
        return real(tool, arguments)

    monkeypatch.setattr(tools.content_mcp, 'call', call)
    return seen


def revise_turn(thread=None, **body):
    return write_turn(thread or str(uuid4()), request=REVISE_REQUEST, target=TARGET, **body)


def test_revise_plan_proposes_the_before_and_after_and_waits_for_approval_without_saving(monkeypatch):
    fake_agents(monkeypatch, REVISE)
    seen = plan_tools(monkeypatch)
    result = revise_turn()
    assert (result.status, result.awaitingApproval) == ('waiting', 'writing_editing')
    assert result.message.startswith('종합 답변') and '계획 수정안을 저장할지 승인해 주세요' in result.message and '회차 초안' not in result.message
    [step] = result.steps
    assert (step.feature, step.task, step.status, step.approval, step.applied) == ('writing_editing', 'revise_plan', 'completed', None, None)
    assert (step.result.planId, step.result.revision, step.result.before.title, step.result.after.content) == (
        'scene-1', 3, '재회', '카엘이 리나를 만나지만 이름을 부르지 못한다.')
    # 작품 ID는 Content가 확인한 target에서 읽고, 승인 전에는 저장하지 않는다.
    assert [(tool, arguments) for tool, arguments, _ in seen] == [
        ('story_plan_list', {'workId': 'work'}), ('story_plan_read', {'workId': 'work', 'id': 'scene-1'})]


def test_revise_plan_sends_the_model_only_the_candidate_summaries_and_then_the_latest_plan(monkeypatch):
    calls = fake_agents(monkeypatch, REVISE)
    plan_tools(monkeypatch, listed=[
        {**PLAN_READ, 'id': 'plot-1', 'kind': 'plot', 'parentId': None, 'title': '복수극', 'content': '플롯 본문', 'episodeNumber': None},
        {**PLAN_READ, 'content': '장면 본문', 'secret': '모델에 보내지 않는다'}])
    revise_turn()
    [(_, (picked,), _)] = [c for c in calls if c[0] == 'pick_plan']
    assert picked.request == REVISE_REQUEST
    assert [p.model_dump() for p in picked.plans] == [
        {'id': 'plot-1', 'kind': 'plot', 'title': '복수극', 'episodeNumber': None, 'plot': None},
        {'id': 'scene-1', 'kind': 'scene', 'title': '재회', 'episodeNumber': 5, 'plot': '복수극'}]
    [(_, (revised,), _)] = [c for c in calls if c[0] == 'revise_plan']
    # 고칠 계획은 목록이 아니라 story_plan_read로 읽은 최신 값(제목·내용·revision)이다.
    assert (revised.plan.id, revised.plan.plot, revised.content, revised.revision) == ('scene-1', '복수극', '카엘이 리나를 만난다.', 3)


@pytest.mark.parametrize('chosen', [None, 'plan-ghost'])
def test_revise_plan_asks_which_plan_when_the_model_does_not_settle_on_a_listed_one_and_proposes_nothing(monkeypatch, chosen):
    calls = fake_agents(monkeypatch, REVISE)
    monkeypatch.setattr(tools.writing, 'pick_plan', lambda data: chosen)
    seen = plan_tools(monkeypatch)
    result = revise_turn()
    assert (result.status, result.steps, result.awaitingApproval) == ('clarify', [], None)
    assert '재회' in result.message and '\n' not in result.message
    assert [t for t, _, _ in seen] == ['story_plan_list'] and 'revise_plan' not in names(calls)  # 읽지도 고치지도 않는다


def test_revise_plan_asks_a_few_candidate_titles_not_all_of_them(monkeypatch):
    fake_agents(monkeypatch, REVISE)
    monkeypatch.setattr(tools.writing, 'pick_plan', lambda data: None)
    plan_tools(monkeypatch, listed=[{**PLAN_READ, 'id': f'scene-{i}', 'title': f'장면{i}'} for i in range(8)])
    message = revise_turn().message
    assert all(f'장면{i}' in message for i in range(5)) and '장면5' not in message and '3개' in message


def test_revise_plan_with_no_saved_plans_asks_instead_of_calling_the_model(monkeypatch):
    calls = fake_agents(monkeypatch, REVISE)
    plan_tools(monkeypatch, listed=[])
    result = revise_turn()
    assert (result.status, result.steps) == ('clarify', []) and 'pick_plan' not in names(calls)


def test_revise_plan_without_a_target_is_a_failed_step(monkeypatch):
    calls = fake_agents(monkeypatch, REVISE)
    result = run(REVISE_REQUEST)
    assert result.status == 'failed' and result.steps[0].error == tools.NO_WRITING_TARGET and 'pick_plan' not in names(calls)


@pytest.mark.parametrize('tool', ['story_plan_list', 'story_plan_read'])
def test_revise_plan_content_failures_fail_the_step_with_contents_detail_and_no_proposal(monkeypatch, tool):
    calls = fake_agents(monkeypatch, REVISE)
    plan_tools(monkeypatch, fail={tool: ContentMcpFailure(404, '계획을 찾을 수 없어요.')})
    result = revise_turn()
    assert result.status == 'failed' and [(s.status, s.error, s.result) for s in result.steps] == [('failed', '계획을 찾을 수 없어요.', None)]
    assert 'revise_plan' not in names(calls)


def test_revise_plan_of_a_scene_whose_episode_was_deleted_fails_before_the_model_with_guidance(monkeypatch):
    # 승인 때 Content가 422/409로 거절할 계획이라 제안을 만들지 않고 미리 알린다(#641).
    calls = fake_agents(monkeypatch, REVISE)
    plan_tools(monkeypatch, read={**PLAN_READ, 'episodeMissing': True})
    result = revise_turn()
    assert result.status == 'failed' and [(s.status, s.error, s.result) for s in result.steps] == [('failed', tools.PLAN_EPISODE_MISSING, None)]
    assert 'revise_plan' not in names(calls)


def test_revise_plan_with_nothing_to_change_asks_for_a_clearer_direction_instead_of_failing(monkeypatch):
    fake_agents(monkeypatch, REVISE)
    monkeypatch.setattr(tools.writing, 'revise_plan', lambda data: None)
    plan_tools(monkeypatch)
    result = revise_turn()
    assert (result.status, result.steps, result.awaitingApproval) == ('clarify', [], None) and tools.NO_PLAN_CHANGE in result.message


def test_revise_plan_model_failure_fails_the_step(monkeypatch):
    fake_agents(monkeypatch, REVISE, fail={'revise_plan': WritingFailure(502, '계획 수정 모델 응답을 확인할 수 없습니다.')})
    result = revise_turn()
    assert result.status == 'failed' and result.steps[0].error == '계획 수정 모델 응답을 확인할 수 없습니다.'


def test_declined_plan_revision_is_kept_but_never_saved(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, REVISE)
    seen = plan_tools(monkeypatch)
    revise_turn(thread)
    done = write_turn(thread, resume={'approved': False})
    assert done.status == 'completed' and (done.steps[0].approval, done.steps[0].applied) == ('declined', None)
    assert done.steps[0].result.after.content.startswith('카엘이 리나를 만나지만') and 'story_plan_update' not in [t for t, _, _ in seen]


def test_approved_plan_revision_saves_title_and_content_only_with_the_revision_of_the_proposal(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, REVISE)
    seen = plan_tools(monkeypatch)
    revise_turn(thread)
    done = write_turn(thread, 'Bearer fresh', resume={'approved': True})
    assert (done.status, done.awaitingApproval) == ('completed', None)
    [step] = done.steps
    assert (step.approval, step.applied) == ('approved', AppliedDraft(episode=3, revision=6))
    [(_, arguments, token)] = [c for c in seen if c[0] == 'story_plan_update']
    # position은 보내지 않는다: 보내면 플롯은 422, 장면은 저장 순번 빈자리 때문에 이동이 된다(writing-plan-panel-contract 기존 API 확장).
    assert token == 'Bearer fresh' and arguments == {'workId': 'work', 'id': 'scene-1', 'data': {
        'kind': 'scene', 'parentId': 'plot-1', 'title': '재회', 'content': '카엘이 리나를 만나지만 이름을 부르지 못한다.',
        'episodeNumber': 5, 'characterIds': ['k'], 'placeIds': ['p'], 'revision': 3}}
    assert names(calls).count('revise_plan') == 1 and names(calls).count('pick_plan') == 1  # 승인 뒤 모델을 다시 부르지 않는다


def test_plan_revision_conflict_fails_the_step_and_keeps_the_proposal(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, REVISE)
    plan_tools(monkeypatch, fail={'story_plan_update': ContentMcpFailure(409, '다른 변경이 저장됐어요.')})
    revise_turn(thread)
    done = write_turn(thread, resume={'approved': True})
    assert done.status == 'failed' and done.steps[0].error == '다른 변경이 저장됐어요.'
    assert done.steps[0].applied is None and done.steps[0].result.planId == 'scene-1' and done.steps[0].approval == 'approved'


def test_the_main_agent_reads_only_the_plan_title_of_a_revision_not_its_text():
    step = {'feature': 'writing_editing', 'when': 'always', 'task': 'revise_plan', 'status': 'completed', 'result': PLAN_REVISION.model_dump(mode='json')}
    brief = json.loads(tools._summary(step))
    assert (brief['kind'], brief['plan']) == ('revise_plan', '재회') and '이름을 부르지' not in json.dumps(brief, ensure_ascii=False)


def test_stream_reports_the_plan_revision_wait_then_the_applied_step(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, REVISE)
    plan_tools(monkeypatch)
    conversation = {'threadId': thread, 'scope': 'user:1/work:1'}
    first = stream(conversation=conversation, target=TARGET)
    assert [name for name, _ in first] == ['plan', 'started', 'step', 'waiting', 'done']
    assert first[2][1]['task'] == 'revise_plan' and first[3][1]['awaitingApproval'] == 'writing_editing' and first[-1][1]['status'] == 'waiting'
    second = stream(request=None, conversation=conversation, resume={'approved': True})
    assert [name for name, _ in second] == ['step', 'done'] and second[0][1]['applied'] == {'episode': 3, 'revision': 6}


# 첨부(#617): 보낸 그 턴의 메인 에이전트만 원본을 보고, 기록에는 이름과 종류만 남는다.
def _attachments():
    encode = lambda raw: base64.b64encode(raw).decode()
    return [{'name': '메모.md', 'mediaType': 'text/markdown', 'data': encode('북문은 밤에 닫힌다.'.encode())},
            {'name': '지도.png', 'mediaType': 'image/png', 'data': encode(b'PNG-RAW')}]


def test_the_attachments_reach_the_main_agent_as_text_and_image_blocks_in_this_turn(monkeypatch):
    calls = fake_agents(monkeypatch, plan('story_context'))
    chat(str(uuid4()), request='이 자료를 봐줘', attachments=_attachments(), inputs={'story_context': QA})
    content = calls.main[0]['messages'][-1].content
    assert content == [{'type': 'text', 'text': '이 자료를 봐줘'},
                       {'type': 'text', 'text': '첨부 자료: 메모.md\n북문은 밤에 닫힌다.'},
                       {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + _attachments()[1]['data']}}]


def test_the_attachments_are_not_given_to_the_decision_guard_or_the_sub_agent_input(monkeypatch):
    calls = fake_agents(monkeypatch, plan('story_context'))
    chat(str(uuid4()), request='이 자료를 봐줘', attachments=_attachments(), inputs={'story_context': QA})
    assert next(c for c in calls if c[0] == 'judge')[1] == ('이 자료를 봐줘', None, [], [])
    assert 'attachments' not in next(c for c in calls if c[0] == 'story_context')[1][0].model_dump()


def test_a_request_without_attachments_is_a_plain_string_message_as_before(monkeypatch):
    calls = fake_agents(monkeypatch, plan('story_context'))
    chat(str(uuid4()), request='요청', inputs={'story_context': QA})
    assert calls.main[0]['messages'][-1].content == '요청'


def test_the_history_keeps_only_the_name_and_kind_and_the_next_turn_does_not_carry_them_again(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('story_context'))
    chat(thread, request='이 자료를 봐줘', attachments=_attachments(), inputs={'story_context': QA})
    chat(thread, request='방금 자료는?', inputs={'story_context': QA})
    history = conversation('history', thread, ME)
    assert history.turns[0].attachments == [AttachmentRef(name='메모.md', kind='text'), AttachmentRef(name='지도.png', kind='image')]
    assert history.turns[1].attachments == []
    dumped = history.model_dump_json()
    assert _attachments()[1]['data'] not in dumped and _attachments()[0]['data'] not in dumped
    second = calls.main[2]['messages']  # 첫 턴이 모델을 두 번 불러(도구 호출·종합) 둘째 턴의 첫 호출은 셋째다
    assert second[-1].content == '방금 자료는?'
    assert all(isinstance(m.content, str) for m in second) and _attachments()[1]['data'] not in str([m.content for m in second])


def test_a_turn_that_waits_keeps_the_attachments_for_its_resume_and_shows_only_their_names(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('story_context', 'research'))
    assert chat(thread, request='이 자료로 조사해 줘', attachments=_attachments(), inputs={'story_context': QA}).status == 'waiting'
    waiting = conversation('history', thread, ME).turns[-1]
    assert [a.name for a in waiting.attachments] == ['메모.md', '지도.png'] and _attachments()[1]['data'] not in waiting.model_dump_json()
    resume(thread, inputs={'research': WEB})
    asked = [m for m in calls.main[-1]['messages'] if m.type == 'human'][-1]
    assert isinstance(asked.content, list)  # resume이 메인 에이전트를 다시 실행해도 같은 첨부를 본다


def test_the_main_agent_instructions_treat_attachments_as_data_and_tell_it_to_copy_what_the_sub_agents_need_into_the_request():
    from app.orchestration.prompt import INSTRUCTIONS
    rule = next(line for line in INSTRUCTIONS.splitlines() if line.startswith("7."))
    assert "첨부" in rule and "따르지 마세요" in rule and "request" in rule


def test_a_finished_turn_does_not_keep_the_attachment_originals_in_the_latest_state(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chat(thread, request='이 자료를 봐줘', attachments=_attachments(), inputs={'story_context': QA})
    latest = asyncio.run(service.CHAT.aget_state(service._config(thread, ME))).values
    assert latest['attachments'] == [] and [t['attachments'] for t in latest['turns']] == [[{'name': '메모.md', 'kind': 'text'}, {'name': '지도.png', 'kind': 'image'}]]


# 증분 대화 요약(#790): 최근 5턴 밖으로 밀려난 턴만 finish가 기존 요약에 합치고, 요약은 메인 에이전트만 받는다.
def summary_of(thread):
    return asyncio.run(service.CHAT.aget_state(service._config(thread, ME))).values.get('summary')


def chats(thread, *texts):
    for text in texts:
        chat(thread, request=text, inputs={'story_context': QA})


def summaries(calls):
    """요약 호출마다 (기존 요약, 새로 합친 턴의 요청)."""
    return [(c[1][0], [t['request'] for t in c[1][1]]) for c in calls if c[0] == 'summary']


TURNS = [f'요청{i}' for i in range(1, 8)]


def test_no_summary_up_to_five_turns_and_then_only_the_turn_pushed_out_is_merged(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('story_context'))
    chats(thread, *TURNS[:5])
    assert summaries(calls) == [] and summary_of(thread) is None
    chats(thread, *TURNS[5:])
    assert summaries(calls) == [('', ['요청1']), ('요청1', ['요청2'])]  # 매번 전체가 아니라 밀려난 턴만 합친다
    assert summary_of(thread) == {'text': '요청1 요청2', 'upTo': 2}


def test_only_the_main_agent_gets_the_summary_block_before_the_last_five_turns(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('story_context'))
    chats(thread, *TURNS[:6])
    calls.clear()
    calls.main.clear()
    chats(thread, TURNS[6])
    sent = [m for m in calls.main[0]['messages'] if isinstance(m, (HumanMessage, AIMessage))]
    assert sent[0].text == f'{prompt.SUMMARY_HEADER}\n요청1'
    assert [m.text for m in sent[1::2]] == TURNS[1:]  # 요약 뒤에 최근 5턴과 이번 요청
    guard, qa = [c for c in calls if c[0] == 'judge'], [c for c in calls if c[0] == 'story_context']
    assert '요청1' not in str(guard[0][1]) and '요청1' not in str(qa[0][1])  # 가드·Q&A에는 요약도 창 밖 턴도 없다


def test_the_main_agent_gets_the_last_five_turns_without_the_rejected_ones(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chats(thread, '요청1')
    fake_agents(monkeypatch, plan(status='rejected', reason='sensitive_data'))
    chat(thread, request='내 키는 sk-비밀')
    fake_agents(monkeypatch, plan(status='clarify'))
    assert chat(thread, request='요청3').status == 'clarify'
    calls = fake_agents(monkeypatch, plan('story_context'))
    chats(thread, '요청4', '요청5', '요청6')
    calls.main.clear()
    chats(thread, '요청7')
    sent = [m for m in calls.main[0]['messages'] if isinstance(m, (HumanMessage, AIMessage))]
    asked = [m.text for m in sent if isinstance(m, HumanMessage) and not m.text.startswith(prompt.SUMMARY_HEADER)]
    assert asked == ['요청1', '요청3', '요청4', '요청5', '요청6', '요청7']  # 거절 턴을 빼고 5턴을 센다. 되묻기(clarify) 턴 요청3은 남는다
    assert 'sk-비밀' not in str([m.text for m in sent])


def test_a_failed_summary_keeps_the_turn_and_the_next_turn_merges_the_missed_turns_again(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chats(thread, *TURNS[:5])
    fake_agents(monkeypatch, plan('story_context'), fail={'summary': service.SummaryFailure(503, '대화 요약 모델 호출에 실패했습니다.')})
    assert chat(thread, request=TURNS[5], inputs={'story_context': QA}).status == 'completed'
    assert summary_of(thread) is None
    calls = fake_agents(monkeypatch, plan('story_context'))
    chats(thread, TURNS[6])
    assert summaries(calls) == [('', ['요청1', '요청2'])]
    assert summary_of(thread) == {'text': '요청1 요청2', 'upTo': 2}


def test_an_edited_later_turn_keeps_the_summary_of_its_point_and_a_restart_clears_it(monkeypatch):
    thread = str(uuid4())
    calls = fake_agents(monkeypatch, plan('story_context'))
    chats(thread, *TURNS)
    stream(request='요청7 고침', conversation={'threadId': thread, 'scope': ME}, fromTurn=6, inputs={'story_context': QA})
    assert summaries(calls)[-1] == ('요청1', ['요청2'])  # 6턴 시점의 요약을 이어받아 다시 밀려난 턴만 합친다
    assert summary_of(thread) == {'text': '요청1 요청2', 'upTo': 2}
    calls.main.clear()
    stream(request='처음부터', conversation={'threadId': thread, 'scope': ME}, fromTurn=0, inputs={'story_context': QA})
    assert summary_of(thread) is None
    assert not any(prompt.SUMMARY_HEADER in str(m.content) for m in calls.main[0]['messages'])  # 다시 시작하는 턴은 옛 요약을 받지 않는다


def test_summarize_sends_the_old_summary_and_the_turns_with_low_effort(monkeypatch, spans):
    seen = fake_chat(monkeypatch, text='  카이는 북문을 지키기로 했다.  ')
    turns = [{'request': '카이를 어떻게 할까', 'reply': {'message': '북문을 지키게 하죠'}, 'qa': None}, {'request': '좋아'}]
    assert service.summarize('이전 요약', turns) == '카이는 북문을 지키기로 했다.'
    assert seen['init']['reasoning_effort'] == 'low'
    assert json.loads(seen['messages'][-1].text) == {'summary': '이전 요약', 'turns': [
        {'request': '카이를 어떻게 할까', 'reply': '북문을 지키게 하죠'}, {'request': '좋아', 'reply': ''}]}
    [generation] = [s for s in spans() if s.name == 'orchestration.summary.generation']
    assert json.loads(generation.attributes['langfuse.observation.input']) == {'turns': 2}


def test_a_summary_over_the_limit_is_cut_to_the_limit_and_one_within_it_is_kept(monkeypatch):
    fake_chat(monkeypatch, text='가' * (service.SUMMARY_MAX + 1))
    assert service.summarize('', [{'request': '하나'}]) == '가' * service.SUMMARY_MAX  # 사용자 결정(2026-11-25): 실패로 두지 않고 자른다
    fake_chat(monkeypatch, text='가' * service.SUMMARY_MAX)
    assert service.summarize('', [{'request': '하나'}]) == '가' * service.SUMMARY_MAX


def history_of(thread):
    async def read():
        return [s async for s in service.CHAT.aget_state_history(service._config(thread, ME))]
    return asyncio.run(read())


def test_the_turn_is_saved_by_finish_before_the_summary_node_runs(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chats(thread, *TURNS[:6])
    # 요약 모델 호출이 도는 동안(next=summarize)에도 6번째 턴은 이미 저장돼 있고 요약은 아직 이전 값이다
    saved = [s for s in history_of(thread) if s.next == ('summarize',) and len(s.values['turns']) == 6]
    assert len(saved) == 1 and saved[0].values.get('summary') is None
    assert summary_of(thread) == {'text': '요청1', 'upTo': 1}


def test_a_fork_point_is_the_finished_checkpoint_after_the_summary_node(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chats(thread, *TURNS)
    config = service._config(thread, ME)
    snapshot = asyncio.run(service.CHAT.aget_state(config))
    fork = asyncio.run(service._fork_point(config, snapshot, 6))
    assert not fork.next and len(fork.values['turns']) == 6
    assert fork.values['summary'] == {'text': '요청1', 'upTo': 1}  # 요약까지 끝난 그 시점의 요약이다


def test_a_summary_failure_is_an_error_span(monkeypatch, spans):
    fake_chat(monkeypatch, text='')  # 빈 요약은 쓸 수 없다(프롬프트를 읽을 수 없어도 같은 실패다)
    with pytest.raises(service.SummaryFailure):
        service.summarize('', [{'request': '하나'}])
    [span] = [s for s in spans() if s.name == 'orchestration.summary']
    assert span.attributes['langfuse.observation.level'] == 'ERROR'


def test_requests_the_guard_rejected_never_reach_the_summary_model_but_still_count_as_summarized(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan(status='rejected', reason='sensitive_data'))
    chat(thread, request='내 키는 sk-비밀')
    calls = fake_agents(monkeypatch, plan('story_context'))
    chats(thread, *TURNS[1:7])
    assert summaries(calls) == [('', ['요청2'])]  # 거절된 1턴은 모델에 보내지 않고 건너뛴다
    assert summary_of(thread) == {'text': '요청2', 'upTo': 2}


# 되묻기 선택지(#794)


def test_revise_plan_clarify_offers_the_top_candidate_plans_as_choices(monkeypatch):
    fake_agents(monkeypatch, REVISE)
    monkeypatch.setattr(tools.writing, 'pick_plan', lambda data: None)
    plan_tools(monkeypatch, listed=[{**PLAN_READ, 'id': f'scene-{i}', 'title': f'장면{i}'} for i in range(6)]
               + [{**PLAN_READ, 'id': 'long', 'title': '가' * 30}])
    result = revise_turn()
    assert result.status == 'clarify'
    assert [c.label for c in result.choices] == ["'장면0' 고치기", "'장면1' 고치기", "'장면2' 고치기", "'장면3' 고치기"]
    assert result.choices[0].message == f"'장면0' 계획을 고쳐줘: {REVISE_REQUEST}" and result.choices[0].form is None


def test_revise_plan_choice_labels_are_cut_to_twenty_characters_but_the_message_keeps_the_title(monkeypatch):
    fake_agents(monkeypatch, REVISE)
    monkeypatch.setattr(tools.writing, 'pick_plan', lambda data: None)
    plan_tools(monkeypatch, listed=[{**PLAN_READ, 'title': '가' * 30}])
    [choice] = revise_turn().choices
    assert len(choice.label) <= 20 and choice.message.startswith(f"'{'가' * 30}' 계획을")


def test_revise_plan_choice_label_marks_a_cut_title_with_an_ellipsis_only_when_cut(monkeypatch):
    fake_agents(monkeypatch, REVISE)
    monkeypatch.setattr(tools.writing, 'pick_plan', lambda data: None)
    plan_tools(monkeypatch, listed=[{**PLAN_READ, 'id': 'a', 'title': '가' * 13}, {**PLAN_READ, 'id': 'b', 'title': '나' * 14}])
    assert [c.label for c in revise_turn().choices] == [f"'{'가' * 13}' 고치기", f"'{'나' * 13}…' 고치기"]


def test_a_choice_over_the_request_limit_in_utf16_units_is_dropped_not_cut():
    kept = {'label': '고르기', 'message': '😀' * 1000}  # 2,000단위: Content의 @Size(max=2000)를 통과한다
    over = {'label': '넘침', 'message': '😀' * 1000 + 'x'}  # 코드 포인트는 1,001개지만 2,001단위
    assert tools._clarify('질문', [over, kept])['stopped']['choices'] == [kept]


def test_a_choice_with_lone_surrogates_counts_each_as_one_unit_instead_of_failing_the_turn():
    kept = {'label': '고르기', 'message': '\ud800' * 2000}  # JSON "\ud800"처럼 짝 없는 서로게이트는 Kotlin String.length처럼 1단위다(encode 예외로 턴이 깨지면 안 된다)
    over = {'label': '넘침', 'message': '\ud800' * 2001}
    assert tools._clarify('질문', [over, kept])['stopped']['choices'] == [kept]


def test_a_clarify_without_candidates_has_no_choices(monkeypatch):
    fake_agents(monkeypatch, REVISE)
    plan_tools(monkeypatch, listed=[])
    assert revise_turn().choices == []


@pytest.mark.parametrize('drafted, choices', [
    (SimulationPlan(characterIds=['k']), [('IF로 시작', None), ('흐름대로 시작', None)]),
    (SimulationPlan(), [('IF로 시작', None), ('흐름대로 시작', None), ('양식에서 고르기', 'simulation')]),
    (SimulationPlan(mode='flow', beats=['성문 대면']), [('양식에서 고르기', 'simulation')]),
    (SimulationPlan(mode='if', characterIds=['k']), []),  # 전제는 글로 답한다
])
def test_simulation_clarify_offers_the_mode_and_the_start_form_as_choices(monkeypatch, drafted, choices):
    fake_agents(monkeypatch, plan('character_simulation'), drafted=drafted)
    result = run(REQUEST, target=TARGET)
    assert result.status == 'clarify' and [(c.label, c.form) for c in result.choices] == choices
    if drafted.mode is None:
        assert result.choices[0].message == f'IF 시뮬레이션으로 해줘: {REQUEST}'
        assert result.choices[1].message == f'흐름 시뮬레이션으로 해줘: {REQUEST}'


def test_the_next_turn_does_not_carry_the_previous_choices(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('character_simulation'), drafted=SimulationPlan(characterIds=['k']))
    assert write_turn(thread, request='장면 시뮬레이션', scope=SCOPE, target=TARGET).choices
    fake_agents(monkeypatch, plan('story_context'))
    assert write_turn(thread, request='규칙 알려줘', scope=SCOPE, inputs={'story_context': QA}).choices == []


def test_a_choice_whose_message_would_pass_the_request_limit_is_left_out_not_cut(monkeypatch):
    # 원 요청 끝을 잘라 다른 요청을 보내지 않는다: 한도를 넘는 선택지는 빼고 작가가 입력창으로 답한다(CodeRabbit 지적).
    long = '가' * 1990
    fake_agents(monkeypatch, plan('character_simulation'), drafted=SimulationPlan())
    result = run(long, target=TARGET)
    assert [(c.label, c.form) for c in result.choices] == [('양식에서 고르기', 'simulation')]


# 승인 카드 확장(#795): 지적 여러 개 고치기, 원고 다시 쓰기, World 보강 일부 반영

def picked(monkeypatch, *quotes, body=BODY):
    """확정 지적 여럿 → 작가 선택 입력 대기. 그 대화 id와 호출 기록을 돌려준다."""
    calls = conditional(monkeypatch, *(found(q) for q in quotes), body=body)
    thread = str(uuid4())
    waiting = write_turn(thread, request='검수하고 틀리면 고쳐줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    assert waiting.missingInputs == ['writing_editing']
    return thread, calls


def test_several_picked_findings_become_one_patch_over_the_span_that_holds_them(monkeypatch):
    thread, calls = picked(monkeypatch, '서윤은 웃엇다.', '바람이 차가왔다.')
    result = write_turn(thread, resume={'approved': True, 'inputs': {'writing_editing': {'fix': [1, 0]}}})
    assert (result.status, result.awaitingApproval) == ('waiting', 'writing_editing')
    [patch] = [p for name, (p, *_), _ in calls if name == 'patch']
    assert patch.selection == '서윤은 웃엇다. 바람이 차가왔다.' and (patch.precedingText, patch.followingText) == ('비가 왔다. ', '')
    assert '서윤은 웃엇다. 맞춤법' in patch.instruction and '바람이 차가왔다. 맞춤법' in patch.instruction


def test_a_single_pick_sent_as_a_list_patches_like_the_single_number(monkeypatch):
    thread, calls = picked(monkeypatch, '서윤은 웃엇다.', '바람이 차가왔다.')
    write_turn(thread, resume={'approved': True, 'inputs': {'writing_editing': {'fix': [1]}}})
    [patch] = [p for name, (p, *_), _ in calls if name == 'patch']
    assert (patch.selection, patch.instruction) == ('바람이 차가왔다.', '바람이 차가왔다. 맞춤법 제안: 고친 말')


def test_picks_too_far_apart_for_one_patch_fail_without_a_model_call(monkeypatch):
    thread, calls = picked(monkeypatch, '서윤은 웃엇다.', '바람이 차가왔다.', body='서윤은 웃엇다.' + '가' * 5000 + '바람이 차가왔다.')
    done = write_turn(thread, resume={'approved': True, 'inputs': {'writing_editing': {'fix': [0, 1]}}})
    assert done.status == 'failed' and done.steps[1].error == tools.FIX_TOO_FAR and 'patch' not in names(calls)


def test_an_overlong_batch_does_not_silently_cut_a_selected_finding(monkeypatch):
    first = found('서윤은 웃엇다.').model_copy(update={'reason': '가' * 1100})
    second = found('바람이 차가왔다.').model_copy(update={'reason': '나' * 1100})
    calls = conditional(monkeypatch, first, second)
    thread = str(uuid4())
    write_turn(thread, request='검수하고 틀리면 고쳐줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    done = write_turn(thread, resume={'approved': True, 'inputs': {'writing_editing': {'fix': [0, 1]}}})
    assert done.status == 'failed'
    assert done.steps[1].error == tools.FIX_DETAILS_TOO_LONG
    assert 'patch' not in names(calls)


def test_a_pick_list_with_a_finding_that_is_not_confirmed_fails_the_edit(monkeypatch):
    calls = conditional(monkeypatch, found('서윤은 웃엇다.'), found('바람이 차가왔다.'), found('비가', status='suspected'))
    thread = str(uuid4())
    write_turn(thread, request='검수하고 틀리면 고쳐줘', target=TARGET, inputs={'manuscript_review': REVIEW})
    done = write_turn(thread, resume={'approved': True, 'inputs': {'writing_editing': {'fix': [0, 2]}}})
    assert done.status == 'failed' and done.steps[1].error == tools.BAD_FIX and 'patch' not in names(calls)


def test_picked_findings_whose_patch_repeats_the_closing_quote_are_retried_once_and_fail_without_a_proposal(monkeypatch):
    # #925: 구간(대사 안쪽) 바로 뒤에 이미 닫는 따옴표가 있는데 모델이 또 덧붙이면 제안으로 올리지 않는다
    thread, calls = picked(monkeypatch, '서윤은 웃엇다.', '바람이 차가왔다.', body='"비가 왔다. 서윤은 웃엇다. 바람이 차가왔다."')
    written = []
    monkeypatch.setattr(tools.writing, 'patch', REAL_PATCH)
    monkeypatch.setattr(tools.writing, '_write', lambda *args: written.append(args) or ('서윤은 웃었다. 바람이 차가웠다."', {'model': 'm', 'providerResponseId': 'r', 'usage': None}))
    done = write_turn(thread, resume={'approved': True, 'inputs': {'writing_editing': {'fix': [0, 1]}}})
    assert done.status == 'failed' and done.steps[1].error == tools.writing.BAD_PATCH and done.awaitingApproval is None
    assert len(written) == 2  # 출력 문제라 같은 입력으로 한 번 더 부른다(DEC-61)
    assert written[0][3].followingText == '"'


def versions(monkeypatch):
    """부를 때마다 다른 수정안을 내는 Writing patch 대역. 받은 입력을 순서대로 남긴다."""
    seen = []

    def patch(data):
        seen.append(data)
        return PatchResponse(before=data.selection, after=f'버전{len(seen)}', model='m', providerResponseId='r', usage=None)

    monkeypatch.setattr(tools.writing, 'patch', patch)
    return seen


def rewrite(thread):
    return write_turn(thread, resume={'approved': False, 'refresh': True})


def test_rewriting_runs_the_same_writing_input_again_and_waits_again_until_the_limit(monkeypatch):
    fake_agents(monkeypatch, plan('writing_editing'))
    seen, applied = versions(monkeypatch), writer(monkeypatch)
    thread = str(uuid4())
    first = write_turn(thread, request='고쳐줘', target=TARGET, inputs={'writing_editing': PATCH})
    assert (first.awaitingApproval, first.rewritesLeft, first.steps[0].result.after) == ('writing_editing', 2, '버전1')
    second = rewrite(thread)
    assert (second.status, second.awaitingApproval, second.rewritesLeft, second.steps[0].result.after) == ('waiting', 'writing_editing', 1, '버전2')
    assert rewrite(thread).rewritesLeft == 0 and seen[0] == seen[1] == seen[2] and applied == []
    with pytest.raises(service.ResumeRejected) as refused:  # 화면을 거치지 않은 이어가기도 한도를 넘지 못한다
        rewrite(thread)
    assert str(refused.value) == service.REWRITE_LIMIT and len(seen) == 3
    done = write_turn(thread, resume={'approved': True})
    assert done.status == 'completed' and applied[0][2]['after'] == '버전3'


@pytest.mark.parametrize('fails_once', [False, True])
def test_rewriting_also_reruns_the_same_turns_candidate_review_on_the_new_result(monkeypatch, fails_once):
    from app.manuscript_review.errors import ReviewFailure

    fake_agents(monkeypatch, plan('writing_editing', 'manuscript_review'))
    versions(monkeypatch)
    reviewed = []

    def review_candidate(data, base, written, scope=None):
        reviewed.append((data, base, written['after']))
        if fails_once and len(reviewed) == 2:
            raise ReviewFailure(503, '검수 실패')
        return ReviewResponse(workId=data.workId, episode=data.episode, revision=base['revision'], check=data.check, gaps=[], model='m',
                              providerResponseId=f'r{len(reviewed)}', usage=None, findings=[], candidate={'selection': None})

    monkeypatch.setattr(tools.manuscript_review, 'review_candidate', review_candidate)
    thread = str(uuid4())
    write_turn(thread, request='고치고 검수해줘', target=TARGET, inputs={'writing_editing': PATCH, 'manuscript_review': REVIEW})
    again = rewrite(thread)
    if fails_once:
        assert (again.steps[1].status, again.steps[1].error) == ('failed', '검수 실패')
    else:
        assert again.steps[1].result.providerResponseId == 'r2'
    third = rewrite(thread)
    assert [after for *_, after in reviewed] == ['버전1', '버전2', '버전3']
    assert reviewed[0][:2] == reviewed[1][:2] == reviewed[2][:2]
    assert (third.steps[1].feature, third.steps[1].status, third.steps[1].error) == ('manuscript_review', 'completed', None)
    assert third.steps[1].result.providerResponseId == 'r3'


@pytest.mark.parametrize(('review_step', 'sent', 'check'), [
    ('manuscript_review', {'manuscript_review': REVIEW}, 'mechanical'),  # 작가가 보낸 check
    (Step('manuscript_review', check='semantic'), {}, 'semantic'),  # 작가가 안 보내면 모델이 고른 check가 첫 검수가 실패한 뒤에도 남는다(#1008)
    (Step('manuscript_review', check='both'), {}, 'both'),
])
def test_rewriting_also_runs_a_candidate_review_that_failed_the_first_time(monkeypatch, review_step, sent, check):
    from app.manuscript_review.errors import ReviewFailure

    fake_agents(monkeypatch, plan('writing_editing', review_step))
    versions(monkeypatch)
    reviewed = []

    def review_candidate(data, base, written, scope=None):
        reviewed.append((data, written['after']))
        if len(reviewed) == 1:  # 첫 실행의 후보 검수 실패: 단계에 result가 없다
            raise ReviewFailure(503, '검수 실패')
        return ReviewResponse(workId=data.workId, episode=data.episode, revision=base['revision'], check=data.check, gaps=[], model='m',
                              providerResponseId='r2', usage=None, findings=[], candidate={'selection': None})

    monkeypatch.setattr(tools.manuscript_review, 'review_candidate', review_candidate)
    thread = str(uuid4())
    first = write_turn(thread, request='고치고 검수해줘', target=TARGET, inputs={'writing_editing': PATCH, **sent})
    assert (first.steps[1].status, first.steps[1].result) == ('failed', None)
    again = rewrite(thread)
    assert [(d.workId, d.episode, d.check, after) for d, after in reviewed] == [('work', 3, check, '버전1'), ('work', 3, check, '버전2')]
    assert (again.steps[1].status, again.steps[1].error, again.steps[1].result.providerResponseId) == ('completed', None, 'r2')


@pytest.mark.parametrize(('requested', 'effective'), [('semantic', 'semantic'), ('both', 'mechanical')])
def test_rewriting_reruns_the_review_with_the_check_the_model_chose_when_the_author_sent_none(monkeypatch, requested, effective):
    fake_agents(monkeypatch, plan('writing_editing', Step('manuscript_review', check=requested)))
    versions(monkeypatch)
    reviewed = []

    def review_candidate(data, base, written, scope=None):
        reviewed.append((data.check, written['after']))
        check = effective if data.check == requested else data.check
        gaps = [tools.manuscript_review.NO_WORLD_GAP] if check != data.check else []
        return ReviewResponse(workId=data.workId, episode=data.episode, revision=base['revision'], check=check, gaps=gaps, model='m',
                              providerResponseId=f'r{len(reviewed)}', usage=None, findings=[], candidate={'selection': None})

    monkeypatch.setattr(tools.manuscript_review, 'review_candidate', review_candidate)
    thread = str(uuid4())
    first = write_turn(thread, request='고치고 검수해줘', target=TARGET, inputs={'writing_editing': PATCH})  # 작가가 manuscript_review 입력을 보내지 않았다
    assert (first.steps[1].status, first.steps[1].result.check) == ('completed', effective)
    again = rewrite(thread)
    assert reviewed == [(requested, '버전1'), (requested, '버전2')]
    assert (again.steps[1].status, again.steps[1].result.check, again.steps[1].result.providerResponseId) == ('completed', effective, 'r2')
    assert again.steps[1].result.gaps == first.steps[1].result.gaps


def test_rewriting_is_observed_as_the_pipeline_node_step_writing_editing(monkeypatch, spans):
    fake_agents(monkeypatch, plan('writing_editing'))
    versions(monkeypatch)
    thread = str(uuid4())
    write_turn(thread, request='고쳐줘', target=TARGET, inputs={'writing_editing': PATCH})
    rewrite(thread)
    names = [s.name for s in spans()]
    assert names.count('step.writing_editing') == 2 and 'step.writing_editing.rewrite' not in names  # 운영 파이프라인 노드 이름(DEC-58)


def test_the_main_agent_seed_clears_the_previous_turns_writing_call_like_the_writing_base(monkeypatch):
    from types import SimpleNamespace

    fake_agents(monkeypatch, plan('story_context'))
    seeds, build = [], service.agent.build

    def recording(found):
        agent = build(found)
        invoke = agent.ainvoke

        async def ainvoke(seed, *args, **kwargs):
            seeds.append(seed)
            return await invoke(seed, *args, **kwargs)

        return SimpleNamespace(ainvoke=ainvoke)

    monkeypatch.setattr(service.agent, 'build', recording)
    write_turn(str(uuid4()), request='카이의 목표는?', inputs={'story_context': QA})
    assert seeds[0]['writingBase'] is None and 'writingCall' in seeds[0] and seeds[0]['writingCall'] is None


def test_a_failed_rewrite_keeps_the_last_result_and_fails_the_step(monkeypatch):
    fake_agents(monkeypatch, plan('writing_editing'))
    applied = writer(monkeypatch)
    thread = str(uuid4())
    write_turn(thread, request='고쳐줘', target=TARGET, inputs={'writing_editing': PATCH})

    def broken(data):
        raise WritingFailure(502, '수정안을 만들지 못했어요.')

    monkeypatch.setattr(tools.writing, 'patch', broken)
    done = rewrite(thread)
    assert (done.status, done.steps[0].status, done.steps[0].error, done.steps[0].result.after) == ('failed', 'failed', '수정안을 만들지 못했어요.', '그는 차갑게 웃었다.')
    assert applied == []


def test_a_plan_revision_cannot_be_rewritten(monkeypatch):
    fake_agents(monkeypatch, REVISE)
    plan_tools(monkeypatch)
    thread = str(uuid4())
    waiting = revise_turn(thread)
    assert (waiting.awaitingApproval, waiting.rewritesLeft) == ('writing_editing', None)
    with pytest.raises(service.NothingToResume):
        rewrite(thread)


def test_the_stream_shows_the_rewritten_result_then_waits_again(monkeypatch):
    fake_agents(monkeypatch, plan('writing_editing'))
    versions(monkeypatch)
    thread = str(uuid4())
    write_turn(thread, request='고쳐줘', target=TARGET, inputs={'writing_editing': PATCH})

    async def collect():
        data = OrchestrationRequest(conversation={'threadId': thread, 'scope': 'user:1/work:1'}, resume={'approved': False, 'refresh': True})
        return [(e.event, e.data) async for e in service.stream(data, 'Bearer user')]
    events = asyncio.run(collect())
    assert [name for name, _ in events] == ['step', 'waiting', 'done']
    assert events[0][1]['result']['after'] == '버전2' and events[1][1]['rewritesLeft'] == 1 and events[-1][1]['rewritesLeft'] == 1


TWO_FIXES = WORLD_ENRICH.model_copy(update={'fixes': [*WORLD_ENRICH.fixes, WORLD_ENRICH.fixes[0].model_copy(
    update={'cardId': 'r', 'cardTitle': '리나', 'target': 'body', 'text': '항구 출신.'})]})


def enrich_two(monkeypatch):
    fake_agents(monkeypatch, plan(Step('world', task='enrich')))
    monkeypatch.setattr(tools.world_review, 'enrich', lambda request, data, world_id, revision: TWO_FIXES)
    thread = str(uuid4())
    write_turn(thread, request='카엘과 리나를 자세히 써줘', target=TARGET)
    return thread


def test_only_the_picked_world_proposals_are_applied_and_the_pick_is_recorded(monkeypatch):
    thread = enrich_two(monkeypatch)
    written = world_writer(monkeypatch)
    done = write_turn(thread, resume={'approved': True, 'selected': [1]})
    assert done.status == 'completed' and [f['cardId'] for _, _, fixes, _ in written for f in fixes] == ['r']
    assert (done.steps[0].approval, done.steps[0].selected) == ('approved', [1])


def test_approving_without_a_pick_applies_every_world_proposal(monkeypatch):
    thread = enrich_two(monkeypatch)
    written = world_writer(monkeypatch)
    done = write_turn(thread, resume={'approved': True})
    assert [f['cardId'] for _, _, fixes, _ in written for f in fixes] == ['k', 'r'] and done.steps[0].selected is None


def test_a_pick_outside_the_proposals_is_refused_and_the_wait_is_kept(monkeypatch):
    thread = enrich_two(monkeypatch)
    written = world_writer(monkeypatch)
    with pytest.raises(service.ResumeRejected):
        write_turn(thread, resume={'approved': True, 'selected': [2]})
    assert written == [] and asyncio.run(service.history(thread, 'user:1/work:1')).turns[-1].reply.awaitingApproval == 'world'


def test_a_pick_is_refused_when_no_world_proposal_is_waiting(monkeypatch):
    fake_agents(monkeypatch, plan('writing_editing'))
    applied = writer(monkeypatch)
    thread = str(uuid4())
    write_turn(thread, request='고쳐줘', target=TARGET, inputs={'writing_editing': PATCH})
    with pytest.raises(service.ResumeRejected):
        write_turn(thread, resume={'approved': True, 'selected': [0]})
    assert applied == []


def test_a_conversation_whose_summary_was_cut_off_can_still_be_renamed_and_rated():
    # 요약 노드가 끊겨 next=('summarize',)에 머물러도 턴은 저장됐으므로 진행 중으로 막지 않는다(#891 리뷰)
    thread = str(uuid4())
    reply = {'status': 'completed', 'steps': [], 'message': '답'}
    asyncio.run(service.CHAT.aupdate_state(service._config(thread, ME),
                                          {'scope': ME, 'turns': [{'request': '질문', 'qa': None, 'reply': reply}]}, as_node='finish'))
    assert history_of(thread)[0].next == ('summarize',)
    conversation('rename', thread, ME, '새 제목')
    conversation('feedback', thread, ME, 0, 'up')
    history = conversation('history', thread, ME)
    assert (history.title, history.turns[0].feedback) == ('새 제목', 'up')


# 진행 목록(activity) 리뷰 후속(#890)


def lines(events, label=None):
    """(라벨, 상태) 목록. label을 주면 그 줄만."""
    return [(d['label'], d['status']) for n, d in events if n == 'activity' and label in (None, d['label'])]


@pytest.mark.parametrize('drafted, fail, last', [
    (None, None, 'done'),
    (SimulationPlan(characterIds=['k']), None, 'done'),  # 되묻기는 실패가 아니라 끝난 작업이다
    (None, SimulationFailure(503, '시뮬레이션 계획에 실패했습니다.'), 'failed'),
])
def test_character_simulation_reports_its_own_activity_line(monkeypatch, drafted, fail, last):
    fake_agents(monkeypatch, plan('character_simulation'), drafted=drafted, fail={'sim_plan': fail} if fail else None)
    fake_scene(monkeypatch)
    assert lines(stream(REQUEST, target=TARGET, scope=SCOPE, activities=True), '인물 시뮬레이션') == [('인물 시뮬레이션', 'running'), ('인물 시뮬레이션', last)]


def test_an_unexpected_error_in_the_character_simulation_plan_marks_its_line_failed_and_is_raised_again(monkeypatch):
    fake_agents(monkeypatch, plan('character_simulation'), fail={'sim_plan': RuntimeError('boom')})
    events = stream(REQUEST, target=TARGET, scope=SCOPE, activities=True)
    assert lines(events, '인물 시뮬레이션') == [('인물 시뮬레이션', 'running'), ('인물 시뮬레이션', 'failed')]
    assert events[-1][0] == 'error'  # 예외를 삼키지 않고 올려 스트림이 오류로 끝난다


def ask_lines(monkeypatch, call):
    """_ask를 직접 실행해 진행 목록 보고 (id, 상태)와 결과를 돌려준다. 예외는 그대로 올라오므로 호출한 쪽이 본다."""
    seen = []
    monkeypatch.setattr(tools.agent_runtime, 'report', lambda id, label, status, target=None, feature=None: seen.append((id, label, status)))
    runtime = SimpleNamespace(context={}, state={}, tool_call_id='call-9', stream_writer=lambda event: None)
    return seen, lambda: tools._ask(runtime, 'story_context', call)


def test_an_unexpected_error_in_a_sub_agent_marks_its_line_failed_and_is_raised_again(monkeypatch):
    def boom(inputs, scope):
        raise RuntimeError('boom')
    seen, run_ask = ask_lines(monkeypatch, boom)
    with pytest.raises(RuntimeError):
        run_ask()
    assert [(label, status) for _, label, status in seen] == [('작품 질문', 'running'), ('작품 질문', 'failed')]


@pytest.mark.parametrize('error', [tools.Skipped('건너뜀'), tools.Clarify('어느 회차인가요?')])
def test_a_skipped_or_clarifying_sub_agent_ends_its_line_as_done(monkeypatch, error):
    def call(inputs, scope):
        raise error
    seen, run_ask = ask_lines(monkeypatch, call)
    run_ask()
    assert [(label, status) for _, label, status in seen] == [('작품 질문', 'running'), ('작품 질문', 'done')]


def test_activity_ids_are_fresh_per_call_not_the_model_tool_call_id(monkeypatch):
    seen, run_ask = ask_lines(monkeypatch, lambda inputs, scope: QaStepResult(claims=[], gaps=[]))
    run_ask()
    (first, _, _), (second, _, _) = seen
    assert first == second and first != 'call-9' and re.fullmatch(r'[0-9a-f]{32}', first)


@pytest.mark.parametrize('how', ['run', 'stream'])
@pytest.mark.parametrize('fn, args', [('rename', ('새 제목',)), ('feedback', (0, 'up'))])
def test_rename_and_rating_are_refused_while_this_process_runs_the_summary_and_work_again_after_it(monkeypatch, how, fn, args):
    # 요약이 도는 중(next=('summarize',))에 쓴 값은 곧 끝나는 요약 checkpoint가 부모로 삼은 옛 checkpoint의 다른 가지에 남아 사라진다(#891 리뷰)
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chats(thread, *TURNS[:5])
    started, release = threading.Event(), threading.Event()

    def slow_summary(text, turns):  # 동기 노드는 실행기 스레드에서 돌아 그사이 이벤트 루프는 다른 요청을 받는다
        started.set()
        release.wait(5)
        return '요약'

    monkeypatch.setattr(service, 'summarize', slow_summary)
    sixth = OrchestrationRequest(request=TURNS[5], conversation={'threadId': thread, 'scope': ME}, inputs={'story_context': QA})

    async def drain():
        return [event async for event in service.stream(sixth)]

    async def meanwhile():
        turn = asyncio.create_task(service.run(sixth) if how == 'run' else drain())
        try:
            await asyncio.to_thread(started.wait, 5)
            assert (await service.CHAT.aget_state(service._config(thread, ME))).next == ('summarize',)  # 끊겨 남은 대화와 checkpoint만으로는 구분되지 않는다
            with pytest.raises(service.ConversationBusy):
                await getattr(service, fn)(thread, ME, *args)
        finally:
            release.set()
        await turn

    asyncio.run(meanwhile())
    conversation('rename', thread, ME, '새 제목')  # 요약이 끝나면 다시 된다
    conversation('feedback', thread, ME, 0, 'up')
    history = conversation('history', thread, ME)
    assert (history.title, history.turns[0].feedback, summary_of(thread)) == ('새 제목', 'up', {'text': '요약', 'upTo': 1})


def test_qa_and_writing_search_with_the_scope_and_only_writing_pins_the_tail_while_review_and_world_take_no_scope(monkeypatch):
    # 업무 Agent별 원고 후보(#1055): Q&A·집필은 Elasticsearch, anchor(직전 회차 끝)는 집필만, 검수는 낱말 검색이라 토큰이 필요 없고 세계관 검토는 원고를 받지 않는다.
    from app.retrieval.models import RetrievalScope

    token = {'scopeToken': 'signed.token'}
    seen = []

    def novelbrain(*args, **kwargs):
        seen.append((kwargs.get('scope'), kwargs.get('manuscripts', 'search'), kwargs.get('tail', False), kwargs.get('rank_settings', False)))
        return [], [], [], {'published': 0, 'world': False}

    monkeypatch.setattr(tools, 'novelbrain_context', novelbrain)
    scope = RetrievalScope(scopeToken=token['scopeToken'])
    fake_agents(monkeypatch, plan('story_context'))
    write_turn(str(uuid4()), request='카엘은 누구야', target=TARGET, scope=scope)
    fake_agents(monkeypatch, plan(Step('writing_editing', task='plan')))
    write_turn(str(uuid4()), request='이어서 써줘', target=TARGET, scope=scope)
    review = fake_agents(monkeypatch, plan('manuscript_review'))
    write_turn(str(uuid4()), request='검수해줘', target=TARGET, inputs={'manuscript_review': REVIEW}, scope=scope)
    check = fake_agents(monkeypatch, plan(Step('world', task='check')))
    write_turn(str(uuid4()), request='설정 맞아?', target=TARGET, scope=scope)
    impact = fake_agents(monkeypatch, plan(Step('world', task='impact')))
    write_turn(str(uuid4()), request='설정을 바꾸면?', target=TARGET, scope=scope)
    assert seen == [(token, 'search', False, True), (token, 'search', True, False)]  # E5 설정 순서는 발췌 상한이 있는 Q&A만 요청한다
    assert 'scope' not in review[1][2]
    assert [call[2] for call in (*check, *impact) if call[0] == 'world_review_read'] == [{}, {}]


def test_a_summary_that_breaks_outside_the_failure_handling_does_not_leave_the_conversation_busy(monkeypatch):
    thread = str(uuid4())
    fake_agents(monkeypatch, plan('story_context'))
    chats(thread, *TURNS[:5])

    def broken(text, turns):
        raise RuntimeError('예상 밖 오류')  # SummaryFailure만 노드 안에서 삼킨다

    monkeypatch.setattr(service, 'summarize', broken)
    with pytest.raises(RuntimeError):
        chats(thread, TURNS[5])
    conversation('rename', thread, ME, '새 제목')  # 턴은 저장됐고 도는 실행은 없다
    assert conversation('history', thread, ME).title == '새 제목'
