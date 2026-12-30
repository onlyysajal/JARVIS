package com.example.aicaller.net

import android.annotation.SuppressLint
import android.os.Build
import com.example.aicaller.data.WireEnvelope
import com.example.aicaller.data.authHelloJson
import com.example.aicaller.data.protocolJson
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLContext
import javax.net.ssl.X509TrustManager
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener

class SignalingClient(
  private val onConnected: () -> Unit,
  private val onDisconnected: (code: Int, reason: String) -> Unit,
  private val onMessage: (WireEnvelope) -> Unit,
) {
  private var client: OkHttpClient? = null
  private var socket: WebSocket? = null

  fun connect(wsUrl: String, token: String, certPinSha256: String?) {
    disconnect()
    val okClient = buildClient(certPinSha256)
    client = okClient

    val request = Request.Builder().url(wsUrl).build()
    socket = okClient.newWebSocket(
      request,
      object : WebSocketListener() {
        override fun onOpen(webSocket: WebSocket, response: Response) {
          if (webSocket !== socket) return
          val deviceName = "${Build.MANUFACTURER} ${Build.MODEL}".trim()
          webSocket.send(authHelloJson(token, deviceName))
          onConnected()
        }

        override fun onMessage(webSocket: WebSocket, text: String) {
          if (webSocket !== socket) return
          runCatching { protocolJson.decodeFromString(WireEnvelope.serializer(), text) }
            .onSuccess { onMessage(it) }
        }

        override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
          if (webSocket !== socket) return
          onDisconnected(code, reason)
        }

        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
          if (webSocket !== socket) return
          onDisconnected(-1, t.message ?: "connection_failed")
        }
      },
    )
  }

  fun send(json: String): Boolean = socket?.send(json) ?: false

  fun disconnect() {
    val oldSocket = socket
    socket = null
    val oldClient = client
    client = null
    oldSocket?.cancel()
    oldClient?.dispatcher?.executorService?.shutdown()
  }

  private fun buildClient(certPinSha256: String?): OkHttpClient {
    val builder = OkHttpClient.Builder()
      .pingInterval(15, TimeUnit.SECONDS)
      .connectTimeout(6, TimeUnit.SECONDS)
      .readTimeout(0, TimeUnit.MILLISECONDS)

    val normalizedPin = certPinSha256?.trim()?.lowercase()?.replace(":", "").orEmpty()
    if (normalizedPin.isNotEmpty()) {
      @SuppressLint("CustomX509TrustManager")
      val pinnedTm = object : X509TrustManager {
        override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String) {}
        override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
          if (chain.isEmpty()) throw CertificateException("Empty certificate chain")
          val digest = MessageDigest.getInstance("SHA-256").digest(chain[0].encoded)
          val actual = digest.joinToString("") { "%02x".format(it) }
          if (actual != normalizedPin) {
            throw CertificateException("TLS cert pin mismatch (expected $normalizedPin, got $actual)")
          }
        }
      }
      val sslContext = SSLContext.getInstance("TLS")
      sslContext.init(null, arrayOf(pinnedTm), SecureRandom())
      builder.sslSocketFactory(sslContext.socketFactory, pinnedTm)
      builder.hostnameVerifier { _, _ -> true }
    }

    return builder.build()
  }
}
