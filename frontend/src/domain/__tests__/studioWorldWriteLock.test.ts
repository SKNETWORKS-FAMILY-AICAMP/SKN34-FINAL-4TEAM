import { expect, it } from 'vitest'

import { cardEditLock, visibleRelationCount, worldWriteLock, type StudioWorld } from '../entities/studioWorld'

const world = (relationshipStatus?: StudioWorld['relationshipStatus']) => ({ relationshipStatus })

it('미완료 세계관만 저장을 잠그고 이유 문구를 돌려준다', () => {
  expect(worldWriteLock(world('incomplete'))).toBe('관계 저장이 끝나지 않아 저장할 수 없어요.')
  expect(worldWriteLock(world('current'))).toBeNull()
  expect(worldWriteLock(world('migration_required'))).toBeNull()
  expect(worldWriteLock(world())).toBeNull()
  expect(worldWriteLock(null)).toBeNull()
})

it('저장 중에는 문서 탭 이동까지 잠그고, 관계 미완료면 입력만 잠근다', () => {
  expect(cardEditLock(false, true)).toEqual({ navigation: false, inputs: true })
  expect(cardEditLock(true, true)).toEqual({ navigation: true, inputs: true })
  expect(cardEditLock(true, false)).toEqual({ navigation: true, inputs: true })
  expect(cardEditLock(false, false)).toEqual({ navigation: false, inputs: false })
})

it('관계 미완료면 관계·연결 수를 숫자로 보지 않는다', () => {
  expect(visibleRelationCount('incomplete', 0)).toBeNull()
  expect(visibleRelationCount('incomplete', 4)).toBeNull()
  expect(visibleRelationCount('current', 0)).toBe(0)
  expect(visibleRelationCount('current', 3)).toBe(3)
  expect(visibleRelationCount('migration_required', 2)).toBe(2)
  expect(visibleRelationCount(undefined, 1)).toBe(1)
})
