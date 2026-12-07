package ai.storyfork.content.work

import ai.storyfork.content._common.exception.ContentExceptionHandler
import ai.storyfork.content._common.exception.ContentFailure
import ai.storyfork.content.work.controller.WorkWorldController
import ai.storyfork.content.work.service.WorkWorldService
import ai.storyfork.content.work.service.dto.WorkWorldLinkRequest
import ai.storyfork.content.work.service.dto.WorkWorldLinkResponse
import ai.storyfork.content.world.controller.WorldStudioController
import ai.storyfork.content.world.controller.WorldStudioExceptionHandler
import ai.storyfork.content.world.domain.RepublishedMemoryReview
import ai.storyfork.content.world.domain.memoryReviews
import ai.storyfork.content.world.domain.withMemoryReviews
import ai.storyfork.content.world.service.ManuscriptBuildSnapshot
import ai.storyfork.content.world.service.WorldCoverService
import ai.storyfork.content.world.service.WorldStudioService
import ai.storyfork.content.world.service.dto.CardPayload
import ai.storyfork.content.world.service.dto.CreateWorldRequest
import ai.storyfork.content.world.service.dto.EditWorldDraftRequest
import ai.storyfork.content.world.service.dto.InheritedWorldResponse
import ai.storyfork.content.world.service.dto.ReaderWorldCardListResponse
import ai.storyfork.content.world.service.dto.WorldDraftResponse
import ai.storyfork.content.world.service.dto.WorldStudioSummaryResponse
import java.security.Principal
import java.util.UUID
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.mockito.Mockito.*
import org.springframework.core.annotation.AnnotatedElementUtils
import org.springframework.web.bind.annotation.GetMapping
import org.springframework.http.HttpStatus
import org.springframework.web.bind.annotation.PostMapping
import org.springframework.web.bind.annotation.PutMapping
import org.springframework.web.bind.annotation.RequestMapping
import org.springframework.web.bind.annotation.ResponseStatus
import org.springframework.web.bind.annotation.RestControllerAdvice

/** 세계관-소설 연결(DEC-46)의 HTTP 조립: 연결·독자 위키 경로와, 세계관 소유자 응답에 연결된 작품을 붙이는 일이다. 서비스는 대역이다. */
class WorkWorldControllerTest {
    private val links = mock(WorkWorldService::class.java)
    private val studio = mock(WorldStudioService::class.java)
    private val manuscripts = mock(ManuscriptBuildSnapshot::class.java)
    private val works = WorkWorldController(links)
    private val studios = WorldStudioController(studio, mock(WorldCoverService::class.java), links, mock(ai.storyfork.content.world.service.WorldCardImageService::class.java),
        manuscripts)
    private val owner = UUID.randomUUID()
    private val principal = Principal { owner.toString() }
    private val world = UUID.randomUUID()
    private fun draft(id: UUID = world, revision: Long = 1) = WorldDraftResponse(id, revision, null, null, "세계관", "", emptyList(), emptyList())

    @Test fun `link and unlink hand the signed-in member and the body's world to the service, and reader cards pass upto as sent`() {
        `when`(links.link("work", owner.toString(), world)).thenReturn(WorkWorldLinkResponse("work", world))
        `when`(links.link("work", owner.toString(), null)).thenReturn(WorkWorldLinkResponse("work", null))
        val cards = ReaderWorldCardListResponse("work", world, 3)
        `when`(links.readerCardList("work", "3")).thenReturn(cards)

        assertEquals(WorkWorldLinkResponse("work", world), works.link("work", principal, WorkWorldLinkRequest(world)))
        assertEquals(WorkWorldLinkResponse("work", null), works.link("work", principal, WorkWorldLinkRequest()))
        assertSame(cards, works.readerCards("work", "3"))
    }

    @Test fun `conditional sample linking fails if another world was linked`() {
        `when`(links.linkIfUnlinked("work", owner.toString(), world)).thenReturn(true, false)
        val request = WorkWorldLinkRequest(world, onlyIfUnlinked = true)
        assertEquals(WorkWorldLinkResponse("work", world), works.link("work", principal, request))
        val conflict = assertThrows(ContentFailure::class.java) { works.link("work", principal, request) }
        assertEquals(409, conflict.status)
        assertEquals("WORLD_LINK_CHANGED", conflict.code)
        verify(links, never()).link("work", owner.toString(), world)
    }

    @Test fun `the inherited world is read for the signed-in member with upto as sent`() {
        val inherited = InheritedWorldResponse("fork", world, 2)
        `when`(links.inheritedWorld("fork", owner.toString(), "2")).thenReturn(inherited)

        assertSame(inherited, works.inheritedWorld("fork", principal, "2"))
    }

    @Test fun `routes are the contract paths in the package the content error handler covers`() {
        fun method(name: String) = WorkWorldController::class.java.methods.first { it.name == name }
        assertEquals(listOf("/api/v1"), AnnotatedElementUtils.findMergedAnnotation(WorkWorldController::class.java, RequestMapping::class.java)!!.value.toList())
        assertEquals(listOf("/works/{id}/world-studio"), AnnotatedElementUtils.findMergedAnnotation(method("link"), PutMapping::class.java)!!.value.toList())
        assertEquals(listOf("/public/works/{id}/world-cards"), AnnotatedElementUtils.findMergedAnnotation(method("readerCards"), GetMapping::class.java)!!.value.toList())
        assertEquals(listOf("/works/{id}/inherited-world"), AnnotatedElementUtils.findMergedAnnotation(method("inheritedWorld"), GetMapping::class.java)!!.value.toList())
        // 404·409(WORLD_ALREADY_LINKED)·422가 500이 아니라 {detail, code} JSON으로 나가려면 이 패키지여야 한다.
        assertTrue(WorkWorldController::class.java.packageName in AnnotatedElementUtils.findMergedAnnotation(ContentExceptionHandler::class.java, RestControllerAdvice::class.java)!!.basePackages)
    }

    @Test fun `the owner's world list tells which work each world is linked to with one lookup`() {
        val unlinked = UUID.randomUUID()
        `when`(studio.list(owner)).thenReturn(listOf(
            WorldStudioSummaryResponse(world, "연결한 세계관", "", 2, "current"), WorldStudioSummaryResponse(unlinked, "연결 없는 세계관", "", 0, "current")))
        `when`(links.linkedWorkIds(listOf(world, unlinked))).thenReturn(mapOf(world to "work"))

        val listed = studios.list(principal)

        assertEquals(listOf("work", null), listed.map { it.linkedWorkId })
        assertEquals(listOf("연결한 세계관", "연결 없는 세계관"), listed.map { it.name })
        verify(links, times(1)).linkedWorkIds(listOf(world, unlinked))
    }

    @Test fun `every draft response of the owner carries the linked work, also right after a save`() {
        val create = CreateWorldRequest("세계관", "", world)
        val edit = EditWorldDraftRequest(1, "세계관", "", key = "save")
        `when`(studio.create(owner, create)).thenReturn(draft(revision = 0))
        `when`(studio.draft(world, owner, null, true)).thenReturn(draft())
        `when`(studio.edit(world, owner, edit)).thenReturn(draft(revision = 2))
        `when`(links.linkedWorkIds(listOf(world))).thenReturn(mapOf(world to "work"))

        assertEquals(draft(revision = 0).copy(linkedWorkId = "work"), studios.create(principal, create))
        assertEquals(draft().copy(linkedWorkId = "work"), studios.read(world, principal))
        assertEquals(draft(revision = 2).copy(linkedWorkId = "work"), studios.edit(world, principal, edit))

        // 연결이 없는 세계관은 null이다.
        val other = UUID.randomUUID()
        `when`(studio.draft(other, owner, null, true)).thenReturn(draft(other))
        assertNull(studios.read(other, principal).linkedWorkId)
    }
    @Test fun `owner draft only exposes unsettled memory candidates from the linked work's current published versions`() {
        val current=RepublishedMemoryReview("v2","새 기억")
        val card=CardPayload(UUID.randomUUID(),"길동","본문","character","basic").withMemoryReviews(mapOf(
            2 to current,3 to RepublishedMemoryReview("old-v3","이전 발행본"),4 to RepublishedMemoryReview("v4","",settled=true),
        ))
        `when`(studio.draft(world,owner,null,true)).thenReturn(draft().copy(cards=listOf(card)))
        `when`(links.linkedWorkIds(listOf(world))).thenReturn(mapOf(world to "work"))
        `when`(manuscripts.publishedVersionIds("work")).thenReturn(mapOf(2 to "v2",3 to "new-v3",4 to "v4"))

        assertEquals(mapOf(2 to current),studios.read(world,principal).cards.single().memoryReviews())
        `when`(links.linkedWorkIds(listOf(world))).thenReturn(emptyMap())
        assertTrue(studios.read(world,principal).cards.single().memoryReviews().isEmpty())
    }

    @Test fun `the owner reads a draft as of an episode and a malformed episode is an input error that never reaches the service`() {
        `when`(studio.draft(world, owner, 3, true)).thenReturn(draft())
        `when`(links.linkedWorkIds(listOf(world))).thenReturn(mapOf(world to "work"))

        assertEquals(draft().copy(linkedWorkId = "work"), studios.read(world, principal, "3"))
        verify(studio).draft(world, owner, 3, true)
        for (bad in listOf("0", "-2", "abc", "1.5", "")) assertThrows(IllegalArgumentException::class.java, { studios.read(world, principal, bad) }, bad)
        verifyNoMoreInteractions(studio)
    }

    @Test fun `detaching hands the signed-in member to the service and answers the new world`() {
        val detached = WorkWorldLinkResponse("fork", world)
        `when`(links.detachInheritedWorld("fork", owner.toString())).thenReturn(detached)

        assertSame(detached, works.detachInheritedWorld("fork", principal))
    }

    @Test fun `the detach route is a 201 POST`() {
        val method = WorkWorldController::class.java.methods.first { it.name == "detachInheritedWorld" }
        assertEquals(listOf("/works/{id}/inherited-world/detach"), AnnotatedElementUtils.findMergedAnnotation(method, PostMapping::class.java)!!.value.toList())
        assertEquals(HttpStatus.CREATED, AnnotatedElementUtils.findMergedAnnotation(method, ResponseStatus::class.java)!!.code)
    }

    @Test fun `the world studio error handler does not apply to this controller so the existing endpoints answer as before`() {
        // 처리기를 이 컨트롤러 전체에 씌우면 기존 연결·독자 위키·이어받기의 DB 오류(500→503)·UUID 경로 오류(400→422) 응답이 바뀐다. 독립 경로가 WorldStudio 실패를 직접 옮긴다.
        val advice = AnnotatedElementUtils.findMergedAnnotation(WorldStudioExceptionHandler::class.java, RestControllerAdvice::class.java)!!
        assertFalse(WorkWorldController::class in advice.assignableTypes)
        // 선택 기준이 assignableTypes뿐이라는 확인이다(패키지·애노테이션 기준이 생기면 이 컨트롤러가 그 안에 들 수 있다).
        assertEquals(0, advice.basePackages.size + advice.basePackageClasses.size + advice.annotations.size)
    }
}
