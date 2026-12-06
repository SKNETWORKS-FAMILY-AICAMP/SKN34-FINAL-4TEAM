package ai.storyfork.core.credit

import ai.storyfork.core.credit.entity.CreditGrantEntity
import ai.storyfork.core.credit.entity.CreditLedgerEntryEntity
import ai.storyfork.core.credit.repository.CreditGrantRepository
import ai.storyfork.core.credit.repository.CreditLedgerEntryRepository
import ai.storyfork.core.credit.repository.CreditReservationLineRepository
import ai.storyfork.core.credit.repository.CreditReservationRepository
import ai.storyfork.core.credit.service.CreditService
import ai.storyfork.core.credit.service.dto.CreditHistoryItem
import ai.storyfork.core.credit.service.dto.CreditSource
import java.math.BigDecimal
import java.time.Instant
import java.util.UUID
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertFalse
import org.junit.jupiter.api.Assertions.assertNull
import org.junit.jupiter.api.Test
import org.mockito.Mockito.mock
import org.mockito.Mockito.`when`

/** 내역이 같은 작업을 한 줄로 묶고 사용처는 접두사만 돌려주는지 DB 없이 확인한다. */
class CreditHistoryTest {
    private val me = UUID.randomUUID()
    private val grants = mock(CreditGrantRepository::class.java)
    private val ledger = mock(CreditLedgerEntryRepository::class.java)
    private val service = CreditService(grants, ledger, mock(CreditReservationLineRepository::class.java), mock(CreditReservationRepository::class.java), BigDecimal.ZERO)

    private fun grant(kind: String, amount: String, at: String) =
        CreditGrantEntity(UUID.randomUUID(), me, kind, BigDecimal(amount), Instant.parse(at), Instant.parse("2026-12-31T00:00:00Z"))

    private fun row(grantId: UUID, kind: String, amount: String, key: String, at: String) =
        CreditLedgerEntryEntity(UUID.randomUUID(), grantId, kind, BigDecimal(amount), key, Instant.parse(at))

    private fun sourcesOf(item: CreditHistoryItem) =
        item.sources.map { it.kind to it.amount.stripTrailingZeros().toPlainString() }

    @Test
    fun `같은 사용은 지급분이 달라도 한 줄이고 사용처는 접두사만이다`() {
        val operator = grant("operator", "40", "2026-11-01T00:00:00Z")
        val event = grant("event", "40", "2026-11-02T00:00:00Z")
        val runId = UUID.randomUUID()
        val key = "serial-run:$runId"
        // 장부 조회는 최신순이라 금액이 작은 event가 먼저 나온다. 응답 sources는 절댓값이 큰 operator가 앞이다.
        `when`(grants.history(me)).thenReturn(listOf(event, operator))
        `when`(ledger.history(me)).thenReturn(listOf(
            row(event.id, "spend", "3.5", key, "2026-11-30T01:00:00Z"),
            row(operator.id, "spend", "5", key, "2026-11-30T00:00:00Z"),
        ))

        val use = service.history(me).items.single { it.type == "spend" }
        assertEquals("serial-run", use.operation)
        assertFalse(use.operation!!.contains(runId.toString()))
        assertEquals(0, BigDecimal("8.5").compareTo(use.amount))
        assertEquals(Instant.parse("2026-11-30T01:00:00Z"), use.occurredAt)
        assertEquals(listOf("operator" to "5", "event" to "3.5"), sourcesOf(use))
        assertEquals(use.sources[0].kind, use.kind)
    }

    @Test
    fun `회수와 소멸은 접두사만 보이고 지급 행은 사용처 없이 자기 지급분 하나다`() {
        val operator = grant("operator", "10", "2026-11-01T00:00:00Z")
        val revokeId = UUID.randomUUID()
        `when`(grants.history(me)).thenReturn(listOf(operator))
        `when`(ledger.history(me)).thenReturn(listOf(
            row(operator.id, "expire", "4", "expire:${operator.id}", "2026-12-01T00:00:00Z"),
            row(operator.id, "revoke", "6", "operator-revoke:$revokeId", "2026-11-20T00:00:00Z"),
        ))

        val items = service.history(me).items
        val granted = items.single { it.type == "grant" }
        assertNull(granted.operation)
        assertEquals(listOf(CreditSource("operator", BigDecimal("10"))), granted.sources)
        val revoke = items.single { it.type == "revoke" }
        assertEquals("operator-revoke", revoke.operation)
        assertFalse(revoke.operation!!.contains(revokeId.toString()))
        val expire = items.single { it.type == "expire" }
        assertEquals("expire", expire.operation)
        assertFalse(expire.operation!!.contains(operator.id.toString()))
    }

    @Test
    fun `작업 키가 다르면 접두사가 같아도 묶지 않고 최신순이다`() {
        val operator = grant("operator", "30", "2026-11-01T00:00:00Z")
        val olderRun = UUID.randomUUID()
        val newerRun = UUID.randomUUID()
        val choiceId = UUID.randomUUID()
        `when`(grants.history(me)).thenReturn(listOf(operator))
        `when`(ledger.history(me)).thenReturn(listOf(
            row(operator.id, "spend", "1", "serial-choice:$choiceId:1710000000000", "2026-11-30T03:00:00Z"),
            row(operator.id, "spend", "2", "serial-run:$newerRun", "2026-11-30T02:00:00Z"),
            row(operator.id, "spend", "9", "serial-run:$olderRun", "2026-11-29T00:00:00Z"),
            row(operator.id, "spend", "7", "plain-key", "2026-11-28T00:00:00Z"),
        ))

        val items = service.history(me).items
        assertEquals(listOf("spend", "spend", "spend", "spend", "grant"), items.map { it.type })
        assertEquals(listOf("serial-choice", "serial-run", "serial-run", "plain-key", null), items.map { it.operation })
        assertEquals(listOf("1", "2", "9", "7", "30"), items.map { it.amount.stripTrailingZeros().toPlainString() })
        assertFalse(items[0].operation!!.contains(choiceId.toString()))
        assertEquals(
            listOf("2026-11-30T03:00:00Z", "2026-11-30T02:00:00Z", "2026-11-29T00:00:00Z", "2026-11-28T00:00:00Z", "2026-11-01T00:00:00Z"),
            items.map { it.occurredAt.toString() },
        )
    }

    @Test
    fun `같은 금액의 지급분은 장부에 먼저 나온 종류가 앞선다`() {
        val operator = grant("operator", "10", "2026-11-01T00:00:00Z")
        val event = grant("event", "10", "2026-11-01T00:00:00Z")
        val key = "serial-sim:${UUID.randomUUID()}"
        `when`(grants.history(me)).thenReturn(listOf(operator, event))
        `when`(ledger.history(me)).thenReturn(listOf(
            row(event.id, "spend", "4", key, "2026-11-30T02:00:00Z"),
            row(operator.id, "spend", "4", key, "2026-11-30T01:00:00Z"),
        ))

        val use = service.history(me).items.single { it.type == "spend" }
        assertEquals(listOf("event", "operator"), use.sources.map { it.kind })
        assertEquals("event", use.kind)
    }
}
