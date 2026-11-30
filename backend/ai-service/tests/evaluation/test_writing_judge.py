"""집필 v3 평가 채점(app/evaluation/writing/judge.py, #1029): 모델 없이 확인할 수 있는 규칙(경로 대조·제품 실패·빈 근거)."""
import asyncio

from app.evaluation.writing import judge


def call(name, turn=0, **args):
    return {'name': name, 'args': args, 'turn': turn}


def test_trajectory_needs_the_same_calls_in_order_with_the_expected_arguments():
    gold = [call('ask_manuscript_review'), call('ask_writing', task='patch')]
    assert judge.matches([call('ask_manuscript_review'), call('ask_writing', 1, task='patch', note='추가 인자')], gold, args=True)
    assert not judge.matches([call('ask_writing', task='patch'), call('ask_manuscript_review', 1)], gold, args=True)
    assert not judge.matches([call('ask_manuscript_review'), call('ask_writing', 1, task='draft')], gold, args=True)
    assert judge.matches([call('ask_manuscript_review'), call('ask_writing', 1, task='draft')], gold, args=False)
    assert judge.matches([], [], args=True) and not judge.matches([call('ask_rating')], [], args=True)


def test_parallel_calls_of_one_model_turn_compare_by_name():
    gold = [call('ask_rating'), call('ask_story_context')]
    assert judge.matches([call('ask_story_context'), call('ask_rating')], gold, args=True)


def test_only_a_product_refusal_not_caused_by_a_dependency_is_a_product_failure():
    class Failure(Exception):
        def __init__(self, status):
            self.status = status

    class Upstream(Exception):
        status_code = 503

    assert judge.is_product_failure(Failure(422))
    assert not judge.is_product_failure(Failure(503))
    try:
        try:
            raise Upstream()
        except Upstream as cause:
            raise Failure(502) from cause
    except Failure as error:
        assert not judge.is_product_failure(error)


def test_faithfulness_without_claims_or_evidence_is_zero_without_a_model_call():
    assert asyncio.run(judge.faithfulness('질문', [], ['근거'])) == 0.0
    assert asyncio.run(judge.faithfulness('질문', ['주장'], [])) == 0.0
