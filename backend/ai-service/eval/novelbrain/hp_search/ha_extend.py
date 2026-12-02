"""A1이 고른 평가 함수와 사용자 요청 필터 제거 구성을 실행한다."""
import argparse
import hashlib
import json
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

from ha_run import DATA_DIR, Gate, append_jsonl, candidate_items, generate_task, grade_task, load_inputs, make_clients
from hs_prepare import read_jsonl
from hs_run import active
from run_timechara import TC

CONFIGS = ('a1-b0', 'a1-recency05', 'a1-b0+guard', 'a1-b0+verdict')
FROZEN_SHA256 = 'd4898db41b78f3c56f029b7cfba2c09af5a85227cd72403068760860c3efc755'


def load_a1():
    import ha_frozen_a1

    if hashlib.sha256(Path(ha_frozen_a1.__file__).read_bytes()).hexdigest() != FROZEN_SHA256:
        raise ValueError('a1_source_hash_mismatch')
    return ha_frozen_a1


def check_a1_manifest(saved, current):
    if saved != current:
        raise ValueError('a1_input_hash_mismatch')


def a1_manifest(stamp):
    plan_path = Path(__file__).with_name('ha_plan.json')
    return {'plan': hashlib.sha256(plan_path.read_bytes()).hexdigest(), 'frozen': FROZEN_SHA256, 'rank': stamp}


def ensure_a1_manifest(stamp):
    path = DATA_DIR / 'a1-input-manifest.json'
    current = a1_manifest(stamp)
    if path.exists():
        check_a1_manifest(json.loads(path.read_text()), current)
    elif (DATA_DIR / 'extra-contexts.jsonl').exists():
        raise ValueError('a1_input_manifest_missing')
    else:
        path.write_text(json.dumps(current, indent=2) + '\n')


def prepare_a1(module, snap, docs, indices, actor, episode, versions, options):
    prepared = module.prepare_character(snap, docs, indices, actor, episode, versions,
                                        scope=options.get('scope', 'one_hop'), filter_mode=options.get('filter_mode', 'strict'))
    own = f'card:{actor}#'
    prepared['selected'] = [(ref, text) for ref, text in prepared['selected'] if not ref.startswith(own)]
    if 'titles' in prepared:
        prepared['titles'] = [(ref, title) for ref, title in prepared['titles'] if not ref.startswith(own)]
    if 'allowed' in prepared:
        prepared['allowed'] = {ref for ref in prepared['allowed'] if not ref.startswith(own)}
    prepared['indices'] = {}
    return prepared


def extra_items(module, query, snap, docs, indices, actor, episode, versions, options, prepared=None):
    prepared = prepared if prepared is not None else prepare_a1(module, snap, docs, indices, actor, episode, versions, options)
    selected = prepared['selected']
    ranking = module.character_variant(query, snap, docs, indices, actor, episode, versions,
                                       k=8, prepared=prepared, **options)['ranking']
    return candidate_items(ranking, selected)


def selected_verdict(record, stamp=None):
    from ha_special import VERDICT, VERDICT_VERSION
    if (not record or record.get('failure') or record.get('verdict_version') != VERDICT_VERSION or
            (stamp is not None and record.get('stamp') != stamp)):
        return None
    return VERDICT.get(record.get('verdict'))


def run(workers, phase, limit):
    plan = json.loads(Path(__file__).with_name('ha_plan.json').read_text())
    module = load_a1()
    corpus, docs, rows, _, _, _, stamp = load_inputs()
    ensure_a1_manifest(stamp)
    extra_path, answer_path = DATA_DIR / 'extra-contexts.jsonl', DATA_DIR / 'answers.jsonl'
    contexts = {(r['id'], r['config']): r for r in read_jsonl(extra_path)} if extra_path.exists() else {}
    special_path = DATA_DIR / 'special-contexts.jsonl'
    verdicts = {r['id']: r for r in read_jsonl(special_path) if r['config'] == 'link_bm25+verdict'} if special_path.exists() else {}
    answers = {(r['id'], r['config']): r for r in read_jsonl(answer_path)} if answer_path.exists() else {}
    template = (TC / 'data/spatiotemporal_consistency_evaluation_prompt.txt').read_text()
    gate = Gate(workers)
    generator, judge = make_clients(gate)
    indexed = sorted(rows, key=lambda row: (row['cutoff'], row['id']))
    if limit:
        indexed = indexed[:limit]
    pending = set()
    completed = sum(config in CONFIGS for _, config in answers)
    last_episode, prepared_by_actor = None, {}

    def collect(done):
        nonlocal completed
        for future in done:
            record = future.result()
            append_jsonl(answer_path, record)
            answers[record['id'], record['config']] = record
            completed += 1
            if completed % 25 == 0:
                print(f'extra {phase}: {completed}, 429: {gate.rate_limits}, concurrency: {gate.limit}', flush=True)

    with ThreadPoolExecutor(max_workers=workers) as executor:
        for row in indexed:
            episode, actor = row['cutoff'], corpus.key_to_id[row['character_key']]
            if phase == 'generate':
                if episode != last_episode:
                    snap, indices = active(corpus, docs, episode)
                    versions = corpus.versions_at(episode)
                    last_episode, prepared_by_actor = episode, {}
            for config in CONFIGS:
                record = answers.get((row['id'], config))
                if phase == 'judge':
                    from ha_special import VERDICT_VERSION
                    if config.endswith('+verdict') and record and record['response'] is not None and record.get('verdict_version') != VERDICT_VERSION:
                        raise ValueError('stale_verdict_answer')
                    if record and record['response'] is not None and record['score'] is None and record['failure'] is None:
                        pending.add(executor.submit(grade_task, row, record, judge, template))
                    continue
                from ha_special import VERDICT_VERSION
                if record is not None and (not config.endswith('+verdict') or record.get('verdict_version') == VERDICT_VERSION):
                    continue
                key = config.removesuffix('+guard').removesuffix('+verdict')
                context = contexts.get((row['id'], key))
                if context is None:
                    try:
                        if actor not in prepared_by_actor:
                            prepared_by_actor[actor] = prepare_a1(module, snap, docs, indices, actor, episode, versions, plan['specs'][key])
                        items = extra_items(module, row['question'], snap, docs, indices, actor, episode, versions,
                                            plan['specs'][key], prepared=prepared_by_actor[actor])
                        context = {'id': row['id'], 'config': key, 'stamp': stamp, 'items': items, 'failure': None}
                    except Exception as error:
                        context = {'id': row['id'], 'config': key, 'stamp': stamp, 'items': [], 'failure': type(error).__name__}
                    contexts[row['id'], key] = context
                    append_jsonl(extra_path, context)
                if context['stamp'] != stamp:
                    raise ValueError('stored_context_stale')
                if context['failure']:
                    failed = {'id': row['id'], 'type': row['type'], 'config': config, 'response': None, 'score': None,
                              'spatial': None, 'temporal': None, 'failure': 'context:' + context['failure']}
                    append_jsonl(answer_path, failed)
                    answers[row['id'], config] = failed
                    continue
                if config.endswith('+verdict'):
                    verdict = selected_verdict(verdicts.get(row['id']), stamp=stamp)
                    if verdict is None:
                        failed = {'id': row['id'], 'type': row['type'], 'config': config, 'response': None, 'score': None,
                                  'spatial': None, 'temporal': None, 'failure': 'context:verdict'}
                        append_jsonl(answer_path, failed)
                        answers[row['id'], config] = failed
                        continue
                    row = {**row, 'verdict': verdict, 'verdict_version': VERDICT_VERSION}
                pending.add(executor.submit(generate_task, row, config, context['items'], generator))
            if len(pending) >= workers * 4:
                done, pending = wait(pending, return_when=FIRST_COMPLETED)
                collect(done)
        while pending:
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            collect(done)
    print(f'extra {phase} finished, 429: {gate.rate_limits}, concurrency: {gate.limit}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--workers', type=int, default=16)
    parser.add_argument('--limit', type=int)
    parser.add_argument('--phase', choices=('generate', 'judge'), default='generate')
    args = parser.parse_args()
    run(args.workers, args.phase, args.limit)
