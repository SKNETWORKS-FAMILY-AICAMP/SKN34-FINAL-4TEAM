import json

import pytest

from kw_wiki import candidate_events, evidence_match, generator_input, generation_digest, select_works, sentence_count, summarize_world, validate_events, world_complete, world_fingerprint
from kw_report import aggregate, split_stats
from kw_study import current_answers, current_results, parse_json, payload_hash
from ko_prepare import generation_key
import kw_study


def test_selection_is_seeded_and_stratified():
    assert select_works() == ['c05', 'c01', 'w05', 'w06', 'w09', 'w04']


def test_generation_input_contains_only_episode_and_existing_names():
    source = '원문'
    characters = [{'name': '가', 'aliases': ['나'], 'question': '유출 금지', 'event_id': 'e1'}]
    payload = json.loads(generator_input(source, characters))
    assert payload == {'episode_text': source, 'characters': [{'name': '가', 'aliases': ['나']}]}
    with pytest.raises(TypeError):
        generator_input(source, characters, question='유출 금지')


def test_generation_cache_depends_on_episode_characters_and_prompt():
    a = generator_input('원문 A', [{'name': '가', 'aliases': []}])
    b = generator_input('원문 B', [{'name': '가', 'aliases': []}])
    c = generator_input('원문 A', [{'name': '나', 'aliases': []}])
    digest = generation_digest('c01:1', a, '지시 A')
    assert digest != generation_digest('c01:1', b, '지시 A')
    assert digest != generation_digest('c01:1', c, '지시 A')
    assert digest != generation_digest('c01:1', a, '지시 B')
    task = ('id', 'model', 'prompt', {'answer': 'A'})
    assert payload_hash(task) != payload_hash(('id', 'model', 'prompt', {'answer': 'B'}))
    assert payload_hash(task) != payload_hash(('id', 'model', 'other prompt', {'answer': 'A'}))


def test_literal_quotes_and_character_names_are_checked_separately():
    events = [
        {'title': '사건', 'body': '첫 문장. 두 문장. 세 문장.', 'quotes': ['가나다', '라마바'], 'relations': [
            {'character': '별명', 'how': 'witnessed', 'fromEpisode': 2, 'view': '시각'},
            {'character': '없는 이름', 'how': 'heard', 'fromEpisode': 2, 'view': '시각'},
            {'character': '별명', 'how': 'witnessed', 'fromEpisode': 2, 'view': '하나. 둘. 셋. 넷. 다섯.'},
        ]},
        {'title': '탈락', 'body': '첫 문장. 두 문장. 세 문장.', 'quotes': ['가나다', '존재하지 않는 인용'], 'relations': []},
        {'title': '인용 하나', 'body': '첫 문장. 두 문장. 세 문장.', 'quotes': ['가나다'], 'relations': []},
        {'title': '문장 부족', 'body': '한 문장.', 'quotes': ['가나다', '라마바'], 'relations': []},
    ]
    accepted, counts = validate_events(events, '가나다 라마바', 2, [{'name': '이름', 'aliases': ['별명']}])
    assert len(accepted) == 1
    assert accepted[0]['episode'] == 2
    assert accepted[0]['relations'][0]['character'] == '이름'
    assert counts['quote_rejected'] == 2
    assert counts['name_rejected'] == 1
    assert counts['schema_rejected'] == 1
    assert counts['relation_rejected'] == 1


def test_sentence_count_handles_quoted_dialogue_and_line_breaks():
    assert sentence_count('그는 말했다. "대사." 상대가 물었다.') == 3
    assert sentence_count('첫 문장\n둘째 문장\n셋째 문장') == 3


def test_candidates_require_character_and_cutoff():
    events = [
        {'id': 'a', 'episode': 1, 'relations': [{'character': '가', 'fromEpisode': 2, 'view': 'v'}]},
        {'id': 'b', 'episode': 3, 'relations': [{'character': '가', 'fromEpisode': 3, 'view': 'v'}]},
        {'id': 'c', 'episode': 1, 'relations': [{'character': '나', 'fromEpisode': 1, 'view': 'v'}]},
    ]
    assert candidate_events(events, '가', 1) == []
    assert [event['id'] for event in candidate_events(events, '가', 2)] == ['a']
    assert [event['id'] for event in candidate_events(events, '가', 3)] == ['a', 'b']


def test_world_summary_reports_lengths_and_rejections():
    events = [
        {'body': 'abcd', 'relations': [{'view': 'ab'}, {'view': 'abcd'}]},
        {'body': 'abcdefgh', 'relations': []},
    ]
    summary = summarize_world(events, 2, {'quote_rejected': 3, 'name_rejected': 1})
    assert summary['episodes'] == 2
    assert summary['events'] == 2
    assert summary['body_chars_median'] == 6
    assert summary['body_chars_p10'] == 4
    assert summary['relations'] == 2
    assert summary['view_chars_median'] == 3
    assert summary['quote_rejected'] == 3
    assert summary['name_rejected'] == 1


def test_evidence_diagnostic_requires_same_episode_and_literal_overlap():
    event = {'episode': 3, 'quotes': ['가나다라마바사아자차카타파하']}
    assert evidence_match(event, 3, ['가나다라마바사아자차카타파하'])
    assert evidence_match(event, 3, ['앞 가나다라 마바사아자차카타 뒤'])
    assert not evidence_match(event, 4, ['가나다라마바사아자차카타파하'])
    assert not evidence_match(event, 3, ['가나다라마바사아'])


def test_world_requires_all_episodes_and_fingerprint_tracks_changes():
    stored = {'c01:1': {'success': True, 'events': []}}
    assert world_complete(stored, ['c01:1'])
    assert not world_complete(stored, ['c01:1', 'c01:2'])
    assert not world_complete({'c01:1': {'success': False}}, ['c01:1'])
    assert not world_complete(stored, ['c01:1'], {'c01:1': 'new-hash'})
    assert world_complete({'c01:1': {'success': True, 'input_hash': 'new-hash'}}, ['c01:1'], {'c01:1': 'new-hash'})
    assert world_fingerprint(stored) != world_fingerprint({'c01:1': {'success': True, 'events': [{'body': 'new'}]}})


def test_aggregate_uses_paired_questions_and_separates_missing_scores():
    rows = [{'id': 'a', 'data_type': 'past-only'}, {'id': 'b', 'data_type': 'future'}]
    records = {'a:s3': {'score': 0}, 'a:wiki': {'score': 1}, 'b:s3': {'score': 1}, 'b:wiki': {'score': None}}
    base = {'items': [{'text': '12'}]}
    contexts = {'a': {'s3': base, 'wiki': base, 's3+wiki': base, 'evidence': True},
                'b': {'s3': base, 'wiki': base, 's3+wiki': base, 'evidence': False}}
    oracle = {'a': {'reproduced': False, 'passages': []}}
    result = aggregate(rows, records, contexts, oracle)['groups']['all']
    assert result['scores']['wiki']['n'] == 1
    assert result['scores']['wiki']['failed'] == 1
    assert result['scores']['wiki']['vs_s3']['n'] == 1
    assert result['scores']['wiki']['vs_s3']['up'] == 1
    assert result['evidence'] == {'n': 2, 'hits': 1, 'rate': 0.5}


def test_split_aggregation_distinguishes_failure_from_unrun():
    rows = [{'id': 'a', 'data_type': 'past-only'}, {'id': 'b', 'data_type': 'past-presence'},
            {'id': 'c', 'data_type': 'past-only'}]
    split = {'a:wiki': {'no_contradiction': 1, 'recall': 0.5}, 'b:wiki': None}
    result = split_stats(rows, {}, split)['wiki']
    assert (result['n'], result['failed'], result['unrun']) == (1, 1, 1)
    assert result['no_contradiction']['mean'] == 1
    assert result['recall']['mean'] == 0.5
    assert result['recall']['ci'] == [0.5, 0.5]


def test_resume_retries_failed_answers_but_reuses_success(tmp_path, monkeypatch):
    path = tmp_path / 'rows.json'
    path.write_text(json.dumps({'a': {'score': None}, 'b': {'score': 1}}))
    called = []
    monkeypatch.setattr(kw_study, 'progress', lambda *args: None)
    kw_study.audit.STOP.clear()

    def job(task):
        called.append(task[0])
        return {'score': 1}

    kw_study.run_tasks([('a',), ('b',), ('c',)], path, job, 'evaluate')
    assert set(called) == {'a', 'c'}


def test_rejudging_discards_stale_and_removed_inputs():
    tasks = [('a', 'model', 'prompt', {'answer': 'new'}), ('b', 'model', 'prompt', {'answer': 'same'}),
             ('c', 'model', 'prompt', {'answer': 'failed'})]
    saved = {'a': {'input_hash': payload_hash(('a', 'model', 'prompt', {'answer': 'old'}))},
             'b': {'input_hash': payload_hash(tasks[1]), 'recall': 1}, 'c': None,
             'removed': {'input_hash': 'old'}}
    assert current_results(tasks, saved) == {'b': saved['b'], 'c': None}


def test_json_response_accepts_fenced_objects_and_rejects_bad_json():
    assert parse_json('```JSON\n{"score": 1}\n```') == {'score': 1}
    assert parse_json('{invalid}') is None


def test_answer_reuse_requires_matching_generation_context():
    rows = [{'id': 'a', 'idx': 1, 'question': '질문', 'character': '가', 'cutoff': 2}]
    context = {'items': [{'text': '현재 문맥'}]}
    contexts = {'a': {'wiki': context}}
    digest = generation_key(rows[0], context)
    assert current_answers(rows, contexts, {'a:wiki': {'input_hash': digest}}) == {'a:wiki': {'input_hash': digest}}
    assert current_answers(rows, contexts, {'a:wiki': {'input_hash': 'old'}}) == {}
