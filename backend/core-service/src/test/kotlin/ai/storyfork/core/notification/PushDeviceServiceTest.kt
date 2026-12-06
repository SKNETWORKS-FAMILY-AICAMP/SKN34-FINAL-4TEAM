package ai.storyfork.core.notification

import ai.storyfork.core.auth.entity.AuthSession
import ai.storyfork.core.auth.repository.MemberRepository
import ai.storyfork.core.auth.repository.SessionRepository
import ai.storyfork.core.notification.domain.NoticeKind
import ai.storyfork.core.notification.entity.NoticePreferenceEntity
import ai.storyfork.core.notification.entity.PushDevice
import ai.storyfork.core.notification.repository.NoticePreferenceRepository
import ai.storyfork.core.notification.repository.PushDeviceRepository
import ai.storyfork.core.notification.service.PushDeviceService
import java.time.Instant
import java.util.Optional
import java.util.UUID
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.mockito.Mockito.*
import org.springframework.web.server.ResponseStatusException

class PushDeviceServiceTest {
    private val devices = mock(PushDeviceRepository::class.java)
    private val sessions = mock(SessionRepository::class.java)
    private val preferences = mock(NoticePreferenceRepository::class.java)
    private val service = PushDeviceService(devices, sessions, preferences, mock(MemberRepository::class.java))
    private val installation = UUID.randomUUID()
    private val member = UUID.randomUUID()
    private val session = AuthSession(UUID.randomUUID(), member, "Android", Instant.EPOCH, Instant.MAX)

    @Test
    fun `같은 설치의 새 FCM 토큰은 이전 토큰과 SNS 연결을 교체한다`() {
        val existing = PushDevice(installation, session.id, "old-token", "old-endpoint")
        `when`(sessions.findByIdAndMemberIdAndRevokedFalse(session.id, member)).thenReturn(session)
        `when`(devices.findById(installation)).thenReturn(Optional.of(existing))

        service.register(member, session.id, installation, "new-token")

        assertEquals("new-token", existing.token)
        assertNull(existing.endpointArn)

        val previousRegistration = existing.registrationId
        existing.endpointArn = "cached-endpoint"
        service.register(member, session.id, installation, "new-token")

        assertNull(existing.endpointArn)
        assertNotEquals(previousRegistration, existing.registrationId)
    }

    @Test
    fun `타인과 로그아웃한 세션은 기기를 등록할 수 없다`() {
        assertThrows(ResponseStatusException::class.java) {
            service.register(member, session.id, installation, "new-token")
        }
        verifyNoInteractions(devices)
    }

    @Test
    fun `끄기로 저장한 분류는 제외하고 필수 알림은 활성 세션에 보낸다`() {
        val active = PushDevice(installation, session.id, "valid-token")
        `when`(preferences.findAllByMemberId(member)).thenReturn(listOf(
            NoticePreferenceEntity(member, "reading", false),
            NoticePreferenceEntity(member, "credit", false),
        ))
        `when`(devices.findAllBySessionIdIn(listOf(session.id))).thenReturn(listOf(active))
        `when`(sessions.findAllByMemberIdAndRevokedFalseAndExpiresAtAfterOrderByCreatedAt(eq(member) ?: member, any(Instant::class.java) ?: Instant.EPOCH))
            .thenReturn(listOf(session))

        assertTrue(service.recipients(member, NoticeKind.READING).isEmpty())
        assertEquals(listOf(active), service.recipients(member, NoticeKind.CREDIT))
    }

    private val max = PushDeviceService.MAX_DEVICES_PER_MEMBER

    /** 저장소를 메모리 목록으로 흉내 내 상한 시험이 실제 행 수를 세게 한다. 세션은 오래된 순서로 넘긴다. */
    @Suppress("UNCHECKED_CAST")
    private fun serviceOver(rows: MutableList<PushDevice>, vararg oldestFirst: AuthSession, inactive: AuthSession? = null): PushDeviceService {
        val fakeSessions = mock(SessionRepository::class.java)
        `when`(fakeSessions.findByIdAndMemberIdAndRevokedFalse(oldestFirst.last().id, member)).thenReturn(oldestFirst.last())
        `when`(fakeSessions.findAllByMemberIdAndRevokedFalseAndExpiresAtAfterOrderByCreatedAt(eq(member) ?: member, any(Instant::class.java) ?: Instant.EPOCH))
            .thenReturn(oldestFirst.toList())
        (oldestFirst.toList() + listOfNotNull(inactive)).forEach { `when`(fakeSessions.findById(it.id)).thenReturn(Optional.of(it)) }
        val fakeDevices = mock(PushDeviceRepository::class.java) { call ->
            val arg = call.arguments.firstOrNull()
            when (call.method.name) {
                "findById" -> Optional.ofNullable(rows.find { it.installationId == arg })
                "save" -> arg.also { rows += it as PushDevice }
                "findAllBySessionIdIn" -> rows.filter { it.sessionId in arg as List<UUID> }
                "deleteAll" -> { rows.removeAll((arg as Iterable<PushDevice>).toSet()); null }
                else -> RETURNS_DEFAULTS.answer(call)
            }
        }
        return PushDeviceService(fakeDevices, fakeSessions, preferences, mock(MemberRepository::class.java))
    }

    @Test
    fun `상한에 이른 회원이 새 설치를 등록하면 가장 오래된 세션의 기기부터 해제한다`() {
        val recent = AuthSession(UUID.randomUUID(), member, "Android", Instant.ofEpochSecond(1), Instant.MAX)
        // 저장소가 주는 행 순서는 정해져 있지 않으므로 오래된 세션(session)의 기기를 뒤에 둔다.
        val rows = MutableList(max) { PushDevice(UUID.randomUUID(), if (it < max - 3) recent.id else session.id, "token-$it") }
        val newcomer = UUID.randomUUID()

        serviceOver(rows, session, recent).register(member, recent.id, newcomer, "new-token")

        assertEquals(max, rows.size)
        assertEquals(2, rows.count { it.sessionId == session.id })
        assertTrue(rows.any { it.installationId == newcomer && it.sessionId == recent.id })
    }

    @Test
    fun `기기를 계속 등록해도 회원당 행 수는 상한을 넘지 않는다`() {
        // 상한이 생기기 전에 쌓인 행도 다음 새 설치 등록 때 상한으로 줄어든다.
        val rows = MutableList(50) { PushDevice(UUID.randomUUID(), session.id, "legacy-$it") }
        val service = serviceOver(rows, session)

        repeat(1_000) {
            service.register(member, session.id, UUID.randomUUID(), "token-$it")
            assertTrue(rows.size <= max)
        }

        assertEquals(max, rows.size)
    }

    @Test
    fun `상한에 이른 회원도 이미 등록한 설치의 토큰은 갱신하고 다른 기기는 해제하지 않는다`() {
        val rows = MutableList(max) { PushDevice(UUID.randomUUID(), session.id, "token-$it") }
        val before = rows.toList()

        serviceOver(rows, session).register(member, session.id, rows[0].installationId, "refreshed")

        assertEquals(before, rows)
        assertEquals("refreshed", rows[0].token)
    }

    @Test
    fun `만료된 세션에 남은 설치를 다시 등록하면 새 설치처럼 자리를 만들고 활성 설치가 세션을 옮길 때는 해제하지 않는다`() {
        val recent = AuthSession(UUID.randomUUID(), member, "Android", Instant.ofEpochSecond(1), Instant.MAX)
        val expired = AuthSession(UUID.randomUUID(), member, "Android", Instant.EPOCH, Instant.EPOCH)
        val rows = MutableList(max) { PushDevice(UUID.randomUUID(), if (it < max - 3) recent.id else session.id, "token-$it") }
        val dormant = PushDevice(UUID.randomUUID(), expired.id, "dormant-token").also { rows += it }
        val service = serviceOver(rows, session, recent, inactive = expired)

        // 이미 활성인 설치가 다른 활성 세션으로 옮겨 가면 활성 기기 수가 그대로라 아무것도 해제하지 않는다.
        service.register(member, recent.id, rows[max - 1].installationId, "moved")
        assertEquals(max + 1, rows.size)

        // 만료된 세션의 설치가 다시 활성이 되면 상한을 넘지 않게 가장 오래된 세션의 기기 하나를 해제한다.
        service.register(member, recent.id, dormant.installationId, "revived")

        assertEquals(max, rows.size)
        assertEquals(recent.id, dormant.sessionId)
        assertEquals(1, rows.count { it.sessionId == session.id })
    }
}
