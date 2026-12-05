package ai.storyfork.content.world;

import ai.storyfork.content._common.config.ContentPersistenceConfig;
import ai.storyfork.content.interest.repository.ContentEventOutboxRepository;
import ai.storyfork.content.work.service.WorkWorldService;
import ai.storyfork.content.world.service.InternalWorldStudioService;
import ai.storyfork.content.world.studio.repository.StudioWorldRepository;
import ai.storyfork.content.world.studio.repository.WorldDraftRepository;
import ai.storyfork.content.world.studio.repository.WorldRevisionRepository;
import jakarta.persistence.EntityManager;
import java.nio.file.Path;
import java.sql.Connection;
import java.sql.SQLException;
import java.util.Map;
import java.util.UUID;
import org.flywaydb.core.Flyway;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.mockito.Mockito;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.core.env.MapPropertySource;
import org.springframework.transaction.PlatformTransactionManager;
import javax.sql.DataSource;
import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.anyList;

@EnabledIfEnvironmentVariable(named="TEST_WORLDSTUDIO_DISPOSABLE", matches="true")
class WorldStudioMigrationPostgresTest {
    // Content 시작 시 WorldStudioConfig가 쓰는 것과 같은 Flyway 설정(fixture.studio())을 검증한다.
    @Test void independentCommandAppliesV1AndRerunsWithoutChanges() throws Exception {
        try (var db = new WorldStudioPostgresFixture("independent")) {
            if ("true".equals(System.getenv("TEST_WORLDSTUDIO_PASSWORD_AUTH"))) {
                var failure = assertThrows(java.sql.SQLException.class, () -> {
                    try (var ignored = java.sql.DriverManager.getConnection(db.url,
                            System.getenv("TEST_WORLDSTUDIO_DATABASE_USER"),
                            System.getenv("TEST_WORLDSTUDIO_DATABASE_PASSWORD") + "-incorrect")) {
                        fail("Password-authenticated CI database must reject an incorrect password");
                    }
                });
                assertEquals("28P01", failure.getSQLState());
            }
            assertEquals(18, db.studio().migrate().migrationsExecuted);
            assertEquals(0, db.studio().migrate().migrationsExecuted);
            db.studio().validate();
            try (var c = db.connect()) {
                assertEquals("27", WorldStudioPostgresFixture.rows(c,
                    "SELECT count(*) FROM pg_tables WHERE schemaname='worldstudio' AND tablename <> 'world_studio_schema_history'").getFirst());
                assertEquals(java.util.List.of("1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "14", "15", "16", "17", "18", "19"), WorldStudioPostgresFixture.rows(c,
                    "SELECT version FROM worldstudio.world_studio_schema_history WHERE success AND type='SQL' ORDER BY installed_rank"));
                assertEquals("0", WorldStudioPostgresFixture.rows(c,
                    "SELECT count(*) FROM pg_tables WHERE schemaname='public'").getFirst());
            }
        }
    }

    @Test void commandPreservesAuthContentDataAndHistories() throws Exception {
        try (var db = new WorldStudioPostgresFixture("coexist")) {
            var user = System.getenv("TEST_WORLDSTUDIO_DATABASE_USER");
            var password = System.getenv("TEST_WORLDSTUDIO_DATABASE_PASSWORD");
            var auth = Flyway.configure().dataSource(db.url,user,password)
                .locations("filesystem:" + Path.of("../core-service/src/main/resources/db/migration/auth").toAbsolutePath())
                .table("flyway_schema_history").load();
            auth.migrate();
            var content = Flyway.configure().dataSource(db.url,user,password)
                .locations(ContentPersistenceConfig.Companion.getMIGRATION_LOCATIONS())
                .table("content_schema_history").baselineOnMigrate(true).baselineVersion("0").load();
            content.migrate();
            try (var c = db.connect()) {
                var before = publicRows(c);
                assertEquals(18, db.studio().migrate().migrationsExecuted);
                assertEquals(0, db.studio().migrate().migrationsExecuted);
                assertEquals(before, publicRows(c));
            }
            auth.validate(); content.validate();
            assertEquals(0, auth.migrate().migrationsExecuted);
            assertEquals(0, content.migrate().migrationsExecuted);
        }
    }

    @Test void restrictionAndOutboxCommitOrRollBackTogether() throws Exception {
        try (var db = new WorldStudioPostgresFixture("coexist"); var conn = db.connect();
             var context = new AnnotationConfigApplicationContext()) {
            var dataSource = new org.springframework.jdbc.datasource.DriverManagerDataSource(
                db.url, System.getenv("TEST_WORLDSTUDIO_DATABASE_USER"), System.getenv("TEST_WORLDSTUDIO_DATABASE_PASSWORD"));
            context.getEnvironment().getPropertySources().addFirst(new MapPropertySource("test",
                java.util.Map.of("app.worldstudio.sample-world-link-enabled", "false")));
            context.registerBean("contentDataSource", DataSource.class, () -> dataSource);
            context.registerBean(tools.jackson.databind.json.JsonMapper.class, () -> tools.jackson.databind.json.JsonMapper.builder().build());
            context.register(WorldStudioConfig.class, ContentPersistenceConfig.class);
            context.refresh();
            var links = Mockito.mock(WorkWorldService.class);
            Mockito.when(links.linkedWorkIds(anyList())).thenReturn(java.util.Map.of());
            var service = new InternalWorldStudioService(
                context.getBean(StudioWorldRepository.class), context.getBean(WorldRevisionRepository.class), context.getBean(WorldDraftRepository.class),
                links, context.getBean("contentEntityManager", EntityManager.class), context.getBean(ContentEventOutboxRepository.class),
                context.getBean("worldStudioTransactionManager", PlatformTransactionManager.class),
                context.getBean("contentTransactionManager", PlatformTransactionManager.class));
            var worldId = UUID.randomUUID();
            var revisionId = UUID.randomUUID();
            conn.setAutoCommit(false);
            WorldStudioPostgresFixture.sql(conn, "INSERT INTO worldstudio.world (id, owner_subject) VALUES ('%s', '%s')".formatted(worldId, UUID.randomUUID()));
            WorldStudioPostgresFixture.sql(conn, "INSERT INTO worldstudio.world_revision (id, world_id, revision_no, name) VALUES ('%s', '%s', 1, '확정 이름')".formatted(revisionId, worldId));
            WorldStudioPostgresFixture.sql(conn, "UPDATE worldstudio.world_revision SET sealed = true WHERE id = '%s'".formatted(revisionId));
            WorldStudioPostgresFixture.sql(conn, "UPDATE worldstudio.world SET current_revision_id = '%s' WHERE id = '%s'".formatted(revisionId, worldId));
            WorldStudioPostgresFixture.sql(conn, "INSERT INTO worldstudio.world_draft (world_id, name) VALUES ('%s', '초안 이름')".formatted(worldId));
            conn.commit();
            conn.setAutoCommit(true);
            WorldStudioPostgresFixture.sql(conn, """
                ALTER TABLE public.content_event_outbox ADD CONSTRAINT blocked_test_notice
                CHECK (type <> 'content.operator.world-restricted')
                """);

            var failure = assertThrows(RuntimeException.class, () -> service.restrict(worldId, true));
            assertTrue(checkViolation(failure), failure.toString());
            assertEquals(java.util.List.of("false"), WorldStudioPostgresFixture.rows(conn,
                "SELECT restricted::text FROM worldstudio.world WHERE id = '%s'".formatted(worldId)));
            assertEquals(java.util.List.of(), WorldStudioPostgresFixture.rows(conn,
                "SELECT id::text FROM public.content_event_outbox WHERE target_id = '%s'".formatted(worldId)));

            WorldStudioPostgresFixture.sql(conn, "ALTER TABLE public.content_event_outbox DROP CONSTRAINT blocked_test_notice");
            assertEquals("확정 이름", service.restrict(worldId, true).getName());
            assertEquals(java.util.List.of("true:content.operator.world-restricted:확정 이름"), WorldStudioPostgresFixture.rows(conn, """
                SELECT w.restricted::text || ':' || o.type || ':' || o.detail_title
                FROM worldstudio.world w JOIN public.content_event_outbox o ON o.target_id = w.id::text
                WHERE w.id = '%s'
                """.formatted(worldId)));
        }
    }

    private static boolean checkViolation(Throwable failure) {
        for (var cursor = failure; cursor != null; cursor = cursor.getCause()) {
            if (cursor instanceof SQLException sql && "23514".equals(sql.getSQLState())) return true;
        }
        return false;
    }

    @Test void knownLegacyHistoryBlocksBeforeCreatingStudioSchema() throws Exception {
        try (var db = new WorldStudioPostgresFixture("independent"); var c = db.connect()) {
            WorldStudioPostgresFixture.sql(c, "CREATE TABLE public.flyway_schema_history(version text, script text, checksum integer, type text, success boolean)");
            WorldStudioPostgresFixture.sql(c, "INSERT INTO public.flyway_schema_history VALUES ('1','V1__initial_world_schema.sql',943880700,'SQL',true)");
            assertThrows(org.flywaydb.core.api.FlywayException.class, () -> db.studio().migrate());
            // V1 SQL의 과거 이력 검사가 실패시키므로 studio 테이블은 하나도 생기지 않는다(빈 schema/이력은 Flyway가 남길 수 있다).
            assertEquals("0", WorldStudioPostgresFixture.rows(c,
                "SELECT count(*) FROM pg_tables WHERE schemaname='worldstudio' AND tablename <> 'world_studio_schema_history'").getFirst());
        }
    }

    private Map<String, java.util.List<String>> publicRows(Connection c) throws Exception {
        var result = new java.util.TreeMap<String, java.util.List<String>>();
        for (var table : WorldStudioPostgresFixture.rows(c, "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")) {
            assertTrue(table.matches("[a-z_0-9]+"));
            result.put(table, WorldStudioPostgresFixture.rows(c, "SELECT to_jsonb(t)::text FROM public.\"" + table + "\" t ORDER BY to_jsonb(t)::text"));
        }
        return result;
    }
}
