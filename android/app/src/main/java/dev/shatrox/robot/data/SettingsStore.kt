package dev.shatrox.robot.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.emptyPreferences
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.flow.map
import java.io.IOException

private val Context.shatroxDataStore: DataStore<Preferences> by preferencesDataStore(
    name = "shatrox_settings"
)

interface RobotSettingsStore {
    val settings: Flow<AppSettings>
    suspend fun saveProfile(profile: RobotProfile)
    suspend fun clearProfile()
    suspend fun savePreferences(preferences: RobotPreferences)
}

class SettingsStore(
    context: Context,
    private val cipher: TokenCipher = KeystoreTokenCipher(),
) : RobotSettingsStore {
    private val dataStore = context.applicationContext.shatroxDataStore

    private val hostKey = stringPreferencesKey("robot_host")
    private val portKey = intPreferencesKey("robot_port")
    private val serverIdKey = stringPreferencesKey("robot_server_id")
    private val robotNameKey = stringPreferencesKey("robot_name")
    private val fingerprintKey = stringPreferencesKey("robot_certificate_fingerprint")
    private val safetyCodeKey = stringPreferencesKey("robot_certificate_safety_code")
    private val tokenKey = stringPreferencesKey("robot_token_encrypted")
    private val deviceIdKey = stringPreferencesKey("robot_device_id")
    private val apiVersionKey = intPreferencesKey("robot_api_version")

    private val themeKey = stringPreferencesKey("pref_theme_mode")
    private val liveViewKey = booleanPreferencesKey("pref_live_view_enabled")
    private val streamProfileKey = stringPreferencesKey("pref_stream_profile")
    private val hapticsKey = booleanPreferencesKey("pref_haptics_enabled")
    private val driveModeKey = stringPreferencesKey("pref_drive_mode")

    override val settings: Flow<AppSettings> = dataStore.data
        .catch { error ->
            if (error is IOException) {
                emit(emptyPreferences())
            } else {
                throw error
            }
        }
        .map { prefs ->
            val token = prefs[tokenKey]?.let { encrypted ->
                if (encrypted.isBlank()) "" else cipher.decrypt(encrypted)
            }.orEmpty()
            AppSettings(
                profile = RobotProfile(
                    host = prefs[hostKey].orEmpty(),
                    port = prefs[portKey] ?: 8081,
                    serverId = prefs[serverIdKey].orEmpty(),
                    robotName = prefs[robotNameKey] ?: "Shatrox",
                    certificateFingerprint = prefs[fingerprintKey].orEmpty(),
                    certificateSafetyCode = prefs[safetyCodeKey].orEmpty(),
                    deviceToken = token,
                    deviceId = prefs[deviceIdKey].orEmpty(),
                    apiVersion = prefs[apiVersionKey] ?: 1,
                ),
                preferences = RobotPreferences(
                    themeMode = ThemeMode.fromStorage(prefs[themeKey]),
                    liveViewEnabled = prefs[liveViewKey] ?: false,
                    streamProfile = prefs[streamProfileKey] ?: "medium",
                    hapticsEnabled = prefs[hapticsKey] ?: true,
                    driveMode = DriveMode.fromStorage(prefs[driveModeKey]),
                ),
            )
        }

    override suspend fun saveProfile(profile: RobotProfile) {
        val encrypted = if (profile.deviceToken.isBlank()) "" else cipher.encrypt(profile.deviceToken)
        dataStore.edit { prefs ->
            prefs[hostKey] = profile.host.trim()
            prefs[portKey] = profile.port.coerceIn(1, 65535)
            prefs[serverIdKey] = profile.serverId
            prefs[robotNameKey] = profile.robotName
            prefs[fingerprintKey] = CertificatePinning.normalizeFingerprint(profile.certificateFingerprint)
            prefs[safetyCodeKey] = profile.certificateSafetyCode
            prefs[tokenKey] = encrypted
            prefs[deviceIdKey] = profile.deviceId
            prefs[apiVersionKey] = profile.apiVersion
        }
    }

    override suspend fun clearProfile() {
        dataStore.edit { prefs ->
            prefs.remove(hostKey)
            prefs.remove(portKey)
            prefs.remove(serverIdKey)
            prefs.remove(robotNameKey)
            prefs.remove(fingerprintKey)
            prefs.remove(safetyCodeKey)
            prefs.remove(tokenKey)
            prefs.remove(deviceIdKey)
            prefs.remove(apiVersionKey)
        }
    }

    override suspend fun savePreferences(preferences: RobotPreferences) {
        dataStore.edit { prefs ->
            prefs[themeKey] = preferences.themeMode.storageValue
            prefs[liveViewKey] = preferences.liveViewEnabled
            prefs[streamProfileKey] = preferences.streamProfile
            prefs[hapticsKey] = preferences.hapticsEnabled
            prefs[driveModeKey] = preferences.driveMode.storageValue
        }
    }
}
