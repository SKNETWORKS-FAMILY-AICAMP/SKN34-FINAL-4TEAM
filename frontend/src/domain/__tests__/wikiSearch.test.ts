import { describe, expect, it } from 'vitest'
import { searchWiki, type Doc, type Wiki } from '../entities/wiki'

const doc = (id: string, cat: string, fields: Partial<Doc> = {}): Doc => ({
  id, cat, t: id, alias: [], tags: [], props: {}, at: {}, body: '', ...fields,
})
const wiki: Wiki = {
  cats: [{ id: 'char', n: '인물', c: '#688' }, { id: 'place', n: '장소', c: '#758' }, { id: 'item', n: '사물', c: '#895' }],
  docs: [
    doc('tower', 'place', { t: '별빛 탑', body: '북쪽에는 Archive가 있다.' }),
    doc('rian', 'char', { t: '리안', alias: ['견습 서약사'], tags: ['주인공'] }),
  ],
}

describe('독자 위키 검색', () => {
  it.each([['리안', 'rian'], ['서약사', 'rian'], ['주인공', 'rian'], ['  ARCHIVE  ', 'tower']])(
    '제목·별칭·태그·본문에서 %s 검색으로 일치한 문서와 분류만 남긴다', (query, id) => {
      const result = searchWiki(wiki, query)
      expect(result.groups.map(({ cat, list }) => [cat.id, list.map((d) => d.id)])).toEqual([[id === 'rian' ? 'char' : 'place', [id]]])
      expect(result).toMatchObject({ searching: true, count: 1, hasDocuments: true })
    },
  )

  it('공백만 입력하면 분류 순서대로 전체 문서가 돌아온다', () => {
    const result = searchWiki(wiki, '   ')
    expect(result.groups.map(({ cat }) => cat.id)).toEqual(['char', 'place'])
    expect(result).toMatchObject({ searching: false, count: 2, hasDocuments: true })
  })

  it('검색 결과 없음과 원래 공개 문서가 없는 상태를 구분한다', () => {
    expect(searchWiki(wiki, '없는 설정')).toEqual({ groups: [], searching: true, count: 0, hasDocuments: true })
    expect(searchWiki({ ...wiki, docs: [] }, '없는 설정')).toEqual({ groups: [], searching: true, count: 0, hasDocuments: false })
  })
})
