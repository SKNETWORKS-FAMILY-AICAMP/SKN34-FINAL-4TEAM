import { readFileSync } from 'node:fs'
import { expect, it } from 'vitest'

const css = readFileSync(new URL('./writing.css', import.meta.url), 'utf8')

it('좁은 화면의 문서 끝에서 맨 위로 버튼(#top)이 채팅 전송 버튼을 덮지 않게 그 아래를 비운다(#636 E2E)', () => {
  const narrow = [...css.matchAll(/@media \(max-width: 900px\) \{([\s\S]*?)\n\}/g)].map((m) => m[1]).join('')
  expect(narrow).toContain('.writing-studio .studio-workspace:has(> .writing-chat) { padding-bottom: 84px; }')
})

it('600px 이하 집필실은 상단 바가 문서와 함께 올라가고 본문 툴바만 화면 맨 위에 붙는다 (세계관 설정 편집 화면은 그대로)', () => {
  // 상단 바는 오른쪽 묶음이 다음 줄로 접혀 3줄(≈180px)이 되는데 sticky라 원고 면적의 약 4분의 1을 스크롤 내내 가렸다. 601~900px은 한 줄에 가까워 그대로 붙어 있다.
  const narrow = css.match(/@media \(max-width: 600px\) \{([\s\S]*?)\n\}/)?.[1] ?? ''
  expect(narrow).toMatch(/\.writing-studio:not\(\.world-card-studio\) \.sbar \{\s*position:\s*static;?\s*\}/)
  // 상단 바가 문서와 함께 올라가면 툴바가 붙을 자리는 화면 맨 위다(900px 이하 기본값 --writing-bar-height는 바가 붙어 있을 때의 자리).
  expect(narrow).toMatch(/\.writing-studio:not\(\.world-card-studio\) \{\s*--writing-toolbar-top:\s*0px;?\s*\}/)
})

it('집필실 AI 채팅 패널 면은 집필실 배경(--tbg)과 같다 — 브랜드 틴트 면을 두지 않는다(사용자 요청)', () => {
  expect(css).toMatch(/\.writing-studio \.writing-chat \{[^}]*--chat-bg: var\(--tbg\);/)
})

it('901px 이상 집필실(.writing-studio)은 화면 높이(100vh)에 overflow:clip이라 안쪽 absolute가 빠져나와도 창이 스크롤되지 않는다', () => {
  // clip은 스크롤 상자를 만들지 않아 sticky 상단 바(.sbar)와 fixed 팝업은 그대로다. hidden은 스크립트가 스크롤할 수 있어 쓰지 않는다.
  const wide = css.match(/@media \(min-width: 901px\) \{([\s\S]*?)\n\}/)?.[1] ?? ''
  expect(wide).toMatch(/\.writing-studio \{\s*height:\s*100vh;\s*overflow:\s*clip;?\s*\}/)
})
