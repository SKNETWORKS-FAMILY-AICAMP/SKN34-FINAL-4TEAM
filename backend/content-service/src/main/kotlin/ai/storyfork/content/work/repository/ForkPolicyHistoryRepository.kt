package ai.storyfork.content.work.repository

import ai.storyfork.content.work.entity.ForkPolicyHistoryEntity
import org.springframework.data.jpa.repository.*

interface ForkPolicyHistoryRepository : JpaRepository<ForkPolicyHistoryEntity, String> {
    fun findAllByWorkIdOrderByRevisionNo(workId: String): List<ForkPolicyHistoryEntity>
    fun findFirstByWorkIdOrderByRevisionNoDesc(workId: String): ForkPolicyHistoryEntity?
    /** [workIds]의 모든 정책 이력이다. 작품별 최신(revisionNo가 가장 큰 것)은 호출부가 고른다(공개 목록 묶음 읽기, NV-09). */
    fun findAllByWorkIdIn(workIds: Collection<String>): List<ForkPolicyHistoryEntity>
    fun deleteAllByWorkId(workId: String)
}
