import type { ReviewItem } from '../entities/feedback'
import { AVATAR_COLORS, epsOf, forkLabel, forksOf, isMine, isPub, nid, original, type StoryEvent, type Work } from '../entities/work'
import { publicWorldRules, worldVersion, type World, type WorldVersion } from '../entities/world'
import type { ReadingRecord } from '../repositories/ReadingRecordRepository'
import type { FeedbackRepository } from '../repositories/FeedbackRepository'
import type { ReadingRecordRepository } from '../repositories/ReadingRecordRepository'
import { AGGREGATE_WRITE_UNSUPPORTED, FEEDBACK_UNAVAILABLE, type WorkRepository } from '../repositories/WorkRepository'
import type { WorkInterestRepository } from '../repositories/WorkInterestRepository'
import type { WorldRepository } from '../repositories/WorldRepository'

export const NOVEL_TAG_GROUPS: Record<string, string[]> = {
  '전개·인물': ['회귀','빙의','환생','타임슬립','차원이동','이세계','평행세계','루프','기억상실','성장','복수','구원','생존','착각계','오해','비밀','반전','먼치킨','천재 주인공','정체 숨김'],
  '판타지·세계': ['헌터','던전','게이트','탑등반','성좌','상태창','시스템','레벨업','마법','마법학교','기사','드래곤','정령','신화','마왕','몬스터','이종족','길드','아포칼립스','포스트아포칼립스','좀비','재난','디스토피아','가상현실'],
  '로맨스·관계': ['로맨스','로맨스판타지','BL','GL','첫사랑','짝사랑','재회','계약연애','계약결혼','정략결혼','선결혼후연애','친구에서연인','혐관','삼각관계','다각관계','순애','집착','후회','연하','연상','육아','가족','입양','악역영애','강한여주','여주성장'],
  '현대·직업': ['현대물','현대판타지','재벌','기업경영','전문직','의학','법정','수사','연예계','아이돌','배우','스포츠','e스포츠','게임','요리','공무원','경찰','군인','회사생활','캠퍼스','학원','방송','스트리머','음악','일상','힐링'],
  '추리·분위기': ['추리','미스터리','스릴러','서스펜스','공포','괴담','오컬트','범죄','액션','모험','전쟁','밀리터리','정치','궁중암투','영지경영','경영','드라마','코미디','풍자','느와르','생존물','성장물'],
  '시대·장르': ['역사','대체역사','동양풍','서양풍','시대극','무협','선협','SF','우주','스페이스오페라','퓨전','고전','라이트노벨','청춘','청소년'],
}

/** 원고 가져오기 데모의 예시 소설과 가상 추출 결과(데이터는 `data/mock/importSample`) */
export type ImportSample = { file: string; size: string; cast: string[]; world: string[]; events: string[] }

export type NewWorkInput = {
  worldIds: string[]; schedule: string[]; tags: string[]; title: string; summary: string; localRules: string
  cast: { n: string; d: string }[]; genre: string; rating: string; fork: '0' | 'all' | 'eps'; cover: string | null
}
export type WorldForm = { name: string; description: string; rules: string }
export type WorldPermission = 'allowUse' | 'allowFork' | 'allowAI' | 'allowPaid'
type Result = { error: string } | { id: string }

/** 가져오기 사건 한 줄 'N화 내용'을 [회차, 내용]으로 읽습니다. 형식이 아니면 null */
export const parseImportEvent = (e: string) => {
  const m = /^(\d+)화\s*(.+)$/.exec(e.trim())
  return m && ([+m[1], m[2]] as const)
}

const lines = (s: string) => [...new Set(s.split('\n').map((x) => x.trim()).filter(Boolean))]
const mineOnly = (worlds: World[], id: string) => worlds.find((w) => w.id === id && !w.owner)
const recentOf = (works: Work[], records: ReadingRecord[]) => {
  const byId = (id: string) => works.find((w) => w.id === id)
  return records.flatMap((r) => {
    const work = byId(r.workId), tot = work ? epsOf(work).length : 0
    return work && tot > 0 ? [{ work, n: Math.min(r.lastEpisode, tot), tot }] : []
  })
}
const likedOf = (works: Work[], interestIds: string[]) => {
  const byId = (id: string) => works.find((w) => w.id === id)
  return interestIds.map(byId).filter((w): w is Work => !!w)
}
const appealsOf = (works: Work[], queue: ReviewItem[]) =>
  queue.flatMap((q) => { const w = works.find((x) => x.id === q.w); return w && !w.canonical && isMine(w) && q.status === '비공개 조치' ? [{ ...q, title: w.title }] : [] })

/** 목업 lib()·write()·newWork()·worldManager·importer(): 내 서재와 창작 시작 */
export class LibraryUseCase {
  private readonly workRepository: WorkRepository
  private readonly worldRepository: WorldRepository
  private readonly feedbackRepository: FeedbackRepository
  private readonly interestRepository: WorkInterestRepository
  private readonly readingRecordRepository: ReadingRecordRepository
  /** 원고 가져오기 데모의 예시(실제 파일 전송·AI 처리 없음). 주입하지 않으면 빈 예시다. */
  readonly importSample: ImportSample

  constructor(workRepository: WorkRepository, worldRepository: WorldRepository, feedbackRepository: FeedbackRepository, interestRepository: WorkInterestRepository, readingRecordRepository: ReadingRecordRepository, importSample: ImportSample = { file: '', size: '', cast: [], world: [], events: [] }) {
    this.importSample = importSample
    this.workRepository = workRepository
    this.worldRepository = worldRepository
    this.feedbackRepository = feedbackRepository
    this.interestRepository = interestRepository
    this.readingRecordRepository = readingRecordRepository
  }

  /** 이어 읽기 구획. 작품 목록과 독서 기록만 읽고, 관심 목록이 늦거나 실패해도 이 호출은 기다리지 않습니다. */
  async getContinueReading() {
    const [works, records] = await Promise.all([this.workRepository.listWorks(), this.readingRecordRepository.list()])
    return recentOf(works, records)
  }

  /** 관심 소설 구획. 작품 목록과 관심 등록만 읽습니다. */
  async getLikedWorks() {
    const [works, interestIds] = await Promise.all([this.workRepository.listWorks(), this.interestRepository.list()])
    return likedOf(works, interestIds)
  }

  /** U11 읽는 중: 한 작품의 이어 읽기 기록(위치·읽은 회차)을 서버에서 지웁니다. 지우지 못하면 던집니다. */
  removeReading(workId: string) { return this.readingRecordRepository.remove(workId) }

  /** U11 내 제보·수정 제안 */
  async getReports() {
    const [works, reports] = await Promise.all([this.workRepository.listWorks(), this.feedbackRepository.listReports()])
    return reports.map((r) => ({ ...r, title: works.find((w) => w.id === r.w)?.title ?? '' }))
  }

  /** 목업 pend(): 작가가 처리할 피드백 수 */
  async pending() {
    return (await this.feedbackRepository.listInbox()).filter((i) => ['작가 검토 대기', '수정 진행 중', '발행 대기'].includes(i.status)).length
  }

  /** 비공개 조치 재검토 구획. 작품 목록과 검토 큐만 읽습니다. */
  async getAppeals() {
    const [works, queue] = await Promise.all([this.workRepository.listWorks(), this.feedbackRepository.listReview()])
    return appealsOf(works, queue)
  }

  /** 데모 집필 작품 구획. 작품 목록·세계관·초안만 읽고, 대기 수와 검토 큐는 읽지 않습니다. */
  async getDemoWorks() {
    const [works, worlds] = await Promise.all([this.workRepository.listWorks(), this.worldRepository.list()])
    return this.demoOf(works, worlds)
  }

  private demoOf(works: Work[], worlds: World[]) {
    return Promise.all(works.filter(w => !w.canonical && isMine(w)).map(async (work) => ({
      work,
      parent: works.find((w) => w.id === work.parent),
      writingNext: !!(await this.workRepository.getDraft(work.id))?.paras.length,
      pub: isPub(work),
      forkLabel: forkLabel(work, worlds),
      forkCount: forksOf(works, work.id).length,
    })))
  }

  /** 목업 data-appeal-form: 비공개 조치된 내 작품의 권리 신고 소명 */
  async appeal(id: string, text: string) {
    const [queue, works] = await Promise.all([this.feedbackRepository.listReview(), this.workRepository.listWorks()])
    const q = queue.find((x) => x.id === id), w = q && works.find((x) => x.id === q.w)
    if (w?.canonical) return FEEDBACK_UNAVAILABLE
    if (!q || !w || !isMine(w) || q.status !== '비공개 조치' || !text.trim()) return '소명 내용을 입력해 주세요'
    await this.feedbackRepository.saveReview({ ...q, appeal: text.trim(), status: '소명 제출' })
    return '소명을 제출했어요 (데모)'
  }

  /** U28 세계관 목록: 내 세계관, 이용 가능한 공개 세계관, 조합 가능한 세계관 */
  async getWorlds() {
    const worlds = await this.worldRepository.list()
    return {
      mine: worlds.filter((w) => !w.owner),
      usable: worlds.filter((w) => w.owner && w.public && w.allowUse).map((w) => ({ world: w, rules: publicWorldRules(w) })),
      combinable: worlds.filter((w) => !w.owner || (w.public && w.allowUse && w.allowFork))
        .map((w) => ({ world: w, rules: (w.owner ? publicWorldRules(w) : w.rules).map((r) => ({ rule: r, index: w.rules.indexOf(r) })) })),
      linkable: worlds.filter((w) => !w.owner || (w.public && w.allowUse)),
    }
  }

  private async addWorld(world: World) {
    worldVersion(world)
    await this.worldRepository.save(world)
    return { id: world.id }
  }

  async createWorld(f: WorldForm): Promise<Result> {
    const name = f.name.trim()
    if (!name) return { error: '세계관 이름을 적어 주세요' }
    return this.addWorld({ id: nid('world'), name, description: f.description.trim(), rules: lines(f.rules), public: false })
  }

  async combineWorlds(name: string, picks: { worldId: string; ruleIndex: number }[]): Promise<Result> {
    const worlds = await this.worldRepository.list()
    const selected = picks.map((p) => {
      const source = worlds.find((w) => w.id === p.worldId && (!w.owner || (w.public && w.allowUse && w.allowFork)))
      return source && { source, rule: source.rules[p.ruleIndex] }
    }).filter((x): x is { source: World; rule: string } => !!x?.rule && (!x.source.owner || publicWorldRules(x.source).includes(x.rule)))
    if (!name.trim() || !selected.length) return { error: '이름과 항목을 선택해 주세요' }
    return this.addWorld({
      id: nid('world'), name: name.trim(), description: '', rules: [...new Set(selected.map((x) => x.rule))], public: false,
      sources: selected.filter((x) => x.source.owner).map((x) => ({ id: x.source.id, owner: x.source.owner! })),
    })
  }

  async copyWorld(id: string) {
    const source = (await this.worldRepository.list()).find((w) => w.id === id && w.owner && w.public && w.allowFork)
    if (!source) return null
    return this.addWorld({ id: nid('world'), name: source.name + ' 포크', description: source.description, rules: publicWorldRules(source), public: false, source: { id: source.id, owner: source.owner! } })
  }

  /** 목업 saveWorld(): 연결 작품에서 규칙을 빼야 하면 confirmed가 필요합니다. */
  private async saveWorld(world: World, next: Partial<WorldVersion> & Pick<World, 'rules'>, confirmed: boolean): Promise<{ needsConfirm: true } | { ok: true }> {
    const works = await this.workRepository.listWorks()
    const worlds = await this.worldRepository.list()
    const linked = works.filter((w) => (w.worldIds ?? []).includes(world.id))
    if(linked.some(w=>w.canonical)) throw new Error(AGGREGATE_WRITE_UNSUPPORTED)
    const removed = world.rules.filter((r) => !next.rules.includes(r))
    const added = next.rules.filter((r) => !world.rules.includes(r))
    if (linked.length && removed.length && !confirmed) return { needsConfirm: true }
    Object.assign(world, next)
    worldVersion(world)
    await this.worldRepository.save(world)
    for (const work of linked) {
      const otherRules = (work.worldIds ?? []).filter((id) => id !== world.id).flatMap((id) => worlds.find((x) => x.id === id)?.rules ?? [])
      for (const rule of removed) {
        if (otherRules.includes(rule) || (work.localRules ?? []).includes(rule)) continue
        work.rules = work.rules.filter((r) => r !== rule)
        const docs = work.wiki?.docs.filter((d) => d.cat === 'world' && d.t === rule) ?? []
        if (work.wiki && docs.length) {
          ;(work.removedWorldDocs ??= {})[rule] = docs
          work.wiki.docs = work.wiki.docs.filter((d) => !docs.includes(d))
        }
      }
      for (const rule of added) {
        if (work.rules.includes(rule)) continue
        work.rules.push(rule)
        if (!Object.hasOwn(work.ruleFrom ??= {}, rule)) work.ruleFrom[rule] = Infinity
        if (!work.wiki) continue
        const saved = work.removedWorldDocs?.[rule]
        if (saved) { work.wiki.docs.push(...saved); delete work.removedWorldDocs![rule] }
        else work.wiki.docs.push({ id: nid('d'), cat: 'world', t: rule, alias: [], tags: ['규칙'], props: { 종류: '규칙', 설정검사: '사용' }, at: {}, img: null, body: rule + '.' })
      }
      await this.workRepository.saveWork(work)
    }
    return { ok: true }
  }

  async editWorld(id: string, f: WorldForm, confirmed: boolean): Promise<{ error: string } | { needsConfirm: true } | { ok: true }> {
    const world = mineOnly(await this.worldRepository.list(), id)
    if (!world) return { error: '내 세계관만 수정할 수 있어요' }
    const name = f.name.trim()
    if (!name) return { error: '세계관 이름을 적어 주세요' }
    return this.saveWorld(world, { name, description: f.description.trim(), rules: lines(f.rules), public: world.public }, confirmed)
  }

  async restoreWorld(id: string, version: number, confirmed = true): Promise<{ error: string } | { needsConfirm: true } | { ok: true }> {
    const world = mineOnly(await this.worldRepository.list(), id)
    const v = world?.history?.[version]
    if (!world || !v) return { error: '복원할 수 있는 세계관 버전이 없어요' }
    return this.saveWorld(world, structuredClone(v), confirmed)
  }

  private async updateMine(id: string, change: (w: World) => void) {
    const world = mineOnly(await this.worldRepository.list(), id)
    if (!world) return false
    change(world)
    worldVersion(world)
    await this.worldRepository.save(world)
    return true
  }

  togglePublic(id: string) { return this.updateMine(id, (w) => { w.public = !w.public }) }
  setRulePublic(id: string, index: number, on: boolean) {
    return this.updateMine(id, (w) => { const rule = w.rules[index]; if (rule) (w.rulePublic ??= {})[rule] = on })
  }
  setPermission(id: string, key: WorldPermission, on: boolean) { return this.updateMine(id, (w) => { w[key] = on }) }

  /** dryRun이면 삭제할 수 있는지만 확인합니다 (목업은 확인 창 전에 연결 작품을 검사). */
  async deleteWorld(id: string, dryRun = false): Promise<{ error: string } | { ok: true }> {
    if (!mineOnly(await this.worldRepository.list(), id)) return { error: '내 세계관만 삭제할 수 있어요' }
    if ((await this.workRepository.listWorks()).some((w) => (w.worldIds ?? []).includes(id))) return { error: '연결된 작품이 있어 삭제할 수 없어요' }
    if (!dryRun) await this.worldRepository.remove(id)
    return { ok: true }
  }

  /** 목업 createWork */
  async createWork(i: NewWorkInput): Promise<Result> {
    if (!i.worldIds.length || i.worldIds.length > 5) return { error: '세계관을 1~5개 선택해 주세요' }
    if (!i.schedule.length) return { error: '연재 요일 또는 비정기 연재를 선택해 주세요' }
    if (i.tags.length < 2) return { error: '태그를 2개 이상 추가해 주세요' }
    const t = i.title.trim()
    if (!t) return { error: '제목을 적어 주세요' }
    const cast = i.cast.map((c) => ({ n: c.n.trim(), d: c.d.trim() })).filter((c) => c.n)
    if (!cast.length) return { error: '인물을 1명 이상 적어 주세요' }
    const worlds = (await this.worldRepository.list()).filter((w) => i.worldIds.includes(w.id) && (!w.owner || (w.public && w.allowUse)))
    if (worlds.length !== i.worldIds.length) return { error: '이용할 수 없는 세계관이 있어요' }
    const localRules = lines(i.localRules)
    const rules = [...new Set(worlds.flatMap((w) => w.owner ? publicWorldRules(w) : w.rules).concat(localRules))]
    const fk = i.fork === '0' ? 0 : 1
    const summary = i.summary.trim()
    const w = original({
      id: nid('mine'), worldIds: i.worldIds, localRules, ruleFrom: Object.fromEntries(rules.map((r) => [r, Infinity])), eventFrom: {},
      castFrom: Object.fromEntries(cast.map((c) => [c.n, Infinity])), title: t,
      theme: i.genre === 'SF' ? 'neon' : ['고전', '역사', '대체역사', '시대물'].includes(i.genre) ? 'hanji' : 'star',
      genre: i.genre, author: '나', owner: 'me', kind: '자체 창작', rights: '확인됨', private: true, rating: i.rating, schedule: [...i.schedule],
      by: '글 나 · 직접 창작한 소설', tags: [...i.tags], hash: i.tags.map((x) => '#' + x), likes: 0, views: 0, cmts: 0, upd: 0,
      hero: [t, ''], heroBg: '#232A63', hook: summary || t, summary: summary || '아직 소개가 없어요.', forkFrom: fk,
      cast: cast.map((c, n) => ({ n: c.n, c: AVATAR_COLORS[n % AVATAR_COLORS.length], d: c.d || '인물', st: '—' })),
      rules, events: [], eps: [], forkAll: i.fork === 'all', forkEps: [], coverImg: i.cover,
    })
    if (!fk) w.forksAllowed = false
    await this.workRepository.saveWork(w)
    return { id: w.id }
  }

  /** 목업 saveimp */
  async saveImport({ kind, worldId, cast, world: facts, events }: { kind: string; worldId: string; cast: string[]; world: string[]; events: string[] }): Promise<{ error: string } | { ok: true }> {
    const works = await this.workRepository.listWorks()
    if (works.some((w) => w.id === 'chunhyang')) return { error: '이미 저장했어요' }
    const world = mineOnly(await this.worldRepository.list(), worldId)
    if (!world) return { error: '연결할 내 세계관을 선택해 주세요' }
    // 고친 정리 결과 검증: 빈 항목은 버리고 사건은 'N화 내용' 형식만 받습니다.
    const people = cast.map((c) => c.trim()).filter(Boolean)
    const storyEvents: StoryEvent[] = []
    for (const e of events.filter((x) => x.trim())) {
      const p = parseImportEvent(e)
      if (!p) return { error: "사건은 'N화 내용' 형식으로 적어 주세요" }
      storyEvents.push([p[0], 'm', p[1], []])
    }
    const localRules = facts.filter((x) => x.startsWith('규칙')).map((x) => x.slice(4))
    const rules = [...new Set(world.rules.concat(localRules))]
    const w = original({
      id: 'chunhyang', worldIds: [world.id], localRules, eventFrom: {}, ruleFrom: Object.fromEntries(rules.map((r) => [r, Infinity])),
      castFrom: Object.fromEntries(people.map((c) => [c.split(' · ')[0], Infinity])), title: '춘향전 (가져온 소설)', theme: 'hanji',
      genre: '고전 로맨스', author: '나', owner: 'me', kind, rights: kind === '다른 사람 소설' ? '미확인' : '확인됨', private: true,
      by: '가져온 소설 · ' + kind, tags: [], hash: ['#광한루', '#고전리메이크'], likes: 0, views: 0, cmts: 0, upd: 0,
      hero: ['단옷날 광한루,', '그네 타던 소녀'], heroBg: '#5B4A3A', hook: '단옷날, 그네 위의 춘향', summary: '남원 광한루에서 만난 춘향과 몽룡의 소설.', forkFrom: 2,
      cast: people.map((c, n) => ({ n: c.split(' · ')[0], c: AVATAR_COLORS[n % AVATAR_COLORS.length], d: c.split(' · ')[1] || '', st: '—' })),
      rules, events: storyEvents,
      eps: [{ t: '광한루', p: ['단옷날, 남원 광한루 앞 버드나무에 그네가 걸렸다.', '이몽룡은 그네 위의 소녀에게서 눈을 떼지 못했다.'] }],
    })
    if (w.rights === '미확인') w.forksAllowed = false
    await this.workRepository.saveWork(w)
    return { ok: true }
  }
}
