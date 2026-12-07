package ai.storyfork.content.attachment.helper

import ai.storyfork.content.attachment.client.AttachmentStorageClient
import ai.storyfork.content.attachment.client.dto.AttachmentObjectPayload
import ai.storyfork.content.attachment.domain.AttachmentFailure
import java.awt.Color
import java.awt.RenderingHints
import java.awt.image.BufferedImage
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import javax.imageio.IIOImage
import javax.imageio.ImageIO
import javax.imageio.ImageWriteParam
import org.slf4j.LoggerFactory

/** 표지 목록용 JPEG 썸네일. 파생 키는 원본 객체 키에 `.thumb.jpg`를 붙인다. */
object CoverThumbnail {
    private const val MAX_WIDTH = 480
    private const val QUALITY = 0.85f
    private val log = LoggerFactory.getLogger(CoverThumbnail::class.java)

    fun requested(size: String?): Boolean = when (size) {
        null -> false
        "thumb" -> true
        else -> throw AttachmentFailure(422, "IMAGE_INVALID", "size는 thumb만 사용할 수 있어요.")
    }

    fun read(storage: AttachmentStorageClient, key: String, original: () -> ByteArray): ByteArray {
        val thumbKey = "$key.thumb.jpg"
        storage.readOptional(thumbKey)?.bytes?.let { return it }
        val bytes = encode(original())
        try {
            storage.upload(thumbKey, AttachmentObjectPayload(bytes, "image/jpeg"))
        } catch (e: RuntimeException) {
            log.warn("표지 썸네일 저장 실패: {} ({})", thumbKey, e.message)
        }
        return bytes
    }

    private fun encode(source: ByteArray): ByteArray {
        val image = ImageIO.read(ByteArrayInputStream(source))
            ?: throw AttachmentFailure(422, "IMAGE_INVALID", "썸네일로 만들 수 없는 이미지예요.")
        val width = minOf(image.width, MAX_WIDTH)
        val height = if (image.width > MAX_WIDTH) (image.height.toLong() * MAX_WIDTH / image.width).toInt().coerceAtLeast(1) else image.height
        val target = BufferedImage(width, height, BufferedImage.TYPE_INT_RGB)
        val graphics = target.createGraphics()
        graphics.color = Color.WHITE
        graphics.fillRect(0, 0, width, height)
        graphics.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BILINEAR)
        graphics.drawImage(image, 0, 0, width, height, null)
        graphics.dispose()
        val writer = ImageIO.getImageWritersByFormatName("jpeg").next()
        val out = ByteArrayOutputStream()
        ImageIO.createImageOutputStream(out).use { stream ->
            writer.output = stream
            val param = writer.defaultWriteParam.apply {
                compressionMode = ImageWriteParam.MODE_EXPLICIT
                compressionQuality = QUALITY
            }
            writer.write(null, IIOImage(target, null, null), param)
            writer.dispose()
        }
        return out.toByteArray()
    }
}
