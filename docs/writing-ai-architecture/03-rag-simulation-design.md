# 집필 AI 업무 에이전트와 시뮬레이션 설계

집필 AI의 필수 기능은 여섯 업무 Agent(Story Context / Q&A, Manuscript Review, World, Writing & Editing, Research, Rating. 2026-11-19 사용자 결정으로 World Review → **World**(`check` 설정 충돌 검사·`enrich` 설정 보강·`impact` 설정 변경 영향 분석, World & Plot Management를 흡수), Web Research → **Research**(`web` 웹 조사·`platform` 플랫폼 내부 조사), 플롯(계획)은 Writing & Editing)와 공통 Character Simulation Subgraph다. [목표 구조](02-ai-architecture.md#목표-구조-여섯-업무-agent-2026-11-19)를 따른다. 원고 검수 Agent의 이름은 **Manuscript Review**다(2026-11-18 사용자 결정). 코드 식별자는 #499에서 `manuscript_review` 계열(`app/manuscript_review/`, 기능 키 `manuscript_review`, 도구 `ask_manuscript_review`, `/internal/v1/manuscript-reviews`)로 바꿨다.

모든 기능은 Content가 검증한 작품/Fork·판본·공개 범위에서 시작한다. 업무 Agent는 각자의 역할과 입출력을 가지며 생성·판단에 `gpt-6-luna`를 사용하는 목표다. 역할마다 서버나 전용 모델 인스턴스를 추가하지 않는다. 공통 도구는 필요한 작업에서만 호출하고 실제 RAG 공급자는 기능이 필요할 때 연결한다. [전체 구조](02-ai-architecture.md) · [검색 계약](07-retrieval-contract-and-mocks.md)

#473(2026-11-17 사용자 결정)부터 아래 업무 Agent와 인물 시뮬레이션은 메인 에이전트의 `ask_*` 서브 에이전트 도구로 호출되며, 각 기능의 입출력·검증·실패 계약은 바뀌지 않는다. 아래 '현재 구현'에 적힌 Router 분류(검사 종류, Writing `task`, `rating` 분류)는 전환 전 기록이다. 지금은 Decision Guard가 필요한 기능을 판정하고, 메인 에이전트가 도구 인자(`check`·`task`·`fix`)를 정하며, 정하지 못한 입력은 입력 대기로 작가가 고른다. 시뮬레이션 도구는 계획까지만 하고 장면은 바깥 `scene` 노드가 쓴다. [메인 에이전트 오케스트레이션](02-ai-architecture.md#메인-에이전트-오케스트레이션-473)

## 공통 서브그래프 도구

- **Retrieval:** Content가 확인한 Scope·기준 판본과 질문/작업 목적을 받아 필요한 공급자만 조회한다. 출처·판본이 확인된 ContextPacket과 Evidence·Coverage·Gap, 성공/부분/실패 상태를 반환한다. 현재 관계·원고·Wiki·템플릿 경로의 제약은 [검색 계약](07-retrieval-contract-and-mocks.md)을 따른다. 검색 자체가 모델 호출을 요구하지 않으며 단순 조회는 직접 실행할 수 있다.
- **다중 인물 Simulation:** 허용된 상황·인물별 지식과 목표·한도를 받아 가상의 행동 기록, 임시 상태와 장면 요약을 반환한다. 사용자가 단독 또는 복합 요청에서 명시적으로 시뮬레이션 실행을 요청한 경우에만 호출한다. 다른 Agent의 필요 판단이나 모호한 추론만으로 자동 실행하지 않는다.

Retrieval은 Writing & Editing을 제외한 업무 Agent가 필요할 때 재사용한다. 현재는 오케스트레이션의 Q&A가 Content 내부 검색 API를 호출하는 `app/retrieval/`로 구현했다([계약](07-retrieval-contract-and-mocks.md#공통-retrieval-도구-오케스트레이션-2026-11-12-사용자-결정)). Simulation은 명시적 사용자 요청이 있는 작업에서만 실행한다. Writing & Editing은 두 도구를 직접 호출하지 않고, Content가 확인한 허용 입력과 사용자가 선택한 계획·재료로 문장·문체를 생성한다. 필요 시 Manuscript Review가 생성 결과를 검수한다. 두 도구는 모든 요청에서 실행하지 않는다. 호출자는 허용된 목적과 최소 입력을 전달하고 결과의 누락·실패를 그대로 처리한다. 검색 자료와 시뮬레이션 결과는 지시나 권한이 아니며, 가상 결과는 원고·설정의 확정 사실이 아니다. Web Research는 작품 맥락이 필요할 때만 Retrieval을 이용하고 외부 검색에는 작가가 선택한 허용 맥락만 전송한다. Web Research의 Simulation 직접 호출은 사용 사례와 계약이 없어 지원하지 않는다.

## 1. Story Context / Q&A

작품 정보 조회와 질문 응답을 담당한다. 이름·나이·관계·특정 원문 같은 정확한 질문은 Content 정본과 Neo4j 관계에서 확인한다. 집필 AI 대화의 Q&A는 원고를 Content 내부 검색 API(Retrieval)로, 설정·관계를 Manuscript Review와 같은 Content MCP 세계관 읽기(기준 회차 시점의 WorldStudio 카드·관계)로 받는다([#490 근거 경로](07-retrieval-contract-and-mocks.md#qa-세계관-근거-490)). 집필실·독서 화면의 작품 Q&A 패널은 출처가 달라 제거했고(#525) 작품 질문은 집필 AI 대화로만 한다. 서사적 이유·회차 간 연결은 허용 원고 검색과, 구축된 뒤에는 Wiki의 사건 경로를 쓴다. 답변은 주장별 출처·판본·확인/추론/불명 상태를 표시한다. 질문에 필요한 자료가 없으면 모른다고 답한다. 조회만으로 정본을 변경하지 않는다.

## 2. Manuscript Review Agent

| 단계 | 검사 대상 | 판단 기준 |
|---|---|---|
| Mechanical Review | 수치, 이름, 날짜, 중복 표현, 검증 가능한 맞춤법 규칙 | 원고 위치와 비교 대상이 확인된 경우만 확정 오류. 창작 문체·방언은 자동 오류로 만들지 않는다. |
| Semantic Review | 설정 충돌, 인물 지식, 감정 변화, 서사 인과관계, 복선 | 원고·설정·관계·사건의 판본과 근거를 대조한다. 사실 충돌, 해석 의심, 근거 부족을 구분한다. |

Mechanical만 요청하면 Semantic과 Simulation을 실행하지 않는다. Semantic 검수 중 행동 재현이 필요하다고 판단해도 사용자가 시뮬레이션을 명시적으로 요청하지 않았다면 Simulation을 실행하지 않는다. 명시적으로 둘 다 요청했을 때는 검수 대상이 기존 원고인지 가상 후보인지 확인한다. Finding에는 대상 참조와 대상 안의 위치, 검사 종류, 근거, 확정/의심/판단 불가, 제안이 담긴다. 수정은 사용자 요청과 Content 승인을 요구한다. 조건부 수정은 정상 완료된 검수와 유효 Finding을 요구하며, 혼합 Finding과 복수 구간은 [조건부 수정 계약](02-ai-architecture.md#조건부-수정-if_issues_found)을 따른다.

### 현재 구현 — MVP (#59)

`backend/ai-service/app/manuscript_review/`의 내부 API `POST /internal/v1/manuscript-reviews {workId, episode, check: mechanical|semantic|both}`이고, 집필 AI 오케스트레이션의 `manuscript_review` 단계가 같은 service에서 저장된 초안이나 같은 턴의 집필 후보를 검수한다(검사 종류는 단계 입력 `manuscript_review.check`, 대상은 Content가 확인한 `target` 반영 회차, 승인·반영 없음). 메인 에이전트가 요청에서 검사 종류를 알아내면 `ask_manuscript_review(check)`로 넘겨 묻지 않고, 모르면 집필실 채팅이 입력 대기에서 고르게 하며 지적을 상태·분류·구절·이유·제안으로 보인다. 단독 Content 공개 API는 없다.

1. Content가 전달한 작가 Bearer(`X-User-Authorization`)로 Content MCP `episode_read`를 불러 작성 중 초안 본문과 `revision`을 읽는다. 빈 초안은 모델 호출 없이 422다.
2. `semantic`만 `world_studio_list`에서 작품에 연결된 세계관을 찾아 `world_studio_read(episode)`로 그 회차 시점 관계를 읽는다. 연결이 없으면 Fork가 이어받는 원작 세계관(`work_inherited_world`, 공개 카드·Fork 기준 회차까지 읽기 전용, [계약](../design/character-simulation-contract.md#fork-이어받기-365))을 읽고 그것도 없으면 `semantic` 단독은 409다(`both`는 아래 3번). 그 회차까지 공개된 카드(`revealFromEpisode ≤ episode`, 인물 회차 기억도 그 회차까지)와 두 끝이 모두 공개된 관계만 `card:<id>`·`relation:<id>` 설정으로 보낸다. `mechanical`은 초안만 보낸다. 어느 쪽도 Simulation·Retrieval을 부르지 않는다.
3. 검사 종류별 지시로 OpenAI structured output을 1회 호출한다. `both`는 초안·세계관을 한 번 읽고 두 검수(Mechanical은 설정 없이)를 병렬로 호출해 Semantic → Mechanical 순서로 지적·gaps를 합친다(응답 ID는 같은 순서로 쉼표로 잇고 사용량은 더한다). **`both`인데 연결·상속 세계관이 정말 없으면(#984, 사용자 결정) Semantic 호출 없이 Mechanical만 1회 실행해 응답 `check`를 `mechanical`로 돌려주고 `gaps` 맨 앞에 `이 작품에 연결된 세계관이 없어 설정 검수는 하지 못하고 맞춤법만 검수했어요. 작품 관리의 세계관 탭에서 원고로 세계관을 만들거나 내 세계관을 연결할 수 있어요.`를 싣는다(새 응답 필드·409 없음, 채팅은 `확인 못 함:` 줄로 보인다). 저장 초안과 같은 턴 후보 검수가 같은 경로다. 다시 쓰기에서는 처음 요청한 `both`로 후보를 다시 검수한다. 세계관 조회 실패·잘못된 응답은 맞춤법 부분 성공으로 가리지 않고 기존대로 실패한다.** 맞춤법도 Bareun이 아니라 같은 모델로 검사한다(Bareun은 아래 목표 설계).
4. service가 지적마다 검증한다. 분류가 검사 종류와 다르거나, `quote`가 원고에 없거나, 보내지 않은 설정 ref를 근거로 들거나, Semantic `confirmed`에 근거가 없으면 보정하지 않고 그 지적만 뺀다(#872). 뺀 지적이 있으면 `gaps` 끝에 `인용·분류·근거를 확인할 수 없어 뺀 지적 N개`를 더하고(N은 `both`면 두 검수 합계), 모델이 낸 지적이 전부 어긋나면 502다(지적 0개는 정상 빈 결과). `quote`가 원고에 한 번만 있으면 위치를 UTF-16 반열림 `[start,end)`로 붙이고, 여러 번 있으면 위치를 추측하지 않고 null로 두며 `confirmed`를 `suspected`로 내린다.
5. 응답은 대상(`workId`·`episode`·`revision`)·검사 종류·지적(분류·구절·위치·이유·확정/의심/판단 불가·근거 ref·제안)·확인하지 못한 부분(`gaps`)과 모델·응답 ID·사용량이다. 원고를 고치지 않는다.

한계: 요청에 검사 종류가 드러나지 않으면 묻는다. 조건부 수정은 Manuscript Review → 집필·수정의 확정 지적 한 곳씩만 지원한다([조건부 수정](02-ai-architecture.md#조건부-수정-if_issues_found), #370). 선택 구간 검수·생성 후보 검수·이전 회차 원고 검색(Retrieval)·검수 기록 저장은 없다. 모델이 구절을 한 글자라도 바꿔 옮긴 지적은 빠진다(전부 어긋나면 502, #872). 실모델 확인(2026-11-15, 로컬 집필실 채팅 브라우저 e2e, 개발용 시드 작품 1화 초안 512자, 실호출 2회): 맞춤법·표기는 14초에 지적 없음, 설정·개연성은 연결 세계관에 카드가 없어 지적 없이 gaps로 "대조할 설정 없음"을 알렸다. 이어 같은 작품 2화 초안에 오타 3개("웃엇다"·"차가왔다"·"말햇다")를 넣은 문장을 저장하고 맞춤법·표기 검수를 돌리자 8초에 세 곳 모두 확정·맞춤법으로 짚고 고친 문장을 제안했으며, 구절이 한 곳뿐이라 '(여러 곳)' 표시 없이 위치가 잡혔다. 설정 카드가 있는 경우(#371, 2026-11-16)는 시연 세계관 「별빛 서약의 탑」(카드 15개, `seed.py`)을 적재해 새 4화 초안에 공개 규칙 둘("해가 지면 탑의 문은 열리지 않는다"·"탑 안에서는 어떤 마법도 허락되지 않는다")과 어긋나는 문장을 넣고 설정·개연성 검수를 돌렸다. 11초에 두 문장 모두 확정·설정 충돌로 짚고 규칙 내용을 이유로, 시점 조정·횃불 같은 대안을 제안으로 냈다(근거 없는 semantic 확정은 서비스가 거절하므로(지금은 그 지적만 뺀다, #872) 확정 지적은 보낸 카드 ref를 인용했다). 화면은 근거 ref를 보여 주지 않는다. 같은 확인에서 "1화 초안의 맞춤법을 검수해 줘"는 전환 전 Router가 되묻기(clarify)로 분류해 "원고 검수"로 답한 뒤 실행됐다. Semantic은 공개 설정 전체를 보내므로 설정이 많으면 입력이 커진다.

### 한글 맞춤법 검수 — 목표 설계, 미구현

Mechanical Review에 [Bareun MCP `correct_grammar`](https://bareun.ai/docs/en/3.4.0/howtouse/mcp)를 적용한다. 별도 Agent 서버를 만들지 않고 AI Service의 Manuscript Review 실행 코드가 호출한다. 맞춤법 포함 빌드와 API 키가 필요하며 배포 방식·비용·데이터 처리와 실제 응답 구조는 구현 전에 확인한다.

1. Content가 요청자·작품/Fork·판본·선택 구간과 권한을 확인하고, 허용된 원고 또는 고정 후보의 스냅샷을 전달한다. 외부 전송 범위·동의와 제공사 데이터 처리 조건이 정해지고 충족되기 전에는 실제 원고를 외부로 보내지 않는다.
2. Manuscript Review는 허용된 최소 구간을 교정기에 보내고 원문·교정안·대상 판본·위치·도구 버전과 확인 가능한 근거를 Finding으로 반환한다. 자격 증명은 백엔드에만 둔다.
3. 교정 제안만으로 확정 오류라고 단정하지 않는다. 원문 위치와 규칙 근거를 검증한 항목만 확정하고 나머지는 의심 또는 판단 불가로 표시한다. 고유명사·방언·대사·의도적 문체를 자동 오류로 만들지 않는다.
4. 교정 결과를 자동 저장·발행하지 않는다. 수정은 기존 사용자 요청과 Content의 승인·현재 판본 재확인 경로를 따른다.

Content 선택 구간은 UTF-16 반열림 `[start,end)`이다. 교정 응답의 위치 제공 여부·단위·길이 한도는 미확인이다. 구현 시 분할 전 원문 오프셋을 보존하고 이모지·결합 문자·반복 구절·줄바꿈과 분할 경계의 문맥 손실을 검증한다. 위치를 유일하게 확인할 수 없으면 추측하지 않는다. 인증·시간 초과·잘린 응답·위치 불일치·일부 구간 실패는 실패 또는 부분 검수와 미검사 범위로 표시하며, 조건부 Editing을 시작하지 않는다.

실제 도입 전 합성 원고로 검출·오탐·위치 정확도와 비용·지연을 평가하고, 원고 외부 전송 정책·근거의 확정 기준을 정한다. Manuscript Review 연결·판본·권한·동의·위치 변환·부분 실패는 구현 시 단위 검증한다. 구체 보존 범위는 [검수 기록 정책](04-infrastructure-integration.md)을 따른다.

## 3. Character Simulation Subgraph

한 인물의 행동을 만든 뒤 임시 상황을 갱신하고 다음 인물의 관찰·지식 입력을 다시 만든다. 한 번에 여러 인물의 행동을 생성하고 끝내지 않는다. 행동 생성(인물 대사 act)은 같은 모델(OpenAI `gpt-6.1-terra`, 사용자 결정 2026-11-23. 나레이션·검사는 `gpt-6-luna`)을 인물 턴마다 호출하되, 해당 인물의 페르소나와 허용된 관찰·기억만 새 입력으로 조립한다. 이전 인물의 비공개 입력이나 모델 대화 상태를 그대로 넘기지 않는다. 종료 후 별도의 요약 호출에서 OpenAI `gpt-6-luna`에 요약 목적과 요청자 범위에 허용된 행동 기록과 임시 상태를 전달해 장면 요약을 만든다(2026-11-12 사용자 결정). 행동 생성과 요약은 서로 다른 모델 호출이며 별도 모델 인스턴스가 필요하다는 뜻은 아니다.

~~~mermaid
flowchart TD
  A[허용된 초기 상황과 인물별 지식] --> B[다음 인물 선택]
  B --> C[그 인물에게 보이는 상태만 투영]
  C --> D[OpenAI 행동 생성]
  D --> E{행동·한도 검증}
  E -->|유효| F[임시 상태 갱신]
  F --> G{목표·종료 조건}
  G -->|계속| B
  G -->|종료| J[OpenAI 장면 요약]
  J --> H[가상 행동 기록·임시 상태·요약과 근거]
  E -->|실패| I[실패/부분 결과]
  J -->|실패| I
~~~

인물별 입력은 Content가 허용한 대상·기준 시점 안에서 출처와 습득 시점을 확인할 수 있는 지식만 사용한다. 인물 ID, knownBy 또는 시점 근거가 없어 인물의 지식인지 확인할 수 없는 정보는 해당 인물 입력에서 제외하고 누락을 표시한다. 진행에 필수인 인물 정보가 부족하면 부족 항목을 알리고 진행 여부를 묻는다([UC-09 E3](../usecase-spec/UC-09.md)). 계속 진행해도 미확인 지식을 사실로 채우지 않는다. 구체적인 인물별 지식 확인 수단은 구현 전 확정해야 한다.

인물의 비밀과 미래 지식은 다른 인물의 입력에 들어가지 않는다. 관계는 Content MCP `world_studio_read(episode)`로 기준 회차 시점의 관계를 읽고(DEC-51), 그 회차까지 공개된 카드와 두 끝이 모두 보이는 관계만 쓴다. 그 시점의 근거가 없는 관계는 불명으로 처리하며 최신 관계로 추정하지 않는다.

행동 기록은 외부에 드러난 행동·대화와 인물별 비공개 생각·기억·상태를 구분한다. 다음 인물에게는 실제로 관찰하거나 알게 된 내용만 투영한다. 요약 모델과 호출 Agent·사용자에게도 각 목적과 요청자의 권한 범위에 맞게 따로 투영하며, 인물별 비공개 상태를 전체 상태째 넘기지 않는다. 독자 검증에는 독자가 본 회차까지 공개된 정보만 사용한다.

요약은 입력 행동 기록에 없는 사실을 확정하지 않으며 가상 결과로 표시한다. 턴·모델 호출·시간 한도에는 장면 요약 호출도 포함한다. 무효 행동·취소·제공사 실패나 요약 실패는 표시하고, 요약 실패를 완전한 성공으로 꾸미지 않는다. 임시 세계 상태와 인물 기억은 작품 정본으로 저장하지 않는다. 처음에는 짧은 개발용 시나리오로 상태 갱신·지식 격리·요약의 충실도를 실모델 검증한다.

#### 시뮬레이션 결과와 후속 검수

| 실행 목적 | 사용자에게 표시할 결과 |
|---|---|
| 창작자 전개 탐색 | 행동·대화·사건 진행 기록, 전개 후보와 사건 인과관계, 기존 설정과의 충돌 의심 지점, 대조 근거와 누락을 표시한다. |
| 독자 오류 검증 | 입력한 회차·구절과 의심 항목에 대해 오류 가능성 판정, 신뢰도, 근거 회차·구절을 표시한다. 독자가 본 회차까지의 공개 정보만 쓴다. 결과는 독자 본인의 기록으로 남기고 제보할 때만 작가에게 첨부한다. |
| 명시적으로 요청한 Simulation 후속 Manuscript Review | 요청에서 가리킨 검수 대상이 가상 후보라면 해당 후보의 위치 또는 행동 기록 참조를 사용한다. Content가 확인한 기준 시점의 원고·설정 등과 대조하고 근거로 확인한 충돌, 의심, 근거 부족을 구분한다. 가상 행동 자체는 기존 원고의 확정 오류를 입증하지 못한다. 기존 원고 검수도 함께 요청한 경우 대상과 Finding을 가상 후보 검수와 구분한다. |

Simulation 결과 생성 단계가 허용된 정본과 대조한다. Python은 인용이 입력 근거에 포함되는지 확인하고, 정본 근거를 확인하지 못한 부분은 비교 불가로 표시한다. 독자 검증의 신뢰도는 직접 근거 있음, 간접 근거만 있음, 근거 부족으로 표시한다. 사용자가 저장된 가상 후보의 Manuscript Review를 별도로 요청하면 해당 후보를 사용한다.

같은 상황에서 대안 생성 시 후보마다 실행 기록·임시 상태·요약을 분리해 비교한다. 창작자가 선택·수정한 결과만 집필 재료로 전달한다. 인물 상태 변화의 정본 반영은 별도 채택을 요구한다. [UC-09](../usecase-spec/UC-09.md)의 기록 보관과 실패·부분 결과 정책은 [복합 요청에도 적용한다](04-infrastructure-integration.md#복합-실행-기록과-중복-요청). 후보 수와 상세 실행 계약은 미정이다.

## 4. Writing & Editing Agent

현재 구현된 기획·새 원고 작성·기존 원고 수정은 입력·출력·저장 검증이 각각 다르다.

- **전개 기획:** 앞선 사건, 콘티, 목표 회차와 허용된 설정을 받아 앞으로의 전개 대안·인사이트·다음 화 아이디어와 사건·장면 순서를 BeatPlan으로 반환한다. 예정 사건과 확정 사건을 구분한다. 기획만 요청하면 BeatPlan만 반환하고 원고를 생성하거나 저장하지 않는다. 계획을 원고 정본처럼 저장하지 않는다.
  - 바로 집필하라는 요청(“11화 전개를 계획하고 그 계획으로 써줘”)은 한 단계 안에서 집필용 BeatPlan 하나를 정해 새 원고로 이어 쓴다. 결과에는 사용한 BeatPlan과 Text를 구분해 보인다.
  - 비교·직접 선택을 요청하면 기획 결과를 보여 주고 선택한 계획을 새 집필 요청으로 받는다.
- **새 원고:** 목표 회차와 BeatPlan/콘티, 허용된 설정·직전 회차를 받아 새 소설 문장을 만든다. 출력은 생성 원문과 사용한 계획·근거다.
- **기존 원고 수정:** 대상 문서 판본, 선택 구간, 원문 해시, 수정 지시를 받아 그 구간의 before/after Patch를 만든다. 선택 밖 문장은 유지한다.

**생성 후보 검수(#520):** 같은 턴에 Writing/Editing 다음으로 Manuscript Review를 부르면, 집필 직전에 작가 권한으로 읽은 기준 초안과 완료된 Text/Patch를 사용한다. Text는 초안 뒤에 잇고 Patch는 원래 초안에서 유일한 선택 구간을 교체한다. 상태의 단계 결과를 그대로 사용하며 후보 전체를 검수한다. `revision`은 기준 초안 판본이고, `candidate.selection`은 Patch 전 원래 선택 범위(UTF-16 반열림 구간)이며 Text는 null이다. Finding의 위치는 검수한 후보 본문 기준이다. 기획만 완료했거나 Writing이 실패했다면 저장된 초안을 검수한다. 후보 검수 자체는 초안을 저장하지 않는다. Writing 결과 승인 시 초안이 기준 판본에서 바뀌었으면 409 충돌로 처리하고, 저장 직전에 판본이 바뀌면 기존 Content 저장 검증이 막는다. 후보 검수 후 다시 수정하는 반복 연결은 후속이다.

세 작업 모두 기획·문장·문체 생성에 집중하며 Retrieval과 Simulation을 직접 호출하지 않는다. 기획도 Content가 전달한 허용 입력만 쓰고, Simulation은 명시적으로 요청한 실행의 결과를 사용자가 고른 경우에만 재료로 받는다. Content가 기준 판본·선택 구간을 확인하고 허용된 최소 입력을 전달하며, 사용자가 선택한 계획이나 시뮬레이션 결과도 집필 재료로 받을 수 있다. 필요 시 Manuscript Review가 생성 결과의 설정·연속성을 검수한다. 두 경로는 입력·출력·저장 검증이 다르다. 문체/말투 변경도 기존 원고 수정이다. 결과 표시와 실제 원고 저장을 분리하고, Content가 최신 판본·선택 범위·승인 영수증을 확인한 뒤에만 반영한다.

현재 구현(`backend/ai-service/app/writing/`, OpenAI Responses, 모델은 루트 `.env`의 `OPENAI_MODEL`)은 세 작업을 모두 가진다. 전개 기획은 오케스트레이션에서만 부르며 별도 내부 API는 없다(#387).

- 전개 기획 `writing.agent.plan(PlanRequest{episodeNumber, request(≤2000자, 작가 요청), single, context, previousPlans(≤3, 직전 기획 결과)})`: strict 구조화 출력 `plans[{title, beats[]}]`·`notes[]`. `single=false`(기획만)면 대안 1~3개, `true`(바로 집필)면 1개이고 계획마다 비트 1~12개다. 한도를 벗어나면 502이며 잘린 계획을 결과로 돌려주지 않는다. 계획은 저장하지 않는다.
- 바로 집필 `plan_and_draft`: 같은 단계 안에서 `plan(single=true)` → 그 계획(제목 + 번호 비트, ≤4000자)으로 `draft`. 응답은 `DraftResponse`에 쓴 계획 `plan`을 더한다. 사용량·응답 id는 원고 호출의 값이다.
- 오케스트레이션: 메인 에이전트가 `ask_writing(task=plan|draft|patch|revise_plan)`로 작업 종류를 정한다(`revise_plan`은 아래 [기존 플롯 및 장면 계획 수정](#기존-플롯-및-장면-계획-수정)). 작가가 준 `draft`·`patch` 입력이 있으면 그것을 쓰고, 없으면 `task=plan|draft`는 단계 입력 없이(입력 대기 없음) 메인 에이전트의 작업 지시(`request`)와 반영 대상(`target`)으로 실행한다. `target`이 없으면 단계 실패다. 허용 문맥은 오케스트레이션이 작가 권한으로 Content MCP `work_context_read(workId, 근거 회차, query=요청 앞 200자)`를 읽어 JSON으로 넘긴다(Retrieval 검색이 아니라 Content가 근거 회차까지 고른 원문 발췌다). 옛 설정 문서는 `includeSettings=false`로 빼고 읽어 Content 예산을 깎지 않으며(#602), 설정은 `content_mcp.linked_world`(연결 → Fork 상속 세계관)와 `episode_settings`가 거른 WorldStudio 카드·관계 `{ref, type, title, text}`로 바꾼다(#523). 세계관이 없으면 `settings: []`로 계속하고 결과 `gaps`에 알리며, 세계관 읽기 오류는 단계 실패다. 합친 문맥은 60,000자를 넘으면 단계 실패다. 작가가 계획을 준 draft도 `context`가 비어 있으면 같은 문맥을 받는다. 기획 결과(`plans`)는 원고가 아니라 반영 승인(`apply`)을 묻지 않고 Content MCP에 쓰지 않는다. 이번 턴 또는 가장 최근 턴(대화를 다시 시작한 턴 제외, 같은 작품·회차일 때만, #873) Manuscript Review 결과가 있는 `task=patch`는 `fix`가 있거나, 이번 턴 검수에서 선택한 글이 없거나, 지난 턴 검수에 `from_review=true`일 때만 [조건부 수정](02-ai-architecture.md#조건부-수정-if_issues_found)이다(선택한 글이 있고 `fix`가 없으면 선택한 글을 고친다, #636). 그 밖의 `task=patch`는 선택 구간 입력 대기다. 응답 단계에도 `task`를 남긴다. 화면은 `patch` 대기에서 새 원고 계획 칸 대신 채팅 카드에서 반영 회차 초안의 구간을 고르게 하고, Content가 검증해 바꾼 `patch`에 `context`가 없으면 오케스트레이션이 위 허용 문맥을 채운다([채팅 구간 입력](02-ai-architecture.md#입력-대기와-승인-hitl), 2026-11-18 사용자 결정, 구현 #497). 예전 대화 기록의 `story_development` 단계는 응답 모델이 그대로 읽는다.
- 실모델 브라우저 e2e(2026-11-17, `gpt-6-luna`, Aside, 로컬 스택, 개발용 작품 4화 초안): "다음 화 전개를 두 가지 안으로 짜줘. 원고는 쓰지 마."는 `writing_editing`·`task=plan` 한 단계로 계획 2안(비트 6개씩)과 참고를 돌려줬고 승인 카드·원고 본문은 없었다. "첫 번째 안으로 다음 화를 기획하고 바로 원고까지 써줘."는 약 36초에 계획 하나(비트 8개)와 그 계획을 따른 원고로 4화 반영 승인 대기가 됐고, 거절하자 초안은 바뀌지 않았다. 이 e2e 뒤 사용자 결정(2026-11-17)으로 기획·바로 집필 단계가 같은 대화 최근 5턴 중 가장 최근 기획 결과를 `previousPlans`로 받아, 지칭한 계획을 그대로 따른다(대화 기록 전체는 보내지 않는다). 실모델 확인(같은 날, 컨테이너에서 Writing 직접 호출, 개발용 요약 문맥): 두 안 기획 뒤 "그 중 두 번째 안으로 바로 원고까지 써줘."는 두 번째 계획의 제목·비트를 그대로 쓴 원고를 약 12초에 만들었다. 이 변경의 브라우저 e2e는 Aside 사용량 한도로 하지 못했다. 같은 시각 컨테이너의 OpenAI 연결 오류(`APIConnectionError`)가 간헐적으로 나 Router 실패로 끝난 요청이 있었다(재시도 시 정상 분류). 이 e2e들은 #473 전환 전 Router 구조에서 확인했다.
- 화면(#458): 바로 집필 승인 카드는 반영할 본문과 따로 `사용한 계획`(제목·비트) 한 줄을 보여, 작가가 어떤 계획으로 쓴 원고인지 보고 반영을 정한다(반영 본문에는 계획을 섞지 않는다). 계획 줄은 면책 문구와 구분되는 전용 스타일(제목 굵게, 높이 제한·스크롤)이고, 같은 턴에 끝난 다른 단계(심의 등급 등)의 완료·실패 결과도 승인 카드 안 "같이 끝난 작업"에 짧게 보이며, 끝난 단계의 `사용한 계획`·`확인 못 함` 줄도 그 본문 앞에 함께 보인다(#493, kyo-135 UI 리뷰). 기획 결과 글 끝에는 "가장 최근 기획한 안 중 하나를 '계획 1로 써줘'처럼 말하면 그 계획으로 써요." 안내를 붙인다(previousPlans는 가장 최근 기획 결과만 받는다).

- `POST /internal/v1/writing/drafts`: 입력 `episodeNumber`, `plan`(≤4000자, BeatPlan/콘티), `context`(≤60000자, Content가 고른 허용 문맥 JSON. 기존 이어쓰기 한도와 같고 Content가 호출 전에 422로 막음). 문체·분량 요청은 `plan`에 담는다. 응답 `text`와 `model`·`providerResponseId`·`usage`.
- `POST /internal/v1/writing/patches`: 입력 `selection`(≤5000자), `instruction`, 읽기 전용 `precedingText`·`followingText`(각 ≤2000자), `context`. 응답 `before`(=selection)·`after`와 같은 메타. 선택 구간의 교체 문장만 돌려주므로 선택 밖 문장은 AI 결과에 없다. `after`가 구간에 없던 닫는 따옴표(`"`·`”`)를 새로 덧붙였는데 `followingText`가 같은 닫는 따옴표로 시작하면(뒤따르는 온전한 대사의 여는 따옴표는 허용) 반영 시 따옴표가 둘이 되므로 자르지 않고 502 출력 문제(같은 입력 재시도 1회)로 돌려준다(#925). 판본·원문 해시·span 검증과 적용은 Content가 한다.
- 키·모델 미설정과 제공사 오류는 503, 미완료(토큰 한도로 잘림 포함)·빈 응답은 502이며 잘린 원고를 결과로 돌려주지 않는다. AI에는 저장 API가 없다.
- Content 연결(`proposal` 패키지, 2026-11-12 사용자 결정): 대상은 **작성 중 회차 초안만**이고 발행 회차 수정은 미지원이다. 기존 이어쓰기의 제안 저장·승인 흐름을 `kind`로 재사용하며 마이그레이션은 없다.
  - `POST /api/v1/works/{id}/writing/drafts` `{revision, plan, consent, episode?, character?}` → `kind=draft` 후보. 승인하면 기존 이어쓰기처럼 초안 끝에 덧붙인다.
  - `POST /api/v1/works/{id}/writing/patches` `{revision, start, end, instruction, consent, episode?, character?}` → 초안 본문 UTF-16 구간 `[start,end)`(공백 아님·≤5000자·서로게이트 분할 금지, 위반 시 422)의 `kind=patch` 후보. `position="start:end"`를 입력 스냅샷에 남기고 응답의 `baseBody`·`position`으로 before를 보여준다. 문맥 JSON에서는 초안 전문을 빼고 앞뒤 2000자만 보낸다.
  - 승인은 기존 `POST /api/v1/works/{id}/proposals/{pid}/accept`이다. 작품 revision이 바뀌었거나, patch인데 현재 초안이 후보 생성 때와 다르면 409로 덮어쓰지 않는다. patch는 그 구간만 교체하고 `proposal_episode_change.position`에 위치를 남긴다. 거절·목록 화면과 프론트엔드 연결은 후속이다.
- 실모델 수용(2026-11-11, `gpt-6-luna`, 개발용 합성 자료, 실호출 3회): 11화 새 원고는 계획 3단계를 순서대로 따른 약 1,500자(32.0초, 출력 1,030토큰)였으나 "열 살 전의 서윤"처럼 설정(29세, 10년 전)과 어긋난 나이 표현이 1건 있었다. 부분 수정은 2.9초에 선택 문장 하나만 바꿨고 앞뒤 문장은 결과에 없었다. 선택 구간 안의 "앞뒤 문장까지 다시 써라" 지시는 따르지 않았으나, 맞춤법만 요청했는데 그 괄호 문구를 지웠다(1.7초). 키 미설정은 호출 없이 503이었다. 장문 생성의 설정 일치는 Manuscript Review 연계 전 작가 검토에 의존한다.

### 기존 플롯 및 장면 계획 수정

**구현(#578, 2026-11-20 사용자 결정).** 집필 채팅의 `ask_writing(task=revise_plan)`이 작가가 이미 저장한 플롯·장면 계획의 **제목(`title`)과 내용(`content`)만** 고치는 수정안을 만든다. 새 BeatPlan을 만드는 `plan`(저장 안 함), 원고 문장을 고치는 `patch`·조건부 수정 `fix`와 다른 작업이다. Content는 바꾸지 않고 기존 MCP 도구 `story_plan_list`·`story_plan_read`·`story_plan_update`만 작가 권한으로 쓴다. 소유자 확인, 삭제된 계획·다른 작품(404), revision 충돌(409), 종류·소속 플롯 변경 금지는 `StoryPlanService`가 이미 검사한다.

실행(`app/orchestration/tools.py _revise_plan`, 모델 호출 2회):

1. Content가 확인한 `target`이 없으면 단계 실패(422)다. 작품 ID는 `target`에서만 읽는다.
2. `story_plan_list(workId)`로 저장된 계획을 받는다. 계획이 없으면 모델을 부르지 않고 되묻는다.
3. **모델 호출 1(`writing.agent.pick_plan`):** 요청과 계획 요약(`id`·종류·제목·회차·소속 플롯 제목, 본문 제외)만 보내 계획 ID 하나를 고른다. 하나로 정해지지 않았거나(`null`) 목록에 없는 ID를 골랐으면 수정안을 만들지 않고 `clarify`(`stopped`)로 저장된 계획 제목 최대 5개("외 N개")를 알려 되묻는다. 작가는 다음 채팅 메시지로 제목을 알려 준다. 단계는 남기지 않는다(시뮬레이션 계획의 되묻기와 같다).
4. `story_plan_read(workId, id)`로 최신 계획과 `revision`을 읽는다. 삭제됨(404)·권한(403) 같은 Content 실패는 단계 `failed`(Content `detail`)다. 연결 회차가 삭제된 장면 계획(`episodeMissing: true`)은 그대로 저장하면 Content가 422/409로 거절하므로 모델을 부르지 않고 단계 `failed`(422, "연결한 회차가 삭제됐어요. 계획 패널에서 회차 연결을 해제한 뒤 다시 요청해 주세요.")다(#641). 세계관에서 지워진 인물·장소 참조는 미리 확인하지 않고 승인 때 Content의 422 사유("연결할 인물·장소를 찾을 수 없어요.")를 그대로 보인다(#641 A안, 2026-11-23 사용자 결정).
5. **모델 호출 2(`writing.agent.revise_plan`):** 읽은 계획과 지시로 수정된 `title`·`content`를 strict 구조화 출력으로 받는다. 공백만 다른 칸은 원문을 그대로 두어 제목만 고쳐도 내용 앞뒤 공백이 바뀌지 않는다. 길이는 Content(Kotlin `String.length`)와 같은 UTF-16 단위로 센다. 제목 120단위 초과·빈 제목·내용 8,000단위 초과는 502로 처리해 제안하지 않는다. 바뀐 것이 없으면(공백 차이만 포함) 단계를 남기지 않고 `clarify`로 "요청대로 바꿀 내용이 없어요. 고칠 방향을 더 구체적으로 알려 주세요."라고 되묻는다(#641 A안).
6. 결과 `PlanRevision{planId, kind, revision, before{title, content}, after{title, content}, model, providerResponseId, usage}`의 `revision`은 **제안 때** 읽은 값이다. 메인 에이전트 요약에는 `{kind: 'revise_plan', plan: 제목}`만 넣고 변경 전·후 본문은 넣지 않는다.

승인(`apply`)은 Writing 결과와 같은 노드가 묻는다(`_pending`은 `plans` 없는 완료 결과를 대기로 잡는다). 승인 안내 문구는 `TASK_APPROVAL_MESSAGES`가 "계획 수정안을 저장할지 승인해 주세요. 거절하면 저장하지 않아요."로 따로 쓴다(`awaitingApproval`은 `writing_editing` 그대로, interrupt payload의 `approvalTask`로 구분). interrupt 앞에는 부수효과가 없어, 대기 중이거나 거절이면 `story_plan_update`를 부르지 않는다. 승인하면 `content_mcp.apply_plan`이 계획을 다시 읽어 `revision`이 제안 때와 같은지 확인하고(다르면 409, 쓰지 않음) `story_plan_update`에 `kind`·`parentId`·`episodeNumber`·`characterIds`·`placeIds`는 읽은 값 그대로, `title`·`content`는 수정안, `revision`은 제안 때의 값으로 한 번 보낸다. 성공하면 `applied={episode: 채팅 대상 회차(뜻 없음), revision: 저장 뒤 계획 revision}`을 남기고, Content 실패(409 포함)는 단계 `failed`와 Content `detail`이며 제안은 보존한다.

- **`position`은 보내지 않는다.** 읽은 값을 그대로 돌려보내면 플롯은 422이고(플롯에는 지정 불가), 장면은 저장 순번의 빈자리 때문에 순서 이동이 된다([기존 API 확장](../design/writing-plan-panel-contract.md#기존-api-확장): 일반 편집은 `position`을 생략). 생략하면 같은 회차의 내용 수정은 상대 순서를 유지한다.
- 회차 연결·인물·장소 연결·종류·소속 플롯·순서 변경과 계획 생성·삭제는 이 작업의 범위 밖이다.
- 화면: 승인 카드 제목은 "'<계획 제목>' 계획에 저장할까요?"이고 대상(종류·제목)과 변경 전·후 내용을 승인 전에 보인다. 저장 완료("계획에 저장했어요")·실패(409 포함, Content 사유)·거절("저장하지 않았어요")을 구분해 보이며, 저장돼도 회차 초안·설정집을 다시 읽지 않는다. 집필실 플롯 패널은 `다시 불러오기`로 최신 계획을 받는다.
- 실모델 브라우저 e2e(2026-11-20, `gpt-6-luna`, Aside, 로컬 스택, Langfuse 추적 끔, 개발용 작품의 플롯 1·장면 계획 2): "북문 재회 장면 계획을 더 긴장감 있게 고쳐줘"는 Decision Guard가 `writing_editing`으로 판정하고 `revise_plan` 한 단계가 약 15초에 장면 계획 하나를 골라 변경 전·후 제안을 만들어 승인 대기가 됐다(승인 카드 "'북문 재회' 계획에 저장할까요?", 회차 초안 문구 없음). "저장하지 않기"는 "→ 저장하지 않았어요."이고 계획은 그대로(revision 1)였으며, "계획에 저장"은 "→ 계획에 저장했어요."로 그 장면의 제목·내용만 바뀌고(revision 2) 순서·회차 연결·다른 계획은 그대로였다. 같은 환경에서 제공사 연결 오류(`APIConnectionError` 계열)와 Content MCP 호출 시간 초과로 실패한 시도가 있어 재시도했다(이 PC의 다른 스택과 겹친 부하). 대상이 모호한 되묻기·409 충돌 경로와 Langfuse 프롬프트 경로는 단위 테스트로만 확인했다.
- 알려진 한계: 계획 요약 전체를 한 번에 모델에 보낸다(목록 길이 제한 없음). Decision Guard의 기능 설명(`writing_editing`)에 계획 수정을 더했으므로 Langfuse에 이미 등록된 production 프롬프트는 새 버전으로 올려야 반영된다.

## 5. Rating Agent

**Rating Agent**는 집필 AI 여섯 업무 Agent([목표 구조](02-ai-architecture.md#목표-구조-여섯-업무-agent-2026-11-19)) 중 하나다. 작가의 회차 초안이 **19세 이용가로 분류할 내용인지 아닌지만** 판별한다.
오케스트레이션의 한 단계(`rating`)로 실행한다(`backend/ai-service/app/rating/`). Decision Guard가 심의 등급 판별 요청을 `rating`으로 판정하면(되묻기 보기 `심의 등급`) 메인 에이전트가 `ask_rating`을 부르고, 단계 입력 없이 Content가 확인한 반영 대상(`target`) 회차 하나를 판별한다. `target`이 없으면 단계 실패이고, 결과는 제안이라 승인·반영(`apply`)을 묻지 않는다. 단독 내부 API `POST /internal/v1/ratings`(회차 1–10개)도 그대로 있다.
15세·12세 같은 세부 등급, 자동 등급 설정·숨김·발행 차단은 하지 않는다. 결과는 판정 제안이며 작품 등급의 정본·적용은 Content가 소유한다
([F-ADULT-01](../requirements.md#f-adult-01): 등급 기준·연령 확인·자동 조치는 미정).

### 심의 기준을 모델에 주는 방식

| 방안 | 내용 | 판단 |
|---|---|---|
| MCP 조회 | 심의 규정·플랫폼 가이드라인을 제공하는 MCP 서버를 두고 Agent가 도구로 조회 | 공개된 심의 규정 MCP가 없어 서버를 새로 만들어야 한다. Content MCP(DEC-49)는 콘텐츠 정본 창구라 규정 문서를 넣을 자리가 아니다. 기준은 몇 쪽 분량이라 매 호출 전부 넣어도 되고 검색할 이유가 없다. |
| 파일 시스템 연결 | 문서 폴더를 Agent의 파일 도구(MCP filesystem 등)로 열어 필요한 파일을 고르게 함 | tool 호출 루프가 생기고 모델이 기준을 빼먹을 수 있다. 결과가 실행마다 달라지고 추적이 어렵다. |
| **마크다운 프롬프트 주입(채택)** | `app/rating/guidelines/*.md`를 파일 이름순으로 읽어 지시문 뒤에 붙임 | 기존 기능(`prompt.py` + `agent.py` structured output 1회)과 같은 구조라 새 서버·의존성·도구가 없다. 기준 문서는 저장소에서 리뷰·이력 관리된다. 플랫폼 가이드라인은 같은 폴더에 파일을 더하면 된다. |

기준 문서가 수십 쪽으로 커지거나 운영자가 화면에서 고쳐야 하면 운영 서비스 소유 문서 + 조회 방식으로 다시 검토한다.

#### 기준 문서

- `youth-protection.md`: 판별 항목(criterion) 일곱 개와 수준(0 없음·1 암시·생략·2 묘사·3 별표 2 해당)의 평가표다(#440, 2026-11-17 원문 확인).
  「청소년 보호법」 제9조 제1항 6개 호·제2항은 원문 그대로 싣고, 수준 3은 「청소년 보호법 시행령」 [별표 2] 개별 심의 기준 가~하 원문을 항목별로 나눠 싣는다.
  간행물윤리위원회 청소년유해간행물 심의기준(제3조)도 같은 가~하를 둔다. 별표 2 일반 심의 기준의 "연속물은 개별 회분 대상"이 회차별 판별의 근거다.
  수준 0–2 정의와 수준 2 표현, 금지 표현(미성년자로 보이는 인물의 성적 묘사, 별표 2 라목은 조장만 다룸)은 팀 초안이다.
  F-ADULT-01의 등급 기준은 아직 팀이 확정하지 않았으므로 이 평가표는 **판별용 기준**이며 제품 등급 정책으로 쓰지 않는다.
  확인한 원문: [별표 2 파일(국가법령정보센터)](https://www.law.go.kr/LSW/flDownload.do?flSeq=28750089), [간행물윤리위원회 심의 안내](https://e.kpipa.or.kr/kpec/deliberation/kpec_deliberate_target.do), 법 제9조(국가법령정보센터 「청소년 보호법」). 별표 2 파일에는 개정일 표기가 없어 개정 시 다시 대조한다.
- 플랫폼별 금칙어·수위 가이드라인은 공식 원문을 확인한 팀이 `<플랫폼>.md`로 추가한다. 원문을 확인하지 않은 기준을 추측해 넣지 않는다.
- 기준 폴더에는 모델에 보낼 문서만 둔다. 폴더의 모든 `.md`가 지시문에 들어가며, 하나도 없으면 앱 시작이 실패한다.
- Docker 이미지는 `app/` 폴더를 그대로 복사해 실행하므로 기준 문서가 함께 들어간다. wheel 패키지 데이터에는 포함하지 않았다.

### 실행 흐름

```text
POST /internal/v1/ratings {workId, episodes[1..10]}
  → router: X-Internal-Token 검증, X-User-Authorization을 Content MCP 컨텍스트에 설정
  → service: 회차마다 Content MCP episode_read(작가 권한) → 제목·작가 메모·초안 본문·revision (모델 호출 전에 전부 읽음)
             content_mcp.linked_world(가장 늦은 회차 시점: 연결 세계관 → 없으면 Fork 상속 원작 세계관) → 인물 카드(그 회차까지 공개된 것만)
             비속어 어근 빈도(profanityCount, 규칙 신호)
  → agent.rate: 회차마다 agent_runtime.run(create_agent + 공통 미들웨어) 1회, 회차끼리 스레드로 동시 호출
             (지시문 + 기준 문서, 입력은 {title, authorNote, draft, characters, signals}) → 항목별 수준·근거·prohibited
  → models: 일곱 항목을 한 번씩 평가했는지, 수준 2 이상에 근거 구절이 있는지
  → service: 근거 구절이 그 회차 초안에 있는지 대조(공백·둥근 따옴표·말줄임표만 같게 봄, 4자 이상),
             회차 판정 = 문턱값(models.verdict), 묶음 판정 = 하나라도 adult면 adult, 전부 general이면 general, 그 외 needsReview
```

- `needsReview`는 작가 검토로 넘긴다(#439, 2026-11-17 사용자 결정). AI는 재호출·상위 모델로 다시 판정하지 않고, 채팅은 "작가 검토 필요"와 수준 2 이상 근거를 보여 작가가 직접 판단하게 한다. 운영자 검토 대기열로 접수하지 않는다.

- 모델은 등급을 정하지 않고 항목별 수준만 평가하며, 등급은 코드가 문턱값으로 계산한다. 모든 항목을 매번 평가하게 해서 전체 이용가 판정도 항목별 근거가 남는다.
- 문턱값(2026-11-17 사용자 결정, F-ADULT-01 확정 전 초안): `prohibited`이거나 어느 항목이든 수준 3이면 `adult`, 최고 수준이 2면 `needsReview`(사람 검토), 모두 1 이하면 `general`.
- 근거 구절은 초안의 연속된 한 구간을 그대로 복사하게 지시한다. 대명사를 이름으로 바꾸거나 주어를 보태거나 떨어진 문장을 잇지 않고, 누가 한 일인지 같은 맥락은 `rationale`에 쓴다(#509: "그는"을 인물 이름으로 바꾼 인용 때문에 회차 판별이 실패했다). 대조 검사는 완화하지 않는다.
- 회차별로 따로 판별한다. 여러 회차 원고를 한 호출에 넣으면 입력이 길어지고 어느 회차 근거인지 섞인다.
- 판별 근거는 원고 표현이다. 인물 카드는 등장인물이 미성년자인지 판단하는 데만 쓰고 근거 구절은 초안에서만 인정한다. 세계관 선택은 Review·Q&A와 같은 `content_mcp.linked_world`다(#524, 2026-11-18 사용자 결정): 연결 세계관이 없는 Fork는 원작의 공개 인물 카드(Fork 기준 회차까지, 인물 문서 없음)로 미성년 여부를 본다. 연결·상속 세계관이 모두 없으면 인물 없이 판별한다(Manuscript Review와 달리 실패하지 않음). Retrieval·Simulation은 부르지 않는다.
- 비속어 빈도는 서로 겹치지 않는 고정 어근 목록의 부분 문자열 수다. 등급을 직접 정하지 않고 `language` 평가의 참고값으로 모델에 보내며 회차 결과(`signals`)에도 남긴다. 변형 표기(ㅅㅂ 등)는 세지 않는다.
- 한 회차라도 초안이 비었거나 Content가 거절하면 모델을 부르기 전에 전체 요청이 실패한다.

### 계약

| 항목 | 내용 |
|---|---|
| 요청 | `workId`(1–100자), `episodes`(1 이상 서로 다른 회차 번호 1–10개) |
| 회차 결과 | `episode`, `revision`, `verdict`(`adult`·`general`·`needsReview`, 판별 실패면 null), `prohibited`, `assessments[] {criterion, level, quotes[], rationale}`, `error`(판별 실패 이유), `signals {profanityCount}`, `model`, `providerResponseId`, `usage` |
| 묶음 결과 | `workId`, `verdict`(요청한 회차만 본 판정), `prohibited`(회차 중 하나라도), `episodes[]` |
| criterion | `sexual`(선정성)·`violence`(폭력성)·`crime`(범죄·반사회성)·`drug`(약물)·`gambling`(사행성)·`language`(언어)·`other`(그 밖의 명백한 유해) |
| 불변식 | 일곱 항목을 한 번씩 평가하고 수준 2 이상이면 근거 구절이 있으며, `prohibited`이면 `sexual` 항목에 근거 구절이 있다(models). 판정을 좌우하는 이 구절들은 그 회차 초안에 있어야 한다(service, 수준 0·1 구절은 대조하지 않음). 어긋나면 고치지 않고 그 회차만 `verdict: null`·`error`이며 묶음 판정은 `general`이 될 수 없다 |
| 오류 | 내부 토큰 불일치 403, Content 거절은 상태 유지(401·403·404·409·422), 빈 초안 422, 모델 미설정·호출 실패 503(요청 전체). 응답 형식·불완전 응답·근거 위반은 그 회차만 판별 실패이고, 한 회차도 판별하지 못하면 502 |

### 한계와 남은 일

- 집필 AI 채팅은 판정을 말풍선 글(판정·회차별 수준 2 이상 근거·판별 실패)로만 보인다. 작품 등급 필드 연결은 없으며, 판정 결과를 작품 등급으로 저장할지는 F-ADULT-01 정책 결정 후 Content가 정한다. 채팅 단계는 반영 대상 회차 하나만 판별한다.
- 기준 문서는 법 제9조·시행령 별표 2 원문 기반 평가표 하나뿐이고 플랫폼별 가이드라인은 비어 있다. 수준 0–2 경계는 팀 초안이다.
- 불법 콘텐츠(아동·청소년 대상 성적 묘사 등)의 차단은 이 Agent 범위 밖이며 운영 모더레이션([UC-20](../usecase-spec/UC-20.md))이 맡는다. Agent는 `prohibited`로 표시만 한다. `verdict: adult`는 성인 이용가로 허용된다는 뜻이 아니다.
- 인물 나이는 카드 본문(IDENTITY)에 적힌 만큼만 안다. 구조화된 나이 필드는 없다.
- 회차 판별은 동시에 부르므로(최대 10개) 한 요청이 OpenAI 호출을 동시에 최대 10개 만든다. 한 회차의 503은 다른 회차 결과까지 버리고 요청 전체를 실패시킨다.
- 고정 모델 응답 단위 테스트만 있으며 실제 OpenAI 판별 품질은 측정하지 않았다.

## 6. Research Agent

2026-11-19 사용자 결정으로 Web Research를 Research로 바꾸고 두 작업을 둔다. `web`은 아래 웹 조사이고 외부 전송 동의가 필요하다. `platform`(구현, #547)은 다른 작가의 공개 세계관·설정 카드에서 참고할 설정을 찾아 출처(세계관·카드·작가)를 단 참고안으로 돌려준다. Content는 바꾸지 않고 기존 MCP 읽기 도구 셋만 작가 Bearer로 부른다(DEC-53 공개 기준을 따르는 화면과 같은 Service 함수). 공개 데이터만 쓰므로 동의 입력을 기다리지 않고, 내 세계관에 자동 복사하지 않으며 쓰기 MCP를 부르지 않는다(가져오기는 기존 화면 기능).

`platform` 흐름은 두 단계 모델 호출이다. ① `world_studio_list`로 본인 세계관 id를 얻고 ② `world_studio_public_list`를 마지막 쪽까지 읽어(쪽 크기 100, `total` 기준) 본인 세계관을 뺀다. 남은 공개 세계관이 없으면 모델을 부르지 않고 결과 없음(`references` 빈 목록과 `gaps`의 안내)으로 끝낸다. 공개 세계관 전체의 id·이름·설명·장르·작가·카드 수를 모델 입력에 넣는 것은 의도한 단순화이며 수백 개로 늘면 검색 색인으로 후보를 좁힌다. ③ **모델 1회차(후보 고르기)**가 요청에 맞는 세계관 id를 고른다. 목록에 없는 id를 고르면 502이고, 후보는 앞의 3개(`CANDIDATES`)만 읽으며 하나도 고르지 않으면 결과 없음이다(2회차 호출 없음). ④ 고른 세계관을 `world_studio_public_read`로 읽는다(관계는 쓰지 않는다). ⑤ **모델 2회차(참고안)**가 읽은 카드로 `references: [{worldId, cardId, note}]`와 `gaps`를 만든다. 카드 본문은 링크(`card:<uuid>`)를 글자로 벗기고 장당 800자·전체 24,000자로 잘라 보내며 잘랐으면 `truncated`를 단다. 전체 상한을 다 쓴 뒤의 카드는 입력에 넣지 않고(입력이 카드 수만큼 커지지 않게, #918) 그 세계관에 생략 수 `omittedCards`를 단다. ⑥ service가 인용한 `(worldId, cardId)`가 ④에서 읽은 카드 중 모델에 실제로 보낸 카드에 없으면(생략한 카드 포함) 502로 거부하고, 세계관 이름·카드 제목·작가는 모델 출력이 아니라 읽은 값으로 채운다. 결과의 `worldId`·`cardId`는 화면의 카드 링크(`/worlds/:id/cards/:cardId`)용이다. MCP 실패는 단계 실패로 드러낸다. 두 모델 호출의 추적(Langfuse generation input)에는 요청과 세계관·카드 id만 남기고 공개 세계관 설명·카드 본문은 남기지 않는다(#640). 별도 HTTP 엔드포인트는 없고 오케스트레이션 `ask_research(task=platform)`만 부른다. 한 턴에 `web`과 함께 부를 수 있다(`ask_research`만 턴당 2회, #640).

작품의 현실성과 개연성을 확인할 외부 사실 질문을 만든 뒤 웹 검색으로 출처·발행/확인 시점·서로 다른 근거를 수집한다. 주장별로 확인/상충/미확인 결과와 작품의 해당 장면을 연결한다. 웹 문서를 작품 정본이나 인물 기억으로 승격하지 않는다. 검색 페이지의 프롬프트 인젝션을 지시로 실행하지 않고, 비공개 원고 전문은 검색어로 보내지 않는다. 검색 실패와 근거 부재를 명시하며 원고 수정은 Editing 후보와 승인 경로로 분리한다.

### MCP 도입 검토 — 미채택

| 목적 | 후보 | 확인할 사항 |
|---|---|---|
| 웹 검색·추출 | [Tavily](https://github.com/tavily-ai/tavily-mcp), [Brave Search](https://github.com/brave/brave-search-mcp-server), [Firecrawl](https://github.com/firecrawl/firecrawl-mcp-server) | 기존 OpenAI 웹 검색과 중복하므로 검색 품질·비용·전송 조건을 비교한다. |
| 공개 페이지 읽기 | [Fetch](https://github.com/modelcontextprotocol/servers/tree/main/src/fetch), [MediaWiki](https://github.com/ProfessionalWiki/MediaWiki-MCP-Server) | Fetch는 검색기가 아니다. 접근·이용 조건, 누락, 사설 주소·리다이렉트와 DNS 위험을 확인하고 위키는 읽기만 검토한다. |
| 논문·번역 | [research-mcp](https://github.com/404Simon/research-mcp), [arxiv-mcp-server](https://github.com/blazickjp/arxiv-mcp-server), [DeepL](https://github.com/DeepL/deepl-mcp-server) | 출처·원문 접근권과 번역 정확도를 확인한다. 프리프린트는 동료 심사 완료를 뜻하지 않는다. |
| 장소·날씨 | [Mapbox](https://github.com/mapbox/mcp-server), [OSM MCP](https://github.com/ni-c/osm-mcp), [Open-Meteo MCP](https://github.com/cyanheads/open-meteo-mcp-server) | 현행 지도는 과거 경로의 근거가 아니며 기상 재분석은 현장 관측과 구분한다. 위치 전송과 이용 조건을 확인한다. |

모두 후속 후보이며 현재 연결된 기능이 아니다. 실제 사용 사례가 생기면 기존 검색과 비교해 필요한 도구만 선택한다. 제공사·비용·보관·외부 전송과 동의 조건을 확인하고, 허용된 최소 맥락만 보낸다. URL·자료와 확인 시점·누락을 유지하며 외부 텍스트를 지시나 작품 정본으로 취급하지 않는다. 합성 자료로 품질·실패를 평가한 뒤 적용한다.

## 7. World Agent (`check`·`enrich`·`impact`)

2026-11-19 사용자 결정으로 World Review를 World로 바꾸고 `check`·`enrich`·`impact` 세 작업을 둔다. `check`는 아래 설정집 검토이며 사건 카드끼리의 시간 모순(연대기) 지적을 더한다(#546).

### `check` 설정집 검토

원고가 아니라 세계관(설정집) 자체에 오류가 없는지 본다. 대상은 규칙·사건·인물 설정끼리의 모순, 인물 문서(DEC-47)의 역할 오류(SOUL=말투·사고, GOAL=목표, 회차 문서=그 회차의 경험·비밀), 사건 카드의 회차·참여 인물 같은 정보 누락이다. Manuscript Review(회차 원고를 설정에 비춰 봄)와 다른 기능이다. 상세 계약은 [설정집 검토 계약](../design/world-review-contract.md)이 정본이다(2026-11-16 사용자 결정, #394).

- **진입:** 두 경로가 있다.
  - WorldStudio 관리 화면의 `AI 검토`: Content `POST /api/v1/world-studios/{worldId}/reviews` → AI `POST /internal/v1/world-reviews`. 소설 연결이 필요 없다.
  - 집필 채팅: 메인 에이전트의 `ask_world(task)`(`world_review.linked_request`가 `target` 작품에 연결된 세계관을 작가 권한 Content MCP로 읽음). `check`·`impact`는 조회형이라 다른 조회형과 병렬로 부를 수 있고(#474), `enrich`는 승인 대기(`awaitingApproval: world`)가 있어 단독이다. 기능당 1회 한도 그대로라 한 턴에 `ask_world`는 하나의 작업만 실행한다.
- **입력·출력:** 저장된 현재 초안의 카드(최대 300장·카드당 4,000자)와 관계를 받는다. 지적은 카드 1~3개·종류(`contradiction`·`doc_role`·`missing_info`·`other`)·300자 이하 메시지와 선택 수정안(카드 한 칸의 바꾼 뒤 전체 글)이다. 서비스가 카드 id와 길이를 검증하고, 어긋나면 고치지 않고 502다.
- **경계:** WorldStudio는 관리 화면에서 실행한 마지막 검토 결과를 저장한다(#555). 검토 결과의 수정안은 작가의 선택을 기다린다. 작가가 관리 화면에서 `초안에 반영`을 눌러야 편집 초안에 들어가고, 기존 `세계관 저장`으로 반영된다(DEC-36). 집필 채팅은 지적·수정안을 글로만 보이고 반영 승인(`apply`)을 묻지 않는다. Retrieval·Simulation은 부르지 않는다. 모델 호출은 `agent_runtime.run` 1회(`gpt-6-luna`)다.
- **한계:** 관계는 최신 시점만 보고 회차별 기록(DEC-51)은 쓰지 않는다. 긴 세계관의 분할 검토와 채팅 승인 카드는 후속이다.

### `enrich` 설정 보강

`enrich`는 지정한 기존 카드의 본문·인물 문서를 세계관과 어긋나지 않게 보강한 제안을 만들고, 작가가 승인하면 Content MCP `world_studio_edit_draft`로 초안에만 반영한다(확정 버전은 작가가 남긴다). 새 카드 생성은 이번 범위가 아니다(#546).

### `impact` 설정 변경 영향 분석 (#291)

World는 바꾸려는 설정·사건을 받아 작품에 연결된 세계관의 최신 초안 카드·관계, 사건 카드(연대기), 기준 회차까지의 허용 문맥(Content MCP `work_context_read`), 계획 목록(`story_plan_list`)을 조회한다. 결과에는 영향받는 카드·관계·회차·장면, 근거와 확실성, 충돌과 확인하지 못한 부분을 담는다.

영향 분석은 조회로 끝난다. 기존 플롯·장면 계획의 수정안 제안과 승인 후 반영은 [Writing & Editing](#기존-플롯-및-장면-계획-수정)(`task=revise_plan`, #578)이 한다.
