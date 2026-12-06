"""고정 입력의 스냅샷·검색 문서와 회차별 관계 이력."""
import hashlib
import json
import os
import re
from functools import lru_cache

for key in list(os.environ):
    if key.startswith('LANGFUSE_') or key == 'OPENAI_BASE_URL':
        os.environ.pop(key)

from app.novelbrain.models import Relation
from app.novelbrain.service import _as_of, _documents, _paragraphs, relation_text
from app.card_links import strip_card_links
from hs_prepare import DATA
from sim_worlds import hp_world, seed_module

WORLD_PATH = DATA / 'hp/hq/world-hq.json'
CHAPTERS = DATA / 'hp/chapters'


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as file:
        for block in iter(lambda: file.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def chapter_files(world):
    """합본은 기존 hp_build처럼 마지막 장의 회차로 잡는다."""
    out = []
    for path in sorted(CHAPTERS.glob('b*.txt')):
        match = re.fullmatch(r'b(\d+)-(\d+)(?:-(\d+))?\.txt', path.name)
        if not match:
            continue
        book, first, last = int(match[1]), int(match[2]), int(match[3] or match[2])
        episode = world['ordinals'].get(f'{book}-{last}')
        if episode is not None and episode <= 132:
            out.append((path, book, first, last, episode))
    return out


def chapter_hash(files):
    """파일 이름과 각 파일 내용 해시를 함께 고정한다."""
    entries = ''.join(f'{path.name} {sha256(path)}\n' for path, *_ in files)
    return hashlib.sha256(entries.encode()).hexdigest()


class Corpus:
    def __init__(self):
        self.raw = json.loads(WORLD_PATH.read_text(encoding='utf-8'))
        self.seed = seed_module()
        self.scope = self.seed.scope_of(self.raw)
        self.files = chapter_files(self.raw)
        self.key_to_id = {c['key']: self.seed.card_id(c['key'], self.scope) for c in self.raw['cards']}
        self.raw_cards = {c['key']: c for c in self.raw['cards']}
        self.relation_first = {}
        self.relation_versions = {}
        for r in self.raw['relationships']:
            rid = self.seed.relation_id(r['key'], self.scope)
            self.relation_first[rid] = min(r['from'], self.relation_first.get(rid, r['from']))
            self.relation_versions.setdefault(rid, []).append(r['from'])
        self.chunks = []
        for path, _, _, _, episode in self.files:
            for i, text in enumerate(_paragraphs(path.read_text(encoding='utf-8'))):
                self.chunks.append({'ref': f'manuscript:hp-{episode:03d}-{i:05d}', 'episode': episode, 'text': text})

    @lru_cache(maxsize=3)
    def snapshot(self, episode):
        world, _ = hp_world(episode, self.raw)
        return _as_of(world.snapshot, episode)

    @lru_cache(maxsize=3)
    def versions_at(self, episode):
        return {rid: max(visible) for rid, versions in self.relation_versions.items()
                if (visible := [version for version in versions if version <= episode])}

    def documents(self):
        """한 문서 집합에서 관계의 다른 회차 값도 저장하고 조회 때 유효 버전만 고른다."""
        snapshot = self.snapshot(132)
        cards = {card.id: card for card in snapshot.cards}
        docs = [{'ref': ref, 'episode': (int(ref.rsplit('#ep', 1)[1]) if '#ep' in ref else
                                         cards[ref[5:].split('#', 1)[0]].revealFromEpisode or 0),
                 'version': None, 'kind': 'card', 'text': f'{title} {body}'}
                for ref, (title, body) in _documents(snapshot.cards).items()]
        for raw in self.raw['relationships']:
            if raw['from'] > 132:
                continue
            payload = self.seed.relation_payload(raw, self.scope)
            source, target = payload['sourceCardId'], payload['targetCardId']
            if source not in cards or target not in cards:
                continue
            relation = Relation(id=payload['id'], source=source, target=target, label=payload['label'],
                                direction=payload['direction'], category=payload['category'], polarity=payload['polarity'], body=payload['body'])
            docs.append({'ref': f'relation:{relation.id}', 'episode': self.relation_first[relation.id], 'version': raw['from'],
                         'kind': 'relation', 'source': source, 'target': target,
                         'text': f'{relation_text(relation, cards)}\n{strip_card_links(relation.body)}'})
        docs.extend({**chunk, 'kind': 'manuscript', 'version': None} for chunk in self.chunks)
        return docs

    def episodes(self):
        snap = self.snapshot(132)
        return {**{f'card:{c.id}': c.revealFromEpisode or 0 for c in snap.cards},
                **{f'relation:{rid}': episode for rid, episode in self.relation_first.items()},
                **{chunk['ref']: chunk['episode'] for chunk in self.chunks}}

    def metadata(self):
        return {'world_sha256': sha256(WORLD_PATH), 'question_file_sha256': sha256(DATA / 'timechara/valid.json'),
                'timechara_utils_sha256': sha256(DATA / 'timechara/utils.py'), 'chapter_list_sha256': chapter_hash(self.files),
                'e5_model_sha256': sha256(DATA / 'e5-small/model_qint8_avx512_vnni.onnx'),
                'e5_tokenizer_sha256': sha256(DATA / 'e5-small/tokenizer.json'),
                'chapter_files': len(self.files), 'cards': len(self.raw['cards']),
                'relationship_records': len(self.raw['relationships']), 'manuscript_chunks': len(self.chunks),
                'merged_chapter_files': sum(first != last for _, _, first, last, _ in self.files)}
