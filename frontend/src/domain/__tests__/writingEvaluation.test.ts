import { describe, expect, it, vi } from 'vitest'

import { OperationsError } from '../entities/operations'
import {
  NOVELBRAIN_ROLES, WRITING_ROLES, activeRun, lastRun, latestCompleted, lowerIsBetter, metricLabel, metricText, observedText, officialText, orderedMetrics, passText, roleMetrics, runLabel,
  type WritingMetric, type WritingRun,
} from '../entities/writingEvaluation'
import type { WritingEvaluationRepository } from '../repositories/WritingEvaluationRepository'
import { WritingEvaluationUseCase } from '../usecases/WritingEvaluationUseCase'

const run = (over: Partial<WritingRun>): WritingRun => ({
  id: 'r', label: 'v3', source: 'run', modes: ['G', 'N'], roles: ['qa'], startedAt: '2026-11-30T03:00:00Z', status: 'completed',
  finishedAt: null, error: null, model: null, judge: null, appCommit: null, costUsd: null, costEstimated: true, prompts: {}, ...over,
})

describe('집필 v3 평가 표시', () => {
  it('8역할을 정해진 순서와 한국어 이름으로 보인다', () => {
    expect(WRITING_ROLES.map((r) => r.label)).toEqual(['요청 판정', '메인 에이전트', '작품 질의응답', '원고 검수', '세계관 검토', '기획·집필·수정', '고증 조사', '심의 등급'])
  })

  it('실행 이름은 버전·실행일이고 이관한 과거 결과는 그렇다고 밝힌다', () => {
    expect(runLabel(run({ startedAt: '2026-11-27T06:21:25+00:00', source: 'import' }))).toBe('v3 · 2026.11.27 · 과거 결과')
    expect(runLabel(run({ startedAt: '2026-11-30T15:30:00Z' }))).toBe('v3 · 2026.12.01 00:30')   // 한국 시각, 같은 날 여러 실행을 가리도록 시각까지
  })

  it('역할·모드의 가장 최근 완료 실행을 고르고 실행 중인 것은 따로 찾는다', () => {
    const runs = [run({ id: 'old', startedAt: '2026-11-27T00:00:00Z', modes: ['G', 'P'], roles: ['guard', 'qa'] }),
      run({ id: 'new', startedAt: '2026-11-29T00:00:00Z' }), run({ id: 'busy', startedAt: '2026-11-30T00:00:00Z', status: 'running' }),
      run({ id: 'p', startedAt: '2026-11-28T00:00:00Z', modes: ['P'], roles: ['guard', 'qa'], status: 'failed' })]
    expect(latestCompleted(runs, (r) => r.roles.includes('qa') && r.modes.includes('G'))?.id).toBe('new')
    expect(latestCompleted(runs, (r) => r.modes.includes('P'))?.id).toBe('old')
    expect(activeRun(runs, 'qa')?.id).toBe('busy')
    expect(activeRun(runs, null)).toBeUndefined()
    expect(lastRun(runs, null)?.id).toBe('p')   // 버튼 자리의 직전 결과: 전체 P의 마지막 실행은 실패
    expect(lastRun(runs, 'qa')?.id).toBe('busy')
  })

  it('공식 점수는 보류를 0으로 보이지 않고 통과는 분모와 비율을 함께 보인다', () => {
    expect(officialText({ official: 56.9783775, held: false })).toBe('56.98')
    expect(officialText({ official: null, held: true })).toBe('산출 보류')
    expect(passText({ passed: 12, total: 33 })).toBe('12 / 33회 (36.4%)')
    expect(passText({ passed: 0, total: 0 })).toBe('0 / 0회')
  })

  it('관측은 원인을 추정하지 않고 본 것만 적는다', () => {
    expect(observedText({ zeroRoles: ['qa'], contract: false, error: null, http: null })).toBe('G-Eval 0점 역할 · 작품 질의응답')
    expect(observedText({ zeroRoles: [], contract: true, error: null, http: null })).toBe('필수 경로·결과 계약 불일치')
    expect(observedText({ zeroRoles: [], contract: false, error: 'ContentCallFailed', http: 502 })).toBe('실행·채점 누락 · ContentCallFailed · HTTP 502')
    expect(observedText(null)).toBe('')
  })

  it('펼친 지표는 공통 G-Eval을 맨 앞에, 필수 지표·진단 다음에 NovelBrain(N)을 재현율·순위·직전 회차·누설 순으로 둔다', () => {
    const m = (mode: 'G' | 'N', metric: string): WritingMetric => ({ mode, metric, mean: 1, scored: 1, planned: 1, productFailures: 0, unscored: 0, notApplicable: 0 })
    const got = orderedMetrics([m('N', 'future_leak'), m('N', 'anchor_kept'), m('N', 'evidence_mrr'), m('N', 'evidence_recall'),
      m('G', 'answer_correct'), m('G', 'faithfulness'), m('G', 'geval'), m('G', 'trajectory')])
    expect(got.map((x) => x.metric)).toEqual(['geval', 'faithfulness', 'trajectory', 'answer_correct', 'evidence_recall', 'evidence_mrr', 'anchor_kept', 'future_leak'])
  })

  it('NovelBrain을 쓰는 역할은 질의응답·검수·세계관·집필이고, 순위는 소수로·누설은 낮을수록 좋은 지표로 보인다', () => {
    expect(NOVELBRAIN_ROLES).toEqual(['qa', 'review', 'world', 'editing'])
    expect(metricText({ metric: 'evidence_mrr', mean: 0.343 })).toBe('0.34')
    expect(metricText({ metric: 'evidence_recall', mean: 0.6548 })).toBe('65.5%')
    expect(metricText({ metric: 'future_leak', mean: null })).toBe('—')
    expect(lowerIsBetter('future_leak')).toBe(true)
    expect(lowerIsBetter('evidence_recall')).toBe(false)
    expect(metricLabel('evidence_recall')).toBe('근거 재현율')
  })

  it('역할마다 정한 지표만 남기고(이름은 그대로) 그 밖의 지표는 뺀다', () => {
    const m = (mode: 'G' | 'N', metric: string): WritingMetric => ({ mode, metric, mean: 1, scored: 1, planned: 1, productFailures: 0, unscored: 0, notApplicable: 0 })
    const all = ['geval', 'faithfulness', 'trajectory', 'correct', 'f1', 'answer_correct', 'consistency_detected', 'world_conflict_detected', 'bad_reason']
      .map((x) => m('G', x)).concat(['evidence_recall', 'evidence_mrr', 'anchor_kept', 'future_leak'].map((x) => m('N', x)))
    const shown = (role: Parameters<typeof roleMetrics>[0]) => roleMetrics(role, all).map((x) => `${x.mode}:${x.metric}`)
    expect(shown('guard')).toEqual(['G:geval', 'G:correct', 'G:f1'])
    expect(shown('main')).toEqual(['G:geval', 'G:trajectory'])
    expect(shown('qa')).toEqual(['G:geval', 'G:faithfulness', 'G:answer_correct', 'N:evidence_recall', 'N:evidence_mrr', 'N:future_leak'])
    expect(shown('review')).toEqual(['G:geval', 'G:faithfulness', 'G:consistency_detected', 'N:evidence_recall', 'N:future_leak'])
    expect(shown('world')).toEqual(['G:geval', 'G:faithfulness', 'G:world_conflict_detected', 'N:evidence_recall', 'N:future_leak'])
    expect(shown('editing')).toEqual(['G:geval', 'N:evidence_recall', 'N:anchor_kept', 'N:future_leak'])
    expect(shown('research')).toEqual(['G:geval', 'G:faithfulness'])
    expect(shown('rating')).toEqual(['G:geval', 'G:correct'])
  })

  it('지표 이름은 한국어로, 모르는 지표는 그대로 보인다', () => {
    expect(metricLabel('faithfulness')).toBe('근거 충실도(Faithfulness)')
    expect(metricLabel('new_metric')).toBe('new_metric')
  })
})

describe('집필 v3 평가 실행', () => {
  it('역할이 없으면 전체 파이프라인, 있으면 그 역할을 보내고 모르는 역할은 보내지 않는다', async () => {
    const start = vi.fn(async () => {})
    const useCase = new WritingEvaluationUseCase({ start, runs: vi.fn(), run: vi.fn() } as unknown as WritingEvaluationRepository)
    await useCase.start(null)
    await useCase.start('rating')
    await expect(useCase.start('novelist' as never)).rejects.toThrow(new OperationsError('평가할 역할을 골라 주세요.'))
    expect(start.mock.calls).toEqual([[null], ['rating']])
  })
})
