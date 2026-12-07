import { useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate, useSearchParams } from 'react-router'

import { appContainer } from '../../../../app/appContainer'
import { useAppDispatch, useAppSelector } from '../../../../app/store'
import { genreNameOf } from '../../../../domain/entities/genre'
import { isOwnedPublicWorld, type PublicWorld, type PublicWorldPage } from '../../../../domain/entities/publicWorld'
import type { GenreUseCase } from '../../../../domain/usecases/GenreUseCase'
import type { PublicWorldUseCase } from '../../../../domain/usecases/PublicWorldUseCase'
import { sessionActions } from '../../../shared/session/sessionSlice'
import { useAsyncData } from '../../../shared/useAsyncData'
import { useGenres } from '../../../shared/useGenres'
import { parseBookSort, type BookSort } from '../../../shared/worldBoard'
import { pageItems } from '../../../shared/pageItems'
import { ALL_CHIP, genreCode, worldChips } from '../../../shared/worldGenres'
import { buildWorldAtlas, highlightIds, liveRank, type AtlasNode } from '../worldAtlas'
import {
  bookRows, buildCharacterGraph, buildSettingGraph, cardPage, cardPath, kindCounts, parseBookKind, parseDetailTab, selectVisible, type DetailNode, type DetailTab,
} from '../worldDetail'

/** 공개 상세와 카드 화면의 관리 링크만 판정한다. 내 세계관 조회의 범위는 현재 계정으로 한정한다. */
function useOwnWorld(world: PublicWorld | undefined) {
  const useCase = appContainer.resolve('worldStudioUseCase')
  const member = useAppSelector((s) => !!s.session.role)
  const enabled = member && world !== undefined && !world.demo
  const { data, isError } = useAsyncData(
    (signal) => enabled ? useCase.list(signal) : Promise.resolve(undefined), [useCase, enabled],
  )
  return isOwnedPublicWorld(world, enabled && !isError ? data : undefined)
}

/** 목록을 쪽마다 받아 첫 쪽이 오는 즉시 보여주고, 다음 쪽 실패는 이미 보인 목록을 남긴 채 `moreError`로 알린다. */
function usePublicWorldPages(useCase: PublicWorldUseCase, genre: string | undefined, enabled: boolean) {
  const scope = enabled ? genre ?? '' : '\0'
  const [shown, setShown] = useState<{ scope: string; page: PublicWorldPage }>()
  const page = shown?.scope === scope ? shown.page : undefined
  const result = useAsyncData(async (signal) => {
    if (!enabled) return undefined
    return useCase.listPages(genre === undefined ? {} : { genre }, (next) => {
      if (!signal.aborted) setShown({ scope, page: next })
    }, signal)
  }, [useCase, genre ?? '', enabled])
  return {
    page,
    isLoading: enabled && !page && result.isLoading,
    isError: enabled && result.isError && !page,
    moreError: enabled && result.isError && !!page,
    retry: result.retry,
  }
}

/**
 * 공개 세계관 대시보드의 장르 칩과 그에 맞는 지도·순위·목록. 이 화면에서만 쓰므로 Redux 없이 로컬 상태로 둔다.
 * 지도·'실시간 인기'는 장르와 상관없이 늘 최근 공개 순 전체 목록(`overview`)에서 만들고, 장르 칩은 지도를 흐리게만 한다(`lit`, 추천이면 undefined).
 * 목록은 `listPages`로 쪽마다 받아 첫 쪽이 오면 바로 그린다. 장르 이름은 `useGenres`가 도착하면 채운다.
 * 칩은 추천 + 세계관이 있는 공개 장르이고, 칩의 장르 쿼리(`genre`, 장르 코드)로 다시 읽는 것은 '모아 보기' 목록 하나뿐이다(추천 칩은 전체 목록을 그대로 쓴다). 지도의 장르 노드를 누르면 그 장르 칩이 골라진다.
 * 장르 목록을 읽지 못하면 칩 줄에 실패와 다시 불러오기를 알린다(`genresFailed`).
 * 요청 취소·늦은 응답 무시·실패 재시도는 `useAsyncData`가 맡는다. 첫 쪽이 오기 전·첫 쪽이 실패했을 때는 목록이 없고(`isLoading`·`isError`), 전체가 0개면 `empty`다.
 * 다음 쪽이 실패하면 보인 목록은 남고 `moreError`다.
 */
export function useWorldsViewModel(useCase: PublicWorldUseCase = appContainer.resolve('publicWorldUseCase'), genreUseCase: GenreUseCase = appContainer.resolve('genreUseCase')) {
  const navigate = useNavigate()
  const [chip, setChip] = useState(ALL_CHIP)
  const genres = useGenres(genreUseCase)
  const genre = genreCode(genres.data ?? [], chip)
  const overview = usePublicWorldPages(useCase, undefined, true)
  const filtered = usePublicWorldPages(useCase, genre, genre !== undefined)
  const named = (page: PublicWorldPage | undefined) => {
    const names = genres.data
    return page && names ? { ...page, items: page.items.map((w) => ({ ...w, genreName: genreNameOf(names, w.genre) })) } : page
  }
  const all = useMemo(() => named(overview.page), [overview.page, genres.data])
  const listing = useMemo(() => named(genre ? filtered.page : overview.page), [genre, filtered.page, overview.page, genres.data])
  const chips = useMemo(() => worldChips(genres.data ?? [], all?.items ?? []), [genres.data, all])
  // 지도 그래프는 ForceGraph가 좌표를 붙이고 링크를 바꾸므로 응답마다 새로 만들고 그 안에서는 그대로 쓴다.
  const atlas = useMemo(() => (all ? buildWorldAtlas(all.items) : undefined), [all])
  const lit = useMemo(() => (atlas ? highlightIds(atlas, chip) : undefined), [atlas, chip])
  const rank = useMemo(() => (all ? liveRank(all.items) : undefined), [all])
  const grid = genre ? filtered : overview
  return {
    chips, chip, selectChip: setChip,
    genresFailed: genres.isError && !genres.data, retryGenres: genres.retry,
    filtered: genre !== undefined,
    heading: chips.find((c) => c.genre === chip)?.label ?? chip,
    /** 첫 쪽 전 상태: 불러오는 중 / 첫 쪽 실패(다시 시도) / 공개 세계관이 하나도 없음. 다음 쪽 실패는 `moreError`(목록은 남긴다). */
    isLoading: overview.isLoading, isError: overview.isError, moreError: overview.moreError, retry: overview.retry,
    empty: all?.total === 0,
    /** 메모리 데모 응답이면 true: 화면이 "데모" 안내를 보인다. */
    demo: all?.demo === true,
    atlas, lit, total: all?.total ?? 0,
    liveRank: rank?.worlds ?? [], rankBasis: rank?.basis,
    /** 모아 보기 목록과 그 조회 상태. 장르 칩이면 그 장르 쿼리 결과, 추천이면 전체 목록이다. 추천의 다음 쪽 실패는 화면 위 `moreError` 하나다. */
    list: {
      worlds: listing?.items ?? [], total: listing?.total ?? 0,
      isLoading: grid.isLoading, isError: grid.isError, moreError: genre ? filtered.moreError : false, retry: grid.retry,
    },
    /** 장르 노드는 그 장르 칩 선택으로(칩이 없는 '미지정'은 무시), 세계관 노드는 그 세계관 상세로, 카드 노드는 그 카드의 페이지로 */
    openAtlasNode: (node: AtlasNode) => {
      if (node.kind === 'genre') {
        if (chips.some((c) => c.genre === node.genre)) setChip(node.genre)
      } else if (node.kind === 'card') navigate(cardPath(node.worldId, node.cardId))
      else if (node.kind === 'world') navigate(`/worlds/${node.worldId}`)
    },
  }
}

/**
 * `/worlds/:id`의 세계관(`detail.world`)과 카드가 있는 유형 묶음(`kinds`), 두 그래프(설정 그래프·인물관계도)의 내용.
 * 상세는 `get(id)` 한 번으로 받고 그래프·게시판은 그 응답으로 계산한다. 비공개·없는 세계관은 `isLoading`이 끝난 뒤에도 `detail`이 없고 오류도 아니다(찾을 수 없음).
 * 선택한 탭은 `?tab=overview|book|people|graph`에 두어 새로고침·공유해도 그대로이고, 값이 없거나 알 수 없으면 개요가 기본이며 탭을 옮길 때는 기록을 쌓지 않는다.
 * 그래프는 ForceGraph가 노드에 좌표를 붙이고 링크를 바꾸므로 응답마다 한 번 만들어 탭을 오가도 같은 객체를 쓴다.
 * 그래프 노드를 누르면(`openNode`) 그 카드의 페이지로, 세계관 중심 노드는 세계관 자체를 소개하는 개요 탭으로 이동한다(노드가 `to`를 가진다).
 */
export function useWorldDetailViewModel(id: string | undefined, useCase: PublicWorldUseCase = appContainer.resolve('publicWorldUseCase')) {
  const navigate = useNavigate()
  const dispatch = useAppDispatch()
  const role = useAppSelector((s) => s.session.role)
  const { pathname, search } = useLocation()
  const [params, setParams] = useSearchParams()
  // 세계관 신고 시트(결정 D): 다른 세계관으로 옮기면 열린 시트는 닫는다(이전 세계관 이름으로 신고가 가지 않게).
  const [reporting, setReporting] = useState(false)
  const [shown, setShown] = useState(id)
  if (shown !== id) { setShown(id); setReporting(false) }
  const tab = parseDetailTab(params.get('tab'))
  const { data: world, isLoading, isError, retry } = useAsyncData((signal) => (id ? useCase.get(id, signal) : Promise.resolve(undefined)), [useCase, id])
  const requested = useRef<{ id: string | undefined; active: boolean }>({ id, active: false })
  if (requested.current.id !== id) requested.current = { id, active: false }
  if (tab === 'people' || tab === 'graph') requested.current.active = true
  const active = requested.current.active && !!world
  const relations = useAsyncData((signal) => active && id ? useCase.relationships(id, undefined, signal) : Promise.resolve(undefined), [useCase, id, active])
  const ownsWorld = useOwnWorld(world)
  if (reporting && ownsWorld) setReporting(false)
  const detail = useMemo(() => {
    if (!world) return undefined
    const graphWorld = relations.data ? { ...world, ...relations.data } : world
    return { world, kinds: kindCounts(world), setting: buildSettingGraph(graphWorld), people: buildCharacterGraph(graphWorld) }
  }, [world, relations.data])
  return {
    detail, ownsWorld, isLoading, isError: isError && !world, retry, tab,
    relations, relationsUnavailable: relations.data?.relationshipStatus === 'unavailable',
    setTab: (next: DetailTab) => setParams({ tab: next }, { replace: true }),
    openNode: (node: DetailNode) => navigate(node.to),
    reporting,
    closeReport: () => setReporting(false),
    /** 신고는 회원만 한다. 비회원이면 이 세계관으로 돌아오도록 안내와 함께 로그인 화면으로 보낸다. */
    startReport: () => {
      if (role) return setReporting(true)
      dispatch(sessionActions.requireLogin({ next: pathname + search, msg: '세계관 신고는 로그인한 회원만 할 수 있어요.', role: 'user' }))
      navigate('/login')
    },
  }
}

/**
 * 설정집 탭(게시판). 분류 메뉴(전체·유형)의 선택은 `?type=`에 두어 설정 카드 페이지의 빵부스러기·뒤로 가기가 그 분류로 돌아오게 하고(메뉴 링크가 `tab=book`을 유지한다),
 * 검색어·정렬은 화면 안의 입력이라 로컬 상태다. 세계관마다 새로 마운트되므로(`key`는 View가 준다) 세계관을 옮기면 비워진다.
 * `kind`가 undefined면 전체, `rows`는 필터·정렬을 거친 줄, `total`은 세계관의 모든 카드 수, `counts`는 카드가 있는 유형별 장수(분류 메뉴)다.
 * `picked`는 내 세계관으로 바로 가져오려고 고른 카드 id다. 분류·검색으로 줄이 가려져도 남고, '보이는 설정 모두 선택'(`pickVisible`)은 지금 보이는 줄만 고르거나 푼다.
 */
export function useWorldBookViewModel(world: PublicWorld) {
  const [params] = useSearchParams()
  const [query, setQuery] = useState('')
  const [sort, setSort] = useState<BookSort>('book')
  const counts = useMemo(() => kindCounts(world), [world])
  const kind = parseBookKind(params.get('type'), counts.map((c) => c.kind))
  const rows = useMemo(() => bookRows(world, { kind, query, sort }), [world, kind, query, sort])
  const [page, setPage] = useState(0)
  const paged = pageItems(rows, page, 50)
  const [picked, setPicked] = useState<ReadonlySet<string>>(new Set())
  const visible = paged.items.map((row) => row.cardId)
  return {
    counts, total: world.cards.length, kind, query, setQuery: (value: string) => { setQuery(value); setPage(0) }, sort, selectSort: (value: string) => { setSort(parseBookSort(value)); setPage(0) }, rows, paged, setPage,
    picked, allVisiblePicked: visible.length > 0 && visible.every((id) => picked.has(id)),
    pick: (cardId: string, on: boolean) => setPicked((before) => selectVisible(before, [cardId], on)),
    pickVisible: (on: boolean) => setPicked((before) => selectVisible(before, visible, on)),
    clearPicked: () => setPicked(new Set()),
  }
}

/** `/worlds/:id/cards/:cardId`의 세계관과 카드 한 장의 페이지 내용. 없는 세계관은 `world`가, 그 세계관에 없는 카드는 `page`가 undefined다(`isLoading`·`isError`가 아닐 때). */
export function useWorldCardViewModel(id: string | undefined, cardId: string | undefined, useCase: PublicWorldUseCase = appContainer.resolve('publicWorldUseCase')) {
  const { data: base, isLoading, isError, retry } = useAsyncData((signal) => (id ? useCase.get(id, signal) : Promise.resolve(undefined)), [useCase, id])
  const active = !!base && !!cardId && base.cards.some((card) => card.id === cardId)
  const relations = useAsyncData((signal) => active && id && cardId ? useCase.relationships(id, cardId, signal) : Promise.resolve(undefined), [useCase, id, cardId, active])
  // HTTP 상세는 관계 없이 not-loaded로 오고, 데모 get은 관계를 같이 줄 수 있다. 지연 조회가 오기 전에는 데모 값을 지우지 않는다.
  const world = useMemo(() => {
    if (!base) return base
    if (relations.data) return { ...base, ...relations.data }
    if (relations.isError) return { ...base, relationships: [], relationshipStatus: 'unavailable' as const }
    if (base.relationshipStatus === 'current') return base
    return { ...base, relationships: [], relationshipStatus: 'not-loaded' as const }
  }, [base, relations.data, relations.isError])
  const page = useMemo(() => (world && cardId !== undefined ? cardPage(world, cardId) : undefined), [world, cardId])
  const ownsWorld = useOwnWorld(page ? world : undefined)
  return { world, page, ownsWorld, isLoading, isError: isError && !base, retry, relations }
}
