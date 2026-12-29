package dev.shatrox.robot.data

import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.tls.HandshakeCertificates
import okhttp3.tls.HeldCertificate
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

private class FakeSettingsStore(initial: AppSettings = AppSettings()) : RobotSettingsStore {
    private val state = MutableStateFlow(initial)
    override val settings: Flow<AppSettings> = state
    override suspend fun saveProfile(profile: RobotProfile) {
        state.update { it.copy(profile = profile) }
    }

    override suspend fun clearProfile() {
        state.update { it.copy(profile = RobotProfile()) }
    }

    override suspend fun savePreferences(preferences: RobotPreferences) {
        state.update { it.copy(preferences = preferences) }
    }
}

class RobotRepositoryTest {
    private lateinit var server: MockWebServer
    private lateinit var repository: RobotRepository
    private lateinit var fingerprint: String
    private lateinit var profile: RobotProfile

    @Before
    fun setUp() {
        server = MockWebServer()
        val held = HeldCertificate.Builder()
            .commonName("Shatrox Test")
            .addSubjectAlternativeName("localhost")
            .build()
        val certificates = HandshakeCertificates.Builder()
            .heldCertificate(held)
            .build()
        server.useHttps(certificates.sslSocketFactory(), false)
        server.start()
        fingerprint = CertificatePinning.fingerprint(held.certificate)
        val host = server.url("/").host
        val port = server.url("/").port
        profile = RobotProfile(
            host = host,
            port = port,
            serverId = "server-1",
            robotName = "Shatrox Test",
            certificateFingerprint = fingerprint,
            certificateSafetyCode = safetyCodeForFingerprint(fingerprint),
            deviceToken = "device-token",
            deviceId = "phone-1",
            apiVersion = 1,
        )
        repository = RobotRepository(FakeSettingsStore(AppSettings(profile = profile)))
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    @Test
    fun liveParsesResponseAndSendsDeviceBearerToken() = runBlocking {
        server.enqueue(
            MockResponse()
                .setResponseCode(200)
                .setHeader("Content-Type", "application/json")
                .setBody(
                    """
                    {"time":123.0,"state":{"state":"wake_listening"},"motion":{"action":"stopped"},
                     "motor":{"ok":true,"data":{"distance_left_cm":88.5,"distance_right_cm":120.0}},
                     "chatbot":{"ok":true,"data":{"state":"wake_listening","conversation_length":2}},
                     "volume":{"percent":42},"camera":{"available":true,"size":123},"warnings":[]}
                    """.trimIndent()
                )
        )
        val result = repository.live(profile)
        assertTrue(result is ApiResult.Success)
        val live = (result as ApiResult.Success).data
        assertEquals("wake_listening", live.state.state)
        assertEquals(88.5, live.motor.data?.distanceLeftCm!!, 0.01)
        assertEquals(2, live.chatbot.data?.conversationLength)
        val request = server.takeRequest()
        assertEquals("/api/v1/live", request.path)
        assertEquals("Bearer device-token", request.getHeader("Authorization"))
    }

    @Test
    fun rejectsCertificateFingerprintMismatch() = runBlocking {
        val wrongProfile = profile.copy(certificateFingerprint = "0".repeat(64))
        val result = repository.live(wrongProfile)
        assertTrue(result is ApiResult.Failure)
        val message = (result as ApiResult.Failure).message
        assertTrue(message.contains("fingerprint mismatch", ignoreCase = true))
    }

    @Test
    fun mapsUnauthorizedToPairedError() = runBlocking {
        server.enqueue(
            MockResponse()
                .setResponseCode(401)
                .setHeader("Content-Type", "application/json")
                .setBody("""{"ok":false,"error":"unauthorized","message":"invalid API token"}""")
        )
        val result = repository.live(profile)
        assertTrue(result is ApiResult.Failure)
        val failure = result as ApiResult.Failure
        assertTrue(failure.authError)
        assertTrue(failure.message.contains("not paired", ignoreCase = true))
    }

    @Test
    fun pairingRequestsAndCompletesWithPinnedCertificate() = runBlocking {
        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "application/json")
                .setBody(
                    """{"ok":true,"expires_in_seconds":120,"robot_name":"Shatrox Test",
                        "server_id":"server-1","safety_code":"ABCD-1234","fingerprint":"$fingerprint"}"""
                )
        )
        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "application/json")
                .setBody(
                    """{"ok":true,"token":"paired-token","server_id":"server-1",
                        "robot_name":"Shatrox Test","api_version":1,"device_id":"phone-9"}"""
                )
        )
        val candidate = RobotCandidate(
            host = server.url("/").host,
            port = server.url("/").port,
            robotName = "Shatrox Test",
            serverId = "server-1",
            fingerprint = fingerprint,
        )
        val start = repository.requestPairing(candidate, "Test Phone")
        assertTrue(start is ApiResult.Success)
        assertEquals(120, (start as ApiResult.Success).data.expiresInSeconds)
        val requestOne = server.takeRequest()
        assertEquals("/api/v1/pair/request", requestOne.path)
        assertEquals(null, requestOne.getHeader("Authorization"))
        assertTrue(requestOne.body.readUtf8().contains("Test Phone"))

        val complete = repository.completePairing(candidate, "123456", "Test Phone", "phone-9")
        assertTrue(complete is ApiResult.Success)
        val paired = (complete as ApiResult.Success).data
        assertEquals("paired-token", paired.deviceToken)
        assertEquals(fingerprint, paired.certificateFingerprint)
        assertEquals("phone-9", paired.deviceId)
        assertTrue(paired.configured)
    }

    @Test
    fun pairingRejectsServerIdentityChange() = runBlocking {
        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "application/json")
                .setBody(
                    """{"ok":true,"token":"paired-token","server_id":"other-server",
                        "robot_name":"Shatrox","api_version":1,"device_id":"phone-9"}"""
                )
        )
        val candidate = RobotCandidate(
            host = server.url("/").host,
            port = server.url("/").port,
            robotName = "Shatrox Test",
            serverId = "server-1",
            fingerprint = fingerprint,
        )
        val result = repository.completePairing(candidate, "123456", "Test Phone", "phone-9")
        assertTrue(result is ApiResult.Failure)
        assertTrue((result as ApiResult.Failure).message.contains("identity changed", ignoreCase = true))
    }

    @Test
    fun probeCertificateReadsRobotFingerprint() = runBlocking {
        val result = repository.probeCertificate("localhost", server.url("/").port)
        assertTrue(result is ApiResult.Success)
        val probed = (result as ApiResult.Success).data
        assertEquals(fingerprint, probed.fingerprint)
        assertEquals(safetyCodeForFingerprint(fingerprint), probed.safetyCode)
    }

    @Test
    fun testConnectionVerifiesHealthInfoAndIdentity() = runBlocking {
        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "application/json")
                .setBody("""{"status":"ok","service":"shatrox-api","api_version":1,"enabled":true}""")
        )
        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "application/json")
                .setBody(
                    """{"service":"shatrox-api","api_version":1,"robot_name":"Shatrox Test",
                        "server_id":"server-1","certificate_fingerprint":"$fingerprint",
                        "certificate_safety_code":"ABCD-1234","backend":"llamacpp","model":"qwen3.5"}"""
                )
        )
        val result = repository.testConnection(profile)
        assertTrue(result.ok)
        assertTrue(result.authenticated)
        assertNotNull(result.robotInfo)
        assertTrue(result.message.contains("Shatrox Test"))

        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "application/json")
                .setBody("""{"status":"ok","service":"shatrox-api","api_version":1,"enabled":true}""")
        )
        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "application/json")
                .setBody(
                    """{"service":"shatrox-api","api_version":1,"robot_name":"Shatrox Test",
                        "server_id":"different","certificate_fingerprint":"$fingerprint",
                        "backend":"llamacpp","model":"qwen3.5"}"""
                )
        )
        val mismatch = repository.testConnection(profile)
        assertFalse(mismatch.ok)
        assertTrue(mismatch.message.contains("identity", ignoreCase = true))
    }

    @Test
    fun powerSendsActionAndUppercaseConfirmation() = runBlocking {
        server.enqueue(
            MockResponse()
                .setResponseCode(202)
                .setHeader("Content-Type", "application/json")
                .setBody("""{"ok":true,"message":"Shutting down in 3 seconds."}""")
        )
        val result = repository.power(profile, "shutdown")
        assertTrue(result is ApiResult.Success)
        assertEquals("Shutting down in 3 seconds.", (result as ApiResult.Success).data.message)
        val request = server.takeRequest()
        assertEquals("/api/v1/system/power", request.path)
        val body = request.body.readUtf8()
        assertTrue(body.contains("\"action\":\"shutdown\""))
        assertTrue(body.contains("\"confirm\":\"SHUTDOWN\""))
    }

    @Test
    fun unpairSelfAndPhotoEndpoints() = runBlocking {
        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "application/json")
                .setBody("""{"ok":true,"message":"This phone has been unpaired."}""")
        )
        val unpair = repository.unpairSelf(profile)
        assertTrue(unpair is ApiResult.Success)
        assertTrue((unpair as ApiResult.Success).data.ok)

        val photo = byteArrayOf(1, 2, 3, 4)
        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "image/jpeg")
                .setBody(okio.Buffer().write(photo))
        )
        val result = repository.latestPhoto(profile)
        assertTrue(result is ApiResult.Success)
        assertTrue((result as ApiResult.Success).data.contentEquals(photo))

        server.enqueue(
            MockResponse()
                .setResponseCode(404)
                .setHeader("Content-Type", "application/json")
                .setBody("""{"ok":false,"error":"no_photo","message":"no camera photo is available"}""")
        )
        val missing = repository.latestPhoto(profile)
        assertTrue(missing is ApiResult.Failure)
    }

    @Test
    fun liveEventsFlowParsesSseSnapshot() = runBlocking {
        val body = "event: snapshot\n" +
            "data: {\"time\":1.0,\"state\":{\"state\":\"speaking\",\"answer\":\"Hello\"},\"warnings\":[]}\n\n"
        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "text/event-stream")
                .setBody(body)
        )
        val events = withTimeout(5000) { repository.liveEvents(profile).toList() }
        assertEquals(1, events.size)
        assertEquals("speaking", events.first().state.state)
        assertEquals("Hello", events.first().state.answer)
    }

    @Test
    fun cameraStreamFlowParsesMultipartFrames() = runBlocking {
        val frame1 = byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 1, 2, 0xFF.toByte(), 0xD9.toByte())
        val frame2 = byteArrayOf(0xFF.toByte(), 0xD8.toByte(), 3, 4, 5, 0xFF.toByte(), 0xD9.toByte())
        fun part(frame: ByteArray): ByteArray {
            val header = "--shatroxframe\r\nContent-Type: image/jpeg\r\nContent-Length: ${frame.size}\r\n\r\n"
                .toByteArray()
            return header + frame + "\r\n".toByteArray()
        }
        val payload = part(frame1) + part(frame2)
        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "multipart/x-mixed-replace; boundary=shatroxframe")
                .setBody(okio.Buffer().write(payload))
        )
        val frames = withTimeout(5000) { repository.cameraStream(profile, "low").toList() }
        assertEquals(2, frames.size)
        assertTrue(frames[0].contentEquals(frame1))
        assertTrue(frames[1].contentEquals(frame2))
        val request = server.takeRequest()
        assertTrue(request.path!!.startsWith("/api/v1/camera/stream?profile=low"))
    }

    @Test
    fun motionHoldRequestSerializesHoldAndTtl() = runBlocking {
        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "application/json")
                .setBody("""{"ok":true,"message":"Moving forward."}""")
        )
        val result = repository.motion(
            profile,
            MotionRequest(action = "move_forward", speed = 80, hold = true, ttl = 0.55),
        )
        assertTrue(result is ApiResult.Success)
        val request = server.takeRequest()
        assertEquals("/api/v1/control/motion", request.path)
        val body = request.body.readUtf8()
        assertTrue(body.contains("\"action\":\"move_forward\""))
        assertTrue(body.contains("\"speed\":80"))
        assertTrue(body.contains("\"hold\":true"))
        assertTrue(body.contains("\"ttl\":0.55"))

        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "application/json")
                .setBody("""{"ok":true,"message":"Motors stopped."}""")
        )
        val stopRes = repository.silentStop(profile)
        assertTrue(stopRes is ApiResult.Success)
        val stopReq = server.takeRequest()
        assertEquals("/api/v1/control/motion", stopReq.path)
        assertTrue(stopReq.body.readUtf8().contains("\"action\":\"stop\""))
    }

    @Test
    fun motionSendsContinuousDriveTwistAndParsesTwistCapability() = runBlocking {
        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "application/json")
                .setBody(
                    """{
                        "service":"shatrox-api",
                        "api_version":1,
                        "robot_name":"Shatrox Test",
                        "server_id":"server-1",
                        "certificate_fingerprint":"$fingerprint",
                        "capabilities":{"hold_drive":true,"twist_drive":true}
                    }"""
                )
        )
        val infoRes = repository.info(profile)
        assertTrue(infoRes is ApiResult.Success)
        assertTrue((infoRes as ApiResult.Success).data.capabilities.twistDrive)
        assertEquals("/api/v1/info", server.takeRequest().path)

        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "application/json")
                .setBody("""{"ok":true,"message":"Driving."}""")
        )
        val twistRes = repository.motion(
            profile,
            MotionRequest(action = "drive_twist", linear = 0.7, angular = -0.3, ttl = 0.55),
        )
        assertTrue(twistRes is ApiResult.Success)
        val req = server.takeRequest()
        val body = req.body.readUtf8()
        assertEquals("/api/v1/control/motion", req.path)
        assertTrue(body.contains("\"action\":\"drive_twist\""))
        assertTrue(body.contains("\"linear\":0.7"))
        assertTrue(body.contains("\"angular\":-0.3"))
        assertTrue(body.contains("\"ttl\":0.55"))
    }

    @Test
    fun roamingMatchVerifiesPinnedFingerprintAndServerId() {
        val sameRobotNewIp = DiscoveredRobot(
            host = "192.0.2.55",
            port = 8081,
            robotName = "Shatrox Test",
            serverId = "server-1",
            fingerprint = fingerprint,
        )
        assertTrue(isRoamingMatchFor(profile, sameRobotNewIp))

        // Identical endpoint does not trigger roaming
        assertFalse(
            isRoamingMatchFor(
                profile,
                sameRobotNewIp.copy(host = profile.host, port = profile.port),
            )
        )

        // Different certificate fingerprint must be rejected
        assertFalse(
            isRoamingMatchFor(
                profile,
                sameRobotNewIp.copy(fingerprint = "f".repeat(64)),
            )
        )

        // Different serverId must be rejected
        assertFalse(
            isRoamingMatchFor(
                profile,
                sameRobotNewIp.copy(serverId = "other-robot"),
            )
        )
    }
}
