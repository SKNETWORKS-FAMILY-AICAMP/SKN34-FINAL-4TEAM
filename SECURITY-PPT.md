# STORYFORK 보안 점검 발표 재료

슬라이드 한 장마다 제목, 큰 숫자, 설명 세 줄 이하, 각주를 적었다. 수치의 원자료와 집계 조건은 `SECURITY.md`에 있다. 점검일 2026-12-05, 대상 커밋 `7ae3e599c`. 차트용 데이터는 맨 아래 CSV 블록에 있다. 점수의 메인 숫자는 통제 있음과 가중 점수이고, 엄격 점수는 슬라이드 2의 표와 CSV에 있다. 점수와 건수는 감사 뒤 조치 커밋 `05012264a`(SA-02·SA-03·SA-04 수정, PR 예정)를 반영한 값이다. 감사 대상 커밋 기준 값은 슬라이드 2의 각주와 CSV에 있다.

---

## 슬라이드 1. 점검 방법

> **기준 3개 · 점검 단위 196개 · 후보 22건 모두 독립 재검증**

1. 기준: OWASP Top 10:2025, OWASP Top 10 for LLM Applications 2025, KISA·행정안전부 구현단계 보안약점 49개 항목. 이 세 기준으로 점검했다.
2. 도구: security-audit-skill의 다중 에이전트(정찰 → 사냥 → 비평 → 검증)와 CodeRabbit Secure Deep Scan. 스캐너 지적은 단서로만 쓰고 다시 판정했다.
3. 독립 재검증: 후보는 찾은 에이전트가 아닌 검증자가 판정하고, 남긴 기록은 또 다른 검증자가 한 번 더 확인했다. 코드는 실행하지 않고 소스만 읽었다.

각주:

- 에이전트 호출 79회(상한 80회): 정찰 6, 헌터 21, 비평가 9, 후보 검증 22, 기록 재검증 21. 출처: 산출물 폴더 `REPORT.md` 1절.
- 점검 단위 196개 = 2차가 직접 본 99개 + 1차 결과를 유지한 97개. 출처: `coverage-ledger.json`, `SECURITY.md` 9절.
- 기준 출처: [owasp.org/Top10/2025](https://owasp.org/Top10/2025/), [genai.owasp.org/llm-top-10](https://genai.owasp.org/llm-top-10/), 행정안전부고시 제2025-1호 별표 3과 KISA 「소프트웨어 보안약점 진단가이드」(2021.11 개정). `SECURITY.md` 4.1.
- 결과: 확정 6건, 검증 필요 15건, 기각 1건. 확정 6건 가운데 시연용 샘플 데이터 1건(SA-01)은 평가 범위에서 뺐고, 3건(SA-02, SA-03, SA-04)은 감사 뒤 조치 완료다(커밋 `05012264a`, PR 예정).

---

## 슬라이드 2. 기준별 점수 요약

> **통제 있음 OWASP 8/10 · LLM 10/10 · KISA 39/41 (가중 점수 40% · 65% · 76.8%)**

1. 통제 있음은 통제를 코드·설정에서 확인한 항목 수다(적용 + 부분). 부분은 검증 필요 건이나 하드닝 과제가 남은 항목이라, 통제 있음이 문제 없음을 뜻하지는 않는다. 가중 점수는 부분을 0.5로 친 값이고, 엄격 점수(적용만)는 아래 표에 있다.
2. 감사 뒤 SA-02·SA-03·SA-04를 고친 커밋 `05012264a`(PR 예정)를 반영한 값이다. 감사 대상 커밋 기준으로는 OWASP가 통제 있음 7/10, 가중 35%였고 나머지 둘은 같다. 조치는 소스로 확인했고 아직 병합 전이다.
3. 시연용 샘플 데이터(SA-01)는 운영 배포 때 제거할 예정이라 팀 결정으로 평가 범위에서 뺐다. 빼기 전 KISA는 통제 있음 37/41, 가중 74.4%였고 OWASP 두 기준은 같다.

| 기준 | 대상 | 통제 있음(적용+부분) | 가중 점수(부분 0.5) | 엄격 점수(적용만) | 적용 | 부분 | 미적용 | 해당 없음 |
|---|---|---|---|---|---|---|---|---|
| OWASP Top 10:2025 | 10 | 8/10 (80%) | 4/10 (40%) | 0/10 (0%) | 0 | 8 | 2 | 0 |
| OWASP Top 10 for LLM Applications 2025 | 10 | 10/10 (100%) | 6.5/10 (65%) | 3/10 (30%) | 3 | 7 | 0 | 0 |
| KISA·행정안전부 구현단계 보안약점 | 41 | 39/41 (95.1%) | 31.5/41 (76.8%) | 24/41 (58.5%) | 24 | 15 | 2 | 8 |

각주:

- 계산 규칙: 대상 = 전체 − 해당 없음 − 미점검. 통제 있음 = (적용 + 부분) ÷ 대상. 가중 점수 = (적용 + 0.5 × 부분) ÷ 대상. 엄격 점수 = 적용 ÷ 대상.
- 판정 규칙: 적용은 통제가 코드에 있고 그 항목에 열린 건(확정·검증 필요)과 통제가 없다는 하드닝 기록이 없을 때만 준다. 확정 건이 직접 해당하는 항목은 미적용이다. 전문과 항목별 근거(파일:줄)는 `SECURITY.md` 4.2절부터 4.6절.
- 미점검은 0개다. 저장소 밖 설정에 달린 항목은 대상에서 빼지 않고 부분으로 셌다.
- 조치 반영 전후: 감사 대상 커밋(`7ae3e599c`) 기준 OWASP Top 10:2025는 통제 있음 7/10, 가중 35%였다(적용 0, 부분 7, 미적용 3). 조치 반영으로 A10이 미적용에서 부분으로 바뀌었다. LLM 기준과 KISA 기준은 같다. 조치 커밋은 PR 전이라 develop·main에는 감사 대상 커밋 기준 값이 해당한다. 조치 확인 내용은 `SECURITY.md` 11절.
- 범위에서 뺀 항목의 위치는 `SECURITY.md` 10절, 샘플 데이터 제외와 조치 반영의 전후 비교는 4.3절.
- 세 기준으로 점검한 결과이고, 기준을 충족했다는 선언이나 제3자 심사 결과가 아니다.

---

## 슬라이드 3. OWASP Top 10:2025

> **OWASP Top 10:2025: 통제 있음 8/10 · 가중 40%**

1. 10개 범주 가운데 8개가 통제 있음이다. 8개 모두 부분 판정이고, 범주마다 검증 필요 건이나 하드닝 과제가 남아 있다.
2. 미적용 2개: A01(삭제된 원작의 설정이 Fork 공개 문맥에 남음), A07(가입 응답으로 가입 여부가 드러남). 이 범주에도 통제는 있지만 확정 건이 직접 해당한다.
3. A10(EPUB 처리의 메모리·CPU 한도)은 확정 2건이 조치돼 미적용에서 부분으로 바뀌었다. 자원 한도 계열의 검증 필요 8건이 남아 있다. A01은 Fork의 제한 회차 본문 건이 조치됐지만 다른 확정 건이 남아 미적용 그대로다.

각주:

- 출처: OWASP Top 10:2025, [owasp.org/Top10/2025](https://owasp.org/Top10/2025/). 프로젝트 페이지가 2025년판을 최신 공개판으로 적는다.
- 부분 8개: A02, A03, A04, A05, A06, A08, A09, A10. 항목별 통제와 근거는 `SECURITY.md` 4.4.
- 연결된 건: A01은 SA-05. A07은 SA-06, NV-14. A10은 검증 필요 8건. 조치 완료된 SA-02(A01)와 SA-03·SA-04(A10)는 판정에서 뺐다(`SECURITY.md` 11절).
- 조치 반영 전(감사 대상 커밋)에는 통제 있음 7/10, 가중 35%였다. 조치 커밋 `05012264a`는 PR 예정이고 아직 병합 전이다.
- OWASP 항목은 넓은 범주라 건 하나가 범주 전체의 판정을 바꾼다. 그래서 가중 점수가 다른 기준보다 낮다.
- 엄격 점수는 슬라이드 2의 표에 있다. 시연용 샘플 데이터(SA-01)를 범위에서 빼도 이 기준의 판정과 점수는 같다.

---

## 슬라이드 4. OWASP Top 10 for LLM Applications 2025

> **OWASP LLM Top 10 2025: 통제 있음 10/10 · 가중 65%**

1. 10개 항목 모두 통제 있음이다. 적용 3(LLM04, LLM07, LLM09), 부분 7이고 미적용은 없다. 확정된 취약점이 연결된 항목도 없다.
2. 부분의 주된 이유: 회원별 AI 호출·이미지 생성 한도가 연결돼 있지 않다(LLM10). 자율 연재는 독자 제안과 비공개 설정이 한 호출에 들어가고 사람 확인 없이 발행된다(LLM01, LLM02, LLM06).
3. 모델이 주입 문장을 실제로 따르는지는 실행하지 않아 확인하지 못했다. 그래서 검증 필요로 남겼다.

각주:

- 출처: [genai.owasp.org/llm-top-10](https://genai.owasp.org/llm-top-10/).
- 연결된 건: LLM10은 NV-03, NV-04, NV-08. LLM01·LLM02·LLM06은 NV-02. LLM05는 NV-13. LLM03과 LLM08은 하드닝 메모(HD-20, HD-28, HD-09).
- 통제 있음 10/10은 10개 항목에 문제가 없다는 뜻이 아니다. 7개에는 검증 필요 건이나 하드닝 과제가 남아 있다. 엄격 점수는 슬라이드 2의 표에 있다.
- 조치 커밋(SA-02·SA-03·SA-04 수정)은 이 기준의 판정과 점수를 바꾸지 않았다. 세 건이 연결된 항목이 없다.
- 항목별 통제와 근거는 `SECURITY.md` 4.5.

---

## 슬라이드 5. KISA·행정안전부 구현단계 보안약점

> **KISA 구현단계 49개 항목: 통제 있음 39/41 · 가중 76.8%**

1. 49개 가운데 8개는 해당 없음이다(XML·LDAP 질의, 메모리 직접 관리처럼 저장소에 표면이 없는 항목). 남은 41개 중 적용 24, 부분 15, 미적용 2.
2. 미적용 2개: 19번(삭제된 원작의 설정이 Fork 공개 문맥에 남음), 33번(로그인 반복 시도 제한 없음). 23번과 30번은 시연용 샘플 데이터를 범위에서 빼면서 미적용에서 부분으로 바뀌었다.
3. 자원·비용 한도 문제를 비롯한 검증 필요 11건은 KISA 항목에 직접 대응이 없어 이 점수에 들어가지 않는다. KISA 점수만 보면 실제보다 좋아 보인다.

각주:

- 출처: 행정안전부고시 제2025-1호 「행정기관 및 공공기관 정보시스템 구축·운영 지침」 별표 3, KISA 「소프트웨어 보안약점 진단가이드」(2021.11 개정) 표 2-1. 항목 수 49개는 두 문서에서 확인했다.
- 유형별: 입력데이터 검증 및 표현 17(적용 13, 부분 1, 해당 없음 3), 보안기능 16(적용 6, 부분 8, 미적용 2), 시간 및 상태 2(적용 1, 부분 1), 에러처리 3(부분 3), 코드오류 5(적용 2, 부분 1, 해당 없음 2), 캡슐화 4(적용 1, 부분 1, 해당 없음 2), API 오용 2(적용 1, 해당 없음 1).
- 23번과 30번을 적용이 아니라 부분으로 둔 이유: 범위 안 코드와 주석에서는 위반을 찾지 못했지만, CI·QA용 설정과 예시 환경 파일에 테스트·예시용 값이 적혀 있고 커밋 내용에서 비밀값을 찾는 스캐너 단계가 없다(HD-15). 빼기 전 값은 통제 있음 37/41, 가중 74.4%.
- 조치 커밋(SA-02·SA-03·SA-04 수정)은 이 기준의 판정과 점수를 바꾸지 않았다. 19번은 SA-02가 조치됐지만 SA-05가 남아 미적용 그대로다. SA-03과 SA-04는 대응하는 항목이 없다.
- 항목 이름과 항목별 판정은 `SECURITY.md` 4.6. KISA에 대응이 없는 11건: NV-02부터 NV-09까지, NV-11, NV-12, NV-15. 엄격 점수는 슬라이드 2의 표에 있다.

---

## 슬라이드 6. 최근 보안 이슈 해결률

> **보안 관련 이슈·PR 39건 중 35건 해결 (89.7%)**

1. GitHub 이슈 494건과 PR 568건 전체에서 검색어로 후보를 뽑고 직접 읽어 보안 주제만 남겼다. 이슈와 그 해결 PR은 한 건으로 셌다.
2. 결함 수정 13건 중 12건, 통제 추가·강화 26건 중 23건 해결. 열림 3건, 병합되지 않고 닫힌 PR 1건.
3. 이 수치는 팀이 개발하면서 올리고 닫은 보안 작업이다. 오늘 감사가 새로 찾은 건의 조치율과는 다른 수치다.

각주:

- 집계 조건: `gh issue list --state all`, `gh pr list --state all`, 2026-10-27부터 2026-12-05까지. 검색어 목록과 분류 규칙은 `SECURITY.md` 6.2.
- 39건 가운데 34건은 PR 자체이거나 닫는 PR이 연결돼 있다.
- 열린 3건: AWS 리소스·접속 키 정리(이슈 #1089), Dependabot 갱신(PR #1115), 누설 적발률 평가 세트(이슈 #885).
- 분류에는 감사자의 판단이 들어간다. 원자료는 산출물 폴더 `parent/security-issues.json`.

---

## 슬라이드 7. 외부 스캐너 대조

> **CodeRabbit 지적 7건 → 재검증 확정 5 · 기각 1 · 검증 필요 1 (확정 중 3건 조치 완료)**

1. 스캐너 판정을 그대로 쓰지 않았다. 건마다 독립 검증자가 현재 소스를 읽고 다시 판정했다.
2. 확정 5건 가운데 3건(CR-2, CR-5, CR-7)은 감사 뒤 커밋 `05012264a`로 조치 완료됐다(PR 예정). 1건(CR-3)은 조치 전이고, 1건(CR-1)은 시연용 샘플 데이터라 범위에서 뺐다.
3. GitHub 경보도 대조했다. Dependabot 열림 109건은 운영 코드에서 닿는 경로를 찾지 못했고 버전 갱신은 아직이다. CodeQL 열림 45건에서 확정으로 이어진 것은 없다.

각주:

- CodeRabbit Secure Deep Scan 2026-12-05. CR-1은 SA-01, CR-2는 SA-02, CR-3은 SA-05, CR-5는 SA-04, CR-7은 SA-03, CR-6은 NV-07, CR-4는 기각. `SECURITY.md` 5.1.
- 기각 1건(CR-4)은 배포물에 들어가지 않는 목업 파일이다. 검증 필요 1건(CR-6)은 실행해 봐야 결과가 정해진다. CR-6 가운데 이미지 디코딩 부분은 SA-04 조치로 함께 줄었고 반복 파싱 부분이 남았다.
- 조치 확인은 조치 커밋의 소스 판독이다. 실행하지 않았고 커밋은 아직 병합 전이다(`SECURITY.md` 11절).
- CR-1(SA-01)은 재검증에서 확정됐지만 시연용 샘플 데이터라 평가 범위에서 뺐다(`SECURITY.md` 10절).
- Dependabot: 전체 116건(열림 109, 자동 해제 7), critical 2, high 24, medium 48, low 35. CodeQL: high 13, medium 32. secret scanning 0건. `SECURITY.md` 5.3절부터 5.5절.
- Dependabot 경보를 대조하다가 편집기에 묶인 오래된 HTML 정화기를 찾아 검증 필요(NV-13)로 올렸다.
- Kotlin 서비스의 Gradle 의존성은 Dependabot이 분석하지 않아 대조하지 못했다.

---

## 슬라이드 8. 대표 통제 ① Decision Guard

> **집필 AI 대화 턴마다 실행 전 판정 1회 · 거절이면 도구 실행 0회**

1. 요청이 들어오면 에이전트가 움직이기 전에 Decision Guard가 허용 여부와 쓸 기능을 판정한다. 거절이면 그 턴은 거기서 끝난다.
2. 판정 단계에서 유해 요청 차단과 이메일·카드 번호·API 키 검사를 함께 한다. 허용된 기능의 도구만 모델에 보이고, 실행 직전에 다시 확인한다.
3. 한계: 첨부 파일 내용과 자율 연재 경로는 이 검사를 거치지 않는다(HD-22, NV-02).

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
3. 한계: 이 상한은 턴 하나에만 걸린다. 회원별·기간별 호출 한도는 집필 AI 경로에 연결돼 있지 않다(NV-03, NV-04).

각주:

- `backend/ai-service/app/orchestration/agent.py:49-50`: 모델 8회, 서브 에이전트 3회. `backend/ai-service/app/orchestration/mcp_tools.py:24`: MCP 10회.
- `backend/ai-service/app/orchestration/agent.py:139`, `backend/ai-service/app/orchestration/agent.py:352-354`: 한도 적용 지점.
- `backend/ai-service/app/agent_runtime.py:281`, `backend/ai-service/app/intent/agent.py:151`: 호출 1회 고정. `backend/ai-service/app/orchestration/models.py:39`: 요청 길이.

---

## 슬라이드 12. 남은 위험과 계획

> **확정 5건 중 3건 조치 완료 · 남은 확정 2건 · 검증 필요 15건**

1. 평가 범위 안의 확정 5건 가운데 중간 3건(SA-02, SA-03, SA-04)은 감사 뒤 커밋 `05012264a`로 조치 완료됐다. PR 예정이고, 병합·배포 전까지 서버에는 그대로 있다. 남은 확정은 낮음 2건(SA-05, SA-06)이다.
2. 시연 전에는 조치 커밋을 병합·배포하고 설정을 확인한다: OpenAI 지출 한도, CloudFront에서 서버까지의 구간, 로그인 경로 요청 제한, 푸시 발송 설정.
3. 시연 뒤에는 남은 확정 2건을 코드로 고치고, 검증 필요 15건을 격리 환경에서 확인하고, 운영 하드닝 34개 항목을 정리한다.

| ID | 상태와 남은 위험 | 계획 |
|---|---|---|
| SA-02 (중간) | 조치 완료(커밋 `05012264a`, PR 예정). Fork 소유자 응답에서 제한된 상속 회차의 본문을 비운다. 제목과 작가의 말은 그대로 보인다 | PR, CI, 병합, 배포. 작가의 말까지 가릴지 정한다 |
| SA-03, SA-04 (중간) | 조치 완료(커밋 `05012264a`, PR 예정). 내보내기는 이미지마다 한 번만 읽고, 가져오기는 회차당 10장까지만 디코딩한다. 내보내기 한 번의 전체 크기 상한은 없다 | PR, CI, 병합, 배포. 전체 크기 상한은 운영 하드닝에서 다룬다 |
| SA-05, SA-06 (낮음) | 삭제된 원작의 공개 설정이 Fork에 남는다. 가입 응답으로 가입 여부가 드러난다 | 시연 뒤. SA-06은 화면 문구와 함께 바꾼다 |
| NV-03, NV-04 | 회원별 AI 호출·이미지 생성 한도가 없다 | 시연 전에 OpenAI 지출 한도 확인. 운영 전에 회원별 한도 연결 |
| NV-01, NV-14, NV-15 | 서버 앞단 구간의 암호화, 로그인 경로 요청 제한, 푸시 발송 설정은 저장소 밖 설정에 달려 있다 | 시연 전에 설정 열람으로 확인 |
| 그 밖의 검증 필요 10건 | 실행해 봐야 결과가 정해진다 | 시연 뒤 격리 환경에서 확인 |
| 운영 하드닝 34개 항목 | 시연 범위에서는 받아들이지만 운영 전에 정리할 것 | SECURITY.md 8절 순서로 정리 |
| 범위 제외: SA-01 | 저장소에 비밀번호가 적힌 샘플 운영자·회원 계정. 배포 DB에서 비밀번호를 바꾸지 않았다면 저장소를 읽은 사람이 운영자로 로그인할 수 있다 | 운영 배포 때 제거. 이미 적용된 DB의 계정과 권한 행도 함께 지운다 |

각주:

- 조치 완료 3건은 조치 커밋의 소스를 읽어 감사 기록의 경로가 막힌 것을 확인했다. 실행하지 않았고, 새 회귀 테스트 9개의 통과는 조치 작업 쪽의 보고다. 커밋은 PR 전이라 develop·main과 서버에는 반영되지 않았다(`SECURITY.md` 11절).
- 감사 대상 커밋까지는 1차 감사의 확정 5건이 고쳐지지 않았다. 그 가운데 SA-02, SA-03, SA-04가 이번 조치 대상이다.
- 검증 필요 15건은 취약점으로 확정된 것이 아니다. 실행 관찰이나 배포 설정 확인이 있어야 결과가 정해진다.
- 감사 기록으로는 확정 6건이다. 저장소에 비밀번호가 적힌 샘플 계정(SA-01, 높음)은 시연용 데이터라 팀 결정으로 범위에서 뺐고 운영 배포 때 제거한다. 기록에는 확정·높음으로 남아 있고, 점수와 이 장의 건수에서만 뺐다. 위치는 `SECURITY.md` 10절.
- 조치 순서는 `SECURITY.md` 7절, 운영 하드닝 목록은 8절.

---

## 슬라이드 13. 이 점검의 한계

> **코드 실행 0회 · 2차가 직접 본 단위 99/196**

1. 코드를 빌드하거나 실행하지 않았다. "확정"은 소스만으로 성립하는 경우이고, 실행해야 알 수 있는 것은 검증 필요로 남겼다.
2. 2차는 부분 점검이다. 1차가 닫은 97개 단위는 다시 보지 않았다. Kotlin 의존성의 알려진 취약점과 저장소 밖 배포 설정은 보지 못했다.
3. 점수는 세 기준으로 점검한 결과다. 기준을 충족했다는 선언이나 제3자 심사 결과가 아니다.

각주:

- 판정은 LLM 에이전트의 소스 판독과 감사자의 분류에 근거한다. 항목이 없다는 것이 결함이 없다는 증명은 아니다.
- 시연용 샘플 데이터(SA-01)는 팀 결정으로 평가 범위에서 뺐다(`SECURITY.md` 10절).
- 조치 완료 3건의 확인도 소스 판독이다. 조치 커밋은 병합 전이고, 점수는 그 커밋이 그대로 병합된다는 전제의 값이다. 감사 대상 커밋과 조치 커밋 사이의 다른 커밋 16개는 보지 않았다(`SECURITY.md` 11절).
- 자세한 범위와 한계는 `SECURITY.md` 9절.

---

## 차트용 데이터(CSV)

`criteria_scores.csv`

```csv
criterion,total,applied,partial,not_applied,not_applicable,unchecked,denominator,controls_present,controls_present_pct,weighted_pct,applied_pct
OWASP Top 10:2025,10,0,8,2,0,0,10,8,80.0,40.0,0.0
OWASP LLM Top 10 2025,10,3,7,0,0,0,10,10,100.0,65.0,30.0
KISA 49,49,24,15,2,8,0,41,39,95.1,76.8,58.5
```

`criteria_scores_by_state.csv`

```csv
criterion,state,denominator,controls_present,controls_present_pct,weighted_pct,applied_pct
OWASP Top 10:2025,감사 기록 그대로(SA-01 포함),10,7,70.0,35.0,0.0
OWASP Top 10:2025,SA-01 제외(감사 대상 커밋 7ae3e599c),10,7,70.0,35.0,0.0
OWASP Top 10:2025,조치 커밋 05012264a 반영(이 문서),10,8,80.0,40.0,0.0
OWASP LLM Top 10 2025,감사 기록 그대로(SA-01 포함),10,10,100.0,65.0,30.0
OWASP LLM Top 10 2025,SA-01 제외(감사 대상 커밋 7ae3e599c),10,10,100.0,65.0,30.0
OWASP LLM Top 10 2025,조치 커밋 05012264a 반영(이 문서),10,10,100.0,65.0,30.0
KISA 49,감사 기록 그대로(SA-01 포함),41,37,90.2,74.4,58.5
KISA 49,SA-01 제외(감사 대상 커밋 7ae3e599c),41,39,95.1,76.8,58.5
KISA 49,조치 커밋 05012264a 반영(이 문서),41,39,95.1,76.8,58.5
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
"보안기능",16,6,8,2,0
"시간 및 상태",2,1,1,0,0
"에러처리",3,0,3,0,0
"코드오류",5,2,1,0,2
"캡슐화",4,1,1,0,2
"API 오용",2,1,0,0,1
```

`item_verdicts.csv`

```csv
criterion,item_id,item_name_or_group,verdict
OWASP Top 10:2025,A01:2025,"Broken Access Control",미적용
OWASP Top 10:2025,A02:2025,"Security Misconfiguration",부분
OWASP Top 10:2025,A03:2025,"Software Supply Chain Failures",부분
OWASP Top 10:2025,A04:2025,"Cryptographic Failures",부분
OWASP Top 10:2025,A05:2025,"Injection",부분
OWASP Top 10:2025,A06:2025,"Insecure Design",부분
OWASP Top 10:2025,A07:2025,"Authentication Failures",미적용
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
KISA 49,K19,"보안기능",미적용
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
KISA 49,K33,"보안기능",미적용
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
확정,높음,1,"범위 제외(SA-01, 시연용 샘플 데이터)",운영 배포 때 제거 예정
확정,중간,3,평가 범위,"조치 완료(커밋 05012264a, PR 예정)"
확정,낮음,2,평가 범위,조치 전
검증 필요,,15,평가 범위,확인 전
기각,,1,평가 범위,
```

`confirmed_status.csv`

```csv
status,count,ids
"조치 완료(커밋 05012264a, PR 예정)",3,"SA-02, SA-03, SA-04"
남은 확정(조치 전),2,"SA-05, SA-06"
범위 제외(시연용 샘플 데이터),1,SA-01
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
통제 추가·강화,26,23,3,0,88.5
합계,39,35,3,1,89.7
```

`external_scanners.csv`

```csv
source,total,confirmed,needs_validation,rejected,no_finding,note
CodeRabbit Secure Deep Scan,7,5,1,1,0,"건마다 재검증. 확정 5건 중 CR-1(SA-01)은 평가 범위 제외, CR-2·CR-5·CR-7은 조치 완료(커밋 05012264a, PR 예정)"
GitHub Dependabot(열림),109,0,0,0,109,"운영 코드에서 닿는 경로 없음. 버전 갱신 전. 대조 중 NV-13 발견"
GitHub CodeQL(열림),45,0,0,31,14,"31건은 CodeRabbit CR-4와 같은 파일"
GitHub secret scanning(열림),0,0,0,0,0,""
2026-11-19 수기 점검,10,2,2,0,6,"나머지 6개는 하드닝. 고쳐진 것 0. 확정 2건 중 H-1(SA-01)은 평가 범위 제외"
```

`dependabot_open.csv`

```csv
manifest,package,scope,open_alerts
"mobile/package-lock.json","cross-spawn",런타임,3
"mobile/package-lock.json","minimatch",런타임,2
"frontend/pnpm-lock.yaml","dompurify",런타임,21
"frontend/pnpm-lock.yaml","react-router",런타임,3
"frontend/pnpm-lock.yaml","undici",개발,12
"frontend/pnpm-lock.yaml","zod",런타임,1
"frontend/pnpm-lock.yaml","@vitest/mocker",개발,2
"frontend/pnpm-lock.yaml","vite",개발,6
"frontend/pnpm-lock.yaml","source-map-js",개발,1
"frontend/pnpm-lock.yaml","vitest",개발,1
"backend/ai-service/uv.lock","filelock",런타임,30
"backend/ai-service/uv.lock","mcp",런타임,5
"backend/ai-service/uv.lock","pyjwt",런타임,15
"backend/ai-service/uv.lock","urllib3",런타임,3
"backend/ai-service/uv.lock","httpx2",런타임,3
"backend/ai-service/uv.lock","diskcache",런타임,1
```

`dependabot_severity.csv`

```csv
severity,open_alerts
critical,2
high,24
medium,48
low,35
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

CSV의 `item_verdicts.csv`에서 KISA 항목은 번호(K01부터 K49까지)와 유형만 적었다. 항목 이름은 `SECURITY.md` 4.6에 있다. `runs.csv`와 `findings.csv`의 확정 수는 감사 기록 기준이다(2차 6건 = 조치 완료 3건 + 남은 확정 2건 + 범위 제외 1건). `criteria_scores.csv`, `criteria_scores_loose.csv`, `kisa_groups.csv`, `item_verdicts.csv`는 조치 커밋 `05012264a`를 반영한 값이고, 감사 대상 커밋 기준 값은 `criteria_scores_by_state.csv`에 있다. `controls_present`는 통제 있음(적용 + 부분), `applied_pct`는 엄격 점수다.

