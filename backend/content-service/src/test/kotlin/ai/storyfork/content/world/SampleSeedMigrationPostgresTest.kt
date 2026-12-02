package ai.storyfork.content.world

import ai.storyfork.content._common.config.ContentPersistenceConfig
import ai.storyfork.content.world.service.SampleSeedMigrationCallback
import ai.storyfork.content.world.service.loadSampleWorlds
import org.flywaydb.core.Flyway
import org.flywaydb.core.api.FlywayException
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable
import org.springframework.jdbc.core.JdbcTemplate
import org.springframework.jdbc.datasource.DriverManagerDataSource
import tools.jackson.databind.json.JsonMapper
import tools.jackson.module.kotlin.KotlinModule
import java.util.UUID

/** CI only: fixture creates its own disposable PostgreSQL database. */
@EnabledIfEnvironmentVariable(named="TEST_WORLDSTUDIO_DATABASE_URL",matches=".+")
class SampleSeedMigrationPostgresTest {
    private val mapper=JsonMapper.builder().addModule(KotlinModule.Builder().build()).build()
    private fun flyway(db:WorldStudioPostgresFixture,target:String?=null):Flyway {
        val config=Flyway.configure().dataSource(db.url,System.getenv("TEST_WORLDSTUDIO_DATABASE_USER"),System.getenv("TEST_WORLDSTUDIO_DATABASE_PASSWORD"))
            .locations(*ContentPersistenceConfig.MIGRATION_LOCATIONS).table("content_schema_history")
            .baselineOnMigrate(true).baselineVersion("0").callbacks(SampleSeedMigrationCallback(mapper))
        if(target!=null) config.target(target)
        return config.load()
    }
    private fun jdbc(db:WorldStudioPostgresFixture)=JdbcTemplate(DriverManagerDataSource(db.url,System.getenv("TEST_WORLDSTUDIO_DATABASE_USER"),System.getenv("TEST_WORLDSTUDIO_DATABASE_PASSWORD")))

    @Test fun `fresh V16 reserves only new sample worlds in its own transaction`() {
        WorldStudioPostgresFixture("independent").use { db ->
            db.studio().migrate();val jdbc=jdbc(db);val sample=loadSampleWorlds(mapper).worlds.first();val owner=UUID.randomUUID()
            jdbc.update("INSERT INTO worldstudio.world(id,owner_subject) VALUES (?,?)",sample.worldId,owner)
            flyway(db,"16").migrate()
            assertEquals(10,jdbc.queryForObject("SELECT count(*) FROM worldstudio.relationship_state WHERE creation_hash LIKE 'sample-seed-v1:%'",Int::class.java))
            assertEquals(owner,jdbc.queryForObject("SELECT owner_subject FROM worldstudio.world WHERE id=?",UUID::class.java,sample.worldId))
            assertEquals(0,jdbc.queryForObject("SELECT count(*) FROM worldstudio.world_draft WHERE world_id=?",Int::class.java,sample.worldId))
            assertEquals(0,flyway(db,"16").migrate().migrationsExecuted)
        }
    }

    @Test fun `existing content is never reserved or changed by the callback`() {
        WorldStudioPostgresFixture("independent").use { db ->
            db.studio().migrate();flyway(db,"15").migrate();val jdbc=jdbc(db)
            jdbc.update("INSERT INTO member(id) VALUES ('owner')")
            jdbc.update("INSERT INTO work(id,owner_id,title,description,origin_kind,revision) VALUES ('existing','owner','사용자 작품','','original',0)")
            flyway(db,"16").migrate()
            assertEquals("사용자 작품",jdbc.queryForObject("SELECT title FROM work WHERE id='existing'",String::class.java))
            assertEquals(0,jdbc.queryForObject("SELECT count(*) FROM worldstudio.relationship_state WHERE creation_hash LIKE 'sample-seed-v1:%'",Int::class.java))
        }
    }

    @Test fun `a failed reservation rolls back the sample migration too`() {
        WorldStudioPostgresFixture("independent").use { db ->
            db.studio().migrate();flyway(db,"15").migrate();val jdbc=jdbc(db)
            jdbc.execute("ALTER TABLE worldstudio.relationship_state ADD CONSTRAINT reject_sample_marker CHECK (creation_hash NOT LIKE 'sample-seed-v1:%')")
            assertThrows(FlywayException::class.java) { flyway(db,"16").migrate() }
            assertEquals(0,jdbc.queryForObject("SELECT count(*) FROM work",Int::class.java))
            assertEquals(0,jdbc.queryForObject("SELECT count(*) FROM worldstudio.world",Int::class.java))
        }
    }
}
