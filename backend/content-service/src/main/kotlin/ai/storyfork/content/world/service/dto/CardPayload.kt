package ai.storyfork.content.world.service.dto

import com.fasterxml.jackson.annotation.JsonInclude
import java.util.UUID

data class CardPayload(
    val id: UUID, val title: String, val body: String, val cardType: String, val areaCode: String,
    val classification: String = "", val aliases: List<String> = emptyList(), val tags: List<String> = emptyList(),
    val semanticMetadata: Map<String, Any?> = emptyMap(), val visibility: String = "private", val lifecycle: String = "active",
    /** summary 응답만 본문 앞 80자. 기본 GET·저장 요청에서는 null이라 빠지고 요청 hash도 이전과 같다(#1038). */
    @JsonInclude(JsonInclude.Include.NON_NULL) val summary: String? = null
)
