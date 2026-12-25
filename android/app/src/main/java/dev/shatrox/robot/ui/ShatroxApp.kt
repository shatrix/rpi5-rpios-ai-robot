package dev.shatrox.robot.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import dev.shatrox.robot.R
import dev.shatrox.robot.ui.components.StatusDot
import dev.shatrox.robot.ui.screens.ControlScreen
import dev.shatrox.robot.ui.screens.DiagnosticsScreen
import dev.shatrox.robot.ui.screens.MonitorScreen
import dev.shatrox.robot.ui.screens.OnboardingScreen
import dev.shatrox.robot.ui.screens.SettingsScreen
import kotlinx.coroutines.launch

private enum class MainTab(val label: String, val icon: ImageVector) {
    Monitor("Monitor", Icons.Default.Home),
    Control("Control", Icons.Default.PlayArrow),
    Diagnostics("Diagnostics", Icons.Default.Search),
    Settings("Settings", Icons.Default.Settings),
}

@Composable
fun ShatroxApp(viewModel: RobotViewModel, state: RobotUiState) {
    val snackbarHostState = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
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
                .background(MaterialTheme.colorScheme.background),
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
    LaunchedEffect(state.profile.configured) {
        if (state.profile.configured) {
            selectedTab = 0
        }
    }
    val currentTab = MainTab.entries.getOrElse(selectedTab) { MainTab.Monitor }
    val connected = state.live != null && state.liveError == null

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(hostState = snackbarHostState) },
        topBar = {
            ShatroxTopBar(
                title = currentTab.label,
                robotName = state.profile.robotName.ifBlank { "Shatrox" },
                connected = connected,
                onStop = viewModel::stopRobot,
            )
        },
        bottomBar = {
            NavigationBar(containerColor = MaterialTheme.colorScheme.surface) {
                MainTab.entries.forEachIndexed { index, tab ->
                    NavigationBarItem(
                        selected = selectedTab == index,
                        onClick = { selectedTab = index },
                        icon = { Icon(tab.icon, contentDescription = null) },
                        label = { Text(tab.label) },
                        modifier = Modifier.testTag("tab_${tab.label.lowercase()}"),
                    )
                }
            }
        },
    ) { innerPadding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding),
        ) {
            when (currentTab) {
                MainTab.Monitor -> MonitorScreen(
                    state = state,
                    onRefresh = viewModel::refreshLive,
                    onCapture = viewModel::captureCamera,
                    onRefreshPhoto = viewModel::refreshPhoto,
                    onOpenSettings = { selectedTab = MainTab.Settings.ordinal },
                )
                MainTab.Control -> ControlScreen(
                    state = state,
                    onMove = viewModel::sendMotion,
                    onStop = viewModel::stopRobot,
                    onExplore = viewModel::setExplore,
                    onObstacleBehavior = viewModel::setObstacleBehavior,
                    onSetVolume = viewModel::setVolume,
                    onCapture = viewModel::captureCamera,
                    onSendAssistant = viewModel::sendAssistant,
                    onStartListening = viewModel::startListening,
                    onStopListening = viewModel::stopListening,
                    onResetConversation = viewModel::resetConversation,
                    onUpdatePreferences = viewModel::updatePreferences,
                    onStartLiveStream = viewModel::startLiveStream,
                    onStopLiveStream = { viewModel.stopLiveStream() },
                    onOpenSettings = { selectedTab = MainTab.Settings.ordinal },
                )
                MainTab.Diagnostics -> DiagnosticsScreen(
                    state = state,
                    onRefresh = viewModel::refreshDiagnostics,
                    onFullDiagnostic = viewModel::runFullDiagnostics,
                    onOpenSettings = { selectedTab = MainTab.Settings.ordinal },
                )
                MainTab.Settings -> SettingsScreen(
                    state = state,
                    onUpdatePreferences = viewModel::updatePreferences,
                    onTestConnection = viewModel::testConnection,
                    onUnpair = viewModel::unpairRobot,
                    onForgetLocally = viewModel::forgetRobotLocally,
                    onShutdown = viewModel::shutdownRobot,
                    onReboot = viewModel::rebootRobot,
                )
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ShatroxTopBar(
    title: String,
    robotName: String,
    connected: Boolean,
    onStop: () -> Unit,
) {
    TopAppBar(
        colors = TopAppBarDefaults.topAppBarColors(
            containerColor = MaterialTheme.colorScheme.surface,
            titleContentColor = MaterialTheme.colorScheme.onSurface,
        ),
        title = {
            Column {
                Text(
                    text = title,
                    style = MaterialTheme.typography.titleLarge,
                    fontWeight = FontWeight.Bold,
                )
                Text(
                    text = robotName,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.primary,
                )
            }
        },
        actions = {
            Row(verticalAlignment = Alignment.CenterVertically) {
                StatusDot(
                    state = if (connected) true else null,
                    modifier = Modifier.padding(end = 4.dp),
                )
                TextButton(
                    onClick = onStop,
                    modifier = Modifier.testTag("topBarStopButton"),
                ) {
                    Text(
                        text = "STOP",
                        color = MaterialTheme.colorScheme.error,
                        fontWeight = FontWeight.ExtraBold,
                    )
                }
            }
        },
    )
}

@Composable
private fun SplashScreen() {
    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.background),
        contentAlignment = Alignment.Center,
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Image(
                painter = painterResource(R.drawable.shatrox_app_icon),
                contentDescription = "Shatrox",
                modifier = Modifier.size(120.dp),
            )
            Text(
                text = "Shatrox",
                style = MaterialTheme.typography.headlineMedium,
                color = MaterialTheme.colorScheme.onBackground,
                fontWeight = FontWeight.ExtraBold,
                modifier = Modifier.padding(top = 12.dp),
            )
            CircularProgressIndicator(
                modifier = Modifier.padding(top = 16.dp).size(24.dp),
                strokeWidth = 2.dp,
            )
        }
    }
}
