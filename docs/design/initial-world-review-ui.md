# 초기 세계관 후보 검토 UI — 7단계

## 한눈에 보기

초기 세계관 후보를 검토·반영하는 Frontend 화면 동작이다. 설정집 화면의 `AI 검토` 시트에서 분석 요청, 후보 승인·거절·보류·수정, 승인 후보 일괄 반영을 한다.
요청은 key를 localStorage에 보존해 같은 요청으로만 복구하고, 서버 receipt와 초안 재조회가 끝난 뒤에만 완료를 알린다.

| 항목 | 내용 |
|---|---|
| 목적 | 분석 후보 검토·초안 반영 화면(7단계) |
| 소유 서비스 | Frontend → Content 공개 API(목업 모드에서는 분석·검토·반영 비활성) |
| 주요 API/저장소 | `analyses`·`decisions`·`applications` API · `HttpWorldStudioRepository`(부분 studio + preprocessing DTO) · localStorage(계정+세계관별 key/path/payload) · Web Locks |
| 핵심 규칙 | 저장된 초안만 분석 · edit 후 별도 승인 필요 · held/rejected/pending은 반영 불가 · `replace:true` 저장에도 preprocessing metadata 보존 · 409/422·분석 종료 상태는 요청 기록 정리 |
| 관련 DEC | [후보 검토 6-A](initial-world-candidate-review.md), [반영 6-B](initial-world-approved-application.md), [설정집 AI 검토](world-review-contract.md) |
| 미구현/범위 밖 | 예약 취소 API, 다른 장치·브라우저 데이터 삭제 후 복구 |

![설정집 화면의 AI 검토 시트: 위는 설정집 검토, 아래는 AI 후보 검토와 AI 분석 요청 버튼](../deliverables/llm-web-app/assets/world-ai-review.jpg)

## 7-A 저장 호환성

HttpWorldStudioRepository는 기존 완전한 studio DTO와 6-B의 엄격히 검증한 부분 studio + preprocessing DTO를 구분한다. 부분 DTO는 카드/관계의 정본 필드를 사용하여 화면 모델을 구성한다. fact/goal/plan은 fact, conjecture는 claim, rule/event는 해당 의미 유형, relation은 관계로 표현하며 전부 메모로 변환하지 않는다. 목표/계획의 세부 유형은 preprocessing에 유지한다.

serverMetadata는 서버에서 받은 의미 정보와 근거의 보존용이다. replace:true 저장 시 화면의 studio만 갱신하고 preprocessing 및 추가 metadata는 보존한다. authorEdit의 화면 원문 수정은 기존처럼 근거를 비우며 preprocessing은 최초 적용의 출처 이력이다. 현재 원문의 새 근거로 표시하지 않는다.

관계 category/direction/polarity/endpoints는 서버 필드에서 복원한다. 기존 관계는 기존 predicate를 유지한다. 대칭 감정 관계는 대칭·감정 predicate로 조회/재저장하고, 방향별 감정 편집 패널에서는 읽기 전용으로 표시한다. 방향을 임의로 바꾸거나 구조 관계로 변환하지 않는다.

## 검증

단위 테스트는 DTO 파싱, 전체 저장 및 재조회 후 원래 provenance/근거/식별자/순번/semanticType 보존과 기존 카드/관계 회귀를 검사한다.

## 7-B 검토·반영 화면

실제 모드만 Content 공개 API를 사용하며 목업에서는 분석/검토/반영을 비활성화한다. 저장된 초안만 분석하고 미저장 세계관/관계 입력이 있으면 분석·반영을 막는다.

후보의 현재 상태는 가장 큰 decisionSequence로 계산한다. edit는 author_revision 및 빈 evidence로 보내며 별도 approve가 필요하다. held/rejected/pending은 적용 선택 불가다. 원래 AI 제안/근거와 작가 수정본을 구분하고 UUID/hash/revision은 기본 화면에 표시하지 않는다.

요청 전 계정 ID+세계관 ID로 구분한 localStorage에 key/path/payload를 보존한다. 이 기록에는 작성한 후보 수정문이 포함될 수 있다. 응답 결과/다른 계정 분석을 로컬에서 복원해 표시하지 않으며 서버 소유권 조회를 먼저 거친다. 저장소 기록 실패 시 전송하지 않는다. 로그아웃 후 동일 계정 재로그인에서는 같은 요청 복구만 제공한다. 브라우저 데이터 삭제/다른 장치에서는 이 복구 기록이 없으며 예약 취소 API를 가장하지 않는다. 서버가 명시적으로 409/422를 반환한 요청은 새 변경을 위해 정리한다. 분석 응답이 completed/failed/unknown으로 확정된 요청도 정리한다. failed/unknown은 서버가 같은 key로 재실행하지 않는 종료 상태라 기록을 남기면 그 세계관을 다시 분석할 수 없으므로, 새 분석은 작가가 명시적으로 시작할 때만 새 key로 보낸다. 분석 running, 반영(application) unknown, 통신 실패, 분석 상태 본문이 없는 503(`ANALYSIS_STORAGE_UNCONFIRMED` 등)은 기존대로 보존한다. Web Locks와 화면 요청 ref로 중복 클릭·다른 탭의 동시 전송을 차단한다.

반영 applied 응답만으로 성공 문구를 내지 않는다. GET receipt와 서버 초안 재조회가 모두 끝난 뒤 요청 기록을 제거하고 완료를 안내하며, 확정 버전은 별도 작업이므로 ‘확정 버전 남기기’(설정집 화면·설정 편집 화면의 버전 탭)에서 따로 남길 수 있다고 함께 알린다. 조회 실패 시 같은 application 요청을 유지한다. 일부 반영으로 조회가 실패한 세계관도 분석 영역의 같은 요청 복구를 제공한다. 분석 중은 자동 새 key 호출 없이 같은 요청으로 명시적 결과 확인을 제공한다. 분석 unknown은 실행·비용 여부를 확인할 수 없다고 안내하고, 같은 요청 확인이나 자동 재호출 없이 작가가 ‘AI 분석 다시 요청’으로 직접 새 분석을 시작하게 한다. 반영 unknown은 기존대로 같은 요청 확인을 제공한다.

검증: 저장소 대역 단위(키·payload 보존, 재생성, 타 계정 격리, 보존 실패, 분석 failed/unknown 기록 정리와 분석 상태 없는 503 보존), UseCase 단위(최신 승인 순번·stale·보류/거절·author_revision), React 통합(서버 receipt+재조회 후 완료, 재조회 실패 시 성공 금지).

## 브라우저 QA (7-C 확인, 2026-11-11)

- 완료 안내 전 재조회에서 receipt의 생성 ID와 revision이 존재하는지 확인한다.
- 일반 세계관 이름 수정 → `replace:true` 재저장 뒤에도 기존 인물·적용 카드와 goal/author_revision/analysisId/candidateId/decisionSequence/evidence=[]가 유지된다.

## 7-D 후보 검토 화면 개편 (2026-11-12)

기능·API·승인 규칙·같은 요청 복구는 7-B와 같다.

- 진입: 세계관 설정집 화면(`/worldstudio/:id`)의 `AI 검토` 버튼(이름의 `후보 N`이 대기 수)이 시트를 열고, 후보 검토는 시트 맨 위 설정집 AI 검토([계약](world-review-contract.md)) 아래 절이다(`?tab=analysis` 주소도 이 시트를 연다). N은 최신 분석에서 아직 끝나지 않은 후보 수이고 화면이 열릴 때 분석 목록을 한 번 읽어 센다(데모는 저장한 후보의 대기 수). 세계관을 읽지 못한 오류 화면에서는 같은 요청 복구를 위해 같은 내용을 시트 없이 보인다.
- 위: 상태 필터 칩 `검토 대기 N · 승인 N · 거절 N`(기본 검토 대기)과 `결과 새로 확인`·`AI 분석 다시 요청`. 보류한 후보는 아직 끝나지 않은 검토라 '검토 대기'에 들고 카드에 '보류'로 표시한다(`hold` 요청과 상태는 그대로이고 카드 버튼으로 남는다).
- 후보는 카드 목록이다: 분류 칩·이름·내용(3줄)·'AI가 제안한 내용/작가가 수정한 내용', 원래 AI 제안·원문 근거는 `근거 보기`, 하단 `승인`·`거절`·`보류`(보조 스타일)·`내용 수정`(수정은 폼을 열고 저장하면 검토 대기로 돌아가 다시 승인해야 한다). 승인·거절·보류하면 다음 후보(뒤가 없으면 앞 후보, 승인·거절로 모두 처리했으면 안내, 하나뿐인 보류는 그 카드)로 초점이 가고, 저장하는 사이 사용자가 옮긴 초점은 뺏지 않는다.
- 승인한 후보가 있으면 목록 위의 고정 바 `승인한 후보 N개 초안에 반영`이 승인한 후보(이미 반영한 것 제외) 전부를 한 번에 반영한다. 작성 중인 입력이 있거나 원본이 바뀌었으면 잠근다.
- 분석이 없으면 설명 한 줄과 `AI 분석 요청`만 보인다. 저장하지 않은 세계관(저장 버전 0)이거나 작성 중인 입력이 있으면 잠그고 '먼저 세계관을 저장하세요'로 알린다. 로딩·실패·미확인·복구 상태는 가짜 성공 없이 그대로 보인다.
