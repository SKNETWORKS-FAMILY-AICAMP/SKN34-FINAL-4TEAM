"""기준 일곱 구성과 미리 고정한 연구 후보를 같은 문서로 실행한다."""
import argparse
import hashlib
import json
import re
from collections import defaultdict

import numpy as np

from hs_data import Corpus, WORLD_PATH, chapter_hash, sha256
from hs_prepare import DATASET, OUT, read_jsonl, save_jsonl
from hs_core import active_indices, fuse_for_character, gold_stamp, merge_bm25, needs_work, shard_rows, versioned_ref, writer_ref
from hs_vectors import load_vectors, trimmed
from embed import best_window, cached_embeddings
from metrics import dedupe
from app.novelbrain.models import RecallItem
from app.novelbrain.service import (_bm25_build, _bm25_score, _graph, _ranked, bm25_rank, episode_settings,
                                    filter_for_character, recall, rrf, seed_cards)
from app.story_qa.models import Excerpt

CONFIGS = ('B1 Vector', 'B2 BM25', 'B3 Graph', 'B4 Vector+BM25', 'B5 Graph+Vector+BM25', 'NovelBrain', 'Candidate')
RESEARCH = {'character': ('C1 Vector+BM25 filtered', 'C2 1-hop Vector+BM25'),
            'writer': ('C3 Graph+Vector', 'C4 NovelBrain+Graph')}


def ranking_stamp(corpus):
    """검색 입력 또는 구현이 바뀌면 기존 순위를 재사용하지 않는다."""
    here = __import__('pathlib').Path(__file__).resolve().parent
    files = [here / name for name in ('hs_run.py', 'hs_core.py', 'hs_data.py', 'hs_vectors.py')]
    files += [here.parents[2] / 'app/novelbrain/service.py', here.parents[2] / 'app/novelbrain/models.py', here.parent / 'embed.py']
    data = [sha256(path) for path in files] + [sha256(WORLD_PATH), chapter_hash(corpus.files),
                                                sha256(OUT / 'questions-ko.jsonl'), sha256(OUT / 'vectors/metadata.json')]
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()


def document_ref(doc):
    if doc['kind'] == 'relation':
        return f'{doc["ref"]}@v{doc["version"]}'
    return doc['ref']


def bare_ref(ref):
    return re.sub(r'@v\d+$', '', ref)


def rankings_to_top(ranking, writer):
    return dedupe([writer_ref(ref) if writer else ref for ref in ranking])[:10]


def active(corpus, docs, episode):
    snap = corpus.snapshot(episode)
    indices = active_indices(docs, episode, {card.id for card in snap.cards}, {relation.id for relation in snap.relations})
    return snap, indices


def baseline(query, scores, corpus, docs, snap, indices, index, writer):
    versions = corpus.versions_at(snap.episode)
    local = [docs[i] for i in indices]
    order = np.argsort(-scores[np.asarray(indices)], kind='stable')
    vector = [document_ref(local[i]) for i in order]
    bm25 = [ref for ref, _ in _bm25_score(index, query)]
    graph = [versioned_ref(ref, versions) for ref, _, _ in _graph(snap, query)]
    merged2 = [ref for ref, _ in rrf([vector, bm25])]
    merged3 = [ref for ref, _ in rrf([graph, vector, bm25])]
    found = {name: rankings_to_top(ranking, writer) for name, ranking in zip(CONFIGS[:5],
             (vector, bm25, graph, merged2, merged3), strict=True)}
    return found, vector, graph


def excerpts(query, scores, docs, indices, episode):
    manuscript = [i for i in indices if docs[i]['kind'] == 'manuscript' and docs[i]['episode'] <= episode]
    chosen = sorted(manuscript, key=lambda i: -float(scores[i]))[:20]
    return [Excerpt(id=docs[i]['ref'][11:], episode=docs[i]['episode'], quote=best_window(docs[i]['text'], query)) for i in chosen]


def candidate(query, snap, docs, indices, actor, episode, writer, versions):
    from hs_core import one_hop
    seeds = set(seed_cards(query, snap.cards)) if writer else {actor}
    cards, relations = one_hop(snap, seeds)
    selected = []
    for i in indices:
        doc = docs[i]
        ref = doc['ref']
        if doc['kind'] == 'relation' and ref[9:] in relations:
            selected.append((document_ref(doc), doc['text']))
        elif doc['kind'] == 'card':
            card_id, _, part = ref[5:].partition('#')
            if card_id in cards and (writer or card_id == actor or part in ('', 'identity')):
                selected.append((ref, doc['text']))
    ranked = bm25_rank(query, selected)
    if not writer:
        selected_by_ref = dict(selected)
        items = [RecallItem(ref=bare_ref(ref), source='bm25', text=text, rank=i + 1, score=score)
                 for i, (ref, score) in enumerate(ranked) for text in [selected_by_ref[ref]]]
        kept, _ = filter_for_character(items, snap, actor, episode)
        ranking = [versioned_ref(item.ref, versions) for item in kept]
        # 자체 문서·1-hop·필터를 통과할 수 있는 후보: 질의 점수와 무관하게 검사한다.
        all_items = [RecallItem(ref=bare_ref(ref), source='bm25', text=text, rank=i + 1, score=1.0)
                     for i, (ref, text) in enumerate(selected)]
        allowed, _ = filter_for_character(all_items, snap, actor, episode)
        pool = {versioned_ref(item.ref, versions) for item in allowed}
    else:
        ranking = [ref for ref, _ in ranked]
        pool = {writer_ref(ref) for ref, _ in selected}
    return rankings_to_top(ranking, writer), pool, selected


def service_candidate_gold(gold, snap, docs, indices, excerpts_, actor, episode, writer, versions):
    """정답의 후보 제외와 순위 실패를 구분한다."""
    active_docs = {document_ref(docs[i]): docs[i] for i in indices}
    excerpt_text = {f'manuscript:{item.id}': item.quote for item in excerpts_}
    if writer:
        available = {writer_ref(ref) for ref, doc in active_docs.items() if doc['kind'] != 'manuscript'}
        available.update(excerpt_text)
        return sorted(gold & available)
    items = []
    for ref in gold:
        doc = active_docs.get(ref)
        if not doc or (doc['kind'] == 'manuscript' and ref not in excerpt_text):
            continue
        text = excerpt_text[ref] if doc['kind'] == 'manuscript' else doc['text']
        items.append(RecallItem(ref=bare_ref(ref), source='bm25', text=text, rank=len(items) + 1, score=1.0))
    kept, _ = filter_for_character(items, snap, actor, episode)
    return sorted(versioned_ref(item.ref, versions) for item in kept)


def run(shard=None):
    corpus = Corpus()
    all_rows = read_jsonl(OUT / 'questions-ko.jsonl')
    rows = shard_rows(all_rows, *shard) if shard else all_rows
    gold_path = OUT / 'gold.jsonl'
    gold_records = {r['id']: r for r in read_jsonl(gold_path)} if gold_path.exists() else {}
    docs = corpus.documents()
    matrix = load_vectors(corpus, docs)
    texts, query_truncated = trimmed([r.get('question', '') for r in all_rows], 'query')
    queries = cached_embeddings(OUT / 'query_vectors.npy', texts, 'query')
    query_vectors = {r['id']: queries[i] for i, r in enumerate(all_rows)}
    output = OUT / 'runs' / (f'rankings-{shard[0]}-of-{shard[1]}.jsonl' if shard else 'rankings.jsonl')
    previous = {(r['task'], r['id']): r for r in read_jsonl(output)} if output.exists() else {}
    stamp = ranking_stamp(corpus)
    full_snap, full_indices = active(corpus, docs, 132)
    groups = defaultdict(list)
    for row in rows:
        if row.get('fake') or row.get('failed') or row.get('error'):
            continue
        groups[('character', row['cutoff'])].append(row)
        if row['event'] <= 132:
            groups[('writer', row['event'])].append(row)
    base_pending = any((task, row['id']) not in previous or previous[(task, row['id'])].get('failed') or
                       previous[(task, row['id'])].get('rank_stamp') != stamp
                       for (task, _), group in groups.items() for row in group)
    full_index = _bm25_build([(document_ref(docs[i]), docs[i]['text']) for i in full_indices]) if base_pending else None
    done = len(previous)
    for (task, episode), batch in sorted(groups.items()):
        todo = [row for row in batch if previous.get((task, row['id']), {}).get('rank_stamp') != stamp or
                needs_work(previous.get((task, row['id'])),
                                                   row['id'] in gold_records or row['event'] > 132,
                                                   gold_stamp(gold_records.get(row['id'], {}))
                                                   if row['id'] in gold_records or row['event'] > 132 else None)]
        if not todo:
            continue
        snap, indices = active(corpus, docs, episode)
        versions = corpus.versions_at(episode)
        needs_rank = any((task, row['id']) not in previous or previous[(task, row['id'])].get('failed') or
                         previous[(task, row['id'])].get('rank_stamp') != stamp for row in todo)
        index = full_index if task == 'character' else (_bm25_build([(document_ref(docs[i]), docs[i]['text']) for i in indices]) if needs_rank else None)
        world_index = (_bm25_build([(document_ref(docs[i]), docs[i]['text']) for i in indices if docs[i]['kind'] != 'manuscript'])
                       if needs_rank and DATASET == '500' else None)
        for row in todo:
            try:
                writer = task == 'writer'
                query = row['question']
                scores = matrix @ query_vectors[row['id']]
                old = previous.get((task, row['id']))
                found = old['rankings'] if old and not old.get('failed') and old.get('rank_stamp') == stamp else None
                actor = corpus.key_to_id[row['character_key']]
                passage = excerpts(query, scores, docs, indices, episode)
                if found is None:
                    base_snap, base_indices = (snap, indices) if writer else (full_snap, full_indices)
                    found, vector, graph = baseline(query, scores, corpus, docs, base_snap, base_indices, index, writer)
                    if writer:
                        settings = episode_settings(snap, episode)
                        passages = [{'ref': f'manuscript:{item.id}', 'type': 'manuscript', 'text': item.quote, 'episode': item.episode} for item in passage]
                        service = [versioned_ref(item['ref'], versions) for item in _ranked(snap, episode, query, settings, passages)]
                    else:
                        service = [versioned_ref(item.ref, versions) for item in recall(snap, actor, episode, query, stage=3, manuscript=passage, k=10).items]
                    found['NovelBrain'] = rankings_to_top(service, writer)
                candidate_rank, pool, selected = candidate(query, snap, docs, indices, actor, episode, writer, versions)
                found['Candidate'] = candidate_rank
                if DATASET == '500' and (old is None or old.get('failed') or old.get('rank_stamp') != stamp):
                    passages_by_ref = {f'manuscript:{item.id}': item.quote for item in passage}
                    if writer:
                        found['C3 Graph+Vector'] = rankings_to_top([ref for ref, _ in rrf([graph, vector])], True)
                        bm25_world = [ref for ref, _ in _bm25_score(world_index, query)]
                        found['C4 NovelBrain+Graph'] = rankings_to_top([ref for ref, _ in rrf([list(passages_by_ref), bm25_world, graph])], True)
                    else:
                        selected_indices = [i for i in indices if docs[i]['kind'] != 'manuscript' or docs[i]['ref'] in passages_by_ref]
                        c1_docs = {document_ref(docs[i]): passages_by_ref.get(docs[i]['ref'], docs[i]['text']) for i in selected_indices}
                        c1_vector = [document_ref(docs[i]) for i in sorted(selected_indices, key=lambda i: -float(scores[i]))]
                        manuscript_index = _bm25_build(list(passages_by_ref.items()))
                        c1_bm25 = [ref for ref, _ in _bm25_score(merge_bm25(world_index, manuscript_index), query)]
                        found['C1 Vector+BM25 filtered'] = fuse_for_character([c1_vector, c1_bm25], c1_docs, snap, actor, episode)
                        selected_docs = dict(selected)
                        by_ref = {document_ref(docs[i]): i for i in indices}
                        c2_vector = sorted(selected_docs, key=lambda ref: -float(scores[by_ref[ref]]))
                        c2_bm25 = [ref for ref, _ in bm25_rank(query, selected)]
                        found['C2 1-hop Vector+BM25'] = fuse_for_character([c2_vector, c2_bm25], selected_docs, snap, actor, episode)
                gold_ready = row['id'] in gold_records or row['event'] > 132
                judgment = gold_records.get(row['id'], {}).get('judgments', {})
                gold = {ref for ref, relevant in judgment.items() if relevant}
                if writer:
                    gold = {writer_ref(ref) for ref in gold}
                service_gold = service_candidate_gold(gold, snap, docs, indices, passage, actor, episode, writer, versions)
                result = {'id': row['id'], 'task': task, 'rankings': found, 'eligible_gold': {
                    'NovelBrain': service_gold, 'Candidate': sorted(gold & pool)}, 'failed': None, 'gold_ready': gold_ready,
                          'gold_stamp': gold_stamp(gold_records.get(row['id'], {})) if gold_ready else None, 'rank_stamp': stamp}
            except Exception as error:
                result = {'id': row['id'], 'task': task, 'rankings': {name: [] for name in CONFIGS},
                          'eligible_gold': {'NovelBrain': [], 'Candidate': []}, 'failed': type(error).__name__, 'gold_ready': False, 'rank_stamp': stamp}
            previous[(task, row['id'])] = result
            save_jsonl(output, sorted(previous.values(), key=lambda r: (r['task'], r['id'])))
            done += 1
            if done % 10 == 0:
                print(f'search runs: {done}, failed: {sum(bool(r["failed"]) for r in previous.values())}', flush=True)
    (OUT / 'runs' / (f'query-metadata-{shard[0]}.json' if shard else 'query-metadata.json')).write_text(json.dumps({'truncated': query_truncated}))
    print(f'search complete: {len(previous)}, failed: {sum(bool(r["failed"]) for r in previous.values())}, '
          f'gold pending: {sum(not r["gold_ready"] for r in previous.values())}', flush=True)


def merge(count):
    parts = [read_jsonl(OUT / 'runs' / f'rankings-{i}-of-{count}.jsonl') for i in range(count)]
    records = [row for part in parts for row in part]
    keys = {(row['task'], row['id']) for row in records}
    rows = read_jsonl(OUT / 'questions-ko.jsonl')
    expected = {(task, row['id']) for row in rows if not row.get('fake') and not row.get('failed') and not row.get('error')
                for task in (('character', 'writer') if row['event'] <= 132 else ('character',))}
    stamps = {row['rank_stamp'] for row in records}
    if len(keys) != len(records) or keys != expected or len(stamps) != 1 or next(iter(stamps)) != ranking_stamp(Corpus()):
        raise ValueError('분할 검색 결과가 누락되었거나 입력·구현이 다릅니다.')
    save_jsonl(OUT / 'runs/rankings.jsonl', sorted(records, key=lambda row: (row['task'], row['id'])))
    first = OUT / 'runs/query-metadata-0.json'
    (OUT / 'runs/query-metadata.json').write_text(first.read_text())
    print(f'merged runs: {len(records)}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--shard', help='예: 0/4')
    parser.add_argument('--merge', type=int)
    args = parser.parse_args()
    if args.merge:
        merge(args.merge)
    else:
        run(tuple(map(int, args.shard.split('/'))) if args.shard else None)
