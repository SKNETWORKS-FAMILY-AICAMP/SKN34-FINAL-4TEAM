import { useState } from 'react'
import { Go } from '../../../shared/Go'
import { paginate } from '../../../shared/paginate'
import { Pager } from '../../../shared/Pager'
import { SkeletonCards } from '../../../shared/Skeleton'
import { useMyWorldCover, useMyWorlds } from '../viewmodel/useMyWorlds'
import './server-writing.css'

/** 세계관 카드의 3:4 표지 썸네일. 올린 표지가 있으면 그 표지, 없으면 기본 표지다. */
function Cover({ id, hasCover }: { id: string; hasCover: boolean }) {
  const src = useMyWorldCover(id, hasCover)
  return <div className="th">{src && <img className="cimg" src={src} alt="" />}</div>
}

/** 서재의 '내가 만드는 세계관' 탭. 집필 중인 작품과 같은 가로 카드이고 `.server-writing` 스타일을 함께 쓴다. 공개 범위 칩은 세계관 작업실 머리의 칩과 같은 말('공개'·'비공개')이고, 값이 없으면 비공개다. */
export function MyWorlds() {
  const vm = useMyWorlds()
  const [page, setPage] = useState(1)
  const view = paginate(vm.worlds, page)
  return <>
    <section className="server-writing" aria-label="내가 만드는 세계관" aria-busy={vm.loading}>
      <div className="sec-h"><h2>내가 만드는 세계관</h2><Go to="/worldstudio" className="btn sm pri">+ 새 세계관</Go></div>
      {vm.error ? <div className="server-writing-error"><p role="alert">세계관을 불러오지 못했어요.</p><button type="button" className="btn sm" onClick={vm.reload}>다시 시도</button></div>
        : vm.loading ? <div className="list"><SkeletonCards count={3} label="세계관을 불러오고 있어요…" /></div>
        : !vm.worlds.length ? <div className="note2"><p>아직 만든 세계관이 없어요.</p><Go to="/worldstudio" className="btn sm pri">세계관 만들기</Go></div>
        : <>
          <div className="list">{view.items.map(world => <article className="li rowlink" key={world.id}>
            <Cover id={world.id} hasCover={!!world.hasCover} />
            <div className="server-writing-content"><h3><Go to={`/worldstudio/${world.id}`} className="li-link">{world.name}</Go></h3>
              <div className="m server-tags"><span className={world.visibility === 'public' ? 'chip ok' : 'chip'}>{world.visibility === 'public' ? '공개' : '비공개'}</span>설정 {world.cardCount ?? world.settings.length}개</div>
            </div>
          </article>)}</div>
          <Pager page={view.page} pages={view.pages} onPage={setPage} />
        </>}
    </section>
    {/* 작품 탭의 '새로 시작하기'와 같은 마크업이다. 목록을 못 불러와도 시작할 수 있게 목록 상태와 따로 둔다. */}
    <div className="sec"><div className="sec-h"><h2>새로 시작하기</h2></div><div className="newbox">
      <Go to="/worldstudio" className="newc"><b>＋ 새 세계관 만들기</b><span>비공개 세계관을 만들고 설정부터 채워요</span></Go>
      <Go to="/worlds" className="newc"><b>✎ 공개 세계관 둘러보기</b><span>다른 작가의 공개 세계관을 살펴봐요 (파생은 준비 중)</span></Go>
    </div></div>
  </>
}
