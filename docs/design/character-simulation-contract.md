# 인물 시뮬레이션·NovelBrain 계약 (#58)

> 상태: 2026-11-14 사용자 결정, 구현 진행 중(스택 draft PR). [UC-09](../usecase-spec/UC-09.md) · [RAG·시뮬레이션 설계](../writing-ai-architecture/03-rag-simulation-design.md#3-character-simulation-subgraph) · [Retrieval 계약](../writing-ai-architecture/07-retrieval-contract-and-mocks.md)

## 결정

| 항목 | 결정 |
|---|---|
| 목표 | 세계관 정본에서 **인물이 기준 회차까지 아는 것만** 찾는 기억 추론(NovelBrain) 위에서, 인물별로 격리된 에이전트와 나레이터가 턴을 이어 가는 시뮬레이션을 집필실 무대에서 실시간으로 보여 주고, 결과를 웹소설 장면(나레이션 지문 + 독백 + `"대사"`)으로 이어 붙여 작가 승인 시 회차 원고에 저장한다. |
| 진입 | 집필실 [시뮬레이션] 버튼으로 시작한다(아래 '버튼 진입'). 채팅 자유 입력은 Decision Guard가 명시적 시뮬레이션 요청(`character_simulation`)으로 판정하면 메인 에이전트의 `ask_character_simulation` 도구가 계획을 세우고 같은 장면 실행(`scene` 노드)에 들어온다(#473). 화면은 집필실 중앙의 **무대 패널**이고 채팅에는 상태 한 줄만 남는다(아래 '무대'). Decision Guard는 처음부터 이전 3턴의 요청·답변 앞 300자·실행 기능을 함께 보고 한 번만 판정한다(#781). 집필 요청이 섞인 대화에서 시뮬레이션 요청이 집필로 끌려가는 것은 지시문이 막고(history는 지칭·대답을 풀 때만 쓰고 이미 실행된 기능은 이번 요청이 다시 요구할 때만 고른다), 정확도는 #783 평가 세트로 확인한다. |
| 모드 | **IF 모드**: 메인 에이전트와 정한 "만약 ~했다면?" 전제 하나만 강제, 인물은 자유. **흐름 모드**: 메인 에이전트와 정한 비트(장면·사건 순서)를 따른다. 흐름 모드는 메인 에이전트 단독 집필에서 생기는 오류를 인물 격리로 해결하는 장치다. |
| 인물 입력 | DEC-47 인물 문서. `IDENTITY.md`(카드 본문)·`SOUL.md`(말투·사고)·`GOAL.md`(목표)·`memory/NN회차.md` 중 **기준 회차 이하**만. 다른 인물의 문서·비공개 생각은 넣지 않는다. 필수는 `IDENTITY.md`·`SOUL.md`이고 `GOAL.md`는 선택이다([필수 인물 문서](#필수-인물-문서와-시작-검증--357624)). |
| 모델 | 인물 대사(act)는 OpenAI `gpt-6.1-terra`(사용자 결정 2026-11-23, 근거 [원문 평가 §14](../evaluation/simulation-original.md), `agent.ACT_MODEL`, `SIMULATION_ACT_MODEL`로 덮어쓴다), 나레이션·독백·검사·요약은 OpenAI `gpt-6-luna`(DEC-28, 기존 `OPENAI_MODEL` 설정), 연출 결정은 OpenAI Decisions(`gpt-6-luna`)다. |
| 실행 틀 | 장면은 LangChain `create_agent` + 미들웨어·훅·콜백·이벤트 리스너로 쓴다(#362, 사용자 결정 2026-11-14). Q&A·집필·고증·검수 업무 Agent도 #373(DEC-52)에서 `create_agent` + 공통 미들웨어(`app/agent_runtime.py`)로 바뀌었고, 이들을 묶는 바깥 오케스트레이션은 LangGraph 그래프 그대로다. |
| 연출·시점 | 인물이 말하기 전에 매 턴 연출 결정(나레이션·독백·인물 대사·마무리, 화자, 시점)을 거친다. 시점은 전지적·인물의 3인칭 제한·인물의 1인칭이며 비트마다 바뀔 수 있다. 독백은 나레이터가 시점 인물의 지식 범위로 쓴다. |
| 저장 | 시뮬레이션 기록은 대화 체크포인트에만 남는다. 장면이 끝나면 승인 질문(`waiting`, `awaitingApproval`)으로 작가 승인을 받고, 승인 시에만 Content MCP로 열린 회차 초안 끝에 나레이션·독백·대사를 순서대로 이어 붙인다(DEC-36, UC-09 최소 보장). 원고·설정 정본 자동 반영은 없다. |
| 새 의존성 | `langchain`(v1)·`langchain-typesafe==0.0.1a3`(사용자 승인 2026-11-14, `uv add`로 `pyproject.toml`·lockfile 갱신, 다른 패키지 버전은 바뀌지 않았다). 시뮬레이션의 모델 호출(`agent.py`)도 업무 Agent와 같은 `langchain-openai`(#373에서 추가, 새 의존성 없음)의 `ChatOpenAI`로 보낸다(사용자 지시 2026-11-22, 이전에는 OpenAI SDK `responses.parse` 직접 호출. 아래 '모델 호출은 `ChatOpenAI`'). BM25·PPR·RRF는 표준 라이브러리로 계산한다. 평가 스크립트의 일회성 도구는 `uv run --with`로만 쓰고 `pyproject.toml`·lockfile을 바꾸지 않는다. |

## NovelBrain — 차례로 쌓는 4단계

| 단계 | 구성 | 앞 단계의 약점 | 출처 |
|---|---|---|---|
| 0 | **세계관 그래프 + PPR**: 질문에서 찾은 인물·장소 카드를 출발점으로 기준 회차 시점의 관계(DEC-51)를 따라 Personalized PageRank | 기준선(작가가 만든 정본) | HippoRAG, KAG |
| 1 | + 원고 벡터: 기존 Content 내부 검색(`POST /internal/v1/ai/qa/retrieval`) 발췌 | 그래프에 연결되지 않은 장면·대사·감정 | 기존 Elasticsearch kNN |
| 2 | + BM25(카드·인물 문서 본문) → 세 순위를 RRF(`k=60`)로 합산 | 벡터가 놓치는 고유명사·지명 | GBrain |
| 3 | + 시점·인물 필터: 그 인물의 기준 회차 이하 기억과, 그 인물이 끝점인 관계(끝점 조건뿐이라 비밀 관계는 막지 못한다, 아래 한계)·공개 카드만 남김 | 미래 정보·다른 인물의 비밀 | KAG식 범위 강제, DEC-47 |

- 실행 순서와 평가 표가 같다. 단계별 누적 점수와 함께 방식별 단독 점수를 평가에 낸다.
- 위치: `backend/ai-service/app/novelbrain/`. 순수 함수(`ppr`·`bm25_rank`·`rrf`·`filter_for_character`)와 한 번의 조회 함수 `recall(...)`로 둔다. 평가 스크립트도 같은 순수 함수를 import한다.
- 작가 문맥의 예산 초과 검색(작가 Q&A는 예산 안에서도)은 별도 경로다: 기존 BM25·원고 RRF의 원고 위치·순서를 보존하고 설정·관계 슬롯만 E5 코사인 순위로 채운다(DEC-63). 인물 `recall`은 이 벡터를 사용하지 않는다. 상세는 [작가 검색 계약](../writing-ai-architecture/07-retrieval-contract-and-mocks.md#qa-세계관-근거-490)이다.
- 데이터 출처(AI는 DB에 직접 접속하지 않는다): 카드·관계·인물 문서는 Content MCP `world_studio_read(id, episode)`(작가 토큰, 소유자만), 원고 발췌는 기존 Retrieval 도구(`scopeToken`). 세계관 ID는 Content MCP의 작품·회차 세계관 조회 도구로 찾는다. 작품에 연결한 세계관이 없는 Fork는 원작 세계관을 읽기 전용으로 이어받아 `world_studio_read` 대신 MCP `work_inherited_world`로 읽는다([Fork 이어받기](#fork-이어받기-365)). Content 서버 변경은 필요할 때만 하며, 하면 이 문서에 추가한다.
  회차를 지정한 조회(`world_studio_read(id, episode)`)가 409(회차별 관계로 이전되지 않은 기존 세계관)를 돌려주면 시뮬레이션은 회차를 생략해 최신 관계로 다시 조회하지 않는다. 기준 회차와 다른 관계로 검색을 진행하지 않으려는 것이며, 그 Content 메시지 그대로 단계를 `failed`로 끝낸다(대체 조회·notice 없음).

### `recall` 인터페이스

```python
def recall(world: WorldSnapshot, character_id: str | None, episode: int, query: str,
           stage: Literal[0, 1, 2, 3] = 3, manuscript: list[Excerpt] = (), k: int = 8) -> RecallResult
```

- `WorldSnapshot`: `world_studio_read` 응답에서 만든 카드(id·cardType·title·text·`characterDocs`·`revealFromEpisode`)와 그 회차의 관계 목록. 관계에는 `category`를 더하고(`identity`를 읽으려는 것이다, [「동일 인물」](#동일-인물--dec-53)) 카드 `text`와 관계 `body`의 본문 링크는 글자로 벗겨 넣는다(UUID가 입력·BM25에 섞이지 않게, DEC-53).
- `RecallResult.items[]`: `{ref, source: graph|manuscript|bm25, text, rank, score}`, `RecallResult.gaps[]`: 확인할 수 없어 제외한 항목.
- 필터 단계에서 지식 출처·시점을 확인할 수 없는 항목은 결과에서 빼고 `gaps`에 남긴다. 사실로 채우지 않는다(설계 §3).
- 구현 규칙(2026-11-14 확정): ref는 `card:<id>`·`card:<id>#identity|soul|goal|ep<NN>`·`relation:<id>`·`manuscript:<발췌id>`다. 0단계는 PPR 점수, 1단계부터 RRF 합산이다.
- 관계 문서의 문장은 'A → B 「관계명」 = B는 A의 관계명'(DEC-54)으로 읽히게 쓴다: 방향 있는 관계는 `A의 관계명: B`(관계명이 없으면 `A → B`), 대칭은 `A ↔ B: 관계명`, 방향 미상은 `A — B: 관계명`이고 부정이면 끝에 `아님`을 붙인다(`A의 관계명: B 아님`). 모델 입력 `known`의 관계 문서(시뮬레이션 `_relations`, 설명이 있으면 뒤에 ` — 설명`)와 NovelBrain의 현재 관계 근거가 `novelbrain.relation_text` 한 함수를 써서 같은 읽기를 쓴다(예전 `A → B: 관계명`은 'A가 B의 관계명'으로도 읽혀 UI와 반대일 수 있었고, 시뮬레이션은 방향 미상을 `↔`로, NovelBrain은 `—`로 달리 적었다).
  인물 필터는 다른 인물의 SOUL·GOAL·회차 기억, 자기 기준 회차 뒤 기억, `revealFromEpisode`가 기준 회차 뒤인 카드를 조용히 뺀다.
  확인할 수 없는 것은 `gaps`로 남긴다: 관계로 연결되지 않은 인물·사건·물건 카드, 그 인물이 끝점이 아닌 관계, 상대 카드가 미공개이거나 스냅샷에 없는 관계,
  인물 이름이 나오지 않는 원고 발췌, Retrieval의 원고 아닌 발췌(`relationship_current_not_episode`·`setting_via_retrieval`), 형식을 알 수 없는 ref.
  부정(`polarity=denied`) 관계는 '연결'로 치지 않고 PPR 간선에서도 빼며, 관계 항목에는 `카엘의 스승: 리라 아님`처럼 부정임을 드러낸다.
  `revealFromEpisode`가 없는 카드('작가 전용')는 허용한다: 독자에게만 숨고 인물 지식에는 시점 제한이 없다(독자 노출 기준이지 인물 지식 기준이 아니며, 막으면 대부분의 세계 설정이 빠진다. DEC-53에서도 그대로다). 인물에게도 숨기려면 카드의 공개 회차를 정한다. 공개 값만 있던 기존 카드는 유효 공개 회차가 1이라 어느 기준 회차에서도 허용이다.
  `world.episode`가 기준 회차보다 늦으면 ValueError다. `GOAL.md`는 회차 표시가 없어 자기 인물이면 항상 허용한다. 옛 `MEMORY.md`(`characterDocs.memory`)는 `00회차`로 옮겨 읽는다(DEC-47).

## 시뮬레이션 실행

```text
메인 에이전트: 모드 판정 → IF 전제 또는 비트 목록 + 참여 인물 확정 (정하지 못하면 `clarify` 한 문장으로 되묻고 작가가 다음 메시지로 답한다. 비트가 없으면 계획 호출이 제안한 비트로 진행. 버튼 진입은 양식 값을 그대로 쓴다)
 → 장면 에이전트(create_agent)가 턴마다:
     연출 결정(Decisions: 이번 턴·화자·시점) → 도구 하나 실행
        narrate    나레이션: 전지적이면 기준 회차까지의 세계관(NovelBrain 2단계, 인물 필터 없음), 인물 시점이면 그 인물의 지식 범위(3단계 필터)
        monologue  시점 인물의 속마음을 나레이터가 그 인물의 지식·말투로(대사와 따로 쓰는 턴)
        speak      그 인물만 아는 것으로 대사와 짧은 행동(인물마다 격리된 호출)
        end_scene  마무리 나레이션
     → 검사(아래 오류 1~3, IF 전제/비트 진행. 나레이션은 미래 누설) → 위반이면 그 턴만 재생성(최대 2회) → 그래도 위반이면 멈춘다(부분 결과 + `stopReason`)
     → 통과하면 턴을 장면에 붙이고 턴 이벤트(SSE step)를 내보낸 뒤 interrupt(awaitingScene)로 작가의 조작을 기다린다
 → 종료(흐름: 마지막 비트 완료, IF: 장면 완결 → 마무리 나레이션 / 작가의 stop) → 승인 대기(awaitingApproval) → 승인 시 회차 초안 반영
```

- **턴 겹침(#1052):** 모델 검사가 도는 동안 다음 턴의 연출·생성을 먼저 시작한다. 대화 안(pausing)도 겹친다. pausing은 턴마다 승인하는 뜻이 아니라 장면이 멈출 때 작가를 기다리는 뜻이고, 장면이 멈추면(pending, interrupt 직전) 미리 만든 턴은 장면과 step에 넣지 않고 버린다. 연출 입력은 검사 전의 그 턴 내용이고, 검사가 통과하고 통과 뒤 규칙도 그 결정을 받아들이며 장면이 이어서 진행되면 미리 만든 턴을 이어서 검사한다. 검사가 실패하거나 통과 뒤 규칙(마무리·비트 전환)이 그 결정을 받아들이지 않으면 미리 만든 턴은 버린다. 실패하면 그 턴만 피드백을 붙여 최대 2회 다시 쓰고, 다시 쓰는 동안은 겹치지 않는다. 통과한 턴만 장면 결과와 step에 올린다. 버린 턴의 모델 사용량도 장부에 남긴다. 겹치지 않는 경우: 다시 말하기, 끼어들기 메모, 마무리(`end`), 대사 12턴·전체 40턴 한도에 닿는 턴, 연출이 턴 없이 끝내는 경우, AI 자율 연재(`overlap=False`. 보는 사람이 없어 버린 턴의 모델 호출은 크레딧만 남는다). 진행 중 검사(`asyncio.Task`)는 체크포인트 상태가 아니라 요청의 `SceneContext`에만 두고, 재개 때는 겹침 없이 시작한다.
- **실시간 초안(#1052 B안, 2026-12-01):** 검사 전 글을 진행 스트림의 장면 결과 `drafts`로 보낸다. 저장·체크포인트·원고 반영 대상이 아니다. 항목은 `index`(확정되면 들어갈 턴 번호)·`kind`·`characterId`·`characterName`·`pov`·`prose`(부분일 수 있음)·`attempt`(0=첫 생성, 1~2=다시 쓰기)·`status`(`writing`|`checking`)다. 생성 중은 `writing`, 검사 중은 `checking`이고, 겹치면 최대 2개(검사 중인 턴과 다음 턴의 생성)를 index 오름차순으로 보낸다. 통과한 턴은 같은 step에서 초안이 빠지고 `turns`에 들어가고, 검사 실패로 다시 쓰면 같은 index의 `attempt`가 오르며 `prose`가 처음부터 쌓이고, 버린 다음 턴은 초안에서 빠진다. 장면이 끝나면 빈 배열이다. 간격은 300ms 이하이고 마지막 글은 항상 보낸다. 스트림 writer가 없으면 초안을 만들지 않고 결과도 지금과 같다.
- 턴 한도로 멈춘 장면은 종료가 아니다. `stopped`(`stopReason: turn_limit`, 단계 `failed`)로 작가를 기다리고(`awaitingScene`), 작가가 줄을 고치거나 `stop`(장면 끝내기)해야 `completed`가 되어 그때부터 승인 대기로 이어진다. 멈춘 상태 자체는 승인·반영 대상이 아니고 부분 장면을 완료로 꾸미지 않는다.

- 위치: `backend/ai-service/app/simulation/`(장면 에이전트·도구·연출·검사·프롬프트)와 `app/orchestration/`의 `character_simulation` 노드 연결. 실행 틀·연출·무대는 아래 절을 본다.
- 인물 호출마다 그 인물의 입력만 새로 조립한다. 이전 인물의 입력·모델 대화 상태를 넘기지 않는다. 다른 인물에게는 인물이 겉으로 드러낸 행동(`observed`)과 나레이션이 모두에게 알린 것만 장면 상태로 보이고 속마음·독백은 가지 않는다.
- 인물 대사 한도 12턴(나레이션·독백은 세지 않고 전체 40턴이 안전 한도), 재생성 2회. 위반 반복·비트 거부·한도는 부분 결과(`status: stopped|failed`, `stopReason`)를 남기고 그 상태로는 승인 대상이 아니다(UC-09 E2). 대화 안에서는 멈춘 장면을 작가가 이어 가거나 `stop`으로 끝낼 수 있고, `stop`한 장면은 `completed`가 되어 승인 질문으로 이어진다(아래 '실패·중단').
- 인물 턴은 "대사"와 짧은 행동 묘사만 쓴다. 배경·장소·분위기 묘사는 나레이터 몫이다(인물 지침에서 금지). **대사만 인물의 말투(SOUL)**를 쓰고 대사 밖의 행동 묘사는 시점 규칙을 따른 서술체(-다)다: 전지적·3인칭 제한·다른 인물의 1인칭 시점이면 3인칭, 1인칭 시점이면 그 시점 인물만 1인칭이다(입력 `actionStyle: {person: third|first, subject}`를 서버가 정해 인물과 검사에 준다). 대사 따옴표는 서버가 직선 큰따옴표(`"`)로 통일한다(원고와 사용자 요구 `지문 + "대사"`에 맞춘 코디네이터 결정 2026-11-14. 「」·『』·둥근 큰따옴표 “ ”를 후처리로 바꾸고 짝 없는 따옴표·작은따옴표는 두며, DEC-48은 대사 따옴표를 정하지 않아 충돌하지 않는다).
- 같은 인물이 이 장면에서 앞서 한 대사와 거의 같은 대사를 되풀이하면(대사 부분만, 공백·문장부호를 뺀 글자열 유사도 0.8 이상, 10자 이상) 모델 검사 전에 서버가 걸러 다시 쓰게 한다(검사 종류 `repetition`, 라벨 '같은 말 반복'). 계속 되풀이하면 `check_failed`로 멈춘다. 다른 인물의 대사와는 비교하지 않는다.
- 인물이 자기 성격대로 비트를 거부하면 오류가 아니라 **기획 쪽 문제**로 보고 `stopReason: beat_rejected`로 멈춘다. '이대로 진행'(건너뛰기·강제)은 없다(2026-11-19 사용자 결정, #356): 작가는 거부한 인물의 설정집 카드나 흐름을 고쳐 다시 시도한다. 거부한 인물의 카드 id는 거부한 비트(`status: rejected`)의 `rejectedBy`에 실리고(「동일 인물」의 다른 이름 카드를 골랐으면 그 카드 id다. SOUL·GOAL·회차 기억은 본체 카드에서 고친다), 화면은 멈춘 무대에 그 카드의 편집 화면(`/worldstudio/{세계관 id}?card=<카드 id>`, 새 탭이라 무대와 쓰던 원고가 남는다)으로 가는 `설정집에서 고치기`와 장면 계획으로 가는 `흐름 고치기`를 보인다. 고친 뒤 `next`로 다시 시도하면 AI가 요청마다 세계관을 새로 읽으므로(`load_world`) 쌓은 턴을 지킨 채 그 비트부터 고친 문서로 이어 쓰고 거부 표시는 풀린다. 비트는 장면을 시작할 때 정해져 중간에 바꿀 수 없으므로 흐름(장면 계획)을 고쳤다면 장면을 끝내고 새 시뮬레이션으로 다시 시작한다.
- 작가가 중간에 넣는 한마디는 끼어들기 메모로 다음 턴에 반영한다(아래 '장면 조작').

### 흐름 모드가 해결하는 오류

| 오류 | 막는 방법 | 지표 | 이번 범위 |
|---|---|---|---|
| 1. 알면 안 되는 것(미래 정보·다른 인물의 비밀) | NovelBrain 3단계 필터 + 검사 | 지식 누설률 | ✅ |
| 2. 말투 섞임 | 인물마다 자기 `SOUL.md`만 넣고 따로 호출 + 검사(대사는 인물 말투, **행동 묘사는 `actionStyle`의 인칭·서술체(-다)**. 3인칭에 `저는·나는`이나 합쇼체·하오체 어미가 있으면 모델 검사 전에 서버가 걸러 다시 쓰게 한다) | 말투 일관성(1~7), 대사만 보고 화자 맞히기 정확도 | ✅ |
| 3. 호칭·관계 오류 | 회차별 관계를 인물 입력에 넣음 + 검사(검사 입력에만 `others`: 같은 장면의 다른 인물의 정체(IDENTITY)와 화자와 잇는 관계 ref를 더한다. 이름·친족 호칭·직함을 SOUL 호칭 규칙·관계·정체에 비춰 판정하고, 규칙이 금지했거나 근거 없이 부자연스러운 호칭이면 위반) | 관계 일치율 | ✅ |
| 4. 설정 위반 / 5. 시간·장소 불일치 / 6. 성격 붕괴 | 목록만 | — | 후속 |

### SSE·응답

- 기존 이벤트(`plan`·`started`·`step`·`waiting`·`done`·`error`)를 그대로 쓴다. 장면용 새 이벤트 종류는 없다(`answer`는 메인 에이전트의 답변 본문용이며 장면 글을 싣지 않는다, #618). 턴이 끝날 때마다의 `step`은 그때까지의 **누적** 결과를 담으며 화면은 같은 단계 항목을 교체한다.
- `character_simulation` 단계 결과(`StepResult.result`)와 턴마다의 `step` 이벤트는 다음 모양을 쓴다.

```json
{
  "mode": "if" | "flow",
  "premise": "IF 전제(흐름 모드는 null)",
  "beats": [{"index": 0, "text": "성문 대면", "status": "done" | "pending" | "rejected", "rejectedBy": "거부한 인물의 카드 id(status가 rejected일 때만, 아니면 null)"}],
  "turns": [{
    "index": 0, "kind": "narration" | "monologue" | "character",
    "characterId": "card-id(나레이션은 null, 독백은 시점 인물)", "characterName": "카엘(나레이션은 '나레이션')",
    "prose": "나레이션은 지문, 독백은 속마음, 인물 턴은 \"대사\"와 짧은 행동",
    "checks": [{"kind": "knowledge_leak" | "voice_mix" | "relation" | "premise" | "beat", "passed": true, "detail": "..."}],
    "regenerated": 0,
    "evidence": [{"ref": "...", "source": "graph" | "manuscript" | "bm25"}],
    "pov": "omniscient" | "limited:<인물 id>" | "first:<인물 id>",
    "editedByAuthor": false
  }],
  "notes": [{"afterTurn": 1, "text": "작가의 끼어들기 기록"}],
  "status": "running" | "paused" | "completed" | "stopped" | "failed",
  "stopReason": null,
  "notice": null | "원고 발췌 검색을 쓸 수 없어 세계관 설정만으로 진행했어요."
}
```

- `running`은 첫 턴 전, `paused`는 턴 사이 대기, `completed`는 장면 끝, `stopped`·`failed`는 멈춘 부분 결과(`stopReason` 코드: `check_failed`·`beat_rejected`·`turn_limit`·`call_limit`, 호출 실패는 null)다. 사람이 읽는 이유 문장은 `stopReason`이 아니라 단계의 `error`다. 나레이션·독백은 검사 결과(`checks`)를 내보이지 않는다.
- `notice`는 실패는 아니지만 작가가 알아야 할 진행 조건이다. Content가 원고 검색을 쓸 수 없다고 503으로 답하면(Elasticsearch·임베딩 장애 등, 원고 색인은 끄는 플래그 없이 항상 켜져 있어 '꺼진' 상태는 없다) 원고 발췌 없이 세계관 설정(NovelBrain 0·2·3단계)만으로 진행하고 이 필드에 이유를 채우며(한 번 붙으면 장면이 끝날 때까지 남는다), 그 밖의 검색 오류(403·404·409·422·기타 5xx, 우리 쪽 설정·연결 실패)는 그대로 단계 실패다.
- 화면은 `turns[].prose`를 종류별로 그리고(나레이션 지문 블록·독백 줄·인물 말풍선) `checks`·`evidence`는 접어서 보인다.
- 승인 시 반영 본문은 `turns[].prose`(나레이션·독백 포함)를 순서대로 빈 줄로 이은 텍스트이며, 기존 `content_mcp.apply_writing`의 Text 경로(초안 뒤에 잇기)를 쓴다.

## 실행 틀: LangChain `create_agent` + 미들웨어 (#362, 사용자 결정 2026-11-14)

| 개념 | 구현(`app/simulation/`) | 하는 일 |
|---|---|---|
| Middleware | `ProgressMiddleware`(공통, `app/agent_runtime.py`, #373) | 맨 앞 미들웨어. 턴이 끝나며 상태의 `step`에 남은 단계 항목을 다음 반복 앞(`before_model`)이나 실행 끝(`after_agent`)에서 LangGraph custom stream으로 한 번 흘린다 → SSE `step`(누적 결과). 훅마다 별도 노드라 턴 사이 interrupt 재개 때 다시 알리지 않는다 |
| | `StageMiddleware`(`scene_agent.py`) | 턴 사이 사람 개입(HITL에 준하는 `interrupt`): next·edit·redo·stop·반려를 받는다 |
| | `DirectorMiddleware` | 연출 결정을 거쳐 도구 호출을 만든다 |
| | `SceneCheckMiddleware` | 검사·최대 2회 재실행·통과한 턴을 장면에 붙임 |
| | `ModelCallLimit`·`ToolCallLimit`(라이브러리) | 호출 한도 안전망(`LOOP_LIMIT`=80). 넘으면 에이전트가 예외 없이 끝나고(`exit_behavior='end'`) 바깥 노드가 쌓은 턴을 지킨 채 `stopped`(`stopReason: call_limit`)·단계 `failed`로 기록한다 |
| Hook | `before_agent` | 승인 대기에서 돌아온 작가의 조작을 새 실행의 시작에서 장면에 반영 |
| | `before_model` | Stage: 턴 사이 대기 / Director: 연출 결정 |
| | `wrap_model_call` | Director: 결정대로 도구 호출을 만든다(모델을 부르지 않는다) |
| | `wrap_tool_call` | SceneCheck: 검사·재실행·장면 갱신·단계 항목(`step`)을 상태에 남김 |
| | `after_agent` | 턴 사이 표시 정리 |
| Callback | `UsageLedger`(공통, `app/agent_runtime.py`, #373) | 모델 호출마다 토큰·지연·실패(`agent.py`와 연출 결정 `director.py`가 공통 `MODEL_EVENT`로 알림)와 도구 실패를 모아, `ProgressMiddleware`가 단계 항목을 알릴 때(`STEP_EVENT`) 추적 span `simulation.turn`(턴 번호·상태는 `scene_agent.turn`)으로 남긴다. 본문·키는 없다 |

- 도구(`tools.py`)는 `narrate`·`monologue`·`speak`·`end_scene`이며 기존 입력 조립(NovelBrain recall·인물 격리)·`act`·`check`·검증을 그대로 쓴다. 같은 턴을 재생성할 때는 조회한 입력을 다시 만들지 않는다.
- **모델 슬롯**: 어느 도구를 쓸지는 연출 결정(Decisions)이 정하므로 `create_agent`의 모델은 호출되지 않는 자리 표시(`DirectorModel`)다. 그래서 장면에는 모델 노드의 호출 비용이 없다(인물·나레이션·검사·계획 호출은 도구 안에서 `agent.py`가 `ChatOpenAI`로 보낸다).
- **오케스트레이션 연결**: 바깥 그래프의 `character_simulation` 노드가 에이전트를 실행한다. 에이전트 상태(장면 `Scene` JSON 포함)는 바깥 그래프의 체크포인터(PostgreSQL)에 저장되고, 에이전트의 `interrupt`는 바깥 그래프로 전달돼 `waiting`이 된다. 같은 대화의 `resume`이 노드를 다시 실행하면 에이전트는 멈춘 자리에서 이어 간다. 노드는 요청마다 새로 만든 값(`SceneContext`: 계획·대상·요청·조회 토큰)만 넘기고 세계관·원고 발췌는 한 요청에 한 번 읽는다.
- 대화가 없으면(체크포인트 없음) 턴 사이에서 멈출 수 없어 `StageMiddleware` 없이 장면이 끝날 때까지 한 번에 돈다.

## 연출 결정 (인물이 말하기 전에 매 턴)

- 모델: `langchain_typesafe.TypeSafeClassifier`를 OpenAI Decisions(`POST https://api.openai.com/v1/decisions`, `gpt-6-luna`, 키 `OPENAI_API_KEY`)에 연결한 최소 서브클래스 `OpenAIDecisionClassifier`(`director.py`)다. 패키지 기본 경로(`/v1/systemone`)는 OpenAI에서 404이고 경로만 바꾸면 요청 형식이 달라 400이라 경로·요청 변환·응답 변환만 덮어쓴다. 형식의 정본은 `app/intent/agent.py`다. Decisions는 확률을 주지 않아 고른 값만 1.0으로 채우며, 거부·선택지 밖·질문과 다른 답은 실패다. 원 응답의 `usage`(`input_tokens`·`output_tokens`)는 패키지 응답으로 그대로 옮기고, 호출마다 `simulation.model` 이벤트(`director`)로 알려 `UsageCallback` 장부에 남긴다. 변환한 응답에는 원 응답의 `Content-Encoding`·`Content-Length` 같은 본문 헤더를 옮기지 않는다(이미 풀린 본문을 다시 풀려다 실패한다).
- 질문(모두 선택지): `turn`(나레이션·독백·대사·마무리 중 규칙이 허용한 것), `speaker`(대사를 할 인물. 제공사가 선택지 1개짜리 질문을 거절하므로 참여 인물이 한 명이면 묻지 않고 그 인물로 정한다, #682), `pov`(전지적·인물의 3인칭 제한·인물의 1인칭). 입력은 장면 요약(비트·최근 8줄·끼어들기 기록·규칙이 정한 이유)이며 인물은 별칭 `c1…`으로만 주고받는다(id·설정 문서·독백 내용은 보내지 않는다).
- 참여 인물(`state.cast`)은 등장을 허용한 범위이지 모두 등장해야 하는 목록이 아니다(사용자 결정 2026-11-14). 모든 인물이 한 번씩 말하거나 순서대로 돌아가며 말해야 한다는 규칙·지침·검사는 없고, 연출 결정이 장면에 필요한 인물만 고른다. 현재 비트가 특정 인물의 말이나 결정을 요구하면 그 인물을 우선하라는 지침만 있다.
- 지침: 흐름 모드에서 현재 비트가 인물이 말하거나 결정하거나 행동하는 내용이면 나레이션으로 요약하지 않고 `speech`로 그 인물이 직접 말하게 한다. 나레이션은 배경·분위기·시간의 흐름을 보탤 때만 고르고 이미 나온 내용을 되풀이하지 않는다.
- 규칙(`service.rules`): 장면 시작·작가의 끼어들기 메모·흐름 모드의 비트 전환은 나레이션이 먼저, 이야기가 끝났으면(IF는 장면 완결 판정, 흐름은 모든 비트 완료) 마무리(`end`, 직전 턴이 나레이션이면 마무리 나레이션도 더하지 않고 턴 없이 장면을 `completed`로 끝낸다), 직전 턴이 나레이션이면 나레이션을 연달아 쓰지 않고(독백·대사만, 장면 시작의 첫 나레이션 뒤도 같다. 작가의 메모에 따른 나레이션은 예외) 나레이션·독백이 두 번 이어지면 이번엔 대사, 인물 대사 12턴(또는 전체 40턴)이면 한도로 멈춘다. 규칙이 턴을 하나로 정하면 묻지 않고 알려 주고 화자·시점만 묻는다.
- 검증: 독백은 시점 인물이 있어야 한다. 허용된 턴이 독백뿐이면 `pov` 선택지에서 전지적을 뺀다. 여러 턴이 허용됐는데 모델이 독백과 전지적을 함께 고르면 오류로 끝내지 않고 독백인 줄 알려 주며 `pov`만 전지적을 뺀 선택지로 한 번 더 묻는다(그래도 어긋나면 502). 도구가 받은 인물은 이 장면의 참여 인물이어야 한다. 그 밖에 어긋난 결정은 고치지 않고 실패(502), 호출 실패는 503이다. 둘 다 장면을 멈춘 채 두고 작가가 이어 간다(첫 턴이면 단계 `failed`).
- 결정은 턴에 기록된다: `kind`·`characterId`·`pov`(내부 기록에는 화자와 마무리 여부까지). 재생성(검사 위반)은 연출을 다시 정하지 않고, 다시 말하기(`redo`)는 그 턴에 기록된 결정을 그대로 쓴다.

## 시점과 독백

| 시점(`pov`) | 나레이터가 아는 것 | 서술 | 검사 |
|---|---|---|---|
| `omniscient` | 기준 회차 N까지 공개된 세계관(2단계 조회, 인물 시점 필터 없음, 미공개 카드·N화 뒤 기억·N화 뒤 원고 제외) | 전지적 3인칭 | 미래 정보 누설 |
| `limited:<인물>` | 그 인물이 N화까지 아는 것(3단계 필터, 인물 입력과 같다) | 그 인물의 3인칭 제한 | 지식 누설 |
| `first:<인물>` | 같다 | 그 인물의 1인칭, 그 인물 말투(SOUL) | 지식 누설 + 말투 |
| 독백(`monologue`) | 시점 인물(`limited`·`first`) | 그 인물의 속마음. 다른 인물에게 보이지 않는다 | 지식 누설 + 말투 |

- 나레이션은 어느 시점이든 `characterId`가 없고 이름이 '나레이션'이다. 독백 턴만 시점 인물의 id·이름을 가진다.
- 계획의 비트는 전지적 서술만 전체를 입력으로 받는다. 독백·3인칭 제한·1인칭 서술은 지금 비트까지만 받는다(아직 오지 않은 뒤의 비트를 인물은 모른다. 인물 입력이 지금 비트만 받는 것과 같은 규칙이고, 모든 비트가 끝났으면 전체를 준다).
- 나레이션 문체는 설정집의 `나레이터…` 카드(제목이 `나레이터`로 시작, 유형 무관, 인물 카드면 IDENTITY+SOUL)가 정한다. 없으면 기본 지침이다. 이 카드는 문체 지침이라 인물로 고를 수 없고 인물의 입력에도 들어가지 않는다(화면의 시작 양식도 같은 규칙, 곧 NFC 정규화·앞뒤 공백 제거 뒤 `나레이터`로 시작하는 카드를 인물 후보에서 뺀다).
- 나레이션 `observed`(모두에게 알린 사실)만 인물의 장면 상태로 간다. 나레이션 본문과 독백은 인물에게 가지 않는다.
- 인물 대사·나레이션의 `prose`·`observed`와 독백의 `prose`는 제공사 strict schema의 pattern(`models.TEXT`, 한글·영숫자 한 글자 이상)으로 비울 수 없다. 모델이 빈칸·공백만 돌려 502가 나던 것을 막는다(공개 세트 나레이션 92회 중 4회 → 수정 뒤 184회 중 0회). 독백의 `observed`는 지시대로 비우므로 제약하지 않는 `Monologue` 형식으로 보낸다. 서비스의 빈 응답 검사(502)는 pattern을 지키지 않는 제공사에 대한 방어로 남는다.
- 검사 모델의 응답 형식은 호출마다 요청한 검사(`checks`)로 좁혀 보낸다(`models.verdict_for`, #992): 제공사 strict schema의 `kind`가 요청한 종류만 담은 enum이고 `checks` 개수(`minItems`·`maxItems`)가 요청한 개수라, 인물 시점 나레이션처럼 `knowledge_leak` 하나만 요청한 호출에 모델이 인물 대사처럼 5종을 돌려줘 `service.verify`가 502(`BAD_VERDICT`)로 장면을 멈추던 것을 막는다. 파싱은 `Verdict` 그대로이고 종류·개수·근거 ref의 최종 검증은 여전히 `service.verify`가 한다(요청 밖 검사를 걸러 쓰지 않고 어긋나면 502이며, 검사 호출은 다시 시도하지 않는다). 검사 지시문(`character_simulation.check`)은 바꾸지 않았다: Langfuse production 버전이 코드 시드를 가려 코드만 바꿔서는 운영에 반영되지 않지만 응답 형식은 코드라 배포 즉시 적용된다.
- 나레이터는 인물이 말하거나 결정하거나 행동하는 내용(현재 비트의 사건)을 지문으로 요약·대신 서술하지 않고(장면 시작은 배경·분위기만, 비트 전환은 바뀐 시간·장소·분위기만), 이미 쓴 문장을 되풀이하지 않는다. 입력 `alreadyWritten`(직전 나레이션 본문 최대 3개)이 그 근거이며 전지적 서술에만 준다(인물 시점은 그 인물이 아는 것만 쓴다).

## 무대(Stage): 턴마다 멈추는 실행 (2026-11-14 사용자 결정)

- 화면: 집필실 중앙의 무대 패널(모달 아님)이 장면을 실시간으로 보여 준다. 나레이션은 지문 블록, 독백은 시점 인물의 속마음 줄, 대사는 인물 말풍선이다. 채팅에는 "시뮬레이션 진행 중 · N턴" 한 줄과 무대 열기 링크만 남는다. 서버→화면은 기존 SSE, 화면→서버는 기존 resume 요청이다(새 WebSocket 없음).
- 턴마다 멈춤: 에이전트가 한 턴을 쓰면 `interrupt({steps, awaitingScene: 'character_simulation'})`로 멈추고 장면은 에이전트 상태에 남는다. 화면은 자동 재생 중이면 `waiting`(awaitingScene)을 받자마자 `resume.scene={action:'next'}`를 보내고 일시정지면 보내지 않는다. 장면이 멈춤(`stopped`)·실패(`failed`)면 별도 오류가 없어도 자동으로 보내지 않고, 작가가 줄을 고치거나 재생을 눌러야 `next`(재시도)를 보낸다. 매 턴이 별도 HTTP 요청이고 각 요청의 SSE가 그 턴의 `step`(누적 결과)을 흘린다.

### 장면 조작 `resume.scene`

| action | 필드 | 동작 | 모델 호출 |
|---|---|---|---|
| `next` | `note?`(≤300자) | 다음 턴 하나를 쓴다. note는 끼어들기 메모로 남아 다음 턴(나레이션)이 장면 안 사실로 옮기고 이후 나레이터의 연출 지시가 된다. 인물에게는 메모 글이 가지 않는다 | 연출 결정 + 도구 1턴(+검사) |
| `edit` | `turn`, `text`(≤2000자) | 그 턴의 글을 작가 글로 바꾼다(`editedByAuthor`, 검사 결과 삭제). 다음 인물이 보는 장면 상태도 이 글이 된다(독백은 계속 숨김) | 없음 |
| `redo` | `turn`, `note?` | 그 턴부터 뒤를 지우고 기록된 연출 결정(같은 인물·시점)으로 그 턴만 다시 쓴다. note는 다시 쓰는 줄에 주는 작가의 지시다. 메모 때문에 쓰인 나레이션을 다시 쓰면 그 메모가 되살아난다 | 도구 1턴(+검사) |
| `stop` | — | 지금까지로 장면을 끝낸다(`completed`, 마무리 나레이션 없음). 이어서 승인 질문이다 | 없음 |

- `approved`: 화면은 장면 조작에 `approved:true`를 함께 보낸다. scene이 있으면 `approved`는 적용하지 않고 조작을 처리한 뒤 다시 멈춘다. 승인·거절은 scene 없는 resume으로만 한다. 장면이 끝나기 전의 승인(scene 없는 `approved:true`)은 422이고, 장면 중의 거절(`approved:false`)은 반영 없이 `cancelled`로 끝낸다. 같은 턴에 먼저 끝난 작업이 있으면 `message`는 '아무 작업도 실행하지 않았다'고 하지 않고 장면만 반영하지 않았다고 알린다(#661).
- 받을 수 없는 조작(장면·승인 대기가 아닐 때의 scene, 없는 `turn`, 장면 전의 승인)은 그래프를 실행하기 전에 422(SSE는 `error` 이벤트)로 막아 상태가 바뀌지 않는다.
- 승인 질문(`awaitingApproval`)에서도 edit·redo·next(끼어들기 포함)는 가능하다. 단계를 다시 진행 중으로 돌려 장면으로 되돌아가며(끝난 장면은 기존 줄을 마무리 나레이션까지 그대로 두고 마지막 비트를 다시 열어 뒤에 붙이기만 한다. 줄을 지우거나 덮어쓰지 않는다), 다시 끝나면 승인 질문이 이어진다.

### 실패·중단

- 검사 반복 위반(`check_failed`)·비트 거부(`beat_rejected`)·한도(`turn_limit`)는 그 턴을 붙이지 않고 쌓은 턴과 메모를 지킨 채 `status: stopped`(호출 실패는 `failed`)와 이유를 남긴다. 턴이 하나 이상 있으면 `waiting`(awaitingScene)으로 계속 멈춰 있고(단계는 `failed`로 이유를 보인다) 작가가 줄을 고치거나 다시 말하게 하거나 `next`로 다시 시도하거나 `stop`으로 지금까지를 끝낼 수 있다. 화면은 이때 자동 재생을 멈춘다. 비트 거부는 거부한 비트의 `rejectedBy`로 거부한 인물을 알리고, 다시 시도(`next`·`redo`)하면 거부 표시가 비트의 진행 상태와 함께 다시 계산되어 풀린다.
- 첫 턴이 실패해 쌓은 턴이 없으면 이어 갈 장면이 없어 단계를 `failed`(부분 결과 `stopped|failed`, 승인 없음)로 끝낸다.
- 호출 한도 안전망(`call_limit`)이 끊으면 에이전트가 끝나므로 이어 갈 수 없다. 쌓은 턴은 그대로 두고 `status: stopped`·`stopReason: call_limit`·단계 `failed`로 끝낸다(승인 없음, 실패를 숨기지 않되 결과는 남긴다).
- 작가가 `stop`한 장면은 `completed`라서 승인 질문이 이어진다. 승인 없이 끝나는 것은 `failed`뿐이다.

### 응답·SSE

- `waiting`: `{steps, awaitingScene: 'character_simulation'}`(승인 대기는 `awaitingApproval`). 최종 응답과 대화 이력 조회(`GET conversations/{threadId}`)의 `reply`에도 `awaitingScene`이 있어 새로고침 뒤 무대를 복원한다. 이때 `steps`는 멈춘 payload의 단계(현재 장면)다.
- 턴이 끝날 때마다 `step`(그때까지의 누적 결과, 단계 `status`는 아직 `not_started`)을 흘린다. 모델을 부르지 않은 조작(edit)은 멈춘 payload의 장면을 `step`으로 알린 뒤 `waiting`을 보낸다. 장면이 끝나면 마무리 턴의 `step`, 노드가 끝난 단계의 `step`, 승인 `waiting`, `done` 순이다.

## 버튼 진입 (2026-11-14 사용자 결정)

시연 진입은 집필실의 **[시뮬레이션] 버튼**이다. 채팅 자유 입력의 Router 분류는 건드리지 않는다. 버튼은 Router의 모델 분류를 거치지 않고 `operation`으로 기능을 직접 지정해, 모호한 문장이 되묻기로 끝나 시연이 끊기는 일을 피한다(가드레일은 기존 operation 경로대로 거친다).

- 시작 양식(무대 패널): **IF**는 전제 한 줄("만약 ~했다면")과 참여 인물(연결 세계관의 인물 카드, 연결한 세계관이 없는 Fork는 이어받은 원작 세계관의 공개 인물 카드, 1~6명)이다. **흐름**은 이 작품의 장면 계획(`story_plan`, `kind=scene`) 중 열린 회차(`episode_number`)가 같은 것들을 순서대로 비트로 쓰고(`제목: 내용`을 200자로 자름, 최대 8개), 참여 인물은 그 계획들의 `characters` 합집합이다(양식에서 고칠 수 있다). 그 회차의 장면 계획이 없으면 안내하고 비트를 직접 입력하게 한다.
- 시작은 채팅 메시지다: `operation: 'character_simulation'`, `request`(요약 문장, 예 "흐름 모드 시뮬레이션: 장면 계획 3개"), `simulation: {mode: 'if'|'flow', premise?: ≤500자, beats?: ≤8개 × ≤200자, characterIds: 1~6개 × ≤100자}`.
- Content `WritingAiRequest.simulation`: `mode`·길이·개수를 검증하고 `operation`이 `character_simulation`인 새 요청에서만 받는다(아니면 422, 권한 확인 전에 거절). 값은 그대로 AI에 넘긴다.
- 근거 회차와 반영 회차(#58): 요청의 `episode`·`episodeVersionId`는 **근거 회차**다. 발행된 판본이어야 하고 Q&A 조회 범위와 세계관의 지식 상한(기준 회차)을 정한다. 작가가 발행 전 초안을 열어 두면 화면은 마지막 발행 회차를 근거로 보낸다. 승인 뒤 결과를 쓸 **반영 회차**는 선택 필드 `targetEpisode`(없으면 `episode`와 같다)이며 작가가 연 회차를 보낸다. Content는 새 요청에서만 `targetEpisode >= episode`이고 그 작품의 활성 회차(발행 전 초안도 가능)인지 확인하고 어긋나면 422다(이어가기에서는 무시한다). 이어가기에서는 요청의 `episode`·`episodeVersionId`도 쓰지 않고 장면 조작·승인 모두 멈춘 턴의 근거 회차·판본을 유지한다([이어가기의 근거](../writing-ai-architecture/02-ai-architecture.md#이어가기의-근거-668), #668). AI에는 `target {workId, episode: 반영 회차, baseEpisode?: 근거 회차, episodeVersionId: 근거 판본}`으로 넘기며 `baseEpisode`는 둘이 다를 때만 온다. AI는 승인 반영과 `approvalEpisode`(승인 질문과 장면 대기(`awaitingScene`) 응답에 같은 값으로 싣는다, #364)에 `target.episode`를, 시뮬레이션이 세계관을 읽는 기준 회차에 `target.baseEpisode ?? target.episode`를 쓴다. 화면은 무대의 승인 문구("N화 초안 끝에")를 반영 회차로 보이고 근거와 다르면 시작 양식에 "근거: M화까지 / 반영: N화 초안"을 보인다. 새로 고친 뒤 승인 대기·장면 대기 장면이 복원되면 집필실은 `approvalEpisode`로 편집기를 그 회차에 맞춘다(주소의 `?ep=n`이 다른 회차를 가리켜도 같다). 입력 대기에도 같은 값을 싣되 입력 카드와 Content의 구간 검증만 쓰고 편집기는 맞추지 않는다(#635). Content 쓰기 도구 승인(`content_action`)에는 싣지 않는다.
- AI `OrchestrationRequest.simulation`: `SimulationPlan`과 같은 한도(전제 500자, 비트 8개×200자, 인물 6명×100자, 모르는 필드 거절)로 검증하고 `operation`이 `character_simulation`인 새 요청에서만 받는다(아니면 422).
  있으면 `ask_character_simulation`이 계획 모델을 부르지 않고 이 값을 계획으로 쓰되, 인물 id가 연결 세계관의 활성 인물 카드인지와 모드별 필수값(IF 전제, 흐름 비트 1개 이상)을 확인한다. 어긋나면 되묻지 않고 단계 `failed`와 이유로 끝낸다.

## Fork 이어받기 (#365)

연결한 세계관이 없는 Fork의 자기 회차도 시뮬레이션을 시작할 수 있다. Fork는 원작 세계관을 기준 회차까지 **읽기 전용으로 이어받는다**(DEC-32·37의 1단계, 최초 수정 시 독립·원본 변경 알림은 범위 밖). 규칙의 정본은 [공개 세계관 계약](public-world-contract.md#fork가-이어받는-원작-세계관-dec-3237-365)이고 시뮬레이션 쪽 요점은 다음과 같다.

| 항목 | 규칙 |
|---|---|
| 읽는 길 | `simulation.service.read_world`가 `world_studio_list`에 이 작품에 연결된 세계관이 없을 때만 MCP `work_inherited_world(id, upto=<근거 회차>)`를 부른다. 연결된 세계관이 있으면 그것이 우선이고 이어받은 세계관은 묻지 않는다. 이어받는 것이 없으면(`worldId: null`) 기존처럼 409 `NO_LINKED_WORLD`다. |
| 카드 집합 | 독자 설정 위키와 같은 카드 집합이다: 원작 세계관 확정 버전의 카드 중 유효 공개 회차(DEC-53)가 상한 이하인 것만이다. 상한은 Fork 기준 회차(요청 근거 회차가 더 작으면 그 회차). 작가 전용 카드·상한 뒤에 공개되는 카드는 문맥·대본·후보 어디에도 들어가지 않는다. |
| 관계 | 그 카드끼리의 상한 회차 시점 관계만이다(`identity`도 상한 시점까지의 것만 온다). 읽을 수 없으면(`relationshipStatus: unavailable`) 관계 없이 진행하지 않고 단계를 `failed`로 끝낸다(503). |
| 인물 문서 | `SOUL.md`·`GOAL.md`·`memory/NN회차.md`는 작가용이라 이어받지 않는다. 이어받은 인물은 `IDENTITY.md`(카드 본문)만으로 시뮬레이션한다. |
| 한 곳의 집합 | 시작 양식의 `characterIds` 검증(`plan_from_form`)·`load_world`의 장면 입력·원고 검수(`review`의 `_world`)가 모두 같은 `read`를 쓴다. 화면의 후보도 같은 Content 계산(`GET /api/v1/works/{id}/inherited-world`)이다. |
| 화면 | 시작 양식은 내 세계관 목록에 이 작품 연결이 없을 때 이어받은 세계관을 읽어 인물 후보를 만들고(`연결된 세계관이 없어요`로 잠기지 않음) "원작 세계관에서 N화까지 공개된 인물을 이어받았어요(읽기 전용)."를 알린다. 이어받은 세계관에 공개 인물 카드가 없으면 그 사유로, 읽지 못하면 연결 없음으로 바꾸지 않고 불러오기 실패와 `다시 불러오기`로 알린다. |

## 「동일 인물」 — DEC-53

**상태: 설계 확정(2026-11-18 사용자 결정, [#485](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/issues/485)), 소스 구현(4단계: AI·화면, 로컬 단위 테스트 통과, 병합·hosted CI 통합 확인 전).** 나중에 밝혀지는 이름·가면(예: '검은 옷의 사내' = '아무개')은 카드를 둘로 나누고 `category: identity` 관계(다른 이름 카드 → 본체 카드, [규칙](worldstudio-independent-schema.md#동일-인물-관계--dec-53))로 잇는다. 시뮬레이션은 이 관계로 두 카드를 **한 사람**으로 다룬다. 관계를 기록하지 않은 두 카드는 두 사람이다(이름·내용이 비슷해도 합치지 않는다).

| 항목 | 규칙 |
|---|---|
| 읽는 시점 | 관계는 기준 회차 시점으로 읽고(DEC-51), identity만 최신 시점으로 한 번 더 읽어 묶는다(작가 범위의 `world_studio_read`를 회차 지정·생략으로 두 번 부른다). 작가가 연 회차가 정체 공개 회차 앞이어도 작가는 진실을 안 채로 장면을 만든다. 둘째 읽기가 실패하거나 읽은 identity가 저장 규칙(인물끼리·사슬 없음)을 어기면 대체 조회·무시 없이 단계를 `failed`로 끝낸다. Fork 이어받기(원작 세계관, 읽기 전용)는 최신 읽기가 없어 상한 시점까지의 identity만 쓴다. 최신 시점 identity는 `read_world`가 응답의 `identity`로 따로 담아 한 사람으로 묶는 데만 쓰고, 나레이터(`_visible`)·recall·관계 문장·검사가 읽는 스냅샷의 관계는 기준 회차 시점 그대로라 기준 회차 뒤에 밝혀지는 정체가 나레이터 입력에 섞이지 않는다 |
| 묶음 | identity 관계로 이어진 카드 = 한 사람(본체 하나 + 가면 여럿). 본체는 관계의 대상 카드다 |
| 참여 후보 | 한 사람은 카드 하나로만 고른다. 가면 카드든 본체 카드든 작가가 고른 카드의 이름으로 연기하며, 같은 묶음의 두 카드를 함께 고를 수 없다(시작 양식이 막고(내 세계관과 Fork가 이어받은 세계관 모두) 서버 `characterIds` 검증도 422로 거절한다: `plan_from_form`·`check_plan`, 모델이 고른 계획 `plan`도 같다) |
| 연기하는 사람의 입력 | 본체 카드의 `IDENTITY.md`·`SOUL.md`·`GOAL.md`와 기준 회차 이하 회차 기억을 쓴다. 작가가 가면 카드를 골랐으면 본체 `IDENTITY.md` 다음에 가면 카드의 `IDENTITY.md`(그 이름으로 행세할 때의 모습)를 더하고, 본체 카드를 골랐으면 본체 문서만 쓴다(2026-11-18 사용자 결정). 가면 카드의 SOUL·GOAL·회차 기억은 읽지 않는다. 자기 관계는 묶음의 모든 카드가 끝점인 기준 회차 시점 관계를 합친 것이다(묶음 안 두 카드 사이의 identity 관계 자체는 관계 문서로 넣지 않는다) |
| 이름 | 작가가 고른 카드의 제목을 화자 이름·`present`·검사의 `others`·장면 줄에 쓴다 |
| 오류 | 같은 묶음의 두 카드를 고르면 422다. 읽은 identity가 저장 규칙(인물끼리·방향 있음·가면 하나에 본체 하나·사슬·순환 없음)을 어기면 무시·대체 없이 409로 단계 `failed`다. 저장 검사가 최신 시점만 보므로([규칙](worldstudio-independent-schema.md#동일-인물-관계--dec-53)) 중간 회차에만 남은 사슬은 그 회차로 읽는 Fork(원작 읽기 전용)에서 409가 되고 원작 소유자가 관계를 고쳐야 풀린다(한계, 숨기거나 대신 읽지 않는다) |
| 다른 인물 | 묶음을 합쳐 받지 않는다. 다른 인물은 자기 관계·기억·공개 규칙이 허용한 카드(보통 가면 카드)만 알고, 정체를 아는 인물은 자기 회차 기억 문서(`memory/NN회차.md`)에 적어 안다. 본체가 작가 전용(공개 회차 없음)이면 인물 지식에 시점 제한이 없어 다른 인물이 본체를 알 수 있으므로 화면이 경고한다 |

## 필수 인물 문서와 시작 검증 — #357·#624

**상태: 사용자 결정(2026-11-19 빈 문서 인물은 선택을 막는다 #357 · 2026-11-20 목표 문서는 선택 #624), 소스 구현·로컬 단위 테스트 통과, 병합·hosted CI 통합 확인 전.** 인물 문서(DEC-47) 가운데 시뮬레이션에 꼭 필요한 것은 `IDENTITY.md`(카드 본문)·`SOUL.md`다. 빈 문서를 사실로 채우지 않고, 확인 뒤 진행이 아니라 **선택 자체를 막는다**([UC-09 E3](../usecase-spec/UC-09.md)).

| 항목 | 규칙 |
|---|---|
| 필수·선택 | `IDENTITY.md`·`SOUL.md`는 필수, `GOAL.md`는 선택이다(공백뿐이면 빈 문서). 회차 기억(`memory/NN회차.md`)은 원래 선택이다. |
| 판정 | 화면 `domain/entities/characterDocs.ts`의 `missingCharacterDocs`와 AI `simulation/service.py`의 `_filled`가 같은 규칙이다. 「동일 인물」 다른 이름 카드는 본체와 합친 카드(`_characters`)로 판정한다: 본문(IDENTITY)은 그 카드 자신의 것이고 SOUL은 본체의 것이다. 이어받은 원작 세계관(Fork)은 `SOUL.md`·`GOAL.md`를 이어받지 않으므로([Fork 이어받기](#fork-이어받기-365)) `IDENTITY.md`만 본다. |
| 화면 | 시작 양식의 인물 목록에서 빈 문서가 있는 인물은 체크가 잠기고 이름 옆에 `비어 있는 문서: SOUL.md · 세계관 관리 화면에서 채워 주세요`를 보인다. 흐름 모드가 비트 문장의 이름으로 미리 채우는 참여 인물에도 같은 규칙이라 잠긴 인물은 미리 고르지 않는다. |
| 서버 | 화면 잠금만으로 대신하지 않고 거절한다: 버튼 진입 `plan_from_form`은 422(`인물 문서가 비어 있어요: 카엘(SOUL.md). 세계관 관리 화면에서 채워 주세요.`), 채팅 계획 경로의 모델이 고른 `plan`과 매 턴 시작 확인 `check_plan`도 같은 422다. `check_plan`은 요청마다 세계관을 새로 읽으므로 장면 중에 작가가 문서를 비우면 다음 시도가 `failed`로 멈춘다(빈 문서로 연기하지 않는다). |
| 원고 전처리 인물(#839) | 원고 전처리([계약](manuscript-preprocessing-contract.md#추출정체-정리-정책-2026-11-20-사용자-확정) 정책 6)가 만든 인물 카드는 정체(identity) 진술이 없으면 `IDENTITY.md`가 비어 있다(이름으로 채우지 않는다). 이 검사가 그 인물의 선택을 막고 작가가 세계관 관리 화면에서 채운다. `SOUL.md`는 첫 등장 회차뿐 아니라 뒤 회차의 soul 진술까지 앞 회차부터 쌓인다(같은 줄은 한 번, 3,000자까지). |
| 목표(GOAL) | 있으면 지금처럼 인물 문맥(`known`)에 `목표(GOAL)`로 들어간다. 비어 있으면 문맥에 그 항목이 없고(`_docs`가 빈 문서를 뺀다) 인물은 성격·기억·장면 상황으로 연기하며 목표를 지어내지 않는다. 설정집의 '정리 필요'·'보완 필요'에도 이유로 들어가지 않는다. |

## 평가

| 축 | 데이터셋 | 숫자 |
|---|---|---|
| 0→1 | NarrativeQA 일부(영어, Apache 2.0, 저작권 만료작) | 근거 Recall@5·P@5 |
| 1→2 | MuSiQue 일부(영어, 다단계) | 정확도, HippoRAG 공개 수치와 비교 |
| 2→3 | TimeChara 검증 600건(영어, 데이터 CC BY-NC 4.0·코드 MIT, 비상업 연구 한정, HF 약관 동의 필요) | 누설률·시공간 일관성(0/1)·성격 일관성(1~7), 리더보드·`rag-cutoff`와 비교 |
| 한국어 적용성 | 저장소 샘플 작품 자체 세트 50~100건 | 같은 지표의 단계별 추세 |
| 흐름 모드 A/B | 같은 비트를 A 메인 단독 / B 흐름 모드로 작성 | 오류 1~3 건수 |

- 위치: `backend/ai-service/eval/novelbrain/`(스크립트·지표). 결과 수치·그래프 설명은 `docs/evaluation/novelbrain.md`.
- 알고리즘(PPR·RRF·필터)은 언어와 무관해 본평가는 영어 원본으로 하고, 언어를 타는 BM25 토큰화·임베딩만 한국어 세트로 확인한다.
- 원문·번역·색인·모델 응답 원본은 저장소에 커밋하지 않는다(`eval/novelbrain/.data/`, git 무시). 저장소에는 스크립트와 집계 수치만 둔다. 실모델 호출 규모는 데이터셋마다 100~200건이다.
- 그래프가 없는 영어 데이터셋은 원문에서 모델로 인물·관계를 뽑아 평가용 그래프를 만든다(HippoRAG 방식).

## PR 스택 (draft)

| 순서 | 브랜치 | base | 내용 |
|---|---|---|---|
| 1 | `docs/58-character-simulation-contract` | `develop` | 이 계약 |
| 2 | `feat/58-novelbrain` | 1 | `app/novelbrain/` |
| 3 | `feat/58-character-simulation` | 2 | `app/simulation/` + 오케스트레이션 연결 |
| 4 | `feat/58-simulation-chat-ui` | 3 | 집필실 시뮬레이션 무대(Stage)·승인 저장 |
| 5 | `feat/58-novelbrain-evaluation` | 2 | 평가 스크립트·결과 문서 |

## ponytail 한계

- BM25는 MCP에서 읽은 활성 카드·인물 문서를 메모리에서 계산하며 별도 카드 1,000개 제한은 없다. 세계관 활성 카드 총량은 10,000개지만 이 규모의 MCP 전송·검색 부하는 아직 검증하지 않았다. 원고 BM25는 Elasticsearch 질의 추가가 필요해 후속이다.
- PPR은 한 세계관의 관계만으로 계산한다(작품 사이 연결 없음).
- 오류 4~6, 대안 후보 비교, 독자 검증(F-SIM-11), 크레딧·비용 동의, 인물 상태 정본 채택(UC-06)은 범위 밖이다.
- 비트는 별도 기획 에이전트 없이 메인 에이전트가 채팅에서 최소 형태로 만든다(버튼 진입은 장면 계획 또는 작가가 적은 값을 쓴다).
- 연출 결정은 Decisions가 확률을 주지 않아 선택값만 쓴다(신뢰도 기준 없음). 장면은 에이전트 상태(대화 체크포인트)에만 있어 보관 기간 정리가 없다.
- 원고 발췌 검색은 요청(턴)마다 같은 검색어로 한 번씩 한다. 인물 시점 나레이션·독백의 조회는 그 인물의 대사 입력과 같은 규칙이다.
- 검사는 `prose`만 본다. 다른 인물에게 가는 `observed`(공개 요약)는 같은 호출에서 `prose`와 함께 만들어지고 쓰는 모델은 금지 목록을 받지 않아 따로 검사하지 않는다. 작가가 `edit`한 글은 작가 글이 정본이라 통째로 공개 기록이 된다(속마음을 섞어 고치면 다음 인물이 보게 된다).
- **모델 호출은 `ChatOpenAI`(Responses API)다**(2026-11-22 사용자 지시, 요청·응답 계약은 그대로): `agent._parse`가 호출마다 `ChatOpenAI(use_responses_api=True, store=False, max_retries=0, max_tokens, timeout, reasoning={'effort': …})`를 만들고 `with_structured_output(<응답 형식>, method='json_schema', strict=True, include_raw=True)`로 한 번 부른다(업무 Agent의 `app/agent_runtime.py`와 같은 방식이고 공통화는 하지 않았다). 지시문(Langfuse 프롬프트 `character_simulation.<호출>`)은 Responses 입력의 system 메시지, 입력 JSON은 user 메시지다(이전에는 `instructions` 필드·문자열 input이었고 프롬프트는 같다). 스키마 위반·잘린 JSON·`status != completed`·파싱 결과 없음은 502, 제공사 오류는 503(고정 문구, 제공사 메시지는 담지 않는다), 자동 재시도·fallback은 없고, 사용량은 응답의 `usage_metadata`로 generation과 `MODEL_EVENT`에 같은 값을 남긴다.
- **act만 다른 OpenAI 호환 제공사로 보낼 수 있다**(2026-11-22 사용자 지시, 평가·시험용): 환경 변수 `SIMULATION_ACT_BASE_URL`(예 Hemmingway `https://hemmingway.io/v1`, OpenRouter)이 있으면 act 호출만 그 제공사로 간다. 제공사에는 Responses API가 없어 `use_responses_api=False`(Chat Completions)로 보내고 추론 강도는 `reasoning_effort`로 보내며 `store`는 보내지 않는다. 이 분기 하나뿐이다(제공사별 클래스·registry 없음). 키는 `SIMULATION_ACT_API_KEY`가 있어야 하고 없으면 모델을 부르기 전에 503 설정 오류다(`OPENAI_API_KEY`를 외부 제공사로 보내지 않고, base URL이 없으면 이 키는 쓰지 않아 제공사 키가 OpenAI로 가지 않는다). 모델은 `SIMULATION_ACT_MODEL`이고 비면 base URL이 있을 때 `OPENAI_MODEL`, 없을 때 `gpt-6.1-terra`(아래 항목)다. base URL 없이 모델만 정하면 act만 그 OpenAI 모델(Responses API)을 쓴다. 계획·나레이션·검사는 OpenAI 그대로다. `SIMULATION_ACT_THINKING=off`(base URL이 있을 때만 읽고 그 밖의 값은 모델 호출 전 503)면 제공사의 생각을 끈다(`enable_thinking=false`, `extra_body`): 생각 토큰은 출력 토큰·지연·비용에 섞인다. 응답 계약은 같다: 길이 초과(`finish_reason: length`, SDK가 `LengthFinishReasonError`로 올린다)·콘텐츠 필터·깨진·코드 블록에 싼 JSON·스키마 위반·거절·빈 응답은 502, 제공사 오류는 503, 자동 재시도·OpenAI로의 fallback은 없다(고쳐 읽지 않는다). 길이 초과로 잘린 호출도 토큰은 썼으므로 사용량(응답의 `usage`)은 502여도 `MODEL_EVENT`와 generation에 남는다. **Hemmingway `hemmingway-1`은 ① 20문항 시험에서 luna act(P1)보다 말투·의도가 낮고(sol 채점, A/B 1승 19패) 2배 느리고 약 3.6배 비싸 탈락했고 서비스는 OpenAI를 유지한다**([원문 평가 §15](../evaluation/simulation-original.md#15-hemmingway-act-시험-20문항-맛보기에서-탈락-2026-11-22)). 이 변수들은 기본값이 OpenAI라 그대로 둔다. 값은 호출 때 읽고 compose는 AI 컨테이너에 넘기지 않는다(채택하면 연결). `.env.example`·[AI README](../../backend/ai-service/README.md)에 있다.
- **인물 대사(act)의 기본 모델은 `gpt-6.1-terra`다**(2026-11-23 사용자 결정, 근거 [원문 평가 §14](../evaluation/simulation-original.md)·[§16](../evaluation/simulation-original.md#16-인물-대사act-기본-모델을-gpt-61-terra로-2026-11-23-사용자-결정)): `agent.ACT_MODEL` 상수 하나이고 `SIMULATION_ACT_MODEL`로 덮어쓴다(luna로 되돌리기: `gpt-6-luna`). 나레이션·검사·계획은 `OPENAI_MODEL`(luna), 연출은 Decisions, 추론 강도는 `low` 그대로다. sol 채점 ① 말투 +0.21·의도 +0.30·A/B 66.2%(p<0.001)이고 호출당 비용은 약 5배다. 해리 포터 장면 2개(9턴) 확인은 완료 2/2·턴 p50 4.9초·p95 7.1초·턴당 0.0076달러(luna base 0.0055달러)다. 지시문 P1·N3는 Langfuse 새 버전이라 이번에는 바꾸지 않았고 운영 화면에서 등록·승격해야 한다([v3 보고서 6장](../evaluation/simulation-v3.md#6-운영-화면에서-p1n3-반영하는-절차)). v1 → v2 → v3 요약은 [v3 보고서](../evaluation/simulation-v3.md)다.
- **추론 강도 기본값은 `low`다**(시뮬레이션 v2, #642): 계획·인물 턴·나레이션·검사 네 호출 모두 `reasoning.effort`를 보낸다. 값은 `SIMULATION_REASONING_EFFORT`(`none|minimal|low|medium|high`, 그 밖은 모델 호출 전 503)이고 비어 있으면 `low`다. 해리 포터 세계관 평가에서 시공간 정확도 0.45 대 0.45(15:15, p=1.0), 장면 p50 10.8→7.9초였다([v2 보고서](../evaluation/simulation-v2.md)). 강제 연출 생략·나레이션 검사 생략·세계관 캐시 스위치는 품질 미측정이라 기본값이 꺼짐이다.
- **검사의 금지 목록은 줄여서 준다**(#646, [원문 기반 평가](../evaluation/simulation-original.md#8-후보-입력-구성과-채택-규칙)의 V2): `service.check_payload`가 `forbidden`을 검사할 문단과 직전 장면 6줄과 두 글자 조각이 많이 겹치는 `service.FORBIDDEN_LIMIT`(20)개만 모델에 보낸다(원래 순서 유지, 20개 이하면 그대로). **대사 검사**는 해리 포터 원문 기반 평가 300문항의 같은 문항 짝 비교에서 검사 입력이 1회당 약 4.8만 → 1.1만 토큰으로 77% 줄고 판정 정확도는 통계적으로 같았다. **독백·나레이션 검사**도 2026-11-25부터 같은 상한이지만 **평가 전이다**: 전지적 나레이션 검사는 미공개 카드·기억 전체가 금지 목록이라 해리 포터 세계관에서 입력이 평균 약 30만 토큰이었고([성적표 §8.7](../evaluation/simulation.md#87-측정-결과2026-11-20-원문-기반-세계관)) 이를 줄이는 것이 목적이다. 재측정 계획은 [성적표 §8.8](../evaluation/simulation.md#88-646-장면-관련분만-싣기-측정-계획)이다. 줄인 범위 밖의 누설은 이 검사가 놓친다: 서버 규칙 검사 `_problem`은 인칭·문체와 되풀이만 보고 누설은 판정하지 않으며(단위 테스트가 이 한계를 고정한다), 검사 모델은 입력에 없는 항목을 근거로 들 수 없다(`service.verify`가 502로 막는다).
- **인물 입력의 관계 줄은 장면 관련분만 싣는다**(#646): `service.character_view`가 그 인물(「동일 인물」이면 이어진 카드 모두)이 끝점인 관계 줄을 `service.RELATION_LIMIT`(48)개까지만 `known`에 싣는다(`_scene_relations`). **같은 장면에 나오는 다른 인물(참여 인물은 최대 6명)과 이어진 관계는 상한과 무관하게 모두 싣고**(호칭 검사의 `others[].relations`가 이 관계를 가리킨다) 나머지는 장면의 전제·지금 비트·직전 장면 6줄을 검색어로 한 BM25(`novelbrain.bm25_rank`, 새 검색 도구 없음) 점수가 높은 순으로 상한까지 채운다. 점수가 없는 관계는 채우지 않고 원래 순서를 지키며, 관계 줄이 상한 이하면 지금과 같다. 줄인 관계도 `recall`이 같은 장면으로 찾은 것은 조회 항목으로 다시 들어온다. 48은 원문 기반 평가 V5의 값이다(말투·의도가 유의하게 떨어지지 않았다. 24개인 V3는 입력이 바뀐 문항에서 말투 −0.11, p=0.048). 그 평가는 인물당 관계 150개 상한 세계관이라 절감이 −9%뿐이었다. **상한 없는 세계관(관계 약 1만 개, 인물 입력의 87%가 관계 줄)에서의 품질·입력 재측정은 아직이다**(잠정값, [성적표 §8.8](../evaluation/simulation.md#88-646-장면-관련분만-싣기-측정-계획)).
- 호출 한도(`LOOP_LIMIT`=80)는 장면 한 건의 모델 노드 실행 합계다. 다시 말하기(`redo`)도 한 번씩 센다. 작가가 쓴 메모(`next`+`note`)와 흐름 모드의 비트 전환은 인물 대사 12턴 한도보다 먼저 나레이션을 쓰게 하지만 전체 40턴 안전 한도는 넘지 못한다(그때는 메모를 반영하거나 비트를 넘기지 못하고 `turn_limit`로 멈추며, 마무리 나레이션만 한도에서도 쓴다).
- 행동 묘사 문체 검사는 한국어 어미 휴리스틱이라(3인칭 문장 첫머리의 저는·나는·제가·내가, 문장 끝의 합쇼체 -ㅂ니다·하오체 -소) 드문 거짓 양성이 있다. 그 턴은 재생성되고 계속 어기면 말투 섞임으로 멈춘다. 나레이션 반복은 결정적 검사 없이 지침과 `alreadyWritten`에 맡긴다. 호칭 판정은 모델이 `others`·SOUL·관계로 하므로 세계관 데이터에 호칭 근거(SOUL 호칭 절·관계 설명)가 있어야 정확하다.
- 같은 말 반복 검사도 글자열 유사도(`difflib`)라 말만 바꿔 같은 내용을 되풀이하는 것은 못 잡고, 비슷한 대사를 일부러 되풀이하는 장면(복창 등)은 재생성될 수 있다. 기준(`service.REPEAT_RATIO`·`REPEAT_MIN`)은 한 줄씩이다.
- 대사 따옴표 통일 목표는 `service.DIALOGUE_QUOTES` 한 줄이다(현재 직선 큰따옴표, 처음엔 “ ”였다가 원고에 맞춰 바꿨다). 문체 검사는 둥근·직선 큰따옴표를 모두 대사로 본다.
- 관계에는 인물별 지식 출처(`knownBy`)가 없어 카드와 달리 끝점 조건으로만 인물 필터를 건다. 그래서 A가 B를 몰래 좋아한다는 비밀 관계도 끝점인 B의 문맥에 들어갈 수 있고, 시뮬레이션에서 B가 모르는 사실이 드러날 수 있다. 정본에 관계별 `knownBy`가 생기면 필터를 확장한다.
- 거부 사유(`beat_rejected`)·검사 설명(`detail`)은 모델이 쓴 문장을 200자로 잘라 작가에게 보인다(작가가 흐름을 고치려면 이유를 알아야 한다). 검사 설명은 재생성 안내에는 쓰지 않는다.
- 원고 전처리가 쌓은 `SOUL.md`(#839)는 회차 차원이 없어(`episodes` 기억과 달리) 시뮬레이션 기준 회차보다 뒤에 드러난 성격·말투가 섞일 수 있다. ponytail: 회차별 SOUL은 `episodes`처럼 회차 키로 두는 별도 설계가 필요하다(2026-11-24 사용자 결정, 누설 방지는 IDENTITY·GOAL이 첫 등장 회차만 싣는 것으로 지킨다).
- 「동일 인물」은 identity 관계 기록만 근거로 하고, 묶음 안 카드의 자기 관계는 합치기만 한다(같은 상대와의 관계가 겹쳐도 정리하지 않는다). 작가가 가면 카드를 골라 연기하면 본체 `IDENTITY.md`에 가면 카드의 `IDENTITY.md`(그 이름으로 행세할 때의 모습)를 더해 연기하는 사람의 입력에 넣는다. 본체 카드를 고르면 본체 문서만 쓴다(2026-11-18 사용자 결정). recall은 고른 카드 기준이라 다른 쪽 카드에만 이어진 사건·물건 카드의 본문은 Gap으로 남는다(그 카드와 이어진 관계 문장은 합쳐 넣는다).
