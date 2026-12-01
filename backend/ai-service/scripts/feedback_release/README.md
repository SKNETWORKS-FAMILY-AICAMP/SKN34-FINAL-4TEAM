---
language:
- ko
base_model: beomi/KcELECTRA-base
tags:
- onnx
- text-classification
---

# STORYFORK 댓글 피드백 분석

한국어 웹소설 독자 댓글에서 피드백을 찾고 양성 댓글의 대표 항목 하나를 선택한다. 서비스는 CPU ONNX Runtime에서 토크나이저의 최대 256토큰과 동적 패딩을 사용한다. 두 디렉터리의 model.onnx, tokenizer.json, manifest.json을 각각 함께 사용한다.

| 번들 | 모델 | 학습과 출력 |
|---|---|---|
| service-binary-v13-5097 | service-binary-v13-5097-epoch3 | v13 전체 5,097건. 두 logit에 softmax를 적용한 양성 클래스 1의 확률이 0.50을 엄격히 초과하면 피드백 |
| primary-g2 | kcelectra-g2-5129-8456e235 | 5,129건. 역빈도 제곱근 가중 교차엔트로피. 8개 logit의 softmax argmax |

G2 출력 순서는 plot, logic, character, style, typo, schedule, overall_work, other다. 비피드백은 대표 항목을 비워 둔다. 단일 대표 항목 출력만으로 여러 의견의 감정 방향을 알 수 없다.

## 평가와 한계

S5는 5회차 146건의 독립 블라인드 AI 재판독이며 이진 및 End-to-End 평가 가능 수는 132건이다. 최종 임계값에서 이진 Precision 0.7797, Recall 0.8214, Macro-F1 0.8228, FP 13, FN 10, 구체적 개선 의견 검출 16/17, E2E Accuracy 93/132, E2E 9-class Macro-F1 0.4208을 기록했다. 높은 임계값을 통과하지 못한 93건을 별도로 구성한 R에서 0.50은 유효 57건, 오탐 21건, 보류 15건을 추가로 통과시켰다. 두 표본은 용도가 다르며 인간 Gold 검증은 확보되지 않았다. 희소 항목과 세부 유형별 성능에는 표본 수 제한이 있다.

## 출처 및 배포 범위

기반 모델은 beomi/KcELECTRA-base revision 681201a097b8120e6dd2a2e63a3e13d338736f88이다. 원 저작자는 Junbum Lee이며 MIT 고지 원문을 LICENSE-KcELECTRA에 수록했다. [기반 모델 카드](https://huggingface.co/beomi/KcELECTRA-base) · [원 저작권 고지](https://github.com/Beomi/KcELECTRA/blob/main/LICENSE)

STORYFORK 파생 가중치의 공개·재배포 권한과 원천 댓글 이용조건에 대한 프로젝트 승인은 별도로 확인해야 한다. 이 묶음은 로컬 배포 준비본이다. 원문 댓글, 라벨, 신원 정보, 학습 체크포인트는 업로드 묶음에서 제외했다.

## 버전 고정

승인 후 두 번들을 같은 HF 모델 저장소의 한 커밋으로 등록한다. 배포 명세에 저장소 ID와 40자리 커밋 SHA, artifact_sha256.csv를 함께 고정한다. 확보 시 snapshot_download의 revision에 해당 SHA를 지정하고 여섯 파일의 SHA256을 대조한 뒤 디렉터리를 각각 읽기 전용으로 마운트한다. 공개 브랜치명과 이동 가능한 태그만으로 배포하지 않는다. 롤백을 위해 직전 번들의 커밋·파일 해시와 당시의 FEEDBACK_THRESHOLD를 함께 보존한다.
