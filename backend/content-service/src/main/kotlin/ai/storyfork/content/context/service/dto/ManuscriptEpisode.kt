package ai.storyfork.content.context.service.dto

/** 기준 회차까지 발행된 회차 원문. 작성 중 초안은 여기 없다. */
data class ManuscriptEpisode(val number: Int, val versionId: String, val title: String, val body: String)
