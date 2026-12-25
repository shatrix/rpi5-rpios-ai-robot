package dev.shatrox.robot

import android.app.Application
import android.content.Context
import android.os.Build
import dev.shatrox.robot.data.MdnsDiscovery
import dev.shatrox.robot.data.RobotRepository
import dev.shatrox.robot.data.SettingsStore

class AppContainer(context: Context) {
    val settingsStore = SettingsStore(context)
    val repository = RobotRepository(settingsStore)
    val discovery = MdnsDiscovery(context)
    val deviceName: String = listOf(
        Build.MANUFACTURER?.trim().orEmpty(),
        Build.MODEL?.trim().orEmpty(),
    ).filter { it.isNotBlank() }
        .joinToString(" ")
        .ifBlank { "Android phone" }
}

class ShatroxApplication : Application() {
    lateinit var container: AppContainer
        private set

    override fun onCreate() {
        super.onCreate()
        container = AppContainer(this)
    }
}
