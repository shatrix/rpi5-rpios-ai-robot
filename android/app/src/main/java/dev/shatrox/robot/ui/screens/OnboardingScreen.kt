package dev.shatrox.robot.ui.screens

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import dev.shatrox.robot.R
import dev.shatrox.robot.data.DiscoveredRobot
import dev.shatrox.robot.ui.PairingPhase
import dev.shatrox.robot.ui.RobotUiState
import dev.shatrox.robot.ui.components.ErrorBanner
import dev.shatrox.robot.ui.components.QrScannerDialog
import dev.shatrox.robot.ui.components.SectionCard
import dev.shatrox.robot.ui.theme.MonoFamily

@Composable
fun OnboardingScreen(
    state: RobotUiState,
    onStartDiscovery: () -> Unit,
    onStopDiscovery: () -> Unit,
    onRefreshDiscovery: () -> Unit,
    onPairRobot: (DiscoveredRobot) -> Unit,
    onManualStart: (String, String) -> Unit,
    onPairingCodeChange: (String) -> Unit,
    onFingerprintConfirmed: (Boolean) -> Unit,
    onSubmitManualPairing: () -> Unit,
    onQrScanned: (String) -> Unit,
    onCancelPairing: () -> Unit,
) {
    var manualExpanded by rememberSaveable { mutableStateOf(false) }
    var hostInput by rememberSaveable { mutableStateOf("") }
    var portInput by rememberSaveable { mutableStateOf("8081") }
    var showScanner by rememberSaveable { mutableStateOf(false) }

    LaunchedEffect(Unit) {
        if (state.pairing.phase == PairingPhase.IDLE) {
            onStartDiscovery()
        }
    }
    DisposableEffect(Unit) {
        onDispose { onStopDiscovery() }
    }

    val pairing = state.pairing
    if (pairing.phase != PairingPhase.IDLE) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.background)
                .windowInsetsPadding(WindowInsets.safeDrawing),
        ) {
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .verticalScroll(rememberScrollState())
                    .padding(20.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Text(
                    text = when (pairing.phase) {
                        PairingPhase.PROBING -> "Checking robot"
                        PairingPhase.REQUESTING -> "Starting pairing"
                        PairingPhase.WAITING -> "Pairing mode"
                        PairingPhase.COMPLETING -> "Pairing..."
                        PairingPhase.SUCCESS -> "Paired"
                        PairingPhase.ERROR -> "Pairing problem"
                        PairingPhase.IDLE -> "Pair"
                    },
                    style = MaterialTheme.typography.headlineMedium,
                    fontWeight = FontWeight.Bold,
                    color = MaterialTheme.colorScheme.onBackground,
                )
                if (pairing.phase == PairingPhase.WAITING ||
                    pairing.phase == PairingPhase.COMPLETING ||
                    pairing.phase == PairingPhase.ERROR
                ) {
                    SectionCard(title = "Robot") {
                        Text(
                            text = pairing.robotName.ifBlank { "Shatrox" },
                            style = MaterialTheme.typography.titleLarge,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                        pairing.candidate?.let { candidate ->
                            Text(
                                text = "${candidate.host}:${candidate.port}",
                                style = MaterialTheme.typography.labelMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            Spacer(Modifier.height(8.dp))
                            Text(
                                text = "Certificate safety fingerprint",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                            Text(
                                text = pairing.safetyCode.ifBlank { candidate.safetyCode },
                                style = MaterialTheme.typography.headlineSmall,
                                fontFamily = MonoFamily,
                                color = MaterialTheme.colorScheme.primary,
                                modifier = Modifier.testTag("pairingSafetyCode"),
                            )
                            Text(
                                text = "This must match the fingerprint shown on the robot screen.",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                }
                when (pairing.phase) {
                    PairingPhase.PROBING, PairingPhase.REQUESTING, PairingPhase.COMPLETING -> {
                        SectionCard(title = "Progress") {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                CircularProgressIndicator(
                                    modifier = Modifier.size(22.dp),
                                    strokeWidth = 2.dp,
                                )
                                Spacer(Modifier.width(12.dp))
                                Text(
                                    text = when (pairing.phase) {
                                        PairingPhase.PROBING -> "Reading the robot certificate securely..."
                                        PairingPhase.REQUESTING -> "Asking the robot to show its pairing code..."
                                        else -> "Finishing pairing..."
                                    },
                                    style = MaterialTheme.typography.bodyMedium,
                                )
                            }
                        }
                        if (pairing.phase == PairingPhase.COMPLETING) {
                            Text(
                                text = "Wait while the robot confirms your phone.",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                    PairingPhase.WAITING -> {
                        SectionCard(title = "Pair your phone") {
                            Text(
                                text = "The robot screen shows a QR code and a 6-digit code and is speaking pairing instructions.",
                                style = MaterialTheme.typography.bodyMedium,
                            )
                            Spacer(Modifier.height(8.dp))
                            Text(
                                text = "Code expires in ${pairing.remainingSeconds} s",
                                style = MaterialTheme.typography.labelMedium,
                                color = if (pairing.remainingSeconds <= 15) {
                                    MaterialTheme.colorScheme.error
                                } else {
                                    MaterialTheme.colorScheme.onSurfaceVariant
                                },
                            )
                            Spacer(Modifier.height(12.dp))
                            Button(
                                onClick = { showScanner = true },
                                modifier = Modifier.fillMaxWidth().testTag("scanQrButton"),
                            ) {
                                Text("Scan QR code on robot screen")
                            }
                            Spacer(Modifier.height(12.dp))
                            Text(
                                text = "Or enter the 6-digit code manually:",
                                style = MaterialTheme.typography.bodyMedium,
                            )
                            Spacer(Modifier.height(6.dp))
                            OutlinedTextField(
                                value = pairing.code,
                                onValueChange = onPairingCodeChange,
                                label = { Text("6-digit pairing code") },
                                singleLine = true,
                                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
                                modifier = Modifier.fillMaxWidth().testTag("pairingCodeInput"),
                            )
                            Spacer(Modifier.height(6.dp))
                            Row(
                                verticalAlignment = Alignment.CenterVertically,
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Checkbox(
                                    checked = pairing.fingerprintConfirmed,
                                    onCheckedChange = onFingerprintConfirmed,
                                    modifier = Modifier.testTag("fingerprintCheckbox"),
                                )
                                Spacer(Modifier.width(4.dp))
                                Text(
                                    text = "I verified the fingerprint matches the robot screen.",
                                    style = MaterialTheme.typography.bodySmall,
                                    modifier = Modifier.weight(1f),
                                )
                            }
                            Spacer(Modifier.height(10.dp))
                            Button(
                                onClick = onSubmitManualPairing,
                                enabled = pairing.code.length == 6 && pairing.fingerprintConfirmed,
                                modifier = Modifier.fillMaxWidth().testTag("submitPairingCodeButton"),
                            ) {
                                Text("Pair with code")
                            }
                        }
                    }
                    PairingPhase.ERROR -> {
                        ErrorBanner(pairing.error ?: "Pairing failed. Start again.")
                        Button(
                            onClick = onCancelPairing,
                            modifier = Modifier.fillMaxWidth().testTag("pairingTryAgainButton"),
                        ) {
                            Text("Back to discovery")
                        }
                    }
                    PairingPhase.SUCCESS -> {
                        SectionCard(title = "Success") {
                            Text(
                                text = pairing.message ?: "Your phone is now paired.",
                                style = MaterialTheme.typography.titleMedium,
                                color = MaterialTheme.colorScheme.primary,
                            )
                        }
                    }
                    PairingPhase.IDLE -> Unit
                }
                if (pairing.phase != PairingPhase.IDLE && pairing.phase != PairingPhase.ERROR) {
                    pairing.error?.let { error ->
                        ErrorBanner(error)
                    }
                }
                if (pairing.phase == PairingPhase.WAITING) {
                    TextButton(
                        onClick = onCancelPairing,
                        modifier = Modifier.align(Alignment.CenterHorizontally).testTag("cancelPairingButton"),
                    ) {
                        Text("Cancel pairing")
                    }
                }
            }
        }
    } else {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.background)
                .windowInsetsPadding(WindowInsets.safeDrawing)
                .verticalScroll(rememberScrollState())
                .padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Image(
                painter = painterResource(R.drawable.shatrox_app_icon),
                contentDescription = "Shatrox app icon",
                modifier = Modifier.size(88.dp),
            )
            Text(
                text = "Shatrox",
                style = MaterialTheme.typography.headlineLarge,
                fontWeight = FontWeight.ExtraBold,
                color = MaterialTheme.colorScheme.onBackground,
            )
            Text(
                text = "Robot Companion",
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.primary,
            )
            Text(
                text = "Pair your phone with the robot on your local Wi-Fi network. No cloud account required.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
            )
            SectionCard(title = "Nearby robots") {
                if (state.discoveryError != null) {
                    Text(
                        text = state.discoveryError,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.error,
                    )
                    Spacer(Modifier.height(8.dp))
                }
                if (state.discoveredRobots.isEmpty()) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        if (state.discoveryRunning) {
                            CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
                            Spacer(Modifier.width(10.dp))
                            Text(
                                text = "Searching the local network...",
                                style = MaterialTheme.typography.bodyMedium,
                            )
                        } else {
                            Text(
                                text = "No Shatrox robots found yet. Make sure the robot is on and on the same Wi-Fi network.",
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                            )
                        }
                    }
                } else {
                    state.discoveredRobots.forEach { robot ->
                        Row(
                            modifier = Modifier.fillMaxWidth().padding(vertical = 6.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = robot.robotName,
                                    style = MaterialTheme.typography.titleMedium,
                                )
                                Text(
                                    text = "${robot.host}:${robot.port}",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                                Text(
                                    text = "Fingerprint ${robot.safetyCode}",
                                    style = MaterialTheme.typography.labelSmall,
                                    fontFamily = MonoFamily,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            Spacer(Modifier.width(8.dp))
                            Button(
                                onClick = { onPairRobot(robot) },
                                modifier = Modifier.testTag("pairDiscoveredRobotButton"),
                            ) {
                                Text("Pair")
                            }
                        }
                    }
                }
                Spacer(Modifier.height(8.dp))
                OutlinedButton(
                    onClick = onRefreshDiscovery,
                    enabled = !state.discoveryRunning,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text("Refresh discovery")
                }
            }
            SectionCard(title = "Connect manually") {
                Text(
                    text = "If discovery is blocked on your network, enter the robot address shown in its setup or config.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(6.dp))
                TextButton(onClick = { manualExpanded = !manualExpanded }) {
                    Text(if (manualExpanded) "Hide manual entry" else "Enter address manually")
                }
                if (manualExpanded) {
                    OutlinedTextField(
                        value = hostInput,
                        onValueChange = { hostInput = it },
                        label = { Text("Robot IP or hostname") },
                        placeholder = { Text("e.g. 192.0.2.10") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth().testTag("manualHostInput"),
                    )
                    Spacer(Modifier.height(8.dp))
                    OutlinedTextField(
                        value = portInput,
                        onValueChange = { portInput = it.filter(Char::isDigit).take(5) },
                        label = { Text("Port") },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                        modifier = Modifier.fillMaxWidth().testTag("manualPortInput"),
                    )
                    Spacer(Modifier.height(10.dp))
                    Button(
                        onClick = { onManualStart(hostInput, portInput) },
                        enabled = hostInput.isNotBlank(),
                        modifier = Modifier.fillMaxWidth().testTag("manualStartPairingButton"),
                    ) {
                        Text("Start pairing")
                    }
                }
            }
        }
    }

    if (showScanner) {
        QrScannerDialog(
            onScanned = { raw ->
                showScanner = false
                onQrScanned(raw)
            },
            onDismiss = { showScanner = false },
        )
    }
}
