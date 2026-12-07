import { z } from 'zod'
import type { WorldStudioRepository } from '../../domain/repositories/WorldStudioRepository'
import { isEpisodeKey, migrateCharacterDocs, storedCharacterDocs } from '../../domain/entities/characterDocs'
import { invalidRelationFrom, newSetting, RELATION_FROM_ERROR, type StudioSetting, type StudioWorld, type WorldPublication, type WorldPublicationInput } from '../../domain/entities/studioWorld'
import { cardTypeOf } from '../../domain/entities/studioCards'
import { relationDefinitions } from '../../domain/entities/studioRelations'
import { SessionExpired } from '../../domain/repositories/ProfileRepository'
import { authVersion, authenticatedUserId, protectedRequest } from '../api/auth'
import { csrf, withLock } from '../api/csrf'

const uuid = z.uuid(), revision = z.number().int().nonnegative().max(Number.MAX_SAFE_INTEGER)
// 세계관 단위 공개 설정. 서버가 이 필드를 주기 전 응답은 비공개·장르 미지정으로 읽는다.
// 세계관 장르는 Content 장르 코드(`genre-01` …)다(DEC-56).
const visibility = z.enum(['private', 'public']), genre = z.string().min(1).nullable()
const publicationResult = z.object({ worldId: uuid, visibility, genre, publishedAt: z.string().nullable(), listed: z.boolean() })
// 세계관 표지. 서버가 `hasCover`를 주기 전 응답은 표지 없음으로 읽는다.
const coverResult = z.object({ worldId: uuid, hasCover: z.literal(true) })
// 설정 카드 대표 이미지 업로드 결과(#401): 쓰는 값은 새 이미지 id뿐이다. 카드가 이 이미지를 쓰는지는 카드 semanticMetadata의 최상위 키 `imageId`로 정한다.
const cardImageResult = z.object({ imageId: uuid })
// 이 세계관에 연결된 내 소설 id(DEC-46 1:1 연결). 서버가 이 필드를 주기 전 응답은 미연결로 읽는다.
const linkedWorkId = z.string().nullable().default(null)
const area = z.enum(['basic', 'space', 'history', 'society', 'culture', 'special', 'conflict'])
const evidence = z.array(z.object({ sourceId: z.string(), quote: z.string() }))
const studio = z.object({
  templateOrder: z.number().int().nonnegative().optional(),
  userCategory: z.string(),
  tags: z.array(z.string()),
  aliases: z.array(z.string()).optional(),
  item: z.object({
    semanticType:z.enum(['fact','relation','rule','event','conjecture','goal','plan']).optional(),
    id: uuid,
    kind: z.enum([
      'entity',
      'fact',
      'rule',
      'constraint',
      'claim',
      'relation',
      'undetermined',
      'event',
      'note',
    ]),
    title: z.string(),
    text: z.string(),
    category: area,
    topics: z.array(z.string()),
    entityType: z.string().nullable(),
    subjectId: uuid.nullable(),
    targetId: uuid.nullable(),
    predicate: z.string().nullable(),
    polarity: z.enum(['asserted', 'denied']),
    relatedIds: z.array(uuid),
    condition: z.string(),
    timeText: z.string(),
    afterId: uuid.nullable(),
    orderEvidence: evidence,
    evidence,
    origin: z.enum(['extraction', 'correction', 'author_addition', 'author_input']),
    authorText: z.string().nullable(),
    decision: z.enum(['pending', 'approved', 'rejected', 'held']),
  }),
})
const preprocessing = z.object({
  semanticType: z.enum(['fact','relation','rule','event','conjecture','goal','plan']),
  provenance: z.enum(['ai_extraction','author_revision']), analysisId: uuid, candidateId: uuid,
  decisionSequence: revision.positive(), basisDraftRevision: revision,
  evidence: z.array(z.object({sourceId:z.string(),start:revision,end:revision,quote:z.string(),quoteHash:z.string().regex(/^[a-f0-9]{64}$/)})),
  condition:z.string(),timeText:z.string(),polarity:z.enum(['asserted','denied']),
}).passthrough()
const partialStudio = z.object({ item: z.object({id:uuid,kind:z.literal('note'),subjectId:uuid.nullable(),relatedIds:z.array(uuid)}).strict() }).strict()
// 카드·관계 semanticMetadata는 자유 객체로 받고 읽을 때 키마다 검사한다(#541): 모르는 키와 모양이 어긋난 값은 버리고, 정본 필드(제목·본문·끝점 등)가 항상 이긴다.
const looseMetadata = z.record(z.string(), z.unknown())
// 카드 semanticMetadata의 최상위 키(DEC-46·53): 공개 시작 회차와 가져온 출처. 모양이 어긋난 값은 읽지 않는다. 회차는 서버(`shownCardEpisode`)와 같이 1 이상 Int 범위의 정수만 읽는다.
const revealFromEpisode = z.number().int().min(1).max(2147483647)
const importedFrom = z.object({ worldId: z.string(), worldName: z.string(), authorNickname: z.string(), revisionNo: z.number().int(), cardId: z.string() })
// 원고 구축·업데이트가 이름이 같은 카드를 둘 이상 만나 남기는 '확인 필요'는 서버 메타데이터 `manuscriptBuild` 안의 true뿐이다. 그 밖의 값은 읽지 않고, `manuscriptBuild` 자체는 serverMetadataOf가 그대로 돌려보낸다.
const manuscriptReview = z.object({ needsReview: z.literal(true) })
// 인물 문서(SOUL.md·GOAL.md·회차별 기억)도 인물 카드 semanticMetadata의 최상위 키 `characterDocs`다. IDENTITY.md는 카드 본문(body)이라 여기 없다.
// DEC-47 이전에 저장한 문서는 `memory`가 있고 `goal`이 없어 둘 다 선택으로 받고, 읽을 때 지금 모양으로 옮긴다(memory는 00회차 앞에 이어 붙임).
// 필수로 두면 옛 문서 전체가 버려져 다음 저장에서 사라진다.
const characterDocs = z.object({ soul: z.string(), goal: z.string().optional(), memory: z.string().optional(), episodes: z.record(z.string().refine(isEpisodeKey), z.string()) }).transform(migrateCharacterDocs)
// 카드 공개·독자 공개 회차·가져온 출처·인물 문서·대표 이미지는 행 필드가 정본이라 `studio` 안에 넣지 않는다. 회차·출처·문서·이미지는 최상위 키로 쓰고 값이 없으면(문서는 전부 비었거나 인물이 아니면) 키도 넣지 않는다.
function metadataOf(row:StudioSetting) {
  // 관계의 N화부터(`fromEpisode`)와 읽은 그대로의 기록된 시작 회차(`recordedFrom`)도 서버가 연결의 회차로 따로 가지므로(요청의 relationshipEpisodes) 관계 본문(`studio.item`)에는 넣지 않는다.
  const {serverMetadata,visibility:_,revealFromEpisode:reveal,importedFrom:source,characterDocs:_docs,imageId:image,needsReview:_review,lite:_lite,summary:_summary,item:{fromEpisode:_from,recordedFrom:_recorded,...item},...view}=row
  const docs=storedCharacterDocs(row)
  return {...serverMetadata,studio:{...view,item},...(reveal!==undefined&&{revealFromEpisode:reveal}),...(source&&{importedFrom:source}),...(docs&&{characterDocs:docs}),...(image&&{imageId:image})}
}
// 서버가 만들거나 그대로 돌려줘야 하는 키(`preprocessing`·관계 `evidence`)만 객체일 때 남긴다. 그 밖의 키는 읽을 때 버려 저장 요청에 실리지 않는다(고쳐 저장한 카드만 정리된다).
function serverMetadataOf(m: Record<string, unknown>, keys: string[]) {
  const kept = Object.fromEntries(keys.filter((key) => looseMetadata.safeParse(m[key]).success).map((key) => [key, m[key]]))
  return Object.keys(kept).length ? { serverMetadata: kept } : {}
}
// 화면 보조값(시간 표기·순서·관계 종류처럼 정본에 없는 값)의 출처다: 모양이 맞고 이 카드·관계의 id를 가리키는 `studio`, 또는 분석 반영 항목(A 6-B)의 부분 `studio`와 `preprocessing`. 둘 다 아니면 없다.
function viewOf(m: Record<string, unknown>, id: string): StudioSetting | undefined {
  const full = studio.safeParse(m.studio)
  if (full.success) return full.data.item.id === id ? full.data : undefined
  const partial = partialStudio.safeParse(m.studio), p = preprocessing.safeParse(m.preprocessing)
  if (!partial.success || !p.success || partial.data.item.id !== id) return undefined
  const base = newSetting()
  return {...base,item:{...base.item,...partial.data.item,
    kind:p.data.semanticType==='relation'?'relation':p.data.semanticType==='rule'?'rule':p.data.semanticType==='event'?'event':p.data.semanticType==='conjecture'?'claim':'fact',
    semanticType:p.data.semanticType,condition:p.data.condition,timeText:p.data.timeText,polarity:p.data.polarity,evidence:p.data.evidence,
    origin:p.data.provenance==='ai_extraction'?'extraction':'author_addition',authorText:null}}
}
const card = z.object({
  id: uuid,
  title: z.string(),
  body: z.string(),
  // 카드 유형 = 카드 카테고리 코드: 기본 8종뿐 아니라 운영자가 추가한 코드(`category-NN`)도 온다(운영자 콘텐츠 관리 결정 E).
  cardType: z.string().min(1),
  areaCode: area,
  classification: z.string(),
  aliases: z.array(z.string()),
  tags: z.array(z.string()),
  semanticMetadata: looseMetadata,
  visibility,
  lifecycle: z.enum(['active', 'removed']),
  summary: z.string().nullable().optional(),
})
const confirmationRequest=z.object({expectedDraftRevision:revision,key:uuid})
const revisionSummary=z.object({worldId:uuid,revisionId:uuid,revisionNo:revision.positive(),name:z.string(),createdAt:z.string()})
const revisionSnapshot=z.object({worldId:uuid,revisionId:uuid,revisionNo:revision.positive(),name:z.string(),description:z.string(),parentRevisionId:uuid.nullable(),restoredFromRevisionId:uuid.nullable(),relationshipStatus:z.literal('not_recorded'),relationships:z.null(),cards:z.array(z.object({versionId:uuid,versionNo:revision.positive(),restoredFromVersionId:uuid.nullable(),card}))})
const relation = z.object({
  id: uuid,
  sourceCardId: uuid.nullable(),
  targetCardId: uuid.nullable(),
  category: z.enum(['structural', 'emotional', 'identity']).nullable(),
  body: z.string(),
  label: z.string(),
  direction: z.enum(['directed', 'symmetric']).nullable(),
  polarity: z.enum(['asserted', 'denied']).nullable(),
  semanticMetadata: looseMetadata,
  lifecycle: z.literal('active'),
})
const draft = z.object({
  worldId: uuid,
  draftRevision: revision,
  currentRevisionId: uuid.nullable(),
  baseWorldRevisionId: uuid.nullable(),
  name: z.string(),
  description: z.string(),
  cards: z.array(card),
  relationships: z.array(relation),
  // 한 번도 관계 저장을 끝내지 못한 세계관은 graph_version이 -1이다. 화면은 이 값으로 저장하지 않는다(#1017).
  relationshipVersion: z.number().int().min(-1).max(Number.MAX_SAFE_INTEGER),
  relationshipStatus: z.enum(['current', 'incomplete']),
  visibility: visibility.default('private'),
  genre: genre.default(null),
  hasCover: z.boolean().default(false),
  linkedWorkId,
  // 관계 id → 그 시점 관계가 시작된 회차(가장 최근 연결의 'N화부터', DEC-54 2단계). 이 필드가 없던 서버 응답은 빈 객체로 읽는다.
  relationshipEpisodes: z.record(uuid, z.number().int().min(1).max(2147483647)).default({}),
})
const summaryDraft = draft.extend({
  relationshipCount: z.number().int().nonnegative().nullable(),
  relationshipDegrees: z.record(uuid, z.number().int().nonnegative()).nullable().optional(),
  cardsLite: z.boolean().nullable().optional(),
})
const cardResponse = z.object({ card })
const relationBundle = z.object({
  relationships: z.array(relation),
  relationshipEpisodes: z.record(uuid, z.number().int().min(1).max(2147483647)).default({}),
})
const relationQuery = relationBundle.extend({ truncated: z.boolean() })
const summaries = z.array(
  z.object({
    worldId: uuid,
    name: z.string(),
    description: z.string(),
    draftRevision: revision,
    relationshipStatus: z.enum(['current', 'incomplete', 'migration_required']),
    cardCount: z.number().int().nonnegative().default(0),
    visibility: visibility.default('private'),
    genre: genre.default(null),
    hasCover: z.boolean().default(false),
    linkedWorkId,
  }),
)
const invalid = () =>
  new Error(
    '서버 응답과 현재 관계 상태를 확인할 수 없어요. 입력을 보존하고 저장 상태를 확인해 주세요.',
  )
function cardType(row: StudioSetting) {
  const type = cardTypeOf(row.item)
  return ['note', 'review'].includes(type) ? 'other' : type
}
function relationship(row: StudioSetting) {
  const definition = relationDefinitions[row.item.predicate ?? '']
  if (definition?.group === 'other') {
    throw new Error('현재 관계 저장은 구조 관계와 감정만 지원합니다.')
  }
  return {
    id: row.item.id,
    sourceCardId: row.item.subjectId,
    targetCardId: row.item.targetId,
    category: definition ? definition.group === 'emotion' ? 'emotional' : definition.group === 'identity' ? 'identity' : 'structural' : null,
    direction: definition ? definition.symmetric ? 'symmetric' : 'directed' : null,
    polarity: row.item.polarity,
    body: row.item.text,
    label: row.item.title,
    semanticMetadata: metadataOf(row),
    lifecycle: 'active',
  }
}
// 정본 카드 유형의 종류 필드다. studio가 없거나 정본 유형과 어긋나면 이것으로 다시 만든다.
const kindFields = (type: z.infer<typeof card>['cardType']) =>
  type === 'rule' ? { kind: 'rule' as const, entityType: null } : type === 'event' ? { kind: 'event' as const, entityType: null } : { kind: 'entity' as const, entityType: type }
// 기존 Seeder·MCP처럼 정본 필드만 저장한 카드(빈 메타데이터)의 행이다.
function canonicalCard(c: z.infer<typeof card>): StudioSetting {
  return {
    userCategory: c.classification, tags: c.tags, aliases: c.aliases,
    item: {
      id: c.id, title: c.title, text: c.body, category: c.areaCode, ...kindFields(c.cardType),
      topics: [], subjectId: null, targetId: null, predicate: null, polarity: 'asserted', relatedIds: [],
      condition: '', timeText: '', afterId: null, orderEvidence: [], evidence: [], origin: 'author_input', authorText: c.body, decision: 'approved',
    },
  }
}
// 카드 한 장의 행: 정본 필드(제목·본문·영역·분류·태그·별칭)가 항상 이기고 `studio`는 시간·순서 같은 보조값만 보탠다(#541).
// 종류(kind·entityType)가 정본 카드 유형과 어긋나면 그 값만 정본에서 다시 만든다(유형을 정하는 의미 유형 semanticType도 함께 버린다).
function cardRow(c: z.infer<typeof card>): StudioSetting {
  const m = c.semanticMetadata, view = viewOf(m, c.id)
  // 별칭이 없는 카드는 studio에도 없으면 키를 만들지 않는다(빈 목록과 같은 뜻이고, 읽은 행이 만든 행과 같게 남는다).
  let row = view
    ? { ...view, userCategory: c.classification, tags: c.tags, ...(view.aliases !== undefined || c.aliases.length > 0 ? { aliases: c.aliases } : {}), item: { ...view.item, id: c.id, title: c.title, text: c.body, category: c.areaCode } }
    : canonicalCard(c)
  if (row.item.kind === 'relation' || cardType(row) !== c.cardType) {
    const { semanticType: _stale, ...item } = row.item
    row = { ...row, item: { ...item, ...kindFields(c.cardType) } }
  }
  // 공개 회차·가져온 출처·인물 문서·대표 이미지는 서버 메타데이터에 남기지 않고 행 필드로 옮긴다(지운 값이 다음 저장에서 되살아나지 않게). 어긋난 값은 버리고 읽기는 계속한다.
  // 키가 있는데(JSON null 포함) 회차 값이 잘못됐으면 서버는 작가 전용으로 닫으므로(옛 `visibility`로 열지 않는다) 화면도 같게 읽고, 저장하면 비공개로 맞춘다. 키가 없을 때만 옛 공개 카드다.
  const stored = m.revealFromEpisode, episode = revealFromEpisode.safeParse(stored), closed = stored !== undefined && !episode.success
  const from = importedFrom.safeParse(m.importedFrom), docs = characterDocs.safeParse(m.characterDocs), picture = uuid.safeParse(m.imageId), review = manuscriptReview.safeParse(m.manuscriptBuild)
  return {...row,...serverMetadataOf(m,['preprocessing','manuscriptBuild']),...(c.visibility==='public'&&!closed&&{visibility:c.visibility}),...(episode.success&&{revealFromEpisode:episode.data}),...(from.success&&{importedFrom:from.data}),
    ...(docs.success&&c.cardType==='character'&&{characterDocs:docs.data}),...(picture.success&&{imageId:picture.data}),...(review.success&&{needsReview:true})}
}
// 관계 한 줄의 행: 양 끝·극성·관계명·설명은 정본이 이기고(극성이 없으면 긍정), 관계 종류(predicate)는 서버의 유형·방향과 맞는 studio 값만 쓰고 아니면 정본에서 다시 만든다.
function relationSettings(rows: z.infer<typeof relation>[], episodes: Record<string, number>): StudioSetting[] {
  const settings = rows.map((r) => {
    const row = relationRow(r), from = episodes[r.id]
    return from === undefined ? row : { ...row, item: { ...row.item, fromEpisode: from, recordedFrom: from } }
  })
  if (new Set(settings.map((s) => s.item.id)).size !== settings.length) throw invalid()
  return settings
}
function relationRow(r: z.infer<typeof relation>): StudioSetting {
  const m = r.semanticMetadata, base = viewOf(m, r.id) ?? { ...newSetting(), userCategory: '', aliases: [] }
  const row = { ...base, item: { ...base.item, id: r.id, kind: 'relation' as const, title: r.label, text: r.body, subjectId: r.sourceCardId, targetId: r.targetCardId, polarity: r.polarity ?? 'asserted' } }
  const known = relationDefinitions[row.item.predicate ?? ''], stored = known && known.group !== 'other' ? relationship(row) : undefined
  const predicate = stored && stored.category === r.category && stored.direction === r.direction ? row.item.predicate
    : r.category === 'identity' ? 'identity_of' : r.category === 'emotional' ? (r.direction === 'symmetric' ? 'preserved_emotion_symmetric' : 'custom_emotion') : r.direction === 'symmetric' ? 'custom_relation' : 'custom_relation_directed'
  return { ...row, ...serverMetadataOf(m, ['preprocessing', 'evidence', 'manuscriptBuild']), item: { ...row.item, predicate } }
}
function lightCard(c: z.infer<typeof card>): StudioSetting {
  const row = cardRow({ ...c, body: '' })
  const { characterDocs: _docs, ...rest } = row
  return { ...rest, lite: true, summary: c.summary ?? '', item: { ...rest.item, text: '', authorText: null } }
}
function mergeLoadedCards(sent: StudioWorld, received: StudioWorld): StudioWorld {
  const loaded = new Map(sent.settings.filter((row) => !row.lite).map((row) => [row.item.id, row]))
  if (!loaded.size) return received
  return { ...received, settings: received.settings.map((row) => loaded.get(row.item.id) ?? row) }
}
function world(value: z.infer<typeof draft> | z.infer<typeof summaryDraft>, id: string): StudioWorld {
  if (value.worldId !== id) throw invalid()
  // 관계 끝점은 삭제한 카드도 이 세계관의 카드다: 지난 회차 시점 관계는 그 뒤에 삭제한 설정을 끝점으로 가질 수 있다(DEC-51). 그 이름은 화면이 쓰도록 남긴다.
  const active = value.cards.filter((c) => c.lifecycle === 'active'),
    ids = new Set(value.cards.map((c) => c.id))
  const lite = 'cardsLite' in value && value.cardsLite === true
  const settings: StudioSetting[] = active.map((row) => lite ? lightCard(row) : cardRow(row)).sort((a,b)=>(a.templateOrder??Number.MAX_SAFE_INTEGER)-(b.templateOrder??Number.MAX_SAFE_INTEGER))
  for (const r of value.relationships) {
    // 정본 필드의 enum·id·끝점이 어긋난 응답은 서버 계약 위반이라 세계관 전체를 읽지 않는다. 메타데이터 문제로는 실패하지 않는다.
    if (r.sourceCardId !== null && !ids.has(r.sourceCardId) || r.targetCardId !== null && !ids.has(r.targetCardId)) throw invalid()
    const row = relationRow(r), from = value.relationshipEpisodes[r.id]
    settings.push(from === undefined ? row : { ...row, item: { ...row.item, fromEpisode: from, recordedFrom: from } })
  }
  if (new Set(settings.map((s) => s.item.id)).size !== settings.length) throw invalid()
  return {
    id,
    currentRevisionId:value.currentRevisionId,
    name: value.name,
    description: value.description,
    version: value.draftRevision,
    visibility: value.visibility,
    genre: value.genre,
    hasCover: value.hasCover,
    linkedWorkId: value.linkedWorkId,
    settings,
    deletedTitles: Object.fromEntries(value.cards.filter((c) => c.lifecycle !== 'active').map((c) => [c.id, c.title])),
    relationshipStatus: value.relationshipStatus,
    analysis: null,
  }
}

/** 관계는 회차 시점으로 읽고 쓴다(DEC-51). 재시도 입력은 이 탭의 메모리에만 보존하며 PG·브라우저 영구 저장소에 복제하지 않는다. */
export class HttpWorldStudioRepository implements WorldStudioRepository {
  readonly relationEpisodes = true as const
  private readonly fetcher?: typeof fetch
  private session = authVersion()
  private pendingCreate?: { id: string; name: string; description: string }
  private readonly pending = new Map<string, { input: string; body: string }>()
  private readonly baselines = new Map<string, StudioWorld>()
  /** remember가 기준선을 바꿀 때마다 오른다. 그 전에 시작한 카드 응답은 새 기준선에 넣지 않는다. */
  private readonly baselineGen = new Map<string, number>()
  private baselineKey(id:string,episode?:number){return `${id}:${episode ?? 'latest'}`}
  private remember(value:StudioWorld,episode?:number){const key=this.baselineKey(value.id,episode);this.baselines.set(key,structuredClone(value));this.baselineGen.set(key,(this.baselineGen.get(key)??0)+1)}
  private adoptCard(id: string, episode: number | undefined, row: StudioSetting) {
    const key = this.baselineKey(id, episode)
    const base = this.baselines.get(key)
    if (!base) return
    this.baselines.set(key, { ...base, settings: base.settings.map((item) => item.item.id === row.item.id ? structuredClone(row) : item) })
  }
  constructor(fetcher?: typeof fetch) {
    this.fetcher = fetcher
  }
  private checkSession() {
    if (this.session !== authVersion()) {
      this.session = authVersion()
      this.pending.clear()
      this.baselines.clear()
      this.baselineGen.clear()
      this.pendingCreate = undefined
    }
  }
  /** 인증·CSRF·시간 제한을 붙여 보내고 응답은 그대로 돌려준다. multipart(FormData)는 Content-Type을 브라우저가 경계와 함께 붙이도록 두지 않는다. */
  private async send(path: string, method: string, body: string | FormData | undefined, signal: AbortSignal | undefined): Promise<Response> {
    const version = authVersion()
    // 관계 없는 초안도 카드 1만 장이면 gzip 6MB라 느린 링크(VPN)에서 20초를 넘는다(#1038). nginx proxy_read_timeout 90s 안쪽으로 둔다.
    const timeout = AbortSignal.timeout(method === 'PUT' && path.endsWith('/cover') ? 45000 : path.includes('view=summary') ? 85000 : 20000)
    const requestSignal = signal ? AbortSignal.any([signal, timeout]) : timeout
    const headers: Record<string, string> = body instanceof FormData ? {} : { 'Content-Type': 'application/json' }
    if (method !== 'GET') headers['X-CSRF-TOKEN'] = await csrf(requestSignal)
    try {
      return await protectedRequest(
        '/api/v1/world-studios' + path,
        { method, body, headers, credentials: 'same-origin', signal: requestSignal },
        version,
        false,
        { fetcher: this.fetcher ?? fetch, allowHttpError: true },
      )
    } catch (error) {
      if (error instanceof SessionExpired) {
        throw new SessionExpired(
          '서버 로그인이 필요합니다. 입력을 보존하고 로그인한 뒤 다시 시도하세요.',
        )
      }
      throw error
    }
  }
  private async request<T>(
    path: string,
    schema: z.ZodType<T>,
    method = 'GET',
    body?: string | FormData,
    signal?: AbortSignal,
  ): Promise<T> {
    const response = await this.send(path, method, body, signal)
    const value: unknown = await response.json().catch(() => undefined)
    if (!response.ok) {
      const failure = z.object({ detail: z.string(), code: z.string().optional() }).safeParse(value)
      const rejected = failure.success &&
        (response.status===409&&path.endsWith('/revisions') || response.status === 422 && failure.data.code === 'WORLD_INPUT_INVALID' ||
          response.status === 409 && failure.data.code === 'WORLD_WRITE_REJECTED')
      throw new Error(
        failure.success
          ? failure.data.detail
          : '저장 상태를 확인하지 못했습니다. 입력을 보존하고 같은 요청으로 다시 시도하세요.',
        { cause: rejected ? 'WORLD_WRITE_REJECTED' : undefined },
      )
    }
    const parsed = schema.safeParse(value)
    if (!parsed.success) throw invalid()
    return parsed.data
  }
  private confirmationKey(id:string){uuid.parse(id);const owner=authenticatedUserId();if(!owner)throw new Error('로그인이 필요합니다.');return `storyfork:confirmation:${owner}:${id}`}
  pendingConfirmation(id:string){const raw=localStorage.getItem(this.confirmationKey(id));return raw?confirmationRequest.parse(JSON.parse(raw)):null}
  acknowledgeConfirmation(id:string){localStorage.removeItem(this.confirmationKey(id))}
  async revisions(id:string,signal?:AbortSignal){uuid.parse(id);const rows=await this.request('/'+id+'/revisions',z.array(revisionSummary),'GET',undefined,signal);if(rows.some(r=>r.worldId!==id))throw invalid();return rows}
  async revision(id:string,revisionId:string,signal?:AbortSignal){uuid.parse(id);uuid.parse(revisionId);const row=await this.request('/'+id+'/revisions/'+revisionId,revisionSnapshot,'GET',undefined,signal);if(row.worldId!==id||row.revisionId!==revisionId)throw invalid();return row}
  async confirm(id:string,expected:number,signal?:AbortSignal){
    const storageKey=this.confirmationKey(id)
    return withLock(storageKey,async()=>{
      const previous=this.pendingConfirmation(id)
      if(previous&&previous.expectedDraftRevision!==expected)throw new Error('확정 결과가 미확인입니다. 같은 입력으로 다시 확인하세요.')
      const body=previous??confirmationRequest.parse({expectedDraftRevision:expected,key:crypto.randomUUID()})
      localStorage.setItem(storageKey,JSON.stringify(body))
      try{const saved=await this.request('/'+id+'/revisions',revisionSnapshot,'POST',JSON.stringify(body),signal);if(saved.worldId!==id)throw invalid();return saved}
      catch(error){if(error instanceof Error&&error.cause==='WORLD_WRITE_REJECTED')localStorage.removeItem(storageKey);throw error}
    },true)
  }
  /** 확정 버전의 카드로 초안의 카드만 되돌린다. 응답은 되돌린 초안이다(화면이 곧 다시 읽어 저장 기준을 정한다). 거절(없는 버전 404·낡은 초안 409·관계가 이어진 설정 409)은 서버의 이유를 그대로 알린다. */
  async restoreRevision(id: string, revisionId: string, expected: number, signal?: AbortSignal): Promise<StudioWorld> {
    this.checkSession()
    uuid.parse(id)
    uuid.parse(revisionId)
    const body = JSON.stringify({ expectedDraftRevision: expected })
    return world(await this.request('/' + id + '/revisions/' + revisionId + '/restore', draft, 'POST', body, signal), id)
  }
  /** 끝나지 않은 관계 저장을 마지막으로 완료된 상태로 되돌린다(본문 없음). 응답 초안이 다음 저장의 기준이 된다. 거절은 서버의 이유를 그대로 알린다. */
  async resetIncomplete(id: string, signal?: AbortSignal): Promise<StudioWorld> {
    this.checkSession()
    uuid.parse(id)
    const loaded = world(await this.request('/' + id + '/relationship-state/reset', draft, 'POST', undefined, signal), id)
    this.pending.delete(id)
    this.remember(loaded)
    return loaded
  }
  /** 세계관을 지운다(204, 본문 없음). 연결된 소설이 있으면 409, 남의 세계관·이미 지운 세계관은 404이며 서버의 이유를 그대로 알린다. */
  async deleteStudio(id: string, signal?: AbortSignal): Promise<void> {
    this.checkSession()
    uuid.parse(id)
    await this.request('/' + id, z.undefined(), 'DELETE', undefined, signal)
  }
  async listStudio(signal?: AbortSignal): Promise<StudioWorld[]> {
    this.checkSession()
    const rows = await this.request('', summaries, 'GET', undefined, signal)
    return rows.map((r) => ({
      id: r.worldId,
      name: r.name,
      description: r.description,
      version: r.draftRevision,
      visibility: r.visibility,
      genre: r.genre,
      hasCover: r.hasCover,
      linkedWorkId: r.linkedWorkId,
      cardCount: r.cardCount,
      settings: [],
      analysis: null,
      relationshipStatus: r.relationshipStatus,
    }))
  }
  async read(id: string, signal?: AbortSignal, episode?: number): Promise<StudioWorld> {
    this.checkSession()
    uuid.parse(id)
    const query = episode === undefined ? '' : '?episode=' + episode
    const loaded=world(await this.request('/' + id + query, draft, 'GET', undefined, signal), id)
    this.remember(loaded,episode)
    return loaded
  }
  async readSummary(id: string, signal?: AbortSignal, episode?: number) {
    this.checkSession()
    uuid.parse(id)
    const query = new URLSearchParams()
    if (episode !== undefined) query.set('episode', String(episode))
    query.set('view', 'summary')
    const parsed = await this.request('/' + id + '?' + query, summaryDraft, 'GET', undefined, signal)
    const loaded = world(parsed, id)
    this.remember(loaded, episode)
    return { world: loaded, relationshipCount: parsed.relationshipCount, relationshipDegrees: parsed.relationshipDegrees ?? null }
  }
  async readCard(id: string, cardId: string, episode?: number, signal?: AbortSignal) {
    this.checkSession()
    uuid.parse(id)
    uuid.parse(cardId)
    const query = episode === undefined ? '' : '?episode=' + episode
    const key = this.baselineKey(id, episode)
    const generation = this.baselineGen.get(key)
    const row = cardRow((await this.request('/' + id + '/cards/' + cardId + query, cardResponse, 'GET', undefined, signal)).card)
    if (this.baselineGen.get(key) === generation) this.adoptCard(id, episode, row)
    return row
  }
  async readCardRelations(id: string, cardId: string, episode?: number, signal?: AbortSignal) {
    this.checkSession()
    uuid.parse(id)
    uuid.parse(cardId)
    const query = episode === undefined ? '' : '?episode=' + episode
    const parsed = await this.request('/' + id + '/cards/' + cardId + '/relationships' + query, relationBundle, 'GET', undefined, signal)
    return relationSettings(parsed.relationships, parsed.relationshipEpisodes)
  }
  async queryRelations(id: string, cardIds: string[], episode?: number, signal?: AbortSignal) {
    this.checkSession()
    uuid.parse(id)
    for (const cardId of cardIds) uuid.parse(cardId)
    const parsed = await this.request('/' + id + '/relationships/query', relationQuery, 'POST', JSON.stringify({ episode: episode ?? null, cardIds }), signal)
    return { relationships: relationSettings(parsed.relationships, parsed.relationshipEpisodes), truncated: parsed.truncated }
  }
  /** 공개 범위·장르는 초안 저장과 별개로 바로 적용된다. 공개로 설정해도 확정 버전이 없으면 `listed`가 false다. */
  async setPublication(id: string, publication: WorldPublicationInput, signal?: AbortSignal): Promise<WorldPublication> {
    this.checkSession()
    uuid.parse(id)
    const body = JSON.stringify({ visibility: publication.visibility, genre: publication.genre })
    const result = await this.request('/' + id + '/publication', publicationResult, 'PUT', body, signal)
    if (result.worldId !== id) throw invalid()
    return result
  }
  /** 세계관 표지(소유자): 업로드·교체는 multipart `file` PUT, 삭제는 DELETE(204), 읽기는 이미지 바이트 GET이다. 형식·크기 오류(422)와 없는 세계관(404)은 서버의 detail을 그대로 알린다. */
  async setCover(id: string, file: File, signal?: AbortSignal): Promise<void> {
    this.checkSession()
    uuid.parse(id)
    const form = new FormData()
    form.append('file', file)
    const result = await this.request('/' + id + '/cover', coverResult, 'PUT', form, signal)
    if (result.worldId !== id) throw invalid()
  }
  async removeCover(id: string, signal?: AbortSignal): Promise<void> {
    this.checkSession()
    uuid.parse(id)
    await this.request('/' + id + '/cover', z.undefined(), 'DELETE', undefined, signal)
  }
  async readCover(id: string, signal?: AbortSignal, thumb = false): Promise<Blob> {
    this.checkSession()
    uuid.parse(id)
    const response = await this.send('/' + id + '/cover' + (thumb ? '?size=thumb' : ''), 'GET', undefined, signal)
    if (!response.ok) throw new Error(response.status === 404 ? '표지를 찾을 수 없어요.' : '표지를 불러오지 못했어요.')
    const blob = await response.blob()
    if (!blob.size) throw new Error('표지 이미지 응답을 확인할 수 없어요.')
    return blob
  }
  /**
   * 설정 카드 대표 이미지(소유자): multipart `file` POST로 올리고 새 이미지 id를 돌려준다. 카드에 붙이는 일은 이 호출이 아니라 초안 저장(카드의 `imageId`)이 한다.
   * 올린 이미지는 바뀌지 않아 교체는 새로 올리는 것이다. 형식·크기 오류(422)와 없는 세계관(404)은 서버의 detail을 그대로 알린다.
   */
  async uploadCardImage(id: string, file: File, signal?: AbortSignal): Promise<string> {
    this.checkSession()
    uuid.parse(id)
    const form = new FormData()
    form.append('file', file)
    return (await this.request('/' + id + '/card-images', cardImageResult, 'POST', form, signal)).imageId
  }
  async readCardImage(id: string, imageId: string, signal?: AbortSignal): Promise<Blob> {
    this.checkSession()
    uuid.parse(id)
    uuid.parse(imageId)
    const response = await this.send('/' + id + '/card-images/' + imageId, 'GET', undefined, signal)
    if (!response.ok) throw new Error(response.status === 404 ? '이미지를 찾을 수 없어요.' : '이미지를 불러오지 못했어요.')
    const blob = await response.blob()
    if (!blob.size) throw new Error('이미지 응답을 확인할 수 없어요.')
    return blob
  }
  async create(name: string, description: string, signal?: AbortSignal): Promise<StudioWorld> {
    this.checkSession()
    if (
      this.pendingCreate &&
      (this.pendingCreate.name !== name || this.pendingCreate.description !== description)
    ) throw new Error('생성 완료가 미확인입니다. 같은 입력으로 생성 요청을 다시 시도하세요.')
    const body = this.pendingCreate ?? { id: crypto.randomUUID(), name, description }
    this.pendingCreate = body
    try {
      const saved = world(
        await this.request('', draft, 'POST', JSON.stringify(body), signal),
        body.id,
      )
      this.pendingCreate = undefined
      this.remember(saved)
      return saved
    } catch (error) {
      if (error instanceof Error && error.cause === 'WORLD_WRITE_REJECTED') {
        this.pendingCreate = undefined
      }
      throw error
    }
  }
  async saveStudioSummary(value: StudioWorld, signal?: AbortSignal, episode?: number) {
    const saved = await this.saveStudio(value, signal, episode, true)
    return Object.assign(saved, { relationshipDegrees: (saved as { relationshipDegrees?: Record<string, number> | null }).relationshipDegrees ?? null })
  }
  async saveStudio(value: StudioWorld, signal?: AbortSignal, episode?: number, summary = false): Promise<StudioWorld> {
    this.checkSession()
    uuid.parse(value.id)
    // 회차도 같은 입력의 일부다: 미확인 저장을 다른 회차로 바꿔 덮어쓰지 않는다(undefined는 직렬화에서 빠져 회차 없는 입력은 그대로다).
    const input = JSON.stringify({
      id: value.id,
      name: value.name,
      description: value.description,
      version: value.version,
      settings: value.settings,
      episode,
    })
    const previous = this.pending.get(value.id)
    if (previous && previous.input !== input) {
      throw new Error(
        '저장 완료가 미확인입니다. 먼저 같은 입력으로 다시 저장하세요. 변경된 입력으로 미완료 요청을 덮어쓰지 않습니다.',
      )
    }
    let body=previous?.body
    if(!body){
      const baseline=this.baselines.get(this.baselineKey(value.id,episode))
      if(!baseline || baseline.version!==value.version) throw new Error('저장 기준을 확인할 수 없어요. 입력을 보존하고 같은 회차의 최신 세계관을 다시 불러와 주세요.',{cause:'WORLD_WRITE_REJECTED'})
      const before=new Map(baseline.settings.map(row=>[row.item.id,row]))
      const after=new Map(value.settings.map(row=>[row.item.id,row]))
      if(after.size!==value.settings.length)throw new Error('설정 ID가 중복되어 저장할 수 없어요.',{cause:'WORLD_WRITE_REJECTED'})
      const changed=value.settings.filter(row=>JSON.stringify(row)!==JSON.stringify(before.get(row.item.id)))
      const removed=baseline.settings.filter(row=>!after.has(row.item.id) || (row.item.kind==='relation')!==(after.get(row.item.id)?.item.kind==='relation'))
      const cards=[...changed.filter(row=>row.item.kind!=='relation').map(row=>({row,lifecycle:'active'})),...removed.filter(row=>row.item.kind!=='relation').map(row=>({row,lifecycle:'removed'}))]
      const relationships=[...changed.filter(row=>row.item.kind==='relation').map(row=>relationship(row)),...removed.filter(row=>row.item.kind==='relation').map(row=>({...relationship(row),lifecycle:'removed' as const}))]
      if (cards.some(({ row }) => row.lite)) throw new Error('대규모 세계관에서는 아직 지원하지 않아요', { cause: 'WORLD_WRITE_REJECTED' })
      // 요약 저장은 기준에 있던 관계를 하나라도 지우면 서버의 그 관계가 사라진다.
      if(summary && relationships.some(row=>row.lifecycle==='removed')) throw new Error('대규모 세계관에서는 아직 지원하지 않아요',{cause:'WORLD_WRITE_REJECTED'})
      // 「동일 인물」은 회차가 정하는 정체 공개라 새로 쓰거나 바꾸거나 끝내는 저장은 회차가 있어야 한다(서버도 422): 새로 쓰거나 바꾸는 것은 자기 N화부터가, 끝내는 것은 요청 회차가 정한다. 소설을 연결하지 않은 세계관은 1화뿐이라 요청 회차를 1로 보낸다(#485).
      const identityTouched=relationships.some(r=>r.category==='identity')
      // 새로 쓰거나 바꾸는 「동일 인물」은 자기 N화부터가 회차를 정하고(아래 timed), 끝내는 것(삭제)은 요청 회차가 정한다(DEC-54 2단계).
      const identityEnded=relationships.some(r=>r.category==='identity'&&r.lifecycle==='removed')
      const savedAt=episode ?? (identityTouched && !baseline.linkedWorkId ? 1 : undefined)
      // 설정을 지우는 저장은 회차를 지정할 수 없는데(서버 422) 「동일 인물」을 끝내는 저장은 요청 회차가 있어야 한다(미연결 세계관은 1). 관계와 상관없는 설정 삭제도 같은 저장에 담을 수 없다.
      // ponytail: 새로 쓰거나 바꾸는 「동일 인물」은 자기 N화부터로 회차가 정해져 연결된 세계관에서는 설정 삭제와 함께 보내도 서버가 받지만, 기존 규칙대로 나눠 저장하게 한다(필요하면 풀기).
      if(identityTouched && cards.some(c=>c.lifecycle==='removed'))throw new Error('「동일 인물」 관계를 새로 쓰거나 바꾸거나 끝내는 저장은 설정 삭제와 함께 보낼 수 없어요. 한쪽을 먼저 저장한 뒤 나머지를 저장해 주세요(이어진 「동일 인물」이 있는 설정은 관계를 먼저 지우세요). 입력은 보존했어요.',{cause:'WORLD_WRITE_REJECTED'})
      if(identityEnded && savedAt===undefined)throw new Error('「동일 인물」 관계를 끝내려면 끝낼 회차를 정해야 해요. 관계도 위 "관계 기준" 칸에서 회차를 정한 뒤 다시 저장해 주세요. 입력은 보존했어요.',{cause:'WORLD_WRITE_REJECTED'})
      // 관계마다의 N화부터: 바뀐 관계만 자기 회차로 기록한다. 소설을 연결한 세계관은 회차가 필수이고, 연결하지 않은 세계관은 1화 하나뿐이다(이미 있는 관계는 자기 시작 회차를 지킨다).
      const timed:Record<string,number>={}
      for(const row of changed.filter(r=>r.item.kind==='relation')){
        const from=row.item.fromEpisode ?? (baseline.linkedWorkId ? undefined : 1)
        if(from===undefined || invalidRelationFrom(row.item))throw new Error(`‘${row.item.title}’ 관계: ${RELATION_FROM_ERROR} 입력은 보존했어요.`,{cause:'WORLD_WRITE_REJECTED'})
        timed[row.item.id]=from
      }
      if(cards.length>1000 || relationships.length>1000)throw new Error('한 번에 저장할 수 있는 변경 한도를 넘었어요. 입력을 보존하고 변경을 줄여 주세요.',{cause:'WORLD_WRITE_REJECTED'})
      body=JSON.stringify({
        expectedDraftRevision: value.version,
        key: crypto.randomUUID(),
        replace: false,
        episode: savedAt,
        name: value.name,
        description: value.description,
        cards: cards.map(({row,lifecycle}) => ({
          id: row.item.id,
          title: row.item.title,
          body: row.item.text,
          cardType: cardType(row),
          areaCode: row.item.category,
          classification: row.userCategory,
          aliases: row.aliases ?? [],
          tags: row.tags,
          semanticMetadata: metadataOf(row),
          visibility: row.visibility ?? 'private',
          lifecycle,
        })),
        relationships,
        ...(Object.keys(timed).length>0&&{relationshipEpisodes:timed}),
      })
      // 서버 재직렬화의 null 필드와 UTF-16 이스케이프에 여유를 둔다.
      const size=new TextEncoder().encode(body.replace(/[\uD800-\uDFFF]/g,c=>`\\u${c.charCodeAt(0).toString(16).padStart(4,'0')}`)).length
      if(size>1_999_000)throw new Error('한 번에 저장할 수 있는 요청 크기 한도를 넘었어요. 입력을 보존하고 변경을 줄여 주세요.',{cause:'WORLD_WRITE_REJECTED'})
    }
    this.pending.set(value.id, { input, body })
    try {
      const path = '/' + value.id + '/draft' + (summary ? '?view=summary' : '')
      const summaryParsed = summary ? await this.request(path, summaryDraft, 'PUT', body, signal) : null
      const parsed = world(summaryParsed ?? await this.request(path, draft, 'PUT', body, signal), value.id)
      const saved = summary ? mergeLoadedCards(value, parsed) : parsed
      if (summary) Object.assign(saved, { relationshipDegrees: summaryParsed?.relationshipDegrees ?? null })
      if (saved.version !== value.version + 1) throw invalid()
      this.pending.delete(value.id)
      this.remember(saved,episode)
      return saved
    } catch (error) {
      if (error instanceof Error && error.cause === 'WORLD_WRITE_REJECTED') {
        this.pending.delete(value.id)
      }
      throw error
    }
  }
}
