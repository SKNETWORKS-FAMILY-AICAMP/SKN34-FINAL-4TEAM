"""집필 v3 평가 결과 계약과 집계(#1028, docs/evaluation/writing-v3.md).

결과 한 줄 = 지표 하나: run·mode(G|N|P)·role·case·rep·metric 키와 value·status. N은 NovelBrain(문맥 선택) 평가다(검색 S를 대체). 생산자는 계획한 지표마다 한 줄을 낸다(실패해도 상태로).
- scored: 채점된 값(0~1, 기능 선택 TP·FP·FN 개수만 0 이상 정수).
- product_failure: 필수 제품 실패. 0점으로 평균에 넣는다.
- unscored: 채점 장애. 분모(계획)에는 있고 평균에는 없다. P의 필수 지표면 총점을 보류한다.
- not_applicable: 정상 거절·취소 이후 단계 등 적용되지 않는 지표. 계획에서 빠진다.
같은 키가 여러 번 오면 마지막 줄이 이긴다(재시도·재채점이 덮어쓴다). 집계는 여기서만 하고 운영·화면은 결과를 옮기기만 한다.
"""
import numpy as np
import pandas as pd
import pandera.pandas as pa

from app.evaluation.writing.metrics import pipeline_total

ROLES = ('guard', 'main', 'qa', 'review', 'world', 'editing', 'research', 'rating')
MODES = ('G', 'N', 'P')
STATUSES = ('scored', 'product_failure', 'unscored', 'not_applicable')
KEY = ['run', 'mode', 'role', 'case', 'rep', 'metric']
COUNTS = ('caps_tp', 'caps_fp', 'caps_fn')  # Guard 기능 선택 개수: 합산해 F1을 만든다(사례별 F1 평균이 아니다)
DIAGNOSTICS = frozenset({*COUNTS, 'correct', 'answer_correct', 'consistency_detected', 'world_conflict_detected', 'bad_reason'})  # 채점 완료 판정에 넣지 않는 진단 지표
_VALUED = ('scored', 'product_failure')


def _consistent(frame: pd.DataFrame) -> pd.Series:
    """상태와 값이 맞는 줄: 채점은 값이 있고 범위 안(개수 지표는 0 이상 정수), 제품 실패는 0, 미채점·비적용은 값이 없다."""
    value, status, counts = frame['value'], frame['status'], frame['metric'].isin(COUNTS)
    in_range = (~counts & value.between(0, 1)) | (counts & np.isfinite(value) & (value >= 0) & (value == value.round()))
    return (((status == 'scored') & value.notna() & in_range) | ((status == 'product_failure') & (value == 0))
            | (status.isin(['unscored', 'not_applicable']) & value.isna()))


RESULTS = pa.DataFrameSchema(
    {
        'run': pa.Column(str, pa.Check.str_length(1, 200)),
        'mode': pa.Column(str, pa.Check.isin(MODES)),
        'role': pa.Column(str, pa.Check.isin(ROLES)),
        'case': pa.Column(str, pa.Check.str_length(1, 200)),
        'rep': pa.Column(int, pa.Check.ge(0)),
        'metric': pa.Column(str, pa.Check.str_length(1, 64)),
        'value': pa.Column(float, nullable=True),
        'status': pa.Column(str, pa.Check.isin(STATUSES)),
    },
    checks=pa.Check(_consistent, error='status와 value가 맞지 않거나 범위 밖이에요.'),
    unique=KEY, strict=True, ordered=False, coerce=True,
)


def frame(rows) -> pd.DataFrame:
    """결과 줄 목록을 같은 키의 마지막 줄만 남겨 검증한 표로 만든다. 계약을 어기면 pandera SchemaErrors(모든 위반을 함께)."""
    table = pd.DataFrame(list(rows), columns=[*KEY, 'value', 'status']).drop_duplicates(KEY, keep='last').reset_index(drop=True)
    numbers = pd.to_numeric(table['value'], errors='coerce').astype('float64')  # None·정수 섞임을 float/NaN으로 맞춘다
    if (table['value'].notna() & numbers.isna()).any():   # 숫자가 아닌 값을 결측으로 바꿔 통과시키지 않는다
        raise ValueError('결과 value에 숫자가 아닌 값이 있어요.')
    table['value'] = numbers
    return RESULTS.validate(table, lazy=True)


def summarize(results: pd.DataFrame, scenarios: list[dict] | None = None, executions: list[dict] | None = None) -> dict:
    """화면·운영이 그대로 옮길 요약. scenarios(P 시나리오 {case, label, role, expected})·executions(P 반복 {case, rep, passed, traceId, observed})는 P가 있을 때만 준다."""
    counts = {mode: _case_counts(results[results['mode'] == mode]) for mode in ('G', 'N')}
    summary = {'counts': counts, 'roles': [{'role': role, 'metrics': _metrics(results[results['role'] == role])} for role in ROLES]}
    p = results[results['mode'] == 'P']
    if scenarios is not None:
        summary['pipeline'] = _pipeline(p, scenarios, executions or [])
        counts['P'] = {'planned': len(executions or []), 'scored': summary['pipeline']['scored']}
        for entry in summary['roles']:
            entry['p'] = summary['pipeline']['roleScores'][entry['role']]
    return summary


def _case_counts(rows: pd.DataFrame) -> dict:
    """계획한 사례 수와 필수 지표를 모두 채점한(제품 실패 0점 포함) 사례 수. 진단 지표는 보지 않는다."""
    required = rows[~rows['metric'].isin(DIAGNOSTICS) & (rows['status'] != 'not_applicable')]
    done = required.groupby(['role', 'case', 'rep'])['status'].agg(lambda s: s.isin(_VALUED).all())
    return {'planned': len(done), 'scored': int(done.astype(bool).sum())}  # 빈 묶음의 agg는 object라 bool로 맞춘다


def _metrics(rows: pd.DataFrame) -> list[dict]:
    out = []
    for (mode, name), group in rows[~rows['metric'].isin(COUNTS)].groupby(['mode', 'metric'], sort=True):
        if mode == 'P':
            continue  # P는 역할 점수(pipeline.roleScores)로만 본다
        status = group['status']
        values = group.loc[status.isin(_VALUED), 'value']
        out.append({'mode': mode, 'metric': name, 'mean': float(values.mean()) if len(values) else None, 'scored': len(values),
                    'planned': int((status != 'not_applicable').sum()), 'productFailures': int((status == 'product_failure').sum()),
                    'unscored': int((status == 'unscored').sum()), 'notApplicable': int((status == 'not_applicable').sum())})
    counted = rows[rows['metric'].isin(COUNTS)]
    caps = counted.pivot_table(index=['case', 'rep'], columns='metric', values='status', aggfunc='first').reindex(columns=list(COUNTS))
    skipped = caps.eq('not_applicable').all(axis=1)   # 세 개수가 모두 비적용인 사례는 계획에서 뺀다
    caps = caps[~skipped]
    if len(caps) or skipped.any():
        complete = caps.eq('scored').all(axis=1)   # 세 개수가 모두 채점된 사례만 합한다
        done = counted.set_index(['case', 'rep']).loc[complete[complete].index]
        tp, fp, fn = (done.loc[done['metric'] == m, 'value'].sum() for m in COUNTS)
        denominator = 2 * tp + fp + fn
        out.append({'mode': 'G', 'metric': 'f1', 'mean': float(2 * tp / denominator) if denominator else None, 'scored': int(complete.sum()),
                    'planned': len(caps), 'productFailures': 0, 'unscored': int((~complete).sum()), 'notApplicable': int(skipped.sum())})
    return out


def _pipeline(rows: pd.DataFrame, scenarios: list[dict], executions: list[dict]) -> dict:
    required = rows[rows['status'] != 'not_applicable']
    # 실행(시나리오 × 반복)마다 따로 계획을 세워 v3 수식에 반복 하나로 넘긴다: 반복마다 비적용 역할이 달라도 그 반복의 필수 지표만 본다.
    plan: dict[tuple, dict[str, tuple]] = {}
    for (case, rep, role), group in required.groupby(['case', 'rep', 'role']):
        plan.setdefault((case, int(rep)), {})[role] = tuple(sorted(group['metric']))
    valued = required[required['status'].isin(_VALUED)]
    seen = {(case, int(rep)): {role: dict(zip(g['metric'], g['value'])) for role, g in by_run.groupby('role')}
            for (case, rep), by_run in valued.groupby(['case', 'rep'])}
    official, role_scores, missing = pipeline_total(plan, [seen], ROLES)
    by_execution = {(e['case'], e['rep']): e for e in executions}
    roles_of = required.groupby(['case', 'rep'])['role'].agg(lambda r: [role for role in ROLES if role in set(r)])
    return {
        'official': official, 'held': official is None, 'roleScores': {role: role_scores[role] for role in ROLES},
        'missing': [{'case': case, 'rep': rep, 'role': role} for (case, rep), _, role in missing],
        'passed': sum(e.get('passed') is True for e in executions), 'scored': sum(isinstance(e.get('passed'), bool) for e in executions),
        'total': len(executions),
        'scenarios': [{**scenario, 'reps': [{'rep': rep, 'passed': e.get('passed'), 'traceId': e.get('traceId'), 'observed': e.get('observed'),
                                            'roles': roles_of.get((scenario['case'], rep), [])}
                                           for (case, rep), e in sorted(by_execution.items()) if case == scenario['case']]}
                      for scenario in scenarios],
    }
