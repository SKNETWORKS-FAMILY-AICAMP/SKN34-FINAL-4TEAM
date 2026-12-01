import remarkGfm from 'remark-gfm'
import remarkParse from 'remark-parse'
import { unified } from 'unified'

// 물결표 하나(1~3화)는 취소선이 아니다. 공개 카드 렌더러와 검색이 같은 문법으로 읽는다.
export const cardMarkdownOptions = { singleTilde: false }
const parser = unified().use(remarkParse).use(remarkGfm, cardMarkdownOptions)
const inlineContainers = new Set(['paragraph', 'heading', 'strong', 'emphasis', 'delete', 'link', 'linkReference', 'tableCell'])
type TextNode = { type: string; value?: string; alt?: string | null; children?: TextNode[] }

function visibleText(node: TextNode): string {
  if (node.type === 'break') return ' '
  if (node.children) return node.children.map(visibleText).join(inlineContainers.has(node.type) ? '' : ' ')
  return node.alt ?? node.value ?? ''
}

export const normalizeCardMarkdownText = (text: string) => text.replace(/\s+/g, ' ').trim()

/** 링크 주소와 Markdown 구문을 건너뛰고 독자가 읽는 글을 얻는다. */
export const cardMarkdownText = (body: string) => normalizeCardMarkdownText(visibleText(parser.parse(body)))
