"""답변 생성과 TimeChara 채점에 서로 다른 모델을 쓴다."""
import pytest
import httpx
import openai

from ha_run import GUARD, Gate, answer_task, assemble_items, candidate_items, check_input_ids, check_query_fingerprint, check_ranking, check_source, generate_task, grade_task


class FakeLlm:
    def __init__(self, results):
        self.results, self.calls = iter(results), []

    def ask(self, kind, system, message, **kwargs):
        self.calls.append((kind, system, message))
        result = next(self.results)
        if isinstance(result, Exception):
            raise result
        return result


def test_candidate_keeps_ranking_text_and_rejects_missing_reference():
    selected = [('card:a', 'one'), ('relation:b@v2', 'two')]
    assert candidate_items(['relation:b@v2', 'card:a'], selected) == [
        {'ref': 'relation:b@v2', 'text': 'two'}, {'ref': 'card:a', 'text': 'one'}]
    try:
        candidate_items(['missing'], selected)
    except KeyError:
        pass
    else:
        raise AssertionError('missing context must fail')


def test_context_must_match_the_previously_measured_first_eight():
    items = [{'ref': str(i), 'text': 'x'} for i in range(8)]
    check_ranking(items, [str(i) for i in range(10)])
    with pytest.raises(ValueError):
        check_ranking(items, ['other'] + [str(i) for i in range(9)])


def test_character_view_always_prepends_own_docs_and_skips_recalled_duplicates():
    own = [{'ref': 'card:a#identity', 'text': 'own'}, {'ref': 'card:a#ep01', 'text': 'memory'}]
    recalled = [{'ref': 'card:a#ep01', 'text': 'duplicate'}, {'ref': 'card:b', 'text': 'other'}]
    assert assemble_items(own, recalled) == [*own, {'ref': 'card:b', 'text': 'other'}]


def test_guarded_answer_is_judged_once_when_spatial_score_is_zero():
    gen, judge = FakeLlm(['answer']), FakeLlm(['reason\n0'])
    row = {'id': 7, 'type': 'past-absence', 'question': 'q', 'role_name': 'name', 'cutoff': 3,
           'judge_name': 'name at episode 3', 'spatial_label': 'spatial', 'temporal_label': 'temporal'}
    template = '{agent_name}|{question_0}|{answer_0}|{agent_fact_0}'
    result = answer_task(row, 'link_bm25+guard', [{'ref': 'a', 'text': 'evidence'}], gen, judge, template)
    assert result['score'] == 0 and result['spatial'] == 0 and result['temporal'] == 0
    assert GUARD in gen.calls[0][1] and 'evidence' in gen.calls[0][2]
    assert len(judge.calls) == 1 and judge.calls[0][0] == 'judge'


def test_generation_and_judgment_failures_have_no_score():
    row = {'id': 7, 'type': 'future', 'question': 'q', 'role_name': 'name', 'cutoff': 3,
           'judge_name': 'name', 'spatial_label': '-', 'temporal_label': 'temporal'}
    template = '{agent_name}|{question_0}|{answer_0}|{agent_fact_0}'
    assert answer_task(row, 'none', [], FakeLlm([RuntimeError()]), FakeLlm([]), template)['score'] is None
    result = answer_task(row, 'none', [], FakeLlm(['answer']), FakeLlm([RuntimeError()]), template)
    assert result['score'] is None and result['failure'] == 'judge:RuntimeError'


def test_generation_and_grading_can_run_in_separate_phases():
    row = {'id': 7, 'type': 'future', 'question': 'q', 'role_name': 'name', 'cutoff': 3,
           'judge_name': 'name', 'spatial_label': '-', 'temporal_label': 'temporal'}
    template = '{agent_name}|{question_0}|{answer_0}|{agent_fact_0}'
    generated = generate_task(row, 'none', [], FakeLlm(['answer']))
    assert generated['response'] == 'answer' and generated['score'] is None and generated['failure'] is None
    judged = grade_task(row, generated, FakeLlm(['reason\n1']), template)
    assert judged['score'] == 1 and judged['failure'] is None


def test_english_baseline_uses_original_prompt_and_question_but_keeps_own_documents():
    row = {'id': 7, 'type': 'future', 'question': 'Korean', 'role_name': 'name', 'cutoff': 3,
           'original_question': 'English', 'original_system': 'English role',
           'judge_name': 'name', 'spatial_label': '-', 'temporal_label': 'temporal',
           'own_items': [{'ref': 'card:a#identity', 'text': 'own'}]}
    gen = FakeLlm(['answer'])
    generated = generate_task(row, 'none_english', [], gen)
    assert gen.calls[0][1] == 'English role' and 'English' in gen.calls[0][2] and 'own' in gen.calls[0][2]
    judge = FakeLlm(['1'])
    grade_task(row, generated, judge, '{agent_name}|{question_0}|{answer_0}|{agent_fact_0}')
    assert '|English|' in judge.calls[0][2]


def test_rate_limit_reduces_concurrency_and_records_count(tmp_path):
    gate = Gate(8, events_path=tmp_path / 'limits.jsonl')
    request = httpx.Request('POST', 'http://localhost')
    response = httpx.Response(429, request=request)

    def fail():
        raise openai.RateLimitError('limited', response=response, body=None)

    with pytest.raises(openai.RateLimitError):
        gate.call(fail)
    assert gate.limit == 4 and gate.rate_limits == 1
    assert len((tmp_path / 'limits.jsonl').read_text().splitlines()) == 1


def test_verdict_line_applies_to_any_selected_candidate():
    row = {'id': 7, 'type': 'future', 'question': 'q', 'role_name': 'name', 'cutoff': 3,
           'verdict': '판정: 미래', 'verdict_version': 'v2', 'judge_name': 'name', 'spatial_label': '-', 'temporal_label': 'temporal'}
    gen = FakeLlm(['answer'])
    result = generate_task(row, 'a1-best+verdict', [], gen)
    assert '판정: 미래' in gen.calls[0][1]
    assert result['verdict_version'] == 'v2'


def test_failed_second_judge_does_not_keep_first_judges_score():
    row = {'id': 7, 'type': 'future', 'question': 'q', 'judge_name': 'name',
           'spatial_label': '-', 'temporal_label': 'temporal'}
    previous = {'id': 7, 'config': 'link_bm25', 'response': 'answer', 'score': 1,
                'spatial': None, 'temporal': 1, 'failure': None}
    result = grade_task(row, previous, FakeLlm([RuntimeError()]), '{agent_name}|{question_0}|{answer_0}|{agent_fact_0}')
    assert result['score'] is None and result['temporal'] is None and result['failure'] == 'judge:RuntimeError'


def test_question_ids_must_be_unique_and_match_saved_rankings():
    check_input_ids([{'id': 1}, {'id': 2}], {1: {}, 2: {}})
    with pytest.raises(ValueError):
        check_input_ids([{'id': 1}, {'id': 1}], {1: {}, 2: {}})
    with pytest.raises(ValueError):
        check_input_ids([{'id': 1}, {'id': 2}], {1: {}, 3: {}})


def test_timechara_source_must_match_saved_sample_hash(tmp_path):
    import hashlib

    source = tmp_path / 'test.json'
    source.write_text('[]')
    check_source(source, hashlib.sha256(b'[]').hexdigest())
    source.write_text('[1]')
    with pytest.raises(ValueError):
        check_source(source, hashlib.sha256(b'[]').hexdigest())


def test_query_vector_fingerprint_depends_on_question_order():
    import hashlib
    import json
    from embed import MAX_CHARS

    texts = ['first', 'second']
    fingerprint = hashlib.sha256(json.dumps(['query', MAX_CHARS, texts], ensure_ascii=False).encode()).hexdigest()
    check_query_fingerprint(texts, fingerprint)
    with pytest.raises(ValueError):
        check_query_fingerprint(list(reversed(texts)), fingerprint)
