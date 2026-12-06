"""개발 집합에서 고정 후보를 선택한다."""
from statistics import median
from hs_core import known_gold, score_ref, writer_gold


def choose_writer(scores):
    return max(scores, key=lambda name: (scores[name]['mrr'], scores[name]['hit']), default=None)


def choose_examples(cases):
    chosen, seen = [], set()
    for task in ('writer', 'character'):
        for config in ('NovelBrain', 'Candidate'):
            group = [case for case in cases if case['task'] == task and case['config'] == config]
            for reasons in (('excluded_from_candidates', 'outside_top_k', 'no_independent_gold', 'outside_or_mapping'),
                            ('no_independent_gold', 'outside_top_k', 'excluded_from_candidates', 'outside_or_mapping')):
                case = next((case for reason in reasons for case in group if case['reason'] == reason and case['id'] not in seen), None)
                if case:
                    chosen.append(case)
                    seen.add(case['id'])
    seen_reasons = {case['reason'] for case in chosen}
    for case in sorted(cases, key=lambda case: case['reason'] in seen_reasons):
        if len(chosen) == 10:
            break
        if case['id'] not in seen:
            chosen.append(case)
            seen.add(case['id'])
    return chosen


def eligible_ids(gold, candidates):
    return {score_ref(ref) for ref in gold} & {score_ref(ref) for ref in candidates}


def scoring_gold(refs, task, episode, episodes, actor, character_ids):
    refs = {score_ref(ref) for ref in refs}
    return writer_gold(refs, episode, episodes) if task == 'writer' else known_gold(refs, actor, episode, episodes, character_ids)


def needs_strict(record, source_stamp):
    return record is None or record.get('source_stamp') != source_stamp


def overlap_counts(groups, dev, test):
    shared = {groups[idx] for idx in dev} & {groups[idx] for idx in test}
    return {'events': len(set(groups.values())), 'shared_events': len(shared),
            'dev_questions': sum(groups[idx] in shared for idx in dev), 'test_questions': sum(groups[idx] in shared for idx in test)}


def reusable_pool(record, stamp, refs):
    if not record or record.get('gold_stamp') != stamp:
        return {}
    return {ref: value for ref, value in record['judgments'].items() if ref in refs}


def retry_pool_individually(record, stamp):
    return bool(record and record.get('gold_stamp') == stamp and record.get('failed'))


def choose_character(scores, exposure):
    pairs = (('future_items', 'items'), ('future_questions', 'questions'), ('private_items', 'items'),
             ('private_questions', 'questions'), ('unseen_questions', 'unseen_denominator'),
             ('unseen_gold_present_questions', 'unseen_gold_present_denominator'))

    def rate(row, numerator, denominator):
        return row[numerator] / row[denominator] if row[denominator] else 0.0

    baseline = exposure['NovelBrain']
    eligible = {name: score for name, score in scores.items()
                if all(rate(exposure[name], n, d) <= rate(baseline, n, d) for n, d in pairs)}
    return choose_writer(eligible)


def gold_distribution(golds, ks):
    counts = [len(gold) for gold in golds]
    positive = [count for count in counts if count]
    ceilings = {}
    for k in ks:
        total = sum(min(1.0, k / count) for count in positive)
        ceilings[str(k)] = {'all': total / len(counts) if counts else 0.0,
                            'conditional': total / len(positive) if positive else 0.0}
    return {'n': len(counts), 'positive_n': len(positive), 'median_all': median(counts) if counts else 0,
            'median_positive': median(positive) if positive else 0, 'max': max(counts, default=0), 'recall_ceiling': ceilings}
