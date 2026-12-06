import pytest

from kv_pilot import choose_works, exact_quote, yield_summary


def test_selection_is_seeded_distinct_and_order_independent():
    rows = ([{'id': f'c{i}', 'kind': 'classic', 'genre': '고전'} for i in range(4)]
            + [{'id': f'w{i}-{j}', 'kind': 'web', 'genre': f'g{i}'} for i in range(6) for j in range(2)])
    picked = choose_works(rows, 20261205)
    assert picked == choose_works(list(reversed(rows)), 20261205)
    assert len(picked) == 8
    assert sum(row['kind'] == 'classic' for row in picked) == 2
    assert len({row['genre'] for row in picked if row['kind'] == 'web'}) == 6
    with pytest.raises(ValueError):
        choose_works(rows[:-2], 20261205)


def test_quote_must_match_original_episode_verbatim():
    episodes = {1: '첫 문장.\n둘째 문장.', 2: '다른 문장.'}
    assert exact_quote(episodes, 1, '둘째 문장.')
    assert not exact_quote(episodes, 2, '둘째 문장.')
    assert not exact_quote(episodes, 1, '둘째  문장.')
    assert not exact_quote(episodes, 1, '')
    assert not exact_quote(episodes, 3, '첫 문장.')
    assert not exact_quote(episodes, [], '첫 문장.')


def test_yield_counts_failures_without_replacement():
    rows = [
        {'type': 'future', 'stage': 'accepted'},
        {'type': 'future', 'stage': 'quote'},
        {'type': 'future', 'stage': 'second_review'},
        {'type': 'past-only', 'stage': 'model_failure'},
    ]
    assert yield_summary(rows)['future'] == {
        'candidates': 3, 'accepted': 1, 'dropped': {'quote': 1, 'second_review': 1},
    }
    assert yield_summary(rows)['past-only']['dropped'] == {'model_failure': 1}
    assert yield_summary(rows)['past-absence']['candidates'] == 0
