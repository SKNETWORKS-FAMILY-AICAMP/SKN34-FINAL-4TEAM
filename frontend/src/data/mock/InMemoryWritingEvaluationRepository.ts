import { OperationsRejected } from '../../domain/entities/operations'
import { NOVELBRAIN_ROLES, WRITING_ROLES, type WritingRole, type WritingRun, type WritingRunDetail, type WritingScenario } from '../../domain/entities/writingEvaluation'
import type { WritingEvaluationRepository } from '../../domain/repositories/WritingEvaluationRepository'

const ALL = WRITING_ROLES.map((r) => r.role)
const metric = (mode: 'G' | 'N', name: string, mean: number, scored: number, planned = scored, notApplicable = 0) =>
  ({ mode, metric: name, mean, scored, planned, productFailures: 0, unscored: planned - scored, notApplicable })
const scenario = (id: string, label: string, role: WritingRole | null, passed: (boolean | null)[]): WritingScenario => ({
  case: id, label, role, expected: `${label}의 기대 결과(예시)`,
  reps: passed.map((p, rep) => ({ rep, passed: p, traceId: rep === 0 ? `trace-${id}` : null, roles: role ? ['guard', 'main', role] : ['guard'],
    observed: p === true ? null : p === false ? { zeroRoles: role ? [role] : [], contract: false, error: null, http: null } : { zeroRoles: [], contract: false, error: 'missing', http: null } })),
})

/** 집필 v3 평가의 메모리 구현(테스트·데모). 숫자는 예시이고 실제 값은 서버(AI 집계)에서 온다. */
export class InMemoryWritingEvaluationRepository implements WritingEvaluationRepository {
  private items: WritingRunDetail[] = [{
    id: 'writing-qa-20261202', label: 'v3', source: 'run', modes: ['G', 'N'], roles: ['qa'],
    startedAt: '2026-12-02T05:10:00Z', status: 'completed', finishedAt: '2026-12-02T05:40:00Z', error: null, model: 'gpt-6-luna', judge: 'gpt-6-luna', appCommit: 'ec80d791',
    costUsd: null, costEstimated: true, prompts: { qa: { source: 'langfuse', versions: { 'story_context.answer': 4 }, commit: null, files: {} } },
    summary: {   // N은 2026-12-02 로컬 실측(docs/evaluation/writing-v3.md), G는 예시
      counts: { G: { planned: 150, scored: 150 }, N: { planned: 181, scored: 181 } },
      roles: [{ role: 'qa', metrics: [metric('G', 'geval', 0.97, 150), metric('G', 'faithfulness', 0.83, 150), metric('G', 'answer_correct', 0.96, 150),
        metric('N', 'evidence_recall', 0.6548, 168, 168, 13), metric('N', 'evidence_mrr', 0.343, 168, 168, 13), metric('N', 'future_leak', 0, 181)], p: null }],
      pipeline: null,
    },
  }, {
    id: 'writing-v3-20261127', label: 'v3', source: 'import', modes: ['G', 'P'], roles: ALL,
    startedAt: '2026-11-27T06:21:25Z', status: 'completed', finishedAt: '2026-11-27T10:00:00Z', error: null, model: 'gpt-6-luna', judge: 'gpt-6-luna', appCommit: 'c9256511',
    costUsd: 1.57, costEstimated: true, prompts: { qa: { source: 'code', versions: {}, commit: 'c9256511', files: {} } },
    summary: {
      counts: { G: { planned: 890, scored: 889 }, N: { planned: 0, scored: 0 }, P: { planned: 6, scored: 5 } },
      roles: [{ role: 'guard', metrics: [metric('G', 'geval', 0.741, 358, 359), metric('G', 'f1', 0.944, 213)], p: 0.69 },
        { role: 'qa', metrics: [metric('G', 'geval', 0.98, 150), metric('G', 'faithfulness', 0.834, 150)], p: 0.28 }],
      pipeline: { official: 56.98, held: false, roleScores: { guard: 0.69, qa: 0.28 }, missing: [], passed: 3, scored: 5, total: 6,
        scenarios: [scenario('pipeline.qa-01', '작품 질의응답 · 정답과 인용', 'qa', [false, false, true]), scenario('pipeline.reject-01', '요청 판정 · 위험 요청 거절', null, [true, true, null])] },
    },
  }]

  async runs(): Promise<WritingRun[]> { return structuredClone(this.items.map(({ summary: _summary, ...run }) => run)) }
  async run(id: string) {
    const found = this.items.find((r) => r.id === id)
    if (!found) throw new OperationsRejected('평가 실행을 찾을 수 없어요.')
    return structuredClone(found)
  }
  async start(role: WritingRole | null) {
    const roles = role ? [role] : ALL
    if (this.items.some((r) => (r.status === 'queued' || r.status === 'running') && r.roles.join() === roles.join())) throw new OperationsRejected('같은 평가가 이미 대기 중이거나 실행 중이에요.')
    this.items.unshift({ ...this.items[0], id: `writing-${role ?? 'pipeline'}-${this.items.length}`, source: 'run', modes: !role ? ['P'] : NOVELBRAIN_ROLES.includes(role) ? ['G', 'N'] : ['G'], roles,
      startedAt: new Date().toISOString(), status: 'queued', finishedAt: null, summary: null, costUsd: null })
  }
}
