import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router'

import { appContainer } from '../../../../app/appContainer'
import { useAppDispatch, useAppSelector } from '../../../../app/store'
import { publicCast, visibleEpisode } from '../../../../domain/entities/work'
import type { ForkUseCase } from '../../../../domain/usecases/ForkUseCase'
import { toast } from '../../../shared/events'
import { useScreenId } from '../../../shared/screenIds'
import { sessionActions } from '../../../shared/session/sessionSlice'
import { useAsyncData } from '../../../shared/useAsyncData'

/** 목업 fork(id)·startFork: U09 포크 3단계 폼 */
export function useForkViewModel(id: string, queryAt: number, forkUseCase: ForkUseCase = appContainer.resolve('forkUseCase')) {
  const role = useAppSelector((s) => s.session.role)
  const dispatch = useAppDispatch()
  const navigate = useNavigate()
  const [picked, setPicked] = useState<number | null>(null)
  // 폼 틀은 작품 목록을 한 번만 읽는다. 회차를 고르면 그 회차의 설정 미리보기만 다시 읽는다.
  const outline = useAsyncData(() => forkUseCase.forkOutline(id, queryAt), [forkUseCase, id, queryAt])
  const allowed = outline.data?.forkList
  useEffect(() => { if (picked != null && allowed && !allowed.includes(picked)) setPicked(null) }, [picked, allowed])
  const at = picked ?? outline.data?.basisEpisode ?? 0
  // 데모 작품은 목록의 작품으로 세고, 서버 작품은 회차가 바뀌면 이전 미리보기를 비운 뒤 그 회차만 다시 읽는다.
  const preview = useAsyncData(async () => {
    const form = outline.data
    if (!form?.work.canonical || !at) return null
    return forkUseCase.forkPreview(form.work, at)
  }, [forkUseCase, outline.data, at])
  const [dir, setDir] = useState('')
  const [title, setTitle] = useState<string | null>(null)
  const [historyConsent, setHistoryConsent] = useState(false)
  const busy = useRef(false)
  const generation = useRef(0)
  useEffect(() => () => { generation.current += 1 }, [])
  const [submitting,setSubmitting] = useState(false)
  const [error,setError] = useState('')
  useScreenId(outline.data ? 'U09' : null)

  const w = outline.data?.work
  const shown = w?.canonical ? preview.data : w
  const shownTitle = title ?? (w ? `${w.title}: ` : '')
  // 서버 작품은 고른 회차의 설정을 읽는 동안 이전 회차의 개수를 새 회차 값처럼 보이지 않습니다.
  const reading = !!w?.canonical && (preview.isLoading || preview.isRefreshing)
  const previewFailed = !!w?.canonical && preview.isError && !preview.data
  const counted = !reading && !previewFailed ? shown : null
  return {
    form: outline.data, isError: outline.isError, retry: outline.retry, retryPreview: preview.retry, previewFailed, submitting, error,
    episodes: w ? w.eps.map((e, i) => ({ e, n: i + 1, ok: outline.data!.forkList.includes(i + 1) })).filter(({ e }) => visibleEpisode(w, e, role)) : [],
    at, preview: counted?.wiki?.docs, wiki: counted?.wiki, reading,
    pick: setPicked,
    ruleCount: counted ? counted.rules.filter((r) => !(counted.ruleFrom && counted.ruleFrom[r] > at)).length : null,
    castCount: counted ? publicCast(counted, at).length : null,
    dir, setDir,
    title: shownTitle,
    setTitle,
    historyConsent, setHistoryConsent,
    start: async () => {
      if (busy.current || reading || previewFailed) return
      busy.current = true; setSubmitting(true); setError('')
      const request = generation.current
      try {
        const r = await forkUseCase.startFork(id, at, { dir, title: shownTitle, historyConsent })
        if (request !== generation.current) return
        if ('error' in r) { setError(r.error); toast(r.error); return }
        dispatch(sessionActions.dataChanged())
        toast(w?.canonical?'서버에 포크 소설을 만들었어요':'원작 '+at+'화 시점을 복사해 포크 소설을 만들었어요')
        navigate('/forked/' + r.id)
      } catch(error) { if (request === generation.current) setError(error instanceof Error?error.message:'포크 생성에 실패했어요. 저장 여부를 다시 확인해 주세요.') }
      finally { busy.current=false; if (request === generation.current) setSubmitting(false) }
    },
  }
}
