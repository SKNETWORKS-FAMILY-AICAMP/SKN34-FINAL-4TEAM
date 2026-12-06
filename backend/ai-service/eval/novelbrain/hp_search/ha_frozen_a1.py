"""A1의 고정 평가 함수만 보존한다. 원본 SHA-256은 ha_plan.json에 있다."""
import math
from collections import Counter

from app.novelbrain.models import RecallItem
from app.novelbrain.service import filter_for_character, rrf
from hs_core import versioned_ref
from hs_run import bare_ref, document_ref


def _lex_tokens(text, mode):
    from app.novelbrain.service import _RUN, _fold, tokenize
    if mode == 'default':
        return tokenize(text)
    words = _RUN.findall(_fold(text))
    if mode == 'word':
        return words
    if mode == 'stem':
        # ponytail: 조사 목록만 다룬다. 형태소 분석이 필요할 때 교체한다.
        suffixes = ('으로부터', '에게서', '에서는', '으로는', '에서', '으로', '에게', '한테', '까지', '부터', '께서',
                    '은', '는', '이', '가', '을', '를', '의', '에', '로', '와', '과', '도', '만')
        stems = [word[:-len(suffix)] for word in words if '가' <= word[0] <= '힣'
                 for suffix in [next((s for s in suffixes if word.endswith(s) and len(word) - len(s) >= 2), '')] if suffix]
        return tokenize(text) + stems
    if mode == 'trigram':
        return words + [word[i:i + 3] for word in words if '가' <= word[0] <= '힣' and len(word) > 3
                        for i in range(len(word) - 2)]
    raise ValueError(f'unknown tokenizer: {mode}')


def _lex_index(docs, mode):
    counts = [(ref, Counter(_lex_tokens(text, mode))) for ref, text in docs]
    lengths = [sum(count.values()) for _, count in counts]
    df = Counter(token for _, count in counts for token in count)
    return counts, lengths, df, sum(lengths) / len(lengths) if lengths else 0


def lexical_rank(query, docs, *, tokenizer='default', k1=1.5, b=.75, index=None):
    """운영 BM25와 같은 점수에 평가용 토큰화·파라미터를 적용한다."""
    counts, lengths, df, average = index if index is not None else _lex_index(docs, tokenizer)
    terms, n = set(_lex_tokens(query, tokenizer)), len(counts)
    if not terms or not average:
        return []
    scores = []
    for (ref, tf), length in zip(counts, lengths, strict=True):
        score = sum(math.log(1 + (n - df[t] + .5) / (df[t] + .5)) * tf[t] * (k1 + 1)
                    / (tf[t] + k1 * (1 - b + b * length / average)) for t in terms if t in tf)
        if score > 0:
            scores.append((ref, score))
    return sorted(scores, key=lambda pair: -pair[1])


def prepare_character(snap, docs, indices, actor, episode, versions, *, scope='one_hop', filter_mode='strict', aliases=(),
                      include_aliases=False, alias_titles=None):
    """범위와 필터를 한 번 만들고 같은 문항의 순위 실험에 재사용한다."""
    from hs_core import one_hop
    from hs_gold import GENERIC_ALIASES
    from app.novelbrain.service import _fold, _mention_pattern

    if scope not in ('one_hop', 'event_edges', 'two_hop_events', 'manuscript', 'manuscript_memory', 'memory_10', 'future_probe', 'private_probe'):
        raise ValueError(f'unknown candidate scope: {scope}')
    if filter_mode not in ('strict', 'aliases', 'event_relations', 'none', 'future_off', 'private_off', 'witness_off'):
        raise ValueError(f'unknown filter: {filter_mode}')
    cards, relations = one_hop(snap, {actor})
    by_id = {card.id: card for card in snap.cards}
    event_ids = {card.id for card in snap.cards if card.cardType == 'event'}
    direct_events = {end for relation in snap.relations if relation.polarity == 'asserted'
                     and relation.label in ('참여', '목격') and actor in (relation.source, relation.target)
                     for end in (relation.source, relation.target) if end in event_ids}
    if scope == 'event_edges':
        relations |= {r.id for r in snap.relations if r.polarity == 'asserted'
                      and (r.source in direct_events or r.target in direct_events)}
    if scope == 'two_hop_events':
        cards |= {end for r in snap.relations if r.polarity == 'asserted' and (r.source in cards or r.target in cards)
                  for end in (r.source, r.target) if end in event_ids}
    selected, details = [], {}
    for i in indices:
        doc = docs[i]
        ref = doc['ref']
        is_future_memory = (scope == 'future_probe' and doc['kind'] == 'card'
                            and ref.startswith(f'card:{actor}#ep') and doc['episode'] > episode)
        if doc['episode'] > episode and not is_future_memory:
            continue
        if doc['kind'] == 'relation' and ref[9:] in relations:
            selected.append((document_ref(doc), doc['text']))
        elif doc['kind'] == 'card':
            card_id, _, part = ref[5:].partition('#')
            if card_id in cards and (card_id == actor or part in ('', 'identity') or scope == 'private_probe'):
                if scope == 'memory_10' and card_id == actor and part.startswith('ep') and int(part[2:]) < max(0, episode - 10):
                    continue
                selected.append((ref, doc['text']))
        elif doc['kind'] == 'manuscript' and (scope == 'manuscript' or
              (scope == 'manuscript_memory' and doc['episode'] in by_id[actor].episodes)):
            selected.append((ref, doc['text']))
        else:
            continue
        details[document_ref(doc)] = doc
    items = [RecallItem(ref=bare_ref(ref), source='bm25', text=text, rank=i + 1, score=1)
             for i, (ref, text) in enumerate(selected)]
    kept, _ = filter_for_character(items, snap, actor, episode)
    allowed = {versioned_ref(item.ref, versions) for item in kept}
    if filter_mode == 'none':
        allowed = {ref for ref, _ in selected}
    elif filter_mode == 'future_off':
        allowed.update(ref for ref, _ in selected if ref.startswith(f'card:{actor}#ep'))
    elif filter_mode == 'private_off':
        allowed.update(ref for ref, _ in selected if ref.startswith('card:') and ref[5:].split('#', 1)[0] != actor
                       and '#' in ref and ref.split('#', 1)[1] not in ('', 'identity'))
    elif filter_mode == 'witness_off':
        allowed.update(ref for ref, _ in selected if ref.startswith('manuscript:'))
    elif filter_mode == 'aliases':
        patterns = [_mention_pattern(_fold(alias.strip())) for alias in aliases if isinstance(alias, str)
                    and len(''.join(alias.split())) > 2 and _fold(alias.strip()) not in GENERIC_ALIASES]
        allowed.update(ref for ref, text in selected if ref.startswith('manuscript:')
                       and any(pattern.search(_fold(text)) for pattern in patterns))
    elif filter_mode == 'event_relations':
        allowed.update(versioned_ref(f'relation:{r.id}', versions) for r in snap.relations
                       if r.polarity == 'asserted' and (r.source in direct_events or r.target in direct_events)
                       and r.source in by_id and r.target in by_id
                       and all(by_id[end].revealFromEpisode is None or by_id[end].revealFromEpisode <= episode
                               for end in (r.source, r.target)))
        allowed &= {ref for ref, _ in selected}
    titles = []
    relation_by_id = {r.id: r for r in snap.relations}
    for ref, _ in selected:
        if ref.startswith('card:'):
            title = by_id[ref[5:].split('#', 1)[0]].title
        elif ref.startswith('relation:'):
            relation = relation_by_id[bare_ref(ref)[9:]]
            title = f'{by_id[relation.source].title} {relation.label} {by_id[relation.target].title}'
        else:
            title = ''
        titles.append((ref, title))
    if include_aliases:
        alias_titles = alias_titles or {}
        def names_for(card_id):
            return ' '.join(alias for alias in alias_titles.get(card_id, ()) if isinstance(alias, str)
                            and len(''.join(alias.split())) > 2 and _fold(alias.strip()) not in GENERIC_ALIASES)
        for i, (ref, text) in enumerate(selected):
            if ref.startswith('card:'):
                names = names_for(ref[5:].split('#', 1)[0])
            elif ref.startswith('relation:'):
                relation = relation_by_id[bare_ref(ref)[9:]]
                names = ' '.join(names_for(end) for end in (relation.source, relation.target))
            else:
                names = ''
            selected[i] = (ref, f'{text} {names}')
    return {'selected': selected, 'allowed': allowed, 'details': details, 'titles': titles,
            'events': event_ids, 'relations': relation_by_id, 'indices': {}}


def character_variant(query, snap, docs, indices, actor, episode, versions, *, scope='one_hop', filter_mode='strict',
                      aliases=(), tokenizer='default', k1=1.5, b=.75, query_mode='question', title_weight=0,
                      recency=0, event_boost=0, rrf_token=None, include_aliases=False, alias_titles=None, k=10, prepared=None):
    """벡터 없이 후보·BM25·필터를 조립하며 정답과 모델 호출은 사용하지 않는다."""
    from app.novelbrain.service import _fold, _mention_pattern
    prepared = prepared if prepared is not None else prepare_character(snap, docs, indices, actor, episode, versions,
                                                                        scope=scope, filter_mode=filter_mode, aliases=aliases,
                                                                        include_aliases=include_aliases, alias_titles=alias_titles)
    selected, cache = prepared['selected'], prepared['indices']
    if query_mode == 'actor':
        query = f'{query} {next(card.title for card in snap.cards if card.id == actor)}'
    elif query_mode not in ('question', 'names'):
        raise ValueError(f'unknown query mode: {query_mode}')

    def rank(mode):
        if mode not in cache:
            cache[mode] = _lex_index(selected, mode)
        return lexical_rank(query, selected, tokenizer=mode, k1=k1, b=b, index=cache[mode])

    ranked = rank(tokenizer)
    scores = dict(ranked)
    if event_boost:
        event_scores = {ref[5:]: score for ref, score in ranked if ref.startswith('card:') and ref[5:] in prepared['events']}
        for ref, _ in selected:
            if ref.startswith('relation:'):
                relation = prepared['relations'][bare_ref(ref)[9:]]
                boost = sum(event_scores.get(end, 0) for end in (relation.source, relation.target))
                if boost:
                    scores[ref] = scores.get(ref, 0) + event_boost * boost
    if query_mode == 'names':
        names = ' '.join(card.title for card in snap.cards if len(card.title.strip()) > 1
                         and _mention_pattern(_fold(card.title.strip())).search(_fold(query)))
        if names:
            for ref, score in lexical_rank(names, selected, tokenizer=tokenizer, k1=k1, b=b, index=cache[tokenizer]):
                scores[ref] = scores.get(ref, 0) + score
    if title_weight:
        key = 'titles:' + tokenizer
        if key not in cache:
            cache[key] = _lex_index(prepared['titles'], tokenizer)
        for ref, score in lexical_rank(query, prepared['titles'], tokenizer=tokenizer, k1=k1, b=b, index=cache[key]):
            scores[ref] = scores.get(ref, 0) + title_weight * score
    if recency:
        for ref in scores:
            doc = prepared['details'][ref]
            is_event = ref.startswith('card:') and ref[5:].split('#', 1)[0] in prepared['events']
            if ref.startswith('relation:'):
                relation = prepared['relations'][bare_ref(ref)[9:]]
                is_event = relation.source in prepared['events'] or relation.target in prepared['events']
            if is_event:
                event_episode = doc['version'] if doc['kind'] == 'relation' else doc['episode']
                scores[ref] *= 1 + recency / (1 + max(0, episode - event_episode) / 10)
    ranked = sorted(scores, key=lambda ref: -scores[ref])
    if rrf_token:
        ranked = [ref for ref, _ in rrf([ranked, [ref for ref, _ in rank(rrf_token)]])]
    allowed_rank = [ref for ref in ranked if ref in prepared['allowed']]
    return {'ranking': allowed_rank[:k],
            'ranking_external': [ref for ref in allowed_rank if not ref.startswith(f'card:{actor}#')][:k],
            'candidates': {ref for ref, _ in selected}, 'allowed': set(prepared['allowed'])}
