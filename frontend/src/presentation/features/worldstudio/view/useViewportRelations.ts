import { useCallback, useEffect, useRef, useState, type RefObject } from 'react'
import { relationDefinitions, relationShortName } from '../../../../domain/entities/studioRelations'
import type { StudioSetting } from '../../../../domain/entities/studioWorld'
import type { MapLink } from '../viewmodel/useWorldMapViewModel'

/** 이동·확대가 멈춘 뒤 관계를 묻기까지 기다린다. */
export const VIEWPORT_DEBOUNCE_MS = 300
/** 이보다 많은 카드가 화면에 있으면 관계를 묻지 않는다(서버도 2000개까지). */
export const VIEWPORT_NODE_CAP = 2000
/** 이 수 이상이면 힘 시뮬레이션을 워밍업 없이 바로 멈춘다. */
export const HUGE_NODE_COUNT = 10_000

export const VIEWPORT_TOO_MANY = '확대하면 보이는 카드끼리의 관계가 보여요'
export const VIEWPORT_TRUNCATED = '관계가 많아 일부만 보여요'
export const VIEWPORT_LOADING = '관계를 불러오는 중이에요'
export const VIEWPORT_FAILED = '관계를 불러오지 못했어요'

export type GraphView = { width: number; height: number; k: number; x: number; y: number }
export type PlacedNode = { id: string; x?: number; y?: number }
export type ViewportQuery = (cardIds: string[], signal: AbortSignal) => Promise<{ relationships: readonly StudioSetting[]; truncated: boolean }>

/**
 * 지금 줌에서 화면 안에 중심이 있는 노드. force-graph와 같다: 화면 = 그래프 × k + (x, y).
 */
export function nodesInView(nodes: readonly PlacedNode[], view: GraphView): string[] {
  if (!(view.width > 0) || !(view.height > 0) || !(view.k > 0)) return []
  const ids: string[] = []
  for (const n of nodes) {
    if (n.x === undefined || n.y === undefined) continue
    const sx = n.x * view.k + view.x, sy = n.y * view.k + view.y
    if (sx >= 0 && sy >= 0 && sx <= view.width && sy <= view.height) ids.push(n.id)
  }
  return ids
}

/** 조회한 관계 행을 관계도 선으로. 라벨 규칙은 `buildSettingRelationshipMap`과 같다. */
export function viewportLinks(relations: readonly StudioSetting[], titleOf: (id: string | null) => string | undefined): MapLink[] {
  const links: MapLink[] = []
  for (const { item } of relations) {
    if (item.kind !== 'relation' || item.decision !== 'approved' || !item.subjectId || !item.targetId || item.subjectId === item.targetId) continue
    const fullLabel = relationShortName(item, titleOf)
    const label = Array.from(fullLabel).length > 10 ? Array.from(fullLabel).slice(0, 10).join('') + '…' : fullLabel
    links.push({ id: item.id, source: item.subjectId, target: item.targetId, label, fullLabel, description: item.text, symmetric: !!relationDefinitions[item.predicate ?? '']?.symmetric })
  }
  return links
}

const isAbort = (err: unknown) => !!err && typeof err === 'object' && 'name' in err && (err as { name: string }).name === 'AbortError'

type Snap = { relationships: StudioSetting[]; note: string; alert: boolean }
const idle: Snap = { relationships: [], note: '', alert: false }

/**
 * 대규모 관계도: 뷰포트에 보이는 카드끼리의 관계만 묻는다. [everyNode]면 화면과 상관없이 노드 전부(상위 N장)를 묻는다.
 * 이동·확대가 멈춘 뒤 300ms, 이전 요청은 취소, 2000개 초과는 호출하지 않음, AbortError·언마운트는 실패·setState가 아니다.
 */
export function useViewportRelations(enabled: boolean, nodes: RefObject<readonly PlacedNode[]>, query: ViewportQuery, everyNode = false) {
  const queryRef = useRef(query)
  const everyRef = useRef(everyNode)
  everyRef.current = everyNode
  const enabledRef = useRef(enabled)
  enabledRef.current = enabled
  const [snap, setSnap] = useState<Snap>(idle)
  const mounted = useRef(true)
  const gen = useRef(0)
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const inflight = useRef<AbortController | undefined>(undefined)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      clearTimeout(timer.current)
      inflight.current?.abort()
    }
  }, [])
  useEffect(() => {
    queryRef.current = query
    return () => {
      gen.current += 1
      clearTimeout(timer.current)
      inflight.current?.abort()
      inflight.current = undefined
    }
  }, [query])

  const schedule = useCallback((view: GraphView) => {
    clearTimeout(timer.current)
    inflight.current?.abort()
    inflight.current = undefined
    if (!enabledRef.current) return
    const mine = ++gen.current
    timer.current = setTimeout(() => {
      if (!mounted.current || mine !== gen.current || !enabledRef.current) return
      // 상위 N장 모드(N≤2000)는 그 카드끼리의 관계를 한 번에 묻는다. 같은 id 목록이라 이동·확대 뒤에는 vm 캐시가 답한다.
      const ids = everyRef.current ? nodes.current.map((n) => n.id) : nodesInView(nodes.current, view)
      if (ids.length > VIEWPORT_NODE_CAP) {
        setSnap({ relationships: [], note: VIEWPORT_TOO_MANY, alert: false })
        return
      }
      if (!ids.length) { setSnap(idle); return }
      const ac = new AbortController()
      inflight.current = ac
      setSnap((s) => ({ ...s, note: VIEWPORT_LOADING, alert: false }))
      queryRef.current(ids, ac.signal).then(
        (res) => {
          if (!mounted.current || ac.signal.aborted || mine !== gen.current) return
          setSnap({ relationships: [...res.relationships], note: res.truncated ? VIEWPORT_TRUNCATED : '', alert: false })
        },
        (err: unknown) => {
          if (!mounted.current || ac.signal.aborted || mine !== gen.current || isAbort(err)) return
          setSnap({ relationships: [], note: err instanceof Error && err.message ? err.message : VIEWPORT_FAILED, alert: true })
        },
      )
    }, VIEWPORT_DEBOUNCE_MS)
  }, [nodes])

  return { relationships: snap.relationships, note: snap.note, alert: snap.alert, schedule }
}
