from kc_run import allocate, pending_rows, progress_line, strict_binary


def test_allocate_is_proportional_and_sums_to_total():
    counts = {'future': 81, 'past-only': 92, 'past-absence': 13, 'past-presence': 46}
    out = allocate(counts, 100)
    assert out == {'future': 35, 'past-only': 40, 'past-absence': 5, 'past-presence': 20}
    assert allocate({'a': 1, 'b': 1}, 5) == {'a': 1, 'b': 1}


def test_resume_skips_finished_and_retries_model_failure():
    rows = [{'id': i, 'work': 'w'} for i in ('a', 'b', 'c', 'd')]
    stages = {'w': {'v2-a': {'stage': 'accepted'}, 'v2-b': {'stage': 'quote'}, 'v2-c': {'stage': 'model_failure'}}}
    assert [r['id'] for r in pending_rows(rows, stages)] == ['c', 'd']


def test_strict_binary_agreement_counts_only_complete_pairs():
    claude = {'1': ('valid', 'valid'), '2': ('valid', 'defect'), '3': ('defect', 'defect'), '4': (None, 'valid')}
    gpt = {'1': ('valid', 'valid'), '2': ('valid', 'valid'), '3': ('defect', 'unknown'), '4': ('valid', 'valid')}
    out = strict_binary(claude, gpt)
    assert out['n'] == 3 and out['agreement'] == 2 / 3 and out['excluded'] == 1
    assert out['claude_strict'] == 1 and out['gpt_strict'] == 2


def test_progress_line_has_counts_only():
    assert progress_line(3, 52, 40, 2) == '작품 3/52, 통과 문항 40, 실패 2'
