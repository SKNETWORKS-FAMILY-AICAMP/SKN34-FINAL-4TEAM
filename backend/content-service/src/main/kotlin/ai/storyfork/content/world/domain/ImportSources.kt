package ai.storyfork.content.world.domain

import ai.storyfork.content.world.service.dto.PublicWorldImportSource
import java.util.UUID

/**
 * 보이는 카드의 `semanticMetadata.importedFrom.worldId`를 세계관별로 센다(#1065).
 * UUID는 [cardImageId]와 같이 표준 36자만 읽는다. 자기 자신·키 없음·UUID가 아닌 값은 버린다.
 * 카드 수가 많은 순, 같으면 worldId 순이다.
 */
fun importSources(self: UUID, cards: List<Map<String, Any?>>): List<PublicWorldImportSource> {
    val counts = mutableMapOf<UUID, Int>()
    for (metadata in cards) {
        val id = importedWorldId(metadata)?.takeIf { it != self } ?: continue
        counts[id] = (counts[id] ?: 0) + 1
    }
    return counts.entries.sortedWith(compareByDescending<Map.Entry<UUID, Int>> { it.value }.thenBy { it.key })
        .map { PublicWorldImportSource(it.key, it.value) }
}

private fun importedWorldId(metadata: Map<String, Any?>): UUID? {
    val text = (metadata["importedFrom"] as? Map<*, *>)?.get("worldId") as? String ?: return null
    return try { UUID.fromString(text).takeIf { it.toString() == text.lowercase() } } catch (_: IllegalArgumentException) { null }
}
