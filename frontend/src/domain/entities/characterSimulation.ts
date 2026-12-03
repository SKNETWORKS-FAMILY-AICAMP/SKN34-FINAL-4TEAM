import { characterDocName, missingCharacterDocs } from './characterDocs'
import type { InheritedCard, InheritedIdentity } from './content'
import { cardTypeOf } from './studioCards'
import { identityBodies, identityBodyOf } from './studioRelations'
import { scenePlans, type StoryPlan } from './storyPlan'
import type { StudioSetting } from './studioWorld'

/**
 * 인물 시뮬레이션(#58) 단계 결과. 모양은 [계약](../../../../docs/design/character-simulation-contract.md)의 'SSE·응답' JSON 그대로다.
 * 시뮬레이션 기록은 대화 체크포인트에만 있고, 작가가 승인해야 회차 초안에 이어 붙는다.
 * 무대(Stage) 확장: 장면은 턴(나레이션 또는 인물 한 명)마다 멈추고(`paused`), 작가가 줄을 고치거나 끼어들 수 있다.
 */
export type SimulationStatus = 'running' | 'paused' | 'completed' | 'stopped' | 'failed'
/** `rejectedBy`는 그 비트를 따르지 않은 인물의 카드 id다(status가 rejected일 때만, #356). 서버가 모든 비트에 싣는 null도 받는다. */
export type SimulationBeat = { index: number; text: string; status: 'done' | 'pending' | 'rejected'; rejectedBy?: string | null }
export type SimulationCheckKind = 'knowledge_leak' | 'voice_mix' | 'relation' | 'premise' | 'beat'
export type SimulationCheck = { kind: SimulationCheckKind; passed: boolean; detail: string }
export type SimulationEvidence = { ref: string; source: 'graph' | 'manuscript' | 'bm25' }
export type SimulationTurnKind = 'narration' | 'character' | 'monologue'
/** 그 줄이 쓰인 시점: 전지적, 한 인물의 3인칭 제한 시점(`limited:<인물id>`), 한 인물의 1인칭(`first:<인물id>`). */
export type SimulationPov = 'omniscient' | `limited:${string}` | `first:${string}`
export type SimulationTurn = {
  index: number
  /** 나레이션은 메인 에이전트(나레이터)의 지문, 독백은 시점 인물의 속마음(역시 나레이터가 쓴다). 인물 줄은 그 인물이 대사와 겉으로 보이는 행동만 쓴다. */
  kind: SimulationTurnKind
  pov: SimulationPov
  /** 나레이션은 null이다. 독백 줄이 시점 인물을 가리키면 그 인물 id가 온다. */
  characterId: string | null
  characterName: string
  /** 지문과 `"대사"`로 된 문단. 그릴 때는 원고 기본 서식 규칙(공용 ManuscriptBody)을 따른다. */
  prose: string
  checks: SimulationCheck[]
  regenerated: number
  evidence: SimulationEvidence[]
  /** 작가가 직접 고친 줄이다(고친 뒤 검사 결과는 비어 있다). */
  editedByAuthor: boolean
}
/** 검사 전 초안. 스트림으로만 오고 저장·원고 반영 대상이 아니다. */
export type SimulationDraft = {
  index: number
  kind: SimulationTurnKind
  characterId: string | null
  characterName: string | null
  pov: string
  prose: string
  attempt: number
  status: 'writing' | 'checking'
}
/** 작가의 끼어들기 기록. afterTurn은 그 메모를 남긴 직전의 턴 번호다(첫 턴 전이면 0 미만). */
export type SimulationNote = { afterTurn: number; text: string }
export type CharacterSimulation = {
  mode: 'if' | 'flow'
  /** IF 모드의 "만약 ~했다면?" 전제. 흐름 모드는 없다. */
  premise?: string | null
  beats: SimulationBeat[]
  turns: SimulationTurn[]
  /** 없으면 빈 배열로 읽는다. 확정된 index는 빠지고 turns로 들어간다. */
  drafts?: SimulationDraft[]
  notes: SimulationNote[]
  status: SimulationStatus
  /** 멈춘·실패한 이유의 코드값(check_failed·beat_rejected·turn_limit·call_limit). 사람이 읽을 문장은 단계 error이고 코드는 stopReasonText가 문구로 바꾼다. */
  stopReason?: string | null
  /** 서버가 장면에 붙이는 안내 한 줄(원고 발췌를 쓸 수 없어 세계관 설정만으로 만들었을 때 등). 없으면 보이지 않는다. */
  notice?: string | null
}

export const statusLabel: Record<SimulationStatus, string> = { running: '진행 중', paused: '다음 턴 대기', completed: '완료', stopped: '멈춤', failed: '실패' }
export const checkKindLabel: Record<SimulationCheckKind, string> = {
  knowledge_leak: '알면 안 되는 정보', voice_mix: '말투 섞임', relation: '호칭·관계', premise: 'IF 전제', beat: '비트 진행',
}
export const evidenceLabel: Record<SimulationEvidence['source'], string> = { graph: '설정 그래프', manuscript: '원고 발췌', bm25: '설정 본문' }
export const beatLabel: Record<SimulationBeat['status'], string> = { done: '완료', pending: '대기', rejected: '거부됨' }

/** 장면 본문: 턴의 지문·대사를 빈 줄로 이은 글. 승인하면 이 글이 회차 초안 뒤에 이어 붙는다(계약). */
export const sceneProse = (sim: Pick<CharacterSimulation, 'turns'>) => sim.turns.map((turn) => turn.prose).join('\n\n')

export function checkSummary(checks: SimulationCheck[]) {
  const passed = checks.filter((check) => check.passed).length
  return { passed, violated: checks.length - passed }
}

/** 머리의 모드 문구. 흐름 모드는 끝낸 비트 수/전체 비트 수다. */
export const modeLabel = (sim: Pick<CharacterSimulation, 'mode' | 'beats'>) =>
  sim.mode === 'if' ? 'IF 전제' : `흐름 비트 진행 ${sim.beats.filter((beat) => beat.status === 'done').length}/${sim.beats.length}`

/** 말풍선 글용 한 줄 요약. 본문은 장면 카드가 그리고, 끝나지 않은 장면은 상태를 앞에 둬 완료처럼 보이지 않게 한다. */
export function sceneSummary(sim: CharacterSimulation) {
  const { passed, violated } = checkSummary(sim.turns.flatMap((turn) => turn.checks))
  return `${statusLabel[sim.status]} · 장면 ${sim.turns.length}턴 · 검사 통과 ${passed} · 위반 ${violated}`
}

/** 인물 id → 이름. 장면의 인물 줄·독백 줄이 알려 주는 이름이 먼저이고, 아직 말하지 않은 인물은 known(시작 양식에서 고른 이름)으로 채운다. */
export function characterNames(sim: Pick<CharacterSimulation, 'turns'>, known: Record<string, string> = {}) {
  const names = { ...known }
  for (const turn of sim.turns) if (turn.characterId) names[turn.characterId] = turn.characterName
  return names
}

// 시점 표지가 가리키는 인물 id(전지적이면 없다).
const povCharacter = (pov: string) => (pov === 'omniscient' ? null : pov.slice(pov.indexOf(':') + 1))

/** 시점 이름: 전지적 / ○○ 시점(3인칭) / ○○ 1인칭. 이름을 모르는 인물은 '인물'로 부른다. */
export function povLabel(pov: SimulationPov, nameOf: (characterId: string) => string | undefined) {
  if (pov === 'omniscient') return '전지적'
  const name = nameOf(povCharacter(pov) ?? '') ?? '인물'
  return pov.startsWith('first:') ? `${name} 1인칭` : `${name} 시점(3인칭)`
}

/** 독백 줄의 주인 인물 id: 그 줄이 가리키는 인물, 없으면 시점 인물이다(전지적이면 없다). 확정 줄과 쓰는 중인 초안(시점이 글자로 온다)이 같이 쓴다. */
export const monologueOwnerId = (line: { characterId: string | null; pov: string }) => line.characterId ?? povCharacter(line.pov)

/** 독백 줄의 주인: 그 줄이 가리키는 인물, 없으면 시점 인물의 이름이다. 끝내 모르면 '인물'이다. */
export function monologueOwner(turn: SimulationTurn, names: Record<string, string>) {
  const id = monologueOwnerId(turn)
  return (id && names[id]) || (turn.characterId ? turn.characterName : '인물')
}

/** 무대 대본의 한 줄: 장면 턴, 작가의 끼어들기 기록, 시점이 바뀌는 곳의 구분선이다. */
export type SceneRow = { kind: 'turn'; turn: SimulationTurn } | { kind: 'note'; note: SimulationNote } | { kind: 'pov'; text: string }

/**
 * 턴과 끼어들기 기록을 일어난 순서로 잇는다. 메모는 그 직전 턴(afterTurn) 바로 뒤에 놓고, 맞는 턴이 없는 기록도 잃지 않는다.
 * 시점이 앞 줄과 달라지는 줄 앞에는 구분선을 둔다(전지적이 기본이라 처음이 전지적이면 구분선이 없다).
 */
export function sceneRows(sim: Pick<CharacterSimulation, 'turns' | 'notes'>, known: Record<string, string> = {}): SceneRow[] {
  const names = characterNames(sim, known)
  let pov: SimulationPov = 'omniscient'
  const rows: SceneRow[] = []
  let left = sim.notes
  const place = (match: (note: SimulationNote) => boolean) => {
    rows.push(...left.filter(match).map((note): SceneRow => ({ kind: 'note', note })))
    left = left.filter((note) => !match(note))
  }
  place((note) => note.afterTurn < (sim.turns[0]?.index ?? 0))
  for (const turn of sim.turns) {
    if (turn.pov !== pov) rows.push({ kind: 'pov', text: `시점: ${povLabel(turn.pov, (id) => names[id])}` })
    pov = turn.pov
    rows.push({ kind: 'turn', turn })
    place((note) => note.afterTurn === turn.index)
  }
  place(() => true)
  return rows
}

/**
 * 비트 거부로 멈춘 장면(#356)이면 거부한 인물의 카드 id(서버가 거부한 비트에 싣는다, 없는 옛 결과는 null)를, 아니면 null을 돌려준다.
 * 거부는 기획 쪽 문제라 '이대로 진행'은 없고 인물 카드나 흐름을 고쳐 다시 시도한다. 다시 시도해 이어진 장면(paused)은 거부가 아니다.
 */
export const beatRejection = (sim: Pick<CharacterSimulation, 'status' | 'stopReason' | 'beats'>) =>
  sim.status === 'stopped' && sim.stopReason === 'beat_rejected' ? { characterId: sim.beats.find((beat) => beat.status === 'rejected')?.rejectedBy ?? null } : null

// 서버 SimulationResult.stopReason은 코드값이고 사람이 읽을 문장은 단계 error다. error 문장이 없을 때만 코드를 이 문구로 바꾼다.
// ponytail: 턴 한도 12는 서버 TURN_LIMIT와 같은 값을 적었다. 서버가 한도를 바꾸면 함께 바꾼다(error 문장이 오면 그 문장이 먼저다).
const stopReasons: Record<string, string> = {
  check_failed: '검사를 통과하지 못했어요',
  beat_rejected: '인물이 비트를 거부했어요',
  turn_limit: '턴 한도(12)에 닿았어요 · 장면 끝내기로 반영할 수 있어요',
  call_limit: '호출 한도에 닿아 멈췄어요',
}
/** stopReason 코드의 사람이 읽을 문구. 모르는 코드는 장면이 멈췄다고만 알린다(코드를 그대로 보이지 않는다). */
export const stopReasonText = (code: string) => (Object.hasOwn(stopReasons, code) ? stopReasons[code] : '장면이 멈췄어요')

/** 채팅 쪽 한 줄: 대본은 무대가 보이므로 채팅에는 상태와 턴 수만 알린다. 턴 사이 대기는 진행 중으로 읽힌다. */
export const sceneLine = (sim: Pick<CharacterSimulation, 'status' | 'turns'>) =>
  `시뮬레이션 ${sim.status === 'running' || sim.status === 'paused' ? '진행 중' : statusLabel[sim.status]} · ${sim.turns.length}턴`

// ── 버튼 진입: 집필실 [시뮬레이션] 시작 양식이 서버에 보내는 값(Content `WritingAiRequest.simulation`) ──
export const SIM_PREMISE_MAX = 500
export const SIM_BEAT_MAX = 200
export const SIM_BEATS_MAX = 8
export const SIM_CHARACTERS_MAX = 6
/** IF는 "만약 ~했다면" 전제 한 줄, 흐름은 순서대로 따를 비트. 참여 인물은 연결 세계관의 인물 카드 id다. */
export type SimulationStart = { mode: 'if'; premise: string; characterIds: string[] } | { mode: 'flow'; beats: string[]; characterIds: string[] }

// 글자 한가운데(이모지 앞쪽 절반)를 가르지 않고 자른다.
const cut = (text: string, max: number) => {
  const head = text.slice(0, max)
  return /[\uD800-\uDBFF]$/.test(head) ? head.slice(0, -1) : head
}

/** 열린 회차의 장면 계획(kind=scene)을 목록 순서대로 비트로 쓴다: 비트 문장은 `제목: 내용`(내용이 비면 제목만)을 200자로 자르고 최대 8개. */
export function planBeats(plans: (Pick<StoryPlan, 'kind' | 'episodeNumber' | 'title' | 'content'> & Partial<Pick<StoryPlan, 'position' | 'episodeMissing'>>)[], episode: number | null) {
  const used = episode === null ? [] : scenePlans(plans, episode).slice(0, SIM_BEATS_MAX)
  return used.map((plan) => cut([plan.title.trim(), plan.content.trim()].filter(Boolean).join(': '), SIM_BEAT_MAX))
}

/**
 * 시작 양식의 인물 후보. id는 연결 WorldStudio의 인물 카드 id다. person은 「동일 인물」의 다른 이름 카드일 때의 본체 카드 id다(#485).
 * missing은 비어 있는 필수 인물 문서의 파일 이름(IDENTITY.md·SOUL.md)이다. 하나라도 있으면 참여 인물로 고를 수 없다(#357, GOAL.md는 선택이라 세지 않는다).
 */
export type SimulationCharacter = { id: string; name: string; aliases: string[]; missing: string[]; person?: string; /** 이 인물 카드에 이어진 관계 수(서버 summary의 relationshipDegrees). 모르면 없다. */ links?: number; /** 인물 카드의 대표 이미지 id(#1098, 무대 인물 줄의 프로필). 연결 세계관 카드만 갖고 이미지가 없으면 없다. */ imageId?: string }

// 제목이 '나레이터'로 시작하는 카드(나레이터 — 작품명)는 인물이 아니라 서술 문체 지침이다. 서버(simulation/service.py NARRATOR_CARD)와 같은 규칙: NFC → trim → 시작 일치.
const isNarratorCard = (title: string) => title.normalize('NFC').trim().startsWith('나레이터')
// 인물 후보 규칙(연결 세계관과 이어받은 세계관이 함께 쓴다): 인물 카드이고 이름이 있고 나레이터 카드가 아니다.
const isCandidate = (cardType: string, title: string) => cardType === 'character' && !!title.trim() && !isNarratorCard(title)

/**
 * 연결 세계관의 인물 카드. 서버는 simulation.characterIds를 연결 WorldStudio의 활성 인물 카드 id로 검증하므로
 * 레거시 설정집이나 장면 계획의 인물 id가 아니라 이 카드 id를 쓴다. 이름 없는 카드는 고를 수 없어 빼고, 나레이터 카드도 서버가 스냅샷에서 빼므로 뺀다.
 */
export const worldCharacters = (settings: StudioSetting[]): SimulationCharacter[] => {
  const bodies = identityBodies(settings)
  return settings.filter((setting) => isCandidate(cardTypeOf(setting.item), setting.item.title))
    .map((setting) => {
      // 다른 이름 카드는 SOUL·GOAL·회차 기억을 본체의 것으로 쓰므로(서버 `_characters`) 본체와 합친 문서로 비어 있는지 본다. 본문(IDENTITY.md)은 그 카드 자신의 것이다.
      const body = identityBodyOf(settings, setting.item.id)
      // 본문을 아직 받지 않은 가벼운 카드(대규모 세계관, #1038)는 문서를 몰라 잠그지 않고 서버 시작 검증에 맡긴다.
      const missing = setting.lite ? [] : missingCharacterDocs(body ? { ...setting, characterDocs: body.characterDocs } : setting).map(characterDocName)
      return { id: setting.item.id, name: setting.item.title.trim(), aliases: setting.aliases ?? [], missing, ...(bodies.has(setting.item.id) && { person: bodies.get(setting.item.id) }), ...(setting.imageId && { imageId: setting.imageId }) }
    })
}

/** 인물 후보를 관계가 많은 순으로 세우고(같으면 원래 순서) 관계 수를 단다. 관계 수를 모르면 원래 순서 그대로다. */
export const rankByLinks = (characters: SimulationCharacter[], degrees: Record<string, number> | null): SimulationCharacter[] =>
  degrees ? characters.map((character) => ({ ...character, links: degrees[character.id] ?? 0 })).sort((a, b) => (b.links ?? 0) - (a.links ?? 0)) : characters

/** 이름·별칭에 검색어가 들어간 인물(앞뒤 공백·대소문자 무시, 비우면 전체). */
export const searchCharacters = (characters: SimulationCharacter[], query: string): SimulationCharacter[] => {
  const q = query.trim().toLowerCase()
  return q ? characters.filter((character) => [character.name, ...character.aliases].some((name) => name.toLowerCase().includes(q))) : characters
}

/** 같은 사람(「동일 인물」로 이어진 본체와 다른 이름들)의 다른 카드를 이미 [ids]에 골라 [candidate]를 고를 수 없는지. 한 사람은 카드 하나로만 고른다(#485). */
export const samePersonChosen = (characters: SimulationCharacter[], ids: string[], candidate: SimulationCharacter): boolean => {
  const person = (character: SimulationCharacter) => character.person ?? character.id
  return !ids.includes(candidate.id) && characters.some((character) => ids.includes(character.id) && person(character) === person(candidate))
}

/**
 * Fork가 이어받은 원작 세계관의 인물 후보(#365). 서버가 공개 카드·Fork 기준 회차로 이미 거른 카드에서 [worldCharacters]와 같은 규칙으로 고른다.
 * 서버는 같은 카드 집합으로 characterIds를 검증하므로 이 카드 id를 그대로 보낸다. 이어받은 세계관의 「동일 인물」 쌍([identity])으로 다른 이름 카드에 본체 카드 id를 단다(#485).
 * SOUL.md·GOAL.md는 작가용이라 이어받지 않고 서버도 이어받은 인물은 IDENTITY.md(카드 본문, 확정 버전에서 늘 있다)만 보므로 비어 있는 문서로 막지 않는다(#357).
 * ponytail: 이어받은 인물에는 imageId가 없다(#1098, 공개 카드 이미지는 읽는 길이 달라 무대 프로필은 첫 글자 원). 보이려면 이어받은 카드 응답에 imageId를 싣고 공개 주소로 읽는다.
 */
export const inheritedCharacters = (cards: InheritedCard[], identity: InheritedIdentity[] = []): SimulationCharacter[] => {
  const bodies = new Map(identity.map(({ sourceCardId, targetCardId }) => [sourceCardId, targetCardId]))
  return cards.filter((card) => isCandidate(card.cardType, card.title))
    .map((card) => ({ id: card.id, name: card.title.trim(), aliases: card.aliases, missing: [], ...(bodies.has(card.id) && { person: bodies.get(card.id) }) }))
}

/**
 * 흐름 모드가 미리 고르는 참여 인물: 비트 문장(제목·내용)에 이름이나 별칭이 나오는 인물 카드를 목록 순서대로 6명까지. 필수 인물 문서가 빈 인물은 고를 수 없으니 뺀다(#357).
 * ponytail: 부분 문자열 일치라 조사가 붙은 이름도 잡지만 이름이 다른 낱말의 일부여도 잡힌다. 한 글자 이름은 오탐이 많아 건너뛴다. 작가가 양식에서 고친다.
 */
export function beatCharacterIds(beats: string[], characters: SimulationCharacter[]) {
  const text = beats.join('\n')
  return characters
    .filter((character) => !character.missing.length && [character.name, ...character.aliases].some((name) => name.trim().length >= 2 && text.includes(name.trim())))
    .map((character) => character.id)
    .slice(0, SIM_CHARACTERS_MAX)
}

// 공백을 정리하고 모드에 맞는 필드만 남기며 중복 인물은 한 번만 센다.
const tidy = (start: SimulationStart): SimulationStart => {
  const characterIds = [...new Set(start.characterIds)]
  return start.mode === 'if'
    ? { mode: 'if', premise: start.premise.trim(), characterIds }
    : { mode: 'flow', beats: start.beats.map((beat) => beat.trim()).filter(Boolean), characterIds }
}

/** 시작 값에서 보낼 수 없는 첫 사유. missing은 아직 덜 채운 것(입력하는 동안은 알리지 않는다), 아니면 한도를 넘기거나 잘못된 값이다. */
export function simulationIssue(raw: SimulationStart): { text: string; missing: boolean } | null {
  const start = tidy(raw)
  const missing = (text: string) => ({ text, missing: true })
  const over = (text: string) => ({ text, missing: false })
  if (start.mode === 'if') {
    if (!start.premise) return missing('전제를 한 줄 적어 주세요.')
    if (start.premise.length > SIM_PREMISE_MAX) return over(`전제는 ${SIM_PREMISE_MAX}자까지 적을 수 있어요.`)
  } else {
    if (!start.beats.length) return missing('비트를 하나 이상 정해 주세요.')
    if (start.beats.length > SIM_BEATS_MAX) return over(`비트는 ${SIM_BEATS_MAX}개까지 쓸 수 있어요.`)
    if (start.beats.some((beat) => beat.length > SIM_BEAT_MAX)) return over(`비트는 한 줄에 ${SIM_BEAT_MAX}자까지 적을 수 있어요.`)
  }
  if (!start.characterIds.length) return missing('참여 인물을 1명 이상 골라 주세요.')
  if (start.characterIds.length > SIM_CHARACTERS_MAX) return over(`참여 인물은 ${SIM_CHARACTERS_MAX}명까지 고를 수 있어요.`)
  if (start.characterIds.some((id) => !id || id.length > 100)) return over('참여 인물을 찾을 수 없어요.')
  return null
}

/** 시작 값을 서버 한도에 맞게 다듬는다. 보낼 수 없으면 이유를 던진다. */
export function cleanSimulation(start: SimulationStart): SimulationStart {
  const issue = simulationIssue(start)
  if (issue) throw new Error(issue.text)
  return tidy(start)
}

/** 채팅 대화에 남는 요청 문장(대화 기록의 내 메시지). 비트가 장면 계획에서 왔는지 직접 입력인지도 알린다. */
export const simulationSummary = (start: SimulationStart, source: 'plan' | 'manual' = 'manual') =>
  start.mode === 'if' ? `IF 모드 시뮬레이션: ${start.premise}` : `흐름 모드 시뮬레이션: ${source === 'plan' ? '장면 계획' : '비트'} ${start.beats.length}개`
