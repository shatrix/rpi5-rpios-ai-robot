package dev.shatrox.robot.data

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Build
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import java.net.Inet4Address
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.net.Socket
import java.util.Collections
import java.util.Locale
import java.util.concurrent.atomic.AtomicBoolean

internal data class LocalIpv4Interface(
    val name: String,
    val address: String,
)

internal object LocalSubnetDiscovery {
    const val DEFAULT_PORT = 8081
    private const val CONNECT_TIMEOUT_MS = 320
    private const val MAX_CONCURRENCY = 48

    fun isPrivateLanIpv4(address: String): Boolean {
        val parts = address.trim().split('.')
        if (parts.size != 4) return false
        val octets = parts.map { it.toIntOrNull() ?: return false }
        if (octets.any { it !in 0..255 }) return false
        val a = octets[0]
        val b = octets[1]
        return when {
            a == 10 -> true
            a == 172 && b in 16..31 -> true
            a == 192 && b == 168 -> true
            else -> false
        }
    }

    fun isHotspotInterfaceName(name: String): Boolean {
        val lower = name.lowercase(Locale.US)
        return lower.startsWith("ap") ||
            lower.startsWith("swlan") ||
            lower.startsWith("softap") ||
            lower.startsWith("wlan1") ||
            lower.startsWith("rndis") ||
            lower.startsWith("usb") ||
            lower.startsWith("bridge")
    }

    fun isExcludedInterfaceName(name: String): Boolean {
        val lower = name.lowercase(Locale.US)
        return lower == "lo" ||
            lower.startsWith("rmnet") ||
            lower.startsWith("ccmni") ||
            lower.startsWith("pdp") ||
            lower.startsWith("tun") ||
            lower.startsWith("tap") ||
            lower.startsWith("wg") ||
            lower.startsWith("tailscale") ||
            lower.startsWith("dummy")
    }

    fun prioritizeInterfaces(interfaces: List<LocalIpv4Interface>): List<LocalIpv4Interface> {
        return interfaces
            .filter { !isExcludedInterfaceName(it.name) && isPrivateLanIpv4(it.address) }
            .distinctBy { it.address.substringBeforeLast('.') }
            .sortedBy { if (isHotspotInterfaceName(it.name)) 0 else 1 }
    }

    fun candidateHostsFor(localIpv4: String): List<String> {
        if (!isPrivateLanIpv4(localIpv4)) return emptyList()
        val prefix = localIpv4.substringBeforeLast('.')
        val selfOctet = localIpv4.substringAfterLast('.').toIntOrNull()
        val result = ArrayList<String>(253)
        for (hostOctet in 1..254) {
            if (hostOctet == selfOctet) continue
            result.add("$prefix.$hostOctet")
        }
        return result
    }

    fun activeLocalInterfaces(): List<LocalIpv4Interface> {
        val out = mutableListOf<LocalIpv4Interface>()
        try {
            val ifaces = Collections.list(NetworkInterface.getNetworkInterfaces())
            for (iface in ifaces) {
                if (!iface.isUp || iface.isLoopback) continue
                val name = iface.name.orEmpty()
                for (addr in Collections.list(iface.inetAddresses)) {
                    if (addr is Inet4Address && !addr.isLoopbackAddress) {
                        val ip = addr.hostAddress?.substringBefore('%').orEmpty()
                        if (ip.isNotBlank()) {
                            out.add(LocalIpv4Interface(name = name, address = ip))
                        }
                    }
                }
            }
        } catch (_: Exception) {
            // NetworkInterface enumeration unavailable
        }
        return prioritizeInterfaces(out)
    }

    suspend fun probeRobotHost(host: String, port: Int = DEFAULT_PORT): DiscoveredRobot? {
        return withContext(Dispatchers.IO) {
            // Fast raw TCP port check before paying TLS handshake cost
            val reachable = try {
                Socket().use { sock ->
                    sock.connect(InetSocketAddress(host, port), CONNECT_TIMEOUT_MS)
                }
                true
            } catch (_: Exception) {
                false
            }
            if (!reachable) return@withContext null

            val probed = try {
                CertificatePinning.probeCertificate(host, port)
            } catch (_: Exception) {
                return@withContext null
            }
            val health = try {
                CertificatePinning.buildApi(
                    host = host,
                    port = port,
                    pinnedFingerprint = probed.fingerprint,
                    token = null,
                    fastStop = true,
                ).health()
            } catch (_: Exception) {
                return@withContext null
            }
            if (health.status != "ok" || health.service != "shatrox-api" || !health.enabled) {
                return@withContext null
            }
            DiscoveredRobot(
                host = host,
                port = port,
                robotName = "Shatrox",
                serverId = "",
                fingerprint = probed.fingerprint,
                apiVersion = health.apiVersion.takeIf { it > 0 } ?: 1,
            )
        }
    }

    suspend fun scanActiveSubnets(
        port: Int = DEFAULT_PORT,
        onFound: (DiscoveredRobot) -> Unit,
    ) = coroutineScope {
        val interfaces = activeLocalInterfaces()
        if (interfaces.isEmpty()) return@coroutineScope
        val sem = Semaphore(MAX_CONCURRENCY)
        for (iface in interfaces) {
            val hosts = candidateHostsFor(iface.address)
            val jobs = hosts.map { host ->
                async(Dispatchers.IO) {
                    sem.withPermit {
                        val found = probeRobotHost(host, port)
                        if (found != null) {
                            onFound(found)
                        }
                    }
                }
            }
            jobs.awaitAll()
        }
    }
}

class MdnsDiscovery(context: Context) {
    private val appContext = context.applicationContext

    @Suppress("DEPRECATION")
    fun discover(): Flow<List<DiscoveredRobot>> = callbackFlow {
        val nsd = appContext.getSystemService(Context.NSD_SERVICE) as? NsdManager
        val serviceType = "_shatrox._tcp."
        val lock = Any()
        val closed = AtomicBoolean(false)
        // Keyed by endpoint "host:port" so mDNS + hotspot subnet probes merge cleanly.
        val found = LinkedHashMap<String, DiscoveredRobot>()
        val serviceKeyByName = HashMap<String, String>()
        val pending = ArrayDeque<NsdServiceInfo>()
        var resolving = false
        var nsdStarted = false

        fun emitRobotsLocked() {
            trySend(found.values.sortedBy { it.robotName.lowercase(Locale.US) })
        }

        fun upsertRobot(robot: DiscoveredRobot, fromMdns: Boolean, serviceName: String? = null) {
            val endpointKey = "${robot.host.trim()}:${robot.port}"
            synchronized(lock) {
                val existing = found[endpointKey]
                val merged = if (existing != null && !fromMdns) {
                    // Keep rich mDNS name/serverId if already known for the same endpoint
                    existing.copy(
                        fingerprint = robot.fingerprint.ifBlank { existing.fingerprint },
                        apiVersion = robot.apiVersion,
                    )
                } else {
                    robot
                }
                found[endpointKey] = merged
                if (serviceName != null) {
                    serviceKeyByName[serviceName] = endpointKey
                }
                emitRobotsLocked()
            }
        }

        fun resolveNext() {
            val manager = nsd ?: return
            val service = synchronized(lock) {
                if (closed.get() || resolving || pending.isEmpty()) return
                resolving = true
                pending.removeFirst()
            }
            try {
                manager.resolveService(service, object : NsdManager.ResolveListener {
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
                                upsertRobot(
                                    robot = DiscoveredRobot(
                                        host = host,
                                        port = port,
                                        robotName = robotName,
                                        serverId = serverId,
                                        fingerprint = fingerprint,
                                        apiVersion = apiVersion,
                                    ),
                                    fromMdns = true,
                                    serviceName = serviceInfo.serviceName,
                                )
                            }
                        } finally {
                            synchronized(lock) { resolving = false }
                            resolveNext()
                        }
                    }
                })
            } catch (_: Exception) {
                synchronized(lock) { resolving = false }
                resolveNext()
            }
        }

        val discoveryListener = object : NsdManager.DiscoveryListener {
            override fun onDiscoveryStarted(regType: String) = Unit

            override fun onServiceFound(service: NsdServiceInfo) {
                if (closed.get()) return
                val type = service.serviceType
                if (type != null && type != serviceType && type != "_shatrox._tcp") return
                synchronized(lock) { pending.addLast(service) }
                resolveNext()
            }

            override fun onServiceLost(service: NsdServiceInfo) {
                synchronized(lock) {
                    val key = serviceKeyByName.remove(service.serviceName)
                    if (key != null && found.remove(key) != null) {
                        emitRobotsLocked()
                    }
                }
            }

            override fun onDiscoveryStopped(serviceType: String) = Unit

            override fun onStartDiscoveryFailed(serviceType: String, errorCode: Int) {
                // Keep flow alive for local hotspot subnet discovery when client Wi-Fi is off.
                nsdStarted = false
            }

            override fun onStopDiscoveryFailed(serviceType: String, errorCode: Int) = Unit
        }

        if (nsd != null) {
            try {
                nsd.discoverServices(serviceType, NsdManager.PROTOCOL_DNS_SD, discoveryListener)
                nsdStarted = true
            } catch (_: Exception) {
                nsdStarted = false
            }
        }

        // Parallel local-subnet probe: works on Android Hotspot (ap0/wlan1) where NsdManager is blind,
        // and on LANs that block mDNS multicast.
        val subnetJob = launch(Dispatchers.IO) {
            while (isActive) {
                try {
                    LocalSubnetDiscovery.scanActiveSubnets { robot ->
                        upsertRobot(robot, fromMdns = false)
                    }
                } catch (error: CancellationException) {
                    throw error
                } catch (_: Exception) {
                    // Ignore transient scan errors and retry on next interval.
                }
                delay(8_000L)
            }
        }

        awaitClose {
            closed.set(true)
            subnetJob.cancel()
            if (nsd != null && nsdStarted) {
                try {
                    nsd.stopServiceDiscovery(discoveryListener)
                } catch (_: Exception) {
                    // discovery was already stopped
                }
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
