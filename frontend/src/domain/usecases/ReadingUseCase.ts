import type { Work as ContentWork } from '../entities/content'
import { readerBody } from '../entities/feedback'
import { HOME_CHIP_ALL, HOME_CHIP_FORKS, HOME_CHIP_FREE, emojiName, homeChips, type Genre } from '../entities/genre'
import { baseOf, canView, epsOf, forkLabel, forkList, forkOK, forksOf, isMine, isPub, matchW, originals, publicCast, RANKING_TYPES, rankingUsesPeriod, sameAuthorWorks, similarWorks, sorter, tagsOf, visibleEpisode, withTagForks, type RankingKind, type RankingPeriod, type Role, type SearchField, type SearchSort, type Work } from '../entities/work'
import type { GenreRepository } from '../repositories/GenreRepository'
import type { ReadingRecord, ReadingRecordRepository } from '../repositories/ReadingRecordRepository'
import { SessionExpired } from '../repositories/ProfileRepository'
import type { WorkLikeRepository, WorkLikeState } from '../repositories/WorkLikeRepository'
import type { ReadingRepository, WorkRepository } from '../repositories/WorkRepository'
import type { WorkRankingQuery, WorkSearchRepository } from '../repositories/WorkSearchRepository'

/** 서버 검색 목록이 한 번에 받는 개수(계약: size 20). 이만큼 받으면 다음 페이지가 있을 수 있다. */
const SEARCH_PAGE_SIZE = 20
const WORK_UUID = /^[0-9a-f]{8}-[0-9a-f-]{27}$/i

/** 홈 순위 섹션이 서버에 묻는 한 줄. 화면은 줄을 따로 부른다. */
const HOME_LINES = {
  top10: { kind: 'view', period: 'day' },
  rising: { kind: 'rising', period: 'day' },
  fork: { kind: 'latest', type: 'fork' },
  fresh: { kind: 'updated', limit: 5 },
  weekly: { kind: 'popular', period: 'week', limit: 4 },
} as const satisfies Record<string, WorkRankingQuery>
export type HomeLineName = keyof typeof HOME_LINES

/** 홈 칩 중 장르가 아니라 작품 조건으로 거르는 칩. 장르 칩은 공개 장르 목록(`homeChips`)이 정하고 그 장르 이름으로 거른다. */
const CONDITION_CHIPS: Record<string, (w: Work, all: Work[]) => boolean> = {
  [HOME_CHIP_FREE]: (w) => w.tags.includes('free') || !!w.canonical, // 유료 열람이 없어 서버(canonical) 공개 작품은 모두 무료다.
  [HOME_CHIP_FORKS]: (w, all) => forksOf(all, w.id).length > 0,
}

/** 랭킹 범위 탭 t(all·orig·if)에 드는 작품인가 */
const inTab = (t: string) => (w: Work) => t === 'all' || (t === 'orig' ? !w.parent : !!w.parent)
export class ReadingUseCase {
  private readonly workRepository: WorkRepository
  private readonly readingRepository: ReadingRepository
  /** 로그인 회원의 이어 읽기·읽은 회차(서버 독서 기록. 목업은 메모리) */
  private readonly readingRecordRepository: ReadingRecordRepository
  /** 있으면 홈 순위·검색을 서버(Content 공개 API)로 채웁니다. 없으면(목업) 메모리 데모입니다. */
  private readonly workSearchRepository?: WorkSearchRepository
  /** 있으면 서버 작품(canonical)의 좋아요를 Content로 보냅니다. 없으면(목업) 메모리 데모입니다. */
  private readonly workLikeRepository?: WorkLikeRepository
  /** 홈 장르 칩을 채우는 공개 장르 목록(DEC-56). 없으면 장르 칩이 없습니다. */
  private readonly genreRepository?: GenreRepository
  constructor(workRepository: WorkRepository, readingRepository: ReadingRepository, readingRecordRepository: ReadingRecordRepository, workSearchRepository?: WorkSearchRepository, workLikeRepository?: WorkLikeRepository, genreRepository?: GenreRepository) {
    this.workRepository = workRepository
    this.readingRepository = readingRepository
    this.readingRecordRepository = readingRecordRepository
    this.workSearchRepository = workSearchRepository
    this.workLikeRepository = workLikeRepository
    this.genreRepository = genreRepository
  }

  /** 홈 칩 줄: 추천 · 홈에 보이는 장르(공개 장르 목록, 최대 6개) · 무료 · 포크 많은. 장르 목록을 읽지 못하면 장르 없는 줄로 숨기지 않고 던집니다. */
  async homeChips(signal?: AbortSignal) {
    return homeChips((await this.genreRepository?.list(signal)) ?? [])
  }

  /** 이 칩이 장르 칩이면 그 장르(홈에 보이는 공개 장르 중 아이콘 이름이 칩과 같은 것)입니다. 추천·무료·포크 많은 칩은 장르 목록을 읽지 않고, 목록에 없는 칩도 undefined입니다. */
  private async chipGenre(chip: string): Promise<Genre | undefined> {
    if (chip === HOME_CHIP_ALL || Object.hasOwn(CONDITION_CHIPS, chip)) return undefined
    return (await this.genreRepository?.list())?.find((g) => g.featured && emojiName(g) === chip)
  }

  /** 로그인 회원의 서버 독서 기록(최근 순). 비회원은 기록이 없고(서버를 부르지 않음), 읽지 못하면 빈 기록으로 숨기지 않고 던집니다. */
  private memberRecords(role: Role): Promise<ReadingRecord[]> {
    return role ? this.readingRecordRepository.list() : Promise.resolve([])
  }

  /** 홈 순위 한 줄. 서버 저장소가 있으면 그 랭킹만 묻고(작품 목록을 기다리지 않음), 없으면 작품 목록으로 그 줄만 만든다. 실패는 빈 목록으로 숨기지 않고 failed다. */
  async homeLine(line: HomeLineName) {
    const repo = this.workSearchRepository
    if (repo) {
      try {
        const { items, computedAt } = await repo.rankings(HOME_LINES[line])
        return { items, failed: false, computedAt, server: true, ranked: true, parents: {} as Record<string, string> }
      } catch {
        return { items: [] as Work[], failed: true, computedAt: null, server: true, ranked: true, parents: {} as Record<string, string> }
      }
    }
    const works = await this.workRepository.listWorks()
    const pub = works.filter(isPub)
    const origs = originals(works).filter(isPub)
    const items = {
      top10: pub.slice().sort(sorter('pop')).slice(0, 10),
      rising: origs.slice().sort(sorter('view')),
      fork: pub.filter((w) => w.parent).sort(sorter('new')),
      fresh: pub.slice().sort(sorter('new')).slice(0, 5),
      weekly: origs.slice(0, 4),
    }[line]
    return { items, failed: false, computedAt: null, server: false, ranked: !pub.some((w) => w.statisticsSupported === false), parents: this.parentTitles(works) }
  }

  /** 홈에서 작품 목록이 필요한 구획(추천 캐러셀·오늘의 발견·빈 목록). 순위는 묻지 않는다. */
  async homeCatalog() {
    const works = await this.workRepository.listWorks()
    const pub = works.filter(isPub)
    const noStats = pub.some((w) => w.statisticsSupported === false)
    return {
      empty: works.length === 0,
      originals: originals(works).filter(isPub),
      discover: (noStats ? pub.slice() : pub.slice().sort(sorter('new'))).reverse(),
      forkSources: this.forkSources(works),
      ranked: !noStats,
    }
  }

  /** 이어 읽기 한 건. 비회원은 기록을 묻지 않는다. 순위·세계관 목록은 기다리지 않는다. */
  async homeContinue(role: Role) {
    if (!role) return null
    const [works, records] = await Promise.all([this.workRepository.listWorks(), this.memberRecords(role)])
    return records.flatMap((r) => {
      const w = works.find((x) => x.id === r.workId)
      const e = w && isPub(w) && epsOf(w)[r.lastEpisode - 1]
      return w && e && visibleEpisode(w, e, role) ? [{ work: w, episode: r.lastEpisode }] : []
    })[0] ?? null
  }

  /** 홈 포크 링을 본 기록. 포크 구획만 기다린다. */
  async homeSeen() {
    return (await this.readingRepository.getProgress()).seen
  }

  /**
   * 칩 필터 결과. 추천은 null(홈 구획을 보여 주고 검색·목록을 부르지 않음).
   * 서버 장르 칩은 검색과, 카드의 포크 출처를 붙이는 작품 목록만 기다린다. 순위는 묻지 않는다.
   */
  async homeFilter(chip: string) {
    const genre = await this.chipGenre(chip)
    if (!genre && !Object.hasOwn(CONDITION_CHIPS, chip)) return null
    const repo = this.workSearchRepository
    if (repo && genre) {
      const [found, works] = await Promise.all([repo.search({ q: genre.name, f: 'genre', sort: 'like' }), this.workRepository.listWorks()])
      return { works: found, forkSources: this.forkSources(works) }
    }
    const works = await this.workRepository.listWorks()
    const pub = works.filter(isPub)
    const filter = genre ? (w: Work) => w.genre.includes(genre.name) : CONDITION_CHIPS[chip]
    return { works: pub.filter((w) => filter(w, works)), forkSources: this.forkSources(works) }
  }

  /** 공개 작품의 포크 카드가 쓸 원작 제목·기준 회차. 원작이 공개 목록에 있고 기준 회차가 있을 때만. */
  private forkSources(works: Work[]) {
    const pub = works.filter(isPub)
    const forkSources: Record<string, { title: string; episode: number }> = {}
    // ponytail: 소수 작품의 메모리 데모용 중첩 순회; 서버 목록으로 확장할 때 저장소 조회로 대체합니다.
    for (const w of pub) {
      const parent = pub.find((p) => p.id === w.parent)
      if (parent && w.forkAt) forkSources[w.id] = { title: parent.title, episode: w.forkAt }
    }
    return forkSources
  }

  /** 순위 줄의 포크 카드가 원작 제목을 찾는 표. 서버 랭킹 작품은 parentTitle을 이미 갖고 있어 빈 표다. */
  private parentTitles(works: Work[]) {
    const titles: Record<string, string> = {}
    for (const w of works) if (w.parent) {
      const title = works.find((p) => p.id === w.parent)?.title
      if (title) titles[w.id] = title
    }
    return titles
  }

  markSeen(workId: string) {
    return this.readingRepository.markSeen(workId)
  }

  /**
   * 공개 열람 화면이 여는 작품의 조회를 기록합니다. 화면이 전체 회차를 한 번에 보여 주므로 긴 작품이 24시간 랭킹을
   * 부풀리지 않게 상속이 아닌 첫 발행 회차 1건만 보냅니다(서버가 회원·회차·하루 1회로 거르니 작품당 회원 하루 1회 효과).
   * 상속 회차는 원작의 것이라 제외하고, 실패는 읽기를 막지 않으므로 삼킵니다.
   */
  async recordViews(work: Pick<ContentWork, 'id' | 'readOnly' | 'episodes'>) {
    const repo = this.workSearchRepository
    const first = work.episodes.find((e) => !e.inherited)
    if (!repo || !work.readOnly || !first) return
    await repo.recordView(work.id, first.number).catch(() => {})
  }

  /**
   * 소설 상세 회차 목록의 누적 조회 수(공개 상세 응답에서만 옴). 공개 서버 작품이 아니거나 검색 저장소가 없는 목업이면 요청 없이 undefined이고,
   * 읽지 못하면 0회로 숨기지 않고 던지므로 화면이 수를 감춘다.
   */
  async episodeViews(work: Work, signal?: AbortSignal) {
    return work.canonical && isPub(work) ? this.workSearchRepository?.episodeViews(work.id, signal) : undefined
  }

  /**
   * 작품 관리 개요의 독자 지표: 공개 상세의 좋아요 수와 회차별 누적 회원 조회 수의 합계. 공개 작품이 아니면(null) 집계가 없고, 저장소가 없는 데모도 null이다.
   * 읽지 못하면 0으로 채우지 않고 던진다(화면이 구획 안에서 실패를 알린다).
   * ponytail: 같은 GET /public/works/{id}를 좋아요·조회로 두 번 읽는다. 느려지면 공개 상세 한 번에 둘을 받는 저장소 메서드로 합친다.
   */
  async readerStats(workId: string, signal?: AbortSignal): Promise<{ likes: number; views: number } | null> {
    if (!this.workLikeRepository || !this.workSearchRepository) return null
    const like = await this.workLikeRepository.read(workId)
    if (!like) return null
    const views = await this.workSearchRepository.episodeViews(workId, signal)
    return { likes: like.likes, views: Object.values(views).reduce((sum, n) => sum + n, 0) }
  }

  /** 운영자 열람 모드 판정용: ID로 읽은 작품의 소유자 회원 ID. ID로 읽는 저장소가 아니면(데모) null이다. */
  async ownerOf(id: string) { return (await this.workRepository.readWork?.(id))?.owner ?? null }

  private async load(id: string, role: Role = null) {
    const [found, worlds, progress] = await Promise.all([this.findWork(id, role), this.workRepository.listWorlds(), this.readingRepository.getProgress()])
    return { ...found, worlds, progress }
  }

  /**
   * 작품 한 건을 고른다. `fast`면 UUID이고 readPublicWork가 있을 때 공개 1건을 먼저 읽는다.
   * 찾았으면 그 응답으로 본문을 그린다(목록은 포크·원작 구획이 따로 읽는다).
   * 없으면(404) 비공개 소유 작품을 찾기 위해 목록으로 간다.
   * 데모·슬러그는 1건을 부르지 않는다. 운영자만 목록에 없는 UUID를 readWork로 연다.
   * fast가 아니면(묶음 getWork) 늘 목록 경로다.
   */
  private findWork(id: string, role: Role, fast: true): Promise<{ works: Work[] | null; w: Work | undefined }>
  private findWork(id: string, role: Role, fast?: false): Promise<{ works: Work[]; w: Work | undefined }>
  private async findWork(id: string, role: Role, fast = false): Promise<{ works: Work[] | null; w: Work | undefined }> {
    if (fast && this.workRepository.readPublicWork && WORK_UUID.test(id)) {
      const one = await this.workRepository.readPublicWork(id)
      // 소유자는 공개 요약(미발행 회차 없음·원작 삭제 Fork 빈 상속 본문) 대신 소유자 목록 경로로 연다.
      if (one && !isMine(one)) return { works: null, w: one }
    }
    const works = await this.workRepository.listWorks()
    const listed = works.find((x) => x.id === id || x.slug === id)
    const w = listed ?? (role === 'admin' && WORK_UUID.test(id) ? await this.workRepository.readWork?.(id) : undefined)
    return { works, w }
  }

  /** 소설 상세 회차 본문 검색용. 요약이 아닌 공개 상세를 한 번 받는다. */
  publicWorkWithBodies(id: string, signal?: AbortSignal): Promise<Work | undefined> {
    return this.workRepository.readPublicWork?.(id, signal, false) ?? Promise.resolve(undefined)
  }

  /** 작품 상세·위키의 본문. 공개 1건이 있으면 목록을 기다리지 않는다. 그때 forks는 null이고 목록 구획이 따로 채운다. */
  async workBody(id: string, role: Role, upto?: number) {
    const { works, w: loaded } = await this.findWork(id, role, true)
    if (!canView(loaded, role)) return null
    const last = epsOf(loaded).length
    const n = upto && upto >= 1 ? Math.min(Math.floor(upto), last) : last
    const parent = works?.find((x) => x.id === loaded.parent)
    const sourceTitle = parent?.title.trim() || loaded.parentTitle?.trim()
    let summary = loaded.summary?.trim() ? loaded.summary : null
    if (summary === null && loaded.parent && sourceTitle && loaded.forkAt != null && Number.isInteger(loaded.forkAt) && loaded.forkAt > 0) {
      summary = `원작 「${sourceTitle}」의 ${loaded.forkAt}화 이후, 다른 길로 간 포크 소설.`
    }
    const forks = works ? forksOf(works, loaded.id) : null
    return { work: loaded, summary, upto: n, parent, visible: epsOf(loaded).map((e, i) => [e, i] as const).filter(([e]) => visibleEpisode(loaded, e, role)), forks, topForks: forks ? forks.slice().sort(sorter('pop')) : null }
  }

  /** 작품 상세의 포크 허용 회차. 세계관 목록이 필요해 본문과 따로 읽는다. */
  async workForks(id: string, role: Role = null) {
    const [{ w }, worlds] = await Promise.all([this.findWork(id, role, true), this.workRepository.listWorlds()])
    if (!canView(w, role)) return null
    return { forkList: forkList(w, worlds) }
  }

  /** 본문을 공개 1건으로 그린 뒤의 원작·포크 목록. 작품 목록만 읽는다. */
  async workRelations(id: string) {
    const works = await this.workRepository.listWorks()
    const work = works.find((w) => w.id === id)
    const forks = forksOf(works, id)
    return { parent: works.find((x) => x.id === work?.parent), forks, topForks: forks.slice().sort(sorter('pop')) }
  }

  /** 읽은 회차. 비회원은 기록을 묻지 않는다. */
  async workReads(id: string, role: Role) {
    const record = (await this.memberRecords(role)).find((r) => r.workId === id)
    return { last: record?.lastEpisode, read: record?.readEpisodes ?? [] }
  }

  /** 좋아요 상태. 본문과 따로 읽는다. */
  async workLike(work: Pick<Work, 'id' | 'likes' | 'canonical'>, role: Role) {
    const progress = await this.readingRepository.getProgress()
    return this.likeStateOf(work, role, !!progress.liked[work.id])
  }

  /** 설정 위키 본문. 작품 한 건과 그 회차까지의 세계관만 읽고 진행·포크 목록은 기다리지 않는다. */
  async wikiWork(id: string, role: Role, upto?: number) {
    const body = await this.workBody(id, role, upto)
    if (!body) return null
    return { ...body, work: await this.workRepository.readWorld(body.work, body.upto) }
  }

  /** 회차 본문. 세계관 목록·설정집·포크 카드는 기다리지 않는다. */
  async episodeBody(id: string, at: number, role: Role) {
    const { w: loaded } = await this.findWork(id, role, true)
    if (!canView(loaded, role)) return null
    const eps = epsOf(loaded)
    const n = loaded.canonical ? at : Math.max(1, Math.min(+at || 1, eps.length))
    if (!eps[n - 1] || !visibleEpisode(loaded, eps[n - 1], role)) return 'hidden' as const
    const ep = loaded.canonical && this.workRepository.readEpisode
      ? { ...eps[n - 1], ...await this.workRepository.readEpisode(loaded, n) }
      : eps[n - 1]
    const inherited = loaded.snap?.eps.length ?? 0
    const work = inherited >= n && loaded.snap
      ? { ...loaded, snap: { ...loaded.snap, eps: loaded.snap.eps.map((e, i) => i === n - 1 ? ep : e) } }
      : { ...loaded, eps: loaded.eps.map((e, i) => i === n - inherited - 1 ? ep : e) }
    const shown = eps.map((e, i) => [e, i + 1] as const).filter(([e]) => visibleEpisode(loaded, e, role)).map(([, i]) => i)
    const recording = role && isPub(loaded) ? this.readingRecordRepository.record(loaded.id, n) : Promise.resolve()
    recording.catch(() => {})
    if (role && loaded.canonical && isPub(loaded) && n > (loaded.snap?.eps.length ?? 0)) this.workSearchRepository?.recordView(loaded.id, n).catch(() => {})
    return { work, n, ep, ...readerBody(ep.p), previous: shown.filter((i) => i < n).at(-1) ?? null, next: shown.find((i) => i > n) ?? null, recording }
  }

  /** 회차 끝의 포크 카드. 세계관 목록이 필요해 본문과 따로 읽는다. */
  async episodeForks(id: string, n: number, role: Role) {
    const [{ works, w }, worlds] = await Promise.all([this.findWork(id, role, true), this.workRepository.listWorlds()])
    if (!canView(w, role)) return null
    const catalog = works ?? await this.workRepository.listWorks()
    return { forks: w.parent ? [] : forksOf(catalog, w.id).filter((f) => f.forkAt === n), canFork: forkOK(w, n, worlds) }
  }

  /**
   * 좋아요 수와 내 좋아요 여부. 서버 작품(canonical)은 목록의 공개 수를 쓰되, 내 여부는 로그인 회원만 서버에 묻습니다.
   * 익명·공개가 아니라는 답(null: 소유자가 여는 비공개·운영 제한 작품)·만료된 세션은 안 누른 상태로 열고 그 밖의 조회 실패는 던집니다.
   * 데모 작품은 메모리 진행 기록이며 시드 수에 내 좋아요 1을 더합니다.
   */
  private async likeStateOf(work: Pick<Work, 'id' | 'likes' | 'canonical'>, role: Role, memoryLiked: boolean): Promise<WorkLikeState> {
    const repo = this.workLikeRepository
    if (!repo || !work.canonical) return { likes: work.likes + (memoryLiked ? 1 : 0), liked: memoryLiked }
    const unliked = { likes: work.likes, liked: false }
    if (!role) return unliked
    const read = await repo.read(work.id).catch((error: unknown) => { if (error instanceof SessionExpired) return null; throw error })
    return read ?? unliked
  }

  /**
   * 목업 work(): 볼 수 없는 작품이면 null (unavailableWork). 공개 설정(wiki)은 [upto]회차(1~마지막 회차로 맞춤) 기준이고,
   * 없으면 최신 회차 기준이다. 맞춘 기준 회차는 upto로 돌려준다.
   */
  async getWork(id: string, role: Role, upto?: number) {
    const { works, worlds, progress, w: loaded } = await this.load(id, role)
    if (!canView(loaded, role)) return null
    const last = epsOf(loaded).length
    const n = upto && upto >= 1 ? Math.min(Math.floor(upto), last) : last
    const [w, records] = await Promise.all([this.workRepository.readWorld(loaded, n), this.memberRecords(role)])
    const record = records.find((r) => r.workId === w.id)
    const forks = forksOf(works, w.id)
    const like = await this.likeStateOf(w, role, !!progress.liked[w.id])
    const parent = works.find((x) => x.id === w.parent)
    const sourceTitle = parent?.title.trim() || w.parentTitle?.trim()
    let summary = w.summary?.trim() ? w.summary : null
    if (summary === null && w.parent && sourceTitle && w.forkAt != null && Number.isInteger(w.forkAt) && w.forkAt > 0) {
      summary = `원작 「${sourceTitle}」의 ${w.forkAt}화 이후, 다른 길로 간 포크 소설.`
    }
    return {
      work: w,
      /** 표시할 소개가 없으면 null. 원작·출처 불완전 Fork에 임의 문구를 만들지 않는다. */
      summary,
      upto: n,
      parent,
      visible: epsOf(w).map((e, i) => [e, i] as const).filter(([e]) => visibleEpisode(w, e, role)),
      last: record?.lastEpisode,
      read: record?.readEpisodes ?? [],
      liked: like.liked,
      /** 화면에 보일 좋아요 수(서버 작품은 서버 값, 데모 작품은 시드 수 + 내 좋아요) */
      likes: like.likes,
      forks,
      forkList: forkList(w, worlds),
      topForks: forks.slice().sort(sorter('pop')),
    }
  }

  /**
   * U45 설정 위키: 서버 작품에 연결된 세계관(DEC-46)이 있으면 [upto]회차(없으면 발행된 최대 회차)까지 독자에게 공개된 그 세계관의 설정 카드를 돌려줍니다.
   * 연결된 세계관이 없거나 메모리 데모 작품이면 null이고 화면은 기존 작품 설정 위키(getWork의 wiki)를 씁니다. 읽기 실패는 null로 바꾸지 않고 던집니다.
   */
  async linkedWorldCards(work: Pick<Work, 'id' | 'canonical'>, upto?: number) {
    if (!work.canonical) return null
    const cards = await this.workRepository.readWorldCards?.(work.id, upto && upto >= 1 ? Math.floor(upto) : undefined)
    return cards?.worldId ? cards : null
  }

  /** 독자 설정 위키에서 연 문서(카드)의 관계. 카드 API와 같은 기준 회차이며 실패는 던진다. */
  linkedWorldCardRelationships(workId: string, cardId: string, upto?: number, signal?: AbortSignal) {
    return this.workRepository.readWorldCardRelationships?.(workId, cardId, upto && upto >= 1 ? Math.floor(upto) : undefined, signal)
      ?? Promise.resolve({ relationships: [], relationshipStatus: 'current' as const })
  }

  /**
   * 이 작품에서 갈라진 공개 포크 수를 분기 기준 회차별로 셉니다(0편인 회차는 키가 없음). 소설 상세의 회차별 포크 수와 같은 목록(forksOf)을 쓰며,
   * 작품 목록을 읽지 못하면 0편으로 채우지 않고 던집니다(작품 관리 화면은 그때 수를 감춥니다).
   * ponytail: 공개 작품 전체 목록을 읽어 센다(소설 상세도 같은 목록). 작품이 많아지면 작품별 포크 수를 주는 API로 바꾼다.
   */
  async forkCountsByEpisode(id: string) {
    const counts: Record<number, number> = {}
    for (const { forkAt } of forksOf(await this.workRepository.listWorks(), id)) if (forkAt) counts[forkAt] = (counts[forkAt] ?? 0) + 1
    return counts
  }

  /**
   * 이 작품에서 갈라진 공개 Fork 목록(세계관 관리의 '소설 연결' 탭). 소설 상세·`/ifs`·회차별 포크 수와 같은 목록(forksOf: 숨김·비공개가 아니고 자체 회차가 1개 이상)이라 새 API 없이 읽는다.
   * 작품 목록을 읽지 못하면 빈 목록으로 채우지 않고 던진다.
   * ponytail: 공개 작품 전체 목록을 읽어 거른다(forkCountsByEpisode와 같다). 작품이 많아지면 작품별 Fork 목록 API로 바꾼다.
   */
  async forksOf(id: string) {
    return forksOf(await this.workRepository.listWorks(), id)
  }

  /**
   * 목업 reader(): 회차를 열면서 이어 읽기와 읽음을 서버 독서 기록에 남깁니다. 볼 수 없는 작품은 null,
   * 숨긴 회차는 'hidden'(상세로 보냄)입니다. 기록은 기다리지 않고 회차를 먼저 돌려주며, 저장 결과는 recording으로 받습니다
   * (실패하면 reject하므로 호출자가 알려야 합니다. 기록하지 않는 경우는 바로 끝납니다).
   */
  async openEpisode(id: string, at: number, role: Role) {
    const { works, worlds, w: loaded } = await this.load(id, role)
    if (!canView(loaded, role)) return null
    const eps = epsOf(loaded)
    const n = loaded.canonical ? at : Math.max(1, Math.min(+at || 1, eps.length))
    if (!eps[n-1] || !visibleEpisode(loaded,eps[n-1],role)) return 'hidden' as const
    const w = await this.workRepository.readWorld(loaded,n)
    id = w.id
    const base = eps[n - 1]
    if (!base || !visibleEpisode(w, base, role)) return 'hidden' as const
    const ep = w.canonical && this.workRepository.readEpisode
      ? { ...base, ...await this.workRepository.readEpisode(w, n) }
      : base
    const shown = eps.map((e, i) => [e, i + 1] as const).filter(([e]) => visibleEpisode(w, e, role)).map(([, i]) => i)
    // 로그인 회원이 공개 작품(상속 회차 포함)의 회차를 열면 기록한다. 이어 읽기 위치는 최댓값이 아니라 방금 연 회차다.
    // 비회원·작가가 자기 비공개 작품을 미리 읽을 때는 서버가 404로 거절하므로 보내지 않는다.
    const recording = role && isPub(w) ? this.readingRecordRepository.record(w.id, n) : Promise.resolve()
    recording.catch(() => {}) // 호출자가 recording을 받지 않아도 처리되지 않은 reject 경고가 나지 않게 한다.
    // 로그인 회원이 서버 작품의 자체 회차를 열면 그 회차의 조회를 기록한다(상속 회차는 원작 몫). 소유자가 여는 비공개 작품은
    // 서버가 404로 거절하므로 공개 작품만 보낸다. 실패는 읽기를 막지 않는다.
    if (role && w.canonical && isPub(w) && n > (w.snap?.eps.length ?? 0)) this.workSearchRepository?.recordView(w.id, n).catch(() => {})
    return {
      work: w,
      n,
      ep,
      // paragraphs: 고를 수 있는 문장(문단별), blocks: 화면이 그릴 블록. 문장 순서가 서로 같다.
      ...readerBody(ep.p),
      previous: shown.filter((i) => i < n).at(-1) ?? null,
      next: shown.find((i) => i > n) ?? null,
      forks: w.parent ? [] : forksOf(works, id).filter((f) => f.forkAt === n),
      canFork: forkOK(w, n, worlds),
      recording,
    }
  }

  /**
   * 좋아요를 토글해 새 상태(true: 눌림)를 돌려줍니다. 화면이 보여 준 상태(`shown`)가 서버 작품이면 그 반대를 Content에 보내
   * 서버가 확정한 상태를 돌려주고 실패는 던집니다(성공으로 숨기지 않음). 그 밖의 데모 작품은 메모리 진행 기록을 뒤집습니다.
   */
  async toggleLike(id: string, shown?: { canonical?: boolean; liked: boolean }) {
    const repo = this.workLikeRepository
    if (repo && shown?.canonical) return (await (shown.liked ? repo.unlike(id) : repo.like(id))).liked
    const progress = await this.readingRepository.getProgress()
    progress.liked[id] = !progress.liked[id]
    await this.readingRepository.saveProgress(progress)
    return progress.liked[id]
  }

  /**
   * 목업 searchPage(): 서버 저장소가 있으면 검색은 서버가 하고 page(0부터) 한 장(20개)만 받습니다. hasMore(더 받을 수 있음)는
   * 서버 개수가 한 장을 가득 채웠는지로 봅니다(페이지를 무시하고 전부 주는 서버의 21개 이상은 마지막으로 봅니다).
   * 메모리 데모는 전부 돌려주므로 더 보기가 없습니다. 랭킹 화면은 페이지 없이 rankWorks를 씁니다.
   */
  async findWorks({ q = '', f = 'all', sort, page = 0 }: { q?: string; f?: SearchField; sort: SearchSort; page?: number }, signal?: AbortSignal) {
    if (this.workSearchRepository) {
      const found = await this.workSearchRepository.search({ q: q.trim(), f, sort, page, size: SEARCH_PAGE_SIZE }, signal)
      // 태그 범위는 서버가 못 찾는 원작 태그 상속 포크를 공개 목록으로 보탠다(/tag와 같게). 더 보기는 서버가 준 개수로 따진다.
      const tagged = q.trim() && f === 'tag' && found.length > 0
      return { list: tagged ? withTagForks(found, await this.workRepository.listWorks(), q.trim()) : found, hasMore: found.length === SEARCH_PAGE_SIZE }
    }
    const works = await this.workRepository.listWorks()
    return {
      list: works.filter(isPub).filter((w) => matchW(w, q, f, works)).sort(sorter(sort === 'latest' ? 'new' : sort)),
      hasMore: false,
    }
  }

  /**
   * 소설 상세 추천(새 서버 경로 없이 공개 검색 findWorks를 인기 순으로 두 번 부른다): 같은 작가의 다른 작품(f=author)과 첫 장르의 비슷한 작품(f=genre,
   * 해시태그가 겹치는 순)을 병렬로 읽는다. 한쪽만 실패할 수 있어 실패는 빈 목록으로 숨기지 않고 섹션마다 failed로 알리며, 이 메서드는 던지지 않는다.
   * ponytail: 검색 첫 장(20개) 안에서만 거른다. 같은 작가·장르 작품이 20개를 넘으면 뒤의 작품은 못 찾는다. 필요하면 서버에 추천 API를 둔다.
   */
  async recommendWorks(work: Work, signal?: AbortSignal) {
    const genre = work.genre.split(' · ')[0]
    const [byAuthor, byGenre] = await Promise.allSettled([
      this.findWorks({ q: work.author, f: 'author', sort: 'like' }, signal),
      genre ? this.findWorks({ q: genre, f: 'genre', sort: 'like' }, signal) : { list: [] as Work[] },
    ])
    const sameAuthor = byAuthor.status === 'fulfilled' ? sameAuthorWorks(work, byAuthor.value.list) : []
    return {
      sameAuthor: { items: sameAuthor, failed: byAuthor.status === 'rejected' },
      similar: { items: byGenre.status === 'fulfilled' ? similarWorks(work, byGenre.value.list, sameAuthor) : [], failed: byGenre.status === 'rejected' },
    }
  }

  /**
   * /rank: t는 범위 탭(all·orig·if)이다. 서버 저장소가 있으면 서버 기간별 랭킹(기능표 45, 최대 50개)을 묻고(최신·방금 업데이트는 기간을 쓰지 않아 보내지 않음),
   * 목업이면 메모리 정렬(조회·급상승=조회 수, 인기=좋아요, 최신·방금 업데이트=갱신 순)이며 기간·계산 시각이 없다.
   */
  async rankWorks({ t = 'all', kind, period }: { t?: string; kind: RankingKind; period: RankingPeriod }): Promise<{ items: Work[]; computedAt: Date | null }> {
    const repo = this.workSearchRepository
    if (repo) return repo.rankings({ kind, ...(rankingUsesPeriod(kind) ? { period } : {}), type: RANKING_TYPES.find(([tab]) => tab === t)?.[2] ?? 'all', limit: 50 })
    const sort = { view: 'view', rising: 'view', popular: 'pop', latest: 'new', updated: 'new' }[kind]
    return { items: (await this.workRepository.listWorks()).filter(isPub).filter(inTab(t)).sort(sorter(sort)), computedAt: null }
  }

  /** 목업 tagPage(t): 태그가 없으면 첫 태그를 고릅니다. */
  async getTag(tag?: string) {
    const works = await this.workRepository.listWorks()
    const pub = works.filter(isPub)
    const all: Record<string, number> = {}
    for (const w of pub) for (const h of tagsOf(w, works)) all[h] = (all[h] || 0) + 1
    const cur = tag ? '#' + tag : Object.keys(all)[0]
    return {
      cur,
      tags: Object.entries(all).sort((a, b) => b[1] - a[1]),
      list: pub.filter((w) => tagsOf(w, works).includes(cur)).sort(sorter('pop')).map((w) => ({ w, tags: tagsOf(w, works) })),
    }
  }

  /** 목업 ifs(): 공개 원작 하나와 그 포크 */
  async getForkCollection(id: string, sort: string) {
    const [works, worlds] = await Promise.all([this.workRepository.listWorks(), this.workRepository.listWorlds()])
    return originals(works).filter(isPub).filter((o) => o.id === id || o.slug === id).map((o) => ({
      o, label: forkLabel(o, worlds), forkList: forkList(o, worlds), forks: forksOf(works, o.id).sort(sorter(sort)),
    }))
  }

  /** 목업 quick(): 빠른 이동(소설·세계관·설정 카드·캐릭터챗 검색)의 작품 쪽 후보로 공개 소설과 그 인물·회차를 담습니다. 세계관·설정 카드 후보는 `useQuickViewModel`이 `PublicWorldUseCase`로 따로 찾아 뒤에 붙이고, 캐릭터챗은 후보 없이 Enter의 전체 탭(/search?q=)이 목록으로 안내합니다. 집필실에서는 탭 이동·인물을 앞에 둡니다. */
  async getQuickItems(role: Role, studio?: { id: string; ep: string | null }) {
    const works = await this.workRepository.listWorks()
    const items: { k: string; w?: Work; label: string; sub: string; go: string }[] = []
    // 목업은 모든 작품에서 넣지만, 비공개 인물이 보이지 않도록 내 작품 집필실에서만 넣습니다.
    const sw = studio && role !== null && works.find((w) => w.id === studio.id && isMine(w))
    if (sw) {
      const at = (target: string) => `/studio/${sw.id}?${target}${studio.ep ? `&ep=${studio.ep}` : ''}`
      items.push({ k: '이동', label: 'AI 채팅', sub: '집필실', go: at('panel=chat') }, { k: '이동', label: '플롯', sub: '집필실', go: at('view=narrative') }, { k: '이동', label: '집필 설정', sub: '집필실', go: at('panel=settings') })
      for (const c of baseOf(sw).cast) items.push({ k: '인물', label: c.n, sub: '사전에서 보기', go: at(`view=wiki&q=${encodeURIComponent(c.n)}`) })
    }
    for (const w of works.filter(isPub)) {
      items.push({ k: '소설', w, label: w.title, sub: [w.author, w.genre].filter(Boolean).join(' · '), go: `/work/${w.id}` })
      if (w.parent) continue
      for (const c of publicCast(w, w.eps.length)) items.push({ k: '인물', w, label: c.n, sub: `${w.title} · ${c.d}`, go: `/work/${w.id}` })
      w.eps.forEach((e, i) => { if (visibleEpisode(w, e, role)) items.push({ k: '회차', w, label: `${w.title} ${i + 1}화 ${e.t}`, sub: '바로 읽기', go: `/read/${w.id}/${i + 1}` }) })
    }
    return items
  }
}
