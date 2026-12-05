package ai.storyfork.core.auth

import ai.storyfork.core._common.exception.AiServiceCallException
import ai.storyfork.core._health_ai_service.client.AiServiceHealthClient
import ai.storyfork.core.auth.entity.AuthMember
import ai.storyfork.core.auth.entity.AuthSignupChallenge
import ai.storyfork.core.auth.repository.MemberRepository
import ai.storyfork.core.auth.repository.SignupChallengeRepository
import java.net.CookieManager
import java.net.CookiePolicy
import java.net.URI
import java.net.http.HttpClient
import java.net.http.HttpRequest
import java.net.http.HttpResponse
import java.security.MessageDigest
import java.time.Duration
import java.time.Instant
import java.util.HexFormat
import java.util.UUID
import org.junit.jupiter.api.Assertions.assertEquals
import org.junit.jupiter.api.Assertions.assertFalse
import org.junit.jupiter.api.Assertions.assertTrue
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable
import org.junit.jupiter.api.extension.ExtendWith
import org.junit.jupiter.params.ParameterizedTest
import org.junit.jupiter.params.provider.ValueSource
import org.mockito.Mockito
import org.springframework.beans.factory.annotation.Autowired
import org.springframework.boot.test.context.SpringBootTest
import org.springframework.boot.test.system.CapturedOutput
import org.springframework.boot.test.system.OutputCaptureExtension
import org.springframework.boot.test.web.server.LocalServerPort
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder
import org.springframework.test.context.bean.override.mockito.MockitoBean
import tools.jackson.databind.JsonNode
import tools.jackson.databind.ObjectMapper

@SpringBootTest(
    webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT,
    properties = [
        "logging.level.org.springframework.security.web.FilterChainProxy=DEBUG",
    ],
)
@EnabledIfEnvironmentVariable(named = "AUTH_INTEGRATION_TEST", matches = "true")
class AuthHttpErrorIntegrationTest {
    @LocalServerPort var port: Int = 0
    @Autowired lateinit var members: MemberRepository
    @Autowired lateinit var challenges: SignupChallengeRepository
    @Autowired lateinit var json: ObjectMapper
    @MockitoBean lateinit var aiServiceHealthClient: AiServiceHealthClient

    private val client = HttpClient.newBuilder()
        .cookieHandler(CookieManager(null, CookiePolicy.ACCEPT_ALL))
        .connectTimeout(Duration.ofSeconds(5)).build()

    private fun request(path: String): HttpRequest.Builder =
        HttpRequest.newBuilder(URI.create("http://127.0.0.1:$port$path"))
            .timeout(Duration.ofSeconds(10)).header("Accept", "application/json")

    private fun send(request: HttpRequest.Builder): HttpResponse<String> =
        client.send(request.build(), HttpResponse.BodyHandlers.ofString())

    private fun mutation(path: String, body: String = "{}", method: String = "POST"): HttpRequest.Builder {
        val csrf = send(request("/api/v1/auth/csrf"))
        assertEquals(200, csrf.statusCode())
        return request(path).header("X-CSRF-TOKEN", json.readTree(csrf.body()).path("csrfToken").asText())
            .header("Content-Type", "application/json").method(method, HttpRequest.BodyPublishers.ofString(body))
    }

    private fun login(): JsonNode {
        val email = "${UUID.randomUUID()}@example.invalid"
        members.saveAndFlush(AuthMember(UUID.randomUUID(), email, requireNotNull(BCryptPasswordEncoder().encode("test-password")), "Reader"))
        val response = send(mutation("/api/v1/auth/login", """{"email":"$email","password":"test-password"}"""))
        assertEquals(200, response.statusCode())
        return json.readTree(response.body())
    }

    @Test
    @EnabledIfEnvironmentVariable(named = "AUTH_MAILPIT_API", matches = ".+")
    fun `smtp signup login rotation logout and password recovery work over real http`() {
        val email = "${UUID.randomUUID()}@example.invalid"
        val mailpit = System.getenv("AUTH_MAILPIT_API")
        fun mailedToken(): String {
            val search = send(HttpRequest.newBuilder(URI.create("$mailpit/api/v1/search?query=to%3A$email")))
            assertEquals(200, search.statusCode())
            val id = json.readTree(search.body()).path("messages").path(0).path("ID").asText()
            assertTrue(id.isNotBlank())
            val message = send(HttpRequest.newBuilder(URI.create("$mailpit/api/v1/message/$id")))
            assertEquals(200, message.statusCode())
            return json.readTree(message.body()).path("Text").asText().substringAfter("#token=").trim()
        }
        fun signIn(password: String) = send(mutation("/api/v1/auth/login", """{"email":"$email","password":"$password"}"""))

        assertEquals(202, send(mutation("/api/v1/auth/signup", """{"email":"$email","password":"test-password","nickname":"Reader"}""")).statusCode())
        val verification = """{"token":"${mailedToken()}","password":"test-password"}"""
        assertEquals(204, send(mutation("/api/v1/auth/verify-email", verification)).statusCode())
        assertEquals(400, send(mutation("/api/v1/auth/verify-email", verification)).statusCode())
        assertEquals(401, signIn("wrong-password").statusCode())
        val login = signIn("test-password")
        assertEquals(200, login.statusCode())
        assertEquals(email, json.readTree(login.body()).path("user").path("email").asText())
        val refreshed = send(mutation("/api/v1/auth/refresh"))
        assertEquals(200, refreshed.statusCode())
        val bearer = "Bearer " + json.readTree(refreshed.body()).path("accessToken").asText()
        assertEquals(200, send(request("/api/v1/me").header("Authorization", bearer)).statusCode())
        val sessions = send(request("/api/v1/auth/sessions").header("Authorization", bearer))
        assertEquals(200, sessions.statusCode())
        assertEquals(1, json.readTree(sessions.body()).path("sessions").size())
        assertEquals(204, send(mutation("/api/v1/auth/logout")).statusCode())
        assertEquals(401, send(mutation("/api/v1/auth/refresh")).statusCode())

        assertEquals(202, send(mutation("/api/v1/auth/forgot-password", """{"email":"$email"}""")).statusCode())
        val reset = """{"token":"${mailedToken()}","newPassword":"new-password"}"""
        assertEquals(204, send(mutation("/api/v1/auth/reset-password", reset)).statusCode())
        assertEquals(400, send(mutation("/api/v1/auth/reset-password", reset)).statusCode())
        assertEquals(401, signIn("test-password").statusCode())
        assertEquals(200, signIn("new-password").statusCode())
        assertEquals(204, send(mutation("/api/v1/auth/logout")).statusCode())
        assertEquals(401, send(mutation("/api/v1/auth/refresh")).statusCode())
    }

    @Test
    fun `reused verification token stays 400 over embedded servlet error dispatch`() {
        val token = UUID.randomUUID().toString()
        val hash = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(token.toByteArray()))
        challenges.saveAndFlush(AuthSignupChallenge("${UUID.randomUUID()}@example.invalid", requireNotNull(BCryptPasswordEncoder().encode("test-password")), "Reader", hash, Instant.now().plusSeconds(60)))
        val body = """{"token":"$token","password":"test-password"}"""
        assertEquals(204, send(mutation("/api/v1/auth/verify-email", body)).statusCode())
        val reused = send(mutation("/api/v1/auth/verify-email", body))
        assertEquals(400, reused.statusCode())
        assertEquals(400, json.readTree(reused.body()).path("status").asInt())
        for (internal in listOf("trace", "exception", "message")) assertFalse(json.readTree(reused.body()).has(internal))
        assertFalse(reused.body().contains(token))
        assertFalse(reused.body().contains(hash))
    }

    @ParameterizedTest
    @ValueSource(strings = ["/api/v1/auth/verify-email", "/api/v1/auth/signup", "/api/v1/auth/reset-password"])
    @ExtendWith(OutputCaptureExtension::class)
    fun `invalid auth passwords and tokens stay out of responses and validation logs`(path: String, output: CapturedOutput) {
        val token = "f1-token-marker"
        val shortPassword = "pwF1x"
        val longPassword = "password-f1-".repeat(7)
        val longToken = "f1-token-marker-".repeat(10)
        val passwords = listOf("", "        ", shortPassword, longPassword)
        val inputs = passwords.map { token to it } +
            if (path.endsWith("/signup")) emptyList() else listOf(longToken to "valid-password-f1")
        for ((requestToken, password) in inputs) {
            val body = when {
                path.endsWith("/signup") -> """{"email":"f1@example.invalid","nickname":"Reader","password":"$password"}"""
                path.endsWith("/reset-password") -> """{"token":"$requestToken","newPassword":"$password"}"""
                else -> """{"token":"$requestToken","password":"$password"}"""
            }
            val response = send(mutation(path, body))
            assertEquals(400, response.statusCode())
            assertEquals(400, json.readTree(response.body()).path("status").asInt())
            for (secret in listOf(requestToken, password).filter { it.isNotBlank() }) {
                assertFalse(response.body().contains(secret), "Validation responses must not echo request secrets")
            }
            for (internal in listOf("trace", "exception", "message", "errors")) {
                assertFalse(json.readTree(response.body()).has(internal))
            }
        }
        for (secret in listOf(token, shortPassword, longPassword, "valid-password-f1")) {
            assertFalse(output.all.contains(secret), "Request secrets must not be written to application logs")
        }
        assertFalse(output.all.contains("rejected value ["), "Validation logs must not include rejected values")
    }

    @Test
    fun `logout owner conflict stays 409 without clearing or consuming the current account cookie`() {
        val stale = login().path("user").path("id").asText()
        val current = login().path("user").path("id").asText()
        val conflict = send(mutation("/api/v1/auth/logout").header("X-Auth-User", stale))
        assertEquals(409, conflict.statusCode())
        assertEquals(409, json.readTree(conflict.body()).path("status").asInt())
        assertTrue(conflict.headers().allValues("Set-Cookie").none { it.startsWith("refresh_token=") })
        val rejected = send(mutation("/api/v1/auth/refresh").header("X-Auth-User", stale))
        assertEquals(401, rejected.statusCode())
        assertTrue(rejected.headers().allValues("Set-Cookie").none { it.startsWith("refresh_token=") })
        val refreshed = send(mutation("/api/v1/auth/refresh").header("X-Auth-User", current))
        assertEquals(200, refreshed.statusCode())
        assertEquals(current, json.readTree(refreshed.body()).path("user").path("id").asText())
    }

    @Test
    fun `restricted member login is a 403 problem with the restriction code only after the correct password`() {
        val email = "${UUID.randomUUID()}@example.invalid"
        members.saveAndFlush(AuthMember(UUID.randomUUID(), email, requireNotNull(BCryptPasswordEncoder().encode("test-password")), "Reader", restricted = true))
        fun signIn(password: String) = send(mutation("/api/v1/auth/login", """{"email":"$email","password":"$password"}"""))

        assertEquals(401, signIn("wrong-password").statusCode())
        val restricted = signIn("test-password")
        assertEquals(403, restricted.statusCode())
        assertTrue(restricted.headers().firstValue("Content-Type").orElse("").startsWith("application/problem+json"))
        assertEquals("ACCOUNT_RESTRICTED", json.readTree(restricted.body()).path("code").asText())
        assertFalse(restricted.body().contains("test-password"))
        assertTrue(restricted.headers().allValues("Set-Cookie").none { it.startsWith("refresh_token=") })
    }

    @Test
    fun `anonymous protected requests remain 401 and mutations without csrf remain 403`() {
        for (path in listOf("/api/v1/me", "/api/v1/auth/sessions")) {
            assertEquals(401, send(request(path)).statusCode())
            assertEquals(401, send(request(path).header("Authorization", "Bearer invalid")).statusCode())
        }
        for (path in listOf("/api/v1/auth/verify-email", "/api/v1/auth/logout", "/api/v1/auth/logout-all")) {
            assertEquals(403, send(request(path).POST(HttpRequest.BodyPublishers.ofString("{}"))).statusCode())
        }
    }

    @Test
    fun `bearer session ownership and csrf survive error dispatch without an html fallback`() {
        val other = login().path("accessToken").asText()
        val owner = login().path("accessToken").asText()
        val sessions = send(request("/api/v1/auth/sessions").header("Authorization", "Bearer $owner"))
        assertEquals(200, sessions.statusCode())
        val id = json.readTree(sessions.body()).path("sessions").path(0).path("id").asText()
        assertTrue(id.isNotBlank())
        val path = "/api/v1/auth/sessions/$id"
        val forbidden = send(mutation(path, method = "DELETE").header("Authorization", "Bearer $other"))
        assertEquals(404, forbidden.statusCode())
        assertTrue(forbidden.headers().firstValue("Content-Type").orElse("").startsWith("application/json"))
        assertEquals(404, json.readTree(forbidden.body()).path("status").asInt())
        assertEquals(403, send(request(path).header("Authorization", "Bearer $owner").DELETE()).statusCode())
        assertEquals(204, send(mutation(path, method = "DELETE").header("Authorization", "Bearer $owner")).statusCode())
    }

    @Test
    fun `error path is not public for ordinary client requests`() {
        assertEquals(401, send(request("/error")).statusCode())
        val token = login().path("accessToken").asText()
        assertEquals(403, send(request("/error").header("Authorization", "Bearer $token")).statusCode())
    }

    @Test
    fun `public health and ai failure contracts remain unchanged`() {
        val health = send(request("/api/v1/health"))
        assertEquals(200, health.statusCode())
        assertEquals("up", json.readTree(health.body()).path("status").asText())
        assertEquals("storyfork-core-service", json.readTree(health.body()).path("service").asText())
        // This checks public error dispatch, not transport deadline scheduling.
        Mockito.doThrow(AiServiceCallException.unavailable(java.net.ConnectException("127.0.0.1")))
            .`when`(aiServiceHealthClient).getHealth()
        val ai = send(request("/api/v1/health/ai-service"))
        assertEquals(503, ai.statusCode())
        assertTrue(ai.headers().firstValue("Content-Type").orElse("").startsWith("application/problem+json"))
        assertEquals("AI_SERVICE_UNAVAILABLE", json.readTree(ai.body()).path("code").asText())
        assertFalse(ai.body().contains("127.0.0.1"))
    }
}
