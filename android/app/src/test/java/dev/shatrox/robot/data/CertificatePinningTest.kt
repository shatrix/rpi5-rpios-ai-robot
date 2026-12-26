package dev.shatrox.robot.data

import okhttp3.tls.HeldCertificate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.security.cert.CertificateException

class CertificatePinningTest {
    private val heldCertificate = HeldCertificate.Builder()
        .commonName("Shatrox Test")
        .build()

    @Test
    fun fingerprintIsSha256HexAndTrustManagerMatchesOnlyPinnedCert() {
        val fingerprint = CertificatePinning.fingerprint(heldCertificate.certificate)
        assertEquals(64, fingerprint.length)
        assertTrue(fingerprint.all { it in "0123456789abcdef" })

        val trustManager = CertificatePinning.trustManagerFor(fingerprint.uppercase())
        trustManager.checkServerTrusted(arrayOf(heldCertificate.certificate), "ECDHE_ECDSA")
        assertNotNull(CertificatePinning.normalizeFingerprint(fingerprint))

        val wrong = "0".repeat(64)
        val wrongManager = CertificatePinning.trustManagerFor(wrong)
        assertThrows(CertificateException::class.java) {
            wrongManager.checkServerTrusted(arrayOf(heldCertificate.certificate), "ECDHE_ECDSA")
        }
    }

    @Test
    fun formatsBaseUrlsForIpv4AndIpv6() {
        assertEquals("https://192.0.2.10:8081/", CertificatePinning.baseUrl("192.0.2.10", 8081))
        assertEquals("https://[fd00::1]:8081/", CertificatePinning.baseUrl("fd00::1", 8081))
        assertEquals("https://[fd00::1]:8081/", CertificatePinning.baseUrl("[fd00::1]", 8081))
    }

    @Test
    fun rejectsInvalidHostsWithInjectionCharacters() {
        assertTrue(CertificatePinning.isValidHost("192.0.2.10"))
        assertTrue(CertificatePinning.isValidHost("shatrox.local"))
        assertTrue(CertificatePinning.isValidHost("fd00::1"))
        assertFalse(CertificatePinning.isValidHost("user@192.0.2.10"))
        assertFalse(CertificatePinning.isValidHost("192.0.2.10:8081"))
        assertFalse(CertificatePinning.isValidHost("192.0.2.10/api"))
        assertFalse(CertificatePinning.isValidHost("192.0.2.10?x=1"))
        assertFalse(CertificatePinning.isValidHost("192.0.2.10#frag"))
        assertThrows(IllegalArgumentException::class.java) {
            CertificatePinning.baseUrl("user@192.0.2.10", 8081)
        }
    }
}
