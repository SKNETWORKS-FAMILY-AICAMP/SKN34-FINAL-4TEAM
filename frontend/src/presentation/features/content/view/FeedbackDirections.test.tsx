// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Provider } from 'react-redux'
import { afterEach, expect, it, vi } from 'vitest'
import { appContainer } from '../../../../app/appContainer'
import { createAppStore } from '../../../../app/store'
import { FeedbackDirections } from './FeedbackDirections'

afterEach(() => { cleanup(); vi.restoreAllMocks() })

const row = (body: string) => ({ id: body, episodeNumber: 1, body })
const feedback = (over: Partial<{
  total: number; pending: number; failed: number; completed: number; feedback: number; legacy: number; unclassified: number;
  counts: { aspect: string; positive: number; negative: number; uncertain: number }[]; items: ReturnType<typeof row>[]
}> = {}) => ({ total: 21, pending: 0, failed: 0, completed: 2, feedback: 2, legacy: 0, unclassified: 0,
  counts: [{ aspect: 'plot', positive: 2, negative: 1, uncertain: 0 }], items: [row('이전 댓글')], ...over })

function renderDirections(load: ReturnType<typeof vi.fn>) {
  vi.spyOn(appContainer, 'resolve').mockReturnValue(load)
  render(<Provider store={createAppStore()}><FeedbackDirections workId="w" episodes={[
    { number: 1, title: '첫 장' }, { number: 2, title: '두 번째 장' },
  ]} /></Provider>)
}

it('막대를 누르면 초점과 이전 목록을 유지하고 다시 누르면 필터가 풀린다', async () => {
  let release: (value: ReturnType<typeof feedback>) => void = () => {}
  const load = vi.fn(async (_work: string, _episode: number | null, aspect: string | null) => aspect
    ? new Promise<ReturnType<typeof feedback>>(done => { release = done }) : feedback())
  renderDirections(load)
  const bar = await screen.findByRole('button', { name: '전개 긍정 2건' })
  const status = screen.queryByRole('status')
  bar.focus()
  fireEvent.click(bar)
  expect(screen.queryByRole('button', { name: '전개 긍정 2건' })).toBe(bar)
  expect(bar.getAttribute('aria-pressed')).toBe('true')
  expect(document.activeElement).toBe(bar)
  expect(screen.getByText('이전 댓글')).toBeTruthy()
  expect(status?.textContent).toContain('전개 · 긍정 21건')
  expect(screen.getByText('AI가 피드백으로 분류한 독자 댓글').className).toBe('muted small')
  expect(screen.getByRole('region', { name: '댓글 피드백' }).getAttribute('aria-busy')).toBe('true')
  await waitFor(() => expect(load).toHaveBeenLastCalledWith('w', null, 'plot', 'positive', 0, expect.any(AbortSignal)))
  release(feedback({ total: 0, items: [] }))
  await waitFor(() => expect(screen.getByText('표시할 피드백 댓글이 없어요.')).toBeTruthy())
  expect(screen.getByRole('status')).toBe(status)
  expect(status?.textContent).toContain('전개 · 긍정 0건')
  expect(status?.textContent).toContain('표시할 피드백 댓글이 없어요.')
  expect(document.activeElement).toBe(bar)
  fireEvent.click(bar)
  expect(bar.getAttribute('aria-pressed')).toBe('false')
  await waitFor(() => expect(load).toHaveBeenLastCalledWith('w', null, null, null, 0, expect.any(AbortSignal)))
})

it('회차를 바꾸면 필터를 초기화하고 새 결과를 읽는 동안 분포와 목록을 유지한다', async () => {
  let release: (value: ReturnType<typeof feedback>) => void = () => {}
  const load = vi.fn(async (_work: string, episode: number | null) => episode === 2
    ? new Promise<ReturnType<typeof feedback>>(done => { release = done }) : feedback())
  renderDirections(load)
  const bar = await screen.findByRole('button', { name: '전개 긍정 2건' })
  fireEvent.click(bar)
  await waitFor(() => expect(load).toHaveBeenLastCalledWith('w', null, 'plot', 'positive', 0, expect.any(AbortSignal)))
  await screen.findByText('이전 댓글')
  const select = screen.getByRole('combobox', { name: '분석할 회차' })
  fireEvent.change(select, { target: { value: '2' } })
  expect(screen.getByText('이전 댓글')).toBeTruthy()
  expect(select.className).toBe('inp sm')
  expect(screen.getByRole('button', { name: '전개 긍정 2건' }).getAttribute('aria-pressed')).toBe('false')
  await waitFor(() => expect(load).toHaveBeenLastCalledWith('w', 2, null, null, 0, expect.any(AbortSignal)))
  release(feedback({ items: [row('두 번째 회차 댓글')] }))
  await screen.findByText('두 번째 회차 댓글')
})

it('쪽을 바꾸는 동안 이전 목록을 유지하고 필터 선택 시 첫 쪽으로 돌아간다', async () => {
  let release: (value: ReturnType<typeof feedback>) => void = () => {}
  const load = vi.fn(async (_work: string, _episode: number | null, aspect: string | null, _direction: string | null, offset: number) =>
    offset === 20 && !aspect ? new Promise<ReturnType<typeof feedback>>(done => { release = done }) : feedback())
  renderDirections(load)
  await screen.findByText('이전 댓글')
  fireEvent.click(screen.getByRole('button', { name: '다음' }))
  expect(screen.getByText('이전 댓글')).toBeTruthy()
  await waitFor(() => expect(load).toHaveBeenLastCalledWith('w', null, null, null, 20, expect.any(AbortSignal)))
  release(feedback({ items: [row('둘째 쪽 댓글')] }))
  await screen.findByText('둘째 쪽 댓글')
  fireEvent.click(screen.getByRole('button', { name: '전개 부정 1건' }))
  await waitFor(() => expect(load).toHaveBeenLastCalledWith('w', null, 'plot', 'negative', 0, expect.any(AbortSignal)))
})

it('이전 방식 피드백만 있으면 분포 대신 안내하고 댓글은 그대로 보인다', async () => {
  renderDirections(vi.fn(async () => feedback({ feedback: 2, legacy: 2, counts: [], items: [row('이전 방식 댓글')] })))
  expect(await screen.findByText('이전 방식 댓글')).toBeTruthy()
  expect(screen.getByText('평가 항목·방향 분석 결과가 아직 없어요. 이전 방식으로 분류된 피드백 댓글만 아래에 보여요.')).toBeTruthy()
  expect(screen.queryByRole('button', { name: /전개 긍정/ })).toBeNull()
  expect(screen.getByText('이전 방식 댓글').closest('.feedback-episode-comments')).toBeTruthy()
})

it.each([[0, 0], [2, 1]])('피드백이 없거나 새 방식 결과가 있으면 분포를 보인다 (%s, %s)', async (total, legacy) => {
  renderDirections(vi.fn(async () => feedback({ feedback: total, legacy, ...(total ? {} : { counts: [] }) })))
  expect(await screen.findByRole('button', { name: `전개 긍정 ${total ? 2 : 0}건` })).toBeTruthy()
  expect(screen.queryByText('평가 항목·방향 분석 결과가 아직 없어요. 이전 방식으로 분류된 피드백 댓글만 아래에 보여요.')).toBeNull()
})
