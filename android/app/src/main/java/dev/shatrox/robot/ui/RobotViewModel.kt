package dev.shatrox.robot.ui

import android.graphics.BitmapFactory
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import dev.shatrox.robot.data.ActionResponse
import dev.shatrox.robot.data.ApiResult
import dev.shatrox.robot.data.AppSettings
import dev.shatrox.robot.data.ConnectionTestResult
import dev.shatrox.robot.data.DiagnosticsResponse
import dev.shatrox.robot.data.DiscoveredRobot
import dev.shatrox.robot.data.LiveResponse
import dev.shatrox.robot.data.MdnsDiscovery
import dev.shatrox.robot.data.MotionRequest
import dev.shatrox.robot.data.PairingQr
import dev.shatrox.robot.data.RobotCandidate
import dev.shatrox.robot.data.RobotInfo
import dev.shatrox.robot.data.RobotPreferences
import dev.shatrox.robot.data.RobotProfile
import dev.shatrox.robot.data.RobotRepository
import dev.shatrox.robot.data.isRoamingMatchFor
import dev.shatrox.robot.data.safetyCodeForFingerprint
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.util.UUID
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong
import kotlin.math.max

enum class PairingPhase {
    IDLE,
    PROBING,
    REQUESTING,
    WAITING,
    COMPLETING,
    SUCCESS,
    ERROR,
}

data class PairingUiState(
    val phase: PairingPhase = PairingPhase.IDLE,
    val candidate: RobotCandidate? = null,
    val manualHost: String = "",
    val manualPort: String = "8081",
    val robotName: String = "",
    val safetyCode: String = "",
    val code: String = "",
    val remainingSeconds: Int = 0,
    val fingerprintConfirmed: Boolean = false,
    val error: String? = null,
    val message: String? = null,
)

enum class LiveStreamStatus {
    IDLE,
    CONNECTING,
    STREAMING,
    PAUSED,
    ERROR,
}

data class LiveStreamUi(
    val status: LiveStreamStatus = LiveStreamStatus.IDLE,
    val error: String? = null,
    val frame: ImageBitmap? = null,
    val quality: String = "medium",
)

data class AssistantMessage(
    val id: String,
    val isUser: Boolean,
    val text: String,
    val badge: String = "",
    val photo: ImageBitmap? = null,
    val timestampMs: Long = System.currentTimeMillis(),
)

data class RobotUiState(
    val settingsLoaded: Boolean = false,
    val profile: RobotProfile = RobotProfile(),
    val preferences: RobotPreferences = RobotPreferences(),
    val discoveredRobots: List<DiscoveredRobot> = emptyList(),
    val discoveryRunning: Boolean = false,
    val discoveryError: String? = null,
    val pairing: PairingUiState = PairingUiState(),
    val live: LiveResponse? = null,
    val liveError: String? = null,
    val liveLoading: Boolean = false,
    val lastUpdated: Long? = null,
    val info: RobotInfo? = null,
    val diagnostics: DiagnosticsResponse? = null,
    val diagnosticsLoading: Boolean = false,
    val diagnosticsError: String? = null,
    val photo: ImageBitmap? = null,
    val photoError: String? = null,
    val photoBusy: Boolean = false,
    val actionBusy: Boolean = false,
    val connectionTest: ConnectionTestResult? = null,
    val testingConnection: Boolean = false,
    val liveStream: LiveStreamUi = LiveStreamUi(),
    val assistantMessages: List<AssistantMessage> = emptyList(),
    val activeHoldDirection: String? = null,
    val roaming: Boolean = false,
)

sealed interface UiEvent {
    data class Message(val text: String) : UiEvent
}

class RobotViewModel(
    private val repository: RobotRepository,
    private val discovery: MdnsDiscovery,
    private val deviceName: String,
) : ViewModel() {
    private val _uiState = MutableStateFlow(RobotUiState())
    val uiState: StateFlow<RobotUiState> = _uiState.asStateFlow()

    private val _events = MutableSharedFlow<UiEvent>(extraBufferCapacity = 16)
    val events: SharedFlow<UiEvent> = _events.asSharedFlow()

    private val liveMutex = Mutex()
    private val photoMutex = Mutex()
    private val diagnosticsMutex = Mutex()
    private var liveJob: Job? = null
    private var discoveryJob: Job? = null
    private var roamJob: Job? = null
    private var lastRoamAttemptMs: Long = 0L
    private var pairingJob: Job? = null
    private var pairingCountdownJob: Job? = null
    private var liveStreamJob: Job? = null
    private var holdDriveJob: Job? = null
    @Volatile
    private var holdDriveAction: String? = null
    @Volatile
    private var holdDriveSpeed: Int = 80
    @Volatile
    private var twistDriveActive: Boolean = false
    @Volatile
    private var twistLinear: Double = 0.0
    @Volatile
    private var twistAngular: Double = 0.0
    private var lastSyncedQuestion: String = ""
    private var lastSyncedAnswer: String = ""
    private var appForeground: Boolean = true
    private val activeActionCount = AtomicInteger(0)
    private val profileGeneration = AtomicLong(0L)
    private var lastPhotoKey: Pair<String, Long?>? = null
    private var lastProfileKey: String? = null
    private val pendingDeviceId: String = UUID.randomUUID().toString()

    init {
        viewModelScope.launch {
            repository.settings.collect { appSettings ->
                handleSettings(appSettings)
            }
        }
    }

    private fun emitMessage(message: String) {
        if (message.isNotBlank()) {
            _events.tryEmit(UiEvent.Message(message))
        }
    }

    private fun handleSettings(settings: AppSettings) {
        val profileKey = listOf(
            settings.profile.host,
            settings.profile.port,
            settings.profile.serverId,
            settings.profile.certificateFingerprint,
            settings.profile.deviceToken,
            settings.profile.deviceId,
        ).joinToString("|")
        _uiState.update {
            it.copy(
                settingsLoaded = true,
                profile = settings.profile,
                preferences = settings.preferences,
            )
        }
        if (profileKey != lastProfileKey) {
            lastProfileKey = profileKey
            onProfileChanged(settings.profile)
        }
    }

    private fun onProfileChanged(profile: RobotProfile) {
        profileGeneration.incrementAndGet()
        liveJob?.cancel()
        liveJob = null
        stopAutoRoam()
        stopLiveStream(resetFrame = true)
        cancelHoldDrive(sendStop = false)
        lastPhotoKey = null
        lastSyncedQuestion = ""
        lastSyncedAnswer = ""
        _uiState.update {
            it.copy(
                live = null,
                liveError = null,
                liveLoading = false,
                lastUpdated = null,
                info = null,
                diagnostics = null,
                diagnosticsError = null,
                diagnosticsLoading = false,
                photo = null,
                photoError = null,
                photoBusy = false,
                testingConnection = false,
                connectionTest = null,
                assistantMessages = emptyList(),
                activeHoldDirection = null,
            )
        }
        if (!profile.configured) return
        stopDiscovery()
        if (appForeground) {
            startLiveLoop(profile)
            viewModelScope.launch { refreshInfo(profile) }
            viewModelScope.launch { refreshDiagnosticsInternal(profile) }
        }
    }

    private fun startLiveLoop(profile: RobotProfile) {
        if (!profile.configured || !appForeground) return
        liveJob?.cancel()
        liveJob = viewModelScope.launch {
            while (isActive) {
                try {
                    repository.liveEvents(profile).collect { live ->
                        applyLive(profile, live)
                    }
                } catch (error: CancellationException) {
                    throw error
                } catch (_: Exception) {
                    // Fall back to REST polling below when SSE is unavailable.
                }
                if (!isActive) break
                val pollStart = System.currentTimeMillis()
                while (isActive && System.currentTimeMillis() - pollStart < 20_000L) {
                    refreshLiveInternal(profile, silent = true)
                    delay(1500L)
                }
                delay(1000L)
            }
        }
    }

    fun setAppForeground(foreground: Boolean) {
        if (appForeground == foreground) return
        appForeground = foreground
        if (!foreground) {
            liveJob?.cancel()
            liveJob = null
            stopAutoRoam()
            cancelHoldDrive(sendStop = true)
            stopLiveStream(resetFrame = false)
            return
        }
        val profile = _uiState.value.profile
        if (profile.configured && liveJob?.isActive != true) {
            startLiveLoop(profile)
            if (_uiState.value.info == null) {
                viewModelScope.launch { refreshInfo(profile) }
            }
            if (_uiState.value.diagnostics == null) {
                viewModelScope.launch { refreshDiagnosticsInternal(profile) }
            }
        }
    }

    private suspend fun refreshInfo(profile: RobotProfile) {
        when (val result = repository.info(profile)) {
            is ApiResult.Success -> _uiState.update { it.copy(info = result.data) }
            is ApiResult.Failure -> Unit
        }
    }

    private fun applyLive(profile: RobotProfile, live: LiveResponse) {
        stopAutoRoam()
        val q = live.state.question.trim()
        val a = live.state.answer.trim()
        val rawState = live.state.state.lowercase()
        _uiState.update { current ->
            var messages = current.assistantMessages
            if (q.isNotBlank() && q != lastSyncedQuestion) {
                lastSyncedQuestion = q
                val lastUser = messages.lastOrNull { it.isUser }
                if (lastUser == null || !lastUser.text.equals(q, ignoreCase = true)) {
                    messages = (messages + AssistantMessage(
                        id = "u-${System.nanoTime()}",
                        isUser = true,
                        text = q,
                    )).takeLast(40)
                }
            }
            if (a.isNotBlank() && a != lastSyncedAnswer) {
                lastSyncedAnswer = a
                val badge = when {
                    rawState == "camera" || q.contains("see", ignoreCase = true) -> "VISION"
                    q.contains("vital", ignoreCase = true) ||
                        q.contains("status", ignoreCase = true) ||
                        q.contains("diagnostic", ignoreCase = true) -> "PULSE"
                    else -> "SHATROX"
                }
                val attachPhoto = if (badge == "VISION") current.photo else null
                messages = (messages + AssistantMessage(
                    id = "r-${System.nanoTime()}",
                    isUser = false,
                    text = a,
                    badge = badge,
                    photo = attachPhoto,
                )).takeLast(40)
            }
            current.copy(
                live = live,
                liveError = null,
                liveLoading = false,
                lastUpdated = System.currentTimeMillis(),
                assistantMessages = messages,
            )
        }
        if (live.camera.available) {
            val key = live.camera.mtime.toString() to live.camera.size
            if (key != lastPhotoKey) {
                lastPhotoKey = key
                viewModelScope.launch { refreshPhotoInternal(profile, force = true) }
            }
        }
    }

    // ------------------------------------------------------------------
    // Discovery and pairing
    // ------------------------------------------------------------------
    fun startDiscovery() {
        if (_uiState.value.profile.configured) return
        if (discoveryJob?.isActive == true) return
        _uiState.update {
            it.copy(discoveryRunning = true, discoveryError = null)
        }
        discoveryJob = viewModelScope.launch {
            try {
                discovery.discover().collect { robots ->
                    _uiState.update { it.copy(discoveredRobots = robots) }
                }
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                _uiState.update {
                    it.copy(discoveryError = error.message ?: "Robot discovery failed.")
                }
            } finally {
                _uiState.update { it.copy(discoveryRunning = false) }
            }
        }
    }

    fun stopDiscovery() {
        discoveryJob?.cancel()
        discoveryJob = null
        _uiState.update { it.copy(discoveryRunning = false) }
    }

    fun refreshDiscovery() {
        stopDiscovery()
        startDiscovery()
    }

    private fun stopPairingCountdown() {
        pairingCountdownJob?.cancel()
        pairingCountdownJob = null
    }

    private fun resetPairing() {
        pairingJob?.cancel()
        pairingJob = null
        stopPairingCountdown()
        _uiState.update { it.copy(pairing = PairingUiState()) }
    }

    fun clearPairingError() {
        _uiState.update { state ->
            state.copy(pairing = state.pairing.copy(error = null, message = null))
        }
    }

    fun cancelPairing() {
        resetPairing()
    }

    private fun startPairingCountdown(seconds: Int) {
        stopPairingCountdown()
        _uiState.update { state ->
            state.copy(pairing = state.pairing.copy(remainingSeconds = seconds))
        }
        pairingCountdownJob = viewModelScope.launch {
            var remaining = seconds
            while (remoteActive() && remaining > 0) {
                delay(1000L)
                remaining = max(0, remaining - 1)
                _uiState.update { state ->
                    if (!remoteActive()) state else state.copy(
                        pairing = state.pairing.copy(remainingSeconds = remaining)
                    )
                }
            }
            if (remoteActive() && remaining == 0) {
                _uiState.update { state ->
                    state.copy(
                        pairing = state.pairing.copy(
                            phase = PairingPhase.ERROR,
                            error = "Pairing timed out. Start pairing again.",
                        )
                    )
                }
            }
        }
    }

    private fun remoteActive(): Boolean =
        _uiState.value.pairing.phase == PairingPhase.WAITING ||
            _uiState.value.pairing.phase == PairingPhase.COMPLETING

    fun startPairingWithDiscoveredRobot(robot: DiscoveredRobot) {
        if (_uiState.value.pairing.phase == PairingPhase.PROBING ||
            _uiState.value.pairing.phase == PairingPhase.REQUESTING ||
            _uiState.value.pairing.phase == PairingPhase.COMPLETING
        ) {
            return
        }
        stopPairingCountdown()
        val candidate = RobotCandidate(
            host = robot.host,
            port = robot.port,
            robotName = robot.robotName,
            serverId = robot.serverId,
            fingerprint = robot.fingerprint,
        )
        _uiState.update {
            it.copy(
                pairing = PairingUiState(
                    phase = PairingPhase.REQUESTING,
                    candidate = candidate,
                    robotName = robot.robotName,
                    safetyCode = robot.safetyCode,
                    manualHost = robot.host,
                    manualPort = robot.port.toString(),
                )
            )
        }
        pairingJob?.cancel()
        pairingJob = viewModelScope.launch {
            when (val result = repository.requestPairing(candidate, deviceName)) {
                is ApiResult.Failure -> {
                    _uiState.update {
                        it.copy(
                            pairing = it.pairing.copy(
                                phase = PairingPhase.ERROR,
                                error = result.message,
                            )
                        )
                    }
                }
                is ApiResult.Success -> {
                    val response = result.data
                    val responseFingerprint = response.fingerprint
                        .takeIf { it.isNotBlank() }
                        ?.let { dev.shatrox.robot.data.CertificatePinning.normalizeFingerprint(it) }
                    if (responseFingerprint != null &&
                        responseFingerprint != candidate.fingerprint
                    ) {
                        _uiState.update {
                            it.copy(
                                pairing = it.pairing.copy(
                                    phase = PairingPhase.ERROR,
                                    error = "Robot certificate did not match discovery. Start again.",
                                )
                            )
                        }
                        return@launch
                    }
                    val updated = candidate.copy(
                        robotName = response.robotName.ifBlank { candidate.robotName },
                        serverId = response.serverId.ifBlank { candidate.serverId },
                    )
                    _uiState.update {
                        it.copy(
                            pairing = it.pairing.copy(
                                phase = PairingPhase.WAITING,
                                candidate = updated,
                                robotName = updated.robotName,
                                safetyCode = updated.safetyCode,
                                code = "",
                                fingerprintConfirmed = false,
                                error = null,
                            )
                        )
                    }
                    startPairingCountdown(response.expiresInSeconds)
                }
            }
        }
    }

    fun startManualPairing(hostInput: String, portInput: String) {
        val host = hostInput.trim().trim('[', ']')
        val port = portInput.trim().toIntOrNull()
        if (host.isBlank()) {
            emitMessage("Enter the robot address or hostname.")
            return
        }
        if (port == null || port !in 1..65535) {
            emitMessage("Enter a valid port (default 8081).")
            return
        }
        if (_uiState.value.pairing.phase == PairingPhase.PROBING ||
            _uiState.value.pairing.phase == PairingPhase.REQUESTING ||
            _uiState.value.pairing.phase == PairingPhase.COMPLETING
        ) {
            return
        }
        stopPairingCountdown()
        _uiState.update {
            it.copy(
                pairing = PairingUiState(
                    phase = PairingPhase.PROBING,
                    manualHost = host,
                    manualPort = port.toString(),
                    robotName = "Shatrox",
                )
            )
        }
        pairingJob?.cancel()
        pairingJob = viewModelScope.launch {
            val probe = repository.probeCertificate(host, port)
            if (probe is ApiResult.Failure) {
                _uiState.update {
                    it.copy(
                        pairing = it.pairing.copy(
                            phase = PairingPhase.ERROR,
                            error = probe.message,
                        )
                    )
                }
                return@launch
            }
            val probed = (probe as ApiResult.Success).data
            val candidate = RobotCandidate(
                host = host,
                port = port,
                robotName = "Shatrox",
                serverId = "",
                fingerprint = probed.fingerprint,
            )
            _uiState.update {
                it.copy(
                    pairing = it.pairing.copy(
                        phase = PairingPhase.REQUESTING,
                        candidate = candidate,
                        safetyCode = probed.safetyCode,
                    )
                )
            }
            when (val result = repository.requestPairing(candidate, deviceName)) {
                is ApiResult.Failure -> {
                    _uiState.update {
                        it.copy(
                            pairing = it.pairing.copy(
                                phase = PairingPhase.ERROR,
                                error = result.message,
                            )
                        )
                    }
                }
                is ApiResult.Success -> {
                    val response = result.data
                    val responseFingerprint = response.fingerprint
                        .takeIf { it.isNotBlank() }
                        ?.let { dev.shatrox.robot.data.CertificatePinning.normalizeFingerprint(it) }
                    if (responseFingerprint != null && responseFingerprint != probed.fingerprint) {
                        _uiState.update {
                            it.copy(
                                pairing = it.pairing.copy(
                                    phase = PairingPhase.ERROR,
                                    error = "Robot certificate changed. Start pairing again.",
                                )
                            )
                        }
                        return@launch
                    }
                    val updated = candidate.copy(
                        robotName = response.robotName.ifBlank { "Shatrox" },
                        serverId = response.serverId.ifBlank { "" },
                    )
                    _uiState.update {
                        it.copy(
                            pairing = it.pairing.copy(
                                phase = PairingPhase.WAITING,
                                candidate = updated,
                                robotName = updated.robotName,
                                safetyCode = probed.safetyCode,
                                code = "",
                                fingerprintConfirmed = false,
                                error = null,
                            )
                        )
                    }
                    startPairingCountdown(response.expiresInSeconds)
                }
            }
        }
    }

    fun updatePairingCode(value: String) {
        val digits = value.filter { it.isDigit() }.take(6)
        _uiState.update {
            it.copy(pairing = it.pairing.copy(code = digits, error = null))
        }
    }

    fun setFingerprintConfirmed(confirmed: Boolean) {
        _uiState.update {
            it.copy(pairing = it.pairing.copy(fingerprintConfirmed = confirmed))
        }
    }

    fun submitManualPairing() {
        val pairing = _uiState.value.pairing
        val candidate = pairing.candidate
        if (pairing.phase != PairingPhase.WAITING || candidate == null) {
            emitMessage("Start pairing first.")
            return
        }
        val code = pairing.code.trim()
        if (code.length != 6 || !code.all { it.isDigit() }) {
            emitMessage("Enter the six digit code shown on the robot screen.")
            return
        }
        if (!pairing.fingerprintConfirmed) {
            emitMessage("Confirm that the fingerprint matches the robot screen first.")
            return
        }
        completePairing(candidate, code)
    }

    fun handleQrScanned(raw: String) {
        val payload = PairingQr.parse(raw)
        if (payload == null) {
            _uiState.update {
                it.copy(
                    pairing = it.pairing.copy(
                        error = "That QR code is not a Shatrox pairing code.",
                    )
                )
            }
            return
        }
        val pairing = _uiState.value.pairing
        if (pairing.phase != PairingPhase.WAITING || pairing.candidate == null) {
            _uiState.update {
                it.copy(
                    pairing = it.pairing.copy(
                        error = "Start pairing from the app first, then scan the robot screen.",
                    )
                )
            }
            return
        }
        val candidate = pairing.candidate
        if (payload.fingerprint != candidate.fingerprint) {
            _uiState.update {
                it.copy(
                    pairing = it.pairing.copy(
                        error = "QR certificate fingerprint does not match this robot.",
                    )
                )
            }
            return
        }
        if (candidate.serverId.isNotBlank() && payload.serverId.isNotBlank() &&
            candidate.serverId != payload.serverId
        ) {
            _uiState.update {
                it.copy(
                    pairing = it.pairing.copy(
                        error = "QR robot identity does not match this robot.",
                    )
                )
            }
            return
        }
        val updated = candidate.copy(
            host = payload.host,
            port = payload.port,
            robotName = payload.robotName.ifBlank { candidate.robotName },
            serverId = payload.serverId.ifBlank { candidate.serverId },
            fingerprint = payload.fingerprint,
        )
        _uiState.update {
            it.copy(
                pairing = it.pairing.copy(
                    candidate = updated,
                    robotName = updated.robotName,
                    safetyCode = safetyCodeForFingerprint(updated.fingerprint),
                    code = payload.code,
                    error = null,
                )
            )
        }
        completePairing(updated, payload.code)
    }

    private fun completePairing(candidate: RobotCandidate, code: String) {
        stopPairingCountdown()
        _uiState.update {
            it.copy(pairing = it.pairing.copy(phase = PairingPhase.COMPLETING, error = null))
        }
        pairingJob?.cancel()
        pairingJob = viewModelScope.launch {
            when (val result = repository.completePairing(
                candidate = candidate,
                code = code,
                deviceName = deviceName,
                deviceId = pendingDeviceId,
            )) {
                is ApiResult.Success -> {
                    val profile = result.data
                    repository.saveProfile(profile)
                    stopDiscovery()
                    _uiState.update {
                        it.copy(
                            pairing = it.pairing.copy(
                                phase = PairingPhase.SUCCESS,
                                message = "Your phone is now paired.",
                            )
                        )
                    }
                    emitMessage("Your phone is now paired.")
                }
                is ApiResult.Failure -> {
                    val remain = _uiState.value.pairing.remainingSeconds.coerceAtLeast(1)
                    val stayWaiting = result.code == 400 && result.message.contains("Incorrect code", ignoreCase = true)
                    _uiState.update {
                        it.copy(
                            pairing = it.pairing.copy(
                                phase = if (stayWaiting) PairingPhase.WAITING else PairingPhase.ERROR,
                                error = result.message,
                            )
                        )
                    }
                    if (stayWaiting) {
                        startPairingCountdown(remain)
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------
    // Live state, photo, diagnostics
    // ------------------------------------------------------------------
    fun refreshLive() {
        val profile = _uiState.value.profile
        if (!profile.configured) return
        viewModelScope.launch { refreshLiveInternal(profile, silent = false) }
    }

    private suspend fun refreshLiveInternal(profile: RobotProfile, silent: Boolean) {
        if (!profile.configured) return
        val generation = profileGeneration.get()
        liveMutex.withLock {
            if (!silent) {
                _uiState.update { it.copy(liveLoading = true) }
            }
            when (val result = repository.live(profile)) {
                is ApiResult.Success -> {
                    if (generation != profileGeneration.get()) return@withLock
                    applyLive(profile, result.data)
                }
                is ApiResult.Failure -> {
                    if (generation != profileGeneration.get()) return@withLock
                    _uiState.update {
                        it.copy(liveError = result.message, liveLoading = false)
                    }
                    if (!result.authError) {
                        maybeStartAutoRoam(profile)
                    }
                }
            }
        }
    }

    fun refreshPhoto() {
        val profile = _uiState.value.profile
        if (!profile.configured) return
        viewModelScope.launch { refreshPhotoInternal(profile, force = true) }
    }

    private suspend fun refreshPhotoInternal(profile: RobotProfile, force: Boolean = false) {
        if (!profile.configured) return
        val generation = profileGeneration.get()
        photoMutex.withLock {
            if (!force && _uiState.value.photo != null) return
            _uiState.update { it.copy(photoBusy = true) }
            when (val result = repository.latestPhoto(profile)) {
                is ApiResult.Success -> {
                    val bitmap = withContext(Dispatchers.Default) {
                        try {
                            BitmapFactory.decodeByteArray(result.data, 0, result.data.size)
                        } catch (_: Exception) {
                            null
                        }
                    }
                    if (generation != profileGeneration.get()) return@withLock
                    if (bitmap != null) {
                        _uiState.update {
                            it.copy(
                                photo = bitmap.asImageBitmap(),
                                photoError = null,
                                photoBusy = false,
                            )
                        }
                    } else {
                        _uiState.update {
                            it.copy(photoError = "Could not decode the camera image.", photoBusy = false)
                        }
                    }
                }
                is ApiResult.Failure -> {
                    if (generation != profileGeneration.get()) return@withLock
                    _uiState.update { it.copy(photoError = result.message, photoBusy = false) }
                }
            }
        }
    }

    fun refreshDiagnostics() {
        val profile = _uiState.value.profile
        if (!profile.configured) {
            emitMessage("Pair a robot first.")
            return
        }
        viewModelScope.launch { refreshDiagnosticsInternal(profile) }
    }

    private suspend fun refreshDiagnosticsInternal(profile: RobotProfile) {
        if (!profile.configured) return
        val generation = profileGeneration.get()
        diagnosticsMutex.withLock {
            _uiState.update { it.copy(diagnosticsLoading = true, diagnosticsError = null) }
            when (val result = repository.diagnostics(profile)) {
                is ApiResult.Success -> {
                    if (generation != profileGeneration.get()) return@withLock
                    _uiState.update {
                        it.copy(
                            diagnostics = result.data,
                            diagnosticsLoading = false,
                            diagnosticsError = null,
                        )
                    }
                }
                is ApiResult.Failure -> {
                    if (generation != profileGeneration.get()) return@withLock
                    _uiState.update {
                        it.copy(diagnosticsLoading = false, diagnosticsError = result.message)
                    }
                }
            }
        }
    }

    fun runFullDiagnostics() {
        val profile = _uiState.value.profile
        if (!profile.configured) {
            emitMessage("Pair a robot first.")
            return
        }
        val generation = profileGeneration.get()
        viewModelScope.launch {
            diagnosticsMutex.withLock {
                _uiState.update { it.copy(diagnosticsLoading = true, diagnosticsError = null) }
                when (val result = repository.fullDiagnostics(profile)) {
                    is ApiResult.Success -> {
                        if (generation != profileGeneration.get()) return@withLock
                        val report = result.data
                        _uiState.update {
                            it.copy(
                                diagnostics = report,
                                diagnosticsLoading = false,
                                diagnosticsError = null,
                            )
                        }
                        val warningText = if (report.warningsCount == 0) {
                            "No warnings."
                        } else {
                            "${report.warningsCount} warning(s)."
                        }
                        emitMessage("Full diagnostic complete. $warningText")
                    }
                    is ApiResult.Failure -> {
                        if (generation != profileGeneration.get()) return@withLock
                        _uiState.update {
                            it.copy(diagnosticsLoading = false, diagnosticsError = result.message)
                        }
                        emitMessage(result.message)
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------
    // Controls
    // ------------------------------------------------------------------
    private suspend fun <T> withActionBusy(block: suspend () -> T): T {
        activeActionCount.incrementAndGet()
        _uiState.update { it.copy(actionBusy = true) }
        return try {
            block()
        } finally {
            val remaining = activeActionCount.decrementAndGet().coerceAtLeast(0)
            _uiState.update { it.copy(actionBusy = remaining > 0) }
        }
    }

    private fun performAction(
        afterSuccess: (suspend (RobotProfile) -> Unit)? = null,
        block: suspend (RobotProfile) -> ApiResult<ActionResponse>,
    ) {
        val profile = _uiState.value.profile
        if (!profile.configured) {
            emitMessage("Pair a robot first.")
            return
        }
        val generation = profileGeneration.get()
        viewModelScope.launch {
            withActionBusy {
                when (val result = block(profile)) {
                    is ApiResult.Success -> {
                        if (generation == profileGeneration.get()) {
                            val response = result.data
                            val message = response.message.ifBlank {
                                if (response.ok) "Done." else "Action failed."
                            }
                            emitMessage(message)
                            if (response.ok) {
                                afterSuccess?.invoke(profile)
                                if (generation == profileGeneration.get()) {
                                    refreshLiveInternal(profile, silent = true)
                                }
                            }
                        }
                    }
                    is ApiResult.Failure -> {
                        if (generation == profileGeneration.get()) emitMessage(result.message)
                    }
                }
            }
        }
    }

    fun sendMotion(action: String, speed: Int, duration: Double, angle: Double) {
        cancelHoldDrive(sendStop = false)
        val request = if (action == "move_forward" || action == "move_backward") {
            MotionRequest(action = action, speed = speed, duration = duration)
        } else {
            MotionRequest(action = action, speed = speed, angle = angle)
        }
        performAction { profile -> repository.motion(profile, request) }
    }

    fun startHoldDrive(action: String, speed: Int) {
        val profile = _uiState.value.profile
        if (!profile.configured) {
            emitMessage("Pair a robot first.")
            return
        }
        val clampedSpeed = speed.coerceIn(40, 100)
        twistDriveActive = false
        holdDriveAction = action
        holdDriveSpeed = clampedSpeed
        _uiState.update { it.copy(activeHoldDirection = action) }
        ensureHoldDriveLoop(profile)
    }

    fun updateHoldDrive(action: String, speed: Int) {
        if (holdDriveJob?.isActive != true) {
            startHoldDrive(action, speed)
            return
        }
        twistDriveActive = false
        holdDriveAction = action
        holdDriveSpeed = speed.coerceIn(40, 100)
        if (_uiState.value.activeHoldDirection != action) {
            _uiState.update { it.copy(activeHoldDirection = action) }
        }
    }

    fun updateTwistDrive(linear: Double, angular: Double) {
        val profile = _uiState.value.profile
        if (!profile.configured) {
            emitMessage("Pair a robot first.")
            return
        }
        val lin = linear.coerceIn(-1.0, 1.0)
        val ang = angular.coerceIn(-1.0, 1.0)
        if (kotlin.math.abs(lin) < 0.02 && kotlin.math.abs(ang) < 0.02) {
            stopHoldDrive()
            return
        }
        val supportsTwist = _uiState.value.info?.capabilities?.twistDrive == true
        val label = if (kotlin.math.abs(lin) >= kotlin.math.abs(ang)) {
            if (lin >= 0.0) "move_forward" else "move_backward"
        } else {
            if (ang >= 0.0) "turn_left" else "turn_right"
        }
        if (!supportsTwist) {
            val mag = kotlin.math.hypot(lin, ang).coerceIn(0.0, 1.0)
            val fallbackSpeed = (45 + 55 * mag).toInt().coerceIn(45, 100)
            updateHoldDrive(label, fallbackSpeed)
            return
        }
        twistDriveActive = true
        twistLinear = lin
        twistAngular = ang
        holdDriveAction = label
        if (_uiState.value.activeHoldDirection != label) {
            _uiState.update { it.copy(activeHoldDirection = label) }
        }
        ensureHoldDriveLoop(profile)
    }

    private fun ensureHoldDriveLoop(profile: RobotProfile) {
        if (holdDriveJob?.isActive == true) return
        holdDriveJob = viewModelScope.launch {
            var lastErrorMs = 0L
            while (isActive) {
                val request = if (twistDriveActive) {
                    MotionRequest(
                        action = "drive_twist",
                        linear = twistLinear,
                        angular = twistAngular,
                        ttl = 0.55,
                    )
                } else {
                    val currentAction = holdDriveAction ?: break
                    MotionRequest(
                        action = currentAction,
                        speed = holdDriveSpeed,
                        hold = true,
                        ttl = 0.55,
                    )
                }
                val res = repository.motion(profile, request)
                when (res) {
                    is ApiResult.Success -> {
                        if (!res.data.ok) {
                            val now = System.currentTimeMillis()
                            if (now - lastErrorMs > 1200L) {
                                lastErrorMs = now
                                emitMessage(res.data.message.ifBlank { "Blocked by obstacle." })
                            }
                        }
                    }
                    is ApiResult.Failure -> {
                        val now = System.currentTimeMillis()
                        if (now - lastErrorMs > 1500L) {
                            lastErrorMs = now
                            emitMessage(res.message)
                        }
                    }
                }
                delay(if (twistDriveActive) 180L else 220L)
            }
        }
    }

    fun stopHoldDrive() {
        cancelHoldDrive(sendStop = true)
    }

    private fun cancelHoldDrive(sendStop: Boolean) {
        val wasActive = holdDriveJob?.isActive == true || holdDriveAction != null || twistDriveActive
        holdDriveAction = null
        twistDriveActive = false
        twistLinear = 0.0
        twistAngular = 0.0
        holdDriveJob?.cancel()
        holdDriveJob = null
        if (_uiState.value.activeHoldDirection != null) {
            _uiState.update { it.copy(activeHoldDirection = null) }
        }
        if (sendStop && wasActive) {
            val profile = _uiState.value.profile
            if (profile.configured) {
                viewModelScope.launch {
                    repository.silentStop(profile)
                    refreshLiveInternal(profile, silent = true)
                }
            }
        }
    }

    fun stopRobot() {
        cancelHoldDrive(sendStop = false)
        val profile = _uiState.value.profile
        if (!profile.configured) {
            emitMessage("Pair a robot first.")
            return
        }
        viewModelScope.launch {
            when (val result = repository.stop(profile)) {
                is ApiResult.Success -> {
                    emitMessage(result.data.message.ifBlank { "Emergency stop sent." })
                    refreshLiveInternal(profile, silent = true)
                }
                is ApiResult.Failure -> emitMessage(result.message)
            }
        }
    }

    fun setExplore(enabled: Boolean) {
        performAction { profile -> repository.explore(profile, enabled) }
    }

    fun setObstacleBehavior(behavior: String) {
        performAction { profile -> repository.obstacleBehavior(profile, behavior) }
    }

    fun setVolume(percent: Int) {
        val profile = _uiState.value.profile
        if (!profile.configured) {
            emitMessage("Pair a robot first.")
            return
        }
        val clamped = percent.coerceIn(0, 100)
        viewModelScope.launch {
            withActionBusy {
                when (val result = repository.volume(profile, clamped)) {
                    is ApiResult.Success -> {
                        emitMessage(result.data.message.ifBlank { "Volume updated." })
                        delay(800L)
                        refreshLiveInternal(profile, silent = true)
                    }
                    is ApiResult.Failure -> emitMessage(result.message)
                }
            }
        }
    }

    fun captureCamera() {
        val profile = _uiState.value.profile
        if (!profile.configured) {
            emitMessage("Pair a robot first.")
            return
        }
        viewModelScope.launch {
            withActionBusy {
                _uiState.update { it.copy(photoBusy = true) }
                try {
                    when (val result = repository.captureCamera(profile)) {
                        is ApiResult.Success -> {
                            emitMessage(result.data.message.ifBlank { "Camera capture completed." })
                            refreshLiveInternal(profile, silent = true)
                            refreshPhotoInternal(profile, force = true)
                        }
                        is ApiResult.Failure -> emitMessage(result.message)
                    }
                } finally {
                    _uiState.update { it.copy(photoBusy = false) }
                }
            }
        }
    }

    fun sendAssistant(text: String) {
        val trimmed = text.trim()
        if (trimmed.isEmpty()) {
            emitMessage("Type a command first.")
            return
        }
        val profile = _uiState.value.profile
        if (!profile.configured) {
            emitMessage("Pair a robot first.")
            return
        }
        lastSyncedQuestion = trimmed
        _uiState.update { current ->
            current.copy(
                assistantMessages = (current.assistantMessages + AssistantMessage(
                    id = "u-${System.nanoTime()}",
                    isUser = true,
                    text = trimmed,
                )).takeLast(40)
            )
        }
        viewModelScope.launch {
            withActionBusy {
                when (val result = repository.assistant(profile, trimmed)) {
                    is ApiResult.Success -> {
                        val response = result.data
                        if (!response.ok) {
                            emitMessage(response.message.ifBlank { "Command rejected." })
                        } else {
                            delay(600L)
                            refreshLiveInternal(profile, silent = true)
                        }
                    }
                    is ApiResult.Failure -> emitMessage(result.message)
                }
            }
        }
    }

    fun startListening() {
        performAction { profile -> repository.listen(profile, "start") }
    }

    fun stopListening() {
        performAction { profile -> repository.listen(profile, "stop") }
    }

    fun resetConversation() {
        performAction(
            afterSuccess = {
                lastSyncedQuestion = ""
                lastSyncedAnswer = ""
                _uiState.update { it.copy(assistantMessages = emptyList()) }
            }
        ) { profile -> repository.reset(profile) }
    }

    fun setStreamProfile(streamProfile: String) {
        val next = _uiState.value.preferences.copy(streamProfile = streamProfile)
        val wasStreaming = liveStreamJob?.isActive == true
        updatePreferences(next)
        if (wasStreaming) {
            stopLiveStream(resetFrame = false)
            startLiveStream()
        }
    }

    // ------------------------------------------------------------------
    // Live MJPEG stream
    // ------------------------------------------------------------------
    fun startLiveStream() {
        val profile = _uiState.value.profile
        if (!profile.configured || liveStreamJob?.isActive == true) return
        val quality = _uiState.value.preferences.streamProfile
        _uiState.update {
            it.copy(
                liveStream = it.liveStream.copy(
                    status = LiveStreamStatus.CONNECTING,
                    error = null,
                    quality = quality,
                )
            )
        }
        liveStreamJob = viewModelScope.launch {
            var backoffMs = 1000L
            while (isActive) {
                try {
                    repository.cameraStream(profile, quality).collect { bytes ->
                        val bitmap = withContext(Dispatchers.Default) {
                            try {
                                BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                            } catch (_: Exception) {
                                null
                            }
                        }
                        if (bitmap != null) {
                            _uiState.update {
                                it.copy(
                                    liveStream = it.liveStream.copy(
                                        status = LiveStreamStatus.STREAMING,
                                        error = null,
                                        frame = bitmap.asImageBitmap(),
                                        quality = quality,
                                    )
                                )
                            }
                            backoffMs = 1000L
                        }
                    }
                    _uiState.update {
                        it.copy(
                            liveStream = it.liveStream.copy(
                                status = LiveStreamStatus.PAUSED,
                                error = "Paused while the robot camera is busy.",
                            )
                        )
                    }
                    backoffMs = 1500L
                } catch (error: CancellationException) {
                    throw error
                } catch (error: Exception) {
                    val raw = error.message.orEmpty()
                    val friendly = when {
                        raw.contains("busy", ignoreCase = true) -> "Camera is busy on the robot."
                        raw.contains("camera", ignoreCase = true) && raw.contains("disabled", ignoreCase = true) ->
                            "Camera is disabled on the robot."
                        raw.isNotBlank() -> raw
                        else -> "Live view unavailable."
                    }
                    _uiState.update {
                        it.copy(
                            liveStream = it.liveStream.copy(
                                status = LiveStreamStatus.ERROR,
                                error = friendly,
                            )
                        )
                    }
                }
                delay(backoffMs)
                backoffMs = (backoffMs * 2).coerceAtMost(5000L)
                if (isActive) {
                    _uiState.update {
                        it.copy(
                            liveStream = it.liveStream.copy(
                                status = LiveStreamStatus.CONNECTING,
                                quality = quality,
                            )
                        )
                    }
                }
            }
        }
    }

    fun stopLiveStream(resetFrame: Boolean = false) {
        liveStreamJob?.cancel()
        liveStreamJob = null
        _uiState.update {
            it.copy(
                liveStream = it.liveStream.copy(
                    status = LiveStreamStatus.IDLE,
                    error = null,
                    frame = if (resetFrame) null else it.liveStream.frame,
                )
            )
        }
    }

    // ------------------------------------------------------------------
    // Settings, roaming, power, unpair
    // ------------------------------------------------------------------
    private fun stopAutoRoam() {
        roamJob?.cancel()
        roamJob = null
        if (_uiState.value.roaming) {
            _uiState.update { it.copy(roaming = false) }
        }
    }

    private fun maybeStartAutoRoam(profile: RobotProfile, force: Boolean = false) {
        if (!profile.configured || !appForeground) return
        if (roamJob?.isActive == true) return
        val now = System.currentTimeMillis()
        if (!force && now - lastRoamAttemptMs < 12_000L) return
        lastRoamAttemptMs = now
        _uiState.update { it.copy(roaming = true) }
        roamJob = viewModelScope.launch {
            try {
                kotlinx.coroutines.withTimeoutOrNull(10_000L) {
                    discovery.discover().collect { robots ->
                        val match = robots.firstOrNull { isRoamingMatchFor(profile, it) }
                        if (match != null) {
                            val candidate = profile.copy(
                                host = match.host.trim(),
                                port = match.port,
                                robotName = match.robotName.ifBlank { profile.robotName },
                                serverId = match.serverId.ifBlank { profile.serverId },
                            )
                            val check = repository.testConnection(candidate)
                            if (check.ok) {
                                repository.saveProfile(candidate)
                                emitMessage("Reconnected to ${candidate.robotName} at ${candidate.host}.")
                                throw CancellationException("Roamed successfully")
                            }
                        }
                    }
                }
            } catch (error: CancellationException) {
                throw error
            } catch (_: Exception) {
                // Ignore transient mDNS errors during background roaming.
            } finally {
                _uiState.update { it.copy(roaming = false) }
            }
        }
    }

    fun roamNow() {
        val profile = _uiState.value.profile
        if (!profile.configured) {
            emitMessage("Pair a robot first.")
            return
        }
        if (roamJob?.isActive == true) return
        emitMessage("Searching local network for ${profile.robotName.ifBlank { "Shatrox" }}...")
        maybeStartAutoRoam(profile, force = true)
    }

    fun switchRobotAddress(hostInput: String, portInput: String) {
        val profile = _uiState.value.profile
        if (!profile.configured) {
            emitMessage("Pair a robot first.")
            return
        }
        val host = hostInput.trim().trim('[', ']')
        val port = portInput.trim().toIntOrNull()
        if (host.isBlank() || !dev.shatrox.robot.data.CertificatePinning.isValidHost(host)) {
            emitMessage("Enter a valid robot IP or hostname.")
            return
        }
        if (port == null || port !in 1..65535) {
            emitMessage("Enter a valid port (default 8081).")
            return
        }
        val generation = profileGeneration.get()
        viewModelScope.launch {
            _uiState.update { it.copy(testingConnection = true, connectionTest = null) }
            val candidate = profile.copy(host = host, port = port)
            val result = repository.testConnection(candidate)
            if (generation != profileGeneration.get()) return@launch
            _uiState.update {
                it.copy(
                    testingConnection = false,
                    connectionTest = result,
                    info = result.robotInfo ?: it.info,
                )
            }
            if (result.ok) {
                repository.saveProfile(candidate)
                emitMessage("Switched robot address to $host:$port.")
            } else {
                emitMessage(result.message)
            }
        }
    }

    fun updatePreferences(preferences: RobotPreferences) {
        _uiState.update { it.copy(preferences = preferences) }
        viewModelScope.launch { repository.savePreferences(preferences) }
    }

    fun testConnection() {
        val profile = _uiState.value.profile
        if (!profile.configured) {
            emitMessage("Pair a robot first.")
            return
        }
        val generation = profileGeneration.get()
        viewModelScope.launch {
            _uiState.update { it.copy(testingConnection = true, connectionTest = null) }
            val result = repository.testConnection(profile)
            if (generation != profileGeneration.get()) return@launch
            _uiState.update {
                it.copy(
                    testingConnection = false,
                    connectionTest = result,
                    info = result.robotInfo ?: it.info,
                )
            }
            emitMessage(result.message)
        }
    }

    fun unpairRobot() {
        val profile = _uiState.value.profile
        if (!profile.configured) {
            emitMessage("No robot is paired.")
            return
        }
        viewModelScope.launch {
            when (val result = repository.unpairSelf(profile)) {
                is ApiResult.Success -> {
                    repository.clearProfile()
                    resetPairing()
                    _uiState.update { it.copy(discoveredRobots = emptyList(), connectionTest = null) }
                    emitMessage("This phone has been unpaired.")
                }
                is ApiResult.Failure -> {
                    if (result.code == 401 || result.code == 404) {
                        repository.clearProfile()
                        resetPairing()
                        _uiState.update { it.copy(discoveredRobots = emptyList(), connectionTest = null) }
                        emitMessage("Pairing cleared.")
                    } else {
                        emitMessage(result.message)
                    }
                }
            }
        }
    }

    fun forgetRobotLocally() {
        viewModelScope.launch {
            repository.clearProfile()
            resetPairing()
            _uiState.update { it.copy(discoveredRobots = emptyList(), connectionTest = null) }
            emitMessage("Robot removed from this phone.")
        }
    }

    fun shutdownRobot() {
        performPower("shutdown")
    }

    fun rebootRobot() {
        performPower("reboot")
    }

    private fun performPower(action: String) {
        val profile = _uiState.value.profile
        if (!profile.configured) {
            emitMessage("Pair a robot first.")
            return
        }
        viewModelScope.launch {
            withActionBusy {
                when (val result = repository.power(profile, action)) {
                    is ApiResult.Success -> emitMessage(result.data.message.ifBlank {
                        if (action == "shutdown") "Shutting down in 3 seconds." else "Rebooting in 3 seconds."
                    })
                    is ApiResult.Failure -> emitMessage(result.message)
                }
            }
        }
    }
}
