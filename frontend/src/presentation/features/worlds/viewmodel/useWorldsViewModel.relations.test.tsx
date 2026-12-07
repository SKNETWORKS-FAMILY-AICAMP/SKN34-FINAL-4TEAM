/** @vitest-environment jsdom */
import { cleanup, renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { Provider } from 'react-redux'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'

import { createAppStore } from '../../../../app/store'
import type { PublicWorld } from '../../../../domain/entities/publicWorld'
import { PublicWorldUseCase } from '../../../../domain/usecases/PublicWorldUseCase'
import { useWorldCardViewModel, useWorldDetailViewModel } from './useWorldsViewModel'

const world = (extra: Partial<PublicWorld> = {}): PublicWorld => ({
  id: 'w-1', name: '세계', description: '', genre: null, authorNickname: '작가', publishedAt: '2026-11-01T00:00:00Z', revisionNo: 1, hasCover: false,
  cards: [{ id: 'c-1', title: '리안', text: '', cardType: 'character', aliases: [], tags: [], imageId: null }],
  relationships: [], relationshipStatus: 'not-loaded', ...extra,
})

afterEach(() => cleanup())

const wrap = (path: string, child: ReactNode) => (
  <Provider store={createAppStore()}>
    <MemoryRouter initialEntries={[path]}><Routes><Route path="*" element={child} /></Routes></MemoryRouter>
  </Provider>
)

it('개요·설정집은 관계 API를 부르지 않고 그래프 탭을 열 때만 관계를 요청한다', async () => {
  const get = vi.fn(async () => world())
  const relationships = vi.fn(async () => ({ relationships: [], relationshipStatus: 'current' as const }))
  const useCase = { get, relationships } as unknown as PublicWorldUseCase
  const overview = renderHook(() => useWorldDetailViewModel('w-1', useCase), {
    wrapper: ({ children }) => wrap('/worlds/w-1', children),
  })
  await waitFor(() => expect(overview.result.current.detail).toBeTruthy())
  expect(relationships).not.toHaveBeenCalled()
  overview.unmount()
  const people = renderHook(() => useWorldDetailViewModel('w-1', useCase), {
    wrapper: ({ children }) => wrap('/worlds/w-1?tab=people', children),
  })
  await waitFor(() => expect(relationships).toHaveBeenCalledWith('w-1', undefined, expect.any(AbortSignal)))
  people.unmount()
})

it('카드 페이지는 상세와 그 카드 관계만 요청한다', async () => {
  const get = vi.fn(async () => world())
  const relationships = vi.fn(async () => ({ relationships: [{ id: 'r-1', sourceCardId: 'c-1', targetCardId: 'c-1', label: '자기' }], relationshipStatus: 'current' as const }))
  const useCase = { get, relationships } as unknown as PublicWorldUseCase
  const { result } = renderHook(() => useWorldCardViewModel('w-1', 'c-1', useCase), {
    wrapper: ({ children }) => wrap('/worlds/w-1/cards/c-1', children),
  })
  await waitFor(() => expect(result.current.world?.relationshipStatus).toBe('current'))
  expect(get).toHaveBeenCalledTimes(1)
  expect(relationships).toHaveBeenCalledWith('w-1', 'c-1', expect.any(AbortSignal))
})
