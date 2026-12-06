package ai.storyfork.content.world.service

import ai.storyfork.content._common.exception.ContentFailure
import ai.storyfork.content.attachment.client.AttachmentStorageClient
import ai.storyfork.content.attachment.client.dto.AttachmentObjectPayload
import ai.storyfork.content.world.domain.WorldCoverFile
import ai.storyfork.content.world.domain.WorldNotFound
import ai.storyfork.content.world.domain.coverStorage
import ai.storyfork.content.world.service.dto.WorldCardImageResponse
import ai.storyfork.content.world.service.dto.WorldCoverImage
import ai.storyfork.content.world.studio.entity.SettingCardImage
import ai.storyfork.content.world.studio.repository.SettingCardImageRepository
import ai.storyfork.content.world.studio.repository.StudioWorldRepository
import ai.storyfork.content.world.studio.repository.lockAccessible
import java.util.UUID
import org.springframework.beans.factory.annotation.Qualifier
import org.springframework.stereotype.Service
import org.springframework.transaction.PlatformTransactionManager
import org.springframework.transaction.support.TransactionTemplate

/** 회원이 모든 세계관에 올릴 수 있는 설정 카드 이미지 수(NV-12). 올린 이미지를 지우지 않으므로(확정 버전이 옛 ID를 가리킬 수 있다) 늘어나는 양만 막는다. */
private const val MAX_IMAGES_PER_OWNER = 500

/**
 * 소유자가 올린 설정 카드 대표 이미지의 저장·읽기다(#401). 바이트는 세계관 표지와 같은 객체 저장소의 `world-card-images/<id>` 키에, [SettingCardImage](V8)에는 키와 형식만 둔다.
 * 올린 이미지는 바뀌거나 지워지지 않는다(교체는 새 이미지를 올리고 카드가 새 ID를 가리킴). 객체 저장소 실패는 [coverStorage]가 공개 실패(503 등)로 바꾼다. 공개 읽기는 [PublicWorldService]다.
 */
@Service
class WorldCardImageService(
    private val worlds: StudioWorldRepository, private val images: SettingCardImageRepository, private val storage: AttachmentStorageClient,
    @Qualifier("worldStudioTransactionManager") manager: PlatformTransactionManager,
) {
    private val transaction = TransactionTemplate(manager)
    private fun <T : Any> tx(action: () -> T): T = transaction.execute { action() }
    // ponytail: 이 프로세스 안에서만 한도 재확인과 행 기록을 한 줄로 세운다(개수·저장 두 문장뿐인 짧은 구간). Content 인스턴스가 여럿이면 Postgres advisory lock으로 바꾼다.
    private val saveLock = Any()
    private fun full() = ContentFailure(409, "설정 카드 이미지는 최대 ${MAX_IMAGES_PER_OWNER}개까지 올릴 수 있어요.", "WORLD_CARD_IMAGE_LIMIT")

    /**
     * 이미지를 저장하고 새 ID를 돌려준다. 소유 세계관인지 먼저 확인하고(잠금은 짧은 트랜잭션뿐) 객체를 저장한 **뒤에** DB 행을 만든다.
     * 행이 먼저면 카드가 가리킬 수 있는데 바이트가 없는 이미지가 생길 수 있다.
     * 회원이 모든 세계관에 올린 이미지 수가 [MAX_IMAGES_PER_OWNER]이면 409다(NV-12). 올린 이미지는 지우지 않으므로 늘어나는 양만 막는다.
     * ponytail: DB 기록이 실패하면 객체가 객체 저장소에 남는다(어떤 행도 가리키지 않는다). 정리는 운영자 몫이고 보상 트랜잭션은 두지 않는다.
     * 같은 회원의 동시 업로드가 둘 다 첫 확인을 지날 수 있어(세계관 잠금은 세계관 하나만 직렬화한다) 행을 기록하기 직전에 잠금 안에서 다시 세고, 넘치면 올린 객체를 지우고 409다.
     */
    fun put(worldId: UUID, subject: UUID, image: WorldCoverFile): WorldCardImageResponse {
        tx {
            worlds.lockAccessible(worldId, subject) ?: throw WorldNotFound()
            if (images.countOfOwner(subject) >= MAX_IMAGES_PER_OWNER) throw full()
        }
        val id = UUID.randomUUID()
        val key = "world-card-images/$id"
        coverStorage { storage.upload(key, AttachmentObjectPayload(image.bytes, image.contentType)) }
        val saved = synchronized(saveLock) {
            tx { (images.countOfOwner(subject) < MAX_IMAGES_PER_OWNER).also { if (it) images.save(SettingCardImage(id, worldId, key, image.contentType)) } }
        }
        if (!saved) {
            runCatching { storage.delete(key) } // 정리 실패는 위 ponytail처럼 운영자 몫이다.
            throw full()
        }
        return WorldCardImageResponse(id, image.contentType)
    }

    /** 소유자에게 저장된 이미지를 돌려준다. 남의·지운 세계관은 404(WorldNotFound), 없는 ID·다른 세계관의 ID는 404(ContentFailure)다. */
    fun read(worldId: UUID, subject: UUID, imageId: UUID): WorldCoverImage {
        val row = tx {
            worlds.findById(worldId).orElse(null)?.takeIf { (it.ownerSubject == subject || ai.storyfork.content.auth.config.operatorReading()) && it.deletedAt == null } ?: throw WorldNotFound()
            images.findById(imageId).orElse(null)?.takeIf { it.worldId == worldId } ?: throw ContentFailure(404, "카드 이미지를 찾을 수 없습니다.")
        }
        return WorldCoverImage(coverStorage { storage.read(row.objectKey).bytes }, row.contentType)
    }
}
