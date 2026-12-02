// @vitest-environment jsdom
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { Provider } from 'react-redux'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'
import { createAppStore } from '../../../../app/store'
import type { Analysis } from '../../../../domain/entities/initialWorld'
import type { InitialWorldRepository } from '../../../../domain/repositories/InitialWorldRepository'
import type { WorldStudioRepository } from '../../../../domain/repositories/WorldStudioRepository'
import type { StudioWorld, WorldRevision } from '../../../../domain/entities/studioWorld'
import { InitialWorldUseCase } from '../../../../domain/usecases/InitialWorldUseCase'
import { WorldStudioUseCase } from '../../../../domain/usecases/WorldStudioUseCase'
import { useInitialWorldReview } from './useInitialWorldReview'
import { useWorldRevisions } from './useWorldRevisions'

const BLOCK = '대규모 세계관에서는 아직 지원하지 않아요'
afterEach(() => { cleanup(); vi.unstubAllGlobals() })
beforeEach(() => { vi.stubGlobal('navigator', { locks: { request: vi.fn(async (_name: string, _options: unknown, action: (held: object) => unknown) => action({})) } }) })

const world: StudioWorld = { id: crypto.randomUUID(), name: '초안', description: '', version: 2, currentRevisionId: null, settings: [], analysis: null }
const frozen: WorldRevision = { worldId: world.id, revisionId: crypto.randomUUID(), revisionNo: 1, name: '확정', description: '', parentRevisionId: null, restoredFromRevisionId: null, cards: [], relationships: null, relationshipStatus: 'not_recorded' }

it('does not restore a confirmed revision on a large world', async () => {
  const repo: WorldStudioRepository = {
    listStudio: vi.fn(), read: vi.fn(), create: vi.fn(), saveStudio: vi.fn(), setPublication: vi.fn(),
    revisions: vi.fn(async () => []), revision: vi.fn(async () => frozen), confirm: vi.fn(), restoreRevision: vi.fn(async () => world),
    pendingConfirmation: () => null, acknowledgeConfirmation: vi.fn(),
  }
  const store = createAppStore({ role: 'user', memberId: 'owner' })
  const useCase = new WorldStudioUseCase(repo)
  const reload = vi.fn(async () => world)
  const lock = vi.fn()
  const wrapper = ({ children }: { children: ReactNode }) => <Provider store={store}>{children}</Provider>
  const { result } = renderHook(() => useWorldRevisions(world.id, true, world, false, reload, lock, useCase, null, BLOCK), { wrapper })
  await waitFor(() => expect(result.current.busy).toBe(false))
  await act(async () => { await result.current.restore(frozen.revisionId, 1) })
  expect(repo.restoreRevision).not.toHaveBeenCalled()
  expect(result.current.error).toContain(BLOCK)
})

it('does not apply approved AI candidates on a large world', async () => {
  const analysis: Analysis = { analysisId: crypto.randomUUID(), basis: { draftRevision: 2, relationshipVersion: 1, currentRevisionId: null, inputHash: 'hash' }, executionStatus: 'completed', freshness: 'current', output: { schemaVersion: 'initial-world.v1', candidates: [], diagnostics: [] }, candidateIds: {}, decisions: [] }
  const repo: InitialWorldRepository = { list: vi.fn(async () => [analysis]), read: vi.fn(), receipt: vi.fn(), pending: () => null, mutate: vi.fn(), resume: vi.fn(), acknowledge: vi.fn() }
  const store = createAppStore({ role: 'user', memberId: 'owner' })
  const useCase = new InitialWorldUseCase(repo)
  const reload = vi.fn(async () => undefined)
  const lock = vi.fn()
  const wrapper = ({ children }: { children: ReactNode }) => <Provider store={store}>{children}</Provider>
  const { result } = renderHook(() => useInitialWorldReview(world.id, true, false, 2, reload, lock, useCase, BLOCK), { wrapper })
  await waitFor(() => expect(result.current.analysis?.analysisId).toBe(analysis.analysisId))
  await act(async () => { await result.current.apply(['candidate']) })
  expect(repo.mutate).not.toHaveBeenCalled()
  expect(result.current.error).toContain(BLOCK)
})

it('does not resume a pending AI apply on a large world', async () => {
  const analysis: Analysis = { analysisId: crypto.randomUUID(), basis: { draftRevision: 2, relationshipVersion: 1, currentRevisionId: null, inputHash: 'hash' }, executionStatus: 'completed', freshness: 'current', output: { schemaVersion: 'initial-world.v1', candidates: [], diagnostics: [] }, candidateIds: {}, decisions: [] }
  const repo: InitialWorldRepository = { list: vi.fn(async () => [analysis]), read: vi.fn(), receipt: vi.fn(), pending: () => null, mutate: vi.fn(), resume: vi.fn(), acknowledge: vi.fn() }
  const store = createAppStore({ role: 'user', memberId: 'owner' })
  const useCase = new InitialWorldUseCase(repo)
  const reload = vi.fn(async () => undefined)
  const lock = vi.fn()
  const wrapper = ({ children }: { children: ReactNode }) => <Provider store={store}>{children}</Provider>
  const { result } = renderHook(() => useInitialWorldReview(world.id, true, false, 2, reload, lock, useCase, BLOCK), { wrapper })
  await waitFor(() => expect(result.current.analysis?.analysisId).toBe(analysis.analysisId))
  await act(async () => { await result.current.recover() })
  expect(repo.resume).not.toHaveBeenCalled()
  expect(reload).not.toHaveBeenCalled()
  expect(result.current.error).toContain(BLOCK)
})
