package dev.shatrox.robot

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextClearance
import androidx.compose.ui.test.performTextInput
import androidx.test.ext.junit.runners.AndroidJUnit4
import dev.shatrox.robot.data.LiveResponse
import dev.shatrox.robot.data.RobotCandidate
import dev.shatrox.robot.data.RobotPreferences
import dev.shatrox.robot.data.RobotProfile
import dev.shatrox.robot.data.ThemeMode
import dev.shatrox.robot.ui.PairingPhase
import dev.shatrox.robot.ui.PairingUiState
import dev.shatrox.robot.ui.RobotUiState
import dev.shatrox.robot.ui.screens.ControlScreen
import dev.shatrox.robot.ui.screens.OnboardingScreen
import dev.shatrox.robot.ui.screens.SettingsScreen
import dev.shatrox.robot.ui.theme.ShatroxTheme
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class UiScreensTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val fingerprint = "a1b2c3d4" + "0".repeat(56)
    private val configuredProfile = RobotProfile(
        host = "192.0.2.5",
        port = 8081,
        serverId = "server-1",
        robotName = "Shatrox Test",
        certificateFingerprint = fingerprint,
        certificateSafetyCode = "A1B2-C3D4-0000-0000",
        deviceToken = "token",
        deviceId = "phone-1",
    )

    @Test
    fun onboardingShowsDiscoveryAndManualEntry() {
        var manualHost = ""
        var manualPort = ""
        composeRule.setContent {
            ShatroxTheme(ThemeMode.DARK) {
                OnboardingScreen(
                    state = RobotUiState(settingsLoaded = true),
                    onStartDiscovery = {},
                    onStopDiscovery = {},
                    onRefreshDiscovery = {},
                    onPairRobot = {},
                    onManualStart = { host, port ->
                        manualHost = host
                        manualPort = port
                    },
                    onPairingCodeChange = {},
                    onFingerprintConfirmed = {},
                    onSubmitManualPairing = {},
                    onQrScanned = {},
                    onCancelPairing = {},
                )
            }
        }
        composeRule.onNodeWithText("Shatrox").assertIsDisplayed()
        composeRule.onNodeWithText("NEARBY ROBOTS").assertExists()
        composeRule.onNodeWithText("Enter address manually").performScrollTo().performClick()
        composeRule.onNodeWithTag("manualHostInput").performScrollTo().performTextInput("192.0.2.5")
        composeRule.onNodeWithTag("manualPortInput").performScrollTo().performTextClearance()
        composeRule.onNodeWithTag("manualPortInput").performTextInput("8081")
        composeRule.onNodeWithTag("manualStartPairingButton").performScrollTo().performClick()
        composeRule.runOnIdle {
            assertEquals("192.0.2.5", manualHost)
            assertEquals("8081", manualPort)
        }
    }

    @Test
    fun onboardingPairingWaitingStateShowsFingerprintAndSubmitsCode() {
        var submitted = false
        val state = RobotUiState(
            settingsLoaded = true,
            pairing = PairingUiState(
                phase = PairingPhase.WAITING,
                candidate = RobotCandidate(
                    host = "192.0.2.5",
                    port = 8081,
                    robotName = "Shatrox Test",
                    serverId = "server-1",
                    fingerprint = fingerprint,
                ),
                robotName = "Shatrox Test",
                safetyCode = "A1B2-C3D4-0000-0000",
                code = "123456",
                remainingSeconds = 90,
                fingerprintConfirmed = true,
            ),
        )
        composeRule.setContent {
            ShatroxTheme(ThemeMode.LIGHT) {
                OnboardingScreen(
                    state = state,
                    onStartDiscovery = {},
                    onStopDiscovery = {},
                    onRefreshDiscovery = {},
                    onPairRobot = {},
                    onManualStart = { _, _ -> },
                    onPairingCodeChange = {},
                    onFingerprintConfirmed = {},
                    onSubmitManualPairing = { submitted = true },
                    onQrScanned = {},
                    onCancelPairing = {},
                )
            }
        }
        composeRule.onNodeWithTag("pairingSafetyCode").assertIsDisplayed()
        composeRule.onNodeWithTag("pairingCodeInput").assertIsDisplayed()
        composeRule.onNodeWithText("90 s", substring = true).assertIsDisplayed()
        composeRule.onNodeWithTag("submitPairingCodeButton").performClick()
        composeRule.runOnIdle { assertTrue(submitted) }
    }

    @Test
    fun controlScreenStopsAndTogglesLiveView() {
        var stopped = false
        var updatedPreferences: RobotPreferences? = null
        composeRule.setContent {
            ShatroxTheme(ThemeMode.DARK) {
                ControlScreen(
                    state = RobotUiState(
                        settingsLoaded = true,
                        profile = configuredProfile,
                        preferences = RobotPreferences(liveViewEnabled = false),
                        live = LiveResponse(),
                    ),
                    onMove = { _, _, _, _ -> },
                    onStop = { stopped = true },
                    onExplore = {},
                    onObstacleBehavior = {},
                    onSetVolume = {},
                    onCapture = {},
                    onSendAssistant = {},
                    onStartListening = {},
                    onStopListening = {},
                    onResetConversation = {},
                    onUpdatePreferences = { updatedPreferences = it },
                    onStartLiveStream = {},
                    onStopLiveStream = {},
                    onOpenSettings = {},
                )
            }
        }
        composeRule.onNodeWithTag("emergencyStopButton").performClick()
        composeRule.runOnIdle { assertTrue(stopped) }
        composeRule.onNodeWithTag("liveViewSwitch").performClick()
        composeRule.runOnIdle {
            assertEquals(true, updatedPreferences?.liveViewEnabled)
        }
        composeRule.onNodeWithText("LIVE CAMERA").assertExists()
    }

    @Test
    fun settingsScreenSelectsThemeAndShowsPowerConfirmation() {
        var updatedPreferences: RobotPreferences? = null
        composeRule.setContent {
            ShatroxTheme(ThemeMode.LIGHT) {
                SettingsScreen(
                    state = RobotUiState(
                        settingsLoaded = true,
                        profile = configuredProfile,
                        preferences = RobotPreferences(themeMode = ThemeMode.SYSTEM),
                    ),
                    onUpdatePreferences = { updatedPreferences = it },
                    onTestConnection = {},
                    onUnpair = {},
                    onForgetLocally = {},
                    onShutdown = {},
                    onReboot = {},
                )
            }
        }
        composeRule.onNodeWithTag("theme_light").performScrollTo().performClick()
        composeRule.runOnIdle {
            assertEquals(ThemeMode.LIGHT, updatedPreferences?.themeMode)
        }
        composeRule.onNodeWithTag("shutdownRobotButton").performScrollTo().performClick()
        composeRule.onNodeWithText("Shut down robot?").assertExists()
        composeRule.onNodeWithText("Hold to shut down").assertExists()
        composeRule.onNodeWithText("Cancel").performClick()
    }
}
