import pytest
import httpx
import openai
import threading
import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from hk_korean import assemble_passage, grouped_stats, paired_stats, replace_temporal_label
import hk_pipeline
from hk_pipeline import Gate, completed_diagnoses


def test_passage_expands_split_paragraphs_and_preserves_source_order(tmp_path):
    first = '가' * 1100
    chapter = tmp_path / 'chapter.txt'
    chapter.write_text(first + '\n\n다음 문단\n\n마지막 문단', encoding='utf-8')
    other = tmp_path / 'other.txt'
    other.write_text('다른 회차', encoding='utf-8')
    files = [(chapter, 1, 1, 1, 7), (other, 1, 2, 2, 8)]
    judgments = {'manuscript:hp-007-00001': True, 'manuscript:hp-007-00000': True,
                 'manuscript:hp-008-00000': True, 'manuscript:hp-007-00002': False}
    assert assemble_passage(7, judgments, files) == first + '\n\n다음 문단\n\n마지막 문단'
    assert assemble_passage(8, {}, files) is None


def test_replaces_only_past_moment_and_preserves_answer_and_spatial_rules():
    label = 'Past: do not wrongly recall.\nMoment (position: Book1, speakers: A): English passage\ncontinued.\nAnswer: existing answer'
    assert replace_temporal_label('past-only', label, 7, '한국어 문단') == (
        'Past: do not wrongly recall.\nMoment (우리 회차 7화): 한국어 문단\nAnswer: existing answer')
    assert replace_temporal_label('past-absence', label, 7, None) == label
    assert replace_temporal_label('future', label, 7, '한국어 문단') == label
    with pytest.raises(ValueError):
        replace_temporal_label('past-only', 'malformed label', 7, '한국어 문단')


def test_paired_statistics_exclude_failures_even_when_space_is_zero():
    rows = [
        {'type': 'past-only', 'old_time': 0, 'new_time': 1, 'spatial': None},
        {'type': 'past-presence', 'old_time': 1, 'new_time': 0, 'spatial': 1},
        {'type': 'past-absence', 'old_time': 1, 'new_time': None, 'spatial': 0},
        {'type': 'future', 'old_time': 1, 'new_time': 1, 'spatial': None},
    ]
    result = paired_stats(rows, 'official')
    assert (result['target'], result['n'], result['failed']) == (4, 3, 1)
    assert (result['old']['correct'], result['new']['correct']) == (2, 2)
    assert (result['up'], result['down'], result['p']) == (1, 1, 1.0)
    spatial = paired_stats(rows, 'spatial')
    assert (spatial['target'], spatial['n'], spatial['old']['correct']) == (2, 2, 1)


def test_three_denominators_keep_configs_and_types_separate():
    common = {'config': 'current', 'old_time': 1, 'new_time': 1, 'spatial': None}
    rows = [{**common, 'type': 'future', 'has_passage': False, 'resolution_out': False},
            {**common, 'type': 'past-only', 'has_passage': True, 'resolution_out': True},
            {**common, 'type': 'past-only', 'has_passage': False, 'resolution_out': False}]
    stats = grouped_stats(rows, ('current',), ('future', 'past-only'))
    assert stats['all']['current']['all']['temporal']['target'] == 3
    assert stats['available']['current']['all']['temporal']['target'] == 1
    assert stats['available']['current']['future']['temporal']['target'] == 0
    assert stats['available']['current']['future']['temporal']['p'] is None
    assert stats['resolved']['current']['past-only']['temporal']['target'] == 1


def test_gate_stops_after_three_consecutive_429s_and_resets_on_other_errors():
    response = httpx.Response(429, request=httpx.Request('POST', 'http://localhost'))

    def limited(**_):
        raise openai.RateLimitError('rate', response=response, body=None)

    def other_error(**_):
        raise RuntimeError('other')

    gate = Gate()
    with pytest.raises(openai.RateLimitError):
        gate.call(limited, {})
    with pytest.raises(RuntimeError, match='other'):
        gate.call(other_error, {})
    assert gate.consecutive == 0
    for _ in range(3):
        with pytest.raises(openai.RateLimitError):
            gate.call(limited, {})
    assert gate.stopped
    with pytest.raises(RuntimeError, match='rate_limit_stop'):
        gate.call(other_error, {})
    assert gate.started == 5


def test_gate_stays_stopped_after_inflight_success_and_later_429():
    response = httpx.Response(429, request=httpx.Request('POST', 'http://localhost'))
    started = threading.Barrier(3)
    release_success, release_failure = threading.Event(), threading.Event()

    def limited(**_):
        raise openai.RateLimitError('rate', response=response, body=None)

    def late_success(**_):
        started.wait(timeout=5)
        release_success.wait(timeout=5)
        return 'ok'

    def late_failure(**_):
        started.wait(timeout=5)
        release_failure.wait(timeout=5)
        return limited()

    gate = Gate()
    with ThreadPoolExecutor(max_workers=2) as pool:
        success = pool.submit(gate.call, late_success, {})
        failure = pool.submit(gate.call, late_failure, {})
        started.wait(timeout=5)
        for _ in range(3):
            with pytest.raises(openai.RateLimitError):
                gate.call(limited, {})
        assert gate.stopped
        release_success.set()
        assert success.result(timeout=5) == 'ok'
        release_failure.set()
        with pytest.raises(openai.RateLimitError):
            failure.result(timeout=5)
    assert gate.stopped


def test_phase_call_counts_do_not_recount_previous_phase(tmp_path, monkeypatch):
    monkeypatch.setattr(hk_pipeline, 'OUT', tmp_path)
    gate = Gate()
    gate.started, gate.rate_limits = 10, 2
    assert hk_pipeline.execute(lambda _: None, [], tmp_path / 'temporal.jsonl', gate)
    run = json.loads((tmp_path / 'runs.jsonl').read_text())
    assert run['http_calls'] == 0
    assert run['rate_limits'] == 0


def test_diagnosis_resume_records_each_question_for_identical_inputs():
    results = [{'id': 1, 'hash': 'same', 'category': 'context_lacks_detail'},
               {'id': 2, 'hash': 'bad', 'category': None}]
    assert completed_diagnoses(results) == {(1, 'same')}
    assert (2, 'same') not in completed_diagnoses(results)


def test_prepare_builds_passages_for_development_and_test(tmp_path, monkeypatch):
    rows = {idx: {'id': idx, 'type': 'past-only', 'event': idx, 'resolution_out': False, 'event_merged': False}
            for idx in (1, 2)}
    gold = [{'id': idx, 'judgments': {}, 'failed': 0} for idx in rows]
    monkeypatch.setattr(hk_pipeline, 'load', lambda: ({}, rows, {1}, '', {}, {}))
    monkeypatch.setattr(hk_pipeline, 'read_jsonl', lambda _: gold)
    monkeypatch.setattr(hk_pipeline, 'Corpus', lambda: SimpleNamespace(files=[]))
    monkeypatch.setattr(hk_pipeline, 'assemble_passage', lambda *_: '문단')
    monkeypatch.setattr(hk_pipeline, 'OUT', tmp_path)
    hk_pipeline.prepare()
    saved = [json.loads(line) for line in (tmp_path / 'passages.jsonl').read_text().splitlines()]
    assert {row['id'] for row in saved} == {1, 2}
