package com.sajal.sukuna

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.MediaPlayer
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import java.util.Locale
import java.util.concurrent.Executors

/**
 * Always-on background microphone service for SUKUNA Android v2.0:
 *   • Keeps listening for "Wake up SUKUNA" even when the UI is closed/swiped away
 *     (uses `PARTIAL_WAKE_LOCK`, `stopWithTask="false"`, and `AlarmManager` restart in `onTaskRemoved`).
 *   • On wake: plays `sukuna_wake.wav`, wakes screen over lockscreen, brings `MainActivity` forward,
 *     and launches `GeminiLiveClient` (`Algenib` exact desktop voice + live Android tools) when a
 *     Gemini API key is configured, OR falls back to deep `en-IN` Android TTS + PC/Gemini REST.
 */
class WakeWordService : Service(), TextToSpeech.OnInitListener {

    companion object {
        const val CHANNEL_ID = "sukuna_wake_channel"
        const val NOTIF_ID = 4401

        const val ACTION_START = "com.sajal.sukuna.START_WAKE"
        const val ACTION_STOP = "com.sajal.sukuna.STOP_WAKE"
        const val ACTION_PAUSE = "com.sajal.sukuna.PAUSE_WAKE"
        const val ACTION_RESUME = "com.sajal.sukuna.RESUME_WAKE"
        const val ACTION_TRIGGER_WAKE = "com.sajal.sukuna.TRIGGER_WAKE"
        const val ACTION_END_LIVE = "com.sajal.sukuna.END_LIVE"
        const val ACTION_TEXT_COMMAND = "com.sajal.sukuna.TEXT_COMMAND"
        const val ACTION_RESTART_BROADCAST = "com.sajal.sukuna.RESTART_WAKE"
        const val EXTRA_COMMAND_TEXT = "command_text"

        const val BROADCAST_STATE = "com.sajal.sukuna.STATE_UPDATE"
        const val EXTRA_STATE = "state"
        const val EXTRA_MESSAGE = "message"
        const val EXTRA_LAST_HEARD = "last_heard"

        private const val WAKE_COOLDOWN_MS = 2200L

        @Volatile
        var isRunning: Boolean = false
            private set

        @Volatile
        var isLiveActive: Boolean = false
            private set

        @Volatile
        var currentState: String = "STOPPED"
            private set
    }

    private val mainHandler = Handler(Looper.getMainLooper())
    private val worker = Executors.newSingleThreadExecutor()

    private var recognizer: SpeechRecognizer? = null
    private var liveClient: GeminiLiveClient? = null
    private var tts: TextToSpeech? = null
    private var ttsReady: Boolean = false
    private var paused: Boolean = false
    private var stoppedByUser: Boolean = false
    private var mode: String = "WAKE_LISTEN" // WAKE_LISTEN | COMMAND_LISTEN | LIVE | SPEAKING
    private var lastWakeAtMs: Long = 0L
    private var lastHeard: String = "—"
    private var restartDelayMs: Long = 350L
    private var wakeChime: MediaPlayer? = null
    private var cpuLock: PowerManager.WakeLock? = null
    private var afterSpeechAction: (() -> Unit)? = null

    private val restartRunnable = Runnable { startListeningInternal() }

    override fun onCreate() {
        super.onCreate()
        isRunning = true
        createNotificationChannel()
        acquireCpuWakeLock()
        tts = TextToSpeech(this, this)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                stoppedByUser = true
                SukunaPrefs.setWakeEnabled(this, false)
                cancelRestartAlarm()
                stopLiveSession(resumeWake = false)
                stopRecognizer()
                broadcastState("STOPPED", "SYS: Wake listener stopped.")
                stopSelf()
                return START_NOT_STICKY
            }
            ACTION_PAUSE -> {
                paused = true
                stopLiveSession(resumeWake = false)
                stopRecognizer()
                updateNotification("Paused — tap Resume to listen.")
                broadcastState("PAUSED", "SYS: Wake listener paused.")
                return START_STICKY
            }
            ACTION_RESUME -> {
                stoppedByUser = false
                paused = false
                mode = "WAKE_LISTEN"
                updateNotification("Listening for \"Wake up SUKUNA\"")
                broadcastState("LISTENING", "SYS: Wake listener resumed.")
                scheduleRestart(250L)
                return START_STICKY
            }
            ACTION_END_LIVE -> {
                stopLiveSession(resumeWake = !paused)
                return START_STICKY
            }
            ACTION_TRIGGER_WAKE -> {
                stoppedByUser = false
                paused = false
                ensureForeground()
                triggerWake(trailingCommand = "")
                return START_STICKY
            }
            ACTION_TEXT_COMMAND -> {
                val txt = intent.getStringExtra(EXTRA_COMMAND_TEXT).orEmpty().trim()
                if (txt.isNotEmpty()) {
                    ensureForeground()
                    if (isLiveActive && liveClient?.isRunning() == true) {
                        broadcastState("COMMAND", "YOU: $txt")
                        liveClient?.sendUserText(txt)
                    } else if (SukunaPrefs.hasLiveGemini(this)) {
                        startLiveSession(greetNow = false, initialCommand = txt)
                    } else {
                        handleFallbackCommand(txt)
                    }
                }
                return START_STICKY
            }
            else -> {
                stoppedByUser = false
                paused = false
                SukunaPrefs.setWakeEnabled(this, true)
                mode = "WAKE_LISTEN"
                ensureForeground()
                val voiceInfo = if (SukunaPrefs.hasLiveGemini(this)) {
                    "Voice: ${SukunaPrefs.getVoiceName(this)} (Gemini Live)"
                } else {
                    "Voice: Local TTS (add Gemini key for Algenib)"
                }
                broadcastState("LISTENING", "SYS: Always-on wake listener active. $voiceInfo")
                scheduleRestart(300L)
                return START_STICKY
            }
        }
    }

    override fun onTaskRemoved(rootIntent: Intent?) {
        super.onTaskRemoved(rootIntent)
        if (!stoppedByUser && SukunaPrefs.isWakeEnabled(this)) {
            scheduleRestartAlarm()
        }
    }

    private fun scheduleRestartAlarm() {
        try {
            val am = getSystemService(Context.ALARM_SERVICE) as AlarmManager
            val i = Intent(this, BootReceiver::class.java).setAction(ACTION_RESTART_BROADCAST)
            val pi = PendingIntent.getBroadcast(
                this,
                7701,
                i,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            am.set(AlarmManager.ELAPSED_REALTIME_WAKEUP, SystemClock.elapsedRealtime() + 1500L, pi)
        } catch (_: Exception) {
        }
    }

    private fun cancelRestartAlarm() {
        try {
            val am = getSystemService(Context.ALARM_SERVICE) as AlarmManager
            val i = Intent(this, BootReceiver::class.java).setAction(ACTION_RESTART_BROADCAST)
            val pi = PendingIntent.getBroadcast(
                this,
                7701,
                i,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            am.cancel(pi)
        } catch (_: Exception) {
        }
    }

    private fun ensureForeground() {
        val subtitle = when {
            isLiveActive -> "Live voice active (${SukunaPrefs.getVoiceName(this)})"
            paused -> "Paused — tap Resume to listen."
            else -> "Listening for \"Wake up SUKUNA\""
        }
        val notif = buildNotification(subtitle)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            startForeground(NOTIF_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
        } else {
            startForeground(NOTIF_ID, notif)
        }
    }

    override fun onInit(status: Int) {
        if (status == TextToSpeech.SUCCESS) {
            val engine = tts ?: return
            val inLocale = Locale.forLanguageTag("en-IN")
            val r = engine.setLanguage(inLocale)
            if (r == TextToSpeech.LANG_MISSING_DATA || r == TextToSpeech.LANG_NOT_SUPPORTED) {
                engine.setLanguage(Locale.US)
            }
            // Pick the deepest available Indian/English male voice as fallback when offline.
            try {
                val male = engine.voices
                    ?.filter { it.locale.language.equals("en", true) || it.locale.language.equals("hi", true) }
                    ?.firstOrNull {
                        val n = it.name.lowercase()
                        n.contains("ind") && (n.contains("ene") || n.contains("enc") || n.contains("male") || n.contains("e-network") || n.contains("d-network"))
                    }
                if (male != null) engine.voice = male
            } catch (_: Exception) {
            }
            engine.setPitch(0.72f)
            engine.setSpeechRate(0.96f)
            engine.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                override fun onStart(utteranceId: String?) {}
                override fun onDone(utteranceId: String?) {
                    mainHandler.post {
                        val cb = afterSpeechAction
                        afterSpeechAction = null
                        cb?.invoke()
                    }
                }
                @Deprecated("Deprecated in Java")
                override fun onError(utteranceId: String?) {
                    mainHandler.post {
                        val cb = afterSpeechAction
                        afterSpeechAction = null
                        cb?.invoke()
                    }
                }
            })
            ttsReady = true
        }
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val ch = NotificationChannel(
                CHANNEL_ID,
                getString(R.string.notif_channel_name),
                NotificationManager.IMPORTANCE_LOW
            ).apply {
                description = getString(R.string.notif_channel_desc)
                setShowBadge(false)
            }
            getSystemService(NotificationManager::class.java).createNotificationChannel(ch)
        }
    }

    private fun buildNotification(subtitle: String): Notification {
        val openIntent = PendingIntent.getActivity(
            this,
            1,
            Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val pauseOrResume = PendingIntent.getService(
            this,
            2,
            Intent(this, WakeWordService::class.java).setAction(if (paused) ACTION_RESUME else ACTION_PAUSE),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val stopIntent = PendingIntent.getService(
            this,
            3,
            Intent(this, WakeWordService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }
        return builder
            .setContentTitle("SUKUNA Active")
            .setContentText(subtitle)
            .setSmallIcon(R.drawable.ic_sukuna_notif)
            .setContentIntent(openIntent)
            .setFullScreenIntent(openIntent, true)
            .setOngoing(true)
            .addAction(Notification.Action.Builder(null, if (paused) "Resume" else "Pause", pauseOrResume).build())
            .addAction(Notification.Action.Builder(null, "Stop", stopIntent).build())
            .build()
    }

    private fun updateNotification(subtitle: String) {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.notify(NOTIF_ID, buildNotification(subtitle))
    }

    private fun scheduleRestart(delayMs: Long) {
        mainHandler.removeCallbacks(restartRunnable)
        if (!paused && !stoppedByUser && isRunning && !isLiveActive && mode != "SPEAKING") {
            mainHandler.postDelayed(restartRunnable, delayMs)
        }
    }

    private fun stopRecognizer() {
        mainHandler.removeCallbacks(restartRunnable)
        try {
            recognizer?.stopListening()
            recognizer?.cancel()
            recognizer?.destroy()
        } catch (_: Exception) {
        }
        recognizer = null
    }

    private fun startListeningInternal() {
        if (paused || stoppedByUser || !isRunning || isLiveActive || mode == "SPEAKING") return
        if (!SpeechRecognizer.isRecognitionAvailable(this)) {
            broadcastState("ERROR", "SYS: Android Speech Recognition unavailable on this device.")
            return
        }

        stopRecognizer()
        try {
            val sr = SpeechRecognizer.createSpeechRecognizer(this)
            sr.setRecognitionListener(listener)
            recognizer = sr

            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-IN")
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, "en-IN")
                putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 5)
                putExtra(
                    RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS,
                    if (mode == "COMMAND_LISTEN") 1400L else 650L
                )
            }
            sr.startListening(intent)
        } catch (e: Exception) {
            broadcastState("ERROR", "SYS: Mic restart error: ${e.message ?: "unknown"}")
            scheduleRestart(1500L)
        }
    }

    private val listener = object : RecognitionListener {
        override fun onReadyForSpeech(params: Bundle?) { restartDelayMs = 320L }
        override fun onBeginningOfSpeech() {}
        override fun onRmsChanged(rmsdB: Float) {}
        override fun onBufferReceived(buffer: ByteArray?) {}
        override fun onEndOfSpeech() {}

        override fun onError(error: Int) {
            if (paused || stoppedByUser || !isRunning || isLiveActive || mode == "SPEAKING") return
            if (mode == "COMMAND_LISTEN" &&
                (error == SpeechRecognizer.ERROR_NO_MATCH || error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT)
            ) {
                mode = "WAKE_LISTEN"
                updateNotification("Listening for \"Wake up SUKUNA\"")
                broadcastState("LISTENING", "SYS: Returning to wake listening.")
                scheduleRestart(400L)
                return
            }
            val delay = when (error) {
                SpeechRecognizer.ERROR_RECOGNIZER_BUSY,
                SpeechRecognizer.ERROR_AUDIO -> 1100L
                SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> {
                    broadcastState("ERROR", "SYS: Microphone permission denied.")
                    return
                }
                else -> restartDelayMs.also { restartDelayMs = (restartDelayMs + 160L).coerceAtMost(1500L) }
            }
            scheduleRestart(delay)
        }

        override fun onPartialResults(partialResults: Bundle?) {
            val list = partialResults?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION) ?: return
            if (list.isEmpty()) return
            lastHeard = list.first()
            if (mode == "WAKE_LISTEN") {
                val hit = WakePhraseMatcher.matches(list)
                if (hit != null && WakePhraseMatcher.extractTrailingCommand(hit).isEmpty()) {
                    triggerWake(trailingCommand = "")
                }
            }
        }

        override fun onResults(results: Bundle?) {
            val list = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION) ?: emptyList()
            if (list.isNotEmpty()) lastHeard = list.first()

            if (mode == "COMMAND_LISTEN") {
                val cmd = list.firstOrNull().orEmpty().trim()
                if (cmd.isNotEmpty()) handleFallbackCommand(cmd)
                else {
                    mode = "WAKE_LISTEN"
                    broadcastState("LISTENING", "")
                    scheduleRestart(350L)
                }
                return
            }

            val hit = WakePhraseMatcher.matches(list)
            if (hit != null) {
                triggerWake(trailingCommand = WakePhraseMatcher.extractTrailingCommand(hit))
            } else {
                broadcastState("LISTENING", "")
                scheduleRestart(280L)
            }
        }

        override fun onEvent(eventType: Int, params: Bundle?) {}
    }

    private fun triggerWake(trailingCommand: String) {
        val now = System.currentTimeMillis()
        if (now - lastWakeAtMs < WAKE_COOLDOWN_MS) return
        lastWakeAtMs = now

        stopRecognizer()
        wakeScreenBriefly()
        bringMainActivityToFront()
        playWakeChime()
        broadcastState("AWAKE", "SYS: Wake word triggered: \"$lastHeard\"")

        if (SukunaPrefs.hasLiveGemini(this)) {
            startLiveSession(
                greetNow = SukunaPrefs.isSpeakGreeting(this),
                initialCommand = trailingCommand
            )
            return
        }

        mode = "SPEAKING"
        updateNotification("SUKUNA awakened!")
        if (trailingCommand.isNotEmpty()) {
            handleFallbackCommand(trailingCommand)
            return
        }
        if (SukunaPrefs.isSpeakGreeting(this) && ttsReady) {
            speakText(getString(R.string.wake_greeting)) {
                mode = "COMMAND_LISTEN"
                updateNotification("Listening for your command...")
                broadcastState("COMMAND", "SYS: Listening for command...")
                scheduleRestart(180L)
            }
        } else {
            mode = "COMMAND_LISTEN"
            updateNotification("Listening for your command...")
            broadcastState("COMMAND", "SYS: Listening for command...")
            scheduleRestart(250L)
        }
    }

    private fun startLiveSession(greetNow: Boolean, initialCommand: String) {
        stopRecognizer()
        liveClient?.stop("restart")
        isLiveActive = true
        mode = "LIVE"
        updateNotification("Live voice active (${SukunaPrefs.getVoiceName(this)})")

        val client = GeminiLiveClient(
            context = applicationContext,
            apiKey = SukunaPrefs.getGeminiKey(this),
            voiceName = SukunaPrefs.getVoiceName(this),
            onState = { st, msg ->
                mainHandler.post { broadcastState(st, msg) }
            },
            onClose = { reason ->
                mainHandler.post {
                    isLiveActive = false
                    liveClient = null
                    if (!paused && !stoppedByUser && isRunning) {
                        mode = "WAKE_LISTEN"
                        updateNotification("Listening for \"Wake up SUKUNA\"")
                        broadcastState("LISTENING", "SYS: Live session ended ($reason) — wake listener resumed.")
                        scheduleRestart(500L)
                    }
                }
            }
        )
        liveClient = client
        client.start(greetNow = greetNow, initialCommand = initialCommand)
    }

    private fun stopLiveSession(resumeWake: Boolean) {
        val old = liveClient
        liveClient = null
        isLiveActive = false
        old?.stop("ended")
        if (resumeWake && !paused && !stoppedByUser && isRunning) {
            mode = "WAKE_LISTEN"
            updateNotification("Listening for \"Wake up SUKUNA\"")
            broadcastState("LISTENING", "SYS: Returned to wake listening.")
            scheduleRestart(450L)
        }
    }

    private fun handleFallbackCommand(command: String) {
        mode = "SPEAKING"
        stopRecognizer()
        broadcastState("THINKING", "YOU: $command")
        worker.execute {
            val reply = SukunaApiClient.sendCommand(applicationContext, command)
            mainHandler.post {
                val prefix = if (reply.source == "pc") "SUKUNA (PC)" else "SUKUNA"
                broadcastState("SPEAKING", "$prefix: ${reply.text}")
                if (ttsReady && reply.text.isNotBlank()) {
                    speakText(reply.text) {
                        mode = "WAKE_LISTEN"
                        updateNotification("Listening for \"Wake up SUKUNA\"")
                        broadcastState("LISTENING", "")
                        scheduleRestart(450L)
                    }
                } else {
                    mode = "WAKE_LISTEN"
                    updateNotification("Listening for \"Wake up SUKUNA\"")
                    broadcastState("LISTENING", "")
                    scheduleRestart(500L)
                }
            }
        }
    }

    private fun speakText(text: String, onDone: () -> Unit) {
        val engine = tts
        if (engine == null || !ttsReady) { onDone(); return }
        afterSpeechAction = onDone
        engine.speak(text, TextToSpeech.QUEUE_FLUSH, Bundle(), "sukuna_${System.currentTimeMillis()}")
    }

    private fun playWakeChime() {
        try {
            wakeChime?.release()
            wakeChime = MediaPlayer.create(this, R.raw.sukuna_wake)?.apply {
                setOnCompletionListener { it.release() }
                start()
            }
        } catch (_: Exception) {
        }
    }

    private fun acquireCpuWakeLock() {
        try {
            val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
            cpuLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "sukuna:always_on_cpu").apply {
                setReferenceCounted(false)
                acquire()
            }
        } catch (_: Exception) {
        }
    }

    private fun wakeScreenBriefly() {
        try {
            val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
            @Suppress("DEPRECATION")
            val wl = pm.newWakeLock(
                PowerManager.SCREEN_BRIGHT_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP,
                "sukuna:wake_pulse"
            )
            wl.acquire(5000L)
        } catch (_: Exception) {
        }
    }

    private fun bringMainActivityToFront() {
        val launch = Intent(this, MainActivity::class.java).apply {
            addFlags(
                Intent.FLAG_ACTIVITY_NEW_TASK or
                    Intent.FLAG_ACTIVITY_SINGLE_TOP or
                    Intent.FLAG_ACTIVITY_REORDER_TO_FRONT
            )
        }
        try { startActivity(launch) } catch (_: Exception) {}
    }

    private fun broadcastState(state: String, message: String) {
        currentState = state
        val i = Intent(BROADCAST_STATE).apply {
            setPackage(packageName)
            putExtra(EXTRA_STATE, state)
            putExtra(EXTRA_MESSAGE, message)
            putExtra(EXTRA_LAST_HEARD, lastHeard)
        }
        sendBroadcast(i)
    }

    override fun onDestroy() {
        isRunning = false
        isLiveActive = false
        currentState = "STOPPED"
        liveClient?.stop("service_destroy")
        liveClient = null
        stopRecognizer()
        try {
            if (cpuLock?.isHeld == true) cpuLock?.release()
            wakeChime?.release()
            tts?.stop()
            tts?.shutdown()
        } catch (_: Exception) {
        }
        worker.shutdownNow()
        if (!stoppedByUser && SukunaPrefs.isWakeEnabled(this)) {
            scheduleRestartAlarm()
        }
        super.onDestroy()
    }

    override fun onBind(intent: Intent?): IBinder? = null
}
