package dev.shatrox.robot.data

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonElement
import java.util.Locale

enum class ThemeMode(val storageValue: String) {
    SYSTEM("system"),
    LIGHT("light"),
    DARK("dark");

    companion object {
        fun fromStorage(value: String?): ThemeMode =
            entries.firstOrNull { it.storageValue == value } ?: SYSTEM
    }
}

@Serializable
data class RobotProfile(
    val host: String = "",
    val port: Int = 8081,
    val serverId: String = "",
    val robotName: String = "Shatrox",
    val certificateFingerprint: String = "",
    val certificateSafetyCode: String = "",
    val deviceToken: String = "",
    val deviceId: String = "",
    val apiVersion: Int = 1,
) {
    val configured: Boolean
        get() = host.isNotBlank() &&
            port in 1..65535 &&
            certificateFingerprint.isNotBlank() &&
            deviceToken.isNotBlank()
}

enum class DriveMode(val storageValue: String) {
    HOLD("hold"),
    STEP("step");

    companion object {
        fun fromStorage(value: String?): DriveMode =
            entries.firstOrNull { it.storageValue == value } ?: HOLD
    }
}

enum class DriveInputStyle {
    DPAD,
    STICK,
}

data class RobotPreferences(
    val themeMode: ThemeMode = ThemeMode.SYSTEM,
    val liveViewEnabled: Boolean = false,
    val streamProfile: String = "medium",
    val hapticsEnabled: Boolean = true,
    val driveMode: DriveMode = DriveMode.HOLD,
)

data class AppSettings(
    val profile: RobotProfile = RobotProfile(),
    val preferences: RobotPreferences = RobotPreferences(),
)

data class DiscoveredRobot(
    val host: String,
    val port: Int,
    val robotName: String,
    val serverId: String,
    val fingerprint: String,
    val apiVersion: Int = 1,
) {
    val safetyCode: String get() = safetyCodeForFingerprint(fingerprint)
    val stableKey: String get() = "$serverId@$host:$port"
}

data class RobotCandidate(
    val host: String,
    val port: Int,
    val robotName: String,
    val serverId: String,
    val fingerprint: String,
) {
    val safetyCode: String get() = safetyCodeForFingerprint(fingerprint)
}

fun safetyCodeForFingerprint(fingerprint: String): String {
    val hex = fingerprint.trim().lowercase(Locale.US).take(16).uppercase(Locale.US)
    if (hex.length < 4) return hex
    return hex.chunked(4).joinToString("-")
}

/**
 * True when [discovered] is the exact same paired robot (matching pinned TLS fingerprint and
 * server ID) reachable at a different host or port (e.g. after switching to a phone hotspot).
 */
fun isRoamingMatchFor(profile: RobotProfile, discovered: DiscoveredRobot): Boolean {
    if (!profile.configured) return false
    val pinnedFp = CertificatePinning.normalizeFingerprint(profile.certificateFingerprint)
    val foundFp = CertificatePinning.normalizeFingerprint(discovered.fingerprint)
    if (pinnedFp.length != 64 || pinnedFp != foundFp) return false
    if (profile.serverId.isNotBlank() && discovered.serverId.isNotBlank() &&
        profile.serverId != discovered.serverId
    ) {
        return false
    }
    val sameEndpoint = discovered.host.trim().equals(profile.host.trim(), ignoreCase = true) &&
        discovered.port == profile.port
    return !sameEndpoint
}

@Serializable
data class ErrorResponse(
    val ok: Boolean = false,
    val error: String = "",
    val message: String = "",
)

@Serializable
data class HealthResponse(
    val status: String = "",
    val service: String = "",
    @SerialName("service_version") val serviceVersion: String = "",
    @SerialName("api_version") val apiVersion: Int = 0,
    val enabled: Boolean = true,
    val time: Double = 0.0,
)

@Serializable
data class RobotCapabilities(
    val pairing: Boolean = false,
    val power: Boolean = false,
    @SerialName("camera_stream") val cameraStream: Boolean = false,
    @SerialName("camera_stream_profiles") val cameraStreamProfiles: List<String> = emptyList(),
    @SerialName("sse_events") val sseEvents: Boolean = false,
    @SerialName("hold_drive") val holdDrive: Boolean = false,
    @SerialName("twist_drive") val twistDrive: Boolean = false,
    @SerialName("camera_hub") val cameraHub: Boolean = false,
)

@Serializable
data class RobotInfo(
    val service: String = "",
    @SerialName("service_version") val serviceVersion: String = "",
    @SerialName("api_version") val apiVersion: Int = 0,
    @SerialName("robot_name") val robotName: String = "Shatrox",
    @SerialName("server_id") val serverId: String = "",
    @SerialName("certificate_fingerprint") val certificateFingerprint: String = "",
    @SerialName("certificate_safety_code") val certificateSafetyCode: String = "",
    val backend: String = "",
    val model: String = "",
    @SerialName("wake_word_enabled") val wakeWordEnabled: Boolean = false,
    @SerialName("camera_enabled") val cameraEnabled: Boolean = false,
    @SerialName("camera_hub_enabled") val cameraHubEnabled: Boolean = false,
    val features: Map<String, Boolean> = emptyMap(),
    val capabilities: RobotCapabilities = RobotCapabilities(),
)

@Serializable
data class PairRequestBody(
    @SerialName("device_name") val deviceName: String? = null,
)

@Serializable
data class PairRequestResponse(
    val ok: Boolean = false,
    @SerialName("expires_in_seconds") val expiresInSeconds: Int = 120,
    @SerialName("robot_name") val robotName: String = "Shatrox",
    @SerialName("server_id") val serverId: String = "",
    @SerialName("safety_code") val safetyCode: String = "",
    val fingerprint: String = "",
)

@Serializable
data class PairCompleteRequest(
    val code: String,
    @SerialName("device_name") val deviceName: String,
    @SerialName("device_id") val deviceId: String,
)

@Serializable
data class PairCompleteResponse(
    val ok: Boolean = false,
    val token: String = "",
    @SerialName("server_id") val serverId: String = "",
    @SerialName("robot_name") val robotName: String = "Shatrox",
    @SerialName("api_version") val apiVersion: Int = 1,
    @SerialName("device_id") val deviceId: String = "",
)

@Serializable
data class PairSelfResponse(
    val ok: Boolean = false,
    val message: String = "",
)

@Serializable
data class PowerRequest(
    val action: String,
    val confirm: String,
)

@Serializable
data class DisplayState(
    val version: Int = 1,
    val state: String = "unknown",
    val text: String = "",
    val question: String = "",
    val answer: String = "",
    val event: String = "",
    @SerialName("event_ts") val eventTs: Double = 0.0,
    val owner: String = "",
    val ts: Double = 0.0,
)

@Serializable
data class MotionState(
    val version: Int = 1,
    val action: String = "stopped",
    val obstacle: String = "none",
    val ts: Double = 0.0,
)

@Serializable
data class MotorStatusData(
    val ok: Boolean? = null,
    val status: String = "",
    @SerialName("distance_cm") val distanceCm: Double? = null,
    @SerialName("distance_left_cm") val distanceLeftCm: Double? = null,
    @SerialName("distance_right_cm") val distanceRightCm: Double? = null,
    @SerialName("obstacle_detected") val obstacleDetected: Boolean = false,
    @SerialName("obstacle_left") val obstacleLeft: Boolean = false,
    @SerialName("obstacle_right") val obstacleRight: Boolean = false,
    @SerialName("obstacle_behavior") val obstacleBehavior: String = "",
    @SerialName("is_moving_forward") val isMovingForward: Boolean = false,
    @SerialName("avoidance_in_progress") val avoidanceInProgress: Boolean = false,
    @SerialName("explore_mode") val exploreMode: Boolean = false,
)

@Serializable
data class ChatbotStatusData(
    val state: String = "",
    @SerialName("conversation_length") val conversationLength: Int = 0,
    @SerialName("wake_word_enabled") val wakeWordEnabled: Boolean = false,
)

@Serializable
data class ServiceCall<T>(
    val ok: Boolean = false,
    val data: T? = null,
    val error: String? = null,
    val message: String? = null,
)

@Serializable
data class VolumeInfo(
    val percent: Int? = null,
)

@Serializable
data class CameraInfo(
    val available: Boolean = false,
    val mtime: Double? = null,
    val size: Long? = null,
)

@Serializable
data class LiveResponse(
    val time: Double = 0.0,
    val state: DisplayState = DisplayState(),
    val motion: MotionState = MotionState(),
    val motor: ServiceCall<MotorStatusData> = ServiceCall(),
    val chatbot: ServiceCall<ChatbotStatusData> = ServiceCall(),
    val volume: VolumeInfo = VolumeInfo(),
    val camera: CameraInfo = CameraInfo(),
    val warnings: List<String> = emptyList(),
)

@Serializable
data class ActionResponse(
    val ok: Boolean = false,
    val message: String = "",
    val result: JsonElement? = null,
    val error: String? = null,
)

@Serializable
data class MotionRequest(
    val action: String,
    val speed: Int? = null,
    val duration: Double? = null,
    val angle: Double? = null,
    val hold: Boolean? = null,
    val linear: Double? = null,
    val angular: Double? = null,
    val ttl: Double? = null,
)

@Serializable
data class ExploreRequest(val enabled: Boolean)

@Serializable
data class ObstacleBehaviorRequest(val behavior: String)

@Serializable
data class VolumeRequest(val percent: Int)

@Serializable
data class AssistantRequest(val text: String)

@Serializable
data class ListenRequest(val action: String)

@Serializable
data class DiagnosticsResponse(
    val ok: Boolean = false,
    val intents: List<String> = emptyList(),
    @SerialName("full_test") val fullTest: Boolean = false,
    val warnings: List<String> = emptyList(),
    @SerialName("warnings_count") val warningsCount: Int = 0,
    @SerialName("spoken_text") val spokenText: String = "",
    @SerialName("latency_ms") val latencyMs: Double = 0.0,
    @SerialName("collector_timings_ms") val collectorTimingsMs: Map<String, Double> = emptyMap(),
    val data: DiagnosticsData = DiagnosticsData(),
)

@Serializable
data class DiagnosticsData(
    val vitals: VitalsData? = null,
    val storage: StorageData? = null,
    val network: NetworkData? = null,
    val ip: IpData? = null,
    val devices: DevicesData? = null,
    @SerialName("system_info") val systemInfo: SystemInfoData? = null,
)

@Serializable
data class VitalsData(
    @SerialName("temp_c") val tempC: Double? = null,
    @SerialName("cpu_freq_mhz") val cpuFreqMhz: Double? = null,
    val loadavg: List<Double>? = null,
    @SerialName("mem_total_mb") val memTotalMb: Int? = null,
    @SerialName("mem_available_mb") val memAvailableMb: Int? = null,
    @SerialName("swap_total_mb") val swapTotalMb: Int? = null,
    @SerialName("swap_free_mb") val swapFreeMb: Int? = null,
    @SerialName("uptime_s") val uptimeS: Double? = null,
    @SerialName("throttle_mask") val throttleMask: String? = null,
    @SerialName("throttle_current") val throttleCurrent: List<String> = emptyList(),
    @SerialName("throttle_occurred") val throttleOccurred: List<String> = emptyList(),
    @SerialName("pmic_ext5v") val pmicExt5v: Double? = null,
    @SerialName("battery_supported") val batterySupported: Boolean = false,
    val warnings: List<String> = emptyList(),
)

@Serializable
data class StorageData(
    @SerialName("total_bytes") val totalBytes: Long? = null,
    @SerialName("used_bytes") val usedBytes: Long? = null,
    @SerialName("free_bytes") val freeBytes: Long? = null,
    @SerialName("used_percent") val usedPercent: Double? = null,
    val warnings: List<String> = emptyList(),
)

@Serializable
data class NetworkData(
    val online: Boolean = false,
    @SerialName("probe_latency_ms") val probeLatencyMs: Double? = null,
    @SerialName("probe_error") val probeError: String? = null,
    @SerialName("interface") val interfaceName: String? = null,
    @SerialName("interface_state") val interfaceState: String? = null,
    @SerialName("connection_type") val connectionType: String? = null,
    @SerialName("local_network_up") val localNetworkUp: Boolean = false,
    val warnings: List<String> = emptyList(),
)

@Serializable
data class IpData(
    val ipv4: String? = null,
    @SerialName("interface") val interfaceName: String? = null,
    val prefixlen: Int? = null,
    @SerialName("default_interface") val defaultInterface: String? = null,
    val warnings: List<String> = emptyList(),
)

@Serializable
data class AudioData(
    @SerialName("playback_ok") val playbackOk: Boolean = false,
    @SerialName("capture_ok") val captureOk: Boolean = false,
    @SerialName("capture_busy") val captureBusy: Boolean = false,
    @SerialName("playback_card") val playbackCard: Int? = null,
    @SerialName("capture_card") val captureCard: Int? = null,
    @SerialName("mixer_ok") val mixerOk: Boolean = false,
    @SerialName("speaker_on") val speakerOn: Boolean = false,
    @SerialName("speaker_muted") val speakerMuted: Boolean = false,
    @SerialName("speaker_percent") val speakerPercent: Int? = null,
    val warnings: List<String> = emptyList(),
)

@Serializable
data class CameraDeviceData(
    val ok: Boolean = false,
    val models: List<String> = emptyList(),
    val available: Boolean = false,
    val warning: String? = null,
)

@Serializable
data class IpcData(
    val ok: Boolean = false,
    val state: String? = null,
    val motion: String? = null,
)

@Serializable
data class CameraCaptureData(
    val ok: Boolean = false,
    val bytes: Int? = null,
    val error: String? = null,
    val skipped: Boolean? = null,
)

@Serializable
data class DeepData(
    @SerialName("camera_capture") val cameraCapture: CameraCaptureData? = null,
)

@Serializable
data class DevicesData(
    val services: Map<String, Boolean?> = emptyMap(),
    @SerialName("services_active") val servicesActive: Int = 0,
    @SerialName("services_total") val servicesTotal: Int = 0,
    @SerialName("failed_services") val failedServices: List<String> = emptyList(),
    @SerialName("unknown_services") val unknownServices: List<String> = emptyList(),
    @SerialName("llama_health") val llamaHealth: Boolean = false,
    val motor: MotorStatusData? = null,
    @SerialName("motor_ok") val motorOk: Boolean = false,
    @SerialName("ultrasonic_ok") val ultrasonicOk: Boolean = false,
    val audio: AudioData? = null,
    val camera: CameraDeviceData? = null,
    val ipc: IpcData? = null,
    @SerialName("usb_ok") val usbOk: Boolean = false,
    val usb: List<String> = emptyList(),
    @SerialName("full_test") val fullTest: Boolean = false,
    val deep: DeepData? = null,
    val warnings: List<String> = emptyList(),
)

@Serializable
data class SystemInfoData(
    val model: String? = null,
    val os: String? = null,
    val kernel: String? = null,
    val architecture: String? = null,
    val hostname: String? = null,
)

data class ConnectionTestResult(
    val ok: Boolean = false,
    val message: String = "",
    val authenticated: Boolean = false,
    val robotInfo: RobotInfo? = null,
)
