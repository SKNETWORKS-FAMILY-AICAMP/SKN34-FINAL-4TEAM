package ai.storyfork.content.world.studio.repository

import ai.storyfork.content.interest.entity.ContentEventOutboxEntity
import java.time.ZoneOffset
import javax.sql.DataSource
import org.springframework.beans.factory.annotation.Qualifier
import org.springframework.jdbc.core.JdbcTemplate
import org.springframework.scheduling.annotation.Scheduled
import org.springframework.stereotype.Repository
import org.springframework.transaction.annotation.Propagation
import org.springframework.transaction.annotation.Transactional

@Repository
class WorldRestrictionNoticeOutbox(@Qualifier("contentDataSource") source: DataSource) {
    private val jdbc = JdbcTemplate(source)

    @Transactional(transactionManager = "worldStudioTransactionManager", propagation = Propagation.MANDATORY)
    fun enqueue(event: ContentEventOutboxEntity) {
        jdbc.update("""
            INSERT INTO worldstudio.world_restriction_notice (id, type, recipient_id, target_id, occurred_at, detail_title)
            VALUES (?, ?, ?, ?, ?, ?)
        """.trimIndent(), event.id, event.type, event.recipientId, event.targetId, event.occurredAt.atOffset(ZoneOffset.UTC), event.detailTitle)
    }

    /** 이관과 대기 행 삭제는 PostgreSQL 문장 하나다. 실패하면 Spring 스케줄러가 다음 주기에 같은 ID로 다시 실행한다. */
    @Scheduled(fixedDelay = 5000)
    fun relayPending() {
        jdbc.update("""
            WITH picked AS (
                SELECT id FROM worldstudio.world_restriction_notice
                ORDER BY occurred_at, id LIMIT 100 FOR UPDATE SKIP LOCKED
            ), moved AS (
                DELETE FROM worldstudio.world_restriction_notice AS pending
                USING picked WHERE pending.id = picked.id
                RETURNING pending.id, pending.type, pending.recipient_id, pending.target_id, pending.occurred_at, pending.detail_title
            )
            INSERT INTO public.content_event_outbox (id, type, recipient_id, target_type, target_id, occurred_at, detail_title)
            SELECT id, type, recipient_id, 'world', target_id, occurred_at, detail_title FROM moved
            ON CONFLICT (id) DO NOTHING
        """.trimIndent())
    }
}
