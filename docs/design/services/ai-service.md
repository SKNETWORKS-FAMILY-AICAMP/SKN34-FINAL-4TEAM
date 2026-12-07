# AI Service 설계 (현재 실행 모듈: `ai-service`)

[메인 README](../../../README.md) · [문서 목록](../../README.md)

AI Service는 Python·FastAPI 앱으로, Content·운영이 허용한 문맥에서 생성·시뮬레이션·검토 결과를 **후보**로 돌려줍니다. 정본 수정·권한·발행·정산은 판단하지 않으며, 작가가 승인한 쓰기만 그 작가의 권한으로 Content MCP에 요청합니다.
모듈별 실행 경계는 [AI 구현 경계](../../../backend/ai-service/docs/agent-structure.md), 집필 AI 구조는 [집필 AI 아키텍처](../../writing-ai-architecture/02-ai-architecture.md)를 봅니다.

## 한눈에 보기

| 기능 | 모듈 | 내부 API(`/internal/v1`) | 호출자 |
|---|---|---|---|
| 집필 AI 채팅(오케스트레이션) | `orchestration/` | `POST /orchestrations`, `/orchestrations/stream`, `/conversations/**` | Content |
| 원고 제안·새 원고·부분 수정 | `generation/`, `writing/` | `POST /proposals`, `/writing/drafts`, `/writing/patches` | Content |
| 초기 세계관 후보 추출 | `initial_world/` | `POST /initial-world/extractions` | Content |
| 원고 임베딩(Story Q&A) | `story_qa/` | `POST /manuscript/embeddings` | Content |
| 회차 원고 전처리 | `preprocessing/` | `POST /preprocessing/jobs`(202, Celery) | Content |
| 이미지 생성·표지 검사 | `images/` | `POST /images/jobs`(202, Celery), `/images/cover-moderation` | Content |
| 설정집 AI 검토·인물 문서 채우기 | `world_review/` | `POST /world-reviews`, `/world-reviews/fill` | Content |
| 작품 태그 제안 | `work_tags/` | `POST /work-tags/suggestions` | Content |
| AI 자율 연재 | `serial/` | `POST /serial/{choices,summaries,simulations,episodes}` | Content |
| 댓글 피드백 분류(DEC-62) | `comment_feedback/` | `/comments/feedback/*`(v1·v2) | Content 워커 |
| 심의 등급 | `rating/` | `POST /ratings` | 오케스트레이션 `rating` 단계 |
| 웹 조사 | `research/` | `POST /research/web` | 오케스트레이션(단독 호출자 없음) |
| 회귀 평가·누설 판정 | `evaluation/` | `POST /evaluations`(202), `/evaluations/leak-check` | 운영 |
| 운영 정기 작업 접수 | `jobs/` | `POST /jobs`(202, Celery) | 운영 |
| 프롬프트 자동 개선(GEPA) | `optimization/` | `POST /optimizations`(202) | 운영 |
| 프롬프트 기본 모델 조회 | `prompt_models/` | `GET /prompts/default-models` | 운영 |
| Health | `health/` | `GET /health` | Core |

- Health를 뺀 모든 내부 API는 `X-Internal-Token` = `INTERNAL_TOKEN`을 상수 시간 비교로 검사하고, 맞지 않으면 403입니다.
- 작가 권한이 필요한 호출은 Content가 `X-User-Authorization`으로 사용자 Bearer를 함께 보냅니다.

## 실행 구조

```mermaid
flowchart LR
    Content["Content"] -->|"X-Internal-Token"| API["ai-service<br/>FastAPI :8000"]
    Ops["운영"] -->|"X-Internal-Token"| API
    API -->|"preprocessing 큐"| W1["ai-worker"]
    API -->|"jobs 큐"| W2["ai-jobs-worker"]
    API -->|"storyfork.images 큐"| W3["image-worker"]
    API -->|"/mcp, 사용자 Bearer"| MCP["Content MCP"]
    W1 -->|"진행·결과 콜백"| Content
    W3 -->|"이미지 결과 콜백"| Content
    W2 -->|"/internal/v1/jobs/runs"| Ops
    API --> CP[("storyfork_ai<br/>대화 체크포인트")]
    API -.->|"추적"| LF["Langfuse"]
```

| 프로세스 | 역할 | 동시성 |
|---|---|---|
| `ai-service` | 내부 API. 모델 클라이언트는 요청 때 만든다 | — |
| `ai-worker` | Celery `preprocessing` 큐: 회차 원고 전처리 | `AI_PREPROCESSING_CONCURRENCY`(기본 3) |
| `ai-jobs-worker` | Celery `jobs` 큐: 회귀 평가·프롬프트 개선·운영 정기 작업 | `AI_JOBS_CONCURRENCY`(기본 4) |
| `image-worker` | Celery `storyfork.images` 큐: 이미지 생성, S3 저장 | 1 |
| `ai-eval-seed` | 평가 세트를 Langfuse Dataset으로 등록하는 1회성 작업(10초 간격 최대 30번 재시도) | — |

큐에 올리지 못하면(브로커 연결·인증 실패) 202로 숨기지 않고 503을 돌려줍니다. 브로커는 Core와 같은 RabbitMQ입니다.

## 책임과 문맥 경계

| AI Service | Content·운영과 사용자 |
|---|---|
| 인물 행동·대화와 전개, 원고 문장·상태 변화의 제안 생성 | 작품·문서·회차·버전·Fork 정본, 권한·발행·채택의 최종 판단 |
| 요청에 허용된 설정 문서·원고·관계만 사용 | 대상 작품·기준 시점·인물별 인지 범위를 정하고 접근을 통제 |
| 구조화 결과·근거·사용량·실패를 실제 상태로 반환 | 결과 검토, 기준 버전 재검증, 새 버전·관계 반영 |

- 콘텐츠 정본은 Content API와 MCP로만 읽고 씁니다. DB에 직접 접근하지 않습니다.
- 모델이 보낸 항목 ID나 다른 작업의 ID는 권한 증명이 아닙니다. 조회 오류를 빈 결과로 바꾸지 않습니다.
- 운영 목적 검사·평가는 운영의 요청입니다. 모델 판정은 운영의 최종 판단이나 정본 반영 성공을 뜻하지 않습니다.
- 브라우저는 AI를 직접 호출하지 않습니다.

## 집필 AI 채팅

![다중 AI 에이전트 구조: 작가 요청 → Decision Guard 요청 확인 → 총괄 AI가 전문 AI(Q&A·원고 검수·세계관 검토·집필·조사·심의 등급·인물 시뮬레이션) 호출 → 제안 카드 → 승인한 것만 반영](../../deliverables/plan/assets/fig09-agents.png)

| 단계 | 동작 |
|---|---|
| Decision Guard | `prompt_injection`·`sensitive_data`·`unsafe`만 거절합니다. 인사·잡담·창작 고민은 메인이 짧게 답합니다(DEC-60) |
| 메인 에이전트 | 작가가 보는 화면(`page`)과 내용을 받고, `ask_*` 업무 Agent를 불러 답을 종합합니다. 서로 독립인 조회는 동시에 부릅니다 |
| 업무 Agent | Q&A·Writing·웹 조사·Review는 LangChain `create_agent` + 공통 미들웨어(추적·사용량·오류 변환)로 실행합니다(DEC-52) |
| MCP 도구 | 읽기 6개는 자동, 쓰기 4개(`world_studio_edit_draft`·`work_update`·`story_plan_create`·`story_plan_update`)는 작가 승인 뒤 실행합니다. 원고는 `ask_writing` + 승인으로만 고칩니다(DEC-59) |
| 승인 카드 | 작가는 제안 일부만 고르거나 다시 쓰게 하거나(원고, 턴당 2회) 글을 고쳐 승인할 수 있습니다(DEC-36) |
| 재시도 | 채팅 안의 일시 장애는 1초 뒤 한 번, 업무 Agent 출력 문제(502)는 그 업무를 한 번 더 부릅니다. 채팅 밖 호출은 재시도하지 않습니다(DEC-61) |
| 대화 상태 | LangGraph PostgresSaver가 `AI_CHECKPOINT_DATABASE_URL`(`storyfork_ai`)에 저장합니다. 값이 없으면 대화 요청은 503입니다 |

## 인물 시뮬레이션·설정 추출

- 진행자는 장면과 사건 흐름을 조율하고, 인물은 자신의 성격·목표·그때 아는 사실과 관계로 행동·대사를 제안합니다. 인물마다 서버나 에이전트를 복제하지 않습니다.
- 한 인물만 아는 사실, 관찰하지 않은 대사·속마음, 미래 사건을 다른 인물 입력에 섞지 않습니다. 실행 중 임시 상태는 확정 관계에 자동 반영하지 않습니다([인물 시뮬레이션 계약](../character-simulation-contract.md)).
- 기억 회상은 NovelBrain이 맡습니다. 인물 시점 회상은 BM25와 E5 벡터 순위의 RRF 뒤 인물 시점 필터를 겁니다(DEC-64).
- 플롯에 예정된 관계 변화는 확정 사건·관계와 구분합니다. 시뮬레이션 결과는 작가 승인 뒤에만 Content MCP로 초안에 반영합니다.
- 회차 원고 전처리는 작가가 시작 때 한 번 승인하면 추출부터 적재까지 자동으로 진행하고, 작가는 적재된 결과를 고칩니다(DEC-50).
- 인물 정보가 부족하거나 출력이 검증을 통과하지 못하면 근거 부족 또는 실패로 구분합니다. 근거 ID가 허용 범위에 있어도 사실성과 누설 방지가 입증되지는 않습니다.
- 독자 Fork 창작 화면의 원작 옆 AI 채팅(DEC-29)은 미구현입니다.

## 모델·기술 스택

| 항목 | 값 |
|---|---|
| 업무 Agent·Decision Guard·나레이션·검사·요약 | `gpt-6-luna`(`OPENAI_MODEL`) |
| 시뮬레이션 인물 대사(act) | `gpt-6.1-terra`(`SIMULATION_ACT_MODEL`로 덮어씀) |
| 회귀 평가 채점 | `EVALUATION_JUDGE_MODEL`(비우면 `OPENAI_MODEL`), 허용 오차 `EVAL_TOLERANCE`(기본 0.1) |
| 프레임워크 | FastAPI, LangChain(`create_agent`, `langchain-openai`), LangGraph(`StateGraph`, `langgraph-checkpoint-postgres`), Celery, `openai-agents`(MCP 클라이언트), Langfuse SDK |
| 로컬 모델 | `intfloat/multilingual-e5-small`(원고 검색), ONNX Runtime(댓글 피드백 분류) |

## 실패·보안·관측

- 모델 실패·시간 초과·거부·취소·근거 부족·스키마 위반을 성공으로 숨기거나 부분 결과를 확정하지 않습니다.
- 원고·피드백·조회 결과는 신뢰할 수 없는 데이터로 다룹니다. 비밀값·개인정보를 로그나 브라우저에 노출하지 않습니다.
- 모델 API 키는 AI 런타임에만 주입합니다.
- 크레딧 원장·정산은 Core, 콘텐츠 작업·채택·저장은 Content, 운영 검사·평가 작업은 운영이 소유합니다. AI는 실행 상태·사용량·결과만 돌려줍니다.
- Langfuse 추적은 키가 있을 때만 켭니다. 질문·원고 인용·답변 본문은 기록하고 설정·현재 관계 본문은 참조만, 회원 계정 정보·비밀값은 기록하지 않습니다. trace `user_id`는 회원 UUID입니다(DEC-55).
- 계측·프롬프트 버전 적용·회귀 평가는 AI, 화면 통합·경고·작업 감시는 운영이 맡습니다([계약](../operations-llmops-contract.md)).

## 범위 밖·미구현

- 캐릭터챗 AI 응답(실서버는 준비 중 안내만).
- 피드백 AI 맞춤 응대(UC-15, DEC-22).
- 단일 작업에 무조건 다중 에이전트를 쓰거나 역할마다 서버를 만들지 않습니다.
