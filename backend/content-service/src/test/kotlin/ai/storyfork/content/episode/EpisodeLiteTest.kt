package ai.storyfork.content.episode

import ai.storyfork.content.episode.domain.listed
import ai.storyfork.content.episode.service.dto.DraftResponse
import ai.storyfork.content.episode.service.dto.EpisodeCheckpointResponse
import ai.storyfork.content.episode.service.dto.EpisodeResponse
import ai.storyfork.content.episode_version.service.dto.VersionResponse
import ai.storyfork.content.publication.service.dto.PublishedEpisodeResponse
import ai.storyfork.content.work.domain.opened
import ai.storyfork.content.work.service.dto.WorkResponse
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertFalse
import org.junit.jupiter.api.Assertions.assertNull
import org.junit.jupiter.api.Assertions.assertSame
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test
import tools.jackson.databind.json.JsonMapper
import tools.jackson.module.kotlin.KotlinModule

class EpisodeLiteTest {
    private val mapper = JsonMapper.builder().addModule(KotlinModule.Builder().build()).build()
    private val checkpoints = listOf(EpisodeCheckpointResponse("v1", "2026-01-01T00:00:00Z", true))
    private val versions = listOf(
        VersionResponse("v1", "저장 제목", "버전 본문", 1, 3, "2026-01-01T00:00:00Z", "버전 말"),
        VersionResponse("v0", "옛 제목", "옛 본문", 0, 3, "2025-12-01T00:00:00Z", "옛 말"),
    )
    private fun episode() = EpisodeResponse(
        3, DraftResponse("초안 제목", "초안 본문", 4, "집필 말"), versions, "v1", true, "2026-01-02T00:00:00Z",
        "synced", true, "published", checkpoints,
    )
    private fun work() = WorkResponse(
        "w", "작품", "소개", "private", true, false, null,
        listOf(PublishedEpisodeResponse(3, 2, "vid", "3화", "발행 본문", true, "발행 말", true)),
        DraftResponse("다음", "다음 본문", 7, "다음 말"), revision = 7,
    )

    @Test fun `summary list blanks bodies and marks lite while keeping the other fields`() {
        val source = episode()
        val lite = source.listed(true)
        assertEquals("", lite.draft.body)
        assertEquals(listOf("", ""), lite.versions.map { it.body })
        assertEquals(true, lite.lite)
        assertEquals("초안 제목", lite.draft.title)
        assertEquals(4, lite.draft.revision)
        assertEquals("집필 말", lite.draft.authorNote)
        assertEquals(listOf("저장 제목", "옛 제목"), lite.versions.map { it.title })
        assertEquals(listOf("v1", "v0"), lite.versions.map { it.id })
        assertEquals(listOf(1, 0), lite.versions.map { it.revision })
        assertEquals(listOf("버전 말", "옛 말"), lite.versions.map { it.authorNote })
        assertEquals(3, lite.number)
        assertEquals("v1", lite.publishedVersionId)
        assertTrue(lite.inherited)
        assertEquals("2026-01-02T00:00:00Z", lite.updatedAt)
        assertEquals("synced", lite.checkpointStatus)
        assertTrue(lite.hasDraft)
        assertEquals("published", lite.publicationStatus)
        assertEquals(checkpoints, lite.checkpoints)
        assertEquals("초안 본문", source.draft.body)
        assertEquals("버전 본문", source.versions[0].body)
        assertNull(source.lite)
    }

    @Test fun `default list is the same episode`() {
        val source = episode()
        assertSame(source, source.listed(false))
        assertEquals("초안 본문", source.draft.body)
        assertNull(source.lite)
    }

    @Test fun `lite is left out of json unless the list is a summary`() {
        assertFalse(mapper.writeValueAsString(episode()).contains("lite"))
        val json = mapper.writeValueAsString(episode().listed(true))
        assertTrue(json.contains("\"lite\":true"))
        assertTrue(json.contains("\"body\":\"\""))
        assertFalse(json.contains("초안 본문"))
        assertFalse(json.contains("버전 본문"))
        assertTrue(json.contains("집필 말"))
        assertTrue(json.contains("버전 말"))
    }

    @Test fun `summary work blanks published bodies and marks episodes lite`() {
        val source = work()
        val lite = source.opened(true)
        assertEquals("", lite.episodes.single().body)
        assertEquals(true, lite.episodesLite)
        val published = lite.episodes.single()
        assertEquals(3, published.number)
        assertEquals(2, published.version)
        assertEquals("vid", published.versionId)
        assertEquals("3화", published.title)
        assertTrue(published.inherited)
        assertEquals("발행 말", published.authorNote)
        assertTrue(published.restricted)
        assertEquals(4, published.characterCount)
        val draft = checkNotNull(lite.draft)
        assertEquals("다음 본문", draft.body)
        assertEquals("다음 말", draft.authorNote)
        assertEquals("작품", lite.title)
        assertEquals(7, lite.revision)
        assertEquals("발행 본문", source.episodes.single().body)
        assertNull(source.episodesLite)
    }

    @Test fun `default work detail is unchanged and episodes lite is left out of json`() {
        val source = work()
        assertSame(source, source.opened(false))
        assertEquals("발행 본문", source.episodes.single().body)
        assertFalse(mapper.writeValueAsString(source).contains("episodesLite"))
        val json = mapper.writeValueAsString(source.opened(true))
        assertTrue(json.contains("\"episodesLite\":true"))
        assertFalse(json.contains("발행 본문"))
        assertTrue(json.contains("발행 말"))
        assertTrue(json.contains("다음 본문"))
    }
}
