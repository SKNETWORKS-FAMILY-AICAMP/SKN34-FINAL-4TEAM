package ai.storyfork.content.comment

import ai.storyfork.content._common.exception.ContentFailure
import ai.storyfork.content.comment.repository.CommentFeedbackStore
import ai.storyfork.content.comment.service.CommentFeedbackQueryService
import ai.storyfork.content.work.service.WorkAccessService
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.mockito.Mockito.*
import org.springframework.transaction.annotation.Transactional

class CommentFeedbackQueryServiceTest {
    private val access = mock(WorkAccessService::class.java)
    private val store = mock(CommentFeedbackStore::class.java)
    private val service = CommentFeedbackQueryService(access, store)

    @Test fun `owner reads inbox counts and retries`() {
        val inbox = CommentFeedbackStore.Inbox(2, 4, 1, emptyList())
        `when`(store.inbox("w", 1, 0, 20)).thenReturn(inbox)
        `when`(store.counts("w", null)).thenReturn(emptyList())
        `when`(store.retryFailed("w", 1, "c")).thenReturn(true)
        assertSame(inbox, service.inbox("w", 1, 0, 20, "owner"))
        assertTrue(service.counts("w", null, "owner").isEmpty())
        service.retry("w", 1, "c", "owner")
        verify(access, times(3)).own("w", "owner")
    }

    @Test fun `missing ownership is the access failure`() {
        `when`(access.own("w", "other")).thenThrow(ContentFailure(404, "작품을 찾을 수 없어요."))
        listOf<() -> Any?>(
            { service.inbox("w", null, 0, 20, "other") },
            { service.counts("w", null, "other") },
            { service.retry("w", 1, "c", "other") },
        ).forEach { call -> assertEquals(404, assertThrows(ContentFailure::class.java) { call() }.status) }
        verifyNoInteractions(store)
    }

    @Test fun `inbox and counts reject a bad range`() {
        listOf<() -> Any?>(
            { service.inbox("w", null, -1, 20, "owner") },
            { service.inbox("w", null, 0, 101, "owner") },
            { service.inbox("w", 0, 0, 20, "owner") },
            { service.counts("w", 0, "owner") },
        ).forEach { call -> assertEquals(400, assertThrows(ContentFailure::class.java) { call() }.status) }
        verifyNoInteractions(store)
    }

    @Test fun `multi checks ownership before reading results`() {
        val inbox = CommentFeedbackStore.MultiInbox(2, 1, 0, 0, 0, 0, emptyList(), 1, emptyList())
        `when`(store.multiInbox("w", 1, "plot", "positive", 0, 20)).thenReturn(inbox)
        assertSame(inbox, service.multi("w", 1, "plot", "positive", 0, 20, "owner"))
        inOrder(access, store).apply {
            verify(access).own("w", "owner")
            verify(store).multiInbox("w", 1, "plot", "positive", 0, 20)
        }
    }

    @Test fun `multi rejects invalid filters and ranges`() {
        val invalid = mapOf<String, () -> Any?>(
            "aspect without direction" to { service.multi("w", null, "plot", null, 0, 20, "owner") },
            "direction without aspect" to { service.multi("w", null, null, "positive", 0, 20, "owner") },
            "unknown aspect" to { service.multi("w", null, "invalid", "positive", 0, 20, "owner") },
            "unknown direction" to { service.multi("w", null, "plot", "invalid", 0, 20, "owner") },
            "zero size" to { service.multi("w", null, null, null, 0, 0, "owner") },
            "size above 100" to { service.multi("w", null, null, null, 0, 101, "owner") },
            "negative offset" to { service.multi("w", null, null, null, -1, 20, "owner") },
            "zero episode" to { service.multi("w", 0, null, null, 0, 20, "owner") },
        )
        invalid.forEach { (reason, call) ->
            assertEquals(400, assertThrows(ContentFailure::class.java) { call() }.status, reason)
        }
        verifyNoInteractions(store)
    }

    @Test fun `counts and retry use the content transaction`() {
        val counts = CommentFeedbackQueryService::class.java.getDeclaredMethod(
            "counts", String::class.java, Int::class.javaObjectType, String::class.java)
        val retry = CommentFeedbackQueryService::class.java.getDeclaredMethod(
            "retry", String::class.java, Int::class.javaPrimitiveType, String::class.java, String::class.java)
        listOf(counts, retry).forEach { method ->
            assertEquals("contentTransactionManager", method.getAnnotation(Transactional::class.java)?.transactionManager)
        }
    }
}
