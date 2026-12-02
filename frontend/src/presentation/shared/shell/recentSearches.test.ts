// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'

import { addRecent, readRecent, saveRecent } from './recentSearches'

afterEach(() => { localStorage.clear(); vi.restoreAllMocks() })

it('검색어는 앞뒤 공백을 지우고 맨 앞에 두며, 같은 말은 하나만 최신 자리로 옮긴다', () => {
  expect(addRecent([], '  구운몽 ')).toEqual(['구운몽'])
  expect(addRecent(['구운몽', '하엘'], '구운몽')).toEqual(['구운몽', '하엘'])
  expect(addRecent(['구운몽', '하엘'], '달무리')).toEqual(['달무리', '구운몽', '하엘'])
})

it('빈 값은 넣지 않고 최대 8개까지만 남긴다', () => {
  expect(addRecent(['구운몽'], '   ')).toEqual(['구운몽'])
  const eight = ['1', '2', '3', '4', '5', '6', '7', '8'].reverse()
  expect(addRecent(eight, '9')).toEqual(['9', '8', '7', '6', '5', '4', '3', '2'])
})

it('저장한 목록을 그대로 읽고, 저장소에 쓰지 못해도 예외 없이 넘어간다', () => {
  saveRecent(['구운몽', '하엘'])
  expect(readRecent()).toEqual(['구운몽', '하엘'])
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('full') })
  expect(() => saveRecent(['구운몽'])).not.toThrow()
})

it('깨진 값·배열이 아닌 값·문자열이 아닌 항목·빈 값은 빈 목록과 걸러진 목록으로 다룬다', () => {
  localStorage.setItem('storyfork.recentSearches', '{oops')
  expect(readRecent()).toEqual([])
  localStorage.setItem('storyfork.recentSearches', '"구운몽"')
  expect(readRecent()).toEqual([])
  localStorage.setItem('storyfork.recentSearches', JSON.stringify([' 구운몽 ', 3, null, '', '구운몽']))
  expect(readRecent()).toEqual(['구운몽'])
  vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked') })
  expect(readRecent()).toEqual([])
})
