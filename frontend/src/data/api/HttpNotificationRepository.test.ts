import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import '../../test/testLocks'
import { login } from './auth'
import { HttpNotificationRepository } from './HttpNotificationRepository'

const item = { id: '3f0c1b52-8f7e-4a53-9a45-0d3a9c7a1e11', kind: 'creation', summary: '작가가 새 회차를 공개했어요', targetType: 'work', targetId: 'starlight', createdAt: '2026-11-05T03:00:00Z', read: false }
type Call = [string, { method?: string; body?: string; headers: Record<string, string> }]
const callsOf = (f: { mock: { calls: unknown[] } }) => f.mock.calls as Call[]
const prefsBody = { items: [{ kind: 'reading', enabled: false, mutable: true }, { kind: 'creation', enabled: true, mutable: true }, { kind: 'ai-tool', enabled: false, mutable: true }, { kind: 'result', enabled: true, mutable: false }] }
const installationId = '7da43875-6da5-4f2a-9f11-a7bb40adcd07'
const signal = new AbortController().signal
/** CSRF·세션 목록은 전역 fetch로 읽으므로 login 뒤에 세션 목록을 답하는 대역으로 바꾼다. order에는 읽은 경로를 순서대로 남긴다. */
const stubSessions = (sessions: { id: string; current: boolean }[], order: string[] = []) => vi.stubGlobal('fetch', vi.fn(async (path: string) => {
  order.push(path)
  return path.endsWith('/csrf')
    ? Response.json({ csrfToken: 'n-csrf' })
    : Response.json({ sessions: sessions.map((s) => ({ ...s, deviceLabel: '', createdAt: '2026-11-26T04:00:00Z' })) })
}))

beforeEach(async () => {
  vi.stubGlobal('fetch', vi.fn(async (path: string) => path.endsWith('/csrf') ? Response.json({ csrfToken: 'n-csrf' }) : Response.json({ accessToken: 'n-bearer', user: { id: 'u1', email: 'u1@example.invalid', nickname: 'U', operator: false } })))
  await login('u1@example.invalid', 'test-password')
})
afterEach(() => vi.unstubAllGlobals())

describe('HttpNotificationRepository', () => {
  it('목록은 Bearer로 조회하고 cursor를 그대로 전달한다', async () => {
    const fetcher = vi.fn(async () => Response.json({ items: [item], nextCursor: 'c2' }))
    const page = await new HttpNotificationRepository(fetcher).list('c1')
    expect(page).toEqual({ items: [item], nextCursor: 'c2' })
    const [url, init] = callsOf(fetcher)[0]
    expect(url).toBe('/api/v1/me/notifications?limit=20&cursor=c1')
    expect(init.headers.Authorization).toBe('Bearer n-bearer')
  })

  it('묶음 목록은 limit 50으로 조회하고, 묶음 속 알림은 종류·대상을 쿼리로 보낸다(#941)', async () => {
    const group = { kind: 'ai-tool' as const, targetType: 'work', targetId: 'a b', count: 3, unreadCount: 2, latestAt: '2026-11-26T01:47:00Z', latestSummary: 'AI가 MCP로 「별의 숲」 3화 원고를 수정했어요' }
    const groups = vi.fn(async () => Response.json({ items: [group] }))
    expect(await new HttpNotificationRepository(groups).groups(signal)).toEqual([group])
    expect(callsOf(groups)[0][0]).toBe('/api/v1/me/notifications/groups?limit=50')

    const items = vi.fn(async () => Response.json({ items: [{ ...item, kind: 'ai-tool' }], nextCursor: null }))
    const rows = await new HttpNotificationRepository(items).groupItems(group, signal)
    expect(rows).toEqual([{ ...item, kind: 'ai-tool' }])
    expect(callsOf(items)[0][0]).toBe('/api/v1/me/notifications/groups/items?kind=ai-tool&targetType=work&targetId=a+b&limit=20')
  })

  it('형식이 다른 묶음 응답은 거부한다', async () => {
    const bad = vi.fn(async () => Response.json({ items: [{ kind: 'unknown', targetType: 'work', targetId: 'a', count: 1, unreadCount: 0, latestAt: '2026-11-26T01:47:00Z', latestSummary: 'x' }] }))
    await expect(new HttpNotificationRepository(bad).groups()).rejects.toThrow()
  })

  it('AI·외부 도구 변경 분류(ai-tool)와 세계관 대상 알림을 읽는다', async () => {
    const aiTool = { ...item, kind: 'ai-tool', summary: 'AI가 MCP로 세계관을 수정했어요', targetType: 'world', targetId: '8c1d0e8a-2b8f-4d63-9f5c-6f4c5d9d2a10' }
    const fetcher = vi.fn(async () => Response.json({ items: [aiTool], nextCursor: null }))
    expect(await new HttpNotificationRepository(fetcher).list()).toEqual({ items: [aiTool], nextCursor: null })
  })

  it('운영 경고 알림(대상 alert)도 거절하지 않고 그대로 읽는다', async () => {
    const alert = { ...item, kind: 'result', summary: '운영 경고가 생겼어요', targetType: 'alert', targetId: '3f2c9a10-0000-4000-8000-000000000001' }
    const page = await new HttpNotificationRepository(vi.fn(async () => Response.json({ items: [alert], nextCursor: null }))).list()
    expect(page.items).toEqual([alert])
  })

  it('알 수 없는 분류나 형식이 다른 응답은 거부한다', async () => {
    const fetcher = vi.fn().mockResolvedValue(Response.json({ items: [{ ...item, kind: 'unknown' }], nextCursor: null }))
    await expect(new HttpNotificationRepository(fetcher).list()).rejects.toThrow()
  })

  it('읽음·삭제는 CSRF를 보내고, 이미 없는 알림(404)은 성공으로 본다', async () => {
    const fetcher = vi.fn(async () => new Response(null, { status: 404 }))
    const repo = new HttpNotificationRepository(fetcher)
    await repo.markRead(item.id)
    await repo.remove(item.id)
    const [[readUrl, readInit], [delUrl, delInit]] = callsOf(fetcher)
    expect(readUrl).toBe(`/api/v1/me/notifications/${item.id}/read`)
    expect(readInit).toMatchObject({ method: 'PATCH' })
    expect(readInit.headers['X-CSRF-TOKEN']).toBe('n-csrf')
    expect(delUrl).toBe(`/api/v1/me/notifications/${item.id}`)
    expect(delInit).toMatchObject({ method: 'DELETE' })
  })

  it('읽음·삭제의 서버 오류(500)는 실패로 알린다', async () => {
    const repo = new HttpNotificationRepository(vi.fn().mockResolvedValue(new Response(null, { status: 500 })))
    await expect(repo.markRead(item.id)).rejects.toThrow()
    await expect(repo.remove(item.id)).rejects.toThrow()
  })

  it('모두 읽음은 upTo를 JSON으로 보낸다', async () => {
    const fetcher = vi.fn(async () => new Response(null, { status: 204 }))
    await new HttpNotificationRepository(fetcher).markAllRead('2026-11-05T03:00:00Z')
    expect(callsOf(fetcher)[0][1]).toMatchObject({ method: 'POST', body: JSON.stringify({ upTo: '2026-11-05T03:00:00Z' }) })
  })

  it('수신 설정은 읽기·창작·AI 도구 변경 분류로 저장하고 응답으로 다시 맞춘다', async () => {
    const fetcher = vi.fn(async () => Response.json(prefsBody))
    const repo = new HttpNotificationRepository(fetcher)
    expect(await repo.getPrefs()).toEqual({ read: false, creator: true, aiTool: false })
    expect(await repo.savePrefs({ read: false, creator: true, aiTool: false })).toEqual({ read: false, creator: true, aiTool: false })
    expect(callsOf(fetcher)[1][1]).toMatchObject({ method: 'PUT', body: JSON.stringify({ items: [{ kind: 'reading', enabled: false }, { kind: 'creation', enabled: true }, { kind: 'ai-tool', enabled: false }] }) })
  })

  it('미읽음 수를 읽는다', async () => {
    expect(await new HttpNotificationRepository(vi.fn().mockResolvedValue(Response.json({ count: 3 }))).unreadCount()).toBe(3)
  })

  it('알림 한 건은 id로 읽고, 형식이 다르거나 서버 오류면 거부한다', async () => {
    const fetcher = vi.fn(async () => Response.json(item))
    expect(await new HttpNotificationRepository(fetcher).get(item.id)).toEqual(item)
    const [url, init] = callsOf(fetcher)[0]
    expect(url).toBe('/api/v1/me/notifications/' + item.id)
    expect(init.headers.Authorization).toBe('Bearer n-bearer')
    await expect(new HttpNotificationRepository(vi.fn(async () => Response.json({ ...item, kind: 'unknown' }))).get(item.id)).rejects.toThrow()
    await expect(new HttpNotificationRepository(vi.fn(async () => new Response(null, { status: 404 }))).get(item.id)).rejects.toThrow()
  })

  it('앱 기기 토큰은 현재 웹 세션으로 등록한다', async () => {
    stubSessions([{ id: 'another', current: false }, { id: 'current', current: true }])
    const fetcher = vi.fn(async () => new Response(null, { status: 204 }))
    await new HttpNotificationRepository(fetcher).syncPushDevice({ installationId, token: 'rotated-token' }, signal)
    const [url, init] = callsOf(fetcher)[0]
    expect(url).toBe('/api/v1/me/push-devices')
    expect(init.method).toBe('POST')
    expect(init.headers['X-CSRF-TOKEN']).toBe('n-csrf')
    expect(JSON.parse(String(init.body))).toEqual({ installationId, sessionId: 'current', platform: 'android', token: 'rotated-token' })
  })

  it('현재 세션이 없으면 등록하지 않고, 권한이 꺼지면 이 설치만 해제한다', async () => {
    stubSessions([])
    const fetcher = vi.fn(async () => new Response(null, { status: 204 }))
    const repo = new HttpNotificationRepository(fetcher)
    await expect(repo.syncPushDevice({ installationId, token: 'token' }, signal)).rejects.toThrow()
    expect(fetcher).not.toHaveBeenCalled()
    await repo.syncPushDevice({ installationId, token: null }, signal)
    const [url, init] = callsOf(fetcher)[0]
    expect(url).toBe('/api/v1/me/push-devices/' + installationId)
    expect(init).toMatchObject({ method: 'DELETE' })
    expect(init.headers['X-CSRF-TOKEN']).toBe('n-csrf')
  })

  it('앱 기기 등록의 CSRF 토큰은 세션 조회 뒤 POST 직전에 받는다(사이에 다른 요청이 끼면 Core가 403으로 거절)', async () => {
    const order: string[] = []
    stubSessions([{ id: 'current', current: true }], order)
    const fetcher = vi.fn<typeof fetch>(async (path) => { order.push(String(path)); return new Response(null, { status: 204 }) })
    await new HttpNotificationRepository(fetcher).syncPushDevice({ installationId, token: 'token' }, signal)
    expect(order).toEqual(['/api/v1/auth/sessions', '/api/v1/auth/csrf', '/api/v1/me/push-devices'])
  })
})
