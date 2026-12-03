import { cloneElement, isValidElement, useCallback, useEffect, useId, useRef, useState, type FormEvent, type ReactNode, type Ref } from 'react'

import {
  beatLabel, checkKindLabel, checkSummary, evidenceLabel, monologueOwner, monologueOwnerId, samePersonChosen, searchCharacters, SIM_BEATS_MAX, SIM_CHARACTERS_MAX, SIM_PREMISE_MAX,
  type CharacterSimulation, type SimulationStart, type SimulationTurn,
} from '../../../domain/entities/characterSimulation'
import { SCENE_NOTE_MAX, SCENE_TEXT_MAX } from '../../../domain/entities/writingChat'
import { PencilIcon, PlusIcon, TrashIcon } from '../icons'
import { ManuscriptBody } from '../media/MediaPanel'
import { useCardImageUrl } from '../useCardImages'
import { useLinkedWorld, useSimulationSetupViewModel, useStageAvatars } from './useSimulationSetupViewModel'
import type { StageViewModel } from './useSimulationStageViewModel'
import './chat.css'
import './stage.css'

/** 인물 게시판 한 쪽의 줄 수. */
const PEOPLE_PAGE = 5

/**
 * 시작 양식(버튼 진입): 모드를 고르고 IF는 전제, 흐름은 이 회차의 장면 계획(없으면 직접 입력)을 비트로 정하며 참여 인물을 1~6명 고른다.
 * 값은 서버 한도를 도메인(simulationIssue)이 검사한다. 입력하는 동안은 덜 채운 것을 꾸짖지 않고 한도를 넘긴 것만 알린다.
 */
function StartFields({ stage, data, planEpisode, plotLink, startBlocker = '' }: {
  stage: StageViewModel; data: NonNullable<ReturnType<typeof useSimulationSetupViewModel>['ready']>; planEpisode: number | null; plotLink: ReactNode; startBlocker?: string
}) {
  const id = useId()
  const [mode, setMode] = useState<'if' | 'flow'>('if')
  const [premise, setPremise] = useState('')
  // 비트는 번호 붙은 칸 하나에 하나다. 장면 계획이 있으면 그 비트로 채우고 여기서 고칠 수 있다(플롯의 계획은 바뀌지 않는다).
  // key는 지운 칸 뒤의 입력이 자리를 잃지 않게 붙인다.
  const nextKey = useRef(0)
  const rows = (texts: string[]) => (texts.length ? texts : ['', '']).map((text) => ({ key: nextKey.current++, text }))
  const [beats, setBeats] = useState(() => rows(data.beats))
  const planText = data.beats.join('\n')
  const edited = beats.map((beat) => beat.text.trim()).filter(Boolean).join('\n') !== planText
  // 계획이 다시 읽히면(플롯 저장·AI 계획 수정) 고치지 않은 칸만 새 계획으로 바꾼다. 고친 칸은 지킨다.
  const seenPlan = useRef(planText)
  useEffect(() => {
    if (seenPlan.current === planText) return
    const untouched = beats.map((beat) => beat.text.trim()).filter(Boolean).join('\n') === seenPlan.current
    seenPlan.current = planText
    if (untouched) setBeats(rows(data.beats))
  }, [planText]) // eslint-disable-line react-hooks/exhaustive-deps
  const beatList = useRef<HTMLOListElement>(null)
  const focusBeat = (index: number) => requestAnimationFrame(() => beatList.current?.querySelectorAll('textarea')[index]?.focus())
  const addBeat = (after = beats.length - 1) => {
    if (beats.length >= SIM_BEATS_MAX) return
    setBeats((now) => [...now.slice(0, after + 1), { key: nextKey.current++, text: '' }, ...now.slice(after + 1)])
    focusBeat(after + 1)
  }
  const removeBeat = (index: number) => { setBeats((now) => now.filter((_, i) => i !== index)); focusBeat(Math.max(0, index - 1)) }
  // 모드마다 고른 인물을 따로 둔다: 흐름은 장면 계획의 인물을 미리 고르고, IF는 작가가 고른다.
  const [chosen, setChosen] = useState<Record<'if' | 'flow', string[]>>({ if: [], flow: data.characterIds })
  const picked = useRef(false)
  useEffect(() => { if (!picked.current) setChosen(now => ({ ...now, flow: data.characterIds })) }, [data.characterIds])
  // 필수 인물 문서가 빈 인물은 잠겨 있어 고른 값에 들어가지 않는다(문서를 비우는 쪽으로 양식이 다시 읽혀도 서버가 거절할 값을 보내지 않는다, #357).
  const people = data.characters.filter((character) => chosen[mode].includes(character.id) && !character.missing.length)
  const ids = people.map((character) => character.id)
  // 인물 게시판: 검색 버튼(또는 Enter)을 눌러야 거르고, 거르면 첫 쪽으로 간다.
  const [query, setQuery] = useState('')
  const [applied, setApplied] = useState('')
  const [page, setPage] = useState(0)
  const found = searchCharacters(data.characters, applied)
  const pages = Math.ceil(found.length / PEOPLE_PAGE)
  const search = () => { setApplied(query); setPage(0) }
  const fromPlan = mode === 'flow' && data.beats.length > 0 && !edited
  const start: SimulationStart = mode === 'if'
    ? { mode: 'if', premise, characterIds: ids }
    : { mode: 'flow', beats: beats.map((beat) => beat.text), characterIds: ids }
  const problem = stage.issue(start)
  const toggle = (characterId: string) => { if (mode === 'flow') picked.current = true; setChosen((now) => ({
    ...now, [mode]: now[mode].includes(characterId) ? now[mode].filter((other) => other !== characterId) : [...now[mode], characterId],
  })) }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (problem || stage.blocked || stage.pending || startBlocker) return
    void stage.start(start, fromPlan ? 'plan' : 'manual', Object.fromEntries(people.map((character) => [character.id, character.name])))
  }
  return <form className="stage-form" onSubmit={submit}>
    <fieldset className="stage-fieldset">
      <legend>시뮬레이션 방식</legend>
      <div className="stage-modes">
        <label className="stage-mode"><input type="radio" name={`${id}-mode`} checked={mode === 'if'} onChange={() => setMode('if')} />
          <span><b>IF · 만약 ~했다면?</b><small>전제 하나를 두고 인물들이 어떻게 움직이는지 봐요.</small></span></label>
        <label className="stage-mode"><input type="radio" name={`${id}-mode`} checked={mode === 'flow'} onChange={() => setMode('flow')} />
          <span><b>흐름 · 장면 계획을 따라</b><small>정해 둔 비트(장면 계획)를 순서대로 따라가요.</small></span></label>
      </div>
    </fieldset>
    {mode === 'if'
      ? <label className="chat-field">전제
        <input value={premise} maxLength={SIM_PREMISE_MAX} placeholder="예: 만약 카엘이 성문을 열었다면?" onChange={(e) => setPremise(e.target.value)} />
      </label>
      : <div className="stage-plan">
        <fieldset className="stage-fieldset">
          <legend>비트 (순서대로, 최대 {SIM_BEATS_MAX}개)</legend>
          {data.beats.length
            ? <p className="chat-note">{planEpisode}화 장면 계획 {data.beats.length}개를 불러왔어요. 여기서 고쳐도 플롯의 계획은 바뀌지 않아요.
              {edited && <> <button type="button" className="chat-link" onClick={() => { setBeats(rows(data.beats)); focusBeat(0) }}>장면 계획으로 되돌리기</button></>}</p>
            : <p className="chat-note">이 회차의 장면 계획이 없어요. 아래에 비트를 직접 적거나 {plotLink}에서 계획을 만들어 주세요.</p>}
          <ol ref={beatList} className="stage-beat-inputs">{beats.map((beat, i) => <li key={beat.key}>
            <span className="stage-beat-no" aria-hidden="true">{i + 1}</span>
            {/* 계획 비트는 200자까지라 한 줄 입력이면 잘린다: 한 줄로 시작해 글 길이만큼 늘어난다(줄바꿈은 넣지 않고 Enter는 아래 새 칸). */}
            <textarea rows={1} aria-label={`비트 ${i + 1}`} value={beat.text} placeholder={['예: 성문 앞에서 두 사람이 마주친다', '예: 협상이 결렬된다'][i] ?? '다음에 일어날 일'}
              onChange={(e) => { const text = e.target.value.replace(/\n/g, ' '); setBeats((now) => now.map((other) => other.key === beat.key ? { ...other, text } : other)) }}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); addBeat(i) } }} />
            <button type="button" className="stage-beat-remove" aria-label={`비트 ${i + 1} 지우기`} title="지우기" disabled={beats.length === 1} onClick={() => removeBeat(i)}><TrashIcon size={16} /></button>
          </li>)}</ol>
          <button type="button" className="btn sm stage-beat-add" disabled={beats.length >= SIM_BEATS_MAX} onClick={() => addBeat()}><PlusIcon size={14} /> 비트 추가</button>
        </fieldset>
      </div>}
    <fieldset className="stage-fieldset">
      <legend>참여 인물 (1~{SIM_CHARACTERS_MAX}명)</legend>
      {data.characters.length
        ? <>
          <div className="stage-people-search" role="search">
            <input type="search" aria-label="인물 검색" value={query} placeholder="이름·별칭으로 인물 검색"
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.nativeEvent.isComposing) { e.preventDefault(); search() } }} />
            <button type="button" className="btn sm" onClick={search}>검색</button>
          </div>
          {people.length > 0 && <p className="chat-note">고른 인물: {people.map((character) => character.name).join(', ')}</p>}
          {/* 게시판처럼 한 줄에 한 명, 관계가 많은 순(주인공이 위). 한 쪽에 PEOPLE_PAGE명. */}
          {found.length
            ? <ul className="stage-people">{found.slice(page * PEOPLE_PAGE, (page + 1) * PEOPLE_PAGE).map((character) => {
              const same = samePersonChosen(data.characters, ids, character)
              return <li key={character.id}>
                <label><input type="checkbox" checked={ids.includes(character.id)} disabled={!!character.missing.length || (!ids.includes(character.id) && ids.length >= SIM_CHARACTERS_MAX) || same}
                  onChange={() => toggle(character.id)} />{character.name}
                  {character.missing.length
                    ? <small className="chat-note"> 비어 있는 문서: {character.missing.join(', ')} · 세계관 관리 화면에서 채워 주세요</small>
                    : same && <small className="chat-note"> 같은 인물을 이미 골랐어요</small>}</label>
                {character.links !== undefined && <small className="stage-person-meta">관계 {character.links}개</small>}
                <small className="stage-person-meta">모델 · 테라</small>
              </li>
            })}</ul>
            : <p className="chat-note">검색 결과가 없어요.</p>}
          {pages > 1 && <div className="stage-people-pager">
            <button type="button" className="btn sm" disabled={page === 0} onClick={() => setPage(page - 1)}>이전</button>
            <span>{page + 1}/{pages}쪽 · {found.length}명</span>
            <button type="button" className="btn sm" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>다음</button>
          </div>}
        </>
        : data.linked
          ? <p className="chat-note">이 작품에 연결된 세계관에 인물 카드가 없어요. 세계관에 인물을 먼저 만들어 주세요.</p>
          : data.inheritedUpto !== null
            ? <p className="chat-note">이어받은 원작 세계관에 공개된 인물 카드가 없어요. 작품 관리의 세계관 연결에서 내 세계관을 연결해 인물을 만들어 주세요.</p>
            : <><p>연결된 세계관이 없어요.</p><p className="chat-note">작품 관리의 세계관 연결에서 이 작품에 세계관을 연결해 주세요.</p></>}
      {data.inheritedUpto !== null && data.characters.length > 0 && <p className="chat-note">원작 세계관에서 {data.inheritedUpto}화까지 공개된 인물을 이어받았어요(읽기 전용).</p>}
    </fieldset>
    <div className="stage-submit">
      {/* 늘 그려 두는 알림 줄 하나: 선택 수와 시작이 잠긴 이유를 바뀔 때마다 읽는다(새로 생기는 알림 영역은 스크린리더가 놓치기 쉽다).
          덜 채운 칸은 차분하게, 한도 초과·대기 사유는 경고색으로 보인다. */}
      <p className="chat-note" role="status">{ids.length}/{SIM_CHARACTERS_MAX}명 선택
        {problem?.missing && ` · ${problem.text}`}
        {(problem && !problem.missing ? problem.text : startBlocker) && <> · <span className="stage-reason">{problem && !problem.missing ? problem.text : startBlocker}</span></>}
        {stage.blocked && ` · ${stage.blocked}`}</p>
      <button type="submit" className="btn pri" disabled={!!problem || !!stage.blocked || stage.pending || !!startBlocker}>시뮬레이션 시작</button>
    </div>
  </form>
}

function StartForm({ stage, workId, planEpisode, plotLink, plansVersion, startBlocker }: { stage: StageViewModel; workId: string; planEpisode: number | null; plotLink: ReactNode; plansVersion: number; startBlocker: string }) {
  const setup = useSimulationSetupViewModel(workId, planEpisode, plansVersion)
  return <div className="stage-start">
    <h3>어떤 장면을 시뮬레이션할까요?</h3>
    {stage.basisNote && <p className="chat-note">{stage.basisNote}</p>}
    {stage.sceneError && <p className="stage-reason" role="alert">{stage.sceneError}</p>}
    {stage.inputError && <p className="stage-reason" role="alert">{stage.inputError}</p>}
    {stage.answer && <p className="stage-answer" role="status">{stage.answer}</p>}
    {stage.starting && <p className="chat-note" role="status">시뮬레이션을 시작하고 있어요…</p>}
    {(setup.loading || setup.refreshing) && <p className="chat-note" role="status">장면 계획과 인물을 불러오고 있어요…</p>}
    {setup.failed && <div className="chat-error" role="alert"><p>장면 계획과 인물을 불러오지 못했어요.</p><button type="button" className="btn sm" onClick={setup.retry}>다시 불러오기</button></div>}
    {setup.ready && <StartFields stage={stage} data={setup.ready} planEpisode={planEpisode} plotLink={plotLink}
      startBlocker={startBlocker || (setup.refreshing || setup.failed ? '최신 장면 계획을 확인한 뒤 시작할 수 있어요.' : '')} />}
  </div>
}

/** 줄 하나의 검사·근거. 접어 두어 본문 읽기를 방해하지 않는다. */
function Checks({ turn }: { turn: SimulationTurn }) {
  const { passed, violated } = checkSummary(turn.checks)
  return <details className="stage-checks" aria-live="off">
    <summary>검사·근거 · 통과 {passed} · 위반 {violated}</summary>
    {!!turn.checks.length && <ul className="stage-list" aria-label="검사">{turn.checks.map((check, i) => <li key={i} data-passed={check.passed}>
      <b>{checkKindLabel[check.kind]}</b> <span className="stage-verdict">{check.passed ? '통과' : '위반'}</span>{check.detail && ` ${check.detail}`}
    </li>)}</ul>}
    <p className="chat-note">다시 생성 {turn.regenerated}회</p>
    {turn.evidence.length
      ? <ul className="stage-list stage-evidence" aria-label="근거">{turn.evidence.map((e, i) => <li key={i}>{evidenceLabel[e.source]} · {e.ref}</li>)}</ul>
      : <p className="chat-note">찾은 근거가 없어요.</p>}
  </details>
}

type StageAvatars = ReturnType<typeof useStageAvatars>

/**
 * 인물·독백 줄 앞의 동그란 프로필(#1098): 인물 카드의 대표 이미지이고, 이미지가 없거나 읽는 중·읽지 못했거나 데모면 이름 첫 글자 원이다.
 * 이름이 바로 옆에 있어 둘 다 보조 기술에는 숨긴다(이미지 대체 글은 비운다).
 */
function Avatar({ avatars, characterId, name }: { avatars: StageAvatars; characterId: string | null; name: string }) {
  const { url } = useCardImageUrl(avatars.images, characterId ? avatars.imageIds?.get(characterId) : undefined)
  return url
    ? <img className="stage-avatar" src={url} alt="" />
    : <span className="stage-avatar" aria-hidden="true">{Array.from(name)[0]}</span>
}

/**
 * 대본 한 줄: 나레이션은 이탤릭·회색 지문 블록, 독백은 시점 인물 이름 + 속마음 표시의 이탤릭 블록, 인물은 이름 + 말풍선이고 인물·독백 줄은 이름 앞에 프로필을 둔다.
 * 줄마다 수정·다시 말하기가 있다(작가가 고친 줄은 검사 결과가 없다).
 */
function Turn({ turn, stage, workId, episode, lockId, track, avatars }: { turn: SimulationTurn; stage: StageViewModel; workId: string; episode: number; lockId: string; track: (delta: number) => void; avatars: StageAvatars }) {
  const nameId = useId()
  // 고치는 중인 글(null이면 읽는 중). 입력이 닫히면(취소·Esc·저장) 사라지는 입력 대신 이 줄의 수정 버튼에 초점을 돌려준다.
  const [draft, setDraft] = useState<string | null>(null)
  const editButton = useRef<HTMLButtonElement>(null)
  const backToButton = useRef(false)
  useEffect(() => {
    if (draft === null && backToButton.current) { backToButton.current = false; editButton.current?.focus() }
  })
  const close = () => { backToButton.current = true; setDraft(null) }
  // 고치는 입력이 열려 있음을 장면에 알린다(원고 반영을 막으려고). 입력이 닫히거나 이 줄이 사라져도 풀린다.
  const editing = draft !== null
  useEffect(() => { if (!editing) return; track(1); return () => track(-1) }, [editing, track])
  const narration = turn.kind === 'narration'
  const monologue = turn.kind === 'monologue'
  const owner = monologue ? monologueOwner(turn, stage.names) : turn.characterName
  const edited = turn.editedByAuthor && <span className="stage-edited">작가 수정</span>
  const save = async (e: FormEvent) => {
    e.preventDefault()
    if (draft !== null && await stage.edit(turn.index, draft)) close()
  }
  return <li className={`stage-turn${narration ? ' stage-narration' : monologue ? ' stage-monologue' : ''}`} data-kind={turn.kind}>
    {!narration && <Avatar avatars={avatars} characterId={monologue ? monologueOwnerId(turn) : turn.characterId} name={owner} />}
    {narration
      ? <p className="stage-who" id={nameId}><span className="sr-only">나레이션</span>{edited}</p>
      : <p className="stage-who" id={nameId}>{owner}{monologue && <span className="stage-tag">속마음</span>}{edited}</p>}
    {draft !== null
      ? <form className="stage-edit" aria-live="off" onSubmit={save}>
        <label className="sr-only" htmlFor={`${nameId}-edit`}>{narration ? '나레이션' : monologue ? `${owner} 속마음` : owner} 줄 고치기</label>
        <textarea id={`${nameId}-edit`} rows={4} value={draft} maxLength={SCENE_TEXT_MAX} autoFocus readOnly={stage.pending}
          onChange={(e) => setDraft(e.target.value)} onKeyDown={(e) => { if (e.key === 'Escape') close() }} />
        <div className="stage-edit-actions">
          <button type="submit" className="btn sm pri" disabled={!stage.canAct || !draft.trim() || draft.trim() === turn.prose.trim()}>수정 저장</button>
          <button type="button" className="btn sm" onClick={close}>수정 취소</button>
        </div>
        <p className="chat-note">고친 줄은 작가가 쓴 글로 남고 검사 결과는 지워져요. 모델 호출은 없어요.</p>
      </form>
      : <div className="stage-bubble"><ManuscriptBody workId={workId} number={episode} body={turn.prose} /></div>}
    {draft === null && stage.interactive && <div className="stage-actions" aria-live="off">
      <button ref={editButton} type="button" aria-describedby={stage.linesLock ? lockId : nameId} disabled={!stage.canAct}
        aria-label="이 줄 고치기" title="이 줄 고치기" onClick={() => { stage.pause(); setDraft(turn.prose) }}><PencilIcon size={16} /></button>
      <button type="button" aria-describedby={stage.linesLock ? lockId : nameId} disabled={!stage.canAct} onClick={() => void stage.redo(turn.index)}>다시 말하기</button>
    </div>}
    {!turn.editedByAuthor && (turn.kind === 'character' || !!turn.checks.length || !!turn.evidence.length) && <Checks turn={turn} />}
  </li>
}

/**
 * 호스트가 준 플롯 패널 열기 버튼을 이 자리의 이름(`흐름 고치기`)으로 보인다. 호스트가 이동 확인을 맡는 그 버튼을 그대로 쓰되 글자만 바꾼다. 단순한 DOM 요소가 아니면 그대로 둔다.
 * ponytail: 호스트가 `plotLink` 대신 열기 콜백을 넘기게 되면 이 복제를 없앤다.
 */
const asFixFlow = (node: ReactNode) => (isValidElement<{ children?: ReactNode }>(node) && typeof node.type === 'string' ? cloneElement(node, undefined, '흐름 고치기') : node)

/**
 * 비트 거부로 멈춘 장면(#356)의 고치는 길. 거부는 오류가 아니라 기획 쪽 문제라 '이대로 진행'은 없고, 거부한 인물의 설정집 카드나 흐름을 고쳐 다시 시도한다.
 * 카드 편집 화면은 새 탭으로 열어 무대와 쓰던 원고가 그대로 남고, 고친 뒤 재생하면 서버가 세계관을 새로 읽어 쌓은 턴을 지킨 채 그 비트부터 이어 쓴다.
 * 이 작품에 연결한 내 세계관이 없거나(이어받은 원작은 읽기 전용) 거부한 인물을 모르면 카드 링크는 없다.
 */
function BeatRejection({ characterId, workId, plotLink }: { characterId: string | null; workId: string; plotLink: ReactNode }) {
  const { data: worldId, isError } = useLinkedWorld(workId)
  return <div className="stage-fix" role="group" aria-label="고쳐서 다시 시도">
    {!isError && worldId && characterId && <a className="btn sm" href={`/worldstudio/${encodeURIComponent(worldId)}?card=${encodeURIComponent(characterId)}`} target="_blank" rel="noreferrer">설정집에서 고치기</a>}
    {asFixFlow(plotLink)}
    <p className="chat-note">설정집을 고친 뒤 재생하면 거부했던 비트부터 다시 시도해요. 흐름을 고쳤다면 장면을 끝내고 새 시뮬레이션으로 다시 시작해 주세요.</p>
  </div>
}

/** 진행 중이거나 끝난 장면: 대본(실시간 추가·자동 스크롤) → 진행 조작·끼어들기 → 원고 반영 또는 결과. */
function Scene({ stage, sim, workId, episode, plotLink }: { stage: StageViewModel; sim: CharacterSimulation; workId: string; episode: number; plotLink: ReactNode }) {
  const id = useId()
  const avatars = useStageAvatars(workId)
  const [note, setNote] = useState('')
  const script = useRef<HTMLDivElement>(null)
  const pinned = useRef(true)
  // 새 줄이 붙으면, 맨 아래에서 읽던 대본만 따라 내려간다(위로 올려 읽는 중이면 그대로 둔다).
  const draftKey = stage.drafts.map((item) => `${item.index}\0${item.prose}\0${item.statusText}`).join('\n')
  useEffect(() => {
    const el = script.current
    if (el && pinned.current) el.scrollTop = el.scrollHeight
  }, [stage.rows.length, draftKey])
  const lockId = `${id}-lock`
  const holdId = `${id}-hold`
  // 열려 있는 줄 수정 입력 수. 고치는 줄의 새 글은 아직 서버 장면에 없어, 그 상태로 반영하면 화면과 다른 옛 장면이 붙는다.
  const [editing, setEditing] = useState(0)
  const track = useCallback((delta: number) => setEditing((n) => n + delta), [])
  return <>
    {sim.premise && <p className="stage-premise">{sim.premise}</p>}
    {!!sim.beats.length && <ol className="stage-beats" aria-label="흐름 비트">{sim.beats.map((beat) => <li key={beat.index} data-status={beat.status}>{beat.text}<span>{beatLabel[beat.status]}</span></li>)}</ol>}
    {sim.notice && <p className="chat-note stage-notice" role="status">{sim.notice}</p>}
    <div ref={script} className="stage-script"
      onScroll={(e) => { const el = e.currentTarget; pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80 }}>
      <ol className="stage-turns" aria-label="장면 대본" aria-live="polite">
        {stage.rows.map((row, i) => row.kind === 'note'
          ? <li key={`note-${i}`} className="stage-note"><b>작가 끼어들기</b> <span>{row.note.text}</span></li>
          : row.kind === 'pov'
            ? <li key={`pov-${i}`} className="stage-pov">{row.text}</li>
            : <Turn key={`turn-${row.turn.index}`} turn={row.turn} stage={stage} workId={workId} episode={episode} lockId={lockId} track={track} avatars={avatars} />)}
      </ol>
      {!!stage.drafts.length && <ol className="stage-drafts" aria-label="쓰는 중인 초안" aria-live="off" aria-busy="true">
        {stage.drafts.map((item) => {
          const narration = item.kind === 'narration'
          const monologue = item.kind === 'monologue'
          return <li key={item.index} className={`stage-draft${narration ? ' stage-narration' : monologue ? ' stage-monologue' : ''}`} data-kind={item.kind}>
            {!narration && <Avatar avatars={avatars} characterId={monologue ? monologueOwnerId(item) : item.characterId} name={item.speaker} />}
            <p className="stage-who">{narration ? <span className="sr-only">{item.speaker}</span> : <>{item.speaker}{monologue && <span className="stage-tag">속마음</span>}</>}</p>
            <div className="stage-bubble"><ManuscriptBody workId={workId} number={episode} body={item.prose} /></div>
            <p className="stage-draft-status">{item.statusText}</p>
          </li>
        })}
      </ol>}
      {!stage.rows.length && !stage.drafts.length && <p className="chat-note">아직 만들어진 장면이 없어요.</p>}
    </div>
    {stage.stopText && <p className="stage-reason"><b>{sim.status === 'stopped' ? '멈춘 이유' : '실패 이유'}</b> {stage.stopText}</p>}
    {stage.rejection && <BeatRejection characterId={stage.rejection.characterId} workId={workId} plotLink={plotLink} />}
    {stage.hint && <p className="chat-note" role="status">{stage.hint}</p>}
    {stage.linesLock && <p id={lockId} className="chat-note">{stage.linesLock}</p>}
    {stage.live && <div className="stage-controls" role="group" aria-label="장면 진행">
      <button type="button" className="btn sm" disabled={!stage.playing && !!stage.blocked} onClick={stage.playing ? stage.pause : stage.play}>{stage.playing ? '일시정지' : '재생'}</button>
      <button type="button" className="btn sm" disabled={stage.finishing || (!stage.pending && !!stage.blocked)} onClick={stage.finish}>{stage.finishing ? '끝내는 중…' : '장면 끝내기'}</button>
    </div>}
    {stage.interactive && <>
      <form className="stage-note-form" onSubmit={(e) => { e.preventDefault(); if (stage.leaveNote(note)) setNote('') }}>
        <label htmlFor={`${id}-note`}>끼어들기 <small>다음 턴부터 반영돼요</small></label>
        <input id={`${id}-note`} value={note} maxLength={SCENE_NOTE_MAX} placeholder="예: 이때 카엘이 갑자기 문을 걷어찬다" onChange={(e) => setNote(e.target.value)} />
        <button type="submit" className="btn sm" disabled={!note.trim()}>남기기</button>
      </form>
      {stage.queued && <p className="stage-queued" role="status">다음 턴에 반영할 끼어들기: “{stage.queued}” <button type="button" className="chat-link" aria-label="끼어들기 취소" onClick={stage.clearNote}>취소</button></p>}
    </>}
    {stage.approvable && <section className="stage-review" aria-label="원고 반영">
      <p className="stage-review-title">이 장면을 {stage.target}에 반영할까요?</p>
      <p className="chat-note">승인하면 이 장면이 {stage.target} 뒤에 이어 붙어요. 이어 붙는 글은 약 {stage.approveChars.toLocaleString('ko-KR')}자예요. 반영하기 전에는 원고가 바뀌지 않고, 반영하지 않아도 장면은 대화에 남아요.</p>
      <div className="stage-review-actions">
        <button type="button" className="btn pri" disabled={!stage.canAct || editing > 0} aria-describedby={editing > 0 ? holdId : undefined} onClick={() => void stage.approve()}>원고에 반영</button>
        <button type="button" className="btn" disabled={!stage.canAct} onClick={() => void stage.decline()}>반영하지 않기</button>
        <button type="button" className="btn" disabled={!stage.canAct} onClick={() => void stage.continueScene()}>장면 이어 가기</button>
      </div>
      {editing > 0 && <p id={holdId} className="chat-note">고치는 줄을 저장하거나 취소하면 원고에 반영할 수 있어요.</p>}
      {stage.queued && <p className="chat-note">끼어들기는 장면 이어 가기에만 실려요.</p>}
    </section>}
    {stage.result && <p className="stage-result" role="status">{stage.result}</p>}
    {!stage.live && !stage.approvable && !stage.pending && <button type="button" className="btn sm stage-again" onClick={stage.compose}>새 시뮬레이션</button>}
  </>
}

/**
 * 집필실 중앙의 시뮬레이션 무대(#58, 모달 아님: 열려 있는 동안 편집기를 대신한다). 서버→화면은 기존 SSE, 화면→서버 조작은 resume 요청이다.
 * 나레이션은 메인 에이전트(나레이터)가, 인물 줄은 인물 에이전트가 쓰고 작가가 줄을 고치거나 그 줄만 다시 말하게 할 수 있다.
 * 상태는 모두 stage(ViewModel)가 정하고, 장면이 없으면 시작 양식을 보인다.
 * planEpisode는 흐름 비트를 읽는 열린 회차, episode는 본문 서식(이미지 표식) 해석용 회차, plotLink는 장면 계획을 만드는 곳으로 가는 링크(호스트가 이동 확인을 맡는다).
 * headingRef는 호스트가 사용자가 무대를 연 때만 제목으로 초점을 옮기려고 받는다(저절로 열린 무대는 초점을 빼앗지 않는다).
 */
export function SimulationStage({ stage, workId, episode, planEpisode, plotLink, headingRef, onClose, hidden = false, plansVersion = 0, startBlocker = '' }: {
  stage: StageViewModel; workId: string; episode: number; planEpisode: number | null; plotLink: ReactNode; headingRef?: Ref<HTMLHeadingElement>; onClose: () => void; hidden?: boolean; plansVersion?: number; startBlocker?: string
}) {
  const id = useId()
  const sim = stage.showForm ? null : stage.simulation
  return <section hidden={hidden} className="stage" aria-labelledby={`${id}-h`}>
    <header className="stage-head">
      <h2 id={`${id}-h`} ref={headingRef} tabIndex={-1}>인물 시뮬레이션 무대</h2>
      {sim && <span className="stage-status" data-status={stage.statusKey}>{stage.statusText}</span>}
      <button type="button" className="btn sm" onClick={onClose}>무대 닫기</button>
    </header>
    {stage.error && <div className="chat-error" role="alert"><p>{stage.error}</p><button type="button" className="btn sm" onClick={stage.reload}>다시 불러오기</button></div>}
    {sim ? <Scene stage={stage} sim={sim} workId={workId} episode={episode} plotLink={plotLink} /> : <StartForm stage={stage} workId={workId} planEpisode={planEpisode} plotLink={plotLink} plansVersion={plansVersion} startBlocker={startBlocker} />}
  </section>
}
