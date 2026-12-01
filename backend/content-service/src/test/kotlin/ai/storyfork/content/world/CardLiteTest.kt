package ai.storyfork.content.world

import ai.storyfork.content.world.domain.liteCard
import ai.storyfork.content.world.service.dto.CardPayload
import java.util.UUID
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertFalse
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test
import tools.jackson.databind.json.JsonMapper
import tools.jackson.module.kotlin.KotlinModule

class CardLiteTest {
    private val id = UUID.fromString("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
    private val studio = linkedMapOf<String, Any?>(
        "item" to mapOf("id" to id.toString(), "text" to "본문 사본"),
        "userCategory" to "인물",
        "tags" to listOf("마법"),
        "aliases" to listOf("해리"),
    )
    private val meta = linkedMapOf<String, Any?>(
        "revealFromEpisode" to 3,
        "imageId" to "img-1",
        "characterDocs" to mapOf("soul" to "영혼", "goal" to "목표"),
        "studio" to studio,
        "importedFrom" to mapOf("worldName" to "원작"),
    )
    private fun card(body: String) = CardPayload(
        id, "해리", body, "character", "space", "주인공", listOf("별칭"), listOf("태그"), meta, "public", "active",
    )

    @Test fun `lite card drops body character docs and studio item and keeps the rest`() {
        val source = card("본문")
        val lite = liteCard(source)
        assertEquals("", lite.body)
        assertEquals("본문", lite.summary)
        assertEquals(id, lite.id)
        assertEquals("해리", lite.title)
        assertEquals("character", lite.cardType)
        assertEquals("space", lite.areaCode)
        assertEquals("주인공", lite.classification)
        assertEquals(listOf("별칭"), lite.aliases)
        assertEquals(listOf("태그"), lite.tags)
        assertEquals("public", lite.visibility)
        assertEquals("active", lite.lifecycle)
        assertEquals(linkedMapOf<String, Any?>(
            "revealFromEpisode" to 3,
            "imageId" to "img-1",
            "studio" to linkedMapOf("userCategory" to "인물", "tags" to listOf("마법"), "aliases" to listOf("해리")),
            "importedFrom" to mapOf("worldName" to "원작"),
        ), lite.semanticMetadata)
        assertEquals("본문", source.body)
        assertTrue((source.semanticMetadata["studio"] as Map<*, *>).containsKey("item"))
        assertTrue(source.semanticMetadata.containsKey("characterDocs"))
    }

    @Test fun `summary is the first 80 code points with newlines as spaces`() {
        assertEquals("가 나" + "다".repeat(77), liteCard(card("가\n나" + "다".repeat(90))).summary)
        assertEquals("가 나", liteCard(card("가\r\n나")).summary)
        assertEquals("가 나", liteCard(card("가\r나")).summary)
        val emoji = "😀".repeat(81)
        val summary = liteCard(card(emoji)).summary!!
        assertEquals("😀".repeat(80), summary)
        assertEquals(80, summary.codePointCount(0, summary.length))
        assertEquals("a".repeat(79) + "😀", liteCard(card("a".repeat(79) + "😀" + "b")).summary)
        assertEquals("", liteCard(card("")).summary)
    }

    @Test fun `a null summary is left out of json so an edit hash stays the same`() {
        val mapper = JsonMapper.builder().addModule(KotlinModule.Builder().build()).build()
        assertFalse(mapper.writeValueAsString(card("본문")).contains("summary"))
        assertTrue(mapper.writeValueAsString(liteCard(card("본문"))).contains("\"summary\":\"본문\""))
    }

    @Test fun `a studio value that is not a map is left in place`() {
        val lite = liteCard(card("본문").copy(semanticMetadata = mapOf("studio" to "x", "characterDocs" to 1)))
        assertEquals(mapOf("studio" to "x"), lite.semanticMetadata)
        assertFalse(lite.semanticMetadata.containsKey("characterDocs"))
    }
}
