package ai.storyfork.content.world

import ai.storyfork.content.world.service.*
import ai.storyfork.content.world.service.dto.*
import ai.storyfork.content.world.studio.entity.*
import java.util.UUID
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import tools.jackson.databind.json.JsonMapper
import tools.jackson.module.kotlin.KotlinModule

class SampleSeedRulesTest {
    private val owner = UUID.randomUUID()
    private val id = UUID.randomUUID()
    private val inputHash = "a".repeat(64)
    private val mapper = JsonMapper.builder().addModule(KotlinModule.Builder().build()).build()
    private val sample = SampleWorld("sample", UUID.randomUUID().toString(), owner.toString(), id, "이름", "설명",
        listOf(SampleWorldStep(1, emptyList(), emptyList())))
    private val world = StudioWorld(id, owner)
    private val draft = WorldDraft(id, "이름", "설명")
    private fun state() = WorldRelationshipState(id, 0, sampleCreationHash(inputHash), sampleCreateKey(id), sampleCreationHash(inputHash), -1, true)
    private fun inspect(state: WorldRelationshipState, receipt: WorldSaveRequest? = null) =
        samplePosition(sample, inputHash, world, draft, state, receipt, mapper)

    @Test fun `matching reserved sample can start while a different input and user changes cannot`() {
        val state = state()
        assertEquals(SampleSeedPosition(0, null), inspect(state))
        draft.name = "작가 편집"
        assertNull(inspect(state))
        draft.name = sample.name
        world.ownerMetadataVersion = 1
        assertNull(inspect(state))
        world.ownerMetadataVersion = 0
        assertNull(samplePosition(sample, "b".repeat(64), world, draft, state, null, mapper))
    }

    @Test fun `only an exact pending request or exact completed step can resume`() {
        val state = state()
        val request = sampleEditRequest(sample, 0)
        state.requestKey = request.key;state.requestHash = sampleRequestHash("edit", id, request, mapper)
        state.expectedDraftRevision = 0;state.completed = false
        assertEquals(SampleSeedPosition(0, null), inspect(state))
        state.requestHash = "changed"
        assertNull(inspect(state))
        state.requestHash = sampleRequestHash("edit", id, request, mapper)
        state.completed = true;state.graphVersion = 1;draft.draftRevision = 1
        assertEquals(SampleSeedPosition(1, null), inspect(state))
        state.requestKey = "user-edit"
        assertNull(inspect(state))
    }

    @Test fun `only the exact saved revision with the seeder receipt can be linked`() {
        val state = state();val request = sampleEditRequest(sample, 0)
        state.requestKey = request.key;state.requestHash = sampleRequestHash("edit", id, request, mapper)
        state.expectedDraftRevision = 0;state.graphVersion = 1;draft.draftRevision = 2
        val revision = UUID.randomUUID();world.currentRevisionId = revision;draft.baseWorldRevisionId = revision
        val save = sampleSaveRequest(sample)
        val receipt = WorldSaveRequest(WorldSaveKey(id, save.key), sampleRequestHash("save", id, save, mapper), revision)
        assertEquals(SampleSeedPosition(1, revision), inspect(state, receipt))
        assertNull(inspect(state, null))
        world.currentRevisionId = UUID.randomUUID()
        assertNull(inspect(state, receipt))
    }
}
