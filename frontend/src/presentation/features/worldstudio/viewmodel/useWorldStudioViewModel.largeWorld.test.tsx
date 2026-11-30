// @vitest-environment jsdom
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'
import { MemoryRouter, Route, Routes } from 'react-router'
import { newSetting, type StudioSetting, type StudioWorld } from '../../../../domain/entities/studioWorld'
import type { WorldStudioRepository } from '../../../../domain/repositories/WorldStudioRepository'
import { WorldStudioUseCase } from '../../../../domain/usecases/WorldStudioUseCase'
import { putRelation } from '../../../../domain/entities/studioRelations'
import { useWorldStudioViewModel } from './useWorldStudioViewModel'

afterEach(cleanup)

const person = (title: string) => {
  const row = newSetting('people')
  row.item.title = title
  return row
}

function open(count: number | null, options: { summary?: boolean; degrees?: boolean } = {}) {
  const ga = person('가람'), na = person('나래')
  const relations = putRelation([ga, na], { subjectId: ga.item.id, targetId: na.item.id, predicate: 'friend_of', polarity: 'asserted' }).filter((s) => s.item.kind === 'relation')
  const cards = [ga, na]
  const full: StudioWorld = { id: 'qa', name: '세계', description: '', version: 2, settings: [...cards, ...relations], analysis: null, linkedWorkId: 'work-1' }
  const summary: StudioWorld = { ...full, settings: [...cards] }
  const read = vi.fn(async () => structuredClone(full))
  const relationshipDegrees = options.degrees ? { [cards[0].item.id]: 5, [cards[1].item.id]: 1 } : null
  const readSummary = vi.fn(async () => ({ world: structuredClone(summary), relationshipCount: count, relationshipDegrees }))
  const readCardRelations = vi.fn(async (_id: string, _cardId: string) => structuredClone(relations))
  const queryRelations = vi.fn(async () => ({ relationships: structuredClone(relations) as StudioSetting[], truncated: false }))
  const saveStudio = vi.fn(async (world: StudioWorld) => ({ ...world, version: world.version + 1 }))
  const saveStudioSummary = vi.fn(async (world: StudioWorld) => ({ ...world, settings: world.settings.filter((s) => s.item.kind !== 'relation'), version: world.version + 1, relationshipDegrees: options.degrees ? { [cards[0].item.id]: 9 } : null }))
  const repository: WorldStudioRepository = {
    listStudio: async () => [summary], read, create: vi.fn(), saveStudio, setPublication: vi.fn(),
    relationEpisodes: true,
    ...(options.summary === false ? {} : { readSummary, readCardRelations, queryRelations, saveStudioSummary }),
  }
  const useCase = new WorldStudioUseCase(repository)
  const wrapper = ({ children }: { children: ReactNode }) => (
    <MemoryRouter initialEntries={['/worldstudio/qa']}>
      <Routes><Route path="/worldstudio/:worldId" element={children} /></Routes>
    </MemoryRouter>
  )
  const hook = renderHook(() => useWorldStudioViewModel(useCase), { wrapper })
  return { ...hook, read, readSummary, readCardRelations, queryRelations, saveStudio, saveStudioSummary, relations, cards }
}

it('keeps a world at the 3000 boundary on the full read', async () => {
  const { result, read, readSummary } = open(3000)
  await waitFor(() => expect(result.current.editing?.id).toBe('qa'))
  expect(result.current.largeWorld).toBe(false)
  expect(readSummary).toHaveBeenCalledWith('qa', expect.any(AbortSignal), undefined)
  expect(read).toHaveBeenCalledWith('qa', expect.any(AbortSignal), undefined)
  expect(result.current.editing?.settings.some((s) => s.item.kind === 'relation')).toBe(true)
})

it('opens a large world from the summary and does not read every relation', async () => {
  const { result, read, readSummary } = open(3001)
  await waitFor(() => expect(result.current.largeWorld).toBe(true))
  expect(readSummary).toHaveBeenCalled()
  expect(read).not.toHaveBeenCalled()
  expect(result.current.editing?.settings.some((s) => s.item.kind === 'relation')).toBe(false)
})

it('treats a missing relationship count as a small world', async () => {
  const { result, read } = open(null)
  await waitFor(() => expect(result.current.editing?.id).toBe('qa'))
  expect(result.current.largeWorld).toBe(false)
  expect(read).toHaveBeenCalled()
})

it('leaves a repository without summary reads on the existing read path', async () => {
  const { result, read, readSummary } = open(1, { summary: false })
  await waitFor(() => expect(result.current.editing?.id).toBe('qa'))
  expect(result.current.largeWorld).toBe(false)
  expect(readSummary).not.toHaveBeenCalled()
  expect(read).toHaveBeenCalledTimes(1)
  expect(result.current.editing?.settings.some((s) => s.item.kind === 'relation')).toBe(true)
})

it('fills relation degrees only for a large world and replaces them after a summary save', async () => {
  const small = open(3000, { degrees: true })
  await waitFor(() => expect(small.result.current.editing?.id).toBe('qa'))
  expect(small.result.current.relationDegrees.size).toBe(0)
  small.unmount()
  const { result, cards } = open(3001, { degrees: true })
  await waitFor(() => expect(result.current.largeWorld).toBe(true))
  expect(result.current.relationDegrees.get(cards[0].item.id)).toBe(5)
  expect(result.current.relationDegrees.get(cards[1].item.id)).toBe(1)
  act(() => result.current.patch({ description: '고친 설명' }))
  await act(async () => { await result.current.save() })
  expect(result.current.relationDegrees.get(cards[0].item.id)).toBe(9)
  expect(result.current.relationDegrees.has(cards[1].item.id)).toBe(false)
})

it('caches queryRelations by episode and sorted card ids', async () => {
  const { result, queryRelations, read } = open(3001)
  await waitFor(() => expect(result.current.largeWorld).toBe(true))
  const signal = new AbortController().signal
  await act(async () => { await result.current.queryRelations(['b', 'a'], signal) })
  await act(async () => { await result.current.queryRelations(['a', 'b'], signal) })
  expect(queryRelations).toHaveBeenCalledTimes(1)
  expect(queryRelations).toHaveBeenCalledWith('qa', ['b', 'a'], undefined, signal)
  await act(async () => { await result.current.selectEpisode(2) })
  expect(read).not.toHaveBeenCalled()
  await act(async () => { await result.current.queryRelations(['a', 'b'], signal) })
  expect(queryRelations).toHaveBeenCalledTimes(2)
  expect(queryRelations).toHaveBeenLastCalledWith('qa', ['a', 'b'], 2, signal)
})

it('loads card relations for the open episode', async () => {
  const { result, readCardRelations, cards } = open(3001)
  await waitFor(() => expect(result.current.largeWorld).toBe(true))
  await act(async () => { await result.current.selectEpisode(4) })
  const rows = await result.current.cardRelations(cards[0].item.id)
  expect(readCardRelations).toHaveBeenCalledWith('qa', cards[0].item.id, 4, undefined)
  expect(rows.some((s) => s.item.kind === 'relation')).toBe(true)
})

it('saves a large world through the summary response and does not replace relations', async () => {
  const { result, saveStudio, saveStudioSummary } = open(3001)
  await waitFor(() => expect(result.current.largeWorld).toBe(true))
  act(() => result.current.patch({ description: '고친 설명' }))
  await act(async () => { await result.current.save() })
  expect(saveStudio).not.toHaveBeenCalled()
  expect(saveStudioSummary).toHaveBeenCalledTimes(1)
  const saved = saveStudioSummary.mock.calls[0][0]
  expect(saved.settings.some((s: StudioSetting) => s.item.kind === 'relation')).toBe(false)
  expect(saved.description).toBe('고친 설명')
})

it('refuses import on a large world and keeps the draft', async () => {
  const { result } = open(3001)
  await waitFor(() => expect(result.current.largeWorld).toBe(true))
  const before = result.current.editing!.settings
  let accepted = true
  act(() => { accepted = result.current.importSettings({ cards: [person('가져온 설정')], relations: [] }) })
  expect(accepted).toBe(false)
  expect(result.current.error).toContain('대규모 세계관에서는 아직 지원하지 않아요')
  expect(result.current.editing!.settings).toBe(before)
})

it('locks card deletion on a large world because unloaded relations would be reported as zero', async () => {
  const { result, cards } = open(3001)
  await waitFor(() => expect(result.current.largeWorld).toBe(true))
  expect(result.current.deleteLock).toBe('대규모 세계관에서는 아직 지원하지 않아요')
  const before = result.current.editing!.settings
  let deleted = true
  act(() => { deleted = result.current.deleteCard(cards[0].item.id) })
  expect(deleted).toBe(false)
  expect(result.current.error).toContain('대규모 세계관에서는 아직 지원하지 않아요')
  expect(result.current.editing!.settings).toBe(before)
})

it('forgets cached relations after a successful save or reread of the same view', async () => {
  const { result, queryRelations } = open(3001)
  await waitFor(() => expect(result.current.largeWorld).toBe(true))
  const signal = new AbortController().signal
  await act(async () => { await result.current.queryRelations(['a'], signal) })
  await act(async () => { await result.current.queryRelations(['a'], signal) })
  expect(queryRelations).toHaveBeenCalledTimes(1)
  act(() => result.current.patch({ description: '고친 설명' }))
  await act(async () => { await result.current.save() })
  await act(async () => { await result.current.queryRelations(['a'], signal) })
  expect(queryRelations).toHaveBeenCalledTimes(2)
  await act(async () => { await result.current.open('qa') })
  await act(async () => { await result.current.queryRelations(['a'], signal) })
  expect(queryRelations).toHaveBeenCalledTimes(3)
})

it('keeps only the 20 most recent relation query keys', async () => {
  const { result, queryRelations } = open(3001)
  await waitFor(() => expect(result.current.largeWorld).toBe(true))
  const signal = new AbortController().signal
  for (let i = 0; i < 20; i++) {
    await act(async () => { await result.current.queryRelations([`id-${i}`], signal) })
  }
  await act(async () => { await result.current.queryRelations(['id-0'], signal) })
  expect(queryRelations).toHaveBeenCalledTimes(20)
  await act(async () => { await result.current.queryRelations(['id-20'], signal) })
  expect(queryRelations).toHaveBeenCalledTimes(21)
  await act(async () => { await result.current.queryRelations(['id-0'], signal) })
  expect(queryRelations).toHaveBeenCalledTimes(21)
  await act(async () => { await result.current.queryRelations(['id-1'], signal) })
  expect(queryRelations).toHaveBeenCalledTimes(22)
})
