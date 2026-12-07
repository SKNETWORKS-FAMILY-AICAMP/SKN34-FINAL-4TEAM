// @vitest-environment jsdom
import '../../../../test/fixtureApp'

import { act, renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { Provider } from 'react-redux'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { appContainer } from '../../../../app/appContainer'
import { createAppStore } from '../../../../app/store'
import { useWorkViewModel } from './useWorkViewModel'

afterEach(() => { vi.restoreAllMocks() })

const wrap = () => {
  const store = createAppStore({ role: 'user' })
  return ({ children }: { children: ReactNode }) => <Provider store={store}><MemoryRouter>{children}</MemoryRouter></Provider>
}

describe('useWorkViewModel · 회차 목록', () => {
  it('좋아요 되돌리기는 저장된 상태의 반대를 요청하고 실패를 알린다', async () => {
    const reading = appContainer.resolve('readingUseCase')
    const toggle = vi.spyOn(reading, 'toggleLike').mockResolvedValueOnce(true).mockRejectedValueOnce(new Error('되돌리기 실패'))
    let action: (() => void | Promise<void>) | undefined
    const messages: unknown[] = []
    const listen = (event: Event) => { const detail = (event as CustomEvent).detail; messages.push(detail); if (typeof detail !== 'string') action = detail.action?.run }
    window.addEventListener('sf-toast', listen)
    try {
      const { result } = renderHook(() => useWorkViewModel('postman', reading), { wrapper: wrap() })
      await waitFor(() => expect(result.current.like).toBeTruthy())
      await act(async () => { await result.current.toggleLike() })
      expect(action).toBeDefined()
      await act(async () => { await action?.() })
      expect(toggle).toHaveBeenLastCalledWith(result.current.detail!.work.id, { canonical: result.current.detail!.work.canonical, liked: true })
      expect(messages.at(-1)).toBe('되돌리기 실패')
    } finally { window.removeEventListener('sf-toast', listen) }
  })
  it('관심 소설을 담은 뒤 되돌리기는 반대 상태를 저장한다', async () => {
    const interest = appContainer.resolve('workInterestUseCase')
    vi.spyOn(interest, 'isInterested').mockResolvedValue(false)
    const set = vi.spyOn(interest, 'setInterested').mockResolvedValue(undefined)
    let action: (() => void) | undefined
    const listen = (event: Event) => { action = (event as CustomEvent<{ action?: { run: () => void } }>).detail.action?.run }
    window.addEventListener('sf-toast', listen)
    try {
      const { result } = renderHook(() => useWorkViewModel('postman', undefined, interest), { wrapper: wrap() })
      await waitFor(() => expect(result.current.interested).toBe(false))
      await act(async () => { await result.current.toggleInterest() })
      expect(set).toHaveBeenCalledWith(result.current.detail!.work.id, true)
      expect(action).toBeDefined()
      await act(async () => { await action?.() })
      expect(set).toHaveBeenLastCalledWith(result.current.detail!.work.id, false)
    } finally { window.removeEventListener('sf-toast', listen) }
  })
  it('회차마다 공백을 뺀 글자 수를 주고 검색은 회차 번호·제목·본문에서 찾는다', async () => {
    const { result } = renderHook(() => useWorkViewModel('postman'), { wrapper: wrap() })
    await waitFor(() => expect(result.current.detail).toBeTruthy())
    const [first] = result.current.episodes
    expect(first.n).toBe(1)
    expect(first.chars).toBe(first.e.p.join('').replace(/\s/g, '').length)
    act(() => result.current.setQuery('송신탑'))
    expect(result.current.episodes.filter((x) => x.match).map((x) => x.n)).toEqual([1])
    act(() => result.current.setQuery('2화'))
    expect(result.current.episodes.filter((x) => x.match).map((x) => x.n)).toEqual([2])
    act(() => result.current.setQuery('없는 말'))
    expect(result.current.noMatch).toBe(true)
  })

  it('검색 본문 조회가 undefined면 검색 영역이 실패 상태(다시 시도 가능)', async () => {
    const id = '11111111-2222-4333-8444-555555555555'
    const reading = appContainer.resolve('readingUseCase')
    const body = await reading.workBody('postman', 'user')
    expect(body).toBeTruthy()
    const summaryEp = { ...body!.work.eps[0], p: [''], characterCount: 4 }
    const fullWork = { ...body!.work, id, canonical: true as const, eps: [{ ...body!.work.eps[0], p: [''] }] }
    vi.spyOn(reading, 'workBody').mockResolvedValue({
      ...body!, work: { ...fullWork, eps: [summaryEp] }, visible: [[summaryEp, 0]], forks: null, topForks: null,
    })
    vi.spyOn(reading, 'publicWorkWithBodies').mockResolvedValue(undefined)
    vi.spyOn(reading, 'workLike').mockResolvedValue({ likes: 0, liked: false })
    vi.spyOn(reading, 'workReads').mockResolvedValue({ last: undefined, read: [] })
    vi.spyOn(reading, 'workForks').mockResolvedValue({ forkList: [] })
    vi.spyOn(reading, 'episodeViews').mockResolvedValue({})
    const { result } = renderHook(() => useWorkViewModel(id, reading), { wrapper: wrap() })
    await waitFor(() => expect(result.current.detail).toBeTruthy())
    await act(async () => { result.current.setQuery('검색어') })
    await waitFor(() => expect(result.current.searchFailed).toBe(true))
    expect(result.current.noMatch).toBe(false)
    expect(typeof result.current.retrySearch).toBe('function')
  })

  it('검색어를 처음 넣을 때만 본문 포함 공개 상세를 받고 본문 일치 회차가 나온다', async () => {
    const id = '11111111-2222-4333-8444-555555555555'
    const reading = appContainer.resolve('readingUseCase')
    const body = await reading.workBody('postman', 'user')
    expect(body).toBeTruthy()
    const summaryEp = { ...body!.work.eps[0], p: [''], characterCount: 4 }
    const fullWork = { ...body!.work, id, canonical: true as const, eps: [{ ...body!.work.eps[0], p: ['본문키워드가 있는 문장'] }] }
    vi.spyOn(reading, 'workBody').mockResolvedValue({
      ...body!, work: { ...fullWork, eps: [summaryEp] }, visible: [[summaryEp, 0]], forks: null, topForks: null,
    })
    const bodies = vi.spyOn(reading, 'publicWorkWithBodies').mockResolvedValue(fullWork)
    vi.spyOn(reading, 'workLike').mockResolvedValue({ likes: 0, liked: false })
    vi.spyOn(reading, 'workReads').mockResolvedValue({ last: undefined, read: [] })
    vi.spyOn(reading, 'workForks').mockResolvedValue({ forkList: [] })
    vi.spyOn(reading, 'episodeViews').mockResolvedValue({})
    const { result } = renderHook(() => useWorkViewModel(id, reading), { wrapper: wrap() })
    await waitFor(() => expect(result.current.detail).toBeTruthy())
    expect(bodies).not.toHaveBeenCalled()
    await act(async () => { result.current.setQuery('본문키워드') })
    await waitFor(() => expect(bodies).toHaveBeenCalledTimes(1))
    expect(bodies.mock.calls[0]?.[0]).toBe(id)
    expect(result.current.episodes.filter((x) => x.match).map((x) => x.n)).toEqual([1])
    act(() => result.current.setQuery('없는말'))
    expect(bodies).toHaveBeenCalledTimes(1)
    expect(result.current.noMatch).toBe(true)
  })

  it('전체 상세 응답 전에 검색어를 한 글자 더 입력해도 응답이 오면 본문 일치 결과가 나오고 요청은 1회(또는 취소 후 1회 완료)', async () => {
    const id = '11111111-2222-4333-8444-555555555555'
    const reading = appContainer.resolve('readingUseCase')
    const body = await reading.workBody('postman', 'user')
    expect(body).toBeTruthy()
    const summaryEp = { ...body!.work.eps[0], p: [''], characterCount: 4 }
    const fullWork = { ...body!.work, id, canonical: true as const, eps: [{ ...body!.work.eps[0], p: ['본문키워드가 있는 문장'] }] }
    vi.spyOn(reading, 'workBody').mockResolvedValue({
      ...body!, work: { ...fullWork, eps: [summaryEp] }, visible: [[summaryEp, 0]], forks: null, topForks: null,
    })
    let resolveBodies!: (work: typeof fullWork) => void
    const pending = new Promise<typeof fullWork>((resolve) => { resolveBodies = resolve })
    const bodies = vi.spyOn(reading, 'publicWorkWithBodies').mockImplementation(() => pending)
    vi.spyOn(reading, 'workLike').mockResolvedValue({ likes: 0, liked: false })
    vi.spyOn(reading, 'workReads').mockResolvedValue({ last: undefined, read: [] })
    vi.spyOn(reading, 'workForks').mockResolvedValue({ forkList: [] })
    vi.spyOn(reading, 'episodeViews').mockResolvedValue({})
    const { result } = renderHook(() => useWorkViewModel(id, reading), { wrapper: wrap() })
    await waitFor(() => expect(result.current.detail).toBeTruthy())
    await act(async () => { result.current.setQuery('본') })
    await waitFor(() => expect(result.current.searchPending).toBe(true))
    expect(bodies).toHaveBeenCalledTimes(1)
    await act(async () => { result.current.setQuery('본문키워드') })
    await act(async () => { resolveBodies(fullWork) })
    await waitFor(() => expect(result.current.searchPending).toBe(false))
    expect(result.current.searchFailed).toBe(false)
    expect(result.current.episodes.filter((x) => x.match).map((x) => x.n)).toEqual([1])
    expect(bodies).toHaveBeenCalledTimes(1)
  })

  it('검색어를 바꾸거나 다시 그려도 회차 본문을 다시 이어 붙이지 않는다', async () => {
    const { result, rerender } = renderHook(() => useWorkViewModel('postman'), { wrapper: wrap() })
    await waitFor(() => expect(result.current.detail).toBeTruthy())
    const bodies = new Set(result.current.episodes.map((x) => x.e.p))
    // 전 회차 본문을 이어 붙이는 일(글자 수·검색 대상 글)은 작품을 읽었을 때 한 번만 한다.
    const join = vi.spyOn(Array.prototype, 'join')
    act(() => result.current.setQuery('편지'))
    rerender()
    act(() => result.current.setSort('new'))
    expect(join.mock.contexts.filter((body) => bodies.has(body as string[]))).toEqual([])
    expect(result.current.episodes.map((x) => x.n)).toEqual([...result.current.episodes.map((x) => x.n)].sort((a, b) => b - a))
  })

  it('슬러그 주소의 읽은 회차는 본문을 받은 뒤 그 작품 id로 조회한다', async () => {
    const useCase = appContainer.resolve('readingUseCase')
    const body = useCase.workBody.bind(useCase)
    vi.spyOn(useCase, 'workBody').mockImplementation(async (id, role) => {
      const found = await body(id === 'old-slug' ? 'guunmong' : id, role)
      return found && { ...found, work: { ...found.work, id: 'real-id' } }
    })
    const reads = vi.spyOn(useCase, 'workReads')
    renderHook(() => useWorkViewModel('old-slug', useCase), { wrapper: wrap() })
    await waitFor(() => expect(reads).toHaveBeenCalledWith('real-id', 'user'))
    expect(reads).not.toHaveBeenCalledWith('old-slug', 'user')
  })
})
