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
    pages = [list(reversed(items))[:1], list(reversed(items))[1:]]

    def listed(dataset_name, page, limit, request_options):
        assert request_options['timeout_in_seconds'] >= 60   # 큰 자료라 SDK 기본 5초로 읽지 않는다
        return SimpleNamespace(data=[SimpleNamespace(input=i['input']) for i in pages[page - 1]], meta=SimpleNamespace(total_pages=len(pages)))
    client = SimpleNamespace(api=SimpleNamespace(dataset_items=SimpleNamespace(list=listed)))

    loaded = fixtures.load(client)

    assert loaded.json('frozen/pipeline.json') == [{'id': 'p1'}]
    assert loaded.episode(1) == ('1화 제목', '본문 첫 줄')


def test_parts_left_over_from_a_bigger_earlier_upload_are_ignored():
    big =[{'id': n, 'text': '가' * 200} for n in range(10)]
    parts_before = fixtures.chunks(big, limit=900)
    assert len(parts_before) > 1
    stale = [{'input': {'key': 'novelbrain/qa.json', 'part': n, 'parts': len(parts_before), 'data': d}} for n, d in enumerate(parts_before)]
    fresh = [{'input': {'key': 'novelbrain/qa.json', 'part': 0, 'parts': 1, 'data': [{'id': 'new'}]}}]   # 다시 올리면 조각 0만 덮어쓴다

    def listed(dataset_name, page, limit, request_options):
        return SimpleNamespace(data=[SimpleNamespace(input=i['input']) for i in fresh + stale[1:]], meta=SimpleNamespace(total_pages=1))
    client = SimpleNamespace(api=SimpleNamespace(dataset_items=SimpleNamespace(list=listed)))

    assert fixtures.load(client).json('novelbrain/qa.json') == [{'id': 'new'}]
    assert {i['input']['parts'] for i in fixtures.items({'a.json': [1]})} == {1}
