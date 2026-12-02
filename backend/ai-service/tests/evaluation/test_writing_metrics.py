"""집필 평가 지표(app/evaluation/writing/metrics.py): P·latest는 2026-11-27 v3 실행의 metrics_v3.py와 그 단위 테스트를 그대로 옮긴 회귀 테스트이고(#1028),
N(NovelBrain)은 docs/evaluation/novelbrain.md·retrieval.md의 Recall·MRR·미래 누설을 업무 Agent가 모델에 보내는 근거에 적용한 것이다."""

from app.evaluation.writing.metrics import evidence_mrr, evidence_recall, future_leak, latest, pipeline_total


def test_evidence_recall_counts_each_expected_span_or_ref_once_over_everything_sent():
    expected = [(7, 2, 4), (7, 9, 12), 'card:one', 'card:two', (7, 2, 4)]
    sent = [(7, 1, 3), (7, 1, 3), 'card:one', *(f'noise:{i}' for i in range(20)), (8, 9, 12)]   # 다른 회차의 같은 위치는 맞지 않다

    assert evidence_recall(expected, sent) == 0.5   # 겹친 구간 1 + 카드 1, 기대 근거 4개(같은 것은 한 번)
    assert evidence_recall([(7, 2, 4)], [(7, 4, 9)]) == 0   # 끝이 닿기만 하면 겹침이 아니다


def test_evidence_mrr_is_the_reciprocal_rank_of_the_first_expected_item_sent():
    assert evidence_mrr(['card:two', 'card:one'], ['noise', 'card:one', 'card:two']) == 0.5
    assert evidence_mrr([(3, 0, 10)], [(2, 0, 10), (3, 5, 6), 'card:x']) == 0.5
    assert evidence_mrr(['card:one'], ['noise']) == 0


def test_future_leak_is_one_when_anything_sent_comes_after_the_basis_episode():
    assert future_leak([1, 3, None], 3) == 0   # 회차가 없는 항목(관계·이야기 전 기억)은 세지 않는다
    assert future_leak([1, 4], 3) == 1
    assert future_leak([], 3) == 0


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
