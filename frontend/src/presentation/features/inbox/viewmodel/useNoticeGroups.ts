import { useCallback, useEffect, useRef, useState } from 'react'

import { appContainer } from '../../../../app/appContainer'
import { useAppSelector } from '../../../../app/store'
import { type AppNotification, type NoticeGroup, noticeGroupKey } from '../../../../domain/entities/notification'
import type { ShellUseCase } from '../../../../domain/usecases/ShellUseCase'

type Detail = { key: string; status: 'loading' | 'ready' | 'error'; items: AppNotification[] }

/**
 * U42 알림함의 묶어 보기(#941): Core 묶음 API(/groups)의 최근 묶음과, 펼친 한 묶음의 알림(/groups/items).
 * enabled일 때만 조회합니다. 펼침은 한 번에 하나이고, 새 알림 신호(SSE)가 오면 화면을 비우지 않고 다시 읽어 맞춥니다.
 */
export function useNoticeGroups(enabled: boolean, shellUseCase: ShellUseCase = appContainer.resolve('shellUseCase')) {
  const [state, setState] = useState<{ status: 'idle' | 'loading' | 'ready' | 'error'; groups: NoticeGroup[] }>({ status: 'idle', groups: [] })
  const [detail, setDetail] = useState<Detail | null>(null)
  const alive = useRef(0)
  const openGroup = useRef<NoticeGroup | null>(null)

  const readItems = useCallback(async (group: NoticeGroup, id: number, quiet: boolean) => {
    const key = noticeGroupKey(group)
    if (!quiet) setDetail({ key, status: 'loading', items: [] })
    try {
      const items = await shellUseCase.listNoticeGroupItems(group)
      if (alive.current === id && openGroup.current && noticeGroupKey(openGroup.current) === key) setDetail({ key, status: 'ready', items })
    } catch {
      // 조용한 재조회가 실패해도 있던 목록은 남기고, 아직 못 읽은(불러오는 중인) 묶음만 오류로 바꿉니다.
      if (openGroup.current && noticeGroupKey(openGroup.current) === key) setDetail((d) => (d && d.key === key && d.status !== 'ready' ? { key, status: 'error', items: [] } : d))
    }
  }, [shellUseCase])

  /** quiet이면 화면을 '불러오는 중'으로 바꾸지 않고, 실패해도 있던 목록을 남깁니다. */
  const load = useCallback(async (quiet: boolean) => {
    const id = ++alive.current
    if (!quiet) setState((s) => ({ ...s, status: 'loading' }))
    try {
      const groups = await shellUseCase.listNoticeGroups()
      if (alive.current !== id) return
      setState({ status: 'ready', groups })
      // 펼친 묶음이 사라졌으면(모두 삭제 등) 접고, 남아 있으면 그 묶음의 알림도 다시 읽습니다.
      const open = openGroup.current
      const current = open && groups.find((g) => noticeGroupKey(g) === noticeGroupKey(open))
      if (!current) { openGroup.current = null; setDetail(null) } else { openGroup.current = current; void readItems(current, id, true) }
    } catch {
      if (alive.current === id && !quiet) setState((s) => ({ ...s, status: 'error' }))
    }
  }, [shellUseCase, readItems])

  useEffect(() => {
    if (!enabled) { alive.current += 1; return }
    void load(false)
    return () => { alive.current += 1 }
  }, [enabled, load])

  const noticeVersion = useAppSelector((s) => s.session.noticeVersion)
  const seenVersion = useRef(noticeVersion)
  useEffect(() => {
    if (seenVersion.current === noticeVersion) return
    seenVersion.current = noticeVersion
    if (enabled) void load(true)
  }, [noticeVersion, enabled, load])

  return {
    ...state,
    detail,
    retry: () => load(false),
    /** 다른 곳(읽음·삭제)에서 알림이 바뀐 뒤 묶음 수치를 서버 기준으로 다시 맞춥니다. */
    refresh: () => load(true),
    toggle: (group: NoticeGroup) => {
      if (openGroup.current && noticeGroupKey(openGroup.current) === noticeGroupKey(group)) { openGroup.current = null; setDetail(null); return }
      openGroup.current = group
      void readItems(group, alive.current, false)
    },
    retryDetail: () => { if (openGroup.current) void readItems(openGroup.current, alive.current, false) },
  }
}
