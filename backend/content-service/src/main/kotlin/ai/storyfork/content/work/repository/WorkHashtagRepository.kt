package ai.storyfork.content.work.repository

import ai.storyfork.content.work.entity.WorkHashtagEntity
import org.springframework.data.jpa.repository.*

interface WorkHashtagRepository : JpaRepository<WorkHashtagEntity, String> {
    fun findAllByWorkIdOrderByPosition(workId: String): List<WorkHashtagEntity>
    /** [workIds]의 해시태그를 표시 순서대로 읽는다(작품별 순서는 그대로, 공개 목록 묶음 읽기, NV-09). */
    fun findAllByWorkIdInOrderByPosition(workIds: Collection<String>): List<WorkHashtagEntity>
    fun deleteAllByWorkId(workId: String)
}
