package ai.storyfork.content.world

import ai.storyfork.content._common.exception.ContentFailure
import ai.storyfork.content._common.config.ContentPersistenceConfig
import ai.storyfork.content.work.service.WorkWorldService
import ai.storyfork.content.world.domain.WorldConflict
import ai.storyfork.content.world.domain.requireCardMetadata
import ai.storyfork.content.world.domain.requireRelationshipMetadata
import ai.storyfork.content.world.service.SampleWorld
import ai.storyfork.content.world.service.SampleWorldSeeder
import ai.storyfork.content.world.service.SampleWorldLinker
import ai.storyfork.content.world.service.SampleSeedPosition
import ai.storyfork.content.world.service.WorldStudioService
import ai.storyfork.content.world.service.dto.CreateWorldRequest
import ai.storyfork.content.world.service.dto.EditWorldDraftRequest
import ai.storyfork.content.world.service.dto.SaveWorldRequest
import ai.storyfork.content.world.service.dto.WorldDraftResponse
import ai.storyfork.content.world.service.dto.WorldRevisionResponse
import java.util.UUID
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.mockito.Mockito.mock
import org.mockito.Mockito.verifyNoInteractions
import org.springframework.beans.factory.annotation.Value
import tools.jackson.databind.json.JsonMapper
import tools.jackson.module.kotlin.KotlinModule

/**
 * 샘플 작품의 세계관 연결(2026-11-27). sample-worlds.json은 infrastructure/sample-data/sample_worlds.py가 CSV·시연 세계관에서 렌더한다.
 * 시더는 서버와 같은 개정 규칙(만들 때 0, 편집·저장마다 +1, 기대 개정이 어긋나면 충돌)만 지키는 작은 모의 저장소로 확인한다.
 */
class SampleWorldSeederTest {
    @Test fun `new sample linking is enabled by default`() {
        val property = SampleWorldSeeder::class.java.declaredConstructors.flatMap { it.parameterAnnotations.toList() }
            .flatMap { it.toList() }.filterIsInstance<Value>().single().value
        assertEquals("\${app.worldstudio.sample-world-link-enabled:true}", property)
    }
    @Test fun `sample reservation is enabled by default as well`() {
        val property = ContentPersistenceConfig::class.java.declaredMethods.single { it.name == "contentEntityManagerFactory" }
            .parameterAnnotations.flatMap { it.toList() }.filterIsInstance<Value>().single().value
        assertEquals("\${app.worldstudio.sample-world-link-enabled:true}", property)
    }
    private val mapper = JsonMapper.builder().addModule(KotlinModule.Builder().build()).build()
    private val worlds = SampleWorldSeeder(mock(WorldStudioService::class.java), mock(WorkWorldService::class.java), mock(SampleWorldLinker::class.java), mapper, true).load()
    private fun world(slug: String) = worlds.single { it.slug == slug }

    private class Fake(val worlds: List<SampleWorld>) {
        val calls = mutableListOf<String>()
        val revisions = mutableMapOf<UUID, Long>()
        val saved = mutableMapOf<UUID, UUID>()
        val linked = mutableMapOf<String, UUID?>()
        val created = mutableListOf<CreateWorldRequest>()
        val reserved = worlds.map { it.worldId }.toMutableSet()
        val started = mutableSetOf<UUID>()
        val modified = mutableSetOf<UUID>()
        val claimed = mutableSetOf<UUID>()
        val pending = mutableSetOf<UUID>()
        val missingWorks = mutableSetOf<String>()
        var failCreate: UUID? = null
        var failEditAt: Long? = null
        var failSave = false
        var failLink = false
        var concurrentLink: UUID? = null
        private val ownerOf = worlds.associate { it.worldId to UUID.fromString(it.ownerId) }

        private fun draft(world: UUID) = WorldDraftResponse(world, revisions.getValue(world), saved[world], null, "", "", emptyList(), emptyList())
        private fun owned(world: UUID, subject: Any?) = check(ownerOf[world] == subject) { "소유자가 아닌 호출" }

        val studio: WorldStudioService = mock(WorldStudioService::class.java) { call ->
            val args = call.arguments
            when {
                call.method.name.startsWith("resumeSample") -> {
                    val sample = args[0] as SampleWorld;val id = sample.worldId
                    if (id !in reserved || id in modified || (id in revisions && id !in started) || (id in claimed && id !in pending)) null else {
                        if (id !in revisions) {
                            calls += "create";created += CreateWorldRequest(sample.name, sample.description, id)
                            if (id == failCreate) throw IllegalStateException("관계 저장소 장애")
                            revisions[id] = 0;started += id
                        }
                        val completed = saved[id]
                        SampleSeedPosition(if (completed == null) revisions.getValue(id).toInt() else sample.steps.size, completed, id in pending, id in claimed)
                    }
                }
                call.method.name.startsWith("editSample") -> {
                    val sample = args[0] as SampleWorld;val world = sample.worldId;val index = args[2] as Int
                    owned(world, UUID.fromString(sample.ownerId));calls += "edit:$index"
                    if (world in claimed && world !in pending) throw WorldConflict()
                    if (index.toLong() != revisions.getValue(world)) throw WorldConflict()
                    if (index.toLong() == failEditAt) throw IllegalStateException("edit failed")
                    revisions[world] = index.toLong() + 1;pending.remove(world)
                    draft(world)
                }
                call.method.name.startsWith("saveSample") -> {
                    val sample = args[0] as SampleWorld;val world = sample.worldId;val expected = sample.steps.size.toLong()
                    owned(world, UUID.fromString(sample.ownerId));calls += "save:$expected"
                    if (expected != revisions.getValue(world)) throw WorldConflict()
                    if (failSave) throw IllegalStateException("save failed")
                    revisions[world] = expected + 1;saved[world] = UUID.randomUUID()
                    WorldRevisionResponse(world, saved.getValue(world), 1, "", "", null, null, emptyList(), null)
                }
                else -> throw AssertionError(call.method.name)
            }
        }

        val links: WorkWorldService = mock(WorkWorldService::class.java) { call ->
            val args = call.arguments;val work = args[0] as String
            when {
                call.method.name == "linkedWorldId" -> {
                    if (work in missingWorks || worlds.none { it.workId == work && it.ownerId == args[1] }) throw ContentFailure(404, "작품을 찾을 수 없어요.")
                    linked[work]
                }
                else -> throw AssertionError(call.method.name)
            }
        }

        val linker: SampleWorldLinker = mock(SampleWorldLinker::class.java) { call ->
            val sample = call.arguments[0] as SampleWorld
            calls += "link"
            if (failLink) throw IllegalStateException("link failed")
            if (concurrentLink != null) linked[sample.workId] = concurrentLink
            if (linked[sample.workId] != null) false else { linked[sample.workId] = sample.worldId; true }
        }

        fun seeder(enabled: Boolean = true) = SampleWorldSeeder(studio, links, linker, JsonMapper.builder().addModule(KotlinModule.Builder().build()).build(), enabled)
    }

    @Test fun `resource holds all eleven sample works with the cards and relations rendered from the sample data`() {
        assertEquals(listOf("guunmong", "starlight", "postman", "hong", "gate", "crown", "cloud", "pardon", "seal", "reply", "postif"), worlds.map { it.slug })
        assertEquals(listOf(1, 5, 1, 1, 1, 1, 1, 1, 1, 1, 1), worlds.map { it.steps.size })
        assertEquals(listOf(36, 44, 17, 10, 29, 28, 26, 29, 20, 14, 14), worlds.map { w -> w.steps.sumOf { it.cards.size } })
        assertEquals(listOf(2, 36, 0, 0, 2, 1, 0, 2, 1, 0, 0), worlds.map { w -> w.steps.sumOf { it.relationships.size } })
        assertEquals(UUID.fromString("e29824ed-c503-55a7-ac48-721c125f1299"), world("starlight").worldId)  // seed.py와 같은 세계관
    }

    @Test fun `every card and relation passes the draft contract and each step fits one edit request`() {
        worlds.forEach { w ->
            w.steps.forEachIndexed { index, step ->
                step.cards.forEach(::requireCardMetadata);step.relationships.forEach(::requireRelationshipMetadata)
                val request = EditWorldDraftRequest(index.toLong(), w.name, w.description, step.cards, step.relationships, "k", episode = step.episode, relationshipEpisodes = step.relationshipEpisodes)
                assertTrue(mapper.writeValueAsBytes(request).size <= 2_000_000, w.slug)
                assertTrue(step.cards.size <= 1000 && step.cards.all { it.title.isNotBlank() && it.body.isNotBlank() && it.body.length <= 3000 }, w.slug)
                assertTrue(step.relationshipEpisodes.keys.all { id -> step.relationships.any { it.id == id } } && step.relationshipEpisodes.values.all { it >= 1 }, w.slug)
            }
            assertTrue(w.name.isNotBlank() && w.name.length <= 100, w.slug)
        }
    }

    @Test fun `a fresh sample work gets its world created as the owner then every step applied in order saved once and linked`() {
        val starlight = world("starlight");val fake = Fake(worlds)
        fake.seeder().link(starlight)
        assertEquals(listOf("create", "edit:0", "edit:1", "edit:2", "edit:3", "edit:4", "save:5", "link"), fake.calls)
        assertEquals(listOf(CreateWorldRequest(starlight.name, starlight.description, starlight.worldId)), fake.created)
        assertEquals(starlight.worldId, fake.linked[starlight.workId])
        val guunmong = world("guunmong");fake.calls.clear()
        fake.seeder().link(guunmong)
        assertEquals(listOf("create", "edit:0", "save:1", "link"), fake.calls)
    }

    @Test fun `a work that already has a world is left alone whichever world it is`() {
        val starlight = world("starlight")
        for (existing in listOf(starlight.worldId, UUID.randomUUID())) {
            val fake = Fake(worlds);fake.linked[starlight.workId] = existing
            fake.started += starlight.worldId;fake.revisions[starlight.worldId] = 0
            fake.seeder().link(starlight)
            assertEquals(emptyList<String>(), fake.calls)
            assertEquals(existing, fake.linked[starlight.workId])
        }
    }

    @Test fun `an existing database with no fresh sample reservation is not changed`() {
        val fake = Fake(worlds);fake.reserved.clear()
        fake.seeder().seed()
        assertEquals(emptyList<String>(), fake.calls)
        assertTrue(fake.linked.isEmpty())
    }

    @Test fun `the three fresh forkable originals get their sample worlds with seeding enabled`() {
        val fake = Fake(worlds)
        fake.seeder().seed()
        for (slug in listOf("guunmong", "starlight", "postman")) {
            val sample = world(slug)
            assertEquals(sample.worldId, fake.linked[sample.workId])
        }
    }

    @Test fun `a previously saved unlinked world is not relinked on restart`() {
        val postman = world("postman");val fake = Fake(worlds)
        fake.revisions[postman.worldId] = 2;fake.saved[postman.worldId] = UUID.randomUUID()
        fake.seeder().link(postman)
        assertEquals(emptyList<String>(), fake.calls)
        assertNull(fake.linked[postman.workId])
    }

    @Test fun `an interrupted sample edit resumes without repeating completed steps`() {
        val starlight = world("starlight");val fake = Fake(worlds)
        fake.failEditAt = 2
        assertThrows(IllegalStateException::class.java) { fake.seeder().link(starlight) }
        fake.failEditAt = null;fake.calls.clear()
        fake.seeder().link(starlight)
        assertEquals(listOf("edit:2", "edit:3", "edit:4", "save:5", "link"), fake.calls)
        assertEquals(starlight.worldId, fake.linked[starlight.workId])
    }

    @Test fun `manual link or unlink resumes only an already pending sample edit`() {
        val sample = world("starlight")
        for (linked in listOf(sample.worldId, UUID.randomUUID(), null)) {
            val fake = Fake(worlds)
            fake.started += sample.worldId;fake.revisions[sample.worldId] = 2
            fake.claimed += sample.worldId;fake.pending += sample.worldId;fake.linked[sample.workId] = linked
            fake.seeder().link(sample)
            assertEquals(listOf("edit:2"),fake.calls)
            assertEquals(linked,fake.linked[sample.workId])
            fake.calls.clear();fake.seeder().link(sample)
            assertEquals(emptyList<String>(),fake.calls)
        }
    }

    @Test fun `an interrupted sample save resumes without reediting`() {
        val starlight = world("starlight");val fake = Fake(worlds)
        fake.failSave = true
        assertThrows(IllegalStateException::class.java) { fake.seeder().link(starlight) }
        fake.failSave = false;fake.calls.clear()
        fake.seeder().link(starlight)
        assertEquals(listOf("save:5", "link"), fake.calls)
        assertEquals(starlight.worldId, fake.linked[starlight.workId])
    }

    @Test fun `a sample saved by this seeder is linked after a transient link failure`() {
        val starlight = world("starlight");val fake = Fake(worlds)
        fake.failLink = true
        assertThrows(IllegalStateException::class.java) { fake.seeder().link(starlight) }
        fake.failLink = false;fake.calls.clear()
        fake.seeder().link(starlight)
        assertEquals(listOf("link"), fake.calls)
        assertEquals(starlight.worldId, fake.linked[starlight.workId])
    }

    @Test fun `a user edit after an interruption prevents automatic recovery`() {
        val starlight = world("starlight");val fake = Fake(worlds)
        fake.failEditAt = 2
        assertThrows(IllegalStateException::class.java) { fake.seeder().link(starlight) }
        fake.failEditAt = null;fake.modified += starlight.worldId;fake.calls.clear()
        fake.seeder().link(starlight)
        assertEquals(emptyList<String>(), fake.calls)
        assertNull(fake.linked[starlight.workId])
    }

    @Test fun `an existing incomplete world is not changed automatically`() {
        val starlight = world("starlight");val fake = Fake(worlds)
        fake.revisions[starlight.worldId] = 2
        fake.seeder().link(starlight)
        assertEquals(emptyList<String>(), fake.calls)
        val steps = Fake(worlds);steps.revisions[starlight.worldId] = 4  // 모든 단계는 끝났고 저장만 남았다
        steps.seeder().link(starlight)
        assertEquals(emptyList<String>(), steps.calls)
    }

    @Test fun `a draft with edits the seeder never made is not saved or linked`() {
        val starlight = world("starlight");val fake = Fake(worlds)
        fake.revisions[starlight.worldId] = 6
        fake.seeder().link(starlight)
        assertEquals(emptyList<String>(), fake.calls)
        assertNull(fake.linked[starlight.workId])
    }

    @Test fun `a world linked during seeding is not overwritten`() {
        val starlight = world("starlight");val fake = Fake(worlds)
        val other = UUID.randomUUID();fake.concurrentLink = other
        fake.seeder().link(starlight)
        assertEquals(other, fake.linked[starlight.workId])
    }

    @Test fun `a missing work or another owner is skipped but any other failure is raised`() {
        val starlight = world("starlight")
        val missing = Fake(emptyList());missing.seeder().link(starlight)
        assertEquals(emptyList<String>(), missing.calls)
        val fake = Fake(worlds);fake.failCreate = starlight.worldId
        assertThrows(IllegalStateException::class.java) { fake.seeder().link(starlight) }
    }

    @Test fun `a deleted work lets only its already pending sample edit finish`() {
        val sample=world("starlight");val fake=Fake(worlds)
        fake.started += sample.worldId;fake.revisions[sample.worldId] = 2
        fake.pending += sample.worldId;fake.missingWorks += sample.workId
        fake.seeder().link(sample)
        assertEquals(listOf("edit:2"),fake.calls)
        fake.calls.clear();fake.seeder().link(sample)
        assertTrue(fake.calls.isEmpty())
    }

    @Test fun `one failing world does not stop the others and the next start finishes it`() {
        val fake = Fake(worlds);fake.failCreate = world("guunmong").worldId
        fake.seeder().seed()
        assertEquals(worlds.filterNot { it.slug == "guunmong" }.map { it.workId }.toSet(), fake.linked.keys)
        fake.failCreate = null;fake.calls.clear()
        fake.seeder().seed()
        assertEquals(worlds.map { it.workId }.toSet(), fake.linked.keys)
        assertEquals(listOf("create", "edit:0", "save:1", "link"), fake.calls)  // 이미 연결된 둘은 건드리지 않는다
    }

    @Test fun `the flag turns the seeding off`() {
        val fake = Fake(worlds);fake.seeder(enabled = false).seed()
        assertEquals(emptyList<String>(), fake.calls)
        verifyNoInteractions(fake.studio, fake.links, fake.linker)
    }
}
