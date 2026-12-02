package ai.storyfork.content.world.studio.repository

import ai.storyfork.content.interest.entity.ContentEventOutboxEntity
import ai.storyfork.content.interest.repository.ContentEventOutboxRepository
import ai.storyfork.content.world.studio.entity.WorldRestrictionNotice
import jakarta.persistence.EntityManager
import jakarta.persistence.LockModeType
import jakarta.persistence.PersistenceContext
import org.springframework.beans.factory.annotation.Qualifier
import org.springframework.scheduling.annotation.Scheduled
import org.springframework.stereotype.Repository
import org.springframework.transaction.annotation.Propagation
import org.springframework.transaction.annotation.Transactional

@Repository
class WorldRestrictionNoticeOutbox(
    @Qualifier("contentEntityManager") private val content: EntityManager,
    private val outbox: ContentEventOutboxRepository,
) {
    @field:PersistenceContext(unitName = "worldstudio")
    private lateinit var studio: EntityManager

    @Transactional(transactionManager = "worldStudioTransactionManager", propagation = Propagation.MANDATORY)
    fun enqueue(event: ContentEventOutboxEntity) {
        studio.persist(WorldRestrictionNotice(event))
    }

    /** 대기 행을 잠그고 Content outbox 적재와 제거를 같은 트랜잭션에서 처리한다. */
    @Scheduled(fixedDelay = 5000)
    @Transactional(transactionManager = "contentTransactionManager")
    fun relayPending() {
        val pending = content.createQuery(
            "select n from WorldRestrictionNotice n order by n.occurredAt, n.id", WorldRestrictionNotice::class.java,
        ).setLockMode(LockModeType.PESSIMISTIC_WRITE).setMaxResults(100).resultList
        if (pending.isEmpty()) return
        val transferred = outbox.findAllById(pending.map { it.id }).map { it.id }.toSet()
        val newEvents = pending.filter { it.id !in transferred }.map { it.toContentEvent() }
        if (newEvents.isNotEmpty()) outbox.saveAll(newEvents)
        pending.forEach(content::remove)
    }
}
