import { appContainer } from '../../../../app/appContainer'
import { useAsyncData } from '../../../shared/useAsyncData'

export function useMultiFeedback(work: string, episode: number | null, aspect: string | null, direction: string | null, offset: number) {
  const load = appContainer.resolve('multiCommentFeedback')
  return useAsyncData(signal => load(work, episode, aspect, direction, offset, signal),
    [load, work], [episode, aspect, direction, offset])
}
