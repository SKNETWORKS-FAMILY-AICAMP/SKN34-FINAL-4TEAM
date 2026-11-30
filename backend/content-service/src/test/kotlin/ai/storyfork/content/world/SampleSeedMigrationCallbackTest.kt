package ai.storyfork.content.world

import ai.storyfork.content.world.service.SampleSeedMigrationCallback
import java.sql.Connection
import java.sql.PreparedStatement
import java.sql.ResultSet
import java.sql.Statement
import org.flywaydb.core.api.MigrationInfo
import org.flywaydb.core.api.callback.Context
import org.flywaydb.core.api.callback.Callback
import org.flywaydb.core.api.callback.Event
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.mockito.ArgumentMatchers.contains
import org.mockito.Mockito.*
import tools.jackson.databind.json.JsonMapper
import tools.jackson.module.kotlin.KotlinModule

class SampleSeedMigrationCallbackTest {
    private val mapper = JsonMapper.builder().addModule(KotlinModule.Builder().build()).build()
    private val callback = SampleSeedMigrationCallback(mapper)
    private val context = mock(Context::class.java)
    private val info = mock(MigrationInfo::class.java)
    private val connection = mock(Connection::class.java)
    private val statement = mock(Statement::class.java)
    private val results = mock(ResultSet::class.java)
    private val world = mock(PreparedStatement::class.java)
    private val draft = mock(PreparedStatement::class.java)
    private val state = mock(PreparedStatement::class.java)

    init {
        `when`(context.migrationInfo).thenReturn(info)
        `when`(info.script).thenReturn("V16__sample_content.sql")
        `when`(context.connection).thenReturn(connection)
        `when`(connection.createStatement()).thenReturn(statement)
        `when`(statement.executeQuery(contains("NOT EXISTS"))).thenReturn(results)
        `when`(results.next()).thenReturn(true)
        `when`(connection.prepareStatement(contains("INSERT INTO worldstudio.world ("))).thenReturn(world)
        `when`(connection.prepareStatement(contains("INSERT INTO worldstudio.world_draft"))).thenReturn(draft)
        `when`(connection.prepareStatement(contains("INSERT INTO worldstudio.relationship_state"))).thenReturn(state)
        `when`(world.executeUpdate()).thenReturn(1)
    }

    @Test fun `only V16 is handled inside its migration transaction`() {
        assertTrue(callback.supports(Event.BEFORE_EACH_MIGRATE, context))
        assertTrue(callback.supports(Event.AFTER_EACH_MIGRATE, context))
        assertTrue(callback.canHandleInTransaction(Event.BEFORE_EACH_MIGRATE, context))
        assertFalse(callback.supports(Event.BEFORE_MIGRATE, context))
        `when`(info.script).thenReturn("V15__reading_metadata.sql")
        assertFalse(callback.supports(Event.BEFORE_EACH_MIGRATE, context))
    }

    @Test fun `flyway schema callback discovery permits a null context`() {
        val flywayCallback: Callback = callback
        assertFalse(flywayCallback.supports(Event.CREATE_SCHEMA, null))
    }

    @Test fun `fresh content reserves eleven sample worlds but never replaces an existing studio world`() {
        `when`(results.getBoolean(1)).thenReturn(true)
        `when`(world.executeUpdate()).thenReturn(0, *IntArray(10) { 1 }.toTypedArray())
        callback.handle(Event.BEFORE_EACH_MIGRATE, context)
        callback.handle(Event.AFTER_EACH_MIGRATE, context)
        verify(statement).execute("LOCK TABLE work, world IN SHARE ROW EXCLUSIVE MODE")
        verify(world, times(11)).executeUpdate()
        verify(draft, times(10)).executeUpdate()
        verify(state, times(10)).executeUpdate()
    }

    @Test fun `existing content creates no automatic sample markers`() {
        `when`(results.getBoolean(1)).thenReturn(false)
        callback.handle(Event.BEFORE_EACH_MIGRATE, context)
        callback.handle(Event.AFTER_EACH_MIGRATE, context)
        verifyNoInteractions(world, draft, state)
    }

    @Test fun `a nontransactional migration fails closed`() {
        `when`(connection.autoCommit).thenReturn(true)
        assertThrows(IllegalStateException::class.java) { callback.handle(Event.BEFORE_EACH_MIGRATE, context) }
        verifyNoInteractions(world, draft, state)
    }
}
