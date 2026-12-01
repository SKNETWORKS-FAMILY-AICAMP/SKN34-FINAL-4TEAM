import { textWidth } from './textWidth'

/** 노드 하나가 차지하는 상자(중심 기준): 반쪽 폭, 위쪽 길이(점 반지름), 아래쪽 길이(점 반지름 + 이름표 간격 4 + 글자 12px의 줄 높이). */
export type LabelBox = { halfW: number; up: number; down: number }
/**
 * 이름표 포함 상자: 이름표는 화면 12px로 그려지므로 배율 1에서의 크기로 어림한다(글자 폭 + 여백 8). 긴 이름이 배치를 터뜨리지 않게 이름 쪽 반쪽 폭은 70까지만 센다.
 * 확대 배율이 1보다 작으면 이름표가 이보다 커 보이는데, 그때는 겹치는 이름표를 숨기는 규칙이 맡는다.
 */
export const labelBox = (name: string, radius: number): LabelBox => ({ halfW: Math.max(radius, Math.min(70, (textWidth(name, 12) + 8) / 2)), up: radius, down: radius + 4 + 12 * 1.3 })
/** 점만 차지하는 상자: 외톨이는 이름표 자리를 비우지 않아 수백 개여도 촘촘하다(이름표는 겹치면 숨는다). */
export const dotBox = (radius: number): LabelBox => ({ halfW: radius, up: radius, down: radius })

/**
 * 이름표를 포함한 겹침 방지 힘(사각형 충돌). 두 상자가 겹치면 덜 겹친 쪽 축으로 서로 밀어낸다(속도에 더한다). 그 축의 차이가 0이면(같은 자리 포함) 앞선 노드가 음의 쪽으로 갈라진다(난수 없음).
 * d3의 `forceCollide`는 원이라 이름표가 점 아래에 놓인 모양을 못 담고, 이 힘은 `alpha`와 상관없이 같은 비율로 밀어 식은 뒤에도 겹침이 풀린다.
 */
export function labelCollide<N extends { x?: number; y?: number; vx?: number; vy?: number }>(box: (node: N) => LabelBox, strength = 0.7, padding = 4) {
  let nodes: N[] = []
  const force = (_alpha: number) => {
    const boxes = nodes.map(box), n = nodes.length
    for (let i = 0; i < n; i++) {
      const a = nodes[i], ab = boxes[i], ax = (a.x ?? 0) + (a.vx ?? 0), ay = (a.y ?? 0) + (a.vy ?? 0)
      for (let j = i + 1; j < n; j++) {
        const b = nodes[j], bb = boxes[j], dx = (b.x ?? 0) + (b.vx ?? 0) - ax, dy = (b.y ?? 0) + (b.vy ?? 0) - ay
        const overlapX = ab.halfW + bb.halfW + padding - Math.abs(dx)
        if (overlapX <= 0) continue
        const overlapY = Math.min(ab.down, dy + bb.down) - Math.max(-ab.up, dy - bb.up) + padding
        if (overlapY <= 0) continue
        if (overlapX < overlapY) {
          const push = (overlapX * strength) / 2 * (Math.sign(dx) || 1) // 차이가 0이면(같은 높이·같은 세로줄) 앞선 노드가 음의 쪽으로 갈라진다
          a.vx = (a.vx ?? 0) - push; b.vx = (b.vx ?? 0) + push
        } else {
          const push = (overlapY * strength) / 2 * (Math.sign(dy) || 1)
          a.vy = (a.vy ?? 0) - push; b.vy = (b.vy ?? 0) + push
        }
      }
    }
  }
  force.initialize = (all: N[]) => { nodes = all }
  return force
}
