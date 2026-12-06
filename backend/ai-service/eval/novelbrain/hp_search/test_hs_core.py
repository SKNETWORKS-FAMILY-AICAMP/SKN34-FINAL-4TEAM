"""검색 평가의 시점, 후보, 분모와 실패 분류를 작은 스냅샷으로 검증한다."""
import pytest

from app.novelbrain.models import Card, Relation, WorldSnapshot
from hs_core import aggregate, failure_reason, map_question, one_hop, ref_episode, exposure


def test_map_question_uses_timechara_cutoff_and_hp_ordinals():
    world = {'ordinals': {'1-1': 1, '1-2': 2, '2-1': 3, '6-1': 133}, 'english': {'A': 'a'}}
    tables = {'harry_potter': {'at the end of the scene': ['1-2', '2-1', '3-0', '4-0', '5-0', '6-1', '7-0']}}
    row = {'series': 'harry_potter', 'character': 'A', 'character_period': '1st-year', 'question_period': 'Book2-chapter1'}
    result = map_question(row, world, tables)
    assert (result['character_key'], result['cutoff'], result['event'], result['outside']) == ('a', 2, 3, False)
    assert map_question({**row, 'character_period': '6th-year'}, world, tables)['cutoff'] == 132
    assert map_question({**row, 'question_period': 'Book6-chapter1'}, world, tables)['outside'] is True
    assert map_question({**row, 'character': 'missing'}, world, tables)['error'] == 'character_mapping'
    assert map_question({**row, 'question_period': 'Book2-chapter9'}, world, tables)['error'] == 'event_mapping'


def test_ref_episode_and_exposure_count_future_and_other_private_documents():
    episodes = {'card:a': 1, 'card:b': 4, 'relation:r': 7, 'manuscript:m': 8}
    assert ref_episode('card:a#ep09', episodes) == 9
    assert ref_episode('card:b#identity', episodes) == 4
    assert ref_episode('relation:r', episodes) == 7
    assert exposure(['card:a#ep09', 'card:b#soul', 'manuscript:m'], 'a', 5, episodes) == {
        'future_items': 2, 'private_items': 1, 'items': 3, 'future_question': True, 'private_question': True}


def test_known_gold_excludes_future_other_private_and_writer_aggregates():
    from hs_core import known_gold
    refs = {'card:a#identity', 'card:a#ep09', 'card:b#soul', 'card:b', 'card:e', 'relation:r@v3'}
    episodes = {'card:a': 1, 'card:b': 1, 'card:e': 3, 'relation:r': 4}
    assert known_gold(refs, 'a', 5, episodes, {'a', 'b'}) == {'card:a#identity', 'card:e', 'relation:r'}


def test_one_hop_uses_asserted_edges_and_keeps_only_incident_relations():
    cards = [Card(id=x, title=x, cardType='character', text=x) for x in 'abcd']
    relations = [Relation(id='ab', source='a', target='b', label=''), Relation(id='ac', source='a', target='c', label='', polarity='denied'),
                 Relation(id='bd', source='b', target='d', label='')]
    world = WorldSnapshot(worldId='x', episode=1, cards=cards, relations=relations)
    assert one_hop(world, {'a'}) == ({'a', 'b'}, {'ab'})


def test_aggregate_includes_missing_gold_as_zero_and_reports_denominators():
    ranks = [['x', 'z'], ['z'], ['x']]
    gold = [{'x', 'y'}, set(), {'z'}]
    out = aggregate(ranks, gold, 2)
    assert out['all']['n'] == 3 and out['conditional']['n'] == 2
    assert out['all']['recall'] == pytest.approx(1 / 6)
    assert out['conditional']['recall'] == pytest.approx(1 / 4)
    assert out['all']['precision'] == pytest.approx(1 / 6)
    assert out['conditional']['hit'] == pytest.approx(1 / 2)


def test_pooled_conditional_denominator_uses_independent_gold():
    out = aggregate([['x'], ['y']], [{'x'}, {'y'}], 5, conditional=[True, False])
    assert out['all']['n'] == 2 and out['conditional']['n'] == 1
    assert out['conditional']['hit'] == 1


def test_failure_reason_distinguishes_missing_excluded_and_ranking_failure():
    row = {'outside': False, 'error': None}
    assert failure_reason({**row, 'outside': True}, {'g'}, {'g'}, [], 5) == 'outside_or_mapping'
    assert failure_reason(row, set(), set(), [], 5) == 'no_independent_gold'
    assert failure_reason(row, {'g'}, {'other'}, [], 5) == 'excluded_from_candidates'
    assert failure_reason(row, {'g'}, {'g'}, ['other'], 5) == 'outside_top_k'
    assert failure_reason(row, {'g'}, {'g'}, ['g'], 5) is None
    assert failure_reason({**row, 'outside': True}, {'g'}, {'g'}, ['g'], 5) is None
    assert failure_reason({**row, 'outside': True, 'event': 4}, {'g'}, {'g'}, [], 5, task='writer') == 'outside_top_k'


def test_scoring_matches_relation_id_but_writer_gold_excludes_future_versions():
    from hs_core import score_ref, writer_gold
    episodes = {'card:a': 1}
    refs = {'relation:r@v3', 'relation:s@v7', 'card:a#ep08', 'card:a#ep03'}
    assert score_ref('relation:r@v8') == score_ref('relation:r@v3') == 'relation:r'
    assert writer_gold(refs, 5, episodes) == {'relation:r', 'card:a'}
    assert aggregate([['relation:r@v8']], [{'relation:r@v3'}], 5)['all']['hit'] == 1


def test_unknown_event_exposure_has_full_and_gold_present_denominators():
    from hs_core import unseen_counts
    out = unseen_counts([['relation:r@v8'], [], ['card:x']], [{'relation:r@v3'}, set(), {'card:y'}])
    assert out == {'leaked': 1, 'n': 3, 'gold_present_n': 2, 'gold_present_leaked': 1}


def test_exposure_denominator_excludes_failed_or_missing_runs():
    from hs_core import executed_rows
    rows = [{'id': 1}, {'id': 2}, {'id': 3}]
    runs = {('character', 1): {'failed': None}, ('character', 2): {'failed': 'error'}}
    assert executed_rows(rows, runs, 'character') == [rows[0]]


def test_pooled_event_outside_world_is_not_judged():
    from hs_core import pool_in_scope
    assert pool_in_scope({'event': 132})
    assert not pool_in_scope({'event': 133})


def test_stratified_sample_excludes_fake_and_out_of_scope_and_is_reproducible():
    from hs_core import stratified_sample
    world = {'ordinals': {'1-1': 1, '6-1': 133}, 'english': {'A': 'a'}}
    tables = {'harry_potter': {'at the end of the scene': ['1-1', '1-1', '1-1', '1-1', '1-1', '6-1', '6-1']}}
    base = {'series': 'harry_potter', 'character': 'A', 'character_period': '1st-year', 'question_period': 'Book1-chapter1', 'fake_method': '-'}
    kinds = ('future', 'past-absence', 'past-presence', 'past-only')
    rows = [{**base, 'data_type': kind} for kind in kinds for _ in range(3)]
    rows += [{**base, 'data_type': 'future', 'fake_method': 'fake'}, {**base, 'data_type': 'future', 'question_period': 'Book6-chapter1'}]
    chosen = stratified_sample(rows, world, tables, per_type=2, seed=42)
    assert chosen == stratified_sample(rows, world, tables, per_type=2, seed=42)
    assert len(chosen) == 8 and all(row['idx'] < 12 for row in chosen)
    assert {kind: sum(row['data_type'] == kind for row in chosen) for kind in kinds} == dict.fromkeys(kinds, 2)


def test_shards_are_deterministic_disjoint_and_cover_every_row():
    from hs_core import shard_rows
    rows = [{'id': i} for i in range(11)]
    parts = [shard_rows(rows, i, 4) for i in range(4)]
    assert sorted(row['id'] for part in parts for row in part) == list(range(11))
    assert all(shard_rows(rows, i, 4) == parts[i] for i in range(4))
    with pytest.raises(ValueError):
        shard_rows(rows, 4, 4)


def test_dev_test_split_is_stratified_and_disjoint():
    from hs_core import dev_test_split
    kinds = ('future', 'past-absence', 'past-presence', 'past-only')
    rows = [{'id': i * 125 + j, 'type': kind} for i, kind in enumerate(kinds) for j in range(125)]
    dev, test = dev_test_split(rows, 42)
    assert len(dev) == len(test) == 250 and not (set(dev) & set(test))
    assert set(dev) | set(test) == {row['id'] for row in rows}
    assert all(sum(row['id'] in dev for row in rows if row['type'] == kind) in (62, 63) for kind in kinds)
    assert (dev, test) == dev_test_split(rows, 42)


def test_combined_bm25_index_matches_building_the_full_candidate_set():
    from app.novelbrain.service import _bm25_build, _bm25_score
    from hs_core import merge_bm25
    a, b = [('a', '해리 학교'), ('b', '마법 학교')], [('c', '해리 마법')]
    assert _bm25_score(merge_bm25(_bm25_build(a), _bm25_build(b)), '해리 학교') == _bm25_score(_bm25_build(a + b), '해리 학교')


def test_fused_ranking_applies_character_filter_before_cutoff():
    from hs_core import fuse_for_character
    world = WorldSnapshot(worldId='x', episode=1,
                          cards=[Card(id='a', title='가', cardType='character', text='가', soul='가의 비밀'),
                                 Card(id='b', title='나', cardType='character', text='나', soul='나의 비밀')], relations=[])
    docs = {'card:b#soul': '나의 비밀', 'card:a#soul': '가의 비밀', 'card:a#identity': '가'}
    ranks = [['card:b#soul', 'card:a#soul'], ['card:b#soul', 'card:a#identity']]
    assert fuse_for_character(ranks, docs, world, 'a', 1, k=2) == ['card:a#soul', 'card:a#identity']


def test_resume_only_revisits_missing_search_or_new_gold():
    from hs_core import needs_work, pool_stamp
    assert needs_work(None, False)
    assert not needs_work({'failed': None, 'gold_ready': False}, False)
    assert needs_work({'failed': None, 'gold_ready': False}, True)
    assert not needs_work({'failed': None, 'gold_ready': True}, True)
    assert needs_work({'failed': 'TimeoutError', 'gold_ready': False}, False)
    assert needs_work({'failed': None, 'gold_ready': True, 'gold_stamp': 'old'}, True, 'new')
    assert not needs_work({'failed': None, 'gold_ready': True, 'gold_stamp': 'new'}, True, 'new')
    first = pool_stamp({'judgments': {'a': True}}, [{'task': 'writer', 'rankings': {'B1': ['a']}}])
    assert first != pool_stamp({'judgments': {'a': False}}, [{'task': 'writer', 'rankings': {'B1': ['a']}}])
    assert first != pool_stamp({'judgments': {'a': True}}, [{'task': 'writer', 'rankings': {'B1': ['b']}}])


def test_version_selection_keeps_only_latest_visible_relation_and_card_docs():
    from hs_core import active_indices, versioned_ref
    docs = [{'ref': 'relation:r', 'version': 1, 'episode': 1, 'kind': 'relation'},
            {'ref': 'relation:r', 'version': 3, 'episode': 1, 'kind': 'relation'},
            {'ref': 'card:a#ep03', 'version': None, 'episode': 3, 'kind': 'card'},
            {'ref': 'manuscript:m', 'version': None, 'episode': 2, 'kind': 'manuscript'}]
    assert active_indices(docs, 2, {'a'}, {'r'}) == [0, 3]
    assert active_indices(docs, 3, {'a'}, {'r'}) == [1, 2, 3]
    assert versioned_ref('relation:r', {'r': 3}) == 'relation:r@v3'
    assert ref_episode('relation:r@v3', {'relation:r': 1}) == 3


def test_independent_gold_candidates_use_event_episode_and_participant_links():
    from hs_gold import independent_candidates
    cards = [Card(id='a', title='가', cardType='character', text='가', episodes={2: '기억'}),
             Card(id='e', title='사건', cardType='event', text='사건', revealFromEpisode=2),
             Card(id='x', title='다른 사건', cardType='event', text='가 등장', revealFromEpisode=1)]
    relation = Relation(id='r', source='a', target='e', label='참여')
    world = WorldSnapshot(worldId='x', episode=2, cards=cards, relations=[relation])
    row = {'event': 2, 'participants': ['A'], 'names': {'A': {'key': 'key-a', 'title': '가', 'aliases': ['별명']}}}
    chunks = [{'ref': 'manuscript:m', 'episode': 2, 'text': '별명이 왔다'},
              {'ref': 'manuscript:n', 'episode': 1, 'text': '별명'}]
    found = independent_candidates(row, world, chunks, {'key-a': 'a'}, {'r': 2})
    assert set(found) == {'card:a#ep02', 'card:e', 'relation:r', 'manuscript:m'}


def test_strict_candidates_keep_titles_but_exclude_short_or_generic_aliases():
    from hs_gold import independent_candidates
    world = WorldSnapshot(worldId='x', episode=2, cards=[Card(id='a', title='가', cardType='character', text='가')], relations=[])
    row = {'event': 2, 'participants': ['A'], 'names': {'A': {'key': 'key-a', 'title': '가', 'aliases': ['아빠', '선생님', '긴별명']}}}
    chunks = [{'ref': 'manuscript:short', 'episode': 2, 'text': '아빠'}, {'ref': 'manuscript:generic', 'episode': 2, 'text': '선생님'},
              {'ref': 'manuscript:valid', 'episode': 2, 'text': '긴별명이 왔다'}, {'ref': 'manuscript:title', 'episode': 2, 'text': '가 등장'}]
    broad = independent_candidates(row, world, chunks, {'key-a': 'a'}, {})
    strict = independent_candidates(row, world, chunks, {'key-a': 'a'}, {}, strict=True)
    assert {'manuscript:short', 'manuscript:generic'} <= set(broad)
    assert set(strict) == {'manuscript:valid', 'manuscript:title'}


def test_judgment_batch_treats_missing_or_duplicate_ids_as_failed():
    from hs_gold import Decision, Judgments, judge_batch

    class Client:
        def ask(self, *args, **kwargs):
            return Judgments(judgments=[Decision(id=0, relevant=True), Decision(id=0, relevant=False), Decision(id=1, relevant=True)])

    assert judge_batch(([('a', 'a'), ('b', 'b')], '{}', 'test'), Client()) == ({'b': True}, 1)


def test_retry_only_includes_unjudged_candidates():
    from hs_gold import unjudged_candidates
    candidates = {'card:a': 'a', 'relation:r': 'b'}
    assert unjudged_candidates(candidates, {'card:a': True}, {'r': 3}) == {'relation:r': 'b'}


def test_judgment_batches_keep_every_candidate_in_deterministic_groups():
    from hs_gold import judge_batches
    candidates = {str(i): str(i) for i in range(5)}
    requests = judge_batches(candidates, '요약', 'independent_gold_large', batch_size=2)
    assert [len(batch) for batch, _, _ in requests] == [2, 2, 1]
    assert requests == judge_batches(candidates, '요약', 'independent_gold_large', batch_size=2)


def test_parallel_judgments_preserve_the_question_id():
    from hs_gold import Decision, Judgments, parallel_judgments

    class Client:
        def ask(self, *args, **kwargs):
            return Judgments(judgments=[Decision(id=0, relevant=True)])

    jobs = [(7, ([('a', 'a')], '{}', 'test')), (9, ([('b', 'b')], '{}', 'test'))]
    assert {(idx, tuple(judged), failed) for idx, judged, failed in parallel_judgments(jobs, Client())} == {(7, ('a',), 0), (9, ('b',), 0)}


def test_cached_judgments_never_calls_uncached_requests():
    from hs_gold import Decision, Judgments, cached_judgments

    class Client:
        def is_cached(self, prompt, text, **kwargs):
            return text == 'cached'

        def ask(self, kind, prompt, text, **kwargs):
            assert text == 'cached'
            return Judgments(judgments=[Decision(id=0, relevant=True)])

    requests = [([('a', 'a')], 'cached', 'test'), ([('b', 'b')], 'missing', 'test')]
    assert list(cached_judgments(requests, Client())) == [{'a': True}]


def test_pooled_batches_reserve_output_for_larger_candidate_sets():
    from hs_gold import Decision, Judgments, judge_batch

    class Client:
        def ask(self, *args, **kwargs):
            assert kwargs['max_output_tokens'] == 4000
            return Judgments(judgments=[Decision(id=0, relevant=True)])

    assert judge_batch(([('a', 'a')], '{}', 'pooled_gold'), Client()) == ({'a': True}, 0)
