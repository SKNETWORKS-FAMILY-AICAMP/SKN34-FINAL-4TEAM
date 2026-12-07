package ai.storyfork.content.work

import ai.storyfork.content.episode_version.service.dto.VersionResponse
import ai.storyfork.content.publication.service.dto.PublicationResponse
import ai.storyfork.content.publication.service.dto.PublishedEpisodeResponse
import ai.storyfork.content.work.controller.WorkController
import ai.storyfork.content.work.controller.WorkRankingController
import ai.storyfork.content.work.service.WorkService
import ai.storyfork.content.work.service.WorkViewService
import ai.storyfork.content.work.service.dto.HistoryResponse
import ai.storyfork.content.work.service.dto.WorkListResponse
import ai.storyfork.content.work.service.dto.WorkRankingResponse
import ai.storyfork.content.work.service.dto.WorkResponse
import java.security.Principal
import java.time.Instant
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.mockito.Mockito.*

class WorkHttpSummaryTest {
    @Test fun `HTTP lists and rankings contain metadata but no episode text`() {
        val service = mock(WorkService::class.java)
        val episode = PublishedEpisodeResponse(1, 2, "v1", "제목", "한 본문", false, "작가의 말")
        val work = WorkResponse("w", "작품", "소개", "public", true, true, null, listOf(episode), null,
            forkableEpisodes = listOf(1), views = 7)
        val list = WorkListResponse(listOf(work))
        `when`(service.list("owner")).thenReturn(list)
        `when`(service.publicList(null, null, null, null, null)).thenReturn(list)
        `when`(service.ranking("top")).thenReturn(list)
        `when`(service.rankings("view", null, null, null)).thenReturn(WorkRankingResponse(listOf(work), Instant.EPOCH, "view", "day", "all"))
        val controller = WorkController(service, mock(WorkViewService::class.java))
        val rows = listOf(controller.list(Principal { "owner" }).items.single(),
            controller.publicList(null, null, null, null, null).items.single(),
            controller.ranking("top").items.single(),
            WorkRankingController(service).rankings("view", null, null, null).items.single())
        rows.forEach {
            assertEquals("", it.episodes.single().body)
            assertEquals("", it.episodes.single().authorNote)
            assertEquals(3, it.episodes.single().characterCount)
            assertEquals(1, it.episodes.single().number)
            assertEquals("제목", it.episodes.single().title)
            assertEquals(listOf(1), it.forkableEpisodes)
            assertEquals(7, it.views)
            assertTrue(it.episodesLite == true)
        }
        assertEquals("한 본문", work.episodes.single().body)
    }

    @Test fun `public summary is opt in and preserves metadata`() {
        val service = mock(WorkService::class.java)
        val work = WorkResponse("w", "작품", "소개", "public", true, true, null,
            listOf(PublishedEpisodeResponse(1, 1, "v", "첫 화", "가 나\n다", false, "말")), null)
        `when`(service.publicRead("w", null)).thenReturn(work)
        val controller = WorkController(service, mock(WorkViewService::class.java))
        val summary = controller.publicRead("w", null, "summary")
        assertEquals("", summary.episodes.single().body)
        assertEquals("", summary.episodes.single().authorNote)
        assertEquals(3, summary.episodes.single().characterCount)
        assertEquals("가 나\n다", controller.publicRead("w", null, null).episodes.single().body)
    }

    @Test fun `history summary blanks version bodies and keeps publication rows`() {
        val service = mock(WorkService::class.java)
        val version = VersionResponse("v1", "제목", "원고 본문", 1, 1, "2026-11-01T00:00:00Z", "말")
        val publication = PublicationResponse(1, "v1", "2026-11-01T00:00:00Z", "publish")
        `when`(service.history("w", "owner")).thenReturn(
            HistoryResponse(listOf(version), emptyList(), emptyList(), listOf(publication)))
        val controller = WorkController(service, mock(WorkViewService::class.java))
        val summary = controller.history("w", Principal { "owner" }, "summary")
        assertEquals("", summary.versions.single().body)
        assertEquals("제목", summary.versions.single().title)
        assertEquals("말", summary.versions.single().authorNote)
        assertEquals(listOf(publication), summary.publicationHistory)
        assertEquals("원고 본문", controller.history("w", Principal { "owner" }, null).versions.single().body)
    }
}
