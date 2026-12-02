"""상위 검색 결과의 미판정 항목을 구성 이름 없이 섞어 추가 판정한다."""
from hs_data import Corpus
from hs_prepare import OUT, llm_client, read_jsonl, save_jsonl
from hs_core import needs_work, pool_in_scope, pool_stamp
from hs_gold import LARGE_BATCH, judge_batches, parallel_judgments
from hs_run import document_ref
from hs_select import reusable_pool, retry_pool_individually
from app.novelbrain.service import episode_settings


def pool():
    corpus = Corpus()
    rows = read_jsonl(OUT / 'questions-ko.jsonl')
    gold = {r['id']: r for r in read_jsonl(OUT / 'gold.jsonl')}
    runs = read_jsonl(OUT / 'runs/rankings.jsonl')
    expected = {(task, row['id']) for row in rows if not row.get('fake') and not row.get('failed') and not row.get('error')
                for task in (('character', 'writer') if row['event'] <= 132 else ('character',))}
    real_ids = {row['id'] for row in rows if not row.get('fake')}
    if not expected <= {(r['task'], r['id']) for r in runs} or not real_ids <= set(gold) or any(gold[idx]['failed'] for idx in real_ids):
        raise RuntimeError('검색과 독립 정답 복구를 먼저 완료해야 합니다.')
    docs = {document_ref(doc): doc['text'] for doc in corpus.documents()}
    path = OUT / 'gold-pooled.jsonl'
    completed = {r['id']: r for r in read_jsonl(path)} if path.exists() else {}
    client = llm_client()
    pending, jobs = {}, []
    for row in sorted(rows, key=lambda r: (r.get('event', 999), r['id'])):
        if row['id'] not in gold:
            continue
        records = [record for record in runs if record['id'] == row['id']]
        stamp = pool_stamp(gold[row['id']], records)
        if not needs_work(completed.get(row['id']), True, stamp):
            continue
        if row.get('fake') or row.get('failed') or not records or not pool_in_scope(row):
            completed[row['id']] = {'id': row['id'], 'judgments': {}, 'failed': 0, 'skipped': True, 'gold_ready': True, 'gold_stamp': stamp}
            continue
        refs = {ref for record in records for ranks in record['rankings'].values() for ref in ranks}
        refs -= set(gold[row['id']]['judgments'])
        # 작가 경로는 인물 문서를 card 하나로 묶어 내므로 그 묶음도 별도 항목으로 판정한다.
        aggregates = {}
        if row.get('event', 999) <= 132:
            settings = episode_settings(corpus.snapshot(row['event']), row['event'])
            aggregates = {item['ref']: f'{item["title"]}\n{item["text"]}' for item in settings if item['type'] == 'character'}
        candidates = {ref: docs.get(ref, aggregates.get(ref)) for ref in refs}
        missing = sum(text is None for text in candidates.values())
        candidates = {ref: text for ref, text in candidates.items() if text is not None}
        previous = reusable_pool(completed.get(row['id']), stamp, set(candidates))
        unjudged = {ref: text for ref, text in candidates.items() if ref not in previous}
        requests = ([judge_batches({ref: text}, row['summary'], 'pooled_gold')[0] for ref, text in unjudged.items()]
                    if retry_pool_individually(completed.get(row['id']), stamp) else
                    judge_batches(unjudged, row['summary'], 'pooled_gold', LARGE_BATCH))
        pending[row['id']] = {'remaining': len(requests), 'judgments': previous, 'failed': missing, 'stamp': stamp}
        if not requests:
            completed[row['id']] = {'id': row['id'], 'judgments': previous, 'failed': missing, 'skipped': False, 'gold_ready': True, 'gold_stamp': stamp}
        jobs.extend((row['id'], request) for request in requests)
    save_jsonl(path, sorted(completed.values(), key=lambda r: r['id']))
    for idx, judged, failed in parallel_judgments(jobs, client):
        state = pending[idx]
        state['judgments'].update(judged)
        state['failed'] += failed
        state['remaining'] -= 1
        if not state['remaining']:
            completed[idx] = {'id': idx, 'judgments': state['judgments'], 'failed': state['failed'], 'skipped': False,
                              'gold_ready': True, 'gold_stamp': state['stamp']}
            save_jsonl(path, sorted(completed.values(), key=lambda r: r['id']))
            if len(completed) % 10 == 0:
                print(f'pool: {len(completed)}/{len(rows)}, failed candidates: {sum(r["failed"] for r in completed.values())}', flush=True)
    save_jsonl(path, sorted(completed.values(), key=lambda r: r['id']))
    print(f'pool complete: {len(completed)}, failed candidates: {sum(r["failed"] for r in completed.values())}', flush=True)


if __name__ == '__main__':
    pool()
