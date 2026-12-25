package dev.shatrox.robot.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import dev.shatrox.robot.BuildConfig
import dev.shatrox.robot.data.RobotPreferences
import dev.shatrox.robot.data.ThemeMode
import dev.shatrox.robot.ui.RobotUiState
import dev.shatrox.robot.ui.components.EmptyHint
import dev.shatrox.robot.ui.components.HoldToConfirmButton
import dev.shatrox.robot.ui.components.InfoRow
import dev.shatrox.robot.ui.components.SectionCard
import dev.shatrox.robot.ui.components.SelectionButton

@Composable
fun SettingsScreen(
    state: RobotUiState,
    onUpdatePreferences: (RobotPreferences) -> Unit,
    onTestConnection: () -> Unit,
    onUnpair: () -> Unit,
    onForgetLocally: () -> Unit,
    onShutdown: () -> Unit,
    onReboot: () -> Unit,
) {
    val profile = state.profile
    val preferences = state.preferences
    var showUnpairDialog by remember { mutableStateOf(false) }
    var showForgetDialog by remember { mutableStateOf(false) }
    var pendingPowerAction by remember { mutableStateOf<String?>(null) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp)
            .testTag("settingsScreen"),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        SectionCard(title = "Robot connection") {
            InfoRow("Robot", profile.robotName.ifBlank { "Shatrox" })
            InfoRow("Address", "${profile.host}:${profile.port}", monospace = true)
            InfoRow("Server ID", profile.serverId.ifBlank { "n/a" }, monospace = true)
            InfoRow(
                "Safety fingerprint",
                profile.certificateSafetyCode.ifBlank { "n/a" },
                monospace = true,
            )
            InfoRow("API version", profile.apiVersion.toString())
            Spacer(Modifier.height(8.dp))
            state.info?.let { info ->
                InfoRow("Backend", info.backend.ifBlank { "n/a" })
                if (info.model.isNotBlank()) {
                    InfoRow("Model", info.model)
                }
                if (info.capabilities.cameraStreamProfiles.isNotEmpty()) {
                    InfoRow(
                        "Stream profiles",
                        info.capabilities.cameraStreamProfiles.joinToString(", "),
                    )
                }
            }
            Spacer(Modifier.height(8.dp))
            Button(
                onClick = onTestConnection,
                enabled = !state.testingConnection,
                modifier = Modifier.fillMaxWidth().testTag("testConnectionButton"),
            ) {
                if (state.testingConnection) {
                    CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                } else {
                    Text("Test connection")
                }
            }
            Spacer(Modifier.height(8.dp))
            OutlinedButton(
                onClick = { showUnpairDialog = true },
                modifier = Modifier.fillMaxWidth().testTag("unpairButton"),
            ) {
                Text("Unpair this phone", maxLines = 1)
            }
            state.connectionTest?.let { test ->
                Spacer(Modifier.height(8.dp))
                Text(
                    text = test.message,
                    style = MaterialTheme.typography.bodySmall,
                    color = if (test.ok) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.error,
                    modifier = Modifier.testTag("connectionTestResult"),
                )
            }
            Spacer(Modifier.height(6.dp))
            TextButton(onClick = { showForgetDialog = true }) {
                Text("Forget robot locally")
            }
        }

        SectionCard(title = "Appearance") {
            Text(
                text = "Theme",
                style = MaterialTheme.typography.bodyMedium,
            )
            Spacer(Modifier.height(6.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                listOf(
                    ThemeMode.SYSTEM to "System",
                    ThemeMode.LIGHT to "Light",
                    ThemeMode.DARK to "Dark",
                ).forEach { (mode, label) ->
                    SelectionButton(
                        text = label,
                        selected = preferences.themeMode == mode,
                        onClick = { onUpdatePreferences(preferences.copy(themeMode = mode)) },
                        modifier = Modifier.weight(1f).testTag("theme_${mode.storageValue}"),
                    )
                }
            }
            EmptyHint("Both themes use the Shatrox Tactile Amber brand palette.")
        }

        SectionCard(title = "Live camera and feedback") {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("Live view on Control screen", style = MaterialTheme.typography.bodyMedium)
                    Text(
                        "Start MJPEG streaming when Control is open.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Switch(
                    checked = preferences.liveViewEnabled,
                    onCheckedChange = { onUpdatePreferences(preferences.copy(liveViewEnabled = it)) },
                    modifier = Modifier.semantics { contentDescription = "Live view on Control screen" },
                )
            }
            Spacer(Modifier.height(8.dp))
            Text("Default stream quality", style = MaterialTheme.typography.bodyMedium)
            Spacer(Modifier.height(6.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                listOf("low" to "Low", "medium" to "Medium", "high" to "High").forEach { (value, label) ->
                    SelectionButton(
                        text = label,
                        selected = preferences.streamProfile == value,
                        onClick = { onUpdatePreferences(preferences.copy(streamProfile = value)) },
                        modifier = Modifier.weight(1f),
                    )
                }
            }
            Spacer(Modifier.height(10.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("Haptic feedback", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.weight(1f))
                Switch(
                    checked = preferences.hapticsEnabled,
                    onCheckedChange = { onUpdatePreferences(preferences.copy(hapticsEnabled = it)) },
                    modifier = Modifier.semantics { contentDescription = "Haptic feedback" },
                )
            }
        }

        SectionCard(title = "Robot power") {
            Text(
                text = "Stops motors, cancels active work and asks the robot to speak a 3-second warning before powering off or rebooting.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(10.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                OutlinedButton(
                    onClick = { pendingPowerAction = "reboot" },
                    enabled = !state.actionBusy,
                    modifier = Modifier.weight(1f).testTag("rebootRobotButton"),
                ) {
                    Text("Reboot robot")
                }
                Button(
                    onClick = { pendingPowerAction = "shutdown" },
                    enabled = !state.actionBusy,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = MaterialTheme.colorScheme.error,
                        contentColor = MaterialTheme.colorScheme.onError,
                    ),
                    modifier = Modifier.weight(1f).testTag("shutdownRobotButton"),
                ) {
                    Text("Shut down robot")
                }
            }
        }

        SectionCard(title = "Help and about") {
            Text(
                text = "Pairing: open this app, choose the robot, then check the robot screen for the QR code and 6-digit code.",
                style = MaterialTheme.typography.bodySmall,
            )
            Spacer(Modifier.height(6.dp))
            Text(
                text = "Troubleshooting: keep the phone and robot on the same Wi-Fi network. If discovery is blocked, enter the robot address manually. If the certificate fingerprint no longer matches, unpair and pair again.",
                style = MaterialTheme.typography.bodySmall,
            )
            Spacer(Modifier.height(8.dp))
            InfoRow("App version", "${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})", monospace = true)
            InfoRow("Brand", "Shatrox - Rox the Rover Kid")
            InfoRow("Fonts", "Sora + IBM Plex Mono (OFL 1.1)")
            InfoRow("Transport", "HTTPS + certificate pinning")
        }
    }

    if (showUnpairDialog) {
        AlertDialog(
            onDismissRequest = { showUnpairDialog = false },
            title = { Text("Unpair this phone?") },
            text = {
                Text(
                    "This revokes this phone's token on the robot and removes the pairing from the app. You will need to pair again from the robot screen."
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        showUnpairDialog = false
                        onUnpair()
                    },
                    modifier = Modifier.testTag("confirmUnpairButton"),
                ) {
                    Text("Unpair", color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = {
                TextButton(onClick = { showUnpairDialog = false }) {
                    Text("Cancel")
                }
            },
        )
    }

    if (showForgetDialog) {
        AlertDialog(
            onDismissRequest = { showForgetDialog = false },
            title = { Text("Forget robot locally?") },
            text = {
                Text(
                    "This removes the robot pairing from this phone only. Use this if the robot is offline and you still want to clear local pairing data."
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        showForgetDialog = false
                        onForgetLocally()
                    },
                    modifier = Modifier.testTag("confirmForgetButton"),
                ) {
                    Text("Forget locally", color = MaterialTheme.colorScheme.error)
                }
            },
            dismissButton = {
                TextButton(onClick = { showForgetDialog = false }) {
                    Text("Cancel")
                }
            },
        )
    }

    pendingPowerAction?.let { action ->
        val isShutdown = action == "shutdown"
        val title = if (isShutdown) "Shut down robot?" else "Reboot robot?"
        val description = if (isShutdown) {
            "Shatrox will stop its motors, speak 'Shutting down in 3 seconds.' and power off. You will need to power it on again to reconnect."
        } else {
            "Shatrox will stop its motors, speak 'Rebooting in 3 seconds.' and restart. The app will reconnect when the robot is back."
        }
        AlertDialog(
            onDismissRequest = { pendingPowerAction = null },
            title = { Text(title) },
            text = {
                Column {
                    Text(description, style = MaterialTheme.typography.bodyMedium)
                    Spacer(Modifier.height(14.dp))
                    HoldToConfirmButton(
                        text = if (isShutdown) "Hold to shut down" else "Hold to reboot",
                        enabled = !state.actionBusy,
                        modifier = Modifier.testTag("confirmPowerButton"),
                        onConfirmed = {
                            pendingPowerAction = null
                            if (isShutdown) onShutdown() else onReboot()
                        },
                    )
                }
            },
            confirmButton = {
                TextButton(onClick = { pendingPowerAction = null }) {
                    Text("Cancel")
                }
            },
        )
    }
}
