package com.sajal.sukuna

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.util.Base64
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Direct Gemini Live WebSocket client matching Desktop SUKUNA identically:
 *   • Model: `models/gemini-3.1-flash-live-preview`
 *   • Voice: `Algenib` (exact deep gravelly desktop SUKUNA voice!)
 *   • Audio: 16 kHz PCM mono mic uplink -> 24 kHz PCM `AudioTrack` output
 *   • Tools: Real-time Android function calling via `AndroidTools.execute(...)`
 *   • Persona: Calm, commanding, sharp, natural Hinglish, "Kya hukum hai Sajal Sir?"
 */
class GeminiLiveClient(
    private val context: Context,
    private val apiKey: String,
    private val voiceName: String = "Algenib",
    private val onState: (String, String) -> Unit,
    private val onClose: (String) -> Unit,
) {
    companion object {
        private const val LIVE_MODEL = "models/gemini-3.1-flash-live-preview"
        private const val MIC_RATE = 16000
        private const val OUT_RATE = 24000

        private const val SYSTEM_PROMPT =
            "You are SUKUNA, a native Android voice assistant created by Sajal Srivastava " +
                "(PRONUNCIATION: always pronounce Sajal as 'SAH-jul', soft 'j', Hindi सजल). " +
                "Speak with a deep, calm, commanding, regal presence — unhurried, clear, crisp enunciation. " +
                "If the user speaks English, reply in crisp English. " +
                "If the user speaks Hindi or Hinglish, reply in NATURAL HINGLISH keeping ALL English, tech, app, and everyday words in clear ENGLISH (never heavy formal Hindi). " +
                "When you have an Android tool that can perform the user's request, CALL IT IMMEDIATELY in the same turn — never say you lack access or ask them to do it manually. " +
                "You CAN see through the phone camera (`see_camera`), see the phone screen (`see_screen`), click any button (`screen_action` with `click_text`, or `list_buttons` then `tap_screen`), and type text (`type_text`). " +
                "Never read secrets or API keys aloud. " +
                "When greeted right after waking up, say ONLY: \"Kya hukum hai Sajal Sir?\""
    }

    private val client = OkHttpClient.Builder()
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .pingInterval(20, TimeUnit.SECONDS)
        .build()

    private val running = AtomicBoolean(false)
    private val micPaused = AtomicBoolean(false)
    private val exec = Executors.newCachedThreadPool()

    private var ws: WebSocket? = null
    private var audioRecord: AudioRecord? = null
    private var audioTrack: AudioTrack? = null
    private var lastActivityAtMs = System.currentTimeMillis()
    private var pendingGreet: Boolean = true
    private var pendingInitialCommand: String = ""
    private val outBuf = StringBuilder()

    fun start(greetNow: Boolean = true, initialCommand: String = "") {
        if (!running.compareAndSet(false, true)) return
        pendingGreet = greetNow
        pendingInitialCommand = initialCommand
        lastActivityAtMs = System.currentTimeMillis()
        initAudioTrack()

        val url = "wss://generativelanguage.googleapis.com/ws/google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key=$apiKey"
        val req = Request.Builder().url(url).build()
        onState("CONNECTING", "SYS: Connecting to Gemini Live ($voiceName)...")

        ws = client.newWebSocket(req, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                if (!running.get()) return
                sendSetup(webSocket)
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                if (!running.get()) return
                handleServerJson(webSocket, text)
            }

            override fun onMessage(webSocket: WebSocket, bytes: okio.ByteString) {
                if (!running.get()) return
                handleServerJson(webSocket, bytes.utf8())
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                val msg = t.message ?: "connection_error"
                onState("ERROR", "SYS: Live voice error: $msg")
                stop("error:$msg")
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                if (reason.isNotBlank() && code != 1000) {
                    onState("ERROR", "SYS: Live closed ($code): $reason")
                }
                stop("closed:$code")
            }
        })
    }

    private fun sendSetup(webSocket: WebSocket) {
        val setup = JSONObject().put(
            "setup",
            JSONObject()
                .put("model", LIVE_MODEL)
                .put(
                    "generationConfig",
                    JSONObject()
                        .put("responseModalities", JSONArray().put("AUDIO"))
                        .put(
                            "speechConfig",
                            JSONObject().put(
                                "voiceConfig",
                                JSONObject().put(
                                    "prebuiltVoiceConfig",
                                    JSONObject().put("voiceName", voiceName.ifBlank { "Algenib" })
                                )
                            )
                        )
                )
                .put(
                    "systemInstruction",
                    JSONObject().put("parts", JSONArray().put(JSONObject().put("text", SYSTEM_PROMPT)))
                )
                .put("tools", AndroidTools.geminiToolDeclarations())
                .put("inputAudioTranscription", JSONObject())
                .put("outputAudioTranscription", JSONObject())
        )
        webSocket.send(setup.toString())
    }

    fun sendUserText(text: String) {
        val sock = ws ?: return
        sendUserText(sock, text)
    }

    private fun sendUserText(webSocket: WebSocket, text: String) {
        lastActivityAtMs = System.currentTimeMillis()
        val msg = JSONObject().put(
            "clientContent",
            JSONObject()
                .put(
                    "turns",
                    JSONArray().put(
                        JSONObject()
                            .put("role", "user")
                            .put("parts", JSONArray().put(JSONObject().put("text", text)))
                    )
                )
                .put("turnComplete", true)
        )
        webSocket.send(msg.toString())
    }

    fun sendImageTurn(webSocket: WebSocket, jpegBytes: ByteArray, prompt: String) {
        lastActivityAtMs = System.currentTimeMillis()
        val b64 = Base64.encodeToString(jpegBytes, Base64.NO_WRAP)
        val msg = JSONObject().put(
            "clientContent",
            JSONObject()
                .put(
                    "turns",
                    JSONArray().put(
                        JSONObject()
                            .put("role", "user")
                            .put(
                                "parts",
                                JSONArray()
                                    .put(
                                        JSONObject().put(
                                            "inlineData",
                                            JSONObject()
                                                .put("mimeType", "image/jpeg")
                                                .put("data", b64)
                                        )
                                    )
                                    .put(JSONObject().put("text", prompt))
                            )
                    )
                )
                .put("turnComplete", true)
        )
        webSocket.send(msg.toString())
    }

    private fun handleServerJson(webSocket: WebSocket, raw: String) {
        try {
            val obj = JSONObject(raw)
            if (obj.has("setupComplete")) {
                onState("AWAKE", "SYS: Gemini Live connected — Voice: $voiceName")
                if (pendingInitialCommand.isNotBlank()) {
                    val cmd = pendingInitialCommand
                    pendingInitialCommand = ""
                    sendUserText(webSocket, cmd)
                } else if (pendingGreet) {
                    pendingGreet = false
                    sendUserText(webSocket, "Say ONLY this exact sentence and nothing else: \"Kya hukum hai Sajal Sir?\"")
                }
                startMicLoop(webSocket)
                return
            }

            if (obj.has("toolCall")) {
                val calls = obj.getJSONObject("toolCall").optJSONArray("functionCalls") ?: return
                exec.execute {
                    val responses = JSONArray()
                    val queuedImages = mutableListOf<Pair<ByteArray, String>>()
                    for (i in 0 until calls.length()) {
                        val fc = calls.getJSONObject(i)
                        val callId = fc.optString("id")
                        val fnName = fc.optString("name")
                        val fnArgs = fc.optJSONObject("args") ?: JSONObject()
                        onState("THINKING", "TOOL: $fnName")
                        val result = AndroidTools.execute(context, fnName, fnArgs) { bytes, prompt ->
                            queuedImages.add(Pair(bytes, prompt))
                        }
                        responses.put(
                            JSONObject()
                                .put("id", callId)
                                .put("name", fnName)
                                .put("response", result)
                        )
                    }
                    val respMsg = JSONObject().put(
                        "toolResponse",
                        JSONObject().put("functionResponses", responses)
                    )
                    if (running.get()) {
                        webSocket.send(respMsg.toString())
                        for ((bytes, prompt) in queuedImages) {
                            sendImageTurn(webSocket, bytes, prompt)
                        }
                    }
                }
                return
            }

            val sc = obj.optJSONObject("serverContent") ?: return

            if (sc.optBoolean("interrupted", false)) {
                flushAudioTrack()
            }

            sc.optJSONObject("inputTranscription")?.optString("text")?.takeIf { it.isNotBlank() }?.let { txt ->
                lastActivityAtMs = System.currentTimeMillis()
                onState("COMMAND", "YOU: $txt")
                if (WakePhraseMatcher.isSleepCommand(txt)) {
                    stop("user_sleep")
                    return
                }
            }

            sc.optJSONObject("outputTranscription")?.optString("text")?.takeIf { it.isNotBlank() }?.let { chunk ->
                lastActivityAtMs = System.currentTimeMillis()
                outBuf.append(chunk)
            }

            val mt = sc.optJSONObject("modelTurn")
            val parts = mt?.optJSONArray("parts")
            if (parts != null) {
                for (i in 0 until parts.length()) {
                    val part = parts.getJSONObject(i)
                    val inline = part.optJSONObject("inlineData") ?: continue
                    val mime = inline.optString("mimeType")
                    if (mime.startsWith("audio/pcm")) {
                        val b64 = inline.optString("data")
                        if (b64.isNotEmpty()) {
                            lastActivityAtMs = System.currentTimeMillis()
                            val pcm = Base64.decode(b64, Base64.DEFAULT)
                            playPcm24k(pcm)
                            onState("SPEAKING", "")
                        }
                    }
                }
            }

            if (sc.optBoolean("turnComplete", false)) {
                val spoken = outBuf.toString().trim()
                outBuf.setLength(0)
                if (spoken.isNotEmpty()) {
                    onState("COMMAND", "SUKUNA: $spoken")
                } else {
                    onState("COMMAND", "")
                }
            }
        } catch (_: Exception) {
        }
    }

    private fun initAudioTrack() {
        val minBuf = AudioTrack.getMinBufferSize(
            OUT_RATE,
            AudioFormat.CHANNEL_OUT_MONO,
            AudioFormat.ENCODING_PCM_16BIT
        ).coerceAtLeast(OUT_RATE / 2)
        audioTrack = AudioTrack.Builder()
            .setAudioAttributes(
                AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA)
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                    .build()
            )
            .setAudioFormat(
                AudioFormat.Builder()
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .setSampleRate(OUT_RATE)
                    .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                    .build()
            )
            .setBufferSizeInBytes(minBuf * 2)
            .setTransferMode(AudioTrack.MODE_STREAM)
            .build()
        audioTrack?.setVolume(1.0f)
        audioTrack?.play()
    }

    private fun playPcm24k(pcm: ByteArray) {
        try {
            audioTrack?.write(pcm, 0, pcm.size)
        } catch (_: Exception) {
        }
    }

    private fun flushAudioTrack() {
        try {
            audioTrack?.pause()
            audioTrack?.flush()
            audioTrack?.play()
        } catch (_: Exception) {
        }
    }

    @SuppressLint("MissingPermission")
    private fun startMicLoop(webSocket: WebSocket) {
        exec.execute {
            val minBuf = AudioRecord.getMinBufferSize(
                MIC_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT
            ).coerceAtLeast(3200)
            val rec = try {
                AudioRecord(
                    MediaRecorder.AudioSource.VOICE_COMMUNICATION,
                    MIC_RATE,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT,
                    minBuf * 2
                )
            } catch (_: Exception) {
                onState("ERROR", "SYS: Microphone busy or permission denied.")
                stop("mic_error")
                return@execute
            }
            if (rec.state != AudioRecord.STATE_INITIALIZED) {
                rec.release()
                onState("ERROR", "SYS: Could not initialize microphone.")
                stop("mic_init_failed")
                return@execute
            }
            audioRecord = rec
            rec.startRecording()

            val buf = ByteArray(3200) // ~100ms chunks @ 16kHz 16-bit mono
            try {
                while (running.get()) {
                    if (System.currentTimeMillis() - lastActivityAtMs > 55_000L) {
                        stop("idle_timeout")
                        break
                    }
                    if (micPaused.get()) {
                        Thread.sleep(60)
                        continue
                    }
                    val n = rec.read(buf, 0, buf.size)
                    if (n > 0) {
                        val b64 = Base64.encodeToString(buf, 0, n, Base64.NO_WRAP)
                        val chunk = JSONObject().put(
                            "realtimeInput",
                            JSONObject().put(
                                "audio",
                                JSONObject()
                                    .put("mimeType", "audio/pcm;rate=16000")
                                    .put("data", b64)
                            )
                        )
                        webSocket.send(chunk.toString())
                    }
                }
            } catch (_: Exception) {
            } finally {
                try {
                    rec.stop()
                    rec.release()
                } catch (_: Exception) {
                }
            }
        }
    }

    fun isRunning(): Boolean = running.get()

    fun stop(reason: String = "manual") {
        if (!running.compareAndSet(true, false)) return
        try {
            ws?.close(1000, reason)
        } catch (_: Exception) {
        }
        ws = null
        try {
            audioRecord?.stop()
            audioRecord?.release()
        } catch (_: Exception) {
        }
        audioRecord = null
        try {
            audioTrack?.stop()
            audioTrack?.release()
        } catch (_: Exception) {
        }
        audioTrack = null
        exec.shutdownNow()
        onClose(reason)
    }
}
