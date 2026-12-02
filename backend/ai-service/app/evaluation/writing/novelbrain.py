"""집필 평가 N(NovelBrain, 검색 S를 대체): NovelBrain(`novelbrain.context`)을 쓰는 4역할이 모델을 부르기 직전에 고른 근거를 채점한다.

모델·Content·Elasticsearch는 부르지 않는다. 역할마다 운영 함수를 그대로 부르고 Content MCP(세계관·발행 원고·작품 문맥)와 Content 원고 검색만
고정 자료로 바꿔 끼운다. 검색 발췌는 세트를 만들 때 운영과 같은 E5·256자 조각 규칙으로 고정했다(eval/writing/novelbrain_set.py).
- qa: `orchestration.tools.qa_evidence`(검색 발췌 8 + 설정, 모델이 읽는 순서) - editing: `orchestration.tools._allowed_context`(검색 + 직전 회차 끝)
- review: `manuscript_review.service.semantic_settings`(초안 전체 낱말 검색) - world: `world_review.service.linked_request`(카드·관계만)
문항은 Langfuse 고정 자료 `novelbrain/<역할>.json`이다. 정답 근거는 `['span', 회차, 시작, 끝]`·`['card', 제목]`·`['relation', id]`이고, 기준 회차(`episode`)까지
`published`화가 발행돼 있다. 지표는 docs/evaluation/writing-v3.md#novelbrain-평가n. 제품이 단계 실패로 끝내면 모든 지표가 product_failure(0)이다.
ponytail: 고정 자료를 모듈 함수 바꿔 끼우기(patch)로 넣는다. 작업 워커는 prefork라 한 프로세스가 작업 하나만 돌 때만 안전하다(스레드 풀로 바꾸면 다시 본다).
"""
import json
import logging
from contextlib import ExitStack
from unittest.mock import patch

from app.evaluation.writing import generation
from app.evaluation.writing.fixtures import Fixtures
from app.evaluation.writing.metrics import evidence_mrr, evidence_recall, future_leak

logger = logging.getLogger(__name__)

ROLES = ('qa', 'editing', 'review', 'world')
METRICS = {'qa': ('evidence_recall', 'evidence_mrr', 'future_leak'), 'editing': ('evidence_recall', 'anchor_kept', 'future_leak'),
           'review': ('evidence_recall', 'future_leak'), 'world': ('evidence_recall', 'future_leak')}
WORK, WORLD = 'novelbrain-eval-work', 'novelbrain-eval-world'
SCOPE = {'scopeToken': 'novelbrain-eval'}   # 범위 토큰이 있어야 qa·editing이 검색 발췌를 쓴다(운영과 같은 분기)


def run(run_id: str, role: str, fx: Fixtures) -> list[dict]:
    rows = []
    for case in fx.json(f'novelbrain/{role}.json'):
        try:
            source = Source(case, fx)
            with source.serving():
                sent = SELECT[role](case, source)
            values = score(role, case, sent, source)
            status = {m: 'scored' if v is not None else 'not_applicable' for m, v in values.items()}
        except Exception as error:   # 제품 단계 실패는 0점, 그 밖(고정 자료·코드 오류)은 미채점이다. 입력이 섞일 수 있어 예외 이름만 남긴다
            product = type(error).__name__.endswith('Failure')
            logger.info('N %s %s 실패: %s', role, case['id'], type(error).__name__)
            values = {m: 0 if product else None for m in METRICS[role]}
            status = {m: 'product_failure' if product else 'unscored' for m in METRICS[role]}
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
        latest = case['published']
        values['anchor_kept'] = int(any(isinstance(s, tuple) and s[0] == latest for s in sent)) if latest else None
    return values


class Source:
    """문항 하나의 고정 Content: 작품(`hp`·`c01`·`c05`·`ko:<제목>`)이나 관계 세계관(`relations:<역할>`)의 세계관·발행 원고·검색 발췌."""

    def __init__(self, case: dict, fx: Fixtures):
        self.case, self.fx = case, fx
        kind, _, name = case['work'].partition(':')
        if kind == 'hp':
            self.bodies = {n: fx.episode(n) for n in range(1, case['published'] + 1)}
            self.world = lambda episode: generation._hp_snapshot(fx, episode)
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
        full = self.world(case['episode']) if self.world else {'cards': [], 'relationships': []}
        reveal = {c['id']: (c.get('semanticMetadata') or {}).get('revealFromEpisode') for c in full['cards']}
        self.titles = {c['title']: c['id'] for c in full['cards']}
        self.reveal = {f'card:{cid}': at for cid, at in reveal.items()}
        self.reveal |= {f"relation:{r['id']}": max((reveal.get(r['sourceCardId']) or 0, reveal.get(r['targetCardId']) or 0)) or None
                        for r in full['relationships']}

    def resolve(self, gold: list):
        kind, *rest = gold
        if kind == 'span':
            return tuple(rest)
        return f'card:{self.titles.get(rest[0], "missing:" + rest[0])}' if kind == 'card' else f'relation:{rest[0]}'

    def episode_of(self, item) -> int | None:
        return item[0] if isinstance(item, tuple) else self.reveal.get(item)

    def span(self, episode: int, text: str):
        """보낸 원고 글을 그 회차 본문의 구간으로(잘린 인용도 앞부분이 같으면 찾는다). 못 찾으면 원고가 아닌 글로 남긴다."""
        body = self.bodies.get(episode, ('', ''))[1]
        at = body.find(text) if text else -1
        return (episode, at, at + len(text)) if at >= 0 else f'manuscript-miss:{episode}'

    def serving(self) -> ExitStack:
        from app.content_mcp import service as content_mcp
        from app.retrieval import service as retrieval
        stack = ExitStack()
        stack.enter_context(patch.object(content_mcp, 'call', side_effect=self.call))
        stack.enter_context(patch.object(retrieval, 'retrieve', side_effect=self.retrieve))
        return stack

    def call(self, tool: str, args: dict):
        published = [{'number': n, 'versionId': f'v{n}', 'title': t, 'body': b} for n, (t, b) in sorted(self.bodies.items())]
        if tool == 'world_studio_list':
            return [{'worldId': WORLD, 'linkedWorkId': WORK}] if self.world else []
        if tool == 'world_studio_read':
            return {'worldId': WORLD, 'draftRevision': 0, 'name': '평가 세계관', 'description': '',
                    **self.world(int(args.get('episode', self.case['episode'])))}
        if tool == 'work_inherited_world':
            return {'worldId': None}
        if tool == 'work_manuscript_read':
            return [row for row in published if row['number'] <= int(args['episode'])]
        if tool == 'work_context_read':
            return {'title': '평가 작품', 'summary': '', 'draft': ''}
        raise RuntimeError(f'고정 자료에 없는 Content MCP 도구: {tool}')

    def retrieve(self, scope, query: str):
        from app.retrieval.models import RetrievalResult
        from app.story_qa.models import Excerpt
        hits = [Excerpt(id=f'{n}:{start}-{end}', episode=n, quote=self.bodies[n][1][start:end]) for n, start, end in self.case['search']]
        expected = [{'number': n, 'versionId': f'v{n}'} for n in sorted(self.bodies)]
        return RetrievalResult(status='found' if hits else 'insufficient', excerpts=hits, gaps=[], steps=[],
                               coverage={'expected': expected, 'withVerifiedExcerpt': [], 'withoutVerifiedExcerpt': []})


def _setting(ref: str) -> str:
    return ref.partition('#')[0]


def _items(source: Source, settings: list[dict], excerpts: list[dict]) -> list:
    return [_setting(s['ref']) for s in settings] + [source.span(e['episode'], e['text']) for e in excerpts]


def _qa(case: dict, source: Source) -> list:
    from app.orchestration import tools
    found = tools.qa_evidence(WORK, case['episode'], case['query'], SCOPE)
    if found is None:   # 원고·설정만으로 예산을 넘었다: 운영은 근거 없이 '발행 회차 없음'으로 끝낸다
        return []
    _, picked = found
    return [source.span(e.episode, e.quote) if e.kind == 'manuscript' else _setting(e.id) for e in picked]


def _editing(case: dict, source: Source) -> list:
    from app.orchestration import tools
    text, _ = tools._allowed_context({'workId': WORK, 'episode': case['episode'], 'baseEpisode': case['episode']}, case['query'], SCOPE)
    payload = json.loads(text)
    return _items(source, payload.get('settings', []), payload.get('excerpts', []))


def _review(case: dict, source: Source) -> list:
    from app.manuscript_review import service
    from app.manuscript_review.errors import ReviewFailure
    if (world := service._world(WORK, case['episode'])) is None:
        raise ReviewFailure(409, service.NO_LINKED_WORLD)
    settings, _ = service.semantic_settings(WORK, case['episode'], case['query'], world)
    manuscripts = [s for s in settings if s.get('type') == 'manuscript']
    return _items(source, [s for s in settings if s.get('type') != 'manuscript'], manuscripts)


def _world(case: dict, source: Source) -> list:
    from app.world_review import service
    request = service.linked_request(WORK, case['episode'], case['query'])
    return [f'card:{c.id}' for c in request.cards] + [f'relation:{r.id}' for r in request.relationships]


SELECT = {'qa': _qa, 'editing': _editing, 'review': _review, 'world': _world}
