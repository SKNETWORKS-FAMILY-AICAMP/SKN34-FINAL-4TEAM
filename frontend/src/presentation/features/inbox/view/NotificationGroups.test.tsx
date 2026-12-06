// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { Provider } from 'react-redux'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { appContainer } from '../../../../app/appContainer'
import { createAppStore } from '../../../../app/store'
import type { AppNotification, NoticeGroup } from '../../../../domain/entities/notification'
import { NotificationsPage } from './NotificationsPage'

beforeEach(() => { vi.stubGlobal('fetch', vi.fn(async () => new Response(null, { status: 401 }))) })
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

const group = (over: Partial<NoticeGroup> = {}): NoticeGroup => ({ kind: 'ai-tool', targetType: 'work', targetId: 'w1', count: 3, unreadCount: 2, latestAt: '2026-11-26T01:47:00Z', latestSummary: 'AI가 MCP로 「별의 숲」 3화 원고를 수정했어요', ...over })
const row = (id: string, over: Partial<AppNotification> = {}): AppNotification => ({ id, kind: 'ai-tool', summary: `알림 ${id}`, targetType: 'work', targetId: 'w1', createdAt: '2026-11-26T01:47:00Z', read: false, ...over })

function setup(groups: NoticeGroup[], items: AppNotification[] = []) {
  const repo = appContainer.resolve('notificationRepository')
  vi.spyOn(repo, 'list').mockResolvedValue({ items: [row('top')], nextCursor: null })
  vi.spyOn(repo, 'unreadCount').mockResolvedValue(1)
  vi.spyOn(repo, 'getPrefs').mockResolvedValue({ read: true, creator: true, aiTool: true })
  const markRead = vi.spyOn(repo, 'markRead').mockResolvedValue()
  const groupsCall = vi.spyOn(repo, 'groups').mockResolvedValue(groups)
  const itemsCall = vi.spyOn(repo, 'groupItems').mockResolvedValue(items)
  render(
    <Provider store={createAppStore({ role: 'user' })}>
      <MemoryRouter><Routes><Route path="/" element={<NotificationsPage />} /><Route path="*" element={<p>이동함</p>} /></Routes></MemoryRouter>
    </Provider>,
  )
  return { markRead, groupsCall, itemsCall }
}
const toGroups = async () => fireEvent.click(await screen.findByRole('button', { name: '묶어 보기' }))

describe('알림함 묶어 보기 (#941)', () => {
  it('처음에는 전체 보기이고 묶음 API는 묶어 보기를 누른 뒤에만 부른다', async () => {
    const { groupsCall } = setup([group()])
    await screen.findByText('알림 top')
    expect(screen.getByRole('button', { name: '전체 보기' }).getAttribute('aria-pressed')).toBe('true')
    expect(groupsCall).not.toHaveBeenCalled()
    await toGroups()
    await screen.findByText(group().latestSummary)
    expect(groupsCall).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('button', { name: '묶어 보기' }).getAttribute('aria-pressed')).toBe('true')
  })

  it('묶음마다 가장 최근 문구와 건수·읽지 않음 수·분류를 보여 준다', async () => {
    setup([group(), group({ kind: 'reading', targetId: 'w2', count: 1, unreadCount: 0, latestSummary: '관심 작품 「달빛」에 4화가 올라왔어요' })])
    await toGroups()
    const list = await screen.findByRole('list', { name: '묶음 알림 목록' })
    const [first, second] = within(list).getAllByRole('listitem')
    expect(first.textContent).toContain('AI가 MCP로 「별의 숲」 3화 원고를 수정했어요')
    expect(first.textContent).toContain('3건')
    expect(first.textContent).toContain('읽지 않음 2건')
    expect(first.textContent).toContain('AI·외부 도구 변경')
    expect(second.textContent).toContain('1건')
    expect(second.textContent).not.toContain('읽지 않음')
  })

  it('묶음을 누르면 그 묶음의 알림을 불러와 펼치고, 다시 누르면 접는다', async () => {
    const { itemsCall } = setup([group()], [row('a'), row('b', { read: true })])
    await toGroups()
    const toggle = await screen.findByRole('button', { name: /AI가 MCP로 「별의 숲」 3화 원고를 수정했어요/ })
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
    fireEvent.click(toggle)
    await screen.findByText('알림 a')
    expect(itemsCall.mock.calls[0][0]).toMatchObject({ kind: 'ai-tool', targetType: 'work', targetId: 'w1' })
    expect(screen.getByText('알림 b')).toBeTruthy()
    expect(toggle.getAttribute('aria-expanded')).toBe('true')
    fireEvent.click(toggle)
    expect(screen.queryByText('알림 a')).toBeNull()
    expect(toggle.getAttribute('aria-expanded')).toBe('false')
  })

  it('펼친 알림을 누르면 읽음 처리하고 그 회차 화면으로 이동한다', async () => {
    const { markRead } = setup([group()], [row('a')])
    await toGroups()
    fireEvent.click(await screen.findByRole('button', { name: /AI가 MCP로 「별의 숲」 3화/ }))
    fireEvent.click(await screen.findByRole('button', { name: /^알림 a\b/ }))
    await waitFor(() => expect(markRead).toHaveBeenCalledWith('a'))
    await screen.findByText('이동함')
  })

  it('묶음 건수가 불러온 알림보다 많으면 일부만 보인다고 알려 준다', async () => {
    setup([group({ count: 30 })], [row('a'), row('b')])
    await toGroups()
    fireEvent.click(await screen.findByRole('button', { name: /AI가 MCP로 「별의 숲」 3화/ }))
    await screen.findByText('알림 a')
    expect(screen.getByText('최근 2건만 보여요. 나머지는 전체 보기에서 확인해 주세요.')).toBeTruthy()
  })

  it('묶음 건수만큼 모두 보이면 일부만 보인다는 안내를 내지 않는다', async () => {
    setup([group({ count: 2 })], [row('a'), row('b')])
    await toGroups()
    fireEvent.click(await screen.findByRole('button', { name: /AI가 MCP로 「별의 숲」 3화/ }))
    await screen.findByText('알림 a')
    expect(screen.queryByText(/건만 보여요/)).toBeNull()
  })

  it('알림을 열었는데 이동할 곳이 없으면 묶음을 다시 읽고, 펼친 묶음이 사라졌으면 접는다', async () => {
    const { groupsCall } = setup([group()], [row('a', { targetType: null, targetId: null })])
    await toGroups()
    fireEvent.click(await screen.findByRole('button', { name: /AI가 MCP로 「별의 숲」 3화/ }))
    groupsCall.mockResolvedValueOnce([])
    fireEvent.click(await screen.findByRole('button', { name: /^알림 a\b/ }))
    await screen.findByText('묶인 알림이 없어요.')
    expect(screen.queryByText('알림 a')).toBeNull()
    expect(groupsCall).toHaveBeenCalledTimes(2)
  })

  it('알림을 열고 다른 화면으로 이동하면 묶음을 다시 읽지 않는다', async () => {
    const { groupsCall, markRead } = setup([group()], [row('a')])
    await toGroups()
    fireEvent.click(await screen.findByRole('button', { name: /AI가 MCP로 「별의 숲」 3화/ }))
    fireEvent.click(await screen.findByRole('button', { name: /^알림 a\b/ }))
    await screen.findByText('이동함')
    expect(markRead).toHaveBeenCalledWith('a')
    expect(groupsCall).toHaveBeenCalledTimes(1)
  })

  it('묶인 알림이 없으면 안내하고, 대상 없는 알림은 전체 보기에서 본다고 알려 준다', async () => {
    setup([])
    await toGroups()
    await screen.findByText('묶인 알림이 없어요.')
    expect(screen.getByText(/대상이 없는 알림은 전체 보기에서/)).toBeTruthy()
  })

  it('묶음을 불러오지 못하면 다시 시도할 수 있다', async () => {
    const { groupsCall } = setup([group()])
    groupsCall.mockRejectedValueOnce(new Error('down'))
    await toGroups()
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('묶음 알림을 불러오지 못했어요')
    fireEvent.click(within(alert).getByRole('button', { name: '다시 시도' }))
    await screen.findByText(group().latestSummary)
  })

  it('전체 보기로 돌아가면 전체 목록이 그대로 보인다', async () => {
    setup([group()])
    await toGroups()
    await screen.findByText(group().latestSummary)
    fireEvent.click(screen.getByRole('button', { name: '전체 보기' }))
    expect(await screen.findByRole('list', { name: '알림 목록' })).toBeTruthy()
    expect(screen.queryByRole('list', { name: '묶음 알림 목록' })).toBeNull()
  })
})
