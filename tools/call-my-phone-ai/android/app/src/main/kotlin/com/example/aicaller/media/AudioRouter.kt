package com.example.aicaller.media

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.os.Build

class AudioRouter(context: Context) {
  private val audioManager = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
  private var previousMode: Int = AudioManager.MODE_NORMAL
  private var previousSpeaker: Boolean = false
  private var focusRequest: AudioFocusRequest? = null
  private var active = false

  fun enterCallMode(speakerOn: Boolean) {
    if (!active) {
      previousMode = audioManager.mode
      @Suppress("DEPRECATION")
      previousSpeaker = audioManager.isSpeakerphoneOn
      active = true
    }

    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
      val req = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_EXCLUSIVE)
        .setAudioAttributes(
          AudioAttributes.Builder()
            .setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION)
            .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
            .build(),
        )
        .build()
      focusRequest = req
      audioManager.requestAudioFocus(req)
    }

    // Critical for Xiaomi/Poco HyperOS: forces hardware AEC path on VoIP calls
    audioManager.mode = AudioManager.MODE_IN_COMMUNICATION
    setSpeakerphone(speakerOn)
  }

  fun setSpeakerphone(on: Boolean) {
    @Suppress("DEPRECATION")
    audioManager.isSpeakerphoneOn = on
  }

  fun leaveCallMode() {
    if (!active) return
    active = false
    @Suppress("DEPRECATION")
    audioManager.isSpeakerphoneOn = previousSpeaker
    audioManager.mode = previousMode
    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
      focusRequest?.let { audioManager.abandonAudioFocusRequest(it) }
      focusRequest = null
    }
  }
}
