package dev.shatrox.robot.ui

import java.util.Locale
import kotlin.math.roundToInt

fun prettyState(raw: String): String = when (raw.lowercase(Locale.US)) {
    "wake_listening" -> "Wake listening"
    "wake_detected" -> "Wake detected"
    "idle" -> "Idle"
    "listening" -> "Listening"
    "follow_up" -> "Follow-up"
    "transcribing" -> "Transcribing"
    "answering" -> "Thinking"
    "speaking" -> "Speaking"
    "camera" -> "Camera"
    "happy_speaking" -> "Happy speaking"
    "shutdown" -> "Shutting down"
    "searching" -> "Searching"
    "approaching" -> "Approaching"
    "thinking_filler" -> "Thinking"
    else -> raw.replace('_', ' ').replaceFirstChar { it.uppercase(Locale.US) }
}

fun prettyMotion(raw: String): String = when (raw.lowercase(Locale.US)) {
    "stopped" -> "Stopped"
    "moving_forward" -> "Moving forward"
    "moving_backward" -> "Moving backward"
    "turning_left" -> "Turning left"
    "turning_right" -> "Turning right"
    "exploring" -> "Exploring"
    else -> raw.replace('_', ' ').replaceFirstChar { it.uppercase(Locale.US) }
}

fun prettyObstacle(raw: String): String = when (raw.lowercase(Locale.US)) {
    "none" -> "Clear"
    "left" -> "Left"
    "right" -> "Right"
    "both" -> "Both sides"
    else -> raw.replace('_', ' ').replaceFirstChar { it.uppercase(Locale.US) }
}

fun prettyBehavior(raw: String): String = when (raw.lowercase(Locale.US)) {
    "stop_only" -> "Stop only"
    "backup" -> "Back up"
    "backup_and_turn" -> "Back up and turn"
    else -> raw.replace('_', ' ').replaceFirstChar { it.uppercase(Locale.US) }
}

fun prettyService(name: String): String = when (name) {
    "llama-server" -> "Language model"
    "ai-chatbot" -> "Voice assistant"
    "shatrox-buttons" -> "Buttons"
    "shatrox-display" -> "Display"
    "shatrox-touch-monitor" -> "Touch monitor"
    "shatrox-volume-monitor" -> "Volume monitor"
    "shatrox-motor-control" -> "Motor controller"
    "startup-sound" -> "Startup sound"
    else -> name.replace('-', ' ').replace('_', ' ')
}

fun formatUptime(seconds: Double?): String {
    if (seconds == null) return "n/a"
    val total = seconds.toLong().coerceAtLeast(0)
    val days = total / 86400
    val hours = (total % 86400) / 3600
    val minutes = (total % 3600) / 60
    val secs = total % 60
    return when {
        days > 0 -> "${days}d ${hours}h ${minutes}m"
        hours > 0 -> "${hours}h ${minutes}m"
        minutes > 0 -> "${minutes}m ${secs}s"
        else -> "${secs}s"
    }
}

fun formatBytes(bytes: Long?): String {
    if (bytes == null) return "n/a"
    val gb = bytes / (1024.0 * 1024.0 * 1024.0)
    return if (gb >= 1.0) {
        String.format(Locale.US, "%.1f GB", gb)
    } else {
        String.format(Locale.US, "%.0f MB", bytes / (1024.0 * 1024.0))
    }
}

fun formatMb(mb: Int?): String = if (mb == null) "n/a" else "$mb MB"

fun formatTemp(temp: Double?): String =
    if (temp == null) "n/a" else String.format(Locale.US, "%.1f C", temp)

fun formatNumber(value: Double?, decimals: Int = 1, suffix: String = ""): String {
    if (value == null) return "n/a"
    val format = "%." + decimals + "f" + suffix
    return String.format(Locale.US, format, value)
}

fun formatDistance(cm: Double?): String =
    if (cm == null) "n/a" else String.format(Locale.US, "%.1f cm", cm)

fun formatAgeSeconds(ts: Double?, nowEpochSeconds: Double = System.currentTimeMillis() / 1000.0): String {
    if (ts == null || ts <= 0.0) return "never"
    val age = (nowEpochSeconds - ts).coerceAtLeast(0.0)
    return when {
        age < 60 -> "${age.roundToInt()} s ago"
        age < 3600 -> "${(age / 60).roundToInt()} min ago"
        else -> "${(age / 3600).roundToInt()} h ago"
    }
}

fun formatPercent(value: Double?): String =
    if (value == null) "n/a" else String.format(Locale.US, "%.1f%%", value)

fun formatBool(value: Boolean?): String = when (value) {
    true -> "Yes"
    false -> "No"
    null -> "Unknown"
}
