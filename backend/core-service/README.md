# STORYFORK Core Service (`core-service`)

Spring Boot·Kotlin으로 만든 회원·인증·세션·회원 알림·크레딧 서비스입니다. Content·운영 서비스에는 내부 인증 확인과 회원·크레딧 API를 제공합니다.
시연용이며 약관·동의, 탈퇴 시 콘텐츠 삭제·익명화는 미구현입니다.

## 한눈에 보기

| 항목 | 내용 |
|---|---|
| 포트·이름 | 8080, 애플리케이션 `storyfork-core-service`, Gradle group `ai.storyfork`, package `ai.storyfork.core` |
| 정본 | 회원·인증·세션·크레딧·정산·회원 알림 ([서비스 경계 DEC-41](../../docs/design/service-boundaries.md)) |
| 공개 API | `/api/v1/health*`, `/api/v1/auth/**`, `/api/v1/me/**` — [공개 계약](#공개-계약) |
| 내부 API | `/internal/v1/**` (Content·운영 서비스 전용, nginx 비노출) — [내부 API](#내부-api-content운영-서비스-전용-nginx-비노출) |
| 저장 | PostgreSQL, Flyway `db/migration/{auth,notification,credit,sample}`, 공통 `flyway_schema_history` |
| 메시징 | RabbitMQ `storyfork.events` 소비(알림 사건), Core Outbox 발행 |
| 푸시 | Android FCM V1을 AWS SNS로 발송(기본 꺼짐) |
| 외부 호출 | AI 서비스 Health(`/internal/v1/health`)만 |

```mermaid
flowchart LR
  Web["웹·모바일 WebView"] -->|"/api/v1/auth, /api/v1/me"| Core["Core 8080"]
  Content["Content 8081"] -->|"/internal/v1/auth/verify<br/>닉네임·크레딧"| Core
  Ops["운영 8082"] -->|"/internal/v1/members<br/>크레딧 운영"| Core
  Core -->|"Health 확인"| AI["AI 8000"]
  MQ[("RabbitMQ<br/>storyfork.events")] -->|"알림 사건"| Core
  Core -->|"Outbox 사건"| MQ
  Core --> DB[("PostgreSQL")]
  Core -->|"Android 푸시"| SNS["AWS SNS → FCM"]
```

## 서비스 경계 (DEC-41)

| 책임 | 소유 서비스 |
|---|---|
| 회원·인증·세션·크레딧·정산·회원 알림, 운영 결정에 따른 **회원 제한 적용** | Core |
| 작품·세계관·회차·원고·버전·Fork·발행·독서·검색·작품 피드백·첨부·콘텐츠 인가, **콘텐츠 제한 적용** | [Content](../content-service/README.md) |
| 문의·공지·이벤트·신고·소명·운영 결정·감사·작업 감시 | [Operations](../operations-service/README.md) |
| 모델 실행 | AI(Python) |

- Core 8080·Content 8081·운영 8082는 각자 DB·writer·Entity/Repository·migration을 씁니다. local/dev/demo는 PostgreSQL 인스턴스 하나, prod는 서비스별 인스턴스입니다([설정](../../infrastructure/README.md#시작과-설정)).
- 기존 works URL은 공개 진입점이 Content로 보내며 Core는 중계하지 않습니다. 기존 데이터 이관은 범위 밖이고 Auth SQL은 그대로입니다.
- 아래 [#87](#설정-이미지일반-파일-87)·[#735](#세계관-카드-첨부-735)·[#92](#작품-표지원고-이미지-92) 첨부 계약은 기존 링크 호환을 위해 이 문서에 두지만 실행 소유자는 Content입니다.
- LLMOps 정본은 self-host Langfuse이고 운영 화면이 Langfuse Public API를 중계·집계합니다([DEC-55 계약](../../docs/design/operations-llmops-contract.md)). Core는 운영 대시보드용 회원 통계와 운영 경고 알림 수신만 맡고 LLMOps를 재구현하지 않습니다.
- 업무별 정기 작업은 소유 서비스가 실행하고 운영은 감시·재실행 요청을 맡습니다.

## 실행과 설정

JDK **21**에서 이 디렉터리를 기준으로 실행합니다.

```bash
# 아래 Core 환경변수를 해당 터미널에 설정한 뒤 실행합니다.
./gradlew bootRun
# 로컬 검증은 변경·직접 영향 범위의 순수 단위만 지정합니다.
./gradlew unitTest --tests 'ai.storyfork.core.auth.AuthSecurityConfigTest' --no-daemon
```

| 환경변수 | 기본값·의미 |
|---|---|
| `DATABASE_URL`, `DATABASE_USER`, `DATABASE_PASSWORD` | 필수 |
| `CORE_SMTP_HOST`, `CORE_SMTP_PORT` | 필수. 연결·읽기·쓰기 timeout 5초 |
| `AUTH_PUBLIC_ORIGIN`, `AUTH_MAIL_FROM` | 필수. 메일 링크의 web 주소와 발신자 |
| `AUTH_JWT_SECRET` | 필수. 32바이트 이상 무작위 키의 Base64 |
| `AUTH_COOKIE_SECURE` | `true`. 로컬 HTTP 검증에서만 `false` |
| `APP_CORS_ALLOWED_ORIGIN` | `http://localhost:5173` (단일 origin) |
| `AI_SERVICE_BASE_URL` | `http://127.0.0.1:8000` |
| `AI_SERVICE_CONNECT_TIMEOUT` / `AI_SERVICE_READ_TIMEOUT` | `1s` / `12s` (Health) |
| `CONTENT_CORE_AUTH_TOKEN` | 빈 값. Content 인증 연결 시 32자 이상·개행 없는 별도 자격 |
| `OPERATIONS_SERVICE_TOKEN` | 빈 값. 운영 서비스 연결 시 32자 이상. 비면 운영 자격은 항상 403 |
| `CORE_RABBITMQ_HOST`·`_PORT`·`_USER`·`_PASSWORD` | `localhost`·`5672`·빈 값·빈 값. 알림 사건 소비·Outbox 발행 |
| `PUSH_SNS_ENABLED` | `false`. `true`면 Android 푸시 발송 |
| `PUSH_SNS_PLATFORM_ARN`, `PUSH_SNS_ACCESS_KEY_ID`, `PUSH_SNS_SECRET_ACCESS_KEY`, `PUSH_SNS_SESSION_TOKEN` | 빈 값. SNS FCM V1 플랫폼 ARN과 발송 자격 |
| `CREDIT_SIGNUP_TRIAL_AMOUNT` | `0`(지급 안 함, 팀 결정 전). 양수면 가입 완료 회원에게 한 번 지급하고 30일 뒤 소멸. Compose는 Core에만 전달 |

- `./gradlew bootRun`은 루트 `.env`를 읽지 않습니다. 자동 전달은 Compose가 하며 루트 `.env` 전체를 source하거나 Core에 OpenAI 키를 넣지 않습니다.
- Compose는 AI 주소를 내부 DNS `http://ai-service:8000`으로 고정하고 CORS를 web 포트에 맞춥니다. AI 주소는 origin만 허용하고 양수 timeout을 검증하며 redirect를 따라가지 않습니다.
- 공통 `docker-compose.yaml` + prod는 PostgreSQL·Mailpit과 소스 빌드 앱, base + dev는 CI의 `:develop` 이미지와 외부 DB·SMTP를 씁니다. base 단독 실행이나 dev 서버 소스 build는 하지 않습니다.
- Content의 활성화·DB·AI 생성 토큰·S3 설정은 Content에만 전달합니다. Core에는 `CONTENT_CORE_AUTH_TOKEN` 외 Content 설정·JWT 키 공유·개발 Principal을 넣지 않습니다. 자세한 실행 설정은 [인프라 안내](../../infrastructure/README.md)를 봅니다.

### 설정 속성

환경변수 없이 `app.*` 속성으로 바꾸는 값입니다.

| 속성 | 기본값 | 의미 |
|---|---|---|
| `app.ai-rate-limit.user-requests-per-minute` / `user-tokens-per-minute` | 20 / 60000 | 회원별 AI 분당 요청·토큰 한도(임시) |
| `app.ai-rate-limit.platform-requests-per-minute` / `platform-tokens-per-minute` | 300 / 600000 | 플랫폼 전체 분당 한도(임시) |
| `app.credit.reservation-cleanup.enabled` | `false` | 오래된 크레딧 예약 자동 해제 |
| `app.credit.reservation-cleanup.timeout` / `poll-interval` / `batch-size` | `PT1H` / `PT10M` / 100 | 해제 기준·주기·한 번 처리량 |
| `app.credit.expiry-notice.enabled` / `lead-time` | `true` / `P3D`(임시) | 크레딧 소멸 예정 알림 |
| `app.withdrawal.completion.enabled` | `false` | 탈퇴 유예 만료 후 최종 처리 |
| `app.withdrawal.completion.poll-interval` / `batch-size` / `retry-delay` | `PT1H` / 50 / `PT6H` | 처리 주기·처리량·실패 건 재시도 간격 |
| `app.notification.outbox.relay-enabled` / `poll-interval` | `true` / `PT2S` | Outbox 발행기 |
| `app.notification.events.exchange` / `queue` | `storyfork.events` / `core.notification.events` | 알림 사건 교환기·큐(DLQ는 `<queue>.dlq`) |

## 구조

`Controller → Service → Repository` 기능별 레이어입니다. main/test 디렉터리는 `src/{main,test}/kotlin/ai/storyfork/core/`로 package와 같습니다.

| 패키지 | 역할 |
|---|---|
| `_health/controller` | 자체 상태 |
| `_health_ai_service/controller → service → client` | AI 내부 Health 조회·검증. `controller/dto` 공개 응답, `client/dto` 신뢰하지 않는 외부 payload, `service/dto` 검증된 결과 |
| `auth/controller → service → repository` | 가입·로그인·세션·프로필·탈퇴·회원 관리. Controller는 필요한 쿠키·헤더·검증된 JWT만 받고 Service가 업무·트랜잭션, `JpaRepository`가 `auth/entity` 영속성을 맡음 |
| `auth/service/dto` | Controller·Service가 공유하는 요청·응답. `LoginResult`의 refresh token은 HttpOnly 쿠키로만 보내고 공개 `LoginResponse`에는 없음 |
| `auth/scheduler` | 탈퇴 최종 처리(`WithdrawalCompletionJob`) |
| `notification/controller → NoticeService → repository` | 알림함·수신 설정·SSE·푸시 기기. Entity·Repository는 `notification/entity`·`notification/repository`, `messaging`은 RabbitMQ 소비·Outbox 발행 |
| `credit/controller → service → repository` | 잔액·내역, 예약·정산, AI 속도 제한, 운영 지급·회수, 소멸 예정 알림 |
| `_common/ai_config` · `helper` · `exception` · `config` | AI 주소·timeout·RestClient, HTTP 설정 검증·통신 실패 분류, 안전한 ProblemDetail, 단일 origin CORS |

- Hibernate는 `ddl-auto=validate`, Open Session in View는 쓰지 않습니다. Content Entity/Repository·migration은 이 앱에 등록하지 않습니다.
- 한 줄 Facade나 미래 도메인 폴더는 추가하지 않습니다.

## 공개 계약

모든 변경 요청은 `GET /api/v1/auth/csrf`로 받은 토큰을 `X-CSRF-TOKEN` 헤더로 보냅니다. 오류는 `application/problem+json`(`urn:storyfork:problem:*`)입니다.
표의 "Bearer"는 로그인·갱신으로 받은 access JWT입니다.

### Health

| 메서드·경로 | 인증 | 성공 응답 |
|---|---|---|
| `GET /api/v1/health` | 없음 | `{"status":"up","service":"storyfork-core-service"}` |
| `GET /api/v1/health/ai-service` | 없음 | `{"status":"up","service":"storyfork-ai-service"}` |

자체 Health는 AI 장애와 무관합니다. AI Health는 내부 `/internal/v1/health`의 상태와 서비스명을 정확히 검증하며 OpenAI 인증·모델 호출은 검증하지 않습니다.

### 인증·가입·복구

| 메서드·경로 | 인증 | 요청 → 성공 |
|---|---|---|
| `GET /api/v1/auth/csrf` | 없음 | `{"csrfToken":"…"}`와 CSRF 쿠키, 200 |
| `POST /api/v1/auth/signup` | 없음 | `email`, `password`, `nickname` → 가입 후보 저장·메일 발송, 202. 이미 가입한 이메일도 202(안내 메일만) |
| `POST /api/v1/auth/resend-verification` | 없음 | `email` → 가입 인증 메일 재발송, 202 |
| `POST /api/v1/auth/verify-email` | 없음 | `token`, 가입 시 정한 `password` → 회원 생성, 204 |
| `POST /api/v1/auth/login` | 없음 | `email`, `password` → `accessToken`·`user` JSON과 `refresh_token` 쿠키, 200 |
| `POST /api/v1/auth/refresh` | `refresh_token` 쿠키, 선택 `X-Auth-User`(회원 UUID) | 회전된 쿠키와 `accessToken`·`user`, 200 |
| `POST /api/v1/auth/logout` | `refresh_token` 쿠키, 선택 `X-Auth-User` | 세션 폐기·쿠키 삭제, 204 |
| `POST /api/v1/auth/forgot-password` | 없음 | `email` → 재설정 메일 요청, 일반화된 202 |
| `POST /api/v1/auth/reset-password` | 없음 | `token`, `newPassword` → 비밀번호 변경·모든 refresh 세션 폐기, 204 |
| `POST /api/v1/auth/verify-email-change` | 없음 | `token`만으로 이메일 변경 확정, 204 |

### 세션

| 메서드·경로 | 인증 | 성공 |
|---|---|---|
| `GET /api/v1/auth/sessions` | Bearer (현재 세션 판별용 선택 `refresh_token` 쿠키) | `{"sessions":[{"id","deviceLabel","createdAt","current"}]}`, 200 |
| `DELETE /api/v1/auth/sessions/{id}` | Bearer | 그 세션 폐기, 204 |
| `POST /api/v1/auth/logout-all` | Bearer | 모든 refresh 세션 폐기, 요청 회원 소유 쿠키가 있으면 삭제, 204 |

### 내 정보·탈퇴

| 메서드·경로 | 인증 | 요청 → 성공 |
|---|---|---|
| `GET /api/v1/me` | Bearer | 현재 회원 정보, 200 |
| `PATCH /api/v1/me` | Bearer | `nickname` → 변경한 회원 정보, 200 |
| `POST /api/v1/me/email-change` | Bearer | 새 `email` → 변경 확인 메일 요청, 202 |
| `POST /api/v1/me/withdrawal` | Bearer | 현재 `password`, 선택 `reason`(300자 이하) → 30일 유예 탈퇴 요청·모든 refresh 세션 폐기, 202. 비밀번호 불일치 403, 이미 진행 중 409 |
| `GET /api/v1/me/withdrawal` | Bearer | 진행 중이면 `{"status":"PENDING","requestedAt","dueAt"}`, 없으면 `{"status":"NONE"}`, 200 |
| `DELETE /api/v1/me/withdrawal` | Bearer | 유예 중 요청 취소(복구), 204. 요청 없음 404, 유예 기한 지남 409 |

### 알림

| 메서드·경로 | 인증 | 요청 → 성공 |
|---|---|---|
| `GET /api/v1/me/notifications` | Bearer | 선택 `cursor`·`limit`(1~50, 기본 20) → 최신순 `{"items":[…],"nextCursor"}`. 항목 `id`·`kind`·`summary`·`targetType`·`targetId`·`createdAt`·`read`·`targetEpisode`(회차 알림의 회차 번호, 없으면 `null`) |
| `GET /api/v1/me/notifications/{id}` | Bearer | 알림 하나(읽음 처리 안 함). 타인·삭제·UUID 아님 404 |
| `GET /api/v1/me/notifications/groups` | Bearer | 선택 `limit`(1~50, 기본 20) → `kind`·`targetType`·`targetId`가 같은 묶음 `{"items":[{"kind","targetType","targetId","count","unreadCount","latestAt","latestSummary"}]}`, 최근 도착순 |
| `GET /api/v1/me/notifications/groups/items` | Bearer | `kind`·`targetType`·`targetId`, 선택 `limit`(1~50, 기본 20) → 그 묶음의 알림 최신순 `{"items":[…],"nextCursor":null}`. 누락·잘못된 limit·모르는 `kind` 400 |
| `GET /api/v1/me/notifications/unread-count` | Bearer | 삭제 안 한 미읽음 수 `{"count":N}` |
| `PATCH /api/v1/me/notifications/{id}/read` | Bearer | 읽음 처리(반복도 204). 타인·삭제 404 |
| `POST /api/v1/me/notifications/read-all` | Bearer | `upTo` → 그 시각 이전 도착분만 읽음, 204 |
| `DELETE /api/v1/me/notifications/{id}` | Bearer | 삭제 표시(행 보존, 반복도 204). 타인 404 |
| `GET /api/v1/me/notifications/stream` | Bearer | SSE(`text/event-stream`). [알림 SSE·푸시](#알림-sse푸시) 참고 |
| `GET /api/v1/me/notification-preferences` | Bearer | 분류별 `{"items":[{"kind","enabled","mutable"}]}` |
| `PUT /api/v1/me/notification-preferences` | Bearer | `items` → `reading`·`creation`·`ai-tool`만 변경. 다른 분류 끄기·모르는 분류·중복 400 |
| `POST /api/v1/me/push-devices` | Bearer | `installationId`(UUID), `sessionId`(현재 세션 UUID), `platform`(`android`만), `token`(1~4096자) → 등록·토큰 교체, 204. 세션이 본인 것이 아니거나 만료 401, 다른 회원의 활성 세션이 쓰는 설치 409 |
| `DELETE /api/v1/me/push-devices/{installationId}` | Bearer | 설치 해제, 204(이미 해제돼도 204) |

- 묶음 표시 기준 시간은 UC-27에서 미정이라 시간 제한 없이 묶습니다. 대상이 없는 알림은 묶지 않습니다.
- 묶음 목록·묶음 항목은 페이지 넘김이 없습니다. 묶음이 `limit`보다 크면 최신 `limit`개만 볼 수 있습니다.

### 크레딧

| 메서드·경로 | 인증 | 성공 |
|---|---|---|
| `GET /api/v1/me/credits` | Bearer | 사용 가능 합계와 지급분별 남은 양·소멸 예정(소멸 빠른 순) `{"total","items":[{"kind","remaining","expiresAt"}]}` |
| `GET /api/v1/me/credits/history` | Bearer | 지급·사용·회수·소멸 내역 최신순 `{"items":[{"type":"grant"\|"spend"\|"revoke"\|"expire","kind","amount","occurredAt"}]}`. `revoke`는 운영자 회수, `kind`는 회수된 지급분 종류(운영자 지급분은 `operator`) |

## 내부 API (Content·운영 서비스 전용, nginx 비노출)

[운영 회원·관리자 계약](../../docs/design/operations-member-report-contract.md)을 따릅니다. 표의 "운영 Bearer"는 `X-Operations-Service-Token`과 `operator=true` 회원 Bearer를 함께 요구한다는 뜻입니다.

| 메서드·경로 | 자격 | 동작 |
|---|---|---|
| `POST /internal/v1/auth/verify` | `X-Content-Service-Token` 또는 `X-Operations-Service-Token` + 회원 Bearer | `{memberId, operator}`. 없는 회원·이용 제한 회원 401 |
| `POST /internal/v1/auth/verify-scheduled-member` | 서비스 토큰만 | `{memberId}` → `{memberId, operator}`. 사전 승인한 예약 발행 실행 전에 회원 존재·제한을 재검증. 없는·제한 회원 401 |
| `POST /internal/v1/members/nicknames` | 서비스 토큰만 | `{ids:[uuid…]}`(최대 200개, 중복 무시) → `{nicknames:{<uuid>:닉네임}}`. Content가 작성자·작가 표시명을 응답 때마다 조회. 없는 회원은 빠지고 제한 회원은 포함. 잘못된 UUID·200개 초과 400 |
| `POST /internal/v1/ai-rate-limit/acquire` | 서비스 토큰만 | AI 속도 제한 확인. 부를 때마다 한도 사용 |
| `POST /internal/v1/credits/reservations`, `…/settle`, `…/release` | 서비스 토큰만 | 크레딧 예약·정산·해제. 같은 `operationKey`는 결과가 같음. 잔액 부족 409 `INSUFFICIENT_CREDIT`, 없는 예약 404, 닫힌 예약 409, 규칙 위반 422 ([크레딧 내부 API 계약](../../docs/design/credit-internal-api.md)) |
| `GET /internal/v1/members?role=ALL\|MEMBER\|ADMIN&q=&sort=newest\|oldest` | 운영 Bearer | `{items: MemberItem[]}` 최대 200개. `q`는 닉네임·이메일 대소문자 무시 부분 일치 |
| `GET /internal/v1/members/stats` | 운영 Bearer | `{total, joinedLast7Days, withdrawalPending}`: 전체 회원, 호출 시점 기준 최근 7일 가입, 탈퇴 유예(`PENDING`) 수. count 쿼리만 사용. `total`은 `auth_member` 전체 행이라 익명화된 "탈퇴한 회원"도 포함 |
| `PUT`·`DELETE /internal/v1/members/{id}/restriction` | 운영 Bearer | 이용 제한·해제 후 `MemberItem`. 자기 자신 400, 없는 회원 404 |
| `POST /internal/v1/members/admins` | 운영 Bearer | `{email, nickname, password}` → 관리자 생성, 201 `MemberItem`. 중복 이메일 409 |
| `GET /internal/v1/credits/members/{memberId}` | 운영 Bearer | `{balance, history}` — `GET /api/v1/me/credits`·`/history`와 같은 모양. 없는 회원 404 |
| `POST /internal/v1/credits/members/{memberId}/grants`, `…/revocations` | 운영 Bearer | `{amount, reason}` → 201 갱신된 잔액 `{total, items}`. 규칙은 아래 |
| `POST /internal/v1/credits/balances` | 운영 Bearer | `{memberIds:[uuid…]}`(최대 100명) → `[{memberId, total}]`. 없는 회원은 빠지고 순서는 정해지지 않음(`memberId`로 맞춤) |

- `MemberItem = {id, email, nickname, role: "MEMBER"|"ADMIN", restricted, createdAt}`.
- 운영 Bearer API는 Bearer 회원이 이용 제한이면 401, 제한은 아니지만 `operator=true`가 아니면 403입니다.
- **지급·회수**: `amount` 1~100000 정수, `reason` 앞뒤 공백 제외 1~200자(위반 422 `INVALID_CREDIT_REQUEST`). 지급은 종류 `operator`(소멸은 보상과 같은 월간 초기화)입니다. 회수는 소멸이 가까운 지급분부터 장부 `revoke`(`operator-revoke:<UUID>`)로 남기고 예약 중인 양은 건드리지 않습니다.
- 쓸 수 있는 잔액을 넘는 회수는 409 `CREDIT_INSUFFICIENT`(변경 없음), 없는 회원 404입니다. 사유는 저장하지 않고(활동 기록은 운영 서비스가 남김), 중복 방지 키가 없어 같은 요청을 다시 보내면 다시 반영됩니다([운영 계약](../../docs/design/operations-funnel-credit-contract.md)).
- **묶음 잔액**: `total`은 `GET /api/v1/me/credits`의 `total`과 같은 계산(지급분 − 사용·회수·소멸·예약 중)이고 운영 크레딧 탭의 잔액 열을 채웁니다. 100명 초과는 422 `INVALID_CREDIT_REQUEST`이며, 회원마다 쿼리 3개라 100명이면 약 300개입니다.
- `members/stats`는 운영 대시보드가 읽습니다([DEC-55 계약](../../docs/design/operations-llmops-contract.md)).

## 데이터

Flyway 위치는 `classpath:db/migration/{auth,notification,credit,sample}`이고 버전은 하나의 `flyway_schema_history`에서 전역 순서를 공유합니다.

| 위치 | 버전 | 테이블·내용 |
|---|---|---|
| `auth` | V1~V4, V7, V8, V10 | `auth_member`·`auth_signup_challenge`(V1), `auth_session`·`auth_refresh_token`(V2), `auth_profile_challenge`(V3), 샘플 회원(V4), `auth_withdrawal`(V7), 회원 관리·샘플 관리자(V8), 고전 원작 샘플 소유자 닉네임(V10) |
| `notification` | V5, V6, V11, V15, V16 | `notification`·`notification_preference`(V5), 사건 멱등 키 `source_event_id`(V6), `notification_outbox`(V11), 회차 번호 `target_episode`·묶음 수 `bundled_count`(V15), `notification_push_device`(V16) |
| `credit` | V12~V14 | `credit_grant`·`credit_ledger_entry`(V12), `credit_reservation`·`credit_reservation_line`(V13), 장부 `kind` CHECK에 `revoke` 추가(V14) |
| `sample` | V9 | `infrastructure/sample-data/core`에서 생성한 개발용 샘플 회원(로그인 불가, 있으면 유지) |

- 샘플 관리자는 `admin@example.test / StoryforkDev123!`(V8)입니다. V10은 고전 원작 샘플 소유 계정(`b1b09f26…`) 닉네임이 `운영팀`일 때만 `고전 아카이브`로 바꿉니다.
- 기존 UUID·Flyway SQL 바이트·`flyway_schema_history`는 유지합니다.

## 흐름

### 가입·이메일 인증

```mermaid
sequenceDiagram
  participant W as 웹
  participant C as Core
  participant M as SMTP
  participant D as PostgreSQL
  W->>C: GET /auth/csrf
  W->>C: POST /auth/signup (email, password, nickname)
  C->>M: 인증 메일 (트랜잭션 밖에서 먼저)
  M-->>C: 전송 성공
  C->>D: 가입 후보 저장 (비밀번호·토큰 해시)
  C-->>W: 202
  Note over W: 링크 fragment의 token을 지우고<br/>비밀번호 입력을 기다림
  W->>C: POST /auth/verify-email (token, password)
  C->>D: 회원 생성
  C-->>W: 204 (자동 로그인 없음)
```

### 로그인·refresh 회전

```mermaid
sequenceDiagram
  participant W as 웹
  participant C as Core
  W->>C: POST /auth/login
  C-->>W: accessToken 30분 + refresh_token 쿠키 (세션 14일)
  W->>C: POST /auth/refresh (쿠키)
  C-->>W: 새 accessToken + 회전된 쿠키
  W->>C: POST /auth/refresh (이미 폐기된 쿠키 재사용)
  C->>C: 그 회원의 모든 refresh 세션 폐기 후 커밋
  C-->>W: 401
```

### 알림 SSE·푸시

```mermaid
flowchart LR
  Src["Content·운영·Core Outbox"] -->|"사건 발행"| MQ[("RabbitMQ<br/>storyfork.events")]
  MQ --> L["NoticeEventListener"]
  L -->|"형식 오류·3회 실패"| DLQ[("core.notification.events.dlq")]
  L --> S["NoticeEventService<br/>수신 설정 확인·중복 제거"]
  S --> DB[("notification")]
  DB -->|"커밋 뒤 changed"| SSE["SSE stream<br/>웹이 목록 재조회"]
  DB -->|"커밋 뒤, PUSH_SNS_ENABLED"| P["SnsPushDelivery"]
  P --> SNS["AWS SNS → FCM V1<br/>Android 기기"]
```

- **SSE**: `ready`(연결·재연결 직후)와 `changed`(새 알림 저장 후)만 보내며 내용은 없습니다. 받으면 목록·미읽음 수를 다시 조회합니다. 연결은 10분 뒤 끝나고 20초마다 `:ping`을 보냅니다.
- 전송은 연결별 가상 스레드에서 직렬화하고 대기 신호는 종류별로 병합합니다. 전송이 5초를 넘으면 논리적으로 등록 해제하고 종료 처리를 호출자와 분리합니다. 막힌 Servlet 소켓의 물리적 종료는 보장하지 않아 컨테이너 쓰기 타임아웃이 필요합니다.
- **소비**: 같은 `eventId`는 한 번만 알림이 됩니다. 꺼 둔 분류·없는 회원 사건은 버리고 정상 처리합니다. 형식 위반은 재시도 없이, DB 등 일시 오류는 3회(1s, 2s) 재시도 뒤 DLQ로 보냅니다([알림 사건 계약](../../docs/notification-event-contract.md)).
- **Outbox**: Core 사건(`core.credit.expiring`, `core.member.withdrawal-requested`)은 업무 트랜잭션에서 `notification_outbox`에 기록하고, 발행기가 2초마다 최대 50개를 보내 publisher confirm을 받은 행만 완료로 표시합니다.
- **푸시**: 알림 커밋 뒤 활성 세션의 기기에만 발송합니다. 끌 수 있는 분류는 발송 전 설정을 다시 확인합니다. 메시지는 `summary`와 알림 ID(`noticeId`), 채널 `storyfork`입니다. 비활성 토큰은 해제하고 SNS 실패는 로그만 남기며 알림함·SSE에 영향을 주지 않습니다.
- **기기 한도**: 회원당 활성 기기 10개입니다. 넘치면 가장 오래된 세션의 기기부터 해제하고 등록 요청은 그대로 204입니다. 같은 설치의 재등록은 토큰을 교체하고, 세션이 폐기되면 연결된 기기도 해제됩니다.

## 규칙과 한계

### 가입·메일

- 가입 후보의 비밀번호·토큰은 해시로 저장하고 이메일 인증 전에는 회원을 만들지 않습니다. 링크는 URL fragment로 토큰을 전달합니다.
- 미인증 이메일로 다시 가입하면 비밀번호·닉네임·토큰과 24시간 유효기간을 새 요청으로 교체하고 이전 링크는 무효입니다.
- 이미 가입한 이메일도 새 이메일과 같은 202이고(회원 여부 비노출), 계정·후보 없이 로그인·비밀번호 찾기 안내 메일(인증 링크 없음)만 보냅니다.
- 가입 인증은 최신 토큰과 가입 시 비밀번호가 모두 맞아야 하고, 틀린 비밀번호로는 토큰을 소비하지 않습니다.
- 가입·재발송·비밀번호 찾기 메일은 DB 트랜잭션·행 잠금 밖에서 먼저 보내고 성공한 뒤에만 저장합니다. 메일이 실패하면 아무것도 바뀌지 않고(이전 링크 유지) SMTP가 느려도 DB 커넥션·잠금을 붙잡지 않습니다.
- 재발송은 보내기 전 후보의 비밀번호 해시(가입마다 새로 만듦)를 읽어 두고 저장 시 그대로일 때만 토큰을 바꿉니다. 그사이 같은 주소로 다시 가입하면 그 가입의 링크가 유효합니다.
- 링크 유효기간: 가입 인증 24시간, 비밀번호 재설정·이메일 변경 1시간, 각 1회용입니다. 이메일 변경 확인 화면은 토큰만으로 자동 진행합니다.
- SMTP는 가입 인증·비밀번호 복구·이메일 변경에 씁니다. 운영 SMTP·TLS 정책은 미정입니다.

### 토큰·세션

- access JWT는 30분입니다. refresh는 host-only `refresh_token` 쿠키(HttpOnly, SameSite=Strict, 경로 `/api/v1/auth`)이고 세션은 로그인 시점부터 14일입니다.
- 갱신은 회전하고, 폐기된 토큰을 재사용하면 그 회원의 모든 refresh 세션을 폐기합니다. 폐기는 Service가 커밋한 뒤 Controller가 401로 바꿉니다.
- 발급된 access JWT는 세션 폐기·이용 제한 뒤에도 만료까지 Core 공개 API에 유효합니다.
- 로그인·복구·이메일 변경·refresh 회전·세션 폐기·푸시 기기 등록은 회원 행 `PESSIMISTIC_WRITE` 잠금으로 직렬화합니다. 신규 가입 후보의 최초 삽입 충돌만 새 트랜잭션에서 한 번 재시도합니다.
- 토큰 재사용 기록 정리와 계정별 로그인 실패 제한은 없습니다. 익명 인증 경로 요청 수는 web nginx가 `X-Forwarded-For` 주소별로 제한하고 CloudFront 경유 요청은 엣지 주소별로 집계됩니다([프런트엔드 README](../../frontend/README.md)).

### 이용 제한·탈퇴

- 이용 제한 회원은 로그인 403(`code: "ACCOUNT_RESTRICTED"`, 올바른 비밀번호일 때만)·refresh 401·verify 401로 거절됩니다. 토큰이 남아 있어도 닉네임 변경·이메일 변경 요청을 할 수 없습니다.
- 이메일 링크로 여는 비밀번호 재설정·이메일 변경 확인은 로그인 상태가 아니라 그대로 동작합니다. 제한 회원의 재설정 허용 여부는 정책 미정입니다.
- 탈퇴 요청은 계정 상태와 30일 유예 기한만 기록하고 유예 중 로그인해 복구할 수 있습니다.
- 최종 처리(`app.withdrawal.completion.enabled=true`일 때만): 계정을 "탈퇴한 회원"으로 익명화하고 이메일·비밀번호를 못 쓰게 하며 세션·확인 요청을 지우고 요청을 `COMPLETED`로 바꿉니다. 사유는 남기고 계정을 이용 제한 상태로 바꿔 남은 토큰도 막습니다.
- 실패·미처리 요청은 `retry-delay` 동안 건너뛰어 뒤 요청이 밀리지 않습니다. 그 목록은 메모리에만 있어 재시작하면 비워집니다.
- 완료는 되돌릴 수 없고 Content 작품을 정리하지 않으므로 Content 연동 전에는 켜지 않습니다.
- 미구현: 작품·세계관 숨김·삭제·익명화, 남은 크레딧·결제 내역 처리, 같은 이메일 재가입 정책.

### 알림 분류

| 분류 | 끄기 | 사건 |
|---|---|---|
| `reading`, `creation` | 가능 | 독서·창작 알림 |
| `ai-tool` | 가능 | Content MCP 쓰기의 `content.mcp.world-changed`·`content.mcp.work-changed`(AI가 MCP로 세계관·작품을 바꿈) |
| `result` | 불가 | 운영자 조치 `content.operator.work-restricted`·`work-unrestricted`·`comment-hidden`·`comment-restored`, 운영 경고 `operations.alert.raised`(대상 `alert`) |
| `credit` | 불가 | 크레딧 소멸 예정(Core 생성) |
| `rights-security` | 불가 | 탈퇴 요청(Core 생성) |

- `ai-tool`은 같은 수신자·종류·대상의 읽지 않은 알림이 있으면 새로 만들지 않고 도착 시각을 올린 뒤 변경 신호를 보냅니다. 사건 id는 처음 것 그대로이고 읽거나 삭제한 뒤에는 새로 만듭니다([계약](../../docs/design/mcp-change-notice-contract.md)). `result` 분류는 묶지 않습니다.
- 크레딧 소멸 예정은 매일 00:10 KST에 남은 크레딧이 `lead-time` 안에 소멸하면 소멸 날짜마다 한 번 만듭니다. 탈퇴 요청 알림은 요청과 같은 트랜잭션에서 만듭니다. 둘 다 Outbox를 거칩니다.
- 읽음·삭제는 조건부 UPDATE라 동시 요청이 삭제 표시를 되살리지 않습니다. 알림은 요청한 회원 본인 것만 보입니다.

### 크레딧·AI 속도 제한

- **AI 속도 제한**(`AiRateLimitService`, F-CRD-05): `tryAcquire(memberId, tokens)`가 토큰 버킷으로 회원별·플랫폼 전체의 분당 요청·토큰 수를 함께 확인해 모두 통과하면 가져가고, 하나라도 모자라면 아무것도 가져가지 않고 `retryAfter`를 돌려줍니다. 플랜이 없어 모든 회원에게 같은 한도를 씁니다.
- 버킷 상태는 인스턴스 메모리에만 있어 재시작하면 초기화되고 인스턴스마다 따로 적용됩니다. AI 요청 토큰 수 산정 방식은 미정입니다.
- **예약·정산**(`CreditReservationService`): `reserve`가 상한만큼 지급분을 소멸 빠른 순으로 잡고, `settle`이 실제 사용량(상한 이하)만 차감하고 나머지를 돌려주며, `release`는 전부 돌려줍니다. 예약된 양은 잔액에서 빠지고 예약 중에는 소멸하지 않습니다. 작업 식별자 계약(#54)은 미정입니다.
- 예약을 닫는 것은 호출자 몫입니다. 비정상 종료로 남은 예약은 `CreditReservationCleanupJob`이 `timeout`보다 오래된 `RESERVED`를 차감 없이 해제합니다. 해제된 예약은 정산할 수 없어 기준은 AI 작업 최대 실행 시간보다 길어야 하고, 그 값이 미정이라 기본은 꺼져 있습니다.

### 단일 인스턴스 전제

SSE 연결 목록, AI 속도 제한 버킷, 탈퇴 처리 건너뛰기 목록, Outbox 발행은 Core 한 대를 전제로 합니다. 여러 대로 늘리면 인스턴스 간 신호 전달이 필요합니다.

## 오류

| AI Health 실패 | HTTP | 공개 code |
|---|---:|---|
| 연결 불가 또는 AI의 503 | 503 | `AI_SERVICE_UNAVAILABLE` |
| 연결·읽기 시간 초과 | 504 | `AI_SERVICE_TIMEOUT` |
| 잘못된 JSON·빈 body·계약 위반 | 502 | `AI_SERVICE_INVALID_RESPONSE` |
| 예상하지 않은 HTTP 상태 | 502 | `AI_SERVICE_UPSTREAM_ERROR` |

| 인증 실패 | HTTP |
|---|---|
| 로그인 자격 증명 불일치 | 401 |
| 이용 제한 회원의 로그인(올바른 비밀번호) | 403, `code: "ACCOUNT_RESTRICTED"` (그 밖의 403·오류는 상태만) |
| 가입 메일 전송 장애 | 503 (새 이메일과 같음) |
| 같은 새 이메일의 첫 가입 요청이 동시에 겹쳐 충돌 반복 | 409 |
| 가입 인증 시 같은 이메일 회원이 이미 있음 | 409 (`code` 없음) |
| 가입 인증 토큰·비밀번호 불일치, 만료·사용 완료 | 400 |

- 내부 URL·응답 원문·예외 메시지를 공개하지 않고 외부 실패를 성공으로 숨기지 않습니다.
- 열거 방지 한계: 가입 응답 시간 차이는 막지 않습니다. 재발송은 일반화된 202지만 메일 장애 시 기존 후보 여부에 따라 응답이 달라질 수 있습니다.

## 검증

- 로컬은 `unitTest --tests ...`로 변경 범위의 순수 단위만 실행합니다. Spring context·HTTP·DB·전체 suite·빌드는 CI가 실행합니다([공통 검증](../../docs/development.md#검증)).
- `build.gradle`의 `integrationTestClasses`는 `unitTest`에서 빼고 `integrationTest`에만 넣어 중복 실행하지 않습니다. `AiServiceClientPropertiesTest`처럼 context가 섞인 클래스도 통합이며, 새 Spring/HTTP/DB 테스트는 분류 목록을 갱신합니다.
- CI는 이 디렉터리에서 `./gradlew unitTest --no-daemon --tests 'ai.storyfork.core.auth.*'`와 `./gradlew integrationTest --no-daemon --tests ...`를 직접 호출합니다(별도 runner·shell wrapper 없음).
- Core 기능 필터는 auth/health이고 공통·설정·의존성·미등록 경로는 전체로 확장합니다. Auth runtime 변경은 Content/web 소비자와 시스템 시나리오도 선택합니다. 이전된 콘텐츠 테스트는 Content job에서 실행합니다.
- 통합은 임시 PostgreSQL·Mailpit에서 Auth Flyway·내부 보안을 확인하며 `AUTH_INTEGRATION_TEST=true`·`AUTH_MAILPIT_API`를 설정합니다. 그 뒤 관련 HTTP 시스템 시나리오가 CI Compose에서 실행됩니다.
- 회차별 초안·수동 버전·복원 API와 저장 실패 경계는 [이슈 #50 대응](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/issue-50-alignment.md)을 봅니다.

---

아래 절은 Content가 실행하는 첨부·WorldStudio 계약입니다. 다른 문서의 링크 호환을 위해 이 위치에 둡니다. Content의 업무 마이그레이션(`content_schema_history`)과 콘텐츠 Controller/Service/JPA 계약은 [Content](../content-service/README.md)가 정본이며, Content 쪽 재작성은 Auth 이력에 적용하지 않습니다.

## 설정 이미지·일반 파일 (#87)

첨부는 항상 켜져 있습니다. 공식 AWS SDK v2만 쓰며 AWS 버킷 생성·공개 ACL·presigned URL·외부 URL 다운로드는 하지 않습니다.

| 환경 | 저장소 |
|---|---|
| local·개발 배포 | Compose의 소스 빌드 MinIO. 버킷은 Content 시작 시 생성, endpoint override·path-style |
| 실제 배포 | 미리 만든 **비공개** AWS S3 버킷 |

| 설정 | 의미 |
|---|---|
| `ATTACHMENT_S3_ENDPOINT` | 비우면 일반 AWS S3 endpoint |
| `ATTACHMENT_S3_REGION` | 기본 `us-east-1`, 없으면 `AWS_REGION` |
| `ATTACHMENT_S3_BUCKET` | 버킷 이름. 자격은 SDK 기본 체인(환경변수, profile, workload role) |

기준 경로: `/api/v1/works/{workId}/settings/{settingId}/attachments` (`{settingId}`는 `setting_document`의 논리 ID)

| 메서드·하위 경로 | 요청 → 응답 |
|---|---|
| `POST` | `multipart/form-data`의 `file`(AttachmentUploadRequest) → 201 AttachmentResponse |
| `GET` | 200 `{"attachments":[AttachmentResponse,…]}` |
| `GET /{attachmentId}` | 200 AttachmentResponse |
| `GET /{attachmentId}/content` | 200 원본 바이트. 항상 `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store` |
| `PUT /{attachmentId}` | `file`로 교체(ID 유지) → 200 AttachmentResponse |
| `DELETE /{attachmentId}` | 파일·참조 삭제, 204 |

- AttachmentResponse는 `id`, `filename`, `mediaType`, `kind`(`IMAGE`/`FILE`), `byteSize`, `createdAt`, `url`만 노출합니다. `url`은 위 인증 API의 상대 content 경로이고 object key·내부 endpoint·bucket·자격증명은 노출하지 않습니다.
- 이미지와 일반 파일은 같은 CRUD를 쓰고 확장자와 실제 내용으로 분류합니다. 모든 변경은 CSRF 쿠키와 `X-CSRF-TOKEN`이 필요합니다.
- **인가**: 작품과 로컬 세계관의 소유자가 JWT Principal과 같아야 합니다. Content가 로컬 세계관 ID를 작품 ID로 만드는 규칙을 조회에 재사용합니다.
- **following Fork는 원본 첨부를 볼 수 없고** 독립 후에도 자동 복사하지 않습니다. 설정 public 표시·작품 발행·이미지 URL을 안다는 것은 접근 권한이 아닙니다.
- 응답: 타인·없는 작품/설정/첨부·다른 설정의 첨부 ID는 같은 404, 미인증 401, CSRF·허용 안 된 origin 403입니다. 인증/CSRF 오류는 기존 Security 형식입니다.
- 미구현: 설정 첨부의 공개·회차별 배포, 과거 파일 복원, 프로필·AI 연계. 표지·원고 이미지는 [#92](#작품-표지원고-이미지-92)로 따로 관리합니다.

### 세계관 카드 첨부 (#735)

옛 작품 설정 문서가 없는 새 작품도 참고 파일·설정 이미지를 붙이도록 같은 첨부를 WorldStudio 설정 카드에 둡니다([DEC-39](../../docs/design/decisions.md)).

| 항목 | 내용 |
|---|---|
| 기준 경로 | `/api/v1/world-studios/{worldId}/cards/{cardId}/attachments` |
| 같은 점 | 하위 경로·요청·응답·허용 형식·10 MiB 한도·카드마다 이미지 10개·참고 파일 30개·교체/삭제 복원·오류 코드 (같은 `AttachmentService`를 `card = true`로 재사용) |
| 다른 점 | `AttachmentResponse.url`이 `/api/v1/world-studios/{worldId}/cards/{cardId}/attachments/{attachmentId}/content` |
| 인가 | 세계관 소유자만 올리고 보고 받음. 운영자는 GET·HEAD 열람만(`StudioWorldRepository.lockAccessible`) |
| 저장 | `setting_attachment`가 `setting_document_id` 또는 `world_card_id` 중 정확히 하나를 가리킴(DB CHECK, `db/migration/settingattachment/V2`, V1 바이트 유지) |

- 남의·소프트 삭제한 세계관, 지운 카드(`lifecycle=removed`), 초안에 없는 카드, 다른 세계관의 카드, UUID가 아닌 ID는 모두 같은 404 `ATTACHMENT_NOT_FOUND`이고 객체 저장소에 닿기 전에 막힙니다(미인증 401은 그대로).
- `CardAttachmentService`가 WorldStudio 트랜잭션(`WorldStudioService.hasCard`)에서 소유·카드를 먼저 확인한 뒤 첨부 트랜잭션을 엽니다(겹치지 않음). 세계관 쪽 DB 실패는 503 `ATTACHMENT_DATABASE_FAILURE`입니다.
- 카드는 `worldstudio` 스키마·별도 Flyway 이력이라 FK가 없고 서비스가 확인합니다. 확인과 저장 사이에 카드를 지우거나 카드를 초안에서 뺀 뒤에는 읽을 수 없는 행·객체가 남을 수 있습니다(자동 정리 없음, 운영자 몫).
- **싣지 않는 곳**: 소유자 전용이라 공개 세계관·독자 설정 위키·Fork 이어받기·설정 가져오기·Fork 독립 복사 응답에 첨부 필드가 없고 Fork는 원본 카드 첨부를 보지 못합니다. 카드 대표 이미지(#401, `world-card-images`)는 별개 기능입니다.
- **옛 작품 설정 첨부는 그대로**: 옛 설정이 있는 15개 작품의 첨부는 옮기지 않고 옛 경로·옛 화면(`/content` 세계관·설정집 탭의 `설정 첨부` 카드)에서 보이고 받습니다. 새 업로드 대상만 카드가 늘었습니다.
- **공개 진입점**: `/api/v1/world-studios/` 접두는 Content로 가고, 그 위치의 `client_max_body_size`는 11m입니다(`frontend/nginx.conf`·`infrastructure/nginx.dev.conf`, `test_ci.py`가 고정).

### 보수적인 기술 제한 (요금·업무 저장 한도 정책이 아님)

| 대상 | 제한 |
|---|---|
| 모든 파일 | 비어 있지 않은 **10 MiB 이하**, multipart envelope 11 MiB |
| 이미지 | **PNG, JPEG**만. 확장자·MIME·시그니처/종료·실제 디코딩 검사. 디코딩 전 가로·세로 각 4,096 이하, 총 16,000,000 pixels 이하. SVG·GIF·WebP·실행형 미지원 |
| 일반 파일 | UTF-8 **TXT/MD/CSV**, header/EOF를 확인한 **PDF**. 텍스트의 잘못된 UTF-8·NUL/제어문자 거절. 브라우저 inline으로 보내지 않음 |
| 파일명 | 120자 이하의 문자·숫자·공백·`_().-`. 경로 구분자·`..`·선행 점·양끝 공백·제어/방향 전환 문자 거절. 원래 이름을 저장소 key로 쓰지 않음 |
| MIME | 검증된 형식·`application/octet-stream`·미지정만. MD `text/x-markdown`, CSV `application/vnd.ms-excel` 별칭과 charset 매개변수는 정규화. 확장자·바이트 검증은 생략하지 않음 |
| 개수 | 설정·카드마다 이미지 **10개**, 일반 파일 **30개**(NV-11, 넘으면 409 `ATTACHMENT_FILE_LIMIT`) |

- PDF 파싱·악성코드 검사·스크립트 제거·OCR은 하지 않아 PDF 내부 안전성을 보장하지 않습니다.
- 이미지 10개는 JPA `PESSIMISTIC_WRITE` 설정 행 잠금과 트랜잭션 내 count로 동시 요청에도 지킵니다. 일반 파일에는 이미지 디코딩·10개 한도를 적용하지 않습니다.
- 교체는 종류가 바뀔 때만 개수가 늘어납니다: `FILE→IMAGE`는 이미지 한도, `IMAGE→FILE`은 파일 한도를 검사하고 같은 종류끼리는 검사하지 않습니다.
- 회원 전체 저장량 한도는 없습니다(`STORAGE_QUOTA`는 MVP 이후, 정책 미정). 설정·카드가 늘면 회원 합계는 계속 늘 수 있습니다.
- 같은 설정의 조회·변경은 저장소 I/O까지 잠금을 유지합니다. 초기 트래픽용 단순성 선택이며 고부하 성능 보장은 아닙니다.

| 첨부 오류 | HTTP | code |
|---|---:|---|
| 형식·입력 오류 | 422 | `ATTACHMENT_INVALID` |
| 용량 초과 | 413 | `ATTACHMENT_TOO_LARGE` |
| 이미지·파일 개수 한도 | 409 | `ATTACHMENT_IMAGE_LIMIT` / `ATTACHMENT_FILE_LIMIT` |
| 없음·권한 없음 | 404 | `ATTACHMENT_NOT_FOUND` |
| 저장소·DB 실패 | 503 | `ATTACHMENT_STORAGE_FAILURE` / `ATTACHMENT_DATABASE_FAILURE` |
| 복원 실패 | 503 | `ATTACHMENT_RECOVERY_REQUIRED` |

오류 DTO는 `{"code":"ATTACHMENT_…","detail":"고정 안전 문구"}`이며 예외·SQL·저장소 원문을 노출하지 않습니다.

### DB·파일 실패 경계

- 구조는 `attachment/controller → AttachmentService → JpaRepository / AttachmentStorageClient`입니다. DTO는 `attachment/service/dto`, 저장소 전용 DTO는 `attachment/client/dto`입니다.
- Content 안의 별도 attachment JPA·bounded pool을 쓰고 직접 SQL 영속성은 추가하지 않습니다. `db/migration/settingattachment`/`setting_attachment_schema_history`와 이미지 leaf/history의 SQL 바이트는 보존합니다.
- Compose는 Core Auth Health → Content 업무 migration → 첨부 EntityManager 순서로 시작합니다. 첨부 설정은 Auth를 호출·스캔하지 않고 Auth SQL과 `flyway_schema_history`는 Core만 소유합니다.

```mermaid
flowchart TD
  A["교체·삭제 요청"] --> B["새 UUID object 업로드<br/>(교체만)"]
  B --> C["기존 바이트를 메모리에 보관"]
  C --> D["DB flush"]
  D --> E["기존 object 삭제"]
  E --> F["commit"]
  E -->|"삭제 실패"| R["rollback + 기존 object 복원"]
  F -->|"commit 실패"| R
  R -->|"복원도 실패"| X["503 ATTACHMENT_RECOVERY_REQUIRED<br/>운영자 대조·복구"]
```

- 저장소 삭제 실패(서버 반영 후 응답 유실 포함)나 commit 실패는 rollback하고 기존 object를 복원합니다. 일반적인 실패에서는 기존 참조와 다운로드를 유지하고 실패를 성공으로 숨기지 않습니다.
- **DB와 S3는 원자적이지 않습니다.** 프로세스 종료·동시 저장소 장애로 복원이 실패하면 위 503입니다. commit 응답 유실 시 성공 여부를 단정할 수 없어 새 object도 지우지 않습니다.
- 실패 업로드·DB 실패 뒤 미참조 object가 남을 수 있습니다. 자동 정리 worker·outbox·버전 복원은 없어 운영자가 DB object key와 버킷을 대조합니다.
- 부팅 시 버킷 연결을 가정하지 않으며 없거나 접근할 수 없는 버킷은 실제 요청 시 503입니다.

### 선택 검증

```bash
# backend/content-service에서 로컬 선택 순수 단위만
./gradlew unitTest --tests 'ai.storyfork.content.attachment.AttachmentServiceTest' --tests 'ai.storyfork.content.attachment.CardAttachmentServiceTest' --tests 'ai.storyfork.content.attachment.AttachmentUploadHelperTest' --no-daemon
# CI 형식(로컬 자동 검증 목록 아님)
./gradlew integrationTest --tests 'ai.storyfork.content.attachment.*' --no-daemon
```

| 테스트 | 계층·자원 |
|---|---|
| `AttachmentStorageClientTest`(대역 HTTP), `AttachmentMigrationLocationTest`(H2/Flyway) | 통합 |
| `AttachmentConfigTest` | Spring·실제 DB |
| `SettingAttachmentHttpTest` | HTTP·실제 DB·MinIO. DB flush/deferred commit 실패와 저장소 응답 유실의 보상 동작 포함, 그 밖의 lifecycle은 실제 MinIO |
| `world/CardAttachmentHttpIntegrationTest` | 카드 첨부 HTTP·DB(CHECK 포함), 객체 저장소 대역, CI 전용 |

- 설정·HTTP 검사는 `TEST_ATTACHMENT_DATABASE_URL`이 있을 때만 켜집니다. 격리 DB 사용자는 `content_test`/빈 비밀번호이고 공유 DB에서는 실행하지 않습니다.
- HTTP 검사는 `TEST_ATTACHMENT_S3_ENDPOINT`와 테스트 AWS credentials가 필요하고 전용 `issue87-test` 비공개 버킷을 만듭니다.
- CI Content 서비스 job(통합 단계)이 임시 MinIO(`127.0.0.1:19087`)와 전용 `attachment_test` DB를 띄우고 `TEST_ATTACHMENT_*`를 설정합니다.

## WorldStudio 개발 배포 명령

- **Content 이미지**의 Boot `PropertiesLauncher`로 `ai.storyfork.content.world.migration.WorldStudioMigration` main을 실행합니다. Auth/Content context 없이 독립 Flyway migrate·validate를 합니다.
- 같은 DB를 `DATABASE_URL/USER/PASSWORD`로 받고 별도 DB·계정·풀은 없습니다. 기본 비활성이며 정확한 대상 allowlist·백업 복원 기록과 Content 전환 승인이 필요합니다.
- CD는 ingress·구 writer를 멈춘 뒤 명령 성공을 확인하고 새 앱을 시작하며, 실패 시 자동 rollback하지 않습니다.
- WorldStudio는 [Content의 migration 계약](../content-service/src/main/resources/db/migration/worldstudio/README.md)을 따르고 같은 `contentDataSource`와 studio 전용 EntityManager/TransactionManager로 validate합니다. Core Auth 스캔·기본 영속성 단위와 공유하지 않고 V1 SQL·독립 history는 보존합니다.
- Content `world.entity`·`world.repository`와 WorldStudio `world.studio.entity`·`world.studio.repository`는 별도 JPA 스캔 범위입니다. `WorldRepository`(String)와 `StudioWorldRepository`(UUID)를 구분하며 WorldStudio 비활성 시 Content에 독립 스키마를 요구하지 않습니다.
- 자격증명·운영자 절차는 [WorldStudio 배포 문서](../../docs/deployment/worldstudio-v1-rollout.md)를 봅니다.

## 작품 표지·원고 이미지 (#92)

> 회차 이미지 목록·대체 텍스트(`content_image.alt_text`, contentimage V2)·공개 대체 텍스트 조회는 [원고 가져오기·내보내기 계약](../../docs/design/manuscript-import-export-contract.md) 5절을 따릅니다.

기존 비공개 S3 client·바이트 검증·인증/CSRF·bounded attachment pool을 재사용하고 `attachment/controller → AttachmentService → JPA repository / AttachmentStorageClient`가 파일 정본을 소유합니다. `content_image`의 회차 0은 작품당 표지 하나, 양수는 회차 이미지이고 Flyway는 `db/migration/contentimage` / `content_image_schema_history`입니다.

| 메서드·경로 (`/api/v1` 기준) | 인증 | 요청·응답 |
|---|---|---|
| `GET /works/{workId}/cover` | 소유자 | 표지 metadata 200 AttachmentResponse, 없음 404 |
| `PUT /works/{workId}/cover` | 소유자 | multipart `file`, 생성·교체 200 AttachmentResponse |
| `DELETE /works/{workId}/cover` | 소유자 | 현재 표지 참조 삭제 204 |
| `GET /works/{workId}/cover/content` | 소유자 | 이미지 bytes |
| `GET /public/works/{workId}/cover/content` | 없음 | 공개 작품만 bytes |
| `POST /works/{workId}/episodes/{number}/images` | 소유자 | 수정 가능한 회차에 multipart `file`, 201 AttachmentResponse |
| `GET /works/{workId}/episodes/{number}/images/{imageId}/content` | 소유자 | 회차 이미지 bytes. inherited 회차는 고정된 원고에 포함된 참조만 |
| `GET /public/works/{workId}/episodes/{number}/images/{imageId}/content` | 없음 | 정확한 공개 회차 원고에 포함된 참조만 bytes |

- 표지·본문은 PNG/JPEG와 위 10 MiB·픽셀·파일명 검증을 적용합니다. 응답 URL은 공개 상대 경로이고 다운로드는 `private, no-store`, `nosniff`, 검증된 image MIME·inline disposition입니다.
- 오류: 타인·다른 회차·없음 404, 미인증 401, CSRF 403, 파일 검증 422/413, 회차 이미지 10개 초과 409, 저장소·DB 실패 503입니다. 작품 행 잠금으로 표지 변경·회차 이미지 한도를 직렬화합니다.
- **원고 marker**: 본문 문자열의 삽입 위치에 `[[image:<UUID>]]`를 저장합니다. 같은 작품·회차에 올린 참조만 저장하고 `data:image` 본문은 거절합니다. 초안·불변 버전·복원·발행은 기존 계약입니다.
- 이미지 bytes는 불변이라 교체·삭제 API가 없고, marker를 지워도 과거 버전의 bytes는 남습니다. **회차당 10개는 현재 참조 수가 아니라 업로드해 보존하는 원본 총수**이며 marker 삭제로 자리가 돌아오지 않습니다.
- 기존 Fork의 기준 원고 접근만 재사용하고 새 설정 첨부 공유·발행 정책은 없습니다.
- **표지 교체·삭제**: 새 비공개 UUID object를 올리고 DB 참조를 바꾼 **commit 뒤에** 이전 object를 지웁니다(NV-11). object 삭제 실패는 성공으로 두고 로그만 남기며, commit 실패·모호한 결과면 이전 object를 지우지 않아 어느 쪽 참조도 잃지 않습니다.
- 남은 object와 실패 업로드의 미참조 object는 자동 정리가 없어 운영자가 DB key와 비공개 버킷을 대조합니다. DB/S3 분산 원자성·저장 비용·운영 삭제 정책은 보장하지 않습니다.
- **화면 사용처**: `/content` 작품 생성의 선택 표지, 표지 관리, 설정 첨부 CRUD, `/studio/{UUID}` 커서 위치 본문 이미지. 생성 후 표지 실패는 작품을 유지해 중복 생성 없이 재시도합니다. 취소·응답 유실은 서버 미처리를 보장하지 않아 새로고침으로 확인합니다.
- 브라우저는 인증 bytes를 Blob URL로 표시하고 교체·이탈 시 해제합니다. TXT 내보내기는 이미지·marker 없는 텍스트이고 EPUB은 없습니다.
