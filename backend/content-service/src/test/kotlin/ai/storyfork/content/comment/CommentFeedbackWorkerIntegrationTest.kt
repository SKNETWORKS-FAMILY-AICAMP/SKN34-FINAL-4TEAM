package ai.storyfork.content.comment

import ai.storyfork.content.comment.client.CommentFeedbackClient
import ai.storyfork.content.comment.repository.CommentFeedbackStore
import ai.storyfork.content.comment.service.CommentFeedbackJob
import org.assertj.core.api.Assertions.assertThat
import org.junit.jupiter.api.Test
import org.mockito.Mockito.mock
import org.springframework.boot.test.context.runner.ApplicationContextRunner

class CommentFeedbackWorkerIntegrationTest {
    private val store = mock(CommentFeedbackStore::class.java)
    private val ai = mock(CommentFeedbackClient::class.java)

    @Test fun workerOnlyStartsWhenModelsAreEnabled() {
        val runner = ApplicationContextRunner()
            .withInitializer { context ->
                context.beanFactory.registerSingleton("feedbackStore", store)
                context.beanFactory.registerSingleton("feedbackClient", ai)
            }
            .withUserConfiguration(CommentFeedbackJob::class.java)
        runner.run { context -> assertThat(context).doesNotHaveBean(CommentFeedbackJob::class.java) }
        runner.withPropertyValues("comment.feedback.worker.enabled=true").run { context ->
            assertThat(context).hasSingleBean(CommentFeedbackJob::class.java)
        }
    }
}
