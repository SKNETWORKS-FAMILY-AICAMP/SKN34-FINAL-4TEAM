# STORYFORK 개발·실행·검증 안내

[메인 README](../README.md) · [문서 목록](README.md) · [인프라 안내](../infrastructure/README.md)

로컬 실행, 네이티브·모바일 실행, 로컬 단위 테스트와 CI 구성, 에이전트 훅을 정리합니다.
제품 소개·아키텍처 요약은 [README](../README.md), 구현 규칙은 [AGENTS.md](../AGENTS.md), 서버 구성·환경 변수 전체는 [인프라 안내](../infrastructure/README.md)를 봅니다.

## 한눈에 보기

| 하고 싶은 일 | 방법 | 자세히 |
|---|---|---|
| 전체 스택을 로컬에서 띄우기 | `docker compose up -d --build` (저장소 루트) | [빠른 시작](#빠른-시작) |
| 코드 수정 후 hot reload | 서비스별 네이티브 명령 | [네이티브 실행](#네이티브-실행) |
| 모바일 앱 실행 | `mobile/`에서 Expo 개발 빌드 | [모바일 앱](#모바일-앱) |
| 변경을 검증 | 변경 범위의 단위 테스트만 로컬 실행, 나머지는 CI | [검증](#검증) |
| 서버 배포 | develop·main CI 성공 뒤 CD가 자동 배포 | [인프라 안내](../infrastructure/README.md#ci--cd-publish--deploy) |

| 환경 | Compose 조합 | 앱 이미지 | DB·SMTP |
|---|---|---|---|
| local | 루트 `compose.yaml` (base + local + Langfuse) | 소스 빌드 | 내부 PostgreSQL·Mailpit |
| dev | base + `docker-compose.dev.yaml` | GHCR `:develop` | 내부 PostgreSQL·Mailpit (로컬과 격리된 volume) |
| prod | base + `docker-compose.prod.yaml` | GHCR `:main` | 외부 PostgreSQL·SMTP |
| demo | base + prod + `docker-compose.demo.yaml` | GHCR `:main` | 외부 RDS·SES |

## 빠른 시작

**준비물**: Docker daemon, Compose v2.24.4 이상(`include`·CI의 `!override` 지원).

1. `cp -n .env.example .env`로 루트 설정을 준비합니다. 실제 `.env`가 이미 있으면 덮어쓰지 않습니다.
2. 예시 파일에는 DB 비밀번호·JWT 서명 키가 없으므로 그대로는 기동할 수 없습니다. 빈 DB 자격증명·JWT 키를 직접 채웁니다.
3. 아래 필수값도 채웁니다.

| 값 | 용도 |
|---|---|
| `AUTH_PUBLIC_ORIGIN` | 실제 web 주소와 맞춤(기본 `http://127.0.0.1:5173`) |
| `CONTENT_CORE_AUTH_TOKEN` | Core/Content 사이 별도 자격([콘텐츠 설정](content-integration.md#인증과-실행)) |
| `INTERNAL_TOKEN` | Content/AI 생성 호출 자격 |
| `NEO4J_PASSWORD`, `CORE_RABBITMQ_PASSWORD` | WorldStudio(Neo4j)·알림 사건(RabbitMQ) |
| `LANGFUSE_*` | Langfuse(LLMOps). 이름은 `.env.example` 참고, 절차는 [인프라 문서](../infrastructure/README.md#로컬에서-켜기) |
| `AI_CHECKPOINT_DATABASE_URL` | 집필 AI 대화(채팅·HITL)용 전용 DB `storyfork_ai`(예시는 `.env.example`) |

```bash
# 저장소 루트: .env 자동 로드, 로컬 소스에서 runtime 이미지 빌드
docker compose up -d --build
# http://127.0.0.1:5173
# 이 로컬 프로젝트만 종료하며 DB volume은 보존
docker compose down
```

루트 [`compose.yaml`](../compose.yaml)이 공통 base와 [`docker-compose.local.yaml`](../infrastructure/docker-compose.local.yaml), Langfuse 파일을 native `include`로 재사용합니다.
`storyfork-local` 프로젝트의 `storyfork-local_core-postgres` volume을 쓰며 과거 `storyfork-dev`·배포 DB/volume은 재사용하지 않습니다.

### 항상 함께 뜨는 구성 요소

기능 플래그·compose profile 없이 local·개발 배포에서 항상 함께 뜹니다.

| 구성 요소 | 비고 |
|---|---|
| WorldStudio(Neo4j) | schema는 Content 시작 시 Flyway가 적용. 관계 계약은 [현재 관계 계약](design/worldstudio-independent-schema.md#현재-관계-mvp-계약--132) |
| 알림 사건(RabbitMQ) | `CORE_RABBITMQ_PASSWORD` 필요 |
| 원고 색인(Elasticsearch) | 끄는 플래그 없음. Content가 healthy를 기다림. 원고 Q&A와 AI 자율 연재의 관련 장면 검색이 사용. 호스트 포트 9200([인프라 문서](../infrastructure/README.md#원고-색인용-elasticsearch-56-항상-켬)) |
| Langfuse(LLMOps) | PostgreSQL·MinIO는 앱 스택 것(`langfuse` DB, 첨부 버킷의 `langfuse/` 접두어). 웹 화면 포트는 열지 않음 |

첫 시작은 Elasticsearch·Langfuse 이미지를 받고 인덱스·마이그레이션을 만드느라 몇 분 더 걸립니다.

### 주의사항

- 기존 `COMPOSE_FILE`·`COMPOSE_PROJECT_NAME` override가 있으면 다른 프로젝트를 가리키지 않는지 먼저 확인합니다.
- **새 Content 이력은 개발용 fresh 전용**입니다. 기존 history에 바로 배포하지 않으며, 대상·보존/복구 범위 승인 전 실제 DB/volume을 지우지 않습니다.
- Health 확인에는 `OPENAI_API_KEY`가 필요하지 않습니다.
- `AI_CHECKPOINT_DATABASE_URL`은 Core·Content의 `storyfork`가 아닌 `storyfork_ai`로 둡니다. AI가 시작할 때 그 DB가 없으면 만듭니다. 비워 두면 대화 요청만 503이고, `storyfork`로 두면 빈 DB에서 Core가 시작하지 못합니다(#337).
- 5173/8080 등 포트를 기존 프로세스가 쓰고 있으면 시작이 실패합니다. **기존 앱을 임의 중지하지 말고** 포트와 `AUTH_PUBLIC_ORIGIN`을 조정합니다.
- OpenAI 키는 AI 런타임에만 전달하고 VITE/build ARG에는 넣지 않습니다. AI는 내부 전용입니다.
- **소스 빌드는 HMR이 아닙니다.** web은 소스 mount가 없는 nginx 정적 runtime이라 변경 후 다시 build합니다. hot reload는 [네이티브 실행](#네이티브-실행)을 씁니다.

### 로컬 주소와 포트

| loopback 주소 | 용도 | 포트 변수 |
|---|---|---|
| `http://127.0.0.1:5173` | nginx 정적 STORYFORK 화면·동일 origin `/api` | `WEB_PORT` |
| `http://127.0.0.1:5173/api/v1/health` | nginx를 거친 Core Health | |
| `http://127.0.0.1:5173/api/v1/health/ai-service` | Core를 거친 AI Health | |
| `http://127.0.0.1:8080` / `http://127.0.0.1:8081` | 로컬 Core / Content 직접 접근 | `CORE_API_PORT` / `CONTENT_SERVICE_PORT` |
| `127.0.0.1:5432` / `127.0.0.1:1025` | 로컬 PostgreSQL / Mailpit SMTP | `DATABASE_PORT` / `CORE_MAILPIT_SMTP_PORT` |
| `http://127.0.0.1:8025` | 로컬 Mailpit 메일 확인 | `CORE_MAILPIT_WEB_PORT` |

전체 호스트 포트 목록은 [인프라 안내](../infrastructure/README.md#서비스와-진입점)를 봅니다.

**CORS**: web 포트에서 계산하며 `APP_CORS_ALLOWED_ORIGIN`으로 단일 origin을 지정할 수 있습니다.
별도 포트의 Vite로 Compose 백엔드에 붙었을 때 표지 업로드가 403이면 다음을 확인합니다.

- Content가 허용한 origin과 브라우저 접속 주소의 스킴·호스트·포트가 일치하는지
- Core가 발급한 CSRF 헤더와 쿠키가 함께 전송됐는지

### 개발·운영 배포 서버 — 게시 이미지

| 조합 | 프로젝트 | 이미지 | DB·SMTP |
|---|---|---|---|
| base + `infrastructure/docker-compose.dev.yaml` | `storyfork-develop-cd` | `:develop` | 로컬과 같은 내부 PostgreSQL·Mailpit, 프로젝트·DB volume은 로컬과 격리. 소스 build·hot reload 없음 |
| base + `infrastructure/docker-compose.prod.yaml` | `storyfork-production` | `:main` | 사전에 준비한 외부 PostgreSQL·SMTP만 사용. 필수값(local과 같은 변수 이름)이 없으면 설정 검사부터 실패. 로컬 자격증명·DB·Mailpit 재사용 없음, Secure 쿠키 강제 |

- CD는 develop CI 성공 시 `:develop`을 개발 서버(내부 DB 구성)에, main CI 성공 시 `:main`을 시연 서버에 배포합니다.
- 운영 위험: 기본 Auth V4의 공개 비밀번호 샘플 계정이 남아 있습니다.
- 운영 배포 준비 완료 조건(미충족): 샘플 계정 조치, DB 이력/복구 승인, HTTPS ingress, 운영 수용 검증.
- dev의 기존 외부 DB → 내부 fresh DB 데이터 이관은 하지 않습니다.

서버별 변수와 전환 경계는 [인프라 안내](../infrastructure/README.md)를 따릅니다.

### 네이티브 실행

| 서비스 | 런타임 | 기본 포트 | 실행 안내 |
|---|---|---|---|
| Frontend | Node 24·pnpm 11.22 | 5173 | [Frontend README](../frontend/README.md) |
| Core | JDK 21 | 8080 | [Core README](../backend/core-service/README.md) |
| Content | JDK 21 | 8081 | [Content README](../backend/content-service/README.md) |
| Operations | JDK 21 | 8082 | [Operations README](../backend/operations-service/README.md) |
| AI | Python 3.11 이상 3.15 미만, uv | 8000 | [AI README](../backend/ai-service/README.md) |

```bash
(cd frontend && pnpm dev)
(cd backend/core-service && ./gradlew bootRun)
(cd backend/content-service && ./gradlew bootRun)
(cd backend/operations-service && ./gradlew bootRun)
(cd backend/ai-service && uv run --locked --extra manuscript uvicorn app.main:create_app --factory --reload --port 8000)
```

**환경 변수 전달 규칙**

- 설정은 루트 `.env` 한 곳에서 관리합니다(`cp -n .env.example .env`, 기존 파일은 덮어쓰지 않음). 서비스별 `.env`는 만들지 않습니다.
- 위 명령은 루트 `.env`를 자동으로 읽지 않습니다. 자동 전달이 필요하면 Compose를 씁니다.
- 루트 `.env` 전체를 source하지 말고 각 터미널에 필요한 값만 설정합니다.
- 기존 서비스별 `.env.local` 등은 Vite가 따로 읽을 수 있으므로 필요한 값을 루트로 수동 통합합니다.

| 값 | 전달 대상 |
|---|---|
| OpenAI 키 | AI만 |
| Auth/JWT/SMTP, `CREDIT_SIGNUP_TRIAL_AMOUNT`(가입 체험 크레딧 지급량, 기본 0) | Core만 |
| Content DB·S3/생성 설정 | Content만 |
| Operations DB 자격 | Operations만 |
| `OPERATIONS_SERVICE_TOKEN` | Operations와 신뢰하는 호출 서버만. Core/Content 토큰과 재사용하거나 브라우저에 전달하지 않음 |
| `DATABASE_URL` | 프로세스마다 Core `storyfork_core`, Content `storyfork_content`, Operations `storyfork_operation` |

- 네이티브 Core의 AI 기본 주소는 `http://127.0.0.1:8000`, Compose는 `http://ai-service:8000`을 고정 사용합니다.
- [Content](../backend/content-service/README.md)는 loopback 8081의 업무 앱입니다. 콘텐츠/Studio가 모두 비활성이면 DB 없이 시작하고, 활성화에는 DB·Core 인증 설정이 필요합니다.
- [운영](../backend/operations-service/README.md)은 loopback 8082의 독립 CRUD입니다. PostgreSQL 연결과 operations schema 초기화 권한이 필요하며, 기본 빈 서비스 토큰으로는 보호 접근을 허용하지 않습니다.
- nginx/Vite는 브라우저용 운영 경로만 Operations로 연결합니다. 경로 목록은 [인프라 안내의 라우팅](../infrastructure/README.md#서비스와-진입점)을 봅니다.

**AI 임베딩 모델**: 원고 임베딩, 작가 설정·관계 검색, 인물 시뮬레이션의 인물 회상(DEC-64)은 E5 모델을 씁니다.

- `MANUSCRIPT_EMBEDDING_MODEL_DIR`을 `model_qint8_avx512_vnni.onnx`, `tokenizer.json`이 있는 디렉터리로 지정하고 `uv run --locked --extra manuscript`로 실행합니다. Docker 이미지는 모델과 패키지를 포함합니다.
- 모델이 없거나 실행에 실패하면 해당 검색은 오류로 끝납니다.

| 기능 | 모델 사용 시점 |
|---|---|
| 작가 Q&A의 설정·관계 검색 | 설정이 있으면 세계관 크기와 관계없이 |
| 집필·원고 검수·세계관 검토의 설정·관계 검색 | 설정이 예산을 넘을 때만 |
| 인물 회상 | 인물 턴과 인물 시점 나레이션·독백마다 카드·관계 코사인에 사용(전지적 나레이션은 사용 안 함). 모델이 없으면 그 턴이 오류 |

### 모바일 앱

모바일 앱(`mobile/`, Expo·React Native)은 Compose에 포함되지 않고 로컬에서 직접 실행합니다.
앱은 STORYFORK 웹을 WebView로 보이고 알림(웹이 읽은 알림 → 로컬 알림, iOS는 APNs 제외)만 맡습니다.

| 항목 | 내용 |
|---|---|
| 준비물 | Node 22.13+·24.3+·26+(React Native 0.88의 `engines`)와 npm. iOS는 Xcode(시뮬레이터)·CocoaPods, Android는 Android Studio |
| 실행 | `mobile/`에서 `npm install` 뒤 `npx expo run:ios` 또는 `npx expo run:android`로 개발 빌드 |
| 커밋 금지 | Expo가 생성하는 `ios/`·`android/`, `google-services.json`·`GoogleService-Info.plist`·`.env*` |
| 단위 검증 | `(cd mobile && npx tsc --noEmit && npm test)`. `npm test`는 별도 러너 없이 `node --test`(`--experimental-strip-types`, Node 22.13+) |
| Android 원격 알림 | [모바일 README](../mobile/README.md)의 Firebase·SNS 설정으로 검증. `record_android=true`로 CI를 수동 실행하면 Android 에뮬레이터 job이 실제 Core SSE와 로컬 알림을 검증하고 시연 영상을 저장 |

웹 주소(`EXPO_PUBLIC_API_BASE_URL`)·`xcrun simctl push` 방법·결정은 [모바일 README](../mobile/README.md)를 따릅니다.

## 검증

| 위치 | 실행 범위 |
|---|---|
| 로컬 | 변경·영향 범위의 단위 테스트, 설정 구문·계약 검사, `docker compose config --quiet`. 문서는 내용·로컬 링크·`git diff --check` |
| CI | 빌드, 단위, 통합, 선택 HTTP 시스템, 모바일 typecheck·단위 |

단위 통과가 CI 통합·시스템 검증을 대신하지 않습니다. 최신 커밋의 GitHub `Required CI` 성공이 최종 기준입니다.

### 로컬 개발: 변경·영향 범위의 단위 테스트만

- TDD의 Red → Green → Refactor를 선택 단위 테스트로 진행합니다. DB·API·화면 변경도 관련 순수 단위 회귀를 먼저 작성합니다.
- 통합·시스템·브라우저 E2E·전체 suite·빌드는 로컬 완료 조건이 아닙니다. 앱·DB·컨테이너를 검증용으로 띄우지 않습니다.
- Aside는 별도 요청·승인 시에만 쓰며 HTTP 시스템 테스트를 브라우저 E2E로 보고하지 않습니다.

| 대상 | 실행 위치 | 예시 명령 | 자세히 |
|---|---|---|---|
| CI 선택/실행 계약 | 루트 | `python3 -m unittest infrastructure.ci.test_ci.SelectionTest infrastructure.ci.test_content_extraction.ContentExtractionTest -v` | [인프라 안내](../infrastructure/README.md#표준-테스트-프레임워크-직접-실행) |
| Frontend | `frontend/` | `pnpm exec vitest run src/domain/__tests__/LibraryUseCase.test.ts` | [Frontend 지침](../frontend/AGENTS.md#검증) |
| Core·Content·Operations | 서비스 디렉터리 | `./gradlew unitTest --tests 'ai.storyfork.core.auth.AuthSecurityConfigTest' --no-daemon` | [Core 지침](../backend/core-service/AGENTS.md#검증) |
| AI | `backend/ai-service/` | `uv run --locked --extra dev python -m pytest -m 'not integration' tests/generation/test_agent.py -k missing_key` | [AI 지침](../backend/ai-service/AGENTS.md#변경-범위와-검증) |
| 모바일 | 루트 | `(cd mobile && npx tsc --noEmit && npm test)` | [모바일 앱](#모바일-앱) |
| 에이전트 훅 | 루트 | `python3 -m unittest discover -s .agent-hooks -v` | [에이전트 훅·스킬](#에이전트-훅스킬) |

```bash
# 루트: CI 선택/실행 계약의 작은 stdlib 단위 회귀 (앱·DB 실행 없음)
python3 -m unittest infrastructure.ci.test_ci.SelectionTest infrastructure.ci.test_content_extraction.ContentExtractionTest -v
# 각 서비스 디렉터리에서 변경한 단위 테스트를 지정하는 예
pnpm exec vitest run src/domain/__tests__/LibraryUseCase.test.ts
./gradlew unitTest --tests 'ai.storyfork.core.auth.AuthSecurityConfigTest' --no-daemon
uv run --locked --extra dev python -m pytest -m 'not integration' tests/generation/test_agent.py -k missing_key
(cd mobile && npx tsc --noEmit && npm test)
```

### CI: 선택 → 서비스별 빌드·단위·통합 → 선택 HTTP 시스템 → Required CI

```mermaid
flowchart LR
  C["changes<br/>변경 선택·공백 검사"] --> S["Service / 서비스명<br/>빌드 → 단위 → 통합"]
  C --> CFG["configuration<br/>Compose 설정·샘플 데이터 계약"]
  C --> M["Mobile<br/>typecheck·단위"]
  S --> SYS["system<br/>선택 HTTP 시나리오"]
  CFG --> SYS
  S --> R["Required CI"]
  CFG --> R
  M --> R
  SYS --> R
```

| 구성 요소 | 역할 |
|---|---|
| [`ci.yml`](../.github/workflows/ci.yml) | Vitest·Gradle·pytest 직접 호출, 환경 기동·readiness·항상 정리 |
| [`infrastructure/ci/ci.py`](../infrastructure/ci/ci.py) | 보수적 변경 선택·결과 집계·로그 정제만. 공통 runner·shell wrapper 없음 |
| 서비스 디렉터리 | JUnit/Vitest/pytest 단위·통합 테스트 |
| [`infrastructure/system/test_http.py`](../infrastructure/system/test_http.py) | pytest 시스템 테스트 |

새 테스트 프레임워크·production 의존성은 추가하지 않습니다.

| 계층 | 실행 범위 |
|---|---|
| 선택·정적 검사 | 변경 diff 공백·선택기 회귀(`changes`), Compose 설정·샘플 데이터 계약(`configuration`) |
| 서비스 | 선택된 서비스마다 job 하나(`Service / <서비스>`)가 한 러너에서 빌드 → 단위 → 통합을 순서대로 실행 |
| 시스템 | CI 전용 Compose 앱·임시 PostgreSQL·Mailpit 기동 뒤 `pytest infrastructure/system -k ...`로 선택된 실제 HTTP 시나리오 |
| 모바일 | `mobile/`(문서 제외)가 바뀌면 `Mobile / typecheck and unit tests`가 `npm ci`·`npx tsc --noEmit`·`npm test`(Node 내장 `node --test`). 네이티브 빌드·시뮬레이터 검증은 없음 |
| 집계 | `Required CI`: 실패·취소·필요한 job의 예상 밖 skip은 실패. 영향 없는 작업의 의도적 skip만 허용 |

**서비스 job 단계**

| 단계 | web | Core·Content·Operations | AI |
|---|---|---|---|
| 빌드 | lint·build | `bootJar`(이미지 빌드와 같은 작업) | lock 검사 |
| 단위 | Domain/Data/HTML | `unitTest`(Spring·HTTP·DB 제외) | `-m 'not integration'` |
| 통합 | 나머지 React/Hook/App | `integrationTest`(Spring·HTTP·PostgreSQL/Flyway) | `-m integration`(FastAPI TestClient) |

**실행 순서 규칙**

- 서비스 job 행렬과 설정 검사는 서로 독립 병렬이며 서비스끼리도 병렬입니다.
- 한 서비스 안에서는 단계가 순서대로이고, 앞 단계가 실패하면 뒤 단계(특히 통합)를 실행하지 않습니다.
- 시스템은 필요한 서비스 job·설정 검사가 성공한 뒤 실행하며 실패·취소 시 생략합니다.
- 단위/통합 범위는 서로 제외해 중복 실행하지 않습니다. Core/Content/Operations의 혼합 경계 클래스는 통합에 두고, Kotlin/Java의 Spring/HTTP/DB 분류 누락을 회귀로 검사합니다.

**통합 테스트 환경**

| 서비스 | 확인 범위 | 필요 환경 |
|---|---|---|
| Core | Auth/내부 보안 | 임시 PostgreSQL·Mailpit |
| Content | fresh 초기화·이력·JPA/Studio·HTTP proxy, 현재 관계 CRUD·재시도·부분 실패·권한·재조회, 카드 history의 not_recorded(#132) | `TEST_CONTENT_DATABASE_URL`, 격리 Neo4j, 격리 Elasticsearch(`127.0.0.1:9200`) |
| Operations | 서비스 토큰/독립 CRUD·Flyway·JPA | job별 임시 PostgreSQL의 `TEST_OPERATIONS_DATABASE_URL/USER/PASSWORD` |

- 원고 색인이 늘 켜져 있어 모든 Content Spring 컨텍스트가 시작할 때 Elasticsearch에 접속합니다. 로컬에서 Content 통합 테스트를 돌릴 때도 Elasticsearch가 필요하고 `INTERNAL_TOKEN`도 비어 있으면 안 됩니다.
- Studio HTTP 통합의 Core 인증은 대역입니다.
- `content_test`/빈 비밀번호는 격리 runner trust 인증 전용입니다.
- 실제 S3 lifecycle은 fixture 부재로 조건부 skip이며 통과로 표현하지 않습니다.

**캐시 주의사항**

- Core/Content/Operations의 Gradle 캐시(`setup-java`)는 `cache-dependency-path`로 서비스별 키를 씁니다. 한 키를 함께 쓰면 먼저 저장한 서비스의 의존성만 남아 나머지가 Maven Central에서 다시 받다 429로 실패할 수 있습니다.
- Core/Content/Operations 이미지 빌드는 Gradle 의존성을 `COPY src` 앞 별도 레이어에서 받고(소스 레이어는 `--offline`) CI의 `type=gha` 레이어 캐시에 싣습니다. BuildKit cache mount는 그 캐시로 내보내지지 않아 소스 변경마다 Maven Central 429가 납니다(#800).

#### 변경·영향 선택

| 상황 | 비교 기준·선택 |
|---|---|
| PR | base와 실제 head의 **merge-base**부터 비교 |
| push | event의 **before SHA**부터 비교 |
| 수동 실행·기준선 부재(새 브랜치/기준 커밋 없음) | 전체 서비스·시나리오(모바일 job 포함). 공백 검사는 첫 부모와 비교, 부모가 없는 최초 커밋만 빈 트리와 비교 |
| 삭제·이름 변경 | `git diff --no-renames`로 이전 경로까지 포함 |

| 변경 | 선택 결과 |
|---|---|
| web·Content·Operations·AI | 서비스 수준 |
| Core | auth/health 또는 보수적 전체 |
| Operations | 독립 단위·통합만. 다른 서비스나 HTTP 시스템 시나리오는 추가하지 않음 |
| Core Auth | Content/web 소비자도 선택 |
| Content/AI 계약 | 연결된 소비자와 시스템도 선택 |
| 삭제된 구 Core 콘텐츠 경로 | 새 소유 서비스 회귀 선택 |
| 공유·설정·의존성·미등록 runtime | 확대 선택(모바일 job 포함) |
| 테스트만 | 해당 서비스/기능 회귀만, 시스템 생략 |
| 문서만 | runtime job 생략 |
| `mobile/`(문서 제외)만 | 모바일 job만 |

정확한 소스별 의존 그래프 분석은 아닙니다. 영향받는 runtime 범위에서 테스트가 하나도 발견되지 않으면 성공으로 숨기지 않습니다.

#### HTTP 시스템 시나리오와 경계

| 시나리오 | 확인 내용 |
|---|---|
| `health` | web 정적 응답과 nginx → Core → AI Health |
| `auth` | CSRF 없는 변경 403, 가입 → Mailpit 메일 토큰 → 이메일 확인 → 잘못된 비밀번호 401 → 로그인·프로필·DB 회원 저장 |
| `content` | 실제 로그인 UUID로 Content 작품 생성 → 회차 저장 → stale 409 → DB 원고/소유권·미인증 401, 같은 origin의 multipart 표지 업로드 전후 저장 사용량 동일(#613), Core 중단 시 Content 503 및 복구, Content jar의 독립 Studio migration |
| `ai` | auth/content 재사용, 실제 Content → AI HTTP의 제공사 설정 누락 503, 원고 불변·실패 job·성공 제안 없음 |

- 선택된 시나리오의 준비 흐름은 한 번만 실행합니다.
- 실제 모델 성공·과금·브라우저 입력/클릭은 검증하지 않습니다.
- [`compose.test.yaml`](../infrastructure/ci/compose.test.yaml)은 base+local 소스 빌드 위에서 CI 포트를 loopback 임의 포트로 제한하고, DB를 tmpfs로 바꾸며, AI 키·모델을 빈 값으로 고정합니다.
- 서비스 단위 제공사 테스트는 monkeypatch 대역, 시스템은 명시적 503만 확인하므로 유료 호출이 없습니다.
- 실행별 `storyfork-ci-<run>-<attempt>` 프로젝트만 항상 정리합니다. 배포 volume·실제 `.env`·외부 DB·실제 SMTP·서버 배포는 건드리지 않습니다.
- 실패 시 테스트 결과·컨테이너 로그를 토큰·이메일 등에서 정제해 7일 보관합니다.

CI 성공 뒤의 게시 → 배포 흐름은 [인프라 안내](../infrastructure/README.md#ci--cd-publish--deploy)를 봅니다.
`mobile/`이 마지막 릴리스(태그 `mobile-ios-latest`)와 달라진 develop 커밋은 별도 `Mobile CD`(`mobile-cd.yml`)가 서명 없는 iOS 시뮬레이터용 `.app`을 prerelease `mobile-ios-latest`에 올립니다([받는 법](../mobile/README.md#시뮬레이터용-빌드-받기-mobile-cd)).

## 에이전트 훅·스킬

[`.agent-hooks/guard.py`](../.agent-hooks/guard.py) 하나를 Claude Code·Codex·Hermes가 함께 사용합니다(Python 3 stdlib, 의존성 없음). 저장소 밖에서는 아무것도 하지 않습니다.

| 시점 | 동작 |
|---|---|
| 세션 시작 | ponytail 권장과 graphify 사용 안내(graphify·`graphify-out/graph.json`이 있을 때만) 주입 |
| 셸 실행 전 | 브랜치·커밋 형식 위반, 실제 `.env`의 `git add`는 차단. `main`·`develop` 직접 푸시와 `gh pr merge`는 사용자 확인(Codex는 확인 기능이 없어 차단) |
| 첫 검색 | graphify가 준비돼 있으면 세션의 첫 grep·검색을 한 번 막고 `graphify query`를 먼저 쓰게 함 |
| 작업 종료 | 세션 시작 커밋 이후의 코드 변경(작업 중 커밋 포함)마다 한 번 TDD·단위 테스트·아키텍처/docs 점검, 권장 리뷰, 이슈 → PR(`Closes #`)·후속 이슈 생성(`gh`가 있을 때만)을 요청하고 `graphify update .`를 백그라운드로 실행 |

| 도구 | 훅 적용 | 스킬 위치 |
|---|---|---|
| Claude Code | [`.claude/settings.json`](../.claude/settings.json) 자동 적용 | `.claude/skills`(→ `.agents/skills`) |
| Codex | [`.codex/hooks.json`](../.codex/hooks.json). 프로젝트를 신뢰하고 `/hooks`에서 훅을 승인해야 실행 | `.agents/skills` |
| Hermes | 저장소 훅을 자동으로 읽지 않음. 각자 `~/.hermes/config.yaml`에 등록하고 첫 실행 때 동의 | `skills.external_dirs` |

Hermes 훅은 **프로세스의 시작 디렉터리**로 저장소를 판별합니다. 저장소(또는 worktree) 안에서 Hermes를 실행해야 하며, 다른 곳에서 시작한 세션·gateway는 터미널 작업 디렉터리만 옮겨도 훅이 동작하지 않습니다.

```yaml
hooks:
  pre_llm_call:
    - command: "python3 '/절대경로/SKN34-FINAL-4TEAM/.agent-hooks/guard.py' hermes"
  pre_tool_call:
    - matcher: "terminal|search_files"
      command: "python3 '/절대경로/SKN34-FINAL-4TEAM/.agent-hooks/guard.py' hermes"
  pre_verify:
    - command: "python3 '/절대경로/SKN34-FINAL-4TEAM/.agent-hooks/guard.py' hermes"
skills:
  external_dirs:
    - /절대경로/SKN34-FINAL-4TEAM/.agents/skills
```

- 저장소에 포함한 스킬은 `ponytail`·`ponytail-review`(MIT, v4.10.0 사본)뿐이며 자동 갱신되지 않습니다.
- 훅 회귀 테스트는 `python3 -m unittest discover -s .agent-hooks -v`로 로컬에서 실행합니다. 이 경로들은 CI runtime 선택에서 제외됩니다.

## 코드 네임스페이스

| 항목 | 값 |
|---|---|
| Kotlin namespace | `ai.storyfork.core` |
| Gradle group | `ai.storyfork` |
| 소스 경로 | `backend/core-service/src/{main,test}/kotlin/ai/storyfork/core/`(package 선언과 일치) |

업무 기능은 상세 계약과 권한·정책을 확정한 뒤 필요한 범위만 추가합니다.
