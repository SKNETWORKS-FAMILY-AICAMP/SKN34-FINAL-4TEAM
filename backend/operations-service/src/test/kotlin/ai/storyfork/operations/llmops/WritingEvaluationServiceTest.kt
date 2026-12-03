package ai.storyfork.operations.llmops

import ai.storyfork.operations._common.client.AiClient
import ai.storyfork.operations.activity.service.AdminActivityService
import ai.storyfork.operations.llmops.service.WritingEvaluationService
import ai.storyfork.operations.llmops.service.dto.WritingEvaluationRequest
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.mockito.Mockito.*
import org.springframework.http.HttpStatus
import org.springframework.web.server.ResponseStatusException

/** Mocked AI client: the operations side only checks the permission and the role and relays what the AI service answers (#1029). */
class WritingEvaluationServiceTest {
    private val ai = mock(AiClient::class.java)
    private val activities = mock(AdminActivityService::class.java)
    private val operators = Operators()
    private val service = WritingEvaluationService(operators.permissions, ai, activities)

    @Test
    fun `only an operator with the llm permission reads or starts writing evaluations`() {
        for (denied in listOf(operators.jobs, operators.none, operators.stale)) {
            for (call in listOf({ service.list(denied) }, { service.detail(denied, "r1") }, { service.start(denied, WritingEvaluationRequest(null)) })) {
                assertEquals(HttpStatus.FORBIDDEN, assertThrows(ResponseStatusException::class.java) { call() }.statusCode)
            }
        }
        verifyNoInteractions(ai, activities)
    }

    @Test
    fun `runs and a run are the AI service's answer as it is`() {
        val runs = json("""{"items":[{"id":"writing-v3-20261127","status":"completed"}]}""")
        val run = json("""{"id":"writing-v3-20261127","summary":{"pipeline":{"official":56.97}}}""")
        `when`(ai.writingEvaluations()).thenReturn(runs)
        `when`(ai.writingEvaluation("writing-v3-20261127")).thenReturn(run)

        assertSame(runs, service.list(operators.llm))
        assertSame(run, service.detail(operators.llm, "writing-v3-20261127"))
    }

    @Test
    fun `a pipeline run has no role, a role run names one of the eight roles and both are logged`() {
        `when`(ai.startWritingEvaluation(null)).thenReturn("writing-pipeline-1")
        `when`(ai.startWritingEvaluation("qa")).thenReturn("writing-qa-1")

        assertEquals("writing-pipeline-1", service.start(operators.llm, WritingEvaluationRequest(null)).runId)
        assertEquals("writing-qa-1", service.start(operators.llm, WritingEvaluationRequest("qa")).runId)

        verify(activities).record(operators.llm, "WRITING_EVAL_START", "WRITING_EVAL", "writing-pipeline-1", "pipeline")
        verify(activities).record(operators.llm, "WRITING_EVAL_START", "WRITING_EVAL", "writing-qa-1", "qa")
    }

    @Test
    fun `an unknown role is a 400 before the AI service is asked`() {
        assertThrows(IllegalArgumentException::class.java) { service.start(operators.llm, WritingEvaluationRequest("novelist")) }
        verifyNoInteractions(ai, activities)
    }

    @Test
    fun `a run of the same target that is still going keeps the AI service's 409 and is not logged`() {
        `when`(ai.startWritingEvaluation("qa")).thenThrow(ResponseStatusException(HttpStatus.CONFLICT))

        assertEquals(HttpStatus.CONFLICT, assertThrows(ResponseStatusException::class.java) { service.start(operators.llm, WritingEvaluationRequest("qa")) }.statusCode)
        verifyNoInteractions(activities)
    }
}
