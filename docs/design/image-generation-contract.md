# 이미지 비동기 생성 계약 (#332)

## 한눈에 보기

표지 이미지 생성은 Content가 작업 기록·인가를, AI API가 Celery 접수를, 별도 image-worker가 생성·안전 검사·S3 업로드를 맡는 비동기 구조다. 생성 결과와 직접 업로드 표지는 모두 moderation 검사를 거친다.

| 항목 | 내용 |
|---|---|
| 목적 | 작품·세계관 표지 비동기 생성, 안전 검사, 썸네일, 참조 이미지·프롬프트 입력 분리 |
| 소유 서비스 | Content(작업·인가·표지 저장), AI(접수 API·image-worker) |
| 주요 API·큐 | 공개 `/api/v1/image-generations`(+`POST …/with-reference`), 내부 콜백 `/internal/v1/ai/image-generations/{id}`, `POST /internal/v1/images/cover-moderation`, 표지 `…/cover/content?size=thumb`. 큐는 RabbitMQ + Celery `image-worker`(동시성 1) |
| 핵심 규칙 | 모델 timeout 180초, 5분 이상 갱신 없는 작업은 interrupted, 회원당 활성 작업 3건(`MAX_ACTIVE_JOBS`). 결과는 `omni-moderation-latest` 이미지·OCR 문구 검사를 통과해야 업로드. 썸네일은 가로 최대 480px JPEG |
| 관련 문서 | [이미지 일관성 제안](image-consistency-proposal.md) |
| 미구현·범위 밖 | 그림체 프리셋 관리, 품질 평가 기준, 생성 기록 목록, 크레딧 차감, 자동 fallback |

## 작품·세계관 표지 썸네일 (#1142)

공개 작품 `GET /api/v1/public/works/{id}/cover/content`와 소유자 `GET /api/v1/works/{id}/cover/content`, 공개·소유자 `GET /api/v1/{public/}world-studios/{id}/cover`는 `size=thumb`를 받는다. 생략하면 기존 원본이고 다른 값은 422다. PNG·JPEG 썸네일은 비율을 유지하면서 가로 최대 480px로 줄이고 작은 원본은 확대하지 않으며, 투명 부분을 흰색으로 합성해 기본 JPEG 품질로 응답한다. `Content-Type`은 `image/jpeg`이며 기존 `private, no-store`·`nosniff`와 인가·404 정책은 그대로다.

첫 요청은 원본 객체 키에서 파생된 키에 썸네일을 저장하고, 이후에는 그 객체를 읽는다. 새 표지를 올리면 원본 키 자체가 바뀌므로 옛 썸네일은 사용하지 않는다. 파생 객체 저장 실패는 경고를 남기고 생성한 JPEG를 응답한다. 목록·카드·격자는 썸네일을 쓰고 상세 표지와 표지 편집 미리보기는 원본을 쓴다. ImageIO가 디코드하지 못하는 세계관 WebP 표지는 `size=thumb`여도 원본 바이트를 `image/webp`로 그대로 응답한다(422 없음).

Content가 작업 기록·인가, AI API가 Celery 접수, 별도 worker가 생성·검증·S3 업로드를 담당한다. RabbitMQ는 기존 인스턴스를 사용한다. 화면은 Content를 3초 간격으로 조회한다.

모델은 `gpt-image-2.6-flare`, 품질은 `high`, 출력 PNG다. character_profile 1024×1024, world_cover/work_cover 1152×1536, illustration 1536×1024. 결과는 실제 디코딩과 5MiB 상한으로 검증한다. 잘못된 결과를 자동 재생성하거나 크롭하지 않는다.

이미지 작업 테이블은 Content의 전역 마이그레이션 `proposal/V47__image_generation_job.sql`에서 생성한다. `develop`의 `episode/V46__episode_restriction.sql`과 이전 SQL은 그대로 유지한다. 이미지 마이그레이션을 V38·V44·V46으로 적용한 개인 검증 DB의 이력은 보존하고, 병합된 스키마는 새 DB에서 검증한다.

요청 키와 같은 입력은 기존 작업을 반환하고 다른 입력은 409다. 삭제한 작업을 같은 키로 다시 접수하면 410이다. 두 경우 모두 화면에서 다시 생성하도록 안내한다. 입력·모델·품질·템플릿 버전은 접수 때 고정한다. 자동 생성 재시도는 없고 명시적 재생성은 새 키를 쓴다. 큐는 ID만 전달하고 Content의 원자적 선점으로 중복 실행을 막는다. 선점 요청이 일시적 연결 오류나 HTTP 502·503·504로 실패하면 워커가 5초 뒤 같은 메시지를 큐로 돌려보낸다. 재전달된 작업도 기존 선점·만료 규칙을 따른다. accepted → queued → running → succeeded. 실패는 failed, 결과 불명확·실행 시한 초과는 interrupted. S3 업로드와 Content 결과 등록까지 끝나야 succeeded다. 실행 시한을 지난 완료 콜백은 거부하며, 더 이상 실행될 수 없는 작업의 결과 객체는 트랜잭션 종료 후 정리한다. 완료 때 결과의 형식·규격 검증이 실패하면 작업을 `failed`(단계 `uploading`)로 닫고 결과 객체를 지운 뒤 422로 거절한다. 이미 성공한 작업의 PNG는 중복 완료 요청에서도 보존한다.

키·회원 토큰·원문·모델 응답은 로그에 남기지 않는다. 내부 상태 API는 기존 /internal/v1/ai/** 인증 체인을 사용한다. 조회·미리보기는 소유자만 가능하다. 생성 성공은 적용·저장·발행 완료와 구분한다. 일러스트 제안은 UC-11에 따라 소유자 삭제 전까지 보관한다.

내부 큐 접수는 `image_job_submit` 요청 루트에서 작업 ID를 세션으로 연결한다. 큐 게시가 끝나면 `success`, 게시 실패는 `failed`, 게시 시간 초과는 `timeout`으로 기록한다. 접수 실패 응답은 기존 503이며 추적에 입력 본문·인증 정보·브로커 오류 본문을 담지 않는다.

후속 사용자 채택으로 작품·세계관 표지는 고정 시각 설정과 이번 장면을 분리하고 `cover-v2` 템플릿으로 조립한다. 인물 프로필·삽화와 기존 v1 작업은 원문 전달을 유지한다. 그림체 프리셋 관리·품질 평가 기준·생성 기록 목록·크레딧 차감·자동 fallback은 범위 밖이다.

후속 요청의 [이미지 일관성 적용안과 프롬프트 예시](image-consistency-proposal.md) 중 작품·세계관 표지의 템플릿과 참조 이미지 편집을 채택했다. 합성과 시각 품질 검사는 별도 제안이다.

## 생성 결과 안전 검사

이미지 워커는 Flare 결과의 PNG 규격과 용량을 확인한 뒤, 동일한 이미지 바이트를 `omni-moderation-latest`의 이미지 입력으로 검사한다. 이미지 판정을 통과하면 로컬 Tesseract(`eng+kor`)로 문구를 읽고, 문구가 있으면 같은 검사 모델에 텍스트로 별도 요청한다. 이미지와 텍스트에 각각 적용된 `sexual` 판정은 명시적으로 `false`여야 한다. 텍스트 판정을 통과해도 OCR 문구에 성인 서비스와 예약·구매 유도가 함께 있으면 광고로 차단한다. 해당 검사를 통과한 결과만 `uploading`으로 진행하며, 글자가 없는 경우에는 이미지 판정만 적용한다. OCR과 각각의 검사 요청은 10초 타임아웃을 사용하며 자동 재시도는 하지 않는다. Flare의 제공자 필터는 기본 설정을 유지한다.

| 판정 | Content 응답과 저장 |
|---|---|
| 통과 | 기존 저장 경로로 올리고 완료 후 `succeeded` 및 소유자 미리보기를 제공 |
| 성적 콘텐츠 또는 성인 서비스 광고 감지 | `failed` / `output_blocked`. 결과 파일 없이 콘텐츠 기준 안내 표시 |
| OCR·검사 오류 또는 판정 누락 | `failed` / `moderation_unavailable`. 결과 파일 없이 검사 실패 안내 표시 |

두 실패 단계에서 저장·완료 콜백을 호출하지 않는다. 기존 실패 처리에서 임시 참조 사본을 정리하며, 상태 재조회는 모델을 다시 호출하지 않는다. 판정 점수, 이미지 데이터, OCR 문구, 제공자 응답 본문은 상태와 로그에 저장하지 않는다. 광고 규칙은 한글·영문 표현을 비교하며, OCR이 읽지 못하는 문구와 규칙에 없는 표현은 놓칠 수 있다. Docker 이미지에는 OCR 실행 파일과 언어 데이터가 포함된다. 워커를 직접 실행하는 환경은 `tesseract`를 `PATH`에 두고 `tesseract --list-langs`에 `eng`와 `kor`가 모두 표시되어야 한다.

## 표지 직접 업로드 검사 (#769)

Content는 작품·세계관 표지 파일의 소유권과 형식을 확인하고, DB 잠금을 풀고 나서 AI 내부 `POST /internal/v1/images/cover-moderation`에 실제 이미지 바이트를 보낸다. 내부 인증에는 기존 `X-Internal-Token`을 사용한다. Content는 요청의 회원 Bearer가 있으면 `X-User-Authorization`으로 전달한다. AI는 `cover_moderation` 요청 루트에 판정 결과와 회원 UUID를 연결하며 이미지 바이트·OCR 문구·토큰은 추적에 저장하지 않는다. AI 서버는 이미지의 `sexual`·`violence/graphic` 판정과 기존 OCR·성적 문구·성인 서비스 광고 검사를 수행한다. 움직이는 PNG·WebP는 일부 프레임만 검사한 채 저장되지 않도록 거절한다. 정지 WebP는 OCR에만 PNG로 변환한다.

Content 공개 API는 위반이면 422 `COVER_CONTENT_BLOCKED`, 검사 서버·OCR·제공자 오류이면 503 `COVER_MODERATION_UNAVAILABLE`을 반환한다. 검사할 수 없는 파일은 422 `COVER_FILE_INVALID`이다. 검사를 통과한 요청만 소유권을 재확인하고 기존 방식대로 스토리지와 표지 참조를 갱신한다. 화면의 파일 업로드는 이 경로를 사용하며, AI 결과를 파일로 다시 업로드해 채택하는 요청에도 같은 검사가 적용된다.

## 표지 참조 이미지 (2026-11-19 사용자 채택)

작품 생성·작품 표지 편집·세계관 표지 편집의 AI 생성창은 내장 원화 `landscape-v1`(해 질 녘 산길)을 기본 참조로 선택한다. 사용자는 `참고 이미지` 선택 칸에서 기본 이미지·현재 저장된 표지·내 이미지 올리기(PNG·JPEG·WebP 파일 한 장, 최대 5 MiB) 중 하나를 고른다. 현재 표지가 없으면 현재 표지 항목은 나타나지 않고, 고른 현재 표지가 사라지면 내 이미지 올리기로 돌아간다. 사용자 참조의 목적은 그림체·색감 또는 인물·장소 외형이다. 업로드는 생성 접수 시 이루어지며, 결과를 명시적으로 선택해 저장하면 최종 표지가 바뀐다.

기본 원화는 버전으로 조회하고 교체할 때 새 버전을 추가한다. 화면과 워커는 Content에 내장된 같은 원화 바이트를 사용한다. 공개 조회 범위는 서비스에서 등록한 기본 원화다.

- 기본 원화·현재 표지에는 기존 JSON 접수로 `reference`를 전달한다. 새 파일은 `POST /api/v1/image-generations/with-reference`의 JSON `request` 파트와 바이너리 `file` 파트로 함께 접수한다. 사용자 파일을 선택하기만 했을 때는 업로드하지 않는다.
- Content는 기존 대상·표지 소유권을 확인하고 참조 모드·목적·버전·실제 바이트 해시를 접수 시 고정한다. 사용자 파일과 현재 표지 사본은 작업 전용 비공개 객체로 큐 등록 전에 저장한다. 동일 키와 동일 요청은 기존 작업을 반환하며, 모드·목적·버전 또는 업로드 파일이 달라지면 409다. 현재 표지를 갈아 끼워도 이미 접수한 작업은 기존 사본을 사용한다.
- 새 참조 작업은 `cover-v3`에서 기존 고정 설정·장면과 참고 역할을 조립한다. 워커는 작업을 선점한 후 내부 토큰과 작업 ID로 참조 바이트를 읽고 실제 디코딩한 뒤 Flare `images.edit`로 전송한다. 참조 필드가 없는 기존 호출과 접수된 v1·cover-v2 작업은 기존 `images.generate`를 사용한다. 결과 규격·검사·상태 조회·저장은 기존 계약대로 동작한다.
- 완료·실패·중단 후 사용자 참조 사본을 정리하고, 저장소 삭제가 실패하면 운영 로그에 작업 ID를 남긴다. 작업을 삭제할 때 다시 정리할 수 있다. 로그에 파일 바이트·원문·키를 싣지 않는다. 워커와 Content를 갱신한 뒤 웹을 갱신해야 신규 화면의 참조 작업을 처리할 수 있다.

원화는 Codex 내장 이미지 생성으로 제작한 3:4 수채 과슈풍 산길 풍경이다. 남청색 산과 청록색 안개, 낮은 황금빛을 사용하고 인물·특정 랜드마크·문구는 배제했다. 참조로 새 장면을 그릴 때 외형이 완전히 같아지는 보장은 없으며, 픽셀 단위 일치가 필요한 요소는 승인 원화 합성이 별도 제안으로 남아 있다.

<details>
<summary>기본 원화 생성 프롬프트</summary>

> Create ONE polished vertical 3:4 editorial illustration used as a general-purpose style reference for Korean storytelling web app cover generation, not as a final book cover. Depict a quiet broad landscape at blue hour with layers of soft indigo hills, dusty teal mist, warm muted amber light in a break in the clouds, understated textured stone and grasses along a foreground path. Painterly digital gouache, gentle brush grain, atmospheric depth and natural lighting, restrained rich palette. Simple skies in upper fifth, balanced midtones, no strong iconic landmark, no figures, no distinctive prop. No typography, lettering, frame, border, panels, logos or watermark. Full-bleed. Portrait 3:4 aspect ratio.

</details>

## 표지 프롬프트 입력 분리 (2026-11-16 사용자 채택)

작품 생성·작품 표지 편집·세계관 표지 편집의 공용 생성창에 `고정 시각 설정 (선택)`과 `이번 장면`을 둔다. `visualSettings`는 최대 6,000자, 기존 `prompt`는 필수 장면 설명으로 최대 12,000자다. 그림체·색감·반복 인물 외형·랜드마크 등 유지할 사항을 전자에, 장소·행동·시간·감정을 후자에 입력한다. 세계관의 비공개 설정 카드를 자동으로 조회하거나 모델에 추가하지 않는다.

Content는 두 입력을 기존 작업 JSON에 분리 저장하고 새 작품/세계관 표지 작업의 `template_version`을 `cover-v2`로 고정한다. 고정 설정도 요청 해시에 포함되므로 같은 키에서 설정만 바꾸면 409다. 빈 새 필드는 저장 JSON에서 생략해 기존 v1 요청의 해시를 유지한다. 기존 작업의 버전·상태를 일괄 변경하지 않으며 스키마 변경도 없다. 표지가 아닌 요청에 고정 설정을 보내면 거절한다.

AI worker는 `cover-v2`와 `cover-v3`의 공통 원칙·용도별 구도·참조 역할 지시를 Langfuse Prompt Management의 `production` 라벨에서 읽고 생성 추적에 해당 버전을 연결한다. 이름은 `images.<purpose>.<templateVersion>`이며, 참조가 있는 `cover-v3`에는 `.style` 또는 `.subject`를 붙인다. Langfuse 키가 없는 환경에서는 `app/images/prompt.py`의 기본 지시문을 쓴다. 키가 설정됐는데 프롬프트를 읽을 수 없고 캐시도 없으면 모델을 호출하기 전에 작업을 실패 처리한다. 고정 시각 설정과 장면은 모델 호출 직전에 각각 JSON 문자열로 붙인다. 고정 설정과 장면이 충돌하면 고정 설정을 우선하라는 지시를 사용한다. 빈 고정 설정에는 특정 장르·그림체를 임의로 넣지 않는다. v1은 기존 프롬프트를 그대로 전달한다.

화면 입력은 해당 대상의 생성창이 마운트된 동안 유지해 장면만 바꾸어 새 생성할 수 있다. 대상이 바뀌면 두 입력을 비운다. 입력의 영구 프리셋 저장·세계관 간 공유·새로고침 뒤 입력 자동 복구는 제공하지 않는다. 기존 jobId 기반 상태 복구와 결과의 명시적 선택·표지 저장은 유지한다. 정확한 얼굴·구조·상단 20% 여백은 텍스트 지시만으로 보장하지 않는다. 모델·high·1152×1536 PNG·5MiB 검사·180초 timeout·자동 재시도 없음은 그대로다.

## 실행·검증

`docker compose up --build`의 image-worker는 AI 서비스와 같은 이미지를 사용하고 `celery -A app.images.worker:app worker --concurrency=1`로 실행한다. local/dev는 기존 RabbitMQ·MinIO를 사용하며 production은 기존 환경의 CORE_RABBITMQ_*와 ATTACHMENT_S3_*를 공급한다. API·worker·Content는 같은 INTERNAL_TOKEN과 버킷을 쓴다. 모델 키는 worker 서버 환경에서만 읽는다.

공개 경로는 `/api/v1/image-generations`, 내부 실행 콜백은 `/internal/v1/ai/image-generations/{id}`다. 전자는 Content 인증·CSRF, 후자는 기존 AI 내부 토큰 체인을 따른다. 모델 timeout 180초, 저장소 연결/읽기 5/30초, 콜백 15초. Content는 30초마다 5분 이상 갱신 없는 작업을 interrupted로 표시하고, 업로드 뒤 완료 보고가 유실된 결과 객체도 함께 지운다. 브로커 등록 실패도 자동 재발행하지 않는다. uploaded 결과의 보고 복구는 만료 전에 운영자 확인 후 동일 job의 complete 요청으로 처리하며, 이미 interrupted면 결과 객체도 지워졌으므로 새 요청 키로 다시 생성해야 한다.

**시연 한계:** 5분 만료는 큐 대기 시간도 포함하고 worker 동시성이 1이라, 동시에 3건 이상 접수되면 뒤 작업이 실행되기 전에 interrupted될 수 있다. 회원 한 명이 이 큐를 채워 다른 회원의 작업을 만료시키지 못하게 접수·대기·실행 중인 작업은 회원당 3건까지만 둔다(`ImageJobService`의 `MAX_ACTIVE_JOBS`, 넘으면 새 작업을 저장하거나 큐에 올리지 않고 429 `이미지를 만드는 작업이 너무 많아요…`, 같은 요청 키의 재요청은 한도와 무관하게 기존 작업을 돌려준다, NV-04). 서로 다른 회원이 함께 접수하는 경우의 만료와 크레딧 차감 없음은 그대로다.

현재 화면 연결은 작품 생성·작품 표지 편집·세계관 표지 편집이다. 세 화면은 소유자 인증으로 생성 바이트를 받아 명시적 선택 뒤 기존 파일 저장 흐름에 전달한다. generationId로 대상에 직접 연결하는 API, 인물 프로필의 영속 이미지 필드, 원고의 선택 장면·회차 기반 삽입 UI는 별도 연결이 남는다. 탭 sessionStorage의 사용자별 jobId는 화면을 다시 열었을 때 아직 진행 중(대기·실행)인 작업만 복원하고, 끝난 지난 작업의 미리보기·실패는 다시 보여 주지 않는다. 결과를 선택하거나 실패를 표시하면 저장 기록을 지운다. 접수가 4xx(403·409·422·429)로 거절되면 서버가 준 안내를 그대로 보이고 다음 요청은 새 요청 키를 쓰며, 네트워크 오류·5xx는 같은 요청 키로 이전 접수 결과를 이어서 확인한다. 영구 생성 이력 목록·다른 기기의 진행 작업 복구는 제공하지 않는다. 생성 결과 보관·소유자 삭제 API는 네 목적 모두 동일하며 채택한 사본은 기존 저장소 계약으로 보존한다.

실제 유료 모델 호출·DB migration·RabbitMQ·MinIO 통합은 로컬 단위 검증과 구분한다. 단위 테스트는 SDK/저장소 대역을 사용한다.
