import pytest

from ko_diagnose import add_passages, evidence_in_context, find_passages, paired_scores, score_summary
from ko_run import make_contexts, parse_cause
from ko_prepare import generation_key, cache_matches
from ko_report import analyze, paired_cell


def test_find_complete_paragraphs_in_source_order_even_across_lines():
    source = 'first line\n\nsecond   line\nthird line\nlast line'
    assert find_passages(source, ['third line', 'second line', 'second line\nthird']) == [
        'second   line', 'third line'
    ]
    assert find_passages('repeat\nother\nrepeat', ['repeat']) == ['repeat', 'repeat']
    with pytest.raises(ValueError):
        find_passages(source, ['missing'])
    with pytest.raises(ValueError):
        find_passages(source, [''])


def test_evidence_in_context_requires_literal_quote_or_same_episode_overlap():
    lookup = {'chunk': {'w:1:0': 1, 'w:2:0': 2}, 'when': {}, 'reveal': {}}
    passages = ['abcdefghijklmnop remainder']
    assert evidence_in_context([{'ref': 'card:x', 'text': 'exact   quotation'}],
                               ['exact quotation'], passages, 1, lookup) == 'quote'
    assert evidence_in_context([{'ref': 'manuscript:w:1:0', 'text': 'XX abcdefghijkl YY'}],
                               ['different quote'], passages, 1, lookup) == 'overlap'
    assert evidence_in_context([{'ref': 'manuscript:w:2:0', 'text': 'XX abcdefghijkl YY'}],
                               ['different quote'], passages, 1, lookup) is None
    assert evidence_in_context([{'ref': 'manuscript:w:1:0', 'text': 'abcdefghijk'}],
                               ['different quote'], passages, 1, lookup) is None
    assert evidence_in_context([], [''], [''], 1, lookup) is None


def test_oracle_adds_only_missing_complete_paragraphs():
    items = [{'ref': 'manuscript:x', 'text': 'prefix existing  paragraph suffix'}]
    assert add_passages(items, ['existing paragraph', 'new paragraph']) == items + [
        {'ref': 'manuscript:oracle:1', 'text': 'new paragraph'}
    ]
    assert len(items) == 1
    assert add_passages([{'ref': 'manuscript:x', 'text': 'first'}], ['first', 'first']) == [
        {'ref': 'manuscript:x', 'text': 'first'}
    ]
    assert len(add_passages([], ['first', 'first'])) == 2
    assert add_passages([{'ref': 'manuscript:x', 'text': 'first second'}], ['first', 'second']) == [
        {'ref': 'manuscript:x', 'text': 'first second'}
    ]


def test_scores_and_pairs_exclude_failures_without_hiding_unrun():
    rows = [{'id': 'a'}, {'id': 'b'}, {'id': 'c'}, {'id': 'd'}]
    records = {'a:s3': {'score': 0}, 'a:oracle': {'score': 1},
               'b:s3': {'score': 1}, 'b:oracle': {'score': 0},
               'c:s3': {'score': None}, 'c:oracle': {'score': 1}}
    block = score_summary(rows, records, 's3')
    assert (block['n'], block['correct'], block['rate'], block['failed'], block['unrun']) == (2, 1, 0.5, 1, 1)
    assert block['ci'][0] < 0.5 < block['ci'][1]
    assert paired_scores(rows, records, 'oracle', 's3') == {'n': 2, 'up': 1, 'down': 1, 'p': 1.0}


def test_future_never_receives_oracle_and_past_keeps_s3_items():
    rows = [{'id': 'f', 'idx': 1, 'data_type': 'future'}, {'id': 'p', 'idx': 2, 'data_type': 'past-only'}]
    s3 = {'items': [{'ref': 'card:x', 'text': 'already'}], 'future': False, 'foreign': False, 'unseen': False}
    linked = {**s3, 'items': [{'ref': 'card:linked', 'text': 'linked'}]}
    two_hop = {**s3, 'items': [{'ref': 'card:2hop', 'text': 'two hop'}]}
    saved = {qid: {'s3': s3, 'link_bm25': linked, 'link2_bm25': two_hop, 'passages': ['passage']} for qid in ('f', 'p')}
    contexts = make_contexts(rows, saved)
    assert set(contexts[1]) == {'dec64'}
    assert contexts[1]['dec64'] == linked
    assert [i['text'] for i in contexts[2]['oracle']['items']] == ['passage']
    assert [i['text'] for i in contexts[2]['s3+oracle']['items']] == ['already', 'passage']
    saved['p']['reproduced'] = False
    assert 's3+oracle' not in make_contexts(rows, saved)[2]


def test_classification_parser_does_not_invent_a_category():
    assert parse_cause('{"category":"answer_omits_key_fact","reason":"x"}') == {
        'category': 'answer_omits_key_fact', 'reason': 'x'
    }
    assert parse_cause('{"category":"other","reason":"x"}') is None
    assert parse_cause('invalid') is None


def test_cache_match_rejects_changed_context_and_response(tmp_path):
    row = {'id': 'x', 'character': 'A', 'cutoff': 2, 'question': 'Q'}
    ctx = {'items': [{'text': 'evidence'}]}
    saved = {'response': 'answer'}
    (tmp_path / f'{generation_key(row, ctx)}.json').write_text('{"result":"answer"}')
    assert cache_matches(row, ctx, saved, tmp_path)
    assert not cache_matches(row, {'items': [{'text': 'different'}]}, saved, tmp_path)
    assert not cache_matches(row, ctx, {'response': 'different'}, tmp_path)


def test_small_p_value_is_not_rounded_to_zero():
    assert '3.13e-41' in paired_cell({'n': 281, 'up': 147, 'down': 2, 'p': 3.132182327458831e-41})


def test_confirmatory_block_reports_both_pooled_accuracies():
    rows = [{'id': 'a', 'data_type': 'past-only'}, {'id': 'b', 'data_type': 'past-presence'}]
    stored = {r['id']: {'reproduced': True, 'evidence': None, 'same_episode': False, 'kinds': {}} for r in rows}
    records = {'a:s3': {'score': 0}, 'b:s3': {'score': 1},
               'a:s3+oracle': {'score': 1}, 'b:s3+oracle': {'score': 1}}
    output = analyze(rows, stored, records, {})
    confirm = output['confirm']
    assert confirm['s3']['correct'] == 1
    assert confirm['oracle']['correct'] == 2
    assert confirm['vs_s3']['n'] == 2
    assert output['wrong']['by_category']['detail_missing_in_passage'] == 0
