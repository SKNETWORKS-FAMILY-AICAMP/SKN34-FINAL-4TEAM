# STORYFORK 보안 감사 결과

2차 감사(2026-12-05) 결과에 감사 뒤의 수정과 검증 결과, 남은 위험을 반영한 최종판이다(2026-12-06). 세 가지 기준으로 항목별 점검을 한 결과와 확인한 통제, 고친 것, 남은 위험을 담았다. 이 문서는 세 기준으로 점검한 결과이고, 기준을 충족했다는 선언이나 제3자 심사 결과가 아니다.

## 1. 요약

| 항목 | 내용 |
|---|---|
| 일자 | 감사 2026-12-05(1차와 2차 모두). 수정 PR 병합 2026-12-05 13:10 UTC(PR #1123)와 16:16 UTC(PR #1125). 이 문서의 최종 반영 2026-12-06 |
| 방법 | cloudflare/security-audit-skill(커밋 `c1c8a8c`) 전체 감사, 프로필 standard. 2차는 1차의 원장과 기록을 사전 근거로 쓰는 범위 한정 추가 실행이다. 정찰 → 커버리지 원장 기반 사냥 7회 → 후보별 독립 검증 → `findings.json` → 레코드별 독립 재검증 → 보고 순서로 했다 |
| 모델 | 조율 Claude Fable 5.2, 하위 에이전트 Claude Opus 5.5 54회와 Claude Sonnet 5.5 25회. 에이전트 호출 79회(상한 80회) |
| 감사 범위 | 커밋 `7ae3e599c`(감사 시작 시점의 origin/develop, Core 모듈 이름이 core-service로 바뀐 뒤)의 frontend, backend의 Core·Content·Operations·AI 서비스, infrastructure, .github/workflows, mobile |
| 2차가 직접 본 것 | 커버리지 단위 196개 가운데 99개: 1차 뒤에 소스가 바뀐 단위, 1차 기록 18건 전부, 1차가 배정하지 않은 공격 분류와 표면의 조합, 비평가가 추가한 단위. 나머지 97개는 1차가 같은 소스에서 닫은 단위라 다시 보지 않았다 |
| 점검 기준 | OWASP Top 10:2025, OWASP Top 10 for LLM Applications 2025, KISA·행정안전부 구현단계 보안약점 49개 항목(4절) |
| 결과 | 감사 기록은 확정 6건(높음 1, 중간 3, 낮음 2), 검증 필요 15건, 기각 1건이다. 최종 상태는 수정됨 18건(확정 5건 SA-02\~SA-06, 검증 필요 13건 NV-02\~NV-09와 NV-11\~NV-15), 위험 수용 1건(SA-01, 10절), 코드 밖 남은 위험 2건(NV-01, NV-10, 12절)이다. 수정은 PR #1123(병합 커밋 `f1001b8a3`)과 PR #1125(병합 커밋 `7abbd7a03`)로 develop에 들어갔다(11절). 1차와 비교하면 2차에서 확정 1건(SA-06)과 검증 필요 3건(NV-13, NV-14, NV-15)이 늘었다 |
| 수정률 | 코드로 확인할 수 있는 확정·검증 필요 건 18건 가운데 18건 수정(100%). 분모 규칙: 기각 1건을 뺀 감사 기록 21건에서 위험 수용 1건(SA-01)과 코드 밖 운영 설정 2건(NV-01, NV-10)을 빼고 따로 적는다. 빼지 않고 세면 21건 가운데 18건(85.7%)이다. 수정됨은 감사가 적은 경로를 코드로 막고 테스트로 확인했다는 뜻이고, 수정 뒤에 남는 한계는 12절에 있다 |
| 기준별 점수 | 통제 있음(적용+부분)은 OWASP Top 10:2025가 10/10 = 100.0%, OWASP LLM Top 10 2025가 10/10 = 100.0%, KISA 49개가 41/41 = 100.0%다. 세 기준 모두 통제가 빠진 항목(미적용)이 없다. 통제 있음은 문제 없음이 아니다. 부분 판정 항목(10개, 7개, 17개)에는 남은 위험이 연결돼 있다. 가중 점수(부분 0.5)는 50.0%, 65.0%, 79.3%이고 엄격 점수(적용만)는 0/10, 3/10, 24/41이다. 계산 규칙과 계산 근거, 바뀐 과정은 4.2와 4.3 |
| 위험 수용(범위 제외) | 시연용 샘플 데이터(SA-01: 공개된 비밀번호를 쓰는 시드 운영자 계정과 샘플 회원 계정). 팀 결정(2026-12-05)에 따라 평가 범위와 점수 계산에서 뺐고 운영 배포 때 제거할 예정이다. 위치는 10절 |
| 수정 완료 | SA-02, SA-03, SA-04는 PR #1123(이슈 #1122), SA-05, SA-06, NV-02\~NV-09, NV-11\~NV-15는 PR #1125(이슈 #1124). 두 PR 모두 CI 전체 실행이 성공했고 홈랩 E2E로 확인했다. NV-02만 E2E로 재현하지 못해 단위·통합 테스트로 확인했다. 수정 내용과 검증 결과는 11절 |
| 남은 위험 | 코드 밖 운영 설정(NV-01, NV-10, 요청 제한의 집계 단위, OpenAI 예산, 버킷 쿼터, JVM 힙), 수정된 건에 남은 한계, 운영 하드닝 34개 항목. 12절 |
| 보안 이슈 해결률 | GitHub의 보안 관련 이슈·PR 39건 가운데 36건 해결(92.3%). 집계 조건은 6절 |
| 산출물 | `~/security-audit-skill/SKN34-FINAL-4TEAM/run-2`의 REPORT.md, FINDINGS-DETAIL.md, NEEDS-VALIDATION.md, findings.json, coverage-ledger.json, run-metadata.json. 스킬 검증기 두 개 모두 PASS(findings 22건, 커버리지 단위 196개). 산출물은 감사 대상 커밋 기준 그대로이고 감사 뒤의 수정은 이 문서에만 반영했다. 발표 재료는 `SECURITY-PPT.md` |

읽기 전에 알아야 할 것:

- 감사는 아무것도 실행하지 않았다. OS 샌드박스가 없어 대상 코드의 빌드·테스트·서버 실행을 하지 않았고 서버에 접속하지 않았다. 그래서 감사의 "확정"은 소스·설정·커밋된 데이터만으로 결정적으로 성립하는 경우이고 실행으로 재현한 것이 아니다. 실행 관찰이나 배포 사실이 있어야 정해지는 것은 "검증 필요"로 두고 심각도를 주지 않았다.
- 수정과 그 검증은 감사와 별도의 작업이다. 검증 필요 13건은 수정 작업에서 코드로 확인한 뒤 고쳤다. 이 문서를 고치면서 직접 확인한 것은 PR·이슈·병합 커밋의 상태와 CI 실행 결과(GitHub 기록), 현재 develop 소스의 수정 위치다. 단위 테스트 건수와 홈랩 E2E 관측값, 측정값은 PR 본문에 적힌 결과를 옮긴 것이고 다시 실행하지 않았다.
- 2차는 부분 점검이다. 1차가 같은 소스에서 닫은 97개 단위는 다시 사냥하지 않았다. 1차의 확정·검증 필요·기각 기록 18건은 모두 새 검증자가 현재 소스로 다시 판정했다.
- 기준별 판정과 점수는 소스 판독과 감사자의 분류에 근거한다. 점수는 항목에 통제가 있는지와 남은 건이 연결됐는지를 세는 값이고, 서비스의 안전 수준을 보장하는 값이 아니다. "통제 있음"은 적용과 부분을 합친 값이다. 부분에는 남은 위험이 연결돼 있으므로 문제가 없는 항목의 비율이 아니다.
- SA-01(공개된 비밀번호를 쓰는 시드 운영자 계정과 샘플 회원 계정)은 시연용 샘플 데이터다. 팀 결정(2026-12-05)에 따라 평가 범위에서 빼고 10절에 위치만 남겼다. 감사 기록(`findings.json`)에는 확정·높음으로 그대로 있고, 기준별 판정과 점수에는 쓰지 않았다. 빼기 전 값은 4.3에 함께 적었다.
- 수정된 18건은 감사 기록(`findings.json`)에 감사 대상 커밋 기준의 확정·검증 필요로 그대로 있다. 기준별 판정과 점수는 현재 develop(`7abbd7a03`)을 기준으로 다시 계산했고, 이전 단계의 값은 4.3에 함께 적었다.
- 수정은 develop에 병합됐다. 2026-12-06 확인 시점에 main에는 두 PR이 들어가 있지 않다. 시연 서버는 main 이미지를 배포하므로 develop을 main에 병합해 배포해야 서버에 반영된다(7절).
- 파일:줄 인용은 현재 develop(`7abbd7a03`) 기준이다. 스캐너가 보고한 위치(5.1)와 감사 대상 커밋 기준이라고 적은 표(11.4)만 예외다.
- 경로 표기. Core 모듈 경로는 `backend/core-service`다. 기록의 fingerprint 일부는 연속성을 위해 1차 때 이름(`core-api:`)을 그대로 쓴다.
- 저장소에 커밋된 샘플 계정 비밀번호는 위치만 적고 값은 옮기지 않았다. 실제 `.env`는 읽지 않았다.
- 이 문서와 발표 재료 `SECURITY-PPT.md`는 PR #1123에 함께 올렸고, 두 PR이 병합된 뒤 최종 상태로 고쳤다. 감사는 저장소의 코드와 설정을 바꾸지 않았다.

## 2. 확정 취약점

감사가 확정한 6건의 최종 상태다. 확정은 소스·설정·커밋된 데이터만으로 결정적으로 성립한 경우다. 5건은 수정됐고 1건(SA-01)은 위험 수용이다. SA-01부터 SA-05까지는 1차에서 이어받아 2차가 다시 확인했고, SA-06은 2차에서 새로 확정했다. 수정 위치의 파일:줄은 현재 develop 기준이다. 검증 결과의 숫자는 11절, 수정 뒤에 남는 한계는 12절에 있다.

| ID | 심각도 | 감사가 확정한 문제 | 최종 상태 | 수정 내용과 위치 | 확인 방법 |
|---|---|---|---|---|---|
| SA-01 | 높음 | 공개된 비밀번호를 쓰는 시드 운영자 계정과 샘플 회원 계정이 모든 환경에 들어간다 | 위험 수용. 시연용 샘플 데이터라 팀 결정(2026-12-05)으로 평가 범위에서 뺐고 운영 배포 때 제거한다(10절) | 수정하지 않았다. 위치는 10절 | 해당 없음 |
| SA-02 | 중간 | Fork 생성이 운영이 제한한 원작 회차 본문을 Fork 소유자에게 돌려준다 | 수정됨. PR #1123, 커밋 `05012264a` | 상속이면서 제한인 회차의 본문을 Fork 소유자 응답에서 비우고 문맥·검색·요약에서 뺀다(`[content]/episode/domain/RestrictedInherited.kt:4`, `[content]/publication/service/PublicationService.kt:67`, `[content]/episode/service/EpisodeService.kt:184`) | 단위 테스트, CI 전체 실행, 홈랩 E2E |
| SA-03 | 중간 | EPUB 내보내기가 같은 이미지 표식마다 이미지 바이트를 다시 읽어 메모리에 쌓는다 | 수정됨. PR #1123, 커밋 `05012264a` | 이미지 ID마다 한 번만 읽는다(`[content]/manuscript/domain/EpubManuscriptWriter.kt:68`) | 단위 테스트, CI 전체 실행, 홈랩 E2E |
| SA-04 | 중간 | EPUB 원고 가져오기가 회차당 10장 저장 한도를 넘는 이미지까지 모두 전체 디코딩한다 | 수정됨. PR #1123, 커밋 `05012264a` | 회차당 10장까지만 검사와 업로드를 시도한다(`[content]/manuscript/service/ManuscriptImportService.kt:285`) | 단위 테스트, CI 전체 실행, 홈랩 E2E |
| SA-05 | 낮음 | 원작이 삭제된 Fork의 공개 문맥 API가 삭제된 원작의 공개 설정을 계속 돌려준다 | 수정됨. PR #1125, 커밋 `742156753` | 원작을 따르는 Fork의 원작이 삭제됐으면 문맥의 설정 목록을 비운다(`[content]/world/service/WorldService.kt:85`). 같은 파일의 독자 위키와 Fork 독립 경로에 있던 검사와 같은 조건이다(`[content]/world/service/WorldService.kt:61`, `[content]/world/service/WorldService.kt:77`) | 단위 테스트, CI 전체 실행, 홈랩 E2E |
| SA-06 | 낮음 | 익명 가입 API가 409/202 응답 차이로 가입된 이메일 여부를 알려 준다 | 수정됨. PR #1125, 커밋 `79cd4dfdf` | 가입된 주소에도 202로 답한다. 계정·가입 후보·토큰은 만들지 않고 그 주소로 안내 메일만 보낸다(`[core]/auth/service/SignupService.kt:55-62`) | 단위·통합 테스트, CI 전체 실행, 홈랩 E2E |

경로 줄임(`[core]`, `[content]` 등)의 뜻은 4.3 끝에 있다. 감사 때의 위치, 영향, 재현 근거는 11.4의 표에 감사 대상 커밋 기준으로 남겼다. 입력 형태와 전체 추적은 산출물 폴더의 FINDINGS-DETAIL.md에 있다.

## 3. 검증 필요

감사가 검증 필요로 둔 15건의 최종 상태다. 검증 필요는 취약점으로 확정된 것이 아니고, 실행 관찰이나 배포 사실이 있어야 정해지는 건이었다. 13건은 수정 작업에서 코드로 확인한 뒤 고쳤다. 2건(NV-01, NV-10)은 코드 밖 운영 설정에 달려 있어 남은 위험으로 둔다(12절). NV-01부터 NV-12까지는 1차에서 이어받았고 NV-13부터 NV-15까지는 2차에서 나왔다. 수정 위치의 파일:줄은 현재 develop 기준이다. 검증 결과의 숫자는 11절, 수정 뒤에 남는 한계는 12절에 있다.

| ID | 감사가 적은 문제 | 최종 상태 | 수정 내용과 위치(코드 밖 건은 확인한 것과 확인하지 못한 것) | 확인 방법 |
|---|---|---|---|---|
| NV-01 | 시연 서버의 CloudFront→EC2 오리진 구간이 평문 HTTP일 수 있다 | 코드 밖 남은 위험 | 저장소의 코드로 바꿀 수 없는 운영 설정이다. 소스에서 확인한 것: 저장소의 web nginx는 80번 평문만 듣고(`frontend/nginx.conf:14`) prod 오버레이는 HTTPS 인그레스를 제공하지 않는다고 적는다(`infrastructure/docker-compose.prod.yaml:3`). 시연 배포 문서는 CloudFront가 `/api/*`를 EC2 80번으로 보낸다고 적는다(`infrastructure/README.md:156`). 확인하지 못한 것: CloudFront `/api/*` 동작의 오리진 프로토콜 정책, EC2 보안 그룹 80번 인바운드의 허용 출발지(CloudFront를 거치지 않는 직접 접속이 되는지), 호스트 nginx의 443·인증서 설정 | AWS 콘솔과 호스트 nginx 설정 열람이 남았다. 트래픽을 보내지 않는다 |
| NV-02 | 독자 제안 글이 비공개 세계관 초안과 함께 들어가는 자율 연재 회차가 소유자 확인 없이 공개 발행된다 | 수정됨. PR #1125, 커밋 `d692a05e5`, `49d3bfe7f` | 발행 직전에 세계관을 다시 읽어, 그 회차가 나가도 독자에게 안 보이는 카드의 본문이 공백 차이를 무시하고 30자 이상 그대로 원고에 있으면 발행하지 않고 실패로 끝낸다(`[content]/serial/domain/SerialRules.kt:77`, `[content]/serial/service/SerialRunner.kt:180`, `[content]/serial/service/SerialRunner.kt:312`) | 단위·통합 테스트와 CI 전체 실행으로만 확인했다. AI가 비공개 문장을 그대로 옮기는 상황을 실제 모델로 재현할 수 없어 홈랩 E2E는 하지 못했다 |
| NV-03 | 집필 AI·AI 제안 호출이 회원별 속도 제한과 크레딧 예약 없이 운영자 부담 LLM을 부른다 | 수정됨. PR #1125, 커밋 `0e5e63c20` | 집필 AI와 AI 제안 호출을 회원당 동시 3건, 1분 30건으로 제한하고 넘으면 호출을 시작하기 전에 429로 거절한다(`[content]/_common/helper/MemberLimiter.kt:13-14`, `[content]/_common/helper/MemberLimiter.kt:29-30`, `[content]/writingai/service/WritingAiService.kt:52`, `[content]/proposal/service/ProposalService.kt:74`) | 단위 테스트, CI 전체 실행, 홈랩 E2E |
| NV-04 | 이미지 생성 접수가 회원별 한도 없이 공유 동시성 1 큐를 채워 운영자 비용을 쓰고 다른 회원 작업을 만료시킬 수 있다 | 수정됨. PR #1125, 커밋 `a5e292288`, `e087a0099` | 회원의 진행 중 작업이 3건이면 새 접수를 429로 거절한다. 같은 요청 키는 기존 작업을 돌려준다(`[content]/imagegeneration/service/ImageJobService.kt:25`, `[content]/imagegeneration/service/ImageJobService.kt:84-86`) | 단위 테스트, CI 전체 실행, 홈랩 E2E |
| NV-05 | 익명 메일 발송 경로가 SMTP 호출 동안 DB 커넥션과 행 잠금을 붙잡아 Core 커넥션 풀을 고갈시킬 수 있다 | 수정됨. PR #1125, 커밋 `70d42201e`, `c0edbb4fb` | 가입·인증 메일 재발송·비밀번호 찾기가 메일을 먼저 보내고 저장은 그 뒤 짧은 트랜잭션에서 한다. 재발송은 가입 후보가 그대로일 때만 토큰을 바꾼다(`[core]/auth/service/SignupService.kt:63`, `[core]/auth/service/SignupService.kt:93-104`, `[core]/auth/service/ProfileService.kt:115-123`) | 단위·통합 테스트, CI 전체 실행, 홈랩 E2E |
| NV-06 | EPUB XML 전처리의 DOCTYPE 정규식이 작은 압축 파일로 이차 시간 CPU를 소모한다 | 수정됨. PR #1125, 커밋 `dabc9f45d` | 정규식의 문자 클래스에서 `<`를 빼 이차 시간을 없앴다(`[content]/manuscript/domain/EpubManuscript.kt:69`). 128 KiB 입력의 처리 시간이 2,550ms에서 5ms로 줄었다 | 단위 테스트, CI 전체 실행, 홈랩 E2E |
| NV-07 | EPUB spine·img 반복 참조가 고유 파일 기준 한도를 우회해 파싱·이미지 디코딩 작업을 증폭한다 | 수정됨. PR #1125, 커밋 `c9722e4d7`. 이미지 디코딩 부분은 PR #1123의 SA-04 수정 | 반복 참조한 문서 크기의 합계가 200 MiB를 넘으면 미리보기와 확정에서도 파싱 전에 422로 거절한다(`[content]/manuscript/domain/EpubManuscript.kt:49`, `[content]/manuscript/domain/EpubManuscript.kt:119-120`) | 단위 테스트, CI 전체 실행, 홈랩 E2E |
| NV-08 | 집필 AI 스트림 중계가 회원별 동시성 상한 없이 Content 요청 스레드를 최대 3분씩 점유한다 | 수정됨. PR #1125, 커밋 `0e5e63c20` | 스트림 전송과 수정 요청이 NV-03과 같은 회원별 상한을 거친다(`[content]/writingai/controller/WritingAiController.kt:58`, `[content]/writingai/controller/WritingAiController.kt:65`) | 단위 테스트, CI 전체 실행, 홈랩 E2E |
| NV-09 | 익명 공개 작품 목록이 요청마다 전체 작품 테이블을 작품당 여러 질의로 훑는다 | 수정됨. PR #1125, 커밋 `f26277862` | 공개 작품 id를 쿼리 한 번으로 거르고 작품 정보를 id 묶음으로 읽어, 작품 수와 무관하게 SQL 문 수가 같다(`[content]/work/repository/WorkRepository.kt:40`, `[content]/work/service/WorkService.kt:275`, `[content]/publication/service/PublicationService.kt:60`) | 단위·통합 테스트, CI 전체 실행, 홈랩 E2E |
| NV-10 | CD가 레지스트리에 이미 있는 tree 태그 이미지를 출처 확인 없이 브랜치 태그로 승격해 배포한다 | 코드 밖 남은 위험 | GHCR 패키지 권한과 브랜치 보호가 신뢰의 근거라 저장소의 코드만으로 닫히지 않는다. 소스에서 확인한 것: publish 잡이 레지스트리에 이미 있는 `tree-<hash>` 태그를 빌드 없이 브랜치 태그로 다시 붙인다(`.github/workflows/publish-images.yml:75`, `.github/workflows/publish-images.yml:97`). 그 태그의 생산자·digest·서명을 확인하지 않고, 배포 쪽 확인은 이미지 작성자가 넣는 라벨 비교뿐이다. 감사 뒤에 이 워크플로는 main 브랜치와 시연 서버 배포에도 쓰이게 됐다(`.github/workflows/publish-images.yml:21`, `.github/workflows/publish-images.yml:230`). GitHub API로 확인한 것(2026-12-06): develop과 main에 브랜치 보호 규칙과 ruleset이 없고, develop-cd와 production-cd environment에는 배포 브랜치 제한만 있다. 확인하지 못한 것: GHCR 패키지의 쓰기 주체(토큰 권한이 없어 열람하지 못했다) | GHCR 패키지 권한 열람과 브랜치 보호 설정이 남았다 |
| NV-11 | 회원별 객체 저장소 총량 한도가 없고 표지 교체·삭제 객체가 집계 밖에 남는다 | 수정됨. PR #1125, 커밋 `98c9590f5` | 표지를 교체하거나 지우면 커밋 뒤에 이전 객체를 지운다. 설정·카드의 참고 파일은 30개까지다(`[content]/attachment/service/AttachmentService.kt:201`, `[content]/attachment/service/AttachmentService.kt:205`, `[content]/attachment/service/AttachmentService.kt:62-63`). 회원별 바이트 총량 한도는 넣지 않았다(12절) | 단위 테스트, CI 전체 실행, 홈랩 E2E |
| NV-12 | 설정 카드 이미지 업로드가 개수·총량 상한과 정리 경로 없이 공유 객체 저장소에 영구히 쌓인다 | 수정됨. PR #1125, 커밋 `cf4d4e3ad`, `1d35ca071` | 회원이 올린 카드 이미지가 500개면 409로 거절하고, 행을 기록하기 직전에 다시 센다(`[content]/world/service/WorldCardImageService.kt:22`, `[content]/world/service/WorldCardImageService.kt:49`, `[content]/world/service/WorldCardImageService.kt:54-55`). 바이트 총량 한도와 이미지 삭제 경로는 넣지 않았다(12절) | 단위 테스트, CI 전체 실행, 홈랩 E2E |
| NV-13 | 설정 카드 편집기 미리보기가 Toast UI ESM 번들 안의 DOMPurify 2.3.3으로 다른 회원이 쓴 카드 본문 HTML을 정화해 DOM에 넣는다 | 수정됨. PR #1125, 커밋 `be5fc69f7` | 미리보기가 원시 HTML과 이미지 문법을 요소로 만들지 않고 글자로 보여 준다(`frontend/src/presentation/shared/MarkdownEditor.tsx:50-57`, `frontend/src/presentation/shared/MarkdownEditor.tsx:118`). 번들 안의 정화기 버전은 그대로다(12절) | 단위 테스트, CI 전체 실행, 홈랩 E2E |
| NV-14 | Core 익명 인증 경로에 시도 제한이 없어 회원·운영자 비밀번호 온라인 추측과 제3자 메일 반복 발송이 가능하다 | 수정됨. PR #1125, 커밋 `cde152d30`, `8f3a1bc5e` | web nginx가 로그인·가입·인증 메일 재발송·비밀번호 찾기·재설정 요청을 클라이언트 주소별로 분당 30회, burst 10까지만 받고 넘으면 429를 돌려준다(`frontend/nginx.conf:6-11`, `frontend/nginx.conf:32-33`). 계정별 실패 횟수 잠금은 넣지 않았고, 시연 서버에서는 CloudFront 엣지 주소별로 집계된다(12절) | 설정 정적 검사, CI 전체 실행, 홈랩 E2E |
| NV-15 | 푸시 기기 등록 수에 상한이 없어, 푸시를 켠 배포에서 회원 한 명이 알림마다 SNS 호출과 공유 발송 executor 작업을 상한 없이 키울 수 있다 | 수정됨. PR #1125, 커밋 `77ff3eef9`, `1cdecdade` | 회원당 활성 기기를 10개로 묶고, 넘치면 가장 오래된 세션의 기기부터 해제한다(`[core]/notification/service/PushDeviceService.kt:31`, `[core]/notification/service/PushDeviceService.kt:39`, `[core]/notification/service/PushDeviceService.kt:50-54`, `[core]/notification/service/PushDeviceService.kt:84`) | 단위 테스트, CI 전체 실행, 홈랩 E2E |

CI 전체 실행은 서비스별 단위·통합 테스트와 HTTP 시스템 시나리오를 포함한다(11절). 감사 때 적은 진입점과 끝점, 소스에서 확인한 것, 확인하지 못한 것의 표는 이 파일의 이전 판(커밋 `f1001b8a3`)과 산출물 폴더의 NEEDS-VALIDATION.md에 감사 대상 커밋 기준으로 있다.

## 4. 점검 기준과 적용된 통제

세 기준의 항목마다 저장소에 있는 통제와 근거 위치, 남은 위험을 적고 판정을 붙였다. 감사 때의 판정 원자료는 산출물 폴더의 `parent/criteria-judgments.json`에 있고 감사 대상 커밋과 PR #1123까지의 상태를 담고 있다. PR #1125까지 반영한 최종 판정은 이 절의 표가 정본이다.

### 4.1 기준과 출처

| 기준 | 쓴 판과 항목 수 | 출처 | 확인한 것 |
|---|---|---|---|
| OWASP Top 10 | OWASP Top 10:2025, 10개 항목 | [owasp.org/www-project-top-ten](https://owasp.org/www-project-top-ten/), [owasp.org/Top10/2025](https://owasp.org/Top10/2025/) | 프로젝트 페이지가 "The most current released version is the OWASP Top 10 2025"라고 적는다. 2021년판이 아니라 2025년판의 항목 이름을 그대로 옮겼다. |
| OWASP Top 10 for LLM Applications | 2025년판, 10개 항목(LLM01:2025부터 LLM10:2025까지) | [genai.owasp.org/llm-top-10](https://genai.owasp.org/llm-top-10/) | 공식 페이지의 항목 목록을 그대로 옮겼다. |
| KISA·행정안전부 소프트웨어 보안약점 진단가이드(구현단계) | 구현단계 보안약점 제거 기준 49개 항목, 7개 유형 | 행정안전부고시 제2025-1호 「행정기관 및 공공기관 정보시스템 구축·운영 지침」(시행 2025. 1. 2.) 별표 3: [법제처 국가법령정보센터](https://www.law.go.kr/행정규칙/행정기관및공공기관정보시스템구축·운영지침). KISA 「소프트웨어 보안약점 진단가이드」(2021.11 개정): [kisa.or.kr](https://www.kisa.or.kr/2060204/form?postSeq=9) | 고시 별표 3의 본문과 진단가이드 표 2-1 "구현단계 보안약점 제거 기준(총 49개 항목)"을 대조해 항목 이름과 수를 옮겼다. KISA 자료실에 2021.11 개정판보다 새 판은 없었다(2026-12-05 확인). 별표 3 가운데 구현단계 기준만 썼다. |

OWASP 두 기준의 우리말 풀이(괄호 안)는 읽기 편하라고 감사자가 붙인 것이고 공식 번역이 아니다.

### 4.2 판정과 점수 규칙

| 판정 | 뜻 |
|---|---|
| 적용 | 통제가 코드·설정에 있고 파일:줄 근거가 있다. 이 항목에 연결된 열린 건이 없고, 연결된 수정 건에 남은 한계가 없고, 이 항목이 직접 요구하는 통제가 없다는 하드닝 기록도 없다. 같은 경계의 다른 통제가 막고 있어 영향이 확인되지 않은 메모는 판정을 바꾸지 않고 "남은 위험" 칸에만 적는다. |
| 부분 | 통제는 있으나 빈틈이 있다. (가) 코드 밖 운영 설정에 달려 열려 있는 검증 필요 건(NV-01, NV-10)이 이 항목에 연결되거나, (나) 이 항목에 연결된 수정 건에 12절에 적은 한계가 남아 있거나, (다) 이 항목이 직접 요구하는 통제가 없다는 하드닝 기록이 있는 경우다. |
| 미적용 | 통제가 없거나, 이 항목에 주로 연결된 확정 취약점이 열려 있다. 최종 상태에서는 해당하는 항목이 없다. |
| 해당 없음 | 위험 표면이 저장소에 없다. 이유를 한 줄로 적는다. |
| 미점검 | 저장소 밖 설정처럼 근거를 볼 수 없다. |

- 대상 = 전체 − 해당 없음 − 미점검
- 통제 있음 = (적용 + 부분) ÷ 대상. 통제를 코드·설정에서 확인한 항목의 비율이다. 부분에는 남은 위험이 연결돼 있으므로 문제가 없는 항목의 비율이 아니다.
- 가중 점수 = (적용 + 0.5 × 부분) ÷ 대상
- 엄격 점수(적용만) = 적용 ÷ 대상
- 수정된 건은 열린 건으로 세지 않는다. 다만 수정 뒤에 남는 한계가 있으면 그 건이 연결된 항목을 적용이 아니라 부분으로 둔다(나). 그래서 수정만으로 적용이 된 항목은 없다.
- 감사 시점의 규칙: 확정 건 하나가 여러 항목에 걸리면 그 건이 직접 해당하는 항목(주 연결)은 미적용으로, 관련만 있는 항목은 부분으로 두었다. 4.3에 함께 적은 이전 단계의 값은 이 규칙으로 계산한 것이다.
- 시연용 샘플 데이터(SA-01)는 팀 결정(2026-12-05)에 따라 평가 범위에서 뺐다. 어느 항목의 판정에도 쓰지 않았고 10절에 위치만 남겼다. 빼기 전 값은 4.3에 함께 적었다.
- 수정 건(SA-02\~SA-06, NV-02\~NV-09, NV-11\~NV-15)은 병합된 현재 develop 소스에서 수정 위치를 확인한 뒤 열린 건에서 뺐다(11절).
- 저장소 밖 사실에 달린 항목은 미점검으로 빼지 않고 검증 필요 건에 연결해 부분으로 셌다. 그래서 미점검은 0개다. 분모에서 빼면 점수가 올라가기 때문이다.
- 부분의 (다)는 지시받은 규칙 문구보다 엄격하게 잡은 것이다. (다)만으로 부분이 된 항목을 적용으로 세면 점수가 아래 "느슨한 기준" 값이 된다. 이 문서의 가중 점수와 엄격 점수는 엄격한 쪽 판정으로 계산했다.

### 4.3 점수

현재 develop(`7abbd7a03`, PR #1123과 PR #1125 병합 뒤)을 기준으로 다시 계산한 값이다. 이전 단계의 값은 아래 "점수가 바뀐 과정" 표에 있다.

| 기준 | 대상 | 통제 있음(적용+부분) | 가중 점수(부분 0.5) | 엄격 점수(적용만) | 적용 | 부분 | 미적용 | 해당 없음 | 미점검 |
|---|---|---|---|---|---|---|---|---|---|
| OWASP Top 10:2025 | 10 | 10/10 = 100.0% | 5/10 = 50.0% | 0/10 = 0.0% | 0 | 10 | 0 | 0 | 0 |
| OWASP Top 10 for LLM Applications 2025 | 10 | 10/10 = 100.0% | 6.5/10 = 65.0% | 3/10 = 30.0% | 3 | 7 | 0 | 0 | 0 |
| KISA·행정안전부 구현단계 보안약점 49개 | 41 | 41/41 = 100.0% | 32.5/41 = 79.3% | 24/41 = 58.5% | 24 | 17 | 0 | 8 | 0 |

계산 근거. 통제 있음과 통제가 빠진 항목, 부분 판정의 이유다. 이유가 여럿인 항목은 (가), (나), (다) 순서로 앞의 것 하나에만 적었다:

| 기준 | 통제 있음 | 통제가 빠진 항목(미적용) | 적용 | 부분 (가) 코드 밖 건 연결 | 부분 (나) 수정 건의 남은 한계 | 부분 (다) 하드닝 기록만 | 분모에서 뺀 항목(해당 없음) |
|---|---|---|---|---|---|---|---|
| OWASP Top 10:2025 | 10/10 = 100.0% | 없음 | 없음 | A03, A04, A08 | A01, A05, A06, A07, A10 | A02, A09 | 없음 |
| OWASP Top 10 for LLM Applications 2025 | 10/10 = 100.0% | 없음 | LLM04, LLM07, LLM09 | 없음 | LLM01, LLM02, LLM05, LLM06, LLM10 | LLM03, LLM08 | 없음 |
| KISA·행정안전부 구현단계 보안약점 49개 | 41/41 = 100.0% | 없음 | 1, 2, 3, 5, 6, 7, 8, 11, 12, 13, 14, 15, 17, 21, 24, 25, 27, 28, 31, 35, 40, 43, 44, 49번 | 22번, 32번 | 4번, 19번, 33번, 36번 | 18번, 20번, 23번, 26번, 29번, 30번, 34번, 37번, 38번, 39번, 45번 | 9번, 10번, 16번, 41번, 42번, 46번, 47번, 48번 |

점수가 바뀐 과정. 칸의 순서는 통제 있음 · 가중 점수 · 엄격 점수다:

| 기준 | 감사 기록 그대로(SA-01 포함) | 시연용 샘플 데이터 제외(감사 대상 커밋) | PR #1123 반영(SA-02\~SA-04 수정) | PR #1125 반영(현재 develop, 이 문서의 점수) | 바뀐 항목 |
|---|---|---|---|---|---|
| OWASP Top 10:2025 | 7/10 = 70.0% · 35.0% · 0.0% | 7/10 = 70.0% · 35.0% · 0.0% | 8/10 = 80.0% · 40.0% · 0.0% | 10/10 = 100.0% · 50.0% · 0.0% | 샘플 데이터 제외로 바뀐 항목은 없다. PR #1123으로 A10이 미적용에서 부분으로 바뀌었다(SA-03, SA-04 수정). PR #1125로 A01(SA-05 수정)과 A07(SA-06, NV-14 수정)이 미적용에서 부분으로 바뀌었다 |
| OWASP Top 10 for LLM Applications 2025 | 10/10 = 100.0% · 65.0% · 30.0% | 10/10 = 100.0% · 65.0% · 30.0% | 10/10 = 100.0% · 65.0% · 30.0% | 10/10 = 100.0% · 65.0% · 30.0% | 없음. 확정 건이 연결된 항목이 없었다. PR #1125의 수정 건이 연결된 항목(LLM01, LLM02, LLM05, LLM06, LLM10)은 남은 한계 때문에 부분 그대로다 |
| KISA 구현단계 49개 | 37/41 = 90.2% · 74.4% · 58.5% | 39/41 = 95.1% · 76.8% · 58.5% | 39/41 = 95.1% · 76.8% · 58.5% | 41/41 = 100.0% · 79.3% · 58.5% | 샘플 데이터 제외로 23번과 30번이 미적용에서 부분으로 바뀌었다. PR #1123으로 바뀐 항목은 없다. PR #1125로 19번(SA-05 수정)과 33번(NV-14 수정)이 미적용에서 부분으로 바뀌었다 |

KISA 유형별:

| 유형 | 항목 수 | 적용 | 부분 | 미적용 | 해당 없음 |
|---|---|---|---|---|---|
| 입력데이터 검증 및 표현 | 17 | 13 | 1 | 0 | 3 |
| 보안기능 | 16 | 6 | 10 | 0 | 0 |
| 시간 및 상태 | 2 | 1 | 1 | 0 | 0 |
| 에러처리 | 3 | 0 | 3 | 0 | 0 |
| 코드오류 | 5 | 2 | 1 | 0 | 2 |
| 캡슐화 | 4 | 1 | 1 | 0 | 2 |
| API 오용 | 2 | 1 | 0 | 0 | 1 |
| 합계 | 49 | 24 | 17 | 0 | 8 |

느슨한 기준으로 셌을 때(참고). 위 계산 근거 표의 (다) 항목을 적용으로 센 값이다:

| 기준 | 엄격 점수(적용만) | 느슨한 기준 |
|---|---|---|
| OWASP Top 10:2025 | 0/10 = 0.0% | 2/10 = 20.0% |
| OWASP Top 10 for LLM Applications 2025 | 3/10 = 30.0% | 5/10 = 50.0% |
| KISA 구현단계 49개 | 24/41 = 58.5% | 35/41 = 85.4% |

읽는 법:

- 세 지표는 같은 판정을 다르게 센 값이다. 통제 있음은 통제를 확인한 항목 수이고, 가중 점수는 부분을 절반으로 친 값이고, 엄격 점수는 남은 것이 없는 항목만 센 값이다. 통제 있음만 보면 실제보다 좋아 보이고 엄격 점수만 보면 통제가 없는 것처럼 보인다. 발표 재료는 통제 있음을 메인 숫자로 쓰고 가중 점수와 엄격 점수를 표와 각주에 함께 적는다.
- 통제 있음 100%는 대상 항목 모두에서 통제를 코드·설정으로 확인했다는 뜻이다. 문제가 없다는 뜻이 아니다. 부분 판정 항목마다 코드 밖 건, 수정 뒤의 한계, 하드닝 과제 가운데 하나 이상이 남아 있다.
- OWASP 두 기준의 항목은 넓은 범주다. 한 범주에 남은 것이 하나라도 연결되면 적용이 되지 못한다. OWASP Top 10:2025의 엄격 점수 0/10은 통제가 없다는 뜻이 아니고, 남은 것 없이 닫힌 범주가 하나도 없다는 뜻이다. 범주마다 있는 통제는 표의 셋째 칸에 적었다.
- 수정으로 적용이 된 항목은 없다. 적용 수(0, 3, 24)는 감사 때와 같다. 수정 건이 연결된 항목마다 12절에 적은 한계가 남은 건이 하나 이상 있어 부분으로 두었다.
- KISA 항목은 좁은 코딩 약점 단위라 적용 판정이 많다. 자원·비용 한도 계열 건(NV-03부터 NV-09까지, NV-11, NV-12, NV-15)과 자율 연재 설계 건(NV-02), EPUB 확정 2건(SA-03, SA-04)은 KISA 49개 항목에 직접 대응하는 항목이 없다. 그래서 이 건들은 감사 때도 수정 뒤에도 KISA 점수에 반영되지 않는다. KISA 점수만 보면 실제보다 좋아 보일 수 있다.
- KISA 23번과 30번은 SA-01 때문에 미적용이었다. 샘플 데이터를 빼고 다시 보니 범위 안 코드와 주석에서는 위반을 찾지 못했다. 다만 CI·QA용 설정과 `.env.example`에 테스트·예시용 자격 값이 적혀 있고, 커밋 내용에서 비밀값을 찾는 스캐너 단계가 없다(HD-15). 그래서 적용이 아니라 부분으로 두었다.
- 점수는 한 건을 어느 항목에 연결하느냐에 따라 달라진다. 연결과 그 근거는 4.7에 있다.

표의 경로 줄임: `[core]` = `backend/core-service/src/main/kotlin/ai/storyfork/core`, `[content]` = `backend/content-service/src/main/kotlin/ai/storyfork/content`, `[ops]` = `backend/operations-service/src/main/kotlin/ai/storyfork/operations`, `[ai]` = `backend/ai-service/app`. 근거 줄은 현재 develop(`7abbd7a03`) 기준이다. 감사 대상 커밋에서 대조한 근거 가운데 감사 뒤에 바뀐 파일의 줄은 `git diff`의 변경 구간으로 현재 줄을 계산해 옮겼고, 그 줄 자체가 바뀐 곳과 수정 건의 근거는 현재 소스를 읽어 정했다. "저장소 검색"이라고 적은 것은 해당 구문이 없다는 것을 검색으로 확인한 경우다. HD 번호는 8절의 운영 하드닝 항목이다.

### 4.4 OWASP Top 10:2025 (적용 0, 부분 10, 미적용 0)

| 항목 | 판정 | 우리 통제와 근거 파일:줄 | 남은 위험·ID |
|---|---|---|---|
| A01:2025 Broken Access Control<br>(접근 통제 실패) | 부분 | 공개 경로를 뺀 나머지 요청은 기본 거부 (`[core]/auth/config/AuthSecurityConfig.kt:71`, `[content]/auth/config/ContentSecurityConfig.kt:74`, `[core]/auth/config/InternalAuthSecurityConfig.kt:57`)<br>작품 접근은 소유자·공개 여부를 한 곳에서 검사 (`[content]/work/service/WorkAccessService.kt:109`, `[content]/work/service/WorkAccessService.kt:112`)<br>운영 기능은 operator 표시와 기능별 권한 행을 모두 요구 (`[ops]/member/repository/AdminPermissionRepository.kt:24`, `[ops]/member/repository/AdminPermissionRepository.kt:27`)<br>운영자의 Content 열람은 GET·HEAD로 제한 (`[content]/auth/config/ContentAuthenticationFilter.kt:26`)<br>내부 API 경로는 공개 nginx에 프록시가 없음 (`frontend/nginx.conf:217`)<br>상태 변경 요청은 CSRF 토큰을 요구(Bearer 요청 포함) (`[core]/auth/config/AuthSecurityConfig.kt:54`, `[content]/auth/config/ContentSecurityConfig.kt:62`)<br>서버가 부르는 주소는 설정값이고 리다이렉트를 따라가지 않음 (`[content]/_common/helper/RestClientHelper.kt:23`)<br>운영이 제한한 상속 회차의 본문을 Fork 소유자의 작품·회차 응답과 Q&amp;A 범위에서 가림 (`[content]/publication/service/PublicationService.kt:67`, `[content]/episode/service/EpisodeService.kt:184`, `[content]/context/service/QaScopeService.kt:27`)<br>원작이 삭제된 Fork의 공개 문맥은 원작 설정을 돌려주지 않음 (`[content]/world/service/WorldService.kt:85`) | 수정된 Fork 제한 회차 건(SA-02)에 한계가 남았다. 제한된 상속 회차의 본문은 가리지만 작가의 말은 Fork 소유자 응답에 남는다(12절). 서비스 간 토큰을 여러 방향이 함께 쓴다(HD-07). 삭제된 원작의 설정 건(SA-05)은 수정됐다. |
| A02:2025 Security Misconfiguration<br>(보안 설정 오류) | 부분 | 운영 오버레이는 비밀값이 비면 기동 실패 (`infrastructure/docker-compose.prod.yaml:20`)<br>web 컨테이너는 루프백 포트에만 게시, ai-service는 호스트 포트 없음 (`infrastructure/docker-compose.prod.yaml:93`, `infrastructure/docker-compose.yaml:49`)<br>백엔드 이미지 4개는 비루트 사용자로 실행 (`backend/core-service/Dockerfile:40`, `backend/content-service/Dockerfile:21`, `backend/operations-service/Dockerfile:21`, `backend/ai-service/Dockerfile:51`)<br>Boot 기본 사용자 자동 생성을 끔(Core·Operations) (`backend/core-service/src/main/resources/application.properties:2`, `backend/operations-service/src/main/resources/application.properties:3`)<br>XML 파서는 DOCTYPE 선언을 거부 (`[content]/manuscript/domain/EpubManuscript.kt:203`)<br>CORS 허용 출처는 설정한 하나 (`[core]/_common/config/WebCorsConfig.kt:16`) | nginx에 CSP·X-Frame-Options·HSTS·X-Content-Type-Options 헤더가 없다(HD-11). ai-service의 /docs가 켜져 있다(HD-12). Elasticsearch 인증이 꺼져 있다(HD-09). 프런트 이미지는 root로 실행된다(HD-13). |
| A03:2025 Software Supply Chain Failures<br>(소프트웨어 공급망 실패) | 부분 | 의존성은 lockfile 그대로 설치 (`.github/workflows/ci.yml:346`, `frontend/Dockerfile:7`, `backend/ai-service/Dockerfile:16`)<br>CI가 Python lock 일치를 검사 (`.github/workflows/ci.yml:365`)<br>GitHub Actions는 커밋 SHA로 고정, 워크플로 기본 권한은 읽기 (`.github/workflows/ci.yml:54`, `.github/workflows/ci.yml:16`)<br>Gradle wrapper 배포본 체크섬 검증 (`backend/core-service/gradle/wrapper/gradle-wrapper.properties:4`)<br>임베딩 모델 파일을 sha256으로 고정 (`backend/ai-service/Dockerfile:43`) | CD의 tree 태그 승격은 코드 밖 남은 위험이다(NV-10). Dependabot 열린 경보는 감사 때 109건에서 37건(패키지 5개)으로 줄었고 남은 것은 버전을 올리지 않았다(HD-28, 5.3). 편집기에 묶인 DOMPurify 2.3.3은 그대로이고 미리보기 경로만 수정됐다(NV-13, 12절). 이미지 서명·SBOM·다이제스트 고정이 없다(HD-14). Gradle 의존성의 알려진 취약점은 미점검이다(HD-15). |
| A04:2025 Cryptographic Failures<br>(암호화 실패) | 부분 | 비밀번호는 BCrypt로 저장 (`[core]/auth/config/AuthSecurityConfig.kt:30`)<br>JWT는 HS256, 키는 32바이트 이상만 허용, 만료 없는 토큰 거부 (`[core]/auth/service/SessionService.kt:44`, `[core]/auth/config/AuthSecurityConfig.kt:35`, `[core]/auth/config/AuthSecurityConfig.kt:44`)<br>토큰은 SecureRandom 32바이트, 저장은 SHA-256 해시 (`[core]/auth/helper/AuthTokenHelper.kt:13`, `[core]/auth/helper/AuthTokenHelper.kt:14`)<br>서비스 토큰은 상수 시간 비교 (`[core]/auth/service/AuthVerificationService.kt:24`)<br>refresh 쿠키는 HttpOnly·Secure·SameSite=Strict, 운영 설정은 Secure 고정 (`[core]/auth/controller/SessionController.kt:26-27`, `infrastructure/docker-compose.prod.yaml:55`)<br>운영 SMTP는 STARTTLS 필수 (`infrastructure/docker-compose.prod.yaml:51`) | CloudFront에서 EC2 오리진까지가 평문일 수 있다(NV-01, 코드 밖 남은 위험). 저장소의 nginx는 80번만 듣고 TLS 종단은 저장소 밖이라 확인하지 못했다. |
| A05:2025 Injection<br>(인젝션) | 부분 | SQL은 매개변수 바인딩, LIKE 입력은 이스케이프 (`[content]/comment/repository/CommentFeedbackStore.kt:92`, `[core]/auth/service/MemberAdminService.kt:53`)<br>Cypher는 매개변수로 전달 (`[content]/world/relationship/Neo4jRelationshipRepository.kt:153`)<br>하위 프로세스는 tesseract 하나, 고정 인자 배열로 실행(셸 없음) (`[ai]/images/moderation.py:41`)<br>카드 본문은 react-markdown으로 렌더(원시 HTML 미허용), 이미지는 대체 글자만 (`frontend/src/presentation/shared/CardMarkdown.tsx:31`, `frontend/src/presentation/shared/CardMarkdown.tsx:15`)<br>WebView에 넣는 스크립트 값은 JSON.stringify로만 (`mobile/src/WebShell.tsx:47`)<br>편집기 미리보기는 원시 HTML과 이미지 문법을 요소로 만들지 않고 글자로 표시 (`frontend/src/presentation/shared/MarkdownEditor.tsx:50`, `frontend/src/presentation/shared/MarkdownEditor.tsx:118`) | 수정된 편집기 미리보기 건(NV-13)에 한계가 남았다. 번들 안의 DOMPurify 2.3.3은 그대로이고, 미리보기에서 그 정화기에 닿는 것을 편집기가 만든 마크업으로 줄인 것이다(12절). CSP가 없다(HD-11). |
| A06:2025 Insecure Design<br>(안전하지 않은 설계) | 부분 | AI 서비스는 정본 저장소에 직접 접속하지 않고 Content API로만 읽고 씀 (`[ai]/retrieval/service.py:3`, `[ai]/retrieval/service.py:28`)<br>AI의 쓰기 도구 4개는 작가 승인 뒤에만 실행 (`[ai]/orchestration/mcp_tools.py:29`, `[ai]/orchestration/agent.py:346`)<br>자율 연재는 크레딧 예약 뒤 실행하고 검수 실패 시 발행하지 않음 (`[content]/serial/service/SerialRunner.kt:103`, `[content]/serial/service/SerialRunner.kt:268`)<br>업로드는 내용으로 형식을 판정하고 크기·치수를 제한 (`[content]/attachment/helper/AttachmentUploadHelper.kt:45`, `[content]/attachment/helper/AttachmentUploadHelper.kt:70`)<br>자율 연재는 발행 직전에 독자에게 안 보이는 카드 본문이 원고에 그대로 있으면 발행하지 않음 (`[content]/serial/service/SerialRunner.kt:180`)<br>집필 AI·AI 제안은 회원당 동시 3건·분당 30건, 이미지 생성은 회원당 진행 중 3건으로 제한 (`[content]/_common/helper/MemberLimiter.kt:13-14`, `[content]/imagegeneration/service/ImageJobService.kt:85-86`) | 수정된 건에 한계가 남았다(12절). 자율 연재의 발행 전 검사(NV-02)는 30자 이상 그대로 옮긴 문장만 잡고, 독자 제안 글과 비공개 설정을 함께 넣어 소유자 확인 없이 발행하는 흐름은 그대로다. 집필 AI와 AI 제안의 한도(NV-03)는 서비스별로 따로 세어 회원당 동시 6건까지 가능하고 크레딧 예약은 없다. 한도 카운터와 잠금(NV-03, NV-04)은 프로세스 하나 기준이다. |
| A07:2025 Authentication Failures<br>(인증 실패) | 부분 | 로그인은 없는 계정도 더미 해시와 비교하고 이용 제한 회원을 거부 (`[core]/auth/service/SessionService.kt:52`, `[core]/auth/service/SessionService.kt:56`)<br>refresh 토큰은 1회용이고 재사용이 보이면 그 회원의 세션을 모두 폐기 (`[core]/auth/service/SessionService.kt:75-76`)<br>access 토큰은 30분 만료, 브라우저에서는 메모리에만 보관 (`[core]/auth/service/SessionService.kt:43`, `frontend/src/data/api/auth.ts:12`)<br>Content는 요청마다 Core에 토큰 검증을 맡기고 이용 제한 회원은 401 (`[content]/auth/config/ContentAuthenticationFilter.kt:35`, `[core]/auth/service/AuthVerificationService.kt:33`)<br>서비스 토큰은 32자 미만이면 무효 (`[core]/auth/service/AuthVerificationService.kt:23`, `[content]/auth/config/OperationsServiceTokenFilter.kt:22`)<br>가입 API는 가입된 주소에도 같은 202로 답하고 그 주소로 안내 메일만 보냄 (`[core]/auth/service/SignupService.kt:55-62`)<br>web nginx가 로그인·가입·인증 메일 재발송·비밀번호 찾기·재설정 요청을 클라이언트 주소별 분당 30회(burst 10)로 제한하고 넘으면 429 (`frontend/nginx.conf:6-11`, `frontend/nginx.conf:32-33`) | 수정된 건에 한계가 남았다(12절). 요청 제한(NV-14)은 주소별 집계라 계정별 실패 횟수 잠금이 없고, 시연 서버에서는 CloudFront 엣지 주소별로 집계된다. 가입 응답(SA-06)은 같은 202가 됐지만 두 경우의 응답 시간 차이는 측정하지 않았다. access 토큰이 세션에 묶이지 않고(HD-01), 이용 제한이 세션을 폐기하지 않고(HD-02), 이메일 변경에 재인증이 없고(HD-03), 비밀번호 규칙이 길이뿐이다(HD-04). |
| A08:2025 Software or Data Integrity Failures<br>(소프트웨어·데이터 무결성 실패) | 부분 | 이미지 게시는 develop·main의 성공한 CI나 그 브랜치의 수동 실행에서만 시작하고 대상이 그 브랜치의 현재 HEAD인지 확인 (`.github/workflows/publish-images.yml:21`, `.github/workflows/publish-images.yml:40`)<br>배포 잡은 배포 브랜치를 제한한 environment에서 실행 (`.github/workflows/publish-images.yml:113`, `.github/workflows/publish-images.yml:240`)<br>모델 파일 sha256을 빌드와 실행 때 대조 (`backend/ai-service/Dockerfile:43`, `[ai]/story_qa/service.py:35`)<br>이미지 워커 큐는 JSON 직렬화만 허용 (`[ai]/images/worker.py:18`)<br>자동 개선 지시문 후보는 라벨 없이 저장(사람이 승격) (`[ai]/optimization/service.py:183`)<br>댓글 분류 모델은 커밋 SHA로 고정해 내려받고, 저장소에 커밋된 SHA256 목록과 대조한 뒤 스테이징하며, 로딩 직전에 코드에 고정된 해시로 다시 대조 (`backend/ai-service/scripts/prepare_feedback_release.sh:7`, `backend/ai-service/scripts/stage_feedback_models.py:60-61`, `[ai]/comment_feedback/service.py:30-33`) | CD가 레지스트리에 이미 있는 tree 태그 이미지를 출처 확인 없이 승격한다(NV-10, 코드 밖 남은 위험). develop과 main에 브랜치 보호 규칙이 없다(2026-12-06 GitHub API 조회). 이미지 서명·다이제스트 고정(HD-14)과 Gradle 의존성 검증(HD-15)이 없다. 전처리·작업 큐의 직렬화 형식과 체크포인트 역직렬화 모드가 명시돼 있지 않다(HD-26). |
| A09:2025 Security Logging and Alerting Failures<br>(보안 로깅·경보 실패) | 부분 | 운영자의 변경 행위를 삽입 전용 표에 기록 (`[ops]/activity/service/AdminActivityService.kt:27`, `backend/operations-service/src/main/resources/db/migration/operations/V7__admin_activity.sql:1`)<br>로그·추적에 민감 값이 들어가지 않게 함(DB 오류 상세 끔, 예외는 이름만) (`backend/core-service/src/main/resources/application.properties:10`, `[ai]/tracing.py:52`) | 로그인 실패·refresh 토큰 재사용·권한 거부 같은 인증 이벤트를 기록하거나 알리는 코드가 없다(HD-29). 경보 체계는 저장소에 없다. Langfuse 추적에는 질문·원고·답변 본문이 남는다(HD-19). |
| A10:2025 Mishandling of Exceptional Conditions<br>(예외 상황 처리 미흡) | 부분 | AI 경로는 실패하면 닫힘(키·지시문이 없으면 실패, 지시문 조회 실패는 503, 잘린 응답은 실패) (`[ai]/intent/agent.py:136`, `[ai]/tracing.py:173`, `[ai]/agent_runtime.py:185`)<br>입력 크기 한도(업로드 바이트, EPUB 압축 해제 합계, 요청 본문, AI 요청 길이) (`[content]/attachment/helper/AttachmentUploadHelper.kt:31`, `[content]/manuscript/domain/EpubManuscript.kt:168`, `frontend/nginx.conf:68`, `[ai]/orchestration/models.py:39`)<br>반복 상한(턴당 모델 8회, MCP 도구 10회) (`[ai]/orchestration/agent.py:49`, `[ai]/orchestration/mcp_tools.py:24`)<br>EPUB 내보내기는 이미지 ID마다 한 번만 읽고, 가져오기는 회차당 10장까지만 디코딩 (`[content]/manuscript/domain/EpubManuscriptWriter.kt:68`, `[content]/manuscript/service/ManuscriptImportService.kt:285`)<br>EPUB 가져오기는 반복 참조한 문서 크기 합계가 200 MiB를 넘으면 파싱 전에 거절하고, DOCTYPE 전처리 정규식은 이차 시간이 걸리지 않음 (`[content]/manuscript/domain/EpubManuscript.kt:119-120`, `[content]/manuscript/domain/EpubManuscript.kt:69`)<br>익명 메일 발송 경로는 트랜잭션 밖에서 메일을 먼저 보냄 (`[core]/auth/service/SignupService.kt:63`, `[core]/auth/service/ProfileService.kt:115`)<br>개수 상한(설정·카드 하나에 참고 파일 30개, 회원당 카드 이미지 500개, 회원당 푸시 기기 10개) (`[content]/attachment/service/AttachmentService.kt:62-63`, `[content]/world/service/WorldCardImageService.kt:54-55`, `[core]/notification/service/PushDeviceService.kt:84`)<br>공개 작품 목록은 작품 수와 무관하게 SQL 문 수가 같음 (`[content]/work/service/WorkService.kt:275`) | 수정된 자원 한도 건에 한계가 남았다(12절). 회원별 바이트 총량 한도가 없고(NV-11, NV-12), 한도 카운터와 잠금은 프로세스 하나 기준이고, EPUB는 200 MiB 한도 안에서 드는 파싱 메모리가 JVM 힙 설정에 달려 있다(NV-07). 로그인한 회원의 이메일 변경 요청은 아직 트랜잭션 안에서 메일을 보낸다(NV-05). 내보내기 한 번의 전체 크기 상한은 여전히 없다(SA-03). 예외 입력이 500으로 끝나는 곳이 3곳 있다(HD-25). |

### 4.5 OWASP Top 10 for LLM Applications 2025 (적용 3, 부분 7, 미적용 0)

| 항목 | 판정 | 우리 통제와 근거 파일:줄 | 남은 위험·ID |
|---|---|---|---|
| LLM01:2025 Prompt Injection<br>(프롬프트 인젝션) | 부분 | 모든 턴이 실행 전에 Decision Guard 판정을 거치고 거절이면 끝남, moderation 차단이 우선 (`[ai]/orchestration/agent.py:116`, `[ai]/intent/agent.py:73`)<br>지시문과 자료를 나눔(도구 결과·원고·검색 문서·화면 문맥은 데이터로 표기, 요청 자료는 사용자 메시지로만 전달) (`[ai]/orchestration/prompt.py:21`, `[ai]/orchestration/prompt.py:63`, `[ai]/agent_runtime.py:282`)<br>도구 권한은 프롬프트가 아니라 코드가 정함(실행 직전 허용 목록 재확인, 대상 작품 id 일치) (`[ai]/orchestration/agent.py:172`, `[ai]/orchestration/mcp_tools.py:84`)<br>쓰기는 작가 승인 뒤 실행 (`[ai]/orchestration/agent.py:346`)<br>자율 연재는 발행 직전에 독자에게 안 보이는 카드 본문이 원고에 그대로 있으면 발행하지 않음 (`[content]/serial/service/SerialRunner.kt:180`) | 자율 연재는 여전히 독자 제안 글이 비공개 설정과 같은 요청에 들어가고 결과가 소유자 확인 없이 발행된다. 발행 전 검사(NV-02 수정)는 30자 이상 그대로 옮긴 문장만 잡고 바꿔 쓴 문장은 잡지 못한다(12절). 첨부 파일은 Decision Guard 검사를 거치지 않는다(HD-22). 모델이 주입 문장을 실제로 따르는지는 실행하지 않아 확인하지 못했다. |
| LLM02:2025 Sensitive Information Disclosure<br>(민감 정보 노출) | 부분 | Decision Guard가 이메일·카드 번호·API 키를 검사 (`[ai]/intent/agent.py:149`)<br>모델 제공사 쪽 응답 저장을 끔 (`[ai]/agent_runtime.py:271`)<br>검색은 Content가 서명한 범위 토큰으로만, 색인 조회는 작품·계보로 선필터, 적중은 현재 범위와 재대조 (`[content]/context/service/QaScopeGrants.kt:41`, `[content]/manuscript/client/ManuscriptElasticsearch.kt:55`, `[content]/context/service/ManuscriptQaService.kt:90`)<br>추적에는 예외 이름과 근거 id·종류만 남김(원고 인용 제외) (`[ai]/tracing.py:52`, `[ai]/tracing.py:60`)<br>자율 연재는 발행 직전에 독자에게 안 보이는 카드 본문이 원고에 그대로 있으면 발행하지 않음 (`[content]/serial/service/SerialRunner.kt:180`) | 자율 연재에서 비공개 설정 내용이 공개 원고로 나가는 건(NV-02)은 발행 전 검사로 수정됐다. 30자 이상 그대로 옮긴 경우만 막고 바꿔 쓴 내용은 검사 밖이다(12절). Langfuse 추적에는 질문·원고·답변 본문이 남아 llm 권한 운영자가 읽을 수 있다(HD-19). |
| LLM03:2025 Supply Chain<br>(공급망) | 부분 | Python 의존성은 lock 그대로 설치하고 CI가 lock 일치를 검사 (`backend/ai-service/Dockerfile:16`, `.github/workflows/ci.yml:365`)<br>임베딩 모델 파일을 sha256으로 고정하고 실행 때 다시 대조 (`backend/ai-service/Dockerfile:43`, `[ai]/story_qa/service.py:35`)<br>지시문은 Langfuse production 라벨만 읽고 조회 실패 시 503 (`[ai]/tracing.py:169`, `[ai]/tracing.py:173`)<br>자동 개선 후보는 라벨 없이 저장(사람이 승격) (`[ai]/optimization/service.py:183`)<br>댓글 분류 모델은 커밋 SHA로 고정해 내려받고, 저장소에 커밋된 SHA256 목록과 대조한 뒤 스테이징하며, 로딩 직전에 코드에 고정된 해시로 다시 대조 (`backend/ai-service/scripts/prepare_feedback_release.sh:7`, `backend/ai-service/scripts/stage_feedback_models.py:60-61`, `[ai]/comment_feedback/service.py:30-33`) | ai-service lock 파일의 열린 경보는 감사 때 57건에서 1건으로 줄었고 남은 1건은 버전을 올리지 않았다(HD-28, 5.3). production 라벨은 운영 화면의 평가 게이트 밖(Langfuse 화면·키)에서도 바꿀 수 있고 지시문 35개 중 30개는 평가 게이트가 없다(HD-20). |
| LLM04:2025 Data and Model Poisoning<br>(데이터·모델 오염) | 적용 | 모델 학습·미세조정이 없음. 지시문 자동 개선은 기준보다 0.05 이상 나아야 저장하고 사람이 승격하기 전에는 라벨이 없음 (`[ai]/optimization/service.py:35`, `[ai]/optimization/service.py:183`)<br>검색 색인은 전용 이름만 쓰고 작품·계보·세대로 선필터, 적중은 현재 범위와 재대조 (`[content]/manuscript/client/ManuscriptElasticsearch.kt:22`, `[content]/manuscript/client/ManuscriptElasticsearch.kt:55`, `[content]/context/service/ManuscriptQaService.kt:90`)<br>임베딩 모델 파일 sha256 대조 (`[ai]/story_qa/service.py:35`) | 이 항목에 연결된 확정·검증 필요 건이 없다. |
| LLM05:2025 Improper Output Handling<br>(부적절한 출력 처리) | 부분 | 구조화 출력을 strict JSON 스키마로 받고 잘린 응답은 실패 처리 (`[ai]/agent_runtime.py:277`, `[ai]/agent_runtime.py:185`)<br>출력 검증(판정 응답의 질문 수·이름, 검수 지적은 본문에 실제로 있는 인용, Q&amp;A 주장은 받은 근거 id만 인용) (`[ai]/intent/agent.py:160`, `[ai]/manuscript_review/service.py:97`, `[ai]/story_qa/service.py:105`)<br>부분 수정은 원문에서 위치를 찾은 구간에만 적용하고 리비전이 다르면 거부 (`[ai]/content_mcp/service.py:95`, `[ai]/content_mcp/service.py:104`)<br>화면은 react-markdown으로 렌더(원시 HTML 미허용) (`frontend/src/presentation/shared/CardMarkdown.tsx:31`)<br>편집기 미리보기는 원시 HTML과 이미지 문법을 요소로 만들지 않고 글자로 표시 (`frontend/src/presentation/shared/MarkdownEditor.tsx:50`, `frontend/src/presentation/shared/MarkdownEditor.tsx:118`) | AI가 쓴 카드 본문의 편집기 미리보기 건(NV-13)은 수정됐고 번들 안의 DOMPurify 2.3.3은 그대로다(12절). 자율 연재 실패 사유에 모델이 쓴 문장이 섞여 화면에 나간다(HD-24). |
| LLM06:2025 Excessive Agency<br>(과도한 자율 실행) | 부분 | 에이전트가 쓸 수 있는 Content 도구는 허용 목록에 있는 것뿐이고 쓰기 도구는 4개 (`[ai]/orchestration/mcp_tools.py:63`, `[ai]/orchestration/mcp_tools.py:29`)<br>쓰기 도구는 작가가 승인·수정·거절을 고른 뒤 실행하고, 고쳐서 승인할 때는 글 필드만 바꿀 수 있음 (`[ai]/orchestration/agent.py:346`, `[ai]/orchestration/mcp_tools.py:118`)<br>대상 작품 밖 id를 가리키는 호출은 차단, 실행 직전에 허용 여부 재확인 (`[ai]/orchestration/mcp_tools.py:84`, `[ai]/orchestration/agent.py:172`)<br>도구는 사용자 Bearer로만 부르고 Content가 호출자를 다시 확인 (`[ai]/content_mcp/service.py:26`, `[content]/mcp/ContentMcpAuth.kt:29`)<br>턴당 호출 상한(모델 8회, MCP 10회, 서브 에이전트 도구 상한) (`[ai]/orchestration/agent.py:49`, `[ai]/orchestration/mcp_tools.py:24`, `[ai]/orchestration/agent.py:352`) | 자율 연재는 검수와 발행 전 누설 검사(NV-02 수정)를 통과하면 소유자 확인 없이 발행한다(12절). 승인 이어가기 요청이 동시에 두 번 오면 승인된 쓰기가 두 번 실행될 수 있다(HD-21). |
| LLM07:2025 System Prompt Leakage<br>(시스템 프롬프트 유출) | 적용 | 권한과 범위를 지시문에 맡기지 않음(허용 도구는 코드의 허용 목록, 대상 불일치는 코드가 차단) (`[ai]/orchestration/agent.py:82-98`, `[ai]/orchestration/agent.py:149`)<br>자격 증명은 지시문에 넣지 않고 코드가 전달(사용자 Bearer는 ContextVar, 내부 토큰은 요청 헤더) (`[ai]/content_mcp/service.py:26`, `[ai]/images/worker.py:28`) | 이 항목에 연결된 확정·검증 필요 건이 없다. 운영 Langfuse에 등록된 지시문 본문은 저장소 밖이라 보지 못했다. |
| LLM08:2025 Vector and Embedding Weaknesses<br>(벡터·임베딩 약점) | 부분 | 색인 조회는 작품·계보·세대·회차 판본으로 선필터하고 적중을 현재 범위와 재대조 (`[content]/manuscript/client/ManuscriptElasticsearch.kt:55`, `[content]/context/service/ManuscriptQaService.kt:90`)<br>검색 범위는 Content가 HMAC으로 서명한 토큰으로만 전달 (`[content]/context/service/QaScopeGrants.kt:41`, `[content]/context/service/QaScopeGrants.kt:48`)<br>AI 서비스는 색인에 직접 접속하지 않고 Content 내부 API를 부름 (`[ai]/retrieval/service.py:3`, `[ai]/retrieval/service.py:28`)<br>전용 색인 이름만 허용, 임베딩 모델 파일 고정 (`[content]/manuscript/client/ManuscriptElasticsearch.kt:22`, `backend/ai-service/Dockerfile:43`) | Elasticsearch가 인증 없이 떠서 같은 Compose 망의 컨테이너는 원고 색인을 읽고 지울 수 있다(HD-09). |
| LLM09:2025 Misinformation<br>(잘못된 정보) | 적용 | Q&amp;A 주장은 받은 근거 id를 인용해야 통과 (`[ai]/story_qa/service.py:105`)<br>검수 지적은 본문에 실제로 있는 인용이어야 통과 (`[ai]/manuscript_review/service.py:97`)<br>자율 연재는 검수를 통과한 원고만 발행 (`[ai]/serial/service.py:106`, `[content]/serial/service/SerialRunner.kt:268`)<br>AI 제안은 작가 승인 뒤에만 정본에 반영 (`[ai]/orchestration/agent.py:346`) | 이 항목에 연결된 확정·검증 필요 건이 없다. 답변 내용의 사실성은 실행 평가 영역이라 이번 감사에서 보지 않았다. |
| LLM10:2025 Unbounded Consumption<br>(무제한 소비) | 부분 | 호출 상한(턴당 모델 8회, MCP 10회, 업무 에이전트 1회, 장면 에이전트 루프 상한) (`[ai]/orchestration/agent.py:49`, `[ai]/orchestration/mcp_tools.py:24`, `[ai]/agent_runtime.py:281`, `[ai]/simulation/scene_agent.py:431`)<br>크레딧 상한에 닿으면 중단, 요청 길이 제한 (`[ai]/agent_runtime.py:215`, `[ai]/orchestration/models.py:39`)<br>자율 연재는 크레딧을 예약한 뒤 실행 (`[content]/serial/service/SerialRunner.kt:103`)<br>요청 본문 크기 제한 (`frontend/nginx.conf:68`)<br>집필 AI·AI 제안은 회원당 동시 3건·분당 30건, 이미지 생성은 회원당 진행 중 3건으로 제한 (`[content]/_common/helper/MemberLimiter.kt:13-14`, `[content]/imagegeneration/service/ImageJobService.kt:85-86`) | 수정된 한도 건(NV-03, NV-04, NV-08)에 한계가 남았다(12절). 집필 AI와 AI 제안을 따로 세어 회원당 동시 6건까지 가능하고, 카운터는 프로세스 하나 기준이고, 크레딧 예약이 없어 총비용 상한은 OpenAI 계정의 예산 설정에 달려 있다. 상한 아래에서 시작한 마지막 호출은 상한을 넘겨도 끝까지 간다(HD-23). |

### 4.6 KISA·행정안전부 구현단계 보안약점 49개 항목 (적용 24, 부분 17, 미적용 0, 해당 없음 8)

#### 입력데이터 검증 및 표현 (17개: 적용 13, 부분 1, 미적용 0, 해당 없음 3)

| 항목 | 판정 | 우리 통제와 근거 파일:줄 | 남은 위험·ID |
|---|---|---|---|
| 1. SQL 삽입 | 적용 | SQL은 매개변수 바인딩, LIKE 입력은 이스케이프, Cypher는 매개변수 (`[content]/comment/repository/CommentFeedbackStore.kt:92`, `[core]/auth/service/MemberAdminService.kt:53`, `[content]/world/relationship/Neo4jRelationshipRepository.kt:153`) | 연결된 건 없음. |
| 2. 코드 삽입 | 적용 | 운영 코드에 eval·exec·ScriptEngine 호출이 없고(저장소 검색), WebView에 넣는 스크립트 값은 JSON.stringify로만 만듦 (`mobile/src/WebShell.tsx:47`) | 연결된 건 없음. |
| 3. 경로 조작 및 자원 삽입 | 적용 | 첨부 이름은 허용 문자 정규식, 객체 키는 서버가 만든 UUID, EPUB 항목 경로는 스킴·절대 경로·역슬래시 거부, 색인 이름은 고정 형식 (`[content]/attachment/helper/AttachmentUploadHelper.kt:23`, `[content]/attachment/service/AttachmentService.kt:93`, `[content]/manuscript/domain/EpubManuscript.kt:223`, `[content]/manuscript/client/ManuscriptElasticsearch.kt:22`) | 이미지 워커가 큐에서 받은 작업 id를 UUID로 다시 확인하지 않는다(HD-26). 넣는 쪽은 내부 서비스뿐이다. |
| 4. 크로스사이트 스크립트 | 부분 | 카드 본문은 react-markdown으로 렌더(원시 HTML 미허용), 링크는 rel 고정. 화면 코드에 dangerouslySetInnerHTML·innerHTML 대입이 없음(저장소 검색) (`frontend/src/presentation/shared/CardMarkdown.tsx:31`, `frontend/src/presentation/shared/CardMarkdown.tsx:38`)<br>편집기 미리보기는 원시 HTML과 이미지 문법을 요소로 만들지 않고 글자로 표시 (`frontend/src/presentation/shared/MarkdownEditor.tsx:50`, `frontend/src/presentation/shared/MarkdownEditor.tsx:118`) | 편집기 미리보기 건(NV-13)은 수정됐고 번들 안의 DOMPurify 2.3.3은 그대로다(12절). CSP가 없다(HD-11). |
| 5. 운영체제 명령어 삽입 | 적용 | 하위 프로세스는 tesseract 하나이고 고정 인자 배열로 실행. ProcessBuilder·Runtime.exec·os.system·shell=True가 없음(저장소 검색) (`[ai]/images/moderation.py:41`) | 연결된 건 없음. |
| 6. 위험한 형식 파일 업로드 | 적용 | 내용으로 형식을 판정(PDF 머리·꼬리, 이미지 디코딩), 크기·치수 제한, 저장 키는 UUID, 내려줄 때 nosniff·no-store (`[content]/attachment/helper/AttachmentUploadHelper.kt:49`, `[content]/attachment/helper/AttachmentUploadHelper.kt:31`, `[content]/attachment/helper/AttachmentUploadHelper.kt:70`, `[content]/attachment/helper/ImageDownloadHelper.kt:11`) | 형식 검증에 연결된 건은 없다. SA-04·NV-11·NV-12는 업로드의 개수·총량 한도 문제라 이 항목의 판정에 쓰지 않았고(4.3 읽는 법), 세 건 모두 수정됐다. |
| 7. 신뢰되지 않는 URL 주소로 자동접속 연결 | 적용 | 로그인 뒤 이동 경로는 앱 내부 위치로만 만들고, 모바일 WebView는 바깥 주소를 외부 브라우저로 넘김. 서버의 Location 헤더는 상대 경로 (`frontend/src/presentation/shared/session/RequireRole.tsx:28`, `mobile/src/WebShell.tsx:113`, `[content]/comment/controller/EpisodeCommentController.kt:35`) | 연결된 건 없음. |
| 8. 부적절한 XML 외부 개체 참조 | 적용 | XML 파서가 DOCTYPE 선언을 거부 (`[content]/manuscript/domain/EpubManuscript.kt:203`) | NV-06은 XXE가 아니라 DOCTYPE 전처리 정규식의 CPU 사용 문제였고 수정됐다. |
| 9. XML 삽입 | 해당 없음 | 해당 표면 없음 | 사유: XPath·XQuery 질의를 만드는 코드가 없다(저장소 검색). |
| 10. LDAP 삽입 | 해당 없음 | 해당 표면 없음 | 사유: LDAP를 쓰지 않는다(저장소 검색). |
| 11. 크로스사이트 요청 위조 | 적용 | Core·Content는 쿠키-헤더 CSRF 토큰을 Bearer 요청에도 요구하고 refresh 쿠키는 SameSite=Strict. 쿠키를 쓰지 않는 Operations·MCP 체인만 CSRF를 끔 (`[core]/auth/config/AuthSecurityConfig.kt:49`, `[core]/auth/config/AuthSecurityConfig.kt:54`, `[content]/auth/config/ContentSecurityConfig.kt:62`, `[core]/auth/controller/SessionController.kt:27`, `[ops]/security/OperationsSecurityConfig.kt:22`) | CSRF 토큰 쿠키에 Secure가 명시돼 있지 않다(HD-30). 자격 증명이 아니어서 영향은 확인되지 않았다. |
| 12. 서버사이드 요청 위조 | 적용 | 서버가 부르는 주소는 환경 설정값으로만 만들고 리다이렉트를 따라가지 않음 (`[ai]/images/worker.py:25`, `[content]/_common/helper/RestClientHelper.kt:23`, `[content]/_common/helper/RestClientHelper.kt:32`) | 연결된 건 없음. |
| 13. HTTP 응답분할 | 적용 | 응답 헤더에 넣는 파일 이름은 URL 인코딩 (`[content]/manuscript/controller/ManuscriptController.kt:55`) | 연결된 건 없음. |
| 14. 정수형 오버플로우 | 적용 | 이미지 치수 곱은 Long으로 계산하고 숫자 입력은 허용 범위 검사 (`[content]/attachment/helper/AttachmentUploadHelper.kt:70`, `[content]/work/domain/WorkSearch.kt:38`) | 연결된 건 없음. |
| 15. 보안기능 결정에 사용되는 부적절한 입력값 | 적용 | 신원·역할은 Core가 검증한 토큰에서만 얻고, 검색 범위 토큰은 서명을 확인하며, nginx가 X-Forwarded-For를 덮어씀 (`[content]/auth/config/ContentAuthenticationFilter.kt:35`, `[content]/mcp/ContentMcpAuth.kt:19`, `[content]/context/service/QaScopeGrants.kt:41`, `frontend/nginx.conf:29`) | 연결된 건 없음. 요청 제한(NV-14)의 키는 앞단 프록시가 넘긴 X-Forwarded-For의 마지막 값이다(`frontend/nginx.conf:7`). web 컨테이너가 루프백 포트에만 게시돼 이 헤더는 앞단 프록시만 정한다(`infrastructure/docker-compose.prod.yaml:93`). 앞단 프록시 설정은 저장소 밖이다(12절). |
| 16. 메모리 버퍼 오버플로우 | 해당 없음 | 해당 표면 없음 | 사유: C·C++ 같은 네이티브 코드가 없다(Kotlin·Python·TypeScript). |
| 17. 포맷 스트링 삽입 | 적용 | 포맷 문자열은 코드 상수이고 외부 입력은 인자로만 들어감 (`[ai]/orchestration/tools.py:496`) | 연결된 건 없음. |

#### 보안기능 (16개: 적용 6, 부분 10, 미적용 0, 해당 없음 0)

| 항목 | 판정 | 우리 통제와 근거 파일:줄 | 남은 위험·ID |
|---|---|---|---|
| 18. 적절한 인증 없는 중요기능 허용 | 부분 | 공개 경로를 명시하고 나머지는 인증 요구·기본 거부, 내부 API는 서비스 토큰, MCP 도구는 사용자 Bearer 필수 (`[core]/auth/config/AuthSecurityConfig.kt:62-65`, `[core]/auth/config/AuthSecurityConfig.kt:71`, `[core]/auth/config/InternalAuthSecurityConfig.kt:57`, `[content]/mcp/ContentMcpAuth.kt:29`) | 이메일 변경 요청에 현재 비밀번호 재확인이 없다(HD-03). Elasticsearch가 인증 없이 뜬다(HD-09). |
| 19. 부적절한 인가 | 부분 | 작품 접근은 소유자·공개 여부 검사, 운영 기능은 권한 행 검사 (`[content]/work/service/WorkAccessService.kt:109`, `[ops]/member/repository/AdminPermissionRepository.kt:27`)<br>운영이 제한한 상속 회차의 본문을 Fork 소유자 응답에서 가림 (`[content]/publication/service/PublicationService.kt:67`, `[content]/episode/service/EpisodeService.kt:184`)<br>원작이 삭제된 Fork의 공개 문맥은 원작 설정을 돌려주지 않음 (`[content]/world/service/WorldService.kt:85`) | 수정된 Fork 제한 회차 건(SA-02)에 한계가 남았다. 제한된 상속 회차의 작가의 말은 Fork 소유자 응답에 남는다(12절). 삭제된 원작의 설정 건(SA-05)은 수정됐다. |
| 20. 중요한 자원에 대한 잘못된 권한 설정 | 부분 | 백엔드 이미지 4개는 비루트 사용자로 실행하고 모델 파일은 읽기 전용으로 복사 (`backend/core-service/Dockerfile:40`, `backend/ai-service/Dockerfile:51`, `backend/ai-service/Dockerfile:43`) | MinIO 루트 자격을 Content·이미지 워커·Langfuse가 함께 쓴다(HD-08). 프런트 이미지는 root로 실행된다(HD-13). 시연·dev 구성은 PostgreSQL 계정 하나를 여러 서비스가 쓴다(HD-10). |
| 21. 취약한 암호화 알고리즘 사용 | 적용 | BCrypt·HS256·SHA-256·HMAC-SHA256만 사용. 운영 코드에 MD5·SHA-1·DES가 없음(저장소 검색, 평가 스크립트의 식별자용 SHA-1 제외) (`[core]/auth/config/AuthSecurityConfig.kt:30`, `[core]/auth/service/SessionService.kt:44`, `[core]/auth/helper/AuthTokenHelper.kt:14`, `[content]/context/service/QaScopeGrants.kt:48`) | 연결된 건 없음. |
| 22. 암호화되지 않은 중요정보 | 부분 | 비밀번호는 BCrypt, 토큰은 해시로 저장. 운영 설정은 쿠키 Secure와 SMTP STARTTLS를 강제 (`[core]/auth/config/AuthSecurityConfig.kt:30`, `[core]/auth/helper/AuthTokenHelper.kt:14`, `infrastructure/docker-compose.prod.yaml:55`, `infrastructure/docker-compose.prod.yaml:51`) | CloudFront에서 EC2 오리진까지가 평문일 수 있다(NV-01, 코드 밖 남은 위험). |
| 23. 하드코드된 중요정보 | 부분 | 서비스 비밀값은 환경 변수로 넣고 운영 오버레이는 비면 기동 실패 (`infrastructure/docker-compose.prod.yaml:20`)<br>Compose 파일의 자격 값에 리터럴 기본값이 없고 MinIO 루트 자격은 비면 기동 실패 (`infrastructure/docker-compose.dev.yaml:60-61`)<br>실제 `.env`는 git에서 제외하고 훅이 커밋을 막음 (`.gitignore:2-4`, `.agent-hooks/guard.py:142-143`)<br>주 소스와 application.properties·Compose 파일에서 비밀값 리터럴, 자격이 든 URL, 키 파일을 찾지 못함(저장소 검색, 시연용 샘플 데이터 제외) | CI 워크플로(`.github/workflows/ci.yml:22-37`)와 QA용 compose(`docs/verification/two-path-qa/compose.browser.yaml:11`)에 테스트 전용 값이, `.env.example:174-175`에 로컬 전용 MinIO 예시 자격이 리터럴로 적혀 있다. 용도가 주석으로 표시된 값이지만 진단 기준으로는 지적 대상이다. 예시 자격을 dev·demo에 그대로 넣어도 막는 검사가 없다(dev·demo는 MinIO 호스트 포트가 없어 외부 결과는 확인되지 않았다). 커밋 내용에서 비밀값을 찾는 스캐너 단계가 없다(HD-15). |
| 24. 충분하지 않은 키 길이 사용 | 적용 | JWT 키 32바이트 이상, 서비스 토큰 32자 이상, 범위 토큰 키는 32바이트 난수 (`[core]/auth/config/AuthSecurityConfig.kt:35`, `[core]/auth/service/AuthVerificationService.kt:23`, `[content]/auth/config/OperationsServiceTokenFilter.kt:22`, `[content]/context/service/QaScopeGrants.kt:27`) | Operations의 수신 필터는 빈 값만 거부한다(HD-07). Core·Content가 짧은 토큰을 막아 실제로는 같은 값에 같은 제한이 걸린다. |
| 25. 적절하지 않은 난수 값 사용 | 적용 | 토큰과 서명 키는 SecureRandom, 객체 키는 UUID (`[core]/auth/helper/AuthTokenHelper.kt:11`, `[content]/context/service/QaScopeGrants.kt:27`, `[content]/attachment/service/AttachmentService.kt:93`) | 일반 난수는 운영 표본 추출 한 곳에만 쓴다(보안 용도 아님). |
| 26. 취약한 비밀번호 허용 | 부분 | 비밀번호 길이 8\~72자 검사 (`[core]/auth/service/dto/SignupRequest.kt:9`, `[core]/auth/service/dto/ResetRequest.kt:8`) | 문자 종류 조합 규칙이 없다(HD-04). |
| 27. 부적절한 전자서명 확인 | 적용 | JWT 서명과 만료를 검증하고 범위 토큰 HMAC은 상수 시간 비교 (`[core]/auth/config/AuthSecurityConfig.kt:44`, `[content]/context/service/QaScopeGrants.kt:41`) | JWT에 iss·aud가 없다(HD-30). 발급과 검증을 Core만 해서 혼동 경로는 확인되지 않았다. |
| 28. 부적절한 인증서 유효성 검증 | 적용 | 인증서 검증을 끄는 코드가 없고(저장소 검색) 운영 SMTP는 STARTTLS 필수 (`infrastructure/docker-compose.prod.yaml:51`) | SMTP 서버 이름 확인 설정은 명시가 없어 라이브러리 기본값에 따른다(확인하지 못함). |
| 29. 사용자 하드디스크에 저장되는 쿠키를 통한 정보 노출 | 부분 | refresh 쿠키는 HttpOnly·Secure·SameSite=Strict·경로 제한이고 access 토큰은 메모리에만 둠 (`[core]/auth/controller/SessionController.kt:26-27`, `frontend/src/data/api/auth.ts:12`) | refresh 토큰이 14일짜리 영속 쿠키에 들어간다(HD-05). |
| 30. 주석문 안에 포함된 시스템 주요정보 | 부분 | 실제 `.env`·키를 커밋하지 않는다는 저장소 규칙이 있고 훅이 `.env` 커밋을 막음 (`AGENTS.md:31`, `.agent-hooks/guard.py:142-143`)<br>범위 안 주석에서 비밀값 형태의 문자열과 공인 IP 주소를 찾지 못함(저장소 검색, 시연용 샘플 데이터 제외). CI·예시 값의 주석은 용도만 적음 (`.github/workflows/ci.yml:22`, `.env.example:173`) | 주석과 커밋 내용에서 비밀값을 찾는 스캐너 단계가 없다(HD-15). GitHub secret scanning은 알려진 토큰 형식만 잡는다. |
| 31. 솔트 없이 일방향 해쉬 함수 사용 | 적용 | 비밀번호는 솔트가 내장된 BCrypt (`[core]/auth/config/AuthSecurityConfig.kt:30`) | 토큰 해시는 솔트 없는 SHA-256이지만 대상이 32바이트 난수다. |
| 32. 무결성 검사 없는 코드 다운로드 | 부분 | Gradle wrapper와 모델 파일은 체크섬 검증, 의존성은 lockfile 그대로 설치, Actions는 SHA 고정 (`backend/core-service/gradle/wrapper/gradle-wrapper.properties:4`, `backend/ai-service/Dockerfile:43`, `.github/workflows/ci.yml:346`, `.github/workflows/ci.yml:54`)<br>댓글 분류 모델은 커밋 SHA로 고정해 내려받고, 저장소에 커밋된 SHA256 목록과 대조한 뒤 스테이징하며, 로딩 직전에 코드에 고정된 해시로 다시 대조 (`backend/ai-service/scripts/prepare_feedback_release.sh:7`, `backend/ai-service/scripts/stage_feedback_models.py:60-61`, `[ai]/comment_feedback/service.py:30-33`) | CD가 레지스트리의 tree 태그 이미지를 출처 확인 없이 승격한다(NV-10, 코드 밖 남은 위험). 기본 이미지 다이제스트 고정과 Gradle 의존성 검증이 없다(HD-14, HD-15). |
| 33. 반복된 인증시도 제한 기능 부재 | 부분 | web nginx가 로그인·가입·인증 메일 재발송·비밀번호 찾기·재설정 요청을 클라이언트 주소별 분당 30회(burst 10)로 제한하고 넘으면 429 (`frontend/nginx.conf:6-11`, `frontend/nginx.conf:32-33`) | 수정된 건(NV-14)에 한계가 남았다. 계정별 실패 횟수·잠금·지연 코드는 없다. 시연 서버에서는 호스트 nginx가 X-Forwarded-For를 덮어써 CloudFront 엣지 주소별로 집계된다(12절). |

23번과 30번을 다시 판정할 때 쓴 검색(시연용 샘플 데이터 제외): 주 소스와 `application.properties`, Compose 파일에서 이름에 password·secret·token·key가 든 값의 리터럴과 리터럴 기본값, 자격이 든 URL, 키 파일을 찾았고 운영 코드에서는 나오지 않았다. 주석은 `backend`, `frontend/src`, `mobile`, `infrastructure`, `.github`, `.agent-hooks`, `.env.example`에서 주석 표식 뒤에 자격 관련 낱말이 오는 514줄을 뽑아, 그 뒤에 값 형태의 낱말(영문과 숫자가 섞인 8자 이상)이 있는지 봤다. 걸린 30줄 가운데 1줄은 샘플 비밀번호가 적힌 주석이고 5줄은 그 위치를 안내하는 샘플 데이터 주석이다(둘 다 10절). 나머지 24줄은 경로, 모델 이름, CSS 토큰 이름, 테스트용 대역 값이었다. 공인 IP 주소가 든 주석은 없었다. 낱말 형태로 거른 검색이라 숫자가 없는 값은 놓칠 수 있다.

#### 시간 및 상태 (2개: 적용 1, 부분 1, 미적용 0, 해당 없음 0)

| 항목 | 판정 | 우리 통제와 근거 파일:줄 | 남은 위험·ID |
|---|---|---|---|
| 34. 경쟁조건: 검사 시점과 사용 시점(TOCTOU) | 부분 | 회원 행을 잠근 뒤 변경, 초안은 리비전이 같을 때만 수정, refresh 토큰 재사용 감지 (`[core]/auth/service/MemberAdminService.kt:74`, `[core]/auth/service/ProfileService.kt:121`, `[ai]/content_mcp/service.py:104`, `[core]/auth/service/SessionService.kt:75`) | 승인 이어가기 요청에 대화별 잠금이 없어 동시에 두 번 오면 승인된 쓰기가 두 번 실행될 수 있다(HD-21). |
| 35. 종료되지 않는 반복문 또는 재귀 함수 | 적용 | 에이전트 루프에 상한(턴당 모델 8회, MCP 10회, 업무 에이전트 1회, 장면 에이전트 루프 상한) (`[ai]/orchestration/agent.py:49`, `[ai]/orchestration/mcp_tools.py:24`, `[ai]/agent_runtime.py:281`, `[ai]/simulation/scene_agent.py:431`) | 연결된 건 없음. |

#### 에러처리 (3개: 적용 0, 부분 3, 미적용 0, 해당 없음 0)

| 항목 | 판정 | 우리 통제와 근거 파일:줄 | 남은 위험·ID |
|---|---|---|---|
| 36. 오류 메시지 정보노출 | 부분 | DB 오류 상세를 기록하지 않고, 추적 예외는 이름만 남기고, DB 연결 실패는 고정 문구로 응답 (`backend/core-service/src/main/resources/application.properties:10`, `[ai]/tracing.py:52`, `[ai]/optimization/service.py:243`) | 가입 응답 차이로 가입 여부가 드러나던 건(SA-06)은 수정됐다. 두 경우의 응답 시간 차이는 측정하지 않았다(12절). 자율 연재 실패 사유에 모델이 쓴 문장이 섞인다(HD-24). |
| 37. 오류상황 대응 부재 | 부분 | 인증·AI 경로는 예외가 나면 거부로 끝남 (`[content]/auth/config/ContentAuthenticationFilter.kt:35`, `[ai]/intent/agent.py:141`, `[ai]/tracing.py:173`) | 예외를 잡고 조치 없이 넘어가는 곳이 3곳 있다(HD-27). 모두 주석이 달린 의도된 생략이지만 진단 기준으로는 지적 대상이다. |
| 38. 부적절한 예외 처리 | 부분 | 파싱·업로드 예외는 도메인 실패로 바꿔 거부 (`[content]/manuscript/domain/EpubManuscript.kt:76`, `[content]/attachment/helper/AttachmentUploadHelper.kt:31`) | 넓은 예외 형식(Exception 등)을 잡는 곳이 많다(HD-27). 예외 입력이 500으로 끝나는 곳이 3곳 있다(HD-25). |

#### 코드오류 (5개: 적용 2, 부분 1, 미적용 0, 해당 없음 2)

| 항목 | 판정 | 우리 통제와 근거 파일:줄 | 남은 위험·ID |
|---|---|---|---|
| 39. Null Pointer 역참조 | 부분 | Kotlin의 널 안전 타입과 TypeScript strict 모드를 사용 (`mobile/tsconfig.json:4`) | Kotlin 주 소스에 널 단언(`!!`)이 42곳 있다(HD-27). 널이면 500으로 끝나고 보안 결과는 확인되지 않았다. |
| 40. 부적절한 자원 해제 | 적용 | 스트림·세션·HTTP 응답을 use·with 블록으로 닫음 (`[content]/manuscript/domain/EpubManuscript.kt:150`, `[content]/world/relationship/Neo4jRelationshipRepository.kt:41`, `[ai]/images/worker.py:29`, `[content]/attachment/helper/AttachmentUploadHelper.kt:31`) | 연결된 건 없음. |
| 41. 해제된 자원 사용 | 해당 없음 | 해당 표면 없음 | 사유: 메모리를 직접 해제하는 언어의 코드가 없다. |
| 42. 초기화되지 않은 변수 사용 | 해당 없음 | 해당 표면 없음 | 사유: 초기화하지 않은 메모리를 읽을 수 있는 C·C++ 코드가 없다. |
| 43. 신뢰할 수 없는 데이터의 역직렬화 | 적용 | pickle·yaml.load·ObjectInputStream·Jackson 기본 타이핑이 없고(저장소 검색), 이미지 워커 큐는 JSON만 받고, MCP 응답은 strict 모델로 검증 (`[ai]/images/worker.py:18`, `[ai]/content_mcp/service.py:35`) | 전처리·작업 큐의 직렬화 형식과 체크포인트 역직렬화 모드가 명시돼 있지 않다(HD-26). 둘 다 내부 저장소가 출처다. |

#### 캡슐화 (4개: 적용 1, 부분 1, 미적용 0, 해당 없음 2)

| 항목 | 판정 | 우리 통제와 근거 파일:줄 | 남은 위험·ID |
|---|---|---|---|
| 44. 잘못된 세션에 의한 데이터 정보 노출 | 적용 | 요청별 값은 ContextVar에 두고, 체인은 세션을 만들지 않고, 원고 캐시 키는 호출자가 넘긴 행에서 만듦 (`[ai]/content_mcp/service.py:26`, `[content]/auth/config/ContentSecurityConfig.kt:52`, `[ai]/novelbrain/service.py:512`) | 연결된 건 없음. |
| 45. 제거되지 않고 남은 디버그 코드 | 부분 | Boot 기본 사용자 자동 생성을 끔 (`backend/core-service/src/main/resources/application.properties:2`) | ai-service의 /docs·/openapi.json이 기본값으로 켜져 있다(HD-12). 공개 경로는 없다. |
| 46. Public 메소드부터 반환된 Private 배열 | 해당 없음 | 해당 표면 없음 | 사유: Kotlin 주 소스에 private 배열 필드가 없다(저장소 검색). |
| 47. Private 배열에 Public 데이터 할당 | 해당 없음 | 해당 표면 없음 | 사유: 위와 같다. |

#### API 오용 (2개: 적용 1, 부분 0, 미적용 0, 해당 없음 1)

| 항목 | 판정 | 우리 통제와 근거 파일:줄 | 남은 위험·ID |
|---|---|---|---|
| 48. DNS lookup에 의존한 보안결정 | 해당 없음 | 해당 표면 없음 | 사유: 호스트 이름 조회 결과로 권한을 정하는 코드가 없다(저장소 검색). |
| 49. 취약한 API 사용 | 적용 | System.exit·Runtime.exec·ProcessBuilder·os.system·shell=True가 없고(저장소 검색), 하위 프로세스는 고정 인자로 실행 (`[ai]/images/moderation.py:41`) | 연결된 건 없음. |

### 4.7 확정·검증 필요 건과 기준 항목의 연결

OWASP Top 10:2025는 항목마다 CWE 목록을 싣는다. 그 매핑을 먼저 따랐고, 매핑에 없는 CWE는 항목 본문의 설명으로 연결했다. "(주)"와 "(관련)"은 감사 시점의 구분이다. 주 연결은 그 건이 열려 있는 동안 항목을 미적용으로 만들었고 관련 연결은 부분으로만 반영했다. 최종 상태에서는 연결된 건이 수정됐어도 12절에 적은 한계가 남아 있으면 그 항목을 부분으로 둔다(4.2). SA-01은 평가 범위에서 빼 이 표에 싣지 않았다(10절).

| ID | 최종 상태 | OWASP Top 10:2025 | LLM Top 10 2025 | KISA 구현단계 항목 | 연결 근거 |
|---|---|---|---|---|---|
| SA-02 | 수정됨 | A01 | 없음 | 19 부적절한 인가 | CWE-200·CWE-284는 A01이다. |
| SA-03 | 수정됨 | A10 | 없음 | 직접 대응 항목 없음 | 자원 한도 문제다(NV-05와 같은 연결). |
| SA-04 | 수정됨 | A10 | 없음 | 직접 대응 항목 없음 | 자원 한도 문제다(NV-05와 같은 연결). |
| SA-05 | 수정됨 | A01 | 없음 | 19 부적절한 인가 | CWE-200·CWE-284는 A01이다. |
| SA-06 | 수정됨 | A07 | 없음 | 36 오류 메시지 정보노출(관련) | CWE-203·CWE-204는 매핑돼 있지 않다. A07 본문이 계정 열거를 막도록 모든 결과에 같은 응답을 주라고 적어 A07에 연결했다. |
| NV-01 | 코드 밖 남은 위험 | A04 | 없음 | 22 암호화되지 않은 중요정보 | CWE-319는 A04다. |
| NV-02 | 수정됨 | A06 | LLM01, LLM02, LLM06 | 직접 대응 항목 없음 | 신뢰하지 않는 입력과 비공개 자료를 한 호출에 섞고 사람 확인 없이 발행하는 설계 문제다. |
| NV-03 | 수정됨 | A06 | LLM10 | 직접 대응 항목 없음 | CWE-799는 A06이다. |
| NV-04 | 수정됨 | A06 | LLM10 | 직접 대응 항목 없음 | NV-03과 같다. |
| NV-05 | 수정됨 | A10 | 없음 | 직접 대응 항목 없음 | 자원 한도 문제다. CWE-400·CWE-770은 2025년판의 어느 항목에도 매핑돼 있지 않다. A10 본문이 자원 할당량·한도를 두라고 권고해 A10에 연결했다. |
| NV-06 | 수정됨 | A10 | 없음 | 직접 대응 항목 없음 | 자원 한도 문제다. CWE-1333도 매핑돼 있지 않다. |
| NV-07 | 수정됨 | A10 | 없음 | 직접 대응 항목 없음 | 자원 한도 문제다(NV-05와 같은 연결). |
| NV-08 | 수정됨 | A10 | LLM10 | 직접 대응 항목 없음 | 자원 한도 문제다(NV-05와 같은 연결). |
| NV-09 | 수정됨 | A10 | 없음 | 직접 대응 항목 없음 | 자원 한도 문제다(NV-05와 같은 연결). |
| NV-10 | 코드 밖 남은 위험 | A08(주), A03(관련) | 없음 | 32 무결성 검사 없는 코드 다운로드 | CWE-494·CWE-829는 A08이다. |
| NV-11 | 수정됨 | A10 | 없음 | 직접 대응 항목 없음 | 자원 한도 문제다(NV-05와 같은 연결). |
| NV-12 | 수정됨 | A10 | 없음 | 직접 대응 항목 없음 | 자원 한도 문제다(NV-05와 같은 연결). |
| NV-13 | 수정됨 | A03(주), A05(관련) | LLM05 | 4 크로스사이트 스크립트 | CWE-1104·CWE-1395는 A03, CWE-79는 A05다. |
| NV-14 | 수정됨 | A07 | 없음 | 33 반복된 인증시도 제한 기능 부재 | CWE-307은 A07이다. |
| NV-15 | 수정됨 | A10 | 없음 | 직접 대응 항목 없음 | 자원 한도 문제다(NV-05와 같은 연결). |

## 5. 외부 스캐너·이전 점검 대조

외부 스캐너와 이전 점검의 지적은 단서로만 쓰고, 건마다 감사 때 소스로 다시 판정했다. 감사 뒤에 바뀐 상태는 칸마다 함께 적었다.

| 출처 | 건수 | 이 감사의 재검증 결과와 최종 상태 |
|---|---|---|
| CodeRabbit Secure Deep Scan(2026-12-05) | 7 | 확정 5, 검증 필요 1, 기각 1. 확정 5건 가운데 CR-1은 SA-01이라 평가 범위에서 뺐다(위험 수용). CR-2·CR-3·CR-5·CR-7(SA-02, SA-05, SA-04, SA-03)과 검증 필요였던 CR-6(NV-07)은 감사 뒤 수정됐다(11절) |
| 1차 감사(run-1) 기록 | 18 | 확정 5, 검증 필요 12, 기각 1 그대로. 감사 대상 커밋까지 고쳐진 것 0. 감사 뒤에 확정 4건(SA-02\~SA-05)과 검증 필요 10건(NV-02\~NV-09, NV-11, NV-12)이 수정됐다. SA-01은 위험 수용이고 NV-01과 NV-10은 코드 밖 남은 위험이다(11절, 12절) |
| 2026-11-19 수기 점검 메모 | 10 | 확정 2, 검증 필요 2, 하드닝 6. 감사 대상 커밋까지 고쳐진 것 0. 확정 2건 가운데 H-1은 SA-01이라 평가 범위에서 뺐다. 감사 뒤에 L-1(SA-06), M-3(NV-14), L-6(NV-09)이 수정됐다 |
| GitHub Dependabot 경보 | 열림 37(전체 117, 수정으로 닫힘 73, 자동 해제 7). 감사 때는 열림 109 | 감사 때 패키지 16개 모두 운영 코드에서 취약 기능에 닿는 경로를 찾지 못했다. 감사 뒤 Dependabot 갱신 PR 3개가 병합돼 패키지 11개의 경보가 닫혔고, 패키지 5개의 37건은 버전을 올리지 않아 열려 있다. 대조하다가 NV-13을 찾았다 |
| GitHub CodeQL 경보 | 열림 45 | 확정 0. 31건은 CodeRabbit CR-4와 같은 파일이고 기각했다 |
| GitHub secret scanning 경보 | 열림 0 | 해당 없음 |
| CodeRabbit CLI 리뷰(PR #1125 수정 브랜치) | 7 | 수정 6, 기각 1(5.6) |

같은 건을 여러 출처가 가리킨 경우(예: CodeRabbit CR-1, 수기 점검 H-1, 1차 감사 SA-01)는 한 건으로 셌다. 그렇게 세면 이 감사의 기록은 22건이다(확정 6, 검증 필요 15, 기각 1). 최종 상태는 수정됨 18건, 위험 수용 1건(SA-01, 10절), 코드 밖 남은 위험 2건(NV-01, NV-10), 기각 1건이다(11절, 12절).

### 5.1 CodeRabbit Secure Deep Scan 7건

스캔 판정을 그대로 쓰지 않고 건마다 별도 검증자가 감사 때 소스로 다시 판정했다. 결과는 1차와 같다. 스캔과 판정이 다른 것은 CR-3(Medium → 낮음), CR-4(Medium → 기각), CR-6(Medium → 검증 필요)이다. 스캔 위치와 근거 칸은 감사 대상 커밋 기준이고, 판정 칸에 최종 상태를 함께 적었다.

| 번호 | CodeRabbit 항목(심각도) | 스캔 위치 | 이 감사의 판정과 최종 상태 | 감사 때의 근거 |
|---|---|---|---|---|
| CR-1 | 고정 비밀번호 시드 계정이 운영자 권한을 가진다 (High (9.3)) | `backend/core-service/src/main/resources/db/migration/auth/V8__member_admin_operations.sql:7-12` | 확정, 높음 (SA-01). 평가 범위 제외·위험 수용(10절) | V8 마이그레이션이 operator 계정을 넣고 Flyway 위치에 환경 구분이 없으며 Operations V4가 권한 12개를 준다. 로그인 경로에 차단이 없다. |
| CR-2 | Fork 생성이 제한된 원본 회차를 드러낸다 (Medium) | `backend/content-service/src/main/kotlin/ai/storyfork/content/fork/service/ForkService.kt:69-79` | 확정, 중간 (SA-02). 수정됨(PR #1123, 11절) | Fork 생성이 기준 회차만 제한 여부를 보고 그 앞의 제한 회차 본문을 복사한다. 작가용 응답은 독자 필터를 거치지 않는다. |
| CR-3 | Fork 문맥이 삭제된 원본의 설정을 노출한다 (Medium) | `backend/content-service/src/main/kotlin/ai/storyfork/content/world/service/WorldService.kt:85` | 확정, 낮음 (SA-05). 수정됨(PR #1125, 11절) | historyForContext에 원작 삭제 검사가 없는 것은 맞다. 노출되는 것은 삭제 전에 공개였던 설정뿐이고 비공개 설정은 포함되지 않아 영향을 낮음으로 봤다. |
| CR-4 | 레거시 스튜디오 목업 페이지의 fragment XSS (Medium) | `frontend/mockup/legacy-index.html:1238` | 기각 | 이스케이프 누락(frontend/mockup/legacy-index.html:1238)은 소스에 있다. 그러나 이 파일은 배포 이미지와 로컬 compose에 포함되지 않고 페이지가 실제 API·토큰·저장소를 쓰지 않아 경계를 넘는 영향이 없다. |
| CR-5 | EPUB 가져오기가 저장 한도를 넘는 이미지를 디코딩한다 (Medium) | `backend/content-service/src/main/kotlin/ai/storyfork/content/attachment/helper/AttachmentUploadHelper.kt:71` | 확정, 중간 (SA-04). 수정됨(PR #1123, 11절) | 회차당 10장 한도를 검사하기 전에 이미지 참조 전부를 전체 디코딩한다. 호출 횟수 상한은 소스에서 결정적으로 계산된다. |
| CR-6 | EPUB 반복 참조가 파서 자원 사용을 증폭한다 (Medium) | `backend/content-service/src/main/kotlin/ai/storyfork/content/manuscript/domain/EpubManuscript.kt:78` | 검증 필요 (NV-07). 수정됨(PR #1125, 11절) | spine 반복 참조마다 다시 파싱하고 합계 검사가 일괄 가져오기 경로에만 있는 것은 소스로 확인했다. 실제 힙·시간 소모와 배포 JVM 한도는 확인하지 못했다. 이미지 디코딩 부분은 SA-04 수정으로 함께 줄었다(11절). |
| CR-7 | EPUB 내보내기에서 반복 이미지가 메모리 사용을 증폭한다 (Medium) | `backend/content-service/src/main/kotlin/ai/storyfork/content/manuscript/domain/EpubManuscriptWriter.kt:68` | 확정, 중간 (SA-03). 수정됨(PR #1123, 11절) | 내보내기가 표식마다 이미지 바이트를 새로 읽어 별도 항목으로 보관한다. 표식 수와 총 바이트 상한이 없다. |

### 5.2 2026-11-19 수기 점검 항목의 현재 상태

이전 점검 메모의 10개 항목을 감사 때 소스로 다시 봤고 그때까지 고쳐진 항목은 없었다. 2차에서 처리가 바뀐 것은 M-3(하드닝 → 검증 필요 NV-14)과 L-1(하드닝 → 확정 SA-06)이다. 감사 뒤에 M-3, L-1, L-6이 수정됐다. "현재 소스" 칸은 현재 develop 기준이다. 이 표의 H-1, M-1 같은 번호는 그 메모의 번호이고 8절의 HD 번호와 다르다.

| 항목 | 현재 소스 | 이 감사의 처리 |
|---|---|---|
| H-1 비밀번호가 공개된 운영자 계정 | 그대로 있다 (`backend/core-service/src/main/resources/db/migration/auth/V8__member_admin_operations.sql:7`) | 확정, 높음 (SA-01). 평가 범위 제외·위험 수용(10절) |
| M-1 비밀번호 확인 없는 이메일 변경 | 그대로 있다 (`backend/core-service/src/main/kotlin/ai/storyfork/core/auth/service/ProfileService.kt:86-93`) | 하드닝 (HD-03). 이번 실행에서 단위 U193으로 다시 봤다. 이미 탈취된 access 토큰이 전제라 단독으로는 경계를 넘지 않는다 |
| M-2 access JWT를 만료 전 무효화하지 못함 | 그대로 있다(30분) (`backend/core-service/src/main/kotlin/ai/storyfork/core/auth/service/SessionService.kt:43`) | 하드닝 (HD-01). 설계 문서가 수용 범위로 적어 둔 동작이다 |
| M-3 로그인·메일 경로 속도 제한 없음 | 수정됨. web nginx가 인증 경로 요청을 클라이언트 주소별로 제한한다 (`frontend/nginx.conf:6-11`, `frontend/nginx.conf:32-33`) | 검증 필요 (NV-14)였고 수정됨(PR #1125). 1차에서는 하드닝이었고 2차에서 시도 제한 부재를 독립 기록으로 올렸다. 동기 SMTP·행 잠금은 NV-05(수정됨) |
| L-1 가입 여부 노출 | 수정됨. 가입된 주소에도 202로 답한다 (`backend/core-service/src/main/kotlin/ai/storyfork/core/auth/service/SignupService.kt:55-62`) | 확정, 낮음 (SA-06)이었고 수정됨(PR #1125). 1차에서는 하드닝이었고 2차에서 소스만으로 결정적인 응답 차이로 확정했다 |
| L-2 남의 이메일로 가입 후보 덮어쓰기 | 그대로 있다 (`backend/core-service/src/main/kotlin/ai/storyfork/core/auth/service/SignupService.kt:72-77`) | 하드닝 (HD-33). 메일 반복 발송은 NV-14 본문에 포함(수정됨) |
| L-3 이용 제한 회원의 세션·SSE 유지 | 그대로 있다 (`backend/core-service/src/main/kotlin/ai/storyfork/core/auth/service/MemberAdminService.kt:72-77`) | 하드닝 (HD-02). 이번 실행에서 단위 U190으로 다시 봤다. 본인 자원에 한정된다 |
| L-4 공개 응답의 작가 회원 UUID | 그대로 있다 (`backend/content-service/src/main/kotlin/ai/storyfork/content/work/service/WorkService.kt:296`) | 하드닝. UUID는 인증 수단이 아니다(1차 판단, 같은 소스라 이번에 다시 보지 않음) |
| L-5 ai-service 내부 토큰 비교가 비ASCII 헤더에서 500 | 그대로 있다 (`backend/ai-service/app/internal_auth.py:11`) | 하드닝 (HD-25) |
| L-6 공개 작품 목록 전체 메모리 처리 | SQL 문 수는 작품 수와 무관해졌다. 요청마다 공개 작품 전체를 읽어 메모리에서 정렬하고 페이지를 자르는 방식은 그대로다 (`backend/content-service/src/main/kotlin/ai/storyfork/content/work/service/WorkService.kt:70`, `backend/content-service/src/main/kotlin/ai/storyfork/content/work/service/WorkService.kt:78`) | 검증 필요 (NV-09)였고 수정됨(PR #1125). 메모리에서 처리하는 방식은 남은 한계로 적었다(12절) |

### 5.3 GitHub Dependabot 경보

출처는 GitHub의 Dependabot 경보 목록이다(`gh api`). 감사 때(2026-12-05) 전체 116건 가운데 열림 109건, 자동 해제 7건이었다. 열린 경보는 심각도별로 critical 2, high 24, medium 48, low 35이고 범위별로 런타임 87, 개발 22였다. 매니페스트별로는 `backend/ai-service/uv.lock` 57, `frontend/pnpm-lock.yaml` 47, `mobile/package-lock.json` 5였다. Kotlin 서비스의 Gradle 의존성은 Dependabot이 분석하지 않아 경보가 없고, 이번 감사도 대조하지 못했다(미점검, HD-15).

감사 뒤 Dependabot 갱신 PR 3개(#1115, #1120, #1121)가 병합됐다. 2026-12-06에 다시 조회했을 때 전체 117건 가운데 수정으로 닫힘 73건, 자동 해제 7건, 열림 37건이다. 열린 경보는 심각도별로 high 8, medium 20, low 9이고 critical은 없다. 범위별로 런타임 24, 개발 13이고 매니페스트별로 `frontend/pnpm-lock.yaml` 34, `mobile/package-lock.json` 2, `backend/ai-service/uv.lock` 1이다. 패키지로는 5개(dompurify 21, undici 12, minimatch 2, source-map-js 1, diskcache 1)가 남았다.

패키지 16개마다 잠긴 버전, 쓰이는 곳, 경보의 전제 조건을 감사 때 소스로 대조했다. 운영 코드에서 취약 기능에 닿는 경로를 찾은 패키지는 없다. 남은 패키지 5개는 버전을 올리지 않아 경보가 열려 있다(HD-28). dompurify 경보를 대조하다가 실제로 번들에 들어가는 것은 편집기에 묶인 더 오래된 사본이라는 점을 찾아 NV-13으로 올렸고, NV-13은 미리보기 경로를 고쳐 수정됐다(11절). 아래 표의 잠긴 버전과 도달 판정은 감사 때 기준이다. 갱신된 패키지의 새 버전은 다시 대조하지 않았다.

| 매니페스트 | 패키지(감사 때 잠긴 버전) | 범위 | 감사 때 열린 경보 | 현재 열린 경보 | 도달 판정(감사 때 소스 판독) | 근거 |
|---|---|---|---|---|---|---|
| `mobile/package-lock.json` | cross-spawn 7.0.6 | 런타임 | 3 | 0 | 도달 경로 없음 | Expo CLI와 디버거가 Node에서 쓰는 빌드 도구라 앱 JS 번들에 들어가지 않는다. 세 경보 모두 Windows의 cmd.exe·배치 파일이 조건인데, CI(mobile-cd.yml)는 ubuntu와 macos에서만 돈다. 명령 인자도 외부 입력이 아니다. |
| `mobile/package-lock.json` | minimatch 10.2.6 | 런타임 | 2 | 2 | 도달 경로 없음 | 빌드 지문을 계산할 때 쓰는 glob이고 패턴은 Expo 설정에서 온다. 앱 번들과 src에는 쓰임이 없다. |
| `frontend/pnpm-lock.yaml` | dompurify 2.5.9 | 런타임 | 21 | 21 | 도달 경로 없음 | 잠긴 dompurify 2.5.9는 설치만 되고 번들에 들어가지 않는다. Vite가 고르는 @toast-ui/editor의 import 진입점(dist/esm/index.js)은 dompurify를 import하지 않고 DOMPurify 2.3.3 사본을 파일 안에 넣어 두었다. 실제로 실행되는 정화기는 더 오래된 그 사본이고, 별도 후보(needs_validation)로 올렸다. |
| `frontend/pnpm-lock.yaml` | react-router 8.3.1 | 런타임 | 3 | 0 | 도달 경로 없음 | 세 경보 모두 Framework·RSC 모드의 서버 렌더링, 경로 탐색, turbo-stream 역직렬화가 조건이다. 앱은 createBrowserRouter/createHashRouter와 RouterProvider만 쓰는 정적 SPA이고 nginx가 정적 파일로 낸다. |
| `frontend/pnpm-lock.yaml` | undici 8.10.0 | 개발 | 12 | 12 | 도달 경로 없음 | 테스트 환경 jsdom이 끌어오는 Node HTTP 클라이언트다. 운영 브라우저 번들과 nginx 런타임 이미지에는 들어가지 않는다. |
| `frontend/pnpm-lock.yaml` | zod 4.4.3 | 런타임 | 1 | 0 | 도달 경로 없음 | 브라우저에서 자기 백엔드 응답을 검증할 때만 쓴다. 공격자가 아주 큰 배열을 응답에 넣을 경로가 없고, 메모리가 고갈돼도 그 사용자의 탭 하나에 그친다. 공유 서버 자원에는 닿지 않는다. |
| `frontend/pnpm-lock.yaml` | @vitest/mocker 4.1.10 | 개발 | 2 | 0 | 도달 경로 없음 | 테스트를 돌릴 때만 쓰는 모의 객체 서버다. 운영 번들과 이미지에 없다. |
| `frontend/pnpm-lock.yaml` | vite 8.2.1 | 개발 | 6 | 0 | 도달 경로 없음 | 개발 서버와 빌드 도구다. 운영 이미지는 빌드 단계 뒤 nginx:stable-alpine에 dist만 복사한다. 경보는 개발 서버의 fs.allow, launch-editor(Windows 포함), wasm 경로에 관한 것이다. |
| `frontend/pnpm-lock.yaml` | source-map-js 1.2.1 | 개발 | 1 | 1 | 도달 경로 없음 | 빌드와 테스트 단계의 CSS 도구가 쓴다. 입력은 저장소 자신의 소스맵뿐이고 운영 번들에는 들어가지 않는다. |
| `frontend/pnpm-lock.yaml` | vitest 4.1.10 | 개발 | 1 | 0 | 도달 경로 없음 | 테스트 실행기다(devDependencies). 운영에는 없다. |
| `backend/ai-service/uv.lock` | filelock 4.2.10 | 런타임 | 30 | 0 | 도달 경로 없음 | app/에서 직접 쓰지 않는다. 경보는 같은 호스트의 다른 로컬 계정이 잠금 경로를 조작해야 성립하는데, 컨테이너는 단일 비 root 계정(storyfork)만 돈다(Dockerfile). |
| `backend/ai-service/uv.lock` | mcp 2.1.0 | 런타임 | 5 | 0 | 도달 경로 없음 | StreamableHTTP 클라이언트만 쓰고 접속 주소는 환경변수 CONTENT_SERVICE_BASE_URL(내부 Content)로 고정이다. OAuth·서버 전송·교차 출처 리다이렉트·$ref 조회 경보는 MCP 서버(Content) 자체가 악의적이어야 성립하고, ai-service는 MCP 서버를 열지 않는다. |
| `backend/ai-service/uv.lock` | pyjwt 2.13.0 | 런타임 | 15 | 0 | 도달 경로 없음 | app/에 jwt import가 없다. mcp는 OAuth 클라이언트·서버 bearer 검증에서만 PyJWT를 쓰는데 ai-service는 MCP 클라이언트로 고정 Authorization 헤더만 보낸다(app/content_mcp/service.py:321,372). |
| `backend/ai-service/uv.lock` | urllib3 2.7.0 | 런타임 | 3 | 0 | 도달 경로 없음 | botocore가 설정된 S3/MinIO 엔드포인트에 put_object만 하고 응답 스트림은 신뢰하는 저장소다. HTTPS 프록시 경보는 저장소의 compose·Dockerfile·.env.example에 프록시 설정이 없어 해당하지 않는다. |
| `backend/ai-service/uv.lock` | httpx2 2.10.0 | 런타임 | 3 | 0 | 도달 경로 없음 | app/은 예외 클래스·Response 생성에만 httpx2를 쓰고 실제 요청은 OpenAI·내부 Content로 가는 SDK 경로다. 응답 압축 증폭은 신뢰하는 상류 응답이 필요하고, 멀티파트 Content-Type은 고정 map에서 고른다(app/images/service.py:16-21). |
| `backend/ai-service/uv.lock` | diskcache 5.6.3 | 런타임 | 1 | 1 | 도달 경로 없음 | ragas 디스크 캐시는 cacher를 넘길 때만 쓰는데 app/evaluation/scoring.py:50은 캐시 없이 llm_factory만 만든다. pickle 역직렬화는 캐시 폴더 쓰기 권한이 전제다. |

### 5.4 GitHub CodeQL 경보

출처는 GitHub의 code scanning 경보 목록이다(`gh api`, 2026-12-05, 도구 CodeQL, main 브랜치). 열린 경보 45건(high 13, medium 32)이다. 2026-12-06에 다시 조회했을 때도 건수와 규칙, 경로가 같았다. 경보가 가리키는 13개 파일은 감사 대상 커밋과 현재 develop에서 내용이 같다. 확정으로 이어진 경보는 없다.

| 경보 | 규칙 | 경로 | 판정 | 근거 |
|---|---|---|---|---|
| 4건 | js/incomplete-sanitization | frontend/src/\*\*/\*.css.test.ts (4개 파일) | 시험 코드에만 있음 | vitest 파일이 저장소 CSS를 읽어 정규식 선택자를 만드는 시험 코드다(frontend/src/presentation/shared/feedbackReports/readerTheme.css.test.ts:5). 운영 코드가 \*.test 파일을 import하지 않고 frontend/Dockerfile은 vite build 산출물 dist만 복사하며 입력은 시험 작성자의 상수다. |
| 1건 | js/incomplete-url-scheme-check | frontend/mockup/index.html | 배포물에 없음 | 19행은 인라인된 서드파티 번들(React DOM·react-router 등) 코드이고 목업 파일은 배포물에 없다: frontend/Dockerfile은 /app/dist만 nginx root로 복사하고(frontend/Dockerfile:15), 기본 build는 vite build로 frontend/index.html만 진입점이며(frontend/package.json:13), mockup/은 public/이 아니다. 목업은 build:mockup이 file://용으로 따로 만든다(frontend/scripts/inline-mockup.mjs:1). |
| 31건 | js/xss, js/prototype-polluting-assignment | frontend/mockup/legacy-index.html | 기각(CR-4와 같은 파일) | 이 파일은 배포 이미지와 로컬 Compose에 포함되지 않고 페이지가 실제 API·토큰·저장소를 쓰지 않는다. CodeRabbit CR-4와 같은 싱크이고 이번 실행에서 다시 기각했다(단위 U097). |
| 1건 | js/xss-through-dom | frontend/src/presentation/shared/Jump.tsx | 낮은 신뢰 입력이 닿지 않음 | 17행은 React JSX 속성 href={`#${to}`}이다. React가 속성 값을 escape하고 값이 늘 #으로 시작하는 같은 문서 조각이라 실행 가능한 scheme이 될 수 없으며 HTML로 재해석되지 않는다. 클릭은 preventDefault 뒤 getElementById로 스크롤만 한다(frontend/src/presentation/shared/jumpTo.ts:7). |
| 3건 | js/xss-through-dom | frontend/src/presentation/shared/CardMarkdown.test.tsx | 시험 코드에만 있음 | 시험 파일의 고정 UUID로 만든 href 단언(58·62·70행)이다. 운영 코드가 import하지 않고 운영 CardMarkdown은 rehype-raw 없이 react-markdown으로 그린다(frontend/src/presentation/shared/CardMarkdown.tsx:23). |
| 2건 | js/xss-through-dom | frontend/src/presentation/features/content/view/{WorkOverview,CreateWork}.tsx | 낮은 신뢰 입력이 닿지 않음 | &lt;img src={preview}&gt;의 preview는 usePreviewUrl이 사용자가 고른 File로 만든 blob: URL이다(WorkOverview.tsx:162 URL.createObjectURL). img src는 스크립트를 실행하지 않고 값은 그 사용자 자신의 파일이다(WorkOverview.tsx:240, CreateWork.tsx:46). |
| 1건 | js/bad-code-sanitization | mobile/src/webview.ts | 낮은 신뢰 입력이 닿지 않음 | navigateScript(path)는 JSON.stringify로 문자열 리터럴을 만들고(webview.ts:30), 유일한 호출자 openTab(WebShell.tsx:119)의 path는 TabBar가 넘기는 고정 상수 TABS.path다(mobile/src/tabs.ts:8-12, TabBar.tsx:23). injectJavaScript는 HTML 파서를 거치지 않아 &lt;/script&gt; 문제도 없다. |
| 1건 | py/stack-trace-exposure | backend/ai-service/app/serial/router.py | 낮은 신뢰 입력이 닿지 않음 | \_failure는 FAILURES(SerialFailure·WritingFailure·SimulationFailure)만 잡고(router.py:20,64) 각 예외는 상태 코드와 메시지 인자만 가진다(serial/errors.py). 호출부는 고정 문구나 모델이 쓴 검사 사유만 넘기며 스택·임의 예외 문자열은 들어가지 않는다. 응답은 내부망 Content가 받아 소유자 게시판 실패 사유로만 쓴다(SerialAiClient.kt:57-63). |
| 1건 | actions/cache-poisoning/poisonable-step | .github/workflows/mobile-cd.yml | 확정 없음(단위 U187) | 캐시를 저장하는 잡은 같은 저장소 develop push 커밋만 체크아웃하고(.github/workflows/mobile-cd.yml:25, :66), npm ci가 lock의 무결성 값으로 검증하며, 캐시를 복원하는 특권 잡이 없다. |

### 5.5 GitHub secret scanning

열린 경보 0건이다. 저장소에 적힌 자격 값은 SA-01의 샘플 계정 비밀번호(10절)와 CI·QA용 테스트 값, `.env.example`의 로컬 전용 예시 값이다(4.6의 23번). 모두 일반 문자열이라 secret scanning의 패턴에 걸리지 않는다.

### 5.6 CodeRabbit CLI 리뷰 7건(PR #1125 수정 브랜치)

PR #1125의 수정 브랜치를 CodeRabbit CLI로 리뷰해 받은 지적 7건이다. 6건은 같은 PR 안에서 고쳤고 1건은 소스를 대조해 기각했다. 수정 커밋은 PR #1125에 들어 있다.

| 번호 | 지적 | 처리 | 내용 |
|---|---|---|---|
| 1 | 공개 작품 목록의 묶음 조회가 Fork의 상속 회차를 단건 조회와 다르게 읽을 수 있다 | 기각 | 단건 조회와 묶음 조회가 같은 `episode_current` 뷰를 읽어 결과가 같다 |
| 2 | NV-02 검사가 AI에 보낸 카드와 다른 시점의 세계관으로 판정하고, AI 대기 중에 비공개로 바뀐 카드를 놓친다 | 수정, 커밋 `49d3bfe7f` | 발행 직전에 같은 세계관을 다시 읽어 지금 독자에게 안 보이는 카드의 보낸 본문으로 검사한다 |
| 3 | NV-04 한도가 같은 요청 키의 동시 요청을 429로 거절한다 | 수정, 커밋 `e087a0099` | 잠금 안에서 같은 키의 작업을 먼저 찾아 돌려주고 한도는 새 작업에만 적용한다 |
| 4 | NV-15 상한이 비활성 설치를 다시 등록하는 경로에 걸리지 않는다 | 수정, 커밋 `1cdecdade` | 이전 세션이 비활성인 설치를 다시 등록할 때도 자리를 만든다 |
| 5 | NV-05 재발송이 그사이 새로 만든 가입 후보의 토큰을 덮어쓴다 | 수정, 커밋 `c0edbb4fb` | 보내기 전에 읽은 가입 후보가 그대로일 때만 토큰을 바꾼다 |
| 6 | NV-12 상한의 확인과 기록 사이에 경쟁이 있다 | 수정, 커밋 `1d35ca071` | 행을 기록하기 직전에 프로세스 잠금 안에서 다시 세고, 넘치면 올린 객체를 지운다 |
| 7 | NV-14 문서의 대안(CloudFront-Viewer-Address)이 포트를 포함한 값을 그대로 쓰면 연결마다 다른 키가 된다 | 문서 수정, 커밋 `aa60ede78` | IP만 넘겨야 한다고 `infrastructure/README.md:158`에 적었다 |

## 6. 최근 보안 이슈 조사

### 6.1 수치 요약

| 수치 | 값 | 출처와 집계 조건 |
|---|---|---|
| 보안 관련 이슈·PR 해결률 | 39건 중 36건 해결(92.3%). 열림 2, 미병합 종료 1 | GitHub 이슈 494건과 PR 568건 전체(2026-10-27부터 2026-12-05까지). 검색어로 후보를 뽑고 감사자가 읽어 분류. 이슈와 그 해결 PR은 한 건. 상태는 2026-12-06에 다시 확인했다 |
| 보안 결함 수정 | 13건 중 12건 해결(92.3%) | 위와 같음. 인가·세션·정보 노출·가드 우회·출력 검증 누락을 고친 것 |
| 보안 통제 추가·강화 | 26건 중 24건 해결(92.3%) | 위와 같음. 가드레일, 상한, 서비스 토큰, 운영자 열람 전용, 작가 승인 같은 통제를 넣은 것 |
| 해결 PR 연결 | 39건 중 34건이 PR 자체이거나 닫는 PR이 묶여 있다. 언급만 3건, 연결 없음 2건 | GitHub의 닫는 PR 연결 정보와 본문 언급 |
| 외부 스캐너 지적(CodeRabbit) | 7건 → 재검증 확정 5, 기각 1, 검증 필요 1. 확정 5건 가운데 4건(CR-2, CR-3, CR-5, CR-7)과 검증 필요 1건(CR-6)은 수정됐고 CR-1은 위험 수용이다 | CodeRabbit Secure Deep Scan 2026-12-05, 건마다 독립 검증자가 감사 때 소스로 판정. 수정 확인은 11절 |
| 1차 감사 기록의 현재 상태 | 확정 5, 검증 필요 12 → 2차에서 판정 그대로. 감사 대상 커밋까지 코드로 고쳐진 것 0. 감사 뒤 확정 4건(SA-02\~SA-05)과 검증 필요 10건(NV-02\~NV-09, NV-11, NV-12)이 수정됐다 | run-1 기록 18건을 2차 검증자가 재검증. 수정은 PR #1123과 PR #1125(11절) |
| 이전 수기 점검 항목 | 10개 중 감사 때까지 고쳐진 것 0. 감사 뒤 3개(M-3, L-1, L-6)가 수정됐다 | 2026-11-19 메모, 소스 대조(5.2) |
| Dependabot 경보 | 전체 117, 열림 37, 수정으로 닫힘 73, 자동 해제 7. 감사 때는 전체 116, 열림 109 | GitHub Dependabot 경보 목록, 2026-12-06 재조회. 감사 뒤 갱신 PR 3개(#1115, #1120, #1121)가 병합됐다(5.3) |
| CodeQL 경보 | 열림 45, 확정으로 이어진 것 0 | GitHub code scanning 경보 목록, 2026-12-05. 2026-12-06 재조회에서도 같았다 |
| 이 감사의 기록 | 22건(확정 6, 검증 필요 15, 기각 1). 최종 상태는 수정됨 18, 위험 수용 1(SA-01, 10절), 코드 밖 남은 위험 2(NV-01, NV-10), 기각 1 | 2차 감사 `findings.json`과 병합된 PR #1123, PR #1125(11절) |

GitHub 이슈·PR의 해결률과 감사 기록의 수정률은 다른 수치다. 앞의 것은 팀이 개발하면서 스스로 올리고 닫은 보안 작업이고, 뒤의 것은 이번 감사가 새로 찾은 건이다. 감사 기록의 수정률은 코드로 확인할 수 있는 18건 가운데 18건이고 분모 규칙은 1절에 있다. 이슈·PR 39건은 감사 때 모은 목록 그대로이고 상태만 다시 확인했다. 감사 뒤에 생긴 이슈·PR(이 문서의 수정인 이슈 #1122와 PR #1123, 이슈 #1124와 PR #1125, Dependabot 갱신 PR #1120과 #1121)은 39건에 넣지 않았다.

### 6.2 GitHub 이슈·PR 집계 방법

- 출처: `gh issue list --state all`, `gh pr list --state all`(2026-12-05). 저장소 전체 이력이고 이슈는 2026-10-30부터, PR은 2026-10-27부터다. 이슈 494건, PR 568건.
- 1단계(기계적): 제목·라벨 검색어에 걸린 것 140건, 본문에만 강한 검색어가 있는 것 82건, 추가 제목 검색어에 걸린 것 138건. 합집합 339건.
- 제목·라벨 검색어: `보안`, `security`, `취약`, `XSS`, `CSRF`, `인증`, `권한`, `인가`, `토큰`, `비밀`, `secret`, `시크릿`, `injection`, `인젝션`, `CVE`, `dependabot`, `deps`, `SSRF`, `CORS`, `OWASP`, `탈취`, `노출`, `유출`, `우회`, `악용`, `공격`, `로그인`, `로그아웃`, `세션`, `소유`, `접근`, `auth`, `guard`, `가드`, `차단`, `비공개`, `암호`, `열람`, `가리`, `마스킹`, `검열`, `심의`, `유해`, `스팸`, `제재`, `이용 제한`, `속도 제한`, `한도`, `상한`, `탈퇴`, `개인정보`, `키`.
- 본문 검색어: `보안`, `security`, `취약`, `XSS`, `CSRF`, `secret`, `injection`, `인젝션`, `CVE`, `dependabot`, `SSRF`, `CORS`, `OWASP`, `탈취`, `유출`, `악용`, `공격`.
- 추가 제목 검색어: `미발행`, `삭제된`, `제한 회차`, `숨김`, `403`, `401`, `무결성`, `스포일러`, `누설`, `기밀`, `PII`, `민감`, `거절`, `금지`, `범위`, `검증`, `위조`, `도용`, `남용`, `악성`, `차단`, `필터`, `검사`, `승인`, `운영자`, `관리자`, `내부`, `internal`, `서명`, `해시`, `만료`, `재사용`, `refresh`, `쿠키`, `cookie`, `IDOR`, `타인`, `다른 회원`, `남의`.
- 2단계(수작업): 감사자가 후보의 제목과 본문을 읽고 주제가 보안인 것만 남겼다. 가입·로그인·탈퇴 같은 계정 기능 개발, 화면 문구, 접근성, LLM 출력 토큰 한도처럼 낱말만 겹치는 것은 뺐다.
- 3단계(중복 제거와 상태): 이슈와 그 해결 PR은 한 건으로 묶었다. 해결은 이슈가 완료로 닫힌 것(이슈가 없으면 PR 병합), 열림은 이슈나 PR이 열려 있는 것, 미병합 종료는 이슈 없이 PR이 병합되지 않고 닫힌 것이다.
- 한계: 2단계 분류에는 감사자의 판단이 들어간다. 다른 사람이 분류하면 건수가 달라질 수 있다. 원자료는 산출물 폴더의 `parent/security-issues.json`에 있다.
- 상태 재확인: 39건의 상태를 2026-12-06에 다시 조회했다. 32번의 PR #1115가 병합돼 해결로 바뀌었고 나머지는 같다. 후보 수집(1단계, 2단계)은 다시 하지 않았다.

### 6.3 보안 관련 이슈·PR 39건

| 번호 | 구분 | 주제 | 이슈·PR | 해결 PR 연결 | 상태 |
|---|---|---|---|---|---|
| 1 | 결함 수정 | 내 서재 세계관 소유권 검사·비공개 규칙 노출 | 이슈 #30 | 언급만 #190 | 해결 |
| 2 | 결함 수정 | 이미지 참조 인가·비밀번호 재설정 토큰 | PR #155 | 자체 PR | 해결 |
| 3 | 결함 수정 | AI 문맥의 근거 회차 제한 우회 | 이슈 #677 | 언급만 #680, #679 | 해결 |
| 4 | 결함 수정 | 삭제 작품의 첨부·운영·설정 위키 노출 | 이슈 #250, PR #251 | #251 | 해결 |
| 5 | 결함 수정 | 이용 제한 회원의 프로필 수정 차단 | PR #311 | 자체 PR | 해결 |
| 6 | 결함 수정 | Router API 키 가드 우회 | 이슈 #389, PR #396 | #396 | 해결 |
| 7 | 결함 수정 | 보호 화면 로그인 리다이렉트 누락 | 이슈 #605, PR #609 | #609 | 해결 |
| 8 | 결함 수정 | 세계관 화면 로그인 보호 누락 | PR #154 | 자체 PR | 해결 |
| 9 | 결함 수정 | 가드가 거절한 턴의 문맥 재유입 | 이슈 #887, PR #935 | #935 | 해결 |
| 10 | 결함 수정 | 운영 서비스 오류 로그·오류 응답 정리 | 이슈 #199, PR #211 | #211 | 해결 |
| 11 | 결함 수정 | AI 출력 형식 검사 누락(끝 개행) | 이슈 #422, PR #435 | #435 | 해결 |
| 12 | 결함 수정 | AI 심의 결과 스키마 범위 미검증 | 이슈 #457, PR #500 | #500 | 해결 |
| 13 | 결함 수정 | 설정 공개 범위·작품 범위 적용 | PR #78 | 자체 PR | 미병합 종료 |
| 14 | 통제 추가·강화 | 입력 가드레일(Intent Router) | 이슈 #55, PR #301 | #342 | 해결 |
| 15 | 통제 추가·강화 | Q&amp;A 권한·입력 범위 확정 | 이슈 #296, PR #297 | #297, #342 | 해결 |
| 16 | 통제 추가·강화 | Router 가드레일 추가 | PR #375 | 자체 PR | 해결 |
| 17 | 통제 추가·강화 | Decision Guard 거절 범위 | 이슈 #782, PR #822 | #822, #821 | 해결 |
| 18 | 통제 추가·강화 | Decision Guard 판정 문맥 | 이슈 #781, PR #821 | #821 | 해결 |
| 19 | 통제 추가·강화 | Decision Guard 평가 세트(인젝션 사례) | 이슈 #783, PR #826 | #826, #821 | 해결 |
| 20 | 통제 추가·강화 | Decision Guard 평가 게이트 보완 | 이슈 #888, PR #939 | #939 | 해결 |
| 21 | 통제 추가·강화 | Decision Guard 규칙 충돌 해소 | 이슈 #893, PR #938 | #938 | 해결 |
| 22 | 통제 추가·강화 | AI 요청 속도 제한 | PR #300 | 자체 PR | 해결 |
| 23 | 통제 추가·강화 | AI 크레딧 예약·속도 제한 내부 API | PR #388 | 자체 PR | 해결 |
| 24 | 통제 추가·강화 | prod 서비스 토큰 필수화 | 이슈 #200, PR #206 | #206 | 해결 |
| 25 | 통제 추가·강화 | refresh 토큰 재사용 회귀 테스트 | PR #454 | 자체 PR | 해결 |
| 26 | 통제 추가·강화 | 운영자 열람 전용 | 이슈 #699, PR #719 | #719 | 해결 |
| 27 | 통제 추가·강화 | 표지 업로드 저장 전 콘텐츠 검사 | 이슈 #769, PR #718 | #718 | 해결 |
| 28 | 통제 추가·강화 | 집필 대상 회차 불일치 실행 차단 | 이슈 #967, PR #1007 | #1007 | 해결 |
| 29 | 통제 추가·강화 | LLM 입력 상한 | 이슈 #918, PR #932 | #932 | 해결 |
| 30 | 통제 추가·강화 | 배포 값 시크릿 이동·로그 가리기 | PR #1081 | 자체 PR | 해결 |
| 31 | 통제 추가·강화 | 시연 종료 후 AWS 리소스·접속 키 정리 | 이슈 #1089 | 없음 | 열림 |
| 32 | 통제 추가·강화 | Dependabot 보안 갱신 | PR #1114, PR #1115 | 자체 PR | 해결 |
| 33 | 통제 추가·강화 | CD 게시·배포 대상 커밋 검증 | PR #167 | 자체 PR | 해결 |
| 34 | 통제 추가·강화 | 이미지 게시·배포 대상 제한 | PR #80 | 자체 PR | 해결 |
| 35 | 통제 추가·강화 | 집필 AI 작가 승인(HITL) | 이슈 #60 | 언급만 #342 | 해결 |
| 36 | 통제 추가·강화 | 누설 판정 AI 엔드포인트 | PR #571 | 자체 PR | 해결 |
| 37 | 통제 추가·강화 | 누설 기준 목록 내부 API | PR #573 | 자체 PR | 해결 |
| 38 | 통제 추가·강화 | 누설 적발률 평가 세트 | 이슈 #885 | 없음 | 열림 |
| 39 | 통제 추가·강화 | 세계관 메타데이터 서버 측 검사 | 이슈 #541, PR #713 | #713 | 해결 |

열려 있거나 병합되지 않은 3건:

- 31번(이슈 #1089): 시연이 끝난 뒤 AWS 리소스와 접속 키를 정리하는 작업. 시연 뒤에 하기로 한 일이다.
- 38번(이슈 #885): 독백·나레이션 검사의 누설 적발률 평가 세트 작성.
- 13번(PR #78): 설정 공개 범위·작품 범위 보완 PR이 병합되지 않고 닫혔다. 같은 내용이 다른 PR로 들어갔는지는 확인하지 않았다.

32번(PR #1114, #1115)은 #1114가 병합되지 않고 닫힌 뒤 #1115가 병합돼 해결로 바뀌었다.

## 7. 시연 전 우선 조치

시연용 샘플 계정(SA-01)은 평가 범위에서 빼 10절에 따로 두었다. 코드로 고칠 수 있는 건은 모두 고쳐 develop에 병합했다. 시연 전에 남은 것은 배포와 설정 확인이다.

반영할 것:

1. **develop을 main에 병합하고 시연 서버에 배포.** 수정(PR #1123, PR #1125)은 develop에 있다. 2026-12-06 확인 시점에 main에는 두 PR의 병합 커밋이 없다. 시연 서버는 main 이미지를 배포하므로(`.github/workflows/publish-images.yml:230`) main에 병합해 배포하기 전까지 시연 서버에는 수정이 반영되지 않는다. 시연 서버에 지금 떠 있는 이미지는 확인하지 못했다.

설정만 확인할 것:

2. **OpenAI 지출 한도.** 집필 AI·AI 제안·이미지 생성에 회원별 횟수 한도를 넣었지만(NV-03, NV-04) 총비용 상한은 코드에 없다. OpenAI 프로젝트의 월 예산 한도와 경보가 설정돼 있는지 확인한다.
3. **CloudFront에서 EC2까지의 구간(NV-01).** CloudFront `/api/*` 동작의 오리진 프로토콜 정책과 EC2 보안 그룹의 80번 인바운드 허용 출발지를 AWS 콘솔에서 확인한다. 오리진이 HTTP이거나 80번이 모든 주소에 열려 있으면 로그인 비밀번호와 토큰이 평문으로 지나는 구간이 생기고, CloudFront를 거치지 않는 직접 접속도 된다.
4. **로그인 요청 제한의 집계 단위(NV-14).** 시연 서버의 호스트 nginx가 `X-Forwarded-For`를 덮어써서 CloudFront를 거친 요청은 엣지 주소별로 집계된다(`infrastructure/README.md:158`). 같은 엣지의 사용자가 한도를 나눠 쓴다. 클라이언트별로 세려면 같은 문서에 적힌 대안을 호스트 nginx에 적용한다. 시연 계정과 운영자 계정의 비밀번호는 추측하기 어려운 값으로 둔다.
5. **브랜치 보호와 GHCR 권한(NV-10).** develop과 main에 브랜치 보호 규칙이 없다(2026-12-06 GitHub API 조회). GHCR 패키지에 쓸 수 있는 주체는 확인하지 못했다.

시연 뒤로 미뤄도 되는 것:

6. 수정된 건에 남은 한계(12절)와 운영 하드닝(8절).

## 8. 운영 하드닝(운영 전환 시 과제)

이 절은 시연 범위 밖의 과제를 따로 모은 것이다. 시연에서는 받아들일 수 있지만 실제 사용자를 받기 전에 정리해야 한다. 8.3의 항목은 취약점으로 판정한 것이 아니다. 낮은 신뢰 주체가 경계를 넘는 결과가 소스에서 보이지 않거나, 영향이 본인 자원에 한정되거나, 이미 탈취된 자격이 전제다. 헌터가 남긴 노트 원문은 산출물 폴더 REPORT.md 6.2절(2차 79건)과 run-1 REPORT.md 6절(1차 85건)에 있다.

### 8.1 확정 항목의 근본 수정

- SA-01(평가 범위 제외): 운영 배포 때 제거한다. 위치와 제거할 때 볼 점은 10절.
- SA-02, SA-03, SA-04, SA-05, SA-06: 수정됨(PR #1123, PR #1125, 11절). 수정 뒤에도 남는 점(내보내기 전체 크기 상한, 제한된 상속 회차의 작가의 말, 가입 응답 시간 차이)은 12절.

### 8.2 검증 필요 항목에서 남은 과제

검증 필요 13건은 수정됐다(11절). 아래는 수정 뒤에 남은 과제이고 근거는 12절에 있다.

- 로그인·메일 경로: 계정별 실패 횟수 잠금을 두고, 요청 제한이 클라이언트별로 집계되도록 앞단 프록시가 클라이언트 주소를 넘기게 한다(NV-14). 로그인한 회원의 이메일 변경 요청도 메일 발송을 트랜잭션 밖으로 옮긴다(NV-05).
- AI 비용과 자원 한도: 한도 카운터를 인스턴스가 함께 쓰는 저장소로 옮기고 집필 AI와 AI 제안의 한도를 합쳐 센다. Content의 AI 호출 경로를 Core의 크레딧 예약에 연결한다(NV-03, NV-04, NV-08).
- 저장과 조회: 회원별 저장 용량 한도를 두고 남은 객체를 정리한다(NV-11, NV-12). 공개 작품 목록을 DB에서 정렬하고 페이지로 자른다(NV-09).
- EPUB 파서: 해제 합계 한도 안의 입력에 드는 메모리를 JVM 힙 설정과 맞추고 내보내기에 전체 크기 상한을 둔다(NV-07, SA-03).
- AI 자율 실행: 발행 전 검사는 그대로 옮긴 문장만 잡는다. 소유자 확인 단계나 바꿔 쓴 내용까지 보는 검사를 둔다(NV-02). 프롬프트의 "자료 안의 지시를 실행하지 않는다" 문장은 보안 경계가 아니다.
- 배포와 엣지: TLS 종단과 오리진 구간 암호화를 구성하고 EC2 80번이 CloudFront 요청만 받게 한다(NV-01).
- 공급망: 레지스트리에 이미 있는 tree 태그를 승격할 때 digest나 attestation으로 출처를 대조하고 develop·main에 브랜치 보호를 건다(NV-10). 편집기에 묶인 정화기를 갱신한다(NV-13).

### 8.3 하드닝 항목

**인증·세션**

| ID | 내용 | 근거 |
|---|---|---|
| HD-01 | access 토큰이 세션에 묶이지 않아 로그아웃·비밀번호 재설정·이용 제한 뒤에도 최대 30분 동안 Core 본인 경로에 쓸 수 있다 | `[core]/auth/service/SessionService.kt:43` |
| HD-02 | 이용 제한이 refresh 세션과 푸시 기기를 폐기하지 않고, 제한된 회원이 남은 토큰으로 탈퇴를 요청·취소할 수 있다 | `[core]/auth/service/MemberAdminService.kt:75` |
| HD-03 | 이메일 변경 요청에 현재 비밀번호 재확인이 없고, 확정 링크는 열자마자 확정되며, 확정 뒤 기존 세션을 폐기하지 않는다 | `[core]/auth/service/ProfileService.kt:86`, `[core]/auth/service/ProfileService.kt:101` |
| HD-04 | 비밀번호 규칙이 길이(8\~72자)뿐이다 | `[core]/auth/service/dto/SignupRequest.kt:9` |
| HD-05 | refresh 토큰이 14일짜리 영속 쿠키에 들어간다 | `[core]/auth/controller/SessionController.kt:31` |
| HD-06 | 운영자 표시를 내리는 경로가 없다. 회수는 이용 제한으로만 할 수 있다 | `[core]/auth/entity/AuthMember.kt:18` |
| HD-18 | 푸시 기기 등록이 현재 세션으로 제한되지 않아, 탈취한 access 토큰으로 다른 세션에 기기를 등록하면 세션 수명 동안 알림을 받을 수 있다 | `[core]/notification/service/PushDeviceService.kt:24-47` |
| HD-30 | JWT에 iss·aud가 없고 키 회전이 없다. CSRF 토큰 쿠키에 Secure가 명시돼 있지 않다 | `[core]/auth/config/AuthSecurityConfig.kt:44`, `[core]/auth/config/AuthSecurityConfig.kt:49` |
| HD-33 | 비밀번호 찾기가 회원이 있을 때만 메일 전송을 기다려 응답 시간으로 가입 여부를 추정할 수 있고, 남의 주소로 가입 후보를 반복해 덮어쓸 수 있다 | `[core]/auth/service/ProfileService.kt:111`, `[core]/auth/service/ProfileService.kt:115`, `[core]/auth/service/SignupService.kt:72-77` |
| HD-34 | 회원당 로그인 세션 수에 상한이 없고, 푸시 발송 때마다 전체 회원의 만료 기기 행을 지우는 질의가 돈다 | `[core]/auth/service/SessionService.kt:58`, `[core]/notification/service/PushDeviceService.kt:65` |

**서비스 간 신뢰**

| ID | 내용 | 근거 |
|---|---|---|
| HD-07 | INTERNAL_TOKEN 하나를 AI·워커·Content·Operations가 함께 쓰고 OPERATIONS_SERVICE_TOKEN을 양방향 자격으로 쓴다. Operations 수신 필터는 빈 값만 거부한다 | `infrastructure/docker-compose.yaml:31`, `[core]/auth/service/AuthVerificationService.kt:21`, `[ops]/security/OperationsServiceTokenFilter.kt:25` |
| HD-08 | MinIO 루트 자격을 Content·이미지 워커·Langfuse가 함께 쓴다 | `infrastructure/docker-compose.yaml:96`, `infrastructure/docker-compose.langfuse.yaml:23` |
| HD-09 | Elasticsearch가 모든 Compose 구성에서 인증 없이 뜬다 | `infrastructure/docker-compose.dev.yaml:81`, `infrastructure/docker-compose.local.yaml:48`, `infrastructure/docker-compose.elasticsearch.yaml:9` |
| HD-10 | 모든 서비스가 Compose 망 하나에 있고, 시연·dev 구성은 PostgreSQL 계정 하나를 Core·Content·Operations·AI 체크포인트·Langfuse가 함께 쓴다 | `infrastructure/docker-compose.demo.yaml:53` |

**배포·엣지**

| ID | 내용 | 근거 |
|---|---|---|
| HD-11 | nginx 응답에 CSP·X-Frame-Options·HSTS·X-Content-Type-Options 헤더가 없다(add_header는 Cache-Control 한 줄뿐). 요청 제한은 익명 인증 경로에만 있고(NV-14 수정) 연결 제한과 다른 경로의 요청 제한은 없다 | `frontend/nginx.conf:242`, `frontend/nginx.conf:32` |
| HD-12 | ai-service의 /docs·/openapi.json이 기본값으로 켜져 있다(공개 경로는 없음) | `[ai]/main.py:51` |
| HD-13 | 프런트 이미지에 USER 지정이 없어 nginx가 root로 시작한다 | `frontend/Dockerfile:13` |
| HD-31 | CloudFront `/api/*` 동작의 캐시 정책이 저장소에 없다. 최소 TTL이 0보다 크면 회원별 응답이 저장될 수 있다 | `infrastructure/README.md:156` |
| HD-32 | Content에 Boot 기본 사용자 제외 설정이 없고, 오류 응답 상세 옵션이 고정돼 있지 않고, 운영 오버레이가 RabbitMQ·Neo4j·OpenAI·S3 값을 필수로 요구하지 않는다 | 저장소 전체 검색 |

**공급망·CI/CD**

| ID | 내용 | 근거 |
|---|---|---|
| HD-14 | 이미지 서명·SBOM·출처 증명이 없고 기본 이미지와 모델 스테이징 보조 이미지를 다이제스트로 고정하지 않는다 | `.github/workflows/publish-images.yml:83`, `frontend/Dockerfile:1`, `backend/ai-service/scripts/stage_feedback_models.py:100` |
| HD-15 | Gradle 의존성 잠금·검증 메타데이터가 없고 CI에 의존성·비밀 스캐너 단계가 없다. Dependabot이 Gradle을 분석하지 않아 Kotlin 서비스 의존성의 알려진 취약점은 미점검이다 | 저장소 전체 검색 |
| HD-16 | CD가 GITHUB_TOKEN을 원격 서버 stdin으로 넘기고 publish 잡 전체에 노출한다. 원격 up에 --remove-orphans가 없어 이름 변경 전 core-api 컨테이너가 남을 수 있다 | `.github/workflows/publish-images.yml:147`, `.github/workflows/publish-images.yml:31`, `.github/workflows/publish-images.yml:209` |
| HD-17 | 모바일 CD에 develop HEAD 일치 검사가 없어 이전 CI를 다시 돌리면 고정 태그와 자산이 과거 커밋으로 돌아간다. 저장소 변수가 없으면 기본 주소로 빌드한다 | `.github/workflows/mobile-cd.yml:123`, `.github/workflows/mobile-cd.yml:82` |
| HD-28 | Dependabot 열린 경보 37건(패키지 5개)의 버전을 올리지 않았고, 평가용 패키지가 운영 이미지에 함께 설치된다. 감사 때는 109건(패키지 16개)이었고 감사 뒤 갱신 PR로 줄었다(5.3) | `backend/ai-service/Dockerfile:16` |

**AI**

| ID | 내용 | 근거 |
|---|---|---|
| HD-19 | Langfuse 추적에 질문·원고·답변 본문이 남아 llm 권한 운영자가 읽을 수 있다(팀 결정) | `[ai]/tracing.py:3` |
| HD-20 | llm 권한 하나로 지시문 생성·평가·승격을 모두 할 수 있고 지시문 35개 중 30개는 평가 게이트가 없다. production 라벨은 Langfuse 화면·키로도 바꿀 수 있다 | `[ops]/llmops/service/PromptService.kt:36`, `[ai]/tracing.py:169` |
| HD-21 | 승인 이어가기 요청에 대화별 잠금이 없어 동시에 두 번 오면 승인된 쓰기가 두 번 실행될 수 있다 | `[ai]/orchestration/service.py:561-579` |
| HD-22 | 첨부 파일은 Decision Guard의 개인정보·moderation 검사를 거치지 않는다 | `[ai]/orchestration/service.py:237-244` |
| HD-23 | 크레딧 상한 아래에서 시작한 마지막 모델 호출은 상한을 넘겨도 끝까지 간다 | `[ai]/agent_runtime.py:197` |
| HD-24 | 자율 연재 실패 응답에 모델이 쓴 검사 사유가 섞인다 | `[ai]/serial/router.py:70` |
| HD-26 | 이미지 워커가 큐의 작업 id를 UUID로 다시 확인하지 않고, 전처리·작업 큐의 직렬화 형식과 체크포인트 역직렬화 모드가 명시돼 있지 않다 | `[ai]/images/worker.py:26`, `[ai]/preprocessing/worker.py:121`, `[ai]/orchestration/service.py:517` |

**예외 처리**

| ID | 내용 | 근거 |
|---|---|---|
| HD-25 | 예외 입력이 500으로 끝나는 곳이 3곳 있다(내부 토큰의 비ASCII 값, 운영 회원 조회의 중괄호 입력, 같은 키의 동시 크레딧 예약) | `[ai]/internal_auth.py:11`, `[ops]/_common/client/CoreClient.kt:36`, `[core]/credit/service/CreditReservationService.kt:60` |
| HD-27 | 예외를 잡고 조치 없이 넘어가는 곳 3곳, 넓은 예외 형식을 잡는 곳(Kotlin catch 268개 중 104개, Python except 204개 중 38개), Kotlin 널 단언 42곳 | `[content]/manuscript/domain/EpubManuscript.kt:242`, `[ai]/images/worker.py:47-48`, `[ai]/simulation/agent.py:233-234` |

**로그·경보**

| ID | 내용 | 근거 |
|---|---|---|
| HD-29 | 로그인 실패·refresh 토큰 재사용·권한 거부를 기록하거나 알리는 코드가 없다(Core 인증 패키지의 로그 호출은 메일 발송 실패와 탈퇴 작업 5곳뿐) | `[core]/auth/service/SessionService.kt:52` |

### 8.4 그 밖의 과제

2차에서 다시 확인한 것:

- `host.docker.internal:host-gateway` 매핑이 ai-service에도 붙어 있다(`infrastructure/docker-compose.yaml:47`). 필요한 ai-jobs-worker(`infrastructure/docker-compose.yaml:65`)에만 둔다.
- RabbitMQ 계정 하나를 Core·Content·Operations·AI가 함께 쓴다(`infrastructure/docker-compose.yaml:21`, `infrastructure/docker-compose.yaml:91`, `infrastructure/docker-compose.yaml:114`, `infrastructure/docker-compose.yaml:165`, `infrastructure/docker-compose.yaml:195`). 서비스별 계정과 권한으로 나눈다.

1차에서 이어받은 것(같은 소스라 2차에서 다시 보지 않았다):

- 운영 권한과 정책: users 권한만 가진 관리자가 admins 권한을 가진 관리자를 이용 제한할 수 있다. 신고 상세가 작품 소유자에게 신고자 ID와 증빙을 돌려준다. 탈퇴 회원의 공개 작품과 자율 연재 처리 정책이 정해지지 않았다.
- 모바일: Android 백업 대상에 WebView 쿠키가 들어가는지 빌드 산출물로 확인한다. 하위 프레임 이동을 걸러내고, 운영 빌드의 API 주소를 https로 지정한다(기본값은 `http://localhost:5173`).

## 9. 커버리지와 한계

커버리지:

- 2차 범위 99단위 가운데 후보 없이 종료 74, 후보 연결 24, 보류 1(Kotlin 서비스 Gradle 의존성의 알려진 취약점 대조). 원장 전체는 196단위이고 나머지 97단위는 1차가 같은 소스에서 닫은 것이라 2차 커버리지에 세지 않았다.
- 사냥을 일곱 번 돌렸다(92, 2, 1, 1, 1, 1, 1단위). 커버리지 비평가를 아홉 번 돌렸고 그 가운데 여섯 번이 누락 단위를 추가했다. 최종 확인 비평가는 두 번 돌았고, 두 번째가 누락 없음으로 판정해 닫았다.
- 후보 22건은 모두 후보별 검증자의 판정을 받았다. 유지한 21건은 레코드별 재검증자도 거쳤다. 재검증에서 판정이 바뀐 것은 없고 줄 번호와 표현 정정이 3건 있었다.
- 에이전트 호출은 상한 80회 가운데 79회를 썼다.

| 서브시스템 | 2차가 본 단위 | 후보 없이 종료 | 후보 연결 | 보류 | 1차 결과 유지(다시 보지 않음) |
|---|---|---|---|---|---|
| core-service | 26 | 21 | 5 | 0 | 8 |
| content-service | 17 | 4 | 13 | 0 | 44 |
| operations-service | 4 | 4 | 0 | 0 | 9 |
| ai-service | 17 | 15 | 2 | 0 | 20 |
| frontend | 5 | 3 | 2 | 0 | 9 |
| mobile | 3 | 3 | 0 | 0 | 7 |
| infrastructure | 12 | 11 | 1 | 0 | 0 |
| ci-cd | 12 | 11 | 1 | 0 | 0 |
| backend(서비스 간) | 2 | 2 | 0 | 0 | 0 |
| backend(Kotlin 공통) | 1 | 0 | 0 | 1 | 0 |
| 합계 | 99 | 74 | 24 | 1 | 97 |

감사가 실행하지 않은 것:

- 대상 코드의 빌드, 테스트, 서버·브라우저 실행, 배포 서버 접속.
- 공개된 비밀번호와 커밋된 해시가 실제로 일치하는지의 계산. 저장소의 주석·README·시연 스크립트 기술에 근거했다.
- 자원 소모의 실측. 메모리 양과 디코딩 횟수는 소스의 상수로 계산한 값이다.
- LLM을 실제로 돌려야 알 수 있는 동작(주입 문장을 모델이 따르는지 등).
- `npm audit` 같은 외부 조회 도구. 의존성은 GitHub Dependabot 경보 목록으로만 대조했다.
- 수정 PR의 테스트와 E2E. 이 문서를 고치면서 다시 실행하지 않았다. CI 실행 결과는 GitHub 기록으로 확인했고, 단위 테스트 건수와 홈랩 E2E 관측값은 PR 본문의 기록이다(11절).

다루지 않은 영역:

- 저장소 밖 배포 구성: CloudFront, 보안 그룹, WAF, GHCR 권한, 운영 Langfuse 프롬프트, 실제 환경 변수와 서버 상태. 브랜치·environment 보호는 GitHub API로 설정 유무만 조회했다(3절 NV-10). 호스트 nginx는 수정 작업이 X-Forwarded-For 설정을 읽기 전용으로 확인한 기록만 있다(`infrastructure/README.md:158`).
- 실제 `.env`.
- Kotlin 서비스 Gradle 의존성의 알려진 취약점. 잠금 파일이 없고 Dependabot이 분석하지 않는다.
- 프런트 번들과 mobile의 네이티브 프로젝트·빌드 산출물. 이 워크트리에 없고 빌드하지 않았다.
- 1차가 닫은 97단위의 재점검.
- 감사 시작 커밋(`7ae3e599c`) 뒤에 병합된 변경. 그 뒤 develop에 커밋 72개가 들어왔다. 수정 PR 두 개(#1123, #1125)는 감사 기록의 경로가 막혔는지만 확인했고(11절), 나머지 커밋 39개(병합 커밋 16개 포함)는 보지 않았다.

유의할 점:

- 이 감사는 LLM 에이전트의 소스 판독이다. 항목이 없다는 것이 결함이 없다는 증명은 아니다.
- 검증 필요 15건 가운데 13건은 수정 작업에서 코드로 확인한 뒤 고쳤다. 남은 2건(NV-01, NV-10)은 3절의 "확인하지 못한 것"이 정해지기 전에는 취약점으로 다루지 않는다.
- 수정된 18건은 병합된 develop 소스와 PR의 검증 기록으로 확인한 것이다. 감사 산출물(`findings.json`)은 다시 만들지 않았고, 다음 감사는 현재 develop에서 이 건들을 다시 판정해야 한다. 2026-12-06 확인 시점에 main과 시연 서버에는 수정이 반영되지 않았다(7절).
- 4절의 판정과 점수는 감사자의 분류에 달려 있다. 세 기준으로 점검한 결과이고, 기준을 충족했다는 선언이나 제3자 심사 결과가 아니다. 시연용 샘플 데이터(SA-01)는 팀 결정으로 평가 범위에서 뺐다(10절).

## 10. 범위 제외 — 시연용 샘플 데이터, 운영 배포 시 제거 예정

팀 결정(2026-12-05): 시연 때문에 넣은 샘플 데이터는 실제 서비스에서 제거할 것이므로 평가 범위에서 뺀다. 아래 항목은 기준별 판정과 점수 계산에 쓰지 않았다. 지우지 않고 위치만 남긴다.

| ID | 내용 | 감사 기록 | 같은 건을 가리킨 다른 출처 | 빼기 전에 연결했던 기준 항목 |
|---|---|---|---|---|
| SA-01 | 공개된 비밀번호를 쓰는 시드 운영자 계정과 샘플 회원 계정 | 확정, 높음. `findings.json`과 FINDINGS-DETAIL.md에 그대로 있다 | CodeRabbit CR-1, 2026-11-19 수기 점검 H-1(5절) | OWASP Top 10:2025 A07(주)과 A02(관련), KISA 23번과 30번 |

위치(값은 옮기지 않았다):

| 구분 | 파일:줄 |
|---|---|
| 시드 운영자 계정 생성 | `backend/core-service/src/main/resources/db/migration/auth/V8__member_admin_operations.sql:7`. 운영자 표시는 `backend/core-service/src/main/resources/db/migration/auth/V8__member_admin_operations.sql:12` |
| 샘플 회원 계정 생성 | `backend/core-service/src/main/resources/db/migration/auth/V4__sample_member.sql:4`. 모든 환경에 적용한다는 주석은 `backend/core-service/src/main/resources/db/migration/auth/V4__sample_member.sql:1` |
| 시드 운영자에게 운영 권한 12개 부여 | `backend/operations-service/src/main/resources/db/migration/operations/V4__admin_permissions.sql:13` |
| 샘플 마이그레이션을 모든 환경에 적용하는 설정과 안내 | `backend/core-service/src/main/resources/application.properties:8`, `infrastructure/sample-data/README.md:3`, `infrastructure/ci/test_spring_service_configuration.py:45` |
| 샘플 비밀번호가 적힌 줄(마이그레이션 주석, 문서, 스크립트) | `backend/core-service/src/main/resources/db/migration/auth/V8__member_admin_operations.sql:5`, `backend/core-service/src/main/resources/db/migration/auth/V4__sample_member.sql:2`, `backend/core-service/README.md:81`, `docs/design/operations-member-report-contract.md:10`, `mobile/scripts/android-demo.mjs:92` |
| 샘플 비밀번호가 적힌 줄(프런트 테스트) | `frontend/src/data/api/operationsApi.test.ts:132`, `frontend/src/data/api/operationsApi.test.ts:143`, `frontend/src/domain/__tests__/MemberUseCase.test.ts:20`, `frontend/src/domain/__tests__/MemberUseCase.test.ts:40`, `frontend/src/presentation/features/admin/view/AdminPage.test.tsx:1460` |
| 샘플 비밀번호의 위치를 안내하는 주석 | `infrastructure/sample-data/simulation-demo/README.md:150`, `infrastructure/sample-data/simulation-demo/guunmong/README.md:90`, `infrastructure/sample-data/simulation-demo/heukgildong-fork/README.md:72`, `infrastructure/sample-data/simulation-demo/honggildong/README.md:77`, `infrastructure/sample-data/simulation-demo/seed.py:29` |

- 점수에서만 뺀 것이고 감사 판정은 바뀌지 않았다. 배포 DB에서 비밀번호를 바꾸지 않았다면, 시드가 적용된 서버가 외부에 열려 있는 동안 저장소를 읽을 수 있는 사람은 운영자 계정으로 로그인할 수 있다.
- 제거할 때 볼 점: 마이그레이션 파일을 지워도 이미 적용된 DB에는 두 계정과 권한 행이 남는다. DB에서 계정을 지우거나 비밀번호 해시를 바꾸는 조치가 따로 필요하다. 시드는 로컬·테스트 전용 Flyway 위치로 옮기고, 운영자 계정은 배포 때 비공개로 주입한 값으로 만든다. 위 표의 문서·스크립트·테스트에 적힌 값도 함께 바꾼다.
- 제외가 점수에 준 영향: KISA 23번과 30번이 미적용에서 부분으로 바뀌었다. OWASP 두 기준의 점수는 바뀌지 않았다(4.3).

## 11. 수정과 검증 결과 — PR #1123, PR #1125

감사 뒤에 감사 기록 18건을 고친 PR 두 개가 develop에 병합됐다. 이 절의 파일:줄은 11.4의 표를 빼고 모두 현재 develop(`7abbd7a03`) 기준이다. 이 문서를 고치면서 직접 확인한 것은 PR·이슈의 상태와 병합 커밋, CI 실행 결과(GitHub 기록), 현재 소스의 수정 위치다. 단위 테스트 건수와 홈랩 E2E 관측값, 측정값은 PR 본문에 적힌 기록을 옮긴 것이고 다시 실행하지 않았다.

| PR | 이슈 | 고친 건 | 병합 | 규모 | CI 전체 실행 |
|---|---|---|---|---|---|
| #1123 | #1122 | SA-02, SA-03, SA-04 | 2026-12-05 13:10 UTC, 병합 커밋 `f1001b8a3` | 커밋 3개, 파일 22개 | run 47516369020 성공 |
| #1125 | #1124 | SA-05, SA-06, NV-02\~NV-09, NV-11\~NV-15 | 2026-12-05 16:16 UTC, 병합 커밋 `7abbd7a03` | 커밋 22개, 파일 73개 | run 47533186391 성공. CodeRabbit CLI 지적을 반영한 뒤 run 47536808311 성공 |

CI 전체 실행은 수동 실행(workflow_dispatch)으로 서비스 5개(web, core, ai, content, operations)의 테스트와 선택된 HTTP 시스템 시나리오를 돌린 것이고, 세 실행 모두 Required CI가 성공했다. 2026-12-06 확인 시점에 main에는 두 병합 커밋이 없다. 시연 서버는 main 이미지를 배포하므로 main 병합과 배포가 남았다(7절).

### 11.1 PR #1123 — SA-02, SA-03, SA-04

| ID | 심각도 | 감사 때 확정한 문제 | 수정 내용(현재 develop의 파일:줄) | 확인 결과 | 연결한 기준 항목 |
|---|---|---|---|---|---|
| SA-02 | 중간 | Fork 생성이 운영이 제한한 원작 회차 본문을 Fork 소유자에게 돌려준다 | 상속이면서 제한인 회차를 함수 하나로 판정한다(`[content]/episode/domain/RestrictedInherited.kt:4`). 발행 회차 목록(`[content]/publication/service/PublicationService.kt:67`)과 소유자 회차 응답(`[content]/episode/service/EpisodeService.kt:184`)에서 그 회차의 본문을 비운다. Q&A 범위(`[content]/context/service/QaScopeService.kt:27`), Q&A 근거(`[content]/context/service/ManuscriptQaService.kt:100`), 원고 검색 색인(`[content]/manuscript/service/ManuscriptIndexJob.kt:23`), 자율 연재 요약(`[content]/serial/service/SerialSummaryService.kt:39`, `:71`)에서는 그 회차를 뺀다 | 수정됨(PR #1123, 커밋 `05012264a`). Fork가 복사해 둔 판본의 본문을 읽는 경로를 아래 표대로 모두 따라갔고, Fork 소유자에게 본문이 나가는 경로를 찾지 못했다 | OWASP A01, KISA 19번 |
| SA-03 | 중간 | EPUB 내보내기가 같은 이미지 표식마다 이미지 바이트를 다시 읽어 메모리에 쌓는다 | 이미지 ID마다 한 번만 읽고 EPUB 이미지 항목 하나를 여러 표식이 함께 쓴다(`[content]/manuscript/domain/EpubManuscriptWriter.kt:57`, `:68`, `:74`). 읽지 못한 ID도 다시 읽지 않는다 | 수정됨(PR #1123, 커밋 `05012264a`). 내보내기 한 번이 읽는 이미지 수는 본문에 있는 서로 다른 ID 수를 넘지 않고, 회차당 이미지는 10장까지다(`[content]/attachment/service/AttachmentService.kt:231`). 이미지 ID는 문자열 그대로 비교하므로(`[content]/attachment/entity/ContentImage.kt:11`) 대소문자만 바꾼 표식으로 같은 이미지를 다시 읽게 할 수 없다 | OWASP A10. KISA는 직접 대응 항목 없음 |
| SA-04 | 중간 | EPUB 원고 가져오기가 회차당 10장 저장 한도를 넘는 이미지까지 모두 전체 디코딩한다 | 회차마다 앞에서 10장까지만, 그리고 기존 이미지와 합쳐 10장이 찰 때까지만 검사와 업로드를 시도한다(`[content]/manuscript/service/ManuscriptImportService.kt:280`, `:285`). 나머지는 디코딩하지 않고 빠진 이미지로 센다 | 수정됨(PR #1123, 커밋 `05012264a`). 가져오기에서 전체 디코딩을 부르는 곳은 한 곳이고(`[content]/manuscript/service/ManuscriptImportService.kt:333`) 285행의 상한 안에서만 불린다. 요청 하나의 디코딩은 회차 300개(`[content]/manuscript/domain/EpubManuscript.kt:122`) × 10장 = 3,000번을 넘지 않는다. 수정 전에는 약 25만 번까지 가능했다. 미리보기는 디코딩하지 않는다 | OWASP A10. KISA는 직접 대응 항목 없음 |

경로 줄임은 4.3과 같다.

확인 방법:

- 수정 커밋 `05012264a`의 변경(파일 20개: 소스 10, 테스트 8, 설계 문서 2)을 읽고, 감사 기록의 경로를 수정된 소스에서 한 단계씩 다시 따라갔다. 병합 뒤에는 표의 근거 줄을 현재 develop에서 다시 대조했다.
- SA-02는 고친 줄만 보지 않았다. Fork는 제한 회차의 본문을 여전히 복사해 두므로, 그 판본을 읽는 코드를 모두 찾아 경로마다 Fork 소유자에게 본문이 나가는지 봤다. 찾은 범위는 판본 엔티티·저장소를 쓰는 파일 18개, 발행 회차 목록을 부르는 12곳, 판본 테이블을 직접 읽는 SQL 1곳(검색 색인 대조)이고 수정 커밋에서 센 수다. PR #1125가 더한 발행 회차 묶음 조회(`[content]/publication/service/PublicationService.kt:60`)도 같은 변환(`[content]/publication/service/PublicationService.kt:67`)을 거친다.
- 테스트(PR #1123 본문의 기록): 관련 단위 테스트 134개 통과. 독립 검증에서 변경 테스트 8개 클래스 112개 통과, 새 회귀 테스트 9개는 수정 전 코드에서 실패하는 것을 확인.
- CI: 전체 수동 실행 run 47516369020에서 Required CI 성공(GitHub 기록으로 확인).
- 홈랩 E2E(PR #1123 본문의 기록): SA-02는 관리자가 원작 2화를 운영 제한하고 작가가 3화 기준으로 Fork를 만들었을 때 Fork 집필실의 2화 본문이 0자이고 1화와 3화는 정상이었으며 독자 회차 목록에서도 2화가 빠졌다. SA-03은 같은 이미지 표식 2개가 있는 회차를 EPUB로 내보냈을 때 이미지 항목이 1개였다. SA-04는 이미지 12장 EPUB를 가져왔을 때 미리보기에 경고가 나오고 등록 뒤 그 회차의 이미지가 10개(기존 1, 가져온 9)였다.

SA-02에서 따라간 읽기 경로:

| Fork 소유자의 경로 | 현재 동작 | 근거 |
|---|---|---|
| Fork 생성 응답, 소유자 작품 조회(REST와 MCP) | 제한된 상속 회차는 번호와 제목만 있고 본문은 빈 문자열 | `[content]/publication/service/PublicationService.kt:67`, `[content]/work/service/WorkService.kt:254` |
| 소유자 회차 목록과 단건 조회(REST와 MCP) | 초안 칸과 저장 버전 칸의 본문이 빈 문자열 | `[content]/episode/service/EpisodeService.kt:184-187` |
| 작품 이력의 저장 버전 목록 | Fork가 복사한 판본은 저장 버전이 아니라서 목록에 없음 | `[content]/fork/service/ForkService.kt:69`, `[content]/episode_version/service/EpisodeVersionService.kt:33` |
| 소유자 문맥과 발행 원고(AI 집필, MCP) | 발행 회차 목록을 거쳐 본문이 빈 문자열 | `[content]/context/service/ContextService.kt:29`, `:56` |
| Q&A 범위와 검색 근거 | 범위에서 빠지고, 색인에 남아 있는 조각도 근거로 쓰지 않음 | `[content]/context/service/QaScopeService.kt:27`, `[content]/context/service/ManuscriptQaService.kt:100` |
| 원고 검색 색인과 임베딩 | 다음 정기 대조부터 색인 대상에서 빠짐 | `[content]/manuscript/service/ManuscriptIndexJob.kt:23` |
| 자율 연재 요약과 문맥 | 요약을 만들지 않고, 저장된 요약도 싣지 않음. 문맥의 회차 본문은 발행 회차 목록을 거침 | `[content]/serial/service/SerialSummaryService.kt:39`, `:71`, `[content]/serial/service/SerialRunner.kt:164` |
| 원고 내보내기 | 상속 회차는 전체 내보내기에서 빠지고, 회차를 지정하면 403 | `[content]/manuscript/service/ManuscriptExportService.kt:31-32` |
| 회차 이미지 | 상속 회차의 이미지 목록은 비어 있음. 본문이 비어 있어 원작 이미지 내려받기는 404 | `[content]/attachment/service/AttachmentService.kt:245`, `:272`, `:277` |
| 원고로 세계관 만들기 | 상속 회차가 있는 작품은 422, 발행본 갱신은 상속 회차를 뺌 | `[content]/world/service/ManuscriptBuildSnapshot.kt:26`, `[content]/episode/repository/EpisodeCurrentRepository.kt:55` |
| 상속 회차 수정·삭제·복원·발행 변경 | 403. 상속 여부는 뷰가 체크포인트로 계산하므로 소유자가 상속 상태를 바꿀 수 없음 | `[content]/episode/service/EpisodeService.kt:80`, `:105`, `[content]/episode_version/service/EpisodeVersionService.kt:57`, `[content]/publication/service/PublicationService.kt:100`, `backend/content-service/src/main/resources/db/migration/episode/V46__episode_restriction.sql:9` |

수정 뒤에도 남는 점(제목과 작가의 말, 복사해 둔 본문, 내보내기 전체 크기, 디코딩 상한)은 12.2에 있다.

### 11.2 PR #1125 — 확정 2건과 검증 필요 13건

건별 수정 내용과 위치는 2절과 3절의 표에 있다. 이 절은 수정 커밋과 검증 기록이다.

- 변경 규모: 커밋 22개, 파일 73개. API 경로, DB 스키마, 마이그레이션은 바뀌지 않았다. 한도를 넘으면 429, 개수 상한을 넘으면 409로 거절한다.
- CI: 전체 수동 실행 run 47533186391 성공. CodeRabbit CLI 지적을 반영한 뒤 run 47536808311 성공(GitHub 기록으로 확인).
- 단위 테스트(PR #1125 본문의 기록): 수정 작업에서 바꾼 클래스의 테스트가 Content 292건, Core 23건, 프런트 vitest 39건 통과. CodeRabbit CLI 지적을 반영한 뒤 Content 166건, Core 20건 통과. 두 묶음은 겹칠 수 있어 합치지 않았다. 재현 테스트는 수정 전 코드에서 실패하는 것을 확인.
- 독립 검증(PR #1125 본문의 기록): 확정 결함 없음.
- CodeRabbit CLI 리뷰: 지적 7건 가운데 6건 수정, 1건 기각(5.6).
- 홈랩 E2E(PR #1125 본문의 기록): 통합 브랜치를 빌드해 띄운 스택에서 건별로 확인했다. 결과는 아래 표에 있다. NV-02는 AI가 비공개 문장을 그대로 옮기는 상황을 실제 모델로 재현할 수 없어 E2E를 하지 못했고 단위·통합 테스트로만 확인했다.
- 결정: NV-05는 메일을 먼저 보내고 그 뒤에 저장하는 순서를 택했다. 한도 카운터는 프로세스 메모리에 둔다(12.2).

| ID | 수정 커밋 | 홈랩 E2E 관측(PR #1125 본문의 기록) |
|---|---|---|
| SA-05 | `742156753` | 원작을 따르는 Fork의 작성자 문맥에서 설정이 8개였다가 원작을 삭제 상태로 바꾸자 0개, 되돌리자 8개 |
| SA-06 | `79cd4dfdf`, `6a0d7e74d` | 가입된 이메일로 가입을 요청하면 202와 "이미 가입된 이메일입니다" 안내 메일 |
| NV-02 | `d692a05e5`, `49d3bfe7f` | 하지 못함. 실제 모델로 재현할 수 없어 단위·통합 테스트로만 확인 |
| NV-03 | `0e5e63c20` | 집필 AI 동시 4건에서 4번째가 23ms 만에 429 |
| NV-04 | `a5e292288`, `e087a0099` | 이미지 생성 동시 요청에서 3건은 202, 4번째는 429 |
| NV-05 | `70d42201e`, `c0edbb4fb` | 가입 뒤 재발송하면 메일 2통이 오고 이전 링크는 400, 최신 링크는 204. 메일 서버를 멈추고 가입하면 503이고 가입 후보가 생기지 않음. 재발송은 202 |
| NV-06 | `dabc9f45d` | 공격 EPUB의 미리보기를 0.7초 안에 거절(NV-07과 함께 확인) |
| NV-07 | `c9722e4d7` | 공격 EPUB의 미리보기를 0.7초 안에 거절(NV-06과 함께 확인) |
| NV-08 | `0e5e63c20` | NV-03과 같은 상한이고 같은 확인 |
| NV-09 | `f26277862` | 공개 작품 목록 정상(11편) |
| NV-11 | `98c9590f5` | 작품 표지를 2회 교체하면 객체 저장소에 최신 객체 1개만 남고, 표지를 지우면 0개. 카드 참고 파일 31개를 올리면 201이 30번, 409가 1번 |
| NV-12 | `cf4d4e3ad`, `1d35ca071` | 카드 이미지 501장을 올리면 201이 500번, 409가 1번(`WORLD_CARD_IMAGE_LIMIT`). 테스트로 만든 행과 객체 500개는 지웠다 |
| NV-13 | `be5fc69f7` | `<img onerror>`와 style 공격 입력에서 미리보기의 img 요소 0개, 스크립트 실행 없음. 굵게는 정상 렌더 |
| NV-14 | `cde152d30`, `8f3a1bc5e` | 같은 클라이언트의 로그인 15회에서 401이 11번, 429가 4번. 다른 클라이언트는 401. X-Forwarded-For 없이도 429 |
| NV-15 | `77ff3eef9`, `1cdecdade` | 기기 12대를 등록하면 10대가 남음(가장 오래된 2대 해제) |

나머지 커밋 `aa60ede78`은 NV-14의 한계와 대안을 `infrastructure/README.md`에 적은 문서 커밋이다(5.6의 7번).

### 11.3 수정이 점수에 준 영향

PR #1123으로 OWASP Top 10:2025의 A10이 미적용에서 부분으로 바뀌어 통제 있음이 7/10에서 8/10이 됐다. PR #1125로 A01과 A07이 부분으로 바뀌어 10/10이 됐고, KISA는 19번과 33번이 부분으로 바뀌어 39/41에서 41/41이 됐다. LLM 기준은 10/10 그대로다. 가중 점수는 50.0%, 65.0%, 79.3%가 됐고 엄격 점수(0/10, 3/10, 24/41)는 바뀌지 않았다(4.3).

### 11.4 감사 대상 커밋에서의 확정 건 위치와 재현 근거(수정 전 기록)

아래 표는 감사 대상 커밋(`7ae3e599c`) 기준의 기록이고 파일:줄도 그 커밋 기준이다. 다섯 건 모두 수정됐다.

| ID | 심각도 | 위치(파일:줄) | 영향 | 재현 근거 요약(소스 판독) | 권장 조치 |
|---|---|---|---|---|---|
| SA-02 | 중간 | `backend/content-service/src/main/kotlin/ai/storyfork/content/fork/service/ForkService.kt:62` 제한 회차를 빼지 않는 prefix<br>`backend/content-service/src/main/kotlin/ai/storyfork/content/fork/service/ForkService.kt:69` 본문 복사<br>`backend/content-service/src/main/kotlin/ai/storyfork/content/publication/service/PublicationService.kt:53` 제한 회차도 본문 포함<br>`backend/content-service/src/main/kotlin/ai/storyfork/content/work/service/WorkService.kt:247` 작가용 응답은 독자 필터 없음 | 원작 작가가 아닌 회원이 Fork를 만들어 운영이 제한한 회차 본문을 읽는다. 범위는 제한된 회차 본문 열람이고 쓰기나 다른 계정 접근은 없다. | ForkService.create는 기준 회차만 제한 여부를 보고(56행) 기준 이하 발행 회차 전체를 복사한다. 작가용 응답(WorkService.view의 public=false)은 readerEpisodes를 거치지 않는다. | 상속이면서 제한인 회차의 본문을 작가용 응답에서도 비운다(PublicationService.kt:53 한 줄). 회차 조회·내보내기·MCP·소유자 문맥 경로도 같은 판정을 쓰는지 점검한다. |
| SA-03 | 중간 | `backend/content-service/src/main/kotlin/ai/storyfork/content/manuscript/domain/EpubManuscriptWriter.kt:64-68` 표식마다 새 항목으로 보관<br>`backend/content-service/src/main/kotlin/ai/storyfork/content/manuscript/service/ManuscriptExportService.kt:41` 호출마다 이미지 다시 읽기<br>`backend/content-service/src/main/kotlin/ai/storyfork/content/episode/service/EpisodeService.kt:135` 표식은 ID 집합만 검사 | 요청 하나가 공유 JVM에 수 GiB의 메모리를 요구해 같은 서비스를 쓰는 다른 사용자 요청이 실패할 수 있다. 데이터 유출이나 영구 손상은 없다. | 본문 40,000자에 46자 표식 약 869개가 들어가고 이미지 한 장은 10 MiB까지다. write는 표식마다 저장소에서 바이트를 새로 읽어 별도 항목으로 담고 전체를 메모리에서 ZIP으로 만든다. 표식 수·총 바이트 상한이 없다. | 이미지 ID별로 한 번만 읽어 같은 파일을 재사용하고 내보내기 한 번의 이미지 총 바이트에 상한을 둔다. |
| SA-04 | 중간 | `backend/content-service/src/main/kotlin/ai/storyfork/content/manuscript/service/ManuscriptImportService.kt:282` 이미지 전부를 upload에 전달<br>`backend/content-service/src/main/kotlin/ai/storyfork/content/manuscript/service/ManuscriptImportService.kt:328` 한도 검사 전에 디코딩<br>`backend/content-service/src/main/kotlin/ai/storyfork/content/attachment/helper/AttachmentUploadHelper.kt:71` 전체 디코딩<br>`backend/content-service/src/main/kotlin/ai/storyfork/content/attachment/service/AttachmentService.kt:210` 10장 한도 검사 위치 | 요청 하나가 공유 JVM의 CPU와 힙을 오래 점유해 다른 사용자의 콘텐츠 기능을 늦추거나 멈출 수 있다. 데이터 유출이나 영구 손상은 없다. | save가 회차의 이미지 참조 전부를 upload에 넘기고 upload는 validateImage(전체 디코딩)를 먼저 부른다. 10장 한도는 그 뒤 createEpisodeImage 안에서만 검사한다. 같은 파일을 반복 참조해도 중복 제거가 없다. | 회차당 10장까지만 upload를 호출하고 나머지는 디코딩 없이 빠진 이미지로 센다. |
| SA-05 | 낮음 | `backend/content-service/src/main/kotlin/ai/storyfork/content/world/service/WorldService.kt:85` historyForContext에 삭제 검사 없음<br>`backend/content-service/src/main/kotlin/ai/storyfork/content/context/service/ContextService.kt:34` 문맥 조립<br>`backend/content-service/src/main/kotlin/ai/storyfork/content/context/controller/ContextController.kt:19` 익명 공개 경로 | 삭제된 원작의 설정 이름·본문·태그·근거가 Fork의 공개 문맥으로 계속 읽힌다. 노출되는 것은 삭제 전에 이미 공개였던 설정뿐이다. | 같은 파일의 readingDocuments(61행)와 followingSettings(77행)에는 원작 삭제 검사가 있고 historyForContext(83-86행)에는 없다. | historyForContext에 같은 원작 삭제 검사를 넣는다. |
| SA-06 | 낮음 | `backend/core-service/src/main/kotlin/ai/storyfork/core/auth/service/SignupService.kt:59` 가입된 주소면 메일 전송 전에 CONFLICT<br>`backend/core-service/src/main/kotlin/ai/storyfork/core/auth/controller/AuthExceptionHandler.kt:36` CONFLICT를 409로 변환<br>`backend/core-service/src/main/kotlin/ai/storyfork/core/auth/controller/SignupController.kt:28` 정상 경로는 202<br>`backend/core-service/src/main/kotlin/ai/storyfork/core/auth/config/AuthSecurityConfig.kt:63` 익명 허용 경로 | 익명 방문자가 특정 이메일의 가입 여부를 알 수 있다. 비밀번호와 세션은 노출되지 않는다. 표적 피싱이나 자격 대입 대상 선별에 쓰일 수 있다. | 가입된 주소는 메일 전송 전에 409, 미가입 주소는 202가 돌아온다. 로그인(SessionService.kt:52)·비밀번호 찾기·인증 메일 재발송은 같은 정보를 숨기는데 가입 경로만 드러낸다. 이 409는 Core README(23행)와 프런트(signup.ts:12)가 적어 둔 화면 계약이다. | 가입된 주소에도 202를 돌려주고 그 주소로 안내 메일을 보낸다. 프런트의 중복 이메일 표시와 Core README의 계약 문장을 함께 고친다. |

## 12. 남은 위험

수정과 검증 뒤에 남은 위험이다. 코드 밖 설정에 달린 것, 수정된 건에 남은 한계, 받아들인 것으로 나눴다. 4절 판정표의 "(12절)"은 이 절을 가리킨다.

### 12.1 코드 밖 운영 설정

저장소의 코드로 닫을 수 없고 운영 설정을 확인하거나 바꿔야 하는 것이다.

| 위험 | 확인한 것 | 확인하지 못한 것과 남은 일 |
|---|---|---|
| CloudFront에서 EC2로 가는 구간과 EC2 직접 접근(NV-01) | 저장소의 web nginx는 80번 평문만 듣는다(`frontend/nginx.conf:14`). 시연 배포 문서는 CloudFront가 `/api/*`를 EC2 80번으로 보낸다고 적는다(`infrastructure/README.md:156`) | CloudFront 오리진 프로토콜 정책, EC2 보안 그룹 80번 인바운드의 허용 출발지, 호스트 nginx의 443·인증서 설정. 80번이 모든 주소에 열려 있으면 평문 구간이 생기고 CloudFront를 거치지 않는 직접 접속이 된다 |
| GHCR 권한과 브랜치 보호(NV-10) | CD가 레지스트리에 이미 있는 tree 태그를 출처 대조 없이 브랜치 태그로 승격한다(`.github/workflows/publish-images.yml:75`, `.github/workflows/publish-images.yml:97`). develop과 main에 브랜치 보호 규칙과 ruleset이 없고, develop-cd와 production-cd environment에는 배포 브랜치 제한만 있다(2026-12-06 GitHub API 조회) | GHCR 패키지에 쓸 수 있는 주체. 브랜치 보호 설정과 승격 때의 digest·attestation 대조가 남았다 |
| 로그인 요청 제한의 집계 단위(NV-14) | 시연 서버의 호스트 nginx가 `X-Forwarded-For`를 접속 주소로 덮어써 넘긴다. 그래서 CloudFront를 거친 요청은 클라이언트가 아니라 엣지 주소별로 집계되고 같은 엣지의 사용자가 한도를 나눠 쓴다(`infrastructure/README.md:158`, 수정 작업이 2026-12-05 시연 서버에서 읽기 전용으로 확인한 기록) | 호스트 nginx가 클라이언트 주소를 넘기도록 바꾸는 일이 남았다(대안은 같은 문서에 있다). 그 대안도 80번이 CloudFront 요청만 받을 때만 클라이언트별 집계가 된다 |
| OpenAI 예산 | 코드의 한도는 회원별 횟수뿐이다(집필 AI·AI 제안 동시 3건·분당 30건, 이미지 생성 진행 중 3건). 총비용 상한은 코드에 없다 | OpenAI 프로젝트의 월 예산 한도와 경보 설정 여부 |
| 객체 저장소 버킷 쿼터 | 코드에는 개수 상한만 있고 회원별 바이트 총량 한도가 없다(`[content]/attachment/service/AttachmentService.kt:25`) | 버킷의 용량 쿼터 설정 여부 |
| JVM 힙 | EPUB 가져오기는 해제 합계 200 MiB까지 받는다(`[content]/manuscript/domain/EpubManuscript.kt:49`). 한도 안의 입력을 파싱하는 메모리와 EPUB 내보내기의 메모리는 Content의 JVM 힙에서 쓴다. 저장소의 Compose 파일과 Dockerfile에서 Kotlin 서비스의 JVM 힙 옵션과 컨테이너 메모리 상한을 찾지 못했다(저장소 검색) | 시연 서버 Content 컨테이너의 힙 크기와 한도 안 입력의 실제 메모리 사용량 |
| main 병합과 시연 서버 배포 | 2026-12-06 확인 시점에 main에는 PR #1123과 PR #1125의 병합 커밋이 없다. 시연 서버 배포는 main 이미지로 한다(`.github/workflows/publish-images.yml:230`) | 시연 서버에 떠 있는 이미지. main 병합과 배포가 남았다 |

### 12.2 수정된 건에 남은 한계

| ID | 남은 한계 |
|---|---|
| SA-02 | 가리는 것은 본문이다. 제한된 상속 회차의 제목과 작가의 말(최대 2,000자)은 Fork 소유자 응답에 그대로 실린다(`[content]/publication/service/PublicationService.kt:67`, `[content]/episode/service/EpisodeService.kt:186`). 제목을 남기는 것은 설계 문서에 적힌 결정이고, 작가의 말까지 가릴지는 팀이 정할 일이다. Fork는 제한 회차의 본문을 여전히 복사해 저장한다(`[content]/fork/service/ForkService.kt:69`). 그래서 판정이 읽는 경로마다 들어가 있고(판정 함수 1개, 호출 7곳), 복사된 판본을 읽는 경로를 새로 만들 때 같은 판정을 넣어야 한다. 원고 검색 색인에서는 다음 정기 대조 때 빠지고 그 사이에는 Q&A 범위와 근거 단계가 걸러 낸다 |
| SA-03 | 내보내기 한 번의 전체 크기 상한과 스트리밍 응답이 없다. EPUB 전체를 메모리에서 만들기 때문에 회차마다 서로 다른 이미지를 10장씩 올린 작품은 회차 수 × 최대 100 MiB를 요청 하나가 붙잡는다 |
| SA-04 | 요청 하나의 디코딩 상한은 3,000번(장당 최대 1,600만 화소)이고 동시 요청 수 제한은 없다. 기존 회차에 EPUB를 가져올 때 이미지 DB 장애가 나면 그 회차 전체가 실패한다 |
| SA-06 | 가입된 주소와 새 주소의 응답 시간 차이는 측정하지 않았다. 가입된 주소로 가입을 요청하면 그 주소로 안내 메일이 가고, 횟수는 요청 제한(NV-14)이 묶는다 |
| NV-02 | 검사는 독자에게 안 보이는 카드 본문을 30자 이상 그대로 옮긴 경우만 잡고 바꿔 쓴 내용은 잡지 못한다. 반대로 AI가 비공개 카드 문장을 30자 이상 그대로 옮기면 정상 회차도 발행이 보류된다(오탐). 실행 중에 원작자가 숨긴 이어받는 원작 카드는 다시 판정하지 않는다(`[content]/serial/service/SerialRunner.kt:308-313`). 독자 제안 글과 비공개 설정을 한 요청에 넣고 소유자 확인 없이 발행하는 흐름은 그대로다. 홈랩 E2E로 재현하지 못해 단위·통합 테스트로만 확인했다 |
| NV-03, NV-08 | 집필 AI와 AI 제안의 한도를 서비스별로 따로 세어 회원 한 명이 합쳐 동시 6건까지 부를 수 있다(`[content]/writingai/service/WritingAiService.kt:49`, `[content]/proposal/service/ProposalService.kt:44`). 카운터는 프로세스 메모리에 있어 Content 인스턴스가 여럿이면 한도가 인스턴스 수만큼 늘어난다(`[content]/_common/helper/MemberLimiter.kt:9-10`). 크레딧 예약은 연결하지 않았다 |
| NV-04, NV-12 | 한도 확인과 기록을 한 줄로 세우는 잠금이 프로세스 하나 안에서만 유효하다(`[content]/imagegeneration/service/ImageJobService.kt:35`, `[content]/world/service/WorldCardImageService.kt:35-36`). Content 인스턴스가 여럿이면 한도를 넘길 수 있다 |
| NV-05 | 익명 경로(가입, 인증 메일 재발송, 비밀번호 찾기)만 옮겼다. 로그인한 회원의 이메일 변경 요청은 아직 회원 행을 잠근 트랜잭션 안에서 메일을 보낸다(`[core]/auth/service/ProfileService.kt:86-93`) |
| NV-07 | 해제 합계 200 MiB 한도 안의 입력은 그대로 파싱한다. 그 비용은 JVM 힙에 달려 있다(12.1) |
| NV-09 | SQL 문 수만 고정했다. 목록 요청마다 공개 작품 전체를 읽어 메모리에서 정렬하고 페이지를 자른다(`[content]/work/service/WorkService.kt:70`, `[content]/work/service/WorkService.kt:78`). 랭킹은 요청마다 다시 세고 캐시가 없다(`[content]/work/service/WorkService.kt:95`). 작품 id를 IN 목록 하나로 읽어 공개 작품이 PostgreSQL 바인드 인자 한도 32,767에 가까워지면 나눠 읽어야 한다(`[content]/work/service/WorkService.kt:273`) |
| NV-11 | 회원별 바이트 총량 한도가 없다. 표지 객체 삭제가 실패하면 로그만 남기고 객체가 남으며 자동 정리가 없다(`[content]/attachment/service/AttachmentService.kt:208-209`) |
| NV-12 | 바이트 총량 한도가 없다. 올린 카드 이미지는 지우지 않으므로 상한은 늘어나는 양만 막는다(`[content]/world/service/WorldCardImageService.kt:21`). DB 기록이 실패하면 올린 객체가 남는다(`[content]/world/service/WorldCardImageService.kt:43`) |
| NV-13 | 번들 안의 DOMPurify 2.3.3은 그대로다. 미리보기에서 그 정화기에 닿는 것을 편집기가 만든 마크업으로 줄였다(`frontend/src/presentation/shared/MarkdownEditor.tsx:46-48`). dompurify의 Dependabot 경보 21건은 열려 있다(5.3) |
| NV-14 | 주소별 요청 제한이고 계정별 실패 횟수 잠금과 지연은 없다. 집계 단위는 앞단 프록시가 넘기는 주소에 달려 있다(12.1) |

SA-05, NV-06, NV-15는 남은 한계로 적은 것이 없다.

### 12.3 받아들인 위험과 그 밖에 남은 것

- SA-01(공개된 비밀번호를 쓰는 시드 운영자 계정과 샘플 회원 계정): 위험 수용. 시연용 샘플 데이터라 팀 결정(2026-12-05)으로 평가 범위에서 뺐고 운영 배포 때 제거한다(10절).
- 운영 하드닝 34개 항목(8.3): 취약점으로 판정하지 않았지만 실제 사용자를 받기 전에 정리할 과제다.
- 의존성과 정적 분석 경보: Dependabot 열린 경보 37건(5.3), CodeQL 열린 경보 45건(확정으로 이어진 것 0, 5.4). Kotlin 서비스의 Gradle 의존성은 미점검이다(HD-15).
- 감사하지 않은 변경: 감사 대상 커밋 뒤에 develop에 들어온 커밋 72개 가운데 수정 PR 두 개에 속하지 않는 39개는 보지 않았다. 수정 PR도 감사 기록의 경로가 막혔는지만 확인했다.
- 점수의 한계: 통제 있음 100%는 대상 항목마다 통제를 확인했다는 뜻이다. 부분으로 판정한 항목(OWASP Top 10:2025 10개, LLM Top 10 7개, KISA 17개)에는 이 절의 위험이나 8절의 하드닝 과제가 하나 이상 연결돼 있다.
