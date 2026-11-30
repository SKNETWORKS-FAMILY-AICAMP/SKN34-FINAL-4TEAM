// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { useLazyCardRelations } from '../viewmodel/useLazyCardRelations'
import { newSetting, type StudioSetting } from '../../../../domain/entities/studioWorld'
import { putRelation } from '../../../../domain/entities/studioRelations'
import type { CardImages } from '../../../shared/useCardImages'
import { CardWikiPreview } from './WorldCardPreview'

afterEach(cleanup)

const images = { supported: false, load: async () => '', release: () => undefined } as CardImages
const ga = newSetting('people'); ga.item.title = '가람'
const na = newSetting('people'); na.item.title = '나래'
const linked = putRelation([ga, na], { subjectId: ga.item.id, targetId: na.item.id, predicate: 'friend_of', polarity: 'asserted' })
const relation = linked.find((s) => s.item.kind === 'relation')!
const row = { cardId: ga.item.id, title: '가람', text: '', type: '인물', kind: '인물' as const, connections: 0, badge: 0, no: 1 }

function show(load: (id: string) => Promise<StudioSetting[]>, settings: StudioSetting[] = [ga, na]) {
  return render(<MemoryRouter><CardWikiPreview settings={settings} setting={ga} row={row} linked={false} images={images} onOpen={() => undefined} loadRelations={load} /></MemoryRouter>)
}

it('shows a card relation paragraph from cardRelations while loading and after it arrives', async () => {
  let finish!: (rows: StudioSetting[]) => void
  const load = vi.fn(() => new Promise<StudioSetting[]>((resolve) => { finish = resolve }))
  show(load)
  expect((await screen.findByRole('status')).textContent).toContain('관계를 불러오는 중이에요')
  expect(screen.queryByText(/관계 자세히 보기/)).toBeNull()
  finish([relation])
  expect(await screen.findByText(/관계 자세히 보기 \(1\)/)).toBeTruthy()
  expect(screen.getAllByText('나래').length).toBeGreaterThan(0)
  expect(load).toHaveBeenCalledWith(ga.item.id)
})

it('shows a relation load failure instead of an empty paragraph', async () => {
  show(async () => { throw new Error('관계를 불러오지 못했어요.') })
  expect((await screen.findByRole('alert')).textContent).toContain('관계를 불러오지 못했어요.')
  expect(screen.queryByText(/관계 자세히 보기/)).toBeNull()
})

it('does not show an aborted relation load as a failure', async () => {
  show(async () => { throw new DOMException('aborted', 'AbortError') })
  await waitFor(() => expect(screen.queryByRole('status')).toBeNull())
  expect(screen.queryByRole('alert')).toBeNull()
})

it('starts in loading and drops back to off when the card or loader disappears', async () => {
  const seen: string[] = []
  const load = vi.fn(() => Promise.resolve([relation]))
  function Probe({ cardId, loader }: { cardId: string | null; loader?: typeof load }) {
    const state = useLazyCardRelations(cardId, loader)
    seen.push(state.status)
    return <p>{state.status}:{state.rows.length}</p>
  }
  const view = render(<Probe cardId={ga.item.id} loader={load} />)
  expect(seen[0]).toBe('loading')
  await waitFor(() => expect(screen.getByText('ready:1')).toBeTruthy())
  seen.length = 0
  view.rerender(<Probe cardId={null} loader={load} />)
  expect(seen[0]).toBe('off')
  expect(screen.getByText('off:0')).toBeTruthy()
  view.rerender(<Probe cardId={ga.item.id} loader={load} />)
  await waitFor(() => expect(screen.getByText('ready:1')).toBeTruthy())
  seen.length = 0
  view.rerender(<Probe cardId={ga.item.id} />)
  expect(seen[0]).toBe('off')
  expect(screen.getByText('off:0')).toBeTruthy()
})

it('shows a lite card as loading or failed instead of an empty body', () => {
  const lite = { ...ga, lite: true as const, summary: '앞 여든 자', item: { ...ga.item, text: '' } }
  const view = render(<MemoryRouter><CardWikiPreview settings={[lite]} setting={lite} row={row} linked={false} images={images} onOpen={() => undefined} /></MemoryRouter>)
  expect(screen.getByRole('status').textContent).toContain('카드를 불러오는 중이에요')
  expect(screen.queryByText('본문을 아직 쓰지 않았어요.')).toBeNull()
  view.rerender(<MemoryRouter><CardWikiPreview settings={[lite]} setting={lite} row={row} linked={false} images={images} onOpen={() => undefined} loadError="카드를 불러오지 못했어요." /></MemoryRouter>)
  expect(screen.getByRole('alert').textContent).toContain('카드를 불러오지 못했어요.')
})

it('does not keep a loaded relation paragraph after the loader is removed', async () => {
  let finish!: (rows: StudioSetting[]) => void
  const load = vi.fn(() => new Promise<StudioSetting[]>((resolve) => { finish = resolve }))
  const view = show(load)
  finish([relation])
  expect(await screen.findByText(/관계 자세히 보기 \(1\)/)).toBeTruthy()
  view.rerender(<MemoryRouter><CardWikiPreview settings={[ga, na]} setting={ga} row={row} linked={false} images={images} onOpen={() => undefined} /></MemoryRouter>)
  expect(screen.queryByText(/관계 자세히 보기/)).toBeNull()
})
