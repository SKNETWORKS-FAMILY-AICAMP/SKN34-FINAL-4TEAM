package ai.storyfork.content.comment

import ai.storyfork.content.comment.client.dto.FeedbackPrediction
import ai.storyfork.content.comment.client.dto.AspectDirection
import ai.storyfork.content.comment.client.dto.MultiThresholds
import ai.storyfork.content.comment.client.dto.primaryClasses
import ai.storyfork.content.comment.client.dto.validMulti
import ai.storyfork.content.comment.repository.ClaimedFeedback
import ai.storyfork.content.comment.repository.CommentFeedbackStore
import java.sql.Connection
import java.sql.PreparedStatement
import java.util.UUID
import javax.sql.DataSource
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.mockito.ArgumentCaptor
import org.mockito.Mockito.*
import tools.jackson.databind.json.JsonMapper

class FeedbackPredictionTest {
    @Test fun `threshold equality is negative and missing fields are rejected`() {
        assertTrue(FeedbackPrediction(false, 0.5, "service", 0.5).valid())
        assertFalse(FeedbackPrediction(true, 0.5, "service", 0.5).valid())
        assertFalse(FeedbackPrediction(null, null, null, null).valid())
        assertFalse(FeedbackPrediction(false, Double.NaN, "service", 0.5).valid())
    }

    @Test fun `multi prediction accepts a complete result and rejects inconsistent fields`() {
        val aspect = AspectDirection("plot", true, false)
        val thresholds = MultiThresholds(0.5, primaryClasses.associateWith { 0.4 }, 0.5, 0.3)
        val valid = FeedbackPrediction(true, 0.9, "v13", 0.5, aspects = listOf(aspect),
            versions = mapOf("binary" to "v13", "aspect" to "a", "direction" to "d"), thresholds = thresholds)
        assertTrue(valid.validMulti())
        assertTrue(valid.copy(isFeedback = false, feedbackProbability = 0.2, aspects = emptyList()).validMulti())

        val invalid = mapOf(
            "duplicate aspect" to valid.copy(aspects = listOf(aspect, aspect)),
            "non feedback with aspects" to valid.copy(isFeedback = false, feedbackProbability = 0.2),
            "legacy primary aspect" to valid.copy(primaryAspect = "plot"),
            "legacy aspect version" to valid.copy(aspectVersion = "G2"),
            "missing version key" to valid.copy(versions = valid.versions!! - "aspect"),
            "binary version mismatch" to valid.copy(versions = valid.versions + ("binary" to "other")),
            "binary threshold mismatch" to valid.copy(thresholds = thresholds.copy(binary = 0.4)),
            "positive threshold mismatch" to valid.copy(thresholds = thresholds.copy(positive = 0.4)),
            "negative threshold mismatch" to valid.copy(thresholds = thresholds.copy(negative = 0.4)),
            "missing aspect threshold" to valid.copy(thresholds = thresholds.copy(aspect = thresholds.aspect!! - "plot")),
            "extra aspect threshold" to valid.copy(thresholds = thresholds.copy(aspect = thresholds.aspect + ("extra" to 0.4))),
            "missing positive" to valid.copy(aspects = listOf(aspect.copy(positive = null))),
            "missing negative" to valid.copy(aspects = listOf(aspect.copy(negative = null))),
            "missing aspects" to valid.copy(aspects = null),
        )
        invalid.forEach { (reason, prediction) -> assertFalse(prediction.validMulti(), reason) }
    }

    @Test fun `snapshot mapper preserves feedback field names`() {
        val source = mock(DataSource::class.java)
        val connection = mock(Connection::class.java)
        val statement = mock(PreparedStatement::class.java)
        `when`(source.connection).thenReturn(connection)
        `when`(connection.prepareStatement(anyString())).thenReturn(statement)
        `when`(statement.executeUpdate()).thenReturn(1)
        val prediction = FeedbackPrediction(true, 0.9, "v13", 0.5,
            aspects = listOf(AspectDirection("plot", true, false)))
        assertEquals(1, CommentFeedbackStore(source).complete(ClaimedFeedback("id", "body", UUID.randomUUID()), prediction))
        val snapshot = ArgumentCaptor.forClass(String::class.java)
        verify(statement).setString(eq(7), snapshot.capture())
        val json = JsonMapper.builder().build().readTree(snapshot.value)
        assertTrue(json.has("isFeedback"), "serialized prediction must contain isFeedback: $json")
        assertTrue(json["isFeedback"].asBoolean())
        assertEquals(0.9, json["feedbackProbability"].asDouble())
        assertEquals("v13", json["modelVersion"].asString())
        assertEquals(0.5, json["threshold"].asDouble())
        assertEquals("plot", json["aspects"][0]["aspect"].asString())
        assertTrue(json["aspects"][0]["positive"].asBoolean())
        assertFalse(json["aspects"][0]["negative"].asBoolean())
    }
}
