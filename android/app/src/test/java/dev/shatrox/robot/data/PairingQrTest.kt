package dev.shatrox.robot.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PairingQrTest {
    private val fingerprint = "a".repeat(64)

    @Test
    fun parsesValidPairingPayload() {
        val raw = "shatrox://pair?v=1&host=192.0.2.5&port=8081&fp=$fingerprint" +
            "&code=123456&sid=server1234&name=Shatrox%20Test"
        val parsed = PairingQr.parse(raw)!!
        assertEquals("192.0.2.5", parsed.host)
        assertEquals(8081, parsed.port)
        assertEquals(fingerprint, parsed.fingerprint)
        assertEquals("123456", parsed.code)
        assertEquals("server1234", parsed.serverId)
        assertEquals("Shatrox Test", parsed.robotName)
        assertEquals(1, parsed.apiVersion)
    }

    @Test
    fun rejectsMalformedOrIncompletePayloads() {
        assertNull(PairingQr.parse("https://example.com"))
        assertNull(PairingQr.parse("shatrox://pair?host=x"))
        assertNull(
            PairingQr.parse(
                "shatrox://pair?v=1&host=192.0.2.5&port=70000&fp=$fingerprint&code=123456"
            )
        )
        assertNull(
            PairingQr.parse(
                "shatrox://pair?v=1&host=192.0.2.5&port=8081&fp=abc&code=123456"
            )
        )
        assertNull(
            PairingQr.parse(
                "shatrox://pair?v=1&host=192.0.2.5&port=8081&fp=$fingerprint&code=12345"
            )
        )
        assertNull(
            PairingQr.parse(
                "shatrox://pair?v=2&host=192.0.2.5&port=8081&fp=$fingerprint&code=123456"
            )
        )
        assertNull(
            PairingQr.parse(
                "shatrox://pair?v=1&host=evil@192.0.2.5&port=8081&fp=$fingerprint&code=123456"
            )
        )
        assertNull(
            PairingQr.parse(
                "shatrox://pair?v=1&host=192.0.2.5/path&port=8081&fp=$fingerprint&code=123456"
            )
        )
        assertNull(
            PairingQr.parse(
                "shatrox://pair?v=1&host=192.0.2.5:9090&port=8081&fp=$fingerprint&code=123456"
            )
        )
    }

    @Test
    fun formatsSafetyFingerprint() {
        assertEquals(
            "A1B2-C3D4-EEEE-EEEE",
            safetyCodeForFingerprint("a1b2c3d4" + "e".repeat(56))
        )
        assertEquals("ABC", safetyCodeForFingerprint("abc"))
    }
}
