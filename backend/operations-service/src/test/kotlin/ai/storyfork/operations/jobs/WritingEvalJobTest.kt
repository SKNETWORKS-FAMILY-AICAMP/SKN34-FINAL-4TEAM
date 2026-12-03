package ai.storyfork.operations.jobs

import ai.storyfork.operations.jobs.service.JobOutcome
import ai.storyfork.operations.jobs.service.WritingEvalJob
import ai.storyfork.operations.llmops.service.WritingEvaluationService
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.mockito.Mockito.*

/** The scheduled writing evaluation (#1029) only asks the AI service to start; the result is the Langfuse run its target names. */
class WritingEvalJobTest {
    private val evaluations = mock(WritingEvaluationService::class.java)
    private val job = WritingEvalJob(evaluations)

    @Test
    fun `the kind is writing_eval and a schedule without a role runs the whole pipeline`() {
        `when`(evaluations.startScheduled(null)).thenReturn("writing-pipeline-1")

        assertEquals("writing_eval", job.kind)
        assertEquals(JobOutcome(targetId = "writing-pipeline-1"), job.run(emptyMap()))
        assertEquals(JobOutcome(targetId = "writing-pipeline-1"), job.run(mapOf("role" to " ")))
    }

    @Test
    fun `a schedule with a role runs that role`() {
        `when`(evaluations.startScheduled("rating")).thenReturn("writing-rating-1")

        assertEquals(JobOutcome(targetId = "writing-rating-1"), job.run(mapOf("role" to "rating")))
    }
}
