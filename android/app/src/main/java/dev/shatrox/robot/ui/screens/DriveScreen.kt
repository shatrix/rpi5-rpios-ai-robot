package dev.shatrox.robot.ui.screens

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.content.pm.ActivityInfo
import android.content.res.Configuration
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.onClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.view.WindowCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import dev.shatrox.robot.R
import dev.shatrox.robot.data.DriveInputStyle
import dev.shatrox.robot.data.DriveMode
import dev.shatrox.robot.data.RobotPreferences
import dev.shatrox.robot.ui.LiveStreamStatus
import dev.shatrox.robot.ui.RobotUiState
import dev.shatrox.robot.ui.components.ConfigRequiredCard
import dev.shatrox.robot.ui.components.SegmentedControl
import dev.shatrox.robot.ui.components.TactileCard
import dev.shatrox.robot.ui.formatDistance
import dev.shatrox.robot.ui.formatNumber
import dev.shatrox.robot.ui.formatTemp
import dev.shatrox.robot.ui.theme.AmberBright
import dev.shatrox.robot.ui.theme.MonoFamily
import dev.shatrox.robot.ui.theme.ShatroxTheme
import dev.shatrox.robot.ui.theme.SignalOrange
import dev.shatrox.robot.ui.theme.TactileAmber
import dev.shatrox.robot.ui.theme.WarmInk
import java.util.Locale
import kotlin.math.abs
import kotlin.math.hypot
import kotlin.math.roundToInt

private fun Context.findActivity(): Activity? {
    var ctx: Context? = this
    while (ctx is ContextWrapper) {
        if (ctx is Activity) return ctx
        ctx = ctx.baseContext
    }
    return null
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DriveScreen(
    state: RobotUiState,
    landscapeFpv: Boolean,
    onSetLandscapeFpv: (Boolean) -> Unit,
    onMove: (action: String, speed: Int, duration: Double, angle: Double) -> Unit,
    onStartHoldDrive: (action: String, speed: Int) -> Unit,
    onUpdateHoldDrive: (action: String, speed: Int) -> Unit,
    onUpdateTwistDrive: (linear: Double, angular: Double) -> Unit = { _, _ -> },
    onStopHoldDrive: () -> Unit,
    onStop: () -> Unit,
    onExplore: (Boolean) -> Unit,
    onObstacleBehavior: (String) -> Unit,
    onSetVolume: (Int) -> Unit,
    onCapture: () -> Unit,
    onStartListening: () -> Unit,
    onStopListening: () -> Unit,
    onUpdatePreferences: (RobotPreferences) -> Unit,
    onSetStreamProfile: (String) -> Unit,
    onStartLiveStream: () -> Unit,
    onStopLiveStream: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    val c = ShatroxTheme.colors
    val haptics = LocalHapticFeedback.current
    val context = LocalContext.current
    val config = LocalConfiguration.current
    val lifecycleOwner = LocalLifecycleOwner.current
    var forcePortrait by rememberSaveable { mutableStateOf(false) }
    val isLandscape = landscapeFpv ||
        (!forcePortrait && config.orientation == Configuration.ORIENTATION_LANDSCAPE)

    // Manage Activity screen orientation for Landscape FPV and portrait-safe exit.
    DisposableEffect(landscapeFpv, forcePortrait) {
        val activity = context.findActivity()
        when {
            landscapeFpv -> activity?.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
            forcePortrait -> activity?.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
            else -> activity?.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
        }
        onDispose {
            if (landscapeFpv || forcePortrait) {
                activity?.requestedOrientation = ActivityInfo.SCREEN_ORIENTATION_UNSPECIFIED
            }
        }
    }
    LaunchedEffect(config.orientation) {
        // Once the forced portrait rotation lands, release the orientation lock again.
        if (forcePortrait && config.orientation == Configuration.ORIENTATION_PORTRAIT) {
            forcePortrait = false
        }
    }

    // Stream lifecycle bound to DriveScreen visibility and Activity foreground state.
    DisposableEffect(
        lifecycleOwner,
        state.profile.configured,
        state.preferences.liveViewEnabled,
        state.preferences.streamProfile,
    ) {
        val shouldStream = state.profile.configured && state.preferences.liveViewEnabled
        fun startIfStarted() {
            if (shouldStream && lifecycleOwner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) {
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
        if (shouldStream) startIfStarted() else onStopLiveStream()
        onDispose {
            lifecycleOwner.lifecycle.removeObserver(observer)
            onStopLiveStream()
        }
    }
    DisposableEffect(Unit) {
        onDispose { onStopHoldDrive() }
    }

    if (!state.profile.configured) {
        Box(modifier = Modifier.fillMaxSize().padding(16.dp)) {
            ConfigRequiredCard(
                message = "Pair a robot first to unlock the live drive cockpit.",
                onOpenSettings = onOpenSettings,
            )
        }
        return
    }

    var speed by rememberSaveable { mutableIntStateOf(80) }
    var durationSec by rememberSaveable { mutableDoubleStateOf(1.0) }
    var turnAngleDeg by rememberSaveable { mutableDoubleStateOf(90.0) }
    var inputStyle by rememberSaveable { mutableStateOf(DriveInputStyle.DPAD) }
    var showTuneSheet by rememberSaveable { mutableStateOf(false) }
    var showVolumeSheet by rememberSaveable { mutableStateOf(false) }

    val motor = state.live?.motor?.data
    val leftCm = motor?.distanceLeftCm
    val rightCm = motor?.distanceRightCm
    val obsLeft = motor?.obstacleLeft == true
    val obsRight = motor?.obstacleRight == true
    val exploreActive = motor?.exploreMode == true
    val driveMode = state.preferences.driveMode
    val driveInputStyle = if (driveMode == DriveMode.HOLD) inputStyle else DriveInputStyle.DPAD
    val currentMotion = state.live?.motion?.action ?: "stopped"
    val volumePct = state.live?.volume?.percent ?: 65
    val isListening = state.live?.state?.state?.lowercase(Locale.US) in setOf("listening", "follow_up")
    val cpuTemp = state.diagnostics?.data?.vitals?.tempC
    val currentHapticsEnabled by rememberUpdatedState(state.preferences.hapticsEnabled)
    val currentStartListening by rememberUpdatedState(onStartListening)
    val currentStopListening by rememberUpdatedState(onStopListening)

    fun hapticClick() {
        if (state.preferences.hapticsEnabled) {
            haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
        }
    }

    fun hapticStrong() {
        if (state.preferences.hapticsEnabled) {
            haptics.performHapticFeedback(HapticFeedbackType.LongPress)
        }
    }

    fun exitFpv() {
        if (landscapeFpv) onSetLandscapeFpv(false)
        forcePortrait = true
    }

    BackHandler(enabled = isLandscape) { exitFpv() }

    if (isLandscape) {
        LandscapeFpvCockpit(
            state = state,
            speed = speed,
            leftCm = leftCm,
            rightCm = rightCm,
            obsLeft = obsLeft,
            obsRight = obsRight,
            exploreActive = exploreActive,
            cpuTemp = cpuTemp,
            isListening = isListening,
            onExit = { exitFpv() },
            onRetryLiveStream = onStartLiveStream,
            onToggleStream = {
                onUpdatePreferences(state.preferences.copy(liveViewEnabled = !state.preferences.liveViewEnabled))
            },
            onSetStreamProfile = onSetStreamProfile,
            onStartHoldDrive = { act, sp -> hapticClick(); onStartHoldDrive(act, sp) },
            onUpdateHoldDrive = onUpdateHoldDrive,
            onUpdateTwistDrive = onUpdateTwistDrive,
            onStopHoldDrive = onStopHoldDrive,
            onStop = { hapticStrong(); onStop() },
            onCapture = { hapticClick(); onCapture() },
            onExplore = { hapticClick(); onExplore(!exploreActive) },
            onStartListening = { hapticClick(); onStartListening() },
            onStopListening = onStopListening,
        )
        return
    }

    // Portrait Zero-Scroll Drive Cockpit
    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(horizontal = 16.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        // 1. Pinned Top FPV Camera Viewport with floating HUDs
        DriveCameraViewport(
            state = state,
            leftCm = leftCm,
            rightCm = rightCm,
            obsLeft = obsLeft,
            obsRight = obsRight,
            speed = speed,
            currentMotion = currentMotion,
            activeHold = state.activeHoldDirection,
            onRetryLiveStream = onStartLiveStream,
            onToggleLiveView = {
                onUpdatePreferences(state.preferences.copy(liveViewEnabled = !state.preferences.liveViewEnabled))
            },
            onSelectQuality = { q ->
                if (!state.preferences.liveViewEnabled) {
                    onUpdatePreferences(state.preferences.copy(liveViewEnabled = true, streamProfile = q))
                } else {
                    onSetStreamProfile(q)
                }
            },
            onCapture = { hapticClick(); onCapture() },
            onOpenLandscape = {
                if (!state.preferences.liveViewEnabled) {
                    onUpdatePreferences(state.preferences.copy(liveViewEnabled = true))
                }
                forcePortrait = false
                onSetLandscapeFpv(true)
            },
            modifier = Modifier
                .fillMaxWidth()
                .weight(0.41f),
        )

        // 2. Compact Speed + Hold/Step + Tune Strip
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            SegmentedControl(
                options = listOf(60 to "60%", 80 to "80%", 100 to "100%"),
                selected = speed,
                onSelect = { hapticClick(); speed = it },
                monospace = true,
                modifier = Modifier.weight(1.22f),
            )
            SegmentedControl(
                options = listOf(DriveMode.HOLD to "Hold", DriveMode.STEP to "Step"),
                selected = driveMode,
                onSelect = { mode ->
                    hapticClick()
                    onStopHoldDrive()
                    if (mode == DriveMode.STEP) inputStyle = DriveInputStyle.DPAD
                    onUpdatePreferences(state.preferences.copy(driveMode = mode))
                },
                tagPrefix = "drive_mode",
                modifier = Modifier.weight(0.92f),
            )
            Surface(
                shape = RoundedCornerShape(12.dp),
                color = c.card,
                border = BorderStroke(1.dp, c.hairline),
                modifier = Modifier
                    .height(48.dp)
                    .clip(RoundedCornerShape(12.dp))
                    .clickable(role = Role.Button) { hapticClick(); showTuneSheet = true }
                    .testTag("driveTuneButton"),
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    Icon(
                        painter = painterResource(R.drawable.ic_shatrox_tune),
                        contentDescription = "Tune drive settings",
                        tint = c.text,
                        modifier = Modifier.size(16.dp),
                    )
                    Text("Tune", style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.SemiBold, color = c.text)
                }
            }
        }

        // 3. Ergonomic Steering Deck (D-Pad or Virtual Analog Stick)
        TactileCard(
            modifier = Modifier
                .fillMaxWidth()
                .weight(0.59f),
            radius = 20.dp,
            contentPadding = 12.dp,
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = if (driveMode == DriveMode.HOLD) {
                        "HOLD TO DRIVE  ·  RELEASE TO STOP"
                    } else {
                        "STEP  ·  ${formatNumber(durationSec, 1, "s")} / ${turnAngleDeg.roundToInt()}°"
                    },
                    style = MaterialTheme.typography.labelSmall,
                    color = c.textMuted,
                )
                if (driveMode == DriveMode.HOLD) {
                    Box(
                        contentAlignment = Alignment.Center,
                        modifier = Modifier
                            .heightIn(min = 48.dp)
                            .clip(RoundedCornerShape(12.dp))
                            .clickable(role = Role.Button) {
                                hapticClick()
                                onStopHoldDrive()
                                inputStyle = if (inputStyle == DriveInputStyle.DPAD) {
                                    DriveInputStyle.STICK
                                } else {
                                    DriveInputStyle.DPAD
                                }
                            }
                            .semantics {
                                stateDescription = if (inputStyle == DriveInputStyle.DPAD) "D-Pad active" else "Analog stick active"
                            }
                            .testTag("driveInputToggle"),
                    ) {
                        Surface(
                            shape = RoundedCornerShape(10.dp),
                            color = c.cardElevated,
                            border = BorderStroke(1.dp, c.hairline),
                        ) {
                            Text(
                                text = if (inputStyle == DriveInputStyle.DPAD) "D-PAD | STICK" else "STICK | D-PAD",
                                style = MaterialTheme.typography.labelSmall,
                                color = c.primary,
                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 5.dp),
                            )
                        }
                    }
                } else {
                    Text(
                        text = "D-PAD ONLY",
                        style = MaterialTheme.typography.labelSmall,
                        color = c.textMuted,
                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                    )
                }
            }

            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .weight(1f),
                contentAlignment = Alignment.Center,
            ) {
                if (driveInputStyle == DriveInputStyle.DPAD) {
                    TactileDPad(
                        driveMode = driveMode,
                        activeHoldDirection = state.activeHoldDirection,
                        onPressDirection = { action ->
                            hapticClick()
                            if (driveMode == DriveMode.HOLD) {
                                onStartHoldDrive(action, speed)
                            } else {
                                onMove(action, speed, durationSec, turnAngleDeg)
                            }
                        },
                        onReleaseDirection = {
                            if (driveMode == DriveMode.HOLD) {
                                onStopHoldDrive()
                            }
                        },
                        onStop = {
                            hapticStrong()
                            onStop()
                        },
                    )
                } else {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceEvenly,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        VirtualAnalogStick(
                            maxSpeed = speed,
                            onTwistVector = onUpdateTwistDrive,
                            onStart = { hapticClick() },
                            onRelease = { onStopHoldDrive() },
                            modifier = Modifier.size(196.dp),
                        )
                        // Dedicated right-side E-Stop puck in Stick mode
                        Surface(
                            shape = CircleShape,
                            color = c.orange,
                            border = BorderStroke(2.dp, Color(0xFFFFB285)),
                            modifier = Modifier
                                .size(78.dp)
                                .clip(CircleShape)
                                .clickable { hapticStrong(); onStop() }
                                .testTag("emergencyStopButton"),
                        ) {
                            Box(contentAlignment = Alignment.Center) {
                                Text(
                                    text = "STOP",
                                    fontFamily = MonoFamily,
                                    fontWeight = FontWeight.Bold,
                                    fontSize = 13.sp,
                                    color = c.onOrange,
                                )
                            }
                        }
                    }
                }
            }
        }

        // 4. Bottom Quick-Action Dock (Explore | Mic PTT | Volume)
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            DockActionCard(
                title = "Explore",
                value = if (exploreActive) "Active" else "Off",
                highlighted = exploreActive,
                modifier = Modifier.weight(1f).testTag("dockExploreButton"),
                onClick = { hapticClick(); onExplore(!exploreActive) },
            )
            // Press-and-hold Robot Mic PTT
            Surface(
                shape = RoundedCornerShape(14.dp),
                color = if (isListening) c.primaryDim else c.card,
                border = BorderStroke(1.dp, if (isListening) c.primaryStroke else c.hairline),
                modifier = Modifier
                    .weight(1f)
                    .height(54.dp)
                    .semantics {
                        contentDescription = "Hold to talk to robot"
                        stateDescription = if (isListening) "Listening" else "Idle"
                        role = Role.Button
                        onClick(label = if (isListening) "Stop listening" else "Start listening") {
                            if (isListening) currentStopListening() else currentStartListening()
                            true
                        }
                    }
                    .pointerInput(Unit) {
                        detectTapGestures(
                            onPress = {
                                if (currentHapticsEnabled) {
                                    haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                                }
                                currentStartListening()
                                try {
                                    tryAwaitRelease()
                                } finally {
                                    currentStopListening()
                                }
                            }
                        )
                    }
                    .testTag("dockMicPttButton"),
            ) {
                Column(
                    modifier = Modifier.fillMaxSize().padding(horizontal = 12.dp, vertical = 7.dp),
                    verticalArrangement = Arrangement.Center,
                ) {
                    Text("Mic PTT", style = MaterialTheme.typography.labelLarge, color = c.text)
                    Text(
                        text = if (isListening) "Listening..." else "Hold",
                        style = MaterialTheme.typography.labelSmall,
                        color = c.primary,
                    )
                }
            }
            DockActionCard(
                title = "Volume",
                value = "$volumePct%",
                highlighted = false,
                modifier = Modifier.weight(1f).testTag("dockVolumeButton"),
                onClick = { hapticClick(); showVolumeSheet = true },
            )
        }
    }

    // Tune Modal Bottom Sheet (Step Duration, Turn Angle, Obstacle Behavior)
    if (showTuneSheet) {
        ModalBottomSheet(
            onDismissRequest = { showTuneSheet = false },
            sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
            containerColor = c.chrome,
            contentColor = c.text,
        ) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Text("Drive Tuning", style = MaterialTheme.typography.titleLarge, color = c.text)

                Column {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        Text("Step forward/back duration", style = MaterialTheme.typography.bodyMedium, color = c.textMuted)
                        Text(formatNumber(durationSec, 1, " s"), style = MaterialTheme.typography.labelMedium, color = c.primary)
                    }
                    Slider(
                        value = durationSec.toFloat(),
                        onValueChange = { durationSec = ((it * 10f).roundToInt() / 10.0) },
                        valueRange = 0.4f..4.0f,
                        colors = SliderDefaults.colors(thumbColor = c.primary, activeTrackColor = c.primary),
                    )
                }

                Column {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                        Text("Step turn angle", style = MaterialTheme.typography.bodyMedium, color = c.textMuted)
                        Text("${turnAngleDeg.roundToInt()} deg", style = MaterialTheme.typography.labelMedium, color = c.primary)
                    }
                    Slider(
                        value = turnAngleDeg.toFloat(),
                        onValueChange = { turnAngleDeg = (it / 15f).roundToInt() * 15.0 },
                        valueRange = 30f..180f,
                        steps = 9,
                        colors = SliderDefaults.colors(thumbColor = c.primary, activeTrackColor = c.primary),
                    )
                }

                val currentBehavior = motor?.obstacleBehavior?.ifBlank { "backup_and_turn" } ?: "backup_and_turn"
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("OBSTACLE AVOIDANCE", style = MaterialTheme.typography.labelSmall, color = c.textMuted)
                    SegmentedControl(
                        options = listOf(
                            "stop_only" to "Stop",
                            "backup" to "Back up",
                            "backup_and_turn" to "Back & turn",
                        ),
                        selected = currentBehavior,
                        onSelect = { hapticClick(); onObstacleBehavior(it) },
                    )
                }
                Spacer(Modifier.height(16.dp))
            }
        }
    }

    // Volume Modal Bottom Sheet
    if (showVolumeSheet) {
        var sliderVal by remember(volumePct) { mutableFloatStateOf(volumePct.toFloat()) }
        ModalBottomSheet(
            onDismissRequest = { showVolumeSheet = false },
            sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
            containerColor = c.chrome,
            contentColor = c.text,
        ) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                    Text("Speaker Volume", style = MaterialTheme.typography.titleLarge, color = c.text)
                    Text("${sliderVal.roundToInt()}%", style = MaterialTheme.typography.titleMedium, fontFamily = MonoFamily, color = c.primary)
                }
                Slider(
                    value = sliderVal,
                    onValueChange = { sliderVal = it },
                    onValueChangeFinished = { onSetVolume(sliderVal.roundToInt()) },
                    valueRange = 0f..100f,
                    colors = SliderDefaults.colors(thumbColor = c.primary, activeTrackColor = c.primary),
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    listOf(0 to "Mute", 35 to "35%", 65 to "65%", 90 to "90%").forEach { (pct, lbl) ->
                        Surface(
                            shape = RoundedCornerShape(10.dp),
                            color = if (abs(sliderVal.roundToInt() - pct) <= 4) c.primary else c.cardElevated,
                            modifier = Modifier
                                .weight(1f)
                                .height(38.dp)
                                .clip(RoundedCornerShape(10.dp))
                                .clickable {
                                    hapticClick()
                                    sliderVal = pct.toFloat()
                                    onSetVolume(pct)
                                },
                        ) {
                            Box(contentAlignment = Alignment.Center) {
                                Text(
                                    text = lbl,
                                    style = MaterialTheme.typography.labelMedium,
                                    color = if (abs(sliderVal.roundToInt() - pct) <= 4) c.onPrimary else c.text,
                                )
                            }
                        }
                    }
                }
                Spacer(Modifier.height(16.dp))
            }
        }
    }
}

@Composable
private fun DriveCameraViewport(
    state: RobotUiState,
    leftCm: Double?,
    rightCm: Double?,
    obsLeft: Boolean,
    obsRight: Boolean,
    speed: Int,
    currentMotion: String,
    activeHold: String?,
    onRetryLiveStream: () -> Unit,
    onToggleLiveView: () -> Unit,
    onSelectQuality: (String) -> Unit,
    onCapture: () -> Unit,
    onOpenLandscape: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val c = ShatroxTheme.colors
    val stream = state.liveStream
    val liveOn = state.preferences.liveViewEnabled
    val qualityLabel = when (state.preferences.streamProfile.lowercase(Locale.US)) {
        "low" -> "LOW"
        "high" -> "HIGH"
        else -> "MED"
    }
    var qualityMenuOpen by remember { mutableStateOf(false) }

    val motionBadge = when (activeHold ?: currentMotion) {
        "move_forward", "moving_forward" -> "FWD · $speed%"
        "move_backward", "moving_backward" -> "REV · $speed%"
        "turn_left", "turning_left" -> "LEFT · $speed%"
        "turn_right", "turning_right" -> "RIGHT · $speed%"
        "exploring" -> "EXPLORING"
        else -> "IDLE · $speed%"
    }

    Box(
        modifier = modifier
            .clip(RoundedCornerShape(18.dp))
            .background(Color(0xFF1A1814))
            .border(1.dp, c.hairline, RoundedCornerShape(18.dp)),
    ) {
        val displayFrame = if (liveOn) stream.frame else state.photo
        val canRetryStream = liveOn && (
            stream.status == LiveStreamStatus.ERROR ||
                stream.status == LiveStreamStatus.PAUSED ||
                stream.status == LiveStreamStatus.IDLE
            )
        val streamStatusMessage = when (stream.status) {
            LiveStreamStatus.CONNECTING -> "Connecting to camera..."
            LiveStreamStatus.PAUSED -> stream.error ?: "Camera paused while the robot uses it."
            LiveStreamStatus.ERROR -> stream.error ?: "Live view unavailable."
            LiveStreamStatus.IDLE -> "Starting live view..."
            LiveStreamStatus.STREAMING -> "Waiting for first frame..."
        }
        if (displayFrame != null) {
            Image(
                bitmap = displayFrame,
                contentDescription = "Robot camera feed",
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
            if (!liveOn) {
                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .background(Color.Black.copy(alpha = 0.45f))
                        .clickable { onToggleLiveView() },
                    contentAlignment = Alignment.Center,
                ) {
                    Surface(
                        shape = RoundedCornerShape(14.dp),
                        color = Color(0xD90E0D0A),
                        border = BorderStroke(1.dp, Color(0xFF3A352C)),
                    ) {
                        Text(
                            text = "Tap to start Live View",
                            style = MaterialTheme.typography.labelLarge,
                            color = Color(0xFFF4EFE6),
                            modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp),
                        )
                    }
                }
            } else if (stream.status != LiveStreamStatus.STREAMING) {
                Box(
                    modifier = Modifier
                        .fillMaxSize()
                        .background(Color.Black.copy(alpha = 0.42f))
                        .clickable(enabled = canRetryStream) { onRetryLiveStream() },
                    contentAlignment = Alignment.Center,
                ) {
                    Surface(
                        shape = RoundedCornerShape(14.dp),
                        color = Color(0xD90E0D0A),
                        border = BorderStroke(1.dp, Color(0xFF3A352C)),
                    ) {
                        Text(
                            text = if (canRetryStream) "$streamStatusMessage Tap to retry." else streamStatusMessage,
                            style = MaterialTheme.typography.bodySmall,
                            color = Color(0xFFF4EFE6),
                            textAlign = TextAlign.Center,
                            modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp),
                        )
                    }
                }
            }
        } else {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .clickable(enabled = !liveOn || canRetryStream) {
                        if (!liveOn) onToggleLiveView() else onRetryLiveStream()
                    },
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    text = when {
                        liveOn -> if (canRetryStream) "$streamStatusMessage Tap to retry." else streamStatusMessage
                        else -> "Live camera off · Tap to start"
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = Color(0xFF9C9486),
                    textAlign = TextAlign.Center,
                    modifier = Modifier.padding(20.dp),
                )
            }
        }

        // Top-left LIVE / Quality pill + dropdown
        Box(
            modifier = Modifier
                .align(Alignment.TopStart)
                .padding(10.dp),
        ) {
            Surface(
                shape = RoundedCornerShape(14.dp),
                color = Color(0xD90E0D0A),
                border = BorderStroke(1.dp, Color(0xFF3A352C)),
                modifier = Modifier
                    .clip(RoundedCornerShape(14.dp))
                    .clickable {
                        when {
                            !liveOn -> onToggleLiveView()
                            canRetryStream -> onRetryLiveStream()
                            else -> qualityMenuOpen = true
                        }
                    }
                    .testTag("liveViewSwitch"),
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Box(
                        modifier = Modifier
                            .size(8.dp)
                            .clip(CircleShape)
                            .background(
                                when {
                                    liveOn && stream.status == LiveStreamStatus.STREAMING -> Color(0xFF4CC38A)
                                    liveOn && stream.status == LiveStreamStatus.CONNECTING -> TactileAmber
                                    liveOn && (stream.status == LiveStreamStatus.ERROR ||
                                        stream.status == LiveStreamStatus.PAUSED) -> SignalOrange
                                    else -> Color(0xFF6B6458)
                                }
                            )
                    )
                    Text(
                        text = when {
                            !liveOn -> "LIVE OFF · START"
                            stream.status == LiveStreamStatus.STREAMING -> "LIVE · $qualityLabel ▾"
                            stream.status == LiveStreamStatus.CONNECTING -> "CONNECTING · $qualityLabel ▾"
                            stream.status == LiveStreamStatus.PAUSED -> "PAUSED · $qualityLabel ▾"
                            stream.status == LiveStreamStatus.ERROR -> "ERROR · RETRY"
                            else -> "IDLE · $qualityLabel ▾"
                        },
                        style = MaterialTheme.typography.labelSmall,
                        color = Color(0xFFF4EFE6),
                    )
                }
            }
            DropdownMenu(
                expanded = qualityMenuOpen,
                onDismissRequest = { qualityMenuOpen = false },
                containerColor = c.card,
            ) {
                listOf("low" to "Low (fast)", "medium" to "Medium", "high" to "High").forEach { (q, lbl) ->
                    DropdownMenuItem(
                        text = {
                            Text(
                                lbl,
                                color = if (state.preferences.streamProfile == q) c.primary else c.text,
                                fontWeight = if (state.preferences.streamProfile == q) FontWeight.Bold else FontWeight.Normal,
                            )
                        },
                        onClick = {
                            qualityMenuOpen = false
                            onSelectQuality(q)
                        },
                    )
                }
                DropdownMenuItem(
                    text = { Text("Pause live view", color = c.orange) },
                    onClick = {
                        qualityMenuOpen = false
                        onToggleLiveView()
                    },
                )
            }
        }

        // Top-right Capture & Landscape FPV circular buttons (48 dp touch targets)
        Row(
            modifier = Modifier
                .align(Alignment.TopEnd)
                .padding(4.dp),
            horizontalArrangement = Arrangement.spacedBy(2.dp),
        ) {
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier
                    .size(48.dp)
                    .clip(CircleShape)
                    .clickable(role = Role.Button) { onCapture() }
                    .testTag("driveCaptureButton"),
            ) {
                Surface(
                    shape = CircleShape,
                    color = Color(0xD90E0D0A),
                    border = BorderStroke(1.dp, Color(0xFF3A352C)),
                    modifier = Modifier.size(36.dp),
                ) {
                    Box(contentAlignment = Alignment.Center) {
                        Icon(
                            painter = painterResource(R.drawable.ic_shatrox_camera),
                            contentDescription = "Capture photo",
                            tint = Color(0xFFF4EFE6),
                            modifier = Modifier.size(18.dp),
                        )
                    }
                }
            }
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier
                    .size(48.dp)
                    .clip(CircleShape)
                    .clickable(role = Role.Button) { onOpenLandscape() }
                    .testTag("driveLandscapeButton"),
            ) {
                Surface(
                    shape = CircleShape,
                    color = Color(0xD90E0D0A),
                    border = BorderStroke(1.dp, Color(0xFF3A352C)),
                    modifier = Modifier.size(36.dp),
                ) {
                    Box(contentAlignment = Alignment.Center) {
                        Icon(
                            painter = painterResource(R.drawable.ic_shatrox_fullscreen),
                            contentDescription = "Fullscreen FPV mode",
                            tint = Color(0xFFF4EFE6),
                            modifier = Modifier.size(17.dp),
                        )
                    }
                }
            }
        }

        // Bottom floating Sonar L + Motion Status + Sonar R HUD
        Row(
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .fillMaxWidth()
                .padding(horizontal = 10.dp, vertical = 10.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.Bottom,
        ) {
            SonarHudBadge(label = "SONAR L", cm = leftCm, obstacle = obsLeft)
            Surface(
                shape = RoundedCornerShape(12.dp),
                color = Color(0xD90E0D0A),
                border = BorderStroke(1.dp, TactileAmber.copy(alpha = 0.8f)),
            ) {
                Text(
                    text = motionBadge,
                    style = MaterialTheme.typography.labelSmall,
                    color = TactileAmber,
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 5.dp),
                )
            }
            SonarHudBadge(label = "SONAR R", cm = rightCm, obstacle = obsRight)
        }
    }
}

@Composable
private fun SonarHudBadge(label: String, cm: Double?, obstacle: Boolean) {
    val danger = obstacle || (cm != null && cm < 20.0)
    val warn = !danger && cm != null && cm < 50.0
    val accent = when {
        danger -> SignalOrange
        warn -> TactileAmber
        else -> Color(0xFF4CC38A)
    }
    Surface(
        shape = RoundedCornerShape(11.dp),
        color = if (danger) Color(0xE6331A0D) else Color(0xD90E0D0A),
        border = BorderStroke(1.2.dp, accent),
    ) {
        Column(modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp)) {
            Text(
                text = label,
                fontFamily = MonoFamily,
                fontSize = 8.5.sp,
                lineHeight = 10.sp,
                color = if (danger) AmberBright else Color(0xFF9C9486),
            )
            Text(
                text = if (cm == null) "n/a" else formatDistance(cm) + if (danger) " !" else "",
                fontFamily = MonoFamily,
                fontSize = 11.5.sp,
                lineHeight = 14.sp,
                color = accent,
            )
        }
    }
}

@Composable
private fun TactileDPad(
    driveMode: DriveMode,
    activeHoldDirection: String?,
    onPressDirection: (String) -> Unit,
    onReleaseDirection: () -> Unit,
    onStop: () -> Unit,
) {
    val c = ShatroxTheme.colors
    Box(
        modifier = Modifier.size(236.dp),
        contentAlignment = Alignment.Center,
    ) {
        // Recessed circular steering track
        Box(
            modifier = Modifier
                .fillMaxSize()
                .clip(CircleShape)
                .background(c.chrome)
                .border(1.5.dp, c.hairline, CircleShape),
        )

        // UP (Forward)
        DPadDirectionButton(
            action = "move_forward",
            glyph = "▲",
            description = "Drive forward",
            active = activeHoldDirection == "move_forward",
            driveMode = driveMode,
            onPress = onPressDirection,
            onRelease = onReleaseDirection,
            modifier = Modifier
                .align(Alignment.TopCenter)
                .padding(top = 10.dp)
                .size(width = 82.dp, height = 64.dp)
                .testTag("dpadForward"),
        )

        // DOWN (Backward)
        DPadDirectionButton(
            action = "move_backward",
            glyph = "▼",
            description = "Drive backward",
            active = activeHoldDirection == "move_backward",
            driveMode = driveMode,
            onPress = onPressDirection,
            onRelease = onReleaseDirection,
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .padding(bottom = 10.dp)
                .size(width = 82.dp, height = 64.dp)
                .testTag("dpadBackward"),
        )

        // LEFT
        DPadDirectionButton(
            action = "turn_left",
            glyph = "◀",
            description = "Turn left",
            active = activeHoldDirection == "turn_left",
            driveMode = driveMode,
            onPress = onPressDirection,
            onRelease = onReleaseDirection,
            modifier = Modifier
                .align(Alignment.CenterStart)
                .padding(start = 10.dp)
                .size(width = 64.dp, height = 74.dp)
                .testTag("dpadLeft"),
        )

        // RIGHT
        DPadDirectionButton(
            action = "turn_right",
            glyph = "▶",
            description = "Turn right",
            active = activeHoldDirection == "turn_right",
            driveMode = driveMode,
            onPress = onPressDirection,
            onRelease = onReleaseDirection,
            modifier = Modifier
                .align(Alignment.CenterEnd)
                .padding(end = 10.dp)
                .size(width = 64.dp, height = 74.dp)
                .testTag("dpadRight"),
        )

        // Center Signal-Orange STOP puck
        Surface(
            shape = CircleShape,
            color = c.orange,
            border = BorderStroke(2.dp, Color(0xFFFFB285)),
            modifier = Modifier
                .size(72.dp)
                .clip(CircleShape)
                .clickable { onStop() }
                .testTag("emergencyStopButton"),
        ) {
            Box(contentAlignment = Alignment.Center) {
                Text(
                    text = "STOP",
                    fontFamily = MonoFamily,
                    fontWeight = FontWeight.Bold,
                    fontSize = 13.sp,
                    color = c.onOrange,
                )
            }
        }
    }
}

@Composable
private fun DPadDirectionButton(
    action: String,
    glyph: String,
    description: String,
    active: Boolean,
    driveMode: DriveMode,
    onPress: (String) -> Unit,
    onRelease: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val c = ShatroxTheme.colors
    var pressed by remember { mutableStateOf(false) }
    val currentOnPress by rememberUpdatedState(onPress)
    val currentOnRelease by rememberUpdatedState(onRelease)
    val lit = active || pressed
    Surface(
        shape = RoundedCornerShape(16.dp),
        color = if (lit) c.primary else c.cardElevated,
        border = BorderStroke(1.2.dp, if (lit) c.amberBright else c.hairline),
        modifier = modifier
            .semantics {
                contentDescription = description
                stateDescription = if (lit) "Active" else if (driveMode == DriveMode.HOLD) "Hold to drive" else "Step move"
                role = Role.Button
                onClick(label = description) {
                    currentOnPress(action)
                    if (driveMode == DriveMode.HOLD) {
                        currentOnRelease()
                    }
                    true
                }
            }
            .pointerInput(driveMode, action) {
                detectTapGestures(
                    onPress = {
                        pressed = true
                        currentOnPress(action)
                        try {
                            tryAwaitRelease()
                        } finally {
                            pressed = false
                            currentOnRelease()
                        }
                    }
                )
            },
    ) {
        Box(contentAlignment = Alignment.Center) {
            Text(
                text = glyph,
                fontSize = 20.sp,
                color = if (lit) c.onPrimary else c.text,
            )
        }
    }
}

@Composable
private fun VirtualAnalogStick(
    maxSpeed: Int,
    onTwistVector: (linear: Double, angular: Double) -> Unit,
    onStart: () -> Unit,
    onRelease: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val c = ShatroxTheme.colors
    var thumbOffset by remember { mutableStateOf(Offset.Zero) }
    var active by remember { mutableStateOf(false) }
    val currentMaxSpeed by rememberUpdatedState(maxSpeed)
    val currentOnTwistVector by rememberUpdatedState(onTwistVector)
    val currentOnStart by rememberUpdatedState(onStart)
    val currentOnRelease by rememberUpdatedState(onRelease)

    Box(
        modifier = modifier
            .semantics {
                contentDescription = "Analog drive stick. Drag to drive, release to stop."
            }
            .pointerInput(Unit) {
                var driving = false
                fun stopIfNeeded() {
                    if (driving) {
                        driving = false
                        currentOnRelease()
                    }
                }
                try {
                    detectDragGestures(
                        onDragStart = {
                            active = true
                            driving = false
                            currentOnStart()
                        },
                        onDragEnd = {
                            active = false
                            thumbOffset = Offset.Zero
                            stopIfNeeded()
                        },
                        onDragCancel = {
                            active = false
                            thumbOffset = Offset.Zero
                            stopIfNeeded()
                        },
                        onDrag = { change, dragAmount ->
                            change.consume()
                            val maxR = size.width * 0.34f
                            if (maxR <= 0f) return@detectDragGestures
                            val raw = thumbOffset + dragAmount
                            val dist = hypot(raw.x, raw.y)
                            val clamped = if (dist > maxR && dist > 0f) {
                                Offset(raw.x / dist * maxR, raw.y / dist * maxR)
                            } else {
                                raw
                            }
                            thumbOffset = clamped
                            val normMag = (hypot(clamped.x, clamped.y) / maxR).coerceIn(0f, 1f)
                            if (normMag < 0.20f) {
                                stopIfNeeded()
                            } else {
                                val speedScale = (currentMaxSpeed.coerceIn(40, 100) / 100.0)
                                // ROS CCW convention: up (-y) = +linear, left (-x) = +angular
                                val linear = ((-clamped.y / maxR).toDouble() * speedScale).coerceIn(-1.0, 1.0)
                                val angular = ((-clamped.x / maxR).toDouble() * speedScale).coerceIn(-1.0, 1.0)
                                driving = true
                                currentOnTwistVector(linear, angular)
                            }
                        },
                    )
                } finally {
                    active = false
                    thumbOffset = Offset.Zero
                    stopIfNeeded()
                }
            },
    ) {
        Canvas(modifier = Modifier.fillMaxSize()) {
            val center = Offset(size.width * 0.5f, size.height * 0.5f)
            val outerR = size.minDimension * 0.48f
            val innerR = outerR * 0.58f
            val puckR = outerR * 0.32f

            // Base arena circle
            drawCircle(
                color = Color(0xB80E0D0A),
                radius = outerR,
                center = center,
            )
            drawCircle(
                color = if (active) TactileAmber else c.primaryStroke,
                radius = outerR,
                center = center,
                style = Stroke(width = 2.dp.toPx()),
            )
            drawCircle(
                color = Color(0xFF3A352C),
                radius = innerR,
                center = center,
                style = Stroke(width = 1.2.dp.toPx()),
            )

            // Cardinal axis ticks
            val tickIn = outerR * 0.72f
            val tickOut = outerR * 0.86f
            val tickColor = Color(0xFF9C9486)
            drawLine(tickColor, Offset(center.x, center.y - tickOut), Offset(center.x, center.y - tickIn), 2.dp.toPx(), StrokeCap.Round)
            drawLine(tickColor, Offset(center.x, center.y + tickIn), Offset(center.x, center.y + tickOut), 2.dp.toPx(), StrokeCap.Round)
            drawLine(tickColor, Offset(center.x - tickOut, center.y), Offset(center.x - tickIn, center.y), 2.dp.toPx(), StrokeCap.Round)
            drawLine(tickColor, Offset(center.x + tickIn, center.y), Offset(center.x + tickOut, center.y), 2.dp.toPx(), StrokeCap.Round)

            // Glowing thumb puck
            val puckCenter = center + thumbOffset
            drawCircle(
                brush = Brush.radialGradient(
                    colors = listOf(TactileAmber.copy(alpha = if (active) 0.42f else 0.22f), Color.Transparent),
                    center = puckCenter,
                    radius = puckR * 1.6f,
                ),
                radius = puckR * 1.6f,
                center = puckCenter,
            )
            drawCircle(color = TactileAmber, radius = puckR, center = puckCenter)
            drawCircle(color = AmberBright, radius = puckR, center = puckCenter, style = Stroke(width = 2.dp.toPx()))
            drawCircle(color = WarmInk.copy(alpha = 0.28f), radius = puckR * 0.34f, center = puckCenter)
        }
    }
}

@Composable
private fun DockActionCard(
    title: String,
    value: String,
    highlighted: Boolean,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    val c = ShatroxTheme.colors
    Surface(
        shape = RoundedCornerShape(14.dp),
        color = if (highlighted) c.primaryDim else c.card,
        border = BorderStroke(1.dp, if (highlighted) c.primaryStroke else c.hairline),
        modifier = modifier
            .height(54.dp)
            .clip(RoundedCornerShape(14.dp))
            .clickable { onClick() },
    ) {
        Column(
            modifier = Modifier.fillMaxSize().padding(horizontal = 12.dp, vertical = 7.dp),
            verticalArrangement = Arrangement.Center,
        ) {
            Text(title, style = MaterialTheme.typography.labelLarge, color = c.text)
            Text(
                text = value,
                style = MaterialTheme.typography.labelSmall,
                color = if (highlighted) c.primary else c.textMuted,
            )
        }
    }
}

@Composable
private fun LandscapeFpvCockpit(
    state: RobotUiState,
    speed: Int,
    leftCm: Double?,
    rightCm: Double?,
    obsLeft: Boolean,
    obsRight: Boolean,
    exploreActive: Boolean,
    cpuTemp: Double?,
    isListening: Boolean,
    onExit: () -> Unit,
    onRetryLiveStream: () -> Unit,
    onToggleStream: () -> Unit,
    onSetStreamProfile: (String) -> Unit,
    onStartHoldDrive: (action: String, speed: Int) -> Unit,
    onUpdateHoldDrive: (action: String, speed: Int) -> Unit,
    onUpdateTwistDrive: (linear: Double, angular: Double) -> Unit = { _, _ -> },
    onStopHoldDrive: () -> Unit,
    onStop: () -> Unit,
    onCapture: () -> Unit,
    onExplore: () -> Unit,
    onStartListening: () -> Unit,
    onStopListening: () -> Unit,
) {
    val context = LocalContext.current
    val view = LocalView.current
    val stream = state.liveStream
    val liveOn = state.preferences.liveViewEnabled
    val frame = if (liveOn) stream.frame else state.photo
    val canRetryStream = liveOn && (
        stream.status == LiveStreamStatus.ERROR ||
            stream.status == LiveStreamStatus.PAUSED ||
            stream.status == LiveStreamStatus.IDLE
        )
    val statusMessage = when {
        !liveOn -> "Live view off · Tap to start"
        stream.status == LiveStreamStatus.CONNECTING -> "Connecting to camera..."
        stream.status == LiveStreamStatus.PAUSED -> stream.error ?: "Camera paused while the robot uses it."
        stream.status == LiveStreamStatus.ERROR -> stream.error ?: "Live view unavailable."
        stream.status == LiveStreamStatus.IDLE -> "Starting live view..."
        frame == null -> "Waiting for first frame..."
        else -> ""
    }
    val currentStartListening by rememberUpdatedState(onStartListening)
    val currentStopListening by rememberUpdatedState(onStopListening)

    // FPV is always a dark cockpit; keep system bar icons light and restore on exit.
    DisposableEffect(Unit) {
        val window = context.findActivity()?.window
        val controller = window?.let { WindowCompat.getInsetsController(it, view) }
        val previousStatus = controller?.isAppearanceLightStatusBars
        val previousNav = controller?.isAppearanceLightNavigationBars
        controller?.isAppearanceLightStatusBars = false
        controller?.isAppearanceLightNavigationBars = false
        onDispose {
            if (controller != null) {
                controller.isAppearanceLightStatusBars = previousStatus ?: false
                controller.isAppearanceLightNavigationBars = previousNav ?: false
            }
        }
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black),
    ) {
        if (frame != null) {
            Image(
                bitmap = frame,
                contentDescription = "Landscape FPV camera",
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
        }

        // Smooth horizontal edge gradient scrims matching FigCraft 09-drive-landscape-dark
        Box(
            modifier = Modifier
                .align(Alignment.CenterStart)
                .fillMaxHeight()
                .width(240.dp)
                .background(
                    Brush.horizontalGradient(
                        listOf(Color(0xD90E0D0A), Color(0x800E0D0A), Color.Transparent)
                    )
                )
        )
        Box(
            modifier = Modifier
                .align(Alignment.CenterEnd)
                .fillMaxHeight()
                .width(240.dp)
                .background(
                    Brush.horizontalGradient(
                        listOf(Color.Transparent, Color(0x800E0D0A), Color(0xD90E0D0A))
                    )
                )
        )
        // Top scrim keeps status icons and HUD legible over bright camera frames.
        Box(
            modifier = Modifier
                .align(Alignment.TopCenter)
                .fillMaxWidth()
                .height(96.dp)
                .background(
                    Brush.verticalGradient(
                        listOf(Color(0xCC0E0D0A), Color.Transparent)
                    )
                )
        )

        if (statusMessage.isNotEmpty()) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .background(Color.Black.copy(alpha = if (frame == null) 0f else 0.35f))
                    .clickable(enabled = !liveOn || canRetryStream) {
                        if (!liveOn) onToggleStream() else onRetryLiveStream()
                    },
                contentAlignment = Alignment.Center,
            ) {
                Surface(
                    shape = RoundedCornerShape(14.dp),
                    color = Color(0xE00E0D0A),
                    border = BorderStroke(1.dp, Color(0xFF3A352C)),
                ) {
                    Text(
                        text = when {
                            !liveOn -> statusMessage
                            canRetryStream -> "$statusMessage Tap to retry."
                            else -> statusMessage
                        },
                        style = MaterialTheme.typography.bodySmall,
                        color = Color(0xFFF4EFE6),
                        textAlign = TextAlign.Center,
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp),
                    )
                }
            }
        }

        // Top floating HUD strip (safe from status bar, cutout, and gesture edges)
        Row(
            modifier = Modifier
                .align(Alignment.TopCenter)
                .fillMaxWidth()
                .windowInsetsPadding(
                    WindowInsets.safeDrawing.only(
                        WindowInsetsSides.Top + WindowInsetsSides.Horizontal
                    )
                )
                .padding(horizontal = 18.dp, vertical = 14.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Surface(
                    shape = RoundedCornerShape(17.dp),
                    color = Color(0xD90E0D0A),
                    border = BorderStroke(1.dp, Color(0xFF3A352C)),
                    modifier = Modifier.clip(RoundedCornerShape(17.dp)).clickable { onExit() },
                ) {
                    Text(
                        text = "◂ Exit",
                        style = MaterialTheme.typography.labelLarge,
                        color = Color(0xFFF4EFE6),
                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp),
                    )
                }
                Surface(
                    shape = RoundedCornerShape(17.dp),
                    color = Color(0xD90E0D0A),
                    border = BorderStroke(1.dp, Color(0xFF3A352C)),
                    modifier = Modifier
                        .clip(RoundedCornerShape(17.dp))
                        .clickable {
                            when {
                                !liveOn -> onToggleStream()
                                canRetryStream -> onRetryLiveStream()
                                else -> onToggleStream()
                            }
                        },
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        val liveDotColor = when {
                            !liveOn -> Color(0xFF6B6458)
                            stream.status == LiveStreamStatus.STREAMING -> Color(0xFF4CC38A)
                            stream.status == LiveStreamStatus.ERROR ||
                                stream.status == LiveStreamStatus.PAUSED -> SignalOrange
                            else -> TactileAmber
                        }
                        Box(
                            modifier = Modifier
                                .size(8.dp)
                                .clip(CircleShape)
                                .background(liveDotColor)
                        )
                        Text(
                            text = when {
                                !liveOn -> "LIVE OFF"
                                stream.status == LiveStreamStatus.STREAMING ->
                                    "LIVE · ${state.preferences.streamProfile.uppercase(Locale.US)}"
                                stream.status == LiveStreamStatus.CONNECTING -> "CONNECTING"
                                stream.status == LiveStreamStatus.PAUSED -> "PAUSED"
                                stream.status == LiveStreamStatus.ERROR -> "STREAM ERROR"
                                else -> "IDLE"
                            },
                            style = MaterialTheme.typography.labelSmall,
                            color = Color(0xFFF4EFE6),
                        )
                    }
                }
            }

            // Center dual-sonar telemetry pill
            Surface(
                shape = RoundedCornerShape(19.dp),
                color = Color(0xE00E0D0A),
                border = BorderStroke(1.dp, Color(0xFF3A352C)),
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                    horizontalArrangement = Arrangement.spacedBy(16.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = "L ${formatDistance(leftCm)}",
                        style = MaterialTheme.typography.labelMedium,
                        color = if (obsLeft) SignalOrange else Color(0xFF4CC38A),
                    )
                    Text(
                        text = "${if (obsLeft || obsRight) "OBSTACLE" else "CLEAR"} · $speed%",
                        style = MaterialTheme.typography.labelSmall,
                        color = if (obsLeft || obsRight) SignalOrange else TactileAmber,
                    )
                    Text(
                        text = "R ${formatDistance(rightCm)}",
                        style = MaterialTheme.typography.labelMedium,
                        color = if (obsRight) SignalOrange else Color(0xFF4CC38A),
                    )
                }
            }

            Surface(
                shape = RoundedCornerShape(17.dp),
                color = Color(0xD90E0D0A),
                border = BorderStroke(1.dp, Color(0xFF3A352C)),
            ) {
                Text(
                    text = "HOLD · ${formatTemp(cpuTemp)}",
                    style = MaterialTheme.typography.labelSmall,
                    color = Color(0xFFF4EFE6),
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp),
                )
            }
        }

        // Left thumb zone: Analog Joystick
        Column(
            modifier = Modifier
                .align(Alignment.BottomStart)
                .windowInsetsPadding(
                    WindowInsets.safeDrawing.only(
                        WindowInsetsSides.Bottom + WindowInsetsSides.Horizontal
                    )
                )
                .padding(start = 26.dp, bottom = 18.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            VirtualAnalogStick(
                maxSpeed = speed,
                onTwistVector = onUpdateTwistDrive,
                onStart = {},
                onRelease = onStopHoldDrive,
                modifier = Modifier.size(184.dp),
            )
            Spacer(Modifier.height(6.dp))
            Text(
                text = "ANALOG STICK  ·  AUTO-STOP",
                style = MaterialTheme.typography.labelSmall,
                color = Color(0xFFC7BFAF),
            )
        }

        // Right thumb zone: E-STOP + circular HUD actions
        Box(
            modifier = Modifier
                .align(Alignment.BottomEnd)
                .windowInsetsPadding(
                    WindowInsets.safeDrawing.only(
                        WindowInsetsSides.Bottom + WindowInsetsSides.Horizontal
                    )
                )
                .padding(end = 26.dp, bottom = 22.dp)
                .size(width = 200.dp, height = 220.dp),
        ) {
            // EXPL above E-STOP
            FpvCircleAction(
                label = if (exploreActive) "STOP\nEXPL" else "EXPL",
                highlighted = exploreActive,
                onClick = onExplore,
                modifier = Modifier.align(Alignment.TopEnd).padding(end = 18.dp),
            )
            // CAM upper-left of E-STOP
            FpvCircleAction(
                label = "CAM",
                highlighted = false,
                onClick = onCapture,
                modifier = Modifier.align(Alignment.CenterStart).padding(bottom = 36.dp),
            )
            // MIC lower-left of E-STOP (press-and-hold PTT)
            Surface(
                shape = CircleShape,
                color = if (isListening) Color(0xE02D2410) else Color(0xE0171511),
                border = BorderStroke(1.5.dp, if (isListening) TactileAmber else Color(0xFF3A352C)),
                modifier = Modifier
                    .align(Alignment.BottomStart)
                    .padding(bottom = 8.dp)
                    .size(58.dp)
                    .semantics {
                        contentDescription = "Hold to talk to robot"
                        stateDescription = if (isListening) "Listening" else "Idle"
                        role = Role.Button
                        onClick(label = if (isListening) "Stop listening" else "Start listening") {
                            if (isListening) currentStopListening() else currentStartListening()
                            true
                        }
                    }
                    .pointerInput(Unit) {
                        detectTapGestures(
                            onPress = {
                                currentStartListening()
                                try {
                                    tryAwaitRelease()
                                } finally {
                                    currentStopListening()
                                }
                            }
                        )
                    },
            ) {
                Box(contentAlignment = Alignment.Center) {
                    Text("MIC", style = MaterialTheme.typography.labelSmall, color = if (isListening) TactileAmber else Color(0xFFF4EFE6))
                }
            }
            // Big Signal-Orange E-STOP
            Surface(
                shape = CircleShape,
                color = SignalOrange,
                border = BorderStroke(2.5.dp, Color(0xFFFFBA8C)),
                modifier = Modifier
                    .align(Alignment.BottomEnd)
                    .size(98.dp)
                    .clip(CircleShape)
                    .clickable { onStop() }
                    .testTag("emergencyStopButton"),
            ) {
                Column(
                    modifier = Modifier.fillMaxSize(),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.Center,
                ) {
                    Box(
                        modifier = Modifier
                            .size(width = 22.dp, height = 13.dp)
                            .clip(RoundedCornerShape(3.dp))
                            .background(WarmInk)
                    )
                    Spacer(Modifier.height(5.dp))
                    Text(
                        text = "E-STOP",
                        fontFamily = MonoFamily,
                        fontWeight = FontWeight.Bold,
                        fontSize = 13.sp,
                        color = WarmInk,
                    )
                }
            }
        }
    }
}

@Composable
private fun FpvCircleAction(
    label: String,
    highlighted: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Surface(
        shape = CircleShape,
        color = if (highlighted) Color(0xE02D2410) else Color(0xE0171511),
        border = BorderStroke(1.5.dp, if (highlighted) TactileAmber else Color(0xFF3A352C)),
        modifier = modifier
            .size(58.dp)
            .clip(CircleShape)
            .clickable { onClick() },
    ) {
        Box(contentAlignment = Alignment.Center) {
            Text(
                text = label,
                style = MaterialTheme.typography.labelSmall,
                color = if (highlighted) TactileAmber else Color(0xFFF4EFE6),
                textAlign = TextAlign.Center,
            )
        }
    }
}
