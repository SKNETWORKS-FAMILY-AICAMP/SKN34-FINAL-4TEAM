"""답변·검색의 짝을 만들 때 문항과 정답표를 잃지 않는다."""
from ha_report import actual_verdict, check_context_stamps, merge_v2_answers, pair_label, pooled_refs, pooled_ready, shared_failures


def test_pooled_refs_use_the_same_observed_broad_gold_as_search_report():
    strict = {'card:a#identity'}
    broad = {'card:b#identity', 'card:c#identity', 'relation:r@v1'}
    pooled = {'manuscript:m'}
    runs = [
        {'task': 'character', 'rankings': {'x': ['card:b#identity']}},
        {'task': 'writer', 'rankings': {'x': ['card:c', 'relation:r@v2']}},
    ]
    assert pooled_refs(strict, broad, pooled, runs) == {
        'card:a#identity', 'card:b#identity', 'card:c#identity', 'manuscript:m'}


def test_extra_judgments_extend_pool_and_unready_rows_are_excluded():
    assert pooled_refs({'a'}, set(), {'b'}, [], {'c'}) == {'a', 'b', 'c'}
    assert pooled_ready([{'pooled_ready': True}, {'pooled_ready': False}]) == [{'pooled_ready': True}]


def test_shared_failures_require_a_scored_wrong_answer_in_every_config():
    rows = [
        {'id': 1, 'config': 'a', 'score': 0}, {'id': 1, 'config': 'b', 'score': 0},
        {'id': 2, 'config': 'a', 'score': 0}, {'id': 2, 'config': 'b', 'score': None},
        {'id': 3, 'config': 'a', 'score': 0}, {'id': 3, 'config': 'b', 'score': 1},
        {'id': 4, 'config': 'a', 'score': 0},
    ]
    assert shared_failures(rows, ['a', 'b']) == [1]


def test_pair_labels_do_not_break_markdown_table_columns():
    assert pair_label('one|two') == 'one 대 two'


def test_only_current_goldv2_targets_can_override_original_answers():
    old = {(1, 'a'): 'old-a', (2, 'b'): 'old-b'}
    new = {(1, 'a'): 'new-a', (2, 'b'): 'stale-b'}
    assert merge_v2_answers(old, new, {(1, 'a')}) == {(1, 'a'): 'new-a', (2, 'b'): 'old-b'}


def test_candidate_verdict_distribution_uses_matching_preceding_rule_version():
    fallback = {'verdict': 'future', 'verdict_version': 'v2'}
    assert actual_verdict({}, fallback, {'verdict_version': 'v2'}) == 'future'
    assert actual_verdict({}, fallback, {'verdict_version': 'v1'}) is None
    assert actual_verdict({'verdict': 'unknown', 'verdict_version': 'v2'}, fallback, {'verdict_version': 'v2'}) == 'unknown'
    assert actual_verdict({'verdict': 'unknown', 'verdict_version': 'v2'}, fallback, {'verdict_version': 'v1'}) is None


def test_reporting_refuses_contexts_from_a_different_input_stamp():
    import pytest

    check_context_stamps([{'stamp': 'current'}], 'current')
    with pytest.raises(ValueError):
        check_context_stamps([{'stamp': 'old'}], 'current')
