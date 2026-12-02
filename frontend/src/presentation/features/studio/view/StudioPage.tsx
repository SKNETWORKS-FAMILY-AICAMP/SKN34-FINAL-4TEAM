import { useContext, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Navigate, useNavigate, useParams, useSearchParams } from 'react-router'

import { RestoreContext } from '../../../shared/session/restoreContext'
import { toast } from '../../../shared/events'
import { Go } from '../../../shared/Go'
import { BackChev, BookIcon, LocationIcon, SparkIcon } from '../../../shared/icons'
import { Footer, Gnb } from '../../../shared/shell/Gnb'
import { Sheet } from '../../../shared/Sheet'
import { useDocumentTitle } from '../../../shared/useDocumentTitle'
import { useStudioViewModel } from '../viewmodel/useStudioViewModel'
import { PublishSettingsSheet } from '../../../shared/PublishSettingsSheet'
import { MemoView, NarrativeView, StudioTools } from './StudioViews'
import { WikiView } from './StudioWikiView'
import { WritingStudio } from './WritingStudio'
import { RequireRole } from '../../../shared/session/RequireRole'
import { ContentLoadState } from '../../../shared/ContentLoadState'
import { useStudioRouteViewModel } from '../viewmodel/useStudioRouteViewModel'
import { StoryPlanPage } from '../../plans/view/StoryPlanPage'

type VM = ReturnType<typeof useStudioViewModel>
const readParas = (el: HTMLElement) => {
  const ps = [...el.querySelectorAll('p')]
  return (ps.length ? ps.map((p) => (p.textContent ?? '').trim()) : (el.textContent ?? '').split(/\n+/).map((x) => x.trim())).filter(Boolean)
}

const VIEW_ID: Record<string, string> = { wiki: 'U38', overview: 'U38', narrative: 'U40', memo: 'U41' }

/** 집필실의 사전·플롯·원고·콘티를 주소로 고릅니다. */
export function StudioPage() {
  const { id = '' } = useParams()
  const [query] = useSearchParams()
  const restoring = useContext(RestoreContext)
  if (!/^[0-9a-f]{8}-[0-9a-f-]{27}$/i.test(id)) return <NamedStudioRoute key={id} id={id}/>
  if (query.get('view') === 'narrative') return <RequireRole><StoryPlanPage key={id} id={id}/></RequireRole>
  if (restoring) return <p role="status">로그인 상태를 확인하고 있어요.</p>
  return <WritingStudio key={id} id={id} episode={query.has('ep') ? Number(query.get('ep')) : undefined}/>
}
function NamedStudioRoute({id}:{id:string}) {
  const [query]=useSearchParams()
  const vm=useStudioRouteViewModel(id)
  if(vm.data===undefined) return <><Gnb/><main className="wrap" id="main" tabIndex={-1}><ContentLoadState failed={vm.isError} retry={vm.retry}/></main></>
  if(vm.data===null) return <><Gnb/><main className="wrap" id="main" tabIndex={-1}><h1>소설을 찾을 수 없거나 볼 수 없어요.</h1><Go to="/content" className="btn">내 소설 관리</Go></main></>
  if(vm.data.work.canonical) return <Navigate replace to={`/studio/${vm.data.work.id}${query.size?'?'+query.toString():''}`}/>
  return <RequireRole><DemoStudioPage/></RequireRole>
}
function DemoStudioPage() {
  const { id = '' } = useParams()
  const [q] = useSearchParams()
  const navigate = useNavigate()
  const ep = Number(q.get('ep')) || undefined
  const requested = q.get('view') ?? ''
  const view = requested === 'overview' ? 'wiki' : Object.hasOwn(VIEW_ID, requested) ? requested : 'write'
  const vm = useStudioViewModel(id, ep, VIEW_ID[view] ?? 'ai')
  const [chatOpen, setChatOpen] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  useEffect(() => { if (q.get('panel') === 'chat') setChatOpen(true); if (q.get('panel') === 'settings') setSettingsOpen(true) }, [q])
  const { data, studio: s, draft: d } = vm
  useDocumentTitle(data ? `집필실 · ${data.work.title}` : '집필실')
  if (data === undefined) return null
  if (data === null) return <><Gnb on="lib" /><main id="main" tabIndex={-1} className="wrap"><div className="panel"><h1>소설을 찾을 수 없거나 볼 수 없어요.</h1><Go to="/lib?tab=write" className="btn">내가 쓰는 소설</Go></div></main><Footer /></>
  if (!s || !d) {
    const w = data.work
    return (
      <>
        <Gnb on="lib" />
        <main id="main" tabIndex={-1} className="wrap"><div className="tcard" style={{ maxWidth: 560, margin: '60px auto', padding: 32, textAlign: 'center' }}>
          <h1 style={{ fontSize: 21, fontWeight: 800 }}>내 소설만 쓸 수 있어요</h1>
          <p className="muted" style={{ margin: '10px 0 20px' }}>「{w.title}」 — {w.author}님의 소설이에요. 이 소설에서 포크해 나만의 전개를 쓰고 싶다면 포크를 이용해 주세요.</p>
          <div className="rowend" style={{ justifyContent: 'center' }}><Go to={`/work/${w.id}`} className="btn">소설 보기</Go>{!w.parent && w.forksAllowed && <Go to={`/fork/${w.id}`} className="btn pri">✎ 포크하기</Go>}</div>
        </div></main>
        <Footer />
      </>
    )
  }
  const w = s.work
  const selected = d.editingEpisode ?? 0
  const ro = vm.readOnly
  const publishSettings = q.get('publish') === '1' && !w.parent
  const closeSettings = () => navigate(`/studio/${id}`, { replace: true })
  const V = { wiki: WikiView, narrative: NarrativeView, memo: MemoView }[view]
  return (
    <div className={`calm rd calm-${w.theme} studio`}>
      <div className="sbar">
        <Go to="/lib?tab=write" className="back"><BackChev />내가 쓰는 소설</Go><h1 className="t">{w.title}</h1>
        <StudioTools id={id} view={view} ep={ep} />
        {view !== 'narrative' && <span className={`st${vm.saving && !vm.saveFailed ? ' saving' : ''}`} id="saved"><i />{vm.saveFailed ? '저장 실패' : vm.saving ? '저장 중…' : '저장됨'}</span>}
        <button type="button" className="tbtn" onClick={() => setSettingsOpen(true)}>집필 설정</button>
        {view === 'write' && <><button type="button" className="tbtn" style={{ height: 40 }} disabled={ro} onClick={vm.preview}>미리 보기</button>
        <button type="button" className="tbtn pri" style={{ height: 40 }} id="pubep" disabled={ro || vm.publishBusy || vm.autoGenerating} onClick={vm.openPublish}>{ro ? '원작 원고' : d.editingEpisode ? '수정 공개하기' : '공개하기'}</button></>}
      </div>
      <main id="main" tabIndex={-1} className={`studio-workspace${chatOpen ? ' chat-open' : ''}`}>
      {V ? <div className="sview"><V vm={vm} /></div> : <div className="sgrid">
        <nav className="seps"><div className="lab">회차</div>
          {s.eps.map((x, i) => {
            const snap = !!w.parent && i < (w.forkAt ?? 0)
            return (
              <span key={i} style={{ display: 'contents' }}>
                <Go to={`/studio/${id}?ep=${i + 1}`} className={selected === i + 1 ? 'on' : ''} aria-current={selected === i + 1 ? 'page' : 'false'} aria-label={`${i + 1}화 ${x.t} 원고`}>{i + 1}화 {x.t}<small>{snap ? '원작 스냅샷 (수정 불가)' : x.hidden ? '공개 중단' : '발행됨'}</small></Go>
                {!snap && <button type="button" className="btn sm" onClick={() => vm.toggleEpisode(i - (w.parent ? w.forkAt ?? 0 : 0))}>{x.hidden ? '회차 다시 공개' : '회차 공개 중단'}</button>}
              </span>
            )
          })}
          <Go to={`/studio/${id}`} className={selected ? '' : 'on'}>{s.current.no}화 {s.current.title}<small>쓰는 중 · 비공개</small></Go>
        </nav>
        <Editor vm={vm} />
      </div>}
      {chatOpen && <aside className="studio-chat" role="region" aria-label="AI 채팅"><div className="studio-chat-head"><b>AI 채팅</b><button type="button" className="btn sm" onClick={() => setChatOpen(false)}>접기</button></div><p className="small muted studio-chat-intro">사전 조회와 세계관 시뮬레이션, 요청에 따른 사전·플롯 수정과 콘티 구체화 및 반영을 도울 수 있어요. 이 화면은 데모입니다.</p><AiPanel vm={vm} /></aside>}
      </main>
      {!chatOpen && <button type="button" className="studio-chat-toggle btn pri" onClick={() => setChatOpen(true)}>AI 채팅 열기</button>}
      {settingsOpen && <Sheet sid="U19" label="집필 설정" onClose={() => setSettingsOpen(false)}><div className="studio-settings-head"><h2>집필 설정</h2><button type="button" className="btn sm" onClick={() => setSettingsOpen(false)}>닫기</button></div><AutoBox vm={vm} /><NotePanel vm={vm} /></Sheet>}
      {vm.publishing && <PublishEpisodeSheet vm={vm} />}
      {publishSettings && <PublishSettingsSheet work={w} onSave={vm.savePublishSettings} onClose={closeSettings} />}
    </div>
  )
}

/** 사용자가 직접 고치는 영역이라 React가 자식을 관리하지 않도록 DOM으로 채웁니다 (어긋난 문장은 강조). */
const filled = new WeakSet<HTMLElement>()
const mention = (name: string) => {
  const span = document.createElement('span')
  span.className = 'mention'
  span.contentEditable = 'false'
  span.textContent = '@' + name
  return span
}
/** 목업 studio(): 저장된 연결(d.links)은 본문에 멘션으로 보여 줍니다. */
const withMentions = (t: string, links: string[]) => links.reduce<(string | Node)[]>((parts, l) => parts.flatMap((x): (string | Node)[] => typeof x !== 'string' ? [x] : x.split('@' + l).flatMap((y, i) => i ? [mention(l), y] : [y])), [t])
function fillBody(el: HTMLElement, paras: string[], bad: string[], links: string[]) {
  for (const t of paras) {
    const p = document.createElement('p')
    const s = bad.find((x) => t.includes(x))
    if (s) {
      const span = document.createElement('span')
      span.className = 'conflict'
      span.textContent = s
      p.append(...withMentions(t.slice(0, t.indexOf(s)), links), span, ...withMentions(t.slice(t.indexOf(s) + s.length), links))
    } else p.append(...withMentions(t, links))
    el.append(p)
  }
}

function Editor({ vm }: { vm: VM }) {
  const d = vm.draft!
  const ro = vm.readOnly
  const bad = d.check?.issues.map((x) => x.sent) ?? []
  const image = useRef<HTMLInputElement>(null)
  const [mlist, setMlist] = useState<{ left: number; top: number; active: number } | null>(null)
  const [textAi, setTextAi] = useState(false)
  const [selection, setSelection] = useState('')
  const base = vm.studio!.base
  // 목록 항목(인물 → 최근 사건 3개)과 같은 순서의 이름입니다. ↑↓·Enter가 이 순서로 고릅니다.
  const names = [...base.cast.map((c) => c.n), ...base.events.slice(-3).map((x) => x[2])]
  const moveMention = (step: 1 | -1) => setMlist((m) => m && names.length ? { ...m, active: m.active < 0 ? (step > 0 ? 0 : names.length - 1) : (m.active + step + names.length) % names.length } : m)
  // 목업 openMention(): 커서 위치에 인물과 최근 사건 3개를 띄웁니다.
  const openMention = (eb: HTMLElement) => {
    const sel = getSelection()
    if (!sel?.rangeCount) return
    const rr = sel.getRangeAt(0).getBoundingClientRect(), ed = eb.closest('.editor')!, eR = ed.getBoundingClientRect()
    setMlist({ left: Math.max(8, (rr.left || eR.left + 40) - eR.left), top: (rr.bottom || eR.top + 120) - eR.top + ed.scrollTop + 6, active: -1 })
  }
  const pickMention = (name: string) => {
    const s = getSelection(), eb = document.getElementById('eb')
    if (s?.rangeCount) {
      const r = s.getRangeAt(0)
      if (r.startOffset > 0) r.setStart(r.startContainer, r.startOffset - 1)
      r.deleteContents()
      const sp = mention(name)
      r.insertNode(sp)
      r.setStartAfter(sp)
      r.collapse(true)
      s.removeAllRanges()
      s.addRange(r)
    }
    setMlist(null)
    vm.edit({ ...(eb ? { paras: readParas(eb) } : {}), links: d.links.includes(name) ? d.links : [...d.links, name] })
    toast(`‘${name}’ → ${d.no}화에 연결했어요`)
  }
  return (
    <section className="editor">
      <input className="et" id="et" defaultValue={d.title} key={vm.bodyKey + 't'} aria-label="회차 제목" disabled={ro} onInput={(e) => vm.edit({ title: e.currentTarget.value })} />
      <div className="tip">{d.no}화 · @를 입력하면 인물·사건을 연결할 수 있어요</div>
      {d.editingEpisode && !ro ? <div className="revision-note">공개 원고를 복사한 수정 초안이에요. 수정 내용은 ‘수정 공개하기’를 누르기 전까지 공개 원고에 반영되지 않아요.</div>
        : ro ? <div className="revision-note">원작 스냅샷 원고는 읽기 전용이에요. Fork 이후 회차부터 수정할 수 있어요.</div> : null}
      {d.auto && <div className="abanner"><span className="inline-flex items-center gap-1"><SparkIcon size={16} /> AI 자율 연재가 쓴 초안이에요. 읽어 보고 고친 뒤 직접 공개해 주세요.</span></div>}
      {vm.checkStale && <p className="note2" role="status">원고가 변경됐어요. 다시 검사해 주세요.</p>}
      <div className="eb" id="eb" key={vm.bodyKey} contentEditable={!ro} suppressContentEditableWarning spellCheck={false} role="combobox" aria-expanded={!!mlist} aria-controls={mlist ? 'mention-list' : undefined} aria-activedescendant={mlist && mlist.active >= 0 ? `mention-opt-${mlist.active}` : undefined} aria-label="원고 본문"
        data-ph={`여기에 ${d.no}화를 써 보세요. AI 채팅으로 시작할 수도 있어요.`} onInput={(e) => { setMlist(null); vm.edit({ paras: readParas(e.currentTarget) }) }}
        onMouseUp={(e) => { const s = window.getSelection(); if (s && e.currentTarget.contains(s.anchorNode) && e.currentTarget.contains(s.focusNode)) setSelection(s.toString().trim()) }}
        onKeyUp={(e) => { if (e.key === '@') openMention(e.currentTarget); const s = window.getSelection(); if (s && e.currentTarget.contains(s.anchorNode) && e.currentTarget.contains(s.focusNode) && s.toString().trim()) setSelection(s.toString().trim()) }} onKeyDown={(e) => {
          if (!mlist) return
          if (e.key === 'Escape') return setMlist(null)
          // Safari는 조합 확정 Enter를 isComposing=false, keyCode=229로 보낸다
          if (e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return
          if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); moveMention(e.key === 'ArrowDown' ? 1 : -1) }
          else if (e.key === 'Enter' && mlist.active >= 0) { e.preventDefault(); pickMention(names[mlist.active]) }
        }}
        ref={(el) => { if (el && !filled.has(el)) { filled.add(el); fillBody(el, vm.paragraphs, bad, d.links) } }}>
      </div>
      <div className="text-ai"><button type="button" className="btn sm" aria-expanded={textAi} onClick={() => setTextAi(!textAi)}>문장 AI 도구</button>{textAi && <div className="text-ai-panel"><b>문장 AI 채팅</b><p className="small muted">선택한 문장을 수정하거나 새로운 장면을 요청하세요. 화면 예시이며 AI 요청과 원고 반영은 연결되지 않았어요.</p><div className="text-ai-selection">{selection || '선택한 문장이 여기에 표시됩니다.'}</div><label className="field">문장 또는 장면 요청<textarea className="ta" placeholder="수정하거나 작성할 내용을 적어 주세요" /></label><div className="text-ai-modes"><button type="button" className="btn sm" disabled>＋ 문맥</button><button type="button" className="btn sm" disabled>생성</button><button type="button" className="btn sm" disabled>적용</button><button type="button" className="btn sm" disabled>다시 생성</button><button type="button" className="btn sm" disabled>버리기</button></div></div>}</div>
      {mlist && <div className="mlist" id="mention-list" role="listbox" aria-label="연결할 인물·사건" style={{ left: mlist.left, top: mlist.top }}>
        {base.cast.map((c, i) => <button type="button" role="option" id={`mention-opt-${i}`} aria-selected={mlist.active === i} tabIndex={-1} className={mlist.active === i ? 'on' : undefined} key={c.n} onMouseDown={(e) => { e.preventDefault(); pickMention(c.n) }}><i style={{ width: 18, height: 18, borderRadius: '50%', background: c.c, display: 'inline-block' }} />{c.n}<small>인물</small></button>)}
        {base.events.slice(-3).map((x, i) => <button type="button" role="option" id={`mention-opt-${base.cast.length + i}`} aria-selected={mlist.active === base.cast.length + i} tabIndex={-1} className={mlist.active === base.cast.length + i ? 'on' : undefined} key={x[2]} onMouseDown={(e) => { e.preventDefault(); pickMention(x[2]) }}><LocationIcon /> {x[2]}<small>사건</small></button>)}
      </div>}
      <label className="field author-note-editor">작가의 말<textarea className="ta" id="authorNote" key={vm.bodyKey + 'n'} aria-label="작가의 말" placeholder="회차를 읽은 독자에게 전할 말을 적어 주세요" disabled={ro} defaultValue={d.authorNote} onInput={(e) => vm.edit({ authorNote: e.currentTarget.value })} /></label>
      <div className="wordtools"><output id="wordcount" aria-live="polite">{vm.wordCount}</output><div className="acts">
        <button type="button" className="btn sm" disabled={ro} onClick={() => image.current?.click()}>이미지 삽입</button>
        <input ref={image} type="file" accept="image/*" hidden onChange={(e) => {
          const f = e.target.files?.[0]
          if (!f) return
          if (!/^image\//.test(f.type)) return toast('이미지 파일을 골라 주세요')
          const r = new FileReader()
          r.onload = () => { const eb = document.getElementById('eb'); eb?.focus(); document.execCommand('insertImage', false, String(r.result)); toast('이미지 미리보기예요. 저장·발행·내보내기에는 포함되지 않아요') }
          r.onerror = () => toast('이미지를 읽지 못했어요')
          r.readAsDataURL(f)
        }} />
        <button type="button" className="btn sm" onClick={() => vm.download(false)}>이 회차 txt</button>
        <button type="button" className="btn sm" onClick={() => vm.download(true)}>전체 원고 txt</button>
        <button type="button" className="btn sm" onClick={() => toast('EPUB는 회차·메타데이터·이미지를 포함해야 해요. 이 데모에서는 TXT 내보내기만 지원합니다.')}>EPUB(.epub) 내보내기</button>
      </div></div>
      <p className="small muted">이미지는 이 화면에서 임시 삽입만 할 수 있으며 저장·발행·내보내기에 포함되지 않아요. EPUB에는 회차·메타데이터·이미지가 포함되어야 하지만 이 데모는 TXT만 생성해요.</p>
    </section>
  )
}

function AiPanel({ vm }: { vm: VM }) {
  const s = vm.studio!, d = vm.draft!
  return (
    <div className="spanel">
      <div className="chat-welcome"><b>무엇을 함께 구상할까요?</b><p className="small muted">설정과 장면에 대해 질문해 보세요.</p></div>
      <div className="ai-context" aria-label="AI 문맥"><span>현재 회차 · {d.no}화 {d.title}</span><span>세계관 · {s.base.rules.length}개</span><span>인물 · {s.base.cast.length}명</span></div>
      <button type="button" className="btn sm" disabled>＋ 문맥 선택 · 목업</button>
      <label className="field ai-composer">AI에게 요청<textarea className="ta" id="aiPrompt" rows={3} placeholder="AI에게 질문을 입력하세요" value={vm.prompt} onChange={(e) => vm.setPrompt(e.target.value)} /></label>
      <button type="button" className="btn sm" disabled>보내기 · 목업</button>
    </div>
  )
}

/** 목업 autoBox(w): AI 자율 연재 (데모 · 실제 예약·AI 호출 없음) */
function AutoBox({ vm }: { vm: VM }) {
  const A = vm.auto!
  const editing = !!vm.draft!.editingEpisode
  return (
    <div className={`auto ${A.on ? 'on' : ''}`}><div className="ah"><b className="inline-flex items-center gap-1"><SparkIcon size={16} /> AI 자율 연재</b><button type="button" className="sw" role="switch" aria-checked={A.on} aria-label={`AI 자율 연재 ${A.on ? '끄기' : '켜기'}`} id="autoSw" onClick={vm.toggleAuto}><i /></button></div>
      <p className="note2">정식 서비스에서는 AI가 세계관과, 켠 경우 이전 회차 발행 이후 필터를 통과한 공개 댓글·제안만 참고해요. 단순 오류·스토리 오류 제보와 작성자 정보는 AI에 보내지 않아요. 비용은 작품 소유자가 부담해요. 회당·월간 상한과 실제 비용은 미정이며 이 데모는 실제 AI·예약 실행·유해 콘텐츠 필터·권리 확인을 연결하지 않았어요.</p>
      {A.on && <div className="aset"><p className="small">실행 요일·시각 (KST) · 미정 <span className="demo">데모 · 실제 예약 없음</span></p>
        <label className="ck"><input type="checkbox" checked={A.react} onChange={(e) => vm.setAuto('react', e.target.checked)} /> 필터를 통과한 공개 댓글·제안만 참고 (제보·작성자 정보 제외)</label>
        <label className="ck"><input type="checkbox" checked={A.requireReview} onChange={(e) => vm.setAuto('requireReview', e.target.checked)} /> 발행 전에 작가 확인 받기</label>
        <p className="small">상태: {A.status}</p><button type="button" className="btn sm" onClick={vm.pauseAuto}>{A.status === '실행 중' ? '일시 중지' : '다시 시작'}</button>
        <div className="anext">주 1–7회, 하루 최대 1회 · KST 기준. 예정 시각에서 1시간 넘게 늦으면 건너뛰고 알림을 보내요. 이 화면은 예약 실행을 하지 않아요.</div>
        {editing && <p className="small note2">자율 연재는 새 회차 화면에서 실행할 수 있어요.</p>}
        <button type="button" className="btn sm pri" id="autoGen" style={{ width: '100%' }} disabled={editing || vm.autoGenerating || vm.publishBusy} aria-busy={vm.autoGenerating} onClick={vm.autoGen}>{vm.autoGenerating ? '생성 중…' : '지금 한 회차 생성해 보기'} <span className="demo" style={{ borderColor: 'currentColor', color: 'inherit' }}>예시 · 미확정</span></button>
        {A.log.length > 0 && <div className="alog">{A.log.slice(-3).map((l, i) => <span key={i}>{i > 0 && <br />}{l}</span>)}</div>}
      </div>}
    </div>
  )
}

/** 목업 data-*-release el.onchange: React onChange(글자마다)가 아닌 native change(Enter·스핀·칸 벗어남)에 저장하고, 거부되면 칸을 비웁니다. */
function ReleaseInput({ value, label, onCommit }: { value: string; label: string; onCommit: (v: string) => Promise<string | null> }) {
  const ref = useRef<HTMLInputElement>(null)
  const commit = useRef(onCommit)
  commit.current = onCommit
  useLayoutEffect(() => {
    const el = ref.current!
    const on = async () => { if (await commit.current(el.value) === '1 이상의 회차를 입력해 주세요') el.value = '' }
    el.addEventListener('change', on)
    return () => el.removeEventListener('change', on)
  }, [])
  return <label className="field">{label}<input ref={ref} className="inp" type="number" min="1" step="1" defaultValue={value} /></label>
}

/** 목업 studio() tab==='note': U19 설정 노트 */
function NotePanel({ vm }: { vm: VM }) {
  const s = vm.studio!, w = s.work
  const st = w.settings ?? { autoWorld: false, typoAuto: false }
  const [extractNo, setExtractNo] = useState(1)
  const release = !w.parent && !!w.worldIds
  const from = (m: Record<string, number> | undefined, k: string) => { const n = m?.[k]; return n !== undefined && Number.isFinite(n) ? String(n) : '' }
  const releaseInput = (kind: 'rule' | 'event' | 'cast', i: number, value: string, label: string) => (
    <ReleaseInput key={`${w.id}:${kind}:${i}`} value={value} label={label} onCommit={(v) => vm.setRelease(kind, i, v)} />
  )
  return (
    <div className="spanel nt">
      <h4>작품 설정</h4>
      <label className="field"><span><input type="checkbox" checked={st.autoWorld} onChange={(e) => vm.setSetting('autoWorld', e.target.checked)} /> 새 회차 발행 후 세계관 자동 업데이트</span></label>
      <label className="field"><span><input type="checkbox" checked={st.typoAuto} onChange={(e) => vm.setSetting('typoAuto', e.target.checked)} /> 표기 오류 수정안 자동 승인·발행</span></label>
      <label className="field">추출할 발행 회차<select className="inp" id="extractEpisode" value={extractNo} onChange={(e) => setExtractNo(+e.target.value)}>{w.eps.map((ep, i) => <option key={i} value={i + 1}>{i + 1}화 · {ep.t}</option>)}</select></label>
      <button type="button" className="btn sm" onClick={() => vm.extractWorld(extractNo)}>설정 추출 (데모)</button>
      {w.worldCandidate && <div className="note2"><b>검토 대기 · 원고 발췌 예시</b><p>{w.worldCandidate.text}</p><button type="button" className="btn sm" onClick={vm.acceptWorld}>세계관에 반영</button><button type="button" className="btn sm" onClick={vm.discardWorld}>제외</button></div>}
      <Go to={`/studio/${w.id}?view=wiki`} className="btn sm inline-flex items-center gap-1"><BookIcon /> 사전에서 인물·세계관 자세히 관리 →</Go>
      <h4>세계관 규칙 {w.parent ? '(스냅샷)' : ''}</h4><ul>{s.base.rules.map((r, i) => <li key={r}>{r}{release && releaseInput('rule', i, from(w.ruleFrom, r), '독자 공개 시작 회차 (비우면 비공개)')}</li>)}</ul>
      {release && <><h4>사건의 독자 공개</h4>{s.base.events.concat(w.ownEvents ?? []).map((ev, i) => <div key={i}>{releaseInput('event', i, from(w.eventFrom, ev[2]), `${ev[2]} · 공개 시작 회차 (비우면 비공개)`)}</div>)}</>}
      <h4>인물 상태 {w.parent ? `· ${w.forkAt}화 시점에서 복사` : ''}</h4>
      {s.base.cast.map((c, i) => {
        const pc = s.parentCast?.find((x) => x.n === c.n)
        return (
          <div className="pc" key={c.n}><i style={{ background: c.c }} /><div><b>{c.n}</b><span>{c.d}{pc ? ` · 원작: ${pc.st}` : ''}</span></div>
            {release && releaseInput('cast', i, from(w.castFrom, c.n), `${c.n} 독자 공개 시작 회차 (비우면 비공개)`)}
            <select aria-label={`${c.n} 상태`} value={c.st} onChange={(e) => vm.setCastStatus(i, e.target.value)}>{['흔들림', '결심', '엄격', '호기심', '결의', '경계', '여유', '의문', '설움', '근심', '—'].map((o) => <option key={o}>{o}</option>)}</select></div>
        )
      })}
      <p className="note2">{w.parent ? '여기서 바꾼 상태는 이 소설의 스냅샷에만 저장돼요. 원작 값은 회색 글씨로 같이 보여요.' : '원작의 설정이에요. 이미 포크 소설들은 각자의 스냅샷을 쓰기 때문에 영향을 받지 않아요.'}</p>
    </div>
  )
}

/** 목업 pubEpSheet(): U22 회차 공개 */
function PublishEpisodeSheet({ vm }: { vm: VM }) {
  const s = vm.studio!, d = vm.draft!, w = s.work
  const [edited, setTitle] = useState<string | null>(null)
  const title = edited ?? d.title
  const ready = d.paras.length > 0
  const checked = !!d.check && !vm.checkStale
  const clean = checked && !d.check!.issues.length
  const label = d.editingEpisode ? '수정 공개하기' : '공개하기'
  return (
    <Sheet sid="U22" label={`${d.no}화 ${label}`} onClose={vm.closePublish}>
      <div className="sh-h"><h3>{d.no}화 {label}</h3><button type="button" className="x" aria-label="닫기" disabled={vm.publishBusy} onClick={vm.closePublish}>✕</button></div>
      <label className="field">회차 제목<input className="inp" id="pubt" value={title} disabled={vm.publishBusy} onChange={(e) => setTitle(e.target.value)} /></label>
      <div className="list" style={{ borderRadius: 16 }}>
        <div className="rp"><div className="top"><b>소설</b><span className={`chip ${ready ? 'ok' : 'wait'}`}>{ready ? d.paras.length + '문단' : '비어 있음'}</span></div></div>
        <div className="rp">
          <div className="top"><b>설정 검사</b><span className={`chip ${clean ? 'ok' : 'wait'}`}>{vm.checkStale ? '재검사 필요' : !checked ? '선택 사항' : clean ? '통과' : d.check!.issues.length + '곳 확인 필요'}</span></div>
          {vm.checkStale && <p className="note2" role="status">원고가 변경됐어요. 다시 검사해 주세요.</p>}
        </div>
        <div className="rp"><div className="top"><b>공개 대상</b><span className="chip ok">{w.private ? '작품 비공개 · 나만 보기' : w.parent ? '포크 · 원작 링크 표시' : '모두'}</span></div></div>
      </div>
      {!ready ? <div className="policy">소설을 먼저 써 주세요.</div> : !clean ? <div className="note2">설정 검사는 선택 사항이에요. 확인하지 않아도 공개할 수 있어요.</div> : <div className="note">발행 후 공개 범위는 작품 설정을 따릅니다. 원작은 바뀌지 않아요.</div>}
      <div className="rowend">
        <button type="button" className="btn" disabled={vm.publishBusy} onClick={vm.closePublish}>취소</button>
        {ready && !clean && <button type="button" className="btn" disabled={vm.publishBusy} onClick={async () => { if (await vm.check()) vm.closePublish() }}>설정 검사 하기</button>}
        {/* 제목을 따로 고치지 않았으면 저장 큐 이후의 최신 초안 제목을 사용합니다. */}
        <button type="button" className="btn pri" id="doPub" disabled={!ready || vm.publishBusy} aria-busy={vm.publishBusy} onClick={() => vm.publish(edited ?? '')}>{vm.publishBusy ? '공개 중…' : label}</button>
      </div>
      {vm.publishBusy && <p role="status">공개 요청을 처리하고 있어요.</p>}
    </Sheet>
  )
}
