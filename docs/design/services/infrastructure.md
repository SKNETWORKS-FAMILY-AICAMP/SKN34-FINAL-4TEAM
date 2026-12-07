# 인프라 설계 — PostgreSQL·관계 그래프 기반 MVP

[메인 README](../../../README.md) · [문서 목록](../../README.md)

STORYFORK는 Docker Compose로 앱 다섯 개(web·Core·Content·운영·AI)와 Celery 워커, 저장소(PostgreSQL·Neo4j·Elasticsearch·RabbitMQ·MinIO), Langfuse를 함께 띄웁니다. 각 서비스는 자기 저장소만 쓰며 설정은 루트 `.env` 하나로 관리합니다.
실행 명령과 환경 변수는 [인프라 안내](../../../infrastructure/README.md), 서비스 간 통신은 [서비스 경계](../service-boundaries.md)를 봅니다.

## 한눈에 보기

| 구성요소 | 역할 | 사용 서비스 | 이미지·버전(local) |
|---|---|---|---|
| PostgreSQL | 서비스별 정본 DB와 AI 대화 체크포인트, Langfuse DB | Core·Content·운영·AI·Langfuse | `postgres:17-alpine` |
| Flyway | 서비스별 스키마·이력 | Core·Content·운영 | 앱 내장 |
| Neo4j | 관계의 유일 정본(회차별 연결, DEC-51) | Content만 | `neo4j:5.26.0-community` |
| Elasticsearch | 원고 색인·검색(항상 켬). 작품·세계관·카드 검색 색인은 선택(기본 끔) | Content | `elasticsearch:9.5.6` 단일 노드 |
| RabbitMQ | 알림 사건(`storyfork.events`)과 Celery 브로커 | Core·Content·운영·AI | `rabbitmq:4.1.0-alpine` |
| MinIO(S3 호환) | 설정 이미지·첨부·표지·회차 이미지, 생성 이미지, Langfuse 이벤트(`langfuse/` 접두어) | Content·image-worker·Langfuse | 소스 빌드 `storyfork-minio:RELEASE.2025-10-15T17-29-55Z` |
| Celery 워커 | 원고 전처리·작업·이미지 생성 | AI | AI 이미지 재사용 |
| Langfuse | LLMOps 정본(DEC-55). 웹 화면 없이 API 서버로만 씀 | AI·운영 | `langfuse:4.78.0` + ClickHouse `26.3.62.3` + Redis `7.4-alpine` |
| SMTP | 가입 인증·비밀번호 복구·이메일 변경 메일 | Core | local·dev `mailpit:v1.27`, prod 외부 SMTP |

| 쓰지 않는 것 | 근거 |
|---|---|
| Gitea | DEC-27 |
| `pg_git`(`seanwevans/pg_git`) | MVP 미적용. MVP 이후 신중히 검토(DEC-27·30) |
| KAG·pgvector | 추가하지 않음. 원고 벡터는 Elasticsearch에 둠 |
| 중앙 스케줄러·Start 서버·공통 starter | 정기 작업은 업무 소유 서비스가 실행(DEC-41) |

## 구성도

```mermaid
flowchart TB
    Browser["브라우저 · 모바일 WebView"] --> Web["web<br/>nginx :5173"]
    Web --> Core["core-service :8080"]
    Web --> Content["content-service :8081"]
    Web --> Ops["operations-service :8082"]
    Content --> AI["ai-service :8000<br/>내부 전용"]
    Ops --> AI
    Core --> PG[("PostgreSQL")]
    Content --> PG
    Ops --> PG
    AI --> PG
    Content --> Neo[("Neo4j")]
    Content --> ES[("Elasticsearch")]
    Content --> S3[("MinIO / S3")]
    Core <--> MQ[("RabbitMQ")]
    Content --> MQ
    Ops --> MQ
    AI --> MQ
    MQ --> Workers["ai-worker · ai-jobs-worker<br/>image-worker"]
    Workers --> S3
    AI --> LF["Langfuse<br/>web · worker"]
    Ops --> LF
    LF --> PG
    LF --> S3
    LF --> CH[("ClickHouse · Redis")]
    Core --> Mail["Mailpit / SMTP"]
```

## 환경별 구성

| 환경 | Compose | 앱 이미지 | 저장소 | 공개 포트 |
|---|---|---|---|---|
| local | 루트 `compose.yaml` = base + `docker-compose.local.yaml` + `docker-compose.langfuse.yaml` | 소스 빌드 | 내부 컨테이너 전부 | loopback: web 5173, Core 8080, Content 8081, 운영 8082, PostgreSQL 5432, Neo4j 7687, Elasticsearch 9200, Mailpit 1025/8025, MinIO 9000/9001 |
| dev(개발 서버) | base + `docker-compose.dev.yaml` + Langfuse | 게시된 `:develop` | 프로젝트 전용 PostgreSQL·Mailpit·Neo4j·RabbitMQ·MinIO·Elasticsearch | `CD_WEB_PORT` loopback만 |
| prod | base + `docker-compose.prod.yaml` + Langfuse | `:main` | 외부 PostgreSQL(서비스별 `*_DATABASE_URL`)·SMTP·Elasticsearch(`MANUSCRIPT_INDEX_URL`). Langfuse는 `LANGFUSE_DATABASE_URL`·`LANGFUSE_S3_ENDPOINT` | `WEB_PORT` loopback, 쿠키 항상 Secure |
| 시연 서버 | base + prod + `docker-compose.demo.yaml` | `:main` | PostgreSQL은 외부 RDS, Neo4j·RabbitMQ·Elasticsearch·MinIO는 함께 띄움. 모든 서비스 `restart: unless-stopped` | 저장소 호스트 포트 없음 |

- AI(8000)와 RabbitMQ·Langfuse는 어느 환경에서도 호스트 포트를 열지 않습니다.
- `docker-compose.yaml`(base)은 공통 환경·내부 포트만 정의하며 단독으로 실행하지 않습니다.
- local/dev의 프로젝트와 DB volume은 서로 격리됩니다. Langfuse는 끄는 옵션 없이 항상 함께 뜨고 `LANGFUSE_*`가 필수입니다.
- develop CI가 성공하면 개발 서버에 배포합니다. 순서와 승인은 [CI → CD](../../../infrastructure/README.md#ci--cd-publish--deploy)를 봅니다.

## PostgreSQL 배치

| 환경 | 배치 |
|---|---|
| local/dev | 인스턴스 하나에 `storyfork_core`·`storyfork_content`·`storyfork_operation`·`storyfork_ai`·`langfuse` DB(빈 volume 첫 시작에 생성) |
| prod | 서비스별 외부 인스턴스. 서비스마다 자격 증명이 달라도 됨 |
| 시연 서버 | 외부 RDS의 기존 `storyfork` 주소를 세 `*_DATABASE_URL`에 모두 써 기존 데이터를 유지 |

- 같은 서버라도 서비스별 쓰기·DB 권한·Flyway 이력을 나눕니다. 다른 서비스 테이블을 직접 UPDATE하거나 공유 JPA 트랜잭션에 의존하지 않습니다.
- 기존 SQL·체크섬·이력을 보존합니다. 실제 기존 데이터 이관은 범위 밖입니다.

## 관계 저장(Neo4j)

- Content가 Neo4j Java Driver로 world·card·relation UUID를 연결합니다. 접속 설정(`NEO4J_*`)은 Content에만 전달합니다.
- 쓰기는 PG prepare receipt → 트랜잭션 밖 Neo4j CAS → PG finalization 순서이며, 미완료는 원래 요청으로 재시도합니다.
- 관계는 회차별 연결로 기록해 회차 시점 조회를 지원합니다([계약](../worldstudio-independent-schema.md#회차별-관계--dec-51)).
- 관계 이력 복원과 관계 전체 체크포인트·Fork 복원은 지원하지 않습니다. 이는 DEC-27·33의 관계 한정 예외이며 인물·설정·원고 버전은 PostgreSQL에 그대로 둡니다([상세](../worldstudio-independent-schema.md#현재-관계-mvp-계약--132)).
- 관계를 위한 별도 graph-service·큐·outbox·분산 트랜잭션은 두지 않습니다. 운영 백업·복구는 범위 밖입니다.

## Celery 워커

| 컨테이너 | 큐 | 동시성 | 작업 |
|---|---|---|---|
| `ai-worker` | `preprocessing` | `AI_PREPROCESSING_CONCURRENCY`(기본 3), 작업당 회차 추출 최대 4개 병렬 | 회차 원고 전처리(DEC-50, [계약](../manuscript-preprocessing-contract.md)) |
| `ai-jobs-worker` | `jobs` | `AI_JOBS_CONCURRENCY`(기본 4) | 회귀 평가·프롬프트 자동 개선·운영 정기 작업([계약](../operations-funnel-credit-contract.md)) |
| `image-worker` | `storyfork.images` | 1 | 이미지 생성([계약](../image-generation-contract.md)) |
| `ai-eval-seed` | — | 1회 실행 | 평가 세트를 Langfuse Dataset으로 등록 |

브로커는 알림 사건과 같은 RabbitMQ이고 자격은 `CORE_RABBITMQ_*`를 공유합니다. `AI_CELERY_BROKER_URL`에 비밀번호가 들어가므로 영문·숫자를 권장합니다.

## 네트워크와 비밀값

- 브라우저는 nginx 단일 주소의 `/api`만 씁니다. API 404는 SPA HTML로 바꾸지 않고 UI deep link만 `index.html`로 보냅니다.
- 내부 API는 서비스 토큰(`CONTENT_CORE_AUTH_TOKEN`·`OPERATIONS_SERVICE_TOKEN`·`INTERNAL_TOKEN`)으로 확인합니다. 비공개 포트는 인증이 아닙니다.
- 환경설정은 루트 `.env` 한 곳에서 관리하고 `.env.example`만 공유합니다. 실제 `.env`는 커밋하지 않습니다.
- 각 프로세스에는 필요한 값만 전달합니다: 모델 API 키는 AI 런타임(과 image-worker)에만, Neo4j 설정은 Content에만 둡니다. Frontend·build ARG에는 키를 넣지 않습니다.
- MinIO 버킷은 Content 시작 시 만들고 비공개 버킷에 UUID key로 저장합니다. AWS 인프라는 자동 생성하지 않습니다.

## 범위 밖·미정

- TLS·공개 ingress와 운영 배포 승인.
- 운영 SMTP 제공사.
- Neo4j·PostgreSQL 운영 백업·복구와 기존 데이터 이관.
- 모든 환경의 샘플 회원 migration이 공개 비밀번호 회원을 만들므로 운영 사용 전 보안 판단이 필요합니다.
