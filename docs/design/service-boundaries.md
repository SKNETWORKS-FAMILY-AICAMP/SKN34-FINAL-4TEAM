# STORYFORK 4개 백엔드 서비스 책임·실행 구조

[메인 README](../../README.md) · [문서 목록](../README.md)

> **상태: Core → Content 추출 소스 구현, hosted CI·실제 DB 전환·배포 대기.** DEC-41에 따라 기존 콘텐츠·첨부·WorldStudio 코드/테스트와 인증 연동·공개 라우팅·이미지/CI 설정을 `backend/content-service`로 이전했다. Core에는 Auth·Health가 남고 운영은 골격 그대로다. 물리 DB는 기존 대상을 공유하며 writer/migration만 분리한다. 사용자가 승인한 개발용 Content fresh 이력 재작성과 실제 DB 폐기는 구분한다. [이관·서비스 연동 계약](content-service-migration-contract.md)을 따른다.

## 1. 서비스 구성과 데이터 소유

| 서비스 | 기술·실행 방향 | 담당 기능 | 소유하는 정본 |
|---|---|---|---|
| Core 서비스 | 기존 `backend/core-service`, Kotlin·Spring Boot 재사용 | 회원·인증·세션·크레딧·정산·회원 알림함·수신 설정·전달 처리 | 회원·인증·세션·크레딧 원장·사용자 알림 |
| 콘텐츠 서비스 | 독립 Kotlin·Spring Boot 앱 `backend/content-service` | 작품·세계관·설정·인물·관계·회차·원고·플롯·버전·체크포인트·Fork·발행·독서·검색·랭킹·큐레이션·댓글·작품 피드백·수정 제안·콘텐츠 파일 참조 | 콘텐츠·소유권·이용 조건·발행 상태·버전·독서 기록·댓글·제보·제안 반영 결과·파일 참조 |
| 운영 관리 서비스 | 독립 Kotlin·Spring Boot 골격 `backend/operations-service` | 고객지원·공지·이벤트·권리/유해 신고 사건·증거·소명·운영 결정·운영 권한·감사·작업 감시·LLMOps 관리 | 문의·답변·공지·이벤트·신고 사건·운영 판단·조치 요청/결과·감사·관측 기록 |
| AI 서비스 | 기존 `backend/ai-service`, Python·FastAPI 재사용 | 집필·추출·시뮬레이션·검토·캐릭터 응답·이미지 생성·유해 판정 등 요청된 모델 실행 | 필요한 실행 상태. 콘텐츠·회원·정산·운영 판단 정본을 직접 변경하지 않음 |

표의 담당 기능은 목표 책임이며 전부 구현됐다는 뜻이 아니다. 현재 Core는 Auth·Health, Content는 이전된 콘텐츠·첨부·WorldStudio를 구현하며 운영은 골격뿐이다. Core/Content/운영 기본 포트는 8080/8081/8082이고 독립 Gradle main·패키지를 가진다. Frontend와 모바일 앱(`mobile/`, Android·iOS)은 클라이언트다. 모바일은 웹을 WebView로 보이고 알림(웹이 읽은 알림 목록을 브리지로 받아 로컬 알림으로 띄움)과 하단 탭(웹 경로로 이동)만 앱이 맡으며([#943](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/issues/943)) 그 밖의 모바일 지원과 미구현 업무는 후속 대상이며 역할마다 AI 서버를 만들거나 검색·파일·랭킹마다 별도 서버를 선제 생성하지 않는다. 작품 검색·실시간 랭킹은 Content 안에서 [검색·랭킹 계약](work-search-ranking-contract.md)을 따른다. 공개 열람·좋아요·관심 작품·독서 기록은 [독서 관리 계약](reading-management-contract.md)을 따른다. 회차 댓글은 [회차 댓글 계약](episode-comment-contract.md)을 따른다. 독자 제보와 수정 제안·승인·초안 반영은 [제보·수정 제안 계약](feedback-report-suggestion-contract.md)을 따른다. 원고 TXT·EPUB 가져오기·내보내기와 설정 첨부 파일명 수정은 Content 안에서 [원고 가져오기·내보내기 계약](manuscript-import-export-contract.md)을 따른다.

## 2. 책임 경계

- **인증과 콘텐츠 인가:** Core가 회원·인증을 소유한다. Content는 보호 요청마다 별도 서비스 자격과 사용자 Bearer로 Core `POST /internal/v1/auth/verify`를 호출하고 검증된 회원 UUID에 대해 작품 소유권·공개·회차·Fork 범위를 판단한다. 인증 캐시·재시도·fallback·JWT 서명 키 공유는 없다. Core 장애는 사용자 무효 401과 구분한다. 기존 access JWT의 즉시 세션 폐기 전파는 보장하지 않는다. 운영 인증·권한(회원·관리자·신고 MVP)은 [운영 회원·관리자·신고 계약](operations-member-report-contract.md)을 따른다. 고객지원 문의·답변은 [운영 고객지원 문의 계약](operations-support-inquiry-contract.md)을, 공지 관리·독자 공지 조회는 [운영 공지 계약](operations-notice-contract.md)을, 이벤트 관리자 CRUD·독자 조회는 [운영 이벤트 계약](operations-event-contract.md)을, 운영 작품 조회·제한은 [운영 작품 조회 계약](operations-work-contract.md)을, 운영 댓글 조회·숨김은 [운영 댓글 조회·조치 계약](operations-comment-contract.md)을, 운영 회차 제한·공개 세계관 제한·세계관 카드 카테고리의 Content 내부 API와 규칙은 [운영 콘텐츠 관리 Content 계약](content-operator-management-contract.md)을, 관리자 활동 기록은 [운영 관리자 활동 기록 계약](operations-admin-activity-contract.md)을 따른다.
- **작가·작성자 표시명:** 회원 닉네임의 정본은 Core다. Content는 작품·댓글 응답을 만들 때마다 소유자·작성자 ID를 모아 별도 서비스 자격으로 Core `POST /internal/v1/members/nicknames`를 호출해 `authorName`을 채우고(공개 목록·검색·랭킹·상세, 소유자 목록·상세 포함), 닉네임 사본을 저장하지 않는다. Core에 없는 회원은 `탈퇴한 회원`, Core 실패는 임의 이름 없이 오류(503·504·502)로 전한다([독서 관리 계약](reading-management-contract.md), [회차 댓글 계약](episode-comment-contract.md)).
- **AI 작업 크레딧:** 크레딧 잔액·예약·차감의 정본은 Core다. Content는 AI 작업 전에 서비스 자격으로 Core 속도 제한(`POST /internal/v1/ai-rate-limit/acquire`)과 예약을 부르고, 끝나면 정산 또는 해제한다. 크레딧 환산은 호출한 쪽이 정하며 아직 부르는 기능은 없다([크레딧 내부 API 계약](credit-internal-api.md)). 그 전까지 집필 AI 대화·AI 제안은 Content가 회원별 동시 3건·분당 30건(`MemberLimiter`), 이미지 생성 접수는 회원별 진행 중 3건으로 직접 제한하고 넘으면 429다(NV-03·NV-04·NV-08). 둘 다 Core 속도 제한·크레딧 예약을 대신하지 않는다.
- **AI 작업:** 콘텐츠 요청의 대상·기준 버전·허용 문맥·사용자 채택·저장은 콘텐츠 서비스 책임이다. AI는 제안·사용량·실행 결과를 반환한다. 생성과 승인·정본 반영·발행을 구분한다. 운영 목적의 AI 검사·평가는 운영 관리 서비스가 소유하는 작업으로 구분한다.
- **크레딧:** Core만 지급·차감·복구·잔액·정산을 확정한다. 콘텐츠/AI/운영 서비스는 작업 ID·부담 주체·실제 결과·사용량 등 합의된 정보를 전달한다. 이벤트 보상도 운영 서비스가 원장을 직접 수정하지 않고 Core에 요청한다. 과금 미정 정책을 이 분리 결정으로 확정하지 않는다.
- **회원 운영:** 운영 서비스는 회원 조회·이용 제한 요청·사유·감사를 관리한다. 실제 계정·세션 제한 적용은 Core 책임이다. 비밀번호·토큰·인증 비밀을 운영 서비스에 복제하지 않는다.
- **콘텐츠 운영:** 신고·소명·운영 판단은 운영 서비스, 작품·회차·Fork의 실제 제한 적용/해제와 열람·발행 차단은 콘텐츠 서비스 책임이다. 신고 결정 저장과 실제 적용 성공을 구분한다. 다른 활성 제한이 있으면 무조건 복구하지 않는다.
- **피드백 구분:** 작품의 오류·질문·제안·작가 검토는 콘텐츠 서비스다. 플랫폼 고객지원 문의와 권리·유해 신고 사건은 운영 서비스다.
- **알림:** 업무 소유 서비스가 사건·대상 참조를 제공하고 Core가 수신자·설정·알림함·읽음·삭제·전달을 관리한다. 기존 #89의 RabbitMQ/SSE/SNS 방향은 활용하되 새 발행 서비스 간 사건·수신 규칙과 전달 계약은 후속 조율한다. 신규 서버 구현 완료를 뜻하지 않는다. 첫 발행 사건은 Content의 관심 작품 새 회차(`content.episode.published`)로, Content가 업무 변경과 같은 트랜잭션의 outbox에 쓰고 서비스 안의 스케줄 발행기가 RabbitMQ로 보내며 Core가 소비한다([사건 계약](../notification-event-contract.md), [독서 관리 계약](reading-management-contract.md)). Content MCP 쓰기 도구가 내용·설정을 바꾸면 도구를 부른 작가에게 `content.mcp.*-changed` 사건을 남기고, 그 대상을 연 화면이 다시 불러온다([MCP 변경 알림 계약](mcp-change-notice-contract.md)).
- **정기 작업:** 실제 실행·중복 방지·트랜잭션·복구는 업무 소유 서비스에 둔다. 예약 발행·자율 연재 일정은 콘텐츠, 크레딧 소멸·탈퇴는 Core, LLM 평가·운영 기록 관리는 운영이다. 운영 서비스는 실행 현황·실패·지연·재실행 요청을 관리한다. 모든 서비스를 묶는 중앙 스케줄러나 별도 worker를 이 결정만으로 추가하지 않는다. 이미지 생성은 [비동기 생성 계약](image-generation-contract.md)에 따라 Content 작업 기록과 전용 AI Celery 워커로 실행한다. 회차 원고 전처리는 AI 서비스의 Celery 워커에서 실행하고, Content 내부 콜백으로 회차 결과를 기록한다. 정본 적재는 Content가 처리한다([DEC-50](manuscript-preprocessing-contract.md)). 인물 시뮬레이션·NovelBrain 기억 추론은 집필실 채팅의 AI 오케스트레이션 단계이며 결과는 작가 승인 뒤에만 Content MCP로 회차 초안에 반영한다([인물 시뮬레이션 계약](character-simulation-contract.md)). 설정집 AI 검토는 Content가 세계관 스냅샷을 AI 내부 API로 보내 지적·수정안만 받고(소설 연결 불필요), 수정안은 작가가 화면에서 승인한 것만 초안에 넣어 세계관 저장으로 반영한다([설정집 AI 검토 계약](world-review-contract.md)).
- **LLMOps:** 업무 분류는 운영 영역으로 분리한다. Langfuse는 도입 시 자체 제품을 별도 배포하는 방향이며 Spring Boot로 재구현하지 않는다. 우리 운영 화면이 Langfuse Public API로 통합하고 평가 실행·버전 적용·작업 감시는 [운영 대시보드·LLMOps 계약](operations-llmops-contract.md)(DEC-55)을 따른다. Langfuse 테이블을 직접 수정하지 않는다.

## 3. 호출·진입 구조

```text
Web / 모바일 클라이언트
    ↓ 단일 공개 진입점(기존 nginx 확장 후보)
    ├─ Core 서비스: 회원·인증·크레딧·알림
    ├─ 콘텐츠 서비스: 작품·세계관·회차·Fork·독서
    │      ├─ Core: 공통 사용자 업무·정산·알림 사건
    │      └─ AI 서비스: 허용 문맥 기반 생성·검토
    └─ 운영 관리 서비스: 문의·공지·신고·LLMOps
           ├─ Core: 회원 제한·보상·알림 사건
           ├─ 콘텐츠: 콘텐츠 제한·허용된 운영 조회
           └─ AI 서비스: 필요한 운영 검사·평가
```

그림의 정산·알림·운영 호출은 목표 흐름이다. 현재 nginx/Vite는 `/api/v1/works`·`/api/v1/public/works`·`/api/v1/world-studios`·`/api/v1/public/world-studios`(공개 세계관, DEC-45)의 exact·하위 경로를 Content로 보내며 나머지 `/api`는 Core로 보낸다. Core 인증 확인·작가 닉네임 조회와 Content → AI 생성은 동기 HTTP다. 내부 인증 endpoint는 공개 proxy에 등록하지 않는다. Core를 중앙 콘텐츠 프록시로 만들거나 별도 게이트웨이를 추가하지 않는다. 브라우저는 내부 AI·DB·모델 API를 직접 호출하지 않으며 기존 공개 URL·쿠키·CSRF·응답 계약을 유지한다.

## 4. DB·트랜잭션·실패 경계

- local/dev Compose는 PostgreSQL 인스턴스 하나에 Core·Content·Operations DB를 분리하고 AI·Langfuse도 같은 인스턴스의 별도 DB를 쓴다. prod는 서비스별 외부 인스턴스를 사용한다. 시연 서버는 외부 RDS의 기존 `storyfork` 주소를 `CORE_DATABASE_URL`·`CONTENT_DATABASE_URL`·`OPERATIONS_DATABASE_URL`에 모두 사용해 기존 데이터를 유지하며 서비스별 DB 분리를 적용하지 않는다. 실제 DB 준비·배포는 별도 작업이다. WorldStudio는 Content DB를 그대로 사용한다.
- 각 서비스는 자기 테이블과 Flyway migration·이력을 소유한다. 다른 서비스 DB를 직접 UPDATE하거나 교차 소유 JPA Entity/트랜잭션에 의존하지 않으며, HTTP 호출의 원자성을 가정하지 않는다.
- 사용자가 개발용 Content fresh 이력 재작성을 승인했다. Content는 7개 업무 leaf의 전역 V1~V9/`content_schema_history`를 사용하며 통합 `db/migration/content`와 legacy importer를 제거했다. 과거 Content 이력과 호환되지 않는다. Auth·첨부·독립 WorldStudio SQL 바이트/이력은 유지한다. 정확한 대상·보존 범위·복구·중단 시간을 승인하기 전 실제 DB/volume 삭제나 자동 repair/clean은 하지 않는다.
- 운영 결정 → 제한 적용, AI 결과 → 크레딧 정산, 업무 성공 → 알림 전달은 서비스 간 부분 실패가 가능하다. 안정적인 작업/사건 ID·멱등성·대기/실패 상태·재시도·복구 계약을 정한다. 일반 `@Transactional`이 HTTP 상대 서비스까지 롤백한다고 표현하지 않는다.
- PostgreSQL 원문·기존 인물/설정/원고 버전, 설정 기본 비공개와 Fork 추종/독립 목표는 유지한다. #132 최신 결정의 관계만 MVP 예외로 Neo4j 현재 상태 하나를 정본으로 둔다. PG에는 UUID·CAS/요청 메타데이터만 보관하고 관계 내용·이력을 이중 저장하지 않는다. PG prepare → Neo4j CAS → PG finalization의 미완료/재시도 계약이며 관계 과거 조회·관계를 포함한 전체 restore는 미지원이다(카드만 초안으로 되돌리기는 2026-11-17 사용자 결정으로 지원). 기존 SQL·데이터와 관계 없는 버전 기능은 보존하고 실제 이관·운영 복구/백업은 별도 대기다([현재 계약](worldstudio-independent-schema.md#현재-관계-mvp-계약--132)).

## 5. Starter·실행 기반

| 항목 | 방향 |
|---|---|
| Core 앱 | 기존 core-service의 Auth·Health 유지, 콘텐츠 writer·migration·첨부 의존성 제거 |
| 콘텐츠·운영 앱 | 각각 독립 Spring Boot main·설정·Gradle. Content는 실제 업무 이전, 운영은 기존 골격 유지 |
| AI·Frontend | 기존 앱 재사용 |
| 전체 기동 | Compose에 Content 이미지/8081 추가, Core Health 이후 시작. native는 서비스별 기본 명령 사용 |
| 별도 Start 서버 | 만들지 않음. 전체 기동은 실행 도구의 책임 |
| 공통 starter 라이브러리 | 선제 도입하지 않음. 인증·DTO·DB 코드를 복제하거나 범용 프레임워크를 만들지 않음 |
| 환경설정 | 루트 `.env` 한 곳, 루트 `.env.example`만 공유. 각 프로세스에 필요한 값만 전달. 실제 `.env`·키 보존 |
| CI/CD | 서비스별 변경 영향·소비 계약·설정·HTTP 시스템 범위와 이미지/배포 대상을 확장. 실제 실행 전 통과·배포 완료 주장 금지 |

## 6. 적용 순서와 미정 계약

1. 기존 업무·테스트·공개 계약을 Content로 추출하고 중복 패키지·legacy importer를 제거했다. Auth·Health는 Core, 운영은 골격 그대로다.
2. 인증 확인·라우팅·서비스별 DB의 migration 소유·Content 이미지·CI 선택/통합/HTTP 시스템 검증 소스를 연결했다. 새 DB의 fresh 초기화는 hosted CI 대상이다.
3. 로컬은 선택 순수 단위·구문/계약 검사만 수행한다. 최신 head `Required CI` 성공 확인, 실제 대상 DB 준비, writer 전환·배포 검증은 남아 있다.
4. CD는 `DEVELOP_CD_ENABLED`·`CONTENT_FRESH_SCHEMA_APPROVED`가 모두 true일 때 이번 커밋과 같은 build-tree의 앱 이미지 확인 → 공개 ingress/구 writer 중지 → 선택 Studio migration → 새 앱 기동으로 진행한다. 실패 시 자동 rollback/repair하지 않는다. 이 문서는 실제 실행 승인이 아니다. _(과거 기록: 활성화·승인 변수와 별도 Studio migration은 삭제됐고, 지금은 develop CI 성공 시 항상 배포하며 Studio schema는 Content 시작 시 적용한다.)_
5. 기능표 ✅는 병합·최신 Required CI 근거를 따르며 소스 이동·데이터 전환·운영 배포 완료를 서로 구분한다. 브라우저는 별도 승인 대상이다.

미정/대기: 실제 재초기화 대상·보존/복구 범위·중단 시간·운영 DB 권한, 정산/알림/운영 연계의 계약 버전·timeout/재시도/보상·권한 모델, 모바일 지원·운영 리소스 구성. 기존 Draft #86·#91은 자동 채택하지 않는다.

## 참고

- [개발 기능표](../feature-roadmap.md)
- [결정 기록](decisions.md#dec-41-4개-백엔드-서비스-분리)
- [현재 실행 아키텍처](../architecture.md)
- [공통 지침](../../AGENTS.md)
