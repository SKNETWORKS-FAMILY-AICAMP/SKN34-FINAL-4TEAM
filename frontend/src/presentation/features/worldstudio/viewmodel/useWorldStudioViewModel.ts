import { cardLibraryRows, type WritingIssue, worldSealIssues, worldWritingIssues } from '../../../../domain/entities/worldStudioWriting'
import { type CardPane, parseCardPane, setPaneQuery } from './cardPanels'
import { initialWorldStudioFlow, legacyTabTarget, type ManageView, NEW_WORLD_QUERY, parseManageView, type StudioStep, studioMode, worldStudioFlow } from './worldStudioFlow'
import { listingOf, needsPublicConfirm, PUBLIC_CONFIRM, publicationNotice } from './worldPublication'
import { useWorldCoverImage } from '../../../shared/useWorldCoverImage'
import { useCardImages } from '../../../shared/useCardImages'
import { useLinkedEpisodeLimit } from './useLinkedEpisodeLimit'
import { worldStudioStorage } from './worldStudioStorage'
import { useDocFill } from './useDocFill'
import { useWorldReview } from './useWorldReview'
import {
  applyRelationChanges,
  assertNoNewRelationDuplicates,
  cardDeletionInfo,
  editStudioSetting,
  type RelationInput,
  removeCard,
} from '../../../../domain/entities/studioRelations'
import { areaPatch, type CardType, cardTypeOf, cardTypePatch } from '../../../../domain/entities/studioCards'
import { useCallback, useContext, useEffect, useReducer, useRef, useState } from 'react'
import { RestoreContext } from '../../../shared/session/restoreContext'
import { WorldStudioLeaveContext } from './worldStudioLeaveGuard'
import { useLocation, useNavigate, useParams, useSearchParams } from 'react-router'
import { appContainer } from '../../../../app/appContainer'
import { appendImported, type ImportedSettings } from '../../../shared/importCards'
import {
  newSetting,
  type SettingItem,
  type StudioSetting,
  type StudioWorld,
  type WorldPublicationInput,
  worldWriteLock,
} from '../../../../domain/entities/studioWorld'
import type { WorldReviewUseCase } from '../../../../domain/usecases/WorldReviewUseCase'
import type { WorldStudioUseCase } from '../../../../domain/usecases/WorldStudioUseCase'

/** 채팅의 World 반영이 서버 초안을 바꿨는데 저장하지 않은 변경이 있어 다시 읽지 않았을 때의 안내(#546). */
const AI_DRAFT_CHANGED = '설정집 초안이 AI 반영으로 바뀌었어요. 저장하지 않은 변경을 정리한 뒤 다시 불러오세요.'
/** 대규모 세계관에서 관계 전체를 지우거나 바꿀 수 있는 기능을 막을 때. */
export const LARGE_WORLD_UNSUPPORTED = '대규모 세계관에서는 아직 지원하지 않아요'
export const LITE_CARD_LOADING = '카드를 불러오는 중이에요.'
export const LITE_ORDER_NOTE = '본문을 아직 열지 않은 카드의 공개 순서는 확인하지 않아요.'
const LARGE_RELATION_LIMIT = 3000
const degreeMap = (large: boolean, degrees: Record<string, number> | null | undefined) => (large && degrees ? new Map(Object.entries(degrees)) : new Map<string, number>())
const RELATION_CACHE_LIMIT = 20

/** 편집 화면을 게시판에서 들어와 연 기록인지(그 앞 기록이 게시판이라 '← 설정집'이 한 걸음 뒤로 가면 된다). */
const cameFromBoard = (state: unknown) => typeof state === 'object' && state !== null && 'fromList' in state && state.fromList === true

/** 편집 중인 카드를 주소에서 지운다: 그 카드의 화면(`pane`)도 함께다. */
const dropCard = (query: URLSearchParams) => { query.delete('card'); query.delete('pane') }

export function useWorldStudioViewModel(
  useCase: WorldStudioUseCase = appContainer.resolve('worldStudioUseCase'),
  reviewUseCase: WorldReviewUseCase | null = appContainer.resolve('worldReviewUseCase'),
) {
  const { worldId = '' } = useParams()
  const restoring = useContext(RestoreContext)
  const navigate = useNavigate()
  const location = useLocation()
  const leaveGuard = useContext(WorldStudioLeaveContext)
  const [flow, dispatchFlow] = useReducer(worldStudioFlow, initialWorldStudioFlow)
  const [params, setParams] = useSearchParams()
  const mode = studioMode(params)
  const view = parseManageView(params.get('view'))
  const cardParam = params.get('card') ?? ''
  const pane = parseCardPane(params.get('pane')) // 설정 카드 편집 화면에서 고른 본문 화면(개요·문서·관계·버전·공개 순서): 주소가 정본이라 새로고침·공유해도 유지된다
  const legacyTab = params.get('tab')
  // 보기·마법사 표시·편집 중인 카드는 주소의 쿼리라 새로고침해도 유지되고, 바꿀 때는 기본으로 기록을 쌓지 않는다(같은 화면 이동이라 이탈 확인도 하지 않는다).
  // setSearchParams는 같은 틱에 두 번 부르면 뒤 호출이 앞 호출을 덮으므로, 주소를 바꾸는 동작은 한 번의 호출로 묶는다.
  const editParams = (change: (next: URLSearchParams) => void, replace = true, state: unknown = location.state) => setParams((current) => {
    const next = new URLSearchParams(current)
    change(next)
    return next
  }, { replace, state })
  const leaveWizard = () => editParams((query) => query.delete(NEW_WORLD_QUERY))
  /** 설정집 화면의 보기를 바꾼다. 편집 화면이 열려 있으면 함께 닫는다. */
  const setView = (next: ManageView) => {
    if (next === view && !selected) return
    editParams((query) => {
      dropCard(query)
      if (next === 'book') query.delete('view')
      else query.set('view', next)
    })
  }
  const [reviewOpen, setReviewOpen] = useState(false) // AI 검토 시트(설정집 검토 + AI 후보 검토)
  // 옛 주소의 ?tab=은 그 탭을 대신한 보기·시트로 옮긴다(AI 후보 검토는 AI 검토 시트, 확정 버전·세계관 탐색은 설정집).
  useEffect(() => {
    const target = legacyTabTarget(legacyTab)
    if (!target) return
    setParams((current) => {
      const next = new URLSearchParams(current)
      next.delete('tab')
      if (target.view === 'book') next.delete('view')
      else next.set('view', target.view)
      return next
    }, { replace: true })
    if (target.review) setReviewOpen(true)
  }, [legacyTab, setParams])
  const [cardFilter, setCardFilter] = useState<CardType | 'all'>('all')
  const [cardQuery, setCardQuery] = useState('')
  const [relationWorld, setRelationWorld] = useState('')
  const [relationRequest, setRelationRequest] = useState<{ id: string; seq: number } | null>(null)
  const [relationKey, setRelationKey] = useState(0)
  const [episode, setEpisode] = useState<number | null>(null) // 관계 기준 회차(DEC-51, '이 회차 시점으로 보기'). null이면 최신 회차이고, 읽기가 이 회차 시점의 관계를 쓴다. 저장은 바뀐 관계마다의 N화부터(`fromEpisode`)로 기록하고, 삭제한 관계만 이 회차에서 끝난다.
  const [largeWorld, setLargeWorld] = useState(false) // 관계 수가 3000을 넘으면 관계를 처음 받지 않는다. 카드 본문은 열 때 받는다.
  const [cardLoad, setCardLoad] = useState<{ id: string; status: 'loading' | 'error'; message: string } | null>(null)
  const [relationDegrees, setRelationDegrees] = useState<ReadonlyMap<string, number>>(() => new Map())
  const relationCache = useRef(new Map<string, { relationships: StudioSetting[]; truncated: boolean }>())
  const returnCard = useRef('')
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'failed'>('idle')
  const [worlds, setWorlds] = useState<StudioWorld[]>([])
  const [saved, setSaved] = useState<StudioWorld | null>(null)
  const [editing, setEditing] = useState<StudioWorld | null>(null)
  const [cardUndo, setCardUndo] = useState<
    {
      worldId: string
      id: string
      title: string
      person: boolean
      before: StudioSetting[]
      after: StudioSetting[]
      wasDirty: boolean
    } | null
  >(null)
  const [dirty, setDirty] = useState(false)
  const [relationDirty, setRelationDirty] = useState(false)
  // 편집 중인 카드는 주소의 card이고, 초안에 없는 카드(새로고침으로 사라진 미저장 카드·지운 카드)면 없는 것으로 본다.
  const selected = editing?.settings.some((row) => row.item.id === cardParam) ? cardParam : ''
  // 불러온 초안에 없는 카드를 가리키는 card는 주소에서 지운다(기록은 쌓지 않는다). 두면 새로고침으로 사라진 미저장 카드의 id가 남아, 카드 삭제의 history back이 그 옛 기록에 착지할 때마다 설정집 화면인데 주소에는 없는 카드가 붙는다(#470).
  useEffect(() => {
    if (!editing || !cardParam || selected) return
    setParams((current) => {
      const next = new URLSearchParams(current)
      dropCard(next)
      return next
    }, { replace: true })
  }, [editing, cardParam, selected, setParams])
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(restoring)
  const [reviewBusy,setReviewBusy]=useState(false)
  const [publishing, setPublishing] = useState<WorldPublicationInput | null>(null) // 전송 중인 공개 설정. 컨트롤만 이 값을 앞서 보이고 칩·링크는 서버 값을 따른다
  const [coverRevision, setCoverRevision] = useState(0) // 표지를 올리거나 지울 때마다 올라가 이미지를 다시 읽게 한다
  const [coverAction, setCoverAction] = useState<'upload' | 'remove' | null>(null)
  const [imageUploading, setImageUploading] = useState(false) // 설정 카드 대표 이미지를 올리는 중
  useEffect(() => {
    leaveGuard?.setDirty(dirty)
    return () => leaveGuard?.setDirty(false)
  }, [dirty, leaveGuard])
  useEffect(() => {
    leaveGuard?.setRelationDirty(relationDirty)
    return () => leaveGuard?.setRelationDirty(false)
  }, [relationDirty, leaveGuard])
  const editingId = editing?.id
  useEffect(() => {
    dispatchFlow({ type: 'world', id: editingId })
    setCardFilter('all')
    setCardQuery('')
    setRelationWorld('')
    setRelationRequest(null)
    returnCard.current = ''
  }, [editingId])
  // 주소만으로 관계도 보기를 열어도(새로고침·공유) 관계 편집기가 마운트되게 한다. 한 번 열린 편집기는 보기를 옮겨도 남아 적용하지 않은 입력을 지킨다.
  useEffect(() => {
    if (mode === 'manage' && view === 'people' && editingId) setRelationWorld(editingId)
  }, [mode, view, editingId])
  /** 작성 모드는 단계를 옮기고, 관리 모드는 그 단계에 해당하는 보기(설정 카드 → 설정집, 관계 연결 → 관계도)로 옮긴다. 열려 있던 편집 화면은 닫는다. */
  const goStep = (step: StudioStep) => {
    dispatchFlow({ type: 'step', step })
    if (step === 'relations' && editing) setRelationWorld(editing.id)
    if (mode === 'manage') setView(step === 'relations' ? 'people' : 'book')
    else if (selected) editParams(dropCard)
  }
  /** 설정 카드의 편집 화면을 연다([pane]이 있으면 그 본문 화면으로, 게시판 상태 칩이 칩에 맞는 화면으로 연다. 없으면 지금 화면 그대로). 게시판에서 들어올 때는 기록을 쌓아 뒤로가기·'← 설정집'이 게시판으로 돌아오게 하고, 편집 화면 안에서 다른 카드로 옮길 때는 같은 기록을 바꾼다. */
  const editCard = (id: string, pane?: CardPane) => {
    const scope = largeWorld ? 'summary' as const : 'full' as const
    const row = editing?.settings.find((item) => item.item.id === id)
    if (row && cardLibraryRows([row], 'all', '', scope).length && !cardLibraryRows([row], cardFilter, cardQuery, scope).length) {
      setCardFilter('all')
      setCardQuery('')
    }
    dispatchFlow({ type: 'step', step: 'cards' })
    editParams((query) => { query.set('card', id); if (pane) setPaneQuery(query, pane) }, !!selected, selected ? location.state : { fromList: true })
  }
  /** 편집 화면의 본문 화면을 바꾼다(기록을 쌓지 않는다). 기본인 문서는 주소에 쓰지 않는다. */
  const setPane = (next: CardPane) => editParams((query) => setPaneQuery(query, next))
  /** 편집 화면을 닫고 설정집 화면으로 돌아온다. 게시판에서 들어왔으면 한 걸음 뒤로(기록이 쌓이지 않는다), 주소로 바로 들어왔으면 주소만 바꾼다. */
  const closeCard = () => {
    if (selected && cameFromBoard(location.state)) navigate(-1)
    else editParams(dropCard)
  }
  /** 관계도 보기를 열고 그 관계의 편집 패널을 연다(관계 편집기가 이 요청을 받아 두 설정을 고르고 그 행에 초점을 둔다). */
  const editRelation = (id: string) => {
    setRelationRequest((previous) => ({ id, seq: (previous?.seq ?? 0) + 1 }))
    goStep('relations')
  }
  const loadWorld = useCallback(async (id: string, signal?: AbortSignal, at?: number) => {
    if (useCase.supportsLazyRelations) {
      const summary = await useCase.readSummary(id, signal, at)
      if (summary.relationshipCount !== null && summary.relationshipCount > LARGE_RELATION_LIMIT) return { world: summary.world, large: true, degrees: summary.relationshipDegrees }
    }
    return { world: await useCase.read(id, signal, at), large: false, degrees: null }
  }, [useCase])
  const generation = useRef(0)
  const listStamp = useRef(0)
  const mutation = useRef<AbortController | null>(null)
  const cardAbort = useRef<AbortController | null>(null)
  const loadingCard = useRef('')
  const cardEpoch = useRef(0)
  const [cardWave, setCardWave] = useState(0)
  const dropCards = () => {
    cardAbort.current?.abort()
    cardAbort.current = null
    loadingCard.current = ''
    cardEpoch.current += 1
  }
  const install = (w: StudioWorld) => {
    listStamp.current += 1
    relationCache.current = new Map()
    dropCards()
    setCardWave((n) => n + 1)
    setCardUndo(null)
    setSaved(w)
    setEditing(structuredClone(w))
    setSaveState('idle')
    setDirty(false)
    setCardLoad(null)
    setWorlds((ws) => [...ws.filter((x) => x.id !== w.id), w])
  }
  useEffect(() => {
    if (restoring) return
    const controller = new AbortController()
    const current = ++generation.current
    const stamp = ++listStamp.current
    setCardUndo(null)
    setSaved(null)
    setEditing(null)
    setDirty(false)
    setEpisode(null)
    setLargeWorld(false)
    setCardLoad(null)
    setRelationDegrees(new Map())
    relationCache.current = new Map()
    setError('')
    setMessage('')
    setBusy(true)
    const alive = () => generation.current === current && !controller.signal.aborted
    useCase.list(controller.signal).then((ws) => {
      if (generation.current !== current || listStamp.current !== stamp) return
      setWorlds(ws)
    }).catch((e: unknown) => {
      if (!alive() || worldId) return
      setError(e instanceof Error ? e.message : '세계관을 읽지 못했어요.')
    }).finally(() => {
      if (!worldId && generation.current === current) setBusy(false)
    })
    if (worldId) {
      loadWorld(worldId, controller.signal).then((opened) => {
        if (generation.current !== current) return
        setLargeWorld(opened.large)
        setRelationDegrees(degreeMap(opened.large, opened.degrees))
        setSaved(opened.world)
        setEditing(structuredClone(opened.world))
      }).catch((e: unknown) => {
        if (!alive()) return
        setError(e instanceof Error ? e.message : '세계관을 읽지 못했어요.')
      }).finally(() => {
        if (generation.current === current) setBusy(false)
      })
    }
    return () => {
      controller.abort()
      dropCards()
      mutation.current?.abort()
      mutation.current = null
      generation.current = current + 1
    }
  }, [useCase, worldId, restoring, attempt, loadWorld])
  useEffect(() => {
    if (!dirty && !relationDirty) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty, relationDirty])
  const perform = async (action: (signal: AbortSignal) => Promise<void>) => {
    if (mutation.current || reviewBusy) return
    const controller = new AbortController()
    mutation.current = controller
    const current = generation.current
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await action(controller.signal)
    } catch (e) {
      if (current === generation.current) {
        setError(e instanceof Error ? e.message : '요청하지 못했어요. 입력은 유지돼요.')
      }
    } finally {
      if (mutation.current === controller) mutation.current = null
      if (current === generation.current) setBusy(false)
    }
  }
  const apply = (w: StudioWorld, current: number) => {
    if (generation.current === current) install(w)
  }
  const writeLock = worldWriteLock(editing ?? saved)
  const patch = (p: Partial<StudioWorld>) => {
    if (writeLock) return
    if (p.settings && editing) {
      const before = new Map(editing.settings.map((row) => [row.item.id, row]))
      if (p.settings.some((row) => row.lite && JSON.stringify(row) !== JSON.stringify(before.get(row.item.id)))) {
        setError(LARGE_WORLD_UNSUPPORTED)
        return
      }
    }
    setCardUndo(null)
    setEditing((w) => w ? { ...w, ...p } : null)
    setDirty(true)
    setMessage('')
  }
  const changeRelations = (change: (settings: StudioSetting[]) => StudioSetting[]) => {
    if (!editing || busy || writeLock) return
    try {
      const settings = change(editing.settings)
      if (settings !== editing.settings) patch({ settings })
      setError('')
      return settings
    } catch (e) {
      setError(e instanceof Error ? e.message : '관계를 변경하지 못했어요.')
    }
  }
  // 연결된 소설의 마지막 회차(없는 회차를 공개 회차로 정하지 못하게 한다, 결정 5): 연결이 없거나 읽는 중·실패면 undefined다.
  const episodeLimit = useLinkedEpisodeLimit(saved?.linkedWorkId ?? null, relationKey) // relationKey는 세계관을 서버에서 다시 읽을 때마다 오르므로 그때 소설의 회차 수도 다시 읽는다
  const writingIssues = editing ? worldWritingIssues(editing, saved ?? undefined, episodeLimit) : []
  // 이름·설명 인라인 저장은 초안 전체를 저장하므로, 저장하지 않은 수정이나 저장 전 확인 항목이 있으면 그 변경이 검사 없이 함께 저장된다 → 먼저 저장하게 막는다.
  const infoLocked = dirty || writingIssues.length > 0
  // 저장할 수 있는지: 바뀐 것이 있거나 한 번도 저장한 적 없는 세계관(첫 저장)이고, 저장 전 확인 항목이 없다.
  const canSave = !writeLock && !busy && !reviewBusy && (dirty || saved?.version === 0) && writingIssues.length === 0
  // 관계 기준 회차를 바꿀 수 없는 이유(바꿀 수 있으면 빈 글): 회차를 모르는 데모(메모리), 소설이 없어 1화 하나뿐인 세계관, 진행 중인 AI 후보 검토·확정 버전 요청, 다시 읽으면 잃는 저장하지 않은 변경.
  const episodeLock = !useCase.supportsRelationEpisodes ? '데모에서는 지원하지 않아요.'
    : !saved?.linkedWorkId ? '소설을 연결하면 회차별로 기록할 수 있어요.'
    : reviewBusy ? 'AI 후보 검토·확정 버전 요청이 진행 중이라 회차를 바꿀 수 없어요.'
    : dirty || relationDirty ? '저장하지 않은 변경이 있어 회차를 바꿀 수 없어요. 먼저 세계관을 저장하세요.' : ''
  // 설정 삭제는 카드 변경이라 회차 시점이 아니라 최신 저장에서만 받는다(서버도 회차를 지정한 저장의 카드 삭제를 422로 거절한다).
  // 대규모 모드는 관계가 비어 있어 확인창이 함께 지워지는 관계를 0개로 세고, 서버는 남은 관계가 있으면 422로 거절한다.
  const deleteLock = largeWorld ? LARGE_WORLD_UNSUPPORTED : episode === null ? '' : '설정 삭제는 최신 회차에서 할 수 있어요.'
  // 관계마다 'N화부터'를 정하는 세계관인지(DEC-54 2단계): 소설을 연결한 서버 세계관이다. 연결하지 않았거나 데모(메모리)면 칸을 숨기고 1화로 저장한다.
  const relationFrom = useCase.supportsRelationEpisodes && !!saved?.linkedWorkId
  // 회차를 고른 채 저장할 때 삭제한 관계는 그 회차에서 끝나는 것으로 기록된다(바꾼 관계는 자기 N화부터가 정한다).
  const endedRelations = (() => {
    if (episode === null || !saved || !editing) return 0
    const kept = new Set(editing.settings.map((s) => s.item.id))
    return saved.settings.filter((s) => s.item.kind === 'relation' && !kept.has(s.item.id)).length
  })()
  const publication: WorldPublicationInput = { visibility: saved?.visibility ?? 'private', genre: saved?.genre ?? null }
  const demo = import.meta.env.MODE === 'mockup'
  const listing = listingOf(saved, demo)
  const cover = useWorldCoverImage(useCase, saved?.id, !!saved?.hasCover && useCase.supportsCover, coverRevision)
  const cardImages = useCardImages(useCase, saved?.id)
  // 초안 저장: 이름·설명 인라인 편집과 '세계관 저장'이 같은 흐름을 쓴다.
  const persist = async (target: StudioWorld, signal: AbortSignal) => {
    const current = generation.current
    setSaveState('saving')
    try {
      if (saved && saved.id === target.id) {
        assertNoNewRelationDuplicates(target.settings, saved.settings)
      }
      if (largeWorld) {
        const savedWorld = await useCase.saveSummary(target, signal, episode ?? undefined)
        apply(savedWorld, current)
        if (current === generation.current) setRelationDegrees(degreeMap(true, savedWorld.relationshipDegrees))
      } else apply(await useCase.save(target, signal, episode ?? undefined), current)
      if (current === generation.current) {
        setMessage(worldStudioStorage(import.meta.env.MODE).saved)
      }
    } catch (e) {
      if (current === generation.current) setSaveState('failed')
      throw e
    }
  }
  // 설정집 AI 검토(#394): 게시판의 상태 칸과 편집 화면의 지적 목록이 같은 결과를 보도록 여기서 하나만 만든다.
  const review = useWorldReview({ useCase: reviewUseCase, id: worldId || undefined, saved, editing, unsaved: dirty || relationDirty, busy: busy || reviewBusy, patch })
  // 인물 문서 '원고로 채우기 제안'(#847): 편집 화면의 문서 탭이 쓰는 제안 하나를 여기서 갖는다(같은 UseCase·동의 규칙).
  const docFill = useDocFill({ useCase: reviewUseCase, saved, unsaved: dirty || relationDirty, busy: busy || reviewBusy })
  const reload = async(expected?:{resultDraftRevision:number|null;createdCardIds:string[];createdRelationshipIds:string[]})=>{if(dirty||relationDirty)throw new Error('작성 중인 입력을 먼저 저장해 주세요.');const current=generation.current;const opened=await loadWorld(worldId);if(current!==generation.current)throw new Error('다른 세계관으로 이동했어요.');const w=opened.world;if(expected&&(expected.resultDraftRevision===null||w.version<expected.resultDraftRevision||[...expected.createdCardIds,...expected.createdRelationshipIds].some(id=>!w.settings.some(s=>s.item.id===id))))throw new Error('반영된 설정 재조회를 확인하지 못했어요. 같은 요청으로 다시 확인해 주세요.');setLargeWorld(opened.large);setRelationDegrees(degreeMap(opened.large, opened.degrees));install(w);setEpisode(null);setRelationKey(v=>v+1);return w}
  const queryRelations = useCallback(async (cardIds: string[], signal: AbortSignal) => {
    const key = `${episode ?? 'latest'}:${[...cardIds].sort().join(',')}`
    const cache = relationCache.current
    const keep = (value: { relationships: StudioSetting[]; truncated: boolean }) => {
      cache.delete(key)
      cache.set(key, value)
      if (cache.size > RELATION_CACHE_LIMIT) {
        const oldest = cache.keys().next().value
        if (oldest !== undefined) cache.delete(oldest)
      }
    }
    const hit = cache.get(key)
    if (hit) {
      keep(hit)
      return hit
    }
    const result = await useCase.queryRelations(worldId, cardIds, episode ?? undefined, signal)
    if (!signal.aborted && cache === relationCache.current) keep(result)
    return result
  }, [episode, useCase, worldId])
  const cardRelations = useCallback((cardId: string) => useCase.readCardRelations(worldId, cardId, episode ?? undefined), [episode, useCase, worldId])
  const editingRef = useRef(editing)
  editingRef.current = editing
  const ensureCard = useCallback((cardId: string) => {
    const row = editingRef.current?.settings.find((item) => item.item.id === cardId)
    if (!row?.lite) return Promise.resolve()
    if (loadingCard.current === cardId) return Promise.resolve()
    cardAbort.current?.abort()
    const controller = new AbortController()
    cardAbort.current = controller
    loadingCard.current = cardId
    const epoch = cardEpoch.current
    setCardLoad({ id: cardId, status: 'loading', message: '' })
    return useCase.readCard(worldId, cardId, episode ?? undefined, controller.signal).then((full) => {
      if (controller.signal.aborted || epoch !== cardEpoch.current) return
      const swap = (w: StudioWorld | null) => w && { ...w, settings: w.settings.map((item) => item.item.id === cardId && item.lite ? full : item) }
      setSaved(swap)
      setEditing(swap)
      setCardLoad((cur) => cur?.id === cardId ? null : cur)
    }).catch((e: unknown) => {
      if (controller.signal.aborted || epoch !== cardEpoch.current || (e instanceof Error && e.name === 'AbortError')) return
      setCardLoad({ id: cardId, status: 'error', message: e instanceof Error ? e.message : '카드를 불러오지 못했어요.' })
    }).finally(() => {
      if (epoch === cardEpoch.current && loadingCard.current === cardId) loadingCard.current = ''
    })
  }, [episode, useCase, worldId])
  const selectedLite = !!editing?.settings.some((row) => row.item.id === selected && row.lite)
  useEffect(() => {
    if (selected && selectedLite) void ensureCard(selected)
  }, [selected, selectedLite, ensureCard, cardWave])
  return {
    reviewWorldId:worldId,
    /** 처음 읽기를 같은 주소 그대로 다시 한다. */
    retryLoad: () => setAttempt((count) => count + 1),
    setReviewBusy,
    /** 설정집 AI 검토: 동의·요청·결과(지적·수정안)와 수정안 반영. 마지막 결과는 서버가 저장해 세계관을 읽으면 불러오고(#555), 세계관이 바뀌면 지운다. */
    review,
    /** 인물 문서 '원고로 채우기 제안': 동의·요청·제안(원고 문장 줄). 받은 제안은 저장하지 않는 화면 상태이고 반영은 `useCharacterDocs`가 한다. */
    docFill,
    reload,
    /** 채팅의 World 반영이 서버 초안을 바꿨다(#546): 저장하지 않은 변경이 없으면 다시 읽고(true), 있으면 덮어쓰지 않고 안내만 한다(false). */
    aiDraftChanged: async () => {
      if (dirty || relationDirty) {
        setMessage(AI_DRAFT_CHANGED)
        return false
      }
      try {
        await reload()
      } catch (e) {
        setError(e instanceof Error ? e.message : '바뀐 설정집 초안을 다시 읽지 못했어요.')
        return false
      }
      return true
    },
    /** 서버 값으로 초안을 바꾼다. 저장하지 않은 변경·관계 입력은 확인 없이 버리므로, 다른 곳(MCP)에서 바뀐 알림(useMcpChangeWatch)은 입력이 없을 때 자동으로, 있으면 배너를 사용자가 누른 뒤에 부른다. 고른 관계 기준 회차는 유지하고, 읽었으면 true다. */
    refresh: async () => {
      let done = false
      await perform(async (signal) => {
        const current = generation.current
        const opened = await loadWorld(worldId, signal, episode ?? undefined)
        if (generation.current !== current || signal.aborted) return
        setLargeWorld(opened.large)
        setRelationDegrees(degreeMap(opened.large, opened.degrees))
        const world = opened.world
        setRelationKey((key) => key + 1) // 관계 편집기·카드 편집기를 새로 열어 옛 입력이 남지 않게 한다
        setRelationRequest(null)
        setRelationDirty(false)
        apply(world, current)
        done = true
      })
      return done
    },
    storage: worldStudioStorage(import.meta.env.MODE),
    canUndoCardDeletion: !!cardUndo,
    /** 방금 지운 카드(되돌릴 수 있는 동안). 이름·인물 여부로 되돌리기 안내를 만든다. */
    deletedCard: cardUndo ? { id: cardUndo.id, title: cardUndo.title, person: cardUndo.person } : null,
    flow,
    /** 설정집 화면(게시판)의 보기(주소 `?view=`): 설정집·관계도·시간선. 작성 모드는 보기가 없다. */
    view,
    setView,
    /** AI 검토 시트(설정집 검토 + AI 후보 검토)가 열려 있는지(옛 `?tab=analysis` 주소도 이걸 연다). */
    reviewOpen,
    setReviewOpen,
    /** 작성 모드(마법사)를 나가 관리 모드로 간다(주소의 `new` 쿼리를 지운다). 입력은 그대로 남는다. */
    leaveWizard,
    /** 관계 저장이 끝나지 않았으면 저장·관계 편집을 막는 이유. 아니면 null. */
    writeLock,
    canSave,
    cardFilter,
    setCardFilter,
    cardQuery,
    setCardQuery,
    relationWorld,
    relationKey,
    relationRequest,
    goStep,
    editCard,
    closeCard,
    pane,
    setPane,
    saveState,
    resume: () => dispatchFlow({ type: 'resume' }),
    openRelations: (id: string) => {
      returnCard.current = id
      goStep('relations')
    },
    editRelation,
    returnToCard: () => {
      if (returnCard.current) editCard(returnCard.current)
      else goStep('cards')
    },
    cardRows: cardLibraryRows(editing?.settings ?? [], cardFilter, cardQuery, largeWorld ? 'summary' : 'full'),
    writingIssues,
    /** 저장 전 확인 사유가 가리키는 곳을 연다: 설정의 문제면 그 설정의 편집 화면, 관계의 문제면 그 관계의 편집 패널, 세계관 자체의 문제(이름)면 기본 정보 단계다. */
    openIssue: (issue: WritingIssue) => (issue.step === 'relations' ? editRelation(issue.id!) : issue.id ? editCard(issue.id) : goStep('info')),
    sealIssues: saved ? worldSealIssues(saved) : [],
    worlds,
    saved,
    editing,
    dirty,
    relationDirty,
    setRelationDirty,
    confirmRelationDiscard: () => leaveGuard
      ? leaveGuard.confirmRelationDiscard()
      : !relationDirty || window.confirm('적용하지 않은 관계 입력을 버릴까요?'),
    /** 편집 화면에서 보고 있는 카드의 id(없으면 설정집 화면). 주소의 `?card=`에서 정한다. */
    selected,
    error,
    message,
    busy:busy||reviewBusy,
    create: (name: string, description: string) =>
      perform(async (signal) => {
        if (
          leaveGuard
            ? !leaveGuard.confirmBeforeAction()
            : (dirty || relationDirty) && !window.confirm('저장하지 않은 변경이 있어요. 새 세계관을 만들까요?')
        ) return
        const current = generation.current
        const w = await useCase.create(name, description, signal)
        if (generation.current === current) {
          leaveGuard?.allowNextNavigation()
          navigate(`/worldstudio/${w.id}?${NEW_WORLD_QUERY}=1`) // 만든 직후에만 마법사로 연다
        }
      }),
    open: (id: string) => {
      if (
        leaveGuard
          ? !leaveGuard.confirmBeforeAction()
          : (dirty || relationDirty) && !window.confirm('저장하지 않은 변경이 있어요. 이동할까요?')
      ) return
      if (id !== worldId) {
        leaveGuard?.allowNextNavigation()
        navigate('/worldstudio/' + id)
        return
      }
      return perform(async (signal) => {
        const current = generation.current
        const opened = await loadWorld(id, signal)
        if (generation.current === current && !signal.aborted) {
          setLargeWorld(opened.large)
          setRelationDegrees(degreeMap(opened.large, opened.degrees))
          const world = opened.world
          setEpisode(null)
          setRelationKey((key) => key + 1)
          setRelationRequest(null)
          setRelationDirty(false)
          apply(world, current)
        }
      })
    },
    /** 관계 수가 3000을 넘는다. 관계는 비어 있고 필요할 때만 받는다. */
    largeWorld,
    /** 대규모 모드의 카드별 관계 수. 그 회차 summary의 relationshipDegrees. 작은 세계관은 비어 있다. */
    relationDegrees,
    /** 보이는 카드 id의 관계. 회차와 정렬한 id로 캐시한다. */
    queryRelations,
    /** 카드 하나의 관계. 대규모 모드의 미리보기·편집 문단이 부른다. */
    cardRelations,
    /** 가벼운 카드의 본문을 받아 편집본과 저장 기준을 함께 바꾼다. 이미 받은 카드는 다시 묻지 않는다. */
    ensureCard,
    /** 가벼운 카드를 받는 중·실패. 없으면 null. */
    cardLoad,
    /** 관계 기준 회차(DEC-51, 연결된 소설의 회차 순번). null이면 최신 회차다. */
    episode,
    /** 「동일 인물」(#485)을 끝낼 회차: 새로 쓰거나 바꾸는 것은 관계 행의 N화부터가 정하고, 끝내는(삭제하는) 것은 정한 관계 기준 회차가 정한다(정하지 않았으면 null, 연결하지 않은 세계관은 1화 하나뿐이라 1). */
    identityEpisode: episode ?? (saved?.linkedWorkId ? null : 1),
    /** 관계 편집 행이 'N화부터' 칸을 받는지(소설을 연결한 서버 세계관, DEC-54 2단계). 아니면 칸을 숨기고 1화로 저장한다. */
    relationFrom,
    /** 회차를 바꿀 수 없는 이유(데모·소설 미연결·AI 후보 검토·확정 버전 요청 중·저장하지 않은 변경), 바꿀 수 있으면 빈 글이다. */
    episodeLock,
    /** 지난 회차를 연 채 관계를 삭제했을 때, 삭제한 관계가 어느 회차에서 끝나는지(없으면 빈 글). 저장 영역과 검토·저장 단계가 보인다. */
    episodeSaveNote: endedRelations ? `삭제한 관계 ${endedRelations}개는 ${episode}화에서 끝나는 것으로 저장돼요.` : '',
    /** 설정 삭제를 막는 이유(대규모 세계관·회차를 고른 동안), 삭제할 수 있으면 빈 글이다. 삭제 진입점들이 잠그고 이 글을 보인다. */
    deleteLock,
    /** 그 회차 시점의 관계로 초안을 다시 읽는다(null이면 최신). 읽지 못하면 이전 회차 그대로 오류를 보이고, 잠겨 있거나 같은 회차면 읽지 않는다. */
    selectEpisode: (next: number | null) => {
      if (episodeLock || next === episode || !saved) return
      return perform(async (signal) => {
        const current = generation.current
        const opened = await loadWorld(saved.id, signal, next ?? undefined)
        if (generation.current === current && !signal.aborted) {
          setLargeWorld(opened.large)
          setRelationDegrees(degreeMap(opened.large, opened.degrees))
          const world = opened.world
          setEpisode(next)
          setRelationKey((key) => key + 1) // 관계 편집기를 새로 열어 지난 회차의 선택·입력이 남지 않게 한다
          setRelationRequest(null)
          setRelationDirty(false)
          apply(world, current)
        }
      })
    },
    patch,
    applyRelations: (changes: RelationInput[], removed: string[]) =>
      !!changeRelations((settings) => applyRelationChanges(settings, changes, removed, saved?.settings ?? settings)),
    /** 설정 카드(유형 무관) 하나를 지울 때 함께 사라질 관계와 지우지 못하게 막는 설정을 미리 본다. */
    cardDeletionInfo: (id: string) => cardDeletionInfo(editing?.settings ?? [], id),
    /** 설정 카드를 이어진 관계와 함께 초안에서 지운다(저장해야 서버에 반영). 지운 카드가 편집 화면에 열려 있으면 설정집으로 돌아가고, 되돌릴 수 있다. 지웠을 때만 true다. 대규모 세계관이거나 회차를 고른 동안(`deleteLock`)은 이유를 오류로 알리고 지우지 않는다. */
    deleteCard: (id: string) => {
      if (!editing) return false
      if (deleteLock) {
        setError(deleteLock)
        return false
      }
      const before = editing.settings
      const card = before.find((row) => row.item.id === id)
      const after = changeRelations((settings) => removeCard(settings, id))
      if (!after || !card) return false
      setCardUndo({ worldId: editing.id, id, title: card.item.title, person: cardTypeOf(card.item) === 'character', before, after, wasDirty: dirty })
      if (selected === id) closeCard()
      return true
    },
    undoCardDeletion: () => {
      if (
        !editing || !cardUndo || busy || editing.id !== cardUndo.worldId ||
        editing.settings !== cardUndo.after
      ) return
      const id = cardUndo.id
      patch({ settings: cardUndo.before })
      setDirty(cardUndo.wasDirty)
      return id
    },
    /** 초안에 카드를 더하고 그 id를 돌려준다. 편집 화면은 부르는 쪽이 `editCard`로 연다. */
    addCard: (type: CardType | 'note') => {
      if (!editing || busy || writeLock) return
      const s = newSetting()
      if (type === 'note') s.item.kind = 'note'
      else Object.assign(s.item, cardTypePatch(s.item, type, []))
      patch({ settings: [...editing.settings, s] })
      return s.item.id
    },
    changeCardType: (id: string, type: CardType) => {
      if (!editing || busy) return
      const row = editing.settings.find((s) => s.item.id === id)
      if (!row) return
      try {
        const change = cardTypePatch(row.item, type, editing.settings)
        if (Object.keys(change).length) {
          patch({ settings: editStudioSetting(editing.settings, id, change) })
        }
        setError('')
      } catch (e) {
        setError(e instanceof Error ? e.message : '유형을 바꾸지 못했어요.')
      }
    },
    changeArea: (id: string, category: SettingItem['category']) => {
      if (!editing || busy) return
      const row = editing.settings.find((s) => s.item.id === id)
      if (!row) return
      try {
        const change = areaPatch(row.item, category)
        patch({
          settings: editing.settings.map((s) =>
            s.item.id === id ? { ...s, item: { ...s.item, ...change } } : s
          ),
        })
        setError('')
      } catch (e) {
        setError(e instanceof Error ? e.message : '영역을 바꾸지 못했어요.')
      }
    },
    update: (id: string, item: Partial<SettingItem>, labels?: Partial<StudioSetting>) => {
      if (editing) patch({ settings: editStudioSetting(editing.settings, id, item, labels) })
    },
    /**
     * 다른 세계관에서 가져온 카드(와 그 사이 관계)를 초안 끝에 더한다(저장해야 서버에 반영). 더했을 때만 true이고,
     * 서버 한도(설정 카드 10,000개)를 넘기는 등 더할 수 없으면 초안을 그대로 두고 이유를 던진다(가져오기 시트가 보인다).
     */
    importSettings: (imported: ImportedSettings) => {
      if (largeWorld) {
        setError(LARGE_WORLD_UNSUPPORTED)
        return false
      }
      if (!editing || busy || writeLock) return false
      patch({ settings: appendImported(editing.settings, imported, saved?.settings) })
      setMessage(`설정 ${imported.cards.length}개를 초안에 가져왔어요. 저장해야 반영돼요.`)
      return true
    },
    /** 이 세계관에 연결된 내 소설 id(없으면 null). 세계관과 소설은 1:1이고, 연결은 초안 저장과 별개로 서버에 바로 적용된다. */
    linkedWorkId: saved?.linkedWorkId ?? null,
    /** 연결된 소설의 현재 마지막 회차 번호(초안·이어받은 원작 회차 포함, 회차가 없으면 0). 연결이 없거나 읽는 중·읽지 못했으면 undefined라 상한 검사를 하지 않는다(결정 5). */
    episodeLimit,
    /** 연결된 소설의 작품 관리 화면 주소(`/content`의 그 작품). 헤더 행동 줄의 `소설 작성하기`가 간다(없으면 그 자리는 `소설 연결하기`다). */
    linkedWorkHref: saved?.linkedWorkId ? `/content?work=${encodeURIComponent(saved.linkedWorkId)}` : null,
    /** 소설 연결이 바뀌면 화면 상태에 반영한다(저장 응답을 그대로 돌려주는 메모리 저장소에서도 다음 저장 뒤에 남도록 편집본에도 둔다). */
    setLinkedWork: (linkedWorkId: string | null) => {
      setSaved((w) => w && { ...w, linkedWorkId })
      setEditing((w) => w && { ...w, linkedWorkId })
    },
    save: () => {
      if (writeLock) return
      return perform(async (signal) => {
        if (!editing) return
        const current = generation.current
        await persist(editing, signal)
        if (mode === 'write' && current === generation.current) leaveWizard() // 마법사의 첫 저장이 성공하면 관리 모드로
      })
    },
    /** 정보 편집 패널을 잠글지: 저장하지 않은 수정이나 저장 전 확인 항목이 있으면 true다(헤더 '편집' 비활성·패널 저장 잠금). */
    infoLocked,
    /** 정보 편집 패널의 이름·설명. 기존 초안 저장으로 보내고 저장됐을 때만 true다(실패는 오류 문구로 알리고 false). 잠겨 있으면 보내지 않는다. */
    saveInfo: async (name: string, description: string) => {
      if (!editing || infoLocked || writeLock) return false
      let done = false
      await perform(async (signal) => {
        await persist({ ...editing, name, description }, signal)
        done = true
      })
      return done
    },
    /** 작성 모드는 한 번도 저장하지 않은 세계관, 관리 모드는 저장한 적 있는 세계관이다. */
    mode,
    /** 서버에 저장된 공개 범위·장르(값이 없으면 비공개·미지정) */
    publication,
    publishing,
    /** 올린 표지 이미지(소유자 인증 읽기 → 객체 주소). 표지가 없거나 읽는 중·실패면 `url`이 비어 기본 표지를 쓴다. */
    cover,
    /** 표지 저장소가 있는지. 서버 저장소가 없는 데모(메모리)는 표지 올리기를 지원하지 않는다. */
    supportsCover: useCase.supportsCover,
    /** 세계관 삭제 저장소가 있는지(서버·메모리 데모는 있고 일부 대역은 없다). */
    supportsDelete: useCase.supportsDelete,
    /** 끝나지 않은 관계 저장을 마지막으로 완료된 상태로 되돌린다. 확인 전에는 보내지 않고, 성공하면 잠금이 풀리며 거절은 서버 문구를 그대로 알린다. */
    resetIncomplete: () => {
      if (!saved || !writeLock) return
      if (!window.confirm('마지막으로 완료된 상태로 되돌리고, 끝나지 않은 저장 내용은 버립니다. 정리할까요?')) return
      return perform(async (signal) => {
        const current = generation.current
        const next = await useCase.resetIncomplete(saved.id, signal)
        if (generation.current !== current) return
        install(next)
        setEpisode(null)
        setRelationKey((value) => value + 1)
        setMessage('미완료 저장을 정리했어요.')
      })
    },
    /** 세계관을 지운다(서버는 소프트 삭제). 성공하면 내 세계관 목록으로 가고, 거절(연결된 소설 등)은 서버의 이유를 오류로 알리며 이동하지 않는다. */
    deleteWorld: () =>
      perform(async (signal) => {
        if (!saved) return
        const current = generation.current
        await useCase.deleteWorld(saved.id, signal)
        if (generation.current === current) {
          leaveGuard?.allowNextNavigation()
          navigate('/lib?tab=worlds')
        }
      }),
    /** 표지를 올리거나 지우는 중인 동작(없으면 null). */
    coverAction,
    /** 설정 카드 대표 이미지(소유자 인증 읽기 → 객체 주소). 게시판·레일·편집 화면이 같은 이미지를 한 번만 읽고, `supported`가 false인 데모(메모리)는 이미지 올리기를 지원하지 않는다. */
    cardImages,
    /** 카드 이미지를 올리는 중인지. */
    imageUploading,
    /**
     * 설정 카드의 대표 이미지를 올려 붙인다(바꾸기도 같다): 올린 이미지의 id를 초안 카드의 `imageId`로 바꾼다. 올리는 것은 바로 서버에 적용되지만 카드가 그 이미지를 쓰는 것은 초안 수정이라
     * `세계관 저장`과 확정 버전을 거쳐야 공개 화면에 나온다. 바꿀 때 이전 이미지의 객체 주소는 해제한다. 됐을 때만 true이고, 실패하면 이유를 오류로 알리고 초안은 그대로다.
     */
    uploadCardImage: async (id: string, file: File) => {
      if (!saved || !editing || busy || reviewBusy || mutation.current || writeLock) return false
      let done = false
      await perform(async (signal) => {
        const current = generation.current
        setImageUploading(true)
        try {
          const imageId = await useCase.uploadCardImage(saved.id, file, signal)
          if (current === generation.current) {
            const previous = editing.settings.find((row) => row.item.id === id)?.imageId
            patch({ settings: editStudioSetting(editing.settings, id, {}, { imageId }) })
            if (previous) cardImages.release(previous)
            setMessage('이미지를 올렸어요. 세계관을 저장한 뒤 ‘확정 버전 남기기’를 해야 공개 화면에 나와요.')
            done = true
          }
        } finally {
          setImageUploading(false)
        }
      })
      return done
    },
    /** 설정 카드에서 대표 이미지를 뺀다: 서버를 부르지 않고 초안에서 연결(`imageId`)만 지운다(올린 이미지는 확정 버전이 쓸 수 있어 남는다). 저장해야 반영된다. */
    removeCardImage: (id: string) => {
      if (!editing || busy || writeLock) return
      const row = editing.settings.find((s) => s.item.id === id)
      if (!row?.imageId) return
      const { imageId, ...rest } = row
      patch({ settings: editing.settings.map((s) => (s.item.id === id ? rest : s)) })
      cardImages.release(imageId)
    },
    /** 표지를 올리거나(교체 포함) 지운다(`null`). 초안 저장과 별개로 바로 적용되고 됐을 때만 true다. 실패하면 이전 표지 그대로 오류 문구를 보인다. */
    setCover: async (file: File | null) => {
      if (!saved || busy || reviewBusy || mutation.current || writeLock) return false
      let done = false
      await perform(async (signal) => {
        const current = generation.current
        setCoverAction(file ? 'upload' : 'remove')
        try {
          if (file) await useCase.setCover(saved.id, file, signal)
          else await useCase.removeCover(saved.id, signal)
          if (current === generation.current) {
            setSaved((w) => (w && w.id === saved.id ? { ...w, hasCover: !!file } : w))
            setCoverRevision((revision) => revision + 1)
            setMessage(file ? '표지를 올렸어요.' : '표지를 지웠어요. 기본 표지를 써요.')
            done = true
          }
        } finally {
          setCoverAction(null)
        }
      })
      return done
    },
    /** 공개 목록에 나오는지: 공개이고 확정 버전이 있으면 'listed', 공개인데 확정 버전이 없으면 'unlisted'(안내가 필요), 그 밖은 null이다. */
    listing,
    /** 공개 세계관 화면 주소. 공개 목록에 나오는(공개 + 확정 버전) 세계관만 있다. 비공개·확정 버전 없음·데모(메모리)는 링크를 누르면 404이거나 목록에 없다. */
    publicHref: listing === 'listed' && saved ? '/worlds/' + saved.id : null,
    /** 공개 범위·장르를 바로 적용한다(초안 저장과 별개). 같은 값이면 보내지 않고, 비공개에서 공개로 바꿀 때만 한 번 확인한다. 적용됐을 때만 true이고, 실패하면 이전 값 그대로 오류 문구를 보인다. */
    setPublication: async (change: Partial<WorldPublicationInput>) => {
      if (!saved || busy || reviewBusy || mutation.current || writeLock) return false
      const next = { ...publication, ...change }
      if (next.visibility === publication.visibility && next.genre === publication.genre) return false
      if (needsPublicConfirm(publication.visibility, next.visibility) && !window.confirm(PUBLIC_CONFIRM)) return false
      let done = false
      await perform(async (signal) => {
        const current = generation.current
        setPublishing(next)
        try {
          const result = await useCase.setPublication(saved.id, next, signal)
          if (current === generation.current) {
            setSaved((w) => (w && w.id === result.worldId ? { ...w, visibility: result.visibility, genre: result.genre } : w))
            setMessage(publicationNotice(result, demo))
            done = true
          }
        } finally {
          setPublishing(null)
        }
      })
      return done
    },
  }
}
