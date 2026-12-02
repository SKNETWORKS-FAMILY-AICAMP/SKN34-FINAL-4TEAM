package ai.storyfork.content.world.service

import ai.storyfork.content._common.exception.ContentFailure
import ai.storyfork.content.work.service.WorkWorldService
import ai.storyfork.content.world.service.dto.CardPayload
import ai.storyfork.content.world.service.dto.RelationshipPayload
import java.util.UUID
import org.slf4j.LoggerFactory
import org.springframework.beans.factory.annotation.Value
import org.springframework.boot.context.event.ApplicationReadyEvent
import org.springframework.context.event.EventListener
import org.springframework.core.annotation.Order
import org.springframework.stereotype.Component
import tools.jackson.databind.json.JsonMapper

/**
 * Fork는 세계관(WorldStudio)이 연결된 원작에서만 만든다(2026-11-27). 서버 시작 시 [sample-worlds.json]의 11개 샘플 작품에
 * 소유자 소유의 비공개 세계관을 만들어 연결한다. 리소스는 infrastructure/sample-data/sample_worlds.py가 CSV·시연 세계관에서 렌더한다(관계 정본이 Neo4j라 SQL로는 만들 수 없고,
 * 샘플 소유자는 로그인이 꺼져 있어 seed.py(HTTP)로도 이을 수 없다). 기존 [WorldStudioService]의 편집·확정과 [SampleWorldLinker]의 잠금 검사를 쓴다.
 *
 * V16이 빈 Content에 샘플을 넣으며 예약한 세계관만 대상이다. 같은 입력과 저장 영수증이 일치해야 중단된 단계를 재개하고, 작가가 편집한 경우는 보류한다.
 * 연결은 확정 뒤 작품과 세계관을 잠그고 둘 다 바뀌지 않았을 때만 한다.
 */
@Component
class SampleWorldSeeder(
    private val studio: WorldStudioService, private val links: WorkWorldService, private val linker: SampleWorldLinker, private val mapper: JsonMapper,
    @Value("\${app.worldstudio.sample-world-link-enabled:true}") private val enabled: Boolean,
) {
    private val log = LoggerFactory.getLogger(SampleWorldSeeder::class.java)

    @EventListener(ApplicationReadyEvent::class)
    @Order(-1)
    fun seed() {
        if (!enabled) return
        val manifest = try { loadSampleWorlds(mapper) } catch (e: Exception) { log.error("샘플 세계관 리소스 읽기 실패: {}: {}", e.javaClass.simpleName, e.message); return }
        for (world in manifest.worlds) {
            try { link(world, manifest.inputHash) } catch (e: Exception) { log.error("샘플 세계관 연결 실패 work={}: {}: {}", world.slug, e.javaClass.simpleName, e.message) }
        }
    }

    internal fun load(): List<SampleWorld> = loadSampleWorlds(mapper).worlds

    internal fun link(world: SampleWorld, inputHash: String = loadSampleWorlds(mapper).inputHash) {
        val linked = try { links.linkedWorldId(world.workId, world.ownerId) }
            catch (e: ContentFailure) {
                if (e.status != 404) throw e
                studio.resumeSample(world, inputHash)?.takeIf { it.pending }?.let { studio.editSample(world, inputHash, it.nextStep) }
                log.debug("샘플 작품이 없거나 소유자가 달라 건너뜁니다 work={}", world.slug); return
            }
        val position = studio.resumeSample(world, inputHash)
            ?: run { log.warn("새 샘플 예약이 없거나 편집되어 연결을 보류합니다 work={}", world.slug); return }
        if (linked != null && !position.pending) return
        if (position.pending && (position.claimed || linked != null)) {
            studio.editSample(world, inputHash, position.nextStep)
            return
        }
        if (position.savedRevision == null) {
            for (index in position.nextStep until world.steps.size) {
                studio.editSample(world, inputHash, index)
                if (studio.resumeSample(world, inputHash) == null) return
            }
            studio.saveSample(world, inputHash)
        }
        val saved = studio.resumeSample(world, inputHash)?.savedRevision
            ?: run { log.warn("샘플 확정 상태가 달라 연결을 보류합니다 work={}", world.slug); return }
        if (!linker.link(world, inputHash, saved)) {
            log.warn("작품이나 세계관이 변경되어 샘플 연결을 보류합니다 work={}", world.slug); return
        }
        log.info("샘플 세계관을 연결했습니다 work={} world={}", world.slug, world.worldId)
    }
}

/** [sample-worlds.json]의 세계관 하나: 연결할 샘플 작품·소유자와 세계관 id·이름, 차례로 저장할 단계들이다. */
internal data class SampleWorld(val slug: String, val workId: String, val ownerId: String, val worldId: UUID, val name: String, val description: String, val steps: List<SampleWorldStep>)

/** 초안 편집 한 번이다. [episode]는 [relationships]가 그 회차 시점이라는 뜻이고 [relationshipEpisodes]는 관계별 'N화부터'다([EditWorldDraftRequest]와 같다). */
internal data class SampleWorldStep(val episode: Int?, val cards: List<CardPayload>, val relationships: List<RelationshipPayload>, val relationshipEpisodes: Map<UUID, Int> = emptyMap())
