import { describe, expect, it } from 'vitest'

import type { FeedbackRepository } from '../repositories/FeedbackRepository'
import type { NotificationRepository } from '../repositories/NotificationRepository'
import { ShellUseCase } from '../usecases/ShellUseCase'

const shell = (unread: () => Promise<number>, inbox: () => Promise<{ status: string }[]>) =>
  new ShellUseCase({ unreadCount: unread } as unknown as NotificationRepository, { listInbox: inbox } as unknown as FeedbackRepository)

describe('ShellUseCase · 배지 분리', () => {
  it('수신함이 실패해도 안 읽은 알림 수를 돌려주고, 알림 수 실패는 수신함 건수를 지우지 않는다', async () => {
    const pendingOnly = shell(async () => 4, async () => { throw new Error('수신함 실패') })
    await expect(pendingOnly.pendingCount()).rejects.toThrow('수신함 실패')
    await expect(pendingOnly.unreadCount()).resolves.toBe(4)

    const unreadOnly = shell(async () => { throw new Error('알림 실패') }, async () => [{ status: '반영 실패' }, { status: '처리 완료' }])
    await expect(unreadOnly.unreadCount()).resolves.toBe(0)
    await expect(unreadOnly.pendingCount()).resolves.toBe(1)
  })

  it('둘 다 성공하면 안 읽은 수와 처리할 수신함 수를 각자 돌려준다', async () => {
    const useCase = shell(async () => 2, async () => [{ status: '작가 검토 대기' }, { status: '발행 완료' }])
    expect(await useCase.unreadCount()).toBe(2)
    expect(await useCase.pendingCount()).toBe(1)
  })
})
