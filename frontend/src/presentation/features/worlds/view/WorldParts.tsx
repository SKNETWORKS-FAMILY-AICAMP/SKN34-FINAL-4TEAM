
import type { PublicWorldRef } from '../../../../domain/entities/publicWorld'
import { coverSrc } from '../../../shared/cover'
import { Go } from '../../../shared/Go'
import { genreLabel } from '../../../shared/worldGenres'
import { SkeletonCards } from '../../../shared/Skeleton'

/** 공개 세계관 목록·상세·설정 카드 페이지(와 `/search` 세계관 탭)가 함께 쓰는 작은 표시 조각: 데모 안내, 불러오는 중·실패, 표지, 세계관 카드·링크, 정보 상자 행. 계보 줄은 개요 탭(`WorldOverview`)에 있다. */

/** 메모리 데모(`--mode mockup`) 응답일 때만 그린다. 실제 모드에는 없다. */
export const DemoNotice = () => <p className="muted small worlds-demo">데모 · 공개 세계관과 세계관 지도는 서버 연결 전이에요</p>

/** 불러오는 중 안내: 카드 격자 자리의 스켈레톤 label도 같은 글자로 남긴다. 실제 조회가 끝날 때까지만 보인다. */
export const WorldLoading = ({ what }: { what: string }) => <div className="worlds-state"><div className="grid6"><SkeletonCards count={6} label={`${what}을 불러오고 있어요.`} /></div></div>

/** 조회 실패 안내와 다시 시도. 실제 조회 결과 그대로 알리고 빈 목록·찾을 수 없음으로 바꾸지 않는다. */
export const LoadFailed = ({ what, onRetry }: { what: string; onRetry: () => void }) => (
  <div className="worlds-state" role="alert">
    <p>{what}을 불러오지 못했어요.</p>
    <button type="button" className="btn" onClick={onRetry}>다시 시도</button>
  </div>
)

/** 나무위키 정보 상자(`nw-info`)의 한 행 */
export { InfoRow } from '../../../shared/cardWiki'

/**
 * 홈 `Cov`와 같은 표지: 소유자가 올린 표지(`hasCover`, 공개 cover 주소를 `<img>`로 직접)이거나 기본 표지, 그리고 왼쪽 위 장르 태그.
 * `badge`가 있으면 홈 표지의 오른쪽 아래 알약(`.lk`)으로 보인다(연결된 세계관의 '원본'·'파생'·'조합', 작품의 '데모 작품').
 */
export function WorldCover({ w, badge, thumb = false }: { w: { id: string; hasCover?: boolean; genreName?: string | null }; badge?: string; thumb?: boolean }) {
  return (
    <div className="cov">
      <img src={coverSrc(w.hasCover ? `/api/v1/public/world-studios/${w.id}/cover${thumb ? '?size=thumb' : ''}` : null)} alt="" loading="lazy" />
      <div className="tg"><span className="tag dk">{genreLabel(w)}</span></div>
      {badge && <span className="lk">{badge}</span>}
    </div>
  )
}

export const WorldLink = ({ w }: { w: Pick<PublicWorldRef, 'id' | 'name'> }) => <Go to={`/worlds/${w.id}`}>{w.name}</Go>

const meta = (w: Pick<PublicWorldRef, 'authorNickname' | 'cardCount'>) => `${w.authorNickname} · 설정 카드 ${w.cardCount}개`

/** 홈 `BookCard`와 같은 책 카드. `badge`는 표지 오른쪽 아래 알약이다. */
export const WorldCard = ({ w, badge }: { w: PublicWorldRef; badge?: string }) => (
  <Go to={`/worlds/${w.id}`} className="bk prox"><WorldCover w={w} badge={badge} thumb /><h3 className="hk">{w.name}</h3><small>{meta(w)}</small>{'relationshipCount' in w && w.relationshipCount === null && <small>관계 수 확인 불가</small>}</Go>
)
