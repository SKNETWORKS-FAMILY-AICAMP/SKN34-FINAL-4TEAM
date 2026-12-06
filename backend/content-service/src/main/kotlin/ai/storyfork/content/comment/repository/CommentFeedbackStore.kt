package ai.storyfork.content.comment.repository

import ai.storyfork.content.comment.client.dto.FeedbackPrediction
import ai.storyfork.content.comment.service.dto.CommentFeedbackResult
import java.util.UUID
import javax.sql.DataSource
import org.springframework.beans.factory.annotation.Qualifier
import org.springframework.jdbc.core.JdbcTemplate
import org.springframework.stereotype.Repository
import tools.jackson.databind.json.JsonMapper
import tools.jackson.module.kotlin.KotlinModule

data class ClaimedFeedback(val id: String, val body: String, val token: UUID)

@Repository
class CommentFeedbackStore(@Qualifier("contentDataSource") source: DataSource) {
    private val db = JdbcTemplate(source)
    private val mapper = JsonMapper.builder().addModule(KotlinModule.Builder().build()).build()

    /** 잠금은 이 단일 문장에서 끝난다. HTTP 호출 중 DB 잠금을 잡지 않는다. */
    fun claim(seconds: Long): ClaimedFeedback? = claimBatch(seconds, 1).singleOrNull()

    fun claimBatch(seconds: Long, limit: Int): List<ClaimedFeedback> {
        require(limit in 1..32)
        db.update("""UPDATE episode_comment_feedback SET status='FAILED',failure='LEASE_EXPIRED',claim_id=NULL
            WHERE status='RUNNING' AND due_at<=now() AND attempts>=3""")
        val token = UUID.randomUUID()
        return db.query("""
            WITH pick AS (
                SELECT f.comment_id,c.body,f.due_at,
                    f.failure IS NOT DISTINCT FROM 'RETRY_INDIVIDUALLY' AS isolated
                FROM episode_comment_feedback f JOIN episode_comment c ON c.id=f.comment_id
                WHERE f.status IN ('PENDING','RUNNING') AND f.due_at <= now() AND f.attempts<3
                AND c.deleted_at IS NULL AND NOT c.hidden
                AND f.body_sha256 = encode(sha256(convert_to(c.body,'UTF8')),'hex')
                ORDER BY f.due_at,f.comment_id LIMIT ? FOR UPDATE OF f SKIP LOCKED
            ), first_due AS (
                SELECT comment_id,isolated FROM pick ORDER BY due_at,comment_id LIMIT 1
            )
            UPDATE episode_comment_feedback f SET status='RUNNING',claim_id=?,attempts=attempts+1,
                due_at=now()+ (? * interval '1 second'),failure=CASE WHEN pick.isolated THEN f.failure END
            FROM pick,first_due WHERE f.comment_id=pick.comment_id
              AND (pick.comment_id=first_due.comment_id OR (NOT pick.isolated AND NOT first_due.isolated))
            RETURNING f.comment_id,pick.body
        """.trimIndent(), { rs, _ -> ClaimedFeedback(rs.getString(1), rs.getString(2), token) }, limit, token, seconds)
    }

    /** 묶음 검증 실패는 개별 시도에서 제외하고 같은 리스의 댓글만 단건으로 다시 예약한다. */
    fun retryIndividually(job: ClaimedFeedback) {
        db.update("""UPDATE episode_comment_feedback SET status='PENDING', attempts=attempts-1,
            failure='RETRY_INDIVIDUALLY', due_at=now(), claim_id=NULL WHERE comment_id=? AND claim_id=?""",
            job.id,job.token)
    }

    fun complete(job: ClaimedFeedback, result: FeedbackPrediction): Int {
        if (result.aspects != null) {
            // A stale lease updates zero rows and therefore cannot create a snapshot.
            return db.update("""WITH committed AS (
                UPDATE episode_comment_feedback SET status='COMPLETED',feedback=?,probability=?,
                model_version=?,threshold=?,claim_id=NULL,failure=NULL,multi_result_id=gen_random_uuid()
                WHERE comment_id=? AND claim_id=? AND status='RUNNING'
                RETURNING multi_result_id,comment_id,revision,body_sha256)
                INSERT INTO comment_feedback_multi_result(result_id,comment_id,revision,body_sha256,prediction)
                SELECT multi_result_id,comment_id,revision,body_sha256,CAST(? AS jsonb) FROM committed""",
                result.isFeedback,result.feedbackProbability,result.modelVersion,result.threshold,
                job.id,job.token,mapper.writeValueAsString(result))
        }
        return db.update("""UPDATE episode_comment_feedback SET status='COMPLETED',feedback=?,probability=?,
            model_version=?,threshold=?,primary_aspect=?,aspect_version=?,claim_id=NULL,failure=NULL WHERE comment_id=? AND claim_id=?""",
            result.isFeedback,result.feedbackProbability,result.modelVersion,result.threshold,result.primaryAspect,result.aspectVersion,job.id,job.token)
    }

    fun fail(job: ClaimedFeedback, reason: String, retry: Boolean) =
        db.update("""UPDATE episode_comment_feedback SET status=CASE WHEN ? AND attempts<3 THEN 'PENDING' ELSE 'FAILED' END,
            due_at=now()+interval '30 seconds',failure=?,claim_id=NULL WHERE comment_id=? AND claim_id=?""",
            retry,reason,job.id,job.token)

    data class Entry(val id: String, val episodeNumber: Int, val body: String)
    data class Inbox(val total: Long, val pending: Long, val failed: Long, val items: List<Entry>)

    fun inbox(work: String, episode: Int?, offset: Int, size: Int): Inbox {
        val scope = """FROM episode_comment_feedback f JOIN episode_comment c ON c.id=f.comment_id
            WHERE c.work_id=? AND c.deleted_at IS NULL AND NOT c.hidden""" +
            if (episode == null) "" else " AND c.episode_number=?"
        val args = listOfNotNull<Any>(work, episode).toTypedArray()
        val counts = db.queryForMap("""SELECT
            count(*) FILTER (WHERE f.status='COMPLETED' AND f.feedback) AS total,
            count(*) FILTER (WHERE f.status IN ('PENDING','RUNNING')) AS pending,
            count(*) FILTER (WHERE f.status='FAILED') AS failed $scope""", *args)
        val items = if (size == 0) emptyList() else db.query(
            "SELECT c.id,c.episode_number,c.body $scope AND f.status='COMPLETED' AND f.feedback ORDER BY c.created_at DESC,c.id DESC LIMIT ? OFFSET ?",
            { rs, _ -> Entry(rs.getString(1), rs.getInt(2), rs.getString(3)) }, *args, size, offset)
        return Inbox((counts["total"] as Number).toLong(), (counts["pending"] as Number).toLong(),
            (counts["failed"] as Number).toLong(), items)
    }

    fun read(work: String, episode: Int, id: String): CommentFeedbackResult? =
        db.query("""SELECT f.* FROM episode_comment_feedback f JOIN episode_comment c ON c.id=f.comment_id
            WHERE c.work_id=? AND c.episode_number=? AND c.id=? AND c.deleted_at IS NULL AND NOT c.hidden""",
            { rs, _ -> CommentFeedbackResult(id,rs.getLong("revision"),rs.getString("status"),
                rs.getObject("feedback") as Boolean?,rs.getObject("probability") as Double?,
                rs.getString("model_version"),rs.getObject("threshold") as Double?,rs.getString("failure"),rs.getString("primary_aspect"),rs.getString("aspect_version")) },
            work,episode,id).singleOrNull()

    data class AspectCount(val modelVersion: String, val threshold: Double, val aspectVersion: String?,
                           val primaryAspect: String?, val isFeedback: Boolean, val count: Long)

    fun counts(work: String, episode: Int?): List<AspectCount> {
        val filter = if (episode == null) "" else " AND c.episode_number=?"
        return db.query("""SELECT model_version,threshold,aspect_version,primary_aspect,feedback,count(*)
            FROM episode_comment_feedback f JOIN episode_comment c ON c.id=f.comment_id
            WHERE c.work_id=? AND NOT c.hidden AND c.deleted_at IS NULL AND f.status='COMPLETED' $filter
            GROUP BY model_version,threshold,aspect_version,primary_aspect,feedback
            ORDER BY model_version,threshold,aspect_version,primary_aspect,feedback""",
            { rs,_ -> AspectCount(rs.getString(1),rs.getDouble(2),rs.getString(3),rs.getString(4),rs.getBoolean(5),rs.getLong(6)) },
            *listOfNotNull<Any>(work,episode).toTypedArray())
    }

    data class DirectionCount(val aspect: String, val positive: Long, val negative: Long, val uncertain: Long)
    data class MultiInbox(val completed: Long, val feedback: Long, val pending: Long, val failed: Long,
        val legacy: Long, val unclassified: Long, val counts: List<DirectionCount>, val total: Long, val items: List<Entry>)

    fun multiInbox(work: String, episode: Int?, aspect: String?, direction: String?, offset: Int, size: Int): MultiInbox {
        val scope = """ FROM episode_comment_feedback f JOIN episode_comment c ON c.id=f.comment_id
            LEFT JOIN comment_feedback_multi_result m ON m.result_id=f.multi_result_id AND m.comment_id=c.id
            WHERE c.work_id=? AND c.deleted_at IS NULL AND NOT c.hidden""" +
            if (episode == null) "" else " AND c.episode_number=?"
        val args = listOfNotNull<Any>(work, episode)
        val totals = db.queryForMap("""SELECT
            count(*) FILTER (WHERE f.status='COMPLETED') AS completed,
            count(*) FILTER (WHERE f.status='COMPLETED' AND f.feedback) AS feedback,
            count(*) FILTER (WHERE f.status IN ('RUNNING','PENDING')) AS pending,
            count(*) FILTER (WHERE f.status='FAILED') AS failed,
            count(*) FILTER (WHERE f.status='COMPLETED' AND m.result_id IS NULL AND f.feedback) AS legacy,
            count(*) FILTER (WHERE f.feedback AND m.prediction->'aspects'='[]'::jsonb) AS unclassified""" + scope,*args.toTypedArray())
        fun total(key: String) = (totals.getValue(key) as Number).toLong()
        val counts = db.query("""WITH visible AS (SELECT m.prediction $scope AND f.status='COMPLETED' AND f.feedback)
            SELECT a->>'aspect', count(*) FILTER (WHERE (a->>'positive')::boolean),
            count(*) FILTER (WHERE (a->>'negative')::boolean),
            count(*) FILTER (WHERE NOT (a->>'positive')::boolean AND NOT (a->>'negative')::boolean)
            FROM visible CROSS JOIN LATERAL jsonb_array_elements(prediction->'aspects') a GROUP BY 1""",
            {rs,_ -> DirectionCount(rs.getString(1),rs.getLong(2),rs.getLong(3),rs.getLong(4))}, *args.toTypedArray())
        val filter = if (aspect == null) "" else """ AND EXISTS (SELECT 1 FROM jsonb_array_elements(m.prediction->'aspects') a
            WHERE a->>'aspect'=? AND (jsonb_extract_path_text(a,CAST(? AS text)))::boolean)"""
        val filterArgs = args + listOfNotNull(aspect,direction)
        val listScope = scope + " AND f.status='COMPLETED' AND f.feedback" + filter
        val filtered = db.queryForObject("SELECT count(*)" + listScope, Long::class.java, *filterArgs.toTypedArray()) ?: 0
        val items = db.query("SELECT c.id,c.episode_number,c.body" + listScope + " ORDER BY c.created_at DESC,c.id DESC LIMIT ? OFFSET ?",
            {rs,_ -> Entry(rs.getString(1),rs.getInt(2),rs.getString(3))}, *(filterArgs+listOf(size,offset)).toTypedArray())
        return MultiInbox(total("completed"),total("feedback"),total("pending"),total("failed"),total("legacy"),
            total("unclassified"),counts,filtered,items)
    }

    fun retryFailed(work: String, episode: Int, id: String): Boolean =
        db.update("""UPDATE episode_comment_feedback f SET status='PENDING', attempts=0,due_at=now(),failure=NULL
            FROM episode_comment c WHERE c.id=f.comment_id AND c.work_id=? AND c.episode_number=? AND c.id=?
            AND NOT c.hidden AND c.deleted_at IS NULL AND f.status='FAILED'""",work,episode,id) == 1
}
