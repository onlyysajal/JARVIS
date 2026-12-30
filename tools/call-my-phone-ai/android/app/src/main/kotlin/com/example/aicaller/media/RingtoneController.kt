package com.example.aicaller.media

import android.content.Context
import android.media.AudioAttributes
import android.media.MediaPlayer
import android.media.RingtoneManager
import android.net.Uri
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import java.io.File

class RingtoneController(private val context: Context) {
  private var player: MediaPlayer? = null
  private var vibrator: Vibrator? = null

  fun startRinging(customPath: String, overrideSilent: Boolean) {
    stop()

    val usage = if (overrideSilent) {
      AudioAttributes.USAGE_ALARM
    } else {
      AudioAttributes.USAGE_NOTIFICATION_RINGTONE
    }

    val attrs = AudioAttributes.Builder()
      .setUsage(usage)
      .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
      .build()

    try {
      val mp = MediaPlayer().apply {
        setAudioAttributes(attrs)
        isLooping = true
        val file = customPath.takeIf { it.isNotBlank() }?.let { File(it) }
        if (file != null && file.exists()) {
          setDataSource(file.absolutePath)
        } else {
          val fallback: Uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE)
            ?: RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION)
          setDataSource(context, fallback)
        }
        prepare()
        start()
      }
      player = mp
    } catch (_: Exception) {
      // Non-fatal; vibration still alerts the user
    }

    startVibration()
  }

  private fun startVibration() {
    val vib = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
      context.getSystemService(VibratorManager::class.java)?.defaultVibrator
    } else {
      @Suppress("DEPRECATION")
      context.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
    } ?: return

    vibrator = vib
    val pattern = longArrayOf(0, 600, 450, 600, 900)
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
      vib.vibrate(VibrationEffect.createWaveform(pattern, 0))
    } else {
      @Suppress("DEPRECATION")
      vib.vibrate(pattern, 0)
    }
  }

  fun stop() {
    try {
      player?.stop()
    } catch (_: Exception) {
    }
    try {
      player?.release()
    } catch (_: Exception) {
    }
    player = null

    try {
      vibrator?.cancel()
    } catch (_: Exception) {
    }
    vibrator = null
  }
}
