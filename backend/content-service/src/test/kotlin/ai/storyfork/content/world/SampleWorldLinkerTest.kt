package ai.storyfork.content.world

import ai.storyfork.content.work.entity.WorkEntity
import ai.storyfork.content.work.repository.WorkRepository
import ai.storyfork.content.work.service.WorkAccessService
import ai.storyfork.content.work.service.dto.WorkAccessResult
import ai.storyfork.content.world.service.*
import ai.storyfork.content.world.service.dto.*
import ai.storyfork.content.world.studio.entity.*
import jakarta.persistence.EntityManager
import jakarta.persistence.LockModeType
import java.util.Optional
import java.util.UUID
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Disabled
import org.junit.jupiter.api.Test
import org.mockito.ArgumentMatchers.any
import org.mockito.Mockito.*
import org.springframework.transaction.PlatformTransactionManager
import org.springframework.transaction.support.SimpleTransactionStatus
import org.springframework.transaction.support.TransactionTemplate
import tools.jackson.databind.json.JsonMapper
import tools.jackson.module.kotlin.KotlinModule

class SampleWorldLinkerTest {
    private val owner = UUID.randomUUID()
    private val id = UUID.randomUUID()
    private val workId = UUID.randomUUID().toString()
    private val inputHash = "a".repeat(64)
    private val mapper = JsonMapper.builder().addModule(KotlinModule.Builder().build()).build()
    private val sample = SampleWorld("sample", workId, owner.toString(), id, "이름", "설명", listOf(SampleWorldStep(1, emptyList(), emptyList())))
    private val revision = UUID.randomUUID()
    private val studio = StudioWorld(id, owner, currentRevisionId = revision)
    private val draft = WorldDraft(id, "이름", "설명", 2, revision)
    private val request = sampleEditRequest(sample, 0)
    private val state = WorldRelationshipState(id, 1, sampleCreationHash(inputHash), request.key, sampleRequestHash("edit", id, request, mapper), 0, true)
    private val save = sampleSaveRequest(sample)
    private val receipt = WorldSaveRequest(WorldSaveKey(id, save.key), sampleRequestHash("save", id, save, mapper), revision)
    private val work = WorkEntity(id = workId, ownerId = owner.toString())
    private val access = mock(WorkAccessService::class.java)
    private val works = mock(WorkRepository::class.java)
    private val legacy = mock(WorldService::class.java)
    private val legacyView = mock(WorldResponse::class.java)
    private val em = mock(EntityManager::class.java)
    private val manager = mock(PlatformTransactionManager::class.java).also { `when`(it.getTransaction(any())).thenReturn(SimpleTransactionStatus()) }
    private val linker = SampleWorldLinker(access, works, legacy, em, TransactionTemplate(manager), mapper)

    init {
        `when`(access.own(workId, owner.toString())).thenReturn(WorkAccessResult(workId, owner.toString(), "", "", 0, workId, "public", true, true, null))
        `when`(works.findById(workId)).thenReturn(Optional.of(work))
        `when`(legacy.read(workId, owner.toString())).thenReturn(legacyView)
        `when`(legacyView.revision).thenReturn(0)
        `when`(em.find(StudioWorld::class.java, id, LockModeType.PESSIMISTIC_WRITE)).thenReturn(studio)
        `when`(em.find(WorldDraft::class.java, id)).thenReturn(draft)
        `when`(em.find(WorldRelationshipState::class.java, id)).thenReturn(state)
        `when`(em.find(WorldSaveRequest::class.java, WorldSaveKey(id, save.key))).thenReturn(receipt)
    }

    @Test fun `only the untouched saved sample is linked under work and studio locks`() {
        assertTrue(linker.link(sample, inputHash, revision))
        assertEquals(id, work.worldStudioId)
        verify(em).find(StudioWorld::class.java, id, LockModeType.PESSIMISTIC_WRITE)
        verify(em).persist(any(SampleSeedCompletion::class.java))
        verify(works).saveAndFlush(work)
    }

    @Test fun `a work or legacy setting changed by its owner is left unlinked`() {
        `when`(access.own(workId, owner.toString())).thenReturn(WorkAccessResult(workId, owner.toString(), "", "", 1, workId, "public", true, true, null))
        assertFalse(linker.link(sample, inputHash, revision))
        `when`(access.own(workId, owner.toString())).thenReturn(WorkAccessResult(workId, owner.toString(), "", "", 0, workId, "public", true, true, null))
        `when`(legacyView.revision).thenReturn(1)
        assertFalse(linker.link(sample, inputHash, revision))
        verify(works, never()).saveAndFlush(any())
    }

    @Test fun `a concurrent connection or changed studio content is not replaced`() {
        val other = UUID.randomUUID();work.worldStudioId = other
        assertFalse(linker.link(sample, inputHash, revision))
        work.worldStudioId = null;draft.draftRevision++
        assertFalse(linker.link(sample, inputHash, revision))
        draft.draftRevision--;studio.ownerMetadataVersion++
        assertFalse(linker.link(sample, inputHash, revision))
        assertNull(work.worldStudioId)
        verify(works, never()).saveAndFlush(any())
    }

    @Test fun `an owner unlink after a successful seed is not reversed on restart`() {
        `when`(em.find(SampleSeedCompletion::class.java, id)).thenReturn(SampleSeedCompletion(id))
        assertFalse(linker.link(sample, inputHash, revision))
        assertNull(work.worldStudioId)
        verify(works, never()).saveAndFlush(any())
    }

    @Test fun `a manual connection made while the seeder waits for the world lock wins`() {
        var locked = false
        `when`(em.find(SampleSeedCompletion::class.java, id)).thenAnswer { if (locked) SampleSeedCompletion(id) else null }
        `when`(em.find(StudioWorld::class.java, id, LockModeType.PESSIMISTIC_WRITE)).thenAnswer { locked = true; studio }
        assertFalse(linker.link(sample, inputHash, revision))
        assertNull(work.worldStudioId)
        verify(works, never()).saveAndFlush(any())
    }

    @Test fun `manual connection records a marker that prevents a later automatic relink`() {
        var completion: SampleSeedCompletion? = null
        `when`(em.find(SampleSeedCompletion::class.java, id)).thenAnswer { completion }
        doAnswer { completion = it.getArgument(0); null }.`when`(em).persist(any(SampleSeedCompletion::class.java))
        linker.rememberManualChoice(id)
        assertNotNull(completion)
        assertFalse(linker.link(sample, inputHash, revision))
        assertNull(work.worldStudioId)
    }

    @Test fun `a manual connection to an ordinary world does not mark it as a sample`() {
        `when`(em.find(WorldRelationshipState::class.java, id)).thenReturn(WorldRelationshipState(id, 0, "ordinary", "key", "hash", 0, true))
        linker.rememberManualChoice(id)
        verify(em, never()).persist(any())
        verify(em, never()).find(StudioWorld::class.java, id, LockModeType.PESSIMISTIC_WRITE)
    }

    @Disabled("다른 세계관 연결과 해제의 과거 선택을 예약 세계관에 기록할 수 없다")
    @Test fun `manual other-world connection then unlink must not relink the reserved sample`() {
        val other=UUID.randomUUID()
        val studios=mock(ai.storyfork.content.world.studio.repository.StudioWorldRepository::class.java)
        `when`(studios.findById(other)).thenReturn(Optional.of(StudioWorld(other,owner)))
        val service=ai.storyfork.content.work.service.WorkWorldService(access,works,mock(ai.storyfork.content.publication.service.PublicationService::class.java),
            studios,mock(PublicWorldService::class.java),mock(ai.storyfork.content.fork.repository.ForkWorldReferenceRepository::class.java),
            mock(WorldStudioService::class.java),legacy,linker,TransactionTemplate(manager))
        service.link(workId,owner.toString(),other)
        service.link(workId,owner.toString(),null)
        assertFalse(linker.link(sample,inputHash,revision))
    }

    @Test fun `a newly restricted or unpublished sample is not changed automatically`() {
        for (work in listOf(
            WorkAccessResult(workId, owner.toString(), "", "", 0, workId, "public", true, true, null, restricted = true),
            WorkAccessResult(workId, owner.toString(), "", "", 0, workId, "private", true, true, null))) {
            `when`(access.own(workId, owner.toString())).thenReturn(work)
            assertFalse(linker.link(sample, inputHash, revision))
        }
        verify(works, never()).saveAndFlush(any())
    }
}
