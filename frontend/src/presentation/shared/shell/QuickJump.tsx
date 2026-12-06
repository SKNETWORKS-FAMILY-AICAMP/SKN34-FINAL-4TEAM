import { useRef } from 'react'

import { CoverOf } from '../art'
import { Sheet } from '../Sheet'
import { useQuickViewModel } from './useQuickViewModel'

/** 목업 quick() U03 빠른 이동 */
export function QuickJump() {
  const vm = useQuickViewModel()
  const input = useRef<HTMLInputElement>(null)
  if (!vm.open) return null
  const hasList = vm.list.length > 0
  const pickRecent = (word: string) => { vm.pickRecent(word); input.current?.focus() }
  return (
    <Sheet sid="U03" label="빠른 이동" panelClass="qk" onClose={vm.close}>
      <div className="qk-row">
        <input ref={input} id="qi" data-autofocus role="combobox" aria-expanded={hasList} aria-controls="ql" aria-autocomplete="list" aria-activedescendant={hasList ? `qo${vm.sel}` : undefined}
          aria-label="소설·세계관·설정 카드·캐릭터챗 검색" placeholder="소설·세계관·설정 카드·캐릭터챗 검색 (Enter: 전체 결과 보기)" value={vm.q}
          onChange={(e) => vm.setQuery(e.target.value)}
          onKeyDown={(e) => {
            // Safari는 조합 확정 Enter를 isComposing=false, keyCode=229로 보낸다
            if (e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); vm.move(e.key === 'ArrowDown' ? 1 : -1) }
            if (e.key === 'Enter') vm.go(vm.sel)
          }} />
        {vm.q && <button type="button" className="qk-x" aria-label="검색어 지우기" onClick={() => { vm.clearQuery(); input.current?.focus() }}>×</button>}
      </div>
      {!vm.q && vm.recent.length > 0 && (
        <section className="qk-recent" aria-label="최근 검색어">
          <div className="qk-recent-head"><b>최근 검색어</b><button type="button" className="qk-clear" onClick={vm.clearRecent}>전체 지우기</button></div>
          <ul>
            {vm.recent.map((word) => (
              <li key={word}>
                <button type="button" className="qk-recent-word" onClick={() => pickRecent(word)}>{word}</button>
                <button type="button" className="qk-del" aria-label={`‘${word}’ 최근 검색어 지우기`} onClick={() => vm.removeRecent(word)}>×</button>
              </li>
            ))}
          </ul>
        </section>
      )}
      <ul id="ql" role={hasList ? 'listbox' : undefined} aria-label={hasList ? '이동할 곳' : undefined}>
        {hasList ? vm.list.map((x, i) => (
          <li key={x.k + x.label + x.go} id={`qo${i}`} role="option" aria-selected={i === vm.sel} className={i === vm.sel ? 'on' : ''} onClick={() => vm.go(i)}>
            <div className="th">{'w' in x && x.w && <CoverOf w={x.w} />}</div><div><b>{x.label}</b><small>{x.sub}</small></div><span className="chip">{x.k}</span>
          </li>
        )) : <li style={{ display: 'block', color: 'var(--sub)' }}>검색 결과가 없어요.</li>}
      </ul>
      {vm.failed && <p className="note" role="status">세계관·설정 카드를 불러오지 못했어요</p>}
      <div className="ft"><span>↑↓ 이동</span><span>Enter 열기</span><span>Esc 닫기</span></div>
    </Sheet>
  )
}
