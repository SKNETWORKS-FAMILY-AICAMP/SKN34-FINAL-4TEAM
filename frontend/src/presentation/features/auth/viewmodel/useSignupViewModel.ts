import { useEffect, useRef, useState } from 'react'
import { appContainer } from '../../../../app/appContainer'
import { useAppSelector } from '../../../../app/store'
import { checkPassword, checkSignup, EMAIL } from '../../../../domain/entities/account'
import { DuplicateEmail } from '../../../../domain/repositories/SignupRepository'

export function useSignupViewModel() {
  const useCase = appContainer.resolve('signupUseCase')
  const busy = useRef(false)
  const active = useRef(true)
  const [pending, setPending] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [errors, setErrors] = useState<{ email?: string; nick?: string; p1?: string; p2?: string }>({})
  /** 오류가 제출 때 났는지 칸을 벗어날 때 났는지. 화면은 제출 때 난 오류로만 첫 오류 칸에 초점을 보낸다. */
  const [errorsFrom, setErrorsFrom] = useState<'submit' | 'blur' | null>(null)
  const [submittedEmail, setSubmittedEmail] = useState<string | null>(null)
  type SignupField = 'email' | 'nick' | 'p1' | 'p2'
  /** 제출 때 쓰는 가입 규칙(checkSignup·checkPassword)을 칸마다 그대로 적용해, 벗어날 때 그 칸의 오류만 만든다. */
  const checkField = (field: SignupField, input: { email: string; p1: string; p2: string }) => {
    if (field === 'email') return EMAIL.test(input.email.trim()) ? undefined : '이메일 형식을 확인해 주세요'
    if (field === 'p1') return checkPassword(input.p1) ?? undefined
    if (field === 'p2') return input.p1 === input.p2 ? undefined : '비밀번호가 서로 달라요'
    return undefined
  }
  useEffect(() => { active.current = true; return () => { active.current = false } }, [])
  const run = async (action: () => Promise<void>, success: string) => {
    if (busy.current) return false
    busy.current = true
    setPending(true)
    setMessage('')
    setError('')
    setErrors({})
    try {
      await action()
      if (!active.current) return false
      setMessage(success)
      return true
    } catch (e) {
      // 가입 요청의 409(이미 쓰는 이메일)는 일반 실패 대신 이메일 칸에 수정할 항목으로 안내한다.
      if (active.current) {
        if (e instanceof DuplicateEmail) { setErrors({ email: '이미 사용 중인 이메일이에요. 다른 이메일을 쓰거나 로그인해 주세요.' }); setErrorsFrom('submit') }
        else setError('요청을 처리하지 못했어요. 입력을 확인하고 다시 시도해 주세요.')
      }
      return false
    } finally { busy.current = false; if (active.current) setPending(false) }
  }
  return {
    pending, message, error, errors, errorsFrom, submittedEmail,
    /** 칸을 벗어날 때: 규칙에 맞지 않으면 그 칸의 오류를 보이고, 맞으면 이 칸의 이전 오류를 지운다. */
    checkField: (field: SignupField, input: { email: string; p1: string; p2: string }) => {
      setErrorsFrom('blur')
      setErrors((current) => ({ ...current, [field]: checkField(field, input) }))
    },
    /**
     * 입력을 고치면 그 칸의 오류를 지운다(한 글자만 고쳐도 보이는 오류가 맞지 않게 된다).
     * 비밀번호를 고치면 확인 칸의 불일치 오류도 지운다(두 값이 같아진 뒤 남은 오류가 맞지 않게 된다).
     */
    clearFieldError: (field: SignupField) => {
      setErrorsFrom('blur')
      setErrors((current) => {
        const next = field === 'p1' ? { ...current, p1: undefined, p2: undefined } : { ...current, [field]: undefined }
        const changed = (['email', 'nick', 'p1', 'p2'] as const).some((key) => next[key] !== current[key])
        return changed ? next : current
      })
    },
    signup: async (input: { email: string; nick: string; p1: string; p2: string }) => {
      if (busy.current || submittedEmail) return false
      const issue = checkSignup(input)
      if (issue) { setErrors({ [issue.field]: issue.message }); setErrorsFrom('submit'); setError(''); setMessage(''); return false }
      const email = input.email.trim()
      const ok = await run(() => useCase.signup({ email, nickname: input.nick.trim(), password: input.p1 }), '가입 요청을 받았어요. 확인 메일을 확인해 주세요.')
      if (ok) setSubmittedEmail(email)
      return ok
    },
    resend: async (email: string) => {
      if (busy.current || submittedEmail) return false
      if (!EMAIL.test(email.trim())) { setErrors({ email: '이메일 형식을 확인해 주세요' }); setErrorsFrom('submit'); setError(''); setMessage(''); return false }
      const ok = await run(() => useCase.resendVerification(email.trim()), '요청을 받았어요. 해당 계정이 있으면 확인 메일이 발송됩니다.')
      if (ok) setSubmittedEmail(email.trim())
      return ok
    },
    startOver: () => { if (!busy.current) { setSubmittedEmail(null); setMessage(''); setError(''); setErrors({}); setErrorsFrom(null) } },
  }
}

export function useVerifyEmailViewModel(change = false) {
  const signedIn = useAppSelector((state) => state.session.role !== null)
  const started = useRef(false)
  const active = useRef(true)
  const token = useRef<string | null>(null)
  const busy = useRef(false)
  const [password, setPassword] = useState('')
  const [passwordError, setPasswordError] = useState('')
  const [result, setResult] = useState<{ state: 'ready' | 'pending' | 'success' | 'error'; message: string }>({
    state: change ? 'pending' : 'ready', message: change ? '이메일 변경을 확인하고 있어요.' : '',
  })
  useEffect(() => {
    active.current = true
    if (!started.current) {
      started.current = true
      token.current = new URLSearchParams(window.location.hash.slice(1)).get('token')
      window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search)
      if (!token.current) setResult({ state: 'error', message: change ? '인증 링크가 올바르지 않아요.' : '인증 링크가 올바르지 않아요. 확인 메일을 다시 요청해 주세요.' })
      else if (change) {
        void appContainer.resolve('profileUseCase').verifyEmailChange(token.current).then(
          () => { if (active.current) setResult({ state: 'success', message: '이메일 변경이 완료됐어요.' }) },
          () => { if (active.current) setResult({ state: 'error', message: '이메일을 변경하지 못했어요. 링크가 만료됐거나 이미 사용됐을 수 있어요.' }) },
        )
      } else setResult({ state: 'ready', message: '' })
    }
    return () => { active.current = false }
  }, [change])
  const submit = async () => {
    if (change || busy.current || !token.current || result.state === 'success') return
    const issue = checkPassword(password)
    setPasswordError(issue ?? '')
    if (issue) return
    busy.current = true
    setResult({ state: 'pending', message: '이메일을 확인하고 있어요.' })
    try {
      await appContainer.resolve('signupUseCase').verifyEmail(token.current, password)
      if (!active.current) return
      token.current = null
      setPassword('')
      setResult({ state: 'success', message: '이메일 인증이 완료됐어요. 로그인해 주세요.' })
    } catch (e) {
      // 409는 같은 이메일 회원이 이미 있다는 뜻이라 비밀번호 오류가 아니라 로그인을 안내한다(#565).
      if (active.current) setResult({ state: 'error', message: e instanceof DuplicateEmail ? '이미 가입된 이메일이에요. 로그인해 주세요.' : '이메일을 인증하지 못했어요. 가입 비밀번호를 확인해 주세요. 링크가 만료됐거나 이미 사용됐을 수도 있어요.' })
    } finally { busy.current = false }
  }
  return { ...result, signedIn, password, setPassword, passwordError, submit, canVerify: !change && !!token.current }

}
