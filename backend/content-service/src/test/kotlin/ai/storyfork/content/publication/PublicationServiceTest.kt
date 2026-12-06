package ai.storyfork.content.publication

import ai.storyfork.content._common.exception.ContentFailure
import ai.storyfork.content.episode.entity.*
import ai.storyfork.content.episode.repository.*
import ai.storyfork.content.episode.service.EpisodeService
import ai.storyfork.content.episode.service.dto.*
import ai.storyfork.content.episode_version.entity.EpisodeVersionEntity
import ai.storyfork.content.episode_version.repository.EpisodeVersionRepository
import ai.storyfork.content.publication.entity.*
import ai.storyfork.content.publication.repository.*
import ai.storyfork.content.preprocessing.service.PreprocessingService
import ai.storyfork.content.publication.service.PublicationService
import ai.storyfork.content.publication.service.dto.*
import ai.storyfork.content.work.entity.WorkEntity
import ai.storyfork.content.work.repository.*
import ai.storyfork.content.work.service.WorkAccessService
import ai.storyfork.content.work.service.dto.WorkAccessResult
import jakarta.persistence.EntityManager
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.extension.ExtendWith
import org.mockito.InjectMocks
import org.mockito.Mock
import org.mockito.Mockito.*
import org.mockito.junit.jupiter.MockitoExtension
import org.springframework.transaction.support.TransactionSynchronizationManager
import java.util.Optional

@ExtendWith(MockitoExtension::class)
class PublicationServiceTest {
    @Mock lateinit var access: WorkAccessService
    @Mock lateinit var episodeService: EpisodeService
    @Mock lateinit var episodes: EpisodeRepository
    @Mock lateinit var current: EpisodeCurrentRepository
    @Mock lateinit var versions: EpisodeVersionRepository
    @Mock lateinit var events: PublicationEventRepository
    @Mock lateinit var visibility: WorkPublicationHistoryRepository
    @Mock lateinit var rights: WorkRightsDeclarationRepository
    @Mock lateinit var drafts: EpisodeDraftRepository
    @Mock lateinit var works: WorkRepository
    @Mock lateinit var policies: ForkPolicyHistoryRepository
    @Mock lateinit var selectedPolicyEpisodes: ForkPolicyEpisodeRepository
    @Mock lateinit var em: EntityManager
    @Mock lateinit var interests: ai.storyfork.content.interest.service.WorkInterestService
    @Mock lateinit var preprocessing: PreprocessingService
    @InjectMocks lateinit var service: PublicationService

    private val work=WorkAccessResult("w","owner","제목","",4,"world","public",true,true,null)
    private val version=EpisodeVersionEntity(id="ev",episodeId="e",contentVersionId="v",title="제목",content="본문",isSaved=true)
    private fun prepare(status: String, inherited: Boolean=false) {
        `when`(access.own("w","owner")).thenReturn(work)
        `when`(episodeService.read("w","owner",2)).thenReturn(EpisodeResponse(2,DraftResponse("제목","초안",4),emptyList(),if(status=="published") "v" else null,inherited,null,publicationStatus=status))
    }
    private fun history(action: String) {
        `when`(episodes.findAllByWorkIdOrderBySequence("w")).thenReturn(listOf(EpisodeEntity(id="e",workId="w",sequence=2)))
        `when`(versions.findAllByEpisodeIdInOrderByCreatedAtAscIdAsc(setOf("e"))).thenReturn(listOf(version))
        `when`(events.findAllByEpisodeVersionIdInOrderByOccurredAtAscIdAsc(setOf("ev"))).thenReturn(listOf(PublicationEventEntity(id="old",episodeVersionId="ev",action=action,outcome="applied")))
    }
    private fun writable() {
        `when`(episodes.findByWorkIdAndSequence("w",2)).thenReturn(EpisodeEntity(id="e",workId="w",sequence=2))
        `when`(versions.findByEpisodeIdAndContentVersionId("e","v")).thenReturn(version)
        `when`(works.findById("w")).thenReturn(Optional.of(WorkEntity(id="w",revision=4)))
        `when`(drafts.findById("e")).thenReturn(Optional.of(EpisodeDraftEntity(episodeId="e",editRevision=4)))
    }
    private fun savedAction() = mockingDetails(events).invocations.single {it.method.name=="saveAndFlush"}.getArgument<PublicationEventEntity>(0)

    @Test fun `suspend appends an event without rewriting stored versions`() {
        prepare("published");writable()
        service.visibility("w","owner",2,PublicationVisibilityRequest(4,false))
        assertEquals("unpublish",savedAction().action)
        assertEquals("ev",savedAction().episodeVersionId)
        verifyNoInteractions(rights,visibility,interests,preprocessing)
        verify(versions,never()).save(any(EpisodeVersionEntity::class.java))
    }
    @Test fun `republish restores suspended version and rechecks rights`() {
        prepare("suspended");history("unpublish");writable()
        service.visibility("w","owner",2,PublicationVisibilityRequest(4,true,true))
        assertEquals("republish",savedAction().action)
        verifyNoInteractions(interests,preprocessing)
        assertEquals("ev",savedAction().episodeVersionId)
        verify(episodeService).requireImageReferences("w",2,"본문")
    }
    @Test fun `stale inherited draft and repeated transitions do not write`() {
        for ((status,inherited,request) in listOf(
            Triple("published",false,PublicationVisibilityRequest(3,false)),
            Triple("published",true,PublicationVisibilityRequest(4,false)),
            Triple("draft",false,PublicationVisibilityRequest(4,true,true)),
            Triple("suspended",false,PublicationVisibilityRequest(4,false)),
            Triple("published",false,PublicationVisibilityRequest(4,true,true)),
            Triple("suspended",false,PublicationVisibilityRequest(4,true,false)))) {
            prepare(status,inherited)
            assertThrows(ContentFailure::class.java) {service.visibility("w","owner",2,request)}
        }
        verifyNoInteractions(events,versions,works)
    }
    @Test fun `unauthorized user cannot change visibility`() {
        `when`(access.own("w","other")).thenThrow(ContentFailure(404,"없음"))
        assertThrows(ContentFailure::class.java) {service.visibility("w","other",2,PublicationVisibilityRequest(4,false))}
        verifyNoInteractions(events,versions,episodeService)
    }
    @Test fun `history includes transitions and excludes failed events`() {
        history("publish")
        `when`(events.findAllByEpisodeVersionIdInOrderByOccurredAtAscIdAsc(setOf("ev"))).thenReturn(
            listOf("publish","replace","unpublish","republish").map {PublicationEventEntity(episodeVersionId="ev",action=it,outcome="applied")}+
            PublicationEventEntity(episodeVersionId="ev",action="replace",outcome="failed"))
        assertEquals(listOf("publish","replace","unpublish","republish"),service.history("w").items.map {it.action})
    }
    @Test fun `next episode never reuses a suspended number`() {
        `when`(current.findAllByWorkIdOrderBySequence("w")).thenReturn(listOf(
            EpisodeCurrentEntity(id="1",sequence=1,publishedVersionId="v1",publicationStatus="published"),
            EpisodeCurrentEntity(id="2",sequence=2,publicationStatus="suspended"),
            EpisodeCurrentEntity(id="3",sequence=3,publicationStatus="draft")))
        assertEquals(3,service.nextEpisodeNumber("w"))
    }
    @Test fun `published episodes keep the restricted rows and mark them so readers can drop them`() {
        `when`(current.findAllByWorkIdOrderBySequence("w")).thenReturn(listOf(
            EpisodeCurrentEntity(id="e1",sequence=1,publishedVersionId="ev1"),
            EpisodeCurrentEntity(id="e2",sequence=2,publishedVersionId="ev2",restricted=true)))
        `when`(versions.findAllById(listOf("ev1","ev2"))).thenReturn(listOf(
            EpisodeVersionEntity(id="ev1",episodeId="e1",contentVersionId="v1",title="1화",content="본문1"),
            EpisodeVersionEntity(id="ev2",episodeId="e2",contentVersionId="v2",title="2화",content="본문2")))
        val items=service.publishedEpisodes("w").items
        assertEquals(listOf(1,2),items.map {it.number})
        assertEquals(listOf(false,true),items.map {it.restricted})
    }
    @Test fun `published episodes of many works are read in one batch and equal the one-by-one read`() {
        val a1=EpisodeCurrentEntity(id="a1",workId="a",sequence=1,publishedVersionId="va1")
        val a2=EpisodeCurrentEntity(id="a2",workId="a",sequence=2,publishedVersionId="va2",restricted=true)
        val b1=EpisodeCurrentEntity(id="b1",workId="b",sequence=1,publishedVersionId="vb1",inherited=true,restricted=true)
        val b2=EpisodeCurrentEntity(id="b2",workId="b",sequence=2) // 발행 버전이 없는 초안 회차
        `when`(current.findAllByWorkIdInOrderBySequence(listOf("a","b","empty"))).thenReturn(listOf(a1,b1,a2,b2))
        `when`(current.findAllByWorkIdOrderBySequence("a")).thenReturn(listOf(a1,a2))
        `when`(current.findAllByWorkIdOrderBySequence("b")).thenReturn(listOf(b1,b2))
        `when`(current.findAllByWorkIdOrderBySequence("empty")).thenReturn(emptyList())
        val versionRows=listOf(
            EpisodeVersionEntity(id="va1",episodeId="a1",contentVersionId="ca1",title="1화",content="본문 a1"),
            EpisodeVersionEntity(id="va2",episodeId="a2",contentVersionId="ca2",title="2화",content="본문 a2"),
            EpisodeVersionEntity(id="vb1",episodeId="b1",contentVersionId="cb1",title="1화",content="제한 본문"))
        `when`(versions.findAllById(org.mockito.ArgumentMatchers.anyIterable<String>())).thenAnswer {call ->
            val ids=(call.arguments[0] as Iterable<*>).toSet()
            versionRows.filter {it.id in ids}
        }

        val batch=service.publishedEpisodes(listOf("a","b","empty"))

        assertEquals(listOf("a","b","empty"),batch.keys.toList())
        assertEquals(listOf("a","b","empty").associateWith {service.publishedEpisodes(it).items},batch)
        // 제한된 상속 회차의 본문은 단건 읽기처럼 비워 두고, 발행 버전이 없는 회차와 회차 없는 작품은 목록에 없다.
        assertEquals(listOf(""),batch.getValue("b").map {it.body})
        assertEquals(emptyList<PublishedEpisodeResponse>(),batch.getValue("empty"))
        verify(current,times(1)).findAllByWorkIdInOrderBySequence(listOf("a","b","empty"))
    }

    @Test fun `a restricted episode before the fork basis is hidden from the fork owner but not the original author`() {
        val original=EpisodeCurrentEntity(id="origin",sequence=1,publishedVersionId="origin-version",restricted=true)
        val inherited=EpisodeCurrentEntity(id="copy",sequence=1,publishedVersionId="copy-version",inherited=true,restricted=true)
        val basis=EpisodeCurrentEntity(id="basis",sequence=2,publishedVersionId="basis-version",inherited=true)
        `when`(current.findAllByWorkIdOrderBySequence("original")).thenReturn(listOf(original))
        `when`(current.findAllByWorkIdOrderBySequence("fork")).thenReturn(listOf(inherited,basis))
        `when`(versions.findAllById(listOf("origin-version"))).thenReturn(listOf(EpisodeVersionEntity(id="origin-version",title="1화",content="제한 본문")))
        `when`(versions.findAllById(listOf("copy-version","basis-version"))).thenReturn(listOf(
            EpisodeVersionEntity(id="copy-version",title="1화",content="제한 본문"),
            EpisodeVersionEntity(id="basis-version",title="2화",content="기준 본문")))
        assertEquals("제한 본문",service.publishedEpisodes("original").items.single().body)
        val fork=service.publishedEpisodes("fork").items
        assertEquals(listOf("", "기준 본문"),fork.map { it.body })
        assertEquals(listOf("1화", "2화"),fork.map { it.title })
    }
    @Test fun `restricted work cannot be republished`() {
        prepare("suspended")
        `when`(access.own("w","owner")).thenReturn(work.copy(restricted=true))
        assertEquals(403,assertThrows(ContentFailure::class.java) {service.visibility("w","owner",2,PublicationVisibilityRequest(4,true,true))}.status)
        verifyNoInteractions(events,versions,works)
    }
    /** 공개를 중단해 비공개로 돌아온 Fork다. 원작의 Fork 공개 허용은 [sourceAllows]다. */
    private fun stoppedFork(sourceAllows: Boolean) {
        val source=ai.storyfork.content.fork.service.dto.SourceResponse("src","원작",1,1,"분기")
        `when`(access.own("w","owner")).thenReturn(work.copy(visibility="private",source=source))
        `when`(access.get("src")).thenReturn(WorkAccessResult("src","author","원작","",0,"world","public",true,sourceAllows,null))
    }
    @Test fun `stopped Fork cannot be republished after the source revokes Fork publication`() {
        prepare("suspended");stoppedFork(false)
        assertEquals(403,assertThrows(ContentFailure::class.java) {service.visibility("w","owner",2,PublicationVisibilityRequest(4,true,true))}.status)
        verifyNoInteractions(events,versions,works)
    }
    @Test fun `stopped Fork becomes public again while the source still allows Fork publication`() {
        prepare("suspended");history("unpublish");writable();stoppedFork(true)
        `when`(visibility.findFirstByWorkIdOrderByRevisionNoDesc("w")).thenReturn(WorkPublicationHistoryEntity(workId="w",revisionNo=2,visibility="private"))
        service.visibility("w","owner",2,PublicationVisibilityRequest(4,true,true))
        val reopened=mockingDetails(visibility).invocations.single {it.method.name=="save"}.getArgument<WorkPublicationHistoryEntity>(0)
        assertEquals("public",reopened.visibility)
        assertEquals(3,reopened.revisionNo)
    }
    @Test fun `visibility change advances revision even when the draft was deleted`() {
        prepare("published");writable()
        val row=EpisodeEntity(id="e",workId="w",sequence=2,draftRevisionFloor=4)
        `when`(episodes.findByWorkIdAndSequence("w",2)).thenReturn(row)
        `when`(drafts.findById("e")).thenReturn(Optional.empty())
        service.visibility("w","owner",2,PublicationVisibilityRequest(4,false))
        assertEquals(5,row.draftRevisionFloor)
    }

    private fun replacePublished(previous: String) {
        prepare("published");writable()
        val saved=ai.storyfork.content.episode_version.service.dto.VersionResponse("v","제목","본문",1,2,"2026-11-01T00:00:00Z")
        `when`(episodeService.read("w","owner",2)).thenReturn(EpisodeResponse(2,DraftResponse("제목","초안",4),listOf(saved),previous,false,null))
        `when`(current.findAllByWorkIdOrderBySequence("w")).thenReturn(listOf(EpisodeCurrentEntity(id="e",sequence=2,publishedVersionId=previous)))
    }
    @Test fun `replacing a published version requests a world update only after commit`() {
        replacePublished("previous")
        TransactionSynchronizationManager.initSynchronization()
        try {
            service.publishEpisode("w","owner",2,PublishRequest(4,true,versionId="v"))
            assertEquals("replace",savedAction().action)
            verifyNoInteractions(interests,preprocessing)
            TransactionSynchronizationManager.getSynchronizations().forEach { it.afterCommit() }
        } finally { TransactionSynchronizationManager.clear() }
        verify(preprocessing).startUpdate("w","owner","ev",allowInitial=false)
        verifyNoMoreInteractions(preprocessing)
    }
    @Test fun `saving the same published version does not request another world update`() {
        replacePublished("v")
        service.publishEpisode("w","owner",2,PublishRequest(4,true,versionId="v"))
        assertEquals("replace",savedAction().action)
        verifyNoInteractions(interests,preprocessing)
    }
    @Test fun `republishing a suspended episode through the publish api requests a world update only after commit`() {
        prepare("suspended");writable()
        val saved=ai.storyfork.content.episode_version.service.dto.VersionResponse("v","제목","본문",1,2,"2026-11-01T00:00:00Z")
        `when`(episodeService.read("w","owner",2)).thenReturn(EpisodeResponse(2,DraftResponse("제목","초안",4),listOf(saved),null,false,null,publicationStatus="suspended"))
        `when`(current.findAllByWorkIdOrderBySequence("w")).thenReturn(listOf(EpisodeCurrentEntity(id="e",sequence=2,publicationStatus="suspended")))
        TransactionSynchronizationManager.initSynchronization()
        try {
            service.publishEpisode("w","owner",2,PublishRequest(4,true,versionId="v"))
            assertEquals("republish",savedAction().action)
            verifyNoInteractions(interests,preprocessing)
            TransactionSynchronizationManager.getSynchronizations().forEach { it.afterCommit() }
        } finally { TransactionSynchronizationManager.clear() }
        verify(preprocessing).startUpdate("w","owner","ev",allowInitial=false)
        verifyNoMoreInteractions(preprocessing)
    }

    // ---- 첫 발행이 커밋된 뒤 발행 회차로 세계관 초안을 업데이트하는 작업을 접수한다(2026-11-22) ----

    /** 앞 회차 1은 이미 발행됐고 회차 2의 저장 버전 v를 지금 처음 발행한다. */
    private fun firstPublish() {
        writable()
        val saved=ai.storyfork.content.episode_version.service.dto.VersionResponse("v","제목","본문",1,2,"2026-11-01T00:00:00Z")
        `when`(access.own("w","owner")).thenReturn(work)
        `when`(episodeService.read("w","owner",2)).thenReturn(EpisodeResponse(2,DraftResponse("제목","초안",4),listOf(saved),null,false,null,publicationStatus="draft"))
        `when`(current.findAllByWorkIdOrderBySequence("w")).thenReturn(listOf(EpisodeCurrentEntity(id="e1",sequence=1,publishedVersionId="v1")))
    }
    private fun publishFirst()=service.publishEpisode("w","owner",2,PublishRequest(4,true,versionId="v"))

    @Test fun `a first publish asks for the world update once and only after the transaction commits`() {
        firstPublish()
        TransactionSynchronizationManager.initSynchronization()
        try {
            publishFirst()
            assertEquals("publish",savedAction().action)
            verifyNoInteractions(preprocessing)
            TransactionSynchronizationManager.getSynchronizations().forEach { it.afterCommit() }
        } finally { TransactionSynchronizationManager.clear() }
        verify(preprocessing).startUpdate("w","owner","ev")
        verifyNoMoreInteractions(preprocessing)
    }
    @Test fun `outside a transaction the first publish asks right away and a failed request never breaks the publish`() {
        firstPublish()
        `when`(preprocessing.startUpdate("w","owner","ev")).thenThrow(IllegalStateException("원고 본문이 든 문구"))
        publishFirst()
        verify(preprocessing).startUpdate("w","owner","ev")
        assertEquals("publish",savedAction().action)
    }

}
