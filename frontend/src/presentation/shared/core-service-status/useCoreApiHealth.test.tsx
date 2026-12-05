// @vitest-environment jsdom

import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { CoreApiHealth } from '../../../domain/entities/serviceHealth'
import { useCoreApiHealth } from './useCoreApiHealth'

afterEach(cleanup)

it('keeps injected AI health fetching and cancellation independent from the default Core target', async () => {
  const fetchHealth = vi.fn((_signal?: AbortSignal) => Promise.resolve({ service: 'storyfork-ai-service', status: 'up' }))
  const { result, unmount } = renderHook(() => useCoreApiHealth(fetchHealth, 'ai-service'))
  await waitFor(() => expect(result.current.data?.service).toBe('storyfork-ai-service'))
  const signal = fetchHealth.mock.calls[0][0]!
  expect(signal.aborted).toBe(false)
  unmount()
  expect(signal.aborted).toBe(true)
})

describe('useCoreApiHealth', () => {
  it('aborts the first StrictMode request and only applies the latest response', async () => {
    const first = deferred<CoreApiHealth>()
    const second = deferred<CoreApiHealth>()
    const signals: AbortSignal[] = []
    const fetchCoreApiHealth = vi.fn((signal?: AbortSignal) => {
      signals.push(signal!)
      return signals.length === 1 ? first.promise : second.promise
    })
    const { result } = renderHook(() => useCoreApiHealth(fetchCoreApiHealth), {
      reactStrictMode: true,
    })

    await waitFor(() => expect(fetchCoreApiHealth).toHaveBeenCalledTimes(2))
    expect(signals[0].aborted).toBe(true)

    const latestHealth = { service: 'storyfork-core-service', status: 'up' }
    await act(async () => {
      second.resolve(latestHealth)
      await second.promise
    })
    await waitFor(() => expect(result.current.data).toEqual(latestHealth))

    await act(async () => {
      first.resolve({ service: 'stale-core-service', status: 'down' })
      await first.promise
    })
    expect(result.current.data).toEqual(latestHealth)
    expect(result.current.isError).toBe(false)
  })

  it('aborts the previous request on refetch and aborts the latest request on unmount', async () => {
    const first = deferred<CoreApiHealth>()
    const second = deferred<CoreApiHealth>()
    const signals: AbortSignal[] = []
    const fetchCoreApiHealth = vi.fn((signal?: AbortSignal) => {
      signals.push(signal!)
      return signals.length === 1 ? first.promise : second.promise
    })
    const { result, unmount } = renderHook(() => useCoreApiHealth(fetchCoreApiHealth))
    await waitFor(() => expect(fetchCoreApiHealth).toHaveBeenCalledOnce())

    let refetchPromise!: Promise<void>
    act(() => {
      refetchPromise = result.current.refetch()
    })
    await waitFor(() => expect(fetchCoreApiHealth).toHaveBeenCalledTimes(2))
    expect(signals[0].aborted).toBe(true)

    unmount()
    expect(signals[1].aborted).toBe(true)

    first.resolve({ service: 'stale-core-service', status: 'down' })
    second.resolve({ service: 'storyfork-core-service', status: 'up' })
    await Promise.all([first.promise, second.promise, refetchPromise])
  })

  it('shows a safe error state and recovers when retry succeeds', async () => {
    const fetchCoreApiHealth = vi.fn()
      .mockRejectedValueOnce(new Error('internal network detail'))
      .mockResolvedValueOnce({ service: 'storyfork-core-service', status: 'up' })
    const { result } = renderHook(() => useCoreApiHealth(fetchCoreApiHealth))
    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(result.current.data).toBeUndefined()

    await act(async () => {
      await result.current.refetch()
    })
    expect(result.current).toMatchObject({
      data: { service: 'storyfork-core-service', status: 'up' },
      isError: false,
      isLoading: false,
    })
  })
})

function deferred<Result>() {
  let resolve!: (result: Result) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<Result>((complete, fail) => {
    resolve = complete
    reject = fail
  })
  return { promise, reject, resolve }
}
