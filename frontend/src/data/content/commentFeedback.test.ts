import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import '../../test/testLocks'
import { login } from '../api/auth'
import { multiCommentFeedback } from './commentFeedback'

const inbox = { total: 1, pending: 0, failed: 0, completed: 1, feedback: 1, legacy: 0, unclassified: 0,
  counts: [{ aspect: 'plot', positive: 1, negative: 0, uncertain: 0 }],
  items: [{ id: 'c1', episodeNumber: 1, body: '댓글' }] }

beforeEach(async () => {
  vi.stubGlobal('fetch', vi.fn(async (path: string) => path.endsWith('/csrf')
    ? Response.json({ csrfToken: 'csrf' })
    : Response.json({ accessToken: 'token', user: { id: 'writer', email: 'writer@example.invalid', nickname: '작가', operator: false } })))
  await login('writer@example.invalid', 'password')
})

afterEach(() => vi.unstubAllGlobals())

it.each([
  [null, null, null, 0, 'offset=0&size=20'],
  [2, 'plot', 'positive', 20, 'offset=20&size=20&episode=2&aspect=plot&direction=positive'],
  [null, 'plot', null, 0, 'offset=0&size=20'],
  [2, null, 'negative', 0, 'offset=0&size=20&episode=2'],
])('회차와 완전한 항목·방향 쌍만 쿼리에 싣는다 (%s, %s, %s)', async (episode, aspect, direction, offset, query) => {
  const fetcher = vi.fn(async () => Response.json(inbox))
  vi.stubGlobal('fetch', fetcher)
  expect(await multiCommentFeedback('w 1', episode, aspect, direction, offset)).toEqual(inbox)
  expect(fetcher).toHaveBeenCalledWith(`/api/v1/works/w%201/comment-feedback/multi?${query}`,
    expect.objectContaining({ method: 'GET', credentials: 'same-origin' }))
})

it('잘못된 응답은 빈 결과로 숨기지 않는다', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => Response.json({ ...inbox, items: [{ id: 'c1' }] })))
  await expect(multiCommentFeedback('w', null, null, null, 20)).rejects.toThrow('서버 응답 형식을 확인할 수 없어요.')
})
