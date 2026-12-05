package ai.storyfork.core.notification

import ai.storyfork.core.notification.domain.NoticeEventType
import ai.storyfork.core.notification.messaging.NoticeOutboxRelay
import ai.storyfork.core.notification.service.NoticeEventPublisher
import ai.storyfork.core.notification.service.NoticeEventService
import ai.storyfork.core.notification.service.NoticeOutboxService
import ai.storyfork.core.notification.service.dto.NoticeEventMessage
import ai.storyfork.core.notification.service.dto.NoticeEventResult
import java.util.UUID
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Assumptions.assumeTrue
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable
import org.springframework.beans.factory.annotation.Autowired
import org.springframework.boot.test.context.SpringBootTest
import org.springframework.jdbc.core.JdbcTemplate
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder
import org.springframework.transaction.IllegalTransactionStateException
import org.springframework.transaction.PlatformTransactionManager
import org.springframework.transaction.support.TransactionTemplate

/** Outbox 기록·재전송·중복 반영을 브로커 없이 검증한다. 발행기는 가짜로 바꿔 끼우고, 주기 실행은 build.gradle이 끈다. */
@SpringBootTest
@EnabledIfEnvironmentVariable(named = "AUTH_INTEGRATION_TEST", matches = "true")
class NoticeOutboxIntegrationTest {
    @Autowired lateinit var outbox: NoticeOutboxService
    @Autowired lateinit var events: NoticeEventService
    @Autowired lateinit var jdbc: JdbcTemplate
    @Autowired lateinit var transactionManager: PlatformTransactionManager

    private fun member(): UUID {
        val id = UUID.randomUUID()
        jdbc.update("insert into auth_member(id,email,password_hash,nickname) values (?,?,?,?)", id, "${UUID.randomUUID()}@example.invalid", BCryptPasswordEncoder().encode("test-password"), "Reader")
        return id
    }
    private fun enqueue(recipient: UUID, work: String = "work-1"): UUID =
        TransactionTemplate(transactionManager).execute { outbox.enqueue(NoticeEventType.EPISODE_PUBLISHED, recipient, work) }
    private fun sent(id: UUID) = jdbc.queryForObject("select sent_at is not null from notification_outbox where id = ?", Boolean::class.java, id) == true
    private fun relay(publisher: NoticeEventPublisher) = NoticeOutboxRelay(outbox, publisher, true)

    /**
     * 발행기는 DB의 모든 대기 행을 처리하므로, 남의 대기 사건이 있는 DB(공유 개발 DB 등)에서는 이 테스트를 건너뛴다.
     * 다른 테스트가 만든 회원(이메일이 @example.invalid로 끝남, 탈퇴 익명화 회원 withdrawn.invalid는 제외)의 대기 사건(탈퇴 요청·소멸 예정 알림 등)은 먼저 보낸 것으로 표시해 건너뛰지 않게 한다.
     */
    private fun onlyOurRowsPending() {
        jdbc.update("update notification_outbox set sent_at = now() where sent_at is null and recipient_id in (select id from auth_member where email like '%@example.invalid')")
        assumeTrue(jdbc.queryForObject("select count(*) from notification_outbox where sent_at is null", Int::class.java) == 0, "다른 대기 사건이 있는 DB에서는 실행하지 않는다")
    }

    @Test
    fun `enqueue refuses to run without a surrounding business transaction`() {
        assertThrows(IllegalTransactionStateException::class.java) { outbox.enqueue(NoticeEventType.EPISODE_PUBLISHED, member(), "work-1") }
    }

    @Test
    fun `an event recorded in a rolled back transaction leaves no outbox row`() {
        val me = member(); var id: UUID? = null
        assertThrows(IllegalStateException::class.java) {
            TransactionTemplate(transactionManager).executeWithoutResult {
                id = outbox.enqueue(NoticeEventType.EPISODE_PUBLISHED, me, "work-1")
                throw IllegalStateException("business rule failed")
            }
        }
        assertEquals(0, jdbc.queryForObject("select count(*) from notification_outbox where id = ?", Int::class.java, id))
    }

    @Test
    fun `a sent event follows the contract and is stored by the consumer exactly once`() {
        onlyOurRowsPending()
        val me = member(); val id = enqueue(me, "work-42")
        val published = mutableListOf<NoticeEventMessage>()
        relay { published += it }.relayOnce()

        val message = published.single { it.eventId == id.toString() }
        assertEquals(1, message.schemaVersion); assertEquals("content.episode.published", message.type)
        assertEquals(me.toString(), message.recipientId); assertEquals("work", message.target?.type); assertEquals("work-42", message.target?.id)
        assertTrue(sent(id))
        assertEquals(NoticeEventResult.CREATED, events.handle(message))
        assertEquals(NoticeEventResult.DUPLICATE, events.handle(message))
        assertEquals(1, jdbc.queryForObject("select count(*) from notification where source_event_id = ?", Int::class.java, id))
    }

    @Test
    fun `an event that could not be published is resent with the same event id on the next poll`() {
        onlyOurRowsPending()
        val me = member(); val id = enqueue(me)
        repeat(3) { relay { throw IllegalStateException("broker down") }.relayOnce() }
        assertFalse(sent(id))

        val seen = mutableListOf<String?>()
        relay { seen += it.eventId }.relayOnce()
        assertTrue(id.toString() in seen)
        assertTrue(sent(id))
    }
}
