"""집필 v3 평가 결과 계약·집계(app/evaluation/writing/results.py, #1028).

결과 한 줄은 run·mode·role·case·rep·metric 키의 지표 하나다. 재시도·재채점은 같은 키의 마지막 줄이 이기고, Pandera 스키마가 범위·상태·키 유일을 확인한다.
공식 P는 실행별 적용 지표 평균 → 역할별 평균 → 8역할 동일 비중 평균 × 100이고, 필수 점수가 하나라도 없으면 보류(None)다.
"""

import pandas as pd
import pandera.errors
import pytest

from app.evaluation.writing import results
from app.evaluation.writing.results import ROLES, frame, summarize


def row(mode, role, case, metric, value, status='scored', rep=0, run='r1'):
    return {'run': run, 'mode': mode, 'role': role, 'case': case, 'rep': rep, 'metric': metric, 'value': value, 'status': status}


def metric(summary, role, mode, name):
    found = [m for m in next(r for r in summary['roles'] if r['role'] == role)['metrics'] if m['mode'] == mode and m['metric'] == name]
    return found[0] if found else None


def test_frame_keeps_the_last_row_of_a_key_so_a_retry_overwrites_instead_of_counting_twice():
    rows = frame([row('G', 'qa', 'q1', 'geval', None, 'unscored'), row('G', 'qa', 'q1', 'geval', 0.75), row('G', 'qa', 'q2', 'geval', 1.0)])

    assert len(rows) == 2
    assert rows.set_index('case').loc['q1', 'value'] == 0.75


@pytest.mark.parametrize('bad', [
    row('G', 'qa', 'q1', 'geval', 1.5),                       # 0~1 밖
    row('G', 'qa', 'q1', 'geval', None),                      # 채점했는데 값이 없다
    row('G', 'qa', 'q1', 'geval', 0.5, 'unscored'),           # 미채점인데 값이 있다
    row('G', 'qa', 'q1', 'geval', 0.4, 'product_failure'),    # 제품 실패는 0점이다
    row('G', 'qa', 'q1', 'geval', 0.5, 'done'),               # 모르는 상태
    row('G', 'novelist', 'q1', 'geval', 0.5),                 # 8역할 밖
    row('R', 'qa', 'q1', 'geval', 0.5),                       # 과거 R 모드는 v3에 없다
    row('S', 'qa', 'q1', 'recall_at_8', 0.5),                 # 검색(S) 평가는 NovelBrain(N)으로 바뀌었다
    {**row('G', 'qa', 'q1', 'geval', 0.5), 'rep': -1},
])
def test_schema_rejects_rows_outside_the_contract(bad):
    with pytest.raises(pandera.errors.SchemaErrors):
        frame([bad])


def test_schema_rejects_a_duplicate_key_and_counts_may_exceed_one():
    with pytest.raises(pandera.errors.SchemaErrors):
        one = frame([row('G', 'qa', 'q1', 'geval', 0.5)])
        results.RESULTS.validate(pd.concat([one, one], ignore_index=True), lazy=True)
    assert frame([row('G', 'guard', 'g1', 'caps_tp', 3)]).iloc[0]['value'] == 3   # 기능 선택 TP/FP/FN은 개수라 1을 넘는다


def test_generation_metrics_count_product_failure_as_zero_and_leave_judge_failures_out_of_the_mean():
    summary = summarize(frame([
        row('G', 'qa', 'q1', 'geval', 1.0), row('G', 'qa', 'q1', 'faithfulness', 0.5),
        row('G', 'qa', 'q2', 'geval', 0.0, 'product_failure'), row('G', 'qa', 'q2', 'faithfulness', 0.0, 'product_failure'),
        row('G', 'qa', 'q3', 'geval', None, 'unscored'), row('G', 'qa', 'q3', 'faithfulness', None, 'not_applicable'),
        row('G', 'qa', 'q1', 'answer_correct', 1),
        row('N', 'qa', 'q1', 'evidence_recall', 0.5), row('N', 'qa', 'q2', 'evidence_recall', 1.0),
        row('N', 'qa', 'q1', 'future_leak', 0), row('N', 'qa', 'q2', 'future_leak', 1),
        row('N', 'qa', 'q3', 'evidence_recall', None, 'not_applicable'), row('N', 'qa', 'q3', 'future_leak', 0),   # 정답 근거가 없는 미래 문항
    ]))

    geval = metric(summary, 'qa', 'G', 'geval')
    assert (geval['mean'], geval['scored'], geval['planned'], geval['productFailures'], geval['unscored']) == (0.5, 2, 3, 1, 1)
    faith = metric(summary, 'qa', 'G', 'faithfulness')
    assert (faith['mean'], faith['scored'], faith['planned'], faith['notApplicable']) == (0.25, 2, 2, 1)
    assert metric(summary, 'qa', 'N', 'evidence_recall')['mean'] == 0.75
    assert metric(summary, 'qa', 'N', 'future_leak')['mean'] == pytest.approx(1 / 3)
    assert summary['counts']['G'] == {'planned': 3, 'scored': 2}   # 진단 지표(answer_correct)는 채점 완료 판정에 넣지 않는다
    assert summary['counts']['N'] == {'planned': 3, 'scored': 3}   # 비적용 지표는 사례의 채점 완료를 막지 않는다
    assert metric(summary, 'guard', 'G', 'geval') is None   # 돌리지 않은 역할은 숨기지 않고 빈 지표다


def test_guard_capability_f1_sums_true_and_false_positives_before_dividing():
    summary = summarize(frame([
        row('G', 'guard', 'g1', 'geval', 1.0), row('G', 'guard', 'g1', 'caps_tp', 1), row('G', 'guard', 'g1', 'caps_fp', 0), row('G', 'guard', 'g1', 'caps_fn', 0),
        row('G', 'guard', 'g2', 'geval', 1.0), row('G', 'guard', 'g2', 'caps_tp', 1), row('G', 'guard', 'g2', 'caps_fp', 2), row('G', 'guard', 'g2', 'caps_fn', 1),
    ]))

    f1 = metric(summary, 'guard', 'G', 'f1')
    assert (f1['mean'], f1['scored']) == (4 / 7, 2)   # 사례별 F1 평균(0.7)이 아니라 2·2 / (2·2 + 2 + 1)
    assert metric(summary, 'guard', 'G', 'caps_tp') is None


def pipeline(case_rows, executions=None):
    scenarios = [{'case': c, 'label': c, 'role': None, 'expected': '기대'} for c in sorted({r['case'] for r in case_rows})]
    executions = executions or [{'case': r['case'], 'rep': r['rep'], 'passed': True, 'traceId': None, 'observed': None} for r in case_rows]
    unique = {(e['case'], e['rep']): e for e in executions}
    return summarize(frame(case_rows), scenarios, list(unique.values()))


def test_official_pipeline_score_is_the_equal_weight_mean_of_the_eight_roles():
    rows = [row('P', role, 'p1', 'geval', 1.0 if role != 'rating' else 0.0) for role in ROLES]
    rows += [row('P', 'main', 'p1', 'trajectory', 0.0)]   # 메인 실행 점수는 (1 + 0) / 2

    p = pipeline(rows)['pipeline']

    assert p['roleScores']['main'] == 0.5
    assert p['official'] == pytest.approx((6 + 0.5 + 0) / 8 * 100)
    assert p['held'] is False and p['missing'] == []


def test_official_score_is_held_when_a_required_score_or_a_whole_role_is_missing():
    rows = [row('P', role, 'p1', 'geval', 1.0) for role in ROLES]
    rows[2] = row('P', ROLES[2], 'p1', 'geval', None, 'unscored')
    held = pipeline(rows)['pipeline']
    assert held['official'] is None and held['held'] is True
    assert held['missing'] == [{'case': 'p1', 'rep': 0, 'role': ROLES[2]}]

    no_role = pipeline([row('P', role, 'p1', 'geval', 1.0) for role in ROLES[:7]])['pipeline']
    assert no_role['official'] is None and no_role['roleScores']['rating'] is None


def test_roles_after_a_normal_refusal_are_not_applicable_and_do_not_hold_the_score():
    rows = [row('P', role, 'p1', 'geval', 1.0) for role in ROLES]
    rows += [row('P', 'guard', 'reject', 'geval', 0.5), row('P', 'main', 'reject', 'geval', None, 'not_applicable')]

    p = pipeline(rows)['pipeline']

    assert p['official'] == pytest.approx((0.75 + 7) / 8 * 100)
    assert p['roleScores']['main'] == 1.0


def test_pipeline_scenarios_keep_each_repetition_with_its_outcome_and_trace():
    rows = [row('P', 'guard', 'p1', 'geval', 1.0, rep=rep) for rep in range(3)] + [row('P', 'qa', 'p1', 'geval', 0.0, rep=rep) for rep in range(3)]
    executions = [{'case': 'p1', 'rep': 0, 'passed': False, 'traceId': 'abc', 'observed': '핵심 역할 0점 · 작품 질의응답'},
                  {'case': 'p1', 'rep': 1, 'passed': True, 'traceId': None, 'observed': None},
                  {'case': 'p1', 'rep': 2, 'passed': None, 'traceId': None, 'observed': '채점 또는 실행 누락'}]

    p = pipeline(rows, executions)['pipeline']

    assert (p['passed'], p['scored'], p['total']) == (1, 2, 3)
    reps = p['scenarios'][0]['reps']
    assert [r['passed'] for r in reps] == [False, True, None]
    assert reps[0] == {'rep': 0, 'passed': False, 'traceId': 'abc', 'observed': '핵심 역할 0점 · 작품 질의응답', 'roles': ['guard', 'qa']}
    assert pipeline(rows, executions)['counts']['P'] == {'planned': 3, 'scored': 2}   # P 채점은 통과 판정이 난 반복 수다(v3 33/33과 같은 정의)


def test_a_role_that_is_not_applicable_in_one_repetition_only_does_not_hold_the_score():
    rows = [row('P', role, 'p1', 'geval', 1.0, rep=rep) for role in ROLES for rep in range(2)]
    rows[ROLES.index('research') * 2 + 1] = row('P', 'research', 'p1', 'geval', None, 'not_applicable', rep=1)   # 두 번째 반복은 정상 취소로 조사를 부르지 않았다

    p = pipeline(rows)['pipeline']

    assert p['held'] is False and p['official'] == 100


def test_f1_uses_only_cases_whose_three_counts_were_all_scored():
    summary = summarize(frame([
        row('G', 'guard', 'g1', 'caps_tp', 1), row('G', 'guard', 'g1', 'caps_fp', 0), row('G', 'guard', 'g1', 'caps_fn', 0),
        row('G', 'guard', 'g2', 'caps_tp', 1), row('G', 'guard', 'g2', 'caps_fp', 0), row('G', 'guard', 'g2', 'caps_fn', None, 'unscored'),
    ]))

    f1 = metric(summary, 'guard', 'G', 'f1')
    assert (f1['mean'], f1['scored'], f1['planned'], f1['unscored']) == (1.0, 1, 2, 1)


def test_counts_must_be_whole_numbers():
    with pytest.raises(pandera.errors.SchemaErrors):
        frame([row('G', 'guard', 'g1', 'caps_tp', 0.5)])


def test_f1_leaves_cases_whose_counts_are_all_not_applicable_out_of_the_plan():
    summary = summarize(frame([row('G', 'guard', 'g1', m, 1 if m == 'caps_tp' else 0) for m in results.COUNTS]
                              + [row('G', 'guard', 'g2', m, None, 'not_applicable') for m in results.COUNTS]))

    f1 = metric(summary, 'guard', 'G', 'f1')
    assert (f1['planned'], f1['unscored'], f1['notApplicable']) == (1, 0, 1)


@pytest.mark.parametrize('bad', [row('G', 'guard', 'g1', 'caps_tp', float('inf')), row('G', 'qa', 'q1', 'geval', 'oops', 'unscored')])
def test_infinite_counts_and_non_numeric_values_are_rejected(bad):
    with pytest.raises((pandera.errors.SchemaErrors, ValueError)):
        frame([bad])
