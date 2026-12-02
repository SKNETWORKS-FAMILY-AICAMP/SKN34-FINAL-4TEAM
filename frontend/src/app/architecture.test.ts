import { describe, expect, it } from 'vitest'

// frontend/AGENTS.md의 계층 규칙을 소스 문자열로 검사한다(테스트 파일 제외).
const sources = import.meta.glob(['../**/*.{ts,tsx}', '!../**/*.test.{ts,tsx}', '!../test/**'], { query: '?raw', import: 'default', eager: true }) as Record<string, string>
const files = (dir: string) => Object.entries(sources).filter(([path]) => path.startsWith(`../${dir}/`))

describe('프론트 계층 규칙', () => {
  it('View는 appContainer를 조회하지 않는다(ViewModel만 UseCase를 resolve)', () => {
    const bad = files('presentation').filter(([path, src]) => path.includes('/view/') && src.includes('appContainer')).map(([path]) => path)
    expect(bad).toEqual([])
  })

  it('Domain은 Presentation·Data·React를 import하지 않는다', () => {
    const bad = files('domain').filter(([, src]) => /from\s+['"](react['"/]|[./]+(presentation|data|app)\/)/.test(src)).map(([path]) => path)
    expect(bad).toEqual([])
  })

  it('Domain은 화면용 CSS 클래스·데모 원고 같은 표시·목업 값을 내보내지 않는다', () => {
    const domain = files('domain').map(([, src]) => src).join('\n')
    expect(domain).not.toMatch(/export const (inboxCls|IMPORT)\b/)
  })
})
