// @vitest-environment jsdom
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, expect, it } from 'vitest'

import { SkeletonCards } from './Skeleton'

afterEach(cleanup)

it('카드 자리표시는 화면 밖 label을 가진 status 하나이고 표지·줄 상자는 보조기술에서 숨긴다', () => {
  render(<SkeletonCards count={3} label="소설을 불러오고 있어요" />)
  const status = screen.getByRole('status')
  expect(status.getAttribute('aria-busy')).toBe('true')
  expect(status.textContent).toBe('소설을 불러오고 있어요')
  expect(status.querySelector('.sr-only')?.textContent).toBe('소설을 불러오고 있어요')
  const cards = status.querySelectorAll('.sk')
  expect(cards).toHaveLength(3)
  expect(Array.from(cards, (card) => card.getAttribute('aria-hidden'))).toEqual(['true', 'true', 'true'])
})
