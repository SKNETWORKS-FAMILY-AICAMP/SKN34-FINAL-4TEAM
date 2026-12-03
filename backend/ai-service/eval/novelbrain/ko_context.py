"""`novelbrain.context` 실측(#1051): 한국어 62문항에서 원고 후보를 낱말 검색으로 고를 때와 Elasticsearch 발췌로 고를 때를 비교한다.

모델·네트워크 호출은 없다. 세계관과 Elasticsearch 발췌는 `tests/retrieval_eval/fixtures`(E5 kNN 상위 발췌를 얼린 것, 운영 상한 8개)를,
원고 본문은 저장소 샘플 CSV(`ko.load_works`)를 쓴다. Content MCP와 Retrieval만 가짜로 바꾸고 `context` 코드는 그대로 돈다.

구성:
- word: `manuscripts='word'` → 발행 원고 전체 + BM25(집필 문맥에서 Elasticsearch 대신 낱말 검색을 쓸 때. 503 대체와 같은 선택이며 anchor 포함, #1055)
- search: 범위 토큰 있음 → Retrieval 발췌(Elasticsearch kNN 자리)
- fallback: 범위 토큰 있음, Content 503 → word와 같은 선택 + gaps 안내 한 줄

지표(예산별): known·setting은 찾아야 할 근거가 결과에 든 비율, future는 기준 회차 뒤 근거가 결과에 든 비율(누설), 결과 글자 수.
`context`는 작가용 문맥이라 인물 시점 필터가 없어 unwitnessed는 재지 않는다.

    cd backend/ai-service && uv run --locked --extra dev --extra manuscript python eval/novelbrain/ko_context.py
"""

import json
import sys
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))

from ko import paragraph_id, load_works  # noqa: E402

from app.content_mcp import service as content_mcp  # noqa: E402
from app.novelbrain import service as nb  # noqa: E402
from app.retrieval import service as retrieval  # noqa: E402
from app.retrieval.errors import RetrievalUnavailable  # noqa: E402
from app.retrieval.models import RetrievalResult  # noqa: E402
from app.story_qa.models import Excerpt  # noqa: E402

FIXTURES = HERE.parents[1] / 'tests/retrieval_eval/fixtures'
BUDGETS = (3_000, 6_000, 60_000)
CONFIGS = ('word', 'search', 'fallback')


def flat(text: str) -> str:
    return ' '.join(text.split())


def hits(excerpts: list[dict], paragraphs: dict[str, str]) -> set[str]:
    """결과 발췌가 담은 문단 id. 발췌가 문단을 통째로 담거나 문단 안의 구절(검색 창·끝 1,000자 조각)이면 그 문단으로 센다."""
    found = set()
    for item in excerpts:
        text = flat(item['text'])
        for pid, body in paragraphs.items():
            if body in text or (len(text) >= 20 and (text in body or text[:60] in body or text[-60:] in body)):
                found.add(pid)
    return found


def main() -> None:
    worlds = json.loads((FIXTURES / 'ko_worlds.json').read_text(encoding='utf-8'))
    questions = [json.loads(line) for line in (FIXTURES / 'ko_questions.jsonl').read_text(encoding='utf-8').splitlines()]
    works = load_works()
    current: dict = {}

    def mcp_call(tool, args):
        assert tool == 'work_manuscript_read', tool
        episodes = works[current['work']]['episodes']
        return [{'number': n, 'versionId': f'v{n}', 'title': f'{n}화', 'body': '\n\n'.join(ps)}
                for n, ps in sorted(episodes.items()) if n <= args['episode']]

    def found(scope, question):
        if current['config'] == 'fallback':
            raise RetrievalUnavailable(503, '검색을 쓸 수 없어요')
        q = current['q']
        excerpts = [Excerpt(id=i, episode=e, quote=quote) for i, e, quote in q['manuscript'][:8]]
        expected = [{'number': n, 'versionId': f'v{n}'} for n in sorted(works[q['work']]['episodes']) if n <= q['episode']]
        return RetrievalResult(status='found', excerpts=excerpts, gaps=[], steps=[],
                               coverage={'expected': expected, 'withVerifiedExcerpt': [], 'withoutVerifiedExcerpt': []})

    content_mcp.call = mcp_call
    retrieval.retrieve = found
    result = {'n': len(questions), 'budgets': {}}
    for budget in BUDGETS:
        block = {}
        for config in CONFIGS:
            rows = {'known': [], 'setting': [], 'future': []}
            sizes, gapped, failed = [], 0, 0
            for q in questions:
                if q['kind'] == 'unwitnessed':
                    continue
                current.update(work=q['work'], q=q, config=config)
                nb._MANUSCRIPTS.clear()
                paragraphs = {paragraph_id(q['work'], e, i): flat(t) for e, ps in works[q['work']]['episodes'].items()
                              for i, t in enumerate(ps)}
                # 집필 문맥(anchor 포함)을 잰다. word는 503 낱말 검색 대체와 같은 선택이다(#1055).
                fitted = nb.context(q['work'], q['episode'], q['question'], budget, world=worlds[q['work']],
                                    scope={'scopeToken': 'eval'}, manuscripts='word' if config == 'word' else 'search', tail=True)
                if fitted is None:
                    failed += 1
                    rows[q['kind']].append(0.0)
                    continue
                settings, excerpts, gaps, _ = fitted
                sizes.append(len(json.dumps({'settings': settings, 'excerpts': excerpts}, ensure_ascii=False)))
                gapped += any('낱말 검색' in g for g in gaps)
                ids = hits(excerpts, paragraphs) | {s['ref'].split(':', 1)[1].partition('#')[0] for s in settings
                                                     if s['ref'].startswith('card:')}
                if q['kind'] == 'future':
                    rows['future'].append(float(bool(ids & set(q['banned']))))
                else:
                    rows[q['kind']].append(float(bool(ids & set(q['gold']))))
            block[config] = {'known_recall': mean(rows['known']), 'setting_recall': mean(rows['setting']),
                             'future_leak': mean(rows['future']), 'avg_chars': round(mean(sizes)) if sizes else 0,
                             'max_chars': max(sizes, default=0), 'over_budget': failed, 'fallback_notice': gapped}
        result['budgets'][str(budget)] = block
    (HERE / 'results').mkdir(exist_ok=True)
    (HERE / 'results/ko-context.json').write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + '\n')
    for budget, block in result['budgets'].items():
        for config, b in block.items():
            print(f"{budget:>6} {config:8s} known={b['known_recall']:.3f} setting={b['setting_recall']:.3f} "
                  f"future_leak={b['future_leak']:.3f} chars={b['avg_chars']}/{b['max_chars']} none={b['over_budget']} notice={b['fallback_notice']}")


if __name__ == '__main__':
    main()
