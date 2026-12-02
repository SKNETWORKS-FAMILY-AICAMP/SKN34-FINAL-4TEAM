# 집필 AI v3 평가 — 결과 계약·집계·과거 결과 이관

[LLMOps 계약](../design/operations-llmops-contract.md) · 이슈 [#1028](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/issues/1028)(이 문서) → [#1029](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/issues/1029)(실행 API·워커) → [#1030](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/issues/1030)(화면)

집필 AI 8역할(요청 판정 `guard`·메인 에이전트 `main`·작품 질의응답 `qa`·원고 검수 `review`·세계관 검토 `world`·기획·집필·수정 `editing`·고증 조사 `research`·심의 등급 `rating`)을
세 방식으로 평가한다. G·P는 2026-11-27 v3 실행(이하 v3)의 수식과 원자료를 그대로 이어받는다.

| 모드 | 무엇을 | 지표 |
|---|---|---|
| **N** NovelBrain | 모델 답 없이, NovelBrain(`novelbrain.context`)을 쓰는 4역할(`qa`·`editing`·`review`·`world`)이 모델에 보내는 근거 묶음 | `evidence_recall`(근거 재현율, 4역할) · `evidence_mrr`(근거 순위, `qa`) · `future_leak`(미래 누설, 낮을수록 좋음, 4역할) · `anchor_kept`(직전 회차 유지, `editing`) |
| **G** 생성 | 역할 하나의 답 | 역할별 루브릭 DeepEval G-Eval `geval`, 적용 문항의 Ragas `faithfulness`, 메인 기대 경로 AgentEvals `trajectory`, 진단(`correct`·`answer_correct`·`consistency_detected`·`world_conflict_detected`·`bad_reason`, Guard 기능 선택 F1) |
| **P** 파이프라인 | 격리 작품의 집필 채팅 한 턴(11개 시나리오 × 3회, 반복마다 독립 대화) | 시나리오가 부르는 역할의 `geval`(+ `faithfulness`·`trajectory`)과 시나리오 통과(경로·결과 계약) |

**사용자 결정(2026-12-02)**: v3의 S(검색) 모드는 없앴다. 검색 평가는 NovelBrain이 붙은 서브 에이전트의 N 평가로 바꾸고, NovelBrain을 쓰지 않는 고증 조사의 S(`world_recall`)도 함께 뺐다. 세트·실행 방식은 [NovelBrain 평가(N)](#novelbrain-평가n)에 있다.
과거 R 모드는 v3 실행에서 제외했다. 인물 시뮬레이션(대사·나레이션·기억 회상)·GEPA·전처리 설정 추출 평가는 기존 계약 그대로다.

## 결과 계약

결과 한 줄 = 지표 하나(`app/evaluation/writing/results.py`의 Pandera 스키마 `RESULTS`).

| 칸 | 규칙 |
|---|---|
| `run`·`mode`·`role`·`case`·`rep`·`metric` | 키. 같은 키가 여러 번 오면 **마지막 줄이 이긴다**(재시도·재채점이 덮어쓴다, `frame`). 검증 뒤에는 키가 유일하다 |
| `mode` | `G`·`N`·`P`만(옛 `S`는 거절한다) |
| `role` | 위 8역할만 |
| `rep` | 0 이상(G·N은 0) |
| `value`·`status` | `scored`(값 0~1, 기능 선택 개수 `caps_tp`·`caps_fp`·`caps_fn`만 0 이상 정수) · `product_failure`(필수 제품 실패, 값 0) · `unscored`(채점 장애, 값 없음) · `not_applicable`(정상 거절·취소 이후 단계, 값 없음) |

생산자(실행기·이관기)는 계획한 지표마다 한 줄을 낸다. 실패해도 줄을 빼지 않고 상태로 남긴다.

## 집계

`summarize`가 화면·운영이 옮길 요약을 만든다. 운영·화면은 다시 계산하지 않는다.

- **역할별 G·N 지표**: 평균은 `scored`·`product_failure`(0점) 값만, `planned`는 `not_applicable`을 뺀 줄 수, `unscored`는 분모(계획)에만 있다. Guard F1은 사례별 F1의 평균이 아니라 세 개수가 모두 채점된 사례의 TP·FP·FN을 모두 더한 뒤 `2TP / (2TP + FP + FN)`이다.
- **채점 완료 사례 수**(`counts`): G·N은 진단 지표를 뺀 필수 지표가 모두 `scored`·`product_failure`인 사례, P는 통과 판정(참·거짓)이 난 반복이다.
- **공식 P**: 실행(시나리오 × 반복)마다 적용 지표 평균 → 역할별 평균 → **8역할 동일 비중 평균 × 100**(v3 `pipeline_total` 그대로). 필수 지표는 실행마다 그 실행의 줄로 정한다(반복마다 비적용 역할이 달라도 된다). 필수 P 점수가 하나라도 `unscored`이거나 점수가 없는 역할이 하나라도 있으면 **총점 보류**(`official = null`, `held = true`, 빠진 `(case, rep, role)`은 `missing`)이고 0점으로 바꾸지 않는다. `not_applicable`은 필수가 아니다.
- **시나리오**: `{case, label, role, expected, reps:[{rep, passed, traceId, observed, roles}]}`. `observed`는 통과하지 못한 반복에서 관측한 것(`zeroRoles` G-Eval 0점 역할, `contract` 경로·결과 계약 불일치, `error`·`http` 실행·채점 누락)이고 원인을 추정하지 않는다. `traceId`는 연결할 실행 기록이 있을 때만 있다(v3는 Langfuse를 끄고 돌아 없음).

## NovelBrain 평가(N)

N은 업무 Agent가 모델을 부르기 직전에 NovelBrain이 고른 근거(원고 발췌·설정 카드·관계)만 채점한다. 모델 답은 G가 본다.
지표는 [NovelBrain 평가](novelbrain.md)·[검색 품질 평가](retrieval.md)의 Recall·MRR·미래 누설을 Agent가 실제로 보낸 근거에 적용한 것이다(`app/evaluation/writing/metrics.py`).

| 지표 | 정의 | 역할 |
|---|---|---|
| `evidence_recall` | 정답 근거(원고 구간 `(회차, 시작, 끝)`·카드·관계 ref)마다 보낸 근거 중 맞는 것이 있으면 1, 정답 근거 수로 나눈 값. 원고 구간은 같은 회차에서 겹치면 맞다. 정답 근거가 없는 문항은 `not_applicable` | `qa`·`editing`·`review`·`world` |
| `evidence_mrr` | 보낸 순서에서 처음 맞는 근거 순위의 역수(없으면 0). Q&A는 받은 순서대로 발췌를 읽는다 | `qa` |
| `future_leak` | 보낸 근거 중 기준 회차보다 뒤의 원고·공개가 뒤에 시작되는 카드·그런 카드에 닿은 관계가 하나라도 있으면 1. 낮을수록 좋다. 필터와 같은 조건이라 0은 규칙 집행의 확인이다 | 4역할 |
| `anchor_kept` | 기준 회차까지 가장 최근 발행 회차의 원고가 문맥에 들어갔으면 1(이어쓰기 문맥 보장) | `editing` |

### 평가 방식(#1029)

역할마다 운영 함수를 그대로 부르고, Content MCP(세계관·발행 원고·작품 문맥)와 Content 원고 검색만 고정 자료로 바꿔 끼운다(`app/evaluation/writing/novelbrain.py`). 모델·Content·Elasticsearch는 부르지 않아 비용이 없고, 같은 코드면 같은 점수다. [검색 품질 평가](retrieval.md#2-검색-평가-방식)와 같이 모델이 필요한 한 단계(E5 임베딩 → 검색 상위 8)만 세트를 만들 때 얼린다.

| 역할 | 부르는 운영 함수 | NovelBrain 원고 후보(#1055) | 채점하는 것 |
|---|---|---|---|
| 작품 질의응답 `qa` | `orchestration.tools.qa_evidence` | Elasticsearch 발췌(고정) | 모델이 읽는 순서의 발췌(원고 8 + 설정, 최대 16) |
| 기획·집필·수정 `editing` | `orchestration.tools._allowed_context` | Elasticsearch 발췌(고정) + 직전 회차 끝 | 허용 문맥의 설정·발췌 |
| 원고 검수 `review` | `manuscript_review.service.semantic_settings` | 초안 전체로 발행 원고 낱말 검색(BM25) | Semantic 검수에 보내는 설정·발췌 |
| 세계관 검토 `world` | `world_review.service.linked_request` | 원고 없음 | 보내는 카드·관계 |

- 검색 발췌 고정: Content와 같은 조각 규칙(빈 줄 문단 → 256자, NFKC 480바이트 넘으면 반)으로 원고를 자르고, 운영 E5(`multilingual-e5-small` 고정 리비전, `passage:`·`query:` 접두어, 16개씩)로 임베딩해 기준 회차까지 발행된 조각 중 코사인 상위 8개를 고른다(Elasticsearch kNN `k=8` 자리, 근사 대신 정확 탐색).
- 작품에는 1~`published`화가 발행돼 있고 기준 회차는 `episode`다. 질의응답은 독자가 앞 회차에서 묻는 상황이라 작품 전체가 발행돼 있고(해리 포터 199화), 고정 Content는 Content처럼 요청한 회차까지만 원고를 돌려준다. 그래서 제품이 회차를 잘못 넘기면 뒤 회차 원고가 누설로 잡힌다. 집필은 기준 회차까지, 원고 검수는 그 회차 초안을 검수하므로 앞 회차까지만 발행한다(자기 원문을 찾지 않게).
- 세계관은 기준 회차를 지정해 그 작품의 연결 세계관을 읽어야 한다. 회차 없이(최신 관계) 또는 다른 세계관을 읽으면 제품 실패다(옛 S의 관계 읽기 검사, DEC-51).
- 제품이 단계 실패(409·422)로 끝내면 재현율·순위·직전 회차는 `product_failure`(0)이고 누설은 보낸 것이 없어 `not_applicable`이다. Content 응답 형식 오류(502)·세계관에 없는 정답 카드 같은 고정 자료 문제와 코드 오류는 `unscored`다.
- 미래 누설은 보낸 원고의 회차(본문에서 못 찾은 발췌도 회차는 센다), 카드의 공개 회차, 관계의 시작 회차(전체 관계 이력)와 양 끝 카드의 공개 회차 중 가장 늦은 것이 기준 회차보다 뒤인지 본다. 검색 발췌는 Content처럼 기준 회차까지로 고정돼 있어 Content 검색 쪽 누설은 이 평가 밖이다.

### 세트(`novelbrain/<역할>.json`, 2026-12-02)

기존 S 세트·NovelBrain 평가 세트·G 세트를 검토해 섞었다(**사용자 결정 2026-12-02**: 검색 평가를 NovelBrain 평가로 대체). 만든 방법은 `eval/writing/novelbrain_set.py`이고 해리 포터·문항은 로컬 `.data`와 self-host Langfuse(`writing.v3.fixtures`의 `novelbrain/*`)에만 둔다.

| 후보 | 결정 | 이유 |
|---|---|---|
| v3 S 질의응답 130(해리 포터·고전, 정답 원고 위치·카드) | 사용 | 정답 근거가 있어 재현율·순위를 바로 잰다. 질문은 S와 같은 동결 재표현 |
| v3 S 관계 50(검수 30·세계관 20, 합성 세계관) | 사용 | 회차별 관계가 문맥까지 가는지 본다. 세계관이 작아 쉽다 |
| v3 S 고증 13 | 제외 | 고증 조사는 NovelBrain을 쓰지 않는다 |
| NovelBrain 한국어 샘플 62(`tests/retrieval_eval/fixtures`) | 51 사용 | 기준 회차 뒤 문단·카드가 있는 미래 문항 13이 있다. 인물 시점(unwitnessed) 11은 작가용 문맥에 인물 필터가 없어 뺐다 |
| KoTimeChara·TimeChara | 제외 | 인물 시점 질문이고(작가용 문맥과 다르다) 원자료가 저장소 밖이다 |
| NarrativeQA·MuSiQue | 제외 | 영어이고 문단이 카드이자 원고인 구도라 운영과 다르다 |
| v3 G 검수 95·세계관 충돌 30·집필 기획·초안 35 | 사용 | 초안·회차·충돌 상대 카드가 있어 N 문항으로 옮길 수 있다 |

| 역할 | 문항 | 구성(묶음) | 정답 근거 |
|---|---:|---|---|
| `qa` | 181 | v3 S 질의응답 단일 60·복수 30·설정 30·TimeChara 5·고전 5 + 한국어 원고 24·설정 14·미래 13 | 원고 구간·카드(168), 미래 13은 누설만 |
| `editing` | 206 | 해리 포터 질의응답 120을 "다음 장면을 써 줘. 앞 회차의 이 내용을 이어받아야 해: …" 요청으로 바꾼 것 + G 기획 20·초안 15(기준 = 쓸 회차 − 1) + 한국어 51(같은 요청 형식) | 원고 구간·카드(158), 기획·초안·미래 48은 직전 회차·누설만 |
| `review` | 95 | G 검수 세트 전부: 설정 모순 초안 55 + TimeChara 초안 10 + 관계 30(현재·변경·없음) | 이유 문장에 이름이 나온 카드(51), 원고 구간(10), 관계(20). 나머지 14는 누설만 |
| `world` | 77 | G 세계관 충돌 30(199화 시점 해리 포터) + S 관계 20 + 한국어 설정 14·미래 13 | 충돌 상대 카드(30), 관계(15), 카드(14). 나머지 18은 누설만 |

세트 파일 sha256(앞 12자리): qa `296480bb6283` · editing `08fff717c76d` · review `8e18176202fb` · world `b0d7f188baf9` · ko `a23366935afc`.

### 결과(2026-12-02, 로컬, `results/novelbrain.json`)

| 역할 | 근거 재현율 | 근거 순위(MRR) | 직전 회차 유지 | 미래 누설 | 채점 |
|---|---:|---:|---:|---:|---|
| 작품 질의응답 | 0.655 (168) | 0.343 (168) | — | 0.000 (181) | 181/181, 비적용 13 |
| 기획·집필·수정 | 0.604 (158) | — | 1.000 (206) | 0.000 (206) | 206/206, 비적용 48 |
| 원고 검수 | 0.975 (81) | — | — | 0.000 (95) | 95/95, 비적용 14 |
| 세계관 검토 | 1.000 (59) | — | — | 0.000 (77) | 77/77, 비적용 18 |

묶음별(괄호는 문항 수):

| 역할 | 묶음 | 근거 재현율 | MRR |
|---|---|---:|---:|
| 질의응답 | 해리 포터 단일(60)·복수(30)·설정(30) | 0.483 · 0.283 · 1.000 | 0.328 · 0.250 · 0.101 |
| 질의응답 | TimeChara(5)·고전(5) | 0.300 · 0.600 | 0.300 · 0.340 |
| 질의응답 | 한국어 원고(24)·설정(14) | 1.000 · 1.000 | 0.944 · 0.113 |
| 집필 | 해리 포터 단일(60)·복수(30)·설정(30) | 0.367 · 0.183 · 1.000 | — |
| 집필 | 한국어 원고(24)·설정(14) | 1.000 · 1.000 | — |
| 원고 검수 | 설정 모순(51)·TimeChara(10)·관계(20) | 1.000 · 0.800 · 1.000 | — |
| 세계관 검토 | 충돌(30)·관계(15)·한국어 설정(14) | 1.000 · 1.000 · 1.000 | — |

읽는 법:

- **미래 누설은 4역할 모두 0이다.** 뒤 회차까지 발행된 질의응답에서도 기준 회차 뒤 원고·공개 전 카드·뒤에 생긴 관계가 모델 입력에 가지 않았고, 모든 역할이 세계관을 기준 회차로 읽었다. NovelBrain 필터와 같은 조건이라 규칙 집행의 확인이다([NovelBrain 평가 §6](novelbrain.md#6-한계)과 같은 해석).
- **설정 근거는 다 들어가고 순위는 뒤다.** 기준 회차의 설정이 6만 자 안이라 NovelBrain이 전부 넣는다(설정 재현율 1.0). Q&A는 원고 8건 뒤에 설정을 붙이므로 정답 카드가 9위 이하가 되어 설정 질문의 MRR이 0.10·0.11이다. 모델은 16건을 모두 읽으므로 곧 품질 하락은 아니다([검색 품질 평가 §3](retrieval.md#3-지표)).
- **해리 포터 원고 근거는 검색이 정한다.** Q&A·집필의 원고는 Elasticsearch 상위 8을 그대로 넘기므로 원고 재현율(단일 0.48·복수 0.28)은 검색 재현율에 가깝다(v3 S Q&A Recall@8 0.50, 실제 Content 검색). 집필은 요청 문장이 길어져 검색이 흐려져 더 낮다(0.37·0.18). 직전 회차 끝은 206문항 모두 들어갔다.
- **원고 검수의 낱말 검색은 초안 전체로 앞 회차 근거를 찾는다.** TimeChara 초안 10건 중 8건에서 6만 자 안에 정답 문단을 넣었다(BM25 상위가 예산을 채운다).
- 작은 한국어 샘플은 코퍼스가 작아 원고 재현율이 1.0이다. 이 값은 회귀 확인이고 일반 정확도가 아니다.

## 저장(Langfuse, DEC-55)

정본은 Langfuse이고 운영은 AI가 읽어 준 값을 옮긴다(`app/evaluation/writing/store.py`).

- 실행 하나 = 실행 id에서 정한 trace 하나(`Langfuse.create_trace_id(seed='writing-eval:<run>')`).
- 그 trace에 관측을 한 번씩 남기고 고치지 않는다: `writing_eval.accepted`(input = 실행 정보 `{id, label, source, modes, roles, startedAt, appCommit, evalCommit, model, judge, costUsd, costEstimated, prompts}`), `writing_eval.finished`(output = `{status: completed|failed, summary, error}`, 실패면 level ERROR).
- 결과 한 줄 = 점수 하나: 이름 `writing.<mode>.<role>.<metric>`, id는 결과 키에서 정한 UUID이고 점수 시각은 실행 시작 시각이라 다시 올려도 같은 점수를 덮어쓴다(Langfuse는 id·이름·날짜가 같을 때만 교체한다). 값이 있는 줄은 NUMERIC, 없는 줄은 상태 글의 CATEGORICAL, metadata `{case, rep, status}`.
- `prompts`는 역할별 사용한 프롬프트다. v3는 Langfuse를 끄고 앱 커밋의 코드 지시문으로 돌아 `{source: 'code', commit, files: {경로: sha256}}`이다.
- 비용은 장부로 센 **추정치**다(`costEstimated: true`, 실제 청구액 아님).

## 과거 결과 이관(v3)

v3 원자료(해리 포터 원문·문항·모델 응답 포함)는 로컬 `.data`에만 있고 저장소에 두지 않는다. 이관기 `backend/ai-service/eval/writing/v3_import.py`가 그 폴더를 읽어 결과 계약으로 옮기고 다시 집계해 원본 `aggregate.json`과 같을 때만 Langfuse에 올린다.

```bash
cd backend/ai-service
uv run --locked --extra dev python eval/writing/v3_import.py <v3 폴더>            # 다시 집계·원본 대조만
uv run --locked --extra dev python eval/writing/v3_import.py <v3 폴더> --upload   # 같으면 Langfuse에 올린다(LANGFUSE_* 필요)
uv run --locked --extra dev python -m pytest eval/writing                        # 이관기 단위 테스트(합성 폴더, CI는 tests/만 돈다)
```

- 옮기는 동결 자료 `frozen/generation.json`·`pipeline.json`·`metrics_v3.py`의 해시가 `manifest.json`과 다르면 멈춘다(동결 뒤 바뀐 자료로 이관하지 않음).
- v3의 S(검색) 결과(`frozen/search.json`·`main/search.jsonl`)는 옮기지 않는다. 이관한 실행의 `modes`는 `G`·`P`이고 N 결과는 없다.
- 다시 낸 개수는 같아야 하고 점수는 1e-9 안이어야 한다: G·P 계획·채점 수, 공식 점수, 통과·판정 수, 역할별 G·Faithfulness·진단·P 평균과 건수(`bad_reason`은 v3가 건수 합으로 보고해 합으로 대조).
- 올리는 것: 사례 id·점수·상태·집계, 시나리오 이름·기대 결과(self-host Langfuse만, 문항 본문·응답 없음). 시나리오 이름은 평가 자료의 일부라 이관기(`SCENARIOS`)에 있다.
- 다시 올리면 점수는 덮어쓰고 접수·종료 관측은 하나씩 더 생긴다. 읽는 쪽은 가장 늦은 종료를 쓴다(#1029).

**재현 결과(2026-11-30, 실제 원자료, 업로드 전)**: 결과 3,599줄, S 193/193 · G 889/890 · P 33/33 채점, 공식 56.97837752525252(56.98/100), 시나리오 통과 12/33(36.4%), 역할별 평균·건수 모두 원본과 일치.
S를 뺀 뒤 다시 확인(2026-12-02): 결과 3,406줄(S 193줄 제외), G 889/890 · P 33/33, 공식 56.97837752525252, 역할별 G·Faithfulness·진단·P 원본과 일치.

## 실행(#1029)

운영 화면에서 전체 파이프라인(P) 또는 역할 하나의 G·N(N은 NovelBrain을 쓰는 질의응답·집필·검수·세계관만)을 실행한다. 실행은 AI `ai-jobs-worker`(jobs 큐 `writing_eval.run`)가 하고 결과·상태는 위 저장 형태로 Langfuse에 남는다.

**사용자 결정(2026-11-30)**: 격리 작품은 기존 시드 작가 계정(`WRITING_EVAL_EMAIL`, 기본 `writer@example.test`, 비밀번호 `WRITING_EVAL_PASSWORD`)으로 만들고 **지우지 않는다**. 해리 포터 고정 자료는 self-host Langfuse에만 둔다. 1회 비용 상한은 없고(관리자가 누를 때·정기 작업일 때만 돈다) 화면에 추정 비용을 보인다. G·P 실행기를 현재 앱 코드로 옮겼다. N은 작가 계정·Content를 쓰지 않는다(2026-12-02, 검색 S 대체).

| 경로 | 내용 |
|---|---|
| AI `POST /internal/v1/writing-evaluations` `{role?}` | 202 `{runId}`. 같은 대상(전체 또는 그 역할)이 대기·실행 중이면 409, 큐에 못 올리면 그 실행을 실패로 닫고 503. 접수 때 역할별 production 프롬프트 버전을 실행 정보 `prompts`에 남긴다 |
| AI `GET /internal/v1/writing-evaluations` | 최근 180일 실행 목록(최신 먼저, 요약 없음) |
| AI `GET /internal/v1/writing-evaluations/{runId}` | 실행 하나와 요약(끝난 실행만), 없으면 404 |
| 운영 `GET·POST /api/v1/operations/llmops/writing-evaluations`, `GET …/{runId}` | 권한 `llm`. 역할은 8역할만(그 밖은 400). AI 응답을 그대로 옮긴다(집계하지 않는다). 시작은 활동 기록 `WRITING_EVAL_START` |
| 운영 정기 작업 kind `writing_eval` | params `role`(선택, 없으면 P). 작업 기록은 'AI가 접수함'이고 결과·상태는 그 실행(target = runId)이다 |

**상태**: 종료 관측(`writing_eval.finished`, 여럿이면 가장 늦은 것)의 `completed`·`failed`, 없고 시작 관측(`writing_eval.started`)이 있으면 `running`, 접수만 있으면 `queued`. 대기가 30분·실행이 6시간을 넘기면 워커가 없는 것으로 보고 `failed`(고정 문구)다. 실패 이유는 고정 문구뿐이고 서버 로그에는 예외 이름만 남긴다.

**실행기**(`app/evaluation/writing/`): 고정 자료(`fixtures`, Langfuse Dataset `writing.v3.fixtures`) → G(`generation`: 동결 문항 890개를 현재 역할 호출로 생성, 메인은 하위 도구를 고정 결과로 바꾼다) · N(`novelbrain`: 역할별 NovelBrain 세트로 운영 근거 선택 함수를 부르고 Content MCP·원고 검색만 고정 자료로 바꾼다, [NovelBrain 평가(N)](#novelbrain-평가n)) · P(`pipeline`: 반복마다 격리 작품을 준비하고 새 대화로 실제 집필 채팅 한 턴, Guard 판정·실행 기록 id는 그 대화의 Langfuse 관측에서 읽는다). 채점(`judge`)은 v3와 같은 G-Eval 기준·단계, Ragas Faithfulness, AgentEvals strict 궤적(0.0.9)이다.

**고정 자료 올리기**(로컬 `.data`에서 한 번, 다시 올려도 같은 항목을 덮어쓴다):

```bash
cd backend/ai-service
uv run --locked --extra dev python eval/writing/v3_seed.py --v3 <v3 폴더> --hp <hp 폴더> --data <v2 .data 폴더> --upload
RUN='uv run --locked --extra dev --extra manuscript python eval/writing/novelbrain_set.py'
MANUSCRIPT_EMBEDDING_MODEL_DIR=<e5-small> $RUN build --v3 <v3 폴더> --hp <hp 폴더> --data <v2 .data 폴더> --out eval/writing/.data   # N 세트(E5 검색 고정, 모델 API 호출 없음)
$RUN run --v3 <v3 폴더> --hp <hp 폴더> --data <v2 .data 폴더> --out eval/writing/.data      # 같은 세트로 N을 로컬에서 돌려 results/novelbrain.json(집계만)
$RUN upload --out eval/writing/.data                                                         # novelbrain/* 를 같은 Dataset에 올린다
```

`v3_seed`는 동결 문항(G·P·관계)·공개 세계관 카드·해리 포터 세계관과 회차 199편·비교 작품 2편·공개 세계관 목록을 약 300KB 조각으로 올린다. 옛 S 전용 자료(동결 S 문항·재표현 질문·TimeChara 기준 회차)는 더 올리지 않고 `novelbrain_set`이 로컬에서 읽어 N 세트를 만든다.

## 화면(#1030)

새 탭·페이지 없이 LLM Ops `프롬프트·평가`에 둔다. 숫자는 모두 API 값이고 화면은 집계하지 않는다.

- **에이전트별 평가**(전체 흐름일 때 기존 표 위): 집필 AI 8역할마다 한 행. 공통 G-Eval 0~100% 막대·**NovelBrain 근거**(NovelBrain을 쓰는 4역할만 근거 재현율 막대와 미래 누설 한 줄, 누설이 있으면 위험 색, 나머지는 '해당 없음')·채점/대상·결과 실행(버전·실행일, 이관분은 '과거 결과')·실행 버튼(4역할은 `G·N 실행`, 나머지는 `G 실행`, 대기·실행 중이면 그 상태). 행을 펼치면 그 역할에 정한 지표만(아래 표, 결과가 없는 지표는 빼고) 평균·채점/계획과 제품 실패·미채점·비적용 수를 G 묶음과 그 아래 점선으로 나눈 'NovelBrain 근거 선택' 묶음(세트 구성 한 줄, 근거 순위는 소수, 미래 누설은 '낮을수록 좋음')으로 보이고, 사용한 프롬프트(Langfuse production 버전 또는 코드 지시문 커밋)·채점 모델. '평가 결과' 선택의 기본은 역할마다 가장 최근 완료 실행이다. 시뮬레이션·GEPA·전처리 추출 행과 기존 회귀 평가 표는 그대로 아래에 있다.

  | 역할 | 화면 지표(순서대로) |
  |---|---|
  | 요청 판정 | 생성 품질(G-Eval) · 판정 정확도(`correct`) · 기능 선택 F1(`f1`) |
  | 메인 에이전트 | 생성 품질(G-Eval) · 기대 경로(`trajectory`) |
  | 작품 질의응답 | 생성 품질(G-Eval) · 근거 충실도(Faithfulness) · 답변 정확도(`answer_correct`) / N 근거 재현율 · 근거 순위(MRR) · 미래 누설 |
  | 원고 검수 | 생성 품질(G-Eval) · 근거 충실도(Faithfulness) · 설정 모순 탐지(`consistency_detected`) / N 근거 재현율 · 미래 누설 |
  | 세계관 검토 | 생성 품질(G-Eval) · 근거 충실도(Faithfulness) · 설정 충돌 탐지(`world_conflict_detected`) / N 근거 재현율 · 미래 누설 |
  | 기획·집필·수정 | 생성 품질(G-Eval) / N 근거 재현율 · 직전 회차 유지 · 미래 누설 |
  | 고증 조사 | 생성 품질(G-Eval) · 근거 충실도(Faithfulness) |
  | 심의 등급 | 생성 품질(G-Eval) · 판정 정확도(`correct`) |

  **사용자 결정(2026-12-01)**: 위에 없는 지표(심의 `bad_reason`, 역할에 맞지 않는 Faithfulness·비적용 행 등)는 화면에서 뺀다. 지표 이름은 바꾸지 않고, 결과·API·Langfuse에는 그대로 남는다.
  **사용자 결정(2026-12-02)**: 검색(S) 지표 자리를 NovelBrain(N)으로 바꾸고 표에 N 열을 둔다(펼친 행에만 두는 안 대신). 2026-12-02 전 기록의 S 집계는 AI가 읽을 때 빼서 화면에 보이지 않는다.
- **전체(AI 파이프라인)**: [AI 파이프라인 계약](../design/operations-ai-pipeline-contract.md#화면)의 전체 파이프라인 평가 패널.
- 대기·실행 중인 평가가 있으면 15초마다 목록을 다시 읽어 버튼 자리의 상태를 맞춘다. 정기 작업 종류에 `writing_eval`(집필 AI 평가(v3))이 더해졌다.

## 한계

- 새 실행의 비용은 아직 세지 않는다(`costUsd = null`, 화면은 '추정 없음'). v3 이관분만 장부 추정치가 있다.
- N의 검색 발췌는 세트를 만들 때 E5로 고정한 값이다. Content Elasticsearch의 근사 탐색(`num_candidates` 48)·판본 재대조와 다를 수 있고, 조각 위치는 파이썬 글자로 센다(BMP 밖 글자가 있으면 Content의 UTF-16 위치와 어긋난다). Content 검색 품질은 이 평가 밖이다.
- N은 운영 함수를 그대로 부르지만 Content MCP·검색을 모듈 함수 바꿔 끼우기(patch)로 대신한다. 작업 워커가 prefork(프로세스마다 작업 하나)일 때만 다른 작업과 섞이지 않는다.
- N 세트의 해리 포터 질의응답 정답 근거는 v3 S 정답 구간이고, 집필 문항은 그 질문을 집필 요청 틀에 넣은 합성 요청이다. 사람이 검수한 세트가 아니다. 한국어 샘플은 작아 원고 재현율이 1.0으로 포화된다.
- P의 검수·세계관 Faithfulness 근거는 컨테이너 캡처 대신 같은 고정 자료로 시드한 세계관의 설정·관계다.
- 이전 S 실행이 공개 세계관 27개를 작가 계정의 **공개** 세계관으로 만들었다(지우지 않았다). N은 더 만들지 않는다.
- 격리 작품은 제목으로 다시 쓰므로 실패한 실행이 원고를 바꿨다면 다음 실행이 그 상태에서 시작한다(계약 `no_write`가 그 실행을 실패로 남긴다).
- 첫 P 실행은 격리 작품의 회차를 대량으로 발행해(반복마다 1~30화) Content가 회차마다 원고 임베딩 색인을 AI 서비스에 요청한다. 8GB Docker 환경에서는 이 색인 부하로 엔진이 멈추거나 Content 호출이 실패해 반복이 실행 누락(미채점)·총점 보류가 될 수 있다(2026-11-30 E2E에서 확인). 작품은 제목으로 다시 쓰므로 색인이 끝난 뒤의 실행은 새 발행이 거의 없다.
- 실행 중 워커가 죽으면 이어 받지 않는다(6시간 뒤 실패로 보이고 다시 누르면 처음부터 돈다).
- `traceId`는 새 실행부터 있다. v3 반복은 실행 기록이 없어 화면이 기록 열기를 보이지 않는다.
- 같은 역할 점수가 여러 프롬프트의 결과라 이 점수로 프롬프트 승격 게이트를 자동 적용하지 않는다.
