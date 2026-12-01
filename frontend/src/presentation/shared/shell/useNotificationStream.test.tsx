// @vitest-environment jsdom

import { act, cleanup, render } from '@testing-library/react'
import { Provider } from 'react-redux'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { createAppStore } from '../../../app/store'
import type { NotificationStreamOptions, OpenNotificationStream } from '../../../domain/entities/notificationStream'
import { sessionActions } from '../session/sessionSlice'
import { openSharedNotificationStream, useNotificationStream } from './useNotificationStream'

const opened: { options: NotificationStreamOptions; close: ReturnType<typeof vi.fn> }[] = []
const openStream: OpenNotificationStream = (options) => {
  const close = vi.fn()
  opened.push({ options, close })
  return close
}

function Probe() { useNotificationStream(openStream); return null }
const setup = () => {
  const store = createAppStore()
  render(<Provider store={store}><Probe /></Provider>)
  return store
}
const user = (email: string) => ({ id: email, email, nickname: 'U', operator: false })

let visibility: DocumentVisibilityState = 'visible'
Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => visibility })
const setVisibility = (next: DocumentVisibilityState) => act(() => { visibility = next; document.dispatchEvent(new Event('visibilitychange')) })
const live = () => opened.filter((o) => o.close.mock.calls.length === 0)

afterEach(() => { cleanup(); opened.length = 0; visibility = 'visible' })

it('로그인하지 않았으면 연결하지 않는다', () => {
  setup()
  expect(opened).toHaveLength(0)
})

it('로그인하면 연결하고, 신호를 받으면 noticeVersion과 연결 상태를 갱신한다', () => {
  const store = setup()
  act(() => { store.dispatch(sessionActions.login(user('a@example.invalid'))) })
  expect(opened).toHaveLength(1)
  const before = store.getState().session.noticeVersion
  act(() => { opened[0].options.onState('live'); opened[0].options.onSignal() })
  expect(store.getState().session.noticeStream).toBe('live')
  expect(store.getState().session.noticeVersion).toBe(before + 1)
})

it('로그아웃하면 연결을 닫고 상태를 비우며 이전 사용자의 배지를 다시 조회하게 한다', () => {
  const store = setup()
  act(() => { store.dispatch(sessionActions.login(user('a@example.invalid'))) })
  const before = store.getState().session.noticeVersion
  act(() => { store.dispatch(sessionActions.logout()) })
  expect(opened[0].close).toHaveBeenCalledTimes(1)
  expect(store.getState().session.noticeStream).toBe('off')
  expect(store.getState().session.noticeVersion).toBeGreaterThan(before)
  expect(opened).toHaveLength(1)
})

it('계정을 바꾸면 이전 연결을 닫고 새 연결을 연다', () => {
  const store = setup()
  act(() => { store.dispatch(sessionActions.login(user('a@example.invalid'))) })
  act(() => { store.dispatch(sessionActions.login(user('b@example.invalid'))) })
  expect(opened).toHaveLength(2)
  expect(opened[0].close).toHaveBeenCalledTimes(1)
  expect(opened[1].close).not.toHaveBeenCalled()
})

// #738 숨긴 탭은 알림 연결을 놓는다
it('탭을 숨기면 연결을 닫고, 숨긴 것만으로는 배지를 다시 조회하지 않는다', () => {
  const store = setup()
  act(() => { store.dispatch(sessionActions.login(user('a@example.invalid'))) })
  const before = store.getState().session.noticeVersion
  setVisibility('hidden')
  expect(opened[0].close).toHaveBeenCalledTimes(1)
  expect(store.getState().session.noticeStream).toBe('off')
  expect(store.getState().session.noticeVersion).toBe(before)
})

it('숨긴 탭이 다시 보이면 새로 연결한다(서버 ready 신호로 그 사이 알림을 다시 조회한다)', () => {
  const store = setup()
  act(() => { store.dispatch(sessionActions.login(user('a@example.invalid'))) })
  setVisibility('hidden')
  setVisibility('visible')
  expect(opened).toHaveLength(2)
  expect(live()).toHaveLength(1)
  const before = store.getState().session.noticeVersion
  act(() => { opened[1].options.onState('live'); opened[1].options.onSignal() })
  expect(store.getState().session.noticeVersion).toBe(before + 1)
})

it('숨겼다가 다시 보이면 새 연결이 신호를 보내기 전에도 배지를 한 번 다시 조회한다', () => {
  const store = setup()
  act(() => { store.dispatch(sessionActions.login(user('a@example.invalid'))) })
  setVisibility('hidden')
  const before = store.getState().session.noticeVersion
  setVisibility('visible')
  expect(store.getState().session.noticeVersion).toBe(before + 1)
})

it('숨긴 상태로 로그인하면 보일 때까지 연결하지 않는다', () => {
  setVisibility('hidden')
  const store = setup()
  act(() => { store.dispatch(sessionActions.login(user('a@example.invalid'))) })
  expect(opened).toHaveLength(0)
  setVisibility('visible')
  expect(opened).toHaveLength(1)
})

it('숨김·보임을 여러 번 오가도 열린 연결은 하나를 넘지 않는다', () => {
  const store = setup()
  act(() => { store.dispatch(sessionActions.login(user('a@example.invalid'))) })
  for (let i = 0; i < 5; i++) { setVisibility('hidden'); setVisibility('visible') }
  expect(live()).toHaveLength(1)
  setVisibility('hidden')
  expect(live()).toHaveLength(0)
})

it('숨긴 동안 로그아웃하면 이전 사용자의 배지를 다시 조회하게 하고, 다시 보여도 연결하지 않는다', () => {
  const store = setup()
  act(() => { store.dispatch(sessionActions.login(user('a@example.invalid'))) })
  setVisibility('hidden')
  const before = store.getState().session.noticeVersion
  act(() => { store.dispatch(sessionActions.logout()) })
  expect(store.getState().session.noticeVersion).toBeGreaterThan(before)
  const afterLogout = store.getState().session.noticeVersion
  setVisibility('visible')
  expect(opened).toHaveLength(1)
  expect(store.getState().session.noticeVersion).toBe(afterLogout)
})

// ── #964 대표 탭 공유 ─────────────────────────────────────────────────────────────────────────────
// 위 테스트는 jsdom에 navigator.locks가 없는 환경, 곧 기능 미지원 시 탭마다 연결하는 기존 경로를 검증한다.
// 아래는 Web Locks·BroadcastChannel 대역을 넣어 같은 계정의 보이는 탭 중 대표 탭 하나만 연결하는 경로를 검증한다.

/** 이름마다 한 곳만 쥐고 나머지는 순서대로 기다리며, 기다리는 요청은 signal로 취소하는 Web Locks 대역입니다(콜백은 실제처럼 비동기로 부릅니다). */
class FakeLocks {
  readonly held = new Set<string>()
  readonly requested: string[] = []
  private readonly waiting = new Map<string, (() => void)[]>()

  get pending() { return [...this.waiting.values()].reduce((count, queue) => count + queue.length, 0) }

  request(name: string, options: { signal?: AbortSignal }, callback: (lock: object) => unknown) {
    this.requested.push(name)
    return new Promise<unknown>((resolve, reject) => {
      const grant = () => {
        this.held.add(name)
        void Promise.resolve().then(() => callback({})).then(resolve, reject).finally(() => {
          this.held.delete(name)
          this.waiting.get(name)?.shift()?.()
        })
      }
      if (!this.held.has(name)) { grant(); return }
      const queue = this.waiting.get(name) ?? []
      this.waiting.set(name, queue)
      queue.push(grant)
      options.signal?.addEventListener('abort', () => {
        const at = queue.indexOf(grant)
        if (at < 0) return
        queue.splice(at, 1)
        reject(new DOMException('aborted', 'AbortError'))
      }, { once: true })
    })
  }
}

/** 같은 이름의 다른 인스턴스(= 다른 탭)에만 복사본을 비동기로 전하는 BroadcastChannel 대역입니다. */
class FakeChannel {
  static readonly open = new Set<FakeChannel>()
  onmessage: ((event: { data: unknown }) => void) | null = null
  readonly name: string

  constructor(name: string) {
    this.name = name
    FakeChannel.open.add(this)
  }

  postMessage(data: unknown) {
    const copy = structuredClone(data)
    for (const peer of FakeChannel.open) {
      if (peer !== this && peer.name === this.name) queueMicrotask(() => { if (FakeChannel.open.has(peer)) peer.onmessage?.({ data: copy }) })
    }
  }

  close() { FakeChannel.open.delete(this) }
}

describe('대표 탭 공유(#964)', () => {
  let locks: FakeLocks
  const settle = () => new Promise<void>((resolve) => setTimeout(resolve, 0))
  beforeEach(() => {
    locks = new FakeLocks()
    Object.defineProperty(navigator, 'locks', { configurable: true, value: locks })
    vi.stubGlobal('BroadcastChannel', FakeChannel)
  })
  afterEach(() => {
    delete (navigator as { locks?: unknown }).locks
    vi.unstubAllGlobals()
    FakeChannel.open.clear()
  })

  /** 한 탭이 알림 스트림에 합류한 모습: 이 탭이 직접 연 연결 횟수와 이 탭 화면이 받은 신호·상태를 센다. */
  const joinTab = (account: string) => {
    const stream = { opened: 0, closed: 0, options: undefined as NotificationStreamOptions | undefined }
    const options = { onSignal: vi.fn(), onState: vi.fn() }
    const leave = openSharedNotificationStream(account, (o) => { stream.opened += 1; stream.options = o; return () => { stream.closed += 1 } }, options)
    return { stream, options, leave }
  }
  const mountTab = () => {
    const store = createAppStore()
    const view = render(<Provider store={store}><Probe /></Provider>)
    return { store, unmount: view.unmount }
  }
  const loginTab = (tab: ReturnType<typeof mountTab>, email: string) => act(async () => { tab.store.dispatch(sessionActions.login(user(email))); await settle() })
  const showAs = (next: DocumentVisibilityState) => act(async () => { visibility = next; document.dispatchEvent(new Event('visibilitychange')); await settle() })
  const version = (tab: ReturnType<typeof mountTab>) => tab.store.getState().session.noticeVersion

  it('같은 계정의 탭이 여럿이어도 대표 탭 하나만 연결을 연다', async () => {
    const tabs = [joinTab('a@example.invalid'), joinTab('a@example.invalid'), joinTab('a@example.invalid')]
    await settle()
    expect(tabs.map((t) => t.stream.opened)).toEqual([1, 0, 0])
    tabs.forEach((t) => t.leave())
  })

  it('대표 탭이 받은 신호와 연결 상태는 다른 탭에도 한 번씩 전해진다', async () => {
    const tabs = [joinTab('a@example.invalid'), joinTab('a@example.invalid'), joinTab('a@example.invalid')]
    await settle()
    tabs[0].stream.options!.onState('live')
    tabs[0].stream.options!.onSignal()
    await settle()
    for (const t of tabs) {
      expect(t.options.onState.mock.calls).toEqual([['live']])
      expect(t.options.onSignal).toHaveBeenCalledTimes(1)
    }
    tabs.forEach((t) => t.leave())
  })

  it('대표 탭이 떠나면(닫힘·숨김) 기다리던 다음 탭이 이어받고 떠난 탭에는 더 알리지 않는다', async () => {
    const [leader, next, last] = [joinTab('a@example.invalid'), joinTab('a@example.invalid'), joinTab('a@example.invalid')]
    await settle()
    leader.leave()
    await settle()
    expect(leader.stream.closed).toBe(1)
    expect([next.stream.opened, last.stream.opened]).toEqual([1, 0])
    next.stream.options!.onSignal()
    await settle()
    expect([last.options.onSignal.mock.calls.length, leader.options.onSignal.mock.calls.length]).toEqual([1, 0])
    next.leave()
    last.leave()
    await settle()
    expect(locks.held.size).toBe(0)
    expect(FakeChannel.open.size).toBe(0)
  })

  it('계정마다 대표 탭이 따로 있고 다른 계정의 신호는 섞이지 않는다', async () => {
    const [a, b] = [joinTab('a@example.invalid'), joinTab('b@example.invalid')]
    await settle()
    expect([a.stream.opened, b.stream.opened]).toEqual([1, 1])
    expect(new Set(locks.requested).size).toBe(2)
    a.stream.options!.onState('live')
    a.stream.options!.onSignal()
    await settle()
    expect([b.options.onSignal.mock.calls.length, b.options.onState.mock.calls.length]).toEqual([0, 0])
    a.leave()
    b.leave()
  })

  it('나중에 합류한 탭은 대표 탭의 현재 연결 상태를 바로 받는다', async () => {
    const leader = joinTab('a@example.invalid')
    await settle()
    leader.stream.options!.onState('offline')
    const late = joinTab('a@example.invalid')
    await settle()
    expect(late.options.onState.mock.calls).toEqual([['offline']])
    leader.leave()
    late.leave()
  })

  it('lock을 얻기 전에 떠난 탭은 대표 탭이 떠나도 이어받지 않는다', async () => {
    const leader = joinTab('a@example.invalid')
    const gone = joinTab('a@example.invalid')
    await settle()
    gone.leave()
    await settle()
    expect(locks.pending).toBe(0)
    leader.leave()
    await settle()
    expect(gone.stream.opened).toBe(0)
    expect(locks.held.size).toBe(0)
  })

  it('lock을 받는 순간 곧바로 떠난 탭(StrictMode 재실행 등)은 연결을 열지 않고 lock을 바로 놓는다', async () => {
    const tab = joinTab('a@example.invalid')
    tab.leave()
    await settle()
    expect(tab.stream.opened).toBe(0)
    expect(locks.held.size).toBe(0)
  })

  it('대표 탭은 자기 연결이 기준이라 다른 탭이 보낸 신호와 상태는 반영하지 않는다', async () => {
    const [leader, follower] = [joinTab('a@example.invalid'), joinTab('a@example.invalid')]
    await settle()
    const [{ name }] = [...FakeChannel.open]
    const stray = new FakeChannel(name)
    stray.postMessage({ type: 'state', state: 'offline' })
    stray.postMessage({ type: 'signal' })
    await settle()
    expect([leader.options.onState.mock.calls.length, leader.options.onSignal.mock.calls.length]).toEqual([0, 0])
    expect(follower.options.onState.mock.calls).toEqual([['offline']])
    expect(follower.options.onSignal).toHaveBeenCalledTimes(1)
    stray.close()
    leader.leave()
    follower.leave()
  })

  it('Web Locks를 지원하지 않는 브라우저는 탭마다 연결한다', () => {
    delete (navigator as { locks?: unknown }).locks
    const tabs = [joinTab('a@example.invalid'), joinTab('a@example.invalid')]
    expect(tabs.map((t) => t.stream.opened)).toEqual([1, 1])
    tabs.forEach((t) => t.leave())
    expect(tabs.map((t) => t.stream.closed)).toEqual([1, 1])
  })

  it('BroadcastChannel을 지원하지 않는 브라우저는 탭마다 연결한다', () => {
    vi.stubGlobal('BroadcastChannel', undefined)
    const tabs = [joinTab('a@example.invalid'), joinTab('a@example.invalid')]
    expect(tabs.map((t) => t.stream.opened)).toEqual([1, 1])
    expect(locks.requested).toEqual([])
    tabs.forEach((t) => t.leave())
    expect(tabs.map((t) => t.stream.closed)).toEqual([1, 1])
  })

  it('보이는 두 탭이 로그인해도 연결은 대표 탭 하나뿐이고 신호는 두 탭의 배지를 모두 다시 조회하게 한다', async () => {
    const [a, b] = [mountTab(), mountTab()]
    await loginTab(a, 'a@example.invalid')
    await loginTab(b, 'a@example.invalid')
    expect(opened).toHaveLength(1)
    const before = [version(a), version(b)]
    await act(async () => { opened[0].options.onState('live'); opened[0].options.onSignal(); await settle() })
    expect([a, b].map((t) => t.store.getState().session.noticeStream)).toEqual(['live', 'live'])
    expect([version(a), version(b)]).toEqual([before[0] + 1, before[1] + 1])
  })

  it('대표 탭이 닫히면 남은 탭이 이어받아 연결한다', async () => {
    const [a, b] = [mountTab(), mountTab()]
    await loginTab(a, 'a@example.invalid')
    await loginTab(b, 'a@example.invalid')
    expect(opened).toHaveLength(1)
    await act(async () => { a.unmount(); await settle() })
    expect(opened).toHaveLength(2)
    expect(opened[0].close).toHaveBeenCalledTimes(1)
    expect(live()).toHaveLength(1)
    const before = version(b)
    act(() => { opened[1].options.onSignal() })
    expect(version(b)).toBe(before + 1)
  })

  it('다른 계정의 탭과 섞이지 않고, 계정을 바꾸면 이전 계정 연결을 놓고 새 계정의 대표 탭에 합류한다', async () => {
    const [a, b] = [mountTab(), mountTab()]
    await loginTab(a, 'a@example.invalid')
    await loginTab(b, 'b@example.invalid')
    expect(opened).toHaveLength(2)
    const before = version(b)
    await act(async () => { opened[0].options.onSignal(); await settle() })
    expect(version(b)).toBe(before)
    await loginTab(a, 'b@example.invalid')
    expect(opened).toHaveLength(2)
    expect(opened[0].close).toHaveBeenCalledTimes(1)
    expect(opened[1].close).not.toHaveBeenCalled()
    expect([...locks.held]).toHaveLength(1)
    expect([...locks.held][0]).toContain('b@example.invalid')
    await act(async () => { opened[1].options.onSignal(); await settle() })
    expect(version(a)).toBeGreaterThan(before)
  })

  it('숨긴 탭은 대표 후보가 아니고, 대표 탭이 숨겨지면 lock을 놓으며, 다시 보이면 배지를 한 번 다시 조회한다', async () => {
    visibility = 'hidden'
    const tab = mountTab()
    await loginTab(tab, 'a@example.invalid')
    expect(locks.requested).toEqual([])
    expect(opened).toHaveLength(0)
    await showAs('visible')
    expect(opened).toHaveLength(1)
    expect(locks.held.size).toBe(1)
    const before = version(tab)
    await showAs('hidden')
    expect(opened[0].close).toHaveBeenCalledTimes(1)
    expect(locks.held.size).toBe(0)
    expect(tab.store.getState().session.noticeStream).toBe('off')
    expect(version(tab)).toBe(before)
    await showAs('visible')
    expect(version(tab)).toBe(before + 1)
    expect(opened).toHaveLength(2)
  })

  it('로그아웃하면 대표 탭은 연결을 닫고 lock을 놓으며 이전 사용자의 배지를 다시 조회하게 한다', async () => {
    const tab = mountTab()
    await loginTab(tab, 'a@example.invalid')
    expect(locks.held.size).toBe(1)
    const before = version(tab)
    await act(async () => { tab.store.dispatch(sessionActions.logout()); await settle() })
    expect(opened[0].close).toHaveBeenCalledTimes(1)
    expect(locks.held.size).toBe(0)
    expect(FakeChannel.open.size).toBe(0)
    expect(tab.store.getState().session.noticeStream).toBe('off')
    expect(version(tab)).toBeGreaterThan(before)
  })
})
