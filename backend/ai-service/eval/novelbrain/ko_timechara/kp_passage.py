"""정답표를 받지 않는 사건 카드 기반 원문 선택과 현장 게이트."""

import re

from app.novelbrain.service import bm25_rank
from ko_diagnose import normalize

QUOTED = re.compile(r'"([^"\n]+)"|“([^”\n]+)”|‘([^’\n]+)’|「([^」\n]+)」|『([^』\n]+)』|\'([^\'\n]+)\'')


def select_passages(question, character, cutoff, items, episodes, world):
    cards = {card['id']: card for card in world['cards']}
    selected, seen, events = [], set(), 0
    existing = [normalize(item['text']) for item in items]
    for item in items:
        kind, _, cid = item['ref'].partition(':')
        card = cards.get(cid) if kind == 'card' else None
        if not card or card.get('cardType') != 'event':
            continue
        number = card.get('revealFromEpisode')
        if not isinstance(number, int) or number > cutoff or number not in episodes:
            continue
        events += 1
        lines = [line.strip() for line in episodes[number].splitlines() if line.strip()]
        meta = world.get('events', {}).get(cid, {})
        quote = card.get('quote') or meta.get('quote')
        offset = card.get('offset', meta.get('offset'))
        if quote:
            matches = [line for line in lines if normalize(quote) in normalize(line)]
            passage = matches[0] if matches else None
        elif offset is not None:
            passage = None
            if isinstance(offset, int) and 0 <= offset < len(episodes[number]):
                start = episodes[number].rfind('\n', 0, offset) + 1
                end = episodes[number].find('\n', offset)
                passage = episodes[number][start:end if end != -1 else None].strip() or None
        else:
            quotes = [normalize(next(g for g in match.groups() if g is not None))
                      for match in QUOTED.finditer(item['text'])]
            passage = next((line for q in quotes if q for line in lines if q in normalize(line)), None)
            if passage is None:
                ranked = bm25_rank(f"{question} {item['text']}", [(str(i), text) for i, text in enumerate(lines)])
                passage = lines[int(ranked[0][0])] if ranked else None
        if passage:
            flat = normalize(passage)
            if flat not in seen and not any(flat in text for text in existing):
                selected.append({'event': cid, 'episode': number, 'text': passage})
                seen.add(flat)
        if events == 3:
            break
    while sum(len(item['text']) for item in selected) > 1500:
        selected.pop()
    return selected


def gate_passages(passages, character, cutoff, world):
    cid = world.get('character_id', {}).get(character)
    names = {character, *(name for name, value in world.get('character_id', {}).items() if value == cid),
             *world.get('aliases', {}).get(cid, [])}
    linked = set()
    for relation in world.get('relations', []):
        if (cid and relation.get('label') == '참여' and relation.get('polarity', 'asserted') == 'asserted'
                and world.get('when', {}).get(relation['id'], 0) <= cutoff and cid in (relation['source'], relation['target'])):
            linked.update((relation['source'], relation['target']))
    cards = {card['id']: card for card in world['cards']}
    return [passage for passage in passages if passage['event'] in linked
            or any(name and name in passage['text'] for name in names)
            or any(p in names or p == cid for p in cards[passage['event']].get('participants', []))]
