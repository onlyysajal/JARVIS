package com.example.aicaller

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update

enum class ConnectionStatus {
  DISCONNECTED,
  CONNECTING,
  CONNECTED,
  AUTH_ERROR,
}

enum class UiCallState {
  IDLE,
  RINGING,
  CONNECTING,
  ACTIVE,
}

data class TranscriptEntry(
  val speaker: String,
  val text: String,
  val ts: Long = System.currentTimeMillis(),
)

data class ActiveCallUi(
  val callId: String = "",
  val callerName: String = "Jarvis",
  val title: String = "",
  val summary: String = "",
  val question: String? = null,
  val isTestRing: Boolean = false,
  val callState: UiCallState = UiCallState.IDLE,
  val aiState: String = "listening", // listening | thinking | speaking
  val isMuted: Boolean = false,
  val isSpeakerOn: Boolean = true,
  val startedAtMs: Long = 0L,
  val transcript: List<TranscriptEntry> = emptyList(),
)

object CallSessionState {
  private val _connection = MutableStateFlow(ConnectionStatus.DISCONNECTED)
  val connection: StateFlow<ConnectionStatus> = _connection.asStateFlow()

  private val _connectedServer = MutableStateFlow("")
  val connectedServer: StateFlow<String> = _connectedServer.asStateFlow()

  private val _lastError = MutableStateFlow<String?>(null)
  val lastError: StateFlow<String?> = _lastError.asStateFlow()

  private val _call = MutableStateFlow(ActiveCallUi())
  val call: StateFlow<ActiveCallUi> = _call.asStateFlow()

  fun setConnection(status: ConnectionStatus, serverName: String? = null, error: String? = null) {
    _connection.value = status
    if (serverName != null) _connectedServer.value = serverName
    _lastError.value = error
  }

  fun startRinging(
    callId: String,
    callerName: String,
    title: String,
    summary: String,
    question: String?,
    isTestRing: Boolean = false,
  ) {
    _call.value = ActiveCallUi(
      callId = callId,
      callerName = callerName,
      title = title,
      summary = summary,
      question = question,
      isTestRing = isTestRing,
      callState = UiCallState.RINGING,
      aiState = "listening",
      isMuted = false,
      isSpeakerOn = true,
      startedAtMs = 0L,
      transcript = emptyList(),
    )
  }

  fun markConnecting() {
    _call.update { it.copy(callState = UiCallState.CONNECTING) }
  }

  fun markActive() {
    _call.update {
      it.copy(
        callState = UiCallState.ACTIVE,
        startedAtMs = if (it.startedAtMs == 0L) System.currentTimeMillis() else it.startedAtMs,
      )
    }
  }

  fun setAiState(state: String) {
    _call.update { it.copy(aiState = state) }
  }

  fun setMuted(muted: Boolean) {
    _call.update { it.copy(isMuted = muted) }
  }

  fun setSpeaker(on: Boolean) {
    _call.update { it.copy(isSpeakerOn = on) }
  }

  fun addTranscript(speaker: String, text: String) {
    _call.update { it.copy(transcript = (it.transcript + TranscriptEntry(speaker, text)).takeLast(16)) }
  }

  fun resetCall() {
    _call.value = ActiveCallUi()
  }
}
