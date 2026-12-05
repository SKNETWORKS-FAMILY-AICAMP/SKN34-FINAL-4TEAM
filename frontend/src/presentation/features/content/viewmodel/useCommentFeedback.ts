import { appContainer } from '../../../../app/appContainer'
import { useAsyncData } from '../../../shared/useAsyncData'

/** 댓글 피드백 한 쪽. offset은 조회 범위가 아니라 같은 회차의 쪽 이동이라 refresh로 넘긴다. */
export function useCommentFeedback(workId: string, episode: number, offset: number, size: number) {
  const load = appContainer.resolve('commentFeedback')
  return useAsyncData(
    signal => load(workId, episode, offset, size, signal),
    [load, workId, episode, size],
    [offset],
  )
}

export function useMultiFeedback(work: string, episode: number | null, aspect: string | null, direction: string | null, offset: number) {
  const load = appContainer.resolve('multiCommentFeedback')
  return useAsyncData(signal => load(work, episode, aspect, direction, offset, signal),
    [load, work, episode, aspect, direction], [offset])
}
