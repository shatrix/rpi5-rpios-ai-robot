package dev.shatrox.robot.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CheckboxDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.shatrox.robot.R
import dev.shatrox.robot.data.DiscoveredRobot
import dev.shatrox.robot.ui.PairingPhase
import dev.shatrox.robot.ui.RobotUiState
import dev.shatrox.robot.ui.components.EmptyHint
import dev.shatrox.robot.ui.components.ErrorBanner
import dev.shatrox.robot.ui.components.OtpCodeInput
import dev.shatrox.robot.ui.components.Pill
import dev.shatrox.robot.ui.components.QrScannerDialog
import dev.shatrox.robot.ui.components.TactileCard
import dev.shatrox.robot.ui.theme.MonoFamily
import dev.shatrox.robot.ui.theme.ShatroxTheme

@Composable
fun OnboardingScreen(
    state: RobotUiState,
    onStartDiscovery: () -> Unit,
    onStopDiscovery: () -> Unit,
    onRefreshDiscovery: () -> Unit,
    onPairRobot: (DiscoveredRobot) -> Unit,
    onManualStart: (host: String, port: String) -> Unit,
    onPairingCodeChange: (String) -> Unit,
    onFingerprintConfirmed: (Boolean) -> Unit,
    onSubmitManualPairing: () -> Unit,
    onQrScanned: (String) -> Unit,
    onCancelPairing: () -> Unit,
) {
    val c = ShatroxTheme.colors
    val pairing = state.pairing
    var manualOpen by rememberSaveable { mutableStateOf(false) }
    var manualHost by rememberSaveable { mutableStateOf(pairing.manualHost) }
    var manualPort by rememberSaveable { mutableStateOf(pairing.manualPort.ifBlank { "8081" }) }
    var showQrScanner by rememberSaveable { mutableStateOf(false) }

    LaunchedEffect(pairing.phase) {
        if (pairing.phase == PairingPhase.IDLE) {
            onStartDiscovery()
        }
    }
    DisposableEffect(Unit) {
        onDispose { onStopDiscovery() }
    }

    val activeStep = when (pairing.phase) {
        PairingPhase.IDLE, PairingPhase.PROBING, PairingPhase.REQUESTING, PairingPhase.ERROR -> 1
        PairingPhase.WAITING, PairingPhase.COMPLETING -> 2
        PairingPhase.SUCCESS -> 3
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .statusBarsPadding()
            .navigationBarsPadding()
            .imePadding()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        // 3-step Progress Indicator
        PairingStepBar(activeStep = activeStep)

        when (pairing.phase) {
            PairingPhase.SUCCESS -> {
                TactileCard(radius = 18.dp, contentPadding = 24.dp) {
                    Column(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        Text(
                            text = "Paired",
                            style = MaterialTheme.typography.headlineSmall,
                            color = c.green,
                        )
                        Text(
                            text = pairing.message.orEmpty().ifBlank { "Your phone is now paired." },
                            style = MaterialTheme.typography.bodyMedium,
                            color = c.text,
                            textAlign = TextAlign.Center,
                        )
                        CircularProgressIndicator(
                            color = c.primary,
                            strokeWidth = 2.dp,
                            modifier = Modifier.size(22.dp),
                        )
                    }
                }
            }
            PairingPhase.WAITING, PairingPhase.COMPLETING -> {
                VerifyAndPairView(
                    state = state,
                    onOpenQr = { showQrScanner = true },
                    onPairingCodeChange = onPairingCodeChange,
                    onFingerprintConfirmed = onFingerprintConfirmed,
                    onSubmitManualPairing = onSubmitManualPairing,
                    onCancelPairing = onCancelPairing,
                )
            }
            PairingPhase.PROBING, PairingPhase.REQUESTING -> {
                TactileCard(radius = 18.dp, contentPadding = 22.dp) {
                    Column(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        CircularProgressIndicator(color = c.primary, strokeWidth = 2.5.dp, modifier = Modifier.size(34.dp))
                        Text(
                            text = if (pairing.phase == PairingPhase.PROBING) {
                                "Checking robot TLS certificate..."
                            } else {
                                "Starting pairing on ${pairing.robotName.ifBlank { "Shatrox" }}..."
                            },
                            style = MaterialTheme.typography.titleMedium,
                            color = c.text,
                            textAlign = TextAlign.Center,
                        )
                        Text(
                            text = "Watch the robot display for its pairing QR code and 6-digit code.",
                            style = MaterialTheme.typography.bodySmall,
                            color = c.textMuted,
                            textAlign = TextAlign.Center,
                        )
                        TextButton(onClick = onCancelPairing) {
                            Text("Cancel", color = c.textMuted)
                        }
                    }
                }
            }
            else -> {
                // Discover phase (+ Error banner if any)
                Column(
                    modifier = Modifier.fillMaxWidth().padding(top = 6.dp, bottom = 4.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Image(
                        painter = painterResource(R.drawable.shatrox_app_icon),
                        contentDescription = "Shatrox",
                        modifier = Modifier.size(72.dp).clip(RoundedCornerShape(18.dp)),
                    )
                    Spacer(Modifier.height(10.dp))
                    Text(
                        text = "Shatrox",
                        style = MaterialTheme.typography.headlineMedium,
                        color = c.text,
                    )
                    Spacer(Modifier.height(4.dp))
                    Text(
                        text = "Pair directly over local Wi-Fi with TLS certificate pinning.",
                        style = MaterialTheme.typography.bodySmall,
                        color = c.textMuted,
                        textAlign = TextAlign.Center,
                    )
                }

                if (pairing.error != null) {
                    ErrorBanner(pairing.error)
                }
                if (state.discoveryError != null) {
                    ErrorBanner(state.discoveryError)
                }

                // Nearby robots card
                TactileCard(radius = 18.dp, contentPadding = 16.dp) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("NEARBY ROBOTS", style = MaterialTheme.typography.labelSmall, color = c.textMuted)
                        Text(
                            text = if (state.discoveryRunning) "Scanning..." else "Refresh",
                            style = MaterialTheme.typography.labelLarge,
                            color = c.primary,
                            modifier = Modifier
                                .clip(RoundedCornerShape(8.dp))
                                .clickable { onRefreshDiscovery() }
                                .padding(horizontal = 6.dp, vertical = 2.dp),
                        )
                    }
                    Spacer(Modifier.height(10.dp))
                    if (state.discoveredRobots.isEmpty()) {
                        EmptyHint("Make sure your phone and Shatrox are on the same local Wi-Fi network.")
                    } else {
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            state.discoveredRobots.forEach { robot ->
                                Surface(
                                    shape = RoundedCornerShape(14.dp),
                                    color = c.cardElevated,
                                    border = BorderStroke(1.dp, c.hairline),
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .clip(RoundedCornerShape(14.dp))
                                        .clickable { onPairRobot(robot) },
                                ) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth().padding(12.dp),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Column(modifier = Modifier.weight(1f)) {
                                            Text(robot.robotName, style = MaterialTheme.typography.titleSmall, color = c.text)
                                            Text(
                                                text = "${robot.host}:${robot.port}",
                                                style = MaterialTheme.typography.labelSmall,
                                                color = c.textMuted,
                                            )
                                            Text(
                                                text = robot.safetyCode,
                                                style = MaterialTheme.typography.labelSmall,
                                                color = c.primary,
                                            )
                                        }
                                        Pill(text = "Pair", color = c.onPrimary, background = c.primary)
                                    }
                                }
                            }
                        }
                    }
                }

                // Manual entry card
                TactileCard(radius = 18.dp, contentPadding = 16.dp) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { manualOpen = !manualOpen },
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = "Enter address manually",
                            style = MaterialTheme.typography.titleSmall,
                            color = c.text,
                        )
                        Text(
                            text = if (manualOpen) "▴" else "▾",
                            style = MaterialTheme.typography.titleMedium,
                            color = c.textMuted,
                        )
                    }
                    if (manualOpen) {
                        Spacer(Modifier.height(12.dp))
                        OutlinedTextField(
                            value = manualHost,
                            onValueChange = { manualHost = it },
                            label = { Text("Robot IP or hostname") },
                            singleLine = true,
                            modifier = Modifier.fillMaxWidth().testTag("manualHostInput"),
                        )
                        Spacer(Modifier.height(8.dp))
                        OutlinedTextField(
                            value = manualPort,
                            onValueChange = { manualPort = it.filter { ch -> ch.isDigit() }.take(5) },
                            label = { Text("Port (default 8081)") },
                            singleLine = true,
                            modifier = Modifier.fillMaxWidth().testTag("manualPortInput"),
                        )
                        Spacer(Modifier.height(12.dp))
                        Button(
                            onClick = { onManualStart(manualHost, manualPort) },
                            shape = RoundedCornerShape(12.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary),
                            modifier = Modifier.fillMaxWidth().height(46.dp).testTag("manualStartPairingButton"),
                        ) {
                            Text("Start pairing", fontWeight = FontWeight.Bold)
                        }
                    }
                }
            }
        }
    }

    if (showQrScanner) {
        QrScannerDialog(
            onScanned = { raw ->
                showQrScanner = false
                onQrScanned(raw)
            },
            onDismiss = { showQrScanner = false },
        )
    }
}

@Composable
private fun PairingStepBar(activeStep: Int) {
    val c = ShatroxTheme.colors
    val steps = listOf(1 to "1 Discover", 2 to "2 Verify", 3 to "3 Paired")
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        steps.forEach { (num, label) ->
            val color = when {
                num < activeStep -> c.green
                num == activeStep -> c.primary
                else -> c.hairline
            }
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(3.dp)
                        .clip(RoundedCornerShape(2.dp))
                        .background(color)
                )
                Text(
                    text = label,
                    style = MaterialTheme.typography.labelSmall,
                    color = if (num == activeStep) c.text else c.textMuted,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
    }
}

@Composable
private fun VerifyAndPairView(
    state: RobotUiState,
    onOpenQr: () -> Unit,
    onPairingCodeChange: (String) -> Unit,
    onFingerprintConfirmed: (Boolean) -> Unit,
    onSubmitManualPairing: () -> Unit,
    onCancelPairing: () -> Unit,
) {
    val c = ShatroxTheme.colors
    val pairing = state.pairing
    val candidate = pairing.candidate
    val completing = pairing.phase == PairingPhase.COMPLETING

    // Format 64-bit safety code across two 8-hex-digit lines (XXXX-XXXX / XXXX-XXXX)
    val safetyParts = pairing.safetyCode.split("-")
    val safetyTwoLine = if (safetyParts.size == 4) {
        "${safetyParts[0]}-${safetyParts[1]}\n${safetyParts[2]}-${safetyParts[3]}"
    } else {
        pairing.safetyCode
    }

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(
                text = "Verify & Pair Robot",
                style = MaterialTheme.typography.headlineSmall,
                color = c.text,
            )
            Text(
                text = "Match the 64-bit safety code on Shatrox's display, then scan the QR code or enter the 6-digit code.",
                style = MaterialTheme.typography.bodySmall,
                color = c.textMuted,
            )
        }

        if (pairing.error != null) {
            ErrorBanner(pairing.error)
        }

        // Robot & Safety Fingerprint Card
        TactileCard(radius = 18.dp, contentPadding = 16.dp) {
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
                    Image(
                        painter = painterResource(R.drawable.shatrox_app_icon),
                        contentDescription = "Shatrox",
                        modifier = Modifier.size(36.dp).clip(RoundedCornerShape(8.dp)),
                    )
                    Column {
                        Text(
                            text = pairing.robotName.ifBlank { "Shatrox" },
                            style = MaterialTheme.typography.titleSmall,
                            color = c.text,
                        )
                        Text(
                            text = if (candidate != null) "${candidate.host}:${candidate.port}" else "",
                            style = MaterialTheme.typography.labelSmall,
                            color = c.textMuted,
                        )
                    }
                }
                Pill(
                    text = "${pairing.remainingSeconds} s",
                    color = c.primary,
                    background = c.primaryDim,
                )
            }

            Spacer(Modifier.height(14.dp))
            Surface(
                shape = RoundedCornerShape(14.dp),
                color = c.chrome,
                border = BorderStroke(1.2.dp, c.primaryStroke),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(
                    modifier = Modifier.fillMaxWidth().padding(vertical = 12.dp, horizontal = 14.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Text("SAFETY FINGERPRINT", style = MaterialTheme.typography.labelSmall, color = c.textMuted)
                    Spacer(Modifier.height(6.dp))
                    Text(
                        text = safetyTwoLine,
                        fontFamily = MonoFamily,
                        fontWeight = FontWeight.Medium,
                        fontSize = 18.sp,
                        lineHeight = 25.sp,
                        color = c.primary,
                        textAlign = TextAlign.Center,
                        modifier = Modifier.testTag("pairingSafetyCode"),
                    )
                }
            }
        }

        // Primary CTA: Scan QR Code
        Button(
            onClick = onOpenQr,
            enabled = !completing,
            shape = RoundedCornerShape(16.dp),
            colors = ButtonDefaults.buttonColors(containerColor = c.primary, contentColor = c.onPrimary),
            modifier = Modifier.fillMaxWidth().height(64.dp).testTag("scanQrButton"),
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Icon(
                    painter = painterResource(R.drawable.ic_shatrox_qr),
                    contentDescription = null,
                    tint = c.onPrimary,
                    modifier = Modifier.size(24.dp),
                )
                Column {
                    Text("Scan QR Code", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.Bold, color = c.onPrimary)
                    Text("Recommended · Auto-pins certificate", style = MaterialTheme.typography.bodySmall, color = c.onPrimary.copy(alpha = 0.8f))
                }
            }
        }

        // Divider: OR ENTER 6-DIGIT CODE
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Box(Modifier.weight(1f).height(1.dp).background(c.hairline))
            Text("OR ENTER 6-DIGIT CODE", style = MaterialTheme.typography.labelSmall, color = c.textDim)
            Box(Modifier.weight(1f).height(1.dp).background(c.hairline))
        }

        // 6-box Monospace OTP Input
        OtpCodeInput(
            code = pairing.code,
            onCodeChange = onPairingCodeChange,
            enabled = !completing,
            modifier = Modifier.testTag("pairingCodeInput"),
        )

        // Fingerprint match confirmation checkbox
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(10.dp))
                .clickable(enabled = !completing) { onFingerprintConfirmed(!pairing.fingerprintConfirmed) }
                .padding(vertical = 2.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Checkbox(
                checked = pairing.fingerprintConfirmed,
                onCheckedChange = onFingerprintConfirmed,
                enabled = !completing,
                colors = CheckboxDefaults.colors(checkedColor = c.primary, checkmarkColor = c.onPrimary),
                modifier = Modifier.testTag("fingerprintConfirmCheckbox"),
            )
            Text(
                text = "I confirmed the 64-bit fingerprint matches the robot display.",
                style = MaterialTheme.typography.bodySmall,
                color = c.text,
            )
        }

        // Submit 6-digit code button
        val canSubmit = !completing && pairing.code.length == 6 && pairing.fingerprintConfirmed
        Button(
            onClick = onSubmitManualPairing,
            enabled = canSubmit,
            shape = RoundedCornerShape(14.dp),
            colors = ButtonDefaults.buttonColors(
                containerColor = c.primary,
                contentColor = c.onPrimary,
                disabledContainerColor = if (completing) c.primary else c.cardElevated,
                disabledContentColor = if (completing) c.onPrimary else c.textDim,
            ),
            modifier = Modifier.fillMaxWidth().height(48.dp).testTag("submitPairingCodeButton"),
        ) {
            if (completing) {
                CircularProgressIndicator(color = c.onPrimary, strokeWidth = 2.dp, modifier = Modifier.size(18.dp))
            } else {
                Text("Pair with 6-digit code", fontWeight = FontWeight.Bold)
            }
        }

        TextButton(
            onClick = onCancelPairing,
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text("Cancel pairing", color = c.textMuted)
        }
    }
}
