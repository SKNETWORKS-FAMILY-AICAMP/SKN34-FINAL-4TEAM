# 📖 STORYFORK

**원작을 나만의 이야기로 — 다중 AI 에이전트 기반 독자 참여형 스토리 창작·피드백 플랫폼**

## 1. 팀 소개

| <a href="https://github.com/Seongho-haru"><img src="https://github.com/Seongho-haru.png" width="100" alt="Seongho-haru GitHub 프로필"></a> | <a href="https://github.com/anstjdghdyd-maker"><img src="https://github.com/anstjdghdyd-maker.png" width="100" alt="anstjdghdyd-maker GitHub 프로필"></a> | <a href="https://github.com/masquerade0425-hash"><img src="https://github.com/masquerade0425-hash.png" width="100" alt="masquerade0425-hash GitHub 프로필"></a> | <a href="https://github.com/kyo-135"><img src="https://github.com/kyo-135.png" width="100" alt="kyo-135 GitHub 프로필"></a> | <a href="https://github.com/yerin816"><img src="https://github.com/yerin816.png" width="100" alt="yerin816 GitHub 프로필"></a> |
|:---:|:---:|:---:|:---:|:---:|
| [@Seongho-haru](https://github.com/Seongho-haru) | [@anstjdghdyd-maker](https://github.com/anstjdghdyd-maker) | [@masquerade0425-hash](https://github.com/masquerade0425-hash) | [@kyo-135](https://github.com/kyo-135) | [@yerin816](https://github.com/yerin816) |

## 2. 프로젝트 개요

### 2.1 어떤 서비스인가요?

STORYFORK는 작가와 독자가 함께 이야기를 확장하는 창작 플랫폼입니다.
작가는 세계관과 등장인물을 설정 카드로 정리하고 AI와 함께 회차를 집필합니다.
독자는 허용된 원작의 특정 회차에서 이야기를 분기(Fork)해 자기만의 전개를 쓰거나, 다음 회차 전개에 투표·제안합니다.
AI는 창작 방향을 대신 확정하지 않고 **제안만** 하며, 원고·설정을 바꾸는 작업은 작가가 승인한 것만 반영합니다.

기획 기준은 **「SKN34 4Team 프로젝트 기획서」 v2.0**([PDF](<docs/deliverables/SKN34-final-4Team_기획서.pdf>))이며,
구현 정책은 [결정 기록](docs/design/decisions.md#결정-목록)(DEC-01~64)을 따릅니다.
이번 프로젝트의 목표는 상용 서비스가 아니라 **빠른 완성과 시연**입니다.

![STORYFORK 서비스 구성 — 독자·작가·운영자가 웹 플랫폼을 이용하고, AI 서비스가 허용 범위의 데이터만 읽어 결과를 제안합니다.](docs/deliverables/plan/assets/fig05-architecture.png)

### 2.2 해결하려는 문제

| 사용자가 겪는 문제 | STORYFORK의 해결 방법 |
|---|---|
| 원작의 다른 전개를 상상해도 원작 맥락을 유지하며 직접 써 보기 어려움 | 허용된 기준 회차에서 Fork하고, 그 회차까지 공개된 세계관을 이어받아 독립 작품으로 집필 |
| 장편의 세계관·인물·관계가 흩어져 일관성을 유지하기 어려움 | 설정 카드 위키, 카드별 공개 회차, **회차별 인물 관계**, 원고 불변 버전·체크포인트 |
| 기존 원고를 가진 작가가 설정집을 처음부터 다시 만들어야 함 | 원고를 올리거나 발행하면 AI가 인물·장소·사건 카드와 관계를 자동으로 적재 |
| AI가 원고를 덮어쓰거나 비공개 설정·미발행 원고가 섞일 우려 | 작가 권한 안의 최소 문맥만 AI에 전달하고, 쓰기는 모두 승인 카드를 거쳐 반영 |
| 인물이 모르는 사실까지 말하는 AI 롤플레이 | NovelBrain이 기준 회차·인물 시점에 맞는 기억만 골라 시뮬레이션에 전달 |
| 독자 피드백을 분류·응대하는 작가의 부담 | 댓글을 AI가 피드백 항목·긍부정으로 분석해 집계, 독자가 유형을 고른 제보·수정 제안을 피드백함에서 처리 |

## 3. 주요 기능과 사용 흐름

### 3.1 작가는 이렇게 이용합니다

1. **세계관 만들기** — 새로 만들거나 기존 원고를 올리면 AI 전처리가 설정 카드·관계를 자동으로 적재합니다.
2. **설정 정리** — 카드마다 카테고리·태그와 'N화부터 공개'를 정하고, 관계도에서 회차별 관계를 기록합니다. AI 설정집 검토로 모순·빠진 정보를 확인합니다.
3. **집필** — 집필실에서 직접 쓰거나 AI 채팅으로 질문·이어쓰기·부분 수정·원고 검수·인물 시뮬레이션을 요청하고, 제안 카드를 승인해 초안에 반영합니다.
4. **발행·연재** — 저장본을 골라 발행합니다. AI 자율 연재를 켜면 정한 요일·시각에 독자 투표를 반영한 다음 회차가 생성·검수·발행됩니다.

![세계관 생성 및 관리 — 설정 카드, 회차별 관계도, AI 설정 검토, 원고로 세계관 만들기, 공개 카드 가져오기](docs/deliverables/plan/assets/fig07-world.png)

### 3.2 독자는 이렇게 이용합니다

1. **읽기** — 홈·랭킹·검색에서 작품을 찾고, 읽은 회차까지 공개된 설정만 독자 설정 위키로 확인합니다.
2. **반응·피드백** — 좋아요·관심·댓글을 남기고, 문장을 골라 제보(오류·질문·제안)나 수정 제안을 보냅니다.
3. **Fork 창작** — 세계관이 연결되고 Fork가 허용된 원작의 기준 회차에서 새 작품을 만들어 이어 씁니다.
4. **연재 참여** — 자율 연재 작품에서 다음 전개 선택지에 투표하고 의견 글·시뮬레이션 미리보기를 냅니다.

![Fork 기반 스토리 분기 및 독립 창작 — 기준 회차까지의 세계관·인물 상태를 이어받고, 처음 설정을 수정하면 독립합니다.](docs/deliverables/plan/assets/fig11-fork.png)

### 3.3 운영자는 이렇게 관리합니다

관리자 화면(`/admin`)에서 대시보드·퍼널 지표, 회원·작품·세계관·댓글 조치, 신고·소명, 제보·문의, 공지·이벤트, 장르, 크레딧 지급·회수를 처리합니다.
LLM Ops 메뉴에서는 Langfuse에 기록된 AI 실행을 파이프라인·에이전트별로 보고 프롬프트 버전을 평가·승격합니다([8장](#8-llmops-평가운영)).

### 3.4 기능별 상세 설명

| 기능 | 현재 구현 |
|---|---|
| **회원·인증** | 이메일 인증 가입, 로그인·refresh 세션·기기별 로그아웃, 비밀번호 재설정, 이메일·닉네임 변경, 탈퇴 요청·유예·익명화를 제공합니다. [Core](backend/core-service/README.md) |
| **알림** | 알림함·묶어 보기·수신 설정과 SSE 변경 신호를 제공하며, 같은 계정의 여러 탭은 대표 탭 하나만 연결합니다. 모바일 앱은 로컬 알림, Android는 FCM 푸시를 받습니다. [모바일](mobile/README.md) |
| **크레딧** | 잔액·지급·사용·소멸 내역, Content용 예약·정산·해제 내부 API, 운영자 수동 지급·회수를 제공합니다. AI 사용량은 1 크레딧 = 1,000 토큰으로 정산합니다. 실결제·구독은 구현하지 않았습니다. [크레딧 계약](docs/design/credit-ledger-contract.md) |
| **세계관·설정 카드** | 세계관 CRUD·공개, 카드 초안·확정 버전·카드 되돌리기, 카드별 'N화부터 공개' 또는 '작가 전용'(DEC-53), 인물 문서 IDENTITY·SOUL·GOAL·회차 기억(DEC-47), 본문 카드 링크, 다른 세계관의 공개 카드 가져오기, 세계관-소설 1:1 연결, 표지·첨부를 제공합니다. [공개 세계관 계약](docs/design/public-world-contract.md) |
| **인물 관계** | Neo4j에 관계를 회차별 연결로 기록하고 N화 시점 관계를 조회합니다(DEC-51). 관계도, 「동일 인물」 관계, 독자 위키의 관계 문단·변화 이력을 제공합니다. 관계 이력 복원은 제외했습니다. [WorldStudio 스키마](docs/design/worldstudio-independent-schema.md#회차별-관계--dec-51) |
| **작품·회차·발행** | 작품 CRUD(소프트 삭제), 회차 원고 자동저장·불변 버전·체크포인트·복원, 저장본 선택 발행, 기본 서식 편집기(DEC-48), TXT·EPUB 가져오기·내보내기, 플롯·장면 계획을 제공합니다. [Content](backend/content-service/README.md) |
| **Fork** | 공개·허용 기준 회차에서 Fork를 만들고 기준 회차·버전을 보존합니다. 세계관은 최초 수정 전까지 원작을 따르고 수정하면 독립합니다. 독립 뒤 원작 변경 반영은 범위에서 제외했습니다(DEC-34). [Fork 정합성 계약](docs/design/fork-integrity-contract.md) |
| **독서·탐색** | 공개 열람, 독자 설정 위키, 작품·원고 검색(Elasticsearch), 랭킹·인기 추이, 댓글·좋아요·관심, 공유를 제공합니다. 개인 맞춤 추천은 구현하지 않았습니다. |
| **피드백** | 독자가 유형을 고른 제보·수정 제안을 작가 피드백함에서 답변·승인·거절·보류합니다. 댓글은 AI가 참고용으로 분석해 작가 화면에 집계하고 자동 숨김·삭제는 하지 않습니다(DEC-62). AI 응대 초안은 MVP 이후입니다. |
| **집필 AI** | 집필실·세계관 화면의 AI 채팅이 작품 Q&A·집필·원고 검수·세계관 검토·조사·심의 등급·인물 시뮬레이션을 처리하고, 원고·설정·계획 변경은 승인 카드로 반영합니다. [7장](#7-주요-ai-기능의-처리-흐름) |
| **AI 자율 연재** | 소유자가 요일·시각·방향을 정하면, 독자 투표·의견을 종합해 인물 시뮬레이션 → 집필 → 검수를 거친 다음 회차를 자동 발행하고 실행 기록을 남깁니다. [자율 연재 계약](docs/design/ai-serial-contract.md) |
| **운영·LLMOps** | 공지·이벤트·문의/답변, 신고·소명·조치, 회원·작품·댓글 조치, 장르·관리자 권한·활동 기록, 대시보드·퍼널과 Langfuse 기반 추적·프롬프트 버전·회귀 평가·자동 개선을 제공합니다. [Operations](backend/operations-service/README.md) |

미구현 항목을 포함한 세부 완료 여부는 [개발 기능표](docs/feature-roadmap.md)(✅ = PR 병합 + 최신 `Required CI` 성공)를 기준으로 합니다.

## 4. 기술 스택

| 영역 | 적용 기술 |
|---|---|
| 구현 언어 | Kotlin 2.4, TypeScript 6, Python 3.11+ |
| 웹 프론트엔드 | React 19, Vite 8, Tailwind CSS 4, React Router, Redux Toolkit, Awilix, Zod, Toast UI Editor 3, react-force-graph-2d, Recharts |
| 모바일 | Expo·React Native WebView 셸, expo-notifications, Android FCM(AWS SNS) |
| 업무 API (Core·Content·Operations) | Spring Boot 4.1, JDK 21, Spring Security(OAuth2 Resource Server·JWT), Spring Data JPA, Flyway |
| AI API·Agent | FastAPI, LangChain `create_agent`·미들웨어, LangGraph, langchain-openai(Responses API), OpenAI `gpt-6-luna`·`gpt-6.1-terra`, Celery |
| 검색·ML | Elasticsearch 9(원고 색인·BM25), E5 임베딩, ONNX Runtime(댓글 피드백 분류) |
| LLMOps·평가 | self-host Langfuse 4(ClickHouse·Redis), Ragas, DeepEval, GEPA |
| 데이터 저장 | PostgreSQL 17, Neo4j 5.26(회차별 관계), S3 호환 object storage(로컬 MinIO) |
| 메시징·메일 | RabbitMQ 4.1(Celery 브로커·알림 사건), SMTP(로컬 Mailpit, 시연 SES) |
| 실행·배포 | Docker Compose, nginx, GHCR, AWS EC2·RDS·S3·CloudFront |
| 검증 | GitHub Actions, Vitest, JUnit(Gradle), pytest |
| 패키지 관리 | pnpm 11, Gradle, uv |

버전 기준은 [Frontend](frontend/package.json), [Core](backend/core-service/build.gradle), [Content](backend/content-service/build.gradle), [AI](backend/ai-service/pyproject.toml)와 각 잠금 파일, [Compose](infrastructure/docker-compose.local.yaml)입니다.

## 5. 시스템 아키텍처

STORYFORK는 **회원·콘텐츠·운영·AI**를 독립 서비스로 나누고([DEC-41](docs/design/service-boundaries.md)), HTTP API와 Celery 큐로 연결합니다.
Frontend는 TypeScript **Clean Architecture·MVVM**, 백엔드는 **기능 중심 레이어드 구조**이며 Agent 역할마다 서버를 만들지 않습니다.

### 5.1 서비스 연결

```mermaid
flowchart LR
    U[브라우저 · 모바일 WebView] --> W["web · nginx<br/>단일 공개 진입점 /api"]
    W -- "/api/v1/works · world-studios · public/*" --> C["Content :8081"]
    W -- "/api/v1/operations/*" --> P["Operations :8082"]
    W -- "나머지 /api" --> R["Core :8080"]
    C -- "인증 확인 · 크레딧" --> R
    P -- "내부 API" --> R
    P -- "내부 API" --> C
    C -- "생성·검수 요청" --> A["AI :8000<br/>(내부 전용)"]
    A -- "Content MCP<br/>(사용자 권한)" --> C
    A -. "Celery" .-> Q[(RabbitMQ)]
    Q -.-> AW["ai-worker · ai-jobs-worker<br/>image-worker"]
    A -.-> O[(OpenAI)]
    A -.-> LF[(Langfuse)]
    P -- "Public API" --> LF
    R -.-> PG[(PostgreSQL)]
    C -.-> PG
    P -.-> PG
    C -.-> N[(Neo4j)]
    C -.-> ES[(Elasticsearch)]
    C -.-> S[(MinIO / S3)]
    R -.-> M[(SMTP)]
```

실선은 서비스 호출, 점선은 저장소·큐·외부 접근입니다. 브라우저는 AI·DB·외부 모델을 직접 호출하지 않으며 OpenAI 키는 AI 런타임에만 전달합니다.

| 구성 | 소유 업무 |
|---|---|
| Frontend (`frontend/`) | 독자·작가·관리자 화면. `View → ViewModel → UseCase → Repository → HTTP API`, 공개 `/api`만 호출 |
| Core (`core-service`) | 회원·인증·세션·크레딧·회원 알림·Android 푸시, 서비스 간 인증 확인 |
| Content (`content-service`) | 작품·세계관(WorldStudio)·회차·원고·버전·Fork·발행·독서·검색·피드백·첨부, 콘텐츠 인가, 자율 연재 일정, Content MCP 창구(DEC-49) |
| Operations (`operations-service`) | 공지·이벤트·문의·신고·소명·관리자·감사·작업 감시·LLMOps 화면 API. 실제 조치는 소유 서비스에 요청 |
| AI (`ai-service`) | 허용 문맥에서 생성·검수·시뮬레이션·전처리·평가 결과만 반환. 정본 수정·권한·발행·정산은 판단하지 않음 |

상세 흐름은 [아키텍처](docs/architecture.md), 소유권·DB·통신은 [서비스 구조](docs/design/service-boundaries.md)를 참고하세요.

### 5.2 실행 환경

| 구성 | 사용 이미지·데이터 | 갱신 |
|---|---|---|
| **로컬** (`compose.yaml`) | 소스 빌드한 앱 + PostgreSQL·Neo4j·Elasticsearch·RabbitMQ·MinIO·Mailpit·Langfuse | 개발자 수동 |
| **개발 서버** (`docker-compose.dev.yaml`) | GHCR `:develop` 이미지, 내부 PostgreSQL·Mailpit | develop CI 성공 뒤 CD |
| **시연 서버** (`prod` + `demo`) | GHCR `:main` 이미지, 외부 RDS, EC2 안의 Neo4j·RabbitMQ·Elasticsearch·MinIO. 프런트는 S3 + CloudFront이고 `/api/*`만 EC2로 보냄 | main CI 성공 뒤 CD |
| **운영** (`docker-compose.prod.yaml`) | `:main` 이미지, 서비스별 외부 PostgreSQL·SMTP | 설정 준비만 |

TLS·운영 수용 검증은 범위 밖입니다. [개발·실행·검증 안내](docs/development.md) · [인프라·시연 서버 안내](infrastructure/README.md#시연-서버-919)

## 6. ERD와 데이터 소유권

### 6.1 서비스 경계와 데이터 소유권

| 서비스 | 사용 저장소·관리 범위 |
|---|---|
| [Core](backend/core-service/README.md) | PostgreSQL — 회원·세션·인증 challenge·탈퇴·알림·크레딧 장부·푸시 기기 |
| [Content](backend/content-service/README.md) | PostgreSQL — 작품·회차·원고 버전·발행·Fork·댓글·제보·플롯 계획·자율 연재·댓글 분석 결과, 세계관 카드 원문·버전<br>Neo4j — 회차별 인물 관계<br>MinIO·S3 — 첨부·표지·회차 이미지 파일<br>Elasticsearch — 발행 원고 색인 |
| [Operations](backend/operations-service/README.md) | PostgreSQL `operations` schema — 공지·이벤트·문의·신고·관리자 권한·활동 기록·작업 실행 기록 |
| [AI](backend/ai-service/README.md) | PostgreSQL `storyfork_ai` — 오케스트레이션 체크포인트<br>Langfuse — 추적·프롬프트 버전·평가 세트·평가 Run |

각 서비스는 자기 Flyway 이력만 소유하고 다른 서비스 DB에 직접 접근하지 않습니다. local/dev는 PostgreSQL 한 인스턴스에 서비스별 DB를 두고, 시연 서버는 기존 RDS `storyfork` DB를 공유합니다. `pg_git`은 쓰지 않습니다.

### 6.2 회차별 관계 — PostgreSQL + Neo4j

카드 원문·버전·소유권은 PostgreSQL, 관계 내용은 Neo4j 하나만 정본입니다(관계를 PG에 이중 저장하지 않음).
관계가 바뀐 회차마다 두 카드 사이에 연결을 하나씩 추가하고, **N화 시점의 관계는 관계마다 N화 이하에서 가장 최근 연결**입니다(DEC-51).
독자 화면·Fork·AI 문맥은 이 규칙으로 기준 회차 뒤의 관계를 보지 않습니다.

- [ERD 문서 목차](docs/design/erd/README.md) — 요구사항 기준 논리 후보와 업무 영역별 부분 ERD(전체 모델이 구현된 것은 아님)
- [콘텐츠 물리 대응](docs/content-erd-migration.md) · [WorldStudio 스키마](docs/design/worldstudio-independent-schema.md) · [DB 설계문서(PDF)](<docs/deliverables/SKN34-final-4Team_DB설계문서.pdf>)

## 7. 주요 AI 기능의 처리 흐름

### 7.1 집필 AI — 다중 에이전트

총괄(메인) 에이전트가 작가 요청을 이해하고 업무별 전문 Agent를 불러 결과를 종합합니다. 원고·설정을 바꾸는 작업은 제안 카드로 보여 주고, 작가가 승인한 것만 반영합니다.

![다중 AI 에이전트 구조 — 요청 확인(Decision Guard) → 총괄 AI → 전문 AI → 제안 카드 → 승인한 것만 반영](docs/deliverables/plan/assets/fig09-agents.png)

```mermaid
sequenceDiagram
    actor 작가
    participant Web
    participant Content
    participant AI as AI Service
    작가->>Web: 요청 + 보고 있는 화면(page)
    Web->>Content: 집필 AI 요청 (Bearer·CSRF)
    Content->>Content: 권한·기준 회차 확인, 허용 문맥 구성
    Content->>AI: 오케스트레이션 실행 (내부 토큰, SSE)
    AI->>AI: Decision Guard → 메인 에이전트 → ask_* 업무 Agent
    AI->>Content: Content MCP 읽기 (작가 권한)
    AI-->>Web: 진행 단계 · 제안 · 승인 카드
    작가->>Web: 승인 (일부 선택 · 고쳐서 승인 가능)
    AI->>Content: Content MCP 쓰기 (작가 권한)
    Content-->>Web: 초안 · 설정 · 계획 반영
```

| 단계 | 하는 일 |
|---|---|
| Decision Guard | 프롬프트 인젝션·민감정보·유해 범주만 거절하고 필요한 기능을 판정합니다(DEC-60). |
| 메인 에이전트 | 업무 Agent(`ask_*`)를 부르고, 기능에 맞지 않는 간단한 작업은 Content MCP 도구 10개(읽기 6 자동·쓰기 4 승인 후)로 직접 처리합니다(DEC-59). |
| 업무 Agent | 작품 Q&A·Writing(기획·집필·부분 수정)·Manuscript Review·World(검토·보강)·Research(웹·플랫폼)·Rating(심의 등급)·인물 시뮬레이션 |
| 실패 처리 | 일시 장애·출력 문제는 정해진 한 번만 다시 시도하고, 그 뒤 실패는 사유와 함께 그대로 보입니다(DEC-61). |

[집필 AI 실행 아키텍처](docs/writing-ai-architecture/02-ai-architecture.md) · [AI Service 구현 경계](backend/ai-service/docs/agent-structure.md)

### 7.2 NovelBrain — 세계관 기억 검색

적재된 세계관·원고를 스냅샷으로 받아 **기준 회차와 인물 시점에 맞는 근거만** 골라 AI 기능에 전달하는 공용 검색 모듈입니다.
시점 필터 뒤 BM25와 카드·관계 E5 벡터 순위를 RRF로 합칩니다(DEC-63·64).

![NovelBrain 세계관 기억 검색 — 적재 → 스냅샷 → 시점 필터·BM25·E5·RRF → 인물 시뮬레이션 회상·작가 검색](docs/deliverables/plan/assets/fig06-novelbrain.png)

[NovelBrain 한눈에 보기](docs/evaluation/novelbrain-overview.md) · [검색 품질 평가](docs/evaluation/retrieval.md) · [인물 시뮬레이션·NovelBrain 계약](docs/design/character-simulation-contract.md)

### 7.3 인물 시뮬레이션

작가가 사건·장소·등장 인물을 고르면 진행자가 매 턴 다음 화자와 서술 방식을 정하고, 각 인물은 성격·목표·그 시점에 아는 기억만으로 행동합니다.
결과는 설정에 자동 반영하지 않고 작가가 고른 결과만 집필 재료로 이어집니다.

![다중 에이전트 인물 시뮬레이션 — 상황 설정 → 진행자 턴 결정 → 인물 행동·대사 → 결과 검토 → 고른 결과만 집필에 활용](docs/deliverables/plan/assets/fig10-simulation.png)

[시뮬레이션 평가](docs/evaluation/simulation-original.md)

### 7.4 비동기 AI 작업

| 작업 | 실행 | 결과 |
|---|---|---|
| 회차 원고 전처리 (DEC-50) | 원고 업로드·발행 시 `ai-worker` Celery 큐, 작업 동시 실행·작업당 회차 최대 4개 병렬 | Content 내부 콜백으로 카드·관계 자동 적재, 작가가 이후 수정 |
| AI 자율 연재 | Content 일정 → 투표 종합 → 인물 시뮬레이션 → 집필(최소 4,000자) → 검수 | 검수 통과 회차 자동 발행, 크레딧 차감 |
| 댓글 피드백 분석 (DEC-62) | Content 워커 → AI ONNX 모델(이진 판정 → 항목 → 긍부정) | 작품·회차별 집계, 작가 참고용 |
| 이미지 생성 | `image-worker` 큐 | 표지·일러스트 후보 |
| 회귀 평가·프롬프트 자동 개선 | `ai-jobs-worker` jobs 큐 | Langfuse 평가 Run, 라벨 없는 새 프롬프트 버전 |

![독자 피드백 분석 — 독자 제보·수정 제안, 작가 피드백함, 댓글 AI 분류(작가 참고용·자동 조치 없음)](docs/deliverables/plan/assets/fig13-feedback.png)

[원고 전처리 계약](docs/design/manuscript-preprocessing-contract.md) · [자율 연재 계약](docs/design/ai-serial-contract.md) · [이미지 생성 계약](docs/design/image-generation-contract.md)

## 8. LLMOps 평가·운영

**프롬프트나 모델을 바꿨을 때 품질이 좋아졌는지 확인하고, 실제 AI 실행을 추적하는 관리자 기능**입니다.
정본은 self-host Langfuse이며, 관리자는 Langfuse 웹에 들어가지 않고 운영 화면이 Langfuse Public API로 통합합니다(DEC-55).

| 도구 | 담당하는 일 | 확인할 수 있는 결과 |
|---|---|---|
| **Langfuse** | 요청 하나 = trace 하나로 모델 호출·도구·단계 기록, 프롬프트 버전 관리, 평가 세트·Run 저장 | 모델·지연·토큰·오류, 노드별 입력·출력 |
| **Ragas** | Q&A 세트의 faithfulness·context precision 채점 | Run별 지표 평균 |
| **DeepEval GEval** | 항목별 기준으로 생성 결과 채점, 비공개 정보 누설 판정 | 지표 평균·통과 여부 |
| **GEPA** | 시뮬레이션·추출 지시문의 새 버전 자동 생성 | 시드보다 나은 후보만 라벨 없이 저장 |
| **Celery jobs 큐** | 평가·자동 개선·운영 정기 작업을 요청 밖에서 실행 | 작업 실행 기록 |

새 프롬프트는 `seed` 버전으로 올라가고, 관리자가 회귀 평가(기준 Run 평균 − 허용 오차 이상)를 확인한 뒤 `production`으로 승격합니다.

![LLM Ops · 프롬프트·평가 — 집필 AI 요청부터 Decision Guard·메인 에이전트·업무 Agent·Content MCP 도구까지 노드별 실행 건수와 오류](docs/deliverables/llm-web-app/assets/llmops-pipeline.jpg)

[운영 LLMOps 계약](docs/design/operations-llmops-contract.md) · [AI 파이프라인 화면 계약](docs/design/operations-ai-pipeline-contract.md) · [프롬프트 자동 개선 평가](docs/evaluation/prompt-optimization.md)

## 9. 웹 수행 결과

시연 서버 데이터로 촬영한 실제 화면입니다. 시연 영상은 용량이 커서 [Drive](https://drive.google.com/file/d/1wUPTyXFCQdynlYYfNwHFk6zvrYvEuAHw/view)에 둡니다.

### 9.1 집필실 AI 제안·초안 반영

AI 채팅으로 이어쓰기를 요청하면 원고 영역에 지금 초안과 반영 후를 나란히 보여 주고, 작가가 `초안에 반영`을 눌러야 바뀝니다.

![집필실 — AI 채팅 요청, 초안 반영 제안 비교, 버전 그래프](docs/deliverables/llm-web-app/assets/studio-ai-proposal.jpg)

### 9.2 인물 시뮬레이션

![인물 시뮬레이션 진행 화면](docs/deliverables/llm-web-app/assets/simulation-stage.jpg)

### 9.3 세계관 설정 카드와 AI 설정집 검토

![세계관 설정 카드 편집](docs/deliverables/llm-web-app/assets/world-card-editor.jpg)

저장한 카드를 AI가 읽고 설정끼리의 모순, 인물 문서의 역할, 빠진 정보를 지적합니다. 비용 동의 뒤에만 실행합니다.

![설정집 AI 검토와 AI 후보 검토](docs/deliverables/llm-web-app/assets/world-ai-review.jpg)

### 9.4 작품 상세

![작품 상세 화면](docs/deliverables/llm-web-app/assets/work-detail.jpg)

### 9.5 관리자 서비스 지표

독자 이어 읽기, Fork 생성·발행, AI 제안 채택률, 회차당 반응을 시연 데이터로 집계한 화면입니다. 실서비스 지표가 아닙니다.

![관리자 서비스 지표](docs/deliverables/llm-web-app/assets/service-metrics.jpg)

화면별 설명은 [LLM 연동 웹 애플리케이션 문서(PDF)](<docs/deliverables/SKN34-final-4Team_LLM연동웹애플리케이션.pdf>)에 있습니다.

## 10. 저장소 구성

```text
SKN34-FINAL-4TEAM/
├─ frontend/                 React 웹 (독자·작가·관리자 화면)
├─ mobile/                   Expo 모바일 셸 (WebView + 알림)
├─ backend/
│  ├─ core-service/          Core: 회원·인증·세션·크레딧·알림
│  ├─ content-service/       Content: 작품·세계관·회차·Fork·독서·피드백·자율 연재·MCP
│  ├─ operations-service/    운영: 공지·이벤트·문의·신고·관리자·LLMOps
│  └─ ai-service/            AI: 집필 AI·시뮬레이션·전처리·평가 (FastAPI + Celery 워커)
├─ infrastructure/           Compose(local·dev·prod·demo·langfuse)·nginx·샘플 데이터·CI 선택기·HTTP 시스템 테스트
├─ docs/                     설계·결정·ERD·유스케이스·평가·검증·산출물
├─ .github/workflows/        CI(ci.yml)·이미지 게시/배포(publish-images.yml)·모바일(mobile-cd.yml)
└─ compose.yaml              로컬 통합 실행 진입점
```

### 빠른 시작

Docker와 Compose v2.24.4 이상이 필요합니다. 실제 `.env`가 이미 있으면 덮어쓰지 마세요.

```bash
cp -n .env.example .env       # DB 자격증명·JWT 키·서비스 토큰·LANGFUSE_*·OPENAI_API_KEY를 직접 설정
docker compose up -d --build  # http://127.0.0.1:5173
docker compose down           # DB volume은 보존
```

필수 변수, 포트, 네이티브 실행, 로컬 단위 테스트와 CI 구성은 [개발·실행·검증 안내](docs/development.md)와 [인프라 안내](infrastructure/README.md#시작과-설정)를 따릅니다.

## 11. 문서 안내

| 보고 싶은 내용 | 문서 |
|---|---|
| 전체 문서 목록 | [docs 문서 안내](docs/README.md) |
| 제출 산출물 | [산출물 안내](docs/deliverables/README.md) · [기획서](<docs/deliverables/SKN34-final-4Team_기획서.pdf>) · [요구사항 정의서](<docs/deliverables/SKN34-final-4Team_요구사항정의서.xlsx>)([기능 ID 색인](docs/requirements.md)) · [최종발표](<docs/deliverables/STORYFORK_최종발표.pdf>) |
| 개발 현황 | [개발 기능표](docs/feature-roadmap.md) |
| 설계·결정 | [결정 기록](docs/design/decisions.md) · [서비스 구조(DEC-41)](docs/design/service-boundaries.md) · [MVP 설계](docs/design/design.md) · [아키텍처](docs/architecture.md) · [ERD](docs/design/erd/README.md) |
| 집필 AI·평가 | [집필 AI 설계](docs/writing-ai-architecture/02-ai-architecture.md) · [인물 시뮬레이션 계약](docs/design/character-simulation-contract.md) · [NovelBrain 요약](docs/evaluation/novelbrain-overview.md) · [검색 평가](docs/evaluation/retrieval.md) |
| 유스케이스·화면 | [유스케이스](docs/usecase.md) · [유스케이스 명세](docs/usecase-spec/README.md) · [보조 다이어그램](docs/diagrams/README.md) |
| 실행·검증 | [개발·실행·검증 안내](docs/development.md) · [인프라 안내](infrastructure/README.md) |
| 서비스별 | [Frontend](frontend/README.md) · [Core](backend/core-service/README.md) · [Content](backend/content-service/README.md) · [운영](backend/operations-service/README.md) · [AI](backend/ai-service/README.md) · [모바일](mobile/README.md) |
| 구현 규칙 | [공통 구현 지침](AGENTS.md) |

각 평가·검증 문서는 작성 날짜와 대상 데이터·모델을 함께 확인하세요. 시연 데이터 지표나 과거 모델의 평가 결과를 현재 실서비스 품질로 해석하지 않습니다.
