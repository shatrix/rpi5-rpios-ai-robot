package dev.shatrox.robot.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.disabled
import androidx.compose.ui.semantics.onLongClick
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.shatrox.robot.ui.theme.MonoFamily
import dev.shatrox.robot.ui.theme.ShatroxTheme
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable
fun TactileCard(
    modifier: Modifier = Modifier,
    radius: Dp = 18.dp,
    containerColor: Color = ShatroxTheme.colors.card,
    borderColor: Color = ShatroxTheme.colors.hairline,
    contentPadding: Dp = 14.dp,
    content: @Composable ColumnScope.() -> Unit,
) {
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(radius),
        color = containerColor,
        border = BorderStroke(1.dp, borderColor),
    ) {
        Column(modifier = Modifier.padding(contentPadding), content = content)
    }
}

@Composable
fun SectionCard(
    title: String,
    modifier: Modifier = Modifier,
    trailing: @Composable (() -> Unit)? = null,
    content: @Composable ColumnScope.() -> Unit,
) {
    val c = ShatroxTheme.colors
    TactileCard(modifier = modifier, radius = 18.dp) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = title.uppercase(),
                style = MaterialTheme.typography.labelSmall,
                color = c.textMuted,
                modifier = Modifier.weight(1f),
            )
            trailing?.invoke()
        }
        Spacer(Modifier.height(10.dp))
        content()
    }
}

@Composable
fun InfoRow(
    label: String,
    value: String,
    modifier: Modifier = Modifier,
    valueColor: Color = Color.Unspecified,
    monospace: Boolean = false,
) {
    val c = ShatroxTheme.colors
    Row(
        modifier = modifier.fillMaxWidth().padding(vertical = 3.dp),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.bodyMedium,
            color = c.textMuted,
            modifier = Modifier.weight(1f),
        )
        Text(
            text = value,
            style = if (monospace) MaterialTheme.typography.labelMedium else MaterialTheme.typography.bodyMedium,
            color = if (valueColor == Color.Unspecified) c.text else valueColor,
            textAlign = TextAlign.End,
            modifier = Modifier.weight(1.2f),
        )
    }
}

@Composable
fun StatusDot(state: Boolean?, modifier: Modifier = Modifier, size: Dp = 8.dp) {
    val c = ShatroxTheme.colors
    val color = when (state) {
        true -> c.green
        false -> c.orange
        null -> c.textDim
    }
    Box(
        modifier = modifier
            .size(size)
            .clip(CircleShape)
            .background(color)
    )
}

@Composable
fun Pill(
    text: String,
    color: Color = ShatroxTheme.colors.primary,
    background: Color = ShatroxTheme.colors.primaryDim,
    borderColor: Color? = null,
    modifier: Modifier = Modifier,
) {
    Surface(
        modifier = modifier,
        color = background,
        contentColor = color,
        shape = RoundedCornerShape(50),
        border = borderColor?.let { BorderStroke(1.dp, it) },
    ) {
        Text(
            text = text,
            style = MaterialTheme.typography.labelSmall,
            color = color,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
        )
    }
}

@Composable
fun <T> SegmentedControl(
    options: List<Pair<T, String>>,
    selected: T,
    onSelect: (T) -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    monospace: Boolean = false,
    tagPrefix: String? = null,
) {
    val c = ShatroxTheme.colors
    Surface(
        modifier = modifier,
        color = c.cardElevated,
        shape = RoundedCornerShape(12.dp),
        border = BorderStroke(1.dp, c.hairline),
    ) {
        Row(
            modifier = Modifier
                .selectableGroup()
                .padding(3.dp),
            horizontalArrangement = Arrangement.spacedBy(3.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            options.forEach { (value, label) ->
                val isSelected = value == selected
                val itemModifier = Modifier
                    .weight(1f)
                    .heightIn(min = 42.dp)
                    .clip(RoundedCornerShape(9.dp))
                    .background(if (isSelected) c.primary else Color.Transparent)
                    .then(
                        if (tagPrefix != null) {
                            Modifier.testTag("${tagPrefix}_${label.lowercase().replace(' ', '_')}")
                        } else {
                            Modifier
                        }
                    )
                    .selectable(
                        selected = isSelected,
                        enabled = enabled,
                        role = Role.RadioButton,
                        onClick = { onSelect(value) },
                    )
                Box(
                    modifier = itemModifier,
                    contentAlignment = Alignment.Center,
                ) {
                    Text(
                        text = label,
                        style = if (monospace) {
                            MaterialTheme.typography.labelMedium
                        } else {
                            MaterialTheme.typography.bodySmall
                        },
                        fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Medium,
                        color = if (isSelected) c.onPrimary else c.textMuted,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
        }
    }
}

@Composable
fun MetricTile(
    label: String,
    value: String,
    subtitle: String,
    progress: Float?,
    accentColor: Color,
    modifier: Modifier = Modifier,
) {
    val c = ShatroxTheme.colors
    TactileCard(modifier = modifier, radius = 16.dp, contentPadding = 13.dp) {
        Text(
            text = label.uppercase(),
            style = MaterialTheme.typography.labelSmall,
            color = c.textMuted,
            maxLines = 1,
        )
        Spacer(Modifier.height(6.dp))
        Text(
            text = value,
            fontFamily = MonoFamily,
            fontWeight = FontWeight.Medium,
            fontSize = 21.sp,
            lineHeight = 25.sp,
            style = TextStyle(fontFeatureSettings = "tnum"),
            color = c.text,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
        Spacer(Modifier.height(9.dp))
        Box(
            modifier = Modifier
                .fillMaxWidth()
                .height(6.dp)
                .clip(RoundedCornerShape(3.dp))
                .background(c.cardElevated)
        ) {
            val fraction = (progress ?: 0f).coerceIn(0f, 1f)
            if (fraction > 0f) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth(fraction.coerceAtLeast(0.06f))
                        .height(6.dp)
                        .clip(RoundedCornerShape(3.dp))
                        .background(accentColor)
                )
            }
        }
        Spacer(Modifier.height(8.dp))
        Text(
            text = subtitle,
            style = MaterialTheme.typography.bodySmall,
            color = c.textMuted,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

@Composable
fun OtpCodeInput(
    code: String,
    onCodeChange: (String) -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
) {
    val c = ShatroxTheme.colors
    BasicTextField(
        value = code,
        onValueChange = { raw -> onCodeChange(raw.filter { it.isDigit() }.take(6)) },
        enabled = enabled,
        singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
        cursorBrush = SolidColor(c.primary),
        textStyle = TextStyle(color = Color.Transparent, fontSize = 1.sp),
        modifier = modifier.fillMaxWidth(),
        decorationBox = {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                for (index in 0 until 6) {
                    val ch = code.getOrNull(index)?.toString().orEmpty()
                    val isActive = index == code.length.coerceAtMost(5) && enabled
                    val borderCol = when {
                        isActive -> c.primary
                        ch.isNotEmpty() -> c.primaryStroke
                        else -> c.hairline
                    }
                    Box(
                        modifier = Modifier
                            .weight(1f)
                            .height(54.dp)
                            .clip(RoundedCornerShape(12.dp))
                            .background(c.cardElevated)
                            .border(if (isActive) 1.5.dp else 1.dp, borderCol, RoundedCornerShape(12.dp)),
                        contentAlignment = Alignment.Center,
                    ) {
                        Text(
                            text = if (ch.isNotEmpty()) ch else if (isActive && index == code.length) "|" else "",
                            fontFamily = MonoFamily,
                            fontWeight = FontWeight.Medium,
                            fontSize = 22.sp,
                            color = if (ch.isNotEmpty()) c.text else c.primary,
                        )
                    }
                }
            }
        },
    )
}

@Composable
fun ConfigRequiredCard(
    message: String,
    onOpenSettings: () -> Unit,
    modifier: Modifier = Modifier,
) {
    SectionCard(title = "Connection", modifier = modifier) {
        Text(
            text = message,
            style = MaterialTheme.typography.bodyMedium,
            color = ShatroxTheme.colors.text,
        )
        Spacer(Modifier.height(12.dp))
        Button(onClick = onOpenSettings) {
            Text("Open Settings")
        }
    }
}

@Composable
fun WarningList(warnings: List<String>, modifier: Modifier = Modifier) {
    if (warnings.isEmpty()) return
    val c = ShatroxTheme.colors
    TactileCard(
        modifier = modifier,
        radius = 16.dp,
        containerColor = c.orangeDim,
        borderColor = c.orange.copy(alpha = 0.5f),
    ) {
        Text(
            text = "WARNINGS (${warnings.size})",
            style = MaterialTheme.typography.labelSmall,
            color = c.orange,
            fontWeight = FontWeight.Bold,
        )
        Spacer(Modifier.height(6.dp))
        warnings.forEach { warning ->
            Text(
                text = warning,
                style = MaterialTheme.typography.bodyMedium,
                color = c.text,
                modifier = Modifier.padding(vertical = 2.dp),
            )
        }
    }
}

@Composable
fun ErrorBanner(message: String, modifier: Modifier = Modifier) {
    val c = ShatroxTheme.colors
    TactileCard(
        modifier = modifier,
        radius = 14.dp,
        containerColor = c.orangeDim,
        borderColor = c.orange.copy(alpha = 0.55f),
        contentPadding = 12.dp,
    ) {
        Text(
            text = message,
            style = MaterialTheme.typography.bodyMedium,
            color = c.orange,
        )
    }
}

@Composable
fun EmptyHint(text: String, modifier: Modifier = Modifier) {
    Text(
        text = text,
        style = MaterialTheme.typography.bodySmall,
        color = ShatroxTheme.colors.textMuted,
        modifier = modifier.padding(vertical = 4.dp),
    )
}

@Composable
fun SelectionButton(
    text: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
) {
    val buttonModifier = modifier
        .heightIn(min = 48.dp)
        .semantics { this.selected = selected }
    if (selected) {
        Button(onClick = onClick, enabled = enabled, modifier = buttonModifier) {
            Text(text, style = MaterialTheme.typography.labelMedium, textAlign = TextAlign.Center)
        }
    } else {
        OutlinedButton(
            onClick = onClick,
            enabled = enabled,
            modifier = buttonModifier,
        ) {
            Text(text, style = MaterialTheme.typography.labelMedium, textAlign = TextAlign.Center)
        }
    }
}

@Composable
fun HoldToConfirmButton(
    text: String,
    onConfirmed: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    holdMillis: Long = 2000L,
) {
    val c = ShatroxTheme.colors
    var progress by remember { mutableFloatStateOf(0f) }
    val scope = rememberCoroutineScope()
    val haptics = LocalHapticFeedback.current
    val description = "Hold to $text"
    Box(
        modifier = modifier
            .fillMaxWidth()
            .semantics {
                role = Role.Button
                contentDescription = description
                if (!enabled) {
                    disabled()
                } else {
                    onLongClick(label = description) {
                        onConfirmed()
                        true
                    }
                }
            }
            .pointerInput(enabled, holdMillis) {
                if (!enabled) return@pointerInput
                detectTapGestures(
                    onPress = {
                        var cancelled = false
                        val job = scope.launch {
                            val steps = 20
                            val stepDelay = holdMillis / steps
                            for (index in 1..steps) {
                                delay(stepDelay)
                                progress = index.toFloat() / steps
                            }
                            if (!cancelled) {
                                haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                                progress = 0f
                                onConfirmed()
                            }
                        }
                        try {
                            tryAwaitRelease()
                        } finally {
                            cancelled = true
                            job.cancel()
                            progress = 0f
                        }
                    }
                )
            }
    ) {
        Surface(
            color = if (enabled) c.orange else c.cardElevated,
            contentColor = if (enabled) c.onOrange else c.textDim,
            shape = RoundedCornerShape(14.dp),
            modifier = Modifier.fillMaxWidth().height(52.dp),
        ) {
            Box(contentAlignment = Alignment.Center) {
                Text(text, fontWeight = FontWeight.Bold, style = MaterialTheme.typography.labelLarge)
            }
        }
        if (progress > 0f) {
            LinearProgressIndicator(
                progress = { progress },
                color = c.amberBright,
                trackColor = c.onOrange.copy(alpha = 0.25f),
                modifier = Modifier
                    .align(Alignment.BottomCenter)
                    .fillMaxWidth()
                    .padding(horizontal = 10.dp, vertical = 5.dp)
                    .clip(RoundedCornerShape(4.dp)),
            )
        }
    }
}
