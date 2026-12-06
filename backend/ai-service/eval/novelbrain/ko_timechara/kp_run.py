"""W8 문단 구성·진단과 로컬 게이트웨이 실행."""

import concurrent.futures
import json

import kq_run as audit
import kt_run
import kv_analyze
from ko_diagnose import evidence_in_context
from ko_prepare import ORACLE, V2C, generation_key, quotes_of, read
from kp_passage import gate_passages, select_passages
from kt_common import KT
from kt_context import unseen_exposure
from kt_questions import load_knowledge

PASSAGE = V2C / 'passage'
CONFIGS = ('s3+passage', 's3+passage-gated')


def write(path, value):
    audit.QUALITY = PASSAGE
    audit.write_json(path, value)


def evidence(passages, row, oracle):
    items = [{'ref': f'manuscript:passage:{i}', 'text': p['text']} for i, p in enumerate(passages)]
    lookup = {'chunk': {f'passage:{i}': p['episode'] for i, p in enumerate(passages)}, 'when': {}, 'reveal': {}}
    return bool(evidence_in_context(items, quotes_of(row), oracle, row['event_episode'], lookup))


def passage_exposure(passages, character, cutoff, knowledge):
    items = [{'ref': f'manuscript:passage:{i}', 'text': p['text']} for i, p in enumerate(passages)]
    chunks = {f'passage:{i}': p['episode'] for i, p in enumerate(passages)}
    by_episode = {record['episode']: record['events'] for record in knowledge}
    return unseen_exposure(items, {'character': character, 'cutoff': cutoff}, knowledge, chunks, by_episode)


def prepare():
    rows = read(V2C / 'questions.json')
    old = read(ORACLE / 'contexts.json')
    works = {wid: read(KT / 'works' / wid / 'work.json') for wid in sorted({r['work'] for r in rows})}
    worlds = {wid: read(KT / 'works' / wid / 'world.json') for wid in works}
    knowledge = {wid: load_knowledge(wid) for wid in works}
    episodes = {wid: {e['number']: e['text'] for e in work['episodes']} for wid, work in works.items()}
    output = {}
    for row in rows:
        qid, wid = row['id'], row['work']
        s3 = old[qid]['s3']
        picked = select_passages(row['question'], row['character'], row['cutoff'], s3['items'], episodes[wid], worlds[wid])
        gated = gate_passages(picked, row['character'], row['cutoff'], worlds[wid])
        removed = [p for p in picked if p not in gated]
        output[qid] = {'s3': s3, CONFIGS[0]: picked, CONFIGS[1]: gated, 'removed': removed,
                       'evidence': {CONFIGS[0]: evidence(picked, row, old[qid]['passages']),
                                    CONFIGS[1]: evidence(gated, row, old[qid]['passages'])},
                       'removed_evidence_count': sum(evidence([p], row, old[qid]['passages']) for p in removed),
                       'same_episode': {c: any(p['episode'] == row['event_episode'] for p in ps)
                                        for c, ps in ((CONFIGS[0], picked), (CONFIGS[1], gated))},
                       'unseen': {c: bool(s3['unseen'] or passage_exposure(ps, row['character'], row['cutoff'], knowledge[wid]))
                                  for c, ps in ((CONFIGS[0], picked), (CONFIGS[1], gated))},
                       'reproduced': old[qid]['reproduced']}
    PASSAGE.mkdir(parents=True, exist_ok=True)
    write(PASSAGE / 'contexts.json', output)
    print(f'구성 완료: {len(output)}문항 · s3 재현 불일치 {sum(not v["reproduced"] for v in output.values())}건', flush=True)


def model_context(base, passages, unseen):
    return {**base, 'unseen': unseen, 'items': base['items'] + [{'ref': f"manuscript:passage:{p['episode']}:{i}", 'text': p['text']}
                                               for i, p in enumerate(passages)]}


def evaluate():
    import sim_via

    audit.QUALITY = PASSAGE
    original = sim_via.client
    sim_via.client = lambda model, **kwargs: original(model, **{**kwargs, 'timeout': 90})
    sim_via.WAITS = ()
    rows = read(V2C / 'questions.json')
    stored = read(PASSAGE / 'contexts.json')
    previous = read(V2C / 'answers' / 'rows-v2-pilot.json')
    contexts = {row['idx']: {c: model_context(stored[row['id']]['s3'], stored[row['id']][c], stored[row['id']]['unseen'][c]) for c in CONFIGS}
                for row in rows}
    path = PASSAGE / 'rows.json'
    saved = read(path) if path.exists() else {}
    tasks, mirrors = [], {}
    for row in rows:
        qid = row['id']
        first = {}
        for config in CONFIGS:
            key = f'{qid}:{config}'
            ctx = contexts[row['idx']][config]
            digest = generation_key(row, ctx)
            if saved.get(key, {}).get('score') in (0, 1) and saved[key].get('input_hash') == digest:
                first[digest] = key
                continue
            saved.pop(key, None)
            if stored[qid]['reproduced'] and ctx['items'] == stored[qid]['s3']['items']:
                saved[key] = {**previous[f'{qid}:s3'], 'config': config, 'input_hash': digest, 'reused_previous': True}
                first[digest] = key
            elif digest in first:
                source = first[digest]
                if source in saved:
                    saved[key] = {**saved[source], 'config': config, 'reused_same_context': True}
                else:
                    mirrors.setdefault(source, []).append(key)
            else:
                first[digest] = key
                tasks.append((row, config))
    write(path, saved)
    worker = kt_run.make_work(contexts, kt_run.load_templates(), {})

    def one(task):
        row, config = task
        return worker(task, kv_analyze.Gateway(row['id'])) | {
            'gen_model': 'gpt-6.1-terra@low', 'judge_model': 'gpt-6.2-sol',
            'gen_via': 'ocx', 'judge_via': 'ocx', 'input_hash': generation_key(row, contexts[row['idx']][config])}

    completed, consecutive_failures = 0, 0
    print(f'문항 {len(rows)} × 2 · 신규 과제 {len(tasks)} · 재사용 {len(saved)}', flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        iterator, pending = iter(tasks), {}
        while not audit.STOP.is_set():
            while len(pending) < 6 and not audit.STOP.is_set():
                try:
                    task = next(iterator)
                except StopIteration:
                    break
                pending[pool.submit(one, task)] = task
            if not pending:
                break
            done, _ = concurrent.futures.wait(pending, return_when=concurrent.futures.FIRST_COMPLETED)
            for future in done:
                row, config = pending.pop(future)
                key = f"{row['id']}:{config}"
                saved[key] = future.result()
                for target in mirrors.get(key, []):
                    saved[target] = {**saved[key], 'config': target.split(':', 1)[1], 'reused_same_context': True}
                write(path, saved)
                completed += 1
                consecutive_failures = consecutive_failures + 1 if saved[key]['score'] is None else 0
                if consecutive_failures >= 6:
                    audit.STOP.set()
                    (PASSAGE / 'operational.stop').write_text('six consecutive task failures\n', encoding='utf-8')
                if completed % 20 == 0:
                    print(f'과제 {completed}/{len(tasks)} · 결과 {len(saved)}', flush=True)
        for future in concurrent.futures.as_completed(pending):
            row, config = pending[future]
            key = f"{row['id']}:{config}"
            saved[key] = future.result()
            for target in mirrors.get(key, []):
                saved[target] = {**saved[key], 'config': target.split(':', 1)[1], 'reused_same_context': True}
            write(path, saved)
    print(f'저장 {len(saved)}건 · 중단 {audit.STOP.is_set()}', flush=True)


def reconcile():
    """점수·응답은 유지하고 추가 문단까지 반영한 누설 진단 표지만 갱신한다."""
    rows = read(V2C / 'questions.json')
    stored = read(PASSAGE / 'contexts.json')
    path = PASSAGE / 'rows.json'
    saved = read(path)
    for row in rows:
        for config in CONFIGS:
            record = saved.get(f"{row['id']}:{config}")
            if record is None:
                continue
            current = stored[row['id']]
            ctx = model_context(current['s3'], current[config], current['unseen'][config])
            if record.get('input_hash') != generation_key(row, ctx):
                raise ValueError('saved response input hash does not match current context')
            record['unseen_ctx'] = ctx['unseen']
    write(path, saved)
    print(f'문단 누설 진단 표지 갱신 {len(saved)}건', flush=True)


if __name__ == '__main__':
    import sys
    {'prepare': prepare, 'evaluate': evaluate, 'reconcile': reconcile}[sys.argv[1]]()
