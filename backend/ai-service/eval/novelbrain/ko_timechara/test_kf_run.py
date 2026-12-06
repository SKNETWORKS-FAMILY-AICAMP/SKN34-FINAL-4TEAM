import kf_run as kf

STORE = {'a': {'verdict': 'valid', 'defects': []}, 'b': {'verdict': 'defect', 'defects': ['temporal', 'scoring']},
         'c': {'verdict': 'incomplete', 'defects': []}, 'd': {'verdict': 'valid', 'defects': []}}


def test_decide_thresholds():
    assert [kf.decide(x) for x in (0.9, 0.85, 0.8, 0.7, 0.69)] == ['사용 가능', '사용 가능', '걸러서 사용', '걸러서 사용', '다시 만들기']


def test_type_summary_counts_incomplete_and_missing_as_not_valid():
    out = kf.type_summary(['a', 'b', 'c', 'd', 'zz'], STORE)
    assert (out['n'], out['valid'], out['incomplete']) == (5, 2, 2)
    assert out['defects'] == {'temporal': 1, 'scoring': 1} and out['decision'] == '다시 만들기'


def test_majority_valid_needs_two_and_incomplete_is_not_valid():
    other = {'a': {'verdict': 'valid'}, 'b': {'verdict': 'valid'}, 'c': {'verdict': 'valid'}}
    assert kf.majority_valid((STORE, other, {}), 'a') and not kf.majority_valid((STORE, other, {}), 'b')
    assert not kf.majority_valid((STORE, other, {}), 'c')


def test_filter_valid_and_count_table():
    rows = [{'id': i, 'work': 'w1' if i != 'd' else 'w2', 'data_type': 'future'} for i in 'abcd']
    valid = kf.filter_valid(rows, STORE)
    assert [r['id'] for r in valid] == ['a', 'd']
    assert kf.count_table(valid)['w1']['future'] == 1 and kf.count_table(valid)['w2']['total'] == 1


def test_pair_agreement_excludes_incomplete():
    left = {'a': 'valid', 'b': 'defect', 'c': None}.get
    right = {'a': 'valid', 'b': 'valid', 'c': 'valid'}.get
    out = kf.pair_agreement(['a', 'b', 'c'], left, right)
    assert out['verdict']['n'] == 2 and out['verdict']['agreement'] == 0.5
