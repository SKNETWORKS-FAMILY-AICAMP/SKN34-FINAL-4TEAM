package ai.storyfork.content.comment

import ai.storyfork.content.comment.client.dto.FeedbackPrediction
import ai.storyfork.content.comment.repository.CommentFeedbackStore
import ai.storyfork.content.comment.client.CommentFeedbackClient
import ai.storyfork.content.comment.service.CommentFeedbackJob
import ai.storyfork.content._common.ai_config.AiServiceClientProperties
import org.springframework.web.client.RestClient
import java.time.Duration
import java.net.URI
import ai.storyfork.content.comment.controller.CommentFeedbackController
import ai.storyfork.content.comment.service.CommentFeedbackQueryService
import ai.storyfork.content.work.service.WorkAccessService
import org.mockito.Mockito
import org.springframework.test.web.servlet.setup.MockMvcBuilders
import org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get
import tools.jackson.databind.json.JsonMapper
import java.util.UUID
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable
import org.springframework.jdbc.core.JdbcTemplate
import org.springframework.jdbc.datasource.DriverManagerDataSource

/** 임시 스키마에 실제 마이그레이션을 적용한다. 본문 수정·숨김·삭제와 워커 재시작을 검사한다. */
@EnabledIfEnvironmentVariable(named="TEST_CONTENT_DATABASE_URL",matches=".+")
class CommentFeedbackStorePostgresTest {
    @Test fun `lease retry and restart preserve one result for the current body`() {
        val url = System.getenv("TEST_CONTENT_DATABASE_URL")
        val schema = "feedback_" + UUID.randomUUID().toString().replace("-","")
        val admin = JdbcTemplate(DriverManagerDataSource(url,"content_test",""))
        admin.execute("create schema $schema")
        try {
            val source = DriverManagerDataSource(url + (if ("?" in url) "&" else "?") + "currentSchema=$schema","content_test","")
            val db = JdbcTemplate(source)
            db.execute("create table episode_comment(id varchar(36) primary key, body text, hidden boolean default false, deleted_at timestamptz, work_id text default 'w', episode_number int default 1, created_at timestamptz default now())")
            db.update("insert into episode_comment(id,body) values ('old','기존 댓글')")
            val migration = javaClass.getResource("/db/migration/work/V49__episode_comment_feedback.sql")!!.readText()
            db.execute(migration)
            db.execute(javaClass.getResource("/db/migration/work/V50__comment_primary_aspect.sql")!!.readText())
            db.execute(javaClass.getResource("/db/migration/work/V51__archive_hidden_comment_feedback.sql")!!.readText())
            db.execute(javaClass.getResource("/db/migration/work/V52__comment_feedback_multi_result.sql")!!.readText())
            val store = CommentFeedbackStore(source)
            db.update("insert into episode_comment(id,body) values ('multi-a','첫 댓글'),('multi-b','두 번째 댓글')")
            val batch = store.claimBatch(60, 2)
            assertEquals(2, batch.size)
            for (claimed in batch) {
                val prediction = FeedbackPrediction(true, 0.9, "v13", 0.5, aspects=listOf(
                    ai.storyfork.content.comment.client.dto.AspectDirection("plot", true, true)))
                assertEquals(1, store.complete(claimed, prediction))
                assertEquals(0, store.complete(claimed, prediction))
            }
            assertEquals(2, db.queryForObject("""select count(*) from comment_feedback_multi_result
                where comment_id in ('multi-a','multi-b') and prediction @>
                '{"isFeedback":true,"feedbackProbability":0.9,"modelVersion":"v13","threshold":0.5,
                  "aspects":[{"aspect":"plot","positive":true,"negative":true}]}'::jsonb""", Int::class.java))
            val inbox = store.multiInbox("w", null, "plot", "negative", 0, 20)
            assertEquals(2L, inbox.feedback)
            assertEquals(2L, inbox.counts.single().positive)
            assertEquals(2L, inbox.counts.single().negative)
            assertEquals(2, inbox.items.size)
            db.update("delete from episode_comment where id in ('multi-a','multi-b')")

            assertNull(store.claim(30))
            db.update("insert into episode_comment(id,body) values ('new','새 댓글')")
            db.update("insert into episode_comment(id,body) values ('peer','같은 묶음')")
            val mixed = store.claimBatch(60,8)
            assertEquals(setOf("new", "peer"), mixed.map { it.id }.toSet())
            mixed.forEach(store::retryIndividually)
            val singles = List(2) { store.claimBatch(60,8).single() }
            assertEquals(mixed.map { it.id }.toSet(), singles.map { it.id }.toSet())
            for (single in singles) {
                assertEquals(1, db.queryForObject("select attempts from episode_comment_feedback where comment_id=?", Int::class.java, single.id))
                store.fail(single,"AI_INVALID_RESPONSE",false)
            }
            db.update("delete from episode_comment where id='peer'")
            assertTrue(store.retryFailed("w",1,"new"))
            val abandoned = store.claim(60)!!
            assertNull(store.claim(60))
            db.update("update episode_comment_feedback set due_at=now()")
            val recovered = CommentFeedbackStore(source).claim(60)!!
            val result = FeedbackPrediction(false,0.2,"model",0.5)
            assertEquals(0,store.complete(abandoned,result))
            store.fail(recovered,"AI_HTTP_503",true)
            assertEquals("PENDING",store.read("w",1,"new")!!.status)
            db.update("update episode_comment_feedback set due_at=now()")
            store.fail(store.claim(60)!!,"AI_HTTP_503",true)
            val failed = store.read("w",1,"new")!!
            assertEquals("FAILED",failed.status)
            assertNull(failed.isFeedback)
            assertFalse(store.retryFailed("wrong",1,"new"))
            assertTrue(store.retryFailed("w",1,"new"))
            assertFalse(store.retryFailed("w",1,"new"))
            db.update("update episode_comment set body='수정' where id='new'")
            assertEquals(1,store.complete(store.claim(60)!!,result))
            val persisted = CommentFeedbackStore(source).read("w",1,"new")!!
            assertEquals(false,persisted.isFeedback)
            assertEquals(2L,persisted.revision)
            assertEquals(1L,store.counts("w",1).single().count)
            assertTrue(store.counts("w",2).isEmpty())
            db.update("update episode_comment set body='다음 수정' where id='new'")
            assertEquals(1,db.queryForObject("select count(*) from comment_feedback_version_history",Int::class.java))
            val final = FeedbackPrediction(true,1.0,"model",0.50,"new","plot","G2")
            val job = store.claimBatch(60,8).single()
            assertEquals(1,store.complete(job,final))
            assertEquals(0,store.complete(job,final))
            assertEquals("plot",store.counts("w",null).single().primaryAspect)
            db.update("update episode_comment set hidden=true where id='new'")
            assertNull(store.read("w",1,"new"))
            assertTrue(store.counts("w",null).isEmpty())
            fun archived() = db.queryForObject("""select count(*) from comment_feedback_version_history
                where comment_id='new' and feedback and model_version='model' and threshold=0.50
                and aspect_version='G2' and primary_aspect='plot'""",Int::class.java)
            assertEquals(1,archived())
            db.update("update episode_comment set hidden=false where id='new'")
            assertEquals("PENDING", store.read("w",1,"new")!!.status)
            val again = store.claim(60)!!
            assertEquals(0,store.complete(job,final))
            assertEquals(1,store.complete(again,final))
            db.update("update episode_comment set hidden=true where id='new'")
            assertEquals(2,archived())
            db.update("update episode_comment set hidden=false where id='new'")
            assertEquals(1,store.complete(store.claim(60)!!,final))
            db.update("update episode_comment set deleted_at=now() where id='new'")
            assertNull(store.read("w",1,"new"))
            assertTrue(store.counts("w",null).isEmpty())
            assertEquals(2,archived()) // 숨김 해제 후 새 분석 행은 revision 1
            db.update("delete from episode_comment where id='new'")
            assertEquals(0,archived())
            db.update("insert into episode_comment(id,body) values ('new','다시 등록')")
            val stale = store.claim(60)!!
            db.update("update episode_comment set deleted_at=now() where id='new'")
            assertEquals(0,store.complete(stale,result))
            db.update("insert into episode_comment(id,body) values ('stale-body','원문')")
            val held = store.claim(60)!!
            assertEquals("stale-body", held.id)
            db.update("update episode_comment set body='수정된 원문' where id='stale-body'")
            assertEquals(0, store.complete(held, result))
            db.update("delete from episode_comment where id='stale-body'")
            db.update("insert into episode_comment(id,body) values ('capped','상한')")
            repeat(3) {
                assertEquals("capped", store.claim(60)!!.id)
                db.update("update episode_comment_feedback set due_at=now() where comment_id='capped'")
            }
            assertNull(store.claim(60))
            assertEquals(3, db.queryForObject("select attempts from episode_comment_feedback where comment_id='capped'", Int::class.java))
            val capped = store.read("w", 1, "capped")!!
            assertEquals("FAILED", capped.status)
            assertEquals("LEASE_EXPIRED", capped.failure)
            assertTrue(store.retryFailed("w", 1, "capped"))
            assertEquals("PENDING", store.read("w", 1, "capped")!!.status)
            db.update("delete from episode_comment where id='capped'")
            db.update("""insert into episode_comment(id,body,episode_number) values
                ('pend','대기',1),('run','진행',1),('bad','실패',2),('done','완료',1),('neg','음성',1)""")
            db.update("update episode_comment_feedback set status='RUNNING', claim_id=? where comment_id='run'", UUID.randomUUID())
            db.update("update episode_comment_feedback set status='FAILED', failure='x' where comment_id='bad'")
            db.update("""update episode_comment_feedback set status='COMPLETED', feedback=true, probability=0.8,
                model_version='m', threshold=0.5 where comment_id='done'""")
            db.update("""update episode_comment_feedback set status='COMPLETED', feedback=false, probability=0.2,
                model_version='m', threshold=0.5 where comment_id='neg'""")
            val all = store.inbox("w", null, 0, 20)
            assertEquals(1L, all.total)
            assertEquals(2L, all.pending)
            assertEquals(1L, all.failed)
            assertEquals(listOf("done"), all.items.map { it.id })
            val first = store.inbox("w", 1, 0, 20)
            assertEquals(1L, first.total)
            assertEquals(2L, first.pending)
            assertEquals(0L, first.failed)
            val second = store.inbox("w", 2, 0, 20)
            assertEquals(0L, second.total)
            assertEquals(0L, second.pending)
            assertEquals(1L, second.failed)
            assertTrue(second.items.isEmpty())
            db.update("delete from episode_comment where id in ('pend','run','bad','done','neg')")
            System.getenv("TEST_FEEDBACK_AI_URL")?.let { endpoint ->
                val client = CommentFeedbackClient(RestClient.builder(), AiServiceClientProperties(
                    URI(endpoint),Duration.ofSeconds(5),Duration.ofSeconds(60)), "local-synthetic-only")
                db.update("insert into episode_comment(id,body,episode_number) values (?,?,1),(?,?,2)",
                          "1","이 문장은 맞춤법이 틀렸어요.","2","캐릭터의 감정 변화가 설득력 있게 묘사됐어요.")
                val worker = CommentFeedbackJob(store,client)
                worker.processOne()
                worker.processOne()
                assertEquals(setOf("typo","character"),store.counts("w",null).map { it.primaryAspect }.toSet())
                assertEquals(1L,store.counts("w",2).single().count)
                assertEquals(0.50,store.read("w",1,"1")!!.threshold)
                val access = Mockito.mock(WorkAccessService::class.java)
                val mvc = MockMvcBuilders.standaloneSetup(CommentFeedbackController(CommentFeedbackQueryService(access,store))).build()
                val read = mvc.perform(get("/api/v1/works/w/comment-feedback/counts")
                    .param("episode","2").principal { "author" }).andReturn().response
                assertEquals(200,read.status)
                val group = JsonMapper.builder().build().readTree(read.contentAsByteArray).single()
                assertEquals("character",group["primaryAspect"].asString())
                assertEquals(1,group["count"].asInt())
                Mockito.verify(access).own("w","author")
            }
            assertNull(store.read("w",1,"new"))
        } finally {
            admin.execute("drop schema $schema cascade")
        }
    }
}
