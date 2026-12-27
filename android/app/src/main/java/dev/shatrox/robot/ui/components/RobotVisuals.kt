package dev.shatrox.robot.ui.components

import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTransformGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import dev.shatrox.robot.data.DisplayState
import dev.shatrox.robot.data.MotionState
import dev.shatrox.robot.ui.theme.AmberBright
import dev.shatrox.robot.ui.theme.ShatroxTheme
import dev.shatrox.robot.ui.theme.SignalOrange
import dev.shatrox.robot.ui.theme.TactileAmber
import dev.shatrox.robot.ui.theme.WarmInk
import java.util.Locale
import kotlin.math.abs

/**
 * Live mini animated robot face mirroring Shatrox's 3.5" QML face state and motion gaze.
 */
@Composable
fun MiniRobotFace(
    displayState: DisplayState?,
    motionState: MotionState?,
    online: Boolean,
    modifier: Modifier = Modifier,
) {
    val c = ShatroxTheme.colors
    val rawState = (displayState?.state ?: if (online) "wake_listening" else "offline").lowercase(Locale.US)
    val rawMotion = (motionState?.action ?: "stopped").lowercase(Locale.US)
    val rawObstacle = (motionState?.obstacle ?: "none").lowercase(Locale.US)

    val transition = rememberInfiniteTransition(label = "robotFace")
    val pulse by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 1600, easing = FastOutSlowInEasing),
            repeatMode = RepeatMode.Reverse,
        ),
        label = "facePulse",
    )
    val blinkCycle by transition.animateFloat(
        initialValue = 0f,
        targetValue = 1f,
        animationSpec = infiniteRepeatable(
            animation = tween(durationMillis = 4200, easing = FastOutSlowInEasing),
            repeatMode = RepeatMode.Restart,
        ),
        label = "faceBlink",
    )

    val isSpeaking = rawState in setOf("speaking", "happy_speaking")
    val isListening = rawState in setOf("listening", "follow_up", "wake_detected")
    val isThinking = rawState in setOf("answering", "transcribing", "thinking_filler", "searching", "approaching")
    val isAlert = rawObstacle != "none" || rawState == "shutdown" || !online
    val eyeColor = when {
        !online -> Color(0xFF6B6458)
        isAlert -> SignalOrange
        isListening -> AmberBright
        else -> TactileAmber
    }

    val blinkFactor = if (blinkCycle > 0.92f && blinkCycle < 0.98f && !isAlert) {
        1f - abs((blinkCycle - 0.95f) / 0.03f)
    } else {
        0f
    }

    val gazeX = when (rawMotion) {
        "turning_left" -> -0.07f
        "turning_right" -> 0.07f
        else -> if (isThinking) (pulse - 0.5f) * 0.09f else 0f
    }
    val gazeY = when (rawMotion) {
        "moving_forward", "exploring" -> -0.04f
        "moving_backward" -> 0.04f
        else -> 0f
    }

    Surface(
        modifier = modifier,
        shape = RoundedCornerShape(16.dp),
        color = WarmInk,
        border = BorderStroke(1.dp, if (isAlert) SignalOrange.copy(alpha = 0.7f) else c.hairline),
    ) {
        Canvas(modifier = Modifier.fillMaxSize()) {
            val w = size.width
            val h = size.height
            val cx = w * 0.5f
            val cy = h * 0.44f

            // Subtle amber/orange ambient halo behind the eyes
            drawCircle(
                brush = Brush.radialGradient(
                    colors = listOf(eyeColor.copy(alpha = 0.22f + pulse * 0.06f), Color.Transparent),
                    center = Offset(cx, cy),
                    radius = w * 0.54f,
                ),
                radius = w * 0.54f,
                center = Offset(cx, cy),
            )

            // Status indicator dot in top-right of mini screen
            drawCircle(
                color = if (online) c.green else c.orange,
                radius = w * 0.034f,
                center = Offset(w * 0.88f, h * 0.12f),
            )

            val eyeW = w * 0.28f
            val baseEyeH = h * (if (isListening) 0.30f else 0.27f)
            val eyeH = (baseEyeH * (1f - blinkFactor * 0.85f)).coerceAtLeast(h * 0.035f)
            val eyeGap = w * 0.09f
            val leftX = cx - eyeGap * 0.5f - eyeW + gazeX * w
            val rightX = cx + eyeGap * 0.5f + gazeX * w
            val eyeY = cy - eyeH * 0.5f + gazeY * h
            val corner = CornerRadius(eyeW * 0.28f, eyeW * 0.28f)

            // Left & right squircle eyes
            drawRoundRect(
                color = eyeColor,
                topLeft = Offset(leftX, eyeY),
                size = Size(eyeW, eyeH),
                cornerRadius = corner,
            )
            drawRoundRect(
                color = eyeColor,
                topLeft = Offset(rightX, eyeY),
                size = Size(eyeW, eyeH),
                cornerRadius = corner,
            )

            // Subtle specular highlight when eyes are open
            if (blinkFactor < 0.4f && online) {
                val hlW = eyeW * 0.52f
                val hlH = eyeH * 0.16f
                val hlY = eyeY + eyeH * 0.16f
                val hlCorner = CornerRadius(hlH * 0.5f, hlH * 0.5f)
                drawRoundRect(
                    color = Color.White.copy(alpha = 0.40f),
                    topLeft = Offset(leftX + (eyeW - hlW) * 0.5f, hlY),
                    size = Size(hlW, hlH),
                    cornerRadius = hlCorner,
                )
                drawRoundRect(
                    color = Color.White.copy(alpha = 0.40f),
                    topLeft = Offset(rightX + (eyeW - hlW) * 0.5f, hlY),
                    size = Size(hlW, hlH),
                    cornerRadius = hlCorner,
                )
            }

            // Expressive mouth arc
            val mouthY = h * 0.74f
            val mouthHalfW = w * 0.14f
            val strokeW = w * 0.032f
            if (isSpeaking) {
                val openH = h * (0.04f + pulse * 0.07f)
                drawRoundRect(
                    color = eyeColor,
                    topLeft = Offset(cx - mouthHalfW * 0.78f, mouthY - openH * 0.5f),
                    size = Size(mouthHalfW * 1.56f, openH),
                    cornerRadius = CornerRadius(openH * 0.5f, openH * 0.5f),
                )
            } else {
                val bend = when {
                    isAlert -> -h * 0.055f
                    isThinking -> 0f
                    else -> h * 0.075f
                }
                val mouthPath = Path().apply {
                    moveTo(cx - mouthHalfW, mouthY)
                    quadraticTo(cx, mouthY + bend, cx + mouthHalfW, mouthY)
                }
                drawPath(
                    path = mouthPath,
                    color = eyeColor,
                    style = Stroke(width = strokeW, cap = StrokeCap.Round),
                )
            }
        }
    }
}

/**
 * Dual-arc front ultrasonic sonar radar (Left + Right sensors + 20 cm threshold + mini rover).
 */
@Composable
fun SonarRadarCanvas(
    leftCm: Double?,
    rightCm: Double?,
    obstacleLeft: Boolean,
    obstacleRight: Boolean,
    modifier: Modifier = Modifier,
) {
    val c = ShatroxTheme.colors
    Canvas(modifier = modifier) {
        val w = size.width
        val h = size.height
        val cx = w * 0.5f
        val cy = h * 0.90f
        val maxR = minOf(w * 0.46f, h * 0.82f)

        fun distToRadius(cm: Double?): Float {
            if (cm == null) return maxR * 0.82f
            val clamped = cm.coerceIn(10.0, 150.0)
            val norm = ((clamped - 10.0) / 140.0).toFloat()
            return maxR * (0.38f + norm * 0.62f)
        }

        fun distColor(cm: Double?, obstacle: Boolean): Color = when {
            obstacle || (cm != null && cm < 20.0) -> c.orange
            cm != null && cm < 50.0 -> c.primary
            cm == null -> c.textDim
            else -> c.green
        }

        // Outer reference arcs
        val outerSize = Size(maxR * 2f, maxR * 2f)
        val outerTopLeft = Offset(cx - maxR, cy - maxR)
        drawArc(
            color = c.hairline,
            startAngle = -155f,
            sweepAngle = 57f,
            useCenter = false,
            topLeft = outerTopLeft,
            size = outerSize,
            style = Stroke(width = 2.dp.toPx(), cap = StrokeCap.Round),
        )
        drawArc(
            color = c.hairline,
            startAngle = -82f,
            sweepAngle = 57f,
            useCenter = false,
            topLeft = outerTopLeft,
            size = outerSize,
            style = Stroke(width = 2.dp.toPx(), cap = StrokeCap.Round),
        )

        // Left active sonar arc
        val leftR = distToRadius(leftCm)
        drawArc(
            color = distColor(leftCm, obstacleLeft),
            startAngle = -155f,
            sweepAngle = 57f,
            useCenter = false,
            topLeft = Offset(cx - leftR, cy - leftR),
            size = Size(leftR * 2f, leftR * 2f),
            style = Stroke(width = 4.5.dp.toPx(), cap = StrokeCap.Round),
        )

        // Right active sonar arc
        val rightR = distToRadius(rightCm)
        drawArc(
            color = distColor(rightCm, obstacleRight),
            startAngle = -82f,
            sweepAngle = 57f,
            useCenter = false,
            topLeft = Offset(cx - rightR, cy - rightR),
            size = Size(rightR * 2f, rightR * 2f),
            style = Stroke(width = 4.5.dp.toPx(), cap = StrokeCap.Round),
        )

        // 20 cm obstacle safety threshold arc
        val dangerR = maxR * 0.42f
        drawArc(
            color = c.orange.copy(alpha = 0.55f),
            startAngle = -150f,
            sweepAngle = 120f,
            useCenter = false,
            topLeft = Offset(cx - dangerR, cy - dangerR),
            size = Size(dangerR * 2f, dangerR * 2f),
            style = Stroke(width = 1.6.dp.toPx(), cap = StrokeCap.Round),
        )

        // Mini top-down rover chassis icon
        val roverW = 26.dp.toPx()
        val roverH = 18.dp.toPx()
        drawRoundRect(
            color = c.cardElevated,
            topLeft = Offset(cx - roverW * 0.5f, cy - roverH * 0.65f),
            size = Size(roverW, roverH),
            cornerRadius = CornerRadius(6.dp.toPx(), 6.dp.toPx()),
        )
        drawRoundRect(
            color = c.primary,
            topLeft = Offset(cx - roverW * 0.5f, cy - roverH * 0.65f),
            size = Size(roverW, roverH),
            cornerRadius = CornerRadius(6.dp.toPx(), 6.dp.toPx()),
            style = Stroke(width = 1.5.dp.toPx()),
        )
        drawRoundRect(
            color = c.primary,
            topLeft = Offset(cx - roverW * 0.3f, cy - roverH * 0.45f),
            size = Size(roverW * 0.6f, 3.5.dp.toPx()),
            cornerRadius = CornerRadius(2.dp.toPx(), 2.dp.toPx()),
        )
    }
}

@Composable
fun FullscreenPhotoDialog(
    bitmap: ImageBitmap,
    title: String,
    onDismiss: () -> Unit,
) {
    var scale by remember { mutableFloatStateOf(1f) }
    var offset by remember { mutableStateOf(Offset.Zero) }
    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(Color.Black)
                .pointerInput(Unit) {
                    detectTransformGestures { _, pan, zoom, _ ->
                        val nextScale = (scale * zoom).coerceIn(1f, 4f)
                        scale = nextScale
                        offset = if (nextScale > 1f) offset + pan else Offset.Zero
                    }
                },
        ) {
            Image(
                bitmap = bitmap,
                contentDescription = title,
                contentScale = ContentScale.Fit,
                modifier = Modifier
                    .fillMaxSize()
                    .graphicsLayer(
                        scaleX = scale,
                        scaleY = scale,
                        translationX = offset.x,
                        translationY = offset.y,
                    ),
            )
            Row(
                modifier = Modifier
                    .align(Alignment.TopCenter)
                    .fillMaxWidth()
                    .background(Color.Black.copy(alpha = 0.65f))
                    .padding(horizontal = 16.dp, vertical = 14.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = title,
                    color = Color.White,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold,
                )
                Button(onClick = onDismiss) {
                    Text("Close")
                }
            }
        }
    }
}
