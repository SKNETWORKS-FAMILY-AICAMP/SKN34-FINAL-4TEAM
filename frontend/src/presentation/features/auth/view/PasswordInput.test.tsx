// @vitest-environment jsdom
import '../../../../test/testLocks'

import { cleanup, fireEvent, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { renderApp } from '../../../../test/renderApp'

afterEach(() => { cleanup(); vi.unstubAllGlobals(); window.history.replaceState(null, '', '/') })

const respond = (status: number) => vi.fn(async (path: string) => {
  if (path.endsWith('/csrf')) return Response.json({ csrfToken: 'c' })
  if (path.endsWith('/refresh')) return new Response(null, { status: 401 })
  return new Response(null, { status })
})
const field = (label: string) => screen.getByLabelText<HTMLInputElement>(label)
const enter = (label: string, value: string) => fireEvent.change(field(label), { target: { value } })
const toggle = () => screen.getByRole('button', { name: /비밀번호 (보기|숨기기)/ })
const submit = (button: string | RegExp) => fireEvent.submit(screen.getByRole('button', { name: button }).closest('form')!)

describe('비밀번호 보기 토글', () => {
  it('로그인 비밀번호는 보기/숨기기로 type만 바꾸고 값·autocomplete·aria 속성을 지킨다', async () => {
    vi.stubGlobal('fetch', respond(401))
    renderApp('/login')
    const input = field('비밀번호')
    enter('이메일', 'reader@example.com')
    enter('비밀번호', 'secret-password')
    // 자격 증명 실패로 aria-describedby가 붙은 상태에서도 토글이 속성을 지우지 않는다.
    submit('로그인')
    await screen.findByRole('alert')
    expect(input.type).toBe('password')
    expect(input.getAttribute('aria-describedby')).toBe('login-error')
    // 제출 뒤 비밀번호는 지워진다(기존 동작). 다시 입력한 값이 토글에서 그대로 남는지 본다.
    enter('비밀번호', 'secret-password')

    fireEvent.click(toggle())
    expect(input.type).toBe('text')
    expect(input.value).toBe('secret-password')
    expect(input.autocomplete).toBe('current-password')
    expect(input.getAttribute('aria-describedby')).toBe('login-error')
    expect(toggle().getAttribute('aria-pressed')).toBe('true')
    expect(toggle().getAttribute('aria-label')).toBe('비밀번호 숨기기')

    fireEvent.click(toggle())
    expect(input.type).toBe('password')
    expect(input.value).toBe('secret-password')
    expect(toggle().getAttribute('aria-pressed')).toBe('false')
    expect(toggle().getAttribute('aria-label')).toBe('비밀번호 보기')
  })

  it('폼을 제출하면 보이던 비밀번호를 다시 숨긴다', () => {
    vi.stubGlobal('fetch', respond(401))
    renderApp('/login')
    enter('이메일', 'reader@example.com')
    enter('비밀번호', 'secret-password')
    fireEvent.click(toggle())
    expect(field('비밀번호').type).toBe('text')
    submit('로그인')
    expect(field('비밀번호').type).toBe('password')
    expect(toggle().getAttribute('aria-pressed')).toBe('false')
  })
})

describe('회원가입 인라인 오류', () => {
  const blur = (label: string) => fireEvent.blur(field(label))

  it('이메일 형식 오류는 칸을 벗어날 때 그 칸 아래에 보이고, 고치면 사라진다', () => {
    vi.stubGlobal('fetch', respond(202))
    renderApp('/me/signup')
    enter('이메일', 'reader')
    blur('이메일')
    const error = screen.getByText('이메일 형식을 확인해 주세요')
    expect(error.id).toBe('signup-email-error')
    expect(field('이메일').getAttribute('aria-invalid')).toBe('true')
    expect(field('이메일').getAttribute('aria-describedby')).toBe('signup-email-error')
    enter('이메일', 'reader@example.com')
    expect(screen.queryByText('이메일 형식을 확인해 주세요')).toBeNull()
    expect(field('이메일').getAttribute('aria-invalid')).toBe('false')
    expect(field('이메일').getAttribute('aria-describedby')).toBeNull()
  })

  it('비밀번호 규칙 오류는 칸을 벗어날 때 보이고, 고치면 사라진다', () => {
    vi.stubGlobal('fetch', respond(202))
    renderApp('/me/signup')
    enter('비밀번호', 'short')
    blur('비밀번호')
    expect(screen.getByText('비밀번호는 8자 이상이에요')).toBeTruthy()
    expect(field('비밀번호').getAttribute('aria-invalid')).toBe('true')
    expect(field('비밀번호').getAttribute('aria-describedby')).toBe('signup-password-help signup-password-error')
    enter('비밀번호', 'password123')
    expect(screen.queryByText('비밀번호는 8자 이상이에요')).toBeNull()
  })

  it('비밀번호 확인 불일치는 칸을 벗어날 때 보이고, 고치면 사라진다', () => {
    vi.stubGlobal('fetch', respond(202))
    renderApp('/me/signup')
    enter('비밀번호', 'password123')
    enter('비밀번호 확인', 'password124')
    blur('비밀번호 확인')
    expect(screen.getByText('비밀번호가 서로 달라요')).toBeTruthy()
    expect(field('비밀번호 확인').getAttribute('aria-invalid')).toBe('true')
    expect(field('비밀번호 확인').getAttribute('aria-describedby')).toBe('signup-confirmation-error')
    enter('비밀번호 확인', 'password123')
    expect(screen.queryByText('비밀번호가 서로 달라요')).toBeNull()
  })

  it('칸을 벗어나 보인 오류는 그다음 칸으로 옮긴 초점을 되돌리지 않는다(제출 때만 첫 오류로 간다)', () => {
    vi.stubGlobal('fetch', respond(202))
    renderApp('/me/signup')
    enter('비밀번호', 'short')
    field('비밀번호 확인').focus()
    fireEvent.blur(field('비밀번호'))
    expect(screen.getByText('비밀번호는 8자 이상이에요')).toBeTruthy()
    expect(document.activeElement).toBe(field('비밀번호 확인'))
  })

  it('비밀번호를 확인 값에 맞게 고치면 남아 있던 불일치 오류도 사라진다', () => {
    vi.stubGlobal('fetch', respond(202))
    renderApp('/me/signup')
    enter('비밀번호', 'password123')
    enter('비밀번호 확인', 'password124')
    blur('비밀번호 확인')
    expect(screen.getByText('비밀번호가 서로 달라요')).toBeTruthy()
    enter('비밀번호', 'password124')
    expect(screen.queryByText('비밀번호가 서로 달라요')).toBeNull()
    expect(field('비밀번호 확인').getAttribute('aria-invalid')).toBe('false')
  })
})

describe('나머지 인증 화면의 비밀번호 보기 토글', () => {
  it.each([
    ['/auth/reset-password#token=secret', '새 비밀번호'],
    ['/auth/reset-password#token=secret', '새 비밀번호 확인'],
    ['/auth/verify-email#token=secret', '가입 비밀번호'],
    ['/me/signup', '비밀번호 확인'],
  ])('%s의 %s도 같은 토글을 가진다', (path, label) => {
    window.history.replaceState(null, '', path)
    vi.stubGlobal('fetch', respond(204))
    renderApp(path)
    const input = field(label)
    expect(screen.getAllByRole('button', { name: '비밀번호 보기' }).length).toBeGreaterThan(0)
    fireEvent.click(input.parentElement!.querySelector<HTMLButtonElement>('button[aria-label="비밀번호 보기"]')!)
    expect(input.type).toBe('text')
    expect(input.parentElement!.querySelector<HTMLButtonElement>('button')!.getAttribute('aria-label')).toBe('비밀번호 숨기기')
  })
})
