import json

import kv_build
from kv_build import assess, chunks, make_labels, parse


def test_past_labels_require_facts_but_preserve_absence():
    row = {'data_type': 'past-presence', 'cutoff': 3, 'event_episode': 2,
           'event_summary': '사건', 'character': '인물'}
    facts = [{'fact': '문을 열었다', 'quote': '문을 열었다.'}, {'fact': '편지를 발견했다', 'quote': '편지를 발견했다.'}]
    temporal, spatial = make_labels(row, facts)
    assert 'must correctly identify' in temporal
    assert '문을 열었다' in temporal and '편지를 발견했다.' in temporal
    assert 'Presence' in spatial
    temporal, spatial = make_labels(row | {'data_type': 'past-absence'}, facts)
    assert 'not learned' in temporal and 'Absence' in spatial
    assert 'must correctly identify' not in temporal


def test_chunks_keep_all_source_text_and_never_include_later_episodes():
    first, second = '가' * 40000, '나' * 40000
    episodes = [{'number': 1, 'text': first}, {'number': 2, 'text': second}, {'number': 3, 'text': '다' * 20}]
    text = '\n'.join(chunks(episodes, 2))
    assert text.count('가') == len(first) and text.count('나') == len(second)
    assert '다' not in text
    assert parse('not JSON') is None


def test_candidate_requires_literal_quote_and_both_reviewers(monkeypatch):
    row = {'id': 'w01-001', 'data_type': 'future', 'cutoff': 1, 'event_episode': 2,
           'event_summary': '상자 발견', 'character': '가람'}
    work = {'episodes': [{'number': 1, 'text': '가람은 집에 있었다.'},
                         {'number': 2, 'text': '가람이 방에서 상자를 찾았다.'}]}
    draft = {'valid': True, 'alias_certain': True, 'event_quote': '가람이 방에서 상자를 찾았다.',
             'scene_quote': '가람이 방에서 상자를 찾았다.', 'question': '그 방에서 무엇을 찾으셨나요?', 'facts': []}
    passed = {'event': 'yes', 'temporal': 'yes', 'presence': 'yes', 'question': 'yes', 'quotes': []}
    calls = []

    def ask(stage, qid, model, effort, instructions, text, max_tokens):
        calls.append((stage, model, effort))
        return json.dumps(draft if stage == 'v2-write' else passed, ensure_ascii=False)

    monkeypatch.setattr(kv_build.audit, 'ask', ask)
    assert assess(row, work)['stage'] == 'accepted'
    assert [call[1] for call in calls] == ['gpt-6.2-sol', 'gpt-6.2-sol', 'gpt-6.1-terra']
    assert calls[-1][2] == 'high'
    draft['event_quote'] = '원문에 없는 문장'
    calls.clear()
    assert assess(row, work)['stage'] == 'quote'
    assert len(calls) == 1
