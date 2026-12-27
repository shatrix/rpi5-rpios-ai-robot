package dev.shatrox.robot.data

import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.tls.HandshakeCertificates
import okhttp3.tls.HeldCertificate
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.net.InetAddress

class DiscoverySubnetTest {
    private lateinit var server: MockWebServer
    private lateinit var fingerprint: String

    @Before
    fun setUp() {
        val held = HeldCertificate.Builder()
            .commonName("Shatrox Test")
            .addSubjectAlternativeName(InetAddress.getByName("127.0.0.1").hostAddress!!)
            .build()
        fingerprint = CertificatePinning.fingerprint(held.certificate)
        val serverCerts = HandshakeCertificates.Builder()
            .heldCertificate(held)
            .build()
        server = MockWebServer()
        server.useHttps(serverCerts.sslSocketFactory(), false)
        server.start(InetAddress.getByName("127.0.0.1"), 0)
    }

    @After
    fun tearDown() {
        server.shutdown()
    }

    private fun ip(a: Int, b: Int, c: Int, d: Int): String = "$a.$b.$c.$d"

    @Test
    fun privateIpv4FilterAcceptsLanAndRejectsPublicAndCgnat() {
        assertTrue(LocalSubnetDiscovery.isPrivateLanIpv4(ip(192, 168, 43, 1)))
        assertTrue(LocalSubnetDiscovery.isPrivateLanIpv4(ip(10, 42, 0, 1)))
        assertTrue(LocalSubnetDiscovery.isPrivateLanIpv4(ip(172, 16, 5, 1)))
        assertTrue(LocalSubnetDiscovery.isPrivateLanIpv4(ip(172, 31, 255, 1)))

        assertFalse(LocalSubnetDiscovery.isPrivateLanIpv4(ip(127, 0, 0, 1)))
        assertFalse(LocalSubnetDiscovery.isPrivateLanIpv4(ip(169, 254, 1, 2)))
        assertFalse(LocalSubnetDiscovery.isPrivateLanIpv4(ip(100, 64, 0, 5)))
        assertFalse(LocalSubnetDiscovery.isPrivateLanIpv4(ip(8, 8, 8, 8)))
        assertFalse(LocalSubnetDiscovery.isPrivateLanIpv4(ip(172, 32, 0, 1)))
        assertFalse(LocalSubnetDiscovery.isPrivateLanIpv4("not-an-ip"))
    }

    @Test
    fun prioritizesHotspotInterfacesAndExcludesCellularAndVpn() {
        val input = listOf(
            LocalIpv4Interface("rmnet_data0", ip(10, 12, 34, 56)),
            LocalIpv4Interface("tun0", ip(10, 99, 0, 1)),
            LocalIpv4Interface("wlan0", ip(192, 168, 50, 20)),
            LocalIpv4Interface("ap0", ip(192, 168, 188, 1)),
            LocalIpv4Interface("lo", ip(127, 0, 0, 1)),
        )
        val prioritized = LocalSubnetDiscovery.prioritizeInterfaces(input)
        assertEquals(listOf("ap0", "wlan0"), prioritized.map { it.name })
    }

    @Test
    fun candidateHostsSkipBroadcastNetworkAndSelf() {
        val hosts = LocalSubnetDiscovery.candidateHostsFor(ip(192, 168, 43, 1))
        assertEquals(253, hosts.size)
        assertFalse(hosts.contains(ip(192, 168, 43, 0)))
        assertFalse(hosts.contains(ip(192, 168, 43, 1)))
        assertFalse(hosts.contains(ip(192, 168, 43, 255)))
        assertTrue(hosts.contains(ip(192, 168, 43, 2)))
        assertTrue(hosts.contains(ip(192, 168, 43, 254)))
    }

    @Test
    fun probeRobotHostIdentifiesShatroxApiAndRejectsOtherServices() = runBlocking {
        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "application/json")
                .setBody("""{"status":"ok","service":"shatrox-api","api_version":1,"enabled":true}""")
        )
        val found = LocalSubnetDiscovery.probeRobotHost("127.0.0.1", server.port)
        assertNotNull(found)
        assertEquals("127.0.0.1", found!!.host)
        assertEquals(server.port, found.port)
        assertEquals(fingerprint, found.fingerprint)
        assertEquals(1, found.apiVersion)

        server.enqueue(
            MockResponse()
                .setHeader("Content-Type", "application/json")
                .setBody("""{"status":"ok","service":"other-service","api_version":1}""")
        )
        val rejected = LocalSubnetDiscovery.probeRobotHost("127.0.0.1", server.port)
        assertNull(rejected)
    }
}
