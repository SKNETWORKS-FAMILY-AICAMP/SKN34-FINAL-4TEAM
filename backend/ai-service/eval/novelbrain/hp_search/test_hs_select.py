"""개발 집합에서만 후보를 고르는 규칙."""
from hs_select import choose_character, choose_examples, choose_writer, eligible_ids, gold_distribution, needs_strict, overlap_counts, reusable_pool, retry_pool_individually, scoring_gold


def test_character_selection_rejects_any_worse_leak_before_comparing_mrr():
    base = {'items': 10, 'questions': 2, 'future_items': 0, 'future_questions': 0, 'private_items': 0, 'private_questions': 0,
            'unseen_questions': 0, 'unseen_denominator': 2, 'unseen_gold_present_questions': 0, 'unseen_gold_present_denominator': 1}
    leaks = {'NovelBrain': base, 'C1': {**base, 'future_items': 1}, 'C2': dict(base)}
    scores = {'C1': {'mrr': .9, 'hit': .9}, 'C2': {'mrr': .6, 'hit': .7}}
    assert choose_character(scores, leaks) == 'C2'
    assert choose_character(scores, {**leaks, 'C2': {**base, 'unseen_questions': 1}}) is None


def test_writer_tie_breaks_on_hit():
    assert choose_writer({'C3': {'mrr': .4, 'hit': .7}, 'C4': {'mrr': .4, 'hit': .8}}) == 'C4'


def test_failure_examples_cover_both_tasks_and_both_configs_without_duplicate_questions():
    cases = [{'id': task_index * 10 + config_index * 3 + reason_index, 'task': task, 'config': config, 'reason': reason}
             for task_index, task in enumerate(('writer', 'character'))
             for config_index, config in enumerate(('NovelBrain', 'Candidate'))
             for reason_index, reason in enumerate(('no_independent_gold', 'outside_top_k', 'excluded_from_candidates'))]
    cases[:0] = [{'id': idx, 'task': 'writer', 'config': 'NovelBrain', 'reason': 'no_independent_gold'} for idx in (100, 101, 102)]
    chosen = choose_examples(cases)
    assert len(chosen) == 10
    assert len({case['id'] for case in chosen}) == 10
    assert {(case['task'], case['config']) for case in chosen} == {
        (task, config) for task in ('writer', 'character') for config in ('NovelBrain', 'Candidate')}
    assert {case['reason'] for case in chosen} == {'no_independent_gold', 'outside_top_k', 'excluded_from_candidates'}


def test_gold_count_distribution_and_recall_ceiling_use_explicit_denominators():
    out = gold_distribution([set(range(20)), set()], (10,))
    assert out['n'] == 2 and out['positive_n'] == 1 and out['median_positive'] == 20 and out['max'] == 20
    assert out['recall_ceiling']['10'] == {'all': .25, 'conditional': .5}


def test_candidate_eligibility_matches_relation_id_across_versions():
    assert eligible_ids({'relation:r@v2', 'card:x'}, {'relation:r@v8', 'card:y'}) == {'relation:r'}


def test_strict_subset_is_recomputed_only_if_source_gold_changes():
    assert needs_strict(None, 'x')
    assert not needs_strict({'source_stamp': 'x'}, 'x')
    assert needs_strict({'source_stamp': 'x'}, 'y')


def test_gold_scope_uses_relation_start_while_exposure_uses_version():
    refs = {'relation:r@v8', 'card:a#ep08'}
    episodes = {'relation:r': 2, 'card:a': 1}
    assert scoring_gold(refs, 'writer', 5, episodes, 'a', {'a'}) == {'relation:r'}
    assert scoring_gold(refs, 'character', 5, episodes, 'a', {'a'}) == {'relation:r'}


def test_event_overlap_counts_both_split_and_question_denominators():
    groups = {1: 'x', 2: 'x', 3: 'y', 4: 'z'}
    assert overlap_counts(groups, [1, 3], [2, 4]) == {'events': 3, 'shared_events': 1, 'dev_questions': 1, 'test_questions': 1}


def test_pooled_retry_keeps_only_prior_decisions_for_same_run():
    old = {'gold_stamp': 'same', 'judgments': {'a': True, 'b': False}}
    assert reusable_pool(old, 'same', {'a', 'c'}) == {'a': True}
    assert reusable_pool(old, 'new', {'a', 'c'}) == {}
    assert retry_pool_individually({'gold_stamp': 'same', 'judgments': {}, 'failed': 80}, 'same')
    assert not retry_pool_individually({'gold_stamp': 'other', 'judgments': {}, 'failed': 80}, 'same')
