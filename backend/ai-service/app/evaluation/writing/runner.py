"""집필 v3 평가 실행기(#1029): 실행 정보의 모드·역할대로 G·S·P를 돌려 결과 표와 P 시나리오·반복을 돌려준다.

고정 자료는 Langfuse(`writing.v3.fixtures`)에서 한 번 읽는다. S·P는 작가 계정 세션으로 격리 작품을 준비한다(G는 Content를 부르지 않는다).
"""
from app import tracing
from app.evaluation.writing import fixtures, generation, pipeline, search
from app.evaluation.writing.content import Session
from app.evaluation.writing.results import frame


def run(run: dict):
    """(검증한 결과 표, P 시나리오 | None, P 반복 | None)."""
    fx = fixtures.load(tracing.client())
    modes, roles, run_id = run['modes'], run['roles'], run['id']
    session = Session() if {'S', 'P'} & set(modes) else None
    rows, scenarios, executions = [], None, None
    for role in roles if 'G' in modes else ():
        rows += generation.run(run_id, role, fx)
    for role in roles if 'S' in modes else ():
        rows += search.run(run_id, role, fx, session)
    if 'P' in modes:
        found, scenarios, executions = pipeline.run(run_id, fx, session)
        rows += found
    return frame(rows), scenarios, executions
