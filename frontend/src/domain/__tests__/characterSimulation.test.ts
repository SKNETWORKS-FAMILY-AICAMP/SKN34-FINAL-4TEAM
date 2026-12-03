import { describe, expect, it } from 'vitest'

import { beatCharacterIds, beatRejection, characterNames, checkSummary, cleanSimulation, modeLabel, monologueOwner, monologueOwnerId, inheritedCharacters, planBeats, povLabel, sceneLine, sceneProse, sceneRows, sceneSummary, simulationIssue, samePersonChosen, rankByLinks, searchCharacters, simulationSummary, statusLabel, stopReasonText, worldCharacters, type CharacterSimulation, type SimulationCharacter, type SimulationStart, type SimulationTurn } from '../entities/characterSimulation'
import type { StudioSetting } from '../entities/studioWorld'

const turn = (index: number, prose: string, checks: SimulationTurn['checks'] = []): SimulationTurn =>
  ({ index, kind: 'character', pov: 'omniscient', characterId: `c${index}`, characterName: `인물${index}`, prose, checks, regenerated: 0, evidence: [], editedByAuthor: false })
const narration = (index: number, prose = '성문은 닫혀 있었다.'): SimulationTurn =>
  ({ index, kind: 'narration', pov: 'omniscient', characterId: null, characterName: '나레이션', prose, checks: [], regenerated: 0, evidence: [], editedByAuthor: false })
const speak = (index: number, prose = '"열어라."'): SimulationTurn => turn(index, prose)
const scene = (extra: Partial<CharacterSimulation> = {}): CharacterSimulation =>
  ({ mode: 'flow', premise: null, beats: [], turns: [], notes: [], status: 'completed', stopReason: null, ...extra })

describe('장면 본문', () => {
  it('턴의 지문·대사를 빈 줄로 이어 승인 때 초안 뒤에 붙는 글과 같게 만든다', () => {
    const text = sceneProse(scene({ turns: [turn(0, '카엘이 문을 밀었다.\n"누구냐."'), turn(1, '"저예요."')] }))
    expect(text).toBe('카엘이 문을 밀었다.\n"누구냐."\n\n"저예요."')
  })

  it('턴이 없으면 빈 글이다', () => {
    expect(sceneProse(scene())).toBe('')
  })
})

describe('검사 요약', () => {
  it('통과와 위반 수를 센다', () => {
    const checks = [
      { kind: 'knowledge_leak', passed: true, detail: '' },
      { kind: 'voice_mix', passed: false, detail: '말투가 섞였어요.' },
      { kind: 'relation', passed: true, detail: '' },
    ] as const
    expect(checkSummary([...checks])).toEqual({ passed: 2, violated: 1 })
    expect(checkSummary([])).toEqual({ passed: 0, violated: 0 })
  })
})

describe('모드·상태 표시 문구', () => {
  it('IF 모드는 전제를, 흐름 모드는 끝낸 비트 수와 전체 비트 수를 보인다', () => {
    expect(modeLabel(scene({ mode: 'if', premise: '카엘이 성문을 열었다면?' }))).toBe('IF 전제')
    const beats = [
      { index: 0, text: '성문 대면', status: 'done' }, { index: 1, text: '협상', status: 'rejected' }, { index: 2, text: '퇴각', status: 'pending' },
    ] as const
    expect(modeLabel(scene({ beats: [...beats] }))).toBe('흐름 비트 진행 1/3')
    expect(modeLabel(scene({ beats: [] }))).toBe('흐름 비트 진행 0/0')
  })

  it('상태를 한국어로 부른다', () => {
    expect(statusLabel).toEqual({ running: '진행 중', paused: '다음 턴 대기', completed: '완료', stopped: '멈춤', failed: '실패' })
  })

  it('말풍선 요약은 상태와 턴·검사 수를 알리고 끝나지 않은 장면을 완료처럼 꾸미지 않는다', () => {
    const turns = [turn(0, 'a', [{ kind: 'voice_mix', passed: false, detail: 'x' }, { kind: 'relation', passed: true, detail: '' }]), turn(1, 'b', [{ kind: 'beat', passed: true, detail: '' }])]
    expect(sceneSummary(scene({ turns }))).toBe('완료 · 장면 2턴 · 검사 통과 2 · 위반 1')
    expect(sceneSummary(scene({ turns: turns.slice(0, 1), status: 'stopped' }))).toBe('멈춤 · 장면 1턴 · 검사 통과 1 · 위반 1')
  })
})

describe('무대 대본(#58 무대)', () => {
  it('나레이션과 인물 줄을 순서대로 빈 줄로 이어 승인 때 초안 뒤에 붙는 글과 같게 만든다', () => {
    expect(sceneProse(scene({ turns: [narration(0, '성문이 닫혀 있었다.'), turn(1, '"열어라."')] }))).toBe('성문이 닫혀 있었다.\n\n"열어라."')
  })

  it('끼어들기 기록을 그 직전 턴 바로 뒤에 두고, 첫 턴 전·마지막 턴 뒤의 기록도 잃지 않는다', () => {
    const rows = sceneRows(scene({
      turns: [narration(0, '밤이었다.'), turn(1, '"누구냐."'), turn(2, '"저예요."')],
      notes: [{ afterTurn: 2, text: '끝에' }, { afterTurn: -1, text: '시작 전에' }, { afterTurn: 0, text: '나레이션 뒤에' }, { afterTurn: 9, text: '없는 턴 뒤에' }],
    }))
    expect(rows.map((row) => (row.kind === 'turn' ? `턴${row.turn.index}` : row.kind === 'note' ? `메모:${row.note.text}` : '구분선')))
      .toEqual(['메모:시작 전에', '턴0', '메모:나레이션 뒤에', '턴1', '턴2', '메모:끝에', '메모:없는 턴 뒤에'])
  })

  it('턴도 메모도 없으면 빈 대본이다', () => {
    expect(sceneRows(scene())).toEqual([])
  })

  it('채팅 한 줄은 상태와 턴 수만 알리고, 턴 사이 대기도 진행 중으로 읽힌다', () => {
    const turns = [narration(0, 'a'), turn(1, 'b')]
    expect(sceneLine(scene({ turns, status: 'running' }))).toBe('시뮬레이션 진행 중 · 2턴')
    expect(sceneLine(scene({ turns, status: 'paused' }))).toBe('시뮬레이션 진행 중 · 2턴')
    expect(sceneLine(scene({ turns, status: 'completed' }))).toBe('시뮬레이션 완료 · 2턴')
    expect(sceneLine(scene({ turns: turns.slice(0, 1), status: 'stopped' }))).toBe('시뮬레이션 멈춤 · 1턴')
    expect(sceneLine(scene({ turns: [], status: 'failed' }))).toBe('시뮬레이션 실패 · 0턴')
  })

  it('말풍선 요약은 턴 사이 대기 장면도 완료로 꾸미지 않는다', () => {
    expect(sceneSummary(scene({ turns: [narration(0, 'a')], status: 'paused' }))).toBe('다음 턴 대기 · 장면 1턴 · 검사 통과 0 · 위반 0')
  })
})

describe('독백·시점(#58 무대)', () => {
  const mono = (index: number, prose: string, pov: SimulationTurn['pov'], extra: Partial<SimulationTurn> = {}): SimulationTurn =>
    ({ ...narration(index, prose), kind: 'monologue', characterId: 'c1', characterName: '카엘', pov, ...extra })
  const names: Record<string, string> = { c1: '카엘', c2: '리안' }

  it('시점을 전지적·3인칭 제한·1인칭으로 이름 붙이고, 이름을 모르는 인물은 인물로 부른다', () => {
    expect(povLabel('omniscient', (id) => names[id])).toBe('전지적')
    expect(povLabel('limited:c1', (id) => names[id])).toBe('카엘 시점(3인칭)')
    expect(povLabel('first:c2', (id) => names[id])).toBe('리안 1인칭')
    expect(povLabel('limited:x9', (id) => names[id])).toBe('인물 시점(3인칭)')
    expect(povLabel('first:x9', () => undefined)).toBe('인물 1인칭')
  })

  it('시점이 바뀌는 줄 앞에만 구분선을 넣고 처음 시점이 전지적이면 구분선이 없다(전지적이 기본이다)', () => {
    const rows = sceneRows(scene({ turns: [
      narration(0, '밤이었다.'), mono(1, '문이 열리면 끝이다.', 'limited:c1'), speak(2), mono(3, '또 속으로.', 'limited:c1'), narration(4, '해가 떴다.'),
    ] }))
    expect(rows.map((row) => (row.kind === 'turn' ? `턴${row.turn.index}` : row.kind === 'pov' ? row.text : '메모')))
      .toEqual(['턴0', '시점: 카엘 시점(3인칭)', '턴1', '시점: 전지적', '턴2', '시점: 카엘 시점(3인칭)', '턴3', '시점: 전지적', '턴4'])
  })

  it('처음부터 제한 시점이면 첫 줄 앞에 구분선을 보이고, 시점이 그대로면 줄마다 반복하지 않는다', () => {
    const rows = sceneRows(scene({ turns: [mono(0, '속으로.', 'first:c1'), mono(1, '또.', 'first:c1')] }))
    expect(rows.map((row) => (row.kind === 'pov' ? row.text : '줄'))).toEqual(['시점: 카엘 1인칭', '줄', '줄'])
  })

  it('구분선과 끼어들기 기록이 함께 있어도 일어난 순서를 지킨다', () => {
    const rows = sceneRows(scene({ turns: [narration(0), mono(1, '속으로.', 'limited:c1')], notes: [{ afterTurn: 0, text: '비가 쏟아진다' }] }))
    expect(rows.map((row) => (row.kind === 'turn' ? `턴${row.turn.index}` : row.kind === 'pov' ? '구분선' : '메모')))
      .toEqual(['턴0', '메모', '구분선', '턴1'])
  })

  it('인물 이름은 인물 줄·독백 줄이 알려 주고, 아직 말하지 않은 인물은 시작 양식에서 고른 이름으로 채운다', () => {
    const sim = scene({ turns: [narration(0), speak(1)] })
    expect(characterNames(sim)).toEqual({ c1: '인물1' })
    const first = scene({ turns: [{ ...narration(0), pov: 'limited:c2' }] })
    expect(sceneRows(first, { c2: '리안' })[0]).toEqual({ kind: 'pov', text: '시점: 리안 시점(3인칭)' })
    expect(sceneRows(first)[0]).toEqual({ kind: 'pov', text: '시점: 인물 시점(3인칭)' })
    // 서버가 알려 준 이름이 양식에서 고른 이름보다 먼저다.
    expect(characterNames(scene({ turns: [mono(0, '속으로.', 'limited:c1')] }), { c1: '옛 이름' })).toEqual({ c1: '카엘' })
  })

  it('독백 줄의 주인은 그 줄이 가리키는 인물이고, 없으면 시점 인물의 이름이며, 끝내 모르면 인물이다', () => {
    expect(monologueOwner(mono(1, '속으로.', 'limited:c1'), {})).toBe('카엘')
    expect(monologueOwner(mono(1, '속으로.', 'limited:c2', { characterId: null, characterName: '나레이션' }), names)).toBe('리안')
    expect(monologueOwner(mono(1, '속으로.', 'first:c9', { characterId: null, characterName: '나레이션' }), names)).toBe('인물')
    expect(monologueOwner(mono(1, '속으로.', 'omniscient', { characterId: null, characterName: '나레이션' }), names)).toBe('인물')
  })

  // 프로필 이미지(#1098)는 이 주인 카드의 대표 이미지다: 이름과 같은 사람을 가리켜야 하므로 이름을 정하는 규칙과 같은 순서로 정한다.
  it('독백 줄의 주인 인물 id는 그 줄이 가리키는 인물이 먼저이고, 없으면 시점 인물이며, 전지적이면 없다', () => {
    expect(monologueOwnerId(mono(1, '속으로.', 'limited:c2'))).toBe('c1')
    expect(monologueOwnerId(mono(1, '속으로.', 'limited:c2', { characterId: null }))).toBe('c2')
    expect(monologueOwnerId(mono(1, '속으로.', 'first:c9', { characterId: null }))).toBe('c9')
    expect(monologueOwnerId(mono(1, '속으로.', 'omniscient', { characterId: null }))).toBeNull()
  })

  it('독백 줄도 승인 때 초안 뒤에 붙는 장면 본문에 순서대로 들어간다', () => {
    expect(sceneProse(scene({ turns: [narration(0, '밤이었다.'), mono(1, '문이 열리면 끝이다.', 'limited:c1'), speak(2, '"누구냐."')] })))
      .toBe('밤이었다.\n\n문이 열리면 끝이다.\n\n"누구냐."')
  })
})

describe('장면 계획 → 흐름 비트(버튼 진입)', () => {
  const plan = (title: string, content: string, extra: Partial<Parameters<typeof planBeats>[0][number]> = {}) =>
    ({ kind: 'scene' as const, episodeNumber: 3, title, content, ...extra })

  it('열린 회차의 장면 계획만 목록 순서대로 `제목: 내용` 비트로 쓰고, 플롯·다른 회차·회차 없는 계획은 뺀다', () => {
    expect(planBeats([
      plan('성문 대면', '카엘이 성문 앞에서 리안과 마주친다.'),
      plan('전체 줄거리', '플롯은 비트가 아니다.', { kind: 'plot', episodeNumber: null }),
      plan('다른 회차', '2화의 장면', { episodeNumber: 2 }),
      plan('회차 없음', '아직 배치 전', { episodeNumber: null }),
      plan('협상', '두 사람이 조건을 흥정한다.'),
    ], 3)).toEqual(['성문 대면: 카엘이 성문 앞에서 리안과 마주친다.', '협상: 두 사람이 조건을 흥정한다.'])
  })

  it('내용이 비면 제목만 쓰고, 비트는 200자로 자르며(글자 한가운데를 가르지 않는다) 최대 8개만 쓴다', () => {
    const long = planBeats([plan('긴 장면', '가'.repeat(300)), plan('이모지', `${'나'.repeat(197)}😀😀`), plan('제목만', '  ')], 3)
    expect(long[0]).toHaveLength(200)
    expect(long[0].startsWith('긴 장면: 가')).toBe(true)
    expect(long[1].length).toBeLessThanOrEqual(200)
    expect(long[1].endsWith('\uD83D')).toBe(false)
    expect(long[2]).toBe('제목만')
    const many = planBeats(Array.from({ length: 10 }, (_, i) => plan(`장면${i}`, '내용')), 3)
    expect(many).toHaveLength(8)
    expect(many[7]).toBe('장면7: 내용')
  })

  it('저장 순서가 다른 플롯에 걸쳐도 비트를 같은 순서로 만들고 끊긴 회차는 쓰지 않는다', () => {
    expect(planBeats([plan('뒤', '', { position: 2 }), plan('앞', '', { position: 0 }), plan('끊김', '', { position: 1, episodeMissing: true })], 3)).toEqual(['앞', '뒤'])
  })

  it('회차를 모르거나 장면 계획이 없으면 비트가 없다', () => {
    expect(planBeats([plan('가', '1')], null)).toEqual([])
    expect(planBeats([], 3)).toEqual([])
  })
})

describe('연결 세계관의 인물 카드(시작 양식 후보)', () => {
  // 서버는 simulation.characterIds를 연결 WorldStudio의 활성 인물 카드 id로 검증한다(레거시 설정집 id가 아니다).
  // 기본은 IDENTITY.md(본문)·SOUL.md가 있고 GOAL.md는 비어 있는 인물이다(GOAL은 선택이라 그래도 완전한 인물이다).
  const card = (id: string, title: string, entityType: string, aliases?: string[], docs: { text?: string; soul?: string } = {}) =>
    ({ item: { id, title, kind: 'entity', entityType, text: docs.text ?? `${title} 본문` }, characterDocs: { soul: docs.soul ?? `${title} 말투`, goal: '', episodes: {} }, userCategory: '', tags: [], aliases }) as unknown as StudioSetting
  const link = (id: string, subjectId: string, targetId: string, polarity = 'asserted') =>
    ({ item: { id, kind: 'relation', predicate: 'identity_of', subjectId, targetId, polarity, title: '', entityType: null }, userCategory: '', tags: [] }) as unknown as StudioSetting
  const people: SimulationCharacter[] = [
    { id: 'c1', name: '카엘', aliases: [], missing: [] }, { id: 'c2', name: '리안', aliases: ['붉은 검사'], missing: [] }, { id: 'c3', name: '도윤', aliases: ['윤'], missing: [] }, { id: 'c4', name: '리', aliases: [], missing: [] },
  ]

  it('인물 카드만 카드 id·이름·별칭으로 고르고, 장소·사건·규칙 카드와 이름 없는 카드는 뺀다', () => {
    const rule = { item: { id: 'r1', title: '성문 규칙', kind: 'rule', entityType: null }, userCategory: '', tags: [] } as unknown as StudioSetting
    expect(worldCharacters([
      card('c1', ' 카엘 ', 'character', ['검은 기사']), card('p1', '성문', 'location'), card('c2', '리안', 'character'), rule, card('c3', '   ', 'character'),
    ])).toEqual([{ id: 'c1', name: '카엘', aliases: ['검은 기사'], missing: [] }, { id: 'c2', name: '리안', aliases: [], missing: [] }])
  })

  // Fork 자기 회차는 연결 세계관이 없어도 원작 세계관을 읽기 전용으로 이어받는다(#365). 서버가 공개 카드·기준 회차로 이미 거른 카드를 준다.
  it('이어받은 카드에서 인물 카드만 id·이름·별칭으로 고르고, 장소·이름 없는 카드와 나레이터 카드는 뺀다(연결 세계관 후보와 같은 규칙)', () => {
    expect(inheritedCharacters([
      { id: 'c1', title: ' 카엘 ', cardType: 'character', aliases: ['검은 기사'] }, { id: 'p1', title: '성문', cardType: 'location', aliases: [] },
      { id: 'c2', title: '   ', cardType: 'character', aliases: [] }, { id: 'n1', title: '나레이터 — 홍길동전', cardType: 'character', aliases: [] },
      { id: 'c3', title: '리안', cardType: 'character', aliases: [] },
    ])).toEqual([{ id: 'c1', name: '카엘', aliases: ['검은 기사'], missing: [] }, { id: 'c3', name: '리안', aliases: [], missing: [] }])
    expect(inheritedCharacters([])).toEqual([])
  })

  // #357·#624: 필수 인물 문서(IDENTITY.md·SOUL.md)가 빈 인물은 고를 수 없다. GOAL.md는 선택이다. 서버(AI 시작 검증)도 같은 규칙으로 거절한다.
  it('IDENTITY.md·SOUL.md가 빈 인물 카드는 비어 있는 문서의 파일 이름을 missing에 담고, GOAL.md가 비어도(기본 카드) 담지 않는다', () => {
    expect(worldCharacters([
      card('a', '가', 'character', [], { soul: '' }), card('b', '나', 'character', [], { text: ' ' }),
      card('c', '다', 'character', [], { text: '', soul: '' }), card('d', '라', 'character'),
    ]).map((c) => c.missing)).toEqual([['SOUL.md'], ['IDENTITY.md'], ['IDENTITY.md', 'SOUL.md'], []])
  })

  // 대규모 세계관(#1038)은 카드 목록만 받아 인물 문서를 모른다: 비었다고 잠그지 않고 서버 시작 검증에 맡긴다.
  it('본문을 아직 받지 않은 가벼운 인물 카드는 비어 있는 문서로 잠그지 않는다', () => {
    const lite = { ...card('a', '가', 'character', [], { text: '', soul: '' }), lite: true as const }
    expect(worldCharacters([lite]).map((c) => c.missing)).toEqual([[]])
  })

  it('인물 후보를 관계가 많은 순으로 세우고(같으면 원래 순서) 관계 수를 단다', () => {
    const people: SimulationCharacter[] = [
      { id: 'a', name: '가', aliases: [], missing: [] }, { id: 'b', name: '나', aliases: [], missing: [] }, { id: 'c', name: '다', aliases: [], missing: [] },
    ]
    expect(rankByLinks(people, { b: 5, c: 5, a: 1 }).map((c) => [c.id, c.links])).toEqual([['b', 5], ['c', 5], ['a', 1]])
    expect(rankByLinks(people, null).map((c) => c.id)).toEqual(['a', 'b', 'c'])
  })

  it('검색어로 이름·별칭을 찾는다(앞뒤 공백·대소문자 무시, 비우면 전체)', () => {
    const people: SimulationCharacter[] = [
      { id: 'h', name: 'Harry 포터', aliases: ['살아남은 아이'], missing: [] }, { id: 'r', name: '론 위즐리', aliases: [], missing: [] },
    ]
    expect(searchCharacters(people, ' harry ').map((c) => c.id)).toEqual(['h'])
    expect(searchCharacters(people, '살아남은').map((c) => c.id)).toEqual(['h'])
    expect(searchCharacters(people, '  ').map((c) => c.id)).toEqual(['h', 'r'])
  })

  it('다른 이름 카드는 본체와 합친 문서로 판정한다: 자기 SOUL이 없어도 본체의 SOUL이 있으면 되고, 본체의 SOUL이 비면 다른 이름 카드도 막힌다', () => {
    const mask = card('mask', '승상', 'character', [], { soul: '' })
    const missing = (body: ReturnType<typeof card>) => worldCharacters([mask, body, link('r1', 'mask', 'body')]).map((c) => [c.id, c.missing])
    expect(missing(card('body', '홍길동', 'character'))).toEqual([['mask', []], ['body', []]])
    expect(missing(card('body', '홍길동', 'character', [], { soul: '' }))).toEqual([['mask', ['SOUL.md']], ['body', ['SOUL.md']]])
    expect(worldCharacters([card('mask', '승상', 'character', [], { text: '' }), card('body', '홍길동', 'character'), link('r1', 'mask', 'body')]).map((c) => c.missing)).toEqual([['IDENTITY.md'], []]) // 본문(IDENTITY)은 그 카드 자신의 것이다
  })

  it('이어받은 원작 세계관의 인물은 SOUL·GOAL이 작가용이라 이어받지 않으므로 비어 있는 문서로 보지 않는다(서버도 IDENTITY만 본다)', () => {
    expect(inheritedCharacters([{ id: 'c1', title: '카엘', cardType: 'character', aliases: [] }]).map((c) => c.missing)).toEqual([[]])
  })

  // 「동일 인물」(#485): 다른 이름 카드는 본체와 한 사람이라 둘을 함께 고를 수 없다. 서버도 거절하지만 양식이 먼저 막는다.
  it('다른 이름 카드의 후보에 본체 카드 id를 달고, 같은 사람의 다른 카드는 하나를 고른 뒤에는 고를 수 없다', () => {
    const cards = [card('mask', '승상', 'character'), card('body', '홍길동', 'character'), card('mask2', '재상', 'character'), card('other', '왕', 'character')]
    const candidates = worldCharacters([...cards, link('r1', 'mask', 'body'), link('r2', 'mask2', 'body')])
    expect(candidates.map((c) => [c.id, c.person])).toEqual([['mask', 'body'], ['body', undefined], ['mask2', 'body'], ['other', undefined]])
    expect(samePersonChosen(candidates, ['mask'], candidates[1])).toBe(true)   // 본체
    expect(samePersonChosen(candidates, ['mask'], candidates[2])).toBe(true)   // 같은 본체의 다른 가면
    expect(samePersonChosen(candidates, ['mask'], candidates[3])).toBe(false)  // 다른 사람
    expect(samePersonChosen(candidates, ['mask'], candidates[0])).toBe(false)  // 이미 고른 카드 자신은 풀 수 있다
    expect(samePersonChosen(candidates, [], candidates[1])).toBe(false)
    expect(worldCharacters([...cards, link('r3', 'mask', 'body', 'denied')]).every((c) => c.person === undefined)).toBe(true) // 부정은 이은 것이 아니다
  })

  it('이어받은 세계관의 「동일 인물」 쌍으로도 다른 이름 카드의 후보에 본체 카드 id를 달아 같은 사람을 함께 고르지 못하게 한다', () => {
    const cards = [
      { id: 'k1', title: '승상', cardType: 'character', aliases: [] }, { id: 'k2', title: '홍길동', cardType: 'character', aliases: [] },
      { id: 'k3', title: '리안', cardType: 'character', aliases: [] },
    ]
    const candidates = inheritedCharacters(cards, [{ sourceCardId: 'k1', targetCardId: 'k2' }])
    expect(candidates.map((c) => [c.id, c.person])).toEqual([['k1', 'k2'], ['k2', undefined], ['k3', undefined]])
    expect(samePersonChosen(candidates, ['k2'], candidates[0])).toBe(true)
    expect(samePersonChosen(candidates, ['k2'], candidates[2])).toBe(false)
    expect(inheritedCharacters(cards).every((c) => c.person === undefined)).toBe(true) // 이어받은 관계를 모르면 묶지 않는다
  })

  // #1098: 무대 인물 줄의 프로필 이미지는 인물 카드의 대표 이미지(imageId)다. 가벼운 카드(대규모 세계관)도 imageId를 실어 온다.
  // 이어받은 원작 세계관(Fork)의 인물은 공개 카드 이미지를 읽는 길이 달라 후보에 달지 않는다(그 인물은 이름 첫 글자 원).
  it('인물 카드의 대표 이미지 id를 후보에 달고(가벼운 카드도), 이미지 없는 카드와 이어받은 원작 세계관의 인물에는 달지 않는다', () => {
    const lite = { ...card('c2', '리안', 'character'), lite: true as const, imageId: 'img-2' }
    const candidates = worldCharacters([{ ...card('c1', '카엘', 'character'), imageId: 'img-1' }, lite, card('c3', '도윤', 'character')])
    expect(candidates.map((c) => [c.id, c.imageId])).toEqual([['c1', 'img-1'], ['c2', 'img-2'], ['c3', undefined]])
    expect('imageId' in candidates[2]).toBe(false) // 이미지가 없으면 키 자체가 없다(기존 후보 모양 그대로)
    expect(inheritedCharacters([{ id: 'k1', title: '카엘', cardType: 'character', aliases: [] }]).some((c) => 'imageId' in c)).toBe(false)
  })

  it('인물 카드가 없으면 후보가 없다', () => {
    expect(worldCharacters([])).toEqual([])
    expect(worldCharacters([card('p1', '성문', 'location')])).toEqual([])
  })

  // 서버(simulation/service.py)는 제목이 '나레이터'로 시작하는 카드를 인물이 아니라 문체 지침으로 보고 스냅샷에서 뺀다(NFC → trim → 시작 일치, 카드 유형 무관).
  it('제목이 나레이터로 시작하는 카드는 인물 후보가 아니다(NFC·앞 공백도 서버와 같게)', () => {
    const decomposed = '나레이터 — 흑길동전'.normalize('NFD')
    expect(decomposed).not.toBe('나레이터 — 흑길동전')
    expect(worldCharacters([
      card('n1', '나레이터 — 흑길동전', 'character'), card('n2', '나레이터', 'character'), card('n3', '  나레이터 문체', 'character'),
      card('n4', decomposed, 'character'), card('c1', '카엘', 'character'), card('c2', '이 나레이터', 'character'),
    ])).toEqual([{ id: 'c1', name: '카엘', aliases: [], missing: [] }, { id: 'c2', name: '이 나레이터', aliases: [], missing: [] }])
  })

  it('비트 문장에 이름이나 별칭이 나오는 인물을 목록 순서대로 고른다(조사가 붙어도 잡는다)', () => {
    expect(beatCharacterIds(['성문 대면: 카엘이 성문 앞에서 마주친다.', '협상: 붉은 검사는 물러서지 않는다.'], people)).toEqual(['c1', 'c2'])
    expect(beatCharacterIds(['도윤은 말없이 서 있다.'], people)).toEqual(['c3'])
  })

  it('필수 인물 문서가 빈 인물은 비트에 이름이 나와도 미리 고르지 않는다(흐름 모드 사전 선택도 같은 규칙)', () => {
    const locked: SimulationCharacter[] = [{ ...people[0], missing: ['SOUL.md'] }, people[1]]
    expect(beatCharacterIds(['카엘과 리안이 마주친다.'], locked)).toEqual(['c2'])
  })

  it('이름이 나오지 않으면 비워 두고, 오탐이 많은 한 글자 이름·별칭은 고르지 않는다', () => {
    expect(beatCharacterIds(['두 사람이 조건을 흥정한다. 윤기가 흐르는 검, 그리고 리본.'], people)).toEqual([])
    expect(beatCharacterIds([], people)).toEqual([])
    expect(beatCharacterIds(['카엘이 온다.'], [])).toEqual([])
  })

  it('고르는 인물은 6명까지다(목록 앞쪽부터)', () => {
    const many = Array.from({ length: 8 }, (_, i): SimulationCharacter => ({ id: `c${i}`, name: `인물${i}`, aliases: [], missing: [] }))
    expect(beatCharacterIds([many.map((c) => c.name).join(' ')], many)).toEqual(['c0', 'c1', 'c2', 'c3', 'c4', 'c5'])
  })
})

describe('비트 거부로 멈춘 장면(#356)', () => {
  const stopped = (over: Partial<CharacterSimulation> = {}): CharacterSimulation => ({
    mode: 'flow', premise: null, turns: [], notes: [], status: 'stopped', stopReason: 'beat_rejected',
    beats: [{ index: 0, text: '성문 대면', status: 'rejected', rejectedBy: 'c1' }, { index: 1, text: '협상', status: 'pending' }], ...over,
  })

  it('멈춘 이유가 beat_rejected이면 거부한 비트가 가리키는 인물 카드 id를 돌려준다', () => {
    expect(beatRejection(stopped())).toEqual({ characterId: 'c1' })
  })

  it('거부 표시에 인물 id가 없는 옛 결과는 id 없이 거부로만 알리고, 거부로 멈춘 장면이 아니면 null이다', () => {
    expect(beatRejection(stopped({ beats: [{ index: 0, text: '성문 대면', status: 'rejected' }] }))).toEqual({ characterId: null })
    expect(beatRejection(stopped({ beats: [{ index: 0, text: '성문 대면', status: 'rejected', rejectedBy: null }] }))).toEqual({ characterId: null })
    expect(beatRejection(stopped({ stopReason: 'check_failed' }))).toBeNull()
    expect(beatRejection(stopped({ status: 'paused', stopReason: null }))).toBeNull() // 설정집을 고쳐 다시 시도해 이어진 장면
  })
})

describe('시뮬레이션 시작 값(cleanSimulation)', () => {
  const ifStart = (extra: Partial<Extract<SimulationStart, { mode: 'if' }>> = {}): SimulationStart => ({ mode: 'if', premise: '만약 카엘이 성문을 열었다면?', characterIds: ['c1'], ...extra })
  const flowStart = (extra: Partial<Extract<SimulationStart, { mode: 'flow' }>> = {}): SimulationStart => ({ mode: 'flow', beats: ['성문 대면: 마주친다'], characterIds: ['c1', 'c2'], ...extra })

  it('앞뒤 공백을 지우고 모드에 맞는 필드만 남기며 중복 인물은 한 번만 보낸다', () => {
    expect(cleanSimulation(ifStart({ premise: '  만약 카엘이 성문을 열었다면?  ', characterIds: ['c1', 'c1', 'c2'] })))
      .toEqual({ mode: 'if', premise: '만약 카엘이 성문을 열었다면?', characterIds: ['c1', 'c2'] })
    expect(cleanSimulation(flowStart({ beats: [' 성문 대면 ', '   ', '협상'] }))).toEqual({ mode: 'flow', beats: ['성문 대면', '협상'], characterIds: ['c1', 'c2'] })
  })

  it('IF는 전제(1~500자), 흐름은 비트(1~8개·각 200자)가 있어야 한다', () => {
    expect(() => cleanSimulation(ifStart({ premise: '   ' }))).toThrow('전제를 한 줄 적어 주세요.')
    expect(() => cleanSimulation(ifStart({ premise: 'ㅁ'.repeat(501) }))).toThrow('전제는 500자까지')
    expect(cleanSimulation(ifStart({ premise: 'ㅁ'.repeat(500) }))).toMatchObject({ mode: 'if' })
    expect(() => cleanSimulation(flowStart({ beats: [' ', ''] }))).toThrow('비트를 하나 이상')
    expect(() => cleanSimulation(flowStart({ beats: Array.from({ length: 9 }, () => '장면') }))).toThrow('비트는 8개까지')
    expect(() => cleanSimulation(flowStart({ beats: ['ㅁ'.repeat(201)] }))).toThrow('비트는 한 줄에 200자까지')
    expect(cleanSimulation(flowStart({ beats: ['ㅁ'.repeat(200)] }))).toMatchObject({ mode: 'flow' })
  })

  it('참여 인물은 1~6명이고 인물 번호가 비었거나 100자를 넘으면 보내지 않는다', () => {
    expect(() => cleanSimulation(ifStart({ characterIds: [] }))).toThrow('참여 인물을 1명 이상')
    expect(() => cleanSimulation(ifStart({ characterIds: ['c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7'] }))).toThrow('참여 인물은 6명까지')
    expect(cleanSimulation(ifStart({ characterIds: ['c1', 'c2', 'c3', 'c4', 'c5', 'c6'] }))).toMatchObject({ mode: 'if' })
    expect(() => cleanSimulation(ifStart({ characterIds: [''] }))).toThrow('참여 인물을 찾을 수 없어요.')
    expect(() => cleanSimulation(ifStart({ characterIds: ['x'.repeat(101)] }))).toThrow('참여 인물을 찾을 수 없어요.')
  })

  it('아직 덜 채운 값(전제·비트·인물 없음)과 한도를 넘긴 값을 구분해 알려, 입력하는 동안은 덜 채운 것을 꾸짖지 않을 수 있다', () => {
    expect(simulationIssue(ifStart())).toBeNull()
    expect(simulationIssue(ifStart({ premise: '' }))).toEqual({ text: '전제를 한 줄 적어 주세요.', missing: true })
    expect(simulationIssue(flowStart({ beats: [] }))).toMatchObject({ missing: true })
    expect(simulationIssue(ifStart({ characterIds: [] }))).toMatchObject({ missing: true })
    expect(simulationIssue(ifStart({ premise: 'ㅁ'.repeat(501) }))).toMatchObject({ missing: false })
    expect(simulationIssue(flowStart({ beats: ['ㅁ'.repeat(201)] }))).toMatchObject({ missing: false })
    expect(simulationIssue(ifStart({ characterIds: ['1', '2', '3', '4', '5', '6', '7'] }))).toMatchObject({ missing: false })
  })

  it('요청 문장은 모드와 비트 출처(장면 계획·직접 입력)를 한 줄로 알린다', () => {
    expect(simulationSummary(ifStart())).toBe('IF 모드 시뮬레이션: 만약 카엘이 성문을 열었다면?')
    expect(simulationSummary(flowStart({ beats: ['a', 'b', 'c'] }), 'plan')).toBe('흐름 모드 시뮬레이션: 장면 계획 3개')
    expect(simulationSummary(flowStart({ beats: ['a', 'b'] }), 'manual')).toBe('흐름 모드 시뮬레이션: 비트 2개')
  })
})

describe('멈춘 이유 문구(stopReason 코드)', () => {
  it('서버가 주는 코드를 사람이 읽을 문구로 바꾸고, 모르는 코드는 장면이 멈췄다고만 알린다', () => {
    expect(stopReasonText('check_failed')).toBe('검사를 통과하지 못했어요')
    expect(stopReasonText('beat_rejected')).toBe('인물이 비트를 거부했어요')
    expect(stopReasonText('turn_limit')).toBe('턴 한도(12)에 닿았어요 · 장면 끝내기로 반영할 수 있어요')
    expect(stopReasonText('call_limit')).toBe('호출 한도에 닿아 멈췄어요')
    expect(stopReasonText('brand_new_code')).toBe('장면이 멈췄어요')
    expect(stopReasonText('')).toBe('장면이 멈췄어요')
  })
})
