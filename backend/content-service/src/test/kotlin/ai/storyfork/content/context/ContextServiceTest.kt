package ai.storyfork.content.context

import ai.storyfork.content.context.service.ContextService
import ai.storyfork.content.context.service.dto.ContextRequest
import ai.storyfork.content.episode.repository.EpisodeDraftRepository
import ai.storyfork.content.episode.repository.EpisodeRepository
import ai.storyfork.content.fork.service.dto.SourceResponse
import ai.storyfork.content.publication.service.PublicationService
import ai.storyfork.content.publication.service.dto.PublishedEpisodeListResponse
import ai.storyfork.content.publication.service.dto.PublishedEpisodeResponse
import ai.storyfork.content.work.service.WorkAccessService
import ai.storyfork.content.work.service.dto.WorkAccessResult
import ai.storyfork.content.world.service.WorldService
import ai.storyfork.content.world.service.dto.SettingListResponse
import ai.storyfork.content.world.service.dto.SettingPayload
import ai.storyfork.content._common.exception.ContentFailure
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.mockito.Mockito.*

/** 원작이 삭제된 Fork의 독자 문맥에는 상속 회차 본문이 들어가지 않는다(독자 화면과 같은 규칙). */
class ContextServiceTest {
    private val access = mock(WorkAccessService::class.java)
    private val world = mock(WorldService::class.java)
    private val publication = mock(PublicationService::class.java)
    private val drafts = mock(EpisodeDraftRepository::class.java)
    private val service = ContextService(access, world, publication, mock(EpisodeRepository::class.java),
        drafts, tools.jackson.databind.json.JsonMapper.builder().build())

    private fun fork(sourceDeleted: Boolean) {
        `when`(access.published("fork")).thenReturn(WorkAccessResult("fork", "author", "포크", "", 0, "world", "public", false, false,
            SourceResponse("original", "원작", 1, 1, "", deleted = sourceDeleted)))
        `when`(publication.publishedEpisodes("fork")).thenReturn(PublishedEpisodeListResponse(listOf(
            PublishedEpisodeResponse(1, 1, "v1", "분기 전", "원작 본문", true),
            PublishedEpisodeResponse(2, 1, "v2", "내 회차", "내 본문", false))))
        `when`(world.historyForContext("fork")).thenReturn(SettingListResponse(emptyList()))
    }
    private fun excerptText() = service.read("fork", null, ContextRequest(episode = 2)).episodes.flatMap { it.excerpts }.joinToString { it.text }

    @Test fun `reader context leaves out inherited text when the original is deleted`() {
        fork(sourceDeleted = true)
        val text = excerptText()
        assertFalse(text.contains("원작 본문"))
        assertTrue(text.contains("내 본문"))
    }

    @Test fun `reader context keeps inherited text while the original exists`() {
        fork(sourceDeleted = false)
        assertTrue(excerptText().contains("원작 본문"))
    }

    // Writing은 옛 설정 문서를 버리므로(#523) 설정을 빼고 읽으면 그 길이가 예산을 깎지 않는다(#602).
    private fun ownerWithLargeSettings() {
        `when`(access.own("work", "author")).thenReturn(WorkAccessResult("work", "author", "작품", "", 0, "world", "public", false, false, null))
        `when`(publication.publishedEpisodes("work")).thenReturn(PublishedEpisodeListResponse(listOf(PublishedEpisodeResponse(1, 1, "v1", "1화", "1화 본문", false))))
        `when`(publication.nextEpisodeNumber("work")).thenReturn(2)
        `when`(world.historyForContext("work")).thenReturn(SettingListResponse(listOf(SettingPayload("s", "sv", "옛 설정", "가".repeat(50000)))))
    }

    @Test fun `owner context without settings ignores large old settings in the budget`() {
        ownerWithLargeSettings()
        val result = service.read("work", "author", ContextRequest(episode = 1, includeSettings = false))
        assertTrue(result.settings.isEmpty())
        assertTrue(result.episodes.single().excerpts.joinToString { it.text }.contains("1화 본문"))
        verify(world, never()).historyForContext("work")
    }

    @Test fun `owner context with settings still rejects old settings over the budget`() {
        ownerWithLargeSettings()
        assertEquals(422, assertThrows(ContentFailure::class.java) { service.read("work", "author", ContextRequest(episode = 1)) }.status)
    }

    private fun owner() = WorkAccessResult("work", "author", "작품", "", 0, "world", "public", false, false, null)

    @Test fun `manuscript read returns published episodes up to the basis in number order and leaves out the draft`() {
        `when`(access.own("work", "author")).thenReturn(owner())
        `when`(publication.nextEpisodeNumber("work")).thenReturn(4)
        `when`(publication.publishedEpisodes("work")).thenReturn(PublishedEpisodeListResponse(listOf(
            PublishedEpisodeResponse(2, 1, "v2", "2화", "발행 2"),
            PublishedEpisodeResponse(3, 4, "v3", "3화", "발행 3"),
            PublishedEpisodeResponse(1, 2, "v1", "1화", "발행 1"),
        )))

        val upToTwo = service.manuscripts("work", "author", 2)
        assertEquals(listOf(1, 2), upToTwo.map { it.number })
        assertEquals(listOf("v1", "v2"), upToTwo.map { it.versionId })
        assertEquals(listOf("1화", "2화"), upToTwo.map { it.title })
        assertEquals(listOf("발행 1", "발행 2"), upToTwo.map { it.body })

        val throughCurrentDraft = service.manuscripts("work", "author", 4)
        assertEquals(listOf(1, 2, 3), throughCurrentDraft.map { it.number })
        verifyNoInteractions(drafts)
    }

    @Test fun `manuscript read keeps the owner check status and does not load episodes`() {
        for (status in listOf(404, 403)) {
            reset(access, publication)
            `when`(access.own("work", "other")).thenThrow(ContentFailure(status, "작품을 찾을 수 없어요."))
            assertEquals(status, assertThrows(ContentFailure::class.java) { service.manuscripts("work", "other", 2) }.status)
            verify(publication, never()).publishedEpisodes("work")
        }
    }

    @Test fun `manuscript read rejects a basis outside the written episodes`() {
        `when`(access.own("work", "author")).thenReturn(owner())
        `when`(publication.nextEpisodeNumber("work")).thenReturn(3)
        for (episode in listOf(0, 4)) {
            assertEquals(422, assertThrows(ContentFailure::class.java) { service.manuscripts("work", "author", episode) }.status)
        }
        verify(publication, never()).publishedEpisodes("work")
    }
}
