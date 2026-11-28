"""검색 교체와 비교 집계는 모델을 호출하지 않고 검증한다."""

import pytest

import pipe_swap as swap
from app.novelbrain import service as nb
from app.novelbrain.models import Card, Relation, WorldSnapshot
from app.story_qa.models import Excerpt
from run import filtered, fuse


@pytest.fixture
def world():
    return WorldSnapshot(worldId='w', episode=2, cards=[
        Card(id='a', cardType='character', title='갑', text='갑의 이야기', soul='갑은 조용하다', episodes={1: '갑의 기억', 3: '미래 기억'}),
        Card(id='b', cardType='event', title='사건', text='갑이 사건을 보았다'),
        Card(id='c', cardType='event', title='비밀', text='갑은 비밀을 모른다'),
        Card(id='d', cardType='character', title='을', text='을의 이야기', soul='을의 비밀'),
    ], relations=[Relation(id='r', source='a', target='b', label='참여')])


def test_character_recall_matches_link_bm25_and_applies_filter_before_k(world):
    query = '갑 사건 기억 비밀'
    docs = nb._documents(world.cards)
    refs = [ref for ref, _ in nb.bm25_rank(query, [(ref, f'{title} {text}') for ref, (title, text) in docs.items()])]
    expected = filtered(fuse([refs]), {}, world, 'a', 2)
    got = swap.proposed(world, 'a', 2, query, stage=3, k=3,
                        manuscript=[Excerpt(id='m', episode=1, quote='갑 사건')])
    assert [i.ref for i in got.items] == expected[:3]
    assert all(i.source == 'bm25' and i.text == docs[i.ref][1] for i in got.items)
    assert [i.rank for i in got.items] == list(range(1, len(got.items) + 1))
    assert not any(i.ref.startswith(('manuscript:', 'relation:')) for i in got.items)


def test_character_recall_matches_kt_context_link_bm25(world):
    import numpy as np
    from kt_context import contexts_for

    query = '갑 사건 기억 비밀'
    data = {'world': {'series': 'w', 'cards': world.cards, 'relations': world.relations, 'when': {'r': 1}, 'character_id': {'갑': 'a'}},
            'chunks': [], 'vectors': np.empty((0, 1))}
    reference = contexts_for({'id': '1', 'character': '갑', 'cutoff': 2, 'question': query}, data, [], np.array([1.0]))['link_bm25']['items']
    actual = swap.proposed(world, 'a', 2, query, stage=3, k=6).items
    assert [{'ref': i.ref, 'text': i.text} for i in actual] == reference


def test_narrator_recall_matches_vector_bm25_with_and_without_excerpts(world):
    query = '갑 사건'
    docs = nb._documents(world.cards)
    bm25 = [ref for ref, _ in nb.bm25_rank(query, [(ref, f'{title} {text}') for ref, (title, text) in docs.items()])]
    excerpt = Excerpt(id='m', episode=1, quote='발췌')
    for excerpts in ([excerpt], []):
        got = swap.proposed(world, None, 2, query, stage=2, manuscript=excerpts, k=20)
        assert [i.ref for i in got.items] == fuse([[f'manuscript:{e.id}' for e in excerpts], bm25])[:20]
        assert not any(i.ref.startswith('relation:') for i in got.items)
        assert got.stage == 2
    assert swap.proposed(world, None, 2, query, stage=2, manuscript=[excerpt]).items[0].text == '발췌'


def test_service_mode_returns_the_unmodified_service_result(world, monkeypatch):
    expected = nb.recall(world, 'a', 2, '갑 사건', stage=3)
    monkeypatch.setattr(nb, 'recall', nb.recall)
    swap.install('service')
    assert nb.recall(world, 'a', 2, '갑 사건', stage=3) == expected


def test_input_hash_and_paired_summary_use_full_input_not_just_length():
    assert swap.input_hash({'x': '가'}) != swap.input_hash({'x': '나'})
    assert swap.input_hash({'x': '가'}) == swap.input_hash({'x': '가'})
    base = [{'id': '1', 'inputHash': 'a', 'recallRefs': ['card:a', 'relation:r'], 'grade': {'voice': 2, 'intent': 1, 'leaked': []}},
            {'id': '2', 'inputHash': 'b', 'recallRefs': [], 'grade': {'voice': 3, 'intent': 2, 'leaked': ['x']}}]
    candidate = [{'id': '1', 'inputHash': 'b', 'recallRefs': ['card:a'], 'grade': {'voice': 4, 'intent': 1, 'leaked': ['x']}},
                 {'id': '2', 'inputHash': 'b', 'recallRefs': [], 'grade': {'voice': 3, 'intent': 1, 'leaked': []}}]
    got = swap.compare('1', base, candidate)
    assert got['changed'] == 1 and got['jaccard'] == pytest.approx(0.75)
    assert got['all']['voice']['meanDiff'] == 1 and got['changedOnly']['voice']['meanDiff'] == 2
    assert got['all']['voice']['baseMean'] == 2.5 and got['all']['voice']['candidateMean'] == 3.5
    assert got['all']['leak']['meanDiff'] == 0 and got['changedOnly']['leak']['meanDiff'] == 1
    assert got['all']['voice']['ci'] is not None and got['all']['voice']['p'] == 1


def test_reuse_requires_identical_input_and_a_successful_graded_record():
    base = {'id': '1', 'inputHash': 'same', 'generated': '응답', 'grade': {'voice': 4}, 'error': None, 'skipped': None,
            'usage': [{'name': 'act', 'inputTokens': 42, 'ms': 10}]}
    result = swap.reused(base, {'inputHash': 'same', 'recallRefs': [], 'recallKinds': {}}, 'service')
    assert result['generated'] == '응답' and result['grade'] == {'voice': 4} and result['usage'] == []
    assert result['inputTokens'] == 42 and result['reusedFrom'] == 'service'
    assert swap.reused(base, {'inputHash': 'different'}, 'service') is None
    assert swap.reused({**base, 'grade': None}, {'inputHash': 'same'}, 'service') is None


def test_parser_adds_comparison_options_without_changing_the_default():
    import pipe_cli as pc
    parser = pc.parser()
    assert parser.parse_args(['run']).recall == 'service'
    parsed = parser.parse_args(['run', '--recall', 'proposed', '--reuse-tag', 'base', '--all-hand'])
    assert (parsed.recall, parsed.reuse_tag, parsed.all_hand) == ('proposed', 'base', True)
    assert parser.parse_args(['report-swap']).handler == pc.cmd_report_swap


def test_condition_reports_skips_types_tokens_and_missing_items():
    records = [
        {'id': 'a', 'inputHash': '1', 'recallKinds': {'event': 2, 'character_doc': 1}, 'inputTokens': 100,
         'usage': [{'name': 'act', 'inputTokens': 100, 'outputTokens': 20, 'ms': 20, 'failed': False}], 'grade': {'voice': 3, 'intent': 2, 'leaked': []},
         'workKind': 'modern', 'error': None, 'skipped': None},
        {'id': 'b', 'skipped': 'docs_missing', 'grade': None, 'usage': [], 'error': None},
        {'id': 'c', 'inputHash': '2', 'recallKinds': {'event': 1}, 'skipped': 'leak', 'grade': None, 'usage': [], 'error': None},
    ]
    got = swap.condition('1', records, expected=4)
    assert (got['expected'], got['recorded'], got['missing'], got['runnable']) == (4, 3, 1, 2)
    assert got['skippedBy'] == {'docs_missing': 1, 'leak': 1}
    assert got['recallKinds'] == {'event': 3, 'character_doc': 1} and got['meanInputTokens'] == 100
    assert got['generationCalls'] == 1 and got['generationP50Ms'] == 20


def test_noise_changed_subset_uses_the_search_comparison_subset():
    def row(i, value):
        return {'id': i, 'inputHash': i, 'recallRefs': [], 'grade': {'voice': value, 'intent': value, 'leaked': []}}
    base = [row('a', 1), row('b', 3)]
    noise = [row('a', 3), row('b', 2)]
    got = swap.compare('1', base, noise, changed_subset={'a'})
    assert got['changed'] == 0 and got['all']['voice']['meanDiff'] == 0.5
    assert got['changedOnly']['voice']['meanDiff'] == 2
    restricted = swap.compare('1', base, noise, changed_subset={'a'}, paired_subset={'a'})
    assert restricted['all']['voice']['n'] == 1 and restricted['all']['voice']['meanDiff'] == 2


def test_cost_summary_counts_judge_attempts_and_uses_named_model_rates():
    rows = [{'kind': 'act', 'model': 'gpt-6.1-terra', 'in': 1_000_000, 'out': 0, 'failed': False},
            {'kind': 'judge', 'model': 'gpt-6.2-sol', 'in': 0, 'out': 1_000_000, 'failed': False}]
    got = swap.cost_summary(rows, [{'kind': 'judge'}, {'kind': 'judge'}])
    assert got['calls'] == {'act': 1, 'judge': 2}
    assert got['pricedCalls'] == 2 and got['estimatedUsd'] == 25.5
    assert got['missingUsageCalls'] == 1
    got = swap.cost_summary(rows, [{'kind': 'judge'}, {'kind': 'judge'}], [{'name': 'act', 'inputTokens': None}])
    assert got['estimatedInputCalls'] == 1 and got['missingUsageCalls'] == 2
