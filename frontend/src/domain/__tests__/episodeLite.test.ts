import { expect, it } from 'vitest'
import { EPISODE_NOT_LOADED, episodeBodyReady } from '../entities/content'

it('lite 회차는 본문이 준비되지 않았고 그 밖은 저장해도 된다', () => {
  expect(episodeBodyReady({ lite: true })).toBe(false)
  expect(episodeBodyReady({ lite: null })).toBe(true)
  expect(episodeBodyReady({})).toBe(true)
  expect(episodeBodyReady(null)).toBe(true)
  expect(EPISODE_NOT_LOADED).toContain('불러오지')
})
