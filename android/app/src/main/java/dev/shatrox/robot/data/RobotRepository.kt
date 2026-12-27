package dev.shatrox.robot.data

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.flow.conflate
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import retrofit2.HttpException
import java.io.IOException
import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.security.cert.CertificateException
import javax.net.ssl.SSLHandshakeException

sealed interface ApiResult<out T> {
    data class Success<T>(val data: T) : ApiResult<T>
    data class Failure(
        val message: String,
        val code: Int? = null,
        val authError: Boolean = false,
    ) : ApiResult<Nothing>
}

class RobotRepository(private val settingsStore: RobotSettingsStore) {
    val settings: Flow<AppSettings> = settingsStore.settings

    private val clientLock = Any()

    private var cachedKey: String? = null
    private var cachedApi: RobotApi? = null
    private var cachedStopKey: String? = null
    private var cachedStopApi: RobotApi? = null
    private var cachedStreamingClient: OkHttpClient? = null
    private var cachedStreamingKey: String? = null

    suspend fun saveProfile(profile: RobotProfile) {
        settingsStore.saveProfile(profile)
        invalidateClients()
    }

    suspend fun clearProfile() {
        settingsStore.clearProfile()
        invalidateClients()
    }

    suspend fun savePreferences(preferences: RobotPreferences) {
        settingsStore.savePreferences(preferences)
    }

    private fun invalidateClients() {
        synchronized(clientLock) {
            cachedKey = null
            cachedApi = null
            cachedStopKey = null
            cachedStopApi = null
            cachedStreamingKey = null
            cachedStreamingClient = null
        }
    }

    private fun cacheKey(profile: RobotProfile): String =
        "${profile.host}|${profile.port}|${profile.certificateFingerprint}|${profile.deviceToken}"

    private fun apiFor(profile: RobotProfile): RobotApi {
        require(profile.host.isNotBlank()) { "Robot host is not configured" }
        require(profile.port in 1..65535) { "Robot port is invalid" }
        require(profile.certificateFingerprint.isNotBlank()) { "Robot certificate is not pinned" }
        val key = cacheKey(profile)
        synchronized(clientLock) {
            cachedApi?.let { api ->
                if (cachedKey == key) return api
            }
            val api = CertificatePinning.buildApi(
                host = profile.host,
                port = profile.port,
                pinnedFingerprint = profile.certificateFingerprint,
                token = profile.deviceToken,
            )
            cachedApi = api
            cachedKey = key
            return api
        }
    }

    private fun stopApiFor(profile: RobotProfile): RobotApi {
        require(profile.host.isNotBlank()) { "Robot host is not configured" }
        require(profile.port in 1..65535) { "Robot port is invalid" }
        require(profile.certificateFingerprint.isNotBlank()) { "Robot certificate is not pinned" }
        val key = cacheKey(profile)
        synchronized(clientLock) {
            cachedStopApi?.let { api ->
                if (cachedStopKey == key) return api
            }
            val api = CertificatePinning.buildApi(
                host = profile.host,
                port = profile.port,
                pinnedFingerprint = profile.certificateFingerprint,
                token = profile.deviceToken,
                fastStop = true,
            )
            cachedStopApi = api
            cachedStopKey = key
            return api
        }
    }

    private fun streamingClientFor(profile: RobotProfile): OkHttpClient {
        val key = cacheKey(profile)
        synchronized(clientLock) {
            cachedStreamingClient?.let { client ->
                if (cachedStreamingKey == key) return client
            }
            val client = CertificatePinning.buildClient(
                host = profile.host,
                port = profile.port,
                pinnedFingerprint = profile.certificateFingerprint,
                token = profile.deviceToken,
                streaming = true,
            )
            cachedStreamingClient = client
            cachedStreamingKey = key
            return client
        }
    }

    private fun parseErrorBody(code: Int, bodyText: String?): String {
        val parsed = try {
            if (!bodyText.isNullOrBlank()) {
                AppJson.decodeFromString(ErrorResponse.serializer(), bodyText)
            } else {
                null
            }
        } catch (_: Exception) {
            null
        }
        return when {
            code == 401 -> "This phone is not paired with the robot. Pair again from Settings."
            !parsed?.message.isNullOrBlank() -> parsed!!.message
            !parsed?.error.isNullOrBlank() -> parsed!!.error
            else -> "Request failed (HTTP $code)."
        }
    }

    private fun isCertificateFailure(error: Throwable): Boolean {
        var current: Throwable? = error
        while (current != null) {
            if (current is CertificateException) return true
            val message = current.message.orEmpty().lowercase()
            if (message.contains("fingerprint mismatch") || message.contains("certificate")) return true
            current = current.cause
        }
        return false
    }

    private fun mapFailure(error: Exception): ApiResult.Failure {
        return when (error) {
            is HttpException -> {
                val code = error.code()
                val bodyText = try {
                    error.response()?.errorBody()?.string()
                } catch (_: Exception) {
                    null
                }
                ApiResult.Failure(
                    message = parseErrorBody(code, bodyText),
                    code = code,
                    authError = code == 401,
                )
            }
            is RobotTlsException -> ApiResult.Failure(error.message ?: "Robot TLS error.")
            is SSLHandshakeException -> ApiResult.Failure(
                if (isCertificateFailure(error)) {
                    "Robot certificate fingerprint mismatch. Unpair and pair the robot again."
                } else {
                    "Secure connection to the robot failed."
                }
            )
            is SocketTimeoutException -> ApiResult.Failure(
                "Request timed out. Is the robot reachable?"
            )
            is UnknownHostException -> ApiResult.Failure(
                "Robot host was not found. Check the address and Wi-Fi network."
            )
            is ConnectException -> ApiResult.Failure(
                "Connection refused. Make sure shatrox-api is running on the robot."
            )
            is IOException -> {
                if (isCertificateFailure(error)) {
                    ApiResult.Failure(
                        "Robot certificate fingerprint mismatch. Unpair and pair the robot again."
                    )
                } else {
                    ApiResult.Failure(
                        "Cannot reach the robot. Check the address and that both devices are on the same network."
                    )
                }
            }
            is IllegalArgumentException -> ApiResult.Failure(
                error.message ?: "Invalid robot address."
            )
            else -> ApiResult.Failure("Unexpected error: ${error.javaClass.simpleName}")
        }
    }

    private suspend fun <T> safeCall(
        host: String,
        port: Int,
        fingerprint: String,
        token: String?,
        block: suspend (RobotApi) -> T,
    ): ApiResult<T> {
        return try {
            val profile = RobotProfile(
                host = host,
                port = port,
                certificateFingerprint = fingerprint,
                deviceToken = token.orEmpty(),
            )
            ApiResult.Success(block(apiFor(profile)))
        } catch (error: CancellationException) {
            throw error
        } catch (error: Exception) {
            mapFailure(error)
        }
    }

    private suspend fun <T> safeProfileCall(
        profile: RobotProfile,
        block: suspend (RobotApi) -> T,
    ): ApiResult<T> {
        return try {
            ApiResult.Success(block(apiFor(profile)))
        } catch (error: CancellationException) {
            throw error
        } catch (error: Exception) {
            mapFailure(error)
        }
    }

    // ------------------------------------------------------------------
    // Pairing / TLS
    // ------------------------------------------------------------------
    suspend fun probeCertificate(host: String, port: Int): ApiResult<ProbedCertificate> {
        val cleanHost = host.trim().trim('[', ']')
        if (cleanHost.isBlank() || port !in 1..65535) {
            return ApiResult.Failure("Enter a valid robot address and port.")
        }
        return try {
            val probed = withContext(Dispatchers.IO) {
                CertificatePinning.probeCertificate(cleanHost, port)
            }
            ApiResult.Success(probed)
        } catch (error: CancellationException) {
            throw error
        } catch (error: Exception) {
            if (error is SocketTimeoutException) {
                ApiResult.Failure("Connection timed out. Check the robot address and Wi-Fi.")
            } else if (error is ConnectException || error is IOException) {
                ApiResult.Failure("Cannot reach the robot at $cleanHost:$port.")
            } else {
                ApiResult.Failure("TLS probe failed: ${error.javaClass.simpleName}")
            }
        }
    }

    suspend fun requestPairing(
        candidate: RobotCandidate,
        deviceName: String,
    ): ApiResult<PairRequestResponse> = safeCall(
        candidate.host,
        candidate.port,
        candidate.fingerprint,
        token = null,
    ) { api ->
        api.pairRequest(PairRequestBody(deviceName))
    }

    suspend fun completePairing(
        candidate: RobotCandidate,
        code: String,
        deviceName: String,
        deviceId: String,
    ): ApiResult<RobotProfile> {
        val result = safeCall(
            candidate.host,
            candidate.port,
            candidate.fingerprint,
            token = null,
        ) { api ->
            api.pairComplete(
                PairCompleteRequest(
                    code = code.trim(),
                    deviceName = deviceName,
                    deviceId = deviceId,
                )
            )
        }
        return when (result) {
            is ApiResult.Failure -> result
            is ApiResult.Success -> {
                val response = result.data
                val fingerprint = CertificatePinning.normalizeFingerprint(candidate.fingerprint)
                when {
                    !response.ok || response.token.isBlank() ->
                        ApiResult.Failure("The robot did not return a pairing token.")
                    candidate.serverId.isNotBlank() &&
                        response.serverId.isNotBlank() &&
                        candidate.serverId != response.serverId ->
                        ApiResult.Failure("Robot identity changed during pairing. Start again.")
                    else -> ApiResult.Success(
                        RobotProfile(
                            host = candidate.host.trim().trim('[', ']'),
                            port = candidate.port,
                            serverId = response.serverId.ifBlank { candidate.serverId },
                            robotName = response.robotName.ifBlank { candidate.robotName },
                            certificateFingerprint = fingerprint,
                            certificateSafetyCode = safetyCodeForFingerprint(fingerprint),
                            deviceToken = response.token,
                            deviceId = response.deviceId.ifBlank { deviceId },
                            apiVersion = response.apiVersion,
                        )
                    )
                }
            }
        }
    }

    suspend fun unpairSelf(profile: RobotProfile): ApiResult<PairSelfResponse> =
        safeProfileCall(profile) { api -> api.pairSelf() }

    // ------------------------------------------------------------------
    // Connection / live / diagnostics
    // ------------------------------------------------------------------
    suspend fun testConnection(profile: RobotProfile): ConnectionTestResult {
        val health = try {
            ApiResult.Success(apiFor(profile).health())
        } catch (error: CancellationException) {
            throw error
        } catch (error: Exception) {
            mapFailure(error)
        }
        when (health) {
            is ApiResult.Failure -> return ConnectionTestResult(false, health.message)
            is ApiResult.Success -> {
                if (health.data.status != "ok") {
                    return ConnectionTestResult(false, "Robot API reported '${health.data.status}'.")
                }
                if (!health.data.enabled) {
                    return ConnectionTestResult(false, "Robot API is disabled in config.ini.")
                }
            }
        }
        val info = try {
            ApiResult.Success(apiFor(profile).info())
        } catch (error: CancellationException) {
            throw error
        } catch (error: Exception) {
            mapFailure(error)
        }
        return when (info) {
            is ApiResult.Failure -> ConnectionTestResult(
                false,
                if (info.authError) "API reachable, but this phone is no longer paired." else info.message,
            )
            is ApiResult.Success -> {
                val data = info.data
                val serverMismatch = data.serverId.isNotBlank() &&
                    profile.serverId.isNotBlank() && data.serverId != profile.serverId
                val fingerprintMismatch = data.certificateFingerprint.isNotBlank() &&
                    CertificatePinning.normalizeFingerprint(data.certificateFingerprint) !=
                    CertificatePinning.normalizeFingerprint(profile.certificateFingerprint)
                if (serverMismatch || fingerprintMismatch) {
                    ConnectionTestResult(
                        false,
                        "Robot identity does not match the paired robot. Unpair and pair again.",
                    )
                } else {
                    val backend = data.backend.ifBlank { "robot" }
                    val model = if (data.model.isBlank()) "" else " / ${data.model}"
                    ConnectionTestResult(
                        ok = true,
                        message = "Connected to ${data.robotName} (API ${data.apiVersion}, $backend$model).",
                        authenticated = true,
                        robotInfo = data,
                    )
                }
            }
        }
    }

    suspend fun info(profile: RobotProfile): ApiResult<RobotInfo> =
        safeProfileCall(profile) { it.info() }

    suspend fun live(profile: RobotProfile): ApiResult<LiveResponse> =
        safeProfileCall(profile) { it.live() }

    suspend fun diagnostics(profile: RobotProfile): ApiResult<DiagnosticsResponse> =
        safeProfileCall(profile) { it.diagnostics() }

    suspend fun fullDiagnostics(profile: RobotProfile): ApiResult<DiagnosticsResponse> =
        safeProfileCall(profile) { it.fullDiagnostics() }

    suspend fun latestPhoto(profile: RobotProfile): ApiResult<ByteArray> {
        return try {
            val response = apiFor(profile).latestPhoto()
            if (response.isSuccessful) {
                val bytes = response.body()?.bytes()
                if (bytes != null && bytes.isNotEmpty()) {
                    ApiResult.Success(bytes)
                } else {
                    ApiResult.Failure("The robot returned an empty photo.")
                }
            } else {
                val bodyText = try {
                    response.errorBody()?.string()
                } catch (_: Exception) {
                    null
                }
                ApiResult.Failure(
                    parseErrorBody(response.code(), bodyText),
                    code = response.code(),
                )
            }
        } catch (error: CancellationException) {
            throw error
        } catch (error: Exception) {
            mapFailure(error)
        }
    }

    @OptIn(ExperimentalCoroutinesApi::class)
    fun liveEvents(profile: RobotProfile): Flow<LiveResponse> = callbackFlow {
        val client = streamingClientFor(profile)
        val url = CertificatePinning.baseUrl(profile.host, profile.port) + "api/v1/events"
        val request = Request.Builder()
            .url(url)
            .header("Accept", "text/event-stream")
            .build()
        val call = client.newCall(request)
        val thread = Thread({
            try {
                call.execute().use { response ->
                    if (!response.isSuccessful) {
                        val bodyText = try {
                            response.body?.string()
                        } catch (_: Exception) {
                            null
                        }
                        close(IOException(parseErrorBody(response.code, bodyText)))
                        return@use
                    }
                    val source = response.body?.source() ?: throw IOException("Empty event stream")
                    val data = StringBuilder()
                    while (!source.exhausted()) {
                        val line = source.readUtf8Line() ?: break
                        when {
                            line.startsWith("data:") -> {
                                if (data.isNotEmpty()) data.append('\n')
                                data.append(line.removePrefix("data:").trimStart())
                            }
                            line.isEmpty() -> {
                                if (data.isNotEmpty()) {
                                    val payload = data.toString()
                                    data.clear()
                                    try {
                                        val live = AppJson.decodeFromString(
                                            LiveResponse.serializer(),
                                            payload,
                                        )
                                        trySend(live)
                                    } catch (_: Exception) {
                                        // Ignore malformed snapshot and wait for the next one.
                                    }
                                }
                            }
                        }
                    }
                    close()
                }
            } catch (error: Exception) {
                close(error)
            }
        }, "ShatroxSse").apply {
            isDaemon = true
            start()
        }
        awaitClose {
            call.cancel()
            thread.interrupt()
        }
    }

    @OptIn(ExperimentalCoroutinesApi::class)
    fun cameraStream(profile: RobotProfile, streamProfile: String): Flow<ByteArray> = callbackFlow {
        val safeProfile = streamProfile.lowercase().ifBlank { "medium" }
        val client = streamingClientFor(profile)
        val url = CertificatePinning.baseUrl(profile.host, profile.port) +
            "api/v1/camera/stream?profile=$safeProfile"
        val request = Request.Builder()
            .url(url)
            .header("Accept", "multipart/x-mixed-replace")
            .build()
        val call = client.newCall(request)
        val thread = Thread({
            try {
                call.execute().use { response ->
                    if (!response.isSuccessful) {
                        val bodyText = try {
                            response.body?.string()
                        } catch (_: Exception) {
                            null
                        }
                        close(IOException(parseErrorBody(response.code, bodyText)))
                        return@use
                    }
                    val source = response.body?.source() ?: throw IOException("Empty camera stream")
                    while (!source.exhausted()) {
                        val line = source.readUtf8Line() ?: break
                        if (!line.startsWith("--")) continue
                        var contentLength = -1L
                        while (true) {
                            val header = source.readUtf8Line() ?: break
                            if (header.isEmpty()) break
                            if (header.startsWith("Content-Length:", ignoreCase = true)) {
                                contentLength = header.substringAfter(':').trim().toLongOrNull() ?: -1L
                            }
                        }
                        if (contentLength <= 0 || contentLength > 4L * 1024L * 1024L) {
                            throw IOException("Invalid MJPEG frame length: $contentLength")
                        }
                        val frame = source.readByteArray(contentLength)
                        if (frame.isNotEmpty()) {
                            trySend(frame)
                        }
                    }
                    close()
                }
            } catch (error: Exception) {
                close(error)
            }
        }, "ShatroxMjpeg").apply {
            isDaemon = true
            start()
        }
        awaitClose {
            call.cancel()
            thread.interrupt()
        }
    }.conflate()

    // ------------------------------------------------------------------
    // Controls
    // ------------------------------------------------------------------
    suspend fun motion(profile: RobotProfile, request: MotionRequest): ApiResult<ActionResponse> =
        safeProfileCall(profile) { it.motion(request) }

    suspend fun stop(profile: RobotProfile): ApiResult<ActionResponse> {
        return try {
            ApiResult.Success(stopApiFor(profile).stop())
        } catch (error: CancellationException) {
            throw error
        } catch (error: Exception) {
            mapFailure(error)
        }
    }

    suspend fun silentStop(profile: RobotProfile): ApiResult<ActionResponse> {
        return try {
            ApiResult.Success(stopApiFor(profile).motion(MotionRequest(action = "stop", hold = true)))
        } catch (error: CancellationException) {
            throw error
        } catch (error: Exception) {
            mapFailure(error)
        }
    }

    suspend fun explore(profile: RobotProfile, enabled: Boolean): ApiResult<ActionResponse> =
        safeProfileCall(profile) { it.explore(ExploreRequest(enabled)) }

    suspend fun obstacleBehavior(profile: RobotProfile, behavior: String): ApiResult<ActionResponse> =
        safeProfileCall(profile) { it.obstacleBehavior(ObstacleBehaviorRequest(behavior)) }

    suspend fun volume(profile: RobotProfile, percent: Int): ApiResult<ActionResponse> =
        safeProfileCall(profile) { it.volume(VolumeRequest(percent.coerceIn(0, 100))) }

    suspend fun captureCamera(profile: RobotProfile): ApiResult<ActionResponse> =
        safeProfileCall(profile) { it.captureCamera() }

    suspend fun assistant(profile: RobotProfile, text: String): ApiResult<ActionResponse> =
        safeProfileCall(profile) { it.assistant(AssistantRequest(text)) }

    suspend fun reset(profile: RobotProfile): ApiResult<ActionResponse> =
        safeProfileCall(profile) { it.reset() }

    suspend fun listen(profile: RobotProfile, action: String): ApiResult<ActionResponse> =
        safeProfileCall(profile) { it.listen(ListenRequest(action)) }

    suspend fun power(profile: RobotProfile, action: String): ApiResult<ActionResponse> =
        safeProfileCall(profile) {
            it.power(PowerRequest(action = action, confirm = action.uppercase()))
        }
}
