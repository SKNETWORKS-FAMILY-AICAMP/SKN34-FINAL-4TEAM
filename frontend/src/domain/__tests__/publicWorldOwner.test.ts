import { describe, expect, it } from 'vitest'
import { isOwnedPublicWorld } from '../entities/publicWorld'

describe('공개 세계관의 관리 링크 판정', () => {
  const world = { id: 'world-1' }

  it('조회에 성공한 내 목록에서 세계관 ID가 일치할 때만 표시한다', () => {
    expect(isOwnedPublicWorld(world, [{ id: 'other' }, { id: world.id }])).toBe(true)
    expect(isOwnedPublicWorld(world, [{ id: 'world-10' }])).toBe(false)
    expect(isOwnedPublicWorld(world, [])).toBe(false)
  })

  it('비로그인·조회 중·조회 실패로 목록이 없으면 표시하지 않는다', () => {
    expect(isOwnedPublicWorld(world, undefined)).toBe(false)
  })

  it('데모에는 목록의 ID가 일치해도 표시하지 않는다', () => {
    expect(isOwnedPublicWorld({ ...world, demo: true }, [{ id: world.id }])).toBe(false)
  })
})
