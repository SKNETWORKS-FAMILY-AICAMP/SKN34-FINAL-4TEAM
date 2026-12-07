import type { Draft } from '../entities/draft'
import type { PublicWorldRelationships } from '../entities/publicWorld'
import type { ReaderWorldCards } from '../entities/wiki'
import type { Episode, Work } from '../entities/work'
import type { World } from '../entities/world'

export const AGGREGATE_WRITE_UNSUPPORTED = '이 화면의 일괄 저장은 지원하지 않아요. 정본 집필실(/content 또는 작품의 집필실)에서 저장·발행해 주세요.'
export const FEEDBACK_UNAVAILABLE = '이 작품의 댓글·피드백·신고 기능은 아직 연결되지 않았어요. 접수하거나 저장하지 않았어요.'

/** 작품·회차·Fork 정본 저장소 계약. 메서드는 HTTP 구현으로 바꿀 수 있게 비동기로 둡니다. */
export interface WorkRepository {
  listWorks(): Promise<Work[]>
  /** 목록(공개·내 작품)에 없는 작품 하나를 ID로 읽는다. 운영자가 남의 비공개 작품을 열 때만 쓴다. 서버 저장소만 구현한다. */
  readWork?(id: string): Promise<Work>
  /** 공개 작품 하나. 없거나 비공개면 undefined. 그 밖 실패는 던진다. 기본은 summary(본문 비움). `summary=false`면 본문 포함. */
  readPublicWork?(id: string, signal?: AbortSignal, summary?: boolean): Promise<Work | undefined>
  /** 서버 작품의 발행된 회차 한 건만 읽는다. 소유자 미리보기는 소유자 단건 경로를 쓴다. */
  readEpisode?(work: Work, number: number, signal?: AbortSignal): Promise<Episode>
  listWorlds(): Promise<World[]>
  readWorld(work: Work, episode: number): Promise<Work>
  /**
   * 작품에 연결된 세계관(DEC-46)의 독자 공개 카드. `upto`를 생략하면 발행된 최대 회차 기준이다.
   * 서버 작품 저장소만 구현한다(메모리 데모 작품에는 연결된 세계관이 없다). 공개 HTTP는 카드만 주고 관계는 [readWorldCardRelationships]다.
   */
  readWorldCards?(workId: string, upto?: number): Promise<ReaderWorldCards>
  /** 독자 위키에서 연 문서(카드)가 끝점인 관계만. 서버 작품 저장소만 구현한다. */
  readWorldCardRelationships?(workId: string, cardId: string, upto?: number, signal?: AbortSignal): Promise<PublicWorldRelationships>
  createFork(id: string, episode: number, title: string, direction: string): Promise<{ id: string }>
  /** 같은 id가 있으면 바꾸고 없으면 추가합니다. */
  saveWork(work: Work): Promise<void>
  /** 작성 중인 회차 초안 (키: 작품 id 또는 `${id}:ep:${n}`) */
  getDraft(key: string): Promise<Draft | undefined>
  listDrafts(): Promise<Record<string, Draft>>
  saveDraft(key: string, draft: Draft): Promise<void>
  deleteDraft(key: string): Promise<void>
}

/** 독자 한 명의 읽기 기록 */
export type ReadingProgress = {
  /** 작품별 마지막으로 연 회차 */
  last: Record<string, number>
  read: Record<string, number[]>
  /** 홈 포크 링에서 본 작품 */
  seen: Record<string, boolean>
  liked: Record<string, boolean>
}

export interface ReadingRepository {
  getProgress(): Promise<ReadingProgress>
  markSeen(workId: string): Promise<void>
  saveProgress(progress: ReadingProgress): Promise<void>
}
