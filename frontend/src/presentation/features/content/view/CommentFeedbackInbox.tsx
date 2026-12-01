import { useState } from 'react'
import { Pager } from '../../../shared/Pager'
import { useCommentFeedback, useCommentFeedbackCounts } from '../viewmodel/useCommentFeedback'

const size = 20
const aspects = {
  plot: '전개', logic: '설정·개연성', character: '인물·관계', style: '문체·가독성',
  typo: '오탈자·표기', schedule: '연재·분량', overall_work: '작품 전반', other: '기타',
}

function AspectCounts({ workId, episode }: { workId: string; episode: number | null }) {
  const { data, isLoading, isError, retry } = useCommentFeedbackCounts(workId, episode)
  const title = episode === null ? '작품 전체 대표 항목' : `${episode}화 대표 항목`
  const totals = new Map<string, number>()
  for (const row of data ?? []) {
    if (!row.isFeedback) continue
    const key = row.primaryAspect && Object.hasOwn(aspects, row.primaryAspect) ? row.primaryAspect : 'unclassified'
    totals.set(key, (totals.get(key) ?? 0) + row.count)
  }
  return <section aria-label={title}>
    <h4>{title}</h4>
    {isLoading && <p role="status">항목 집계를 불러오는 중이에요.</p>}
    {isError && <p role="alert">항목 집계를 불러오지 못했어요. <button className="btn sm" onClick={retry}>다시 시도</button></p>}
    {data && (totals.size === 0 ? <p>집계된 피드백이 없어요.</p> : <>
      <ul className="feedback-aspect-counts">{Object.entries(aspects).map(([key, name]) =>
        <li key={key}>{name} {totals.get(key) ?? 0}건</li>)}</ul>
      {totals.has('unclassified') && <p>대표 항목 미분류 {totals.get('unclassified')}건</p>}
    </>)}
  </section>
}

export function CommentFeedbackInbox({ workId, episodes }: {
  workId: string
  episodes: ReadonlyArray<{ number: number; title: string }>
}) {
  const [open, setOpen] = useState<number | null>(() => episodes.length === 1 ? episodes[0].number : null)
  return <section className="sec" data-tour="manage-feedback-comments" aria-labelledby="comment-feedback-h" style={{ marginTop: 0, marginBottom: 18 }}>
    <div className="sec-h">
      <h3 id="comment-feedback-h">댓글 피드백</h3>
      <span className="muted small">AI가 피드백으로 분류한 독자 댓글</span>
    </div>
    {episodes.length > 0 && <AspectCounts workId={workId} episode={null} />}
    {episodes.length === 0 ? <p>공개된 회차가 없어요.</p> : <ol className="tcard eps ep-list feedback-episode-list">
      {episodes.map(e => <li key={e.number}>
        <button type="button" className="ep feedback-episode-toggle" aria-expanded={open === e.number}
          aria-label={`${e.number}화 ${e.title} 댓글 피드백 ${open === e.number ? '접기' : '보기'}`}
          onClick={() => setOpen(open === e.number ? null : e.number)}>
          <span className="no">{e.number}</span>
          <span><b>{e.title}</b><span className="d">{e.number}화</span></span>
          <span aria-hidden="true">{open === e.number ? '접기 ▴' : '보기 ▾'}</span>
        </button>
        {open === e.number && <EpisodeFeedback key={e.number} workId={workId} episode={e.number} />}
      </li>)}
    </ol>}
  </section>
}

function analysisNote(pending = 0, failed = 0) {
  return [pending > 0 ? `분석 대기 ${pending}건` : '', failed > 0 ? `분석 실패 ${failed}건` : ''].filter(Boolean).join(' · ')
}

function EpisodeFeedback({ workId, episode }: { workId: string; episode: number }) {
  const [offset, setOffset] = useState(0)
  const result = useCommentFeedback(workId, episode, offset, size)
  const data = result.data
  const note = data ? analysisNote(data.pending, data.failed) : ''
  return <div className="feedback-episode-comments">
    <AspectCounts workId={workId} episode={episode} />
    {result.isLoading && <p role="status">댓글을 불러오는 중이에요.</p>}
    {result.isError && <p role="alert">댓글을 불러오지 못했어요. <button className="btn sm" onClick={result.retry}>다시 시도</button></p>}
    {data && <>
      {note && <p className="muted small" role="status">{note}</p>}
      {data.total === 0
        ? <p role="status">이 회차에는 피드백으로 분류된 댓글이 없어요.</p>
        : <>
          <p>댓글 피드백 {data.total}건</p>
          {data.items.map(item => <article className="cm" key={item.id}><div className="cbody">{item.body}</div></article>)}
          <Pager page={offset / size + 1} pages={Math.ceil(data.total / size)} onPage={page => setOffset((page - 1) * size)} />
        </>}
    </>}
  </div>
}
