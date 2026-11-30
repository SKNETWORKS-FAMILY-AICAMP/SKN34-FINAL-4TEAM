"""집필 v3 평가 지표(#1028): 2026-11-27 v3 실행의 metrics_v3.py를 수식 그대로 옮겼다. 바꾸면 v3 점수를 다시 낼 수 없다.

- recall_at_8: S 검색 재현율. 기대 근거(원고 구간 `(회차, 시작, 끝)` 또는 카드 id 글)마다 앞 8개 결과 중 겹치는 것이 있으면 1.
- relation_accuracy: S 관계 정확도. 대칭 관계는 끝점 순서를 보지 않고, 모든 관계를 묻는 문항은 집합이 같아야, 일부만 묻는 문항은 포함하면 맞다.
  제품 실패는 0, 계측 실패는 미채점(None).
- pipeline_total: 공식 P. 실행별 적용 지표 평균 → 역할별 평균 → 역할 동일 비중 평균 × 100. 필수 값이 하나라도 없으면 총점 None(보류).
- latest: 같은 키의 마지막 줄만 남긴다(재시도·재채점이 앞 결과를 덮어쓴다).
"""
from collections import defaultdict
from statistics import mean


def utf16(body, position):
    """파이썬 글자 위치를 원고 구간이 쓰는 UTF-16 위치로 바꾼다."""
    return len(body[:position].encode('utf-16-le')) // 2


def recall_at_8(expected, hits):
    def matches(want, hit):
        if isinstance(want, str) or isinstance(hit, str):
            return want == hit
        return want[0] == hit[0] and want[1] < hit[2] and hit[1] < want[2]

    gold = set(expected)
    return sum(any(matches(want, hit) for hit in hits[:8]) for want in gold) / len(gold)


def relation_accuracy(expected, actual, all_required, status):
    if status != 'ok':
        return 0 if status == 'product' else None

    def normalize(relation):
        src, dest, kind, direction, polarity = relation
        endpoints = tuple(sorted((src, dest))) if direction == 'symmetric' else (src, dest)
        return (*endpoints, kind, direction, polarity)

    gold, got = set(map(normalize, expected)), set(map(normalize, actual))
    return int(got == gold if all_required or not gold else gold <= got)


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
