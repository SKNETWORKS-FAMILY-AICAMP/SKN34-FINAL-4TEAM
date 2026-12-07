import { appContainer } from '../../../../app/appContainer'
import type { ReaderWorldCards } from '../../../../domain/entities/wiki'
import type { ReadingUseCase } from '../../../../domain/usecases/ReadingUseCase'
import { useAsyncData } from '../../../shared/useAsyncData'

/**
 * 독자 위키(U45)에서 연 설정 카드 하나의 관계만 조회한다. 포커스가 없거나 카드 목록에 없으면 요청하지 않는다.
 */
export function useWikiCardRelationsViewModel(
  worldCards: ReaderWorldCards | null | undefined,
  focused: string | undefined,
  readingUseCase: ReadingUseCase = appContainer.resolve('readingUseCase'),
) {
  const active = !!worldCards?.worldId && !!focused && worldCards.cards.some((card) => card.id === focused)
  const relations = useAsyncData((signal) => (active && worldCards && focused
    ? readingUseCase.linkedWorldCardRelationships(worldCards.workId, focused, worldCards.upto, signal)
    : Promise.resolve(undefined)), [readingUseCase, worldCards?.workId, worldCards?.upto, focused, active])
  return {
    relationships: relations.data?.relationships ?? [],
    relationsLoading: active && (relations.isLoading || (!relations.data && !relations.isError)),
    relationsFailed: active && (relations.isError || relations.data?.relationshipStatus === 'unavailable'),
    retry: relations.retry,
  }
}
