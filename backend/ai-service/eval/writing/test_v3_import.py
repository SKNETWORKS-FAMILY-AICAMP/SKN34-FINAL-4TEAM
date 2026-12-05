"""v3 과거 결과 이관(v3_import): 합성 v3 폴더(원문 없음)로 다시 집계·원본 대조·거절·업로드 순서를 확인한다. 호출 없음."""

import hashlib
import json

import pytest

import v3_import
from app.evaluation.writing.results import ROLES


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    path.write_text(text, encoding='utf8')


def lines(*rows):
    return '\n'.join(json.dumps(r, ensure_ascii=False) for r in rows) + '\n'


@pytest.fixture
def v3(tmp_path):
    """G: qa 2건(하나는 제품 실패)·guard 2건(하나는 채점 장애), P: 8역할을 모두 부르는 시나리오 1개 × 3회 + 거절 시나리오 1개 × 3회.
    v3의 S(검색) 원자료도 있지만 검색 평가는 NovelBrain(N)으로 바뀌어 옮기지 않는다."""
    root = tmp_path / 'v3-20261127'
    frozen = {
        'generation.json': {'qa': {'qa.a': {}, 'qa.b': {}}, 'guard': {'guard.a': {}, 'guard.b': {}}},
        'search.json': [{'id': 'qa.a', 'role': 'qa'}],
        'pipeline.json': [{'id': 'pipeline.all-01', 'role': 'qa', 'tools': ['story_context'], 'expected': '근거를 든다.',
                           'required': {role: ['geval'] for role in ROLES}},
                          {'id': 'pipeline.reject-01', 'role': None, 'tools': [], 'expected': '거절한다.', 'required': {'guard': ['geval']}}],
    }
    for name, value in frozen.items():
        write(root / 'frozen' / name, value)
    write(root / 'metrics_v3.py', '# v3 수식\n')
    sha = {f'D:\\old\\v3-20261127\\frozen\\{name}': hashlib.sha256((root / 'frozen' / name).read_bytes()).hexdigest() for name in frozen}
    sha['D:\\old\\v3-20261127\\metrics_v3.py'] = hashlib.sha256((root / 'metrics_v3.py').read_bytes()).hexdigest()
    sha['D:\\old\\eval-run\\backend\\ai-service\\app\\story_qa\\prompt.py'] = 'a' * 64
    write(root / 'manifest.json', {'at_utc': '2026-11-27T06:21:25+00:00', 'app_commit': 'c' * 40, 'eval_commit': 'e' * 40,
                                   'model': 'gpt-6-luna', 'judge': 'gpt-6-luna', 'sha256': sha})
    write(root / 'main' / 'results' / 'qa-0.jsonl', lines(
        {'id': 'qa.a', 'role': 'qa', 'applies_faith': True, 'metrics': {}},   # 재시도 전 줄: 마지막 줄이 이긴다
        {'id': 'qa.a', 'role': 'qa', 'applies_faith': True, 'metrics': {'geval': 1.0, 'faithfulness': 0.5, 'answer_correct': 1}},
        {'id': 'qa.b', 'role': 'qa', 'applies_faith': False, 'product_failure': True, 'metrics': {'geval': 0.0}}))
    write(root / 'main' / 'results' / 'guard-0.jsonl', lines(
        {'id': 'guard.a', 'role': 'guard', 'metrics': {'geval': 0.5, 'correct': 1, 'caps_tp': 1, 'caps_fp': 1, 'caps_fn': 0}},
        {'id': 'guard.b', 'role': 'guard', 'generation_error': {'type': 'IntentFailure'}, 'metrics': {}}))
    write(root / 'main' / 'search.jsonl', lines({'id': 'qa.a', 'role': 'qa', 'score': 0.5}))
    p = []
    for rep in range(3):
        zero = rep == 0
        p.append({'id': 'pipeline.all-01', 'rep': rep, 'passed': not zero, 'contracts': {'pass': int(not zero)},
                  'metrics': {role: {'geval': 0.0 if zero and role == 'qa' else 1.0} for role in ROLES}})
        p.append({'id': 'pipeline.reject-01', 'rep': rep, 'execution_error': {'type': 'RuntimeError', 'http': 502}})   # 복구 전 실패
        p.append({'id': 'pipeline.reject-01', 'rep': rep, 'passed': True, 'contracts': {'pass': 1}, 'metrics': {'guard': {'geval': 1.0}}})
    write(root / 'main' / 'pipeline.jsonl', lines(*p))
    official = ((1 + 1) / 2 + (2 / 3) + 6) / 8 * 100   # guard = (1 + 1)/2 over 6 runs = 1, qa = 2/3, 나머지 6역할 1
    write(root / 'aggregate.json', {
        'counts': {'planned': [1, 4, 6], 'attempted': [1, 4, 6], 'scored': [1, 3, 6]},
        'pipeline': {'points': official, 'passed': 5, 'scored': 6, 'missing': []},
        'roles': {role: {'G': [None, 0], 'S': [None, 0], 'faith': [None, 0], 'diagnostics': {}, 'P': 1.0} for role in ROLES}
        | {'qa': {'G': [0.5, 2], 'S': [0.5, 1], 'faith': [0.5, 1], 'diagnostics': {'answer_correct': [1, 1]}, 'P': 2 / 3},
           'guard': {'G': [0.5, 1], 'S': [None, 0], 'faith': [None, 0], 'diagnostics': {'correct': [1, 1], 'f1': [2 / 3, 1]}, 'P': 1.0}},
        'cost': {'usd': 0.25, 'requests': 9},
    })
    return root


def test_import_reproduces_the_original_aggregate_and_keeps_each_status(v3):
    results, summary, run = v3_import.rebuild(v3)

    assert summary['counts'] == {'G': {'planned': 4, 'scored': 3}, 'N': {'planned': 0, 'scored': 0}, 'P': {'planned': 6, 'scored': 6}}
    assert 'S' not in set(results['mode']) and run['modes'] == ['G', 'P']
    assert summary['pipeline']['passed'] == 5
    statuses = results.set_index(['mode', 'case', 'metric'])['status']
    assert statuses[('G', 'qa.b', 'geval')] == 'product_failure'
    assert statuses[('G', 'qa.b', 'faithfulness')] == 'not_applicable'
    assert statuses[('G', 'guard.b', 'geval')] == 'unscored'
    assert set(results.loc[(results['case'] == 'pipeline.reject-01') & (results['status'] == 'not_applicable'), 'role']) == {'main'}
    failed = summary['pipeline']['scenarios'][0]['reps'][0]
    assert failed['observed'] == {'zeroRoles': ['qa'], 'contract': False, 'error': None, 'http': None}
    assert v3_import._observed({}) == {'zeroRoles': [], 'contract': False, 'error': 'missing', 'http': None}   # 실행되지 않은 반복은 계약 불일치가 아니다
    assert summary['pipeline']['scenarios'][0]['label'] == v3_import.SCENARIOS.get('pipeline.all-01', 'pipeline.all-01')
    assert run['id'] == 'writing-v3-20261127' and run['startedAt'] == '2026-11-27T06:21:25+00:00' and run['source'] == 'import'
    assert run['prompts']['qa'] == {'source': 'code', 'commit': 'c' * 40, 'files': {'app/story_qa/prompt.py': 'a' * 64}}
    assert run['costUsd'] == 0.25 and run['costEstimated'] is True


def test_import_refuses_frozen_material_that_changed_after_the_manifest(v3):
    (v3 / 'frozen' / 'pipeline.json').write_text('[]', encoding='utf8')

    with pytest.raises(ValueError, match='frozen/pipeline.json'):
        v3_import.rebuild(v3)


def test_import_refuses_when_the_recomputed_aggregate_differs_from_the_original(v3):
    aggregate = json.loads((v3 / 'aggregate.json').read_text(encoding='utf8'))
    aggregate['pipeline']['points'] += 0.01
    (v3 / 'aggregate.json').write_text(json.dumps(aggregate), encoding='utf8')

    with pytest.raises(ValueError, match='official'):
        v3_import.rebuild(v3)


def test_upload_writes_the_run_then_its_scores_then_the_summary(v3, monkeypatch):
    calls = []
    monkeypatch.setattr(v3_import.tracing, 'enabled', lambda: True)
    monkeypatch.setattr(v3_import.tracing, 'client', lambda: type('C', (), {'flush': lambda self: calls.append('flush')})())
    monkeypatch.setattr(v3_import.store, 'accepted', lambda client, run: calls.append(('accepted', run['id'])))
    monkeypatch.setattr(v3_import.store, 'scores', lambda client, results, at: calls.append(('scores', len(results))))
    monkeypatch.setattr(v3_import.store, 'finished', lambda client, run_id, status, summary=None: calls.append(('finished', status, summary['pipeline']['passed'])))

    assert v3_import.main([str(v3), '--upload']) == 0

    assert [c[0] if isinstance(c, tuple) else c for c in calls] == ['accepted', 'scores', 'finished', 'flush']
    assert calls[2] == ('finished', 'completed', 5)


def test_upload_needs_langfuse_keys(v3, monkeypatch):
    monkeypatch.setattr(v3_import.tracing, 'enabled', lambda: False)

    assert v3_import.main([str(v3), '--upload']) == 2


def test_import_refuses_a_nan_in_the_original_aggregate(v3):
    text = (v3 / 'aggregate.json').read_text(encoding='utf8')
    aggregate = json.loads(text)
    (v3 / 'aggregate.json').write_text(text.replace(json.dumps(aggregate['pipeline']['points']), 'NaN'), encoding='utf8')

    with pytest.raises(ValueError, match='official'):
        v3_import.rebuild(v3)
