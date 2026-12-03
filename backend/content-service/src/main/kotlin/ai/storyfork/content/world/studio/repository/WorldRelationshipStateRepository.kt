package ai.storyfork.content.world.studio.repository

import ai.storyfork.content.world.studio.entity.WorldRelationshipState
import java.util.UUID
import org.springframework.data.jpa.repository.JpaRepository
import org.springframework.data.jpa.repository.Query
import org.springframework.data.repository.query.Param

interface WorldRelationshipStateRepository:JpaRepository<WorldRelationshipState,UUID> {
    @Query("select (count(c) > 0) from SampleSeedCompletion c where c.worldId = :world")
    fun sampleSeedCompleted(@Param("world") world:UUID):Boolean
}
