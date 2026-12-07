import { describe, expect, it, vi } from 'vitest'

import { InMemoryGenreRepository, InMemoryOperationsGenreRepository } from '../../data/mock/InMemoryGenreRepositories'
import { seedWorks, seedWorlds } from '../../data/mock/seed'
import type { Work } from '../entities/work'
import type { ReadingRecordRepository } from '../repositories/ReadingRecordRepository'
import type { ReadingProgress, ReadingRepository, WorkRepository } from '../repositories/WorkRepository'
import type { WorkRankingQuery, WorkSearchRepository } from '../repositories/WorkSearchRepository'
import { ReadingUseCase } from '../usecases/ReadingUseCase'

const serverWork = (id: string, over: Partial<Work> = {}): Work => ({ ...seedWorks(0)[0], id, title: `서버 ${id}`, views: 10, parent: undefined, forkAt: undefined, ...over })

function setup(search?: Partial<WorkSearchRepository>, works = seedWorks(0)) {
  const listWorks = vi.fn(async () => works)
  const listWorlds = vi.fn(async () => seedWorlds())
  const getProgress = vi.fn(async (): Promise<ReadingProgress> => ({ last: {}, read: {}, seen: {}, liked: {} }))
  const list = vi.fn(async () => [] as { workId: string; lastEpisode: number; readEpisodes: number[] }[])
  const workRepository: WorkRepository = {
    listWorks, listWorlds, readWorld: async (work) => work, createFork: async () => ({ id: 'forked' }),
    saveWork: async () => {}, getDraft: async () => undefined, listDrafts: async () => ({}), saveDraft: async () => {}, deleteDraft: async () => {},
  }
  const readingRepository: ReadingRepository = { getProgress, markSeen: async () => {}, saveProgress: async () => {} }
  const records: ReadingRecordRepository = { list, record: async () => {}, remove: async () => {} }
  const rankings = vi.fn(async (_query: WorkRankingQuery) => ({ items: [serverWork('t1')], computedAt: new Date('2026-11-10T05:07:00Z') }))
  const searchFn = vi.fn(async () => [serverWork('g1')])
  const repo: WorkSearchRepository | undefined = search && { search: searchFn, rankings, recordView: async () => {}, episodeViews: async () => ({}), ...search }
  const useCase = new ReadingUseCase(workRepository, readingRepository, records, repo, undefined, new InMemoryGenreRepository(new InMemoryOperationsGenreRepository()))
  return { useCase, listWorks, listWorlds, getProgress, list, rankings, searchFn }
}

describe('홈 구획 조회', () => {
  it('순위 한 줄은 그 랭킹만 묻고 작품 목록을 기다리지 않는다', async () => {
    const { useCase, listWorks, rankings } = setup({})
    const line = await useCase.homeLine('top10')
    expect(line).toMatchObject({ failed: false, server: true, ranked: true, items: [expect.objectContaining({ id: 't1' })] })
    expect(rankings).toHaveBeenCalledTimes(1)
    expect(rankings).toHaveBeenCalledWith({ kind: 'view', period: 'day' })
    expect(listWorks).not.toHaveBeenCalled()
  })

  it('순위 한 줄이 실패하면 그 줄만 실패로 알리고 던지지 않는다', async () => {
    const { useCase, listWorks } = setup({ rankings: async () => { throw new Error('offline') } })
    await expect(useCase.homeLine('fresh')).resolves.toMatchObject({ failed: true, items: [], server: true, computedAt: null })
    expect(listWorks).not.toHaveBeenCalled()
  })

  it('목업 순위 줄은 작품 목록으로 그 줄만 만들고 서버를 부르지 않는다', async () => {
    const { useCase, listWorks } = setup()
    const line = await useCase.homeLine('rising')
    expect(line.items.map((w) => w.id)).toEqual(['guunmong', 'postman', 'hong', 'starlight'])
    expect(line).toMatchObject({ failed: false, server: false, computedAt: null, ranked: true })
    expect(listWorks).toHaveBeenCalledTimes(1)
  })

  it('작품 목록 구획은 랭킹을 묻지 않고 빈 목록과 오늘의 발견을 돌려준다', async () => {
    const { useCase, rankings } = setup({})
    const catalog = await useCase.homeCatalog()
    expect(catalog.empty).toBe(false)
    expect(catalog.originals.map((w) => w.id)).toEqual(['guunmong', 'starlight', 'postman', 'hong'])
    expect(rankings).not.toHaveBeenCalled()
  })

  it('이어 읽기는 독서 기록과 작품 목록만 기다리고 비회원은 기록을 묻지 않는다', async () => {
    const { useCase, list, rankings, listWorlds } = setup({})
    expect(await useCase.homeContinue(null)).toBeNull()
    expect(list).not.toHaveBeenCalled()
    list.mockResolvedValueOnce([{ workId: 'guunmong', lastEpisode: 2, readEpisodes: [1, 2] }])
    await expect(useCase.homeContinue('user')).resolves.toMatchObject({ work: { id: 'guunmong' }, episode: 2 })
    expect(rankings).not.toHaveBeenCalled()
    expect(listWorlds).not.toHaveBeenCalled()
  })

  it('장르 칩 결과는 검색만 쓰고 순위는 묻지 않는다', async () => {
    const { useCase, searchFn, rankings, listWorks } = setup({})
    const filtered = await useCase.homeFilter('✨ 판타지')
    expect(filtered?.works.map((w) => w.id)).toEqual(['g1'])
    expect(searchFn).toHaveBeenCalledWith({ q: '판타지', f: 'genre', sort: 'like' })
    expect(rankings).not.toHaveBeenCalled()
    expect(listWorks).toHaveBeenCalledTimes(1)
  })

  it('추천 칩은 필터 결과가 없어 검색도 목록도 부르지 않는다', async () => {
    const { useCase, searchFn, listWorks } = setup({})
    expect(await useCase.homeFilter('추천')).toBeNull()
    expect(searchFn).not.toHaveBeenCalled()
    expect(listWorks).not.toHaveBeenCalled()
  })
})

describe('작품 본문과 목록 구획', () => {
  it('본문은 작품 목록에서 찾고 세계관 목록·진행·독서 기록을 기다리지 않는다', async () => {
    const { useCase, listWorks, listWorlds, getProgress, list } = setup()
    const body = await useCase.workBody('guunmong', null)
    expect(body?.work.id).toBe('guunmong')
    expect(body?.visible.map(([, i]) => i + 1)).toEqual([1, 2, 3, 4])
    expect(listWorks).toHaveBeenCalledTimes(1)
    expect(listWorlds).not.toHaveBeenCalled()
    expect(getProgress).not.toHaveBeenCalled()
    expect(list).not.toHaveBeenCalled()
  })

  it('데모 주소는 readWork가 있어도 목록에서 찾고, 없는 작품은 null이다', async () => {
    const { useCase } = setup()
    const readWork = vi.fn(async () => serverWork('guunmong'))
    useCase['workRepository'].readWork = readWork
    expect((await useCase.workBody('guunmong', 'admin'))?.work.id).toBe('guunmong')
    expect(readWork).not.toHaveBeenCalled()
    expect(await useCase.workBody('nope', null)).toBeNull()
  })

  it('비회원 UUID는 공개 1건으로 본문을 그리고 작품 목록을 부르지 않는다', async () => {
    const id = '11111111-2222-4333-8444-555555555555'
    const { useCase, listWorks } = setup()
    const readPublicWork = vi.fn(async () => serverWork(id, { canonical: true, mine: false, title: '공개 단건' }))
    useCase['workRepository'].readPublicWork = readPublicWork
    const body = await useCase.workBody(id, null)
    expect(readPublicWork).toHaveBeenCalledWith(id)
    expect(listWorks).not.toHaveBeenCalled()
    expect(body?.work).toMatchObject({ id, title: '공개 단건', mine: false })
    expect(body?.forks).toBeNull()
    listWorks.mockClear()
    const episode = await useCase.episodeBody(id, 1, null)
    expect(episode).toMatchObject({ work: { id } })
    expect(listWorks).not.toHaveBeenCalled()
  })

  it('공개 1건은 저장소 메서드로 부른다(this를 쓰는 서버 저장소에서도 동작)', async () => {
    const id = '11111111-2222-4333-8444-555555555555'
    const { useCase } = setup()
    const repo = useCase['workRepository']
    const one = serverWork(id, { canonical: true, mine: false, title: '공개 단건' })
    repo.readPublicWork = function (this: unknown) { return Promise.resolve(this === repo ? one : undefined) }
    expect((await useCase.workBody(id, null))?.work.title).toBe('공개 단건')
  })

  it('공개 1건이 없거나 실패면 목록으로 숨기지 않고, 슬러그는 1건을 부르지 않는다', async () => {
    const id = '11111111-2222-4333-8444-555555555555'
    const { useCase, listWorks } = setup()
    const readPublicWork = vi.fn(async () => undefined)
    useCase['workRepository'].readPublicWork = readPublicWork
    expect(await useCase.workBody(id, null)).toBeNull()
    expect(readPublicWork).toHaveBeenCalledWith(id)
    expect(listWorks).toHaveBeenCalled()
    readPublicWork.mockRejectedValueOnce(new Error('offline'))
    await expect(useCase.workBody(id, null)).rejects.toThrow('offline')
    readPublicWork.mockClear()
    expect((await useCase.workBody('guunmong', null))?.work.id).toBe('guunmong')
    expect(readPublicWork).not.toHaveBeenCalled()
  })

  it('로그인 회원의 공개 자기 작품은 소유자 목록 경로로 연다(미발행·제한 회차 미리보기)', async () => {
    const id = '11111111-2222-4333-8444-555555555555'
    const owned = serverWork(id, { canonical: true, mine: true, title: '내 작품' })
    const { useCase, listWorks } = setup({}, [owned])
    const readPublicWork = vi.fn(async () => serverWork(id, { canonical: true, mine: true, title: '공개 제목' }))
    useCase['workRepository'].readPublicWork = readPublicWork
    const body = await useCase.workBody(id, 'user')
    expect(readPublicWork).toHaveBeenCalledWith(id)
    expect(listWorks).toHaveBeenCalledTimes(1)
    expect(body?.work.title).toBe('내 작품')
    expect(body?.work.mine).toBe(true)
    expect(body?.forks).toEqual([])
  })

  it('원작이 삭제된 Fork 소유자는 공개 상세 대신 소유자 목록 경로로 연다', async () => {
    const id = '11111111-2222-4333-8444-555555555555'
    const owned = serverWork(id, {
      canonical: true, mine: true, title: '내 포크', parent: 'src', parentDeleted: true, forkAt: 1,
      eps: [{ t: '원작 1화', p: ['소유자만 보는 상속 본문'] }, { t: '내 2화', p: ['자체'] }],
    })
    const { useCase, listWorks } = setup({}, [owned])
    const readPublicWork = vi.fn(async () => serverWork(id, {
      canonical: true, mine: true, title: '공개 포크', parent: 'src', parentDeleted: true, forkAt: 1,
      eps: [{ t: '원작 1화', p: [''] }, { t: '내 2화', p: ['자체'] }],
    }))
    useCase['workRepository'].readPublicWork = readPublicWork
    const body = await useCase.workBody(id, 'user')
    expect(readPublicWork).toHaveBeenCalledWith(id)
    expect(listWorks).toHaveBeenCalledTimes(1)
    expect(body?.work.title).toBe('내 포크')
    expect(body?.visible[0][0].p).toEqual(['소유자만 보는 상속 본문'])
  })

  it('공개 작품 소유자가 공개 목록에 없는 회차(예: 제한·미노출 3화)를 열면 소유자 메타로 연다', async () => {
    const id = '11111111-2222-4333-8444-555555555555'
    const owned = serverWork(id, {
      canonical: true, mine: true, title: '내 공개',
      eps: [{ t: '1화', p: [''] }, { t: '2화', p: [''] }, { t: '3화', p: [''] }],
    })
    const { useCase, listWorks } = setup({}, [owned])
    useCase['workRepository'].readPublicWork = vi.fn(async () => serverWork(id, {
      canonical: true, mine: true, title: '공개 요약',
      eps: [{ t: '1화', p: [''] }, { t: '2화', p: [''] }],
    }))
    const readEpisode = vi.fn(async (_work: Work, n: number) => ({ t: `${n}화`, p: [`${n}화 본문`] }))
    useCase['workRepository'].readEpisode = readEpisode
    const episode = await useCase.episodeBody(id, 3, 'user')
    expect(listWorks).toHaveBeenCalled()
    expect(episode).toMatchObject({ n: 3, ep: { p: ['3화 본문'] } })
    expect(readEpisode).toHaveBeenCalledWith(expect.objectContaining({ mine: true, title: '내 공개' }), 3)
  })

  it('서버 요약을 열면 선택한 회차만 읽고 다음 회차 이동도 해당 회차만 읽는다', async () => {
    const id = '11111111-2222-4333-8444-555555555555'
    const { useCase, listWorks } = setup()
    const work = serverWork(id, { canonical: true, mine: false, eps: [
      { t: '첫 화', p: [] }, { t: '둘째 화', p: [] },
    ] })
    useCase['workRepository'].readPublicWork = vi.fn(async () => work)
    const readEpisode = vi.fn(async (_work: Work, n: number) => ({ t: `${n}화`, p: [`${n}화 본문`], authorNote: `${n}화 후기` }))
    useCase['workRepository'].readEpisode = readEpisode
    const first = await useCase.episodeBody(id, 1, null)
    expect(first).toMatchObject({ ep: { p: ['1화 본문'], authorNote: '1화 후기' }, next: 2 })
    expect(readEpisode).toHaveBeenCalledTimes(1)
    expect(readEpisode).toHaveBeenCalledWith(work, 1)
    const second = await useCase.episodeBody(id, 2, null)
    expect(second).toMatchObject({ ep: { p: ['2화 본문'] }, previous: 1 })
    expect(readEpisode).toHaveBeenCalledTimes(2)
    expect(readEpisode).toHaveBeenLastCalledWith(work, 2)
    expect(listWorks).not.toHaveBeenCalled()
  })

  it('로그인 회원이 남의 공개 작품이면 1건을 쓰고 목록을 기다리지 않는다', async () => {
    const id = '11111111-2222-4333-8444-555555555555'
    const { useCase, listWorks } = setup()
    const readPublicWork = vi.fn(async () => serverWork(id, { canonical: true, mine: false, title: '남의 공개' }))
    useCase['workRepository'].readPublicWork = readPublicWork
    const body = await useCase.workBody(id, 'user')
    expect(listWorks).not.toHaveBeenCalled()
    expect(body?.work).toMatchObject({ title: '남의 공개', mine: false })
    expect(body?.forks).toBeNull()
    const listed = await useCase.workRelations(id)
    expect(listWorks).toHaveBeenCalledTimes(1)
    expect(listed.forks).toEqual([])
  })

  it('운영자만 목록에 없는 서버 작품 ID를 readWork로 연다', async () => {
    const id = '11111111-2222-3333-4444-555555555555'
    const { useCase } = setup()
    const readWork = vi.fn(async () => serverWork(id, { private: true, canonical: true }))
    useCase['workRepository'].readWork = readWork
    expect(await useCase.workBody(id, 'user')).toBeNull()
    expect(readWork).not.toHaveBeenCalled()
    expect((await useCase.workBody(id, 'admin'))?.work.id).toBe(id)
    expect(readWork).toHaveBeenCalledWith(id)
  })

  it('포크 허용 회차는 세계관 목록을 따로 읽고 본문 실패로 바꾸지 않는다', async () => {
    const { useCase, listWorlds } = setup()
    const forks = await useCase.workForks('guunmong')
    expect(forks?.forkList).toEqual([2, 3, 4])
    expect(listWorlds).toHaveBeenCalledTimes(1)
  })

  it('읽은 회차와 좋아요는 본문과 따로 읽는다', async () => {
    const box = setup()
    box.list.mockResolvedValueOnce([{ workId: 'guunmong', lastEpisode: 2, readEpisodes: [1, 2] }])
    await expect(box.useCase.workReads('guunmong', 'user')).resolves.toEqual({ last: 2, read: [1, 2] })
    expect(await box.useCase.workReads('guunmong', null)).toEqual({ last: undefined, read: [] })
    const body = (await box.useCase.workBody('guunmong', null))!
    box.getProgress.mockResolvedValueOnce({ last: {}, read: {}, seen: {}, liked: { guunmong: true } })
    const like = await box.useCase.workLike(body.work, null)
    expect(like.liked).toBe(true)
    expect(like.likes).toBe(body.work.likes + 1)
  })

  it('회차 본문은 세계관 목록을 기다리지 않고, 포크 카드가 그 목록을 따로 읽는다', async () => {
    const { useCase, listWorlds } = setup()
    const episode = await useCase.episodeBody('guunmong', 2, null)
    if (!episode || episode === 'hidden') throw new Error('episode')
    expect(episode.n).toBe(2)
    expect(listWorlds).not.toHaveBeenCalled()
    const card = await useCase.episodeForks('guunmong', 2, null)
    expect(card?.canFork).toBe(true)
    expect(listWorlds).toHaveBeenCalledTimes(1)
  })
})
