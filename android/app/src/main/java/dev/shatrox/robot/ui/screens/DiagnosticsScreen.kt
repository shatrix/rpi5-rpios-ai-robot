package dev.shatrox.robot.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import dev.shatrox.robot.data.DevicesData
import dev.shatrox.robot.data.DiagnosticsResponse
import dev.shatrox.robot.ui.RobotUiState
import dev.shatrox.robot.ui.components.ConfigRequiredCard
import dev.shatrox.robot.ui.components.EmptyHint
import dev.shatrox.robot.ui.components.ErrorBanner
import dev.shatrox.robot.ui.components.InfoRow
import dev.shatrox.robot.ui.components.SectionCard
import dev.shatrox.robot.ui.components.StatusDot
import dev.shatrox.robot.ui.components.WarningList
import dev.shatrox.robot.ui.formatBool
import dev.shatrox.robot.ui.formatBytes
import dev.shatrox.robot.ui.formatDistance
import dev.shatrox.robot.ui.formatMb
import dev.shatrox.robot.ui.formatNumber
import dev.shatrox.robot.ui.formatPercent
import dev.shatrox.robot.ui.formatTemp
import dev.shatrox.robot.ui.formatUptime
import dev.shatrox.robot.ui.prettyBehavior
import dev.shatrox.robot.ui.prettyService
import dev.shatrox.robot.ui.prettyState
import java.util.Locale

@Composable
fun DiagnosticsScreen(
    state: RobotUiState,
    onRefresh: () -> Unit,
    onFullDiagnostic: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    val configured = state.profile.configured
    val scrollState = rememberScrollState()
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(scrollState)
            .padding(16.dp)
            .testTag("diagnosticsScreen"),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (!configured) {
            ConfigRequiredCard(
                message = "Connect to your robot in Settings to run read-only diagnostics.",
                onOpenSettings = onOpenSettings,
            )
            return@Column
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = "Diagnostics",
                style = MaterialTheme.typography.headlineSmall,
                fontWeight = FontWeight.Bold,
                modifier = Modifier.weight(1f),
            )
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
            OutlinedButton(
                onClick = onRefresh,
                enabled = !state.diagnosticsLoading,
                modifier = Modifier.weight(1f).testTag("refreshDiagnosticsButton"),
            ) {
                Text("Refresh")
            }
            Button(
                onClick = onFullDiagnostic,
                enabled = !state.diagnosticsLoading,
                modifier = Modifier.weight(1f).testTag("fullDiagnosticsButton"),
            ) {
                Text("Full diagnostic")
            }
        }
        if (state.diagnosticsLoading) {
            LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
        }
        state.diagnosticsError?.let { ErrorBanner(it) }

        val report = state.diagnostics
        if (report == null) {
            SectionCard(title = "System checks") {
                EmptyHint("No diagnostics loaded yet. Tap Refresh to collect vitals, storage, network, services and device status from the robot.")
            }
        } else {
            DiagnosticsContent(report)
        }
    }
}

@Composable
private fun DiagnosticsContent(report: DiagnosticsResponse) {
    WarningList(report.warnings)

    SectionCard(
        title = if (report.fullTest) "Full diagnostic summary" else "Summary",
        trailing = {
            EmptyHint(if (report.warningsCount == 0) "All OK" else "${report.warningsCount} warning(s)")
        },
    ) {
        Text(
            text = report.spokenText.ifBlank { "No summary text returned." },
            style = MaterialTheme.typography.bodyMedium,
        )
        Spacer(Modifier.height(6.dp))
        EmptyHint(
            String.format(
                Locale.US,
                "Collected in %.0f ms (%d checks)",
                report.latencyMs,
                report.intents.size,
            )
        )
    }

    val data = report.data
    data.vitals?.let { vitals ->
        SectionCard(title = "Vitals") {
            InfoRow(
                "CPU temperature",
                formatTemp(vitals.tempC),
                valueColor = when {
                    vitals.tempC != null && vitals.tempC >= 80.0 -> MaterialTheme.colorScheme.error
                    vitals.tempC != null && vitals.tempC >= 70.0 -> MaterialTheme.colorScheme.primary
                    else -> Color.Unspecified
                },
            )
            InfoRow("CPU frequency", formatNumber(vitals.cpuFreqMhz, 0, " MHz"))
            InfoRow(
                "Load average",
                vitals.loadavg?.joinToString(" / ") { String.format(Locale.US, "%.2f", it) } ?: "n/a",
            )
            InfoRow(
                "Available memory",
                vitals.memAvailableMb?.let { mb ->
                    if (vitals.memTotalMb != null) "$mb / ${vitals.memTotalMb} MB" else "$mb MB"
                } ?: "n/a",
            )
            val swapUsed = if (vitals.swapTotalMb != null && vitals.swapFreeMb != null) {
                vitals.swapTotalMb - vitals.swapFreeMb
            } else {
                null
            }
            InfoRow("Swap used", swapUsed?.let { formatMb(it) } ?: "n/a")
            InfoRow("Uptime", formatUptime(vitals.uptimeS))
            InfoRow("Throttle mask", vitals.throttleMask ?: "n/a")
            InfoRow(
                "Throttle now",
                vitals.throttleCurrent.joinToString(", ").ifBlank { "None" },
                valueColor = if (vitals.throttleCurrent.isNotEmpty()) MaterialTheme.colorScheme.error else Color.Unspecified,
            )
            InfoRow(
                "Throttled since boot",
                vitals.throttleOccurred.joinToString(", ").ifBlank { "None" },
                valueColor = if (vitals.throttleOccurred.isNotEmpty()) MaterialTheme.colorScheme.error else Color.Unspecified,
            )
            InfoRow("Pi 5V input", vitals.pmicExt5v?.let { String.format(Locale.US, "%.2f V", it) } ?: "n/a")
            InfoRow(
                "Motor battery",
                if (vitals.batterySupported) "Reported" else "Not sensed",
            )
        }
    }

    data.storage?.let { storage ->
        SectionCard(title = "Storage") {
            val pct = storage.usedPercent
            if (pct != null) {
                InfoRow(
                    "Used",
                    formatPercent(pct),
                    valueColor = if (pct >= 85.0) MaterialTheme.colorScheme.error else Color.Unspecified,
                )
                Spacer(Modifier.height(6.dp))
                LinearProgressIndicator(
                    progress = { (pct / 100.0).toFloat().coerceIn(0f, 1f) },
                    modifier = Modifier.fillMaxWidth(),
                )
                Spacer(Modifier.height(8.dp))
            }
            InfoRow("Used space", formatBytes(storage.usedBytes))
            InfoRow("Free space", formatBytes(storage.freeBytes))
            InfoRow("Total space", formatBytes(storage.totalBytes))
        }
    }

    data.network?.let { network ->
        val ip = data.ip
        SectionCard(title = "Network") {
            InfoRow(
                "Internet reachable",
                formatBool(network.online),
                valueColor = if (network.online) Color.Unspecified else MaterialTheme.colorScheme.error,
            )
            InfoRow("Connection type", network.connectionType ?: "n/a")
            InfoRow("Interface", network.interfaceName ?: "n/a")
            InfoRow("Interface state", network.interfaceState ?: "n/a")
            InfoRow("Probe latency", formatNumber(network.probeLatencyMs, 1, " ms"))
            InfoRow("Local IPv4", ip?.ipv4?.let { "$it/${ip.prefixlen ?: "?"}" } ?: "n/a")
            InfoRow("Default interface", ip?.defaultInterface ?: "n/a")
        }
    }

    data.devices?.let { devices ->
        SectionCard(
            title = "Services",
            trailing = {
                EmptyHint("${devices.servicesActive}/${devices.servicesTotal} active")
            },
        ) {
            if (devices.services.isEmpty()) {
                EmptyHint("Service status unavailable.")
            } else {
                devices.services.forEach { (name, active) ->
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        StatusDot(active)
                        Spacer(Modifier.width(10.dp))
                        Text(
                            text = prettyService(name),
                            style = MaterialTheme.typography.bodyMedium,
                            modifier = Modifier.weight(1f),
                        )
                        Text(
                            text = when (active) {
                                true -> "Active"
                                false -> "Inactive"
                                null -> "Unknown"
                            },
                            style = MaterialTheme.typography.bodySmall,
                            color = when (active) {
                                true -> MaterialTheme.colorScheme.primary
                                false -> MaterialTheme.colorScheme.error
                                null -> MaterialTheme.colorScheme.onSurfaceVariant
                            },
                        )
                    }
                }
            }
        }

        SectionCard(title = "Devices") {
            InfoRow("Language model", if (devices.llamaHealth) "Healthy" else "Unhealthy")
            InfoRow(
                "Motor controller",
                if (devices.motorOk) "Responding" else "Unavailable",
                valueColor = if (devices.motorOk) Color.Unspecified else MaterialTheme.colorScheme.error,
            )
            InfoRow("Ultrasonic sensors", if (devices.ultrasonicOk) "OK" else "Unavailable")
            if (devices.motorOk && devices.motor != null) {
                InfoRow("Left / right distance", "${formatDistance(devices.motor.distanceLeftCm)} / ${formatDistance(devices.motor.distanceRightCm)}")
                InfoRow("Obstacle behavior", prettyBehavior(devices.motor.obstacleBehavior))
            }
            devices.audio?.let { audio ->
                InfoRow("Speaker output", if (audio.playbackOk) "OK" else "Missing")
                InfoRow("Microphone input", if (audio.captureOk) (if (audio.captureBusy) "OK (in use)" else "OK") else "Missing")
                InfoRow("Speaker volume", audio.speakerPercent?.let { "$it%" } ?: "n/a")
                InfoRow("Speaker muted", if (audio.speakerMuted) "Yes" else "No")
            }
            devices.camera?.let { camera ->
                InfoRow(
                    "Camera",
                    if (camera.ok) camera.models.joinToString(", ").ifBlank { "Available" } else "Not detected",
                )
            }
            devices.ipc?.let { ipc ->
                InfoRow("Runtime IPC", if (ipc.ok) "Valid" else "Invalid")
                InfoRow("IPC state", ipc.state?.let { prettyState(it) } ?: "n/a")
                InfoRow("IPC motion", ipc.motion?.let { it.replace('_', ' ') } ?: "n/a")
            }
            InfoRow("USB devices", if (devices.usbOk) devices.usb.size.toString() else "unavailable")
            devices.deep?.cameraCapture?.let { capture ->
                val result = when {
                    capture.skipped == true -> "Skipped"
                    capture.ok -> "Passed (${capture.bytes ?: 0} bytes)"
                    else -> "Failed (${capture.error ?: "unknown"})"
                }
                InfoRow("Camera capture test", result)
            }
        }
    }

    data.systemInfo?.let { info ->
        SectionCard(title = "System") {
            InfoRow("Model", info.model ?: "n/a")
            InfoRow("OS", info.os ?: "n/a")
            InfoRow("Kernel", info.kernel ?: "n/a")
            InfoRow("Architecture", info.architecture ?: "n/a")
            InfoRow("Hostname", info.hostname ?: "n/a")
        }
    }
}
