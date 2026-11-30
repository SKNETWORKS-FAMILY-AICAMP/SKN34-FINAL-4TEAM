"""집필 v3 고정 자료(app/evaluation/writing/fixtures.py, #1029): 파일을 Langfuse 항목 크기 안의 조각으로 나눠 올리고 실행 때 그대로 합친다."""
import json
from types import SimpleNamespace

from app.evaluation.writing import fixtures


def test_large_files_split_into_parts_that_merge_back_unchanged():
    cards = {f'w{i}': {'cards': [{'id': n, 'text': '가' * 300} for n in range(40)]} for i in range(30)}
    episodes = [{'id': i, 'body': '나' * 1000} for i in range(500)]
    for value in (cards, episodes, '짧은 글', {'a': 1}):
        parts = fixtures.chunks(value, limit=20_000)
        assert all(len(json.dumps(p, ensure_ascii=False)) <= 40_000 for p in parts)
        assert fixtures.merge(parts) == value
    assert len(fixtures.chunks(cards, limit=20_000)) > 1


def test_items_carry_a_fixed_id_per_file_part_and_load_rebuilds_the_files():
    files = {'frozen/pipeline.json': [{'id': 'p1'}], 'hp/episodes/001.md': '1화 제목\n\n  본문 첫 줄\n'}
    items = fixtures.items(files)
    assert [i['id'] for i in items] == [i['id'] for i in fixtures.items(files)]
    client = SimpleNamespace(get_dataset=lambda name: SimpleNamespace(items=[SimpleNamespace(input=i['input']) for i in reversed(items)]))

    loaded = fixtures.load(client)

    assert loaded.json('frozen/pipeline.json') == [{'id': 'p1'}]
    assert loaded.episode(1) == ('1화 제목', '본문 첫 줄')
