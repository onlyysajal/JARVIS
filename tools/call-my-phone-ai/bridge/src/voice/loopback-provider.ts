import { generateConnectChime48k } from "../webrtc/resample.js";
import type { VoiceCallbacks, VoiceCallContext, VoiceProvider, VoiceResult } from "./provider.js";

/**
 * Zero-cost loopback test provider.
 * Plays a soft connect chime and echoes your microphone back with a short ~180 ms delay
 * so you can verify WebRTC, lock-screen ringing, volume, and acoustic echo cancellation
 * before wiring up STT/TTS or `agy`.
 */
export class LoopbackVoiceProvider implements VoiceProvider {
  readonly name = "loopback";
  private callbacks: VoiceCallbacks | null = null;
  private echoTimer: NodeJS.Timeout | null = null;
  private echoBuffer: Int16Array[] = [];
  private active = false;

  async start(ctx: VoiceCallContext, callbacks: VoiceCallbacks): Promise<void> {
    this.callbacks = callbacks;
    this.active = true;
    this.echoBuffer = [];

    callbacks.onAiState("speaking");
    callbacks.onAiPcm48k(generateConnectChime48k());
    callbacks.onTranscript("ai", `[Loopback] Connected as ${ctx.callerName}. Speak to test echo & AEC!`, true);

    this.echoTimer = setInterval(() => {
      if (!this.active || !this.callbacks) return;
      const chunk = this.echoBuffer.shift();
      if (chunk) {
        this.callbacks.onAiPcm48k(chunk);
      }
    }, 20);

    setTimeout(() => {
      if (this.active) this.callbacks?.onAiState("listening");
    }, 350);
  }

  pushUserPcm48k(samples: Int16Array): void {
    if (!this.active) return;
    // Keep ~180 ms delay (9 frames of 20 ms) before echoing back
    if (this.echoBuffer.length > 40) this.echoBuffer.shift();
    this.echoBuffer.push(samples);
  }

  async stop(_reason: string): Promise<VoiceResult> {
    this.active = false;
    if (this.echoTimer) {
      clearInterval(this.echoTimer);
      this.echoTimer = null;
    }
    this.echoBuffer = [];
    this.callbacks = null;
    return {};
  }
}
