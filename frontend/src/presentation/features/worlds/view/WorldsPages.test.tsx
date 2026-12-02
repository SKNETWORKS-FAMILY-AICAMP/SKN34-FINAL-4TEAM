// @vitest-environment jsdom
import '../../../../test/fixtureApp' // appContainer보다 먼저: 공개 세계관은 서버 대신 메모리 데모 저장소를 쓴다
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import type { ReactNode } from 'react'
import { Provider } from 'react-redux'
import { MemoryRouter, Route, Routes, useLocation, useNavigate, useNavigationType } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'

import { appContainer } from '../../../../app/appContainer'
import { createAppStore } from '../../../../app/store'
import { DEMO_WORLDS } from '../../../../data/mock/demoPublicWorlds'
import type { PublicWorld, PublicWorldPage, PublicWorldSummary } from '../../../../domain/entities/publicWorld'
import { sessionActions } from '../../../shared/session/sessionSlice'
import { CARD_COLORS } from '../../../shared/worldBoard'
import { buildWorldAtlas, rankByLineage, type AtlasNode, type WorldAtlas } from '../worldAtlas'
import { bookPath, cardPath, type DetailGraph, type DetailNode } from '../worldDetail'
import { WorldCardPage } from './WorldCardPage'
import { WorldDetailPage, WorldsPage } from './WorldsPages'

// 실제 그래프(react-force-graph)는 렌더하지 않고 화면이 캔버스에 넘기는 값만 붙잡는다.
const canvas = vi.hoisted(() => ({ props: null as null | { atlas: WorldAtlas; lit?: ReadonlySet<string>; onOpen: (node: AtlasNode) => void } }))
vi.mock('./WorldAtlasCanvas', () => ({
  default: (props: NonNullable<typeof canvas.props>) => {
    canvas.props = props
    return <div>지도 캔버스</div>
  },
}))

// 상세의 설정 그래프·인물관계도 캔버스도 마찬가지다.
const graph = vi.hoisted(() => ({ props: null as null | { data: DetailGraph; mode: string; summary: string; highlightId?: string; onOpen: (node: DetailNode) => void } }))
vi.mock('./WorldGraphCanvas', () => ({
  default: (props: NonNullable<typeof graph.props>) => {
    graph.props = props
    return <div>그래프 캔버스</div>
  },
}))

afterEach(() => { cleanup(); vi.restoreAllMocks(); canvas.props = null; graph.props = null })

const Pages = () => (
  <Routes>
    <Route path="/worlds" element={<WorldsPage />} />
    <Route path="/worlds/:id" element={<WorldDetailPage />} />
    <Route path="/worlds/:id/cards/:cardId" element={<WorldCardPage />} />
  </Routes>
)
const mount = (path: string, extra?: ReactNode, store = createAppStore()) => render(
  <Provider store={store}>
    <MemoryRouter initialEntries={[path]}><Pages />{extra}</MemoryRouter>
  </Provider>,
)
/** 화면이 세계관을 다 읽을 때까지(불러오는 중 안내가 사라질 때까지) 기다린다. 메모리 데모 저장소가 답한다. */
const LOADING = /^(공개 )?세계관( 목록)?을 불러오고 있어요\.$/
const renderAt = async (path: string) => {
  mount(path)
  await waitFor(() => expect(screen.queryByText(LOADING)).toBeNull())
  if (path !== '/worlds') return
  // 첫 쪽 뒤에 다음 쪽이 이어 붙으므로, 모아 보기 링크 수가 한 번 더 같아질 때까지 기다린다.
  let last = -1
  await waitFor(() => {
    if (screen.queryByText(/아직 공개된 세계관이 없어요/)) return
    const n = document.querySelectorAll('#main .grid6 a').length
    const same = n === last
    last = n
    expect(same).toBe(true)
  })
}
/** `listPages` 대역: 받은 목록을 한 쪽으로 넘긴다. */
const feed = (page: PublicWorldPage) => async (_query: { genre?: string } | undefined, onPage: (page: PublicWorldPage) => void) => {
  onPage(page)
  return page
}
const demo = (id: string) => DEMO_WORLDS.find((w) => w.id === id)!
const name = (id: string) => demo(id).name
// 메모리 데모의 세계관 요약 26개(파생·조합과 카드 점이 모두 있고 UseCase가 공개 장르 목록으로 장르 이름을 붙인다)
const DEMO = (await appContainer.resolve('publicWorldUseCase').list()).items
/** 개요 탭의 계보 줄들(출처 한 줄, 파생·조합된 세계관 한 줄) */
const lines = () => Array.from(document.querySelectorAll('.worlds-lineage p'), (p) => p.textContent)

it('/worlds는 칩 줄 아래에 홈 상단과 같은 2단(왼쪽 세계관 지도 · 오른쪽 실시간 인기)을 두고, 같은 세계관을 되풀이하는 선반 없이 모아 보기가 전체를 보인다', async () => {
  await renderAt('/worlds')
  await screen.findByText('지도 캔버스')
  const { worlds, cards, derived, combined } = buildWorldAtlas(DEMO).stats
  const main = within(screen.getByRole('main'))
  expect(main.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual(['STORYFORK 세계관 지도', '실시간 인기', '세계관 모아 보기']) // 서버에 인기 지표가 없어 '인기 세계관' 선반이 없고, 순위·모아 보기와 같은 세계관을 되풀이하는 '새로 공개된 세계관' 선반도 없다
  const map = main.getByRole('region', { name: 'STORYFORK 세계관 지도' })
  const rank = main.getByRole('complementary', { name: '실시간 인기 세계관' })
  expect(map.parentElement).toBe(rank.parentElement)
  expect(map.parentElement?.className).toBe('herow')
  // 통계 줄과 범례는 지도 카드 안에 있다
  expect(within(map).getByText(`공개 세계관 ${worlds}개 · 설정 카드 ${cards}개 · 파생 ${derived} · 조합 ${combined}`)).toBeTruthy()
  const legend = within(within(map).getByRole('group', { name: '지도 범례' }))
  const items = (name: string) => legend.getByRole('list', { name }).textContent
  expect([items('장르 색'), items('설정 카드 유형 색'), items('연결 선')]).toEqual([buildWorldAtlas(DEMO).nodes.filter((n) => n.kind === 'genre').map((n) => n.name).join(''), Object.keys(CARD_COLORS).join(''), '파생조합'])
  const links = (heading: string) => within(screen.getByRole('heading', { name: heading }).closest('section')!).getAllByRole('link')
  expect(links('세계관 모아 보기')).toHaveLength(DEMO_WORLDS.length)
})

it('실시간 인기 패널은 홈 TOP10과 같은 구조로 파생·조합 순 TOP10을 순위·이름·작가·상세 링크로 보인다', async () => {
  await renderAt('/worlds')
  const rank = within(screen.getByRole('complementary', { name: '실시간 인기 세계관' }))
  const expected = rankByLineage(DEMO)
  expect(rank.getAllByRole('listitem').map((li) => li.textContent)).toEqual(expected.map((w, i) => `${i + 1}${w.name}${w.authorNickname}`))
  expect(within(rank.getByRole('list')).getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual(expected.map((w) => `/worlds/${w.id}`))
  expect(Array.from(screen.getByRole('complementary', { name: '실시간 인기 세계관' }).querySelectorAll('.n'), (n) => n.className)).toEqual([
    'n md md1', 'n md md2', 'n md md3', ...Array<string>(7).fill('n'),
  ])
  expect(rank.getByText('파생·조합 순').className).toBe('live')
})

// jsdom에는 scrollIntoView가 없다
const scrollIntoView = vi.fn()
Element.prototype.scrollIntoView = scrollIntoView

it('더보기는 눌러도 달라 보이지 않는 버튼이 아니라 공개 세계관 전체 목록(/search?type=world)으로 가는 링크다', async () => {
  await renderAt('/worlds')
  const more = within(screen.getByRole('complementary', { name: '실시간 인기 세계관' })).getByRole('link', { name: '더보기 ›' })
  expect(more.getAttribute('href')).toBe('/search?type=world')
})

it('장르 칩을 고르면 그 장르로 밝힐 노드를 지도에 넘기고 추천 칩으로 돌아가면 넘기지 않는다', async () => {
  await renderAt('/worlds')
  await screen.findByText('지도 캔버스')
  expect(canvas.props?.lit).toBeUndefined()
  fireEvent.click(await screen.findByRole('button', { name: '🛰 SF' }))
  const { atlas, lit } = canvas.props!
  const idOf = (genre: string) => atlas.nodes.find((n) => n.kind === 'genre' && n.genre === genre)!.id
  expect([lit?.has(idOf('SF')), lit?.has(idOf('무협'))]).toEqual([true, false])
  fireEvent.click(screen.getByRole('button', { name: '추천' }))
  expect(canvas.props?.lit).toBeUndefined()
})

it('지도의 장르 노드를 누르면 그 장르 칩이 골라지고 세계관 노드를 누르면 그 세계관 상세로 간다', async () => {
  await renderAt('/worlds')
  await screen.findByText('지도 캔버스')
  const { atlas, onOpen } = canvas.props!
  act(() => onOpen(atlas.nodes.find((n) => n.kind === 'genre' && n.genre === '무협')!))
  expect(screen.getByRole('button', { name: '무협' }).getAttribute('aria-pressed')).toBe('true')
  act(() => onOpen(atlas.nodes.find((n) => n.kind === 'world' && n.worldId === 'moonhalo-isles')!))
  expect((await screen.findByRole('heading', { level: 1, name: name('moonhalo-isles') })).textContent).toBe(name('moonhalo-isles'))
})

it('지도의 카드 노드를 누르면 그 카드의 페이지로 간다', async () => {
  await renderAt('/worlds')
  await screen.findByText('지도 캔버스')
  const { atlas, onOpen } = canvas.props!
  act(() => onOpen(atlas.nodes.find((n) => n.kind === 'card' && n.worldId === 'moonhalo-isles' && n.name === '새벽항')!))
  expect((await screen.findByRole('heading', { level: 1, name: '새벽항' })).textContent).toBe('새벽항')
  expect(screen.getByRole('link', { name: '← 세계관으로 돌아가기' }).getAttribute('href')).toBe('/worlds/moonhalo-isles?tab=book')
})

it('없는 세계관 주소는 찾을 수 없다고 알린다', async () => {
  await renderAt('/worlds/없는-세계관')
  expect(screen.getByRole('heading', { level: 1, name: '찾을 수 없는 세계관' })).toBeTruthy()
})

// ── 상세 탭(설정 그래프 · 인물관계도 · 설정집) ──
const tabs = () => screen.getAllByRole('tab')
const selectedTab = () => tabs().filter((t) => t.getAttribute('aria-selected') === 'true').map((t) => t.textContent)
/** 주소 검색어(?tab)와 이동 방식(POP·PUSH·REPLACE)을 화면 밖에서 읽는다. */
const Where = () => <p data-testid="where" data-nav={useNavigationType()}>{useLocation().search}</p>
const trackedAt = async (path: string) => {
  mount(path, <Where />)
  await waitFor(() => expect(screen.queryByText(LOADING)).toBeNull())
}

it('상세는 개요·설정집·인물관계도·설정 그래프를 tablist로 두고 기본은 개요이며 예전 관계도 비공개 문구는 없다', async () => {
  await renderAt('/worlds/moonhalo-isles')
  const tablist = screen.getByRole('tablist', { name: '세계관 상세 탭' })
  expect(within(tablist).getAllByRole('tab').map((t) => t.textContent)).toEqual(['개요', '설정집', '인물관계도', '설정 그래프'])
  expect(selectedTab()).toEqual(['개요'])
  // 선택한 탭만 Tab 순서에 들어가고 패널은 선택한 탭이 이름을 붙인다
  expect(tabs().map((t) => t.tabIndex)).toEqual([0, -1, -1, -1])
  const panel = screen.getByRole('tabpanel')
  expect(panel.getAttribute('aria-labelledby')).toBe(tabs()[0].id)
  expect(tabs().every((t) => t.getAttribute('aria-controls') === panel.id)).toBe(true)
  await screen.findByRole('table', { name: '달무리 군도' })
  expect(document.body.textContent).not.toContain('관계도는 공개하지 않아요')
  screen.getByText('데모 · 공개 세계관과 세계관 지도는 서버 연결 전이에요')
})

it('?tab 값으로 탭을 열고 모르는 값은 개요로 연다', async () => {
  for (const [query, expected] of [['people', '인물관계도'], ['book', '설정집'], ['overview', '개요'], ['graph', '설정 그래프'], ['nope', '개요']]) {
    await renderAt(`/worlds/moonhalo-isles?tab=${query}`)
    expect(selectedTab(), query).toEqual([expected])
    cleanup()
  }
})

it('탭을 누르면 ?tab에 남고 기록을 쌓지 않는다(뒤로 가기로 탭을 되짚지 않는다)', async () => {
  await trackedAt('/worlds/moonhalo-isles')
  const where = () => screen.getByTestId('where')
  expect([where().textContent, where().dataset.nav]).toEqual(['', 'POP'])
  fireEvent.click(screen.getByRole('tab', { name: '인물관계도' }))
  await waitFor(() => expect(selectedTab()).toEqual(['인물관계도']))
  expect([where().textContent, where().dataset.nav]).toEqual(['?tab=people', 'REPLACE'])
})

it('좌우 화살표·Home·End로 탭을 옮기고 끝에서는 돌아서 이어지며 옮긴 탭이 포커스를 받는다', async () => {
  await renderAt('/worlds/moonhalo-isles')
  const press = async (key: string, expected: string) => {
    fireEvent.keyDown(document.activeElement!, { key })
    await waitFor(() => expect(selectedTab(), key).toEqual([expected]))
    expect(document.activeElement?.textContent, key).toBe(expected)
  }
  tabs()[0].focus()
  await press('ArrowRight', '설정집')
  await press('ArrowRight', '인물관계도')
  await press('ArrowRight', '설정 그래프')
  await press('ArrowRight', '개요')
  await press('ArrowLeft', '설정 그래프')
  await press('Home', '개요')
  await press('End', '설정 그래프')
})

it('설정 그래프는 카드·연결 수와 범례를 보이고 카드 노드와 세계관 중심 노드를 그래프에 넘긴다', async () => {
  await renderAt('/worlds/moonhalo-isles?tab=graph')
  await screen.findByText('그래프 캔버스')
  const { data, summary } = graph.props!
  expect(data.nodes.map((n) => n.name)).toEqual([...demo('moonhalo-isles')!.cards.map((c) => c.title), '달무리 군도'])
  expect(summary).toBe('달무리 군도의 설정 카드 7개가 8개의 연결로 이어진 그래프')
  const region = within(screen.getByRole('region', { name: '설정 그래프' }))
  region.getByText('설정 카드 7개 · 연결 8개')
  expect(region.getByRole('list', { name: '그래프 노드 색' }).textContent).toBe('세계관인물장소규칙사건기타')
})

it('인물관계도 탭은 데모 표시와 함께 인물만 노드로, 인물끼리의 관계를 라벨 있는 선으로 그래프에 넘긴다', async () => {
  await renderAt('/worlds/moonhalo-isles?tab=people')
  await screen.findByText('그래프 캔버스')
  screen.getByText('데모 · 공개 범위 확정 전')
  const { data, mode, summary } = graph.props!
  expect(mode).toBe('people')
  expect(data.nodes.map((n) => n.name)).toEqual(['조석신 하엘', '늙은 항해사 오르', '견습 항해사 미라'])
  expect(data.links.map((l) => l.label).toSorted()).toEqual(['숭배', '스승-제자', '의심'])
  expect(summary).toBe('달무리 군도의 인물 3명이 3개의 관계로 이어진 관계도')
  within(screen.getByRole('region', { name: '인물관계도' })).getByText('인물 3명 · 관계 3개')
})

it('인물이 2명 미만인 세계관은 인물관계도 대신 빈 상태 문구를 보이고 그래프를 만들지 않는다', async () => {
  for (const [id, count] of [['orbit-graveyard', 0], ['green-ring', 1]] as const) {
    await renderAt(`/worlds/${id}?tab=people`)
    screen.getByText('데모 · 공개 범위 확정 전')
    screen.getByText(`인물이 2명 이상 공개돼야 인물관계도를 보여 줄 수 있어요. 이 세계관에는 지금 공개된 인물이 ${count}명이에요.`)
    expect(screen.queryByRole('region', { name: '인물관계도' }), id).toBeNull()
    expect(graph.props, id).toBeNull()
    cleanup()
  }
})

it('그래프 노드를 누르면 그 카드의 페이지로 가고 세계관 중심 노드는 개요 탭으로 간다', async () => {
  await renderAt('/worlds/moonhalo-isles?tab=graph')
  await screen.findByText('그래프 캔버스')
  const node = (name: string) => graph.props!.data.nodes.find((n) => n.name === name)!
  act(() => graph.props!.onOpen(node('달무리 군도')))
  await waitFor(() => expect(selectedTab()).toEqual(['개요']))
  fireEvent.click(screen.getByRole('tab', { name: '설정 그래프' }))
  await screen.findByText('그래프 캔버스')
  act(() => graph.props!.onOpen(node('새벽항')))
  expect((await screen.findByRole('heading', { level: 1, name: '새벽항' })).textContent).toBe('새벽항')
})

it('인물관계도의 인물 노드를 눌러도 그 인물의 카드 페이지로 간다', async () => {
  await renderAt('/worlds/moonhalo-isles?tab=people')
  await screen.findByText('그래프 캔버스')
  act(() => graph.props!.onOpen(graph.props!.data.nodes.find((n) => n.name === '견습 항해사 미라')!))
  expect((await screen.findByRole('heading', { level: 1, name: '견습 항해사 미라' })).textContent).toBe('견습 항해사 미라')
})

it('상세 위쪽은 제목·한 줄 소개·작가만 두고 표지와 설명은 개요 탭이 맡는다(설정 그래프·설정집 탭에는 없다)', async () => {
  const world = demo('moonhalo-isles')!
  for (const path of ['/worlds/moonhalo-isles?tab=graph', '/worlds/moonhalo-isles?tab=book']) {
    await renderAt(path)
    const head = document.querySelector<HTMLElement>('.worlds-head')!
    expect(head.textContent, path).toBe(`${world.name}${world.hook}작가 ${world.author} · 읽기 전용`)
    expect(head.querySelector('.cov'), path).toBeNull()
    expect(screen.getByRole('tabpanel').querySelector('.cov'), path).toBeNull() // 하단 작품·연결된 세계관 선반의 표지는 탭 영역 밖이다
    expect(screen.queryByText(world.description), path).toBeNull()
    cleanup()
  }
  await renderAt('/worlds/moonhalo-isles?tab=overview')
  expect(document.querySelector('.worlds-head .cov')).toBeNull()
  expect(screen.getByRole('tabpanel').querySelector('.nw-info .cov')).not.toBeNull()
  within(screen.getByRole('tabpanel')).getByText(world.description)
})

// ── 개요 탭: 정보 상자(표지·장르·작가·설정 카드·출처)와 세계관 설명·계보 줄 ──
it('개요 탭은 정보 상자 하나와 세계관 설명, 이 세계관에서 파생·조합된 세계관 줄을 보이고 게시판은 없다', async () => {
  await renderAt('/worlds/moonhalo-isles?tab=overview')
  expect(selectedTab()).toEqual(['개요'])
  const tables = within(screen.getByRole('tabpanel')).getAllByRole('table')
  expect(tables.map((t) => t.querySelector('caption')?.textContent)).toEqual(['달무리 군도']) // 설정 카드 게시판은 설정집 탭에만 있다
  const info = within(tables[0])
  expect(info.getAllByRole('rowheader').map((e) => e.textContent)).toEqual(['장르', '작가', '설정 카드', '관계 수', '파생·조합된 세계관'])
  expect(info.getAllByRole('cell').slice(1).map((e) => e.textContent)).toEqual(['판타지', '달무리', '7개', '8개', '2개'])
  expect(lines()).toEqual([`이 세계관에서 파생·조합된 세계관 2개 · ${name('tide-compass')}, ${name('star-tide-station')}`])
  expect(within(document.querySelector('.worlds-lineage') as HTMLElement).getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual(['/worlds/tide-compass', '/worlds/star-tide-station'])
})

it('개요는 유형별 설정집 링크·관계 많은 주요 카드 링크·관계 수와 둘러보기 링크를 보인다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({
    cards: [
      { ...card('a', '하린', 'character'), text: '# **별의** [경계](card:b)' },
      card('b', '도윤', 'character'), card('c', '온실', 'location'),
    ],
    relationships: [
      { id: 'r1', sourceCardId: 'a', targetCardId: 'b', label: '동료' },
      { id: 'r2', sourceCardId: 'a', targetCardId: 'c', label: '관리' },
    ],
  }))
  await renderAt('/worlds/sw?tab=overview')
  const panel = within(screen.getByRole('tabpanel'))
  const kinds = within(panel.getByRole('region', { name: '구성 요약' }))
  expect(kinds.getAllByRole('link').map((a) => [a.textContent, a.getAttribute('href')])).toEqual([
    ['인물 2', bookPath('sw', '인물')], ['장소 1', bookPath('sw', '장소')],
  ])
  const featured = within(panel.getByRole('region', { name: '주요 인물·설정' }))
  expect(featured.getAllByRole('link').map((a) => [a.textContent, a.getAttribute('href')])).toEqual([
    ['하린', cardPath('sw', 'a')], ['도윤', cardPath('sw', 'b')], ['온실', cardPath('sw', 'c')],
  ])
  featured.getByText('별의 경계')
  const info = within(panel.getByRole('table', { name: '서버 세계' }))
  expect(within(info.getByRole('rowheader', { name: '관계 수' }).closest('tr')!).getByRole('cell').textContent).toBe('2개')
  const tour = within(panel.getByRole('navigation', { name: '둘러보기' }))
  expect(tour.getAllByRole('link').map((a) => [a.textContent, a.getAttribute('href')])).toEqual([
    ['설정집', bookPath('sw')], ['인물관계도', '/worlds/sw?tab=people'], ['설정 그래프', '/worlds/sw?tab=graph'],
  ])
})

it('관계를 못 불러온 개요는 관계 수를 0으로 쓰지 않고 주요 설정의 관계 수도 숨긴다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({
    cards: [card('c-1', '온실', 'location'), card('c-2', '하린', 'character'), card('c-3', '도윤', 'character')],
    relationships: [{ id: 'r1', sourceCardId: 'c-1', targetCardId: 'c-2', label: '관리' }, { id: 'r2', sourceCardId: 'c-1', targetCardId: 'c-3', label: '관리' }],
    relationshipStatus: 'unavailable',
  }))
  await renderAt('/worlds/sw?tab=overview')
  const panel = within(screen.getByRole('tabpanel'))
  const info = within(panel.getByRole('table', { name: '서버 세계' }))
  expect(within(info.getByRole('rowheader', { name: '관계 수' }).closest('tr')!).getByRole('cell').textContent).toBe('불러오지 못함')
  const featured = within(panel.getByRole('region', { name: '주요 인물·설정' }))
  featured.getByText('관계를 불러오지 못해 주요 설정은 설정집 순서로 보여요.')
  expect(featured.queryByText('관계 0개')).toBeNull()
  expect(featured.getAllByRole('link').map((link) => link.textContent)).toEqual(['하린', '도윤', '온실'])
})

it('개요의 정보 상자와 계보 줄은 출처에 따라 파생 원본·조합 원본 링크를 보인다', async () => {
  await renderAt('/worlds/tide-compass?tab=overview')
  const origin = within(screen.getByRole('table', { name: '조수의 나침반' }))
  expect(origin.getAllByRole('rowheader').map((e) => e.textContent)).toContain('파생 원본')
  expect(origin.getByRole('link', { name: name('moonhalo-isles') }).getAttribute('href')).toBe('/worlds/moonhalo-isles')
  expect(lines()).toEqual([`${name('moonhalo-isles')}에서 파생`, `이 세계관에서 파생·조합된 세계관 1개 · ${name('drowned-lighthouse')}`])
  cleanup()
  await renderAt('/worlds/regret-bazaar?tab=overview')
  const sources = ['dawn-store', 'night-market', 'midnight-theatre']
  const row = within(within(screen.getByRole('table', { name: '후회 장터' })).getByRole('rowheader', { name: '조합 원본' }).closest('tr')!)
  expect(row.getByRole('cell').textContent).toBe(sources.map(name).join(' + '))
  expect(row.getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual(sources.map((id) => `/worlds/${id}`))
  expect(lines()).toEqual([`${sources.map(name).join(' + ')} 조합`])
})

// ── 설정집 탭: 게시판(왼쪽 분류 메뉴 + 오른쪽 표) ──
const panel = () => within(screen.getByRole('tabpanel'))
const board = () => within(panel().getByRole('table', { name: '설정 카드 목록' }))
const boardRows = () => board().getAllByRole('row').slice(1) // 머리 행 제외
const rowTitles = () => boardRows().map((r) => within(r).getByRole('link').textContent)
const menu = () => within(panel().getByRole('navigation', { name: '설정 분류' }))

it('설정집은 한 줄 요약 아래 왼쪽 분류 메뉴와 오른쪽 게시판 표만 두고 표 아래에 세계관 개요 카드를 두지 않는다', async () => {
  await renderAt('/worlds/moonhalo-isles?tab=book')
  panel().getByText('판타지 · 작가 달무리 · 설정 카드 7개 · 파생·조합된 세계관 2개')
  // 분류 메뉴: 전체와 카드가 있는 유형, 선택은 aria-current
  expect(menu().getAllByRole('link').map((a) => [a.textContent, a.getAttribute('aria-current')])).toEqual([
    ['전체 7', 'page'], ['인물 3', null], ['장소 1', null], ['규칙 1', null], ['사건 1', null], ['기타 1', null],
  ])
  expect(menu().getByRole('link', { name: '인물 3' }).getAttribute('href')).toBe(bookPath('moonhalo-isles', '인물'))
  // 게시판 표: 시맨틱 머리 열과 카드마다 한 줄
  const heads = board().getAllByRole('columnheader')
  expect([heads.map((h) => h.textContent), heads.every((h) => h.getAttribute('scope') === 'col')]).toEqual([['번호', '분류', '제목', '요약', '연결'], true])
  expect(rowTitles()).toEqual(['조석신 하엘', '늙은 항해사 오르', '견습 항해사 미라', '새벽항', '금기 · 해도를 베끼지 않는다', '일곱 번째 섬의 실종', '우주관 · 물때의 달'])
  // 탭 영역의 표는 게시판 하나뿐이다(개요 카드·정보 상자·옛 분류 상자·번호 목차·문단 문서는 없다)
  expect(panel().getAllByRole('table')).toHaveLength(1)
  expect(panel().queryByRole('heading', { name: '개요' })).toBeNull()
  expect(document.querySelector('.nw, .nw-info')).toBeNull()
  expect(screen.queryByRole('navigation', { name: '목차' })).toBeNull()
  expect(document.querySelector('.nw-cat')).toBeNull()
})

it('게시판 줄은 번호·분류·제목(관계·연결 수)·요약·연결 수를 보이고 제목 링크 하나가 카드 페이지로 가는 주 링크다', async () => {
  await renderAt('/worlds/moonhalo-isles?tab=book')
  const row = (title: string) => screen.getByRole('link', { name: title }).closest('tr')!
  const sailor = row('늙은 항해사 오르')
  expect(Array.from(sailor.cells, (c) => c.textContent)).toEqual([
    '2', '인물', '늙은 항해사 오르[3]관계 3개', '기억에 항로를 적는 마지막 항해사. 일곱 번째 섬의 항로를 혼자 기억한다고 한다.', '3',
  ])
  expect(within(sailor).getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual([cardPath('moonhalo-isles', 2)])
  // 인물이 아닌 줄의 제목 옆 수는 연결 수다
  expect(Array.from(row('새벽항').cells, (c) => c.textContent).filter((_, i) => i !== 3)).toEqual(['4', '장소', '새벽항[2]연결 2개', '2'])
  fireEvent.click(within(sailor).getByRole('link'))
  expect((await screen.findByRole('heading', { level: 1, name: '늙은 항해사 오르' })).textContent).toBe('늙은 항해사 오르')
})

it('이어진 카드가 없는 줄은 제목 옆 수를 달지 않고 연결 0이다', async () => {
  await renderAt('/worlds/orbit-graveyard?tab=book')
  expect(boardRows().map((r) => Array.from((r as HTMLTableRowElement).cells, (c) => c.textContent).filter((_, i) => i !== 3))).toEqual([
    ['1', '장소', '무덤 궤도', '0'], ['2', '규칙', '관제 협정 · 잔해는 건드리지 않는다', '0'], ['3', '사건', '31번 정거장의 점등', '0'],
  ])
})

it('분류 메뉴를 누르면 그 유형만 보이고 ?type에 남으며(기록을 쌓지 않음) 전체로 돌아가면 ?type이 사라진다', async () => {
  await trackedAt('/worlds/moonhalo-isles?tab=book')
  const where = () => new URLSearchParams(screen.getByTestId('where').textContent ?? '')
  fireEvent.click(menu().getByRole('link', { name: '인물 3' }))
  await waitFor(() => expect(where().get('type')).toBe('인물'))
  expect([where().get('tab'), screen.getByTestId('where').dataset.nav]).toEqual(['book', 'REPLACE'])
  expect(menu().getAllByRole('link').map((a) => a.getAttribute('aria-current'))).toEqual([null, 'page', null, null, null, null])
  expect(rowTitles()).toEqual(['조석신 하엘', '늙은 항해사 오르', '견습 항해사 미라'])
  expect(boardRows().map((r) => within(r).getAllByRole('cell')[0].textContent)).toEqual(['1', '2', '3'])
  panel().getByText('설정 3개')
  fireEvent.click(menu().getByRole('link', { name: '전체 7' }))
  await waitFor(() => expect(where().get('type')).toBeNull())
  expect(rowTitles()).toHaveLength(7)
})

it('?type으로 열면 그 분류가 골라져 있고 그 세계관에 카드가 없는 유형은 전체로 연다', async () => {
  await renderAt('/worlds/moonhalo-isles?tab=book&type=장소')
  expect(rowTitles()).toEqual(['새벽항'])
  expect(menu().getByRole('link', { name: '장소 1' }).getAttribute('aria-current')).toBe('page')
  cleanup()
  await renderAt('/worlds/moonhalo-isles?tab=book&type=조직')
  expect(menu().getByRole('link', { name: '전체 7' }).getAttribute('aria-current')).toBe('page')
  expect(rowTitles()).toHaveLength(7)
})

it('검색어(제목·본문)와 정렬로 게시판을 바꾸면 결과 수와 순번이 따라오고 맞는 카드가 없으면 안내를 보인다', async () => {
  await renderAt('/worlds/moonhalo-isles?tab=book')
  const search = panel().getByRole('searchbox', { name: '설정 카드 제목·본문 검색' })
  panel().getByText('설정 7개')
  fireEvent.change(search, { target: { value: '항해사' } }) // 제목(오르·미라)과 본문(금기)에 든다
  expect(rowTitles()).toEqual(['늙은 항해사 오르', '견습 항해사 미라', '금기 · 해도를 베끼지 않는다'])
  panel().getByText('설정 3개')
  const sort = panel().getByRole('combobox', { name: '정렬' }) as HTMLSelectElement
  expect(sort.value).toBe('book')
  fireEvent.change(sort, { target: { value: 'name' } })
  expect(sort.value).toBe('name')
  expect(rowTitles()).toEqual(['견습 항해사 미라', '금기 · 해도를 베끼지 않는다', '늙은 항해사 오르'])
  expect(boardRows().map((r) => within(r).getAllByRole('cell')[0].textContent)).toEqual(['1', '2', '3'])
  fireEvent.change(search, { target: { value: '' } })
  fireEvent.change(sort, { target: { value: 'links' } })
  expect(rowTitles()).toEqual(['조석신 하엘', '늙은 항해사 오르', '견습 항해사 미라', '새벽항', '일곱 번째 섬의 실종', '우주관 · 물때의 달', '금기 · 해도를 베끼지 않는다'])
  fireEvent.change(search, { target: { value: '없는 글자' } })
  expect(boardRows().map((r) => r.textContent)).toEqual(['조건에 맞는 설정이 없어요.'])
  panel().getByText('설정 0개')
})

// ── 상세 하단: 이 세계관을 쓴 작품 · 연결된 세계관(어느 탭이든 탭 영역 아래에 보인다) ──
const sectionOf = (title: string) => screen.getByRole('heading', { level: 2, name: title }).closest('section')!

it('상세 하단에는 어느 탭이든 이 세계관을 쓴 작품이 표지·제목·작가·화 수와 데모 작품 표시로 보이고 링크는 없다', async () => {
  for (const tab of ['graph', 'people', 'book']) {
    await renderAt(`/worlds/moonhalo-isles?tab=${tab}`)
    const heading = screen.getByRole('heading', { level: 2, name: '이 세계관을 쓴 작품' })
    expect(screen.getByRole('tabpanel').compareDocumentPosition(heading) & Node.DOCUMENT_POSITION_FOLLOWING, tab).toBeTruthy() // 탭 영역 아래
    const works = within(sectionOf('이 세계관을 쓴 작품'))
    expect(works.getAllByRole('heading', { level: 3 }).map((h) => h.textContent), tab).toEqual(['일곱 번째 섬을 찾아서', '기억으로 쓰는 항로'])
    expect(sectionOf('이 세계관을 쓴 작품').querySelectorAll('.cov'), tab).toHaveLength(2)
    expect(works.getAllByText('데모 작품'), tab).toHaveLength(2)
    works.getByText('파도결 · 42화')
    expect(works.queryAllByRole('link'), tab).toEqual([]) // 실제 작품이 아니라 가짜 이동을 만들지 않는다
    cleanup()
  }
})

it('이 세계관으로 쓴 작품이 없으면 빈 상태 안내를 보인다', async () => {
  await renderAt('/worlds/tide-compass')
  const works = within(sectionOf('이 세계관을 쓴 작품'))
  works.getByText('아직 이 세계관으로 쓴 작품이 없어요')
  expect(works.queryAllByRole('heading', { level: 3 })).toEqual([])
})

it('연결된 세계관은 원본과 파생·조합된 세계관을 라벨 칩과 함께 한 선반에 보이고 카드를 누르면 그 세계관 상세로 간다', async () => {
  await renderAt('/worlds/night-market') // 원본 없음, 파생 1(도깨비 다리)과 조합 2(야시의 연인·후회 장터)
  const cards = () => within(sectionOf('연결된 세계관')).getAllByRole('link')
  expect(cards().map((a) => [a.getAttribute('href'), a.querySelector('.lk')?.textContent, a.querySelector('h3')?.textContent])).toEqual([
    ['/worlds/goblin-bridge', '파생', name('goblin-bridge')], ['/worlds/lantern-lovers', '조합', name('lantern-lovers')], ['/worlds/regret-bazaar', '조합', name('regret-bazaar')],
  ])
  cleanup()
  await renderAt('/worlds/tide-compass') // 원본 1(달무리 군도)과 파생 1(가라앉은 등대)
  expect(cards().map((a) => [a.getAttribute('href'), a.querySelector('.lk')?.textContent])).toEqual([['/worlds/moonhalo-isles', '원본'], ['/worlds/drowned-lighthouse', '파생']])
  fireEvent.click(cards()[0])
  expect((await screen.findByRole('heading', { level: 1, name: name('moonhalo-isles') })).textContent).toBe(name('moonhalo-isles'))
})

// ── 실제 모드(서버 응답): 불러오는 중·실패·빈 상태와 서버에 없는 데모 기능 숨김 ──
// 메모리 데모 대신 서버가 줄 모양(데모 표시·계보·작품·카드 점 없음)을 UseCase 대역으로 돌려준다.
const useCase = () => appContainer.resolve('publicWorldUseCase')
const server = (id: string, extra: Partial<PublicWorldSummary> = {}): PublicWorldSummary => ({
  id, name: `${id} 세계`, description: '설명', genre: 'genre-01', genreName: '판타지', authorNickname: '서버 작가', cardCount: 3, relationshipCount: 1, publishedAt: '2026-11-01T00:00:00Z', ...extra,
})
const serverPage = (items: PublicWorldSummary[], total = items.length): PublicWorldPage => ({ items, page: 0, size: 24, total })
const card = (id: string, title: string, cardType: PublicWorld['cards'][number]['cardType']) => ({ id, title, text: `${title} 설명`, cardType, aliases: [], tags: [] })
const serverWorld = (extra: Partial<PublicWorld> = {}): PublicWorld => ({
  id: 'sw', name: '서버 세계', description: '서버 설명', genre: 'genre-14', genreName: 'SF', authorNickname: '서버 작가', publishedAt: '2026-11-01T00:00:00Z', revisionNo: 2,
  cards: [card('c-1', '하린', 'character'), card('c-2', '도윤', 'character'), card('c-3', '온실', 'location')],
  relationships: [{ id: 'r-1', sourceCardId: 'c-1', targetCardId: 'c-2', label: '적대' }, { id: 'r-2', sourceCardId: 'c-1', targetCardId: 'c-3', label: '거점' }],
  relationshipStatus: 'current', ...extra,
})
it('목록에서 관계 수를 확인할 수 없으면 0개로 표시하지 않는다', async () => {
  vi.spyOn(useCase(), 'listPages').mockImplementation(feed(serverPage([server('a', { relationshipCount: null })])))
  await renderAt('/worlds')
  const grid = within(screen.getByRole('heading', { name: '세계관 모아 보기' }).closest('section')!)
  expect(grid.getByText('관계 수 확인 불가')).toBeTruthy()
})
it('공개 카드 관계는 실제 단방향·대칭·부정·본문과 이전 응답의 방향 미상을 구별한다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ cards: [card('a', '가', 'character'), card('b', '나', 'character')], relationships: [
    { id: 'r1', sourceCardId: 'a', targetCardId: 'b', label: '동료', direction: 'directed', polarity: 'denied', body: '첫 줄\n둘째 줄' },
    { id: 'r2', sourceCardId: 'b', targetCardId: 'a', label: '동료', direction: 'symmetric' },
    { id: 'r3', sourceCardId: 'b', targetCardId: 'a', label: '동료' },
  ] }))
  await renderAt('/worlds/sw/cards/a')
  expect([...document.querySelectorAll('details.nw-sec h3')].map((h) => h.textContent)).toEqual(['1.1. 나 — 동료 부정된 관계', '1.2. 나 — 동료 대칭 관계', '1.3. 나 — 동료 방향 미상']) // 단방향은 소제목만, 부가 표시는 부정·대칭·미상
  expect(screen.getByText(/부정된 관계/)).toBeTruthy()
  expect(screen.getByText('첫 줄 둘째 줄')).toBeTruthy()
  expect(screen.getByText(/대칭 관계/)).toBeTruthy()
  expect(screen.getByText(/방향 미상/)).toBeTruthy()
})
it('인물관계도는 방향과 부정을 그래프에 전달한다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ cards: [card('a', '가', 'character'), card('b', '나', 'character')], relationships: [
    { id: 'r', sourceCardId: 'a', targetCardId: 'b', label: '동료', direction: 'directed', polarity: 'denied' },
  ] }))
  await renderAt('/worlds/sw?tab=people')
  await screen.findByText('그래프 캔버스')
  expect(graph.props!.data.links[0]).toMatchObject({ source: 'card:a', target: 'card:b', direction: 'directed', polarity: 'denied' })
})
it('대형 공개 설정집은 페이지 이동 없이 101개 설정과 모든 관계를 한 번에 그래프에 둔다', async () => {
  const cards = Array.from({ length: 101 }, (_, i) => ({ ...card(`c-${i}`, `설정 ${i}`, 'character'), text: `# 원문 ${i}\n출처: 기록` }))
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ cards, relationships: [{ id: 'r', sourceCardId: 'c-0', targetCardId: 'c-100', label: '인연' }] }))
  await renderAt('/worlds/sw?tab=graph')
  await screen.findByText('그래프 캔버스')
  expect(graph.props!.data.nodes.filter((node) => node.kind !== '세계관')).toHaveLength(101)
  expect(graph.props!.data.links.filter((link) => link.kind === 'link').map((link) => link.id)).toEqual(['r'])
  expect(screen.queryByRole('navigation', { name: '그래프 페이지 이동' })).toBeNull()
  expect(screen.queryByRole('navigation', { name: '설정 목록 페이지 이동' })).toBeNull()
})
it('대형 공개 설정집은 페이지를 이동하고 검색해 마지막 카드의 원문과 페이지 밖 관계를 연다', async () => {
  const cards = Array.from({ length: 101 }, (_, i) => ({ ...card(`c-${i}`, `설정 ${i}`, 'character'), text: `# 원문 ${i}\n출처: 기록` }))
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ cards, relationships: [{ id: 'r', sourceCardId: 'c-0', targetCardId: 'c-100', label: '인연' }] }))
  await renderAt('/worlds/sw?tab=book')
  expect(within(screen.getByRole('table', { name: '설정 카드 목록' })).getAllByRole('row')).toHaveLength(51)
  fireEvent.change(screen.getByRole('searchbox', { name: '설정 카드 제목·본문 검색' }), { target: { value: '설정 100' } })
  fireEvent.click(screen.getByRole('link', { name: '설정 100' }))
  expect(await screen.findByText('출처: 기록')).toBeTruthy()
  expect(within(screen.getByRole('heading', { name: /^\d+\. 관계$/ }).closest('details')!).getByRole('link', { name: '설정 0' })).toBeTruthy()
})
it('페이지를 가로지르던 관계도 그래프와 양쪽 카드 상세에서 모두 따라간다', async () => {
  const cards = Array.from({ length: 101 }, (_, i) => card(`c-${i}`, `설정 ${i}`, 'character'))
  const relationships = [
    { id: 'r1', sourceCardId: 'c-0', targetCardId: 'c-100', label: '스승' },
    { id: 'r2', sourceCardId: 'c-100', targetCardId: 'c-0', label: '제자' },
  ]
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ cards, relationships }))
  await renderAt('/worlds/sw?tab=people')
  await screen.findByText('그래프 캔버스')
  expect(graph.props!.data.nodes).toHaveLength(101)
  expect(graph.props!.data.links.map((link) => link.id)).toEqual(['r1', 'r2'])
  expect(screen.queryByText(/다른 페이지의 연결도 그래프로 볼 수 있어요/)).toBeNull()
  act(() => graph.props!.onOpen(graph.props!.data.nodes.find((node) => node.name === '설정 100')!))
  await screen.findByRole('heading', { level: 1, name: '설정 100' })
  const relationHeads = () => [...document.querySelectorAll('details.nw-sec h3')].map((h) => h.textContent)
  expect(relationHeads()).toEqual(['1.1. 설정 0 — 스승 방향 미상', '1.2. 설정 0 — 제자 방향 미상'])
  const relationSection = () => screen.getByRole('heading', { name: /^\d+\. 관계$/ }).closest('details')!
  fireEvent.click(within(relationSection()).getAllByRole('link', { name: '설정 0' })[0])
  await screen.findByRole('heading', { level: 1, name: '설정 0' })
  expect(relationHeads()).toEqual(['1.1. 설정 100 — 스승 방향 미상', '1.2. 설정 100 — 제자 방향 미상'])
  expect(within(relationSection()).getAllByRole('link', { name: '설정 100' }).map((a) => a.getAttribute('href'))).toEqual(['/worlds/sw/cards/c-100', '/worlds/sw/cards/c-100'])
})
it('다른 그래프 페이지의 두 카드 사이 여러 관계를 설정 찾기로 골라 그래프에서 모두 강조한다', async () => {
  const cards = Array.from({ length: 101 }, (_, i) => card(`c-${i}`, `설정 ${i}`, 'character'))
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ cards, relationships: [
    { id: 'r1', sourceCardId: 'c-0', targetCardId: 'c-100', label: '관계', direction: 'directed', category: 'structural' },
    { id: 'r2', sourceCardId: 'c-100', targetCardId: 'c-0', label: '관계', direction: 'directed', category: 'emotional' },
  ] }))
  await renderAt('/worlds/sw?tab=people')
  await screen.findByText('그래프 캔버스')
  expect(within(screen.getByRole('region', { name: '인물관계도' })).getByText('인물 101명 · 관계 2개')).toBeTruthy()
  const search = screen.getByRole('combobox', { name: '설정 찾기' })
  fireEvent.change(search, { target: { value: '설정' } })
  expect(within(screen.getByRole('listbox', { name: '설정 찾기 결과' })).getAllByRole('option')).toHaveLength(8)
  scrollIntoView.mockClear()
  fireEvent.keyDown(search, { key: 'ArrowUp' })
  expect(scrollIntoView).toHaveBeenCalledWith({ block: 'nearest' })
  fireEvent.keyDown(search, { key: 'Enter' })
  expect(graph.props!.highlightId).toBe('card:c-7')
  fireEvent.focus(search)
  expect(screen.getByRole('listbox', { name: '설정 찾기 결과' })).toBeTruthy()
  fireEvent.keyDown(search, { key: 'Escape' })
  expect(screen.queryByRole('listbox', { name: '설정 찾기 결과' })).toBeNull()
  expect([graph.props!.highlightId, (search as HTMLInputElement).value]).toEqual(['card:c-7', '설정 7'])
  fireEvent.keyDown(search, { key: 'Escape' })
  expect([graph.props!.highlightId, (search as HTMLInputElement).value]).toEqual([undefined, ''])
  fireEvent.change(search, { target: { value: '설정 0' } })
  expect(within(screen.getByRole('listbox', { name: '설정 찾기 결과' })).getAllByRole('option')).toHaveLength(1)
  fireEvent.blur(search, { relatedTarget: screen.getByRole('tab', { name: '설정 그래프' }) })
  expect(screen.queryByRole('listbox', { name: '설정 찾기 결과' })).toBeNull()
  fireEvent.focus(search)
  fireEvent.keyDown(search, { key: 'ArrowDown' })
  fireEvent.keyDown(search, { key: 'Enter' })
  expect(graph.props!.data.nodes).toHaveLength(101)
  expect(graph.props!.data.links.map((l) => [l.id, l.direction, l.category])).toEqual([['r1', 'directed', 'structural'], ['r2', 'directed', 'emotional']])
  expect(graph.props!.data.links.every((l) => l.curve !== 0)).toBe(true)
  expect(graph.props!.highlightId).toBe('card:c-0')
  const highlighted = within(screen.getByRole('region', { name: '인물관계도' }))
  expect(highlighted.getByRole('status').textContent).toBe('설정 0와 연결된 설정 1개를 강조했어요.')
  expect(within(highlighted.getByRole('list', { name: '설정 0와 연결된 설정' })).getByRole('link', { name: '설정 100' }).getAttribute('href')).toBe(cardPath('sw', 'c-100'))
  const clear = screen.getByRole('button', { name: '강조 해제' })
  clear.focus()
  fireEvent.click(clear)
  expect(document.activeElement).toBe(search)
  fireEvent.keyDown(search, { key: 'Escape' })
  expect(graph.props!.highlightId).toBeUndefined()
})
it('같은 카드 사이 관계가 많아도 모든 연결선을 한 번에 그린다', async () => {
  const cards = [card('a', '가', 'character'), card('b', '나', 'character')]
  const relationships = Array.from({ length: 22 }, (_, i) => ({ id: `r${i}`, sourceCardId: 'a', targetCardId: 'b', label: `관계 ${i}`, direction: 'directed' as const }))
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ cards, relationships }))
  await renderAt('/worlds/sw?tab=people')
  await screen.findByText('그래프 캔버스')
  expect(graph.props!.data.links).toHaveLength(22)
  const graphRegion = within(screen.getByRole('region', { name: '인물관계도' }))
  expect(graph.props!.data.links.every((link) => link.curve !== 0)).toBe(true)
  expect(graphRegion.queryByRole('navigation', { name: '연결선 페이지 이동' })).toBeNull()
  expect(graphRegion.getByText('인물 2명 · 관계 22개')).toBeTruthy()
})
it('관계가 없는 현재 설정 그래프는 설정집 링크가 있는 별도 상태를 보인다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ relationships: [] }))
  await renderAt('/worlds/sw?tab=graph')
  const graphRegion = within(screen.getByRole('region', { name: '설정 그래프' }))
  expect(graphRegion.getByRole('status').textContent).toContain('아직 연결된 관계가 없어요.')
  expect(graphRegion.getByRole('link', { name: '설정집 탭' }).getAttribute('href')).toBe(bookPath('sw'))
})
it('같은 라벨의 역순 관계도 방향이 없으면 관계마다 문단 하나씩 보이고 실제 방향이라고 단정하지 않는다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ cards: [card('a', '가', 'character'), card('b', '나', 'character')], relationships: [
    { id: 'r1', sourceCardId: 'a', targetCardId: 'b', label: '동료' }, { id: 'r2', sourceCardId: 'b', targetCardId: 'a', label: '동료' },
  ] }))
  await renderAt('/worlds/sw/cards/a')
  expect([...document.querySelectorAll('details.nw-sec h3')].map((h) => h.textContent)).toEqual(['1.1. 나 — 동료 방향 미상', '1.2. 나 — 동료 방향 미상'])
})
it('대칭 또는 미상 관계는 받는 쪽 카드에도 문단이고 저장된 끝점 순서만으로 이 설정을 가리키는 관계로 표시하지 않는다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ cards: [card('a', '가', 'location'), card('b', '나', 'location')], relationships: [
    { id: 'r1', sourceCardId: 'a', targetCardId: 'b', label: '연결', direction: 'symmetric' },
  ] }))
  await renderAt('/worlds/sw/cards/b')
  expect(screen.getByRole('heading', { name: '1. 관계' })).toBeTruthy()
  expect(screen.queryByRole('heading', { name: /가리키는 관계/ })).toBeNull()
})
const deferred = <T,>() => {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((done) => { resolve = done })
  return { promise, resolve }
}

const coverSrc = (root: ParentNode = document) => Array.from(root.querySelectorAll('.cov img'), (img) => img.getAttribute('src'))

it('hasCover인 서버 세계관은 목록 카드가 공개 cover 주소의 이미지를 쓰고 없는 세계관은 기본 표지를 쓴다', async () => {
  vi.spyOn(useCase(), 'listPages').mockImplementation(feed(serverPage([server('a', { hasCover: true }), server('b')])))
  await renderAt('/worlds')
  await screen.findByText('지도 캔버스')
  expect(new Set(coverSrc())).toEqual(new Set(['/api/v1/public/world-studios/a/cover', '/default-work-cover.svg']))
  const b = screen.getAllByRole('heading', { level: 3, name: 'b 세계' })[0].closest('a')!
  expect(b.querySelector('.cov svg')).toBeNull() // 표지가 없어도 테마·장르 그림을 표지 대신 쓰지 않는다
  expect(coverSrc(b)).toEqual(['/default-work-cover.svg'])
})

it('서버 세계관의 개요는 계보 없이 장르·작가·설정 카드만 보이고 표지는 공개 cover 이미지이거나 기본 표지다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ hasCover: true }))
  await renderAt('/worlds/sw?tab=overview')
  const info = within(screen.getByRole('table', { name: '서버 세계' }))
  expect(info.getAllByRole('rowheader').map((e) => e.textContent)).toEqual(['장르', '작가', '설정 카드', '관계 수'])
  expect(info.getAllByRole('cell').slice(1).map((e) => e.textContent)).toEqual(['SF', '서버 작가', '3개', '2개'])
  within(screen.getByRole('tabpanel')).getByText('서버 설명')
  expect(lines()).toEqual([])
  expect(coverSrc(screen.getByRole('tabpanel'))).toEqual(['/api/v1/public/world-studios/sw/cover'])
  cleanup()
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  await renderAt('/worlds/sw?tab=overview')
  expect(coverSrc(screen.getByRole('tabpanel'))).toEqual(['/default-work-cover.svg'])
  expect(document.querySelector('.nw-cover .cov svg')).toBeNull()
})

it('설명을 쓰지 않은 세계관의 개요는 빈 문단 대신 설명이 없다고 알린다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ description: '  ' }))
  await renderAt('/worlds/sw?tab=overview')
  within(screen.getByRole('tabpanel')).getByText('아직 세계관 설명이 없어요.')
})

it('목록을 읽는 동안 불러오는 중 안내만 보이고(칩은 늘 보인다) 끝나면 지도·순위·모아 보기를 보인다', async () => {
  const wait = deferred<PublicWorldPage>()
  vi.spyOn(useCase(), 'listPages').mockImplementation((_query, onPage) => wait.promise.then((page) => { onPage(page); return page }))
  mount('/worlds')
  screen.getByText('공개 세계관을 불러오고 있어요.')
  expect(screen.queryByText('지도 캔버스')).toBeNull()
  screen.getByRole('button', { name: '추천' })
  await act(async () => wait.resolve(serverPage([server('a'), server('b')])))
  await screen.findByText('지도 캔버스')
  expect(screen.queryByText(LOADING)).toBeNull()
})

it('첫 쪽이 오면 바로 그리고 다음 쪽은 이어 붙이며, 다음 쪽이 실패하면 보인 목록을 지우지 않고 알린다', async () => {
  const list = vi.spyOn(useCase(), 'listPages').mockImplementation(async (_query, onPage) => {
    onPage(serverPage([server('a')], 3))
    throw new Error('offline')
  })
  mount('/worlds')
  await screen.findByText('지도 캔버스')
  screen.getByText('최근 공개 1개 · 전체 3개')
  const alert = await screen.findByRole('alert')
  expect(alert.textContent).toContain('공개 세계관을 불러오지 못했어요.')
  expect(screen.getAllByRole('link', { name: /a 세계/ }).length).toBeGreaterThan(0)
  list.mockImplementation(async (_query, onPage) => {
    onPage(serverPage([server('a')], 3))
    const page = serverPage([server('a'), server('b'), server('c')], 3)
    onPage(page)
    return page
  })
  fireEvent.click(within(alert).getByRole('button', { name: '다시 시도' }))
  await waitFor(() => expect(screen.getAllByRole('link', { name: /c 세계/ }).length).toBeGreaterThan(1))
  expect(screen.queryByRole('alert')).toBeNull()
  within(screen.getByRole('heading', { name: '세계관 모아 보기' }).closest('section')!).getByText('3개')
})

it('목록 조회가 실패하면 빈 목록으로 숨기지 않고 실패 안내와 다시 시도를 보이며 누르면 다시 읽는다', async () => {
  const list = vi.spyOn(useCase(), 'listPages').mockRejectedValue(new Error('offline'))
  mount('/worlds')
  expect((await screen.findByRole('alert')).textContent).toContain('공개 세계관을 불러오지 못했어요.')
  expect(screen.queryByText('지도 캔버스')).toBeNull()
  expect(screen.queryByText(/아직 공개된 세계관이 없어요/)).toBeNull()
  list.mockImplementation(feed(serverPage([server('a')])))
  fireEvent.click(screen.getByRole('button', { name: '다시 시도' }))
  await screen.findByText('지도 캔버스')
  expect(screen.queryByRole('alert')).toBeNull()
})

it('공개된 세계관이 하나도 없으면 서재에서 공개하라는 안내와 /lib?tab=worlds 링크를 보인다', async () => {
  vi.spyOn(useCase(), 'listPages').mockImplementation(feed(serverPage([])))
  await renderAt('/worlds')
  screen.getByText('아직 공개된 세계관이 없어요 · 내 서재에서 세계관을 공개해 보세요')
  expect(screen.getByRole('link', { name: '내 서재의 세계관으로 가기' }).getAttribute('href')).toBe('/lib?tab=worlds')
  expect(screen.queryByText('지도 캔버스')).toBeNull()
  expect(screen.queryByText(/데모/)).toBeNull()
})

it('서버 목록은 데모 안내·범례(장르 색·카드 유형·연결 선)·파생·조합 통계 없이 장르→세계관 지도와 최근 공개 순 순위를 보인다', async () => {
  const items = [
    server('old', { publishedAt: '2026-11-01T00:00:00Z', cardCount: 2 }), server('new', { publishedAt: '2026-11-09T00:00:00Z', cardCount: 9, genre: 'genre-14', genreName: 'SF' }),
    server('mid', { publishedAt: '2026-11-05T00:00:00Z', genre: null, genreName: null }),
  ]
  vi.spyOn(useCase(), 'listPages').mockImplementation(feed(serverPage(items)))
  await renderAt('/worlds')
  await screen.findByText('지도 캔버스')
  expect(screen.queryByText(/데모/)).toBeNull()
  const main = within(screen.getByRole('main'))
  expect(main.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual(['STORYFORK 세계관 지도', '실시간 인기', '세계관 모아 보기'])
  const map = within(main.getByRole('region', { name: 'STORYFORK 세계관 지도' }))
  map.getByText('공개 세계관 3개 · 설정 카드 14개')
  // 카드 유형 색·연결 선이 없으면 범례는 장르 색뿐이고, 장르 이름은 캔버스의 장르 노드에 늘 그려지므로(WorldAtlasCanvas) 범례 전체를 두지 않는다.
  expect(map.queryByRole('group', { name: '지도 범례' })).toBeNull()
  expect(map.queryByRole('list', { name: '장르 색' })).toBeNull()
  expect(map.queryByRole('list', { name: '설정 카드 유형 색' })).toBeNull()
  expect(map.queryByRole('list', { name: '연결 선' })).toBeNull()
  expect(canvas.props!.atlas.nodes.filter((n) => n.kind === 'genre').map((n) => n.name)).toEqual(['판타지', 'SF', '미지정']) // 지도에 있는 장르만, 장르 없음은 미지정
  expect(canvas.props!.atlas.nodes.map((n) => n.kind)).not.toContain('card') // 카드 점 없이 장르·세계관 노드만
  const rank = within(main.getByRole('complementary', { name: '실시간 인기 세계관' }))
  expect(rank.getByText('최근 공개 순').className).toBe('live')
  expect(rank.getAllByRole('listitem').map((li) => li.textContent)).toEqual(['1new 세계서버 작가', '2mid 세계서버 작가', '3old 세계서버 작가'])
})

it('장르 칩을 고르면 그 장르 코드로 모아 보기를 다시 읽고 지도·순위는 그대로이며 추천 칩은 장르 없이 읽는다', async () => {
  const list = vi.spyOn(useCase(), 'listPages').mockImplementation(async (query, onPage) => {
    const page = serverPage(query?.genre ? [server('only-sf', { genre: query.genre })] : [server('a'), server('b', { genre: 'genre-14', genreName: 'SF' })])
    onPage(page)
    return page
  })
  await renderAt('/worlds')
  await screen.findByText('지도 캔버스')
  expect(list.mock.calls.map(([query]) => query)).toEqual([{}])
  fireEvent.click(await screen.findByRole('button', { name: '🛰 SF' }))
  await screen.findByRole('link', { name: /only-sf 세계/ })
  expect(list).toHaveBeenLastCalledWith({ genre: 'genre-14' }, expect.any(Function), expect.any(AbortSignal))
  expect(within(screen.getByRole('heading', { name: '🛰 SF' }).closest('section')!).getAllByRole('link')).toHaveLength(1)
  expect(canvas.props!.atlas.stats.worlds).toBe(2) // 지도는 장르 칩과 상관없이 전체 목록이다
  expect(screen.queryByRole('heading', { name: '새로 공개된 세계관' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '추천' }))
  await screen.findByRole('heading', { name: '세계관 모아 보기' })
  expect(list.mock.calls.filter(([query]) => query?.genre !== undefined)).toHaveLength(1) // 추천 칩은 장르 쿼리를 보내지 않는다
})

it('장르 목록 조회가 실패하면 모아 보기 안에서만 실패를 알리고 지도·순위는 그대로이며 다시 시도하면 읽는다', async () => {
  const list = vi.spyOn(useCase(), 'listPages').mockImplementation(async (query, onPage) => {
    if (query?.genre) throw new Error('offline')
    const page = serverPage([server('a'), server('b', { genre: 'genre-14', genreName: 'SF' })]) // 칩은 세계관이 있는 장르만 보인다
    onPage(page)
    return page
  })
  await renderAt('/worlds')
  fireEvent.click(await screen.findByRole('button', { name: '🛰 SF' }))
  const alert = await screen.findByRole('alert')
  expect(alert.textContent).toContain('세계관 목록을 불러오지 못했어요.')
  expect(alert.closest('section')?.querySelector('h2')?.textContent).toBe('🛰 SF')
  screen.getByText('지도 캔버스')
  screen.getByRole('complementary', { name: '실시간 인기 세계관' })
  list.mockImplementation(async (query, onPage) => feed(serverPage([server('sf-world', { genre: query?.genre })]))(query, onPage))
  fireEvent.click(within(alert).getByRole('button', { name: '다시 시도' }))
  await screen.findByRole('link', { name: /sf-world 세계/ })
  expect(screen.queryByRole('alert')).toBeNull()
})

it('전체 수가 불러온 수보다 크면 최근 공개 순 앞쪽만 보인다고 지도 통계와 모아 보기 머리에 알린다', async () => {
  vi.spyOn(useCase(), 'listPages').mockImplementation(feed(serverPage([server('a'), server('b')], 40)))
  await renderAt('/worlds')
  await screen.findByText('지도 캔버스')
  screen.getByText('공개 세계관 40개 중 최근 2개 · 설정 카드 6개')
  within(screen.getByRole('heading', { name: '세계관 모아 보기' }).closest('section')!).getByText('최근 공개 2개 · 전체 40개')
})

it('서버 세계관 상세는 데모 안내·한 줄 소개 없이 보이고 연결된 공개 소설이 없으면 작품 선반이 빈 상태 안내를 보이며 파생·조합 선반은 없다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ linkedWork: null }))
  await renderAt('/worlds/sw')
  expect(screen.queryByText(/데모/)).toBeNull()
  // 헤더에는 이름·작가 줄(한 줄 소개 없음)과 서버 세계관만 가진 세계관 신고 버튼뿐이다.
  const head = document.querySelector<HTMLElement>('.worlds-head')!
  const report = within(head).getByRole('button', { name: /세계관 신고/ })
  expect(head.textContent).toBe(`서버 세계작가 서버 작가 · 읽기 전용${report.textContent}`)
  expect(screen.getByRole('tab', { name: '개요' }).getAttribute('aria-selected')).toBe('true')
  // 연결이 없거나 연결된 소설이 공개가 아니면 서버가 linkedWork를 null로 알린다(DEC-46, #329). 준비 중이라고 하지 않는다.
  const works = within(sectionOf('이 세계관을 쓴 작품'))
  works.getByText('이 세계관으로 공개된 소설이 아직 없어요')
  expect(works.queryAllByRole('link')).toEqual([])
  expect(screen.queryByText(/준비 중/)).toBeNull()
  // 파생·조합은 서버에 없고(설정 가져오기가 대신한다, DEC-46) 준비 중이라고도 하지 않는다.
  expect(screen.queryByRole('heading', { level: 2, name: '연결된 세계관' })).toBeNull()
  expect(screen.queryByText(/파생·조합/)).toBeNull()
  expect(screen.queryByText('아직 이 세계관으로 쓴 작품이 없어요')).toBeNull()
})

it('서버가 연결된 공개 소설을 주면 작품 선반에 소설 카드(제목·작가·공개 표지)를 보이고 누르면 그 작품 상세로 이동하며 데모 표시는 없다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ linkedWork: { id: 'work-1', title: '연결된 소설', authorNickname: '소설 작가', hasCover: true } }))
  await renderAt('/worlds/sw')
  const shelf = sectionOf('이 세계관을 쓴 작품')
  const works = within(shelf)
  const link = works.getByRole('link', { name: /연결된 소설/ })
  expect(works.getAllByRole('link')).toHaveLength(1)
  expect(link.getAttribute('href')).toBe('/work/work-1')
  expect([link.querySelector('h3')?.textContent, link.querySelector('small')?.textContent]).toEqual(['연결된 소설', '소설 작가'])
  expect(coverSrc(shelf)).toEqual(['/api/v1/public/works/work-1/cover/content']) // 공개 표지가 있으면 기존 공개 작품 표지 주소
  expect(works.queryByText('데모 작품')).toBeNull()
  expect(works.queryByText(/준비 중|공개된 소설이 아직 없어요/)).toBeNull()
})

it('연결된 공개 소설에 표지가 없으면 소설 카드는 기본 작품 표지를 쓴다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ linkedWork: { id: 'work-2', title: '표지 없는 소설', authorNickname: '작가', hasCover: false } }))
  await renderAt('/worlds/sw?tab=book') // 선반은 어느 탭이든 탭 영역 아래에 있다
  const shelf = sectionOf('이 세계관을 쓴 작품')
  expect(coverSrc(shelf)).toEqual(['/default-work-cover.svg'])
  expect(within(shelf).getByRole('link', { name: /표지 없는 소설/ }).getAttribute('href')).toBe('/work/work-2')
})

it('서버 세계관의 설정집 한 줄 요약은 파생·조합 없이 장르·작가·설정 카드 수만 보이고 카드 링크는 카드 id를 쓴다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  await renderAt('/worlds/sw?tab=book')
  expect(document.querySelector('.worlds-book-line')?.textContent).toBe('SF · 작가 서버 작가 · 설정 카드 3개')
  expect(within(screen.getByRole('table', { name: '설정 카드 목록' })).getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual([cardPath('sw', 'c-1'), cardPath('sw', 'c-2'), cardPath('sw', 'c-3')])
})

it('서버 세계관의 설정집 게시판은 이미지가 있는 카드만 제목 앞에 공개 카드 이미지 썸네일을 보이고 읽지 못하면 감춘다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ cards: [{ ...card('c-1', '하린', 'character'), imageId: 'img-1' }, card('c-2', '도윤', 'character'), { ...card('c-3', '온실', 'location'), imageId: null }] }))
  await renderAt('/worlds/sw?tab=book')
  const table = screen.getByRole('table', { name: '설정 카드 목록' })
  const images = within(table).getAllByRole('img')
  expect(images.map((image) => [image.getAttribute('alt'), image.getAttribute('src')])).toEqual([['하린 이미지', '/api/v1/public/world-studios/sw/card-images/img-1']])
  expect(images[0].closest('td')?.classList.contains('col-title')).toBe(true)
  expect(images[0].closest('td')?.querySelector('a')?.textContent).toBe('하린') // 이미지는 제목 링크의 글자를 바꾸지 않는다
  fireEvent.error(images[0])
  expect(within(table).queryByRole('img')).toBeNull()
})

it('서버 관계는 인물끼리면 인물관계도(라벨이 관계)로, 그 밖은 설정 연관으로 그래프에 넘기고 노드는 카드 id 페이지로 이어진다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  await renderAt('/worlds/sw?tab=people')
  await screen.findByText('그래프 캔버스')
  expect(screen.queryByText('데모 · 공개 범위 확정 전')).toBeNull()
  expect(graph.props!.data.nodes.map((n) => [n.name, n.to])).toEqual([['하린', cardPath('sw', 'c-1')], ['도윤', cardPath('sw', 'c-2')]])
  expect(graph.props!.data.links.map((l) => l.label)).toEqual(['적대'])
  within(screen.getByRole('region', { name: '인물관계도' })).getByText('인물 2명 · 관계 1개')
  fireEvent.click(screen.getByRole('tab', { name: '설정 그래프' }))
  await screen.findByText('설정 카드 3개 · 연결 2개')
  expect(graph.props!.data.links.filter((l) => l.kind === 'link').map((l) => l.label)).toEqual(['적대', '거점'])
})

it('관계를 못 불러온 상태(unavailable)는 인물관계도에서 빈 그래프와 구분해 알리고 설정 그래프는 연결 수를 0으로 쓰지 않는다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld({ relationships: [], relationshipStatus: 'unavailable' }))
  await renderAt('/worlds/sw?tab=people')
  screen.getByText(/관계를 불러오지 못했어요/)
  expect(screen.queryByText(/인물이 2명 이상/)).toBeNull()
  expect(screen.queryByRole('region', { name: '인물관계도' })).toBeNull()
  expect(graph.props).toBeNull()
  fireEvent.click(screen.getByRole('tab', { name: '설정 그래프' }))
  await screen.findByText('그래프 캔버스')
  screen.getByText('설정 카드 3개 · 연결 정보를 불러오지 못했어요')
  expect(graph.props!.summary).toContain('연결 정보를 불러오지 못함')
})

it('비공개·없는 세계관(찾을 수 없음)과 조회 실패를 다르게 알리고 실패는 다시 시도로 읽는다', async () => {
  const get = vi.spyOn(useCase(), 'get').mockResolvedValue(undefined)
  await renderAt('/worlds/hidden')
  screen.getByRole('heading', { level: 1, name: '찾을 수 없는 세계관' })
  expect(screen.queryByRole('alert')).toBeNull()
  cleanup()
  get.mockRejectedValue(new Error('offline'))
  mount('/worlds/hidden')
  expect((await screen.findByRole('alert')).textContent).toContain('세계관을 불러오지 못했어요.')
  expect(screen.queryByRole('heading', { level: 1, name: '찾을 수 없는 세계관' })).toBeNull()
  get.mockResolvedValue(serverWorld({ id: 'hidden' }))
  fireEvent.click(screen.getByRole('button', { name: '다시 시도' }))
  await screen.findByRole('heading', { level: 1, name: '서버 세계' })
})

it('다른 세계관으로 옮기면 이전 요청을 취소하고 늦게 온 이전 응답은 화면에 쓰지 않는다', async () => {
  const pending = new Map<string, { signal?: AbortSignal; done: (world: PublicWorld) => void }>()
  vi.spyOn(useCase(), 'get').mockImplementation((id, signal) => new Promise((done) => { pending.set(id, { signal, done }) }))
  const ToB = () => {
    const navigate = useNavigate()
    return <button type="button" onClick={() => navigate('/worlds/b')}>b로 이동</button>
  }
  mount('/worlds/a', <ToB />)
  await waitFor(() => expect(pending.has('a')).toBe(true))
  fireEvent.click(screen.getByRole('button', { name: 'b로 이동' }))
  await waitFor(() => expect(pending.has('b')).toBe(true))
  expect(pending.get('a')?.signal?.aborted).toBe(true)
  await act(async () => pending.get('b')?.done(serverWorld({ id: 'b', name: '둘째 세계' })))
  await screen.findByRole('heading', { level: 1, name: '둘째 세계' })
  await act(async () => pending.get('a')?.done(serverWorld({ id: 'a', name: '첫째 세계' })))
  expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('둘째 세계')
})

// ── 설정 가져오기(DEC-46): 공개 세계관의 공개 설정을 내 세계관으로 복사하는 진입점 ──
const member = () => createAppStore({ role: 'user' })
const mine = (id: string, name: string) => ({ id, name, description: '', version: 1, settings: [], analysis: null })
const myWorlds = () => vi.spyOn(appContainer.resolve('worldStudioUseCase'), 'list')
const Address = () => { const { pathname, search } = useLocation(); return <output aria-label="주소">{pathname + search}</output> }
/** 로그인한 회원으로 열어 이름이 `name`인 가져오기 버튼의 메뉴를 연다. */
const openMenu = async (path: string, name: string) => {
  mount(path, <Address />, member())
  await waitFor(() => expect(screen.queryByText(LOADING)).toBeNull())
  fireEvent.click(screen.getByRole('button', { name }))
  return within(screen.getByRole('menu', { name }))
}
const studio = () => appContainer.resolve('worldStudioUseCase')
/** 바로 추가가 쓰는 내 세계관 읽기·저장 대역: 읽기는 빈 초안, 저장은 버전을 올린 결과를 돌려준다. */
const myDraft = () => ({
  read: vi.spyOn(studio(), 'read').mockImplementation(async (id) => mine(id, '내 세계 하나')),
  save: vi.spyOn(studio(), 'save').mockImplementation(async (world) => ({ ...world, version: world.version + 1 })),
})
const address = () => screen.getByRole('status', { name: '주소' }).textContent
/** 요소가 aria-describedby로 가리키는 안내 문구 */
const described = (el: Element) => document.getElementById(el.getAttribute('aria-describedby') ?? '')?.textContent

it('서버 목록은 설정 가져오기를 각 세계관 상세에서 할 수 있다고 안내하고 비로그인에게는 로그인이 필요하다고 알린다', async () => {
  vi.spyOn(useCase(), 'listPages').mockImplementation(feed(serverPage([server('a')])))
  await renderAt('/worlds')
  screen.getByText('로그인하면 각 세계관 상세에서 공개 설정을 내 세계관으로 가져올 수 있어요')
  cleanup()
  mount('/worlds', undefined, member())
  await screen.findByText('설정 가져오기는 각 세계관 상세에서 할 수 있어요')
  expect(screen.queryByText(/로그인하면/)).toBeNull()
})

it('메모리 데모 목록과 공개된 세계관이 없는 목록에는 설정 가져오기 안내가 없다', async () => {
  await renderAt('/worlds')
  await screen.findByText('지도 캔버스')
  expect(screen.queryByText(/설정 가져오기|가져올 수 있어요/)).toBeNull()
  cleanup()
  vi.spyOn(useCase(), 'listPages').mockImplementation(feed(serverPage([])))
  await renderAt('/worlds')
  expect(screen.queryByText(/설정 가져오기|가져올 수 있어요/)).toBeNull()
})

it('비로그인에게는 세계관 상세와 설정 카드 페이지에 가져오기 버튼이 없고 내 세계관 목록도 읽지 않는다', async () => {
  const list = myWorlds().mockResolvedValue([mine('m-1', '내 세계')])
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  await renderAt('/worlds/sw')
  screen.getByRole('button', { name: '세계관 신고' })
  expect(screen.queryByRole('link', { name: '내 세계관 관리' })).toBeNull()
  expect(screen.queryByRole('button', { name: /가져오기/ })).toBeNull()
  cleanup()
  await renderAt('/worlds/sw?tab=book')
  screen.getByRole('table', { name: '설정 카드 목록' })
  expect(screen.queryByRole('checkbox')).toBeNull()
  expect(screen.queryByRole('button', { name: /가져오기/ })).toBeNull()
  cleanup()
  await renderAt('/worlds/sw/cards/c-1')
  screen.getByRole('heading', { level: 1, name: '하린' })
  expect(screen.queryByRole('button', { name: /가져오기/ })).toBeNull()
  expect(screen.queryByRole('link', { name: '세계관에서 편집' })).toBeNull()
  expect(list).not.toHaveBeenCalled()
})

it('내 세계관 목록으로 소유가 확인되면 이미 열린 신고를 닫고 같은 탭에서 관리 페이지를 연다', async () => {
  let resolveList!: (worlds: ReturnType<typeof mine>[]) => void
  myWorlds().mockImplementation(() => new Promise((resolve) => { resolveList = resolve }))
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  mount('/worlds/sw', <Address />, member())
  fireEvent.click(await screen.findByRole('button', { name: '세계관 신고' }))
  const sheet = screen.getByRole('dialog', { name: '세계관 신고' })
  expect(within(sheet).getByRole('heading', { name: '세계관 신고 · 서버 세계' }).querySelector('svg[aria-hidden="true"]')).toBeTruthy()
  await act(async () => resolveList([mine('sw', '서버 세계')]))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(screen.queryByRole('button', { name: '세계관 신고' })).toBeNull()
  screen.getByText(/내 세계관$/)
  fireEvent.click(screen.getByRole('link', { name: '내 세계관 관리' }))
  expect(address()).toBe('/worldstudio/sw')
})

it('내 세계관의 공개 카드에는 가져오기와 함께 같은 탭에서 해당 카드를 편집하는 링크를 보인다', async () => {
  myWorlds().mockResolvedValue([mine('sw', '서버 세계')])
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  mount('/worlds/sw/cards/c-1', <Address />, member())
  const edit = await screen.findByRole('link', { name: '세계관에서 편집' })
  screen.getByRole('button', { name: '이 설정 가져오기' })
  fireEvent.click(edit)
  expect(address()).toBe('/worldstudio/sw?card=c-1')
})

it('같은 계정의 소유 목록을 갱신하는 동안 관리 링크를 유지하고 실패하면 공개 상태로 돌아간다', async () => {
  let failRefresh!: (error: Error) => void
  const list = myWorlds().mockResolvedValueOnce([mine('sw', '서버 세계')])
    .mockImplementationOnce(() => new Promise((_, reject) => { failRefresh = reject }))
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  const store = member()
  mount('/worlds/sw', undefined, store)
  await screen.findByRole('link', { name: '내 세계관 관리' })
  act(() => { store.dispatch(sessionActions.dataChanged()) })
  await waitFor(() => expect(list).toHaveBeenCalledTimes(2))
  expect(screen.getByRole('link', { name: '내 세계관 관리' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: '세계관 신고' })).toBeNull()
  await act(async () => failRefresh(new Error('갱신 실패')))
  expect(screen.getByRole('button', { name: '세계관 신고' })).toBeTruthy()
  expect(screen.queryByRole('link', { name: '내 세계관 관리' })).toBeNull()
})

it('로그인 비소유자의 카드에서는 목록 조회가 끝난 뒤에도 가져오기만 표시한다', async () => {
  let resolveList!: (worlds: ReturnType<typeof mine>[]) => void
  const list = myWorlds().mockImplementation(() => new Promise((resolve) => { resolveList = resolve }))
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  mount('/worlds/sw/cards/c-1', undefined, member())
  await waitFor(() => expect(list).toHaveBeenCalledOnce())
  await act(async () => resolveList([mine('m-1', '다른 세계')]))
  expect(screen.queryByRole('link', { name: '세계관에서 편집' })).toBeNull()
  screen.getByRole('button', { name: '이 설정 가져오기' })
})

it('내 세계관 조회가 실패하면 공개 상세의 읽기 전용 상태와 신고를 유지한다', async () => {
  const list = myWorlds().mockRejectedValue(new Error('조회 실패'))
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  mount('/worlds/sw', undefined, member())
  await screen.findByText(/읽기 전용$/)
  await waitFor(() => expect(list).toHaveBeenCalledOnce())
  screen.getByRole('button', { name: '세계관 신고' })
  expect(screen.queryByRole('link', { name: '내 세계관 관리' })).toBeNull()
})

it('로그인한 회원에게도 상세 헤더에는 가져오기 버튼이 없고 가져오기는 설정집 게시판과 설정 카드 페이지의 바로 추가뿐이다', async () => {
  const list = myWorlds().mockResolvedValue([mine('m-1', '내 세계 하나')])
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  mount('/worlds/sw', undefined, member())
  await waitFor(() => expect(screen.queryByText(LOADING)).toBeNull())
  expect(screen.queryByRole('button', { name: /가져오기/ })).toBeNull() // 설정 그래프 탭과 헤더에는 없다
  fireEvent.click(screen.getByRole('tab', { name: '설정집' }))
  expect((await screen.findAllByRole('button', { name: /가져오기/ })).map((b) => b.textContent)).toEqual(['선택한 설정 가져오기'])
  await waitFor(() => expect(list).toHaveBeenCalledOnce()) // 소유 판정은 한 번 읽고 가져오기 메뉴의 대상 목록은 별도로 읽는다.
  screen.getByRole('button', { name: '세계관 신고' })
  expect(screen.queryByRole('link', { name: '내 세계관 관리' })).toBeNull()
})

it('설정 카드 페이지의 `이 설정 가져오기`는 고른 내 세계관 초안에 그 카드를 바로 추가하고 화면을 옮기지 않는다', async () => {
  myWorlds().mockResolvedValue([mine('m-1', '내 세계 하나'), mine('sw', '서버 세계')])
  const { read, save } = myDraft()
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  const menu = await openMenu('/worlds/sw/cards/c-3', '이 설정 가져오기')
  menu.getByText('내 세계관을 불러오고 있어요.')
  const items = await menu.findAllByRole('menuitem')
  expect(items.map((item) => item.textContent)).toEqual(['내 세계 하나']) // 원본 세계관 자신은 대상이 아니다
  menu.getByText('이 설정을 고른 세계관의 초안에 바로 추가해요. 관계는 함께 오지 않아요.')
  expect(described(items[0])).toBe('이 설정을 고른 세계관의 초안에 바로 추가해요. 관계는 함께 오지 않아요.') // 항목에 초점이 가면 무엇을 하는지 읽힌다
  fireEvent.click(items[0])
  const done = await screen.findByText(/「내 세계 하나」 초안에 설정 1개를 추가했어요\./)
  expect(done.textContent).toContain('비공개') // 초안에 비공개로 들어간다는 안내
  expect(within(done).getByRole('link', { name: '「내 세계 하나」 관리 화면 열기' }).getAttribute('href')).toBe('/worldstudio/m-1')
  expect(read).toHaveBeenCalledWith('m-1')
  expect(save.mock.calls[0][0].settings.map((s) => [s.item.title, s.visibility, s.importedFrom?.cardId, s.importedFrom?.worldName])).toEqual([['온실', undefined, 'c-3', '서버 세계']])
  // 화면은 그대로이고 메뉴는 닫히며 초점은 누른 버튼에 남는다.
  expect(address()).toBe('/worlds/sw/cards/c-3')
  expect(screen.queryByRole('menu')).toBeNull()
  expect(document.activeElement).toBe(screen.getByRole('button', { name: '이 설정 가져오기' }))
})

it('바로 추가가 실패하면 서버 사유 그대로 알리고 성공으로 보이지 않으며 다시 시도하면 추가한다', async () => {
  myWorlds().mockResolvedValue([mine('m-1', '내 세계 하나')])
  const { read, save } = myDraft()
  read.mockRejectedValue(new Error('세계관을 찾을 수 없습니다.'))
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  const menu = await openMenu('/worlds/sw/cards/c-1', '이 설정 가져오기')
  fireEvent.click(await menu.findByRole('menuitem', { name: '내 세계 하나' }))
  const alert = await screen.findByRole('alert')
  expect(alert.textContent).toContain('「내 세계 하나」에 추가하지 못했어요. 세계관을 찾을 수 없습니다.')
  expect(screen.queryByText(/추가했어요/)).toBeNull()
  expect(save).not.toHaveBeenCalled()
  read.mockImplementation(async (id) => mine(id, '내 세계 하나'))
  fireEvent.click(within(alert).getByRole('button', { name: '다시 시도' }))
  await screen.findByText(/「내 세계 하나」 초안에 설정 1개를 추가했어요\./)
  expect(screen.queryByRole('alert')).toBeNull()
  // 다시 시도 버튼이 사라져도 초점은 결과 안내에 남는다.
  expect(document.activeElement?.className).toBe('worlds-import-result')
})

it('추가하는 동안에는 추가하는 중이라고 알리고 대상을 다시 고를 수 없다', async () => {
  myWorlds().mockResolvedValue([mine('m-1', '내 세계 하나')])
  const { save } = myDraft()
  let finish!: () => void
  save.mockImplementation((world) => new Promise((done) => { finish = () => done({ ...world, version: world.version + 1 }) }))
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  const menu = await openMenu('/worlds/sw/cards/c-1', '이 설정 가져오기')
  fireEvent.click(await menu.findByRole('menuitem', { name: '내 세계 하나' }))
  await screen.findByText('「내 세계 하나」 초안에 설정 1개를 추가하고 있어요…')
  fireEvent.click(screen.getByRole('button', { name: '이 설정 가져오기' }))
  const again = await within(screen.getByRole('menu')).findByRole('menuitem', { name: '내 세계 하나' })
  expect((again as HTMLButtonElement).disabled).toBe(true)
  await act(async () => finish())
  await screen.findByText(/초안에 설정 1개를 추가했어요\./)
  expect(save).toHaveBeenCalledTimes(1)
})

it('설정집 게시판에서 고른 설정들을 내 세계관 초안에 바로 추가하고 끝나면 선택을 비운다', async () => {
  const list = myWorlds().mockResolvedValue([mine('m-1', '내 세계 하나')])
  const { save } = myDraft()
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  mount('/worlds/sw?tab=book', <Address />, member())
  await waitFor(() => expect(screen.queryByText(LOADING)).toBeNull())
  const board = within(screen.getByRole('table', { name: '설정 카드 목록' }))
  const pick = (name: string) => board.getByRole('checkbox', { name }) as HTMLInputElement
  await waitFor(() => expect(list).toHaveBeenCalledOnce())
  // 아무것도 고르지 않았으면 가져오기 대상 목록을 읽지 않고 먼저 고르라고 알린다.
  fireEvent.click(screen.getByRole('button', { name: '선택한 설정 가져오기' }))
  within(screen.getByRole('menu')).getByText('가져올 설정을 먼저 선택해 주세요.')
  expect(described(screen.getByRole('menu'))).toBe('가져올 설정을 먼저 선택해 주세요.') // 고를 항목이 없어도 메뉴에 들어서면 사유가 읽힌다
  expect(list).toHaveBeenCalledOnce()
  fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' })
  fireEvent.click(pick('온실 선택'))
  fireEvent.click(pick('하린 선택'))
  fireEvent.click(screen.getByRole('button', { name: '선택한 설정 가져오기 (2)' }))
  const menu = within(screen.getByRole('menu'))
  await menu.findByText('선택한 설정 2개를 고른 세계관의 초안에 바로 추가해요. 관계는 함께 오지 않아요.')
  fireEvent.click(await menu.findByRole('menuitem', { name: '내 세계 하나' }))
  await screen.findByText(/「내 세계 하나」 초안에 설정 2개를 추가했어요\./)
  // 고른 순서와 상관없이 원본의 카드 순서로, 고른 것만 들어간다.
  expect(save.mock.calls[0][0].settings.map((s) => [s.item.title, s.importedFrom?.cardId])).toEqual([['하린', 'c-1'], ['온실', 'c-3']])
  expect(board.getAllByRole('checkbox').some((box) => (box as HTMLInputElement).checked)).toBe(false)
  screen.getByRole('button', { name: '선택한 설정 가져오기' })
  expect(address()).toBe('/worlds/sw?tab=book')
})

it('보이는 설정 모두 선택은 지금 보이는 줄만 고르고 풀며 분류를 바꿔도 앞서 고른 설정은 남는다', async () => {
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  mount('/worlds/sw?tab=book', undefined, member())
  await waitFor(() => expect(screen.queryByText(LOADING)).toBeNull())
  const board = () => within(screen.getByRole('table', { name: '설정 카드 목록' }))
  const all = () => board().getByRole('checkbox', { name: '보이는 설정 모두 선택' }) as HTMLInputElement
  fireEvent.click(board().getByRole('checkbox', { name: '온실 선택' }))
  fireEvent.click(within(screen.getByRole('navigation', { name: '설정 분류' })).getByRole('link', { name: /^인물/ }))
  await waitFor(() => expect(board().queryByRole('checkbox', { name: '온실 선택' })).toBeNull())
  expect(all().checked).toBe(false)
  fireEvent.click(all())
  expect(all().checked).toBe(true)
  screen.getByRole('button', { name: '선택한 설정 가져오기 (3)' }) // 가려진 온실 + 보이는 인물 둘
  fireEvent.click(all())
  screen.getByRole('button', { name: '선택한 설정 가져오기 (1)' })
})

it('가져갈 내 세계관이 없으면(원본뿐이어도) 세계관 만들기로 안내한다', async () => {
  myWorlds().mockResolvedValue([mine('sw', '서버 세계')])
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  const menu = await openMenu('/worlds/sw/cards/c-1', '이 설정 가져오기')
  await menu.findByText('설정을 가져갈 내 세계관이 아직 없어요.')
  expect(menu.getAllByRole('menuitem').map((a) => [a.textContent, a.getAttribute('href')])).toEqual([['세계관 만들기', '/worldstudio']])
})

it('내 세계관 목록을 읽지 못하면 빈 목록으로 숨기지 않고 알리며 메뉴를 닫지 않고 다시 읽는다', async () => {
  const list = myWorlds().mockRejectedValue(new Error('offline'))
  vi.spyOn(useCase(), 'get').mockResolvedValue(serverWorld())
  const menu = await openMenu('/worlds/sw/cards/c-1', '이 설정 가져오기')
  expect((await menu.findByRole('alert')).textContent).toBe('내 세계관을 불러오지 못했어요.')
  expect(menu.queryByText(/아직 없어요/)).toBeNull()
  list.mockResolvedValue([mine('m-1', '내 세계 하나')])
  fireEvent.click(menu.getByRole('menuitem', { name: '다시 시도' }))
  await menu.findByRole('menuitem', { name: '내 세계 하나' })
  expect(menu.queryByRole('alert')).toBeNull()
})
