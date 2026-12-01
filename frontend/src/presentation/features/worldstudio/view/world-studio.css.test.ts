import { readFileSync } from 'node:fs'
import { expect, it } from 'vitest'

const css = readFileSync(new URL('./world-studio.css', import.meta.url), 'utf8')
/** 편집 화면이 집필실과 함께 쓰는 하단 바(.writing-foot)의 규칙이 있는 파일 */
const writingCss = readFileSync(new URL('../../studio/view/writing.css', import.meta.url), 'utf8')
/** 공용 관리 화면 틀(/content 작품 관리와 함께 쓴다). 세계관 전용 규칙은 이 파일이 아니라 world-studio.css에 둔다. */
const episodeCss = readFileSync(new URL('../../../shared/episode.css', import.meta.url), 'utf8')
/** 시간선 보드(스크롤 상자)의 규칙이 있는 파일 */
const timelineCss = readFileSync(new URL('./world-timeline.css', import.meta.url), 'utf8')
const boardCss = readFileSync(new URL('../../../shared/worldBoard.css', import.meta.url), 'utf8')

it('편집 화면의 파일 선택은 기본 입력을 시각적으로만 숨기고(초점·스크린리더는 유지) 라벨 버튼에 초점 링을 그린다', () => {
  const input = css.match(/\.world-card-studio \.ep-file-pick input\[type=file\]\{([^}]*)\}/)?.[1] ?? ''
  expect(input).toMatch(/position:\s*absolute/)
  expect(input).toMatch(/opacity:\s*0/)
  expect(input).not.toMatch(/display:\s*none|visibility:\s*hidden/)
  expect(css).toMatch(/\.world-card-studio \.ep-file-pick:has\(input:focus-visible\)\{[^}]*outline:/)
})

it('고른 인물 문서 버튼(aria-current)은 레일의 고른 분류 칩(aria-pressed)과 같은 모양으로 드러난다', () => {
  expect(css).toMatch(/\.world-rail-kinds button:is\(\[aria-pressed=true\],\[aria-current=true\]\)\{[^}]*border-color:[^}]*background:/)
})

/** 규칙(선택자 { 본문 }) 목록: 쉼표로 이어진 선택자도 한 규칙으로 읽어 선택자 글자 안에서 찾는다. 주석은 지워 앞 주석이 선택자에 붙거나 주석 속 `{}`가 규칙으로 읽히지 않게 한다. */
const rules = [...css.replace(/\/\*[\s\S]*?\*\//g, '').matchAll(/([^{}]+)\{([^}]*)\}/g)].map(([, selector, body]) => ({ selector: selector.trim(), body }))
const rule = (matches: (selector: string) => boolean) => rules.find((r) => matches(r.selector))
it('잠긴 세계관 이름·설명은 비활성 배경과 금지 커서라 편집할 수 있어 보이지 않는다', () => {
  const locked = rule((s) => s.includes('.world-info-edit') && s.includes(':disabled') && s.includes('.world-fields:disabled'))
  expect(locked?.body).toMatch(/background-color:\s*var\(--muted-bg\)/)
  expect(locked?.body).toMatch(/cursor:\s*not-allowed/)
})

it('관계 기준 회차 입력은 독자 공개 회차 입력과 같은 크기·숫자 폭이고, 잠기면 같은 비활성 모양이라 편집할 수 있어 보이지 않는다', () => {
  const size = rule((s) => s.endsWith('.inp') && s.includes('.world-reveal') && s.includes('.relationship-episode'))
  expect(size?.body).toMatch(/min-height:\s*44px/)
  expect(size?.body).toMatch(/tabular-nums/)
  const disabled = rule((s) => s.endsWith('.inp:disabled') && s.includes('.world-reveal') && s.includes('.relationship-episode'))
  expect(disabled?.body).toMatch(/opacity:\s*\.55/)
  expect(disabled?.body).toMatch(/cursor:\s*not-allowed/)
  expect(rule((s) => s === '.relationship-episode .inp')).toBeUndefined() // 크기를 따로 덮어쓰지 않는다
})

// .episode-app 틀의 form(grid)·label(block)·input(폭 100%) 규칙을 순서와 무관하게 이기려면 `.episode-app`을 붙인 선택자여야 한다(이유는 world-studio.css 주석).
const scoped = (tail: string) => rule((s) => s === `.episode-app .relationship-episode ${tail}`)?.body

it('관계 기준 회차 폼은 .episode-app의 grid를 이기고 한 줄 flex로 줄바꿈만 하며, 접두어 없는 규칙은 남기지 않는다', () => {
  const form = scoped('form')
  expect(form).toMatch(/display:\s*flex/)
  expect(form).toMatch(/flex-wrap:\s*wrap/)
  expect(rule((s) => s === '.relationship-episode form')).toBeUndefined() // .episode-app form과 비겨 순서에 지는 규칙
})

it('관계 기준 회차 라벨은 .episode-app의 block을 이기고 "관계 기준 [입력] 화"를 한 덩어리 inline-flex로 묶는다', () => {
  expect(scoped('label')).toMatch(/display:\s*inline-flex/)
  expect(rule((s) => s === '.relationship-episode label')).toBeUndefined()
})

it('관계 기준 회차 입력은 .episode-app의 큰 입력 규칙(폭 100%·패딩·위 여백)을 이기고 독자 공개 회차 입력의 폭·패딩으로 줄인다', () => {
  const input = scoped('input:not([type=checkbox]):not([type=radio])') // 이 규칙의 :not()까지 베껴야 특이도가 위(0,4,1)다
  expect(input).toMatch(/width:\s*88px/)
  expect(input).toMatch(/padding:\s*8px 10px/)
  expect(input).toMatch(/margin-top:\s*0/) // 위 여백이 남으면 라벨 안에서 입력이 글자보다 아래로 처진다
  expect(input).not.toMatch(/font/) // 터치 기기의 16px(확대 방지) 보정은 .episode-app 규칙이 계속 맡는다
})

it('편집기 감싸개는 Toast의 z-index(본문 20·팝업 30)를 가둬 sticky 하단 바와 좁은 화면 상단 바 위로 글이 올라와 겹쳐 찍히지 않고, 두 바는 불투명한 면이다', () => {
  // 원인: Toast가 본문 컨테이너를 position:relative + z-index:20으로 그려, z-index가 없는 sticky 하단 바(.writing-foot)와 z-index 10인 상단 바(.sbar) 위로 글이 올라온다.
  expect(rule((s) => s === '.world-card-editor')?.body).toMatch(/isolation:\s*isolate/)
  const foot = writingCss.match(/\.writing-foot \{([^}]*)\}/)?.[1] ?? ''
  expect(foot).toMatch(/background:\s*var\(--tbg\)/) // 투명하지 않은 면
  expect(foot).toMatch(/border-top:\s*1px solid/) // 위 구분선
  expect(rule((s) => s === '.world-card-studio .sbar')?.body).toMatch(/background:\s*var\(--tbg\)/) // 전역 .sbar는 90% 면이라 좁은 화면에서 스크롤되는 본문이 비친다
})

it('AI 채팅이 열려 있는 동안 스크롤한 뒤 나타나는 맨 위로 버튼(#top)이 채팅 전송 버튼을 덮지 않는다: 데스크톱은 설정집 화면(.world-chat)과 편집 화면(.writing-chat) 모두 채팅 왼쪽으로 비키고, 채팅이 문서 끝에 쌓이는 편집 화면의 좁은 화면은 그 아래를 비운다', () => {
  expect(css).toMatch(/@media\s*\(min-width:\s*901px\)\s*\{body:has\(\.world-chat,\.world-card-studio \.writing-chat\) #top\s*\{[^}]*right:\s*calc\(350px \+ 24px\)/) // 기존 #top 오프셋(24px)에 채팅 열 폭만 더한다
  expect(css).toMatch(/@media\s*\(min-width:\s*901px\) and \(max-width:\s*1200px\)\s*\{body:has\(\.world-chat,\.world-card-studio \.writing-chat\) #top\s*\{[^}]*right:\s*calc\(300px \+ 24px\)/)
  // 설정집 화면은 ≤900px에서 채팅이 body의 서랍(.back-dim, z-index 100)이라 #top(z-index 50)이 그 막 아래로 가려져 겹치지 않는다.
  expect(css).toMatch(/@media\s*\(max-width:\s*900px\)\s*\{\.world-card-studio \.studio-workspace:has\(>\s*\.writing-chat\)\s*\{[^}]*padding-bottom:\s*84px/) // #top은 아래 24px부터 높이 50px → 맨 위 74px + 여유 10px
  expect(css.replace(/\/\*[\s\S]*?\*\//g, '')).not.toContain('.screen-controls') // 이 화면에는 떠 있는 테마 버튼이 없어(GlobalChrome) 그것을 비키는 규칙도 두지 않는다
})

it('인물 문서 탭은 전역 문서 버튼(.world-rail-kinds button, 한 줄 알약)을 이기는 선택자로 라벨 아래에 보조 글씨를 두고, 고른 회차 기억 탭은 고른 문서와 같은 모양이다', () => {
  expect(rule((s) => s === '.world-doc-list .world-doc-tab')?.body).toMatch(/display:\s*grid/) // 라벨 아래 줄에 파일 이름·공개 범위·표시
  expect(rule((s) => s === '.world-doc-list .world-doc-tab[data-current=true]')?.body).toMatch(/border-color:[^;]*;[^}]*background:/)
})

it('카드 편집 화면 머리는 이름 입력 하나이고(유형·대표 이미지·공개 범위는 개요 탭), 개요 탭에서만 큰 제목이며 다른 탭은 작은 제목이다. 개요는 이미지 타일(160px)과 카드 기본값 칸이 나란하고 좁으면 줄바꿈한다', () => {
  expect(rule((s) => s === '.world-card-header')?.body).toMatch(/display:\s*grid/)
  expect(css).not.toContain('.world-card-head{') // 옛 두 열 머리(#401)와 컨테이너 쿼리는 없다
  expect(css).not.toContain('@container world-card-head')
  expect(rule((s) => s === '.world-card-studio .world-card-header .writing-title')?.body).toMatch(/font-size:\s*18px/)
  expect(rule((s) => s === '.world-card-studio[data-pane=overview] .world-card-header .writing-title')?.body).toMatch(/font-size:\s*28px/)
  const overview = rule((s) => s === '.world-overview')?.body ?? ''
  expect(overview).toMatch(/display:\s*flex/)
  expect(overview).toMatch(/flex-wrap:\s*wrap/)
  expect(rule((s) => s === '.world-overview .world-card-image')?.body).toMatch(/--tile:\s*160px/)
})

it('활동 막대: 목록 패널이 펼쳐져 있으면 --writing-rail이 막대(64px)+패널 폭이고 접히면 막대 폭뿐이며, 900px 이하에서는 막대가 가로 줄이고 목록 패널이 그 아래다. 집필실 writing.css는 건드리지 않는다', () => {
  expect(css).toMatch(/\.writing-studio\.world-card-studio\{--world-panel:280px;--writing-rail:calc\(var\(--world-panel\) \+ 64px\)\}/)
  expect(css).toMatch(/\.writing-studio\.world-card-studio\[data-list=closed\]\{--writing-rail:64px\}/)
  expect(css).toMatch(/@media\(min-width:901px\) and \(max-width:1200px\)\{\.writing-studio\.world-card-studio\{--world-panel:240px\}\}/)
  expect(rule((s) => s === '.world-activity')?.body).toMatch(/width:64px/)
  expect(rule((s) => s === '.world-panel')?.body).toMatch(/width:calc\(var\(--writing-rail\) - 64px\)/)
  expect(css).toMatch(/@media\(max-width:900px\)\{\s*\.world-card-side\{flex-direction:column\}\s*\.world-activity\{flex-direction:row;width:auto/)
  expect(css).toContain('.world-activity-tab:is([aria-selected=true],[aria-expanded=true])') // 고른 탭과 펼친 목록 토글이 같은 강조다
  expect(writingCss).not.toContain('world-activity')
  expect(writingCss).not.toContain('world-panel')
})

it('활동 막대 버튼은 아이콘(20px) 아래 글자 라벨(11px)을 세로로 쌓고(막대 폭을 채우는 52px 이상), 고른 탭의 라벨은 굵으며, 배지는 아이콘 모서리에 붙어 라벨을 가리지 않는다', () => {
  const tab = rule((s) => s === '.world-activity-tab')?.body ?? ''
  expect(tab).toMatch(/display:flex;flex-direction:column;align-items:center;justify-content:center/)
  expect(tab).toMatch(/width:100%;min-height:52px/)
  expect(rule((s) => s === '.world-activity-icon')?.body).toMatch(/position:relative;display:grid;place-items:center;width:20px;height:20px/)
  expect(rule((s) => s === '.world-activity-label')?.body).toMatch(/font-size:11px/)
  expect(rule((s) => s === '.world-activity-label')?.body).toMatch(/word-break:keep-all/) // 공개 순서는 띄어쓰기에서만 줄을 바꾼다
  expect(css).toContain('.world-activity-tab:is([aria-selected=true],[aria-expanded=true]) .world-activity-label{font-weight:700}')
  expect(rule((s) => s === '.world-activity-badge')?.body).toMatch(/position:absolute;top:-7px;right:-11px/) // 가장 가까운 위치 기준은 .world-activity-icon이다
  expect(rule((s) => s === '.world-activity-badge.dot')?.body).toMatch(/top:-3px;right:-4px/)
})

it('900px 이하의 가로 줄(390px 폰 포함)에서도 버튼은 아이콘 아래 라벨이고, 탭 다섯이 남은 폭을 나눠 쓰며(가로 스크롤 없이 한 화면), 목록 토글은 고정 폭이다', () => {
  const narrow = css.match(/@media\(max-width:900px\)\{\s*\.world-card-side\{flex-direction:column\}([\s\S]*?)\n\}/)?.[1] ?? ''
  expect(narrow).toContain('.world-activity>.world-activity-tab{flex:none;width:56px}')
  expect(narrow).toContain('.world-activity-tabs{flex:1 1 auto;flex-direction:row}')
  expect(narrow).toContain('.world-activity-tabs .world-activity-tab{flex:1 1 0;min-width:48px}')
  expect(narrow).toMatch(/\.world-activity-sep\{width:1px;height:32px;margin:0 4px;align-self:center\}/)
})

it('대표 이미지 타일은 헤더 표지(.cov)의 3:4·둥근 모서리·그림자를 그대로 쓰고 빈 타일만 얇은(1px) 점선 테두리(--line3)·그림자 없음으로 구분하며, 빈 타일 안 이미지 추가는 타일 전체를 덮는다', () => {
  // 두께만 2px에서 줄인다: 색을 --line2로 옅게 하면 라이트에서 1.23:1이라 빈 자리의 윤곽이 사라지고, --line3은 3.49:1(다크 4.41:1)로 경계 대비 3:1을 지킨다.
  expect(rule((s) => s === '.world-card-tile.empty')?.body).toMatch(/border:\s*1px dashed var\(--line3\)[^}]*box-shadow:\s*none/)
  // 크기·모서리·그림자는 전역 .cov가 정하므로 여기서 다시 정하지 않는다(세계관 헤더 표지와 어긋나지 않게).
  expect(rule((s) => s === '.world-card-tile')?.body ?? '').not.toMatch(/aspect-ratio|border-radius|box-shadow/)
  expect(rule((s) => s === '.world-card-studio .world-card-tile .world-card-tile-add')?.body).toMatch(/position:\s*absolute;\s*inset:\s*0/)
  // 타일은 overflow:hidden이라 안쪽 라벨의 초점 고리가 잘리므로 고리는 타일에 그리고 라벨의 고리는 끈다.
  expect(css).toMatch(/\.world-card-tile:has\(input:focus-visible\)\{[^}]*outline:\s*2px solid var\(--tacc\)/)
  expect(rule((s) => s === '.world-card-studio .world-card-tile .world-card-tile-add:has(input:focus-visible)')?.body).toMatch(/outline:\s*0/)
})

it('편집 화면 레일의 쪽 이동은 앞의 글자(설정 카드)를 스크린리더용으로만 남겨 한 줄에 다음 버튼까지 든다 — 숨겨 읽히지 않게 하지 않는다 (critique)', () => {
  const label = rule((s) => s === '.world-card-studio .page-controls>span:first-child')?.body ?? ''
  expect(label).toMatch(/position:absolute;width:1px;height:1px/)
  expect(label).toMatch(/clip-path:inset\(50%\)/)
  expect(label).not.toMatch(/display:\s*none|visibility:\s*hidden/)
})

it('편집 화면 레일의 썸네일은 왼쪽에 띄워 제목·상태 줄이 옆으로 흐르게 하고, 집필실과 함께 쓰는 writing.css는 건드리지 않는다', () => {
  expect(rule((s) => s === '.world-card-studio .writing-episode .board-thumb')?.body).toMatch(/float:\s*left/)
  expect(writingCss).not.toContain('board-thumb')
})

it('연관 설정 목록의 줄은 제목과 문구가 한 줄에 안 들어가면 문구를 다음 줄로 내려 줄바꿈하고, 줄어들지 않는 문구가 제목 칸을 글자 하나 폭으로 짜부러뜨리거나 줄 밖으로 넘치게 하지 않는다 (#485 QA)', () => {
  // 자유 관계의 문구는 관계 본문 전체(최대 3,000자)라 길 수 있다. 예전 규칙은 문구를 flex:none으로 고정해 줄이 넘치고, 남은 폭이 없는 제목은 overflow-wrap:anywhere 때문에 한 글자씩 쌓였다.
  const row = rule((s) => s === '.world-card-link')?.body ?? ''
  expect(row).toMatch(/flex-wrap:\s*wrap/)
  expect(row).toMatch(/overflow-wrap:\s*anywhere/)
  const label = rule((s) => s === '.world-card-link small')?.body ?? ''
  expect(label).not.toMatch(/flex:\s*none/)
  expect(label).toMatch(/min-width:\s*0/)
})

it('터치 기기에서는 설정집 도구줄·편집 화면 레일의 검색·정렬 입력이 16px라 iOS가 초점에서 화면을 확대하지 않는다', () => {
  // 위의 13.5px 규칙(.episode-app .world-compact input:not()…, 특이도 (0,4,1))이 shared/episode.css의 16px 보정((0,3,1))을 이기므로, 같은 선택자(:not()까지)를 뒤에서 되돌린다.
  const coarse = css.match(/@media\(pointer:coarse\)\{\.episode-app \.world-compact input:not\(\[type=checkbox\]\):not\(\[type=radio\]\),\.episode-app \.world-compact select,\.world-rail-tools input\{font-size:16px\}\}/)
  expect(coarse).not.toBeNull()
  expect(coarse!.index).toBeGreaterThan(css.indexOf('.world-rail-tools input{')) // 같은 특이도는 뒤에 온 규칙이 이긴다
  expect(coarse!.index).toBeGreaterThan(css.indexOf('.episode-app .world-compact select'))
})

it('설정집 게시판의 분류 칩은 칩 줄이 모자라도 글자가 꺾이지 않고 줄 안에서 가로로 스크롤한다: 칩이 든 li는 flex 항목이라 li에 flex:none이 있어야 한다', () => {
  // 공용 게시판(worldBoard.css)은 좁은 배치에서 목록을 가로 flex로 바꾸고 칩 버튼에 flex:none을 주지만 버튼의 부모는 li라 그 규칙이 닿지 않는다. 칩이 한 줄에 다 들어가지 않으면 li가 줄어들어 글자가 한 글자씩 꺾였다
  // (왼쪽 사이드바로 게시판 폭이 줄어 1024px에서도 좁은 배치가 기본이 되며 드러남).
  expect(rule((s) => s === '.world-card-library .worlds-cats li')?.body).toMatch(/flex:\s*none/)
})

it('시간선 스크롤 상자는 높이가 제한돼, 사건이 많아도 보드가 페이지째 길어지지 않고 바로 아래의 설명이 한 번 스크롤한 위치에 보인다', () => {
  // 선후가 없는 사건은 모두 0열에 150px 간격으로 쌓여 32개면 보드가 약 4,840px였고, 설명(aria-live)은 보드 아래라 사건을 눌러도 화면이 안 바뀐 것처럼 보였다.
  const scroll = timelineCss.match(/\.world-timeline-scroll\{([^}]*)\}/)?.[1] ?? ''
  expect(scroll).toMatch(/max-height:\s*clamp\(320px,\s*55vh,\s*560px\)/)
  expect(scroll).toMatch(/overflow:\s*auto/) // 상자 안에서 가로·세로로 민다(키보드는 tabIndex=0 region으로 스크롤)
})

it('설정집 일괄 공개 회차 줄은 .episode-app의 label(block)·입력(폭 100%) 규칙을 이겨 "일괄 공개 회차 [입력] 화부터 공개"가 한 줄로 붙는다', () => {
  // .world-reveal{display:flex}(0,1,0)는 .episode-app label{display:block}(0,1,1)에 지고, 88px 입력 규칙(0,2,0)은 .episode-app input:not():not()(0,3,1)에 져 세 줄로 갈라졌다.
  // 편집 화면의 .world-reveal은 .episode-app 밖이라 이 규칙을 받지 않는다.
  expect(rule((s) => s === '.episode-app .world-reveal')?.body).toMatch(/display:\s*flex/)
  const input = rule((s) => s === '.episode-app .world-reveal input:not([type=checkbox]):not([type=radio])')?.body // 이 규칙의 :not()까지 베껴야 특이도가 위(0,4,1)다
  // 채팅을 연 1440px에서 '전체 공개'가 셋째 줄로 넘어가지 않게 88px에서 줄였다(편집 화면 .world-reveal의 88px는 그대로).
  expect(input).toMatch(/width:\s*72px/)
  expect(input).toMatch(/margin-top:\s*0/)
  expect(input).toMatch(/padding:\s*8px 10px/)
  expect(input).not.toMatch(/font/) // 터치 기기의 16px(확대 방지) 보정은 .episode-app 규칙이 계속 맡는다
})

it('650px 이하에서는 세계관 관리 헤더의 표지를 72px로 줄여 제목 옆에 두고(칩·소개·버튼은 전체 폭) 고른 탭의 내용이 첫 화면에 들어온다 (공용 .ep-hero-cover와 /content 작품 관리 표지는 그대로)', () => {
  // 표지는 개요 탭에서 크게 보고 바꾸므로 헤더의 표지는 중복이다. .ep-hero-main을 풀어(display:contents) 제목 줄만 표지 옆 열에 두고 나머지 줄은 두 열을 가로지른다.
  // 공용 .episode-app .ep-hero(같은 특이도)를 이기도록 클래스를 하나 더 붙였고, 공용 .ep-hero-cover의 220px 상한은 이 화면에서만 푼다.
  expect(css).toContain('@media(max-width:650px){.episode-app .world-manage-hero.ep-hero{grid-template-columns:72px minmax(0,1fr);gap:12px 16px}.episode-app .world-manage-hero .ep-hero-cover{max-width:none}.episode-app .world-manage-hero .ep-hero-main{display:contents}.episode-app .world-manage-hero .ep-hero-main>:not(.ep-title-row){grid-column:1/-1}}')
  expect(css).not.toContain('max-width:120px')
  expect(episodeCss).not.toContain('world-manage-hero') // 공용 틀은 건드리지 않는다
})


it('채팅이 닫혀 떠 있는 열기 버튼(.studio-chat-toggle)이 설정집 화면의 문서 끝 내용을 덮지 않게 900px 이하에서 본문 아래를 84px 비운다(편집 화면 규칙과 같은 값)', () => {
  expect(css).toMatch(/@media\(max-width:900px\)\{\.episode-app:has\(>\.studio-chat-toggle\) \.ep-main\{padding-bottom:84px\}\}/)
})

it('분류 칩 줄(게시판 폭 1000px 이하)에서는 비어 있는 분류도 옆 칩과 같은 44px 높이·16px 안쪽 여백이고, 세로 메뉴(넓은 본문)에서는 다른 분류 항목과 같은 40px·12px 그대로다', () => {
  // 빈 분류도 일반 분류 버튼과 공용 크기 규칙을 쓴다.
  const menu = boardCss.match(/\.worlds-cats :is\(a, button\)\s*\{([^}]*)\}/)?.[1]
  expect(menu).toMatch(/min-height:\s*40px;\s*padding:\s*0 12px/)
  const chip = css.match(/@container worlds-board \(max-width:1000px\)\{[^\n]*?\.world-card-library \.worlds-cats :is\(a,button\)\{([^}]*)\}/)?.[1]
  expect(chip).toMatch(/min-height:\s*44px;\s*padding:\s*0 16px/)
})

it('관계 기준 회차 상자는 카드 안의 카드가 아니라 테두리·면·안쪽 여백 없이 카드 바탕 위에 놓인다 (한 줄 배치·입력 규칙은 그대로)', () => {
  // 부모가 이미 .tcard.ep-card라 상자를 한 번 더 두면 상자 → 어두운 관계도 면 → 범례로 겹이 세 단이 된다.
  const box = rule((s) => s === '.relationship-episode')?.body ?? ''
  expect(box).toMatch(/display:\s*grid/)
  expect(box).not.toMatch(/(^|;)\s*(padding|border|border-radius|background)\s*:/)
})

it('시간선 사건의 시점 칸은 시점이 비어 글자가 없어도 한 줄 높이를 지켜 점과 연결선 화살표(y+65)의 높이가 달라지지 않는다', () => {
  expect(timelineCss.match(/\.world-timeline-time\{([^}]*)\}/)?.[1]).toMatch(/min-height:\s*1lh/)
})

// 관리 화면 quieter(세계관 관리): 색·굵기·두께만 낮추고 구조·문구는 그대로다.

it('잠긴 저장 버튼(개요 저장·사이드바/상단 저장·마법사 세계관 저장)은 채운 보라가 아니라 윤곽선 버튼이다 — 숨기지 않고 톤만 낮추며, 흐림(.45)은 공용 disabled 규칙이 맡고, 채팅·관계도 무대·AI 검토의 잠긴 주 버튼은 건드리지 않는다', () => {
  const idle = rule((s) => s === ':is(.world-save-bar,.world-info-edit,.world-save-actions) .btn.pri:disabled')?.body ?? ''
  expect(idle).toMatch(/background:none/)
  expect(idle).toMatch(/border-color:var\(--line2\)/)
  // 글자색은 되돌리기(.btn 기본 --ink)와 같다: 둘 다 잠기면 같은 흐림(.45)이다. 글자색을 아예 빼면 공용 .btn.pri의 --on-pri(라이트 흰색)가 남아 윤곽선 버튼에서 글자가 보이지 않는다.
  expect(idle).toMatch(/color:var\(--ink\)/)
  expect(idle).not.toMatch(/color:var\(--sub\)/)
  expect(idle).not.toMatch(/display|visibility|opacity/)
  expect(css).not.toMatch(/\.world-writing \.btn\.pri:disabled/) // 화면 전체로 넓히면 어두운 무대의 상대 선택·채팅 버튼까지 바뀐다
})

it('저장 상태 글자(wait)는 보라(--pri-ink)가 아니라 본문색(--tfg)이다 — 저장할 것이 있다는 강조는 바로 아래 채운 저장 버튼 하나가 맡고, 굵기 650은 그대로라 회색 "저장됨"(--tsub)과 위계가 유지된다 (quieter)', () => {
  const wait = rule((s) => s === '.world-save-state.wait')?.body ?? ''
  expect(wait).toMatch(/color:var\(--tfg\)/)
  expect(wait).not.toMatch(/--pri-ink/)
  expect(rule((s) => s === '.world-save-state.ok')?.body).toMatch(/color:var\(--tsub\)/)
  expect(rule((s) => s === '.world-save-state')?.body).toMatch(/font-weight:650/)
})

it('저장 실패 글자(.bad)만 위험색(--danger)이다 — 사이드바만 보는 사용자가 실패와 아직 누르지 않은 변경(.wait, 본문색 --tfg는 위 quieter 테스트가 지킨다)을 색으로 가른다 (polish)', () => {
  expect(rule((s) => s === '.world-save-state.bad')?.body).toMatch(/color:var\(--danger\)/)
})

it('게시판 제목은 800이 아니라 650이라 줄마다 무거운 글자가 쌓이지 않고(상태 칩 제외), 공개 칸의 N화부터는 보라 기둥도 굵은 기둥도 아니라 본문색 보통 굵기다', () => {
  expect(rule((s) => s === '.world-card-library .worlds-board-table .col-title :is(a,button):not(.world-status-chip)')?.body).toMatch(/font-weight:650/)
  const vis = rule((s) => s === '.world-card-library .worlds-board-table .col-vis[data-public=true]')?.body ?? ''
  expect(vis).toMatch(/color:var\(--tfg\)/)
  expect(vis).not.toMatch(/font-weight/) // 공개/비공개는 글자('N화부터'·'비공개')와 색으로 이미 갈리므로 굵기까지 얹지 않는다
})

it('분류 칩 줄(게시판 폭 1000px 이하)에서 선택하지 않은 칩은 옅은 테두리·600이고, 선택한 칩(aria-current)은 건드리지 않는다', () => {
  expect(css).toMatch(/@container worlds-board \(max-width:1000px\)\{\.world-card-library \.worlds-cats :is\(a,button\):not\(\[aria-current\]\)\{border-color:var\(--line\);font-weight:600\}\}/)
})

it('채팅 머리의 브랜드 원은 집필실 채팅 머리(.chat-brand)와 같은 옅은 면이다 — 채운 보라는 전송 버튼만', () => {
  const soft = /background:\s*var\(--pri-soft\);\s*color:\s*var\(--pri-ink\)/
  expect(rule((s) => s === '.world-chat .chat-brand')?.body).toMatch(soft)
  expect(writingCss.match(/\.chat-brand \{([^}]*)\}/)?.[1]).toMatch(soft)
})

it('작성 단계 표시는 연결선·원 테두리가 1px로 가늘고(지금 단계의 채움 --pri는 그대로), 레일의 분류 칩·문서 탭 글자는 600이다', () => {
  expect(rule((s) => s === '.world-step-nav li+li::before')?.body).toMatch(/height:1px/)
  expect(rule((s) => s === '.world-step-nav span')?.body).toMatch(/border:1px solid var\(--line2\)/)
  expect(css).toMatch(/\.world-step-nav \[data-state=now\] span\{[^}]*background:var\(--pri\)/)
  expect(rule((s) => s === '.world-rail-kinds button')?.body).toMatch(/font-weight:600/)
})

it('Toast 기본 CSS를 어두운 테마 CSS보다 먼저 불러온다(마크다운·원고 편집기 둘 다) — 특이도가 같은 두 규칙은 나중에 불러온 쪽이 이기고, 두 편집기가 같은 CSS를 각자 불러 먼저 평가된 순서가 남으므로 한쪽만 맞추면 어두운 탭 줄 뒤에 밝은 띠(#f7f9fc)가 다시 깔린다', () => {
  for (const path of ['../../../shared/MarkdownEditor.tsx', '../../studio/view/ManuscriptEditor.tsx']) {
    const source = readFileSync(new URL(path, import.meta.url), 'utf8')
    const base = source.indexOf("'@toast-ui/editor/dist/toastui-editor.css'")
    const dark = source.indexOf("'@toast-ui/editor/dist/theme/toastui-editor-dark.css'")
    expect(base, path).toBeGreaterThan(-1)
    expect(dark, path).toBeGreaterThan(base)
  }
})

// 관리 화면 polish(세계관 관리): 정렬·간격·상태 마감만 다룬다. 구조·문구·접근성 이름은 그대로다.

it('설정집 도구줄의 검색 칸은 220px에서 시작해, 채팅을 연 1440px(게시판 폭 약 748px)에서 정렬·결과 수·가져오기·+ 새 설정과 한 줄에 담긴다 (공개 설정집 /worlds는 그대로)', () => {
  const search = rule((s) => s === '.world-card-library .worlds-search')?.body ?? ''
  expect(search).toMatch(/flex-basis:\s*220px/)
  expect(search).toMatch(/min-width:\s*min\(220px,\s*100%\)/) // 좁은 본문에서 칸이 넘치지 않는 하한
})

it('사이드바의 저장 영역은 901px부터 위 도구 버튼 묶음과 8px 더 떨어지고, 저장 상태 글자는 보기 메뉴 글자와 같은 x(안쪽 여백 10px)에서 시작한다', () => {
  expect(wide('.ep-menu-tools .world-save-bar')).toMatch(/flex-direction:column;align-items:stretch;margin-top:8px/)
  expect(wide('.ep-menu-tools .world-save-state')).toMatch(/padding-inline:10px/)
})

it('작성 단계 표시: 첫 원이 카드 왼쪽 가장자리에 맞고, 500px 이하에서는 지금 단계만 이름을 보이고 나머지는 번호 원만 남겨 네 단계가 가로 스크롤 없이 한 줄에 든다', () => {
  expect(rule((s) => s === '.world-step-nav ol')?.body).toMatch(/margin-inline-start:\s*-6px/)
  expect(css).toMatch(/@media\(max-width:500px\)\{[^@]*\.world-step-nav button:not\(\[aria-current\]\)\{font-size:0;gap:0;padding-right:6px\}/)
})

it('이미지 타일 안내는 두 줄 길이를 고르게 나누고(text-wrap:balance), 시간선 사건은 마우스를 올리면 제목에 밑줄이 생긴다(고른 사건의 보라 글자는 건드리지 않는다)', () => {
  expect(rule((s) => s === '.world-card-tile-note')?.body).toMatch(/text-wrap:\s*balance/)
  expect(timelineCss).toMatch(/\.world-timeline-event:hover strong\{text-decoration:underline;text-underline-offset:3px\}/)
})

// ── 기능별 탭·게시판 미리보기·사이드바 접기(audit 단계: R1·R4) ────────────────────────────────────────

it('사이드바 접기: 접힌 틀·토글 규칙은 공용 episode.css 한 곳에 있고, 이 화면은 자기 [hidden] 규칙(.world-writing [hidden]{display:none!important})이 900px 이하에서 접힌 본문을 계속 숨기지 않게 !important로 되살린다', () => {
  expect(narrow('.world-writing .ep-menu-body[hidden]')).toMatch(/display:grid!important/)
  expect(css).not.toContain('data-menu')
  expect(episodeCss).toContain('data-menu=collapsed')
})

it('게시판 미리보기 줄은 표 칸 여백 없이 고른 줄과 같은 옅은 면 한 칸이고, 고른 줄과의 사이 선을 거두며, 위키 문서는 높이를 제한해 안에서 스크롤한다 (R4)', () => {
  expect(rule((s) => s === '.world-card-library .worlds-board-table tr.world-row-preview>td')?.body).toMatch(/padding:0;background:var\(--pri-soft\)/)
  expect(rule((s) => s === '.world-card-library .worlds-board-table tr.sel:has(+.world-row-preview) td')?.body).toMatch(/border-bottom-color:transparent/)
  const doc = rule((s) => s === '.world-preview .world-preview-doc')?.body ?? ''
  expect(doc).toMatch(/max-height:min\(60vh,640px\)/) // 긴 설정은 문서 안에서 스크롤해 수정하기·닫기가 늘 화면 안에 있다
  expect(doc).toMatch(/overflow:auto/)
  expect(doc).toMatch(/max-width:none;margin:0/) // 공개 카드 페이지용 틀(최대 폭 1040px·가운데 정렬)을 덜어 낸다
  expect(css).not.toMatch(/\.world-preview-(sum|meta|head)/) // 이전의 요약·연결된 설정 목록·썸네일 머리는 위키 문서로 바뀌어 없다
})

it('쪽 이동의 select는 .ep-main의 큰 입력 패딩·위 여백을 이겨 값이 보인다 (높이 34px의 .inp.sm에 위아래 패딩 14px이 걸려 값이 잘렸다)', () => {
  expect(rule((s) => s === '.episode-app .page-controls select.inp')?.body).toMatch(/margin-top:0;padding-block:0/)
})

it("'소설 연결' 탭의 Fork 행은 연관 설정과 같은 44px 행(.world-card-link)을 링크로 쓰므로 밑줄을 없애고, 구획 사이는 선 하나다", () => {
  expect(rule((s) => s === 'a.world-card-link')?.body).toMatch(/text-decoration:none/)
  expect(rule((s) => s === '.world-novel .world-forks')?.body).toMatch(/border-top:1px solid var\(--tline\)/)
  expect(rule((s) => s === '.world-cover-now')?.body).toMatch(/width:160px/) // 개요 탭의 지금 표지
  // 카드 안의 행이 입력칸처럼 보이지 않게 테두리는 카드 테두리(--line)보다 진하지 않고, hover의 보라 테두리는 그대로다(같은 특이도라 hover를 다시 정한다)
  expect(rule((s) => s === '.world-novel .world-card-link')?.body).toMatch(/border-color:var\(--line\)/)
  expect(rule((s) => s === '.world-novel .world-card-link:hover')?.body).toMatch(/border-color:var\(--pri\)/)
})

// ── critique 승인 항목: 히어로 축소·탭 줄 채팅 버튼·문서 탭 부제 ───────────────────────────────────────────────

it('관리 모드의 모든 보기(개요 포함)와 작성 모드(wizard)의 히어로는 72px 표지 + 제목·칩 한 덩어리로 줄고 소개를 숨기며(data-view로만 가르므로 /content 히어로는 그대로), 650px 이하 규칙보다 특이도가 높다', () => {
  const compact = '.episode-app .world-manage-hero[data-view]'
  expect(rule((s) => s === compact)?.body).toMatch(/grid-template-columns:72px minmax\(0,1fr\);gap:0 16px;align-items:center/)
  expect(rule((s) => s === `${compact} .ep-hero-cover`)?.body).toMatch(/max-width:none/) // 공용 .ep-hero-cover의 220px 상한은 이 화면에서만 푼다
  expect(rule((s) => s === `${compact} .ep-hero-main`)?.body).toMatch(/display:block/) // 650px 이하의 display:contents를 덮는다
  expect(rule((s) => s === `${compact} .sum`)?.body).toMatch(/display:none/)
  expect(rule((s) => s === `${compact} h1`)?.body).toMatch(/font-size:24px/)
  expect(css).not.toContain(':not([data-view=overview])') // 개요 탭도 줄인다: 폼의 이름·설명칸이 첫 화면에 보여야 한다
  expect(css).not.toMatch(/\.world-manage-hero\[data-view=overview\]\{/)
  expect(episodeCss).not.toContain('data-view') // 공용 틀·/content 작품 관리 히어로는 그대로다
})

it('900px 이하에서 닫힌 AI 채팅 열기 버튼은 보기 메뉴 줄의 오른쪽 끝 슬롯에 놓이고(제자리 버튼), 넓은 화면에서는 줄을 풀어 메뉴 배치가 그대로며 빈 슬롯은 숨는다', () => {
  expect(rule((s) => s === '.world-menu-row')?.body).toMatch(/display:contents/)
  expect(rule((s) => s === '.world-chat-slot:empty')?.body).toMatch(/display:none/)
  expect(css).toContain('@media(max-width:900px){.world-menu-row{min-width:0;display:flex;align-items:center;gap:8px}.world-menu-row nav{flex:1 1 auto;min-width:0}.world-chat-slot .studio-chat-toggle{position:static;flex:none;box-shadow:none;white-space:nowrap}}')
  expect(writingCss).not.toContain('world-chat-slot') // 집필실의 같은 공용 버튼은 건드리지 않는다
})

it('인물 문서 탭의 파일 이름(.world-doc-file)은 화면에서 숨겨 스크린리더용으로만 남고 탭에는 부제가 없다(공개 범위는 문서 안내 줄이 알린다)', async () => {
  const doc = readFileSync(new URL('./CharacterDocs.tsx', import.meta.url), 'utf8')
  expect(doc.match(/<small className="world-doc-file sr-only">/g)).toHaveLength(2) // 문서 탭과 회차 기억 탭
  expect(doc).not.toMatch(/<small className="world-doc-file">/)
  expect(rule((s) => s === '.world-doc-tab .world-doc-flag')?.body).toMatch(/margin-left:6px/)
  expect(rule((s) => s === '.world-doc-scope,.world-doc-tab .world-doc-flag')).toBeUndefined()
  expect(doc).not.toContain('world-doc-scope') // 탭의 부제는 문서 안내 줄로 옮겼다
  expect(css).not.toContain('world-doc-scope')
})

// ── 3단계 distill: 게시판 일괄 공개 줄(접힘)·제목 옆 [n] ─────────────────────────────────────────────────────
it('일괄 공개는 접힌 summary 한 줄(누르는 높이 44px)이고, 펼친 안쪽 .world-bulk-body가 예전의 줄바꿈하는 가로 줄이다', () => {
  expect(rule((s) => s === '.world-bulk>summary')?.body).toMatch(/cursor:pointer;min-height:44px/)
  expect(rule((s) => s === '.world-bulk-body')?.body).toMatch(/display:flex;flex-wrap:wrap;align-items:center;gap:8px/)
  expect(rule((s) => s === '.world-bulk')?.body).not.toMatch(/display:flex/) // details 자체에는 flex를 걸지 않는다
})

it('상태 칸은 156px 열이고 칩은 줄바꿈하며 쌓이는 12px 알약 버튼이다(제목 칸의 버튼 규칙보다 특이도가 높아 좁은 배치의 제목 아래 줄에서도 같은 모양)', () => {
  expect(rule((s) => s === '.world-card-library .worlds-board-table .col-status')?.body).toMatch(/width:156px/)
  expect(rule((s) => s === '.world-status')?.body).toMatch(/display:flex;flex-wrap:wrap/)
  const chip = rule((s) => s === '.world-card-library .worlds-board-table .world-status-chip')?.body ?? ''
  expect(chip).toMatch(/border-radius:999px/)
  expect(chip).toMatch(/font-size:12px;font-weight:700/)
  expect(chip).toMatch(/white-space:nowrap/)
  expect(rule((s) => s === '.world-card-library .worlds-board-table .world-status-chip::after')?.body).toMatch(/inset:-8px -3px/) // 작은 칩의 누름 영역을 넓힌다
  expect(css).not.toMatch(/\.world-opinion|\.worlds-badge\.world-todo/) // 제목 칸의 AI 의견 배지·옛 정리 필요 글자색 규칙은 상태 칩으로 바뀌어 없다
})

it('760px 이하에서는 상태 칸이 폭 0의 보이지 않는 칸으로 숨고(열 수는 늘 8개) 같은 칩이 제목 아래 줄(.world-row-status, hidden 속성을 display가 이긴다)로 보인다', () => {
  const narrow = css.match(/@container worlds-board \(max-width:760px\)\{([^@]*?)\}\r?\n/)?.[1] ?? ''
  expect(narrow).toContain('.world-card-library .worlds-board-table :is(.col-no,.col-status){display:table-cell;visibility:hidden;width:0;padding:0;border:0}')
  expect(narrow).toContain('.world-row-status{display:block;margin-top:4px}')
  expect(css).toContain('.world-row-sub,.world-row-status{display:none}') // 넓은 표에서는 두 줄 모두 숨긴다(분류·요약 칸과 상태 칸이 보인다)
  expect(css).not.toMatch(/\[hidden\][^{}]*world-row-status|world-row-status\[hidden\]/) // 숨김은 hidden 속성이 아니라 CSS다(.world-writing [hidden]의 !important와 다투지 않는다)
})

it('게시판 제목 옆 [n](.world-count)은 600px 이상 넓은 표에서 숨는다: 연결 칸이 같은 수를 보이고, 좁은 표에서는 연결 칸이 숨어 [n]이 대신한다', () => {
  expect(css).toContain('@container worlds-board (min-width:600px){.world-card-library .world-count{display:none}}')
})

it('마법사 1단계는 이전 단계를 그리지 않으므로 첫 자식이 된 다음 단계(.pri)는 왼쪽으로 밀리지 않고 오른쪽 끝에 남는다', () => {
  expect(rule((s) => s === '.world-step-actions .btn:first-child')?.body).toMatch(/margin-right:auto/) // 이전 단계는 왼쪽
  expect(rule((s) => s === '.world-step-actions .btn.pri:first-child')?.body).toMatch(/margin-right:0/)
})

// ── 4단계 quieter: 채운 보라·진한 테두리·굵기를 줄인다(구조·문구는 그대로) ─────────────────────────────────────────
it('AI 채팅 열기는 이 화면(.episode-app)에서만 채운 보라가 아니라 윤곽선 버튼이다(hover는 옅은 면) — 집필실·카드 편집 화면은 .episode-app 밖이라 그대로 보라다', () => {
  const rest = rule((s) => s === '.episode-app .studio-chat-toggle.btn.pri')?.body ?? ''
  expect(rest).toMatch(/background:var\(--surface\)/)
  expect(rest).toMatch(/border-color:var\(--line2\)/)
  expect(rest).toMatch(/color:var\(--ink\)/)
  expect(rule((s) => s === '.episode-app .studio-chat-toggle.btn.pri:hover')?.body).toMatch(/background:var\(--muted-bg\)/)
  expect(rules.some((r) => /\.studio-chat-toggle\.btn\.pri/.test(r.selector) && !r.selector.startsWith('.episode-app '))).toBe(false)
  expect(writingCss).not.toMatch(/studio-chat-toggle\.btn\.pri/) // 집필실 공용 규칙은 건드리지 않는다
})

it('시간선은 보라를 고른 사건에만 쓴다: 고르지 않은 점은 회색 고리(--line3 2px, 3:1 이상), 고른 점은 채운 보라이고 후광(outline)이 없으며, 연결선·스크롤바는 --line3이고 opacity로 흐리지 않는다(.5면 3:1 아래)', () => {
  expect(timelineCss.match(/\.world-timeline-dot\{([^}]*)\}/)?.[1]).toMatch(/border:2px solid var\(--line3\)/)
  const picked = timelineCss.match(/\.world-timeline-event\[aria-pressed=true\] \.world-timeline-dot\{([^}]*)\}/)?.[1] ?? ''
  expect(picked).toMatch(/background:var\(--pri\);border-color:var\(--pri\)/)
  expect(picked).not.toMatch(/outline/)
  const svg = timelineCss.match(/\.world-timeline-board svg\{([^}]*)\}/)?.[1] ?? ''
  expect(svg).toMatch(/color:var\(--line3\)/)
  expect(svg).not.toMatch(/opacity/)
  expect(timelineCss.match(/\.world-timeline-scroll\{([^}]*)\}/)?.[1]).toMatch(/scrollbar-color:var\(--line3\) var\(--surface\)/)
  expect(timelineCss.match(/\.world-timeline-event strong\{([^}]*)\}/)?.[1]).toMatch(/font-weight:600/)
  expect(timelineCss).toMatch(/\.world-timeline-event\[aria-pressed=true\] strong\{color:var\(--pri-ink\);font-weight:700\}/) // 고른 사건의 보라 제목은 그대로
})

it('마법사 헤더의 저장됨 칩(.chip.ok[role=status])은 평소 상태라 강조색이 아니라 회색 칩이고(공개 칩은 그대로), 이 화면 헤더 칩은 700이 아니라 600이다', () => {
  expect(rule((s) => s === '.world-manage-hero .chip.ok[role=status]')?.body).toMatch(/background:var\(--muted-bg\);color:var\(--sub\)/)
  expect(rules.some((r) => r.selector === '.world-manage-hero .chip.ok')).toBe(false) // role 없는 공개 칩의 보라는 의미가 있어 그대로
  expect(rule((s) => s === '.world-manage-hero .ep-chips .chip')?.body).toMatch(/font-weight:600/)
  expect(episodeCss).not.toContain('world-manage-hero') // 공용 틀·/content 작품 관리 히어로 칩은 그대로다
})

it('카드 편집기 미리보기: 커서 문단의 노란 면(분할 보기 전용 표시)을 끄고, 링크는 Toast 기본 파랑이 아니라 이 화면의 강조색(--tacc)이다 — 둘 다 .world-card-editor 범위이고 Toast 어두운 테마 규칙(특이도 (0,3,1))보다 한 단계 높다', () => {
  const ui = '.world-card-editor .toastui-editor-defaultUI .toastui-editor-contents'
  expect(rule((s) => s === ui + ' .toastui-editor-md-preview-highlight::after')?.body).toMatch(/display:none/)
  expect(rule((s) => s === ui + ' :is(a,a:hover)')?.body).toMatch(/color:var\(--tacc\)/)
  expect(rules.every((r) => !/toastui/.test(r.selector) || r.selector.startsWith('.world-card-editor '))).toBe(true) // 범위 밖(집필실 원고 편집기)은 건드리지 않는다
})

it('게시판 표 머리는 회색 띠가 아니라 아래 선 하나다(관리자 표와 같은 규칙, 이 화면 범위): 공용 worldBoard.css는 그대로라 /worlds/:id의 표는 띠가 남는다', () => {
  expect(rule((s) => s === '.world-card-library .worlds-board-table th')?.body).toMatch(/background:none;border-bottom:1px solid var\(--line2\)/)
})

// ── 5단계 polish: 정렬·간격·390 탭 줄·상태 마감(색·구조·문구는 그대로) ────────────────────────────────────────
it('900px 이하 세계관 메뉴의 탭 줄(nav)도 공용 episode.css의 줄바꿈 규칙을 그대로 쓴다(탭 다섯 개가 모두 보인다) — 세계관 전용 덮어쓰기는 없다', () => {
  expect(css).not.toMatch(/world-menu-row nav\{flex-wrap/)
  expect(episodeCss).toContain('.ep-menu nav{display:flex;flex-wrap:wrap;gap:4px}')
})

it('공개 범위·장르 줄은 라벨은 위 선·컨트롤은 아래 선에 맞춘다: 높이가 다른 seg(약 48px)와 select(약 40px)의 아래를 맞추면 라벨이 10px 어긋났다', () => {
  expect(rule((s) => s === '.episode-app .world-publish')?.body).toMatch(/align-items:stretch/)
  expect(rule((s) => s === '.episode-app .world-publish')?.body).not.toMatch(/align-items:flex-end/)
  expect(rule((s) => s === '.episode-app .world-publish .field')?.body).toMatch(/justify-content:space-between/) // .field는 세로 flex: 라벨 위·컨트롤 아래
})

it('마법사(data-view=wizard) 히어로는 표지를 위 선에 맞춘다(오른쪽 열이 행동 줄 때문에 더 길어 가운데 정렬이면 표지가 떠 보인다). 관리 보기의 히어로는 그대로 가운데다', () => {
  expect(rule((s) => s === '.episode-app .world-manage-hero[data-view=wizard]')?.body).toMatch(/align-items:start/)
  expect(rule((s) => s === '.episode-app .world-manage-hero[data-view]')?.body).toMatch(/align-items:center/)
})

it('시간선 상세는 카드 글자 선과 같은 x에서 시작하고(좌우 안쪽 여백 없음), 점과 제목 사이 간격은 8px다 — 점 중심 y(행 top 22 + 시점 1lh + 간격 8 + 점 반지름 7)에 맞춰 연결선 좌표도 58이다', () => {
  expect(timelineCss.match(/\.world-timeline-description\{([^}]*)\}/)?.[1]).toMatch(/padding:12px 0(;|$)/)
  expect(timelineCss.match(/\.world-timeline-event\{([^}]*)\}/)?.[1]).toMatch(/gap:8px/)
  expect(timelineCss.match(/\.world-timeline-event\{([^}]*)\}/)?.[1]).not.toMatch(/gap:15px/)
})

it('카드 편집 화면의 상단 바는 600px 이하에서 오른쪽 묶음(저장 상태·테마)이 100% 폭으로 다음 줄에 내려가지 않고 같은 줄 오른쪽 끝에 붙는다', () => {
  expect(css).toMatch(/@media\(max-width:600px\)\{\.world-card-studio \.writing-bar-end\{width:auto;margin-left:auto\}\}/)
  expect(writingCss).toContain('.writing-bar-end { justify-content: flex-start; width: 100%; }') // 집필실 공용 규칙은 그대로다
})

it('게시판 미리보기는 왼쪽 안쪽 여백 56px(선택 칸 44 + 칸 여백 12)로 표 열에 맞고, 720px 이하에서는 20px로 줄며 정보 상자가 본문 위로 쌓인다(공개 카드 페이지의 뷰포트 규칙은 채팅 레일을 몰라 컨테이너 쿼리로 대신한다)', () => {
  expect(rule((s) => s === '.world-preview')?.body).toMatch(/padding:6px 20px 16px 56px/)
  expect(css).toContain('@container worlds-board (max-width:720px){.world-preview{padding-left:20px}.world-preview .nw-info{float:none;width:100%;margin:0 0 14px}}')
  expect(rule((s) => s === '.world-preview .nw-info .worlds-tags')?.body).toBe('display:flex;flex-wrap:wrap;gap:6px;margin:0;padding:0;list-style:none') // 공개 카드 페이지의 태그 칩 줄(worlds.css는 이 화면에서 불러오지 않는다)
})

it('카드 레일의 쪽 이동은 레일 글과 같은 x(24px)에서 시작하는 왼쪽 정렬이고, 한 줄에 들어가도록 간격 6px·select 최소 폭 56px다(가운데 정렬로 263px를 꽉 채우던 것)', () => {
  const nav = rule((s) => s === '.world-card-studio .writing-rail .page-controls')?.body ?? ''
  expect(nav).toMatch(/padding-inline-start:24px/)
  expect(nav).toMatch(/justify-content:flex-start/)
  expect(nav).toMatch(/gap:6px/)
  expect(rule((s) => s === '.world-card-studio .writing-rail .page-controls select.inp')?.body).toMatch(/min-width:56px/)
})

// ── 상단바를 사이드바로 합치기: 관리 모드는 공용 상단바(Gnb) 없이 사이드바(.ep-menu)가 화면 높이를 쓴다 ────────────────────────────────
/** 주석을 지운 CSS에서 `@media <조건>{ … }` 안의 규칙 본문을 모은다. 같은 조건의 덩어리가 여러 개여도 모두 보고, 안쪽 규칙은 한 단계라 규칙 파서가 그대로 읽는다. 없으면 빈 글자다. */
const bare = css.replace(/\/\*[\s\S]*?\*\//g, '')
const mediaRule = (query: string, selector: string) => {
  const head = `@media${query}{`
  const bodies: string[] = []
  for (let at = bare.indexOf(head); at !== -1; at = bare.indexOf(head, at + 1)) {
    let depth = 0
    let end = at + head.length - 1
    for (; end < bare.length; end++) {
      if (bare[end] === '{') depth++
      else if (bare[end] === '}' && --depth === 0) break
    }
    for (const [, sel, body] of bare.slice(at + head.length, end).matchAll(/([^{}]+)\{([^}]*)\}/g)) if (sel.trim() === selector) bodies.push(body)
  }
  return bodies.join(';')
}
const wide = (selector: string) => mediaRule('(min-width:901px)', selector)
const narrow = (selector: string) => mediaRule('(max-width:900px)', selector)

it('관리 화면 사이드바 틀(위치·접기·맨 위/아래 줄·넓은 화면 폭)은 공용 shared/episode.css 한 곳에만 있다 — 세계관 전용 파일에는 틀 규칙이 없고 세계관 전용 규칙(채팅 열기 슬롯·저장 영역·AI 채팅 레일)만 남는다', () => {
  expect(css).not.toMatch(/world-menu-(top|logo|toggle|body|tools|account|back)\b/)
  expect(css).not.toContain('.world-content.ep-manage')
  expect(css).not.toMatch(/(^|\})\.ep-menu\{|\.ep-main:has\(|\.world-studio:has\(/m)
  expect(episodeCss).not.toContain('world-menu') // 공용 파일은 세계관 전용 이름을 모른다
  expect(episodeCss).not.toContain('world-content')
})

it('AI 채팅 레일은 상단바가 없는 관리 모드(901px 이상)에서 화면 맨 위부터 화면 높이를 쓰고, 상단바가 남는 작성 모드는 65px 아래 그대로다', () => {
  expect(rule((s) => s === '.world-chat')?.body).toMatch(/top:65px;width:auto;height:calc\(100dvh - 65px\)/)
  expect(wide('.episode-app:has(.ep-manage) .world-chat')).toMatch(/top:0;height:100dvh/)
  expect(narrow('.episode-app:has(.ep-manage) .world-chat')).toBe('') // 900px 이하는 화면을 덮는 서랍이다
})

// ── 관계도 보기: 세계관 머리 없이 캔버스가 내용 열을 가득 채운다(사용자 요청) ─────────────────────────────────
it('관계도 보기(.ep-content[data-view=people])는 내용 카드의 안쪽 여백·테두리를 없애 캔버스가 내용 열 전체 폭을 쓰고, 캔버스 아래에는 폼·표가 없다', () => {
  expect(rule((s) => s === '.ep-manage .ep-content[data-view=people]>*')?.body).toMatch(/max-width:none;margin-inline:0/) // 공용 틀의 읽기 폭(1072px) 제한을 이 보기에서만 푼다
  expect(rule((s) => s === '.ep-content[data-view=people]>.ep-card')?.body).toMatch(/padding:0;border:0;background:none;margin-bottom:0/)
  expect(rule((s) => s === '.ep-content[data-view=people]>.chip')?.body).toMatch(/display:flex;width:fit-content;margin:0 0 8px/) // 머리가 없는 이 보기의 관계 입력 미적용 칩 한 줄
  expect(css).not.toMatch(/relationship-service|relationship-list|relationship-table/) // 예전 하단 관계 추가 폼·관계 목록 표의 규칙은 없다
})

it('관계도 캔버스 높이는 100dvh에서 캔버스 위쪽만 뺀 값이라 캔버스 아래 끝이 화면 끝에 닿고 최소 480px다(위쪽 길이는 캔버스가 재서 --rf-top으로 준다). 터치 기기도 같다(스크롤은 캔버스 위 줄에서 시작한다)', () => {
  expect(rule((s) => s === '.ep-content[data-view=people] .relationship-flow')?.body).toMatch(/height:max\(480px,calc\(100dvh - var\(--rf-top,200px\)\)\)/)
  expect(mediaRule('(pointer:coarse)', '.ep-content[data-view=people] .relationship-flow')).toBe('') // 64dvh 절충은 없다
})

// ── 관계도 보기: 캔버스 위 세로 공간을 줄인다(관계 기준 회차 한 줄, 알림이 있을 때만 위 한 줄, 도구·안내문은 캔버스 위에 겹침) ──────────────
const people = (tail: string) => rule((s) => s === `.ep-content[data-view=people] ${tail}`)?.body ?? ''
it('관계도 보기의 관계 기준 회차는 폼과 안내(상태) 문구를 한 줄에 놓고 위 여백 없이 카드 위에 붙으며, 입력은 넓은 화면의 마우스 기기에서만 36px다(좁은 화면(600px 이하)·터치는 전역 44px 보정 그대로)', () => {
  const box = people('.relationship-episode')
  expect(box).toMatch(/display:flex;flex-wrap:wrap;align-items:center/)
  expect(box).toMatch(/margin:0 0 6px/)
  expect(people('.relationship-episode .world-field-error')).toMatch(/flex:1 1 100%/) // 오류는 새 줄로
  expect(mediaRule('(min-width:601px) and (pointer:fine)', '.ep-content[data-view=people] .relationship-episode .inp')).toMatch(/min-height:36px/)
  expect(mediaRule('(pointer:fine)', '.ep-content[data-view=people] .relationship-episode .inp')).toBe('') // 좁은 화면의 마우스 기기(좁힌 데스크톱 창)는 전역 44px 보정(max-width:600px)을 덮지 않는다
})

it('관계도 보기의 위 한 줄(.relationship-bar: 삭제된 설정 알림만, 있을 때만 그려진다)은 세로 여백만 줄이고, 넓은 화면의 마우스 기기는 버튼을 32px 안팎으로 줄인다', () => {
  expect(people('.relationship-bar')).toMatch(/padding:6px 12px/)
  expect(mediaRule('(min-width:601px) and (pointer:fine)', '.ep-content[data-view=people] .relationship-bar .btn.sm')).toMatch(/height:32px/)
  expect(css).not.toMatch(/relationship-center|relationship-toolbar|relationship-focus/) // 옛 설정 찾기 줄·도구줄·중심 줄은 없다(설정 찾기는 설정 패널로 옮겼다)
})

it('관계도 보기의 안내문은 묶음(.relationship-notes)으로 캔버스 아래 가운데에 겹쳐 눌리지 않게 하되 연결 취소 버튼만 누를 수 있다(캔버스 위쪽에는 겹치는 것이 없고, 범례는 없다)', () => {
  const notes = people('.relationship-notes')
  expect(notes).toMatch(/position:absolute;bottom:10px;left:50%;z-index:10/) // 도구(10)와 같고 설정 패널(20)·키보드 목록(25) 아래
  expect(notes).toMatch(/display:flex;flex-direction:column;align-items:center/)
  expect(notes).toMatch(/max-width:calc\(100% - 40px\)/)
  expect(notes).toMatch(/pointer-events:none/)
  const hint = people('.relationship-hint')
  expect(hint).toMatch(/border-radius:999px/)
  expect(hint).not.toMatch(/position:absolute|top:/) // 묶음이 자리를 잡는다
  expect(people('.relationship-hint .btn')).toMatch(/pointer-events:auto/)
  expect(people('.relationship-legend')).toBe('') // 선 모양이 한 가지라 범례는 없다
  expect(mediaRule('(max-width:600px),(pointer:coarse)', '.ep-content[data-view=people] .relationship-hint')).toBe('')
})

it('시간선은 가로 시간축이다: 설명은 컨테이너가 640px 이상이면 오른쪽 280px 패널이고 좁으면 아래(스크롤 상자도 낮춰 설명이 가까이 보인다)이며, 접힌 열 버튼(사건 N)은 알약 모양이고, 구간 이동 줄은 좁으면 줄바꿈한다', () => {
  expect(timelineCss).toMatch(/\.world-timeline\{[^}]*container-type:inline-size/) // 사이드바를 접고 펴도 컨테이너 폭으로 맞는다
  expect(timelineCss).toMatch(/@container \(min-width:640px\)\{\.world-timeline-body\{grid-template-columns:minmax\(0,1fr\) 280px\}\}/)
  expect(timelineCss).toMatch(/@container \(max-width:639px\)\{\.world-timeline-scroll\{max-height:clamp\(240px,40vh,400px\)\}\}/) // 좁아 설명이 아래로 가면 보드를 낮춰 가까이 둔다
  expect(timelineCss).not.toContain('880px')
  expect(timelineCss.match(/\.world-timeline-body\{([^}]*)\}/)?.[1]).toMatch(/display:grid/)
  expect(timelineCss.match(/\.world-timeline-more\{([^}]*)\}/)?.[1]).toMatch(/border-radius:999px/)
  expect(timelineCss.match(/\.world-timeline-pager\{([^}]*)\}/)?.[1]).toMatch(/flex-wrap:wrap/)
  expect(timelineCss.match(/\.world-timeline-board svg\{([^}]*)\}/)?.[1]).toMatch(/pointer-events:none/) // 눈금·선이 사건 버튼 누르기를 가리지 않는다
})

it('헤더 버튼 줄(.acts)은 한 줄로 흐른다: 독자 시점 안내문이 줄 전체(flex-basis:100%)를 차지해 버튼이 세로로 쌓이지 않는다', () => {
  expect(css).toMatch(/\.episode-app \.world-manage-hero \.acts\{[^}]*flex-wrap:wrap/)
  expect(css).not.toContain('acts-note')
  expect(css).not.toMatch(/\.world-manage-hero[^{]*\{[^}]*flex-basis:100%/)
})

it('헤더 버튼 줄의 링크 버튼(a.btn: 독자 시점으로 보기)은 옆의 button 버튼(내보내기)처럼 밑줄이 없다: 공용 .btn은 text-decoration을 정하지 않아 순수 <a>에는 브라우저 밑줄이 남는다(공개 화면 보기는 Go의 data-route-link가 이미 없앴다)', () => {
  expect(rule((s) => s === '.world-manage-hero .acts a.btn')?.body).toMatch(/text-decoration:\s*none/)
})

// ── 개요 탭: 작품 관리 개요(WorkDashboard)처럼 위에 지표 띠, 아래에 구획 카드(impeccable audit R2) ─────────────────────────
const overviewTab = '.ep-content[data-view=overview]'
const asCard = (tail: string) => rule((s) => s === `${overviewTab} ${tail}`)?.body ?? ''

it('개요 탭은 바깥 내용 카드(.tcard.ep-card)의 면을 지워 구획 카드가 카드 안의 카드가 되지 않는다(관계도 보기와 같은 방식, 카드 요소·scroll-margin은 그대로)', () => {
  const box = rule((s) => s === `${overviewTab}>.ep-card`)?.body ?? ''
  expect(box).toMatch(/padding:0;border:0;background:none;box-shadow:none/)
  expect(box).toMatch(/margin-bottom:0/) // 면이 없는 껍데기 아래에 32px 빈 띠를 남기지 않는다
})

it('개요 폼은 560px 폭 제한을 풀고 구획 카드를 내용 열을 채우는 auto-fit 격자에 놓는다: 기본 정보·저장 줄·삭제는 전체 폭이고 공개 설정·표지는 둘째 줄 반폭 두 카드다(360px 미만이면 1열)', () => {
  expect(asCard('.world-info-edit')).toMatch(/max-width:none/) // 공용 .episode-app .ep-edit의 560px보다 특이도가 높다
  expect(asCard('.world-info-edit')).toMatch(/margin-top:0/) // 지표 구획과의 간격은 .ep-dash의 gap 하나가 정한다
  expect(asCard('.world-info-edit>fieldset')).toMatch(/grid-template-columns:repeat\(auto-fit,minmax\(min\(100%,360px\),1fr\)\)/)
  expect(asCard('.world-info-edit>fieldset>:is(.world-info-basic,.ep-edit-actions,.ep-delete,p)')).toMatch(/grid-column:1\/-1/)
  expect(rules.filter((r) => r.selector.includes('.world-cover-edit') && /grid-column/.test(r.body))).toEqual([]) // 표지는 전체 폭이 아니라 공개 설정 옆 반폭이다(오른쪽이 비지 않게)
  expect(asCard('.world-info-edit .ep-edit-actions,' + overviewTab + ' .world-info-edit>fieldset>p')).toMatch(/margin:0/) // 격자 gap 위에 .ep-card의 위 여백이 겹치지 않게
})

it('구획 카드 면은 운영 설정 카드(.ep-settings-cards)와 같은 값이고(--surface·1px --line2·16px·20px 24px) 삭제 카드만 빨간 테두리다', () => {
  expect(asCard('.world-info-card')).toMatch(/box-sizing:border-box;min-width:0;margin:0;padding:20px 24px;border:1px solid var\(--line2\);border-radius:16px;background:var\(--surface\)/)
  expect(asCard('.world-info-card.ep-delete')).toMatch(/border-color:color-mix\(in srgb,var\(--danger\) 35%,var\(--line2\)\)/)
  expect(asCard('.world-info-basic')).toMatch(/display:grid;align-content:start;gap:16px/)
  expect(asCard('.world-info-card .world-publish')).toMatch(/margin:0/) // 공개 설정 묶음의 위 16px·아래 12px 여백(.episode-app .world-publish)은 카드 안에서 쓰지 않는다
})

it('삭제 버튼이 잠겨 삭제할 수 없는 동안(연결된 소설이 있음) 삭제 카드는 다른 카드와 같은 회색 테두리라 누를 수 없는 동작이 개요에서 가장 강한 색을 갖지 않는다(삭제할 수 있을 때의 옅은 위험색은 위 규칙 그대로)', () => {
  // :disabled가 아니라 속성이다: 바깥 fieldset[disabled](vm.busy, 저장하는 동안)에도 :disabled가 걸려 저장할 때마다 테두리가 회색으로 깜빡인다.
  expect(asCard('.world-info-card.ep-delete:has(.ep-danger[disabled])')).toMatch(/border-color:var\(--line2\)/)
})

it('공개 설정 카드 안의 공개 범위 토글·장르 선택은 카드 폭을 채운다(한 줄에 하나씩이고 토글 200px·선택 150px 고정이 아니다)', () => {
  expect(asCard('.world-publish .field')).toMatch(/flex:1 1 100%/)
  expect(asCard('.world-publish :is(.seg,select)')).toMatch(/width:100%/)
})

it('평소 비어 있는 저장 알림 문단(p[role=status]:empty)은 격자 칸을 만들지 않아 저장 줄과 삭제 카드 사이가 카드 사이 간격(16px) 하나다', () => {
  expect(asCard('.world-info-edit>fieldset>p[role=status]:empty')).toMatch(/position:absolute/) // 절대 위치 자식은 격자 트랙·gap을 만들지 않고 알림 영역(live region)은 접근성 트리에 남는다
})

it('카드·구획 제목(지표 h3·기본 정보 h3·공개 설정 legend·표지 이름)은 같은 16px/700이고, .ep-tab 안에서만 걸리는 공용 h3 규칙에 기대지 않는다', () => {
  const title = rule((s) => s.includes(`${overviewTab} .ep-dash section>h3`) && s.includes(`${overviewTab} .world-info-card>h3`) && s.includes(`${overviewTab} .world-info-card legend`) && s.includes(`${overviewTab} .world-info-card .world-cover-label`))
  expect(title?.body).toMatch(/margin:0;padding:0;font-size:16px;font-weight:700;line-height:1.5/)
  expect(asCard('.world-info-card legend')).toMatch(/margin-bottom:16px/) // 제목 아래 간격은 기본 정보 카드(gap 16px)와 같다
})

it('지표 띠는 작품 관리 개요의 .ep-dash·.ep-metrics를 다시 정의하지 않고 개요 안에서 칸의 최소 폭만 120px로 줄인다(채팅을 연 1440px의 내용 열 약 800px에서 6칸이 5+1로 갈라지지 않게)', () => {
  const selectors = rules.map((r) => r.selector)
  for (const shared of ['.ep-dash', '.ep-metrics', '.ep-metrics>div', '.ep-metrics dd']) expect(selectors, shared).not.toContain(shared)
  expect(asCard('.ep-metrics>div')).toMatch(/flex-basis:120px/)
  expect(asCard('.ep-metrics dd.world-metric-title')).toMatch(/font-size:14px;font-weight:600/) // 연결된 소설 제목은 숫자 칸(22px)이 아니라 보조 글 크기다
})

it('설정 카드 표 스크롤(.world-board-scroll)은 position:relative라 열 머리·셀의 .sr-only absolute가 스크롤 상자를 빠져나와 문서를 늘리지 않는다', () => {
  expect(rule((s) => s === '.world-board-scroll')?.body).toMatch(/position:\s*relative/)
})

it('표지 카드는 601px부터 지금 표지(160px)를 왼쪽에 띄우고 버튼·안내를 그 오른쪽에 흘려 오른쪽이 비지 않고(반폭 카드도 같다: 카드는 360px 아래로 줄지 않아 오른쪽 열이 130px 아래가 되지 않는다), 600px 이하는 기존처럼 세로로 쌓인다', () => {
  const from601 = (selector: string) => mediaRule('(min-width:601px)', selector)
  expect(from601(`${overviewTab} .world-cover-edit`)).toMatch(/display:flow-root/) // 띄운 표지를 카드 높이에 포함한다
  expect(from601(`${overviewTab} .world-cover-edit>.world-cover-now`)).toMatch(/float:left/)
  expect(from601(`${overviewTab} .world-cover-edit>.world-cover-label`)).toMatch(/display:block;margin-bottom:16px/)
  expect(rule((s) => s === '.world-cover-edit')?.body).toMatch(/display:grid/) // 기본(좁은 화면)은 세로 한 열 그대로
})
