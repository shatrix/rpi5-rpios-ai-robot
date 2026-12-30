package dev.shatrox.robot.ui

import android.content.res.Configuration
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationBarItemDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.shatrox.robot.R
import dev.shatrox.robot.ui.screens.AssistantScreen
import dev.shatrox.robot.ui.screens.DriveScreen
import dev.shatrox.robot.ui.screens.HealthScreen
import dev.shatrox.robot.ui.screens.HomeScreen
import dev.shatrox.robot.ui.screens.OnboardingScreen
import dev.shatrox.robot.ui.screens.SettingsScreen
import dev.shatrox.robot.ui.theme.MonoFamily
import dev.shatrox.robot.ui.theme.ShatroxTheme
import kotlinx.coroutines.launch
import java.util.Locale

private enum class MainTab(val label: String, val iconRes: Int) {
    Home("Home", R.drawable.ic_shatrox_home),
    Drive("Drive", R.drawable.ic_shatrox_drive),
    Assistant("Assistant", R.drawable.ic_shatrox_assistant),
    Health("Health", R.drawable.ic_shatrox_health),
}

@Composable
fun ShatroxApp(viewModel: RobotViewModel, state: RobotUiState) {
    val c = ShatroxTheme.colors
    val snackbarHostState = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    val haptics = LocalHapticFeedback.current

    LaunchedEffect(Unit) {
        viewModel.events.collect { event ->
            if (event is UiEvent.Message) {
                snackbarHostState.currentSnackbarData?.dismiss()
                scope.launch {
                    snackbarHostState.showSnackbar(event.text)
                }
            }
        }
    }

    if (!state.settingsLoaded) {
        SplashScreen()
        return
    }

    if (!state.profile.configured) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(c.canvas),
        ) {
            OnboardingScreen(
                state = state,
                onStartDiscovery = viewModel::startDiscovery,
                onStopDiscovery = viewModel::stopDiscovery,
                onRefreshDiscovery = viewModel::refreshDiscovery,
                onPairRobot = viewModel::startPairingWithDiscoveredRobot,
                onManualStart = viewModel::startManualPairing,
                onPairingCodeChange = viewModel::updatePairingCode,
                onFingerprintConfirmed = viewModel::setFingerprintConfirmed,
                onSubmitManualPairing = viewModel::submitManualPairing,
                onQrScanned = viewModel::handleQrScanned,
                onCancelPairing = viewModel::cancelPairing,
            )
            SnackbarHost(
                hostState = snackbarHostState,
                modifier = Modifier.align(Alignment.BottomCenter).padding(12.dp),
            )
        }
        return
    }

    var selectedTab by rememberSaveable { mutableIntStateOf(0) }
    var showSettings by rememberSaveable { mutableStateOf(false) }
    var landscapeFpv by rememberSaveable { mutableStateOf(false) }
    val tabStateHolder = rememberSaveableStateHolder()

    val config = LocalConfiguration.current
    val currentTab = MainTab.entries.getOrElse(selectedTab) { MainTab.Home }
    val connected = state.live != null && state.liveError == null
    val inFullBleedFpv = !showSettings &&
        currentTab == MainTab.Drive &&
        (landscapeFpv || config.orientation == Configuration.ORIENTATION_LANDSCAPE)

    // DriveScreen owns Back while in landscape FPV; outside Drive only Settings needs handling.
    BackHandler(enabled = showSettings || (landscapeFpv && currentTab != MainTab.Drive)) {
        if (landscapeFpv && currentTab != MainTab.Drive) {
            landscapeFpv = false
        } else if (showSettings) {
            showSettings = false
        }
    }

    val topTitle = when {
        showSettings -> "Settings"
        currentTab == MainTab.Home -> state.profile.robotName.ifBlank { "Shatrox" }
        currentTab == MainTab.Drive -> "Drive Cockpit"
        currentTab == MainTab.Assistant -> "Assistant"
        else -> "Health"
    }

    val topSubtitle = when (currentTab) {
        MainTab.Home -> if (connected) "LIVE · SSE" else "OFFLINE · RETRYING"
        MainTab.Drive -> {
            val q = state.preferences.streamProfile.uppercase(Locale.US)
            if (!state.preferences.liveViewEnabled) {
                "STANDBY · $q"
            } else {
                when (state.liveStream.status) {
                    LiveStreamStatus.STREAMING -> "LIVE · $q"
                    LiveStreamStatus.CONNECTING -> "CONNECTING · $q"
                    LiveStreamStatus.PAUSED -> "PAUSED · $q"
                    LiveStreamStatus.ERROR -> "STREAM ERROR · $q"
                    LiveStreamStatus.IDLE -> "STANDBY · $q"
                }
            }
        }
        MainTab.Assistant -> {
            val st = prettyState(state.live?.state?.state ?: "wake_listening").uppercase(Locale.US)
            val backend = (state.info?.backend ?: "LOCAL").uppercase(Locale.US)
            "$st · $backend"
        }
        MainTab.Health -> {
            val ms = state.diagnostics?.latencyMs?.toInt()
            if (ms != null) "PULSE DIAGNOSTICS · $ms ms" else "PULSE DIAGNOSTICS"
        }
    }

    Scaffold(
        containerColor = c.canvas,
        snackbarHost = { SnackbarHost(hostState = snackbarHostState) },
        topBar = {
            if (!inFullBleedFpv) {
                ShatroxTopBar(
                    title = topTitle,
                    subtitle = topSubtitle,
                    connected = connected,
                    isSettings = showSettings,
                    onBack = { showSettings = false },
                    onStop = {
                        if (state.preferences.hapticsEnabled) {
                            haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                        }
                        viewModel.stopRobot()
                    },
                    onOpenSettings = { showSettings = true },
                )
            }
        },
        bottomBar = {
            if (!showSettings && !inFullBleedFpv) {
                Column(modifier = Modifier.background(c.chrome)) {
                    Box(Modifier.fillMaxWidth().height(1.dp).background(c.hairline))
                    NavigationBar(
                        containerColor = c.chrome,
                        tonalElevation = 0.dp,
                    ) {
                        MainTab.entries.forEachIndexed { index, tab ->
                            val isSelected = selectedTab == index
                            NavigationBarItem(
                                selected = isSelected,
                                onClick = {
                                    if (selectedTab != index) {
                                        landscapeFpv = false
                                        selectedTab = index
                                    }
                                },
                                icon = {
                                    Icon(
                                        painter = painterResource(tab.iconRes),
                                        contentDescription = tab.label,
                                        modifier = Modifier.size(22.dp),
                                    )
                                },
                                label = {
                                    Text(
                                        text = tab.label,
                                        style = MaterialTheme.typography.bodySmall,
                                        fontWeight = if (isSelected) FontWeight.SemiBold else FontWeight.Normal,
                                    )
                                },
                                colors = NavigationBarItemDefaults.colors(
                                    selectedIconColor = c.primary,
                                    selectedTextColor = c.text,
                                    indicatorColor = c.primaryDim,
                                    unselectedIconColor = c.textMuted,
                                    unselectedTextColor = c.textMuted,
                                ),
                                modifier = Modifier.testTag("tab_${tab.label.lowercase(Locale.US)}"),
                            )
                        }
                    }
                }
            }
        },
    ) { innerPadding ->
        val contentPadding = if (inFullBleedFpv) PaddingValues(0.dp) else innerPadding
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(contentPadding)
                .consumeWindowInsets(contentPadding),
        ) {
            if (showSettings) {
                SettingsScreen(
                    state = state,
                    onUpdatePreferences = viewModel::updatePreferences,
                    onTestConnection = viewModel::testConnection,
                    onFindOnNetwork = viewModel::roamNow,
                    onSwitchAddress = viewModel::switchRobotAddress,
                    onUnpair = viewModel::unpairRobot,
                    onForgetLocally = viewModel::forgetRobotLocally,
                    onShutdown = viewModel::shutdownRobot,
                    onReboot = viewModel::rebootRobot,
                )
            } else {
                tabStateHolder.SaveableStateProvider(key = currentTab.name) {
                    when (currentTab) {
                        MainTab.Home -> HomeScreen(
                            state = state,
                            onRefresh = viewModel::refreshLive,
                            onCapture = viewModel::captureCamera,
                            onExplore = viewModel::setExplore,
                            onComeHere = { viewModel.sendAssistant("come here") },
                            onStartListening = viewModel::startListening,
                            onOpenAssistant = { selectedTab = MainTab.Assistant.ordinal },
                            onOpenSettings = { showSettings = true },
                        )
                        MainTab.Drive -> DriveScreen(
                            state = state,
                            landscapeFpv = landscapeFpv,
                            onSetLandscapeFpv = { landscapeFpv = it },
                            onMove = viewModel::sendMotion,
                            onStartHoldDrive = viewModel::startHoldDrive,
                            onUpdateHoldDrive = viewModel::updateHoldDrive,
                            onUpdateTwistDrive = viewModel::updateTwistDrive,
                            onStopHoldDrive = viewModel::stopHoldDrive,
                            onStop = viewModel::stopRobot,
                            onExplore = viewModel::setExplore,
                            onObstacleBehavior = viewModel::setObstacleBehavior,
                            onSetVolume = viewModel::setVolume,
                            onCapture = viewModel::captureCamera,
                            onStartListening = viewModel::startListening,
                            onStopListening = viewModel::stopListening,
                            onUpdatePreferences = viewModel::updatePreferences,
                            onSetStreamProfile = viewModel::setStreamProfile,
                            onStartLiveStream = viewModel::startLiveStream,
                            onStopLiveStream = { viewModel.stopLiveStream() },
                            onOpenSettings = { showSettings = true },
                        )
                        MainTab.Assistant -> AssistantScreen(
                            state = state,
                            onSendAssistant = viewModel::sendAssistant,
                            onStartListening = viewModel::startListening,
                            onStopListening = viewModel::stopListening,
                            onResetConversation = viewModel::resetConversation,
                            onOpenSettings = { showSettings = true },
                        )
                        MainTab.Health -> HealthScreen(
                            state = state,
                            onRefresh = viewModel::refreshDiagnostics,
                            onFullDiagnostic = viewModel::runFullDiagnostics,
                            onOpenSettings = { showSettings = true },
                        )
                    }
                }
            }
        }
    }
}

@Composable
internal fun ShatroxTopBar(
    title: String,
    subtitle: String,
    connected: Boolean,
    isSettings: Boolean,
    onBack: () -> Unit,
    onStop: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    val c = ShatroxTheme.colors
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .background(c.chrome)
            .statusBarsPadding(),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .height(58.dp)
                .padding(horizontal = 16.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            if (isSettings) {
                Box(
                    contentAlignment = Alignment.Center,
                    modifier = Modifier
                        .size(48.dp)
                        .clip(RoundedCornerShape(12.dp))
                        .clickable(role = Role.Button) { onBack() }
                        .testTag("settingsBackButton"),
                ) {
                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = c.cardElevated,
                        border = BorderStroke(1.dp, c.hairline),
                        modifier = Modifier.size(36.dp),
                    ) {
                        Box(contentAlignment = Alignment.Center) {
                            Icon(
                                painter = painterResource(R.drawable.ic_shatrox_back),
                                contentDescription = "Back",
                                tint = c.text,
                                modifier = Modifier.size(18.dp),
                            )
                        }
                    }
                }
                Text(
                    text = title,
                    style = MaterialTheme.typography.titleLarge,
                    color = c.text,
                    modifier = Modifier.weight(1f),
                )
            } else {
                Image(
                    painter = painterResource(R.drawable.shatrox_app_icon),
                    contentDescription = "Shatrox",
                    modifier = Modifier.size(32.dp).clip(RoundedCornerShape(8.dp)),
                )
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = title,
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                        color = c.text,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                    ) {
                        Box(
                            modifier = Modifier
                                .size(7.dp)
                                .clip(CircleShape)
                                .background(if (connected) c.green else c.orange)
                        )
                        Text(
                            text = subtitle,
                            style = MaterialTheme.typography.labelSmall,
                            color = c.textMuted,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                        )
                    }
                }

                // Signal-Orange outlined STOP pill (48 dp minimum touch target)
                Box(
                    contentAlignment = Alignment.Center,
                    modifier = Modifier
                        .heightIn(min = 48.dp)
                        .widthIn(min = 48.dp)
                        .clip(RoundedCornerShape(18.dp))
                        .clickable(role = Role.Button) { onStop() }
                        .semantics { contentDescription = "Emergency stop robot" }
                        .testTag("topBarStopButton"),
                ) {
                    Surface(
                        shape = RoundedCornerShape(16.dp),
                        color = c.orangeDim,
                        border = BorderStroke(1.4.dp, c.orange),
                        modifier = Modifier.height(36.dp),
                    ) {
                        Row(
                            modifier = Modifier.padding(horizontal = 11.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            Box(
                                modifier = Modifier
                                    .size(9.dp)
                                    .clip(RoundedCornerShape(2.dp))
                                    .background(c.orange)
                            )
                            Text(
                                text = "STOP",
                                fontFamily = MonoFamily,
                                fontWeight = FontWeight.Bold,
                                style = MaterialTheme.typography.labelSmall,
                                color = c.orange,
                            )
                        }
                    }
                }

                // Settings gear button (48 dp minimum touch target)
                Box(
                    contentAlignment = Alignment.Center,
                    modifier = Modifier
                        .size(48.dp)
                        .clip(RoundedCornerShape(12.dp))
                        .clickable(role = Role.Button) { onOpenSettings() }
                        .testTag("topBarSettingsButton"),
                ) {
                    Surface(
                        shape = RoundedCornerShape(10.dp),
                        color = c.cardElevated,
                        border = BorderStroke(1.dp, c.hairline),
                        modifier = Modifier.size(36.dp),
                    ) {
                        Box(contentAlignment = Alignment.Center) {
                            Icon(
                                painter = painterResource(R.drawable.ic_shatrox_settings),
                                contentDescription = "Settings",
                                tint = c.textMuted,
                                modifier = Modifier.size(18.dp),
                            )
                        }
                    }
                }
            }
        }
        Box(Modifier.fillMaxWidth().height(1.dp).background(c.hairline))
    }
}

@Composable
private fun SplashScreen() {
    val c = ShatroxTheme.colors
    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(c.canvas),
        contentAlignment = Alignment.Center,
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Image(
                painter = painterResource(R.drawable.shatrox_app_icon),
                contentDescription = "Shatrox",
                modifier = Modifier.size(112.dp).clip(RoundedCornerShape(24.dp)),
            )
            Text(
                text = "Shatrox",
                style = MaterialTheme.typography.headlineMedium,
                color = c.text,
                fontWeight = FontWeight.ExtraBold,
                modifier = Modifier.padding(top = 12.dp),
            )
            Spacer(Modifier.height(16.dp))
            CircularProgressIndicator(
                color = c.primary,
                modifier = Modifier.size(24.dp),
                strokeWidth = 2.dp,
            )
        }
    }
}
