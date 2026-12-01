"""KoTimeChara 실행 공용: 작품 읽기·Llm(금액 상한)·실행기. 호출 수 상한(Ledger)은 쓰지 않고 비용 장부의 금액 상한으로 막는다.

응답은 `KT/cache`에 캐시해 같은 요청은 다시 내지 않고, 제출한 배치는 `KT/batches`에 남아 중단 뒤에 이어 받는다.
"""

import json

import kt_common  # noqa: F401  경로 설정이 다른 import보다 먼저여야 한다(스크립트로 실행할 때 eval/novelbrain을 찾는다)
from batch import make_executor as _make_executor
from kt_common import COST, KT, LIMIT_USD
from llm import Llm, usd_llm

# 응답 모델의 단가(달러/100만 토큰, 입력·출력). 캐시 입력 할인은 세지 않고 입력 전부를 입력 단가로 센다(상한 쪽으로 어림).
# 게이트웨이에서 동기로 부르는 Gemini id는 `openrouter/google/gemini-3.8-flash`(꼬리 없는 행, OpenRouter 일반 경로 단가)다. `:batch` 행은 OpenRouter 목록 단가(조율자 확인 2026-11-25)지만
# 그 id는 게이트웨이에서 chat/completions로 못 불러 404(전 건 실패)라 동기 실행이 안 된다.
# `gpt-6-luna`·`gpt-6.1-terra`는 게이트웨이 구독 경로라 실제 지출은 0이고, 장부 금액은 OpenAI 공식 가격(2026-11-25 확인)으로 환산한 값이다(--limit-usd도 환산 금액에 걸린다).
GEN_RATES = {
    'gemini-3.8-flash': (0.825, 4.125),
    'gemini-3.8-flash:batch': (0.375, 1.875),
    'gemini-4-argon': (2.00, 10.00),   # 2026-11-30까지의 단가. 2026-12-01부터는 4.00/20.00이라 그 뒤에 쓰면 이 줄을 고친다
    'gemini-4-argon:batch': (1.00, 5.00),   # 2026-12-01 이후의 :batch 단가는 확인하지 못했다
    'claude-haiku-5-5': (0.10, 0.50),
    'claude-sonnet-5-5': (2.00, 10.00),
    'gpt-6-luna': (0.05, 0.25),
    'gpt-6.1-terra': (0.50, 2.50),
    'gpt-6.2-sol': (5.00, 25.00),   # 단가 미확인(구독 경로라 실제 지출 0): terra의 10배로 가정한 보수적 값이다. 공식 단가를 확인하면 이 줄을 고친다
}


def load_works(ids=None) -> dict[str, dict]:
    works = {p.parent.name: json.loads(p.read_text()) for p in sorted((KT / 'works').glob('*/work.json'))}
    return {i: works[i] for i in ids} if ids else works


def make_llm(cache_dir=None, cost_path=None, limit_usd: float = LIMIT_USD) -> Llm:
    return usd_llm(cache_dir or KT / 'cache', cost_path or COST, limit_usd)


def make_executor(llm: Llm, mode: str):
    return _make_executor(llm, mode, KT / 'batches')
