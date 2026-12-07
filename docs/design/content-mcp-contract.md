# 콘텐츠 MCP 창구 계약 (#163)

[결정 목록](decisions.md#결정-목록) DEC-49 · [서비스 경계](service-boundaries.md)

## 한눈에 보기

Content 안의 `/mcp` 창구가 사용자가 프론트에서 할 수 있는 세계관·작품·회차 작업을 같은 Service 함수로 AI에 도구로 제공한다.
사용자 도구는 호출한 사용자의 Bearer 토큰으로 기존 인가를 그대로 거치며, 집필 AI는 작가 승인 뒤에만 쓰기 도구를 부른다(읽기 도구 예외는 DEC-59).

| 항목 | 내용 |
|---|---|
| 목적 | AI가 사용자와 같은 권한으로 Content 작업을 하는 MCP 창구 |
| 소유 서비스 | Content(`ai.storyfork.content.mcp`, 어댑터) · 호출자 AI(`app/content_mcp/`) |
| 주요 API/저장소 | Stateless Streamable HTTP `/mcp`(내부 전용, 공개 진입점 미노출) · 도구 `<영역>_<동작>` = 기존 API의 Service·DTO · `CONTENT_SERVICE_BASE_URL` |
| 핵심 규칙 | 새 비즈니스 로직·인가·저장소 없음 · 회원 ID는 검증된 토큰에서만 · 오류는 `isError`, 첫 줄 `HTTP <상태>[ <코드>]` · CSRF는 `/mcp` 체인에서만 끔 · 쓰기 성공 뒤 변경 알림 사건 |
| 관련 DEC | DEC-49, DEC-53, DEC-59 |
| 미구현/범위 밖 | 독자 피드백 계열 도구, 파일 업로드·다운로드, `Internal*` API, 화면 확인 단계, 전처리 `jobId` 인증 도구 |

```mermaid
flowchart LR
  W["작가<br/>집필 AI 채팅"] --> C1["Content<br/>WritingAiService"]
  C1 -->|"X-User-Authorization"| AI["ai-service<br/>app/content_mcp"]
  AI -->|"Bearer, 승인 뒤 쓰기"| M["Content /mcp<br/>도구 어댑터"]
  M --> S["기존 Service<br/>소유권·인가 검사"]
```

## 목적과 범위

AI가 사용자가 프론트에서 할 수 있는 세계관·작품·회차 작업을 똑같이 하도록, Content 서비스 안에 MCP(Model Context Protocol) 서버 창구를 둔다.
창구는 `ai.storyfork.content.mcp` 패키지 하나이며 기존 기능 패키지의 Service 함수를 그대로 호출하는 어댑터다. 새 비즈니스 로직·인가 규칙·저장소는 두지 않는다.

- 범위: Content MCP 서버와 도구. ai-service 연결은 아래 [집필 AI 연결](#집필-ai-연결)만 있다.
- 제외: 댓글·좋아요·관심·독서 기록·조회수·피드백 신고·문장 수정 제안(독자 피드백 계열), 파일 업로드·다운로드(작품·세계관 표지, 회차 이미지, 설정 첨부, 원고 가져오기·내보내기), `Internal*` 내부 API.

## 전송·인증

| 항목 | 계약 |
|---|---|
| 라이브러리 | Spring AI MCP Server(`spring-ai-starter-mcp-server-webmvc`, 공식 MCP Java SDK 기반). 도구는 `@McpTool` |
| 전송 | Stateless Streamable HTTP, 경로 `/mcp`. 공개 진입점(Nginx)에 노출하지 않는 내부 전용 |
| 공개 도구 | 인증 없이 호출된다. 대응 Controller가 쓰는 공개 조회 Service 함수(공개 작품·발행 회차·기준 회차 이하로 공개된 카드 필터와 본문 링크 치환 포함, DEC-53)를 그대로 쓴다 |
| 사용자 도구 | AI를 호출한 사용자의 `Authorization: Bearer <토큰>`을 그대로 전달받는다. 기존 `ContentAuthenticationFilter`(Core 검증)가 만든 회원 UUID·운영자 권한을 owner로 Service에 넘긴다. 토큰이 없으면 도구 오류(인증 필요)다 |
| 신뢰 경계 | 회원 ID는 검증된 토큰에서만 얻는다. 도구 인자로 회원 ID를 받지 않으며 모델이 준 작품·세계관 ID는 Service의 소유권 검사를 거친다 |
| CSRF | 브라우저 쿠키가 아닌 Bearer 서비스 간 호출이라 `/mcp` 체인에서만 끈다. 기존 `/api/v1/**` CSRF는 그대로다 |
| 오류 | Service 예외는 성공으로 바꾸지 않고 도구 오류(`isError`)로 반환한다. 기존 HTTP 상태·코드·`detail`을 메시지에 담는다. 입력·원고 본문을 오류·로그에 넣지 않는다 |

## 도구 목록

이름은 `<영역>_<동작>`이다. 각 도구는 표의 기존 API와 같은 Service 함수·입력 DTO·응답 DTO를 쓴다(공개=인증 없음).

### 작품

| 도구 | 기존 API |
|---|---|
| `work_list_mine` | `GET /api/v1/works` |
| `work_create` | `POST /api/v1/works` |
| `work_read` | `GET /api/v1/works/{id}` |
| `work_update` | `PUT /api/v1/works/{id}` |
| `work_delete` | `DELETE /api/v1/works/{id}` |
| `work_stop_fork_publication` | `DELETE /api/v1/works/{id}/fork-publication` |
| `work_history` | `GET /api/v1/works/{id}/history` |
| `work_update_policy` | `PUT /api/v1/works/{id}/policy` |
| `work_public_list` (공개) | `GET /api/v1/public/works` |
| `work_public_ranking` (공개) | `GET /api/v1/public/works/ranking` |
| `work_public_rankings` (공개) | `GET /api/v1/public/works/rankings` |
| `work_public_read` (공개) | `GET /api/v1/public/works/{id}` |
| `work_link_world_studio` | `PUT /api/v1/works/{id}/world-studio` |
| `work_public_world_cards` (공개) | `GET /api/v1/public/works/{id}/world-cards` |
| `work_inherited_world` | `GET /api/v1/works/{id}/inherited-world` |
| `work_notice_public_list` (공개) | `GET /api/v1/public/works/{id}/notices` |
| `work_notice_create` | `POST /api/v1/works/{id}/notices` |
| `work_notice_update` | `PUT /api/v1/works/{id}/notices/{noticeId}` |
| `work_notice_delete` | `DELETE /api/v1/works/{id}/notices/{noticeId}` |
| `work_fork_create` | `POST /api/v1/works/{id}/forks` |
| `work_fork_world_change` | `POST /api/v1/works/{id}/world/changes` |
| `work_context_read` | `GET /api/v1/works/{id}/context` (선택 `includeSettings=false`면 설정을 빼고 예산에서도 뺀다. REST 쿼리도 같다, #602) |
| `work_context_public_read` (공개) | `GET /api/v1/public/works/{id}/context` |
| `work_manuscript_read` | MCP 전용(REST 없음). `work_context_read`와 같은 작가 권한·기준 회차 검사로, 기준 회차 이하 발행 회차 `[{number, versionId, title, body}]`를 번호 순으로 돌려준다. 작성 중 초안과 공개 변형은 없다 |
| `work_proposal_create` | `POST /api/v1/works/{id}/proposals` |
| `work_proposal_accept` | `POST /api/v1/works/{id}/proposals/{pid}/accept` |
| `story_plan_list` | `GET /api/v1/works/{workId}/story-plans` |
| `story_plan_read` | `GET /api/v1/works/{workId}/story-plans/{id}` |
| `story_plan_create` | `POST /api/v1/works/{workId}/story-plans` |
| `story_plan_update` | `PUT /api/v1/works/{workId}/story-plans/{id}` |
| `story_plan_delete` | `DELETE /api/v1/works/{workId}/story-plans/{id}` |

### 회차

| 도구 | 기존 API |
|---|---|
| `episode_list` | `GET /api/v1/works/{id}/episodes` |
| `episode_create` | `POST /api/v1/works/{id}/episodes` |
| `episode_read` | `GET /api/v1/works/{id}/episodes/{number}` |
| `episode_update_draft` | `PUT /api/v1/works/{id}/episodes/{number}/draft` |
| `episode_order_scope` | `GET /api/v1/works/{id}/episodes/{number}/order-scope` |
| `episode_delete_draft` | `DELETE /api/v1/works/{id}/episodes/{number}/draft` |
| `episode_delete` | `DELETE /api/v1/works/{id}/episodes/{number}` |
| `episode_world_basis_read` | `GET /api/v1/works/{id}/episodes/{number}/world-basis` |
| `episode_world_basis_choose` | `PUT /api/v1/works/{id}/episodes/{number}/world-basis` |
| `episode_version_save` | `POST /api/v1/works/{id}/episodes/{number}/versions` |
| `episode_version_restore` | `POST /api/v1/works/{id}/episodes/{number}/restore` |
| `episode_save_current_draft` | `PUT /api/v1/works/{id}/draft` |
| `episode_publish` | `POST /api/v1/works/{id}/episodes/{number}/publish` |
| `episode_update_visibility` | `PUT /api/v1/works/{id}/episodes/{number}/visibility` |
| `episode_publish_current` | `POST /api/v1/works/{id}/publish` |
| `episode_schedule_list` | `GET …/episodes/{number}/publication-schedules` |
| `episode_schedule_create` | `POST …/episodes/{number}/publication-schedules` |
| `episode_schedule_update` | `PUT …/publication-schedules/{scheduleId}` |
| `episode_schedule_cancel` | `DELETE …/publication-schedules/{scheduleId}` |

### 세계관

| 도구 | 기존 API |
|---|---|
| `work_world_read` | `GET /api/v1/works/{id}/world` |
| `work_world_public_read` (공개) | `GET /api/v1/public/works/{id}/world` |
| `work_setting_draft` | `PUT /api/v1/works/{id}/settings/{sid}/draft` |
| `work_setting_commit` | `POST /api/v1/works/{id}/settings/{sid}/commit` |
| `work_setting_revert` | `POST /api/v1/works/{id}/settings/{sid}/revert` |
| `world_checkpoint_create` | `POST /api/v1/works/{id}/world/checkpoints` |
| `world_checkpoint_list` | `GET /api/v1/works/{id}/world/checkpoints` |
| `world_checkpoint_read` | `GET /api/v1/works/{id}/world/checkpoints/{checkpointId}` |
| `world_studio_list` | `GET /api/v1/world-studios` |
| `world_studio_create` | `POST /api/v1/world-studios` |
| `world_studio_read` | `GET /api/v1/world-studios/{id}` |
| `world_studio_edit_draft` | `PUT /api/v1/world-studios/{id}/draft` |
| `world_studio_save_revision` | `POST /api/v1/world-studios/{id}/revisions` |
| `world_studio_update_publication` | `PUT /api/v1/world-studios/{id}/publication` |
| `world_studio_revisions` | `GET /api/v1/world-studios/{id}/revisions` |
| `world_studio_revision_read` | `GET /api/v1/world-studios/{id}/revisions/{revisionId}` |
| `world_studio_public_list` (공개) | `GET /api/v1/public/world-studios` |
| `world_studio_public_read` (공개) | `GET /api/v1/public/world-studios/{id}` |
| `world_studio_public_card_search` (공개) | `GET /api/v1/public/world-studios/cards` |
| `world_analysis_create` | `POST /api/v1/world-studios/{worldId}/analyses` |
| `world_analysis_list` | `GET /api/v1/world-studios/{worldId}/analyses` |
| `world_analysis_read` | `GET …/analyses/{analysisId}` |
| `world_analysis_candidates` | `GET …/analyses/{analysisId}/candidates` |
| `world_analysis_decide` | `POST …/candidates/{candidateId}/decisions` |
| `world_analysis_apply` | `POST …/analyses/{analysisId}/applications` |
| `world_analysis_application_read` | `GET …/applications/{applicationId}` |

`world_studio_read`·`world_studio_edit_draft`는 선택 인자 `episode`(관계의 회차 시점, 1 이상, 생략하면 최신 회차, [DEC-51](worldstudio-independent-schema.md#회차별-관계--dec-51))를 받는다. `world_studio_read`는 HTTP `?episode=`처럼 문자열로 받아 값 오류를 422로 낸다. 설정(카드) 삭제는 `episode`를 생략한 편집에서만 허용되며 지정하면 422다. `world_studio_edit_draft`는 선택 인자 `relationshipEpisodes`(관계 id → 그 관계의 'N화부터', 1 이상의 정수, [DEC-54 2단계](worldstudio-independent-schema.md#관계별-회차--dec-54-2단계))도 받아 준 관계를 `episode`가 아니라 그 회차에 기록하고(안 준 관계·삭제·종료는 `episode`), 모르는 id·삭제하는 관계·1 미만이거나 정수가 아닌 값(소수·문자열)은 422다(값은 정수 JSON 값만 정수로 읽는다). `world_studio_read` 응답은 `relationshipEpisodes`(관계 id → 그 시점 관계가 시작된 회차)를 더한다.

`world_studio_public_card_search`는 인증 없이 `q`로 보이는 카드의 제목·별칭·태그(본문 제외)를 검색하고 선택 `page`·`size`를 포함해 REST와 같은 결과를 준다. `q` 누락·공백과 값 오류는 422다. `world_studio_public_read`는 선택 `cardIds`에 쉼표로 이은 카드 UUID 1~50개를 받아 공개 상세에서 해당 카드와 양 끝이 남은 관계만 돌려준다(보이지 않거나 없는 ID는 생략, 미지정이면 전체, 값 오류는 422). 내부에서는 전체 상세를 읽고 응답만 줄인다(#599).

초안 편집의 카드·관계 `semanticMetadata`는 허용 최상위 키와 키별 형식만 받고 어기면 422 `WORLD_INPUT_INVALID`이며 detail에 카드/관계 id와 키 이름이 나온다(고정 문구가 아닌 유일한 입력 오류, [계약](worldstudio-independent-schema.md#초안-semanticmetadata-계약-541)). 카드·관계는 부분 수정이 아니라 통째로 덮어쓰므로 기존 것을 고칠 때는 읽은 `semanticMetadata`의 허용 키(`studio`·`preprocessing`·`manuscriptBuild`·관계 `evidence` 포함)는 그대로 두고 바꿀 필드만 고쳐 돌려보내며(허용하지 않는 옛 키는 빼고 보낸다) 새 카드·관계에는 그 키를 만들지 않는다. 도구 설명은 동작·함정(통째 덮어쓰기·`replace`·`name`·`description` 필수·`expectedDraftRevision`)을, `world_studio_edit_draft`의 `request` 설명은 입력 칸의 필드 사전(길이 제한·허용 키·관계 읽는 법·본문 링크)을 싣고, 허용 키가 바뀌면 `WorldStudioMcpToolsTest`가 설명과의 어긋남을 막는다.

ai-service는 `world_studio_edit_draft`의 요청 `key`를 세계관 id와 요청 본문(key 제외)에서 정한다(정렬한 JSON의 sha256 앞 32자, #900). Content는 미완료 저장을 같은 key·같은 `expectedDraftRevision`의 재시도만 받고 다르면 503 `WORLD_INCOMPLETE`로 거절하므로, 같은 입력이 같은 키를 쓰게 하고 5xx·호출 불가는 같은 요청으로 한 번만 다시 보낸다(409·422 같은 4xx는 다시 보내지 않고, 재시도가 4xx로 거절되면(그 사이 초안이 바뀌는 등) 그 거절을, 다시 5xx면 첫 오류를 올린다).

공개·이어받기 도구(`work_public_world_cards`·`work_inherited_world`·`world_studio_public_read`·`world_studio_public_list`)는 화면과 같은 Service 함수라 DEC-53의 카드 집합(유효 공개 회차 ≤ 기준 회차)·관계 시점·본문 링크 치환을 그대로 따른다([공개 세계관 계약](public-world-contract.md#카드-공개-기준-일원화--dec-53)). 다만 카드 `cardType`은 AI가 아는 기본 8종으로 바꿔 준다(운영이 더한 카테고리는 `other`, [계약](content-operator-management-contract.md#ai로-보낼-때)). 공개 상세·독자 설정 위키 도구(`world_studio_public_read`·`work_public_world_cards`)의 관계마다 `history`(기준 회차까지의 변화 `{episode, label, body}`, 기준 회차 뒤와 끝점이 달랐던 옛 연결은 담지 않음)가 있고 `work_inherited_world`에는 없다. `world_studio_read`·`world_studio_edit_draft`는 작가 범위(초안 전체)라 작가 전용 카드와 본문 링크 id를 그대로 주고받으며(카드 `cardType`만 예외다: AI가 아는 유형은 기본 8종뿐이라 운영이 더한 카테고리는 초안·확정 버전 응답에서도 `other`로 바뀌어 나가고, 그 카드를 AI가 다시 저장하면 `other`로 저장된다, [계약](content-operator-management-contract.md#ai로-보낼-때)), 모델에 넘기기 전에 링크를 글자로 벗기는 일은 AI 쪽 입력 경계가 한다(ai-service `world_snapshot`·`world_review` 채팅 경로). 「동일 인물」(`category: identity`)을 새로 쓰거나 바꾸거나 끝내는 `world_studio_edit_draft`는 `episode`를 지정해야 한다(새로 쓰거나 바꾸는 관계는 그 관계의 `relationshipEpisodes` 값으로 대신할 수 있다)([규칙](worldstudio-independent-schema.md#동일-인물-관계--dec-53)).

## 변경 알림

내용·설정을 바꾸는 쓰기 도구는 성공한 뒤 도구를 부른 회원에게 알림 사건(`content.mcp.world-changed`·`content.mcp.work-changed`)을 남긴다. 대상 도구 목록과 화면 새로고침은 [MCP 변경 알림 계약](mcp-change-notice-contract.md)이다.

## 오류 형식

- 도구 오류 텍스트는 첫 줄 `HTTP <상태>[ <코드>]`, 둘째 줄 detail이다. `ContentFailure`·`CoreAuthException`·WorldStudio 예외는 기존 HTTP API와 같은 상태·코드로 옮기고, 그 밖의 예외는 내용 없이 `HTTP 500`이다.
- Controller의 `@Valid` 검사는 도구에서 `validated()`로 같은 422를 낸다. UUID 형식 오류는 400이다.
- `world_analysis_create`는 실행 상태 `failed`를 502, `unknown`을 503 도구 오류로 낸다(HTTP API가 본문과 함께 같은 상태로 답하는 경우). `world_analysis_apply`의 `failed`·`unknown`은 503이다.
- 본문 없는 성공(204)은 Spring AI 기본 완료 문구(`Done`)다. `Location`·`Retry-After` 같은 응답 헤더는 전달하지 않는다.

## 집필 AI 연결

ai-service `app/content_mcp/`가 `openai-agents`의 `MCPServerStreamableHttp`로 `{CONTENT_SERVICE_BASE_URL}/mcp`를 호출한다.

| 항목 | 계약 |
|---|---|
| 호출 시점 | 집필 AI 대화에서 Writing & Editing 결과나 World `enrich` 제안(#546)을 작가가 resume으로 승인했을 때만. 승인 전·거절·대화 밖 요청은 호출하지 않는다. 예외(#554, DEC-59): 메인 에이전트가 읽기 도구 6개(`world_studio_read`·`episode_read`·`episode_list`·`work_read`·`story_plan_list`·`story_plan_read`)는 승인 없이, 쓰기 도구 4개(`world_studio_edit_draft`·`work_update`·`story_plan_create`·`story_plan_update`)는 작가가 승인(`HumanInTheLoopMiddleware`)한 뒤 직접 호출한다. 작품 id는 대상 작품과 같아야 하고 `world_studio_edit_draft`는 항상 `replace=false`로 보낸 카드만 읽은 카드 위에 덮어 쓴다. 계획의 `position`은 `story_plan_update`에서는 늘 빼고, `story_plan_create`에서는 장면 생성(`kind`가 `scene`)일 때만 남긴다(Content 규칙). 모델이 `story_plan_read` 결과를 옮긴 값이라 플롯·kind 없는 요청에는 받지 않고 장면 순번은 삭제로 빈자리가 있어 이동 위치가 아니다(#774). 메인 에이전트는 MCP로 장면 순서를 옮기지 않는다. `story_plan_create`의 장면 `position`이 그 회차(읽을 수 있는 장면, 회차를 연결하지 않은 장면은 그런 장면끼리) 장면 수보다 크면 Content가 422이므로 `story_plan_list`로 수를 읽어 초과일 때만 `position`을 빼 맨 뒤에 붙이고(범위 안·0은 그대로, 읽기가 실패하면 쓰기 단계 실패), 장면 생성 결과에는 Content가 0부터 센 `position`과 함께 1부터 센 순서 `order`를 모델에 알려 작가에게 `order`로 답하게 한다(#917). |
| 도구 | Writing: `episode_read`(최신 초안·revision) → `episode_update_draft`. World `enrich`: `world_studio_read` → `world_studio_edit_draft`(고친 카드만, `replace=false`, 제안 때 읽은 revision이 다르면 409로 쓰지 않음). 버전 저장·발행·삭제 등 그 밖의 도구는 부르지 않는다 |
| 대상 | Content `WritingAiService`가 새 턴에 보낸 `target {workId, episode}`(episode는 요청의 `targetEpisode`, 없으면 근거 `episode`. 근거 회차가 다르면 `baseEpisode`를 더하지만 반영에는 쓰지 않는다). 모델이 만든 ID는 쓰지 않는다 |
| 토큰 | Content가 작가의 `Authorization`을 AI에 `X-User-Authorization`으로 넘기고, AI는 그 요청의 MCP 호출에만 쓴다. 그래프 상태·체크포인트·추적에 넣지 않는다. resume 요청마다 새 토큰을 쓴다 |
| 반영 | Text는 기존 초안 뒤에 잇고, Patch는 선택 문장이 초안에 정확히 한 번 있을 때만 바꾼다(없거나 여러 곳이면 쓰지 않고 409) |
| 오류 | 도구 오류의 401·403·404·409·422는 Content detail 그대로, 그 밖은 502(작가에게는 고정 문구만 보이고, 원래 상태·코드(`HTTP 503 RELATIONSHIP_WRITE_INCOMPLETE` 등, detail·HTTP 형식이 아닌 오류 글은 모델 인자를 되풀이할 수 있어 빼고)는 AI 로그와 추적의 현재 관측 metadata `contentError`에 남긴다, #874), 연결 실패는 503으로 Writing 단계를 실패시킨다 |

## 한계

- JSON 타입이 틀린 인자처럼 도구 함수에 들어오기 전 실패는 Spring AI 기본 오류 문구로 나가며 HTTP 상태 줄이 없고, 호출자가 보낸 값 조각이 되돌아갈 수 있다(입력 스키마 검증이 먼저 막는 경우가 대부분).

- 사용자 권한 그대로 정본을 바꾸므로 삭제·발행도 즉시 반영된다. 화면 확인 단계는 두지 않는다(시연 범위).
- 사용자 토큰이 AI 작업 중 만료되면 도구가 인증 오류를 낸다. 갱신은 호출 측(ai-service) 몫이다. 회차 원고 전처리(DEC-50)의 백그라운드 적재 인증과 사건·기억·회차별 상태 적재 도구는 [전처리 계약](manuscript-preprocessing-contract.md#전처리-mcp-도구-content-jobid-인증)의 `jobId` 인증 도구로 정했다(미구현).
- 기존 API가 바뀌면 같은 작업에서 도구도 맞춘다.
