import { createSlice, type PayloadAction } from '@reduxjs/toolkit'

import type { ImportSample } from '../../../../domain/usecases/LibraryUseCase'

/** 목업 IMP·IMPORT: 화면을 떠나도 남는 가져오기 진행 상태와 고친 정리 결과 */
export type ImportList = 'cast' | 'world' | 'events'
export type ImportState = { startedAt: number | null; picked: boolean; kind: string; ok: boolean; worldId: string } & Record<ImportList, string[]>

const initialState: ImportState = { startedAt: null, picked: false, kind: '다른 사람 소설', ok: false, worldId: '', cast: [], world: [], events: [] }

export const importSlice = createSlice({
  name: 'import',
  initialState,
  reducers: {
    set: (s, a: PayloadAction<Partial<Pick<ImportState, 'picked' | 'kind' | 'ok' | 'worldId'>>>) => { Object.assign(s, a.payload) },
    /** 예시 소설을 고르면 정리 결과를 예시로 채운다. 이미 고른 뒤면 고친 내용을 지우지 않는다. */
    pick: (s, a: PayloadAction<ImportSample>) => {
      if (!s.picked) Object.assign(s, { cast: a.payload.cast, world: a.payload.world, events: a.payload.events })
      s.picked = true
    },
    /** 진행 단계는 시작 시각으로 계산해 화면 밖에서도 끝납니다. */
    start: (s, a: PayloadAction<number>) => { s.startedAt = a.payload },
    edit: (s, a: PayloadAction<{ list: ImportList; i: number; text: string }>) => { s[a.payload.list][a.payload.i] = a.payload.text },
  },
})

export const importActions = importSlice.actions
