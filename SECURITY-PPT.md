# STORYFORK 보안 점검 발표 재료

슬라이드 한 장마다 제목, 큰 숫자, 설명 세 줄 이하, 각주를 적었다. 수치의 원자료와 집계 조건은 `SECURITY.md`에 있다. 감사일 2026-12-05, 감사 대상 커밋 `7ae3e599c`. 점수와 건수는 감사 뒤의 수정(PR #1123, PR #1125)이 병합된 develop `7abbd7a03`을 기준으로 2026-12-06에 다시 계산한 값이다. 차트용 데이터는 맨 아래 CSV 블록에 있다. 점수의 메인 숫자는 통제 있음이고, 가중 점수와 엄격 점수는 슬라이드 2의 표와 각 슬라이드의 각주, CSV에 있다. 이전 단계의 값도 슬라이드 2의 각주와 CSV에 있다.

---

## 슬라이드 1. 점검 방법

> **기준 3개 · 점검 단위 196개 · 후보 22건 모두 독립 재검증**

1. 기준: OWASP Top 10:2025, OWASP Top 10 for LLM Applications 2025, KISA·행정안전부 구현단계 보안약점 49개 항목. 이 세 기준으로 점검했다.
2. 도구: security-audit-skill의 다중 에이전트(정찰 → 사냥 → 비평 → 검증)와 CodeRabbit Secure Deep Scan. 스캐너 지적은 단서로만 쓰고 다시 판정했다.
3. 독립 재검증: 후보는 찾은 에이전트가 아닌 검증자가 판정하고, 남긴 기록은 또 다른 검증자가 한 번 더 확인했다. 감사는 코드를 실행하지 않고 소스만 읽었다. 감사 뒤의 수정은 테스트와 CI, 홈랩 E2E로 따로 확인했다.

각주:

- 에이전트 호출 79회(상한 80회): 정찰 6, 헌터 21, 비평가 9, 후보 검증 22, 기록 재검증 21. 출처: 산출물 폴더 `REPORT.md` 1절.
- 점검 단위 196개 = 2차가 직접 본 99개 + 1차 결과를 유지한 97개. 출처: `coverage-ledger.json`, `SECURITY.md` 9절.
- 기준 출처: [owasp.org/Top10/2025](https://owasp.org/Top10/2025/), [genai.owasp.org/llm-top-10](https://genai.owasp.org/llm-top-10/), 행정안전부고시 제2025-1호 별표 3과 KISA 「소프트웨어 보안약점 진단가이드」(2021.11 개정). `SECURITY.md` 4.1.
- 결과: 확정 6건, 검증 필요 15건, 기각 1건. 최종 상태는 수정됨 18건, 위험 수용 1건(SA-01, 시연용 샘플 데이터), 코드 밖 남은 위험 2건(NV-01, NV-10)이다(슬라이드 12).

---

## 슬라이드 2. 기준별 점수 요약

> **통제 있음 OWASP 10/10 · LLM 10/10 · KISA 41/41 · 통제가 빠진 항목 0개**

1. 통제 있음은 통제를 코드·설정에서 확인한 항목 수다(적용 + 부분). 통제 있음은 문제 없음이 아니다. 부분으로 판정한 항목(10개, 7개, 17개)에는 남은 위험이 연결돼 있다.
2. 감사 뒤의 수정 18건이 병합된 develop `7abbd7a03` 기준 값이다. 시연용 샘플 데이터를 뺀 감사 시점에는 통제가 빠진 항목(미적용)이 OWASP 3개(A01, A07, A10)와 KISA 2개(19번, 33번)였다.
3. 시연용 샘플 데이터(SA-01)는 운영 배포 때 제거할 예정이라 팀 결정으로 평가 범위에서 뺐다(위험 수용). 빼기 전 감사 시점의 KISA는 통제 있음 37/41이었고 OWASP 두 기준은 같다.

| 기준 | 통제 있음(적용+부분) | 통제가 빠진 항목(미적용) | 적용 | 부분 | 해당 없음 | 가중 점수(부분 0.5) | 엄격 점수(적용만) |
|---|---|---|---|---|---|---|---|
| OWASP Top 10:2025 | 10/10 (100%) | 없음 | 0 | 10 | 0 | 5/10 (50%) | 0/10 (0%) |
| OWASP Top 10 for LLM Applications 2025 | 10/10 (100%) | 없음 | 3 | 7 | 0 | 6.5/10 (65%) | 3/10 (30%) |
| KISA·행정안전부 구현단계 보안약점 | 41/41 (100%) | 없음 | 24 | 17 | 8 | 32.5/41 (79.3%) | 24/41 (58.5%) |

각주:

- 계산 규칙: 대상 = 전체 − 해당 없음 − 미점검. 통제 있음 = (적용 + 부분) ÷ 대상. 가중 점수 = (적용 + 0.5 × 부분) ÷ 대상. 엄격 점수 = 적용 ÷ 대상.
- 판정 규칙: 적용은 통제가 코드에 있고, 그 항목에 연결된 열린 건이 없고, 연결된 수정 건에 남은 한계가 없고, 통제가 없다는 하드닝 기록이 없을 때만 준다. 수정된 건은 열린 건으로 세지 않지만, 수정 뒤의 한계가 남아 있으면 그 항목을 부분으로 둔다. 전문과 항목별 근거(파일:줄)는 `SECURITY.md` 4.2절부터 4.6절.
- 미점검은 0개다. 저장소 밖 설정에 달린 항목은 대상에서 빼지 않고 부분으로 셌다.
- 바뀐 과정(통제 있음): OWASP Top 10:2025는 감사 대상 커밋 7/10, PR #1123 반영 8/10, PR #1125 반영 10/10이다. KISA는 39/41, 39/41, 41/41이다. LLM 기준은 10/10 그대로다. 수정으로 적용이 된 항목은 없어 엄격 점수는 감사 때와 같다(`SECURITY.md` 4.3, 11.3).
- 범위에서 뺀 항목의 위치는 `SECURITY.md` 10절, 단계별 전후 비교는 4.3절, 남은 위험은 12절.
- 세 기준으로 점검한 결과이고, 기준을 충족했다는 선언이나 제3자 심사 결과가 아니다.

---

## 슬라이드 3. OWASP Top 10:2025

> **OWASP Top 10:2025: 통제 있음 10/10 · 통제가 빠진 항목 0개**

1. 10개 범주 모두 통제 있음이다. 10개 모두 부분 판정이고, 범주마다 코드 밖 건이나 수정 뒤의 한계, 하드닝 과제가 남아 있다.
2. 감사 시점에 미적용이던 3개가 수정으로 부분이 됐다. A10은 EPUB 확정 2건 수정(PR #1123), A01은 삭제된 원작의 설정 노출 수정, A07은 가입 응답 통일과 로그인 요청 제한 추가다(PR #1125).
3. 남은 것: A03·A04·A08에는 코드 밖 운영 설정 건(NV-01, NV-10)이 연결돼 있다. A07의 요청 제한은 주소별 집계라 계정별 잠금이 아니고, 시연 서버에서는 CloudFront 엣지 주소별로 집계된다.

각주:

- 출처: OWASP Top 10:2025, [owasp.org/Top10/2025](https://owasp.org/Top10/2025/). 프로젝트 페이지가 2025년판을 최신 공개판으로 적는다.
- 통제가 빠진 항목: 없음. 부분 10개의 이유: 코드 밖 건 연결 A03, A04, A08. 수정 건의 남은 한계 A01, A05, A06, A07, A10. 하드닝 기록만 A02, A09. 항목별 통제와 근거는 `SECURITY.md` 4.4.
- 연결된 건: A01은 SA-02, SA-05. A07은 SA-06, NV-14. A10은 SA-03, SA-04와 자원 한도 8건. A06은 NV-02, NV-03, NV-04. A05는 NV-13. A04는 NV-01. A08은 NV-10. A03은 NV-10, NV-13.
- 가중 점수 50%, 엄격 점수 0/10이다. 적용이 0개인 것은 통제가 없다는 뜻이 아니고, 남은 것 없이 닫힌 범주가 없다는 뜻이다.
- OWASP 항목은 넓은 범주라 건 하나가 범주 전체의 판정을 바꾼다.
- 시연용 샘플 데이터(SA-01)를 범위에서 빼도 이 기준의 판정과 점수는 같다.

---

## 슬라이드 4. OWASP Top 10 for LLM Applications 2025

> **OWASP LLM Top 10 2025: 통제 있음 10/10 · 통제가 빠진 항목 0개**

1. 10개 항목 모두 통제 있음이다. 적용 3(LLM04, LLM07, LLM09), 부분 7이고 미적용은 없다. 감사 때도 확정된 취약점이 연결된 항목은 없었다.
2. 수정한 것: 집필 AI·AI 제안·이미지 생성에 회원별 한도를 넣었다(LLM10). 자율 연재는 발행 직전에 비공개 카드 본문이 원고에 그대로 들어갔는지 검사한다(LLM01, LLM02, LLM06).
3. 남은 것: 발행 전 검사는 30자 이상 그대로 옮긴 문장만 잡고, 자율 연재는 여전히 소유자 확인 없이 발행한다. 이 검사(NV-02)는 실제 모델로 재현할 수 없어 홈랩 E2E를 하지 못했고 단위·통합 테스트로만 확인했다.

각주:

- 출처: [genai.owasp.org/llm-top-10](https://genai.owasp.org/llm-top-10/).
- 통제가 빠진 항목: 없음. 부분 7개의 이유: 수정 건의 남은 한계 LLM01, LLM02, LLM05, LLM06, LLM10. 하드닝 기록만 LLM03, LLM08.
- 연결된 건: LLM10은 NV-03, NV-04, NV-08. LLM01·LLM02·LLM06은 NV-02. LLM05는 NV-13. LLM03과 LLM08은 하드닝 메모(HD-20, HD-28, HD-09).
- 통제 있음 10/10은 10개 항목에 문제가 없다는 뜻이 아니다. 7개에는 수정 뒤의 한계나 하드닝 과제가 남아 있다. 가중 점수 65%, 엄격 점수 3/10이다.
- 수정으로 이 기준의 판정과 점수는 바뀌지 않았다. 수정 건이 연결된 5개 항목은 남은 한계 때문에 부분 그대로다.
- 항목별 통제와 근거는 `SECURITY.md` 4.5.

---

## 슬라이드 5. KISA·행정안전부 구현단계 보안약점

> **KISA 구현단계 49개 항목: 통제 있음 41/41 · 통제가 빠진 항목 0개**

1. 49개 가운데 8개는 해당 없음이다(XML·LDAP 질의, 메모리 직접 관리처럼 저장소에 표면이 없는 항목). 남은 41개 중 적용 24, 부분 17이고 미적용은 없다.
2. 감사 시점에 미적용이던 2개가 수정으로 부분이 됐다. 19번은 삭제된 원작의 설정 노출 수정, 33번은 로그인 요청 제한 추가다. 23번과 30번은 시연용 샘플 데이터를 범위에서 빼면서 부분이 됐다.
3. 자원·비용 한도 문제를 비롯한 11건은 KISA 항목에 직접 대응이 없어 수정 전에도 뒤에도 이 점수에 들어가지 않는다. KISA 점수만 보면 실제보다 좋아 보인다.

각주:

- 출처: 행정안전부고시 제2025-1호 「행정기관 및 공공기관 정보시스템 구축·운영 지침」 별표 3, KISA 「소프트웨어 보안약점 진단가이드」(2021.11 개정) 표 2-1. 항목 수 49개는 두 문서에서 확인했다.
- 유형별: 입력데이터 검증 및 표현 17(적용 13, 부분 1, 해당 없음 3), 보안기능 16(적용 6, 부분 10), 시간 및 상태 2(적용 1, 부분 1), 에러처리 3(부분 3), 코드오류 5(적용 2, 부분 1, 해당 없음 2), 캡슐화 4(적용 1, 부분 1, 해당 없음 2), API 오용 2(적용 1, 해당 없음 1).
- 통제가 빠진 항목: 없음. 부분 17개의 이유: 코드 밖 건 연결 22번, 32번. 수정 건의 남은 한계 4번, 19번, 33번, 36번. 하드닝 기록만 11개(18번, 20번, 23번, 26번, 29번, 30번, 34번, 37번, 38번, 39번, 45번).
- 33번의 남은 한계: 요청 제한은 주소별 집계이고 계정별 실패 횟수 잠금은 없다. 시연 서버에서는 CloudFront 엣지 주소별로 집계된다(`SECURITY.md` 12절).
- 23번과 30번을 적용이 아니라 부분으로 둔 이유: 범위 안 코드와 주석에서는 위반을 찾지 못했지만, CI·QA용 설정과 예시 환경 파일에 테스트·예시용 값이 적혀 있고 커밋 내용에서 비밀값을 찾는 스캐너 단계가 없다(HD-15). 빼기 전 감사 시점의 값은 통제 있음 37/41, 가중 74.4%.
- 항목 이름과 항목별 판정은 `SECURITY.md` 4.6. KISA에 대응이 없는 11건: NV-02부터 NV-09까지, NV-11, NV-12, NV-15. 가중 점수 79.3%, 엄격 점수 24/41이다.

---

## 슬라이드 6. 최근 보안 이슈 해결률

> **보안 관련 이슈·PR 39건 중 36건 해결 (92.3%)**

1. GitHub 이슈 494건과 PR 568건 전체에서 검색어로 후보를 뽑고 직접 읽어 보안 주제만 남겼다. 이슈와 그 해결 PR은 한 건으로 셌다.
2. 결함 수정 13건 중 12건, 통제 추가·강화 26건 중 24건 해결. 열림 2건, 병합되지 않고 닫힌 PR 1건.
3. 이 수치는 팀이 개발하면서 올리고 닫은 보안 작업이다. 이번 감사가 새로 찾은 건의 수정률(슬라이드 12)과는 다른 수치다.

각주:

- 집계 조건: `gh issue list --state all`, `gh pr list --state all`, 2026-10-27부터 2026-12-05까지. 상태는 2026-12-06에 다시 확인했다. 검색어 목록과 분류 규칙은 `SECURITY.md` 6.2.
- 39건 가운데 34건은 PR 자체이거나 닫는 PR이 연결돼 있다.
- 열린 2건: AWS 리소스·접속 키 정리(이슈 #1089), 누설 적발률 평가 세트(이슈 #885). Dependabot 갱신(PR #1115)은 병합돼 해결로 바뀌었다.
- 감사 뒤에 생긴 이슈·PR 6건(#1120부터 #1125까지)은 39건에 넣지 않았다.
- 분류에는 감사자의 판단이 들어간다. 원자료는 산출물 폴더 `parent/security-issues.json`.

---

## 슬라이드 7. 외부 스캐너 대조

> **CodeRabbit 지적 7건 → 재검증 확정 5 · 기각 1 · 검증 필요 1 (수정 5건 · 위험 수용 1건)**

1. 스캐너 판정을 그대로 쓰지 않았다. 건마다 독립 검증자가 감사 때 소스를 읽고 다시 판정했다.
2. 확정 5건 가운데 4건(CR-2, CR-3, CR-5, CR-7)과 검증 필요 1건(CR-6)은 감사 뒤 수정됐다. 1건(CR-1)은 시연용 샘플 데이터라 범위에서 뺐다(위험 수용).
3. GitHub 경보도 대조했다. Dependabot 열린 경보는 감사 때 109건에서 37건으로 줄었고 남은 것은 버전을 올리지 않았다. CodeQL 열림 45건에서 확정으로 이어진 것은 없다.

각주:

- CodeRabbit Secure Deep Scan 2026-12-05. CR-1은 SA-01, CR-2는 SA-02, CR-3은 SA-05, CR-5는 SA-04, CR-7은 SA-03, CR-6은 NV-07, CR-4는 기각. `SECURITY.md` 5.1.
- 기각 1건(CR-4)은 배포물에 들어가지 않는 목업 파일이다. 검증 필요였던 CR-6(NV-07)은 수정 작업에서 코드로 확인한 뒤 고쳤다.
- 수정은 PR #1123과 PR #1125로 develop에 병합됐고 테스트와 CI, 홈랩 E2E로 확인했다(`SECURITY.md` 11절).
- CR-1(SA-01)은 재검증에서 확정됐지만 시연용 샘플 데이터라 평가 범위에서 뺐다(`SECURITY.md` 10절).
- Dependabot(2026-12-06 재조회): 전체 117건(열림 37, 수정으로 닫힘 73, 자동 해제 7). 열린 경보는 high 8, medium 20, low 9. 감사 때는 전체 116건(열림 109, 자동 해제 7)이었다. CodeQL: high 13, medium 32. secret scanning 0건. `SECURITY.md` 5.3절부터 5.5절.
- Dependabot 경보를 대조하다가 편집기에 묶인 오래된 HTML 정화기를 찾았고(NV-13), 미리보기 경로를 고쳤다. 번들 안의 정화기 버전은 그대로다.
- PR #1125의 수정 브랜치는 CodeRabbit CLI로도 리뷰했다. 지적 7건 가운데 6건을 고치고 1건은 기각했다(`SECURITY.md` 5.6).
- Kotlin 서비스의 Gradle 의존성은 Dependabot이 분석하지 않아 대조하지 못했다.

---

## 슬라이드 8. 대표 통제 ① Decision Guard

> **집필 AI 대화 턴마다 실행 전 판정 1회 · 거절이면 도구 실행 0회**

1. 요청이 들어오면 에이전트가 움직이기 전에 Decision Guard가 허용 여부와 쓸 기능을 판정한다. 거절이면 그 턴은 거기서 끝난다.
2. 판정 단계에서 유해 요청 차단과 이메일·카드 번호·API 키 검사를 함께 한다. 허용된 기능의 도구만 모델에 보이고, 실행 직전에 다시 확인한다.
3. 한계: 첨부 파일 내용과 자율 연재 경로는 이 검사를 거치지 않는다(HD-22). 자율 연재에는 발행 직전 누설 검사를 따로 넣었다(NV-02 수정).

각주:

- `backend/ai-service/app/orchestration/agent.py:109-116`: 턴 시작 훅에서 판정하고 거절이면 종료.
- `backend/ai-service/app/intent/agent.py:149-151`: 민감 정보 검사, moderation, 판정 모델 호출 1회.
- `backend/ai-service/app/orchestration/agent.py:172-173`: 실행 직전 허용 목록 확인.

---

## 슬라이드 9. 대표 통제 ② 쓰기 도구는 작가 승인 뒤 실행

> **쓰기 도구 4개 중 4개가 작가 승인 뒤에만 실행**

1. AI가 세계관·작품·스토리 계획을 바꾸는 도구 4개는 모두 승인 카드를 띄우고 멈춘다. 작가가 승인해야 실행된다. 읽기 도구 6개는 자동 실행이다.
2. 작가가 고쳐서 승인할 때는 글 내용만 바꿀 수 있다. 대상 id 같은 다른 인자를 바꾸면 거절한다.
3. 한계: 같은 대화에 승인 요청이 동시에 두 번 오면 쓰기가 두 번 실행될 수 있다(HD-21). 자율 연재는 승인 없이 발행하는 별도 기능이다(NV-02).

각주:

- `backend/ai-service/app/orchestration/mcp_tools.py:28-29`: 읽기 6개, 쓰기 4개 목록.
- `backend/ai-service/app/orchestration/agent.py:346-351`: 쓰기 도구마다 승인 설정.
- `backend/ai-service/app/orchestration/mcp_tools.py:118-119`: 글 필드 밖 수정은 거절.

---

## 슬라이드 10. 대표 통제 ③ AI는 정본 DB에 직접 붙지 않는다

> **AI 서비스 코드에서 Content·Core DB에 붙는 곳: 0곳**

1. AI 서비스가 여는 DB 연결은 자기 대화 체크포인트 DB 하나뿐이다. 원고·설정·회원 DB의 접속 정보는 AI 컨테이너 환경 변수에 없다.
2. 원고와 설정은 Content 서비스의 내부 API와 MCP 도구로만 읽고 쓴다. 검색 범위는 Content가 서명한 토큰으로 정해지고, MCP 도구는 사용자 권한으로 호출된다.
3. 한계: 시연·개발 구성은 PostgreSQL 계정 하나를 여러 DB가 함께 써서, 계정 단위의 분리는 운영 구성에서만 성립한다(HD-10). 이미지 워커는 생성한 이미지를 객체 저장소에 직접 올린다.

각주:

- `backend/ai-service/app/orchestration/service.py:511`, `backend/ai-service/app/optimization/service.py:238`: DB 연결은 체크포인트 DB 주소만 쓴다. AI 코드가 가져오는 DB 클라이언트는 psycopg 하나다.
- `infrastructure/docker-compose.yaml:16-44`: AI 컨테이너 환경 변수. DB 주소는 체크포인트용 하나.
- `backend/ai-service/app/retrieval/service.py:28-30`: 검색은 Content 내부 API와 범위 토큰. `backend/ai-service/app/content_mcp/service.py:309`: MCP 호출에 사용자 Authorization을 싣는다.
- `infrastructure/docker-compose.demo.yaml:53`: 시연 구성의 공용 DB 계정. `backend/ai-service/app/images/service.py:42`: 이미지 업로드.

---

## 슬라이드 11. 대표 통제 ④ 호출 상한

> **턴당 상한: 모델 호출 8회 · MCP 도구 10회 · 서브 에이전트 3회**

1. 한 턴에서 메인 모델은 8번, MCP 도구는 10번, 서브 에이전트는 3번까지만 부를 수 있다. 상한을 넘는 도구 호출은 실행하지 않고, 모델 호출이 8회에 닿으면 턴을 끝낸다.
2. 업무 에이전트와 판정 모델은 호출 1회로 고정돼 있다. 요청 길이는 2,000자까지다.
3. 한계: 이 상한은 턴 하나에만 걸린다. 회원별 한도는 집필 AI·AI 제안에 동시 3건·분당 30건으로 따로 넣었다(NV-03 수정). 총비용 상한은 코드에 없고 OpenAI 예산 설정에 달려 있다.

각주:

- `backend/ai-service/app/orchestration/agent.py:49-50`: 모델 8회, 서브 에이전트 3회. `backend/ai-service/app/orchestration/mcp_tools.py:24`: MCP 10회.
- `backend/ai-service/app/orchestration/agent.py:139`, `backend/ai-service/app/orchestration/agent.py:352-354`: 한도 적용 지점.
- `backend/ai-service/app/agent_runtime.py:281`, `backend/ai-service/app/intent/agent.py:151`: 호출 1회 고정. `backend/ai-service/app/orchestration/models.py:39`: 요청 길이.

---

## 슬라이드 12. 남은 위험과 계획

> **코드로 확인 가능한 18건 중 18건 수정 (100%) · 위험 수용 1건 · 코드 밖 남은 위험 2건**

1. 기각을 뺀 감사 기록 21건(확정 6, 검증 필요 15) 가운데 18건을 고쳐 develop에 병합했다(PR #1123, PR #1125). 분모 규칙: 위험 수용 1건(SA-01)과 코드 밖 운영 설정 2건(NV-01, NV-10)은 분모에서 빼고 따로 적는다. 빼지 않으면 21건 중 18건(85.7%)이다.
2. 수정은 단위·통합 테스트, CI 전체 실행, 홈랩 E2E로 확인했다. NV-02만 실제 모델로 재현할 수 없어 홈랩 E2E 없이 단위·통합 테스트로 확인했다.
3. 수정됨은 감사가 적은 경로를 막았다는 뜻이고 위험이 없다는 뜻이 아니다. 남은 것은 코드 밖 운영 설정, 수정 뒤의 한계, 운영 하드닝 34개 항목이다.

| 구분 | 남은 위험 | 계획 |
|---|---|---|
| 코드 밖: CloudFront에서 EC2까지(NV-01) | 오리진 구간이 평문일 수 있고 EC2 80번에 직접 접속될 수 있다. 저장소 밖 설정이라 확인하지 못했다 | 시연 전에 오리진 프로토콜 정책과 보안 그룹을 확인 |
| 코드 밖: GHCR·브랜치 보호(NV-10) | CD가 레지스트리의 tree 태그를 출처 대조 없이 승격한다. develop·main에 브랜치 보호 규칙이 없다. GHCR 쓰기 주체는 확인하지 못했다 | 브랜치 보호 설정과 GHCR 권한 확인이 남았다 |
| 코드 밖: 로그인 요청 제한의 집계(NV-14) | 시연 서버의 호스트 nginx가 X-Forwarded-For를 덮어써 CloudFront 엣지 주소별로 집계된다. 계정별 실패 횟수 잠금은 없다 | 호스트 nginx가 클라이언트 주소를 넘기게 설정 |
| 코드 밖: OpenAI 예산, 버킷 쿼터, JVM 힙 | 총비용 상한과 회원별 바이트 총량 한도가 코드에 없다. EPUB는 해제 합계 200 MiB 한도 안에서 JVM 힙을 쓴다 | 시연 전에 OpenAI 예산 한도와 경보를 확인. 버킷 쿼터와 힙 크기는 설정 여부 확인이 남았다 |
| 수정 뒤의 한계: 한도 카운터와 잠금 | 프로세스 하나 기준이다. 집필 AI와 AI 제안을 따로 세어 회원당 동시 6건까지 가능하다 | 시연 뒤로 미룸(`SECURITY.md` 7절) |
| 수정 뒤의 한계: 자율 연재(NV-02) | 30자 이상 그대로 옮긴 문장만 잡는다. 정상 회차가 보류될 수 있고(오탐), 이어받는 원작 카드는 다시 판정하지 않는다. 소유자 확인 없이 발행한다 | 시연 뒤로 미룸(`SECURITY.md` 7절) |
| 수정 뒤의 한계: Fork 제한 회차(SA-02) | 본문은 가리지만 제목과 작가의 말은 Fork 소유자에게 보인다 | 작가의 말까지 가릴지 팀이 정한다 |
| 배포 | 수정은 develop에 있고 main과 시연 서버에는 반영 전이다(2026-12-06 확인) | 시연 전에 main 병합과 배포 |
| 운영 하드닝 34개 항목 | 시연 범위에서는 받아들이지만 운영 전에 정리할 것 | SECURITY.md 8절 순서로 정리 |
| 위험 수용: SA-01 | 저장소에 비밀번호가 적힌 샘플 운영자·회원 계정. 배포 DB에서 비밀번호를 바꾸지 않았다면 저장소를 읽은 사람이 운영자로 로그인할 수 있다 | 운영 배포 때 제거. 이미 적용된 DB의 계정과 권한 행도 함께 지운다 |

각주:

- 수정 18건: 확정 5건(SA-02부터 SA-06까지)과 검증 필요 13건(NV-02부터 NV-09까지, NV-11부터 NV-15까지). 건별 수정 위치와 검증 결과는 `SECURITY.md` 2절, 3절, 11절.
- CI 전체 실행: PR #1123은 run 47516369020, PR #1125는 run 47533186391과 CodeRabbit CLI 지적 반영 뒤 run 47536808311. 모두 성공.
- 홈랩 E2E 관측 예(PR 본문의 기록): 같은 클라이언트의 로그인 15회에서 401이 11번, 429가 4번. 카드 이미지 501장에서 201이 500번, 409가 1번. 기기 12대 등록에서 10대가 남음.
- 검증 필요 13건은 수정 작업에서 코드로 확인한 뒤 고쳤다. 남은 2건(NV-01, NV-10)은 배포 설정을 확인해야 결과가 정해진다.
- 감사 기록으로는 확정 6건이다. 저장소에 비밀번호가 적힌 샘플 계정(SA-01, 높음)은 시연용 데이터라 팀 결정으로 범위에서 뺐고 운영 배포 때 제거한다. 기록에는 확정·높음으로 남아 있고, 점수와 수정률의 분모에서만 뺐다. 위치는 `SECURITY.md` 10절.
- 남은 위험의 전체 목록은 `SECURITY.md` 12절, 시연 전 확인 순서는 7절, 운영 하드닝 목록은 8절.

---

## 슬라이드 13. 이 점검의 한계

> **감사는 코드 실행 0회 · 2차가 직접 본 단위 99/196**

1. 감사는 코드를 빌드하거나 실행하지 않았다. "확정"은 소스만으로 성립하는 경우였고, 실행해야 알 수 있는 것은 검증 필요로 남겼다. 수정의 검증(테스트, CI, 홈랩 E2E)은 감사와 별도의 작업이다.
2. 2차는 부분 점검이다. 1차가 닫은 97개 단위는 다시 보지 않았다. Kotlin 의존성의 알려진 취약점과 저장소 밖 배포 설정은 보지 못했다.
3. 점수는 세 기준으로 점검한 결과다. 기준을 충족했다는 선언이나 제3자 심사 결과가 아니다.

각주:

- 판정은 LLM 에이전트의 소스 판독과 감사자의 분류에 근거한다. 항목이 없다는 것이 결함이 없다는 증명은 아니다.
- 시연용 샘플 데이터(SA-01)는 팀 결정으로 평가 범위에서 뺐다(`SECURITY.md` 10절).
- 수정 18건은 병합된 소스와 PR의 검증 기록으로 확인했다. 단위 테스트 건수와 홈랩 E2E 관측값은 PR 본문의 기록이고 이 문서를 고치면서 다시 실행하지 않았다.
- 감사 대상 커밋 뒤에 develop에 들어온 커밋 72개 가운데 수정 PR 두 개에 속하지 않는 39개는 보지 않았다. 수정은 develop에 있고 2026-12-06 확인 시점에 main과 시연 서버에는 반영 전이다(`SECURITY.md` 7절, 9절).
- 자세한 범위와 한계는 `SECURITY.md` 9절.

---

## 차트용 데이터(CSV)

`criteria_scores.csv`

```csv
criterion,total,applied,partial,not_applied,not_applicable,unchecked,denominator,controls_present,controls_present_pct,weighted_pct,applied_pct
OWASP Top 10:2025,10,0,10,0,0,0,10,10,100.0,50.0,0.0
OWASP LLM Top 10 2025,10,3,7,0,0,0,10,10,100.0,65.0,30.0
KISA 49,49,24,17,0,8,0,41,41,100.0,79.3,58.5
```

`criteria_scores_by_state.csv`

```csv
criterion,state,denominator,controls_present,controls_present_pct,weighted_pct,applied_pct
OWASP Top 10:2025,감사 기록 그대로(SA-01 포함),10,7,70.0,35.0,0.0
OWASP Top 10:2025,SA-01 제외(감사 대상 커밋 7ae3e599c),10,7,70.0,35.0,0.0
OWASP Top 10:2025,PR #1123 반영(SA-02·SA-03·SA-04 수정),10,8,80.0,40.0,0.0
OWASP Top 10:2025,PR #1125 반영(develop 7abbd7a03·이 문서),10,10,100.0,50.0,0.0
OWASP LLM Top 10 2025,감사 기록 그대로(SA-01 포함),10,10,100.0,65.0,30.0
OWASP LLM Top 10 2025,SA-01 제외(감사 대상 커밋 7ae3e599c),10,10,100.0,65.0,30.0
OWASP LLM Top 10 2025,PR #1123 반영(SA-02·SA-03·SA-04 수정),10,10,100.0,65.0,30.0
OWASP LLM Top 10 2025,PR #1125 반영(develop 7abbd7a03·이 문서),10,10,100.0,65.0,30.0
KISA 49,감사 기록 그대로(SA-01 포함),41,37,90.2,74.4,58.5
KISA 49,SA-01 제외(감사 대상 커밋 7ae3e599c),41,39,95.1,76.8,58.5
KISA 49,PR #1123 반영(SA-02·SA-03·SA-04 수정),41,39,95.1,76.8,58.5
KISA 49,PR #1125 반영(develop 7abbd7a03·이 문서),41,41,100.0,79.3,58.5
```

`criteria_scores_loose.csv`

```csv
criterion,applied_strict,applied_loose,denominator,strict_pct,loose_pct
OWASP Top 10:2025,0,2,10,0.0,20.0
OWASP LLM Top 10 2025,3,5,10,30.0,50.0
KISA 49,24,35,41,58.5,85.4
```

`kisa_groups.csv`

```csv
group,total,applied,partial,not_applied,not_applicable
"입력데이터 검증 및 표현",17,13,1,0,3
"보안기능",16,6,10,0,0
"시간 및 상태",2,1,1,0,0
"에러처리",3,0,3,0,0
"코드오류",5,2,1,0,2
"캡슐화",4,1,1,0,2
"API 오용",2,1,0,0,1
```

`item_verdicts.csv`

```csv
criterion,item_id,item_name_or_group,verdict
OWASP Top 10:2025,A01:2025,"Broken Access Control",부분
OWASP Top 10:2025,A02:2025,"Security Misconfiguration",부분
OWASP Top 10:2025,A03:2025,"Software Supply Chain Failures",부분
OWASP Top 10:2025,A04:2025,"Cryptographic Failures",부분
OWASP Top 10:2025,A05:2025,"Injection",부분
OWASP Top 10:2025,A06:2025,"Insecure Design",부분
OWASP Top 10:2025,A07:2025,"Authentication Failures",부분
OWASP Top 10:2025,A08:2025,"Software or Data Integrity Failures",부분
OWASP Top 10:2025,A09:2025,"Security Logging and Alerting Failures",부분
OWASP Top 10:2025,A10:2025,"Mishandling of Exceptional Conditions",부분
OWASP LLM Top 10 2025,LLM01:2025,"Prompt Injection",부분
OWASP LLM Top 10 2025,LLM02:2025,"Sensitive Information Disclosure",부분
OWASP LLM Top 10 2025,LLM03:2025,"Supply Chain",부분
OWASP LLM Top 10 2025,LLM04:2025,"Data and Model Poisoning",적용
OWASP LLM Top 10 2025,LLM05:2025,"Improper Output Handling",부분
OWASP LLM Top 10 2025,LLM06:2025,"Excessive Agency",부분
OWASP LLM Top 10 2025,LLM07:2025,"System Prompt Leakage",적용
OWASP LLM Top 10 2025,LLM08:2025,"Vector and Embedding Weaknesses",부분
OWASP LLM Top 10 2025,LLM09:2025,"Misinformation",적용
OWASP LLM Top 10 2025,LLM10:2025,"Unbounded Consumption",부분
KISA 49,K01,"입력데이터 검증 및 표현",적용
KISA 49,K02,"입력데이터 검증 및 표현",적용
KISA 49,K03,"입력데이터 검증 및 표현",적용
KISA 49,K04,"입력데이터 검증 및 표현",부분
KISA 49,K05,"입력데이터 검증 및 표현",적용
KISA 49,K06,"입력데이터 검증 및 표현",적용
KISA 49,K07,"입력데이터 검증 및 표현",적용
KISA 49,K08,"입력데이터 검증 및 표현",적용
KISA 49,K09,"입력데이터 검증 및 표현",해당 없음
KISA 49,K10,"입력데이터 검증 및 표현",해당 없음
KISA 49,K11,"입력데이터 검증 및 표현",적용
KISA 49,K12,"입력데이터 검증 및 표현",적용
KISA 49,K13,"입력데이터 검증 및 표현",적용
KISA 49,K14,"입력데이터 검증 및 표현",적용
KISA 49,K15,"입력데이터 검증 및 표현",적용
KISA 49,K16,"입력데이터 검증 및 표현",해당 없음
KISA 49,K17,"입력데이터 검증 및 표현",적용
KISA 49,K18,"보안기능",부분
KISA 49,K19,"보안기능",부분
KISA 49,K20,"보안기능",부분
KISA 49,K21,"보안기능",적용
KISA 49,K22,"보안기능",부분
KISA 49,K23,"보안기능",부분
KISA 49,K24,"보안기능",적용
KISA 49,K25,"보안기능",적용
KISA 49,K26,"보안기능",부분
KISA 49,K27,"보안기능",적용
KISA 49,K28,"보안기능",적용
KISA 49,K29,"보안기능",부분
KISA 49,K30,"보안기능",부분
KISA 49,K31,"보안기능",적용
KISA 49,K32,"보안기능",부분
KISA 49,K33,"보안기능",부분
KISA 49,K34,"시간 및 상태",부분
KISA 49,K35,"시간 및 상태",적용
KISA 49,K36,"에러처리",부분
KISA 49,K37,"에러처리",부분
KISA 49,K38,"에러처리",부분
KISA 49,K39,"코드오류",부분
KISA 49,K40,"코드오류",적용
KISA 49,K41,"코드오류",해당 없음
KISA 49,K42,"코드오류",해당 없음
KISA 49,K43,"코드오류",적용
KISA 49,K44,"캡슐화",적용
KISA 49,K45,"캡슐화",부분
KISA 49,K46,"캡슐화",해당 없음
KISA 49,K47,"캡슐화",해당 없음
KISA 49,K48,"API 오용",해당 없음
KISA 49,K49,"API 오용",적용
```

`findings.csv`

```csv
verdict,severity,count,scope,status
확정,높음,1,"범위 제외(SA-01, 시연용 샘플 데이터)",위험 수용(운영 배포 때 제거 예정)
확정,중간,3,평가 범위,수정됨(PR #1123)
확정,낮음,2,평가 범위,수정됨(PR #1125)
검증 필요,,13,평가 범위,수정됨(PR #1125)
검증 필요,,2,평가 범위,"코드 밖 남은 위험(NV-01, NV-10)"
기각,,1,평가 범위,
```

`final_status.csv`

```csv
status,count,ids
수정됨,18,"SA-02, SA-03, SA-04, SA-05, SA-06, NV-02, NV-03, NV-04, NV-05, NV-06, NV-07, NV-08, NV-09, NV-11, NV-12, NV-13, NV-14, NV-15"
위험 수용(시연용 샘플 데이터),1,SA-01
코드 밖 남은 위험,2,"NV-01, NV-10"
기각,1,
```

`runs.csv`

```csv
run,confirmed,needs_validation,rejected,units_reviewed,agent_calls
1차,5,12,1,157,66
2차,6,15,1,99,79
```

`security_issues.csv`

```csv
class,total,resolved,open,closed_unmerged,resolved_pct
결함 수정,13,12,0,1,92.3
통제 추가·강화,26,24,2,0,92.3
합계,39,36,2,1,92.3
```

`external_scanners.csv`

```csv
source,total,confirmed,needs_validation,rejected,no_finding,note
CodeRabbit Secure Deep Scan,7,5,1,1,0,"건마다 재검증. 확정 5건 중 CR-1(SA-01)은 위험 수용, CR-2·CR-3·CR-5·CR-7과 검증 필요 CR-6은 수정됨(PR #1123, PR #1125)"
GitHub Dependabot(열림),37,0,0,0,37,"2026-12-06 재조회. 감사 때는 109건이었고 그때 운영 코드에서 닿는 경로를 찾지 못했다. 남은 패키지 5개는 버전 갱신 전. 대조 중 NV-13 발견"
GitHub CodeQL(열림),45,0,0,31,14,"31건은 CodeRabbit CR-4와 같은 파일"
GitHub secret scanning(열림),0,0,0,0,0,""
2026-11-19 수기 점검,10,2,2,0,6,"나머지 6개는 하드닝. 감사 때까지 고쳐진 것 0, 감사 뒤 3개 수정(M-3, L-1, L-6). 확정 2건 중 H-1(SA-01)은 위험 수용"
```

`dependabot_open.csv`

```csv
manifest,package,scope,open_alerts_audit,open_alerts_now
"mobile/package-lock.json","cross-spawn",런타임,3,0
"mobile/package-lock.json","minimatch",런타임,2,2
"frontend/pnpm-lock.yaml","dompurify",런타임,21,21
"frontend/pnpm-lock.yaml","react-router",런타임,3,0
"frontend/pnpm-lock.yaml","undici",개발,12,12
"frontend/pnpm-lock.yaml","zod",런타임,1,0
"frontend/pnpm-lock.yaml","@vitest/mocker",개발,2,0
"frontend/pnpm-lock.yaml","vite",개발,6,0
"frontend/pnpm-lock.yaml","source-map-js",개발,1,1
"frontend/pnpm-lock.yaml","vitest",개발,1,0
"backend/ai-service/uv.lock","filelock",런타임,30,0
"backend/ai-service/uv.lock","mcp",런타임,5,0
"backend/ai-service/uv.lock","pyjwt",런타임,15,0
"backend/ai-service/uv.lock","urllib3",런타임,3,0
"backend/ai-service/uv.lock","httpx2",런타임,3,0
"backend/ai-service/uv.lock","diskcache",런타임,1,1
```

`dependabot_severity.csv`

```csv
severity,open_alerts_audit,open_alerts_now
critical,2,0
high,24,8
medium,48,20
low,35,9
```

`agent_calls.csv`

```csv
phase,calls
정찰,6
헌터,21
웨이브 뒤 비평가,7
최종 확인 비평가,2
후보 검증,22
기록 재검증,21
```

CSV의 `item_verdicts.csv`에서 KISA 항목은 번호(K01부터 K49까지)와 유형만 적었다. 항목 이름은 `SECURITY.md` 4.6에 있다. `runs.csv`와 `findings.csv`의 확정·검증 필요 수는 감사 기록 기준이고(2차 확정 6건 = 수정됨 5건 + 위험 수용 1건), 최종 상태는 `final_status.csv`에 있다. `criteria_scores.csv`, `criteria_scores_loose.csv`, `kisa_groups.csv`, `item_verdicts.csv`는 PR #1123과 PR #1125를 반영한 현재 develop 기준 값이고, 이전 단계의 값은 `criteria_scores_by_state.csv`에 있다. `dependabot_open.csv`와 `dependabot_severity.csv`의 `open_alerts_audit`는 감사 때(2026-12-05), `open_alerts_now`는 2026-12-06에 다시 조회한 값이다. `controls_present`는 통제 있음(적용 + 부분), `applied_pct`는 엄격 점수다.
