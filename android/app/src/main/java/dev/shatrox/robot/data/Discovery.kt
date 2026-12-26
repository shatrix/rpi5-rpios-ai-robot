package dev.shatrox.robot.data

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Build
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import java.net.Inet4Address
import java.net.InetAddress

class MdnsDiscovery(context: Context) {
    private val appContext = context.applicationContext

    @Suppress("DEPRECATION")
    fun discover(): Flow<List<DiscoveredRobot>> = callbackFlow {
        val nsd = appContext.getSystemService(Context.NSD_SERVICE) as? NsdManager
        if (nsd == null) {
            close(IllegalStateException("Network service discovery is unavailable"))
            return@callbackFlow
        }
        val serviceType = "_shatrox._tcp."
        val lock = Any()
        val found = LinkedHashMap<String, DiscoveredRobot>()
        val pending = ArrayDeque<NsdServiceInfo>()
        var resolving = false

        fun emitRobotsLocked() {
            trySend(found.values.sortedBy { it.robotName.lowercase() })
        }

        fun resolveNext() {
            val service = synchronized(lock) {
                if (resolving || pending.isEmpty()) return
                resolving = true
                pending.removeFirst()
            }
            try {
                nsd.resolveService(service, object : NsdManager.ResolveListener {
                    override fun onResolveFailed(serviceInfo: NsdServiceInfo, errorCode: Int) {
                        synchronized(lock) { resolving = false }
                        resolveNext()
                    }

                    override fun onServiceResolved(serviceInfo: NsdServiceInfo) {
                        try {
                            val host = hostOf(serviceInfo)
                            val port = serviceInfo.port
                            val attrs = readAttributes(serviceInfo)
                            val fingerprint = CertificatePinning.normalizeFingerprint(
                                attrs["fp"].orEmpty()
                            )
                            if (!host.isNullOrBlank() && port in 1..65535 &&
                                CertificatePinning.isValidHost(host) &&
                                fingerprint.length == 64 &&
                                fingerprint.all { it in "0123456789abcdef" }
                            ) {
                                val serverId = attrs["id"].orEmpty()
                                val robotName = attrs["name"].orEmpty().ifBlank { "Shatrox" }
                                val apiVersion = attrs["api"]?.toIntOrNull() ?: 1
                                synchronized(lock) {
                                    found[serviceInfo.serviceName] = DiscoveredRobot(
                                        host = host,
                                        port = port,
                                        robotName = robotName,
                                        serverId = serverId,
                                        fingerprint = fingerprint,
                                        apiVersion = apiVersion,
                                    )
                                    emitRobotsLocked()
                                }
                            }
                        } finally {
                            synchronized(lock) { resolving = false }
                            resolveNext()
                        }
                    }
                })
            } catch (_: Exception) {
                synchronized(lock) { resolving = false }
            }
        }

        val discoveryListener = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(regType: String) = Unit

            override fun onServiceFound(service: NsdServiceInfo) {
                val type = service.serviceType
                if (type != null && type != serviceType && type != "_shatrox._tcp") return
                synchronized(lock) { pending.addLast(service) }
                resolveNext()
            }

            override fun onServiceLost(service: NsdServiceInfo) {
                synchronized(lock) {
                    if (found.remove(service.serviceName) != null) {
                        emitRobotsLocked()
                    }
                }
            }

            override fun onDiscoveryStopped(serviceType: String) = Unit

            override fun onStartDiscoveryFailed(serviceType: String, errorCode: Int) {
                close(IllegalStateException("Robot discovery failed (code $errorCode)"))
            }

            override fun onStopDiscoveryFailed(serviceType: String, errorCode: Int) = Unit
        }

        try {
            nsd.discoverServices(serviceType, NsdManager.PROTOCOL_DNS_SD, discoveryListener)
        } catch (error: Exception) {
            close(error)
            return@callbackFlow
        }

        awaitClose {
            try {
                nsd.stopServiceDiscovery(discoveryListener)
            } catch (_: Exception) {
                // discovery was already stopped
            }
        }
    }

    private fun readAttributes(info: NsdServiceInfo): Map<String, String> {
        val attrs = try {
            info.attributes
        } catch (_: Exception) {
            null
        }
        if (attrs.isNullOrEmpty()) return emptyMap()
        return attrs.mapNotNull { (key, value) ->
            if (key == null || value == null) null else key to String(value, Charsets.UTF_8)
        }.toMap()
    }

    private fun hostOf(info: NsdServiceInfo): String? {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            val addresses: List<InetAddress> = try {
                info.hostAddresses
            } catch (_: Exception) {
                emptyList()
            }
            val ipv4 = addresses.firstOrNull { it is Inet4Address }
            val chosen = ipv4 ?: addresses.firstOrNull()
            if (chosen != null) return chosen.hostAddress?.substringBefore("%")
        }
        @Suppress("DEPRECATION")
        return info.host?.hostAddress?.substringBefore("%")
    }
}
