package ai.storyfork.content.comment

import ai.storyfork.content.comment.client.CommentFeedbackClient
import ai.storyfork.content.comment.client.dto.FeedbackPrediction
import ai.storyfork.content.comment.repository.*
import ai.storyfork.content.comment.service.CommentFeedbackJob
import org.junit.jupiter.api.Test
import org.mockito.Mockito.*
import org.springframework.web.client.*
import org.springframework.http.HttpStatus
import java.util.UUID

class CommentFeedbackJobTest {
    private val ai = mock(CommentFeedbackClient::class.java)
    private val store = mock(CommentFeedbackStore::class.java)
    private val claim = ClaimedFeedback("id","댓글",UUID.randomUUID())

    private fun failed(error: RuntimeException, reason: String, retry: Boolean) {
        `when`(store.claimBatch(0,8)).thenReturn(listOf(claim))
        `when`(ai.classifyBatch(mapOf(claim.id to claim.body))).thenThrow(error)
        CommentFeedbackJob(store,ai).processOne()
        verify(store).fail(claim,reason,retry)
        verifyNoMoreInteractionsAfterClaim()
    }

    private fun verifyNoMoreInteractionsAfterClaim() {
        verify(store).claimBatch(0,8)
        verifyNoMoreInteractions(store)
    }

    @Test fun `invalid mixed batch does not fail healthy claims`() {
        val other = claim.copy(id = "other", body = "다른 댓글")
        val jobs = listOf(claim, other)
        `when`(store.claimBatch(0,8)).thenReturn(jobs, listOf(claim), listOf(other))
        `when`(ai.classifyBatch(jobs.associate { it.id to it.body })).thenThrow(IllegalStateException("invalid"))
        CommentFeedbackJob(store,ai).processOne()
        verify(store).retryIndividually(claim)
        verify(store).retryIndividually(other)
        verify(store, never()).fail(claim,"AI_INVALID_RESPONSE",false)
        verify(store, never()).fail(other,"AI_INVALID_RESPONSE",false)
        val result = FeedbackPrediction(true,0.9,"model",0.5,claim.id,"plot","G2")
        `when`(ai.classifyBatch(mapOf(claim.id to claim.body))).thenReturn(mapOf(claim.id to result))
        `when`(ai.classifyBatch(mapOf(other.id to other.body))).thenThrow(IllegalStateException("invalid"))
        val restarted = CommentFeedbackJob(store,ai)
        restarted.processOne()
        restarted.processOne()
        verify(store).complete(claim,result)
        verify(store).fail(other,"AI_INVALID_RESPONSE",false)
    }
    @Test fun timeout() = failed(ResourceAccessException("timeout"),"AI_CONNECTION_OR_TIMEOUT",true)
    @Test fun unauthorized() = failed(HttpClientErrorException(HttpStatus.FORBIDDEN),"AI_HTTP_403",false)
    @Test fun missingModel() = failed(HttpServerErrorException(HttpStatus.SERVICE_UNAVAILABLE),"AI_HTTP_503",true)
    @Test fun `invalid batch fails without retry`() = failed(IllegalStateException("batch"),"AI_INVALID_RESPONSE",false)

    @Test fun `accepted batch completes the claim`() {
        val result = FeedbackPrediction(true,0.9,"model",0.5,claim.id,"plot","G2")
        `when`(store.claimBatch(0,8)).thenReturn(listOf(claim))
        `when`(ai.classifyBatch(mapOf(claim.id to claim.body))).thenReturn(mapOf(claim.id to result))
        CommentFeedbackJob(store,ai).processOne()
        verify(store).complete(claim,result)
        verifyNoMoreInteractionsAfterClaim()
    }
}
