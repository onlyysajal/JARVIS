package com.example.aicaller.media

import android.content.Context
import org.webrtc.AudioSource
import org.webrtc.AudioTrack
import org.webrtc.DataChannel
import org.webrtc.IceCandidate
import org.webrtc.MediaConstraints
import org.webrtc.MediaStream
import org.webrtc.PeerConnection
import org.webrtc.PeerConnectionFactory
import org.webrtc.RtpReceiver
import org.webrtc.SdpObserver
import org.webrtc.SessionDescription
import org.webrtc.audio.JavaAudioDeviceModule

class WebRtcManager(
  private val context: Context,
  private val forceSoftwareAec: Boolean,
  private val onLocalIceCandidate: (candidate: String, sdpMid: String?, sdpMLineIndex: Int) -> Unit,
  private val onAnswerCreated: (sdp: String) -> Unit,
  private val onConnected: () -> Unit,
  private val onDisconnected: () -> Unit,
) {
  private var factory: PeerConnectionFactory? = null
  private var peerConnection: PeerConnection? = null
  private var audioSource: AudioSource? = null
  private var localAudioTrack: AudioTrack? = null
  private var closed = false

  fun initialize() {
    PeerConnectionFactory.initialize(
      PeerConnectionFactory.InitializationOptions.builder(context)
        .createInitializationOptions(),
    )

    val useHwAec = !forceSoftwareAec && JavaAudioDeviceModule.isBuiltInAcousticEchoCancelerSupported()
    val useHwNs = !forceSoftwareAec && JavaAudioDeviceModule.isBuiltInNoiseSuppressorSupported()

    val adm = JavaAudioDeviceModule.builder(context)
      .setUseHardwareAcousticEchoCanceler(useHwAec)
      .setUseHardwareNoiseSuppressor(useHwNs)
      .createAudioDeviceModule()

    factory = PeerConnectionFactory.builder()
      .setAudioDeviceModule(adm)
      .createPeerConnectionFactory()

    adm.release()

    val rtcConfig = PeerConnection.RTCConfiguration(emptyList()).apply {
      sdpSemantics = PeerConnection.SdpSemantics.UNIFIED_PLAN
    }

    peerConnection = factory?.createPeerConnection(
      rtcConfig,
      object : PeerConnection.Observer {
        override fun onSignalingChange(state: PeerConnection.SignalingState?) {}
        override fun onIceConnectionChange(state: PeerConnection.IceConnectionState?) {
          when (state) {
            PeerConnection.IceConnectionState.CONNECTED,
            PeerConnection.IceConnectionState.COMPLETED,
            -> if (!closed) onConnected()
            PeerConnection.IceConnectionState.FAILED,
            PeerConnection.IceConnectionState.CLOSED,
            -> if (!closed) onDisconnected()
            else -> {}
          }
        }
        override fun onIceConnectionReceivingChange(receiving: Boolean) {}
        override fun onIceGatheringChange(state: PeerConnection.IceGatheringState?) {}
        override fun onIceCandidate(candidate: IceCandidate?) {
          if (candidate != null && !closed) {
            onLocalIceCandidate(candidate.sdp, candidate.sdpMid, candidate.sdpMLineIndex)
          }
        }
        override fun onIceCandidatesRemoved(candidates: Array<out IceCandidate>?) {}
        override fun onAddStream(stream: MediaStream?) {}
        override fun onRemoveStream(stream: MediaStream?) {}
        override fun onDataChannel(channel: DataChannel?) {}
        override fun onRenegotiationNeeded() {}
        override fun onAddTrack(receiver: RtpReceiver?, streams: Array<out MediaStream>?) {}
      },
    )

    val audioConstraints = MediaConstraints().apply {
      mandatory.add(MediaConstraints.KeyValuePair("googEchoCancellation", "true"))
      mandatory.add(MediaConstraints.KeyValuePair("googNoiseSuppression", "true"))
      mandatory.add(MediaConstraints.KeyValuePair("googAutoGainControl", "true"))
      mandatory.add(MediaConstraints.KeyValuePair("googHighpassFilter", "true"))
    }
    audioSource = factory?.createAudioSource(audioConstraints)
    localAudioTrack = factory?.createAudioTrack("mic0", audioSource)
    localAudioTrack?.setEnabled(true)
    localAudioTrack?.let { peerConnection?.addTrack(it, listOf("ai_caller_stream")) }
  }

  fun handleRemoteOffer(offerSdp: String) {
    val pc = peerConnection ?: return
    val desc = SessionDescription(SessionDescription.Type.OFFER, offerSdp)
    pc.setRemoteDescription(
      SimpleSdpObserver(
        onSetOk = {
          pc.createAnswer(
            object : SdpObserver {
              override fun onCreateSuccess(answer: SessionDescription?) {
                if (answer == null || closed) return
                pc.setLocalDescription(
                  SimpleSdpObserver(onSetOk = { onAnswerCreated(answer.description) }),
                  answer,
                )
              }
              override fun onSetSuccess() {}
              override fun onCreateFailure(error: String?) {}
              override fun onSetFailure(error: String?) {}
            },
            MediaConstraints(),
          )
        },
      ),
      desc,
    )
  }

  fun addRemoteIceCandidate(candidate: String, sdpMid: String?, sdpMLineIndex: Int) {
    if (closed || candidate.isBlank()) return
    peerConnection?.addIceCandidate(IceCandidate(sdpMid ?: "0", sdpMLineIndex, candidate))
  }

  fun setMuted(muted: Boolean) {
    localAudioTrack?.setEnabled(!muted)
  }

  fun close() {
    if (closed) return
    closed = true
    try {
      localAudioTrack?.dispose()
      audioSource?.dispose()
      peerConnection?.close()
      peerConnection?.dispose()
      factory?.dispose()
    } catch (_: Exception) {
    }
    localAudioTrack = null
    audioSource = null
    peerConnection = null
    factory = null
  }
}

private class SimpleSdpObserver(
  private val onSetOk: () -> Unit = {},
) : SdpObserver {
  override fun onCreateSuccess(sdp: SessionDescription?) {}
  override fun onSetSuccess() = onSetOk()
  override fun onCreateFailure(error: String?) {}
  override fun onSetFailure(error: String?) {}
}
