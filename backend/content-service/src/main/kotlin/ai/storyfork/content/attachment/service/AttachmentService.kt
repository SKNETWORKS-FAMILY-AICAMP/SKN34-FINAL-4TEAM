package ai.storyfork.content.attachment.service

import ai.storyfork.content.attachment.client.AttachmentStorageClient
import ai.storyfork.content.attachment.client.dto.AttachmentObjectPayload
import ai.storyfork.content.attachment.domain.AttachmentFailure
import ai.storyfork.content.attachment.entity.ContentImage
import ai.storyfork.content.attachment.entity.SettingAttachment
import ai.storyfork.content.attachment.helper.AttachmentUploadHelper
import ai.storyfork.content.attachment.helper.CoverThumbnail
import ai.storyfork.content.attachment.repository.AttachmentSettingRepository
import ai.storyfork.content.attachment.repository.ContentImageRepository
import ai.storyfork.content.attachment.repository.ImageWorkRepository
import ai.storyfork.content.attachment.repository.SettingAttachmentRepository
import ai.storyfork.content.attachment.service.dto.*
import ai.storyfork.content.imagegeneration.client.CoverModerationClient
import ai.storyfork.content.work.service.WorkService
import ai.storyfork.content.episode.service.EpisodeService
import java.util.UUID
import org.slf4j.LoggerFactory
import org.springframework.beans.factory.annotation.Qualifier
import org.springframework.dao.DataAccessException
import org.springframework.stereotype.Service
import org.springframework.transaction.TransactionException
import org.springframework.transaction.support.TransactionTemplate

/** 설정 문서·카드 하나에 붙일 수 있는 일반 파일(FILE) 수. 이미지 10개 한도와 따로 센다. 회원 전체 저장량 한도가 아니다(NV-11). */
private const val MAX_FILES = 30

@Service
class AttachmentService(
    private val settings: AttachmentSettingRepository,
    private val attachments: SettingAttachmentRepository,
    private val images: ContentImageRepository,
    private val works: ImageWorkRepository,
    private val content: WorkService,
    private val episodeService: EpisodeService,
    private val storage: AttachmentStorageClient,
    @Qualifier("attachmentTransactions") private val transactions: TransactionTemplate,
    private val imageEpisodes: ai.storyfork.content.attachment.repository.ImageEpisodeRepository,
    private val coverModeration: CoverModerationClient,
) {
    private val log = LoggerFactory.getLogger(javaClass)
    private fun missingSettingAttachment(): Nothing = throw AttachmentFailure(404, "ATTACHMENT_NOT_FOUND", "설정 또는 첨부를 찾을 수 없어요.")
    /** [card]이면 세계관 카드(#735)다: [CardAttachmentService]가 세계관 소유·지우지 않은 카드를 이미 확인했으므로 카드 ID를 그대로 대상으로 쓴다. */
    private fun ownedSetting(workId: String, settingId: String, owner: String, card: Boolean = false): String {
        if (owner.isBlank() || owner.length > 200) throw AttachmentFailure(401, "ATTACHMENT_UNAUTHENTICATED", "인증이 필요해요.")
        if (card) return settingId
        // 소프트 삭제한 작품의 설정 첨부는 새 행위에서 제외한다(DEC-42).
        val acting = actingOwner(workId, owner)
        works.lockOwned(workId, acting)?.takeIf { it.deletedAt == null } ?: missingSettingAttachment()
        return settings.lockOwnedLocal(workId, settingId, acting)?.id ?: missingSettingAttachment()
    }
    private fun find(id: String, documentId: String, card: Boolean) =
        (if (card) attachments.findByIdAndWorldCardId(id, documentId) else attachments.findByIdAndSettingDocumentId(id, documentId)) ?: missingSettingAttachment()
    private fun response(a: SettingAttachment, work: String, setting: String) = AttachmentResponse(a.id, a.filename, a.mediaType, a.kind, a.byteSize, a.createdAt,
        if (a.worldCardId != null) "/api/v1/world-studios/$work/cards/$setting/attachments/${a.id}/content" else "/api/v1/works/$work/settings/$setting/attachments/${a.id}/content")
    /** 교체는 같은 종류끼리면 개수가 늘지 않으므로 검사하지 않는다. 이미지는 10개, 일반 파일은 [MAX_FILES]개까지다. */
    private fun limit(document: String, kind: String, previousKind: String? = null, card: Boolean = false) {
        if (kind == previousKind) return
        val count = if (card) attachments.countByWorldCardIdAndKind(document, kind) else attachments.countBySettingDocumentIdAndKind(document, kind)
        if (kind == "IMAGE" && count >= 10)
            throw AttachmentFailure(409, "ATTACHMENT_IMAGE_LIMIT", "설정 이미지는 최대 10개까지 추가할 수 있어요.")
        if (kind == "FILE" && count >= MAX_FILES)
            throw AttachmentFailure(409, "ATTACHMENT_FILE_LIMIT", "참고 파일은 최대 ${MAX_FILES}개까지 추가할 수 있어요.")
    }
    private fun <T : Any> settingTransaction(action: () -> T): T = try {
        requireNotNull(transactions.execute { action() })
    } catch (_: DataAccessException) {
        throw AttachmentFailure(503, "ATTACHMENT_DATABASE_FAILURE", "첨부 정보를 저장하거나 조회하지 못했어요.")
    } catch (_: TransactionException) {
        throw AttachmentFailure(503, "ATTACHMENT_DATABASE_FAILURE", "첨부 정보를 저장하거나 조회하지 못했어요.")
    }

    /** 파일을 읽기 전에 소유 설정인지 확인한다. 잠금은 이 조회 트랜잭션 동안만 잡고 파일 처리 전에 풀린다. 저장 전 재확인은 각 업로드 메서드가 유지한다. */
    fun requireSettingUploadAccess(work: String, setting: String, owner: String) { settingTransaction { ownedSetting(work, setting, owner) } }

    // ponytail: same-setting reads/writes serialize through S3 I/O; split read locking only if measured contention warrants it.
    fun listSettingAttachments(work: String, setting: String, owner: String, card: Boolean = false) = settingTransaction {
        val document = ownedSetting(work, setting, owner, card)
        AttachmentListResponse((if (card) attachments.findAllByWorldCardIdOrderByCreatedAtAscIdAsc(document) else attachments.findAllBySettingDocumentIdOrderByCreatedAtAscIdAsc(document))
            .map { response(it, work, setting) })
    }
    fun readSettingAttachment(work: String, setting: String, id: String, owner: String, card: Boolean = false) = settingTransaction {
        response(find(id, ownedSetting(work, setting, owner, card), card), work, setting)
    }
    fun downloadSettingAttachment(work: String, setting: String, id: String, owner: String, card: Boolean = false) = settingTransaction {
        val attachment = find(id, ownedSetting(work, setting, owner, card), card)
        val bytes = readObject(attachment).bytes
        AttachmentDownloadResult(response(attachment, work, setting), bytes)
    }
    fun createSettingAttachment(work: String, setting: String, owner: String, payload: AttachmentUploadPayload, card: Boolean = false) = settingTransaction {
        val document = ownedSetting(work, setting, owner, card)
        limit(document, payload.kind, card = card)
        val key = "setting-attachments/${UUID.randomUUID()}"
        storage.upload(key, AttachmentObjectPayload(payload.bytes, payload.mediaType))
        val attachment = attachments.saveAndFlush(SettingAttachment(settingDocumentId=document.takeUnless { card }, worldCardId=document.takeIf { card }, objectKey=key, filename=payload.filename,
            mediaType=payload.mediaType, kind=payload.kind, byteSize=payload.bytes.size.toLong()))
        response(attachment, work, setting)
    }
    /** 파일명만 DB에서 바꾼다. 확장자가 형식을 정하므로 대소문자만 무시하고 그대로 두며, 저장소 객체·미디어 형식·크기는 건드리지 않는다. */
    fun renameSettingAttachment(work: String, setting: String, id: String, owner: String, request: AttachmentRenameRequest, card: Boolean = false) = settingTransaction {
        val attachment = find(id, ownedSetting(work, setting, owner, card), card)
        val name = request.filename
        fun extension(value: String) = value.substringAfterLast('.', "").lowercase()
        if (name == null || !AttachmentUploadHelper.validFilename(name) || extension(name) != extension(attachment.filename))
            throw AttachmentFailure(422, "ATTACHMENT_INVALID", "파일명을 확인해 주세요. 확장자는 바꿀 수 없어요.")
        attachment.filename = name
        response(attachments.saveAndFlush(attachment), work, setting)
    }
    fun replaceSettingAttachment(work: String, setting: String, id: String, owner: String, payload: AttachmentUploadPayload, card: Boolean = false): AttachmentResponse {
        var previousKey: String? = null
        var backup: AttachmentObjectPayload? = null
        try {
            return settingTransaction {
                val document = ownedSetting(work, setting, owner, card)
                val attachment = find(id, document, card)
                limit(document, payload.kind, attachment.kind, card)
                val oldKey = attachment.objectKey
                val oldObject = readObject(attachment)
                val key = "setting-attachments/${UUID.randomUUID()}"
                storage.upload(key, AttachmentObjectPayload(payload.bytes, payload.mediaType))
                attachment.objectKey=key; attachment.filename=payload.filename; attachment.mediaType=payload.mediaType
                attachment.kind=payload.kind; attachment.byteSize=payload.bytes.size.toLong()
                attachments.saveAndFlush(attachment)
                previousKey=oldKey; backup=oldObject
                storage.delete(oldKey)
                response(attachment, work, setting)
            }
        } catch (e: RuntimeException) { restore(previousKey, backup); throw e }
    }
    fun deleteSettingAttachment(work: String, setting: String, id: String, owner: String, card: Boolean = false) {
        var previousKey: String? = null
        var backup: AttachmentObjectPayload? = null
        try {
            settingTransaction {
                val attachment = find(id, ownedSetting(work, setting, owner, card), card)
                val oldObject = readObject(attachment)
                attachments.delete(attachment); attachments.flush()
                previousKey=attachment.objectKey; backup=oldObject
                storage.delete(attachment.objectKey)
            }
        } catch (e: RuntimeException) { restore(previousKey, backup); throw e }
    }
    private fun readObject(attachment: SettingAttachment): AttachmentObjectPayload {
        val bytes = storage.read(attachment.objectKey).bytes
        if (bytes.size.toLong() != attachment.byteSize) throw AttachmentFailure(503, "ATTACHMENT_STORAGE_FAILURE", "첨부 파일의 저장 상태를 확인해 주세요.")
        return AttachmentObjectPayload(bytes, attachment.mediaType)
    }
    private fun restore(key: String?, backup: AttachmentObjectPayload?) {
        if (key == null || backup == null) return
        // ponytail: bounded in-memory compensation, not distributed atomicity; process loss or a failed restore requires operator reconciliation.
        // Keep the new unique object on an ambiguous DB outcome so neither possible committed reference is destroyed.
        try { storage.upload(key, backup) } catch (_: RuntimeException) {
            throw AttachmentFailure(503, "ATTACHMENT_RECOVERY_REQUIRED", "첨부 복구를 완료하지 못했어요. 재시도 전에 운영자 확인이 필요해요.")
        }
    }

    private fun missingImage(): Nothing = throw AttachmentFailure(404, "IMAGE_NOT_FOUND", "이미지를 찾을 수 없어요.")
    private fun <T : Any> imageTransaction(action: () -> T): T = try { requireNotNull(transactions.execute { action() }) }
    catch (_: DataAccessException) { throw AttachmentFailure(503, "IMAGE_DATABASE_FAILURE", "이미지 정보를 저장하거나 조회하지 못했어요.") }
    catch (_: TransactionException) { throw AttachmentFailure(503, "IMAGE_DATABASE_FAILURE", "이미지 정보를 저장하거나 조회하지 못했어요.") }
    private fun ownedWork(work: String, owner: String) {
        if (owner.isBlank()) throw AttachmentFailure(401, "IMAGE_UNAUTHENTICATED", "인증이 필요해요.")
        works.lockOwned(work, actingOwner(work, owner))?.takeIf { it.deletedAt == null } ?: missingImage()
    }
    /** 운영자의 조회는 소유 쿼리를 작품 소유자 ID로 확인한다(사용자 결정 2026-11-23). */
    private fun actingOwner(work: String, caller: String) =
        if (ai.storyfork.content.auth.config.operatorReading()) works.findById(work).map { it.ownerId }.orElse(caller) else caller
    /** 파일을 읽기 전에 소유 작품인지 확인한다. 잠금은 이 조회 트랜잭션 동안만 잡고 파일 처리 전에 풀린다. 저장 전 재확인은 각 업로드 메서드가 유지한다. */
    fun requireWorkUploadAccess(work: String, owner: String) { imageTransaction { ownedWork(work, owner); true } }
    private fun cover(work: String) = images.findByWorkIdAndEpisodeNo(work, 0).singleOrNull() ?: missingImage()
    private fun response(image: ContentImage, work: String = image.workId) = AttachmentResponse(image.id, image.filename, image.mediaType, "IMAGE", image.byteSize, image.createdAt,
        if (image.episodeNo == 0) "/api/v1/works/$work/cover/content" else "/api/v1/works/$work/episodes/${image.episodeNo}/images/${image.id}/content")
    private fun imageBytes(image: ContentImage): ByteArray = storage.read(image.objectKey).bytes.also {
        if (it.size.toLong() != image.byteSize) throw AttachmentFailure(503, "IMAGE_STORAGE_FAILURE", "이미지 저장 상태를 확인해 주세요.")
    }
    private fun imagePayload(payload: AttachmentUploadPayload) = payload.also {
        if (it.kind != "IMAGE") throw AttachmentFailure(422, "IMAGE_INVALID", "표지와 본문에는 PNG 또는 JPEG 이미지만 사용할 수 있어요.")
    }
    fun readCover(work: String, owner: String) = imageTransaction { ownedWork(work, owner); response(cover(work)) }
    fun downloadCover(work: String, owner: String?, public: Boolean, size: String? = null): AttachmentDownloadResult {
        // 공개 작품이 아니면 404다. 작가명(Core 조회)이 필요 없으므로 publicRead 대신 이름 없는 확인을 쓴다.
        val thumb = CoverThumbnail.requested(size)
        if (public) content.publicEpisodes(work)
        val image = imageTransaction { if (!public) ownedWork(work, owner ?: ""); cover(work) }
        if (!thumb) return AttachmentDownloadResult(response(image), imageBytes(image))
        val bytes = CoverThumbnail.read(storage, image.objectKey) { imageBytes(image) }
        val meta = response(image)
        return AttachmentDownloadResult(meta.copy(filename = "cover.jpg", mediaType = "image/jpeg", byteSize = bytes.size.toLong()), bytes)
    }
    fun putCover(work: String, owner: String, loadPayload: () -> AttachmentUploadPayload): AttachmentResponse {
        requireWorkUploadAccess(work, owner)
        val data = imagePayload(loadPayload())
        coverModeration.check(data.bytes, data.mediaType)
        var superseded: String? = null
        val saved = imageTransaction {
            ownedWork(work, owner)
            val previous = images.findByWorkIdAndEpisodeNo(work, 0).singleOrNull()
            superseded = previous?.objectKey
            val key = "work-covers/${UUID.randomUUID()}"
            storage.upload(key, AttachmentObjectPayload(data.bytes, data.mediaType))
            val image = previous ?: ContentImage(workId = work)
            image.objectKey = key; image.filename = data.filename; image.mediaType = data.mediaType; image.byteSize = data.bytes.size.toLong()
            images.saveAndFlush(image)
            response(image)
        }
        superseded?.let(::discard)
        return saved
    }
    fun deleteCover(work: String, owner: String) {
        discard(imageTransaction { ownedWork(work, owner); val image = cover(work); images.delete(image); images.flush(); image.objectKey })
    }
    /**
     * 표지 교체·삭제가 커밋된 **뒤에** 그 표지 객체를 지운다(NV-11). 커밋이 실패하면 여기까지 오지 않아 객체가 남고, 삭제 실패는 로그만 남긴다([ai.storyfork.content.world.service.WorldCoverService]와 같다).
     * ponytail: 남은 객체는 운영자가 DB 키와 버킷을 대조해 정리한다(자동 정리 없음).
     */
    private fun discard(key: String) {
        try { storage.delete(key) } catch (e: RuntimeException) { log.warn("표지 객체를 지우지 못해 남겨 둡니다: {} ({})", key, e.message) }
    }
    /** EPUB 가져오기는 검증한 이미지와 대체 텍스트를 전달한다. */
    fun createEpisodeImage(work: String, number: Int, owner: String, payload: AttachmentUploadPayload, altText: String = ""): AttachmentResponse =
        createEpisodeImage(work, number, owner, altText) { payload }

    internal fun createEpisodeImage(work: String, number: Int, owner: String, altText: String = "", loadPayload: () -> AttachmentUploadPayload): AttachmentResponse {
        // 회차 ID는 접근 확인(read)보다 먼저 잡는다. 그 뒤 삭제·같은 번호 재생성이 일어나면 잠금 안 재확인에서 ID가 달라져 거절된다.
        val episodeId = imageEpisodes.findByWorkIdAndSequence(work, number)?.id
        val episode = episodeService.read(work, owner, number)
        if (episode.inherited) throw AttachmentFailure(403, "IMAGE_INHERITED", "원작 기준 회차에는 이미지를 추가할 수 없어요.")
        if (episodeId == null) missingImage()
        val payload = loadPayload()
        return imageTransaction {
            ownedWork(work, owner)
            // 번호를 재사용한 새 회차에 이전 회차의 이미지가 저장되지 않도록 ID를 비교한다.
            if (imageEpisodes.findByWorkIdAndSequence(work, number)?.id != episodeId) missingImage()
            val data = imagePayload(payload)
            val alt = AttachmentUploadHelper.validAltText(altText) ?: invalidAltText()
            if (images.countByWorkIdAndEpisodeNo(work, number) >= 10) throw AttachmentFailure(409, "IMAGE_LIMIT", "회차 이미지는 최대 10개까지 추가할 수 있어요.")
            val key = "episode-images/${UUID.randomUUID()}"
            storage.upload(key, AttachmentObjectPayload(data.bytes, data.mediaType))
            response(images.saveAndFlush(ContentImage(workId = work, episodeNo = number, objectKey = key, filename = data.filename, mediaType = data.mediaType, byteSize = data.bytes.size.toLong(), altText = alt)))
        }
    }

    private fun invalidAltText(): Nothing = throw AttachmentFailure(422, "IMAGE_INVALID", "대체 텍스트는 300자 이하의 한 줄로 입력해 주세요.")
    private fun episodeImage(image: ContentImage, work: String, number: Int, body: String) = EpisodeImageResponse(image.id, image.filename, image.mediaType, image.byteSize, image.altText,
        image.createdAt, "/api/v1/works/$work/episodes/$number/images/${image.id}/content", "[[image:${image.id}]]" in body)

    /** 소유자의 이 작품·회차 이미지 목록(생성 순)이다. 상속 회차는 빈 목록이고 referenced는 현재 초안 본문에 표식이 있는지다. */
    fun listEpisodeImages(work: String, number: Int, owner: String): EpisodeImageListResponse {
        val episode = episodeService.read(work, owner, number)
        if (episode.inherited) return EpisodeImageListResponse(emptyList())
        return EpisodeImageListResponse(imageTransaction {
            images.findAllByWorkIdAndEpisodeNoOrderByCreatedAtAscIdAsc(work, number).map { episodeImage(it, work, number, episode.draft.body) }
        })
    }

    /** 이 작품·회차 이미지의 대체 텍스트만 바꾼다. 앞뒤 공백을 떼고 0~300자·제어 문자 없음만 허용하며, 다른 작품·회차의 이미지는 404다. */
    fun updateEpisodeImageAltText(work: String, number: Int, id: String, owner: String, request: EpisodeImageAltTextRequest): EpisodeImageResponse {
        val episode = episodeService.read(work, owner, number)
        return imageTransaction {
            ownedWork(work, owner)
            val image = images.findById(id).orElse(null)?.takeIf { it.workId == work && it.episodeNo == number } ?: missingImage()
            image.altText = AttachmentUploadHelper.validAltText(request.altText) ?: invalidAltText()
            episodeImage(images.saveAndFlush(image), work, number, episode.draft.body)
        }
    }

    /** 공개 작품의 발행본 본문이 참조하고 공개 이미지 규칙이 허용하는 이미지의 대체 텍스트만 본문 순서대로 반환한다. 작가명(Core 조회)이 필요 없어 publicRead 대신 이름 없는 확인을 쓴다. */
    fun publicEpisodeImageAltTexts(work: String, number: Int): PublicEpisodeImageListResponse {
        val body = content.publicEpisodes(work).firstOrNull { it.number == number }?.body ?: return PublicEpisodeImageListResponse(emptyList())
        val ids = Regex("\\[\\[image:([^\\]]+)\\]\\]").findAll(body).map { it.groupValues[1] }.distinct().toList()
        if (ids.isEmpty()) return PublicEpisodeImageListResponse(emptyList())
        val found = imageTransaction { images.findAllById(ids).associateBy { it.id } }
        return PublicEpisodeImageListResponse(ids.mapNotNull { found[it] }.filter { episodeService.permitsImageReference(work, number, it) }.map { PublicEpisodeImageResponse(it.id, it.altText) })
    }
    /**
     * 원고 가져오기에서 올렸지만 본문 저장에 실패한 이미지를 지운다. 초안이나 저장 버전 본문이 참조하는 이미지는 지우지 않아
     * 저장 버전의 불변성을 지킨다. 저장소 객체 삭제 실패는 그대로 던지며 호출자가 로그만 남긴다.
     */
    fun discardUnreferencedEpisodeImage(work: String, number: Int, id: String, owner: String) {
        val episode = episodeService.read(work, owner, number)
        val marker = "[[image:$id]]"
        if (marker in episode.draft.body || episode.versions.any { marker in it.body }) return
        val key = imageTransaction {
            ownedWork(work, owner)
            val image = images.findById(id).orElse(null)?.takeIf { it.workId == work && it.episodeNo == number } ?: return@imageTransaction ""
            images.delete(image); images.flush()
            image.objectKey
        }
        if (key.isNotEmpty()) storage.delete(key)
    }
    fun downloadEpisodeImage(work: String, number: Int, id: String, owner: String?, public: Boolean): AttachmentDownloadResult {
        val marker = "[[image:$id]]"
        // Public access is granted by the exact existing published body, never by a guessed image ID or a draft.
        val referenced = if (public) {
            content.publicEpisodes(work).any { it.number == number && marker in it.body }
        } else {
            val episode = episodeService.read(work, owner ?: "", number)
            episode.inherited && marker in episode.draft.body
        }
        if (public && !referenced) missingImage()
        return imageTransaction {
            val image = images.findById(id).orElse(null) ?: missingImage()
            if (!episodeService.permitsImageReference(work, number, image) || (image.workId != work && !referenced)) missingImage()
            AttachmentDownloadResult(response(image, work), imageBytes(image))
        }
    }
}
