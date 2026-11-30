import { expect, it } from 'vitest'

import { worldWriteLock, type StudioWorld } from '../entities/studioWorld'

const world = (relationshipStatus?: StudioWorld['relationshipStatus']) => ({ relationshipStatus })

it('미완료 세계관만 저장을 잠그고 이유 문구를 돌려준다', () => {
  expect(worldWriteLock(world('incomplete'))).toBe('관계 저장이 끝나지 않아 저장할 수 없어요.')
  expect(worldWriteLock(world('current'))).toBeNull()
  expect(worldWriteLock(world('migration_required'))).toBeNull()
  expect(worldWriteLock(world())).toBeNull()
  expect(worldWriteLock(null)).toBeNull()
})
