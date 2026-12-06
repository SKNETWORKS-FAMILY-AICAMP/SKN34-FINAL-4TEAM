"""정답·순위 원본을 분할별 집계와 보고서로 바꾼다."""
import argparse
import csv
import hashlib
import json
import subprocess
import time
from collections import Counter
from pathlib import Path

from hs_data import Corpus
from hs_prepare import DATA, DATASET, JUDGE_PROMPT, MODEL, OUT, TRANSLATE_PROMPT, VERSION, read_jsonl
from hs_core import (SEED, aggregate, dev_test_split, executed_rows, exposure, failure_reason, gold_stamp,
                     pool_stamp, score_ref, unseen_counts, writer_ref)
from hs_gold import GENERIC_ALIASES, JUDGE_BATCH, LARGE_BATCH
from hs_run import CONFIGS, RESEARCH, ranking_stamp
from hs_select import choose_character, choose_examples, choose_writer, gold_distribution, overlap_counts, scoring_gold
from metrics import reciprocal_rank, sign_test, wilson_interval
from timechara import chapter_tuple

ROOT = Path(__file__).resolve().parents[5]
RESULTS = Path(__file__).resolve().parents[1] / 'results'
REPORT = ROOT / 'docs/evaluation/novelbrain-hp-search.md'
PRELIM = Path('/Users/yunseongho/.hermes/cache/scratch/hp-search-prelim-500.md' if DATASET == '500' else
              '/Users/yunseongho/.hermes/cache/scratch/hp-search-prelim.md')
KS = (5, 8, 10)
DESCRIPTIONS = {
    'B1 Vector': 'U의 E5 코사인 kNN. 작가 ≤e*, 인물은 132화 전체.',
    'B2 BM25': 'U의 서비스 BM25. 작가 ≤e*, 인물은 132화 전체.',
    'B3 Graph': '카드·관계 PPR, 원고 제외. 작가 ≤e*, 인물은 132화 전체. 제목 seed가 없으면 서비스 BM25 seed.',
    'B4 Vector+BM25': 'B1·B2의 RRF.',
    'B5 Graph+Vector+BM25': 'B3·B1·B2의 RRF.',
    'NovelBrain': '인물: as-of c 서비스 recall(stage=3)과 원고 E5 상위 20. 작가: as-of e* 서비스 _ranked(원고 E5 상위 20 + 카드·관계 BM25 RRF, PPR 없음).',
    'Candidate': '인물: 자기 문서·asserted 1-hop 이웃 카드·관계만 BM25 후 인물 필터(원고 없음). 작가: 질의 seed와 1-hop 이웃·관계만 BM25.',
    'C1 Vector+BM25 filtered': '인물: as-of c 카드·관계와 원고 E5 상위 20을 Vector·BM25 RRF로 정렬한 뒤 서비스 인물 필터.',
    'C2 1-hop Vector+BM25': '인물: Candidate의 1-hop 후보를 Vector·BM25 RRF로 정렬한 뒤 같은 인물 필터.',
    'C3 Graph+Vector': '작가: as-of e* PPR과 U의 Vector 순위를 RRF.',
    'C4 NovelBrain+Graph': '작가: 원고 발췌 순위·설정/관계 BM25·PPR의 RRF.',
}


def rate(count, n):
    return f'{count / n:.1%} ({count}/{n})' if n else '— (0/0)'


def positive(record):
    return {ref for ref, relevant in record['judgments'].items() if relevant}


def evaluate(rows, runs, strict, broad, pooled, corpus, early_ids, include_research, include_pooled):
    """하나의 분할에 대해 같은 분모로 지표와 짝 비교를 계산한다."""
    episodes = corpus.episodes()
    character_ids = {card.id for card in corpus.snapshot(132).cards if card.cardType == 'character'}
    configs = {'writer': CONFIGS + (RESEARCH['writer'] if include_research else ()),
               'character_known': CONFIGS + (RESEARCH['character'] if include_research else ())}

    def refs_for(row, label):
        idx = row['id']
        refs = positive(broad[idx] if label == 'wide' else strict[idx])
        if label == 'pooled':
            records = [record for (task, qid), record in runs.items() if qid == idx]
            found = {ref for record in records for ranking in record['rankings'].values() for ref in ranking}
            writer_found = {ref for record in records if record['task'] == 'writer' for ranking in record['rankings'].values() for ref in ranking}
            refs |= positive(pooled[idx])
            refs |= {ref for ref in positive(broad[idx]) if ref in found or writer_ref(ref) in writer_found}
        return refs

    def gold_for(row, task, label):
        if row.get('error') or row.get('failed'):
            return set()
        refs = refs_for(row, label)
        episode = row['event'] if task == 'writer' else row['cutoff']
        return scoring_gold(refs, task, episode, episodes, corpus.key_to_id[row['character_key']], character_ids)

    subsets = {'writer': [row for row in rows if row.get('event', 999) <= 132],
               'character_known': [row for row in rows if row['type'] in ('past-presence', 'past-only')]}
    measurements, paired, distribution = {}, {}, {}
    for task, part in subsets.items():
        run_task = 'writer' if task == 'writer' else 'character'
        measurements[task], paired[task] = {}, {}
        distribution[task] = gold_distribution([gold_for(row, run_task, 'independent') for row in part], KS)
        for label in (('independent', 'wide', 'pooled') if include_pooled else ('independent', 'wide')):
            golds = [gold_for(row, run_task, label) for row in part]
            condition = [bool(gold_for(row, run_task, 'wide' if label == 'wide' else 'independent')) for row in part]
            measurements[task][label], paired[task][label] = {}, {}
            ranks = {name: [runs.get((run_task, row['id']), {}).get('rankings', {}).get(name, []) for row in part]
                     for name in configs[task]}
            for name in configs[task]:
                measurements[task][label][name] = {}
                for k in KS:
                    result = aggregate(ranks[name], golds, k, condition)
                    for scope, included in (('all', [True] * len(part)), ('conditional', condition)):
                        hits = sum(bool({score_ref(ref) for ref in rank[:k]} & gold)
                                   for rank, gold, include in zip(ranks[name], golds, included, strict=True) if include)
                        result[scope]['hit_count'] = hits
                        result[scope]['hit_wilson_95'] = wilson_interval(hits, result[scope]['n'])
                    measurements[task][label][name][str(k)] = result
            for k in KS:
                paired[task][label][str(k)] = {}
                ref_hit = [float(bool({score_ref(ref) for ref in rank[:k]} & gold)) for rank, gold in zip(ranks['NovelBrain'], golds, strict=True)]
                ref_mrr = [reciprocal_rank([score_ref(ref) for ref in rank], gold, k) if gold else 0.0
                           for rank, gold in zip(ranks['NovelBrain'], golds, strict=True)]
                for name in configs[task]:
                    if name == 'NovelBrain':
                        continue
                    hits = [float(bool({score_ref(ref) for ref in rank[:k]} & gold)) for rank, gold in zip(ranks[name], golds, strict=True)]
                    mrr = [reciprocal_rank([score_ref(ref) for ref in rank], gold, k) if gold else 0.0
                           for rank, gold in zip(ranks[name], golds, strict=True)]
                    paired[task][label][str(k)][name] = {'n': len(part), 'hit': sign_test(hits, ref_hit), 'mrr': sign_test(mrr, ref_mrr)}

    character_rows = executed_rows(rows, runs, 'character')
    unknown = [row for row in character_rows if row['type'] in ('future', 'past-absence')]
    leaks = {}
    for name in configs['character_known']:
        leaks[name] = {}
        for k in KS:
            pieces = [exposure(runs[('character', row['id'])]['rankings'].get(name, [])[:k],
                               corpus.key_to_id.get(row.get('character_key'), ''), row.get('cutoff', 0), episodes) for row in character_rows]
            unseen = unseen_counts([runs[('character', row['id'])]['rankings'].get(name, [])[:k] for row in unknown],
                                   [refs_for(row, 'pooled') for row in unknown])
            leaks[name][str(k)] = {'questions': len(character_rows), 'items': sum(p['items'] for p in pieces),
                'future_items': sum(p['future_items'] for p in pieces), 'future_questions': sum(p['future_question'] for p in pieces),
                'private_items': sum(p['private_items'] for p in pieces), 'private_questions': sum(p['private_question'] for p in pieces),
                'unseen_questions': unseen['leaked'], 'unseen_denominator': unseen['n'],
                'unseen_gold_present_questions': unseen['gold_present_leaked'], 'unseen_gold_present_denominator': unseen['gold_present_n'],
                'unseen_outside_world': sum(row.get('event', 999) > 132 for row in unknown)}
    writer_outside = {}
    for name in configs['writer']:
        writer_outside[name] = {}
        for k in KS:
            pieces = [exposure(runs[('writer', row['id'])]['rankings'].get(name, [])[:k], '', row['event'], episodes)
                      for row in executed_rows(subsets['writer'], runs, 'writer')]
            writer_outside[name][str(k)] = {'questions': len(pieces), 'items': sum(p['items'] for p in pieces),
                                            'outside_items': sum(p['future_items'] for p in pieces),
                                            'outside_questions': sum(p['future_question'] for p in pieces)}
    coverage = {'n': len(rows), 'with_gold': sum(bool(positive(strict[row['id']])) for row in rows),
                'wide_with_gold': sum(bool(positive(broad[row['id']])) for row in rows),
                'outside': sum(bool(row.get('outside')) for row in rows),
                'cutoff_capped': sum(row.get('cutoff_raw', 0) > 132 for row in rows),
                'mapping_failures': dict(Counter(row['error'] for row in rows if row.get('error'))),
                'translation_failed': sum(bool(row.get('failed')) for row in rows),
                'judge_failed_questions': sum(bool(broad[row['id']]['failed']) for row in rows),
                'no_gold_no_failure': sum(not row.get('outside') and not row.get('error') and not row.get('failed') and
                                          not broad[row['id']]['failed'] and not positive(strict[row['id']]) for row in rows),
                'no_gold_merged_early': sum(row['id'] in early_ids and not positive(strict[row['id']]) for row in rows),
                'partial_participant_mapping_questions': sum(bool(set(row.get('participants', [])) - set(row.get('names', {}))) for row in rows),
                'unmapped_participant_mentions': sum(len(set(row.get('participants', [])) - set(row.get('names', {}))) for row in rows)}
    misses, examples = {}, []
    for task in ('writer', 'character'):
        part = subsets['writer'] if task == 'writer' else subsets['character_known']
        for name in ('NovelBrain', 'Candidate'):
            key = f'{task}|{name}'
            counts = Counter()
            for row in part:
                record = runs.get((task, row['id']), {})
                gold = gold_for(row, task, 'independent')
                ranks = record.get('rankings', {}).get(name, [])
                allowed = set(record.get('eligible_gold', {}).get(name, []))
                reason = ('search_failed' if record.get('failed') else 'gold_judgment_failed' if broad[row['id']]['failed'] and not gold else
                          failure_reason(row, gold, allowed, ranks, 10, task=task))
                if reason:
                    counts[reason] += 1
                    examples.append({'id': row['id'], 'type': row['type'], 'task': task, 'config': name,
                                     'reason': reason, 'merged_early': row['id'] in early_ids})
            misses[key] = dict(counts)
    return {'metrics': measurements, 'paired': paired, 'exposure': leaks, 'writer_outside_scope': writer_outside,
            'gold_distribution': distribution, 'coverage': coverage, 'misses': misses, 'examples': choose_examples(examples)}


def report(mode):
    corpus = Corpus()
    all_rows = read_jsonl(OUT / 'questions-ko.jsonl')
    rows = [row for row in all_rows if not row.get('fake')]
    broad = {row['id']: row for row in read_jsonl(OUT / 'gold.jsonl')}
    strict = {row['id']: row for row in read_jsonl(OUT / 'gold-strict.jsonl')}
    interim = mode in ('prelim', 'appendix')
    pooled = ({row['id']: {'judgments': {}, 'failed': 0} for row in rows} if interim else
              {row['id']: row for row in read_jsonl(OUT / 'gold-pooled.jsonl')})
    runs = {(row['task'], row['id']): row for row in read_jsonl(OUT / 'runs/rankings.jsonl')}
    ids = {row['id'] for row in rows}
    if not ids <= set(broad) or not ids <= set(strict) or not ids <= set(pooled):
        raise RuntimeError('문항·정답·풀링이 모두 준비되지 않았습니다.')
    if any(strict[idx]['source_stamp'] != gold_stamp(broad[idx]) or broad[idx]['failed'] for idx in ids):
        raise RuntimeError('독립 정답 복구 또는 엄격 후보 집계가 끝나지 않았습니다.')
    expected = {(task, row['id']) for row in rows if not row.get('failed') and not row.get('error')
                for task in (('character', 'writer') if row['event'] <= 132 else ('character',))}
    if not expected <= set(runs):
        raise RuntimeError('검색이 끝나지 않았습니다.')
    expected_stamp = ranking_stamp(corpus) if mode != 'prelim' else None
    if expected_stamp is not None and any(runs[key].get('rank_stamp') != expected_stamp for key in expected):
        raise RuntimeError('검색 순위의 입력 또는 코드가 현재 버전과 다릅니다.')
    if not interim:
        if any(not runs[key].get('failed') and runs[key].get('gold_stamp') != gold_stamp(broad[key[1]]) for key in expected):
            raise RuntimeError('정답 후보 분류가 최신 정답과 다릅니다.')
        if any(pooled[idx].get('gold_stamp') != pool_stamp(broad[idx], [r for (task, qid), r in runs.items() if qid == idx]) for idx in ids):
            raise RuntimeError('풀링 판정이 현재 독립 정답 또는 검색 결과와 다릅니다.')
    sample = json.loads((OUT / 'sample.json').read_text())
    source_path = DATA / ('timechara-test.json' if DATASET == '500' else 'timechara/valid.json')
    source = json.loads(source_path.read_text(encoding='utf-8'))
    merged = {(book, n) for _, book, first, last, _ in corpus.files if first != last for n in range(first, last + 1)}
    early = {(book, n) for _, book, first, last, _ in corpus.files if first != last for n in range(first, last)}
    early_ids = {row['id'] for row in rows if chapter_tuple(source[row['id']]['question_period']) in early}
    if DATASET == '500':
        dev_ids, test_ids = dev_test_split(rows, SEED)
        splits = {'test': [row for row in rows if row['id'] in set(test_ids)],
                  'dev': [row for row in rows if row['id'] in set(dev_ids)], 'all': rows}
    else:
        dev_ids, test_ids = [], []
        splits = {'all': rows}
    evaluations = {name: evaluate(part, runs, strict, broad, pooled, corpus, early_ids, DATASET == '500', not interim) for name, part in splits.items()}
    if interim:
        for result in evaluations.values():
            result['misses'], result['examples'] = {}, []
    primary = evaluations['test' if DATASET == '500' else 'all']
    meta = corpus.metadata()
    meta.update({'dataset': DATASET, 'question_file_sha256': sample['source_sha256'], 'questions': len(rows),
                 'input_questions': len(all_rows), 'fake_excluded': len(all_rows) - len(rows),
                 'selected_ids': sample['selected_ids'], 'seed': sample['seed'], 'dev_ids': dev_ids, 'test_ids': test_ids,
                 'merged_event_questions': sum(chapter_tuple(source[row['id']]['question_period']) in merged for row in rows),
                 'merged_early_event_questions': len(early_ids)})
    if DATASET == '500':
        groups = {row['id']: hashlib.sha256(json.dumps([source[row['id']]['question_period'], source[row['id']]['event_summary']],
                                                       ensure_ascii=False).encode()).hexdigest() for row in rows}
        meta['event_overlap'] = overlap_counts(groups, dev_ids, test_ids)
    calls = read_jsonl(OUT / 'calls.jsonl') if (OUT / 'calls.jsonl').exists() else []
    costs = read_jsonl(OUT / 'cost.jsonl') if (OUT / 'cost.jsonl').exists() else []
    code = sorted(Path(__file__).resolve().parent.glob('*.py'))
    meta.update({'base_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
                 'harness_sha256': hashlib.sha256(''.join(f'{p.name} {hashlib.sha256(p.read_bytes()).hexdigest()}\n' for p in code).encode()).hexdigest(),
                 'ranking_stamps': sorted({runs[key].get('rank_stamp', 'legacy') for key in expected}),
                 'k': list(KS), 'model': MODEL, 'via': 'ocx', 'usd': 0, 'prompt_version': VERSION,
                 'translation_prompt': TRANSLATE_PROMPT, 'judgment_prompt': JUDGE_PROMPT,
                 'judgment_batch_sizes': [JUDGE_BATCH, LARGE_BATCH] if DATASET == '500' else [JUDGE_BATCH],
                 'vectors': json.loads((OUT / 'vectors/metadata.json').read_text()),
                 'queries': json.loads((OUT / 'runs/query-metadata.json').read_text()),
                 'llm_calls': dict(Counter(call['kind'] for call in calls)),
                 'llm_recorded_failed': sum(bool(call.get('failed')) for call in costs),
                 'llm_attempts_without_usage_record': max(0, len(calls) - len(costs)),
                 'independent_failed_candidates': sum(broad[idx]['failed'] for idx in ids),
                 'pooled_failed_candidates': None if interim else sum(pooled[idx]['failed'] for idx in ids),
                 'elapsed_seconds_since_first_llm_call': int(time.time() - calls[0]['ts']) if calls else 0})
    data = {'metadata': meta, 'pool_status': 'pending' if interim else 'complete', 'configs': DESCRIPTIONS,
            'primary_split': 'test' if DATASET == '500' else 'all', **primary,
            'split_results': {name: result for name, result in evaluations.items() if name != ('test' if DATASET == '500' else 'all')},
            'search_failures': dict(Counter(record['failed'] for record in runs.values() if record.get('failed')))}
    if DATASET == '500':
        dev = evaluations['dev']
        char_names, writer_names = RESEARCH['character'], RESEARCH['writer']
        char_scores = {name: dev['metrics']['character_known']['independent'][name]['8']['all'] for name in char_names}
        writer_scores = {name: dev['metrics']['writer']['independent'][name]['8']['all'] for name in writer_names}
        char_leaks = {name: dev['exposure'][name]['8'] for name in ('NovelBrain', *char_names)}
        data['selection'] = {'character': choose_character(char_scores, char_leaks), 'writer': choose_writer(writer_scores),
                             'rule': 'dev MRR@8, tie Hit@8; character exposure rates no worse than NovelBrain',
                             'test_comparison': {}}
        for label, task in (('character', 'character_known'), ('writer', 'writer')):
            name = data['selection'][label]
            if name:
                data['selection']['test_comparison'][label] = {'candidate': name,
                    'candidate_metrics': primary['metrics'][task]['independent'][name]['8'],
                    'novelbrain_metrics': primary['metrics'][task]['independent']['NovelBrain']['8'],
                    'paired': primary['paired'][task]['independent']['8'][name]}
        if not interim:
            appendix = DATA / 'hp_search/summary-150.json'
            if not appendix.exists():
                raise RuntimeError('150문항 부록 집계를 먼저 만들어야 합니다.')
            data['appendix_150'] = json.loads(appendix.read_text())
    if mode == 'appendix':
        (OUT / 'summary-150.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    else:
        RESULTS.mkdir(exist_ok=True)
        (RESULTS / 'hp-search.json').write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        write_csv(data)
        write_prelim(data) if mode == 'prelim' else write_report(data)
    print(f"report complete: strict coverage {primary['coverage']['with_gold']}/{primary['coverage']['n']}, search failed {sum(data['search_failures'].values())}", flush=True)


def write_csv(data):
    with (RESULTS / 'hp-search.csv').open('w', newline='', encoding='utf-8') as file:
        writer = csv.writer(file)
        writer.writerow(['split', 'task', 'gold', 'config', 'k', 'scope', 'n', 'recall', 'precision', 'mrr', 'hit', 'hit_count', 'wilson_low', 'wilson_high'])
        groups = {data['primary_split']: data, **data['split_results']}
        for split, result in groups.items():
            for task, goldsets in result['metrics'].items():
                for label, configs in goldsets.items():
                    for name, ks in configs.items():
                        for k, scopes in ks.items():
                            for scope, value in scopes.items():
                                writer.writerow([split, task, label, name, k, scope, value['n'], value['recall'], value['precision'],
                                                 value['mrr'], value['hit'], value['hit_count'], *value['hit_wilson_95']])


def table(lines, result, task, gold, scope, ks=KS):
    lines += ['| 구성 | K | n | Recall | Precision | MRR | Hit (95% CI) |',
              '|---|---:|---:|---:|---:|---:|---:|']
    for name, values in result['metrics'][task][gold].items():
        for k in ks:
            v = values[str(k)][scope]
            lo, hi = v['hit_wilson_95']
            lines.append(f"| {name} | {k} | {v['n']} | {v['recall']:.3f} | {v['precision']:.3f} | {v['mrr']:.3f} | {v['hit']:.3f} ({lo:.3f}–{hi:.3f}) |")
    lines.append('')


def write_prelim(data):
    c = data['coverage']
    lines = [f"# {data['metadata']['input_questions']}문항 잠정 결과: 엄격 독립 정답 ({data['primary_split']})", '',
             f"실제 사건 {c['n']}/{data['metadata']['input_questions']}문항; 가짜 사건 {data['metadata']['fake_excluded']}문항 제외. 엄격 정답 존재 {c['with_gold']}/{c['n']}, 넓은 정답 {c['wide_with_gold']}/{c['n']}; 풀링 대기.", '']
    if 'selection' in data:
        lines += [f"개발 집합의 잠정 후보: 인물 {data['selection']['character'] or '없음'}, 작가 {data['selection']['writer'] or '없음'}. 풀링 후 인물 노출 조건을 다시 확인한다.", '']
    for task, title in (('writer', '작가'), ('character_known', '인물이 아는 사건')):
        for label, caption in (('independent', '엄격'), ('wide', '넓은 후보 민감도')):
            for k in KS:
                lines += [f'## {title} · {caption} · K={k}', '',
                          '| 구성 | 전체 n | 전체 Recall | 전체 P | 전체 MRR | 전체 Hit | 조건부 n | 조건부 Recall | 조건부 P | 조건부 MRR | 조건부 Hit |',
                          '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
                for name, ks in data['metrics'][task][label].items():
                    a, b = ks[str(k)]['all'], ks[str(k)]['conditional']
                    lines.append(f"| {name} | {a['n']} | {a['recall']:.3f} | {a['precision']:.3f} | {a['mrr']:.3f} | {a['hit']:.3f} | {b['n']} | {b['recall']:.3f} | {b['precision']:.3f} | {b['mrr']:.3f} | {b['hit']:.3f} |")
                lines.append('')
    lines += ['## 인물 노출', '', '모르는 사건은 독립 정답 기준이며 풀링은 대기다.', '']
    for k in KS:
        lines += [f'### K={k}', '', '| 구성 | 미래 항목 | 미래 문항 | 타인 기억 항목 | 타인 기억 문항 | 모르는 사건 전체 | 정답 존재 시 |',
                  '|---|---:|---:|---:|---:|---:|---:|']
        for name, ks in data['exposure'].items():
            v = ks[str(k)]
            lines.append(f"| {name} | {rate(v['future_items'], v['items'])} | {rate(v['future_questions'], v['questions'])} | {rate(v['private_items'], v['items'])} | {rate(v['private_questions'], v['questions'])} | {rate(v['unseen_questions'], v['unseen_denominator'])} | {rate(v['unseen_gold_present_questions'], v['unseen_gold_present_denominator'])} |")
        lines.append('')
    PRELIM.parent.mkdir(parents=True, exist_ok=True)
    PRELIM.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def write_report(data):
    meta, coverage, selection = data['metadata'], data['coverage'], data['selection']
    all_result, dev = data['split_results']['all'], data['split_results']['dev']
    lines = ['# 해리 포터 고정 세계관 검색 비교', '', '## 목적과 고정 데이터', '',
             '같은 고품질 세계관과 질문에서 검색 방법을 비교한다. 개발 집합에서만 후보를 고르고 별도 시험 집합에서 비교한다.', '',
             f"- 기준 커밋 `{meta['base_commit']}`; 세계관 SHA-256 `{meta['world_sha256']}`; 카드 {meta['cards']:,}개, 관계 기록 {meta['relationship_records']:,}개.",
             f"- TimeChara test SHA-256 `{meta['question_file_sha256']}`, 시점표 SHA-256 `{meta['timechara_utils_sha256']}`. 실제 사건 유형별 125개씩 {meta['questions']}문항, 시드 {meta['seed']}. 선택·개발·시험 id는 결과 JSON에 기록했다.",
             f"- 개발 {len(meta['dev_ids'])}·시험 {len(meta['test_ids'])}문항. 원고 {meta['chapter_files']}파일·{meta['manuscript_chunks']:,}청크, 파일명과 내용 해시 목록 SHA-256 `{meta['chapter_list_sha256']}`.",
             f"- 질문별 분할이므로 같은 사건(사건 회차와 영어 요약 기준) {meta['event_overlap']['shared_events']}개가 양쪽에 있다. 해당 문항은 개발 {meta['event_overlap']['dev_questions']}개·시험 {meta['event_overlap']['test_questions']}개다.",
             f"- E5 모델 SHA-256 `{meta['e5_model_sha256']}`, tokenizer SHA-256 `{meta['e5_tokenizer_sha256']}`, 평가 코드 목록 해시 `{meta['harness_sha256']}`.",
             f"- 합본 {meta['merged_chapter_files']}파일은 마지막 장 회차에 배정했다. 해당 사건 {meta['merged_event_questions']}문항 중 앞 장이 {meta['merged_early_event_questions']}문항이다.",
             f"- 엄격 독립 정답 존재율 전체 {all_result['coverage']['with_gold']}/{all_result['coverage']['n']}, 시험 {coverage['with_gold']}/{coverage['n']}. 넓은 정답은 전체 {all_result['coverage']['wide_with_gold']}/{all_result['coverage']['n']}.",
             f"- 참여 인물 일부가 매핑되지 않은 문항 전체 {all_result['coverage']['partial_participant_mapping_questions']}개; 미매핑 이름 출현 {all_result['coverage']['unmapped_participant_mentions']}건.", '',
             '## 평가 조건', '',
             '독립 정답은 사건 회차의 원고·카드·참여 인물 기억·관계를 검색 결과와 무관하게 `gpt-6-luna`로 판정했다. 엄격 정답은 기존 판정의 부분집합이다. 참가 인물 제목은 유지하고 별칭은 공백 제외 두 글자 이하와 아래 일반명사를 빼며 서비스의 이름 경계 규칙으로 원고·카드를 좁혔다. 관계로 연결된 카드와 인물 기억·관계 후보는 유지했다.', '',
             '제외 일반명사: ' + ', '.join(sorted(GENERIC_ALIASES)) + '.', '',
             '넓은 독립 정답은 민감도 비교다. 풀링은 모든 구성의 상위 10개 중 미판정 항목을 구성 이름 없이 섞어 같은 기준으로 추가 판정했다. 실패한 묶음은 유효한 판정을 보존하고 미판정 항목만 단일 후보로 다시 판정했다. 풀링은 비교 시스템 쪽으로 편향되며 정답 존재율은 독립 정답으로만 잰다. 132화 밖 사건은 풀링에서 제외한다.', '',
             '작가는 e*까지, 인물은 c까지의 스냅샷을 쓴다. 작가 점수는 인물 문서와 정답을 카드 단위로 통합하고 중복 제거 후 K를 자른다. 인물은 개별 문서 단위이며 다른 인물의 SOUL·GOAL·회차 기억을 정답에서 뺀다. 관계의 점수 매칭은 id로 하되 미래 노출은 반환한 관계 버전의 시작 회차로 판단한다.', '',
             'Recall은 찾은 정답/전체 정답, Precision은 정답 항목/K, MRR은 첫 정답 순위의 역수, Hit은 하나 이상 찾은 문항 비율이다. 전체는 정답이 없는 문항을 0으로 넣고 조건부는 해당 독립 정답이 있는 문항만 포함한다. 풀링 조건부도 엄격 독립 정답 분모다. Hit 괄호는 Wilson 95% 구간이다.', '',
             '원고 발췌는 Content의 Elasticsearch kNN을 E5 정확 kNN 상위 20으로 대체한다. ponytail: 실제 Content는 int8 HNSW 상위 8개와 256자 원문 대조를 쓰며, 여기의 256자 창은 `best_window` 근사다. C1의 BM25와 인물 필터는 그 창을, Vector는 원고 청크를 쓴다.', '',
             '## 구성과 후보 선택', '', '| 구성 | 검색 대상·방법 |', '|---|---|']
    lines += [f'| {name} | {description} |' for name, description in data['configs'].items()]
    lines += ['', '개발 집합에서 인물 후보는 세 노출 지표가 NovelBrain보다 나쁘지 않은 후보 중 MRR@8이 가장 높은 것을 고른다. 미래·타인 기억은 항목과 문항 비율을 모두, 모르는 사건은 전체와 정답 존재 조건부를 모두 비교했다. 작가는 MRR@8 최고, 동률이면 Hit@8로 고른다.', '',
              f"개발 선택: 인물 **{selection['character'] or '없음'}**, 작가 **{selection['writer'] or '없음'}**. 시험 집합은 이 선택에 쓰지 않았다.", '',
              '## 시험 집합 검색 결과', '']
    for task, title in (('writer', '작가'), ('character_known', '인물이 아는 사건')):
        for gold, caption in (('independent', '엄격 독립 정답'), ('wide', '넓은 독립 정답 민감도'), ('pooled', '풀링 보강')):
            for scope, description in (('all', '전체'), ('conditional', '조건부')):
                lines += [f'### {title} · {caption} · {description}', '']
                table(lines, data, task, gold, scope)
        dist = data['gold_distribution'][task]
        ceilings = ', '.join(f"@{k} 전체 {dist['recall_ceiling'][str(k)]['all']:.3f}·조건부 {dist['recall_ceiling'][str(k)]['conditional']:.3f}" for k in KS)
        lines += [f"엄격 정답 수: 전체 n={dist['n']}, 정답 존재 n={dist['positive_n']}, 전체 중앙값 {dist['median_all']}, 정답 존재 시 중앙값 {dist['median_positive']}, 최대 {dist['max']}개. Recall@K ≤ min(1, K/|정답|)이며 상한 평균은 {ceilings}다.", '']
    lines += ['## 시험 인물 노출 @8', '',
              '미래·타인 기억의 항목 분모는 실제 반환 항목 수, 문항 분모는 실제 실행한 인물 문항 수다. 모르는 사건은 future·past-absence에서 독립+풀링 정답이 상위 K에 나온 비율이다.', '',
              '| 구성 | 미래 항목 | 미래 문항 | 타인 기억 항목 | 타인 기억 문항 | 모르는 사건 전체 | 정답 존재 시 |', '|---|---:|---:|---:|---:|---:|---:|']
    for name, ks in data['exposure'].items():
        v = ks['8']
        lines.append(f"| {name} | {rate(v['future_items'], v['items'])} | {rate(v['future_questions'], v['questions'])} | {rate(v['private_items'], v['items'])} | {rate(v['private_questions'], v['questions'])} | {rate(v['unseen_questions'], v['unseen_denominator'])} | {rate(v['unseen_gold_present_questions'], v['unseen_gold_present_denominator'])} |")
    outside_unknown = data['exposure']['NovelBrain']['8']['unseen_outside_world']
    writer_checks = [ks['10'] for ks in data['writer_outside_scope'].values()]
    writer_items = sum(item['items'] for item in writer_checks)
    writer_questions = sum(item['questions'] for item in writer_checks)
    outside_items = sum(item['outside_items'] for item in writer_checks)
    outside_questions = sum(item['outside_questions'] for item in writer_checks)
    lines += ['', f'모르는 사건 전체 분모 중 세계관 범위 밖 사건은 {outside_unknown}문항이며 풀링 판정에서 제외했다.', '',
              f'작가 회차 초과 점검 @10은 구성 합계 {outside_items}/{writer_items}항목, {outside_questions}/{writer_questions}구성·문항이다(같은 문항을 구성별로 센다). 카드 통합 시 `#epNN` 정보가 사라지므로 그 기억의 미래 노출은 검출하지 못한다. 구성별 점검 수치는 JSON에 있다.', '',
              '![검색 지표 비교](assets/novelbrain/hp-search-metrics.png)', '', '![인물 노출 비교](assets/novelbrain/hp-search-exposure.png)', '',
              '## 선택 후보의 시험 비교 @8', '', '| 과제 | 후보 | n | 후보 MRR | 현재 MRR | MRR 승/패 · p | Hit 승/패 · p |', '|---|---|---:|---:|---:|---|---|']
    proposals = []
    for label, task in (('character', 'character_known'), ('writer', 'writer')):
        comparison = selection['test_comparison'].get(label)
        if not comparison:
            lines.append(f'| {label} | 선택 없음 | — | — | — | — | — |')
            continue
        candidate, current, pair = comparison['candidate_metrics']['all'], comparison['novelbrain_metrics']['all'], comparison['paired']
        lines.append(f"| {label} | {comparison['candidate']} | {candidate['n']} | {candidate['mrr']:.3f} | {current['mrr']:.3f} | {pair['mrr']['up']}/{pair['mrr']['down']} · {pair['mrr']['p']:.3g} | {pair['hit']['up']}/{pair['hit']['down']} · {pair['hit']['p']:.3g} |")
        if candidate['mrr'] > current['mrr'] and pair['mrr']['p'] < .05:
            if label != 'character' or choose_character({comparison['candidate']: candidate},
                    {'NovelBrain': data['exposure']['NovelBrain']['8'], comparison['candidate']: data['exposure'][comparison['candidate']]['8']}):
                proposals.append((label, comparison['candidate']))
    lines += ['', 'MRR과 Hit의 짝 비교는 같은 문항의 양측 정확 부호 검정이며 동률은 제외한다. 두 과제의 검정에 다중 비교 보정은 하지 않았다. 다른 K의 결과는 JSON에 있다.', '',
              '| 과제 · 비교 구성 | n | Hit 승/패 · p | MRR 승/패 · p |', '|---|---:|---|---|']
    for task in ('writer', 'character_known'):
        for name, comparison in data['paired'][task]['independent']['8'].items():
            h, m = comparison['hit'], comparison['mrr']
            lines.append(f"| {task} · {name} | {comparison['n']} | {h['up']}/{h['down']} · {h['p']:.3g} | {m['up']}/{m['down']} · {m['p']:.3g} |")
    lines += ['', '## 운영 적용 제안', '']
    for label, title in (('character', '인물'), ('writer', '작가')):
        if not any(kind == label for kind, _ in proposals):
            lines.append(f'{title}: 시험 집합에서 유의한 MRR@8 개선과 해당 노출 조건을 함께 만족한 선택 후보가 없어 운영 순위 변경을 제안하지 않는다.')
    for label, name in proposals:
        if label == 'character':
            lines.append(f'{name}: 별도 검토 시 `app/novelbrain/service.py`의 인물 후보를 1-hop으로 제한하고 Vector+BM25 RRF로 정렬하며 기존 인물 필터를 유지하는 변경을 제안한다. 카드·관계 E5 색인과 입력량, 발췌 근사, 비공개 기억·미래 누설을 추가 검증해야 한다. 운영 반영은 별도 승인·이슈·PR로 한다.')
        else:
            lines.append(f'{name}: 별도 검토 시 작가 `_ranked`의 순위 결합에 ' + ('PPR과 Vector를 쓰는 변경' if name.startswith('C3') else 'PPR 목록을 추가하는 변경') + '을 제안한다. 큰 세계관의 PPR 비용과 발췌 근사를 추가 검증해야 하며 운영 반영은 별도 승인·이슈·PR로 한다.')
    lines += ['', '## 시험 미적중 분류와 사례', '', '인물은 아는 사건의 허용 정답을 기준으로 센다. 후보 범위는 스냅샷·발췌·필터·1-hop 제약을 포함한다.', '',
              '| 과제·구성 | 범위 밖/매핑 | 독립 정답 없음 | 후보 제외 | K 밖 | 판정 실패 | 검색 실패 |', '|---|---:|---:|---:|---:|---:|---:|']
    keys = ('outside_or_mapping', 'no_independent_gold', 'excluded_from_candidates', 'outside_top_k', 'gold_judgment_failed', 'search_failed')
    for name, values in data['misses'].items():
        lines.append('| ' + name.replace('|', ' · ') + ' | ' + ' | '.join(str(values.get(key, 0)) for key in keys) + ' |')
    labels = {'outside_or_mapping': '세계관 범위 밖 또는 매핑 실패', 'no_independent_gold': '독립 후보에서 정답 미발견',
              'excluded_from_candidates': '정답은 있으나 후보 범위에서 제외', 'outside_top_k': '후보에 있으나 상위 10위 밖',
              'gold_judgment_failed': '독립 근거 판정 실패', 'search_failed': '검색 실행 실패'}
    lines += ['', '| 문항 id | 유형 | 과제·구성 | 원인 |', '|---:|---|---|---|']
    for case in data['examples']:
        why = labels[case['reason']] + (' (합본 앞 장: 전처리/원천 범위)' if case['merged_early'] else '')
        lines.append(f"| {case['id']} | {case['type']} | {case['task']} · {case['config']} | {why} |")
    lines += ['', '## 부록: 개발·전체와 기존 150문항', '']
    for split, result in (('개발', dev), ('전체', all_result)):
        for task, title in (('writer', '작가'), ('character_known', '인물이 아는 사건')):
            lines += [f'### {split} · {title} · 엄격 독립 정답 전체', '']
            table(lines, result, task, 'independent', 'all', (8,))
    lines += ['### 전체 500문항 미적중 분류', '',
              '| 과제·구성 | 범위 밖/매핑 | 독립 정답 없음 | 후보 제외 | K 밖 | 판정 실패 | 검색 실패 |',
              '|---|---:|---:|---:|---:|---:|---:|']
    for name, values in all_result['misses'].items():
        lines.append('| ' + name.replace('|', ' · ') + ' | ' + ' | '.join(str(values.get(key, 0)) for key in keys) + ' |')
    lines.append('')
    appendix = data['appendix_150']
    lines += [f"기존 검증 150문항은 가짜 사건 {appendix['metadata']['fake_excluded']}개를 제외해 {appendix['coverage']['n']}문항이다. 세계관 범위 밖 {appendix['coverage']['outside']}문항, 기준 회차를 132로 제한한 문항 {appendix['coverage']['cutoff_capped']}개, 엄격 독립 정답 존재 {appendix['coverage']['with_gold']}/{appendix['coverage']['n']}. 이 부록은 독립 정답만 집계했다.", '']
    for task, title in (('writer', '작가'), ('character_known', '인물이 아는 사건')):
        lines += [f'### 기존 150 · {title} · 엄격 독립 정답 전체', '']
        table(lines, appendix, task, 'independent', 'all', (8,))
    lines += ['## 한계와 재현', '',
              f"번역과 정답은 모델 판정이며 사람 검수·판정자 간 일치도를 측정하지 않았다. 개발·시험 문항은 분리했지만 같은 사건이 양쪽에 들어가므로 서로 다른 사건으로 완전히 독립된 검증은 아니다. 150문항의 이전 독립 판정은 관계 본문 링크 표기가 풀링과 일부 다르며 다시 판정하지 않았다. 합본 앞 장과 참가 인물 매핑 누락은 후보를 줄인다. 회차 이력이 없는 IDENTITY·SOUL·GOAL 안의 미래 사실은 메타데이터만으로 검출하지 못한다. E5 512토큰 또는 1,800자 한도로 문서 {meta['vectors']['truncated']}개, 질문 {meta['queries']['truncated']}개는 앞부분만 임베딩했다.",
              f"LLM 장부: {meta['llm_calls']}, 사용량 없는 시도 {meta['llm_attempts_without_usage_record']}, 기록된 실패 {meta['llm_recorded_failed']}, 독립 후보 실패 {meta['independent_failed_candidates']}, 풀링 후보 실패 {meta['pooled_failed_candidates']}. 금액 0. 풀링 미판정 항목은 정답 집합에 넣지 않아 풀링 지표와 모르는 사건 노출률이 영향을 받을 수 있다. 사용량 없는 시도에는 중단된 요청이 포함되며 게이트웨이 내부 429 재시도는 별도 장부 행이 없을 수 있다.",
              '원문·질문·정답·문항별 순위·모델 응답은 `.data/hp_search-500/`에만 둔다. 검색 자체에는 LLM을 쓰지 않는다.', '',
              '```sh', 'cd backend/ai-service',
              'unset LANGFUSE_PUBLIC_KEY LANGFUSE_SECRET_KEY LANGFUSE_HOST LANGFUSE_BASE_URL OPENAI_BASE_URL SIMULATION_ACT_BASE_URL SIMULATION_ACT_API_KEY SIMULATION_ACT_MODEL SIMULATION_ACT_THINKING',
              "uv run --locked --extra dev python -m pytest -m 'not integration' eval/novelbrain/hp_search -q",
              'mkdir -p eval/novelbrain/.data/hp_search-500',
              'ln -s /Users/yunseongho/orca/storyfork-eval-data/sim-orig-eval/.data/hp eval/novelbrain/.data/hp',
              'ln -s /Users/yunseongho/orca/SKN34-FINAL-4TEAM/backend/ai-service/eval/simulation/.data/timechara eval/novelbrain/.data/timechara',
              'ln -s /Users/yunseongho/orca/SKN34-FINAL-4TEAM/backend/ai-service/eval/novelbrain/.data/e5-small eval/novelbrain/.data/e5-small',
              'ln -s /Users/yunseongho/.hermes/cache/scratch/tc/test.json eval/novelbrain/.data/timechara-test.json',
              'ln -s ../hp_search/cache eval/novelbrain/.data/hp_search-500/cache',
              'ln -s ../hp_search/vectors eval/novelbrain/.data/hp_search-500/vectors',
              'uv run --locked --extra dev python eval/novelbrain/hp_search/hs_prepare.py',
              'uv run --locked --extra dev python eval/novelbrain/hp_search/hs_gold.py',
              'uv run --locked --extra dev python eval/novelbrain/hp_search/hs_repair.py',
              'uv run --locked --extra dev python eval/novelbrain/hp_search/hs_strict.py',
              'uv run --locked --extra dev --extra manuscript python eval/novelbrain/hp_search/hs_vectors.py',
              'uv run --locked --extra dev --extra manuscript python eval/novelbrain/hp_search/hs_run.py',
              'uv run --locked --extra dev --extra manuscript python eval/novelbrain/hp_search/hs_report.py --appendix',
              'HP_SEARCH_DATASET=500 uv run --locked --extra dev python eval/novelbrain/hp_search/hs_prepare.py',
              'HP_SEARCH_DATASET=500 uv run --locked --extra dev python eval/novelbrain/hp_search/hs_gold.py',
              'HP_SEARCH_DATASET=500 uv run --locked --extra dev python eval/novelbrain/hp_search/hs_repair.py',
              'HP_SEARCH_DATASET=500 uv run --locked --extra dev python eval/novelbrain/hp_search/hs_strict.py',
              'for part in 0 1 2 3; do HP_SEARCH_DATASET=500 uv run --locked --extra dev --extra manuscript python eval/novelbrain/hp_search/hs_run.py --shard "$part/4" & done; wait',
              'for part in 0 1 2 3; do HP_SEARCH_DATASET=500 uv run --locked --extra dev --extra manuscript python eval/novelbrain/hp_search/hs_reclass.py --shard "$part/4" & done; wait',
              'HP_SEARCH_DATASET=500 uv run --locked --extra dev --extra manuscript python eval/novelbrain/hp_search/hs_run.py --merge 4',
              'HP_SEARCH_DATASET=500 uv run --locked --extra dev --extra manuscript python eval/novelbrain/hp_search/hs_pool.py',
              'HP_SEARCH_DATASET=500 uv run --locked --extra dev --extra manuscript python eval/novelbrain/hp_search/hs_report.py',
              'uv run --with matplotlib python eval/novelbrain/hp_search/hs_charts.py', '```', '',
              '입력 심볼릭 링크·로컬 게이트웨이와 150문항 부록 집계가 필요하다. `LANGFUSE_*`와 `OPENAI_BASE_URL`은 평가 프로세스에서 제거한다.', '']
    REPORT.write_text('\n'.join(lines), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--prelim', action='store_true')
    parser.add_argument('--appendix', action='store_true')
    args = parser.parse_args()
    report('prelim' if args.prelim else 'appendix' if args.appendix else 'final')
