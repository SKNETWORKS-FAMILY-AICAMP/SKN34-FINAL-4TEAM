# STORYFORK AI Service

FastAPI 기반 내부 서비스입니다. Health와 내부 인증이 필요한 `POST /internal/v1/proposals` 생성 API를 제공합니다. 실행·검증 상태는 [콘텐츠 통합 안내](../../docs/content-integration.md)를 참고하세요.
현재 Core Service의 `core-api` 모듈이 Health와 콘텐츠 생성 API를 호출합니다. Compose에서 AI Service의 호스트 포트는 공개하지 않습니다.

## 목표 서비스 경계 (DEC-41)

[4개 서비스 구조](../../docs/design/service-boundaries.md)는 Core(회원·인증·크레딧·회원 알림), 별도 Kotlin/Spring Boot 콘텐츠 앱(창작·독서 정본·콘텐츠 인가·채택·발행), 별도 Kotlin/Spring Boot 운영 앱(문의·공지·신고 사건·운영 결정·감사·작업 감시), 이 Python AI 앱(모델 실행)으로 나뉩니다. 콘텐츠·운영은 필요한 AI 작업을 요청하며 호출·인증·사용량·정산·알림 계약은 후속 설계합니다. 현재 콘텐츠 호출자는 분리 전 `core-api`이며 별도 콘텐츠·운영 앱은 아직 없습니다. 아래 실행 명령·내부 토큰·Compose 경로는 현행 구성입니다.

## 실행과 검증

Python `>=3.11,<3.15`와 uv를 사용합니다.

```bash
uv sync --locked --extra dev
uv run --locked uvicorn app.main:create_app --factory --reload --port 8000
# 회차 원고 전처리(Celery 큐 preprocessing)는 AI_CELERY_BROKER_URL·CONTENT_SERVICE_BASE_URL을 설정하고 워커를 따로 띄운다(Compose 동시 작업 수는 AI_PREPROCESSING_CONCURRENCY, 기본 3)
uv run --locked celery -A app.preprocessing.worker worker -Q preprocessing --concurrency=1 --loglevel=INFO
# 작업 실행(회귀 평가·운영 정기 작업, Celery 큐 jobs)은 AI_CELERY_BROKER_URL·OPERATIONS_SERVICE_BASE_URL·INTERNAL_TOKEN을 설정하고 워커를 따로 띄운다(Compose는 AI_JOBS_CONCURRENCY, 기본 4)
uv run --locked celery -A app.jobs.worker worker -Q jobs --concurrency=4 --loglevel=INFO
```

로컬 개발 검증은 변경·직접 영향 범위의 **단위 테스트만** 선택합니다. TestClient·HTTP는 통합 계층이며 로컬에서 통합/시스템·전체 suite·컨테이너를 실행하지 않습니다.

```bash
uv run --locked --extra dev python -m pytest -m 'not integration' tests/generation/test_agent.py -k missing_key
```

CI는 AI 서비스가 선택되면 lock 검사 후 pytest `-m 'not integration'` → `-m integration`으로 각각 한 번 실행합니다.
워크플로가 이 디렉터리에서 `uv run --locked --extra dev python -m pytest`와 해당 marker를 직접 호출하며 별도 runner·shell wrapper는 없습니다.
제공사 단위 테스트는 monkeypatch 대역이며 AI 계약 변경 시 Core·web 소비자와 실제 HTTP 시스템 회귀도 선택합니다.
시스템의 AI 키/모델은 빈 값으로 고정해 명시적인 503과 DB 실패 상태를 확인하며 유료 모델은 호출하지 않습니다.
자세한 선택/계층 정책은 [공통 검증](../../docs/development.md#검증)을 따릅니다. hosted `Required CI` 성공 확인 전에는 검증 대기입니다.

`GET /internal/v1/health`는 `{"status":"up","service":"storyfork-ai-service"}`를 반환합니다.
실제 흐름은 `HTTP → health/router.py → HealthResponse → JSON`입니다.
`app/main.py`는 FastAPI와 Health·generation router를 조립합니다. 시작 시 모델·네트워크 자원을 생성하지 않으므로
설정 객체·컨테이너·종료용 lifespan은 필요하지 않습니다.

## OpenAI와 향후 경계

[최신 MVP 설계](../../docs/design/design.md)의 최종 모델·제공사·에이전트 프레임워크는 미정입니다. **현재 생성 구현은 `openai` SDK의 Responses API를 사용**하며, 이는 전체 역할·다중 에이전트 구성을 확정한 것이 아닙니다. 집필 AI 복합 실행은 사용자 요청으로 LangGraph를, 인물 시뮬레이션의 장면 에이전트는 사용자 결정(2026-11-14, #362)으로 LangChain `create_agent` + 미들웨어를 쓰며(연출 결정은 `langchain-typesafe`로 OpenAI Decisions 호출), 그 밖의 에이전트 구성은 확정하지 않았습니다. `openai-agents` 의존성은 남아 있지만 현재 실행 코드에서 Agent를 구성하지 않습니다.
Health는 키 없이 시작하고 OpenAI 클라이언트를 만들거나 호출하지 않습니다.
루트 `.env`의 `OPENAI_API_KEY`와 `OPENAI_MODEL`은 생성 요청 시 AI 런타임에서만 읽습니다.
Core와 동일한 `INTERNAL_TOKEN`이 필요합니다. Responses API의 실제 모델·응답 ID·사용량을 반환하고 정본은 변경하지 않습니다. Health 성공은 모델 접근 성공을 뜻하지 않습니다.
직접 실행은 루트 `.env`를 자동으로 읽지 않습니다. AI에 필요한 `OPENAI_API_KEY`, `OPENAI_MODEL`, `INTERNAL_TOKEN`만 해당 터미널에 설정합니다. 자동 설정 전달은 공통 `docker-compose.yaml`과 prod/dev 조합을 사용합니다([인프라 안내](../../infrastructure/README.md)).
prod는 소스 빌드 이미지, dev는 CI가 게시한 `:develop` 이미지를 사용하며 둘 다 키·모델은 AI에만, 내부 토큰은 Core·AI에만 전달합니다. 공통/prod의 모델 기본값은 비어 있고 dev의 기존 `gpt-5.6-luna` 기본값은 유지합니다. 실제 모델 접근 검증을 뜻하지 않습니다.

콘텐츠 정본·콘텐츠 인가·채택·발행은 목표 콘텐츠 서비스, 회원·인증·크레딧·회원 알림은 Core, 운영 판단은 운영 서비스가 소유하며 AI가 직접 확정하지 않습니다. 현재 허용 문맥 구성·생성 작업 기록·제안 채택은 `core-api`의 콘텐츠 코드가 담당합니다. 향후에도 문서·원고와 그래프 관계는 같은 기준 버전·허용 범위를 따라야 하며 조회 경로는 후속 설계합니다. 장애를 정상 결과로 숨기는 fallback이나 Agent별 서버는 추가하지 않습니다.

LLMOps는 운영 영역이고 정본은 self-host Langfuse입니다. 운영 화면이 그 Public API로 통합하며 Spring Boot로 전체 기능을 재구현하지 않습니다([계약](../../docs/design/operations-llmops-contract.md)). AI 런타임은 요청마다 trace 하나를 남깁니다: 요청 루트 관측 하나가 요청 전체(SSE는 `done`까지)를 덮고, 루트와 모든 하위 observation에 회원 UUID·세션·기능 태그(`feature:<키>`)·metadata(`request_id`·`work_id`·`fork`)가 붙으며 상태(`success|failed|timeout`)는 루트의 metadata `status`입니다. 모델 호출은 generation(모델·사용량·프롬프트 버전)이고 모델 지시문은 Langfuse 프롬프트(`production` 버전, 이름 `<기능>.<용도>`)를 읽어 씁니다. `LANGFUSE_PUBLIC_KEY`·`LANGFUSE_SECRET_KEY`가 없으면 추적을 끄고 코드의 지시문을 씁니다. 컨테이너를 종료(SIGTERM)할 때는 아직 보내지 않은 추적을 먼저 보내고 끝납니다.
구현 기준은 [AGENTS.md](AGENTS.md), [Agent 구현 경계](docs/agent-structure.md)를 따릅니다.

## 초기 세계관 추출 (5-B)

`POST /internal/v1/initial-world/extractions`는 기존 내부 토큰·OpenAI 설정으로 #219 Input을 받아 검증된 후보 Output만 반환합니다. 실제 모델 호출 경로는 구현했지만 유료 호출·추출 품질은 미검증입니다. 저장·승인·Content 실행 연결은 제외하며 [호출/실패 계약과 검증 한계](../../docs/design/initial-world-ai-extraction.md)를 따릅니다. 기존 이어쓰기 API는 유지합니다.

## 인물 시뮬레이션 턴 속도 스위치와 성적표 (#642)

턴 하나는 연출 결정(Decisions) → 대사·나레이션 생성 → 검사(위반 시 최대 2회 재생성)의 모델 호출을 차례로 기다린다. 모델은 `gpt-6-luna`로 두되 인물 대사(act)만 `gpt-6.1-terra`다(사용자 결정 2026-11-23, 근거 [원문 평가 §14](../../docs/evaluation/simulation-original.md#14-채점-모델-교체gpt-62-sol말투-기준ab-선택p1b-확인-2026-11-22), `SIMULATION_ACT_MODEL`로 덮어쓴다)(생성·검사·계획 호출은 `langchain-openai`의 `ChatOpenAI`, Responses API·`store=False`·자동 재시도 없음·strict JSON schema 구조화 출력), 아래 스위치가 대기 시간을 얼마나 줄이고 품질을 얼마나 잃는지
[성적표](../../docs/evaluation/simulation.md)로 잰다. 스위치는 **호출 때 읽고, 기본값(빈 값)은 지금 동작 그대로**다. `.env.example`에는 빈 기본값 주석으로 있고 compose는 이 값을 AI 컨테이너에 넘기지 않는다(성적표는 프로세스 환경에서 직접 읽는다. 채택하면 base compose·인프라 문서에 연결한다).

| 환경 변수 | 값 | 효과 |
|---|---|---|
| `SIMULATION_REASONING_EFFORT` | `none`·`minimal`·`low`·`medium`·`high`(비우면 `low`, 시뮬레이션 v2 기본값) | 계획·인물 턴·나레이션·검사 호출(`agent._parse`의 `ChatOpenAI`, Responses API)에 `reasoning={'effort': 값}`을 보낸다. 그 밖의 값은 모델을 부르기 전에 503 설정 오류다 |
| `SIMULATION_SKIP_FORCED_DIRECTOR` | `1` | `service.rules`가 고를 턴을 하나로 정했고 그 턴이 대사가 아니면(시작·메모·비트 전환·마무리) 연출 모델을 부르지 않는다. 시점은 직전 턴 시점이고 없으면 전지적이다. 독백은 직전 시점이 인물 시점일 때만 생략한다(`director.forced`) |
| `SIMULATION_WORLD_CACHE` | `1` | 대화 모드에서 resume마다 다시 읽는 세계관(`world_studio_read` 둘)을 프로세스 안에서 재사용한다. 목록(`world_studio_list`)은 매번 부르고, 그 `draftRevision`이 같고 `relationshipStatus`가 `current`일 때만 (세계관, 기준 회차) 칸을 쓴다. 고친 세계관은 revision이 올라 다음 요청에 반영된다(#356). Fork 이어받기와 원고 발췌 검색은 캐시하지 않는다(칸은 32개까지) |
| `SIMULATION_SKIP_NARRATION_CHECK` | `1` | 전지적(omniscient) 나레이션 턴은 검사 모델을 부르지 않고 통과로 붙인다. 서버 규칙 검사(`_problem`)와 인물 시점 나레이션·독백·대사의 검사는 그대로다 |
| `SIMULATION_ACT_BASE_URL` | OpenAI 호환 제공사 주소(예 `https://hemmingway.io/v1`, 비우면 OpenAI) | **인물 대사(act) 호출만** 그 제공사로 보낸다. 제공사에는 Responses API가 없어 Chat Completions로 보내고 추론 강도는 `reasoning_effort`로 보낸다(`store`는 보내지 않는다). 계획·나레이션·검사는 OpenAI 그대로다. 길이 초과·콘텐츠 필터·깨진 JSON 응답은 502, 제공사 오류는 503이다(고쳐 읽거나 OpenAI로 다시 보내지 않는다) |
| `SIMULATION_ACT_API_KEY` | 그 제공사의 키 | base URL이 있으면 필수다(없으면 모델을 부르기 전에 503 설정 오류). `OPENAI_API_KEY`를 외부 제공사로 보내지 않고, base URL이 없으면 이 키는 쓰지 않는다(제공사 키를 OpenAI로 보내지 않는다) |
| `SIMULATION_ACT_MODEL` | act 호출의 모델(비우면 base URL이 없을 때 `gpt-6.1-terra`, 있을 때 `OPENAI_MODEL`) | **act의 기본 모델은 terra다**(`agent.ACT_MODEL`, 사용자 결정 2026-11-23). luna로 되돌리려면 `SIMULATION_ACT_MODEL=gpt-6-luna`. base URL 없이 모델만 정하면 act만 그 OpenAI 모델을 쓴다(Responses API). 평가 도구는 act를 그 모델의 단가로 센다 |
| `SIMULATION_ACT_THINKING` | `off`(비우면 제공사 기본) | base URL이 있을 때만 읽는다. `off`면 제공사의 생각을 끈다(`enable_thinking=false`를 `extra_body`로 보낸다): Hemmingway는 생각 토큰이 출력 토큰에 섞여 비용·지연이 3~5배라 끈 조건이 luna와 길이·지연이 맞는다. 그 밖의 값은 모델을 부르기 전에 503 설정 오류다 |

성적표 실행기는 [`eval/simulation/`](eval/simulation/README.md)에 있다(`prepare`·`estimate`·`run`·`report`, 해리 포터 원문 기반 세계관은 `build-hp`·`show-hp`·`seed-hp`와 `--world hp`). `run`·`build-hp`는 실제 OpenAI를 부르므로 비용 승인 뒤에만 쓴다(OpenAI 상한에 닿으면 `--via ocx`로 이어 받는 안내가 나온다).
스위치마다 켰을 때·껐을 때의 호출 수를 단위 테스트가 단언한다: `uv run --locked --extra dev python -m pytest -m 'not integration' tests/simulation eval/simulation`.
소설 원문을 정답으로 하는 평가 세트(①대사 ②연출 ③나레이션·독백 ④검사)는 `eval/simulation/orig_cli.py`이고 설계·결과·후보 비교는 [원문 기반 평가](../../docs/evaluation/simulation-original.md)다. 거기서 채택한 변경은 인물 대사 검사 입력의 금지 목록 상한(`service.FORBIDDEN_LIMIT`=20, `service.check_payload`, #646)과 인물 대사(act)의 기본 모델 `gpt-6.1-terra`(`agent.ACT_MODEL`, 사용자 결정 2026-11-23, [§16](../../docs/evaluation/simulation-original.md#16-인물-대사act-기본-모델을-gpt-61-terra로-2026-11-23-사용자-결정)) 둘이다. 2026-11-25에는 #646 후속으로 인물 입력의 관계 줄 상한(`service.RELATION_LIMIT`=48: 같은 장면 인물과의 관계는 늘 싣고 나머지는 장면과 BM25가 맞는 순)과 독백·전지적 나레이션 검사의 금지 목록 상한(같은 `FORBIDDEN_LIMIT`)도 서비스에 넣었다. 이 둘은 평가 전이고 재측정 계획은 [성적표 §8.8](../../docs/evaluation/simulation.md#88-646-장면-관련분만-싣기-측정-계획)이다. v1 → v2 → v3 요약과 그림은 [v3 보고서](../../docs/evaluation/simulation-v3.md)다. act·나레이션 지시문 제안(P1·N3)은 Langfuse 새 버전이라 운영 화면에서 등록·승격해야 쓰이고(절차는 [v3 보고서 6장](../../docs/evaluation/simulation-v3.md#6-운영-화면에서-p1n3-반영하는-절차)) V4(초안 → 병렬 수정) 시험은 평가 전용이라 서비스는 그대로이며, 결과는 [원문 기반 평가 §13](../../docs/evaluation/simulation-original.md)·[V4 보고서](../../docs/evaluation/simulation-v4-draft-parallel.md)에 있고, 채점 모델을 `gpt-6.2-sol`로 바꿔 다시 쟀을 때 달라진 판단은 [원문 기반 평가 §14](../../docs/evaluation/simulation-original.md#14-채점-모델-교체gpt-62-sol말투-기준ab-선택p1b-확인-2026-11-22)다.
원문에서 실제 전처리(`extract`·`resolve`·`organize`)로 세계관을 만들고 그 세계관으로 인물 대사·나레이션·독백을 시뮬레이션하는 통합 평가는 `eval/simulation/pipe_cli.py`(`estimate`·`build`·`run`·`report`, 손라벨 세계관과 같은 문항 짝 비교, `--via ocx`는 금액 0)이고 설계·점수·비용 어림·스모크는 [통합 평가](../../docs/evaluation/pipeline-eval.md)다.

## 회귀 평가·누설 판정 (DEC-55)

운영 서비스가 부르는 내부 API입니다([계약](../../docs/design/operations-llmops-contract.md)). Langfuse 4.x(`events_only`) 기준이며 `ragas`·`deepeval`은 `--extra eval`입니다(AI 이미지에는 설치하고, 단위 테스트는 설치 없이 통과합니다).

| 경로 | 내용 |
|---|---|
| `POST /internal/v1/optimizations` `{prompt, version, maxMetricCalls}` | 프롬프트 자동 개선(GEPA, #823, [계약](../../docs/design/operations-llmops-contract.md#프롬프트-자동-개선-823-2026-11-24-사용자-결정))을 접수합니다. `character_simulation.act`·`narrate`만 되고(아니면 422) 같은 프롬프트가 실행 중이면 409 `{"detail": …}`, 아니면 Celery 큐(`jobs`) 태스크 `optimization.run`(`acks_late=False`)을 올리고 `202 {accepted: true}`입니다(올리지 못하면 503). `ai-jobs-worker`가 최적화 풀(Langfuse Dataset `optimize.<세트>`, 키가 없는 로컬 오프라인 평가는 `app/evaluation/datasets/optimize/*.jsonl`)로 GEPA를 돌려 새 버전(라벨 없음)을 저장하고 게이트 세트 회귀 평가 Run 1회까지 하며 결과는 trace `prompt_optimization`에 남습니다 |
| `POST /internal/v1/evaluations` `{dataset, prompt, version}` | 평가 세트·프롬프트 버전·설정을 확인한 뒤 Celery 큐(`jobs`)에 올리고 `202 {runName}`을 먼저 돌려줍니다(올리지 못하면 503). `ai-jobs-worker`가 평가하며 서버를 재시작해도 큐에 남아 이어 실행됩니다 |
| `POST /internal/v1/evaluations/leak-check` `{response, references[], question?}` | 응답이 비공개 참조를 드러내는지 GEval 한 번으로 판정해 `{suspected, reason}`을 돌려줍니다. 사용자 질문 원문 `question`(선택)을 주면 질문에 이미 나온 이름을 되풀이하거나 근거가 없다고 답한 응답은 의심하지 않고 비공개 참조의 내용을 새로 알려 줄 때만 의심합니다 |

결과는 Langfuse Experiments API(`GET /api/public/experiments?fromStartTime=…&name=<runName>&fields=core,metadata,scores`)로 읽습니다.

- 실험 이름은 `runName`(`<프롬프트>@v<버전>-<UTC yyyymmddTHHMMSSZ>-<hex6>`)이고 `fields=metadata`로 읽는 `metadata`에는 `prompt`·`version`·`dataset`·`tolerance`·`baselineRun`·`baselineVersion`(모두 문자열)을 실어 보냅니다(서버가 돌려주는 모양은 실서버 확인 전).
- Run 수준 점수는 `scores`에 있고 실험 id(`Experiment.id`)를 `datasetRunId`로 단 것입니다(Scores v3는 `experimentId`). `passed`(BOOLEAN, metadata `failedItems`·`totalItems`·`tolerance`·`baselineRun`·`baselineVersion`)와 지표 평균(NUMERIC, metadata `baseline`·`delta`·`tolerance`)이며, `qa.` 평가 세트는 `faithfulness`·`context_precision`, `simulation.act`는 `voice`·`intent`·`pov_ok`, `simulation.narrate`는 `style`·`info`·`pov_ok`, `extraction.extract`는 `recall`·`quote_ok`, 그 밖은 `geval`입니다. `passed`가 없으면 실행 중입니다.
- 항목 점수는 항목 trace에 같은 이름으로 남습니다.

평가 세트는 `app/evaluation/datasets/*.jsonl`(저작권 만료 작품이고, 시뮬레이션 두 세트는 CC BY-SA 3.0 SCP 이야기도 섞여 있어 항목마다 `metadata.license`·`metadata.source`가 있습니다)이고 `python -m app.evaluation.seed`로 Langfuse에 멱등 등록합니다(compose의 1회성 작업 `ai-eval-seed`가 `docker compose up`마다 자동으로 실행합니다). 자동 개선 풀 `app/evaluation/datasets/optimize/*.jsonl`도 Dataset `optimize.<파일 이름>`으로 함께 등록해 운영 화면 업로드가 닿게 합니다(#868). Langfuse에 같은 id·input·expectedOutput·metadata의 문항이 이미 있으면(Langfuse가 저장하는 값으로 견줍니다: 따옴표로 감싼 대사 정답은 Langfuse가 바깥 따옴표를 벗겨 저장하고 실수는 16자리까지만 남깁니다) 올리지 않아(올리면 문항 시각이 바뀌어 배포마다 기준 Run이 무효가 됩니다) 로그에는 `<세트>: 항목 N개 중 M개 올림`으로 실제로 올린 수가 남습니다. 통과 판단의 기준 Run은 production 버전의 끝난 Run 가운데 **평가 세트의 마지막 문항이 만들어지거나 바뀐 뒤에 시작한 것**만 유효하고, 없으면 같은 작업에서 production 버전을 먼저 평가해 기준으로 삼으니 평가 Run이 둘이라 비용이 두 배입니다(production 버전 자신을 평가하면 비교하지 않습니다). 설정은 `OPENAI_API_KEY`·`OPENAI_MODEL`·`EVALUATION_JUDGE_MODEL`(채점 모델, 비면 `OPENAI_MODEL`)·`LANGFUSE_*`·`INTERNAL_TOKEN`이고 선택 `EVAL_TOLERANCE`(기본 0.1)가 있습니다.

**시뮬레이션 평가 세트**(`simulation.act`·`simulation.narrate`, 짝이 되는 지시문 `character_simulation.act`·`narrate`의 버전만 받고 아니면 422)는 업무 Agent 틀이 아니라 실제 서비스 호출(`app/simulation/agent`의 `act`·`narrate`에 그 버전 본문을 그대로 주고, act는 terra·구조화 출력)로 응답을 만들고 원문 평가 루브릭(`app/evaluation/rubric.py`)으로 한 번에 채점합니다. 지표는 모두 높을수록 좋고(act `voice`·`intent`, narrate `style`·`info`, 둘 다 `pov_ok`) 점수는 Ragas·GEval처럼 0~1로 기록합니다(1~5점은 (점수−1)/4, `pov_ok`는 그대로). 채점 입력은 항목 `metadata.judge`(인물·직전 장면·시점 위반 정답표)입니다. 세트·승격 절차는 [계약](../../docs/design/operations-llmops-contract.md)과 [v3 보고서 6장](../../docs/evaluation/simulation-v3.md)입니다.

**라우팅 평가 세트**(`decision_guard.routing`, 지시문 `decision_guard.judge`의 버전만 받고 아니면 422, #783)는 실제 Decision Guard 판정(`app/intent/service.judge`에 그 버전 본문)으로 만들고 정답(`expectedOutput {guard, capabilities}`)과 견줘 모델 없이 채점합니다: `guard`(일치 1·불일치 0), `precision`(고른 기능 중 맞은 비율)·`recall`(정답 기능 중 고른 비율), 분모가 비면 1입니다. `rejected`는 정답 `guard`가 `none`이 아닌 항목만 채점하며(거절했으면 1·허용했으면 0) 평균도 그 항목끼리만 구합니다(#888). 항목 `input`은 `{request, history?}`이고 history는 오케스트레이션이 보내는 이전 턴 모양(`{request, reply, features}`)입니다. 세트 구성은 [세트 안내](app/evaluation/datasets/README.md)입니다.

**추출 평가 세트**(`extraction.extract`, 짝이 되는 지시문 `manuscript_extraction.extract`의 버전만 받고 아니면 422, #824)도 업무 Agent 틀이 아니라 실제 서비스 호출(`app/manuscript_extraction/service.extract`에 그 버전 본문·모델을 그대로 주고 결과는 서비스와 같은 원문 인용 검증)로 만들고, **채점 모델 없이 코드**(`app/evaluation/extraction.py`)로 정답표와 대조합니다. 지표는 `recall`(상위 모델이 두 번 모두 뽑은 **설정다운** 정답의 재현율 — 일상 물건·줄거리 사건은 `kind`·`document` 필드로 가려 뺀다, 대상·진술·관계 평균)·`quote_ok`(검증을 통과해 남은 항목의 비율)이고 0~1이며, 정밀도·종류 일치·관계 방향·라벨·설정 밖 재현율(`outside`)은 `recall` 점수의 metadata에만 남깁니다. 항목은 회차 한 편(`input` = 모델 입력 그대로)과 정답표(`expectedOutput`)이고 세트 파일은 저작권 만료 작품뿐입니다: 게이트 세트 30회차와 자동 개선용 최적화 풀 157회차(`app/evaluation/datasets/optimize/`, `metadata.split` train 137·val 20, seed가 Dataset `optimize.extraction.extract`로 올리고 게이트와 겹치지 않음)이며 해리 포터·웹소설은 로컬 오프라인 평가 전용입니다(`eval/extraction/.data`). 만드는 법·정의·한계는 [추출 평가 세트](../../docs/evaluation/extraction-set.md), 정답표 빌더·CLI는 [`eval/extraction/`](eval/extraction/README.md)입니다.

## 작업 실행 큐 (운영 정기 작업·회귀 평가, 계약 §4)

`ai-jobs-worker`(ai-service와 같은 이미지, Celery 큐 `jobs`, 동시 실행 수 `AI_JOBS_CONCURRENCY` 기본 4)가 회귀 평가(`evaluation.run`)·프롬프트 자동 개선(`optimization.run`, 수십 분 걸려 `acks_late=False`)과 운영 정기 작업(`operations.run_job`)을 실행합니다. 원고 전처리 워커 `ai-worker`(`-Q preprocessing`)와 작업 큐를 분리합니다([계약](../../docs/design/operations-funnel-credit-contract.md)).

| 경로 | 내용 |
|---|---|
| `POST /internal/v1/jobs` `{runId, kind}` | 운영 스케줄러가 접수시킨 정기 작업 실행을 큐(`jobs`)에 올리고 `202`를 돌려줍니다(올리지 못하면 503). 워커가 운영 내부 `POST /internal/v1/jobs/runs/{runId}/execute`를 불러 운영이 기존 handler를 실행하고 상태를 기록합니다. 운영이 거절·장애로 답하면 태스크가 실패로 남고 자동으로 다시 하지 않습니다 |
| `GET /internal/v1/prompts/default-models` | 프롬프트 버전이 모델을 고르지 않았을 때 각 프롬프트가 실제로 쓰는 모델을 `{models: {<프롬프트 이름>: <모델|null>}}`로 돌려줍니다(#868). 기동 때 등록하는 모든 프롬프트(`app/prompts.py` SEEDS)가 있고 값은 호출 코드가 모델을 정하는 규칙의 환경·상수 쪽 그대로입니다: 대부분 `OPENAI_MODEL`(비면 `null`), 인물 시뮬레이션 호출은 `simulation.agent`가 정하는 값(act는 `SIMULATION_ACT_MODEL`, 비면 `ACT_MODEL`), Decisions를 부르는 `decision_guard.judge`·`character_simulation.direct`는 코드의 고정 모델입니다. 모델·Langfuse를 부르지 않고 운영이 프롬프트 화면의 `effectiveModel`을 채우려고 읽습니다 |

설정은 `INTERNAL_TOKEN`(운영이 AI를 부를 때와 워커가 운영을 부를 때 모두 `X-Internal-Token`)·`OPERATIONS_SERVICE_BASE_URL`(워커가 운영을 부르는 주소)·`AI_CELERY_BROKER_URL`이고 선택 `AI_JOBS_CONCURRENCY`가 있습니다.

## 댓글 피드백 이진분류

내부 호출자는 `POST /internal/v1/comments/feedback`에 `X-Internal-Token` 헤더와
`{"text":"이번 회차의 전개가 재미있네요."}`를 보낸다. 응답에는 양성 확률
`feedbackProbability`, 엄격한 초과 비교의 결과 `isFeedback`, `threshold`, `modelVersion`이 있다.
Content 댓글과 같은 길이 제한(공백 제거 후 UTF-16 기준 500), 모델 입력 최대 256토큰을 적용한다.
입력 오류는 422, 내부 토큰 오류는 403, 모델 미설치·무결성 오류·추론 실패는 503이다.

서비스 버전은 `service-binary-v13-5097-epoch3`이다. 워커마다 시작 시 이진 모델의 ONNX Runtime CPU 세션을
로드한다. 환경변수 `FEEDBACK_MODEL_DIR`의 기본값은 `/app/models/service-binary-v13-5097`,
`FEEDBACK_THRESHOLD`의 기본값은 0.50이다. 정확히 0.50인 댓글은 비피드백으로 처리한다. Docker에서는 번들 디렉터리를 해당 경로에 읽기 전용으로
마운트하고 컨테이너 사용자에게 디렉터리 탐색과 파일 읽기 권한을 부여한다. 기존 이미지의 manuscript
의존성을 사용한다. 로컬에서는 `uv sync --locked --extra manuscript --extra dev`로 설치한다.

오프라인 변환은 PyTorch 2.8, Transformers 4.57.6 및 ONNX 1.19.1 환경에서
`python scripts/export_feedback_model.py <서비스-원본-폴더> <새-번들-폴더>`로 실행한다.
원본 가중치·설정·토크나이저 해시를 검사하며 API는 검증된 ONNX 및 토크나이저 해시를 확인한다.
이 API는 DB를 읽거나 쓰지 않는다. 후속 분석 호출자는 이진 판정과 모델 버전을 함께 사용하고
항목·감정·공격성 결과는 각 모델이 실행될 때 별도로 기록한다.

Docker Desktop에서 호스트 경로를 직접 공유하기 어려우면 검증된 번들을 미리 담은 Docker 볼륨을
사용할 수 있다. `FEEDBACK_MODEL_VOLUME`에 그 볼륨 이름을 지정하고, 기존 인프라 Compose의
base 및 local 파일 뒤에 `infrastructure/docker-compose.feedback.yaml`을 병합한다. 이 선택 설정은
AI 서비스에만 볼륨을 읽기 전용으로 연결한다. 번들 디렉터리의 최상위에는 `model.onnx`,
`tokenizer.json`, `manifest.json`이 있어야 한다. 모델 파일은 이미지나 Git에 포함하지 않는다.

### 확정 댓글 파이프라인 배포

AI와 Content를 함께 적용한다. 기존 이진 단건 API의 요청·응답 형식은 유지한다.
배치 API는 내부 인증을 사용하는 POST /internal/v1/comments/feedback/batch 이다.
items에 서로 다른 id와 text를 1~32개 전달한다. Content 워커의 배치 크기는 8이다.
응답은 id, feedbackProbability, isFeedback, modelVersion, threshold, primaryAspect, aspectVersion을 가진다.
엄격한 초과 조건으로 통과한 행에만 G2를 적용한다. 음성의 primaryAspect는 null이다.

1. 동결 이진 ONNX 번들과 G2 원본 5,129건 체크포인트를 확인한다. G2는 역빈도 제곱근 가중 교차엔트로피로 학습된 기존 가중치를 사용한다. scripts/export_feedback_model.py에 --g2를 주면 검증된 설정·가중치에서 동적 배치 ONNX를 생성한다. 런타임은 8개 logit에 softmax 후 argmax를 적용한다.
2. 두 검증 번들(manifest.json, tokenizer.json, model.onnx)을 별도 읽기 전용 볼륨에 준비한다. FEEDBACK_MODEL_VOLUME, FEEDBACK_G2_VOLUME을 지정한다. AI에서 FEEDBACK_MODEL_DIR 및 FEEDBACK_G2_DIR로 각각 마운트되는지 확인한다. 임계값은 FEEDBACK_THRESHOLD로 설정한다. 시작 시 번들 SHA가 다르면 해당 모델이 필요한 요청은 503을 반환한다. 볼륨을 복구하고 AI 프로세스를 다시 시작한다.
3. 기존 Compose 파일에 infrastructure/docker-compose.feedback.yaml을 합쳐 설정을 검토한다. Content 승인 배포 시 V48(콘텐츠 이벤트), V49/V50(댓글 분석)을 순서대로 적용하고 새 댓글에 대해 단건→배치→저장→counts 조회를 점검한다. 대시보드는 DB 조회만 한다. 기존 댓글 전체를 일괄 재처리하지 않는다.
4. 배포 전에 실제 환경의 FEEDBACK_THRESHOLD를 0.50으로 확인한다. Compose 환경변수 변경은 AI 컨테이너를 재생성해 적용한다. 롤백 시 이전 배포에서 기록한 임계값과 번들 revision을 복구한다. 기존 결과에는 원래 임계값이 남으며 집계는 각 버전과 임계값을 구분한다. 감정·공격성 및 기존 멀티라벨 결과는 독립적으로 보존한다.

이전 개발 브랜치의 댓글용 V48이 이력에 있으면 적용을 중단한다. 해당 DB를 백업·보존하고 새 스키마에서 검증한다. 공유 DB에서 이력을 덮어쓰거나 자동 repair하지 않는다.

### 댓글 모델 다운로드와 외부 볼륨 준비

모델 공개 승인을 받아 HF 저장소에 올린 뒤, 다운로드 호스트에서 Python 3.11 이상, Hugging Face CLI(`hf`), 로컬 Linux Docker 엔진을 사용한다. 비공개 저장소는 읽기 권한으로 미리 인증한다. 다운로드와 캐시 공간은 각각 확인한다. 로컬 QA는 D 드라이브, Docker 호스트는 두 모델을 저장할 여유 공간이 필요하다.

~~~bash
# 저장소 루트에서 실행. WSL의 D 드라이브를 사용하는 예.
export HF_HOME=/mnt/d/STORYFORK-cache/huggingface
export HF_HUB_CACHE="$HF_HOME/hub"
export HF_XET_CACHE="$HF_HOME/xet"
docker pull busybox:1.37
python3 backend/ai-service/scripts/stage_feedback_models.py \
  "$HF_MODEL_REPO" "$HF_MODEL_COMMIT" /mnt/d/STORYFORK-checkpoints/feedback-downloads
~~~

`HF_MODEL_REPO`에는 승인된 파생 모델 저장소 ID를, `HF_MODEL_COMMIT`에는 두 번들이 함께 등록된 40자리 전체 커밋 SHA를 지정한다. 스크립트가 여섯 파일의 크기와 [고정 SHA256](scripts/feedback_release/artifact_sha256.csv)을 검증하고 revision별 볼륨에 적재한 뒤 볼륨 안의 해시를 재검증한다. 성공한 경우에만 표준 출력에 나오는 두 줄을 배포 설정의 `FEEDBACK_MODEL_VOLUME`, `FEEDBACK_G2_VOLUME`으로 사용한다. 기존 Compose가 두 볼륨을 읽기 전용으로 연결한다. 같은 revision 재실행은 유효한 파일을 보존하며, 손상된 기존 파일이나 소유 라벨이 다른 볼륨은 오류로 중단한다. 롤백 시 보존된 이전 볼륨 두 개와 당시 임계값을 함께 지정한다. [모델 카드 및 공개 범위](scripts/feedback_release/README.md)
