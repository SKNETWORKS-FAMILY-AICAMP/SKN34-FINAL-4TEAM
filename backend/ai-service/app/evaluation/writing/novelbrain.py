"""집필 평가 N(NovelBrain, 검색 S를 대체): NovelBrain(`novelbrain.context`)을 쓰는 4역할이 모델을 부르기 직전에 고른 근거를 채점한다.

모델·Content·Elasticsearch는 부르지 않는다. 역할마다 운영 함수를 그대로 부르고 Content MCP(세계관·발행 원고·작품 문맥)와 Content 원고 검색만
고정 자료로 바꿔 끼운다. 검색 발췌는 세트를 만들 때 운영과 같은 E5·256자 조각 규칙으로 고정했다(eval/writing/novelbrain_set.py).
- qa: `orchestration.tools.qa_evidence`(검색 발췌 8 + 설정, 모델이 읽는 순서) - editing: `orchestration.tools._allowed_context`(검색 + 직전 회차 끝)
- review: `manuscript_review.service.semantic_settings`(초안 전체 낱말 검색) - world: `world_review.service.linked_request`(카드·관계만)
문항은 Langfuse 고정 자료 `novelbrain/<역할>.json`이다. 정답 근거는 `['span', 회차, 시작, 끝]`·`['card', 제목]`·`['relation', id]`이고, 기준 회차는
`episode`, 작품에 발행된 회차는 1~`published`화다. 고정 Content는 Content처럼 요청한 회차까지만 원고를 돌려주고, 세계관은 기준 회차를 지정해 읽어야 한다.
지표는 docs/evaluation/writing-v3.md#novelbrain-평가n. 제품이 단계 실패(409·422)로 끝내면 재현율·순위·직전 회차는 0, 누설은 보낸 것이 없어 비적용이다.
ponytail: 고정 자료를 모듈 함수 바꿔 끼우기(patch)로 넣는다. 작업 워커는 prefork라 한 프로세스가 작업 하나만 돌 때만 안전하다(스레드 풀로 바꾸면 다시 본다).
"""
import json
import logging
import re
import uuid
from contextlib import ExitStack
from unittest.mock import patch

from app.evaluation.writing import content, generation
from app.evaluation.writing.fixtures import Fixtures
from app.evaluation.writing.metrics import evidence_mrr, evidence_recall, future_leak

logger = logging.getLogger(__name__)

ROLES = ('qa', 'editing', 'review', 'world')
METRICS = {'qa': ('evidence_recall', 'evidence_mrr', 'future_leak'), 'editing': ('evidence_recall', 'anchor_kept', 'future_leak'),
           'review': ('evidence_recall', 'future_leak'), 'world': ('evidence_recall', 'future_leak')}
SCOPE = {'scopeToken': 'novelbrain-eval'}   # 범위 토큰이 있어야 qa·editing이 검색 발췌를 쓴다(운영과 같은 분기)
PRODUCT = (409, 422)   # 제품이 정상적으로 끝낸 단계 실패. 502(Content 응답을 읽지 못함)는 고정 자료 문제라 미채점이다
_SPAN = re.compile(r'manuscript:(\d+):(\d+)-(\d+)')


class WrongReadFailure(Exception):
    """제품이 기준 회차를 지정하지 않거나 다른 세계관을 읽었다(회차별 관계 DEC-51 회귀): 제품 실패로 센다."""
    status = 409


def work_id(case: dict) -> str:
    return f"novelbrain-eval:{case['work']}"   # 작품마다 달라야 NovelBrain의 원고 캐시가 섞이지 않는다


def world_id(case: dict) -> str:
    return f"novelbrain-eval-world:{case['work']}"


def run(run_id: str, role: str, fx: Fixtures) -> list[dict]:
    rows = []
    for case in fx.json(f'novelbrain/{role}.json'):
        try:
            source = Source(case, fx)
            with source.serving():
                sent = SELECT[role](case, source)
            values = score(role, case, sent, source)
            status = {m: 'scored' if v is not None else 'not_applicable' for m, v in values.items()}
        except Exception as error:   # 입력이 섞일 수 있어 예외 이름만 남긴다
            product = type(error).__name__.endswith('Failure') and getattr(error, 'status', None) in PRODUCT
            logger.info('N %s %s 실패: %s', role, case['id'], type(error).__name__)
            values = {m: (0 if product and m != 'future_leak' else None) for m in METRICS[role]}
            status = {m: ('unscored' if not product else 'not_applicable' if m == 'future_leak' else 'product_failure') for m in METRICS[role]}
        rows += [{'run': run_id, 'mode': 'N', 'role': role, 'case': case['id'], 'rep': 0, 'metric': m, 'value': values[m], 'status': status[m]}
                 for m in METRICS[role]]
    return rows


def score(role: str, case: dict, sent: list, source: 'Source') -> dict:
    """보낸 근거(ref 글 또는 원고 구간, 모델이 읽는 순서)로 지표 값. 정답 근거가 없으면 재현율·순위는 None(비적용)이다."""
    gold = [source.resolve(g) for g in case['gold']]
    values = {'evidence_recall': evidence_recall(gold, sent) if gold else None, 'future_leak': future_leak(map(source.episode_of, sent), case['episode'])}
    if role == 'qa':
        values['evidence_mrr'] = evidence_mrr(gold, sent) if gold else None
    if role == 'editing':
        latest = min(case['published'], case['episode'])
        values['anchor_kept'] = int(any(isinstance(s, tuple) and s[0] == latest for s in sent)) if latest else None
    return values


class Source:
    """문항 하나의 고정 Content: 작품(`hp`·`c01`·`c05`·`ko:<제목>`)이나 관계 세계관(`relations:<역할>`)의 세계관·발행 원고·검색 발췌."""

    def __init__(self, case: dict, fx: Fixtures):
        self.case = case
        kind, _, name = case['work'].partition(':')
        starts = {}   # 관계 id → 처음 생긴 회차(회차별 관계 이력)
        if kind == 'hp':
            self.bodies = {n: fx.episode(n) for n in range(1, case['published'] + 1)}
            self.world = lambda episode: generation._hp_snapshot(fx, episode)
            hp = fx.json('hp/world.json')
            scope = '' if 'id' in hp['work'] else hp['world']['id'] + ':'   # generation._hp_snapshot·content.relations_at과 같은 id
            for rel in hp['relationships']:
                rid = str(uuid.uuid5(content.NAMESPACE, 'relation:' + scope + rel['key']))
                starts[rid] = min(starts.get(rid, rel['from']), rel['from'])
        elif kind in ('c01', 'c05'):
            self.bodies = {r['number']: (r['title'] or f"{r['number']}화", r['text'])
                           for r in fx.json(f'chara-sources/{kind}/work.json')['episodes'] if r['number'] <= case['published']}
            self.world = None
        elif kind == 'ko':
            ko = fx.json('novelbrain/ko.json')
            self.bodies = {int(n): (f'{n}화', '\n\n'.join(ps)) for n, ps in ko['works'][name].items() if int(n) <= case['published']}
            self.world = lambda episode: ko['worlds'][name]
        else:   # relations: 원고 없는 합성 관계 세계관(회차별 관계)
            self.bodies = {}
            self.world = lambda episode: generation._relation_snapshot({'role': name, 'episode': episode}, fx)
            for episode, rels in sorted(fx.json('frozen/relations.json')[name]['history'].items(), key=lambda item: int(item[0])):
                for rel in rels:
                    starts.setdefault(rel['id'], int(episode))
        full = self.world(case['episode']) if self.world else {'cards': [], 'relationships': []}
        reveal = {c['id']: (c.get('semanticMetadata') or {}).get('revealFromEpisode') for c in full['cards']}
        self.titles = {c['title']: c['id'] for c in full['cards']}
        self.reveal = {f'card:{cid}': at for cid, at in reveal.items()}
        ends = {r['id']: (r['sourceCardId'], r['targetCardId']) for r in full['relationships']}
        self.reveal |= {f'relation:{rid}': max((starts.get(rid) or 0, *(reveal.get(c) or 0 for c in ends.get(rid, ())))) or None
                        for rid in {*ends, *starts}}

    def resolve(self, gold: list):
        """정답 근거를 보낸 근거와 같은 모양으로. 세계관에 없는 카드 제목은 자료 오류라 KeyError(그 문항은 미채점)다."""
        kind, *rest = gold
        if kind == 'span':
            return tuple(rest)
        return f'card:{self.titles[rest[0]]}' if kind == 'card' else f'relation:{rest[0]}'

    def episode_of(self, item) -> int | None:
        return item[0] if isinstance(item, tuple) else self.reveal.get(item)

    def span(self, ref: str, episode: int, text: str) -> tuple:
        """보낸 원고 발췌를 그 회차 본문의 구간으로. 검색 발췌는 ref의 위치를 그대로 쓰고, 끝 1,000자·낱말 검색 문단만 본문에서 찾는다.
        못 찾으면 (회차, -1, -1): 어느 정답과도 겹치지 않지만 회차는 누설로 센다."""
        if exact := _SPAN.fullmatch(ref):
            return tuple(map(int, exact.groups()))
        at = self.bodies.get(episode, ('', ''))[1].find(text) if text else -1
        return (episode, at, at + len(text)) if at >= 0 else (episode, -1, -1)

    def serving(self) -> ExitStack:
        from app.content_mcp import service as content_mcp
        from app.retrieval import service as retrieval
        stack = ExitStack()
        stack.enter_context(patch.object(content_mcp, 'call', side_effect=self.call))
        stack.enter_context(patch.object(retrieval, 'retrieve', side_effect=self.retrieve))
        return stack

    def call(self, tool: str, args: dict):
        if tool == 'world_studio_list':
            return [{'worldId': world_id(self.case), 'linkedWorkId': work_id(self.case)}] if self.world else []
        if tool == 'world_studio_read':
            if args.get('id') != world_id(self.case) or str(args.get('episode')) != str(self.case['episode']):
                raise WrongReadFailure()
            return {'worldId': world_id(self.case), 'draftRevision': 0, 'name': '평가 세계관', 'description': '', **self.world(self.case['episode'])}
        if tool == 'work_inherited_world':
            return {'worldId': None}
        if tool == 'work_manuscript_read':   # Content처럼 요청한 회차까지의 발행 원고
            return [{'number': n, 'versionId': f'v{n}', 'title': t, 'body': b} for n, (t, b) in sorted(self.bodies.items()) if n <= int(args['episode'])]
        if tool == 'work_context_read':
            return {'title': '평가 작품', 'summary': '', 'draft': ''}
        raise RuntimeError(f'고정 자료에 없는 Content MCP 도구: {tool}')

    def retrieve(self, scope, query: str):
        from app.retrieval.models import RetrievalResult
        from app.story_qa.models import Excerpt
        hits = [Excerpt(id=f'manuscript:{n}:{start}-{end}', episode=n, quote=self.bodies[n][1][start:end]) for n, start, end in self.case['search']]
        expected = [{'number': n, 'versionId': f'v{n}'} for n in sorted(self.bodies) if n <= self.case['episode']]   # Content 검색 범위는 기준 회차까지
        return RetrievalResult(status='found' if hits else 'insufficient', excerpts=hits, gaps=[], steps=[],
                               coverage={'expected': expected, 'withVerifiedExcerpt': [], 'withoutVerifiedExcerpt': []})


def _setting(ref: str) -> str:
    return ref.partition('#')[0]


def _items(source: Source, settings: list[dict], excerpts: list[dict]) -> list:
    return [_setting(s['ref']) for s in settings] + [source.span(e['ref'], e['episode'], e['text']) for e in excerpts]


def _qa(case: dict, source: Source) -> list:
    from app.orchestration import tools
    found = tools.qa_evidence(work_id(case), case['episode'], case['query'], SCOPE)
    if found is None:   # 원고·설정만으로 예산을 넘었다: 운영은 근거 없이 '발행 회차 없음'으로 끝낸다
        return []
    _, picked = found
    return [source.span(e.id, e.episode, e.quote) if e.kind == 'manuscript' else _setting(e.id) for e in picked]


def _editing(case: dict, source: Source) -> list:
    from app.orchestration import tools
    text, _ = tools._allowed_context({'workId': work_id(case), 'episode': case['episode'], 'baseEpisode': case['episode']}, case['query'], SCOPE)
    payload = json.loads(text)
    return _items(source, payload.get('settings', []), payload.get('excerpts', []))


def _review(case: dict, source: Source) -> list:
    from app.manuscript_review import service
    from app.manuscript_review.errors import ReviewFailure
    if (world := service._world(work_id(case), case['episode'])) is None:
        raise ReviewFailure(409, service.NO_LINKED_WORLD)
    settings, _ = service.semantic_settings(work_id(case), case['episode'], case['query'], world)
    manuscripts = [s for s in settings if s.get('type') == 'manuscript']
    return _items(source, [s for s in settings if s.get('type') != 'manuscript'], manuscripts)


def _world(case: dict, source: Source) -> list:
    from app.world_review import service
    request = service.linked_request(work_id(case), case['episode'], case['query'])
    return [f'card:{c.id}' for c in request.cards] + [f'relation:{r.id}' for r in request.relationships]


SELECT = {'qa': _qa, 'editing': _editing, 'review': _review, 'world': _world}
