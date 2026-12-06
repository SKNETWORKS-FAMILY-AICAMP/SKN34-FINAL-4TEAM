package ai.storyfork.content.proposal

import ai.storyfork.content._common.exception.ContentFailure
import ai.storyfork.content.context.service.ContextService
import ai.storyfork.content.episode.repository.EpisodeDraftRepository
import ai.storyfork.content.episode.repository.EpisodeRepository
import ai.storyfork.content.episode_version.repository.EpisodeVersionRepository
import ai.storyfork.content.episode_version.service.EpisodeVersionService
import ai.storyfork.content.proposal.client.GenerationClient
import ai.storyfork.content.proposal.repository.*
import ai.storyfork.content.proposal.service.ProposalService
import ai.storyfork.content.proposal.service.dto.WritingDraftRequest
import ai.storyfork.content.publication.service.PublicationService
import ai.storyfork.content.work.service.WorkAccessService
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.mockito.Mockito.*
import org.springframework.transaction.PlatformTransactionManager
import org.springframework.transaction.support.SimpleTransactionStatus
import org.springframework.transaction.support.TransactionTemplate
import tools.jackson.databind.json.JsonMapper

/** NV-03: AI 제안(유료 호출)도 회원 한 명이 분당 횟수 상한을 넘기면 작품 확인·AI 호출 전에 429로 거절한다. */
class ProposalLimitTest {
    private val access = mock(WorkAccessService::class.java).also {
        // 작품 확인에서 바로 실패시켜 AI·DB 없이 '이 요청이 호출 한도 안으로 들어왔는지'만 센다.
        doThrow(ContentFailure(404, "작품을 찾을 수 없어요.")).`when`(it).own(anyString(), anyString())
    }
    private val ai = mock(GenerationClient::class.java)
    private val manager = mock(PlatformTransactionManager::class.java).also { `when`(it.getTransaction(any())).thenAnswer { SimpleTransactionStatus() } }
    private val service = ProposalService(access, mock(ContextService::class.java), mock(PublicationService::class.java), mock(EpisodeVersionService::class.java),
        mock(EpisodeRepository::class.java), mock(EpisodeDraftRepository::class.java), mock(EpisodeVersionRepository::class.java),
        mock(AiJobRepository::class.java), mock(AiModelCallRepository::class.java), mock(AiInputSnapshotRepository::class.java),
        mock(AiProposalRepository::class.java), mock(AiEvidenceRepository::class.java), mock(ProposalEvidenceRepository::class.java),
        mock(ProposalDecisionRepository::class.java), mock(ProposalApplicationRepository::class.java), mock(ProposalEpisodeChangeRepository::class.java),
        ai, JsonMapper.builder().build(), TransactionTemplate(manager))
    private val draft = WritingDraftRequest(revision = 0, plan = "다음 장면", consent = true)

    private fun status(owner: String) = assertThrows(ContentFailure::class.java) { service.writeDraft("work", owner, draft) }.status

    @Test
    fun `a member's 31st AI proposal within a minute is refused with 429 before the work is checked while other members are not`() {
        repeat(30) { assertEquals(404, status("owner")) }
        val refused = assertThrows(ContentFailure::class.java) { service.writeDraft("work", "owner", draft) }
        assertEquals(429, refused.status)
        assertEquals("AI 요청이 너무 많아요. 잠시 후 다시 시도해 주세요.", refused.message)
        verify(access, times(30)).own("work", "owner")
        verifyNoInteractions(ai)
        assertEquals(404, status("other"))
    }
}
