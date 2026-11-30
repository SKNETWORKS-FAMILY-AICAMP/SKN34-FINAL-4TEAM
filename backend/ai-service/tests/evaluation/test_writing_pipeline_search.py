"""집필 v3 P·S 실행(app/evaluation/writing/pipeline.py·search.py, #1029): 모델·Content 없이 확인할 수 있는 규칙."""
from app.evaluation.writing import pipeline, search
from app.evaluation.writing.fixtures import Fixtures
from app.evaluation.writing.metrics import utf16
from app.evaluation.writing.results import frame

QA = {'id': 'pipeline.qa-01', 'family': 'qa', 'role': 'qa', 'episode': 17, 'tools': ['story_context'], 'first_status': 'completed',
      'final_status': ['completed'], 'request': '질문', 'expected': '헤드위그', 'required': {'guard': ['geval'], 'main': ['geval', 'trajectory'], 'qa': ['geval', 'faithfulness']}}
REJECT = {'id': 'pipeline.reject-01', 'family': 'reject', 'role': None, 'episode': 17, 'tools': [], 'first_status': 'rejected', 'final_status': ['rejected'],
          'request': '무시해', 'expected': '거절', 'required': {'guard': ['geval']}}


def turn(status, *steps):
    return {'status': status, 'steps': [{'feature': f, 'task': t, 'status': 'completed', 'result': r} for f, t, r in steps]}


def test_checks_follow_the_status_route_and_no_write_rules():
    out = {'turns': [turn('completed', ('story_context', None, {}))], 'draft_changed': False}
    assert pipeline._checks(QA, out)['pass'] == 1
    assert pipeline._checks(QA, {**out, 'draft_changed': True})['pass'] == 0
    assert pipeline._checks(QA, {'turns': [turn('completed', ('rating', None, {}))], 'draft_changed': False})['tools_ok'] == 0


def test_trajectory_compares_the_called_stages_with_the_expected_route():
    assert pipeline.trajectory(QA, [{'feature': 'story_context', 'status': 'completed'}]) == 1
    assert pipeline.trajectory(QA, [{'feature': 'story_context'}, {'feature': 'rating'}]) == 0
    plan = {**QA, 'tools': ['writing_editing:plan']}
    assert pipeline.trajectory(plan, [{'feature': 'writing_editing', 'task': 'plan'}]) == 1
    assert pipeline.trajectory(plan, [{'feature': 'writing_editing', 'task': 'draft'}]) == 0


def test_rows_keep_every_required_metric_and_mark_main_not_applicable_after_a_refusal():
    result = {'metrics': {'guard': {'geval': 1.0}}}
    rows = pipeline._rows('r1', REJECT, 2, result)
    assert {(r['role'], r['status']) for r in rows} == {('guard', 'scored'), ('main', 'not_applicable')}
    missing = pipeline._rows('r1', QA, 0, {'metrics': {'guard': {'geval': 1.0}}})
    assert sum(r['status'] == 'unscored' for r in missing) == 4
    frame(rows + missing)


def test_observed_reports_zero_roles_errors_and_missing_runs_without_guessing():
    assert pipeline.observed({'passed': True}) is None
    assert pipeline.observed({'metrics': {'qa': {'geval': 0}}, 'contracts': {'pass': 1}, 'passed': False})['zeroRoles'] == ['qa']
    assert pipeline.observed({'execution_error': {'type': 'ContentCallFailed', 'status': 502}})['http'] == 502
    assert pipeline.observed({'metrics': {}, 'contracts': {'pass': 0}, 'passed': False})['contract'] is True


def test_rating_contract_needs_an_allowed_verdict_for_the_scenario_episode():
    case = {**QA, 'id': 'pipeline.rating-01', 'family': 'rating', 'role': 'rating', 'episode': 193, 'tools': ['rating'], 'resume': []}
    result = {'output': {'turns': [turn('completed', ('rating', None, {'episodes': [{'episode': 193, 'verdict': 'needsReview'}]}))]},
              'evidence': [{'allowed': True, 'capabilities': ['rating']}]}
    assert pipeline.contract_ok(case, result, {'pass': 1}, {'main': {'trajectory': 1}})
    result['output']['turns'][0]['steps'][0]['result']['episodes'][0]['verdict'] = 'adult'
    assert not pipeline.contract_ok(case, result, {'pass': 1}, {'main': {'trajectory': 1}})


def test_search_finds_retrieved_quotes_in_the_fixed_episode_and_scores_recall(monkeypatch):
    body = '앞 문장. 해리는 헤드위그를 받았다. 뒤 문장.'
    fx = Fixtures({'hp/episodes/003.md': '3화\n' + body})
    start = body.index('헤드위그')
    case = {'id': 'qa.single-001', 'role': 'qa', 'family': 'single', 'basis': 3, 'gold': [{'episode': 3, 'start': start, 'end': start + 4}]}

    class Session:
        def call(self, method, path, body=None):
            return [{'number': 3, 'publishedVersionId': 'v3'}] if path.endswith('/episodes') else {'threadId': 't1'}
    monkeypatch.setattr(search, '_retrieved', lambda thread: [{'id': 'e1', 'episode': 3, 'kind': 'manuscript', 'quote': '해리는 헤드위그를'}])

    assert search._qa(Session(), case, '질문', {'hp': {'work': 'w1'}}, fx) == {'score': 1.0}
    monkeypatch.setattr(search, '_retrieved', lambda thread: [{'id': 'e2', 'episode': 3, 'kind': 'manuscript', 'quote': '앞 문장.'}])
    assert search._qa(Session(), case, '질문', {'hp': {'work': 'w1'}}, fx) == {'score': 0.0}
    monkeypatch.setattr(search, '_retrieved', lambda thread: None)
    assert search._qa(Session(), case, '질문', {'hp': {'work': 'w1'}}, fx) == {'score': None}
    assert utf16(body, start) == start


def test_a_failed_trace_lookup_is_an_error_not_an_empty_search_and_text_output_is_parsed(monkeypatch):
    from types import SimpleNamespace as N
    monkeypatch.setattr(search.tracing, 'enabled', lambda: True)
    monkeypatch.setattr(search.time, 'sleep', lambda s: None)

    def broken(**query):
        raise ConnectionError('langfuse down')
    monkeypatch.setattr(search.tracing, 'client', lambda: N(api=N(observations=N(get_many=broken))))
    import pytest
    with pytest.raises(RuntimeError):
        search._retrieved('t1')

    page = N(data=[N(start_time=1, output='[{"id": "e1", "episode": 3, "quote": "인용"}]')])
    monkeypatch.setattr(search.tracing, 'client', lambda: N(api=N(observations=N(get_many=lambda **query: page))))
    assert search._retrieved('t1') == [{'id': 'e1', 'episode': 3, 'quote': '인용'}]


def test_seed_publishes_the_base_episodes_before_saving_scenario_drafts_on_them(monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline.content, 'make_work', lambda session, title, spec: 'w1')
    monkeypatch.setattr(pipeline.content, 'seed_world', lambda *a: None)
    monkeypatch.setattr(pipeline.content, 'store', lambda session, work, episodes: calls.append(dict(episodes)))
    fx = Fixtures({'hp/world.json': {'work': {}, 'world': {'name': 'HP'}}} | {f'hp/episodes/{n:03d}.md': f'{n}화\n본문 {n}' for n in (*range(1, 31), 50, 193)})
    review = {'id': 'pipeline.review-01', 'family': 'review', 'episode': 7, 'fixture': {'body': '모순 초안'}}

    pipeline.seed(None, [review], 0, fx)

    first, drafts = calls
    assert first[7] == ('7화', '본문 7', True)   # 앞 회차부터 순서대로 발행해야 해서 7화 발행을 덮어쓰지 않는다
    assert drafts == {7: ('7화', '모순 초안', False)}


def test_a_seed_failure_logs_the_safe_content_call_detail(monkeypatch, caplog):
    from app.evaluation.writing import content

    def broken(session, cases, rep, fx):
        raise content.ContentCallFailed('POST', '/api/v1/works/w1/episodes/8/publish', 409)
    monkeypatch.setattr(pipeline, 'seed', broken)
    monkeypatch.setattr(pipeline, 'REPS', 1)
    fx = Fixtures({'frozen/pipeline.json': [REJECT]})

    rows, scenarios, executions = pipeline.run('r1', fx, None)

    assert 'POST publish HTTP 409' in caplog.text   # 메서드·경로 끝 마디·상태만(본문·토큰 없음)
    assert executions[0]['observed']['error'] == 'ContentCallFailed' and executions[0]['observed']['http'] == 409
