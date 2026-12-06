"""문항을 받지 않는 사건 카드 검증과 인물별 후보 선택."""

import hashlib
import json
import math
import random
import re
import statistics


def select_works():
    rng = random.Random(20261206)
    return rng.sample([f'c{i:02}' for i in range(1, 6)], 2) + rng.sample([f'w{i:02}' for i in range(1, 11)], 4)


def generator_input(text, characters):
    return json.dumps({'episode_text': text, 'characters': [
        {'name': c['name'], 'aliases': c.get('aliases', [])} for c in characters]}, ensure_ascii=False)


def generation_digest(episode_id, payload, instructions):
    request = ['wiki-generate', episode_id, 'gpt-6.2-sol', None, instructions, payload, 12000]
    return hashlib.sha256(json.dumps(request, ensure_ascii=False).encode()).hexdigest()


def sentence_count(text):
    return len([part for part in re.split(r'(?<=[.!?。])["\'”’」』]*\s+|\n+', text.strip()) if part])


def validate_events(events, source, episode, characters):
    aliases = {}
    for character in characters:
        for name in [character['name'], *character.get('aliases', [])]:
            aliases.setdefault(name, set()).add(character['name'])
    result = []
    counts = {'quote_rejected': 0, 'name_rejected': 0, 'schema_rejected': 0, 'relation_rejected': 0}
    for event in events:
        quotes = event.get('quotes')
        if not isinstance(quotes, list) or len(set(q for q in quotes if isinstance(q, str) and q)) < 2 or any(
                not isinstance(q, str) or not q or q not in source for q in quotes):
            counts['quote_rejected'] += 1
            continue
        if (not isinstance(event.get('title'), str) or not event['title'].strip()
                or not isinstance(event.get('body'), str) or not 3 <= sentence_count(event['body']) <= 8
                or not isinstance(event.get('relations'), list)):
            counts['schema_rejected'] += 1
            continue
        relations = []
        for relation in event['relations']:
            if not isinstance(relation, dict):
                counts['relation_rejected'] += 1
                continue
            names = aliases.get(relation.get('character'), set())
            if len(names) != 1:
                counts['name_rejected'] += 1
                continue
            if (relation.get('how') not in ('participated', 'witnessed', 'heard')
                    or type(relation.get('fromEpisode')) is not int or relation['fromEpisode'] < episode
                    or not isinstance(relation.get('view'), str) or not 1 <= sentence_count(relation['view']) <= 4):
                counts['relation_rejected'] += 1
                continue
            relations.append({**relation, 'character': next(iter(names))})
        result.append({**event, 'episode': episode, 'relations': relations})
    return result, counts


def candidate_events(events, character, cutoff):
    return [event for event in events if event['episode'] <= cutoff and any(
        relation['character'] == character and relation['fromEpisode'] <= cutoff for relation in event['relations'])]


def evidence_match(event, episode, evidence):
    if event['episode'] != episode:
        return False
    for quote in event['quotes']:
        a = ''.join(quote.split())
        for item in evidence:
            b = ''.join(item.split())
            if a and b and (a == b or any(b[i:i + 12] in a for i in range(len(b) - 11))):
                return True
    return False


def world_complete(stored, episode_ids, hashes=None):
    return all(stored.get(key, {}).get('success') and (hashes is None or stored[key].get('input_hash') == hashes[key])
               for key in episode_ids)


def world_fingerprint(stored):
    return hashlib.sha256(json.dumps(stored, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def summarize_world(events, episodes, counts):
    body = sorted(len(event['body']) for event in events)
    views = sorted(len(relation['view']) for event in events for relation in event['relations'])
    return {'episodes': episodes, 'events': len(events), 'body_chars_median': statistics.median(body) if body else None,
            'body_chars_p10': body[math.ceil(len(body) * 0.1) - 1] if body else None, 'relations': len(views),
            'view_chars_median': statistics.median(views) if views else None,
            'view_chars_p10': views[math.ceil(len(views) * 0.1) - 1] if views else None, **counts}
