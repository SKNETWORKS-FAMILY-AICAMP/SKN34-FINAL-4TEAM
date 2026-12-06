"""운영 대사 모델 재측정의 독립 판정과 같은 입력 검증."""
import json

from ha_terra import grade_independent, same_input, saved_context, select_rows, terra_options
from ha_terra_report import coverage, current_grade, hit_cross, paired_metric
from ha_independent import fingerprint
from ha_special import VERDICT_VERSION
from llm import Ledger, Llm
from run_timechara import GEN_TOKENS, JUDGE_SYSTEM


class Judge:
    def __init__(self, answers):
        self.answers = iter(answers)
        self.calls = []

    def ask(self, kind, system, prompt, **options):
        self.calls.append((kind, system, prompt, options))
        answer = next(self.answers)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_terra_request_sets_operational_model_and_reasoning_effort():
    actual = terra_options({'input': 'q', 'model': 'ignored', 'store': True})
    assert actual['model'] == 'gpt-6.1-terra' and actual['reasoning'] == {'effort': 'low'}
    assert actual['input'] == [{'role': 'user', 'content': 'q'}] and actual['store'] is False


def test_failed_spatial_judgment_does_not_suppress_time():
    row = {'type': 'past-absence', 'question': 'q', 'judge_name': 'n', 'spatial_label': 's', 'temporal_label': 't'}
    answer = {'id': 1, 'config': 'none', 'response': 'a'}
    judge = Judge([RuntimeError(), '1'])
    result = grade_independent(row, answer, judge, '{agent_name}|{question_0}|{answer_0}|{agent_fact_0}')
    assert len(judge.calls) == 2 and all(c[1] == JUDGE_SYSTEM for c in judge.calls)
    assert result['spatial'] is None and result['temporal'] == 1 and result['score'] is None
    assert 'RuntimeError' in result['failure']


def test_failed_time_judgment_does_not_erase_successful_spatial_judgment():
    row = {'type': 'past-absence', 'question': 'q', 'judge_name': 'n', 'spatial_label': 's', 'temporal_label': 't'}
    answer = {'id': 1, 'config': 'none', 'response': 'a'}
    result = grade_independent(row, answer, Judge(['1', RuntimeError()]),
                               '{agent_name}|{question_0}|{answer_0}|{agent_fact_0}')
    assert result['spatial'] == 1 and result['temporal'] is None and result['score'] is None
    assert 'RuntimeError' in result['failure']


def test_official_score_remains_zero_when_independent_time_cannot_be_parsed():
    row = {'type': 'past-presence', 'question': 'q', 'judge_name': 'n', 'spatial_label': 's', 'temporal_label': 't'}
    result = grade_independent(row, {'id': 1, 'config': 'current', 'response': 'a'}, Judge(['0', 'bad']),
                               '{agent_name}|{question_0}|{answer_0}|{agent_fact_0}')
    assert result['spatial'] == 0 and result['temporal'] is None and result['score'] == 0
    assert result['failure'] == 'judge:parse'


def test_same_input_must_match_the_existing_answer_cache(tmp_path):
    old = Llm(Ledger(tmp_path / 'calls'), tmp_path / 'cache', model='gpt-6-luna')
    old._path('system', 'prompt', None, GEN_TOKENS).write_text(json.dumps({'result': 'old answer'}))
    assert same_input(old, 'system', 'prompt', 'old answer')
    assert not same_input(old, 'system', 'prompt', 'different answer')
    assert not same_input(old, 'system', 'different prompt', 'old answer')
    assert not old.ledger.path.exists()


def test_context_selection_reuses_each_saved_ranking_and_verdict():
    row = {'id': 1}
    base = {1: {'stamp': 'ok', 'failure': None, 'items': {'current': ['c'], 'link_bm25': ['b']}}}
    special = {(1, 'oracle'): {'stamp': 'ok', 'failure': None, 'items': ['o']},
               (1, 'link_bm25+verdict'): {'stamp': 'ok', 'failure': None, 'items': ['b'],
                                            'verdict_version': VERDICT_VERSION, 'verdict': 'unknown'}}
    extra = {(1, 'a1-b0'): {'stamp': 'ok', 'failure': None, 'items': ['a']}}
    assert saved_context(row, 'none', base, special, extra, 'ok') == ([], None)
    assert saved_context(row, 'current', base, special, extra, 'ok') == (['c'], None)
    assert saved_context(row, 'link_bm25+guard', base, special, extra, 'ok') == (['b'], None)
    assert saved_context(row, 'oracle', base, special, extra, 'ok') == (['o'], None)
    assert saved_context(row, 'a1-b0', base, special, extra, 'ok') == (['a'], None)
    assert saved_context(row, 'link_bm25+verdict', base, special, extra, 'ok')[0] == ['b']


def test_id_boundaries_allow_disjoint_resumable_work():
    rows = [{'id': 5}, {'id': 2}, {'id': 8}]
    assert [r['id'] for r in select_rows(rows, {2, 5}, min_id=5)] == [5]
    assert [r['id'] for r in select_rows(rows, {2, 5}, min_id=None)] == [2, 5]


def test_model_comparison_uses_only_paired_items_and_event_clusters():
    terra = [{'id': 1, 'temporal': 1}, {'id': 2, 'temporal': 0}, {'id': 3, 'temporal': None}]
    luna = [{'id': 1, 'temporal': 0}, {'id': 2, 'temporal': 1}, {'id': 3, 'temporal': 1}]
    result = paired_metric(terra, luna, 'temporal', {1: 'a', 2: 'b', 3: 'b'})
    assert result['n'] == 2 and result['delta'] == 0 and result['up'] == result['down'] == 1
    assert result['clusters'] == 2 and result['interval'] is not None


def test_hit_cross_keeps_missing_scores_and_contexts_out_of_the_table():
    scores = [{'id': 1, 'score': 1}, {'id': 2, 'score': 0}, {'id': 3, 'score': 0},
              {'id': 4, 'score': None}, {'id': 5, 'score': 1}]
    result = hit_cross(scores, {1: True, 2: True, 3: False, 4: True})
    assert result == {'hit_correct': 1, 'hit_wrong': 1, 'miss_correct': 0, 'miss_wrong': 1,
                      'unscored_or_no_context': 2}


def test_report_does_not_reuse_a_grade_for_a_changed_answer_or_template():
    row = {'id': 1, 'type': 'future', 'question': 'q', 'judge_name': 'n', 'spatial_label': '-', 'temporal_label': 't'}
    answer = {'id': 1, 'config': 'none', 'response': 'a', 'input_hash': 'h'}
    template = '{agent_name}|{question_0}|{answer_0}|{agent_fact_0}'
    good = {**answer, 'judge_hash': fingerprint(row, answer, template), 'temporal': 1}
    grades = {(1, 'none', 'h', good['judge_hash']): good}
    assert current_grade(row, answer, grades, template) == good
    assert current_grade(row, {**answer, 'response': 'different'}, grades, template) is None
    assert current_grade(row, answer, grades, template + ' changed') is None


def test_coverage_counts_generation_and_grading_failures_separately():
    generated = [{'response': 'a'}, {'response': None}]
    graded = [{'failure': None}, {'failure': 'failed:ValueError'}, {'failure': 'judge:parse'}, {'failure': 'not_judged'}]
    assert coverage(generated, graded) == {'generated': 1, 'generate_attempted': 2, 'generate_failed': 1,
                                           'judged': 3, 'judge_failed': 1}
