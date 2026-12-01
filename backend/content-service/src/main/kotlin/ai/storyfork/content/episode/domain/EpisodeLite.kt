package ai.storyfork.content.episode.domain

import ai.storyfork.content.episode.service.dto.EpisodeResponse

/** summary 회차 목록. 초안·저장 버전 본문만 비우고 작가의 말을 포함한 나머지는 그대로다(#1038). */
fun EpisodeResponse.listed(summary: Boolean): EpisodeResponse =
    if (!summary) this else copy(draft = draft.copy(body = ""), versions = versions.map { it.copy(body = "") }, lite = true)
