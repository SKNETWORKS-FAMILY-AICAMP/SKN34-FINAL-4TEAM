"""기존 판정 재사용과 독립 항목의 분모·짝 비교를 확인한다."""

from ha_independent import ReuseJudge, cached_verdicts, fingerprint, independent_record, paired_compare, select_config, summarize
from ha_independent_report import cross_table, metric_table
from llm import Ledger, Llm
from run_timechara import JUDGE_SYSTEM, JUDGE_TOKENS


def test_skipped_time_is_unknown_until_recovered_but_official_score_stays_zero():
    old = {'id': 1, 'config': 'x', 'type': 'past-absence', 'score': 0, 'spatial': 0, 'temporal': 0}
    assert independent_record(old, None) == {**old, 'temporal': None}
    assert independent_record(old, {'temporal': 1}) == {**old, 'temporal': 1}


def test_existing_time_and_spatial_verdicts_remain_separate_from_failures():
    old = {'id': 1, 'config': 'x', 'type': 'past-presence', 'score': None, 'spatial': 1, 'temporal': None}
    assert independent_record(old, None) == old
    cached = {'spatial': None, 'temporal': 1}
    assert independent_record(old, None, cached) == {**old, 'temporal': 1}
    old = {**old, 'score': 1, 'temporal': 1}
    assert independent_record(old, None) == old


def test_failed_official_grade_recovers_available_dimensions_from_read_only_cache(tmp_path):
    llm = Llm(Ledger(tmp_path / 'calls.jsonl'), tmp_path / 'cache', model='test-model')
    template = '{agent_name}|{question_0}|{answer_0}|{agent_fact_0}'
    row = {'type': 'past-absence', 'question': 'q', 'judge_name': 'n', 'spatial_label': 's', 'temporal_label': 't'}
    old = {'id': 1, 'config': 'x', 'type': 'past-absence', 'score': None,
           'spatial': None, 'temporal': None, 'response': 'a'}
    path = llm._path(JUDGE_SYSTEM, 'n|q|a|s', None, JUDGE_TOKENS)
    path.write_text('{"result": "1"}')
    cached = cached_verdicts(row, old, template, llm)
    assert cached == {'spatial': 1, 'temporal': None}
    result = independent_record(old, None, cached)
    assert result['score'] is None and result['spatial'] == 1 and result['temporal'] is None
    assert not llm.ledger.path.exists()


def test_old_judge_cache_is_reused_without_a_new_call(tmp_path):
    llm = Llm(Ledger(tmp_path / 'calls.jsonl'), tmp_path / 'new', model='test-model')
    old = tmp_path / 'old'
    old.mkdir()
    path = old / llm._path('system', 'prompt', None, JUDGE_TOKENS).name
    path.write_text('{"result": "1"}')
    assert ReuseJudge(llm, old).ask('judge', 'system', 'prompt', max_output_tokens=JUDGE_TOKENS) == '1'
    assert not llm.ledger.path.exists() and not list(llm.cache_dir.iterdir())


def test_resumed_time_judgment_is_bound_to_original_answer_and_labels():
    row = {'question': 'q', 'judge_name': 'n', 'spatial_label': 's', 'temporal_label': 't'}
    answer = {'config': 'none', 'response': 'a'}
    saved = fingerprint(row, answer, 'template')
    assert saved != fingerprint(row, {**answer, 'response': 'different'}, 'template')
    assert saved != fingerprint({**row, 'temporal_label': 'different'}, answer, 'template')


def test_summary_counts_each_item_and_joint_error_only_when_both_are_known():
    rows = [
        {'type': 'future', 'temporal': 1, 'spatial': None, 'score': 1},
        {'type': 'past-absence', 'temporal': 0, 'spatial': 1, 'score': 0},
        {'type': 'past-absence', 'temporal': 1, 'spatial': 0, 'score': 0},
        {'type': 'past-presence', 'temporal': 0, 'spatial': 0, 'score': 0},
        {'type': 'past-presence', 'temporal': None, 'spatial': 0, 'score': 0},
    ]
    result = summarize(rows)
    assert result['temporal']['correct'] == 2 and result['temporal']['n'] == 4
    assert result['spatial']['correct'] == 1 and result['spatial']['n'] == 4
    assert result['official']['correct'] == 1 and result['official']['n'] == 5
    assert result['cross'] == {'space_only': 1, 'time_only': 1, 'neither': 1, 'both': 0, 'unknown': 1}
    assert result['types']['past-absence']['temporal']['n'] == 2


def test_paired_comparison_uses_paired_denominators_and_clusters():
    a = [{'id': 1, 'temporal': 1, 'spatial': None}, {'id': 2, 'temporal': 1, 'spatial': 0},
         {'id': 3, 'temporal': None, 'spatial': 1}, {'id': 4, 'temporal': 1, 'spatial': None}]
    b = [{'id': 1, 'temporal': 0, 'spatial': None}, {'id': 2, 'temporal': 0, 'spatial': 1},
         {'id': 3, 'temporal': 1, 'spatial': 0}, {'id': 4, 'temporal': 0, 'spatial': None}]
    result = paired_compare(a, b, {1: 'e1', 2: 'e1', 3: 'e2', 4: 'e2'}, samples=100)
    assert result['temporal_n'] == 3 and result['spatial_n'] == 2
    assert result['delta'] == 0.5 and result['up'] == 3 and result['down'] == 1
    assert result['clusters'] == 2 and result['interval'] is not None


def test_selection_averages_time_and_space_and_breaks_ties_by_simplicity():
    def summary(t_correct, t_n, s_correct, s_n):
        return {'temporal': {'correct': t_correct, 'n': t_n}, 'spatial': {'correct': s_correct, 'n': s_n}}

    assert select_config({'none': summary(8, 10, 2, 4), 'current': summary(6, 10, 3, 4)}) == 'current'
    assert select_config({'current': summary(8, 10, 2, 4), 'none': summary(8, 10, 2, 4)}) == 'none'


def test_tables_show_denominators_and_each_joint_error_without_raw_content():
    rows = [{'type': 'past-absence', 'temporal': 1, 'spatial': 0, 'score': 0}]
    summaries = {name: summarize(rows) for name in ('none', 'current', 'link_bm25', 'link_bm25+guard', 'oracle',
                 'link_bm25+verdict', 'link_bm25_nofilter', 'none_empty', 'none_english', 'current+repeat',
                 'a1-b0', 'a1-recency05', 'a1-b0+guard', 'a1-b0+verdict')}
    assert '1/1=1.000' in metric_table(summaries, 'temporal')
    assert '| none | past-absence | 0 | 1 | 0 | 0 | 0 |' in cross_table(summaries)
