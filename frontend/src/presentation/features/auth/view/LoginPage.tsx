import { Link } from 'react-router'
import { useDocumentTitle } from '../../../shared/useDocumentTitle'
import { useLoginViewModel } from '../viewmodel/useLoginViewModel'
import { AuthLayout } from './AuthLayout'
import { PasswordInput } from './PasswordInput'
import { useFocusOnAppear } from './useFocusOnAppear'

/** L01 로그인: Core에서 확인한 사용자와 권한만 세션에 반영합니다. */
export function LoginPage() {
  const vm = useLoginViewModel()
  useDocumentTitle('로그인')
  const alertRef = useFocusOnAppear<HTMLParagraphElement>(vm.error)
  const invalid = { 'aria-invalid': vm.invalid, 'aria-describedby': vm.invalid ? 'login-error' : undefined }
  return <AuthLayout title="로그인" intro="이메일 확인을 마친 계정으로 로그인해 주세요.">
    {vm.loginMsg && <div className="policy" role="status">{vm.loginMsg}</div>}
    {vm.error && <p ref={alertRef} id="login-error" role="alert" tabIndex={-1}>{vm.error}</p>}
    <form id="lgf" className="auth-form" noValidate aria-busy={vm.pending} onSubmit={(e) => {
      e.preventDefault()
      const data = new FormData(e.currentTarget)
      const password = e.currentTarget.elements.namedItem('password')
      // 요청을 보냈을 때만 비밀번호를 지운다. 입력 오류로 보내지 않았으면 고쳐서 바로 다시 보낼 수 있게 둔다.
      if (vm.submit(String(data.get('email') ?? '').trim(), String(data.get('password') ?? '')) && password instanceof HTMLInputElement) password.value = ''
    }}>
      <label className="field">이메일<input className="inp" name="email" type="email" autoComplete="username" required maxLength={254} readOnly={vm.pending} {...invalid} /></label>
      <PasswordInput label="비밀번호" className="inp" name="password" autoComplete="current-password" required readOnly={vm.pending} {...invalid} />
      <button className="btn pri" type="submit" disabled={vm.pending}>{vm.pending ? '로그인 중…' : '로그인'}</button>
    </form>
    {/* 채운 로그인 / 테두리 회원가입으로 주·보조 동작을 나누고, 계정 찾기 링크는 점으로 나눈 작은 목록으로 둔다. */}
    <Link to="/me/signup" className="btn lg-signup">회원가입</Link>
    <nav className="lg-links" aria-label="로그인 도움"><ul>
      <li><Link to="/auth/forgot-password">비밀번호 찾기</Link></li>
      <li><Link to="/auth/resend-verification">이메일 인증·확인 메일 재발송</Link></li>
      <li><Link to="/me/inquiry">로그인 문의</Link></li>
    </ul></nav>
  </AuthLayout>
}
