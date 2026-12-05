package ai.storyfork.content.episode.repository

import ai.storyfork.content.episode.entity.EpisodeCurrentEntity
import org.springframework.data.jpa.repository.*
import org.springframework.data.repository.query.Param

interface EpisodeCurrentRepository : JpaRepository<EpisodeCurrentEntity, String> {
    // Same active-row predicate as EpisodeService.assemble, without loading manuscript history.
    @Query("""
        SELECT COALESCE(MAX(e.sequence), 0)
        FROM EpisodeCurrentEntity e
        WHERE e.workId = :workId AND (
            e.draftRevisionFloor >= 0
            OR EXISTS (SELECT d.episodeId FROM EpisodeDraftEntity d WHERE d.episodeId = e.id)
            OR EXISTS (SELECT p.id FROM EpisodeVersionEntity p WHERE p.id = e.publishedVersionId)
            OR EXISTS (SELECT v.id FROM EpisodeVersionEntity v WHERE v.episodeId = e.id AND v.isSaved = true)
        )
    """)
    fun lastNumber(@Param("workId") workId: String): Int

    /**
     * [workId]의 [after]화 뒤 회차의 `[현재 초안 제목, 발행 버전 제목]` 행이다(회차 번호순, 어느 쪽이든 없으면 null). 지운 회차는 뷰가 뺀다.
     * 본문은 읽지 않고 쿼리 한 번이다. 운영 정보 누설 비교 기준(DEC-55)이 쓴다.
     */
    @Query("""select d.title, v.title from EpisodeCurrentEntity c
        left join EpisodeDraftEntity d on d.episodeId = c.id
        left join EpisodeVersionEntity v on v.id = c.publishedVersionId
        where c.workId = :workId and c.sequence > :after order by c.sequence""")
    fun titlesAfter(@Param("workId") workId: String, @Param("after") after: Int): List<Array<Any?>>

    /**
     * 운영 회차 목록(번호순)의 행 `[번호, 발행 버전 제목, 초안 제목, 발행 상태, 제한 여부, 상속 여부]`다. 본문은 읽지 않고 쿼리 한 번이다. 지운 회차는 뷰가 뺀다.
     * 집필 흔적이 없는 빈 자리 행(초안·발행본·저장 버전이 없고 초안 삭제 표시도 없음)은 뺀다([lastNumber]와 같은 조건).
     */
    @Query("""select c.sequence, v.title, d.title, c.publicationStatus, c.restricted, c.inherited
        from EpisodeCurrentEntity c
        left join EpisodeDraftEntity d on d.episodeId = c.id
        left join EpisodeVersionEntity v on v.id = c.publishedVersionId
        where c.workId = :workId and (c.draftRevisionFloor >= 0 or d.episodeId is not null or v.id is not null
            or exists (select s.id from EpisodeVersionEntity s where s.episodeId = c.id and s.isSaved = true))
        order by c.sequence""")
    fun operationsRows(@Param("workId") workId: String): List<Array<Any?>>

    /**
     * [workId]의 지금 발행본 본문이다(상속 회차는 Fork가 물려받은 원작 발행본, 초안·공개 중단 회차는 없다).
     * 독자가 이미 읽을 수 있는 글이라 운영 정보 누설 비교 기준(DEC-55)이 제목 대조에서 뺄 때 쓴다.
     */
    @Query("""select v.content from EpisodeCurrentEntity c join EpisodeVersionEntity v on v.id = c.publishedVersionId
        where c.workId = :workId""")
    fun publishedBodies(@Param("workId") workId: String): List<String>

    /** 전처리 후보를 고를 때 이미 처리한 발행본의 본문까지 읽지 않는다. */
    @Query("""select new ai.storyfork.content.episode.repository.PublishedEpisodeRef(c.sequence, c.id, v.id, v.contentVersionId)
        from EpisodeCurrentEntity c join EpisodeVersionEntity v on v.id = c.publishedVersionId
        where c.workId = :workId and c.inherited = false order by c.sequence""")
    fun publishedVersions(@Param("workId") workId: String): List<PublishedEpisodeRef>

    /**
     * 지금 발행된(발행 버전이 있는) 회차 중 삭제되지 않은 작품이 직접 발행한 회차의 수다. Fork가 물려받은 원작 회차(`inherited`)는 같은 회차가 Fork 수만큼 되풀이해 세어지므로 뺀다.
     * 지운 회차는 뷰가 뺀다. 발행 기준은 [PublicationService.publishedEpisodes][ai.storyfork.content.publication.service.PublicationService.publishedEpisodes]와 같다(운영 퍼널, DEC-57).
     */
    @Query("select count(c) from EpisodeCurrentEntity c join WorkEntity w on w.id = c.workId where c.publishedVersionId is not null and c.inherited = false and w.deletedAt is null")
    fun countDirectlyPublished(): Long

    fun findAllByWorkIdOrderBySequence(workId: String): List<EpisodeCurrentEntity>
    /** [workIds]의 회차 행을 번호순으로 읽는다(작품별 순서는 그대로, 공개 목록 묶음 읽기, NV-09). */
    fun findAllByWorkIdInOrderBySequence(workIds: Collection<String>): List<EpisodeCurrentEntity>
    fun findByWorkIdAndSequence(workId: String, sequence: Int): EpisodeCurrentEntity?
}

data class PublishedEpisodeRef(val number: Int, val episodeId: String, val rowId: String, val versionId: String)
