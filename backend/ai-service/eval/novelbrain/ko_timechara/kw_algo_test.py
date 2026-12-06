import hashlib
import json

import kw_algo_run
from app.novelbrain.service import ppr, rrf
from kw_algo import compare_recommendation, graph_inputs, graph_rank, overlap_summary, ranks_for, score_failures


def test_graph_uses_only_available_relations_and_literal_name_seeds():
    events = [
        {'id': 'e1', 'episode': 1, 'relations': [
            {'character': '가', 'fromEpisode': 1}, {'character': '나', 'fromEpisode': 2},
            {'character': '가', 'fromEpisode': 1}]},
        {'id': 'e2', 'episode': 2, 'relations': [{'character': '가', 'fromEpisode': 3}]},
        {'id': 'e3', 'episode': 3, 'relations': [{'character': '나', 'fromEpisode': 3}]},
    ]
    characters = [{'name': '가', 'aliases': []}, {'name': '나', 'aliases': ['별명']},
                  {'name': '다', 'aliases': []}]
    nodes, edges, seeds = graph_inputs(events, characters, '가', '별명에게 물어봄', 2)
    assert set(edges) == {('person:가', 'event:e1'), ('person:나', 'event:e1')}
    assert 'event:e3' not in nodes
    assert 'event:e2' in nodes
    assert seeds == {'person:가': 1.0, 'person:나': 1.0}


def test_rankings_preserve_bm25_and_vector_and_fuse_all_three():
    ranks = ranks_for(['a', 'b'], ['b', 'c', 'a'], ['c', 'a', 'b'])
    assert ranks['w-bm25'] == ['a', 'b']
    assert ranks['w-vec'] == ['b', 'c', 'a']
    assert ranks['wiki'][0] == 'b'
    assert set(ranks['w-ppr']) == {'a', 'b', 'c'}
    assert len(ranks_for([], [str(i) for i in range(9)], [])['w-vec']) == 6


def test_ppr_ranks_only_candidates_and_uses_named_character():
    events = [
        {'id': 'first', 'episode': 1, 'relations': [{'character': '주인', 'fromEpisode': 1},
                                                   {'character': '친구', 'fromEpisode': 1}]},
        {'id': 'second', 'episode': 1, 'relations': [{'character': '주인', 'fromEpisode': 1}]},
        {'id': 'other', 'episode': 1, 'relations': [{'character': '친구', 'fromEpisode': 1}]},
    ]
    chars = [{'name': '주인'}, {'name': '친구'}]
    assert graph_rank(events, events[:2], chars, '주인', '친구 질문', 1) == ['first', 'second']
    assert graph_rank(events, [], chars, '주인', '', 1) == []


def test_overlap_is_per_question_and_handles_empty_sets():
    value = overlap_summary([(['a', 'b'], ['b', 'c']), ([], []), (['a'], [])])
    assert value['n'] == 3
    assert value['mean_common'] == 1 / 3
    assert value['mean_jaccard'] == (1 / 3 + 1) / 3
    assert value['same'] == 1


def test_choose_simplest_not_significantly_lower_than_best():
    counts = {'w-bm25': {'n': 199, 'correct': 150}, 'w-vec': {'n': 199, 'correct': 155},
              'wiki': {'n': 199, 'correct': 160}, 'w-ppr': {'n': 199, 'correct': 165}}
    pairs = {('w-bm25', 'w-ppr'): {'n': 199, 'up': 2, 'down': 17, 'p': 0.001},
             ('w-vec', 'w-ppr'): {'n': 199, 'up': 6, 'down': 16, 'p': 0.06},
             ('wiki', 'w-ppr'): {'n': 199, 'up': 10, 'down': 15, 'p': 0.4}}
    result = compare_recommendation(counts, pairs, 199)
    assert result['best'] == 'w-ppr'
    assert result['recommended'] == 'w-vec'
    counts['wiki']['n'] = 198
    assert compare_recommendation(counts, pairs, 199)['recommended'] is None


def test_best_tie_prefers_simplest_and_insufficient_pairs_do_not_pass():
    counts = {c: {'n': 4, 'correct': 3} for c in ('w-bm25', 'w-vec', 'wiki', 'w-ppr')}
    result = compare_recommendation(counts, {}, 4)
    assert result['best'] == 'w-bm25'
    assert result['recommended'] == 'w-bm25'
    counts['w-ppr']['correct'] = 4
    assert compare_recommendation(counts, {}, 4)['recommended'] is None


def test_matching_w9_input_cache_is_reused_without_call(tmp_path, monkeypatch):
    monkeypatch.setattr(kw_algo_run, 'WIKI', tmp_path)
    request = ['v2-gen', 'q1', 'gpt-6.1-terra', 'low', 'instructions', 'context', 3000]
    digest = hashlib.sha256(json.dumps(request, ensure_ascii=False).encode()).hexdigest()
    (tmp_path / 'cache').mkdir()
    (tmp_path / 'cache' / f'{digest}.json').write_text(json.dumps({'result': 'cached'}))
    gateway = kw_algo_run.Gateway('q1')
    assert gateway.ask('gen', 'instructions', 'context', max_output_tokens=3000) == 'cached'
    assert gateway.reused_w9 == 1


def test_incomplete_scores_count_as_failures_in_progress():
    assert score_failures({'a': {'score': 1}, 'b': {'score': 0}, 'c': {'score': None}, 'd': None}) == 2


def test_ppr_scores_and_rrf_ignore_irrelevant_extra_nodes_for_shared_ranks():
    assert rrf([['a', 'b'], ['a', 'b'], ['a', 'b']])[:2] == rrf([['a', 'b'], ['a', 'b'], ['a', 'b', 'c']])[:2]
    a = ppr(['person', 'event1', 'event2'], [('person', 'event1'), ('person', 'event2')], {'person': 1})
    b = ppr(['person', 'event1', 'event2', 'isolated'], [('person', 'event1'), ('person', 'event2')], {'person': 1})
    assert [a['event1'], a['event2']] == [b['event1'], b['event2']]


def test_deterministic_character_name_seed_keeps_input_order():
    events = [{'id': 'e', 'episode': 1, 'relations': [{'character': '나', 'fromEpisode': 1},
                                                       {'character': '가', 'fromEpisode': 1}]}]
    chars = [{'name': '가'}, {'name': '나'}]
    assert list(graph_inputs(events, chars, '가', '나', 1)[2]) == ['person:가', 'person:나']
