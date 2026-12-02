package ai.storyfork.content.world.studio.entity

import jakarta.persistence.Column
import jakarta.persistence.Entity
import jakarta.persistence.Id
import jakarta.persistence.Table
import java.util.UUID

@Entity
@Table(name="sample_seed_completion",schema="worldstudio")
class SampleSeedCompletion(@Id @Column(name="world_id") val worldId:UUID)
