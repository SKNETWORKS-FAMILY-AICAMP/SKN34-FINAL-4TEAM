import type {EpisodeRepository} from '../../domain/repositories/EpisodeRepository'
import type {WorkRankingQuery, WorkSearchQuery, WorkSearchRepository} from '../../domain/repositories/WorkSearchRepository'
import { z } from 'zod'
import {settingCategories, type Draft, type SettingInput, type WorkRegistration, type WorkTaxonomy} from '../../domain/entities/content'
import type { PublicationScheduleInput, PublicationScheduleRevision } from '../../domain/entities/publicationSchedule'
import { storageKinds } from '../../domain/entities/storageUsage'
import { SessionExpired } from '../../domain/repositories/ProfileRepository'
import { authVersion, getAccessToken, protectedRequest } from '../api/auth'
import { csrf } from '../api/csrf'
import { mapReadingWork } from './readingWork'
import type { EpisodeWorldBasisChoice } from '../../domain/entities/episodeWorldBasis'
import type { WritingMode } from '../../domain/entities/operatingSettings'

const draft = z.object({title:z.string(),body:z.string(),authorNote:z.string().optional(),revision:z.number().int().nonnegative()})
const writing = z.object({publicationStatus:z.enum(['draft','published','suspended']).optional(),hasDraft:z.boolean().optional(),number:z.number().int().positive(),draft,versions:z.array(draft.extend({id:z.string(),episode:z.number().int(),savedAt:z.string()})),publishedVersionId:z.string().nullable(),inherited:z.boolean(),updatedAt:z.string().nullable(),checkpointStatus:z.string(),checkpoints:z.array(z.object({versionId:z.string(),publishedAt:z.string(),active:z.boolean()})),lite:z.literal(true).nullish()})
const episode = z.object({number:z.number().int().positive(),version:z.number().int().positive(),versionId:z.string().optional(),title:z.string(),body:z.string(),authorNote:z.string().optional(),inherited:z.boolean(),characterCount:z.number().int().nonnegative().nullish()})
const source = z.object({workId:z.string(),title:z.string(),episode:z.number().int(),version:z.number().int(),direction:z.string(),deleted:z.boolean().optional()})
const work = z.object({revision:z.number().int().nonnegative(),creationType:z.enum(['ORIGINAL','EXTERNAL_DERIVATIVE']).optional(),genres:z.array(z.string()).optional(),hashtags:z.array(z.string()).optional(),id:z.string(),title:z.string(),summary:z.string(),visibility:z.enum(['private','public']),allowFork:z.boolean(),allowForkPublication:z.boolean().default(false),source:source.nullable(),episodes:z.array(episode),episodesLite:z.literal(true).nullish(),draft,worldStudioId:z.uuid().nullable().optional()})
const setting = z.object({id:z.string(),versionId:z.string(),name:z.string(),content:z.string(),category:z.enum(settingCategories),tags:z.array(z.string()),visibility:z.enum(['private','public']),fromEpisode:z.number().int().positive(),toEpisode:z.number().int().positive().nullable(),knownBy:z.array(z.string()),evidence:z.string()})
const worldCheckpointSummary = z.object({ id: z.string().min(1), createdAt: z.iso.datetime() })
const worldCheckpoint = worldCheckpointSummary.extend({ settings: z.array(setting) })
const worldCheckpointsPath = (id: string) => `/works/${encodeURIComponent(id)}/world/checkpoints`
const world = z.object({id:z.string(),name:z.string(),revision:z.number().int(),mode:z.enum(['own','following','independent']),basis:z.object({episode:z.number(),version:z.number(),settings:z.array(setting)}).nullable(),draft:setting.omit({versionId:true}).nullable(),settings:z.array(setting),drafts:z.array(setting.omit({versionId:true})).default([]),history:z.array(setting),sourceToken:z.string(),changes:z.array(z.object({id:z.string(),settingId:z.string(),before:setting.nullable(),after:setting.nullable(),decision:z.enum(['pending','apply','reject'])}))})
const context = z.object({title:z.string(),summary:z.string(),basisEpisode:z.number().int(),character:z.string(),settings:z.array(setting),draft:z.string(),episodes:z.array(z.object({number:z.number().int(),version:z.number().int(),versionId:z.string(),title:z.string(),sourceCharacters:z.number(),excerpts:z.array(z.object({start:z.number(),end:z.number(),text:z.string()}))})),selection:z.object({method:z.string(),omittedCharacters:z.number(),eligibleEpisodes:z.number(),note:z.string()})})
const proposal = z.object({id:z.string(),text:z.string().min(1),model:z.string(),revision:z.number().int(),status:z.enum(['pending','accepted']),prompt:z.string().optional(),baseBody:z.string().optional(),createdAt:z.string().optional(),context:context.optional()})
const worldBasisId = z.object({ worldId: z.uuid(), revisionId: z.uuid() })
const worldBasisVersion = worldBasisId.extend({ revisionNo: z.number().int().positive(), name: z.string(), createdAt: z.iso.datetime() })
const worldBasisDetail = worldBasisId.extend({ cards: z.array(z.object({
  card: z.object({ id: z.uuid(), title: z.string(), body: z.string(), lifecycle: z.enum(['active', 'removed']) }),
})) })
const episodeBasis = z.object({ revision: z.number().int().nonnegative(), basis: worldBasisVersion.nullable() })
const episodeBasisPath = (id: string, number: number) => `/works/${encodeURIComponent(id)}/episodes/${number}/world-basis`
const worldRevisionsPath = (id: string) => `/world-studios/${encodeURIComponent(id)}/revisions`

const readingWork = work.omit({draft:true}).extend({
  slug:z.string().nullable(),authorName:z.string(),ownerId:z.string().min(1),revision:z.number().int().nonnegative(),
  theme:z.enum(['hanji','star','neon']),hook:z.string(),hanja:z.string().nullable(),hero:z.tuple([z.string(),z.string()]).nullable(),heroBg:z.string().nullable(),
  forkableEpisodes:z.array(z.number().int().positive()),episodes:z.array(episode.extend({versionId:z.string()})),
  /** 최근 24시간 조회 수(서버 값). 공개 목록·검색·랭킹 응답에서만 채워지고 그 밖에는 0이다. */
  views:z.number().int().nonnegative(),
  /** 공개 좋아요 수(서버 값). 공개 목록·검색·랭킹 응답에서만 채워지고 소유자 응답에서는 0이다. */
  likes:z.number().int().nonnegative(),
  /** WorldStudio 세계관 연결 여부(DEC-46). 공개 응답에도 오고 세계관 id는 소유자 응답에만 온다. 서버가 주지 않으면 알 수 없는 것으로 보고 화면이 막지 않는다. */
  worldLinked:z.boolean().optional(),
  hasCover:z.boolean().optional(),
})
const instant = z.iso.datetime({offset:true})
const storageUsage = z.object({
  items: z.array(z.object({ id: z.string().min(1), kind: z.enum(storageKinds), title: z.string(), parentTitle: z.string(), bytes: z.number().int().nonnegative() })),
})
const settingsVersion = z.object({ revision: z.number().int().positive(), writingMode: z.enum(['direct', 'assisted', 'autonomous']), changedAt: instant })
const unsetSettings = z.object({ revision: z.literal(0), writingMode: z.null(), changedAt: z.null() })
const operatingSettings = z.object({
  current: z.union([settingsVersion, unsetSettings]), history: z.array(settingsVersion),
  worldUpdateMode: z.literal('manual'), proofreadingMode: z.literal('review'), autoserialState: z.literal('off'),
})
const operatingSettingsPath = (id: string) => `/works/${encodeURIComponent(id)}/operating-settings`
/** 기간별 랭킹 응답: items는 공개 작품(방금 업데이트만 updatedAt=마지막 발행 시각)이고 computedAt은 서버가 계산한 시각이다. kind·period·type echo는 쓰지 않는다. */
const rankingsResponse = z.object({items:z.array(readingWork.extend({updatedAt:instant.nullable().optional()})),computedAt:instant})
const readingDocument = z.object({id:z.string(),versionId:z.string(),category:z.string(),name:z.string(),body:z.string(),
  aliases:z.array(z.string()),tags:z.array(z.string()),properties:z.array(z.object({name:z.string(),value:z.string()})),
  color:z.string(),image:z.string().nullable(),episode:z.number().int().nullable(),line:z.string().nullable(),participants:z.array(z.string()),
  knowledge:z.array(z.object({text:z.string(),knownAt:z.number().int(),publicAt:z.number().int()})),links:z.array(z.object({to:z.string(),kind:z.string()})),
})
const readingWorld = z.object({workId:z.string(),episode:z.number().int().positive(),documents:z.array(readingDocument)})
const cardId = z.string().min(1)
/** 관계의 회차 이력(DEC-54 2단계): 기준 회차까지의 변화. 이 필드를 주기 전 응답에는 없다(없는 대로 둔다). */
const relationHistory = z.array(z.object({ episode: z.number().int().positive(), label: z.string(), body: z.string() })).optional()
const readerRelation = z.object({ id: cardId, sourceCardId: cardId, targetCardId: cardId, label: z.string(), category: z.enum(['structural', 'emotional', 'identity']).nullable().optional(), direction: z.enum(['directed', 'symmetric']).nullable().optional(), body: z.string().nullable().optional(), polarity: z.enum(['asserted', 'denied']).nullable().optional(), history: relationHistory })
/** 연결된 세계관의 독자 공개 카드(DEC-46). 공개 HTTP는 카드만 주고 관계는 별도 경로다. */
const readingWorldCards = z.object({
  workId: z.string(), worldId: z.string().min(1).nullable(), upto: z.number().int().nonnegative(),
  cards: z.array(z.object({ id: cardId, title: z.string(), text: z.string(), cardType: z.string().min(1), aliases: z.array(z.string()), tags: z.array(z.string()), revealFromEpisode: z.number().int().positive(), imageId: z.string().min(1).nullable().default(null) })),
})
const readingWorldCardRelations = z.object({ relationships: z.array(readerRelation), relationshipStatus: z.enum(['current', 'unavailable']) })
/** Fork가 이어받는 원작 세계관(#365): 시작 양식이 쓰는 카드 필드만 읽는다. 이어받는 세계관이 없으면 worldId가 null이다. */
const inheritedWorld = z.object({
  worldId: z.uuid().nullable(), upto: z.number().int().nonnegative(),
  cards: z.array(z.object({ id: cardId, title: z.string(), cardType: z.string(), aliases: z.array(z.string()) })),
  // 「동일 인물」(#485)만 쓴다: 이어받은 관계 중 identity가 아닌 것의 나머지 필드는 읽지 않는다.
  relationships: z.array(z.object({ sourceCardId: cardId, targetCardId: cardId, category: z.string().nullable().optional(), polarity: z.string().nullable().optional() })).default([]),
  // 관계 상태를 주기 전 응답은 current로 읽는다. unavailable이면 관계가 비어 오므로 관계 수를 0으로 알리지 않는다(#583).
  relationshipStatus: z.enum(['current', 'unavailable']).default('current'),
})
const publicationSchedule = z.object({
  id: z.string().min(1),
  versionId: z.string().min(1),
  scheduledAt: z.iso.datetime(),
  status: z.enum(['pending', 'published', 'failed', 'canceled']),
  revision: z.number().int().nonnegative(),
  completedAt: z.iso.datetime().nullable(),
  failureReason: z.string().nullable(),
})
const schedulesPath = (id: string, number: number) => `/works/${encodeURIComponent(id)}/episodes/${number}/publication-schedules`
export type ReadingWorkRecord = z.infer<typeof readingWork>
export type ReadingWorldRecord = z.infer<typeof readingWorld>

export class HttpEpisodeRepository implements EpisodeRepository, WorkSearchRepository {
  private readonly fetcher?: typeof fetch
  constructor(fetcher?: typeof fetch) { this.fetcher = fetcher }
  /** anonymous면 Bearer 없이 보낸다. 기본은 공개 목록·세계관 같은 /public/works 읽기이고, 회차 댓글은 로그인 상태면 Bearer로 읽어 mine·liked를 받는다. timeoutMs는 서버가 AI를 기다리는 요청만 기본 80초보다 늘린다. */
  async request<T>(path: string, schema: z.ZodType<T>, method = 'GET', body?: unknown, signal?: AbortSignal, anonymous = path.startsWith('/public/works') && method === 'GET', timeoutMs = 80000, accept404 = false): Promise<T> {
    const fetcher = this.fetcher ?? fetch
    const version = authVersion()
    const requestSignal = signal ? AbortSignal.any([signal, AbortSignal.timeout(timeoutMs)]) : AbortSignal.timeout(timeoutMs)
    const headers: Record<string, string> = {'Content-Type':'application/json'}
    if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) headers['X-CSRF-TOKEN'] = await csrf(requestSignal)
    const init = {method, headers, credentials: 'same-origin' as const, body:body === undefined ? undefined : JSON.stringify(body), signal:requestSignal}
    let response: Response
    try {
      response = anonymous
        ? await fetcher('/api/v1' + path, init)
        : await protectedRequest('/api/v1' + path, init, version, false, { fetcher, allowHttpError: true })
    } catch (error) {
      if (error instanceof SessionExpired) throw new SessionExpired('서버 인증이 필요합니다. 로그인한 뒤 다시 시도해 주세요.')
      throw error
    }
    const value: unknown = await response.json().catch(() => undefined)
    if (!response.ok) {
      const error = z.object({detail:z.string()}).safeParse(value)
      // 서버 오류 code(예: SERIAL_RUNNING)는 호출 측이 고정 문구를 고를 수 있게 Error.cause에 싣는다. 문구는 그대로다.
      const code = z.object({code:z.string()}).safeParse(value)
      if (accept404 && response.status === 404) return undefined as T
      throw new Error(error.success ? error.data.detail : '요청을 처리하지 못했어요. 입력과 서버 상태를 확인해 주세요.', code.success ? {cause:code.data.code} : undefined)
    }
    if(method==='DELETE' && response.status!==204) throw new Error('삭제 완료 응답을 확인할 수 없어요. 다시 불러와 상태를 확인해 주세요.')
    const parsed = schema.safeParse(value)
    if (!parsed.success) throw new Error('서버 응답 형식을 확인할 수 없어요.')
    return parsed.data
  }
  orderScope(id:string,number:number,signal?:AbortSignal) {return this.request(`/works/${id}/episodes/${number}/order-scope`,z.object({number:z.number().int(),candidateNumbers:z.array(z.number().int()),reasons:z.array(z.string()),executable:z.literal(false)}),'GET',undefined,signal)}
  deleteDraft(id:string,number:number,revision:number,signal?:AbortSignal) {return this.request(`/works/${id}/episodes/${number}/draft?revision=${revision}`,z.undefined(),'DELETE',undefined,signal)}
  deleteEpisode(id:string,number:number,revision:number,signal?:AbortSignal) {return this.request(`/works/${id}/episodes/${number}?revision=${revision}`,z.undefined(),'DELETE',undefined,signal)}
  writingList(id:string,signal?:AbortSignal,view?:'summary') {return this.request(`/works/${id}/episodes${view==='summary'?'?view=summary':''}`,z.array(writing),'GET',undefined,signal)}
  writingEpisode(id:string,number:number,signal?:AbortSignal) {return this.request(`/works/${id}/episodes/${number}`,writing,'GET',undefined,signal)}
  workSettings(id: string, signal?: AbortSignal) {
    return this.request(operatingSettingsPath(id), operatingSettings, 'GET', undefined, signal)
  }
  updateWorkSettings(id: string, revision: number, writingMode: WritingMode, signal?: AbortSignal) {
    return this.request(operatingSettingsPath(id), operatingSettings, 'PUT', { revision, writingMode }, signal)
  }
  createEpisode(id:string,title:string,signal?:AbortSignal) {return this.request(`/works/${id}/episodes`,writing,'POST',{title},signal)}
  writeEpisode(id:string,number:number,value:Draft,version:boolean,signal?:AbortSignal) {return this.request(`/works/${id}/episodes/${number}/${version?'versions':'draft'}`,writing,version?'POST':'PUT',value,signal)}
  restoreEpisode(id:string,number:number,revision:number,versionId:string,signal?:AbortSignal) {return this.request(`/works/${id}/episodes/${number}/restore`,writing,'POST',{revision,versionId},signal)}
  publishEpisode(id:string,number:number,revision:number,versionId:string,rightsConfirmed:boolean,signal?:AbortSignal) {return this.request(`/works/${id}/episodes/${number}/publish`,writing,'POST',{revision,versionId,rightsConfirmed},signal)}
  publicationSchedules(id: string, number: number, signal?: AbortSignal) {
    return this.request(schedulesPath(id, number), z.array(publicationSchedule), 'GET', undefined, signal)
  }
  savePublicationSchedule(id: string, number: number, input: PublicationScheduleInput, target?: PublicationScheduleRevision, signal?: AbortSignal) {
    const path = schedulesPath(id, number)
    return target
      ? this.request(`${path}/${encodeURIComponent(target.id)}`, publicationSchedule, 'PUT', { ...input, revision: target.revision }, signal)
      : this.request(path, publicationSchedule, 'POST', input, signal)
  }
  cancelPublicationSchedule(id: string, number: number, target: PublicationScheduleRevision, signal?: AbortSignal) {
    return this.request(`${schedulesPath(id, number)}/${encodeURIComponent(target.id)}?revision=${target.revision}`, z.undefined(), 'DELETE', undefined, signal)
  }
  async publicList(signal?: AbortSignal) {
    const rows = await this.request('/public/works', z.array(work.omit({draft:true})), 'GET', undefined, signal)
    return rows.map(w=>({...w,readOnly:true,draft:{title:'',body:'',revision:0}}))
  }
  readingList(owned = false, signal?: AbortSignal) { return this.request(owned ? '/works' : '/public/works',z.array(readingWork),'GET',undefined,signal) }
  /** 소유자 API의 작품 하나(운영자는 남의 작품도 열람). */
  readingOne(id:string,signal?:AbortSignal) { return this.request(`/works/${encodeURIComponent(id)}?view=summary`,readingWork,'GET',undefined,signal) }
  /** 공개 작품 하나. 없거나 비공개(404)면 undefined, 그 밖 실패는 던진다. 기본은 summary. */
  readingPublic(id: string, signal?: AbortSignal, summary = true) {
    return this.request(`/public/works/${encodeURIComponent(id)}${summary ? '?view=summary' : ''}`, readingWork, 'GET', undefined, signal, true, 80000, true)
  }
  readingEpisode(id: string, number: number, signal?: AbortSignal) {
    return this.request(`/public/works/${encodeURIComponent(id)}/episodes/${number}`, episode.extend({versionId:z.string()}), 'GET', undefined, signal)
  }
  readingWorld(id:string,episode:number,signal?:AbortSignal) { return this.request(`/public/works/${encodeURIComponent(id)}/world?episode=${episode}`,readingWorld,'GET',undefined,signal) }
  /** 작품에 연결된 세계관의 독자 공개 카드. 누구나 읽는 공개 GET이라 Bearer 없이 보내고, `upto`를 생략하면 서버가 발행된 최대 회차를 기준으로 삼는다. */
  readingWorldCards(id: string, upto?: number, signal?: AbortSignal) {
    return this.request(`/public/works/${encodeURIComponent(id)}/world-cards${upto === undefined ? '' : `?upto=${upto}`}`, readingWorldCards, 'GET', undefined, signal)
  }
  readingWorldCardRelationships(id: string, cardId: string, upto?: number, signal?: AbortSignal) {
    const query = upto === undefined ? '' : `?upto=${upto}`
    return this.request(`/public/works/${encodeURIComponent(id)}/world-cards/${encodeURIComponent(cardId)}/relationships${query}`, readingWorldCardRelations, 'GET', undefined, signal)
  }
  async search(query: WorkSearchQuery, signal?: AbortSignal) {
    const params = new URLSearchParams({ f: query.f, sort: query.sort })
    if (query.q) params.set('q', query.q)
    if (query.page !== undefined) params.set('page', String(query.page))
    if (query.size !== undefined) params.set('size', String(query.size))
    return (await this.request(`/public/works?${params}`, z.array(readingWork), 'GET', undefined, signal)).map((w) => mapReadingWork(w))
  }
  /** Work.upd는 마지막 업데이트 후 지난 분이라, updatedAt은 서버 계산 시각(computedAt) 기준으로 바꾼다(브라우저 시계와 무관). */
  async rankings(query: WorkRankingQuery, signal?: AbortSignal) {
    const params = new URLSearchParams({ kind: query.kind })
    for (const key of ['period', 'type', 'limit'] as const) if (query[key] != null) params.set(key, String(query[key]))
    const { items, computedAt } = await this.request(`/public/works/rankings?${params}`, rankingsResponse, 'GET', undefined, signal)
    const at = new Date(computedAt)
    const minutesSince = (updatedAt: string) => Math.max(0, Math.floor((at.getTime() - Date.parse(updatedAt)) / 60000))
    return { computedAt: at, items: items.map((w) => ({ ...mapReadingWork(w), ...(w.updatedAt ? { upd: minutesSince(w.updatedAt) } : {}) })) }
  }
  /** 회차별 누적 조회 수(episodeViews)는 공개 상세에만 오므로 목록 대신 이 읽기로 받는다. 본문은 필요 없어 summary로 받는다. */
  async episodeViews(id: string, signal?: AbortSignal) {
    const { episodeViews } = await this.request(`/public/works/${encodeURIComponent(id)}?view=summary`, z.object({ episodeViews: z.record(z.string(), z.number().int().nonnegative()).nullish() }), 'GET', undefined, signal)
    return episodeViews ?? {}
  }
  async recordView(id: string, number: number, signal?: AbortSignal) {
    if (!getAccessToken()) return // 익명 열람은 회원 식별이 없어 기록하지 않는다.
    await this.request(`/works/${encodeURIComponent(id)}/episodes/${number}/views`, z.undefined(), 'POST', undefined, signal)
  }
  list(signal?: AbortSignal) { return this.request('/works', z.array(work), 'GET', undefined, signal) }
  read(id: string, signal?: AbortSignal, view?: 'summary') { return this.request(`/works/${encodeURIComponent(id)}${view === 'summary' ? '?view=summary' : ''}`, work, 'GET', undefined, signal) }
  storageUsage(signal?: AbortSignal) { return this.request('/me/storage-usage', storageUsage, 'GET', undefined, signal) }
  create(title: string, summary: string, signal?: AbortSignal, registration?: WorkRegistration) { return this.request('/works',work,'POST',registration?{title,summary,...registration}:{title,summary},signal) }
  /** 장르·해시태그는 주었을 때만 본문에 싣는다(생략하면 서버가 유지하고, 빈 배열은 비운다). */
  updateWork(id: string, title: string, summary: string, revision: number, signal?: AbortSignal, taxonomy?: WorkTaxonomy) { return this.request(`/works/${id}`,work,'PUT',{title,summary,revision,...taxonomy},signal) }
  stopForkPublication(id: string, signal?: AbortSignal) { return this.request(`/works/${id}/fork-publication`,z.undefined(),'DELETE',undefined,signal) }
  deleteWork(id: string, signal?: AbortSignal) { return this.request(`/works/${id}`,z.undefined(),'DELETE',undefined,signal) }
  /** 작품과 내 세계관의 1:1 연결(DEC-46). worldId가 null이면 해제한다. 남의 것·없는 것은 404, 이미 다른 작품에 연결된 세계관은 409이며 서버 detail을 그대로 알린다. */
  linkWorldStudio(workId: string, worldId: string | null, signal?: AbortSignal) {
    return this.request(`/works/${encodeURIComponent(workId)}/world-studio`, z.object({ workId: z.string(), worldId: z.uuid().nullable() }), 'PUT', { worldId }, signal)
  }
  /** Fork 소유자가 자기 세계관 없이 이어받는 원작 세계관(읽기 전용, #365). 이어받는 세계관이 없으면 null이고, 서버 거절·형식 오류는 없음으로 바꾸지 않고 그대로 던진다. */
  async inheritedWorld(workId: string, upto?: number, signal?: AbortSignal) {
    const world = await this.request(`/works/${encodeURIComponent(workId)}/inherited-world${upto === undefined ? '' : `?upto=${upto}`}`, inheritedWorld, 'GET', undefined, signal)
    return world.worldId ? {
      upto: world.upto, cards: world.cards,
      identity: world.relationships.filter((r) => r.category === 'identity' && r.polarity !== 'denied').map(({ sourceCardId, targetCardId }) => ({ sourceCardId, targetCardId })),
      relationshipCount: world.relationshipStatus === 'unavailable' ? null : world.relationships.length,
    } : null
  }
  /** 이어받는 원작 세계관을 내 세계관으로 독립시킨다(#583, 201). 본문 없이 보내고 새 세계관 id를 받으며, 서버 거절은 detail 문구 그대로 던진다. */
  detachInheritedWorld(workId: string) {
    return this.request(`/works/${encodeURIComponent(workId)}/inherited-world/detach`, z.object({ workId: z.string(), worldId: z.uuid() }), 'POST')
  }
  save(id: string, value: Draft) { return this.request(`/works/${id}/draft`,draft,'PUT',value) }
  publish(id: string, revision: number, rightsConfirmed: boolean, allowFork: boolean, allowForkPublication = false, versionId?: string) { return this.request(`/works/${id}/publish`,work,'POST',{revision,rightsConfirmed,allowFork,allowForkPublication,versionId}) }
  history(id: string, signal?: AbortSignal, view?: 'summary') {
    return this.request(`/works/${id}/history${view === 'summary' ? '?view=summary' : ''}`, z.object({
      versions: z.array(draft.extend({ id: z.string(), episode: z.number().int(), savedAt: z.string() })),
      proposals: z.array(proposal),
      publicationHistory: z.array(z.object({ episode: z.number().int().positive(), versionId: z.string(), publishedAt: z.string(), action: z.enum(['publish', 'replace', 'unpublish', 'republish']) })).optional(),
    }), 'GET', undefined, signal)
  }
  setPublicationVisibility(id:string,number:number,revision:number,visible:boolean,rightsConfirmed:boolean,signal?:AbortSignal) {return this.request(`/works/${id}/episodes/${number}/visibility`,writing,'PUT',{revision,visible,rightsConfirmed},signal)}
  policy(id: string, revision: number, allowFork: boolean, allowForkPublication: boolean) { return this.request(`/works/${id}/policy`,work,'PUT',{revision,allowFork,allowForkPublication}) }
  fork(id: string, episode: number, title: string, direction: string) { return this.request(`/works/${id}/forks`,work,'POST',{episode,title,direction}) }
  propose(id: string, revision: number, prompt: string, consent: boolean, signal?: AbortSignal, episode?:number, character='') { return this.request(`/works/${id}/proposals`,proposal,'POST',{revision,prompt,consent,episode,character},signal) }
  accept(id: string, pid: string, revision: number) { return this.request(`/works/${id}/proposals/${pid}/accept`,draft,'POST',{revision}) }
  world(id:string,signal?:AbortSignal) {return this.request(`/works/${id}/world`,world,'GET',undefined,signal)}
  createWorldCheckpoint(id: string, signal?: AbortSignal) {
    return this.request(worldCheckpointsPath(id), worldCheckpoint, 'POST', undefined, signal)
  }
  worldCheckpoints(id: string, signal?: AbortSignal) {
    return this.request(worldCheckpointsPath(id), z.array(worldCheckpointSummary), 'GET', undefined, signal)
  }
  worldCheckpoint(id: string, checkpointId: string, signal?: AbortSignal) {
    return this.request(`${worldCheckpointsPath(id)}/${encodeURIComponent(checkpointId)}`, worldCheckpoint, 'GET', undefined, signal)
  }
  saveSetting(id:string,sid:string,revision:number,value:SettingInput,sourceToken:string) {return this.request(`/works/${id}/settings/${sid}/draft`,world,'PUT',{revision,setting:value,sourceToken})}
  commitSetting(id:string,sid:string,revision:number) {return this.request(`/works/${id}/settings/${sid}/commit`,world,'POST',{revision})}
  revertSetting(id:string,sid:string,revision:number,versionId:string,signal?:AbortSignal) {return this.request(`/works/${id}/settings/${sid}/revert`,world,'POST',{revision,versionId},signal)}
  decideChange(id:string,revision:number,changeId:string,decision:'apply'|'reject') {return this.request(`/works/${id}/world/changes`,world,'POST',{revision,changeId,decision})}
  context(id:string,episode:number,query:string,character:string,publicView:boolean) {return this.request(`${publicView?'/public':''}/works/${id}/context?${new URLSearchParams({episode:String(episode),query,character})}`,context)}
  episodeWorldBasis(id: string, number: number, signal?: AbortSignal) {
    return this.request(episodeBasisPath(id, number), episodeBasis, 'GET', undefined, signal)
  }
  chooseEpisodeWorldBasis(id: string, number: number, choice: EpisodeWorldBasisChoice, signal?: AbortSignal) {
    return this.request(episodeBasisPath(id, number), episodeBasis, 'PUT', choice, signal)
  }
  worldBasisVersions(worldId: string, signal?: AbortSignal) {
    return this.request(worldRevisionsPath(worldId), z.array(worldBasisVersion), 'GET', undefined, signal)
  }
  async confirmWorldBasisVersion(worldId: string, expectedDraftRevision: number, key: string, signal?: AbortSignal) {
    return (await this.request(worldRevisionsPath(worldId), worldBasisId, 'POST', { expectedDraftRevision, key }, signal)).revisionId
  }
  async worldBasisCards(worldId: string, revisionId: string, signal?: AbortSignal) {
    const detail = await this.request(worldRevisionsPath(worldId) + '/' + encodeURIComponent(revisionId), worldBasisDetail, 'GET', undefined, signal)
    return detail.cards.flatMap(({ card }) => card.lifecycle === 'active' ? [{ id: card.id, title: card.title, body: card.body }] : [])
  }
}
