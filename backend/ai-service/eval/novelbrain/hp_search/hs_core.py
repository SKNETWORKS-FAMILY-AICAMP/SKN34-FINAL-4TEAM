"""고정 세계관 검색 평가의 순수 시점·후보·집계 규칙."""
import hashlib
import json
import random
import re

from metrics import dedupe, precision_at_k, recall_at_k, reciprocal_rank
from sim_worlds import hp_episode
from timechara import TYPES, chapter_tuple, cutoff

LIMIT = 132
SEED = 20261202


def map_question(row, world, tables):
    """공개 TimeChara 기준과 세계관 회차표를 그대로 사용한다."""
    key = world['english'].get(row['character'])
    if key is None:
        return {'error': 'character_mapping', 'outside': False}
    try:
        event = hp_episode(world, *chapter_tuple(row['question_period']))
    except (KeyError, ValueError, TypeError):
        return {'error': 'event_mapping', 'outside': False, 'character_key': key}
    try:
        raw = hp_episode(world, *cutoff(row['series'], row['character'], row['character_period'], tables))
    except (KeyError, ValueError, TypeError, IndexError):
        return {'error': 'cutoff_mapping', 'outside': False, 'character_key': key, 'event': event}
    return {'error': None, 'character_key': key, 'event': event, 'cutoff': min(raw, LIMIT),
            'cutoff_raw': raw, 'outside': event > LIMIT or raw > LIMIT}


def stratified_sample(rows, world, tables, per_type=125, seed=SEED):
    eligible = []
    for idx, row in enumerate(rows):
        if row.get('series') != 'harry_potter' or row.get('fake_method') != '-' or row.get('data_type') not in TYPES:
            continue
        mapped = map_question(row, world, tables)
        if not mapped.get('error') and not mapped['outside']:
            eligible.append(dict(row, idx=idx))
    chosen = []
    for kind in TYPES:
        choices = [row for row in eligible if row['data_type'] == kind]
        if len(choices) < per_type:
            raise ValueError(f'유형별 표본 부족: {kind} {len(choices)}/{per_type}')
        chosen.extend(random.Random(f'{seed}-{kind}').sample(choices, per_type))
    return sorted(chosen, key=lambda row: row['idx'])


def shard_rows(rows, index, count):
    if count < 1 or not 0 <= index < count:
        raise ValueError('잘못된 검색 분할입니다.')
    return [row for i, row in enumerate(rows) if i % count == index]


def dev_test_split(rows, seed=SEED):
    if len(rows) % 2:
        raise ValueError('개발·시험 집합을 같은 크기로 나눌 수 없습니다.')
    groups = {kind: sorted(row['id'] for row in rows if row['type'] == kind) for kind in TYPES}
    quotas = {kind: len(ids) // 2 for kind, ids in groups.items()}
    remainder = len(rows) // 2 - sum(quotas.values())
    for kind in TYPES:
        if remainder and len(groups[kind]) % 2:
            quotas[kind] += 1
            remainder -= 1
    dev = {idx for kind, ids in groups.items() for idx in random.Random(f'{seed}-split-{kind}').sample(ids, quotas[kind])}
    return sorted(dev), sorted(row['id'] for row in rows if row['id'] not in dev)


def merge_bm25(a, b):
    counts, lengths, df = a[0] + b[0], a[1] + b[1], a[2] + b[2]
    n, total = a[3] + b[3], a[5] + b[5]
    return counts, lengths, df, n, total / n if n else 0.0, total


def fuse_for_character(rankings, docs, world, actor, episode, k=10):
    """RRF 순위 뒤 운영 인물 필터를 적용해 허용된 상위 k개를 반환한다."""
    from app.novelbrain.models import RecallItem
    from app.novelbrain.service import filter_for_character, rrf
    ranking = rrf(rankings)
    kept_refs = []
    for start in range(0, len(ranking), 256):
        batch = ranking[start:start + 256]
        originals = {score_ref(ref): ref for ref, _ in batch}
        items = [RecallItem(ref=score_ref(ref), source='bm25', text=docs[ref], rank=i + 1, score=score)
                 for i, (ref, score) in enumerate(batch)]
        allowed, _ = filter_for_character(items, world, actor, episode)
        kept_refs.extend(originals[item.ref] for item in allowed)
        if len(kept_refs) >= k:
            break
    return kept_refs[:k]


def ref_episode(ref, episodes):
    """문서 ref의 원천 회차. 없는 공개 회차는 이야기 시작 전으로 본다."""
    version = re.fullmatch(r'relation:[^@]+@v(\d+)', ref)
    if version:
        return int(version[1])
    ref = re.sub(r'@v\d+$', '', ref)
    match = re.fullmatch(r'card:([^#]+)#ep(\d+)', ref)
    if match:
        return int(match[2])
    return episodes.get(ref.split('#', 1)[0], 0)


def exposure(refs, character_id, episode, episodes):
    future = sum(ref_episode(ref, episodes) > episode for ref in refs)
    private = sum(bool(m and m[1] != character_id) for ref in refs
                  if (m := re.fullmatch(r'card:([^#]+)#(?:soul|goal|ep\d+)', ref)))
    return {'future_items': future, 'private_items': private, 'items': len(refs),
            'future_question': bool(future), 'private_question': bool(private)}


def known_gold(refs, character_id, episode, episodes, character_ids):
    """인물에게 허용된 시점·문서의 정답만 남긴다."""
    kept = set()
    for ref in refs:
        if ref_episode(ref, episodes) > episode:
            continue
        match = re.fullmatch(r'card:([^#]+)(?:#(.*))?', ref)
        if match:
            card_id, part = match.groups()
            if part is None and card_id in character_ids:  # 작가용 묶음은 인물 검색의 문서가 아니다.
                continue
            if card_id != character_id and (part in ('soul', 'goal') or (part and re.fullmatch(r'ep\d+', part))):
                continue
        kept.add(score_ref(ref))
    return kept


def one_hop(world, seeds):
    """seed에 연결된 asserted 관계와 이웃 카드만 반환한다."""
    ids = {c.id for c in world.cards}
    seeds = set(seeds) & ids
    relations = [r for r in world.relations if r.polarity == 'asserted' and r.source in ids and r.target in ids
                 and (r.source in seeds or r.target in seeds)]
    return seeds | {end for r in relations for end in (r.source, r.target)}, {r.id for r in relations}


def writer_ref(ref):
    return ref.split('#', 1)[0] if ref.startswith('card:') else ref


def score_ref(ref):
    """관계의 내용 버전은 노출 판단에 남기고 검색 정답은 관계 id로 비교한다."""
    return re.sub(r'@v\d+$', '', ref) if ref.startswith('relation:') else ref


def writer_gold(refs, episode, episodes):
    return {writer_ref(score_ref(ref)) for ref in refs if ref_episode(ref, episodes) <= episode}


def pool_in_scope(row):
    return row.get('event', LIMIT + 1) <= LIMIT


def executed_rows(rows, runs, task):
    return [row for row in rows if (task, row['id']) in runs and not runs[(task, row['id'])].get('failed')]


def unseen_counts(rankings, golds):
    leaked = [bool({score_ref(ref) for ref in ranks} & {score_ref(ref) for ref in gold})
              for ranks, gold in zip(rankings, golds, strict=True)]
    return {'leaked': sum(leaked), 'n': len(leaked), 'gold_present_n': sum(bool(gold) for gold in golds),
            'gold_present_leaked': sum(hit for hit, gold in zip(leaked, golds, strict=True) if gold)}


def versioned_ref(ref, versions):
    """내용이 바뀐 관계는 동일 id라도 서로 다른 근거로 센다."""
    if ref.startswith('relation:') and ref[9:] in versions:
        return f'{ref}@v{versions[ref[9:]]}'
    return ref


def gold_stamp(record):
    data = [record.get('judgments', {}), record.get('failed', 0)]
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def pool_stamp(gold, records):
    data = [gold_stamp(gold), sorted((row['task'], row['rankings']) for row in records)]
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def needs_work(record, gold_available, stamp=None):
    return (record is None or bool(record.get('failed')) or
            (gold_available and (not record.get('gold_ready') or (stamp is not None and record.get('gold_stamp') != stamp))))


def active_indices(docs, episode, card_ids, relation_ids):
    """해당 시점의 카드·원고와 관계별 마지막 기록만 남긴다."""
    latest = {}
    for i, doc in enumerate(docs):
        if doc['kind'] == 'relation' and doc['version'] <= episode and doc['ref'][9:] in relation_ids:
            previous = latest.get(doc['ref'])
            if previous is None or doc['version'] >= docs[previous]['version']:
                latest[doc['ref']] = i
    active = set(latest.values())
    for i, doc in enumerate(docs):
        if doc['kind'] == 'card' and doc['episode'] <= episode and doc['ref'][5:].split('#', 1)[0] in card_ids:
            active.add(i)
        elif doc['kind'] == 'manuscript' and doc['episode'] <= episode:
            active.add(i)
    return sorted(active)


def aggregate(rankings, golds, k, conditional=None):
    """정답이 없는 문항도 전체 평균에 0으로 넣고 조건부 분모를 함께 낸다."""
    rows = []
    for ranked, gold in zip(rankings, golds, strict=True):
        ranked = [score_ref(ref) for ref in ranked]
        gold = {score_ref(ref) for ref in gold}
        if gold:
            rows.append({'recall': recall_at_k(ranked, gold, k), 'precision': precision_at_k(ranked, gold, k),
                         'mrr': reciprocal_rank(ranked, gold, k), 'hit': float(bool(set(dedupe(ranked)[:k]) & gold))})
        else:
            rows.append(dict.fromkeys(('recall', 'precision', 'mrr', 'hit'), 0.0))

    def mean(indices):
        return {'n': len(indices), **{key: sum(rows[i][key] for i in indices) / len(indices) if indices else 0.0
                                      for key in ('recall', 'precision', 'mrr', 'hit')}}

    condition = [bool(g) for g in golds] if conditional is None else conditional
    if len(condition) != len(rows):
        raise ValueError('조건부 분모 길이가 다릅니다.')
    return {'all': mean(list(range(len(rows)))), 'conditional': mean([i for i, include in enumerate(condition) if include])}


def failure_reason(row, gold, candidates, ranked, k, task='character'):
    gold = {score_ref(ref) for ref in gold}
    candidates = {score_ref(ref) for ref in candidates}
    if {score_ref(ref) for ref in ranked[:k]} & gold:
        return None
    if row.get('error') or (row.get('event', 0) > LIMIT if task == 'writer' else row.get('outside')):
        return 'outside_or_mapping'
    if not gold:
        return 'no_independent_gold'
    return 'excluded_from_candidates' if not (gold & candidates) else 'outside_top_k'
