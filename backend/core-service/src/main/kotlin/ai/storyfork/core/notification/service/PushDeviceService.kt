package ai.storyfork.core.notification.service

import ai.storyfork.core.auth.repository.MemberRepository
import ai.storyfork.core.auth.repository.SessionRepository
import ai.storyfork.core.notification.domain.NoticeKind
import ai.storyfork.core.notification.entity.PushDevice
import ai.storyfork.core.notification.repository.NoticePreferenceRepository
import ai.storyfork.core.notification.repository.PushDeviceRepository
import java.time.Instant
import java.util.UUID
import org.springframework.http.HttpStatus
import org.springframework.stereotype.Service
import org.springframework.transaction.annotation.Transactional
import org.springframework.web.server.ResponseStatusException

@Service
class PushDeviceService(
    private val devices: PushDeviceRepository,
    private val sessions: SessionRepository,
    private val preferences: NoticePreferenceRepository,
    private val members: MemberRepository,
) {
    @Transactional
    fun register(memberId: UUID, sessionId: UUID, installationId: UUID, token: String) {
        members.lockById(memberId) // 로그아웃과 같은 회원 잠금 안에서 세션을 확인한다.
        val now = Instant.now()
        val session = sessions.findByIdAndMemberIdAndRevokedFalse(sessionId, memberId)
        if (session == null || !session.expiresAt.isAfter(now)) throw ResponseStatusException(HttpStatus.UNAUTHORIZED)
        val device = devices.findById(installationId).orElse(null)
        if (device == null) {
            makeRoom(memberId, now)
            devices.save(PushDevice(installationId, sessionId, token))
        } else {
            if (device.sessionId != sessionId) {
                val previous = sessions.findById(device.sessionId).orElse(null)
                val active = previous != null && !previous.revoked && previous.expiresAt.isAfter(now)
                if (active && previous.memberId != memberId) throw ResponseStatusException(HttpStatus.CONFLICT)
                // 비활성 세션에 남은 설치가 다시 활성이 되면 새 설치처럼 자리를 만든다(활성 설치의 세션 이동·토큰 갱신은 기기 수가 그대로라 해제하지 않는다).
                if (!active) makeRoom(memberId, now)
            }
            // 재등록은 FCM의 최신 토큰을 확인한 요청이므로 SNS 상태를 다음 발송에서 다시 읽는다.
            device.endpointArn = null
            device.registrationId = UUID.randomUUID()
            device.sessionId = sessionId
            device.token = token
        }
    }

    /** 새 설치 하나가 들어갈 자리를 만든다. 기기 행에는 시각이 없어 가장 오래된 세션의 기기부터 해제한다. */
    private fun makeRoom(memberId: UUID, now: Instant) {
        val sessionIds = sessions.findAllByMemberIdAndRevokedFalseAndExpiresAtAfterOrderByCreatedAt(memberId, now).map { it.id }
        val owned = devices.findAllBySessionIdIn(sessionIds).sortedBy { sessionIds.indexOf(it.sessionId) }
        if (owned.size >= MAX_DEVICES_PER_MEMBER) devices.deleteAll(owned.take(owned.size - MAX_DEVICES_PER_MEMBER + 1))
    }

    @Transactional
    fun remove(memberId: UUID, installationId: UUID) {
        devices.deleteForMember(installationId, memberId)
    }

    @Transactional
    fun recipients(memberId: UUID, kind: NoticeKind): List<PushDevice> {
        if (kind.mutable && preferences.findAllByMemberId(memberId).any { it.kind == kind.code && !it.enabled }) return emptyList()
        val now = Instant.now()
        devices.deleteInactive(now)
        val sessionIds = sessions.findAllByMemberIdAndRevokedFalseAndExpiresAtAfterOrderByCreatedAt(memberId, now).map { it.id }
        return if (sessionIds.isEmpty()) emptyList() else devices.findAllBySessionIdIn(sessionIds).distinctBy { it.token }
    }

    @Transactional(readOnly = true)
    fun isActive(device: PushDevice) = devices.isActive(device.installationId, device.registrationId, Instant.now())

    @Transactional
    fun saveEndpoint(device: PushDevice, endpoint: String?) =
        devices.saveEndpoint(device.installationId, device.registrationId, endpoint) == 1

    @Transactional
    fun removeInvalid(device: PushDevice) {
        devices.deleteMatching(device.installationId, device.registrationId)
    }

    companion object {
        /** 회원당 활성 기기 수 상한. 알림 한 건이 SNS를 부르는 횟수와 읽는 행 수를 묶는다. */
        const val MAX_DEVICES_PER_MEMBER = 10
    }
}
