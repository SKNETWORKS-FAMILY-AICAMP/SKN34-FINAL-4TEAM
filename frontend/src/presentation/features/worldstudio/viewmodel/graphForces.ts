/*
 * 관계도 그래프의 설정(옵시디언 그래프 뷰의 오른쪽 위 톱니)과 그 값이 되는 힘. 설정은 화면 상태일 뿐 저장하지 않는다.
 * 물리는 react-force-graph가 안에서 돌리는 d3-force-3d다: 중심·반발·연결 힘은 그 기본 힘의 세기를 바꾸고, 중력(가로세로비를 따르는 약한 중심력)과 이름표 포함 겹침 방지(`presentation/shared/graphForces`)는 우리가 함수로 넣는다.
 */

export { dotBox, labelBox, labelCollide, type LabelBox } from '../../../shared/graphForces'

export type GraphSettings = {
  /** 방향 있는 관계의 화살표(옵시디언처럼 기본 꺼짐). */
  arrows: boolean
  /** 텍스트 표시 임계값: 확대 배율이 이보다 작으면 이름표가 서서히 사라진다(관계 상위 노드의 이름은 남는다). */
  textThreshold: number
  /** 노드 크기 배수. */
  nodeSize: number
  /** 선 두께 배수. */
  linkWidth: number
  /** 중심력(0~1): 노드를 가운데로 당기는 중력의 세기. */
  center: number
  /** 반발력(0~20): 노드끼리 밀어내는 힘. */
  repel: number
  /** 연결 힘(0~1): 이어진 노드를 당기는 힘. */
  linkForce: number
  /** 연결 거리: 이어진 노드가 놓이려는 간격. */
  linkDistance: number
  /** 외톨이 표시: 관계가 하나도 없는 노드를 그린다. null이면 자동이다: 노드가 60개를 넘는 큰 세계관에서만 숨긴다(바깥에 점 고리를 만든다). */
  orphans: boolean | null
  /** 위성 노드 접기: 이웃이 하나뿐인 노드를 그 이웃(허브) 안으로 접는다(기본 켬, 보이는 노드가 60개를 넘을 때만 적용한다). */
  fold: boolean
}

/** 기본값: 시연 세계관(홍길동전 57노드·146관계)을 1100×700 캔버스에 맞추면 배율 0.9쯤이고 이름이 겹치지 않게 골랐다. 선 두께 1은 가장 가는 선(화면 1px)이다. */
export const DEFAULT_SETTINGS: GraphSettings = { arrows: false, textThreshold: 0.7, nodeSize: 1, linkWidth: 1, center: 0.5, repel: 6, linkForce: 0.7, linkDistance: 60, orphans: null, fold: true }
/** 외톨이를 자동으로 숨기고(`orphans`가 null) 위성을 접는 세계관 크기의 기준: 노드가 이 수를 넘을 때만이다. */
export const AUTO_MAX = 60
/** 슬라이더 범위: [최소, 최대, 간격]. */
export const RANGES = {
  textThreshold: [0, 3, 0.05], nodeSize: [0.4, 2.5, 0.05], linkWidth: [1, 4, 0.5], // 선 두께는 가장 가는 선(1)이 최소다
  center: [0, 1, 0.01], repel: [0, 20, 0.5], linkForce: [0, 1, 0.01], linkDistance: [20, 300, 5],
} as const satisfies Record<string, readonly [number, number, number]>

/** 설정 값을 d3 힘의 세기로 바꾼다: 중심력은 중력(`aspectGravity`의 세기, 0.2가 최대), 반발력은 음수 전하이고 외톨이는 약하게(1/6) 밀어내 무리 가장자리에 촘촘히 놓인다. */
export const forceParams = (s: GraphSettings) => ({ gravity: s.center * 0.2, charge: -s.repel * 30, orphanCharge: -s.repel * 5, linkStrength: s.linkForce, linkDistance: s.linkDistance })
