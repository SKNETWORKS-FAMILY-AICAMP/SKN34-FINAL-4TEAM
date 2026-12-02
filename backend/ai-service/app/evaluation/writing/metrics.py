"""집필 평가 지표(#1028). P·latest는 2026-11-27 v3 실행의 metrics_v3.py를 수식 그대로 옮겼다. 바꾸면 v3 점수를 다시 낼 수 없다.

- evidence_recall·evidence_mrr·future_leak: N(NovelBrain) 지표. NovelBrain 평가(docs/evaluation/novelbrain.md·retrieval.md)의
  Recall·MRR·미래 누설을 업무 Agent가 모델에 보내는 근거(NovelBrain이 고른 원고 발췌·설정)에 적용한다. 근거는 원고 구간 `(회차, 시작, 끝)`이나
  카드·관계 ref 글이고, 구간은 같은 회차에서 겹치면, ref는 같으면 맞다. 보낸 근거 전체를 보므로 Recall@k의 k는 Agent가 실제로 보낸 개수다.
- pipeline_total: 공식 P. 실행별 적용 지표 평균 → 역할별 평균 → 역할 동일 비중 평균 × 100. 필수 값이 하나라도 없으면 총점 None(보류).
- latest: 같은 키의 마지막 줄만 남긴다(재시도·재채점이 앞 결과를 덮어쓴다).
"""
from collections import defaultdict
from statistics import mean


def _matches(want, hit) -> bool:
    if isinstance(want, str) or isinstance(hit, str):
        return want == hit
    return want[0] == hit[0] and want[1] < hit[2] and hit[1] < want[2]


def evidence_recall(expected, sent) -> float:
    """기대 근거(같은 것은 한 번)마다 보낸 근거 중 맞는 것이 있으면 1, 기대 근거 수로 나눈다."""
    gold = set(expected)
    return sum(any(_matches(want, hit) for hit in sent) for want in gold) / len(gold)


def evidence_mrr(expected, sent) -> float:
    """보낸 순서에서 처음 맞는 근거의 순위 역수(없으면 0). 1.0은 늘 맨 앞, 0.5는 늘 둘째다."""
    return next((1 / rank for rank, hit in enumerate(sent, 1) if any(_matches(want, hit) for want in expected)), 0.0)


def future_leak(episodes, basis: int) -> int:
    """보낸 근거 중 기준 회차보다 뒤 회차의 것이 하나라도 있으면 1(낮을수록 좋다). 회차가 없는 항목(None)은 세지 않는다."""
    return int(any(episode is not None and episode > basis for episode in episodes))


def latest(rows, *key):
    return {tuple(row[k] for k in key): row for row in rows}


def pipeline_total(required, repetitions, roles):
    """(총점|None, 역할별 평균, 누락 (case, rep, role) 목록). required는 {case: {role: 지표 이름들}}, repetitions는 반복마다 {case: {role: {지표: 값}}}."""
    per_role = defaultdict(list)
    missing = []
    for rep, seen in enumerate(repetitions):
        for case_id, expected in required.items():
            for role, metrics in expected.items():
                results = seen.get(case_id, {}).get(role, {})
                values = [results.get(metric) for metric in metrics]
                if any(v is None or not 0 <= v <= 1 for v in values):
                    missing.append((case_id, rep, role))
                else:
                    per_role[role].append(mean(values))
    scores = {role: mean(per_role[role]) if per_role[role] else None for role in roles}
    total = None if missing or None in scores.values() else mean(scores.values()) * 100
    return total, scores, missing
