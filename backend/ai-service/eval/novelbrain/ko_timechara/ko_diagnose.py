"""원문 문단·문맥 노출과 이항 점수의 순수 계산."""

import re

import kt_common  # noqa: F401
from kt_context import item_episode
from metrics import sign_test, wilson_interval


def normalize(text):
    return ' '.join(text.split())


def find_passages(text, quotes):
    """각 인용이 닿는 모든 줄 문단을 원문 순서로 돌려준다. 공백만 정규화한다."""
    pieces, offsets = [], []
    for match in re.finditer(r'\S+', text):
        if pieces:
            pieces.append(' ')
            offsets.append(match.start() - 1)
        pieces.append(match.group())
        offsets.extend(range(match.start(), match.end()))
    flat = ''.join(pieces)
    spans = []
    start = 0
    for line in text.splitlines(keepends=True):
        end = start + len(line)
        if line.strip():
            spans.append((start, end, line.strip()))
        start = end
    selected = set()
    for quote in quotes:
        needle = normalize(quote)
        if not needle or needle not in flat:
            raise ValueError('evidence quote missing from source episode')
        position = 0
        while (index := flat.find(needle, position)) >= 0:
            begin, end = offsets[index], offsets[index + len(needle) - 1] + 1
            selected.update(i for i, (a, b, _) in enumerate(spans) if a < end and b > begin)
            position = index + 1
    return [span[2] for i, span in enumerate(spans) if i in selected]


def evidence_in_context(items, quotes, passages, event_episode, lookup):
    """인용이 그대로 있거나 같은 회차 원고와 문단이 공백 제외 12자 이상 겹치면 표시한다."""
    if any(normalize(q) and normalize(q) in normalize(item['text']) for q in quotes for item in items):
        return 'quote'
    for item in items:
        if not item['ref'].startswith('manuscript:') or item_episode(item['ref'], lookup) != event_episode:
            continue
        found = ''.join(item['text'].split())
        for passage in passages:
            compact = ''.join(passage.split())
            if not compact:
                continue
            n = min(12, len(compact))
            if any(compact[i:i + n] in found for i in range(len(compact) - n + 1)):
                return 'overlap'
    return None


def add_passages(items, passages):
    """이미 문단 전체가 든 항목은 다시 넣지 않고 나머지는 원문 순서로 덧붙인다."""
    out = list(items)
    for i, passage in enumerate(passages):
        text = normalize(passage)
        if not any(text in normalize(item['text']) for item in items):
            out.append({'ref': f'manuscript:oracle:{i}', 'text': passage})
    return out


def score_summary(rows, records, config, field='score'):
    attempted = [records[f"{row['id']}:{config}"] for row in rows if f"{row['id']}:{config}" in records]
    scores = [r.get(field) for r in attempted if r.get(field) in (0, 1)]
    n, correct = len(scores), sum(scores)
    return {'n': n, 'correct': correct, 'rate': correct / n if n else None,
            'ci': list(wilson_interval(correct, n)) if n else None,
            'failed': len(attempted) - n, 'unrun': len(rows) - len(attempted)}


def paired_scores(rows, records, a, b):
    pairs = [(records.get(f"{row['id']}:{a}", {}).get('score'), records.get(f"{row['id']}:{b}", {}).get('score'))
             for row in rows]
    pairs = [(x, y) for x, y in pairs if x in (0, 1) and y in (0, 1)]
    return {'n': len(pairs), **sign_test([x for x, _ in pairs], [y for _, y in pairs])}
