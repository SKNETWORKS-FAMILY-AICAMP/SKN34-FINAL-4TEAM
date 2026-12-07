# STORYFORK Content Service

작품·회차·원고 버전·발행·Fork·독서·피드백·첨부와 세계관(WorldStudio)을 소유하는 독립 Spring Boot 앱입니다. 회원·인증·세션·크레딧은 Core가 정본이고, Core는 콘텐츠 요청을 중계하지 않습니다. 경계는 [서비스 경계](../../docs/design/service-boundaries.md)와 [이관·연동 계약](../../docs/design/content-service-migration-contract.md)을 따릅니다.

## 한눈에 보기

| 항목 | 내용 |
|---|---|
| 앱 | Gradle 프로젝트 `storyfork-content-service`, group `ai.storyfork`, 패키지 `ai.storyfork.content`, main `ContentServiceApplication`(`Application.kt`) |
| 런타임 | JDK 21 · Kotlin 2.4.10 · Spring Boot 4.1.0 · Gradle 9.5.1 wrapper(Core와 같음) |
| 주소 | `127.0.0.1:8081`(Core 8080, 운영 8082와 구분) |
| 공개 진입 | nginx·Vite가 `/api/v1/works`·`/api/v1/public/works`·`/api/v1/world-studios`·`/api/v1/public/world-studios`·`/api/v1/image-generations`·`/api/v1/public/genres`·`/api/v1/public/card-categories`·`/api/v1/public/cover-references/`·`/api/v1/me/storage-usage`만 Content로 보내고 나머지 `/api`는 Core로 보냄 |
| 내부 진입 | `/internal/v1/**`(운영·AI 서비스 토큰), `/mcp`(AI용 MCP). 공개 proxy에 등록하지 않음 |
| 저장소 | PostgreSQL(원문·버전·Fork·피드백), Neo4j(세계관 관계 정본), MinIO/S3(첨부·표지·이미지), Elasticsearch(원고·검색 색인), RabbitMQ(알림 사건 발행) |
| 외부 연동 | Core(인증·닉네임·크레딧), AI Service(생성·전처리·분석·연재), 운영 서비스(내부 API 호출자) |
| 범위 밖 | 로그인·refresh·CSRF 발급과 회원·크레딧 정본(Core), 원본 변경 알림·반영(DEC-34·37) |

## 소유 업무

| 영역 | 패키지 | 내용 |
|---|---|---|
| 작품 | `work` | 작품 CRUD(소프트 삭제), 장르·해시태그, 운영 설정·집필 방식, 검색·랭킹·조회 기록, 장르 관리 |
| 회차·버전·발행 | `episode`, `episode_version`, `publication` | 초안 자동저장, 불변 원고 버전·복원, 작가의 말, 발행·공개 중단·예약 발행 |
| Fork | `fork` | 기준 회차 보존 Fork 생성, 정합성·누설 기준 점검 |
| AI 제안·집필 | `proposal`, `writingai`, `imagegeneration` | AI 제안·새 원고·부분 수정, 집필 AI 대화, 이미지 비동기 생성 |
| 문맥 | `context` | 작가·독자 허용 문맥, 원고 Q&A 검색 |
| 원고 파일 | `manuscript` | TXT·EPUB 가져오기·내보내기, 원고 색인 |
| 회차 원고 전처리 | `preprocessing` | 원고로 세계관 최초 구축·업데이트 작업(DEC-50) |
| 세계관 | `world` | 옛 작품 설정집·체크포인트, 독립 WorldStudio(카드·관계·확정 버전·공개·표지·카드 이미지), 초기 분석·검토 |
| 첨부 | `attachment` | 설정·카드 첨부, 작품 표지, 회차 이미지 |
| 독자 참여 | `comment`, `feedbackreport`, `editsuggestion`, `notice`, `interest`, `like`, `reading` | 댓글·댓글 분석, 제보, 수정 제안, 작품 소식, 관심·좋아요·독서 기록 |
| AI 자율 연재 | `serial` | 독자 게시판·투표·제안, 스케줄 실행(UC-18) |
| 계획 | `plan` | 비공개 플롯·장면 계획 |
| 검색 색인 | `search` | 작품·세계관·카드 검색 후보 색인 |
| 저장 사용량 | `storage` | 회원 본인 저장 바이트 |
| MCP | `mcp` | AI가 쓰는 Content 도구 창구 |
| 공통 | `auth`, `_common` | Core 인증·닉네임·크레딧 클라이언트, 보안 체인, 영속성 설정 |

## 실행·설정

```bash
./gradlew bootRun   # 이 디렉터리에서, JDK 21 JAVA_HOME과 필요한 변수만 프로세스에 설정
```

- 콘텐츠·WorldStudio·첨부는 활성화 변수 없이 항상 켜져 있어 필수 설정이 없거나 형식이 틀리면 기동이 실패합니다. 포트는 `--server.port`로 바꿉니다.
- 시작할 때 Content·WorldStudio·설정 첨부·콘텐츠 이미지 migration을 각자의 history에 적용하고 JPA는 `validate`만 합니다.
- 설정은 루트 `.env` 한 곳에서 관리합니다. 서비스별 `.env`를 만들거나 전체 파일을 source하지 않습니다. Compose는 필요한 값만 각 런타임에 전달합니다.
- 네이티브 Frontend는 같은 origin의 `/api` proxy(`VITE_DEV_PROXY_TARGET`, `VITE_CONTENT_DEV_PROXY_TARGET`)로 두 소유 서비스에 라우팅합니다.

| 변수 | 기본값 | 필수 | 설명 |
|---|---|---|---|
| `DATABASE_URL` · `DATABASE_USER` · `DATABASE_PASSWORD` | 없음 | ✅ | `jdbc:postgresql:` URL, Core와 같은 대상·계정 |
| `CONTENT_CORE_AUTH_TOKEN` | 빈 값 | ✅ | Core와 동일한 별도 서비스 자격(32자 이상·개행 없음). 사용자 Bearer·JWT 서명 키·`INTERNAL_TOKEN`과 다름 |
| `NEO4J_PASSWORD` | 빈 값 | ✅ | WorldStudio 관계 정본 |
| `NEO4J_URI` · `NEO4J_USERNAME` · `NEO4J_DATABASE` | `bolt://127.0.0.1:7687` · `neo4j` · `neo4j` | | |
| `CORE_AUTH_BASE_URL` | `http://127.0.0.1:8080` | | Core 인증 origin |
| `CORE_AUTH_CONNECT_TIMEOUT` · `CORE_AUTH_READ_TIMEOUT` | `1s` · `3s` | | |
| `INTERNAL_TOKEN` | 빈 값 | 생성 시 | Content↔AI 공용 토큰. OpenAI 키·모델은 AI에만 전달 |
| `AI_SERVICE_BASE_URL` | `http://127.0.0.1:8000` | | |
| `AI_SERVICE_CONNECT_TIMEOUT` · `AI_SERVICE_READ_TIMEOUT` | `1s` · `12s` | | |
| `AI_GENERATION_READ_TIMEOUT` | `75s` | | 생성·시뮬레이션 읽기 한도(공개 프록시 90초 안) |
| `OPERATIONS_SERVICE_TOKEN` | 빈 값 | | 운영 내부 API 토큰(32자 이상). 비면 기동은 되지만 운영 내부 API는 403 |
| `APP_CORS_ALLOWED_ORIGIN` | `http://localhost:5173` | | |
| `ATTACHMENT_S3_BUCKET` · `ATTACHMENT_S3_REGION` · `ATTACHMENT_S3_ENDPOINT` | `storyfork-setting-attachments` · `AWS_REGION`(없으면 `us-east-1`) · 빈 값 | | [네이티브 Content 첨부 설정](../../infrastructure/README.md#네이티브-content-첨부-설정) |
| `CORE_RABBITMQ_HOST` · `_PORT` · `_USER` · `_PASSWORD` | `localhost` · `5672` · 빈 값 | | 알림 사건 발행(Core와 같은 변수) |
| `MANUSCRIPT_INDEX_URL` · `MANUSCRIPT_INDEX_NAME` · `MANUSCRIPT_INDEX_INTERVAL_MS` | `http://127.0.0.1:9200` · `storyfork-manuscript-v1` · `60000` | | 원고 색인, 항상 켬([인프라](../../infrastructure/README.md#원고-색인용-elasticsearch-56-항상-켬)) |
| `SEARCH_INDEX_ENABLED` · `SEARCH_INDEX_URL` · `SEARCH_INDEX_INTERVAL_MS` | `false` · `http://127.0.0.1:9200` · `60000` | | 작품·세계관·카드 검색 색인 |
| `SERIAL_EPISODE_CREDIT_LIMIT` · `SERIAL_CHOICE_CREDIT_LIMIT` · `SERIAL_SUMMARY_CREDIT_LIMIT` · `SERIAL_SIMULATION_CREDIT_LIMIT` | `1000` · `5` · `5` · `5` | | 자율 연재 크레딧 예약 상한 |
| `COMMENT_FEEDBACK_WORKER_ENABLED` · `COMMENT_FEEDBACK_MULTI_ENABLED` · `COMMENT_FEEDBACK_INTERVAL_MS` | 꺼짐 · `false` · `1000` | | 댓글 피드백 분석 워커 |

| Spring 속성 | 기본값 | 설명 |
|---|---|---|
| `app.manuscript-build.enabled` | `false` | 회차 원고 전처리. 꺼져 있으면 접수 503 |
| `app.worldstudio.expanded-seed-enabled` | `true` | 확장 역사·전승 샘플 적재(시연용) |
| `app.worldstudio.sample-world-link-enabled` | `true` | CSV 샘플 작품의 WorldStudio 예약·자동 연결 |
| `spring.servlet.multipart.max-file-size` · `max-request-size` | `50MB` · `51MB` | 원고 가져오기 한도. 첨부 업로드의 10 MiB 검사는 별도 |

nginx 업로드 한도는 `works/` 51m, `world-studios/` 11m, `image-generations/` 6m입니다.

## 패키지 구조

기능 패키지마다 `controller` → `service` → `repository`(·`entity`)를 두고, 외부 호출은 `client`, 순수 규칙은 `domain`에 둡니다. 중복 `content.content` 패키지나 중앙 production ContentService는 없습니다.

```mermaid
flowchart LR
  Web["브라우저<br/>nginx·Vite /api"] --> Chain["보안 체인<br/>ContentSecurityConfig"]
  Ops["운영 서비스"] -->|"X-Operations-Service-Token"| Chain
  AI["AI Service"] -->|"X-Internal-Token"| Chain
  AIM["AI Service MCP 클라이언트"] -->|"/mcp + Bearer"| Chain
  Chain --> Ctrl["Controller"]
  Chain --> Mcp["MCP 도구"]
  Ctrl --> Svc["Service"]
  Mcp --> Svc
  Svc --> Repo["Repository·Entity"]
  Svc --> Cli["Client<br/>Core·AI·S3·ES"]
  Repo --> PG[("PostgreSQL")]
  Svc --> Neo[("Neo4j")]
  Svc --> Outbox["content_event_outbox"] --> MQ[("RabbitMQ<br/>storyfork.events")]
```

| 보안 체인 | 경로 | 인증 |
|---|---|---|
| AI 내부 | `/internal/v1/ai/**`, `/internal/v1/preprocessing-jobs/*/progress` | `X-Internal-Token` = `INTERNAL_TOKEN`(가장 먼저 매칭) |
| 운영 내부 | 그 밖의 `/internal/v1/**` | `X-Operations-Service-Token` = `OPERATIONS_SERVICE_TOKEN`. 미설정·짧음·불일치 403 |
| MCP | `/mcp`, `/mcp/**` | permitAll. Bearer가 있으면 Core로 확인한 회원으로 실행하고 인증 요구는 도구가 정함. CSRF·CORS 끔 |
| 공개 | 나머지 `/api/**` | 아래 [인증 표기](#공개-api) |

## 공개 API

인증 표기:

- **공개**: 익명 GET 허용(`/api/v1/public/**`, `GET /api/v1/works/*/serial-board`). Bearer가 오면 회원 기준 값(예: `liked`)을 채웁니다.
- **회원**: Bearer 필요. 모든 변경 요청은 CSRF 쿠키/`X-CSRF-TOKEN`·XOR 계약과 CORS를 지킵니다.
- **소유자**: 회원 + 업무 Service의 소유권 검사. 남의 자원은 보통 404입니다.

오류 본문은 `{ detail, code? }`입니다. 상태 코드 모음은 [실패·오류 코드](#실패오류-코드)를 봅니다.

### 작품

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| GET | `/api/v1/works` | 회원 | 내 작품 목록(삭제 제외, 최신 생성순) |
| POST | `/api/v1/works` | 회원 | 비공개 작품 생성(세계관·1회차 초안 함께) |
| GET | `/api/v1/works/{id}` | 소유자 | 내 작품 상세 |
| PUT | `/api/v1/works/{id}` | 소유자 | 제목·소개·장르·해시태그 수정 |
| DELETE | `/api/v1/works/{id}` | 소유자 | 소프트 삭제(DEC-42) |
| DELETE | `/api/v1/works/{id}/fork-publication` | 소유자 | Fork 공개 중단(발행 회차·기록 보존, 대기 예약 취소) |
| GET | `/api/v1/works/{id}/history` | 소유자 | 저장 버전·AI 제안·분기 정책·발행 이력 |
| PUT | `/api/v1/works/{id}/policy` | 소유자 | 원작 Fork 허용 정책(Fork 작품은 403) |
| GET · PUT | `/api/v1/works/{id}/operating-settings` | 소유자 | 운영 설정·집필 방식(`direct`·`assisted`·`autonomous`) |
| POST | `/api/v1/works/{id}/tag-suggestions` | 소유자 | 장르 1~2개·키워드 최대 10개 AI 후보(저장 안 함) |
| GET | `/api/v1/public/works` | 공개 | 공개 목록·검색 `q,f,sort,page,size` |
| GET | `/api/v1/public/works/ranking` | 공개 | 실시간 인기·급상승 `kind` |
| GET | `/api/v1/public/works/rankings` | 공개 | 기간별 랭킹 `kind,period,type,limit` |
| GET | `/api/v1/public/works/{id}` | 공개 | 공개 상세 |
| GET | `/api/v1/public/works/{id}/episodes/{number}` | 공개 | 공개 회차 읽기 |
| POST | `/api/v1/works/{id}/episodes/{number}/views` | 회원 | 조회 기록 |
| GET | `/api/v1/public/genres` | 공개 | 활성 장르 `[{ code, name, emoji, featured }]`(`position` 순) |

**작품 수정** `PUT /api/v1/works/{id}` 본문 `{ title, summary?, revision, genres?, hashtags? }`

- revision 충돌 409, 입력 오류 422. `genres`·`hashtags`를 생략(null)하면 그대로 두고, 보내면(빈 배열 포함) 등록과 같은 규칙(`validateWorkGenres`·`validateWorkHashtags`)으로 모두 검증한 뒤 통째로 바꿉니다.
- 장르는 활성 장르 중 서로 다른 1~2개입니다. 이미 붙은 숨긴 장르는 그대로 두면 통과합니다(DEC-56). 해시태그는 앞뒤 공백을 자른 0~10개이고 빈 태그는 거절합니다.
- 검증에 실패하면 제목·소개도 바뀌지 않고 revision도 오르지 않습니다. `work_genre`·`work_hashtag`는 지우고 다시 넣습니다(삭제를 먼저 DB로 내보내 같은 키 충돌 방지).
- Fork는 장르·해시태그를 물려받지 않으므로 소유자면 똑같이 수정합니다. 작품 유형(`creationType`) 수정은 범위 밖입니다.

**응답 필드**

| 필드 | 규칙 |
|---|---|
| `authorName` | 모든 응답에서 소유자의 Core 최신 닉네임. `work.author_name` 칼럼은 읽지 않음 |
| `views` | 공개 목록·검색·랭킹에서만 채움(기간 랭킹은 그 `period`의 조회 수), 그 밖은 0 |
| `likes` | 공개 목록·검색·랭킹·상세에서 작품 ID 묶음으로 한 번에 셈(집계 칼럼 없음), 소유자 응답은 0 |
| `liked` | Bearer가 오는 공개 상세에서만, 익명은 false |
| `worldStudioId` | 소유자 응답에만, 공개 응답은 항상 null |
| `worldLinked` | 공개 응답에도 세계관 연결 여부만 표시 |

**작품 검색·실시간 랭킹·조회 기록** ([계약](../../docs/design/work-search-ranking-contract.md), `WorkViewService`)

- `kind` 누락 400. `f`·`sort`·`kind`는 소문자 정확 일치 외(빈 문자열 포함) 422. `page`·`size`는 문자열로 받아 빈 값·Int 범위 밖도 422.
- 공백뿐인 `q`는 필터 없음. 해시태그는 검색어·저장값 모두 앞 `#`을 무시합니다. `f=author`는 소유자(`owner_id`) Core 최신 닉네임(없으면 `탈퇴한 회원`)을 보고 `f=all`에도 포함합니다.
- 공개 여부는 운영 제한을 뺀 `WorkAccessResult.publiclyVisible()` 하나로 판단합니다. 제한 작품은 작가 검색을 포함한 검색·랭킹에서 빠지고 조회 기록도 404입니다.
- 조회 기록 `work_view`는 공개 작품의 발행 회차에만 생깁니다. 같은 날 중복은 nativeQuery 없이 저장소 호출마다 독립 트랜잭션으로 선검사하고, unique 위반 시 행이 있으면 무시합니다.
- 검색은 공개 작품을 메모리에서 거르고 정렬한 뒤 잘라 줍니다(총 개수 없음, SQL `LIMIT/OFFSET` 없음). 랭킹은 최근 48시간 조회가 있는 작품만 읽어 10개를 조립합니다.

**기간별 랭킹** ([계약](../../docs/design/work-search-ranking-contract.md#기간별-랭킹인기-추이-기능표-45), `WorkRankingController` → `WorkService.rankings`)

- `kind` 누락 400, `kind`·`period`·`type` 소문자 정확 일치 외 422, `limit`은 숫자가 아니거나 1~50 밖이면 422. 잘못된 값은 어떤 조회보다 먼저 거절합니다.
- 기간 조회 수 `WorkViewService.counts(window)`, 기간 좋아요 `WorkLikeRepository.countByWorkSince`, 마지막 발행 `PublicationEventRepository.lastPublishedByWork`(JPQL)로 요청마다 셉니다. 발행은 `episode_current`처럼 `outcome='applied'`인 `publish`·`republish`·`replace`만 셉니다.
- 점수·동점 규칙(`periodRankingIds`)으로 전체 순위를 매긴 뒤 앞에서부터 `publiclyVisible()`과 `type`을 확인하며 `limit`개를 모읍니다. 순위는 type 안에서 매겨집니다. `updatedAt`은 `updated`에서만 채웁니다.
- 요청마다 작품 전체 행과 후보별 `access.get`을 읽는 시연 규모 구현이며 캐시·배치가 없습니다.

**장르 추천** `POST /tag-suggestions`: 제목·소개와 발행 회차(상속 제외, 앞에서 최대 3개)로 후보를 받습니다. 남의·없는 작품 404, 발행 회차 없음 409, AI 결과 오류 502, AI 사용 불가 503, 시간 초과 504. 저장은 작품 수정 API가 합니다.

### 회차·버전·발행

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| GET · POST | `/api/v1/works/{id}/episodes` | 소유자 | 회차 목록 · 다음 번호 회차 생성(제목 비었거나 120자 초과 422) |
| GET | `/api/v1/works/{id}/episodes/{number}` | 소유자 | 초안·저장 버전·발행 상태 |
| PUT · DELETE | `/api/v1/works/{id}/episodes/{number}/draft` | 소유자 | 초안(제목·본문·작가의 말) 저장 · 초안만 삭제. 상속 회차 403, revision 불일치 409 |
| GET | `/api/v1/works/{id}/episodes/{number}/order-scope` | 소유자 | 순서 변경 후보 번호·제한 사유(이동 안 함) |
| DELETE | `/api/v1/works/{id}/episodes/{number}` | 소유자 | 참조 없는 마지막 회차 소프트 삭제(아니면 409) |
| GET · PUT | `/api/v1/works/{id}/episodes/{number}/world-basis` | 소유자 | 회차의 기준 세계관 확정 버전 조회·선택(다른 선택으로 바뀐 수정 번호 409) |
| POST | `/api/v1/works/{id}/episodes/{number}/versions` | 소유자 | 불변 원고 버전 저장 |
| POST | `/api/v1/works/{id}/episodes/{number}/restore` | 소유자 | 버전 복원 |
| PUT | `/api/v1/works/{id}/draft` | 소유자 | 작품 단위 초안 저장 |
| POST | `/api/v1/works/{id}/episodes/{number}/publish` | 소유자 | 저장본 선택 발행 |
| PUT | `/api/v1/works/{id}/episodes/{number}/visibility` | 소유자 | 공개 중단·재공개 |
| POST | `/api/v1/works/{id}/publish` | 소유자 | 작품 단위 발행 |
| GET · POST | `/api/v1/works/{id}/episodes/{number}/publication-schedules` | 소유자 | 예약 발행 목록·등록 |
| PUT · DELETE | `/api/v1/works/{id}/episodes/{number}/publication-schedules/{scheduleId}` | 소유자 | 예약 수정·취소 |
| GET | `/api/v1/works/{id}/context` | 소유자 | 작성자용 허용 문맥(기준 회차까지, `includeSettings=false`면 설정 제외) |
| GET | `/api/v1/public/works/{id}/context` | 공개 | 독자용 허용 문맥(발행 범위) |

- 예약 발행은 실행 때 Core `verify-scheduled-member`로 소유자를 다시 확인합니다.
- 운영 제한 작품은 공개 목록에서 빠지고 공개 상세·문맥·표지·회차 이미지와 새 Fork 생성은 404/403입니다. 작가 스튜디오(`/api/v1/works`)는 그대로입니다.

### Fork·AI 제안·집필 AI

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| POST | `/api/v1/works/{id}/forks` | 회원 | 공개 원작에서 Fork 생성(기준 회차 보존). 정책 위반 403, 이미 Fork 있음·원작 세계관 미연결 409 |
| POST | `/api/v1/works/{id}/world/changes` | 소유자 | Fork의 원본 변경 적용·거절 기록 |
| POST | `/api/v1/works/{id}/proposals` | 소유자 | AI 제안 생성(consent 필요, 원고 안 바꿈) |
| POST | `/api/v1/works/{id}/writing/drafts` · `/writing/patches` | 소유자 | AI 새 원고 · 부분 수정 |
| POST | `/api/v1/works/{id}/proposals/{pid}/accept` | 소유자 | 제안을 새 버전으로 반영 |
| POST | `/api/v1/works/{id}/writing-ai/orchestrations` | 소유자 | 집필 AI 새 턴·이어가기. Writing 결과는 작가 승인(resume) 때만 AI가 작가 Bearer로 MCP를 거쳐 초안에 반영 |
| POST · GET | `/api/v1/works/{id}/chat/sessions` | 소유자 | 대화 id 발급 · 내 대화 목록(최근순) |
| GET · PATCH · DELETE | `/api/v1/works/{id}/chat/sessions/{threadId}` | 소유자 | 대화 조회 · 제목 수정 · 삭제 |
| POST | `/api/v1/works/{id}/chat/sessions/{threadId}/messages` | 소유자 | 새 턴·resume을 AI SSE(`plan·started·answer·step·waiting·done·error`)로 중계 |
| PUT · DELETE | `/api/v1/works/{id}/chat/sessions/{threadId}/messages/{index}` | 소유자 | 메시지 고쳐 다시 실행 · 그 뒤 대화 삭제 |
| PUT | `/api/v1/works/{id}/chat/sessions/{threadId}/messages/{index}/feedback` | 소유자 | 답변 좋아요·싫어요(없으면 취소, 대기 중 409) |

집필 AI SSE는 요청 스레드에서 바로 흘립니다(최대 3분, `X-Accel-Buffering: no`). send·edit는 회원별 동시 3건·분당 30건을 넘으면 429입니다.

### 원고 파일·이미지·표지

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| POST | `/api/v1/works/{workId}/manuscript-imports/preview` | 소유자 | TXT·EPUB 미리보기 |
| POST | `/api/v1/works/{workId}/manuscript-imports` | 소유자 | 가져오기 확정(multipart `file`·`request`) |
| GET · POST | `/api/v1/works/{workId}/manuscript-imports/bulk` | 소유자 | 일괄 가져오기 기준 조회(`no-store`) · 일괄 확정 |
| GET | `/api/v1/works/{workId}/manuscript-export` | 소유자 | TXT·EPUB 내보내기 |
| POST · GET | `/api/v1/works/{work}/episodes/{number}/images` | 소유자 | 원고 이미지 올리기 · 목록 |
| PATCH | `/api/v1/works/{work}/episodes/{number}/images/{id}` | 소유자 | 대체 텍스트 수정 |
| GET | `/api/v1/works/{work}/episodes/{number}/images/{id}/content` | 소유자 | 원고 이미지 바이트 |
| GET | `/api/v1/public/works/{work}/episodes/{number}/images` · `/{id}/content` | 공개 | 공개 회차 이미지 목록·바이트 |
| GET · PUT · DELETE | `/api/v1/works/{work}/cover` | 소유자 | 작품 표지 정보·업로드·삭제 |
| GET | `/api/v1/works/{work}/cover/content` | 소유자 | 표지 바이트(`size=thumb`) |
| GET | `/api/v1/public/works/{work}/cover/content` | 공개 | 공개 표지 바이트(`size=thumb`) |

- 가져오기·내보내기·설정 첨부 파일명 수정·원고 이미지 대체 텍스트(`content_image.alt_text`)는 [원고 가져오기·내보내기 계약](../../docs/design/manuscript-import-export-contract.md)을 따릅니다.
- 원고 가져오기가 회차를 저장하면 세계관 구축을 자동 접수합니다([회차 원고 전처리](#회차-원고-전처리)).
- 표지 썸네일(`size=thumb`) 규칙은 [이미지 생성 계약](../../docs/design/image-generation-contract.md)을 봅니다.

**EPUB 원고 서식** ([원고 기본 서식 계약](../../docs/design/manuscript-format-contract.md), DEC-48)

| 원고 문법 | EPUB |
|---|---|
| 소제목 | `<h2>` |
| 연속한 인용 줄 | `<blockquote>`(줄마다 `<p>`) |
| 구분선 | `<hr/>` |
| 굵게 · 기울임 | `<strong>` · `<em>` |

- 문법은 `manuscript/domain/ManuscriptFormat`의 순수 함수(`line`·`inline`)이고 프런트와 같은 검증 표를 `ManuscriptFormatTest`가 지킵니다.
- 공백·줄바꿈 글자는 JavaScript 정규식의 `\s`·`.` 집합을 직접 적어 프런트와 맞춥니다. 한 줄이 2,000자를 넘으면 굵게·기울임을 해석하지 않습니다.
- 줄 안 서식은 한 번 훑는 스캐너로 찾습니다(시간은 길이 × 겹침 깊이). 계약의 정규식 구현은 `ManuscriptFormatTest`에 기준으로 남아 무작위 줄에서 결과를 비교합니다.
- TXT 내보내기·저장 형식은 그대로이고 서식 기호가 없는 원고의 EPUB 출력도 같습니다.

### 이미지 생성

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| POST | `/api/v1/image-generations` | 회원 | 비동기 생성 접수(헤더 `Idempotency-Key`, 202) |
| POST | `/api/v1/image-generations/with-reference` | 회원 | 참고 이미지(5 MiB 이하) 포함 접수 |
| GET | `/api/v1/image-generations/by-request/{key}` · `/{id}` | 회원 | 요청 키·작업 id로 조회 |
| GET | `/api/v1/image-generations/{id}/content` | 회원 | 결과 미리보기 |
| DELETE | `/api/v1/image-generations/{id}` | 회원 | 작업 삭제 |
| GET | `/api/v1/public/cover-references/{version}` | 공개 | 서버 내장 기본 참조 원화 |

적용·발행은 기존 대상 API가 합니다. 상태·재시도·모델 규칙은 [이미지 비동기 생성 계약](../../docs/design/image-generation-contract.md)이 정본입니다.

### 댓글·댓글 분석

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| GET | `/api/v1/public/works/{id}/episodes/{number}/comments` · `/{commentId}` | 공개 | 회차 댓글 목록·상세 |
| GET | `/api/v1/public/works/{id}/comments` | 공개 | 작품 전체 댓글(현재 발행 회차) |
| POST | `/api/v1/works/{id}/episodes/{number}/comments` | 회원 | 댓글 작성 |
| PUT · DELETE | `/api/v1/works/{id}/episodes/{number}/comments/{commentId}` | 회원 | 수정·삭제 |
| PUT · DELETE | `/api/v1/works/{id}/episodes/{number}/comments/{commentId}/like` | 회원 | 좋아요·취소 |
| GET | `/api/v1/works/{id}/comment-feedback` | 소유자·운영자 | 분석 목록 `{ total, pending, failed, items }` |
| GET | `/api/v1/works/{id}/comment-feedback/multi` | 소유자·운영자 | 다중 항목 피드백 `episode,aspect,direction,offset,size` |
| GET | `/api/v1/works/{id}/comment-feedback/counts` | 소유자·운영자 | 완료 행 집계(`episode` 선택) |
| GET | `/api/v1/works/{id}/episodes/{number}/comments/{commentId}/feedback-analysis` | 소유자·운영자 | 댓글 하나의 분석 상태 |
| POST | `…/feedback-analysis/retry` | 소유자·운영자 | FAILED 행만 다시 등록(202, 실행 중·완료 409) |

**댓글** ([계약](../../docs/design/episode-comment-contract.md)이 정본, 아래는 구현 선택)

- 본문·인용은 앞뒤 공백을 잘라 저장하고 공백뿐인 인용은 `null`입니다. 입력 검증(422) → 작품·댓글 조회(404) → 작성자 확인(403) 순서입니다.
- 공개 판정은 `WorkAccessService.published`와 `episode_current.published_version_id`를 씁니다. 비공개·제한 작품은 `공개 작품을 찾을 수 없어요.`, 미발행 회차는 `공개 회차를 찾을 수 없어요.`(둘 다 404)입니다.
- 좋아요 `INSERT`는 서비스 트랜잭션 밖에서 독립 실행해 동시 중복을 멱등 처리합니다. `likes` 정렬과 작품 전체 댓글은 최근 200개 안에서 메모리로 정렬합니다.
- 작성자 이름은 저장하지 않고 Core 닉네임으로 채웁니다. 응답을 만들지 못하면 쓰기 트랜잭션이 되돌려집니다.
- 운영자가 숨긴 댓글은 공개 API에서 `hidden: true`·`body: ""`·`quote: null`이고 수정·좋아요/취소는 409 `COMMENT_HIDDEN`(작성자 삭제는 허용)입니다.

**댓글 피드백 분석** ([계약](../../docs/design/content-service-migration-contract.md#회차-댓글-피드백-분석)): 신규 댓글·본문 변경을 같은 트랜잭션에서 분석 대기 행으로 기록하고 스케줄러가 `INTERNAL_TOKEN`으로 AI에 보냅니다. 상태는 PENDING → RUNNING → COMPLETED/FAILED이며 분류 결과에는 숨김·삭제 권한이 없습니다.

### 제보·수정 제안·작품 소식

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| POST | `/api/v1/works/{id}/episodes/{number}/feedback-reports` | 회원 | 제보 등록 |
| GET | `/api/v1/public/works/{id}/episodes/{number}/feedback-reports` · `/{reportId}` | 공개 | 회차 제보 목록·상세 |
| GET | `/api/v1/works/feedback-reports/mine` · `/inbox` | 회원 | 내 제보 · 작가 피드백함(`workId` 선택) |
| PUT | `/api/v1/works/{id}/feedback-reports/{reportId}/visibility` | 제보자 | 공개 범위 |
| POST | `…/feedback-reports/{reportId}/corrections` · `/withdrawal` | 제보자 | 정정 · 철회 |
| POST | `…/feedback-reports/{reportId}/check` · `/responses` | 소유자 | 확인 · 답변 |
| PUT | `…/feedback-reports/{reportId}/status` | 소유자 | 상태 변경 |
| POST | `/api/v1/works/{id}/episodes/{number}/edit-suggestions` | 회원 | 수정 제안 등록 |
| GET | `/api/v1/works/{id}/edit-suggestions/{suggestionId}` | 제안자·소유자 | 제안 상세 |
| GET | `/api/v1/works/edit-suggestions/mine` · `/inbox` | 회원 | 내 제안 · 작가 피드백함 |
| PUT | `…/edit-suggestions/{suggestionId}/edited-text` | 소유자 | 작가 편집안 저장 |
| POST | `…/edit-suggestions/{suggestionId}/approval` · `/rejection` · `/hold` | 소유자 | 승인 · 거절 · 보류 |
| GET | `/api/v1/public/works/{id}/notices` | 공개 | 작품 소식 목록(고정 먼저·최신순, 최대 200개) |
| POST | `/api/v1/works/{id}/notices` | 소유자·운영자 | 소식 작성 |
| PUT · DELETE | `/api/v1/works/{id}/notices/{noticeId}` | 소유자·운영자 | 소식 수정 · 소프트 삭제 |

**회차 제보** ([계약](../../docs/design/feedback-report-suggestion-contract.md) 1절, `feedbackreport` 패키지)

- 상태 전이·열람 권한·입력 정리는 순수 함수 `FeedbackReportPolicy`이고 서비스는 결과대로 저장·응답만 합니다. 입력 검증(422) → 조회(404) → 권한(403) 순서입니다.
- 등록·회차 목록·상세는 공개 작품의 발행 회차만 대상(아니면 404)입니다. 이미 있는 제보의 쓰기는 작품이 삭제되지 않았으면 비공개 작품에도 허용합니다(피드백함에서 처리 못 하는 일을 막기 위함).
- 요청자가 볼 형태가 없는 비공개 제보(제보자·소유자가 아니고 공개 답변도 없음)는 읽기·쓰기 404입니다. 원문 없이 공개 답변만 보이는 제보는 상세 200, 쓰기 403입니다.
- 작가 확인과 답변은 독립이라 답변해도 `authorChecked`는 확인 전까지 false입니다. 같은 제보의 쓰기는 `PESSIMISTIC_WRITE`로 잠급니다.
- 내 제보 목록은 작품이 비공개·삭제돼도 남기고, 피드백함은 삭제된 작품을 뺍니다.
- 피드백함 `workId`는 소유 작품 목록에서 먼저 거른 뒤 최근 200개 상한을 적용합니다. 내 작품이 아니거나 삭제·없음·형식 오류면 조회 없이 빈 목록 200(문자열 비교라 형식 오류도 400 아님)이고, 빈 값(`workId=`)은 생략과 같습니다.
- 표시명은 보이는 사람의 ID(원문이 숨겨진 제보의 제보자 제외)를 모아 `CoreNicknameService`에 한 번 묻습니다.
- 한계: 회차 목록은 최근 200개 안에서 권한을 거르므로 비공개 제보가 많으면 오래된 공개 제보가 안 보일 수 있습니다. 알림·상태 이력·유해 필터는 없습니다.

**수정 제안** ([계약](../../docs/design/feedback-report-suggestion-contract.md) 2절, `editsuggestion` 패키지)

- 입력 검증(422)이 접근 판정(404·403)보다 먼저이고 문장·사유는 앞뒤 공백을 자릅니다. 소유자 전용 쓰기는 제안자면 403, 볼 수 없는 사람이면 404입니다.
- `WorkAccessService.own`으로 작품 행을 잠가 같은 작품의 쓰기를 직렬화합니다. 삭제된 작품은 모두 404이고 목록에서 빠집니다.
- 피드백함 `workId` 규칙은 제보 피드백함과 같습니다. 편집안이 변경 전 문장과 같으면 422입니다(접근 판정 뒤 비교).
- 승인은 `EpisodeService.read`로 초안·revision을 읽고 `EpisodeVersionService.save`로 새 초안 버전을 만듭니다. 발행은 하지 않습니다.
- 초안 저장과 상태 기록은 한 트랜잭션(`contentTransactions`)입니다. 저장이 예외로 끝나면 되돌린 뒤 새 트랜잭션에서 `approved`+`failed`+사유만 기록합니다(그 사이 다른 판단이 있으면 덮어쓰지 않고 409).
- 실패 사유는 `ContentFailure` 문구, 그 밖의 예외는 고정 문장입니다. `approved`+`failed`는 거절할 수 없고 재승인만 됩니다. Core 닉네임 조회 실패로 응답을 못 만든 승인은 통째로 취소됩니다.
- 범위 검사 `EditScopePolicy`는 응답마다 계산하는 표시 전용 값입니다. 숫자 묶음(`1.5`·`1,000`)이 바뀌면(구분자만 옮겨도) 문장부호 규칙보다 먼저 `review`이고, 문장부호는 유니코드 `\p{P}`입니다.
- 한계: 알림·자동 승인·발행 없음, 목록 최대 200개, 같은 문장이 초안에 여러 곳이면 반영 실패로 두고 작가가 직접 고칩니다.

**작품 소식** ([계약](../../docs/design/work-notice-contract.md), `notice` 패키지)

- 운영자 여부는 Core `POST /internal/v1/auth/verify` 응답의 `operator`를 `ROLE_OPERATOR` authority로 전달해 판단합니다(Principal 이름은 회원 UUID).
- 입력 검증(422) → 작품 조회(404) → 권한(403) 순서이고 제목·본문은 앞뒤 공백을 자릅니다. 권한은 작품 단위라 소식이 없어도 403이고, 없거나 삭제된 작품은 누구에게나 404입니다.
- `POST`의 `Location`은 수정·삭제 경로이며 단건 조회 API는 없습니다. `author_id`를 보존하지만 응답에 작성자는 없습니다.
- 소유자·운영자는 비공개·제한 작품에도 쓸 수 있고(삭제 작품만 404) 공개 목록은 공개 작품에서만 보입니다.
- 한계: 페이지 나눔은 화면이 하며 알림·예약 게시·첨부·댓글·조회 수는 없습니다.

### 관심·좋아요·독서·저장 사용량

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| PUT · DELETE | `/api/v1/works/{id}/interest` | 회원 | 관심 등록·해제(204 멱등) |
| GET | `/api/v1/works/interests` | 회원 | `{ "workIds": [...] }`(최근 등록순, 지금 공개가 아닌 작품 제외) |
| PUT · DELETE | `/api/v1/works/{id}/like` | 회원 | 좋아요·취소(멱등, 작가 본인 허용) |
| PUT | `/api/v1/works/{id}/reading/{number}` | 회원 | 독서 기록 |
| GET | `/api/v1/works/reading` | 회원 | 독서 목록 |
| DELETE | `/api/v1/works/{id}/reading` | 회원 | 본인 독서 기록 삭제(공개 여부 무관, 없어도 204) |
| GET | `/api/v1/me/storage-usage` | 회원 | 저장 사용량 `items`(큰 순) |

- 관심·좋아요·독서는 [독서 관리 계약](../../docs/design/reading-management-contract.md)을 따르고(`WorkInterestService`·`WorkLikeService`·`ReadingService`) `publiclyVisible()`로 판단합니다. 비공개·제한·없는 작품 404, 비로그인 401입니다.
- 독서 기록은 공개 작품의 발행 회차(Fork 상속 포함, `EpisodeCurrentRepository.findByWorkIdAndSequence(id, n)?.publishedVersionId`)만 받습니다. 이어 읽기 위치는 최댓값이 아니라 **방금 연 회차**이고 연 회차는 한 번만 더합니다.
- 독서 목록은 최근 읽은 작품순, 회차는 오름차순입니다. 지금 공개가 아닌 작품은 빼지만 행은 남겨 다시 공개되면 돌아옵니다.
- 같은 회원의 동시 요청은 서비스 트랜잭션 없이 저장소 호출마다 독립 트랜잭션으로 처리합니다. 이어 읽기 첫 행 unique 위반은 한 번 더 시도해 갱신하고, 연 회차는 행이 있을 때만 무시합니다.
- 저장 사용량([UC-19](../../docs/usecase-spec/UC-19.md), `StorageUsageService`)은 원고(초안 우선, 없으면 최신 저장본)·옛 세계관 설정 문서·WorldStudio 카드 본문의 UTF-8 바이트와 원고 이미지 업로드 바이트입니다. 쿼리는 각 저장소의 `storageItems`에 있고 Fork 상속 회차·삭제 작품·표지·과거 버전은 빼며 합계는 화면이 계산합니다.
- 한계: 회원 탈퇴 시 관심·좋아요·독서 기록 삭제 없음, 관심·독서 목록의 작품별 접근 조회(N+1).

### 계획

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| GET · POST | `/api/v1/works/{workId}/story-plans` | 소유자 | 플롯·장면 계획 목록·생성 |
| GET · PUT · DELETE | `/api/v1/works/{workId}/story-plans/{id}` | 소유자 | 조회·수정·논리 삭제 |

- 남의 작품·계획은 404입니다. 수정·삭제는 계획 `revision`을 쓰고 충돌은 409입니다.
- 인물·장소는 `WorldService.read().settings`에서 분류와 허용 범위를 확인하고, 회차는 그 작품에서 확인한 내부 ID로 연결합니다.
- 회차가 삭제되면 계획은 남기고 `episodeMissing`으로 알리며 재사용된 번호에 자동 연결하지 않습니다. 논리 삭제 계획은 일반 조회에서 빼고, 하위 장면이 남은 플롯은 삭제하지 않습니다.
- 원고·사전·Fork 독립 상태는 바꾸지 않습니다.

### AI 자율 연재

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| GET · PUT | `/api/v1/works/{id}/ai-serial` | 소유자 | `{enabled, days, time, direction}` 조회 · `{days, time, direction}`만 저장(`enabled` 무시, 저장한 적 없으면 꺼짐 기본값 200) |
| POST | `/api/v1/works/{id}/ai-serial/run` | 소유자 | 지금 실행(202 본문 없음) |
| GET | `/api/v1/works/{id}/ai-serial/boards` | 소유자 | 게시판 최신순 최대 50개 |
| GET | `/api/v1/works/{id}/serial-board` | 공개 | 독자 게시판(공개 작품만) |
| PUT · DELETE | `/api/v1/works/{id}/serial-board/vote` | 회원 | 투표 `{choiceId}`(204) |
| POST | `/api/v1/works/{id}/serial-board/proposals` | 회원 | 제안 글 `{kind, title, body, simulation?}`(201 `{id}`) |
| PUT · DELETE | `/api/v1/works/{id}/serial-board/proposals/{proposalId}/like` | 회원 | 추천(204, 글마다 회원당 한 번) |
| POST | `/api/v1/works/{id}/serial-board/proposals/{proposalId}/hide` | 소유자 | 제안 숨김(204) |

[계약](../../docs/design/ai-serial-contract.md)이 정본입니다(UC-18).

**켜기·끄기와 쓰기 잠금**

- 켜기·끄기는 `PUT /api/v1/works/{id}/operating-settings`의 `writingMode` 하나입니다. `autonomous`를 저장하면 같은 트랜잭션·작품 잠금 안에서 `ai_serial.enabled`가 켜지고(설정 행이 없으면 기본값으로 만들고, 발행된 회차가 있으면 다음 회차 게시판을 엶) 다른 방식이면 꺼집니다.
- `autonomous`에서 바꿀 때 실행 중(`queued`·`running`)이면 409 `SERIAL_RUNNING`(버전도 남지 않음)입니다. 세계관 연결은 켜기·설정 저장에는 필요 없고 회차 실행에 필요합니다.
- `autonomous`인 동안 소유자는 1화만 직접 씁니다. 1화 초안·버전·되돌리기·발행·공개 중단/재공개·예약 등록/수정·삭제와, 활성 회차가 없을 때의 새 회차는 됩니다.
- 2화부터의 회차 쓰기, 원고 가져오기, 회차가 있을 때의 새 회차, 대상 회차(마지막 발행+1)가 2화 이상인 `PUT /works/{id}/draft`·`POST /works/{id}/publish`는 409 `SERIAL_LOCKED`(`AI 자율 집필 중에는 1화만 직접 쓸 수 있어요. 운영 설정 > 집필 방식을 바꾸면 모든 회차를 쓸 수 있어요.`)입니다. REST·MCP·집필 AI 반영 모두 같은 서비스를 거칩니다.
- 막지 않는 것: 1화 수정 제안 승인(제안한 회차 기준), 연재 실행 자신의 저장·발행, 켜기 전 등록한 예약 발행의 실행, 예약 취소·목록, 작품 정보·세계관·댓글.
- AI는 1화를 쓰지 않으므로 발행된 회차가 없으면 게시판을 열지 않고 지금 실행은 409 `SERIAL_NO_BOARD`입니다.

**독자 게시판** `GET …/serial-board` → `{enabled, board, choices, myChoiceId, proposals, summary}`

| 필드 | 내용 |
|---|---|
| `enabled` | AI 자율 집필 여부 |
| `board`·`choices`·`proposals` | 투표·제안을 받는 열린 게시판의 것. 마감·실행 중이면 `board` null, 나머지 빈 배열 |
| `choices` | AI 선택지 4개(번호순, 득표 수) |
| `myChoiceId` | Bearer가 있으면 내 투표 |
| `proposals` | 숨기지 않은 제안 글 최신순 최대 200개(추천 수·내 추천 여부·내 글 여부) |
| `summary` | 마지막 발행 게시판의 종합 문장 |

- 투표: 열린 게시판 없음 409 `SERIAL_NO_BOARD`, 열린 게시판의 선택지가 아니면 404, 같은 회원의 첫 표가 동시에 겹치면 409 `VOTE_CONFLICT`.
- 제안 글: `general`·`simulation`만(설정 카드 제안 없음). 제목 ≤100자·본문 ≤2,000자, 회원당 개수 제한 없음, 열린 게시판 없음 409 `SERIAL_NO_BOARD`.
- `simulation`은 AI가 공개 회차·독자 설정 위키 카드만으로 장면 미리보기를 만들고 작성자 크레딧으로 정산합니다. 크레딧 부족 409 `INSUFFICIENT_CREDIT`, 실패면 해제하고 저장하지 않으며, AI 대기 중 처음 본 게시판이 발행돼 다음 게시판이 열렸으면 해제 후 409 `SERIAL_NO_BOARD`입니다.
- 추천: 숨긴·없는 글 404, 같은 회원의 첫 추천이 동시에 겹치면 409 `LIKE_CONFLICT`.
- 지금 실행: 꺼짐 409 `SERIAL_DISABLED`, 열린 게시판 없음 409 `SERIAL_NO_BOARD`, 이미 실행 중 409 `SERIAL_RUNNING`.

**스케줄 실행** — 1분 `@Scheduled`(전용 `serialScheduler`)가 작품 잠금 안에서 켜진 연재만 `open|queued → running` 조건부 갱신으로 한 번 실행합니다. 대상은 일정(KST, 정한 시각부터 1시간 안·오늘 미실행)과 지금 실행 요청(`queued`)입니다.

```mermaid
sequenceDiagram
  participant S as serialScheduler
  participant C as Content
  participant Core as Core 크레딧
  participant AI as AI Service
  S->>C: 1분 점검(작품 잠금, open|queued→running)
  C->>C: 관련 장면 검색·세계관 읽기(실패 시 종료)
  C->>Core: 예약(SERIAL_EPISODE_CREDIT_LIMIT)
  C->>AI: 회차 집필(인물 시뮬레이션 필수)
  AI-->>C: 원고
  C->>C: 소유자 명의 저장·발행
  alt 발행 성공
    C->>Core: 정산
  else 실패
    C->>Core: 해제(차감 없음)
  end
```

1. **크레딧 예약**: 소유자 사용 가능 잔액이 `SERIAL_EPISODE_CREDIT_LIMIT`(기본 1000, 인물 시뮬레이션 장면까지 같은 예약으로 센 추정 상한) 이상이어야 실행됩니다.
2. **입력**: 1위 선택지(득표 많은 것, 동률은 앞 번호, 표가 없으면 1번, 선택지가 없으면 생략) + 추천 상위 3개 제안 글(동률은 먼저 쓴 글, 숨긴 글 제외) + 소유자 허용 문맥(최근 발행 회차 3개, 세계관이 연결돼 있으면 그 초안의 활성 카드, 60,000자 이내).
3. **문맥** `serialContext`(선택지·시뮬레이션·회차 실행 공통): 최근 3화 원문 + 그 이전 회차의 저장된 요약 `summaries`(없거나 낡은 회차는 빠짐). 6만 자를 넘으면 최근 원문 다음으로 오래된 요약부터 뺍니다. 회차 실행만 `related`를 더합니다.
4. **related**: 1위 선택지 글과 추천 상위 제안 글 제목으로 `ManuscriptQaService.searchRelated`(벡터 검색 → 발행 원문 재대조)를 독자 범위로 한 번 불러 최근 3화 이전 인용 최대 6개(각 ≤256자)를 붙입니다. 크레딧 예약 앞이고, 실패하면 임의로 빼지 않고 `관련 장면 검색에 실패했습니다.`로 끝냅니다(0개는 정상, 비공개·제한 작품은 색인되지 않아 빈 목록).
5. **세계관**: 회차 실행은 AI 인물 시뮬레이션을 반드시 거칩니다(대체 경로 없음, [계약](../../docs/design/ai-serial-contract.md#회차-집필은-반드시-인물-시뮬레이션으로-2026-11-22-사용자-결정)). 예약 앞에서 세계관을 읽어 AI 요청 `world`로 싣습니다.
   - 연결된 세계관: `WorldStudioService.draft`(MCP `world_studio_read`와 같은 읽기)를 소유자 권한으로 직전 회차(대상−1) 시점 관계로 읽고, 「동일 인물」만 최신 시점으로 한 번 더 읽어 `identity`에 덧붙입니다.
   - 연결이 없으면 Fork가 이어받는 원작 세계관(`WorkWorldService.inheritedWorld`, MCP `work_inherited_world`와 같은 읽기).
   - 둘 다 없으면 AI를 부르지 않고 `연결된 세계관이 없어 시뮬레이션으로 집필할 수 없습니다.`(예약 앞이라 해제할 것 없음), 읽기 실패는 다른 세계관으로 대신하지 않고 `AI 생성에 실패했습니다.`입니다.
6. **AI**: 인물 시뮬레이션을 거치는 최악 약 30분이라 읽기 한도는 35분입니다.
7. **저장·발행**: 예약 발행과 같은 경로로 소유자 명의 저장·발행합니다. 대상 회차에 소유자가 쓰던 본문이 있으면 덮어쓰지 않고 실패합니다.
8. **정산**: 발행에 실패하면 차감 없이 해제합니다.

**실패 처리**

- `failed`와 고정 사유를 남깁니다: `크레딧이 부족합니다.` · `크레딧 상한을 넘었습니다.`(AI 402 `CREDIT_LIMIT_EXCEEDED`) · `관련 장면 검색에 실패했습니다.` · `연결된 세계관이 없어 시뮬레이션으로 집필할 수 없습니다.` · `검수를 통과하지 못했습니다.` · `AI 생성에 실패했습니다.` · `발행에 실패했습니다.` · `작성 중인 원고가 있어 발행하지 않았습니다.`
- 같은 대상 회차의 새 게시판에 선택지·투표·제안 글(추천은 글을 따라감)과 선택지 시도 시각을 옮겨 다시 시도할 수 있게 합니다.
- 서버 재시작으로 `running`에 45분 넘게 남은 행도 같은 방식으로 닫습니다. 정체 기준은 AI 읽기 한도 35분보다 길어야 하며 `SerialRulesTest`가 고정합니다.
- 인물 시뮬레이션 실패(인물 카드 없음 409, 필수 인물 문서 비어 있음·「동일 인물」 오류·계획 오류 409·422, 장면 미완료·검사 불합격·형식 오류 502, 장면 시간 초과 504 등)는 AI의 `{detail}`을 사유로 남깁니다. 조건은 AI 상태 409·422·502·504, `detail`이 문자열, `code`가 `SERIAL_REVIEW_FAILED`·`CREDIT_LIMIT_EXCEEDED`가 아닐 때입니다.
- 이 사유는 공백·줄바꿈·제어 문자를 한 칸으로 줄여 300자까지 남기고 응답 본문 전체는 로그에 남기지 않습니다. 502·504 문구에는 모델이 쓴 이유가 섞일 수 있지만 진단을 위해 그대로 두며 소유자 기록에만 실립니다.
- `detail`이 배열이거나(FastAPI 요청 검증 오류 등) 본문을 못 읽으면, 그리고 연결·시간 초과·그 밖의 상태는 `AI 생성에 실패했습니다.`입니다.

**선택지·요약 생성** (같은 점검의 실행 단계 뒤)

| 단계 | 대상 | 크레딧 | 실패 |
|---|---|---|---|
| AI 선택지 4개(각 ≤300자) | 선택지가 없는 열린 게시판(켜진 공개 작품, 마지막 시도가 없거나 10분 넘음). 작품 잠금 안에서 `serial_board.choices_tried_at` 기록 | `SERIAL_CHOICE_CREDIT_LIMIT`(기본 5), 키 `serial-choice:<게시판 id>:<시도 시각 ms>` | 게시판을 닫지 않고 10분 뒤 재시도(그동안 제안·실행은 됨). 저장 못 하면 해제 |
| 회차 요약 | 켜진 작품의 공개 회차 중 요약이 없거나 발행 버전이 바뀐 회차. 작품마다 오래된 회차부터, 작품을 돌아가며 점검당 최대 3개. AI `POST /internal/v1/serial/summaries`(제목·본문만) → `serial_episode_summary` | `SERIAL_SUMMARY_CREDIT_LIMIT`(기본 5), 키 `serial-summary:<회차 id>:<시도 시각 ms>` | 해제 후 다음 점검에 재시도 |

선택지 문맥은 독자 열람과 같은 읽기(공개 회차·독자 설정 위키 카드만)입니다. 선택지는 독자에게 먼저 공개되므로 소유자의 비공개 세계관 초안·공개 중단 회차는 읽지 않습니다. 시뮬레이션 상한은 `SERIAL_SIMULATION_CREDIT_LIMIT`(기본 5)입니다.

### 회차 원고 전처리

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| POST | `/api/v1/works/{id}/world-preprocessing` | 소유자 | 세계관 최초 구축 접수(202) |
| GET | `/api/v1/works/{id}/world-preprocessing` | 소유자 | 최근 작업·`build` 상세·최근 업데이트 `update` |

추출·정리는 AI가 하고 Content는 내부 콜백 `/internal/v1/ai/manuscript-build/{id}`로 결과를 검증·보존·적재합니다([계약](../../docs/design/manuscript-preprocessing-contract.md#실행-계약-2026-11-13-343), [업데이트 계약](../../docs/design/initial-build-storage-contract.md#발행-회차로-세계관-업데이트-2026-11-22-사용자-결정), DEC-50).

```mermaid
stateDiagram-v2
  [*] --> queued: POST 접수
  queued --> running: AI claim
  running --> loading: 결과 검증·보존
  loading --> completed: 적재 완료
  running --> failed
  loading --> failed: SOURCE_CHANGED 등
  failed --> queued: 운영 retry
```

**POST 접수**: `queued` 작업을 저장하고 저장 회차 전체의 고정 입력을 준비한 뒤 AI `POST /internal/v1/preprocessing/jobs`에 접수합니다.

| 응답 | 조건 |
|---|---|
| 404 | 소유자가 아니거나 없는 작품·세계관 |
| 422 | 저장 회차 0개, 중간의 미저장 회차, Fork 상속 회차(저장 버전 없는 끝의 다음 회차 초안은 빼고 셈) |
| 409 | 최근 최초 구축이 진행 중·완료, 이미 설정이 있는 세계관(입력을 못 준비하면 접수 행을 남기지 않음) |
| 503 | `app.manuscript-build.enabled` 꺼짐 |
| 502 | AI 접수 응답 없음(작업은 `queued`로 남음) |

- `GET`은 최근 작업과 `build`(제외 항목 수 `skippedItems`, 접수 요청 key `requestKey`)를 주고, 접수한 적이 없으면 404 `PREPROCESSING_NOT_STARTED`입니다. 최근 업데이트 작업은 `update`(`{ jobId, status, episodes, failureCode }` 또는 `null`)입니다.
- 추출 중 원고·세계관·연결이 바뀌면 `SOURCE_CHANGED`·`WORLD_CHANGED`·`WORLD_LINK_CHANGED`로 실패합니다.
- 기준 초안은 claim 때 고정합니다. 적재는 요청 카드를 기준 카드와 맞춥니다: 종류·이름이 같은 카드가 정확히 하나면 인물 기억만 더하고, 없으면 새 카드, 둘 이상이면 `semanticMetadata.manuscriptBuild.needsReview`가 붙은 새 카드입니다. 관계는 회차별로 더합니다.

**자동 접수**

| 계기 | 동작 |
|---|---|
| 원고 가져오기(`manuscript-imports`·`…/bulk`)가 회차를 하나 이상 저장 | 확인 없이 접수(consent=true, key `import:<UUID>`, 세계관은 연결된 것 또는 새 UUID). 결과는 응답 `worldBuild` `{ status: started\|rejected, jobId, code, message }`(거절 code·문구는 POST와 같음, 저장 회차 없으면 `null`). 거절돼도 저장은 되돌리지 않음 |
| 일괄 요청의 `startWorldBuild=false`(기본 true) | 접수하지 않고 `worldBuild` `null`. 화면은 여러 묶음 중 마지막만 true |
| 첫 발행(`publish`, 수동·예약) 커밋 후 `PreprocessingService.startUpdate` | 연결 세계관의 최초 구축이 완료됐고 끝나지 않은 작업이 없으면 아직 반영되지 않은 **발행본** 회차(Fork 상속 제외)로 `kind=update` 접수(key `publish:<episodeVersionId>`) |
| 같은 자리, 세계관이 연결되지 않은 소설(원작 세계관을 이어받는 Fork 제외) | 비공개 세계관 최초 구축 접수(결과 `INITIAL_STARTED`) |
| 같은 자리, 연결됐는데 마지막 최초 구축이 실패했거나 없음(가져오기로 시작했다 실패한 것 포함) | 같은 세계관에 다시 접수. 진행 중·완료는 접수하지 않고 적재 확인 필요는 `start`가 거절, `continueUpdate`는 하지 않음(DEC-53) |

발행 계기의 조건이 맞지 않거나 접수가 실패해도 발행은 성공하고 결과 코드만 로그에 남깁니다.

### 세계관 — 옛 작품 설정집

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| GET | `/api/v1/works/{id}/world` | 소유자 | 확정 설정·초안·변경 이력·`revision`·`sourceToken` |
| GET | `/api/v1/public/works/{id}/world` | 공개 | 공개 회차 기준 공개 설정 |
| PUT | `/api/v1/works/{id}/settings/{sid}/draft` | 소유자 | 설정 초안 저장(새 설정은 `sid=new`) |
| POST | `/api/v1/works/{id}/settings/{sid}/commit` · `/revert` | 소유자 | 초안 확정 · 버전 복원 |
| POST · GET | `/api/v1/works/{id}/world/checkpoints` | 소유자 | 체크포인트 저장 · 목록 |
| GET | `/api/v1/works/{id}/world/checkpoints/{checkpointId}` | 소유자 | 체크포인트 상세 |
| GET · POST | `/api/v1/works/{workId}/settings/{settingId}/attachments` | 소유자 | 설정 첨부 목록·올리기 |
| GET · PUT · PATCH · DELETE | `…/attachments/{attachmentId}` | 소유자 | 상세·교체·이름 변경·삭제 |
| GET | `…/attachments/{attachmentId}/content` | 소유자 | 첨부 바이트 |

[콘텐츠 사용자 흐름](../../docs/content-integration.md), [설정 첨부 계약](../core-service/README.md#설정-이미지일반-파일-87), [표지·원고 이미지 계약](../core-service/README.md#작품-표지원고-이미지-92)의 기존 URL을 유지합니다. 첨부 계약 문서는 호환 링크를 위해 Core 문서에 남아 있지만 실행 소유자는 Content입니다.

### 세계관 — WorldStudio

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| GET · POST | `/api/v1/world-studios` | 회원 | 내 세계관 요약 목록 · 생성(같은 id·입력 재시도는 같은 결과, 다른 입력 409) |
| GET | `/api/v1/world-studios/{id}` | 소유자 | 현재 초안(카드·관계·공개 설정, `?episode=N`) |
| DELETE | `/api/v1/world-studios/{id}` | 소유자 | 소프트 삭제(204) |
| PUT | `/api/v1/world-studios/{id}/draft` | 소유자 | 초안 저장(`expectedDraftRevision`, 선택 `episode`·`relationshipEpisodes`) |
| GET | `/api/v1/world-studios/{id}/cards/{cardId}` | 소유자 | 카드 하나(UUID 아님·없음·지운 카드 404) |
| GET | `/api/v1/world-studios/{id}/cards/{cardId}/relationships` | 소유자 | 그 시점 활성 관계 중 이 카드가 끝점인 것 |
| POST | `/api/v1/world-studios/{id}/relationships/query` | 소유자 | 양 끝이 모두 `cardIds`인 그 시점 활성 관계(읽기 전용) |
| POST | `/api/v1/world-studios/{id}/relationship-state/reset` | 소유자 | 미완료 관계 상태 정리 |
| POST · GET | `/api/v1/world-studios/{id}/revisions` | 소유자 | 확정 버전 남기기 · 목록(최신순) |
| GET | `/api/v1/world-studios/{id}/revisions/{revisionId}` | 소유자 | 확정 버전 하나 |
| POST | `/api/v1/world-studios/{id}/revisions/{revisionId}/restore` | 소유자 | 확정 버전으로 카드 되돌리기 |
| PUT | `/api/v1/world-studios/{id}/publication` | 소유자 | 공개 범위·장르 |
| GET · PUT · DELETE | `/api/v1/world-studios/{id}/cover` | 소유자 | 표지 읽기·업로드·삭제 |
| POST | `/api/v1/world-studios/{id}/card-images` | 소유자 | 카드 대표 이미지 올리기(201 `{ imageId, contentType }`) |
| GET | `/api/v1/world-studios/{id}/card-images/{imageId}` | 소유자 | 카드 이미지 읽기(`no-store`) |
| GET · POST | `/api/v1/world-studios/{worldId}/cards/{cardId}/attachments` | 소유자 | 카드 첨부 목록·올리기 |
| GET · PUT · PATCH · DELETE | `…/cards/{cardId}/attachments/{attachmentId}` | 소유자 | 상세·교체·이름 변경·삭제 |
| GET | `…/cards/{cardId}/attachments/{attachmentId}/content` | 소유자 | 첨부 바이트 |
| POST · GET | `/api/v1/world-studios/{worldId}/analyses` | 소유자 | 초기 분석 실행(같은 key는 저장 결과) · 목록 |
| GET | `/api/v1/world-studios/{worldId}/analyses/{analysisId}` | 소유자 | 분석 하나(`executionStatus`, `freshness`) |
| GET | `…/analyses/{analysisId}/candidates` | 소유자 | 설정 후보 목록 |
| POST | `…/analyses/{analysisId}/candidates/{candidateId}/decisions` | 소유자 | 후보 결정 `approve\|edit\|hold\|reject`(초안 반영 안 함) |
| POST | `…/analyses/{analysisId}/applications` | 소유자 | 승인 후보를 초안에 추가 |
| GET | `…/analyses/{analysisId}/applications/{applicationId}` | 소유자 | 반영 기록 |
| POST | `/api/v1/world-studios/{worldId}/reviews` | 소유자 | 설정집 AI 검토(`consent` 필요, `no-store`) |
| GET | `/api/v1/world-studios/{worldId}/reviews/latest` | 소유자 | 마지막 검토(없으면 404 `WORLD_REVIEW_NOT_FOUND`) |
| POST | `/api/v1/world-studios/{worldId}/cards/{cardId}/doc-suggestions` | 소유자 | 인물 카드 IDENTITY·SOUL 채우기 제안(저장 안 함) |
| GET | `/api/v1/public/world-studios` | 공개 | 공개 세계관 목록 `genre,q,page,size` |
| GET | `/api/v1/public/world-studios/cards` | 공개 | 공개 카드 검색 `q,page,size` |
| GET | `/api/v1/public/world-studios/{id}` | 공개 | 공개 세계관 상세 |
| GET | `/api/v1/public/world-studios/{id}/relationships` | 공개 | 공개 상세의 관계 |
| GET | `/api/v1/public/world-studios/{id}/cover` | 공개 | 공개 표지(`no-store`) |
| GET | `/api/v1/public/world-studios/{id}/card-images/{imageId}` | 공개 | 공개 카드 이미지 |
| GET | `/api/v1/public/card-categories` | 공개 | 카드 카테고리(숨김 포함 전체) |

검토·인물 문서 채우기는 [검토 계약](../../docs/design/world-review-contract.md)을 따릅니다.

**표지와 카드 대표 이미지** ([공개 세계관 계약](../../docs/design/public-world-contract.md))

| 항목 | 표지 | 카드 대표 이미지 |
|---|---|---|
| 업로드 | 소유자만(AI 생성은 준비 중), multipart `file` | 소유자만, multipart `file` |
| 형식 | PNG·JPEG·WebP 5MB 이하, 형식은 실제 바이트로 판단 | 같음 |
| DB | WorldStudio V7 `cover_object_key`·`cover_content_type` | WorldStudio V8 `setting_card_image`(키·형식) |
| 객체 키 | `world-covers/` | `world-card-images/<id>` |
| 공개 읽기 | 상세와 같은 기준인 공개·확정 버전일 때만 | 확정 버전의 공개·활성 카드가 가리킬 때, 또는 독자 위키(`world-cards?upto=N`)에 나오는 카드가 가리킬 때 |
| 응답 표시 | 내·공개 목록·상세 `hasCover` | 공개 상세·독자 위키 카드 `imageId`(없으면 null) |

- 바이트는 설정 첨부·작품 표지와 같은 객체 저장소(`AttachmentStorageClient`)에 두고 DB에는 키와 형식만 둡니다. 응답 헤더는 `no-store`입니다.
- 카드 이미지는 바뀌거나 지워지지 않습니다. 교체는 새 이미지를 올리고 카드가 새 ID를 가리키는 것이라 옛 확정 버전도 그대로 보입니다.
- 회원이 모든 세계관에 올린 카드 이미지는 500개까지이고 넘으면 409 `WORLD_CARD_IMAGE_LIMIT`입니다(NV-12).
- 카드가 쓰는 이미지는 DB 칼럼 없이 카드 `semanticMetadata`의 최상위 `imageId`(UUID)입니다. 초안 저장이 같은 세계관의 이미지인지 검사하고, 형식 오류·없는 ID·다른 세계관 ID는 422 `WORLD_INPUT_INVALID`(이전 초안 유지)입니다.
- 소유자 카드 이미지 읽기에서 없는 ID·다른 세계관 ID·남의 세계관은 404입니다. 공개 경로는 조건 밖이면 404, 독자 위키 경로 `upto` 값 오류는 422입니다.
- AI 입력(검토·채팅·시뮬레이션)에는 이미지를 넣지 않습니다.

**카드 첨부** ([계약](../core-service/README.md#세계관-카드-첨부-735)): 설정 첨부와 같은 형식·한도·오류로 참고 파일·설정 이미지를 다룹니다(`AttachmentService` 재사용). 세계관 소유자(운영자는 열람만)의 지우지 않은 카드가 아니면 404이고, 공개 세계관·독자 위키·Fork·가져오기에는 싣지 않습니다. 옛 작품 설정 첨부는 그대로입니다.

**세계관 공개와 장르** (DEC-45·DEC-46·DEC-56)

- `PUT …/publication`은 공개 범위·장르(Content 장르 코드 `genre-NN`)를 WorldStudio V6 `visibility`·`genre`·`published_at`에 저장합니다. 확정 버전이 없으면 설정만 되고 `listed=false`입니다.
- 공개 세계관은 읽기 전용이며 참조 이용·Fork는 없습니다. 설정 가져오기는 화면이 공개 API로 읽은 카드를 내 초안에 복사해 기존 초안 저장으로 반영합니다(서버 전용 API 없음).
- 장르는 Content `genre` 표 하나로 합칩니다(`GenreService`·`PublicGenreController`·`InternalGenreController`, `active`·`position`·`featured`·`emoji`, `name` UNIQUE, 코드 `genre-NN`은 서버가 다음 번호로 만들고 삭제 없음). [계약](../../docs/design/genre-management-contract.md)
- 새로 고를 수 있는 장르는 활성 장르뿐입니다(작품 등록·수정, 장르 추천 AI의 `allowedGenres`, 세계관 `PUT …/publication`). 이미 붙은 숨긴 장르는 바꾸지 않으면 통과합니다.
- WorldStudio V14가 CHECK를 지우고 옛 영문 코드를 바꿨습니다: fantasy→genre-01, wuxia→genre-03, romance→genre-06, modern→genre-10, sf→genre-14, mystery→genre-18, classic→genre-28. 공개 목록 `?genre=`는 `genre-NN`만 받고 옛 영문 코드는 422입니다.
- 한계: 이름을 바꿔도 검색 색인은 다음 색인 작업까지 옛 이름, 두 운영자가 동시에 장르를 추가하면 코드 번호 충돌 가능, 숨긴 장르가 붙은 세계관의 공개 응답은 코드만 내려가 이름을 찾을 수 없음.
- 카드 카테고리는 WorldStudio V18 `card_category`(기본 8종 시드, 카드 `card_type` CHECK 제거, 존재·활성은 서비스가 확인)입니다. AI로 보낼 때 기본 8종이 아닌 코드는 `other`로 바꿉니다. [운영 콘텐츠 관리 계약](../../docs/design/content-operator-management-contract.md)

**설정 카드 공개 기준** (DEC-53, DEC-46 ③ 대체)

카드 기본은 작가 전용(`visibility=private`이고 `revealFromEpisode` 없음)입니다. 비작가가 읽는 모든 출구는 `shownCardEpisode` 한 함수로 거릅니다.

- **출구**: 독자 설정 위키, 공개 세계관 상세와 카드 페이지, 목록의 `cardCount`·`relationshipCount`, 카드 이미지 두 경로, 가져오기(공개 상세 경유), Fork 이어받기 REST, MCP, `QaScopeService`.
- **유효 공개 회차**: `semanticMetadata.revealFromEpisode`가 있으면 그 값(값이 있으나 읽을 수 없으면 작가 전용), 없고 `visibility=public`이면 1(읽을 때 계산, 저장 값은 다시 쓰지 않음), 그 밖은 작가 전용.
- 삭제되지 않았고 유효 공개 회차가 기준 회차 이하인 카드만 보입니다. 목록 쿼리 `WorldRevisionCardRepository.cardVersionsOf`가 카드 버전을 주면 서비스가 같은 함수로 셉니다.
- 연결된 소설이 없는 세계관은 `shownCardEpisode`를 `linked=false`로 불러(`PublicWorldService`의 기준이 연결 여부를 실음) 공개 설정을 읽지 않고 삭제되지 않은 카드를 모두 보이며 관계도 최신(`graph.read(세계관, null)`)으로 읽습니다. 저장 값은 지우지 않으며 독자 위키·Fork 이어받기는 늘 연결된 소설 기준입니다.
- 보일 카드가 없는 공개 세계관도 목록·상세에는 나옵니다(카드 0개). 소유자 API는 카드의 `visibility`와 `semanticMetadata`를 그대로 돌려줍니다(화면은 `revealFromEpisode`를 편집하고 값이 있으면 `public`, 없으면 `private`로 보냄).

| 출구 | 기준 회차 |
|---|---|
| 독자 설정 위키 | 연결된 공개 소설의 발행된 마지막 회차(요청 `upto`는 그 안) |
| 공개 세계관(상세·목록·이미지) | 연결 소설이 공개 작품이면 그 발행된 마지막 회차, 공개 작품이 아니면 0, 연결 없으면 회차 기준 없음 |
| Fork 이어받기 | Fork 기준 회차와 요청 `upto` 중 작은 값 |

- 관계는 보이는 카드끼리의 기준 회차 시점(`graph.read(세계관, 기준 회차)`)입니다.
- 공개 목록의 세계관별 기준 회차는 페이지 전체에 연결 작품 조회(`findAllByWorldStudioIdIn`) 한 번(응답 직전 연결 확인에 한 번 더)과 `WorkRepository.lastPublishedOfPublicWorks`(본문 안 읽음) 한 번으로 셉니다.
- 공개 읽기(상세·카드 이미지·목록·카드 검색·색인)는 응답 직전 세계관별 현재 확정 버전 id와 연결 여부를 다시 읽어 바뀌었으면 처음부터 다시 읽고(`stable`, 최대 3번) 끝내 안정되지 않으면 409입니다.
- 설정 링크(링크 대상이 `card:<uuid>`인 마크다운 링크, DEC-53)는 `PublicWorldService.hideCardLinks`가 응답에 실리는 보이는 카드가 아닌 대상만 글자로 바꾸고, 링크 아닌 모양(`<card:id>`·제목 붙은 링크 등)에 남은 `card:<uuid>`도 지웁니다. 숨은 카드 id는 응답 어디에도 남지 않습니다(상세·독자 위키·Fork 이어받기, REST·MCP 공통).
- AI 요청(세계관 검토·초기 분석 입력의 카드 본문 출처·원고 Q&A 관계 근거)에는 `stripCardLinks`로 모든 링크를 글자로 벗겨 보냅니다. 초기 분석의 출처 해시·근거 구간은 벗긴 글 기준입니다.

**공개 세계관·카드 검색** ([계약](../../docs/design/work-search-ranking-contract.md), `PublicWorldController`·`PublicWorldService`, 색인 `ai.storyfork.content.search`)

- `GET /api/v1/public/world-studios?q=`: 확정 버전의 이름·설명과 작가 Core 닉네임에 (앞뒤 공백 자르고 대소문자 무시) 들어 있는 공개 세계관을 최근 공개순으로 거른 뒤 페이지를 자릅니다. `total`도 거른 수이고 `q` 생략·공백은 기존 목록, `genre`와 함께 쓸 수 있습니다. `size`는 1~100(기본 24)입니다.
- `GET /api/v1/public/world-studios/cards?q=&page=&size=`: 기준 회차로 보이는 카드의 제목·별칭·태그(본문 제외)에서 찾아 `{items:[{worldId, worldName, cardId, title, cardType, aliases, tags, imageId}], page, size, total}`를 세계관 최근 공개순 → 카드 제목순으로 줍니다. `q` 없음·공백·값 오류 422, 작가 닉네임을 쓰지 않아 Core를 부르지 않습니다. 리터럴 `/cards`가 `/{id}`보다 먼저 매칭됩니다.
- 색인 꺼짐(기본): 공개 세계관 전체를 읽어 메모리에서 거릅니다.
- `SEARCH_INDEX_ENABLED=true`: 작품·세계관·카드 검색어 일치를 Elasticsearch(원고 색인과 같은 서버, 색인 `storyfork-search-v1`, 내장 `wildcard` 필드, 플러그인 없음)가 **후보 ID만** 찾습니다(상한 500). 공개 여부·일치·정렬·페이지·작가명은 DB가 정하므로 색인이 늦어도 비공개·미공개 카드는 나오지 않습니다.
- 주기 작업(`SEARCH_INDEX_INTERVAL_MS`, advisory lock)이 공개 대상(공개 작품, 목록 기준 공개 세계관, 기준 회차로 보이는 카드)과 색인을 맞춥니다(추가·갱신·삭제). 켜져 있는데 색인 호출이 실패하면 DB로 대신하지 않고 503입니다.

**확정 버전으로 카드 되돌리기** ([계약](../../docs/design/worldstudio-independent-schema.md#확정-버전으로-카드-되돌리기와-세계관-삭제-2026-11-17))

- 본문 `expectedDraftRevision`, 응답은 되돌린 초안입니다. 초안의 **카드만** 그 확정 버전 카드로 되돌리고 그 버전에 없던 활성 카드는 `removed`입니다.
- 이름·설명·공개 설정과 관계(Neo4j)는 그대로이고 새 확정 버전도 만들지 않습니다(작가가 `확정 버전 남기기`로 직접 남김).
- 사라질 카드가 현재 관계의 끝점이면 409 `WORLD_RESTORE_BLOCKED`, 낡은 초안 revision 409 `WORLD_CONFLICT`, 없는 버전·남의 세계관 404.
- MCP에는 되돌리기 도구가 없습니다(화면 전용).

**세계관 삭제** ([계약](../../docs/design/public-world-contract.md#세계관-삭제-2026-11-17-사용자-결정)): WorldStudio V9 `world.deleted_at` 소프트 삭제로 행·버전·이미지·관계를 남기고 소유자·공개 조회 모두에서 없는 것으로 다룹니다. 연결된 소설(`work.world_studio_id`)이 있으면 409 `WORLD_LINKED`, 남의·이미 삭제한 세계관 404입니다.

**회차별 관계** ([계약](../../docs/design/worldstudio-independent-schema.md#회차별-관계--dec-51), DEC-51, `Neo4jRelationshipRepository`·`RelationshipEpisodes`)

- Neo4j에 `(:StudioCard)-[:RELATED {relationId, worldId, fromEpisode, ended, payload}]->(:StudioCard)`로 관계가 바뀐 회차마다 연결을 쌓습니다.
- 소유자 `GET …/{id}?episode=N`과 `PUT …/draft` 본문 `episode`(선택, 1 이상 정수, 값 오류 422 `WORLD_INPUT_INVALID`, 생략하면 최신), MCP `world_studio_read`·`world_studio_edit_draft`가 그 회차 시점 관계를 읽고 씁니다.
- 저장은 그 시점 값과 비교해 바뀐 관계만 `fromEpisode=N`으로 쓰고 빠진 관계는 종료 연결을 씁니다. 양 끝 카드가 모두 있는 관계만 저장합니다(미완성 관계 422).
- 카드 삭제는 `episode`를 생략한 최신 편집에서만 합니다(지정하면 422). 삭제하는 카드에 이어진 관계를 남기면 422이므로 함께 빼야 합니다.
- 관계별 회차(DEC-54): 선택 필드 `relationshipEpisodes`(관계 id → 회차)로 관계마다 다른 회차에 기록합니다. 요청 `episode`는 회차 없는 관계·삭제의 회차입니다. 모르는 id·삭제 관계·1 미만·정수 아닌 값은 422이고, 회차를 준 관계는 양 끝이 활성 카드여야 합니다.
- 소유자 응답은 `relationshipEpisodes`(관계 id → 그 시점 관계의 시작 회차)를, 공개 세계관·독자 위키의 관계는 `history`(기준 회차까지의 변화 `{episode,label,body}`, 바뀐 적 없으면 빈 목록, 기준 회차 뒤와 끝점이 달랐던 옛 연결 제외)를 더합니다.
- 세계관 노드 `count`는 RELATED 연결 수라 옛 `StudioRelationship` 데이터가 남은 세계관은 조회가 409입니다. 기존 데이터는 옮기지 않으므로(개발 단계) 그런 DB는 지우고 다시 적재합니다.

「동일 인물」(DEC-53) 규칙:

- `category: identity`(다른 이름 인물 카드 → 본체 인물 카드, `direction: directed`)로 인물 카드끼리만 잇습니다.
- 새로 쓰거나 바꾸거나 끝내는 저장은 `episode`가 있어야 합니다(생략 422 `WORLD_INPUT_INVALID`, 기본 회차 대입 안 함).
- 한 다른 이름 카드의 본체는 하나이고 본체가 다시 다른 이름일 수 없습니다(사슬·순환 금지). 검사는 저장 결과의 최신 회차 시점 identity 전체로 합니다(`Neo4jRelationshipRepository.readAfter`, 쓰지 않고 계산).
- 인물 카드를 다른 유형으로 바꾸는 저장도 같은 읽기로 그 시점 identity 끝점이 모두 인물인지 봅니다(저장 회차보다 뒤 회차 identity도 막음, 유형을 안 바꾸는 저장은 읽지 않음).
- identity가 이어진 설정은 관계를 먼저 끝내 저장한 뒤 지웁니다(삭제는 회차 지정 불가, identity 종료는 회차 필요라 한 요청에 담지 못함).

**미완료 정리** `POST …/relationship-state/reset`(본문 없음)

- 마지막으로 완료된 관계 버전으로 되돌리고 완료로 표시하며 응답은 `GET /{id}`와 같은 초안입니다. 이미 완료면 그대로 돌려줍니다.
- 생성 중단(`graph_version=-1`)은 빈 관계로 완료합니다. Neo4j에 아직 반영되지 않았으면 연결은 유지한 채 버전만 올리고, 이미 반영됐으면 409 `RELATIONSHIP_ALREADY_APPLIED`입니다. 남의 세계관 404.

**초안 `semanticMetadata`**: 카드·관계의 허용 키와 형식을 검사하고(어기면 422 `WORLD_INPUT_INVALID`, detail에 카드/관계 id와 키 이름) 요청을 그대로 저장합니다([계약](../../docs/design/worldstudio-independent-schema.md#초안-semanticmetadata-계약-541)). 이미 저장된 잘못된 공개 회차는 읽을 때 작가 전용으로 닫습니다.

### 세계관-소설 연결·독자 설정 위키·Fork 이어받기

| 메서드 | 경로 | 인증 | 설명 |
|---|---|---|---|
| PUT | `/api/v1/works/{id}/world-studio` | 소유자 | 연결 `{ "worldId": uuid \| null }`(null은 해제) → 200 `{ "workId", "worldId" }` |
| GET | `/api/v1/public/works/{id}/world-cards` | 공개 | 독자 설정 위키 `?upto=N` |
| GET | `/api/v1/public/works/{id}/world-cards/{cardId}/relationships` | 공개 | 위키 카드 하나의 관계 |
| GET | `/api/v1/public/works/{id}/world-card-images/{imageId}` | 공개 | 위키 카드 이미지 `?upto=N` |
| GET | `/api/v1/works/{id}/inherited-world` | 소유자 | Fork가 이어받는 원작 세계관 `?upto=N`(읽기 전용) |
| POST | `/api/v1/works/{id}/inherited-world/detach` | 소유자 | Fork 세계관 독립(201) |

`WorkWorldController`·`WorkWorldService`, `work/V37`(DEC-46). 기존 `/api/v1/works/`·`/api/v1/public/works/` 라우팅·보안을 그대로 씁니다.

**1:1 연결**

- 작품과 세계관이 모두 요청자 소유일 때만 연결하고(아니면 404) 이미 다른 작품에 연결된 세계관이면 409 `WORLD_ALREADY_LINKED`입니다. 판정은 `work.world_studio_id` UNIQUE 제약이 합니다.
- 연결·해제는 작품 `revision`을 올리지 않고, 작품을 소프트 삭제하면 연결도 해제합니다.
- 소유자 작품 응답은 `worldStudioId`, 소유자 세계관 응답(`GET /api/v1/world-studios`·`/{id}`, `PUT /{id}/draft`, `POST`)은 `linkedWorkId`로 서로를 알립니다.
- Fork 생성은 이 연결이 있는 원작만 됩니다. 연결이 없으면 허용 검사(403) 다음에 409 `FORK_WORLD_REQUIRED`입니다.

**독자 설정 위키** `GET …/world-cards?upto=N`

- 공개 작품에 연결된 세계관의 **확정 버전** 카드 중 유효 공개 회차가 `min(N, 발행된 마지막 회차)` 이하인 것과 그 카드끼리의 그 시점 관계만 줍니다(아직 공개되지 않은 회차의 관계는 숨김).
- `upto` 생략은 마지막 발행 회차, 값 오류 422, 없는·삭제된 작품 404. 공개가 아니거나 연결·확정 버전이 없으면 빈 목록 200. 관계 저장소가 불확실하면 `relationshipStatus: "unavailable"`.
- 세계관 공개(목록 등재)와 별개입니다.

**Fork 이어받기** `GET …/inherited-world?upto=N` (MCP `work_inherited_world`)

- 자기 연결이 없고 `following`인 Fork에 한해 원작 세계관 확정 버전에서 독자 위키와 같은 카드 집합(유효 공개 회차가 `min(N, Fork 기준 회차)` 이하, 비공개 카드도 공개 회차가 있으면 포함)과 그 시점 관계만 줍니다.
- 인물 문서·관계 본문은 빼고, 이어받는 것이 없으면 `worldId: null` 200, 남의 작품 404, `upto` 값 오류 422, 관계 저장소 불확실 시 `relationshipStatus: "unavailable"`.
- 시뮬레이션·원고 검수의 인물 검증과 화면 후보가 같은 집합을 씁니다.

**Fork 세계관 독립** `POST …/inherited-world/detach` (DEC-37, `WorkWorldService.detachInheritedWorld`, MCP 도구 없음)

이어받던 원작 카드·관계(이어받기와 같은 집합, 상한은 Fork 기준 회차)를 새 UUID로 요청자 소유 새 세계관(이름 `{Fork 작품 제목} 세계관`, 비공개)에 복사합니다. 한 번 저장해 저장 버전 1이고 확정 버전은 만들지 않습니다(작가가 남김). 이후 `work.world_studio_id`에 연결하고 `fork_world_reference`를 `independent`(+`detached_at`)로 바꿉니다.

```mermaid
sequenceDiagram
  participant U as Fork 소유자
  participant W as WorkWorldService
  participant P as PublicWorldService
  participant S as WorldStudio
  U->>W: POST detach
  W->>W: ① Content 트랜잭션: 소유·조건 확인
  W->>P: ② inheritedSource(출처·관계 시작 회차)
  W->>S: ③ 세계관 생성·초안 1회 저장(트랜잭션 밖)
  W->>W: ④ 작품·fork_world_reference 잠금, 재확인, 연결
  alt ③ 이후 실패
    W->>S: 만든 세계관 소프트 삭제
  end
  W-->>U: 201 { workId, worldId }
```

| 응답 | 조건 |
|---|---|
| 201 | `{ "workId", "worldId" }` |
| 404 | 남의·없는 작품 |
| 409 `FORK_WORLD_NOT_INHERITED` | Fork 아님, 자기 세계관 있음, 이미 독립, 이어받을 세계관·카드 없음 |
| 503 | 관계 저장소가 시점 상태를 보증하지 못함 |

실패하면 어느 쪽도 세계관을 남기지 않습니다. ④는 `ForkWorldReferenceRepository.lockById`(PESSIMISTIC_WRITE)로 잠그고, 동시에 두 번 눌러 ④ 재확인이 실패한 경우도 만든 세계관을 지우고 알립니다.

- 카드는 새 id로 옮기고 `semanticMetadata`는 `revealFromEpisode`(유효 공개 회차)와 `importedFrom`(원작 세계관 id·이름·작가 닉네임·확정 버전 번호·원래 카드 id)만 둡니다. 본문의 `card:<id>` 링크는 새 id로 다시 잇습니다.
- 관계는 새 id·새 끝점으로 유형·이름·방향·극성만 옮기고 원작에서 보이기 시작한 회차(`relationshipEpisodes`)를 씁니다. 인물 문서·관계 본문·이미지는 복사하지 않습니다.
- 원작에 세계관이 없는 옛 설정집 방식 Fork(추종 중·자기 세계관 없음)는 `WorldService.followingSettings`(원작 작가가 공개한 설정과 독자가 기준 회차에 보는 wiki 상세)를 `legacyWorldCopy`로 카드에 복사합니다(매핑표는 계약). 복사할 설정이 없으면 409이고, 원작에 세계관이 있으면 그 이어받기가 우선합니다.
- 생성 중 WorldStudio 실패(`WorldStudioFailure` 409/503·`WorldConflict` 409·`WorldNotFound` 404·입력 오류 422·DB 503)는 `WorldStudioExceptionHandler`와 같은 상태·code·detail의 `ContentFailure`로 옮겨 `{ detail, code }`로 돌려줍니다. `WorkWorldController`는 그 처리기 대상이 아니라 연결·위키·이어받기 응답은 그대로입니다.

### AI 호출의 회원·Fork 정보 (DEC-55)

- 회원이 시작하는 AI 호출(제안·새 원고·부분 수정 `/internal/v1/proposals`·`writing/drafts`·`writing/patches`, 장르·키워드 추천, 초기 세계관·설정집 검토)은 요청의 `Authorization`(Core가 확인한 회원 Bearer)을 `X-User-Authorization`으로 그대로 전달합니다.
- `UserBearerInterceptor`를 `buildRestClient(forwardUser = true)`로 이 AI 클라이언트에만 답니다. 집필 AI 오케스트레이션은 컨트롤러가 넘긴 Bearer를 씁니다.
- 요청이 없는 스레드(스케줄러), Authorization이 없는 호출, 색인용 임베딩 호출은 싣지 않습니다.
- 집필 AI 오케스트레이션 `target`에는 Fork일 때만 `"fork": true`를 싣습니다(아니면 키 없음). AI `WritingTarget`이 모르는 필드를 거절하므로 AI가 `fork`를 먼저 받아야 하고, 헤더 원문은 추적·로그에 남기지 않고 회원 UUID만 남겨야 합니다.

## 내부 API

회원 Bearer·CSRF 없이 서비스 토큰만 확인하며 공개 proxy에 등록하지 않습니다.

### 운영 서비스용 (`X-Operations-Service-Token`)

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/internal/v1/works` | 작품 전체 목록 |
| GET | `/internal/v1/works/{workId}` | `{ workId, ownerId, title, restricted }`(없으면 404) |
| PUT · DELETE | `/internal/v1/works/{workId}/restriction` | 작품 제한·해제(같은 본문, `restricted`) |
| GET | `/internal/v1/works/{workId}/episodes` | 회차 목록 |
| PUT · DELETE | `/internal/v1/works/{workId}/episodes/{number}/restriction` | 회차 제한·해제 |
| GET | `/internal/v1/works/{id}/leak-references` | 정보 누설 표본 검사 기준 |
| GET | `/internal/v1/works/{id}/fork-integrity` | Fork 정합성 점검(읽기 전용) |
| GET | `/internal/v1/comments` | 댓글 전체 목록 |
| PUT · DELETE | `/internal/v1/comments/{commentId}/hidden` | 댓글 숨김·복구 |
| GET | `/internal/v1/feedback-reports` | 제보 열람 목록 `status,page,size` |
| GET | `/internal/v1/operations/stats` | 대시보드 수치 `from,to` |
| GET | `/internal/v1/operations/funnel` | 개요 퍼널 |
| GET · POST | `/internal/v1/genres` | 장르 전체·추가 |
| PATCH | `/internal/v1/genres/{code}` | 장르 수정 |
| PUT | `/internal/v1/genres/order` | 장르 순서 |
| GET | `/internal/v1/world-studios` | 세계관 목록 |
| PUT · DELETE | `/internal/v1/world-studios/{worldId}/restriction` | 공개 세계관 제한·해제 |
| GET · POST | `/internal/v1/card-categories` | 카드 카테고리 전체·추가 |
| PATCH | `/internal/v1/card-categories/{code}` | 카테고리 수정 |
| PUT | `/internal/v1/card-categories/order` | 카테고리 순서 |
| GET | `/internal/v1/preprocessing-jobs` | 전처리 작업 목록 |
| POST | `/internal/v1/preprocessing-jobs/{id}/retry` | 실패 작업 재실행(202) |

관련 계약: [운영 회원·신고](../../docs/design/operations-member-report-contract.md#content-내부-api-운영-전용) · [운영 작품](../../docs/design/operations-work-contract.md#content-내부-api-서비스-토큰) · [운영 댓글](../../docs/design/operations-comment-contract.md#content-내부-api-서비스-토큰) · [대시보드·LLMOps](../../docs/design/operations-llmops-contract.md) · [퍼널·크레딧](../../docs/design/operations-funnel-credit-contract.md) · [운영 콘텐츠 관리](../../docs/design/content-operator-management-contract.md) · [Fork 정합성](../../docs/design/fork-integrity-contract.md)

**작품·회차·세계관 제한**

- `GET /internal/v1/works` → `{ items: [{ workId, ownerId, title, authorName, originKind, creationType, rightsConfirmed, visibility, restricted }] }`. 공개·비공개·제한 작품 전체를 `title, id` 오름차순으로 쿼리 한 번에 읽습니다(페이지네이션 없음). `rightsConfirmed`는 권리 진술 행 존재, `visibility`는 최신 발행 이력(없으면 `private`)이며 `restricted`와 독립입니다.
- 회차 제한(`episode/V46`)은 독자 열람·조회수·댓글만 404이고 작가 집필은 유지합니다. 상속 회차는 원작 회차를 따르고 직접 제한하면 409 `EPISODE_INHERITED`, 제한 회차 기준 새 Fork는 409 `EPISODE_RESTRICTED`입니다.
- 세계관 제한(WorldStudio `V17`)은 공개 세계관 경로(목록·상세·카드 검색·이미지·가져오기)만 404이고 소유자·독자 위키·Fork 이어받기는 그대로입니다.

**댓글**

- `GET /internal/v1/comments` → `{ items: [{ commentId, workId, workTitle, episodeNumber, authorId, authorName, body, likeCount, hidden, createdAt }] }`. 삭제되지 않은 작품의 삭제되지 않은 댓글 전체(비공개·제한 작품과 숨긴 댓글도 원문 그대로)를 `createdAt` 내림차순·`id` 오름차순으로 읽습니다(페이지네이션 없음).
- 댓글·작품 제목 쿼리 한 번, 공감 수 group by 한 번, 작성자명 Core 닉네임 한 번입니다.
- 숨김·복구(`OperationsComment` 본문, `hidden`)는 멱등이고 없는·삭제된 댓글과 삭제된 작품의 댓글은 404입니다. 숨겨도 원문과 `updated_at`은 그대로입니다.

**제보 열람** `GET /internal/v1/feedback-reports` ([계약](../../docs/design/feedback-report-suggestion-contract.md#운영자-열람-750-사용자-결정-2026-11-24), `InternalFeedbackReportService`)

- → `{ items: [{ id, workId, workTitle, episodeNumber, kind, body, quote, visibility, status, reporterName, withdrawn, createdAt }], page, size, totalElements, totalPages }`. 읽기 전용(상세·쓰기 없음)입니다.
- 작품을 가리지 않는 모든 제보(비공개·철회 포함, 원문 그대로)를 `createdAt` 내림차순·`id` 오름차순으로 줍니다. 삭제된 작품의 제보는 `pendingFeedbackReports`·작가 피드백함과 같은 기준으로 뺍니다.
- `status`는 `unchecked`·`checked`·`answered`·`resolved`·`closed`(생략하면 전체, `held`·`pending`은 수정 제안 상태라 422). `page` 0부터, `size` 1~100(기본 20), 틀린 값 422.
- 제보·작품 제목 쿼리 한 번(+count), 제보자명은 쪽의 제보자 ID를 모아 Core 닉네임 한 번(없으면 `탈퇴한 회원`, Core 실패 503·504·502)입니다.

**운영 수치** (DEC-55·DEC-57)

`GET /internal/v1/operations/stats?from&to` → `{ pendingFeedbackReports, pendingEditSuggestions, proposalDecisions: { adopted, total }, editSuggestions: { approved, decided } }`

- 값마다 count 쿼리 하나입니다. `from`·`to`는 ISO-8601(양 끝 포함), 생략하면 최근 7일(`to`만 생략하면 지금, `from`만 생략하면 `to`의 7일 전). 형식 오류와 `from > to`는 422입니다.

| 값 | 정의 |
|---|---|
| `pendingFeedbackReports` | 기간 무관 전체 `unchecked` 제보(삭제 작품 제외) |
| `pendingEditSuggestions` | 기간 무관 전체 `pending` 수정 제안(삭제 작품 제외, `checked`·`held`는 작가가 이미 손대 안 셈) |
| `editSuggestions.approved` · `decided` | 판단 시각이 기간 안인 `approved` · `approved`+`rejected`(보류 제외). 이력이라 삭제 작품 포함 |
| `proposalDecisions.total` | `ai_proposal.created_at`이 기간 안인 생성된 AI 제안 수 |
| `proposalDecisions.adopted` | 그중 `proposal_decision.decision = 'accept'`가 있는 제안 수(`adopted <= total`, 결정 시각 무관, 여러 결정도 한 번) |

거절·무시는 기록되지 않아 분모는 생성 수이고 생성에 실패한 요청은 제안 행이 없어 세지 않습니다. 한계: 기간 끝에 가까운 제안은 아직 채택 전일 수 있어 채택률이 낮게 보입니다.

`GET /internal/v1/operations/funnel` → `{ readers: { viewed, readAny, readNext }, reactions: { publishedEpisodes, likes, interests, comments }, forks: { readers, readerForked, baseEpisodes: [{ bucket, count }] }, writers: { forks, saved, published, medianHoursToPublish }, proposals: { adopted, total }, feedback: { approved, decided } }`

- 파라미터 없이 전체 기간의 수만 세고(비율·오차는 화면이 계산) 값마다 count·집계 쿼리 하나입니다. 칸별 테이블·조건은 [계약](../../docs/design/operations-funnel-credit-contract.md) 1번 절 '세는 곳' 표입니다.
- 회원 수는 서로 다른 회원 ID이고 삭제된 작품·Fork는 뺍니다(독자 조회·독서 칸은 행동 기록이라 작품 삭제를 거르지 않음).
- `reactions.publishedEpisodes`는 각 작품이 직접 발행한 현재 발행 회차만 셉니다(Fork 상속은 Fork 수만큼 되풀이되지 않도록 제외).
- `baseEpisodes`는 `1`·`2`·`3`·`4-5`·`6-10`·`11+` 여섯 구간을 이 순서로 싣고 없는 구간은 `count: 0`입니다.
- `proposals`·`feedback`은 stats와 같은 정의(`OperationsStatsService`)를 전체 기간으로 씁니다. `medianHoursToPublish`는 Fork 생성부터 첫 직접 발행까지의 중앙값(시간, 소수 1자리), 발행한 Fork가 없으면 `null`입니다.
- 한계: 중앙값은 발행한 Fork마다 한 행을 읽어 서비스에서 계산하는 시연 규모 구현입니다.

**누설 기준** `GET /internal/v1/works/{id}/leak-references` → `{ originWorkId, privateCardTitles, unpublishedEpisodeTitles }`

- 글자 대조 기준이라 제목만 주고 본문은 주지 않습니다. Fork가 아니면 `originWorkId` null과 빈 목록, 없는·삭제된 작품 404입니다.
- `privateCardTitles`: 원작 연결 세계관 확정 버전 카드 중 Fork 기준 회차(Fork를 만들 때 고정한 원작 회차)에 독자에게 안 보이는 활성 카드(`shownCardEpisode`의 여집합)의 제목.
- `unpublishedEpisodeTitles`: 원작 기준 회차 뒤 회차의 현재 초안·발행 버전 제목(빈 제목·기본 제목 '새 회차'·중복 제외, 제목순). 이전 저장 버전의 옛 제목은 보지 않습니다.
- 두 목록 모두 Fork 독자가 이미 읽을 수 있는 본문(기준 회차까지의 원작 발행본, Fork가 직접 발행한 현재 발행본)에 그대로 나오는 제목은 뺍니다. 비교는 공백 덩어리만 한 칸으로 맞춘 부분 문자열(대소문자·문장부호 그대로)이고 초안·공개 중단 본문은 보지 않으며, 원작 삭제로 숨겨진 상속 본문도 읽을 수 있는 글로 셉니다.
- 원작 세계관 연결이 없거나 원작이 삭제됐으면 카드 목록은 비고, 고정 기준 기록을 읽을 수 없으면 409입니다. 안 보이는 카드 제목을 내보내는 유일한 출구입니다.

**장르·카테고리**

- `GET /internal/v1/genres` → `[{ code, name, emoji, active, featured, position, workCount, worldCount }]`(숨김 포함, `position` 순, 사용 수는 집계 쿼리 한 번씩).
- `POST` `{ name, emoji? }` → 201 같은 모양, `PATCH /{code}` `{ name?, emoji?, active?, featured? }`(`emoji: ""`는 지움) → 200, `PUT /order` `{ codes }`(숨김 포함 전체를 한 번씩) → 200 새 순서 목록.
- 이름 중복 409 `GENRE_NAME_TAKEN`, 홈 노출 장르(활성이면서 `featured`) 6개 초과 409 `GENRE_FEATURED_LIMIT`, 순서 입력 오류 422, 없는 코드 404.
- 카드 카테고리 내부 API도 추가·수정·순서를 같은 방식으로 다룹니다(삭제 없음).

**전처리 작업** ([작업 감시 계약](../../docs/design/operations-llmops-contract.md))

응답은 `{ id, workId, status, done, total, failedEpisodes, error, startedAt, finishedAt }`(시각 ISO-8601 UTC, `error`는 실패 작업의 고정 사유)입니다.

- `GET /internal/v1/preprocessing-jobs?status&page&size` → `{ items, total }`. 최신 접수순·`id` 오름차순, `status`는 소문자 상태 이름, `page` 0부터, `size` 1~100(기본 20), 틀린 값 422.
- WorldStudio V15 작업 행(`manuscript_build_job`)이 있는 작업만 나옵니다. `loading` 필터는 V15의 `unknown`(적재 결과 확인 대기)도 찾습니다. 표시값은 V15 트리거가 같은 id의 V41 행에 미러링한 것이라 원고가 든 manifest는 읽지 않습니다.
- `POST /{id}/retry` → 202. 실패한 작업이면서 그 작품의 최근 같은 종류 작업일 때만 대기로 되돌리고 실패 회차만(없으면 저장 회차 전체를) AI에 다시 접수합니다. 아니면 409(업데이트 작업은 회차가 다른 완료 작업으로 반영됐어도 409), 없으면 404.

### AI 서비스용 (`X-Internal-Token`)

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/internal/v1/preprocessing-jobs/{id}/progress` | 전처리 진행 보고 `{ stage, done, total, failedEpisodes, failed? }`. 진행 중만 받음(끝난 작업 409, 없음 404, 값 오류 422) |
| POST | `/internal/v1/ai/manuscript-build/{id}/claim` · `/result` · `/structure-input` · `/structure` · `/failed` · `/load` | 전처리 실행권·결과·구조화·실패·적재 콜백. 매 단계 실행권과 저장본을 다시 검사 |
| POST | `/internal/v1/ai/qa/retrieval` | 오케스트레이션 Retrieval 도구용 원고 검색 |
| POST | `/internal/v1/ai/image-generations/{id}/claim` · `/progress` · `/failed` · `/interrupted` · `/complete` | 이미지 작업 선점·진행·실패·중단·완료 |
| GET | `/internal/v1/ai/image-generations/{id}/reference` | 이미지 작업 참고 이미지 |

진행 보고 한 경로만 AI 체인이 맡고 같은 접두의 목록·재실행은 운영 체인에 남습니다.

## 저장소

```mermaid
flowchart LR
  C["Content Service"] --> PG[("PostgreSQL<br/>contentDataSource")]
  C --> N[("Neo4j<br/>세계관 관계")]
  C --> S3[("MinIO·S3<br/>첨부·표지·이미지")]
  C --> ES[("Elasticsearch<br/>원고·검색 색인")]
  C --> MQ[("RabbitMQ<br/>storyfork.events")]
  PG --- H1["content_schema_history"]
  PG --- H2["worldstudio.world_studio_schema_history"]
  PG --- H3["setting_attachment_schema_history"]
  PG --- H4["content_image_schema_history"]
```

local/dev/demo Compose는 PostgreSQL 인스턴스 하나에 Core와 Content DB를 분리하고 prod는 서비스별 인스턴스를 씁니다([설정](../../infrastructure/README.md#시작과-설정)). 기존 데이터는 복사하지 않습니다. Compose는 Core Health 이후 Content를 시작하며 서버 간 HTTP는 단일 DB 트랜잭션이 아닙니다.

### Flyway 이력

| 이력 테이블 | 위치 | 비고 |
|---|---|---|
| `content_schema_history` | `db/migration/` 아래 10개 leaf: `work`·`episode`·`world`·`episode_version`·`publication`·`fork`·`proposal`·`plan`·`preprocessing`·`sample` | [`ContentPersistenceConfig.MIGRATION_LOCATIONS`](src/main/kotlin/ai/storyfork/content/_common/config/ContentPersistenceConfig.kt)가 이 leaf만 발견하고 전역 버전 순서를 검증. root 직하 SQL·`db/migration/content` 없음 |
| `worldstudio.world_studio_schema_history` | `db/migration/worldstudio` | 서버 시작 시 `WorldStudioConfig`가 migrate·validate([안내](src/main/resources/db/migration/worldstudio/README.md)) |
| `setting_attachment_schema_history` | `db/migration/settingattachment` | V1 설정 첨부, V2 카드 첨부(`world_card_id`) |
| `content_image_schema_history` | `db/migration/contentimage` | V1 원고 이미지, V2 `alt_text` |

- Auth SQL은 Core의 `db/migration/auth`/`flyway_schema_history`에 남습니다. Content는 Auth를 스캔하지 않습니다.
- 모든 이력은 같은 `contentDataSource`를 씁니다. WorldStudio는 studio-only EntityManager/TransactionManager이고 별도 DB/pool은 없습니다.
- 불변 trigger·복합 FK·revision/잠금·원문/순서 계약을 유지합니다. 과거 JSONB `content_work`·V5 importer·legacy runtime 모델/Repository는 새 초기 스키마에 없습니다.

**Content 전역 버전**

| 버전 | leaf | 내용 |
|---|---|---|
| V1 | `work` | 자격증명 없는 로컬 member 참조·작품·장르·권리 |
| V2 | `episode` | 회차·초안·삭제 revision floor |
| V3 | `world` | 세계관·설정·버전·공개/회차 범위·지식·태그 |
| V4 | `episode_version` | 불변 원고 버전 |
| V5 | `publication` | 작품 공개 이력·발행 사건 |
| V6 | `fork` | 체크포인트·Fork 정책/기준·변경 선택/반영 |
| V7 | `proposal` | AI 작업·호출·입력·근거·제안·채택/반영 |
| V8 | `work` | `work_current` view |
| V9 | `episode` | `episode_current` view |
| V10 | `plan` | 비공개 플롯·장면 계획, 참조, revision·논리 삭제 |
| V11 | `plan` | 작품 실제 삭제 시 그 작품의 계획(논리 삭제 포함)과 인물·장소 참조만 종속 정리(작품 삭제의 기존 권한·보호 조건은 그대로) |
| V12 | `plan` | 인물·장소 `(plan_id, setting_id)` unique를 `DEFERRABLE INITIALLY DEFERRED`로(`[A,B,C] → [B,C]` 같은 저장 중 일시 중복 허용, 커밋 시 최종 중복 거부) |
| V13 | `work` | 운영 작품 제한 `work.restricted`(기본 false) |
| V14 | `work` | 조회 기록 `work_view`(작품·회차·회원·Asia/Seoul 날짜 기본키, `viewed_at` 인덱스, 조회 수 정본) |
| V15 | `work` | 공개 표시 메타데이터·불변 rich wiki 상세(샘플 행 없음) |
| V16 | `sample` | 개발 샘플 행(CSV 정본에서 생성, 직접 편집 금지) |
| V17 | `work` | 댓글 `episode_comment`(작성 시점 발행 버전 고정, `deleted_at` 소프트 삭제)·좋아요 `episode_comment_like` |
| V18 | `work` | 작품 좋아요 `work_like`(작품·회원 기본키, 수는 요청 때 계산) |
| V19 | `work` | 관심 작품 `work_interest`, 알림 Outbox `content_event_outbox` |
| V20 | `work` | 독서 `reading_record`(회원·작품당 이어 읽기 위치)·`reading_episode`(연 회차) |
| V21 | `work` | 작품 소프트 삭제 `work.deleted_at`(DEC-42) |
| V22 | `publication` | `episode_current.publication_status`(공개 중단·재공개) |
| V23 | `episode` | 초안·저장 버전의 작가의 말(DEC-44) |
| V25 | `publication` | 예약 발행 `publication_schedule`(회차당 대기 1건 부분 유니크, 실행 결과·실패 이유) |
| V26 | `world` | 세계관 체크포인트 `world_checkpoint`(작품별 저장 설정 스냅샷, 소유자 전용) |
| V27 | `episode` | 회차 기준 세계관 `episode.basis_world_id`·`basis_world_revision_id`·`basis_revision`(소유자 전용) |
| V28 | `work` | 제보 `feedback_report`(등록 시점 발행 버전 고정, 삭제 없음)·정정/철회 `feedback_report_amendment`·답변 `feedback_report_response` |
| V29 | `work` | 수정 제안 `edit_suggestion`(등록 시점 발행 버전 고정, 원래 문장·작가 편집안·승인 뒤 반영 결과를 따로 기록) |
| V30 | `work` | 운영 댓글 숨김 `episode_comment.hidden`(기본 false) |
| V31 | `episode` | 회차 소프트 삭제 `episode.deleted_at`, 활성 회차만 `(work_id, sequence)` 부분 유니크, `episode_current`에서 제외(DEC-42) |
| V36 | `work` | 작품 소식 `work_notice`(`deleted_at` 소프트 삭제, 고정 `pinned`) |
| V37 | `work` | 세계관 1:1 연결 `work.world_studio_id`(NULL 허용 `uuid UNIQUE`, worldstudio는 별도 이력이라 FK 없음, DEC-46) |
| V38 | `plan` | 장면 순서 `story_plan.position` |
| V39 | `work` | 제보 처리 시각 `feedback_report.handled_at` |
| V40 | `work` | 작품 운영 설정 이력 `work_automation_version` |
| V41 | `preprocessing` | 전처리 작업 `preprocessing_job`(작품·세계관·소유자, 상태 `queued`·`running`·`loading`·`completed`·`failed`, 진행 수, 실패 회차 `integer[]`, 사유·시각, DEC-50) |
| V42 | `work` | 장르 관리 `genre.active`·`position`·`featured`·`emoji`(`name` UNIQUE, 기존 30행 활성·코드 순, 판타지·SF·고전만 홈 노출과 ✨·🛰·📜, DEC-56) |
| V43 | `preprocessing` | `preprocessing_job.kind`(`initial`·`update`, 기존 행 initial). initial은 작품당 진행 중·완료 하나, update는 작품당 진행 중 하나 |
| V44 | `work` | AI 자율 연재 `ai_serial`(요일·KST 시각·방향·마지막 실행일)·`serial_board`(상태 `open`·`queued`·`running`·`published`·`failed`, 작품당 `open`·`queued`·`running` 하나, `choices_tried_at`)·`serial_choice`(게시판당 4개, 번호 1~4)·`serial_proposal`(시뮬레이션 장면 `jsonb`, 숨김)·`serial_proposal_like`(글·회원당 한 번)·`serial_vote`(게시판·회원당 한 표)·`serial_episode_summary`(공개 회차당 한 행, 만든 발행 버전 포함) |
| V45 | `work` | `work_automation_version.writing_mode` CHECK에 `autonomous` 추가(이력 행·불변성 규칙 그대로) |
| V46 | `episode` | 회차 제한 `episode.restricted`와 `episode_current.restricted`(자기 값 OR 물려받은 원작 회차 값) |
| V47 | `proposal` | 이미지 생성 작업 `image_generation_job`(상태·요청 키) |
| V48 | `work` | `content_event_outbox`의 `detail_title`·`detail_episode`·`detail_subject`·`detail_reason`(nullable, 값이 하나라도 있으면 메시지에 `detail`) |
| V49 | `work` | 댓글 피드백 분석 `episode_comment_feedback`(신규 본문만, 기존 댓글 적재 안 함) |
| V50 | `work` | 대표 항목 `primary_aspect`, 이력 `comment_feedback_version_history` |
| V51 | `work` | 숨김·소프트 삭제 댓글의 분석 이력 보관 |
| V52 | `work` | 다중 항목 결과 스냅샷 `comment_feedback_multi_result`와 현재 결과 포인터 |

- 작성자·제보자·제안자·소식 작성자 표시명은 어떤 표에도 저장하지 않고 Core 닉네임으로 채웁니다.
- 결번: V24(V25가 먼저 공유 DB에 적용됐고 `outOfOrder`를 쓰지 않으므로 채우지 않음), V32~V35. 새 SQL은 다음 번호를 씁니다.
- V14·V18은 작품 삭제 경로를 바꾸지 않습니다. 조회 기록·좋아요는 공개 작품에만 생기고 발행 이력이 있는 작품의 삭제는 이미 409입니다.

**WorldStudio 버전** (`worldstudio` 스키마, V13은 결번)

| 버전 | 내용 |
|---|---|
| V1 | 독립 초기 모델(`world`·`world_draft`·`setting_card`·`setting_card_draft` 등) |
| V2 | `relationship_state`(graph token·key/hash·예상 draft revision·완료 여부만, 관계 내용 없음) |
| V3~V5 | 초기 분석 `initial_analysis`·`initial_candidate`·`initial_decision`·`initial_application(_item)`, 실패 사유, 결정 요청 식별 |
| V6 | 세계관 공개 `visibility`(기본 `private`)·`genre`·`published_at` |
| V7 | 표지 `cover_object_key`·`cover_content_type` |
| V8 | 카드 대표 이미지 `setting_card_image` |
| V9 | 소프트 삭제 `world.deleted_at` |
| V10 | 템플릿 1회 공개 `template_publication_once`, `world.owner_metadata_version` |
| V11 | 확장 샘플 진행 `expanded_seed_progress` |
| V12 | 마지막 AI 검토 `world_review_result`(세계관당 한 행, 성공 시 덮어씀) |
| V14 | 장르 CHECK 제거·옛 영문 코드 변환(DEC-56) |
| V15 | 원고 최초 구축 `manuscript_build_job`·`manuscript_build_result`·`manuscript_build_load_step`(V41 행에 진행 미러링) |
| V16 | 구축 작업 `kind`(`initial`·`update`)와 update 기준 초안 `basis` |
| V17 | 운영 세계관 제한 `world.restricted` |
| V18 | 카드 카테고리 `card_category`(기본 8종 `character`·`location`·`organization`·`ability`·`object`·`rule`·`event`·`other`) |
| V19 | 자동 샘플 연결 완료 `sample_seed_completion` |

### DB 초기화 전제

- fresh 콘텐츠 초기 스키마라 과거 Content V1~V9 checksum과 호환되지 않으며 기존 Content 이력 DB에 바로 배포할 수 없습니다(사용자가 허용한 개발용 재초기화 전제).
- 기존 적용 이력을 자동 repair·baseline 변경·clean하지 않습니다. 기존 SQL 바이트·체크섬은 바꾸지 않습니다.
- 대상·중단 시간·보존 범위·복구 증거를 운영자가 확인하고 별도 승인하기 전 실제 DB/volume을 지우지 않습니다. 같은 DB의 Auth·WorldStudio·첨부까지 일괄 폐기하는 승인이 아닙니다.
- 운영·공유 개발 DB 적용은 별도 절차입니다.

### 샘플 데이터

| 대상 | 방식 | 규칙 |
|---|---|---|
| 작품 샘플 | Flyway `sample/V16`([CSV 정본](../../infrastructure/sample-data/README.md)) | 원문 근거가 있는 공개 시점만 부여, 불확실한 값은 비공개. rich 대상 편집과 following Fork의 rich detach는 409, 원작의 새 단순 설정 초안·확정은 rich 상세를 바꾸지 않고 허용 |
| 샘플 WorldStudio 연결 | `app.worldstudio.sample-world-link-enabled` | [계약](../../infrastructure/sample-data/README.md#worldstudio용-샘플-변환) |
| 장르 예시 템플릿 | `GenreTemplateSeeder`가 시작 시 `WorldStudioService`로 생성(SQL 아님) | 아래 목록 |
| 확장 역사·전승 샘플 | `app.worldstudio.expanded-seed-enabled=true`(시연용) | 없는 세계관과 엄격한 원본 검사를 통과한 기존 샘플만 대상. 확장 중 공개 조회는 기존 확정 카드를 유지하고 관계를 unavailable로 표시 |

장르 템플릿 ([설계](../../docs/design/worldstudio-independent-schema.md#플랫폼-장르-템플릿-세계관), [템플릿 안내](../../infrastructure/sample-data/genre-templates/README.md)):

- Core 운영 관리자(`auth/V8`의 `admin@example.test`, `GenreTemplateSeeder.TEMPLATE_OWNER`) 소유 세계관 26개(창작 11종 386장, 신화·고전 15종 868장)입니다. 공개된 샘플 관리자 비밀번호로 누구나 수정·삭제할 수 있습니다.
- 인물 379명의 SOUL은 DEC-47 `characterDocs`에 본문과 분리하고 `goal`·`episodes`는 비웁니다. 역사 연구 7종은 기본 시더에서 빼고 확장 시더가 맡습니다.
- 관계는 DEC-54 읽기 규칙으로 정규화합니다. 원전 권리·독립 감수는 미완(#425)이며 출처와 이용 조건을 보존합니다. 확장 기본 켬은 감수 완료를 뜻하지 않습니다. 역사 설정집 후보 확인과 DB 반영은 별도입니다.
- 저장 완료된 옛 역사 원본은 이력을 검증해 기존 카드와 공개 선택을 보존하고 후보를 추가합니다. 과거 시드의 미완료 요청은 자동 복구하지 않고 보류합니다.
- 새 템플릿은 카드와 세계관을 공개로 만듭니다. 기존 세계관의 공개 선택은 동결 원본 판정과 1회 공개 marker 계약을 따릅니다.
- 장르별 실패(Neo4j 장애 등)는 오류 로그만 남기고 서버는 계속 뜨며 다음 시작 때 다시 시도합니다.
- 템플릿 v2·SOUL 보완은 기존 ID·이력을 보존하고 고정 기준과 일치하는 초기 샘플만 갱신합니다. SOUL 보완은 카드·관계·초안·저장 이력을 비교해 다른 내용이나 사용자 수정은 건너뜁니다. 공개 설정과 표지는 바꾸지 않습니다.
- 미완료 요청의 key·hash가 다르면 거절하고 오류를 기록합니다. `genre-templates-v1.json`·`genre-templates-v2.json`은 재시도 호환을 위해 동결합니다. 기존 v1 확정 버전과 v2 제거 카드 이력에는 첫 화·집필 지침 원문이 남습니다([보완 절차](../../infrastructure/sample-data/genre-templates/README.md#적재와-보존)).

### Neo4j

- WorldStudio 관계의 유일한 정본입니다. 회차별 `RELATED` 연결로 기록합니다([회차별 관계](#세계관--worldstudio)).
- PG `relationship_state`에는 graph token·key/hash·예상 draft revision·완료 여부만 둡니다.

### MinIO·S3

`AttachmentStorageClient` 하나의 버킷(`ATTACHMENT_S3_BUCKET`)에 설정·카드 첨부, 작품 표지, 원고 이미지, 세계관 표지(`world-covers/`), 카드 이미지(`world-card-images/<id>`), 표지 썸네일 파생 객체를 둡니다. DB에는 키와 형식만 둡니다.

### Elasticsearch

| 색인 | 설정 | 용도 |
|---|---|---|
| `storyfork-manuscript-v1` | `MANUSCRIPT_INDEX_*`, 항상 켬 | 발행 원고 벡터 검색(원고 Q&A·연재 related) |
| `storyfork-search-v1` | `SEARCH_INDEX_*`, 기본 꺼짐 | 작품·세계관·카드 검색 후보 ID |

### 알림 사건 Outbox

`content_event_outbox`(V19·V48)의 미발행 행을 `ContentEventOutboxPublisher`가 5초마다 [알림 사건 계약](../../docs/notification-event-contract.md) 형식으로 `storyfork.events`에 보내고, 보낸 행만 `published_at`을 채웁니다. 새 테이블 없이 아래 세 곳이 씁니다.

| 사건 | 쓰는 곳 | 수신자 |
|---|---|---|
| `content.episode.published` | 새 회차 첫 발행(`PublicationService.apply`가 발행 사건 저장 **전에** 같은 트랜잭션에서) | 관심 회원마다(작가 본인 제외). 재발행·비공개 작품은 쓰지 않음 |
| `content.mcp.world-changed` | MCP 세계관 쓰기 도구(`world_studio_*` 쓰기, `world_analysis_apply`) 성공 후 | 도구를 부른 회원, 대상 `world`(세계관 id) |
| `content.mcp.work-changed` | MCP 작품 대상 쓰기(작품·회차·플롯·소식·작품 설정·제안 수락·Fork 생성·삭제) 성공 후 | 도구를 부른 회원(`work_notice_*`는 작품 소유자), 대상 `work`(생성 도구는 새 작품 id, `work_fork_create`는 새 Fork id) |
| `content.operator.work-restricted` · `-unrestricted` | `InternalWorkService.restrict`, 상태가 실제로 바뀔 때만 | 작품 소유자 |
| `content.operator.comment-hidden` · `-restored` | `InternalCommentService.hide`·`restore`, 상태가 실제로 바뀔 때만 | 댓글 작성자, 대상 `work`(댓글이 달린 작품) |

- 실패하면 그 주기를 멈추고 다음 주기에 같은 `eventId`로 다시 보내며 Core가 중복을 거릅니다.
- 브로커 연결은 첫 전송 때 맺으므로 브로커가 없어도 서비스는 뜹니다. 교환기·큐는 Core가 처음 연결할 때 선언하며(Content는 선언 안 함), Core가 한 번도 연결하지 않은 브로커로 보낸 사건은 보관되지 않습니다.
- MCP 알림([계약](../../docs/design/mcp-change-notice-contract.md))은 계약 표의 34개 쓰기 도구에만 해당합니다. 조회·분석 요청·후보 결정·체크포인트·발행 예약·제안 생성과 예외로 끝난 도구는 쓰지 않습니다. 저장은 업무 변경 뒤 별도 짧은 트랜잭션이라, 저장이 실패해도 도구는 성공으로 두고 `ERROR` 로그만 남깁니다(그 사이 장애면 알림이 빠질 수 있음).
- 운영 내부 API의 사건은 같은 트랜잭션에서 쓰고 멱등 재요청은 쓰지 않습니다.
- 한계: 단일 인스턴스 폴링, 관심 회원 수만큼 같은 트랜잭션에서 쓰는 팬아웃, 발행 끝난 행 정리 없음.

## 외부 연동

Core에는 서비스 토큰(`CONTENT_CORE_AUTH_TOKEN`)으로, AI에는 `INTERNAL_TOKEN`으로 요청합니다. 실패를 성공이나 임의 fallback으로 숨기지 않습니다.

### Core 인증 클라이언트 — 실제 연결

[`CoreAuthClient`](src/main/kotlin/ai/storyfork/content/auth/client/CoreAuthClient.kt)는 Spring HTTP Service proxy Bean입니다. 보호 요청의 Bearer를 Core에 보내고 `VerifiedMemberResponse`로 Principal을 구성합니다.

```mermaid
sequenceDiagram
  participant B as 브라우저
  participant C as Content
  participant Core as Core
  B->>C: 보호 요청 + Bearer
  C->>Core: POST /internal/v1/auth/verify<br/>Authorization + X-Content-Service-Token
  alt 유효
    Core-->>C: memberId, operator
    C->>C: Principal = memberId, operator면 ROLE_OPERATOR
    C-->>B: 업무 응답
  else 무효·장애
    Core-->>C: 401 / 연결 불가 / timeout
    C-->>B: 401 · 503 · 504 · 502
  end
```

```text
POST /internal/v1/auth/verify
Authorization: Bearer <access token>
X-Content-Service-Token: <별도 서비스 자격증명>
→ {"memberId":"<회원 UUID>","operator":false}
```

- 인증 필수 요청마다 실제로 확인하며 캐시·자동 재시도·개발 사용자 fallback은 없습니다. Core 장애를 사용자 401로 숨기지 않습니다.
- Content는 JWT 서명 키·Auth Entity/Repository를 받지 않습니다. Core는 서비스 토큰을 상수 시간 비교하고 기존 JWT 서명/만료를 검증합니다.
- `CONTENT_CORE_AUTH_TOKEN`은 32자 이상·개행 없는 별도 비밀값이며 루트 예시는 빈 값입니다. 사용자 Bearer·JWT 서명 키와 대체할 수 없습니다.
- 공개 작품 GET만 익명 허용하고 소유권·Fork·공개 회차 검사는 업무 Service가 맡습니다. 로그인·refresh·CSRF 발급은 Core 책임입니다.
- 기존 access JWT에는 세션 ID가 없어 refresh 세션 폐기 후 access token의 즉시 무효화를 보장하지 않습니다.
- 예약 발행·연재 발행은 사용자 요청이 없으므로 `POST /internal/v1/auth/verify-scheduled-member`로 소유자를 확인합니다.

| 상황 | 응답 |
|---|---|
| 사용자 무효 | 401 `UNAUTHORIZED` |
| 연결 불가·상대 503 | 503 `CORE_AUTH_UNAVAILABLE` |
| timeout | 504 `CORE_AUTH_TIMEOUT` |
| 기타 상대 오류 | 502 `CORE_AUTH_UPSTREAM_ERROR` |
| 빈/잘못된 응답·redirect | 502 `CORE_AUTH_INVALID_RESPONSE` |

오류 원문·토큰은 노출하지 않습니다.

### 닉네임

작성자·작가 표시명은 Content에 저장하지 않습니다. [`CoreNicknameService`](src/main/kotlin/ai/storyfork/content/auth/service/CoreNicknameService.kt)가 같은 `CoreAuthClient`(서비스 토큰만, 사용자 Bearer 없음)로 응답을 만들 때마다 회원 UUID 묶음을 묻습니다.

```text
POST /internal/v1/members/nicknames
X-Content-Service-Token: <별도 서비스 자격증명>
{"ids":["<회원 UUID>", …]}  →  {"nicknames":{"<회원 UUID>":"<닉네임>"}}   # Core에 없는 회원은 키가 없다
```

- 목록·검색·랭킹은 ID를 모아 한 번만 호출합니다(중복 제거, Core 상한 200개를 넘을 때만 나눔). ID가 없으면 호출하지 않고 캐시·자동 재시도는 없습니다.
- Core에 없는 회원은 `탈퇴한 회원`입니다. 호출 실패는 이름을 지어내지 않고 503 `CORE_MEMBER_UNAVAILABLE`·504 `CORE_MEMBER_TIMEOUT`·502 `CORE_MEMBER_UPSTREAM_ERROR`/`CORE_MEMBER_INVALID_RESPONSE`입니다(사용자 Bearer가 없어 상대의 401·403도 502).
- 쓰기(댓글 작성·수정 등)는 응답을 만들지 못하면 같은 트랜잭션이 되돌려집니다.

### 크레딧

같은 `CoreAuthClient`(서비스 토큰만)의 `reserveCredit`·`settleCredit`·`releaseCredit`이 Core `POST /internal/v1/credits/reservations`(`/settle`·`/release`)를 부릅니다([계약](../../docs/design/credit-internal-api.md)).

- [`CoreCreditService`](src/main/kotlin/ai/storyfork/content/auth/service/CoreCreditService.kt)가 잔액 부족은 409 `INSUFFICIENT_CREDIT` `ContentFailure`로, 연동 실패는 503·504·502로 옮깁니다.
- 재시도하지 않으며 같은 `operationKey`로 다시 불러도 결과는 같습니다. AI 자율 연재가 씁니다.

### AI Service

AI는 허용 문맥에서 결과만 돌려주고 정본은 Content가 검증·저장합니다.

| Content → AI | 용도 |
|---|---|
| `/internal/v1/proposals` · `/writing/drafts` · `/writing/patches` | AI 제안·새 원고·부분 수정 |
| `/internal/v1/orchestrations` · `/orchestrations/stream` · `/conversations/**` | 집필 AI 오케스트레이션·대화 |
| `/internal/v1/preprocessing/jobs` | 회차 원고 전처리 접수 |
| `/internal/v1/initial-world/extractions` | 세계관 초기 분석 |
| `/internal/v1/world-reviews` · `/world-reviews/fill` | 설정집 검토 · 인물 문서 채우기 |
| `/internal/v1/work-tags/suggestions` | 장르·키워드 추천 |
| `/internal/v1/serial/episodes` · `/choices` · `/simulations` · `/summaries` | 자율 연재 회차·선택지·시뮬레이션·요약 |
| `/internal/v1/images/jobs` · `/images/cover-moderation` | 이미지 생성 접수·표지 검수 |
| `/internal/v1/manuscript/embeddings` | 원고 색인 임베딩 |
| `/internal/v1/comments/feedback/batch` · `/internal/v2/comments/feedback/batch` | 댓글 피드백 분류 |

전처리 흐름:

```mermaid
sequenceDiagram
  participant O as 소유자
  participant C as Content
  participant AI as AI Service
  O->>C: POST /world-preprocessing
  C->>C: queued 작업·고정 입력 저장
  C->>AI: POST /internal/v1/preprocessing/jobs
  C-->>O: 202
  AI->>C: POST /internal/v1/ai/manuscript-build/{id}/claim
  AI->>C: POST /internal/v1/preprocessing-jobs/{id}/progress
  AI->>C: POST result · structure-input · structure
  AI->>C: POST load
  C->>C: 기준 초안과 맞춰 카드·회차별 관계 적재
  O->>C: GET /world-preprocessing
```

### MCP

`/mcp`는 Stateless Streamable HTTP MCP 서버(`storyfork-content`)이며 공개 진입점(nginx)에 노출하지 않습니다(DEC-49). 엔드포인트를 바꾸면 `ContentSecurityConfig`의 `/mcp` matcher도 맞춰야 합니다.

```mermaid
sequenceDiagram
  participant AI as AI Service
  participant M as Content /mcp
  participant Core as Core
  participant S as 업무 Service
  AI->>M: 도구 호출 + 회원 Bearer(사용자 도구)
  M->>Core: POST /internal/v1/auth/verify
  Core-->>M: memberId
  M->>S: REST와 같은 Service 호출
  S-->>M: 결과
  M->>M: 쓰기 성공 시 McpChangeNotice → outbox
  M-->>AI: 도구 결과
```

- 공개 도구는 인증 없이, 사용자 도구는 Bearer를 기존 필터로 검증한 회원으로 실행합니다. 인증 요구는 도구가 정합니다.
- 도구는 REST와 같은 Service를 거치므로 소유권·잠금·공개 기준(`shownCardEpisode`, `SERIAL_LOCKED` 등)이 같습니다.

## 실패·오류 코드

오류 본문은 `{ detail, code? }`입니다.

| 상태 | code | 의미 |
|---|---|---|
| 401 | `UNAUTHORIZED` | 사용자 토큰 무효 |
| 502 | `CORE_AUTH_UPSTREAM_ERROR` · `CORE_AUTH_INVALID_RESPONSE` | Core 인증 상대 오류 · 잘못된 응답 |
| 503 · 504 | `CORE_AUTH_UNAVAILABLE` · `CORE_AUTH_TIMEOUT` | Core 인증 연결 불가 · 시간 초과 |
| 502 | `CORE_MEMBER_UPSTREAM_ERROR` · `CORE_MEMBER_INVALID_RESPONSE` | Core 닉네임 상대 오류 · 잘못된 응답 |
| 503 · 504 | `CORE_MEMBER_UNAVAILABLE` · `CORE_MEMBER_TIMEOUT` | Core 닉네임 연결 불가 · 시간 초과 |
| 409 | `INSUFFICIENT_CREDIT` | 크레딧 부족 |
| 404 | `PREPROCESSING_NOT_STARTED` | 전처리 접수 이력 없음 |
| (작업 실패) | `SOURCE_CHANGED` · `WORLD_CHANGED` · `WORLD_LINK_CHANGED` | 추출 중 원고·세계관·연결 변경 |
| 404 | `WORLD_REVIEW_NOT_FOUND` | 저장된 검토 없음 |
| 422 | `WORLD_INPUT_INVALID` | 세계관 입력·`semanticMetadata`·`episode`·이미지 ID 오류 |
| 409 | `WORLD_CONFLICT` | 낡은 초안 revision |
| 409 | `WORLD_RESTORE_BLOCKED` | 되돌리기로 사라질 카드가 관계 끝점 |
| 409 | `WORLD_LINKED` | 연결된 소설이 있어 세계관 삭제 불가 |
| 409 | `WORLD_ALREADY_LINKED` | 세계관이 이미 다른 작품에 연결됨 |
| 409 | `WORLD_CARD_IMAGE_LIMIT` | 회원 카드 이미지 500개 초과 |
| 409 | `RELATIONSHIP_ALREADY_APPLIED` | 미완료 정리 대상 관계가 이미 반영됨 |
| 409 | `FORK_WORLD_REQUIRED` | 원작에 세계관이 없어 Fork 생성 불가 |
| 409 | `FORK_WORLD_NOT_INHERITED` | 독립할 이어받은 세계관 없음 |
| 409 | `EPISODE_INHERITED` · `EPISODE_RESTRICTED` | 상속 회차 직접 제한 · 제한 회차 기준 Fork |
| 409 | `COMMENT_HIDDEN` | 숨긴 댓글 수정·좋아요 |
| 409 | `GENRE_NAME_TAKEN` · `GENRE_FEATURED_LIMIT` | 장르 이름 중복 · 홈 노출 6개 초과 |
| 409 | `SERIAL_DISABLED` · `SERIAL_NO_BOARD` · `SERIAL_RUNNING` | 연재 꺼짐 · 열린 게시판 없음 · 실행 중 |
| 409 | `SERIAL_LOCKED` | 자율 집필 중 2화 이후 쓰기 |
| 409 | `VOTE_CONFLICT` · `LIKE_CONFLICT` | 첫 투표·추천 동시 충돌 |
| 403 | — | 운영·AI 서비스 토큰 미설정·불일치, 권한 없음 |
| 429 | — | 집필 AI 회원별 동시·분당 상한 초과 |
| 503 | — | 검색 색인 켜짐 상태의 색인 실패, 관계 저장 미완료, 전처리 비활성 |

AI 응답 code `CREDIT_LIMIT_EXCEEDED`(402)·`SERIAL_REVIEW_FAILED`는 연재 실패 사유 분류에 씁니다.

## 배포·검증

- Dockerfile·Compose·GHCR 게시·nginx/Vite·CI 소비가 연결돼 있습니다. CD는 develop CI 성공 후 별도 활성화·승인 변수 없이 실행됩니다([인프라 절차](../../infrastructure/README.md#ci--cd-publish--deploy)).
- 배포 순서: 같은 build-tree 앱 이미지 확인 → web/구 Core/Content writer 중단 → 선택 WorldStudio migration → 새 앱 기동. 실패하면 자동 rollback/repair 없이 ingress를 멈춘 상태로 둡니다.

```bash
# 로컬: 변경 범위 단위 테스트만 명시 선택
./gradlew unitTest --tests 'ai.storyfork.content.auth.CoreAuthVerificationServiceTest' --tests 'ai.storyfork.content.episode.ContentBoundaryTest' --no-daemon
# hosted CI 전용(로컬 자동 실행 대상 아님)
./gradlew integrationTest --no-daemon
```

| 태스크 | 범위 |
|---|---|
| `unitTest` | `build.gradle`에 분류한 Spring/실제·대역 HTTP/DB/Flyway 테스트를 제외한 나머지. 빈 발견·불일치는 실패 |
| `integrationTest` | 그 경계만. 격리 PostgreSQL fresh 초기화·validate·재실행 0건·변조 이력 거부, 실제 proxy 인증/timeout, Core 내부 보안, 실제 로그인 → Content 소유권·저장·Core 장애 503 시스템 회귀 |

- 로컬에서는 전체 suite·build/bootJar·Spring/DB/HTTP·컨테이너·시스템·브라우저를 실행하지 않습니다([개발 문서](../../docs/development.md#검증)).
- `StorageUsagePostgresTest`처럼 DB가 필요한 규칙은 CI 전용입니다. S3 실물 lifecycle은 별도 격리 fixture가 필요하며 CI의 조건부 skip을 통과로 보지 않습니다.
