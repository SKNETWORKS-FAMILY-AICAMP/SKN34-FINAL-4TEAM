"""이미 판정된 응답을 재사용하고 미판정 후보만 다시 판정한다."""
from hs_data import Corpus
from hs_prepare import DATASET, JUDGE_PROMPT, OUT, llm_client, read_jsonl, save_jsonl
from hs_gold import Judgments, independent_candidates, judge_batch, judge_batches, parallel_judgments, unjudged_candidates
from hs_core import versioned_ref


def repair():
    corpus = Corpus()
    rows = {row['id']: row for row in read_jsonl(OUT / 'questions-ko.jsonl')}
    path = OUT / 'gold.jsonl'
    gold = {record['id']: record for record in read_jsonl(path)}
    client = llm_client()
    for idx, record in gold.items():
        row = rows[idx]
        if row.get('fake'):
            gold[idx] = {'id': idx, 'judgments': {}, 'failed': 0, 'skipped': True, 'versioned': True}
            continue
        if not record['failed']:
            continue
        snap = corpus.snapshot(row['event'])
        versions = corpus.versions_at(row['event'])
        old = independent_candidates(row, snap, corpus.chunks, corpus.key_to_id, corpus.relation_first,
                                     normalize_relations=DATASET != '150')
        for request in judge_batches(old, row['summary'], 'independent_gold'):
            if client.is_cached(JUDGE_PROMPT, request[1], schema=Judgments, max_output_tokens=2000):
                judged, _ = judge_batch(request, client)
                record['judgments'].update({versioned_ref(ref, versions): value for ref, value in judged.items()})
        candidates = independent_candidates(row, snap, corpus.chunks, corpus.key_to_id, corpus.relation_first)
        missing = unjudged_candidates(candidates, record['judgments'], versions)
        requests = [judge_batches({ref: text}, row['summary'], 'independent_gold_retry')[0] for ref, text in missing.items()]
        for _, judged, _ in parallel_judgments([(idx, request) for request in requests], client):
            record['judgments'].update({versioned_ref(ref, versions): value for ref, value in judged.items()})
        record['failed'] = len(unjudged_candidates(candidates, record['judgments'], versions))
        save_jsonl(path, sorted(gold.values(), key=lambda r: r['id']))
        print(f'repaired question {idx}, unjudged candidates {record["failed"]}', flush=True)
    save_jsonl(path, sorted(gold.values(), key=lambda r: r['id']))
    print(f'repair complete: unjudged candidates {sum(r["failed"] for r in gold.values())}', flush=True)


if __name__ == '__main__':
    repair()
