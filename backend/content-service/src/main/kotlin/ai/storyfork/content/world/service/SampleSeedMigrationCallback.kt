package ai.storyfork.content.world.service

import java.security.MessageDigest
import java.util.UUID
import org.flywaydb.core.api.callback.Callback
import org.flywaydb.core.api.callback.Context
import org.flywaydb.core.api.callback.Event
import org.springframework.core.io.ClassPathResource
import tools.jackson.databind.json.JsonMapper

internal data class SampleWorldManifest(val inputHash: String, val worlds: List<SampleWorld>)
internal fun loadSampleWorlds(mapper: JsonMapper): SampleWorldManifest {
    val bytes = ClassPathResource("sample-worlds.json").inputStream.use { it.readBytes() }
    val hash = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
    val worlds = mapper.readValue(bytes, Array<SampleWorld>::class.java).toList()
    require(worlds.map { it.workId }.distinct().size == worlds.size && worlds.map { it.worldId }.distinct().size == worlds.size)
    return SampleWorldManifest(hash, worlds)
}

/** V16의 같은 트랜잭션에서 비어 있던 Content의 새 샘플만 복구 가능한 시더 상태로 예약한다. */
internal class SampleSeedMigrationCallback(private val mapper: JsonMapper) : Callback {
    private var empty = false
    override fun getCallbackName() = "fresh-sample-worlds"
    override fun supports(event: Event, context: Context?) = context?.migrationInfo?.script == "V16__sample_content.sql" &&
        (event == Event.BEFORE_EACH_MIGRATE || event == Event.AFTER_EACH_MIGRATE)
    override fun canHandleInTransaction(event: Event, context: Context) = true

    override fun handle(event: Event, context: Context) {
        val connection = context.connection
        check(!connection.autoCommit) { "샘플 예약은 마이그레이션 트랜잭션이 필요합니다." }
        if (event == Event.BEFORE_EACH_MIGRATE) {
            connection.createStatement().use { statement ->
                statement.execute("LOCK TABLE work, world IN SHARE ROW EXCLUSIVE MODE")
                statement.executeQuery("SELECT NOT EXISTS (SELECT 1 FROM work) AND NOT EXISTS (SELECT 1 FROM world)").use { rows ->
                    check(rows.next());empty = rows.getBoolean(1)
                }
            }
            return
        }
        if (!empty) return
        val manifest = loadSampleWorlds(mapper)
        val marker = sampleCreationHash(manifest.inputHash)
        connection.prepareStatement("""INSERT INTO worldstudio.world (id, owner_subject)
            SELECT ?, ? WHERE EXISTS (SELECT 1 FROM work WHERE id = ? AND owner_id = ? AND revision = 0)
            ON CONFLICT (id) DO NOTHING""").use { worlds ->
            connection.prepareStatement("INSERT INTO worldstudio.world_draft (world_id, name, description) VALUES (?, ?, ?)").use { drafts ->
                connection.prepareStatement("INSERT INTO worldstudio.relationship_state (world_id, creation_hash, request_key, request_hash) VALUES (?, ?, ?, ?)").use { states ->
                    for (sample in manifest.worlds) {
                        val owner = UUID.fromString(sample.ownerId)
                        worlds.setObject(1, sample.worldId);worlds.setObject(2, owner);worlds.setString(3, sample.workId);worlds.setString(4, sample.ownerId)
                        if (worlds.executeUpdate() == 0) continue
                        drafts.setObject(1, sample.worldId);drafts.setString(2, sample.name);drafts.setString(3, sample.description);drafts.executeUpdate()
                        states.setObject(1, sample.worldId);states.setString(2, marker);states.setString(3, sampleCreateKey(sample.worldId));states.setString(4, marker);states.executeUpdate()
                    }
                }
            }
        }
    }
}
