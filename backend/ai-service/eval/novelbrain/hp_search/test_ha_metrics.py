"""인물 답변 평가의 실패 분모와 문항 짝을 확인한다."""
import pytest

from ha_metrics import agreement_stats, cluster_interval, cluster_sign_test, cross_tab, holm, paired, summarize


def test_summary_uses_public_type_weights_and_excludes_only_failed_scores():
    rows = [
        {'type': 'future', 'score': 1}, {'type': 'future', 'score': None},
        {'type': 'past-only', 'score': 0},
        {'type': 'past-absence', 'score': 1}, {'type': 'past-presence', 'score': 0},
    ]
    result = summarize(rows)
    assert (result['attempted'], result['scored'], result['failed']) == (5, 4, 1)
    assert result['mean'] == pytest.approx(0.5)
    assert result['weighted'] == pytest.approx(0.5)
    assert result['types']['future']['n'] == 1
    assert result['types']['future']['ci'][0] < 1


def test_missing_type_does_not_silently_renormalize_public_weights():
    assert summarize([{'type': 'future', 'score': 1}])['weighted'] is None


def test_paired_sign_test_matches_ids_and_excludes_failures():
    records = [
        {'id': 1, 'config': 'a', 'score': 1}, {'id': 1, 'config': 'b', 'score': 0},
        {'id': 2, 'config': 'a', 'score': 0}, {'id': 2, 'config': 'b', 'score': 1},
        {'id': 3, 'config': 'a', 'score': None}, {'id': 3, 'config': 'b', 'score': 1},
    ]
    assert paired(records, 'a', 'b') == {'n': 2, 'up': 1, 'down': 1, 'p': 1.0}


def test_cross_tab_keeps_missing_gold_separate_and_excludes_failed_scores():
    records = [
        {'score': 1, 'hit': True, 'gold_present': True},
        {'score': 0, 'hit': True, 'gold_present': True},
        {'score': 1, 'hit': False, 'gold_present': True},
        {'score': 0, 'hit': False, 'gold_present': False},
        {'score': None, 'hit': True, 'gold_present': True},
    ]
    out = cross_tab(records)
    assert out['all'] == {'hit_correct': 1, 'hit_wrong': 1, 'miss_correct': 1, 'miss_wrong': 1}
    assert out['conditional'] == {'hit_correct': 1, 'hit_wrong': 1, 'miss_correct': 1, 'miss_wrong': 0}
    assert out['failed'] == 1


def test_pooled_cross_tab_can_use_strict_gold_for_the_conditional_denominator():
    records = [
        {'score': 1, 'hit': True, 'gold_present': True, 'strict_present': False},
        {'score': 0, 'hit': True, 'gold_present': True, 'strict_present': True},
    ]
    out = cross_tab(records, condition_key='strict_present')
    assert out['all']['hit_correct'] == 1 and out['conditional']['hit_correct'] == 0
    assert out['conditional']['hit_wrong'] == 1


def test_paired_cluster_interval_is_reproducible_and_uses_whole_events():
    rows = [(1, 'event-a'), (1, 'event-a'), (-1, 'event-b'), (-1, 'event-b')]
    assert cluster_interval(rows, samples=200, seed=7) == cluster_interval(rows, samples=200, seed=7)
    low, high = cluster_interval(rows, samples=200, seed=7)
    assert low <= 0 <= high
    assert cluster_interval([], samples=10, seed=7) is None


def test_holm_adjusts_multiple_exploratory_tests_monotonically():
    adjusted = holm({'a': .01, 'b': .04, 'c': .03})
    assert adjusted == pytest.approx({'a': .03, 'b': .06, 'c': .06})


def test_agreement_reports_disagreement_and_kappa():
    result = agreement_stats([(1, 1), (1, 0), (0, 0), (0, 0)])
    assert result['n'] == 4 and result['agree'] == 3 and result['rate'] == .75
    assert result['kappa'] == pytest.approx(.5)
    assert result['confusion'] == {'11': 1, '10': 1, '00': 2}


def test_event_sign_flip_does_not_treat_same_event_as_six_independent_cases():
    assert cluster_sign_test([(1, 'same')] * 6) == 1
    assert cluster_sign_test([(1, str(i)) for i in range(6)]) == pytest.approx(.03125)
    assert cluster_sign_test([]) is None
