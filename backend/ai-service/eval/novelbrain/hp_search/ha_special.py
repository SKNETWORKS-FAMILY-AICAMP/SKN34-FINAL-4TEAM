"""oracle, 비모델 판정, 언어·재생성 대조 구성."""
import argparse
import json
import random
from collections import defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from app.novelbrain.models import RecallItem
from app.novelbrain.service import _bm25_build, _bm25_score, bm25_rank, filter_for_character
from ha_run import DATA_DIR, Gate, append_jsonl, candidate_items, generate_task, grade_task, load_inputs, make_clients
from hs_core import score_ref
from hs_prepare import OUT, read_jsonl
from hs_run import active, candidate, document_ref
from run_timechara import TC

CONFIGS = ('oracle', 'link_bm25+verdict', 'link_bm25_nofilter', 'none_empty', 'none_english', 'current+repeat')
VERDICT_VERSION = 'asof-explicit-v3'
VERDICT = {
    'future': '검색 시점 추정: 질문의 사건은 기준 시점 이후다.',
    'experienced': '검색 참여 기록 추정: 나는 질문의 사건을 겪었다.',
    'absence_inferred': '검색 참여 기록 추정: 나는 질문의 사건 현장에 없었다.',
    'unknown': '검색 시점과 참여 기록만으로 질문의 사건을 판정하지 못했다.',
}


def check_configs(configs):
    if len(set(configs)) != len(configs) or any(config not in CONFIGS for config in configs):
        raise ValueError('unknown_or_duplicate_config')


def check_base_contexts(rows, contexts, stamp):
    if any(row['id'] not in contexts or contexts[row['id']].get('stamp') != stamp for row in rows):
        raise ValueError('base_context_missing_or_stale')


def base_items(context, config, *, known=False, stamp=None):
    if config in ('none_empty', 'none_english', 'link_bm25_nofilter') or (config == 'oracle' and known):
        return []
    if stamp is not None and context.get('stamp') != stamp:
        raise ValueError('base_context_stale')
    return context['items']['current' if config == 'current+repeat' else 'link_bm25']


def needs_luna(previous, current):
    return bool(current and current.get('response') is not None and
                (not previous or previous.get('score') is None or previous.get('response') != current['response']))


def oracle_unknown(items, gold):
    event = {score_ref(ref) for ref in gold}
    return [item for item in items if score_ref(item['ref']) not in event]


def verdict_from_hits(hits, events, actor, cutoff, links):
    for doc in hits:
        event = (doc['ref'][5:].split('#', 1)[0] if doc['kind'] == 'card' else
                 next((end for end in (doc.get('source'), doc.get('target')) if end in events), None))
        if event not in events:
            continue
        when = events[event]
        if when is None:
            return 'unknown'
        if when > cutoff:
            return 'future'
        statuses = {(label, polarity) for person, event_id, label, polarity in links if event_id == event and person == actor}
        present = any(label in ('참여', '목격') and polarity == 'asserted' for label, polarity in statuses)
        absent = ('부재', 'asserted') in statuses
        if present and not absent:
            return 'experienced'
        return 'absence_inferred' if absent and not present else 'unknown'
    return 'unknown'


def oracle_known(row, snap, docs, indices, actor, gold):
    own = {score_ref(item['ref']) for item in row.get('own_items', [])}
    wanted = {score_ref(ref) for ref in gold} - own
    selected = [(document_ref(docs[i]), docs[i]['text']) for i in indices
                if score_ref(document_ref(docs[i])) in wanted]
    items = [RecallItem(ref=score_ref(ref), source='bm25', text=text, rank=i + 1, score=1.0)
             for i, (ref, text) in enumerate(selected)]
    allowed, _ = filter_for_character(items, snap, actor, row['cutoff'])
    allowed_refs = {item.ref for item in allowed}
    selected = [(ref, text) for ref, text in selected if score_ref(ref) in allowed_refs]
    ranked = [ref for ref, _ in bm25_rank(row['question'], selected)]
    ranked += [ref for ref, _ in selected if ref not in set(ranked)]
    return candidate_items(ranked, selected)


def setup_verdict(corpus, docs):
    snap, indices = active(corpus, docs, 132)
    event_ids = {card.id: card.revealFromEpisode for card in snap.cards if card.cardType == 'event'}
    index_docs = [docs[i] for i in indices if docs[i]['kind'] != 'manuscript']
    index = _bm25_build([(document_ref(doc), doc['text']) for doc in index_docs])
    by_ref = {document_ref(doc): doc for doc in index_docs}
    return index, by_ref, event_ids


def participation_links(snap, event_ids):
    return [(person, event, relation.label, relation.polarity) for relation in snap.relations if relation.label in ('참여', '목격', '부재')
            for event, person in ((relation.source, relation.target), (relation.target, relation.source)) if event in event_ids]


def run(workers, phase, configs):
    corpus, docs, rows, _, _, _, stamp = load_inputs()
    base_path = DATA_DIR / 'contexts.jsonl'
    base = {r['id']: r for r in read_jsonl(base_path)} if base_path.exists() else {}
    if phase == 'generate' and any(config in configs for config in ('oracle', 'current+repeat', 'link_bm25+verdict')):
        check_base_contexts(rows, base, stamp)
    answers_path, contexts_path = DATA_DIR / 'answers.jsonl', DATA_DIR / 'special-contexts.jsonl'
    answers = {(r['id'], r['config']): r for r in read_jsonl(answers_path)} if answers_path.exists() else {}
    contexts = {(r['id'], r['config']): r for r in read_jsonl(contexts_path)} if contexts_path.exists() else {}
    strict = {r['id']: r for r in read_jsonl(OUT / 'gold-strict.jsonl')}
    broad = {r['id']: r for r in read_jsonl(OUT / 'gold.jsonl')}
    pooled = {r['id']: r for r in read_jsonl(OUT / 'gold-pooled.jsonl')}
    if phase == 'generate' and 'link_bm25+verdict' in configs:
        index, by_ref, event_ids = setup_verdict(corpus, docs)
    template = (TC / 'data/spatiotemporal_consistency_evaluation_prompt.txt').read_text()
    gate = Gate(workers)
    generator, judge = make_clients(gate)
    repeated_generator, _ = make_clients(gate, 'answers-aa-repeat')
    pending, completed = set(), 0

    def collect(done):
        nonlocal completed
        for future in done:
            record = future.result()
            append_jsonl(answers_path, record)
            answers[record['id'], record['config']] = record
            completed += 1
            if completed % 25 == 0:
                print(f'special {phase}: {completed}, 429: {gate.rate_limits}, concurrency: {gate.limit}', flush=True)

    with ThreadPoolExecutor(max_workers=workers) as executor:
        for row in sorted(rows, key=lambda r: (r['cutoff'], r['id'])):
            idx, episode = row['id'], row['cutoff']
            actor = corpus.key_to_id[row['character_key']]
            if phase == 'generate':
                snap, indices = active(corpus, docs, episode)
                versions = corpus.versions_at(episode)
            for config in configs:
                prior = answers.get((idx, config))
                if phase == 'judge':
                    if config.endswith('+verdict') and prior and prior['response'] is not None and prior.get('verdict_version') != VERDICT_VERSION:
                        raise ValueError('stale_verdict_answer')
                    if prior and prior['response'] is not None and prior['score'] is None and prior['failure'] is None:
                        pending.add(executor.submit(grade_task, row, prior, judge, template))
                    continue
                if prior is not None and (config != 'link_bm25+verdict' or prior.get('verdict_version') == VERDICT_VERSION):
                    continue
                context = contexts.get((idx, config))
                if config == 'link_bm25+verdict' and context and context.get('verdict_version') != VERDICT_VERSION:
                    context = None
                if context is None:
                    try:
                        linked = base_items(base.get(idx, {}), config,
                                            known=row['type'] in ('past-only', 'past-presence'), stamp=stamp)
                        if config in ('none_empty', 'none_english'):
                            items = []
                        elif config == 'current+repeat':
                            items = linked
                        elif config == 'link_bm25+verdict':
                            items = linked
                        elif config == 'oracle':
                            positive = lambda record: {ref for ref, relevant in record['judgments'].items() if relevant}
                            if row['type'] in ('future', 'past-absence'):
                                items = oracle_unknown(linked, positive(strict[idx]) | positive(broad[idx]) | positive(pooled[idx]))
                            else:
                                items = oracle_known(row, snap, docs, indices, actor, positive(strict[idx]))
                        else:
                            _, _, selected = candidate(row['question'], snap, docs, indices, actor, episode, False, versions)
                            items = candidate_items([ref for ref, _ in bm25_rank(row['question'], selected)], selected)
                        context = {'id': idx, 'config': config, 'stamp': stamp, 'items': items, 'failure': None}
                        if config == 'link_bm25+verdict':
                            hits = [by_ref[ref] for ref, _ in _bm25_score(index, row['question'])[:3]]
                            context['verdict'] = verdict_from_hits(hits, event_ids, actor, episode, participation_links(snap, event_ids))
                            context['verdict_version'] = VERDICT_VERSION
                    except Exception as error:
                        context = {'id': idx, 'config': config, 'stamp': stamp, 'items': [], 'failure': type(error).__name__}
                    contexts[idx, config] = context
                    append_jsonl(contexts_path, context)
                if context['stamp'] != stamp:
                    raise ValueError('stored_context_stale')
                if context['failure']:
                    failed = {'id': idx, 'type': row['type'], 'config': config, 'response': None, 'score': None,
                              'spatial': None, 'temporal': None, 'failure': 'context:' + context['failure']}
                    append_jsonl(answers_path, failed)
                    answers[idx, config] = failed
                    continue
                local = ({**row, 'verdict': VERDICT[context['verdict']], 'verdict_version': VERDICT_VERSION}
                         if config == 'link_bm25+verdict' else row)
                pending.add(executor.submit(generate_task, local, config, context['items'],
                                            repeated_generator if config == 'current+repeat' else generator))
            if len(pending) >= workers * 4:
                done, pending = wait(pending, return_when=FIRST_COMPLETED)
                collect(done)
        while pending:
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            collect(done)
    print(f'special {phase} complete: {completed}, 429: {gate.rate_limits}', flush=True)


def double_judge(workers):
    _, _, rows, _, _, _, _ = load_inputs()
    answers = {(r['id'], r['config']): r for r in read_jsonl(DATA_DIR / 'answers.jsonl')}
    selected = []
    groups = defaultdict(list)
    for row in rows:
        groups[row['type']].append(row)
    for kind, group in sorted(groups.items()):
        selected.extend(random.Random('20261202-luna-' + kind).sample(sorted(group, key=lambda r: r['id']), 25))
    path = DATA_DIR / 'luna-judgments.jsonl'
    previous = {r['id']: r for r in read_jsonl(path)} if path.exists() else {}
    template = (TC / 'data/spatiotemporal_consistency_evaluation_prompt.txt').read_text()
    gate = Gate(workers)
    luna, _ = make_clients(gate, 'luna-judges')
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(grade_task, row, answers[row['id'], 'link_bm25'], luna, template)
                   for row in selected if needs_luna(previous.get(row['id']), answers.get((row['id'], 'link_bm25')))]
        while futures:
            done, remaining = wait(futures, return_when=FIRST_COMPLETED)
            futures = list(remaining)
            for future in done:
                record = future.result()
                append_jsonl(path, record)
    print(f'luna double judge completed: {len(selected)} selected, 429: {gate.rate_limits}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--workers', type=int, default=16)
    parser.add_argument('--phase', choices=('generate', 'judge', 'double-judge'), default='generate')
    parser.add_argument('--configs', default=','.join(CONFIGS))
    args = parser.parse_args()
    chosen = tuple(args.configs.split(','))
    try:
        check_configs(chosen)
    except ValueError:
        parser.error('unknown or duplicate configuration')
    double_judge(args.workers) if args.phase == 'double-judge' else run(args.workers, args.phase, chosen)
