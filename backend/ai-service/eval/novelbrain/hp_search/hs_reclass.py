"""검색 순위를 재사용하되 최신 독립 정답의 후보 포함 여부만 다시 계산한다."""
import argparse
from collections import defaultdict

from hs_data import Corpus
from hs_prepare import OUT, read_jsonl, save_jsonl
from hs_core import gold_stamp, score_ref, shard_rows, writer_ref
from hs_run import active, candidate, document_ref, excerpts, ranking_stamp
from hs_select import eligible_ids
from hs_vectors import load_vectors, trimmed
from embed import cached_embeddings
from app.novelbrain.models import RecallItem
from app.novelbrain.service import filter_for_character


def reclassify(shard):
    corpus = Corpus()
    all_rows = read_jsonl(OUT / 'questions-ko.jsonl')
    rows = shard_rows(all_rows, *shard)
    gold = {row['id']: row for row in read_jsonl(OUT / 'gold.jsonl')}
    if not {row['id'] for row in rows} <= set(gold) or any(gold[row['id']]['failed'] for row in rows):
        raise RuntimeError('독립 정답 판정 실패를 먼저 복구해야 합니다.')
    path = OUT / 'runs' / f'rankings-{shard[0]}-of-{shard[1]}.jsonl'
    records = {(row['task'], row['id']): row for row in read_jsonl(path)}
    stamp = ranking_stamp(corpus)
    if any(row.get('rank_stamp') != stamp for row in records.values()):
        raise RuntimeError('검색 코드 또는 입력이 바뀌어 순위를 다시 실행해야 합니다.')
    docs = corpus.documents()
    matrix = load_vectors(corpus, docs)
    texts, _ = trimmed([row.get('question', '') for row in all_rows], 'query')
    vectors = cached_embeddings(OUT / 'query_vectors.npy', texts, 'query')
    queries = {row['id']: vectors[i] for i, row in enumerate(all_rows)}
    groups = defaultdict(list)
    for row in rows:
        if row.get('fake') or row.get('failed') or row.get('error'):
            continue
        groups[('character', row['cutoff'])].append(row)
        if row['event'] <= 132:
            groups[('writer', row['event'])].append(row)
    count = 0
    for (task, episode), batch in sorted(groups.items()):
        snapshot, indices = active(corpus, docs, episode)
        versions = corpus.versions_at(episode)
        for row in batch:
            record = records[(task, row['id'])]
            if record.get('failed'):
                continue
            actor, query = corpus.key_to_id[row['character_key']], row['question']
            scores = matrix @ queries[row['id']]
            passage = excerpts(query, scores, docs, indices, episode)
            _, pool, _ = candidate(query, snapshot, docs, indices, actor, episode, task == 'writer', versions)
            relevant = {ref for ref, value in gold[row['id']]['judgments'].items() if value}
            if task == 'writer':
                relevant = {writer_ref(ref) for ref in relevant}
                available = {writer_ref(document_ref(docs[i])) for i in indices if docs[i]['kind'] != 'manuscript'}
                available.update(f'manuscript:{item.id}' for item in passage)
                service = eligible_ids(relevant, available)
            else:
                target = {score_ref(ref) for ref in relevant}
                excerpt_text = {f'manuscript:{item.id}': item.quote for item in passage}
                items = []
                for i in indices:
                    doc, ref = docs[i], document_ref(docs[i])
                    if score_ref(ref) not in target or (doc['kind'] == 'manuscript' and ref not in excerpt_text):
                        continue
                    text = excerpt_text[ref] if doc['kind'] == 'manuscript' else doc['text']
                    items.append(RecallItem(ref=score_ref(ref), source='bm25', text=text, rank=len(items) + 1, score=1.0))
                kept, _ = filter_for_character(items, snapshot, actor, episode)
                service = eligible_ids(relevant, {item.ref for item in kept})
            record['eligible_gold'] = {'NovelBrain': sorted(service), 'Candidate': sorted(eligible_ids(relevant, pool))}
            record['gold_ready'], record['gold_stamp'] = True, gold_stamp(gold[row['id']])
            save_jsonl(path, sorted(records.values(), key=lambda item: (item['task'], item['id'])))
            count += 1
            if count % 25 == 0:
                print(f'gold candidate classification: {count}', flush=True)
    print(f'gold candidate classification complete: {count}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--shard', required=True, help='예: 0/4')
    args = parser.parse_args()
    reclassify(tuple(map(int, args.shard.split('/'))))
