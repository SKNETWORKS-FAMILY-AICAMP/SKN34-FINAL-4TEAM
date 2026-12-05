/** 이메일 확인이 이미 쓰는 이메일이라 409로 거절됨(UC-22 E7: 로그인을 안내). 가입 요청은 가입된 이메일도 202라 이 오류를 쓰지 않는다. */
export class DuplicateEmail extends Error {}

export interface SignupRepository {
  signup(input: { email: string; nickname: string; password: string }): Promise<void>
  verifyEmail(token: string, password: string): Promise<void>
  resendVerification(email: string): Promise<void>
}
