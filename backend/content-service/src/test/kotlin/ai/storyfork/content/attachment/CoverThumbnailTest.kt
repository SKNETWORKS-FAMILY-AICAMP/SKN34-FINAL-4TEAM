package ai.storyfork.content.attachment

import ai.storyfork.content.attachment.client.AttachmentStorageClient
import ai.storyfork.content.attachment.client.dto.AttachmentObjectPayload
import ai.storyfork.content.attachment.client.dto.AttachmentObjectResult
import ai.storyfork.content.attachment.domain.AttachmentFailure
import ai.storyfork.content.attachment.helper.CoverThumbnail
import java.awt.Color
import java.awt.image.BufferedImage
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import javax.imageio.ImageIO
import org.junit.jupiter.api.Assertions.*
import org.junit.jupiter.api.Test
import org.mockito.ArgumentMatchers.any
import org.mockito.ArgumentMatchers.anyString
import org.mockito.Mockito.*

class CoverThumbnailTest {
    private val storage = mock(AttachmentStorageClient::class.java)
    private fun png(width: Int, height: Int): ByteArray {
        val image = BufferedImage(width, height, BufferedImage.TYPE_INT_ARGB)
        image.createGraphics().apply { color = Color.RED; fillRect(width / 2, 0, width / 2, height); dispose() }
        return ByteArrayOutputStream().also { ImageIO.write(image, "png", it) }.toByteArray()
    }

    @Test fun `thumbnail is a proportionally resized JPEG with a white background and never upscales`() {
        val large = CoverThumbnail.read(storage, "work-covers/one") { png(960, 600) }
        assertEquals(0xff.toByte(), large[0]); assertEquals(0xd8.toByte(), large[1])
        val image = ImageIO.read(ByteArrayInputStream(large))
        assertEquals(480, image.width); assertEquals(300, image.height)
        val background = Color(image.getRGB(5, 5))
        assertTrue(background.red > 245 && background.green > 245 && background.blue > 245)
        val small = ImageIO.read(ByteArrayInputStream(CoverThumbnail.read(storage, "work-covers/two") { png(80, 100) }))
        assertEquals(80, small.width); assertEquals(100, small.height)
    }

    @Test fun `cached thumbnail avoids original read and a new source key generates a new thumbnail`() {
        val objects = mutableMapOf<String, ByteArray>()
        `when`(storage.readOptional(anyString())).thenAnswer { objects[it.getArgument<String>(0)]?.let(::AttachmentObjectResult) }
        doAnswer { invocation -> objects[invocation.getArgument(0)] = invocation.getArgument<AttachmentObjectPayload>(1).bytes; null }
            .`when`(storage).upload(anyString(), any(AttachmentObjectPayload::class.java) ?: AttachmentObjectPayload(ByteArray(0), ""))
        var reads = 0
        fun source(): ByteArray { reads++; return png(960, 600) }
        val first = CoverThumbnail.read(storage, "work-covers/old", ::source)
        assertArrayEquals(first, CoverThumbnail.read(storage, "work-covers/old", ::source))
        assertEquals(1, reads)
        CoverThumbnail.read(storage, "work-covers/new", ::source)
        assertEquals(2, reads)
        assertEquals(2, objects.size)
    }

    @Test fun `failed thumbnail upload still returns the generated JPEG`() {
        doThrow(AttachmentFailure(503, "ATTACHMENT_STORAGE_FAILURE", "down")).`when`(storage)
            .upload(anyString(), any(AttachmentObjectPayload::class.java) ?: AttachmentObjectPayload(ByteArray(0), ""))
        val image = ImageIO.read(ByteArrayInputStream(CoverThumbnail.read(storage, "world-covers/one") { png(960, 600) }))
        assertEquals(480, image.width)
    }

    @Test fun `only thumb is a valid explicit size`() {
        assertFalse(CoverThumbnail.requested(null))
        assertTrue(CoverThumbnail.requested("thumb"))
        for (value in listOf("", "original", "large", "THUMB")) {
            assertEquals(422, assertThrows(AttachmentFailure::class.java) { CoverThumbnail.requested(value) }.status)
        }
    }
}
