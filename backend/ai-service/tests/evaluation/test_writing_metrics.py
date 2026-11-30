"""집필 v3 평가 지표(app/evaluation/writing/metrics.py): 2026-11-27 v3 실행의 metrics_v3.py와 그 단위 테스트를 그대로 옮긴 회귀 테스트다(#1028)."""

from app.evaluation.writing.metrics import latest, pipeline_total, recall_at_8, relation_accuracy, utf16


def test_recall_counts_each_expected_span_or_card_once_and_uses_first_eight():
    expected = [(7, 2, 4), (7, 9, 12), 'card:one', 'card:two']
    hits = [(7, 1, 3), (7, 1, 3), 'card:one', *(f'noise:{i}' for i in range(5)), (7, 9, 10)]
    assert recall_at_8(expected, hits) == 0.5
    assert utf16('가😀나', 2) == 3


def test_relation_direction_symmetric_and_scope():
    one = ('a', 'b', 'rival', 'symmetric', 'asserted')
    rev = ('b', 'a', 'rival', 'symmetric', 'asserted')
    assert relation_accuracy([one], [rev], True, 'ok') == 1
    directed = ('a', 'b', 'guards', 'directed', 'asserted')
    wrong = ('b', 'a', 'guards', 'directed', 'asserted')
    assert relation_accuracy([directed], [wrong], True, 'ok') == 0
    assert relation_accuracy([directed], [directed, one], False, 'ok') == 1
    assert relation_accuracy([directed], [directed, one], True, 'ok') == 0


def test_empty_normal_product_and_instrumentation_status():
    assert relation_accuracy([], [], True, 'ok') == 1
    assert relation_accuracy([], [], True, 'product') == 0
    assert relation_accuracy([], [], True, 'meter') is None


def test_pipeline_uses_role_macro_average_partial_and_not_applicable():
    required = {str(i): {'guard': ('geval',)} for i in range(8)}
    required['7'] = {'guard': ('geval', 'route')}
    cases = [{str(i): {'guard': {'geval': 1}} for i in range(7)} | {'7': {'guard': {'geval': 0.5, 'route': 0}}}]
    assert pipeline_total(required, cases, ['guard'])[0] == 90.625
    roles = tuple(str(i) for i in range(8))
    expected = {'p': {role: ('score',) for role in roles}}
    actual = {'p': {role: {'score': int(role != '7')} for role in roles}}
    assert pipeline_total(expected, [actual], roles)[0] == 87.50
    del actual['p']['7']['score']
    assert pipeline_total(expected, [actual], roles)[0] is None
    assert pipeline_total({'p': {'0': ('score',)}}, [actual], roles)[0] is None


def test_latest_uses_id_and_repetition_key():
    rows = [{'id': 'a', 'rep': 0, 'result': 'saved'},
            {'id': 'a', 'rep': 1}, {'id': 'a', 'rep': 0, 'result': 'rescored'}]
    assert len(latest(rows, 'id', 'rep')) == 2
    assert latest(rows, 'id', 'rep')[('a', 0)]['result'] == 'rescored'
