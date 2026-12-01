import { z } from 'zod'

import type { CharacterSimulation } from '../../domain/entities/characterSimulation'
import type { ChatEvent, ChatFeedback, ChatHistory, ChatMessageInput, ChatPlanRevision, ChatRating, ChatReply, ChatReview, ChatSession, ChatStep, ChatWorld, ChatWorldReview, PendingAction } from '../../domain/entities/writingChat'
import type { WritingChatRepository } from '../../domain/repositories/WritingChatRepository'
import { SessionExpired } from '../../domain/repositories/ProfileRepository'
import { authVersion, protectedRequest } from '../api/auth'
import { csrf } from '../api/csrf'
import { HttpEpisodeRepository } from './HttpEpisodeRepository'

// 인물 시뮬레이션(#58) 단계 결과. 계약 'SSE·응답' JSON 그대로이고 열거값도 계약의 값만 받는다.
// 무대 필드(kind·pov·editedByAuthor·notes)는 이전 체크포인트에 없을 수 있어 없으면 '전지적 시점의 고치지 않은 인물 줄·끼어들기 없음'으로 읽는다.
const pov = z.union([z.literal('omniscient'), z.templateLiteral(['limited:', z.string()]), z.templateLiteral(['first:', z.string()])]).default('omniscient')
// 검사 전 초안(#1052). 없으면 빈 배열. 턴 시점(pov)과 달리 표시용 문자열이다.
const simulationDraft = z.object({
  index: z.number().int(),
  kind: z.enum(['narration', 'character', 'monologue']),
  characterId: z.string().nullable(),
  characterName: z.string().nullable(),
  pov: z.string(),
  prose: z.string(),
  attempt: z.number().int().nonnegative(),
  status: z.enum(['writing', 'checking']),
})
const simulation: z.ZodType<CharacterSimulation> = z.object({
  mode: z.enum(['if', 'flow']),
  premise: z.string().nullish(),
  beats: z.array(z.object({ index: z.number().int(), text: z.string(), status: z.enum(['done', 'pending', 'rejected']), rejectedBy: z.string().nullish() })),
  turns: z.array(z.object({
    index: z.number().int(), kind: z.enum(['narration', 'character', 'monologue']).default('character'), pov,
    characterId: z.string().nullish().transform((id) => id ?? null), characterName: z.string(), prose: z.string(),
    checks: z.array(z.object({ kind: z.enum(['knowledge_leak', 'voice_mix', 'relation', 'premise', 'beat']), passed: z.boolean(), detail: z.string() })),
    regenerated: z.number().int().nonnegative(),
    evidence: z.array(z.object({ ref: z.string(), source: z.enum(['graph', 'manuscript', 'bm25']) })),
    editedByAuthor: z.boolean().default(false),
  })),
  drafts: z.array(simulationDraft).default([]),
  notes: z.array(z.object({ afterTurn: z.number().int(), text: z.string() })).default([]),
  status: z.enum(['running', 'paused', 'completed', 'stopped', 'failed']),
  stopReason: z.string().nullish(),
  notice: z.string().nullish(),
})
const BAD_SIMULATION = '인물 시뮬레이션 결과 형식을 확인할 수 없어요.'

const stepFields = {
  when: z.enum(['always', 'if_issues_found']).optional(),
  task: z.enum(['plan', 'draft', 'patch', 'revise_plan', 'check', 'enrich', 'impact', 'web', 'platform']).nullish(), // 앞 넷은 writing_editing, 다음 셋은 world, web·platform은 research 단계의 작업이다
  status: z.enum(['completed', 'failed', 'not_started', 'skipped']),
  error: z.string().nullish(),
  approval: z.enum(['approved', 'declined']).nullish(),
  applied: z.object({ episode: z.number().int(), revision: z.number().int() }).nullish(),
  selected: z.array(z.number().int().nonnegative()).nullish(), // World 보강 제안 중 골라 반영한 번호(#795)
  source: z.literal('previous_turn').nullish(), // 이전 턴에서 복사해 보이는 단계(#924)
}
// 원고 검수(#59) 단계 결과. AI ReviewResponse 중 화면이 쓰는 값만 계약의 열거값으로 받는다.
const manuscriptReview: z.ZodType<ChatReview> = z.object({
  check: z.enum(['mechanical', 'semantic', 'both']), episode: z.number().int(), revision: z.number().int(), gaps: z.array(z.string()),
  candidate: z.object({ selection: z.object({ start: z.number().int().nonnegative(), end: z.number().int().nonnegative() }).nullable() }).optional(),
  findings: z.array(z.object({
    category: z.string(), quote: z.string(), reason: z.string(), status: z.enum(['confirmed', 'suspected', 'undeterminable']),
    evidenceRefs: z.array(z.string()), suggestion: z.string(), start: z.number().int().nullable(), end: z.number().int().nullable(),
  })),
})
const BAD_REVIEW = '원고 검수 결과 형식을 확인할 수 없어요.'
// 설정집 검토 단계 결과. 웹 조사와 같은 findings 키라 따로 검증하지 않으면 웹 조사 모양으로 읽혀 응답 전체가 형식 오류가 된다.
const worldReview: z.ZodType<ChatWorldReview> = z.object({
  reviewedCards: z.number().int().nonnegative(),
  findings: z.array(z.object({ kind: z.enum(['contradiction', 'doc_role', 'missing_info', 'other']), message: z.string() })),
})
const BAD_WORLD_REVIEW = '설정집 검토 결과 형식을 확인할 수 없어요.'
// World 단계(#546) 결과. task마다 모양이 달라 단계의 task로 고르고(check는 설정집 검토와 같은 모양), 알 수 없는 task는 어느 모양인지 몰라 실패로 본다.
const worldFix = z.object({
  cardId: z.string(), cardTitle: z.string(), target: z.enum(['body', 'soul', 'goal', 'episode']),
  episode: z.number().int().nonnegative().nullish().transform((n) => n ?? null), text: z.string(),
})
const worldResults: Record<string, z.ZodType<ChatWorld>> = {
  check: worldReview.transform((r) => ({ task: 'check' as const, ...r })),
  enrich: z.object({ fixes: z.array(worldFix), note: z.string() }).transform((r) => ({ task: 'enrich' as const, ...r })),
  impact: z.object({
    affected: z.array(z.object({ title: z.string(), reason: z.string(), certainty: z.enum(['confirmed', 'inferred']) })),
    conflicts: z.array(z.string()), gaps: z.array(z.string()),
  }).transform((r) => ({ task: 'impact' as const, ...r })),
}
const BAD_WORLD = '세계관 결과 형식을 확인할 수 없어요.'
// 계획 수정안(#578) 단계 결과. AI PlanRevision 중 화면이 쓰는 값(대상 종류·변경 전·후)만 받는다. 수정 범위는 제목·내용뿐이다.
const planText = z.object({ title: z.string(), content: z.string() })
const planRevision: z.ZodType<ChatPlanRevision> = z.object({ kind: z.enum(['plot', 'scene']), before: planText, after: planText })
const BAD_PLAN_REVISION = '계획 수정안 형식을 확인할 수 없어요.'
// 심의 등급 단계 결과. AI RatingResponse 중 화면이 쓰는 값만 계약의 열거값으로 받는다.
const ratingVerdict = z.enum(['adult', 'general', 'needsReview'])
const rating: z.ZodType<ChatRating> = z.object({
  verdict: ratingVerdict, prohibited: z.boolean(),
  episodes: z.array(z.object({
    episode: z.number().int(), verdict: ratingVerdict.nullable(), prohibited: z.boolean(), error: z.string().nullable(),
    assessments: z.array(z.object({ criterion: z.enum(['sexual', 'violence', 'crime', 'drug', 'gambling', 'language', 'other']), level: z.number().int().min(0).max(3), quotes: z.array(z.string()), rationale: z.string() })),
  })),
})
const BAD_RATING = '심의 등급 결과 형식을 확인할 수 없어요.'
// 전개 기획(#387)의 계획. 기획 결과(plans)와 바로 쓴 원고가 쓴 계획(plan)이 같은 모양이다.
const beatPlan = z.object({ title: z.string(), beats: z.array(z.string()) })

// 시뮬레이션·검수 단계는 결과가 객체가 아니어도(문자열·배열·숫자) 이 단계만 실패로 바꿔야 해서 결과를 transform이 따로 검증한다.
// 결과를 객체로 먼저 검사하면 그 실패가 transform 앞에서 응답 전체의 형식 오류가 된다.
const typedStep = <T,>(feature: z.ZodType<string>, schema: z.ZodType<T> | ((task: ChatStep['task']) => z.ZodType<T> | undefined), key: 'simulation' | 'manuscriptReview' | 'rating' | 'worldReview' | 'world' | 'planRevision', bad: string, only?: ChatStep['task']) =>
  // only가 있으면 그 작업의 단계만 받는다(다른 작업은 다음 후보 스키마로 넘어간다).
  z.object({ feature, ...stepFields, result: z.unknown() }).refine((raw) => !only || raw.task === only).transform((raw): ChatStep => {
    const { result, ...rest } = raw
    // 완료됐다는 단계는 결과가 있어야 한다. 아직 시작 전·서버가 실패로 보낸 결과 없는 단계는 그대로 둔다.
    if (!result && raw.status !== 'completed') return rest
    // 함수 스키마는 단계의 task로 결과 모양을 고른다(world). 고를 수 없으면 형식 오류와 같다.
    const parsed = (typeof schema === 'function' ? schema(raw.task) : schema)?.safeParse(result)
    if (parsed?.success) return { ...rest, [key]: parsed.data }
    // 형식이 어긋나면 가짜 결과를 만들지 않고 일반 단계처럼 실패를 보인다. 서버가 이미 보낸 실패 사유는 지킨다.
    return { ...rest, status: 'failed', error: (raw.status === 'failed' && raw.error) || bad }
  })
const step: z.ZodType<ChatStep> = z.union([typedStep(z.literal('character_simulation'), simulation, 'simulation', BAD_SIMULATION),
  typedStep(z.literal(['manuscript_review', 'review']).transform(() => 'manuscript_review'), manuscriptReview, 'manuscriptReview', BAD_REVIEW),
  typedStep(z.literal('rating'), rating, 'rating', BAD_RATING),
  typedStep(z.literal('world_review'), worldReview, 'worldReview', BAD_WORLD_REVIEW),
  typedStep(z.literal('world'), (task) => (task ? worldResults[task] : undefined), 'world', BAD_WORLD),
  typedStep(z.literal('writing_editing'), planRevision, 'planRevision', BAD_PLAN_REVISION, 'revise_plan'), z.object({
  feature: z.string(),
  ...stepFields,
  result: z.looseObject({
    tool: z.string().optional(), label: z.string().optional(), // content_action 단계(#554)
    claims: z.array(z.object({ text: z.string() })).optional(),
    gaps: z.array(z.string()).optional(),
    text: z.string().optional(),
    before: z.string().optional(),
    after: z.string().optional(),
    findings: z.array(z.object({ text: z.string(), verdict: z.string(), sourceUrls: z.array(z.string()) })).optional(),
    references: z.array(z.object({ worldId: z.string(), worldName: z.string(), cardId: z.string(), cardTitle: z.string(), authorNickname: z.string(), note: z.string() })).optional(),
    plans: z.array(beatPlan).optional(),
    notes: z.array(z.string()).optional(),
    plan: beatPlan.nullish(),
  }).nullish(),
})])
// Content 쓰기 도구 승인 대기(#554): 실제 실행할 도구와 인자다.
const pendingAction: z.ZodType<PendingAction> = z.object({ tool: z.string(), label: z.string(), args: z.record(z.string(), z.unknown()) })
// 옛 대화 기록의 기능 키(#499 review, #545 web_research)를 지금 키로 바꾼다.
const RENAMED_FEATURES = new Map([['review', 'manuscript_review'], ['web_research', 'research']])
const featureKey = z.string().transform((feature) => RENAMED_FEATURES.get(feature) ?? feature)
const reply: z.ZodType<ChatReply> = z.object({
  status: z.enum(['completed', 'failed', 'clarify', 'rejected', 'unsupported', 'needs_input', 'waiting', 'cancelled']),
  message: z.string().nullish(),
  steps: z.array(step),
  missingInputs: z.array(featureKey),
  awaitingApproval: z.string().nullish(),
  awaitingScene: z.string().nullish(),
  approvalEpisode: z.number().int().positive().nullish(),
  pendingAction: pendingAction.nullish(),
  choices: z.array(z.object({ label: z.string(), message: z.string(), form: z.enum(['simulation', 'world']).nullish() })).default([]),
  rewritesLeft: z.number().int().nonnegative().nullish(),
})
const session: z.ZodType<ChatSession> = z.object({ threadId: z.string(), title: z.string(), updatedAt: z.string() })
const history: z.ZodType<ChatHistory> = z.object({
  threadId: z.string(), title: z.string(),
  turns: z.array(z.object({ request: z.string(), reply: reply.nullable(), attachments: z.array(z.object({ name: z.string(), kind: z.enum(['image', 'text']) })).optional(), feedback: z.enum(['up', 'down']).nullish() })),
})
const events = {
  plan: z.object({ steps: z.array(step) }).transform((d) => ({ type: 'plan' as const, ...d })),
  started: z.object({ feature: featureKey }).transform((d) => ({ type: 'started' as const, ...d })),
  step: step.transform((s) => ({ type: 'step' as const, step: s })),
  answer: z.object({ delta: z.string().nullable() }).transform((d) => ({ type: 'answer' as const, ...d })),
  activity: z.object({ id: z.string(), label: z.string(), target: z.string().nullish(), status: z.enum(['running', 'done', 'failed']) })
    .transform((activity) => ({ type: 'activity' as const, activity })),
  waiting: z.object({ steps: z.array(step), missingInputs: z.array(featureKey).default([]), awaitingApproval: z.string().nullish(), awaitingScene: z.string().nullish(), pendingAction: pendingAction.nullish(),
    rewritesLeft: z.number().int().nonnegative().nullish() }).transform((d) => ({ type: 'waiting' as const, ...d })),
  done: reply.transform((r) => ({ type: 'done' as const, reply: r })),
  error: z.object({ message: z.string() }).transform((d) => ({ type: 'error' as const, ...d })),
}
const CUT = '응답이 중간에 끊겼어요. 대화를 다시 불러와 저장된 내용을 확인해 주세요.'
// 오케스트레이션 상한(3분)보다 조금 길게 기다린다. 넘으면 끊고 저장 여부는 이력으로 확인한다.
const STREAM_TIMEOUT = 200_000

const sessions = (workId: string) => `/works/${encodeURIComponent(workId)}/chat/sessions`
const one = (workId: string, threadId: string) => `${sessions(workId)}/${encodeURIComponent(threadId)}`

/** SSE 블록 하나(`event:`·`data:` 줄)를 이벤트로. `:` 주석(연결 유지)과 모르는 이벤트는 버린다. */
function parse(block: string): ChatEvent | null {
  let name = 'message'
  const data: string[] = []
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith('event:')) name = line.slice(6).trim()
    else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
  }
  if (!Object.hasOwn(events, name) || !data.length) return null
  const schema = events[name as keyof typeof events]
  let value: unknown
  try { value = JSON.parse(data.join('\n')) } catch { value = undefined }
  const parsed = schema.safeParse(value)
  if (parsed.success) return parsed.data
  // 진행 목록(#784)은 표시용이라 형식이 어긋난 줄만 버린다. 턴 결과(plan·step·done 등)의 형식 오류는 숨기지 않는다.
  return name === 'activity' ? null : { type: 'error', message: '서버 응답 형식을 확인할 수 없어요.' }
}

/** 집필 AI 채팅 세션 API. 일반 요청은 HttpEpisodeRepository.request(Bearer·CSRF·오류 문구)를, 전송은 fetch 스트림을 쓴다. */
export class HttpWritingChatRepository implements WritingChatRepository {
  private readonly api: HttpEpisodeRepository
  private readonly fetcher?: typeof fetch
  constructor(fetcher?: typeof fetch) { this.fetcher = fetcher; this.api = new HttpEpisodeRepository(fetcher) }

  sessions(workId: string, signal?: AbortSignal) { return this.api.request(sessions(workId), z.array(session), 'GET', undefined, signal) }
  async open(workId: string, signal?: AbortSignal) {
    return (await this.api.request(sessions(workId), z.object({ threadId: z.string() }), 'POST', undefined, signal)).threadId
  }
  history(workId: string, threadId: string, signal?: AbortSignal) { return this.api.request(one(workId, threadId), history, 'GET', undefined, signal) }
  rename(workId: string, threadId: string, title: string) { return this.api.request(one(workId, threadId), z.undefined(), 'PATCH', { title }) }
  remove(workId: string, threadId: string) { return this.api.request(one(workId, threadId), z.undefined(), 'DELETE') }
  truncate(workId: string, threadId: string, index: number) {
    return this.api.request(`${one(workId, threadId)}/messages/${index}`, z.undefined(), 'DELETE')
  }
  feedback(workId: string, threadId: string, index: number, value: ChatFeedback | null) {
    return this.api.request(`${one(workId, threadId)}/messages/${index}/feedback`, z.undefined(), 'PUT', { feedback: value })
  }

  async send(workId: string, threadId: string, input: ChatMessageInput, onEvent: (event: ChatEvent) => void, signal?: AbortSignal, editIndex?: number) {
    const version = authVersion()
    const requestSignal = signal ? AbortSignal.any([signal, AbortSignal.timeout(STREAM_TIMEOUT)]) : AbortSignal.timeout(STREAM_TIMEOUT)
    const method = editIndex === undefined ? 'POST' : 'PUT'
    const path = `/api/v1${one(workId, threadId)}/messages${editIndex === undefined ? '' : `/${editIndex}`}`
    let response: Response
    try {
      response = await protectedRequest(path, {
        method, signal: requestSignal, body: JSON.stringify(input),
        headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream', 'X-CSRF-TOKEN': await csrf(requestSignal) },
      }, version, false, { fetcher: this.fetcher, allowHttpError: true })
    } catch (error) {
      if (error instanceof SessionExpired) throw new SessionExpired('서버 인증이 필요합니다. 로그인한 뒤 다시 시도해 주세요.')
      throw error
    }
    if (!response.ok || !response.body) {
      const detail = z.object({ detail: z.string() }).safeParse(await response.json().catch(() => undefined))
      throw new Error(detail.success ? detail.data.detail : '집필 AI에 보내지 못했어요. 잠시 후 다시 시도해 주세요.')
    }
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
    let buffer = '', finished = false
    for (;;) {
      const { value, done } = await reader.read().catch((error: unknown) => {
        if (signal?.aborted) throw error
        return { value: undefined, done: true as const } // 네트워크 끊김·시간 초과는 브라우저 오류 원문 대신 아래의 끊김 안내로 끝낸다.
      })
      if (done) break
      buffer += value
      const blocks = buffer.split(/\r?\n\r?\n/)
      buffer = blocks.pop() ?? ''
      for (const block of blocks) {
        const event = parse(block)
        if (!event) continue
        finished ||= event.type === 'done' || event.type === 'error'
        onEvent(event)
      }
    }
    if (!finished) onEvent({ type: 'error', message: CUT })
  }
}
