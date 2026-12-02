"""집필 v3 평가 실행 기록(app/evaluation/writing/runs.py, #1029): 접수·상태·조회·워커 실행.

상태는 실행 trace의 관측으로 정한다: 종료(finished) 관측의 status, 없으면 시작(started) = 실행 중, 접수(accepted)만 = 대기.
대기가 QUEUED_LIMIT·실행이 RUNNING_LIMIT을 넘으면 실패(워커 응답 없음)로 본다.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.evaluation.writing import runs, store
from app.evaluation.writing.models import WritingEvaluationRequest
from app.evaluation.writing.results import frame

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)


def obs(name, run_id, at, **io):
    return SimpleNamespace(name=name, trace_id=store.trace_id(run_id), start_time=at, input=io.get('input'), output=io.get('output'))


def accepted(run_id, at, role=None, **extra):
    modes = ['P'] if role is None else ['G', 'N']
    return obs(store.ACCEPTED, run_id, at, input={'id': run_id, 'label': 'v3', 'source': 'run', 'modes': modes,
                                                   'roles': list(runs.ROLES) if role is None else [role], 'startedAt': at.isoformat(), **extra})


@pytest.fixture
def seen(monkeypatch):
    observations = []
    monkeypatch.setattr(runs, '_observations', lambda client, **query: [o for o in observations
                                                                         if all(getattr(o, k) == v for k, v in query.items() if k in ('name', 'trace_id'))])
    monkeypatch.setattr(runs, '_client', lambda: SimpleNamespace(flush=lambda: None))
    return observations


def test_status_follows_the_last_observation_and_a_silent_worker_fails_the_run(seen):
    seen += [accepted('a', NOW - timedelta(minutes=5)),
             accepted('b', NOW - timedelta(hours=1)), obs(store.STARTED, 'b', NOW - timedelta(minutes=50)),
             accepted('c', NOW - timedelta(hours=2)), obs(store.FINISHED, 'c', NOW - timedelta(hours=1), output={'status': 'completed', 'summary': None, 'error': None}),
             accepted('d', NOW - timedelta(hours=2)),
             accepted('e', NOW - timedelta(days=1)), obs(store.STARTED, 'e', NOW - timedelta(days=1))]

    found = {run.id: run for run in runs.list_runs(NOW).items}

    assert {k: v.status for k, v in found.items()} == {'a': 'queued', 'b': 'running', 'c': 'completed', 'd': 'failed', 'e': 'failed'}
    assert found['d'].error == runs.NO_WORKER and found['c'].finishedAt == (NOW - timedelta(hours=1)).isoformat()
    assert [run.id for run in runs.list_runs(NOW).items] == ['a', 'b', 'c', 'd', 'e']   # 최신 접수 먼저


def test_the_latest_finish_wins_when_a_run_was_recorded_twice(seen):
    seen += [accepted('v3', NOW - timedelta(days=3)),
             obs(store.FINISHED, 'v3', NOW - timedelta(days=2), output={'status': 'failed', 'summary': None, 'error': '이전'}),
             obs(store.FINISHED, 'v3', NOW - timedelta(days=1), output={'status': 'completed', 'summary': None, 'error': None})]

    assert runs.get_run('v3', NOW).status == 'completed'


def test_detail_carries_the_summary_and_an_unknown_run_is_404(seen):
    summary = {'counts': {'G': {'planned': 1, 'scored': 1}}, 'roles': [{'role': 'qa', 'metrics': []}]}
    seen += [accepted('v3', NOW - timedelta(days=3)), obs(store.FINISHED, 'v3', NOW - timedelta(days=2), output={'status': 'completed', 'summary': summary, 'error': None})]

    assert runs.get_run('v3', NOW).summary.counts['G'].scored == 1
    with pytest.raises(runs.WritingEvaluationFailure) as error:
        runs.get_run('nope', NOW)
    assert error.value.status == 404


def test_records_from_before_novelbrain_drop_the_old_search_mode_instead_of_failing(seen):
    summary = {'counts': {'G': {'planned': 1, 'scored': 1}, 'S': {'planned': 1, 'scored': 1}},
               'roles': [{'role': 'qa', 'metrics': [{'mode': 'S', 'metric': 'recall_at_8', 'mean': 0.5, 'scored': 1, 'planned': 1, 'productFailures': 0,
                                                     'unscored': 0, 'notApplicable': 0}]}]}
    old = accepted('old', NOW - timedelta(days=3), role='qa')
    old.input['modes'] = ['G', 'S']
    seen += [old, obs(store.FINISHED, 'old', NOW - timedelta(days=2), output={'status': 'completed', 'summary': summary, 'error': None})]

    assert runs.list_runs(NOW).items[0].modes == ['G']
    detail = runs.get_run('old', NOW)
    assert detail.modes == ['G'] and set(detail.summary.counts) == {'G'} and detail.summary.roles[0].metrics == []


def test_start_records_the_run_then_queues_it(seen, monkeypatch):
    events = []
    monkeypatch.setattr(runs, '_prompts', lambda client, roles: {})
    monkeypatch.setattr(store, 'accepted', lambda client, run: events.append(('accepted', run)))
    monkeypatch.setattr(runs, '_enqueue', lambda run: events.append(('queued', run['id'])))

    accepted_run = runs.start(WritingEvaluationRequest(role='qa'), NOW)

    (kind, run), (queued, run_id) = events
    assert (kind, queued, run_id) == ('accepted', 'queued', accepted_run.runId)
    assert run['modes'] == ['G', 'N'] and run['roles'] == ['qa'] and run['source'] == 'run' and run['startedAt'] == NOW.isoformat()
    assert accepted_run.runId.startswith('writing-qa-')


def test_roles_without_novelbrain_run_generation_only_and_the_pipeline_runs_every_role(seen, monkeypatch):
    sent = []
    monkeypatch.setattr(runs, '_prompts', lambda client, roles: {})
    monkeypatch.setattr(store, 'accepted', lambda client, run: sent.append(run))
    monkeypatch.setattr(runs, '_enqueue', lambda run: None)

    runs.start(WritingEvaluationRequest(role='guard'), NOW)
    runs.start(WritingEvaluationRequest(), NOW)
    runs.start(WritingEvaluationRequest(role='research'), NOW)   # 고증 조사는 NovelBrain을 쓰지 않는다(옛 S도 없앴다)
    runs.start(WritingEvaluationRequest(role='editing'), NOW)

    assert sent[0]['modes'] == ['G'] and sent[1]['modes'] == ['P'] and sent[1]['roles'] == list(runs.ROLES)
    assert sent[2]['modes'] == ['G'] and sent[3]['modes'] == ['G', 'N']


def test_start_refuses_while_the_same_target_is_queued_or_running(seen, monkeypatch):
    monkeypatch.setattr(runs, '_prompts', lambda client, roles: {})
    seen += [accepted('busy', NOW - timedelta(minutes=1), role='qa')]

    with pytest.raises(runs.WritingEvaluationFailure) as error:
        runs.start(WritingEvaluationRequest(role='qa'), NOW)
    assert error.value.status == 409


def test_a_run_that_could_not_be_queued_is_closed_as_failed(seen, monkeypatch):
    finished = []
    monkeypatch.setattr(runs, '_prompts', lambda client, roles: {})
    monkeypatch.setattr(store, 'accepted', lambda client, run: None)
    monkeypatch.setattr(store, 'finished', lambda client, run_id, status, **kw: finished.append((status, kw.get('error'))))

    def broken(run):
        raise ConnectionError('amqp://user:secret@broker')
    monkeypatch.setattr(runs, '_enqueue', broken)

    with pytest.raises(runs.WritingEvaluationFailure) as error:
        runs.start(WritingEvaluationRequest(), NOW)
    assert error.value.status == 503 and finished == [('failed', runs.NOT_QUEUED)]


def test_the_worker_records_start_scores_and_the_summary(monkeypatch):
    events = []
    results = frame([{'run': 'r1', 'mode': 'G', 'role': 'qa', 'case': 'q1', 'rep': 0, 'metric': 'geval', 'value': 1.0, 'status': 'scored'}])
    monkeypatch.setattr(runs, '_client', lambda: SimpleNamespace(flush=lambda: events.append('flush')))
    monkeypatch.setattr(store, 'started', lambda client, run_id: events.append('started'))
    monkeypatch.setattr(store, 'scores', lambda client, rows, at: events.append(('scores', len(rows), at)))
    monkeypatch.setattr(store, 'finished', lambda client, run_id, status, **kw: events.append(('finished', status, kw.get('summary') is not None, kw.get('error'))))
    monkeypatch.setattr(runs.runner, 'run', lambda run: (results, None, None))

    runs.run_job({'id': 'r1', 'modes': ['G'], 'roles': ['qa'], 'startedAt': NOW.isoformat()})

    assert events == ['started', ('scores', 1, NOW), ('finished', 'completed', True, None), 'flush']


def test_a_failing_run_is_closed_with_a_fixed_message_and_no_details(monkeypatch, caplog):
    events = []
    monkeypatch.setattr(runs, '_client', lambda: SimpleNamespace(flush=lambda: None))
    monkeypatch.setattr(store, 'started', lambda client, run_id: None)
    monkeypatch.setattr(store, 'finished', lambda client, run_id, status, **kw: events.append((status, kw.get('error'))))

    def broken(run):
        raise RuntimeError('원고 본문이 섞인 오류')
    monkeypatch.setattr(runs.runner, 'run', broken)

    runs.run_job({'id': 'r1', 'modes': ['P'], 'roles': list(runs.ROLES), 'startedAt': NOW.isoformat()})

    assert events == [('failed', runs.RUN_FAILED)]
    assert '원고 본문' not in caplog.text and 'RuntimeError' in caplog.text


def test_prompts_record_the_production_version_of_each_role_prompt():
    versions = {'story_context.answer': 4}
    client = SimpleNamespace(get_prompt=lambda name, label: SimpleNamespace(version=versions.get(name, 1)))

    used = runs._prompts(client, ['qa', 'review'])

    assert used['qa'] == {'source': 'langfuse', 'versions': {'story_context.answer': 4}}
    assert used['review']['versions'] == {'manuscript_review.mechanical': 1, 'manuscript_review.semantic': 1}



def test_observation_io_that_comes_back_as_json_text_is_parsed():
    from types import SimpleNamespace as N
    page = N(data=[N(name=store.ACCEPTED, trace_id='t', start_time=NOW, input='{"id": "a"}', output='{"status": "completed"}')], meta=N(cursor=None))
    client = N(api=N(observations=N(get_many=lambda **query: page if 'parse_io_as_json' not in query else pytest.fail('Langfuse v4는 parseIoAsJson을 거절한다'))))

    found = runs._observations(client, name=store.ACCEPTED)

    assert found[0].input == {'id': 'a'} and found[0].output == {'status': 'completed'}


def test_a_run_detail_reads_by_name_within_the_window_never_by_trace_alone(monkeypatch):
    queries = []

    def observations(client, **query):
        queries.append(query)
        return [accepted('v3', NOW - timedelta(days=3))] if query.get('name') == store.ACCEPTED else []
    monkeypatch.setattr(runs, '_observations', observations)
    monkeypatch.setattr(runs, '_client', lambda: SimpleNamespace(flush=lambda: None))

    assert runs.get_run('v3', NOW).status == 'failed'   # 접수만 있고 오래돼 워커 없음
    assert queries and all('name' in q and 'from_start_time' in q and 'trace_id' not in q for q in queries)   # trace만으로 거르면 Langfuse가 전 기간을 훑어 느리다(E2E)
