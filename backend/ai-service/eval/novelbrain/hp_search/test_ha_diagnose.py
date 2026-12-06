"""공통 오답의 원인 판정 실패는 원인으로 위장하지 않는다."""
from ha_diagnose import Diagnostic, current_verdict_answers, diagnose, diagnosis_current, make_payload, payload_hash


class FakeJudge:
    def __init__(self, response):
        self.response = response

    def ask(self, kind, instructions, message, **kwargs):
        if isinstance(self.response, Exception):
            raise self.response
        assert kwargs['schema'] is Diagnostic
        return self.response


def test_diagnosis_preserves_reason_only_in_local_record():
    result = diagnose(5, {'question': 'private'}, FakeJudge(Diagnostic(category='future_premise', reason='private')))
    assert result == {'id': 5, 'category': 'future_premise', 'reason': 'private', 'failure': None}


def test_diagnosis_failure_is_not_a_valid_cause():
    result = diagnose(5, {}, FakeJudge(RuntimeError()))
    assert result == {'id': 5, 'category': None, 'failure': 'RuntimeError'}


def test_only_successful_diagnosis_for_same_inputs_is_current():
    payload = {'answer': 'a'}
    saved = {'category': 'model_error', 'input_hash': payload_hash(payload)}
    assert diagnosis_current(saved, payload)
    assert not diagnosis_current(saved, {'answer': 'b'})
    assert not diagnosis_current({**saved, 'category': None}, payload)


def test_old_verdict_answers_cannot_enter_common_failure_diagnosis():
    rows = [{'config': 'none'}, {'config': 'a+verdict', 'verdict_version': 'old'},
            {'config': 'b+verdict', 'verdict_version': 'new'}]
    assert current_verdict_answers(rows, 'new') == [rows[0], rows[2]]


def test_diagnosis_uses_recomputed_context_for_goldv2():
    row = {'id': 1, 'type': 'future', 'question': 'q', 'temporal_label': 't', 'spatial_label': '-', 'own_items': []}
    answers = {(1, 'current'): {'response': 'a', 'spatial': None, 'temporal': 0}}
    base = {1: {'items': {'current': [{'ref': 'old', 'text': 'old'}]}}}
    overrides = {(1, 'current'): {'items': [{'ref': 'new', 'text': 'new'}]}}
    payload = make_payload(row, ['current'], answers, base, {}, {}, ('current',), (), overrides=overrides)
    assert payload['configurations'][0]['context'] == ['new']
