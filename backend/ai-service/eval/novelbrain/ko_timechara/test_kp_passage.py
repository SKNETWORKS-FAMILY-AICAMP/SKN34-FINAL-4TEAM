import inspect

import pytest

from kp_passage import gate_passages, select_passages
from ko_prepare import generation_key
from kp_report import aggregate, gate_reasons, quote_repetitions, valid_records
from kp_run import model_context, passage_exposure


def world():
    return {
        'cards': [
            {'id': 'c1', 'cardType': 'character', 'title': '아라'},
            {'id': 'e1', 'cardType': 'event', 'revealFromEpisode': 1, 'quote': '원본 인용'},
            {'id': 'e2', 'cardType': 'event', 'revealFromEpisode': 2},
            {'id': 'e3', 'cardType': 'event', 'revealFromEpisode': 3},
            {'id': 'e4', 'cardType': 'event', 'revealFromEpisode': 4},
        ],
        'character_id': {'아라': 'c1'},
        'aliases': {'c1': ['별명']},
        'relations': [{'id': 'p1', 'source': 'c1', 'target': 'e1', 'label': '참여', 'polarity': 'asserted'}],
        'when': {'p1': 1},
    }


def test_selection_uses_only_allowed_explicit_inputs():
    assert list(inspect.signature(select_passages).parameters) == [
        'question', 'character', 'cutoff', 'items', 'episodes', 'world'
    ]
    for field in ('evidence', 'evidence_detail', 'event_id', 'event_episode', 'event_summary', 'label',
                  'temporal_label', 'spatial_label'):
        with pytest.raises(TypeError):
            select_passages('질문', '아라', 1, [], {}, world(), **{field: '정답'})


def test_quote_first_then_bm25_in_event_rank_and_never_future():
    items = [{'ref': 'card:e1', 'text': '질문 사과'}, {'ref': 'card:e2', 'text': '푸른 바다'},
             {'ref': 'card:e4', 'text': '미래'}, {'ref': 'card:e3', 'text': '별명 산책'},
             {'ref': 'card:c1#identity', 'text': '인물'}]
    episodes = {1: '사과 질문\n원본 인용 문단', 2: '붉은 산\n푸른 바다 장면',
                3: '별명 산책 장면', 4: '미래 장면'}
    selected = select_passages('질문', '아라', 3, items, episodes, world())
    assert [(x['event'], x['episode'], x['text']) for x in selected] == [
        ('e1', 1, '원본 인용 문단'), ('e2', 2, '푸른 바다 장면'), ('e3', 3, '별명 산책 장면')
    ]
    assert [x['event'] for x in gate_passages(selected, '아라', 3, world())] == ['e1', 'e3']


def test_no_duplicate_passage_or_missing_quote_fallback():
    data = world()
    items = [{'ref': 'card:e1', 'text': '원본 인용 문단'}, {'ref': 'card:e2', 'text': '바다'},
             {'ref': 'card:e3', 'text': '바다'}]
    assert select_passages('바다', '아라', 3, items, {1: '원본 인용 문단', 2: '바다 넓은 장면', 3: '바다 넓은 장면'}, data) == [
        {'event': 'e2', 'episode': 2, 'text': '바다 넓은 장면'}
    ]
    data['cards'][1]['quote'] = '없는 인용'
    assert select_passages('사과', '아라', 1, items, {1: '사과'}, data) == []


def test_cap_removes_lowest_ranked_without_filling_after_three():
    data = world()
    data['cards'][1].pop('quote')
    items = [{'ref': f'card:e{n}', 'text': '가나다'} for n in range(1, 5)]
    episodes = {n: '가나다' + str(n) * 698 for n in range(1, 5)}
    result = select_passages('가나다', '아라', 4, items, episodes, data)
    assert [x['event'] for x in result] == ['e1', 'e2']
    assert sum(len(x['text']) for x in result) <= 1500


def test_card_location_selects_line_and_invalid_location_does_not_fallback():
    data = world()
    card = data['cards'][1]
    card.pop('quote')
    card['offset'] = 5
    items = [{'ref': 'card:e1', 'text': '첫째'}]
    result = select_passages('첫째', '아라', 1, items, {1: '첫째 줄\n둘째 줄'}, data)
    assert [p['text'] for p in result] == ['둘째 줄']
    card['offset'] = 100
    assert select_passages('첫째', '아라', 1, items, {1: '첫째 줄\n둘째 줄'}, data) == []


def test_card_body_literal_quotation_takes_priority_over_bm25():
    data = world()
    data['cards'][1].pop('quote')
    items = [{'ref': 'card:e1', 'text': '사과 사과 사과에 관한 사건. "바람 부는 밤"'}]
    source = '사과 사과 사과 대목\n바람 부는 밤에 일어난 장면'
    selected = select_passages('사과 사과', '아라', 1, items, {1: source}, data)
    assert [p['text'] for p in selected] == ['바람 부는 밤에 일어난 장면']


def test_gate_requires_participant_or_literal_name_and_valid_relation_time():
    data = world()
    entries = [{'event': 'e1', 'episode': 1, 'text': '아무도 없음'},
               {'event': 'e2', 'episode': 2, 'text': '별명이 왔다'},
               {'event': 'e3', 'episode': 3, 'text': '아라가 왔다'},
               {'event': 'e4', 'episode': 4, 'text': '다른 사람'}]
    assert [p['event'] for p in gate_passages(entries, '아라', 4, data)] == ['e1', 'e2', 'e3']
    data['when']['p1'] = 5
    assert [p['event'] for p in gate_passages(entries, '아라', 4, data)] == ['e2', 'e3']


def test_gate_reason_counts_participant_without_name_against_original_text():
    rows = [{'id': 'a', 'work': 'w', 'character': '아라', 'cutoff': 3}]
    passages = [{'event': 'e1', 'episode': 1, 'text': '아라가 왔다'},
                {'event': 'e2', 'episode': 2, 'text': '아무도 없음'}]
    data = world()
    assert gate_reasons(rows, {'a': {'s3+passage': passages}}, {'w': data}) == {
        'total': 2, 'participation': 1, 'name': 1, 'participation_without_name': 0
    }


def test_added_passages_update_the_existing_unseen_exposure_diagnostic():
    event = {'id': 'a', 'episode': 1, 'evidence': 'abcdefghijklmnop', 'participants': [], 'witnesses': []}
    knowledge = [{'episode': 1, 'events': [event], 'learned': []}]
    passages = [{'episode': 1, 'text': 'abcdefghijklmnop'}]
    assert passage_exposure(passages, '아라', 1, knowledge)
    event['participants'] = [{'name': '아라'}]
    assert not passage_exposure(passages, '아라', 1, knowledge)
    assert not passage_exposure([], '아라', 1, knowledge)


def test_report_excludes_records_with_an_outdated_context_hash():
    row = {'id': 'a', 'question': '질문', 'character': '아라', 'cutoff': 1}
    stored = {'s3': {'items': []}, 's3+passage': [{'text': '추가 문단', 'episode': 1}],
              'unseen': {'s3+passage': False}}
    context = model_context(stored['s3'], stored['s3+passage'], False)
    digest = generation_key(row, context)
    good = {'a:s3+passage': {'score': 1, 'input_hash': digest}}
    assert valid_records([row], {'a': stored}, good) == good
    good['a:s3+passage']['input_hash'] = 'stale'
    assert valid_records([row], {'a': stored}, good) == {}


def test_repeated_source_quotation_is_reported_without_text():
    rows = [{'id': 'a', 'work': 'w'}]
    contexts = {'a': {'s3': {'items': [{'ref': 'card:e1', 'text': '사건 "원문 인용"'}]},
                      's3+passage': [{'event': 'e1', 'episode': 1, 'text': '원문 인용 첫 장면'}]}}
    works = {'w': {'episodes': [{'number': 1, 'text': '원문 인용 첫 장면\n원문 인용 둘째 장면'}]}}
    assert quote_repetitions(rows, contexts, works) == {'passages': 1, 'question_ids': ['a']}


def test_aggregate_excludes_failed_pairs_and_reports_evidence_split():
    rows = [{'id': 'a', 'data_type': 'past-only'}, {'id': 'b', 'data_type': 'past-only'}]
    contexts = {'a': {'s3': {'items': []}, 's3+passage': [], 's3+passage-gated': [], 'removed': [],
                      'evidence': {'s3+passage': True, 's3+passage-gated': False}, 'reproduced': True},
                'b': {'s3': {'items': []}, 's3+passage': [], 's3+passage-gated': [], 'removed': [],
                      'evidence': {'s3+passage': False, 's3+passage-gated': False}, 'reproduced': True}}
    records = {'a:s3': {'score': 0}, 'b:s3': {'score': 1},
               'a:s3+passage-gated': {'score': 1}, 'b:s3+passage-gated': {'score': None}}
    result = aggregate(rows, contexts, records)
    assert result['scores']['all']['s3+passage-gated']['n'] == 1
    assert result['scores']['all']['s3+passage-gated']['failed'] == 1
    assert result['scores']['all']['s3+passage-gated']['vs_s3'] == {'n': 1, 'up': 1, 'down': 0, 'p': 1.0}
    assert result['evidence_split']['past-only']['s3+passage-gated']['excluded']['n'] == 1
    assert result['phase1']['all']['s3+passage-gated']['attached_rate'] == 0
    assert result['phase1']['all']['s3+passage-gated']['mean_chars'] == 0
