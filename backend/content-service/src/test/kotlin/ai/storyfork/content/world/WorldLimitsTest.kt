package ai.storyfork.content.world

import ai.storyfork.content.world.domain.WorldLimits
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test

class WorldLimitsTest {
    @Test fun `active cards and relationships are capped at one million each`() {
        assertEquals(1_000_000,WorldLimits.MAX_ACTIVE_CARDS)
        assertEquals(1_000_000,WorldLimits.MAX_ACTIVE_RELATIONSHIPS)
        assertDoesNotThrow { WorldLimits.requireCards(1_000_000) }
        assertDoesNotThrow { WorldLimits.requireRelationships(1_000_000) }
        assertEquals("설정 카드는 1,000,000개까지 저장할 수 있습니다.",assertThrows(IllegalArgumentException::class.java) { WorldLimits.requireCards(1_000_001) }.message)
        assertEquals("관계는 1,000,000개까지 저장할 수 있습니다.",assertThrows(IllegalArgumentException::class.java) { WorldLimits.requireRelationships(1_000_001) }.message)
    }
}
