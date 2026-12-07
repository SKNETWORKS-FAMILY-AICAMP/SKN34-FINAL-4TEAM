# STORYFORK Core Service (현재 모듈: `core-service`)

Spring Boot·Kotlin의 Auth·세션·Health API와 Content 전용 내부 인증 확인을 제공합니다. 기존 콘텐츠·첨부·WorldStudio 코드/테스트는 [Content Service](../content-service/README.md)로 추출했습니다. hosted CI·실제 DB 전환·배포는 대기입니다. 실제 약관·동의·탈퇴 최종 처리(콘텐츠 삭제·익명화)·그래프 DB·크레딧은 미구현이며 운영 가입용이 아닙니다.

## 목표 소유권과 현재 모듈 (DEC-41)

[4개 서비스 경계](../../docs/design/service-boundaries.md)의 Core 정본은 회원·인증·세션·크레딧·정산·회원 알림입니다. 작품·세계관·회차·원고·버전·Fork·발행·독서·검색·작품 피드백·첨부와 콘텐츠 인가는 별도 Kotlin/Spring Boot 콘텐츠 앱으로 이전할 대상입니다. 문의·공지·이벤트·신고 사건·소명·운영 결정·감사·작업 감시는 별도 Kotlin/Spring Boot 운영 앱, 모델 실행은 Python AI 앱의 책임입니다. 운영 결정에 따른 회원 제한은 Core, 콘텐츠 제한은 콘텐츠 서비스가 실제 적용합니다.

Core 8080·Content 8081·운영 8082는 별도 DB와 자기 writer·Entity/Repository·migration을 사용합니다. local/dev/demo는 PostgreSQL 인스턴스 하나, prod는 서비스별 인스턴스입니다([설정](../../infrastructure/README.md#시작과-설정)). 기존 works URL은 공개 진입점에서 Content로 보내며 Core는 중계하지 않습니다. 아래 첨부 #87/#92 계약은 기존 문서 링크 호환을 위해 보존하지만 실행 소유자는 Content입니다. 기존 데이터 이관·실제 DB 전환은 수행하지 않았고 Auth SQL은 유지합니다.

LLMOps 정본은 self-host Langfuse이고 운영 화면이 프로젝트 API 키로 Langfuse Public API를 중계·집계해 보입니다([DEC-55 계약](../../docs/design/operations-llmops-contract.md)). Core는 운영 대시보드용 회원 통계(`GET /internal/v1/members/stats`)와 운영 경고 알림 수신만 맡고 LLMOps 기능을 재구현하지 않습니다. 업무별 정기 작업은 소유 서비스가 실행하고 운영은 감시·재실행 요청을 담당합니다.

## 공개 계약

| 경로 | 성공 JSON |
|---|---|
| `GET /api/v1/health` | `{"status":"up","service":"storyfork-core-service"}` |
| `GET /api/v1/health/ai-service` | `{"status":"up","service":"storyfork-ai-service"}` |

자체 Health는 AI 장애와 무관합니다. AI Health는 내부 `/internal/v1/health`의 상태와 서비스명을
정확히 검증합니다. OpenAI 인증이나 모델 호출을 검증하지 않습니다. 콘텐츠 API는 별도로 활성화합니다.

`GET /api/v1/auth/csrf`에서 토큰과 쿠키를 받은 뒤 `X-CSRF-TOKEN`을 보내 모든 변경 요청을 호출합니다. 인증 링크는 URL fragment로 토큰을 전달합니다. 가입 후보의 비밀번호와 토큰은 PostgreSQL에 해시로 저장하며 이메일 인증 전 회원을 생성하지 않습니다. 미인증 이메일로 다시 가입하면 비밀번호·닉네임·토큰과 24시간 유효기간을 새 요청으로 교체하고 이전 링크는 무효화합니다. 이미 가입한 회원의 이메일로 가입을 요청해도 새 이메일과 같은 202를 돌려주고(응답으로 회원 여부를 알리지 않습니다), 계정과 가입 후보는 만들지 않은 채 로그인·비밀번호 찾기를 안내하는 메일(인증 링크 없음)만 그 주소로 보냅니다. 메일 전송 장애는 새 이메일과 같은 503이고 응답 시간 차이는 막지 않으며, 같은 새 이메일의 첫 가입 요청이 동시에 겹쳐 충돌을 반복하면 409입니다. 가입 인증에서 같은 이메일 회원이 이미 있어 회원을 만들지 못할 때는 409(별도 `code` 없음)이고, 토큰·비밀번호 불일치와 만료·사용 완료는 400입니다. 가입 인증은 최신 토큰과 가입 시 정한 비밀번호가 모두 일치해야 하며, 잘못된 비밀번호로는 토큰을 소비하지 않습니다. 인증 성공 후 자동 로그인하지 않습니다. 재발송은 일반화된 202를 반환하지만 메일 전송 장애 시 기존 후보 여부에 따라 응답이 달라질 수 있어 열거 방지의 한계가 있습니다.

| 메서드·경로 | 요청·성공 동작 |
|---|---|
| `GET /api/v1/auth/csrf` | `{"csrfToken":"…"}`와 CSRF 쿠키, 200 |
| `POST /api/v1/auth/signup` | `email`, `password`, `nickname`; 가입 후보 저장·메일 발송, 202(이미 가입한 이메일도 202, 안내 메일만 발송) |
| `POST /api/v1/auth/resend-verification` | `email`; 가입 인증 메일 재발송 요청, 202 |
| `POST /api/v1/auth/verify-email` | `token`, 가입 시 정한 `password`; 회원 생성, 204 |
| `POST /api/v1/auth/login` | `email`, `password`; `accessToken`·`user` JSON 및 `refresh_token` 쿠키, 200. 자격 증명 불일치 401. 이용 제한 회원은 올바른 비밀번호일 때만 403 `application/problem+json` 본문에 `code: "ACCOUNT_RESTRICTED"`를 담는다(그 밖의 403·오류는 상태만) |
| `POST /api/v1/auth/refresh` | `refresh_token` 쿠키, 선택적 `X-Auth-User` 회원 UUID; 회전된 쿠키와 `accessToken`·`user` JSON, 200 |
| `POST /api/v1/auth/logout` | `refresh_token` 쿠키, 선택적 `X-Auth-User` 회원 UUID; 세션 폐기·쿠키 삭제, 204 |
| `GET /api/v1/auth/sessions` | Bearer 인증(현재 세션 판별에는 선택적 `refresh_token` 쿠키); `{"sessions":[{"id","deviceLabel","createdAt","current"}]}`, 200 |
| `DELETE /api/v1/auth/sessions/{id}` | Bearer 인증과 세션 UUID; 해당 세션 폐기, 204 |
| `POST /api/v1/auth/logout-all` | Bearer 인증(요청 회원 소유 쿠키가 있으면 삭제); 모든 refresh 세션 폐기, 204 |
| `POST /api/v1/auth/forgot-password` | `email`; 비밀번호 재설정 메일 요청, 일반화된 202 |
| `POST /api/v1/auth/reset-password` | `token`, `newPassword`; 비밀번호 변경·모든 refresh 세션 폐기, 204 |
| `POST /api/v1/auth/verify-email-change` | `token`만으로 이메일 변경 확정, 204 |
| `GET /api/v1/me` | Bearer 인증; 현재 회원 정보, 200 |
| `PATCH /api/v1/me` | Bearer 인증과 `nickname`; 변경한 회원 정보, 200 |
| `POST /api/v1/me/email-change` | Bearer 인증과 새 `email`; 변경 확인 메일 요청, 202 |
| `GET /api/v1/me/notifications` | Bearer 인증, 선택 `cursor`·`limit`(1~50, 기본 20); 본인 알림 최신순 `{"items":[…],"nextCursor"}`, 200. 항목은 `id`·`kind`·`summary`·`targetType`·`targetId`·`createdAt`·`read`·`targetEpisode`(회차 단위 알림의 회차 번호, 없으면 `null`, #941) |
| `GET /api/v1/me/notifications/{id}` | Bearer 인증; 알림 하나(읽음 처리는 하지 않음), 타인·삭제된 알림·UUID가 아닌 id는 404 |
| `GET /api/v1/me/notifications/groups` | Bearer 인증, 선택 `limit`(1~50, 기본 20); 같은 종류·대상(`kind`·`targetType`·`targetId`) 알림 묶음 `{"items":[{"kind","targetType","targetId","count","unreadCount","latestAt","latestSummary"}]}`을 최근 도착순으로, 200. 대상이 없는 알림은 묶지 않으며 페이지 넘김은 아직 없음. 묶음 표시 기준 시간은 UC-27에서 미정이라 시간 제한 없이 묶음 |
| `GET /api/v1/me/notifications/groups/items` | Bearer 인증과 `kind`·`targetType`·`targetId`, 선택 `limit`(1~50, 기본 20); 그 묶음의 개별 알림 최신순 `{"items":[…],"nextCursor":null}`, 200. 묶음이 `limit`보다 크면 최신 `limit`개만 반환하고 나머지는 이 API로 볼 수 없음(페이지 넘김은 아직 없음). 누락·잘못된 limit·알 수 없는 `kind`는 400 |
| `GET /api/v1/me/notifications/unread-count` | Bearer 인증; 삭제하지 않은 미읽음 수 `{"count":N}`, 200 |
| `PATCH /api/v1/me/notifications/{id}/read` | Bearer 인증; 읽음 처리(반복 호출도 204), 타인·삭제된 알림 404 |
| `POST /api/v1/me/notifications/read-all` | Bearer 인증과 `upTo`; 그 시각 이전 도착분만 읽음, 204 |
| `DELETE /api/v1/me/notifications/{id}` | Bearer 인증; 삭제 표시(행 보존, 반복 호출도 204), 타인 알림 404 |
| `GET /api/v1/me/notifications/stream` | Bearer 인증; SSE(`text/event-stream`). `ready`(연결·재연결 직후)와 `changed`(새 알림 저장 후)만 보내며 내용은 없음. 받으면 목록·미읽음 수를 다시 조회. 연결은 10분 뒤 끝나고 20초마다 `:ping`을 보냄 |
| `GET /api/v1/me/notification-preferences` | Bearer 인증; 분류별 `{"items":[{"kind","enabled","mutable"}]}`, 200 |
| `PUT /api/v1/me/notification-preferences` | Bearer 인증과 `items`; 읽기(`reading`)·창작(`creation`)·AI·외부 도구 변경(`ai-tool`)만 변경, 그 외 분류 끄기·알 수 없는 분류·중복은 400 |
| `GET /api/v1/me/credits` | Bearer 인증; 사용 가능한 크레딧 합계와 지급분별 남은 양·소멸 예정(소멸이 빠른 순) `{"total","items":[{"kind","remaining","expiresAt"}]}`, 200 |
| `GET /api/v1/me/credits/history` | Bearer 인증; 본인의 지급·사용·회수·소멸 내역 최신순 `{"items":[{"type":"grant"\|"spend"\|"revoke"\|"expire","kind","amount","occurredAt"}]}`, 200. `revoke`는 운영자 회수이고 `kind`는 회수된 지급분의 종류(운영자 지급분은 `operator`)다 |
| `POST /api/v1/me/withdrawal` | Bearer 인증과 현재 `password`, 선택 `reason`(300자 이하); 30일 유예 탈퇴 요청·모든 refresh 세션 폐기, 202. 비밀번호 불일치 403, 이미 진행 중 409 |
| `GET /api/v1/me/withdrawal` | Bearer 인증; 진행 중이면 `{"status":"PENDING","requestedAt","dueAt"}`, 없으면 `{"status":"NONE"}`, 200 |
| `DELETE /api/v1/me/withdrawal` | Bearer 인증; 유예 중인 탈퇴 요청 취소(복구), 204. 진행 중인 요청이 없으면 404, 유예 기한이 지난 요청은 복구할 수 없어 409 |

AI 요청 속도 제한(F-CRD-05)은 `AiRateLimitService`(내부 서비스, HTTP 엔드포인트 없음)가 토큰 버킷으로 맡습니다. `tryAcquire(memberId, tokens)`가 회원별 분당 요청 수·토큰 수와 플랫폼 전체 분당 요청 수·토큰 수를 함께 확인해 모두 통과하면 한도를 가져가고, 하나라도 모자라면 아무것도 가져가지 않은 채 다시 시도할 시점(`retryAfter`)을 돌려줍니다. 한도 값은 `app.ai-rate-limit.user-requests-per-minute`(기본 20)·`user-tokens-per-minute`(60000)·`platform-requests-per-minute`(300)·`platform-tokens-per-minute`(600000)로 바꿀 수 있으며, 기본값은 임시입니다. 플랜별 한도는 플랜이 정해지지 않아 모든 회원에게 같은 값을 씁니다. 버킷 상태는 Core 인스턴스 메모리에만 있어서 재시작하면 초기화되고, 인스턴스를 여러 개로 늘리면 인스턴스마다 따로 적용되므로 단일 Core 인스턴스를 전제로 합니다. 아직 호출하는 쪽이 없고 AI 요청 토큰 수 산정 방식은 정해지지 않았습니다.

AI 작업용 크레딧 예약·정산은 `CreditReservationService`(내부 서비스, HTTP 엔드포인트 없음)가 맡습니다. `reserve`가 상한만큼 지급분을 소멸이 빠른 순으로 잡아 두고, `settle`이 실제 사용량(상한 이하)만 차감하고 나머지를 돌려주며, `release`는 차감 없이 전부 돌려줍니다. 같은 `operationKey`로 다시 호출해도 한 번만 반영됩니다. 예약된 양은 잔액 합계와 지급분별 남은 양에서 빠지고, 예약이 끝나기 전에는 소멸 처리되지 않습니다. 아직 호출하는 쪽이 없고 작업 식별자 계약(#54)은 정해지지 않았습니다. 마이그레이션은 `V13__credit_reservation.sql`입니다. 예약을 닫는 것은 호출한 쪽의 몫이라, 작업이 비정상 종료되면 예약이 남아 그 크레딧이 잔액에서 빠진 채 소멸되지 않습니다. 오래된 예약은 `CreditReservationCleanupJob`이 `app.credit.reservation-cleanup.timeout`(기본 `PT1H`)보다 오래된 `RESERVED` 예약을 차감 없이 해제합니다(`poll-interval` 기본 `PT10M`, 한 번에 `batch-size` 100건). 해제된 예약은 정산할 수 없으므로 시간 기준은 AI 작업의 최대 실행 시간보다 길어야 하고, 그 값이 정해지지 않아 기본은 꺼져 있습니다(`app.credit.reservation-cleanup.enabled=false`). 첫 AI 호출자를 붙일 때 최대 실행 시간을 확인하고 켭니다.

### 내부 API (Content·운영 서비스 전용, nginx 비노출)

[운영 회원·관리자 계약](../../docs/design/operations-member-report-contract.md)을 따릅니다. 닉네임 조회를 뺀 모두 회원 Bearer가 필요합니다.

| 메서드·경로 | 서비스 자격 | 동작 |
|---|---|---|
| `POST /internal/v1/auth/verify` | `X-Content-Service-Token` 또는 `X-Operations-Service-Token` | `{memberId, operator}`. 없는 회원·이용 제한 회원 401 |
| `POST /internal/v1/members/nicknames` | 〃 (사용자 Bearer 불필요) | `{ids: [uuid…]}`(최대 200개, 중복 무시) → `{nicknames: {<uuid>: 닉네임}}`. Content가 작성자·작가 표시명을 응답 때마다 조회한다. 없는 회원은 빠지고 이용 제한 회원은 포함하며, 잘못된 UUID·200개 초과는 400 |
| `POST /internal/v1/ai-rate-limit/acquire`, `POST /internal/v1/credits/reservations`(`/settle`·`/release`) | 〃 (사용자 Bearer 불필요) | AI 작업용 속도 제한 확인과 크레딧 예약·정산·해제. 예약·정산·해제는 같은 `operationKey`로 다시 불러도 결과가 같고, `acquire`는 부를 때마다 한도를 쓴다. 잔액 부족 409 `INSUFFICIENT_CREDIT`, 없는 예약 404, 닫힌 예약 409, 규칙 위반 422. [크레딧 내부 API 계약](../../docs/design/credit-internal-api.md) |
| `GET /internal/v1/members?role=ALL\|MEMBER\|ADMIN&q=&sort=newest\|oldest` | `X-Operations-Service-Token`만 | `{items: MemberItem[]}` 최대 200개, `q`는 닉네임·이메일 대소문자 무시 부분 일치 |
| `GET /internal/v1/members/stats` | 〃 | `{total, joinedLast7Days, withdrawalPending}`: 전체 회원 수, 호출 시점 기준 최근 7일 가입 수, 탈퇴 유예(`PENDING`) 요청 수. count 쿼리만 쓰며 인증은 회원 목록과 같다(운영 서비스 토큰 + operator Bearer). 운영 대시보드가 읽는다([DEC-55 계약](../../docs/design/operations-llmops-contract.md)). `total`은 `auth_member` 전체 행이라, 탈퇴 최종 처리(기본 꺼짐)를 켜면 익명화된 "탈퇴한 회원" 행도 포함한다 |
| `PUT`·`DELETE /internal/v1/members/{id}/restriction` | 〃 | 이용 제한·해제 후 `MemberItem`. 자기 자신 400, 없는 회원 404 |
| `POST /internal/v1/members/admins` | 〃 | `{email, nickname, password}`로 관리자 생성, 201 `MemberItem`. 중복 이메일 409 |
| `GET /internal/v1/credits/members/{memberId}` | 〃 | `{balance, history}`: 회원의 잔액(`GET /api/v1/me/credits` 응답과 같은 모양)과 내역(`GET /api/v1/me/credits/history` 응답과 같은 모양). 인증은 회원 목록과 같다(운영 서비스 토큰 + operator Bearer). 없는 회원 404 |
| `POST /internal/v1/credits/members/{memberId}/grants`·`/revocations` | 〃 | `{amount, reason}`(`amount` 1~100000 정수, `reason` 앞뒤 공백 제외 1~200자, 위반 422 `INVALID_CREDIT_REQUEST`) → 201 갱신된 잔액 `{total, items}`. 지급은 종류 `operator`(소멸은 보상과 같은 월간 초기화), 회수는 소멸이 가까운 지급분부터 장부 `revoke`(`operator-revoke:<UUID>`)로 남기며 예약 중인 양은 건드리지 않는다. 회수가 쓸 수 있는 잔액을 넘으면 409 `CREDIT_INSUFFICIENT`(아무것도 바꾸지 않음), 없는 회원 404. 사유는 저장하지 않고(활동 기록은 운영 서비스가 남김) 요청 중복 방지 키가 없어 같은 요청을 다시 보내면 다시 반영한다. 마이그레이션은 `V14__credit_ledger_revoke.sql`(장부 `kind` CHECK에 `revoke` 추가)이다. [운영 계약](../../docs/design/operations-funnel-credit-contract.md) |
| `POST /internal/v1/credits/balances` | 〃 | `{memberIds: [uuid…]}`(최대 100명, 초과 422 `INVALID_CREDIT_REQUEST`) → `[{memberId, total}]`. `total`은 `GET /api/v1/me/credits`의 `total`과 같은 계산(지급분에서 사용·회수·소멸과 예약 중인 양을 뺀 값)이고, 없는 회원은 결과에서 빠지며 순서는 정해져 있지 않다(`memberId`로 맞춘다). 인증은 회원 목록과 같다(운영 서비스 토큰 + operator Bearer). 운영 크레딧 탭이 회원 목록의 잔액 열을 채운다. 회원마다 잔액 계산(쿼리 3개)을 따로 돌리므로 100명이면 쿼리가 약 300개다. [운영 계약](../../docs/design/operations-funnel-credit-contract.md) |

`MemberItem = {id, email, nickname, role: "MEMBER"|"ADMIN", restricted, createdAt}`. 회원 API는 Bearer 회원이 이용 제한 상태면 401, 제한되지 않았지만 `operator=true`가 아니면 403입니다. 이용 제한 회원은 로그인(403, `code: "ACCOUNT_RESTRICTED"`)·refresh(401)·verify(401)가 거절되며, 이미 발급된 access JWT는 만료까지 Core 공개 API에 남습니다. 샘플 관리자는 `admin@example.test / StoryforkDev123!`(V8)입니다. 고전 원작 샘플의 소유 계정(`b1b09f26…`) 닉네임은 운영자처럼 보이지 않게 V10이 `운영팀`일 때만 `고전 아카이브`로 바꿉니다.

탈퇴 요청은 계정 상태와 30일 유예 기한만 기록하며 유예 중에도 로그인해 복구할 수 있습니다. 유예 만료 후 Core 안의 최종 처리(계정을 "탈퇴한 회원"으로 익명화하고 이메일·비밀번호를 쓸 수 없게 바꾸며 세션·확인 요청을 지움, 요청은 `COMPLETED`)는 `app.withdrawal.completion.enabled=true`일 때만 `app.withdrawal.completion.poll-interval`(기본 `PT1H`, 한 번에 `batch-size` 50건)마다 실행하며 기본은 꺼져 있습니다. 실패하거나 처리되지 않은 요청은 `app.withdrawal.completion.retry-delay`(기본 `PT6H`) 동안 건너뛰어 뒤의 요청이 밀리지 않으며, 건너뛸 목록은 메모리에만 있어 재시작하면 비워집니다. 이용 제한 회원은 이미 발급된 토큰이 남아 있어도 닉네임을 바꾸거나 이메일 변경을 요청할 수 없습니다. 이메일 링크로 여는 비밀번호 재설정·이메일 변경 확인은 로그인 상태가 아니므로 예전처럼 동작합니다(이용 제한 회원의 재설정 허용 여부는 정책이 정해지면 정합니다). 탈퇴 사유는 그대로 두고, 이미 발급된 액세스 토큰이 남아 있어도 바로 막히도록 계정을 이용 제한 상태로 바꿉니다. 완료된 요청은 되돌릴 수 없고 Content의 작품은 정리하지 않으므로 Content 연동 전에는 켜지 않습니다. 작품·세계관 숨김·삭제·익명화, 남은 크레딧·결제 내역 처리, 같은 이메일 재가입 정책은 콘텐츠 서비스 계약과 정책이 정해진 뒤 연결하므로 아직 없습니다.

알림 분류는 `reading`·`creation`·`ai-tool`(끌 수 있음), `result`·`credit`·`rights-security`(항상 수신)입니다. `ai-tool`은 Content MCP 쓰기가 남기는 `content.mcp.world-changed`·`content.mcp.work-changed` 사건(AI가 MCP로 작가의 세계관·작품을 바꿈)이며, 같은 수신자·종류·대상의 읽지 않은 알림이 있으면 새 알림을 만들지 않고 그 알림의 도착 시각만 지금으로 올린 뒤 변경 신호를 보냅니다(알림 행의 사건 id는 처음 것 그대로이고, 읽거나 삭제한 뒤에는 새로 만듭니다). 운영자 조치 사건(`content.operator.work-restricted`·`work-unrestricted`·`comment-hidden`·`comment-restored`)은 `result` 분류라 끌 수 없고 묶지 않습니다([계약](../../docs/design/mcp-change-notice-contract.md)). Core가 직접 만드는 알림은 크레딧 소멸 예정(매일 00:10 KST, 남은 크레딧이 `app.credit.expiry-notice.lead-time`(기본 `P3D`, 임시) 안에 소멸하면 소멸 날짜마다 한 번, `app.credit.expiry-notice.enabled` 기본 켜짐)과 탈퇴 요청(요청과 같은 트랜잭션)이며, 다른 사건과 같이 Outbox를 거쳐 발행됩니다. 운영 서비스가 발행하는 `operations.alert.raised`(운영 경고, 대상 `alert`)도 같은 소비 경로로 알림함에 들어오며 끌 수 없는 `result` 분류입니다. 모든 변경 요청은 CSRF 헤더가 필요하고 알림은 요청한 회원 본인 것만 보입니다. RabbitMQ·모바일 푸시는 아직 없습니다. SSE 연결 목록은 Core 인스턴스 메모리에 있으므로 단일 Core 인스턴스를 전제로 하며, 여러 인스턴스로 늘리면 인스턴스 간 신호 전달을 추가해야 합니다. 전송은 연결별 가상 스레드에서 직렬화하고 대기 신호는 종류별로 병합합니다. 전송이 5초를 넘으면 논리적으로 등록 해제하고 종료 처리를 호출자와 분리합니다. 이 기한은 막힌 Servlet 소켓의 물리적 종료를 보장하지 않으며, 실제 자원 회수에는 컨테이너의 쓰기 타임아웃이 필요합니다.

가입 인증 링크는 24시간, 비밀번호 재설정·이메일 변경 링크는 1시간 유효하며 한 번만 사용할 수 있습니다. 가입 인증 화면은 fragment를 지운 뒤 비밀번호 입력과 명시적 확인을 기다리고, 이메일 변경 확인 화면은 기존처럼 토큰만으로 자동 진행합니다. SMTP는 가입 인증·비밀번호 복구·이메일 변경 메일에 사용합니다. 메일과 데이터베이스는 로컬 검증용이며 운영 SMTP·TLS 정책은 미정입니다.

로그인·갱신은 30분 유효한 access JWT와 회원 정보를 반환합니다. refresh는 host-only `refresh_token` 쿠키(HttpOnly, SameSite=Strict, 경로 `/api/v1/auth`)로 전달하며 세션은 로그인 시점부터 14일 유효합니다. 갱신은 회전하고 폐기된 토큰을 재사용하면 해당 회원의 모든 refresh 세션을 폐기합니다. 세션 목록·개별 폐기·전체 로그아웃은 Bearer 인증이 필요합니다. 발급된 access JWT는 세션 폐기 후에도 만료까지 유효합니다. 토큰 재사용 기록의 정리와 계정별 로그인 실패 제한은 아직 없고, 익명 인증 경로의 요청 수는 web nginx가 `X-Forwarded-For` 주소별로 제한하며 CloudFront를 거친 요청은 엣지 주소별로 집계됩니다([프런트엔드 README](../../frontend/README.md)).

| 실패 | HTTP | 공개 code |
|---|---:|---|
| 연결 불가 또는 AI의 503 | 503 | `AI_SERVICE_UNAVAILABLE` |
| 연결·읽기 시간 초과 | 504 | `AI_SERVICE_TIMEOUT` |
| 잘못된 JSON·빈 body·계약 위반 | 502 | `AI_SERVICE_INVALID_RESPONSE` |
| 예상하지 않은 HTTP 상태 | 502 | `AI_SERVICE_UPSTREAM_ERROR` |

오류는 `application/problem+json`이며 `urn:storyfork:problem:*` 타입을 사용합니다.
내부 URL·응답 원문·예외 메시지를 공개하지 않습니다. 외부 실패를 성공으로 숨기지 않습니다.

## 구조

Core는 `auth`·`notification`·`_health`·`_health_ai_service`와 필요한 `_common`만 실행합니다. #84의 콘텐츠별 Controller/Service/JPA·잠금·revision·공개 DTO 계약은 [Content](../content-service/README.md)에 유지합니다. Content는 fresh 7개 업무 leaf/전역 V1~V9/`content_schema_history`를 소유하고 통합 migration 폴더·legacy JSONB importer를 제거했습니다. 이 재작성은 Auth 이력에 적용하지 않습니다.

WorldStudio는 [Content의 명시 migration 계약](../content-service/src/main/resources/db/migration/worldstudio/README.md)을 따릅니다. 동일 `contentDataSource`와 studio-only EntityManager/TransactionManager로 validate하며 Core Auth 스캔·기본 영속성 단위를 공유하지 않습니다. V1 SQL/독립 history는 보존하고 HTTP/UI는 여전히 미연결입니다.

Gradle group `ai.storyfork`, 애플리케이션 `storyfork-core-service`, Kotlin namespace `ai.storyfork.core`입니다.
main/test 디렉터리는 각각 `src/{main,test}/kotlin/ai/storyfork/core/`로 package와 일치합니다.

- `_health/controller`: 자체 상태.
- `_health_ai_service/controller → service → client`: 내부 응답 조회와 검증.
- Health의 `controller/dto`: 공개 응답, `client/dto`: 신뢰하지 않는 외부 payload, `service/dto`: 검증된 결과.
- `auth/controller → service → repository`: Controller는 필요한 쿠키·헤더와 검증된 JWT만 받고, Service는 업무·트랜잭션, Spring Data `JpaRepository`는 `auth/entity` 영속성을 담당합니다.
- `auth/service/dto`: 클래스별 요청·응답 계약을 Controller와 Service가 공유합니다. `LoginResult`의 내부 refresh token은 Controller에서 HttpOnly 쿠키로만 보내며 공개 `LoginResponse`에는 포함하지 않습니다.
- Auth는 기존 UUID·스키마와 Flyway 파일·`flyway_schema_history`를 유지합니다. Hibernate는 `validate`만 수행하며 Open Session in View는 사용하지 않습니다. Content Entity/Repository·migration은 이 앱에서 등록하지 않습니다.
- 로그인·복구·이메일 변경·refresh 회전·세션 폐기는 회원의 JPA `PESSIMISTIC_WRITE` 잠금으로 직렬화합니다. 토큰 재사용 폐기는 Service가 정상 반환해 커밋한 뒤 Controller에서 401로 변환합니다. 신규 가입 후보의 최초 삽입 충돌만 새 트랜잭션에서 한 번 재시도합니다. 가입·재발송·비밀번호 찾기 메일은 DB 트랜잭션·행 잠금 밖에서 먼저 보내고 성공한 뒤에만 저장하므로, 메일이 실패하면 아무것도 바뀌지 않고(이전 링크 유지) SMTP가 느려도 DB 커넥션·행 잠금을 붙잡지 않습니다. 재발송은 보내기 전에 후보의 비밀번호 해시(가입할 때마다 새로 만듭니다)를 읽어 두고 저장할 때 그대로일 때만 토큰을 바꾸므로, 메일을 보내는 사이 같은 주소로 다시 가입하면 그 가입의 링크가 유효합니다.
- `notification/controller → NoticeService → repository`: 알림함·수신 설정 API입니다. Entity·Repository는 `notification/entity`·`notification/repository`에 두고 Flyway는 `db/migration/notification`(V5~, Auth와 같은 `flyway_schema_history`)을 사용합니다. 읽음·삭제는 조건부 UPDATE로 처리해 동시 요청이 삭제 표시를 되살리지 않습니다.
- `_common/ai_config`: AI 주소·timeout·RestClient 설정.
- `_common/helper`: 기존 HTTP 설정 검증과 통신 실패 분류 경계.
- `_common/exception`: AI 실패 분류와 안전한 ProblemDetail.
- `_common/config`: 단일 origin CORS.

현재 필요한 계층만 유지하며 한 줄 Facade나 미래 도메인 폴더를 추가하지 않습니다.

## 실행과 검증

JDK **21**에서 이 디렉터리를 기준으로 실행합니다.

```bash
# 아래 Core 환경변수를 해당 터미널에 설정한 뒤 실행합니다.
./gradlew bootRun
# 로컬 개발 검증은 변경·직접 영향 범위의 순수 단위만 지정합니다.
./gradlew unitTest --tests 'ai.storyfork.core.auth.AuthSecurityConfigTest' --no-daemon
```

| 환경변수 | 네이티브 기본값 |
|---|---|
| `AI_SERVICE_BASE_URL` | `http://127.0.0.1:8000` |
| `AI_SERVICE_CONNECT_TIMEOUT` | `1s` |
| `AI_SERVICE_READ_TIMEOUT` | `12s` (Health) |
| `CONTENT_CORE_AUTH_TOKEN` | 기본 빈 값; Content 인증 연결 시 32자 이상·개행 없는 별도 자격 |
| `OPERATIONS_SERVICE_TOKEN` | 기본 빈 값; 운영 서비스 연결 시 32자 이상. 비면 운영 자격은 항상 403 |
| `APP_CORS_ALLOWED_ORIGIN` | `http://localhost:5173` |
| `DATABASE_URL`, `DATABASE_USER`, `DATABASE_PASSWORD` | 필수 |
| `CORE_SMTP_HOST`, `CORE_SMTP_PORT` | 필수 |
| `AUTH_PUBLIC_ORIGIN`, `AUTH_MAIL_FROM` | 필수 |
| `AUTH_JWT_SECRET` | 필수, 32바이트 이상의 무작위 키를 Base64 인코딩 |
| `AUTH_COOKIE_SECURE` | `true`; 로컬 HTTP 검증에서만 `false` |
| `CREDIT_SIGNUP_TRIAL_AMOUNT` | `0`(가입 체험 크레딧을 지급하지 않음, 팀 결정 전); 양수면 가입을 완료한 회원에게 한 번 지급하고 30일 뒤 소멸. Compose는 이 값을 Core에만 전달 |

Core는 AI Health만 호출합니다. 생성 전용 HTTP 클라이언트는 Content에 있습니다. AI 주소는 origin만 허용하고 양수 timeout을 검증하며 redirect를 따라가지 않습니다.
`./gradlew bootRun`은 루트 `.env`를 자동으로 읽지 않습니다. 자동 설정 전달은 Compose를 사용합니다.
루트 `.env` 전체를 source하거나 Core에 OpenAI 키를 주입하지 않습니다.
Compose는 내부 DNS `http://ai-service:8000`을 고정 사용하고 CORS를 web 포트에 맞춥니다.
공통 `docker-compose.yaml` + prod는 기존 PostgreSQL·Mailpit과 소스 빌드 앱을, base + dev는 CI의 `:develop` 앱 이미지와 기존 외부 DB·SMTP를 사용합니다. base 단독 실행이나 dev 서버 소스 build는 하지 않습니다.
Content의 활성화·DB·AI 생성 토큰·S3 설정은 Content에만 전달합니다. Core에는 `CONTENT_CORE_AUTH_TOKEN` 외 Content runtime 설정·JWT 키 공유·개발 Principal을 추가하지 않습니다.
실행 설정은 [인프라 안내](../../infrastructure/README.md)를 참고하세요.

### CI 계층과 선택 실행

로컬 개발에서는 `unitTest --tests ...`만 선택 실행합니다. Spring context·HTTP·DB·전체 suite·빌드는 로컬 개발 검증으로 실행하지 않습니다.
`build.gradle`의 `integrationTestClasses`를 `unitTest`에서 제외하고 `integrationTest`에서만 포함하므로 테스트를 중복 실행하지 않습니다.
`AiServiceClientPropertiesTest`처럼 context가 섞인 클래스도 통합입니다. 새 Spring/HTTP/DB 테스트는 분류 목록을 갱신합니다.

CI가 이 디렉터리에서 `./gradlew unitTest --no-daemon --tests 'ai.storyfork.core.auth.*'`와 `./gradlew integrationTest --no-daemon --tests ...`를 직접 호출합니다. 별도 runner·shell wrapper는 없습니다.
Core의 기능 필터는 auth/health이며 공통·설정·의존성·미등록 경로는 전체로 확장합니다. Auth runtime 변경은 Content/web 소비자와 시스템도 선택합니다. 이전된 콘텐츠 테스트는 Content job에서 실행합니다.
통합은 임시 PostgreSQL·Mailpit의 Auth Flyway/내부 보안을 확인하고 `AUTH_INTEGRATION_TEST=true`·`AUTH_MAILPIT_API`를 설정합니다. Content의 fresh DB/JPA/HTTP 검사는 별도 Content job 책임입니다.
그 뒤 관련 HTTP 시스템 시나리오가 CI Compose에서 실행됩니다. [공통 검증](../../docs/development.md#검증)을 따르며 실제 hosted `Required CI` 결과 확인 전에는 검증 대기입니다.

회차별 초안·수동 버전·복원 API와 저장 실패 경계는 [이슈 #50 대응](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/issue-50-alignment.md)을 참고하세요.

## 설정 이미지·일반 파일 (#87)

첨부는 항상 켜져 있습니다. local·개발 배포는 compose의 MinIO를 쓰고 버킷은 Content 시작 시 만들며, AWS S3는 미리 만든 **비공개** 버킷이 필요합니다.
로컬은 소스 빌드 MinIO, 실제 배포 대상은 AWS S3입니다. 공식 AWS SDK v2만 사용하며 버킷 생성·공개 ACL·presigned URL·외부 URL 다운로드는 하지 않습니다.
`ATTACHMENT_S3_ENDPOINT`를 비우면 일반 AWS S3 endpoint를 사용합니다. `ATTACHMENT_S3_REGION`(기본 `us-east-1`, 없으면 `AWS_REGION`)과
`ATTACHMENT_S3_BUCKET`을 지정하고 SDK 기본 자격증명 체인(환경변수, profile, workload role)을 사용합니다.
로컬 MinIO는 endpoint override와 path-style을 사용합니다. AWS 유료 호출·실제 IAM·TLS·배포는 이번 로컬 검증에 포함하지 않습니다.

기존 `setting_document`의 논리 ID를 `{settingId}`로 사용합니다. 작품과 로컬 세계관의 소유자가 JWT Principal과 일치해야 합니다.
현재 Content가 로컬 세계관 ID를 작품 ID로 만드는 규칙을 조회에 재사용합니다. **following Fork는 원본 첨부를 볼 수 없으며**,
독립 후에도 첨부를 자동 복사하지 않습니다. 설정의 public 표시·작품 발행·이미지 URL 지식은 첨부 접근 권한을 주지 않습니다.
설정 첨부의 공개/회차별 배포·과거 파일 복원·프로필·AI 연계는 구현하지 않았습니다. 표지·원고 이미지는 아래 #92 계약으로 별도 관리합니다.

기준 경로: `/api/v1/works/{workId}/settings/{settingId}/attachments`

| 메서드·하위 경로 | 요청·응답 |
|---|---|
| `POST` | `multipart/form-data`의 `file` 필드(AttachmentUploadRequest); 201 AttachmentResponse |
| `GET` | 200 `{"attachments":[AttachmentResponse,…]}` |
| `GET /{attachmentId}` | 200 AttachmentResponse |
| `GET /{attachmentId}/content` | 200 원본 바이트; 항상 `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, `Cache-Control: private, no-store` |
| `PUT /{attachmentId}` | `file`로 교체; ID 유지, 200 AttachmentResponse |
| `DELETE /{attachmentId}` | 파일과 참조 삭제, 204 |

AttachmentResponse는 `id`, `filename`, `mediaType`, `kind`(`IMAGE`/`FILE`), `byteSize`, `createdAt`, `url`만 노출합니다.
`url`은 작품·설정·첨부 ID로 만든 위 인증 API의 상대 content 경로입니다. RDB의 object key·내부 endpoint·bucket·자격증명은 노출하지 않습니다.
이미지와 일반 파일은 동일 첨부 CRUD를 사용하고 확장자와 실제 내용으로 분류합니다. 모든 변경은 기존 CSRF 쿠키와 `X-CSRF-TOKEN`을 요구합니다.
타인·미존재 작품/설정/첨부·다른 설정의 첨부 ID는 동일한 404이며 미인증은 401, CSRF·허용하지 않은 origin은 403입니다.
인증/CSRF 오류는 기존 Security 경계의 응답 형식을 유지합니다.

### 세계관 카드 첨부 (#735)

옛 작품 설정 문서가 없는 새 작품도 참고 파일·설정 이미지를 붙일 수 있도록 같은 첨부를 WorldStudio 설정 카드에도 둔다(사용자 결정 2026-11-24, [DEC-39](../../docs/design/decisions.md)).
기준 경로는 `/api/v1/world-studios/{worldId}/cards/{cardId}/attachments`이고 하위 경로·요청·응답·허용 형식·10 MiB 한도·카드마다 이미지 10개·참고 파일 30개·교체/삭제 복원·오류 코드는 위 설정 첨부와 같다
(같은 `AttachmentService` 로직을 `card = true`로 재사용하며 `AttachmentResponse.url`만 `/api/v1/world-studios/{worldId}/cards/{cardId}/attachments/{attachmentId}/content`다).

- **인가**: 세계관 소유자만 올리고 보고 받는다. 운영자는 GET·HEAD 열람만 하고 쓰기는 소유자만이다(`StudioWorldRepository.lockAccessible`). 남의 세계관·삭제한(소프트 삭제) 세계관·지운 카드(`lifecycle=removed`)·초안에 없는 카드·다른 세계관의 카드·UUID가 아닌 ID는 모두 같은 404 `ATTACHMENT_NOT_FOUND`이며 객체 저장소에 닿기 전에 막힌다(미인증 401은 그대로).
  `CardAttachmentService`가 WorldStudio 트랜잭션(`WorldStudioService.hasCard`)에서 소유·카드를 먼저 확인한 뒤 첨부 트랜잭션을 연다(두 트랜잭션을 겹치지 않는다). 세계관 쪽 DB 실패는 503 `ATTACHMENT_DATABASE_FAILURE`다.
- **저장**: `setting_attachment`가 옛 설정 문서(`setting_document_id`) 또는 카드(`world_card_id`) 중 정확히 한 곳을 가리킨다(DB CHECK, `db/migration/settingattachment/V2`, V1 바이트는 그대로). 카드는 `worldstudio` 스키마·별도 Flyway 이력이라 FK를 두지 않고 서비스가 확인한다.
  한계: 확인과 저장 사이에 카드를 지우거나 카드를 지운(초안에서 뺀) 뒤에는 읽을 수 없는 첨부 행·객체가 남을 수 있다(자동 정리 없음, 운영자 몫).
- **싣지 않는 곳**: 카드 첨부는 소유자 전용이다. 공개 세계관·독자 설정 위키·Fork 이어받기·설정 가져오기·Fork 독립 복사 응답에는 첨부 필드가 없고, Fork는 원본의 카드 첨부를 보지 못한다. 카드 대표 이미지(#401, `world-card-images`)는 별개 기능이다.
- **옛 작품 설정 첨부는 그대로다**: 기존 작품(옛 설정이 있는 15개 작품)의 첨부는 옮기지 않고 같은 옛 경로·옛 화면(`/content` 세계관·설정집 탭의 `설정 첨부` 카드)에서 보이고 받는다. 새 업로드 대상만 카드가 늘었다.
- **공개 진입점**: `/api/v1/world-studios/` 접두는 이미 Content로 가고, 파일 10 MiB(multipart 11 MiB)를 받도록 그 위치의 `client_max_body_size`를 6m에서 11m으로 올렸다(`frontend/nginx.conf`·`infrastructure/nginx.dev.conf`, `test_ci.py`가 고정).

### 보수적인 기술 제한 (요금·업무 저장 한도 정책이 아님)

- 모든 파일은 비어 있지 않은 **10 MiB 이하**입니다. multipart envelope 한도는 11 MiB입니다.
- 이미지: **PNG, JPEG**만 허용합니다. 확장자·MIME·시그니처/종료·실제 디코딩을 검사합니다.
  디코딩 전에 가로/세로 각각 4,096 이하, 총 16,000,000 pixels 이하를 확인합니다. SVG·GIF·WebP·실행형 형식은 지원하지 않습니다.
- 일반 파일: UTF-8 **TXT/MD/CSV**, header/EOF를 확인한 **PDF**만 허용합니다. 텍스트의 잘못된 UTF-8·NUL/제어문자는 거절합니다.
  PDF 파싱·악성코드 검사·스크립트 제거·OCR는 하지 않으므로 PDF 내부 안전성을 보장하지 않습니다. 일반 파일은 브라우저 inline으로 보내지 않습니다.
- 파일명: 120자 이하의 문자·숫자·공백·`_().-`만 허용하고 경로 구분자·`..`·선행 점·양끝 공백·제어/방향 전환 문자를 거절합니다.
  원래 파일명을 저장소 key로 사용하지 않습니다. MIME은 검증된 형식·`application/octet-stream`·미지정을 받으며 브라우저의 MD `text/x-markdown`, CSV `application/vnd.ms-excel` 별칭과 charset 매개변수를 정규화합니다. 확장자·실제 바이트 검증은 생략하지 않습니다.
- 설정당 이미지 **10개**는 JPA `PESSIMISTIC_WRITE` 설정 행 잠금과 transaction 내 count로 동시 요청에도 지킵니다.
  일반 파일에는 이미지 디코딩·10개 한도를 적용하지 않고 설정·카드마다 **30개**까지 받습니다(NV-11, 넘으면 409 `ATTACHMENT_FILE_LIMIT`).
  교체는 종류가 바뀔 때만 개수가 늘어납니다: `FILE→IMAGE`는 이미지 한도를, `IMAGE→FILE`은 파일 한도를 검사하고 같은 종류끼리 교체는 검사하지 않습니다.
  회원 전체 저장량 한도는 없습니다(`STORAGE_QUOTA`는 MVP 이후, 정책 미정). 설정·카드 수가 늘면 회원 합계는 계속 늘 수 있습니다.
- 같은 설정의 조회/변경은 저장소 I/O까지 잠금을 유지합니다. 초기 트래픽용 단순성 선택이며 고부하 처리 성능 보장은 아닙니다.

첨부 오류 DTO는 `{"code":"ATTACHMENT_…","detail":"고정 안전 문구"}`입니다.
형식/입력 오류 422 `ATTACHMENT_INVALID`, 용량 초과 413 `ATTACHMENT_TOO_LARGE`, 이미지·파일 개수 한도 409 `ATTACHMENT_IMAGE_LIMIT`/`ATTACHMENT_FILE_LIMIT`,
미존재/권한 없음 404 `ATTACHMENT_NOT_FOUND`, 저장소/DB 실패 503 `ATTACHMENT_STORAGE_FAILURE`/`ATTACHMENT_DATABASE_FAILURE`를 반환합니다.
예외·SQL·저장소 원문을 노출하지 않습니다.

### DB·파일 실패 경계

첨부 영속성은 `attachment/controller → AttachmentService → JpaRepository / AttachmentStorageClient`로 분리합니다.
DTO는 `attachment/service/dto`, 저장소 전용 DTO는 `attachment/client/dto`에 둡니다.
Content 내 별도 attachment JPA·bounded pool 경계를 유지하며 직접 SQL 영속성은 추가하지 않습니다. `db/migration/settingattachment`/`setting_attachment_schema_history`와 이미지 leaf/history의 SQL 바이트는 보존합니다.
Compose의 Core Auth Health → Content fresh 업무 migration → 첨부 EntityManager 순서로 시작합니다. 첨부 설정은 Auth를 직접 호출하거나 스캔하지 않습니다. Auth SQL과 `flyway_schema_history`는 Core만 소유합니다.

교체는 새 UUID object에 먼저 업로드하며, 삭제/교체는 기존 바이트를 크기 제한 내 메모리에 보관한 후 DB flush → 기존 object 삭제 → commit 순서입니다.
저장소 삭제가 실패하거나(서버 반영 후 응답 유실 포함) DB commit이 실패하면 transaction을 rollback하고 기존 object를 복원합니다.
일반적인 실패에서는 기존 참조와 다운로드를 유지하며 실패를 성공으로 숨기지 않습니다.
**DB와 S3는 원자적이지 않습니다.** 프로세스 종료·동시 저장소 장애로 복원이 실패하면 503 `ATTACHMENT_RECOVERY_REQUIRED`를 반환하고
운영자 대조/복구가 필요합니다. commit 응답 유실 시 성공 여부를 단정할 수 없으므로 새 object도 지우지 않습니다.
실패 업로드/DB 실패 뒤 미참조 object가 남을 수 있습니다. 자동 정리 worker/outbox/버전 복원은 없으며 운영자가 DB object key와 버킷을 대조해야 합니다.
부팅 시 버킷 연결을 성공으로 가정하지 않으며, 없거나 접근할 수 없는 버킷은 실제 요청 시 503입니다.

### 선택 검증

```bash
# backend/content-service에서 로컬 선택 순수 단위만
./gradlew unitTest --tests 'ai.storyfork.content.attachment.AttachmentServiceTest' --tests 'ai.storyfork.content.attachment.CardAttachmentServiceTest' --tests 'ai.storyfork.content.attachment.AttachmentUploadHelperTest' --no-daemon
# 아래는 hosted CI 형식이며 로컬 자동 검증 목록이 아닙니다.
./gradlew integrationTest --tests 'ai.storyfork.content.attachment.*' --no-daemon
```

`AttachmentStorageClientTest`의 대역 HTTP와 `AttachmentMigrationLocationTest`의 H2/Flyway도 통합 계층입니다.
`AttachmentConfigTest`는 Spring·실제 DB, `SettingAttachmentHttpTest`는 HTTP·실제 DB·MinIO를 사용하므로 단위 계층에서 실행하지 않습니다. 카드 첨부의 HTTP·DB(CHECK 포함) 흐름은 `world/CardAttachmentHttpIntegrationTest`(CI 전용, 객체 저장소 대역)가 확인합니다.
설정·HTTP 검사는 `TEST_ATTACHMENT_DATABASE_URL`이 있을 때만 활성화합니다. 격리 DB 사용자는 `content_test`/빈 비밀번호이며 공유 DB에는 실행하지 않습니다.
HTTP 검사는 `TEST_ATTACHMENT_S3_ENDPOINT`와 테스트 AWS credentials가 필요하고 전용 `issue87-test` 비공개 버킷을 만듭니다.
실제 DB flush/deferred commit 실패와 저장소 응답 유실의 보상 동작을 검사하며 fault test 외의 HTTP lifecycle은 실제 MinIO를 사용합니다.
CI Content 서비스 job(통합 단계)이 임시 MinIO(`127.0.0.1:19087`)와 전용 `attachment_test` DB를 띄우고 `TEST_ATTACHMENT_*`를 설정하므로 첨부 설정·실제 HTTP 검사도 실행됩니다.
대역 HTTP·H2/Flyway 검사는 CI 통합 계층에 포함되며 실제 첨부 lifecycle 검증은 별도 승인된 격리 환경의 증거가 필요합니다.
`Required CI`는 최신 커밋의 실제 Actions 결과를 확인하기 전까지 검증 대기입니다.
#92는 화면·브라우저 호출부를 변경하므로 Aside에서 실제 정상·실패 입력/클릭/API/화면 결과 확인이 필요합니다. HTTP·저장소 검증만으로 브라우저 E2E를 통과 처리하지 않습니다.

## WorldStudio 개발 배포 명령

일반 서버 시작과 별도로 **Content 이미지**의 Boot `PropertiesLauncher`에서 `ai.storyfork.content.world.migration.WorldStudioMigration` main을 실행합니다. Auth/Content context 없이 독립 Flyway migrate·validate를 수행합니다. 기존 같은 DB를 `DATABASE_URL/USER/PASSWORD`로 받고 별도 DB·계정·풀은 없습니다. 기본 비활성이며 정확한 대상 allowlist·백업 복원 기록과 Content fresh 전환 승인이 필요합니다. CD는 ingress/구 writer 중지 뒤 명령 성공을 확인하고 새 앱을 시작하며 실패 시 자동 rollback하지 않습니다.
자격증명·운영자 절차는 [WorldStudio 배포 문서](../../docs/deployment/worldstudio-v1-rollout.md)를 참고하세요.

## 작품 표지·원고 이미지 (#92)

> 회차 이미지 목록·대체 텍스트(`content_image.alt_text`, contentimage V2)·공개 대체 텍스트 조회는 [원고 가져오기·내보내기 계약](../../docs/design/manuscript-import-export-contract.md) 5절을 따릅니다.

기존 비공개 S3 client·바이트 검증·인증/CSRF와 bounded attachment connection pool을 재사용합니다. `attachment/controller → AttachmentService → JPA repository / AttachmentStorageClient`가 파일 정본을 소유하고 기존 Content 저장 구조를 전환하지 않습니다. `content_image`의 회차 0은 작품당 표지 하나, 양수는 실제 회차 이미지이며 새 Flyway leaf/history는 `db/migration/contentimage` / `content_image_schema_history`입니다. Auth·설정 첨부·이미지·독립 Studio SQL 바이트/history는 보존합니다. Content 업무 초기 스키마만 사용자 승인 fresh 이력으로 재작성했습니다.

| 메서드·경로 (`/api/v1` 기준) | 요청·응답·권한 |
|---|---|
| `GET /works/{workId}/cover` | 소유자 표지 metadata, 200 AttachmentResponse / 표지 없음 404 |
| `PUT /works/{workId}/cover` | multipart `file`, 생성·교체 200 AttachmentResponse |
| `DELETE /works/{workId}/cover` | 현재 표지 참조 삭제 204 |
| `GET /works/{workId}/cover/content` | 소유자 이미지 bytes |
| `GET /public/works/{workId}/cover/content` | 기존 공개 작품만 익명 bytes |
| `POST /works/{workId}/episodes/{number}/images` | 수정 가능한 소유 회차에 multipart `file`, 201 AttachmentResponse |
| `GET /works/{workId}/episodes/{number}/images/{imageId}/content` | 소유 회차의 이미지 bytes; inherited 회차는 고정된 원고에 포함된 참조만 허용 |
| `GET /public/works/{workId}/episodes/{number}/images/{imageId}/content` | 정확한 공개 회차 원고에 포함된 참조만 익명 bytes |

표지·본문은 PNG/JPEG와 위 10 MiB/픽셀/파일명 검증을 적용합니다. 응답 URL은 기존 공개 상대 경로이고 다운로드는 `private, no-store`, `nosniff`, 검증된 image MIME·inline disposition을 사용합니다. 타인/다른 회차/미존재는 404, 미인증 401, CSRF 403, 파일 검증 422/413, 회차 저장 이미지 10개 초과는 409, 저장소/DB 실패는 안전한 503입니다. 작품 행 잠금으로 표지 변경·회차 이미지 한도를 직렬화합니다.

원고는 `[[image:<UUID>]]`를 본문 문자열의 삽입 위치에 저장합니다. 서버는 동일 작품·회차에 업로드된 참조만 저장하며 `data:image` 본문은 거절합니다. 초안·불변 버전·복원·발행은 기존 계약을 사용합니다. 이미지 bytes는 불변이며 교체/삭제 API를 두지 않습니다. 현재 원고에서 marker를 지워도 과거 버전의 bytes는 보존됩니다. **회차당 10개는 현재 참조 수가 아니라 업로드해 보존하는 원본 총수**이며 marker 삭제로 자리가 반환되지 않습니다. 기존 Fork의 기준 원고 접근만 재사용하며 새로운 설정 첨부 공유·발행 정책은 추가하지 않습니다.

표지 교체는 새 비공개 UUID object 업로드 후 DB 참조를 바꾸고, **그 commit이 끝난 뒤** 이전 표지 object를 지웁니다. 표지 삭제도 DB 참조를 지운 commit 뒤에 object를 지웁니다(NV-11). object 삭제가 실패해도 이미 commit한 변경은 성공이고 로그만 남기며, commit이 실패하거나 결과가 모호하면 이전 object를 지우지 않아 어느 쪽 참조도 잃지 않습니다. 이렇게 남은 object와 실패 업로드의 미참조 object는 자동 lifecycle/정리 worker가 없으므로 운영자가 DB key와 비공개 버킷을 대조·정리해야 합니다. DB/S3 분산 원자성·저장 비용/운영 삭제 정책은 보장하지 않습니다.

프론트 `/content` 작품 생성의 선택 표지, 기존 표지 관리, 실제 설정 첨부 CRUD와 `/studio/{UUID}` 커서 위치 본문 이미지가 이 API를 사용합니다. 생성 후 표지 실패는 생성된 작품을 유지해 중복 생성 없이 재시도합니다. 취소/응답 유실은 서버 미처리를 보장하지 않으므로 새로고침으로 확인합니다. 브라우저는 인증 bytes → Blob URL로 표시하고 교체·이탈 시 해제하며 TXT 내보내기는 이미지·marker 없는 텍스트 전용입니다. EPUB은 추가하지 않습니다.

Content 세계관의 `world.entity`·`world.repository`와 독립 WorldStudio의 `world.studio.entity`·`world.studio.repository`는 별도 JPA 스캔 범위입니다. Content의 `WorldRepository`(String)와 WorldStudio의 `StudioWorldRepository`(UUID)를 구분하며, WorldStudio 비활성 시 Content에 독립 스키마를 요구하지 않습니다. 공존 검증은 현재 WorkService·WorldService와 WorldStudioService로 수행합니다.
