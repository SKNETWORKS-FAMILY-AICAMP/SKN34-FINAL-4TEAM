"""Pure sampling and statistics for the KoTimeChara quality audit."""

import random
from collections import Counter, defaultdict

import kt_common  # noqa: F401  make novelbrain's existing metrics importable
from metrics import wilson_interval


def balanced_sample(rows, n, seed):
    if n > len(rows) or n < 0:
        raise ValueError('sample size exceeds available rows')
    rng = random.Random(seed)
    groups = defaultdict(list)
    for row in sorted(rows, key=lambda row: row['id']):
        groups[row['work']].append(row)
    works = sorted(groups)
    rng.shuffle(works)
    for work in works:
        rng.shuffle(groups[work])
    picked = []
    while len(picked) < n:
        for work in works:
            if groups[work] and len(picked) < n:
                picked.append(groups[work].pop())
    return picked


def agreement(pairs):
    valid = [(a, b) for a, b in pairs if a is not None and b is not None]
    n = len(valid)
    if not n:
        return {'n': 0, 'excluded': len(pairs), 'agreement': None, 'kappa': None}
    observed = sum(a == b for a, b in valid) / n
    left, right = Counter(a for a, _ in valid), Counter(b for _, b in valid)
    expected = sum(left[key] * right[key] for key in left.keys() | right.keys()) / n ** 2
    return {'n': n, 'excluded': len(pairs) - n, 'agreement': observed,
            'kappa': (observed - expected) / (1 - expected) if expected < 1 else None}


def quality_summary(records):
    n = len(records)
    strict = sum(bool(a and b and a['verdict'] == b['verdict'] == 'valid') for a, b in records)
    each = [sum(bool(pair[i] and pair[i]['verdict'] == 'valid') for pair in records) for i in (0, 1)]
    incomplete = sum(a is None or b is None for a, b in records)
    lower = wilson_interval(strict, n)[0] if n else None
    decision = ('결정 필요' if incomplete or not n else '사용 가능' if lower >= 0.85
                else '걸러서 사용' if lower >= 0.70 else '다시 만들기')
    return {'n': n, 'strict_valid': strict, 'each_valid': each, 'incomplete': incomplete,
            'strict_rate': strict / n if n else None, 'wilson_lower': lower, 'decision': decision}
