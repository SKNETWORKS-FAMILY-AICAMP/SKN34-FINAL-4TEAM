package ai.storyfork.content.work.repository

import ai.storyfork.content.work.entity.ForkPolicyEpisodeEntity
import org.springframework.data.jpa.repository.JpaRepository

interface ForkPolicyEpisodeRepository : JpaRepository<ForkPolicyEpisodeEntity, ForkPolicyEpisodeEntity.Key> {
    fun findAllByPolicyHistoryId(policyHistoryId: String): List<ForkPolicyEpisodeEntity>
    /** [policyHistoryIds] 정책들이 고른 회차다(공개 목록 묶음 읽기, NV-09). */
    fun findAllByPolicyHistoryIdIn(policyHistoryIds: Collection<String>): List<ForkPolicyEpisodeEntity>
}
