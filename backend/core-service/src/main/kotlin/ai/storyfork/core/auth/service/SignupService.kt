package ai.storyfork.core.auth.service

import ai.storyfork.core.credit.service.CreditService
import ai.storyfork.core.auth.entity.AuthMember
import ai.storyfork.core.auth.entity.AuthSignupChallenge
import ai.storyfork.core.auth.helper.AuthTokenHelper
import ai.storyfork.core.auth.repository.MemberRepository
import ai.storyfork.core.auth.repository.SignupChallengeRepository
import ai.storyfork.core.auth.service.dto.EmailRequest
import ai.storyfork.core.auth.service.dto.SignupRequest
import ai.storyfork.core.auth.service.dto.VerificationRequest
import java.net.URI
import java.time.Instant
import java.util.Locale
import java.util.UUID
import org.slf4j.LoggerFactory
import org.springframework.beans.factory.annotation.Value
import org.springframework.dao.DataIntegrityViolationException
import org.springframework.mail.MailException
import org.springframework.mail.SimpleMailMessage
import org.springframework.mail.javamail.JavaMailSender
import org.springframework.security.crypto.password.PasswordEncoder
import org.springframework.stereotype.Service
import org.springframework.transaction.annotation.Transactional
import org.springframework.transaction.support.TransactionTemplate

@Service
class SignupService(
    private val members: MemberRepository,
    private val challenges: SignupChallengeRepository,
    private val passwords: PasswordEncoder,
    private val secrets: AuthTokenHelper,
    private val transactions: TransactionTemplate,
    private val mail: JavaMailSender,
    private val credits: CreditService,
    @param:Value("\${app.auth.public-origin}") private val publicOrigin: String,
    @param:Value("\${app.auth.mail-from}") private val mailFrom: String,
) {
    private val logger = LoggerFactory.getLogger(SignupService::class.java)

    init {
        val origin = URI.create(publicOrigin)
        require(origin.host != null && origin.userInfo == null && origin.rawPath.isNullOrEmpty() &&
            origin.query == null && origin.fragment == null && (origin.port == -1 || origin.port in 1..65535) &&
            (origin.scheme == "https" || (origin.scheme == "http" && origin.host in setOf("localhost", "127.0.0.1", "[::1]"))))
        require(mailFrom.isNotBlank())
    }

    fun signup(request: SignupRequest) {
        val address = request.email.trim().lowercase(Locale.ROOT)
        if (request.password.toByteArray(Charsets.UTF_8).size > 72) throw AuthException(AuthException.Reason.INVALID)
        val token = secrets.newToken()
        val passwordHash = requireNotNull(passwords.encode(request.password))
        // 메일(SMTP)은 DB 트랜잭션·행 잠금 밖에서 먼저 보낸다(NV-05). 저장보다 먼저 보내므로 실패하면 아무것도 바뀌지 않는다.
        if (members.existsByEmail(address)) {
            // 가입된 주소도 새 주소와 같은 202로 답한다(응답으로 회원 여부를 알리지 않는다). 계정·토큰은 만들지 않고 안내 메일만 보낸다.
            send(address, "STORYFORK 이미 가입된 이메일입니다",
                "이 이메일 주소는 이미 STORYFORK에 가입되어 있어 새 계정을 만들지 않았습니다.\n" +
                    "로그인: $publicOrigin/login\n비밀번호 찾기: $publicOrigin/auth/forgot-password\n" +
                    "가입을 요청하신 적이 없다면 이 메일은 무시하셔도 됩니다.")
            return
        }
        send(address, token)
        // An absent email has no row to lock. Retry its first-insert collision in a fresh transaction.
        repeat(2) { attempt ->
            try {
                transactions.executeWithoutResult {
                    val challenge = challenges.lockByEmail(address)
                    val expires = Instant.now().plusSeconds(86400)
                    if (challenge == null) {
                        challenges.saveAndFlush(AuthSignupChallenge(address, passwordHash, request.nickname.trim(), secrets.hash(token), expires))
                    } else {
                        challenge.passwordHash = passwordHash
                        challenge.nickname = request.nickname.trim()
                        challenge.tokenHash = secrets.hash(token)
                        challenge.expiresAt = expires
                        challenges.flush()
                    }
                }
                return
            } catch (_: DataIntegrityViolationException) {
                if (attempt == 1) throw AuthException(AuthException.Reason.CONFLICT)
            }
        }
    }

    fun resend(request: EmailRequest) {
        val address = request.email.trim().lowercase(Locale.ROOT)
        // 가입은 매번 새 솔트로 비밀번호 해시를 바꾸고 재발송은 바꾸지 않는다: 보내기 전 해시가 이 후보(가입 요청)의 세대다.
        val generation = challenges.findById(address).orElse(null)?.passwordHash ?: return
        val token = secrets.newToken()
        // 메일은 행 잠금·트랜잭션 밖에서 먼저 보낸다(NV-05). 실패하면 저장하지 않아 이전 링크가 그대로 남는다.
        try { send(address, token) } catch (exception: AuthException) {
            if (exception.reason != AuthException.Reason.UNAVAILABLE) throw exception
            logger.warn("Verification email delivery failed")
            return
        }
        transactions.executeWithoutResult {
            val challenge = challenges.lockByEmail(address) ?: return@executeWithoutResult
            // 보내는 사이 같은 주소의 가입이 후보를 바꿨으면 덮어쓰지 않는다(그 가입의 링크가 유효하다).
            if (challenge.passwordHash != generation) return@executeWithoutResult
            challenge.tokenHash = secrets.hash(token)
            challenge.expiresAt = Instant.now().plusSeconds(86400)
        }
    }

    @Transactional
    fun verify(request: VerificationRequest) {
        if (request.password.isBlank() || request.password.toByteArray(Charsets.UTF_8).size > 72) throw AuthException(AuthException.Reason.INVALID)
        val challenge = challenges.findByTokenHashAndExpiresAtAfter(secrets.hash(request.token), Instant.now())
            ?: throw AuthException(AuthException.Reason.INVALID)
        if (!passwords.matches(request.password, challenge.passwordHash)) throw AuthException(AuthException.Reason.INVALID)
        challenges.delete(challenge)
        try {
            val member = members.saveAndFlush(AuthMember(UUID.randomUUID(), challenge.email, challenge.passwordHash, challenge.nickname))
            credits.grantSignupTrial(member.id)
        } catch (_: DataIntegrityViolationException) {
            throw AuthException(AuthException.Reason.CONFLICT)
        }
    }

    private fun send(address: String, token: String) =
        send(address, "STORYFORK email verification", "$publicOrigin/auth/verify-email#token=$token")

    private fun send(address: String, subject: String, text: String) {
        val message = SimpleMailMessage().apply {
            from = mailFrom
            setTo(address)
            this.subject = subject
            this.text = text
        }
        try {
            mail.send(message)
        } catch (_: MailException) {
            throw AuthException(AuthException.Reason.UNAVAILABLE)
        }
    }
}
