package ai.storyfork.content._common.helper

import ai.storyfork.content._common.exception.ContentFailure

/**
 * 회원 한 명이 운영자 부담 AI 호출을 동시에 [concurrent]건, 1분에 [perMinute]건까지만 시작하게 한다(NV-03·NV-08).
 * 넘으면 [run]이 호출을 시작하기 전에 429(한국어 detail)다. 집필 AI 스트림 중계는 요청 스레드를 호출이 끝날 때까지 붙잡으므로
 * 같은 동시 상한이 회원 한 명의 스레드 점유도 막는다. 거절된 호출은 횟수도 자리도 쓰지 않는다.
 * ponytail: 이 프로세스의 메모리로만 센다. Content 인스턴스가 여럿이면 한도가 인스턴스 수만큼 늘고,
 * 한 번이라도 부른 회원의 항목은 프로세스가 사는 동안 남는다(회원당 작은 객체 하나). 그럴 때 공유 저장소와 정리를 붙인다.
 */
class MemberLimiter(
    private val concurrent: Int = 3,
    private val perMinute: Int = 30,
    private val now: () -> Long = { System.nanoTime() / 1_000_000 },
) {
    private class Usage { var running = 0; val starts = ArrayDeque<Long>() }
    private val usage = HashMap<String, Usage>()

    fun <T> run(member: String, action: () -> T): T {
        enter(member)
        try { return action() } finally { leave(member) }
    }

    @Synchronized private fun enter(member: String) {
        val used = usage.getOrPut(member) { Usage() }
        val time = now()
        while (used.starts.isNotEmpty() && time - used.starts.first() >= 60_000) used.starts.removeFirst()
        if (used.running >= concurrent) throw ContentFailure(429, "AI 요청을 처리하는 중이에요. 진행 중인 요청이 끝난 뒤 다시 시도해 주세요.")
        if (used.starts.size >= perMinute) throw ContentFailure(429, "AI 요청이 너무 많아요. 잠시 후 다시 시도해 주세요.")
        used.running++
        used.starts.addLast(time)
    }

    @Synchronized private fun leave(member: String) { usage.getValue(member).running-- }
}
