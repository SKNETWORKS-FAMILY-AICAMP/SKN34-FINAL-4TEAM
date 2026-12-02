"""독립 후보와 익명 풀링 후보를 사건 요약과 대조한다."""
import json
import random
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

from pydantic import BaseModel

from hs_data import Corpus
from hs_prepare import DATASET, JUDGE_PROMPT, OUT, llm_client, read_jsonl, save_jsonl
from hs_core import versioned_ref
from app.card_links import strip_card_links
from app.novelbrain.service import _documents, _fold, _mention_pattern, relation_text

JUDGE_BATCH = 40
LARGE_BATCH = 80
GENERIC_ALIASES = frozenset(('엄마', '아빠', '형', '누나', '언니', '오빠', '어머니', '아버지', '부모님', '선생님', '교수님',
                             '아저씨', '아주머니', '할아버지', '할머니', '친구들', '학생들', '아이들', '사람들',
                             'mother', 'father', 'mom', 'dad', 'teacher', 'professor', 'student', 'friend', 'man', 'woman', 'boy', 'girl'))


class Decision(BaseModel):
    id: int
    relevant: bool


class Judgments(BaseModel):
    judgments: list[Decision]


def independent_candidates(row, world, chunks, key_to_id, relation_first, strict=False, normalize_relations=True):
    """검색 순위에 의존하지 않고 사건 회차와 참여 인물만으로 후보를 고른다."""
    episode = row['event']
    names = [row['names'][name] for name in row['participants'] if name in row['names']]
    ids = {key_to_id[n['key']] for n in names if n['key'] in key_to_id}
    titles = {_fold(n['title'].strip()) for n in names if n['title'].strip()}
    aliases = {_fold(s.strip()) for n in names for s in n['aliases'] if isinstance(s, str) and s.strip()
               and (not strict or (len(''.join(s.split())) > 2 and _fold(s.strip()) not in GENERIC_ALIASES))}
    terms = titles | aliases
    patterns = [_mention_pattern(term) for term in terms] if strict else []

    def mentions(text):
        return any(pattern.search(_fold(text)) for pattern in patterns) if strict else any(name in text.casefold() for name in terms)

    cards = {card.id: card for card in world.cards}
    connected = {end for relation in world.relations if relation.source in ids or relation.target in ids
                 for end in (relation.source, relation.target)}
    documents = _documents(world.cards)
    candidates = {}
    for ref, (title, text) in documents.items():
        card_id = ref[5:].split('#', 1)[0]
        card = cards[card_id]
        if ref == f'card:{card_id}#ep{episode:02d}' and card_id in ids:
            candidates[ref] = f'{title}\n{text}'
        elif card.revealFromEpisode == episode and '#' not in ref and (card_id in connected or mentions(f'{title}\n{text}')):
            candidates[ref] = f'{title}\n{text}'
        elif card.revealFromEpisode == episode and ref.endswith('#identity') and (card_id in connected or mentions(f'{title}\n{text}')):
            candidates[ref] = f'{title}\n{text}'
    for relation in world.relations:
        if relation_first.get(relation.id) == episode and (relation.source in ids or relation.target in ids):
            body = strip_card_links(relation.body) if normalize_relations else relation.body
            candidates[f'relation:{relation.id}'] = f'{relation_text(relation, cards)}\n{body}'
    candidates.update({chunk['ref']: chunk['text'] for chunk in chunks if chunk['episode'] == episode and mentions(chunk['text'])})
    return candidates


def judge_batches(items, summary, kind, batch_size=JUDGE_BATCH):
    """순서를 섞고 검색 구성은 보내지 않는다. 응답 누락·중복은 실패로 센다."""
    shuffled = sorted(items.items()) if kind == 'pooled_gold' else list(items.items())
    random.Random(summary).shuffle(shuffled)
    requests = []
    for start in range(0, len(shuffled), batch_size):
        batch = shuffled[start:start + batch_size]
        request = json.dumps({'summary': summary, 'candidates': [{'id': i, 'text': text} for i, (_, text) in enumerate(batch)]}, ensure_ascii=False)
        requests.append((batch, request, kind))
    return requests


def judge_batch(request, client):
    batch, text, kind = request
    try:
        tokens = 4000 if kind in ('independent_gold_large', 'pooled_gold') else 2000
        response = client.ask(kind, JUDGE_PROMPT, text, schema=Judgments, max_output_tokens=tokens)
        counts = Counter(decision.id for decision in response.judgments)
        if any(idx < 0 or idx >= len(batch) for idx in counts):
            raise ValueError('judgment_ids')
        judged = {batch[decision.id][0]: decision.relevant for decision in response.judgments if counts[decision.id] == 1}
        return judged, len(batch) - len(judged)
    except Exception:
        return {}, len(batch)


def cached_judgments(requests, client):
    for request in requests:
        tokens = 4000 if request[2] in ('independent_gold_large', 'pooled_gold') else 2000
        if client.is_cached(JUDGE_PROMPT, request[1], schema=Judgments, max_output_tokens=tokens):
            judged, _ = judge_batch(request, client)
            yield judged


def unjudged_candidates(candidates, judgments, versions):
    return {ref: text for ref, text in candidates.items() if versioned_ref(ref, versions) not in judgments}


def parallel_judgments(jobs, client):
    with ThreadPoolExecutor(max_workers=24) as pool:
        futures = {pool.submit(judge_batch, request, client): idx for idx, request in jobs}
        for future in as_completed(futures):
            judged, failed = future.result()
            yield futures[future], judged, failed


def gold():
    corpus = Corpus()
    rows = read_jsonl(OUT / 'questions-ko.jsonl')
    client = llm_client()
    path = OUT / 'gold.jsonl'
    results = {r['id']: r for r in read_jsonl(path)} if path.exists() else {}
    pending, jobs = {}, []
    for row in sorted(rows, key=lambda r: (r.get('event', 999), r['id'])):
        existing = results.get(row['id'])
        if existing and not existing['failed']:
            if not existing.get('versioned') and row.get('event', 999) <= 132:
                versions = corpus.versions_at(row['event'])
                existing['judgments'] = {versioned_ref(ref, versions): value for ref, value in existing['judgments'].items()}
                existing['versioned'] = True
            continue
        if row.get('error') or row.get('failed') or row.get('fake') or row.get('event', 999) > 132:
            results[row['id']] = {'id': row['id'], 'judgments': {}, 'failed': 0, 'skipped': True, 'versioned': True}
            continue
        snapshot = corpus.snapshot(row['event'])
        candidates = independent_candidates(row, snapshot, corpus.chunks, corpus.key_to_id, corpus.relation_first)
        versions = corpus.versions_at(row['event'])
        converted = {ref: versioned_ref(ref, versions) for ref in candidates}
        already = dict(existing['judgments']) if existing and existing.get('versioned') else {}
        if DATASET == '500':
            for judged in cached_judgments(judge_batches(candidates, row['summary'], 'independent_gold'), client):
                already.update({converted[ref]: value for ref, value in judged.items()})
            missing = unjudged_candidates(candidates, already, versions)
            while missing:
                requests = judge_batches(missing, row['summary'], 'independent_gold_large', LARGE_BATCH)
                before = len(missing)
                for judged in cached_judgments(requests, client):
                    already.update({converted[ref]: value for ref, value in judged.items()})
                missing = unjudged_candidates(candidates, already, versions)
                if len(missing) == before:
                    break
            requests = judge_batches(missing, row['summary'], 'independent_gold_large', LARGE_BATCH)
        else:
            requests = judge_batches(candidates, row['summary'], 'independent_gold')
        pending[row['id']] = {'remaining': len(requests), 'judgments': already, 'failed': 0, 'converted': converted}
        if not requests:
            results[row['id']] = {'id': row['id'], 'judgments': already, 'failed': 0, 'skipped': False, 'versioned': True}
        jobs.extend((row['id'], request) for request in requests)
    save_jsonl(path, sorted(results.values(), key=lambda r: r['id']))
    for idx, judged, failed in parallel_judgments(jobs, client):
        record = pending[idx]
        record['judgments'].update({record['converted'][ref]: value for ref, value in judged.items()})
        record['failed'] += failed
        record['remaining'] -= 1
        if not record['remaining']:
            results[idx] = {'id': idx, 'judgments': record['judgments'], 'failed': record['failed'], 'skipped': False, 'versioned': True}
            save_jsonl(path, sorted(results.values(), key=lambda r: r['id']))
            if len(results) % 10 == 0:
                print(f'gold: {len(results)}/{len(rows)}, failed candidates: {sum(r["failed"] for r in results.values())}', flush=True)
    save_jsonl(path, sorted(results.values(), key=lambda r: r['id']))
    print(f'gold complete: {len(results)}, failed candidates: {sum(r["failed"] for r in results.values())}', flush=True)


if __name__ == '__main__':
    gold()
