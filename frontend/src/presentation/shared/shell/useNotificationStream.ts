import { useEffect, useRef, useSyncExternalStore } from 'react'

import { useAppDispatch, useAppSelector } from '../../../app/store'
import { appContainer } from '../../../app/appContainer'
import type { NotificationStreamOptions, OpenNotificationStream, StreamState } from '../../../domain/entities/notificationStream'
import { sessionActions } from '../session/sessionSlice'

const subscribeVisibility = (onChange: () => void) => {
  document.addEventListener('visibilitychange', onChange)
  return () => document.removeEventListener('visibilitychange', onChange)
}
const isVisible = () => document.visibilityState !== 'hidden'

/** 대표 탭이 BroadcastChannel로 다른 탭에 전하는 것: 변경 신호, 연결 상태, 새로 합류한 탭이 현재 상태를 묻는 sync입니다. */
type TabMessage = { type: 'signal' } | { type: 'state'; state: StreamState } | { type: 'sync' }

/**
 * 같은 계정의 탭 중 Web Lock을 쥔 대표 탭 하나만 SSE를 열고(#964), 받은 신호·연결 상태를 BroadcastChannel로 나머지 탭에 나눠 줍니다.
 * 반환 함수를 부르면 이 탭은 빠지고(숨김·닫힘·로그아웃·계정 전환), 대표였다면 lock을 놓아 기다리던 다른 탭이 이어받습니다.
 * lock·채널 이름에 계정을 넣어 다른 계정의 탭과 섞이지 않습니다. Web Locks나 BroadcastChannel이 없는 브라우저는 탭마다 연결합니다(기존 동작).
 */
export function openSharedNotificationStream(account: string, open: OpenNotificationStream, options: NotificationStreamOptions): () => void {
  if (!navigator.locks || typeof BroadcastChannel === 'undefined') return open(options)
  const name = `storyfork:notice-stream:${account}`
  const channel = new BroadcastChannel(name)
  const send = (message: TabMessage) => channel.postMessage(message)
  const abort = new AbortController()
  let left = false
  let leading = false
  let lastState: StreamState | undefined
  let closeStream = () => {}
  let release = () => {}
  channel.onmessage = ({ data }: MessageEvent<TabMessage>) => {
    // 대표 탭은 자기 연결이 기준이라 다른 탭의 신호·상태는 받지 않고, 새로 합류한 탭에 현재 상태만 알려 준다.
    if (leading) { if (data.type === 'sync' && lastState) send({ type: 'state', state: lastState }); return }
    if (data.type === 'signal') options.onSignal()
    else if (data.type === 'state') options.onState(data.state)
  }
  send({ type: 'sync' })
  void navigator.locks.request(name, { signal: abort.signal }, () => {
    if (left) return
    leading = true
    closeStream = open({
      onSignal: () => { options.onSignal(); send({ type: 'signal' }) },
      onState: (state) => { lastState = state; options.onState(state); send({ type: 'state', state }) },
    })
    return new Promise<void>((resolve) => { release = resolve })
  }).catch((error) => { if (error?.name !== 'AbortError') throw error })
  return () => {
    left = true
    abort.abort()
    closeStream()
    release()
    channel.close()
  }
}

/**
 * 로그인한 동안 알림 변경 신호(SSE)를 구독합니다. 신호를 받으면 noticeVersion을 올려 GNB 배지·알림함이 다시 조회하게 하고,
 * 로그아웃·계정 전환 때는 연결을 닫은 뒤 한 번 더 올려 이전 사용자의 배지가 남지 않게 합니다.
 * 탭이 숨겨진 동안에는 연결하지 않습니다(#738). 브라우저는 한 호스트에 HTTP/1.1 연결을 6개까지만 열어, 탭마다 열린 SSE가 보이는 탭의 요청을 막을 수 있습니다.
 * 보이는 탭이 여럿이어도 같은 계정이면 대표 탭 하나만 연결하고 나머지는 신호·연결 상태를 전달받습니다(#964, openSharedNotificationStream).
 * 다시 보이면 대표 탭 선출에 다시 참여하고(대표가 되면 새로 연결), 연결과 상관없이 숨긴 동안 온 알림을 한 번 다시 조회합니다.
 */
export function useNotificationStream(openNotificationStream: OpenNotificationStream = appContainer.resolve('openNotificationStream')) {
  const dispatch = useAppDispatch()
  const account = useAppSelector((s) => (s.session.role ? s.session.user.email : null))
  const visible = useSyncExternalStore(subscribeVisibility, isVisible)
  useEffect(() => {
    if (!account || !visible) return
    const close = openSharedNotificationStream(account, openNotificationStream, {
      onSignal: () => dispatch(sessionActions.noticeSignal()),
      onState: (state) => dispatch(sessionActions.noticeStreamState(state)),
    })
    return () => {
      close()
      dispatch(sessionActions.noticeStreamState('off'))
    }
  }, [account, visible, dispatch, openNotificationStream])
  // 숨겼다가 다시 보이면 재연결 성공과 상관없이 숨긴 동안 온 알림을 한 번 다시 조회한다.
  const wasVisible = useRef(visible)
  useEffect(() => {
    if (account && visible && !wasVisible.current) dispatch(sessionActions.noticeSignal())
    wasVisible.current = visible
  }, [account, visible, dispatch])
  // 이전 사용자의 배지 정리는 탭 숨김이 아니라 로그아웃·계정 전환에만 건다.
  useEffect(() => {
    if (!account) return
    return () => { dispatch(sessionActions.noticeSignal()) }
  }, [account, dispatch])
}
