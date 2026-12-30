package com.example.aicaller

import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.os.Build
import com.example.aicaller.data.SettingsStore

class AiCallerApp : Application() {
  lateinit var settingsStore: SettingsStore
    private set

  override fun onCreate() {
    super.onCreate()
    settingsStore = SettingsStore(this)
    createNotificationChannels()
  }

  private fun createNotificationChannels() {
    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
    val nm = getSystemService(NotificationManager::class.java)

    val listenerChannel = NotificationChannel(
      CHANNEL_LISTENER,
      "AI Caller Connection",
      NotificationManager.IMPORTANCE_LOW,
    ).apply {
      description = "Keeps the laptop call listener ready while minimized."
      setShowBadge(false)
    }

    val incomingChannel = NotificationChannel(
      CHANNEL_INCOMING_CALL,
      "Incoming AI Calls",
      NotificationManager.IMPORTANCE_HIGH,
    ).apply {
      description = "Full-screen alert when your AI calls you."
      setSound(null, null) // RingtoneController handles custom MP3/looping audio
      enableVibration(false)
      lockscreenVisibility = android.app.Notification.VISIBILITY_PUBLIC
    }

    val activeChannel = NotificationChannel(
      CHANNEL_ACTIVE_CALL,
      "Active AI Call",
      NotificationManager.IMPORTANCE_DEFAULT,
    ).apply {
      description = "Ongoing AI voice call notification."
      setSound(null, null)
    }

    nm.createNotificationChannel(listenerChannel)
    nm.createNotificationChannel(incomingChannel)
    nm.createNotificationChannel(activeChannel)
  }

  companion object {
    const val CHANNEL_LISTENER = "ai_caller_listener"
    const val CHANNEL_INCOMING_CALL = "ai_caller_incoming"
    const val CHANNEL_ACTIVE_CALL = "ai_caller_active"
  }
}
