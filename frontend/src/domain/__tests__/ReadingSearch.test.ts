import { describe, expect, it, vi } from 'vitest'

import { InMemoryGenreRepository, InMemoryOperationsGenreRepository } from '../../data/mock/InMemoryGenreRepositories'
import { seedWorks, seedWorlds } from '../../data/mock/seed'
import type { Episode as ContentEpisode } from '../entities/content'
import type { Work } from '../entities/work'
import type { GenreRepository } from '../repositories/GenreRepository'
import type { ReadingRecordRepository } from '../repositories/ReadingRecordRepository'
import type { ReadingProgress, ReadingRepository, WorkRepository } from '../repositories/WorkRepository'
import type { WorkRankingQuery, WorkSearchQuery, WorkSearchRepository } from '../repositories/WorkSearchRepository'
import { ReadingUseCase } from '../usecases/ReadingUseCase'

/** 서버가 돌려주는 카드용 Work(메모리 시드와 id가 겹치지 않는다) */
const serverWork = (id: string, over: Partial<Work> = {}): Work => ({ ...seedWorks(0)[0], id, title: `서버 ${id}`, views: 10, parent: undefined, forkAt: undefined, ...over })
/** 서버 기간별 랭킹 응답: 순위 목록과 계산 시각 */
const at = new Date('2026-11-10T05:07:00Z')
const ranked = (items: Work[] = [], computedAt = at) => ({ items, computedAt })

/** `genres`를 안 주면 운영과 같은 목록을 보는 메모리 장르 저장소(시드: 홈에 보이는 판타지·SF·고전), null이면 장르 저장소가 없는 구성이다. */
function setup(search?: Partial<WorkSearchRepository>, works = seedWorks(0), genres?: GenreRepository | null) {
  const state: ReadingProgress = { last: {}, read: {}, seen: {}, liked: {} }
  const workRepository: WorkRepository = { listWorks: async () => works, listWorlds: async () => seedWorlds(), readWorld: async (work) => work, createFork: async () => ({ id: 'forked' }), saveWork: async () => {}, getDraft: async () => undefined, listDrafts: async () => ({}), saveDraft: async () => {}, deleteDraft: async () => {} }
  const readingRepository: ReadingRepository = { getProgress: async () => state, markSeen: async () => {}, saveProgress: async () => {} }
  const readingRecordRepository: ReadingRecordRepository = { list: async () => [], record: async () => {}, remove: async () => {} }
  const repo: WorkSearchRepository | undefined = search && { search: vi.fn(async () => []), rankings: vi.fn(async () => ranked()), recordView: vi.fn(async () => {}), episodeViews: vi.fn(async () => ({})), ...search }
  const operations = new InMemoryOperationsGenreRepository()
  const genreRepository = genres === null ? undefined : genres ?? new InMemoryGenreRepository(operations)
  return { operations, useCase: new ReadingUseCase(workRepository, readingRepository, readingRecordRepository, repo, undefined, genreRepository) }
}

const lines = ['top10', 'rising', 'fork', 'fresh', 'weekly'] as const

describe('홈 순위 줄', () => {
  it('실시간 인기와 급상승을 서버 랭킹으로 채우고 원작 캐러셀은 목록으로 둔다', async () => {
    const top = [serverWork('t1'), serverWork('t2')]
    const risingWorks = [serverWork('r1')]
    const rankings = vi.fn(async ({ kind }: WorkRankingQuery) => ranked(kind === 'view' ? top : kind === 'rising' ? risingWorks : []))
    const { useCase } = setup({ rankings })
    const [top10, rising, catalog] = await Promise.all([useCase.homeLine('top10'), useCase.homeLine('rising'), useCase.homeCatalog()])
    expect(top10.items).toEqual(top)
    expect(rising.items).toEqual(risingWorks)
    expect(top10.failed || rising.failed).toBe(false)
    expect(rankings.mock.calls.map(([query]) => query.kind).sort()).toEqual(['rising', 'view'])
    expect(catalog.originals.map((w) => w.id)).toEqual(['guunmong', 'starlight', 'postman', 'hong'])
  })

  it('홈의 다섯 줄을 계약의 기준·기간·범위로 서버에 묻는다', async () => {
    const rankings = vi.fn(async (_query: WorkRankingQuery) => ranked())
    const { useCase } = setup({ rankings })
    for (const line of lines) await useCase.homeLine(line)
    const asked = rankings.mock.calls.map(([query]) => query)
    expect(asked).toHaveLength(5)
    expect(asked).toEqual(expect.arrayContaining([
      { kind: 'view', period: 'day' }, { kind: 'rising', period: 'day' }, { kind: 'latest', type: 'fork' },
      { kind: 'updated', limit: 5 }, { kind: 'popular', period: 'week', limit: 4 },
    ]))
  })

  it('포크 소설 줄·방금 업데이트·이번 주 인기 무료 소설은 서버 결과를 쓰고 TOP10의 계산 시각을 알린다', async () => {
    const lists: Record<string, Work[]> = { view: [serverWork('v')], rising: [serverWork('r')], latest: [serverWork('f', { parent: 'v', forkAt: 1 })], updated: [serverWork('u')], popular: [serverWork('p')] }
    const rankings = vi.fn(async ({ kind }: WorkRankingQuery) => ranked(lists[kind], kind === 'view' ? at : new Date(0)))
    const { useCase } = setup({ rankings })
    const [top10, rising, fork, fresh, weekly] = await Promise.all(lines.map((line) => useCase.homeLine(line)))
    expect([top10, rising, fork, fresh, weekly].map((line) => line.items.map((w) => w.id))).toEqual([['v'], ['r'], ['f'], ['u'], ['p']])
    expect(top10.computedAt).toEqual(at)
    expect(top10.server).toBe(true)
  })

  it('서버가 빈 랭킹을 주면 빈 목록 그대로 둔다(실패가 아니다)', async () => {
    const { useCase } = setup({ rankings: async () => ranked() })
    const [top10, rising, fork, fresh, weekly] = await Promise.all(lines.map((line) => useCase.homeLine(line)))
    expect(top10.items).toEqual([])
    expect(rising.items).toEqual([])
    expect(top10.failed || rising.failed).toBe(false)
    expect([fork, fresh, weekly].map((line) => line.items)).toEqual([[], [], []])
    expect([fork, fresh, weekly].map((line) => line.failed)).toEqual([false, false, false])
  })

  it('랭킹 조회가 실패하면 그 줄만 실패로 알리고 원작 캐러셀은 남긴다', async () => {
    const { useCase } = setup({ rankings: async () => { throw new Error('offline') } })
    const [top10, rising, fork, fresh, weekly] = await Promise.all(lines.map((line) => useCase.homeLine(line)))
    const catalog = await useCase.homeCatalog()
    expect(top10.failed).toBe(true)
    expect(top10.items).toEqual([])
    expect(rising.items).toEqual([])
    expect(catalog.originals).toHaveLength(4)
    expect(top10.computedAt).toBeNull()
    expect([fork, fresh, weekly].map((line) => line.failed)).toEqual([true, true, true])
  })

  it.each([['view', 'top10'], ['rising', 'rising'], ['latest', 'fork'], ['updated', 'fresh'], ['popular', 'weekly']] as const)(
    '%s 한 줄만 실패하면 %s만 실패하고 그 줄을 메모리로 채우지 않으며 나머지는 서버 결과를 쓴다', async (failing, failedLine) => {
      const rankings = vi.fn(async ({ kind }: WorkRankingQuery) => { if (kind === failing) throw new Error('offline'); return ranked([serverWork(kind)]) })
      const { useCase } = setup({ rankings })
      const kindOf = { top10: 'view', rising: 'rising', fork: 'latest', fresh: 'updated', weekly: 'popular' } as const
      const got = Object.fromEntries(await Promise.all(lines.map(async (name) => [name, await useCase.homeLine(name)]))) as Record<(typeof lines)[number], Awaited<ReturnType<typeof useCase.homeLine>>>
      expect(lines.map((name) => [name, got[name].failed, got[name].items.map((w) => w.id)])).toEqual(
        lines.map((name) => [name, name === failedLine, name === failedLine ? [] : [kindOf[name]]]))
    })

  it.each(['view', 'rising'] as const)('%s 줄이 실패하면 그 줄의 계산 시각은 없고 성공한 다른 줄의 시각은 남는다', async (failing) => {
    const rankings = vi.fn(async ({ kind }: WorkRankingQuery) => { if (kind === failing) throw new Error('offline'); return ranked([serverWork(kind)]) })
    const { useCase } = setup({ rankings })
    const failedLine = failing === 'view' ? 'top10' : 'rising'
    const otherLine = failing === 'view' ? 'rising' : 'top10'
    expect((await useCase.homeLine(failedLine)).computedAt).toBeNull()
    expect((await useCase.homeLine(otherLine)).computedAt).not.toBeNull()
  })

  it('순위 섹션이 실제 순위인지(ranked) 알린다: 서버 랭킹(실패 포함)과 지표가 있는 목업은 true, 지표 없는 서버 작품의 메모리 목록은 false', async () => {
    const placeholder = seedWorks(0).map((w) => ({ ...w, canonical: true, statisticsSupported: false }))
    expect((await setup({ rankings: async () => ranked([serverWork('t1', { statisticsSupported: false })]) }, placeholder).useCase.homeLine('top10')).ranked).toBe(true)
    expect((await setup({ rankings: async () => { throw new Error('offline') } }, placeholder).useCase.homeLine('top10')).ranked).toBe(true)
    expect((await setup().useCase.homeLine('top10')).ranked).toBe(true)
    expect((await setup(undefined, placeholder).useCase.homeLine('top10')).ranked).toBe(false)
  })

  it('저장소를 주입하지 않은 목업은 기존 메모리 순위를 유지한다', async () => {
    const { useCase } = setup()
    const [top10, rising] = await Promise.all([useCase.homeLine('top10'), useCase.homeLine('rising')])
    expect(top10.items[0].id).toBe('guunmong')
    expect(rising.items.map((w) => w.id)).toEqual(['guunmong', 'postman', 'hong', 'starlight'])
    expect(top10.failed || rising.failed).toBe(false)
  })

  it('목업의 포크 소설 줄·방금 업데이트·원작 소개는 메모리 정렬이고 실패 플래그·계산 시각이 없다', async () => {
    const { useCase } = setup()
    const [fork, fresh, weekly] = await Promise.all([useCase.homeLine('fork'), useCase.homeLine('fresh'), useCase.homeLine('weekly')])
    expect(fork.items.map((w) => w.id)).toEqual(['gate', 'crown', 'postif', 'cloud', 'seal', 'pardon', 'reply'])
    expect(fresh.items.map((w) => w.id)).toEqual(['gate', 'crown', 'postif', 'cloud', 'starlight'])
    expect(weekly.items.map((w) => w.id)).toEqual(['guunmong', 'starlight', 'postman', 'hong'])
    expect([fork, fresh, weekly]).toMatchObject([
      { failed: false, computedAt: null, server: false },
      { failed: false, computedAt: null, server: false },
      { failed: false, computedAt: null, server: false },
    ])
  })

  it('무료 칩은 서버(canonical) 작품도 무료로 보이고, 목업은 free 태그 작품만 보인다', async () => {
    const works = seedWorks(0).map((w) => (['starlight', 'cloud'].includes(w.id) ? { ...w, canonical: true } : w))
    expect((await setup(undefined, works).useCase.homeFilter('🆓 무료'))!.works.map((w) => w.id)).toEqual(['guunmong', 'starlight', 'hong', 'cloud'])
    expect((await setup().useCase.homeFilter('🆓 무료'))!.works.map((w) => w.id)).toEqual(['guunmong', 'hong'])
  })
})

describe('ReadingUseCase.rankWorks 랭킹 화면', () => {
  it('서버 저장소가 있으면 범위 탭을 서버 범위로 바꿔 최대 50개를 묻고 응답을 그대로 돌려준다', async () => {
    const found = ranked([serverWork('a')])
    const rankings = vi.fn(async (_query: WorkRankingQuery) => found)
    const { useCase } = setup({ rankings })
    expect(await useCase.rankWorks({ t: 'all', kind: 'view', period: 'week' })).toBe(found)
    await useCase.rankWorks({ t: 'orig', kind: 'popular', period: 'month' })
    await useCase.rankWorks({ t: 'if', kind: 'rising', period: 'day' })
    await useCase.rankWorks({ kind: 'view', period: 'day' })
    expect(rankings.mock.calls.map(([query]) => query)).toEqual([
      { kind: 'view', period: 'week', type: 'all', limit: 50 },
      { kind: 'popular', period: 'month', type: 'original', limit: 50 },
      { kind: 'rising', period: 'day', type: 'fork', limit: 50 },
      { kind: 'view', period: 'day', type: 'all', limit: 50 },
    ])
  })

  it('최신·방금 업데이트는 기간을 쓰지 않으므로 기간을 보내지 않는다', async () => {
    const rankings = vi.fn(async (_query: WorkRankingQuery) => ranked())
    const { useCase } = setup({ rankings })
    await useCase.rankWorks({ t: 'all', kind: 'latest', period: 'month' })
    await useCase.rankWorks({ t: 'if', kind: 'updated', period: 'week' })
    expect(rankings.mock.calls.map(([query]) => query)).toEqual([
      { kind: 'latest', type: 'all', limit: 50 }, { kind: 'updated', type: 'fork', limit: 50 },
    ])
  })

  it('서버 실패는 빈 목록으로 숨기지 않고 오류로 알린다', async () => {
    const { useCase } = setup({ rankings: async () => { throw new Error('offline') } })
    await expect(useCase.rankWorks({ t: 'all', kind: 'view', period: 'day' })).rejects.toThrow('offline')
  })

  it('목업은 기간 없이 메모리 정렬로 답하고 서버 계산 시각이 없다', async () => {
    const { useCase } = setup()
    const ids = async (query: Parameters<typeof useCase.rankWorks>[0]) => (await useCase.rankWorks(query)).items.map((w) => w.id)
    expect(await ids({ t: 'orig', kind: 'view', period: 'day' })).toEqual(['guunmong', 'postman', 'hong', 'starlight'])
    expect(await ids({ t: 'orig', kind: 'rising', period: 'week' })).toEqual(['guunmong', 'postman', 'hong', 'starlight'])
    expect(await ids({ t: 'orig', kind: 'popular', period: 'day' })).toEqual(['guunmong', 'postman', 'hong', 'starlight'])
    expect(await ids({ t: 'orig', kind: 'latest', period: 'day' })).toEqual(['starlight', 'guunmong', 'postman', 'hong'])
    expect(await ids({ t: 'if', kind: 'updated', period: 'day' })).toEqual(['gate', 'crown', 'postif', 'cloud', 'seal', 'pardon', 'reply'])
    expect(await ids({ t: 'if', kind: 'view', period: 'day' })).toEqual(['cloud', 'gate', 'seal', 'pardon', 'crown', 'postif', 'reply'])
    expect(await ids({ kind: 'view', period: 'day' })).toHaveLength(11)
    expect((await useCase.rankWorks({ t: 'all', kind: 'view', period: 'day' })).computedAt).toBeNull()
  })
})

describe('장르 칩·오늘의 발견', () => {
  it('장르 칩은 서버 검색을 장르 범위·좋아요순으로 불러 결과를 그대로 보여 준다', async () => {
    const found = [serverWork('g1'), serverWork('g2')]
    const search = vi.fn(async () => found)
    const filtered = await setup({ search }).useCase.homeFilter('✨ 판타지')
    expect(search).toHaveBeenCalledWith({ q: '판타지', f: 'genre', sort: 'like' })
    expect(filtered!.works).toEqual(found)
  })

  it('고전 칩도 서버 장르 검색(고전)으로 부른다', async () => {
    const search = vi.fn(async () => [])
    await setup({ search }).useCase.homeFilter('📜 고전')
    expect(search).toHaveBeenCalledWith({ q: '고전', f: 'genre', sort: 'like' })
  })

  it('장르 검색이 실패하면 빈 결과로 숨기지 않고 던진다', async () => {
    await expect(setup({ search: async () => { throw new Error('offline') } }).useCase.homeFilter('🛰 SF')).rejects.toThrow('offline')
  })

  it('추천 화면은 서버 검색을 부르지 않는다', async () => {
    const search = vi.fn(async () => [])
    expect(await setup({ search }).useCase.homeFilter('추천')).toBeNull()
    expect(search).not.toHaveBeenCalled()
  })

  it('칩의 장르는 홈에 보이는 장르(아이콘 이름)로 정해 새로 켠 장르도 그 이름으로 서버 검색한다', async () => {
    const search = vi.fn(async () => [])
    const { operations, useCase } = setup({ search })
    await operations.update('genre-03', { featured: true, emoji: '⚔️' })
    await useCase.homeFilter('⚔️ 무협')
    expect(search).toHaveBeenCalledWith({ q: '무협', f: 'genre', sort: 'like' })
  })

  it('숨겼거나 홈 노출을 끈 장르의 칩은 더 이상 없는 칩이라 장르를 거르지 않고 추천과 같다', async () => {
    const search = vi.fn(async () => [])
    const { operations, useCase } = setup({ search })
    await operations.update('genre-28', { featured: false })
    await operations.update('genre-14', { active: false })
    expect(await useCase.homeFilter('📜 고전')).toBeNull()
    expect(await useCase.homeFilter('🛰 SF')).toBeNull()
    expect(search).not.toHaveBeenCalled()
  })

  it('목업의 장르 칩은 테마가 아니라 작품의 장르 이름이 든 공개 작품만 보인다', async () => {
    const works = seedWorks(0).map((w) => (w.id === 'hong' ? { ...w, genre: '사극' } : w.id === 'starlight' ? { ...w, genre: '판타지 · 고전' } : w))
    const filtered = await setup(undefined, works).useCase.homeFilter('📜 고전')
    expect(filtered!.works.map((w) => w.id)).toEqual(['guunmong', 'starlight', 'gate', 'cloud', 'pardon'])
  })

  it('장르 목록을 읽지 못하면 장르 칩 조회를 빈 결과로 숨기지 않고 던진다', async () => {
    const genres: GenreRepository = { list: async () => { throw new Error('genres offline') } }
    await expect(setup({ search: async () => [] }, seedWorks(0), genres).useCase.homeFilter('✨ 판타지')).rejects.toThrow('genres offline')
    // 장르가 필요 없는 추천·무료 칩은 장르 목록을 읽지 않는다.
    expect(await setup(undefined, seedWorks(0), genres).useCase.homeFilter('🆓 무료')).not.toBeNull()
    expect(await setup(undefined, seedWorks(0), genres).useCase.homeFilter('추천')).toBeNull()
  })

  it('오늘의 발견은 서버 공개 목록(생성 최신순)을 뒤집은 오래된 순이다', async () => {
    const list = [serverWork('new', { statisticsSupported: false, upd: 0 }), serverWork('mid', { statisticsSupported: false, upd: 0 }), serverWork('old', { statisticsSupported: false, upd: 0 })]
    expect((await setup({}, list).useCase.homeCatalog()).discover.map((w) => w.id)).toEqual(['old', 'mid', 'new'])
  })
})

describe('ReadingUseCase.findWorks 서버 검색', () => {
  const works = (count: number, over: Partial<Work> = {}) => Array.from({ length: count }, (_, i) => serverWork(`w${i}`, over))

  it('검색어의 앞뒤 공백을 지우고 범위·정렬·첫 서버 페이지(page 0, size 20)와 함께 보내 결과를 돌려준다', async () => {
    const found = [serverWork('a'), serverWork('b')]
    const search = vi.fn(async () => found)
    const page = await setup({ search }).useCase.findWorks({ q: ' 별빛 ', f: 'genre', sort: 'view' })
    expect(search).toHaveBeenCalledWith({ q: '별빛', f: 'genre', sort: 'view', page: 0, size: 20 }, undefined)
    expect(page).toEqual({ list: found, hasMore: false })
  })

  it('page는 서버 페이지 번호로, 취소 신호는 서버 검색에 그대로 넘긴다', async () => {
    const search = vi.fn(async () => [])
    const { signal } = new AbortController()
    await setup({ search }).useCase.findWorks({ sort: 'like', page: 2 }, signal)
    expect(search).toHaveBeenCalledWith({ q: '', f: 'all', sort: 'like', page: 2, size: 20 }, signal)
  })

  it('서버가 20개를 가득 채워 주면 더 있을 수 있어 hasMore이고, 그보다 적으면 마지막 페이지다', async () => {
    const hasMore = async (count: number) => (await setup({ search: async () => works(count) }).useCase.findWorks({ sort: 'latest' })).hasMore
    expect(await hasMore(20)).toBe(true)
    expect(await hasMore(19)).toBe(false)
    expect(await hasMore(0)).toBe(false)
  })

  it('페이지를 무시하고 전부 돌려주는 서버(21개 이상)는 마지막 페이지로 본다 — 같은 목록을 이어 붙이지 않는다', async () => {
    expect((await setup({ search: async () => works(21) }).useCase.findWorks({ sort: 'latest' })).hasMore).toBe(false)
  })

  it('서버 실패는 빈 목록으로 숨기지 않고 오류로 알린다', async () => {
    const { useCase } = setup({ search: async () => { throw new Error('offline') } })
    await expect(useCase.findWorks({ sort: 'latest' })).rejects.toThrow('offline')
  })

  describe('태그 범위: 해시태그가 없는 포크는 원작 태그를 이어받으므로(/tag와 같게) 서버가 찾은 원작 바로 뒤에 잇는다', () => {
    const hong = serverWork('hong', { hash: ['#홍길동전', '#의적'] })
    const [base] = seedWorks(0)
    const fork = (id: string, over: Partial<Work> = {}) => serverWork(id, { parent: 'hong', forkAt: 1, hash: [], eps: base.eps.slice(0, 1), ...over })
    // 서버 태그 검색은 포크 자신의 해시태그만 봐서 원작만 찾는다. 자기 태그가 있는 포크(mine)는 서버가 직접 찾는다.
    const catalog = [hong, fork('fork1'), fork('mine', { hash: ['#홍길동전'] }), fork('draft', { eps: [] }), fork('stray', { parent: 'else' }), fork('fork2')]

    it('자기 해시태그가 없는 공개 포크만 이어 주고, 자기 태그가 있거나 비공개이거나 다른 원작의 포크는 잇지 않는다', async () => {
      const search = vi.fn(async () => [hong])
      const page = await setup({ search }, catalog).useCase.findWorks({ q: ' 홍길동전 ', f: 'tag', sort: 'latest' })
      expect(page.list.map((w) => w.id)).toEqual(['hong', 'fork1', 'fork2'])
      expect(page.hasMore).toBe(false) // 더 보기는 서버가 준 개수로 따진다
    })

    it('서버가 이미 준 포크는 다시 잇지 않는다', async () => {
      const search = vi.fn(async () => [hong, fork('fork1')])
      const page = await setup({ search }, catalog).useCase.findWorks({ q: '홍길동전', f: 'tag', sort: 'latest' })
      expect(page.list.map((w) => w.id).toSorted()).toEqual(['fork1', 'fork2', 'hong'])
    })

    it('이어받은 태그에 검색어가 없거나 태그 범위가 아니거나 검색어가 비면 포크를 잇지 않는다', async () => {
      const { useCase } = setup({ search: async () => [hong] }, catalog)
      const ids = async (q: string, f: 'tag' | 'all' | 'title') => (await useCase.findWorks({ q, f, sort: 'latest' })).list.map((w) => w.id)
      expect(await ids('없는태그', 'tag')).toEqual(['hong'])
      expect(await ids('홍길동전', 'all')).toEqual(['hong']) // 전체·제목 범위는 서버가 포크의 제목·작가로도 직접 찾는다
      expect(await ids('홍길동전', 'title')).toEqual(['hong'])
      expect(await ids('', 'tag')).toEqual(['hong'])
    })
  })
})

describe('ReadingUseCase.findWorks 메모리(목업)', () => {
  it('최신 순(latest)은 목업의 새 순과 같고 전부 보여 주므로 더 보기가 없다', async () => {
    const page = await setup().useCase.findWorks({ q: '회색', sort: 'latest' })
    expect(page.list.map((w) => w.id)).toEqual(['postif', 'reply', 'postman'])
    expect(page.hasMore).toBe(false)
  })

  it('인기 순(like)은 목업의 좋아요 수 순이고 조회 순과 따로 정렬한다', async () => {
    const [base] = seedWorks(0)
    const works = [{ ...base, id: 'quiet', likes: 900, views: 10 }, { ...base, id: 'seen', likes: 5, views: 5000 }, { ...base, id: 'mid', likes: 300, views: 300 }]
    const { useCase } = setup(undefined, works)
    expect((await useCase.findWorks({ sort: 'like' })).list.map((w) => w.id)).toEqual(['quiet', 'mid', 'seen'])
    expect((await useCase.findWorks({ sort: 'view' })).list.map((w) => w.id)).toEqual(['seen', 'mid', 'quiet'])
  })

  it('장르 범위는 장르를 검색하고 전체 범위는 기존처럼 장르를 보지 않는다', async () => {
    const { useCase } = setup()
    expect((await useCase.findWorks({ q: '판타지', f: 'genre', sort: 'view' })).list.map((w) => w.id))
      .toEqual(['guunmong', 'starlight', 'cloud', 'gate', 'seal', 'pardon', 'crown'])
    expect((await useCase.findWorks({ q: '판타지', f: 'all', sort: 'view' })).list).toEqual([])
  })
})

describe('ReadingUseCase.recordViews 공개 열람 기록', () => {
  const episode = (number: number, inherited = false): ContentEpisode => ({ number, version: 1, title: `${number}화`, body: '', inherited })

  it('한 화면에 전체 회차가 보이므로 상속이 아닌 첫 발행 회차 1건만 기록한다(상속 회차는 원작 몫)', async () => {
    const recordView = vi.fn(async () => {})
    await setup({ recordView }).useCase.recordViews({ id: 'f1', readOnly: true, episodes: [episode(1, true), episode(2), episode(3)] })
    expect(recordView.mock.calls).toEqual([['f1', 2]])
  })

  it('공개 열람 화면이 아닌 작품, 저장소가 없는 목업, 기록할 자체 회차가 없는 작품은 기록하지 않는다', async () => {
    const recordView = vi.fn(async () => {})
    await setup({ recordView }).useCase.recordViews({ id: 'mine', episodes: [episode(1)] })
    await setup().useCase.recordViews({ id: 'w', readOnly: true, episodes: [episode(1)] })
    await setup({ recordView }).useCase.recordViews({ id: 'inherited', readOnly: true, episodes: [episode(1, true), episode(2, true)] })
    await setup({ recordView }).useCase.recordViews({ id: 'empty', readOnly: true, episodes: [] })
    expect(recordView).not.toHaveBeenCalled()
  })

  it('기록이 실패해도 읽기를 막지 않고 다른 회차로 다시 보내지도 않는다', async () => {
    const recordView = vi.fn(async () => { throw new Error('offline') })
    const { useCase } = setup({ recordView })
    await expect(useCase.recordViews({ id: 'w', readOnly: true, episodes: [episode(1), episode(2)] })).resolves.toBeUndefined()
    expect(recordView).toHaveBeenCalledTimes(1)
  })
})

describe('ReadingUseCase.episodeViews 소설 상세 회차별 조회 수', () => {
  const server = () => seedWorks(0).map((w) => ({ ...w, canonical: true }))

  it('공개 서버 작품은 작품 id로 회차별 누적 조회 수를 읽고, 화면이 넘긴 취소 신호를 저장소에 이어 준다', async () => {
    const episodeViews = vi.fn(async (_id: string, _signal?: AbortSignal) => ({ 1: 4, 3: 12 }))
    const works = server()
    const signal = new AbortController().signal
    await expect(setup({ episodeViews }, works).useCase.episodeViews(works.find((w) => w.id === 'guunmong')!, signal)).resolves.toEqual({ 1: 4, 3: 12 })
    expect(episodeViews.mock.calls).toEqual([['guunmong', signal]])
  })

  it('메모리 데모 작품·비공개 작품·검색 저장소가 없는 목업은 요청하지 않고 수를 주지 않는다', async () => {
    const episodeViews = vi.fn(async () => ({}))
    const works = server()
    const guunmong = works.find((w) => w.id === 'guunmong')!
    await expect(setup({ episodeViews }, works).useCase.episodeViews({ ...guunmong, canonical: false })).resolves.toBeUndefined()
    await expect(setup({ episodeViews }, works).useCase.episodeViews({ ...guunmong, private: true })).resolves.toBeUndefined()
    await expect(setup(undefined, works).useCase.episodeViews(guunmong)).resolves.toBeUndefined()
    expect(episodeViews).not.toHaveBeenCalled()
  })

  it('읽지 못하면 빈 맵(0회)으로 숨기지 않고 던진다 — 화면이 수를 감춘다', async () => {
    const works = server()
    const episodeViews = vi.fn(async (): Promise<Record<number, number>> => { throw new Error('offline') })
    await expect(setup({ episodeViews }, works).useCase.episodeViews(works[0])).rejects.toThrow('offline')
  })
})

describe('ReadingUseCase.recommendWorks 소설 상세 추천', () => {
  const book = (id: string, over: Partial<Work> = {}) => serverWork(id, { author: '윤서하', genre: '판타지 · SF', hash: ['#서약'], ...over })
  const ids = (list: Work[]) => list.map((w) => w.id)

  it('같은 작가는 f=author·작가명, 비슷한 작품은 첫 장르 f=genre로 인기 순(like) 검색을 병렬로 묻고 취소 신호를 넘긴다', async () => {
    const resolvers: (() => void)[] = []
    const search = vi.fn((_query: WorkSearchQuery, _signal?: AbortSignal) => new Promise<Work[]>((resolve) => { resolvers.push(() => resolve([])) }))
    const signal = new AbortController().signal
    const pending = setup({ search }).useCase.recommendWorks(book('cur'), signal)
    expect(search).toHaveBeenCalledTimes(2)
    expect(search).toHaveBeenCalledWith({ q: '윤서하', f: 'author', sort: 'like', page: 0, size: 20 }, signal)
    expect(search).toHaveBeenCalledWith({ q: '판타지', f: 'genre', sort: 'like', page: 0, size: 20 }, signal)
    resolvers.forEach((resolve) => resolve())
    await expect(pending).resolves.toEqual({ sameAuthor: { items: [], failed: false }, similar: { items: [], failed: false } })
  })

  it('두 목록을 따로 거른다: 작가는 정확히 같은 작가·자기 제외, 비슷한 작품은 자기·같은 작가 작품 제외 후 태그 겹침 순', async () => {
    const byAuthor = [book('a1'), book('cur'), book('part', { author: '윤서하하' })]
    const byGenre = [book('g1', { hash: [] }), book('a1'), book('g2', { hash: ['#서약'] }), book('cur')]
    const search = vi.fn(async (query: WorkSearchQuery) => (query.f === 'author' ? byAuthor : byGenre))
    const got = await setup({ search }).useCase.recommendWorks(book('cur'))
    expect(ids(got.sameAuthor.items)).toEqual(['a1'])
    expect(ids(got.similar.items)).toEqual(['g2', 'g1'])
    expect([got.sameAuthor.failed, got.similar.failed]).toEqual([false, false])
  })

  it('한쪽 검색이 실패해도 다른 쪽은 보이고 실패는 빈 목록으로 숨기지 않고 섹션별 failed로 알린다', async () => {
    const authorDown = vi.fn(async (query: WorkSearchQuery) => { if (query.f === 'author') throw new Error('offline'); return [book('g1')] })
    const a = await setup({ search: authorDown }).useCase.recommendWorks(book('cur'))
    expect(a.sameAuthor).toEqual({ items: [], failed: true })
    expect(ids(a.similar.items)).toEqual(['g1'])
    const genreDown = vi.fn(async (query: WorkSearchQuery) => { if (query.f === 'genre') throw new Error('offline'); return [book('a1')] })
    const g = await setup({ search: genreDown }).useCase.recommendWorks(book('cur'))
    expect(ids(g.sameAuthor.items)).toEqual(['a1'])
    expect(g.similar).toEqual({ items: [], failed: true })
  })

  it('장르가 없으면 장르 검색 없이 비슷한 작품 섹션은 비어 있다(실패 아님)', async () => {
    const search = vi.fn(async (_query: WorkSearchQuery) => [book('a1')])
    const got = await setup({ search }).useCase.recommendWorks(book('cur', { genre: '' }))
    expect(search.mock.calls.map(([query]) => query.f)).toEqual(['author'])
    expect(got.similar).toEqual({ items: [], failed: false })
  })

  it('검색 저장소가 없는 목업은 메모리 검색으로 같은 규칙을 적용한다(구운몽과 같은 장르의 작품은 자기 포크뿐이라 포크 박스와 겹치지 않게 모두 빠진다)', async () => {
    const works = seedWorks(0)
    const got = await setup(undefined, works).useCase.recommendWorks(works.find((w) => w.id === 'guunmong')!)
    expect(got.sameAuthor).toEqual({ items: [], failed: false })
    expect(got.similar).toEqual({ items: [], failed: false })
  })
})

describe('ReadingUseCase.openEpisode 회차 열람 조회 기록', () => {
  const server = () => seedWorks(0).map((w) => ({ ...w, canonical: true }))

  it('로그인 회원이 서버 작품의 회차를 열면 그 회차 번호로 기록한다', async () => {
    const recordView = vi.fn(async () => {})
    const result = await setup({ recordView }, server()).useCase.openEpisode('guunmong', 2, 'user')
    expect(result).toMatchObject({ n: 2 })
    expect(recordView.mock.calls).toEqual([['guunmong', 2]])
  })

  it('Fork는 상속분이 아닌 자체 회차만 이어진 번호로 기록한다(상속 회차는 원작 몫)', async () => {
    const recordView = vi.fn(async () => {})
    const { useCase } = setup({ recordView }, server())
    await useCase.openEpisode('cloud', 1, 'user')
    await useCase.openEpisode('cloud', 2, 'user')
    expect(recordView).not.toHaveBeenCalled()
    await useCase.openEpisode('cloud', 3, 'user')
    expect(recordView.mock.calls).toEqual([['cloud', 3]])
  })

  it('익명·메모리 데모 작품·검색 저장소가 없는 목업은 요청하지 않는다', async () => {
    const recordView = vi.fn(async () => {})
    await setup({ recordView }, server()).useCase.openEpisode('guunmong', 2, null)
    await setup({ recordView }).useCase.openEpisode('guunmong', 2, 'user')
    await expect(setup(undefined, server()).useCase.openEpisode('guunmong', 2, 'user')).resolves.toMatchObject({ n: 2 })
    expect(recordView).not.toHaveBeenCalled()
  })

  it('소유자가 연 비공개 작품은 서버가 404로 거절하므로 요청하지 않는다(공개로 바꾸면 기록한다)', async () => {
    const recordView = vi.fn(async () => {})
    const works = server()
    const mine = works.find((w) => w.id === 'starlight')!
    mine.private = true
    const { useCase } = setup({ recordView }, works)
    await expect(useCase.openEpisode('starlight', 2, 'user')).resolves.toMatchObject({ n: 2 })
    expect(recordView).not.toHaveBeenCalled()
    mine.private = false
    await useCase.openEpisode('starlight', 2, 'user')
    expect(recordView.mock.calls).toEqual([['starlight', 2]])
  })

  it('숨긴 회차와 볼 수 없는 작품은 기록하지 않는다', async () => {
    const recordView = vi.fn(async () => {})
    const works = server()
    works.find((w) => w.id === 'postman')!.eps[0].hidden = true
    const { useCase } = setup({ recordView }, works)
    expect(await useCase.openEpisode('postman', 1, 'user')).toBe('hidden')
    expect(await useCase.openEpisode('nope', 1, 'user')).toBeNull()
    expect(recordView).not.toHaveBeenCalled()
  })

  it('기록이 실패해도 읽기를 막지 않는다', async () => {
    const recordView = vi.fn(async () => { throw new Error('offline') })
    const result = await setup({ recordView }, server()).useCase.openEpisode('guunmong', 3, 'user')
    expect(result).toMatchObject({ n: 3 })
    expect(recordView).toHaveBeenCalledTimes(1)
  })
})

describe('ReadingUseCase.homeChips 홈 칩 줄', () => {
  it('추천 · 홈에 보이는 장르 · 무료 · 포크 많은 순서로 공개 장르 목록에서 만든다', async () => {
    expect(await setup().useCase.homeChips()).toEqual(['추천', '✨ 판타지', '🛰 SF', '📜 고전', '🆓 무료', '✎ 포크 많은'])
  })

  it('운영에서 홈 노출·숨김·순서를 바꾸면 칩이 따라가고 장르 칩은 최대 여섯 개다', async () => {
    const { operations, useCase } = setup()
    await operations.update('genre-03', { featured: true, emoji: '⚔️' })
    await operations.update('genre-14', { active: false })
    expect(await useCase.homeChips()).toEqual(['추천', '✨ 판타지', '⚔️ 무협', '📜 고전', '🆓 무료', '✎ 포크 많은'])
    const codes = (await operations.list()).map((g) => g.code)
    await operations.reorder(['genre-28', ...codes.filter((code) => code !== 'genre-28')])
    expect(await useCase.homeChips()).toEqual(['추천', '📜 고전', '✨ 판타지', '⚔️ 무협', '🆓 무료', '✎ 포크 많은'])
  })

  it('장르 목록을 읽지 못하면 장르 없는 칩 줄로 숨기지 않고 던진다', async () => {
    const genres: GenreRepository = { list: async () => { throw new Error('genres offline') } }
    await expect(setup(undefined, seedWorks(0), genres).useCase.homeChips()).rejects.toThrow('genres offline')
  })

  it('장르 저장소가 없는 구성은 장르 칩 없이 추천·무료·포크 많은만 보인다', async () => {
    expect(await setup(undefined, seedWorks(0), null).useCase.homeChips()).toEqual(['추천', '🆓 무료', '✎ 포크 많은'])
  })
})
