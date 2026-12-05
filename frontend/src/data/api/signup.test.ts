import { afterEach, describe, expect, it, vi } from 'vitest'
import { DuplicateEmail } from '../../domain/repositories/SignupRepository'
import { SignupUseCase } from '../../domain/usecases/SignupUseCase'
import { signup, verifyEmail, resendVerification, signupRepository } from './signup'

afterEach(() => vi.unstubAllGlobals())

describe('가입 API', () => {
  it('CSRF 토큰을 확인하고 같은 출처로 가입을 요청한다', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(new Response(JSON.stringify({ csrfToken: 'csrf' }), { status: 200 })).mockResolvedValueOnce(new Response(null, { status: 202 }))
    vi.stubGlobal('fetch', fetch)
    await signup({ email: 'a@example.com', nickname: '독자', password: 'password' })
    expect(fetch).toHaveBeenNthCalledWith(2, '/api/v1/auth/signup', expect.objectContaining({ credentials: 'same-origin', headers: expect.objectContaining({ 'X-CSRF-TOKEN': 'csrf' }), body: JSON.stringify({ email: 'a@example.com', nickname: '독자', password: 'password' }) }))
  })
  it('이메일 확인은 유스케이스부터 가입 비밀번호를 함께 전송한다', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(Response.json({ csrfToken: 'csrf' })).mockResolvedValueOnce(new Response(null, { status: 204 }))
    vi.stubGlobal('fetch', fetch)
    await new SignupUseCase(signupRepository).verifyEmail('token', 'password123')
    expect(fetch).toHaveBeenNthCalledWith(2, '/api/v1/auth/verify-email', expect.objectContaining({
      method: 'POST', credentials: 'same-origin', body: JSON.stringify({ token: 'token', password: 'password123' }),
    }))
  })
  // 이미 가입된 이메일도 서버가 202로 받으므로(회원 여부 비노출) 가입 요청의 409·400은 이메일 중복 안내가 아닌 일반 실패다.
  it('가입 요청의 409·400은 이미 쓰는 이메일 오류가 아니라 일반 실패다', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(Response.json({ csrfToken: 'csrf' })).mockResolvedValueOnce(new Response(null, { status: 409 })).mockResolvedValueOnce(Response.json({ csrfToken: 'csrf' })).mockResolvedValueOnce(new Response(null, { status: 400 }))
    vi.stubGlobal('fetch', fetch)
    await expect(signup({ email: 'a@example.com', nickname: '독자', password: 'password' })).rejects.toThrow('Request failed')
    await expect(signup({ email: 'a@example.com', nickname: '독자', password: 'password' })).rejects.toThrow('Request failed')
    expect(fetch).toHaveBeenCalledTimes(4)
  })
  it('이메일 확인이 409로 거절되면 이미 가입된 이메일 오류로 알리고, 다른 거절은 일반 실패다', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(Response.json({ csrfToken: 'csrf' })).mockResolvedValueOnce(new Response(null, { status: 409 })).mockResolvedValueOnce(Response.json({ csrfToken: 'csrf' })).mockResolvedValueOnce(new Response(null, { status: 400 }))
    vi.stubGlobal('fetch', fetch)
    await expect(verifyEmail('token', 'password123')).rejects.toBeInstanceOf(DuplicateEmail)
    await expect(verifyEmail('token', 'password123')).rejects.not.toBeInstanceOf(DuplicateEmail)
    expect(fetch).toHaveBeenCalledTimes(4)
  })
  it('서버 거부와 잘못된 CSRF 응답을 실패로 처리한다', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(new Response(JSON.stringify({ csrfToken: 'csrf' }))).mockResolvedValueOnce(new Response(null, { status: 400 })).mockResolvedValueOnce(new Response('{}'))
    vi.stubGlobal('fetch', fetch)
    await expect(verifyEmail('token', 'password123')).rejects.toThrow()
    await expect(resendVerification('a@example.com')).rejects.toThrow()
    expect(fetch).toHaveBeenCalledTimes(3)
  })
})
