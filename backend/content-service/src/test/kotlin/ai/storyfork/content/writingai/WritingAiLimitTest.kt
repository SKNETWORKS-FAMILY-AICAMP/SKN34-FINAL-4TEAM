package ai.storyfork.content.writingai

import ai.storyfork.content._common.exception.ContentFailure
import ai.storyfork.content.context.service.QaScopeGrants
import ai.storyfork.content.context.service.QaScopeService
import ai.storyfork.content.episode.service.EpisodeService
import ai.storyfork.content.fork.repository.ForkRepository
import ai.storyfork.content.work.service.WorkAccessService
import ai.storyfork.content.work.service.WorkWorldService
import ai.storyfork.content.world.service.WorldStudioService
import ai.storyfork.content.writingai.client.WritingAiClient
import ai.storyfork.content.writingai.controller.WritingAiController
import ai.storyfork.content.writingai.service.WritingAiService
import ai.storyfork.content.writingai.service.dto.WritingAiRequest
import java.io.ByteArrayOutputStream
import java.io.OutputStream
import java.security.Principal
import java.util.concurrent.Callable
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.mockito.ArgumentMatchers.any
import org.mockito.Mockito.*
import org.springframework.mock.web.MockHttpServletResponse
import tools.jackson.databind.json.JsonMapper

/**
 * NV-03·NV-08: 집필 AI 호출은 운영자 비용이고 스트림 중계는 요청 스레드를 호출이 끝날 때까지 붙잡는다.
 * 한 회원이 반복·동시에 보내도 회원별 분당 횟수와 동시 호출 수 상한을 넘으면 AI를 부르기 전에 429로 거절한다.
 */
class WritingAiLimitTest {
    private val client = mock(WritingAiClient::class.java)
    private val service = WritingAiService(mock(QaScopeService::class.java), QaScopeGrants(), client, mock(WorkAccessService::class.java),
        mock(EpisodeService::class.java), mock(ForkRepository::class.java), mock(WorkWorldService::class.java), mock(WorldStudioService::class.java))
    private val controller = WritingAiController(service)
    // 발행 회차가 없는 초안 대화: 소유·범위 확인이 모두 대역이라 새 턴 한 번이 곧 AI 호출 한 건이다.
    private val turn = WritingAiRequest(request = "길드 규칙은?", episode = 1)

    private fun principal(name: String) = mock(Principal::class.java).also { `when`(it.name).thenReturn(name) }
    private fun anyOut(): OutputStream = any(OutputStream::class.java) ?: ByteArrayOutputStream()
    private fun send(who: Principal, authorization: String = "Bearer user", thread: String = "t", response: MockHttpServletResponse = MockHttpServletResponse()) =
        controller.send("work", thread, who, authorization, turn, response)
    private fun edit(who: Principal) = controller.edit("work", "t", 0, who, "Bearer user", turn, MockHttpServletResponse())

    @Test
    fun `a member's 31st AI call within a minute is refused with 429 whichever entry it comes through`() {
        `when`(client.orchestrate(anyMap(), anyString())).thenReturn(JsonMapper.builder().build().readTree("""{"status":"completed"}"""))
        val owner = principal("owner")
        repeat(10) { send(owner) }
        repeat(10) { edit(owner) }
        repeat(10) { service.run("work", "owner", "Bearer user", turn) }
        val calls = listOf<() -> Unit>({ send(owner) }, { edit(owner) }, { service.run("work", "owner", "Bearer user", turn) })
        for (call in calls) {
            val refused = assertThrows(ContentFailure::class.java) { call() }
            assertEquals(429, refused.status)
            assertEquals("AI 요청이 너무 많아요. 잠시 후 다시 시도해 주세요.", refused.message)
        }
        verify(client, times(20)).stream(anyMap(), anyString(), anyOut())
        verify(client, times(10)).orchestrate(anyMap(), anyString())
    }

    @Test
    fun `one member's simultaneous chat turns hold at most three AI relays and the rest are refused before anything is written`() {
        val release = CountDownLatch(1)
        val inside = AtomicInteger()
        val peak = AtomicInteger()
        doAnswer { call ->
            // 느리게 응답하는 AI: 'Bearer user'의 중계만 release 때까지 요청 스레드를 붙잡는다.
            if (call.getArgument<String>(1) == "Bearer user") {
                peak.accumulateAndGet(inside.incrementAndGet()) { a, b -> maxOf(a, b) }
                try { release.await(3, TimeUnit.SECONDS) } finally { inside.decrementAndGet() }
            }
            null
        }.`when`(client).stream(anyMap(), anyString(), anyOut())
        val owner = principal("owner")
        val pool = Executors.newFixedThreadPool(9)
        try {
            val responses = List(8) { MockHttpServletResponse() }
            val calls = responses.mapIndexed { n, response ->
                pool.submit(Callable<Throwable?> { runCatching { send(owner, thread = "t${n}", response = response) }.exceptionOrNull() })
            }
            val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(2)
            while (peak.get() + calls.count { it.isDone } < 8 && System.nanoTime() < deadline) Thread.sleep(10)
            assertEquals(3, peak.get(), "한 회원이 AI 중계로 동시에 붙잡는 요청 스레드 수")
            // 한도에 찬 동안에도 다른 회원의 요청은 막히지 않는다.
            val other = MockHttpServletResponse()
            send(principal("other"), "Bearer other", "x", other)
            assertTrue(other.contentType!!.startsWith("text/event-stream"))
            release.countDown()
            val failures = calls.map { it.get(5, TimeUnit.SECONDS) }
            val refused = failures.indices.filter { failures[it] != null }
            assertEquals(5, refused.size)
            for (n in refused) {
                assertEquals(429, (failures[n] as ContentFailure).status)
                assertNull(responses[n].contentType, "거절된 요청은 응답에 아무것도 쓰기 전에 끝나 JSON 오류가 된다")
            }
            // 중계가 끝나면 자리가 비어 같은 회원이 다시 보낼 수 있다.
            send(owner, thread = "again")
        } finally {
            release.countDown()
            pool.shutdownNow()
        }
    }
}
