import { appContainer } from '../../../../app/appContainer'
import { useAppSelector } from '../../../../app/store'
import type { ReadingUseCase } from '../../../../domain/usecases/ReadingUseCase'
import { useScreenId } from '../../../shared/screenIds'
import { useAsyncData } from '../../../shared/useAsyncData'
import { worldCardWiki } from './worldCardWiki'

/**
 * U45 설정 위키: 작품 상세와 같은 조회로 작품을 받고, 서버 작품에 연결된 세계관(DEC-46)이 있으면 그 세계관의 독자 공개 카드로 위키를 채운다
 * (없으면 기존 작품 설정 위키 그대로). [upto]가 있으면 그 회차(회차 화면에서 온 경우), 없으면 최신 공개 회차 기준이다.
 * 카드만 먼저 받고 관계는 본문(PublicWikiArticle)이 연 문서마다 따로 조회한다. 카드 실패는 빈 위키로 숨기지 않는다.
 */
export function useWorkWikiViewModel(id: string, upto?: number, readingUseCase: ReadingUseCase = appContainer.resolve('readingUseCase')) {
  const role = useAppSelector((s) => s.session.role)
  const body = useAsyncData(() => readingUseCase.wikiWork(id, role, upto), [readingUseCase, id, upto])
  const cards = useAsyncData(() => (body.data ? readingUseCase.linkedWorldCards(body.data.work, upto) : Promise.resolve(null)), [readingUseCase, body.data?.work.id, upto])
  const pendingCards = !!body.data?.work.canonical && cards.data === undefined && !cards.isError
  const isError = (body.isError && !body.data) || (!!body.data?.work.canonical && cards.isError && cards.data === undefined)
  const retry = () => { body.retry(); cards.retry() }
  const loaded = body.data === undefined || pendingCards || isError ? undefined : body.data
  const world = cards.data
  useScreenId(loaded ? 'U45' : null)
  return {
    /** undefined: 불러오는 중, null: 없거나 볼 수 없는 작품 */
    work: loaded === undefined ? undefined : loaded ? (world ? { ...loaded.work, wiki: worldCardWiki({ ...world, relationships: [] }) } : loaded.work) : null,
    /** 연결된 세계관 카드 응답. 관계 지연 로딩에 쓴다. */
    worldCards: world,
    /** 실제로 적용된 기준 회차. 연결된 세계관이 있으면 서버가 적용한 값(발행된 회차 안), 없으면 1~마지막 회차로 맞춘 값이다. */
    upto: world?.upto ?? loaded?.upto ?? 0,
    isError, retry,
  }
}
