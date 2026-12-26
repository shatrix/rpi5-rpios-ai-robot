package dev.shatrox.robot.data

import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import java.net.URLDecoder

data class PairingQrPayload(
    val host: String,
    val port: Int,
    val fingerprint: String,
    val code: String,
    val serverId: String,
    val robotName: String,
    val apiVersion: Int,
)

object PairingQr {
    fun parse(raw: String): PairingQrPayload? {
        val text = raw.trim()
        if (!text.startsWith("shatrox://pair?")) return null
        val query = text.substringAfter("shatrox://pair?", "")
        if (query.isBlank()) return null
        val params = HashMap<String, String>()
        query.split("&").forEach { pair ->
            val idx = pair.indexOf('=')
            if (idx <= 0) return@forEach
            val key = decode(pair.substring(0, idx))
            val value = decode(pair.substring(idx + 1))
            params[key] = value
        }
        val host = params["host"]?.trim().orEmpty()
        val port = params["port"]?.toIntOrNull() ?: return null
        val fingerprint = CertificatePinning.normalizeFingerprint(params["fp"].orEmpty())
        val code = params["code"]?.trim().orEmpty()
        val serverId = params["sid"].orEmpty()
        val apiVersion = params["v"]?.toIntOrNull() ?: 1
        if (host.isBlank() || port !in 1..65535) return null
        if (!CertificatePinning.isValidHost(host)) return null
        if (CertificatePinning.baseUrl(host, port).toHttpUrlOrNull() == null) return null
        if (fingerprint.length != 64 || !fingerprint.all { it in "0123456789abcdef" }) return null
        if (code.length != 6 || !code.all { it.isDigit() }) return null
        if (apiVersion != 1) return null
        val name = params["name"]?.trim().orEmpty().ifBlank { "Shatrox" }
        return PairingQrPayload(
            host = host,
            port = port,
            fingerprint = fingerprint,
            code = code,
            serverId = serverId,
            robotName = name,
            apiVersion = apiVersion,
        )
    }

    private fun decode(value: String): String = try {
        URLDecoder.decode(value, "UTF-8")
    } catch (_: Exception) {
        value
    }
}
