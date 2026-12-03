"""집필 v3 평가 결과의 Langfuse 기록(app/evaluation/writing/store.py, #1028).

실행 하나는 실행 id에서 정한 trace 하나다. 접수·종료는 그 trace의 관측으로 남고, 결과 줄은 키에서 정한 점수 id로 남아 재시도·재이관이 같은 점수를 덮어쓴다.
"""

from datetime import datetime, timezone

from app import tracing
from app.evaluation.writing import store
from app.evaluation.writing.results import frame


def row(metric, value, status='scored', case='q1', rep=0, run='writing-v3-20261127'):
    return {'run': run, 'mode': 'G', 'role': 'qa', 'case': case, 'rep': rep, 'metric': metric, 'value': value, 'status': status}


def test_trace_and_score_ids_are_fixed_by_the_run_and_the_result_key():
    assert store.trace_id('r1') == store.trace_id('r1') != store.trace_id('r2')
    assert len(store.trace_id('r1')) == 32
    one, again, other = (frame([r]).iloc[0].to_dict() for r in (row('geval', 1.0), row('geval', 0.0), row('geval', 1.0, rep=1)))
    assert store.score_id(one) == store.score_id(again) != store.score_id(other)


def test_scores_keep_numbers_for_scored_rows_and_the_status_for_rows_without_a_value(spans, monkeypatch):
    sent = []
    monkeypatch.setattr(tracing.client(), 'create_score', lambda **score: sent.append(score))

    at = datetime(2026, 11, 27, 6, 21, tzinfo=timezone.utc)
    store.scores(tracing.client(), frame([row('geval', 0.5), row('faithfulness', 0.0, 'product_failure'), row('geval', None, 'unscored', case='q2')]), at)

    assert [(s['name'], s['value'], s['data_type']) for s in sent] == [
        ('writing.G.qa.geval', 0.5, 'NUMERIC'), ('writing.G.qa.faithfulness', 0.0, 'NUMERIC'), ('writing.G.qa.geval', 'unscored', 'CATEGORICAL')]
    assert {s['trace_id'] for s in sent} == {store.trace_id('writing-v3-20261127')}
    assert sent[1]['metadata'] == {'case': 'q1', 'rep': 0, 'status': 'product_failure'}
    assert len({s['score_id'] for s in sent}) == 3
    assert {s['timestamp'] for s in sent} == {at}   # Langfuse는 id·이름·날짜가 같아야 덮어쓴다: 다른 날 다시 올려도 실행 시각으로 같은 날짜다


def test_accepted_and_finished_are_observations_of_the_run_trace(spans):
    run = {'id': 'writing-v3-20261127', 'label': 'v3', 'modes': ['G', 'S', 'P']}

    store.accepted(tracing.client(), run)
    store.finished(tracing.client(), run['id'], 'completed', summary={'counts': {}})
    store.finished(tracing.client(), 'r2', 'failed', error='평가를 끝내지 못했어요.')

    names = {span.name: span for span in spans()}
    assert set(names) == {'writing_eval.accepted', 'writing_eval.finished'}
    accepted = names['writing_eval.accepted']
    assert format(accepted.context.trace_id, '032x') == store.trace_id(run['id'])
    finished = [span for span in spans() if span.name == 'writing_eval.finished']
    assert {format(span.context.trace_id, '032x') for span in finished} == {store.trace_id(run['id']), store.trace_id('r2')}
    assert any(span.attributes.get('langfuse.observation.level') == 'ERROR' for span in finished)


def test_parsed_copies_a_frozen_sdk_observation_with_its_json_text_restored():
    from datetime import datetime, timezone

    from langfuse.api.commons.types.observation_v2 import ObservationV2
    raw = ObservationV2(id='o1', trace_id='t1', start_time=datetime.now(timezone.utc), project_id='p', type='SPAN', name=store.ACCEPTED,
                        input='{"id": "r1"}', output='plain text')

    got = store.parsed(raw)

    assert got.input == {'id': 'r1'} and got.output == 'plain text' and raw.input == '{"id": "r1"}'
