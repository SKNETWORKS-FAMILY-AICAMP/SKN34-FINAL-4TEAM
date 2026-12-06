"""W10의 인물·사건 그래프와 순위 결합."""

from app.novelbrain.service import ppr, rrf

CONFIGS = ('w-bm25', 'w-vec', 'wiki', 'w-ppr')


def graph_inputs(events, characters, character, question, cutoff):
    names = list(dict.fromkeys([character, *(item['name'] for item in characters),
                                *(relation['character'] for event in events for relation in event['relations'])]))
    visible = [event for event in events if event['episode'] <= cutoff]
    nodes = [f'person:{name}' for name in names] + [f"event:{event['id']}" for event in visible]
    edges = list(dict.fromkeys((f"person:{relation['character']}", f"event:{event['id']}")
                               for event in visible for relation in event['relations']
                               if relation['fromEpisode'] <= cutoff))
    seed_names = {character} | {item['name'] for item in characters
                                if any(name and name in question for name in [item['name'], *item.get('aliases', [])])}
    return nodes, edges, {f'person:{name}': 1.0 for name in names if name in seed_names}


def graph_rank(events, candidates, characters, character, question, cutoff):
    nodes, edges, seeds = graph_inputs(events, characters, character, question, cutoff)
    scores = ppr(nodes, edges, seeds)
    return [event['id'] for event in sorted(candidates, key=lambda event: -scores.get(f"event:{event['id']}", 0))]


def ranks_for(bm25, vector, graph):
    return {'w-bm25': bm25[:6], 'w-vec': vector[:6],
            'wiki': [ref for ref, _ in rrf([bm25, vector])][:6],
            'w-ppr': [ref for ref, _ in rrf([bm25, vector, graph])][:6]}


def overlap_summary(pairs):
    if not pairs:
        return {'n': 0, 'mean_common': None, 'mean_jaccard': None, 'same': 0}
    sets = [(set(a), set(b)) for a, b in pairs]
    return {'n': len(sets), 'mean_common': sum(len(a & b) for a, b in sets) / len(sets),
            'mean_jaccard': sum(len(a & b) / len(a | b) if a | b else 1 for a, b in sets) / len(sets),
            'same': sum(a == b for a, b in sets)}


def score_failures(records):
    return sum(record is None or record.get('score') not in (0, 1) for record in records.values())


def compare_recommendation(counts, pairs, n):
    if any(counts[config]['n'] != n for config in CONFIGS):
        return {'best': None, 'recommended': None}
    best = max(CONFIGS, key=lambda config: counts[config]['correct'])
    for config in CONFIGS:
        if config == best:
            return {'best': best, 'recommended': config}
        pair = pairs.get((config, best))
        if not pair or pair['n'] != n:
            return {'best': best, 'recommended': None}
        if not (pair['down'] > pair['up'] and pair['p'] < 0.05):
            return {'best': best, 'recommended': config}
