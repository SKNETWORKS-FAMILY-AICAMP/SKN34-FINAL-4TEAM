// @vitest-environment jsdom
import '../../../../test/fixtureApp'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { Provider } from 'react-redux'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'

import '../../../../test/testLocks'
import { createAppStore } from '../../../../app/store'
import { AdminPage } from './AdminPage'

vi.mock('react-force-graph-2d', () => ({ default: () => null }))
afterEach(() => { cleanup(); vi.restoreAllMocks() })

const open = (query: string) => render(
  <Provider store={createAppStore({ role: 'admin' })}>
    <MemoryRouter initialEntries={[`/admin?tab=llm&view=prompts${query}`]} useTransitions={false}><AdminPage /></MemoryRouter>
  </Provider>,
)

it('에이전트별 평가 위에 집필 AI 8역할 행이 있고 펼치면 그 역할의 G·S 지표와 분모·사용 프롬프트가 보인다(#1030)', async () => {
  open('&sub=evals')
  const table = within(await screen.findByRole('table', { name: '집필 AI 역할별 평가 표' }))
  expect(table.getAllByRole('rowheader').map((row) => row.textContent)).toEqual(['요청 판정', '메인 에이전트', '작품 질의응답', '원고 검수', '세계관 검토', '기획·집필·수정', '고증 조사', '심의 등급'])
  await table.findByRole('img', { name: '요청 판정 G-Eval 74.1%' })
  table.getByText('358 / 359')
  fireEvent.click(table.getByRole('button', { name: '작품 질의응답' }))
  const metrics = within(await screen.findByRole('list', { name: '작품 질의응답 지표' }))
  metrics.getByText('검색 재현율 Recall@8')
  metrics.getByText('130 / 130')
  screen.getByText(/사용한 프롬프트: 코드 지시문 · 앱 c9256511/)
  expect(table.getByRole('button', { name: '작품 질의응답' }).getAttribute('aria-expanded')).toBe('true')
})

it('역할 실행을 누르면 버튼 자리가 실제 대기 상태로 바뀐다', async () => {
  open('&sub=evals')
  const table = within(await screen.findByRole('table', { name: '집필 AI 역할별 평가 표' }))
  const row = within(table.getByRole('button', { name: '심의 등급' }).closest('tr') as HTMLElement)
  fireEvent.click(row.getByRole('button', { name: 'G 실행' }))
  await waitFor(() => expect(row.getByRole('status').textContent).toMatch(/^대기 중 · /))
})

it('전체 보기의 노드 기록 아래 전체 파이프라인 평가가 공식 점수와 통과를 보이고, 반복을 고르면 같은 행 아래 기대·관측·관련 역할과 지표 이동이 열린다', async () => {
  open('')
  const panel = within(await screen.findByRole('region', { name: '전체 파이프라인 평가' }))
  await panel.findByText('56.98')
  panel.getByText('3 / 6회 (50.0%)')
  fireEvent.click(panel.getByRole('button', { name: /시나리오 결과 펼치기/ }))
  fireEvent.click(panel.getByRole('button', { name: '작품 질의응답 · 정답과 인용 1회 실패' }))
  panel.getByText('G-Eval 0점 역할 · 작품 질의응답')
  panel.getByRole('button', { name: '실제 기록 열기' })
  expect(panel.getByRole('link', { name: '작품 질의응답 지표 보기' }).getAttribute('href')).toContain('sub=evals&wrun=writing-v3-20261127&wrole=qa')
  fireEvent.click(panel.getByRole('checkbox', { name: '실패·미채점 포함 시나리오만' }))
  expect(panel.getAllByRole('rowheader').map((row) => row.textContent)).toEqual(['작품 질의응답 · 정답과 인용', '요청 판정 · 위험 요청 거절'])
})

it('주소에 남은 패널 상태로 돌아오면 고른 반복이 다시 열리고 초점도 그 반복에 간다', async () => {
  open('&pr=1&pc=pipeline.qa-01&pk=1')
  const rep = await screen.findByRole('button', { name: '작품 질의응답 · 정답과 인용 2회 실패' })
  await waitFor(() => expect(document.activeElement).toBe(rep))
  expect(rep.getAttribute('aria-expanded')).toBe('true')
  expect(screen.queryByRole('button', { name: '실제 기록 열기' })).toBeNull()   // 2회는 연결할 기록이 없다
})

it('주소의 역할·반복 값이 이상해도 화면이 깨지지 않고 아무 행도 펼치지 않는다', async () => {
  open('&sub=evals&wrole=%22')
  const table = within(await screen.findByRole('table', { name: '집필 AI 역할별 평가 표' }))
  await table.findByRole('img', { name: '요청 판정 G-Eval 74.1%' })
  expect(table.getAllByRole('button', { expanded: true })).toHaveLength(0)
  cleanup()
  open('&pr=1&pc=%22&pk=0')
  await screen.findByRole('table', { name: '시나리오별 반복 결과' })
})
