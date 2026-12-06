"""기존 독립 판정 중 엄격 후보만 남긴다. 모델을 다시 부르지 않는다."""
from hs_data import Corpus
from hs_prepare import OUT, read_jsonl, save_jsonl
from hs_gold import independent_candidates
from hs_core import gold_stamp, versioned_ref
from hs_select import needs_strict


def strict():
    corpus = Corpus()
    rows = read_jsonl(OUT / 'questions-ko.jsonl')
    gold = {row['id']: row for row in read_jsonl(OUT / 'gold.jsonl')}
    path = OUT / 'gold-strict.jsonl'
    results = {row['id']: row for row in read_jsonl(path)} if path.exists() else {}
    for row in sorted(rows, key=lambda r: (r.get('event', 999), r['id'])):
        original = gold.get(row['id'])
        if not original or original['failed']:
            continue
        if not needs_strict(results.get(row['id']), gold_stamp(original)):
            continue
        if row.get('fake') or row.get('failed') or row.get('error') or row.get('event', 999) > 132:
            results[row['id']] = {'id': row['id'], 'judgments': {}, 'failed': 0, 'source_stamp': gold_stamp(original)}
            continue
        snapshot = corpus.snapshot(row['event'])
        candidates = independent_candidates(row, snapshot, corpus.chunks, corpus.key_to_id, corpus.relation_first, strict=True)
        versions = corpus.versions_at(row['event'])
        refs = {versioned_ref(ref, versions) for ref in candidates}
        results[row['id']] = {'id': row['id'], 'judgments': {ref: decision for ref, decision in original['judgments'].items() if ref in refs},
                              'failed': 0, 'source_stamp': gold_stamp(original)}
        if len(results) % 25 == 0:
            print(f'strict candidates: {len(results)}/{len(rows)}', flush=True)
    save_jsonl(path, sorted(results.values(), key=lambda r: r['id']))
    print(f'strict complete: {len(results)}/{len(rows)}, pending: {len(rows) - len(results)}', flush=True)


if __name__ == '__main__':
    strict()
