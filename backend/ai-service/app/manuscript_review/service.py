"""원고 검수(#59): 작가의 회차 초안을 Mechanical·Semantic 중 하나 또는 둘 다(both, 병렬)로 검수해 위치·이유·근거가 있는 지적을 돌려준다.

초안과 세계관은 Content MCP(DEC-49)로 요청한 작가의 권한으로 읽는다. Mechanical은 초안만, Semantic은 초안과 그 회차 시점에
공개된 세계관·발행 원고 발췌만 모델에 보낸다. 60,000자를 넘으면 NovelBrain이 초안과 관련된 것만 고른다.
원고 발췌는 초안 전체를 질의어로 한 낱말 검색(BM25)이다(Elasticsearch는 질문 앞 500자만 쓴다, #1055).
Simulation은 부르지 않는다. 결과는 제안이며 원고를 고치지 않는다.
모델이 원고에 없는 구절·보내지 않은 근거·다른 검사 종류의 분류를 쓴 지적은 고치지 않고 그 지적만 빼 개수를 gaps에 남기며,
낸 지적이 전부 어긋나면 실패한다.
"""

import contextvars
import json
from concurrent.futures import ThreadPoolExecutor

from app import agent_runtime
from app.content_mcp import service as content_mcp
from app.novelbrain.models import WorldSnapshot, world_snapshot
from app.novelbrain.service import SETTINGS_TRIMMED, context as novelbrain_context
from app.manuscript_review import agent
from app.manuscript_review.errors import ReviewFailure
from app.manuscript_review.models import CATEGORIES, Finding, ReviewCandidate, ReviewRequest, ReviewResponse, SelectionRange

EMPTY_DRAFT = '검수할 초안 본문이 없어요.'
NO_LINKED_WORLD = '이 작품에 연결된 세계관이 없어 설정 검수를 할 수 없어요.'
# both에서 세계관이 없으면 표기·일관성만 검수하고 이 안내를 gaps에 싣는다. 안내 문구는 오케스트레이션의 NO_WORLD_GUIDE와 같다(순환 import 방지로 따로 둔다).
NO_WORLD_GAP = '이 작품에 연결된 세계관이 없어 설정 검수는 하지 못하고 표기·일관성만 검수했어요. 작품 관리의 세계관 탭에서 원고로 세계관을 만들거나 내 세계관을 연결할 수 있어요.'
BAD_CONTENT = 'Content 응답을 확인할 수 없습니다.'
BAD_FINDING = '검수 모델 응답의 위치·근거를 확인할 수 없습니다.'
DROPPED_FINDINGS = '인용·분류·근거를 확인할 수 없어 뺀 지적 {count}개'


def review(data: ReviewRequest) -> ReviewResponse:
    try:
        draft = content_mcp.call('episode_read', {'id': data.workId, 'number': data.episode})['draft']
        body, revision = draft['body'], draft['revision']
    except (LookupError, TypeError):
        raise ReviewFailure(502, BAD_CONTENT) from None
    if not isinstance(body, str) or not isinstance(revision, int):
        raise ReviewFailure(502, BAD_CONTENT)
    return _review(data, body, revision)


def review_candidate(data: ReviewRequest, base: dict, writing: dict) -> ReviewResponse:
    """이번 턴 집필 직전에 읽은 초안과 생성 결과로 검수용 본문을 만든다."""
    original = base['body']
    body, selection = content_mcp.render_writing(original, writing)
    source_range = None
    if selection is not None:
        start, end = selection
        source_range = SelectionRange(start=_utf16(original[:start]), end=_utf16(original[:end]))
    return _review(data, body, base['revision'], ReviewCandidate(selection=source_range))


def _review(data: ReviewRequest, body: str, revision: int, candidate: ReviewCandidate | None = None) -> ReviewResponse:
    if not body.strip():
        raise ReviewFailure(422, EMPTY_DRAFT)
    checks = ('semantic', 'mechanical') if data.check == 'both' else (data.check,)
    settings, gaps = [], []
    if 'semantic' in checks:
        if (world := _world(data.workId, data.episode)) is not None:
            settings, gaps = semantic_settings(data.workId, data.episode, body, world)
        elif data.check == 'both':  # 세계관이 정말 없을 때만 표기·일관성으로 줄인다. 조회·형식 오류는 그대로 실패한다.
            checks, gaps = ('mechanical',), [NO_WORLD_GAP]
        else:
            raise ReviewFailure(409, NO_LINKED_WORLD)
    inputs = [(c, body, settings if c == 'semantic' else []) for c in checks]
    if len(inputs) == 1:
        results = [agent.review(*inputs[0])]
    else:  # 두 검수는 서로의 결과를 쓰지 않아 동시에 부른다. 추적 문맥(contextvars)은 스레드마다 복사해 넘긴다.
        with ThreadPoolExecutor(len(inputs)) as pool:
            results = [run.result() for run in [pool.submit(contextvars.copy_context().run, agent.review, *i) for i in inputs]]
    refs = {s['ref'] for s in settings}
    findings, metas, given = [], [], 0
    for check, (result, meta) in zip(checks, results):
        findings += [_locate(body, found) for found in result.findings if _valid(check, body, found, refs)]
        given += len(result.findings)
        gaps += result.gaps
        metas.append(meta)
    if dropped := given - len(findings):
        if not findings:
            raise agent_runtime.output_problem(ReviewFailure(502, BAD_FINDING))
        gaps.append(DROPPED_FINDINGS.format(count=dropped))
    usages = [m['usage'] for m in metas]
    usage = None if None in usages else {k: sum(u[k] for u in usages) for k in ('inputTokens', 'outputTokens')}
    return ReviewResponse(workId=data.workId, episode=data.episode, revision=revision, check=checks[0] if len(checks) == 1 else 'both', findings=findings,
                          gaps=gaps, model=metas[0]['model'], providerResponseId=','.join(m['providerResponseId'] for m in metas),
                          usage=usage, candidate=candidate)


def semantic_settings(work_id: str, episode: int, body: str, world: WorldSnapshot) -> tuple[list[dict], list[str]]:
    """Semantic 검수에 보낼 설정·원고 발췌와 gaps. 60,000자를 넘으면 NovelBrain이 초안 전체를 질의어로 고른다(원고는 낱말 검색).

    초안만으로 한도를 넘으면 검수를 끊지 않고 설정만 비운다(집필 허용 문맥은 그 경우 422다). NovelBrain 평가(N)가 같은 함수를 부른다.
    """
    def measure(chosen: list, excerpts: list) -> str:
        return json.dumps({'check': 'semantic', 'draft': body, 'settings': [*chosen, *excerpts]}, ensure_ascii=False)
    fitted = novelbrain_context(work_id, episode, body, 60_000, world=world, measure=measure, manuscripts='word')
    return ([], [SETTINGS_TRIMMED.format(count=0)]) if fitted is None else ([*fitted[0], *fitted[1]], fitted[2])


def _valid(check: str, body: str, found, refs: set[str]) -> bool:
    """원고에 있는 구절·그 검수의 분류·보낸 근거만 받는다. Mechanical은 설정을 받지 않았으므로 근거가 없어야 한다."""
    allowed = refs if check == 'semantic' else set()
    return not (not found.quote or found.quote not in body or found.category not in CATEGORIES[check]
                or not set(found.evidenceRefs) <= allowed
                or (check == 'semantic' and found.status == 'confirmed' and not found.evidenceRefs))


def _locate(body: str, found) -> Finding:
    if (at := content_mcp.place(body, found.quote)) is not None:
        start = _utf16(body[:at])
        return Finding(**found.model_dump(), start=start, end=start + _utf16(found.quote))
    # 같은 구절이 여러 곳이면 위치를 추측하지 않고, 위치를 모르는 지적은 확정하지 않는다
    status = 'suspected' if found.status == 'confirmed' else found.status
    return Finding(**found.model_dump(exclude={'status'}), status=status, start=None, end=None)


def _world(work_id: str, episode: int) -> WorldSnapshot | None:
    """작품에 연결된(없으면 Fork가 이어받는) 세계관을 그 회차 시점 관계로 읽는다. 둘 다 없으면 None이다."""
    if (read := content_mcp.linked_world(work_id, episode)) is None:
        return None
    try:
        return world_snapshot(read, episode)
    except ValueError:
        raise ReviewFailure(502, BAD_CONTENT) from None


def _utf16(text: str) -> int:
    """Content 선택 구간과 같은 UTF-16 코드 단위 길이."""
    return len(text.encode('utf-16-le')) // 2
