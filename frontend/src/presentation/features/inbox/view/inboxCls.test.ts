import { describe, expect, it } from 'vitest'

import { inboxCls } from './inboxCls'

describe('피드백함 상태 표시 (#32)', () => {
  it('반영 실패는 완료(ok)가 아니라 진행·대기(wait) 표시다', () => {
    expect(inboxCls('반영 실패')).toBe('wait')
  })
})
