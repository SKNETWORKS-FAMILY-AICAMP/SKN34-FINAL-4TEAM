"""통합 평가의 세 번째 세계관 v2(평가 전용): 전처리 시제품(eval/novelbrain/ko_timechara/kt_world2)이 만든 세계관을 pipe_world가 읽는 LoadPayload로 바꿔,
기존 pipeline 세계관과 같은 service.world_from 입력 모양(pipe_world.read_at)으로 시뮬레이션에 넣는다. 서비스 코드(app/**)는 바꾸지 않는다.

옮기는 규칙(가장 단순하게, 서비스가 읽는 필드로 옮길 수 있는 만큼):
- 카드: 종류·제목·별칭(world['aliases'])·본문(인물은 IDENTITY, 그 밖은 정의·사건 글)·첫 등장 회차(= V2의 공개 회차). 서비스 적재 유형에 없는 '능력'은 규칙으로 옮긴다(필터는 둘을 같게 본다).
- 인물 문서: V2의 회차 칸(episodes[n])을 회차별 기억(characterDocs.episodes)에 글자 그대로 옮긴다. V2는 SOUL·GOAL을 따로 두지 않으므로(뒤 회차의 성격이 앞 회차로 새지 않게) 운영이 필수로 보는 SOUL은
  모든 회차 칸의 [성격]·[말투] 줄을 앞 회차부터 쌓아(같은 줄은 한 번, 문서 한도 안) 만들고, GOAL은 첫 등장 회차 칸의 [목표] 줄이다(pipeline의 #839 SOUL 누적·첫 회차 GOAL과 같은 규칙이라 같은 한계가 있다: soul_future).
- 관계: 인물 사이·인물 → 사건('겪음'·'들음')·대상 → 사건('관련')을 시작 회차(when)와 함께 일반 관계로 옮긴다(사건 카드와 인물의 연결).
- 못 옮기는 것(lost에 센다): 「동일 인물」 관계(서비스는 작가가 승인해야 만든다: read_at의 identity는 비어 있다), 인물이 아닌 카드의 회차 칸(서비스는 인물 카드의 회차 문서만 읽는다), 능력 카드 종류.
"""

import json
from collections import Counter
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from orig_common import SEED  # noqa: F401,I001  경로 설정(eval/novelbrain·ko_timechara)이 아래 import보다 먼저여야 한다
import kt_exec
import kt_world2 as kw2
from batch import SyncExecutor

from app.manuscript_extraction.models import Card, CharacterDocs, LoadPayload, Relation
from pipe_score import coverage
from pipe_world import find_character

NAME = 'v2w'   # kt_world2 결과 이름: <root>/works/<작품>/<NAME>.json·<NAME>_stats.json, 응답 캐시 <root>/cache-<NAME>, 장부 <root>/cost-<NAME>.jsonl
GEN = {'gen_model': 'gpt-6-luna', 'gen_effort': 'low', 'step_llms': ('learn=gpt-6-luna@high',)}   # 기존 V2 설정 그대로(README의 sv-final): 들음 단계만 high
QUOTES = {'event': 'event_quote', 'relation': 'relation_quote', 'learn': 'learn_quote', 'speech': 'speech_quote'}   # 원문 대조를 거친 모델 출력(통계 칸 <접두어>_checked·_ok)
LOST = ('abilityAsRule', 'identityLinks', 'cellsOfOtherCards')


def _lines(cell: str, *labels: str) -> list[str]:
    return [line for line in cell.split(chr(10)) if line.startswith(labels)]


def v2_payload(world: dict, soul: str = 'all') -> tuple[LoadPayload, dict]:
    """kt_world2 세계관(save_world가 쓴 JSON dict)을 LoadPayload로 바꾼다(규칙은 모듈 설명). 두 번째 값은 못 옮긴 것의 개수(lost)다.
    soul = 'all'(기본)이면 SOUL이 모든 회차 칸의 [성격]·[말투] 줄을 쌓고, 'first'면 첫 등장 회차 칸의 줄만 담는다(뒤 회차에 드러난 성격이 새지 않는 민감도 실험; 뒤 줄은 그 회차 기억에만 있다)."""
    lost = dict.fromkeys(LOST, 0)
    cards = []
    for c in world['cards']:
        kind, docs = c['cardType'], None
        if kind == 'ability':
            kind, lost['abilityAsRule'] = 'rule', lost['abilityAsRule'] + 1
        if kind == 'character':
            cells = {int(n): text for n, text in c['episodes'].items()}
            seen = sorted(cells) if soul == 'all' else [n for n in cells if n == c['revealFromEpisode']]
            traits = chr(10).join(kw2._fit(line for n in seen for line in _lines(cells[n], '[성격] ', '[말투] ')))
            docs = CharacterDocs(soul=traits, goal=chr(10).join(_lines(cells.get(c['revealFromEpisode'], ''), '[목표] ')), episodes={f'{n:02d}': text for n, text in sorted(cells.items())})
        else:
            lost['cellsOfOtherCards'] += len(c['episodes'])
        cards.append(Card(key=c['id'], cardType=kind, title=c['title'], aliases=world['aliases'].get(c['id'], []), body=c['text'], firstEpisode=c['revealFromEpisode'], characterDocs=docs))
    relations = []
    for r in world['relations']:
        if r.get('category') == 'identity':
            lost['identityLinks'] += 1
        else:
            relations.append(Relation(fromKey=r['source'], toKey=r['target'], label=r['label'], fromEpisode=world['when'][r['id']]))
    return LoadPayload(cards=cards, relations=relations), lost


def soul_future(card: Card, base: int) -> tuple[int, int]:
    """(SOUL 줄 수, 그중 처음 나온 회차 칸이 base화보다 뒤인 줄 수). SOUL은 회차 칸의 줄을 앞 회차부터 쌓은 것이라 줄이 처음 나온 칸이 그 줄의 회차다:
    기준 회차 시점의 인물에 뒤 회차에 드러난 성격·말투가 섞인 크기(pipe_score.soul_future의 V2판, 줄이 원문 인용이 아니라 요약이라 칸으로 센다)."""
    docs = card.characterDocs
    first: dict[str, int] = {}
    for n, text in sorted(docs.episodes.items(), key=lambda item: int(item[0])):
        for line in text.split(chr(10)):
            first.setdefault(line, int(n))
    lines = [line for line in docs.soul.split(chr(10)) if line]
    return len(lines), sum(first[line] > base for line in lines)


def quote_stats(counts: dict) -> dict:
    """V2가 원문 대조를 거친 인용(사건·관계·들음·말투 대사)의 통과율 = 원문과 글자 그대로 맞은 인용 ÷ 확인한 인용. pipeline의 인용 통과율(제안 항목 중 인용·이름 불일치로 빠진 항목을 뺀 비율)과 분모가 다르다."""
    kinds = {kind: {'checked': counts.get(f'{prefix}_checked', 0), 'ok': counts.get(f'{prefix}_ok', 0)} for kind, prefix in QUOTES.items()}
    checked, ok = sum(k['checked'] for k in kinds.values()), sum(k['ok'] for k in kinds.values())
    return {'checked': checked, 'ok': ok, 'quotePass': ok / checked if checked else None, 'kinds': kinds}


def failed_calls(stats: dict) -> int:
    """V2가 끝내 실패한 모델 호출 수(회차 단계·합치기·들음·다듬기). 실패한 호출의 결과는 세계관에 빠진다(재시도는 같은 명령을 다시 돌릴 때)."""
    return sum(stats['failed'].values()) + stats['merge']['failed'] + stats['learn']['failed'] + sum(stats.get('refine', {}).get('failed', {}).values())


def world_report(payload: LoadPayload, stats: dict, names: set[str], lost: dict) -> dict:
    """한 작품의 세계관 단 보고(개수·비율, 원문 없음; pipe_cli.world_report와 같은 칸). IDENTITY 빔은 본문이 빈 인물 카드, SOUL 없음은 SOUL이 빈 인물 카드(운영 필수 문서 규칙 _filled와 같다)다.
    people은 평가 문항에 나오는 인물 중 이름으로 이은 카드의 수와 IDENTITY·SOUL이 모두 있는 수(ready)다. names = 이 작품의 평가 문항에 나오는 인물 이름."""
    characters = [c for c in payload.cards if c.cardType == 'character']
    people = list({c.key: c for n in sorted(names) if (c := find_character(payload.cards, n))}.values())
    return {'episodes': stats['episodes'], 'cards': len(payload.cards), 'cardTypes': dict(Counter(c.cardType for c in payload.cards)), 'characters': len(characters),
            'soulEmpty': sum(not c.characterDocs.soul.strip() for c in characters), 'identityEmpty': sum(not c.body.strip() for c in characters), 'relations': len(payload.relations),
            'failedCalls': failed_calls(stats), 'extraction': quote_stats(stats['counts']), 'coverage': coverage(names, payload.cards),
            'people': {'characters': len(people), 'ready': sum(bool(c.body.strip() and c.characterDocs.soul.strip()) for c in people)}, 'lost': lost}


def world_section(entries: list[tuple[dict, LoadPayload, dict, set[str], dict]]) -> dict:
    """entries = [(작품, payload, 통계, 평가 인물 이름, lost)] → 작품별 보고와, 작품을 합쳐 다시 센 합계(비율은 합친 개수로 다시 계산한다)."""
    per = {work['id']: world_report(payload, stats, names, lost) for work, payload, stats, names, lost in entries}
    pooled = Counter()
    for _, _, stats, _, _ in entries:
        pooled.update(stats['counts'])
    names, found = sum(r['coverage']['names'] for r in per.values()), sum(r['coverage']['found'] for r in per.values())
    add = lambda key: sum(r[key] for r in per.values())  # noqa: E731
    return {'perWork': per, 'total': {'works': len(per), 'episodes': add('episodes'), 'cards': add('cards'), 'characters': add('characters'), 'soulEmpty': add('soulEmpty'),
                                      'identityEmpty': add('identityEmpty'), 'relations': add('relations'), 'failedCalls': add('failedCalls'), 'extraction': quote_stats(pooled),
                                      'coverage': {'names': names, 'found': found, 'rate': found / names if names else None},
                                      'people': {k: sum(r['people'][k] for r in per.values()) for k in ('characters', 'ready')}, 'lost': {k: sum(r['lost'][k] for r in per.values()) for k in LOST}}}


def load_world(root: Path, wid: str, soul: str = 'all') -> tuple[LoadPayload, dict, dict]:
    """build가 쓴 <root>/works/<작품>/의 세계관과 통계를 읽어 (payload, lost, 통계). 파일이 없으면 FileNotFoundError다. soul은 v2_payload의 SOUL 규칙이다."""
    folder = Path(root) / 'works' / wid
    payload, lost = v2_payload(json.loads((folder / f'{NAME}.json').read_text(encoding='utf-8')), soul)
    return payload, lost, json.loads((folder / f'{NAME}_stats.json').read_text(encoding='utf-8'))


def build(works: dict[str, dict], root: Path, *, workers: int, limit_usd: float) -> None:
    """kt_world2.run을 공개 세트 작품(회차 원문 works[id]['episodes'])·새 폴더(root)로 돌린다: 모델·강도는 GEN(기존 V2 설정 그대로, ⑦ 다듬기 포함).
    결과(회차 기록·합치기·들음·다듬기·세계관·통계)는 root/works/<작품>/에, 응답 캐시·장부는 root에 쌓여 KoTimeChara 산출물(.data/ko_timechara)을 건드리지 않는다.
    같은 명령을 다시 돌리면 캐시로 호출 없이 이어 받는다. workers = 동시 호출 수(kt_world2 기본은 12)."""
    pick = lambda ids: {i: works[i] for i in ids} if ids else works  # noqa: E731
    with ExitStack() as stack:
        for target, name, value in ((kw2, 'KT', root), (kt_exec, 'KT', root), (kw2, 'load_works', pick), (kw2, 'make_executor', lambda llm, mode: SyncExecutor(llm, workers))):
            stack.enter_context(patch.object(target, name, value))
        kw2.run(sorted(works), name=NAME, limit_usd=limit_usd, refine=True, tighten=False, **GEN)
