package ai.storyfork.content.world

import ai.storyfork.content.world.domain.importSources
import ai.storyfork.content.world.service.dto.PublicWorldImportSource
import java.util.UUID
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Test

/** 보이는 카드의 `importedFrom.worldId`를 세계관별로 센다. Spring·DB 없이 돈다. */
class ImportSourcesTest {
    private val self = UUID.fromString("00000000-0000-0000-0000-00000000000a")
    private val low = UUID.fromString("00000000-0000-0000-0000-000000000001")
    private val mid = UUID.fromString("00000000-0000-0000-0000-000000000002")
    private val high = UUID.fromString("00000000-0000-0000-0000-000000000003")

    private fun card(worldId: Any?) = mapOf("importedFrom" to mapOf("worldId" to worldId, "worldName" to "출처"))

    @Test fun `counts cards per source, most cards first then world id`() {
        assertEquals(
            listOf(PublicWorldImportSource(mid, 3), PublicWorldImportSource(low, 2), PublicWorldImportSource(high, 1)),
            importSources(self, listOf(card(high.toString()), card(low.toString()), card(mid.toString()), card(low.toString()), card(mid.toString()), card(mid.toString()))),
        )
        assertEquals(listOf(PublicWorldImportSource(low, 1), PublicWorldImportSource(high, 1)), importSources(self, listOf(card(high.toString()), card(low.toString()))))
    }

    @Test fun `drops self, a missing key, and a world id that is not a standard uuid string`() {
        val cards = listOf(
            card(self.toString()),
            card(mid.toString().uppercase()),
            emptyMap(),
            mapOf("importedFrom" to null),
            mapOf("importedFrom" to "출처"),
            mapOf("studio" to mapOf("importedFrom" to mapOf("worldId" to low.toString()))),
            card(null),
            card(""),
            card("1-1-1-1-1"),
            card(42),
            card(" $mid"),
        )
        assertEquals(listOf(PublicWorldImportSource(mid, 1)), importSources(self, cards))
        assertEquals(emptyList<PublicWorldImportSource>(), importSources(self, emptyList()))
    }
}
