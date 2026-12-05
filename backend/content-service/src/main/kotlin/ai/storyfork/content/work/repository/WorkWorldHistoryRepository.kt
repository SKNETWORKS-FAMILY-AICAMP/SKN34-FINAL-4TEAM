package ai.storyfork.content.work.repository

import ai.storyfork.content.work.entity.WorkWorldHistoryEntity
import org.springframework.data.jpa.repository.*

interface WorkWorldHistoryRepository : JpaRepository<WorkWorldHistoryEntity, String> {
    fun findFirstByWorkIdOrderByRevisionNoDesc(workId: String): WorkWorldHistoryEntity?
    /** [workIds]의 모든 세계관 연결 이력이다. 작품별 최신은 호출부가 고른다(공개 목록 묶음 읽기, NV-09). */
    fun findAllByWorkIdIn(workIds: Collection<String>): List<WorkWorldHistoryEntity>
    fun deleteAllByWorkId(workId: String)
}
