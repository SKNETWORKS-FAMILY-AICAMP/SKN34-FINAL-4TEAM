import { RELATION_COUNT_UNKNOWN } from '../../../../domain/entities/studioWorld'

/** 관계·연결 수. null이면 미완료라 숫자를 모른다(`—`, 불러올 수 없음). */
export function CountMark({ count, unit = '' }: { count: number | null; unit?: string }) {
  if (count === null) return <span title={RELATION_COUNT_UNKNOWN}><span aria-hidden="true">—</span><span className="sr-only">{RELATION_COUNT_UNKNOWN}</span></span>
  return <>{count.toLocaleString('ko-KR')}{unit}</>
}
