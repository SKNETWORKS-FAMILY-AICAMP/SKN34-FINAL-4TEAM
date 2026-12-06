package ai.storyfork.core.auth.service

import ai.storyfork.core.auth.entity.AuthMember
import ai.storyfork.core.auth.entity.AuthProfileChallenge
import ai.storyfork.core.auth.entity.ProfileChallengeId
import ai.storyfork.core.auth.helper.AuthTokenHelper
import ai.storyfork.core.auth.repository.MemberRepository
import ai.storyfork.core.auth.repository.ProfileChallengeRepository
import ai.storyfork.core.auth.repository.SessionRepository
import ai.storyfork.core.auth.service.dto.EmailRequest
import ai.storyfork.core.auth.service.dto.NicknameRequest
import ai.storyfork.core.auth.service.dto.ResetRequest
import ai.storyfork.core.notification.repository.PushDeviceRepository
import java.time.Instant
import java.util.Optional
import java.util.UUID
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertThrows
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test
import org.mockito.Mockito.RETURNS_DEFAULTS
import org.mockito.Mockito.inOrder
import org.mockito.Mockito.mock
import org.mockito.Mockito.mockingDetails
import org.mockito.Mockito.verify
import org.mockito.Mockito.verifyNoInteractions
import org.mockito.Mockito.verifyNoMoreInteractions
import org.mockito.Mockito.`when`
import org.springframework.mail.javamail.JavaMailSender
import org.springframework.security.crypto.password.PasswordEncoder
import org.springframework.transaction.PlatformTransactionManager
import org.springframework.transaction.TransactionStatus
import org.springframework.transaction.support.SimpleTransactionStatus
import org.springframework.transaction.support.TransactionTemplate

class ProfileServiceTest {
    private val members = mock(MemberRepository::class.java)
    // save는 받은 엔티티를 그대로 돌려준다(널이면 코틀린 널 검사에서 NPE가 난다).
    private val challenges = mock(ProfileChallengeRepository::class.java) { call ->
        if (call.method.name == "save") call.arguments[0] else RETURNS_DEFAULTS.answer(call)
    }
    private val sessions = mock(SessionRepository::class.java)
    private val pushDevices = mock(PushDeviceRepository::class.java)
    private val passwords = mock(PasswordEncoder::class.java)
    private val secrets = AuthTokenHelper()
    private val mail = mock(JavaMailSender::class.java)
    // getTransaction만 status를 돌려준다(전부 돌려주면 commit/rollback이 WrongTypeOfReturnValue를 던진다).
    private val transactionManager = mock(PlatformTransactionManager::class.java) { call ->
        if (call.method.returnType == TransactionStatus::class.java) SimpleTransactionStatus() else null
    }
    private val profiles = ProfileService(members, challenges, sessions, pushDevices, passwords, secrets,
        TransactionTemplate(transactionManager), mail, "https://example.invalid", "dev@example.invalid")
    private val member = AuthMember(UUID.randomUUID(), "reader@example.invalid", "old-hash", "Reader")
    private val reset = AuthProfileChallenge(ProfileChallengeId(member.id, "reset"), member.email,
        secrets.hash("reset-token"), Instant.now().plusSeconds(3600))
    private val request = ResetRequest("reset-token", "new-password")

    private fun givenReset(challenge: AuthProfileChallenge? = reset) {
        `when`(challenges.findMemberId("reset", reset.tokenHash)).thenReturn(member.id)
        `when`(members.lockById(member.id)).thenReturn(member)
        `when`(challenges.findById(reset.id)).thenReturn(Optional.ofNullable(challenge))
    }

    @Test
    fun `password reset revokes the pending email change only for the recovered member`() {
        givenReset()
        val email = AuthProfileChallenge(ProfileChallengeId(member.id, "email"), "changed@example.invalid",
            secrets.hash("email-token"), Instant.now().plusSeconds(3600))
        `when`(challenges.findById(email.id)).thenReturn(Optional.of(email))
        `when`(passwords.encode(request.newPassword)).thenReturn("new-hash")

        profiles.resetPassword(request)

        assertEquals("new-hash", member.passwordHash)
        assertEquals("reader@example.invalid", member.email)
        val order = inOrder(members, challenges)
        order.verify(challenges).findMemberId("reset", reset.tokenHash)
        order.verify(members).lockById(member.id)
        order.verify(challenges).findById(reset.id)
        order.verify(challenges).delete(reset)
        order.verify(challenges).findById(email.id)
        order.verify(challenges).delete(email)
        verify(sessions).revokeAll(member.id)
        verify(pushDevices).deleteAllForMember(member.id)
        verifyNoMoreInteractions(members, challenges, sessions, pushDevices)
    }

    @Test
    fun `password reset succeeds without a pending email change`() {
        givenReset()
        `when`(challenges.findById(ProfileChallengeId(member.id, "email"))).thenReturn(Optional.empty())
        `when`(passwords.encode(request.newPassword)).thenReturn("new-hash")

        profiles.resetPassword(request)

        assertEquals("new-hash", member.passwordHash)
        verify(challenges).findMemberId("reset", reset.tokenHash)
        verify(challenges).findById(reset.id)
        verify(challenges).delete(reset)
        verify(challenges).findById(ProfileChallengeId(member.id, "email"))
        verify(sessions).revokeAll(member.id)
        verifyNoMoreInteractions(challenges, sessions)
    }

    @Test
    fun `unknown reset token preserves passwords sessions and email challenges`() {
        val error = assertThrows(AuthException::class.java) { profiles.resetPassword(request) }

        assertEquals(AuthException.Reason.INVALID, error.reason)
        assertEquals("old-hash", member.passwordHash)
        verify(challenges).findMemberId("reset", reset.tokenHash)
        verifyNoMoreInteractions(challenges)
        verifyNoInteractions(members, passwords, sessions, pushDevices)
    }

    private fun assertRejectedResetPreservesAccount() {
        val error = assertThrows(AuthException::class.java) { profiles.resetPassword(request) }

        assertEquals(AuthException.Reason.INVALID, error.reason)
        assertEquals("old-hash", member.passwordHash)
        assertEquals("reader@example.invalid", member.email)
        verify(challenges).findMemberId("reset", reset.tokenHash)
        verify(members).lockById(member.id)
        verify(challenges).findById(reset.id)
        verifyNoMoreInteractions(members, challenges)
        verifyNoInteractions(passwords, sessions, pushDevices)
    }

    @Test
    fun `expired reset preserves passwords sessions and email challenges`() {
        reset.expiresAt = Instant.now().minusSeconds(1)
        givenReset()

        assertRejectedResetPreservesAccount()
    }

    @Test
    fun `reset for an old address preserves passwords sessions and email challenges`() {
        reset.targetEmail = "previous@example.invalid"
        givenReset()

        assertRejectedResetPreservesAccount()
    }

    @Test
    fun `replaced reset preserves passwords sessions and email challenges`() {
        givenReset(AuthProfileChallenge(reset.id, member.email, secrets.hash("replacement-token"), reset.expiresAt))

        assertRejectedResetPreservesAccount()
    }

    @Test
    fun `removed reset preserves passwords sessions and email challenges`() {
        givenReset(null)

        assertRejectedResetPreservesAccount()
    }

    @Test
    fun `a restricted member cannot change the nickname or ask for an email change`() {
        val restricted = AuthMember(UUID.randomUUID(), "gone@example.invalid", "x", "Reader", restricted = true)
        `when`(members.lockById(restricted.id)).thenReturn(restricted)
        val nickname = assertThrows(AuthException::class.java) { profiles.nickname(restricted.id, NicknameRequest("New")) }
        assertEquals(AuthException.Reason.UNAUTHENTICATED, nickname.reason)
        assertEquals("Reader", restricted.nickname)
        val email = assertThrows(AuthException::class.java) { profiles.requestEmailChange(restricted.id, EmailRequest("new@example.invalid")) }
        assertEquals(AuthException.Reason.UNAUTHENTICATED, email.reason)
    }

    @Test
    fun `an ordinary member can still change the nickname`() {
        `when`(members.lockById(member.id)).thenReturn(member)
        assertEquals("New", profiles.nickname(member.id, NicknameRequest(" New ")).nickname)
    }

    @Test
    fun `the emailed password reset link still works for a restricted member as before`() {
        member.restricted = true
        givenReset()
        `when`(passwords.encode(request.newPassword)).thenReturn("new-hash")
        profiles.resetPassword(request)
        assertEquals("new-hash", member.passwordHash)
    }

    // NV-05: 비밀번호 찾기 메일(SMTP)은 회원 행을 잠그기 전에 먼저 보낸다. 호출 순서만 본다(실제 DB 점유는 AuthConcurrencyIntegrationTest가 본다).
    @Test
    fun `forgot password sends the mail before it locks the member`() {
        `when`(members.existsByEmail(member.email)).thenReturn(true)
        `when`(members.lockByEmail(member.email)).thenReturn(member)

        profiles.forgotPassword(EmailRequest(member.email))

        val calls = (mockingDetails(mail).invocations + mockingDetails(members).invocations + mockingDetails(transactionManager).invocations)
            .sortedBy { it.sequenceNumber }.map { it.method.name }
        assertTrue(calls.contains("send") && calls.indexOf("send") < calls.indexOf("lockByEmail"), "send must come before lockByEmail: $calls")
        assertTrue(calls.indexOf("send") < calls.indexOf("getTransaction"), "send must come before getTransaction: $calls")
    }
}
