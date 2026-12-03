import { describe, expect, it, vi } from 'vitest'

import { createFixtureDb } from '../../data/mock/fixtureDb'
import { InMemoryFeedbackRepository, InMemoryWorkRepository } from '../../data/mock/InMemoryRepositories'
import type { InboxItem } from '../entities/feedback'
import { InboxUseCase, inboxView } from '../usecases/InboxUseCase'

const item = (id: string): InboxItem => ({
  id, rid: 'r-' + id, w: 'starlight', n: 1, pi: 0, type: '질문', who: '독자', text: '제보 ' + id, baseText: '', status: '작가 검토 대기', ai: { cls: '제안', why: '안내', ev: '문장' },
})

describe('InboxUseCase · 구획별 조회', () => {
  it('수신함은 작품 목록이 실패해도 돌아오고, 작품 목록은 수신함이 실패해도 돌아온다', async () => {
    const db = createFixtureDb()
    const works = new InMemoryWorkRepository(db)
    const feedback = new InMemoryFeedbackRepository(db)
    const useCase = new InboxUseCase(works, feedback)
    await feedback.addInbox(item('a'))

    vi.spyOn(works, 'listWorks').mockRejectedValueOnce(new Error('작품 실패'))
    expect((await useCase.listItems()).map((row) => row.id)).toEqual(['a'])
    await expect(useCase.listWorks()).rejects.toThrow('작품 실패')

    vi.spyOn(feedback, 'listInbox').mockRejectedValueOnce(new Error('수신함 실패'))
    expect((await useCase.listWorks()).some((work) => work.id === 'starlight')).toBe(true)
    await expect(useCase.listItems()).rejects.toThrow('수신함 실패')
  })

  it('제목은 그 구획이 받은 작품 목록으로만 붙인다', async () => {
    const db = createFixtureDb()
    const works = new InMemoryWorkRepository(db)
    const listed = await works.listWorks()
    const bare = inboxView([item('a')], [], null)
    expect(bare.items[0].title).toBe('')
    expect(bare.it?.id).toBe('a')
    const titled = inboxView([item('a')], listed, 'a')
    expect(titled.items[0].title).toBe(listed.find((work) => work.id === 'starlight')!.title)
    expect(titled.it?.id).toBe('a')
  })
})
