import { useRef, useState } from 'react'

import { type AppNotification, noticeGroupKey, noticeLabel, noticeTarget } from '../../../../domain/entities/notification'
import { kstDateTime } from '../../../shared/format'
import { Footer, Gnb } from '../../../shared/shell/Gnb'
import { useDocumentTitle } from '../../../shared/useDocumentTitle'
import { useNoticeGroups } from '../viewmodel/useNoticeGroups'
import { useNotificationsViewModel } from '../viewmodel/useNotificationsViewModel'
import './inbox.css'

/** U42 알림함 */
export function NotificationsPage() {
  const vm = useNotificationsViewModel()
  const [view, setView] = useState<'all' | 'groups'>('all')
  const grouped = useNoticeGroups(view === 'groups')
  useDocumentTitle('알림함')
  const list = useRef<HTMLUListElement>(null)
  // 삭제하면 초점을 다음(없으면 이전) 알림으로, 남는 알림이 없으면 목록 영역으로 옮깁니다. 행의 버튼은 잠기지 않아 바로 옮길 수 있고,
  // 목록 갱신이 이 await보다 먼저든 나중이든 초점이 삭제 버튼에 있거나 이미 사라졌을 때만 옮겨 사용자가 간 곳을 가로채지 않습니다.
  const remove = async (n: AppNotification, button: HTMLElement) => {
    const i = vm.items.indexOf(n)
    const next = vm.items[i + 1] ?? vm.items[i - 1]
    const target = next && document.getElementById(`notice-${next.id}`)
    if (!await vm.remove(n)) return
    if (document.activeElement === button || document.activeElement === document.body) (target ?? list.current)?.focus()
  }
  /** 조작 실패는 토스트가 사라진 뒤에도 실패한 자리에 남깁니다. */
  const failed = (at: string) => vm.failure?.at === at && <p role="alert" className="small notice-failure">{vm.failure.msg}</p>
  return (
    <>
      <Gnb />
      <main id="main" tabIndex={-1} className="wrap">
        <div className="topbar" style={{ height: 'auto', marginBottom: 14 }}><h1 style={{ fontSize: 22 }}>알림함</h1><button type="button" className="btn sm" disabled={!vm.unread} onClick={async () => { await vm.markAll(); if (view === 'groups') void grouped.refresh() }}>모두 읽음</button></div>
        <section className="panel"><h2 className="inbox-panel-title">알림 설정</h2>
          {vm.prefs && <div className="notice-prefs">{([['read', '읽기 알림'], ['creator', '작가 소식'], ['aiTool', 'AI·외부 도구 변경']] as const).map(([k, l]) => (
            <label className="ck" key={k}><input type="checkbox" checked={vm.prefs![k]} disabled={vm.saving} onChange={(e) => vm.setPref(k, e.target.checked)} /> {l}</label>
          ))}</div>}
          {failed('prefs')}
          <p className="small muted">결과·크레딧·권리·보안 알림은 필수 알림이에요. 알림함에는 직접 삭제하기 전까지 보관해요.</p>
        </section>
        <div className="panel" style={{ marginTop: 14 }}>
          <div className="notice-views" role="group" aria-label="알림 보기 방식">
            <button type="button" className="btn sm" aria-pressed={view === 'all'} onClick={() => setView('all')}>전체 보기</button>
            <button type="button" className="btn sm" aria-pressed={view === 'groups'} onClick={() => setView('groups')}>묶어 보기</button>
          </div>
          {vm.live === 'offline' && <p className="small muted" role="status">실시간 연결이 끊겼어요. 자동으로 다시 연결하는 중이고, 그동안 도착한 알림은 다시 연결되면 보여요.</p>}
          {vm.status === 'loading' && <p className="muted" role="status">알림을 불러오는 중이에요…</p>}
          {vm.status === 'error' && <div role="alert"><p className="muted">알림을 불러오지 못했어요. 로그인 상태와 연결을 확인하고 다시 시도해 주세요.</p><button type="button" className="btn sm" onClick={vm.retry}>다시 시도</button></div>}
          {failed('all')}
          {view === 'groups' && vm.status === 'ready' && (
            <>
              {grouped.status === 'loading' && <p className="muted" role="status">묶음 알림을 불러오는 중이에요…</p>}
              {grouped.status === 'error' && <div role="alert"><p className="muted">묶음 알림을 불러오지 못했어요. 연결을 확인하고 다시 시도해 주세요.</p><button type="button" className="btn sm" onClick={grouped.retry}>다시 시도</button></div>}
              {grouped.status === 'ready' && (
                <ul tabIndex={-1} className="notice-list" aria-label="묶음 알림 목록">{grouped.groups.length ? grouped.groups.map((g) => {
                  const key = noticeGroupKey(g)
                  const open = grouped.detail?.key === key
                  return (
                    <li key={key}>
                      <button type="button" className={`ibx ${g.unreadCount ? 'on' : ''}`} aria-expanded={open} onClick={() => grouped.toggle(g)}>
                        <div className="top"><b>{g.latestSummary}</b><span className="chip">{noticeLabel(g.kind)}</span></div>
                        <span className="small muted">{g.count}건{g.unreadCount ? ` · 읽지 않음 ${g.unreadCount}건` : ''} · 최근 {kstDateTime(g.latestAt)}</span>
                      </button>
                      {open && grouped.detail && (
                        <div className="notice-sub">
                          {grouped.detail.status === 'loading' && <p className="small muted" role="status">불러오는 중이에요…</p>}
                          {grouped.detail.status === 'error' && <div role="alert"><p className="small muted">이 묶음의 알림을 불러오지 못했어요.</p><button type="button" className="btn sm" onClick={grouped.retryDetail}>다시 시도</button></div>}
                          {grouped.detail.status === 'ready' && g.count > grouped.detail.items.length && <p className="small muted">최근 {grouped.detail.items.length}건만 보여요. 나머지는 전체 보기에서 확인해 주세요.</p>}
                          {grouped.detail.status === 'ready' && <ul className="notice-list" aria-label="묶음 속 알림">{grouped.detail.items.map((n) => (
                            <li key={n.id}>
                              <button type="button" className={`ibx ${n.read ? '' : 'on'}`} onClick={async () => { await vm.open(n); if (!noticeTarget(n)) void grouped.refresh() }}><div className="top"><b>{n.summary}</b></div><span className="small muted">{kstDateTime(n.createdAt)}{n.read ? ' · 읽음' : ' · 읽지 않음'}</span></button>
                              {failed(`row:${n.id}`)}
                            </li>
                          ))}</ul>}
                        </div>
                      )}
                    </li>
                  )
                }) : <li className="muted">묶인 알림이 없어요.</li>}</ul>
              )}
              <p className="small muted">대상이 없는 알림은 전체 보기에서 확인할 수 있어요.</p>
            </>
          )}
          {view === 'all' && vm.status === 'ready' && (
            <ul ref={list} tabIndex={-1} className="notice-list" aria-label="알림 목록">{vm.items.length ? vm.items.map((n) => (
              <li key={n.id}>
                <div className="notice-row">
                  <button type="button" id={`notice-${n.id}`} className={`ibx ${n.read ? '' : 'on'}`} onClick={() => vm.open(n)}><div className="top"><b>{n.summary}</b><span className="chip">{noticeLabel(n.kind)}</span></div><span className="small muted">{kstDateTime(n.createdAt)}{n.read ? ' · 읽음' : ' · 읽지 않음'}</span></button>
                  <button type="button" className="btn sm" aria-label={`알림 삭제: ${n.summary}`} onClick={(e) => remove(n, e.currentTarget)}>삭제</button>
                </div>
                {failed(`row:${n.id}`)}
              </li>
            )) : <li className="muted">새 알림이 없어요.</li>}</ul>
          )}
          {view === 'all' && vm.status === 'ready' && vm.nextCursor && <button type="button" className="btn sm" disabled={vm.loadingMore} onClick={vm.loadMore}>{vm.loadingMore ? '불러오는 중…' : '더 보기'}</button>}
          {failed('more')}
          <p className="small muted">개인 원고 내용과 민감 정보는 알림에 포함하지 않아요.</p>
        </div>
      </main>
      <Footer />
    </>
  )
}
