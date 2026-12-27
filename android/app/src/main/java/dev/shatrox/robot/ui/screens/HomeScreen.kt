package dev.shatrox.robot.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.shatrox.robot.R
import dev.shatrox.robot.ui.RobotUiState
import dev.shatrox.robot.ui.components.ConfigRequiredCard
import dev.shatrox.robot.ui.components.ErrorBanner
import dev.shatrox.robot.ui.components.FullscreenPhotoDialog
import dev.shatrox.robot.ui.components.MiniRobotFace
import dev.shatrox.robot.ui.components.Pill
import dev.shatrox.robot.ui.components.SonarRadarCanvas
import dev.shatrox.robot.ui.components.TactileCard
import dev.shatrox.robot.ui.components.WarningList
import dev.shatrox.robot.ui.formatAgeSeconds
import dev.shatrox.robot.ui.formatDistance
import dev.shatrox.robot.ui.formatTemp
import dev.shatrox.robot.ui.prettyBehavior
import dev.shatrox.robot.ui.prettyMotion
import dev.shatrox.robot.ui.prettyObstacle
import dev.shatrox.robot.ui.prettyState
import dev.shatrox.robot.ui.theme.MonoFamily
import dev.shatrox.robot.ui.theme.ShatroxTheme
import java.util.Locale

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HomeScreen(
    state: RobotUiState,
    onRefresh: () -> Unit,
    onCapture: () -> Unit,
    onExplore: (Boolean) -> Unit,
    onComeHere: () -> Unit,
    onStartListening: () -> Unit,
    onOpenAssistant: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    val c = ShatroxTheme.colors
    val haptics = LocalHapticFeedback.current
    var showFullscreenPhoto by remember { mutableStateOf(false) }

    fun hapticTap() {
        if (state.preferences.hapticsEnabled) {
            haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
        }
    }

    if (!state.profile.configured) {
        Box(modifier = Modifier.fillMaxSize().padding(16.dp)) {
            ConfigRequiredCard(
                message = "Pair a robot to view live status, sonar, and camera snapshots.",
                onOpenSettings = onOpenSettings,
            )
        }
        return
    }

    val live = state.live
    val online = live != null && state.liveError == null
    val motor = live?.motor?.data
    val rawState = live?.state?.state ?: "unknown"
    val exploreActive = motor?.exploreMode == true
    val obstacleDetected = motor?.obstacleDetected == true || (live?.motion?.obstacle ?: "none") != "none"
    val cpuTemp = state.diagnostics?.data?.vitals?.tempC
    val volumePct = live?.volume?.percent

    val heroHeadline = when (rawState.lowercase(Locale.US)) {
        "wake_listening", "idle" -> "Ready for voice"
        "listening", "follow_up", "wake_detected" -> "Listening now"
        "transcribing", "answering", "thinking_filler" -> "Thinking..."
        "speaking", "happy_speaking" -> "Speaking reply"
        "camera" -> "Looking around"
        "searching", "approaching" -> "Navigating"
        else -> prettyState(rawState)
    }

    PullToRefreshBox(
        isRefreshing = state.liveLoading,
        onRefresh = onRefresh,
        modifier = Modifier.fillMaxSize(),
    ) {
        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            if (state.liveError != null) {
                item { ErrorBanner(state.liveError) }
            }
            if (!live?.warnings.isNullOrEmpty()) {
                item { WarningList(live!!.warnings) }
            }

            // 1. Live Robot Face Hero Card
            item {
                TactileCard(radius = 20.dp, contentPadding = 12.dp) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(14.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        MiniRobotFace(
                            displayState = live?.state,
                            motionState = live?.motion,
                            online = online,
                            modifier = Modifier.size(112.dp),
                        )
                        Column(
                            modifier = Modifier.weight(1f),
                            verticalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            Surface(
                                shape = RoundedCornerShape(12.dp),
                                color = if (online) c.primaryDim else c.orangeDim,
                                border = BorderStroke(1.dp, if (online) c.primaryStroke else c.orange.copy(alpha = 0.6f)),
                            ) {
                                Row(
                                    modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                                ) {
                                    Box(
                                        modifier = Modifier
                                            .size(6.dp)
                                            .clip(CircleShape)
                                            .background(if (online) c.primary else c.orange)
                                    )
                                    Text(
                                        text = if (online) prettyState(rawState).uppercase(Locale.US) else "OFFLINE",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = if (online) c.primary else c.orange,
                                        maxLines = 1,
                                    )
                                }
                            }
                            Text(
                                text = when {
                                    online -> heroHeadline
                                    state.roaming -> "Finding on network..."
                                    else -> "Reconnecting..."
                                },
                                style = MaterialTheme.typography.titleLarge,
                                color = c.text,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Text(
                                text = "Motion: ${prettyMotion(live?.motion?.action ?: "stopped")} · ${prettyObstacle(live?.motion?.obstacle ?: "none")}",
                                style = MaterialTheme.typography.bodySmall,
                                color = c.textMuted,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Surface(
                                    shape = RoundedCornerShape(8.dp),
                                    color = c.cardElevated,
                                ) {
                                    Text(
                                        text = formatTemp(cpuTemp),
                                        style = MaterialTheme.typography.labelSmall,
                                        color = if (cpuTemp != null && cpuTemp >= 75.0) c.orange else c.green,
                                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                                    )
                                }
                                Surface(
                                    shape = RoundedCornerShape(8.dp),
                                    color = c.cardElevated,
                                ) {
                                    Text(
                                        text = "VOL ${volumePct?.let { "$it%" } ?: "n/a"}",
                                        style = MaterialTheme.typography.labelSmall,
                                        color = c.text,
                                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                                    )
                                }
                            }
                        }
                    }
                }
            }

            // 2. Dual-Arc Front Sonar Card
            item {
                TactileCard(radius = 18.dp, contentPadding = 14.dp) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("FRONT SONAR", style = MaterialTheme.typography.labelSmall, color = c.textMuted)
                        Pill(
                            text = if (obstacleDetected) "OBSTACLE" else "ALL CLEAR",
                            color = if (obstacleDetected) c.orange else c.green,
                            background = if (obstacleDetected) c.orangeDim else c.greenDim,
                        )
                    }
                    Spacer(Modifier.height(8.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text("LEFT", style = MaterialTheme.typography.labelSmall, color = c.textMuted)
                            Text(
                                text = formatDistance(motor?.distanceLeftCm),
                                fontFamily = MonoFamily,
                                fontSize = 18.sp,
                                color = if (motor?.obstacleLeft == true) c.orange else c.text,
                            )
                            Spacer(Modifier.height(4.dp))
                            Text(
                                text = "Avoid: ${prettyBehavior(motor?.obstacleBehavior?.ifBlank { "backup_and_turn" } ?: "backup_and_turn")}",
                                style = MaterialTheme.typography.bodySmall,
                                color = c.textMuted,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                        SonarRadarCanvas(
                            leftCm = motor?.distanceLeftCm,
                            rightCm = motor?.distanceRightCm,
                            obstacleLeft = motor?.obstacleLeft == true,
                            obstacleRight = motor?.obstacleRight == true,
                            modifier = Modifier.size(width = 116.dp, height = 74.dp),
                        )
                        Column(
                            modifier = Modifier.weight(1f),
                            horizontalAlignment = Alignment.End,
                        ) {
                            Text("RIGHT", style = MaterialTheme.typography.labelSmall, color = c.textMuted)
                            Text(
                                text = formatDistance(motor?.distanceRightCm),
                                fontFamily = MonoFamily,
                                fontSize = 18.sp,
                                color = if (motor?.obstacleRight == true) c.orange else c.text,
                            )
                            Spacer(Modifier.height(4.dp))
                            Text(
                                text = "Explore: ${if (exploreActive) "On" else "Off"}",
                                style = MaterialTheme.typography.bodySmall,
                                color = if (exploreActive) c.primary else c.textMuted,
                            )
                        }
                    }
                }
            }

            // 3. Quick Actions Rail
            item {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    HomeQuickAction(
                        label = "Capture",
                        iconRes = R.drawable.ic_shatrox_camera,
                        highlighted = true,
                        modifier = Modifier.weight(1f).testTag("homeCaptureAction"),
                        onClick = { hapticTap(); onCapture() },
                    )
                    HomeQuickAction(
                        label = "Explore",
                        iconRes = R.drawable.ic_shatrox_explore,
                        highlighted = exploreActive,
                        modifier = Modifier.weight(1f).testTag("homeExploreAction"),
                        onClick = { hapticTap(); onExplore(!exploreActive) },
                    )
                    HomeQuickAction(
                        label = "Come here",
                        iconRes = R.drawable.ic_shatrox_come_here,
                        highlighted = false,
                        modifier = Modifier.weight(1f).testTag("homeComeHereAction"),
                        onClick = { hapticTap(); onComeHere() },
                    )
                    HomeQuickAction(
                        label = "Listen",
                        iconRes = R.drawable.ic_shatrox_mic,
                        highlighted = false,
                        modifier = Modifier.weight(1f).testTag("homeListenAction"),
                        onClick = { hapticTap(); onStartListening() },
                    )
                }
            }

            // 4. Latest Camera Snapshot Card
            item {
                val cam = live?.camera
                val ageText = if (cam?.available == true) formatAgeSeconds(cam.mtime) else "no photo"
                val kbText = cam?.size?.let { String.format(Locale.US, "%.1f KB", it / 1024.0) } ?: "empty"
                TactileCard(radius = 18.dp, contentPadding = 10.dp) {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .aspectRatio(16f / 9f)
                            .clip(RoundedCornerShape(12.dp))
                            .background(c.cardElevated)
                            .clickable(enabled = state.photo != null) { showFullscreenPhoto = true },
                    ) {
                        if (state.photo != null) {
                            Image(
                                bitmap = state.photo,
                                contentDescription = "Latest robot camera snapshot",
                                contentScale = ContentScale.Crop,
                                modifier = Modifier.fillMaxSize(),
                            )
                        } else {
                            Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                                Text(
                                    text = state.photoError ?: "No snapshot yet",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = c.textMuted,
                                )
                            }
                        }
                        Surface(
                            shape = RoundedCornerShape(11.dp),
                            color = Color(0xE00E0D0A),
                            border = BorderStroke(1.dp, Color(0xFF3A352C)),
                            modifier = Modifier.align(Alignment.TopStart).padding(8.dp),
                        ) {
                            Text(
                                text = "SNAPSHOT · $ageText",
                                style = MaterialTheme.typography.labelSmall,
                                color = Color(0xFFF4EFE6),
                                modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp),
                            )
                        }
                    }
                    Spacer(Modifier.height(10.dp))
                    Row(
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 4.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = "Latest view · $kbText",
                            style = MaterialTheme.typography.bodySmall,
                            color = c.textMuted,
                        )
                        Surface(
                            shape = RoundedCornerShape(14.dp),
                            color = c.primary,
                            modifier = Modifier
                                .clip(RoundedCornerShape(14.dp))
                                .clickable(enabled = !state.photoBusy) { hapticTap(); onCapture() }
                                .testTag("homeCaptureDescribeButton"),
                        ) {
                            Text(
                                text = if (state.photoBusy) "Capturing..." else "Capture & Describe",
                                style = MaterialTheme.typography.bodySmall,
                                fontWeight = FontWeight.Bold,
                                color = c.onPrimary,
                                modifier = Modifier.padding(horizontal = 12.dp, vertical = 7.dp),
                            )
                        }
                    }
                }
            }

            // 5. Last Exchange Card
            item {
                val question = live?.state?.question?.takeIf { it.isNotBlank() }
                    ?: state.assistantMessages.lastOrNull { it.isUser }?.text
                val answer = live?.state?.answer?.takeIf { it.isNotBlank() }
                    ?: state.assistantMessages.lastOrNull { !it.isUser }?.text
                val turns = live?.chatbot?.data?.conversationLength ?: state.assistantMessages.size
                TactileCard(
                    modifier = Modifier
                        .clip(RoundedCornerShape(18.dp))
                        .clickable { onOpenAssistant() },
                    radius = 18.dp,
                    contentPadding = 14.dp,
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text("LAST EXCHANGE", style = MaterialTheme.typography.labelSmall, color = c.textMuted)
                        Text("Assistant ▸", style = MaterialTheme.typography.labelSmall, color = c.primary)
                    }
                    Spacer(Modifier.height(8.dp))
                    if (question == null && answer == null) {
                        Text(
                            text = "No recent exchange yet. Tap to ask Shatrox.",
                            style = MaterialTheme.typography.bodyMedium,
                            color = c.textMuted,
                        )
                    } else {
                        if (question != null) {
                            Text(
                                text = "You: $question",
                                style = MaterialTheme.typography.bodySmall,
                                color = c.textMuted,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis,
                            )
                            Spacer(Modifier.height(4.dp))
                        }
                        if (answer != null) {
                            Text(
                                text = answer,
                                style = MaterialTheme.typography.titleSmall,
                                color = c.text,
                                maxLines = 2,
                                overflow = TextOverflow.Ellipsis,
                            )
                        }
                    }
                    Spacer(Modifier.height(6.dp))
                    Text(
                        text = "$turns turn(s) in memory · Tap to reply",
                        style = MaterialTheme.typography.bodySmall,
                        color = c.textDim,
                    )
                }
            }
        }
    }

    if (showFullscreenPhoto && state.photo != null) {
        FullscreenPhotoDialog(
            bitmap = state.photo,
            title = "Latest Camera View",
            onDismiss = { showFullscreenPhoto = false },
        )
    }
}

@Composable
private fun HomeQuickAction(
    label: String,
    iconRes: Int,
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
            .height(68.dp)
            .clip(RoundedCornerShape(14.dp))
            .clickable { onClick() },
    ) {
        Column(
            modifier = Modifier.fillMaxSize().padding(horizontal = 4.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            Icon(
                painter = painterResource(iconRes),
                contentDescription = label,
                tint = if (highlighted) c.primary else c.text,
                modifier = Modifier.size(21.dp),
            )
            Spacer(Modifier.height(6.dp))
            Text(
                text = label,
                style = MaterialTheme.typography.bodySmall,
                fontWeight = FontWeight.SemiBold,
                color = if (highlighted) c.primary else c.text,
                textAlign = TextAlign.Center,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}
