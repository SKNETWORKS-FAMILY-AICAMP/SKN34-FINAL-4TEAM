package ai.storyfork.core.auth

import ai.storyfork.core.auth.service.ProfileService
import ai.storyfork.core.auth.service.SessionService
import ai.storyfork.core.auth.service.SignupService
import ai.storyfork.core.auth.service.dto.EmailRequest
import ai.storyfork.core.auth.service.dto.LoginRequest
import ai.storyfork.core.auth.service.dto.NicknameRequest
import ai.storyfork.core.auth.service.dto.SignupRequest
import org.mockito.ArgumentMatchers.anyString
import org.mockito.ArgumentMatchers.eq
import org.mockito.Mockito.doAnswer
import org.springframework.security.crypto.password.PasswordEncoder
import org.springframework.test.context.bean.override.mockito.MockitoSpyBean
import ai.storyfork.core.auth.service.dto.ResetRequest
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException
import java.util.concurrent.atomic.AtomicBoolean
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable
import org.mockito.ArgumentCaptor
import org.mockito.Mockito.verify
import org.springframework.beans.factory.annotation.Autowired
import org.springframework.boot.test.context.SpringBootTest
import org.springframework.jdbc.core.JdbcTemplate
import org.springframework.mail.SimpleMailMessage
import org.springframework.mail.javamail.JavaMailSender
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder
import org.springframework.test.context.bean.override.mockito.MockitoBean
import org.springframework.transaction.PlatformTransactionManager
import org.springframework.transaction.support.TransactionSynchronizationManager
import org.springframework.transaction.support.TransactionTemplate

@SpringBootTest
@EnabledIfEnvironmentVariable(named = "AUTH_INTEGRATION_TEST", matches = "true")
class AuthConcurrencyIntegrationTest {
    @Autowired lateinit var sessions: SessionService
    @Autowired lateinit var profiles: ProfileService
    @Autowired lateinit var signup: SignupService
    @Autowired lateinit var jdbc: JdbcTemplate
    @Autowired lateinit var transactionManager: PlatformTransactionManager
    @MockitoBean lateinit var mail: JavaMailSender
    @MockitoSpyBean lateinit var passwords: PasswordEncoder

    private fun member(): String {
        val email = "${UUID.randomUUID()}@example.invalid"
        jdbc.update("insert into auth_member(id,email,password_hash,nickname) values (?,?,?,?)",
            UUID.randomUUID(), email, BCryptPasswordEncoder().encode("test-password"), "Reader")
        return email
    }

    @Test
    fun `wrong password verification does not lock out other member operations`() {
        val email = member()
        val id = jdbc.queryForObject("select id from auth_member where email = ?", UUID::class.java, email)!!
        val checking = CountDownLatch(1)
        val release = CountDownLatch(1)
        doAnswer { invocation ->
            checking.countDown()
            assertTrue(release.await(10, TimeUnit.SECONDS))
            BCryptPasswordEncoder().matches(invocation.getArgument(0), invocation.getArgument(1))
        }.`when`(passwords).matches(eq("wrong-password"), anyString())
        val pool = Executors.newFixedThreadPool(2)
        try {
            val login = pool.submit<Any?> { sessions.login(LoginRequest(email, "wrong-password"), "Invalid login") }
            assertTrue(checking.await(5, TimeUnit.SECONDS))
            val rename = pool.submit { profiles.nickname(id, NicknameRequest("Updated reader")) }
            rename.get(2, TimeUnit.SECONDS)
            assertEquals("Updated reader", jdbc.queryForObject("select nickname from auth_member where id = ?", String::class.java, id))
            release.countDown()
            assertNull(login.get(5, TimeUnit.SECONDS))
            assertEquals(0, jdbc.queryForObject("select count(*) from auth_session where member_id = ?", Int::class.java, id))
        } finally {
            release.countDown()
            pool.shutdown()
            assertTrue(pool.awaitTermination(10, TimeUnit.SECONDS))
        }
    }

    @Test
    fun `login cannot create a session with the old password while reset commits`() {
        val email = member()
        profiles.forgotPassword(EmailRequest(email))
        val message = ArgumentCaptor.forClass(SimpleMailMessage::class.java)
        verify(mail).send(message.capture())
        val token = requireNotNull(message.value.text).substringAfter("#token=").trim()
        val pool = Executors.newSingleThreadExecutor()
        try {
            val started = CountDownLatch(1)
            val login = TransactionTemplate(transactionManager).execute {
                profiles.resetPassword(ResetRequest(token, "new-password"))
                val pending = pool.submit<Any?> {
                    started.countDown()
                    sessions.login(LoginRequest(email, "test-password"), "Concurrent login")
                }
                assertTrue(started.await(5, TimeUnit.SECONDS))
                assertThrows(TimeoutException::class.java) { pending.get(200, TimeUnit.MILLISECONDS) }
                pending
            }!!
            assertNull(login.get(5, TimeUnit.SECONDS))
            assertEquals(0, jdbc.queryForObject("select count(*) from auth_session where member_id = (select id from auth_member where email = ?)", Int::class.java, email))
            assertNotNull(sessions.login(LoginRequest(email, "new-password"), "New password"))
        } finally { pool.shutdownNow() }
    }

    @Test
    fun `login rejects an email reassigned to another identity during password verification`() {
        val email = member()
        val replacement = UUID.randomUUID()
        val checking = CountDownLatch(1)
        val release = CountDownLatch(1)
        doAnswer { invocation ->
            checking.countDown()
            assertTrue(release.await(10, TimeUnit.SECONDS))
            BCryptPasswordEncoder().matches(invocation.getArgument(0), invocation.getArgument(1))
        }.`when`(passwords).matches(eq("test-password"), anyString())
        val pool = Executors.newFixedThreadPool(2)
        try {
            val login = pool.submit<Any?> { sessions.login(LoginRequest(email, "test-password"), "Concurrent login") }
            assertTrue(checking.await(5, TimeUnit.SECONDS))
            val reassigned = pool.submit {
                TransactionTemplate(transactionManager).executeWithoutResult {
                    val oldEmail = "${UUID.randomUUID()}@example.invalid"
                    jdbc.update("update auth_member set email = ? where email = ?", oldEmail, email)
                    // Identical hashes deliberately isolate identity revalidation from the hash check.
                    jdbc.update("insert into auth_member(id,email,password_hash,nickname) select ?,?,password_hash,nickname from auth_member where email = ?", replacement, email, oldEmail)
                }
            }
            reassigned.get(2, TimeUnit.SECONDS)
            release.countDown()
            assertNull(login.get(5, TimeUnit.SECONDS))
            assertEquals(0, jdbc.queryForObject("select count(*) from auth_session where member_id = ?", Int::class.java, replacement))
            assertEquals(replacement.toString(), sessions.login(LoginRequest(email, "test-password"), "Replacement")?.user?.id)
        } finally {
            release.countDown()
            pool.shutdown()
            assertTrue(pool.awaitTermination(10, TimeUnit.SECONDS))
        }
    }

    @Test
    fun `refresh waits for logout and cannot rotate a revoked session`() {
        val token = requireNotNull(sessions.login(LoginRequest(member(), "test-password"), "Device")).refreshToken
        val pool = Executors.newSingleThreadExecutor()
        try {
            val started = CountDownLatch(1)
            val refresh = TransactionTemplate(transactionManager).execute {
                assertTrue(sessions.logout(token))
                val pending = pool.submit<Any?> {
                    started.countDown()
                    sessions.refresh(token)
                }
                assertTrue(started.await(5, TimeUnit.SECONDS))
                assertThrows(TimeoutException::class.java) { pending.get(200, TimeUnit.MILLISECONDS) }
                pending
            }!!
            assertNull(refresh.get(5, TimeUnit.SECONDS))
        } finally { pool.shutdownNow() }
    }

    @Test
    fun `logout waits for rotation and revokes the replacement refresh token`() {
        val token = requireNotNull(sessions.login(LoginRequest(member(), "test-password"), "Device")).refreshToken
        val pool = Executors.newSingleThreadExecutor()
        try {
            val started = CountDownLatch(1)
            var replacement: String? = null
            val logout = TransactionTemplate(transactionManager).execute {
                replacement = requireNotNull(sessions.refresh(token)).refreshToken
                val pending = pool.submit<Boolean> {
                    started.countDown()
                    sessions.logout(token)
                }
                assertTrue(started.await(5, TimeUnit.SECONDS))
                assertThrows(TimeoutException::class.java) { pending.get(200, TimeUnit.MILLISECONDS) }
                pending
            }!!
            assertTrue(logout.get(5, TimeUnit.SECONDS))
            assertNull(sessions.refresh(replacement))
        } finally { pool.shutdownNow() }
    }

    // NV-05: 메일(SMTP)을 보내는 동안 DB 트랜잭션(커넥션)과 행 잠금을 쥐고 있으면 SMTP가 느릴 때 익명 요청이 Core 커넥션 풀을 채운다.
    // 메일 대역을 발송 중에 멈춰 두고(SMTP 지연 흉내) 보내는 스레드의 트랜잭션 여부와, 다른 연결에서 본 행 잠금을 확인한다.
    private fun whileSending(request: () -> Unit, probe: () -> Unit = {}) {
        val inTransaction = AtomicBoolean(true)
        val sending = CountDownLatch(1)
        val release = CountDownLatch(1)
        doAnswer {
            inTransaction.set(TransactionSynchronizationManager.isActualTransactionActive())
            sending.countDown()
            assertTrue(release.await(10, TimeUnit.SECONDS))
            null
        }.`when`(mail).send(org.mockito.ArgumentMatchers.any(SimpleMailMessage::class.java))
        val pool = Executors.newSingleThreadExecutor()
        try {
            val call = pool.submit { request() }
            assertTrue(sending.await(10, TimeUnit.SECONDS), "메일 발송까지 가야 한다")
            probe()
            release.countDown()
            call.get(10, TimeUnit.SECONDS)
            assertFalse(inTransaction.get(), "SMTP를 부르는 동안 트랜잭션이 열려 있다")
        } finally {
            release.countDown()
            pool.shutdownNow()
        }
    }

    // 다른 연결에서 행을 잠가 본다. 이미 다른 트랜잭션이 잠갔으면 0건이다.
    private fun rowIsFree(table: String, email: String) =
        jdbc.queryForObject("select count(*) from (select 1 from $table where email = ? for update skip locked) t", Int::class.java, email) == 1

    @Test
    fun `signup sends the verification mail without holding a transaction`() {
        val email = "${UUID.randomUUID()}@example.invalid"
        try {
            whileSending({ signup.signup(SignupRequest(email, "test-password", "Reader")) })
        } finally { jdbc.update("delete from auth_signup_challenge where email = ?", email) }
    }

    @Test
    fun `signup sends the notice mail for a registered email without holding a transaction`() {
        val email = member()
        whileSending({ signup.signup(SignupRequest(email, "test-password", "Reader")) })
    }

    @Test
    fun `resend sends the mail without holding a transaction or the candidate row lock`() {
        val email = "${UUID.randomUUID()}@example.invalid"
        signup.signup(SignupRequest(email, "test-password", "Reader"))
        try {
            whileSending({ signup.resend(EmailRequest(email)) }) { assertTrue(rowIsFree("auth_signup_challenge", email), "후보 행이 잠겨 있다") }
        } finally { jdbc.update("delete from auth_signup_challenge where email = ?", email) }
    }

    @Test
    fun `forgot password sends the mail without holding a transaction or the member row lock`() {
        val email = member()
        whileSending({ profiles.forgotPassword(EmailRequest(email)) }) { assertTrue(rowIsFree("auth_member", email), "회원 행이 잠겨 있다") }
    }
}
