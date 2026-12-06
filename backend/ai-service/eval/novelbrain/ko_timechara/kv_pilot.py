"""순수 함수: v1 작품 선택, 원문 인용 대조, 문항 수율."""

import hashlib
from collections import Counter


TYPES = ('future', 'past-only', 'past-absence', 'past-presence')


def choose_works(rows, seed):
    def order(row):
        return hashlib.sha256(f"{seed}:{row['id']}".encode()).hexdigest()

    classics = sorted((row for row in rows if row['kind'] == 'classic'), key=order)
    web = [row for row in rows if row['kind'] == 'web']
    genres = sorted({row['genre'] for row in web})
    if len(classics) < 2 or len(genres) != 6 or len({row['id'] for row in rows}) != len(rows):
        raise ValueError('고전 2편과 서로 다른 웹소설 장르 6개가 필요하다')
    return classics[:2] + [min((row for row in web if row['genre'] == genre), key=order) for genre in genres]


def exact_quote(episodes, episode, quote):
    return isinstance(episode, int) and isinstance(quote, str) and bool(quote.strip()) and quote in episodes.get(episode, '')


def yield_summary(rows):
    out = {}
    for kind in TYPES:
        counts = Counter(row['stage'] for row in rows if row['type'] == kind)
        accepted = counts.pop('accepted', 0)
        out[kind] = {'candidates': accepted + sum(counts.values()), 'accepted': accepted, 'dropped': dict(counts)}
    return out
