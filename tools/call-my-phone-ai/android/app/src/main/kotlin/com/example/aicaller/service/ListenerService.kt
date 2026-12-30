package com.example.aicaller.service

import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.wifi.WifiManager
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import com.example.aicaller.AiCallerApp
import com.example.aicaller.CallActivity
import com.example.aicaller.CallSessionState
import com.example.aicaller.ConnectionStatus
import com.example.aicaller.MainActivity
import com.example.aicaller.R
import com.example.aicaller.UiCallState
import com.example.aicaller.data.AppSettings
import com.example.aicaller.data.WireEnvelope
import com.example.aicaller.data.makeEnvelope
import com.example.aicaller.media.AudioRouter
import com.example.aicaller.media.RingtoneController
import com.example.aicaller.media.WebRtcManager
import com.example.aicaller.net.SignalingClient
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.put

class ListenerService : Service() {
  private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
  private lateinit var settings: AppSettings
  private lateinit var ringtone: RingtoneController
  private lateinit var audioRouter: AudioRouter
  private var signaling: SignalingClient? = null
  private var webrtc: WebRtcManager? = null
  private var reconnectJob: Job? = null
  private var ringTimeoutJob: Job? = null
  private var wakeLock: PowerManager.WakeLock? = null
  private var wifiLock: WifiManager.WifiLock? = null
  private var intentionallyStopped = false

  override fun onCreate() {
    super.onCreate()
    instance = this
    ringtone = RingtoneController(this)
    audioRouter = AudioRouter(this)
    acquireWifiLock()
  }

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    when (intent?.action) {
      ACTION_STOP -> {
        intentionallyStopped = true
        stopAll()
        stopSelf()
        return START_NOT_STICKY
      }
      ACTION_ACCEPT -> {
        acceptCurrentCall()
        return START_STICKY
      }
      ACTION_DECLINE -> {
        declineCurrentCall()
        return START_STICKY
      }
      ACTION_HANGUP -> {
        hangupCurrentCall()
        return START_STICKY
      }
      ACTION_TEST_RING -> {
        scope.launch {
          settings = (application as AiCallerApp).settingsStore.settings.first()
          triggerIncomingCall(
            callId = "test-${System.currentTimeMillis()}",
            callerName = settings.callerNameOverride.ifBlank { "Jarvis" },
            title = "Dentist clinic website ready",
            summary = "I built the landing page, services section, and booking form. Want me to adjust the colors or deploy it?",
            question = "Want me to deploy it now?",
            isTestRing = true,
          )
        }
        return START_STICKY
      }
    }

    startForegroundListener("Connecting to laptop...")
    scope.launch {
      settings = (application as AiCallerApp).settingsStore.settings.first()
      if (!settings.isPaired) {
        CallSessionState.setConnection(ConnectionStatus.DISCONNECTED, error = "Not paired yet")
        updateNotification("Open AI Caller to pair with your laptop")
        return@launch
      }
      connectSignaling()
    }
    return START_STICKY
  }

  override fun onTimeout(startId: Int, fgsType: Int) {
    super.onTimeout(startId, fgsType)
    stopAll()
    stopSelf(startId)
  }

  override fun onDestroy() {
    instance = null
    stopAll()
    scope.cancel()
    super.onDestroy()
  }

  override fun onBind(intent: Intent?): IBinder? = null

  private fun connectSignaling() {
    if (intentionallyStopped) return
    reconnectJob?.cancel()
    CallSessionState.setConnection(ConnectionStatus.CONNECTING)
    updateNotification("Connecting to laptop...")

    signaling?.disconnect()
    signaling = SignalingClient(
      onConnected = {
        scope.launch {
          CallSessionState.setConnection(ConnectionStatus.CONNECTING)
        }
      },
      onDisconnected = { code, reason ->
        scope.launch {
          if (code == 4001) {
            CallSessionState.setConnection(ConnectionStatus.AUTH_ERROR, error = "Pairing token rejected")
            updateNotification("Auth failed — re-pair with QR code")
            return@launch
          }
          if (code == 4000) {
            // Replaced by a newer session; don't fight it in a loop
            return@launch
          }
          CallSessionState.setConnection(ConnectionStatus.DISCONNECTED, error = reason)
          updateNotification("Reconnecting to laptop...")
          if (CallSessionState.call.value.callState != UiCallState.IDLE) {
            endLocalCall(sendToServer = false)
          }
          scheduleReconnect()
        }
      },
      onMessage = { env ->
        scope.launch { handleServerMessage(env) }
      },
    )
    signaling?.connect(settings.wsUrl, settings.token, settings.certPin)
  }

  private fun scheduleReconnect() {
    if (intentionallyStopped) return
    reconnectJob?.cancel()
    reconnectJob = scope.launch {
      delay(3000)
      if (!intentionallyStopped) connectSignaling()
    }
  }

  private suspend fun handleServerMessage(env: WireEnvelope) {
    val p = env.payload
    when (env.type) {
      "auth.ok" -> {
        val serverName = p["serverName"]?.jsonPrimitive?.contentOrNull ?: "Laptop"
        CallSessionState.setConnection(ConnectionStatus.CONNECTED, serverName = serverName)
        (application as AiCallerApp).settingsStore.saveServerName(serverName)
        updateNotification("Ready • Connected to $serverName")
      }

      "call.ring" -> {
        settings = (application as AiCallerApp).settingsStore.settings.first()
        val callId = env.callId ?: p["callId"]?.jsonPrimitive?.contentOrNull ?: return
        val callerName = p["callerName"]?.jsonPrimitive?.contentOrNull
          ?: settings.callerNameOverride.ifBlank { "Jarvis" }
        val title = p["title"]?.jsonPrimitive?.contentOrNull ?: "AI Task Update"
        val summary = p["summary"]?.jsonPrimitive?.contentOrNull ?: ""
        val question = p["question"]?.jsonPrimitive?.contentOrNull
        triggerIncomingCall(callId, callerName, title, summary, question, isTestRing = false)
      }

      "call.cancel" -> {
        if (env.callId == CallSessionState.call.value.callId) {
          endLocalCall(sendToServer = false)
        }
      }

      "rtc.offer" -> {
        val sdp = p["sdp"]?.jsonPrimitive?.contentOrNull ?: return
        webrtc?.handleRemoteOffer(sdp)
      }

      "rtc.ice" -> {
        val candidate = p["candidate"]?.jsonPrimitive?.contentOrNull ?: return
        val sdpMid = p["sdpMid"]?.jsonPrimitive?.contentOrNull
        val idx = p["sdpMLineIndex"]?.jsonPrimitive?.intOrNull ?: 0
        webrtc?.addRemoteIceCandidate(candidate, sdpMid, idx)
      }

      "call.transcript" -> {
        val speaker = p["speaker"]?.jsonPrimitive?.contentOrNull ?: "ai"
        val text = p["text"]?.jsonPrimitive?.contentOrNull ?: return
        CallSessionState.addTranscript(speaker, text)
      }

      "call.state" -> {
        val aiState = p["aiState"]?.jsonPrimitive?.contentOrNull ?: "listening"
        CallSessionState.setAiState(aiState)
      }

      "call.end" -> {
        endLocalCall(sendToServer = false)
      }
    }
  }

  private fun triggerIncomingCall(
    callId: String,
    callerName: String,
    title: String,
    summary: String,
    question: String?,
    isTestRing: Boolean,
  ) {
    acquireCallWakeLock()
    CallSessionState.startRinging(callId, callerName, title, summary, question, isTestRing)
    ringtone.startRinging(settings.ringtonePath, settings.overrideSilentMode)
    if (!settings.suppressCallNotification) {
      postIncomingCallNotification(callerName, title)
    }

    // Launch CallActivity directly too (works reliably when app has overlay/FSI while doom-scrolling)
    runCatching {
      val launchIntent = Intent(this, CallActivity::class.java).apply {
        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
      }
      startActivity(launchIntent)
    }

    ringTimeoutJob?.cancel()
    ringTimeoutJob = scope.launch {
      delay(45_000)
      if (CallSessionState.call.value.callState == UiCallState.RINGING) {
        endLocalCall(sendToServer = false)
      }
    }
  }

  fun acceptCurrentCall() {
    val current = CallSessionState.call.value
    if (current.callState != UiCallState.RINGING) return

    ringTimeoutJob?.cancel()
    ringtone.stop()
    cancelIncomingNotification()
    ActiveCallService.start(this, current.callerName)
    audioRouter.enterCallMode(speakerOn = current.isSpeakerOn)

    if (current.isTestRing) {
      CallSessionState.markActive()
      CallSessionState.setAiState("speaking")
      CallSessionState.addTranscript("ai", "Hey! The dentist clinic website is ready. Want me to change anything?")
      scope.launch {
        delay(2200)
        if (CallSessionState.call.value.isTestRing && CallSessionState.call.value.callState == UiCallState.ACTIVE) {
          CallSessionState.setAiState("listening")
        }
      }
      return
    }

    CallSessionState.markConnecting()
    webrtc?.close()
    webrtc = WebRtcManager(
      context = this,
      forceSoftwareAec = settings.forceSoftwareAec,
      onLocalIceCandidate = { cand, mid, idx ->
        signaling?.send(
          makeEnvelope(
            "rtc.ice",
            current.callId,
            buildJsonObject {
              put("candidate", cand)
              put("sdpMid", mid ?: "0")
              put("sdpMLineIndex", idx)
            },
          ),
        )
      },
      onAnswerCreated = { sdp ->
        signaling?.send(
          makeEnvelope(
            "rtc.answer",
            current.callId,
            buildJsonObject { put("sdp", sdp) },
          ),
        )
      },
      onConnected = {
        scope.launch { CallSessionState.markActive() }
      },
      onDisconnected = {
        scope.launch { endLocalCall(sendToServer = false) }
      },
    ).also { it.initialize() }

    signaling?.send(makeEnvelope("call.accept", current.callId))
  }

  fun declineCurrentCall(reason: String = "user_declined", reply: String? = null) {
    val current = CallSessionState.call.value
    if (current.callState == UiCallState.IDLE) return
    if (!current.isTestRing) {
      signaling?.send(
        makeEnvelope(
          "call.decline",
          current.callId,
          buildJsonObject {
            put("reason", reason)
            if (!reply.isNullOrBlank()) put("reply", reply)
          },
        ),
      )
    }
    endLocalCall(sendToServer = false)
  }

  fun hangupCurrentCall() {
    endLocalCall(sendToServer = true)
  }

  fun toggleMute() {
    val next = !CallSessionState.call.value.isMuted
    CallSessionState.setMuted(next)
    webrtc?.setMuted(next)
  }

  fun toggleSpeaker() {
    val next = !CallSessionState.call.value.isSpeakerOn
    CallSessionState.setSpeaker(next)
    audioRouter.setSpeakerphone(next)
  }

  private fun endLocalCall(sendToServer: Boolean) {
    val current = CallSessionState.call.value
    if (sendToServer && !current.isTestRing && current.callId.isNotBlank()) {
      signaling?.send(
        makeEnvelope("call.end", current.callId, buildJsonObject { put("reason", "user_hangup") }),
      )
    }
    ringTimeoutJob?.cancel()
    ringtone.stop()
    cancelIncomingNotification()
    webrtc?.close()
    webrtc = null
    audioRouter.leaveCallMode()
    ActiveCallService.stop(this)
    releaseCallWakeLock()
    CallSessionState.resetCall()
  }

  private fun postIncomingCallNotification(callerName: String, title: String) {
    val fullScreenIntent = Intent(this, CallActivity::class.java).apply {
      addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)
    }
    val fsiPending = PendingIntent.getActivity(
      this, 100, fullScreenIntent,
      PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )
    val acceptPending = PendingIntent.getService(
      this, 101, Intent(this, ListenerService::class.java).setAction(ACTION_ACCEPT),
      PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )
    val declinePending = PendingIntent.getService(
      this, 102, Intent(this, ListenerService::class.java).setAction(ACTION_DECLINE),
      PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )

    val notification = NotificationCompat.Builder(this, AiCallerApp.CHANNEL_INCOMING_CALL)
      .setSmallIcon(R.drawable.ic_stat_call)
      .setContentTitle(callerName)
      .setContentText(title)
      .setPriority(NotificationCompat.PRIORITY_MAX)
      .setCategory(NotificationCompat.CATEGORY_CALL)
      .setOngoing(true)
      .setAutoCancel(false)
      .setFullScreenIntent(fsiPending, true)
      .setContentIntent(fsiPending)
      .addAction(0, "Decline", declinePending)
      .addAction(0, "Answer", acceptPending)
      .build()

    getSystemService(NotificationManager::class.java).notify(NOTIF_INCOMING_ID, notification)
  }

  private fun cancelIncomingNotification() {
    getSystemService(NotificationManager::class.java).cancel(NOTIF_INCOMING_ID)
  }

  private fun buildListenerNotification(text: String): Notification {
    val openIntent = PendingIntent.getActivity(
      this, 1, Intent(this, MainActivity::class.java),
      PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )
    val stopIntent = PendingIntent.getService(
      this, 2, Intent(this, ListenerService::class.java).setAction(ACTION_STOP),
      PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )
    return NotificationCompat.Builder(this, AiCallerApp.CHANNEL_LISTENER)
      .setSmallIcon(R.drawable.ic_stat_call)
      .setContentTitle("AI Caller")
      .setContentText(text)
      .setOngoing(true)
      .setContentIntent(openIntent)
      .addAction(0, "Pause", stopIntent)
      .build()
  }

  private fun startForegroundListener(text: String) {
    val notification = buildListenerNotification(text)
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
      ServiceCompat.startForeground(this, NOTIF_LISTENER_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
    } else {
      startForeground(NOTIF_LISTENER_ID, notification)
    }
  }

  private fun updateNotification(text: String) {
    getSystemService(NotificationManager::class.java).notify(NOTIF_LISTENER_ID, buildListenerNotification(text))
  }

  private fun acquireWifiLock() {
    runCatching {
      val wm = applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager
      val mode = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
        WifiManager.WIFI_MODE_FULL_LOW_LATENCY
      } else {
        @Suppress("DEPRECATION")
        WifiManager.WIFI_MODE_FULL_HIGH_PERF
      }
      wifiLock = wm.createWifiLock(mode, "AICaller:WifiLock").apply {
        setReferenceCounted(false)
        acquire()
      }
    }
  }

  private fun acquireCallWakeLock() {
    releaseCallWakeLock()
    val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
    @Suppress("DEPRECATION")
    wakeLock = pm.newWakeLock(
      PowerManager.FULL_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP or PowerManager.ON_AFTER_RELEASE,
      "AICaller:RingWakeLock",
    ).apply {
      setReferenceCounted(false)
      acquire(60_000L)
    }
  }

  private fun releaseCallWakeLock() {
    runCatching { wakeLock?.takeIf { it.isHeld }?.release() }
    wakeLock = null
  }

  private fun stopAll() {
    reconnectJob?.cancel()
    endLocalCall(sendToServer = false)
    signaling?.disconnect()
    signaling = null
    runCatching { wifiLock?.takeIf { it.isHeld }?.release() }
    wifiLock = null
    CallSessionState.setConnection(ConnectionStatus.DISCONNECTED)
  }

  companion object {
    const val ACTION_START = "com.example.aicaller.START"
    const val ACTION_STOP = "com.example.aicaller.STOP"
    const val ACTION_ACCEPT = "com.example.aicaller.ACCEPT"
    const val ACTION_DECLINE = "com.example.aicaller.DECLINE"
    const val ACTION_HANGUP = "com.example.aicaller.HANGUP"
    const val ACTION_TEST_RING = "com.example.aicaller.TEST_RING"

    private const val NOTIF_LISTENER_ID = 1001
    private const val NOTIF_INCOMING_ID = 1002

    @Volatile
    var instance: ListenerService? = null
      private set

    fun start(context: Context) {
      val intent = Intent(context, ListenerService::class.java).setAction(ACTION_START)
      if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
        context.startForegroundService(intent)
      } else {
        context.startService(intent)
      }
    }

    fun triggerTestRing(context: Context) {
      val intent = Intent(context, ListenerService::class.java).setAction(ACTION_TEST_RING)
      if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
        context.startForegroundService(intent)
      } else {
        context.startService(intent)
      }
    }

    fun stop(context: Context) {
      context.startService(Intent(context, ListenerService::class.java).setAction(ACTION_STOP))
    }
  }
}
