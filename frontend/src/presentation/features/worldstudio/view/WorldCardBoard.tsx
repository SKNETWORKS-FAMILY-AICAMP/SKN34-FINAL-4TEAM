import { Fragment, useEffect, useId, useRef, useState } from 'react'

import { categoryChoices } from '../../../../domain/entities/cardCategory'
import { republishedMemoryReviews } from '../../../../domain/entities/characterDocs'
import { cardTypeOf, cardTypes } from '../../../../domain/entities/studioCards'
import { beyondNovel, cardRevealEpisode, invalidReveal, missingEpisodeNote, REVEAL_EPISODE_ERROR, revealBeyondNovelError, visibleRelationCount, type StudioSetting } from '../../../../domain/entities/studioWorld'
import { revealEpisodeInput } from '../../../../domain/entities/worldStudioWriting'
import type { CardStatus } from '../../../../domain/entities/worldReview'
import { Go } from '../../../shared/Go'
import { KindChip } from '../../../shared/KindChip'
import { type BoardRow } from '../../../shared/worldBoard'
import { PageControls } from '../../../shared/PageControls'
import { pageItems } from '../../../shared/pageItems'
import { hideAllCards, publishAllCards, revealLabel, setCardReveal, shownPublicly, visibleSelection } from '../viewmodel/cardVisibility'
import { importedSource } from '../../../shared/importCards'
import { labelOf } from '../../../shared/settingBoard'
import type { CardPane } from '../viewmodel/cardPanels'
import { BOARD_SORTS, useCardBoard } from '../viewmodel/useCardBoard'
import type { CardImages } from '../../../shared/useCardImages'
import { LARGE_WORLD_UNSUPPORTED, LITE_ORDER_NOTE } from '../viewmodel/useWorldStudioViewModel'
import type { useWorldStudioViewModel } from '../viewmodel/useWorldStudioViewModel'
import { cardPath } from '../../worlds/worldDetail'
import { CardCategoryNotice } from './CardCategoryNotice'
import { CardThumb } from './WorldCardImage'
import { CardWikiPreview } from './WorldCardPreview'
import { CountMark } from './CountMark'
import { NewCardMenu } from './NewCardMenu'
import { WorldImportSheet } from './WorldImportSheet'

type VM = ReturnType<typeof useWorldStudioViewModel>

/** 상태 칩 하나: 보이는 글, 읽는 이름, 눌렀을 때 그 카드의 편집 화면이 열릴 본문 화면(활동 막대의 탭). */
type StatusChip = { text: string; name: string; pane: CardPane }
/** 원고로 세계관을 만들거나 업데이트할 때 이름이 같은 카드가 둘 이상이라 작가 확인을 남긴 카드(`needsReview`)의 칩이다. 보완 상태(`CardStatus`)가 아니라 카드의 표시값이라 상태가 없는 카드에도 붙는다. */
const reviewChip = (title: string): StatusChip => ({ text: '확인 필요', name: `${title} 확인 필요 보기`, pane: 'doc' })
const statusChips = (title: string, status: CardStatus): StatusChip[] => [
  ...(status.cleanup ? [{ text: '정리 필요', name: `${title} 정리 필요 보기`, pane: 'doc' as const }] : []),
  ...(status.unlinked ? [{ text: '연결 필요', name: `${title} 연결 필요 보기`, pane: 'relations' as const }] : []),
  ...(status.order ? [{ text: `공개 순서 ${status.order}`, name: `${title} 공개 순서 ${status.order}건 보기`, pane: 'order' as const }] : []),
  ...(status.opinions ? [{ text: `AI 의견 ${status.opinions}`, name: `${title} AI 의견 ${status.opinions}건 보기`, pane: 'doc' as const }] : []),
]

/** 상태 칸의 칩들(눌러서 그 카드의 편집 화면을 칩에 맞는 화면으로 연다). 줄까지 올라가 미리보기를 여닫지 않게 누름은 줄에 닿지 않는다. */
function StatusChips({ chips, onOpen }: { chips: StatusChip[]; onOpen: (pane: CardPane) => void }) {
  return (
    <span className="world-status">
      {chips.map((chip) => <button key={chip.text} type="button" className="world-todo world-status-chip" aria-label={chip.name} onClick={(e) => { e.stopPropagation(); onOpen(chip.pane) }}>{chip.text}</button>)}
    </span>
  )
}

/**
 * 게시판 한 줄. 줄(마우스)이나 제목 버튼(키보드·주 컨트롤)을 누르면 그 줄 바로 아래에 미리보기가 열리고 닫힌다(관리자 표의 행 선택과 같은 `tr.click`·`tr.sel`). 편집 화면은 미리보기의 `수정하기`가 연다. 제목 옆 `[n]`은 공개 설정집과 같은 관계·연결 수다(넓은 표에서는 연결 칸이 같은 수를 보이므로 CSS가 가리고, 읽는 사람에게는 글로 남는다).
 * 맨 앞 체크박스는 공개 설정을 한 번에 바꿀 카드를 고르고(미리보기를 열지 않는다), `공개` 칸은 그 카드의 공개 설정이다(`N화부터`·`작가 전용`, 소설이 연결되지 않은 세계관은 저장값과 상관없이 모든 카드가 `공개`, 연결된 소설에 없는 회차는 `작가 전용`에 이유를 마우스 올림 글(`title`)로 단다, DEC-53). 연결되지 않은 세계관은 공개 설정을 바꿀 수 없어 맨 앞 선택 칸도 없다. 다른 세계관에서 가져온 카드는 `가져옴`과 출처를 제목 아래에 보인다.
 * 보완 상태는 제목 옆이 아니라 `상태` 칸에 칩으로 모인다(알리기만 하고 이 표시 때문에 저장·확정이 막히지는 않는다, 없으면 —): 인물의 필수 문서(IDENTITY.md·SOUL.md, GOAL.md는 선택) 가운데 비어 있는 것이 있으면 `정리 필요`,
 * 사건·사물이 어느 인물과도 승인된 관계로 이어지지 않았으면 `연결 필요`, 이 카드의 글에 더 늦게 공개되는 카드의 이름이 나오면 `공개 순서 N`(DEC-53, N은 경고 건수), 마지막 AI 검토가 남긴 지적이 있으면 `AI 의견 N`, 원고로 세계관을 만들거나 업데이트할 때 이름이 같은 카드가 둘 이상이라 작가 확인을 남긴 카드(`needsReview`: 보완 상태가 아니라 카드의 표시값이라 `보완 필요` 필터·건수에는 들어가지 않는다)는 `확인 필요`다.
 * 칩을 누르면 미리보기를 거치지 않고 그 카드의 편집 화면이 칩에 맞는 화면(활동 막대 탭: 정리 필요·AI 의견·확인 필요는 문서, 연결 필요는 관계, 공개 순서는 공개 순서)으로 열린다.
 * 본문이 좁으면 번호·분류·요약·연결 칸이 숨는다(world-studio.css의 컨테이너 규칙). 그때 분류와 요약을 잃지 않도록 제목 아래 한 줄(`.world-row-sub`)에도 두고, 넓은 본문에서는 CSS가 그 줄을 숨긴다.
 * 760px 이하에서는 상태 칸도 숨고 같은 칩이 제목 아래 한 줄(`.world-row-status`)로 보인다(`.world-row-sub`처럼 CSS만으로 둘 중 하나만 보이므로 브라우저의 접근성 트리에는 늘 한 벌이다. 화면 테스트는 CSS가 없어 두 벌이 다 있으니 상태 칸에서 칩을 찾는다).
 */
function Row({ row, setting, status, images, picked, linked, limit, countsKnown, previewing, previewId, onPick, onOpen, onToggle }: { row: BoardRow; setting?: StudioSetting; status?: CardStatus; images: CardImages; picked: boolean; linked: boolean; limit?: number; countsKnown: boolean; previewing: boolean; previewId: string; onPick: (id: string, on: boolean) => void; onOpen: (id: string, pane: CardPane) => void; onToggle: (id: string) => void }) {
  const reveal = setting && cardRevealEpisode(setting)
  const late = linked && reveal !== undefined && beyondNovel(reveal, limit) // 연결된 소설에 없는 회차로 정해진 카드
  const chips = status ? statusChips(row.title, status) : []
  if (setting?.needsReview) chips.push(reviewChip(row.title))
  if (setting && republishedMemoryReviews(setting).length) {
    chips.push({ text: '기억 확인 필요', name: `${row.title} 회차 기억 확인 보기`, pane: 'doc' })
  }
  // 줄 전체가 미리보기를 여닫으므로, 자기 일이 따로 있는 컨트롤(체크박스·상태 칩)은 줄까지 올라가지 않게 한다(관리자 표의 행 선택과 같은 방식).
  const open = (pane: CardPane) => onOpen(row.cardId, pane)
  return (
    <tr className={'click' + (previewing ? ' sel' : '')} onClick={() => onToggle(row.cardId)}>
      {linked && <td className="col-pick" onClick={(e) => e.stopPropagation()}><label className="world-pick"><input type="checkbox" checked={picked} onChange={(e) => onPick(row.cardId, e.target.checked)} /><span className="sr-only">{row.title} 선택</span></label></td>}
      <td className="col-no">{row.no || '–'}</td>
      <td className="col-kind"><KindChip kind={row.kind} label={row.type} /></td>
      <td className="col-title">
        <CardThumb images={images} imageId={setting?.imageId} />
        <button type="button" data-card={row.cardId} aria-label={`${row.title} ${row.type}`} aria-expanded={previewing} aria-controls={previewing ? previewId : undefined} onClick={(e) => { e.stopPropagation(); onToggle(row.cardId) }}>{row.title}</button>
        {countsKnown && row.badge > 0 && <span className="worlds-badge"><span className="world-count" aria-hidden="true">[{row.badge}]</span><span className="sr-only">{row.kind === '인물' ? '관계' : '연결'} {row.badge}개</span></span>}
        {!countsKnown && <span className="worlds-badge world-count"><CountMark count={null} /></span>}
        {setting?.importedFrom && <><span className="worlds-badge">가져옴</span><small className="world-imported-from">{importedSource(setting.importedFrom)}</small></>}
        {chips.length > 0 && <span className="world-row-status"><StatusChips chips={chips} onOpen={open} /></span>}
        <span className="world-row-sub"><KindChip kind={row.kind} label={row.type} />{row.text && <span>{row.text}</span>}</span>
      </td>
      <td className="col-status">{chips.length > 0 ? <StatusChips chips={chips} onOpen={open} /> : <><span aria-hidden="true">—</span><span className="sr-only">없음</span></>}</td>
      <td className="col-sum">{row.text}</td>
      <td className="col-vis" data-public={shownPublicly(reveal, linked, limit)} title={late ? missingEpisodeNote(reveal) : undefined}>{revealLabel(reveal, linked, limit)}</td>
      <td className="col-num">{countsKnown ? row.connections : <CountMark count={null} />}</td>
    </tr>
  )
}

/**
 * 고른 줄 바로 아래에 펼쳐지는 미리보기(한 칸짜리 줄): 공개 카드 페이지와 같은 위키 모양의 문서(`CardWikiPreview`: 정보 상자·번호 목차·접이식 본문·카드별 관계도·접힌 관계 자세히 보기, 지금 초안의 값이라 작가 전용 카드도 그대로)와
 * `수정하기`(편집 화면 `?card=`), `공개 화면 보기`(공개된 설정이고 세계관이 공개 목록에 있을 때만, 새 탭), `닫기`다. 문서 안의 설정 링크·관계도 이웃은 그 카드의 편집 화면을 연다([onOpen]).
 * 모든 폭에서 줄 바로 아래 인라인이라 오른쪽 AI 채팅 레일과 다투지 않고 표 폭도 줄지 않는다. 표의 행이 아니라 줄 안의 덩어리라 `presentation`이다(표 읽기 쪽은 데이터 줄만 센다).
 * 열릴 때 한 번 그 구획이 화면에 들어오게 가장 가까운 만큼만 스크롤한다(줄이 첫 화면 아래쪽이면 `수정하기`가 화면 밖이라 눌러도 반응이 없는 것처럼 보였다). 긴 문서는 CSS가 높이를 제한해 문서 안에서 스크롤하므로 버튼은 늘 보인다.
 * `Esc`는 미리보기 안 어디서든 닫고 제목으로 초점을 돌려준다(`닫기`와 같다).
 * ponytail: 게시판 폭이 1,000px 이상(채팅 닫힘 + 사이드바 접힘 + 1440px 이상)일 때의 옆 패널(표 | 미리보기)은 만들지 않는다. 필요해지면 `@container worlds-board (min-width:1000px)`에서 이 줄을 sticky 옆 칸으로 옮긴다.
 */
function RowPreview({ id, row, setting, settings, linked, limit, publicPath, images, onOpen, onClose, relationsUnavailable, loadRelations, loadError }: { id: string; row: BoardRow; setting?: StudioSetting; settings: readonly StudioSetting[]; linked: boolean; limit?: number; publicPath: string | null; images: CardImages; onOpen: (id: string) => void; onClose: () => void; relationsUnavailable?: boolean; loadRelations?: (cardId: string) => Promise<StudioSetting[]>; loadError?: string }) {
  const section = useRef<HTMLElement>(null)
  useEffect(() => { section.current?.scrollIntoView?.({ block: 'nearest' }) }, []) // 미리보기는 열릴 때마다 새로 그려진다(jsdom에는 scrollIntoView가 없다)
  return (
    <tr className="world-row-preview" role="presentation">
      <td colSpan={linked ? 8 : 7} role="presentation">
        <section ref={section} id={id} className="world-preview" aria-label={`${row.title} 미리보기`} onKeyDown={(e) => { if (e.key === 'Escape') onClose() }}>
          {setting && <CardWikiPreview settings={settings} setting={setting} row={row} linked={linked} limit={limit} images={images} onOpen={onOpen} relationsUnavailable={relationsUnavailable} loadRelations={loadRelations} loadError={loadError} />}
          <div className="world-preview-actions">
            <button type="button" className="btn pri sm" onClick={() => onOpen(row.cardId)}>수정하기</button>
            {publicPath && <Go to={publicPath} target="_blank" rel="noopener noreferrer" className="btn sm">공개 화면 보기</Go>}
            <button type="button" className="btn sm" onClick={onClose}>닫기</button>
          </div>
        </section>
      </td>
    </tr>
  )
}

/**
 * 설정집 게시판(관리 모드의 설정집 보기, 작성 모드의 설정 카드 단계). 공개 설정집과 같은 게시판으로, 왼쪽 분류 메뉴 + 오른쪽 검색·정렬·결과 수·`다른 세계관에서 가져오기`·`+ 새 설정`을 둔 도구줄 아래 표(선택·번호·분류·제목[연결 수]·상태·요약·공개·연결, 8칸)다.
 * `onPreviewEdit`은 미리보기의 `수정하기`로 편집 화면에 들어갈 때 그 카드 id를 알려, 편집기가 미리보기 탭으로 시작하게 한다(레일·새 설정 같은 다른 입구는 알리지 않는다).
 * 내용 편집은 여기서 하지 않는다: 행(제목)을 누르면 그 줄 아래에 미리보기가 열리고(한 번에 하나, 편집 화면에 다녀와도 열린 채), 미리보기의 `수정하기`나 새 설정을 만들면 집필실 같은 편집 화면(`WorldCardStudio`, 주소 `?card=`)이 열리고, 삭제도 거기서 한다.
 * 편집 화면에서 돌아오면 그 카드의 행 제목에 초점이 가고, 미리보기를 닫으면 제목으로 초점이 돌아온다.
 * 설정 카드는 기본 작가 전용이고(DEC-53) 소설이 연결된 세계관만 공개 설정을 게시판에서 한 번에 바꾼다: 이 줄은 접힌 `공개 범위 한 번에 바꾸기` 한 줄로 시작해 행을 고르면 펼쳐지고, 지금 보는 쪽에서 행을 골라 `선택 공개`·`선택 비공개`로 바꾸거나(쪽·분류·보완 필요·검색·정렬이 바뀌면 고른 것이 모두 풀린다)
 * 필터·쪽과 상관없이 세계관의 모든 설정 카드를 `전체 공개`·`전체 비공개`로 바꾼다. 상태 문구는 `N/M쪽 · 이 쪽에서 K개 선택 · 전체 T개`(T는 필터와 상관없는 세계관의 설정 카드 수로, 분류 메뉴의 `전체`와 같다)다.
 * 회차를 한 번 입력받아(기본 1화) 고른 카드 모두에 같은 'N화부터 공개'를 정하며, 연결된 소설의 마지막 회차(`vm.episodeLimit`)를 넘는 회차는 받지 않고(`이 소설은 N화까지 있어요.`, 공개 버튼이 잠긴다) 소설에 회차가 없으면 입력 없이 `회차를 쓰면 공개 회차를 정할 수 있어요.`만 보인다(결정 5). `선택 비공개`·`전체 비공개`는 회차가 필요 없어 회차가 없는 소설에서도 보인다.
 * 연결되지 않은 세계관은 지우지 않은 카드가 모두 공개라(저장된 공개 회차는 무시한다) 이 줄도 선택 칸도 그리지 않는다(DEC-53 보완). 초안 변경이라 저장과 확정 버전을 거쳐야 공개 화면에 반영된다.
 * 바꾸면 한 일을 상태 문구로 알리고(`현재 페이지 설정 N개를 …로 뒀어요.`, `모든 설정 N개를 …로 뒀어요.`), 고른 것이 풀리거나 모두 그 설정이 돼 누른 버튼이 잠기므로 초점은 표 머리의 `보이는 설정 모두 선택`으로 옮긴다. 일부만 고른 동안 그 체크박스는 중간 상태다.
 * `다른 세계관에서 가져오기`는 가져오기 시트(`WorldImportSheet`)를 연다(닫히면 시트가 초점을 이 버튼으로 돌려준다).
 * 카드가 하나도 없으면 안내는 표 안 한 줄뿐이다. 카드가 아닌 기존 항목(관계·메모·분류 확인)은 표 아래 접힌 목록에서 열 수 있다.
 */
export function WorldCardBoard({ vm, onPreviewEdit }: { vm: VM; onPreviewEdit?: (id: string) => void }) {
  const world = vm.editing!
  const board = useCardBoard(vm, { showEmptyKinds: true })
  const emptyType = cardTypes.find((type) => type.label === board.emptyKind)
  // 빈 분류의 '첫 설정 추가'는 그 분류의 기본 유형을 쓰지만 새 설정 메뉴와 같은 규칙을 따른다: 운영자가 숨긴 유형이거나 카테고리 목록을 아직 읽지 못했으면(기본 8종으로 대신하지 않는다) 잠근다.
  const { categories } = board.cardCategories
  const emptyAddable = !!emptyType && !!categories && categoryChoices(categories).some((category) => category.code === emptyType.id)
  const addFirstCard = () => {
    if (!emptyType || !emptyAddable) return
    const id = vm.addCard(emptyType.id)
    if (id) {
      vm.setCardQuery('')
      vm.editCard(id)
    }
  }
  const search = useRef<HTMLInputElement>(null)
  const table = useRef<HTMLTableSectionElement>(null)
  const byId = new Map(world.settings.map((s) => [s.item.id, s]))
  // 고른 카드는 지금 보는 쪽의 것이다(쪽 단위): 쪽·분류·보완 필요·검색어·정렬이 바뀌면 모두 풀어, 안 보이는 쪽·필터에 고른 것이 남아 바뀌는 것처럼 보이지 않게 한다. 공개 범위를 바꿔도 푼다.
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set())
  const view = `${board.paged.page}|${board.kind}|${board.todo}|${board.sort}|${vm.cardQuery}`
  const [seen, setSeen] = useState(view)
  if (seen !== view) { setSeen(view); setSelected(new Set()) }
  // 일괄 공개 줄은 접혀 시작한다. 줄을 고르면 펼쳐지고(고른 것이 풀려도 접지 않아 한 일의 알림이 남는다) 직접 여닫을 수도 있다.
  const [bulkOpen, setBulkOpen] = useState(false)
  const picked = visibleSelection(board.paged.items, selected)
  const visiblePicked = picked.length
  const selectionText = `${board.paged.page + 1}/${board.paged.pages}쪽 · 이 쪽에서 ${picked.length}개 선택 · 전체 ${board.total}개`
  // 방금 한 일괄 변경의 결과 문구. 그 변경이 만든 초안 그대로일 때만 보이고(다른 수정·저장으로 초안이 바뀌면 낡은 말이 된다), 다시 고르면 지운다.
  const [done, setDone] = useState<{ text: string; settings: StudioSetting[] } | null>(null)
  const head = useRef<HTMLInputElement>(null)
  const select = (next: (current: ReadonlySet<string>) => ReadonlySet<string>, opens = false) => {
    setDone(null)
    if (opens) setBulkOpen(true)
    setSelected(next)
  }
  const pick = (id: string, on: boolean) => select((current) => new Set(on ? [...current, id] : [...current].filter((other) => other !== id)), on)
  // 일괄 공개는 소설이 연결된 세계관만 쓴다(연결되지 않은 세계관은 줄 자체를 그리지 않는다). 회차는 한 번 입력받고(기본 1화), 쓸 수 없는 값이거나 연결된 소설의 마지막 회차(limit)를 넘으면 공개 버튼이 잠기고 이유를 알린다(결정 5).
  const linked = !!vm.linkedWorkId
  const limit = vm.episodeLimit
  const episodeId = useId()
  const [episodeText, setEpisodeText] = useState('1')
  const typed = revealEpisodeInput(episodeText)
  const late = typed !== undefined && beyondNovel(typed, limit)
  const episode = typed !== undefined && !invalidReveal({ revealFromEpisode: typed }) && !late ? typed : undefined
  const episodeError = episode !== undefined ? '' : late && limit !== undefined ? revealBeyondNovelError(limit) : REVEAL_EPISODE_ERROR
  const change = (on: boolean) => {
    if (unsupported) return
    const next = setCardReveal(world.settings, new Set(picked), on ? episode : undefined)
    if (next !== world.settings) vm.patch({ settings: next })
    setDone({ text: `현재 페이지 설정 ${picked.length}개를 ${on ? `${episode}화부터 공개` : '비공개'}로 뒀어요.`, settings: next })
    setSelected((current) => { const next = new Set(current); for (const id of picked) next.delete(id); return next })
    head.current?.focus()
  }
  const allPublic = episode === undefined ? world.settings : publishAllCards(world.settings, episode)
  const allHidden = hideAllCards(world.settings)
  // 전체 공개·전체 비공개는 고른 줄·필터·쪽과 상관없이 세계관의 모든 설정 카드를 바꾼다(공개 회차가 필요 없는 전체 비공개는 소설에 회차가 없어도 쓴다).
  const changeAll = (next: StudioSetting[], text: string) => {
    if (unsupported) return
    vm.patch({ settings: next })
    setDone({ text, settings: next })
    head.current?.focus()
  }
  // 일부만 고른 상태는 속성이 없어 DOM에 직접 표시한다.
  useEffect(() => {
    if (head.current) head.current.indeterminate = visiblePicked > 0 && visiblePicked < board.paged.items.length
  })
  const [importing, setImporting] = useState(false)
  // 미리보기는 한 번에 한 줄이고, 게시판은 편집 화면 뒤에서도 지우지 않아 편집 화면에 다녀와도 열린 채다.
  const [preview, setPreview] = useState('')
  const previewBase = useId()
  const lockId = useId()
  const unsupportedId = useId()
  const unsupported = vm.largeWorld ? LARGE_WORLD_UNSUPPORTED : ''
  const locked = !!vm.writeLock
  const countsKnown = visibleRelationCount(world.relationshipStatus, 0) !== null
  const toggle = (id: string) => {
    setPreview((current) => (current === id ? '' : id))
    if (preview !== id) void vm.ensureCard(id)
  }
  const closePreview = (id: string) => {
    setPreview('')
    table.current?.querySelector<HTMLElement>(`[data-card="${id}"]`)?.focus()
  }
  // 미리보기의 수정하기·본문의 설정 링크·관계도의 이웃은 같은 입구다: 읽던 글에서 넘어가므로 편집기가 미리보기 탭으로 시작한다(onPreviewEdit).
  const openFromPreview = (id: string) => { onPreviewEdit?.(id); vm.editCard(id) }
  const reveal = (id: string) => { const setting = byId.get(id); return setting && cardRevealEpisode(setting) }
  // 편집 화면을 보는 동안 그 카드를 기억했다가, 돌아오면(또는 되돌리기로 카드가 돌아오면) 그 행으로 초점을 옮긴다. 행이 없으면(필터 밖·삭제) 검색 칸으로 옮긴다.
  const back = useRef('')
  useEffect(() => {
    if (vm.selected) { back.current = vm.selected; return }
    const id = back.current
    if (!id) return
    const index = board.rows.findIndex((row) => row.cardId === id)
    if (index >= 0 && Math.floor(index / 50) !== board.paged.page) { board.setPage(Math.floor(index / 50)); return }
    back.current = ''
    ;(table.current?.querySelector<HTMLElement>(`[data-card="${id}"]`) ?? search.current)?.focus()
  })
  const legacy = world.settings.filter((s) => ['relation', 'review', 'note'].includes(cardTypeOf(s.item)))
  const [legacyPage, setLegacyPage] = useState(0)
  const legacyItems = pageItems(legacy, legacyPage, 50)
  const undo = () => {
    const id = vm.undoCardDeletion()
    if (id) back.current = id
  }
  return (
    <fieldset className="world-fields" disabled={vm.busy}>
      <legend className="sr-only">설정집</legend>
      {vm.writeLock && <p id={lockId} className="small muted">{vm.writeLock}</p>}
      {vm.deletedCard && (
        <p role="status" className="world-delete-notice">
          <span>‘{vm.deletedCard.title || '이름 없는 설정'}’ 설정이 삭제됐어요. 저장해야 반영돼요.</span>
          <button type="button" className="btn sm" onClick={undo}>되돌리기</button>
        </p>
      )}
      {/* 행의 분류 이름은 카테고리 목록을 따른다: 읽지 못했으면 기본 8종 이름만 믿을 수 있으므로 실패와 다시 시도를 알린다. */}
      <CardCategoryNotice isError={board.cardCategories.isError} retry={board.cardCategories.retry} />
      <div className="world-card-library">
        <div className="worlds-board">
          <nav className="worlds-cats" aria-label="설정 분류">
            <ul>
              <li><button type="button" aria-current={board.kind || board.todo ? undefined : 'true'} onClick={() => board.pickKind()}>전체 <span>{board.total}</span></button></li>
              {board.counts.map(({ kind, count }) => (
                <li key={kind}><button type="button" aria-current={board.kind === kind ? 'true' : undefined} onClick={() => board.pickKind(kind)}>{kind} <span>{count || '비어 있음'}</span></button></li>
              ))}
              {board.todoCount > 0 && <li><button type="button" aria-current={board.todo ? 'true' : undefined} onClick={board.pickTodo}>보완 필요 <span>{board.todoCount}</span></button></li>}
            </ul>
          </nav>
          <div className="worlds-board-main">
            {emptyType && <div className="world-empty world-board-empty">
              <p role="status">아직 {emptyType.label} 설정이 없어요.</p>
              <button type="button" className="btn pri sm" disabled={!emptyAddable || locked} aria-describedby={locked ? lockId : undefined} onClick={addFirstCard}>+ {emptyType.label} 설정 추가</button>
              {categories && !emptyAddable && <p className="small muted">운영에서 숨긴 분류라 새로 추가할 수 없어요.</p>}
            </div>}
            <div className="worlds-board-tools world-compact" data-tour="world-book-tools">
              {!emptyType && <>
                <label className="worlds-search">
                  <span className="sr-only">설정 검색</span>
                  <input ref={search} type="search" className="inp" placeholder={vm.largeWorld ? '제목·별칭·태그·요약 검색' : '제목·본문·태그 검색'} value={vm.cardQuery} onChange={(e) => { vm.setCardQuery(e.target.value); board.setPage(0) }} />
                </label>
                <label className="worlds-sort">
                  <span>정렬</span>
                  <select className="inp" value={board.sort} onChange={(e) => board.selectSort(e.target.value)}>
                    {BOARD_SORTS.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
                  </select>
                </label>
                {/* 검색·분류·보완 필터가 걸린 동안에만 결과 수를 알린다. */}
                <p className="muted small" role="status">{vm.cardQuery || board.kind || board.todo ? `설정 ${board.rows.length}개` : ''}</p>
              </>}
              <button type="button" className="btn sm" aria-haspopup="dialog" disabled={locked || !!unsupported} aria-describedby={unsupported ? unsupportedId : locked ? lockId : undefined} onClick={() => setImporting(true)}>다른 세계관에서 가져오기</button>
              {unsupported && <p id={unsupportedId} role="status" className="small muted">{unsupported}</p>}
              {!emptyType && <NewCardMenu vm={vm} className="world-new-menu" trigger={<><span aria-hidden="true">+</span> 새 설정</>} before={board.reset} />}
            </div>
            {!emptyType && linked && <details className="world-bulk" data-tour="world-book-bulk" open={bulkOpen} onToggle={(e) => setBulkOpen(e.currentTarget.open)}>
              <summary>공개 범위 한 번에 바꾸기</summary>
              <div className="world-bulk-body">
                <p className="small muted">작가 전용 설정은 독자에게 보이지 않아요. 저장 후 확정 버전을 남겨야 반영돼요.</p>
                <span className="small" role="status">{done?.settings === world.settings ? done.text : selectionText}</span>
                {done?.settings === world.settings && <span className="small">{selectionText}</span>}
                {limit === 0
                  ? <p className="small muted">회차를 쓰면 공개 회차를 정할 수 있어요.</p>
                  : (
                    <>
                      <label className="world-reveal">
                        일괄 공개 회차
                        <input type="text" inputMode="numeric" pattern="[0-9]*" autoComplete="off" className="inp" aria-invalid={episode === undefined} aria-describedby={episode === undefined ? `${episodeId}-error` : undefined} value={episodeText} onChange={(e) => setEpisodeText(e.target.value.replace(/\D/g, ''))} />
                        화부터 공개
                      </label>
                      {episode === undefined && <p id={`${episodeId}-error`} role="alert" className="small world-field-error">{episodeError}</p>}
                    </>
                  )}
                {unsupported && <p className="small muted" role="status">{LITE_ORDER_NOTE}</p>}
                {limit !== 0 && <button type="button" className="btn sm" disabled={locked || !!unsupported || !picked.length || episode === undefined} aria-describedby={unsupported ? unsupportedId : locked ? lockId : undefined} onClick={() => change(true)}>선택 공개</button>}
                <button type="button" className="btn sm" disabled={locked || !!unsupported || !picked.length} aria-describedby={unsupported ? unsupportedId : locked ? lockId : undefined} onClick={() => change(false)}>선택 비공개</button>
                {limit !== 0 && <button type="button" className="btn sm" disabled={locked || !!unsupported || allPublic === world.settings} aria-describedby={unsupported ? unsupportedId : locked ? lockId : undefined} onClick={() => changeAll(allPublic, `모든 설정 ${board.total}개를 ${episode}화부터 공개로 뒀어요.`)}>전체 공개</button>}
                <button type="button" className="btn sm" disabled={locked || !!unsupported || allHidden === world.settings} aria-describedby={unsupported ? unsupportedId : locked ? lockId : undefined} onClick={() => changeAll(allHidden, `모든 설정 ${board.total}개를 비공개로 뒀어요.`)}>전체 비공개</button>
              </div>
            </details>}
            {!emptyType && <div className="world-board-scroll" data-tour="world-book-list">
              <table className="worlds-board-table">
                <caption className="sr-only">설정 카드 목록</caption>
                <thead>
                  <tr>
                    {linked && <th scope="col" className="col-pick"><label className="world-pick"><input ref={head} type="checkbox" disabled={!board.paged.items.length} checked={board.paged.items.length > 0 && visiblePicked === board.paged.items.length} onChange={(e) => { const on = e.target.checked; select((current) => { const next = new Set(current); for (const row of board.paged.items) { if (on) next.add(row.cardId); else next.delete(row.cardId) } return next }, on) }} /><span className="sr-only">보이는 설정 모두 선택</span></label></th>}
                    <th scope="col" className="col-no">번호</th><th scope="col" className="col-kind">분류</th><th scope="col" className="col-title">제목</th><th scope="col" className="col-status">상태</th>
                    <th scope="col" className="col-sum">요약</th><th scope="col" className="col-vis">공개</th><th scope="col" className="col-num">연결</th>
                  </tr>
                </thead>
                <tbody ref={table}>
                  {board.paged.items.map((row) => {
                    const previewId = `${previewBase}-${row.cardId}`
                    return (
                      <Fragment key={row.cardId}>
                        <Row row={row} setting={byId.get(row.cardId)} status={board.statuses.get(row.cardId)} images={vm.cardImages} picked={selected.has(row.cardId)} linked={linked} limit={limit} countsKnown={countsKnown} previewing={preview === row.cardId} previewId={previewId} onPick={pick} onOpen={vm.editCard} onToggle={toggle} />
                        {preview === row.cardId && <RowPreview id={previewId} row={row} setting={byId.get(row.cardId)} settings={world.settings} linked={linked} limit={limit} publicPath={vm.publicHref && shownPublicly(reveal(row.cardId), linked, limit) ? cardPath(world.id, row.cardId) : null} images={vm.cardImages} onOpen={openFromPreview} onClose={() => closePreview(row.cardId)} relationsUnavailable={locked} loadRelations={vm.largeWorld ? vm.cardRelations : undefined} loadError={vm.cardLoad?.id === row.cardId && vm.cardLoad.status === 'error' ? vm.cardLoad.message : undefined} />}
                      </Fragment>
                    )
                  })}
                  {!board.rows.length && <tr><td colSpan={linked ? 8 : 7} className="muted">{board.total ? '조건에 맞는 설정이 없어요.' : '설정을 추가해 시작해 보세요.'}</td></tr>}
                </tbody>
              </table>
              <PageControls page={board.paged.page} pages={board.paged.pages} onPage={board.setPage} />
            </div>}
          </div>
        </div>
        {!!legacy.length && (
          <details className="world-legacy-list">
            <summary>기존 설정·관계 {legacy.length}개</summary>
            <nav aria-label="기존 설정과 관계">
              {legacyItems.items.map((s) => <button type="button" data-card={s.item.id} key={s.item.id} onClick={() => vm.editCard(s.item.id)}>{s.item.title || '이름 없는 설정'}<small>{labelOf(s)}</small></button>)}
            </nav>
            <PageControls page={legacyItems.page} pages={legacyItems.pages} onPage={setLegacyPage} />
          </details>
        )}
      </div>
      {importing && <WorldImportSheet vm={vm} onClose={() => setImporting(false)} onImported={board.reset} />}
    </fieldset>
  )
}
