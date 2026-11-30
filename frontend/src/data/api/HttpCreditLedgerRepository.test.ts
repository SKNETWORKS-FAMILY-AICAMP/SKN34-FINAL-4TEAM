import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import '../../test/testLocks'
import { login } from './auth'
import { HttpCreditLedgerRepository } from './HttpCreditLedgerRepository'

type Call = [string, { method?: string; headers: Record<string, string> }]
const callsOf = (f: { mock: { calls: unknown[] } }) => f.mock.calls as Call[]
const balanceBody = { total: 40.5, items: [{ kind: 'reward', remaining: 10.5, expiresAt: '2026-12-01T00:00:00Z' }, { kind: 'signup-trial', remaining: 30, expiresAt: '2026-12-10T01:00:00.123456Z' }] }
const historyBody = { items: [{ type: 'spend', kind: 'reward', amount: 5, occurredAt: '2026-11-10T01:00:00Z' }, { type: 'grant', kind: 'signup-trial', amount: 30, occurredAt: '2026-11-10T00:00:00Z' }] }

beforeEach(async () => {
  vi.stubGlobal('fetch', vi.fn(async (path: string) => path.endsWith('/csrf') ? Response.json({ csrfToken: 'n-csrf' }) : Response.json({ accessToken: 'n-bearer', user: { id: 'u1', email: 'u1@example.invalid', nickname: 'U', operator: false } })))
  await login('u1@example.invalid', 'test-password')
})
afterEach(() => vi.unstubAllGlobals())

describe('HttpCreditLedgerRepository', () => {
  it('잔액은 Bearer로 조회하고 합계·지급분별 남은 양·소멸 시각을 그대로 돌려준다', async () => {
    const fetcher = vi.fn(async () => Response.json(balanceBody))
    expect(await new HttpCreditLedgerRepository(fetcher).balance()).toEqual(balanceBody)
    const [url, init] = callsOf(fetcher)[0]
    expect(url).toBe('/api/v1/me/credits')
    expect(init.headers.Authorization).toBe('Bearer n-bearer')
  })

  it('내역은 지급·사용·소멸 항목 목록으로 돌려준다', async () => {
    const fetcher = vi.fn(async () => Response.json(historyBody))
    expect(await new HttpCreditLedgerRepository(fetcher).history()).toEqual(historyBody.items)
    expect(callsOf(fetcher)[0][0]).toBe('/api/v1/me/credits/history')
  })

  it('사용처·지급분 출처가 있으면 그대로 두고 없는 옛 응답과 null도 받는다', async () => {
    const withUse = { type: 'spend', kind: 'operator', amount: -8.5, occurredAt: '2026-11-30T01:00:00Z', operation: 'serial-run', sources: [{ kind: 'operator', amount: -5 }, { kind: 'event', amount: -3.5 }] }
    const old = { type: 'grant', kind: 'reward', amount: 10, occurredAt: '2026-11-10T00:00:00Z' }
    expect(await new HttpCreditLedgerRepository(vi.fn(async () => Response.json({ items: [withUse, old] }))).history()).toEqual([withUse, old])
    const nulled = { ...old, operation: null, sources: null }
    expect(await new HttpCreditLedgerRepository(vi.fn(async () => Response.json({ items: [nulled] }))).history()).toEqual([nulled])
  })

  it('운영자 지급(kind operator)과 운영자 회수(type revoke) 내역도 받는다', async () => {
    const items = [{ type: 'revoke', kind: 'reward', amount: 7, occurredAt: '2026-11-11T01:00:00Z' }, { type: 'grant', kind: 'operator', amount: 50, occurredAt: '2026-11-11T00:00:00Z' }]
    expect(await new HttpCreditLedgerRepository(vi.fn(async () => Response.json({ items }))).history()).toEqual(items)
  })

  it('형식이 다른 응답은 거부한다', async () => {
    await expect(new HttpCreditLedgerRepository(vi.fn().mockResolvedValue(Response.json({ items: [] }))).balance()).rejects.toThrow()
    await expect(new HttpCreditLedgerRepository(vi.fn().mockResolvedValue(Response.json({ total: 1, items: [{ kind: 'reward', remaining: 1, expiresAt: 'tomorrow' }] }))).balance()).rejects.toThrow()
    await expect(new HttpCreditLedgerRepository(vi.fn().mockResolvedValue(Response.json({ items: [{ ...historyBody.items[0], type: 'refund' }] }))).history()).rejects.toThrow()
  })

  it('서버 오류(500)는 실패로 알린다', async () => {
    const repo = new HttpCreditLedgerRepository(vi.fn().mockResolvedValue(new Response(null, { status: 500 })))
    await expect(repo.balance()).rejects.toThrow()
    await expect(repo.history()).rejects.toThrow()
  })
})
