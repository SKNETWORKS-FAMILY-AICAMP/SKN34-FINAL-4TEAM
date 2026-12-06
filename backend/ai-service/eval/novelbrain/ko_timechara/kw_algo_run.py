"""W10: 기존 wiki 세계관에서 검색 순위와 답변을 비교한다."""

import hashlib
import json
from pathlib import Path

import kq_run as audit
import kt_run
import kv_analyze
import kw_study
from app.novelbrain.service import bm25_rank
from embed import MAX_CHARS, knn
from ko_prepare import generation_key, quotes_of, read
from kt_common import KT
from kw_algo import CONFIGS, graph_rank, ranks_for, score_failures
from kw_study import WIKI, complete_world, events_by_work, selected_rows
from kw_wiki import candidate_events, evidence_match, select_works, world_fingerprint

ALGO = WIKI / 'algo'
PROGRESS = Path('/Users/yunseongho/.hermes/cache/scratch/nb-ko/w10-progress.log')
NEW = ('w-bm25', 'w-vec', 'w-ppr')


def progress(stage, done, total, failed):
    if stage == 'evaluate' and (ALGO / 'rows.json').exists():
        failed = score_failures(read(ALGO / 'rows.json'))
    with PROGRESS.open('a', encoding='utf-8') as file:
        file.write(f'{stage} {done}/{total} {failed}\n')


def cached_vectors(path, texts, kind):
    import numpy as np

    expected = hashlib.sha256(json.dumps([kind, MAX_CHARS, texts], ensure_ascii=False).encode()).hexdigest()
    if not path.exists() or not path.with_name(path.name + '.sha256').exists() or path.with_name(path.name + '.sha256').read_text() != expected:
        raise ValueError('W9 embedding cache is absent or does not match the input')
    return np.load(path)


def characters_of(wid):
    world = read(KT / 'works' / wid / 'world.json')
    cards = {card['id']: card for card in world['cards'] if card.get('cardType') == 'character'}
    output = []
    for cid, card in cards.items():
        names = [name for name, value in world['character_id'].items() if value == cid]
        if names:
            output.append({'name': card['title'], 'aliases': sorted(set(names + world.get('aliases', {}).get(cid, [])) - {card['title']})})
    return output


def prepare():
    world = complete_world()
    if (WIKI / 'contexts-world.sha256').read_text() != world_fingerprint(world):
        raise ValueError('W9 contexts do not match the current world')
    events = events_by_work(world)
    rows = selected_rows()
    original, answers = read(WIKI / 'contexts.json'), read(WIKI / 'rows.json')
    output = {}
    for wid in select_works():
        mine = [row for row in rows if row['work'] == wid]
        cards, characters = events[wid], characters_of(wid)
        texts = [f"{card['title']} {card['body']}" for card in cards]
        vectors = cached_vectors(WIKI / f'{wid}-events.npy', texts, 'passage')
        queries = cached_vectors(WIKI / f'{wid}-queries.npy', [row['question'] for row in mine], 'query')
        indices = {card['id']: i for i, card in enumerate(cards)}
        for row, query in zip(mine, queries, strict=True):
            candidates = candidate_events(cards, row['character'], row['cutoff'])
            ids = [card['id'] for card in candidates]
            bm25 = [ref for ref, _ in bm25_rank(row['question'], [(ref, texts[indices[ref]]) for ref in ids])]
            vector = [ids[i] for i in knn(vectors[[indices[ref] for ref in ids]], query, len(ids))] if ids else []
            graph = graph_rank(cards, candidates, characters, row['character'], row['question'], row['cutoff'])
            ranks = ranks_for(bm25, vector, graph)
            lookup = {card['id']: card for card in candidates}
            contexts, evidence = {}, {}
            for config in CONFIGS:
                selected = [lookup[key] for key in ranks[config]]
                items = []
                for card in selected:
                    relation = next(rel for rel in card['relations'] if rel['character'] == row['character']
                                    and rel['fromEpisode'] <= row['cutoff'])
                    items.append({'ref': f"wiki:{card['id']}", 'text': f"사건: {card['body']}\n인물 시각: {relation['view']}"})
                contexts[config] = {'items': items, 'future': False, 'foreign': False, 'unseen': False}
                evidence[config] = any(evidence_match(card, row['event_episode'], quotes_of(row)) for card in selected)
            old = original[row['id']]
            if ranks['wiki'] != old['events'] or contexts['wiki'] != old['wiki']:
                raise ValueError(f"W9 wiki context mismatch: {row['id']}")
            old_record = answers[f"{row['id']}:wiki"]
            if old_record.get('input_hash') != generation_key(row, contexts['wiki']) or old_record.get('score') not in (0, 1):
                raise ValueError(f"W9 wiki answer mismatch: {row['id']}")
            output[row['id']] = {'contexts': contexts, 'events': ranks, 'evidence': evidence}
        progress('prepare', len(output), len(rows), 0)
    audit.QUALITY = ALGO
    audit.write_json(ALGO / 'contexts.json', output)
    (ALGO / 'contexts-world.sha256').write_text(world_fingerprint(world), encoding='utf-8')
    print(f'prepared {len(output)}; W9 wiki matches {len(output)}', flush=True)


class Gateway(kv_analyze.Gateway):
    def __init__(self, qid):
        super().__init__(qid)
        self.reused_w9 = 0

    def ask(self, kind, instructions, text, *, max_output_tokens):
        model, effort = ('gpt-6.1-terra', 'low') if kind == 'gen' else ('gpt-6.2-sol', None)
        request = [f'v2-{kind}', self.qid, model, effort, instructions, text, max_output_tokens]
        digest = hashlib.sha256(json.dumps(request, ensure_ascii=False).encode()).hexdigest()
        path = WIKI / 'cache' / f'{digest}.json'
        if path.exists():
            self.reused_w9 += 1
            return read(path)['result']
        return super().ask(kind, instructions, text, max_output_tokens=max_output_tokens)


def evaluate():
    import sim_via

    ALGO.mkdir(parents=True, exist_ok=True)
    audit.QUALITY = ALGO
    sim_via.WAITS = ()
    original = sim_via.client
    sim_via.client = lambda model, **kwargs: original(model, **{**kwargs, 'timeout': 300, 'max_retries': 0})
    if (ALGO / 'contexts-world.sha256').read_text() != world_fingerprint(complete_world()):
        raise ValueError('W10 contexts do not match the current world')
    rows, stored = selected_rows(), read(ALGO / 'contexts.json')
    contexts = {row['idx']: {config: stored[row['id']]['contexts'][config] for config in NEW} for row in rows}
    worker = kt_run.make_work(contexts, kt_run.load_templates(), {})
    tasks = [(f"{row['id']}:{config}", row, config) for row in rows for config in NEW]
    path = ALGO / 'rows.json'
    saved = read(path) if path.exists() else {}
    for key, row, config in tasks:
        if key in saved and saved[key] and saved[key].get('input_hash') != generation_key(row, contexts[row['idx']][config]):
            del saved[key]
    audit.write_json(path, saved)

    def one(task):
        key, row, config = task
        gateway = Gateway(row['id'])
        try:
            result = worker((row, config), gateway)
        except Exception as error:
            result = {'id': row['id'], 'config': config, 'score': None, 'response': None,
                      'spatial': None, 'temporal': None, 'error_type': type(error).__name__}
        return result | {'input_hash': generation_key(row, contexts[row['idx']][config]),
                         'gen_model': 'gpt-6.1-terra@low', 'judge_model': 'gpt-6.2-sol',
                         'gen_via': 'ocx', 'judge_via': 'ocx', 'reused_w9_calls': gateway.reused_w9}

    kw_study.progress = progress
    kw_study.run_tasks(tasks, path, one, 'evaluate')


if __name__ == '__main__':
    import sys
    {'prepare': prepare, 'evaluate': evaluate}[sys.argv[1]]()
