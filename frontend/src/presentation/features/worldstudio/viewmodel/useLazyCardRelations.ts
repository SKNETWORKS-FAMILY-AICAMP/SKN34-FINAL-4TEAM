import { useEffect, useState } from 'react'
import type { StudioSetting } from '../../../../domain/entities/studioWorld'

type Status = 'off' | 'loading' | 'ready' | 'error'
const aborted = (error: unknown) => typeof error === 'object' && error !== null && 'name' in error && error.name === 'AbortError'

/** 대규모 모드에서 카드 하나의 관계를 읽고, 떠나면 그 결과를 화면에 남기지 않는다. */
export function useLazyCardRelations(cardId: string | null, load?: (cardId: string) => Promise<StudioSetting[]>) {
  const on = Boolean(cardId && load)
  const [state, setState] = useState<{ status: Status; rows: StudioSetting[]; error: string }>(
    () => ({ status: on ? 'loading' : 'off', rows: [], error: '' }),
  )
  useEffect(() => {
    if (!cardId || !load) {
      setState({ status: 'off', rows: [], error: '' })
      return
    }
    let live = true
    setState({ status: 'loading', rows: [], error: '' })
    load(cardId).then((rows) => {
      if (live) setState({ status: 'ready', rows, error: '' })
    }).catch((error: unknown) => {
      if (!live || aborted(error)) {
        if (live) setState({ status: 'off', rows: [], error: '' })
        return
      }
      setState({ status: 'error', rows: [], error: error instanceof Error ? error.message : '관계를 불러오지 못했어요.' })
    })
    return () => { live = false }
  }, [cardId, load])
  return on ? state : { status: 'off', rows: [], error: '' }
}
