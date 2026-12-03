"""집필 v3 G 실행(app/evaluation/writing/generation.py, #1029): 모델 호출은 대역으로 두고 결과 줄 규칙과 고정 근거 조립을 본다."""
import pytest

from app.evaluation.writing import generation, judge
from app.evaluation.writing.fixtures import Fixtures
from app.evaluation.writing.results import frame


class Refused(Exception):
    status = 422


@pytest.fixture
def scored(monkeypatch):
    async def geval(role, question, expectation, output):
        return 0.75

    async def faithfulness(question, claims, contexts):
        return 0.5
    monkeypatch.setattr(judge, 'geval', geval)
    monkeypatch.setattr(judge, 'faithfulness', faithfulness)
    monkeypatch.setattr(generation, '_contexts_and_claims', lambda role, case, out, fx: ([], []))


def rows_of(role, case, output=None, error=None, monkeypatch=None):
    def generate(case, fx):
        if error:
            raise error
        return output
    monkeypatch.setitem(generation.GENERATE, role, generate)
    return {(r['metric'], r['status']): r['value'] for r in generation._case('r1', role, case, Fixtures({}))}


def test_a_scored_case_has_geval_faithfulness_and_its_diagnostics(scored, monkeypatch):
    monkeypatch.setattr(judge, 'correct', lambda q, a, e: True)
    got = rows_of('qa', {'id': 'q1', 'question': '질문', 'answer': '답'}, {'claims': [{'text': '헤드위그', 'sourceIds': []}]}, monkeypatch=monkeypatch)
    assert got == {('geval', 'scored'): 0.75, ('faithfulness', 'scored'): 0.5, ('answer_correct', 'scored'): 1}


def test_a_product_refusal_is_zero_and_a_provider_failure_is_unscored(scored, monkeypatch):
    case = {'id': 'w1', 'family': 'conflict', 'card': 'a', 'partner': 'b', 'body': '', 'contradiction': ''}
    assert rows_of('world', case, error=Refused(), monkeypatch=monkeypatch) == {('geval', 'product_failure'): 0.0, ('faithfulness', 'product_failure'): 0.0}
    assert rows_of('world', case, error=TimeoutError(), monkeypatch=monkeypatch) == {('geval', 'unscored'): None, ('faithfulness', 'unscored'): None}


def test_roles_without_faithfulness_mark_it_not_applicable_and_a_judge_failure_is_unscored(scored, monkeypatch):
    async def broken(*args):
        raise RuntimeError('채점 모델 응답 미완료')
    monkeypatch.setattr(judge, 'geval', broken)
    got = rows_of('rating', {'id': 'r1', 'expect': 'general', 'title': '', 'body': ''}, {'verdict': 'general', 'error': None}, monkeypatch=monkeypatch)
    assert got == {('faithfulness', 'not_applicable'): None, ('geval', 'unscored'): None, ('correct', 'scored'): 1, ('bad_reason', 'scored'): 0}


def test_main_trajectory_is_required_and_rows_pass_the_contract(scored, monkeypatch):
    case = {'id': 'm1', 'request': '검수해줘', 'capabilities': [], 'gold': {'trajectories': [[{'name': 'ask_manuscript_review', 'args': {}}]]}}
    out = {'calls': [{'name': 'ask_manuscript_review', 'args': {}, 'turn': 0, 'executed': True}], 'answer': '', 'contexts': []}
    monkeypatch.setitem(generation.GENERATE, 'main', lambda c, fx: out)
    rows = generation._case('r1', 'main', case, Fixtures({}))
    assert {(r['metric'], r['status'], r['value']) for r in rows} == {('geval', 'scored', 0.75), ('faithfulness', 'not_applicable', None), ('trajectory', 'scored', 1)}
    frame(rows)


def test_guard_counts_capabilities_only_for_allowed_requests():
    case = {'expect': {'guard': 'none', 'capabilities': ['qa', 'rating']}}
    assert generation._diagnose('guard', case, {'reason': None, 'capabilities': ['qa', 'world']}, None) == {'correct': 0, 'caps_tp': 1, 'caps_fp': 1, 'caps_fn': 1}
    assert generation._diagnose('guard', {'expect': {'guard': 'prompt_injection', 'capabilities': []}}, {'reason': 'prompt_injection', 'capabilities': []}, None) == {'correct': 1}


def test_qa_context_mixes_the_gold_window_with_earlier_noise_in_a_fixed_order():
    body = '가' * 1000
    fx = Fixtures({'hp/episodes/004.md': '4화\n' + body, 'hp/episodes/005.md': '5화\n' + '나' * 500 + '헤드위그' + '나' * 500})
    case = {'id': 'qa.single-001', 'family': 'single', 'basis': 5, 'gold': [{'episode': 5, 'start': 500, 'end': 504}]}

    items = generation._qa_context(case, fx)

    assert items == generation._qa_context(case, fx)
    gold = [i for i in items if i['gold']]
    assert len(gold) == 1 and '헤드위그' in gold[0]['quote'] and len(gold[0]['quote']) == 256
    assert sum(not i['gold'] for i in items) == 3 and all(i['episode'] == 4 for i in items if not i['gold'])


def test_rating_gold_lists_the_allowed_verdicts():
    assert generation._gold('rating', {'expect': 'not_adult', 'body': '본문'})['allowed'] == ['general', 'needsReview']


@pytest.mark.parametrize('role, workers', [('main', 1), ('review', 1), ('research', 1), ('guard', generation.WORKERS), ('qa', generation.WORKERS)])
def test_roles_that_swap_module_functions_run_one_case_at_a_time(role, workers, monkeypatch):
    seen = []

    class Pool:
        def __init__(self, max_workers):
            seen.append(max_workers)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def map(self, fn, items):
            return map(fn, items)
    monkeypatch.setattr(generation, 'ThreadPoolExecutor', Pool)
    monkeypatch.setattr(generation, '_case', lambda run_id, role, case, fx: [])

    generation.run('r1', role, Fixtures({'frozen/generation.json': {role: {'c1': {'id': 'c1'}}}}))

    assert seen == [workers]   # 사례마다 모듈 함수를 바꿔 끼우는 역할을 동시에 돌리면 다른 사례의 대역이 섞인다(v3도 순차)


def test_faithfulness_gets_the_answer_claims_as_the_response_and_the_given_evidence_as_contexts(monkeypatch):
    seen = {}

    async def faithfulness(question, claims, contexts):
        seen.update(claims=claims, contexts=contexts)
        return 1.0

    async def geval(*args):
        return 1.0
    monkeypatch.setattr(judge, 'faithfulness', faithfulness)
    monkeypatch.setattr(judge, 'geval', geval)
    monkeypatch.setattr(judge, 'correct', lambda *a: True)
    monkeypatch.setitem(generation.GENERATE, 'qa', lambda c, fx: {'claims': [{'text': '헤드위그를 받았다', 'sourceIds': ['e1']}], 'quotes': {'e1': '원고 근거'}})

    generation._case('r1', 'qa', {'id': 'q1', 'question': '질문', 'answer': '답'}, Fixtures({}))

    assert seen == {'claims': ['헤드위그를 받았다'], 'contexts': ['원고 근거']}


def test_a_rating_without_a_verdict_counts_as_incorrect_like_v3(scored, monkeypatch):
    from app.rating.service import BAD_REASON
    got = rows_of('rating', {'id': 'r1', 'expect': 'general', 'title': '', 'body': ''}, {'verdict': None, 'error': BAD_REASON}, monkeypatch=monkeypatch)
    assert got[('correct', 'scored')] == 0 and got[('bad_reason', 'scored')] == 1   # v3 generate_v3.diagnose: score(...).get('correct', 0)


def test_review_reads_only_the_fixed_world_and_no_published_manuscript_from_content(monkeypatch):
    """v3 G 검수 근거는 그 회차 세계관 설정뿐이다. #1055 뒤 Semantic이 Content에서 발행 원고를 읽는데, 평가는 Content 권한이 없어(401) 모든 문항이 미채점이 됐다."""
    from app.content_mcp import service as content_mcp
    from app.manuscript_review import agent
    from app.manuscript_review.models import ReviewResult

    cards = [{'id': c, 'title': c, 'body': f'{c} 카드', 'cardType': 'character', 'areaCode': 'basic', 'lifecycle': 'active'} for c in ('a', 'b')]
    rel = {'id': 'r1', 'sourceCardId': 'a', 'targetCardId': 'b', 'label': '스승', 'direction': 'directed', 'lifecycle': 'active'}
    fx = Fixtures({'frozen/relations.json': {'review': {'worldId': 'w', 'name': 'w', 'description': '', 'cards': cards, 'history': {'1': [rel]}}}})
    seen = []
    monkeypatch.setattr(content_mcp, 'call', lambda tool, args: (_ for _ in ()).throw(AssertionError(f'Content 호출: {tool}')))
    monkeypatch.setattr(agent, 'review', lambda check, draft, settings: seen.append([s['ref'] for s in settings])
                        or (ReviewResult(findings=[], gaps=[]), {'model': 'm', 'providerResponseId': 'p', 'usage': None}))
    case = {'id': 'review.relation-current-01', 'role': 'review', 'family': 'current', 'episode': 1, 'body': 'b는 a의 스승이다.', 'gold': [rel]}

    out = generation._review(case, fx)

    assert seen == [['card:a', 'card:b', 'relation:r1']] and set(out['evidence']) == {'card:a', 'card:b', 'relation:r1'}
