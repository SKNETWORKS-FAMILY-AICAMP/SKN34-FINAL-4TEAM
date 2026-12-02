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

const METRICS: Record<string, string> = {
  geval: '생성 품질(G-Eval)', faithfulness: '근거 충실도(Faithfulness)', trajectory: '기대 경로(AgentEvals)', correct: '판정 정확도', answer_correct: '답변 정확도',
  f1: '기능 선택 F1', consistency_detected: '설정 모순 탐지', world_conflict_detected: '설정 충돌 탐지', bad_reason: '근거 확인 실패',
  evidence_recall: '근거 재현율', evidence_mrr: '근거 순위(MRR)', anchor_kept: '직전 회차 유지', future_leak: '미래 누설',
}
export const metricLabel = (metric: string) => METRICS[metric] ?? metric

/** NovelBrain(`novelbrain.context`)을 쓰는 역할: 검색(S)을 대신하는 N 평가가 있다(docs/evaluation/writing-v3.md#novelbrain-평가n). */
export const NOVELBRAIN_ROLES: WritingRole[] = ['qa', 'review', 'world', 'editing']
/** 낮을수록 좋은 지표(미래 누설). 막대가 차면 나쁜 것이다. */
export const lowerIsBetter = (metric: string) => metric === 'future_leak'
/** 지표 값 글: 근거 순위(MRR)는 0~1 소수, 나머지는 백분율. */
export const metricText = ({ metric, mean }: Pick<WritingMetric, 'metric' | 'mean'>) => (mean === null ? '—' : metric === 'evidence_mrr' ? mean.toFixed(2) : percent(mean))

const FIRST = ['geval', 'faithfulness', 'trajectory']
const NOVELBRAIN = ['evidence_recall', 'evidence_mrr', 'anchor_kept', 'future_leak']
/** 펼친 지표 순서: G의 공통 G-Eval·필수 지표(근거 충실도·기대 경로) → G 진단 → N(재현율·순위·직전 회차·누설). 서버는 이름순으로 준다. */
export const orderedMetrics = (metrics: WritingMetric[]) => [...metrics].sort((a, b) => {
  const rank = (m: WritingMetric) => (m.mode === 'N' ? 10 + NOVELBRAIN.indexOf(m.metric) : FIRST.includes(m.metric) ? FIRST.indexOf(m.metric) : 5)
  return rank(a) - rank(b) || a.metric.localeCompare(b.metric)
})

/** 역할마다 화면에 보이는 지표(사용자 결정 2026-12-01, 검색 S → NovelBrain N 2026-12-02). 그 밖의 지표는 결과·API에 남지만 화면에서 뺀다. */
const ROLE_METRICS: Record<WritingRole, string[]> = {
  guard: ['G:geval', 'G:correct', 'G:f1'],
  main: ['G:geval', 'G:trajectory'],
  qa: ['G:geval', 'G:faithfulness', 'G:answer_correct', 'N:evidence_recall', 'N:evidence_mrr', 'N:future_leak'],
  review: ['G:geval', 'G:faithfulness', 'G:consistency_detected', 'N:evidence_recall', 'N:future_leak'],
  world: ['G:geval', 'G:faithfulness', 'G:world_conflict_detected', 'N:evidence_recall', 'N:future_leak'],
  editing: ['G:geval', 'N:evidence_recall', 'N:anchor_kept', 'N:future_leak'],
  research: ['G:geval', 'G:faithfulness'],
  rating: ['G:geval', 'G:correct'],
}
export const roleMetrics = (role: WritingRole, metrics: WritingMetric[]) => orderedMetrics(metrics.filter((m) => ROLE_METRICS[role].includes(`${m.mode}:${m.metric}`)))

export type WritingMetric = {
  mode: 'G' | 'N'; metric: string; mean: number | null; scored: number; planned: number; productFailures: number; unscored: number; notApplicable: number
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
  id: string; label: string; source: 'import' | 'run'; modes: ('G' | 'N' | 'P')[]; roles: WritingRole[]; startedAt: string; status: WritingRunStatus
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
