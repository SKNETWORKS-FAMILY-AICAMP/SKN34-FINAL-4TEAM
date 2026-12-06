import pytest

from hp_path_core import accept_plan, dialogue, grade_needed, independent_grade, note_judge_retry, paired, question_scene, reference_answer, request_for, stats, test_ids as selected_test_ids, voice_refs
from hp_path_run import compatible_replay, generation_calls, summarize
from app.simulation import service
from app.simulation.models import SimulationPlan


def test_request_preserves_question_character_and_cutoff():
    row = {'question': '그때 어디에 있었나요?', 'character_key': 'person_1', 'cutoff': 12}
    request, target = request_for(row, '가상인물')
    assert row['question'] in request
    assert '가상인물' in request
    assert target == {'workId': 'eval', 'episode': 12}
    assert accept_plan({'mode': 'if', 'premise': '질문을 받는다면', 'characterIds': ['id-1']}, 'id-1')
    assert not accept_plan({'mode': 'flow', 'premise': request, 'characterIds': ['id-1']}, 'id-1')
    assert not accept_plan({'mode': 'if', 'premise': request, 'characterIds': ['id-2']}, 'id-1')


def test_question_is_previous_visible_line_and_recall_query():
    question = '그때 어디에 있었나요?'
    plan = SimulationPlan(mode='if', premise='질문을 받는다면', characterIds=['id-1'])
    scene = question_scene(plan, question)
    seen = service.seen_lines(scene)
    assert seen[-1]['text'] == question
    assert question in service._query(service._direction(plan, None), seen)
    assert all(t.kind != 'narration' for t in scene.result.turns)


def test_stats_distinguishes_no_answer_from_failed_judgment():
    records = [
        {'answer': '답', 'temporal': 1, 'spatial': 1, 'score': 1},
        {'answer': None, 'temporal': None, 'spatial': None, 'score': None},
        {'answer': '답', 'temporal': None, 'spatial': 0, 'score': 0},
        {'answer': '답', 'temporal': None, 'spatial': None, 'score': None},
    ]
    out = stats(records, 'score')
    assert out['valid'] == {'n': 2, 'correct': 1, 'rate': 0.5, 'ci': pytest.approx([0.0945286548, 0.9054713452])}
    assert out['missing_answer_zero']['n'] == 3
    assert out['missing_answer_zero']['correct'] == 1
    assert out['missing_answer_zero']['rate'] == pytest.approx(1 / 3)
    assert out['no_answer'] == 1
    assert out['unscored_answer'] == 1


def test_pairing_uses_same_ids_and_excludes_missing_scores():
    actual = [{'id': 1, 'score': 1}, {'id': 2, 'score': 0}, {'id': 3, 'score': None}, {'id': 4, 'score': 1}]
    baseline = [{'id': 1, 'score': 0}, {'id': 2, 'score': 1}, {'id': 3, 'score': 0}]
    assert paired(actual, baseline, 'score') == {'n': 2, 'up': 1, 'down': 1, 'p': 1.0}
    assert paired([], [], 'score') == {'n': 0, 'up': 0, 'down': 0, 'p': None}


def test_test_ids_match_balanced_half_and_are_deterministic():
    rows = [{'id': n, 'type': kind} for kind, base in [('future', 0), ('past-only', 10), ('past-absence', 20), ('past-presence', 30)]
            for n in range(base, base + 5)]
    selected = selected_test_ids(rows)
    assert len(selected) == 10
    assert selected == selected_test_ids(list(reversed(rows)))
    assert len(selected & {r['id'] for r in rows if r['type'] == 'future'}) in (2, 3)


def test_dialogue_extracts_only_the_spoken_answer():
    assert dialogue('그가 고개를 끄덕였다. "몰라요."') == '몰라요.'
    assert dialogue('행동만 썼다.') is None


def test_independent_grade_checks_time_after_space_failure():
    class Judge:
        prompts = []

        def ask(self, kind, system, prompt, **kwargs):
            self.prompts.append(prompt)
            return '0' if 'spatial-fact' in prompt else '1'

    judge = Judge()
    row = {'type': 'past-presence', 'question': '질문', 'spatial_label': 'spatial-fact', 'temporal_label': 'temporal-fact'}
    template = '{agent_name} {question_0} {answer_0} {agent_fact_0}'
    assert independent_grade(judge, row, '답', '인물', template) == {'spatial': 0, 'temporal': 1, 'score': 0}
    assert len(judge.prompts) == 2


def test_summary_counts_exhausted_failed_turns_only():
    common = {'type': 'future', 'answer': None, 'checks': []}
    records = [
        {**common, 'id': 1, 'failure': 'turn_incomplete', 'scene_status': 'stopped', 'rewrites': 2},
        {**common, 'id': 2, 'failure': None, 'scene_status': 'paused', 'rewrites': 2},
        {**common, 'id': 3, 'failure': 'turn_incomplete', 'scene_status': 'failed', 'rewrites': 2},
    ]
    assert summarize(records, [])['overall']['exhausted_turns'] == 1


def test_summary_retains_prior_judge_failures_after_successful_retry():
    rows = [{'id': 1, 'type': 'future', 'answer': '답', 'judge_failure_history': ['LlmFailure']}]
    summary = summarize(rows, [])['overall']
    assert summary['judge_prior_failures'] == {'LlmFailure': 1}
    assert summary['judge_failures'] == {}


def test_judge_retry_saves_previous_failure():
    row = {'judge_failure': 'LlmFailure', 'judge_failure_history': ['old']}
    note_judge_retry(row)
    assert row['judge_failure_history'] == ['old', 'LlmFailure']


def test_reference_answer_keeps_checked_and_final_rejected_separate():
    assert reference_answer({'answer': '통과', 'last_draft': '초안'}) == '통과'
    failed = {'answer': None, 'failure': 'turn_incomplete', 'scene_status': 'stopped', 'rewrites': 2, 'last_draft': '마지막'}
    assert reference_answer(failed) == '마지막'
    assert reference_answer({**failed, 'scene_status': 'failed'}) is None
    assert reference_answer({**failed, 'rewrites': 1}) is None


def test_reference_stats_count_last_drafts_as_answers():
    records = [{'answer': '통과', 'reference_answer': '통과', 'reference_score': 1},
               {'answer': None, 'reference_answer': '마지막', 'reference_score': 0},
               {'answer': None, 'reference_answer': None, 'reference_score': None}]
    out = stats(records, 'reference_score', answer_field='reference_answer')
    assert out['valid']['n'] == 2
    assert out['valid']['correct'] == 1
    assert out['missing_answer_zero']['n'] == 3
    assert out['no_answer'] == 1


def test_summary_separates_failed_draft_scores_from_combined_reference():
    records = [{'id': 1, 'type': 'future', 'answer': '통과', 'reference_score': 1},
               {'id': 2, 'type': 'future', 'answer': None, 'failure': 'turn_incomplete', 'scene_status': 'stopped',
                'rewrites': 2, 'last_draft': '마지막', 'reference_score': 0}]
    summary = summarize(records, [])['overall']
    assert summary['reference']['score']['valid']['n'] == 2
    assert summary['failed_drafts']['score']['valid']['n'] == 1
    assert summary['failed_drafts']['score']['valid']['correct'] == 0


def test_summary_counts_violation_kinds_per_question_and_type():
    records = [{'id': 1, 'type': 'future', 'answer': None, 'checks': ['voice_mix', 'voice_mix', 'premise'],
                'check_details': [{'kind': 'voice_mix', 'source': 'rule', 'detail': '3인칭'},
                                  {'kind': 'voice_mix', 'source': 'model', 'detail': '3인칭과 질문자'}]},
               {'id': 2, 'type': 'future', 'answer': None, 'checks': ['knowledge_leak', 'voice_mix']},
               {'id': 3, 'type': 'past-only', 'answer': None, 'checks': ['voice_mix']}]
    report = summarize(records, [])
    assert report['overall']['violations']['voice_mix'] == {'attempts': 4, 'questions': 3}
    assert report['types']['future']['violations']['voice_mix'] == {'attempts': 3, 'questions': 2}
    assert report['violations_by_id']['1'] == {'voice_mix': 2, 'premise': 1}
    assert report['overall']['violation_sources']['voice_mix'] == {'rule': 1, 'model': 1}
    assert report['overall']['voice_detail_mentions'] == {'model_total': 1, 'third_person': 1, 'questioner': 1}


def test_cache_replay_must_reproduce_outcome_without_model_calls():
    previous = {'failure': 'turn_incomplete', 'answer': None, 'scene_status': 'stopped',
                'rewrites': 2, 'logical': {'plan': 1, 'act': 3, 'check': 3}}
    replayed = {**previous, 'calls': {}, 'checks': ['voice_mix']}
    assert compatible_replay(previous, replayed)
    assert not compatible_replay(previous, {**replayed, 'calls': {'act': 1}})
    assert not compatible_replay(previous, {**replayed, 'scene_status': 'paused'})
    assert not compatible_replay(previous, {**replayed, 'logical': {'act': 1}})


def test_pilot_call_counts_exclude_later_judging():
    row = {'calls': {'plan': 1, 'act': 2, 'check': 2, 'judge': 3}}
    assert generation_calls(row, 'calls') == 5


def test_grade_resumes_missing_independent_dimensions():
    assert grade_needed({'temporal': None, 'spatial': 0, 'score': 0}, 'past-presence')
    assert not grade_needed({'temporal': 1, 'spatial': 0, 'score': 0}, 'past-presence')
    assert not grade_needed({'temporal': 1}, 'future')
    assert grade_needed({'reference_temporal': 1, 'reference_spatial': None}, 'past-absence', 'reference_')


def test_voice_reference_evidence_reports_ambiguous_and_missing_matches():
    records = [{'check_details': [{'kind': 'voice_mix', 'source': 'model', 'detail': 'a'},
                                  {'kind': 'voice_mix', 'source': 'model', 'detail': 'b'},
                                  {'kind': 'voice_mix', 'source': 'model', 'detail': 'c'}]}]
    verdicts = [{'checks': [{'kind': 'voice_mix', 'passed': False, 'detail': 'a', 'refs': ['scene:0']},
                            {'kind': 'voice_mix', 'passed': False, 'detail': 'b', 'refs': ['scene:0']}]},
                {'checks': [{'kind': 'voice_mix', 'passed': False, 'detail': 'b', 'refs': ['card:1#soul']}]}]
    assert voice_refs(records, verdicts) == {'model_flags': 3, 'resolved': 1, 'scene_question': 1, 'ambiguous': 1, 'missing': 1}
