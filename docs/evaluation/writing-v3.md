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

운영 화면에서 전체 파이프라인(P) 또는 역할 하나의 G·S(S는 Q&A·검수·세계관·고증만)를 실행한다. 실행은 AI `ai-jobs-worker`(jobs 큐 `writing_eval.run`)가 하고 결과·상태는 위 저장 형태로 Langfuse에 남는다.

**사용자 결정(2026-11-30)**: 격리 작품은 기존 시드 작가 계정(`WRITING_EVAL_EMAIL`, 기본 `writer@example.test`, 비밀번호 `WRITING_EVAL_PASSWORD`)으로 만들고 **지우지 않는다**. 해리 포터 고정 자료는 self-host Langfuse에만 둔다. 1회 비용 상한은 없고(관리자가 누를 때·정기 작업일 때만 돈다) 화면에 추정 비용을 보인다. G·S·P 실행기를 모두 현재 앱 코드로 옮겼다.

| 경로 | 내용 |
|---|---|
| AI `POST /internal/v1/writing-evaluations` `{role?}` | 202 `{runId}`. 같은 대상(전체 또는 그 역할)이 대기·실행 중이면 409, 큐에 못 올리면 그 실행을 실패로 닫고 503. 접수 때 역할별 production 프롬프트 버전을 실행 정보 `prompts`에 남긴다 |
| AI `GET /internal/v1/writing-evaluations` | 최근 180일 실행 목록(최신 먼저, 요약 없음) |
| AI `GET /internal/v1/writing-evaluations/{runId}` | 실행 하나와 요약(끝난 실행만), 없으면 404 |
| 운영 `GET·POST /api/v1/operations/llmops/writing-evaluations`, `GET …/{runId}` | 권한 `llm`. 역할은 8역할만(그 밖은 400). AI 응답을 그대로 옮긴다(집계하지 않는다). 시작은 활동 기록 `WRITING_EVAL_START` |
| 운영 정기 작업 kind `writing_eval` | params `role`(선택, 없으면 P). 작업 기록은 'AI가 접수함'이고 결과·상태는 그 실행(target = runId)이다 |

**상태**: 종료 관측(`writing_eval.finished`, 여럿이면 가장 늦은 것)의 `completed`·`failed`, 없고 시작 관측(`writing_eval.started`)이 있으면 `running`, 접수만 있으면 `queued`. 대기가 30분·실행이 6시간을 넘기면 워커가 없는 것으로 보고 `failed`(고정 문구)다. 실패 이유는 고정 문구뿐이고 서버 로그에는 예외 이름만 남긴다.

**실행기**(`app/evaluation/writing/`): 고정 자료(`fixtures`, Langfuse Dataset `writing.v3.fixtures`) → G(`generation`: 동결 문항 890개를 현재 역할 호출로 생성, 메인은 하위 도구를 고정 결과로 바꾼다) · S(`search`: 동결 재표현 질문 193개, 작가 계정에 검색용 작품·관계 세계관·공개 세계관을 준비) · P(`pipeline`: 반복마다 격리 작품을 준비하고 새 대화로 실제 집필 채팅 한 턴, Guard 판정·실행 기록 id는 그 대화의 Langfuse 관측에서 읽는다). 채점(`judge`)은 v3와 같은 G-Eval 기준·단계, Ragas Faithfulness, AgentEvals strict 궤적(0.0.9)이다.

**고정 자료 올리기**(로컬 `.data`에서 한 번, 다시 올려도 같은 항목을 덮어쓴다):

```bash
cd backend/ai-service
uv run --locked --extra dev python eval/writing/v3_seed.py --v3 <v3 폴더> --hp <hp 폴더> --data <v2 .data 폴더> --upload
```

동결 문항 4개·공개 세계관 카드·동결 재표현 질문·TimeChara 기준 회차·해리 포터 세계관과 회차 199편·비교 작품 2편·공개 세계관 목록을 약 300KB 조각(2026-11-30 기준 248개, 약 1,470만 자)으로 올린다.

## 한계

- 새 실행의 비용은 아직 세지 않는다(`costUsd = null`, 화면은 '추정 없음'). v3 이관분만 장부 추정치가 있다.
- S 원고 검색은 Content 응답의 구간 대신 Langfuse `retrieval` 관측의 인용을 고정 회차 본문에서 찾아 구간으로 되돌린다. 같은 인용이 회차에 두 번 이상 있으면 첫 위치로 본다. Content 원고 색인(Elasticsearch)이 꺼져 있으면 S Q&A는 0점·미채점이 된다.
- P의 검수·세계관 Faithfulness 근거는 컨테이너 캡처 대신 같은 고정 자료로 시드한 세계관의 설정·관계다.
- 고증 S·G를 위해 공개 세계관 27개를 작가 계정의 **공개** 세계관으로 만든다(지우지 않는다). 시연 환경의 공개 세계관 목록에 보인다.
- 격리 작품은 제목으로 다시 쓰므로 실패한 실행이 원고를 바꿨다면 다음 실행이 그 상태에서 시작한다(계약 `no_write`가 그 실행을 실패로 남긴다).
- 첫 P·S 실행은 격리 작품의 회차를 대량으로 발행해(P 반복마다 1~30화, S 검색용 1~198화) Content가 회차마다 원고 임베딩 색인을 AI 서비스에 요청한다. 8GB Docker 환경에서는 이 색인 부하로 엔진이 멈추거나 Content 호출이 실패해 반복이 실행 누락(미채점)·총점 보류가 될 수 있다(2026-11-30 E2E에서 확인). 작품은 제목으로 다시 쓰므로 색인이 끝난 뒤의 실행은 새 발행이 거의 없다.
- 실행 중 워커가 죽으면 이어 받지 않는다(6시간 뒤 실패로 보이고 다시 누르면 처음부터 돈다).
- `traceId`는 새 실행부터 있다. v3 반복은 실행 기록이 없어 화면이 기록 열기를 보이지 않는다.
- 같은 역할 점수가 여러 프롬프트의 결과라 이 점수로 프롬프트 승격 게이트를 자동 적용하지 않는다.
