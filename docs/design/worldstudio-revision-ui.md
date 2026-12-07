# WorldStudio 확정 버전 UI — 8단계

## 한눈에 보기

세계관 초안 저장·AI 승인·초안 반영과 별개인 **명시적 확정**(불변 버전 생성) 화면 동작과 과거 버전 조회·복원을 정한다.
확정 요청은 key를 localStorage에 보존해 같은 요청으로만 복구하고, 서버 상세·목록·최신 초안을 확인한 뒤에만 완료로 표시한다.

| 항목 | 내용 |
|---|---|
| 목적 | 세계관 카드·설정의 불변 확정 버전 생성·조회 화면 |
| 소유 서비스 | Frontend(WorldStudio) → Content 공개 API |
| 주요 API/저장소 | `POST revisions`, `GET revisions`(목록), `GET revisions/{id}`, `PUT draft` · localStorage(계정/세계관별 요청 기록) · Web Locks |
| 핵심 규칙 | 확정 ≠ 공개·발행 · 409/422는 명확한 거절이라 요청 정리, 통신 실패/503은 같은 key 재사용 · 미저장 입력·미확인 AI 요청이 있으면 확정 제한 · 과거 버전은 `relationshipStatus=not_recorded`만 허용 |
| 관련 DEC | [카드 되돌리기 규칙](worldstudio-independent-schema.md#확정-버전으로-카드-되돌리기와-세계관-삭제-2026-11-17) |
| 미구현/범위 밖 | 과거 버전의 관계 복원, Neo4j 이력, Fork·MCP |

```mermaid
flowchart LR
  A["초안 저장<br/>PUT draft"] --> B["AI 승인<br/>decisions"] --> C["초안 반영<br/>applications"] --> D["명시적 확정<br/>POST revisions"] --> E["작품 발행"]
```

각 단계는 별개 요청이며 앞 단계가 뒤 단계를 자동 실행하지 않는다.

## 기준과 의존성

GET revisions 목록 계약/DTO/repository query를 사용한다. 기존 POST revisions, GET revisions/{id}, 6-B application 보호는 유지한다.

## 동작

초안 저장(PUT draft), AI 승인(decisions), 초안 반영(applications), 명시적 확정(POST revisions), 작품 발행은 별개다. 확정은 세계관 카드/설정의 불변 버전을 생성하며 공개·발행하지 않는다. 같은 내용의 반복 확정도 사용자가 새 요청으로 실행하면 새 버전이다.

POST 요청은 expectedDraftRevision/key다. 계정/세계관별로 localStorage에 전송 전에 보존한다. 통신 실패/503에서 같은 key/입력을 재사용하며 재조회/재로그인 뒤에도 유지한다. POST 응답, 버전 상세, 최신 초안의 currentRevisionId/draftRevision, 버전 목록을 확인한 뒤 완료로 표시하고 요청 기록을 정리한다. 409/422 확정 거절은 PG save transaction이 완료되지 않은 명확한 거절이므로 기존 요청을 정리하고 최신 상태 확인 뒤 새 요청을 허용한다. 일반 draft 저장의 미확인 충돌 처리는 변경하지 않는다.

미저장 입력 또는 미확인 AI 요청이 있으면 새 확정을 제한하고 서버의 미완료 application 보호도 그대로 유지한다. 중복 클릭은 ViewModel 요청 ref, 탭 간 동시 전송은 기존 Web Locks로 차단한다. 화면 전환 시 요청을 취소하고 늦은 응답을 무시한다. 확정 뒤 초안 재조회와 AI 검토 화면 재진입 조회로 stale 상태를 확인한다.

## 과거 버전

목록은 revisionNo 내림차순이다. 상세는 saved card의 title/body/aliases/tags를 읽기 전용으로 표시한다. relationships=null/relationshipStatus=not_recorded만 허용하며 현재 Neo4j 관계를 합성하지 않는다. 복원: 연 버전의 `이 버전으로 초안 되돌리기`가 카드만 초안으로 되돌린다(관계·이름·새 확정 버전은 그대로, [규칙](worldstudio-independent-schema.md#확정-버전으로-카드-되돌리기와-세계관-삭제-2026-11-17)). UUID/hash/draftRevision을 작가 기본 화면에 노출하지 않는다.

## 검증 및 한계

TDD HTTP 저장소의 미구현 메서드 실패 후 구현, 저장 응답 유실·재생성·키 보존·과거 관계 거부·stale 409 단위 검사. React 통합은 명시적 확정/초안 저장 분리, 미저장 차단, 재조회 실패 시 미확인 유지. 격리 HTTP 시스템에 AI 적용 후 최초 확정/같은 key 재전송/초안 수정/두 번째 확정/과거 버전 불변/재로그인/목록·상세/stale 검증을 추가한다.

실제 개발 DB·유료 모델·Neo4j 이력·Fork·MCP는 제외한다(복원은 위 절대로 동작한다).

## 확정 재조회 경합 보완

동일 key/입력의 POST 응답으로 원래 revisionId를 먼저 확인한다. 그 ID의 서버 상세와 세계관별 목록, 최신 초안의 draftRevision/currentRevisionId를 대조한다. 원래 확정본과 현재 포인터의 버전이 모두 목록에 존재하고 후속 버전이 확인되면 **저장 완료, 이후 새 버전이 생성됨**으로 구분한다. 목록만 보고 임의 버전을 요청 성공으로 인정하지 않는다.

이 상태에서는 원래 localStorage 요청 기록을 유지한다. 작가가 **결과 확인 후 계속 작성**을 누르면 새 POST 없이 상세·목록·최신 초안을 다시 조회한다. 미저장 입력/미확인 AI 요청이 없고 원래 key/입력이 그대로일 때만 해당 계정/세계관의 요청 기록을 정리한다. 이후 새 확정은 별도 버튼으로 명시적으로 시작한다. 최신 초안 재조회 외 원문·관계·AI 검토 상태를 쓰지 않는다.

확인 실패는 미확인 상태로 남기며 같은 key/입력으로만 복구한다. 새로고침·재로그인 뒤에는 저장된 요청을 같은 요청 확인 버튼으로 재검증한다. 다른 탭이 요청을 이미 정리한 경우 복구 버튼이 자동 새 요청을 만들지 않는다. 기존 POST 잠금 외 계정/세계관별 UI Web Lock으로 POST→조회→기록 정리 및 명시적 확인 전체를 직렬화한다. 잠금을 획득하지 못하면 재시도 안내를 제공한다. 비동기 조회 전후 key/입력을 비교하고 화면 이탈/계정 변경 시 늦은 응답을 폐기한다. 같은 화면의 중복 클릭도 기존 요청 ref로 차단한다.

핵심 조건: 후속 버전 존재와 저장 미확인을 구분하고, 명시적 확인 전에는 기록을 유지하며, 확인 시 서버를 재조회하고 새 POST를 보내지 않는다.
