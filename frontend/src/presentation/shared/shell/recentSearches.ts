/*
 * 빠른 검색(#1087)의 최근 검색어. 이 브라우저의 localStorage에만 남기고 서버에는 보내지 않는다(onboardingPrefs·tourPrefs와 같은 규칙).
 * ponytail: 기기·브라우저마다 따로라 다른 기기에서는 보이지 않고, 로그아웃에도 지우지 않는다(개인 기기 기준).
 * 저장소가 막혀 있거나 값이 깨져도 검색은 계속 동작하도록 조용히 건너뛰고, 읽기 실패·깨진 값은 빈 목록으로 본다.
 */
export const recentSearchesKey = 'storyfork.recentSearches'
export const RECENT_LIMIT = 8

/** 새 검색어를 맨 앞에 두고 중복을 지운 뒤 최대 8개만 남긴다. 앞뒤 공백은 지우고 빈 값은 넣지 않는다. */
export function addRecent(list: string[], q: string): string[] {
  const word = q.trim()
  if (!word) return list.slice(0, RECENT_LIMIT)
  return [word, ...list.filter((x) => x !== word)].slice(0, RECENT_LIMIT)
}

/** 저장된 목록을 읽는다. 배열이 아니거나 항목이 문자열이 아니면 빈 목록·걸러진 목록으로 다룬다. */
export function readRecent(): string[] {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(recentSearchesKey) ?? '[]')
    if (!Array.isArray(parsed)) return []
    return parsed.filter((x): x is string => typeof x === 'string').map((x) => x.trim()).filter((x, i, all) => x !== '' && all.indexOf(x) === i).slice(0, RECENT_LIMIT)
  } catch { return [] }
}

export function saveRecent(list: string[]) {
  try { localStorage.setItem(recentSearchesKey, JSON.stringify(list.slice(0, RECENT_LIMIT))) } catch { /* 저장소를 쓸 수 없다: 다음 방문에 다시 보인다 */ }
}
