// @vitest-environment jsdom
import { cleanup, render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import { Provider } from 'react-redux'
import { afterEach, expect, it, vi } from 'vitest'
import { appContainer } from '../../../../app/appContainer'
import { createAppStore } from '../../../../app/store'
import { CommentFeedbackInbox } from './CommentFeedbackInbox'

afterEach(cleanup)

const row = (body: string) => ({ id: body, episodeNumber: 1, body })
const feedback = (over: { total?: number; pending?: number; failed?: number; items?: ReturnType<typeof row>[] } = {}) =>
  ({ total: 0, pending: 0, failed: 0, items: [] as ReturnType<typeof row>[], ...over })

function renderInbox(load: ReturnType<typeof vi.fn>, episodes = [{ number: 1, title: '첫 장' }], counts = vi.fn().mockResolvedValue([])) {
  vi.spyOn(appContainer, 'resolve').mockImplementation(key => String(key) === 'commentFeedbackCounts' ? counts : load)
  render(<Provider store={createAppStore()}><CommentFeedbackInbox workId="w" episodes={episodes} /></Provider>)
}

it('다음 쪽을 읽는 동안 이전 목록을 유지하고 공용 Pager로 넘긴다', async () => {
  let release: (value: ReturnType<typeof feedback>) => void = () => {}
  const load = vi.fn(async (_id: string, _episode: number, offset: number) => {
    if (offset === 0) return feedback({ total: 21, items: [row('첫 쪽 댓글')] })
    return new Promise<ReturnType<typeof feedback>>(done => { release = done })
  })
  try {
    renderInbox(load)
    await waitFor(() => expect(screen.getByText('첫 쪽 댓글')).toBeTruthy())
    expect(screen.getByRole('navigation', { name: '페이지' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: '다음' }))
    expect(screen.getByText('첫 쪽 댓글')).toBeTruthy()
    expect(screen.queryByText('댓글을 불러오는 중이에요.')).toBeNull()
    await waitFor(() => expect(load).toHaveBeenLastCalledWith('w', 1, 20, 20, expect.any(AbortSignal)))
    expect(screen.getByText('첫 쪽 댓글')).toBeTruthy()
    release(feedback({ total: 21, items: [row('둘째 쪽 댓글')] }))
    await waitFor(() => expect(screen.getByText('둘째 쪽 댓글')).toBeTruthy())
    expect(screen.queryByText('첫 쪽 댓글')).toBeNull()
  } finally { vi.restoreAllMocks() }
})

it('분석 대기·실패가 있을 때만 그 건수를 보인다', async () => {
  const load = vi.fn(async () => feedback({ total: 1, pending: 2, failed: 1, items: [row('본문')] }))
  try {
    renderInbox(load)
    const line = await screen.findByText('분석 대기 2건 · 분석 실패 1건')
    expect(line.getAttribute('role')).toBe('status')
    expect(line.className).toContain('muted')
  } finally { vi.restoreAllMocks() }
})

it('피드백이 없으면 빈 상태 문구를 보이고 분석 건수는 숨긴다', async () => {
  const load = vi.fn(async () => feedback())
  try {
    renderInbox(load)
    const line = await screen.findByText('이 회차에는 피드백으로 분류된 댓글이 없어요.')
    expect(line.getAttribute('role')).toBe('status')
    expect(screen.queryByText(/분석 대기|분석 실패/)).toBeNull()
  } finally { vi.restoreAllMocks() }
})

it('회차 순서대로 쌓고 펼친 회차의 피드백만 조회한다', async () => {
  const load = vi.fn(async (_id: string, episode: number) => ({
    total: 1, items: [{ id: String(episode), episodeNumber: episode, body: episode + '화 댓글 원문' }],
  }))
  try {
    renderInbox(load, [
      { number: 1, title: '첫 장' }, { number: 2, title: '두 번째 장' },
    ])
    const rows = screen.getAllByRole('button', { name: /댓글 피드백 보기/ })
    expect(rows).toHaveLength(2)
    expect(load).not.toHaveBeenCalled()
    fireEvent.click(rows[1])
    await waitFor(() => expect(screen.getByText('2화 댓글 원문')).toBeTruthy())
    expect(load).toHaveBeenCalledWith('w', 2, 0, 20, expect.any(AbortSignal))
    fireEvent.click(rows[1])
    expect(screen.queryByText('2화 댓글 원문')).toBeNull()
  } finally { vi.restoreAllMocks() }
})

it('작품과 회차 집계를 구분하고 피드백 양성의 버전별 행만 더한다', async () => {
  const counts = vi.fn(async (_work, episode) => episode === null ? [
    { primaryAspect: 'plot', isFeedback: true, count: 2 },
    { primaryAspect: 'plot', isFeedback: true, count: 3 },
    { primaryAspect: null, isFeedback: true, count: 1 },
    { primaryAspect: null, isFeedback: false, count: 9 },
  ] : [{ primaryAspect: 'typo', isFeedback: true, count: 1 }])
  try {
    renderInbox(vi.fn().mockResolvedValue(feedback()), undefined, counts)
    const work = within(await screen.findByRole('region', { name: '작품 전체 대표 항목' }))
    const episode = within(await screen.findByRole('region', { name: '1화 대표 항목' }))
    expect(await work.findByText('전개 5건')).toBeTruthy()
    expect(work.getByText('대표 항목 미분류 1건')).toBeTruthy()
    expect(await episode.findByText('오탈자·표기 1건')).toBeTruthy()
    expect(episode.getByText('전개 0건')).toBeTruthy()
  } finally { vi.restoreAllMocks() }
})

it('집계 조회 실패 중에도 원문을 유지하고 재시도로 빈 집계를 확인한다', async () => {
  const counts = vi.fn(async (_work, episode) => {
    if (episode !== null) throw new Error('집계 실패')
    return []
  })
  try {
    renderInbox(vi.fn().mockResolvedValue(feedback({ total: 1, items: [row('저장된 댓글')] })), undefined, counts)
    const episode = within(await screen.findByRole('region', { name: '1화 대표 항목' }))
    expect(await episode.findByRole('alert')).toBeTruthy()
    expect(episode.queryByText('집계된 피드백이 없어요.')).toBeNull()
    expect(screen.getByText('저장된 댓글')).toBeTruthy()
    counts.mockResolvedValueOnce([])
    fireEvent.click(episode.getByRole('button', { name: '다시 시도' }))
    expect(await episode.findByText('집계된 피드백이 없어요.')).toBeTruthy()
  } finally { vi.restoreAllMocks() }
})
