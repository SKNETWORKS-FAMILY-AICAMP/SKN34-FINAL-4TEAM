package ai.storyfork.content.world.domain

import ai.storyfork.content.world.service.dto.CardPayload

/** 한 인물 카드의 회차마다 새 발행본 후보 하나를 보관한다. 확인한 버전은 본문 없이 기록한다. */
internal data class RepublishedMemoryReview(val versionId: String, val text: String, val settled: Boolean = false)

private fun CardPayload.buildMetadata() =
    (semanticMetadata["manuscriptBuild"] as? Map<*, *>)?.entries?.associate { it.key.toString() to it.value }.orEmpty()

internal fun CardPayload.memoryReviews(): Map<Int, RepublishedMemoryReview> {
    val values = buildMetadata()["memoryReviews"] as? Map<*, *> ?: return emptyMap()
    return values.mapNotNull { (key, value) ->
        val episode = (key as? String)?.toIntOrNull()?.takeIf { it > 0 && it.toString() == key } ?: return@mapNotNull null
        val row = value as? Map<*, *> ?: return@mapNotNull null
        val version = (row["versionId"] as? String)?.takeIf { it.isNotBlank() } ?: return@mapNotNull null
        val settled = row["settled"] == true
        val text = (row["text"] as? String)?.takeIf { it.isNotBlank() && it.length <= 3000 }
        if (settled || text != null) episode to RepublishedMemoryReview(version, text.orEmpty(), settled) else null
    }.toMap()
}

internal fun CardPayload.withMemoryReviews(reviews: Map<Int, RepublishedMemoryReview> = emptyMap()): CardPayload {
    val metadata = buildMetadata()
    if (reviews.isEmpty() && "memoryReviews" !in metadata) return this
    val build = metadata - "memoryReviews"
    val updated = if (reviews.isEmpty()) build else build + ("memoryReviews" to reviews.mapKeys { it.key.toString() }.mapValues { (_, review) ->
        if (review.settled) mapOf("versionId" to review.versionId, "settled" to true)
        else mapOf("versionId" to review.versionId, "text" to review.text)
    })
    val rest = semanticMetadata - "manuscriptBuild"
    return copy(semanticMetadata = if (updated.isEmpty()) rest else rest + ("manuscriptBuild" to updated))
}
