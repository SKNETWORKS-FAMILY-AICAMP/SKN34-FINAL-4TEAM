package ai.storyfork.core.auth.service

import ai.storyfork.core.auth.config.AuthSecurityConfig
import ai.storyfork.core.auth.entity.AuthSignupChallenge
import ai.storyfork.core.auth.helper.AuthTokenHelper
import ai.storyfork.core.auth.repository.MemberRepository
import ai.storyfork.core.auth.repository.SignupChallengeRepository
import ai.storyfork.core.auth.service.dto.EmailRequest
import ai.storyfork.core.auth.service.dto.SignupRequest
import ai.storyfork.core.credit.service.CreditService
import java.time.Instant
import java.util.Optional
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertFalse
import org.junit.jupiter.api.Assertions.assertNotEquals
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Assertions.assertThrows
import org.junit.jupiter.api.Test
import org.mockito.Mockito.RETURNS_DEFAULTS
import org.mockito.Mockito.`when`
import org.mockito.Mockito.mock
import org.mockito.Mockito.mockingDetails
import org.mockito.Mockito.verify
import org.mockito.Mockito.verifyNoInteractions
import org.mockito.Mockito.verifyNoMoreInteractions
import org.springframework.mail.MailSendException
import org.springframework.mail.SimpleMailMessage
import org.springframework.mail.javamail.JavaMailSender
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder
import org.springframework.transaction.PlatformTransactionManager
import org.springframework.transaction.TransactionStatus
import org.springframework.transaction.support.SimpleTransactionStatus
import org.springframework.transaction.support.TransactionTemplate

class SignupServiceTest {
    @Test
    fun `invalid public origin fails closed`() {
        for (origin in listOf("", "https://example.com/path", "https://example.com?token=x", "http://remote.example")) {
            assertThrows(IllegalArgumentException::class.java) {
                SignupService(mock(MemberRepository::class.java), mock(SignupChallengeRepository::class.java),
                    AuthSecurityConfig().passwordEncoder(), AuthTokenHelper(), mock(TransactionTemplate::class.java),
                    mock(JavaMailSender::class.java), mock(CreditService::class.java), origin, "dev@example.invalid")
            }
        }
    }

    @Test
    fun `password is hashed and token has sufficient entropy`() {
        val passwords = AuthSecurityConfig().passwordEncoder()
        val encoded = requireNotNull(passwords.encode("correct horse battery staple"))
        assertFalse(encoded.contains("correct horse battery staple"))
        assertTrue(BCryptPasswordEncoder().matches("correct horse battery staple", encoded))
        assertFalse(BCryptPasswordEncoder().matches("wrong password", encoded))
        assertTrue(passwords.matches("correct horse battery staple", encoded))
        assertFalse(passwords.matches("wrong password", encoded))
        assertTrue(AuthTokenHelper().newToken().length >= 32)
    }

    // getTransaction만 status를 돌려준다(전부 돌려주면 commit/rollback이 WrongTypeOfReturnValue를 던진다).
    private val transactionManager = mock(PlatformTransactionManager::class.java) { call ->
        if (call.method.returnType == TransactionStatus::class.java) SimpleTransactionStatus() else null
    }

    private fun serviceWith(members: MemberRepository, challenges: SignupChallengeRepository, mail: JavaMailSender) =
        SignupService(members, challenges, AuthSecurityConfig().passwordEncoder(), AuthTokenHelper(),
            TransactionTemplate(transactionManager), mail, mock(CreditService::class.java), "https://storyfork.example", "dev@example.invalid")

    @Test
    fun `already registered email is accepted like a new one and only gets a notice mail without a token`() {
        val members = mock(MemberRepository::class.java)
        val challenges = mock(SignupChallengeRepository::class.java)
        val mail = mock(JavaMailSender::class.java)
        `when`(members.existsByEmail("member@example.com")).thenReturn(true)

        serviceWith(members, challenges, mail).signup(SignupRequest(" Member@Example.com ", "password-123", "닉네임"))

        verify(members).existsByEmail("member@example.com")
        verifyNoMoreInteractions(members) // 새 회원을 만들지 않는다
        verifyNoInteractions(challenges) // 인증 토큰도 남기지 않는다
        val sent = mockingDetails(mail).invocations.single().arguments.single() as SimpleMailMessage
        assertEquals(listOf("member@example.com"), sent.to?.toList())
        assertFalse(sent.text.orEmpty().contains("token="))
        assertTrue(sent.text.orEmpty().contains("https://storyfork.example/auth/forgot-password"))
    }

    @Test
    fun `notice mail failure for a registered email is the same 503 as for a new address`() {
        val members = mock(MemberRepository::class.java)
        `when`(members.existsByEmail("member@example.com")).thenReturn(true)
        val brokenMail = mock(JavaMailSender::class.java) { throw MailSendException("smtp down") }

        val failure = assertThrows(AuthException::class.java) {
            serviceWith(members, mock(SignupChallengeRepository::class.java), brokenMail)
                .signup(SignupRequest("member@example.com", "password-123", "닉네임"))
        }

        assertEquals(AuthException.Reason.UNAVAILABLE, failure.reason)
    }

    // NV-05: 메일(SMTP)은 트랜잭션·행 잠금 밖에서 먼저 보낸다. 호출 순서만 본다(실제 DB 점유는 AuthConcurrencyIntegrationTest가 본다).
    private fun callOrder(vararg mocks: Any) =
        mocks.flatMap { mockingDetails(it).invocations }.sortedBy { it.sequenceNumber }.map { it.method.name }

    private fun assertSendsBefore(calls: List<String>, later: String) =
        assertTrue(calls.contains("send") && calls.indexOf("send") < calls.indexOf(later), "send must come before $later: $calls")

    @Test
    fun `signup sends the mail before it locks the candidate or opens a transaction`() {
        // save 계열은 받은 엔티티를 그대로 돌려준다(널이면 코틀린 널 검사에서 NPE가 난다).
        val challenges = mock(SignupChallengeRepository::class.java) { call ->
            if (call.method.name.startsWith("save")) call.arguments[0] else RETURNS_DEFAULTS.answer(call)
        }
        val mail = mock(JavaMailSender::class.java)

        serviceWith(mock(MemberRepository::class.java), challenges, mail).signup(SignupRequest("new@example.com", "password-123", "닉네임"))

        val calls = callOrder(mail, transactionManager, challenges)
        assertSendsBefore(calls, "lockByEmail")
        assertSendsBefore(calls, "getTransaction")
    }

    @Test
    fun `resend sends the mail before it locks the candidate or opens a transaction`() {
        val candidate = AuthSignupChallenge("pending@example.com", "hash", "닉네임", "0".repeat(64), Instant.now().plusSeconds(60))
        val challenges = mock(SignupChallengeRepository::class.java)
        `when`(challenges.findById("pending@example.com")).thenReturn(Optional.of(candidate))
        `when`(challenges.lockByEmail("pending@example.com")).thenReturn(candidate)
        val mail = mock(JavaMailSender::class.java)

        serviceWith(mock(MemberRepository::class.java), challenges, mail).resend(EmailRequest("pending@example.com"))

        val calls = callOrder(mail, transactionManager, challenges)
        assertSendsBefore(calls, "lockByEmail")
        assertSendsBefore(calls, "getTransaction")
        assertNotEquals("0".repeat(64), candidate.tokenHash) // 새 토큰으로 바뀐다
    }

    @Test
    fun `resend leaves a candidate that a signup replaced while the mail was on its way`() {
        // 재발송 메일을 보내는 사이 같은 주소의 가입이 후보를 새 비밀번호·토큰으로 바꿨다: 재발송은 그 후보의 토큰을 덮어쓰지 않는다(새 가입의 링크가 유효하다).
        val address = "pending@example.com"
        val challenges = mock(SignupChallengeRepository::class.java)
        val candidate = AuthSignupChallenge(address, "hash-x", "닉네임", "0".repeat(64), Instant.now().plusSeconds(60))
        `when`(challenges.findById(address)).thenReturn(Optional.of(AuthSignupChallenge(address, "hash-x", "닉네임", "0".repeat(64), candidate.expiresAt)))
        `when`(challenges.lockByEmail(address)).thenReturn(candidate)
        val mail = mock(JavaMailSender::class.java) { call ->
            if (call.method.name == "send") { candidate.passwordHash = "hash-y"; candidate.tokenHash = "b".repeat(64) }
            null
        }

        serviceWith(mock(MemberRepository::class.java), challenges, mail).resend(EmailRequest(address))

        assertEquals("b".repeat(64), candidate.tokenHash)
        assertEquals("hash-y", candidate.passwordHash)
    }
}
