# STORYFORK 문서 안내

[메인 README](../README.md)로 돌아가기

메인 README는 프로젝트 소개·기능·아키텍처·AI 흐름·화면을 요약합니다. 이 목록은 `docs/`의 문서를 목적별로 묶고, **현재 기준 문서**와 **작성 시점 기록**을 구분합니다.
문서끼리 충돌하면 [결정 기록](design/decisions.md)과 [서비스 구조(DEC-41)](design/service-boundaries.md)를 우선합니다. 기능별 완료 여부는 [개발 기능표](feature-roadmap.md)가 기준입니다.

## 1. 기획·산출물

| 문서 | 확인할 내용 |
|---|---|
| [산출물 안내](deliverables/README.md) | 제출 문서 전체 목록과 버전, 중간·최종발표 자료, 시연 영상 링크 |
| [기획서](<deliverables/SKN34-final-4Team_기획서.pdf>) | 기획 기준 v2.0(원본 [plan/index.html](deliverables/plan/index.html)): 문제 정의, 사용자, 핵심 기능, 비용·권리 방향 |
| [요구사항 정의서](<deliverables/SKN34-final-4Team_요구사항정의서.xlsx>) · [기능 ID 색인](requirements.md) | 원본 요구사항과 Markdown으로 옮긴 기능 ID 색인 |
| [시스템 구성도](<deliverables/SKN34-final-4Team_시스템 구성도.pdf>) · [AI 시스템 아키텍처](<deliverables/SKN34-final-4Team_AI 시스템 아키텍처.pdf>) · [DB 설계문서](<deliverables/SKN34-final-4Team_DB설계문서.pdf>) | 제출용 시스템·AI·데이터 설계 |
| [LLM 연동 웹 애플리케이션](<deliverables/SKN34-final-4Team_LLM연동웹애플리케이션.pdf>) | 실제 화면 기준 기능 설명(원본 [llm-web-app/index.html](deliverables/llm-web-app/index.html)) |

## 2. 설계·결정 — 현재 기준

| 문서 | 확인할 내용 |
|---|---|
| [결정 기록](design/decisions.md) | DEC-01~64 아키텍처·정책 결정과 우선순위 |
| [서비스 구조(DEC-41)](design/service-boundaries.md) | Core·Content·Operations·AI 네 서비스의 책임·데이터·실행 구조 |
| [MVP 설계](design/design.md) | MVP 포함·제외 범위, 저장 방향 |
| [아키텍처](architecture.md) | 서비스별 코드 흐름, 저장·보안 경계 |
| [서비스별 설계](design/services/core-service.md) | [Core](design/services/core-service.md) · [AI](design/services/ai-service.md) · [Frontend](design/services/web.md) · [인프라](design/services/infrastructure.md) |
| [콘텐츠 서비스 이관 계약](design/content-service-migration-contract.md) | Core → Content 이관 범위, 인증 연동, 마이그레이션 소유 |

### 2.1 업무별 계약

`design/`의 `*-contract.md`는 기능 하나의 API·규칙·한계를 정한 정본입니다. 자주 찾는 계약은 다음과 같습니다.

| 영역 | 계약 |
|---|---|
| 세계관·관계 | [WorldStudio 스키마·회차별 관계(DEC-51)](design/worldstudio-independent-schema.md) · [공개 세계관(DEC-45·46·53·54)](design/public-world-contract.md) · [설정집 AI 검토](design/world-review-contract.md) |
| 원고·회차 | [원고 기본 서식(DEC-48)](design/manuscript-format-contract.md) · [가져오기·내보내기](design/manuscript-import-export-contract.md) · [회차 원고 전처리(DEC-50)](design/manuscript-preprocessing-contract.md) · [최초 구축 저장](design/initial-build-storage-contract.md) |
| Fork | [Fork 준비](design/fork-preparation-contract.md) · [Fork 관리](design/fork-management-contract.md) · [Fork 정합성](design/fork-integrity-contract.md) |
| 집필 AI | [Content MCP(DEC-49)](design/content-mcp-contract.md) · [인물 시뮬레이션·NovelBrain](design/character-simulation-contract.md) · [AI 자율 연재](design/ai-serial-contract.md) · [이미지 생성](design/image-generation-contract.md) · [집필 계획 패널](design/writing-plan-panel-contract.md) |
| 독자·피드백 | [회차 댓글](design/episode-comment-contract.md) · [제보·수정 제안](design/feedback-report-suggestion-contract.md) · [독서 관리](design/reading-management-contract.md) · [검색·랭킹](design/work-search-ranking-contract.md) · [작품 소식](design/work-notice-contract.md) |
| 크레딧 | [크레딧 장부](design/credit-ledger-contract.md) · [크레딧 내부 API](design/credit-internal-api.md) |
| 운영 | [LLMOps(DEC-55)](design/operations-llmops-contract.md) · [AI 파이프라인 화면(DEC-58)](design/operations-ai-pipeline-contract.md) · [퍼널·크레딧·작업 실행(DEC-57)](design/operations-funnel-credit-contract.md) · [신고·회원·관리자](design/operations-member-report-contract.md) · [장르(DEC-56)](design/genre-management-contract.md) · [공지](design/operations-notice-contract.md) · [이벤트](design/operations-event-contract.md) · [문의](design/operations-support-inquiry-contract.md) |

## 3. 집필 AI·평가

| 문서 | 확인할 내용 |
|---|---|
| [집필 AI 실행 아키텍처](writing-ai-architecture/02-ai-architecture.md) | Decision Guard·메인 에이전트·업무 Agent·HITL·재시도 구조 |
| [업무 에이전트와 시뮬레이션 설계](writing-ai-architecture/03-rag-simulation-design.md) · [검색 계약](writing-ai-architecture/07-retrieval-contract-and-mocks.md) · [실행 사례](writing-ai-architecture/09-execution-scenarios.md) | 에이전트별 입력·출력, RAG 검색 계약, 실행 순서 |
| [NovelBrain 한눈에 보기](evaluation/novelbrain-overview.md) · [평가 상세](evaluation/novelbrain.md) · [재측정(12-05)](evaluation/novelbrain-remeasure-2026-12-05.md) | 세계관 기억 검색의 시점 필터·검색 성능 |
| [검색 품질 평가](evaluation/retrieval.md) · [작가 검색 보고서](evaluation/novelbrain-writer-search-report.md) · [해리 포터 검색 비교](evaluation/novelbrain-hp-search.md) | 고정 세계관 검색 지표(DEC-63·64 근거) |
| [원문 기반 시뮬레이션 평가](evaluation/simulation-original.md) · [v2](evaluation/simulation-v2.md) · [v3](evaluation/simulation-v3.md) · [v4 시험](evaluation/simulation-v4-draft-parallel.md) · [속도·품질 성적표](evaluation/simulation.md) | 인물 시뮬레이션 버전별 품질·속도·비용 |
| [추출 평가 세트](evaluation/extraction-set.md) · [통합 평가](evaluation/pipeline-eval.md) · [프롬프트 자동 개선](evaluation/prompt-optimization.md) | 전처리 추출, 원문 → 세계관 → 시뮬레이션 통합, GEPA |

## 4. 유스케이스·화면·데이터

| 문서 | 확인할 내용 |
|---|---|
| [유스케이스](usecase.md) · [유스케이스 명세](usecase-spec/README.md) | 액터, UC 목록, UC별 기본·대체·예외 흐름 |
| [보조 다이어그램](diagrams/README.md) · [UI 프로토타입 대응](prototype-alignment.md) | 활동·클래스·시퀀스·상태 다이어그램, 프로토타입 대응 |
| [ERD 문서 목차](design/erd/README.md) · [콘텐츠 저장 구조와 ERD 대응](content-erd-migration.md) | 논리 ERD 후보와 현행 물리 테이블 대응 |
| [알림 사건 계약](notification-event-contract.md) | RabbitMQ 알림 사건 형식과 Core 소비 규칙, 모바일 브리지 메시지 |

## 5. 개발·실행·검증

| 문서 | 확인할 내용 |
|---|---|
| [개발 기능표](feature-roadmap.md) | 기능별 완료 여부(✅ = PR 병합 + `Required CI` 성공)와 관련 이슈·PR |
| [개발·실행·검증 안내](development.md) | Compose·네이티브 실행, 포트, 로컬 단위 테스트, CI 구성, 에이전트 훅 |
| [인프라 안내](../infrastructure/README.md) | Compose 구성, 서버별 변수, 시연 서버(AWS), CI → CD |
| [콘텐츠 통합 안내](content-integration.md) | `/content` 작업실 범위, 인증, AI 문맥 한도 |
| [WorldStudio V1 배포 계약](deployment/worldstudio-v1-rollout.md) | develop CD 실행 조건과 승인 경계 |
| 검증 기록 | [댓글 분석 최종 모델](verification/comment-feedback-final.md) · [원고 전처리 #673](verification/issue-673-preprocessing.md) · [집필실 편집·저장](verification/studio-editing-save-2026-11-18.md) · [#374 화면](verification/issue-374-ui.md) · [두 경로 QA](verification/two-path-qa/README.md) |

## 6. 조사

| 문서 | 확인할 내용 |
|---|---|
| [작가 도구 조사·온보딩](research/writer-tools/README.md) | Novelcrafter·Sudowrite·스토라이즈 비교와 시연 안내 |
| [펜시브 기능 조사](research/pensiv/README.md) | 기능·블로그 제공 주장, STORYFORK 적용 제안과 출처 |

## 7. 작성 시점 기록

당시 작업의 범위·검증을 보존한 문서입니다. 현재 기준으로 사용하지 않으며 `develop` 브랜치에만 둡니다(`main`에는 현재 기준 문서만 남김).

| 문서 | 확인할 내용 |
|---|---|
| [이슈 #34](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/issue-34-review.md) · [#50](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/issue-50-alignment.md) · [#72](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/issue-72-review.md) · [#84](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/issue-84-content-boundaries.md) | 초기 콘텐츠 구현·리뷰·책임 분리 기록 |
| [PR #86 차이](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/design/worldstudio-independent-schema-pr86-delta.md) · [PR #98 JPA 검증](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/design/worldstudio-jpa-verification.md) · [WorldStudio 후속 재평가(11-09)](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/worldstudio-followup-status-20261109.md) · [발표 UI 감사](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/worldstudio-presentation-ui-audit.md) | WorldStudio 초기 설계·검증 기록 |
| [회차 삭제 정책 초안](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/episode-deletion-policy-draft.md) | 정책 확정 전 이슈 초안(현행은 DEC-42) |
| [집필 AI 개발 출발점](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/writing-ai-architecture/01-current-system-analysis.md) · [에이전트 개편 제안(미채택)](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/writing-ai-architecture/08-agent-consolidation-proposal.md) | 집필 AI 설계 이력 |
| [초기 세계관 AI 전처리 v1](design/initial-world-preprocessing/README.md) | 전처리 초기 계약·fixture(현행은 DEC-50 계약) |
| [이전 설계: KAG](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/design/archive/kag-design/design.md) · [RDB MVP](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/design/archive/rdb-mvp/design.md) · [WorldStudio 콘텐츠 확장안](https://github.com/SKNETWORKS-FAMILY-AICAMP/SKN34-FINAL-4TEAM/blob/develop/docs/archive/worldstudio-content-extension/README.md) | 현재 설계 이전의 아키텍처안·폐기안 |
