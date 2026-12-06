"""goldv2에서 시점 또는 oracle 정답이 달라진 입력을 다시 평가한다."""
import argparse
import hashlib
import json
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path


V2 = Path(__file__).resolve().parents[1] / '.data/hp_search-500-goldv2'


def rerun_configs(old, new, gold_changed, configs):
    if old['cutoff'] != new['cutoff']:
        return tuple(configs)
    return ('oracle',) if gold_changed else ()


def reusable(record, config, verdict_version):
    return record is not None and (not config.endswith('+verdict') or record.get('verdict_version') == verdict_version)


def check_manifest(saved, current):
    if saved != current:
        raise ValueError('goldv2_input_hash_mismatch')


def input_manifest(data_dir, base_dir):
    from hs_data import WORLD_PATH

    files = {f'v2/{name}': V2 / name for name in ('questions-ko.jsonl', 'gold-strict.jsonl', 'gold.jsonl', 'gold-pooled.jsonl')}
    files.update({f'base/{name}': base_dir / name for name in ('questions-ko.jsonl', 'gold-strict.jsonl', 'gold.jsonl', 'gold-pooled.jsonl')})
    files |= {'world': WORLD_PATH,
              'a1_plan': Path(__file__).with_name('ha_plan.json'), 'base_contexts': data_dir / 'contexts.jsonl'}
    hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in files.items()}
    hashes['a1_source'] = json.loads(files['a1_plan'].read_text())['sources']['a1']
    return hashes


def ensure_manifest(data_dir, base_dir):
    path = data_dir / 'v2-input-manifest.json'
    current = input_manifest(data_dir, base_dir)
    if path.exists():
        check_manifest(json.loads(path.read_text()), current)
    elif any((data_dir / name).exists() for name in ('v2-answers.jsonl', 'v2-contexts.jsonl')):
        raise ValueError('goldv2_input_manifest_missing')
    else:
        path.write_text(json.dumps(current, indent=2) + '\n')


def load_variant():
    from ha_extend import load_a1

    plan = json.loads(Path(__file__).with_name('ha_plan.json').read_text())
    return load_a1(), plan['specs']


def gold_sets(path):
    from hs_prepare import read_jsonl
    tables = [{r['id']: r for r in read_jsonl(path / name)} for name in
              ('gold-strict.jsonl', 'gold.jsonl', 'gold-pooled.jsonl')]
    return {idx: tuple({ref for ref, relevant in table[idx]['judgments'].items() if relevant} for table in tables)
            for idx in tables[0]}


def run(workers, phase):
    from app.novelbrain.service import _bm25_score, bm25_rank
    from app.simulation.service import _docs
    from ha_extend import CONFIGS as EXTRA_CONFIGS, extra_items
    from ha_run import CONFIGS as BASE_CONFIGS, DATA_DIR, Gate, append_jsonl, candidate_items, generate_task, grade_task, load_inputs, make_clients, make_context
    from ha_special import CONFIGS as SPECIAL_CONFIGS, VERDICT, VERDICT_VERSION, oracle_known, oracle_unknown, participation_links, setup_verdict, verdict_from_hits
    from hs_prepare import OUT, read_jsonl
    from hs_run import active, candidate
    from run_timechara import TC

    configs = (*BASE_CONFIGS, *SPECIAL_CONFIGS, *EXTRA_CONFIGS)
    corpus, docs, rows, _, vectors, queries, stamp = load_inputs()
    ensure_manifest(DATA_DIR, OUT)
    new = {r['id']: r for r in read_jsonl(V2 / 'questions-ko.jsonl')}
    old_gold, new_gold = gold_sets(OUT), gold_sets(V2)
    if len(new) != len(rows) or any(r['id'] not in new or r['question'] != new[r['id']]['question'] for r in rows):
        raise ValueError('goldv2_questions_mismatch')
    original_contexts = {r['id']: r for r in read_jsonl(DATA_DIR / 'contexts.jsonl')}
    if any(r.get('stamp') != stamp for r in original_contexts.values()):
        raise ValueError('base_context_stale')
    answer_path, context_path = DATA_DIR / 'v2-answers.jsonl', DATA_DIR / 'v2-contexts.jsonl'
    answers = {(r['id'], r['config']): r for r in read_jsonl(answer_path)} if answer_path.exists() else {}
    contexts = {(r['id'], r['config']): r for r in read_jsonl(context_path)} if context_path.exists() else {}
    module, specs = load_variant()
    if phase == 'generate':
        index, by_ref, events = setup_verdict(corpus, docs)
    template = (TC / 'data/spatiotemporal_consistency_evaluation_prompt.txt').read_text()
    gate = Gate(workers)
    generator, judge = make_clients(gate)
    repeated, _ = make_clients(gate, 'answers-aa-repeat')
    pending = set()
    total = 0

    def collect(done):
        nonlocal total
        for future in done:
            record = future.result()
            append_jsonl(answer_path, record)
            answers[record['id'], record['config']] = record
            total += 1
            if total % 25 == 0:
                print(f'goldv2 {phase}: {total}, 429: {gate.rate_limits}', flush=True)

    with ThreadPoolExecutor(max_workers=workers) as executor:
        for number, old in sorted(enumerate(rows), key=lambda item: (new[item[1]['id']]['cutoff'], item[1]['id'])):
            idx = old['id']
            target = rerun_configs(old, new[idx], old_gold[idx] != new_gold[idx], configs)
            if not target:
                continue
            row = {**old, **{key: new[idx][key] for key in ('cutoff', 'event')}}
            snap, indices = active(corpus, docs, row['cutoff'])
            actor, versions = corpus.key_to_id[row['character_key']], corpus.versions_at(row['cutoff'])
            card = next(card for card in snap.cards if card.id == actor)
            own, _ = _docs(card, row['cutoff'])
            row['own_items'] = [{'ref': item['ref'], 'text': item['label'] + ': ' + item['text']} for item in own]
            changed = old['cutoff'] != row['cutoff']
            if phase == 'generate':
                try:
                    base = make_context(row, corpus, docs, vectors @ queries[number], None) if changed else original_contexts[idx]['items']
                except Exception:
                    base = {}
                try:
                    top = [by_ref[ref] for ref, _ in _bm25_score(index, row['question'])[:3]]
                    verdict = verdict_from_hits(top, events, actor, row['cutoff'], participation_links(snap, events))
                except Exception:
                    verdict = None
                derived = {}
            for config in target:
                prior = answers.get((idx, config))
                if phase == 'judge':
                    if prior and prior['response'] is not None and not reusable(prior, config, VERDICT_VERSION):
                        raise ValueError('stale_verdict_answer')
                    if prior and prior['response'] is not None and prior['score'] is None and prior['failure'] is None:
                        pending.add(executor.submit(grade_task, row, prior, judge, template))
                    continue
                if reusable(prior, config, VERDICT_VERSION):
                    continue
                context = contexts.get((idx, config))
                if config.endswith('+verdict') and context and context.get('verdict_version') != VERDICT_VERSION:
                    context = None
                if context is None:
                    try:
                        key = config.removesuffix('+guard').removesuffix('+verdict')
                        if config in ('none', 'none_empty', 'none_english'):
                            items = []
                        elif config in ('current', 'current+repeat'):
                            items = base['current']
                        elif key == 'link_bm25' or config == 'link_bm25+verdict':
                            items = base['link_bm25']
                        elif config == 'link_bm25_nofilter':
                            _, _, selected = candidate(row['question'], snap, docs, indices, actor, row['cutoff'], False, versions)
                            items = candidate_items([ref for ref, _ in bm25_rank(row['question'], selected)], selected)
                        elif config == 'oracle':
                            strict, broad, pooled = new_gold[idx]
                            items = (oracle_unknown(base['link_bm25'], strict | broad | pooled)
                                     if row['type'] in ('future', 'past-absence') else
                                     oracle_known(row, snap, docs, indices, actor, strict))
                        elif key in specs:
                            if key not in derived:
                                derived[key] = extra_items(module, row['question'], snap, docs, indices, actor, row['cutoff'], versions, specs[key])
                            items = derived[key]
                        else:
                            raise ValueError('unknown_config')
                        context = {'id': idx, 'config': config, 'stamp': stamp, 'items': items, 'failure': None}
                        if config.endswith('+verdict'):
                            if verdict is None:
                                raise ValueError('verdict_unavailable')
                            context['verdict'] = verdict
                            context['verdict_version'] = VERDICT_VERSION
                    except Exception as error:
                        context = {'id': idx, 'config': config, 'stamp': stamp, 'items': [], 'failure': type(error).__name__}
                    contexts[idx, config] = context
                    append_jsonl(context_path, context)
                if context['failure']:
                    record = {'id': idx, 'type': row['type'], 'config': config, 'response': None, 'score': None,
                              'spatial': None, 'temporal': None, 'failure': 'context:' + context['failure']}
                    append_jsonl(answer_path, record)
                    answers[idx, config] = record
                    continue
                local = ({**row, 'verdict': VERDICT[context['verdict']], 'verdict_version': VERDICT_VERSION}
                         if config.endswith('+verdict') else row)
                pending.add(executor.submit(generate_task, local, config, context['items'],
                                            repeated if config == 'current+repeat' else generator))
            if len(pending) >= workers * 4:
                done, pending = wait(pending, return_when=FIRST_COMPLETED)
                collect(done)
        while pending:
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            collect(done)
    print(f'goldv2 {phase} complete: {total}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--workers', type=int, default=16)
    parser.add_argument('--phase', choices=('generate', 'judge'), default='generate')
    args = parser.parse_args()
    run(args.workers, args.phase)
