package ai.storyfork.content.world.service

import ai.storyfork.content._common.exception.ContentFailure
import ai.storyfork.content.attachment.client.AttachmentStorageClient
import ai.storyfork.content.attachment.helper.CoverThumbnail
import ai.storyfork.content.attachment.repository.ContentImageRepository
import ai.storyfork.content.auth.service.CoreNicknameService
import ai.storyfork.content.auth.service.WITHDRAWN_MEMBER_NAME
import ai.storyfork.content.publication.service.PublicationService
import ai.storyfork.content.search.service.SearchCandidates
import ai.storyfork.content.work.repository.WorkRepository
import ai.storyfork.content.work.service.WorkAccessService
import ai.storyfork.content.work.service.dto.WorkAccessResult
import ai.storyfork.content.world.domain.WorldStudioFailure
import ai.storyfork.content.world.domain.cardImageId
import ai.storyfork.content.world.domain.coverStorage
import ai.storyfork.content.world.domain.importSources
import ai.storyfork.content.world.domain.hideCardLinks
import ai.storyfork.content.world.domain.isGenreCode
import ai.storyfork.content.world.domain.isListed
import ai.storyfork.content.world.domain.matchesCard
import ai.storyfork.content.world.domain.matchesWorld
import ai.storyfork.content.world.domain.publicWorldPage
import ai.storyfork.content.world.domain.searchTerm
import ai.storyfork.content.world.domain.shownCardEpisode
import ai.storyfork.content.world.domain.visibleRelationships
import ai.storyfork.content.world.relationship.Neo4jRelationshipRepository
import ai.storyfork.content.world.service.dto.*
import ai.storyfork.content.world.studio.entity.*
import ai.storyfork.content.world.studio.repository.*
import java.util.UUID
import org.springframework.beans.factory.annotation.Qualifier
import org.springframework.data.domain.Page
import org.springframework.data.domain.PageImpl
import org.springframework.data.domain.PageRequest
import org.springframework.data.domain.Pageable
import org.springframework.stereotype.Service
import org.springframework.transaction.PlatformTransactionManager
import org.springframework.transaction.support.TransactionTemplate

/** 읽은 확정 버전·연결이 응답 직전에 바뀌어 있을 때 처음부터 다시 읽는 횟수의 상한이다. */
private const val STABLE_READS = 3

/**
 * 공개 세계관의 비로그인 읽기 전용 조회다. 마지막 저장 버전에서 기준 회차 이하로 공개된 카드(삭제되지 않았고 유효 공개 회차가 기준 회차 이하, [shownCardEpisode])와
 * 그 카드끼리의 기준 회차 시점 Neo4j 관계만 보여 주며 비공개·초안뿐인·없는·운영이 제한한 세계관은 모두 404로 숨긴다(연결된 소설 위키와 Fork 이어받기는 제한과 무관하다). 보일 카드가 하나도 없는 공개 세계관은 카드 없이 그대로 나온다.
 * 기준 회차(DEC-53)는 연결된 소설이 공개 작품이면 발행된 마지막 회차, 공개 작품이 아니면 0이고 연결이 없으면 없다. 연결이 없는 세계관은 카드의 공개 설정을 보지 않고 지우지 않은 카드가 모두 보이며 관계도 회차로 자르지 않고 최신 시점의 것 가운데 양 끝이 보이는 것이다.
 * 상세에는 연결된 소설이 공개 작품일 때만 그 최소 정보를 싣는다(#329).
 * 카드의 확정 버전과 연결 여부는 서로 다른 시점에 읽으므로 상세·카드 이미지·목록·검색·색인은 응답 직전에 둘을 다시 읽어 바뀌었으면 처음부터 다시 읽는다([stable]).
 * 검색(#505): [list]의 q와 [cards]는 같은 공개 기준으로 전체(색인이 켜져 있으면 [SearchCandidates]의 후보)를 읽어 메모리에서 거르고, 색인 호출은 읽기 트랜잭션 밖이다.
 * PostgreSQL은 읽기 전용 짧은 트랜잭션이고 Neo4j·Core·객체 저장소(표지)·작품(Content 트랜잭션) 호출은 그 밖이다.
 */
@Service
class PublicWorldService(
    private val worlds: StudioWorldRepository, private val revisions: WorldRevisionRepository,
    private val revisionCards: WorldRevisionCardRepository, private val cardVersions: SettingCardVersionRepository, private val images: SettingCardImageRepository,
    private val states: WorldRelationshipStateRepository, private val expandedSeeds: ExpandedSeedProgressRepository, private val graph: Neo4jRelationshipRepository,
    private val nicknames: CoreNicknameService, private val storage: AttachmentStorageClient,
    private val works: WorkRepository, private val workAccess: WorkAccessService, private val workImages: ContentImageRepository, private val publication: PublicationService,
    private val search: SearchCandidates,
    @Qualifier("worldStudioTransactionManager") manager: PlatformTransactionManager,
) {
    private val transaction = TransactionTemplate(manager).apply { isReadOnly = true }
    private fun <T : Any> tx(action: () -> T): T = transaction.execute { action() }
    private fun notFound() = ContentFailure(404, "세계관을 찾을 수 없습니다.")

    /**
     * 카드의 확정 버전(WorldStudio)과 연결 여부(Content)는 서로 다른 시점에 읽는다. 읽는 사이에 작가가 비공개 카드를 지운 새 버전을 확정하고 연결을 풀면 옛 버전의 비공개 카드가 미연결로 공개되고,
     * 읽는 도중 연결되면(작품 revision이 오르지 않는다) 숨겨야 할 카드·관계가 응답에 남는다. [read]는 읽은 것이 응답 직전([stillCurrent])에도 그대로일 때만 값을 돌려주고 아니면 null이라
     * 처음부터 [STABLE_READS]번까지 다시 읽는다. 끝내 안정되지 않으면 409다.
     */
    private fun <T : Any> stable(read: () -> T?): T {
        repeat(STABLE_READS) { read()?.let { return it } }
        throw ContentFailure(409, "공개 세계관이 바뀌는 중이라 읽지 못했어요. 잠시 뒤 다시 시도해 주세요.")
    }

    /** 읽은 세계관별 확정 현재 버전 id([revisions])와 연결된 소설이 있는지([linked])가 지금도 같은지다. 연결 변경은 작품 revision을 올리지 않아 연결 쪽을 따로 읽는다. */
    private fun stillCurrent(revisions: Map<UUID, UUID?>, linked: Map<UUID, Boolean>): Boolean {
        if (revisions.isEmpty()) return true
        val now = tx { revisions.keys.associateWith { worlds.findById(it).orElse(null)?.currentRevisionId } }
        val links = works.findAllByWorldStudioIdIn(linked.keys.toList()).mapNotNull { it.worldStudioId }.toSet()
        return now == revisions && linked.all { (world, was) -> (world in links) == was }
    }

    /**
     * 세계관 하나의 기준(DEC-53)이다: 기준 회차 [episode]와 연결된 소설이 있는지([linked])다. 연결이 없으면 카드는 공개 설정과 무관하게 모두 보이고 관계도 회차로 자르지 않고 최신으로 읽으며([relationEpisode]가 null) [episode]는 쓰이지 않는다.
     * 독자 위키·Fork 이어받기는 늘 연결된 소설 기준이다.
     */
    private class Basis(val episode: Int, val linked: Boolean = true) {
        /** 관계를 읽는 회차다. 연결된 소설이 없으면 null(최신). */
        val relationEpisode: Int? get() = episode.takeIf { linked }
    }

    /** [cards]는 확정 버전의 모든 카드 버전이다. 보일 카드는 기준 회차를 안 뒤 [shownAt]이 고른다. */
    private class Snapshot(val world: StudioWorld, val revision: WorldRevision, val cards: List<SettingCardVersion>, val state: WorldRelationshipState?)
    /** 기준 회차에 보이는 카드와 그 유효 공개 회차의 쌍이다. [shown]은 그 카드들의 id로, 본문 링크의 대상이 보이는지 가린다. */
    private class ReaderSnapshot(val cards: List<Pair<SettingCardVersion, Int>>, val state: WorldRelationshipState?, val revisionId:UUID? = null) {
        val shown = cards.map { it.first.cardId }.toSet()
    }
    private class Listing(val page: Page<StudioWorld>, val revisions: Map<UUID, WorldRevision>, val cards: Map<UUID, List<SettingCardVersion>>, val states: Map<UUID, WorldRelationshipState>)
    /** 목록 한 줄로 만들기 전의 세계관. [sources]는 보이는 카드의 출처이고, 공개 목록 기준인 것만 응답에 남긴다. */
    private class SummaryDraft(val world: StudioWorld, val revision: WorldRevision, val basis: Basis, val cardIds: Set<UUID>, val sources: List<PublicWorldImportSource>)
    /** 기준 회차에 양 끝이 보이는 관계와, 그 관계마다 기준 회차까지의 변화다(DEC-54 2단계, 저장소가 기준 회차 뒤의 변화는 담아 주지 않는다). [episodes]는 관계 id → 그 시점 관계가 시작된 회차다(Fork 독립이 쓴다). */
    private class Visible(val rows: List<RelationshipPayload>, val history: Map<UUID, List<RelationshipChange>>, val episodes: Map<UUID, Int>)
    /** q로 거른 세계관의 한 페이지와, 거르려고 전체 작가를 한 번에 조회한 닉네임이다(페이지 항목이 그대로 쓴다). */
    private class Matched(val page: Page<StudioWorld>, val names: Map<String, String>)

    /**
     * 공개이고 확정된 현재 버전이 있는 세계관만(상세와 같은 기준) 최근 공개순으로 돌려준다. genre가 없거나 비어 있으면 전체다. 값 오류는 422다.
     * [q]가 있으면(앞뒤 공백을 자르며 공백뿐이면 없는 것과 같다) 확정 버전의 이름·설명이나 작가 닉네임에 대소문자 무시로 들어 있는 세계관만 거른 뒤 페이지를 자르고 total도 거른 수다(#505).
     */
    fun list(genre: String?, q: String?, page: String?, size: String?): PublicWorldPageResponse = list(genre, q, page, size, true)

    fun publicList(genre: String?, q: String?, page: String?, size: String?): PublicWorldListResponse {
        val result = list(genre, q, page, size, false)
        return PublicWorldListResponse(result.items.map { PublicWorldListItem(it.id, it.name, it.description, it.genre, it.authorNickname, it.cardCount, it.publishedAt, it.hasCover, it.importedFrom) }, result.page, result.size, result.total)
    }

    private fun list(genre: String?, q: String?, page: String?, size: String?, withRelations: Boolean): PublicWorldPageResponse {
        val code = genre?.takeIf { it.isNotBlank() }?.also { if (!isGenreCode(it)) throw ContentFailure(422, "genre 값을 확인해 주세요.") }
        val request = publicWorldPage(page, size)
        return stable { readList(code, q, request, withRelations) }
    }

    /** [list]의 읽기 한 번이다. 읽는 동안 세계관의 확정 버전이나 연결이 바뀌었으면 null이다. */
    private fun readList(code: String?, q: String?, request: PageRequest, withRelations: Boolean): PublicWorldPageResponse? {
        // q가 있으면 공개 세계관 전체(색인이 켜져 있으면 그 후보)에서 거른 한 페이지다. 페이지의 카드·관계 수는 아래에서 그 한 페이지만 센다. q가 없으면 쿼리가 페이지를 자른다.
        val matched = searchTerm(q)?.let { matchingWorlds(code, it, request) }
        val found = tx {
            val worldPage = matched?.page ?: if (code == null) worlds.listed(request) else worlds.listedByGenre(code, request)
            if (worldPage.content.isEmpty()) Listing(worldPage, emptyMap(), emptyMap(), emptyMap())
            else {
                val revisionIds = worldPage.content.mapNotNull { it.currentRevisionId }
                Listing(worldPage, revisions.findAllById(revisionIds).filter { it.sealed }.associateBy { it.id },
                    revisionCards.cardVersionsOf(revisionIds).groupBy({ it[0] as UUID }, { it[1] as SettingCardVersion }),
                    states.findAllById(worldPage.content.map { it.id }).associateBy { it.worldId })
            }
        }
        // 확정(sealed)되지 않은 현재 버전은 상세처럼 숨긴다(FK는 버전의 존재·소속만 보장한다).
        // ponytail: total은 쿼리 기준이라 이때 items보다 클 수 있다. currentRevisionId는 확정 뒤에만 정해져 지금은 생기지 않으며, 생기면 목록 쿼리에 sealed 조건을 둔다.
        val shown = found.page.content.filter { it.currentRevisionId in found.revisions }
        val names = matched?.names ?: authors(shown.map { it.ownerSubject.toString() }.distinct())
        // 기준 회차는 페이지 전체에 쿼리 둘로 센다. ponytail: Neo4j는 세계관마다 한 번씩 읽는다(한 쪽 최대 100번). 느려지면 한 쿼리로 묶는 배치 조회를 둔다.
        val bases = basisEpisodes(shown.map { it.id })
        val drafts = shown.map { world ->
            val revision = found.revisions.getValue(requireNotNull(world.currentRevisionId))
            // 카드·관계 수는 상세와 같은 기준 회차의 같은 카드 집합이다(DEC-53). 출처도 그 카드만 센다.
            val basis = bases.getValue(world.id)
            val visible = shownAt(found.cards[revision.id].orEmpty(), basis)
            SummaryDraft(world, revision, basis, visible.map { it.first.cardId }.toSet(), importSources(world.id, visible.map { it.first.fields.semanticMetadata }))
        }
        // 페이지의 출처 id를 한 번에 읽어, 지금 공개 목록 기준인 세계관만 남긴다. 비공개 id는 내보내지 않는다(#1065).
        val listedSources = listedAmong(drafts.flatMap { it.sources }.map { it.worldId }.toSet())
        val items = drafts.map { draft ->
            PublicWorldSummaryResponse(draft.world.id, draft.revision.name, draft.revision.description, draft.world.genre, names.getValue(draft.world.ownerSubject.toString()),
                draft.cardIds.size, if (withRelations) currentRelationships(draft.world.id, found.states[draft.world.id], draft.revision.id, draft.cardIds, draft.basis.relationEpisode)?.rows?.size else null,
                draft.world.published(), draft.world.coverObjectKey != null, draft.sources.filter { it.worldId in listedSources })
        }
        if (!stillCurrent(shown.associate { it.id to it.currentRevisionId }, bases.mapValues { it.value.linked })) return null
        return PublicWorldPageResponse(items, request.pageNumber, request.pageSize, found.page.totalElements)
    }

    /**
     * 공개 세계관(목록과 같은 기준)의 설정 카드 중 **상세와 같은 기준 회차([shownAt])로 독자에게 보이는 카드**에서 제목·별칭·태그(본문 제외)에 [q]가 대소문자 무시로 들어 있는 것을
     * 세계관 최근 공개순 → 카드 제목순으로 돌려준다(#505). [q]가 없거나 공백이면 422다. 색인이 켜져 있으면 그 후보 세계관만 읽고 보이는지 판정은 같다. 작가 닉네임은 쓰지 않아 Core를 부르지 않는다.
     * ponytail: 공개 세계관 전체를 읽어 메모리에서 거른 뒤 자른다(시연 규모). 세계관·카드가 늘면 SQL 조건과 색인으로 옮긴다.
     */
    fun cards(q: String?, page: String?, size: String?): PublicWorldCardSearchResponse {
        val term = searchTerm(q) ?: throw ContentFailure(422, "q 값을 확인해 주세요.")
        val request = publicWorldPage(page, size)
        val candidates = search.cardWorlds(term) // 색인 호출은 읽기 트랜잭션 밖이다
        val (listed, shown) = listedShown { listedAll(null, candidates) }
        val hits = listed.flatMap { (world, revision) ->
            shown.getValue(world.id).filter { matchesCard(it.fields.title, it.fields.aliases, it.fields.tags, term) }
                .sortedWith(compareBy({ it.fields.title }, { it.cardId.toString() }))
                .map { PublicWorldCardSearchItem(world.id, revision.name, it.cardId, it.fields.title, it.fields.cardType, it.fields.aliases.toList(), it.fields.tags.toList(), cardImageId(it.fields.semanticMetadata)) }
        }
        return PublicWorldCardSearchResponse(hits.drop(request.offset.toInt()).take(request.pageSize), request.pageNumber, request.pageSize, hits.size.toLong())
    }

    /**
     * 검색 색인이 맞출 공개 세계관 전체와 그 세계관의 보이는 카드(상세와 같은 기준 회차)다. 작가 닉네임은 Core에서 한 번에 조회한다.
     * 목록 검색·[cards]와 같은 읽기라 색인에는 검색이 보여 줄 수 있는 것만 들어간다.
     */
    fun searchEntries(): List<PublicWorldSearchEntry> {
        val (listed, shown) = listedShown { listedAll(null, null) }
        val names = authors(listed.map { it.first.ownerSubject.toString() }.distinct())
        return listed.map { (world, revision) ->
            PublicWorldSearchEntry(world.id, revision.name, revision.description, names.getValue(world.ownerSubject.toString()),
                shown.getValue(world.id).map { PublicWorldSearchCard(it.cardId, it.fields.title, it.fields.aliases.toList(), it.fields.tags.toList()) })
        }
    }

    /**
     * 공개 세계관 전체(색인이 켜져 있으면 그 후보)에서 확정 버전의 이름·설명이나 작가 닉네임에 [term]이 들어 있는 것만 최근 공개순으로 모아 [request] 구간을 자른다. total은 거른 수다.
     * ponytail: 전체를 읽어 메모리에서 거른다(시연 규모, 작가 닉네임 조회도 전체 대상). 세계관이 늘면 SQL 조건과 색인으로 옮긴다.
     */
    private fun matchingWorlds(code: String?, term: String, request: PageRequest): Matched {
        val candidates = search.worlds(term) // 색인 호출은 읽기 트랜잭션 밖이다
        val listed = tx { listedAll(code, candidates) }
        val names = authors(listed.map { it.first.ownerSubject.toString() }.distinct())
        val hits = listed.filter { (world, revision) -> matchesWorld(revision.name, revision.description, names.getValue(world.ownerSubject.toString()), term) }.map { it.first }
        return Matched(PageImpl(hits.drop(request.offset.toInt()).take(request.pageSize), request, hits.size.toLong()), names)
    }

    /** [ids] 중 지금 공개 목록에 나오는 세계관. [listedAll]의 only 분기와 같은 조건이고 조회는 한 번이다. */
    private fun listedAmong(ids: Set<UUID>): Set<UUID> = if (ids.isEmpty()) emptySet() else tx {
        worlds.findAllById(ids).filter { it.deletedAt == null && !it.restricted && isListed(it.visibility, it.currentRevisionId) }.map { it.id }.toSet()
    }

    /**
     * 공개 세계관 전체(장르 [code]가 있으면 그 장르)를 최근 공개순으로, 확정(sealed)된 현재 버전과 함께 돌려준다. 목록 쿼리를 자르지 않고(unpaged) 읽어 공개·삭제 조건이 [list]와 같다.
     * [only]가 있으면(색인이 찾은 후보) 그 세계관만 읽고 같은 조건·순서로 거른다. 읽기 트랜잭션 안에서 부른다.
     */
    private fun listedAll(code: String?, only: Set<UUID>?): List<Pair<StudioWorld, WorldRevision>> {
        val rows = if (only == null) (if (code == null) worlds.listed(Pageable.unpaged()) else worlds.listedByGenre(code, Pageable.unpaged())).content
        else worlds.findAllById(only).filter { it.deletedAt == null && !it.restricted && isListed(it.visibility, it.currentRevisionId) && (code == null || it.genre == code) }
            .sortedWith(compareByDescending<StudioWorld> { it.publishedAt }.thenBy { it.id })
        val sealed = revisions.findAllById(rows.mapNotNull { it.currentRevisionId }).filter { it.sealed }.associateBy { it.id }
        return rows.mapNotNull { world -> sealed[world.currentRevisionId]?.let { world to it } }
    }

    /** [load]가 읽은 공개 세계관과 그 세계관마다 보이는 카드다. 읽는 동안 확정 버전·연결이 바뀌었으면 목록부터 다시 읽는다([stable]). */
    private fun listedShown(load: () -> List<Pair<StudioWorld, WorldRevision>>) = stable {
        val listed = tx(load)
        shownCards(listed)?.let { listed to it }
    }

    /**
     * [listed] 세계관마다 기준 회차(DEC-53)에 보이는 카드다([shownAt], 상세와 같은 함수). 카드는 읽기 트랜잭션에서 한 번에 읽고 기준 회차는 Content 쿼리 둘로 센다(트랜잭션 밖).
     * 읽은 확정 버전·연결이 응답 직전에 바뀌었으면 null이다.
     */
    private fun shownCards(listed: List<Pair<StudioWorld, WorldRevision>>): Map<UUID, List<SettingCardVersion>>? {
        if (listed.isEmpty()) return emptyMap()
        val rows = tx { revisionCards.cardVersionsOf(listed.map { it.second.id }) }.groupBy({ it[0] as UUID }, { it[1] as SettingCardVersion })
        val bases = basisEpisodes(listed.map { it.first.id })
        if (!stillCurrent(listed.associate { (world, revision) -> world.id to revision.id }, bases.mapValues { it.value.linked })) return null
        return listed.associate { (world, revision) -> world.id to shownAt(rows[revision.id].orEmpty(), bases.getValue(world.id)).map { it.first } }
    }

    /**
     * 공개 세계관의 마지막 저장 버전에서 기준 회차 이하로 공개된 카드와 그 카드끼리의 기준 회차 시점 관계를 돌려준다(DEC-53). 공개가 아니거나 저장 버전이 없거나 없으면 404다.
     * 이 세계관에 연결된 소설(1:1, DEC-46)은 **공개 작품일 때만** 최소 정보로 싣고, 비공개·제한·삭제 작품이거나 연결이 없으면 null이다(#329).
     */
    fun detail(id: UUID): PublicWorldResponse = stable { readDetail(id, true) }

    fun publicDetail(id: UUID): PublicWorldDetailResponse {
        val result = stable { readDetail(id, false) }
        return PublicWorldDetailResponse(result.id, result.name, result.description, result.genre, result.authorNickname, result.publishedAt, result.revisionNo, result.cards, result.hasCover, result.linkedWork)
    }

    /** [detail]의 읽기 한 번이다. 읽는 동안 세계관의 확정 버전이나 연결이 바뀌었으면 null이다. */
    private fun readDetail(id: UUID, withRelations: Boolean): PublicWorldResponse? {
        val seen = tx { snapshot(id) }
        // 연결의 정본은 작품 쪽(Content 트랜잭션)이라 WorldStudio 읽기 트랜잭션을 닫은 뒤 따로 읽는다. 소설 작가명은 세계관 작가와 같은 Core 조회 한 번에 채운다.
        val linked = linkedWork(id)
        val work = linked?.takeIf { it.publiclyVisible() }
        val basis = basisEpisode(linked)
        val cards = shownAt(seen.cards, basis).map { it.first }
        val shown = cards.map { it.cardId }.toSet()
        val owner = seen.world.ownerSubject.toString()
        val names = authors(listOfNotNull(owner, work?.ownerId).distinct())
        val relations = if (withRelations) currentRelationships(id, seen.state, seen.revision.id, shown, basis.relationEpisode, withHistory = true) else null
        if (!stillCurrent(mapOf(id to seen.revision.id), mapOf(id to basis.linked))) return null
        return PublicWorldResponse(id, seen.revision.name, seen.revision.description, seen.world.genre, names.getValue(owner), seen.world.published(), seen.revision.revisionNo,
            cards.map { PublicWorldCardResponse(it.cardId, it.fields.title, hideCardLinks(it.fields.body, shown), it.fields.cardType, it.fields.aliases.toList(), it.fields.tags.toList(), cardImageId(it.fields.semanticMetadata)) },
            // 양 끝이 보이는 카드인 관계만 남았으므로 끝점은 비어 있지 않다.
            publicRelationships(relations, shown),
            if (relations == null) "unavailable" else "current", seen.world.coverObjectKey != null,
            work?.let { PublicWorldLinkedWorkResponse(it.id, it.title, names.getValue(it.ownerId), workImages.countByWorkIdAndEpisodeNo(it.id, 0) > 0) })
    }

    fun relationships(id: UUID, card: UUID?): PublicWorldRelationshipsResponse = stable {
        val seen = tx { snapshot(id) }
        val basis = basisEpisode(linkedWork(id))
        val shown = shownAt(seen.cards, basis).map { it.first.cardId }.toSet()
        val relations = if (card != null && card !in shown) Visible(emptyList(), emptyMap(), emptyMap())
            else currentRelationships(id, seen.state, seen.revision.id, shown, basis.relationEpisode, withHistory = true, card = card)
        if (!stillCurrent(mapOf(id to seen.revision.id), mapOf(id to basis.linked))) null
        else PublicWorldRelationshipsResponse(publicRelationships(relations, shown), if (relations == null) "unavailable" else "current")
    }

    /** 공개 세계관의 표지 이미지다. 상세와 같은 기준(공개·확정 버전)이며 비공개·확정 버전 없음·표지 없음·없는 세계관은 404이고, 객체 저장소 실패는 그 상태 그대로다. `size=thumb`이면 JPEG 썸네일이다. */
    fun cover(id: UUID, size: String? = null): WorldCoverImage {
        val thumb = CoverThumbnail.requested(size)
        val world = tx { listedWorld(id).first }
        val key = world.coverObjectKey
        val type = world.coverContentType
        if (key == null || type == null) throw notFound()
        // ImageIO가 WebP를 디코드하지 못해 썸네일 대신 원본을 그대로 준다.
        if (!thumb || type == "image/webp") return WorldCoverImage(coverStorage { storage.read(key).bytes }, type)
        return WorldCoverImage(coverStorage { CoverThumbnail.read(storage, key) { storage.read(key).bytes } }, "image/jpeg")
    }

    /**
     * 연결된 소설 [workId]의 독자에게 [upto]화 기준으로 보이는 카드와 그 카드끼리의 [upto]화 시점 관계다(DEC-46·51·53). 세계관의 공개 범위와 무관하게
     * 확정된 현재 버전의 카드 중 유효 공개 회차가 [upto] 이하인 것만 고른다. 세계관이 없거나 확정 버전이 없거나 보일 카드가 없으면 빈 목록이고 Neo4j를 읽지 않는다.
     * 작품의 공개 여부와 기준 회차(발행된 회차 안)는 호출자([ai.storyfork.content.work.service.WorkWorldService])가 먼저 정한다.
     */
    fun readerCards(workId: String, worldId: UUID, upto: Int): ReaderWorldCardsResponse = readerCards(workId, worldId, upto, true)

    fun readerCardList(workId: String, worldId: UUID, upto: Int): ReaderWorldCardListResponse {
        val result = readerCards(workId, worldId, upto, false)
        return ReaderWorldCardListResponse(result.workId, result.worldId, result.upto, result.cards)
    }

    private fun readerCards(workId: String, worldId: UUID, upto: Int, withRelations: Boolean): ReaderWorldCardsResponse {
        val seen = tx { readerSnapshot(worldId, upto) }
        if (seen.cards.isEmpty()) return ReaderWorldCardsResponse(workId, worldId, upto,
            relationshipStatus=if(seen.revisionId!=null && tx { expansionPending(worldId) }) "unavailable" else "current")
        // 독자에게 보이는 기준 회차까지의 관계만 읽는다(카드와 같은 기준이라 관계 스포일러도 막힌다, DEC-51).
        val relations = if (withRelations) currentRelationships(worldId, seen.state, requireNotNull(seen.revisionId), seen.shown, upto, withHistory = true) else null
        return ReaderWorldCardsResponse(workId, worldId, upto,
            seen.cards.map { (card, from) -> ReaderWorldCardResponse(card.cardId, card.fields.title, hideCardLinks(card.fields.body, seen.shown), card.fields.cardType, card.fields.aliases.toList(), card.fields.tags.toList(), from, cardImageId(card.fields.semanticMetadata)) },
            // 양 끝이 독자에게 보이는 카드인 관계만 남았으므로 끝점은 비어 있지 않다.
            publicRelationships(relations, seen.shown),
            if (relations == null) "unavailable" else "current")
    }

    fun readerRelationships(worldId: UUID, upto: Int, card: UUID): PublicWorldRelationshipsResponse {
        val seen = tx { readerSnapshot(worldId, upto) }
        if (card !in seen.shown) return PublicWorldRelationshipsResponse()
        val relations = currentRelationships(worldId, seen.state, requireNotNull(seen.revisionId), seen.shown, upto, withHistory = true, card = card)
        return PublicWorldRelationshipsResponse(publicRelationships(relations, seen.shown), if (relations == null) "unavailable" else "current")
    }

    /**
     * Fork [workId]가 이어받는 원작 세계관 [worldId]의 카드와 관계다(읽기 전용, #365). [readerCards]와 같은 카드 집합(확정된 현재 버전의 카드 중 유효 공개 회차가 [upto] 이하, DEC-53)이고
     * 상한만 Fork 기준 회차다. 관계는 그 카드끼리의 [upto]화 시점(DEC-51) 것만 남긴다.
     * 인물 문서·카드 메타데이터·관계 본문 같은 작가용 값은 싣지 않는다. 방향·부정 여부는 관계의 뜻이라 남긴다. 작품·Fork 여부는 호출자([ai.storyfork.content.work.service.WorkWorldService])가 먼저 정한다.
     */
    fun inheritedWorld(workId: String, worldId: UUID, upto: Int): InheritedWorldResponse = readInherited(workId, worldId, upto).response

    /**
     * Fork 독립(#583)이 새 세계관으로 복사할 원본이다. [inheritedWorld]와 같은 읽기 한 번의 결과(같은 카드·관계 집합)에 출처 표시(원작 세계관 이름·읽은 확정 버전 번호·작가 닉네임)와
     * 관계가 원작에서 보이기 시작한 회차를 더한다. 이어받을 카드가 없으면 null이다. 관계가 unavailable이어도 카드는 그대로 돌려주고 거절은 호출자가 한다.
     * 작가 닉네임은 Core 조회라 이 함수만 부른다([inheritedWorld]는 부르지 않아 AI 읽기 경로가 Core 가용성에 묶이지 않는다).
     */
    fun inheritedSource(workId: String, worldId: UUID, upto: Int): InheritedSource? {
        val read = readInherited(workId, worldId, upto)
        if (read.response.cards.isEmpty()) return null
        // 읽은 확정 버전의 이름·번호와 세계관 소유자는 바뀌지 않는 값이라 같은 읽기 뒤에 따로 읽어도 어긋나지 않는다.
        val (revision, owner) = tx {
            checkNotNull(revisions.findByIdAndWorldId(requireNotNull(read.revisionId), worldId)) to checkNotNull(worlds.findById(worldId).orElse(null)).ownerSubject.toString()
        }
        return InheritedSource(read.response, revision.name, revision.revisionNo, authors(listOf(owner)).getValue(owner), read.episodes)
    }

    /** [inheritedWorld]의 읽기 한 번이다: 응답과, 그 읽기가 본 확정 버전([revisionId])·관계 시작 회차([episodes])다. */
    private class Inherited(val response: InheritedWorldResponse, val revisionId: UUID? = null, val episodes: Map<UUID, Int> = emptyMap())

    private fun readInherited(workId: String, worldId: UUID, upto: Int): Inherited {
        val seen = tx { readerSnapshot(worldId, upto) }
        if (seen.cards.isEmpty()) return Inherited(InheritedWorldResponse(workId, worldId, upto))
        val relations = currentRelationships(worldId, seen.state, requireNotNull(seen.revisionId), seen.shown, upto)
        return Inherited(InheritedWorldResponse(workId, worldId, upto,
            seen.cards.map { (card, from) ->
                CardPayload(card.cardId, card.fields.title, hideCardLinks(card.fields.body, seen.shown), card.fields.cardType, card.fields.areaCode, card.fields.classification,
                    card.fields.aliases.toList(), card.fields.tags.toList(), mapOf("revealFromEpisode" to from), "public", "active")
            },
            relations?.rows.orEmpty().map { it.copy(body = "", semanticMetadata = emptyMap()) },
            if (relations == null) "unavailable" else "current", seen.state?.graphVersion ?: 0), seen.revisionId, relations?.episodes.orEmpty())
    }

    /**
     * 공개 세계관 [id]의 설정 카드 이미지다(#401). 상세와 같은 기준(공개·확정 버전·기준 회차)이고, 상세에 보이는 카드 중 하나가 [imageId]로 가리키는 이미지일 때만 돌려준다.
     * 그 밖(비공개·확정 버전 없음·기준 회차 뒤나 작가 전용 카드·삭제 카드·초안에만 있는 참조·없는 이미지)은 404다.
     */
    fun cardImage(id: UUID, imageId: UUID): WorldCoverImage = pointedImage(id, imageId, stable {
        val seen = tx { snapshot(id) }
        val basis = basisEpisode(linkedWork(id))
        shownAt(seen.cards, basis).map { it.first }.takeIf { stillCurrent(mapOf(id to seen.revision.id), mapOf(id to basis.linked)) }
    })

    /**
     * 독자 설정 위키 카드의 이미지다(#401). [readerCards]와 같은 기준([upto]화에 보이는 카드)의 카드 중 하나가 [imageId]로 가리키는 이미지일 때만 돌려주고, 세계관·카드의 공개 범위는 보지 않는다.
     * 작품의 공개 여부와 기준 회차는 호출자([ai.storyfork.content.work.service.WorkWorldService])가 먼저 정한다.
     */
    fun readerCardImage(worldId: UUID, upto: Int, imageId: UUID) = pointedImage(worldId, imageId, tx { readerSnapshot(worldId, upto).cards }.map { it.first })

    /** 보이는 [cards] 중 하나가 가리키는, 이 세계관이 올린 이미지다. 그 밖은 404이고 객체 저장소 실패는 그 상태 그대로다. */
    private fun pointedImage(worldId: UUID, imageId: UUID, cards: List<SettingCardVersion>): WorldCoverImage {
        if (cards.none { cardImageId(it.fields.semanticMetadata) == imageId }) throw notFound()
        val image = tx { images.findById(imageId).orElse(null)?.takeIf { it.worldId == worldId } ?: throw notFound() }
        return WorldCoverImage(coverStorage { storage.read(image.objectKey).bytes }, image.contentType)
    }

    /**
     * Fork의 원작 세계관 [worldId]에서 기준 회차 [upto]화에 독자에게 **안 보이는** 활성 카드의 제목이다(작가 전용이거나 유효 공개 회차가 기준 회차 뒤인 카드, [shownAt]의 여집합, DEC-53).
     * 운영의 정보 누설 비교 기준(DEC-55)이라 운영 서비스 토큰의 내부 API만 쓰고 공개 응답에는 싣지 않는다. 확정 버전이 없거나 지운 세계관이면 비어 있다. 제목순·중복 없음이다.
     */
    fun hiddenCardTitles(worldId: UUID, upto: Int): List<String> = tx {
        val cards = sealedCards(worldId)?.second.orEmpty()
        val shown = shownAt(cards, Basis(upto)).map { it.first.id }.toSet()
        cards.filter { it.fields.lifecycle == "active" && it.id !in shown }.map { it.fields.title }.distinct().sorted()
    }

    /** [upto]화 기준으로 보이는 카드(유효 공개 회차와 함께)와 관계 상태다. 확정 버전이 없거나 지운 세계관이면 비어 있다. 읽기 트랜잭션 안에서 부른다. */
    private fun readerSnapshot(worldId: UUID, upto: Int): ReaderSnapshot {
        val (revision, cards) = sealedCards(worldId) ?: return ReaderSnapshot(emptyList(), null)
        return ReaderSnapshot(shownAt(cards, Basis(upto)).sortedBy { it.first.cardId.toString() }, states.findById(worldId).orElse(null), revision.id)
    }

    /** 지우지 않은 세계관의 확정(sealed)된 현재 버전과 그 모든 카드 버전이다. 확정 버전이 없거나 지운 세계관이면 null이다. 읽기 트랜잭션 안에서 부른다. */
    private fun sealedCards(worldId: UUID): Pair<WorldRevision, List<SettingCardVersion>>? {
        val revision = worlds.findById(worldId).orElse(null)?.takeIf { it.deletedAt == null }?.currentRevisionId?.let { revisions.findByIdAndWorldId(it, worldId) }?.takeIf { it.sealed }
            ?: return null
        return revision to cardVersions.findAllById(revisionCards.findAllByIdRevisionId(revision.id).map { it.versionId })
    }

    /** [cards] 중 기준 [basis]에 보이는 카드와 그 유효 공개 회차의 쌍이다. 독자 위키·공개 세계관·가져오기·Fork 이어받기가 모두 이 한 곳을 거친다(DEC-53). */
    private fun shownAt(cards: List<SettingCardVersion>, basis: Basis) =
        cards.mapNotNull { card -> shownCardEpisode(card.fields.lifecycle, card.fields.visibility, card.fields.semanticMetadata, basis.episode, basis.linked)?.let { card to it } }

    /** 상세와 표지가 같이 쓰는 공개 기준이다: 공개이고 확정(sealed)된 현재 버전이 있고 운영이 제한하지 않은 세계관. 아니면 404다. 읽기 트랜잭션 안에서 부른다. */
    private fun listedWorld(id: UUID): Pair<StudioWorld, WorldRevision> {
        val world = worlds.findById(id).orElse(null)?.takeIf { it.deletedAt == null && !it.restricted && isListed(it.visibility, it.currentRevisionId) } ?: throw notFound()
        val revision = revisions.findByIdAndWorldId(world.currentRevisionId ?: throw notFound(), id)?.takeIf { it.sealed } ?: throw notFound()
        return world to revision
    }

    private fun snapshot(id: UUID): Snapshot {
        val (world, revision) = listedWorld(id)
        val versionIds = revisionCards.findAllByIdRevisionId(revision.id).map { it.versionId }
        val cards = cardVersions.findAllById(versionIds).sortedBy { it.cardId.toString() }
        return Snapshot(world, revision, cards, states.findById(id).orElse(null))
    }

    private fun expansionPending(worldId:UUID)=expandedSeeds.findById(worldId).orElse(null)?.completed==false

    /** 관계 본문과 회차 이력의 본문 링크도 카드 본문과 같은 함수로 치환한다([shown]은 응답에 실리는 보이는 카드). 양 끝이 보이는 카드인 관계만 남았으므로 끝점은 비어 있지 않다. */
    private fun publicRelationships(relations: Visible?, shown: Set<UUID>) = relations?.let { found ->
        found.rows.map {
            PublicWorldRelationshipResponse(it.id, it.sourceCardId!!, it.targetCardId!!, it.label, it.category, hideCardLinks(it.body, shown), it.direction, it.polarity,
                found.history[it.id].orEmpty().map { change -> change.copy(body = hideCardLinks(change.body, shown)) })
        }
    }.orEmpty()

    /**
     * Neo4j 관계 중 [episode]화 시점(null이면 최신)의 것으로 양 끝이 [cardIds](보이는 카드)에 있는 것이다. 미전환·미완료·토큰 불일치·조회 실패는 null이며 호출자가 unavailable로 알린다.
     * 회차 이력은 [withHistory]일 때만 읽는다(상세·독자 위키만 싣고 목록·Fork 이어받기는 풀지 않는다). 이력이 손상됐으면 그 읽기도 null이다.
     */
    private fun currentRelationships(worldId: UUID, state: WorldRelationshipState?, revisionId:UUID, cardIds: Set<UUID>, episode: Int? = null, withHistory: Boolean = false, card: UUID? = null): Visible? {
        if (state == null || !state.completed) return null
        val version=state.graphVersion;val key=state.requestKey;val hash=state.requestHash
        if(tx { expansionPending(worldId) }) return null
        return try {
            val stored=if (card == null) graph.read(worldId, episode) else graph.touchingWithHistory(worldId, card, episode)
            if(stored.worldId!=worldId || stored.version!=version || stored.key!=key || stored.hash!=hash) return null
            val valid=tx {
                val latest=states.findById(worldId).orElse(null)
                !expansionPending(worldId) && worlds.findById(worldId).orElse(null)?.currentRevisionId==revisionId &&
                    latest!=null && latest.completed && latest.graphVersion==version && latest.requestKey==key && latest.requestHash==hash
            }
            if(valid) Visible(visibleRelationships(stored.relationships,cardIds),if(withHistory) stored.history else emptyMap(),stored.episodes) else null
        } catch (_: WorldStudioFailure) { null }
    }

    /** 세계관 [worldId]에 연결된 소설(`work.world_studio_id`)의 접근 결과다. 연결이 없으면 null이다. 작품은 Content 트랜잭션이라 WorldStudio 읽기 트랜잭션([tx]) 밖에서 부른다. */
    private fun linkedWork(worldId: UUID): WorkAccessResult? =
        works.findAllByWorldStudioIdIn(listOf(worldId)).firstOrNull()?.let { workAccess.get(it.id) }

    /**
     * [worldIds] 각각의 기준 회차를 목록 한 페이지 전체에 쿼리 둘로 센다([basisEpisode]와 같은 값): 연결된 작품 조회 하나와 그 가운데 공개 작품의 발행된 마지막 회차(운영 제한 회차 제외) 조회 하나다.
     * 연결된 소설이 공개 작품이면 발행된 마지막 회차(없으면 0), 공개 작품이 아니면 0, 연결이 없으면 회차 기준이 없다(카드는 모두 공개, 관계는 최신)이다. 작품은 Content 트랜잭션이라 WorldStudio 읽기 트랜잭션 밖에서 부른다.
     */
    private fun basisEpisodes(worldIds: List<UUID>): Map<UUID, Basis> {
        if (worldIds.isEmpty()) return emptyMap()
        val linked = works.findAllByWorldStudioIdIn(worldIds).associate { checkNotNull(it.worldStudioId) to it.id }
        val published = if (linked.isEmpty()) emptyMap() else works.lastPublishedOfPublicWorks(linked.values.toList()).associate { it[0] as String to (it[1] as Number).toInt() }
        return worldIds.associateWith { world -> linked[world]?.let { Basis(published[it] ?: 0) } ?: Basis(1, linked = false) }
    }

    /**
     * 공개 세계관 하나의 기준 회차(DEC-53)다: 연결된 소설 [linked]가 공개 작품([WorkAccessResult.publiclyVisible])이면 발행된 마지막 회차(운영이 제한한 회차는 독자에게 없으므로 뺀다, 없으면 0), 공개 작품이 아니면(비공개·제한·삭제) 0,
     * 연결이 없으면 회차 기준이 없어 카드는 공개 설정과 무관하게 모두 보이고 관계는 최신이다. 연결된 경우의 값은 독자 위키의 기준([ai.storyfork.content.work.service.WorkWorldService])과 같다. 발행을 중단하면 마지막 발행 회차가 내려가 보이던 카드가 다시 숨는다.
     */
    private fun basisEpisode(linked: WorkAccessResult?): Basis = when {
        linked == null -> Basis(1, linked = false)
        !linked.publiclyVisible() -> Basis(0)
        else -> Basis(publication.publishedEpisodes(linked.id).items.filterNot { it.restricted }.maxOfOrNull { it.number } ?: 0)
    }

    /** 작가 표시명은 저장하지 않고 Core에서 한 번에 조회한다. Core에 없으면 탈퇴한 회원이고, 호출 실패는 대체 이름 없이 그대로 전파한다. */
    private fun authors(owners: List<String>): Map<String, String> {
        val found = nicknames.nicknames(owners)
        return owners.associateWith { found[it] ?: WITHDRAWN_MEMBER_NAME }
    }

    private fun StudioWorld.published() = requireNotNull(publishedAt) { "공개 세계관에는 공개 시각이 있다." }.toString()
}
