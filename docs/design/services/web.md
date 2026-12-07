# Frontend 설계 (현재 실행 모듈: `web`)

[메인 README](../../../README.md) · [문서 목록](../../README.md)

Frontend는 작가·독자·관리자가 쓰는 전체 웹 화면입니다(작가 도구는 그 하위 기능). React·TypeScript·Vite로 Clean Architecture·MVVM을 따르고, 단일 공개 진입점의 `/api`로 Core·Content·운영의 공개 API만 호출합니다.
구현 규칙은 [Frontend 지침](../../../frontend/AGENTS.md#구조와-의존성)을 따릅니다.

## 한눈에 보기

| 경로 | 화면 | 주 API |
|---|---|---|
| `/`, `/search`, `/rank`, `/ifs`, `/tag/:tag?` | 홈·검색·랭킹·포크 소설 모아보기·태그 | Content 공개 |
| `/work/:id`, `/work/:id/wiki`, `/read/:id/:n?` | 작품 상세·독자 설정 위키·회차 열람 | Content |
| `/worlds`, `/worlds/:id`, `/worlds/:id/cards/:cardId` | 공개 세계관·카드 | Content 공개 |
| `/login`, `/me/signup`, `/auth/*`, `/me/:sub?` | 로그인·가입·인증·복구·계정 | Core |
| `/lib`, `/content`, `/studio/:id`, `/worldstudio/:worldId?`, `/import` | 서재·작품 관리·집필실·세계관 관리·원고 가져오기 | Content(+AI는 Content 경유) |
| `/fork/:id`, `/forked/:id`, `/writing-policy` | Fork 시작·완료·집필 정책 확인 | Content |
| `/notifications`, `/inbox`, `/reports` | 알림함·독자 피드백함·내 신고 | Core·Content·운영 |
| `/admin` | 관리자 화면(대시보드·회원·신고·콘텐츠·공지·이벤트·크레딧·LLMOps·작업 감시) | 운영 |
| `/chat` | 캐릭터챗 | 미구현(실서버는 준비 중 안내, `mockup` 모드만 데모) |
| `/status` | Core·AI 연결 상태 | Core Health |

![서버 집필실: 왼쪽 회차·버전 그래프, 가운데 지금 초안과 반영 후를 나란히 보이는 집필 AI 제안('초안에 반영'·'반영하지 않기'), 오른쪽 AI 채팅](../../deliverables/llm-web-app/assets/studio-ai-proposal.jpg)

## 구조

```mermaid
flowchart LR
    View["View"] --> VM["ViewModel · Hook"]
    VM --> UC["UseCase<br/>domain"]
    UC --> Repo["Repository 구현<br/>data"]
    Repo --> API["/api<br/>nginx · Vite 프록시"]
    DI["app/di · Awilix"] -.-> UC
    DI -.-> Repo
    Store["Redux Toolkit"] <--> VM
```

- 의존 방향은 `Presentation → Domain ← Data`입니다. View에서 Repository를 직접 부르지 않습니다.
- 연결 상태 화면만 `View → Hook → DI 외부 함수 → Fetch·Zod` 경로이며, Health Fetch는 20초 제한을 씁니다.
- 화면 전용 상태는 Hook, 로그인 사용자처럼 화면 사이에 유지할 상태는 Redux Toolkit에 둡니다. 같은 상태를 중복 보관하지 않고 늦은 응답·중복 전송·이탈 취소를 처리합니다.
- 화면이 없는 기능의 폴더·UseCase·Redux 상태를 미리 만들지 않습니다.
- 주요 라이브러리: React 19, TypeScript 6, Vite 8, React Router, Redux Toolkit, Awilix, Zod 4, Tailwind CSS 4, Toast UI Editor 3(DEC-48), `react-force-graph-2d`.

## API·보안 경계

- 브라우저는 `/api`만 호출합니다. 경로별 대상(Core·Content·운영)은 [공개 라우팅](../service-boundaries.md#공개-라우팅)에 있고, 엔드포인트 범주는 [Core 제공 API](core-service.md#제공-api)와 각 서비스 계약을 봅니다.
- AI Service·Neo4j·DB·외부 모델은 직접 호출하지 않습니다. 집필 AI는 Content API를 거칩니다.
- access token은 메모리 Bearer, refresh token은 HttpOnly 쿠키이며 변경 요청에 CSRF 토큰을 붙입니다.
- `VITE_*`와 브라우저 번들에 키·미공개 원고를 넣지 않습니다. 버튼 숨김은 서버 권한 검사를 대체하지 않습니다.
- 알림 SSE(`/api/v1/me/notifications/stream`)는 같은 계정의 보이는 탭 중 `navigator.locks`로 고른 대표 탭 하나만 엽니다. 받은 신호는 `BroadcastChannel`로 다른 탭에 나눕니다(#964).
  - 숨긴 탭은 연결하지 않습니다. 대표 탭이 숨겨지거나 닫히면 보이는 다른 탭이 이어받고, 다시 보이면 숨긴 동안 온 알림을 다시 조회합니다.
  - 두 기능 중 하나라도 없는 브라우저는 탭마다 연결합니다.

## 화면 상태 규칙

| 대상 | 규칙 |
|---|---|
| AI 작업 | 제안 도착·실패·취소와 작가의 승인·실제 버전 생성·관계 반영을 구분해 표시합니다. 반영이 불확실한 결과를 성공으로 보이지 않습니다 |
| 운영 조치 | 운영 결정을 실제 제한 적용 성공으로 표시하지 않습니다. 회원 인증·정산은 Core, 콘텐츠 인가·발행은 Content, 운영 결정은 운영 응답을 따릅니다 |
| 저장 | 설정 초안 자동저장은 같은 초안을 덮어쓰고, 저장 버튼·되돌리기는 새 버전입니다(DEC-40). 저장은 공개·발행이 아닙니다 |
| 실패 | 로딩·실패·완료는 실제 API 결과와 일치시키며 실패를 성공 fallback으로 숨기지 않습니다 |
| LLMOps | 관리자 화면(`data`·`llm`·`jobs` 탭)이 운영 API로 Langfuse 데이터를 보입니다(DEC-55, [계약](../operations-llmops-contract.md)) |

## 사용자 흐름

| 영역 | 사용자가 하는 일 | 경계 |
|---|---|---|
| 작가 설정집 | 세계관 카드(고정 카테고리 하나·자유 태그), 카드당 이미지 최대 10개·참고 URL, 카드 공개 'N화부터 공개' 또는 '작가 전용' | 기본은 작가 전용. 과거 이미지 복원은 보장하지 않음(DEC-39·40·53) |
| 작가 집필 | 플롯·장면 계획 → 원고 초안·저장 버전·발행 | 플롯의 예정 사건을 확정 관계로 표시하지 않음. 체크포인트 = 발행본(DEC-43) |
| 작가 AI 도움 | 요청할 때만 집필 AI 채팅·인물 시뮬레이션·설정 추출을 실행하고 승인 카드로 반영 | 직접 집필에 AI는 필수가 아님 |
| 독자 열람·Fork | 발행 회차를 읽고 원작을 Fork해 이어 씀. 세계관은 원작을 따르다가 `내 세계관으로 만들어 수정하기`로 독립 | 독립 후 원본 변경 알림·반영은 범위 밖(DEC-34). 원작 옆 AI 채팅은 미구현(DEC-29) |
| 독자 피드백 | 댓글·제보·수정 제안을 남기고 작가가 확인 | 발행본과 미발행 초안, 인물별 인지를 구분 |

- 설정의 게시판 방식은 항목별 문서를 쓰고 분류한다는 뜻이며 설정집에 댓글·좋아요를 더하지 않습니다.
- 서버 집필실(`/studio/{UUID}`)의 3단 화면·본문 편집기·공개 분량 규칙·버전 그래프·기본/고급 전환은 [UC-10 U13](../../usecase-spec/UC-10.md#서버-집필실-화면-구성--u13-2026-11-11-사용자-결정)을 따릅니다.

## 모바일 앱

`mobile/`(Expo·React Native)은 웹을 전체 화면 WebView로 보이는 셸입니다. 앱이 직접 하는 일은 알림과 하단 탭(홈·탐색·내 서재·알림·내 정보)뿐이고, 로그인·독서·집필은 웹 화면 그대로입니다.

- 웹은 앱 안(`window.ReactNativeWebView`가 있을 때)에서 알림 목록 첫 쪽을 읽을 때마다 `postMessage`로 앱에 알립니다. 앱은 새로 생긴 읽지 않은 알림만 로컬 알림으로 띄웁니다.
- Android는 FCM 기기 토큰을 Core에 등록해 원격 푸시를 받습니다. iOS는 원격 푸시 없이 앱을 켜 둔 동안만 알림이 옵니다.
- 세부는 [모바일 README](../../../mobile/README.md)와 [브리지 메시지 형식](../../notification-event-contract.md#모바일-앱-webview-브리지-메시지)을 봅니다.
