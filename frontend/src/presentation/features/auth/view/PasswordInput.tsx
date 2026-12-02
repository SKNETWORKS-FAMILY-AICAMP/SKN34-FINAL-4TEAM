import { useEffect, useId, useRef, useState, type InputHTMLAttributes, type ReactNode } from 'react'

import './passwordInput.css'

/**
 * 비밀번호 입력과 보기/숨기기 버튼을 함께 그린다. 넘긴 입력 속성은 그대로 두고 type만 password와 text로 바꿔
 * 값·커서·autocomplete·aria 속성을 지킨다. 폼 제출 뒤에는 다시 숨겨 로그인·가입 오류 뒤에 새로 고침 없이 보이지 않게 한다.
 */
/** `aside`는 레이블 줄 오른쪽 끝에 둘 링크(로그인의 비밀번호 찾기 등)다. */
export function PasswordInput({ label, aside, ...props }: { label: string; aside?: ReactNode } & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId()
  const [shown, setShown] = useState(false)
  const input = useRef<HTMLInputElement>(null)
  const toggleLabel = shown ? '비밀번호 숨기기' : '비밀번호 보기'
  useEffect(() => {
    const form = input.current?.closest('form')
    if (!form) return
    const hide = () => setShown(false)
    form.addEventListener('submit', hide)
    return () => form.removeEventListener('submit', hide)
  }, [])
  return <div className="field">
    {aside ? <span className="pw-head"><label htmlFor={id}>{label}</label>{aside}</span> : <label htmlFor={id}>{label}</label>}
    <span className="pw-wrap">
      <input {...props} ref={input} id={id} type={shown ? 'text' : 'password'} />
      <button type="button" className="pw-toggle" aria-label={toggleLabel} aria-pressed={shown} onClick={() => setShown((current) => !current)}>{shown ? '숨기기' : '보기'}</button>
    </span>
  </div>
}

