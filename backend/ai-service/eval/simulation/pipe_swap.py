"""평가 프로세스에서만 NovelBrain 검색을 교체하고 입력·짝 비교를 기록한다."""

import contextvars
import hashlib
import json
from collections import Counter
from statistics import mean

import orig_common  # noqa: F401,I001  경로 설정(eval/novelbrain·ko_timechara)이 아래 import보다 먼저여야 한다
from app.novelbrain import service as nb
from app.novelbrain.models import RecallItem, RecallResult
from kt_exec import GEN_RATES

import orig_run as rn

_capture = contextvars.ContextVar('recall_capture', default=None)
_service_recall = nb.recall


def proposed(world, character_id, episode, query, stage=3, manuscript=(), k=8):
    """인물은 BM25와 서비스 필터, 나레이터는 원고 순위와 BM25의 RRF만 사용한다."""
    if stage not in (2, 3):
        return _service_recall(world, character_id, episode, query, stage, manuscript, k)
    docs = nb._documents(world.cards)
    hits = nb.bm25_rank(query, [(ref, f'{title} {text}') for ref, (title, text) in docs.items()])
    bm25 = [ref for ref, _ in hits]
    excerpts = list(manuscript) if stage == 2 else []
    texts = {ref: ('bm25', text) for ref, (_, text) in docs.items()}
    texts.update({f'manuscript:{e.id}': ('manuscript', e.quote) for e in reversed(excerpts)})
    rankings = [[f'manuscript:{e.id}' for e in excerpts], bm25] if stage == 2 else [bm25]
    items = [RecallItem(ref=ref, source=texts[ref][0], text=texts[ref][1], rank=n, score=score)
             for n, (ref, score) in enumerate(nb.rrf(rankings), 1)]
    gaps = []
    if stage == 3 and character_id is not None:
        before = {i.ref: i.rank for i in items}
        items, gaps = nb.filter_for_character(items, world, character_id, episode)
        last = items[k - 1].rank if len(items) >= k else len(before) + 1
        gaps = [g for g in gaps if before[g.ref] < last]
    return RecallResult(items=[i.model_copy(update={'rank': n}) for n, i in enumerate(items[:k], 1)], gaps=gaps, stage=stage)


def item_kind(ref, world):
    kind, _, rest = ref.partition(':')
    if kind != 'card':
        return kind
    card_id, _, part = rest.partition('#')
    if part.startswith('ep'):
        return 'memory'
    if part:
        return 'character_doc'
    card = next((c for c in world.cards if c.id == card_id), None)
    return card.cardType if card else 'unknown'


def install(mode):
    """서비스 호출은 그대로 돌려주고 캡처 요청이 있는 스레드에만 결과를 남긴다."""
    def recall(world, character_id, episode, query, stage=3, manuscript=(), k=8):
        result = (proposed if mode == 'proposed' else _service_recall)(world, character_id, episode, query, stage, manuscript, k)
        if (captured := _capture.get()) is not None:
            captured.extend((i.ref, item_kind(i.ref, world)) for i in result.items)
        return result
    nb.recall = recall


def input_hash(data):
    # agent._parse가 실제 user 메시지로 보내는 JSON과 동일한 직렬화다.
    return hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()


def inspect_input(key, item, corpus):
    captured = []
    token = _capture.set(captured)
    try:
        if key == '1':
            view = rn.act_view(item, corpus)
            data = {**view['asked'], 'actionStyle': view['style']}
        else:
            data = rn.narrate_data(item, corpus)
    finally:
        _capture.reset(token)
    return {'inputHash': input_hash(data), 'recallRefs': [ref for ref, _ in captured],
            'recallKinds': dict(Counter(kind for _, kind in captured))}


def reused(base, inspected, tag):
    if not base or base.get('inputHash') != inspected['inputHash'] or base.get('error') or base.get('skipped') or not base.get('grade'):
        return None
    calls = base.get('usage', [])
    tokens = next((c.get('inputTokens') for c in calls if c.get('name') in ('act', 'narrate')), base.get('inputTokens'))
    return {**base, **inspected, 'usage': [], 'inputTokens': tokens, 'reusedFrom': tag}


def changed_ids(base, candidate):
    a = {r['id']: r['inputHash'] for r in base if r.get('inputHash')}
    return {r['id'] for r in candidate if r.get('inputHash') and r['id'] in a and r['inputHash'] != a[r['id']]}


def condition(key, records, expected):
    skipped = Counter(r['skipped'] for r in records if r.get('skipped'))
    kinds = Counter()
    for r in records:
        kinds.update(r.get('recallKinds', {}))
    calls = [c for r in records for c in r.get('usage', []) if c['name'] in ('act', 'narrate')]
    tokens = [r['inputTokens'] for r in records if r.get('inputTokens') is not None]
    summary = (rn.summarize_dialogue if key == '1' else rn.summarize_narration)(records)
    return {'expected': expected, 'recorded': len(records), 'missing': expected - len(records),
            'runnable': len(records) - sum(n for reason, n in skipped.items() if reason != 'leak'),
            'skippedBy': dict(skipped), 'summary': summary, 'recallKinds': dict(kinds),
            'recallKindTotal': sum(kinds.values()), 'meanInputTokens': mean(tokens) if tokens else None,
            'generationCalls': len(calls), 'generationP50Ms': rn.percentile([c['ms'] for c in calls if c.get('ms') is not None], 50),
            'reused': sum(bool(r.get('reusedFrom')) for r in records)}


def cost_summary(rows, attempts, generation_calls=()):
    calls = Counter(r['kind'] for r in rows if r['kind'] != 'judge')
    calls.update(r['kind'] for r in attempts)
    usd = 0.0
    for row in rows:
        rate_in, rate_out = GEN_RATES[row['model']]
        usd += (row['in'] * rate_in + row['out'] * rate_out) / 1_000_000
    estimated = sum(c.get('inputTokens') is None for c in generation_calls)
    return {'calls': dict(calls), 'pricedCalls': len(rows), 'estimatedInputCalls': estimated, 'missingUsageCalls': sum(calls.values()) - len(rows) + estimated,
            'estimatedUsd': usd, 'rates': {model: list(GEN_RATES[model]) for model in sorted({r['model'] for r in rows})}}


def compare(key, base, candidate, changed_subset=None, paired_subset=None):
    a, b = {r['id']: r for r in base if r.get('inputHash')}, {r['id']: r for r in candidate if r.get('inputHash')}
    common = a.keys() & b.keys()
    if paired_subset is not None:
        common &= paired_subset
    changed = changed_ids(base, candidate) & common
    jaccard = []
    for i in common:
        x, y = set(a[i]['recallRefs']), set(b[i]['recallRefs'])
        jaccard.append(len(x & y) / len(x | y) if x | y else 1.0)

    def metrics(ids):
        aa, bb = rn.metrics_of(key, [b[i] for i in ids]), rn.metrics_of(key, [a[i] for i in ids])
        out = {}
        for name in ('voice', 'intent', 'style', 'info', 'clean'):
            if name not in aa:
                continue
            xs, ys = aa[name], bb.get(name, {})
            if name == 'clean':
                xs, ys = {i: 1 - v for i, v in xs.items()}, {i: 1 - v for i, v in ys.items()}
            result = rn.paired(xs, ys)
            matched = [(v, ys[i]) for i, v in xs.items() if v is not None and ys.get(i) is not None]
            diffs = [x - y for x, y in matched]
            result['ci'] = rn.mean_ci(diffs)['ci']
            result['baseMean'] = mean(y for _, y in matched) if matched else None
            result['candidateMean'] = mean(x for x, _ in matched) if matched else None
            out['leak' if name == 'clean' else name] = result
        return out

    return {'pairedInputs': len(common), 'changed': len(changed), 'jaccard': sum(jaccard) / len(jaccard) if jaccard else None,
            'all': metrics(common), 'changedOnly': metrics(changed if changed_subset is None else common & changed_subset)}
