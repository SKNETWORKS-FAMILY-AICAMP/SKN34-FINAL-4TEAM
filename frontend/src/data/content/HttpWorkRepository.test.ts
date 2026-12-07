import { describe, expect, it, vi } from 'vitest'
import * as auth from '../api/auth'
import { HttpWorkRepository } from './HttpWorkRepository'
import { HttpEpisodeRepository, type ReadingWorkRecord } from './HttpEpisodeRepository'
import { ForkUseCase } from '../../domain/usecases/ForkUseCase'
import { epsOf, isMine } from '../../domain/entities/work'

const record = (extra: Partial<ReadingWorkRecord> = {}): ReadingWorkRecord => ({
  id: 'work-uuid', slug: 'old-slug', title: '원고', summary: '소개', visibility: 'public', authorName: '나', ownerId: 'other-member',
  revision: 2, theme: 'star', hook: '', hanja: null, hero: null, heroBg: null, genres: ['판타지'], hashtags: ['서약'], views: 0, likes: 4,
  allowFork: true, allowForkPublication: true, forkableEpisodes: [2], source: null, episodes: [
    { number: 1, version: 1, versionId: 'v1', title: '하나', body: '첫 문단\n\n둘째 문단', inherited: false },
    { number: 2, version: 1, versionId: 'v2', title: '둘', body: '셋째 문단', inherited: false },
  ], ...extra,
})
const setup = (rows = [record()], owned: ReadingWorkRecord[] = [], loggedIn = false) => {
  const api = { readingList: vi.fn(async (mine: boolean) => mine ? owned : rows),
    readingWorld: vi.fn(async () => ({ workId: 'work-uuid', episode: 1, documents: [] })),
    readingWorldCards: vi.fn(async () => ({ workId: 'work-uuid', worldId: null, upto: 0, cards: [] })),
    fork: vi.fn(async () => ({ id: 'created-server-uuid' })), writingList: vi.fn(async () => []),
    readingOne: vi.fn(async (id: string) => record({ id, visibility: 'private' })),
  }
  return { api, repository: new HttpWorkRepository(api as unknown as HttpEpisodeRepository, () => loggedIn) }
}

describe('canonical WorkRepository', () => {
  it('uses server UUID, paragraphs and ownership; never author nickname or fabricated counters', async () => {
    const { repository } = setup()
    const [work] = await repository.listWorks()
    expect(work.id).toBe('work-uuid')
    expect(work.slug).toBe('old-slug')
    expect(work.eps[0].p).toEqual(['첫 문단', '둘째 문단'])
    expect(isMine(work)).toBe(false)
    // 좋아요 수는 서버 값이지만 댓글 수·갱신 시각은 서버에 없으니 지표 전체를 "지원"으로 표시하지 않는다.
    expect(work.likes).toBe(4)
    expect(work.statisticsSupported).toBe(false)
    expect(work.forkEps).toEqual([2])
    expect(work.wiki?.docs).toEqual([])
  })
  it('본문 없는 목록에서도 회차 제목·번호와 공백 제외 글자 수를 유지한다', async () => {
    const source = record()
    const episodes = source.episodes.map((e, i) => ({ ...e, body: '', authorNote: '', characterCount: i + 3 }))
    const { repository } = setup([record({ episodes })])
    const [work] = await repository.listWorks()
    expect(epsOf(work).map(e => [e.t, e.characterCount])).toEqual([['하나', 3], ['둘', 4]])
    expect(epsOf(work).map(e => e.p.join(''))).toEqual(['', ''])
  })
  it('carries only whether a world is linked (worldLinked) so the Fork button can be locked; a missing value stays unknown', async () => {
    const { repository } = setup([record({ id: 'linked', worldLinked: true }), record({ id: 'unlinked', worldLinked: false }), record({ id: 'unknown' })])
    expect((await repository.listWorks()).map((w) => [w.id, w.worldLinked])).toEqual([['linked', true], ['unlinked', false], ['unknown', undefined]])
  })
  it('owner rows get the public cover address too when public and hasCover; a private one keeps the default cover (#1096)', async () => {
    const mine = { ownerId: 'verified-member', hasCover: true }
    const { repository } = setup([], [record({ id: 'mine-public', ...mine }), record({ id: 'mine-private', visibility: 'private', ...mine })], true)
    expect(Object.fromEntries((await repository.listWorks()).map((w) => [w.id, w.coverImg]))).toEqual({ 'mine-public': '/api/v1/public/works/mine-public/cover/content', 'mine-private': undefined })
  })
  it('merges only verified owned API records and propagates failures without a fixture fallback', async () => {
    const { api, repository } = setup([record()], [record({ ownerId: 'verified-member' })], true)
    expect((await repository.listWorks()).filter(isMine)).toHaveLength(1)
    api.readingList.mockRejectedValueOnce(new Error('offline'))
    await expect(repository.listWorks()).rejects.toThrow('offline')
  })
  it('summary 초안은 빈 본문 대신 그 회차만 읽어 문단을 만든다', async () => {
    const lite = { number: 2, lite: true, hasDraft: true, inherited: false, draft: { title: '둘', body: '', revision: 3, authorNote: '' } }
    const full = { ...lite, lite: undefined, draft: { title: '둘', body: '가\n\n나', revision: 3, authorNote: '' } }
    const api = { writingList: vi.fn(async () => [lite]), writingEpisode: vi.fn(async () => full) }
    const repository = new HttpWorkRepository(api as unknown as HttpEpisodeRepository, () => false)
    const draft = await repository.getDraft('work-uuid')
    expect(api.writingList).toHaveBeenCalledWith('work-uuid', undefined, 'summary')
    expect(api.writingEpisode).toHaveBeenCalledWith('work-uuid', 2)
    expect(draft?.paras).toEqual(['가', '나'])
  })
  it('reads one work by id (운영자가 남의 비공개 작품을 열 때) without marking it mine', async () => {
    const { api, repository } = setup([], [], true)
    const work = await repository.readWork('private-uuid')
    expect(api.readingOne).toHaveBeenCalledWith('private-uuid')
    expect(work?.id).toBe('private-uuid')
    expect(isMine(work!)).toBe(false)
  })
  it('splits inherited prefix exactly once and preserves version IDs', async () => {
    const { repository } = setup([record({ source: { workId: 'parent-uuid', title: '부모', episode: 1, version: 1, direction: '분기' },
      episodes: record().episodes.map((e, i) => ({ ...e, inherited: i === 0 })) })])
    const [work] = await repository.listWorks()
    expect(work.snap?.eps).toHaveLength(1)
    expect(work.eps).toHaveLength(1)
    expect(epsOf(work)).toHaveLength(2)
    expect(epsOf(work)[0].versionId).toBe('v1')
  })
  it('requests an episode-scoped wiki and fails rather than saving unsupported aggregate writes', async () => {
    const { api, repository } = setup()
    const [work] = await repository.listWorks()
    await repository.readWorld(work, 1)
    expect(api.readingWorld).toHaveBeenCalledWith('work-uuid', 1)
    await expect(repository.saveWork(work)).rejects.toThrow('정본 집필실')
    await expect(repository.saveDraft('work-uuid', {} as never)).rejects.toThrow('정본 집필실')
    await expect(repository.deleteDraft('work-uuid')).rejects.toThrow('정본 집필실')
  })
  it('parses the real public transport and preserves scoped rich wiki fields without new history claims', async () => {
    const document = { id:'logical-char',versionId:'wiki-version',category:'char',name:'인물',body:'원문',aliases:['별칭'],tags:['태그'],
      properties:[{name:'설명',value:'공개 설명'},{name:'상태',value:'공개 상태'}],color:'#123456',image:null,episode:null,line:null,
      participants:[],knowledge:[{text:'공개 지식',knownAt:1,publicAt:2}],links:[{to:'logical-world',kind:'소속'}] }
    const world = { workId:'work-uuid',episode:2,documents:[document] }
    const fetcher=vi.fn(async (path:RequestInfo | URL) => Response.json(String(path).includes('/world?') ? world : [record()]))
    const repository=new HttpWorkRepository(new HttpEpisodeRepository(fetcher),()=>false)
    const [work]=await repository.listWorks()
    const scoped=await repository.readWorld(work,2)
    expect(fetcher).toHaveBeenLastCalledWith('/api/v1/public/works/work-uuid/world?episode=2',expect.objectContaining({method:'GET'}))
    expect(scoped.cast).toEqual([{n:'인물',c:'#123456',d:'공개 설명',st:'공개 상태',knowledge:document.knowledge}])
    expect(scoped.wiki?.docs[0]).toMatchObject({id:'logical-char',t:'인물',body:'원문',alias:['별칭'],props:{설명:'공개 설명',상태:'공개 상태'},knowledge:document.knowledge,links:[{to:'logical-world',k:'소속'}]})
    await expect(repository.readWorld(work,1)).rejects.toThrow('기준 회차')
    world.workId='another-work'
    await expect(repository.readWorld(work,2)).rejects.toThrow('작품')
  })
  it.each([true, false])('preserves the public Fork publication policy (%s) in the creation form', async (allowForkPublication) => {
    const fetcher = vi.fn(async (path: RequestInfo | URL) => Response.json(String(path).endsWith('/world-cards?upto=2')
      ? { workId: 'work-uuid', worldId: 'world-uuid', upto: 2, cards: [] }
      : [record({ allowForkPublication })]))
    const repository = new HttpWorkRepository(new HttpEpisodeRepository(fetcher), () => false)
    const outline = await new ForkUseCase(repository).forkOutline('work-uuid', 2)
    expect(outline?.work.allowForkPublication).toBe(allowForkPublication)
  })
  it('keeps the source title and deleted flag from the transport so a deleted original is shown as deleted', async () => {
    const forked = record({ source: { workId: 'parent-uuid', title: '부모', episode: 1, version: 1, direction: '분기', deleted: true },
      episodes: record().episodes.map((e, i) => ({ ...e, inherited: i === 0, body: i === 0 ? '' : e.body })) })
    const repository = new HttpWorkRepository(new HttpEpisodeRepository(vi.fn(async () => Response.json([forked]))), () => false)
    const [work] = await repository.listWorks()
    expect(work.parentTitle).toBe('부모')
    expect(work.parentDeleted).toBe(true)
  })
  it('rejects malformed canonical transport instead of silently dropping required ownership metadata', async () => {
    const fetcher=vi.fn(async () => Response.json([record({ownerId:''})]))
    const repository=new HttpWorkRepository(new HttpEpisodeRepository(fetcher),()=>false)
    await expect(repository.listWorks()).rejects.toThrow('서버 응답 형식')
  })
  it('returns only the server-created Fork identity, not a local generated work', async () => {
    const { api, repository } = setup()
    expect(await repository.createFork('work-uuid', 2, '분기 제목', '분기 방향')).toEqual({ id: 'created-server-uuid' })
    expect(api.fork).toHaveBeenCalledWith('work-uuid', 2, '분기 제목', '분기 방향')
  })
  it('포크 생성의 중복 거절은 삭제한 포크 때문인 안내로 바꾸고 다른 거절은 서버 문구 그대로 둔다 (#605)', async () => {
    const { api, repository } = setup()
    api.fork.mockRejectedValueOnce(new Error('이미 만든 분기 작품이 있어요.'))
    await expect(repository.createFork('work-uuid', 2, '분기 제목', '분기 방향')).rejects.toThrow('이 원작에서 만든 포크를 삭제한 적이 있어 다시 만들 수 없어요.')
    api.fork.mockRejectedValueOnce(new Error('이 회차에서는 분기할 수 없어요.'))
    await expect(repository.createFork('work-uuid', 2, '분기 제목', '분기 방향')).rejects.toThrow('이 회차에서는 분기할 수 없어요.')
  })
})


it('공개 중단된 중간 회차의 자리를 보존하고 뒤 회차 번호를 바꾸지 않는다', async () => {
  const {repository}=setup([record({episodes:[{number:3,version:1,versionId:'v3',title:'3화',body:'공개 본문',inherited:false}]})])
  const [work]=await repository.listWorks()
  expect(epsOf(work)).toHaveLength(3)
  expect(epsOf(work)[0]).toMatchObject({hidden:true,p:[]})
  expect(epsOf(work)[1]).toMatchObject({hidden:true,p:[]})
  expect(epsOf(work)[2].t).toBe('3화')
})


it('공개 중단된 회차는 공개 세계관 조회를 요청하지 않는다',async()=>{
  const {repository,api}=setup([record({episodes:[{number:2,version:1,versionId:'v2',title:'2화',body:'본문',inherited:false}]})])
  const [work]=await repository.listWorks()
  await repository.readWorld(work,1)
  expect(api.readingWorld).not.toHaveBeenCalled()
})


it('preserves published author notes through HTTP and inherited Fork reading', async () => {
  const row = record({ source: {workId:'parent',title:'원작',episode:1,version:1,direction:'',deleted:true},
    episodes: [{...record().episodes[0], inherited:true, authorNote:'원작 후기'}] })
  const api = new HttpEpisodeRepository(vi.fn(async () => Response.json([row])))
  const repository = new HttpWorkRepository(api, () => false)
  const [work] = await repository.listWorks()
  expect(work.parentDeleted).toBe(true)
  expect(epsOf(work)[0].authorNote).toBe('원작 후기')
})

it('uses the server allowlist and reports the actual preview basis when the selected episode is no longer allowed', async () => {
  const { api, repository } = setup([record({
    forkableEpisodes: [3],
    episodes: [{ number: 3, version: 1, versionId: 'v3', title: '3화', body: '본문', inherited: false }],
  })])
  api.readingWorld.mockResolvedValue({ workId: 'work-uuid', episode: 3, documents: [] })
  const forks = new ForkUseCase(repository)
  const outline = await forks.forkOutline('work-uuid', 1)
  expect(outline?.forkList).toEqual([3])
  expect(outline?.basisEpisode).toBe(3)
  await forks.forkPreview(outline!.work, outline!.basisEpisode!)
  expect(api.readingWorld).toHaveBeenCalledWith('work-uuid', 3)
})

it('포크 미리보기: 연결된 세계관이면 기준 회차의 독자 설정 위키 카드를 읽고 레거시 공개 설정집은 요청하지 않는다 (#559)', async () => {
  const card = (id: string, title: string, cardType: string, revealFromEpisode: number) => ({ id, title, text: title, cardType, aliases: [], tags: [], revealFromEpisode, imageId: null })
  const served = { workId: 'work-uuid', worldId: crypto.randomUUID(), upto: 2, cards: [card('c1', '리안', 'character', 1), card('c2', '봉인', 'rule', 2)] }
  const fetcher = vi.fn(async (path: RequestInfo | URL) => Response.json(String(path).includes('/world-cards') ? served : [record()]))
  const forks = new ForkUseCase(new HttpWorkRepository(new HttpEpisodeRepository(fetcher), () => false))
  const outline = await forks.forkOutline('work-uuid', 2)
  const work = await forks.forkPreview(outline!.work, 2)
  const urls = fetcher.mock.calls.map(([path]) => String(path))
  expect(urls).toContain('/api/v1/public/works/work-uuid/world-cards?upto=2')
  expect(urls.some((url) => url.includes('/world?'))).toBe(false)
  expect(work.rules).toEqual(['봉인'])
  expect(work.cast.map((c) => c.n)).toEqual(['리안'])
})

describe('연결된 세계관의 독자 공개 카드 (DEC-46)', () => {
  const [worldId, rian, tower, link, towerImage] = Array.from({ length: 5 }, () => crypto.randomUUID())
  const cards = [
    { id: rian, title: '리안', text: '## 성격\n끈질기다', cardType: 'character', aliases: ['견습 서약사'], tags: ['주인공'], revealFromEpisode: 1, imageId: null },
    { id: tower, title: '별빛 탑', text: '봉인을 지키는 탑.', cardType: 'location', aliases: [], tags: [], revealFromEpisode: 2, imageId: towerImage },
  ]
  const served = (extra: object = {}) => ({ workId: 'work-uuid', worldId, upto: 2, cards, ...extra })
  /** 호출마다 새 Response를 준다(같은 Response는 한 번만 읽힌다). */
  const repositoryOf = (body: unknown, status = 200) => {
    const fetcher = vi.fn(async () => Response.json(body, { status }))
    return { fetcher, repository: new HttpWorkRepository(new HttpEpisodeRepository(fetcher), () => false) }
  }

  it('기준 회차를 붙여 Bearer 없이 읽고 카드만 돌려준다', async () => {
    const body = { workId: 'work-uuid', worldId, upto: 2, cards }
    const { fetcher, repository } = repositoryOf(body)
    expect(await repository.readWorldCards('work-uuid', 2)).toEqual(body)
    const [url, init] = fetcher.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/v1/public/works/work-uuid/world-cards?upto=2')
    expect(init.method).toBe('GET')
    expect(init.headers).not.toHaveProperty('Authorization')
  })

  it('카드 관계는 별도 경로에서 읽고 방향·본문·극성·이력을 보존한다', async () => {
    const relationship = { id: link, sourceCardId: rian, targetCardId: tower, label: '관계', category: 'emotional', direction: 'directed', body: '원문\n근거', polarity: 'denied',
      history: [{ episode: 1, label: '경계', body: '' }, { episode: 3, label: '보호', body: '지킨다' }] }
    const { fetcher, repository } = repositoryOf({ relationships: [relationship], relationshipStatus: 'current' })
    expect(await repository.readWorldCardRelationships('work-uuid', rian, 2)).toEqual({ relationships: [relationship], relationshipStatus: 'current' })
    expect(fetcher).toHaveBeenCalledWith(`/api/v1/public/works/work-uuid/world-cards/${rian}/relationships?upto=2`, expect.anything())
    for (const invalid of [{ ...relationship, category: 'other' }, { ...relationship, history: [{ episode: 0, label: '경계', body: '' }] }]) {
      await expect(repositoryOf({ relationships: [invalid], relationshipStatus: 'current' }).repository.readWorldCardRelationships('work-uuid', rian)).rejects.toThrow('서버 응답 형식')
    }
  })


  it('카드의 imageId는 서버가 준 대로(없으면 null) 읽고, 문자열이 아니면 빈 위키로 바꾸지 않고 실패한다', async () => {
    const [first, second] = cards
    const { imageId: _kept, ...withoutField } = second // 필드가 없던 옛 응답
    expect((await repositoryOf(served({ cards: [first, withoutField] })).repository.readWorldCards('work-uuid')).cards.map((card) => card.imageId)).toEqual([null, null])
    expect((await repositoryOf(served()).repository.readWorldCards('work-uuid')).cards.map((card) => card.imageId)).toEqual([null, towerImage])
    await expect(repositoryOf(served({ cards: [{ ...first, imageId: 3 }] })).repository.readWorldCards('work-uuid')).rejects.toThrow('서버 응답 형식')
  })

  it('기준 회차가 없으면 upto 없이 읽고 카드만 돌려준다', async () => {
    const body = { workId: 'work-uuid', worldId, upto: 2, cards }
    const { fetcher, repository } = repositoryOf(body)
    expect(await repository.readWorldCards('work-uuid')).toEqual(body)
    expect(fetcher.mock.calls[0]).toEqual(['/api/v1/public/works/work-uuid/world-cards', expect.anything()])
  })

  it('연결된 세계관이 없는 작품과 관계 조회 실패를 구분해 돌려준다', async () => {
    const unlinked = { workId: 'work-uuid', worldId: null, upto: 0, cards: [] }
    expect(await repositoryOf(unlinked).repository.readWorldCards('work-uuid')).toEqual(unlinked)
    expect(await repositoryOf({ relationships: [], relationshipStatus: 'unavailable' }).repository.readWorldCardRelationships('work-uuid', rian))
      .toEqual({ relationships: [], relationshipStatus: 'unavailable' })
  })

  it('운영자가 추가한 카드 카테고리 코드는 기본 8종이 아니어도 그대로 읽는다(운영자 콘텐츠 관리 결정 E)', async () => {
    const read = await repositoryOf(served({ cards: [{ ...cards[0], cardType: 'category-09' }] })).repository.readWorldCards('work-uuid')
    expect(read.cards[0].cardType).toBe('category-09')
  })

  it('다른 작품의 응답·빈 카드 유형·없는 작품(404)은 빈 위키로 바꾸지 않고 실패한다', async () => {
    await expect(repositoryOf(served({ workId: 'another-work' })).repository.readWorldCards('work-uuid')).rejects.toThrow('작품')
    await expect(repositoryOf(served({ cards: [{ ...cards[0], cardType: '' }] })).repository.readWorldCards('work-uuid')).rejects.toThrow('서버 응답 형식')
    await expect(repositoryOf({ detail: '작품을 찾을 수 없어요.' }, 404).repository.readWorldCards('work-uuid')).rejects.toThrow('작품을 찾을 수 없어요.')
  })
})

describe('작품 목록 진행 중 요청과 공개 1건', () => {
  it('같은 로그인에서 동시에 두 번 물으면 fetch는 한 번이고, 끝나면 다시 묻고, 로그인이 바뀌면 공유하지 않는다', async () => {
    let version = 1
    vi.spyOn(auth, 'authVersion').mockImplementation(() => version)
    vi.spyOn(auth, 'assertAuthVersion').mockImplementation((current) => { if (current !== version) throw new Error('Request cancelled') })
    let release!: (rows: ReadingWorkRecord[]) => void
    const first = new Promise<ReadingWorkRecord[]>((resolve) => { release = resolve })
    const readingList = vi.fn(() => first)
    const repository = new HttpWorkRepository({ readingList } as unknown as HttpEpisodeRepository, () => false)
    const pending = [repository.listWorks(), repository.listWorks()]
    expect(readingList).toHaveBeenCalledTimes(1)
    release([record()])
    await expect(Promise.all(pending)).resolves.toHaveLength(2)
    readingList.mockResolvedValue([record({ id: 'next' })])
    await expect(repository.listWorks()).resolves.toMatchObject([{ id: 'next' }])
    expect(readingList).toHaveBeenCalledTimes(2)
    readingList.mockRejectedValueOnce(new Error('offline'))
    await expect(repository.listWorks()).rejects.toThrow('offline')
    readingList.mockResolvedValue([record()])
    await expect(repository.listWorks()).resolves.toHaveLength(1)
    let releaseOther!: (rows: ReadingWorkRecord[]) => void
    const second = new Promise<ReadingWorkRecord[]>((resolve) => { releaseOther = resolve })
    readingList.mockImplementation(() => second)
    const shared = repository.listWorks()
    version = 2
    const switched = repository.listWorks()
    expect(readingList).toHaveBeenCalledTimes(6)
    releaseOther([record({ id: 'after-login' })])
    await expect(shared).rejects.toThrow('Request cancelled')
    await expect(switched).resolves.toMatchObject([{ id: 'after-login' }])
    vi.restoreAllMocks()
  })

  it('공개 작품 1건은 목록과 같은 모양으로 읽고, 없거나 비공개(404)면 undefined, 그 밖은 던진다', async () => {
    const fetcher = vi.fn(async () => Response.json(record()))
    const repository = new HttpWorkRepository(new HttpEpisodeRepository(fetcher), () => false)
    const work = await repository.readPublicWork('work-uuid')
    expect(fetcher).toHaveBeenCalledWith('/api/v1/public/works/work-uuid?view=summary', expect.objectContaining({ method: 'GET' }))
    expect(work?.id).toBe('work-uuid')
    expect(isMine(work!)).toBe(false)
    vi.spyOn(auth, 'authenticatedUserId').mockReturnValue('member-1')
    fetcher.mockResolvedValueOnce(Response.json(record({ ownerId: 'member-1' })))
    expect(isMine((await repository.readPublicWork('work-uuid'))!)).toBe(true)
    fetcher.mockResolvedValueOnce(Response.json({ detail: '작품을 찾을 수 없어요.' }, { status: 404 }))
    await expect(repository.readPublicWork('missing')).resolves.toBeUndefined()
    fetcher.mockResolvedValueOnce(new Response(null, { status: 404 }))
    await expect(repository.readPublicWork('missing')).resolves.toBeUndefined()
    fetcher.mockResolvedValueOnce(Response.json({ detail: '서버 오류' }, { status: 500 }))
    await expect(repository.readPublicWork('work-uuid')).rejects.toThrow('서버 오류')
    vi.restoreAllMocks()
  })

  it('동시에 같은 공개 상세를 읽는 화면 구획은 요청 한 번을 공유한다', async () => {
    let release!: (row: ReadingWorkRecord) => void
    const pending = new Promise<ReadingWorkRecord>((resolve) => { release = resolve })
    const readingPublic = vi.fn(() => pending)
    const repository = new HttpWorkRepository({ readingPublic } as unknown as HttpEpisodeRepository, () => false)
    const first = repository.readPublicWork('w')
    const second = repository.readPublicWork('w')
    expect(readingPublic).toHaveBeenCalledTimes(1)
    release(record({ id: 'w' }))
    expect(await Promise.all([first, second])).toHaveLength(2)
    await repository.readPublicWork('w')
    expect(readingPublic).toHaveBeenCalledTimes(2)
  })

  it('readEpisode는 signal을 넘기고 응답 뒤 인증 세대를 검사한다', async () => {
    let version = 1
    vi.spyOn(auth, 'authVersion').mockImplementation(() => version)
    vi.spyOn(auth, 'assertAuthVersion').mockImplementation((current) => { if (current !== version) throw new Error('Request cancelled') })
    let releasePublic!: (row: { number: number; version: number; versionId: string; title: string; body: string; inherited: boolean; authorNote: string }) => void
    const publicPending = new Promise<Parameters<typeof releasePublic>[0]>((resolve) => { releasePublic = resolve })
    const readingEpisode = vi.fn((_id: string, _n: number, _signal?: AbortSignal) => publicPending)
    const writingEpisode = vi.fn(async () => ({
      number: 1, inherited: false, hasDraft: true, publishedVersionId: 'v1',
      draft: { title: '초안', body: '', revision: 1, authorNote: '' },
      versions: [{ id: 'v1', episode: 1, title: '하나', body: '소유자 본문', authorNote: '', savedAt: '2026-01-01T00:00:00Z' }],
      checkpoints: [], checkpointStatus: 'none', updatedAt: null,
    }))
    const repository = new HttpWorkRepository({ readingEpisode, writingEpisode } as unknown as HttpEpisodeRepository, () => true)
    const signal = new AbortController().signal
    const publicWork = { id: 'work-uuid', canonical: true as const, private: false, hidden: false, mine: false, parent: undefined, eps: [] } as unknown as Parameters<HttpWorkRepository['readEpisode']>[0]
    const late = repository.readEpisode(publicWork, 1, signal)
    expect(readingEpisode).toHaveBeenCalledWith('work-uuid', 1, signal)
    version = 2
    releasePublic({ number: 1, version: 1, versionId: 'v1', title: '하나', body: '본문', inherited: false, authorNote: '' })
    await expect(late).rejects.toThrow('Request cancelled')
    const mine = { ...publicWork, mine: true }
    await expect(repository.readEpisode(mine, 1, signal)).resolves.toMatchObject({ p: ['소유자 본문'] })
    expect(writingEpisode).toHaveBeenCalledWith('work-uuid', 1, signal)
    vi.restoreAllMocks()
  })
})
