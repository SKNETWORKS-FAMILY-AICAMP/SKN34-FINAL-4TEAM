// @vitest-environment jsdom
import { act, cleanup, renderHook } from '@testing-library/react'
import { StrictMode, useRef, type RefObject } from 'react'
import { afterEach, expect, it, vi } from 'vitest'
import { putRelation } from '../../../../domain/entities/studioRelations'
import { newSetting } from '../../../../domain/entities/studioWorld'
import { nodesInView, useViewportRelations, VIEWPORT_FAILED, VIEWPORT_LOADING, VIEWPORT_TOO_MANY, VIEWPORT_TRUNCATED, viewportLinks, type GraphView, type PlacedNode, type ViewportQuery } from './useViewportRelations'

/** 조회 순간(디바운스 뒤)의 좌표를 읽게 노드 목록은 ref로 넘긴다. */
function mount(enabled: boolean, nodes: PlacedNode[], query: ViewportQuery, everyNode = false) {
  return renderHook(() => {
    const ref = useRef(nodes)
    ref.current = nodes
    return useViewportRelations(enabled, ref as RefObject<readonly PlacedNode[]>, query, everyNode)
  })
}

it('상위 N장 모드는 화면 밖·좌표 없는 노드까지 전부 한 번에 묻는다', async () => {
  vi.useFakeTimers()
  const query = vi.fn().mockResolvedValue({ relationships: [], truncated: false })
  const hook = mount(true, [at('in', 10, 10), at('out', 500, 500), { id: 'bare' }], query, true)
  act(() => hook.result.current.schedule(view()))
  await act(async () => { await vi.advanceTimersByTimeAsync(300) })
  expect(query).toHaveBeenCalledTimes(1)
  expect(query.mock.calls[0][0]).toEqual(['in', 'out', 'bare'])
})

afterEach(() => { cleanup(); vi.useRealTimers() })

const view = (over: Partial<GraphView> = {}): GraphView => ({ width: 100, height: 80, k: 1, x: 0, y: 0, ...over })
const at = (id: string, x: number, y: number) => ({ id, x, y })
const deferred = () => {
  let resolve: (value: { relationships: never[]; truncated: boolean }) => void = () => {}
  let reject: (err: unknown) => void = () => {}
  const promise = new Promise<{ relationships: never[]; truncated: boolean }>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

it('화면 안에 중심이 들어온 노드만 고른다', () => {
  const ids = nodesInView([at('in', 10, 10), at('edge', 100, 0), at('out', 101, 10), at('bare', NaN, 1)], view())
  expect(ids).toEqual(['in', 'edge'])
  expect(nodesInView([at('a', 1, 1)], view({ width: 0 }))).toEqual([])
})

it('이동·확대가 멈춘 뒤 300ms에 한 번만 묻고, 그 전에 다시 움직이면 이전 요청을 취소한다', async () => {
  vi.useFakeTimers()
  const first = deferred(), second = deferred()
  const query = vi.fn()
    .mockImplementationOnce((_ids: string[], signal: AbortSignal) => { signal.addEventListener('abort', () => first.reject(new DOMException('aborted', 'AbortError'))); return first.promise })
    .mockImplementationOnce(() => second.promise)
  const nodes = [at('a', 10, 10), at('b', 90, 70), at('c', 500, 10)]
  const { result } = mount(true, nodes, query)
  act(() => result.current.schedule(view()))
  await act(async () => { vi.advanceTimersByTime(299) })
  expect(query).not.toHaveBeenCalled()
  await act(async () => { vi.advanceTimersByTime(1) })
  expect(query).toHaveBeenCalledTimes(1)
  expect(query.mock.calls[0][0]).toEqual(['a', 'b'])
  expect(result.current.note).toBe(VIEWPORT_LOADING)
  act(() => result.current.schedule(view({ k: 2 })))
  expect(query.mock.calls[0][1].aborted).toBe(true)
  await act(async () => { first.reject(new DOMException('aborted', 'AbortError')) })
  expect(result.current.alert).toBe(false)
  expect(result.current.note).not.toBe(VIEWPORT_FAILED)
  await act(async () => { vi.advanceTimersByTime(300) })
  expect(query).toHaveBeenCalledTimes(2)
  await act(async () => { second.resolve({ relationships: [], truncated: false }) })
  expect(result.current.note).toBe('')
  expect(result.current.alert).toBe(false)
})

it('보이는 노드가 2000개를 넘으면 묻지 않고, 2000개면 묻는다', async () => {
  vi.useFakeTimers()
  const query = vi.fn().mockResolvedValue({ relationships: [], truncated: false })
  const many = (n: number) => Array.from({ length: n }, (_, i) => at(String(i), 1, 1))
  const over = mount(true, many(2001), query)
  act(() => over.result.current.schedule(view()))
  await act(async () => { vi.advanceTimersByTime(300) })
  expect(query).not.toHaveBeenCalled()
  expect(over.result.current.note).toBe(VIEWPORT_TOO_MANY)
  over.unmount()
  const fit = mount(true, many(2000), query)
  act(() => fit.result.current.schedule(view()))
  await act(async () => { vi.advanceTimersByTime(300) })
  expect(query).toHaveBeenCalledTimes(1)
  expect(query.mock.calls[0][0]).toHaveLength(2000)
})

it('잘리면 일부만 보인다고 알리고, 실패는 그 문구를, AbortError는 실패로 보이지 않는다', async () => {
  vi.useFakeTimers()
  const query = vi.fn()
  const { result } = mount(true, [at('a', 1, 1)], query)
  query.mockResolvedValueOnce({ relationships: [], truncated: true })
  act(() => result.current.schedule(view()))
  await act(async () => { vi.advanceTimersByTime(300) })
  expect(result.current.note).toBe(VIEWPORT_TRUNCATED)
  expect(result.current.alert).toBe(false)
  query.mockRejectedValueOnce(new Error('서버가 바쁩니다'))
  act(() => result.current.schedule(view()))
  await act(async () => { vi.advanceTimersByTime(300) })
  expect(result.current.note).toBe('서버가 바쁩니다')
  expect(result.current.alert).toBe(true)
  query.mockResolvedValueOnce({ relationships: [], truncated: false })
  act(() => result.current.schedule(view()))
  await act(async () => { vi.advanceTimersByTime(300) })
  expect(result.current.alert).toBe(false)
  query.mockRejectedValueOnce(new DOMException('aborted', 'AbortError'))
  act(() => result.current.schedule(view()))
  await act(async () => { vi.advanceTimersByTime(300) })
  expect(result.current.alert).toBe(false)
  expect(result.current.note).not.toBe('aborted')
})

it('언마운트 뒤에 도착한 응답은 반영하지 않고 요청을 취소한다', async () => {
  vi.useFakeTimers()
  const pending = deferred()
  const query = vi.fn((_ids: string[], signal: AbortSignal) => { signal.addEventListener('abort', () => pending.reject(new DOMException('aborted', 'AbortError'))); return pending.promise })
  const { result, unmount } = mount(true, [at('a', 1, 1)], query)
  act(() => result.current.schedule(view()))
  await act(async () => { vi.advanceTimersByTime(300) })
  unmount()
  expect(query.mock.calls[0][1].aborted).toBe(true)
  await act(async () => { pending.resolve({ relationships: [], truncated: true }) })
})

it('StrictMode에서 효과를 한 번 더 정리한 뒤에도 조회한다', async () => {
  vi.useFakeTimers()
  const query = vi.fn().mockResolvedValue({ relationships: [], truncated: false })
  const hook = renderHook(() => {
    const ref = useRef<readonly PlacedNode[]>([at('a', 1, 1)])
    return useViewportRelations(true, ref, query)
  }, { wrapper: ({ children }) => <StrictMode>{children}</StrictMode> })
  act(() => hook.result.current.schedule(view()))
  await act(async () => { await vi.advanceTimersByTimeAsync(300) })
  expect(query).toHaveBeenCalledTimes(1)
})

it('조회 함수가 바뀌면 이전 응답을 반영하지 않는다', async () => {
  vi.useFakeTimers()
  const slow = deferred()
  const first = vi.fn(() => slow.promise)
  const second = vi.fn().mockResolvedValue({ relationships: [], truncated: false })
  const hook = renderHook(({ query }: { query: ViewportQuery }) => {
    const ref = useRef<readonly PlacedNode[]>([at('a', 1, 1)])
    return useViewportRelations(true, ref, query)
  }, { initialProps: { query: first as ViewportQuery } })
  act(() => hook.result.current.schedule(view()))
  await act(async () => { await vi.advanceTimersByTimeAsync(300) })
  expect(hook.result.current.note).toBe(VIEWPORT_LOADING)
  hook.rerender({ query: second })
  await act(async () => { slow.resolve({ relationships: [], truncated: false }) })
  expect(hook.result.current.note).toBe(VIEWPORT_LOADING)
  expect(second).not.toHaveBeenCalled()
})

it('꺼져 있으면 묻지 않는다', async () => {
  vi.useFakeTimers()
  const query = vi.fn()
  const { result } = mount(false, [at('a', 1, 1)], query)
  act(() => result.current.schedule(view()))
  await act(async () => { vi.advanceTimersByTime(300) })
  expect(query).not.toHaveBeenCalled()
})

it('조회한 관계 행을 그래프 선으로 바꾼다', () => {
  const a = newSetting('people'), b = newSetting('people')
  a.item.title = '가람'; b.item.title = '나래'
  const relation = putRelation([a, b], { subjectId: a.item.id, targetId: b.item.id, predicate: 'friend_of', polarity: 'asserted' }).find((s) => s.item.kind === 'relation')!
  const links = viewportLinks([relation], (id) => (id === a.item.id ? '가람' : '나래'))
  expect(links).toHaveLength(1)
  expect(links[0]).toMatchObject({ source: a.item.id, target: b.item.id, symmetric: true })
})
