package ai.storyfork.operations.llmops.service

import ai.storyfork.operations._common.client.AiClient
import ai.storyfork.operations.activity.service.AdminActivityService
import ai.storyfork.operations.llmops.service.dto.WritingEvaluationRequest
import ai.storyfork.operations.llmops.service.dto.WritingEvaluationStartedResponse
import ai.storyfork.operations.member.repository.AdminPermissionRepository
import ai.storyfork.operations.member.repository.requirePermission
import ai.storyfork.operations.security.OperationsMember
import org.springframework.stereotype.Service
import tools.jackson.databind.JsonNode

private const val LLM = "llm"

/** The eight writing AI roles the evaluation scores (docs/evaluation/writing-v3.md). */
private val ROLES = setOf("guard", "main", "qa", "review", "world", "editing", "research", "rating")

/**
 * Writing AI v3 evaluation (#1029): the AI service runs, aggregates and records it in Langfuse; operations checks the permission and the role and relays
 * the answers unchanged, so the formula lives in one place (the AI evaluation path).
 */
@Service
class WritingEvaluationService(
    private val permissions: AdminPermissionRepository,
    private val ai: AiClient,
    private val activities: AdminActivityService,
) {
    fun list(member: OperationsMember): JsonNode {
        permissions.requirePermission(member, LLM)
        return ai.writingEvaluations()
    }

    fun detail(member: OperationsMember, runId: String): JsonNode {
        permissions.requirePermission(member, LLM)
        return ai.writingEvaluation(runId)
    }

    fun start(member: OperationsMember, request: WritingEvaluationRequest): WritingEvaluationStartedResponse {
        permissions.requirePermission(member, LLM)
        val runId = startScheduled(request.role)
        activities.record(member, "WRITING_EVAL_START", "WRITING_EVAL", runId, request.role ?: "pipeline")
        return WritingEvaluationStartedResponse(runId)
    }

    /** The start without a member, for the scheduled job: a blank role is the whole pipeline, an unknown one is a 400 before the AI service is asked. */
    fun startScheduled(role: String?): String {
        val target = role?.trim()?.takeIf { it.isNotEmpty() }
        require(target == null || target in ROLES) { "Unknown role." }
        return ai.startWritingEvaluation(target)
    }
}
