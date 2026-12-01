/**
 * 집필 AI v3 평가(#1028~#1030, docs/evaluation/writing-v3.md). 점수·분모·상태는 모두 서버(AI 집계) 값이고 화면은 옮기기만 합니다.
 * 여기에는 표시 이름과 고르기 규칙만 둡니다.
 */
export type WritingRole = 'guard' | 'main' | 'qa' | 'review' | 'world' | 'editing' | 'research' | 'rating'
export type WritingRunStatus = 'queued' | 'running' | 'completed' | 'failed'

export const WRITING_ROLES: { role: WritingRole; label: string }[] = [
  { role: 'guard', label: '요청 판정' }, { role: 'main', label: '메인 에이전트' }, { role: 'qa', label: '작품 질의응답' },
  { role: 'review', label: '원고 검수' }, { role: 'world', label: '세계관 검토' }, { role: 'editing', label: '기획·집필·수정' },
  { role: 'research', label: '고증 조사' }, { role: 'rating', label: '심의 등급' },
]
export const roleLabel = (role: WritingRole) => WRITING_ROLES.find((r) => r.role === role)?.label ?? role

type Shown = [WritingMetric['mode'], string, string]
const G = (metric: string, label: string): Shown => ['G', metric, label]
const S = (metric: string, label: string): Shown => ['S', metric, label]
const GEVAL = G('geval', 'G-Eval')
const FAITH = G('faithfulness', 'Faithfulness')
/** 역할마다 화면에 보이는 지표(순서·이름). 서버가 더 내는 진단(근거 확인 실패·기능 선택 개수 등)은 보이지 않는다. */
const ROLE_METRICS: Record<WritingRole, Shown[]> = {
  guard: [GEVAL, G('correct', '요청 판정 정확도'), G('f1', '기능 선택 F1')],
  main: [GEVAL, G('trajectory', '경로 일치')],
  qa: [GEVAL, FAITH, G('answer_correct', '답변 정확도'), S('recall_at_8', '검색 재현율@8')],
  review: [GEVAL, FAITH, G('consistency_detected', '설정 오류 탐지율'), S('relation_accuracy', '검색 정확도')],
  world: [GEVAL, FAITH, G('world_conflict_detected', '설정 충돌 탐지율'), S('relation_accuracy', '검색 정확도')],
  editing: [GEVAL],
  research: [GEVAL, FAITH, S('world_recall', '검색 재현율')],
  rating: [GEVAL, G('correct', '판정 정확도')],
}
/** 그 역할에 정한 지표 중 결과가 있는 것만 정한 순서로. */
export const roleMetrics = (role: WritingRole, metrics: WritingMetric[]) => ROLE_METRICS[role].flatMap(([mode, metric, label]) => {
  const found = metrics.find((m) => m.mode === mode && m.metric === metric)
  return found ? [{ ...found, label }] : []
})

export type WritingMetric = {
  mode: 'G' | 'S'; metric: string; mean: number | null; scored: number; planned: number; productFailures: number; unscored: number; notApplicable: number
}
export type WritingObserved = { zeroRoles: WritingRole[]; contract: boolean; error: string | null; http: number | null }
export type WritingRepetition = { rep: number; passed: boolean | null; traceId: string | null; observed: WritingObserved | null; roles: WritingRole[] }
export type WritingScenario = { case: string; label: string; role: WritingRole | null; expected: string; reps: WritingRepetition[] }
export type WritingPipeline = {
  official: number | null; held: boolean; roleScores: Record<string, number | null>; missing: { case: string; rep: number; role: WritingRole }[]
  passed: number; scored: number; total: number; scenarios: WritingScenario[]
}
export type WritingSummary = {
  counts: Record<string, { planned: number; scored: number }>
  roles: { role: WritingRole; metrics: WritingMetric[]; p: number | null }[]
  pipeline: WritingPipeline | null
}
export type WritingPromptUsed = { source: 'langfuse' | 'code'; versions: Record<string, number | null>; commit: string | null; files: Record<string, string> }
export type WritingRun = {
  id: string; label: string; source: 'import' | 'run'; modes: ('G' | 'S' | 'P')[]; roles: WritingRole[]; startedAt: string; status: WritingRunStatus
  finishedAt: string | null; error: string | null; model: string | null; judge: string | null; appCommit: string | null
  costUsd: number | null; costEstimated: boolean; prompts: Record<string, WritingPromptUsed>
}
export type WritingRunDetail = WritingRun & { summary: WritingSummary | null }

const DAY = new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
const kst = (iso: string) => DAY.formatToParts(new Date(iso)).filter((p) => p.type !== 'literal').map((p) => p.value)
/** 실행 이름: 버전 · 실행일(한국 시각). 같은 날 여러 번 돌릴 수 있는 새 실행은 시각까지, 이관한 과거 결과는 '과거 결과'를 붙인다. */
export const runDay = (iso: string) => kst(iso).slice(0, 3).join('.')
export const runLabel = (run: Pick<WritingRun, 'label' | 'startedAt' | 'source'>) => {
  const [y, m, d, h, min] = kst(run.startedAt)
  return run.source === 'import' ? `${run.label} · ${y}.${m}.${d} · 과거 결과` : `${run.label} · ${y}.${m}.${d} ${h}:${min}`
}

/** 조건에 맞는 가장 최근(시작 시각) 완료 실행. */
export const latestCompleted = (runs: WritingRun[], match: (run: WritingRun) => boolean) =>
  runs.filter((r) => r.status === 'completed' && match(r)).sort((a, b) => Date.parse(b.startedAt) - Date.parse(a.startedAt))[0]

/** 그 대상(역할 하나, null이면 전체 파이프라인)의 대기·실행 중인 실행: 버튼 자리에 실제 상태를 보인다. */
const target = (r: WritingRun, role: WritingRole | null) => r.source === 'run' && (role ? r.roles.length === 1 && r.roles[0] === role : r.modes.includes('P'))
export const activeRun = (runs: WritingRun[], role: WritingRole | null) => runs.find((r) => target(r, role) && (r.status === 'queued' || r.status === 'running'))
/** 그 대상을 화면에서 실행한 마지막 실행(상태 무관): 버튼 자리에 직전 완료·실패를 날짜와 함께 보인다. */
export const lastRun = (runs: WritingRun[], role: WritingRole | null) =>
  runs.filter((r) => target(r, role)).sort((a, b) => Date.parse(b.startedAt) - Date.parse(a.startedAt))[0]

export const officialText = (p: Pick<WritingPipeline, 'official' | 'held'>) => (p.official === null ? '산출 보류' : p.official.toFixed(2))
export const passText = ({ passed, total }: Pick<WritingPipeline, 'passed' | 'total'>) => (total ? `${passed} / ${total}회 (${(passed / total * 100).toFixed(1)}%)` : `${passed} / ${total}회`)
export const percent = (value: number | null) => (value === null ? '—' : `${(value * 100).toFixed(1)}%`)

/** 통과하지 못한 반복에서 관측한 것. 원인을 추정하지 않고 서버가 준 관측만 문장으로 옮긴다. */
export const observedText = (o: WritingObserved | null) => {
  if (!o) return ''
  if (o.error) return ['실행·채점 누락', o.error, o.http ? `HTTP ${o.http}` : ''].filter(Boolean).join(' · ')
  if (o.zeroRoles.length) return `G-Eval 0점 역할 · ${o.zeroRoles.map(roleLabel).join(', ')}`
  return o.contract ? '필수 경로·결과 계약 불일치' : ''
}

export const RUN_STATUS: Record<WritingRunStatus, string> = { queued: '대기 중', running: '실행 중', completed: '완료', failed: '실패' }
