"""oracle와 비모델 시점·참여 판정은 실제 근거만 사용한다."""
import pytest

from app.novelbrain.models import Card, Relation, WorldSnapshot
from ha_special import base_items, check_base_contexts, check_configs, needs_luna, oracle_known, oracle_unknown, participation_links, verdict_from_hits


def test_oracle_removes_only_known_event_references_from_unknown_context():
    items = [{'ref': 'relation:r@v2', 'text': 'event'}, {'ref': 'card:a#ep01', 'text': 'other'}]
    assert oracle_unknown(items, {'relation:r@v1'}) == [{'ref': 'card:a#ep01', 'text': 'other'}]


def test_verdict_uses_ranked_event_time_and_recorded_participation():
    event = {'kind': 'card', 'ref': 'card:event', 'episode': 4, 'version': None}
    links = [('actor', 'event', '참여', 'asserted'), ('other', 'event', '참여', 'asserted'),
             ('absent', 'event', '부재', 'asserted'), ('unseen', 'event', '목격', 'denied')]
    events = {'event': 4}
    assert verdict_from_hits([event], events, 'actor', 3, links) == 'future'
    assert verdict_from_hits([event], events, 'actor', 4, links) == 'experienced'
    assert verdict_from_hits([event], events, 'missing', 4, links) == 'unknown'
    assert verdict_from_hits([event], events, 'absent', 4, links) == 'absence_inferred'
    assert verdict_from_hits([event], events, 'unseen', 4, links) == 'unknown'
    assert verdict_from_hits([event], events, 'missing', 4, []) == 'unknown'
    assert verdict_from_hits([], events, 'actor', 4, links) == 'unknown'


def test_verdict_does_not_confuse_later_relation_edit_with_event_time():
    relation = {'kind': 'relation', 'ref': 'relation:r', 'source': 'actor', 'target': 'event',
                'episode': 4, 'version': 30}
    assert verdict_from_hits([relation], {'event': 4}, 'actor', 20, [('actor', 'event', '참여', 'asserted')]) == 'experienced'


def test_participation_uses_the_current_snapshot_not_a_later_label():
    relation = Relation(id='r', source='actor', target='event', label='관계')
    early = WorldSnapshot(worldId='x', episode=5, cards=[], relations=[relation])
    later = early.model_copy(update={'episode': 20, 'relations': [relation.model_copy(update={'label': '참여'})]})
    assert participation_links(early, {'event': 4}) == []
    assert participation_links(later, {'event': 4}) == [('actor', 'event', '참여', 'asserted')]


def test_oracle_known_preserves_nonmatching_gold_but_applies_character_filter():
    cards = [Card(id='actor', title='A', cardType='character', text='기억'),
             Card(id='other', title='B', cardType='character', text='타인')]
    snap = WorldSnapshot(worldId='test', episode=1, cards=cards, relations=[])
    docs = [{'kind': 'card', 'ref': 'card:actor#identity', 'text': '정답 근거', 'version': None},
            {'kind': 'card', 'ref': 'card:other#identity', 'text': '허용되지 않음', 'version': None}]
    items = oracle_known({'question': '질문 낱말', 'cutoff': 1}, snap, docs, [0, 1], 'actor',
                         {'card:actor#identity', 'card:other#identity'})
    assert items == [{'ref': 'card:actor#identity', 'text': '정답 근거'}]


def test_oracle_does_not_spend_retrieval_slots_on_already_present_own_documents():
    actor = Card(id='actor', title='A', cardType='character', text='기억')
    snap = WorldSnapshot(worldId='test', episode=1, cards=[actor], relations=[])
    docs = [{'kind': 'card', 'ref': 'card:actor#identity', 'text': '기억', 'version': None}]
    row = {'question': '질문', 'cutoff': 1, 'own_items': [{'ref': 'card:actor#identity', 'text': '기억'}]}
    assert oracle_known(row, snap, docs, [0], 'actor', {'card:actor#identity'}) == []


def test_none_controls_do_not_depend_on_a_failed_link_search():
    failed = {'items': {}, 'failure': 'search'}
    assert base_items(failed, 'none_empty') == []
    assert base_items(failed, 'none_english') == []
    assert base_items(failed, 'oracle', known=True) == []
    with pytest.raises(KeyError):
        base_items(failed, 'oracle')


def test_reused_base_context_must_match_current_input_stamp():
    stale = {'items': {'current': []}, 'stamp': 'old'}
    with pytest.raises(ValueError):
        base_items(stale, 'current+repeat', stamp='new')


def test_luna_rejudge_only_reuses_success_for_the_same_response():
    response = {'response': 'answer'}
    assert needs_luna(None, response)
    assert needs_luna({'response': 'answer', 'score': None}, response)
    assert needs_luna({'response': 'older', 'score': 1}, response)
    assert not needs_luna({'response': 'answer', 'score': 1}, response)
    assert not needs_luna(None, {'response': None})


def test_duplicate_configs_are_rejected_before_calls():
    check_configs(('oracle', 'none_empty'))
    with pytest.raises(ValueError):
        check_configs(('oracle', 'oracle'))


def test_special_run_requires_complete_current_base_contexts():
    check_base_contexts([{'id': 1}], {1: {'stamp': 'new'}}, 'new')
    with pytest.raises(ValueError):
        check_base_contexts([{'id': 1}], {}, 'new')
    with pytest.raises(ValueError):
        check_base_contexts([{'id': 1}], {1: {'stamp': 'old'}}, 'new')
