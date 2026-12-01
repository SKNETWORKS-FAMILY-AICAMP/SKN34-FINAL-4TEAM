package ai.storyfork.content.world.domain

import ai.storyfork.content.world.service.dto.CardPayload

/** summary 응답의 카드 하나. 본문은 비우고 [CardPayload.summary]만 남긴다. A·D가 이 함수만 쓴다(#1038). */
fun liteCard(card: CardPayload): CardPayload {
    val meta = LinkedHashMap<String, Any?>(card.semanticMetadata.size)
    for ((key, value) in card.semanticMetadata) {
        if (key == "characterDocs") continue
        meta[key] = if (key == "studio" && value is Map<*, *>)
            value.entries.filter { it.key != "item" }.associate { it.key.toString() to it.value }
        else value
    }
    return card.copy(body = "", semanticMetadata = meta, summary = preview(card.body))
}

private fun preview(body: String): String {
    val flat = body.replace("\r\n", " ").replace('\n', ' ').replace('\r', ' ')
    return if (flat.codePointCount(0, flat.length) <= 80) flat else flat.substring(0, flat.offsetByCodePoints(0, 80))
}
