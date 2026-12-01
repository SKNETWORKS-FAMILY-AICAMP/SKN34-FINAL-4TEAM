package ai.storyfork.content.episode.service.dto

import ai.storyfork.content.episode_version.service.dto.VersionResponse
import com.fasterxml.jackson.annotation.JsonInclude

data class EpisodeResponse(val number: Int, val draft: DraftResponse, val versions: List<VersionResponse>, val publishedVersionId: String?, val inherited: Boolean, val updatedAt: String?, val checkpointStatus: String = "content_only", val hasDraft: Boolean = true, val publicationStatus: String = if(publishedVersionId==null) "draft" else "published", val checkpoints: List<EpisodeCheckpointResponse> = emptyList(),
    /** summary 목록만 true. 기본 GET은 null이라 빠진다(#1038). */
    @JsonInclude(JsonInclude.Include.NON_NULL) val lite: Boolean? = null)
