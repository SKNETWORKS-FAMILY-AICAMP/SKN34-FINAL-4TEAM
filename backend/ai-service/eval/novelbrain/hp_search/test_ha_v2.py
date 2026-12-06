"""수정된 정답표는 바뀐 시점과 oracle 입력만 다시 실행한다."""
import pytest

import ha_v2
from ha_v2 import check_manifest, rerun_configs, reusable


def test_cutoff_change_reruns_all_configurations():
    assert rerun_configs({'cutoff': 1}, {'cutoff': 2}, False, ('none', 'current', 'oracle')) == (
        'none', 'current', 'oracle')


def test_unchanged_cutoff_reruns_oracle_only_when_gold_changed():
    assert rerun_configs({'cutoff': 2}, {'cutoff': 2}, True, ('none', 'current', 'oracle')) == ('oracle',)
    assert rerun_configs({'cutoff': 2}, {'cutoff': 2}, False, ('none', 'current', 'oracle')) == ()


def test_changed_goldv2_inputs_cannot_reuse_prior_results():
    check_manifest({'questions': 'old'}, {'questions': 'old'})
    with pytest.raises(ValueError):
        check_manifest({'questions': 'old'}, {'questions': 'new'})


def test_verdict_results_require_current_rule_version():
    assert reusable({'verdict_version': 'v2'}, 'a1-b0+verdict', 'v2')
    assert not reusable({'verdict_version': 'v1'}, 'a1-b0+verdict', 'v2')
    assert reusable({}, 'none', 'v2')
    assert not reusable(None, 'none', 'v2')


def test_goldv2_contexts_without_a_manifest_are_not_adopted(tmp_path, monkeypatch):
    monkeypatch.setattr(ha_v2, 'input_manifest', lambda *args: {'question': 'new'})
    (tmp_path / 'v2-contexts.jsonl').write_text('{}\n')
    with pytest.raises(ValueError):
        ha_v2.ensure_manifest(tmp_path, tmp_path)
