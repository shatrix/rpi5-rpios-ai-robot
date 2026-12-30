package dev.shatrox.robot.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.shatrox.robot.ui.RobotUiState
import dev.shatrox.robot.ui.components.ConfigRequiredCard
import dev.shatrox.robot.ui.components.ErrorBanner
import dev.shatrox.robot.ui.components.InfoRow
import dev.shatrox.robot.ui.components.MetricTile
import dev.shatrox.robot.ui.components.StatusDot
import dev.shatrox.robot.ui.components.TactileCard
import dev.shatrox.robot.ui.components.WarningList
import dev.shatrox.robot.ui.formatBool
import dev.shatrox.robot.ui.formatBytes
import dev.shatrox.robot.ui.formatDistance
import dev.shatrox.robot.ui.formatMb
import dev.shatrox.robot.ui.formatNumber
import dev.shatrox.robot.ui.formatPercent
import dev.shatrox.robot.ui.formatTemp
import dev.shatrox.robot.ui.formatUptime
import dev.shatrox.robot.ui.theme.ShatroxTheme
import java.util.Locale

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HealthScreen(
    state: RobotUiState,
    onRefresh: () -> Unit,
    onFullDiagnostic: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    val c = ShatroxTheme.colors
    if (!state.profile.configured) {
        Box(modifier = Modifier.fillMaxSize().padding(16.dp)) {
            ConfigRequiredCard(
                message = "Pair a robot to inspect Pulse hardware diagnostics and services.",
                onOpenSettings = onOpenSettings,
            )
        }
        return
    }

    val report = state.diagnostics
    val vitals = report?.data?.vitals
    val storage = report?.data?.storage
    val network = report?.data?.network
    val ip = report?.data?.ip
    val devices = report?.data?.devices
    val sysInfo = report?.data?.systemInfo

    var networkOpen by rememberSaveable { mutableStateOf(false) }
    var hardwareOpen by rememberSaveable { mutableStateOf(false) }
    var systemOpen by rememberSaveable { mutableStateOf(false) }

    PullToRefreshBox(
        isRefreshing = state.diagnosticsLoading,
        onRefresh = onRefresh,
        modifier = Modifier.fillMaxSize(),
    ) {
        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (state.diagnosticsError != null) {
                item { ErrorBanner(state.diagnosticsError) }
            }

            // 1. Overall Health Status Banner
            item {
                val warnings = report?.warningsCount ?: 0
                val healthy = report != null && warnings == 0
                TactileCard(radius = 18.dp, contentPadding = 14.dp) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(10.dp),
                            modifier = Modifier.weight(1f),
                        ) {
                            Box(
                                modifier = Modifier
                                    .size(11.dp)
                                    .clip(CircleShape)
                                    .background(if (report == null) c.textDim else if (healthy) c.green else c.orange)
                            )
                            Column {
                                Text(
                                    text = when {
                                        report == null -> "Loading Pulse..."
                                        healthy -> "All Systems Nominal"
                                        else -> "$warnings Warning(s) Detected"
                                    },
                                    style = MaterialTheme.typography.titleMedium,
                                    fontWeight = FontWeight.Bold,
                                    color = c.text,
                                )
                                Text(
                                    text = if (report == null) {
                                        "Pull down to fetch telemetry"
                                    } else {
                                        "$warnings warnings · ${report.collectorTimingsMs.size} checks collected"
                                    },
                                    style = MaterialTheme.typography.bodySmall,
                                    color = c.textMuted,
                                )
                            }
                        }
                        Surface(
                            shape = RoundedCornerShape(18.dp),
                            color = c.primary,
                            modifier = Modifier
                                .heightIn(min = 48.dp)
                                .clip(RoundedCornerShape(18.dp))
                                .clickable(enabled = !state.diagnosticsLoading, role = Role.Button) { onFullDiagnostic() }
                                .testTag("fullDiagnosticButton"),
                        ) {
                            Box(contentAlignment = Alignment.Center) {
                                Text(
                                    text = if (state.diagnosticsLoading) "Running..." else "Full Check",
                                    style = MaterialTheme.typography.bodySmall,
                                    fontWeight = FontWeight.Bold,
                                    color = c.onPrimary,
                                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
                                )
                            }
                        }
                    }
                }
            }

            if (!report?.warnings.isNullOrEmpty()) {
                item { WarningList(report!!.warnings) }
            }

            // 2. 2x2 Visual Telemetry Metric Tiles
            item {
                val temp = vitals?.tempC
                val tempProgress = temp?.let { (it / 85.0).toFloat() }
                val tempAccent = when {
                    temp == null -> c.textDim
                    temp >= 75.0 -> c.orange
                    temp >= 65.0 -> c.primary
                    else -> c.green
                }

                val memTotal = vitals?.memTotalMb
                val memAvail = vitals?.memAvailableMb
                val memUsedFrac = if (memTotal != null && memTotal > 0 && memAvail != null) {
                    1f - (memAvail.toFloat() / memTotal.toFloat())
                } else {
                    null
                }
                val memAvailGb = memAvail?.let { String.format(Locale.US, "%.1f GB", it / 1024.0) } ?: "n/a"
                val memTotalGb = memTotal?.let { String.format(Locale.US, "%.1f GB", it / 1024.0) } ?: "n/a"
                val swapUsed = if (vitals?.swapTotalMb != null && vitals.swapFreeMb != null) {
                    (vitals.swapTotalMb - vitals.swapFreeMb).coerceAtLeast(0)
                } else {
                    0
                }

                val usedPct = storage?.usedPercent
                val storageProgress = usedPct?.let { (it / 100.0).toFloat() }
                val storageAccent = when {
                    usedPct == null -> c.textDim
                    usedPct >= 88.0 -> c.orange
                    usedPct >= 75.0 -> c.primary
                    else -> c.green
                }

                val pmicV = vitals?.pmicExt5v
                val powerProgress = pmicV?.let { ((it - 4.4) / 0.8).toFloat() }
                val powerAccent = if (pmicV != null && pmicV < 4.75) c.orange else c.green

                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        MetricTile(
                            label = "CPU Thermal",
                            value = formatTemp(temp),
                            subtitle = "${vitals?.cpuFreqMhz?.let { "${it.toInt()} MHz" } ?: "n/a"} · ${vitals?.throttleMask ?: "0x0"}",
                            progress = tempProgress,
                            accentColor = tempAccent,
                            modifier = Modifier.weight(1f),
                        )
                        MetricTile(
                            label = "Memory",
                            value = memAvailGb,
                            subtitle = "free of $memTotalGb · ${swapUsed}M swap",
                            progress = memUsedFrac,
                            accentColor = if ((memUsedFrac ?: 0f) > 0.82f) c.orange else c.primary,
                            modifier = Modifier.weight(1f),
                        )
                    }
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        MetricTile(
                            label = "Storage",
                            value = formatBytes(storage?.freeBytes),
                            subtitle = "free · ${formatPercent(usedPct)} used",
                            progress = storageProgress,
                            accentColor = storageAccent,
                            modifier = Modifier.weight(1f),
                        )
                        MetricTile(
                            label = "Power & Up",
                            value = pmicV?.let { formatNumber(it, 2, " V") } ?: "n/a",
                            subtitle = "Pi 5V · Up ${formatUptime(vitals?.uptimeS)}",
                            progress = powerProgress,
                            accentColor = powerAccent,
                            modifier = Modifier.weight(1f),
                        )
                    }
                }
            }

            // 3. 8-Service 2-Column Matrix Card
            if (devices != null && devices.services.isNotEmpty()) {
                item {
                    val entries = devices.services.entries.toList()
                    val allActive = devices.servicesActive >= devices.servicesTotal && devices.servicesTotal > 0
                    TactileCard(radius = 18.dp, contentPadding = 14.dp) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text("ROBOT SERVICES", style = MaterialTheme.typography.labelSmall, color = c.textMuted)
                            Text(
                                text = "${devices.servicesActive} / ${devices.servicesTotal} ACTIVE",
                                style = MaterialTheme.typography.labelSmall,
                                color = if (allActive) c.green else c.orange,
                            )
                        }
                        Spacer(Modifier.height(10.dp))
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            entries.chunked(2).forEach { pair ->
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                                ) {
                                    pair.forEach { (svcName, active) ->
                                        val shortName = svcName
                                            .removePrefix("shatrox-")
                                            .replace("monitor", "mon")
                                        Surface(
                                            shape = RoundedCornerShape(10.dp),
                                            color = c.cardElevated,
                                            border = BorderStroke(
                                                1.dp,
                                                if (active == false) c.orange.copy(alpha = 0.6f) else c.hairline,
                                            ),
                                            modifier = Modifier.weight(1f),
                                        ) {
                                            Row(
                                                modifier = Modifier.padding(horizontal = 10.dp, vertical = 8.dp),
                                                verticalAlignment = Alignment.CenterVertically,
                                                horizontalArrangement = Arrangement.spacedBy(7.dp),
                                            ) {
                                                StatusDot(state = active, size = 7.dp)
                                                Text(
                                                    text = shortName,
                                                    style = MaterialTheme.typography.labelMedium,
                                                    color = c.text,
                                                    maxLines = 1,
                                                    overflow = TextOverflow.Ellipsis,
                                                )
                                            }
                                        }
                                    }
                                    if (pair.size == 1) {
                                        Spacer(Modifier.weight(1f))
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // 4. Collapsible Accordions: Network & IP, Hardware & Sensors, System Info
            item {
                val iface = ip?.interfaceName?.takeIf { it.isNotBlank() }
                    ?: network?.interfaceName?.takeIf { it.isNotBlank() }
                    ?: "n/a"
                val onlineLbl = when (network?.online) {
                    true -> "Online ${formatNumber(network.probeLatencyMs, 0, " ms")}"
                    false -> "Offline"
                    null -> "Unknown"
                }
                val ipAddr = ip?.ipv4?.let { addr -> ip.prefixlen?.let { "$addr/$it" } ?: addr } ?: "n/a"
                AccordionCard(
                    title = "Network & IP",
                    summary = "$iface · $onlineLbl · $ipAddr",
                    expanded = networkOpen,
                    onToggle = { networkOpen = !networkOpen },
                ) {
                    InfoRow("Interface", iface, monospace = true)
                    InfoRow("Link state", network?.interfaceState ?: "n/a")
                    InfoRow("Internet", if (network?.online == true) "Online" else "Offline")
                    InfoRow("Probe latency", formatNumber(network?.probeLatencyMs, 1, " ms"), monospace = true)
                    InfoRow("Local IP", ipAddr, monospace = true)
                }
            }

            item {
                val camModel = devices?.camera?.models?.firstOrNull() ?: if (devices?.camera?.ok == true) "Camera OK" else "Camera n/a"
                val audioSum = if (devices?.audio?.playbackOk == true && devices.audio.captureOk) "Audio OK" else "Audio check"
                val sonarSum = if (devices?.ultrasonicOk == true) "2x Sonar OK" else "Sonar check"
                AccordionCard(
                    title = "Hardware & Sensors",
                    summary = "$camModel · $audioSum · $sonarSum",
                    expanded = hardwareOpen,
                    onToggle = { hardwareOpen = !hardwareOpen },
                ) {
                    InfoRow("LLM server health", formatBool(devices?.llamaHealth))
                    InfoRow("Motor controller", formatBool(devices?.motorOk))
                    InfoRow("Left sonar", formatDistance(devices?.motor?.distanceLeftCm), monospace = true)
                    InfoRow("Right sonar", formatDistance(devices?.motor?.distanceRightCm), monospace = true)
                    InfoRow("Speaker / Mic", "${formatBool(devices?.audio?.playbackOk)} / ${formatBool(devices?.audio?.captureOk)}")
                    InfoRow("Camera", camModel)
                    devices?.deep?.cameraCapture?.let { deepCam ->
                        InfoRow(
                            "Full-check capture",
                            if (deepCam.ok) "${deepCam.bytes ?: 0} bytes" else (deepCam.error ?: "failed"),
                            monospace = true,
                        )
                    }
                }
            }

            item {
                val model = sysInfo?.model?.takeIf { it.isNotBlank() } ?: "n/a"
                val os = sysInfo?.os?.takeIf { it.isNotBlank() } ?: "n/a"
                val arch = sysInfo?.architecture?.takeIf { it.isNotBlank() } ?: "n/a"
                AccordionCard(
                    title = "System Info",
                    summary = "$model · $os · $arch",
                    expanded = systemOpen,
                    onToggle = { systemOpen = !systemOpen },
                ) {
                    InfoRow("Board", model)
                    InfoRow("OS", os)
                    InfoRow("Kernel", sysInfo?.kernel ?: "n/a", monospace = true)
                    InfoRow("Architecture", arch, monospace = true)
                    InfoRow("Memory total", formatMb(vitals?.memTotalMb), monospace = true)
                    InfoRow("Storage total", formatBytes(storage?.totalBytes), monospace = true)
                    InfoRow("Pulse latency", formatNumber(report?.latencyMs, 1, " ms"), monospace = true)
                }
            }
        }
    }
}

@Composable
private fun AccordionCard(
    title: String,
    summary: String,
    expanded: Boolean,
    onToggle: () -> Unit,
    content: @Composable () -> Unit,
) {
    val c = ShatroxTheme.colors
    TactileCard(
        radius = 14.dp,
        contentPadding = 13.dp,
        modifier = Modifier
            .heightIn(min = 56.dp)
            .clip(RoundedCornerShape(14.dp))
            .clickable(role = Role.Button) { onToggle() }
            .semantics {
                role = Role.Button
                stateDescription = if (expanded) "Expanded" else "Collapsed"
            },
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.titleSmall, color = c.text)
                Text(
                    text = summary,
                    style = MaterialTheme.typography.bodySmall,
                    color = c.textMuted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Text(
                text = if (expanded) "▴" else "▾",
                style = MaterialTheme.typography.titleMedium,
                color = c.textMuted,
                modifier = Modifier.padding(start = 8.dp),
            )
        }
        if (expanded) {
            Spacer(Modifier.height(10.dp))
            Box(Modifier.fillMaxWidth().height(1.dp).background(c.hairline))
            Spacer(Modifier.height(8.dp))
            content()
        }
    }
}
