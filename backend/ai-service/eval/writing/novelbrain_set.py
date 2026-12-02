"""NovelBrain 평가(N) 세트(docs/evaluation/writing-v3.md#novelbrain-평가n): v3 동결 문항(S 질의응답·관계, G 검수·세계관 충돌·집필)과
NovelBrain 한국어 샘플(tests/retrieval_eval/fixtures)을 역할별 문항으로 옮기고, qa·editing이 받을 Content 원고 검색 결과를 운영과 같은
E5(`app.story_qa.service.get_encoder`)·256자 조각 규칙으로 한 번 계산해 고정한다. 모델 API 호출은 없다(로컬 E5만).

    cd backend/ai-service
    RUN='uv run --locked --extra dev --extra manuscript python eval/writing/novelbrain_set.py'
    MANUSCRIPT_EMBEDDING_MODEL_DIR=<e5-small> $RUN build --v3 <v3 폴더> --hp <hp 폴더> --data <v2 .data 폴더> --out <폴더>   # <폴더>/novelbrain/*.json
    $RUN run --v3 <v3 폴더> --hp <hp 폴더> --data <v2 .data 폴더> --out <폴더>            # 그 세트로 N을 돌려 results/novelbrain.json(집계만)
    $RUN upload --out <폴더>                                                              # Langfuse writing.v3.fixtures에 novelbrain/* 올리기

해리 포터 원문·문항은 <폴더>(로컬 .data)와 self-host Langfuse에만 둔다. 저장소에는 이 스크립트와 집계(results/novelbrain.json)만 둔다.
"""
import argparse
import hashlib
import json
import re
import sys
import types
import unicodedata
from collections import defaultdict
from pathlib import Path
from statistics import mean

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE.parent / 'novelbrain'))

from app.evaluation.writing import fixtures, novelbrain  # noqa: E402
from app.evaluation.writing.fixtures import Fixtures  # noqa: E402
from app.evaluation.writing.generation import BASIS  # noqa: E402
from app.evaluation.writing.results import frame  # noqa: E402

KO_FIXTURES = HERE.parents[1] / 'tests/retrieval_eval/fixtures'
RESULTS = HERE / 'results/novelbrain.json'
WRITE = '다음 장면을 써 줘. 앞 회차의 이 내용을 이어받아야 해: {}'
CHECK = '이 설정이 다른 카드와 맞는지 검토해 줘: {}'
CONFLICT = "'{}' 카드 본문을 이렇게 고치면 다른 설정과 충돌하는지 검토해 줘: {}"
TOP_K, CHUNK, NORMALIZED_BYTES, BATCH = 8, 256, 480, 16   # Content ManuscriptElasticsearch(k=8)·ManuscriptIndexSync(256자, NFKC 480바이트, 16개씩 색인)
PARAGRAPH = re.compile(r'\r?\n[ \t]*\r?\n(?:[ \t]*\r?\n)*')


def chunks(body: str) -> list[tuple[int, int]]:
    """Content `PublishedManuscript.chunks`와 같은 원문 구간: 빈 줄로 나눈 문단의 앞뒤 공백을 빼고 256자씩, NFKC가 480바이트를 넘으면 반씩 줄인다.
    shortcut: 위치를 파이썬 글자로 센다(Content는 UTF-16). 해리 포터·샘플에 BMP 밖 글자가 없을 때만 같다."""
    out = []

    def paragraph(start: int, end: int) -> None:
        while start < end and body[start].isspace():
            start += 1
        while start < end and body[end - 1].isspace():
            end -= 1
        while start < end:
            cut = min(start + CHUNK, end)
            while len(unicodedata.normalize('NFKC', body[start:cut]).encode()) > NORMALIZED_BYTES:
                cut = start + (cut - start) // 2
            if body[start:cut].strip():
                out.append((start, cut))
            start = cut

    start = 0
    for separator in PARAGRAPH.finditer(body):
        paragraph(start, separator.start())
        start = separator.end()
    paragraph(start, len(body))
    return out


class Index:
    """작품 하나의 원고 조각 벡터(E5 passage). 같은 작품은 한 번만 임베딩한다."""

    def __init__(self, encoder, bodies: dict[int, str]):
        import numpy as np
        self.np, self.encoder = np, encoder
        self.spans = [(n, s, e) for n, body in sorted(bodies.items()) for s, e in chunks(body)]
        texts = [f'passage: {bodies[n][s:e]}' for n, s, e in self.spans]
        self.vectors = np.array([v for i in range(0, len(texts), BATCH) for v in encoder.encode(texts[i:i + BATCH])])

    def search(self, query: str, published: int) -> list[list[int]]:
        """기준 회차까지 발행된 조각 중 질의와 코사인이 큰 8개(Elasticsearch kNN 자리, 정확 탐색). 운영 retrieval처럼 질의 앞 500자만 쓴다."""
        np = self.np
        allowed = np.array([n <= published for n, _, _ in self.spans])
        if not allowed.any():
            return []
        scores = self.vectors @ np.array(self.encoder.encode([f'query: {query[:500]}'])[0])
        scores[~allowed] = -np.inf
        top = np.argsort(-scores, kind='stable')[:TOP_K]
        return [list(self.spans[i]) for i in top if np.isfinite(scores[i])]


def _json(path: Path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def ko_material() -> tuple[dict, list[dict]]:
    """한국어 샘플 3편: 작품별 회차 문단·세계관(Content 응답 모양)과 문항(작가용 문맥에 인물 시점 필터가 없어 unwitnessed는 뺀다)."""
    # shortcut: ko.py가 비용 장부용 Unix 전용 fcntl을 import한다(load_works는 쓰지 않는다). Windows에서는 빈 모듈로 import만 통과시킨다.
    sys.modules.setdefault('fcntl', types.ModuleType('fcntl'))
    from ko import WORKS, load_works
    works, worlds = load_works(), _json(KO_FIXTURES / 'ko_worlds.json')
    # 저장소 CSV는 LF지만 Windows 작업본(autocrlf)은 CRLF라 load_works가 문단을 못 나눈다. LF로 맞춰 다시 나눈다(Linux 결과와 같다).
    split = lambda ps: [p.strip() for p in '\n\n'.join(ps).replace('\r\n', '\n').split('\n\n') if p.strip()]  # noqa: E731
    material = {'works': {t: {str(n): split(ps) for n, ps in works[t]['episodes'].items()} for t in WORKS}, 'worlds': {}}
    for title, world in worlds.items():
        cards = [{'areaCode': 'basic', 'lifecycle': 'active', 'classification': '', 'aliases': [], 'tags': [], 'visibility': 'private', **c} for c in world['cards']]
        relations = [{'lifecycle': 'active', 'polarity': 'asserted', 'category': None, 'body': '', **r} for r in world['relationships']]
        material['worlds'][title] = {'cards': cards, 'relationships': relations}
    questions = [json.loads(line) for line in (KO_FIXTURES / 'ko_questions.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    return material, [q for q in questions if q['kind'] != 'unwitnessed']


def _ko_gold(question: dict, material: dict) -> list[list]:
    title = question['work']
    if question['kind'] == 'setting':
        names = {c['id']: c['title'] for c in material['worlds'][title]['cards']}
        return [['card', names[g]] for g in question['gold']]
    if question['kind'] == 'known':
        spans = []
        for pid in question['gold']:
            _, episode, index = map(int, pid.split('.'))
            paragraphs = material['works'][title][str(episode)]
            start = sum(len(p) + 2 for p in paragraphs[:index])
            spans.append(['span', episode, start, start + len(paragraphs[index])])
        return spans
    return []   # future: 정답 근거 없이 누설만 본다


def _reference_spans(references: list[dict], body) -> list[list]:
    """동결 문항의 원문 인용 위치(v3 search_v3와 같이: 위치의 글이 인용과 다르면 인용을 본문에서 다시 찾는다)."""
    spans = []
    for ref in references:
        text, start, end = body(ref['episode']), ref['start'], ref['end']
        if text[start:end].strip() != ref['text'].strip() and ref['text'] in text:
            start = text.index(ref['text'])
            end = start + len(ref['text'])
        spans.append(['span', ref['episode'], start, end])
    return spans


def named_cards(reason: str, titles) -> list[str]:
    """검수 이유 문장에 '<제목> 카드'로 이름이 나온 카드(따옴표·낫표 허용, 앞이 낱말이면 아니다). 더 긴 제목의 끝과 겹치면 긴 제목만 남긴다."""
    found = {t for t in titles if re.search(rf"(?<![가-힣A-Za-z0-9]){re.escape(t)}[」’']?\s*카드", reason)}
    return sorted(t for t in found if not any(o != t and o.endswith(t) for o in found))


def cases(v3: Path, fx: Fixtures) -> tuple[dict[str, list[dict]], dict]:
    """역할별 문항(검색 발췌 없이)과 한국어 샘플 자료. 문항: {id, group, work, episode, published, query, gold}."""
    search, generated = _json(v3 / 'frozen/search.json'), _json(v3 / 'frozen/generation.json')
    rephrased = {q['id']: q['question'] for q in _json(v3 / 'main/questions-frozen.json')}
    tc_basis = _json(v3.parent / 'verification.json')['new_search_s']['shared_index_read_only']['timechara_basis_by_id']
    titles = {c['title'] for c in fx.json('hp/world.json')['cards']}
    chara = {key: {r['number']: r['text'] for r in fx.json(f'chara-sources/{key}/work.json')['episodes']} for key in ('c01', 'c05')}
    # 질의응답은 독자가 앞 회차에서 묻는 상황이라 작품의 모든 회차가 발행돼 있다(Content는 요청한 회차까지만 돌려준다).
    last = {'hp': max(fx.episodes()), **{key: max(bodies) for key, bodies in chara.items()}}
    out = defaultdict(list)

    def add(role, group, case_id, work, episode, published, query, gold):
        out[role].append({'id': case_id, 'group': group, 'work': work, 'episode': episode, 'published': published, 'query': query, 'gold': gold})

    for c in (c for c in search if c['role'] == 'qa'):   # v3 S 질의응답 130: 정답 원고 위치·정답 카드가 있다. 질문은 S와 같은 동결 재표현
        if c.get('chara'):
            key = 'hp' if c['id'].startswith('TC-') else next(k for k in chara if f'/{k}/' in c['references'][0]['file'])
            gold = _reference_spans(c['references'], (lambda n: fx.episode(n)[1]) if key == 'hp' else chara[key].__getitem__)
            basis = max(g[1] for g in gold)
            basis = tc_basis.get(c['id'], basis) if key == 'hp' else basis
            add('qa', f'v3-s:{"timechara" if key == "hp" else "classic"}', c['id'], key, basis, last[key], rephrased[c['id']], gold)
            continue
        gold = [['card', c['gold_card']]] if c['family'] == 'setting' else [['span', g['episode'], g['start'], g['end']] for g in c['gold']]
        add('qa', f"v3-s:{c['family']}", c['id'], 'hp', c['basis'], last['hp'], rephrased[c['id']], gold)
        add('editing', f"v3-s:{c['family']}", 'editing.' + c['id'], 'hp', c['basis'], c['basis'], WRITE.format(rephrased[c['id']]), gold)
    for c in generated['editing'].values():   # G 기획·초안: 정답 근거 없이 직전 회차·누설만 본다
        if c['family'] in ('plan', 'draft'):
            add('editing', f"v3-g:{c['family']}", c['id'], 'hp', c['episode'] - 1, c['episode'] - 1, c['request'] if c['family'] == 'plan' else c['plan'], [])
    for c in generated['review'].values():   # G 검수 95: 그 회차 초안을 검수하고 앞 회차까지 발행돼 있다
        if c.get('chara'):
            gold = _reference_spans(c['references'], lambda n: fx.episode(n)[1])
            latest = max(g[1] for g in gold)
            add('review', 'v3-g:timechara', c['id'], 'hp', latest + 1, latest, c['draft_change'], gold)
        elif c.get('role') == 'review':
            add('review', f"v3-s:relation-{c['family']}", c['id'], 'relations:review', c['episode'], 0, c['body'], [['relation', r['id']] for r in c['gold']])
        else:
            add('review', 'v3-g:contradiction', c['id'], 'hp', c['episode'], c['episode'] - 1, c['body'], [['card', t] for t in named_cards(c['reason'], titles)])
    for c in generated['world'].values():   # G 세계관 충돌 30(최신 시점 해리 포터 세계관) + S 관계 20. 보강(enrich)은 NovelBrain을 쓰지 않아 뺀다
        if c.get('family') == 'conflict':
            add('world', 'v3-g:conflict', c['id'], 'hp', BASIS, 0, CONFLICT.format(c['card'], c['body']), [['card', c['partner']]])
        elif c.get('role') == 'world':
            add('world', f"v3-s:relation-{c['family']}", c['id'], 'relations:world', c['episode'], 0, c['request'], [['relation', r['id']] for r in c['gold']])
    material, questions = ko_material()
    for q in questions:   # NovelBrain 한국어 샘플 51(원고 24·설정 14·미래 13)
        gold, work = _ko_gold(q, material), f"ko:{q['work']}"
        add('qa', f"ko:{q['kind']}", q['id'], work, q['episode'], max(map(int, material['works'][q['work']])), q['question'], gold)
        add('editing', f"ko:{q['kind']}", 'editing.' + q['id'], work, q['episode'], q['episode'], WRITE.format(q['question']), gold)
        if q['kind'] != 'known':
            add('world', f"ko:{q['kind']}", 'world.' + q['id'], work, q['episode'], 0, CHECK.format(q['question']), gold)
    return dict(out), material


def build(v3: Path, base: Fixtures, encoder) -> dict:
    """역할별 문항에 qa·editing의 검색 발췌를 붙인 세트 파일들 {Langfuse 키: 값}."""
    roles, material = cases(v3, base)
    bodies = {'hp': lambda: {n: base.episode(n)[1] for n in base.episodes()}}
    bodies |= {key: (lambda key=key: {r['number']: r['text'] for r in base.json(f'chara-sources/{key}/work.json')['episodes']}) for key in ('c01', 'c05')}
    bodies |= {f'ko:{t}': (lambda t=t: {int(n): '\n\n'.join(ps) for n, ps in material['works'][t].items()}) for t in material['works']}
    indexes = {}
    for role in ('qa', 'editing'):
        for case in roles[role]:
            if case['work'] not in indexes:
                indexes[case['work']] = Index(encoder, bodies[case['work']]())
            case['search'] = indexes[case['work']].search(case['query'], case['episode'])   # Content 검색 범위는 기준 회차까지
    for role in ('review', 'world'):
        for case in roles[role]:
            case['search'] = []
    return {f'novelbrain/{role}.json': roles[role] for role in novelbrain.ROLES} | {'novelbrain/ko.json': material}


def evaluate(fx: Fixtures, roles=novelbrain.ROLES) -> dict:
    """세트로 N을 돌려 역할·지표별 평균과 문항 묶음(group)별 평균(집계만, 문항 본문 없음)."""
    report = {}
    for role in roles:
        rows = frame(novelbrain.run('local', role, fx))
        groups = {c['id']: c['group'] for c in fx.json(f'novelbrain/{role}.json')}
        rows['group'] = rows['case'].map(groups)
        valued = rows[rows['status'].isin(['scored', 'product_failure'])]
        report[role] = {
            'cases': int(rows['case'].nunique()),
            'status': {k: int(v) for k, v in rows.groupby('status').size().items()},
            'metrics': {m: {'mean': round(float(g['value'].mean()), 4), 'n': len(g)} for m, g in valued.groupby('metric')},
            'groups': {grp: {m: {'mean': round(float(g['value'].mean()), 4), 'n': len(g)} for m, g in by.groupby('metric')}
                       for grp, by in valued.groupby('group')},
        }
    return report


def load(out: Path) -> dict:
    return {f'novelbrain/{p.name}': _json(p) for p in sorted((out / 'novelbrain').glob('*.json'))}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='NovelBrain 평가(N) 세트를 만들고 돌리고 올린다.')
    parser.add_argument('command', choices=('build', 'run', 'upload'))
    parser.add_argument('--out', type=Path, required=True)
    for name in ('--v3', '--hp', '--data'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--role', choices=novelbrain.ROLES)
    args = parser.parse_args(argv)
    if args.command == 'upload':
        return _upload(load(args.out))
    from v3_seed import collect
    base = Fixtures(collect(args.v3, args.hp, args.data))
    if args.command == 'build':
        from app.story_qa.service import get_encoder
        files = build(args.v3, base, get_encoder())
        (args.out / 'novelbrain').mkdir(parents=True, exist_ok=True)
        for key, value in files.items():
            (args.out / key).write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        print(json.dumps({key: {'items': len(value) if isinstance(value, list) else None,
                                'sha256': hashlib.sha256((args.out / key).read_bytes()).hexdigest()} for key, value in files.items()}, ensure_ascii=False, indent=1))
        return 0
    report = evaluate(Fixtures({**base.files, **load(args.out)}), [args.role] if args.role else novelbrain.ROLES)
    if not args.role:
        RESULTS.parent.mkdir(exist_ok=True)
        RESULTS.write_text(json.dumps(report, ensure_ascii=False, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    print(json.dumps({role: r['metrics'] for role, r in report.items()}, ensure_ascii=False, indent=1))
    return 0


def _upload(files: dict) -> int:
    from app import tracing
    from v3_seed import upload
    if not tracing.enabled():
        print('Langfuse 키(LANGFUSE_PUBLIC_KEY·SECRET_KEY)가 없어 올릴 수 없습니다.', file=sys.stderr)
        return 2
    upload(fixtures.items(files))
    print(json.dumps({'dataset': fixtures.DATASET, 'files': sorted(files)}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
