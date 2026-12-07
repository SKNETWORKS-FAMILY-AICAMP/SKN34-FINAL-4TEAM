import type { Draft } from '../../domain/entities/draft'
import { epsOf, isMine, isPub, type Work } from '../../domain/entities/work'
import { AGGREGATE_WRITE_UNSUPPORTED, type WorkRepository } from '../../domain/repositories/WorkRepository'
import { getAccessToken, authVersion, assertAuthVersion, authenticatedUserId } from '../api/auth'
import { HttpEpisodeRepository } from './HttpEpisodeRepository'
import { mapReadingWork, withReadingWorld } from './readingWork'

/**
 * 서버(ForkService)는 삭제한 포크까지 세어 같은 문구의 409로 막는다. 살아 있는 포크는 ForkUseCase.startFork가 내 목록으로 먼저 거르므로, 요청까지 온 이 거절은 삭제한 포크 때문이다.
 * ponytail: 두 제출이 동시에 겹치면 살아 있는 포크도 이 안내가 나온다. 서버가 두 경우를 가르는 코드를 주면 그 코드로 바꾼다.
 */
const FORK_EXISTS = '이미 만든 분기 작품이 있어요.'
const FORK_DELETED = '이 원작에서 만든 포크를 삭제한 적이 있어 다시 만들 수 없어요.'

/** Canonical reads and Fork writes only; rich demo mutations never pretend to persist. */
export class HttpWorkRepository implements WorkRepository {
  private readonly api: HttpEpisodeRepository
  private readonly authenticated: () => boolean
  /** 같은 로그인에서 아직 끝나지 않은 목록 요청. 결과는 저장하지 않는다. */
  private worksRequest: { version: number; task: Promise<Work[]> } | null = null
  private readonly publicRequests = new Map<string, { version: number; task: Promise<Work | undefined> }>()
  constructor(api = new HttpEpisodeRepository(), authenticated = () => !!getAccessToken()) {
    this.api = api
    this.authenticated = authenticated
  }
  listWorks(): Promise<Work[]> {
    const version = authVersion()
    const current = this.worksRequest
    if (current?.version === version) return current.task
    const task = this.loadWorks(version).finally(() => { if (this.worksRequest?.task === task) this.worksRequest = null })
    this.worksRequest = { version, task }
    return task
  }
  private async loadWorks(version: number): Promise<Work[]> {
    const [publicRows, owned] = await Promise.all([this.api.readingList(false), this.authenticated() ? this.api.readingList(true) : Promise.resolve([])])
    assertAuthVersion(version)
    const records = new Map(publicRows.map(row => [row.id, mapReadingWork(row)]))
    for (const row of owned) records.set(row.id, mapReadingWork(row, true))
    return [...records.values()]
  }
  async readWork(id: string) { return mapReadingWork(await this.api.readingOne(id)) }
  readPublicWork(id: string, signal?: AbortSignal, summary = true) {
    const version = authVersion()
    const share = summary && !signal
    const current = share ? this.publicRequests.get(id) : undefined
    if (current?.version === version) return current.task
    const task = this.api.readingPublic(id, signal, summary).then(row => {
      assertAuthVersion(version)
      return row ? mapReadingWork(row, authenticatedUserId() === row.ownerId) : undefined
    }).finally(() => { if (share && this.publicRequests.get(id)?.task === task) this.publicRequests.delete(id) })
    if (share) this.publicRequests.set(id, { version, task })
    return task
  }
  async readEpisode(work: Work, number: number, signal?: AbortSignal) {
    const version = authVersion()
    // 남의 공개 작품만 공개 단건. 소유자(비공개·미발행 미리보기)는 소유자 경로.
    if (isPub(work) && !isMine(work)) {
      const row = await this.api.readingEpisode(work.id, number, signal)
      assertAuthVersion(version)
      return { t: row.title, p: row.body.split('\n\n'), versionId: row.versionId, authorNote: row.authorNote ?? '' }
    }
    const row = await this.api.writingEpisode(work.id, number, signal)
    assertAuthVersion(version)
    const published = row.versions.find(v => v.id === row.publishedVersionId) ?? (row.inherited || !row.hasDraft ? row.draft : undefined)
    if (!row.publishedVersionId || !published) throw new Error('발행 회차를 찾을 수 없어요.')
    return { t: published.title, p: published.body.split('\n\n'), versionId: row.publishedVersionId, authorNote: published.authorNote ?? '' }
  }
  async listWorlds() { return [] }
  async readWorld(work: Work, episode: number) {
    if (work.private || episode < 1 || epsOf(work)[episode-1]?.hidden) return work
    const world = await this.api.readingWorld(work.id, episode)
    if (world.episode !== episode) throw new Error('세계관 응답의 기준 회차를 확인할 수 없어요.')
    return withReadingWorld(work, world)
  }
  async readWorldCards(workId: string, upto?: number) {
    const cards = await this.api.readingWorldCards(workId, upto)
    if (cards.workId !== workId) throw new Error('세계관 응답의 작품을 확인할 수 없어요.')
    return cards
  }
  readWorldCardRelationships(workId: string, cardId: string, upto?: number, signal?: AbortSignal) {
    return this.api.readingWorldCardRelationships(workId, cardId, upto, signal)
  }
  async createFork(id: string, episode: number, title: string, direction: string) {
    try {
      const made = await this.api.fork(id, episode, title, direction)
      return { id: made.id }
    } catch (error) {
      throw error instanceof Error && error.message === FORK_EXISTS ? new Error(FORK_DELETED) : error
    }
  }
  async getDraft(key: string): Promise<Draft | undefined> {
    const [id, selected] = key.split(':ep:')
    const rows = await this.api.writingList(id, undefined, 'summary')
    const row = selected ? rows.find(e => e.number === +selected) : [...rows].reverse().find(e => !e.inherited && e.hasDraft !== false)
    if (!row || row.hasDraft === false) return undefined
    const full = row.lite === true ? await this.api.writingEpisode(id, row.number) : row
    return { no: full.number, title: full.draft.title, paras: full.draft.body ? full.draft.body.split('\n\n') : [], authorNote: full.draft.authorNote ?? '',
      links: [], sim: null, proposal: null, check: null, saved: true }
  }
  async listDrafts(): Promise<Record<string, Draft>> {
    const works = (await this.listWorks()).filter(w => w.mine)
    const entries = await Promise.all(works.map(async w => [w.id, await this.getDraft(w.id)] as const))
    return Object.fromEntries(entries.filter((e): e is readonly [string, Draft] => e[1] !== undefined))
  }
  async saveWork(_work: Work): Promise<void> { throw new Error(AGGREGATE_WRITE_UNSUPPORTED) }
  async saveDraft(_key: string, _draft: Draft): Promise<void> { throw new Error(AGGREGATE_WRITE_UNSUPPORTED) }
  async deleteDraft(_key: string): Promise<void> { throw new Error(AGGREGATE_WRITE_UNSUPPORTED) }
}
