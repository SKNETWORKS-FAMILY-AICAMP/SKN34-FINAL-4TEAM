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

  it('마크다운 본문에서는 화면 글자와 카드 링크 이름으로만 검색한다', () => {
    const target = '0d81838e-f4ef-4d28-b91b-5897b3706d5d'
    const body = `> ## 전망\n별빛 **탑**과 [은색 문](card:${target})을 잇는다. 고유명은 star_door_north. **오래된 *북쪽* 성문**이다.`
    const rendered = { ...wiki, docs: [doc('rendered', 'place', { markdown: true, body })] }
    for (const query of ['별빛 탑', '은색 문', '전망', 'star_door_north', '오래된 북쪽 성문']) {
      expect(searchWiki(rendered, query).groups[0]?.list[0]?.body).toBe(body)
    }
    for (const query of ['card:', '0d81838e', '**', '##', '>']) {
      expect(searchWiki(rendered, query).count).toBe(0)
    }
    expect(searchWiki({ ...rendered, docs: [doc('legacy', 'place', { body })] }, 'card:').count).toBe(1)
  })

  it('코드에 그대로 표시되는 링크 문법과 공백으로도 검색한다', () => {
    const body = '```\n[은색 문](card:0d81838e-f4ef-4d28-b91b-5897b3706d5d)\nleft  right\n```'
    const displayed = { ...wiki, docs: [doc('example', 'place', { markdown: true, body })] }
    expect(searchWiki(displayed, '[은색 문]').count).toBe(1)
    expect(searchWiki(displayed, 'left  right').count).toBe(1)
    expect(searchWiki({ ...displayed, docs: [doc('legacy', 'place', { body: 'left right' })] }, 'left  right').count).toBe(0)
  })
})
