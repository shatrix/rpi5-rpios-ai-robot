package dev.shatrox.robot.data

import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory
import java.net.InetSocketAddress
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.Locale
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import javax.net.ssl.SSLSocketFactory
import javax.net.ssl.TrustManager
import javax.net.ssl.X509TrustManager

data class ProbedCertificate(
    val fingerprint: String,
    val safetyCode: String,
)

class RobotTlsException(message: String) : Exception(message)

object CertificatePinning {
    // Single shared OkHttp base client so derived pinned clients share one
    // dispatcher and connection pool instead of leaking thread pools.
    private val sharedBaseClient: OkHttpClient = OkHttpClient.Builder()
        .followRedirects(false)
        .followSslRedirects(false)
        .build()

    private val allowedHostRegex = Regex("^[A-Za-z0-9._:-]+$")

    fun isValidHost(host: String): Boolean {
        val trimmed = host.trim().trim('[', ']')
        if (trimmed.isBlank() || trimmed.length > 253) return false
        if (!allowedHostRegex.matches(trimmed)) return false
        val colonCount = trimmed.count { it == ':' }
        // Reject host:port (single colon); allow IPv6 literals (>= 2 colons) or IPv4/hostnames (0 colons)
        if (colonCount == 1) return false
        return true
    }

    fun normalizeFingerprint(value: String): String =
        value.trim().lowercase(Locale.US).replace(":", "").replace(" ", "")

    fun fingerprint(certificate: X509Certificate): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(certificate.encoded)
        return digest.joinToString("") { "%02x".format(it) }
    }

    fun trustManagerFor(pinnedFingerprint: String): X509TrustManager {
        val expected = normalizeFingerprint(pinnedFingerprint)
        require(expected.length == 64 && expected.all { it in "0123456789abcdef" }) {
            "Invalid pinned certificate fingerprint"
        }
        return object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) {
                throw CertificateException("Client certificates are not used")
            }

            override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
                if (chain.isNullOrEmpty()) {
                    throw CertificateException("Empty certificate chain")
                }
                val leaf = chain[0]
                val actual = fingerprint(leaf)
                if (!MessageDigest.isEqual(actual.toByteArray(), expected.toByteArray())) {
                    throw CertificateException("Robot certificate fingerprint mismatch")
                }
            }

            override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        }
    }

    fun formatHost(host: String): String {
        val trimmed = host.trim().trim('[', ']')
        require(isValidHost(trimmed)) { "Invalid robot host" }
        return if (trimmed.count { it == ':' } >= 2) "[$trimmed]" else trimmed
    }

    fun baseUrl(host: String, port: Int): String = "https://${formatHost(host)}:$port/"

    fun buildApi(
        host: String,
        port: Int,
        pinnedFingerprint: String,
        token: String?,
        fastStop: Boolean = false,
    ): RobotApi {
        val url = baseUrl(host, port)
        require(url.toHttpUrlOrNull() != null) { "Invalid robot URL" }
        val client = buildClient(
            host = host,
            port = port,
            pinnedFingerprint = pinnedFingerprint,
            token = token,
            streaming = false,
            fastStop = fastStop,
        )
        return Retrofit.Builder()
            .baseUrl(url)
            .client(client)
            .addConverterFactory(AppJson.asConverterFactory(AppJsonMediaType))
            .build()
            .create(RobotApi::class.java)
    }

    fun buildClient(
        host: String,
        port: Int,
        pinnedFingerprint: String,
        token: String?,
        streaming: Boolean,
        fastStop: Boolean = false,
    ): OkHttpClient {
        val trustManager = trustManagerFor(pinnedFingerprint)
        val sslContext = SSLContext.getInstance("TLS")
        sslContext.init(null, arrayOf<TrustManager>(trustManager), SecureRandom())
        val builder = sharedBaseClient.newBuilder()
            .followRedirects(false)
            .followSslRedirects(false)
            .connectTimeout(if (fastStop) 2 else 4, TimeUnit.SECONDS)
            .sslSocketFactory(sslContext.socketFactory, trustManager)
            .hostnameVerifier { _, _ -> true }
            .addInterceptor { chain ->
                val original = chain.request()
                val requestBuilder = original.newBuilder()
                if (original.header("Accept") == null) {
                    requestBuilder.header("Accept", "application/json")
                }
                if (!token.isNullOrBlank()) {
                    requestBuilder.header("Authorization", "Bearer ${token.trim()}")
                }
                chain.proceed(requestBuilder.build())
            }
        when {
            streaming -> {
                // SSE heartbeats arrive <=1.5 s and MJPEG continuously; a stalled socket must
                // time out instead of freezing live state/reconnect handling indefinitely.
                builder.readTimeout(8, TimeUnit.SECONDS)
                    .writeTimeout(10, TimeUnit.SECONDS)
                    .callTimeout(0, TimeUnit.MILLISECONDS)
            }
            fastStop -> {
                builder.readTimeout(3, TimeUnit.SECONDS)
                    .writeTimeout(3, TimeUnit.SECONDS)
                    .callTimeout(4, TimeUnit.SECONDS)
            }
            else -> {
                builder.readTimeout(40, TimeUnit.SECONDS)
                    .writeTimeout(10, TimeUnit.SECONDS)
                    .callTimeout(45, TimeUnit.SECONDS)
            }
        }
        return builder.build()
    }

    /**
     * Handshake with the robot only to read its self-signed certificate.
     * No HTTP data or token is sent during the probe.
     */
    fun probeCertificate(host: String, port: Int): ProbedCertificate {
        val captured = arrayOfNulls<X509Certificate>(1)
        val trustAll = object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) = Unit

            override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
                if (!chain.isNullOrEmpty()) {
                    captured[0] = chain[0]
                }
            }

            override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        }
        val sslContext = SSLContext.getInstance("TLS")
        sslContext.init(null, arrayOf<TrustManager>(trustAll), SecureRandom())
        val rawFactory: SSLSocketFactory = sslContext.socketFactory
        val socket = rawFactory.createSocket() as SSLSocket
        try {
            val modernProtocols = socket.supportedProtocols.filter {
                it == "TLSv1.3" || it == "TLSv1.2"
            }.toTypedArray()
            if (modernProtocols.isNotEmpty()) {
                socket.enabledProtocols = modernProtocols
            }
            socket.soTimeout = 4000
            socket.connect(InetSocketAddress(host.trim().trim('[', ']'), port), 4000)
            socket.startHandshake()
            val peer = socket.session.peerCertificates.firstOrNull() as? X509Certificate
            if (peer != null) {
                captured[0] = peer
            }
        } finally {
            try {
                socket.close()
            } catch (_: Exception) {
                // ignore close errors
            }
        }
        val certificate = captured[0]
            ?: throw RobotTlsException("The robot did not present a TLS certificate.")
        val fp = fingerprint(certificate)
        return ProbedCertificate(fingerprint = fp, safetyCode = safetyCodeForFingerprint(fp))
    }
}
