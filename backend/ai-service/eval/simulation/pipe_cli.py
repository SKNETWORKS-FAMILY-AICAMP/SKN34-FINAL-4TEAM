"""원문 → 세계관(전처리 ①) → 인물 시뮬레이션(②) 통합 평가 실행기. 설계·점수 정의·결과는 docs/evaluation/pipeline-eval.md.

    cd backend/ai-service     # 공개 세트 원문·문항(.data/orig)이 있어야 한다: 없으면 .data/orig를 평가 데이터 폴더로 심볼릭 링크한다
    uv run --locked --extra dev python eval/simulation/pipe_cli.py estimate --works m01 --limit 2    # ①·② 호출 수와 금액 어림(호출 0)
    set -a; . <키 파일>; set +a                                                                         # 이하 유료 명령: 같은 명령 안에서 불러온다(키 값은 출력하지 않는다)
    uv run --locked --extra dev python eval/simulation/pipe_cli.py build --works m01 --limit-usd 2      # ① 세계관(캐시에 없는 회차만 부른다)
    uv run --locked --extra dev python eval/simulation/pipe_cli.py run --works m01 --limit 2 --limit-usd 2    # ② 파이프라인 세계관과 손라벨 세계관(기준선)으로 같은 문항
    uv run --locked --extra dev python eval/simulation/pipe_cli.py report --works m01                   # results/pipeline-eval-<태그>.json(집계만) + 표

로컬 게이트웨이(--via ocx, 금액 0)로 작은 표본을 먼저 돌려 볼 수 있다: OPENAI_API_KEY=ocx OPENAI_MODEL=gpt-6-luna SIMULATION_ACT_MODEL=gpt-6-luna(act를 luna로 되돌린다, orig_cli와 같다).
  act만 서비스 기본 gpt-6.1-terra로 게이트웨이에 보내려면 SIMULATION_ACT_MODEL을 비우고 run --ocx-act(게이트웨이에 그 모델이 있어야 한다).
세 번째 세계관 v2(전처리 시제품 kt_world2, pipe_v2.py): build-v2로 만든 뒤 run·report --worlds pipeline,hand,v2. 세 세계관이 모두 채점까지 끝낸 공통 문항의 짝 비교(common)가 보고에 든다.
시작 때 Langfuse 키를 지워 원문이 Langfuse로 가지 않게 한다. OpenAI 호출은 별도 장부 .data/pipeline/cost-pipeline.jsonl(--limit-usd)로 센다.
"""

import argparse
import json
import os
from collections import Counter
from pathlib import Path

from orig_common import DATA, JUDGE, RESULTS  # noqa: I001  경로 설정(eval/novelbrain)이 아래 import보다 먼저여야 한다
from cost import CostLog
from llm import CallCapExceeded, usd_llm

import orig_cli as oc
import orig_judge
import orig_run as rn
import pipe_build as pb
import pipe_score as ps
import pipe_swap as swap
import pipe_v2 as v2
import pipe_world as pw
import sim_via
from pipe_world import find_character

PIPE = Path(os.environ.get('PIPELINE_EVAL_DATA') or DATA / 'pipeline')   # 세계관 캐시·실행 기록·장부(git 무시). 다른 곳에 두려면 PIPELINE_EVAL_DATA
CACHE, RUNS = PIPE / 'worlds', PIPE / 'runs'
COST_PIPE, COST_OCX = PIPE / 'cost-pipeline.jsonl', PIPE / 'cost-ocx.jsonl'   # OpenAI 장부(상한), ocx 장부(금액 0, 토큰만)
V2 = PIPE / 'v2'   # v2 세계관(전처리 시제품 kt_world2)의 결과·응답 캐시·장부(build-v2)
WORLDS = ('pipeline', 'hand', 'v2')   # 실행 기록 파일의 세계관 이름(run --worlds)
SETS = ('1', '3n', '3m')
EVALUATE = {'1': rn.evaluate_dialogue, '3n': rn.evaluate_narration, '3m': rn.evaluate_narration}
SUMMARIZE = {'1': rn.summarize_dialogue, '3n': rn.summarize_narration, '3m': rn.summarize_narration}
STATUS = {'world_failed': '작품 ① 실패', 'no_character': '화자 카드 없음', 'late_card': '카드가 기준 회차보다 늦게 생김', 'docs_missing': 'IDENTITY·SOUL 없음(운영이 시작 거절)'}
GAPS = {'IDENTITY': 'IDENTITY만', 'SOUL': 'SOUL만', 'IDENTITY+SOUL': '둘 다'}   # docs_missing 문항에서 빈 문서


# ---- 순수 부분 ----

def select_items(items: list[dict], works: set[str], limit: int | None) -> list[dict]:
    """고른 작품의 문항만, limit이 있으면 같은 간격으로 limit개, 기준 회차 순서로(세계관을 다시 만드는 일을 줄인다)."""
    items = [i for i in items if i['work'] in works]
    return sorted(oc.sample_of(items, limit) if limit else items, key=lambda i: (i['base'], i['id']))


def skipped_record(item: dict, reason: str) -> dict:
    """모델을 부르지 않고 건너뛴 문항의 기록(orig_run과 같은 모양이라 집계·짝 비교가 그대로 읽는다)."""
    return {**rn.blank(item, None), 'skipped': reason, 'grade': None, 'usage': []}


def evaluator(corpus, evaluate, pipeline: bool):
    """문항 하나를 돌리는 함수. 파이프라인 세계관은 못 돌리는 문항(corpus.status가 ok가 아님)을 이유와 함께 건너뛰고 세어 보고한다(숨기지 않는다)."""
    def run(item: dict) -> dict:
        if pipeline and (why := corpus.status(item)) != 'ok':
            return skipped_record(item, why)
        return evaluate(item)
    return run


def skipped_by(records: list[dict]) -> dict:
    return dict(Counter(r['skipped'] for r in records if r.get('skipped')))


def assemble(key: str, pipeline: list[dict], hand: list[dict], other: dict | None = None, v2: list[dict] | None = None) -> dict:
    """세트 하나의 세계관별 집계(orig_run의 기존 루브릭 집계)와, 손라벨 기록이 있으면 같은 문항의 짝 비교(후보 = 파이프라인, 기준선 = 손라벨).
    other({'pipeline': …, 'hand': …}, 다른 태그의 기록. 예: --reveal이 다른 실행)가 있으면 이 태그가 후보, other가 기준선인 짝 비교도 낸다:
    vsOther는 파이프라인끼리, vsOtherHand는 손라벨끼리(같은 조건을 두 번 돌린 차이 = 재현 잡음, 다른 비교가 이보다 커야 의미가 있다).
    v2(전처리 시제품 세계관의 기록)가 있으면 v2도 집계하고 같은 문항으로 짝 비교한다(v2VsHand·v2VsPipeline, 후보 = v2). common은 세계관들이 모두 채점까지 끝낸 공통 문항의 비교(three_way)다."""
    side = lambda records: {'summary': SUMMARIZE[key](records), 'skippedBy': skipped_by(records)}  # noqa: E731
    other = other or {}
    out = {'pipeline': side(pipeline), **({'hand': side(hand), 'vsHand': rn.compare_runs(key, hand, pipeline)} if hand else {}),
           **({'vsOther': rn.compare_runs(key, other['pipeline'], pipeline)} if other.get('pipeline') else {}),
           **({'vsOtherHand': rn.compare_runs(key, other['hand'], hand)} if other.get('hand') and hand else {})}
    if v2 and not pipeline:
        raise SystemExit('v2 기록과 함께 볼 pipeline 기록이 이 폴더에 없다: 세 세계관의 기록이 한 폴더에 있어야 보고한다(pipeline·hand 기록은 다른 태그 폴더에서 복사한다).')
    if v2:
        out |= {'v2': side(v2), 'v2VsPipeline': rn.compare_runs(key, pipeline, v2), **({'v2VsHand': rn.compare_runs(key, hand, v2)} if hand else {}),
                'common': three_way(key, {'pipeline': pipeline, 'hand': hand, 'v2': v2}, other)}
    return out


def three_way(key: str, runs: dict[str, list[dict]], other: dict | None = None) -> dict:
    """세계관 실행 기록들(기록이 없는 세계관은 뺀다)을 모두 채점까지 끝낸 공통 문항으로 좁혀 세계관별 평균(means)과 짝 비교(v2VsPipeline·v2VsHand·pipelineVsHand, 후보가 앞 이름)를 낸다.
    other(같은 조건을 두 번 돌린 다른 태그의 기록)가 있으면 같은 공통 문항에서 세계관마다 이 태그를 후보, 다른 태그를 기준선으로 짝 비교한다(noise: 세계관 사이 차이가 이보다 커야 의미가 있다)."""
    runs = {kind: records for kind, records in runs.items() if records}
    common = set.intersection(*({r['id'] for r in records if r.get('grade') and not r.get('error') and not r.get('skipped')} for records in runs.values()))
    kept = {kind: [r for r in records if r['id'] in common] for kind, records in runs.items()}
    pairs = {'v2VsPipeline': ('pipeline', 'v2'), 'v2VsHand': ('hand', 'v2'), 'pipelineVsHand': ('hand', 'pipeline')}
    noise = {kind: rn.compare_runs(key, [r for r in other[kind] if r['id'] in common], kept[kind]) for kind in kept if (other or {}).get(kind)}
    return {'n': len(common), 'means': {kind: SUMMARIZE[key](records) for kind, records in kept.items()},
            **{name: rn.compare_runs(key, kept[base], kept[cand]) for name, (base, cand) in pairs.items() if base in kept and cand in kept}, **({'noise': noise} if noise else {})}


def availability(statuses: dict[str, list[tuple[str, str]]]) -> tuple[dict, dict]:
    """세트마다 (작품, 문항 상태) 목록 → 세트별 상태 개수와 작품별 상태 개수. 표본이 아니라 세트 전체 문항이 파이프라인 세계관으로 돌 수 있는지(모델 호출 없음)."""
    works = sorted({w for rows in statuses.values() for w, _ in rows})
    return ({key: dict(Counter(s for _, s in rows)) for key, rows in statuses.items()},
            {w: {key: dict(Counter(s for x, s in rows if x == w)) for key, rows in statuses.items()} for w in works})


def gap_counts(corpus, rows: dict[str, list[dict]]) -> dict:
    """세트마다 docs_missing 문항의 빈 필수 문서 내역({'IDENTITY'·'SOUL'·'IDENTITY+SOUL': 문항 수}): 어느 문서가 시작을 막는지."""
    return {key: dict(Counter(corpus.gaps(i) for i in items if corpus.status(i) == 'docs_missing')) for key, items in rows.items()}


def soul_exposure(corpus, works: dict[str, dict], rows: dict[str, list[dict]], future=ps.soul_future) -> dict:
    """돌 수 있는 인물 문항(대사·독백)의 화자 SOUL에 기준 회차보다 뒤에서만 나온 줄이 얼마나 섞였나: {items, withFuture(그런 줄이 있는 문항), lines(SOUL 줄), futureLines}. 인물 문항이 없으면 {}.
    future(카드, 회차별 원문, 기준 회차) → (SOUL 줄 수, 뒤 줄 수)는 세계관마다 다르다(pipeline은 원문 인용 대조, v2는 줄이 처음 나온 회차 칸)."""
    total = Counter()
    for items in rows.values():
        for i in items:
            if i['kind'] == 'narration' or corpus.status(i) != 'ok':
                continue
            card = find_character(corpus.worlds[i['work']].payload.cards, i['speaker'])
            lines, later = future(card, {e['number']: e['text'] for e in works[i['work']]['episodes']}, i['base'])
            total.update(items=1, withFuture=bool(later), lines=lines, futureLines=later)
    return dict(total)


def ocx_keep(act: dict | None, ocx_act: bool) -> tuple[str, ...]:
    """--via ocx가 게이트웨이에 이름 그대로 보낼 모델. 기본은 게이트웨이 모델(gpt-6-luna) 하나라 act 모델이 OPENAI_MODEL과 같아야 하고(act가 None),
    --ocx-act면 OPENAI_MODEL과 다른 act 모델(SIMULATION_ACT_MODEL을 비운 서비스 기본 gpt-6.1-terra)을 그대로 보낸다. 게이트웨이에 없는 모델이면 호출이 실패한다."""
    if act and not ocx_act:
        raise SystemExit('--via ocx는 게이트웨이 모델(gpt-6-luna) 하나로 보낸다: act 모델이 OPENAI_MODEL과 다르면 쓰지 않는다(SIMULATION_ACT_MODEL=gpt-6-luna로 되돌린 뒤, 게이트웨이에 있는 서비스 기본 act 모델 그대로는 --ocx-act).')
    if ocx_act and not act:
        raise SystemExit('--ocx-act는 act 모델이 OPENAI_MODEL과 다를 때만 쓴다(SIMULATION_ACT_MODEL을 비워 서비스 기본 act 모델 gpt-6.1-terra로 둔다).')
    return (act['model'],) if act else ()


def check_v2_soul(config: dict | None, chosen: str) -> None:
    """report의 --v2-soul이 그 기록 폴더가 저장한 값과 다르면 멈춘다(점수는 저장된 설정이고 세계관 통계는 다른 설정인 보고서를 막는다). 저장된 값이 없으면(v2를 안 돌린 기록) 따지지 않는다."""
    if (saved := (config or {}).get('v2Soul', chosen)) != chosen:
        raise SystemExit(f'이 기록은 --v2-soul {saved}로 만들었다: report도 같은 값으로 쓴다(지금 {chosen}).')


def claim_run(folder: Path, meta: dict) -> None:
    """한 기록 폴더 = 한 설정. 처음이면 설정을 적고, 다른 설정으로 이어 받으려 하면 호출 전에 멈춘다(공개 회차·모델·채점이 섞인 기록을 막는다)."""
    path = folder / 'meta.json'
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(meta, ensure_ascii=False, sort_keys=True))
        return
    saved = json.loads(path.read_text())
    if 'recall' in meta and 'recall' not in saved:
        saved['recall'] = 'service'   # 이전 기본 검색 실행도 이어 받을 수 있다
    if diff := sorted(k for k in {*saved, *meta} if saved.get(k) != meta.get(k)):
        raise SystemExit(f"{folder.name}의 기존 기록은 설정이 다르다({', '.join(diff)}). --tag로 다른 이름을 쓴다.")


def people_of(cards: list, names: set[str]) -> list:
    """평가 인물 이름에 이어지는 인물 카드(카드마다 한 번)."""
    return list({c.key: c for n in sorted(names) if (c := find_character(cards, n))}.values())


def world_report(work: dict, built, names: set[str]) -> dict:
    """한 작품의 세계관 단·페르소나 단 보고(개수·비율, 원문·카드 본문 없음). names = 이 작품의 평가 문항에 나오는 인물 이름."""
    cards = built.payload.cards
    sources = {e['number']: e['text'] for e in work['episodes']}
    characters = [c for c in cards if c.cardType == 'character']   # 평가 문항에 안 나온 인물까지 모두: 문서 공백(SOUL 없음·IDENTITY 빔)의 기준선. identityEmpty는 줄이 없는 IDENTITY라 #839 전(이름으로 채움)·뒤(빈 문자열)가 같은 지표다
    return {'episodes': len(work['episodes']), 'cards': len(cards), 'characters': len(characters), 'soulEmpty': sum(not c.characterDocs.soul.strip() for c in characters),
            'identityEmpty': sum(not ps.LABEL.match(c.body) for c in characters), 'relations': len(built.payload.relations),
            'failures': [[n, code] for n, code in built.failures], 'extraction': ps.extraction_stats(built.extractions.values()),
            'coverage': ps.coverage(names, cards), 'persona': ps.persona_stats([(c, sources) for c in people_of(cards, names)])}


def world_section(entries: list[tuple[dict, object, set[str]]]) -> dict:
    """entries = [(작품, Built, 평가 인물 이름)] → 작품별 보고와, 작품을 합쳐 다시 센 합계(비율은 합친 개수로 다시 계산한다)."""
    per = {work['id']: world_report(work, built, names) for work, built, names in entries}
    pooled = [e for _, built, _ in entries for e in built.extractions.values()]
    pairs = [(c, {e['number']: e['text'] for e in work['episodes']}) for work, built, names in entries for c in people_of(built.payload.cards, names)]
    names, found = sum(r['coverage']['names'] for r in per.values()), sum(r['coverage']['found'] for r in per.values())
    return {'perWork': per, 'total': {'works': len(per), 'cards': sum(r['cards'] for r in per.values()), 'characters': sum(r['characters'] for r in per.values()),
                                      'soulEmpty': sum(r['soulEmpty'] for r in per.values()), 'identityEmpty': sum(r['identityEmpty'] for r in per.values()),
                                      'relations': sum(r['relations'] for r in per.values()), 'failures': sum(len(r['failures']) for r in per.values()),
                                      'extraction': ps.extraction_stats(pooled), 'coverage': {'names': names, 'found': found, 'rate': ps.ratio(found, names)},
                                      'persona': ps.persona_stats(pairs)}}


def pct(value) -> str:
    return '-' if value is None else f'{value:.1%}'


def pairs(comparison: dict) -> str:
    return ' · '.join(f"{m} {v['up']}↑{v['down']}↓{v['tie']}= (평균차 {v['meanDiff'] or 0:+.2f}, p={v['p']:.3f}, n={v['n']})" for m, v in comparison['metrics'].items())


def availability_lines(items: dict, gaps: dict, future: dict | None, world: str = '') -> list[str]:
    """문항 가용률·빈 문서 내역·SOUL 뒤 회차 노출을 한 줄씩. world(예: 'v2')가 있으면 표지를 붙인다."""
    out = [f"문항 {oc.NAMES[key]}{f'({world})' if world else ''}: " + ' · '.join(f'{STATUS.get(k, k)} {n}({pct(n / sum(counts.values()))})' for k, n in sorted(counts.items(), key=lambda kv: kv[0] != 'ok'))
           for key, counts in items.items()]
    out += [f"  없는 문서({oc.NAMES[key]}{f', {world}' if world else ''}): " + ' · '.join(f'{label} {counts[k]}' for k, label in GAPS.items() if k in counts) for key, counts in gaps.items() if counts]
    if future:
        out.append(f"  SOUL 뒤 회차 노출{f'({world})' if world else ''}: 돌 수 있는 인물 문항 {future['items']}개 중 {future['withFuture']}개({pct(ps.ratio(future['withFuture'], future['items']))})의 SOUL에 기준 회차보다 뒤에서만 나온 줄이 있다"
                   f"(SOUL 줄 {future['lines']}개 중 {future['futureLines']}개, {pct(ps.ratio(future['futureLines'], future['lines']))})")
    return out


def render(result: dict) -> str:
    """결과(report가 쓰는 JSON)를 사람이 읽는 표로."""
    total = result['world']['total']
    ex, persona = total['extraction'], total['persona']
    grounded = lambda *names: ps.ratio(sum(persona['docs'][n]['grounded'] for n in names), sum(persona['docs'][n]['lines'] for n in names))  # noqa: E731
    out = [f"[{result['tag']}] 작품 {total['works']}편 · 카드 {total['cards']}(인물 {total['characters']}) · 관계 {total['relations']} · 추출 실패 회차 {total['failures']}",
           f"인물 카드 {total['characters']}장 중 SOUL 없음 {total['soulEmpty']}장({pct(ps.ratio(total['soulEmpty'], total['characters']))}) · "
           f"IDENTITY 빔 {total['identityEmpty']}장({pct(ps.ratio(total['identityEmpty'], total['characters']))})",
           f"세계관: 인용 통과율 {pct(ex['quotePass'])} · 항목 통과율 {pct(ex['itemPass'])}(남은 {ex['kept']} / 제안 {ex['kept'] + ex['dropped']}) · "
           f"평가 인물 포함률 {pct(total['coverage']['rate'])}({total['coverage']['found']}/{total['coverage']['names']})",
           f"페르소나: 평가 인물 {persona['characters']}명 중 IDENTITY·SOUL이 줄로 있는 인물 {persona['ready']}명 · IDENTITY·SOUL 줄 원문 근거 {pct(grounded('identity', 'soul'))} · "
           f"이름 명시 {pct(ps.ratio(sum(persona['docs'][n]['named'] for n in ('identity', 'soul')), sum(persona['docs'][n]['lines'] for n in ('identity', 'soul'))))}"]
    out += availability_lines(result['items'], result.get('docGaps', {}), result.get('soulFuture'))
    if 'worldV2' in result:
        t = result['worldV2']['total']
        q, cov = t['extraction'], t['coverage']
        out += [f"[v2] 작품 {t['works']}편 · 카드 {t['cards']}(인물 {t['characters']}) · 관계 {t['relations']} · 실패한 호출 {t['failedCalls']}",
                f"인물 카드 {t['characters']}장 중 SOUL 없음 {t['soulEmpty']}장({pct(ps.ratio(t['soulEmpty'], t['characters']))}) · IDENTITY 빔 {t['identityEmpty']}장({pct(ps.ratio(t['identityEmpty'], t['characters']))})",
                f"세계관(v2): 인용 통과율 {pct(q['quotePass'])}(확인 {q['checked']}) · 평가 인물 포함률 {pct(cov['rate'])}({cov['found']}/{cov['names']}) · "
                f"평가 인물 {t['people']['characters']}명 중 IDENTITY·SOUL이 있는 인물 {t['people']['ready']}명", f"못 옮긴 것(v2): {t['lost']}",
                *availability_lines(result['itemsV2'], result.get('docGapsV2', {}), result.get('soulFutureV2'), 'v2')]
    for key, sides in result['simulation'].items():
        for kind in WORLDS:
            if kind in sides:
                s = sides[kind]['summary']
                scores = ' · '.join(f"{m} {s[m]['mean']:.2f}" for m in ('voice', 'intent', 'style', 'info') if m in s and s[m]['mean'] is not None)
                out.append(f"시뮬레이션 {oc.NAMES[key]} {kind}: 문항 {s['n']} · 건너뜀 {sides[kind]['skippedBy'] or 0} · 오류 {s['errors']} · 채점 실패 {s['failedJudge']} · {scores} · 시점 위반 {pct(s['leak']['rate'])}")
        for name, label in (('vsHand', '파이프라인 − 손라벨'), ('v2VsHand', 'v2 − 손라벨'), ('v2VsPipeline', 'v2 − 파이프라인'), ('vsOther', f"{result['tag']} − {result.get('vsTag')}"),
                            ('vsOtherHand', f"손라벨끼리 {result['tag']} − {result.get('vsTag')}")):
            if name in sides:
                out.append(f'    짝 비교({label}): ' + pairs(sides[name]))
        if common := sides.get('common'):
            for m in ('voice', 'intent', 'style', 'info'):
                if scores := {kind: s[m]['mean'] for kind, s in common['means'].items() if m in s and s[m]['mean'] is not None}:
                    out.append(f"  공통 문항 {common['n']}개 {m}: " + ' · '.join(f'{kind} {mean:.2f}' for kind, mean in scores.items()))
            out.append(f"  공통 문항 {common['n']}개 시점 위반: " + ' · '.join(f"{kind} {pct(s['leak']['rate'])}" for kind, s in common['means'].items()))
            out += [f'    공통 짝 비교({label}): ' + pairs(common[name]) for name, label in (('v2VsPipeline', 'v2 − 파이프라인'), ('v2VsHand', 'v2 − 손라벨'), ('pipelineVsHand', '파이프라인 − 손라벨')) if name in common]
            out += [f"    공통 재현 잡음({kind}, {result['tag']} − {result.get('vsTag')}): " + pairs(comparison) for kind, comparison in common.get('noise', {}).items()]
    return '\n'.join(out)


# ---- 명령 ----

def chosen_works(args) -> dict[str, dict]:
    """--works가 없으면 고른 세트에 문항이 있는 작품 전부."""
    ids = args.works.split(',') if args.works else None
    works = oc.load_works(None)
    if unknown := [i for i in ids or () if i not in works]:
        raise SystemExit(f"공개 세트에 없는 작품: {', '.join(unknown)}")
    have = {i['work'] for key in args.sets.split(',') for i in oc.load_items('public', key)}
    return {i: works[i] for i in (ids or sorted(works)) if ids or i in have}


def model_name() -> str:
    return os.environ.get('OPENAI_MODEL') or 'gpt-6-luna'


def load_worlds(works: dict[str, dict], reveal: str) -> tuple[dict, dict]:
    """캐시에서 작품마다 (Built, PipelineWorld)를 읽는다(모델 호출 없음). ①이 실패한 작품은 None이다. 캐시에 없으면 build를 먼저 하라고 멈춘다."""
    built, worlds = {}, {}
    for wid, work in works.items():
        try:
            built[wid] = pb.build_world(work, CACHE, model_name(), offline=True)
            worlds[wid] = pw.PipelineWorld(wid, built[wid].payload, built[wid].quotes, reveal)
        except pb.CacheMiss as miss:
            raise SystemExit(f'{miss}: 먼저 build를 실행한다.') from None
        except pb.WorldFailed:
            built[wid] = worlds[wid] = None
    return built, worlds


def load_v2_worlds(works: dict[str, dict], reveal: str, soul: str = 'all') -> dict[str, tuple]:
    """build-v2가 쓴 세계관을 작품마다 읽어 {작품: (PipelineWorld, 못 옮긴 것, V2 통계)}(모델 호출 없음). 없으면 build-v2를 먼저 하라고 멈춘다. soul은 pipe_v2.v2_payload의 SOUL 규칙(all·first)이다."""
    loaded = {}
    for wid in works:
        try:
            payload, lost, stats = v2.load_world(V2, wid, soul)
        except FileNotFoundError:
            raise SystemExit(f'{wid}의 v2 세계관이 없다: 먼저 build-v2를 실행한다.') from None
        loaded[wid] = (pw.PipelineWorld(f'{wid}-v2', payload, {}, reveal), lost, stats)
    return loaded


def cost_for(via: str):
    return sim_via.OcxCostLog(COST_OCX) if via == 'ocx' else CostLog(COST_PIPE)


def per_item(rows: dict) -> dict:
    return {key: row['usd'] / row['items'] for key, row in rows.items()}


def cmd_estimate(args) -> None:
    hand, works = oc.corpus_of('public'), chosen_works(args)
    sets, kinds = args.sets.split(','), args.worlds.split(',')
    act = oc.act_provider()
    rows, _ = oc.estimate(hand, sets, args.judge, None, folder='public', rate=oc.act_rate(act))
    one = pb.estimate_build(works, CACHE, model_name())
    print(f"① 세계관: 작품 {len(works)}편 · 추출 {one['extract']}회 · 정체 정리 {one['resolve']}회(캐시에 없는 것만) · 입력 {one['tokensIn']:,}토큰 · 출력 {one['tokensOut']:,}토큰(어림) · 예상 {one['usd']:.2f}달러")
    total, calls = one['usd'], 0
    for key, price in per_item(rows).items():
        n = len(select_items(oc.load_items('public', key), set(works), args.limit))
        total, calls = total + price * n * len(kinds), calls + n * len(kinds) * (2 if args.judge == 'openai' else 1)
        print(f"② {oc.NAMES[key]}: 문항 {n} × 세계관 {len(kinds)}({args.worlds}) · 입력 평균 {rows[key]['meanChars']:,}자 · 문항당 약 {price:.4f}달러")
    print(f"합계 약 {total:.2f}달러(모델 호출 약 {one['extract'] + one['resolve'] + calls}회, 채점 {args.judge}) / 상한 {args.limit_usd:.2f}달러" + (' — 상한을 넘는다' if total > args.limit_usd else '')
          + (f" · act는 {act['provider']} {act['model']} 단가" if act else ''))


def cmd_build(args) -> None:
    oc.need_openai()
    oc.no_langfuse()
    works, cost = chosen_works(args), cost_for(args.via)
    one = pb.estimate_build(works, CACHE, model_name())
    print(f"작품 {len(works)}편 · 추출 {one['extract']}회 · 정체 정리 {one['resolve']}회 · 예상 {one['usd']:.2f}달러 · 장부 {cost.spent():.3f}달러 / 상한 {args.limit_usd:.2f}달러", flush=True)
    if args.via == 'openai' and cost.spent() + one['usd'] > args.limit_usd:
        raise SystemExit('예상 금액이 남은 상한을 넘어 호출 없이 멈춘다.')
    pb.install(args.via, cost, args.limit_usd, reserve=args.workers * pb.CALL_MAX_USD)
    for wid, work in works.items():
        try:
            built = pb.build_world(work, CACHE, model_name(), workers=args.workers)
        except pb.WorldFailed as error:
            print(f'{wid}: 세계관 실패 {error}', flush=True)
            continue
        ex = ps.extraction_stats(built.extractions.values())
        print(f"{wid}: 회차 {len(work['episodes'])}(실패 {len(built.failures)}) · 카드 {len(built.payload.cards)} · 관계 {len(built.payload.relations)} · 인용 통과 {pct(ex['quotePass'])} · 모델 호출 {built.calls} · 장부 {cost.spent():.3f}달러", flush=True)


def cmd_build_v2(args) -> None:
    oc.no_langfuse()
    works = chosen_works(args)
    print(f"v2 세계관(전처리 시제품 kt_world2): 작품 {len(works)}편 · 회차 {sum(len(w['episodes']) for w in works.values())}개 · {v2.GEN['gen_model']}@{v2.GEN['gen_effort']}(ocx) · 동시 {args.workers} · "
          f"장부 상한 {args.limit_usd:.2f}달러(정가 환산) · 결과 {V2}", flush=True)
    v2.build(works, V2, workers=args.workers, limit_usd=args.limit_usd)


def cmd_run(args) -> None:
    oc.need_openai()
    oc.no_langfuse()
    sets, kinds = args.sets.split(','), args.worlds.split(',')
    act = oc.act_provider()   # act가 OPENAI_MODEL이 아닌 모델(서비스 기본 gpt-6.1-terra)이면 기록에 밝히고 그 단가로 센다
    if args.via == 'ocx':
        sim_via.use_ocx(keep=ocx_keep(act, args.ocx_act))
    swap.install(args.recall)
    cost, hand, works = cost_for(args.via), oc.corpus_of('public'), chosen_works(args)
    corpora = {'pipeline': pw.PipelineCorpus(hand, load_worlds(works, args.reveal)[1])} if 'pipeline' in kinds or kinds == ['hand'] else {}   # 손라벨은 파이프라인 계열 세계관 중 하나라도 돌 수 있는 문항만 돈다(--worlds hand뿐이면 pipeline 기준)
    if 'v2' in kinds:
        corpora['v2'] = pw.PipelineCorpus(hand, {wid: world for wid, (world, _, _) in load_v2_worlds(works, args.reveal, args.v2_soul).items()})
    rows, _ = oc.estimate(hand, sets, args.judge, None, folder='public', rate=oc.act_rate(act))
    prices = per_item(rows)
    picked = {key: select_items(oc.load_items('public', key), set(works), args.limit) for key in sets if key in rows}
    total = sum(prices[key] * len(items) * len(kinds) for key, items in picked.items())
    print(f"문항 {sum(len(v) for v in picked.values())}개 × 세계관 {len(kinds)} · 예상 {total:.2f}달러 · 장부 {cost.spent():.3f}달러 / 상한 {args.limit_usd:.2f}달러", flush=True)
    if args.via == 'openai' and cost.spent() + total > args.limit_usd:
        raise SystemExit('예상 금액이 남은 상한을 넘어 호출 없이 멈춘다.')
    folder = RUNS / args.tag
    meta = {'via': args.via, 'judge': args.judge, 'judgeModel': args.judge_model, 'reveal': args.reveal, 'act': act, 'model': model_name(),
            'recall': args.recall, **({'allHand': True} if args.all_hand else {}), **({'v2Soul': args.v2_soul} if 'v2' in kinds else {})}
    claim_run(folder, meta)
    if args.reuse_tag:
        if args.recall != 'proposed':
            raise SystemExit('--reuse-tag는 proposed 검색에서만 쓴다.')
        prior = json.loads((RUNS / args.reuse_tag / 'meta.json').read_text())
        if prior.get('recall', 'service') != 'service' or {k: v for k, v in prior.items() if k != 'recall'} != {k: v for k, v in meta.items() if k != 'recall'}:
            raise SystemExit('재사용할 실행의 검색 외 설정이 현재 실행과 다르다.')
    if args.all_hand and args.via == 'ocx':
        cost = sim_via.OcxCostLog(folder / 'cost-ocx.jsonl')
    grader = orig_judge.grader_name(args.judge_model)
    cost_path = folder / 'cost-ocx.jsonl' if args.all_hand and args.via == 'ocx' else COST_OCX
    judge_llm = (sim_via.ocx_llm(PIPE / f'cache-judge-{grader}', cost_path, args.judge_model) if args.judge == 'ocx' else usd_llm(PIPE / 'cache-judge-openai', COST_PIPE, args.limit_usd))
    for key, items in picked.items():
        runnable = [i for i in items if any(c.status(i) == 'ok' for c in corpora.values())]
        for kind in kinds:
            corpus = corpora.get(kind)   # 손라벨(hand)은 없다
            via = {'sut': args.via, 'judge': args.judge, 'judgeModel': args.judge_model, 'world': kind, 'recall': args.recall, **({'act': act} if act and key == '1' else {})}
            previous = rn.load_done(rn.run_path(RUNS / args.reuse_tag, key, kind)) if args.reuse_tag else {}

            def evaluate(item, k=key, s=corpus or hand, v=via, n=kind, previous=previous):
                inspected = swap.inspect_input(k, item, s)
                record = swap.reused(previous.get(item['id']), inspected, args.reuse_tag) if args.reuse_tag else None
                if record is None:
                    record = EVALUATE[k](item, s, judge_llm, cost, None, n)
                    record['inputTokens'] = next((c.get('inputTokens') for c in record.get('usage', []) if c['name'] in ('act', 'narrate')), None)
                return {**record, **inspected, 'recall': args.recall, 'via': v}

            evaluate_one = evaluator(corpus, evaluate, corpus is not None)
            wrapped = lambda item: {**evaluate_one(item), 'recall': args.recall}  # noqa: E731
            records = rn.run_items(items if corpus or args.all_hand else runnable, wrapped, cost, args.limit_usd, args.workers, rn.run_path(folder, key, kind), rows[key]['itemMaxUsd'])
            print(f"{oc.NAMES[key]} {kind} 끝: {len(records)}문항 · 건너뜀 {skipped_by(records) or 0} · 장부 {cost.spent():.3f}달러 / 상한 {args.limit_usd:.2f}달러", flush=True)


def cmd_report(args) -> None:
    works, hand = chosen_works(args), oc.corpus_of('public')
    built, worlds = load_worlds(works, args.reveal)
    corpus, folder, sets = pw.PipelineCorpus(hand, worlds), RUNS / args.tag, args.sets.split(',')
    every = {key: [i for i in oc.load_items('public', key) if i['work'] in works] for key in sets}
    names = lambda w: {name for items in every.values() for i in items if i['work'] == w for name in i['ids']}  # noqa: E731  작품 w의 평가 문항에 나오는 인물 이름
    entries = [(works[w], b, names(w)) for w, b in built.items() if b]
    items, items_by_work = availability({key: [(i['work'], corpus.status(i)) for i in rows] for key, rows in every.items()})
    config = json.loads((folder / 'meta.json').read_text()) if (folder / 'meta.json').exists() else None
    if 'v2' in args.worlds.split(','):
        check_v2_soul(config, args.v2_soul)
    result = {'tag': args.tag, 'vsTag': args.vs_tag, 'config': config, 'works': sorted(works),
              'world': world_section(entries), 'items': items, 'itemsByWork': items_by_work, 'docGaps': gap_counts(corpus, every), 'soulFuture': soul_exposure(corpus, works, every), 'simulation': {}}
    if 'v2' in args.worlds.split(','):
        loaded = load_v2_worlds(works, args.reveal, args.v2_soul)
        corpus_v2 = pw.PipelineCorpus(hand, {wid: world for wid, (world, _, _) in loaded.items()})
        items_v2, by_work_v2 = availability({key: [(i['work'], corpus_v2.status(i)) for i in rows] for key, rows in every.items()})
        result |= {'worldV2': v2.world_section([(works[wid], world.payload, stats, names(wid), lost) for wid, (world, lost, stats) in loaded.items()]), 'itemsV2': items_v2, 'itemsByWorkV2': by_work_v2,
                   'docGapsV2': gap_counts(corpus_v2, every), 'soulFutureV2': soul_exposure(corpus_v2, works, every, lambda card, sources, base: v2.soul_future(card, base))}
    for key in sets:
        done = {kind: list(rn.load_done(rn.run_path(folder, key, kind)).values()) for kind in WORLDS}
        other = {kind: list(rn.load_done(rn.run_path(RUNS / args.vs_tag, key, kind)).values()) for kind in WORLDS} if args.vs_tag else None
        if done['pipeline'] or done['v2']:
            result['simulation'][key] = assemble(key, done['pipeline'], done['hand'], other, done['v2'])
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f'pipeline-eval-{args.tag}.json'
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    print(render(result))
    print(f'→ {path.name}')


def cmd_report_swap(args) -> None:
    """세 검색 실행을 세계관·세트별로 짝지은 집계만 저장한다."""
    tags = {'service': args.base_tag, 'proposed': args.candidate_tag, 'service-b': args.noise_tag}
    folders = {kind: RUNS / tag for kind, tag in tags.items()}
    configs = {kind: json.loads((folder / 'meta.json').read_text()) for kind, folder in folders.items()}
    if [configs[k].get('recall', 'service') for k in tags] != ['service', 'proposed', 'service']:
        raise SystemExit('세 기록의 검색 설정이 service/proposed/service가 아니다.')
    comparable = [{k: v for k, v in config.items() if k != 'recall'} for config in configs.values()]
    if not all(config == comparable[0] for config in comparable):
        raise SystemExit('검색 외 실행 설정이 같지 않다.')
    results = {'tags': tags, 'configs': configs, 'sets': {}, 'cost': {},
               'priceNote': 'USD/백만 토큰, 캐시 할인 없이 환산. gpt-6.2-sol 단가는 미확인으로 terra의 10배 가정. 실지출 0.',
               'inputNote': '해시는 agent의 user JSON 전체, 회상 종류와 Jaccard는 조회 결과 전체 기준. leak으로 건너뛴 입력도 포함.',
               'noiseNote': '잡음은 proposed와 service가 모두 채점된 문항으로 제한하고 changedOnly는 그중 입력이 달라진 문항만 사용.'}
    for kind, folder in folders.items():
        read = lambda name: [json.loads(line) for line in (folder / name).read_text().splitlines()] if (folder / name).exists() else []  # noqa: E731
        calls = [call for key in SETS for world in WORLDS
                 for record in rn.load_done(rn.run_path(folder, key, world)).values() for call in record.get('usage', [])]
        results['cost'][kind] = swap.cost_summary(read('cost-ocx.jsonl'), read('calls.jsonl'), calls)
    for key in args.sets.split(','):
        expected = len(oc.load_items('public', key))
        results['sets'][key] = {}
        for world in args.worlds.split(','):
            rows = {kind: list(rn.load_done(rn.run_path(folder, key, world)).values()) for kind, folder in folders.items()}
            changed = swap.changed_ids(rows['service'], rows['proposed'])
            graded = [{r['id'] for r in rows[kind] if r.get('grade') and not r.get('skipped') and not r.get('error')}
                      for kind in ('service', 'proposed')]
            results['sets'][key][world] = {
                'conditions': {kind: swap.condition(key, records, expected) for kind, records in rows.items()},
                'proposedMinusService': swap.compare(key, rows['service'], rows['proposed']),
                'serviceBMinusService': swap.compare(key, rows['service'], rows['service-b'], changed_subset=changed, paired_subset=graded[0] & graded[1]),
            }
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f'pipeline-eval-{args.candidate_tag}.json'
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2, sort_keys=True))
    print(f'→ {path.name}')


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(description='원문 → 세계관 → 인물 시뮬레이션 통합 평가(공개 세트)')
    sub = top.add_subparsers(dest='command', required=True)
    for name, handler, help_ in (('estimate', cmd_estimate, '호출 수·금액 어림(호출 없음)'), ('build', cmd_build, '① 세계관 만들기(모델 호출, 캐시)'),
                                 ('build-v2', cmd_build_v2, '① v2 세계관 만들기(전처리 시제품 kt_world2, ocx 모델 호출, 캐시)'),
                                 ('run', cmd_run, '② 시뮬레이션 문항 실행(모델 호출, 세계관은 캐시에서)'), ('report', cmd_report, '3단 점수 표와 results/pipeline-eval-<태그>.json(호출 없음)'),
                                 ('report-swap', cmd_report_swap, '세 검색 실행의 짝 비교 집계(호출 없음)')):
        p = sub.add_parser(name, help=help_)
        p.set_defaults(handler=handler)
        if name != 'report-swap':
            p.add_argument('--works', default=None, help='작품 id(쉼표, 기본: 고른 세트에 문항이 있는 작품 전부)')
        p.add_argument('--sets', default=','.join(SETS), help='세트(쉼표): 1 대사 · 3n 나레이션 · 3m 독백')
        if name not in ('report', 'report-swap'):
            p.add_argument('--limit-usd', type=float, default=5.0, help='pipeline 장부 누적 상한(달러, OpenAI 경로)')
        if name in ('run', 'report'):
            p.add_argument('--v2-soul', choices=('all', 'first'), default='all', help='v2 세계관의 SOUL: all = 모든 회차 칸의 성격·말투 줄을 쌓는다(기본), first = 첫 등장 회차 칸의 줄만(뒤 회차 노출 민감도 실험)')
            p.add_argument('--tag', default='run', help='실행 기록 이름(설정이 다르면 다른 이름)')
            p.add_argument('--reveal', choices=('none', 'first'), default='none', help='카드 공개 회차: none = Content 자동 적재 그대로, first = 작가가 첫 등장 회차를 공개 회차로 정한 경우')
        if name in ('estimate', 'run', 'report'):
            p.add_argument('--worlds', default='pipeline,hand', help='pipeline(① 결과) · hand(손라벨 기준선) · v2(전처리 시제품, build-v2 뒤), 쉼표')
        if name in ('estimate', 'run'):
            p.add_argument('--limit', type=int, default=None, help='세트마다 같은 간격으로 N문항만')
            p.add_argument('--judge', choices=('openai', 'ocx'), default='ocx', help='채점 경로(ocx는 금액 0)')
        if name in ('build', 'run'):
            p.add_argument('--via', choices=('openai', 'ocx'), default='openai', help='모델 호출 경로(ocx = 로컬 게이트웨이, 금액 0, gpt-6-luna)')
            p.add_argument('--workers', type=int, default=4 if name == 'build' else 6)
        if name == 'build-v2':
            p.add_argument('--workers', type=int, default=8, help='동시 호출 수(게이트웨이 동시 한도 합계 8 이하)')
        if name == 'run':
            p.add_argument('--judge-model', default=JUDGE, help='ocx 채점 모델(기본 gpt-6.2-sol)')
            p.add_argument('--ocx-act', action='store_true', help='--via ocx에서 act를 OPENAI_MODEL이 아닌 서비스 기본 모델(gpt-6.1-terra, SIMULATION_ACT_MODEL을 비운다)로 게이트웨이에 보낸다')
            p.add_argument('--recall', choices=('service', 'proposed'), default='service', help='평가 프로세스에서만 서비스 검색 또는 권고 검색을 쓴다')
            p.add_argument('--reuse-tag', default=None, help='proposed에서 입력 해시가 같은 서비스 실행의 응답과 채점을 재사용한다')
            p.add_argument('--all-hand', action='store_true', help='손라벨을 다른 세계관의 가용성과 무관하게 전체 문항으로 평가한다')
        if name == 'report':
            p.add_argument('--vs-tag', default=None, help='다른 태그의 기록과 같은 문항 짝 비교(예: --reveal이 다른 실행): 파이프라인끼리와 손라벨끼리(재현 잡음). 이 태그가 후보, 그 태그가 기준선')
        if name == 'report-swap':
            p.add_argument('--worlds', default='v2,hand')
            p.add_argument('--base-tag', default='nbswap-service')
            p.add_argument('--candidate-tag', default='nbswap-proposed')
            p.add_argument('--noise-tag', default='nbswap-service-b')
    return top


def main(argv=None) -> None:
    args = parser().parse_args(argv)
    try:
        args.handler(args)
    except CallCapExceeded as stop:
        raise SystemExit(f'{stop} 끝낸 것은 캐시·기록에 남았다: 같은 명령으로 이어 받는다.') from None


if __name__ == '__main__':
    main()
