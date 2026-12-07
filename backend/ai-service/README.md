# STORYFORK AI Service

FastAPI 기반 내부 서비스입니다. Content·운영 서비스가 내부 토큰(`X-Internal-Token`)으로 부르며, 허용된 문맥으로 생성·시뮬레이션·검토 결과만 **제안**으로 돌려줍니다.
정본 수정·권한·발행·정산은 판단하지 않습니다. 구현 규칙은 [AGENTS.md](AGENTS.md), 기능별 호출 흐름은 [AI Service 구현 경계](docs/agent-structure.md)를 봅니다.

## 한눈에 보기

| 항목 | 내용 |
|---|---|
| 런타임 | Python `>=3.11,<3.15`, uv, FastAPI(`app/main.py`가 기능별 Router 조립) |
| 호출자 | Content(생성·집필 AI·전처리·연재·댓글·이미지), 운영(평가·자동 개선·정기 작업·프롬프트 모델), Core(Health) |
| 노출 | Compose 내부 `8000`만 `expose`, 호스트 포트 없음 |
| 모델 | OpenAI. 업무 Agent·메인 에이전트·Decision Guard `gpt-6-luna`, 인물 대사(act) `gpt-6.1-terra` |
| 프레임워크 | 집필 AI 복합 실행 LangGraph, Agent는 LangChain `create_agent`, 단일 호출은 `openai` SDK Responses API |
| 비동기 작업 | Celery 큐 `preprocessing`·`jobs`·`storyfork.images`(RabbitMQ) |
| 추적·프롬프트 | self-host Langfuse. 키가 없으면 추적을 끄고 코드 지시문 사용 |
| 저장 | 집필 AI 대화·HITL 체크포인트만 전용 PostgreSQL(`AI_CHECKPOINT_DATABASE_URL`). 콘텐츠 정본은 Content API·MCP로만 읽고 씀 |

### 서비스 경계 (DEC-41)

[4개 서비스 구조](../../docs/design/service-boundaries.md)에서 AI는 모델 실행만 소유합니다.

| 서비스 | 소유 |
|---|---|
| Core | 회원·인증·크레딧·회원 알림 |
| Content | 창작·독서 정본, 콘텐츠 인가, 허용 문맥 구성, 제안 저장·채택·발행 |
| 운영 | 문의·공지·신고 사건·운영 결정·감사·작업 감시, LLMOps 화면 |
| AI | 허용 문맥의 모델 실행. Agent 역할·인물마다 서버를 만들지 않음 |

- 장애를 정상 결과로 숨기는 fallback은 두지 않습니다(예외는 [실패·재시도 규칙](#실패재시도-규칙-dec-61)).
- 문서·원고와 그래프 관계는 같은 기준 버전·허용 범위를 따릅니다.

## 실행과 환경 변수

```bash
uv sync --locked --extra dev
uv run --locked uvicorn app.main:create_app --factory --reload --port 8000
# 회차 원고 전처리 워커(큐 preprocessing)
uv run --locked celery -A app.preprocessing.worker worker -Q preprocessing --concurrency=1 --loglevel=INFO
# 회귀 평가·자동 개선·운영 정기 작업 워커(큐 jobs)
uv run --locked celery -A app.jobs.worker worker -Q jobs --concurrency=4 --loglevel=INFO
```

- 직접 실행은 루트 `.env`를 자동으로 읽지 않습니다. 필요한 변수만 해당 터미널에 설정합니다.
- Compose는 공통 `docker-compose.yaml`과 prod/dev 조합으로 값을 전달합니다([인프라 안내](../../infrastructure/README.md)). prod는 소스 빌드 이미지, dev는 CI가 게시한 `:develop` 이미지입니다.
- Health는 키 없이 시작하고 모델 클라이언트를 만들지 않습니다. Health 성공은 모델 접근 성공을 뜻하지 않습니다.
- 시작 시(lifespan) 댓글 분류 모델을 읽고, Langfuse 키가 있으면 `app/prompts.py`의 모든 프롬프트를 별도 스레드로 등록하며, 대화 체크포인트를 엽니다.

| 변수 | 쓰는 곳 | 기본·비고 |
|---|---|---|
| `OPENAI_API_KEY`·`OPENAI_MODEL` | 모든 모델 호출(요청 시 AI 런타임에서만 읽음) | 공통/prod 모델 기본값은 비어 있음, dev는 `gpt-5.6-luna`. 키·모델은 AI에만 전달 |
| `INTERNAL_TOKEN` | 들어오는 요청 검증, Content·운영 호출 | Core·Content·운영과 같은 값(Content는 32자 이상만 받음) |
| `CONTENT_SERVICE_BASE_URL` | Retrieval·Content MCP·전처리·이미지 콜백 | Compose `http://content-service:8081` |
| `OPERATIONS_SERVICE_BASE_URL` | jobs 워커가 운영 정기 작업 실행 요청 | Compose `http://operations-service:8082` |
| `AI_CHECKPOINT_DATABASE_URL` | 집필 AI 대화·HITL 체크포인트(LangGraph AsyncPostgresSaver), 자동 개선 advisory lock | 비우면 대화 요청 503 |
| `LANGFUSE_PUBLIC_KEY`·`LANGFUSE_SECRET_KEY`·`LANGFUSE_BASE_URL` | 추적·프롬프트·평가 | 키가 없으면 추적 끔. Compose 주소는 `http://langfuse-web:3000` 고정 |
| `AI_CELERY_BROKER_URL` | `preprocessing`·`jobs` 큐 | Core와 같은 RabbitMQ 자격(`CORE_RABBITMQ_*`) |
| `CORE_RABBITMQ_HOST`·`_PORT`·`_USER`·`_PASSWORD` | 이미지 워커 브로커 | `rabbitmq`·`5672`·`storyfork` |
| `AI_PREPROCESSING_CONCURRENCY` | `ai-worker` 동시 작업 수 | 3 |
| `AI_JOBS_CONCURRENCY` | `ai-jobs-worker` 동시 작업 수 | 4 |
| `EVALUATION_JUDGE_MODEL` | 회귀 평가 채점 모델 | 비면 `OPENAI_MODEL` |
| `EVAL_TOLERANCE` | 회귀 평가 통과 허용 오차 | 0.1 |
| `PROMPT_OPTIMIZER_BASE_URL`·`_API_KEY`·`_MODEL` | 자동 개선의 반성 모델(로컬 게이트웨이) | 비면 기본 OpenAI·`OPENAI_API_KEY`·`gpt-6-sol` |
| `MANUSCRIPT_EMBEDDING_MODEL_DIR` | 원고 임베딩 E5-small(ONNX) | `--extra manuscript` |
| `ATTACHMENT_S3_BUCKET`·`_REGION`·`_ENDPOINT` | 이미지 결과 저장 | `storyfork-setting-attachments`·`us-east-1` |
| `FEEDBACK_*` | 댓글 피드백 분류 | [댓글 피드백 이진분류](#댓글-피드백-이진분류) |
| `SIMULATION_*` | 인물 시뮬레이션 스위치 | [턴 속도 스위치](#인물-시뮬레이션-턴-속도-스위치와-성적표-642) |

## 기능 패키지

기능마다 `app/<기능>/` 수직 슬라이스(`router`·`models`·`prompt`·`agent`·`service`·`errors`)를 둡니다. 구조 규칙은 [구현 경계](docs/agent-structure.md#기능-패키지-구조)를 봅니다.
Langfuse 프롬프트는 `app/prompts.py`의 `SEEDS`가 정본입니다.

| 패키지 | 역할 | 내부 API | 모델 | Langfuse 프롬프트 |
|---|---|---|---|---|
| `health` | 상태 확인 | `GET /internal/v1/health` | 없음 | — |
| `generation` | 이어쓰기 제안 | `POST /internal/v1/proposals` | `OPENAI_MODEL`(Responses API) | `proposals.continue` |
| `initial_world` | 초기 세계관 후보 추출(5-B) | `POST /internal/v1/initial-world/extractions` | `OPENAI_MODEL` | `initial_world.extract` |
| `orchestration` | 집필 AI 메인 에이전트·LangGraph·대화 | `/internal/v1/orchestrations*`, `/internal/v1/conversations*` | `gpt-6-luna` | `orchestration.main`·`orchestration.summary` |
| `intent` | Decision Guard(HTTP 없음, 메인 미들웨어가 호출) | — | OpenAI Decisions `gpt-6-luna` 고정 | `decision_guard.judge` |
| `story_qa` | 원고 임베딩, Q&A 답변(`ask_story_qa`) | `POST /internal/v1/manuscript/embeddings` | E5-small ONNX, 답변 `gpt-6-luna` | `story_context.answer` |
| `retrieval` | Content 내부 검색 호출(`scopeToken`) | — | 없음 | — |
| `writing` | 새 원고·부분 수정·전개 기획 | `POST /internal/v1/writing/drafts`·`/patches` | `gpt-6-luna` | `writing_editing.plan`·`plan_pick`·`plan_revise`·`draft`·`patch` |
| `manuscript_review` | 원고 검수 Mechanical·Semantic(`ask_manuscript_review`만) | — | `gpt-6-luna` | `manuscript_review.mechanical`·`semantic` |
| `world_review` | 설정집 검토, 인물 문서 채우기, World Agent | `POST /internal/v1/world-reviews`·`/fill` | `gpt-6-luna` | `world_review.check`·`enrich`·`impact`·`fill` |
| `research` | 웹 조사(`web_search`), 플랫폼 공개 세계관 조사 | `POST /internal/v1/research/web` | `gpt-6-luna` | `web_research.search`·`research.platform_keywords`·`research.refer` |
| `rating` | 회차 19세 이용가 판별 | `POST /internal/v1/ratings` | `gpt-6-luna` | `rating.assess` |
| `simulation` | 인물 시뮬레이션 장면 에이전트(`ask_character_simulation`) | — | act `gpt-6.1-terra`, 나머지 `gpt-6-luna`, 연출 Decisions | `character_simulation.plan`·`act`·`narrate`·`check`·`direct` |
| `novelbrain` | 인물 기억 추론 라이브러리 | — | E5(설정·관계 순위) | — |
| `content_mcp` | 작가 권한 Content MCP 클라이언트 | — | 없음 | — |
| `preprocessing`·`manuscript_extraction` | 회차 원고 전처리 접수·추출·정체 통합 | `POST /internal/v1/preprocessing/jobs` | `OPENAI_MODEL` | `manuscript_extraction.extract`·`resolve` |
| `work_tags` | 장르·키워드 후보 | `POST /internal/v1/work-tags/suggestions` | `gpt-6-luna` | `work_tags.suggest` |
| `serial` | AI 자율 연재 선택지·요약·미리보기·회차 | `/internal/v1/serial/*` | `gpt-6-luna` + 시뮬레이션 엔진 | `serial.choices_v2`·`episode_summary`·`simulation_v2`·`vote_summary`·`episode_draft`·`episode_review_v3` |
| `comment_feedback` | 독자 댓글 피드백 분류(DEC-62) | `/internal/v1·v2/comments/feedback/*` | ONNX(v13·G2·A·58B) | — |
| `images` | 이미지 생성 접수, 표지 검사 | `POST /internal/v1/images/jobs`·`/cover-moderation` | `gpt-image-2.6-flare`, `omni-moderation-latest` | `images.<purpose>.<templateVersion>[.<referenceRole>]`(v1 제외) |
| `evaluation` | 회귀 평가·누설 판정 | `POST /internal/v1/evaluations`·`/leak-check` | 채점 `EVALUATION_JUDGE_MODEL` | — |
| `optimization` | 프롬프트 자동 개선(GEPA) | `POST /internal/v1/optimizations` | 반성 `PROMPT_OPTIMIZER_MODEL` | — |
| `jobs` | 운영 정기 작업 접수 | `POST /internal/v1/jobs` | 없음 | — |
| `prompt_models` | 프롬프트별 기본 모델 조회 | `GET /internal/v1/prompts/default-models` | 없음 | — |

공용 모듈: `agent_runtime.py`(업무 Agent 실행 틀), `tracing.py`(추적·프롬프트), `prompts.py`(시드 등록), `card_links.py`(카드 링크 제거), `internal_auth.py`(내부 토큰).

## 내부 API

모든 경로는 내부 토큰이 필요하고(오류 403), 선택 헤더 `X-User-Authorization`은 추적의 회원 식별 또는 Content MCP 작가 권한에만 씁니다.

| 메서드·경로 | 호출자 | 동작·응답 |
|---|---|---|
| `GET /internal/v1/health` | Core | `{"status":"up","service":"storyfork-ai-service"}` |
| `POST /internal/v1/proposals` | Content `ProposalService` | 이어쓰기 제안. 모델·응답 ID·사용량 포함, 미설정·제공사 실패 503 |
| `POST /internal/v1/initial-world/extractions` | Content | #219 Input → 검증된 후보 Output만. 저장·승인 없음([계약](../../docs/design/initial-world-ai-extraction.md)) |
| `POST /internal/v1/orchestrations` | Content | 집필 AI 한 턴 실행. 판정 실패 503 |
| `POST /internal/v1/orchestrations/stream` | Content | 같은 실행을 SSE로. 저장한 턴은 실패 포함 `done`, 처리 못 한 요청은 `error` |
| `GET /internal/v1/conversations` | Content | scope의 대화 목록(최근 순) |
| `GET /internal/v1/conversations/{thread_id}` | Content | 제목과 턴별 요청·응답. 멈춘 턴은 마지막에 `waiting` |
| `PATCH /internal/v1/conversations/{thread_id}` | Content | 제목 변경(204). 승인·입력 대기 중 409 |
| `DELETE /internal/v1/conversations/{thread_id}` | Content | 대화 체크포인트 전체 삭제(204) |
| `DELETE /internal/v1/conversations/{thread_id}/turns/{index}` | Content | index번 턴과 그 뒤 삭제(204). 수정은 stream의 `fromTurn` |
| `PUT /internal/v1/conversations/{thread_id}/turns/{index}/feedback` | Content | 답변 좋아요·싫어요 저장, 없으면 취소(204). 대기 중 409 |
| `POST /internal/v1/manuscript/embeddings` | Content 색인·Q&A 검색 | 문단·질문 → 384차원 E5 벡터 |
| `POST /internal/v1/writing/drafts` | Content `writeDraft` | 계획·허용 문맥으로 새 회차 원고 Text |
| `POST /internal/v1/writing/patches` | Content `writePatch` | 선택 구간 하나의 before/after Patch |
| `POST /internal/v1/world-reviews` | Content | 설정 모순·인물 문서 역할·사건 정보 누락 지적과 수정안([계약](../../docs/design/world-review-contract.md)) |
| `POST /internal/v1/world-reviews/fill` | Content | 원고 발췌에서 빈 IDENTITY·SOUL을 채울 문장만 고름(#847) |
| `POST /internal/v1/research/web` | (Content 호출자 없음) | 주장별 확인·상충·미확인과 출처 URL·검색 시각 |
| `POST /internal/v1/ratings` | (Content 단독 호출자 없음, 집필 AI는 `ask_rating`) | 회차 1–10개 판별. 형식·근거 위반 회차는 `verdict: null`, 모델 실패 503 |
| `POST /internal/v1/work-tags/suggestions` | Content `WorkTagSuggestionService` | 장르·키워드 후보. 목록 밖·상한·중복은 502 |
| `POST /internal/v1/preprocessing/jobs` | Content | 전처리 작업을 큐 `preprocessing`에 올리고 202. 실패 503 |
| `POST /internal/v1/serial/choices` | Content 일정 점검 | 다음 전개 선택지 정확히 4개(각 300자 이하) |
| `POST /internal/v1/serial/summaries` | Content 일정 점검 | 발행 회차 줄거리 요약(400자 이하) |
| `POST /internal/v1/serial/simulations` | Content | 제안 글의 장면 미리보기(1,500자 이하) |
| `POST /internal/v1/serial/episodes` | Content | 다음 회차 제목·원고·검수 결과. 402 `CREDIT_LIMIT_EXCEEDED`, 422 `SERIAL_REVIEW_FAILED`, 504 시간 초과([계약](../../docs/design/ai-serial-contract.md)) |
| `GET /internal/v1/comments/feedback/ready` | Content·Compose | 이진·G2 모델 로딩 완료 200, 아니면 503 |
| `POST /internal/v1/comments/feedback/batch` | Content 댓글 워커 | 피드백 판정·대표 항목 |
| `GET /internal/v2/comments/feedback/ready` | Content·Compose | v13(임계값 0.5)·A·58B 준비 200, 아니면 503 |
| `POST /internal/v2/comments/feedback/batch` | Content v2 워커 | 다중 항목·방향 판정 |
| `POST /internal/v1/images/jobs` | Content | 이미지 작업을 큐 `storyfork.images`에 올리고 202. 실패 503 |
| `POST /internal/v1/images/cover-moderation` | Content | 업로드 표지 검사(204). 10MB 초과 413, 읽을 수 없음 400, 정책 위반 422 |
| `POST /internal/v1/evaluations` | 운영 | 평가를 큐 `jobs`에 올리고 `202 {runName}`. 실패 503 |
| `POST /internal/v1/evaluations/leak-check` | 운영 | `{response, references[], question?}` → `{suspected, reason}` |
| `POST /internal/v1/optimizations` | 운영 | `{prompt, version, maxMetricCalls}` → `202 {accepted: true}`. 비대상 422, 실행 중 409, 실패 503 |
| `POST /internal/v1/jobs` | 운영 스케줄러 | `{runId, kind}`를 큐 `jobs`에 올리고 202. 실패 503 |
| `GET /internal/v1/prompts/default-models` | 운영 프롬프트 화면 | `{models: {<프롬프트>: <모델\|null>}}` |

원고 검수 전용 라우트(`POST /internal/v1/manuscript-reviews`)와 작품 Q&A 라우트(`POST /internal/v1/manuscript/qa`)는 없습니다. 두 기능은 오케스트레이션 도구로만 호출합니다.

## 집필 AI 오케스트레이션

Content가 보낸 작가 요청 한 턴을 Decision Guard가 판정하고, 메인 에이전트가 허용된 `ask_*` 업무 Agent와 Content MCP 도구를 불러 답을 종합합니다. 쓰기는 작가 승인(HITL) 뒤에만 작가 Bearer로 Content MCP에 반영합니다.

![집필 AI 다중 에이전트 구조: Decision Guard, 메인 에이전트, 업무 Agent, Content MCP](../../docs/deliverables/plan/assets/fig09-agents.png)

```mermaid
flowchart TD
  REQ["Content<br/>POST /internal/v1/orchestrations(/stream)"] --> DG["Decision Guard<br/>OpenAI Decisions gpt-6-luna"]
  DG -->|거절 또는 기능 없음| STOP["rejected / clarify<br/>모델 호출 없음"]
  DG -->|허용 기능| MAIN["메인 에이전트<br/>create_agent · orchestration.main"]
  MAIN <--> ASK["ask_* 업무 Agent 7종<br/>질의응답 · 검수 · World · Writing · Research · Rating · 시뮬레이션"]
  MAIN -->|읽기 도구 6개 자동| MCP["Content MCP<br/>작가 Bearer"]
  MAIN -->|쓰기 도구 4개 · Writing 결과 반영| HITL["HITL 승인 대기<br/>interrupt → waiting"]
  HITL -->|resume approved| MCP
  HITL -->|거절| CANCEL["cancelled"]
  MAIN --> SCENE["scene 노드<br/>인물 시뮬레이션"]
  SCENE <--> HITL
  MAIN --> FIN["finish → summarize"]
```

| 단계 | 규칙 |
|---|---|
| Decision Guard | 메인의 `DecisionGuardMiddleware.before_agent`가 턴당 1회 호출. `guard` 질문 + 기능 8개 yes/no → `{allowed, reason, capabilities}`. 입력 가드레일(`PIIMiddleware` 상속 `sensitive_data`, `OpenAIModerationMiddleware` 상속 `unsafe`는 Decisions와 동시 실행, 차단 시 판정 버림). 같은 대화 최근 3턴 `history`를 함께 보냄. UI가 고른 operation은 가드레일만 거쳐 그 기능 하나로 확정 |
| 메인 에이전트 | `ChatOpenAI` Responses API·`store=False`·`reasoning_effort=high`·재시도 없음·병렬 도구 호출. 모델 호출 턴당 8회(마지막은 도구 없이 종합) |
| 도구 한도 | `ask_*` 턴당 3회, 기능당 1회(`ask_research`만 2회). 판정 기능의 도구만 노출. 조회형(`PARALLEL`: Q&A·Research·Rating·World·검수·MCP 읽기)만 동시 실행, `ask_writing`·`ask_world(task=enrich)`·`ask_character_simulation`은 `[순차]` |
| `ask_*` 7종 | `ask_story_qa`, `ask_manuscript_review(check)`, `ask_world(task=check\|enrich\|impact)`, `ask_writing(task, fix, from_review)`, `ask_research(task=web\|platform)`, `ask_rating`, `ask_character_simulation`. 모델 인자는 `request`(2,000자)·`check`·`task`·`fix`·`from_review`뿐, 대상·scope·입력·동의는 상태에서 읽음 |
| HITL | 입력이 빠지거나 쓰기 승인이 필요하면 `interrupt`로 `waiting`(근거 회차·판본 `basis` 반환). 같은 대화의 `resume {approved, inputs, scope?}`가 멈춘 도구만 이어 실행. 대화가 없으면 `needs_input`, 거절이면 `cancelled` |
| Content MCP | 승인한 Writing 결과·시뮬레이션 장면은 `episode_read` → `episode_update_draft`, World 보강안·계획 수정안도 작가 권한으로 반영(DEC-49, [계약](../../docs/design/content-mcp-contract.md#집필-ai-연결)). 토큰은 요청 컨텍스트로만 받고 체크포인트에 넣지 않음 |
| 대화 요약 | 5턴을 넘긴 대화는 `summarize` 노드가 창 밖 턴을 `orchestration.summary`로 증분 요약해 메인에만 참고로 줌. `SUMMARY_MAX`(2,000자) 초과는 잘라 쓰고 빈 응답은 실패 |

업무 Agent(Q&A·Writing·웹 조사·Manuscript Review·Rating·장르 추천)는 공통 실행 틀 `agent_runtime.run`(`create_agent` + `ChatOpenAI` Responses API·`store=False`·`max_retries=0`·strict JSON schema·`ModelCallLimitMiddleware(run_limit=1)`)으로 실행합니다.
키·모델 미설정·제공사 실패는 503, 스키마 위반·불완전 응답은 502입니다. 설계는 [집필 AI 아키텍처](../../docs/writing-ai-architecture/02-ai-architecture.md)를 봅니다.

## Celery 큐와 워커

세 워커 모두 ai-service와 같은 이미지입니다. 접수 API는 큐에 올리면 202, 올리지 못하면 고정 문구 503입니다.

| 큐 | Compose 워커 | 태스크 | 동시성 | 규칙 |
|---|---|---|---|---|
| `preprocessing` | `ai-worker` | `preprocessing.run` | `AI_PREPROCESSING_CONCURRENCY`(3), 작업당 미저장 회차 최대 4개 동시 추출 | `acks_late`. 회차 결과·구조화·적재는 Content 콜백 `/internal/v1/ai/manuscript-build/{job}/…`로 순서대로 기록. AI는 정본 DB에 쓰지 않음(DEC-50, [전처리 계약](../../docs/design/manuscript-preprocessing-contract.md)) |
| `jobs` | `ai-jobs-worker` | `evaluation.run`, `optimization.run`(`acks_late=False`), `operations.run_job` | `AI_JOBS_CONCURRENCY`(4) | Celery 앱·설정(`acks_late`·prefetch 1·결과 저장 없음)은 `app/preprocessing/worker.py` 재사용([운영 계약 §4](../../docs/design/operations-funnel-credit-contract.md#4-작업-실행을-celery로-이관-리팩터링-2026-11-20-사용자-결정)) |
| `storyfork.images` | `image-worker` | `images.generate`(`max_retries=0`) | 1 | Content 선점(`claim`) 뒤 실행, 중복 배달은 선점 실패로 종료. Content 일시 장애(502·503·504·연결 실패)는 5초 뒤 requeue([이미지 계약](../../docs/design/image-generation-contract.md)) |

- 전처리 업데이트 작업은 Content `structure-input`의 `knownCharacters`(기존 인물 이름·별칭만)를 정체 정리(`resolve`·`organize`)에 넘깁니다. 모델이 낸 링크는 `identity.knownLinks`로 싣고 병합 판단은 Content가 합니다(#952).
- `operations.run_job`은 운영 `POST /internal/v1/jobs/runs/{runId}/execute`를 부릅니다. 기록·선점·중복 거절은 운영이 맡고, 운영이 거절·장애로 답하면 태스크는 실패로 남고 다시 하지 않습니다.
- `ai-eval-seed`는 `up`마다 한 번 도는 1회성 작업으로 평가 세트를 Langfuse에 등록합니다(10초 간격 30회까지 시도).
- 이미지 추적에는 모델·규격·용도·템플릿 버전·사용량·실패 유형만 남기고 프롬프트 원문·이미지 바이트·키는 넣지 않습니다.

## 인물 시뮬레이션과 NovelBrain

인물 시뮬레이션은 HTTP 라우트 없이 `ask_character_simulation`이 계획하고 바깥 `scene` 노드가 LangChain `create_agent` 장면 에이전트로 턴을 이어 갑니다(#58·#362, [계약](../../docs/design/character-simulation-contract.md)).
NovelBrain은 인물마다 허용된 기억만 회상하는 라이브러리이며 다른 인물의 비밀·미래 사건을 넘기지 않습니다.

![인물 시뮬레이션 진행 화면 구성](../../docs/deliverables/plan/assets/fig10-simulation.png)

| 구성 | 내용 |
|---|---|
| 세계관 읽기 | Content MCP `world_studio_list`·`world_studio_read(id, episode)`로 기준 회차 시점. 「동일 인물」은 최신 시점을 한 번 더 읽어 `identity`로 덧붙임. 연결 세계관이 없는 Fork는 `work_inherited_world`로 원작 공개 카드를 이어받음 |
| 계획 | `agent.plan`이 모드(IF·흐름)·전제·비트·참여 인물을 정함. [시뮬레이션] 시작 양식이 있으면 계획 모델 없이 `plan_from_form`. 정하지 못하면 `clarify` 한 문장 |
| 장면 에이전트 | `StageMiddleware`(턴 사이 `interrupt`: next·edit·redo·stop·반려) → `DirectorMiddleware`(Decisions로 턴 종류·화자·시점 결정) → 도구 `narrate`·`monologue`·`speak`·`end_scene` |
| 한 턴 | 연출 결정 → 대사·나레이션 생성 → 검사(위반 시 최대 2회 재생성). 생성·검사·계획은 `ChatOpenAI`(Responses API·`store=False`·자동 재시도 없음·strict JSON schema) |
| 입력 상한 | 검사 금지 목록 `service.FORBIDDEN_LIMIT`=20(인물 대사·독백·전지적 나레이션), 인물 관계 줄 `service.RELATION_LIMIT`=48(같은 장면 인물 관계 우선, 나머지는 BM25 순) |
| NovelBrain 회상 | 전지적 나레이션(`stage=2`): 그래프 PPR → 원고 → BM25·RRF. 인물 턴(`stage=3`+`character_id`): 인물 시점 필터 후 BM25와 카드·관계 E5 코사인을 RRF로 정렬(DEC-64). E5 실패는 `StoryQaFailure` |

![NovelBrain 4단계 기억 추론 구조](../../docs/deliverables/plan/assets/fig06-novelbrain.png)

### 인물 시뮬레이션 턴 속도 스위치와 성적표 (#642)

스위치는 **호출 때 읽고, 빈 값이면 기본 동작**입니다. `.env.example`에 빈 주석으로만 있고 Compose는 AI 컨테이너에 넘기지 않습니다(성적표는 프로세스 환경에서 읽음).
효과는 [성적표](../../docs/evaluation/simulation.md)로 잽니다.

| 환경 변수 | 값 | 효과 |
|---|---|---|
| `SIMULATION_REASONING_EFFORT` | `none`·`minimal`·`low`·`medium`·`high`, 비우면 `low` | 계획·인물 턴·나레이션·검사 호출에 `reasoning={'effort': 값}`. 그 밖의 값은 모델 호출 전 503 |
| `SIMULATION_SKIP_FORCED_DIRECTOR` | `1` | `service.rules`가 턴을 하나로 정했고 대사가 아니면(시작·메모·비트 전환·마무리) 연출 모델 생략. 시점은 직전 턴, 없으면 전지적. 독백은 직전 시점이 인물일 때만 생략(`director.forced`) |
| `SIMULATION_WORLD_CACHE` | `1` | 대화 모드 resume마다 읽는 `world_studio_read` 둘을 프로세스 안에서 재사용. `world_studio_list`의 `draftRevision`이 같고 `relationshipStatus`가 `current`일 때만 사용(칸 32개). Fork 이어받기·원고 발췌 검색은 캐시 안 함 |
| `SIMULATION_SKIP_NARRATION_CHECK` | `1` | 전지적 나레이션 턴의 검사 모델 생략. 서버 규칙 검사(`_problem`)와 인물 시점 나레이션·독백·대사 검사는 유지 |
| `SIMULATION_ACT_BASE_URL` | OpenAI 호환 제공사 주소(예 `https://hemmingway.io/v1`) | **act 호출만** 그 제공사의 Chat Completions로(`reasoning_effort` 전달, `store` 없음). 길이 초과·콘텐츠 필터·깨진 JSON 502, 제공사 오류 503, OpenAI로 다시 보내지 않음 |
| `SIMULATION_ACT_API_KEY` | 제공사 키 | base URL이 있으면 필수(없으면 503). `OPENAI_API_KEY`와 섞어 보내지 않음 |
| `SIMULATION_ACT_MODEL` | act 모델 | 비우면 base URL 없을 때 `gpt-6.1-terra`(`agent.ACT_MODEL`), 있을 때 `OPENAI_MODEL`. luna로 되돌리려면 `gpt-6-luna` |
| `SIMULATION_ACT_THINKING` | `off` | base URL이 있을 때만 읽음. `extra_body`로 `enable_thinking=false`. 그 밖의 값은 503 |

| 평가 도구 | 내용 |
|---|---|
| [`eval/simulation/`](eval/simulation/README.md) | `prepare`·`estimate`·`run`·`report`, 해리 포터 세계관 `build-hp`·`show-hp`·`seed-hp`·`--world hp`. `run`·`build-hp`는 실제 OpenAI 호출이라 비용 승인 뒤에만, 상한에 닿으면 `--via ocx` 안내 |
| `eval/simulation/orig_cli.py` | 원문 정답 평가 세트(①대사 ②연출 ③나레이션·독백 ④검사), [원문 기반 평가](../../docs/evaluation/simulation-original.md) |
| `eval/simulation/pipe_cli.py` | 원문 전처리로 만든 세계관으로 시뮬레이션하는 통합 평가(`estimate`·`build`·`run`·`report`, `--via ocx`는 금액 0), [통합 평가](../../docs/evaluation/pipeline-eval.md) |

- act 기본 모델 terra의 근거: [원문 평가 §14](../../docs/evaluation/simulation-original.md#14-채점-모델-교체gpt-62-sol말투-기준ab-선택p1b-확인-2026-11-22)·[§16](../../docs/evaluation/simulation-original.md#16-인물-대사act-기본-모델을-gpt-61-terra로-2026-11-23-사용자-결정).
- 관계 줄 상한·독백 검사 상한의 재측정 계획: [성적표 §8.8](../../docs/evaluation/simulation.md#88-646-장면-관련분만-싣기-측정-계획).
- v1 → v3 요약은 [v3 보고서](../../docs/evaluation/simulation-v3.md), V4(초안 → 병렬 수정) 시험은 평가 전용이며 [V4 보고서](../../docs/evaluation/simulation-v4-draft-parallel.md)에 있습니다.
- act·나레이션 지시문 제안(P1·N3)은 Langfuse 새 버전이라 운영 화면에서 등록·승격해야 쓰입니다([v3 보고서 6장](../../docs/evaluation/simulation-v3.md#6-운영-화면에서-p1n3-반영하는-절차)).
- 스위치별 호출 수 단위 테스트: `uv run --locked --extra dev python -m pytest -m 'not integration' tests/simulation eval/simulation`.

## 추적(Langfuse)

LLMOps 정본은 self-host Langfuse이고 운영 화면이 Public API로 통합합니다([계약](../../docs/design/operations-llmops-contract.md#ai-서비스-계측-규칙)). 규칙 원문은 [AGENTS.md](AGENTS.md)입니다.

| 규칙 | 내용 |
|---|---|
| trace | AI 요청 하나 = trace 하나. Router의 `tracing.request('<기능 키>', …)` 루트 관측이 요청 전체(SSE는 `done`까지)를 덮음 |
| 공통 속성 | 루트와 하위 모두 회원 UUID(`X-User-Authorization` sub)·세션·태그 `feature:<키>`·metadata `request_id`·`work_id`·`fork`·`credit_reservation_id`(있을 때) |
| 상태 | 루트 metadata `status`(`success\|failed\|timeout`), 실패면 level ERROR. 대기 턴·취소·끊김은 상태 없음 |
| 모델 호출 | generation(모델·사용량·프롬프트 버전) |
| 오케스트레이션 노드 | `decision_guard` span output `{allowed, reason, capabilities}`, `main_agent` generation output `{text, toolCalls:[{name, args}]}`, 실행하지 않은 도구 호출 `main_agent.blocked` |
| 본문 | 질문·원고·답변 본문은 남김. 설정·관계 발췌는 `tracing.excerpts`로 참조만. 이메일·닉네임·키는 넣지 않음 |
| 프롬프트 | `tracing.prompt('<기능>.<용도>', <코드 문자열>)`가 `production` 버전을 읽음. 코드 문자열은 시드(없으면 v1, 바뀌면 `seed` 라벨 새 버전). 모델은 버전 `config.model` 우선, 없으면 환경 기본 모델 |
| 키 없음·장애 | 키가 없으면 추적 끄고 코드 지시문. 키가 있는데 읽을 수 없고 캐시도 없으면 모델 호출 전 503 |
| 종료 | lifespan에서 `tracing.client().flush()`. SIGTERM 뒤 atexit이 돌지 않아 마지막 trace가 사라지는 것을 막음 |

## 평가와 자동 개선 (DEC-55)

운영 서비스가 부르는 내부 API입니다. Langfuse 4.x(`events_only`) 기준이며 `ragas`·`deepeval`·`gepa`는 `--extra eval`(AI 이미지에는 설치, 단위 테스트는 설치 없이 통과)입니다.

### 회귀 평가

```mermaid
sequenceDiagram
  participant Ops as 운영
  participant AI as AI Service
  participant Q as jobs 큐
  participant LF as Langfuse
  Ops->>AI: POST /internal/v1/evaluations {dataset, prompt, version}
  AI->>Q: evaluation.run
  AI-->>Ops: 202 {runName}
  Q->>LF: 기준 Run 확인 또는 production 먼저 평가
  Q->>LF: 항목 실행·채점 → Run 점수(passed, 지표 평균)
  Ops->>LF: GET /api/public/experiments?name=runName
```

- 큐에 남은 작업은 서버를 재시작해도 이어 실행됩니다.
- `runName`은 `<프롬프트>@v<버전>-<UTC yyyymmddTHHMMSSZ>-<hex6>`이고 metadata는 `prompt`·`version`·`dataset`·`tolerance`·`baselineRun`·`baselineVersion`(모두 문자열)입니다.
- 결과 조회: `GET /api/public/experiments?fromStartTime=…&name=<runName>&fields=core,metadata,scores`. Run 점수는 실험 id를 `datasetRunId`로 단 것(Scores v3는 `experimentId`)이고, 항목 점수는 항목 trace에 같은 이름으로 남습니다.
- `passed`(BOOLEAN, metadata `failedItems`·`totalItems`·`tolerance`·`baselineRun`·`baselineVersion`)가 없으면 실행 중입니다. 지표 평균은 NUMERIC(metadata `baseline`·`delta`·`tolerance`)입니다.
- 기준 Run은 production 버전의 끝난 Run 가운데 평가 세트 마지막 문항이 만들어지거나 바뀐 뒤 시작한 것만 유효합니다. 없으면 production을 먼저 평가하므로 비용이 두 배이고, production 자신을 평가하면 비교하지 않습니다.
- 설정: `OPENAI_API_KEY`·`OPENAI_MODEL`·`EVALUATION_JUDGE_MODEL`·`LANGFUSE_*`·`INTERNAL_TOKEN`, 선택 `EVAL_TOLERANCE`(0.1).

| 평가 세트 | 짝 프롬프트(아니면 422) | 응답 생성 | 지표(0~1) |
|---|---|---|---|
| `qa.*` | — | `agent_runtime` 실행 틀 | Ragas `faithfulness`·`context_precision` |
| `simulation.act`·`simulation.narrate` | `character_simulation.act`·`narrate` | 실제 `simulation.agent.act`·`narrate`(act는 terra·구조화 출력) | act `voice`·`intent`, narrate `style`·`info`, 둘 다 `pov_ok`. 루브릭(`app/evaluation/rubric.py`, 항목 `metadata.judge`) 1~5점은 (점수−1)/4 |
| `decision_guard.routing`(#783) | `decision_guard.judge` | 실제 `intent.service.judge` | 모델 없이 `guard`·`precision`·`recall`(분모가 비면 1), `rejected`는 정답 `guard`가 `none`이 아닌 항목만(#888). 입력 `{request, history?}` |
| `extraction.extract`(#824) | `manuscript_extraction.extract` | 실제 추출 + 원문 인용 검증 | 모델 없이 코드(`app/evaluation/extraction.py`) `recall`(설정다운 정답만, `kind`·`document`로 구분)·`quote_ok`. 정밀도·종류·관계·`outside`는 `recall` metadata에만 |
| 그 밖 | — | `agent_runtime` 실행 틀 | DeepEval `geval`(항목 `metadata.criteria`) |

| 세트 파일 | 내용 |
|---|---|
| `app/evaluation/datasets/*.jsonl` | 저작권 만료 작품. 시뮬레이션 세트에는 CC BY-SA 3.0 SCP 이야기도 있어 항목마다 `metadata.license`·`metadata.source`. 구성은 [세트 안내](app/evaluation/datasets/README.md) |
| `app/evaluation/datasets/optimize/*.jsonl` | 자동 개선 최적화 풀, Dataset `optimize.<파일 이름>`(#868). 추출은 157회차(`metadata.split` train 137·val 20), 게이트 30회차와 겹치지 않음 |
| `eval/extraction/.data` | 해리 포터·웹소설 원문, 로컬 오프라인 평가 전용(git 무시). [추출 평가 세트](../../docs/evaluation/extraction-set.md), [`eval/extraction/`](eval/extraction/README.md) |

- 등록: `python -m app.evaluation.seed`(멱등). Langfuse에 같은 id·input·expectedOutput·metadata 문항이 있으면 올리지 않습니다. 비교는 Langfuse 저장값 기준(바깥 따옴표 제거, 실수 16자리)이며 로그는 `<세트>: 항목 N개 중 M개 올림`입니다.
- 시뮬레이션 세트·승격 절차는 [계약](../../docs/design/operations-llmops-contract.md)과 [v3 보고서 6장](../../docs/evaluation/simulation-v3.md)입니다.

### 누설 판정

`POST /internal/v1/evaluations/leak-check`는 응답이 비공개 참조(설정 카드·미발행 회차 제목)를 드러내는지 GEval 한 번으로 판정합니다.
`question`(사용자 질문 원문)을 주면 질문에 이미 나온 이름의 반복이나 "근거 없음" 답은 의심하지 않고, 비공개 내용을 새로 알려 줄 때만 의심합니다.

### 프롬프트 자동 개선 (#823)

[계약](../../docs/design/operations-llmops-contract.md#프롬프트-자동-개선-823-2026-11-24-사용자-결정)·[평가 문서](../../docs/evaluation/prompt-optimization.md)를 따릅니다.

| 항목 | 규칙 |
|---|---|
| 대상 | `character_simulation.act`·`narrate`(`service.OPTIMIZABLE`), 아니면 422 |
| 중복 | 같은 프롬프트 실행 중이면 409 `{"detail": …}`(체크포인트 DB advisory lock) |
| 실행 | `jobs` 큐 `optimization.run`, `acks_late=False`(수십 분 걸려 중복 배달 시 이중 과금 방지) |
| 순서 | trace `prompt_optimization` 안에서 풀·gepa·반성 게이트웨이 확인 → 기준 Run 없으면 평가 → GEPA → 새 버전(**라벨 없음**) 저장 → 게이트 세트 회귀 평가 Run 1회 |
| 채택 조건 | 최고 후보가 시드보다 0.05 이상, `SAFETY` 문장 유지, 길이 2배 이하. 후보 등록·서비스 반영은 사람 |
| 풀 | Langfuse 키가 있으면 Dataset `optimize.<세트>`(읽지 못하면 503), 키 없는 로컬만 파일. `eval/simulation/orig_cli.py export --pool`로 재생성 |
| 중단 | 안쪽 생성·채점 실패 20% 초과, 반성 실패(`_Stop`) |
| 모델 | 반성만 `PROMPT_OPTIMIZER_*` 로컬 게이트웨이(`host.docker.internal`이면 `Host: localhost:<포트>`로 보냄), 생성·채점은 OpenAI 키 |
| 로그 | 예외는 클래스 이름과 호출 경로만, GEPA 로그는 점수 줄만(`_ScoreLog`) |

### 프롬프트별 기본 모델

`GET /internal/v1/prompts/default-models`는 버전에 모델이 없을 때 각 프롬프트가 실제로 쓰는 모델을 돌려줍니다(#868). 모델·Langfuse를 부르지 않습니다.

| 프롬프트 | 기본 모델 |
|---|---|
| 대부분(`SEEDS` 전체) | `OPENAI_MODEL`, 비면 `null` |
| `character_simulation.*` | `simulation.agent.default_model`(act는 `SIMULATION_ACT_MODEL`, 비면 `ACT_MODEL`) |
| `decision_guard.judge`·`character_simulation.direct` | Decisions 고정 모델 `gpt-6-luna` |

새 프롬프트가 `OPENAI_MODEL`이 아닌 규칙을 쓰면 `app/prompt_models/service.py`도 같이 고칩니다.

## 실패·재시도 규칙 (DEC-61)

기본은 명시적 오류이며 fallback·자동 재시도로 숨기지 않습니다. 입력·원고·모델 응답은 오류 메시지·로그에 넣지 않습니다.

| 경우 | 재시도 | 화면·추적 |
|---|---|---|
| 집필 AI 채팅(그래프) 안 일시 장애: 연결 끊김·시간 초과·429·5xx | 같은 입력으로 1초 뒤 1회(업무 Agent `ModelCallMiddleware`, 메인 `MainModelMiddleware`는 쓰던 답을 버림) | 진행 목록 '다시 시도하는 중' |
| 업무 Agent 출력 문제 502: 스키마 위반·잘림·빈 응답·서비스 검증 502(인용·출처·후보 id 불일치) | `orchestration.tools._ask`가 같은 입력으로 1회 | '다시 시도하는 중 · 출력 문제' |
| Content 세계관 초안 쓰기 `world_studio_edit_draft`의 5xx·호출 불가 | 같은 키로 1회(#900) | — |
| 채팅 밖 호출(REST 업무 API·연재·회귀 평가) | 없음 | — |
| Content 응답을 읽지 못한 502, 시뮬레이션 턴, 승인 뒤 반영(HITL), 4xx, 크레딧, 가드 거절, 작가 취소 | 없음 | — |

- 두 번째 실패는 실패와 사유를 그대로 보입니다. 추적 metadata에는 횟수·원인만 남깁니다.
- 일부만 어긋난 결과를 빼고 건수만 남기는 기능: 원고 전처리(`skipped`), 인물 문서 채우기(`skipped`, 전부 어긋나면 502), 원고 검수(`gaps`, 전부 어긋나면 502).

## 댓글 피드백 이진분류

독자 댓글만 참고용으로 분류합니다(DEC-62). 피드백·제보 유형은 독자가 고르며 AI가 분류하지 않습니다(BR-15). 이 API는 DB를 읽거나 쓰지 않습니다.

| 항목 | v1 | v2 |
|---|---|---|
| 경로 | `POST /internal/v1/comments/feedback/batch`, `GET …/ready` | `POST /internal/v2/comments/feedback/batch`, `GET …/ready` |
| 모델 | 이진 v13 `service-binary-v13-5097-epoch3` + 대표 항목 G2 `kcelectra-g2-5129-8456e235` | v13 + 항목 A `A-a8a1320aa7ac` + 방향 58B `58B-fde058f7524f` |
| 판정 | `p > threshold`인 행만 G2(8개 logit softmax → argmax), 음성의 `primaryAspect`는 null | A는 항목별 임계값을 넘은 모든 항목, 58B는 댓글·항목 문장 쌍의 긍정·부정을 독립 판정. 항목 없는 피드백·방향 없는 항목 보존 |
| 응답 | `id`·`feedbackProbability`·`isFeedback`·`modelVersion`·`threshold`·`primaryAspect`·`aspectVersion` | 버전·임계값·항목 목록 |
| 모델 경로 | `FEEDBACK_MODEL_DIR`(`/app/models/service-binary-v13-5097`), `FEEDBACK_G2_DIR`(`/app/models/primary-g2`) | `FEEDBACK_MODEL_DIR`, `FEEDBACK_MULTI_DIR`(`/app/models/multi`) |
| 오버레이 | `infrastructure/docker-compose.feedback.yaml` | `infrastructure/docker-compose.feedback-multi.yaml` |

- 입력 `{"items":[{"id":"1","text":"…"}]}`: 서로 다른 id 1~32개, 공백 제거 후 UTF-16 500자, 모델 입력 최대 256토큰. Content 워커 배치 크기는 8입니다.
- `FEEDBACK_THRESHOLD` 기본 0.50, 엄격한 초과 비교라 정확히 0.50은 비피드백입니다. v2 ready는 임계값이 0.5일 때만 200입니다.
- 상태 코드: 입력 오류 422, 내부 토큰 오류 403, 모델 미설치·무결성 오류(번들 SHA 불일치)·추론 실패 503.
- 워커마다 시작 시 ONNX Runtime CPU 세션을 로드합니다. 로컬 설치는 `uv sync --locked --extra manuscript --extra dev`입니다.
- 오프라인 변환(PyTorch 2.8, Transformers 4.57.6, ONNX 1.19.1): `python scripts/export_feedback_model.py <서비스-원본-폴더> <새-번들-폴더>`, `--g2`는 G2 동적 배치 ONNX. 원본 가중치·설정·토크나이저 해시를 검사합니다.
- 번들 최상위에는 `model.onnx`·`tokenizer.json`·`manifest.json`이 있어야 합니다. 모델 파일은 이미지·Git에 넣지 않고 읽기 전용 볼륨(`FEEDBACK_MODEL_VOLUME`·`FEEDBACK_G2_VOLUME`, v2는 `FEEDBACK_A_VOLUME`·`FEEDBACK_B_VOLUME`)으로 AI에만 연결합니다.
- 오버레이 없이 배포하면 Content 댓글 분석 워커가 등록되지 않고 분석 대기는 PENDING으로 남습니다. 직접 실행에서 워커를 쓰려면 `COMMENT_FEEDBACK_WORKER_ENABLED=true`가 필요합니다.

### 확정 댓글 파이프라인 배포

AI와 Content를 함께 적용합니다.

1. 동결 이진 ONNX 번들과 G2 원본 5,129건 체크포인트(역빈도 제곱근 가중 교차엔트로피 학습)를 확인합니다.
2. 두 검증 번들을 별도 읽기 전용 볼륨에 준비하고 `FEEDBACK_MODEL_DIR`·`FEEDBACK_G2_DIR`로 마운트되는지 확인합니다. SHA가 다르면 볼륨을 복구하고 AI를 다시 시작합니다.
3. 기존 Compose 파일에 feedback 오버레이를 합쳐 검토합니다. Content는 V48(콘텐츠 이벤트)·V49(댓글 분석)·V50(대표 항목)·V51(숨김·삭제 결과 이력)을 순서대로 적용하고 새 댓글로 배치 → 저장 → counts 조회를 점검합니다. 대시보드는 DB 조회만 하고 기존 댓글을 일괄 재처리하지 않습니다.
4. 실제 `FEEDBACK_THRESHOLD`가 0.50인지 확인합니다. 변경은 AI 컨테이너 재생성으로 적용합니다. 롤백 시 이전 임계값·번들 revision을 복구하며, 기존 결과는 원래 버전·임계값으로 구분 집계합니다. 감정·공격성·기존 멀티라벨 결과는 독립 보존합니다.

이전 개발 브랜치의 댓글용 V48이 이력에 있으면 적용을 중단하고 DB를 백업·보존한 뒤 새 스키마에서 검증합니다. 공유 DB 이력을 덮어쓰거나 자동 repair하지 않습니다.

### 댓글 모델 다운로드와 외부 볼륨 준비

| 항목 | 값 |
|---|---|
| 저장소 | Private `anstjdghdyd/storyfork-comment-feedback-onnx` |
| v1 revision | `19b9ec11e63c818d352670c2c89cab88bb6fe187`(두 번들 약 878 MB) |
| 호스트 요구 | Python 3.11 이상, `hf`, Linux Docker 엔진, `busybox:1.37` |
| 전달 파일 | `scripts/prepare_feedback_release.sh`, `scripts/stage_feedback_models.py`, `scripts/feedback_release/artifact_sha256.csv`, `infrastructure/docker-compose.feedback.yaml` |

1. 모델 저장소만 읽는 토큰을 준비 프로세스의 `HF_TOKEN`으로 주거나 호스트의 `hf` 읽기 인증을 씁니다. CI는 승인된 secret을 SSH 표준 입력으로 넘기고 셸 추적을 끕니다. 토큰은 `.env`·Compose·이미지·출력 파일에 넣지 않습니다.
2. 앱을 중지하기 전에 같은 Docker 호스트에서 준비 명령을 실행합니다. `RELEASE_DIR`은 새 릴리즈 경로, `MODEL_DOWNLOAD_DIR`은 영속 캐시입니다.

~~~sh
(
  set -eu
  : "${RELEASE_DIR:?}" "${MODEL_DOWNLOAD_DIR:?}"
  umask 077
  pending=$(mktemp "$RELEASE_DIR/feedback.env.XXXXXX")
  trap 'rm -f "$pending"' EXIT
  sh backend/ai-service/scripts/prepare_feedback_release.sh "$MODEL_DOWNLOAD_DIR" > "$pending"
  mv "$pending" "$RELEASE_DIR/feedback.env"
)
~~~

3. 성공한 경우에만 다음 단계로 갑니다. 성공 파일에는 revision 전용 외부 볼륨 이름과 `FEEDBACK_THRESHOLD=0.50`만 있습니다. 기존 볼륨도 소유 라벨·파일 해시를 다시 확인하고, 누락 파일은 볼륨 안에서 임시 복사·검증 후 rename합니다. 동시 설치는 디렉터리 잠금으로 막으며, 강제 종료로 잠금이 남으면 설치 컨테이너가 없는지 확인한 뒤 `.feedback-stage`만 정리하고 재시도합니다.
4. 기존 프로젝트명·`.env`·Compose 파일 순서·이미지 선택을 유지합니다. **같은 배포 셸에서** `set -a; . "$RELEASE_DIR/feedback.env"; set +a`로 값을 적용하고 파일 목록 마지막에 feedback 오버레이를 더합니다. `docker compose config --quiet`를 먼저 실행하고, `up --wait`는 AI의 내부 인증 readiness까지 기다립니다.
5. 준비 실패 시 기존 컨테이너·릴리즈 설정을 유지합니다. 교체 후 장애면 이전 이미지·Compose 조합과 그 릴리즈의 볼륨 이름·임계값을 함께 복원하고 이전 볼륨은 보존합니다.

**인프라 연동 경계**: develop CD(`.github/workflows/publish-images.yml`)는 CI 성공 후 SSH로 Compose 파일을 보내지만 전송 목록에 feedback 오버레이·적재기가 없습니다. AWS prod + demo 수동 배포는 [시연 인프라 PR #1039](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/pull/1039), main CD는 [이슈 #919](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/issues/919)에서 다룹니다. main과 develop의 CD 정의가 다르므로 workflow_run을 받는 기본 브랜치 경로도 확인합니다. 인프라 담당자가 대상 환경·실행 계정을 정한 뒤 준비 명령·파일 전송·오버레이 선택·롤백 복원을 연결하며, 모델과 API가 포함된 이미지가 게시된 뒤에만 오버레이를 씁니다.

### #919 AWS 시연 서버에 연결할 때

- develop CD는 기존 Tailscale 개발 서버 전용입니다. 모델이 준비된 환경에서만 오버레이가 워커를 켜고, 양쪽 모델 readiness가 성공해야 Content가 기동합니다.
- 시연 서버는 #999와 #1039를 포함하는 이미지·Compose 버전을 고정합니다.
- 적용 전 Flyway 이력에서 V48이 콘텐츠 이벤트 SQL인지, 적용된 V49·V50의 이름·체크섬이 배포본과 같은지 확인합니다. 과거 댓글용 V48이 있으면 중지합니다. 모델을 꺼도 Flyway는 돌므로 개발 서버도 확인합니다.
- 모델 읽기 토큰은 지정 Private HF 저장소만 읽게 발급하고 #919의 S3·CloudFront용 AWS 자격과 분리합니다.
- 인프라 담당자는 CPU·메모리·디스크, ghcr 이미지 digest, DB 이력, 이전 릴리즈 복원 가능 여부를 확인합니다. 사전 확인은 `free -h`·`df -h`·`docker info`·`docker system df`·`docker compose ps`와 `content_schema_history` 조회로 충분하며 서버 `.env`나 컨테이너 환경 전체 출력은 필요 없습니다.

승인 후 **EC2 배포 계정**으로 실행합니다. `~/storyfork`에는 #1039의 다섯 Compose 파일, 같은 릴리즈의 `docker-compose.feedback.yaml`, 기존 서버 `.env`를 두고, 앱 소스와 `scripts/feedback_release/artifact_sha256.csv`는 같은 Git revision에서 준비합니다. 준비 명령으로 `feedback.env`가 완성된 뒤 진행합니다.

~~~bash
set -eu
cd ~/storyfork
set -a
. "${RELEASE_DIR:?}/feedback.env"
set +a
stack() {
  docker compose --env-file .env -f docker-compose.yaml -f docker-compose.prod.yaml \
    -f docker-compose.demo.yaml -f docker-compose.feedback.yaml "$@"
}
stack config --quiet
stack pull
stack up -d --no-build --wait --wait-timeout 600
# 백엔드 재생성으로 web이 오래된 upstream을 유지하면 #1039의 web 재시작 절차 적용
~~~

승인된 Content DB 읽기 세션에서 확인합니다. 신규 DB나 V48 이전 DB는 행이 없을 수 있고, 있으면 `V48__content_event_detail.sql`·`V49__episode_comment_feedback.sql`·`V50__comment_primary_aspect.sql`·`V51__archive_hidden_comment_feedback.sql`과 대조합니다.

~~~sql
SELECT version, script, checksum, success
FROM content_schema_history
WHERE version IN ('48', '49', '50', '51')
ORDER BY installed_rank;
~~~

### 세 모델을 사용하는 댓글 분석 v2

- Hugging Face 자격은 Private 저장소 읽기 권한만 줍니다. 고정 revision은 `795bb53d984db50eb2f0575bedf102711b147653`입니다.
- 서비스 중지 전에 아래 명령을 실행합니다. 다운로드 파일 9개의 크기·SHA256과 각 볼륨의 SHA256이 맞아야 설정 파일이 생기며, 표준 출력에는 볼륨 이름과 임계값만 있습니다.

```sh
set -eu
sh backend/ai-service/scripts/prepare_feedback_multi_release.sh "$MODEL_STAGING_DIR" > feedback-release.env.next
mv feedback-release.env.next feedback-release.env
```

- 기존 배포 조합에 `--env-file feedback-release.env`와 마지막 오버레이 `-f infrastructure/docker-compose.feedback-multi.yaml`을 더합니다. v1·v2 오버레이 중 하나만 씁니다.
- v2 워커는 내부 인증 배치 API v2를 부르고 AI readiness에 의존합니다. 배포 전 이미지 digest·Flyway 이력·가용 메모리를 확인합니다. 모델 셋이 같으면 같은 이름의 볼륨을 재사용합니다.
- 롤백은 이전 이미지 digest·환경 파일·v1 오버레이·기존 G2 볼륨을 함께 복구합니다. V52는 추가 테이블과 nullable 포인터만 도입하며 과거 댓글 자동 재분석·역마이그레이션은 하지 않습니다.

## 검증

로컬은 변경·직접 영향 범위의 **단위 테스트만** 실행합니다. TestClient·HTTP는 통합 계층(`integration` marker)이라 CI가 실행합니다. 정책은 [공통 검증](../../docs/development.md#검증)을 따릅니다.

```bash
uv run --locked --extra dev python -m pytest -m 'not integration' tests/generation/test_agent.py -k missing_key
```

| 계층 | 규칙 |
|---|---|
| 로컬 단위 | 제공사·로컬 모델은 monkeypatch 대역. 실제 네트워크·키 없음 |
| CI | AI 서비스가 선택되면 lock 검사 후 `-m 'not integration'` → `-m integration`을 각각 한 번. 워크플로가 이 디렉터리에서 `uv run --locked --extra dev python -m pytest`를 직접 호출 |
| 시스템 회귀 | AI 키·모델을 빈 값으로 고정해 명시적 503과 DB 실패 상태 확인, 유료 모델 호출 없음. AI 계약 변경 시 Content·web 소비자와 HTTP 시스템 회귀도 선택 |
| 실제 모델 | 기능별 수용은 개발용 데이터·키·호출 상한을 정해 별도 검증([집필 AI 로드맵](../../docs/writing-ai-architecture/05-implementation-roadmap.md)) |

테스트 배치는 [구현 경계 — 테스트 배치](docs/agent-structure.md#테스트-배치)를 봅니다.
