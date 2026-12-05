import { useState } from 'react'
import { Pager } from '../../../shared/Pager'
import { useMultiFeedback } from '../viewmodel/useCommentFeedback'
import './FeedbackDirections.css'

const labels: Record<string, string> = {plot:'전개',logic:'개연성',character:'인물·관계',style:'문체',
  typo:'오탈자',schedule:'연재·분량',overall_work:'작품 전반',other:'기타'}

export function FeedbackDirections({workId, episodes}: {workId:string; episodes: ReadonlyArray<{number:number;title:string}>}) {
  const [episode,setEpisode] = useState<number|null>(null)
  const [filter,setFilter] = useState<{aspect:string;direction:'positive'|'negative'}|null>(null)
  const [offset,setOffset] = useState(0)
  const {data,isLoading,isError,retry} = useMultiFeedback(workId,episode,filter?.aspect ?? null,filter?.direction ?? null,offset)
  const max = Math.max(1,...(data?.counts.flatMap(c=>[c.negative,c.positive]) ?? []))
  return <section className="sec" data-tour="manage-feedback-comments" aria-labelledby="feedback-directions">
    <div className="sec-h"><h3 id="feedback-directions">댓글 피드백</h3>
      <select aria-label="분석할 회차" value={episode ?? ''} onChange={e=>{
        setEpisode(e.target.value ? Number(e.target.value) : null); setFilter(null); setOffset(0)
      }}><option value="">작품 전체</option>{episodes.map(e=><option key={e.number} value={e.number}>{e.number}화 · {e.title}</option>)}</select></div>
    {isLoading && <p role="status">분석 결과를 불러오는 중이에요.</p>}
    {isError && <p role="alert">분석 결과를 불러오지 못했어요. <button onClick={retry}>다시 시도</button></p>}
    {data && <>
      <p>피드백 댓글 {data.feedback}건 · 분석 완료 {data.completed}건 · 대기 {data.pending}건 · 실패 {data.failed}건</p>
      <div className="feedback-distribution"><div className="feedback-axis"><span>부정</span><span>평가 항목</span><span>긍정</span></div>
      {Object.entries(labels).map(([aspect,label])=>{
        const count=data.counts.find(c=>c.aspect===aspect)
        const bar=(direction:'positive'|'negative')=>{
          const n=count?.[direction] ?? 0
          return <button className={'feedback-bar '+direction} disabled={!n} aria-pressed={filter?.aspect===aspect && filter.direction===direction}
            aria-label={label+' '+(direction==='positive'?'긍정':'부정')+' '+n+'건'} onClick={()=>{setFilter({aspect,direction});setOffset(0)}}>
            <i aria-hidden="true" style={{width:(n/max*78)+'%'}}/><span>{n}</span></button>
        }
        return <div className="feedback-axis" key={aspect}>{bar('negative')}<span>{label}</span>{bar('positive')}</div>
      })}</div>
      <p className="muted small">항목 미분류 {data.unclassified}댓글 · 방향 미확정 {data.counts.reduce((n,c)=>n+c.uncertain,0)}항목 · 이전 방식 피드백 {data.legacy}댓글</p>
      <h4>{filter ? labels[filter.aspect]+' · '+(filter.direction==='positive'?'긍정':'부정') : '전체 피드백'} {data.total}건</h4>
      {filter && <button onClick={()=>{setFilter(null);setOffset(0)}}>전체 댓글 보기</button>}
      {data.items.length===0 && <p>표시할 피드백 댓글이 없어요.</p>}
      {data.items.map(item=><article className="cm" key={item.id}><small>{item.episodeNumber}화</small><div className="cbody">{item.body}</div></article>)}
      <Pager page={offset/20+1} pages={Math.ceil(data.total/20)} onPage={page=>setOffset((page-1)*20)}/>
    </>}
  </section>
}
