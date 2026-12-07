# Core Service 설계 (현재 실행 모듈: `core-service`)

[메인 README](../../../README.md) · [문서 목록](../../README.md)

Core는 회원·인증·세션·크레딧·회원 알림의 정본을 가진 Kotlin·Spring Boot 앱입니다(포트 8080, 패키지 `ai.storyfork.core`). 콘텐츠·운영 업무는 각각 Content·운영 서비스가 소유하며, Core는 이들에게 인증 확인·닉네임·크레딧·회원 제한 내부 API를 제공합니다.
경계 전체는 [서비스 경계](../service-boundaries.md), 실제 요청·응답 계약은 [Core README](../../../backend/core-service/README.md)를 봅니다.

## 한눈에 보기

| 기능 | 상태 | 비고 |
|---|---|---|
| 이메일 가입·인증·재발송 | 구현 | 가입 인증 24시간 유효 |
| 로그인·refresh·로그아웃·세션 목록/폐기·전체 로그아웃 | 구현 | access JWT Bearer, refresh는 HttpOnly 쿠키, 변경 요청 CSRF |
| 비밀번호 복구·이메일 변경·프로필 | 구현 | 복구·이메일 변경 challenge 1시간 유효 |
| 회원 탈퇴 요청·조회·취소 | 구현 | 30일 유예, refresh 세션·Android 기기 등록 폐기 |
| 탈퇴 최종 처리(익명화) | 구현, 기본 꺼짐 | `app.withdrawal.completion.enabled=false`. Content 연동 전에는 켜지 않음 |
| 크레딧 잔액·내역 | 구현 | 가입 체험 지급은 `CREDIT_SIGNUP_TRIAL_AMOUNT`(기본 0, 지급 안 함) |
| 크레딧 예약·정산·해제 | 구현 | 호출자는 Content의 AI 자율 연재 |
| 크레딧 소멸·소멸 예정 알림 | 구현 | 매일 00:00 KST 소멸, 00:10 KST 알림(3일 전) |
| 오래된 예약 정리 | 구현, 기본 꺼짐 | `app.credit.reservation-cleanup.enabled=false` |
| 운영자 크레딧 조회·지급·회수 | 구현 | 운영 서비스 경유(DEC-57) |
| 알림함·수신 설정·SSE 변경 신호 | 구현 | RabbitMQ 사건을 알림으로 저장 |
| Android 푸시 | 구현, 기본 꺼짐 | AWS SNS → FCM, `PUSH_SNS_ENABLED=false` |
| 구독·결제 | 미구현 | — |

## 서비스 관계

```mermaid
flowchart LR
    Web["Web"] -->|"/api/v1/auth · me · notifications"| Core
    Content["Content"] -->|"auth/verify · 닉네임 · 크레딧<br/>X-Content-Service-Token"| Core
    Ops["운영"] -->|"회원 제한 · 관리자 · 크레딧<br/>X-Operations-Service-Token"| Core
    Core -->|"GET /internal/v1/health"| AI["AI"]
    MQ[("RabbitMQ<br/>storyfork.events")] -->|"core.notification.events 큐"| Core
    Core -->|"Core outbox 사건"| MQ
    Core -->|"푸시"| SNS["AWS SNS → FCM"]
```

## 제공 API

### 공개 API (`/api/v1`)

| 범주 | 경로 |
|---|---|
| Health | `GET /health`, `GET /health/ai-service` |
| 가입 | `GET /auth/csrf`, `POST /auth/signup`·`/auth/resend-verification`·`/auth/verify-email` |
| 세션 | `POST /auth/login`·`/auth/refresh`·`/auth/logout`·`/auth/logout-all`, `GET /auth/sessions`, `DELETE /auth/sessions/{id}` |
| 프로필·복구 | `GET·PATCH /me`, `POST /me/email-change`, `POST /auth/verify-email-change`·`/auth/forgot-password`·`/auth/reset-password` |
| 탈퇴 | `POST·GET·DELETE /me/withdrawal` |
| 크레딧 | `GET /me/credits`, `GET /me/credits/history` |
| 알림 | `GET /me/notifications`(+`/groups`·`/groups/items`·`/{id}`·`/unread-count`·`/stream`), `PATCH /me/notifications/{id}/read`, `POST /me/notifications/read-all`, `DELETE /me/notifications/{id}` |
| 알림 설정·기기 | `GET·PUT /me/notification-preferences`, `POST /me/push-devices`, `DELETE /me/push-devices/{installationId}` |

### 내부 API (`/internal/v1`)

`/internal/**`는 별도 보안 체인이며 CSRF를 끄고 서비스 자격 헤더를 먼저 검사합니다. 자격이 맞지 않으면 403이고, 나열하지 않은 경로는 모두 거절합니다.

| 경로 | 받는 자격 | 사용자 JWT |
|---|---|---|
| `POST /auth/verify` | Content 또는 운영 토큰 | 필요 |
| `POST /members/nicknames`, `/auth/verify-scheduled-member` | Content 또는 운영 토큰 | 불필요 |
| `POST /credits/reservations`·`/settle`·`/release`, `/ai-rate-limit/acquire` | Content 또는 운영 토큰 | 불필요 |
| `GET /members`·`/members/stats`, `PUT·DELETE /members/{id}/restriction`, `POST /members/admins` | 운영 토큰만 | 필요(운영자) |
| `GET /credits/members/{id}`, `POST /credits/members/{id}/grants`·`/revocations`·`/credits/balances` | 운영 토큰만 | 필요(운영자) |

- Content 토큰은 `X-Content-Service-Token` = `CONTENT_CORE_AUTH_TOKEN`, 운영 토큰은 `X-Operations-Service-Token` = `OPERATIONS_SERVICE_TOKEN`입니다.
- Content 토큰은 위 정확한 경로에서만 받습니다. 인코딩 변형을 포함한 나머지 내부 경로는 운영 토큰만 받습니다.
- `verify-scheduled-member`는 사전 승인한 예약 발행을 실행하기 전에 회원 제한·존재를 서비스 자격으로 다시 확인합니다.
- 크레딧 내부 API의 요청·응답은 [크레딧 내부 API 계약](../credit-internal-api.md)과 [크레딧 원장 계약](../credit-ledger-contract.md)을 따릅니다.

## 인증·세션 규칙

- 비밀번호는 BCrypt 해시만 저장합니다. refresh token은 공개 응답에 넣지 않고 HttpOnly 쿠키로만 전달합니다.
- `X-Auth-User`는 인증 수단이 아니라 계정 혼선을 막는 사전조건입니다.
- 로그인·비밀번호 재설정·refresh·로그아웃은 회원 행 잠금으로 경합을 막습니다. refresh 재사용을 감지하면 세션을 폐기한 뒤 401을 돌려줍니다.
- 미인증 가입 후보는 재가입 요청으로 교체하며, 가입 인증은 최신 토큰과 가입 때 정한 비밀번호를 모두 요구합니다.
- 이미 발급된 access JWT의 즉시 폐기는 다른 서비스로 전파되지 않습니다. Content는 요청마다 `auth/verify`로 회원 상태를 확인합니다.
- 회원 제한 결정은 운영이 하고 실제 계정·세션 제한은 Core가 적용합니다.

## 알림

| 단계 | 동작 |
|---|---|
| 수신 | `core.notification.events` 큐가 `storyfork.events` 교환기의 알려진 routing key만 받습니다. 처리하지 못한 메시지는 `<queue>.dlq`로 갑니다 |
| 저장 | 사건 종류마다 분류·기본 문구·대상 유형을 정해 `notification`에 저장합니다. 같은 대상의 읽지 않은 MCP 변경 알림은 묶습니다 |
| 전달 | 저장 커밋 뒤 본인에게 SSE 변경 신호를 보내고(단일 Core 인스턴스 전제) 웹은 DB에서 다시 조회합니다. Android는 SNS로 푸시합니다 |
| Core 자체 사건 | `core.credit.expiring`·`core.member.withdrawal-requested`는 Core outbox(`notification_outbox`)에 쓰고 2초 주기 relay가 발행합니다 |

사건 목록과 형식은 [알림 사건 계약](../../notification-event-contract.md)과 [서비스 경계](../service-boundaries.md#비동기-작업과-알림-사건)에 있습니다. 알림 실패로 원래 성공한 업무를 취소하지 않습니다.

## 정기 작업

| 작업 | 주기 | 기본값 |
|---|---|---|
| 크레딧 소멸 | 매일 00:00 KST | 켜짐 |
| 크레딧 소멸 예정 알림 | 매일 00:10 KST, 3일 전 | 켜짐(`app.credit.expiry-notice.enabled`) |
| 오래된 예약 해제(차감 없음) | 10분, 예약 1시간 초과 | 꺼짐 |
| 탈퇴 유예 만료 처리 | 1시간, 50건씩 | 꺼짐 |
| 알림 outbox relay | 2초 | 켜짐 |

## 저장

- DB는 `storyfork_core`(local/dev) 또는 `CORE_DATABASE_URL`입니다. Flyway는 `db/migration/{auth,notification,credit,sample}` leaf를 하나의 `flyway_schema_history`로 적용합니다.
- JPA는 스키마를 검증만 합니다(`ddl-auto=validate`, `open-in-view=false`). 기존 SQL 바이트와 이력은 바꾸지 않습니다.
- Auth V4 등 샘플 회원 migration이 모든 환경에서 공개 비밀번호 샘플 회원을 만듭니다. 운영 사용 전 별도 보안 판단이 필요합니다.

## 실패 처리

| 상황 | 응답 |
|---|---|
| AI Health 연결 불가 | 503 |
| AI Health 시간 초과(연결 1s·읽기 12s) | 504 |
| 잘못된 응답·예상하지 않은 HTTP 상태 | 502 |

- 오류는 안전한 ProblemDetail로 돌려주며 내부 URL·오류 원문을 공개하지 않습니다. AI 장애가 Core 자체 Health를 막지 않습니다.
- 공개 응답·로그에 원고 전문·토큰·자격 증명을 넣지 않습니다.
- AI 결과 → 크레딧 정산, 운영 결정 → 회원 제한은 서비스 사이에서 부분 실패할 수 있어 작업 키 기반 예약·정산·해제와 정리 작업으로 다룹니다. HTTP 상대 서비스까지 트랜잭션으로 묶지 않습니다.

## 콘텐츠 정책

작품·세계관·회차·Fork·공개 범위 정책은 Content가 소유하며 [상위 설계](../design.md)와 [결정 기록](../decisions.md#결정-목록)에 있습니다. Core는 콘텐츠 테이블·Neo4j·첨부에 접근하지 않습니다.
