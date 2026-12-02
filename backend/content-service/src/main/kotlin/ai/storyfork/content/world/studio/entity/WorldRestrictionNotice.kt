package ai.storyfork.content.world.studio.entity

import ai.storyfork.content.interest.entity.ContentEventOutboxEntity
import jakarta.persistence.Column
import jakarta.persistence.Entity
import jakarta.persistence.Id
import jakarta.persistence.Table
import java.time.Instant
import java.util.UUID

/** 제한 상태가 커밋될 때 적재하고 Content outbox로 이관할 때 제거한다. */
@Entity
@Table(name = "world_restriction_notice", schema = "worldstudio")
class WorldRestrictionNotice(
    @Id val id: UUID,
    @Column(nullable = false, columnDefinition = "text") val type: String,
    @Column(name = "recipient_id", nullable = false, length = 200) val recipientId: String,
    @Column(name = "target_id", nullable = false, length = 100) val targetId: String,
    @Column(name = "occurred_at", nullable = false) val occurredAt: Instant,
    @Column(name = "detail_title", columnDefinition = "text") val detailTitle: String?,
) {
    constructor(event: ContentEventOutboxEntity) : this(
        event.id, event.type, event.recipientId, event.targetId, event.occurredAt, event.detailTitle,
    )

    fun toContentEvent() = ContentEventOutboxEntity(
        id, type, recipientId, "world", targetId, occurredAt, detailTitle = detailTitle,
    )
}
