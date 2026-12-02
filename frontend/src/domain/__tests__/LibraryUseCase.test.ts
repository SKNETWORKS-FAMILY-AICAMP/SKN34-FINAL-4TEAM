import { describe, expect, it, vi } from 'vitest'

import { createFixtureDb } from '../../data/mock/fixtureDb'
import { InMemoryFeedbackRepository, InMemoryReadingRecordRepository, InMemoryWorkRepository, InMemoryWorldRepository } from '../../data/mock/InMemoryRepositories'
import { InMemoryWorkInterestRepository } from '../../data/mock/InMemoryWorkInterestRepository'
import type { WorkInterestRepository } from '../repositories/WorkInterestRepository'
import { IMPORT_SAMPLE as IMPORT } from '../../data/mock/importSample'
import { LibraryUseCase, type NewWorkInput } from '../usecases/LibraryUseCase'

const setup = () => {
  const db = createFixtureDb(), records = new InMemoryReadingRecordRepository(db)
  return { db, records, useCase: new LibraryUseCase(new InMemoryWorkRepository(db), new InMemoryWorldRepository(db), new InMemoryFeedbackRepository(db), new InMemoryWorkInterestRepository(), records) }
}
const base = (worldIds: string[]): NewWorkInput => ({
  worldIds, schedule: ['비정기'], tags: ['회귀', '성장'], title: '안개 등대', summary: '', localRules: '등대는 밤에 꺼진다',
  cast: [{ n: '노인', d: '' }, { n: '', d: '' }, { n: '', d: '' }], genre: 'SF', rating: '일반', fork: 'all', cover: null,
})

describe('LibraryUseCase · 새 소설 (목업 createWork)', () => {
  it('세계관 0·6개, 요일 없음, 태그 1개, 제목·인물 없음을 차례로 거부한다', async () => {
    const { useCase } = setup()
    expect(await useCase.createWork(base([]))).toEqual({ error: '세계관을 1~5개 선택해 주세요' })
    expect(await useCase.createWork(base(['a', 'b', 'c', 'd', 'e', 'f']))).toEqual({ error: '세계관을 1~5개 선택해 주세요' })
    expect(await useCase.createWork({ ...base(['shared-world']), schedule: [] })).toEqual({ error: '연재 요일 또는 비정기 연재를 선택해 주세요' })
    expect(await useCase.createWork({ ...base(['shared-world']), tags: ['하나'] })).toEqual({ error: '태그를 2개 이상 추가해 주세요' })
    expect(await useCase.createWork({ ...base(['shared-world']), title: ' ' })).toEqual({ error: '제목을 적어 주세요' })
    expect(await useCase.createWork({ ...base(['shared-world']), cast: [{ n: ' ', d: '' }] })).toEqual({ error: '인물을 1명 이상 적어 주세요' })
    expect(await useCase.createWork(base(['nope']))).toEqual({ error: '이용할 수 없는 세계관이 있어요' })
  })

  it('비공개 원작을 만들고 공개 세계관은 공개 규칙만 가져온다', async () => {
    const { db, useCase } = setup()
    const made = await useCase.createWork(base(['shared-world']))
    if (!('id' in made)) throw new Error(made.error)
    const w = db.works.find((x) => x.id === made.id)!
    expect(w).toMatchObject({ private: true, theme: 'neon', owner: 'me', forkAll: true, forksAllowed: true, hash: ['#회귀', '#성장'], summary: '아직 소개가 없어요.' })
    expect(w.rules).toEqual(['밤에는 항구의 문이 닫힌다', '등대는 밤에 꺼진다'])
    const off = await useCase.createWork({ ...base(['shared-world']), fork: '0' })
    if (!('id' in off)) throw new Error(off.error)
    expect(db.works.find((x) => x.id === off.id)!.forksAllowed).toBe(false)
  })
})

describe('LibraryUseCase · 세계관 (목업 worldManager·saveWorld)', () => {
  it('만들기·편집은 이력을 남기고 복원할 수 있으며 연결 작품이 있으면 삭제를 거부한다', async () => {
    const { db, useCase } = setup()
    expect(await useCase.createWorld({ name: ' ', description: '', rules: '' })).toEqual({ error: '세계관 이름을 적어 주세요' })
    const made = await useCase.createWorld({ name: '새 세계', description: '', rules: '밤에는 문이 닫힌다\n밤에는 문이 닫힌다\n' })
    if (!('id' in made)) throw new Error(made.error)
    const world = () => db.worlds.find((x) => x.id === made.id)!
    expect(world()).toMatchObject({ rules: ['밤에는 문이 닫힌다'], public: false })
    expect(world().history).toHaveLength(1)
    const work = await useCase.createWork(base([made.id]))
    if (!('id' in work)) throw new Error(work.error)
    expect(await useCase.editWorld(made.id, { name: '새 세계', description: '', rules: '새벽에 문이 열린다' }, false)).toEqual({ needsConfirm: true })
    expect(await useCase.editWorld(made.id, { name: '새 세계', description: '', rules: '새벽에 문이 열린다' }, true)).toEqual({ ok: true })
    const linked = () => db.works.find((x) => x.id === work.id)!
    expect(linked().rules).toEqual(['등대는 밤에 꺼진다', '새벽에 문이 열린다'])
    expect(linked().rules).not.toContain('밤에는 문이 닫힌다')
    expect(world().history).toHaveLength(2)
    await useCase.restoreWorld(made.id, 0)
    expect(world().rules).toEqual(['밤에는 문이 닫힌다'])
    expect(linked().rules).toContain('밤에는 문이 닫힌다')
    expect(await useCase.deleteWorld(made.id)).toEqual({ error: '연결된 작품이 있어 삭제할 수 없어요' })
    const lone = await useCase.createWorld({ name: '혼자', description: '', rules: '' })
    if (!('id' in lone)) throw new Error(lone.error)
    expect(await useCase.deleteWorld(lone.id)).toEqual({ ok: true })
  })

  it('공개 전환·항목 공개·허용 범위·조합·복사는 내 세계관에만 적용된다', async () => {
    const { db, useCase } = setup()
    const made = await useCase.createWorld({ name: '내 세계', description: '', rules: '규칙 하나\n규칙 둘' })
    if (!('id' in made)) throw new Error(made.error)
    await useCase.togglePublic(made.id)
    await useCase.setRulePublic(made.id, 1, true)
    await useCase.setPermission(made.id, 'allowFork', true)
    await useCase.setPermission('shared-world', 'allowAI', true)
    const w = db.worlds.find((x) => x.id === made.id)!
    expect(w).toMatchObject({ public: true, rulePublic: { '규칙 둘': true }, allowFork: true })
    expect(db.worlds.find((x) => x.id === 'shared-world')!.allowAI).toBe(false)
    expect(await useCase.combineWorlds('', [{ worldId: made.id, ruleIndex: 0 }])).toEqual({ error: '이름과 항목을 선택해 주세요' })
    const combined = await useCase.combineWorlds('조합', [{ worldId: made.id, ruleIndex: 0 }, { worldId: 'shared-world', ruleIndex: 0 }])
    if (!('id' in combined)) throw new Error(combined.error)
    expect(db.worlds.find((x) => x.id === combined.id)).toMatchObject({ rules: ['규칙 하나', '밤에는 항구의 문이 닫힌다'], sources: [{ id: 'shared-world', owner: '예시 작가' }] })
    const copied = await useCase.copyWorld('shared-world')
    if (!copied) throw new Error('copy')
    expect(db.worlds.find((x) => x.id === copied.id)).toMatchObject({ name: '안개 항구 포크', public: false, source: { id: 'shared-world' } })
  })
})

describe('LibraryUseCase · 가져오기와 서재', () => {
  it('가져오기는 내 세계관이 있어야 저장되고 한 번만 저장된다', async () => {
    const { db, useCase } = setup()
    expect(await useCase.saveImport({ kind: '다른 사람 소설', worldId: 'shared-world', ...IMPORT })).toEqual({ error: '연결할 내 세계관을 선택해 주세요' })
    const made = await useCase.createWorld({ name: '남원', description: '', rules: '' })
    if (!('id' in made)) throw new Error(made.error)
    expect(await useCase.saveImport({ kind: '다른 사람 소설', worldId: made.id, ...IMPORT })).toEqual({ ok: true })
    expect(db.works.find((w) => w.id === 'chunhyang')).toMatchObject({ rights: '미확인', forksAllowed: false, private: true })
    expect(await useCase.saveImport({ kind: '자체 창작', worldId: made.id, ...IMPORT })).toEqual({ error: '이미 저장했어요' })
  })

  it('가져오기는 고친 인물·규칙·사건으로 저장한다', async () => {
    const { db, useCase } = setup()
    const made = await useCase.createWorld({ name: '남원', description: '', rules: '' })
    if (!('id' in made)) throw new Error(made.error)
    await useCase.saveImport({ kind: '자체 창작', worldId: made.id, cast: ['춘향 · 주인공'], world: ['규칙: 고친 규칙'], events: ['2화 고친 사건'] })
    expect(db.works.find((w) => w.id === 'chunhyang')).toMatchObject({ cast: [expect.objectContaining({ n: '춘향', d: '주인공' })], localRules: ['고친 규칙'], events: [[2, 'm', '고친 사건', []]] })
  })

  it('내가 쓰는 소설에 포크·원작과 초안 상태를 보여 준다', async () => {
    const { useCase } = setup()
    expect((await useCase.getDemoWorks()).map((m) => m.work.id)).toEqual(expect.arrayContaining(['starlight']))
    expect((await useCase.getContinueReading()).map((r) => [r.work.id, r.n])).toEqual([['guunmong', 2], ['starlight', 1]])
  })
})

describe('LibraryUseCase · 읽는 중 (서버 독서 기록)', () => {
  it('이어 읽기는 독서 기록의 최근 순과 마지막으로 연 회차를 작품 회차 수에 맞춰 보여 주고 볼 수 없는 작품은 건너뛴다', async () => {
    const { records, useCase } = setup()
    await records.record('starlight', 3)
    await records.record('guunmong', 9)
    await records.record('missing', 1)
    expect((await useCase.getContinueReading()).map((r) => [r.work.id, r.n, r.tot])).toEqual([['guunmong', 4, 4], ['starlight', 3, 3]])
  })

  it('기록을 지우면 이어 읽기에서 빠지고, 지우지 못하면 실패를 알리며 목록은 그대로다', async () => {
    const { db, records, useCase } = setup()
    await useCase.removeReading('guunmong')
    expect((await useCase.getContinueReading()).map((r) => r.work.id)).toEqual(['starlight'])
    expect(db.progress.last.guunmong).toBeUndefined()
    vi.spyOn(records, 'remove').mockRejectedValueOnce(new Error('offline'))
    await expect(useCase.removeReading('starlight')).rejects.toThrow('offline')
    expect((await useCase.getContinueReading()).map((r) => r.work.id)).toEqual(['starlight'])
  })

  it('독서 기록을 읽지 못하면 빈 목록으로 숨기지 않고 실패를 알린다', async () => {
    const { records, useCase } = setup()
    vi.spyOn(records, 'list').mockRejectedValueOnce(new Error('offline'))
    await expect(useCase.getContinueReading()).rejects.toThrow('offline')
  })
})

describe('LibraryUseCase · 관심 소설 (기능 21-B)', () => {
  const withInterests = (interests: WorkInterestRepository) => {
    const db = createFixtureDb()
    return { db, useCase: new LibraryUseCase(new InMemoryWorkRepository(db), new InMemoryWorldRepository(db), new InMemoryFeedbackRepository(db), interests, new InMemoryReadingRecordRepository(db)) }
  }

  it('관심 등록한 작품만 최근 등록순으로 보이고 좋아요(progress.liked)는 쓰지 않는다', async () => {
    const interests = new InMemoryWorkInterestRepository()
    const { db, useCase } = withInterests(interests)
    db.progress.liked = { starlight: true }
    await interests.add('guunmong')
    await interests.add('postman')
    expect((await useCase.getLikedWorks()).map((w) => w.id)).toEqual(['postman', 'guunmong'])
  })

  it('관심 등록이 없으면 비어 있고 이어 읽기 목록은 그대로다', async () => {
    const { db, useCase } = withInterests(new InMemoryWorkInterestRepository())
    db.progress.liked = { starlight: true, guunmong: true }
    expect(await useCase.getLikedWorks()).toEqual([])
    expect((await useCase.getContinueReading()).map((r) => r.work.id)).toEqual(['guunmong', 'starlight'])
  })

  it('작품 목록에 없는 id는 건너뛴다', async () => {
    const interests = new InMemoryWorkInterestRepository()
    const { useCase } = withInterests(interests)
    await interests.add('hong')
    await interests.add('removed-work')
    expect((await useCase.getLikedWorks()).map((w) => w.id)).toEqual(['hong'])
  })

  it('관심 목록을 읽지 못하면 빈 목록으로 숨기지 않고 실패한다', async () => {
    const { useCase } = withInterests({ list: async () => { throw new Error('목록 실패') }, add: async () => {}, remove: async () => {} })
    await expect(useCase.getLikedWorks()).rejects.toThrow('목록 실패')
  })
})

describe('LibraryUseCase · 구획별 조회', () => {
  it('이어 읽기·관심 소설은 서로의 실패를 나누지 않는다', async () => {
    const db = createFixtureDb()
    const records = new InMemoryReadingRecordRepository(db)
    const interests = new InMemoryWorkInterestRepository()
    await interests.add('hong')
    const useCase = new LibraryUseCase(new InMemoryWorkRepository(db), new InMemoryWorldRepository(db), new InMemoryFeedbackRepository(db), interests, records)
    expect((await useCase.getContinueReading()).map((r) => r.work.id)).toEqual(['guunmong', 'starlight'])
    expect((await useCase.getLikedWorks()).map((w) => w.id)).toEqual(['hong'])

    vi.spyOn(records, 'list').mockRejectedValueOnce(new Error('기록 실패'))
    expect((await useCase.getLikedWorks()).map((w) => w.id)).toEqual(['hong'])
    await expect(useCase.getContinueReading()).rejects.toThrow('기록 실패')

    vi.spyOn(interests, 'list').mockRejectedValueOnce(new Error('관심 실패'))
    expect((await useCase.getContinueReading()).map((r) => r.work.id)).toEqual(['guunmong', 'starlight'])
    await expect(useCase.getLikedWorks()).rejects.toThrow('관심 실패')
  })

  it('재검토·데모 작품·대기 수는 서로의 저장소를 기다리지 않는다', async () => {
    const db = createFixtureDb()
    const feedback = new InMemoryFeedbackRepository(db)
    const useCase = new LibraryUseCase(new InMemoryWorkRepository(db), new InMemoryWorldRepository(db), feedback, new InMemoryWorkInterestRepository(), new InMemoryReadingRecordRepository(db))
    expect((await useCase.getDemoWorks()).some((row) => row.work.id === 'starlight')).toBe(true)
    expect(await useCase.getAppeals()).toEqual([])

    const review = vi.spyOn(feedback, 'listReview')
    const inbox = vi.spyOn(feedback, 'listInbox')
    await useCase.getDemoWorks()
    expect(review).not.toHaveBeenCalled()
    expect(inbox).not.toHaveBeenCalled()
    await useCase.getAppeals()
    expect(inbox).not.toHaveBeenCalled()
    expect(review).toHaveBeenCalledTimes(1)
    await useCase.pending()
    expect(review).toHaveBeenCalledTimes(1)
    expect(inbox).toHaveBeenCalledTimes(1)
  })
})
