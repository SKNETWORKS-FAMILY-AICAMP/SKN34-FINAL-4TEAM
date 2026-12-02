import { useRef, useState } from 'react'
import { useSearchParams } from 'react-router'

import { appContainer } from '../../../../app/appContainer'
import type { LibraryUseCase } from '../../../../domain/usecases/LibraryUseCase'
import type { PublishSettings, StudioUseCase } from '../../../../domain/usecases/StudioUseCase'
import { useAppDispatch } from '../../../../app/store'
import { toast } from '../../../shared/events'
import { useScreenId } from '../../../shared/screenIds'
import { sessionActions } from '../../../shared/session/sessionSlice'
import { useAsyncData } from '../../../shared/useAsyncData'

/** 목업 lib()·write()·libTabs: U11 내 서재, U12 내가 쓰는 소설. 구획마다 따로 읽어 제목·탭은 데이터를 기다리지 않습니다. */
export function useLibraryViewModel(libraryUseCase: LibraryUseCase = appContainer.resolve('libraryUseCase'), studioUseCase: StudioUseCase = appContainer.resolve('studioUseCase')) {
  const [q] = useSearchParams()
  const dispatch = useAppDispatch()
  const tab = q.get('tab') === 'write' ? 'write' : q.get('tab') === 'worlds' ? 'worlds' : 'read' // 없어진 탭 주소(?tab=qa 등)도 읽는 중으로 연다.
  useScreenId(tab === 'write' ? 'U12' : 'U11')
  const pendingState = useAsyncData(() => libraryUseCase.pending(), [libraryUseCase])
  const recentState = useAsyncData(() => (tab === 'read' ? libraryUseCase.getContinueReading() : Promise.resolve(null)), [libraryUseCase, tab])
  const likedState = useAsyncData(() => (tab === 'read' ? libraryUseCase.getLikedWorks() : Promise.resolve(null)), [libraryUseCase, tab])
  const appealsState = useAsyncData(() => (tab === 'write' ? libraryUseCase.getAppeals() : Promise.resolve(null)), [libraryUseCase, tab])
  const demoState = useAsyncData(() => (tab === 'write' ? libraryUseCase.getDemoWorks() : Promise.resolve(null)), [libraryUseCase, tab])
  /** 목업 data-appeal-form 제출 */
  const appeal = async (id: string, text: string) => { toast(await libraryUseCase.appeal(id, text)); dispatch(sessionActions.dataChanged()) }
  /** 목업 data-act="publish": 서재 위에 publishSheet(U21)를 띄우고 저장하면 서재에 머뭅니다. */
  const [publishId, setPublishId] = useState<string | null>(null)
  const savePublish = async (st: PublishSettings) => {
    try {
      const r = await studioUseCase.savePublishSettings(publishId!, st)
      toast('error' in r ? r.error : r.ok)
      if ('error' in r) return false
      dispatch(sessionActions.dataChanged())
      return true
    } catch (error) {
      toast(error instanceof Error ? error.message : '공개 설정을 저장하지 못했어요.')
      return false
    }
  }
  const publishing = demoState.data?.find((m) => m.work.id === publishId)?.work
  /** 서재 읽는 중 목록의 이어 읽기 기록 삭제. 진행 중에는 다른 삭제를 받지 않고, 실패는 안내하며 목록을 그대로 둡니다. */
  const [removing, setRemoving] = useState<string | null>(null)
  const removeBusy = useRef(false)
  const removeReading = async (workId: string) => {
    if (removeBusy.current) return
    removeBusy.current = true
    setRemoving(workId)
    try {
      await libraryUseCase.removeReading(workId)
      dispatch(sessionActions.dataChanged())
      toast('이어 읽기 기록을 지웠어요')
    } catch (error) {
      toast(error instanceof Error ? error.message : '이어 읽기 기록을 지우지 못했어요.')
    } finally {
      removeBusy.current = false
      setRemoving(null)
    }
  }
  return {
    tab,
    pending: { count: pendingState.data, isError: pendingState.isError && pendingState.data === undefined, retry: pendingState.retry },
    recent: { items: recentState.data, isError: recentState.isError, retry: recentState.retry, removeReading, removing },
    liked: { items: likedState.data, isError: likedState.isError, retry: likedState.retry },
    appeals: { items: appealsState.data, isError: appealsState.isError, retry: appealsState.retry, submit: appeal },
    demo: {
      items: demoState.data, isError: demoState.isError, retry: demoState.retry,
      publishing, openPublish: setPublishId, closePublish: () => setPublishId(null), savePublish,
    },
  }
}
