"""v3 고정 자료 업로드(v3_seed): 합성 폴더로 모으는 파일 목록과 업로드 호출을 확인한다. 호출 없음."""
import json

import pytest

import v3_seed
from app.evaluation.writing import fixtures


@pytest.fixture
def folders(tmp_path):
    v3, hp, data = tmp_path / 'v3-20261127', tmp_path / 'hp', tmp_path / 'v2'
    for name in ('generation', 'search', 'pipeline', 'relations'):
        (v3 / 'frozen').mkdir(parents=True, exist_ok=True)
        (v3 / 'frozen' / f'{name}.json').write_text(json.dumps({'k': name}), encoding='utf8')
    (v3 / 'platform-cards.json').write_text('{"w1": {"cards": []}}', encoding='utf8')
    (v3 / 'main').mkdir()
    (v3 / 'main' / 'questions-frozen.json').write_text('[{"id": "q1", "question": "질문"}]', encoding='utf8')
    (tmp_path / 'verification.json').write_text(json.dumps({'new_search_s': {'shared_index_read_only': {'timechara_basis_by_id': {'TC-1': 7}}}}), encoding='utf8')
    (hp / 'episodes').mkdir(parents=True)
    (hp / 'world.json').write_text('{"cards": []}', encoding='utf8')
    (hp / 'episodes' / '001.md').write_text('1화\n본문', encoding='utf8')
    for key in ('c01', 'c05'):
        (data / 'chara-sources' / key).mkdir(parents=True)
        (data / 'chara-sources' / key / 'work.json').write_text('{"episodes": []}', encoding='utf8')
    (data / 'datasets').mkdir()
    (data / 'datasets' / 'research-public-worlds.json').write_text('[]', encoding='utf8')
    return v3, hp, data


def test_collect_gathers_every_file_the_runner_reads(folders):
    files = v3_seed.collect(*folders)

    assert set(files) == {'frozen/generation.json', 'frozen/search.json', 'frozen/pipeline.json', 'frozen/relations.json', 'platform-cards.json',
                          'main/questions-frozen.json', 'timechara-basis.json', 'hp/world.json', 'hp/episodes/001.md',
                          'chara-sources/c01/work.json', 'chara-sources/c05/work.json', 'datasets/research-public-worlds.json'}
    assert files['timechara-basis.json'] == {'TC-1': 7} and files['hp/episodes/001.md'] == '1화\n본문'


def test_upload_creates_the_dataset_and_one_item_per_part(folders, monkeypatch):
    sent = []
    client = type('C', (), {'create_dataset': lambda self, **kw: sent.append(('dataset', kw['name'])),
                            'create_dataset_item': lambda self, **kw: sent.append(('item', kw['dataset_name'], kw['id'])),
                            'flush': lambda self: sent.append('flush')})()
    monkeypatch.setattr(v3_seed.tracing, 'enabled', lambda: True)
    monkeypatch.setattr(v3_seed.tracing, 'client', lambda: client)

    assert v3_seed.main(['--v3', str(folders[0]), '--hp', str(folders[1]), '--data', str(folders[2]), '--upload']) == 0

    assert sent[0] == ('dataset', fixtures.DATASET) and sent[-1] == 'flush'
    assert len([s for s in sent if s[0] == 'item']) == len(fixtures.items(v3_seed.collect(*folders)))


def test_upload_needs_langfuse_keys(folders, monkeypatch):
    monkeypatch.setattr(v3_seed.tracing, 'enabled', lambda: False)
    assert v3_seed.main(['--v3', str(folders[0]), '--hp', str(folders[1]), '--data', str(folders[2]), '--upload']) == 2
