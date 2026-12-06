import pytest

import kv_analyze
from kv_analyze import Gateway, audit_summary, pending_scores, scores
from llm import LlmFailure


def test_missing_audit_stays_unresolved_and_defects_count():
    rows = [{'id': 'a', 'work': 'w', 'data_type': 'future'},
            {'id': 'b', 'work': 'w', 'data_type': 'future'}]
    valid = {'verdict': 'valid', 'defects': []}
    defect = {'verdict': 'defect', 'defects': ['question']}
    results = {'a': {'gpt-6.2-sol': valid, 'gpt-6.1-terra': defect}, 'b': {'gpt-6.2-sol': valid}}
    summary = audit_summary(rows, results)['future']
    assert summary['n'] == 2 and summary['strict_valid'] == 0
    assert summary['incomplete'] == 1 and summary['decision'] == '결정 필요'
    assert summary['defects']['gpt-6.1-terra'] == {'question': 1}
    assert summary['agreement']['excluded'] == 1
    assert summary['verdicts']['gpt-6.1-terra'] == {'defect': 1, 'missing': 1}


def test_accuracy_separates_failures_and_unrun():
    rows = [{'id': 'a', 'data_type': 'future'}, {'id': 'b', 'data_type': 'future'},
            {'id': 'c', 'data_type': 'future'}]
    records = [{'id': 'a', 'config': 'zero', 'data_type': 'future', 'score': 1},
               {'id': 'b', 'config': 'zero', 'data_type': 'future', 'score': None}]
    assert scores(rows, records)['zero']['future'] == {
        'n': 1, 'correct': 1, 'rate': 1, 'failed': 1, 'unrun': 1,
    }


def test_resume_retries_failed_scores_but_keeps_successes():
    rows = [{'id': 'a'}, {'id': 'b'}]
    saved = {'a:zero': {'score': 0}, 'a:s3': {'score': 1}, 'b:zero': {'score': None}}
    assert [(row['id'], config) for row, config in pending_scores(rows, saved)] == [('b', 'zero'), ('b', 's3')]


def test_gateway_uses_requested_models_and_keeps_failures(monkeypatch):
    calls = []

    def ask(stage, qid, model, effort, instructions, text, max_tokens):
        calls.append((stage, model, effort))
        return 'ok' if stage == 'v2-gen' else None

    monkeypatch.setattr(kv_analyze.audit, 'ask', ask)
    gateway = Gateway('v2-w01-001')
    assert gateway.ask('gen', 'system', 'question', max_output_tokens=100) == 'ok'
    with pytest.raises(LlmFailure):
        gateway.ask('judge', 'system', 'answer', max_output_tokens=100)
    assert calls == [('v2-gen', 'gpt-6.1-terra', 'low'), ('v2-judge', 'gpt-6.2-sol', None)]
