"""TimeChara 답변 점수와 같은 문항의 검색 근거를 집계한다."""
import random
from collections import Counter, defaultdict
from itertools import product

from metrics import sign_test, wilson_interval
from run_timechara import WEIGHTS


def summarize(rows):
    types = {}
    for kind in WEIGHTS:
        scores = [r['score'] for r in rows if r['type'] == kind and r['score'] is not None]
        if scores:
            types[kind] = {'n': len(scores), 'correct': sum(scores), 'score': sum(scores) / len(scores),
                           'ci': list(wilson_interval(sum(scores), len(scores)))}
    scores = [r['score'] for r in rows if r['score'] is not None]
    return {'attempted': len(rows), 'scored': len(scores), 'failed': len(rows) - len(scores),
            'mean': sum(scores) / len(scores) if scores else None,
            'weighted': sum(WEIGHTS[k] * types[k]['score'] for k in WEIGHTS) if len(types) == len(WEIGHTS) else None,
            'types': types}


def paired(rows, a, b):
    scores = {(r['id'], r['config']): r['score'] for r in rows}
    both = [(scores.get((idx, a)), scores.get((idx, b))) for idx in {r['id'] for r in rows}]
    both = [(x, y) for x, y in both if x is not None and y is not None]
    result = sign_test([x for x, _ in both], [y for _, y in both])
    return {'n': len(both), **result}


def cluster_interval(differences, samples=2000, seed=20261202):
    clusters = defaultdict(list)
    for difference, event in differences:
        clusters[event].append(difference)
    if not clusters:
        return None
    groups = list(clusters.values())
    rng = random.Random(seed)
    estimates = []
    for _ in range(samples):
        draw = rng.choices(groups, k=len(groups))
        estimates.append(sum(map(sum, draw)) / sum(map(len, draw)))
    estimates.sort()
    return [estimates[int(.025 * (samples - 1))], estimates[int(.975 * (samples - 1))]]


def cluster_sign_test(differences, samples=5000, seed=20261202):
    clusters = defaultdict(int)
    for difference, event in differences:
        clusters[event] += difference
    if not clusters:
        return None
    values = [value for value in clusters.values() if value]
    observed = abs(sum(values))
    if not values or not observed:
        return 1.0
    if len(values) <= 16:
        signs = product((-1, 1), repeat=len(values))
        extreme = sum(abs(sum(sign * value for sign, value in zip(s, values, strict=True))) >= observed for s in signs)
        return extreme / (2 ** len(values))
    rng = random.Random(seed)
    masks = [rng.getrandbits(len(values)) for _ in range(samples)]
    extreme = sum(abs(sum(value if mask & (1 << i) else -value for i, value in enumerate(values))) >= observed for mask in masks)
    return (extreme + 1) / (samples + 1)


def holm(values):
    adjusted, previous = {}, 0.0
    for rank, (key, value) in enumerate(sorted(values.items(), key=lambda item: item[1])):
        previous = min(1.0, max(previous, value * (len(values) - rank)))
        adjusted[key] = previous
    return adjusted


def agreement_stats(pairs):
    counts = Counter(f'{a}{b}' for a, b in pairs)
    n = len(pairs)
    agree = sum(a == b for a, b in pairs)
    if not n:
        return {'n': 0, 'agree': 0, 'rate': None, 'ci': None, 'kappa': None, 'confusion': {}}
    a_one = sum(a for a, _ in pairs) / n
    b_one = sum(b for _, b in pairs) / n
    expected = a_one * b_one + (1 - a_one) * (1 - b_one)
    observed = agree / n
    return {'n': n, 'agree': agree, 'rate': observed, 'ci': list(wilson_interval(agree, n)),
            'kappa': (observed - expected) / (1 - expected) if expected < 1 else None, 'confusion': dict(counts)}


def cross_tab(rows, condition_key='gold_present'):
    def count(conditional):
        out = dict.fromkeys(('hit_correct', 'hit_wrong', 'miss_correct', 'miss_wrong'), 0)
        for row in rows:
            if row['score'] is None or (conditional and not row[condition_key]):
                continue
            key = ('hit' if row['hit'] else 'miss') + ('_correct' if row['score'] else '_wrong')
            out[key] += 1
        return out

    return {'all': count(False), 'conditional': count(True), 'failed': sum(r['score'] is None for r in rows)}
