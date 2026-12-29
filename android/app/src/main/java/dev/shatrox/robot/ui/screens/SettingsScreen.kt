package dev.shatrox.robot.ui.screens

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import dev.shatrox.robot.BuildConfig
import dev.shatrox.robot.R
import dev.shatrox.robot.data.DriveMode
import dev.shatrox.robot.data.RobotPreferences
import dev.shatrox.robot.data.ThemeMode
import dev.shatrox.robot.data.safetyCodeForFingerprint
import dev.shatrox.robot.ui.RobotUiState
import dev.shatrox.robot.ui.components.HoldToConfirmButton
import dev.shatrox.robot.ui.components.InfoRow
import dev.shatrox.robot.ui.components.Pill
import dev.shatrox.robot.ui.components.SegmentedControl
import dev.shatrox.robot.ui.components.TactileCard
import dev.shatrox.robot.ui.theme.MonoFamily
import dev.shatrox.robot.ui.theme.ShatroxTheme

private enum class PendingPowerAction(
    val title: String,
    val description: String,
    val holdLabel: String,
) {
    SHUTDOWN(
        title = "Shut down robot?",
        description = "Shatrox will stop the motors, speak a 3 second warning, and power off the Raspberry Pi.",
        holdLabel = "Hold to shut down",
    ),
    REBOOT(
        title = "Reboot robot?",
        description = "Shatrox will stop the motors, speak a 3 second warning, and restart the Raspberry Pi.",
        holdLabel = "Hold to reboot",
    ),
}

@Composable
fun SettingsScreen(
    state: RobotUiState,
    onUpdatePreferences: (RobotPreferences) -> Unit,
    onTestConnection: () -> Unit,
    onFindOnNetwork: () -> Unit = {},
    onSwitchAddress: (host: String, port: String) -> Unit = { _, _ -> },
    onUnpair: () -> Unit,
    onForgetLocally: () -> Unit,
    onShutdown: () -> Unit,
    onReboot: () -> Unit,
) {
    val c = ShatroxTheme.colors
    val context = LocalContext.current
    val profile = state.profile
    val prefs = state.preferences
    val online = state.live != null && state.liveError == null
    val safetyCode = profile.certificateSafetyCode.ifBlank {
        safetyCodeForFingerprint(profile.certificateFingerprint)
    }

    var showProtocolDetails by rememberSaveable { mutableStateOf(false) }
    var copiedNotice by remember { mutableStateOf(false) }
    var showSwitchAddress by remember { mutableStateOf(false) }
    var showUnpairConfirm by remember { mutableStateOf(false) }
    var showForgetConfirm by remember { mutableStateOf(false) }
    var pendingPower by remember { mutableStateOf<PendingPowerAction?>(null) }

    LazyColumn(
        modifier = Modifier.fillMaxSize(),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        // 1. Robot Connection & 64-bit Safety Fingerprint Card
        item {
            TactileCard(radius = 18.dp, contentPadding = 16.dp) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Image(
                        painter = painterResource(R.drawable.shatrox_app_icon),
                        contentDescription = "Shatrox",
                        modifier = Modifier.size(44.dp).clip(RoundedCornerShape(10.dp)),
                    )
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = profile.robotName.ifBlank { "Shatrox" },
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Bold,
                            color = c.text,
                        )
                        Text(
                            text = "${profile.host}:${profile.port} · TLS Pinned",
                            style = MaterialTheme.typography.labelSmall,
                            color = c.textMuted,
                        )
                    }
                    Pill(
                        text = if (online) "ONLINE" else "OFFLINE",
                        color = if (online) c.green else c.orange,
                        background = if (online) c.greenDim else c.orangeDim,
                    )
                }

                Spacer(Modifier.height(14.dp))

                // Recessed 64-bit Safety Fingerprint box
                Surface(
                    shape = RoundedCornerShape(12.dp),
                    color = c.cardElevated,
                    border = BorderStroke(1.dp, c.hairline),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 10.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text("64-BIT SAFETY FINGERPRINT", style = MaterialTheme.typography.labelSmall, color = c.textMuted)
                            Spacer(Modifier.height(3.dp))
                            Text(
                                text = safetyCode.ifBlank { "Not pinned" },
                                style = MaterialTheme.typography.labelMedium,
                                fontFamily = MonoFamily,
                                color = c.primary,
                            )
                        }
                        Text(
                            text = if (copiedNotice) "Copied" else "Copy",
                            style = MaterialTheme.typography.labelLarge,
                            color = if (copiedNotice) c.green else c.textMuted,
                            modifier = Modifier
                                .clip(RoundedCornerShape(8.dp))
                                .clickable(enabled = safetyCode.isNotBlank()) {
                                    val cm = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
                                    cm?.setPrimaryClip(ClipData.newPlainText("Shatrox Fingerprint", safetyCode))
                                    copiedNotice = true
                                }
                                .padding(horizontal = 8.dp, vertical = 4.dp),
                        )
                    }
                }

                Spacer(Modifier.height(12.dp))

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Button(
                        onClick = onTestConnection,
                        enabled = !state.testingConnection,
                        shape = RoundedCornerShape(12.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary),
                        modifier = Modifier.weight(1f).height(42.dp).testTag("testConnectionButton"),
                    ) {
                        Text(
                            text = if (state.testingConnection) "Testing..." else "Test connection",
                            style = MaterialTheme.typography.labelLarge,
                            fontWeight = FontWeight.Bold,
                        )
                    }
                    OutlinedButton(
                        onClick = { showUnpairConfirm = true },
                        shape = RoundedCornerShape(12.dp),
                        border = BorderStroke(1.dp, c.hairline),
                        modifier = Modifier.weight(1f).height(42.dp).testTag("unpairButton"),
                    ) {
                        Text("Unpair phone", style = MaterialTheme.typography.labelLarge, color = c.text)
                    }
                }

                Spacer(Modifier.height(8.dp))

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    OutlinedButton(
                        onClick = onFindOnNetwork,
                        enabled = !state.roaming,
                        shape = RoundedCornerShape(12.dp),
                        border = BorderStroke(1.dp, c.hairline),
                        modifier = Modifier.weight(1f).height(40.dp).testTag("findOnNetworkButton"),
                    ) {
                        Text(
                            text = if (state.roaming) "Scanning..." else "Find on network",
                            style = MaterialTheme.typography.bodySmall,
                            fontWeight = FontWeight.SemiBold,
                            color = c.primary,
                        )
                    }
                    OutlinedButton(
                        onClick = { showSwitchAddress = true },
                        enabled = !state.testingConnection,
                        shape = RoundedCornerShape(12.dp),
                        border = BorderStroke(1.dp, c.hairline),
                        modifier = Modifier.weight(1f).height(40.dp).testTag("switchAddressButton"),
                    ) {
                        Text(
                            text = "Switch address",
                            style = MaterialTheme.typography.bodySmall,
                            fontWeight = FontWeight.SemiBold,
                            color = c.text,
                        )
                    }
                }

                state.connectionTest?.let { test ->
                    Spacer(Modifier.height(10.dp))
                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = if (test.ok) c.greenDim else c.orangeDim,
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(
                            text = test.message,
                            style = MaterialTheme.typography.bodySmall,
                            color = if (test.ok) c.green else c.orange,
                            modifier = Modifier.padding(10.dp),
                        )
                    }
                }

                Spacer(Modifier.height(12.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = if (showProtocolDetails) "Protocol & server details ▾" else "Protocol & server details ▸",
                        style = MaterialTheme.typography.bodySmall,
                        color = c.textMuted,
                        modifier = Modifier
                            .clip(RoundedCornerShape(6.dp))
                            .clickable { showProtocolDetails = !showProtocolDetails }
                            .padding(vertical = 4.dp),
                    )
                    Text(
                        text = "Forget locally",
                        style = MaterialTheme.typography.bodySmall,
                        fontWeight = FontWeight.SemiBold,
                        color = c.orange,
                        modifier = Modifier
                            .clip(RoundedCornerShape(6.dp))
                            .clickable { showForgetConfirm = true }
                            .padding(vertical = 4.dp)
                            .testTag("forgetLocallyButton"),
                    )
                }

                if (showProtocolDetails) {
                    Spacer(Modifier.height(8.dp))
                    Box(Modifier.fillMaxWidth().height(1.dp).background(c.hairline))
                    Spacer(Modifier.height(8.dp))
                    InfoRow("API version", "v${profile.apiVersion}", monospace = true)
                    InfoRow("Server ID", profile.serverId.ifBlank { "n/a" }, monospace = true)
                    InfoRow("Backend", state.info?.backend?.ifBlank { "n/a" } ?: "n/a", monospace = true)
                    InfoRow("Model", state.info?.model?.ifBlank { "n/a" } ?: "n/a")
                    InfoRow("Hold-to-drive API", if (state.info?.capabilities?.holdDrive == true) "Supported" else "Fallback")
                }
            }
        }

        // 2. Appearance & Controls Card
        item {
            TactileCard(radius = 18.dp, contentPadding = 16.dp) {
                Text("APPEARANCE & CONTROLS", style = MaterialTheme.typography.labelSmall, color = c.textMuted)
                Spacer(Modifier.height(12.dp))

                Text("Theme", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium, color = c.text)
                Spacer(Modifier.height(6.dp))
                SegmentedControl(
                    options = listOf(
                        ThemeMode.SYSTEM to "System",
                        ThemeMode.LIGHT to "Light",
                        ThemeMode.DARK to "Dark",
                    ),
                    selected = prefs.themeMode,
                    onSelect = { onUpdatePreferences(prefs.copy(themeMode = it)) },
                    tagPrefix = "theme",
                )

                Spacer(Modifier.height(14.dp))
                Text("Default live camera quality", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium, color = c.text)
                Spacer(Modifier.height(6.dp))
                SegmentedControl(
                    options = listOf("low" to "Low", "medium" to "Medium", "high" to "High"),
                    selected = prefs.streamProfile,
                    onSelect = { onUpdatePreferences(prefs.copy(streamProfile = it)) },
                    tagPrefix = "quality",
                )

                Spacer(Modifier.height(14.dp))
                Text("Default drive control", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium, color = c.text)
                Spacer(Modifier.height(6.dp))
                SegmentedControl(
                    options = listOf(DriveMode.HOLD to "Hold", DriveMode.STEP to "Step"),
                    selected = prefs.driveMode,
                    onSelect = { onUpdatePreferences(prefs.copy(driveMode = it)) },
                    tagPrefix = "pref_drive",
                )

                Spacer(Modifier.height(14.dp))
                Box(Modifier.fillMaxWidth().height(1.dp).background(c.hairline))
                Spacer(Modifier.height(10.dp))

                ToggleSettingRow(
                    title = "Start live view in Drive",
                    subtitle = "Auto-connect MJPEG stream when opening Drive",
                    checked = prefs.liveViewEnabled,
                    onCheckedChange = { onUpdatePreferences(prefs.copy(liveViewEnabled = it)) },
                )
                Spacer(Modifier.height(8.dp))
                ToggleSettingRow(
                    title = "Tactile haptic feedback",
                    subtitle = "Distinct pulses for drive controls and E-Stop",
                    checked = prefs.hapticsEnabled,
                    onCheckedChange = { onUpdatePreferences(prefs.copy(hapticsEnabled = it)) },
                )
            }
        }

        // 3. Robot Power Danger Zone Card
        item {
            TactileCard(
                radius = 18.dp,
                containerColor = c.orangeDim,
                borderColor = c.orange.copy(alpha = 0.65f),
                contentPadding = 16.dp,
            ) {
                Text("ROBOT POWER  ·  HOLD TO CONFIRM", style = MaterialTheme.typography.labelSmall, color = c.orange)
                Spacer(Modifier.height(6.dp))
                Text(
                    text = "Stops motors, cancels active work, and speaks a 3-second warning before powering off.",
                    style = MaterialTheme.typography.bodySmall,
                    color = c.textMuted,
                )
                Spacer(Modifier.height(14.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    OutlinedButton(
                        onClick = { pendingPower = PendingPowerAction.REBOOT },
                        enabled = !state.actionBusy,
                        shape = RoundedCornerShape(14.dp),
                        border = BorderStroke(1.2.dp, c.orange),
                        modifier = Modifier.weight(1f).height(44.dp).testTag("rebootRobotButton"),
                    ) {
                        Text("Reboot robot", style = MaterialTheme.typography.labelLarge, color = c.orange)
                    }
                    Button(
                        onClick = { pendingPower = PendingPowerAction.SHUTDOWN },
                        enabled = !state.actionBusy,
                        shape = RoundedCornerShape(14.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = c.orange, contentColor = c.onOrange),
                        modifier = Modifier.weight(1f).height(44.dp).testTag("shutdownRobotButton"),
                    ) {
                        Text("Shut down", style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.Bold)
                    }
                }
            }
        }

        // Footer version info
        item {
            Text(
                text = "Shatrox Companion v${BuildConfig.VERSION_NAME} · Local-first HTTPS + TLS Pinning",
                style = MaterialTheme.typography.labelSmall,
                color = c.textDim,
                textAlign = TextAlign.Center,
                modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp),
            )
        }
    }

    if (showSwitchAddress) {
        var nextHost by remember(profile.host) { mutableStateOf(profile.host) }
        var nextPort by remember(profile.port) { mutableStateOf(profile.port.toString()) }
        AlertDialog(
            onDismissRequest = { showSwitchAddress = false },
            containerColor = c.card,
            title = { Text("Switch robot address", color = c.text) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(
                        text = "Update the IP or hostname for this paired robot (e.g. when on a phone hotspot). Your pinned certificate and token stay intact.",
                        style = MaterialTheme.typography.bodySmall,
                        color = c.textMuted,
                    )
                    androidx.compose.material3.OutlinedTextField(
                        value = nextHost,
                        onValueChange = { nextHost = it },
                        label = { Text("Robot IP or hostname") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth().testTag("switchHostInput"),
                    )
                    androidx.compose.material3.OutlinedTextField(
                        value = nextPort,
                        onValueChange = { nextPort = it.filter { ch -> ch.isDigit() }.take(5) },
                        label = { Text("Port") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth().testTag("switchPortInput"),
                    )
                }
            },
            confirmButton = {
                Button(
                    onClick = {
                        showSwitchAddress = false
                        onSwitchAddress(nextHost, nextPort)
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary),
                    modifier = Modifier.testTag("confirmSwitchAddressButton"),
                ) {
                    Text("Verify & save")
                }
            },
            dismissButton = {
                TextButton(onClick = { showSwitchAddress = false }) { Text("Cancel") }
            },
        )
    }

    if (showUnpairConfirm) {
        AlertDialog(
            onDismissRequest = { showUnpairConfirm = false },
            containerColor = c.card,
            title = { Text("Unpair this phone?", color = c.text) },
            text = {
                Text(
                    "This revokes the phone's device token on Shatrox and clears the pinned certificate here.",
                    color = c.textMuted,
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        showUnpairConfirm = false
                        onUnpair()
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = c.orange, contentColor = c.onOrange),
                ) {
                    Text("Unpair")
                }
            },
            dismissButton = {
                TextButton(onClick = { showUnpairConfirm = false }) { Text("Cancel") }
            },
        )
    }

    if (showForgetConfirm) {
        AlertDialog(
            onDismissRequest = { showForgetConfirm = false },
            containerColor = c.card,
            title = { Text("Forget robot locally?", color = c.text) },
            text = {
                Text(
                    "Clears saved host, token, and certificate pin on this phone without contacting the robot.",
                    color = c.textMuted,
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        showForgetConfirm = false
                        onForgetLocally()
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = c.orange, contentColor = c.onOrange),
                ) {
                    Text("Forget")
                }
            },
            dismissButton = {
                TextButton(onClick = { showForgetConfirm = false }) { Text("Cancel") }
            },
        )
    }

    pendingPower?.let { action ->
        AlertDialog(
            onDismissRequest = { pendingPower = null },
            containerColor = c.card,
            title = { Text(action.title, color = c.text) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
                    Text(action.description, style = MaterialTheme.typography.bodyMedium, color = c.textMuted)
                    HoldToConfirmButton(
                        text = action.holdLabel,
                        enabled = !state.actionBusy,
                        onConfirmed = {
                            pendingPower = null
                            when (action) {
                                PendingPowerAction.SHUTDOWN -> onShutdown()
                                PendingPowerAction.REBOOT -> onReboot()
                            }
                        },
                    )
                }
            },
            confirmButton = {},
            dismissButton = {
                TextButton(onClick = { pendingPower = null }) { Text("Cancel") }
            },
        )
    }
}

@Composable
private fun ToggleSettingRow(
    title: String,
    subtitle: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit,
) {
    val c = ShatroxTheme.colors
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f).padding(end = 12.dp)) {
            Text(title, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium, color = c.text)
            Text(subtitle, style = MaterialTheme.typography.bodySmall, color = c.textMuted)
        }
        Switch(
            checked = checked,
            onCheckedChange = onCheckedChange,
            colors = SwitchDefaults.colors(
                checkedThumbColor = c.onPrimary,
                checkedTrackColor = c.primary,
                uncheckedThumbColor = c.textMuted,
                uncheckedTrackColor = c.cardElevated,
                uncheckedBorderColor = c.hairline,
            ),
        )
    }
}
