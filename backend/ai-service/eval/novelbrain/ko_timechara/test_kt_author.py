"""작가용 검색 평가의 순수 규칙. 외부 모델·데이터는 쓰지 않는다."""

import json

import pytest

import kt_author as author


def test_pick_events_uses_pairs_and_spreads_across_episodes():
    events = [{'id': f'e{n}', 'episode': ep} for n, ep in enumerate([1, 1, 1, 2, 2, 3, 3])]
    selected = author.pick_events(events, {'e0', 'e1', 'e2', 'e3', 'e4', 'e5'}, 'w', count=4)
    assert len(selected) == 4
    assert {e['episode'] for e in selected} == {1, 2, 3}
    assert all(e['id'] != 'e6' for e in selected)
    assert selected == author.pick_events(events, {'e0', 'e1', 'e2', 'e3', 'e4', 'e5'}, 'w', count=4)


def test_validate_reuses_question_rules_and_checks_gold():
    text = '어느 날 문지기가 오래된 비밀의 문을 열었다.'
    question = '문지기가 비밀의 문을 연 뒤에는 어떤 일이 일어났나요?'
    assert author.validate(question, '왕의 귀환', text, text, set()) is None
    assert author.validate(question, '왕의 귀환', '원문에 없는 문장입니다.', text, set()) == 'bad_evidence'
    assert author.validate('왕의 귀환은 누가 어떻게 이루었나요?', '왕의 귀환', text, text, set()) == 'answer_in_question'
    assert author.validate('12화에서 문지기가 한 일은 무엇인가요?', '왕의 귀환', text, text, set()) == 'episode_number'
    assert author.validate('3번째 회차에서 무슨 일이 생겼나요?', '왕의 귀환', text, text, set()) == 'episode_number'
    assert author.validate('너는 비밀의 문을 연 뒤 무슨 일을 했니?', '왕의 귀환', text, text, set()) == 'character_address'
    assert author.validate(question, '왕의 귀환', text, text, {question}) == 'duplicate'
    assert author.validate('짧다?', '왕의 귀환', text, text, set()) == 'bad_length'


def test_hits_and_rank_use_text_actually_passed():
    items = [{'ref': 'manuscript:1', 'text': '겹치지 않는 짧은 발췌'},
             {'ref': 'card:target', 'text': '사건 카드'},
             {'ref': 'manuscript:2', 'text': '어느 날 문지기가 오래된 비밀의 문을 열었다.'}]
    row = {'gold_card': 'card:target', 'evidence': '어느 날 문지기가 오래된 비밀의 문을 열었다.'}
    assert author.ranks(items, row) == {'combined': 2, 'card': 2, 'manuscript': 3}
    assert author.ranks(items[:1], row) == {'combined': None, 'card': None, 'manuscript': None}
    assert author.ranks([{'ref': 'card:other', 'text': row['evidence']}], row)['combined'] is None
    assert author.ranks(items, {**row, 'gold_card': None})['combined'] == 3


def test_sample_per_work_is_seeded_and_counts_only_available():
    rows = [{'id': f'{work}-{n}', 'work': work} for work, count in [('a', 5), ('b', 2)] for n in range(count)]
    sample = author.sample_rows(rows, 3)
    assert len(sample) == 5
    assert sum(r['work'] == 'a' for r in sample) == 3
    assert sample == author.sample_rows(rows, 3)


def test_aggregate_separates_failures_and_paired_results():
    records = [
        {'id': '1', 'config': 'author', 'ranks': {'combined': 2, 'card': 2, 'manuscript': None}},
        {'id': '2', 'config': 'author', 'ranks': {'combined': None, 'card': None, 'manuscript': None}},
        {'id': '1', 'config': 'vector', 'ranks': {'combined': None, 'card': None, 'manuscript': None}},
        {'id': '2', 'config': 'vector', 'ranks': {'combined': 4, 'card': None, 'manuscript': 4}},
    ]
    out = author.aggregate_retrieval(records)
    assert out['configs']['author']['combined']['recall'] == 0.5
    assert out['configs']['author']['combined']['mrr'] == 0.25
    assert out['configs']['vector']['manuscript']['mrr'] == 0.125
    assert out['paired']['author|vector']['up'] == 1
    assert out['paired']['author|vector']['down'] == 1

    answers = [{'config': 'author', 'correct': 1, 'abstain': False, 'faithfulness': 0.5, 'context_precision': 1.0},
               {'config': 'author', 'correct': 0, 'abstain': True, 'faithfulness': None, 'context_precision': None},
               {'config': 'author', 'correct': None, 'abstain': None, 'faithfulness': None, 'context_precision': None}]
    result = author.aggregate_answers(answers)['author']
    assert result['accuracy']['n'] == 2 and result['accuracy']['mean'] == 0.5
    assert result['accuracy']['failed'] == 1
    assert result['abstain']['mean'] == 0.5
    assert result['faithfulness']['n'] == 1 and result['faithfulness']['mean'] == 0.5


def test_sign_test_can_compare_ranks_when_both_systems_hit():
    records = [{'id': '1', 'config': config, 'ranks': {'combined': rank, 'card': None, 'manuscript': None}}
               for config, rank in [('author', 1), ('vector', 4)]]
    result = author.aggregate_retrieval(records)
    assert result['paired']['author|vector']['up'] == 0
    assert result['paired_mrr']['author|vector']['up'] == 1
    assert result['paired_mrr']['author|vector']['difference']['mean'] == 0.75


def test_contexts_use_recall_and_actual_excerpt_windows(monkeypatch):
    from app.novelbrain.models import Card
    from app.novelbrain.service import recall
    from app.simulation.service import _visible
    from timechara import snapshot

    cards = [Card(id='hero', cardType='character', title='문지기', text='문의 수호자'),
             Card(id='event', cardType='event', title='문이 열림', text='문지기가 문을 열었다.'),
             Card(id='future', cardType='event', title='미래', text='아직 안 나왔다.', revealFromEpisode=3)]
    world = {'series': 'w', 'cards': cards, 'relations': [], 'when': {}}
    chunks = [{'id': 'a', 'episode': 2, 'text': '문지기가 오래된 비밀의 문을 열었다.'}]
    monkeypatch.setattr(author, 'knn', lambda matrix, query, k: [0])
    data = {'world': world, 'chunks': chunks, 'vectors': None, 'last': 2}
    contexts = author.contexts_for_author('문지기가 연 문은?', data, None)
    manuscript = author.excerpts_for('문지기가 연 문은?', data, None)
    expected = recall(_visible(snapshot(world, 2), 2), None, 2, '문지기가 연 문은?', stage=2, manuscript=manuscript).items
    assert contexts['author'] == [{'ref': item.ref, 'text': item.text} for item in expected]
    assert contexts['vector'][0]['text'] == manuscript[0].quote
    assert all(item['ref'] != 'card:future' for values in contexts.values() for item in values)


def test_gold_event_card_is_matched_by_same_episode_and_quote():
    from app.novelbrain.models import Card
    quote = '문지기는 오래된 문 앞에서 황금 열쇠를 찾았다.'
    knowledge = [{'events': [{'id': 'g', 'episode': 2, 'summary': '열쇠 발견', 'evidence': quote, 'participants': [], 'witnesses': []}]}]
    card = Card(id='v2', cardType='event', title='열쇠', text='열쇠를 찾았다.')
    world = {'cards': [card], 'events': {'v2': {'episode': 2, 'title': '열쇠', 'quote': quote, 'experienced': {}, 'heard': {}}}}
    assert author.gold_cards(knowledge, world) == {'g': 'card:v2'}
    world['events']['v2']['episode'] = 3
    assert author.gold_cards(knowledge, world) == {}


def test_answer_calls_one_judge_and_counts_abstention():
    class Fake:
        def __init__(self, result):
            self.result, self.calls = result, 0

        def ask(self, *args, **kwargs):
            self.calls += 1
            return self.result

    gen = Fake('모르겠습니다.')
    judge = Fake(author.Grade(correct=True, abstain=True))
    row = {'id': 'w-e', 'work': 'w', 'question': '누가 문을 열었나요?', 'answer': '문지기'}
    result = author.answer_one(row, 'vector', [{'text': '문맥', 'ref': 'card:e'}], gen, judge)
    assert gen.calls == judge.calls == 1
    assert result['correct'] == 0 and result['abstain'] is True


def test_failed_response_is_not_counted_as_wrong():
    class Failed:
        def ask(self, *args, **kwargs):
            raise RuntimeError('내용이 들어갈 수 있는 메시지')

    row = {'id': 'w-e', 'work': 'w', 'question': '누가 문을 열었나요?', 'answer': '문지기'}
    result = author.answer_one(row, 'vector', [], Failed(), Failed())
    assert result['correct'] is None and result['abstain'] is None
    assert result['error'] == 'generation:RuntimeError'


def test_cost_summary_discloses_missing_usage_and_sol_assumption():
    charged = [{'in': 1000, 'out': 100, 'usd': 0.002, 'model': 'gpt-6.1-terra@low', 'failed': False}]
    judge = [{'in': 1000, 'out': 100, 'model': 'gpt-6.2-sol', 'failed': False},
             {'in': None, 'out': None, 'model': 'gpt-6.2-sol', 'status': 500}]
    summary = author.cost_summary(charged, attempts=2)
    assert summary['attempts'] == 2 and summary['missing_usage'] == 1
    assert summary['usd_estimate'] == 0.002
    sol = author.cost_summary(judge, attempts=2, rate=(5.0, 25.0))
    assert sol['missing_usage'] == 1
    assert abs(sol['usd_estimate'] - 0.0075) < 1e-10


def test_existing_passage_cache_is_only_reused_for_matching_text(tmp_path):
    path = tmp_path / 'vectors.npy'
    path.write_bytes(b'cached')
    assert not author.passage_cache_matches(path, ['본문'])
    digest = author.passage_fingerprint(['본문'])
    path.with_name(path.name + '.sha256').write_text(digest)
    assert author.passage_cache_matches(path, ['본문'])
    assert not author.passage_cache_matches(path, ['다른 본문'])


def test_smoke_timing_cache_is_specific_to_questions_and_context():
    rows = [{'id': 'a', 'work': 'w', 'question': 'q', 'answer': 'a'}]
    contexts = {'a': {'vector': [{'ref': 'm', 'text': 'one'}]}}
    old = author.answer_fingerprint(rows, contexts)
    assert old == author.answer_fingerprint(rows, contexts)
    contexts['a']['vector'][0]['text'] = 'two'
    assert old != author.answer_fingerprint(rows, contexts)


def test_build_rejects_other_models_and_excess_budget_before_call(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('모델 호출에 도달하면 안 된다')

    monkeypatch.setattr(author, 'make_gen_llm', forbidden)
    with pytest.raises(SystemExit):
        author.build('gpt-6-luna', 3)
    with pytest.raises(SystemExit):
        author.build('gpt-6.1-terra', 3.01)


def test_generation_payload_contains_only_requested_event_fields():
    event = {'summary': '요약', 'evidence': '근거', 'episode': 1,
             'participants': [{'name': '인물', 'evidence': '추가 원문'}], 'other': '다른 정보'}
    assert author.generation_payload(event) == {'summary': '요약', 'evidence': '근거', 'episode': 1, 'participants': ['인물']}


def test_report_includes_cost_of_discarded_run(tmp_path, monkeypatch):
    monkeypatch.setattr(author, 'AUTHOR', tmp_path)
    monkeypatch.setattr(author, 'RESULTS', tmp_path / 'results')
    (tmp_path / 'build.json').write_text(json.dumps({'passed': 0}))
    (tmp_path / 'retrieval.json').write_text(json.dumps({'records': [], 'missing_gold_cards': 0}))
    (tmp_path / 'answers.json').write_text(json.dumps({'records': []}))
    old = tmp_path / 'invalid-input-run'
    old.mkdir()
    (old / 'build.json').write_text(json.dumps({'generated': 1, 'passed': 1}))
    (old / 'calls-build.jsonl').write_text('{}\n')
    (old / 'cost-build.jsonl').write_text(json.dumps({'in': 1, 'out': 1, 'usd': 0.001}) + '\n')
    (old / 'answer-cache').mkdir()
    (old / 'answer-cache' / 'x.json').write_text(json.dumps({'ragas_errors': {'faithfulness': 'InstructorRetryException'}}))
    author.report()
    result = json.loads((tmp_path / 'results' / 'ko-timechara-author.json').read_text())
    assert result['discarded_run']['generated'] == 1
    assert result['discarded_run']['metric_errors'] == {'InstructorRetryException': 1}
    assert result['cost']['by_stage']['discarded_build']['attempts'] == 1
    assert result['cost']['total_usd_estimate'] == 0.001
    (author.RESULTS / 'ko-timechara-author.json').write_text(json.dumps({**result, 'round2': {'dataset': {'passed': 1}}}))
    author.report()
    result = json.loads((author.RESULTS / 'ko-timechara-author.json').read_text())
    assert result['round2'] == {'dataset': {'passed': 1}}
    (tmp_path / 'build.json').write_text(json.dumps({'passed': 1}))
    with pytest.raises(SystemExit, match='2차'):
        author.report()


def test_answer_rerun_reuses_scored_results(tmp_path, monkeypatch):
    from types import SimpleNamespace

    class Fake:
        def __init__(self, value):
            self.value, self.calls = value, 0
            self.ledger = SimpleNamespace(path=None)

        def ask(self, *args, **kwargs):
            self.calls += 1
            return self.value

    gen, judge = Fake('문지기다.'), Fake(author.Grade(correct=True, abstain=False))
    ragas_calls = []

    async def ragas(*args):
        ragas_calls.append(1)
        return {'faithfulness': 1.0, 'context_precision': 1.0}, {}

    monkeypatch.setattr(author, 'AUTHOR', tmp_path)
    monkeypatch.setattr(author, 'isolated_gen', lambda *args: gen)
    monkeypatch.setattr(author, 'make_judge_llm', lambda *args: judge)
    monkeypatch.setattr(author, 'ragas_scores', ragas)
    monkeypatch.setattr(author.logging, 'disable', lambda *args: None)
    row = {'id': 'w-1', 'work': 'w', 'question': '누가 문을 열었나요?', 'answer': '문지기'}
    contexts = {config: [{'ref': 'card:e', 'text': '문지기가 문을 열었다.'}] for config in author.ANSWER_CONFIGS}
    (tmp_path / 'questions.json').write_text(json.dumps([row]))
    (tmp_path / 'retrieval.json').write_text(json.dumps({'contexts': {'w-1': contexts}}))
    author.answer(2)
    assert gen.calls == judge.calls == len(ragas_calls) == 4
    author.answer(2)
    assert gen.calls == judge.calls == len(ragas_calls) == 4


def test_second_round_selection_is_seeded_and_only_eligible():
    rows = [{'id': f'w-{i}', 'work': 'w'} for i in range(9)]
    picked = author.pick_noname(rows, 'w', 6)
    assert len(picked) == 6 and picked == author.pick_noname(rows, 'w', 6)
    events = [{'id': 'a', 'episode': 1, 'participants': [{'name': 'A'}]},
              {'id': 'b', 'episode': 2, 'participants': [{'name': 'A'}]},
              {'id': 'c', 'episode': 1, 'participants': [{'name': 'A'}]},
              {'id': 'd', 'episode': 3, 'participants': [{'name': 'B'}]}]
    pairs = author.pick_multi(events, 'w', 6)
    assert {tuple(e['id'] for e in pair) for pair in pairs} == {('a', 'b'), ('b', 'c')}
    assert pairs == author.pick_multi(events, 'w', 6)
    from app.novelbrain.models import Card
    cards = [Card(id='a', cardType='character', title='A', text='body'),
             Card(id='b', cardType='location', title='B', text='body'),
             Card(id='c', cardType='event', title='C', text='')]
    assert [c.id for c in author.pick_settings(cards, 'w', 6)] == ['b']


def test_noname_validation_catches_titles_aliases_and_participants():
    assert author.contains_name('The Captain walked home', ['captain'])
    assert author.contains_name('달빛숲에서 무슨 일이 일어났나?', ['달빛숲'])
    assert not author.contains_name('그 인물은 어떻게 행동했나요?', ['달빛숲', '철수'])


def test_multi_ranks_require_both_evidence_items_and_setting_card_children():
    items = [{'ref': 'card:first', 'text': 'a'}, {'ref': 'card:place#ep01', 'text': 'b'},
             {'ref': 'manuscript:one', 'text': '오래된 문지기가 황금 열쇠를 발견했다.'}]
    gold = [{'gold_card': 'card:first', 'evidence': '다른 문장입니다.'},
            {'gold_card': None, 'evidence': '오래된 문지기가 황금 열쇠를 발견했다.'}]
    both, any_ = author.multi_ranks(items, gold, 3)
    assert both['combined'] == 3 and any_['combined'] == 1
    assert both['card'] is None and both['manuscript'] is None
    assert author.multi_ranks(items, gold, 2)[0]['combined'] is None
    assert author.setting_rank(items, 'card:place', 3)['combined'] == 2
    assert author.setting_rank(items, 'card:plac', 3)['combined'] is None


def test_seven_config_fusion_and_k_aggregate():
    variants = author.assemble_rankings(['card:a', 'card:c'], ['manuscript:b'], ['card:c', 'card:a'])
    assert len(variants) == 7
    assert variants['ppr_bm25'] == author.fuse([['card:a', 'card:c'], ['card:c', 'card:a']])
    assert variants['ppr_vector'] == author.fuse([['card:a', 'card:c'], ['manuscript:b']])
    records = [{'id': '1', 'config': c, 'ranks': {'combined': rank, 'card': None, 'manuscript': None}}
               for c, rank in [('author', 5), ('vector_bm25', 3)]]
    at4 = author.aggregate_at_k(records, 4)
    at8 = author.aggregate_at_k(records, 8)
    assert at4['configs']['author']['combined']['recall'] == 0
    assert at8['configs']['author']['combined']['recall'] == 1
    assert at4['paired']['author|vector_bm25']['down'] == 1


def test_answer_sign_test_uses_only_successful_paired_grades():
    records = [{'id': '1', 'config': 'author', 'correct': 1},
               {'id': '1', 'config': 'vector_bm25', 'correct': 0},
               {'id': '2', 'config': 'author', 'correct': None},
               {'id': '2', 'config': 'vector_bm25', 'correct': 1}]
    result = author.answer_pair(records)
    assert result['n'] == 1 and result['up'] == 1 and result['down'] == 0


def test_old_world_matches_cards_by_text_when_quotes_are_unavailable():
    from app.novelbrain.models import Card, Relation
    knowledge = [{'events': [{'id': 'g', 'episode': 1, 'summary': '문지기가 황금 열쇠를 찾았다',
                              'evidence': '문지기가 황금 열쇠를 찾았다',
                              'participants': [{'name': '문지기'}], 'witnesses': []}]}]
    world = {'cards': [Card(id='c', cardType='character', title='문지기', text='수호자'),
                       Card(id='e', cardType='event', title='열쇠', text='문지기가 황금 열쇠를 찾았다', revealFromEpisode=1)],
             'relations': [Relation(id='r', source='c', target='e', label='참여')], 'when': {'r': 1}}
    assert author.gold_cards_for_world(knowledge, world, 'old') == {'g': 'card:e'}


def test_second_round_contexts_check_service_for_all_k(monkeypatch):
    from app.novelbrain.models import Card
    cards = [Card(id='a', cardType='event', title='열쇠', text='문지기가 열쇠를 찾았다.')]
    world = {'series': 'w', 'cards': cards, 'relations': [], 'when': {}}
    chunks = [{'id': 'a', 'episode': 1, 'text': '문지기가 오래된 열쇠를 찾았다.'}]
    monkeypatch.setattr(author, 'knn', lambda matrix, query, k: [0])
    contexts = author.contexts_second('문지기가 찾은 것은 무엇인가요?',
                                      {'world': world, 'chunks': chunks, 'vectors': None, 'last': 1}, None)
    assert set(contexts) == {'vector', 'bm25', 'vector_bm25', 'author', 'ppr', 'ppr_bm25', 'ppr_vector'}
    assert contexts['author'] and contexts['vector']
    recall = author.recall
    def wrong_recall(*args, **kwargs):
        result = recall(*args, **kwargs)
        if kwargs.get('stage') == 2:
            result.items = []
        return result
    monkeypatch.setattr(author, 'recall', wrong_recall)
    with pytest.raises(AssertionError, match='서비스 recall'):
        author.contexts_second('문지기가 찾은 것은 무엇인가요?',
                               {'world': world, 'chunks': chunks, 'vectors': None, 'last': 1}, None)


def test_ppr_pair_comparisons_use_the_same_questions_and_k():
    records = [{'id': '1', 'config': c, 'ranks': {'combined': r, 'card': None, 'manuscript': None}}
               for c, r in [('ppr_bm25', 4), ('bm25', 5), ('ppr_vector', 9), ('vector', 2)]]
    result = author.ppr_comparisons(records, 4)
    assert result['ppr_bm25|bm25']['up'] == 1
    assert result['ppr_vector|vector']['down'] == 1
    assert result['ppr_vector|vector']['difference']['mean'] == -1


def test_second_round_preserves_first_round_embedding_batch(monkeypatch, tmp_path):
    calls = []
    def fake(path, questions, kind):
        calls.append((path.name, questions, kind))
        return questions
    monkeypatch.setattr(author, 'AUTHOR', tmp_path)
    monkeypatch.setattr(author, 'cached_embeddings', fake)
    vectors = author.query_vectors_second([{'question': 'old1'}, {'question': 'old2'}], [{'question': 'new'}])
    assert vectors == ['old1', 'old2', 'new']
    assert [call[1] for call in calls] == [['old1', 'old2'], ['new']]


def test_old_world_requires_round_two(monkeypatch):
    import sys
    monkeypatch.setattr(sys, 'argv', ['kt_author.py', 'retrieval', '--world=old'])
    monkeypatch.setattr(author, 'retrieval', lambda: pytest.fail('요청한 old 세계관을 무시해서는 안 된다'))
    monkeypatch.setenv('LANGFUSE_PUBLIC_KEY', 'test')
    monkeypatch.setenv('LANGFUSE_SECRET_KEY', 'test')
    monkeypatch.setenv('RAGAS_DO_NOT_TRACK', 'true')
    with pytest.raises(SystemExit):
        author.main()


def test_paired_difference_intervals_resample_signed_pairs():
    answers = [{'id': str(i), 'config': config, 'correct': int(i == 0 and config == 'author')}
               for i in range(20) for config in ('author', 'vector_bm25')]
    paired = author.answer_pair(answers)
    assert paired['p'] == 1 and paired['difference']['ci'][0] == 0
    records = [{'id': str(i), 'config': config, 'ranks': {'combined': 1 if i == 0 and config in ('author', 'ppr_bm25') else None,
                                                           'card': None, 'manuscript': None}}
               for i in range(20) for config in ('author', 'vector_bm25', 'ppr_bm25', 'bm25')]
    assert author.aggregate_at_k(records, 4)['paired']['author|vector_bm25']['difference']['ci'][0] == 0
    assert author.ppr_comparisons(records, 4)['ppr_bm25|bm25']['difference']['ci'][0] == 0
