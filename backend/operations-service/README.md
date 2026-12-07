# STORYFORK Operations Service

관리자 운영 백엔드입니다. 공지·이벤트·고객지원 문의, 신고·회원·관리자·작품·댓글 운영, 대시보드·LLMOps·경고·정기 작업을 다룹니다.
회원·크레딧은 Core에, 작품·댓글·세계관 조치는 Content에 요청하고, LLM 추적·지표·프롬프트·평가는 Langfuse가 정본입니다([서비스 경계](../../docs/design/service-boundaries.md)).

## 한눈에 보기

| 항목 | 내용 |
|---|---|
| 프로젝트 | 독립 Gradle `storyfork-operations-service`, group `ai.storyfork`, package `ai.storyfork.operations`, 진입점 `OperationsServiceApplication`(`Application.kt`) |
| 런타임 | JDK 21·Kotlin 2.4.10·Spring Boot 4.1.0, 기본 bind **`127.0.0.1:8082`** |
| 구조 | `Controller → Service → JpaRepository`, DTO는 리소스별 `service/dto`, Entity는 `entity` |
| 저장 | PostgreSQL `operations` schema만, Flyway `db/migration/operations` |
| 호출하는 곳 | Core(인증 확인·회원·크레딧), Content(작품·회차·댓글·세계관·장르·카드 카테고리·제보·통계), Langfuse(추적·지표·프롬프트·모델·평가), AI(회귀 평가·누설 판정·프롬프트 개선·작업 접수), RabbitMQ(경고 알림) |
| 인증 체인 | 서비스 토큰, 회원 Bearer, 공개 GET, 내부 작업 토큰 — [인증 체인](#인증-체인) |

```mermaid
flowchart LR
  Admin["관리자 화면<br/>/admin"] -->|"회원 Bearer"| Ops["Operations 8082"]
  Reader["독자 화면"] -->|"공개 GET"| Ops
  Server["신뢰 서버"] -->|"X-Operations-Service-Token"| Ops
  Worker["AI 작업 워커<br/>Celery jobs"] -->|"X-Internal-Token"| Ops
  Ops -->|"인증 확인·회원·크레딧"| Core["Core"]
  Ops -->|"작품·댓글·세계관 조치·통계"| Content["Content"]
  Ops -->|"Public API"| LF["Langfuse"]
  Ops -->|"평가·누설 판정·작업 접수"| AI["AI"]
  Ops -->|"operations.alert.raised"| MQ[("RabbitMQ")]
  Ops --> DB[("PostgreSQL<br/>operations schema")]
```

## 실행·설정

설정 정본은 루트 `.env`, 공유 예시는 루트 [`.env.example`](../../.env.example)뿐입니다. 서비스별 `.env`를 만들거나 루트 전체를 source하지 않고, 신뢰하는 서버 프로세스에 필요한 값만 전달합니다.

| 환경변수 | 기본값·의미 |
|---|---|
| `DATABASE_URL` | `jdbc:postgresql://127.0.0.1:5432/storyfork_operation` (Compose는 자동 설정) |
| `DATABASE_USER` / `DATABASE_PASSWORD` | `storyfork` / 빈 값. 운영 schema 권한이 있는 DB 자격 |
| `OPERATIONS_SERVICE_TOKEN` | 빈 값. 비거나 공백뿐이면 **보호 접근 불가**. Core·Content 호출 시 같은 값을 `X-Operations-Service-Token`으로 보냄 |
| `OPERATIONS_CORE_BASE_URL` | `http://127.0.0.1:8080` |
| `OPERATIONS_CONTENT_BASE_URL` | `http://127.0.0.1:8081` |
| `OPERATIONS_LANGFUSE_BASE_URL` | `http://127.0.0.1:3000`. 관리자는 Langfuse 웹에 들어가지 않고 서비스가 프로젝트 키로만 접근 |
| `LANGFUSE_PUBLIC_KEY`·`LANGFUSE_SECRET_KEY` | 빈 값. AI와 같은 프로젝트 키(Basic 인증). 비면 Langfuse 호출 502, 대시보드 AI 칸 `unavailable`. 서비스 토큰은 Langfuse에 보내지 않음 |
| `OPERATIONS_AI_BASE_URL` | `http://127.0.0.1:8000` |
| `INTERNAL_TOKEN` | 빈 값. Core·Content·AI 공유 내부 토큰(`X-Internal-Token`). AI 호출 시 보내고 `/internal/v1/jobs/**` 수신 인증에도 씀(비면 그 경로는 항상 401) |
| `LLMOPS_MODELS` | `gpt-6-luna,gpt-6.1-terra,gpt-6-sol,gpt-6.1-sol,gpt-6-astra`. 프롬프트 버전에 고를 수 있는 모델(쉼표 구분) |
| `OPERATIONS_RABBITMQ_HOST`·`_PORT`·`_USERNAME`·`_PASSWORD` | `localhost`·`5672`·빈 값·빈 값. Core와 같은 RabbitMQ, 연결 제한 5초 |

```bash
JAVA_HOME=$(/usr/libexec/java_home -v 21) ./gradlew bootRun
```

- 위는 수동 실행 안내이며 개발 검증이 앱·DB를 자동 기동하지 않습니다. DB 연결과 schema 초기화 권한이 필요합니다. 포트 변경은 `--server.port`입니다.
- 서비스 토큰은 JWT 서명 키·회원 Bearer·Content 인증 토큰과 재사용하지 않고 32자 이상 무작위 값을 권장합니다. 로그·스크린샷·브라우저 번들·`VITE_*`·build ARG·저장소에 넣지 않습니다.
- 외부 네트워크 사용 시 TLS·신뢰 서버 경계가 별도로 필요하며 loopback 밖 바인딩·배포는 범위 밖입니다.
- multipart는 평가 데이터셋 업로드 한 곳뿐이고 파일 2MB·요청 3MB 제한입니다.
- 별도 서버·DB 제품·worker는 추가하지 않습니다(Content와 같은 Kotlin JPA/all-open, Boot-managed WebMVC·JPA·Validation·Security·Flyway PostgreSQL·Jackson Kotlin).

## 인증 체인

| 체인 | 경로 | 인증 | 비고 |
|---|---|---|---|
| 서비스 토큰 | 아래 셋을 뺀 `/api/v1/operations/**` (`/notices`·`/events`·`/inquiries`) | 단일 `X-Operations-Service-Token` | 사람 권한·회원 신원·소유권 없음. 토큰을 가진 서버는 레코드 전체에 접근하므로 브라우저에 직접 연결하지 않음 |
| 회원 Bearer | `/api/v1/operations/{reports,members,admins,support,admin/notices,admin/events,admin/activities,works,comments,dashboard,llmops,alerts,jobs,genres,credits,world-studios,card-categories,feedback-reports}`와 하위 | `Authorization: Bearer …`를 Core가 확인 + 업무 권한 | 서비스 토큰은 인증 수단이 아님 |
| 공개 | `/api/v1/operations/public/{notices,events}`와 하위 | 없음 | GET만 `permitAll`, 다른 메서드는 토큰이 있어도 403 |
| 내부 작업 | `/internal/v1/jobs/**` | `X-Internal-Token` | AI 작업 워커 전용(`InternalSecurityConfig`) |

```mermaid
sequenceDiagram
  participant A as 관리자 화면
  participant O as Operations
  participant C as Core
  participant T as Content·Langfuse·AI
  A->>O: 요청 + Authorization Bearer
  O->>C: POST /internal/v1/auth/verify<br/>(받은 Authorization + 서비스 토큰)
  C-->>O: memberId, operator
  O->>O: operator=true 이면서<br/>admin_permission에 업무 키 보유?
  alt 권한 없음
    O-->>A: 403
  else 권한 있음
    O->>T: 하위 호출 (DB 트랜잭션 밖)
    T-->>O: 결과
    O->>O: 성공 뒤 활동 기록 저장
    O-->>A: 결과 (하위 실패는 502)
  end
```

- **서비스 토큰**: 고정 길이 SHA-256 digest를 `MessageDigest.isEqual`로 비교합니다. 중복 헤더·빈 값·틀린 값·서버 설정 누락은 401이고 입력 토큰을 trim하지 않습니다. `Authorization: Bearer`·쿠키·`X-Auth-User`는 대체 수단이 아닙니다. 서비스 자격으로 운영 API 밖 경로는 403입니다.
- Security는 stateless입니다. 로그인 폼·Basic·로그아웃·request cache·세션 쿠키가 없고 기본 사용자도 만들지 않습니다(`spring.autoconfigure.exclude`로 `UserDetailsServiceAutoConfiguration` 제외, `ApplicationPropertiesTest`가 고정). 브라우저 CORS를 열지 않고 권한 검사를 프런트엔드에 맡기지 않습니다.
- **회원 Bearer**: Core 확인 결과 `{memberId, operator}`를 principal로 씁니다. Bearer 없음 401, Core 401/403은 그대로, 그 밖의 확인 실패 502입니다. 쿠키가 없어 CSRF를 쓰지 않습니다.
- **관리자** = Core `operator=true` **이면서** `operations.admin_permission`에 해당 키가 있음. 키는 `works`·`users`·`comments`·`characterChats`·`feedback`·`rights`·`events`·`notices`·`llm`·`jobs`·`credits`·`admins`입니다. 아니면 403입니다.
- 권한 확인은 입력 검증·하위 호출보다 먼저입니다. 그래서 권한이 필요한 컨트롤러에는 `@Valid`를 쓰지 않고 서비스가 권한 확인 뒤 같은 어노테이션을 직접 검증합니다(깨진 JSON은 본문 해석 단계에서 먼저 400).

## 서비스 토큰 API (공지·이벤트·문의 레코드)

기본 경로 `/api/v1/operations`, UUID는 서버가 생성합니다. JSON 생성·전체 수정은 `Content-Type: application/json`입니다.

| 리소스 | 목록 경로 `R` | 요청 필드 |
|---|---|---|
| 공지 | `/notices` | `title`(1~200자), `body`(1~20,000자), 둘 다 공백만 불가 |
| 이벤트 | `/events` | 공지와 같은 `title`·`body`, 선택 `startsAt`·`endsAt`(ISO-8601 Instant), 선택 `linkPath`(사이트 안 경로) |
| 문의 | `/inquiries` | `title`(1~200자), `body`(1~20,000자), `category`(1~50자), 공백만 불가 |
| 문의 답변 | `/inquiries/{id}/replies` | `body`(1~20,000자, 공백만 불가) |

| 메서드·경로 | 성공 | 동작 |
|---|---|---|
| `POST R` | 201 + `Location: R/{UUID}` | 생성 DTO |
| `GET R?page=0&size=20` | 200 | 목록 DTO |
| `GET R/{id}` | 200 | 상세 DTO |
| `PUT R/{id}` | 200 | 전체 필드 교체 |
| `DELETE R/{id}` | 204 | 명시적 삭제. 없는 ID 404 |

- 응답은 `id`, 요청 필드, `createdAt`, `updatedAt`(UTC Instant)이고 답변에는 `inquiryId`가 더 있습니다.
- 목록은 `items`, `page`, `size`, `totalElements`, `totalPages`의 제네릭 `PageResponse<T>`(`_common/service/dto`)입니다. Entity나 Spring `Page`를 노출하지 않습니다.
- page는 0부터, size 기본 20·최대 100입니다(`spring.data.web.pageable.*` 설정, `ApplicationPropertiesTest`가 고정). 공지·이벤트·문의는 `createdAt DESC, id DESC`, 답변은 `createdAt ASC, id ASC`이고 클라이언트 sort는 쓰지 않습니다.
- PUT은 PATCH가 아닙니다. 이벤트 기간·`linkPath`를 생략하거나 null로 보내면 기존 값을 비웁니다.
- 이벤트 기간은 둘 다 있으면 `endsAt >= startsAt`입니다. 진행 상태·발행 여부는 계산하지 않고 내용은 일반 텍스트입니다(HTML 렌더링 계약 아님).
- `linkPath`(V10 `event.link_path`, DEC-57): `/`로 시작, 200자 이하, `//`(`//host`·`://` 포함)·백슬래시·공백·제어 문자 없음. 위반은 422 `REQUEST_FAILED`입니다.
- 문의 `category`는 자유 텍스트이며 회원 식별자나 확정 enum이 아닙니다.
- **검증 순서**: DTO `@NotBlank`·`@Size`(컨트롤러 `@Valid`) → 서비스의 공백·기간 순서·모든 문자열 U+0000 재검증. U+00A0·U+2007·U+202F만 있는 값은 `@NotBlank`(`String.isBlank`)와 DB `CHECK (~ '[^[:space:]]')`를 통과하므로 서비스 `isNotBlank`가 400으로 거절합니다. 길이는 DTO만 검사합니다.
- 잘못된 요청은 Repository를 호출하지 않고 기존 필드·수정 시각을 보존합니다.
- 답변은 URL의 문의에 속해야 합니다. 답변이 남은 문의 삭제는 409이고 cascade하지 않습니다(운영 레코드 관계 보호이지 회원 소유권 검사가 아님).

요청 예시(실제 자격은 문서·소스에 기록하지 않음):

```json
{ "title": "이벤트 안내", "body": "이벤트 설명", "startsAt": "2026-11-05T00:00:00Z", "endsAt": "2026-11-06T00:00:00Z" }
```

## 회원 Bearer API

경로는 모두 `/api/v1/operations` 기준입니다. 끝에 슬래시를 붙이지 않습니다.

### 신고·회원·관리자·고객지원

| 메서드·경로 | 권한 | 설명 |
|---|---|---|
| `POST /reports` | 로그인 회원 | 신고 접수, 201 |
| `GET /reports/mine` | 로그인 회원 | 내 신고 |
| `GET /reports?status=` | `rights` | 운영 목록 |
| `GET /reports/{id}` | 신고자·작품 소유자·`rights` | 상세(+`history`) |
| `POST /reports/{id}/evidence` | 신고자 | 증거 보완 |
| `POST /reports/{id}/explanations` | 작품 소유자 | 소명 등록 |
| `GET /reports/{id}/explanations` | 신고자·작품 소유자·`rights` | 소명 `{ items: History[] }` |
| `POST /reports/{id}/review` | `rights` | 검토 |
| `POST`·`DELETE /reports/{id}/restriction` | `rights` | 대상 제한·해제(Content 작품·회차·세계관 제한 API) |
| `POST /reports/{id}/evidence-requests` | `rights` | 증빙 요청 |
| `GET /members?role=&q=&sort=` | `users` | Core 회원 목록(관리자 Bearer 그대로 전달) |
| `PUT`·`DELETE /members/{id}/restriction` | `users` | Core 이용 제한·해제 |
| `GET /admins` | `admins` | Core `role=ADMIN` + `permissions` |
| `POST /admins` | `admins` | 알려진 키 1개 이상 검증 → Core 생성 → 권한 저장, 201 |
| `POST /support/inquiries` | 로그인 회원 | 문의 접수, 201 |
| `GET /support/inquiries/mine` | 로그인 회원 | 내 문의 |
| `GET /support/inquiries?status=WAITING\|ANSWERED` | `feedback` | 목록(최신 100개) |
| `GET /support/inquiries/{id}` | 작성자·관리자 | 상세 |
| `POST /support/inquiries/{id}/replies` | `feedback` | 답변 등록, 201 |
| `PUT`·`DELETE /support/inquiries/{id}/replies/{replyId}` | `feedback` | 답변 수정·삭제 |
| `GET /admin/activities` | `admins` | 관리자 활동 기록 최신 100개 |

- 신고 변경 POST/DELETE는 200과 갱신된 상세(`history` 포함)입니다. 증거 보완·소명·증빙 요청 본문은 1~5000자입니다([신고·회원·관리자 계약](../../docs/design/operations-member-report-contract.md)).
- **신고 대상**(V11): `targetType`이 `work`(기본)·`episode`·`world`입니다.
  - `work`는 `workId`이고 Content 운영 작품 목록에서 공개(`visibility` public)·미제한 작품만 받습니다.
  - `episode`는 `workId`+`episodeNumber`이고 위 조건에 더해 그 회차가 발행(`publicationStatus` published)·미제한이어야 합니다.
  - `world`는 `worldId`가 필수(없으면 400)이고 공개(`visibility` public·`published`·미제한) 세계관만 받습니다.
  - 비공개·제한·저장 버전 없음·미발행·없는 대상은 모두 같은 404이고 제목·이름을 싣지 않아 존재가 드러나지 않습니다. 종류가 묻지 않는 id는 무시합니다.
- 응답 `Report`에는 `targetType`·`episodeNumber`·`worldId`·`worldName`이 있습니다. world 신고는 `workId`·`workTitle`·`workOwnerId`가 null이라 신고자와 `rights` 관리자만 보고 소명 흐름이 없습니다.
- **고객지원 문의**: 응답은 답변을 오래된 순으로 담은 `SupportInquiry`이고 `status`는 답변 유무로 계산합니다. `member_id`(V6)가 있는 문의만 다뤄 서비스 토큰으로 만든 레코드는 404입니다. 다른 사람의 문의는 404, 접수 검증은 `/inquiries`와 같습니다(category·title 앞뒤 공백 제거)([고객지원 문의 계약](../../docs/design/operations-support-inquiry-contract.md)).
- **활동 기록**: 수행자 닉네임은 Core 관리자 목록으로 채웁니다([활동 기록 계약](../../docs/design/operations-admin-activity-contract.md)). 기록 종류는 [활동 기록 종류](#관리자-활동-기록-종류)를 봅니다.

### 콘텐츠 운영 (Content 중계)

| 메서드·경로 | 권한 | Content 내부 API → 응답 |
|---|---|---|
| `GET /works` | `works` | `GET /internal/v1/works` 전체 목록을 `{ items }` |
| `PUT`·`DELETE /works/{id}/restriction` | `works` | 내부 제한 API → `{ workId, ownerId, title, restricted }` |
| `GET /works/{id}/fork-integrity` | `works` | 포크 정합성 점검([계약](../../docs/design/fork-integrity-contract.md)) |
| `GET /works/{id}/episodes` | `works` | 회차 목록 `[{number,title,publicationStatus,restricted,inherited}]`(본문 없음·번호순) **맨 배열** |
| `PUT`·`DELETE /works/{id}/episodes/{number}/restriction` | `works` | 회차 제한·해제 → 그 회차 한 원소 |
| `GET /comments` | `comments` | `GET /internal/v1/comments` 전체(숨김 포함, 원문 `body`) `{ items }` |
| `PUT`·`DELETE /comments/{commentId}/hidden` | `comments` | 숨김·게시 복구 → `OperationsComment`([댓글 계약](../../docs/design/operations-comment-contract.md)) |
| `GET`·`POST /genres`, `PATCH /genres/{code}`, `PUT /genres/order` | `works` | `/internal/v1/genres` JSON 그대로, 추가 201([장르 계약](../../docs/design/genre-management-contract.md), DEC-56) |
| `GET /world-studios` | `works` | 세계관 목록 `[{worldId,ownerId,name,visibility,published,restricted,genre,linkedWorkId,createdAt}]`(지우지 않은 전체·최신순)에 `ownerName`을 더한 **맨 배열** |
| `PUT`·`DELETE /world-studios/{id}/restriction` | `works` | 세계관 제한·해제 → 그 세계관 한 원소(`ownerName` 없음) |
| `GET`·`POST /card-categories`, `PATCH /card-categories/{code}`, `PUT /card-categories/order` | `works` | `/internal/v1/card-categories` JSON 그대로, 추가 201. 목록은 **맨 배열**(숨김 포함·`position` 순, 삭제 없음) |
| `GET /feedback-reports?status&page&size` | `feedback` | `/internal/v1/feedback-reports`의 `{items,page,size,totalElements,totalPages}`. 읽기만([제보 계약](../../docs/design/feedback-report-suggestion-contract.md#운영자-열람-750-사용자-결정-2026-11-24)) |

- 작품·회차·세계관 운영은 [작품 조회 계약](../../docs/design/operations-work-contract.md)과 [콘텐츠 운영 관리 확장](../../docs/design/operations-work-contract.md#콘텐츠-운영-관리-확장-회차세계관카드-카테고리-2026-11-23)을 따릅니다.
- 모두 권한 확인이 Content 호출보다 먼저이고 서비스 트랜잭션이 없습니다. 작품·댓글 조치는 신고 이력을 남기지 않습니다.
- 댓글 `commentId`·`workId`·`authorId`는 String입니다(Content id·author_id가 varchar). 비 UUID 한 행이 목록 전체를 502로 만들지 않고 목록의 id로 그대로 조치할 수 있습니다.
- 세계관 `ownerName`은 Core `POST /internal/v1/members/nicknames`(운영 서비스 토큰만, 200개씩)로 채우고 없으면 null입니다. 닉네임 조회가 실패하면 이름을 비운 채 내보내지 않고 502입니다.
- 세계관 제한은 공개 세계관 경로(목록·상세·카드 검색·이미지·가져오기)만 막고 연결된 소설 위키·Fork 이어받기는 건드리지 않습니다.
- 장르 오류 `code`: `GENRE_NAME_TAKEN`·`GENRE_FEATURED_LIMIT`. 카드 카테고리: `CARD_CATEGORY_NAME_TAKEN` 409, 입력·순서 오류 422. 회차: Fork가 물려받은 회차 409 `EPISODE_INHERITED`.
- 독자 제보는 처리(확인·답변·상태 변경)가 작가 몫이라 쓰기·활동 기록·저장이 없습니다. 쿼리는 있는 것만 넘기며 `page`·`size`가 숫자가 아니면 400입니다.

### 크레딧 (Core 중계)

| 메서드·경로 | 권한 | Core 내부 API → 응답 |
|---|---|---|
| `GET /credits/members/{memberId}` | `credits` | `/internal/v1/credits/members/{memberId}` 종류별 잔액·내역 |
| `POST /credits/members/{memberId}/grants`, `…/revocations` | `credits` | `{amount, reason}` → 201 갱신된 잔액 |
| `POST /credits/balances` | `credits` | `/internal/v1/credits/balances`, `{memberIds:[…]}` → **맨 배열** `[{memberId,total}]`(없는 회원은 빠짐) |

- 관리자 Bearer를 그대로 전달하고 권한 확인이 Core 호출보다 먼저입니다([크레딧 운영 계약](../../docs/design/operations-funnel-credit-contract.md#2-크레딧-운영-core-정본--운영-중계), DEC-57).
- 금액(정수 1~100,000)·사유(앞뒤 공백 제거 뒤 1~200자)·잔액 안 회수·최대 100명은 Core가 판단합니다. 운영은 검사하지 않고 빠진 값은 null로, `1.5`도 그대로 보냅니다.
- Core의 404·409 `CREDIT_INSUFFICIENT`·422 `INVALID_CREDIT_REQUEST`는 상태·안내 문구·`code`를 그대로 전하고 그 밖의 실패는 502입니다.
- 지급·회수 성공 뒤에만 활동 기록을 남깁니다. 중복 방지 키가 없어 화면 버튼 잠금으로만 막고, Core 성공 뒤 기록 저장이 실패하면 500이지만 적용된 상태입니다(다시 보내면 한 번 더 적용). 묶음 잔액은 조회라 기록하지 않습니다.

### 공지·이벤트 관리와 공개 조회

| 메서드·경로 | 권한 | 설명 |
|---|---|---|
| `GET /admin/notices`, `GET /admin/notices/{id}` | `notices` | 최신 100개·상세 |
| `POST /admin/notices` / `PUT`·`DELETE /admin/notices/{id}` | `notices` | 201 + `Location` / 수정 / 204 |
| `GET /public/notices`, `GET /public/notices/{id}` | 없음 | 최신 100개·상세 |

[이벤트 관리자·공개 API](#이벤트-관리자공개-api)는 아래 절에 있습니다.

- 공지 관리는 `notices` 권한 검사가 입력 검증·저장소 호출보다 먼저라 JSON 형식이 맞으면 비관리자는 입력과 무관하게 403입니다. `AdminNoticeService`가 `NoticeRequest`의 `@NotBlank`·`@Size`를 직접 검증해 위반은 400입니다.
- 공백·U+0000 검증·정렬·응답 DTO는 `/notices`의 `NoticeService`를 재사용합니다([공지 계약](../../docs/design/operations-notice-contract.md)).
- 공개 조회(`PublicSecurityConfig`)는 인증 필터가 없어 Bearer·서비스 토큰이 있어도 결과가 같습니다. 서비스 토큰 체인은 나머지 경로를 그대로 소유합니다.

### 하위 호출 공통 규칙

- Core·Content 하위 400/404/409는 상태를 보존하고(문구는 일반 문구) 그 밖의 실패는 502 `UPSTREAM_FAILED`입니다. 성공·이력으로 숨기지 않습니다.
- 포크 정합성 점검과 장르·회차·세계관·카드 카테고리·제보·크레딧 API는 `upstream(keepMessage = true)`로 하위 안내 문구를 `message`에 전하고, 하위가 `code`를 보내면 그 코드를 씁니다(없으면 상태별 일반 코드, 422는 `REQUEST_FAILED`).
- timeout은 고정(connect 2s, read 5s, AI 호출만 read 30s)이고 재시도는 없습니다.
- Content 호출(신고 접수의 작품 조회, 제한·해제)은 DB 트랜잭션 밖에서 실행합니다. 성공 뒤 신고 갱신·이력·활동 기록만 한 트랜잭션으로 저장하고, 조회 뒤 신고가 바뀌었으면 `@Version`이 409로 거절합니다.
- 제한·해제 후 저장이 실패하면 Content만 바뀐 상태입니다(분산 트랜잭션 없음). Content PUT/DELETE가 멱등이라 같은 요청을 다시 보내면 맞춰집니다.

## 이벤트 관리자·공개 API

[이벤트 계약](../../docs/design/operations-event-contract.md)대로 `EventService`의 저장·검증을 재사용합니다. `linkPath`([DEC-57 계약](../../docs/design/operations-funnel-credit-contract.md#3-이벤트-이동-기능표-70))는 관리자 등록·수정·목록과 공개 응답에 모두 실립니다.

| 경로 | 인증 | 동작 |
|---|---|---|
| `/api/v1/operations/admin/events` `GET`·`POST`, `/{id}` `GET`·`PUT`·`DELETE` | 회원 Bearer + `operator` + `events`(없으면 401/403) | 최신 등록순(`createdAt DESC, id DESC`) 최대 100개, 등록 201 + `Location`, 삭제 204, 없는 id 404 |
| `/api/v1/operations/public/events` `GET`, `/{id}` `GET` | 없음 | 같은 목록·상세(종료된 이벤트 포함), 쓰기 없음 |

- 관리자 API는 권한 확인 뒤 `AdminEventService`가 `EventRequest`를 검증하고 `EventService`가 공백·기간 순서·U+0000을 검증합니다. 목록은 page 0·size 100 고정이며 페이지 매개변수를 받지 않습니다.
- 서비스 토큰 `/events`는 그대로이고 브라우저에 열지 않습니다.

## 대시보드·LLMOps·경고 API

[DEC-55 계약](../../docs/design/operations-llmops-contract.md)·[AI 파이프라인 계약](../../docs/design/operations-ai-pipeline-contract.md)(DEC-58)을 따릅니다. 지표는 요청마다 Langfuse를 다시 읽습니다(캐시 없음).

![운영 대시보드: 회원 수·AI 요청·실패율·비용·대기 업무·사용자 여정 지표](../../docs/deliverables/llm-web-app/assets/service-metrics.jpg)

### 대시보드

| 메서드·경로 | 권한 | 응답 |
|---|---|---|
| `GET /dashboard` | 운영자 누구나 | 아래 칸 |

| 칸 | 출처 | 실패 시 |
|---|---|---|
| 회원 수 | Core `members/stats` | `null` + `unavailable:["core"]` |
| 오늘(한국 날짜)·7일 AI 요청·실패율·비용 | Langfuse | `null` + `langfuse`. 요청 0건 기간의 `failureRate`는 `null` |
| `pending` 답변 대기 문의·접수 신고 | 운영 DB | 항상 채움 |
| `pending.authorReviews` 작가 검토 대기 | Content | `null` + `content` |
| 미확인 경고 수 | 운영 DB | — |
| `funnel` 사용자 여정 | Content `GET /internal/v1/operations/funnel`(전체 기간) 모양 그대로 | 마지막에 읽어 이 칸만 `null`. Content가 이미 실패했으면 다시 부르지 않음 |
| `jobs {running, failedLast24h}` | 운영 `job_run` + Content 전처리 + Langfuse 회귀 평가 | Content 실패 시 `null`(+`content` 한 번), 평가를 못 읽으면 평가를 뺀 값을 보이지 않고 `null`(+`langfuse` 한 번) |

- 실패를 0으로 바꾸지 않습니다(Langfuse 응답을 읽지 못한 경우 포함).
- `running` = `job_run` 대기·실행 중 + Content `queued`·`running`·`loading` + 실행 중인 평가. `failedLast24h` = 24시간 안에 끝난 `job_run` 실패 + Content 실패 + 시작이 24시간 안인 실패한 평가. Content는 최신 100건, 평가는 끝난 시각이 없어 최신 50개만 읽습니다.
- 운영 기록·Content는 `JobCountService.counts()`, 평가는 `evaluationCounts()`로 따로 셉니다. `job_failed` 경고는 `counts()`만 써서 Langfuse가 내려가도 판정이 계속됩니다. 평가는 Content 집계 뒤에만 읽고 앞서 실패한 출처는 다시 읽지 않습니다.

### LLMOps

![LLMOps 파이프라인: 고정 노드별 호출 수·오류·p95 지연](../../docs/deliverables/llm-web-app/assets/llmops-pipeline.jpg)

| 메서드·경로 | 권한 | 동작 |
|---|---|---|
| `GET /llmops/traces?from&to&feature&status&userId&requestId&page` | `llm` | trace 목록 `{ items, page, size, total }` |
| `GET /llmops/traces/{id}` | `llm` | trace 상세(루트와 모든 하위 관측 시간순) |
| `GET /llmops/metrics?from&to&groupBy=day\|feature\|model` | `llm` | 지표. 기본 최근 7일·`day`, 날짜 키는 한국 날짜 |
| `GET /llmops/pipeline?from&to` | `llm` | 파이프라인 `{nodes:[{id,label,next,standalone,count,errors,p95LatencyMs,promptNames}]}` |
| `GET /llmops/pipeline/{nodeId}/records?from&to&level&page` | `llm` | 노드 observation 최신순 `{items, page, size, total}` |
| `GET /llmops/prompts`, `GET /llmops/prompts/{name}` | `llm` | 버전·라벨·생성 시각·최신 평가·`effectiveModel`·`modelSource` |
| `POST /llmops/prompts/{name}` | `llm` | 새 버전 등록, 201(라벨 없음). 본문 `{prompt, type?: text\|chat, config?, commitMessage?}` |
| `PUT /llmops/prompts/{name}/candidate` `{version}` | `llm` | 후보 라벨 `candidate-<version>` 등록 |
| `PUT /llmops/prompts/{name}/production` `{version}` | `llm` | `production` 라벨 이동(서비스 반영·이전 버전 복원) |
| `POST /llmops/prompts/{name}/optimizations` `{version, maxMetricCalls?}` | `llm` | 프롬프트 자동 개선(GEPA, #823) 요청, 202 `{accepted, prompt, version, maxMetricCalls}` |
| `GET`·`POST /llmops/models` | `llm` | Langfuse 모델 정의 조회·등록(201). 본문 `{modelName, matchPattern, inputPrice?, outputPrice?}`(토큰당 USD) |
| `GET /llmops/evaluations`, `GET /llmops/evaluations/{runId}` | `llm` | 평가 Run(Experiment) 목록·상세 |
| `POST /llmops/evaluations` | `llm` | 회귀 평가 실행 요청(AI에 위임), 202 `{runId, dataset, prompt, version, status}` |
| `GET /llmops/datasets` | `llm` | 평가 세트 **배열** `[{name, prompt, kind, itemCount, lastItemAt, description}]` |
| `GET /llmops/datasets/{name}/items?page=1&size=20` | `llm` | `{items:[{id, input, expectedOutput, metadata}], total}`. `page` 1부터, `size` 1~100(밖이면 400) |
| `POST /llmops/datasets/{name}/items` | `llm` | `multipart` `file`(.jsonl) + `copyrightConfirmed=true` → 201 `{created, kind, notice}` |
| `GET /llmops/leak-checks` | `llm` | 정보 누설 표본 검사 결과 최신 100개 |
| `GET`·`PUT /llmops/settings` `{leakSampleRate}` | `llm` | 누설 검사 표본 비율(0~1, 기본 0.1) |

목록 응답은 `{ items }`이고 trace 목록과 노드 기록만 `{ items, page, size, total }`(쪽 0부터, 20건 고정)입니다.

**trace**
- 목록은 **끝난 요청**(루트 관측 metadata `status`가 있는 것)을 traceId로 합쳐 한 줄로 보입니다. 대기·취소 요청은 status가 없어 요청이 아니며, 재개된 turn은 가장 최근에 끝난 요청 기준입니다. Langfuse v4 Observations API v2를 씁니다.
- 기능은 태그 `feature:<키>`(없으면 루트 이름), 상태는 루트 metadata `status`, 지연은 루트 지연입니다. 토큰·비용은 trace generation 합(Metrics API v2, 쪽마다 한 번), `total`은 Metrics API v2의 루트 수입니다.
- `status`·`requestId`는 루트 metadata `status`·`request_id` 일치 필터이고 기간과 모든 필터는 Langfuse `filter` 매개변수에 담습니다.
- 상세 입력·출력은 루트 값(없으면 가장 이른 입력·마지막 generation 출력)이고 JSON 문자열은 JSON으로 되돌립니다. 단계마다 `parentObservationId`와 `input`·`output`·`metadata`가 있어 실행 흐름 트리를 그릴 수 있습니다.
- 칸마다 앞 8,000자까지(JSON 글은 JSON으로, 넘으면 앞 8,000자만 글로)입니다. `metadata`에서는 SDK가 붙인 `scope.`·`resourceAttributes.` 키를 빼고 남는 키가 없으면 null입니다.

**지표**
- 요청·실패율·시간 초과율·p50/p95 지연은 status가 있는 루트만 셉니다. 끝난 요청이 없는 행의 비율·지연과 측정 지연이 없는 p50/p95는 `null`이고, 요청·토큰·비용이 모두 없는 행은 뺍니다.
- 토큰·비용은 모든 루트의 generation 합입니다. 사용자는 루트 metadata `credit_reservation_id`가 있는 trace, 나머지는 플랫폼이며 끝난 요청이 둘인 trace의 generation은 가장 최근 요청에 한 번만 셉니다.
- 채택률·승인률은 Content 통계(분모 0이면 `null`), 필터 복원률은 `null`입니다.

![LLMOps 지표: 기간·기능·모델별 요청·실패율·지연·토큰·비용](../../docs/deliverables/llm-web-app/assets/llmops-metrics.jpg)

**파이프라인**
- 노드 20개는 `llmops/service/PipelineNodes.kt`에 고정입니다: 요청·Guard·메인·업무 Agent 7, 인물 시뮬레이션의 NovelBrain 기억 회상·도구·승인 반영, 단독 기능 7.
- `next`는 흐름의 선입니다. 업무 Agent는 결과를 메인에 돌려줘 `next`에 `main`이 있어 순환이 생기고, 승인 반영이 있는 `writing`·`world`·`character_simulation`만 `apply`로, `apply`는 Content MCP 도구 `mcp`로 이어집니다.
- 업무 Agent·도구 노드는 태그 `feature:orchestration` 요청의 observation을 **이름 목록**(`step.story_context`·`step.writing_editing`·`step.world.apply`·`mcp.*` 등)으로 가릅니다. 단독 노드는 태그 `feature:<키>` 요청 안에서 그 키로 시작하는 이름입니다(`rating_direct`는 `rating` 요청, `writing_editing`은 `writing`으로 시작하는 이름).
- 이름이 같은 observation(`rating.generation`·`world_review*`)도 요청 종류별로 따로 셉니다. Metrics API v2가 이름·level·프롬프트로 묶어 세어 건수는 정확하고(요청 종류마다 건수·지연 2번씩, 모두 4번 읽음), p95는 노드 이름별 p95 중 최댓값입니다.
- 기본 기간은 최근 7일이고 비었거나 거꾸로면 400입니다.
- 노드 기록 항목은 `{id, traceId, name, type, startTime, latencyMs, level, statusMessage, model, promptName, promptVersion, input, output, metadata}`입니다. 최신 1,000개까지만 닿아 쪽 50부터 400이고 `total`은 Metrics API v2 건수입니다.
- `latencyMs`는 시작~종료 밀리초(같은 밀리초 안이면 0, 종료 없으면 null)입니다. 입력·출력·메타데이터 8,000자·키 제외 규칙은 trace와 같습니다.
- `level`은 `DEBUG`·`DEFAULT`·`WARNING`·`ERROR` 하나(없으면 전체, 그 밖은 400)입니다. Guard 거절은 level이 아니라 출력 `allowed=false`(level DEFAULT)라 이 필터로 걸러지지 않습니다. 없는 `nodeId`는 404이고 다른 검사보다 먼저입니다.

**프롬프트·모델**
- `modelSource`(#868)는 버전이 고른 모델이면 `version`, AI 내부 `GET /internal/v1/prompts/default-models`의 기본 모델이면 `default`, AI가 답하지 못하면 둘 다 `null`입니다. 읽을 때마다 AI를 한 번 부르고 실패해도 화면은 뜹니다.
- 후보 등록은 Langfuse 라벨이 한 버전에만 있어 버전 번호를 넣고 여럿 공존합니다. 평가 세트가 있는 프롬프트는 그 세트의 최신 Run 통과가 필요하고 아니면 409 `EVALUATION_REQUIRED`(#787)입니다.
- production 이동은 자기 후보 라벨이 없으면 409 `CANDIDATE_REQUIRED`입니다. 이전 버전 복원도 후보로 등록한 뒤 합니다.
- 자동 개선은 `character_simulation.act`·`character_simulation.narrate`의 텍스트 버전만 됩니다(아니면 422 `OPTIMIZATION_UNSUPPORTED`). `maxMetricCalls`는 1~500·기본 150(밖이면 400), 없는 버전 404, AI가 같은 프롬프트 개선 실행 중이면 409 `OPTIMIZATION_RUNNING`, 그 밖의 AI 실패 502입니다. 새 버전 저장·평가는 AI 워커가 하고 후보 등록은 사람이 합니다.

**평가·데이터셋**
- 평가 상세만 문항별 결과 `items:[{itemId, scores, failed, error?}]`를 싣습니다. Langfuse `GET /api/public/experiment-items`로 항목 점수를 읽고(본문 없음) 실패 먼저·항목 id 순 앞 100개입니다.
- 문항 실패 = 항목 오류(생성 실패 level ERROR, 끝난 Run에서 점수 없음)·`pov_ok` 0·지표 하나라도 0.5 미만. 실행 중 Run의 점수 없는 항목은 대기(`failed=false`·`scores={}`)입니다.
- 데이터셋 `kind`는 `gate`(프롬프트 짝 세트)·`pool`(`optimize.<게이트>`)·`general`입니다. `prompt`는 그 세트를 평가 세트로 가진 프롬프트(`PromptService` 짝 상수 역참조, 없으면 `null`), `itemCount`는 전체 문항 수, `lastItemAt`은 문항 `createdAt`·`updatedAt` 중 가장 늦은 시각(ISO-8601 UTC, 없으면 `null`)입니다. 세트마다 문항을 모두 읽습니다.
- 업로드는 줄마다 `{input, expectedOutput, metadata?}`이고 `expectedOutput`은 필수, 세트 종류별로 채점기가 읽는 칸(`metadata.judge`·`input.question`·정답표 등)이 더 필요합니다. 짝 세트(gate↔pool) 포함 이미 있는 `input`은 거절하고 풀의 `metadata.split`이 없으면 입력 해시로 정합니다. 전부 아니면 무입니다.
- gate에 올리면 `notice`가 '다음 평가에서 기준 버전을 다시 평가해요(비용 발생)'입니다. 형식·확인·크기(500줄·2 MB)·없는 세트·Langfuse 실패의 오류 코드는 [계약](../../docs/design/operations-llmops-contract.md#평가-데이터셋-api-868)을 봅니다.

**평가 결과 읽기(Langfuse v4)**
- AI가 평가를 시작하면 Run(Experiment)이 `<프롬프트>@v<버전>-<UTC yyyymmddTHHMMSSZ>-<hex6>` 이름과 metadata(문자열) `prompt`·`version`·`dataset`·`tolerance`·`baselineRun`·`baselineVersion`으로 생깁니다. 끝나면 Run 수준 점수로 지표 평균(NUMERIC, 점수 metadata `baseline`·`delta`·`tolerance`)과 판정 `passed`(BOOLEAN)를 씁니다.
- 운영은 `GET /api/public/experiments`(시작 시각 하한 필수라 최근 1년, 이름 필터는 상세에서)로 Run을 읽고, 점수는 `GET /api/public/v3/scores?experimentId=<id,…>&fields=details,subject`로 한 번에 읽어 `subject`(`kind=experiment`)로 맞춥니다(v3 BOOLEAN 값은 `true`/`false`).
- 평가 Run은 이름 형식(마지막 `@v<번호>-…`)으로, 아니면 metadata `prompt`·`version`으로 알아보며 둘 다 없으면 건너뜁니다.
- `passed` 점수가 있으면 `completed`(통과는 true/1.0), 없으면 `running`, 시작 후 2시간이 지나도 없으면 `failed`입니다. `runId`는 Run 이름(AI `POST /internal/v1/evaluations`의 `runName`)이고 목록은 최신 50개입니다.

### 경고

| 메서드·경로 | 권한 | 동작 |
|---|---|---|
| `GET /alerts?status=open\|acknowledged\|resolved` | `llm` 또는 `jobs` | 경고 목록 최신 100개 |
| `PUT /alerts/{id}` `{status, note}` | `llm` 또는 `jobs` | 확인(`acknowledged`)·조치 완료(`resolved`) |
| `GET /alerts/rules` | `llm` | 경고 기준 |
| `PUT /alerts/rules/{key}` `{threshold, windowMinutes, enabled}` | `llm` | 기준 변경. 비율은 0~1, 값 없이 켤 수 있는 것은 `leak_suspected`뿐 |

- 상태는 열림→확인→해결만 됩니다. 해결된 경고·같은 상태 반복은 409이고 동시 처리의 늦은 쪽은 낙관적 락(`version`)으로 409 `CONFLICT`입니다.
- 한 규칙의 미해결(열림·확인) 경고는 하나이고 `AlertRaiser`가 만듭니다(부분 UNIQUE가 경합도 막음).
- 만든 뒤 `llm` 또는 `jobs` 권한 운영자마다 `operations.alert.raised`를 `storyfork.events`로 발행합니다([알림 사건 계약](../../docs/notification-event-contract.md), `target` `{type:"alert", id}`). 발행 실패는 로그만 남기고 경고는 남습니다(Outbox 없음).
- 수신자는 `admin_permission` 기준이라 Core 운영자 자격을 잃은 옛 권한 행도 받을 수 있습니다.

### 작업 감시·정기 작업

| 메서드·경로 | 권한 | 동작 |
|---|---|---|
| `GET /jobs/runs?status&kind&page` | `jobs` | 운영 정기 작업(`job_run`)·Content 전처리·회귀 평가 Run을 같은 `JobRun` 모양으로 새것부터. `{items, page, size, total, unavailable}` |
| `POST /jobs/runs/{id}/retry` | `jobs` | 실패 작업 수동 재실행, 202 |
| `GET /jobs/schedules` | `jobs` | 정기 작업 일정 목록 |
| `POST /jobs/schedules` | `jobs` | `{kind, cron, enabled?, params?}` 등록, 201 + `Location` |
| `PUT /jobs/schedules/{id}` | `jobs` | 전체 교체. 종류 변경 422 |
| `DELETE /jobs/schedules/{id}` | `jobs` | 취소(`enabled=false`, 삭제 없음) 후 일정 반환 |

- 일정은 등록된 handler의 `kind`만 받고, 읽을 수 없거나 100자를 넘거나 다시 발생하지 않는 cron은 422입니다.
- 재실행은 실패하지 않은 기록, 같은 일정에 대기·실행 중 기록이 있는 경우, 이미 재실행한 기록이면 409입니다. 새 `queued`·`manual` 기록을 커밋한 뒤 AI에 접수시키며 AI가 받지 않으면 502이고 새 기록은 failed입니다. 평가 Run은 재실행 대상이 아닙니다.
- 평가 Run은 `EvaluationService.recent`(권한 검사 없이 최신 50개를 점수와 함께 읽는 내부 읽기)에서 옵니다. `kind=evaluation`, `source=ai-evaluation`, Run 이름이 `id`·`targetId`, 생성 시각이 `startedAt`, `completed`는 `succeeded`(통과 여부 무관), `trigger`는 `manual`, 끝난 시각·진행률은 없고 실패에는 고정 사유가 붙습니다.
- 한 출처를 읽지 못하면 나머지는 보이고 `unavailable`에 `content-preprocessing`·`ai-evaluation`을 적습니다. `kind` 조건이 그 출처 종류가 아니면 부르지 않습니다. `(page+1)*size`가 1,000을 넘으면 400입니다.

## 내부 API

| 메서드·경로 | 자격 | 동작 |
|---|---|---|
| `POST /internal/v1/jobs/runs/{runId}/execute` (본문 없음) | `X-Internal-Token` | 선점하면 handler를 끝까지 동기 실행하고 200 + 끝난 `JobRun`(handler 실패도 failed 기록의 200). 선점 실패 409(실행·변경 없음), 없는 `runId` 404, 토큰 없음·틀림 401 |

```mermaid
sequenceDiagram
  participant S as 운영 스케줄러 tick 1분
  participant D as JobDispatcher
  participant A as AI
  participant W as AI 작업 워커 (Celery jobs)
  participant E as JobExecutionService
  S->>S: 오래 걸린 기록 닫기<br/>(queued 10분, running 30분)
  S->>S: 도래한 일정마다 queued job_run
  S->>D: 접수
  D->>A: POST /internal/v1/jobs {runId, kind}
  A-->>D: 202 (실패면 failed + 고정 사유)
  W->>E: POST /internal/v1/jobs/runs/{runId}/execute
  E->>E: queued→running 조건부 UPDATE (claim)
  E->>E: handler 실행, 상태·진행률·대상 기록
  E-->>W: 200 JobRun 또는 409
```

- 정기 작업은 스케줄러가 아니라 AI 작업 워커가 실행시킵니다([계약](../../docs/design/operations-funnel-credit-contract.md#4-작업-실행을-celery로-이관-리팩터링-2026-11-20-사용자-결정)). AI 접수 실패는 '작업을 AI 서비스에 접수하지 못했어요.'로 남깁니다.
- `JobRunRepository.claim`이 조건부 UPDATE 한 번으로 선점해 병렬 워커·재배달에도 handler는 한 번만 돕니다.
- tick은 일정을 보기 전에 `queued` 10분·`running` 30분을 넘은 기록을 failed+'작업 워커 응답 없음'으로 닫습니다. 30분을 넘겨 도는 handler는 실패로 기록된 뒤 끝나면 자기 결과로 덮어씁니다.
- 닫기와 AI 접수 실패 처리는 읽은 상태일 때만 바꾸는 조건부 UPDATE(`JobRunRepository.close`)라 그사이 선점·완료된 기록을 덮어쓰지 않습니다. 접수 응답을 잃어도 워커가 선점했으면 접수된 것으로 봅니다. 재시작 때는 `running`을 failed로 닫습니다.

작업 종류마다 `ScheduledJobHandler` 빈 하나(`kind`, `run(params)`)가 있습니다.

| 작업 `kind` | 실행 내용 (`jobs/service/LlmopsJobHandlers.kt`) |
|---|---|
| `llm_alert_check` | `LlmAlertCheckService.run()`: 켜진 AI 경고 규칙을 최근 구간 Langfuse 루트·generation 집계와 비교(같은 구간은 한 번만 읽음). 문구의 1 미만 금액·비율은 유효숫자 2자리라 `$0.00`·`0.0%`로 보이지 않음 |
| `leak_sample_check` | `LeakSampleCheckService.run(from, to)`: 아래 누설 검사. 직전 구간 기본 60분, `params.windowMinutes` 1~10080 |
| `regression_eval` | `params`의 `dataset`·`prompt`·`version`(셋 다 필수, 없거나 형식이 틀리면 AI를 부르지 않고 실패)으로 AI에 평가 요청, Run 이름을 `targetId`에 남김. 성공은 AI가 받았다는 뜻 |
| `alert_cleanup` | `AlertCleanupService.run()`: 90일 지난 해결 경고 삭제 |

- 실행 기록의 `done`은 서비스가 알려 준 수(만든 경고·의심 판정 답변·지운 경고)입니다.
- **누설 검사**: 끝난 요청이 있는 `metadata.fork=true` trace를 한 번씩 표본 비율로 뽑아 답변(루트 출력, 없으면 마지막 generation 출력)을 Content의 원작 비공개 카드·미발행 회차 제목과 글자 대조합니다. 걸린 것만 사용자 질문(루트 input의 `request`, 없으면 null)과 함께 AI 누설 판정에 넘기고, 걸린 게 없으면 AI를 부르지 않고 `suspected=false`입니다. 작품별 Content 호출은 실행당 한 번이고, 의심이면 `leak_suspected` 경고입니다.
- **`job_failed` 규칙**: 규칙 `windowMinutes` 안에 끝난 `job_run` 실패 + Content 전처리 실패(`JobCountService.counts()`)가 `threshold` 이상이면 값=건수로 만듭니다. 0건이면 기준이 0이어도 만들지 않고 미해결 경고가 있으면 다시 만들지 않습니다.
- Langfuse(AI 규칙)와 Content(`job_failed`)는 따로 읽어 한쪽이 내려가도 다른 쪽은 평가하고, 읽지 못한 쪽이 있으면 둘 다 시도한 뒤 실행 기록이 실패합니다.

## 관리자 활동 기록 종류

성공 뒤 `AdminActivityService.record`로 수행자·시각·대상·내역을 남깁니다. 운영 DB만 바꾸는 조치(신고 검토·증빙 요청, 공지·이벤트, 문의 답변, 경고 처리, 일정 변경)는 변경과 기록을 한 트랜잭션으로 저장해 기록이 실패하면 변경도 롤백됩니다.

| 영역 | 기록 (대상 종류·ID·내역) |
|---|---|
| 회원·관리자 | `MEMBER_RESTRICT`·`MEMBER_UNRESTRICT`, `ADMIN_CREATE` |
| 신고 | `REPORT_REVIEW`, `REPORT_REQUEST_EVIDENCE` |
| 작품·댓글 | `WORK_RESTRICT`·`WORK_UNRESTRICT`, `COMMENT_HIDE`·`COMMENT_UNHIDE` |
| 회차 | `episode.restrict`·`episode.unrestrict` (`episode`·`<작품 ID>:<회차 번호>`·회차 제목) |
| 세계관 | `world.restrict`·`world.unrestrict` (`world`·세계관 ID·이름) |
| 장르 | `GENRE_CREATE`·`GENRE_UPDATE` (`GENRE`·코드·이름), `GENRE_REORDER` (`GENRE`·`order`·새 순서의 코드 목록) |
| 카드 카테고리 | `card_category.create`·`card_category.update` (`card_category`·코드·이름), `card_category.reorder` (`card_category`·`order`·코드 목록) |
| 크레딧 | `CREDIT_GRANT`·`CREDIT_REVOKE` (`MEMBER`·회원 ID·`<금액> · <사유>`) |
| 공지·이벤트·문의 | `NOTICE_*`·`EVENT_*`(`CREATE`·`UPDATE`·`DELETE`), `INQUIRY_REPLY_CREATE`·`_UPDATE`·`_DELETE` |
| 프롬프트·모델 | `PROMPT_CREATE`·`PROMPT_CANDIDATE`·`PROMPT_PROMOTE` (`PROMPT`·이름·`v<번호>`), `PROMPT_OPTIMIZE`, `MODEL_CREATE` (`MODEL`·모델 id·이름) |
| 평가·데이터셋 | `EVALUATION_RUN` (`EVALUATION`·Run 이름·`데이터셋 · 프롬프트 v<번호>`), `DATASET_UPLOAD` (`DATASET`·세트 이름·`<kind> · <건수>건 · <파일 이름>`) |
| 경고·설정 | `ALERT_ACKNOWLEDGE`·`ALERT_RESOLVE` (`ALERT`·경고 id·규칙 키), `ALERT_RULE_UPDATE` (`ALERT_RULE`·규칙 키·`threshold=… windowMinutes=… enabled=…`), `LLMOPS_SETTING_UPDATE` (`LLMOPS_SETTING`·`leak_sample_rate`·값) |
| 작업 | `JOB_SCHEDULE_CREATE`·`_UPDATE`·`_CANCEL` (`JOB_SCHEDULE`·일정 ID·`<kind> · <cron>`), `JOB_RETRY` (`JOB_RUN`·기록 ID·kind) |

## 저장·동시성

**`operations` schema만** 씁니다. Flyway location `classpath:db/migration/operations`, 기본 schema `operations`, history `operations.operations_flyway_schema_history`입니다. Core/Auth·Content·WorldStudio의 이력·테이블을 읽고 쓰지 않고 다른 서비스 Entity/Repository 스캔을 추가하지 않습니다.

| 버전 | 테이블·내용 |
|---|---|
| V1 | `notice` |
| V2 | `event` |
| V3 | `inquiry`, `inquiry_reply` |
| V4 | `admin_permission`(샘플 관리자 12개 권한 시드) |
| V5 | `report`, `report_history` |
| V6 | 문의 작성자 `member_id`(회원 접수 문의만, 기존 서비스 토큰 레코드는 NULL) |
| V7 | `admin_activity`(삽입 전용) |
| V8 | `alert_rule`, `operation_alert`, `llmops_setting`, `leak_check_result`. Langfuse가 정본인 추적·프롬프트·평가는 저장하지 않음 |
| V9 | `scheduled_job`, `job_run` |
| V10 | `event.link_path` |
| V11 | 신고 대상 확장: `target_type`·`episode_number`·`world_id`·`world_name` 추가, world 신고용으로 `work_id`·`work_title`·`work_owner_id` NULL 허용, 종류별 id 구성 CHECK, 기존 행은 작품 신고 |

- Hibernate는 `ddl-auto=validate`, `open-in-view=false`, JDBC 시간대 UTC입니다. DDL 소유자는 운영 Flyway입니다.
- append-only인 신고 이력·권한·활동 기록을 뺀 Entity의 `@Version`이 겹치는 수정·삭제를 409로 드러냅니다. 공개 DTO에 version/ETag가 없어 **과거 화면의 순차적인 덮어쓰기까지 막는 revision 계약은 아닙니다**.
- 버전은 하나의 이력에서 순서대로 적용합니다. 앞선 migration이 빠진 배포를 하지 않고, CI는 실행마다 fresh 임시 PostgreSQL에서 V1부터 재생합니다. `outOfOrder`·이력 변경·DB reset으로 순서를 우회하지 않으며 공유 DB 폐기·복구는 별도 승인이 필요합니다.

## 오류

공통 오류 DTO는 `{ "code": "...", "message": "..." }`입니다. 원문 입력·토큰·SQL·예외 reason/stack을 넣지 않습니다.

| HTTP | code | 상황 |
|---|---|---|
| 400 | `INVALID_REQUEST` | 잘못된 UUID/JSON·필수 값·길이·U+0000·기간 순서 등 |
| 400 | `COPYRIGHT_CONFIRM_REQUIRED` | 데이터셋 업로드에 저작권 확인 없음 |
| 401 | `UNAUTHORIZED` | 토큰 없음·오류·중복, 서버 토큰 미설정, Bearer 없음 |
| 403 | `FORBIDDEN` | 허용되지 않은 경로·권한 없음 |
| 404 | `NOT_FOUND` | 레코드 없음, 다른 문의의 답변, 없는 경로 |
| 405 등 | `REQUEST_FAILED` | MVC HTTP 오류 상태를 보존하고 상세 reason은 숨김 |
| 409 | `CONFLICT` | 낙관적 동시성 충돌, 답변이 남은 문의 삭제, DB 참조 충돌 |
| 409 | `EVALUATION_REQUIRED` / `CANDIDATE_REQUIRED` / `OPTIMIZATION_RUNNING` | 후보 등록 평가 미통과 / 후보 아닌 버전 승격 / 개선 실행 중 |
| 413 | `DATASET_TOO_LARGE` | 데이터셋 크기 초과 |
| 422 | `REQUEST_FAILED` | 이벤트 `linkPath` 규칙 위반 |
| 422 | `OPTIMIZATION_UNSUPPORTED` | 자동 개선 대상이 아닌 프롬프트 |
| 422·409·404 | 하위 `code` | Core·Content가 보낸 code·문구를 그대로 전하는 API(크레딧·장르 등) |
| 500 | `INTERNAL_ERROR` | 예상하지 못한 실패, 성공 fallback 없음 |
| 502 | `UPSTREAM_FAILED` | Core·Content·Langfuse·AI 호출 실패(Langfuse 시각 형식 오류, v4 읽기 API 자체 404 포함). 상태·이력 미기록 |

- Langfuse에 없는 trace·프롬프트·평가는 404입니다.
- 오류 advice에 `basePackages` 같은 선택자를 두지 않습니다. 선택자가 있으면 컨트롤러가 정해지기 전 오류(없는 경로 404, 메서드 불일치 405)에 적용되지 않습니다. Spring `ErrorResponse` 계열(검증 실패·필수 파라미터 누락·`ResponseStatusException`·프레임워크 404/405)은 개별 핸들러 없이 `Exception` 공통 분기가 상태 코드별로 처리합니다.
- 원인은 서버 로그에만 남깁니다. 500은 `ERROR`로 원인 사슬·스택을, 502는 `WARN` 한 줄에 예외 클래스명(원인 사슬)·하위 HTTP 상태·요청 경로만 남깁니다.
- 502는 RestClient 예외 메시지에 하위 응답 본문·URL이 들어갈 수 있어 메시지·스택을 쓰지 않으며, 쿼리(회원 검색어 등)와 하위 본문이 로그에 남지 않습니다. 핸들러는 5xx만 기록하고 요청 본문·헤더·토큰·쿼리를 직접 쓰지 않습니다(500은 예외 메시지에 든 값까지는 거르지 않음).

## 한계

- trace 집계·목록은 기간 안 최신 루트 1,000건까지(목록은 쪽 50부터 400), 토큰 합은 Metrics API 1,000행까지입니다.
- 목록 `total`은 루트 수라 끝난 요청이 둘인 trace는 둘로 셉니다. 쪽의 토큰·비용은 한 주 전부터 읽어 그보다 오래 기다렸다 재개한 turn은 그 이후분만 보입니다.
- 평가는 최근 1년까지 읽어 그보다 오래된 평가는 승격 판정에서 없는 것으로 봅니다. 프롬프트 목록은 버전마다 Langfuse를 한 번씩 읽습니다.
- 누설 대조는 단순 부분 문자열이라 JSON 답변 안에서 이스케이프되는 제목(따옴표·줄바꿈)은 놓칩니다.
- 경고 기준을 동시에 바꾸면 마지막 저장이 이깁니다(경고 처리는 버전으로 409).
- 파이프라인 노드·observation 이름이 코드에 고정이라 AI에 새 Agent·observation이 생기면 `PipelineNodes.kt`도 고쳐야 합니다. 목록에 없는 이름은 세지 않고, 단독 요청 `manuscript_review`·`web_research`는 노드가 없으며, `retrieval`은 시뮬레이션이 불러도 작품 질문 노드에 셉니다.
- Metrics API 한 번에 1,000묶음(이름×level×프롬프트)까지 읽고, 노드 p95는 풀링 백분위가 아니라 이름별 p95의 최댓값입니다.
- 일정 재실행의 검사와 삽입이 원자적이지 않아 동시에 두 번 누르면 두 기록이 생길 수 있습니다.

## 관리자 UI 연결

| 화면 | 연결 |
|---|---|
| `/admin?tab=notices` | [독립 운영 패널](../../frontend/src/presentation/features/admin/view/OperationsPanels.tsx)이 `/admin/notices`에 저장 |
| `/admin?tab=events` | [이벤트 관리자·공개 API](#이벤트-관리자공개-api) |
| `/admin?tab=feedback` | 회원 문의는 `/support/inquiries`, 작가 검토 제보 표는 `/feedback-reports` 읽기 |
| `/me/inquiry` | `/support/inquiries` |
| `/me/notice`, `/me/event` | `/public/notices`, `/public/events` |

- `--mode mockup`만 별도 메모리 저장소입니다(새로고침 시 데모 기록·초안 사라짐). `InMemoryOperationsRepository`·`OperationsUseCase`에 남은 공지·이벤트 메모리 메서드는 화면 연결 없이 남아 있습니다(정리는 후속).
- 이벤트 기간은 한국시간(KST) 입력을 UTC로 바꾸고 한국시간으로 표시하며 잘못된 날짜·역전 기간을 거절합니다.
- UI는 조회 로딩·실패·빈 목록·재시도·늦은 응답 무시, 요청별 pending·중복 방지, 저장 성공과 목록 재조회 실패 구분, 탭별 초안·선택 유지, 포커스 이동·줄바꿈 표시를 갖습니다.
- UI 동작은 [기능표](../../docs/feature-roadmap.md)에서 행별로 추적합니다.

## 검증

로컬은 외부 의존성을 격리한 **선택 순수 단위 테스트만** 실행합니다. `unitTest`는 `*IntegrationTest`/`*PostgresTest`를 빼고 `integrationTest`는 그 클래스만 포함하며, 둘 다 빈 발견·선택 불일치를 실패로 봅니다.

```bash
JAVA_HOME=$(/usr/libexec/java_home -v 21) ./gradlew unitTest \
  --tests ai.storyfork.operations.ApplicationPropertiesTest \
  --tests ai.storyfork.operations.security.OperationsServiceTokenFilterTest \
  --tests ai.storyfork.operations._common.OperationsExceptionHandlerTest \
  --tests ai.storyfork.operations._common.PageResponseTest --no-daemon
# LLMOps·경고·대시보드·작업
./gradlew unitTest --tests 'ai.storyfork.operations.llmops.*' --tests 'ai.storyfork.operations.alert.*' \
  --tests 'ai.storyfork.operations.dashboard.*' --tests 'ai.storyfork.operations.jobs.*' --no-daemon
```

| 영역 | 단위 테스트(정확한 클래스 필터로 선택) |
|---|---|
| 공지 | `NoticeServiceTest`, `NoticeControllerTest`, `AdminNoticeServiceTest`, `AdminNoticeControllerTest`, `PublicNoticeControllerTest` |
| 이벤트 | `EventServiceTest`, `EventControllerTest`, `AdminEventServiceTest`, `AdminEventControllerTest`, `PublicEventControllerTest` |
| 문의 | `InquiryServiceTest`, `InquiryReplyServiceTest`, `InquiryControllerTest`, `SupportInquiryServiceTest` |
| 신고·회원·작품·댓글 | `ReportServiceTest`, `ReportJsonTest`, `MemberServiceTest`, `MemberBearerFilterTest`, `WorkServiceTest`, `WorkControllerTest`, `CommentServiceTest`, `CommentControllerTest`, `OperationsCommentJsonTest` |
| 회차·세계관·카테고리·크레딧 | `ContentManagementClientTest`, `CoreCreditClientTest`, `CoreNicknamesClientTest`, `WorldStudioServiceTest`, `CardCategoryServiceTest`, `CreditServiceTest`와 각 컨트롤러 테스트 |
| 제보 | `FeedbackReportServiceTest`, `FeedbackReportContentClientTest` |
| 활동 기록·트랜잭션 | `AdminActivityServiceTest`, `AdminActivityControllerTest`, `AdminChangeTransactionTest`, `AlertChangeTransactionTest` |
| 하위 호출 | `UpstreamTest`, `LangfuseClientTest`, `AiClientTest`, `LlmopsClientDtoTest`, `LangfuseV4SampleTest` |

- 필터·오류 handler 테스트는 servlet 대역·직접 호출·`ExceptionHandlerExceptionResolver` 단독 조립이라 Spring context·HTTP·DB가 없습니다.
- `ReportServiceTest`는 자원 없는 기록용 트랜잭션 매니저와 AOP 프록시로 `@Transactional` 경계(Content 호출 시 비활성, 신고·이력·활동 기록은 한 트랜잭션)를 확인합니다. `AdminChangeTransactionTest`·`AlertChangeTransactionTest`는 같은 방식으로 변경과 활동 기록이 한 트랜잭션이고 기록 실패 시 롤백되는지 확인합니다.
- 클라이언트 테스트는 실제 RestClient 파이프라인을 메모리 요청 팩토리(`RecordingRequestFactory`)로 돌려 URL·인증 헤더·본문·응답 읽기를 확인합니다. Langfuse 픽스처는 실측 v4 trace(`src/test/resources/langfuse/v4-sample-trace.json`)와 OpenAPI 모양입니다.

| CI 전용 통합 테스트 | 확인 내용 |
|---|---|
| `MemberSecurityIntegrationTest` | 회원 Bearer 체인(관리자 이벤트·작품·댓글·새 경로·제보 405/400)과 공개 이벤트 GET 체인, 409 코드 변환 |
| `NoticeSecurityIntegrationTest` | 공지 관리자·공개 조회 체인 |
| `SupportInquiryIntegrationTest` | 고객지원 Bearer 체인·PostgreSQL(`@Query` 상태 필터·V6) |
| `AdminActivityIntegrationTest` | Bearer·`admins` 권한·V7·최신순 목록·공지 변경 기록 |
| `LlmopsIntegrationTest` | PostgreSQL·V8 시드·부분 UNIQUE·경고 흐름·jsonb 누설 결과·설정·대시보드(`job_run` 집계)·승격 게이트 |
| `JobsIntegrationTest` | 네 정기 작업 종류의 일정 생성(handler 등록) |
| `OperationsClientsIntegrationTest` | in-memory `MockRestServiceServer`로 Core·Content 호출 |

루트의 변경 영향 범위 선택·정적 설정 회귀:

```bash
python3 -I -m unittest discover -s infrastructure/ci -p test_ci.py -v
python3 -I -m unittest discover -s infrastructure/ci -p test_spring_service_configuration.py -v
```

- CI는 Operations 소스·테스트·SQL·빌드 변경에 Operations 단위·통합만 선택하고, 공유·알 수 없는 설정 변경과 수동 실행은 전체 범위를 선택합니다. `.github/workflows/ci.yml`이 Gradle `unitTest`/`integrationTest`를 직접 실행합니다.
- CI Operations job(통합 단계)의 격리된 임시 PostgreSQL에만 `TEST_OPERATIONS_DATABASE_URL/USER/PASSWORD`를 전달합니다. 운영·공유 DB·실제 `.env`를 쓰지 않고 실패 보고서에서 운영 토큰·DB 비밀번호를 정제합니다.
- 보안 통합은 MVC/Security 조립을, CRUD 통합은 실제 HTTP·PostgreSQL·Flyway·JPA 경로를 검증합니다. HTTP 통합을 브라우저 E2E로 표현하지 않습니다.
- 로컬 `/code-review`(CodeRabbit)는 diff를 외부로 보내므로 외부 업로드 금지에 따라 실행하지 않습니다.
