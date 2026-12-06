import math
import csv

import pytest

from kq_quality import agreement, balanced_sample, quality_summary
from kq_run import is_blank, near_duplicates, parse_audit
import kq_run


def test_balanced_sample_is_deterministic_and_spreads_works():
    rows = [{'id': f'{work}-{i}', 'work': work} for work in 'abcd' for i in range(6)]
    picked = balanced_sample(rows, 10, 20261205)
    assert picked == balanced_sample(list(reversed(rows)), 10, 20261205)
    assert len({r['id'] for r in picked}) == 10
    counts = [sum(r['work'] == work for r in picked) for work in 'abcd']
    assert max(counts) - min(counts) == 1
    with pytest.raises(ValueError):
        balanced_sample(rows, 25, 20261205)


def test_agreement_ignores_incomplete_pairs_and_handles_degenerate_kappa():
    result = agreement([('valid', 'valid'), ('valid', 'defect'), ('defect', 'defect'), (None, 'valid')])
    assert result['n'] == 3
    assert result['excluded'] == 1
    assert result['agreement'] == pytest.approx(2 / 3)
    assert result['kappa'] == pytest.approx(0.4)
    assert agreement([(1, 1), (1, 1)])['kappa'] is None


def test_quality_summary_is_strict_and_does_not_treat_unknown_as_valid():
    records = [({'verdict': 'valid'}, {'verdict': 'valid'}),
               ({'verdict': 'valid'}, {'verdict': 'defect'}),
               ({'verdict': 'unknown'}, {'verdict': 'valid'}),
               (None, {'verdict': 'valid'})]
    summary = quality_summary(records)
    assert summary['strict_valid'] == 1
    assert summary['each_valid'] == [2, 3]
    assert summary['incomplete'] == 1
    assert math.isclose(summary['strict_rate'], 0.25)
    assert summary['wilson_lower'] < 0.25
    assert summary['decision'] == '결정 필요'


def test_audit_rejects_incomplete_or_invalid_checks():
    assert parse_audit('{"event": "yes"}') is None
    text = '{"event":"yes","temporal":"unknown","presence":"yes","question":"no","scoring":"yes"}'
    result = parse_audit(text)
    assert result['verdict'] == 'defect'
    assert result['defects'] == ['question']


def test_human_review_csv_keeps_long_source_in_readable_episode_cells(tmp_path, monkeypatch):
    monkeypatch.setattr(kq_run, 'QUALITY', tmp_path)
    monkeypatch.setattr(kq_run, 'TYPES', ('future',))
    rows = [{'id': f'w-{i}', 'work': 'w', 'data_type': 'future', 'character': 'c', 'cutoff': 2,
             'event_episode': 2, 'event_summary': 'summary', 'participants': ['c'], 'question': 'q',
             'temporal_label': 't', 'spatial_label': '-'} for i in range(15)]
    works = {'w': {'episodes': [{'number': 1, 'text': 'a' * 70000}, {'number': 2, 'text': 'b' * 70000}]}}
    kq_run.human_review(rows, {'future': {'audit': [r['id'] for r in rows]}}, {}, works)
    with (tmp_path / 'human-review.csv').open(newline='', encoding='utf-8') as file:
        first = next(csv.DictReader(file))
    assert len(first['source_episode_1']) == 70000
    assert len(first['source_episode_2']) == 70000
    assert all(not value for key, value in first.items() if key.startswith('human_'))


def test_human_review_does_not_reveal_disagreement_through_row_order(tmp_path, monkeypatch):
    monkeypatch.setattr(kq_run, 'QUALITY', tmp_path)
    monkeypatch.setattr(kq_run, 'TYPES', ('future',))
    rows = [{'id': f'w-{i:02d}', 'work': 'w', 'data_type': 'future', 'character': 'c', 'cutoff': 1,
             'event_episode': 1, 'event_summary': 's', 'participants': ['c'], 'question': 'q',
             'temporal_label': 't', 'spatial_label': '-'} for i in range(15)]
    disagree = {row['id'] for row in rows[:8]}
    audit = {row['id']: {'gpt-6.2-sol': {'verdict': 'valid'},
                         'gpt-6.1-terra': {'verdict': 'defect' if row['id'] in disagree else 'valid'}}
             for row in rows}
    selected = kq_run.human_review(rows, {'future': {'audit': [r['id'] for r in rows]}}, audit,
                                   {'w': {'episodes': [{'number': 1, 'text': 'source'}]}})
    assert selected['by_type']['future']['disagreement'] == 8
    assert set(selected['ids'][:8]) != disagree


def test_global_near_duplicates_exclude_exact_matches():
    pairs, ids = near_duplicates([('a', 'abcdefghijkl'), ('b', 'abcdefghijkx'),
                                  ('c', 'abcdefghijkl'), ('d', 'qrstuvwxyzab')])
    assert pairs == 2
    assert ids == {'a', 'b', 'c'}
    assert near_duplicates([('short', 'abcdefghij'), ('long', 'abcdefghijkl')])[0] == 1


def test_blank_fields_include_whitespace_and_empty_lists_not_numeric_zero():
    assert all(is_blank(value) for value in (None, '', '  \t', []))
    assert not any(is_blank(value) for value in (0, '-', ['name']))
