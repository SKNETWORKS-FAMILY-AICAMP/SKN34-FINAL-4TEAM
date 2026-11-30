import { useEffect, useMemo, useRef } from 'react'
import { useSearchParams } from 'react-router'

import { appContainer } from '../../../../app/appContainer'
import { WRITING_ROLES, activeRun, lastRun, latestCompleted, type WritingRole, type WritingRun } from '../../../../domain/entities/writingEvaluation'
import type { WritingEvaluationUseCase } from '../../../../domain/usecases/WritingEvaluationUseCase'
import { useAsyncData } from '../../../shared/useAsyncData'
import type { AdminMutate } from './useAdminViewModel'

const POLL_MS = 15_000 // 대기·실행 중인 평가가 있으면 이 간격으로 목록을 다시 읽어 버튼 자리의 상태를 실제 값으로 맞춘다

/**
 * 집필 AI v3 평가(#1030). 고른 실행·역할·패널 상태는 주소(`wrun`·`wrole`·`pr`·`pf`·`pc`·`pk`)에 두어 '같은 실행·역할 지표 보기' 뒤 뒤로 가기가
 * 선택·필터·반복을 그대로 되살린다. 점수는 서버 값만 쓴다.
 */
export function useWritingEvaluationViewModel(mutate: AdminMutate, useCase: WritingEvaluationUseCase = appContainer.resolve('writingEvaluationUseCase')) {
  const [params, setParams] = useSearchParams()
  const runs = useAsyncData(() => useCase.runs(), [useCase])
  const list = useMemo(() => runs.data ?? [], [runs.data])
  const busy = list.some((r) => r.status === 'queued' || r.status === 'running')
  const reload = useRef(runs.retry)
  reload.current = runs.retry
  useEffect(() => {
    if (!busy) return
    const timer = setInterval(() => reload.current(), POLL_MS)
    return () => clearInterval(timer)
  }, [busy])

  const chosen = params.get('wrun')
  // 역할 표: 고른 실행이 있으면 그 실행, 없으면 역할마다 가장 최근 완료 실행(G 또는 S가 있는)
  // 고른 실행이 그 역할의 G·S를 담지 않으면(P만 돈 실행 등) 그 행은 결과 없음이다.
  const roleRuns = useMemo(() => new Map(WRITING_ROLES.map(({ role }) => {
    const graded = (r: WritingRun) => r.roles.includes(role) && (r.modes.includes('G') || r.modes.includes('S'))
    return [role, chosen ? list.find((r) => r.id === chosen && graded(r)) : latestCompleted(list, graded)]
  })), [list, chosen])
  const pipelineRun = (chosen && list.find((r) => r.id === chosen && r.modes.includes('P'))) || latestCompleted(list, (r) => r.modes.includes('P'))
  const ids = [...new Set([...roleRuns.values(), pipelineRun].flatMap((r) => (r ? [r.id] : [])))]
  const details = useAsyncData(async () => Object.fromEntries(await Promise.all(ids.map(async (id) => [id, await useCase.run(id)] as const))), [useCase, ids.join(',')])

  const set = (patch: Record<string, string | null>, push = false) => setParams((current) => {
    const next = new URLSearchParams(current)
    for (const [key, value] of Object.entries(patch)) {
      if (value === null) next.delete(key)
      else next.set(key, value)
    }
    return next
  }, { replace: !push })

  return {
    runs, details, list,
    choices: list.filter((r) => r.status === 'completed'),
    chosen, roleRun: (role: WritingRole) => roleRuns.get(role), pipelineRun,
    active: (role: WritingRole | null) => activeRun(list, role),
    last: (role: WritingRole | null) => lastRun(list, role),
    detail: (run?: WritingRun) => (run ? details.data?.[run.id] : undefined),
    choose: (id: string) => set({ wrun: id || null }),
    openRole: WRITING_ROLES.find((r) => r.role === params.get('wrole'))?.role ?? null,   // 주소 값은 역할 목록으로만 받는다
    toggleRole: (role: WritingRole) => set({ wrole: params.get('wrole') === role ? null : role }),
    panel: { open: params.get('pr') === '1', failedOnly: params.get('pf') === '1', caseId: params.get('pc'), rep: params.get('pk') === null ? null : Number(params.get('pk')) },
    togglePanel: () => set({ pr: params.get('pr') === '1' ? null : '1' }),
    setFailedOnly: (on: boolean) => set({ pf: on ? '1' : null }),
    selectRep: (caseId: string, rep: number) => set(params.get('pc') === caseId && params.get('pk') === String(rep) ? { pc: null, pk: null } : { pc: caseId, pk: String(rep) }),
    start: (role: WritingRole | null) =>
      mutate(`writing:${role ?? 'pipeline'}`, role ? '역할 평가(G·S)를 접수했어요. 상태는 이 자리에서 바뀌어요.' : '전체 파이프라인 평가(P)를 접수했어요. 상태는 이 자리에서 바뀌어요.',
        async () => { await useCase.start(role); reload.current() }),
  }
}
export type WritingVM = ReturnType<typeof useWritingEvaluationViewModel>
