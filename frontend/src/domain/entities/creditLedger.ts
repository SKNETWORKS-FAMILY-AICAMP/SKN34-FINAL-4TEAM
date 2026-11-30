/** Core 크레딧 원장(GET /api/v1/me/credits·history) 응답을 화면이 쓰는 값으로 옮긴 타입. 스튜디오 데모 AI 차감 상태(`credit.ts`)와는 별개입니다. */
export type CreditBalanceItem = { kind: string; remaining: number; expiresAt: string }
/** 사용 가능한 크레딧 합계와 지급분별 남은 양(소멸이 빠른 순). */
export type CreditBalance = { total: number; items: CreditBalanceItem[] }
/** revoke는 운영자 회수(DEC-57)로, 소비(spend)와 구분합니다. */
export type CreditHistoryType = 'grant' | 'spend' | 'expire' | 'revoke'
/** 한 사용이 어느 지급 종류에서 얼마인지. amount 부호는 장부 값 그대로입니다. */
export type CreditSource = { kind: string; amount: number }
/** 지급·사용·소멸 한 건. kind는 지급 종류 코드이고, operation은 사용처 접두사(지급은 null), sources는 종류별 금액입니다. */
export type CreditHistoryItem = { type: CreditHistoryType; kind: string; amount: number; occurredAt: string; operation?: string | null; sources?: CreditSource[] | null }
export type CreditOverview = { balance: CreditBalance; history: CreditHistoryItem[] }

const KIND_LABEL: Record<string, string> = { 'signup-trial': '가입 체험 크레딧', reward: '보상 크레딧', event: '이벤트 크레딧', operator: '운영자 지급 크레딧' }
/** 서버 지급 종류 코드를 화면 이름으로 바꿉니다. 모르는 코드는 숨기지 않고 그대로 보입니다. */
export const creditKindLabel = (kind: string) => KIND_LABEL[kind] ?? kind
const OPERATION_LABEL: Record<string, string> = {
  'serial-run': 'AI 자율 연재 · 회차 집필',
  'serial-choice': 'AI 자율 연재 · 다음 회차 선택지',
  'serial-summary': 'AI 자율 연재 · 회차 요약',
  'serial-sim': 'AI 자율 연재 · 시뮬레이션 미리보기',
  'operator-revoke': '운영자 회수',
}
/** 사용처 접두사를 화면 이름으로 바꿉니다. 모르는 접두사는 그대로, 없으면 빈 문자열입니다. */
export const creditOperationLabel = (op: string | null | undefined) => (op ? OPERATION_LABEL[op] ?? op : '')
/** '크레딧'을 뺀 지급 종류 이름. 운영자 지급 크레딧 → 운영자 지급. */
const kindShort = (kind: string) => creditKindLabel(kind).replace(/ ?크레딧$/, '')
/** 내역 표의 변동 부호: 지급만 +이고 사용·소멸·회수는 -입니다(회원 결제 내역과 운영 크레딧 표가 함께 씁니다). */
export const creditHistorySign: Record<CreditHistoryType, string> = { grant: '+', spend: '-', expire: '-', revoke: '-' }
export const creditHistoryLabel: Record<CreditHistoryType, string> = { grant: '지급', spend: '사용', expire: '소멸', revoke: '회수' }

/** 구분 단어를 뺀 내역 내용. 사용(spend)은 사용처, 없으면 옛 응답처럼 지급 종류 이름입니다. */
export const creditHistoryDetail = (item: CreditHistoryItem) => {
  if (item.type === 'spend') return item.operation ? creditOperationLabel(item.operation) : creditKindLabel(item.kind)
  if (item.type === 'grant') return kindShort(item.kind)
  if (item.type === 'expire') return `${kindShort(item.kind)}분`
  return item.operation ? creditOperationLabel(item.operation) : '운영자 회수'
}
/** 내역 행 제목. 구분과 내용을 한 줄로 잇습니다. */
export const creditHistoryTitle = (item: CreditHistoryItem) => `${creditHistoryLabel[item.type]} · ${creditHistoryDetail(item)}`

/** 사용 행이 어느 지급분에서 차감됐는지. 두 종류 이상이면 금액까지, 그 밖 행은 없습니다. */
export const creditHistorySourceLine = (item: CreditHistoryItem) => {
  if (item.type !== 'spend') return null
  const sources = item.sources ?? []
  const lot = (kind: string) => `${kindShort(kind)}분`
  if (sources.length >= 2) return `${sources.map((s) => `${lot(s.kind)} ${Math.abs(s.amount).toLocaleString('ko-KR')}`).join(' · ')}에서 차감`
  return `${lot(sources[0]?.kind ?? item.kind)}에서 차감`
}
