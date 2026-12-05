package ai.storyfork.content._common.helper

import ai.storyfork.content._common.exception.ContentFailure
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test

class MemberLimiterTest {
    private var clock = 0L
    private fun limiter(perMinute: Int) = MemberLimiter(concurrent = 2, perMinute = perMinute) { clock }
    private fun MemberLimiter.refusal(member: String = "a") = assertThrows(ContentFailure::class.java) { run(member) { fail("거절된 호출은 실행되지 않는다") } }

    @Test
    fun `the concurrent cap refuses a call while its slots are taken and frees a slot when a call ends even by failure`() {
        val limiter = limiter(perMinute = 100)
        limiter.run("a") {
            limiter.run("a") {
                val refused = limiter.refusal()
                assertEquals(429, refused.status)
                assertEquals("AI 요청을 처리하는 중이에요. 진행 중인 요청이 끝난 뒤 다시 시도해 주세요.", refused.message)
            }
            assertEquals("ok", limiter.run("a") { "ok" }) // 안쪽 호출이 끝나 자리가 하나 비었다
        }
        repeat(3) { assertThrows(IllegalStateException::class.java) { limiter.run("a") { error("boom") } } }
        assertEquals("ok", limiter.run("a") { "ok" }) // 실패한 호출도 자리를 돌려줬다
    }

    @Test
    fun `the per-minute cap slides with time and a refused call does not use the budget`() {
        val limiter = limiter(perMinute = 5)
        repeat(5) { limiter.run("a") {}; clock += 1_000 } // 0~4초에 5건, 지금은 5초
        repeat(3) {
            val refused = limiter.refusal()
            assertEquals(429, refused.status)
            assertEquals("AI 요청이 너무 많아요. 잠시 후 다시 시도해 주세요.", refused.message)
        }
        clock = 59_999
        limiter.refusal() // 첫 호출(0초)이 아직 1분 안이다
        clock = 60_000
        limiter.run("a") {} // 첫 호출이 빠졌다. 거절된 호출이 횟수를 썼다면 여기서도 막힌다.
        limiter.refusal()
        clock = 61_000
        limiter.run("a") {} // 1초 호출이 빠졌다
    }

    @Test
    fun `members are counted separately`() {
        val limiter = limiter(perMinute = 5)
        limiter.run("a") {
            limiter.run("a") {
                limiter.refusal("a")
                assertEquals("ok", limiter.run("b") { "ok" })
            }
        }
        repeat(3) { limiter.run("a") {} } // a는 지금까지 5건
        limiter.refusal("a")
        assertEquals("ok", limiter.run("b") { "ok" })
    }
}
