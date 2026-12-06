# STORYFORK Docker 실행 기반

Core → Content 업무·테스트·인증 확인·공개 라우팅·이미지/CI 연결을 소스에 반영했습니다. **hosted CI·실제 DB 전환·게시·배포는 확인 대기**입니다. 운영 서비스(operations-service)는 신고·회원·관리자 공개 API를 위해 Compose에 추가했으며 호스트 포트 없이 컨테이너 네트워크에서만 노출합니다. develop CD는 publish 워크플로에서 operations-service 이미지도 빌드·게시하고 배포 build-tree 검사에 포함합니다. [서비스 경계](../docs/design/service-boundaries.md)와 [이관 계약](../docs/design/content-service-migration-contract.md)을 따릅니다.

Content의 초기 SQL은 사용자가 승인한 개발용 fresh 이력입니다. 과거 Content history와 호환되지 않으며 실제 대상 DB·보존/복구 범위·중단 시간을 확인하기 전 기존 DB에 바로 배포하지 않습니다. 이 문서는 DB 삭제·volume 초기화·개인 `.env` 변경·배포 승인이 아닙니다. Auth·첨부·독립 WorldStudio의 SQL/이력은 유지합니다.

## 서비스와 진입점

현재 Compose의 앱은 **web·core-service·content-service·operations-service·ai-service 다섯 개**입니다. Core는 회원·인증·세션·Health, Content는 기존 콘텐츠·첨부·WorldStudio, AI는 요청된 모델 실행을 소유합니다. 정산·알림·운영 업무는 목표 책임이며 구현 완료를 뜻하지 않습니다. 로컬·develop·prod는 여기에 **Langfuse(LLMOps, DEC-55)를 같은 프로젝트로 함께 켭니다**([Langfuse 절](#집필-ai-추적용-langfuse-302)). 회차 원고 전처리 Celery 큐의 워커 `ai-worker`(ai-service와 같은 이미지의 별도 컨테이너, 브로커는 알림 사건과 같은 RabbitMQ 컨테이너·자격)만 더하며 그 밖의 새 큐/worker/Start 서버는 추가하지 않습니다.

[`docker-compose.yaml`](docker-compose.yaml)은 공통 환경·내부 포트만 정의하는 base로 **단독 실행하지 않습니다**.

| 항목 | 루트 [`compose.yaml`](../compose.yaml) / base + [`docker-compose.local.yaml`](docker-compose.local.yaml) | base + [`docker-compose.dev.yaml`](docker-compose.dev.yaml) | base + [`docker-compose.prod.yaml`](docker-compose.prod.yaml) |
|---|---|---|---|
| 용도 | 로컬 개발의 소스 빌드 runtime, CI의 소스 빌드 기반 | develop 배포 서버 | 실제 운영 배포 서버용 설정 준비 |
| 프로젝트 | `storyfork-local` | `storyfork-develop-cd` | `storyfork-production` |
| 앱 | 다섯 앱 소스 build, web은 nginx 정적 runtime, HMR 아님 | 다섯 앱의 GHCR `:develop`, `linux/amd64` | 다섯 앱의 GHCR `:main`, `linux/amd64`, 게시 여부 미확인 |
| DB·SMTP | PostgreSQL 1개에 서비스별 DB + Mailpit | 로컬과 같은 구성, 별도 프로젝트 DB volume | 서비스별 외부 PostgreSQL 인스턴스 + 외부 SMTP, 내장 DB·Mailpit·volume 없음 |
| web 포트 | `127.0.0.1:${WEB_PORT:-5173}` | `127.0.0.1:${CD_WEB_PORT}` | `127.0.0.1:${WEB_PORT}` |
| Langfuse | 같은 프로젝트에 항상 `include`(웹·worker·ClickHouse·Redis, PostgreSQL·MinIO는 앱 것 공유, [절차](#로컬에서-켜기)) | 같은 프로젝트에 `include`(로컬과 같음) | 같은 프로젝트에 `include`(ClickHouse·Redis, PostgreSQL·S3는 `LANGFUSE_DATABASE_URL`·`LANGFUSE_S3_ENDPOINT`로 외부 것) |
| 추가 호스트 공개 | Core 8080·Content 8081·DB 5432·SMTP 1025·Mailpit 8025, 모두 loopback | 없음 | 없음 |

루트 진입점은 Compose native `include`로 base+local을 재사용하므로 build context는 `infrastructure/` 기준의 `../frontend`·`../backend/*`입니다.
루트 `.env`는 기본 명령에서 자동 로드하며 컨테이너에는 서비스별 allowlist만 전달합니다. dev는 local 파일의 PostgreSQL·Mailpit 서비스만 native `extends`로 재사용하고 호스트 포트는 제거합니다. 원격 CD에서는 `--project-directory`와 임시 설정 위치가 다르므로 `CD_LOCAL_COMPOSE_FILE`(extends)과 `CD_LANGFUSE_COMPOSE_FILE`(include)을 임시 파일의 절대 경로로 고정합니다. dev 렌더링에 앱 build는 없으며 DB volume은 `storyfork-develop-cd_core-postgres`로 격리됩니다. Compose v2.24.4 이상을 사용합니다.

```text
Browser → web nginx
           ├─ /api/v1/works 및 /api/v1/public/works(+하위)·/api/v1/public/genres·/api/v1/public/card-categories → Content:8081 → AI:8000
           │                                                   └→ Core 내부 인증 확인
           ├─ /api/v1/operations/{reports,members,admins,support,works,comments,genres,credits,world-studios,card-categories,admin/notices,public/notices,admin/events,public/events,admin/activities}(+하위) → Operations:8082 → Core·Content 내부 API
           ├─ /api/v1/operations/{dashboard,llmops,alerts,jobs}(+하위) → Operations:8082 → Langfuse Public API·AI·Core·Content 내부 API
           └─ 나머지 /api → Core:8080 → AI Health
```

공개 URL·JSON·쿠키·Bearer·CSRF 계약을 유지합니다. 내부 `/internal/v1/auth/verify`를 공개 proxy에 등록하지 않으며 Core는 콘텐츠 중계 프록시가 아닙니다. API 404는 SPA HTML로 바꾸지 않습니다. UI deep link만 SPA로 연결합니다. 로컬은 loopback 개발용이며 배포 서버의 web도 loopback에만 노출합니다. prod 설정만으로 **인터넷 운영용 TLS·ingress 준비 완료가 아닙니다**.

## 시작과 설정

다음은 담당자의 수동 실행 안내이며 로컬 자동 검증에서 앱/DB/컨테이너를 기동하지 않습니다. `cp -n .env.example .env`로 루트 설정을 준비하되 기존 파일은 덮어쓰지 않습니다. 서비스별 `.env`는 만들지 않습니다. 로컬 Compose는 Langfuse도 함께 켜므로 `LANGFUSE_*` 값도 채워야 합니다([로컬에서 켜기](#로컬에서-켜기)).

로컬 Core에는 직접 준비한 `DATABASE_USER/PASSWORD`, `AUTH_MAIL_FROM`, `AUTH_JWT_SECRET`이 필요합니다. JWT 키는 32바이트 이상 무작위 값의 Base64 인코딩이며 Core에만 전달합니다. 기본 비밀번호나 서명 키는 제공하지 않습니다. `AUTH_PUBLIC_ORIGIN`을 실제 web 주소에 맞추고 HTTP 로컬 검증에서만 `AUTH_COOKIE_SECURE=false`를 사용합니다. 로컬 DB URL·SMTP는 Compose 내부 PostgreSQL·Mailpit으로 고정합니다. Mailpit 화면(기본 8025)은 인증 메일을 포함하므로 로컬 전용입니다. dev도 내부 PostgreSQL·Mailpit을 쓰지만 호스트에 노출하지 않으며, prod·demo는 외부 DB·SMTP를 사용합니다. 가입 인증 24시간, 복구·이메일 변경 1시간 계약과 실제 API는 [Core 문서](../backend/core-service/README.md#공개-계약)를 따릅니다.

Content는 항상 별도 `CONTENT_CORE_AUTH_TOKEN`이 필요합니다. 32자 이상·개행 없는 값을 Core/Content에만 동일하게 설정합니다. 사용자 Bearer·JWT 서명 키·AI의 `INTERNAL_TOKEN`과 다른 자격입니다. 생성은 Content/AI의 동일한 `INTERNAL_TOKEN` 및 AI에만 주입한 키/모델을 사용합니다. 인증 확인에는 캐시·자동 재시도·fallback이 없으며 Core 장애를 사용자 401로 숨기지 않습니다([Content 계약](../backend/content-service/README.md#core-인증-클라이언트--실제-연결)).

local/dev는 PostgreSQL 인스턴스 하나에 Core `storyfork_core`, Content(첨부·WorldStudio 포함) `storyfork_content`, Operations `storyfork_operation`을 사용합니다. `storyfork_ai`와 `langfuse`도 같은 인스턴스의 별도 DB입니다. 빈 volume은 Compose의 초기 SQL로 다섯 DB를 생성합니다. 서비스별 Flyway 이력과 SQL은 그대로이며 Content의 WorldStudio 이력 검사는 새 Content DB만 검색하므로 기존 공유 DB의 과거 이력은 찾지 못합니다.

기존 PostgreSQL volume은 초기 SQL이 다시 실행되지 않습니다. 없는 DB마다 해당 스택의 Compose 명령으로 `docker compose exec -T postgres sh -c 'createdb -U "$POSTGRES_USER" "$1"' _ storyfork_core`를 실행하고, DB 이름을 나머지 `storyfork_content`·`storyfork_operation`으로 바꿉니다(기존 데이터 삭제 없음). 필요하면 `storyfork_ai`·`langfuse`도 같은 방식으로 만듭니다.

local/dev의 새 DB에는 기존 `storyfork` 데이터를 복사하지 않습니다. 시연 서버는 기존 RDS `storyfork`를 계속 사용하므로 서비스별 DB 분리를 적용하지 않습니다. 실제 데이터 이전·서버 재배포는 수행하지 않았습니다.

```bash
# 저장소 루트: 사용자 자격증명을 준비한 뒤 수동 실행, .env 자동 로드
docker compose up -d --build
# http://127.0.0.1:5173
docker compose down
```

`storyfork-local_core-postgres`는 새 프로젝트 범위 volume입니다. 과거 `storyfork-dev`·`storyfork-prod-validation`·CD의 컨테이너/volume을 가져오거나 지우지 않습니다. 기존 `COMPOSE_FILE`·`COMPOSE_PROJECT_NAME` override가 있으면 기본 진입점/격리를 바꿀 수 있으므로 확인합니다. 포트가 이미 점유돼 있으면 시작이 실패합니다. 기존 앱을 중지하지 말고 루트 `.env`의 로컬 포트와 `AUTH_PUBLIC_ORIGIN`을 조정합니다.

`down`에는 volume 삭제를 붙이지 않으며 해당 로컬 프로젝트만 대상으로 합니다. **소스 빌드는 hot reload가 아닙니다.** Vite/소스 mount가 없으므로 변경 후 `docker compose up -d --build`로 다시 빌드하거나 아래 네이티브 명령을 사용합니다. dev 배포는 아래 CD 절차를 사용하며 단순 수동 `pull/up`은 build-tree 일치·구 writer 중지·fresh 대상 승인 검사를 대신하지 못합니다.

| 변수 | 기본값 | 소비 경계 |
|---|---|---|
| `OPENAI_API_KEY` | 빈 값 | AI runtime만 |
| `OPENAI_MODEL` | local·prod 빈 값 / dev `gpt-5.6-luna` | AI runtime만, 팀 모델 선정·접근 검증 아님 |
| `EVALUATION_JUDGE_MODEL` | 빈 값(`OPENAI_MODEL`) | AI의 운영 회귀 평가(`ai-jobs-worker`)·누설 판정의 채점 모델, 예 `gpt-6.2-sol`. 바꾸면 이전 Run과 채점 모델이 달라 첫 기준 비교가 흔들린다 |
| `EVAL_TOLERANCE` | `0.1` | AI 회귀 평가의 통과 허용 오차(지표별 기준 평균 − 이 값 이상이면 통과). 점수는 모두 0~1이다(시뮬레이션 평가 세트의 1~5점은 (점수 − 1)/4로 기록) |
| `PROMPT_OPTIMIZER_BASE_URL`·`PROMPT_OPTIMIZER_API_KEY`·`PROMPT_OPTIMIZER_MODEL` | 빈 값(기본 OpenAI·`OPENAI_API_KEY`·`gpt-6-sol`) | AI 프롬프트 자동 개선(GEPA, `ai-jobs-worker`)의 반성 모델 경로. 로컬 `.env` 예 `http://host.docker.internal:10100/v1`(OpenCodex 게이트웨이)이며 이 호출만 거치고 생성·채점은 `OPENAI_API_KEY`다. Linux에서도 풀리도록 compose가 `ai-service`·`ai-jobs-worker`에 `extra_hosts: host.docker.internal:host-gateway`를 준다 |
| `AI_SERVICE_CONNECT_TIMEOUT` | `1s` | Core/Content → AI |
| `AI_SERVICE_READ_TIMEOUT` | `12s` | Core → AI Health |
| `AI_GENERATION_READ_TIMEOUT` | `75s` | Content → AI 생성 |
| `SERIAL_SIMULATION_CREDIT_LIMIT` / `SERIAL_CHOICE_CREDIT_LIMIT` / `SERIAL_SUMMARY_CREDIT_LIMIT` / `SERIAL_EPISODE_CREDIT_LIMIT` | `5` / `5` / `5` / `1000` | Content만, AI 자율 연재의 크레딧 예약 상한(시뮬레이션 제안 글은 작성자, 선택지 생성·회차 요약·회차 실행은 작품 소유자 부담). 회차 실행 1000은 인물 시뮬레이션 장면(보통 300~500)과 집필·검수·재작성까지 같은 예약으로 세는 추정 상한이며 실측 전이라 첫 실행 뒤 다시 맞춥니다. 소유자의 사용 가능 잔액이 이 값 이상이어야 실행됩니다(시연 계정은 관리자 크레딧 지급으로 미리 채웁니다). 이전 `.env.example`로 만든 기존 `.env`(`cp -n`은 덮어쓰지 않습니다)나 배포 환경 변수에 `SERIAL_EPISODE_CREDIT_LIMIT=150`·`250`이 남아 있으면 그 값이 기본값보다 우선하므로 1000으로 고치거나 지워야 합니다(그대로 두면 사용량이 그 값을 넘는 회차 실행이 `크레딧 상한을 넘었습니다.`로 실패합니다). 회차 실행의 AI 읽기 한도 35분과 `running` 정체 정리 45분은 환경 변수가 아닌 코드 상수입니다 |
| `CORE_AUTH_BASE_URL` | native `http://127.0.0.1:8080`, Compose 내부 DNS | Content → Core 인증 확인 |
| `CORE_AUTH_CONNECT_TIMEOUT` / `CORE_AUTH_READ_TIMEOUT` | `1s` / `3s` | Content 인증 확인 |
| `CONTENT_CORE_AUTH_TOKEN` | 빈 값 | Core/Content만, 활성화 시 필수 |
| `DATABASE_USER` / `DATABASE_PASSWORD` / `DATABASE_URL` | 빈 계정, native Core는 `storyfork_core` | local/dev 공통 계정. 네이티브 실행 시 프로세스마다 `DATABASE_URL`을 해당 DB로 지정 |
| `CORE_DATABASE_URL` / `CONTENT_DATABASE_URL` / `OPERATIONS_DATABASE_URL` | 빈 값 | prod 서비스별 외부 PostgreSQL JDBC URL; demo는 셋 모두 기존 RDS `storyfork` 주소 사용 |
| `CORE_DATABASE_USER/PASSWORD` / `CONTENT_DATABASE_USER/PASSWORD` / `OPERATIONS_DATABASE_USER/PASSWORD` | 빈 값 | prod 서비스별 선택 자격; 비우면 공통 `DATABASE_USER/PASSWORD` 사용 |
| `INTERNAL_TOKEN` | 빈 값 | Content·Operations·AI (Content/AI 생성, Operations → AI 작업 접수, AI 작업 워커 → Operations 정기 작업 실행) |
| `AI_CELERY_BROKER_URL` | Compose는 `CORE_RABBITMQ_*`로 `amqp://<user>:<password>@rabbitmq:5672//`를 조립(비밀번호가 URL에 들어가 영문·숫자 권장), 네이티브는 빈 값 | AI(ai-service·ai-worker)만, 전처리 Celery 큐 |
| `OPERATIONS_SERVICE_TOKEN` | 빈 값(운영 호출 거절) | Operations·Core·Content |
| `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` | 빈 값(네이티브는 추적 끔, Compose는 필수) | AI·Operations, Langfuse 서버의 초기 프로젝트 키(세 곳이 같은 값) |
| `CREDIT_SIGNUP_TRIAL_AMOUNT` | `0`(가입 체험 크레딧을 지급하지 않음) | Core만, 양수면 가입한 회원에게 한 번 지급(30일 뒤 소멸) |
| `APP_CORS_ALLOWED_ORIGIN` | 빈 값이면 web 포트에서 계산 | Core/Content의 단일 origin |
| `WEB_PORT` | local `5173` / prod 필수 | web loopback (dev는 CD workflow의 `CD_WEB_PORT`) |
| `CORE_API_PORT` / `CONTENT_SERVICE_PORT` | `8080` / `8081` | local API loopback |
| `DATABASE_PORT` | `5432` | local DB loopback, 컨테이너 내부는 고정 5432 |
| `CORE_MAILPIT_SMTP_PORT` / `CORE_MAILPIT_WEB_PORT` | `1025` / `8025` | local Mailpit loopback |
| `CD_DIRECTORY` / `CD_WEB_PORT` | 필수 | dev 전용 디렉터리 label / loopback |

Health는 OpenAI 인증·모델 접근 검증이 아니며 모델 클라이언트를 만들지 않습니다. 생성 제공사 설정 누락은 503입니다. OpenAI 키를 Frontend·Core·Content·build ARG에 넣지 않습니다. 루트 `.env` 전체를 프로세스에 주입하지 않습니다.

네이티브는 각 서비스의 기본 명령(`pnpm dev`, `./gradlew bootRun`, `uv run --locked uvicorn app.main:create_app --factory --reload --port 8000`)을 사용합니다. Core/Content 기본 포트는 8080/8081입니다. 필요한 변수만 해당 터미널에 전달하며 루트 `.env` 전체를 source하지 않습니다. Vite는 `VITE_DEV_PROXY_TARGET`(Core)·`VITE_CONTENT_DEV_PROXY_TARGET`(Content)·`VITE_OPERATIONS_DEV_PROXY_TARGET`(Operations, 기본 8082)으로 경로를 분기합니다. Operations를 네이티브로 띄울 때는 `OPERATIONS_LANGFUSE_BASE_URL`(`http://127.0.0.1:3000`)·`OPERATIONS_AI_BASE_URL`(`http://127.0.0.1:8000`)·`OPERATIONS_RABBITMQ_*`와 Langfuse 키·`INTERNAL_TOKEN`도 같은 터미널에 설정합니다(Compose는 내부 주소와 Core 값을 씁니다). 기본 web origin은 `http://localhost:5173`이며 CORS도 실제 origin과 맞춥니다. 생성 timeout을 늘릴 때 브라우저 80초/nginx 90초 한도도 함께 검토합니다.

## 운영 서버 설정 준비 — prod

prod는 **`:main` runtime 이미지와 서비스별 외부 PostgreSQL·외부 SMTP**를 선택합니다. 소스 build·PostgreSQL·Mailpit·로컬 자격증명·앱 DB volume을 포함하지 않습니다. 예외로 Langfuse는 `include`로 함께 켜며 자체 저장소 컨테이너와 volume을 씁니다([Langfuse 절](#집필-ai-추적용-langfuse-302)). 현재 [`publish-images.yml`](../.github/workflows/publish-images.yml)은 **develop만 게시**하므로 `:main`의 존재·접근 가능 여부는 미확인입니다. 이미지 목록에 이름이 있다고 실제 게시된 것은 아닙니다. main 게시/배포 trigger는 추가하지 않았습니다.

운영 서버 담당자가 서버 전용 `.env`에 다음 값을 준비하며 로컬 `.env`를 복사하지 않습니다. `config` 단계에서 비어 있거나 누락된 필수값은 명시적으로 실패합니다.

| 변수 | 요구사항 |
|---|---|
| `CORE_DATABASE_URL` / `CONTENT_DATABASE_URL` / `OPERATIONS_DATABASE_URL` | 각각 다른 외부 PostgreSQL 인스턴스의 JDBC 주소 |
| `DATABASE_USER` / `DATABASE_PASSWORD` | 공통 자격(필수). 서비스별 자격이 다르면 `CORE_DATABASE_USER/PASSWORD`·`CONTENT_DATABASE_USER/PASSWORD`·`OPERATIONS_DATABASE_USER/PASSWORD`로 덮어씀 |
| `CORE_SMTP_HOST` / `CORE_SMTP_PORT` | 준비한 외부 SMTP, STARTTLS 사용·필수 |
| `AUTH_PUBLIC_ORIGIN` / `AUTH_MAIL_FROM` | 실제 HTTPS web origin(CORS에도 사용) / 승인된 발신 주소 |
| `AUTH_JWT_SECRET` | 별도로 생성한 32바이트 이상 Base64 키, Core에만 전달 |
| `CONTENT_CORE_AUTH_TOKEN` / `INTERNAL_TOKEN` | 각각 Core↔Content / Content↔AI의 별도 무작위 서비스 자격 |
| `OPERATIONS_SERVICE_TOKEN` | Operations → Core/Content 내부 호출용 별도 무작위 서비스 자격(32자 이상), 세 서비스에 같은 값 전달 |
| `WEB_PORT` | 담당자가 준비한 비충돌 loopback 포트, TLS ingress는 별도 |
| `LANGFUSE_*` | [Langfuse 절](#집필-ai-추적용-langfuse-302)의 값(Langfuse 서버 비밀값·프로젝트 키·초기 관리자). 비어 있으면 `config`가 실패 |

SMTP 인증은 기본 `CORE_SMTP_AUTH=true`이며 제공사가 요구하는 `CORE_SMTP_USERNAME/PASSWORD`를 설정합니다. 인증 없는 신뢰 relay라면 해당 정책을 확인한 뒤 `CORE_SMTP_AUTH=false`로 명시합니다. STARTTLS를 지원하지 않는 제공사와의 호환성은 별도 결정이 필요하며 TLS 연결 성공을 주장하지 않습니다. `OPENAI_API_KEY/MODEL`은 AI에만 전달합니다(local·dev에서 `OPENAI_API_KEY`는 필수). Neo4j·RabbitMQ는 local·개발 배포에서 항상 뜨며 `NEO4J_PASSWORD`·`CORE_RABBITMQ_PASSWORD`가 필요합니다. WorldStudio schema는 Content 시작 시 적용됩니다.

prod의 `AUTH_COOKIE_SECURE`는 **항상 true**이므로 로컬 HTTP용 `AUTH_COOKIE_SECURE=false`가 있어도 약화되지 않습니다. HTTP로 그대로 공개해도 되는 설정이 아니며 HTTPS ingress·DNS·인증/메일·백업 복원·관측·운영 수용 검증은 이 파일이 제공하지 않습니다.

**운영 차단 위험:** 현재 기본 Auth `V4__sample_member.sql`은 공개 비밀번호의 일반 샘플 계정을 모든 프로필에 생성합니다. prod 이미지에 이 migration이 포함되면 같은 위험이 적용됩니다. 이 작업은 V4·인증 코드를 수정하거나 기존 계정을 삭제하지 않았으며, 운영 배포 전 별도 승인된 샘플 계정 처리와 검증이 필요합니다.

```bash
# 설정만 확인하는 수동 예시: 이미지 pull/build/서버 기동은 하지 않음
docker compose --env-file .env -f infrastructure/docker-compose.yaml -f infrastructure/docker-compose.prod.yaml config --quiet
```

### 시연 서버 (#919)

시연용 EC2 한 대에는 [`docker-compose.demo.yaml`](docker-compose.demo.yaml)을 prod 위에 더해 Neo4j·RabbitMQ·Elasticsearch·MinIO를 켭니다. PostgreSQL은 기존 외부 RDS를 계속 쓰며, 업무 서비스는 기존 `storyfork` DB를 공유하고 AI 체크포인트와 Langfuse는 각각 기존 `storyfork_ai`·`langfuse` DB를 사용합니다. 이 구성은 운영 준비를 뜻하지 않습니다.

```bash
docker compose -f docker-compose.yaml -f docker-compose.prod.yaml -f docker-compose.demo.yaml --env-file .env up -d --wait
```

서버에는 compose 파일 다섯 개(`docker-compose.yaml`·`.prod`·`.demo`·`.local`·`.langfuse.yaml`)를 한 폴더(`~/storyfork`)에 함께 둡니다. demo가 local을 `extends`로, prod가 langfuse를 `include`로 읽기 때문입니다.

서버 `.env`에는 위 prod 표의 값에 더해 다음이 **필수**입니다. demo가 local 파일의 서비스를 가져오므로 Compose가 그 파일의 필수 변수를 모두 검사하고, 하나라도 비면 `up`이 시작 전에 오류로 멈춥니다(합성 값으로 `config`를 돌려 확인).

서버 `.env`의 `CORE_DATABASE_URL`·`CONTENT_DATABASE_URL`·`OPERATIONS_DATABASE_URL`은 모두 기존 `DATABASE_URL`과 같은 RDS `storyfork` 주소로 설정합니다. 기존 회원·작품·댓글을 유지하기 위해 시연 서버에는 서비스별 DB 분리를 적용하지 않습니다. `AI_CHECKPOINT_DATABASE_URL`과 `LANGFUSE_DATABASE_URL`은 각각 기존 RDS `storyfork_ai`와 `langfuse` 주소를 사용합니다.

시연 구성은 PostgreSQL 컨테이너나 volume을 만들지 않으며 기존 데이터를 이전하거나 삭제하지 않습니다.

| 변수 | 설명 |
|---|---|
| `MANUSCRIPT_INDEX_URL` | prod가 요구하는 값이며 demo가 `http://elasticsearch:9200`으로 덮어씁니다. 아무 값이나 있으면 됩니다 |
| `NEO4J_PASSWORD`·`CORE_RABBITMQ_PASSWORD` | 새로 켜는 Neo4j·RabbitMQ 자격 |
| `AWS_ACCESS_KEY_ID`·`AWS_SECRET_ACCESS_KEY` | MinIO 루트 자격(AWS 계정 키가 아니라 서버에서 만든 임의 값) |
| `OPENAI_API_KEY` | 비면 `up`이 멈춥니다. 크레딧 잔액이 0이면 OpenAI가 429(`type: insufficient_quota`, `code: credit_balance_exhausted`)로 거절합니다. ai-service는 `code`가 `insufficient_quota`일 때만 크레딧 부족 문구를 써서, 채팅에는 "AI 제공사 요청 한도를 넘었습니다"가 나옵니다(12/2 시연 서버에서 확인) |

다음 값은 비어도 앱은 뜨지만 집필 AI 채팅만 실패합니다(실제 시연 서버에서 확인).

| 변수 | 비어 있을 때 |
|---|---|
| `OPENAI_MODEL` | 채팅에 "집필 AI 모델 설정이 필요합니다". develop 서버 기본값은 `gpt-5.6-luna` |

- **core-service·content-service를 다시 만든 뒤에는 `web`도 `restart`합니다.** web의 nginx가 시작할 때 upstream 주소를 해석해 두므로 옛 주소를 유지하면 `/api`가 502입니다(이번에 겪은 문제).
- 이미지는 `:main`이 게시되지 않은 동안 `:develop` 태그를 임시로 썼습니다. 서버의 prod 파일만 `sed -i 's/:main$/:develop/' docker-compose.prod.yaml`로 바꿨고 저장소에는 반영하지 않았습니다. 아래 main CD가 처음 성공하면 서버의 compose 파일을 저장소 파일로 덮어써 `:main`을 씁니다.
- demo 파일의 모든 서비스에는 `restart: unless-stopped`가 있어 서버 재부팅 뒤 스스로 올라옵니다. 그래도 `web`이 옛 주소를 잡을 수 있으니 재부팅 뒤에는 `restart web`을 한 번 합니다.
- 프런트엔드는 S3 + CloudFront이고 `/api/*`만 EC2(80 → 호스트 nginx → web 컨테이너 `127.0.0.1:WEB_PORT`)로 보냅니다. 딥링크 새로고침은 CloudFront Function이 `index.html`로 연결합니다. CloudFront Free 요금제는 오리진 응답 시간 제한이 콘솔에서 최대 120초로 보여, 120초를 넘는 AI 요청은 504가 날 수 있습니다. 11/30 측정에서 집필 AI "이어서 한 문단"은 약 28초, "1,500자 장면"은 약 30초였고, 80초가 넘는 요청은 아직 재지 못했습니다.
- web nginx는 로그인·가입·확인 메일 재발송·비밀번호 찾기·재설정을 `X-Forwarded-For`의 마지막 값별로 분당 30회(burst 10) 제한하고 넘으면 429를 돌려줍니다(NV-14, [프런트엔드 README](../frontend/README.md)). 헤더가 없거나 쓸 수 없는 값이면 접속 주소별로 세므로 헤더를 빼서 피할 수 없습니다. web 컨테이너가 `127.0.0.1`에만 열려 있어 이 헤더는 호스트 nginx만 정하므로 마지막 값을 믿을 수 있습니다.
- NV-14의 한계: 시연 서버의 호스트 nginx(`/etc/nginx/conf.d/storyfork.conf`, 저장소 밖)는 `proxy_set_header X-Forwarded-For $remote_addr`로 값을 덮어쓴 하나만 넘깁니다(2026-12-05 시연 서버에서 읽기 전용으로 확인). 그래서 CloudFront를 거친 요청은 클라이언트가 아니라 엣지 주소별로 집계돼 같은 엣지의 사용자가 한도를 나눠 쓰고(그래서 한도를 분당 30회로 넉넉히 두었습니다), EC2:80에 직접 접속한 요청만 그 클라이언트 주소별로 집계됩니다. 클라이언트별로 세려면 호스트 nginx가 CloudFront가 준 `X-Forwarded-For`(web nginx는 마지막 값을 쓰므로 그 값이 클라이언트 주소여야 합니다) 또는 `CloudFront-Viewer-Address`를 넘기도록 바꿔야 합니다. `CloudFront-Viewer-Address`(CloudFront 오리진 요청 정책에 넣어야 전달됩니다)는 `IP:포트`(예: `198.51.100.10:46532`, IPv6도 대괄호 없이 `2001:db8::1:46532`)라 그대로 넘기면 web nginx가 포트까지 키로 써서 새 연결마다 새 한도를 받으므로, 호스트 nginx가 마지막 `:` 뒤를 떼고 IP만 `X-Forwarded-For`로 넘겨야 합니다(예: `map $http_cloudfront_viewer_address $viewer_ip { "~^(?<ip>.+):[0-9]+$" $ip; default $remote_addr; }`와 `proxy_set_header X-Forwarded-For $viewer_ip;`). 이 헤더는 EC2:80에 직접 보낸 요청도 꾸밀 수 있으므로 80번 포트가 CloudFront 요청만 받을 때만 클라이언트별 집계가 됩니다. 저장소 밖 설정이라 이 저장소의 변경만으로는 바뀌지 않고, 시연 중 429가 잦으면 `frontend/nginx.conf`의 `rate`·`burst`를 올립니다.
- 인증 메일을 개인 Gmail 주소로 SES에서 보내면 스팸함으로 분류됩니다(도메인 인증 전).

#### 수동 배포 절차

아래 main CD가 설정되기 전이거나 CD가 실패했을 때 AWS CLI 없이 쓰는 절차입니다(실제 시연 서버를 만들 때 쓴 방식입니다). 버킷 이름·배포 ID 같은 값은 담당자가 AWS 콘솔에서 확인합니다.

1. **서버 앱 갱신** (EC2에 SSH 접속한 뒤 `~/storyfork`에서):

   ```bash
   docker compose -f docker-compose.yaml -f docker-compose.prod.yaml -f docker-compose.demo.yaml --env-file .env pull
   docker compose -f docker-compose.yaml -f docker-compose.prod.yaml -f docker-compose.demo.yaml --env-file .env up -d --wait
   docker compose -f docker-compose.yaml -f docker-compose.prod.yaml -f docker-compose.demo.yaml --env-file .env restart web
   ```

   마지막 `restart web`을 빼면 core-service·content-service가 다시 만들어졌을 때 `/api`가 502입니다.
2. **프런트 갱신**: 새 정적 파일(`index.html`과 `assets/`)을 S3 콘솔에서 버킷에 올려 같은 이름의 파일을 덮어씁니다. 지난 빌드에만 있던 `assets/` 파일은 남아도 동작에는 지장이 없습니다.
3. **CloudFront 캐시 무효화**: CloudFront 콘솔 → 배포 → 무효화(Invalidations) → 새 무효화에 `/*`를 넣습니다.
4. **확인**: 화면·API·딥링크가 모두 200인지 봅니다. 한글 출력이 깨져도 상태 코드는 읽을 수 있습니다.

   ```powershell
   curl.exe -s -o NUL -w "화면: %{http_code}\n" https://<CloudFront 도메인>/
   curl.exe -s -o NUL -w "딥링크: %{http_code}\n" https://<CloudFront 도메인>/works/123
   curl.exe -s -o NUL -w "API: %{http_code}\n" https://<CloudFront 도메인>/api/v1/public/genres
   ```

#### main 자동 배포(CD)

main CI가 성공하면 [CD](../.github/workflows/publish-images.yml)가 이미지를 `:main`으로 게시하고 `deploy-demo` job이 시연 서버를 갱신합니다. develop은 지금처럼 개발 서버로만 갑니다.

**댓글 분석 모델 준비와 복구.** CD는 배포 커밋의 `prepare_feedback_multi_release.sh`에 고정된 HF revision을 사용합니다. 시연 EC2의 `$DEMO_DEPLOY_DIR/feedback-releases/<revision>/three-stage/{v13,A,58B}` 캐시 9개를 크기·SHA256으로 검사하고 각 revision 볼륨 안에서 SHA256을 다시 확인합니다. 빈 서버는 배포 계정에 `hf` CLI와 해당 Private 저장소의 읽기 전용 인증을 준비해야 합니다. 캐시가 완전하면 네트워크 인증 없이 검증합니다. 캐시 손상이나 볼륨 불일치가 발생하면 서비스 중지 전에 배포가 실패합니다.

검증을 통과한 볼륨 설정과 feedback-multi 오버레이는 서버의 `feedback-cd/<앱 커밋>/`에 보관합니다. AI readiness가 성공해야 Content 워커가 시작됩니다. CD는 배포 후 인증된 v2 readiness와 Content의 두 활성화 플래그를 다시 검사합니다. 첫 자동 배포 후 작품·회차별 기존 댓글 집계와 원문 보존도 확인하세요.

복구 시 인프라 담당자는 이전 릴리즈의 이미지 digest와 동일 커밋의 base·prod·demo Compose, 보존한 모델 오버레이와 `volumes.env`를 함께 선택합니다. 첫 자동 배포의 직전 수동 릴리즈는 `feedback-releases/<revision>/`에 오버레이와 볼륨 설정이 있습니다. RDS의 서비스별 Flyway 이력과 구버전 호환성을 먼저 확인한 후 이전 구성으로 복구합니다. CD가 실패해도 DB repair, 마이그레이션 되돌리기, 모델 볼륨 삭제를 자동 실행하지 않습니다.


1. AWS 로그인(OIDC 역할)을 먼저 해서, 역할·변수가 잘못됐으면 서버를 건드리기 전에 멈춥니다.
2. 서버(SSH): 이번 커밋의 compose 파일 다섯 개를 `DEMO_DEPLOY_DIR`에 덮어쓰고(서버 `.env`는 건드리지 않음) 바뀐 `:main` 앱 이미지만 받은 뒤 build-tree 라벨을 확인합니다(develop 배포와 같은 규칙). 그다음 web·Core·Content·Operations를 멈추고(새 migration 전에 옛 writer 중지, develop 배포와 같음) `up -d --wait`(600초), `ai-eval-seed` 시작, `restart web` 순서로 올립니다. develop 배포의 E5 모델 실행 확인과 빌드 캐시 정리는 하지 않습니다.
3. 프런트: 같은 run의 web tree 이미지에서 `/usr/share/nginx/html`을 꺼내 `index.html`을 뺀 나머지를 S3에 `sync`하고, 마지막에 `index.html`을 `no-cache`로 올린 뒤 CloudFront `/*`를 무효화합니다. 이전 빌드의 `assets/`는 지우지 않습니다. web 이미지는 `VITE_CORE_API_BASE_URL=/`로 빌드돼 같은 도메인의 `/api`를 씁니다.

| 위치 | 이름 | 값 |
|---|---|---|
| Environment | `production-cd` | allowed deployment branches에 `main`(자동 `workflow_run`은 기본 브랜치 ref로 돌므로 기본 브랜치를 main으로 바꾼 뒤 사용) |
| Environment variable | `DEMO_DEPLOY_DIR` | 서버의 compose·`.env` 폴더 절대 경로(예: `/home/ubuntu/storyfork`) |
| Environment secret | `DEMO_SSH_HOST` | EC2 Elastic IP(사용자는 `ubuntu`, 포트 22) |
| Environment secret | `DEMO_S3_BUCKET` / `DEMO_CLOUDFRONT_ID` | 프런트 버킷 이름 / CloudFront 배포 ID |
| Environment secret | `DEMO_AWS_ROLE_ARN` | 아래 배포 역할 ARN |
| Environment secret | `DEMO_SSH_PRIVATE_KEY` / `DEMO_SSH_KNOWN_HOSTS` | CD 전용 SSH 키 / 서버에서 지문을 확인한 host key |

저장소가 공개라 Actions 실행 로그도 보입니다. 비밀은 아니지만 서버 IP·버킷·배포 ID·역할 ARN은 로그에 남지 않도록 변수가 아니라 시크릿에 둡니다(시크릿 값은 로그에서 `***`로 가려집니다). 오류 메시지의 assumed-role ARN에 들어가는 계정 ID는 AWS 로그인 단계의 `mask-aws-account-id: true`로 가립니다. 시크릿은 PR 머지 전에 만들어 둡니다(없으면 빈 값이 되어 AWS 로그인 단계에서 멈춥니다). 시크릿으로 배포가 성공하면 같은 이름의 옛 environment variable 네 개는 지웁니다(설정 화면에 값이 그대로 보이고 두 곳의 값이 어긋날 수 있습니다). 이 변경 전에 실행된 배포 로그에는 값이 남아 있으므로 해당 run의 로그를 지웁니다.

AWS 쪽 전제(서울 계정 IAM, 12/1 생성):

- GitHub OIDC ID 제공업체 `token.actions.githubusercontent.com`(대상 `sts.amazonaws.com`).
- 배포 역할 `storyfork-demo-github-deploy`: 신뢰 정책의 `token.actions.githubusercontent.com:sub`에 `deploy-demo`가 보내는 값을 정확히 넣습니다. 이 저장소는 GitHub가 조직·저장소 이름 뒤에 고유 ID를 붙여 `repo:SKNETWORKS-FAMILY-AICAMP@<조직 ID>/SKN34-FINAL-4TEAM@<저장소 ID>:environment:production-cd` 형식으로 보냅니다. ID 없는 `repo:<조직>/<저장소>:environment:production-cd`만 넣으면 `Not authorized to perform sts:AssumeRoleWithWebIdentity`로 거절됩니다(12/2 첫 배포에서 겪음). 실제 값은 CloudTrail 이벤트 기록에서 `AssumeRoleWithWebIdentity` 이벤트의 `userIdentity.userName`으로 확인합니다. 인라인 정책은 프런트 버킷의 `ListBucket`·`GetObject`·`PutObject`·`DeleteObject`와 해당 배포의 `CreateInvalidation`·`GetInvalidation`뿐입니다. EC2 갱신은 SSH라 AWS 권한을 주지 않습니다.
- EC2 보안 그룹이 GitHub Actions 러너에서 22번 포트로 들어오는 접속을 허용해야 합니다. 러너 IP가 고정되지 않아 시연 기간에는 0.0.0.0/0을 열고 키 인증만 받습니다. 시연 후 정리할 때 닫습니다.

`workflow_run`은 기본 브랜치의 워크플로 정의와 ref로 실행됩니다. 그래서 기본 브랜치를 main으로 바꾸고 이 변경이 main에 있어야 main CI가 CD를 시작하고, `production-cd`의 브랜치 제한(main)도 통과합니다. 기본 브랜치가 develop인 동안에는 이 job이 environment 단계에서 거절됩니다. 댓글 분석 모델 준비(`prepare_feedback_release.sh`·feedback compose)는 Hugging Face 읽기 토큰을 받은 뒤 이 job에 더합니다. 모바일 CD는 main 전환 여부가 정해지지 않아 develop만 받습니다.

## 로컬 설정 첨부 저장소 (#87)

첨부 저장소(MinIO)는 플래그 없이 local·개발 배포 compose에 항상 포함됩니다. Content와 `image-worker`에 `http://minio:9000`, 버킷, S3 자격을 전달합니다. `image-worker`는 안전 검사를 통과한 생성 이미지의 저장에 이 설정을 사용합니다. 이미지는 Dockerfile의 고정 버전 태그(`storyfork-minio:RELEASE…`)로 ghcr에 없을 때만 CD가 한 번 빌드·게시하고, 개발 배포·CI는 그 이미지를 받아 씁니다(local은 받을 수 없으면 처음 한 번 빌드).

MinIO는 승인된 [기존 minio.dockerfile](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-4th-5Team/blob/HEAD/minio.dockerfile) 방식의 소스 빌드입니다. Go `1.24.8`/MinIO `RELEASE.2025-10-15T17-29-55Z`를 고정하며 다운로드/빌드는 네트워크가 필요합니다.

MinIO Console은 `127.0.0.1:${MINIO_CONSOLE_PORT:-9001}`, API는 `${MINIO_API_PORT:-9000}`입니다. 점유 포트가 있으면 다른 스택을 멈추지 말고 포트를 바꿉니다. 버킷은 endpoint(MinIO)가 지정된 경우 Content가 시작할 때 없으면 private으로 만듭니다. AWS S3 버킷과 공개 정책은 앱이 만들지 않습니다. AWS credentials는 Content와 로컬 MinIO runtime만 받습니다. 예시 credentials는 공개 로컬 전용이므로 실제 루트 `.env`에서 교체합니다. 종료 시 같은 파일 조합의 해당 프로젝트만 `down`하고 volume을 보존합니다.

### 네이티브 Content 첨부 설정

`backend/content-service` 터미널에 Content DB를 가리키는 `DATABASE_URL`, `DATABASE_USER/PASSWORD`, `CONTENT_CORE_AUTH_TOKEN`, Core 인증 origin과 필요 시 생성 `INTERNAL_TOKEN`을 준비합니다. 다음 명령의 S3 설정은 Content 프로세스에만 적용됩니다. Frontend·Core·AI에 AWS 설정을 export하지 않습니다.

```bash
env ATTACHMENT_S3_ENDPOINT=http://127.0.0.1:9000 \
  ATTACHMENT_S3_REGION=us-east-1 ATTACHMENT_S3_BUCKET=storyfork-setting-attachments \
  AWS_ACCESS_KEY_ID='<local-access-key>' AWS_SECRET_ACCESS_KEY='<local-secret-key>' \
  ./gradlew bootRun
```

임시 credentials의 `AWS_SESSION_TOKEN`도 같은 Content 명령에만 추가합니다. region 생략 시 `AWS_REGION`을 사용합니다. 실제 배포 대상은 **AWS S3**이며 endpoint를 비우고 region/bucket을 지정한 뒤 로컬 access/secret/session 값을 제거하고 SDK 기본 role/profile 체인을 사용합니다. native `AWS_PROFILE`도 Content에만 전달합니다. AWS provisioning·유료 호출·실제 IAM·TLS는 미검증입니다.

API·복구 한계는 호환 위치에 보존한 [첨부 계약](../backend/core-service/README.md#설정-이미지일반-파일-87)을 따릅니다. 설정 검사 `infrastructure/tests/test_attachment_environment.py`는 앱/DB/컨테이너를 시작하지 않지만 전체 클래스의 Compose JSON 렌더링은 CI configuration에서 실행합니다. 로컬 자동 검사는 native 문서 계약 같은 순수 메서드와 `config --quiet`만 선택합니다.

## 원고 색인용 Elasticsearch (#56, 항상 켬)

원고 색인(Elasticsearch)은 **끄는 플래그 없이 항상 켜져 있습니다**(2026-11-22 사용자 결정으로 `MANUSCRIPT_INDEX_ENABLED`를 없앴습니다). Content는 시작할 때 인덱스를 확인하므로 Elasticsearch가 없으면 시작하지 않고, 원고 Q&A(Retrieval)와 AI 자율 연재의 관련 장면 검색이 이 색인을 씁니다. 로컬 Compose 스택(`docker compose up`)·개발 서버 배포·CI 시스템 Compose는 `elasticsearch` 서비스를 항상 함께 띄우고 Content가 healthy가 될 때까지 기다립니다. CI 통합 단계도 Content 작업에 같은 이미지를 service로 띄웁니다. 운영(prod) 설정은 내장 서비스·볼륨을 두지 않으므로 외부 Elasticsearch 주소 `MANUSCRIPT_INDEX_URL`이 필수입니다(비우면 `config`가 실패합니다).

### 네이티브 Content용 단독 Elasticsearch

앱 스택 없이 Content만 네이티브로 실행할 때 쓰는 별도 Compose 프로젝트입니다. Docker Desktop을 실행한 뒤 저장소 루트에서 Elasticsearch 단일 노드를 시작합니다. 공식 9.5.6 이미지를 사용하며 메모리 상한은 1GiB입니다. 앱 스택이나 `.env` 설정이 필요하지 않습니다. 로컬 Compose 스택의 `elasticsearch` 서비스와 같은 이미지·설정이고 호스트 포트도 같은 9200이라 **둘을 함께 띄우지 않습니다**.

```powershell
docker compose -f infrastructure/docker-compose.elasticsearch.yaml up -d --wait
curl.exe --fail --silent --show-error 'http://127.0.0.1:9200/_cluster/health?pretty'
```

상태가 `green` 또는 `yellow`이면 요청을 받을 수 있습니다. 로컬 개발 전용 HTTP이며 인증을 끄고 `127.0.0.1`에만 포트를 엽니다. 종료하려면 같은 Compose 파일로 `stop`을 실행합니다. 인덱스 데이터는 `manuscript-index` 볼륨에 남습니다.

Content는 시작할 때 인덱스가 없으면 [v1 매핑](elasticsearch/manuscript-chunks-v1.json)으로 한 번 만듭니다. Content는 같은 내용의 `src/main/resources/manuscript/manuscript-chunks-v1.json`을 쓰고, 두 파일은 단위 테스트로 일치를 확인합니다. 기존 인덱스는 다시 만들거나 지우지 않고 매핑만 검증합니다. 매핑이 다르거나 샤드를 배정하지 못하면 Content가 시작하지 않습니다.

PostgreSQL의 원고·판본이 정본입니다. [원고 검색 계약](../docs/writing-ai-architecture/07-retrieval-contract-and-mocks.md#원고-벡터-인덱스-v1)에서 384차원 모델, 작품·Fork·판본 필터, 검증 결과를 확인할 수 있습니다.

### 네이티브 자동 적재

1. 같은 Content DB에 전용 v1 인덱스 하나를 사용합니다. 여러 개발 DB를 쓴다면 각각 `storyfork-manuscript-v1-<이름>` 인덱스를 만들고 `MANUSCRIPT_INDEX_NAME`에 지정합니다. 대조 작업은 선택한 DB의 공개 판본에 없는 청크를 해당 인덱스에서 제거합니다.
2. 모델 리비전 `614241f622f53c4eeff9890bdc4f31cfecc418b3`의 `onnx/`에서 `tokenizer.json`과 `model_qint8_avx512_vnni.onnx`를 같은 로컬 디렉터리에 받습니다. 이 경로를 `MANUSCRIPT_EMBEDDING_MODEL_DIR`로 지정하고 AI Service를 `uv run --locked --extra manuscript uvicorn app.main:create_app --factory --reload`로 시작합니다. [고정 리비전 모델 파일](https://huggingface.co/intfloat/multilingual-e5-small/tree/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx)
3. Content 터미널에 해당 DB의 `DATABASE_*`를 설정하고 평소대로 Content를 시작합니다(색인은 늘 켜져 있어 별도 설정이 없습니다). 두 서비스의 `INTERNAL_TOKEN`은 같아야 하며, 네이티브 실행에서는 필요한 값을 루트 `.env`에서 각 터미널에 설정합니다. Elasticsearch 기본 주소는 `http://127.0.0.1:9200`입니다.
4. Content 로그의 `manuscript index reconciled`와 `curl.exe --fail http://127.0.0.1:9200/storyfork-manuscript-v1/_count`로 첫 적재를 확인합니다. 이후 변경은 기본 60초 주기에서 확인할 수 있습니다.

### 로컬 compose 스택 (#475)

로컬 compose(`storyfork-local`)는 원고 색인용 `elasticsearch` 서비스를 항상 함께 띄웁니다(호스트 `127.0.0.1:9200`, 데이터는 `storyfork-local_manuscript-index` 볼륨). Content는 이 서비스가 healthy가 된 뒤 `http://elasticsearch:9200`으로 접속하므로 첫 시작은 이미지를 받고 인덱스를 만드느라 시간이 더 걸립니다. 임베딩 모델은 ai-service 이미지에 이미 들어 있어서 따로 받을 필요가 없습니다.

1. 루트 `.env`에 따로 넣을 설정은 없습니다. 네이티브 Content와 다른 DB를 쓴다면 `MANUSCRIPT_INDEX_NAME`을 `storyfork-manuscript-v1-<이름>`처럼 따로 정합니다(대조 작업이 그 DB에 없는 청크를 지웁니다). `MANUSCRIPT_INDEX_URL`은 네이티브 실행용 값이라 compose에서는 읽지 않습니다.
2. Content 로그의 `manuscript index reconciled`로 첫 적재를 확인한 뒤, 집필실 채팅에서 발행 회차에 대한 작품 질문을 보냅니다.
3. 단독 Elasticsearch(위)를 따로 띄워 두었다면 먼저 `stop`합니다: 호스트 포트 9200이 겹칩니다.

CI의 시스템 Compose(`infrastructure/ci/compose.test.yaml`)는 같은 `elasticsearch` 서비스를 호스트 포트 없이 띄우고 Content가 healthy를 기다립니다. CI의 Content 서비스 job(`.github/workflows/ci.yml`)은 Elasticsearch service(`127.0.0.1:9200`)를 띄우므로 모든 Spring 컨텍스트가 인덱스를 만들 수 있습니다.

### 개발 서버 자동 배포(CD)

develop CI가 성공하면 CD가 [`docker-compose.dev.yaml`](docker-compose.dev.yaml)로 Elasticsearch를 함께 띄웁니다. 별도 수동 작업은 없습니다.

- **Elasticsearch**: 로컬과 같은 공식 이미지 `docker.elastic.co/elasticsearch/elasticsearch:9.5.6`를 단일 노드로 실행하며 보안 기능은 끕니다. 호스트 포트를 열지 않고 Compose 내부 네트워크에서만 접근합니다. 데이터는 `storyfork-develop-cd_manuscript-index` 볼륨에 저장하고 배포할 때마다 그대로 둡니다. CD는 `down -v`를 실행하지 않습니다.
- **Content**: `MANUSCRIPT_INDEX_URL=http://elasticsearch:9200`로 시작합니다(색인은 끄는 플래그 없이 항상 켭니다). 인덱스가 없으면 생성하고, 있으면 매핑을 검증합니다. 실패하면 Content가 healthy가 되지 않아 `up --wait`가 실패합니다.
- **AI 이미지**: `--extra manuscript`(numpy·onnxruntime·tokenizers, `uv.lock` 고정)를 설치합니다. 고정 리비전 `614241f6…`의 `onnx/model_qint8_avx512_vnni.onnx`와 `onnx/tokenizer.json`은 빌드할 때 `ADD --checksum`으로 받으며, SHA-256이 다르면 빌드가 실패합니다. 위치는 `MANUSCRIPT_EMBEDDING_MODEL_DIR=/app/models/multilingual-e5-small`입니다. 서버에는 모델 디렉터리나 `.env` 값을 따로 둘 필요가 없습니다.
- **배포 확인**: 스택이 healthy가 된 뒤 CD가 `ai-service`에서 E5 임베딩을 한 번 실행합니다. 실패하면 이전 이미지를 정리하지 않고 CD를 실패로 끝냅니다.
- **평가 세트 등록(`ai-eval-seed`)**: 1회성 작업이라 전체 스택 `up --wait`에서는 `--scale ai-eval-seed=0`으로 뺍니다. compose `--wait`는 끝난 컨테이너를 exit 0이어도 실패(`exited (0)`)로 봐서, seed가 확인 전에 끝나면 배포가 실패하기 때문입니다. 스택이 healthy가 된 뒤 `up -d --no-deps ai-eval-seed`로 시작만 하고 기다리지 않으며, 실패해도 배포는 실패하지 않고 `docker compose logs ai-eval-seed`에 남습니다.
- **변경된 서비스만 빌드·pull**: 변경 판정은 서비스 빌드 컨텍스트(`frontend`, `backend/<서비스>`)의 git tree 해시입니다(Dockerfile과 `COPY` 대상이 모두 그 안에 있습니다). publish는 `storyfork-<서비스>:tree-<tree>`가 GHCR에 이미 있으면 그 서비스를 빌드하지 않고, 없을 때만 빌드해 `tree-<tree>`·`sha-<SHA>` 태그와 라벨 `io.storyfork.build-tree`를 붙입니다. 모든 tree 이미지를 게시한 뒤에만 `develop` 태그를 서비스마다 그 tree 이미지로 맞춥니다(이미 게시된 tree로 되돌린 커밋도 `develop`이 그 이미지를 가리키게 됩니다). deploy는 서버 앱 이미지의 `build-tree` 라벨이 이번 run의 tree와 같으면 그 이미지를 그대로 쓰고, 다르거나 없는 이미지만 `docker pull <이미지>:develop` 합니다. 전체 `compose pull`은 하지 않으며 `up --pull missing`이 서버에 없는 서드파티 이미지(첫 배포·정리 뒤)만 받습니다(같은 태그는 갱신하지 않습니다).
- **레이어 캐시(읽기 전용)**: publish의 서비스 빌드는 CI system job이 `compose.test.yaml`의 같은 scope(`type=gha,scope=<서비스>`)로 저장한 Actions 레이어 캐시를 `--cache-from`으로 읽어 CI가 받은 의존성 레이어를 다시 받지 않습니다. `workflow_run`의 ref가 기본 브랜치 develop이라 develop push CI가 쓴 캐시를 읽고 PR 캐시는 읽지 못합니다. 같은 scope의 index를 덮어쓰지 않으려고 쓰지는 않습니다.
- **빌드·pull 생략의 한계**: 베이스 이미지(`node`·`nginx`·`eclipse-temurin`·`python`) 태그만 갱신돼도 컨텍스트가 같으면 다시 빌드하지 않습니다(컨텍스트가 바뀌면 반영됩니다). 첫 실행은 tree 태그가 없어 모든 앱 이미지를 빌드·pull합니다. `sha-<SHA>` 태그는 그 커밋에서 새로 빌드한 이미지에만 붙습니다.
- **디스크 확보**: pull 전에 dangling 이미지(`docker image prune --force`)와 빌드 캐시(`docker builder prune --force`)만 지우고 `df -h /`·`docker system df`를 로그에 남깁니다. 태그 있는 이미지·컨테이너·볼륨(공유 DB 포함)은 지우지 않습니다(#770).
- **컨테이너 로그 제한**: [`docker-compose.dev.yaml`](docker-compose.dev.yaml)과 [`docker-compose.langfuse.yaml`](docker-compose.langfuse.yaml)의 모든 서비스(`extends`로 가져오는 서비스 포함)에 `json-file` 로그를 파일당 `10m`·`3`개로 제한합니다(파일마다 YAML 앵커 한 곳에서 정의). 기본 설정에는 제한이 없어 ClickHouse 로그가 디스크를 71GB까지 채운 적이 있습니다. 로그 설정은 컨테이너를 만들 때 정해지므로 이미 떠 있는 컨테이너는 다음 배포의 `up`이 설정 변경을 감지해 다시 만들 때 적용됩니다(볼륨은 유지). Langfuse 파일은 로컬·prod도 `include`하므로 그쪽 Langfuse 서비스에도 같이 적용됩니다. 이 제한은 컨테이너 stdout·stderr 로그만 대상이며 컨테이너가 볼륨에 직접 쓰는 파일(예: `langfuse-clickhouse-logs` 볼륨)은 포함하지 않습니다.
- **원격 스크립트 stdin**: 스크립트를 SSH stdin(`bash -se`)으로 보내므로 stdin을 읽는 명령이 남은 줄을 먹을 수 있습니다. stdin을 넘기는 `docker compose exec`에는 `</dev/null`을 붙여 마지막 `docker image prune --force`가 성공 종료 속에 건너뛰어지지 않게 합니다(#770).

배포 전제조건은 CD가 확인하지 않으므로 서버 관리자가 확인해야 합니다.

| 항목 | 전제 | 확인 방법(서버) |
|---|---|---|
| 메모리 | 기존 스택에 더해 Elasticsearch 최대 1GiB(`mem_limit`, 힙은 자동으로 그 절반)와 AI 모델 로드분 약 0.3GiB의 여유 | `free -h`, 배포 후 `docker stats --no-stream` |
| 디스크 | AI 이미지가 의존성과 모델로 약 0.4GB 커집니다. 디스크 사용률이 Elasticsearch 저수위선(기본 85%)을 넘으면 새 인덱스의 샤드를 배정하지 못해 Content 시작이 실패합니다. | `df -h /var/lib/docker` |
| CPU·ONNX | 메타데이터에 고정된 산출물은 AVX-512 VNNI용으로 양자화한 INT8 모델입니다. 다른 x86-64 CPU에서도 동작하는지는 확인하지 않았습니다. 배포 확인 단계가 실패하면 이 항목부터 확인합니다. 모델을 바꾸려면 새 인덱스 버전이 필요합니다. | `grep -o -m1 -w 'avx512_vnni\|avx2' /proc/cpuinfo`, 배포 로그의 E5 확인 단계 |
| 커널 | 단일 노드 모드라 bootstrap check를 강제하지 않습니다. 공식 권장값은 `vm.max_map_count>=1048576`입니다. | `sysctl vm.max_map_count` |
| 아키텍처 | 모든 이미지를 `linux/amd64`로 실행합니다. | `uname -m` → `x86_64` |
| Langfuse | 웹·worker·PostgreSQL·ClickHouse·Redis·MinIO가 함께 뜹니다. ClickHouse는 최대 3GiB(`mem_limit`)이고 전체로 수 GB의 메모리와 이미지·볼륨 디스크가 더 필요합니다. 서버 `.env`에 Langfuse 값이 없으면 배포가 `config`에서 멈춥니다. 웹 포트(기본 3000)가 비어 있어야 합니다. | `free -h`, `df -h /var/lib/docker`, `ss -ltn 'sport = :3000'`, 배포 뒤 SSH 포워딩으로 Langfuse 웹 로그인 |

배포 후 인덱스 상태는 서버의 배포 디렉터리에서 확인합니다.

```bash
docker exec storyfork-develop-cd-elasticsearch-1 curl -fsS 'http://127.0.0.1:9200/storyfork-manuscript-v1/_count'
docker logs storyfork-develop-cd-content-service-1 2>&1 | grep 'manuscript index'
```

## 집필 AI 추적용 Langfuse (#302)

제목은 첫 도입(#302) 때의 이름입니다(문서 링크 보존). Langfuse(self-host)는 이제 LLMOps 정본입니다([DEC-55](../docs/design/decisions.md), [계약](../docs/design/operations-llmops-contract.md)). AI 서비스가 모든 요청을 trace로 남기고, 운영 서비스가 Langfuse Public API를 읽어 관리자 화면(대시보드·추적·지표·프롬프트·평가)에 통합합니다. 관리자는 Langfuse 웹에 들어가지 않습니다. 두 서비스는 프로젝트 API 키로만 접근하며 별도 로그인 연동이나 화면 링크는 없습니다. 정의는 [`docker-compose.langfuse.yaml`](docker-compose.langfuse.yaml) 한 파일이며 세 곳에서 씁니다.

| 실행 | 방식 |
|---|---|
| 로컬 | 루트 [`compose.yaml`](../compose.yaml)이 앱 파일과 **별도 `include` 항목**으로 앱 스택과 같은 프로젝트(`storyfork-local`)에서 항상 함께 켭니다(정의 복제 없음, [로컬에서 켜기](#로컬에서-켜기)) |
| develop(CD)·prod | `docker-compose.dev.yaml`·`docker-compose.prod.yaml`이 `include`로 앱 스택과 같은 프로젝트에서 함께 켭니다(정의 복제 없음). 앱은 같은 네트워크의 `http://langfuse-web:3000`으로 부르므로 네트워크 연결 작업이 없습니다 |

구성은 웹·worker와 Langfuse 필수 저장소 ClickHouse·Redis입니다(2026-11-23 사용자 결정). local/dev는 앱 스택의 `postgres`(별도 DB `langfuse`, `DATABASE_USER`·`DATABASE_PASSWORD`, 빈 volume 첫 시작에 생성)와 `minio`(첨부 버킷 `ATTACHMENT_S3_BUCKET`의 `langfuse/` 접두어, 앱의 `AWS_*` 키)를 씁니다. `langfuse-web`은 AI·운영이 `http://langfuse-web:3000`으로 부르는 API 서버라 남기지만 **웹 화면은 쓰지 않아** 호스트 포트·로그인 사용자가 없고 가입도 막혀 있습니다. 메모리를 수 GB 쓰며 ClickHouse는 3GiB로 제한합니다.

### develop·prod에서 켜기

별도 켜기 작업은 없습니다. CD와 prod `config`가 Langfuse를 앱과 함께 올립니다. 서버 `.env`에 다음을 준비하며, 빈 필수값은 `config`가 실패시킵니다(CD는 앱을 멈추기 전에 중단합니다). 값 이름과 한 줄 설명은 [`.env.example`](../.env.example)에 있습니다.

| 변수 | 내용 |
|---|---|
| `LANGFUSE_CLICKHOUSE_PASSWORD`·`LANGFUSE_REDIS_PASSWORD`·`LANGFUSE_NEXTAUTH_SECRET`·`LANGFUSE_SALT`·`LANGFUSE_ENCRYPTION_KEY` | Langfuse 서버 전용 비밀값. 각각 `openssl rand -hex 32` |
| `LANGFUSE_PUBLIC_KEY`·`LANGFUSE_SECRET_KEY` | `pk-lf-<임의값>`·`sk-lf-<임의값>`. Langfuse가 첫 시작 때 같은 키로 조직 `storyfork`·프로젝트 `storyfork-writing-ai`를 만들고, AI·운영 서비스가 같은 값을 씁니다 |
| (prod·demo) `LANGFUSE_DATABASE_URL`·`LANGFUSE_S3_ENDPOINT` | 외부 PostgreSQL의 `langfuse` DB 주소와 S3 endpoint. local·dev는 비워 두면 앱 `postgres`·`minio`를 쓰며 demo는 기존 RDS DB와 설정된 S3 endpoint(기본 내부 `minio`)를 사용합니다 |

배포 전제는 CD가 확인하지 않습니다. 서버 관리자가 확인합니다(아래 'CI → CD' 전제조건 표에도 있습니다).

### 로컬에서 켜기

별도 켜기 작업은 없습니다. 루트 [`compose.yaml`](../compose.yaml)이 `docker-compose.langfuse.yaml`을 앱 파일과 **별도 `include` 항목**으로 불러, `docker compose up`이 앱 스택과 같은 프로젝트(`storyfork-local`)·같은 기본 네트워크에 Langfuse를 항상 함께 올립니다(끄는 옵션·profile은 없습니다). 앱은 내부 주소 `http://langfuse-web:3000`으로 부르므로 네트워크 연결 작업이 없습니다.

1. 루트 `.env`에 위 표와 같은 `LANGFUSE_*` 값을 채웁니다(이름과 설명은 `.env.example`). 이제 로컬 `docker compose up`의 필수값이라 비어 있으면 `config`가 실패합니다. `LANGFUSE_BASE_URL`은 네이티브 ai-service용(`http://localhost:3000`)이며 Compose 컨테이너는 항상 내부 주소를 씁니다.
2. 저장소 루트에서 [시작과 설정](#시작과-설정)의 `docker compose up -d --build`로 시작합니다. 첫 시작은 Langfuse 이미지를 받고 마이그레이션하느라 몇 분 걸립니다.
3. 첫 시작 때 조직 `STORYFORK`, 프로젝트 `writing-ai`와 `.env`의 같은 API 키가 만들어집니다. 추적·지표·프롬프트는 운영 관리자 화면(LLM Ops)에서 봅니다. 응답의 `runId`가 trace id이며 전송은 몇 초 단위로 묶여 늦게 보일 수 있습니다.

**전용 저장소에서 옮기기(한 번):** 예전 `langfuse-postgres`가 있으면 웹·worker를 멈추고 앱 `postgres`에 `CREATE DATABASE langfuse`를 만든 뒤 `pg_dump --no-owner --no-acl`로 옮기고 `docker compose up -d --remove-orphans`로 예전 컨테이너를 지웁니다. 예전 볼륨 `storyfork-local_langfuse-postgres`·`storyfork-local_langfuse-minio`는 남으니 확인 후 직접 지웁니다.

**한 번만 하는 이전:** 예전에 별도 프로젝트로 Langfuse를 켜 뒀다면 새로 시작하기 전에 저장소 루트에서 `docker compose -p storyfork-langfuse down`으로 멈춥니다(웹 포트가 겹칩니다). 예전 볼륨 `storyfork-langfuse_langfuse-*`은 남지만 새 프로젝트는 쓰지 않으므로 이전 로컬 trace는 이어지지 않습니다. AI·운영 컨테이너를 그 네트워크에 연결해 뒀다면 `storyfork-langfuse_default`는 '사용 중'이라 남을 수 있으나 무해합니다.

비밀값을 바꾸면 이미 초기화된 Langfuse 볼륨과 맞지 않습니다. 프로젝트 전체 `down -v`는 앱 DB·Neo4j·첨부 볼륨까지 지우므로 쓰지 말고, Langfuse 컨테이너와 볼륨만 지웁니다(되돌릴 수 없음).

```bash
docker compose rm -sf langfuse-web langfuse-worker langfuse-clickhouse langfuse-redis
docker volume rm $(docker volume ls -q -f name=storyfork-local_langfuse-)
```

## CI → CD (publish → deploy)

[CI](../.github/workflows/ci.yml)와 [CD](../.github/workflows/publish-images.yml) 두 workflow에 모바일 빌드용 [Mobile CD](../.github/workflows/mobile-cd.yml)를 더해 세 workflow를 사용합니다. CD와 Mobile CD는 CI 성공 뒤 `workflow_run`으로 시작합니다. 별도 deploy workflow는 없습니다.

- CI는 변경 선택 → 서비스별 job(빌드 → 단위 → 통합)·설정 병렬 → 선택 HTTP 시스템 → `Required CI`입니다. 서비스마다 job 하나(`Service / <서비스>`)가 한 러너에서 순서대로 실행하고, 단위가 실패하면 통합을 돌리지 않습니다.
- 자동 CD publish는 신뢰된 같은 저장소 develop·main의 성공한 push/수동 CI만 받습니다. PR·fork·다른 브랜치·실패·취소 CI는 게시/배포 권한이 없습니다. develop은 개발 서버(`deploy`), main은 시연 서버(`deploy-demo`, [main 자동 배포](#main-자동-배포cd))로 갑니다.
- 수동 **CD → Run workflow → develop 또는 main**은 해당 커밋의 이미지를 게시하고 그 브랜치의 서버에 배포합니다(이미 게시된 빌드 tree는 건너뜁니다). 이 수동 경로가 CI 재검증을 대신하지는 않습니다. 다른 ref는 생략합니다.
- deploy·deploy-demo는 publish 성공과 브랜치(develop·main)만 요구하며 별도 활성화·승인 변수는 없습니다. GitHub environment 승인과 Tailscale·SSH host key 검증을 유지합니다.
- packages write는 publish, packages read/id-token write는 deploy·deploy-demo에만 부여합니다. 브랜치별 concurrency(`storyfork-develop-cd`·`storyfork-main-cd`)로 직렬화하고 실행 중 취소하지 않습니다.
- 모바일은 별도 [Mobile CD](../.github/workflows/mobile-cd.yml)가 같은 조건(같은 저장소 develop의 성공한 push/수동 CI, 수동은 develop ref)에서 시작합니다. 마지막 릴리스(태그 `mobile-ios-latest`의 커밋, 태그가 없으면 대상 커밋의 첫 부모)와 비교해 `mobile/`이 달라졌을 때만(수동은 항상) macOS 러너에서 서명 없는 iOS 시뮬레이터용 `.app`을 만들어 prerelease `mobile-ios-latest`의 `STORYFORK-ios-simulator.zip`을 교체한 뒤 태그를 그 커밋으로 옮깁니다(중간에 실패하면 태그가 옛 커밋에 남아 다음 실행이 다시 싣습니다. 릴리스가 아직 없을 때만 태그를 먼저 만듭니다). 이미지·서버 배포와 무관하고, `contents: write`는 release job에만 부여하며 `storyfork-mobile-ios-cd` concurrency로 직렬화하고 취소하지 않습니다. 서버 주소는 선택 저장소 변수 `MOBILE_API_BASE_URL`(없으면 앱 기본값)이고 받는 법은 [모바일 README](../mobile/README.md#시뮬레이터용-빌드-받기-mobile-cd)입니다.

자동 `workflow_run`은 기본 브랜치 main, 수동은 develop ref를 사용하므로 `develop-cd` environment의 allowed deployment branches에 둘을 허용하고 승인 정책을 유지해야 합니다. 소스 파일만으로 실제 GitHub 설정·branch protection·게시·배포가 완료되지 않습니다.

### 이미지

`linux/amd64`로 네 이미지를 게시합니다.

- `ghcr.io/sknetworks-family-aicamp/storyfork-web`
- `ghcr.io/sknetworks-family-aicamp/storyfork-core-service`
- `ghcr.io/sknetworks-family-aicamp/storyfork-content-service`
- `ghcr.io/sknetworks-family-aicamp/storyfork-ai-service`

서비스 빌드 컨텍스트의 git tree가 이미 게시돼 있으면 그 서비스는 다시 빌드하지 않습니다(규칙은 [개발 서버 자동 배포(CD)](#개발-서버-자동-배포cd)). 새로 빌드한 이미지는 `tree-<tree>`·`sha-<전체 SHA>` 태그와 라벨 `io.storyfork.build-tree`로 게시하고, 모든 tree 이미지를 게시한 뒤에만 브랜치 태그(`develop` 또는 `main`)를 각 서비스의 tree 이미지로 맞춥니다. publish는 대상 SHA가 그 브랜치의 현재 HEAD가 아니면 게시하지 않습니다. deploy는 앱 `develop` 이미지의 `build-tree` 라벨이 모두 이 run의 서비스별 tree와 같지 않으면(혼합 커밋·더 새 커밋 포함) 앱을 멈추기 전에 중단합니다. 같은 CD run에서 실패한 job만 재실행할 수 있습니다. 별도 run ID/artifact 증거 체계는 추가하지 않습니다.

Langfuse는 공식 이미지(`docker.langfuse.com/langfuse/langfuse`·`langfuse-worker`, ClickHouse·PostgreSQL·Redis)와 이미 게시하는 `storyfork-minio`를 그대로 쓰므로 게시 목록은 바뀌지 않습니다. 배포는 이 이미지들을 서버에 없을 때만 받고(`up --pull missing`) build-tree 비교 대상은 앱 이미지뿐입니다.

Core 이미지·Compose 서비스는 `storyfork-core-service`·`core-service`로 바뀝니다. 기존 개발·시연 서버의 예전 `core-api` 컨테이너는 새 Compose에서 orphan으로 남아 계속 실행될 수 있으므로 배포 전에 담당자가 중지·정리와 전환 순서를 별도로 확인해야 합니다. 이 변경은 서버에 접속하거나 컨테이너를 정리하지 않았습니다. 공개 Health 경로는 같지만 응답의 `service` 값은 `storyfork-core-service`로 바뀝니다.

### 배포 설정과 전환

| 위치 | 이름 | 역할 |
|---|---|---|
| Environment | `develop-cd` | main/develop ref와 필요한 승인 정책 |
| Environment variable | `CD_DEPLOY_DIR` / `CD_WEB_PORT` | 기존 전용 절대 실경로 / 비충돌 loopback 1024–65535 |
| Environment secret | `CD_SSH_PRIVATE_KEY` / `CD_SSH_KNOWN_HOSTS` | 전용 SSH 키 / 검증한 host key |
| Environment secret | `TS_OAUTH_CLIENT_ID` / `TS_AUDIENCE` | Tailscale workload identity |

기존 대상 `tgv99536@100.90.8.124:5798`, `tag:storyfork-cd` 접근·Bash·Docker·Compose v2(`up --wait`) 및 GHCR 읽기 권한이 필요합니다. 실제 주소/개인 설정에 이번 작업은 접속하지 않습니다. 서버 `.env`와 배포 디렉터리는 담당자가 준비하며 내부 DB 자격·JWT·별도 서비스 자격/생성 토큰을 설정합니다. DB URL과 SMTP host/port는 `postgres`/`mailpit` 내부 DNS로 고정합니다. 기존 volume에 필요한 서비스별 DB가 없다면 배포 전에 위 수동 생성 절차가 필요합니다. **기존 데이터는 이관하지 않았습니다.**

기존 volume의 새 DB 준비·전환은 CD가 자동으로 하지 않습니다. 정확한 개발 대상·보존할 Auth/Studio/첨부·백업/복구·중단 시간은 담당자가 확인해야 합니다. 일괄 DROP/volume 삭제·자동 repair/clean을 하지 않습니다.

CD는 기존 전용 디렉터리/project labels를 확인하고 초기 DB 생성 SQL을 포함한 base·dev와 참조되는 local(extends)·Langfuse(include) Compose 파일을 SSH stdin으로 임시 전달하며 서버 `.env`를 덮어쓰지 않습니다. 순서는 **login → 바뀐 앱 이미지만 pull → 앱 이미지 build-tree 확인 → web·Core·Content·Operations 중지 → 내부 PostgreSQL·Mailpit `up --wait` → 새 앱 `up --wait`**이며 Studio migration은 Content 시작 시 실행합니다. 전체 스택의 `--wait-timeout`은 600초입니다(첫 배포는 Langfuse 저장소·Elasticsearch·앱이 함께 처음 뜨고, PostgreSQL·Mailpit만 먼저 올릴 때는 180초). PostgreSQL/Mailpit 이미지는 앱 build-tree 비교에서 제외하며 원격 앱 소스 build는 없습니다. Core Health 뒤 Content를 시작합니다.

중지 전 login/pull/build-tree 확인 실패는 기존 앱을 건드리지 않습니다. 중지 후 migration/startup 실패는 **ingress를 멈춘 채 실패**하며 자동 rollback/repair/retry·`down`/prune/volume 삭제를 하지 않습니다. 새 이력과 구 binary가 비호환이므로 운영자가 로그/이력과 호환 스냅샷을 확인해 복구를 결정합니다. `up --wait`는 running/healthcheck 확인이지 사용자 HTTP/DB/SMTP 전체 수용 검증이 아닙니다. web의 loopback 외 운영 TLS/ingress는 별도입니다.

## 설정 확인

```bash
# 수동 예시: 실제 .env를 읽지 않는 자동 검사는 .env.example + synthetic 값 사용
docker compose --env-file .env config --quiet
docker compose --env-file .env -f infrastructure/docker-compose.yaml -f infrastructure/docker-compose.local.yaml config --quiet
docker compose --env-file .env -f infrastructure/docker-compose.yaml -f infrastructure/docker-compose.dev.yaml config --quiet
docker compose --env-file .env -f infrastructure/docker-compose.yaml -f infrastructure/docker-compose.prod.yaml config --quiet
```

구문 검사만 하며 컨테이너를 시작하지 않습니다. CI configuration은 예시/synthetic 값으로 루트 기본 진입점과 local/dev/prod의 content false/true, 소스 빌드 CI overlay, 첨부 환경 격리를 확인합니다. 루트 기본 진입점·dev·prod가 include하는 Langfuse의 필수값은 configuration job 환경의 synthetic 값으로 채웁니다(새 `:?` 필수 변수를 더하면 `.github/workflows/ci.yml`의 같은 job 환경에도 더합니다. 단위 테스트가 빠진 값을 잡습니다). 실제 DB·HTTP·SMTP는 CI 통합/시스템, 모델은 대역 또는 명시적 설정 누락 실패로 검증합니다.

## 표준 테스트 프레임워크 직접 실행

로컬 자동 검증은 **변경·직접 영향 범위의 선택 순수 단위만**입니다. 전체 suite/build·Spring/HTTP/DB·컨테이너·브라우저를 시작하지 않습니다. 별도 runner나 계층별 shell wrapper는 없습니다.

| 경로 | 역할 |
|---|---|
| [`ci/ci.py`](ci/ci.py) | PR merge-base/push before/수동 전체 선택, diff 검사, 정제/집계 |
| [`ci/test_ci.py`](ci/test_ci.py) | 선택·Kotlin/Java 통합 분류·실행/CD 계약의 stdlib 단위 |
| [`ci/test_content_extraction.py`](ci/test_content_extraction.py) | 소유권·API·SQL 바이트/발견·라우팅 계약 |
| [`system/test_http.py`](system/test_http.py) | CI 소유 Compose의 실제 HTTP/DB 결과 |
| [`ci/compose.test.yaml`](ci/compose.test.yaml) | tmpfs DB·임의 loopback 포트·빈 AI key |

```bash
# 루트: 관련 순수 클래스만 선택
python3 -m unittest infrastructure.ci.test_ci.SelectionTest infrastructure.ci.test_content_extraction.ContentExtractionTest -v
# 아래는 hosted CI 호출 예이며 로컬 자동 실행 목록이 아님
# Core 디렉터리: ./gradlew integrationTest --no-daemon
# Content 디렉터리: ./gradlew integrationTest --no-daemon
# CI가 환경을 준비한 루트:
# uv run --locked --extra dev --project backend/ai-service python -m pytest infrastructure/system -k 'health or auth or content or ai'
```

Core는 auth/health 또는 보수적 전체, Content/web/AI는 서비스 단위로 선택합니다. Core Auth 변경은 Content/web 소비자, Content/AI runtime 변경은 연결된 소비자와 시스템을 선택합니다. 삭제된 구 Core 콘텐츠 경로도 새 소유 서비스 회귀를 선택합니다. 테스트만 변경하면 해당 회귀만, 문서만이면 runtime을 생략합니다. 알 수 없는 공통/설정/의존성은 확대 선택하며 정확한 의존 그래프라고 주장하지 않습니다.

Core integration은 임시 PostgreSQL·Mailpit의 Auth/내부 보안, Content integration은 임시 PostgreSQL의 fresh Flyway·JPA/Studio·실제/대역 HTTP proxy를 확인합니다. 테스트용 `content_test`/빈 비밀번호는 격리 runner trust 인증 전용입니다. S3 실제 lifecycle은 별도 fixture가 없어 조건부 skip이며 통과로 표현하지 않습니다.

시스템은 실행별 `storyfork-ci-<run>-<attempt>`만 소유하고 실제 로그인·CSRF → Content UUID 소유권·원고 저장·stale 409·미인증 401, Core 중단 시 Content 503/복구, Content → AI 제공사 누락 503·원고 불변, Content jar의 Studio 명시 main을 검증합니다. 사용자/공유 DB·실제 메일·유료 모델·서버 배포·브라우저 E2E는 범위 밖입니다. 항상 해당 임시 프로젝트만 정리하고 실패 로그/report를 정제해 7일 보관합니다. 최신 `Required CI`·게시·배포 성공은 각각 실제 Actions 결과 확인 전까지 대기입니다.
