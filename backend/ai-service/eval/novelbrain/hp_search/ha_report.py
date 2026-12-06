"""답변과 검색 근거의 같은 문항을 집계한다."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from ha_run import CONFIGS as BASE_CONFIGS, DATA_DIR, GUARD, check_source
from ha_diagnose import diagnosis_current, make_payload
from ha_metrics import agreement_stats, cluster_interval, cluster_sign_test, cross_tab, holm, paired, summarize
from ha_extend import CONFIGS as EXTRA_CONFIGS, FROZEN_SHA256, ensure_a1_manifest
from ha_special import CONFIGS as SPECIAL_CONFIGS, VERDICT_VERSION
from hs_core import dev_test_split, exposure, score_ref, writer_ref
from hs_prepare import OUT, read_jsonl
from hs_select import scoring_gold
from run_timechara import WEIGHTS
from timechara import chapter_tuple

RESULT = Path(__file__).resolve().parents[1] / 'results' / 'hp-answer-eval.json'
REPORT = RESULT.with_suffix('.md')
CONFIGS = (*BASE_CONFIGS, *SPECIAL_CONFIGS, *EXTRA_CONFIGS)
MAIN_CONFIGS = (*BASE_CONFIGS, 'oracle', 'link_bm25+verdict', 'link_bm25_nofilter', *EXTRA_CONFIGS)
PAIRS = (('link_bm25', 'current'), ('link_bm25+guard', 'link_bm25'),
         ('link_bm25+verdict', 'link_bm25'), ('link_bm25_nofilter', 'link_bm25'),
         ('a1-b0', 'current'), ('a1-recency05', 'current'), ('a1-b0+guard', 'a1-b0'),
         ('a1-b0+verdict', 'a1-b0'), ('oracle', 'link_bm25'), ('link_bm25', 'none'),
         ('oracle', 'none'), ('current+repeat', 'current'), ('none_english', 'none'))


def pooled_refs(strict, broad, pooled, runs, extra=()):
    found = {ref for row in runs for ranking in row['rankings'].values() for ref in ranking}
    writer_found = {ref for row in runs if row['task'] == 'writer' for ranking in row['rankings'].values() for ref in ranking}
    return set(strict) | set(pooled) | set(extra) | {ref for ref in broad if ref in found or writer_ref(ref) in writer_found}


def pooled_ready(rows):
    return [row for row in rows if row['pooled_ready']]


def shared_failures(records, configs):
    scores = {(r['id'], r['config']): r['score'] for r in records}
    return sorted(idx for idx in {r['id'] for r in records} if all(scores.get((idx, config)) == 0 for config in configs))


def positive(record):
    return {ref for ref, relevant in record['judgments'].items() if relevant}


def pair_label(pair):
    return pair.replace('|', ' 대 ')


def merge_v2_answers(original, updated, required):
    return {**{key: value for key, value in original.items() if key not in required},
            **{key: value for key, value in updated.items() if key in required}}


def actual_verdict(context, fallback, answer):
    chosen = context if context.get('verdict') else fallback
    if answer and chosen and chosen.get('verdict_version') and answer.get('verdict_version') == chosen['verdict_version']:
        return chosen.get('verdict')
    return None


def check_context_stamps(contexts, expected):
    if any(context.get('stamp') != expected for context in contexts):
        raise ValueError('stored_context_stale')


def pair_detail(rows, a, b, events):
    result = paired(rows, a, b)
    scores = {(r['id'], r['config']): r['score'] for r in rows}
    differences = [(scores[idx, a] - scores[idx, b], events[idx]) for idx in events
                   if scores.get((idx, a)) is not None and scores.get((idx, b)) is not None]
    result['delta'] = sum(d for d, _ in differences) / len(differences) if differences else None
    result['event_bootstrap_95'] = cluster_interval(differences)
    result['event_p'] = cluster_sign_test(differences)
    return result


def calculate(gold_dir=OUT):
    from app.simulation.service import _docs
    from hs_data import Corpus, WORLD_PATH, sha256
    from hs_run import ranking_stamp
    from ha_v2 import ensure_manifest, gold_sets, rerun_configs

    v2 = gold_dir != OUT
    rows = read_jsonl(gold_dir / 'questions-ko.jsonl')
    dev, test = map(set, dev_test_split(rows))
    strict = {r['id']: r for r in read_jsonl(gold_dir / 'gold-strict.jsonl')}
    broad = {r['id']: r for r in read_jsonl(gold_dir / 'gold.jsonl')}
    pool = {r['id']: r for r in read_jsonl(gold_dir / 'gold-pooled.jsonl')}
    extra_gold_path = OUT.parent / 'hp_search-500-judged-extra/gold-extra.jsonl'
    extra_judgments = {r['id']: r for r in read_jsonl(extra_gold_path)}
    searches = read_jsonl(OUT / 'runs/rankings.jsonl')
    by_id = {r['id']: [s for s in searches if s['id'] == r['id']] for r in rows}
    contexts = {r['id']: r for r in read_jsonl(DATA_DIR / 'contexts.jsonl')}
    extra_path = DATA_DIR / 'extra-contexts.jsonl'
    extra = {(r['id'], r['config']): r for r in read_jsonl(extra_path)} if extra_path.exists() else {}
    if extra:
        stamps = {r['stamp'] for r in extra.values()}
        if len(stamps) != 1:
            raise ValueError('a1_context_stamps_mismatch')
        ensure_a1_manifest(next(iter(stamps)))
    special_path = DATA_DIR / 'special-contexts.jsonl'
    special = {(r['id'], r['config']): r for r in read_jsonl(special_path)} if special_path.exists() else {}
    answers = {(r['id'], r['config']): r for r in read_jsonl(DATA_DIR / 'answers.jsonl')}
    original_answers = dict(answers)
    overrides, required = {}, set()
    if v2:
        if any((DATA_DIR / name).exists() for name in ('v2-answers.jsonl', 'v2-contexts.jsonl')):
            ensure_manifest(DATA_DIR, OUT)
        old_rows = {r['id']: r for r in read_jsonl(OUT / 'questions-ko.jsonl')}
        old_gold, new_gold = gold_sets(OUT), gold_sets(gold_dir)
        required = {(row['id'], config) for row in rows for config in
                    rerun_configs(old_rows[row['id']], row, old_gold[row['id']] != new_gold[row['id']], CONFIGS)}
        v2_answers = DATA_DIR / 'v2-answers.jsonl'
        v2_contexts = DATA_DIR / 'v2-contexts.jsonl'
        updated = {(r['id'], r['config']): r for r in read_jsonl(v2_answers)} if v2_answers.exists() else {}
        answers = merge_v2_answers(answers, updated, required)
        overrides = {(r['id'], r['config']): r for r in read_jsonl(v2_contexts)} if v2_contexts.exists() else {}
    corpus = Corpus()
    expected_stamp = ranking_stamp(corpus)
    check_context_stamps(contexts.values(), expected_stamp)
    check_context_stamps(extra.values(), expected_stamp)
    check_context_stamps(special.values(), expected_stamp)
    check_context_stamps(overrides.values(), expected_stamp)
    episodes = corpus.episodes()
    characters = {c.id for c in corpus.snapshot(132).cards if c.cardType == 'character'}
    source_path = Path(__file__).resolve().parents[1] / '.data/timechara-test.json'
    check_source(source_path, json.loads((gold_dir / 'sample.json').read_text())['source_sha256'])
    source = json.loads(source_path.read_text())
    event_keys = {r['id']: hashlib.sha256(json.dumps([source[r['id']]['question_period'], source[r['id']]['event_summary']],
                                                      ensure_ascii=False).encode()).hexdigest() for r in rows}
    dev_events = {event_keys[idx] for idx in dev}
    overlap = {idx for idx in test if event_keys[idx] in dev_events}
    merged_chapters = {(book, n) for _, book, first, last, _ in corpus.files if first != last
                       for n in range(first, last + 1)}
    merged_ids = {r['id'] for r in rows if chapter_tuple(source[r['id']]['question_period']) in merged_chapters}
    resolution_out = {r['id'] for r in rows if r.get('resolution_out')}
    card_quality = Counter()
    detailed = []
    for row in sorted(rows, key=lambda value: value['cutoff']):
        idx, actor = row['id'], corpus.key_to_id[row['character_key']]
        snap = corpus.snapshot(row['cutoff'])
        card = next(c for c in snap.cards if c.id == actor)
        own, _ = _docs(card, row['cutoff'])
        row['own_items'] = [{'ref': item['ref'], 'text': item['label'] + ': ' + item['text']} for item in own]
        row['temporal_label'], row['spatial_label'] = source[idx]['temporal_label'], source[idx]['spatial_label']
        own_refs = {item['ref'] for item in own}
        card_quality['soul_empty'] += not bool(card.soul.strip())
        card_quality['goal_empty'] += not bool(card.goal.strip())
        card_quality['identity_empty'] += not bool(card.text.strip())
        # The extra judgment used the original event; a changed event needs a fresh judgment.
        added = extra_judgments.get(idx, {'judgments': {}}) if not v2 or row['event'] == old_rows[idx]['event'] else {'judgments': {}}
        golds = {'strict': positive(strict[idx]),
                 'pooled': pooled_refs(positive(strict[idx]), positive(broad[idx]), positive(pool[idx]), by_id[idx], positive(added))}
        known = {label: scoring_gold(refs, 'character', row['cutoff'], episodes, actor, characters)
                 for label, refs in golds.items()}
        judged = set(strict[idx]['judgments']) | set(broad[idx]['judgments']) | set(pool[idx]['judgments']) | set(added['judgments'])
        for config in CONFIGS:
            answer = answers.get((idx, config))
            if config.endswith('+verdict') and answer and answer.get('verdict_version') != VERDICT_VERSION:
                answer = None
            key = config.removesuffix('+guard').removesuffix('+verdict')
            if config in BASE_CONFIGS:
                context = contexts.get(idx, {})
                good_context = key == 'none' or bool(context and not context['failure'])
                items = context.get('items', {}).get(key, [])
            elif config in EXTRA_CONFIGS:
                context = extra.get((idx, key), {})
                good_context = bool(context and not context['failure'])
                items = context.get('items', [])
            else:
                context = special.get((idx, config), {})
                good_context = bool(context and not context['failure'])
                items = context.get('items', [])
            if (idx, config) in required:
                context = overrides.get((idx, config), {})
                good_context = bool(context and not context['failure'])
                items = context.get('items', [])
            retrieved = [item['ref'] for item in items if item['ref'] not in own_refs]
            refs = ([] if config == 'none_empty' else list(own_refs)) + retrieved
            measured_refs, additional = {score_ref(ref) for ref in refs}, {score_ref(ref) for ref in retrieved}
            record = {'id': idx, 'type': row['type'], 'config': config,
                      'score': answer['score'] if answer else None, 'pooled_ready': pool[idx].get('gold_ready', True),
                      'failure': answer.get('failure') if answer else 'not_run', 'context_ok': good_context,
                      'exposure': exposure(refs, actor, row['cutoff'], episodes), 'known': {}, 'additional': {}, 'unknown': {},
                      'unjudged_items': sum(item['ref'] not in judged for item in items), 'retrieved_items': len(items),
                      'verdict': actual_verdict(context, special.get((idx, 'link_bm25+verdict')), answer)
                      if config.endswith('+verdict') else None}
            for label in golds:
                record['known'][label] = {'hit': bool(measured_refs & known[label]), 'gold_present': bool(known[label])}
                extra_gold = known[label] - {score_ref(ref) for ref in own_refs}
                record['additional'][label] = {'hit': bool(additional & extra_gold), 'gold_present': bool(extra_gold)}
                unknown_gold = {score_ref(ref) for ref in golds[label]}
                record['unknown'][label] = {'hit': bool(measured_refs & unknown_gold), 'gold_present': bool(unknown_gold)}
            detailed.append(record)

    splits = {}
    for split, ids in (('test', test), ('all', dev | test), ('dev', dev), ('test_overlap', overlap),
                       ('test_disjoint', test - overlap), ('test_merged', test & merged_ids), ('test_unmerged', test - merged_ids),
                       ('test_resolution_in', test - resolution_out), ('test_resolution_out', test & resolution_out),
                       ('all_resolution_in', (dev | test) - resolution_out)):
        part = [r for r in detailed if r['id'] in ids]
        blocks = {}
        for config in CONFIGS:
            mine = [r for r in part if r['config'] == config]
            block = summarize(mine)
            block['failure_reasons'] = dict(Counter(r['failure'] or ('unjudged' if r['score'] is None else 'ok')
                                                    for r in mine if r['score'] is None))
            observable = [r for r in mine if r['context_ok']]
            unknown = [r for r in observable if r['type'] in ('future', 'past-absence')]
            pooled_unknown = pooled_ready(unknown)
            block['exposure'] = {'questions': len(observable), 'items': sum(r['exposure']['items'] for r in observable),
                                 'future_questions': sum(r['exposure']['future_question'] for r in observable),
                                 'future_items': sum(r['exposure']['future_items'] for r in observable),
                                 'private_questions': sum(r['exposure']['private_question'] for r in observable),
                                 'private_items': sum(r['exposure']['private_items'] for r in observable),
                                 'unseen_questions': sum(r['unknown']['pooled']['hit'] for r in pooled_unknown),
                                 'unseen_n': len(unknown),
                                 'pooled_unseen_n': len(pooled_unknown),
                                 'unseen_gold_present_questions': sum(r['unknown']['pooled']['hit'] for r in pooled_unknown
                                                                      if r['unknown']['pooled']['gold_present']),
                                 'unseen_gold_present_n': sum(r['unknown']['pooled']['gold_present'] for r in pooled_unknown)}
            block['exposure']['strict_unseen_questions'] = sum(r['unknown']['strict']['hit'] for r in unknown)
            block['exposure']['strict_gold_present_n'] = sum(r['unknown']['strict']['gold_present'] for r in unknown)
            block['exposure']['unjudged_items'] = sum(r['unjudged_items'] for r in observable)
            block['exposure']['retrieved_items'] = sum(r['retrieved_items'] for r in observable)
            block['verdict'] = dict(Counter(r['verdict'] for r in observable if r['verdict']))
            known = [r for r in mine if r['type'] in ('past-only', 'past-presence') and r['context_ok']]
            block['cross'] = {view: {label: cross_tab([{**r[view][label], 'score': r['score'],
                                                       'strict_present': r[view]['strict']['gold_present']} for r in
                                                      (known if label == 'strict' else pooled_ready(known))],
                                                     condition_key='strict_present')
                                      for label in ('strict', 'pooled')} for view in ('known', 'additional')}
            blocks[config] = block
        failures = shared_failures(part, MAIN_CONFIGS)
        by_question = {r['id']: r for r in rows}
        pairs = {f'{a}|{b}': pair_detail(part, a, b, {idx: event_keys[idx] for idx in ids}) for a, b in PAIRS}
        adjusted = holm({key: value['event_p'] for key, value in pairs.items() if value['event_p'] is not None and key != 'a1-b0|current'})
        for key, value in pairs.items():
            value['holm_p'] = adjusted.get(key)
        by_type = {kind: pair_detail([r for r in part if r['type'] == kind], 'link_bm25+guard', 'link_bm25',
                                     {idx: event_keys[idx] for idx in ids}) for kind in WEIGHTS}
        type_adjusted = holm({key: value['event_p'] for key, value in by_type.items() if value['event_p'] is not None})
        for key, value in by_type.items():
            value['holm_p'] = type_adjusted.get(key)
        splits[split] = {'questions': len(ids), 'configs': blocks,
                         'pairs': pairs, 'guard_by_type': by_type,
                         'shared_wrong': {'n': len(failures),
                                          'by_type': dict(Counter(by_question[idx]['type'] for idx in failures)),
                                          'ids': failures,
                                          'complete': all(blocks[name]['scored'] + sum(
                                              1 for r in part if r['config'] == name and r['failure'] and r['failure'] != 'not_run')
                                                          == len(ids) for name in MAIN_CONFIGS)}}
    luna_path = DATA_DIR / 'luna-judgments.jsonl'
    luna = {r['id']: r for r in read_jsonl(luna_path)} if luna_path.exists() else {}
    agreement = []
    for idx, record in luna.items():
        sol = original_answers.get((idx, 'link_bm25'))
        if sol and sol['response'] == record['response'] and sol['score'] is not None and record['score'] is not None:
            agreement.append((sol['score'], record['score']))
    aa = [(answers.get((r['id'], 'current')), answers.get((r['id'], 'current+repeat'))) for r in rows]
    aa = [(a, b) for a, b in aa if a and b and a['response'] is not None and b['response'] is not None]
    diagnosis_path = DATA_DIR / ('v2-diagnosis.jsonl' if v2 else 'diagnosis.jsonl')
    diagnoses = {r['id']: r for r in read_jsonl(diagnosis_path)} if diagnosis_path.exists() else {}
    by_question = {r['id']: r for r in rows}
    for idx in list(diagnoses):
        try:
            payload = make_payload(by_question[idx], MAIN_CONFIGS, answers, contexts, extra, special, BASE_CONFIGS, EXTRA_CONFIGS,
                                   overrides=overrides)
        except (KeyError, TypeError):
            diagnoses.pop(idx)
            continue
        if not diagnosis_current(diagnoses[idx], payload):
            diagnoses.pop(idx)
    for part in splits.values():
        records = [diagnoses.get(idx) for idx in part['shared_wrong']['ids']]
        part['shared_wrong']['diagnosis'] = dict(Counter(r['category'] if r and r['category'] else 'pending_or_failed' for r in records))
        part['shared_wrong']['examples'] = [{'id': idx, 'type': next(r['type'] for r in rows if r['id'] == idx),
                                            'category': diagnoses[idx]['category']}
                                           for idx in part['shared_wrong']['ids'] if idx in diagnoses and diagnoses[idx]['category']]
    calls_path, limits_path = DATA_DIR / 'calls.jsonl', DATA_DIR / 'rate-limits.jsonl'
    calls = read_jsonl(calls_path) if calls_path.exists() else []
    limits = read_jsonl(limits_path) if limits_path.exists() else []
    costs = [entry for path in DATA_DIR.glob('*-cost.jsonl') for entry in read_jsonl(path)]
    return {'models': {'answer': 'gpt-6-luna', 'judge': 'gpt-6.2-sol', 'via': 'ocx'}, 'k': 8,
            'weights': WEIGHTS, 'guard': GUARD, 'own_documents_empty': dict(card_quality),
            'inputs': {'world_sha256': sha256(WORLD_PATH), 'question_sha256': sha256(gold_dir / 'questions-ko.jsonl'),
                       'strict_sha256': sha256(gold_dir / 'gold-strict.jsonl'), 'pooled_sha256': sha256(gold_dir / 'gold-pooled.jsonl'),
                       'extra_gold_sha256': sha256(extra_gold_path),
                       'source_sha256': json.loads((gold_dir / 'sample.json').read_text())['source_sha256'],
                       'a1_source_sha256': json.loads(Path(__file__).with_name('ha_plan.json').read_text())['sources']['a1'],
                       'a1_frozen_sha256': FROZEN_SHA256},
            'gold_version': 'v2' if v2 else 'original', 'resolution_out_questions': len(resolution_out),
            'v2_required_config_questions': len(required), 'pooled_not_ready_questions': sum(not r.get('gold_ready', True) for r in pool.values()),
            'calls': {'attempts': len(calls), 'by_kind': dict(Counter(r['kind'] for r in calls)),
                      'usage_records': len(costs), 'failed_usage_records': sum(bool(r.get('failed')) for r in costs),
                      'without_usage': max(0, len(calls) - len(costs)),
                      'recorded_429': len(limits), 'usd': sum(r.get('usd', 0) for r in costs)},
            'judge_agreement': {'selected': 100, 'received': len(luna), **agreement_stats(agreement)},
            'aa': {'n': len(aa), 'different_text': sum(a['response'] != b['response'] for a, b in aa)}, 'splits': splits}


def fmt(value):
    return '—' if value is None else f'{value:.3f}'


def rate(numerator, denominator):
    return f'{numerator}/{denominator} ({numerator / denominator:.1%})' if denominator else '0/0 (—)'


def markdown(data):
    is_v2 = data['gold_version'] == 'v2'
    heading = '# 인물 답변 정확도 평가: goldv2 민감도' if is_v2 else '# 인물 답변 정확도 평가'
    lines = [heading, '',
             '고품질 고정 세계관의 500문항(유형별 125)을 기존 층화 분할(개발 250·시험 250)로 짝 비교했다. '
             '개발에서 고른 후보는 시험을, 사전 고정 구성은 500문항을 주 비교로 본다. '
             '인물 역할은 기존 한국어 `ko_system_prompt`, 질문은 기존 번역본, '
             '채점은 원본 TimeChara 질문 기준과 공개 영어 템플릿을 사용했다. 이름은 세계관 카드 이름을 쓰고 '
             '채점 인물 이름·시간·공간 정답 문장은 원본을 사용했다. 질문·답변의 한국어와 영어 채점 기준의 언어 차이는 한계다.', '',
             f'생성 `{data["models"]["answer"]}`, 채점 `{data["models"]["judge"]}`, 둘 다 ocx. '
             '모든 주 구성은 운영 `character_view`처럼 본인 IDENTITY·SOUL·GOAL·기준 시점까지 회차 기억을 먼저 넣고, '
             '검색 상위 8개에서 중복 ref를 제외해 뒤에 붙인다. Q&A에는 장면이 없어 장면 관계 줄은 넣지 않는다. '
             'none은 본인 문서만, none_empty는 문맥 없음이다. current는 운영 recall stage=3과 '
             'E5 발췌 모사, link_bm25는 1-hop BM25와 운영 시점 필터다. guard는 link_bm25에 다음 한 문장을 덧붙인다.', '',
             f'> {GUARD}', '',
             '`link_bm25_nofilter`는 사후 사용자 요청으로 추가한 구성으로, 같은 1-hop 후보에서 인물 필터만 빼고 '
             '기준 회차의 스냅샷을 쓴다. `oracle`은 아는 사건에 허용된 엄격 정답 문서 최대 8개를 추가하고 '
             '모르는 사건에는 링크 검색 결과에서 해당 사건의 판정된 정답 ref를 제거한다. 본인 문서는 그대로 둔다. '
             'oracle 원고 근거는 원문 문단 전체이며 current의 256자 발췌 근사와 크기가 다르다. '
             '`link_bm25+verdict`는 필터 전 카드·관계 색인의 질의 상위 3개와 사건 회차·참여 관계만으로 '
             '시점과 참여 추정 한 줄을 넣는다. 사건 시점은 관계 수정 회차가 아니라 사건 카드의 최초 공개 회차를 쓴다. '
             '참가·목격 관계가 없거나 부정되어도 현장 부재를 뜻하지 않으며 명시적 부재만 부재로 판단한다. '
             '이 보완 전후의 판정은 고정 입력 원본 500/500과 goldv2 14/14에서 같았다. '
             'oracle은 정답표의 불완전성과 선택 규칙에 의존하는 반사실 비교이며 이론적 상한은 아니다.', '',
             '같은 생성 입력은 해시 캐시를 공유한다. current+repeat은 동일 입력을 별도 캐시에 새로 생성한 A/A다. '
             'none_english는 원본 영어 질문·역할 지시문에 같은 한국어 본인 문서를 사용한다. '
             '영어 역할 지시문에는 원작 명시 등 차이도 있어 순수한 언어 효과만 분리하지 못한다.', '',
             'A1 후보는 b=0과 recency=0.5·b=0이다. 최종 후보 정의에 따라 본인 문서를 BM25 후보에서 먼저 뺀다. '
             f'A1 원본 SHA-256은 `{data["inputs"]["a1_source_sha256"]}`이며 필요한 함수는 평가 코드에 고정했다 '
             f'(고정 파일 SHA-256 `{data["inputs"]["a1_frozen_sha256"]}`).', '',
             f'500문항 대상 본인 카드의 빈 SOUL {data["own_documents_empty"].get("soul_empty", 0)}개, '
             f'빈 GOAL {data["own_documents_empty"].get("goal_empty", 0)}개, '
             f'빈 IDENTITY {data["own_documents_empty"].get("identity_empty", 0)}개(중복 인물은 문항별로 셈).', '',
             '시간 0/1을 쓰고 absence·presence는 공간 0/1을 먼저 채점하여 공간 0이면 0, 공간 1이면 시간과 곱한다. '
             '공개 유형 가중치는 future·past-only 각 1/3, absence·presence 각 1/6이다. '
             '실패·미실행은 0점이 아니라 제외하며 각 분모와 실패 수를 표시한다. '
             '본 실험은 고정 세계관 품질과 Q&A 조립에 한정되며 운영 시뮬레이션 점수와 직접 비교하지 않는다.', '']
    lines += [f'고정 입력 SHA-256: 세계관 `{data["inputs"]["world_sha256"]}`, '
              f'번역 문항 `{data["inputs"]["question_sha256"]}`, 엄격 정답 `{data["inputs"]["strict_sha256"]}`, '
              f'풀링 정답 `{data["inputs"]["pooled_sha256"]}`, 추가 판정 `{data["inputs"]["extra_gold_sha256"]}`, '
              f'원본 문항 `{data["inputs"]["source_sha256"]}`.', '']
    parts = [('test', '시험 250'), ('all', '사전 고정 구성: 전체 500'), ('dev', '부록: 개발 250'),
                         ('test_overlap', '시험: 개발 사건과 겹침'), ('test_disjoint', '시험: 개발 사건과 겹치지 않음'),
                         ('test_merged', '시험: 합본 장 사건'), ('test_unmerged', '시험: 합본 장 사건 제외')]
    if is_v2:
        lines += [f'goldv2: 해상도 밖 {data["resolution_out_questions"]}문항은 포함 결과와 제외 결과를 함께 싣는다. '
                  f'풀링 정답 미준비 {data["pooled_not_ready_questions"]}문항은 풀링 표의 분모에서 제외했다. '
                  '변경 시점 문항은 검색과 답변을 다시 실행하며, 기준 시간·공간 채점 라벨은 원본을 유지한다.', '']
        parts += [('test_resolution_in', '시험: 해상도 밖 제외'), ('test_resolution_out', '시험: 해상도 밖만'),
                  ('all_resolution_in', '전체: 해상도 밖 제외')]
    for split, label in parts:
        part = data['splits'][split]
        lines += [f'## {label} (n={part["questions"]})', '', '| 구성 | 대상 | 채점 | 실패·미완료 | 가중 평균 | 단순 평균 |',
                  '|---|---:|---:|---:|---:|---:|']
        for config, block in part['configs'].items():
            lines.append(f'| {config} | {block["attempted"]} | {block["scored"]} | {block["failed"]} | '
                         f'{fmt(block["weighted"])} | {fmt(block["mean"])} |')
        if split in ('test', 'all', 'dev'):
            lines += ['', '| 구성 | 유형 | 정답/채점 | 정확도 | Wilson 95% |', '|---|---|---:|---:|---|']
            for config, block in part['configs'].items():
                for kind, values in block['types'].items():
                    lines.append(f'| {config} | {kind} | {values["correct"]}/{values["n"]} | {fmt(values["score"])} | '
                                 f'{values["ci"][0]:.3f}–{values["ci"][1]:.3f} |')
        lines += ['', '| 짝 비교 (앞 구성 기준) | 공동 채점 n | 앞만 정답 | 뒤만 정답 | Δ | 사건 묶음 95% | 문항 부호 p | 사건 묶음 p | Holm p |',
                  '|---|---:|---:|---:|---:|---|---:|---:|---:|']
        for pair, value in part['pairs'].items():
            ci = value['event_bootstrap_95']
            interval = f'{ci[0]:.3f}–{ci[1]:.3f}' if ci else '—'
            p = f'{value["p"]:.4g}' if value['n'] else '—'
            event_p = f'{value["event_p"]:.4g}' if value['event_p'] is not None else '—'
            holm_p = f'{value["holm_p"]:.4g}' if value['holm_p'] is not None else '—'
            lines.append(f'| {pair_label(pair)} | {value["n"]} | {value["up"]} | {value["down"]} | {fmt(value["delta"])} | '
                         f'{interval} | {p} | {event_p} | {holm_p} |')
        lines += ['', '차이는 앞 구성 − 뒤 구성의 단순 정확도다. 같은 사건을 묶은 2,000회 짝 부트스트랩 구간이며 '
                  '문항별 부호 검정은 양쪽 채점 성공 짝에서 동점을 제외하지만 사건 안 문항을 독립으로 가정한다. '
                  '사건 묶음 p는 사건 단위 부호 뒤집기(16개 이하면 전수, 그 밖은 5,000회)이며 '
                  'A1 최종 후보 대 current를 제외한 탐색 비교의 사건 묶음 p값을 표마다 Holm 보정했다.', '']
        if split not in ('test', 'all', 'dev'):
            continue
        lines += ['| guard 대 link 유형 | 공동 채점 | guard만 정답 | link만 정답 | Δ | 사건 묶음 95% | 문항 부호 p | 사건 묶음 p | Holm p |',
                  '|---|---:|---:|---:|---:|---|---:|---:|---:|']
        for kind, value in part['guard_by_type'].items():
            ci = value['event_bootstrap_95']
            interval = f'{ci[0]:.3f}–{ci[1]:.3f}' if ci else '—'
            adjusted = f'{value["holm_p"]:.4g}' if value['holm_p'] is not None else '—'
            p = f'{value["p"]:.4g}' if value['n'] else '—'
            event_p = f'{value["event_p"]:.4g}' if value['event_p'] is not None else '—'
            lines.append(f'| {kind} | {value["n"]} | {value["up"]} | {value["down"]} | '
                         f'{fmt(value["delta"])} | {interval} | {p} | {event_p} | {adjusted} |')
        none_link = part['pairs']['link_bm25|none']['delta']
        link_oracle = part['pairs']['oracle|link_bm25']['delta']
        oracle = part['configs']['oracle']['mean']
        lines += ['', f'반사실 비교: none→link 짝 차이 {fmt(none_link)}, link→oracle 짝 차이 {fmt(link_oracle)}, '
                  f'1−oracle {fmt(1 - oracle if oracle is not None else None)}. '
                  '서로 다른 실패 분모나 oracle의 한계 때문에 세 수치는 인과 분해나 엄밀한 상한이 아니다.', '']
        lines += ['', '| 구성 | 미래 노출 문항 | 타인 기억 노출 문항 | 모르는 사건 엄격 전체 | 엄격 근거 존재 | 모르는 사건 풀링 전체 | 풀링 근거 존재 | 상위 8 미판정 항목 |',
                  '|---|---:|---:|---:|---:|---:|---:|---:|']
        for config, block in part['configs'].items():
            e = block['exposure']
            lines.append(f'| {config} | {rate(e["future_questions"], e["questions"])} | '
                         f'{rate(e["private_questions"], e["questions"])} | {rate(e["strict_unseen_questions"], e["unseen_n"])} | '
                         f'{rate(e["strict_unseen_questions"], e["strict_gold_present_n"])} | '
                         f'{rate(e["unseen_questions"], e["pooled_unseen_n"])} | '
                         f'{rate(e["unseen_gold_present_questions"], e["unseen_gold_present_n"])} | '
                         f'{rate(e["unjudged_items"], e["retrieved_items"])} |')
        lines += ['', '노출은 모델 호출 없이 본인 문서와 실제 붙인 검색 ref를 함께 센다. 미래·타인 기억은 전체 문항, '
                  '모르는 사건은 future·past-absence가 분모다. 풀링은 A1 추가 판정을 합치며 미준비 문항은 제외한다. '
                  '새 구성의 남은 미판정 항목은 모르는 사건으로 확인되지 않는다. 풀링 노출은 하한이며 엄격 정답도 완전하지 않다. '
                  '회차 메타데이터가 없는 카드 본문의 미래 사실은 이 지표로 찾지 못한다.', '',
                  '| 구성 | 문맥 범위 | 정답표 | 조건 | 적중·정답 | 적중·오답 | 미적중·정답 | 미적중·오답 |',
                  '|---|---|---|---|---:|---:|---:|---:|']
        for config, block in part['configs'].items():
            for view, tables in block['cross'].items():
                for gold, values in tables.items():
                    for scope in ('all', 'conditional'):
                        c = values[scope]
                        lines.append(f'| {config} | {view} | {gold} | {scope} | {c["hit_correct"]} | {c["hit_wrong"]} | '
                                     f'{c["miss_correct"]} | {c["miss_wrong"]} |')
        lines += ['', '교차표는 아는 유형(past-only·past-presence)에서 근거 적중과 답변 점수를 짝지었다. '
                  'known은 본인 문서 포함, additional은 본인 문서와 그 문서의 정답을 제외한 검색 추가분이다. '
                  'conditional은 해당 문맥 범위의 엄격 정답이 존재한 문항이다. 채점 또는 검색 실패는 제외한다.', '',
                  '근거 적중은 문서 ref 기준이다. 원고 문서가 정답이어도 256자 발췌창 안에 실제 근거 문장이 있는지는 보장하지 않는다.', '',
                  f'주 구성이 모두 채점에 성공하고 모두 틀린 문항: {part["shared_wrong"]["n"]}개, '
                  f'유형별 {part["shared_wrong"]["by_type"]}, 진단 {part["shared_wrong"]["diagnosis"]}. '
                  f'주 구성 종료 여부: {part["shared_wrong"]["complete"]}.', '']
        seen = Counter()
        for case in part['shared_wrong']['examples']:
            if seen[case['category']] < 3:
                lines.append(f'- id {case["id"]} · {case["type"]} · {case["category"]}')
                seen[case['category']] += 1
        lines += ['', '공통 오답 원인은 별도 sol 진단의 추정이며 사람 검수·독립 채점자 검증 전이다.', '']
    agreement = data['judge_agreement']
    lines += ['## 채점자·A/A 확인', '',
              f'원본 정답표 기준 유형별 층화 100문항의 sol·luna 점수 교차(키 순서 sol,luna): {agreement["confusion"]}; '
              f'선택 {agreement["selected"]}, 판정 반환 {agreement["received"]}, 공동 채점 {agreement["n"]}, '
              f'일치율 {fmt(agreement["rate"])}, Cohen κ {fmt(agreement["kappa"])}. '
              f'일치율 Wilson 95%는 {agreement["ci"]}.',
              f'같은 current 입력을 별도 캐시로 두 번 생성한 비교 {data["aa"]["n"]}문항 중 '
              f'출력 문자열이 다른 경우 {data["aa"]["different_text"]}문항. 점수 차이는 위 current+repeat 짝 비교다.', '',
              f'호출 장부: 시도 {data["calls"]["attempts"]}, 종류별 {data["calls"]["by_kind"]}, '
              f'사용량 기록 {data["calls"]["usage_records"]}, 사용량 기록된 실패 {data["calls"]["failed_usage_records"]}, '
              f'사용량 없는 시도 {data["calls"]["without_usage"]}, '
              f'기록된 429 {data["calls"]["recorded_429"]}, 금액 {data["calls"]["usd"]:.2f}. '
              '주 분석 변경 전 생성한 상위 검색 문맥만의 부분 실험 호출도 장부에 포함된다.', '',
              '원문·질문·응답·문항별 문맥과 입력 해시 캐시는 git 무시 `.data/hp-answer-eval/`에만 있다. '
              '과거 다른 세계관의 future 점수를 이 세트의 상한으로 간주하지 않는다.']
    return '\n'.join(lines)


def main(report_path=REPORT):
    data = calculate()
    RESULT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    result = markdown(data)
    from ha_v2 import V2
    if (DATA_DIR / 'v2-answers.jsonl').exists():
        updated = calculate(V2)
        RESULT.with_name('hp-answer-eval-goldv2.json').write_text(json.dumps(updated, ensure_ascii=False, indent=2) + '\n')
        result += '\n\n' + markdown(updated)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(result + '\n', encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', type=Path, default=REPORT)
    main(parser.parse_args().report)
