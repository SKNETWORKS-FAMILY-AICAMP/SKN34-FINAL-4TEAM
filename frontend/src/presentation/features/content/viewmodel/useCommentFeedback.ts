import { appContainer } from '../../../../app/appContainer'
import { useAsyncData } from '../../../shared/useAsyncData'

export function useCommentFeedbackCounts(workId: string, episode: number | null) {
  const load = appContainer.resolve('commentFeedbackCounts')
  return useAsyncData(signal => load(workId, episode, signal), [load, workId, episode])
}

/** 댓글 피드백 한 쪽. offset은 조회 범위가 아니라 같은 회차의 쪽 이동이라 refresh로 넘긴다. */
export function useCommentFeedback(workId: string, episode: number, offset: number, size: number) {
  const load = appContainer.resolve('commentFeedback')
  return useAsyncData(
    signal => load(workId, episode, offset, size, signal),
    [load, workId, episode, size],
    [offset],
  )
}
