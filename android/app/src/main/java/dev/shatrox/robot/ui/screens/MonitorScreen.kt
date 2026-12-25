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
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import dev.shatrox.robot.data.LiveResponse
import dev.shatrox.robot.ui.RobotUiState
import dev.shatrox.robot.ui.components.ConfigRequiredCard
import dev.shatrox.robot.ui.components.EmptyHint
import dev.shatrox.robot.ui.components.ErrorBanner
import dev.shatrox.robot.ui.components.InfoRow
import dev.shatrox.robot.ui.components.Pill
import dev.shatrox.robot.ui.components.SectionCard
import dev.shatrox.robot.ui.components.WarningList
import dev.shatrox.robot.ui.formatAgeSeconds
import dev.shatrox.robot.ui.formatBool
import dev.shatrox.robot.ui.formatDistance
import dev.shatrox.robot.ui.prettyBehavior
import dev.shatrox.robot.ui.prettyMotion
import dev.shatrox.robot.ui.prettyObstacle
import dev.shatrox.robot.ui.prettyState
import java.util.Locale

@Composable
fun MonitorScreen(
    state: RobotUiState,
    onRefresh: () -> Unit,
    onCapture: () -> Unit,
    onRefreshPhoto: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    val scrollState = rememberScrollState()
    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(scrollState)
            .padding(16.dp)
            .testTag("monitorScreen"),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        if (!state.settingsLoaded) {
            Box(modifier = Modifier.fillMaxWidth().padding(32.dp), contentAlignment = Alignment.Center) {
                CircularProgressIndicator()
            }
            return@Column
        }
        if (!state.profile.configured) {
            ConfigRequiredCard(
                message = "Connect this app to your Shatrox robot over the local network. Enter the robot URL and API token in Settings to start monitoring and controlling it.",
                onOpenSettings = onOpenSettings,
            )
            SectionCard(title = "What you can do") {
                Text(
                    text = "Monitor live state, motion, sensors, volume and camera snapshots. Control movement, exploration and speaker volume or send typed assistant commands. Run read-only diagnostics from the robot's Pulse collectors.",
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
            return@Column
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = "Live Monitor",
                    style = MaterialTheme.typography.headlineSmall,
                    fontWeight = FontWeight.Bold,
                )
                Text(
                    text = state.lastUpdated?.let { "Updated ${formatAgeSeconds(it / 1000.0)}" }
                        ?: "Waiting for first update",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            OutlinedButton(
                onClick = onRefresh,
                enabled = !state.liveLoading,
                modifier = Modifier.testTag("refreshLiveButton"),
            ) {
                Text(if (state.liveLoading) "Refreshing..." else "Refresh")
            }
        }

        state.liveError?.let { error ->
            ErrorBanner(error)
        }

        val live = state.live
        if (live == null) {
            SectionCard(title = "Robot status") {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(modifier = Modifier.size(20.dp), strokeWidth = 2.dp)
                    Spacer(Modifier.width(12.dp))
                    Text(
                        text = if (state.liveError == null) "Contacting the robot..." else "Robot state unavailable.",
                        style = MaterialTheme.typography.bodyMedium,
                    )
                }
            }
        } else {
            LiveContent(
                live = live,
                state = state,
                onCapture = onCapture,
                onRefreshPhoto = onRefreshPhoto,
            )
        }
    }
}

@Composable
private fun LiveContent(
    live: LiveResponse,
    state: RobotUiState,
    onCapture: () -> Unit,
    onRefreshPhoto: () -> Unit,
) {
    WarningList(live.warnings)

    SectionCard(
        title = "Robot status",
        trailing = {
            Pill(
                text = prettyState(live.state.state).uppercase(Locale.US),
                color = MaterialTheme.colorScheme.onPrimaryContainer,
                background = MaterialTheme.colorScheme.primaryContainer,
            )
        },
    ) {
        InfoRow("Assistant state", prettyState(live.state.state))
        InfoRow("Motion", prettyMotion(live.motion.action))
        InfoRow(
            "Obstacle",
            prettyObstacle(live.motion.obstacle),
            valueColor = if (live.motion.obstacle != "none") MaterialTheme.colorScheme.error else Color.Unspecified,
        )
        val motorData = live.motor.data
        InfoRow(
            "Motor controller",
            if (live.motor.ok && motorData != null) "Online" else "Unavailable",
            valueColor = if (live.motor.ok) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.error,
        )
        InfoRow("Assistant service", if (live.chatbot.ok) "Online" else "Unavailable")
        InfoRow(
            "Wake word",
            formatBool(live.chatbot.data?.wakeWordEnabled),
        )
        InfoRow("Conversation turns", live.chatbot.data?.conversationLength?.toString() ?: "n/a")
        if (live.state.event.isNotBlank()) {
            InfoRow("Last event", live.state.event)
        }

        if (live.state.question.isNotBlank() || live.state.answer.isNotBlank() || live.state.text.isNotBlank()) {
            Spacer(Modifier.height(10.dp))
            if (live.state.question.isNotBlank()) {
                Text(
                    text = "QUESTION",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.primary,
                )
                Text(
                    text = live.state.question,
                    style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.testTag("liveQuestionText"),
                )
                Spacer(Modifier.height(6.dp))
            }
            if (live.state.answer.isNotBlank()) {
                Text(
                    text = "ANSWER",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.primary,
                )
                Text(
                    text = live.state.answer,
                    style = MaterialTheme.typography.bodyLarge,
                    modifier = Modifier.testTag("liveAnswerText"),
                )
            } else if (live.state.text.isNotBlank() && live.state.question.isBlank()) {
                Text(
                    text = live.state.text,
                    style = MaterialTheme.typography.bodyLarge,
                    modifier = Modifier.testTag("liveAnswerText"),
                )
            }
        }
    }

    SectionCard(title = "Sensors and drive") {
        val motorData = live.motor.data
        if (live.motor.ok && motorData != null) {
            InfoRow("Left distance", formatDistance(motorData.distanceLeftCm))
            InfoRow("Right distance", formatDistance(motorData.distanceRightCm))
            InfoRow("Nearest obstacle", formatDistance(motorData.distanceCm))
            InfoRow(
                "Obstacle detected",
                formatBool(motorData.obstacleDetected),
                valueColor = if (motorData.obstacleDetected) MaterialTheme.colorScheme.error else Color.Unspecified,
            )
            InfoRow(
                "Obstacle sides",
                when {
                    motorData.obstacleLeft && motorData.obstacleRight -> "Left and right"
                    motorData.obstacleLeft -> "Left"
                    motorData.obstacleRight -> "Right"
                    else -> "Clear"
                },
                valueColor = if (motorData.obstacleDetected) MaterialTheme.colorScheme.error else Color.Unspecified,
            )
            InfoRow("Explore mode", if (motorData.exploreMode) "Active" else "Off")
            InfoRow("Obstacle behavior", prettyBehavior(motorData.obstacleBehavior))
            InfoRow("Avoidance active", formatBool(motorData.avoidanceInProgress))
        } else {
            Text(
                text = "Motor controller is unavailable: ${live.motor.message ?: live.motor.error ?: "unknown error"}",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.error,
            )
        }
        Spacer(Modifier.height(6.dp))
        InfoRow("Speaker volume", live.volume.percent?.let { "$it%" } ?: "n/a")
    }

    SectionCard(
        title = "Camera",
        trailing = {
            if (state.photoBusy) {
                CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
            }
        },
    ) {
        val photo = state.photo
        if (photo != null) {
            Image(
                bitmap = photo,
                contentDescription = "Latest robot camera snapshot",
                contentScale = ContentScale.Crop,
                modifier = Modifier
                    .fillMaxWidth()
                    .aspectRatio(4f / 3f)
                    .clip(RoundedCornerShape(10.dp))
                    .testTag("cameraSnapshot"),
            )
        } else {
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .aspectRatio(4f / 3f)
                    .clip(RoundedCornerShape(10.dp))
                    .background(MaterialTheme.colorScheme.surface),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    text = if (state.photoBusy) "Loading camera snapshot..." else "No camera snapshot yet",
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        Spacer(Modifier.height(8.dp))
        val camera = live.camera
        if (camera.available) {
            val sizeKb = camera.size?.let { String.format(Locale.US, "%.1f KB", it / 1024.0) } ?: "n/a"
            EmptyHint("Latest frame: $sizeKb, updated ${formatAgeSeconds(camera.mtime)}")
        } else {
            EmptyHint("Capture a frame to see what the robot sees. Capture and VLM description run on the robot.")
        }
        state.photoError?.let { error ->
            Text(
                text = error,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(vertical = 4.dp),
            )
        }
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                onClick = onCapture,
                enabled = !state.photoBusy && !state.actionBusy,
                modifier = Modifier.weight(1f).testTag("captureCameraButton"),
            ) {
                Text("Capture & describe")
            }
            OutlinedButton(
                onClick = onRefreshPhoto,
                enabled = !state.photoBusy,
                modifier = Modifier.testTag("refreshPhotoButton"),
            ) {
                Text("Refresh photo")
            }
        }
    }

}
