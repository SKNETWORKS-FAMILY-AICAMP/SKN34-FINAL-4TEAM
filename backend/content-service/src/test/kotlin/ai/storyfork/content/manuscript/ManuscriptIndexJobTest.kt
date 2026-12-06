package ai.storyfork.content.manuscript

import ai.storyfork.content.manuscript.service.ManuscriptIndexChanges
import ai.storyfork.content.manuscript.service.ManuscriptIndexJob
import ai.storyfork.content.manuscript.service.ManuscriptIndexSync
import ai.storyfork.content.manuscript.service.PublishedManuscript
import java.sql.ResultSet
import org.junit.jupiter.api.Test
import org.mockito.ArgumentMatchers.any
import org.mockito.ArgumentMatchers.anyList
import org.mockito.ArgumentMatchers.anyString
import org.mockito.ArgumentMatchers.contains
import org.mockito.Mockito.*
import org.springframework.jdbc.core.RowMapper
import org.springframework.jdbc.core.simple.JdbcClient
import org.springframework.transaction.PlatformTransactionManager
import org.springframework.transaction.support.SimpleTransactionStatus
import org.springframework.transaction.support.TransactionTemplate

class ManuscriptIndexJobTest {
    @Test fun `restricted inherited manuscripts never reach the index or embedding`() {
        val db = mock(JdbcClient::class.java, RETURNS_DEEP_STUBS)
        val statement = mock(JdbcClient.StatementSpec::class.java)
        @Suppress("UNCHECKED_CAST")
        val query = mock(JdbcClient.MappedQuerySpec::class.java) as JdbcClient.MappedQuerySpec<PublishedManuscript?>
        val manager = mock(PlatformTransactionManager::class.java)
        val sync = mock(ManuscriptIndexSync::class.java)
        `when`(manager.getTransaction(any())).thenReturn(SimpleTransactionStatus())
        `when`(db.sql(anyString()).query(Boolean::class.javaObjectType).single()).thenReturn(true)
        `when`(db.sql(contains("FROM episode_current"))).thenReturn(statement)
        `when`(sync.reconcile(anyList())).thenReturn(ManuscriptIndexChanges(0, 0))

        fun row(number: Int, inherited: Boolean, restricted: Boolean) = mock(ResultSet::class.java).also {
            `when`(it.getString("work_id")).thenReturn("work")
            `when`(it.getString("episode_id")).thenReturn("e$number")
            `when`(it.getString("content_version_id")).thenReturn("v$number")
            `when`(it.getString("content")).thenReturn("본문 $number")
            `when`(it.getInt("sequence")).thenReturn(number)
            `when`(it.getBoolean("inherited")).thenReturn(inherited)
            `when`(it.getBoolean("restricted")).thenReturn(restricted)
        }
        val rows = listOf(row(1, true, true), row(2, true, false), row(3, false, true))
        `when`(statement.query(any<RowMapper<PublishedManuscript?>>())).thenAnswer {
            val mapper = it.getArgument<RowMapper<PublishedManuscript?>>(0)
            val mapped = rows.mapIndexed { index, result -> mapper.mapRow(result, index) }
            `when`(query.list()).thenReturn(mapped)
            query
        }

        ManuscriptIndexJob(db, TransactionTemplate(manager), sync).reconcile()

        verify(sync).reconcile(listOf(
            PublishedManuscript("work", null, "e2", 2, "v2", "본문 2"),
            PublishedManuscript("work", null, "e3", 3, "v3", "본문 3")))
    }
}
