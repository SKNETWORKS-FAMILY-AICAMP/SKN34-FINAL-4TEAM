import { describe, expect, it } from 'vitest'

import { importActions, importSlice } from './importSlice'

const sample = { file: '예시.txt', size: '1KB', cast: ['갑'], world: ['배경'], events: ['1화 시작'] }

describe('importSlice', () => {
  it('예시 소설을 고르면 주입받은 예시로 정리 결과를 채우고, 다시 골라도 고친 내용을 지우지 않는다', () => {
    let s = importSlice.reducer(undefined, { type: 'init' })
    expect(s.cast).toEqual([])
    s = importSlice.reducer(s, importActions.pick(sample))
    expect(s).toMatchObject({ picked: true, cast: ['갑'], world: ['배경'], events: ['1화 시작'] })
    s = importSlice.reducer(s, importActions.edit({ list: 'cast', i: 0, text: '을' }))
    s = importSlice.reducer(s, importActions.pick(sample))
    expect(s.cast).toEqual(['을'])
  })
})
