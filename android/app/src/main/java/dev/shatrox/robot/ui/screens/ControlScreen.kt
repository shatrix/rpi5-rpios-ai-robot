package dev.shatrox.robot.ui.screens

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import dev.shatrox.robot.data.RobotPreferences
import dev.shatrox.robot.ui.LiveStreamStatus
import dev.shatrox.robot.ui.RobotUiState
import dev.shatrox.robot.ui.components.ConfigRequiredCard
import dev.shatrox.robot.ui.components.EmptyHint
import dev.shatrox.robot.ui.components.Pill
import dev.shatrox.robot.ui.components.SectionCard
import dev.shatrox.robot.ui.components.SelectionButton
import dev.shatrox.robot.ui.prettyBehavior
import java.util.Locale
import kotlin.math.roundToInt

@Composable
fun ControlScreen(
    state: RobotUiState,
    onMove: (String, Int, Double, Double) -> Unit,
    onStop: () -> Unit,
    onExplore: (Boolean) -> Unit,
    onObstacleBehavior: (String) -> Unit,
    onSetVolume: (Int) -> Unit,
    onCapture: () -> Unit,
    onSendAssistant: (String) -> Unit,
    onStartListening: () -> Unit,
    onStopListening: () -> Unit,
    onResetConversation: () -> Unit,
    onUpdatePreferences: (RobotPreferences) -> Unit,
    onStartLiveStream: () -> Unit,
    onStopLiveStream: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    val scrollState = rememberScrollState()
    var speed by rememberSaveable { mutableFloatStateOf(80f) }
    var duration by rememberSaveable { mutableFloatStateOf(1.0f) }
    var angle by rememberSaveable { mutableIntStateOf(90) }
    var assistantText by rememberSaveable { mutableStateOf("") }
    var volumeValue by remember { mutableFloatStateOf(50f) }
    var volumeDragging by remember { mutableStateOf(false) }

    val configured = state.profile.configured
    val preferences = state.preferences
    val live = state.live
    val motorData = live?.motor?.data
    val exploreOn = motorData?.exploreMode == true
    val behavior = motorData?.obstacleBehavior.orEmpty()
    val stream = state.liveStream
    val haptics = LocalHapticFeedback.current

    fun clickWithHaptic(action: () -> Unit) {
        if (preferences.hapticsEnabled) {
            haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
        }
        action()
    }

    LaunchedEffect(live?.volume?.percent) {
        val percent = live?.volume?.percent
        if (percent != null && !volumeDragging) {
            volumeValue = percent.toFloat()
        }
    }

    val lifecycleOwner = LocalLifecycleOwner.current
    DisposableEffect(
        lifecycleOwner,
        preferences.liveViewEnabled,
        preferences.streamProfile,
        state.profile.configured,
    ) {
        val shouldStream = preferences.liveViewEnabled && state.profile.configured
        fun startIfStarted() {
            if (shouldStream &&
                lifecycleOwner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)
            ) {
                onStartLiveStream()
            }
        }
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_START -> startIfStarted()
                Lifecycle.Event.ON_STOP -> onStopLiveStream()
                else -> Unit
            }
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        startIfStarted()
        onDispose {
            lifecycleOwner.lifecycle.removeObserver(observer)
            onStopLiveStream()
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(scrollState)
            .padding(16.dp)
            .testTag("controlScreen"),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (!configured) {
            ConfigRequiredCard(
                message = "Pair your phone with the robot before sending control commands.",
                onOpenSettings = onOpenSettings,
            )
            return@Column
        }

        Button(
            onClick = { clickWithHaptic(onStop) },
            colors = ButtonDefaults.buttonColors(
                containerColor = MaterialTheme.colorScheme.error,
                contentColor = MaterialTheme.colorScheme.onError,
            ),
            modifier = Modifier
                .fillMaxWidth()
                .height(64.dp)
                .testTag("emergencyStopButton"),
        ) {
            Text(
                text = "EMERGENCY STOP",
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.ExtraBold,
            )
        }

        if (state.actionBusy) {
            LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
        }

        SectionCard(title = "Live camera") {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "Live view while driving",
                        style = MaterialTheme.typography.bodyLarge,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        text = "MJPEG teleop stream from rpicam-vid",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Switch(
                    checked = preferences.liveViewEnabled,
                    onCheckedChange = { enabled ->
                        onUpdatePreferences(preferences.copy(liveViewEnabled = enabled))
                    },
                    modifier = Modifier
                        .testTag("liveViewSwitch")
                        .semantics { contentDescription = "Live view while driving" },
                )
            }
            if (preferences.liveViewEnabled) {
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                    listOf("low" to "Low", "medium" to "Medium", "high" to "High").forEach { (value, label) ->
                        SelectionButton(
                            text = label,
                            selected = preferences.streamProfile == value,
                            onClick = { onUpdatePreferences(preferences.copy(streamProfile = value)) },
                            modifier = Modifier.weight(1f).testTag("streamQuality_$value"),
                        )
                    }
                }
                Spacer(Modifier.height(10.dp))
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .aspectRatio(4f / 3f)
                        .clip(RoundedCornerShape(10.dp))
                        .background(MaterialTheme.colorScheme.surface),
                    contentAlignment = Alignment.Center,
                ) {
                    val frame = stream.frame
                    if (frame != null) {
                        Image(
                            bitmap = frame,
                            contentDescription = "Live robot camera view",
                            contentScale = ContentScale.Crop,
                            modifier = Modifier.fillMaxSize().testTag("liveCameraFrame"),
                        )
                    } else {
                        Column(horizontalAlignment = Alignment.CenterHorizontally) {
                            if (stream.status == LiveStreamStatus.CONNECTING) {
                                CircularProgressIndicator(modifier = Modifier.size(28.dp), strokeWidth = 2.dp)
                                Spacer(Modifier.height(8.dp))
                            }
                            Text(
                                text = when (stream.status) {
                                    LiveStreamStatus.IDLE -> "Live view paused"
                                    LiveStreamStatus.CONNECTING -> "Connecting to camera stream..."
                                    LiveStreamStatus.STREAMING -> "Waiting for a frame..."
                                    LiveStreamStatus.PAUSED -> "Camera paused while the robot uses it"
                                    LiveStreamStatus.ERROR -> stream.error ?: "Live view unavailable"
                                },
                                style = MaterialTheme.typography.bodyMedium,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                textAlign = TextAlign.Center,
                                modifier = Modifier.padding(16.dp),
                            )
                        }
                    }
                    if (frame != null && stream.status != LiveStreamStatus.STREAMING) {
                        Pill(
                            text = when (stream.status) {
                                LiveStreamStatus.PAUSED -> "PAUSED"
                                LiveStreamStatus.ERROR -> "ERROR"
                                LiveStreamStatus.CONNECTING -> "CONNECTING"
                                else -> "LIVE"
                            },
                            color = MaterialTheme.colorScheme.onPrimaryContainer,
                            background = MaterialTheme.colorScheme.primaryContainer,
                            modifier = Modifier.align(Alignment.TopStart).padding(8.dp),
                        )
                    }
                }
                if (stream.status == LiveStreamStatus.ERROR || stream.status == LiveStreamStatus.PAUSED) {
                    stream.error?.let { message ->
                        Spacer(Modifier.height(6.dp))
                        Text(
                            text = message,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.error,
                        )
                    }
                }
            } else {
                EmptyHint("Turn on live view to monitor the robot camera while driving. Control commands and emergency stop stay on separate connections.")
            }
        }

        SectionCard(title = "Drive") {
            Text(
                text = "Speed ${speed.roundToInt()}%",
                style = MaterialTheme.typography.bodyMedium,
            )
            Slider(
                value = speed,
                onValueChange = { speed = it },
                valueRange = 60f..100f,
                steps = 7,
                modifier = Modifier.testTag("speedSlider"),
            )
            Text(
                text = "Move duration ${String.format(Locale.US, "%.1f", duration)} s",
                style = MaterialTheme.typography.bodyMedium,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                listOf(0.5f, 1.0f, 2.0f, 3.0f).forEach { option ->
                    SelectionButton(
                        text = "${option}s",
                        selected = duration == option,
                        onClick = { duration = option },
                        modifier = Modifier.weight(1f),
                    )
                }
            }
            Spacer(Modifier.height(8.dp))
            Text(
                text = "Turn angle $angle deg",
                style = MaterialTheme.typography.bodyMedium,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                listOf(45, 90, 180).forEach { option ->
                    SelectionButton(
                        text = "$option deg",
                        selected = angle == option,
                        onClick = { angle = option },
                        modifier = Modifier.weight(1f),
                    )
                }
            }
            Spacer(Modifier.height(14.dp))
            Column(
                modifier = Modifier.fillMaxWidth(),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Button(
                    onClick = {
                        clickWithHaptic {
                            onMove("move_forward", speed.roundToInt(), duration.toDouble(), angle.toDouble())
                        }
                    },
                    enabled = !state.actionBusy,
                    modifier = Modifier.width(170.dp).height(56.dp).testTag("moveForwardButton"),
                ) {
                    Text("FORWARD", fontWeight = FontWeight.Bold)
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(
                        onClick = {
                            clickWithHaptic {
                                onMove("turn_left", speed.roundToInt(), duration.toDouble(), angle.toDouble())
                            }
                        },
                        enabled = !state.actionBusy,
                        modifier = Modifier.height(56.dp).testTag("turnLeftButton"),
                    ) {
                        Text("LEFT", fontWeight = FontWeight.Bold)
                    }
                    Button(
                        onClick = { clickWithHaptic(onStop) },
                        colors = ButtonDefaults.buttonColors(
                            containerColor = MaterialTheme.colorScheme.surfaceContainerHighest,
                            contentColor = MaterialTheme.colorScheme.error,
                        ),
                        modifier = Modifier.height(56.dp).testTag("stopButton"),
                    ) {
                        Text("STOP", fontWeight = FontWeight.Bold)
                    }
                    OutlinedButton(
                        onClick = {
                            clickWithHaptic {
                                onMove("turn_right", speed.roundToInt(), duration.toDouble(), angle.toDouble())
                            }
                        },
                        enabled = !state.actionBusy,
                        modifier = Modifier.height(56.dp).testTag("turnRightButton"),
                    ) {
                        Text("RIGHT", fontWeight = FontWeight.Bold)
                    }
                }
                Button(
                    onClick = {
                        clickWithHaptic {
                            onMove("move_backward", speed.roundToInt(), duration.toDouble(), angle.toDouble())
                        }
                    },
                    enabled = !state.actionBusy,
                    modifier = Modifier.width(170.dp).height(56.dp).testTag("moveBackwardButton"),
                ) {
                    Text("BACK", fontWeight = FontWeight.Bold)
                }
            }
        }

        SectionCard(title = "Explore and avoidance") {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = if (exploreOn) "Exploring" else "Stopped",
                        style = MaterialTheme.typography.bodyLarge,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Text(
                        text = "Autonomous forward drive with obstacle avoidance.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Spacer(Modifier.width(12.dp))
                SelectionButton(
                    text = if (exploreOn) "Stop explore" else "Start explore",
                    selected = exploreOn,
                    onClick = { onExplore(!exploreOn) },
                    enabled = !state.actionBusy,
                    modifier = Modifier.testTag("exploreToggleButton"),
                )
            }
            Spacer(Modifier.height(10.dp))
            Text(
                text = "Obstacle behavior: ${if (behavior.isBlank()) "unknown" else prettyBehavior(behavior)}",
                style = MaterialTheme.typography.bodyMedium,
            )
            Spacer(Modifier.height(6.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                listOf(
                    "stop_only" to "Stop only",
                    "backup" to "Back up",
                    "backup_and_turn" to "Turn",
                ).forEach { (value, label) ->
                    SelectionButton(
                        text = label,
                        selected = behavior == value,
                        onClick = { onObstacleBehavior(value) },
                        enabled = !state.actionBusy,
                        modifier = Modifier.weight(1f),
                    )
                }
            }
        }

        SectionCard(title = "Speaker volume") {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = "${volumeValue.roundToInt()}%",
                    style = MaterialTheme.typography.headlineSmall,
                    fontWeight = FontWeight.Bold,
                )
                Spacer(Modifier.weight(1f))
                OutlinedButton(
                    onClick = { onSetVolume(0); volumeValue = 0f },
                    enabled = !state.actionBusy,
                ) {
                    Text("Mute")
                }
                Spacer(Modifier.width(8.dp))
                OutlinedButton(
                    onClick = { onSetVolume(50); volumeValue = 50f },
                    enabled = !state.actionBusy,
                ) {
                    Text("50%")
                }
            }
            Slider(
                value = volumeValue,
                onValueChange = {
                    volumeDragging = true
                    volumeValue = it
                },
                onValueChangeFinished = {
                    volumeDragging = false
                    onSetVolume(volumeValue.roundToInt())
                },
                valueRange = 0f..100f,
                enabled = !state.actionBusy,
                modifier = Modifier.testTag("volumeSlider"),
            )
            EmptyHint(
                if (live?.volume?.percent == null) {
                    "Current speaker volume is not reported yet."
                } else {
                    "Robot currently reports ${live.volume.percent}%."
                }
            )
        }

        SectionCard(title = "Assistant command") {
            Text(
                text = "Typed commands use the same router as voice. Try 'what time is it', 'find my phone', 'search the web for Raspberry Pi news', 'repeat after me hello', or 'check your vitals'.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(
                value = assistantText,
                onValueChange = { assistantText = it },
                label = { Text("Command") },
                placeholder = { Text("e.g. what time is it") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth().testTag("assistantInput"),
            )
            Spacer(Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                Button(
                    onClick = {
                        val text = assistantText.trim()
                        if (text.isNotEmpty()) {
                            onSendAssistant(text)
                            assistantText = ""
                        }
                    },
                    enabled = !state.actionBusy && assistantText.isNotBlank(),
                    modifier = Modifier.weight(1f).testTag("assistantSendButton"),
                ) {
                    Text("Send command")
                }
                OutlinedButton(
                    onClick = onResetConversation,
                    enabled = !state.actionBusy,
                    modifier = Modifier.testTag("resetConversationButton"),
                ) {
                    Text("Reset chat")
                }
            }
            Spacer(Modifier.height(10.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                OutlinedButton(
                    onClick = onStartListening,
                    enabled = !state.actionBusy,
                    modifier = Modifier.weight(1f),
                ) {
                    Text("Listen on robot", fontSize = 12.sp)
                }
                OutlinedButton(
                    onClick = onStopListening,
                    enabled = !state.actionBusy,
                    modifier = Modifier.weight(1f),
                ) {
                    Text("Stop listening", fontSize = 12.sp)
                }
            }
            if (state.actionBusy) {
                Spacer(Modifier.height(8.dp))
                Row(verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                    Spacer(Modifier.width(8.dp))
                    Text("Sending...", style = MaterialTheme.typography.bodySmall)
                }
            }
        }

        SectionCard(title = "Camera snapshot") {
            Text(
                text = "Capture a frame for the robot face and app snapshot, then run the local vision model description.",
                style = MaterialTheme.typography.bodyMedium,
            )
            Spacer(Modifier.height(8.dp))
            Button(
                onClick = onCapture,
                enabled = !state.actionBusy && !state.photoBusy,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Text(if (state.photoBusy) "Capturing..." else "Capture & describe")
            }
            EmptyHint("Live camera usage briefly pauses while the snapshot is captured.")
        }
    }
}
