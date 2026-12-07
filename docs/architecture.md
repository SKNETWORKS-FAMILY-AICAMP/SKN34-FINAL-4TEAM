# STORYFORK 아키텍처

[메인 README](../README.md) · [문서 목록](README.md)

STORYFORK는 web 하나와 백엔드 서비스 네 개(Core·Content·Operations·AI)로 나뉩니다([DEC-41](design/service-boundaries.md)).
브라우저는 nginx 단일 진입점의 `/api`만 부르고, 서비스끼리는 HTTP·Celery 큐·RabbitMQ 사건으로 연결됩니다.
이 문서는 서비스별 코드 흐름, 라우팅, 저장·보안 경계를 정리합니다. 소유권 정본은 [서비스 경계](design/service-boundaries.md)와 [이관 계약](design/content-service-migration-contract.md)입니다.

## 한눈에 보기

| 구성 | 기술 | 포트·노출 | 소유 업무 |
|---|---|---|---|
| web (`frontend/`) | React·TypeScript, nginx 정적 이미지 | 80 → 호스트 loopback `WEB_PORT`(로컬 5173) | 독자·작가·관리자 화면, 단일 공개 진입점 `/api` |
| Core (`backend/core-service`) | Kotlin·Spring Boot | 8080 | 회원·인증·세션·크레딧·회원 알림·Android 푸시, 서비스 간 인증 확인 |
| Content (`backend/content-service`) | Kotlin·Spring Boot | 8081 | 작품·세계관(WorldStudio)·회차·원고·버전·Fork·발행·독서·검색·피드백·첨부, 콘텐츠 인가, Content MCP 창구(DEC-49) |
| Operations (`backend/operations-service`) | Kotlin·Spring Boot | 8082 | 공지·이벤트·문의·신고·관리자·감사·작업 감시·LLMOps 화면 API. 실제 조치는 소유 서비스에 요청 |
| AI (`backend/ai-service`) | Python·FastAPI | 8000, 내부 전용 | 허용 문맥에서 생성·검수·시뮬레이션·전처리·평가 결과만 반환 |
| `ai-worker` | AI 이미지 + Celery | 없음 | 회차 원고 전처리 큐 `preprocessing` |
| `ai-jobs-worker` | AI 이미지 + Celery | 없음 | 작업 큐 `jobs`(회귀 평가·프롬프트 자동 개선·운영 정기 작업) |
| `image-worker` | AI 이미지 + Celery | 없음 | 이미지 생성 큐 `storyfork.images` |
| 모바일 (`mobile/`) | Expo·React Native WebView | 없음 | 웹을 감싼 셸. 알림과 하단 탭만 직접 처리 |

![서비스 개념 구성 — 사용자(독자·작가·운영자) → 웹 플랫폼 기능 → AI 처리 영역 → 데이터 관리 영역](deliverables/plan/assets/fig05-architecture.png)

## 현재 구현

```mermaid
flowchart LR
    U["브라우저 · 모바일 WebView"] --> W["web nginx<br/>/api"]
    W -- "works · world-studios · public/*" --> C["Content :8081"]
    W -- "/api/v1/operations/*" --> P["Operations :8082"]
    W -- "나머지 /api" --> R["Core :8080"]
    C -- "인증 확인 · 닉네임 · 크레딧" --> R
    P -- "내부 API" --> R
    P -- "내부 API" --> C
    C -- "생성 · 집필 AI · 작업 접수" --> A["AI :8000"]
    P -- "평가 · 누설 판정 · 작업 접수" --> A
    R -- "Health" --> A
    A -- "Content MCP /mcp<br/>사용자 Bearer" --> C
    A -. "Celery" .-> Q[(RabbitMQ)]
    Q -.-> AW["ai-worker · ai-jobs-worker<br/>image-worker"]
    AW -- "내부 콜백" --> C
    AW -- "정기 작업 실행" --> P
    C -. "알림 사건" .-> Q
    P -. "경고 사건" .-> Q
    Q -. "storyfork.events" .-> R
    A -.-> O[(OpenAI)]
    A -.-> LF[(Langfuse)]
    P -- "Public API" --> LF
```

실선은 HTTP 호출, 점선은 큐·사건·외부 접근입니다. 브라우저는 AI·DB·외부 모델을 직접 호출하지 않고, Core는 콘텐츠 요청을 중계하지 않습니다.

### 서비스 간 호출

| 호출 | 경로 | 자격 | 방식 |
|---|---|---|---|
| Content → Core 인증 확인 | `POST /internal/v1/auth/verify` | `X-Content-Service-Token` + 사용자 Bearer | 동기 HTTP, 보호 요청마다. 캐시·재시도·fallback 없음 |
| Content → Core 표시명 | `POST /internal/v1/members/nicknames` | `X-Content-Service-Token` | 응답을 만들 때마다 ID 묶음으로 조회, 사본 저장 없음 |
| Content → Core 크레딧 | `POST /internal/v1/credits/reservations`(`/settle`·`/release`) | `X-Content-Service-Token` | AI 자율 연재의 예약·정산·해제 |
| Operations → Core·Content | Core `/internal/v1/members…`·`/credits…`, Content `/internal/v1/works…`·`/comments…`·`/genres…` 등 | `X-Operations-Service-Token`(+ 운영자 Bearer) | 동기 HTTP |
| Core → AI | `GET /internal/v1/health` | 없음 | 연결 1초·읽기 12초 |
| Content → AI | `/internal/v1/proposals`, `/internal/v1/orchestrations`(`/stream`), `/internal/v1/preprocessing/jobs`, `/internal/v1/images/jobs` 등 | `X-Internal-Token`(`INTERNAL_TOKEN`) | 생성 읽기 75초, 집필 AI는 SSE |
| Operations → AI | 회귀 평가·누설 판정·작업 접수 | `INTERNAL_TOKEN` | 읽기 30초 |
| AI → Content MCP | Content `/mcp` | AI를 부른 사용자의 Bearer | 인가는 기존 Content Service가 판단(DEC-49) |
| AI 워커 → Content | `/internal/v1/ai/manuscript-build/{id}`, `/internal/v1/preprocessing-jobs/{id}/progress` 등 | `X-Internal-Token` | 결과 콜백 |
| `ai-jobs-worker` → Operations | `/internal/v1/jobs/**` | `X-Internal-Token` | 정기 작업 실행 |

## 공개 진입점과 라우팅

`frontend/nginx.conf`(배포)와 `infrastructure/nginx.dev.conf`, 네이티브 개발의 `frontend/vite.config.ts`가 같은 규칙으로 경로를 나눕니다. 각 접두는 exact 경로와 하위 경로를 함께 보냅니다.

| 경로 | 대상 | 비고 |
|---|---|---|
| `/api/v1/works`, `/api/v1/public/works` | Content | 원고 가져오기 때문에 `works/` 본문 51m |
| `/api/v1/world-studios`, `/api/v1/public/world-studios` | Content | 카드 첨부 때문에 `world-studios/` 본문 11m |
| `/api/v1/public/genres`, `/api/v1/public/card-categories`, `/api/v1/public/cover-references/` | Content | |
| `/api/v1/image-generations` | Content | 하위 경로 본문 6m |
| `/api/v1/me/storage-usage` | Content | exact만 |
| `/api/v1/operations/{reports,members,admins,support,works,comments,genres,credits,world-studios,card-categories,feedback-reports}` | Operations | 회원 Bearer API |
| `/api/v1/operations/{admin/notices,public/notices,admin/events,public/events,admin/activities}` | Operations | 공지·이벤트 관리·공개 조회, 활동 기록 |
| `/api/v1/operations/{dashboard,llmops,alerts,jobs}` | Operations | `llmops/` 본문 3m(평가 데이터셋 업로드) |
| `/api/v1/me/notifications/stream` | Core | SSE. 버퍼링 끔, 읽기 15분 |
| 나머지 `/api` | Core | Auth·CSRF 발급·Health·알림·크레딧 |
| `/assets/` | 정적 파일 | 없으면 404 |
| 그 밖의 경로 | `index.html` | UI deep link만 SPA로 연결, `Cache-Control: no-cache` |

- `/internal/**`, Content `/mcp`, Operations의 서비스 토큰 CRUD(`/api/v1/operations/{notices,events,inquiries}`)는 공개 proxy에 없습니다.
- API 404는 SPA HTML로 바꾸지 않습니다.
- `proxy_read_timeout`은 90초입니다(브라우저 80초, AI 생성 75초보다 김).
- 익명 인증 경로(login·signup·resend-verification·forgot-password·reset-password)는 `X-Forwarded-For` 마지막 값별로 분당 30회(burst 10)까지 받고 넘으면 429입니다(NV-14).

## 서비스별 코드 흐름

| 서비스 | 요청 흐름 | 패키지 구성 |
|---|---|---|
| Frontend | `View → ViewModel → UseCase → Repository 구현 → HTTP API` | `presentation` · `domain` · `data` · `app` |
| Core | `Controller → Service → JpaRepository` | 기능 패키지 `auth` · `credit` · `notification` · `_health` · `_health_ai_service` · `_common` |
| Content | `Controller → Service → Repository`(JPA·Neo4j·S3·Elasticsearch) | 기능 패키지(`work`·`episode`·`episode_version`·`publication`·`world`·`fork`·`proposal`·`context`·`attachment`·`plan`·`writingai`·`mcp`·`preprocessing`·`serial` 등) |
| Operations | `Controller → Service → JpaRepository`, DTO는 리소스별 `service/dto` | 리소스 패키지(`notice`·`event`·`inquiry`·`report`·`member`·`dashboard`·`llmops`·`jobs` 등) |
| AI | `Router → 실행 함수 → 모델 SDK`, 복합 실행은 기능 안의 LangGraph·`create_agent` | 기능 패키지(`orchestration`·`writing`·`simulation`·`preprocessing`·`images`·`jobs` 등) |

### Frontend

업무 기능은 TypeScript Clean Architecture·MVVM을 따릅니다([Frontend 지침](../frontend/AGENTS.md#구조와-의존성)).

```mermaid
flowchart LR
    V["View<br/>presentation/features/*/view"] --> VM["ViewModel<br/>Custom Hook"]
    VM --> UC["UseCase<br/>domain/usecases"]
    UC --> RI["Repository interface<br/>domain/repositories"]
    RD["Repository 구현<br/>data · Fetch · Zod"] -. 구현 .-> RI
    RD --> API["/api"]
    DI["app/di · Awilix"] -. 조립 .-> UC
    DI -. 조립 .-> RD
```

| 규칙 | 내용 |
|---|---|
| 의존 방향 | `Presentation → Domain ← Data`. Domain은 Data·Presentation·React를 import하지 않음 |
| 조립 | `app/di`(Awilix)가 Repository 구현을 UseCase 생성자에 넣고, ViewModel만 `appContainer.resolve`로 UseCase를 조회 |
| 상태 | Awilix는 협력 객체, Redux Toolkit은 로그인 사용자·화면 상태 |
| 세션 | `App`은 라우팅과 복원 상태 연결만, 실제 복원·DI 호출은 `useSessionRestore` Hook |
| 인증 | 메모리 Bearer, refresh 쿠키, `X-CSRF-TOKEN` 경계를 모든 Repository가 공유 |
| 연결 상태 UI | `CoreApiConnectionStatus → useCoreApiHealth → appContainer 외부 함수 → Fetch·Zod`. 업무 규칙이 없어 UseCase·Repository를 두지 않음. Core·AI Health(AI는 Core 경유)의 상태·서비스명을 검증하고 20초 제한, 요청 취소·늦은 응답 무시 |
| 알림 SSE | 같은 계정의 보이는 탭 중 `navigator.locks`로 고른 대표 탭 하나만 연결하고 `BroadcastChannel`로 나눔. 숨긴 탭은 연결하지 않고, 다시 보이면 재조회. 두 기능이 없는 브라우저는 탭마다 연결 |
| 미디어 | `MediaPanel/useMediaViewModel → MediaUseCase → HttpMediaRepository`. Blob URL은 교체·이탈 때 해제. 실패한 표지·첨부 요청은 기존 데이터를 보존하고 성공 fallback이 없음 |

### Core

Gradle group `ai.storyfork`, 애플리케이션 `storyfork-core-service`, namespace `ai.storyfork.core`, 소스 루트 `backend/core-service/src/{main,test}/kotlin/ai/storyfork/core/`입니다. 공개 API는 [Core 계약](../backend/core-service/README.md#공개-계약)을 따릅니다.

| 기능 | 흐름 | 핵심 규칙 |
|---|---|---|
| Health | `_health/controller`, `_health_ai_service/controller → service → client` | Client의 nullable payload를 Service가 `up`·`storyfork-ai-service`로 검증. AI 장애는 Core 자체 Health를 막지 않음 |
| Auth | `auth/controller → SignupService·SessionService·ProfileService → JpaRepository` | Controller는 DTO·쿠키·헤더·검증된 JWT만 바인딩, Service가 업무·트랜잭션. 공개 `LoginResponse`에 refresh token 없음(HttpOnly 쿠키로만). `X-Auth-User`는 계정 혼선 방지 사전조건이지 인증 수단이 아님 |
| Auth 동시성 | 회원별 `PESSIMISTIC_WRITE` 잠금 | 로그인·비밀번호 재설정·refresh·로그아웃 경합 보호. 재사용 감지 폐기는 커밋 뒤 401. 최초 가입 삽입 충돌만 새 트랜잭션에서 한 번 재시도 |
| 탈퇴 | `auth/controller → WithdrawalService → JpaRepository` | `auth_withdrawal`에 요청·30일 유예·복구 상태 기록, refresh 세션·Android 기기 등록 폐기 |
| 알림 | `notification/controller → NoticeService → JpaRepository` | 조회·읽음·삭제·분류별 수신 설정, 저장 커밋 뒤 SSE 변경 신호. RabbitMQ 소비자 `NoticeEventListener`, Core Outbox `NoticeOutboxRelay`(크레딧 소멸 예정·탈퇴 알림) |
| 푸시 | `PushDeviceController → PushDeviceService → SnsPushDelivery` | Android FCM 토큰 등록, 커밋 뒤 AWS SNS → FCM V1(`PUSH_SNS_ENABLED`, 기본 꺼짐) |
| 크레딧 | `credit` | 잔액·내역 API, 예약·정산·해제, Content·Operations용 내부 API |
| `_common` | | RestClient·HTTP 설정 검증·통신 실패 분류·안전한 ProblemDetail·단일 origin CORS |

AI Health 실패는 연결 불가 503, timeout 504, 잘못된 응답·예상하지 않은 상태 502입니다. 내부 URL·오류 원문은 공개하지 않습니다.
Spring Security OAuth2 Resource Server·CSRF·JWT 검증과 BCrypt를 쓰고, Hibernate는 `ddl-auto=validate`, `open-in-view=false`입니다.

### Content

패키지 `ai.storyfork.content`, 기본 주소 `127.0.0.1:8081`입니다. 콘텐츠·WorldStudio·첨부는 항상 켜져 있어 필수 설정이 없으면 기동이 실패합니다. 상세 API는 [Content README](../backend/content-service/README.md)입니다.

| 기능 | 책임 |
|---|---|
| `work` | 작품·정책 |
| `episode` / `episode_version` | 회차 생성·조회·초안 수정 / 불변 버전·복원·부분 체크포인트 |
| `publication` | 발행 사건과 공개 상태 |
| `world` · `world.studio` | 옛 작품 설정집 / 독립 WorldStudio(카드 원문·버전·공개) |
| `fork` | 분기 기준·원작 추적·독립 |
| `proposal` · `context` | AI 접수·호출·승인·반영 이력 / 허용 문맥 구성 |
| `writingai` · `mcp` | 집필 AI 진입점(`/api/v1/works/{id}/writing-ai/orchestrations`, `/chat/sessions…`) / AI용 MCP 창구 |
| `plan` | 플롯·장면 계획(`/studio/{id}?view=narrative`). 계획 저장은 원고·사전·인물 상태·Fork 독립을 바꾸지 않음 |
| `attachment` · `manuscript` | 설정 첨부·표지·회차 이미지 / 원고 TXT·EPUB 가져오기·내보내기 |
| `preprocessing` · `serial` · `imagegeneration` | 원고 전처리 작업 / AI 자율 연재 / 이미지 생성 작업 기록 |
| `WorkAccessService` | 소유권·공개 접근·작품 잠금 기준을 기능들이 공유. 전 기능을 대신 저장하는 중앙 Service·Repository는 없음 |

| 트랜잭션 규칙 | 내용 |
|---|---|
| 영속성 단위 | 콘텐츠 JPA와 `contentTransactionManager`. WorldStudio는 같은 `contentDataSource`에 studio 전용 EntityManager·TransactionManager |
| 잠금 | 작품·원작 행 잠금을 ID 순서로 획득하고 1차 캐시를 갱신한 뒤 revision 비교 |
| 원자성 | 저장·복원·제안 반영은 각 유스케이스 트랜잭션에서 원자적으로 처리 |
| AI 호출 | 짧은 준비 트랜잭션 → 트랜잭션 밖 AI 호출 → 결과 검증 트랜잭션. 외부 호출 동안 DB 트랜잭션을 잡지 않음 |
| 스캔 분리 | `world.entity`·`world.repository`와 `world.studio.entity`·`world.studio.repository`는 별도 JPA 스캔. `WorldRepository`(String)와 `StudioWorldRepository`(UUID)를 구분 |
| 사용량 제한 | Core 속도 제한을 부르는 기능이 아직 없어 집필 AI·AI 제안은 `MemberLimiter`로 회원별 동시 3건·분당 30건, 이미지 생성 접수는 회원별 진행 중 3건. 넘으면 429 |

Core 인증 확인 실패는 사용자 무효 401, Core 연결 불가 503, timeout 504, 기타 502로 구분합니다([Content 계약](../backend/content-service/README.md#core-인증-클라이언트--실제-연결)). 공개 작품 GET만 익명이고 소유권·Fork·공개 회차는 업무 Service가 판단합니다.

#### WorldStudio 관계 (DEC-51)

`WorldStudioController → WorldStudioService → JPA / Neo4jRelationshipRepository`가 `/api/v1/world-studios`를 제공합니다.

```mermaid
sequenceDiagram
    participant S as WorldStudioService
    participant PG as PostgreSQL
    participant N as Neo4j
    S->>PG: prepare · 소유권 · 요청 상태
    S->>N: 회차별 RELATED 연결 CAS
    S->>PG: finalization
    Note over S,N: 분산 원자성을 가정하지 않음 · 미완료는 원래 key와 입력으로만 재시도
```

| 항목 | 규칙 |
|---|---|
| 정본 | PG는 카드 원문·버전·소유권·UUID·요청 상태, Neo4j는 관계 내용. 관계를 PG에 이중 저장하지 않음 |
| 기록 | `(:StudioCard)-[:RELATED {relationId, worldId, fromEpisode, ended, payload}]->(:StudioCard)`. 바뀐 회차마다 연결 하나 |
| 조회 | N화 시점 관계는 관계마다 N화 이하의 가장 최근 연결. 소유자 `GET …/{id}?episode=N`, 저장 `PUT …/draft`의 `episode` |
| 공개 | 독자 위키·공개 세계관·Fork·AI 문맥은 기준 회차 뒤 관계를 보지 않음. 카드 공개는 `shownCardEpisode`(DEC-53) |
| 되돌리기 | 확정 버전의 **카드만** 초안으로 되돌림. 관계·이름·공개 설정은 그대로 |
| 미완료 정리 | `POST …/{id}/relationship-state/reset`이 마지막 완료 관계 버전으로 되돌림(#1025) |
| 실패 표시 | 미완료·불일치를 빈 관계 성공으로 대체하지 않고 `unavailable` 또는 409로 알림 |

API·실패·재시도 한계는 [현재 계약](design/worldstudio-independent-schema.md#현재-관계-mvp-계약--132)과 [회차별 관계](design/worldstudio-independent-schema.md#회차별-관계--dec-51)를 따릅니다.

#### 첨부·이미지

`attachment/controller → AttachmentService → JPA repository / S3 client`가 설정 첨부·표지·회차 이미지를 처리합니다. 카드 첨부는 `CardAttachmentController → CardAttachmentService`가 세계관 소유자·카드를 확인한 뒤 같은 `AttachmentService`를 부릅니다.

| 대상 | 규칙 |
|---|---|
| 저장 | 비공개 버킷에 UUID key. 원본 endpoint 대신 인증 download API만 노출 |
| 접근 | 소유권 확인. following Fork·익명 공개·URL만 아는 접근은 허용하지 않음. 카드 첨부는 공개·Fork·가져오기에 싣지 않음 |
| 한도 | 파일당 10 MiB, 설정당 이미지 10개(설정 행 잠금). 일반 파일은 개수 한도 없음 |
| 원고 이미지 | 원고의 `[[image:<UUID>]]`가 위치와 불변 bytes를 연결. 공개 download는 공개 회차 본문에 실제 들어 있는 marker만 |
| 실패 | 교체·삭제의 DB/저장소 실패는 메모리 백업으로 복원. 복원 실패는 503, 미참조 object는 수동 대조 대상(자동 정리 worker 없음) |
| SDK | 배포는 AWS 기본 자격증명 체인·region, 로컬 MinIO는 endpoint override·path-style. 버킷은 Content 시작 때 생성 |

상세는 [설정 첨부 계약](../backend/core-service/README.md#설정-이미지일반-파일-87)과 [표지·원고 이미지 계약](../backend/core-service/README.md#작품-표지원고-이미지-92)입니다(문서 위치만 Core, 실행 소유자는 Content).

### Operations

패키지 `ai.storyfork.operations`, 기본 bind `127.0.0.1:8082`입니다. API는 [Operations README](../backend/operations-service/README.md)입니다.

| 인증 체인 | 경로 | 판단 |
|---|---|---|
| 서비스 토큰 CRUD | `/api/v1/operations/{notices,events,inquiries}`(+답변) | `X-Operations-Service-Token`만. 브라우저에 노출하지 않음 |
| 회원 Bearer | `/api/v1/operations/{reports,members,admins,support,works,comments,genres,credits,…}`, `admin/*` | Core `POST /internal/v1/auth/verify`로 확인, `operator` + `admin_permission` 업무 권한 |
| 공개 조회 | `/api/v1/operations/public/{notices,events}` | 인증 없는 GET |
| 정기 작업 실행 | `/internal/v1/jobs/**` | `X-Internal-Token`만 |

- 저장: `operations` schema, `operations.operations_flyway_schema_history`. 다른 서비스 테이블을 읽거나 쓰지 않습니다.
- JPA `validate`·UTC·`@Version`(append-only 행 제외), 안전한 400/401/403/404/409/422/502 오류 DTO `{code, message}`를 씁니다.
- 대시보드·LLMOps는 Langfuse Public API를 프로젝트 키로 중계하고, 경고 알림은 RabbitMQ로 발행합니다([LLMOps 계약](design/operations-llmops-contract.md), DEC-55).
- 정기 작업은 일정·실행 기록을 Operations가 맡고 실행은 `ai-jobs-worker`가 Operations 내부 API를 불러 합니다([계약](design/operations-funnel-credit-contract.md)).

### AI Service

`app/main.py`의 `create_app`이 기능별 Router(health·generation·orchestration·writing·preprocessing·images·jobs·evaluation 등)를 조립합니다. 시작할 때 모델 클라이언트를 만들지 않고 생성 요청에서만 키·모델·내부 토큰을 읽습니다.

| 구분 | 흐름 |
|---|---|
| 단일 호출 | `Router → 실행 함수 → 모델 SDK`(OpenAI Responses API) |
| 집필 AI | `orchestration/router.py → service.run → LangGraph(main_agent → scene ⇄ apply → finish → summarize)`. Decision Guard → 메인 에이전트 → `ask_*` 업무 Agent, Content MCP 도구 10개(DEC-59) |
| 대화 체크포인트 | `AsyncPostgresSaver`, `AI_CHECKPOINT_DATABASE_URL`(전용 DB `storyfork_ai`). 없으면 대화 요청 503 |
| 추적 | 요청마다 Langfuse trace 하나. 키가 없으면 추적을 끄고 코드 지시문 사용 |

AI는 제안·사용량·실행 결과만 반환하고 Content가 제안 저장·채택·원고 반영을 맡습니다. 구조는 [AI Service 구현 경계](../backend/ai-service/docs/agent-structure.md)와 [집필 AI 실행 아키텍처](writing-ai-architecture/02-ai-architecture.md)를 따릅니다.

### 비동기 작업

| 작업 | 시작 | 실행 | 결과 반영 |
|---|---|---|---|
| 회차 원고 전처리(DEC-50) | Content `POST /api/v1/works/{id}/world-preprocessing`, 원고 가져오기, 첫 발행 | AI 접수 → `preprocessing` 큐 → `ai-worker`(`AI_PREPROCESSING_CONCURRENCY` 기본 3, 작업당 회차 추출 최대 4개 병렬) | Content 내부 콜백이 검증·적재 |
| 이미지 생성 | Content 작업 기록 | AI `/internal/v1/images/jobs` → `storyfork.images` → `image-worker` | S3 저장, Content 내부 API |
| 회귀 평가·프롬프트 개선·운영 정기 작업 | Operations | `jobs` 큐 → `ai-jobs-worker`(`AI_JOBS_CONCURRENCY` 기본 4) | Langfuse Run·프롬프트 버전, Operations 실행 기록 |
| AI 자율 연재 | Content 1분 `serialScheduler` | Content가 AI 내부 API 호출 | 크레딧 예약 → 검수 통과 회차 발행 |
| 알림 사건 | Content outbox, Operations 경고, Core outbox | RabbitMQ `storyfork.events` | Core 알림함 저장 → SSE·푸시 |

[원고 전처리 계약](design/manuscript-preprocessing-contract.md) · [이미지 생성 계약](design/image-generation-contract.md) · [알림 사건 계약](notification-event-contract.md)

## 저장 경계

| 저장소 | 소유 | 내용 |
|---|---|---|
| PostgreSQL `storyfork_core` | Core | 회원·가입 후보·refresh 세션·복구/이메일 변경 challenge·탈퇴·알림·크레딧 장부·푸시 기기. Flyway `db/migration/{auth,credit,notification}`, `flyway_schema_history` |
| PostgreSQL `storyfork_content` | Content | 작품·회차·원고 버전·발행·Fork·댓글·제보·플롯 계획·자율 연재·카드 원문·버전. 업무 leaf는 `content_schema_history`, WorldStudio·설정 첨부·콘텐츠 이미지는 각자 history |
| PostgreSQL `storyfork_operation` | Operations | `operations` schema — 공지·이벤트·문의·신고·관리자 권한·활동 기록·작업 실행 기록 |
| PostgreSQL `storyfork_ai` | AI | 오케스트레이션 체크포인트 |
| Neo4j | Content | 회차별 관계(DEC-51) |
| Elasticsearch | Content | 발행 원고 색인·Q&A(항상 켬, `MANUSCRIPT_INDEX_URL`). 작품·세계관·카드 검색 색인은 `SEARCH_INDEX_ENABLED`(기본 꺼짐)일 때 후보 ID만 |
| MinIO / S3 | Content(이미지 생성은 `image-worker`도 기록) | 설정·카드 첨부, 작품·세계관 표지, 카드·회차 이미지 |
| RabbitMQ | 공용 브로커 | Celery 큐 3개, 알림 사건 `storyfork.events` |
| Langfuse | 운영 영역 | trace·프롬프트 버전·평가 세트·Run. ClickHouse·Redis를 따로 쓰고, local/dev는 PostgreSQL `langfuse` DB·MinIO를 앱 스택과 공유(prod는 외부 DB·S3) |
| SMTP | Core | 가입 인증(24시간)·비밀번호 복구·이메일 변경(1시간) 메일. 로컬 Mailpit, 시연 SES |

- 각 서비스는 자기 테이블과 Flyway 이력만 소유하고 다른 서비스 DB를 직접 읽거나 고치지 않습니다. HTTP 호출의 원자성을 가정하지 않습니다.
- Hibernate는 모든 서비스에서 스키마를 검증만 합니다.
- 콘텐츠 변경은 기존 버전을 덮어쓰지 않습니다. 원문·버전·체크포인트·Fork는 PostgreSQL, 관계는 Neo4j 하나만 정본입니다. 물리 대응은 [콘텐츠 물리 대응](content-erd-migration.md)입니다.
- local/dev는 PostgreSQL 한 인스턴스에 위 DB를 나누고, prod는 서비스별 외부 인스턴스를 씁니다. 시연 서버는 기존 RDS `storyfork`를 `CORE_DATABASE_URL`·`CONTENT_DATABASE_URL`·`OPERATIONS_DATABASE_URL`에 함께 써서 서비스별 DB 분리를 적용하지 않습니다([실행 설정](../infrastructure/README.md#시작과-설정)).

## 보안 경계

| 자격 | 받는 곳 | 용도 |
|---|---|---|
| access JWT(30분) | Core 검증, Content·Operations는 Core에 확인 요청 | 사용자 API Bearer. JWT 서명 키(`AUTH_JWT_SECRET`)는 Core에만 |
| `refresh_token` 쿠키 | Core `/api/v1/auth` | HttpOnly·SameSite=Strict, 14일, 회전. 재사용하면 그 회원의 모든 세션 폐기 |
| CSRF 쿠키 + `X-CSRF-TOKEN` | Core·Content | 모든 변경 요청 |
| `CONTENT_CORE_AUTH_TOKEN` | Core·Content | `X-Content-Service-Token`. 32자 이상·개행 없음 |
| `OPERATIONS_SERVICE_TOKEN` | Operations·Core·Content | `X-Operations-Service-Token`. 비어 있으면 운영 호출 거절 |
| `INTERNAL_TOKEN` | Content·Operations·AI·AI 워커 | `X-Internal-Token`. AI 호출, 워커 콜백, 정기 작업 실행 |
| `OPENAI_API_KEY`·`OPENAI_MODEL` | AI 런타임·워커만 | Frontend·Core·Content·build ARG에 넣지 않음 |
| `LANGFUSE_PUBLIC_KEY`·`LANGFUSE_SECRET_KEY` | AI·Operations·Langfuse | 같은 프로젝트 키 |

- 설정 정본은 루트 `.env` 하나이며 컨테이너에는 서비스별 allowlist만 전달합니다. 실제 키를 `VITE_*`·프론트 번들에 넣지 않습니다.
- 서비스 토큰은 사람의 관리자·회원 신원으로 해석하지 않습니다. 회원 ID는 검증된 토큰에서만 얻습니다.
- 발급된 access JWT는 세션 폐기 뒤에도 만료까지 유효합니다(즉시 무효화를 보장하지 않음).
- 모든 환경의 Auth 샘플 회원·관리자에는 공개 비밀번호가 있어 운영 사용 전 별도 보안 판단이 필요합니다.
- 오류는 `application/problem+json` 또는 안전한 DTO이며 내부 URL·응답 원문·토큰·예외 메시지를 공개하지 않습니다. 외부 실패를 성공으로 숨기지 않습니다.

## 실행 환경

| 구성 | Compose | 앱 이미지 | 데이터 | 호스트 공개 |
|---|---|---|---|---|
| 로컬 | 루트 `compose.yaml`(base + `docker-compose.local.yaml` + Langfuse include) | 소스 빌드. web은 nginx 정적 이미지(HMR 아님) | 내부 PostgreSQL·Neo4j·Elasticsearch·RabbitMQ·MinIO·Mailpit·Langfuse | loopback만: web 5173, Core 8080, Content 8081, Operations 8082, PostgreSQL 5432, Neo4j 7687, Elasticsearch 9200, MinIO 9000/9001, Mailpit 1025/8025 |
| 개발 서버 | base + `docker-compose.dev.yaml` | GHCR `:develop` | 내부 PostgreSQL·Mailpit, 별도 프로젝트 volume | `CD_WEB_PORT` loopback만 |
| 시연 서버 | base + `prod` + `demo` | GHCR `:main` | 외부 RDS, EC2 안의 Neo4j·RabbitMQ·Elasticsearch·MinIO. 프런트는 S3 + CloudFront, `/api/*`만 EC2 | `WEB_PORT` loopback(호스트 nginx 경유) |
| 운영 | base + `docker-compose.prod.yaml` | `:main` | 서비스별 외부 PostgreSQL·SMTP | `WEB_PORT` loopback, 쿠키 항상 Secure |

- 공통 `infrastructure/docker-compose.yaml`은 공통 환경·내부 포트만 정의하며 단독 실행하지 않습니다.
- AI(8000)와 Langfuse 웹은 호스트 포트가 없습니다. 관리자는 운영 화면으로 Langfuse를 봅니다.
- 네이티브 실행은 서비스별 기본 명령을 쓰고, Vite는 `VITE_DEV_PROXY_TARGET`(Core)·`VITE_CONTENT_DEV_PROXY_TARGET`(Content)·`VITE_OPERATIONS_DEV_PROXY_TARGET`(Operations)로 경로를 나눕니다.
- TLS·공개 ingress는 범위 밖입니다. 실행·환경 변수 세부는 [인프라 안내](../infrastructure/README.md)를 따릅니다.

## 모바일 셸

모바일 앱은 웹을 전체 화면 WebView(`react-native-webview`)로 띄우는 셸입니다. 네이티브 인증·API 클라이언트가 없고, 공개 `/api`는 웹이 부르며 AI·DB도 직접 호출하지 않습니다([모바일 README](../mobile/README.md)).

```mermaid
sequenceDiagram
    participant App as 앱 셸
    participant Web as 웹 · WebView
    participant Core
    Web->>Core: GET /api/v1/me/notifications
    Web->>App: postMessage 알림 첫 쪽 · 로그아웃
    App->>App: zod 검증 · 기준선 이후 새 읽지 않은 알림만
    App->>App: expo-notifications 로컬 알림
    App->>Web: 알림을 누르면 같은 origin 경로로 이동
    App->>Core: Android FCM 기기 토큰 등록 · 웹 세션
    Core-->>App: AWS SNS → FCM V1 푸시
```

| 항목 | 동작 |
|---|---|
| 웹 주소 | `EXPO_PUBLIC_API_BASE_URL`, 기본 로컬 Compose web `http://localhost:5173` |
| 하단 탭 | 홈·탐색·내 서재·알림·내 정보 → 웹 `/`·`/search`·`/lib`·`/notifications`·`/me/profile`. 웹 라우터로 이동. 상태바 쪽은 웹 배경색 띠 |
| 로그인 | 웹에서 한 번. refresh 쿠키를 WebView 저장소가 보관해 재실행 뒤에도 유지 |
| 브리지 | 웹은 `window.ReactNativeWebView`가 있을 때만 메시지를 보냄([브리지 메시지 형식](notification-event-contract.md#모바일-앱-webview-브리지-메시지)) |
| 링크 | 같은 origin은 앱 안, 다른 origin은 시스템 브라우저 |
| iOS | APNs 원격 푸시 미구현. 앱을 켜 둔 동안만 로컬 알림 |
| Android | SecureStore에 설치 UUID만 보관, FCM 토큰은 Core에 등록 |

## 도메인 원칙

- 원작·Fork·초안·시뮬레이션 상태를 구분합니다. Fork는 기준 회차·버전을 보존하고, 최초 수정 전에는 원본 변경을 따라가며 독립 후에는 원본 변경을 받지 않습니다(DEC-34·37).
- 설정은 항목별 공개·비공개와 회차별 공개 범위를 두며 기본은 비공개입니다. 사용자 권한·미발행 원고·인물별 인지 범위를 구분합니다(DEC-36).
- AI 생성·제안과 사용자 승인·정본 반영을 구분합니다. Content MCP는 AI 자체 권한이 아니라 호출한 사용자 권한으로만 씁니다(DEC-49).
- 외부 IP 등록 때 2차 창작 권리 확인 여부를 묻지만 플랫폼이 작품별 권리를 직접 검증한다고 가정하지 않습니다(DEC-38).
- Agent 역할·검색·파일·랭킹마다 서버를 만들지 않습니다. 새 계층·인프라는 실제 계약과 요구가 정해질 때만 추가합니다.

## 미구현·범위 밖

- TLS·공개 ingress·운영 수용 검증: 범위 밖
- `pg_git`: 쓰지 않음(DEC-27·30). Gitea도 쓰지 않음
- 관계 과거 snapshot 복원, 관계를 포함한 전체 세계관 restore: 미지원
- Fork 독립 후 원본 변경 알림·반영: 범위 밖(DEC-34·37)
- Core AI 속도 제한(`/internal/v1/ai-rate-limit/acquire`) 호출자: 미구현
- 탈퇴 최종 처리의 콘텐츠 정리·익명화 연동: 미구현(Core 최종 처리는 기본 꺼짐)
- 약관 동의: 미구현
- iOS 원격 푸시(APNs): 미구현
- 첨부 미참조 object 자동 정리: 미구현
- 정산·알림·운영 연계의 timeout·재시도·보상 계약: 미정

## 참고

- [서비스 경계(DEC-41)](design/service-boundaries.md) · [이관 계약](design/content-service-migration-contract.md) · [결정 기록](design/decisions.md)
- [Core](../backend/core-service/README.md) · [Content](../backend/content-service/README.md) · [Operations](../backend/operations-service/README.md) · [AI](../backend/ai-service/README.md) · [모바일](../mobile/README.md)
- [인프라 안내](../infrastructure/README.md) · [개발·검증](development.md) · [콘텐츠 사용자 흐름](content-integration.md)
