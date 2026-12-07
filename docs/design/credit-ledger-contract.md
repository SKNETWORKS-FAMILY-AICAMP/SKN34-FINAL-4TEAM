# 크레딧 원장 프론트 연결 계약 (기능 32 일부)

[서비스 경계](service-boundaries.md) · [기능표](../feature-roadmap.md) · [크레딧 ERD](erd/core/credit.md) · 구현 이슈 #264, 백엔드 #258

계정 > 결제 내역(`/me/pay`, U33)이 Core 크레딧 원장 API를 읽는 범위와 응답 형태를 정한다. 백엔드 정본은 `CreditResponses.kt`다.

## 한눈에 보기

계정 > 결제 내역(`/me/pay`)이 Core 크레딧 원장을 읽어 잔액·지급분별 소멸 예정·내역을 보여 주는 범위다.

| 항목 | 내용 |
|---|---|
| 목적 | 기능 32 일부, 크레딧 원장 화면 연결 |
| 소유 서비스 | Core(`CreditResponses.kt`), 화면은 Frontend |
| 주요 API·큐 | `GET /api/v1/me/credits`, `GET /api/v1/me/credits/history` |
| 핵심 규칙 | items는 소멸이 빠른 순, 내역은 최신순. 종류 `signup-trial`·`reward`·`event`·`operator`. 로딩·실패·빈 내역 구분. `--mode mockup`은 서버를 부르지 않는다 |
| 관련 DEC | — |
| 미구현·범위 밖 | 결제·충전·구독, 소멸 예정 알림, 스튜디오 데모 AI 차감 |

## 범위

| 구분 | 내용 |
|---|---|
| 포함 | 보유 크레딧 합계, 지급분별 남은 양과 소멸 예정 시각, 지급·사용·소멸 내역 표시. 로딩·실패(다시 불러오기)·빈 내역 구분. 상단 계정 메뉴의 '보유 크레딧' 한 줄(잔액만, 누르면 결제 내역) |
| 제외 | 스튜디오의 데모 AI 차감(`CreditUseCase`·`DemoCredits`), 결제·충전·구독, AI 실행 연동, 소멸 예정 알림. 정책 안내 시트(U23)는 원장을 읽지 않는다. 실제 모드에서는 데모 잔액·목업·시연 문구·'다음 AI 요청 실패 시연' 체크박스를 보이지 않고 잔액은 결제 내역 화면을 보라고 안내만 한다(#732) |
| `--mode mockup` | 서버를 부르지 않는다. 데모 크레딧 잔액만 보여 주고 지급·사용·소멸 내역은 만들지 않는다. 정책 안내 시트는 기존대로 데모 잔액·목업 처리 열·실패 시연 체크박스를 보인다 |

## API (Core, 로그인 필요, 기존 nginx·Vite의 `/api` 나머지 규칙 안)

| 메서드·경로 | 응답 |
|---|---|
| `GET /api/v1/me/credits` | `{ total: number, items: [{ kind, remaining: number, expiresAt }] }` — items는 소멸이 빠른 순 |
| `GET /api/v1/me/credits/history` | `{ items: [{ type: 'grant' \| 'spend' \| 'expire' \| 'revoke', kind, amount: number, occurredAt, operation: string \| null, sources: [{ kind, amount: number }] }] }` — 최신순 |

- `kind`는 `signup-trial`·`reward`·`event`·`operator`이며, 화면은 각각 가입 체험·보상·이벤트·운영자 지급 크레딧으로 부른다. 모르는 코드는 그대로 보인다.
- 사용처(#1016): 장부 행은 `(type, operation_key)`로 묶어 한 줄로 준다. 한 번의 사용이 여러 지급분에서 빠져도 한 줄(합계)이고 `amount`는 장부 부호 그대로(양수)다. `occurredAt`은 묶음의 가장 늦은 시각이다.
  - `operation`: `operation_key`의 첫 `:` 앞 접두사(`serial-run`·`serial-choice`·`serial-summary`·`serial-sim`·`operator-revoke`·`expire`, `:`가 없으면 키 전체). 지급 행은 `null`. 키 전체·게시판·회차 id·시각은 보내지 않는다.
  - `sources`: 이 줄이 지급 종류별로 얼마씩인지(금액이 큰 순). 지급 행은 자기 하나. `kind`는 하위 호환으로 `sources[0].kind`다.
  - 화면 제목은 `사용 · AI 자율 연재 · 회차 집필`(`creditOperationLabel`, 모르는 접두사는 그대로)·`지급 · 운영자 지급`·`소멸 · 운영자 지급분`·`회수 · 운영자 회수`이고, 사용 행만 작은 보조 줄로 `운영자 지급분에서 차감`(지급분이 둘 이상이면 종류별 금액)을 보인다. 관리자 크레딧 탭 내역 표는 `구분` 칸과 겹치지 않게 `내용` 칸에 앞 단어를 뺀 이름을 보인다. 작품 제목·운영자 지급 사유는 범위 밖이다.
- 시각은 오프셋이 있는 ISO 8601이고 화면은 KST로 표시한다. 응답 형식이 다르면 Zod 검증에서 거부하고 실패 화면으로 처리한다.
- 보유 크레딧과 내역은 함께 읽혀야 성공이다. 한쪽만 읽히면 어긋나 보이므로 일부만 보여 주지 않는다. 이는 둘이 나란히 보이는 결제 내역 화면의 규칙이다.
- 내역 없이 잔액만 보이는 계정 메뉴의 '보유 크레딧' 줄은 잔액만 읽는다(`GET /api/v1/me/credits` 한 번). 메뉴가 열릴 때 읽고 닫히면 요청을 취소한다. 읽는 동안은 `…`, 읽지 못하면 0으로 채우지 않고 '크레딧을 불러오지 못했어요'를 보인다(잔액 0은 `0.0`으로 보인다). 읽힌 값은 소수 첫째 자리까지 **버림**으로 항상 한 자리를 보인다(`99,921.009` → `99,921.0`, `1234` → `1,234.0`. 올림하면 보유량보다 커 보일 수 있다). 표시만 바꾸고 응답 값·결제 내역 화면의 숫자는 그대로다. 비로그인 메뉴에는 이 줄도 요청도 없다.

## 구조

`PayView`(View) → `useAccountViewModel`(ViewModel, `credit`) → `CreditLedgerUseCase.overview()` → `CreditLedgerRepository` → `HttpCreditLedgerRepository`(Zod 검증).

`AccountMenu`(View) → `useCreditBalance`(ViewModel) → `CreditLedgerUseCase.balance()` → 같은 `CreditLedgerRepository.balance()`.
