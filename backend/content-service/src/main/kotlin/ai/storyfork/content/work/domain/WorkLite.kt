package ai.storyfork.content.work.domain

import ai.storyfork.content.work.service.dto.HistoryResponse
import ai.storyfork.content.work.service.dto.WorkResponse

/** 소유자 작품 상세 summary. 발행 회차 본문만 비우고 글자 수는 남긴다. 최상위 draft는 다음 집필 회차라 그대로 둔다(#1038). */
fun WorkResponse.opened(summary: Boolean): WorkResponse =
    if (!summary) this else copy(episodes = episodes.map {
        it.copy(body = "", characterCount = it.body.count { ch -> !ch.isWhitespace() })
    }, episodesLite = true)

/** HTTP 목록·독자 요약은 작가의 말도 빼고 기존 회차 글자 수 표시를 보존한다. */
fun WorkResponse.readerSummary(): WorkResponse = copy(episodes = episodes.map {
    it.copy(body = "", authorNote = "", characterCount = it.body.count { ch -> !ch.isWhitespace() })
}, episodesLite = true)

/** 이력 탭 개요용 summary. 저장 버전 본문만 비운다(#1141). */
fun HistoryResponse.summarized(summary: Boolean): HistoryResponse =
    if (!summary) this else copy(versions = versions.map { it.copy(body = "") })
