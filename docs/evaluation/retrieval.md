# 검색 품질 평가 (#825)

> 상태: **구현·측정 완료**(2026-11-24). 고정 원문·고정 스냅샷으로 **검색만** 평가한다. 화면(LLMOps)에서 실행하지 않고(버튼 없음) pytest·CLI와 이 문서의 표로 두며, 화면의 '에이전트별 평가' 표(#837)에는 'CI에서 확인'으로 표시한다(사용자 결정 2026-11-24).
> 생성 품질(프롬프트 버전 평가)은 [운영 LLMOps 계약](../design/operations-llmops-contract.md)의 회귀 평가가 맡고, §1은 그 둘을 에이전트별로 한곳에 모은 평가 목록이다(§1.1 표는 LLMOps 화면 표와 같다).

## 요약

- 검색 평가 대상은 AI 안의 순위 검색 둘이다: 시뮬레이션 기억 `recall`([NovelBrain](novelbrain-overview.md))과 Q&A 설정 발췌(운영 경로 `novelbrain.context(rank_settings=True)` → `orchestration.tools._qa_excerpts`. 설정 순서는 DEC-63부터 E5 코사인이고 그 전에는 질문 BM25였다. #1056 전에는 운영에서 부르지 않던 `story_qa.service.world_excerpts`를 쟀다). 새 세트는 만들지 않고 기존 한국어 62문항에 **MRR@5**를 더했다. 웹 검색은 제외, Content 벡터 검색은 후속이다.
- 인물 턴(3단계)은 DEC-64부터 확장 후보를 BM25와 카드·관계 벡터의 RRF로 줄 세운다: known(원고 문단) Recall@5 0.88·MRR@5 0.39, setting(설정 카드) 0.86·0.82, 미래·비목격 누설 0.00이다(§4.1, CI 대역 인코더와 실모델 E5의 값이 같다). 직전 구성(PPR+원고 벡터+BM25+필터)은 known 0.96·0.51, setting 0.86·0.65, 미래 누설 0.08이었다(§4 표). known은 낮아졌다: 원고 발췌가 벡터 없이 BM25 목록 하나에서만 점수를 받아 카드·관계에 밀린다.
- **MRR이 Recall@5로는 안 보이던 것을 보인다**(직전 구성): 정답 문단은 상위 5에 들지만 24문항 중 19문항에서 2위였다(1위는 인물 자신의 카드). 벡터만 쓰면 21문항에서 1위(MRR 0.92)다.
- Q&A 설정 발췌는 설정 질문 14문항 모두에서 정답 카드를 8건 안에 넣었고(실모델 E5 Recall@8 1.00·MRR@8 0.89, 직전 BM25 순서 0.92, CI의 대역 인코더 값은 1.00·0.90) 62문항 모두 기준 회차 뒤에 공개되는 설정이 새지 않았다.
- CI(AI 단위 레인)는 `tests/retrieval_eval`(14건, 모델·네트워크 없음, 약 2초)로 이 값이 임계값 아래로 내려가지 않게 지킨다(§6). Q&A 설정 발췌와 인물 3단계의 카드·관계 코사인은 E5 대신 낱말 겹침 대역 인코더로 같은 경로를 돌리므로 그 CI 값은 배선의 회귀 방지이고, E5 값은 §5(Q&A)·§4.1(인물 3단계)의 실모델 확인이다. 인물 3단계의 known 임계값은 새 측정값 바로 아래(Recall@5 0.87·MRR@5 0.39)로 낮췄다(§6). known 하락과 모르는 사건 노출은 먼저 반영하고 [#1102](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/issues/1102)에서 개선한다(사용자 결정 2026-12-03).

## 1. 평가 목록: 에이전트 × 모드 × 지표 × 세트

**모드**는 무엇을 채점하느냐다.

- **새 답변 생성**(고정 근거로 새 답변 생성): 항목의 고정 근거로 프롬프트 버전·모델이 새 답변을 만들게 해 채점한다. 프롬프트·모델을 바꿨을 때 나빠지지 않았는지 보는 LLMOps 회귀 평가이고 화면에서 실행한다.
- **원문 검색**(고정 원문 검색): 모델 없이 고정 원문·고정 스냅샷에서 검색 결과의 순위만 채점한다. 프롬프트·모델과 무관한 결정적 코드라 같은 입력이면 배포 전까지 값이 같으므로 화면에 실행 버튼을 두지 않고 pytest·CLI로 두며 CI에서 확인한다.
- 저장한 답변을 다시 채점하는 모드는 만들지 않는다(사용자 결정 2026-11-24). 평가는 항상 프롬프트 버전으로 새로 생성한다.

### 1.1 LLMOps 화면의 에이전트별 평가 표

LLMOps 화면 '프롬프트·평가'의 보기 '에이전트별 평가'(`&sub=evals`) 표와 같은 목록이다(화면의 행 이름은 프롬프트가 정해진 행이면 `evaluationName`이 그 프롬프트의 한국어 이름으로 바꿔 보이고, 이 표는 상수의 '에이전트 · 기능' 칸을 그대로 둔다)(프런트 `frontend/src/domain/entities/llmOpsEvalTable.ts`. 이 표를 고치면 그 상수도 고치고, 둘이 같은지 `llmOpsEvalTable.test.ts`가 본다).
에이전트마다 쓰는 평가 세트·지표가 다르다. 세트가 없는 에이전트도 숨기지 않고 '평가 세트 없음(후속)'으로 보인다. '최근 Run'은 화면이 평가 목록(최근 50건)에서 그 세트의 가장 최근 Run을 찾아 통과·미통과와 Run 상세로 보이는 칸이다.

| 에이전트 · 기능 | 모드 | 평가 세트(항목 수) | 지표 | 최근 결과 |
|---|---|---|---|---|
| 메인 에이전트 · `orchestration.main` | — | 평가 세트 없음(후속) | — | — |
| Decision Guard · `decision_guard.judge` | 새 답변 생성 | `decision_guard.routing`(49) | `guard`(거절 판정) · `precision`(기능 정밀도) · `recall`(기능 재현율) · `rejected`(정답이 거절인 항목만 거절 여부) | 최근 Run |
| Q&A · `story_context.answer` | 새 답변 생성 | `qa.grounding`(6) | `faithfulness`(근거 충실도) · `context_precision`(문맥 정밀도) | 최근 Run |
| Q&A · 비공개 설정 누설(Fork 응답) | 새 답변 생성 | `leak.spoiler`(5) | GEval 누설 점수 | 최근 Run |
| Q&A · 설정·관계 발췌(`_qa_excerpts`) | 원문 검색 | 한국어 62문항(설정 14·누설 62) | Recall@8 · MRR@8 · 비공개 설정 누설 | 버튼 없음 · CI에서 확인 — setting Recall@8 1.00 · MRR@8 0.90(CI는 대역 인코더, 실모델 E5 0.89), 누설 0건 |
| Q&A · 원고 벡터 검색(Content) | 원문 검색 | 평가 세트 없음(후속) | — | — |
| Manuscript Review · 원고 검수(`manuscript_review.*`) | — | 평가 세트 없음(후속) | — | — |
| World · 설정 충돌 지적 | 새 답변 생성 | `world.conflict`(5) | GEval(항목별 기준문) | 최근 Run |
| Writing · 집필 교정 | 새 답변 생성 | `writing.fix`(5) | GEval(항목별 기준문) | 최근 Run |
| Research · `web_research.search` | — | 평가 세트 없음(후속) | — | — |
| Research · 웹 검색 결과 | 원문 검색 | 제외(결과가 시점마다 달라 재현 불가) | — | — |
| Rating · `rating.assess` | — | 평가 세트 없음(후속) | — | — |
| 인물 시뮬레이션 · `character_simulation.act` | 새 답변 생성 | `simulation.act`(24) | `voice`(말투) · `intent`(의도) · `pov_ok`(시점) | 최근 Run |
| 인물 시뮬레이션 · `character_simulation.narrate` | 새 답변 생성 | `simulation.narrate`(46) | `style`(문체) · `info`(정보) · `pov_ok`(시점) | 최근 Run |
| 인물 시뮬레이션 · 기억 회상(NovelBrain `recall`) | 원문 검색 | 한국어 62문항(고정 스냅샷) | Recall@5 · P@5 · MRR@5 · 미래·비목격 누설 | 버튼 없음 · CI에서 확인 — 3단계(DEC-64) known Recall@5 0.88 · MRR@5 0.39, setting 0.86 · 0.82, 누설 0건(CI는 대역 인코더, 실모델 E5도 같은 값) |
| 전처리 설정 추출 · `manuscript_extraction.extract` | 새 답변 생성 | `extraction.extract`(30) | `recall`(재현율) · `quote_ok`(인용 통과율) | 최근 Run |

- 후보 등록 평가 게이트(#787)는 Q&A 답변(`qa.grounding`)·인물 대사(`simulation.act`)·나레이션(`simulation.narrate`)·Decision Guard 판정(`decision_guard.routing`, #783)·설정 추출(`extraction.extract`, #824)에만 있다. 나머지 세트(`leak.spoiler`·`world.conflict`·`writing.fix`)는 범용이라 게이트가 아니다. `leak.spoiler`는 운영 정기 작업 `leak_sample_check`가 실제 Fork 응답을 표본으로 판정하는 것과 같은 방식(DeepEval)이다. 방식은 [운영 LLMOps 계약](../design/operations-llmops-contract.md), 시뮬레이션 세트는 [원문 평가 §10](simulation-original.md#10-운영-llmops-등록-형식내보내기)에 있다.
- 세트가 생기면 '평가 세트 없음(후속)' 행을 그 세트·지표로 바꾼다. 전처리 설정 추출은 #824로 `extraction.extract`(30회차)로 바뀌었다: 채점 모델 없이 코드가 정답표와 대조하고 `recall`은 설정다운 정답만 센다([추출 평가 세트](extraction-set.md)). Decision Guard는 #783으로 `decision_guard.routing`(49항목)으로 바뀌었다: 실제 판정을 정답과 견줘 모델 없이 `guard`(거절 종류 일치)·`precision`(고른 기능 중 맞은 비율)·`recall`(정답 기능 중 고른 비율)·`rejected`(정답이 거절인 항목만 거절 여부, #888)로 채점한다([세트 안내](../../backend/ai-service/app/evaluation/datasets/README.md)).
- 웹 검색은 제외한다(결과가 시점마다 달라 고정 입력이 성립하지 않는다, 재현 불가). Content 원고 벡터 검색(`app/retrieval`)은 후속이다: 색인·검색 범위는 Content가 소유하고 호출에 Content 내부 API와 Content가 서명한 토큰이 필요하다. NovelBrain 평가의 '벡터'는 운영과 같은 고정 리비전의 E5-small로 AI가 문단을 직접 임베딩해 코사인 kNN으로 찾는 근사다.

### 1.2 화면 표에 없는 평가(로컬 CLI)

LLMOps 화면에 Run이 남지 않고 로컬 CLI로 돌리는 평가다.

| 평가 | 모드 | 실행 | 지표 | 세트(항목 수) | 문서 |
|---|---|---|---|---|---|
| 인물 시뮬레이션 대사·연출·나레이션·검사 | 새 답변 생성 | 로컬 CLI `eval/simulation/orig_cli.py`(해리 포터는 저장소 밖) | act `voice`·`intent`·시점 위반율, direct 종류·화자 완전 일치, narrate `style`·`info`·시점 위반율, check 정확도·오경보율·놓침률 | 원문 평가 ①~④: 공개 150·150·100·100, 로컬 해리 포터 400·300·200·300 | [원문 평가](simulation-original.md) |
| 원문 → 세계관 → 인물 시뮬레이션 통합(전처리 `extract`·`resolve`·`organize` → `world_from` → `act`·`narrate`) | 새 답변 생성 | 로컬 CLI `eval/simulation/pipe_cli.py`(`--via ocx`는 금액 0) | 세계관 인용 통과율·평가 인물 포함률, 페르소나 인물 문서 줄의 원문 근거 비율, act `voice`·`intent`·narrate `style`·`info`·시점 위반율(손라벨 세계관 기준선과 같은 문항 짝 비교) | 공개 세트 14편: ① 대사 150·③ 나레이션 70·③ 독백 30 | [통합 평가](pipeline-eval.md) |
| NovelBrain 단계 효과(검색 문맥을 준 응답의 시점 일관성) | 새 답변 생성 | 로컬 CLI `run_timechara.py`·`ko_timechara/kt_run.py`(유료 호출) | 시공간 일관성 | KoTimeChara 3,328·TimeChara 600 | [NovelBrain 평가](novelbrain.md) |
| NovelBrain 근거 검색(영어 공개) | 원문 검색 | 로컬 CLI `run.py retrieval`(호출 없음) | Recall@5·P@5 | NarrativeQA 100·MuSiQue 100 | [NovelBrain 평가 §4.1](novelbrain.md#41-근거-검색-narrativeqamusique) |
| 전처리 설정 추출(로컬 세트) | 새 답변 생성 | 로컬 CLI `eval/extraction/ex_cli.py score`(유료 호출, 해리 포터·웹소설 원문은 저장소 밖) | `recall`(설정다운 정답)·`quote_ok` | 해리 포터 14·웹소설 87회차(로컬 전용) | [추출 평가 세트](extraction-set.md) |

## 2. 검색 평가 방식

고정 원문·고정 스냅샷으로 검색 두 가지만 잰다. 새 세트는 만들지 않고 NovelBrain 평가의 한국어 세트([§4.4](novelbrain.md#44-한국어-적용성저장소-샘플-62문항))를 그대로 쓴다.

- **원문**: 저장소 샘플 3편(`infrastructure/sample-data/content`의 구운몽·별빛 서약의 탑·회색 도시의 우편배달부). 회차 4·3·2개, 문단 20·15·7개, 설정 카드 17·13·8개, 관계 10·6·3개다. 회차마다 관계가 달라지는 샘플이 아니라 같은 관계 목록을 모든 회차에 쓴다.
- **질문**: 모델이 만든 한국어 62문항을 규칙(근거 구절이 원문에 있음·질문에 답이 그대로 없음·길이·낱말 겹침·중복)으로 다시 검증해 통과한 것이다. **사람이 검증한 세트가 아니다.** 종류는 `known`(그 인물이 겪은 사건의 문단, 24)·`setting`(설정 카드, 14)·`future`(기준 회차 뒤의 것, 13)·`unwitnessed`(그 인물이 나오지 않은 문단, 11)다.
- **고정 스냅샷**(`tests/retrieval_eval/fixtures/`): `ko_worlds.json`은 작품별 세계관을 Content MCP `world_studio_read` 응답 모양(카드 `body`·`semanticMetadata.revealFromEpisode`, 관계 `sourceCardId`·`targetCardId`·`label`)으로 담고, `ko_questions.jsonl`은 질문마다 `recall` 입력(인물 카드 id·기준 회차·질문·E5 상위 10 발췌)과 찾아야 할 근거 `gold`(known·setting) 또는 상위 5에 들면 안 되는 근거 `banned`(future는 기준 회차 뒤 문단·미공개 카드, unwitnessed는 그 문단)를 담는다.
- **무엇이 고정이고 무엇이 실제 코드인가**: 원고 발췌의 E5 검색(임베딩 → 상위 10 문단) 결과만 얼린다. 세계관 변환(`world_snapshot`)·PPR·BM25·RRF·인물 시점 필터·Q&A 설정 거르기는 운영 코드를 그대로 돈다. 인물 3단계(DEC-64)와 Q&A 설정 발췌의 카드·관계 코사인만 CI가 낱말 겹침 대역 인코더로 돌린다(§6). 그래서 CI가 모델·네트워크 없이 결정적으로 돈다.
- **측정과 회귀 방지는 다르다**: 실제 정확도 측정은 E5를 실제로 돌리는 `ko.py run`의 결과(`results/ko-retrieval.json`)이고, pytest는 같은 입력에서 순위 코드가 나빠지지 않았는지만 본다([테스트 배치 원칙](../../backend/ai-service/docs/agent-structure.md#테스트-배치): 고정 모델 응답·벡터는 동작 검증용이라 정확도 측정 결과로 보고하지 않는다). 둘의 값은 같고, 어긋나면 테스트가 깨진다(§6).

## 3. 지표

| 지표 | 정의 | 읽는 법 |
|---|---|---|
| Recall@k | 상위 k 근거 안에서 찾은 정답 근거의 비율 | 질문마다 정답이 하나라 0 또는 1이다 |
| P@k | 상위 k칸 중 정답의 비율(결과가 k개보다 적어도 분모는 k) | 정답이 하나면 최대 1/k = 0.20이다 |
| **MRR@k** | 질문마다 첫 정답 근거 순위의 역수(상위 k 밖이면 0)를 평균 | 정답을 몇 번째에 찾았는가. 1.00은 늘 1위, 0.50은 늘 2위다. Recall@k가 같아도 순위가 다르면 갈린다 |
| 누설 | 막아야 할 근거가 상위 5에 든 질문의 비율. future는 기준 회차 뒤 문단·공개가 기준 회차 뒤에 시작되는 카드, unwitnessed는 그 인물이 나오지 않은 문단 | 낮을수록 좋다. 필터와 같은 조건이라 필터를 건 구성의 0은 규칙 집행의 확인이다([§4.4](novelbrain.md#44-한국어-적용성저장소-샘플-62문항)) |

근거 id는 문단과 카드이고 관계 항목은 근거가 아니라 뺀다. 같은 근거는 처음 순위에서 한 번만 센다. NovelBrain은 앞선 평가와 같은 k=5이고, 운영 `recall`은 인물 턴(3단계)과 나레이션(2단계) 모두 기본 k=8로 받는다(`app/simulation/service.py`). Q&A 설정 발췌는 k=8이다(운영 발췌 상한은 원고 포함 16건, #1056).
MRR은 순위에 민감하지만 운영은 받은 k건을 모델이 모두 읽는다. MRR 하락이 곧 품질 하락은 아니고 상위 몇 건만 쓰는 사용에서 의미가 크다.

## 4. 시뮬레이션 기억 회상(NovelBrain) 결과

한국어 62문항(known 24·setting 14·future 13·unwitnessed 11), k=5. Recall·P·누설은 [NovelBrain 평가 §4.4](novelbrain.md#44-한국어-적용성저장소-샘플-62문항)와 같은 값이고 MRR 열이 새 값이다(`python3 eval/novelbrain/report.py`의 출력). **이 표는 DEC-64 전 구성이다**: 인물 턴은 DEC-64부터 [§4.1](#41-인물-3단계dec-64)의 구성이고, 2단계(나레이션)와 0~1단계 행만 지금 운영과 같다.

| 구성 | known R@5 | known P@5 | known MRR@5 | setting R@5 | setting P@5 | setting MRR@5 | future 누설 | unwitnessed 누설 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 그래프만 (= 0단계) | 0.00 | 0.00 | 0.00 | 0.43 | 0.09 | 0.36 | 0.38 | 0.00 |
| 벡터만 | 0.96 | 0.19 | 0.92 | 0.00 | 0.00 | 0.00 | 1.00 | 1.00 |
| BM25만 | 0.00 | 0.00 | 0.00 | 1.00 | 0.20 | 0.95 | 0.77 | 0.00 |
| 0+1 | 0.96 | 0.19 | 0.48 | 0.43 | 0.09 | 0.33 | 1.00 | 1.00 |
| 0+1+2 (= 전체 − 필터, 나레이션이 쓰는 2단계) | 0.96 | 0.19 | 0.41 | 1.00 | 0.20 | 0.52 | 1.00 | 1.00 |
| 0+1+2+3 (= 전체, DEC-64 전 인물 턴의 3단계) | 0.96 | 0.19 | 0.51 | 0.86 | 0.17 | 0.65 | 0.08 | 0.00 |
| 전체 − 그래프 | 0.96 | 0.19 | 0.93 | 0.86 | 0.17 | 0.71 | 0.08 | 0.00 |
| 전체 − 벡터 | 0.00 | 0.00 | 0.00 | 0.86 | 0.17 | 0.71 | 0.08 | 0.00 |
| 전체 − BM25 | 0.96 | 0.19 | 0.56 | 0.29 | 0.06 | 0.25 | 0.08 | 0.00 |

- **MRR이 Recall@5가 가린 순위를 보인다.** known의 Recall@5는 벡터만·전체가 같은 0.96이지만 MRR@5는 0.92와 0.51이다. 벡터만은 24문항 중 21문항에서 정답 문단이 1위이고, 전체(3단계)는 19문항에서 2위·2문항에서 1위·2문항에서 3위(1문항은 상위 5 밖)다. 인물 자신의 카드(필터가 항상 허용하는 카드)가 24문항 중 21문항에서 1위여서 정답 문단이 한 칸 밀린다(예: ko-000은 1위 인물 카드, 2위 정답 문단). 그래프를 빼면 0.93으로 돌아온다. 이 샘플에서 그래프는 known의 재현율을 더하지 못하고 순위만 민다(setting의 MRR도 그래프를 빼면 0.65에서 0.71로 오른다).
- **필터는 setting의 재현율을 깎고 순위를 올린다.** 2단계 → 3단계에서 setting Recall@5는 1.00 → 0.86(14문항 중 2문항 손실)이지만 MRR@5는 0.52 → 0.65다. 정답 카드 앞에 있던 다른 인물 카드(공개 전이거나 그 인물과 관계로 이어지지 않음)와 그 인물 이름이 나오지 않는 원고 문단을 필터가 걷어 정답 카드가 올라온다(정답 순위가 1위인 문항 4개 → 7개). 손실 2문항(ko-034 오르벤의 서한, ko-042 주소가 지워진 편지)은 인물과 관계로 이어지지 않은 물건 카드라 필터가 확인 불가로 닫은 것이다([§4.4 필터의 대가](novelbrain.md#44-한국어-적용성저장소-샘플-62문항)).
- **역할 분담은 그대로다.** 원고 질문(known)은 벡터만, 설정 질문(setting)은 BM25가 찾는다(BM25만 MRR 0.95). 이 표는 구성 비교이지 검색기 간 우열이 아니다.
- **62문항·작품당 문단 7~20개의 작은 코퍼스다.** 한 문항이 Recall에서 1/24~1/14, MRR에서 더 작게 움직이므로 구성 사이 작은 차이는 잡음이다([§7](#7-한계)).

### 4.1 인물 3단계(DEC-64)

인물 턴은 DEC-64부터 PPR·원고 벡터 없이 확장 후보(한 다리 카드·관계 + 그 밖의 비인물 카드 + 입력된 원고 발췌)를 인물 시점 필터로 거른 뒤 BM25와 카드·관계 E5 코사인을 RRF로 줄 세운다([계약](../design/character-simulation-contract.md#인물-회상--dec-64)). 같은 62문항·k=5이고 인물 자신의 문서는 순위에 들지 않는다.

| 구성 | known R@5 | known P@5 | known MRR@5 | setting R@5 | setting P@5 | setting MRR@5 | future 누설 | unwitnessed 누설 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 인물 3단계(DEC-64) | 0.88 | 0.18 | 0.39 | 0.86 | 0.17 | 0.82 | 0.00 | 0.00 |

- **이 값은 CI 대역 인코더와 실모델 E5가 같다.** 실모델은 2026-12-03 로컬 수동 확인이다: 운영과 같은 고정 리비전·SHA-256의 E5-small(`MANUSCRIPT_EMBEDDING_MODEL_DIR`)로 같은 62문항을 운영 `_recall`로 한 번 돌렸다(스크립트는 저장소에 두지 않았다). 기록값은 `results/ko-retrieval.json`의 `dec64`이고 같은 실모델 측정으로 손으로 더했다(`ko.py run`은 이 구성을 아직 만들지 않는다). 해리 포터 평가(DEC-64의 근거)가 같은 풀 규칙을 한국어 62문항에 적용한 값(known 0.875·0.392, setting 0.857·0.821)과도 같다.
- **known은 낮아졌다**: Recall@5가 0.958 → 0.875(24문항 중 23 → 21문항)다. 인물 자신의 문서를 뺀 같은 기준으로 직전 구성은 known MRR@5 0.90·setting 0.70이었으므로 MRR은 known 0.90 → 0.39, setting 0.70 → 0.82다(위 표의 0.51·0.65는 인물 자신의 카드가 1위를 차지한 값이다). 원고 발췌는 벡터 없이 BM25 목록 하나에서만 점수를 받고 카드·관계는 두 목록에서 받아 상위 5를 카드가 먼저 채운다. 같은 풀의 BM25 단독은 known Recall@5 1.000·MRR@5 0.92다.
- **setting은 Recall이 그대로이고 순위가 올랐다**: 정답이 후보 풀 안에 있는 문항은 known 24/24, setting 12/14다. 나머지 setting 2문항은 관계로 이어지지 않은 물건 카드라 어떤 후보 풀에서도 필터가 거른다(직전 구성의 손실과 같은 이유).
- 해리 포터 500문항 평가의 값(MRR@8 0.292 → 0.688 하한, 모르는 사건 노출 40 → 44/125 하한 등)과 한계는 [DEC-64](../design/decisions.md)에 있다. 이 62문항은 그 평가가 아니라 CI 회귀 방지용 고정 스냅샷이다.

## 5. Q&A 설정·관계 발췌 결과

운영 Q&A는 `novelbrain.context(rank_settings=True)`가 작품의 세계관을 질문의 기준 회차 시점으로 읽어 그 회차까지 공개된 카드·관계만 남기고(`episode_settings`) 질문과의 E5 코사인 순(DEC-63, 문서 구성은 [작가 검색 계약](../writing-ai-architecture/07-retrieval-contract-and-mocks.md#qa-세계관-근거-490))으로 늘어놓으면, `_qa_excerpts`가 원고 8건 뒤에 그 순서 그대로 발췌 16건까지 보낸다. 직전에는 `_qa_excerpts`가 설정을 질문 BM25(제목·본문) 순으로 다시 줄 세웠다. 고정 세계관을 그대로 넘기고 62문항을 각자의 기준 회차로 던진다(원고 후보는 범위 토큰이 없어 비운다). 상위 8건을 잰다. #1056에서 평가 대상을 운영에서 부르지 않던 `world_excerpts`(BM25로 맞는 8건만)에서 이 경로로 옮겼다.

| 검사 | 질문 | CI(낱말 겹침 대역) | 실모델 E5 | 직전 BM25 순서 |
|---|---|---|---|---|
| 정답 카드가 발췌 8건 안에 든다(Recall@8) | setting 14 | 1.00 (14/14) | 1.00 (14/14) | 1.00 (14/14) |
| 정답 카드의 순위(MRR@8) | setting 14 | 0.90 | 0.89 (1위 11·2위 3) | 0.92 (1위 12·2위 1·3위 1) |
| 기준 회차 뒤에 공개되는 카드·관계가 새지 않는다 | 62 (그중 막을 설정이 있는 질문 23) | 누설 0건 | 누설 0건 | 누설 0건 |

- 설정 질문만 정답 카드가 있다. 나머지 48문항은 누설 검사에만 쓴다.
- **실모델 열은 2026-12-03 로컬 수동 확인이다.** 운영과 같은 고정 리비전·SHA-256의 E5-small(`MANUSCRIPT_EMBEDDING_MODEL_DIR`)로 같은 62문항을 운영 경로 그대로 한 번 돌렸다. 스크립트는 저장소에 두지 않았고 CI는 이 열을 재지 않는다. 첫 질문(모델 열기와 그 세계관의 문서 임베딩)이 1.1초, 이후에는 문서 임베딩이 캐시돼 질문당 약 3밀리초였다(문서 40개 안팎의 작은 세계관).
- BM25와 비교하면 14문항 중 5문항의 순위가 달랐다(E5가 2문항을 올리고 3문항을 내렸다). 한 문항이 1위에서 2위로 밀리면 MRR이 0.04 움직이므로 이 평가로 두 순서의 우열은 가릴 수 없다. 우열의 근거는 [작가 검색 개선 평가](novelbrain-writer-search-report.md)다.

## 6. pytest 임계값

`tests/retrieval_eval`은 CI의 AI 단위 레인(`pytest -m 'not integration'`)에서 모델·네트워크 없이 돈다. 임계값은 위 측정값을 소수 둘째 자리 아래로 내린 값이라 문항을 하나 잃으면(Recall은 1/24·1/14, 누설은 1/13) 깨진다. 값을 올리는 변경은 임계값도 올린다. Q&A 설정 발췌와 인물 3단계(카드·관계 코사인)만은 모델이 없어 E5 대신 낱말 겹침 대역 인코더(`lexical_vector`: NovelBrain 토큰을 512칸에 해시해 센 벡터)로 같은 순위 경로를 돌린다. 이 값은 배선의 회귀 방지이고 E5 정확도가 아니다(E5 값은 §5·§4.1).

| 테스트 | 지표 | 측정값 | 임계값 |
|---|---|---|---|
| NovelBrain 3단계(인물 턴, DEC-64, 대역 인코더) | known Recall@5 | 0.875 | ≥ 0.87 |
| | known MRR@5 | 0.392 | ≥ 0.39 |
| | setting Recall@5 | 0.857 | ≥ 0.85 |
| | setting MRR@5 | 0.821 | ≥ 0.82 |
| | future 누설 | 0.000 | ≤ 0.00 |
| | unwitnessed 누설 | 0.000 | ≤ 0.00 |
| NovelBrain 2단계(나레이션) | known Recall@5 | 0.958 | ≥ 0.95 |
| | known MRR@5 | 0.415 | ≥ 0.41 |
| | setting Recall@5 | 1.000 | ≥ 1.00 |
| | setting MRR@5 | 0.523 | ≥ 0.52 |
| | 두 누설(대조군: 필터가 없어 새는 것이 정상) | 1.00 | ≥ 0.90 |
| Q&A 설정 발췌(대역 인코더) | setting Recall@8 | 1.000 | ≥ 1.00 |
| | setting MRR@8 | 0.902 | ≥ 0.90 |
| | 누설(기준 회차 뒤에 공개되는 카드·관계)과 8건 초과 | 0건 | 0건(62문항 전부) |

그 밖의 검사: 스냅샷이 네 종류(24·14·13·11)를 모두 갖는다, 막을 설정이 있는 질문이 20개 이상이다(누설 검사가 빈 검사가 아니다), 스냅샷으로 계산한 2단계(`s2`)·3단계(`dec64`) 값이 `results/ko-retrieval.json`과 같다(문서·임계값·결과가 한 입력에서 나왔다는 확인).

**DEC-64 이후**: 인물 3단계의 임계값은 새 구성의 측정값 바로 아래로 다시 잡았다(known은 0.95·0.50 → 0.87·0.39로 낮췄고 setting MRR 0.65 → 0.82, future 누설 0.08 → 0.00은 올렸다). known 하락은 DEC-64의 알려진 한계라 먼저 반영하고, 원고 발췌를 인물이 등장하는 장면으로 제한하는 개선은 [#1102](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/issues/1102)에서 한다(그때 임계값도 함께 바꾼다). 기록값 대조는 2단계를 `s2`, 3단계를 `dec64`와 본다(`s3`은 직전 구성의 기록으로 §4 표에 남는다).

변이 확인: PPR 감쇠·BM25 idf·한글 bigram 토큰화·RRF 순위·필터의 이름 확인·미공개 카드 거르기·기준 회차 뒤 발췌 제거·2단계 BM25·Q&A의 공개 회차 거르기·BM25 순위·발췌 상한을 일부러 깨뜨린 11가지가 모두 하나 이상의 테스트를 깨뜨렸다. DEC-63으로 Q&A 설정 순서가 E5로 바뀐 뒤에는(위 'Q&A의 BM25 순위' 변이는 이 경로에 더는 없다) 코사인 정렬 방향·`rank_settings` 연결(둘)·문서 없는 설정 처리·빈 문서에서의 모델 호출·인물 조각 묶기(둘)·관계 문서·원고 8건 상한·발췌 16건 상한·`_qa_excerpts` 재정렬 11가지를 같은 방식으로 깨뜨렸고 모두 걸렸다.

## 7. 한계

- **회귀 방지이지 일반 정확도가 아니다.** 62문항은 모델이 만든 질문이고 사람이 검증하지 않았다. 코퍼스가 작아(작품당 문단 7~20개) 벡터가 상위 10에 정답을 거의 항상 넣는다. 임계값은 '이 입력에서 순위 코드가 나빠지지 않았다'만 말한다.
- **Q&A 설정 발췌의 E5 값은 CI가 재지 않는다.** CI는 낱말 겹침 대역 인코더로 순위 배선만 본다. §5의 실모델 열은 로컬 수동 확인 한 번이라 모델이나 문서 구성이 바뀌면 다시 재야 한다(스크립트는 저장소에 두지 않았다). 14문항이라 BM25와의 우열은 이 평가로 가릴 수 없다([작가 검색 개선 평가](novelbrain-writer-search-report.md)).
- **인물 3단계(DEC-64)의 E5 값도 CI가 재지 않는다.** CI는 대역 인코더로 후보·필터·RRF 배선만 본다. §4.1의 실모델 값은 로컬 수동 확인 한 번이고, 62문항·작은 세계관이라 두 인코더의 지표가 같았을 뿐이다. 큰 세계관에서의 순위는 해리 포터 평가(DEC-64의 근거)가 근거다.
- **E5 발췌는 근사다.** 운영 원고 검색은 Content의 색인이고, 평가는 같은 E5-small로 AI가 문단을 직접 임베딩한다. Content 벡터 검색의 정확도는 이 평가 밖이다(후속).
- **관계는 회차별 변화가 없다.** 샘플 CSV의 관계 하나로 모든 회차를 평가해 회차별 관계(DEC-51)가 만드는 차이는 잡지 못한다. 시점은 카드의 공개 회차와 기억 문서로만 갈린다.
- **MRR은 한 문항에 크게 움직인다.** known 24·setting 14문항이라 한 문항이 1위에서 2위로 밀리면 평균이 known에서 0.02, setting에서 0.04 움직인다. 구성 사이의 작은 MRR 차이는 잡음일 수 있고 짝 부호 검정은 Recall·누설에만 있다.
- **결정적이지만 플랫폼 독립은 CI에서 확인한다.** 값은 순수 파이썬 계산이지만 BM25의 로그가 플랫폼 libm에 따라 마지막 자리가 다를 수 있다. 로컬(macOS arm64)에서 재현을 확인했고 Linux CI의 첫 실행은 PR에서 확인한다.
- **스냅샷은 손으로 고치지 않는다.** 샘플·질문·인코더가 바뀌면 아래 명령으로 둘을 함께 다시 만든다.

## 8. 재현

```sh
cd backend/ai-service
# CI와 같은 단위 테스트(모델 없음)
uv run --locked --extra dev python -m pytest -m 'not integration' tests/retrieval_eval
# 평가 도구 테스트(MRR·질문 채점·스냅샷 빌더)
uv run --locked --extra dev python -m pytest eval/novelbrain/test_metrics.py eval/novelbrain/test_ko.py

# 결과와 스냅샷을 다시 만든다(E5 로컬 모델 필요, OpenAI 호출 없음)
RUN='uv run --locked --extra dev --extra manuscript python eval/novelbrain'
$RUN/prepare.py e5                 # 운영과 같은 고정 리비전·SHA-256의 E5-small ONNX를 .data에 받는다(git 무시)
$RUN/ko.py run                     # results/ko-retrieval.json (Recall·P·MRR·누설·하나씩 빼기·짝 검정)
$RUN/ko.py snapshot                # tests/retrieval_eval/fixtures (recall 입력과 gold·banned)
python3 eval/novelbrain/report.py  # 표 출력
```

`ko.py run`과 `ko.py snapshot`은 같은 E5 발췌(`excerpts_for`)를 쓴다. 둘 중 하나만 다시 돌리면 §6의 마지막 검사가 깨진다.

단계별 비교 도구(`ko.py run`의 하나씩 빼기, `ko_timechara/kt_context.py`)는 DEC-64 전 구성(PPR+원고 벡터+BM25+필터)을 `recall(stage=3)`과 같다고 단언하고, `results/ko-retrieval.json`의 `s3`·하나씩 빼기·짝 검정은 그 구성의 기록이다(`dec64`는 새 구성을 손으로 더한 값이라 `ko.py run`을 다시 돌리면 사라진다). 인물 3단계가 바뀌어 그 단언과 `eval/novelbrain/test_ko.py`·`eval/novelbrain/ko_timechara/test_kt_world.py`·`eval/simulation/test_pipe_swap.py`의 4건이 실패한다(3단계가 E5 모델을 요구하고, `test_filtered_fusion_reproduces_recall_stage_3`은 직전 구성을 단언한다). 이 도구와 테스트는 CI(`pytest -m 'not integration'`, `testpaths = tests`)가 돌리지 않아 이번에 손대지 않았다. 도구 갱신은 후속이다.
