"""집필 v3 평가 실행기(app/evaluation/writing/runner.py, #1029): 모드·역할에 따라 G·N·P를 고르고 결과를 계약으로 검증한다."""
from types import SimpleNamespace

import pytest

from app.evaluation.writing import fixtures, generation, novelbrain, pipeline, runner


def row(mode, role, metric='geval'):
    return {'run': 'r1', 'mode': mode, 'role': role, 'case': 'c1', 'rep': 0, 'metric': metric, 'value': 1.0, 'status': 'scored'}


@pytest.fixture
def calls(monkeypatch):
    seen = []
    monkeypatch.setattr(fixtures, 'load', lambda client: 'fx')
    monkeypatch.setattr(runner.tracing, 'client', lambda: None)
    monkeypatch.setattr(runner, 'Session', lambda: seen.append('session') or 'session')
    monkeypatch.setattr(generation, 'run', lambda run_id, role, fx: seen.append(('G', role)) or [row('G', role)])
    monkeypatch.setattr(novelbrain, 'run', lambda run_id, role, fx: seen.append(('N', role)) or [row('N', role, 'evidence_recall')])
    monkeypatch.setattr(pipeline, 'run', lambda run_id, fx, session: seen.append(('P', session)) or ([row('P', 'guard')], [{'case': 'c1'}], [{'case': 'c1', 'rep': 0}]))
    return seen


def test_a_role_run_does_generation_then_novelbrain_for_that_role_only_without_a_writer_session(calls):
    results, scenarios, executions = runner.run({'id': 'r1', 'modes': ['G', 'N'], 'roles': ['qa']})

    assert calls == [('N', 'qa'), ('G', 'qa')]   # 공짜인 N을 먼저: N 자료가 없어 실패해도 유료 G를 쓰기 전에 끝난다. 작가 계정도 열지 않는다
    assert len(results) == 2 and scenarios is None and executions is None


def test_generation_alone_needs_no_writer_session_and_the_pipeline_returns_its_scenarios(calls):
    runner.run({'id': 'r1', 'modes': ['G'], 'roles': ['guard']})
    assert calls == [('G', 'guard')]

    calls.clear()
    results, scenarios, executions = runner.run({'id': 'r1', 'modes': ['P'], 'roles': ['guard']})
    assert calls == ['session', ('P', 'session')] and scenarios == [{'case': 'c1'}] and executions == [{'case': 'c1', 'rep': 0}]
