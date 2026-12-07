import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'

import { HOME_CHIP_ALL } from '../../../../domain/entities/genre'
import { avatarOf, epsOf, type Work } from '../../../../domain/entities/work'
import { Cov, CoverOf, Tags } from '../../../shared/art'
import { ago, asOf, kfmt } from '../../../shared/format'
import { Go } from '../../../shared/Go'
import { Eye, Like } from '../../../shared/icons'
import { SkeletonCards } from '../../../shared/Skeleton'
import { Footer, Gnb } from '../../../shared/shell/Gnb'
import { useDocumentTitle } from '../../../shared/useDocumentTitle'
import { useHeroViewModel, useHomeCatalog, useHomeContinue, useHomeLine, useHomeSeen, useHomeViewModel } from '../viewmodel/useHomeViewModel'

const Chev = ({ d }: { d: string }) => <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d={d} fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" /></svg>
const LEFT = 'M15 5l-7 7 7 7'
const RIGHT = 'M9 5l7 7-7 7'
/** 위치 점은 현재 위치 주변 이만큼만 그린다. 소설 수만큼 늘리면 44px 터치 대상이 좁은 화면(360px 폭에 5개까지)에서 줄어들거나 넘친다. */
const DOTS = 5
const shortTitle = (w: Work) => w.title.split(': ').pop()
/** 방금 업데이트 줄의 오른쪽 문구. 서버 작품은 서버가 준 업데이트 시각이 있을 때(server)만 상대 시각을 보이고, 없으면 회차만 알립니다. */
const freshLabel = (w: Work, server: boolean) => w.canonical ? `${server ? `${ago(w.upd)} · ` : ''}${epsOf(w).length}화` : ago(w.upd)

/** 포커스·수동 조작 후에는 재생을 명시해야 하며, 동작 줄이기에서는 타이머를 만들지 않습니다. 정지·재생 토글은 마우스로 누르면 click보다 focus가 먼저 오므로 그 포커스는 정지로 치지 않습니다(치면 눌러도 도로 풀립니다). */
export function Hero({ works, hero, stepHero, setHero }: { works: Work[]; hero: number; stepHero: (d: number) => void; setHero: (i: number) => void }) {
  const track = useRef<HTMLDivElement>(null)
  const toggle = useRef<HTMLButtonElement>(null)
  const [resize, setResize] = useState(0)
  const [visible, setVisible] = useState(1)
  const [paused, setPaused] = useState(false)
  const [hovered, setHovered] = useState(false)
  const [reducedMotion, setReducedMotion] = useState(() => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false)
  const N = works.length
  useLayoutEffect(() => {
    const tr = track.current
    if (!tr?.children[0]) return
    const wdt = tr.children[0].getBoundingClientRect().width + 14
    const vis = Math.max(1, Math.floor(((tr.parentElement?.clientWidth ?? 0) + 14) / wdt))
    setVisible(vis)
    const max = Math.max(0, N - vis)
    if (hero > max) return setHero(0)
    if (hero < 0) return setHero(max)
    tr.style.transform = `translateX(${-hero * wdt}px)`
  }, [hero, resize, N, setHero])
  useEffect(() => {
    const media = window.matchMedia?.('(prefers-reduced-motion: reduce)')
    if (!media) return
    const update = () => {
      setReducedMotion(media.matches)
      if (media.matches) setPaused(true)
    }
    update()
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [])
  useEffect(() => {
    const r = () => setResize((x) => x + 1)
    addEventListener('resize', r)
    return () => removeEventListener('resize', r)
  }, [])
  useEffect(() => {
    if (reducedMotion || paused || hovered || N <= visible) return
    const timer = setInterval(() => { if (!document.querySelector('[role=dialog]')) stepHero(1) }, 4500)
    return () => clearInterval(timer)
  }, [reducedMotion, paused, hovered, N, visible, stepHero])
  const shown = Math.min(Math.max(hero, 0), Math.max(0, N - visible))
  const positions = Math.max(1, N - visible + 1)
  // 현재 위치가 가운데 오도록 점의 범위를 잡고 양 끝에서는 붙인다. 전체 위치는 위의 'n / N'이 알린다.
  const firstDot = Math.max(0, Math.min(shown - Math.floor(DOTS / 2), positions - DOTS))
  // 자동 넘김이 없는 상태(동작 줄이기·한 화면에 다 보임)는 멈춤이라 토글을 잠그고 '재생'으로 둔다.
  const locked = reducedMotion || N <= visible
  const playing = !paused && !locked
  const move = (i: number) => { setPaused(true); setHero(i) }
  if (!N) return null
  return (
    <section className="hero" aria-labelledby="hero-heading" aria-roledescription="캐러셀"
      onFocusCapture={(e) => { if (e.target !== toggle.current) setPaused(true) }} onMouseEnter={() => setHovered(true)} onMouseLeave={() => setHovered(false)}>
      <h2 id="hero-heading" className="sr-only">추천 소설</h2>
      <span className="cnt" id="cnt" aria-live="off">{shown + 1} / {N}</span>
      <div className="vp">
        <div className="track" id="track" ref={track}>
          {works.map((w, i) => {
            const active = i >= shown && i < shown + visible
            // 배경은 표지와 같은 이미지를 흐리게 깐다(표지가 없으면 기본 표지). 테마 그림·색은 표지와 어긋나 쓰지 않는다.
            return <Go key={w.id} to={`/work/${w.id}`} className="slide"
              inert={!active} aria-hidden={!active} tabIndex={active ? undefined : -1}>
              <div className="bgart"><CoverOf w={w} original /></div>
              <div className="tg"><Tags w={w} /></div>
              <div className="cv"><CoverOf w={w} original /></div>
              <h3>{w.hero?.[0] || w.title}<br />{w.hero?.[1]}</h3>
              <p>&lt;{w.title}&gt; {w.author}</p>
            </Go>
          })}
        </div>
      </div>
      <div className="hero-controls">
        <button type="button" className="hero-step" aria-label="이전 소설" onClick={() => move(hero - 1)}><Chev d={LEFT} /></button>
        <div className="dots" id="dots">{works.slice(firstDot, Math.min(positions, firstDot + DOTS)).map((w, j) => {
          const i = firstDot + j
          return <button type="button" key={w.id} aria-label={`${i + 1}번째 소설 보기`} aria-pressed={i === shown} onClick={() => move(i)}><i className={i === shown ? 'on' : ''} /></button>
        })}</div>
        <button type="button" className="hero-step" aria-label="다음 소설" onClick={() => move(hero + 1)}><Chev d={RIGHT} /></button>
      </div>
      <div className="hero-rotation">
        <button ref={toggle} type="button" className="btn sm" aria-label={playing ? '자동 넘김 일시 정지' : '자동 넘김 재생'} disabled={locked} onClick={() => setPaused(!paused)}>{playing ? '일시 정지' : '재생'}</button>
        {reducedMotion && <small>동작 줄이기 설정으로 자동 넘김이 꺼져 있어요.</small>}
      </div>
    </section>
  )
}

/** 캐러셀 위치는 이 컴포넌트만 구독한다. 자동 넘김(4.5초마다)이 홈의 다른 구역까지 다시 그리지 않는다. */
function HomeHero({ works }: { works: Work[] }) {
  return <Hero works={works} {...useHeroViewModel()} />
}

/** 홈 한 줄의 조회 실패 안내. 그 자리에서 다시 불러오며, 다시 묻는 동안 이미 보인 구역은 그대로 둔다(추천 소설 `RecSection`과 같은 모양). */
const LineFailed = ({ message, retry }: { message: string; retry: () => void }) => (
  <div className="muted small"><p role="alert">{message}</p><button type="button" className="btn sm" onClick={retry}>다시 불러오기</button></div>
)

/** 순위 목록 상태: 서버 실패는 빈 목록으로 숨기지 않고 다시 불러오게 하며, 집계 결과가 없으면 빈 상태 문구와 갈 곳 하나를 보입니다. */
function RankState({ failed, failure = '순위를 불러오지 못했어요.', retry, list, empty, emptyAction, children }: { failed: boolean; failure?: string; retry: () => void; list: Work[]; empty: string; emptyAction?: ReactNode; children: ReactNode }) {
  if (failed) return <LineFailed message={failure} retry={retry} />
  return list.length ? children : <p className="muted small">{empty}{emptyAction}</p>
}

function Top10({ list, parents, failed, retry, ranked, computedAt }: { list: Work[]; parents: Record<string, string>; failed: boolean; retry: () => void; ranked: boolean; computedAt: Date | null }) {
  return (
    <aside className="t10" aria-label={ranked ? '실시간 인기 TOP10' : '공개 소설 목록'}>
      <div className="t10h"><h2>{ranked ? '실시간 인기' : '공개 소설'}</h2>{ranked && <span className="live" title="최근 24시간 조회 수 순">24시간 조회</span>}<Go to="/rank" className="more">더보기 ›</Go></div>
      {computedAt && <p className="t10f">{asOf(computedAt)}</p>}
      <RankState failed={failed} retry={retry} list={list} empty={ranked ? '최근 24시간 동안 조회된 소설이 아직 없어요.' : '아직 공개된 소설이 없어요.'}>
        <ol>
          {list.map((w, i) => (
            <li key={w.id}>
              <Go to={`/work/${w.id}`}>
                <span className={`n ${ranked && i < 3 ? 'md md' + (i + 1) : ''}`}>{i + 1}</span>
                <span className="tx">
                  <b>{w.parent && <i className="ift">포크</i>}{w.parent ? shortTitle(w) : w.title}</b>
                  <small>{w.author}{w.parent && ` · ${parents[w.id] || w.parentTitle || '원작'} ${w.forkAt}화에서`}</small>
                </span>
              </Go>
            </li>
          ))}
        </ol>
      </RankState>
    </aside>
  )
}

const BookCard = ({ w, label, sub, source }: { w: Work; label?: string; sub?: string; source?: { title: string; episode: number } }) => (
  <Go to={`/work/${w.id}`} className="bk prox"><Cov w={w} likes /><h3 className="hk">{label || w.title}</h3>{sub && <small>{sub}</small>}{source && <small className="fork-source">{source.title} · {source.episode}화에서 분기</small>}</Go>
)

/** 목업 home(): U01 홈 · U02 필터 결과. 칩과 제목은 바로 보이고, 구획은 각자 필요한 조회만 기다린다. */
export function HomePage() {
  const vm = useHomeViewModel()
  useDocumentTitle('원작을 나만의 이야기로')
  return (
    <>
      <Gnb on="home" />
      <main className="wrap" id="main" tabIndex={-1}>
        {/* main#main은 본문 랜드마크이고 #home은 기존 CSS·테스트 선택자를 유지하는 래퍼입니다. */}
        <div id="home">
          <h1 className="sr-only">STORYFORK</h1>
          <div className="chips" role="group" aria-label="소설 필터">
            {vm.chips.map((c) => <button type="button" key={c} className={vm.chip === c ? 'on' : ''} aria-pressed={vm.chip === c} onClick={() => vm.selectChip(c)}>{c}</button>)}
          </div>
          {vm.chipsFailed && <LineFailed message="장르 칩을 불러오지 못했어요." retry={vm.retryChips} />}
          {vm.chip !== HOME_CHIP_ALL && (vm.filter || vm.filterLoading || vm.filterFailed) ? (
            <FilterSection chip={vm.chip} works={vm.filter?.works} sources={vm.filter?.forkSources} loading={vm.filterLoading} failed={vm.filterFailed} retry={vm.retryFilter} />
          ) : <RecommendHome markSeen={vm.markSeen} />}
        </div>
      </main>
      <Footer />
    </>
  )
}

function FilterSection({ chip, works, sources, loading, failed, retry }: { chip: string; works?: Work[]; sources?: Record<string, { title: string; episode: number }>; loading: boolean; failed: boolean; retry: () => void }) {
  if (failed) return <LineFailed message="소설을 불러오지 못했어요." retry={retry} />
  if (loading || works === undefined) return (
    <section className="sec">
      <div className="sec-h"><h2>{chip}</h2></div>
      <div className="grid6"><SkeletonCards count={6} label="소설을 불러오고 있어요" /></div>
    </section>
  )
  return (
    <section className="sec">
      <div className="sec-h"><h2>{chip}</h2><span className="muted small">{works.length}편</span></div>
      <div className="grid6">
        {works.length ? works.map((w) => <BookCard key={w.id} w={w} label={shortTitle(w)} sub={[w.author, w.genre].filter(Boolean).join(' · ')} source={sources?.[w.id]} />) : <p className="muted" style={{ gridColumn: '1 / -1' }}>아직 소설이 없어요. <Go to="/rank" className="server-link">소설 둘러보기</Go></p>}
      </div>
    </section>
  )
}

/** 추천 칩의 구획. 순위 줄은 순위만, 목록이 필요한 줄은 목록만 기다린다. */
function RecommendHome({ markSeen }: { markSeen: (id: string) => void }) {
  const catalog = useHomeCatalog()
  const fork = useHomeLine('fork')
  const seen = useHomeSeen()
  const top10 = useHomeLine('top10')
  const rising = useHomeLine('rising')
  const fresh = useHomeLine('fresh')
  const weekly = useHomeLine('weekly')
  const cont = useHomeContinue()
  const shelf = useRef<HTMLDivElement>(null)
  const scrollShelf = (d: number) => shelf.current?.scrollBy({ left: d * shelf.current.clientWidth * 0.8, behavior: window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' })
  const resume = cont.data
  return (
    <>
      {resume && (() => {
        const eps = epsOf(resume.work)
        return (
          <Go to={`/read/${resume.work.id}/${resume.episode}`} className="cont">
            <div className="th"><CoverOf w={resume.work} /></div>
            <div><h2>▶ 이어 읽기</h2><b>{resume.work.title} · {resume.episode}화 {eps[resume.episode - 1].t}</b><div className="bar"><i style={{ width: `${resume.episode / eps.length * 100}%` }} /></div></div>
            <span className="go">{resume.episode}화 이어 읽기</span>
          </Go>
        )
      })()}
      {cont.isError && <LineFailed message="이어 읽기를 불러오지 못했어요." retry={cont.retry} />}
      {(fork.data || fork.isError) && (
        <section className="sec" style={{ marginTop: 28 }}>
          <div className="sec-h"><h2>다르게 이어진 포크 소설</h2><span className="muted small">원작의 한 회차에서 포크됐어요</span><Go to="/rank?t=if" className="more">전체 보기 ›</Go></div>
          <div className="rings">
            <Go to="/rank?t=orig" className="ring add"><div className="o">＋</div><b>나도 쓰기</b><small>원작을 골라 포크하기</small></Go>
            {(fork.data?.items ?? []).map((w) => (
              <Go key={w.id} to={`/work/${w.id}`} className={`ring ${seen.data?.[w.id] ? 'seen' : ''} prox`} onClick={() => markSeen(w.id)}>
                <div className="o"><span><CoverOf w={w} /></span></div>
                <b>{w.title.split(': ')[1] || w.title}</b><small>{w.author}{!w.canonical && ` · ${ago(w.upd)}`}</small>
              </Go>
            ))}
          </div>
          {(fork.data?.failed || fork.isError) && <LineFailed message="포크 소설을 불러오지 못했어요." retry={fork.retry} />}
          {seen.isError && <LineFailed message="본 포크를 불러오지 못했어요." retry={seen.retry} />}
        </section>
      )}
      {!fork.data && !fork.isError && (
        <section className="sec" style={{ marginTop: 28 }}>
          <div className="sec-h"><h2>다르게 이어진 포크 소설</h2><span className="muted small">원작의 한 회차에서 포크됐어요</span><Go to="/rank?t=if" className="more">전체 보기 ›</Go></div>
          <div className="rings"><SkeletonCards count={3} label="포크 소설을 불러오고 있어요" /></div>
        </section>
      )}
      <div className="herow">
        {catalog.data && !catalog.data.empty && <HomeHero works={catalog.data.originals} />}
        {catalog.data?.empty && <div role="status" className="panel"><p>아직 공개된 소설이 없어요.</p><Go to="/rank" className="btn sm">소설 둘러보기</Go></div>}
        {catalog.isError && !catalog.data && <LineFailed message="소설 목록을 불러오지 못했어요." retry={catalog.retry} />}
        {top10.data && <Top10 list={top10.data.items} parents={top10.data.parents} failed={top10.data.failed} retry={top10.retry} ranked={top10.data.ranked} computedAt={top10.data.failed ? null : top10.data.computedAt} />}
        {top10.isError && !top10.data && <LineFailed message="순위를 불러오지 못했어요." retry={top10.retry} />}
      </div>
      <section className="sec">
        <div className="tri">
          <LineBlock line={rising.data} error={rising.isError && !rising.data} retry={rising.retry} title={(line) => line.ranked ? '24시간 인기 급상승' : '이야기의 시작, 원작 소설'} empty={(line) => line.ranked ? '최근 24시간 동안 조회가 늘어난 소설이 아직 없어요.' : '아직 공개된 원작이 없어요.'}>
            {(line) => line.items.map((w, i) => (
              <Go key={w.id} to={`/work/${w.id}`} className="rk"><span className={`n ${line.ranked && i < 3 ? 'top' : ''}`}>{line.ranked ? ['1st', '2nd', '3rd'][i] || i + 1 + 'th' : i + 1}</span><span className="th"><CoverOf w={w} /></span><b>{w.title}</b>{(line.ranked || w.statisticsSupported !== false) && <em className="inline-flex items-center gap-1"><Eye />{kfmt(w.views)}</em>}</Go>
            ))}
          </LineBlock>
          <LineBlock line={fresh.data} error={fresh.isError && !fresh.data} retry={fresh.retry} failure="업데이트 소식을 불러오지 못했어요." title={(line) => line.server ? '방금 업데이트' : '함께 읽을 소설'} empty={() => '아직 업데이트된 소설이 없어요.'}>
            {(line) => line.items.map((w) => (
              <Go key={w.id} to={`/work/${w.id}`} className="rk" style={{ gridTemplateColumns: '38px minmax(0,1fr) auto' }}><span className="th"><CoverOf w={w} /></span><b>{w.title}</b><em>{freshLabel(w, line.server)}</em></Go>
            ))}
          </LineBlock>
        </div>
      </section>
      {(catalog.data || catalog.isLoading || (catalog.isError && !catalog.data)) && (
        <section className="sec">
          <div className="sec-h"><h2>오늘, 스토리포크의 발견</h2></div>
          {catalog.isLoading ? <div className="shelf"><div className="row"><SkeletonCards count={5} label="소설을 불러오고 있어요" /></div></div>
          : catalog.isError && !catalog.data ? <LineFailed message="소설 목록을 불러오지 못했어요." retry={catalog.retry} /> : (
            <div className="shelf">
              <button type="button" className="arr l" aria-label="이전" onClick={() => scrollShelf(-1)}><Chev d={LEFT} /></button>
              <div className="row" id="shelf" ref={shelf}>
                {catalog.data?.discover.map((w) => {
                  const label = w.hook?.trim() || w.dir?.trim()
                  return <BookCard key={w.id} w={w} label={label} sub={label ? shortTitle(w) : undefined} />
                })}
              </div>
              <button type="button" className="arr r" aria-label="다음" onClick={() => scrollShelf(1)}><Chev d={RIGHT} /></button>
            </div>
          )}
        </section>
      )}
      <section className="sec">
        <LineBlock line={weekly.data} error={weekly.isError && !weekly.data} retry={weekly.retry} failure="이번 주 인기 소설을 불러오지 못했어요." title={(line) => line.server ? '이번 주 인기 무료 소설' : '원작부터 읽어 보세요'} empty={(line) => line.server ? '이번 주에 좋아요를 받은 소설이 아직 없어요.' : '아직 공개된 원작이 없어요.'} headingRow>
          {(line) => (
            <div className="wk">{line.items.map((w) => (
              <Go key={w.id} to={`/work/${w.id}`} className="wc prox">
                <div>
                  <div className="tgs"><Tags w={w} /></div>
                  <h3>{w.title}</h3><p>{w.summary}</p>
                  <div className="ft"><i style={{ background: avatarOf(w.author) }} />{w.author}{w.statisticsSupported !== false && <span className="inline-flex items-center gap-1"><Eye />{kfmt(w.views)} · <Like />{kfmt(w.likes)}</span>}</div>
                </div>
                <Cov w={w} />
              </Go>
            ))}</div>
          )}
        </LineBlock>
      </section>
    </>
  )
}

type HomeLine = { items: Work[]; failed: boolean; server: boolean; ranked: boolean }
function LineBlock<T extends HomeLine>({ line, error, retry, failure, title, empty, headingRow, children }: { line: T | undefined; error: boolean; retry: () => void; failure?: string; title: (line: T) => string; empty: (line: T) => string; headingRow?: boolean; children: (line: T) => ReactNode }) {
  if (!line && !error) return null
  if (!line) return <div><LineFailed message={failure ?? '순위를 불러오지 못했어요.'} retry={retry} /></div>
  const head = headingRow ? <div className="sec-h"><h2>{title(line)}</h2></div> : <h2>{title(line)}</h2>
  return <div>{head}<RankState failed={line.failed} failure={failure} retry={retry} list={line.items} empty={empty(line)} emptyAction={<Go to="/rank" className="btn sm more">소설 둘러보기</Go>}>{children(line)}</RankState></div>
}
