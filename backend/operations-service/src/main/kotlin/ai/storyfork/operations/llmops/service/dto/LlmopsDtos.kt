package ai.storyfork.operations.llmops.service.dto

import com.fasterxml.jackson.annotation.JsonInclude
import java.time.Instant
import java.util.UUID
import tools.jackson.databind.JsonNode

// Response shapes follow docs/design/operations-llmops-contract.md; an optional field the source has no value for is null.

data class TraceItem(
    val id: String, val timestamp: Instant, val feature: String, val status: String, val latencyMs: Long,
    val inputTokens: Long, val outputTokens: Long, val cost: Double, val userId: String?, val workId: String?,
)

/** One step of a trace. [parentObservationId] and the bodies (each cut to its first 8,000 characters) make the flow tree of the run. */
data class TraceObservation(
    val id: String, val name: String, val type: String, val startTime: Instant?, val endTime: Instant?, val latencyMs: Long,
    val model: String?, val inputTokens: Long?, val outputTokens: Long?, val level: String, val statusMessage: String?,
    val promptName: String?, val promptVersion: Int?,
    val parentObservationId: String?, val input: JsonNode?, val output: JsonNode?, val metadata: JsonNode?,
)

/** A [TraceItem] plus the request and answer bodies and the steps. */
data class TraceDetail(
    val id: String, val timestamp: Instant, val feature: String, val status: String, val latencyMs: Long,
    val inputTokens: Long, val outputTokens: Long, val cost: Double, val userId: String?, val workId: String?,
    val input: JsonNode?, val output: JsonNode?, val observations: List<TraceObservation>,
)

data class TracePage(val items: List<TraceItem>, val page: Int, val size: Int, val total: Long)

// The AI pipeline (docs/design/operations-ai-pipeline-contract.md, DEC-58).

/** [count], [errors] (level ERROR) and [p95LatencyMs] (null when no latency was measured) are those of the node's observations in the window. */
data class PipelineNode(
    val id: String, val label: String, val next: List<String>, val standalone: Boolean, val count: Long, val errors: Long, val p95LatencyMs: Long?, val promptNames: List<String>,
)

data class Pipeline(val nodes: List<PipelineNode>)

/** One observation of a node; input, output and metadata are each cut to their first 8,000 characters. [latencyMs] is null for one that never ended. */
data class PipelineRecord(
    val id: String, val traceId: String, val name: String, val type: String, val startTime: Instant?, val latencyMs: Long?, val level: String,
    val statusMessage: String?, val model: String?, val promptName: String?, val promptVersion: Int?,
    val input: JsonNode?, val output: JsonNode?, val metadata: JsonNode?,
)

data class PipelineRecordPage(val items: List<PipelineRecord>, val page: Int, val size: Int, val total: Long)

/** The rates and latencies are null for a row without a finished request (the latencies also without a measured one): no data, not zero. */
data class MetricRow(
    val key: String, val requests: Int, val failureRate: Double?, val timeoutRate: Double?, val p50LatencyMs: Long?, val p95LatencyMs: Long?,
    val inputTokens: Long, val outputTokens: Long, val costUser: Double, val costPlatform: Double,
)

/** The three rates are fractions 0..1, null when there is nothing to divide by (or, for the filter, no filter feature yet). */
data class Metrics(val rows: List<MetricRow>, val adoptionRate: Double?, val approvalRate: Double?, val filterRestoreRate: Double?)

data class PromptEvaluation(val runId: String, val passed: Boolean?, val createdAt: Instant)

/**
 * [createdAt] is null when Langfuse's prompt payload carries none. [model] is the model chosen for the version (its config.model, #705; null runs on the
 * AI service's environment default). [prompt] is the body, only in a prompt's detail (the list would carry every body of every version).
 * [effectiveModel] is the model the version really runs on and [modelSource] says where it comes from: 'version' is [model], 'default' is what the AI service
 * runs the prompt on when a version chooses none (#868); both are null when the AI service could not say (never a guess).
 */
data class PromptVersion(
    val version: Int, val labels: List<String>, val createdAt: Instant?, val evaluation: PromptEvaluation?, val model: String? = null, val prompt: JsonNode? = null,
    val commitMessage: String? = null, val effectiveModel: String? = null, val modelSource: String? = null,
)

/**
 * In the list [versions] are only the production and seed versions (#786: two Langfuse reads per prompt however many versions); the detail has them all.
 * [candidates] counts the versions with their own candidate label other than the production version, from the labels Langfuse lists for the prompt.
 * [evaluationDataset] is the evaluation set a version must pass to become a candidate (#787); null means no evaluation is needed.
 */
/** models: the models a new version may choose (detail only, #806). */
data class Prompt(val name: String, val versions: List<PromptVersion>, val candidates: Int = 0, val evaluationDataset: String? = null, val models: List<String>? = null)

data class PromptListResponse(val items: List<Prompt>)

/** [prompt] is a string for a text prompt and a message array for a chat prompt; [type] defaults to text. */
data class PromptCreateRequest(val prompt: JsonNode?, val type: String? = null, val config: JsonNode? = null, val commitMessage: String? = null)

data class PromptPromoteRequest(val version: Int)

/** Prices are USD per token. */
data class ModelResponse(
    val id: String, val modelName: String, val matchPattern: String, val inputPrice: Double?, val outputPrice: Double?, val unit: String,
)

data class ModelListResponse(val items: List<ModelResponse>)

data class ModelCreateRequest(val modelName: String, val matchPattern: String, val inputPrice: Double? = null, val outputPrice: Double? = null)

data class EvaluationMetric(val name: String, val score: Double, val baseline: Double?, val delta: Double?)

/**
 * One item of a run (#823): [itemId] is the evaluation set item id, [scores] its metric scores (0..1). It is failed when it errored (no scores), its pov_ok is 0 or
 * a metric is below 0.5; [error] is a fixed reason only for an item that errored. No item text.
 */
data class EvaluationItem(val itemId: String, val scores: Map<String, Double>, val failed: Boolean, val error: String? = null)

/** [runId] is the name of the Langfuse experiment (Dataset Run); [status] is running, completed or failed. [items] are only in a run's detail. */
data class Evaluation(
    val runId: String, val dataset: String, val prompt: String, val version: Int, val status: String, val passed: Boolean?,
    val createdAt: Instant, val metrics: List<EvaluationMetric>,
    @field:JsonInclude(JsonInclude.Include.NON_NULL) val items: List<EvaluationItem>? = null,
)

data class EvaluationListResponse(val items: List<Evaluation>)

data class EvaluationRequest(val dataset: String, val prompt: String, val version: Int)

/** [maxMetricCalls] is the GEPA budget (1..500, default 150 when absent). */
data class OptimizationRequest(val version: Int, val maxMetricCalls: Int? = null)

/** No role runs the whole writing pipeline (P); a role runs that role's G and S (#1029). */
data class WritingEvaluationRequest(val role: String? = null)

data class WritingEvaluationStartedResponse(val runId: String)

data class OptimizationStartedResponse(val accepted: Boolean, val prompt: String, val version: Int, val maxMetricCalls: Int)

data class EvaluationStartedResponse(val runId: String, val dataset: String, val prompt: String, val version: Int, val status: String)

// Evaluation datasets (#868): the sets of Langfuse the regression evaluation reads.

/**
 * [prompt] is the prompt that names the set as its evaluation set (the candidate gate), null for a set no prompt names; [itemCount] is all items of the set.
 * [kind] is gate (a prompt's evaluation set), pool (optimize.<gate>: what the prompt improvement trains on) or general (any other name).
 * [lastItemAt] is when the set last changed: the latest createdAt or updatedAt of its items (null for a set without items or times). A baseline Run that started
 * before it has not seen the whole set, so the evaluation service does not take it as the baseline (the same maximum, #868).
 */
data class EvalDataset(val name: String, val prompt: String?, val kind: String, val itemCount: Long, val lastItemAt: Instant?, val description: String?)

/** One item as Langfuse stores it; the three values are JSON as stored, null when the item has none. */
data class DatasetItem(val id: String, val input: JsonNode?, val expectedOutput: JsonNode?, val metadata: JsonNode?)

data class DatasetItemPage(val items: List<DatasetItem>, val total: Long)

/** [notice] is a warning for the screen: only an upload to a gate set has one (it makes the next evaluation evaluate the baseline version again). */
data class DatasetUploadResponse(val created: Int, val kind: String, val notice: String?)

data class LeakCheck(
    val id: UUID, val traceId: String, val workId: String, val checkedAt: Instant, val matched: List<String>, val suspected: Boolean, val reason: String?,
)

data class LeakCheckListResponse(val items: List<LeakCheck>)

data class LlmopsSettings(val leakSampleRate: Double)

data class LlmopsSettingsRequest(val leakSampleRate: Double)
