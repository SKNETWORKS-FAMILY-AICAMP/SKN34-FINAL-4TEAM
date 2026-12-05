package ai.storyfork.content.comment.client.dto

/** 외부 응답의 필수 필드 누락을 false나 0으로 해석하지 않는다. */
data class FeedbackPrediction(val isFeedback: Boolean?, val feedbackProbability: Double?,
                              val modelVersion: String?, val threshold: Double?, val id: String? = null,
                              val primaryAspect: String? = null, val aspectVersion: String? = null,
                              val aspects: List<AspectDirection>? = null,
                              val versions: Map<String,String>? = null,
                              val thresholds: MultiThresholds? = null) {
    fun valid(): Boolean = feedbackProbability != null && feedbackProbability in 0.0..1.0 &&
        threshold != null && threshold in 0.0..1.0 && !modelVersion.isNullOrBlank() &&
        isFeedback == (feedbackProbability > threshold)
}


data class AspectDirection(val aspect: String, val positive: Boolean?, val negative: Boolean?)
data class MultiThresholds(val binary: Double?, val aspect: Map<String,Double>?, val positive: Double?, val negative: Double?)

fun FeedbackPrediction.validMulti(): Boolean {
    val values = aspects ?: return false
    val cuts = thresholds ?: return false
    return valid() && primaryAspect == null && aspectVersion == null &&
        versions?.keys == setOf("binary","aspect","direction") && versions["binary"] == modelVersion &&
        versions.values.none { it.isBlank() } && cuts.binary == threshold &&
        cuts.positive in listOf(0.5) && cuts.negative in listOf(0.3) && cuts.aspect?.keys == primaryClasses &&
        cuts.aspect.values.all { it in 0.0..1.0 } &&
        (isFeedback == true || values.isEmpty()) && values.distinctBy { it.aspect }.size == values.size &&
        values.all { it.aspect in primaryClasses && it.positive != null && it.negative != null }
}

val primaryClasses = setOf("plot","logic","character","style","typo","schedule","overall_work","other")
