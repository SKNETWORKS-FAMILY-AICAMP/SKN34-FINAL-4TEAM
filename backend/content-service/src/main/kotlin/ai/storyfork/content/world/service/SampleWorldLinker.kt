package ai.storyfork.content.world.service

import ai.storyfork.content.work.repository.WorkRepository
import ai.storyfork.content.work.service.WorkAccessService
import ai.storyfork.content.world.studio.entity.StudioWorld
import ai.storyfork.content.world.studio.entity.SampleSeedCompletion
import ai.storyfork.content.world.studio.entity.WorldDraft
import ai.storyfork.content.world.studio.entity.WorldRelationshipState
import ai.storyfork.content.world.studio.entity.WorldSaveKey
import ai.storyfork.content.world.studio.entity.WorldSaveRequest
import jakarta.persistence.EntityManager
import jakarta.persistence.LockModeType
import java.util.UUID
import org.springframework.beans.factory.annotation.Qualifier
import org.springframework.stereotype.Service
import org.springframework.transaction.support.TransactionTemplate
import tools.jackson.databind.json.JsonMapper

/** 새 샘플 작품과 확인된 시더 결과를 같은 DB 트랜잭션에서 잠그고 연결한다. */
@Service
class SampleWorldLinker(
    private val access: WorkAccessService, private val works: WorkRepository, private val legacy: WorldService,
    @Qualifier("contentEntityManager") private val em: EntityManager,
    @Qualifier("contentTransactions") private val transaction: TransactionTemplate, private val mapper: JsonMapper,
) {
    internal fun link(sample: SampleWorld, inputHash: String, revision: UUID): Boolean = checkNotNull(transaction.execute {
        val work = access.own(sample.workId, sample.ownerId)
        val row = works.findById(sample.workId).orElseThrow()
        // ponytail: 다른 세계관의 연결 후 해제는 이력이 없어 구별하지 못한다. 선택 이력을 남기면 재연결을 막을 수 있다.
        if (row.worldStudioId != null || work.ownerId != sample.ownerId || !work.publiclyVisible() || work.revision != 0 ||
            work.worldId != sample.workId || legacy.read(sample.workId, sample.ownerId).revision != 0) return@execute false
        val world = em.find(StudioWorld::class.java, sample.worldId, LockModeType.PESSIMISTIC_WRITE) ?: return@execute false
        if (em.find(SampleSeedCompletion::class.java, sample.worldId) != null) return@execute false
        val draft = em.find(WorldDraft::class.java, sample.worldId) ?: return@execute false
        val state = em.find(WorldRelationshipState::class.java, sample.worldId) ?: return@execute false
        val receipt = em.find(WorldSaveRequest::class.java, WorldSaveKey(sample.worldId, sampleSaveRequest(sample).key))
        val position = samplePosition(sample, inputHash, world, draft, state, receipt, mapper)
        if (position?.savedRevision != revision) return@execute false
        row.worldStudioId = sample.worldId
        em.persist(SampleSeedCompletion(sample.worldId))
        works.saveAndFlush(row)
        true
    })

    /** 호출자가 Content 트랜잭션에서 작품을 잠근 뒤 수동 연결·해제 선택을 기록한다. */
    internal fun rememberManualChoice(id: UUID) {
        val state = em.find(WorldRelationshipState::class.java, id) ?: return
        if (!state.creationHash.startsWith("sample-seed-v1:")) return
        em.find(StudioWorld::class.java, id, LockModeType.PESSIMISTIC_WRITE) ?: return
        if (em.find(SampleSeedCompletion::class.java, id) == null) em.persist(SampleSeedCompletion(id))
    }
}
