package ai.storyfork.content.work.service.dto

import ai.storyfork.content.fork.service.dto.SourceResponse
import ai.storyfork.content.publication.service.dto.PublishedEpisodeResponse
import ai.storyfork.content.episode.service.dto.DraftResponse
import com.fasterxml.jackson.annotation.JsonInclude
import java.time.Instant

data class WorkResponse(
    val id: String, val title: String, val summary: String, val visibility: String,
    val allowFork: Boolean, val allowForkPublication: Boolean, val source: SourceResponse?,
    val episodes: List<PublishedEpisodeResponse>, val draft: DraftResponse?,
    val hasWritingEpisode: Boolean = true,
    val creationType: String = "ORIGINAL", val genres: List<String> = emptyList(), val hashtags: List<String> = emptyList(),
    val slug: String? = null, val authorName: String = "작성자", val ownerId: String = "", val revision: Int = 0,
    val theme: String = "star", val hook: String = "", val hanja: String? = null,
    val hero: List<String>? = null, val heroBg: String? = null,
    val forkableEpisodes: List<Int> = emptyList(),
    /** 최근 24시간 조회 수. 공개 목록·검색·랭킹 응답에서만 채우고 그 밖에는 0이다. */
    val views: Long = 0,
    /** 공개 좋아요 수. 공개 목록·검색·랭킹·상세 응답에서만 채우고 그 밖에는 0이다. */
    val likes: Long = 0,
    /** 요청한 회원이 좋아요를 눌렀는지. 공개 상세에서만 채우고 익명이거나 그 밖의 응답이면 false다. */
    val liked: Boolean = false,
    /** 작품 회차의 마지막 발행 시각. 기간별 랭킹의 방금 업데이트(updated)에서만 채우고 그 밖의 응답은 null이다. */
    val updatedAt: Instant? = null,
    val writingEpisodeNumber: Int? = null,
    /** 회차 번호별 누적 회원 조회 수. 공개 상세에서만 채우고(기록 없는 회차는 빠짐) 그 밖의 응답은 null이다. */
    val episodeViews: Map<Int, Long>? = null,
    /** 이 작품에 연결한 WorldStudio 세계관(1:1, DEC-46). 소유자 응답에서만 채우고 연결이 없거나 공개 응답이면 null이다. */
    val worldStudioId: java.util.UUID? = null,
    /** WorldStudio 세계관이 연결돼 있는지(DEC-46). 공개 응답에도 싣고(세계관 id는 숨긴다) 화면이 포크 버튼을 잠그는 데 쓴다. Fork는 연결된 원작에서만 만들 수 있다. */
    val worldLinked: Boolean = false,
    /** 작품 표지(content_image 회차 0)가 있는지(#1096). 있으면 공개 작품은 `GET /api/v1/public/works/{id}/cover/content`로 표지를 읽고, 없으면 화면이 기본 표지를 쓴다. */
    val hasCover: Boolean = false,
    /** summary 상세만 true. 기본 GET·공개 상세는 null이라 빠진다(#1038). */
    @JsonInclude(JsonInclude.Include.NON_NULL) val episodesLite: Boolean? = null,
)
