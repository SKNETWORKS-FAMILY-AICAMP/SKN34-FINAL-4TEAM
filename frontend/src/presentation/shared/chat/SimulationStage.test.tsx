// @vitest-environment jsdom
// 시뮬레이션 무대(#58): 공용 채팅 ViewModel + 무대 ViewModel + 무대 화면을 가짜 서버(턴마다 SSE를 흘리고 체크포인트를 갱신)와 함께 검증한다.
import { act, cleanup, fireEvent, render, renderHook, screen, waitFor, within } from '@testing-library/react'
import { Provider } from 'react-redux'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { createAppStore } from '../../../app/store'
import { sceneLine, type CharacterSimulation, type SimulationDraft, type SimulationTurn } from '../../../domain/entities/characterSimulation'
import type { StoryPlan } from '../../../domain/entities/storyPlan'
import type { StudioSetting } from '../../../domain/entities/studioWorld'
import { chatPage, type ChatBasis, type ChatEvent, type ChatMessageInput, type ChatPage, type ChatReply, type ChatStep } from '../../../domain/entities/writingChat'
import { SimulationStage } from './SimulationStage'
import { useSimulationStageViewModel } from './useSimulationStageViewModel'
import { useWritingChatViewModel } from './useWritingChatViewModel'

const { sessions, history, send, open, list, owned, readWorld, inherited, cardImage } = vi.hoisted(() => ({
  sessions: vi.fn(), history: vi.fn(), send: vi.fn(), open: vi.fn(), list: vi.fn(), owned: vi.fn(), readWorld: vi.fn(), inherited: vi.fn(), cardImage: vi.fn(),
}))
// 채팅은 실제 WritingChatUseCase(장면 조작·시작 값 검증·정리) 위에 가짜 Repository를 얹어 와이어에 닿는 값을 본다.
// 장면 계획(list)과 세계관(owned=내 세계관 목록, readWorld=카드 읽기, cardImage=카드 대표 이미지 읽기, inherited=Fork가 이어받는 원작 세계관)은 대역 UseCase다.
vi.mock('../../../app/appContainer', async () => {
  const { WritingChatUseCase } = await import('../../../domain/usecases/WritingChatUseCase')
  const chat = new WritingChatUseCase({ sessions, history, send, open } as never)
  const plans = { list }
  const worlds = { list: owned, read: readWorld, supportsCardImages: true, cardImage }
  const episodes = { inheritedWorld: inherited }
  return { appContainer: { resolve: (key: string) => (key === 'storyPlanUseCase' ? plans : key === 'worldStudioUseCase' ? worlds : key === 'episodeUseCase' ? episodes : chat) } }
})

// ── 시작 양식이 읽는 장면 계획과, 작품에 연결된 WorldStudio 세계관의 인물 카드 ──
// 인물 후보는 연결 세계관의 인물 카드다(레거시 설정집이 아니다): 카드 id가 서버가 검증하는 characterIds다.
// 기본은 IDENTITY.md(본문)·SOUL.md가 있고 GOAL.md는 비어 있는 인물이다(필수 문서는 둘이고 GOAL.md는 선택이라 그래도 고를 수 있다, #357·#624).
const card = (id: string, title: string, entityType = 'character', aliases: string[] = [], docs: { text?: string; soul?: string } = {}) =>
  ({ item: { id, title, kind: 'entity', entityType, text: docs.text ?? `${title} 본문` }, characterDocs: { soul: docs.soul ?? `${title} 말투`, goal: '', episodes: {} }, userCategory: '', tags: [], aliases }) as unknown as StudioSetting
const CHARACTERS = [{ id: 'c1', name: '카엘' }, { id: 'c2', name: '리안' }, { id: 'c3', name: '도윤' }, { id: 'c4', name: '서연' }, { id: 'c5', name: '하준' }, { id: 'c6', name: '지우' }, { id: 'c7', name: '민서' }]
const world = (settings: StudioSetting[] = [...CHARACTERS.map((c) => card(c.id, c.name)), card('p1', '성문', 'location')]) =>
  ({ id: 'world-1', name: '세계관', description: '', version: 1, linkedWorkId: 'w', settings, analysis: null })
// 내 세계관 목록의 한 줄(설정은 비어 온다). linkedWorkId가 이 작품(w)인 것이 연결 세계관이다.
const summary = (id: string, linkedWorkId: string | null) => ({ id, name: id, description: '', version: 1, linkedWorkId, settings: [], analysis: null })
const plan = (id: string, title: string, content: string, extra: Partial<StoryPlan> = {}): StoryPlan =>
  ({ id, workId: 'w', kind: 'scene', parentId: 'p1', title, content, episodeNumber: 4, characterIds: [], placeIds: [], revision: 1, episodeMissing: false, ...extra })

// ── 가짜 서버: 저장된 응답(체크포인트)과 요청마다의 동작 ──
const store: { request: string; reply: ChatReply | null } = { request: '', reply: null }
type Emit = (event: ChatEvent) => void
type Handler = (input: ChatMessageInput, emit: Emit) => void | Promise<void>
let handlers: Handler[] = []
const inputs = () => send.mock.calls.map((call) => call[2] as ChatMessageInput)
const resumes = () => inputs().map((input) => ('resume' in input ? input.resume : null))

const turn = (index: number, kind: 'narration' | 'character', name: string, prose: string, extra: Partial<SimulationTurn> = {}): SimulationTurn => ({
  index, kind, pov: 'omniscient', characterId: kind === 'narration' ? null : `c${index}`, characterName: name, prose,
  checks: kind === 'narration' ? [] : [{ kind: 'voice_mix', passed: true, detail: '말투가 같아요.' }],
  regenerated: 0, evidence: kind === 'narration' ? [] : [{ ref: 'card:1', source: 'graph' }], editedByAuthor: false, ...extra,
})
const narrate = (index: number, prose = '성문은 닫혀 있었다.') => turn(index, 'narration', '나레이션', prose)
const speak = (index: number, name = '카엘', prose = '"열어라."') => turn(index, 'character', name, prose)
const scene = (turns: SimulationTurn[], extra: Partial<CharacterSimulation> = {}): CharacterSimulation =>
  ({ mode: 'flow', premise: null, beats: [], turns, notes: [], status: 'paused', stopReason: null, ...extra })
const stepOf = (simulation: CharacterSimulation, extra: Partial<ChatStep> = {}): ChatStep => ({ feature: 'character_simulation', status: 'completed', simulation, ...extra })

/** 턴 하나를 만든 뒤 턴 사이 대기로 멈춘다(step → waiting → done, 체크포인트도 갱신). */
const pauseAt = (emit: Emit, simulation: CharacterSimulation) => {
  const steps = [stepOf(simulation)]
  store.reply = { status: 'waiting', steps, missingInputs: [], awaitingScene: 'character_simulation' }
  emit({ type: 'step', step: steps[0] })
  emit({ type: 'waiting', steps, missingInputs: [], awaitingScene: 'character_simulation' })
  emit({ type: 'done', reply: store.reply })
}
/** 장면이 끝나 작가의 승인을 기다린다. */
const reviewAt = (emit: Emit, simulation: CharacterSimulation) => {
  const steps = [stepOf(simulation)]
  store.reply = { status: 'waiting', steps, missingInputs: [], awaitingApproval: 'character_simulation', approvalEpisode: 4 }
  emit({ type: 'step', step: steps[0] })
  emit({ type: 'waiting', steps, missingInputs: [], awaitingApproval: 'character_simulation' })
  emit({ type: 'done', reply: store.reply })
}
const finish = (emit: Emit, simulation: CharacterSimulation, extra: Partial<ChatStep> = {}) => {
  store.reply = { status: 'completed', steps: [stepOf(simulation, extra)], missingInputs: [] }
  emit({ type: 'step', step: store.reply.steps[0] })
  emit({ type: 'done', reply: store.reply })
}
const serve = (...next: Handler[]) => { handlers = next }

// 근거(지식 상한)는 발행된 3화, 작가가 연 반영 회차는 발행 전 4화 초안이다(근거와 반영 회차가 묶여 4화가 아닌 3화에 반영되던 버그 시나리오).
const BASIS: ChatBasis = { episode: 3, episodeVersionId: 'v3', targetEpisode: 4 }
const onApplied = vi.fn()
function Host({ basis = BASIS, plansVersion = 0, startBlocker = '', getPage }: { basis?: ChatBasis | null; plansVersion?: number; startBlocker?: string; getPage?: () => ChatPage | undefined }) {
  const chat = useWritingChatViewModel('w', basis, onApplied, undefined, getPage)
  const stage = useSimulationStageViewModel(chat)
  return <>
    {/* 집필실처럼 상단 버튼은 시작 양식부터, 채팅의 무대 열기는 그 장면을 연다. */}
    <button type="button" onClick={() => stage.show(true)}>시뮬레이션</button>
    <button type="button" onClick={() => stage.show()}>무대 열기</button>
    {stage.open && <SimulationStage stage={stage} plansVersion={plansVersion} startBlocker={startBlocker} workId="w" episode={3} planEpisode={4} plotLink={<a href="/plot">플롯 화면</a>} onClose={stage.hide} />}
    <p data-testid="chat-line">{chat.simulation ? sceneLine(chat.simulation) : ''}</p>
  </>
}
const stage = () => screen.getByRole('region', { name: '인물 시뮬레이션 무대' })
const box = () => within(stage())
const lines = () => within(box().getByRole('list', { name: '장면 대본' })).getAllByRole('listitem').filter((li) => li.classList.contains('stage-turn'))
const PREMISE = '만약 카엘이 성문을 열었다면?'
/** 시작 양식(IF)을 채워 시작한다: 전제와 인물 한 명. 양식은 장면 계획·인물을 읽은 뒤에야 나온다. */
const begin = async (premise = PREMISE) => {
  fireEvent.click(screen.getByRole('button', { name: '시뮬레이션' }))
  fireEvent.change(await box().findByRole('textbox', { name: '전제' }), { target: { value: premise } })
  fireEvent.click(box().getByRole('checkbox', { name: '카엘' }))
  fireEvent.click(box().getByRole('button', { name: '시뮬레이션 시작' }))
}
const setup = (...next: Handler[]) => { serve(...next); return render(<Provider store={createAppStore()}><Host /></Provider>) }
const pause = (ms = 30) => act(async () => { await new Promise((resolve) => setTimeout(resolve, ms)) })
/** 서버를 거치지 않고 저장된 대화에서 시작한다(새로 고침 뒤). */
const reload = (reply: ChatReply) => { store.request = '시뮬레이션'; store.reply = reply; sessions.mockResolvedValue([{ threadId: 'a', title: '대화', updatedAt: '' }]) }

beforeEach(() => {
  store.request = ''; store.reply = null; handlers = []
  list.mockResolvedValue([])
  owned.mockResolvedValue([summary('world-other', 'other-work'), summary('world-1', 'w')])
  readWorld.mockResolvedValue(world())
  inherited.mockResolvedValue(null)
  sessions.mockResolvedValue([])
  open.mockResolvedValue('a')
  history.mockImplementation(async () => ({ threadId: 'a', title: '', turns: store.reply ? [{ request: store.request, reply: store.reply }] : [] }))
  send.mockImplementation(async (_work: string, _thread: string, input: ChatMessageInput, onEvent: Emit) => {
    if ('request' in input) store.request = input.request
    const next = handlers.shift()
    if (!next) throw new Error('예상하지 못한 요청')
    await next(input, onEvent)
  })
})
afterEach(() => { cleanup(); vi.resetAllMocks(); vi.restoreAllMocks(); vi.unstubAllGlobals() })

it('편집기 선택 글이 5,000자를 넘으면 무대 시작은 보내지 않고 그 이유를 보이며 직전 답을 답처럼 보이지 않는다(#639)', async () => {
  reload({ status: 'completed', steps: [], missingInputs: [], message: '직전 턴의 답' })
  const getPage = () => chatPage({ path: '/studio/w', kind: 'studio', episode: 3, selection: '가'.repeat(5001) })
  render(<Provider store={createAppStore()}><Host getPage={getPage} /></Provider>)
  await waitFor(() => expect(history).toHaveBeenCalled())
  await begin()
  expect((await box().findByText(/5,000자까지/)).getAttribute('role')).toBe('alert')
  expect(box().queryByText('직전 턴의 답')).toBeNull()
  expect(send).not.toHaveBeenCalled()
})

// ── 시작 양식(버튼 진입) ──
const openForm = async () => {
  fireEvent.click(screen.getByRole('button', { name: '시뮬레이션' }))
  await box().findByRole('group', { name: '시뮬레이션 방식' })
}
const startButton = () => box().getByRole('button', { name: '시뮬레이션 시작' }) as HTMLButtonElement
const pick = (...names: string[]) => names.forEach((name) => fireEvent.click(box().getByRole('checkbox', { name })))
const people = () => within(box().getByRole('group', { name: '참여 인물 (1~6명)' })).getAllByRole('checkbox') as HTMLInputElement[]
const beatValues = () => (box().getAllByRole('textbox', { name: /^비트 \d$/ }) as HTMLInputElement[]).map((input) => input.value)
const checkedPeople = () => people().filter((c) => c.checked).map((c) => c.labels?.[0]?.textContent)

it('시뮬레이션 버튼으로 무대를 열면 IF 양식이 먼저 나와 예시 placeholder의 전제와 세계관 인물 목록을 보이고, 전제·인물·동의가 갖춰져야 시작할 수 있다', async () => {
  setup()
  await openForm()
  expect((box().getByRole('radio', { name: /IF/ }) as HTMLInputElement).checked).toBe(true)
  const premise = box().getByRole('textbox', { name: '전제' }) as HTMLInputElement
  expect(premise.placeholder).toMatch(/만약 .*다면/)
  expect(premise.maxLength).toBe(500)
  // 장소 카드(성문)는 후보가 아니다. 인물은 게시판처럼 한 줄에 한 명, 한 쪽에 5명이다.
  expect(people().map((c) => c.labels?.[0]?.textContent)).toEqual(CHARACTERS.slice(0, 5).map((c) => c.name))
  expect(box().getByText('1/2쪽 · 7명')).toBeTruthy()
  fireEvent.click(box().getByRole('button', { name: '다음' }))
  expect(people().map((c) => c.labels?.[0]?.textContent)).toEqual(CHARACTERS.slice(5).map((c) => c.name))
  fireEvent.click(box().getByRole('button', { name: '이전' }))
  expect(startButton().disabled).toBe(true)
  fireEvent.change(premise, { target: { value: PREMISE } })
  pick('카엘')
  expect(box().queryByRole('checkbox', { name: /OpenAI/ })).toBeNull()
  expect(startButton().disabled).toBe(false)
  expect(list).toHaveBeenCalledWith('w', expect.anything())
  expect(send).not.toHaveBeenCalled()
})

// ── 근거 회차(지식 상한)와 반영 회차(작가가 연 회차)는 따로다 ──
it('근거 회차가 열린 회차와 다르면 시작 양식에 근거와 반영 회차를 한 줄로 알린다', async () => {
  setup()
  await openForm()
  expect(box().getByText('근거: 3화까지 / 반영: 4화 초안')).toBeTruthy()
})

it.each([
  ['근거와 열린 회차가 같으면', { episode: 4, episodeVersionId: 'v4', targetEpisode: 4 }],
  ['열린 회차를 모르면', { episode: 3, episodeVersionId: 'v3' }],
])('%s 근거·반영 안내 줄을 두지 않는다', async (_name, basis) => {
  render(<Provider store={createAppStore()}><Host basis={basis} /></Provider>)
  await openForm()
  expect(box().queryByText(/근거: .*반영:/)).toBeNull()
})

it('시작과 장면 조작·승인 요청 모두 근거 회차(episode·episodeVersionId)와 별도로 반영 회차(targetEpisode)를 싣는다', async () => {
  paused(narrate(0))
  setup((_input, emit) => { reviewAt(emit, scene([narrate(0)], { status: 'completed' })) }, (_input, emit) => { finish(emit, scene([narrate(0)], { status: 'completed' }), { applied: { episode: 4, revision: 2 } }) })
  await waitFor(() => expect(lines()).toHaveLength(1))
  fireEvent.click(box().getByRole('button', { name: '재생' }))
  await waitFor(() => expect(box().getByRole('button', { name: '원고에 반영' })).toBeTruthy())
  fireEvent.click(box().getByRole('button', { name: '원고에 반영' }))
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2))
  expect(inputs()[0]).toMatchObject({ episode: 3, episodeVersionId: 'v3', targetEpisode: 4, resume: { scene: { action: 'next' } } })
  expect(inputs()[1]).toMatchObject({ episode: 3, episodeVersionId: 'v3', targetEpisode: 4, resume: { approved: true } })
})

it('서버가 승인 대상 회차를 주지 않아도 반영 문구는 근거 회차가 아니라 열린 회차를 말한다', async () => {
  reload({ status: 'waiting', steps: [stepOf(scene([narrate(0)], { status: 'completed' }))], missingInputs: [], awaitingApproval: 'character_simulation', approvalEpisode: null })
  setup()
  const ask = await screen.findByRole('region', { name: '원고 반영' })
  expect(within(ask).getByText('이 장면을 4화 초안에 반영할까요?')).toBeTruthy()
  expect(within(ask).getByText(/승인하면 이 장면이 4화 초안 뒤에 이어 붙어요\./)).toBeTruthy()
  expect(within(ask).queryByText(/3화/)).toBeNull()
})

it('IF 시작은 operation과 simulation(전제·인물)을 싣고 요청 문장은 모드와 전제를 알린다(의도 분류를 건너뛴다)', async () => {
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0)])) }, () => {})
  await begin()
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(inputs()[0]).toEqual({
    ...BASIS, request: `IF 모드 시뮬레이션: ${PREMISE}`, operation: 'character_simulation',
    simulation: { mode: 'if', premise: PREMISE, characterIds: ['c1'] },
  })
  serve()
})

it('인물 검색은 검색 버튼이나 Enter로 이름·별칭을 거르고 첫 쪽으로 가며, 줄마다 모델 테라를 적는다', async () => {
  setup()
  await openForm()
  const search = box().getByRole('searchbox', { name: '인물 검색' })
  fireEvent.change(search, { target: { value: '민서' } })
  expect(people()).toHaveLength(5) // 누르기 전에는 거르지 않는다.
  fireEvent.click(box().getByRole('button', { name: '검색' }))
  expect(people().map((c) => c.labels?.[0]?.textContent)).toEqual(['민서'])
  expect(box().getAllByText('모델 · 테라')).toHaveLength(1)
  fireEvent.change(search, { target: { value: '없는 이름' } })
  fireEvent.keyDown(search, { key: 'Enter' })
  expect(box().getByText('검색 결과가 없어요.')).toBeTruthy()
})

it('참여 인물은 6명까지만 고를 수 있다', async () => {
  setup()
  await openForm()
  pick('카엘', '리안', '도윤', '서연', '하준')
  fireEvent.click(box().getByRole('button', { name: '다음' }))
  pick('지우')
  expect((box().getByRole('checkbox', { name: '민서' }) as HTMLInputElement).disabled).toBe(true)
  expect(box().getByText('고른 인물: 카엘, 리안, 도윤, 서연, 하준, 지우')).toBeTruthy()
  expect(box().getByText(/^6\/6명 선택/)).toBeTruthy()
  pick('지우')
  expect((box().getByRole('checkbox', { name: '민서' }) as HTMLInputElement).disabled).toBe(false)
})

it('요청을 기다리는 동안 시작 버튼을 잠그고 같은 요청을 다시 보내지 않는다', async () => {
  let release!: () => void
  setup(async () => { await new Promise<void>((resolve) => { release = resolve }) })
  await begin()
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(startButton().disabled).toBe(true)
  fireEvent.submit(box().getByRole('textbox', { name: '전제' }).closest('form')!)
  expect(send).toHaveBeenCalledTimes(1)
  serve(); await act(async () => { release() })
})

it('흐름 양식은 열린 회차의 장면 계획을 순서대로 비트로 보이고 비트에 이름이 나오는 인물 카드를 미리 고르며, 시작하면 비트와 카드 id를 싣는다', async () => {
  list.mockResolvedValue([
    plan('s1', '성문 대면', '카엘이 성문 앞에서 리안과 마주친다.', { characterIds: ['legacy-9'] }),
    plan('p0', '전체 줄거리', '플롯', { kind: 'plot', parentId: null, episodeNumber: null }),
    plan('s0', '다른 회차', '3화의 장면 도윤이 등장', { episodeNumber: 3 }),
    plan('s2', '협상', '두 사람이 조건을 흥정한다. 서연이 중재한다.'),
  ])
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0)])) }, () => {})
  await openForm()
  fireEvent.click(box().getByRole('radio', { name: /흐름/ }))
  expect(box().getByText(/4화 장면 계획 2개를 불러왔어요/)).toBeTruthy()
  expect(beatValues()).toEqual(['성문 대면: 카엘이 성문 앞에서 리안과 마주친다.', '협상: 두 사람이 조건을 흥정한다. 서연이 중재한다.'])
  expect(box().queryByRole('button', { name: '장면 계획으로 되돌리기' })).toBeNull()
  expect(checkedPeople()).toEqual(['카엘', '리안', '서연']) // 다른 회차 계획의 도윤은 비트가 아니라 고르지 않는다.
  pick('도윤') // 양식에서 인물을 고칠 수 있다.
  fireEvent.click(startButton())
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(inputs()[0]).toMatchObject({
    request: '흐름 모드 시뮬레이션: 장면 계획 2개', operation: 'character_simulation',
    simulation: { mode: 'flow', beats: ['성문 대면: 카엘이 성문 앞에서 리안과 마주친다.', '협상: 두 사람이 조건을 흥정한다. 서연이 중재한다.'], characterIds: ['c1', 'c2', 'c3', 'c4'] },
  })
  serve()
})

it('불러온 장면 계획 비트는 이 양식에서 고쳐 보낼 수 있고(플롯의 계획은 그대로), 되돌리기로 계획대로 돌아간다', async () => {
  list.mockResolvedValue([plan('s1', '성문 대면', '카엘이 리안과 마주친다.'), plan('s2', '협상', '조건을 흥정한다.')])
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0)])) }, () => {})
  await openForm()
  fireEvent.click(box().getByRole('radio', { name: /흐름/ }))
  fireEvent.change(box().getByRole('textbox', { name: '비트 2' }), { target: { value: '협상이 결렬된다' } })
  fireEvent.click(box().getByRole('button', { name: '장면 계획으로 되돌리기' }))
  expect(beatValues()).toEqual(['성문 대면: 카엘이 리안과 마주친다.', '협상: 조건을 흥정한다.'])
  await waitFor(() => expect(document.activeElement).toBe(box().getByRole('textbox', { name: '비트 1' }))) // 눌러 사라진 링크 대신 첫 칸이 초점을 받는다
  fireEvent.click(box().getByRole('button', { name: '비트 추가' }))
  fireEvent.change(box().getByRole('textbox', { name: '비트 3' }), { target: { value: '카엘이 떠난다' } })
  fireEvent.click(startButton())
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(inputs()[0]).toMatchObject({
    request: '흐름 모드 시뮬레이션: 비트 3개',
    simulation: { mode: 'flow', beats: ['성문 대면: 카엘이 리안과 마주친다.', '협상: 조건을 흥정한다.', '카엘이 떠난다'] },
  })
  serve()
})

it('비트에 별칭이 나오면 그 인물 카드를 고르고, 장면 계획에 달린 레거시 인물 id는 카드 id와 같아 보여도 쓰지 않는다', async () => {
  readWorld.mockResolvedValue(world([card('k1', '카엘'), card('k2', '리안', 'character', ['붉은 검사']), card('k3', '도윤')]))
  list.mockResolvedValue([plan('s1', '협상', '붉은 검사가 물러서지 않는다.', { characterIds: ['k3'] })])
  setup()
  await openForm()
  fireEvent.click(box().getByRole('radio', { name: /흐름/ }))
  expect(checkedPeople()).toEqual(['리안'])
})

const FILL_IN = '세계관 관리 화면에서 채워 주세요'
it('IDENTITY·SOUL이 빈 인물은 선택이 잠기고 비어 있는 문서 이름과 세계관 관리 화면에서 채우라는 이유를 보이며, GOAL만 비운 인물은 고를 수 있다', async () => {
  readWorld.mockResolvedValue(world([card('c1', '카엘'), card('c2', '리안', 'character', [], { soul: '' }), card('c3', '도윤', 'character', [], { text: '', soul: '' }), card('c4', '서연')]))
  setup()
  await openForm()
  expect(people().map((c) => [c.labels?.[0]?.textContent, c.disabled])).toEqual([
    ['카엘', false], [`리안 비어 있는 문서: SOUL.md · ${FILL_IN}`, true], [`도윤 비어 있는 문서: IDENTITY.md, SOUL.md · ${FILL_IN}`, true], ['서연', false],
  ])
  fireEvent.click(people()[1]) // 잠긴 인물은 눌러도 골라지지 않는다
  expect(checkedPeople()).toEqual([])
  pick('카엘')
  expect(checkedPeople()).toEqual(['카엘'])
})

it('흐름 모드가 비트의 이름으로 미리 채우는 참여 인물에도 같은 규칙이 적용되어 필수 문서가 빈 인물은 미리 고르지 않는다', async () => {
  readWorld.mockResolvedValue(world([card('c1', '카엘'), card('c2', '리안', 'character', [], { soul: '' })]))
  list.mockResolvedValue([plan('s1', '성문 대면', '카엘과 리안이 성문 앞에서 마주친다.')])
  setup()
  await openForm()
  fireEvent.click(box().getByRole('radio', { name: /흐름/ }))
  expect(checkedPeople()).toEqual(['카엘'])
  expect([people()[1].disabled, people()[1].checked]).toEqual([true, false])
})

it('고른 인물의 필수 문서가 그사이 비워져 양식이 다시 읽히면 그 인물은 잠기고 고른 값에서도 빠져 서버가 거절할 값을 보내지 않는다', async () => {
  const appStore = createAppStore()
  readWorld.mockResolvedValue(world([card('c1', '카엘'), card('c2', '리안')]))
  const view = render(<Provider store={appStore}><Host /></Provider>)
  await openForm()
  pick('카엘', '리안')
  readWorld.mockResolvedValue(world([card('c1', '카엘'), card('c2', '리안', 'character', [], { soul: '' })])) // 그사이 리안의 SOUL.md가 비워졌다
  view.rerender(<Provider store={appStore}><Host plansVersion={1} /></Provider>)
  await waitFor(() => expect(people()[1].disabled).toBe(true))
  expect(checkedPeople()).toEqual(['카엘'])
})

it('비트에 인물 이름이 나오지 않거나 장면 계획이 없으면 아무도 미리 고르지 않는다', async () => {
  list.mockResolvedValue([plan('s1', '성문 앞', '두 사람이 조건을 흥정한다.', { characterIds: ['c1', 'c2'] })])
  setup()
  await openForm()
  fireEvent.click(box().getByRole('radio', { name: /흐름/ }))
  expect(checkedPeople()).toEqual([])
  expect(startButton().disabled).toBe(true)
})

it('열린 회차의 장면 계획이 없으면 그 사실과 플롯 안내를 보이고, 번호 붙은 칸에 비트를 하나씩 적어 흐름 시뮬레이션을 시작할 수 있다', async () => {
  list.mockResolvedValue([plan('s0', '다른 회차', '3화의 장면', { episodeNumber: 3 })])
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0)])) }, () => {})
  await openForm()
  fireEvent.click(box().getByRole('radio', { name: /흐름/ }))
  expect(box().getByText(/이 회차의 장면 계획이 없어요/)).toBeTruthy()
  expect(box().getByRole('link', { name: '플롯 화면' })).toBeTruthy()
  expect(startButton().disabled).toBe(true)
  fireEvent.change(box().getByRole('textbox', { name: '비트 1' }), { target: { value: ' 성문 대면 ' } })
  // Enter는 아래에 새 칸을 열고, 비워 둔 칸은 보내지 않는다.
  fireEvent.keyDown(box().getByRole('textbox', { name: '비트 1' }), { key: 'Enter' })
  fireEvent.change(box().getByRole('textbox', { name: '비트 3' }), { target: { value: '협상' } })
  pick('카엘', '리안')
  fireEvent.click(startButton())
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(inputs()[0]).toMatchObject({
    request: '흐름 모드 시뮬레이션: 비트 2개',
    simulation: { mode: 'flow', beats: ['성문 대면', '협상'], characterIds: ['c1', 'c2'] },
  })
  serve()
})

it('시작이 잠겨 있으면 선택 수 옆에 덜 채운 칸을 알린다', async () => {
  setup()
  await openForm()
  expect(box().getByText('0/6명 선택 · 전제를 한 줄 적어 주세요.')).toBeTruthy()
  fireEvent.change(box().getByRole('textbox', { name: '전제' }), { target: { value: PREMISE } })
  expect(box().getByText('0/6명 선택 · 참여 인물을 1명 이상 골라 주세요.')).toBeTruthy()
  pick('카엘')
  expect(box().getByText('1/6명 선택')).toBeTruthy()
  expect(startButton().disabled).toBe(false)
})

it('직접 적는 비트는 8칸까지만 늘릴 수 있고, 한 칸이 200자를 넘으면 사유를 알리고 시작을 잠근다', async () => {
  setup()
  await openForm()
  fireEvent.click(box().getByRole('radio', { name: /흐름/ }))
  pick('카엘')
  const add = box().getByRole('button', { name: '비트 추가' }) as HTMLButtonElement
  for (let i = 0; i < 6; i++) fireEvent.click(add)
  expect(box().getAllByRole('textbox', { name: /^비트 \d$/ })).toHaveLength(8)
  expect(add.disabled).toBe(true)
  fireEvent.click(box().getByRole('button', { name: '비트 8 지우기' }))
  expect(add.disabled).toBe(false)
  fireEvent.change(box().getByRole('textbox', { name: '비트 1' }), { target: { value: 'ㅁ'.repeat(201) } })
  expect(box().getByText('비트는 한 줄에 200자까지 적을 수 있어요.')).toBeTruthy()
  expect(startButton().disabled).toBe(true)
})

it.each([
  ['장면 계획', () => list.mockRejectedValueOnce(new Error('network'))],
  ['세계관 목록', () => owned.mockRejectedValueOnce(new Error('network'))],
  ['세계관 카드', () => readWorld.mockRejectedValueOnce(new Error('network'))],
])('%s를 읽는 동안 불러오는 중을 알리고, 읽지 못하면 사유와 다시 불러오기를 보인다(빈 양식으로 꾸미지 않는다)', async (_name, fail) => {
  fail()
  setup()
  fireEvent.click(screen.getByRole('button', { name: '시뮬레이션' }))
  expect(box().getByText('장면 계획과 인물을 불러오고 있어요…')).toBeTruthy()
  expect((await box().findByRole('alert')).textContent).toContain('장면 계획과 인물을 불러오지 못했어요.')
  expect(box().queryByRole('textbox', { name: '전제' })).toBeNull()
  fireEvent.click(box().getByRole('button', { name: '다시 불러오기' }))
  expect(await box().findByRole('textbox', { name: '전제' })).toBeTruthy()
})

it('인물 후보는 이 작품에 연결된 세계관의 인물 카드뿐이고(다른 세계관·장소 카드·레거시 설정집이 아니다) 시작하면 그 카드 id를 싣는다', async () => {
  readWorld.mockResolvedValue(world([card('k1', '카엘'), card('p1', '성문', 'location'), card('k2', '리안', 'character', ['붉은 검사']), card('r1', '성문 규칙', 'rule')]))
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0)])) }, () => {})
  await openForm()
  expect(people().map((c) => c.labels?.[0]?.textContent)).toEqual(['카엘', '리안'])
  expect(owned).toHaveBeenCalledTimes(1)
  expect(readWorld).toHaveBeenCalledTimes(1)
  expect(readWorld.mock.calls[0][0]).toBe('world-1') // 다른 작품(other-work)에 연결된 세계관이 아니라 이 작품(w)의 세계관을 읽는다.
  fireEvent.change(box().getByRole('textbox', { name: '전제' }), { target: { value: PREMISE } })
  pick('리안')
  fireEvent.click(startButton())
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(inputs()[0]).toMatchObject({ simulation: { mode: 'if', premise: PREMISE, characterIds: ['k2'] } })
  serve()
})

it('제목이 나레이터로 시작하는 카드는 서버가 문체 지침으로 빼므로 인물 후보에 나오지 않는다', async () => {
  readWorld.mockResolvedValue(world([card('k1', '카엘'), card('n1', '나레이터 — 흑길동전'), card('k2', '리안')]))
  setup()
  await openForm()
  expect(people().map((c) => c.labels?.[0]?.textContent)).toEqual(['카엘', '리안'])
})

it('연결된 세계관에 인물 카드가 없으면 알리고 시작을 잠근다', async () => {
  readWorld.mockResolvedValue(world([card('p1', '성문', 'location')]))
  setup()
  fireEvent.click(screen.getByRole('button', { name: '시뮬레이션' }))
  expect(await box().findByText('이 작품에 연결된 세계관에 인물 카드가 없어요. 세계관에 인물을 먼저 만들어 주세요.')).toBeTruthy()
  expect(startButton().disabled).toBe(true)
})

it('「동일 인물」로 이어진 두 카드는 하나를 고르면 다른 하나를 고를 수 없고 이유를 알리며, 고른 것을 풀면 다시 고를 수 있다', async () => {
  const link = { item: { id: 'r1', kind: 'relation', predicate: 'identity_of', subjectId: 'm1', targetId: 'b1', polarity: 'asserted', title: '', entityType: null }, userCategory: '', tags: [] } as unknown as StudioSetting
  readWorld.mockResolvedValue(world([card('m1', '승상'), card('b1', '홍길동'), card('c2', '리안'), link]))
  setup()
  await openForm()
  pick('승상')
  const body = box().getByRole('checkbox', { name: /홍길동/ }) as HTMLInputElement
  expect(body.disabled).toBe(true)
  box().getByText('같은 인물을 이미 골랐어요')
  expect((box().getByRole('checkbox', { name: '리안' }) as HTMLInputElement).disabled).toBe(false)
  pick('승상')
  expect(body.disabled).toBe(false)
})

it('나레이터 카드뿐인 세계관은 인물 카드가 없는 것과 같이 알리고 시작을 잠근다', async () => {
  readWorld.mockResolvedValue(world([card('n1', '나레이터 — 흑길동전')]))
  setup()
  fireEvent.click(screen.getByRole('button', { name: '시뮬레이션' }))
  expect(await box().findByText('이 작품에 연결된 세계관에 인물 카드가 없어요. 세계관에 인물을 먼저 만들어 주세요.')).toBeTruthy()
  expect(startButton().disabled).toBe(true)
})

// ── Fork 자기 회차: 연결된 세계관이 없으면 원작 세계관을 읽기 전용으로 이어받는다(#365) ──
const originCard = (id: string, title: string, cardType = 'character') => ({ id, title, cardType, aliases: [] as string[] })
const inheritFrom = (...cards: ReturnType<typeof originCard>[]) => inherited.mockResolvedValue({ worldId: 'origin-world', upto: 2, cards })

it('연결된 세계관이 없는 Fork는 이어받은 공개 인물 카드가 후보가 되고 잠기지 않으며 그 카드 id로 시작한다', async () => {
  owned.mockResolvedValue([summary('world-free', null)])
  inheritFrom(originCard('k1', '카엘'), originCard('p1', '성문', 'location'), originCard('n1', '나레이터 — 홍길동전'), originCard('k2', '리안'))
  setup()
  await openForm()
  expect(people().map((c) => c.labels?.[0]?.textContent)).toEqual(['카엘', '리안'])
  expect(box().queryByText('연결된 세계관이 없어요.')).toBeNull()
  expect(box().getByText('원작 세계관에서 2화까지 공개된 인물을 이어받았어요(읽기 전용).')).toBeTruthy()
  // 소유하지 않은 원작 세계관은 내 세계관 읽기로 읽지 않고, 서버가 준 이어받은 카드를 쓴다. 상한은 지금 여는 회차(4화) 기준으로 서버에 묻는다.
  expect(readWorld).not.toHaveBeenCalled()
  expect(inherited).toHaveBeenCalledWith('w', 4, expect.any(AbortSignal))
  fireEvent.change(box().getByRole('textbox', { name: '전제' }), { target: { value: PREMISE } })
  pick('리안')
  expect(startButton().disabled).toBe(false)
  fireEvent.click(startButton())
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(inputs()[0]).toMatchObject({ simulation: { mode: 'if', premise: PREMISE, characterIds: ['k2'] } })
  serve()
})

it('Fork가 이어받은 원작 세계관의 「동일 인물」로도 같은 사람의 두 카드를 함께 고르지 못한다', async () => {
  owned.mockResolvedValue([summary('world-free', null)])
  inherited.mockResolvedValue({ worldId: 'origin-world', upto: 2, cards: [originCard('k1', '승상'), originCard('k2', '홍길동'), originCard('k3', '리안')], identity: [{ sourceCardId: 'k1', targetCardId: 'k2' }] })
  setup()
  await openForm()
  pick('홍길동')
  const mask = box().getByRole('checkbox', { name: /승상/ }) as HTMLInputElement
  expect(mask.disabled).toBe(true)
  box().getByText('같은 인물을 이미 골랐어요')
  expect((box().getByRole('checkbox', { name: '리안' }) as HTMLInputElement).disabled).toBe(false)
})

it('자기 세계관이 연결돼 있으면 그것이 우선이라 이어받은 세계관을 묻지 않는다', async () => {
  setup()
  await openForm()
  expect(people().map((c) => c.labels?.[0]?.textContent)).toEqual(['카엘', '리안', '도윤', '서연', '하준'])
  expect(inherited).not.toHaveBeenCalled()
  expect(box().queryByText(/이어받았어요/)).toBeNull()
})

it('이어받은 세계관에 공개 인물 카드가 없으면 그 사유를 알리고 시작을 잠근다', async () => {
  owned.mockResolvedValue([summary('world-free', null)])
  inheritFrom(originCard('p1', '성문', 'location'))
  setup()
  fireEvent.click(screen.getByRole('button', { name: '시뮬레이션' }))
  expect(await box().findByText(/이어받은 원작 세계관에 공개된 인물 카드가 없어요/)).toBeTruthy()
  expect(box().queryByText('연결된 세계관이 없어요.')).toBeNull()
  expect(startButton().disabled).toBe(true)
})

it('이어받은 세계관을 읽지 못하면 연결 없음으로 바꾸지 않고 불러오기 실패를 알린다', async () => {
  owned.mockResolvedValue([summary('world-free', null)])
  inherited.mockRejectedValue(new Error('서버가 응답하지 않아요.'))
  setup()
  fireEvent.click(screen.getByRole('button', { name: '시뮬레이션' }))
  expect(await box().findByText('장면 계획과 인물을 불러오지 못했어요.')).toBeTruthy()
  expect(box().queryByText('연결된 세계관이 없어요.')).toBeNull()
  inheritFrom(originCard('k1', '카엘'))
  fireEvent.click(box().getByRole('button', { name: '다시 불러오기' }))
  expect(await box().findByRole('checkbox', { name: '카엘' })).toBeTruthy()
})

it('작품에 연결된 세계관이 없으면 그 이유를 IF·흐름 모두에 알리고 시작을 잠그며 세계관 카드를 읽지 않는다', async () => {
  owned.mockResolvedValue([summary('world-other', 'other-work'), summary('world-free', null)])
  setup()
  fireEvent.click(screen.getByRole('button', { name: '시뮬레이션' }))
  expect(await box().findByText('연결된 세계관이 없어요.')).toBeTruthy()
  expect(box().getByText(/작품 관리의 세계관 연결/)).toBeTruthy()
  expect(readWorld).not.toHaveBeenCalled()
  expect(box().queryByRole('group', { name: '참여 인물 (1~6명)' })?.querySelectorAll('input').length).toBe(0)
  fireEvent.change(box().getByRole('textbox', { name: '전제' }), { target: { value: PREMISE } })
  expect(startButton().disabled).toBe(true)
  fireEvent.click(box().getByRole('radio', { name: /흐름/ }))
  expect(box().getByText('연결된 세계관이 없어요.')).toBeTruthy()
  expect(startButton().disabled).toBe(true)
  expect(send).not.toHaveBeenCalled()
})

it('회차가 없어 채팅이 막혀 있으면 그 이유를 알리고 시작을 잠근다', async () => {
  render(<Provider store={createAppStore()}><Host basis={null} /></Provider>)
  await openForm()
  expect(box().getByText(/회차를 하나 이상 만들면 AI와 대화할 수 있어요/)).toBeTruthy()
  expect(box().queryByRole('checkbox', { name: /OpenAI/ })).toBeNull()
  fireEvent.change(box().getByRole('textbox', { name: '전제' }), { target: { value: PREMISE } })
  pick('카엘')
  expect(startButton().disabled).toBe(true)
  expect(send).not.toHaveBeenCalled()
})

const draft = (extra: Partial<SimulationDraft> = {}): SimulationDraft => ({
  index: 1, kind: 'character', characterId: 'c1', characterName: '카엘', pov: 'omniscient', prose: '카엘이 문을', attempt: 0, status: 'writing', ...extra,
})

// ── 실시간 대본 ──
it('확정 턴 아래에 초안을 화자·글·상태로 그리고, 확정되면 빠지며 채팅 턴 수에는 넣지 않는다', async () => {
  let confirm!: () => void
  setup(
    (_input, emit) => { pauseAt(emit, scene([narrate(0)], { status: 'running', drafts: [draft(), draft({ index: 2, kind: 'narration', characterId: null, characterName: null, prose: '문이', status: 'checking' })] })) },
    async (_input, emit) => { await new Promise<void>((resolve) => { confirm = resolve }); reviewAt(emit, scene([narrate(0), speak(1)], { status: 'completed', drafts: [] })) },
  )
  await begin()
  const live = await box().findByRole('list', { name: '쓰는 중인 초안' })
  expect(live.getAttribute('aria-live')).toBe('off')
  expect(live.getAttribute('aria-busy')).toBe('true')
  expect(box().getByRole('list', { name: '장면 대본' }).getAttribute('aria-live')).toBe('polite')
  const items = within(live).getAllByRole('listitem')
  expect(items.map((li) => li.textContent)).toEqual([expect.stringContaining('카엘'), expect.stringContaining('나레이션')])
  expect(items[0].textContent).toContain('카엘이 문을')
  expect(within(items[0]).getByText('쓰는 중')).toBeTruthy()
  expect(items[1].textContent).toContain('문이')
  expect(within(items[1]).getByText('검사 중')).toBeTruthy()
  expect(within(live).queryByRole('button', { name: '이 줄 고치기' })).toBeNull()
  expect(within(live).queryByRole('button', { name: '다시 말하기' })).toBeNull()
  expect(within(live).queryByRole('button', { name: '원고에 반영' })).toBeNull()
  expect(screen.getByTestId('chat-line').textContent).toBe('시뮬레이션 진행 중 · 1턴')
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2))
  await act(async () => { confirm() })
  await waitFor(() => expect(box().queryByRole('list', { name: '쓰는 중인 초안' })).toBeNull())
  expect(lines().some((li) => li.textContent?.includes('"열어라."'))).toBe(true)
  expect(screen.getByTestId('chat-line').textContent).toBe('시뮬레이션 완료 · 2턴')
})

it('다시 쓰는 초안은 다시 쓰는 중으로 알린다', async () => {
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0)], { drafts: [draft({ attempt: 2, prose: '다시.' })] })) }, () => {})
  await begin()
  const live = await box().findByRole('list', { name: '쓰는 중인 초안' })
  expect(within(live).getByText('다시 쓰는 중')).toBeTruthy()
  expect(within(live).queryByText('쓰는 중')).toBeNull()
})

it('턴마다 나레이션은 지문 블록으로, 인물 줄은 이름과 말풍선으로 이어 붙고 새 줄은 aria-live로 알린다', async () => {
  let toSecond!: () => void
  setup(
    (_input, emit) => { pauseAt(emit, scene([narrate(0)])) },
    async (_input, emit) => { await new Promise<void>((resolve) => { toSecond = resolve }); pauseAt(emit, scene([narrate(0), speak(1)])) },
    (_input, emit) => { reviewAt(emit, scene([narrate(0), speak(1), narrate(2, '문이 열렸다.')], { status: 'completed' })) })
  await begin()
  await waitFor(() => expect(lines()).toHaveLength(1))
  expect(box().getByRole('list', { name: '장면 대본' }).getAttribute('aria-live')).toBe('polite')
  expect(lines()[0].classList.contains('stage-narration')).toBe(true)
  expect(lines()[0].textContent).toContain('성문은 닫혀 있었다.')
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2))
  await act(async () => { toSecond() })
  await waitFor(() => expect(lines()).toHaveLength(3))
  expect(within(lines()[1]).getByText('카엘')).toBeTruthy()
  expect(lines()[1].querySelector('.stage-bubble')?.textContent).toContain('"열어라."')
  expect(lines()[1].classList.contains('stage-narration')).toBe(false)
  expect(lines()[2].classList.contains('stage-narration')).toBe(true)
  expect(screen.getByTestId('chat-line').textContent).toBe('시뮬레이션 완료 · 3턴')
})

it('IF 전제를 대본 위에 보이고, 흐름 모드는 비트와 그 상태를 보인다', async () => {
  reload({ status: 'waiting', steps: [stepOf(scene([narrate(0)], { mode: 'if', premise: '카엘이 성문을 열었다면?' }))], missingInputs: [], awaitingScene: 'character_simulation' })
  const view = setup()
  await waitFor(() => expect(lines()).toHaveLength(1))
  expect(box().getByText('카엘이 성문을 열었다면?')).toBeTruthy()
  view.unmount()
  reload({ status: 'waiting', missingInputs: [], awaitingScene: 'character_simulation', steps: [stepOf(scene([narrate(0)], {
    beats: [{ index: 0, text: '성문 대면', status: 'done' }, { index: 1, text: '협상', status: 'pending' }],
  }))] })
  setup()
  await waitFor(() => expect(lines()).toHaveLength(1))
  expect(within(box().getByRole('list', { name: '흐름 비트' })).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['성문 대면완료', '협상대기'])
})

it('검사·근거는 줄마다 접혀 있다가 펼치면 보이고, 검사가 없는 나레이션 줄에는 접는 상자를 두지 않는다', async () => {
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0), speak(1)])) }, () => {})
  await begin()
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(lines()[0].querySelector('details')).toBeNull()
  const fold = lines()[1].querySelector('details') as HTMLDetailsElement
  expect(fold.open).toBe(false)
  expect(within(fold).getByText('검사·근거 · 통과 1 · 위반 0')).toBeTruthy()
  expect(fold.textContent).toContain('설정 그래프 · card:1')
  serve()
})

// ── 자동 재생·일시정지 ──
it('자동 재생 중에는 턴 사이 대기(awaitingScene)를 받는 즉시 resume.scene next를 보내 장면 끝(승인 대기)까지 이어 가고 거기서 멈춘다', async () => {
  setup(
    (_input, emit) => { pauseAt(emit, scene([narrate(0)])) },
    (_input, emit) => { pauseAt(emit, scene([narrate(0), speak(1)])) },
    (_input, emit) => { reviewAt(emit, scene([narrate(0), speak(1), narrate(2, '문이 열렸다.')], { status: 'completed' })) })
  await begin()
  await waitFor(() => expect(send).toHaveBeenCalledTimes(3))
  expect(resumes().slice(1)).toEqual([{ approved: true, scene: { action: 'next' } }, { approved: true, scene: { action: 'next' } }])
  await waitFor(() => expect(box().getByRole('button', { name: '원고에 반영' })).toBeTruthy())
  expect(send).toHaveBeenCalledTimes(3)
  expect(box().queryByRole('button', { name: '일시정지' })).toBeNull()
})

it('일시정지하면 진행 중인 턴은 마치되 다음 턴은 보내지 않고, 재생하면 이어서 다음 턴을 보낸다', async () => {
  let finishSecond!: () => void
  setup(
    (_input, emit) => { pauseAt(emit, scene([narrate(0)])) },
    async (_input, emit) => { await new Promise<void>((resolve) => { finishSecond = resolve }); pauseAt(emit, scene([narrate(0), speak(1)])) },
    (_input, emit) => { reviewAt(emit, scene([narrate(0), speak(1), speak(2, '리안', '"저예요."')], { status: 'completed' })) })
  await begin()
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2)) // 첫 턴을 마치고 둘째 턴을 만드는 중
  fireEvent.click(box().getByRole('button', { name: '일시정지' }))
  expect(box().getByText('이번 턴을 마치면 멈춰요.')).toBeTruthy()
  expect(box().getByRole('button', { name: '재생' })).toBeTruthy()
  await act(async () => { finishSecond() })
  await waitFor(() => expect(lines()).toHaveLength(2))
  await pause()
  expect(send).toHaveBeenCalledTimes(2)
  expect(box().getByText('일시정지됨 · 재생하면 다음 줄을 만들어요.')).toBeTruthy()
  fireEvent.click(box().getByRole('button', { name: '재생' }))
  await waitFor(() => expect(send).toHaveBeenCalledTimes(3))
  expect(resumes()[2]).toEqual({ approved: true, scene: { action: 'next' } })
  await waitFor(() => expect(lines()).toHaveLength(3))
})

it('시작하고 첫 턴이 올 때까지는 양식 대신 시작하는 중임을 알리고 시작 버튼을 잠근다', async () => {
  let release!: () => void
  setup(async (_input, emit) => { await new Promise<void>((resolve) => { release = resolve }); pauseAt(emit, scene([narrate(0)])) }, () => {})
  await begin()
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(box().getByText('시뮬레이션을 시작하고 있어요…')).toBeTruthy()
  expect(startButton().disabled).toBe(true)
  await act(async () => { release() })
  await waitFor(() => expect(lines()).toHaveLength(1))
  expect(box().queryByText('시뮬레이션을 시작하고 있어요…')).toBeNull()
  serve()
})

it('새로 고친 뒤 이어진 장면은 저절로 재생하지 않고 멈춘 채로 무대를 열어 재생을 기다린다', async () => {
  reload({ status: 'waiting', steps: [stepOf(scene([narrate(0), speak(1)]))], missingInputs: [], awaitingScene: 'character_simulation' })
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0), speak(1), speak(2, '리안', '"저예요."')])) })
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(send).not.toHaveBeenCalled()
  expect(screen.getByTestId('chat-line').textContent).toBe('시뮬레이션 진행 중 · 2턴')
  expect(box().getByText('일시정지됨 · 재생하면 다음 줄을 만들어요.')).toBeTruthy()
  fireEvent.click(box().getByRole('button', { name: '재생' }))
  await waitFor(() => expect(lines()).toHaveLength(3))
  expect(resumes()[0]).toEqual({ approved: true, scene: { action: 'next' } })
})

// ── 끼어들기 ──
it('끼어들기는 다음 턴의 note로 한 번만 실리고, 보내는 동안 새 끼어들기는 지우지 않는다', async () => {
  reload({ status: 'waiting', steps: [stepOf(scene([narrate(0)]))], missingInputs: [], awaitingScene: 'character_simulation' })
  setup(
    (_input, emit) => { pauseAt(emit, scene([narrate(0), speak(1)], { notes: [{ afterTurn: 0, text: '비가 쏟아진다' }] })) },
    (_input, emit) => { reviewAt(emit, scene([narrate(0), speak(1), speak(2, '리안', '"저예요."')], { status: 'completed', notes: [{ afterTurn: 0, text: '비가 쏟아진다' }] })) })
  await waitFor(() => expect(lines()).toHaveLength(1))
  fireEvent.change(box().getByRole('textbox', { name: /끼어들기/ }), { target: { value: ' 비가 쏟아진다 ' } })
  fireEvent.click(box().getByRole('button', { name: '남기기' }))
  expect(box().getByText(/다음 턴에 반영할 끼어들기/).textContent).toContain('비가 쏟아진다')
  expect((box().getByRole('textbox', { name: /끼어들기/ }) as HTMLInputElement).value).toBe('')
  fireEvent.click(box().getByRole('button', { name: '재생' }))
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2))
  expect(resumes()[0]).toEqual({ approved: true, scene: { action: 'next', note: '비가 쏟아진다' } })
  await waitFor(() => expect(box().queryByText(/다음 턴에 반영할 끼어들기/)).toBeNull())
  expect(resumes()[1]).toEqual({ approved: true, scene: { action: 'next' } })
  await waitFor(() => expect(lines()).toHaveLength(3))
  expect(box().getByText('작가 끼어들기').parentElement?.textContent).toContain('비가 쏟아진다')
})

it('남긴 끼어들기는 보내기 전에 취소할 수 있다', async () => {
  reload({ status: 'waiting', steps: [stepOf(scene([narrate(0)]))], missingInputs: [], awaitingScene: 'character_simulation' })
  setup()
  await waitFor(() => expect(lines()).toHaveLength(1))
  fireEvent.change(box().getByRole('textbox', { name: /끼어들기/ }), { target: { value: '문이 열린다' } })
  fireEvent.click(box().getByRole('button', { name: '남기기' }))
  fireEvent.click(box().getByRole('button', { name: '끼어들기 취소' }))
  expect(box().queryByText(/다음 턴에 반영할 끼어들기/)).toBeNull()
})

// 대화를 바꾸면 채팅의 threadId·이력만 바뀌고 집필실이 쥔 무대 상태는 남아, 대화 A의 끼어들기가 대화 B의 next에 실리던 문제.
function SwitchHost() {
  const chat = useWritingChatViewModel('w', BASIS, onApplied)
  const stage = useSimulationStageViewModel(chat)
  return <>
    {chat.sessions?.map((s) => <button key={s.threadId} type="button" onClick={() => chat.select(s.threadId)}>{`대화 ${s.threadId}`}</button>)}
    {stage.open && <SimulationStage stage={stage} workId="w" episode={3} planEpisode={4} plotLink={<a href="/plot">플롯 화면</a>} onClose={stage.hide} />}
  </>
}

it('다른 대화를 열면 이전 대화에서 남긴 끼어들기를 버려 새 대화의 장면에 실리지 않는다', async () => {
  const waitingScene = (...turns: SimulationTurn[]): ChatReply => ({ status: 'waiting', steps: [stepOf(scene(turns))], missingInputs: [], awaitingScene: 'character_simulation' })
  sessions.mockResolvedValue([{ threadId: 'a', title: 'A', updatedAt: '' }, { threadId: 'b', title: 'B', updatedAt: '' }])
  history.mockImplementation(async (_work: string, id: string) => ({ threadId: id, title: '', turns: [{ request: '시뮬레이션', reply: id === 'a' ? waitingScene(narrate(0)) : waitingScene(narrate(0), speak(1)) }] }))
  serve((_input, emit) => { reviewAt(emit, scene([narrate(0), speak(1), speak(2, '리안', '"저예요."')], { status: 'completed' })) })
  render(<Provider store={createAppStore()}><SwitchHost /></Provider>)
  await waitFor(() => expect(lines()).toHaveLength(1))
  fireEvent.change(box().getByRole('textbox', { name: /끼어들기/ }), { target: { value: 'A 대화의 지시' } })
  fireEvent.click(box().getByRole('button', { name: '남기기' }))
  expect(box().getByText(/다음 턴에 반영할 끼어들기/).textContent).toContain('A 대화의 지시')
  fireEvent.click(screen.getByRole('button', { name: '대화 b' }))
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(box().queryByText(/다음 턴에 반영할 끼어들기/)).toBeNull()
  fireEvent.click(box().getByRole('button', { name: '재생' }))
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(resumes()[0]).toEqual({ approved: true, scene: { action: 'next' } })
})

// ── 장면 끝내기 ──
it('멈춰 있을 때 장면 끝내기는 바로 stop을 보내고, 장면이 승인 대기로 넘어가면 원고에 반영을 묻는다', async () => {
  reload({ status: 'waiting', steps: [stepOf(scene([narrate(0), speak(1)]))], missingInputs: [], awaitingScene: 'character_simulation' })
  setup((_input, emit) => { reviewAt(emit, scene([narrate(0), speak(1)], { status: 'completed' })) })
  await waitFor(() => expect(lines()).toHaveLength(2))
  fireEvent.click(box().getByRole('button', { name: '장면 끝내기' }))
  await waitFor(() => expect(box().getByRole('button', { name: '원고에 반영' })).toBeTruthy())
  expect(resumes()).toEqual([{ approved: true, scene: { action: 'stop' } }])
})

it('턴을 만드는 중에 장면 끝내기를 누르면 그 턴을 마친 뒤 다음 턴 대신 stop을 보낸다', async () => {
  let finishSecond!: () => void
  setup(
    (_input, emit) => { pauseAt(emit, scene([narrate(0)])) },
    async (_input, emit) => { await new Promise<void>((resolve) => { finishSecond = resolve }); pauseAt(emit, scene([narrate(0), speak(1)])) },
    (_input, emit) => { reviewAt(emit, scene([narrate(0), speak(1)], { status: 'completed' })) })
  await begin()
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2))
  fireEvent.click(box().getByRole('button', { name: '장면 끝내기' }))
  expect((box().getByRole('button', { name: /끝내는 중/ }) as HTMLButtonElement).disabled).toBe(true)
  expect(box().getByText('이번 턴을 마치면 장면을 끝내요.')).toBeTruthy()
  await act(async () => { finishSecond() })
  await waitFor(() => expect(send).toHaveBeenCalledTimes(3))
  expect(resumes()[2]).toEqual({ approved: true, scene: { action: 'stop' } })
  await waitFor(() => expect(box().getByRole('button', { name: '원고에 반영' })).toBeTruthy())
})

// ── 줄 수정·다시 말하기 ──
const paused = (...turns: SimulationTurn[]) => reload({ status: 'waiting', steps: [stepOf(scene(turns))], missingInputs: [], awaitingScene: 'character_simulation' })

it('줄 수정은 인라인 입력으로 고쳐 edit만 보내고(모델 호출 없음) 고친 줄에 작가 수정 표시를 단다', async () => {
  paused(narrate(0), speak(1))
  const edited = { ...speak(1, '카엘', '"열어라, 지금."'), checks: [], evidence: [], editedByAuthor: true }
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0), edited])) })
  await waitFor(() => expect(lines()).toHaveLength(2))
  fireEvent.click(within(lines()[1]).getByRole('button', { name: '이 줄 고치기' }))
  const edit = within(lines()[1]).getByRole('textbox', { name: /줄 고치기/ }) as HTMLTextAreaElement
  expect(edit.value).toBe('"열어라."')
  expect(edit.maxLength).toBe(2000)
  fireEvent.change(edit, { target: { value: ' "열어라, 지금." ' } })
  fireEvent.click(within(lines()[1]).getByRole('button', { name: '수정 저장' }))
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(resumes()[0]).toEqual({ approved: true, scene: { action: 'edit', turn: 1, text: '"열어라, 지금."' } })
  await waitFor(() => expect(within(lines()[1]).getByText('작가 수정')).toBeTruthy())
  expect(within(lines()[1]).queryByRole('textbox')).toBeNull()
  expect(lines()[1].querySelector('details')).toBeNull()
  expect(lines()[1].textContent).toContain('"열어라, 지금."')
  // 고친 뒤에는 재생을 눌러야 이어진다(저절로 다음 턴을 보내지 않는다).
  expect(send).toHaveBeenCalledTimes(1)
})

it('줄 수정 입력이 닫히면(취소·Esc·저장) 초점이 그 줄의 수정 버튼으로 돌아온다', async () => {
  paused(narrate(0), speak(1))
  const edited = { ...speak(1, '카엘', '"열어라, 지금."'), checks: [], evidence: [], editedByAuthor: true }
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0), edited])) })
  await waitFor(() => expect(lines()).toHaveLength(2))
  const editButton = () => within(lines()[1]).getByRole('button', { name: '이 줄 고치기' })
  fireEvent.click(editButton())
  const box1 = within(lines()[1]).getByRole('textbox')
  expect(document.activeElement).toBe(box1)
  fireEvent.keyDown(box1, { key: 'Escape' })
  expect(document.activeElement).toBe(editButton())
  fireEvent.click(editButton())
  fireEvent.click(within(lines()[1]).getByRole('button', { name: '수정 취소' }))
  expect(document.activeElement).toBe(editButton())
  fireEvent.click(editButton())
  fireEvent.change(within(lines()[1]).getByRole('textbox'), { target: { value: '"열어라, 지금."' } })
  fireEvent.click(within(lines()[1]).getByRole('button', { name: '수정 저장' }))
  // 고친 줄의 배지는 요청이 끝나기 전 이력 재조회로 먼저 보이므로, 입력이 닫혀 초점이 돌아올 때까지 기다린다.
  await waitFor(() => expect(document.activeElement).toBe(editButton()))
  expect(within(lines()[1]).getByText('작가 수정')).toBeTruthy()
})

it('수정 입력이 비었거나 그대로면 저장할 수 없고, 취소하면 원래 줄로 돌아간다', async () => {
  paused(speak(0))
  setup()
  await waitFor(() => expect(lines()).toHaveLength(1))
  fireEvent.click(within(lines()[0]).getByRole('button', { name: '이 줄 고치기' }))
  const save = within(lines()[0]).getByRole('button', { name: '수정 저장' }) as HTMLButtonElement
  expect(save.disabled).toBe(true)
  fireEvent.change(within(lines()[0]).getByRole('textbox'), { target: { value: '   ' } })
  expect(save.disabled).toBe(true)
  fireEvent.click(within(lines()[0]).getByRole('button', { name: '수정 취소' }))
  expect(within(lines()[0]).queryByRole('textbox')).toBeNull()
  expect(lines()[0].textContent).toContain('"열어라."')
  expect(send).not.toHaveBeenCalled()
})

it('수정 요청이 실패하면 입력을 그대로 두고 사유를 알린다(고친 것처럼 보이지 않는다)', async () => {
  paused(speak(0))
  setup(() => { throw new Error('장면 대기 상태가 아니에요.') })
  await waitFor(() => expect(lines()).toHaveLength(1))
  fireEvent.click(within(lines()[0]).getByRole('button', { name: '이 줄 고치기' }))
  fireEvent.change(within(lines()[0]).getByRole('textbox'), { target: { value: '"다른 말."' } })
  fireEvent.click(within(lines()[0]).getByRole('button', { name: '수정 저장' }))
  await waitFor(() => expect(box().getByRole('alert').textContent).toContain('장면 대기 상태가 아니에요.'))
  expect((within(lines()[0]).getByRole('textbox') as HTMLTextAreaElement).value).toBe('"다른 말."')
  expect(within(lines()[0]).queryByText('작가 수정')).toBeNull()
})

it('줄 수정을 저장하는 동안에는 입력을 잠가, 그사이 친 글이 저장 뒤 입력과 함께 사라지지 않게 한다', async () => {
  paused(narrate(0), speak(1))
  const edited = { ...speak(1, '카엘', '"열어라, 지금."'), checks: [], evidence: [], editedByAuthor: true }
  let release!: () => void
  setup(async (_input, emit) => { await new Promise<void>((resolve) => { release = resolve }); pauseAt(emit, scene([narrate(0), edited])) })
  await waitFor(() => expect(lines()).toHaveLength(2))
  fireEvent.click(within(lines()[1]).getByRole('button', { name: '이 줄 고치기' }))
  const edit = () => within(lines()[1]).getByRole('textbox') as HTMLTextAreaElement
  expect(edit().readOnly).toBe(false)
  fireEvent.change(edit(), { target: { value: '"열어라, 지금."' } })
  fireEvent.click(within(lines()[1]).getByRole('button', { name: '수정 저장' }))
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(edit().readOnly).toBe(true)
  await act(async () => { release() })
  await waitFor(() => expect(within(lines()[1]).queryByRole('textbox')).toBeNull())
})

it('다시 말하기는 뒤에 지워질 줄이 있으면 확인을 거쳐 redo를 보낸다', async () => {
  paused(narrate(0), speak(1), speak(2, '리안', '"저예요."'))
  const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0), speak(1, '카엘', '"문을 열어라!"')])) })
  await waitFor(() => expect(lines()).toHaveLength(3))
  fireEvent.click(within(lines()[1]).getByRole('button', { name: '다시 말하기' }))
  expect(confirm).toHaveBeenCalledWith(expect.stringContaining('뒤의 1줄'))
  expect(send).not.toHaveBeenCalled()
  fireEvent.click(within(lines()[1]).getByRole('button', { name: '다시 말하기' }))
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(resumes()[0]).toEqual({ approved: true, scene: { action: 'redo', turn: 1 } })
  await waitFor(() => expect(lines()).toHaveLength(2))
})

it('마지막 줄의 다시 말하기는 확인 없이 보내고 남긴 끼어들기를 함께 싣는다', async () => {
  paused(narrate(0), speak(1))
  const confirm = vi.spyOn(window, 'confirm')
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0), speak(1, '카엘', '"문을 열어라!"')])) })
  await waitFor(() => expect(lines()).toHaveLength(2))
  fireEvent.change(box().getByRole('textbox', { name: /끼어들기/ }), { target: { value: '더 차갑게' } })
  fireEvent.click(box().getByRole('button', { name: '남기기' }))
  fireEvent.click(within(lines()[1]).getByRole('button', { name: '다시 말하기' }))
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(confirm).not.toHaveBeenCalled()
  expect(resumes()[0]).toEqual({ approved: true, scene: { action: 'redo', turn: 1, note: '더 차갑게' } })
})

it('턴을 만드는 중에는 줄 수정·다시 말하기를 잠그고 이유를 알린다', async () => {
  paused(speak(0))
  let release!: () => void
  setup(async () => { await new Promise<void>((resolve) => { release = resolve }) })
  await waitFor(() => expect(lines()).toHaveLength(1))
  fireEvent.click(box().getByRole('button', { name: '재생' }))
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect((within(lines()[0]).getByRole('button', { name: '이 줄 고치기' }) as HTMLButtonElement).disabled).toBe(true)
  expect((within(lines()[0]).getByRole('button', { name: '다시 말하기' }) as HTMLButtonElement).disabled).toBe(true)
  expect(box().getByText('줄 수정과 다시 말하기는 일시정지한 뒤 턴이 끝나면 쓸 수 있어요.')).toBeTruthy()
  serve(); await act(async () => { release() })
})

// ── 독백·시점 ──
const monologue = (index: number, prose: string, pov: SimulationTurn['pov'], extra: Partial<SimulationTurn> = {}) =>
  turn(index, 'character', '카엘', prose, { kind: 'monologue', pov, checks: [], evidence: [], ...extra })
const povDividers = () => Array.from(box().getByRole('list', { name: '장면 대본' }).children).filter((li) => li.classList.contains('stage-pov')).map((li) => li.textContent)

it('독백 줄은 시점 인물의 이름과 속마음 표시로 나레이션과 구분해 보이고, 수정·다시 말하기도 쓸 수 있다', async () => {
  paused(narrate(0), monologue(1, '문이 열리면 끝이다.', 'limited:c1'))
  const edited = monologue(1, '문이 열려도 끝은 아니다.', 'limited:c1', { editedByAuthor: true })
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0), edited])) })
  await waitFor(() => expect(lines()).toHaveLength(2))
  const row = lines()[1]
  expect(row.classList.contains('stage-monologue')).toBe(true)
  expect(row.classList.contains('stage-narration')).toBe(false)
  expect(within(row).getByText('카엘')).toBeTruthy()
  expect(within(row).getByText('속마음')).toBeTruthy()
  expect(row.querySelector('.stage-bubble')?.textContent).toContain('문이 열리면 끝이다.')
  expect(row.querySelector('details')).toBeNull() // 검사·근거가 없는 독백에는 접는 상자를 두지 않는다.
  expect((within(row).getByRole('button', { name: '다시 말하기' }) as HTMLButtonElement).disabled).toBe(false)
  fireEvent.click(within(row).getByRole('button', { name: '이 줄 고치기' }))
  fireEvent.change(within(row).getByRole('textbox', { name: '카엘 속마음 줄 고치기' }), { target: { value: '문이 열려도 끝은 아니다.' } })
  fireEvent.click(within(row).getByRole('button', { name: '수정 저장' }))
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(resumes()[0]).toEqual({ approved: true, scene: { action: 'edit', turn: 1, text: '문이 열려도 끝은 아니다.' } })
  await waitFor(() => expect(within(lines()[1]).getByText('작가 수정')).toBeTruthy())
})

// ── 인물 줄 프로필(#1098) ──
/** jsdom에는 URL.createObjectURL이 없어, 카드 이미지를 객체 주소로 바꾸는 읽기가 쓰는 대역이다. */
const stubObjectUrl = () => vi.stubGlobal('URL', class extends URL { static createObjectURL = () => 'blob:avatar'; static revokeObjectURL = () => {} })
const avatar = (li: Element) => li.querySelector('.stage-avatar')

it('인물·독백 줄과 초안 줄은 이름 앞에 카드 대표 이미지를 동그란 프로필로 보이고, 이미지가 없는 인물은 이름 첫 글자 원이며 나레이션에는 없다', async () => {
  stubObjectUrl()
  readWorld.mockResolvedValue(world([{ ...card('c1', '카엘'), imageId: 'img-1' }, card('c2', '리안')]))
  cardImage.mockResolvedValue(new Blob(['x'], { type: 'image/png' }))
  const drafts = [
    draft({ index: 4 }), draft({ index: 5, kind: 'narration', characterId: null, characterName: null, prose: '문이', status: 'checking' }),
    draft({ index: 6, kind: 'monologue', characterId: null, characterName: null, pov: 'limited:c1', prose: '속으로' }), // 시점 인물만 가리키는 독백 초안
  ]
  reload({ status: 'waiting', steps: [stepOf(scene(
    [narrate(0), speak(1), speak(2, '리안', '"비켜."'), monologue(3, '속으로.', 'limited:c1', { characterId: null })], { drafts },
  ))], missingInputs: [], awaitingScene: 'character_simulation' })
  setup()
  await waitFor(() => expect(lines()).toHaveLength(4))
  const live = within(await box().findByRole('list', { name: '쓰는 중인 초안' })).getAllByRole('listitem')
  await waitFor(() => expect(avatar(lines()[1])?.tagName).toBe('IMG'))
  expect(avatar(lines()[0])).toBeNull() // 나레이션은 사진 없이 그대로
  expect(avatar(live[1])).toBeNull()
  const image = avatar(lines()[1]) as HTMLImageElement
  expect([image.getAttribute('src'), image.getAttribute('alt')]).toEqual(['blob:avatar', '']) // 이름이 옆에 있어 대체 글은 비운다
  expect(avatar(lines()[3])?.getAttribute('src')).toBe('blob:avatar') // 독백은 시점 인물(카엘)의 이미지
  expect(avatar(live[0])?.getAttribute('src')).toBe('blob:avatar')
  expect(avatar(live[2])?.getAttribute('src')).toBe('blob:avatar') // 시점 인물만 있는 독백 초안도 확정된 독백 줄처럼 그 인물의 이미지
  const initial = avatar(lines()[2])
  expect([initial?.tagName, initial?.textContent, initial?.getAttribute('aria-hidden')]).toEqual(['SPAN', '리', 'true']) // 이미지 없는 인물
  expect(cardImage).toHaveBeenCalledTimes(1) // 같은 이미지는 줄마다 읽지 않는다
  expect(cardImage.mock.calls[0].slice(0, 2)).toEqual(['world-1', 'img-1'])
})

it.each([
  ['카드 이미지를', () => cardImage.mockRejectedValue(new Error('network')), cardImage],
  ['세계관 카드를', () => readWorld.mockRejectedValue(new Error('network')), readWorld],
] as const)('%s 읽지 못해도 오류로 막지 않고 이름 첫 글자 원으로 둔다', async (_what, fail, tried) => {
  stubObjectUrl()
  readWorld.mockResolvedValue(world([{ ...card('c1', '카엘'), imageId: 'img-1' }]))
  fail()
  paused(narrate(0), speak(1))
  setup()
  await waitFor(() => expect(lines()).toHaveLength(2))
  await waitFor(() => expect(tried).toHaveBeenCalled())
  await pause()
  expect([avatar(lines()[1])?.tagName, avatar(lines()[1])?.textContent]).toEqual(['SPAN', '카'])
  expect(box().queryByRole('alert')).toBeNull()
})

it('나레이션 줄도 다시 말하기로 그 줄부터 다시 만들게 할 수 있다', async () => {
  paused(narrate(0), speak(1))
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0, '새벽이었다.')])) })
  await waitFor(() => expect(lines()).toHaveLength(2))
  fireEvent.click(within(lines()[0]).getByRole('button', { name: '다시 말하기' }))
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(resumes()[0]).toEqual({ approved: true, scene: { action: 'redo', turn: 0 } })
})

it('시점이 바뀌는 곳 앞에 시점 구분선을 한 줄 보이고, 시점이 그대로인 줄 앞에는 반복하지 않으며 처음이 전지적이면 구분선이 없다', async () => {
  paused(narrate(0), monologue(1, '속으로.', 'limited:c1'), { ...speak(2), pov: 'limited:c1' }, narrate(3, '해가 떴다.'))
  setup()
  await waitFor(() => expect(lines()).toHaveLength(4))
  expect(povDividers()).toEqual(['시점: 카엘 시점(3인칭)', '시점: 전지적'])
})

it('구분선은 시점이 바뀌는 줄 바로 앞에 놓이고 1인칭·전지적 복귀도 이름 붙여 알린다', async () => {
  paused(narrate(0), monologue(1, '속으로.', 'first:c1'), speak(2, '리안', '"저예요."'), narrate(3, '해가 떴다.'))
  setup()
  await waitFor(() => expect(lines()).toHaveLength(4))
  const items = Array.from(box().getByRole('list', { name: '장면 대본' }).children) // 접힌 검사 목록 안의 항목은 빼고 대본 줄만 본다.
  const turns = items.filter((li) => li.classList.contains('stage-turn'))
  expect(items.map((li) => (li.classList.contains('stage-pov') ? li.textContent : `줄${turns.indexOf(li)}`)))
    .toEqual(['줄0', '시점: 카엘 1인칭', '줄1', '시점: 전지적', '줄2', '줄3'])
})

it('시작 양식에서 고른 인물의 이름으로, 아직 말하지 않은 인물의 첫 제한 시점 구분선을 채운다', async () => {
  setup((_input, emit) => { pauseAt(emit, scene([{ ...narrate(0), pov: 'limited:c1' }])) }, () => {})
  await begin()
  await waitFor(() => expect(lines()).toHaveLength(1))
  expect(povDividers()).toEqual(['시점: 카엘 시점(3인칭)'])
  serve()
})

// ── 원고 반영 ──
const review = (extra: Partial<CharacterSimulation> = {}) => reload({
  status: 'waiting', steps: [stepOf(scene([narrate(0), speak(1)], { status: 'completed', ...extra }))], missingInputs: [],
  awaitingApproval: 'character_simulation', approvalEpisode: 4,
})

it('끝난 장면은 원고에 반영·반영하지 않기·장면 이어 가기를 묻고 승인 전에는 반영됐다고 알리지 않는다', async () => {
  review()
  setup((_input, emit) => { finish(emit, scene([narrate(0), speak(1)], { status: 'completed' }), { applied: { episode: 4, revision: 5 } }) })
  await waitFor(() => expect(lines()).toHaveLength(2))
  const ask = box().getByRole('region', { name: '원고 반영' })
  expect(within(ask).getByText(/승인하면 이 장면이 4화 초안 뒤에 이어 붙어요\./)).toBeTruthy()
  expect(within(ask).getByText(/약 \d+자/)).toBeTruthy()
  expect(box().queryByText(/이어 붙였어요/)).toBeNull()
  expect(onApplied).not.toHaveBeenCalled()
  expect(send).not.toHaveBeenCalled()
  fireEvent.click(within(ask).getByRole('button', { name: '원고에 반영' }))
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(resumes()[0]).toEqual({ approved: true })
  await waitFor(() => expect(box().getByText('4화 초안 끝에 이어 붙였어요.')).toBeTruthy())
  expect(onApplied).toHaveBeenCalledWith(4)
  expect(box().queryByRole('region', { name: '원고 반영' })).toBeNull()
  expect(box().getByRole('button', { name: '새 시뮬레이션' })).toBeTruthy()
})

it('반영하지 않기는 승인 없이 답하고 반영하지 않았다고 알린다', async () => {
  review()
  setup((_input, emit) => { finish(emit, scene([narrate(0), speak(1)], { status: 'completed' }), { approval: 'declined' }) })
  await waitFor(() => expect(lines()).toHaveLength(2))
  fireEvent.click(box().getByRole('button', { name: '반영하지 않기' }))
  await waitFor(() => expect(box().getByText('반영하지 않았어요. 장면은 대화에 남아 있어요.')).toBeTruthy())
  expect(resumes()[0]).toEqual({ approved: false })
  expect(onApplied).not.toHaveBeenCalled()
})

// 고치는 줄의 새 글은 Turn의 draft에만 있어, 그 상태로 반영하면 서버의 옛 장면이 붙는데 화면에는 고친 입력이 남던 문제.
it('승인 대기 장면에서 줄을 고치는 동안에는 원고 반영을 막고 이유를 알리며, 취소하면 다시 열어 준다', async () => {
  review()
  setup()
  await waitFor(() => expect(lines()).toHaveLength(2))
  const approve = () => box().getByRole('button', { name: '원고에 반영' }) as HTMLButtonElement
  expect(approve().disabled).toBe(false)
  fireEvent.click(within(lines()[1]).getByRole('button', { name: '이 줄 고치기' }))
  fireEvent.change(within(lines()[1]).getByRole('textbox'), { target: { value: '"고친 말."' } })
  expect(approve().disabled).toBe(true)
  expect(box().getByText('고치는 줄을 저장하거나 취소하면 원고에 반영할 수 있어요.')).toBeTruthy()
  fireEvent.click(approve())
  expect(send).not.toHaveBeenCalled()
  fireEvent.click(within(lines()[1]).getByRole('button', { name: '수정 취소' }))
  expect(approve().disabled).toBe(false)
  expect(box().queryByText('고치는 줄을 저장하거나 취소하면 원고에 반영할 수 있어요.')).toBeNull()
})

it('고치던 줄이 다시 말하기로 지워져도 원고 반영 잠금이 풀린다(잠금이 남아 승인할 수 없게 되지 않는다)', async () => {
  review()
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  setup((_input, emit) => { reviewAt(emit, scene([narrate(0, '문이 다시 닫혔다.')], { status: 'completed' })) })
  await waitFor(() => expect(lines()).toHaveLength(2))
  fireEvent.click(within(lines()[1]).getByRole('button', { name: '이 줄 고치기' }))
  expect((box().getByRole('button', { name: '원고에 반영' }) as HTMLButtonElement).disabled).toBe(true)
  fireEvent.click(within(lines()[0]).getByRole('button', { name: '다시 말하기' }))
  await waitFor(() => expect(lines()).toHaveLength(1))
  // 새 장면이 붙는 순간에는 요청이 아직 끝나지 않아 잠겨 있다. 끝난 뒤 잠금(고치던 줄 수)이 남아 있지 않아야 반영할 수 있다.
  await waitFor(() => expect((box().getByRole('button', { name: '원고에 반영' }) as HTMLButtonElement).disabled).toBe(false))
})

it('승인 대기에서 장면 이어 가기는 남긴 끼어들기와 함께 next를 보내 장면을 다시 진행한다', async () => {
  review()
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0), speak(1), speak(2, '리안', '"한 번 더."')])) }, () => {})
  await waitFor(() => expect(lines()).toHaveLength(2))
  fireEvent.change(box().getByRole('textbox', { name: /끼어들기/ }), { target: { value: '리안이 끼어든다' } })
  fireEvent.click(box().getByRole('button', { name: '남기기' }))
  fireEvent.click(box().getByRole('button', { name: '장면 이어 가기' }))
  await waitFor(() => expect(lines()).toHaveLength(3))
  expect(resumes()[0]).toEqual({ approved: true, scene: { action: 'next', note: '리안이 끼어든다' } })
  serve()
})

it('승인 대기 중 남긴 끼어들기는 반영 버튼으로는 가지 않는다고 알리고, 새 시뮬레이션의 첫 턴에 새어 들어가지 않는다', async () => {
  review()
  setup(
    (_input, emit) => { finish(emit, scene([narrate(0), speak(1)], { status: 'completed' }), { approval: 'declined' }) },
    (_input, emit) => { pauseAt(emit, scene([narrate(0)])) },
    (_input, emit) => { reviewAt(emit, scene([narrate(0)], { status: 'completed' })) })
  await waitFor(() => expect(lines()).toHaveLength(2))
  const ask = box().getByRole('region', { name: '원고 반영' })
  expect(within(ask).queryByText('끼어들기는 장면 이어 가기에만 실려요.')).toBeNull()
  fireEvent.change(box().getByRole('textbox', { name: /끼어들기/ }), { target: { value: '리안이 끼어든다' } })
  fireEvent.click(box().getByRole('button', { name: '남기기' }))
  expect(within(ask).getByText('끼어들기는 장면 이어 가기에만 실려요.')).toBeTruthy()
  fireEvent.click(within(ask).getByRole('button', { name: '반영하지 않기' }))
  await waitFor(() => expect(box().getByRole('button', { name: '새 시뮬레이션' })).toBeTruthy())
  expect(resumes()[0]).toEqual({ approved: false }) // 반영 버튼의 답에는 끼어들기가 실리지 않는다.
  fireEvent.click(box().getByRole('button', { name: '새 시뮬레이션' }))
  fireEvent.change(await box().findByRole('textbox', { name: '전제' }), { target: { value: PREMISE } })
  pick('카엘')
  fireEvent.click(startButton())
  await waitFor(() => expect(send).toHaveBeenCalledTimes(3))
  expect(resumes()[2]).toEqual({ approved: true, scene: { action: 'next' } }) // 이전 장면에서 남긴 끼어들기가 새 장면에 실리지 않는다.
})

it('실패한 장면은 승인 대기여도 원고 반영을 묻지 않고 이유만 보인다(완료로 꾸미지 않는다)', async () => {
  reload({ status: 'waiting', steps: [stepOf(scene([narrate(0)], { status: 'failed', stopReason: 'call_limit' }))], missingInputs: [], awaitingApproval: 'character_simulation' })
  setup()
  await waitFor(() => expect(lines()).toHaveLength(1))
  expect(box().getByText('실패')).toBeTruthy()
  expect(box().queryByText('완료')).toBeNull()
  expect(box().getByText('실패 이유').parentElement?.textContent).toBe('실패 이유 호출 한도에 닿아 멈췄어요')
  for (const name of ['원고에 반영', '반영하지 않기']) expect(box().queryByRole('button', { name })).toBeNull()
})

it('검사에 걸려 멈춘 장면은 이유를 보이고 줄 수정·다시 말하기·장면 끝내기를 열어 둔다(완료로 꾸미지 않는다)', async () => {
  reload({ status: 'waiting', steps: [stepOf(scene([narrate(0), speak(1)], { status: 'stopped', stopReason: 'check_failed' }))], missingInputs: [], awaitingScene: 'character_simulation' })
  setup()
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(box().getByText('멈춤')).toBeTruthy()
  expect(box().queryByText('완료')).toBeNull()
  expect(box().getByText('멈춘 이유').parentElement?.textContent).toBe('멈춘 이유 검사를 통과하지 못했어요')
  expect(box().getByText('멈춘 장면이에요. 줄을 고치거나 다시 말하게 한 뒤 재생해 이어 가세요.')).toBeTruthy()
  expect(box().queryByText(/일시정지됨/)).toBeNull()
  expect((within(lines()[1]).getByRole('button', { name: '다시 말하기' }) as HTMLButtonElement).disabled).toBe(false)
  expect(box().getByRole('button', { name: '장면 끝내기' })).toBeTruthy()
  for (const name of ['원고에 반영', '반영하지 않기']) expect(box().queryByRole('button', { name })).toBeNull()
})

it('작가가 끝낸 장면이 멈춤 상태로 승인을 기다리면 상태는 그대로 알리고 원고 반영은 물을 수 있다', async () => {
  reload({ status: 'waiting', steps: [stepOf(scene([narrate(0), speak(1)], { status: 'stopped', stopReason: 'turn_limit' }))], missingInputs: [], awaitingApproval: 'character_simulation', approvalEpisode: 4 })
  setup()
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(box().getByText('멈춤')).toBeTruthy()
  expect(box().getByRole('button', { name: '원고에 반영' })).toBeTruthy()
})

it('실행이 이어 갈 수 없게 멈춤으로 끝나면 줄 행동 없이 채팅으로 다시 요청하라고 안내한다', async () => {
  paused(narrate(0), speak(1))
  setup((_input, emit) => {
    const stopped = scene([narrate(0), speak(1)], { status: 'stopped', stopReason: 'turn_limit' })
    store.reply = { status: 'failed', steps: [stepOf(stopped)], missingInputs: [] }
    emit({ type: 'step', step: store.reply.steps[0] })
    emit({ type: 'done', reply: store.reply })
  })
  await waitFor(() => expect(lines()).toHaveLength(2))
  fireEvent.click(box().getByRole('button', { name: '재생' }))
  await waitFor(() => expect(box().getByText('흐름 수정이나 다시 시도는 채팅으로 요청해 주세요.')).toBeTruthy())
  expect(box().getByText('멈춘 이유').parentElement?.textContent).toBe('멈춘 이유 턴 한도(12)에 닿았어요 · 장면 끝내기로 반영할 수 있어요')
  expect(box().queryByRole('button', { name: '다시 말하기' })).toBeNull()
  expect(box().queryByRole('group', { name: '장면 진행' })).toBeNull()
  expect(box().getByRole('button', { name: '새 시뮬레이션' })).toBeTruthy()
})

// ── 안내(notice): 원고 발췌를 쓰지 못해 세계관 설정만으로 만들었을 때 등 서버가 장면에 붙이는 한 줄 ──
const NOTICE = '원고 발췌를 검색하지 못해 세계관 설정만으로 만들었어요.'
it('장면에 안내(notice)가 있으면 대본 위에 role=status 한 줄로 보인다', async () => {
  reload({ status: 'waiting', steps: [stepOf(scene([narrate(0), speak(1)], { notice: NOTICE }))], missingInputs: [], awaitingScene: 'character_simulation' })
  setup()
  await waitFor(() => expect(lines()).toHaveLength(2))
  const note = box().getByText(NOTICE)
  expect(note.getAttribute('role')).toBe('status')
  expect(note.classList.contains('stage-notice')).toBe(true)
  const script = box().getByRole('list', { name: '장면 대본' }).parentElement as HTMLElement
  expect(note.compareDocumentPosition(script) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy() // 안내가 대본보다 앞(위)이다.
  expect(box().getAllByText(NOTICE)).toHaveLength(1)
})

it.each([[null], [undefined], ['']])('안내(notice)가 %s이면 안내 줄을 두지 않는다', async (notice) => {
  reload({ status: 'waiting', steps: [stepOf(scene([narrate(0), speak(1)], { notice }))], missingInputs: [], awaitingScene: 'character_simulation' })
  setup()
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(stage().querySelector('.stage-notice')).toBeNull()
})

it('진행 중 누적 결과로 안내가 생기면 곧바로 보이고, 이후 결과에서 사라지면 함께 사라진다', async () => {
  let second!: () => void
  setup(
    (_input, emit) => { pauseAt(emit, scene([narrate(0)], { notice: NOTICE })) },
    async (_input, emit) => { await new Promise<void>((resolve) => { second = resolve }); pauseAt(emit, scene([narrate(0), speak(1)], { notice: null })) },
    () => {})
  await begin()
  await waitFor(() => expect(box().getByText(NOTICE)).toBeTruthy())
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2))
  await act(async () => { second() })
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(box().queryByText(NOTICE)).toBeNull()
  serve()
})

// ── 멈춘 이유: 서버는 stopReason에 코드값을, 사람이 읽을 문장은 단계 error에 준다 ──
const stoppedScene = (stopReason: string | null) => reload({
  status: 'waiting', missingInputs: [], awaitingScene: 'character_simulation',
  steps: [stepOf(scene([narrate(0), speak(1)], { status: 'stopped', stopReason }))],
})
const reasonLine = () => box().getByText('멈춘 이유').parentElement?.textContent

it('단계 error 문장이 있으면 그것을 멈춘 이유로 보이고 코드 문구로 덮어쓰지 않는다', async () => {
  reload({
    status: 'waiting', missingInputs: [], awaitingScene: 'character_simulation',
    steps: [stepOf(scene([narrate(0), speak(1)], { status: 'stopped', stopReason: 'turn_limit' }), { status: 'failed', error: '인물 대사 턴 한도(12)까지 장면이 끝나지 않아 멈췄어요.' })],
  })
  setup()
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(reasonLine()).toBe('멈춘 이유 인물 대사 턴 한도(12)까지 장면이 끝나지 않아 멈췄어요.')
  expect(box().queryByText(/장면 끝내기로 반영할 수 있어요/)).toBeNull()
  expect(box().queryByText(/turn_limit/)).toBeNull()
})

it.each([
  ['check_failed', '검사를 통과하지 못했어요'],
  ['beat_rejected', '인물이 비트를 거부했어요'],
  ['turn_limit', '턴 한도(12)에 닿았어요 · 장면 끝내기로 반영할 수 있어요'],
  ['call_limit', '호출 한도에 닿아 멈췄어요'],
])('단계 error가 없으면 stopReason 코드 %s를 사람이 읽을 문구로 보인다(코드는 그대로 찍지 않는다)', async (code, text) => {
  stoppedScene(code)
  setup()
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(reasonLine()).toBe(`멈춘 이유 ${text}`)
  expect(box().queryByText(new RegExp(code))).toBeNull()
})

it('알 수 없는 코드는 장면이 멈췄다고만 알리고, 이유가 아예 없으면 이유 줄을 두지 않는다', async () => {
  stoppedScene('some_future_code')
  const view = setup()
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(reasonLine()).toBe('멈춘 이유 장면이 멈췄어요')
  expect(box().queryByText(/some_future_code/)).toBeNull()
  view.unmount()
  stoppedScene(null)
  setup()
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(box().queryByText('멈춘 이유')).toBeNull()
})

it('실패한 장면도 단계 error 문장을 실패 이유로 보인다', async () => {
  reload({
    status: 'waiting', missingInputs: [], awaitingApproval: 'character_simulation',
    steps: [stepOf(scene([narrate(0)], { status: 'failed', stopReason: null }), { status: 'failed', error: '시뮬레이션이 호출 한도를 넘어 멈췄어요.' })],
  })
  setup()
  await waitFor(() => expect(lines()).toHaveLength(1))
  expect(box().getByText('실패 이유').parentElement?.textContent).toBe('실패 이유 시뮬레이션이 호출 한도를 넘어 멈췄어요.')
})

// ── 비트 거부로 멈춘 장면(#356): 거부한 인물 카드(설정집)와 흐름을 고쳐 다시 시도한다. '이대로 진행'은 없다 ──
const REJECTION = '카엘이(가) 비트 “성문 대면”을(를) 따르지 않아 멈췄어요. 인물 설정이나 흐름을 고친 뒤 다시 시도해 주세요. 이유: 자존심 때문에'
const rejected = (by: string | null = 'c1') => scene([narrate(0)], {
  beats: [{ index: 0, text: '성문 대면', status: 'rejected', rejectedBy: by }, { index: 1, text: '협상', status: 'pending' }],
  status: 'stopped', stopReason: 'beat_rejected',
})
const rejectedReload = (by: string | null = 'c1') => reload({ status: 'waiting', missingInputs: [], awaitingScene: 'character_simulation', steps: [stepOf(rejected(by), { status: 'failed', error: REJECTION })] })
const fixLink = (name: string) => box().queryByRole('link', { name })

it('비트 거부로 멈춘 장면은 이유와 함께 거부한 인물 카드의 설정집 편집 화면 링크와 흐름 고치기를 보이고 이대로 진행은 없다', async () => {
  rejectedReload()
  setup()
  await waitFor(() => expect(lines()).toHaveLength(1))
  expect(reasonLine()).toBe(`멈춘 이유 ${REJECTION}`)
  const card = await box().findByRole('link', { name: '설정집에서 고치기' })
  expect(card.getAttribute('href')).toBe('/worldstudio/world-1?card=c1') // 이 작품에 연결된 세계관의 거부한 인물 카드
  expect([card.getAttribute('target'), card.getAttribute('rel')]).toEqual(['_blank', 'noreferrer']) // 새 탭이라 무대와 쓰던 원고가 그대로 남는다
  expect(box().getByRole('link', { name: '흐름 고치기' }).getAttribute('href')).toBe('/plot') // 호스트가 준 플롯 패널 열기를 이 이름으로 보인다
  expect(box().queryByText(/이대로 진행/)).toBeNull()
  expect((box().getByRole('button', { name: '재생' }) as HTMLButtonElement).disabled).toBe(false) // 고친 뒤 재생하면 그 비트부터 다시 시도한다
})

it('비트 거부가 아니거나, 거부한 인물을 모르거나, 연결한 내 세계관이 없으면(이어받은 원작은 읽기 전용) 있는 만큼만 보인다', async () => {
  stoppedScene('check_failed')
  const first = setup()
  await waitFor(() => expect(lines()).toHaveLength(2))
  await pause()
  expect([fixLink('설정집에서 고치기'), fixLink('흐름 고치기')]).toEqual([null, null])
  first.unmount()
  rejectedReload(null) // 거부한 인물 id를 모르는 옛 결과
  const second = setup()
  await waitFor(() => expect(box().getByRole('link', { name: '흐름 고치기' })).toBeTruthy())
  await pause()
  expect(fixLink('설정집에서 고치기')).toBeNull()
  second.unmount()
  owned.mockResolvedValue([summary('world-other', 'other-work')]) // 이 작품에 연결한 내 세계관이 없다
  rejectedReload('c1')
  setup()
  await waitFor(() => expect(box().getByRole('link', { name: '흐름 고치기' })).toBeTruthy())
  await pause()
  expect(fixLink('설정집에서 고치기')).toBeNull()
})

it('설정집을 고친 뒤 재생하면 거부했던 비트부터 다시 시도하고(next) 장면이 이어지면 고치기 안내는 사라진다', async () => {
  rejectedReload()
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0), speak(1)], { beats: [{ index: 0, text: '성문 대면', status: 'pending', rejectedBy: null }] })) }, () => {})
  await waitFor(() => expect(lines()).toHaveLength(1))
  await box().findByRole('link', { name: '설정집에서 고치기' })
  fireEvent.click(box().getByRole('button', { name: '재생' }))
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(resumes()[0]).toEqual({ approved: true, scene: { action: 'next' } })
  expect([fixLink('설정집에서 고치기'), fixLink('흐름 고치기')]).toEqual([null, null])
  serve()
})

// ── 실패 ──
it('턴 도중 오류는 사유를 알리고 저절로 다음 턴을 보내지 않으며 재생으로 다시 시도한다', async () => {
  setup(
    (_input, emit) => { pauseAt(emit, scene([narrate(0)])) },
    (_input, emit) => { emit({ type: 'error', message: '모델 호출에 실패했어요.' }) },
    (_input, emit) => { reviewAt(emit, scene([narrate(0), speak(1)], { status: 'completed' })) })
  await begin()
  await waitFor(() => expect(box().getByRole('alert').textContent).toContain('모델 호출에 실패했어요.'))
  await pause()
  expect(send).toHaveBeenCalledTimes(2)
  expect(lines()).toHaveLength(1)
  // 오류로 멈춘 것을 작가가 멈춘 일시정지처럼 알리지 않는다.
  expect(box().getByText('오류로 멈췄어요 · 재생하면 다시 시도해요')).toBeTruthy()
  expect(box().getByText('오류로 멈춤')).toBeTruthy()
  expect(box().queryByText(/일시정지/)).toBeNull()
  fireEvent.click(box().getByRole('button', { name: '재생' }))
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(send).toHaveBeenCalledTimes(3)
  expect(box().queryByRole('alert')).toBeNull()
  expect(box().queryByText(/오류로 멈/)).toBeNull()
})

it('서버가 별도 오류 없이 멈춘(stopped) 장면을 턴 사이 대기로 돌려주면 저절로 다시 보내지 않고 재생을 눌러야 이어 간다', async () => {
  const halted = scene([narrate(0), speak(1)], { status: 'stopped', stopReason: 'check_failed' })
  setup(
    (_input, emit) => { pauseAt(emit, scene([narrate(0)])) },
    (_input, emit) => {
      const steps = [stepOf(halted, { status: 'failed', error: '검사를 통과하지 못했어요.' })]
      store.reply = { status: 'waiting', steps, missingInputs: [], awaitingScene: 'character_simulation' }
      emit({ type: 'step', step: steps[0] })
      emit({ type: 'waiting', steps, missingInputs: [], awaitingScene: 'character_simulation' })
      emit({ type: 'done', reply: store.reply })
    },
    (_input, emit) => { reviewAt(emit, scene([narrate(0), speak(1)], { status: 'completed' })) })
  await begin()
  await waitFor(() => expect(box().getByText('멈춘 이유')).toBeTruthy())
  await pause()
  expect(send).toHaveBeenCalledTimes(2) // 같은 실패를 되풀이하는 세 번째 요청을 저절로 보내지 않는다.
  fireEvent.click(box().getByRole('button', { name: '재생' }))
  await waitFor(() => expect(send).toHaveBeenCalledTimes(3))
  expect(resumes()[2]).toEqual({ approved: true, scene: { action: 'next' } })
})

// 이력을 다시 읽는 await 사이에 작품이 바뀌면, 이전 작품 요청의 뒷정리가 새 작품의 멈춘 장면을 저절로 재생하게 만들던 문제.
// 저장된 대화를 복원해 둔 채 장면 조작을 보내고(새 대화 id를 정하는 요청이면 id가 정해진 뒤 도는 이력 조회 effect가 한 번 더 불려 호출 순서가 흔들린다),
// 요청이 끝난 뒤 저장된 내용을 읽는 이력 조회 하나만 붙잡은 채 작품을 바꾼다.
it('이력을 읽는 사이 작품이 바뀌면 이전 작품 요청의 뒷정리가 새 작품의 장면 신호(sceneTicket)를 올리지 않는다', async () => {
  const waitingScene = scene([narrate(0)])
  const reply: ChatReply = { status: 'waiting', steps: [stepOf(waitingScene)], missingInputs: [], awaitingScene: 'character_simulation' }
  sessions.mockImplementation(async (work: string) => (work === 'w' ? [{ threadId: 'a', title: '대화', updatedAt: '' }] : []))
  let hold = false
  let releaseHistory!: () => void
  history.mockImplementation(async (_work: string, id: string) => {
    if (hold) { hold = false; await new Promise<void>((resolve) => { releaseHistory = resolve }) }
    return { threadId: id, title: '', turns: [{ request: '시뮬레이션', reply }] }
  })
  serve((_input, emit) => { pauseAt(emit, waitingScene) })
  const { result, rerender } = renderHook(({ work }) => useWritingChatViewModel(work, BASIS), { initialProps: { work: 'w' } })
  await waitFor(() => expect(result.current.awaiting).toBe('scene'))
  hold = true
  let sending!: Promise<boolean>
  act(() => { sending = result.current.sceneAction({ action: 'next' }) })
  await waitFor(() => expect(hold).toBe(false)) // 요청이 끝나 저장된 내용을 읽는 이력 조회가 붙잡혔다.
  rerender({ work: 'w2' })
  await act(async () => { releaseHistory(); await sending })
  expect(result.current.sceneTicket).toBe(0)
})

it('작가가 멈춘 장면은 오류가 따로 있어도 일시정지로 알린다', async () => {
  paused(narrate(0), speak(1))
  setup()
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(box().getByText('일시정지됨 · 재생하면 다음 줄을 만들어요.')).toBeTruthy()
  expect(box().getByText('일시정지')).toBeTruthy()
  expect(box().queryByText(/오류로 멈/)).toBeNull()
})

it('오류 상자의 다시 불러오기는 저장된 장면을 다시 읽어 오류를 지운다(기록을 못 읽어 장면이 사라진 때의 복구)', async () => {
  paused(narrate(0), speak(1))
  let failing = false
  history.mockImplementation(async () => {
    if (failing) throw new Error('대화를 불러오지 못했어요.')
    return { threadId: 'a', title: '', turns: store.reply ? [{ request: store.request, reply: store.reply }] : [] }
  })
  setup((_input, emit) => { failing = true; pauseAt(emit, scene([narrate(0), speak(1), speak(2, '리안', '"저예요."')])) })
  await waitFor(() => expect(lines()).toHaveLength(2))
  fireEvent.click(box().getByRole('button', { name: '재생' }))
  await waitFor(() => expect(box().getByRole('alert').textContent).toContain('대화를 불러오지 못했어요.'))
  expect(box().queryByRole('list', { name: '장면 대본' })).toBeNull() // 읽지 못한 기록을 가짜로 채우지 않는다.
  failing = false
  fireEvent.click(box().getByRole('button', { name: '다시 불러오기' }))
  await waitFor(() => expect(lines()).toHaveLength(3))
  expect(box().queryByRole('alert')).toBeNull()
})

it('시작 요청이 실패하면 옛 장면으로 돌아가지 않고 입력한 양식을 그대로 둔 채 사유를 알린다', async () => {
  reload({ status: 'completed', steps: [stepOf(scene([narrate(0)], { status: 'completed' }), { applied: { episode: 4, revision: 2 } })], missingInputs: [] })
  setup(() => { throw new Error('서버에 보내지 못했어요.') })
  await waitFor(() => expect(screen.getByTestId('chat-line').textContent).toBe('시뮬레이션 완료 · 1턴'))
  fireEvent.click(screen.getByRole('button', { name: '시뮬레이션' })) // 끝난 장면이 있어도 버튼은 새 시작 양식부터 연다.
  await box().findByRole('group', { name: '시뮬레이션 방식' })
  fireEvent.change(box().getByRole('textbox', { name: '전제' }), { target: { value: PREMISE } })
  pick('카엘')
  fireEvent.click(startButton())
  await waitFor(() => expect(box().getByRole('alert').textContent).toContain('서버에 보내지 못했어요.'))
  expect(box().queryByRole('list', { name: '장면 대본' })).toBeNull()
  expect((box().getByRole('textbox', { name: '전제' }) as HTMLInputElement).value).toBe(PREMISE)
  expect((box().getByRole('checkbox', { name: '카엘' }) as HTMLInputElement).checked).toBe(true)
  expect(startButton().disabled).toBe(false) // 고치지 않고 다시 보낼 수 있다.
})

it('장면 없이 끝난 요청(AI가 되묻거나 거절)은 답을 보이고 요청 입력을 이어 둔다', async () => {
  setup((_input, emit) => {
    store.reply = { status: 'clarify', message: '어느 인물의 시점으로 쓸까요?', steps: [], missingInputs: [] }
    emit({ type: 'done', reply: store.reply })
  })
  await begin()
  await waitFor(() => expect(box().getByText('어느 인물의 시점으로 쓸까요?')).toBeTruthy())
  expect(await box().findByRole('textbox', { name: '전제' })).toBeTruthy()
  expect(box().queryByRole('list', { name: '장면 대본' })).toBeNull()
})

it('장면이 시작되고 나면 그 뒤 일반 채팅의 답이 시작 양식에 새어 나오지 않는다', async () => {
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0)])) }, (_input, emit) => { reviewAt(emit, scene([narrate(0)], { status: 'completed' })) })
  await begin()
  await waitFor(() => expect(box().getByRole('button', { name: '원고에 반영' })).toBeTruthy())
  // 작가가 채팅에서 장면과 상관없는 질문을 하고 AI가 일반 답으로 응답한 저장 상태.
  store.reply = { status: 'completed', message: '카엘은 서른 살이에요.', steps: [{ feature: 'story_context', status: 'completed', result: { text: '카엘은 서른 살이에요.' } }], missingInputs: [] }
  serve((_input, emit) => { emit({ type: 'done', reply: store.reply! }) })
  fireEvent.click(box().getByRole('button', { name: '장면 이어 가기' }))
  await waitFor(() => expect(box().getByRole('textbox', { name: '전제' })).toBeTruthy())
  expect(box().queryByText('카엘은 서른 살이에요.')).toBeNull()
})

it('대본 안의 조작 영역(줄 행동·수정 입력·검사 접기)은 aria-live를 꺼 새 줄만 읽히게 한다', async () => {
  paused(narrate(0), speak(1))
  setup()
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(lines()[1].querySelector('.stage-actions')?.getAttribute('aria-live')).toBe('off')
  expect(lines()[1].querySelector('details')?.getAttribute('aria-live')).toBe('off')
  fireEvent.click(within(lines()[1]).getByRole('button', { name: '이 줄 고치기' }))
  expect(lines()[1].querySelector('form.stage-edit')?.getAttribute('aria-live')).toBe('off')
})

it('장면 결과 형식이 어긋나 단계가 실패하면 가짜 장면 없이 실패 사유를 알린다', async () => {
  setup((_input, emit) => {
    const step: ChatStep = { feature: 'character_simulation', status: 'failed', error: '인물 시뮬레이션 결과 형식을 확인할 수 없어요.' }
    store.reply = { status: 'failed', steps: [step], missingInputs: [] }
    emit({ type: 'step', step })
    emit({ type: 'done', reply: store.reply })
  })
  await begin()
  await waitFor(() => expect(box().getByRole('alert').textContent).toContain('인물 시뮬레이션 결과 형식을 확인할 수 없어요.'))
  expect(box().queryByRole('list', { name: '장면 대본' })).toBeNull()
})

// ── 열고 닫기 ──
it('저장된 진행 중 장면이 있으면 닫혀 있던 무대가 저절로 열리고, 닫으면 장면이 계속돼도 다시 열리지 않는다', async () => {
  reload({ status: 'waiting', steps: [stepOf(scene([narrate(0)]))], missingInputs: [], awaitingScene: 'character_simulation' })
  setup((_input, emit) => { pauseAt(emit, scene([narrate(0), speak(1)])) }, (_input, emit) => { reviewAt(emit, scene([narrate(0), speak(1)], { status: 'completed' })) })
  await waitFor(() => expect(lines()).toHaveLength(1))
  fireEvent.click(box().getByRole('button', { name: '재생' }))
  fireEvent.click(box().getByRole('button', { name: '무대 닫기' }))
  expect(screen.queryByRole('region', { name: '인물 시뮬레이션 무대' })).toBeNull()
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2))
  await waitFor(() => expect(screen.getByTestId('chat-line').textContent).toBe('시뮬레이션 완료 · 2턴'))
  expect(screen.queryByRole('region', { name: '인물 시뮬레이션 무대' })).toBeNull()
})

it('저장된 장면이 이미 끝나 있으면 무대를 저절로 열지 않고, 시뮬레이션 버튼은 끝난 장면 대신 새 시작 양식부터 연다', async () => {
  reload({ status: 'completed', steps: [stepOf(scene([narrate(0)], { status: 'completed' }), { applied: { episode: 4, revision: 2 } })], missingInputs: [] })
  setup()
  await waitFor(() => expect(screen.getByTestId('chat-line').textContent).toBe('시뮬레이션 완료 · 1턴'))
  expect(screen.queryByRole('region', { name: '인물 시뮬레이션 무대' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '시뮬레이션' }))
  expect(await box().findByRole('textbox', { name: '전제' })).toBeTruthy()
  expect(box().queryByRole('list', { name: '장면 대본' })).toBeNull()
})

it('끝난 장면 기록은 채팅의 무대 열기로 읽기 전용으로 다시 보고, 새 요청 입력은 새 시뮬레이션 버튼으로 연다(#420)', async () => {
  reload({ status: 'completed', steps: [stepOf(scene([narrate(0)], { status: 'completed' }), { applied: { episode: 4, revision: 2 } })], missingInputs: [] })
  setup()
  await waitFor(() => expect(screen.getByTestId('chat-line').textContent).toBe('시뮬레이션 완료 · 1턴'))
  fireEvent.click(screen.getByRole('button', { name: '무대 열기' }))
  expect(lines()).toHaveLength(1)
  expect(box().getByText('4화 초안 끝에 이어 붙였어요.')).toBeTruthy()
  expect(box().queryByRole('textbox', { name: '전제' })).toBeNull()
  // 기록은 읽기 전용이다: 줄 수정·다시 말하기·원고 반영·재생은 없다.
  expect(box().queryByRole('button', { name: '다시 말하기' })).toBeNull()
  expect(box().queryByRole('region', { name: '원고 반영' })).toBeNull()
  expect(box().queryByRole('button', { name: '재생' })).toBeNull()
  fireEvent.click(box().getByRole('button', { name: '새 시뮬레이션' }))
  expect(await box().findByRole('textbox', { name: '전제' })).toBeTruthy()
})

// 마지막 턴이 시뮬레이션이 아니어도 대화에 남은 가장 최근 장면 기록을 다시 볼 수 있다. 저장된 응답은 한 턴뿐이라 여러 턴 이력을 직접 준다.
const finishedTurn = (extra: Partial<ChatStep> = {}) => ({ request: '시뮬레이션', reply: { status: 'completed', steps: [stepOf(scene([narrate(0), speak(1)], { status: 'completed' }), extra)], missingInputs: [] } as ChatReply })
const chatTurn = (request: string, message: string) => ({ request, reply: { status: 'completed', message, steps: [], missingInputs: [] } as ChatReply })

it('끝난 장면 뒤에 일반 채팅이 이어졌어도 무대 열기는 대화에 남은 가장 최근 장면 기록을 보여 준다(#420)', async () => {
  sessions.mockResolvedValue([{ threadId: 'a', title: '대화', updatedAt: '' }])
  history.mockResolvedValue({ threadId: 'a', title: '', turns: [finishedTurn({ approval: 'declined' }), chatTurn('이 장면 어때?', '긴장감이 좋아요.')] })
  setup()
  fireEvent.click(screen.getByRole('button', { name: '무대 열기' }))
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(box().getByText('반영하지 않았어요. 장면은 대화에 남아 있어요.')).toBeTruthy()
  expect(box().queryByRole('textbox', { name: '전제' })).toBeNull()
  // 지난 장면이 있어도 채팅 한 줄·저절로 열림 판단은 마지막 턴만 본다: 일반 채팅 턴에서는 장면 줄이 없고 무대도 저절로 열리지 않았다.
  expect(screen.getByTestId('chat-line').textContent).toBe('')
})

it('끝난 장면이 있는 대화에서 새 시뮬레이션 요청이 장면 없이 끝나면 지난 장면이 아니라 답과 요청 입력을 보인다(#420)', async () => {
  sessions.mockResolvedValue([{ threadId: 'a', title: '대화', updatedAt: '' }])
  let turns = [finishedTurn()]
  history.mockImplementation(async () => ({ threadId: 'a', title: '', turns }))
  serve((input, emit) => {
    const reply: ChatReply = { status: 'clarify', message: '어느 인물로 할까요?', steps: [], missingInputs: [] }
    turns = [...turns, { request: 'request' in input ? input.request : '', reply }]
    emit({ type: 'done', reply })
  })
  render(<Provider store={createAppStore()}><Host /></Provider>)
  fireEvent.click(screen.getByRole('button', { name: '무대 열기' }))
  await waitFor(() => expect(lines()).toHaveLength(2))
  fireEvent.click(box().getByRole('button', { name: '새 시뮬레이션' }))
  fireEvent.change(await box().findByRole('textbox', { name: '전제' }), { target: { value: PREMISE } })
  fireEvent.click(box().getByRole('checkbox', { name: '카엘' }))
  fireEvent.click(box().getByRole('button', { name: '시뮬레이션 시작' }))
  expect(await box().findByText('어느 인물로 할까요?')).toBeTruthy()
  expect(box().getByRole('textbox', { name: '전제' })).toBeTruthy()
  expect(box().queryByRole('list', { name: '장면 대본' })).toBeNull()
})

it('일반 채팅을 보내는 동안에도 지난 장면 기록은 진행 중인 장면으로 보이지 않고 무대가 저절로 열리지 않는다(#420)', async () => {
  sessions.mockResolvedValue([{ threadId: 'a', title: '대화', updatedAt: '' }])
  history.mockResolvedValue({ threadId: 'a', title: '', turns: [finishedTurn(), chatTurn('이 장면 어때?', '긴장감이 좋아요.')] })
  let release!: () => void
  serve(async (_input, emit) => {
    await new Promise<void>((resolve) => { release = resolve })
    emit({ type: 'done', reply: { status: 'completed', message: '좋아요', steps: [], missingInputs: [] } })
  })
  const { result } = renderHook(() => { const chat = useWritingChatViewModel('w', BASIS); return { chat, stage: useSimulationStageViewModel(chat) } })
  await waitFor(() => expect(result.current.stage.simulation).not.toBeNull()) // 지난 장면(두 줄)을 읽기 전용으로 쥔다
  expect(result.current.stage.rows).toHaveLength(2)
  expect(result.current.stage.live).toBe(false)
  expect(result.current.stage.open).toBe(false)
  let sending!: Promise<boolean>
  act(() => { sending = result.current.chat.send('이어서 써 줘') })
  await waitFor(() => expect(result.current.chat.streaming).toBe(true))
  expect(result.current.stage.simulation).toBeNull() // 흐르는 요청 동안은 새 요청의 장면과 섞이지 않게 지난 장면을 쥐지 않는다
  expect(result.current.stage.live).toBe(false)
  expect(result.current.stage.open).toBe(false)
  await act(async () => { release(); await sending })
  expect(result.current.stage.open).toBe(false)
  expect(result.current.stage.live).toBe(false)
})

it('진행 중인 장면에서 시뮬레이션 버튼은 요청 입력이 아니라 장면을 연다', async () => {
  reload({ status: 'waiting', steps: [stepOf(scene([narrate(0)]))], missingInputs: [], awaitingScene: 'character_simulation' })
  setup()
  await waitFor(() => expect(lines()).toHaveLength(1))
  fireEvent.click(box().getByRole('button', { name: '무대 닫기' }))
  fireEvent.click(screen.getByRole('button', { name: '시뮬레이션' }))
  expect(lines()).toHaveLength(1)
  expect(box().queryByRole('textbox', { name: '전제' })).toBeNull()
})

it('끝난 장면에서 새 시뮬레이션을 누르면 요청 입력으로 돌아간다', async () => {
  review()
  setup((_input, emit) => { finish(emit, scene([narrate(0), speak(1)], { status: 'completed' }), { approval: 'declined' }) })
  await waitFor(() => expect(lines()).toHaveLength(2))
  fireEvent.click(box().getByRole('button', { name: '반영하지 않기' }))
  fireEvent.click(await box().findByRole('button', { name: '새 시뮬레이션' }))
  expect(await box().findByRole('textbox', { name: '전제' })).toBeTruthy()
  expect(box().queryByRole('list', { name: '장면 대본' })).toBeNull()
})

// ── 자동 스크롤 ──
it('새 줄이 붙으면 맨 아래에 있던 대본은 따라 내려가고, 위로 올려 읽는 중이면 그대로 둔다', async () => {
  let second!: () => void
  let third!: () => void
  setup(
    (_input, emit) => { pauseAt(emit, scene([narrate(0)])) },
    async (_input, emit) => { await new Promise<void>((resolve) => { second = resolve }); pauseAt(emit, scene([narrate(0), speak(1)])) },
    async (_input, emit) => { await new Promise<void>((resolve) => { third = resolve }); pauseAt(emit, scene([narrate(0), speak(1), speak(2, '리안')])) }, () => {})
  await begin()
  await waitFor(() => expect(lines()).toHaveLength(1))
  const log = box().getByRole('list', { name: '장면 대본' }).parentElement as HTMLElement
  Object.defineProperties(log, { scrollHeight: { value: 900, configurable: true }, clientHeight: { value: 300, configurable: true } })
  log.scrollTop = 600 // 맨 아래(900 - 300)
  fireEvent.scroll(log)
  await waitFor(() => expect(send).toHaveBeenCalledTimes(2))
  await act(async () => { second() })
  await waitFor(() => expect(lines()).toHaveLength(2))
  expect(log.scrollTop).toBe(900)
  log.scrollTop = 100 // 위로 올려 읽는 중
  fireEvent.scroll(log)
  await waitFor(() => expect(send).toHaveBeenCalledTimes(3))
  await act(async () => { third() })
  await waitFor(() => expect(lines()).toHaveLength(3))
  expect(log.scrollTop).toBe(100)
  serve()
})

it('같은 회차에서 계획을 저장하면 열린 흐름 양식과 실행 요청도 최신 순서로 갱신한다', async () => {
  list.mockResolvedValue([plan('a', '이전', '카엘')])
  const appStore = createAppStore()
  const view = render(<Provider store={appStore}><Host /></Provider>)
  await openForm()
  // IF에서 고른 인물은 흐름의 자동 추천 갱신을 막지 않는다.
  fireEvent.click(box().getByRole('checkbox', { name: '카엘' }))
  fireEvent.click(box().getByRole('radio', { name: /흐름/ }))
  list.mockResolvedValue([plan('a', '나중', '카엘', { position: 1 }), plan('b', '먼저', '리안', { position: 0 })])
  view.rerender(<Provider store={appStore}><Host plansVersion={1} startBlocker="계획을 저장해 주세요." /></Provider>)
  await waitFor(() => expect(beatValues()).toEqual(['먼저: 리안', '나중: 카엘']))
  expect(startButton().disabled).toBe(true)
  view.rerender(<Provider store={appStore}><Host plansVersion={1} /></Provider>)
  await waitFor(() => expect(startButton().disabled).toBe(false))
  serve((_input, emit) => finish(emit, scene([], { status: 'completed' })))
  fireEvent.click(startButton())
  await waitFor(() => expect(send).toHaveBeenCalledTimes(1))
  expect(inputs()[0]).toMatchObject({ simulation: { mode: 'flow', beats: ['먼저: 리안', '나중: 카엘'] } })
})

it('양식에서 비트를 고친 뒤 계획이 다시 읽혀도 고친 비트를 덮지 않는다', async () => {
  list.mockResolvedValue([plan('a', '이전', '카엘')])
  const appStore = createAppStore()
  const view = render(<Provider store={appStore}><Host /></Provider>)
  await openForm()
  fireEvent.click(box().getByRole('radio', { name: /흐름/ }))
  fireEvent.change(box().getByRole('textbox', { name: '비트 1' }), { target: { value: '내가 고친 비트' } })
  list.mockResolvedValue([plan('a', '나중', '카엘')])
  view.rerender(<Provider store={appStore}><Host plansVersion={1} /></Provider>)
  await box().findByText(/장면 계획 1개를 불러왔어요/)
  await waitFor(() => expect(startButton().disabled).toBe(false))
  expect(beatValues()).toEqual(['내가 고친 비트'])
  fireEvent.click(box().getByRole('button', { name: '장면 계획으로 되돌리기' }))
  expect(beatValues()).toEqual(['나중: 카엘'])
})
