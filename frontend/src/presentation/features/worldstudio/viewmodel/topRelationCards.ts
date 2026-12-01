/** 대규모 관계도의 표시 장수. 기본은 1000이고 `all`은 카드를 자르지 않는다. */
export const CARD_LIMITS = [100, 300, 1000] as const
export type CardLimit = (typeof CARD_LIMITS)[number] | 'all'
export const DEFAULT_CARD_LIMIT: CardLimit = 1000

/**
 * 유형 필터를 이미 거친 카드에서 관계 수 내림차순으로 `limit`장. 같으면 기존 순서.
 * 관계 수 0(맵에 없음)은 `showOrphans`일 때 남은 자리만, 원래 순서대로 뒤에 채운다.
 */
export function topRelationCards<T extends { id: string }>(nodes: readonly T[], degrees: ReadonlyMap<string, number>, limit: number, showOrphans: boolean): T[] {
  const ranked = nodes.map((node, index) => ({ node, index, degree: degrees.get(node.id) ?? 0 }))
  const picked = ranked.filter((row) => row.degree > 0).sort((a, b) => b.degree - a.degree || a.index - b.index).slice(0, limit)
  if (showOrphans && picked.length < limit) picked.push(...ranked.filter((row) => row.degree <= 0).slice(0, limit - picked.length))
  const ids = new Set(picked.map((row) => row.node.id))
  return nodes.filter((node) => ids.has(node.id))
}
