package ai.storyfork.content.publication.repository

import ai.storyfork.content.publication.entity.WorkPublicationHistoryEntity
import org.springframework.data.jpa.repository.*

interface WorkPublicationHistoryRepository : JpaRepository<WorkPublicationHistoryEntity, String> {
    fun findFirstByWorkIdOrderByRevisionNoDesc(workId: String): WorkPublicationHistoryEntity?
    /** [workIds]의 모든 공개 범위 이력이다. 작품별 최신은 호출부가 고른다(공개 목록 묶음 읽기, NV-09). */
    fun findAllByWorkIdIn(workIds: Collection<String>): List<WorkPublicationHistoryEntity>
    fun deleteAllByWorkId(workId: String)
}
