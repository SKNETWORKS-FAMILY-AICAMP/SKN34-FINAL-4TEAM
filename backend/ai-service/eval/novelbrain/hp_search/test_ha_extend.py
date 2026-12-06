"""추가 후보는 A1 순위를 그대로 이용하고 필터 제거는 명시적이다."""
import pytest

from ha_extend import check_a1_manifest, extra_items, prepare_a1, selected_verdict


class Variant:
    @staticmethod
    def prepare_character(snap, docs, indices, actor, episode, versions, **options):
        return {'selected': [('a', '여행 계획'), ('b', '여행 축제')]}

    @staticmethod
    def character_variant(query, snap, docs, indices, actor, episode, versions, **options):
        return {'ranking': ['b']}


def test_extra_items_use_the_candidate_ranking_and_selected_text():
    result = extra_items(Variant, '여행', None, None, None, None, 1, {}, {'scope': 'two_hop_events'})
    assert result == [{'ref': 'b', 'text': '여행 축제'}]


def test_selected_a1_candidate_excludes_own_documents_before_ranking():
    class A1:
        @staticmethod
        def prepare_character(snap, docs, indices, actor, episode, versions, **options):
            return {'selected': [('card:a#ep01', 'own'), ('card:b', 'other')],
                    'titles': [('card:a#ep01', 'a'), ('card:b', 'b')],
                    'allowed': {'card:a#ep01', 'card:b'}, 'indices': {}}

        @staticmethod
        def character_variant(query, snap, docs, indices, actor, episode, versions, **options):
            prepared = options['prepared']
            assert prepared['selected'] == [('card:b', 'other')]
            return {'ranking': ['card:b']}

    assert extra_items(A1, 'q', None, None, None, 'a', 1, {}, {'b': 0}) == [{'ref': 'card:b', 'text': 'other'}]


def test_same_actor_snapshot_can_reuse_prepared_candidate_index():
    class A1:
        calls = 0

        @classmethod
        def prepare_character(cls, snap, docs, indices, actor, episode, versions, **options):
            cls.calls += 1
            return {'selected': [('card:a#ep01', 'own'), ('card:b', 'other')],
                    'titles': [], 'allowed': {'card:a#ep01', 'card:b'}, 'indices': {}}

        @staticmethod
        def character_variant(query, snap, docs, indices, actor, episode, versions, **options):
            return {'ranking': [ref for ref, _ in options['prepared']['selected']]}

    prepared = prepare_a1(A1, None, None, None, 'a', 1, {}, {})
    for b in (0, .5):
        assert extra_items(A1, 'q', None, None, None, 'a', 1, {}, {'b': b}, prepared=prepared) == [
            {'ref': 'card:b', 'text': 'other'}]
    assert A1.calls == 1


def test_missing_or_failed_verdict_is_a_local_configuration_failure():
    assert selected_verdict(None) is None
    assert selected_verdict({'failure': 'search'}) is None
    assert selected_verdict({'failure': None, 'verdict': 'future', 'verdict_version': 'old'}) is None


def test_candidate_verdict_must_come_from_the_same_ranked_input():
    from ha_special import VERDICT_VERSION

    record = {'failure': None, 'verdict': 'future', 'verdict_version': VERDICT_VERSION, 'stamp': 'old'}
    assert selected_verdict(record, stamp='new') is None
    assert selected_verdict(record, stamp='old') is not None


def test_frozen_a1_ranker_runs_without_an_external_worktree():
    import ha_frozen_a1
    from app.novelbrain.models import Card, Relation, WorldSnapshot

    cards = [Card(id='a', title='A', cardType='character', text='journey'),
             Card(id='b', title='B', cardType='character', text='journey')]
    relation = Relation(id='r', source='a', target='b', label='journey')
    snap = WorldSnapshot(worldId='x', episode=1, cards=cards, relations=[relation])
    docs = [{'kind': 'card', 'ref': 'card:a#identity', 'episode': 1, 'version': None, 'text': 'journey'},
            {'kind': 'card', 'ref': 'card:b#identity', 'episode': 1, 'version': None, 'text': 'journey'},
            {'kind': 'relation', 'ref': 'relation:r', 'episode': 1, 'version': 1, 'text': 'journey'}]
    items = extra_items(ha_frozen_a1, 'journey', snap, docs, [0, 1, 2], 'a', 1, {'r': 1}, {'b': 0})
    assert {item['ref'] for item in items} == {'card:b#identity', 'relation:r@v1'}


def test_changed_a1_plan_cannot_reuse_saved_contexts_and_answers():
    check_a1_manifest({'plan': 'a', 'rank': 'x'}, {'plan': 'a', 'rank': 'x'})
    with pytest.raises(ValueError):
        check_a1_manifest({'plan': 'a', 'rank': 'x'}, {'plan': 'b', 'rank': 'x'})
