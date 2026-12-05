package ai.storyfork.content.work

import ai.storyfork.content._common.exception.ContentFailure
import ai.storyfork.content.episode.entity.EpisodeEntity
import ai.storyfork.content.episode.repository.EpisodeRepository
import ai.storyfork.content.episode_version.entity.CheckpointEntity
import ai.storyfork.content.episode_version.entity.EpisodeVersionEntity
import ai.storyfork.content.episode_version.repository.CheckpointRepository
import ai.storyfork.content.episode_version.repository.EpisodeVersionRepository
import ai.storyfork.content.fork.entity.ForkEntity
import ai.storyfork.content.fork.repository.ForkRepository
import ai.storyfork.content.publication.entity.WorkPublicationHistoryEntity
import ai.storyfork.content.publication.repository.WorkPublicationHistoryRepository
import ai.storyfork.content.serial.repository.AiSerialRepository
import ai.storyfork.content.work.entity.*
import ai.storyfork.content.work.repository.*
import ai.storyfork.content.work.service.WorkAccessService
import jakarta.persistence.EntityManager
import java.time.Instant
import java.util.Optional
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.mockito.ArgumentMatchers.anyCollection
import org.mockito.ArgumentMatchers.anyIterable
import org.mockito.ArgumentMatchers.anyString
import org.mockito.Mockito.*
import org.mockito.invocation.InvocationOnMock

/**
 * 공개 목록용 묶음 읽기(getAll·forkableAll)가 작품마다 읽는 get·forkable과 같은 결과를 내는지 저장소 mock으로 본다(보안 점검 NV-09).
 * 한 자료에서 작품마다 읽는 finder와 묶음 finder를 모두 연결하므로, 두 경로의 결과가 같으면 판정이 한 곳에 있는 것과 같다.
 */
class WorkAccessBatchTest {
    private val works = mock(WorkRepository::class.java)
    private val worlds = mock(WorkWorldHistoryRepository::class.java)
    private val visibility = mock(WorkPublicationHistoryRepository::class.java)
    private val policies = mock(ForkPolicyHistoryRepository::class.java)
    private val chosen = mock(ForkPolicyEpisodeRepository::class.java)
    private val forks = mock(ForkRepository::class.java)
    private val checkpoints = mock(CheckpointRepository::class.java)
    private val episodes = mock(EpisodeRepository::class.java)
    private val versions = mock(EpisodeVersionRepository::class.java)
    private val access = WorkAccessService(works, worlds, visibility, policies, chosen, forks, checkpoints, episodes, versions,
        mock(AiSerialRepository::class.java), mock(EntityManager::class.java))

    private val workRows = mutableListOf<WorkEntity>()
    private val worldRows = mutableListOf<WorkWorldHistoryEntity>()
    private val shownRows = mutableListOf<WorkPublicationHistoryEntity>()
    private val policyRows = mutableListOf<ForkPolicyHistoryEntity>()
    private val chosenRows = mutableListOf<ForkPolicyEpisodeEntity>()
    private val forkRows = mutableListOf<ForkEntity>()
    private val checkpointRows = mutableListOf<CheckpointEntity>()
    private val episodeRows = mutableListOf<EpisodeEntity>()
    private val versionRows = mutableListOf<EpisodeVersionEntity>()

    private fun keys(call: InvocationOnMock) = (call.arguments[0] as Iterable<*>).map { it as String }.toSet()
    private fun <T : Any> one(call: InvocationOnMock, rows: List<T>, key: (T) -> String) = rows.find { key(it) == call.arguments[0] }

    /** 같은 자료로 작품마다 읽는 finder와 묶음 finder를 모두 연결한다. */
    private fun connect() {
        `when`(works.findById(anyString())).thenAnswer { Optional.ofNullable(one(it, workRows) { r -> r.id }) }
        `when`(works.findAllById(anyIterable<String>())).thenAnswer { call -> keys(call).let { ids -> workRows.filter { it.id in ids } } }
        `when`(worlds.findFirstByWorkIdOrderByRevisionNoDesc(anyString())).thenAnswer { call -> worldRows.filter { it.workId == call.arguments[0] }.maxByOrNull { it.revisionNo } }
        `when`(worlds.findAllByWorkIdIn(anyCollection<String>())).thenAnswer { call -> keys(call).let { ids -> worldRows.filter { it.workId in ids } } }
        `when`(visibility.findFirstByWorkIdOrderByRevisionNoDesc(anyString())).thenAnswer { call -> shownRows.filter { it.workId == call.arguments[0] }.maxByOrNull { it.revisionNo } }
        `when`(visibility.findAllByWorkIdIn(anyCollection<String>())).thenAnswer { call -> keys(call).let { ids -> shownRows.filter { it.workId in ids } } }
        `when`(policies.findFirstByWorkIdOrderByRevisionNoDesc(anyString())).thenAnswer { call -> policyRows.filter { it.workId == call.arguments[0] }.maxByOrNull { it.revisionNo } }
        `when`(policies.findAllByWorkIdIn(anyCollection<String>())).thenAnswer { call -> keys(call).let { ids -> policyRows.filter { it.workId in ids } } }
        `when`(policies.findById(anyString())).thenAnswer { Optional.ofNullable(one(it, policyRows) { r -> r.id }) }
        `when`(policies.findAllById(anyIterable<String>())).thenAnswer { call -> keys(call).let { ids -> policyRows.filter { it.id in ids } } }
        `when`(chosen.findAllByPolicyHistoryId(anyString())).thenAnswer { call -> chosenRows.filter { it.policyHistoryId == call.arguments[0] } }
        `when`(chosen.findAllByPolicyHistoryIdIn(anyCollection<String>())).thenAnswer { call -> keys(call).let { ids -> chosenRows.filter { it.policyHistoryId in ids } } }
        `when`(forks.findById(anyString())).thenAnswer { Optional.ofNullable(one(it, forkRows) { r -> r.workId }) }
        `when`(forks.findAllById(anyIterable<String>())).thenAnswer { call -> keys(call).let { ids -> forkRows.filter { it.workId in ids } } }
        `when`(checkpoints.findById(anyString())).thenAnswer { Optional.ofNullable(one(it, checkpointRows) { r -> r.id }) }
        `when`(checkpoints.findAllById(anyIterable<String>())).thenAnswer { call -> keys(call).let { ids -> checkpointRows.filter { it.id in ids } } }
        `when`(episodes.findById(anyString())).thenAnswer { Optional.ofNullable(one(it, episodeRows) { r -> r.id }) }
        `when`(episodes.findAllById(anyIterable<String>())).thenAnswer { call -> keys(call).let { ids -> episodeRows.filter { it.id in ids } } }
        `when`(versions.findById(anyString())).thenAnswer { Optional.ofNullable(one(it, versionRows) { r -> r.id }) }
        `when`(versions.findAllById(anyIterable<String>())).thenAnswer { call -> keys(call).let { ids -> versionRows.filter { it.id in ids } } }
    }

    private fun world(id: String, vararg revisions: Pair<Int, String>) = revisions.forEach { (no, name) -> worldRows += WorkWorldHistoryEntity("$id-world-$no", id, name, no) }
    private fun shown(id: String, vararg revisions: Pair<Int, String>) = revisions.forEach { (no, value) -> shownRows += WorkPublicationHistoryEntity("$id-shown-$no", id, no, value) }

    @Test fun `getAll gives each work exactly what get gives, in the asked order, and skips a work that is gone`() {
        workRows += WorkEntity(id = "plain", ownerId = "o1", title = "단독", description = "소개", revision = 4)
        workRows += WorkEntity(id = "fork", ownerId = "o2", title = "포크").also { it.worldStudioId = java.util.UUID.randomUUID() }
        workRows += WorkEntity(id = "closed", ownerId = "o3", title = "비공개", restricted = true)
        workRows += WorkEntity(id = "removed", ownerId = "o4", title = "삭제", deletedAt = Instant.parse("2026-11-11T00:00:00Z"))
        workRows += WorkEntity(id = "src", ownerId = "o1", title = "원작", deletedAt = Instant.parse("2026-11-10T00:00:00Z"))
        // 이력은 낡은 쪽이 먼저 있어도 revisionNo가 큰 쪽이 지금 값이다.
        listOf("plain", "fork", "closed", "removed").forEach { world(it, 2 to "world-new", 1 to "world-old") }
        shown("plain", 1 to "private", 2 to "public")
        shown("fork", 1 to "public")
        shown("closed", 1 to "public")
        shown("removed", 1 to "public")
        policyRows += ForkPolicyHistoryEntity(id = "plain-1", workId = "plain", allowCreation = false, revisionNo = 1)
        policyRows += ForkPolicyHistoryEntity(id = "plain-2", workId = "plain", allowCreation = true, allowPublication = true, revisionNo = 2)
        policyRows += ForkPolicyHistoryEntity(id = "src-5", workId = "src", revisionNo = 5)
        forkRows += ForkEntity(workId = "fork", sourceWorkId = "src", ownerId = "o2", sourceCheckpointId = "cp", confirmedPolicyHistoryId = "src-5",
            conditionsConfirmedAt = Instant.parse("2026-11-09T00:00:00Z"), sourceTitle = "원작", direction = "분기")
        checkpointRows += CheckpointEntity(id = "cp", workId = "src", episodeId = "ep2", basisEpisodeVersionId = "ver3")
        episodeRows += EpisodeEntity(id = "ep2", workId = "src", sequence = 2)
        versionRows += EpisodeVersionEntity(id = "ver3", episodeId = "ep2", contentVersionId = "cv", revisionNo = 3, title = "2화", content = "본문")
        connect()
        val ids = listOf("closed", "fork", "gone", "plain", "removed")

        val batch = access.getAll(ids)

        assertEquals(listOf("closed", "fork", "plain", "removed"), batch.map { it.id })
        assertEquals(batch, batch.map { access.get(it.id) })
        val byId = batch.associateBy { it.id }
        assertEquals(listOf(true, false, false, false), listOf("plain", "fork", "closed", "removed").map { byId.getValue(it).allowFork })
        assertEquals("public", byId.getValue("plain").visibility)
        assertEquals("world-new", byId.getValue("plain").worldId)
        assertTrue(byId.getValue("plain").publiclyVisible())
        assertFalse(byId.getValue("closed").publiclyVisible()) // 제한
        assertFalse(byId.getValue("removed").publiclyVisible()) // 삭제
        assertTrue(byId.getValue("fork").worldLinked)
        val source = byId.getValue("fork").source!!
        assertEquals(listOf("src", "원작", 2, 3, "분기", 5, true), listOf(source.workId, source.title, source.episode, source.version, source.direction, source.confirmedPolicyRevision, source.deleted))
    }

    @Test fun `getAll reads each table once for all works instead of once per work`() {
        workRows += listOf("a", "b", "c").map { WorkEntity(id = it, ownerId = "o", title = it) }
        listOf("a", "b", "c").forEach { world(it, 1 to "world"); shown(it, 1 to "public") }
        connect()

        access.getAll(listOf("a", "b", "c"))

        verify(policies, times(1)).findAllByWorkIdIn(listOf("a", "b", "c"))
        verify(worlds, times(1)).findAllByWorkIdIn(listOf("a", "b", "c"))
        verify(visibility, times(1)).findAllByWorkIdIn(listOf("a", "b", "c"))
        verify(forks, times(1)).findAllById(listOf("a", "b", "c"))
        verify(policies, never()).findFirstByWorkIdOrderByRevisionNoDesc(anyString())
        verify(worlds, never()).findFirstByWorkIdOrderByRevisionNoDesc(anyString())
        verify(visibility, never()).findFirstByWorkIdOrderByRevisionNoDesc(anyString())
        verify(forks, never()).findById(anyString())
    }

    @Test fun `getAll fails with 409 for a work without a world link just as get does`() {
        workRows += WorkEntity(id = "a", ownerId = "o", title = "a")
        shown("a", 1 to "public")
        connect()

        assertEquals(409, assertThrows(ContentFailure::class.java) { access.get("a") }.status)
        assertEquals(409, assertThrows(ContentFailure::class.java) { access.getAll(listOf("a")) }.status)
    }

    @Test fun `forkableAll gives each work exactly what forkable gives`() {
        listOf("all", "from", "selected", "stolen", "none", "off").forEach { workRows += WorkEntity(id = it, ownerId = "o", title = it) }
        policyRows += ForkPolicyHistoryEntity(id = "all-1", workId = "all", allowCreation = true, episodeScope = "all", revisionNo = 1)
        policyRows += ForkPolicyHistoryEntity(id = "from-1", workId = "from", allowCreation = true, episodeScope = "from", startEpisodeId = "from-e2", revisionNo = 1)
        policyRows += ForkPolicyHistoryEntity(id = "selected-1", workId = "selected", allowCreation = true, episodeScope = "selected", revisionNo = 1)
        policyRows += ForkPolicyHistoryEntity(id = "stolen-1", workId = "stolen", allowCreation = true, episodeScope = "selected", revisionNo = 1)
        policyRows += ForkPolicyHistoryEntity(id = "off-1", workId = "off", allowCreation = false, episodeScope = "all", revisionNo = 1)
        // 지금 정책은 revisionNo가 가장 큰 행이다: 옛 'all' 정책 뒤에 'from'으로 좁혔다.
        policyRows += ForkPolicyHistoryEntity(id = "old-all", workId = "from", allowCreation = true, episodeScope = "all", revisionNo = 0)
        episodeRows += EpisodeEntity(id = "from-e2", workId = "from", sequence = 2)
        episodeRows += EpisodeEntity(id = "sel-e1", workId = "selected", sequence = 1)
        episodeRows += EpisodeEntity(id = "sel-e3", workId = "selected", sequence = 3)
        chosenRows += ForkPolicyEpisodeEntity("selected-1", "sel-e1", "selected")
        chosenRows += ForkPolicyEpisodeEntity("selected-1", "sel-e3", "selected")
        // 다른 작품의 회차를 고른 정책은 그 회차를 쓰지 않는다.
        chosenRows += ForkPolicyEpisodeEntity("stolen-1", "sel-e1", "stolen")
        connect()
        val published = listOf("all", "from", "selected", "stolen", "none", "off").associateWith { listOf(1, 2, 3) }

        val batch = access.forkableAll(published)

        assertEquals(published.mapValues { (id, numbers) -> access.forkable(id, numbers) }, batch)
        assertEquals(mapOf("all" to listOf(1, 2, 3), "from" to listOf(2, 3), "selected" to listOf(1, 3), "stolen" to emptyList<Int>(), "none" to emptyList<Int>(), "off" to emptyList<Int>()), batch)
    }
}
