package dev.shatrox.robot.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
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
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import dev.shatrox.robot.R
import dev.shatrox.robot.ui.AssistantMessage
import dev.shatrox.robot.ui.RobotUiState
import dev.shatrox.robot.ui.components.ConfigRequiredCard
import dev.shatrox.robot.ui.components.FullscreenPhotoDialog
import dev.shatrox.robot.ui.components.Pill
import dev.shatrox.robot.ui.components.TactileCard
import dev.shatrox.robot.ui.theme.ShatroxTheme
import java.util.Locale

private val QUICK_PROMPTS = listOf(
    "Around you?" to "what is around you",
    "What do you see?" to "what do you see",
    "Seen earlier?" to "what did you see earlier",
    "Find phone" to "find my phone",
    "Come here" to "come here",
    "Vitals" to "check your vitals",
    "Weather" to "what is the weather today",
    "Time" to "what time is it",
    "Explore" to "start exploring",
)

@Composable
fun AssistantScreen(
    state: RobotUiState,
    onSendAssistant: (String) -> Unit,
    onStartListening: () -> Unit,
    onStopListening: () -> Unit,
    onResetConversation: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    val c = ShatroxTheme.colors
    val haptics = LocalHapticFeedback.current
    var draft by rememberSaveable { mutableStateOf("") }
    var zoomedPhoto by remember { mutableStateOf<ImageBitmap?>(null) }
    val listState = rememberLazyListState()

    if (!state.profile.configured) {
        Box(modifier = Modifier.fillMaxSize().padding(16.dp)) {
            ConfigRequiredCard(
                message = "Pair a robot first to send commands and chat with Shatrox.",
                onOpenSettings = onOpenSettings,
            )
        }
        return
    }

    val messages = state.assistantMessages
    val online = state.live != null && state.liveError == null
    val currentStartListening by rememberUpdatedState(onStartListening)
    val currentStopListening by rememberUpdatedState(onStopListening)
    val turns = state.live?.chatbot?.data?.conversationLength ?: messages.size
    val modelName = state.info?.model?.takeIf { it.isNotBlank() } ?: "Local LLM"
    val rawState = (state.live?.state?.state ?: "wake_listening").lowercase(Locale.US)
    val isListening = rawState in setOf("listening", "follow_up")
    val isBusy = rawState in setOf("transcribing", "answering", "thinking_filler", "speaking")

    LaunchedEffect(messages.size) {
        if (messages.isNotEmpty()) {
            listState.animateScrollToItem(messages.lastIndex)
        }
    }

    fun sendDraft() {
        val trimmed = draft.trim()
        if (trimmed.isNotEmpty()) {
            if (state.preferences.hapticsEnabled) {
                haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
            }
            onSendAssistant(trimmed)
            draft = ""
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .imePadding()
            .padding(horizontal = 16.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        // 1. Compact Status + Reset Strip
        Surface(
            shape = RoundedCornerShape(12.dp),
            color = c.card,
            border = BorderStroke(1.dp, c.hairline),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 9.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.weight(1f),
                ) {
                    Box(
                        modifier = Modifier
                            .size(8.dp)
                            .clip(CircleShape)
                            .background(
                            when {
                                !online -> c.orange
                                isBusy -> c.primary
                                else -> c.green
                            }
                        )
                    )
                    Text(
                        text = if (online) "$modelName · $turns turn(s)" else "Offline · $modelName",
                        style = MaterialTheme.typography.bodySmall,
                        color = c.textMuted,
                    )
                }
                Box(
                    contentAlignment = Alignment.Center,
                    modifier = Modifier
                        .heightIn(min = 48.dp)
                        .clip(RoundedCornerShape(10.dp))
                        .clickable(role = Role.Button) { onResetConversation() }
                        .padding(horizontal = 10.dp)
                        .testTag("assistantResetButton"),
                ) {
                    Text(
                        text = "Reset",
                        style = MaterialTheme.typography.labelLarge,
                        color = c.primary,
                    )
                }
            }
        }

        // 2. Conversation Thread
        if (messages.isEmpty()) {
            Box(
                modifier = Modifier.weight(1f).fillMaxWidth(),
                contentAlignment = Alignment.Center,
            ) {
                TactileCard(radius = 18.dp, contentPadding = 18.dp) {
                    Text("Ask Shatrox anything", style = MaterialTheme.typography.titleMedium, color = c.text)
                    Spacer(Modifier.height(6.dp))
                    Text(
                        text = "Typed commands run through the exact same voice router, Pulse diagnostics, local vision, and Brave web search pipeline as speaking to the robot.",
                        style = MaterialTheme.typography.bodySmall,
                        color = c.textMuted,
                    )
                }
            }
        } else {
            LazyColumn(
                state = listState,
                modifier = Modifier.weight(1f).fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(10.dp),
                contentPadding = PaddingValues(vertical = 4.dp),
            ) {
                items(messages, key = { it.id }) { msg ->
                    ChatBubble(
                        message = msg,
                        onPhotoClick = { zoomedPhoto = it },
                    )
                }
            }
        }

        // 3. Quick Command Chips Row
        LazyRow(
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            items(QUICK_PROMPTS) { (label, prompt) ->
                Surface(
                    shape = RoundedCornerShape(18.dp),
                    color = c.cardElevated,
                    border = BorderStroke(1.dp, c.hairline),
                    modifier = Modifier
                        .heightIn(min = 48.dp)
                        .clip(RoundedCornerShape(18.dp))
                        .clickable(role = Role.Button) { onSendAssistant(prompt) },
                ) {
                    Box(contentAlignment = Alignment.Center) {
                        Text(
                            text = label,
                            style = MaterialTheme.typography.bodySmall,
                            fontWeight = FontWeight.Medium,
                            color = c.text,
                            modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
                        )
                    }
                }
            }
        }

        // 4. Pinned Composer Bar + Dedicated Robot Mic PTT
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Surface(
                shape = RoundedCornerShape(24.dp),
                color = c.card,
                border = BorderStroke(1.2.dp, c.hairline),
                modifier = Modifier.weight(1f).height(48.dp),
            ) {
                Box(
                    modifier = Modifier.fillMaxSize().padding(horizontal = 16.dp),
                    contentAlignment = Alignment.CenterStart,
                ) {
                    if (draft.isEmpty()) {
                        Text(
                            text = "Ask Shatrox or run a command...",
                            style = MaterialTheme.typography.bodyMedium,
                            color = c.textDim,
                        )
                    }
                    BasicTextField(
                        value = draft,
                        onValueChange = { draft = it },
                        singleLine = true,
                        textStyle = MaterialTheme.typography.bodyMedium.copy(color = c.text),
                        cursorBrush = SolidColor(c.primary),
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                        keyboardActions = KeyboardActions(onSend = { sendDraft() }),
                        modifier = Modifier.fillMaxWidth().testTag("assistantInput"),
                    )
                }
            }

            // Send button
            Surface(
                shape = CircleShape,
                color = if (draft.isNotBlank()) c.primary else c.cardElevated,
                modifier = Modifier
                    .size(44.dp)
                    .clip(CircleShape)
                    .clickable(enabled = draft.isNotBlank()) { sendDraft() }
                    .testTag("assistantSendButton"),
            ) {
                Box(contentAlignment = Alignment.Center) {
                    Icon(
                        painter = painterResource(R.drawable.ic_shatrox_send),
                        contentDescription = "Send command",
                        tint = if (draft.isNotBlank()) c.onPrimary else c.textDim,
                        modifier = Modifier.size(20.dp),
                    )
                }
            }

            // Press-and-hold Robot Mic PTT
            Surface(
                shape = CircleShape,
                color = if (isListening) c.primary else c.cardElevated,
                border = BorderStroke(1.5.dp, c.primary),
                modifier = Modifier
                    .size(46.dp)
                    .semantics {
                        contentDescription = "Hold to talk to robot"
                        role = Role.Button
                    }
                    .pointerInput(Unit) {
                        detectTapGestures(
                            onPress = {
                                if (state.preferences.hapticsEnabled) {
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
                    .testTag("assistantMicButton"),
            ) {
                Box(contentAlignment = Alignment.Center) {
                    Icon(
                        painter = painterResource(R.drawable.ic_shatrox_mic),
                        contentDescription = "Hold to talk to robot",
                        tint = if (isListening) c.onPrimary else c.primary,
                        modifier = Modifier.size(20.dp),
                    )
                }
            }
        }
    }

    if (zoomedPhoto != null) {
        FullscreenPhotoDialog(
            bitmap = zoomedPhoto!!,
            title = "Vision Snapshot",
            onDismiss = { zoomedPhoto = null },
        )
    }
}

@Composable
private fun ChatBubble(
    message: AssistantMessage,
    onPhotoClick: (ImageBitmap) -> Unit,
) {
    val c = ShatroxTheme.colors
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = if (message.isUser) Arrangement.End else Arrangement.Start,
    ) {
        Surface(
            shape = RoundedCornerShape(16.dp),
            color = if (message.isUser) c.primaryDim else c.card,
            border = BorderStroke(1.dp, if (message.isUser) c.primaryStroke else c.hairline),
            modifier = Modifier.widthIn(max = 310.dp),
        ) {
            Column(
                modifier = Modifier.padding(horizontal = 13.dp, vertical = 10.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                if (!message.isUser && message.badge.isNotBlank()) {
                    val isPulse = message.badge.startsWith("PULSE")
                    Pill(
                        text = message.badge,
                        color = if (isPulse) c.green else c.primary,
                        background = if (isPulse) c.greenDim else c.primaryDim,
                    )
                }
                if (message.photo != null) {
                    Image(
                        bitmap = message.photo,
                        contentDescription = "Vision capture",
                        contentScale = ContentScale.Crop,
                        modifier = Modifier
                            .fillMaxWidth()
                            .aspectRatio(16f / 9f)
                            .clip(RoundedCornerShape(10.dp))
                            .border(1.dp, c.hairline, RoundedCornerShape(10.dp))
                            .clickable { onPhotoClick(message.photo) },
                    )
                }
                Text(
                    text = message.text,
                    style = MaterialTheme.typography.bodyMedium,
                    fontWeight = if (message.isUser) FontWeight.SemiBold else FontWeight.Normal,
                    color = c.text,
                )
            }
        }
    }
}
