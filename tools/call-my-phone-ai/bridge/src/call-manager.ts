import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { DATA_DIR, type BridgeConfig } from "./config.js";
import {
  makeMessage,
  type CallRecord,
  type CallState,
  type TriggerCallRequest,
  type WireEnvelope,
} from "./protocol.js";
import { AgyHybridVoiceProvider } from "./voice/agy-hybrid.js";
import { LoopbackVoiceProvider } from "./voice/loopback-provider.js";
import { OpenAiCompatVoiceProvider } from "./voice/openai-compat.js";
import type { VoiceProvider } from "./voice/provider.js";
import { BridgeWebRtcPeer } from "./webrtc/peer.js";

const TERMINAL_STATES = new Set<CallState>([
  "DECLINED",
  "MISSED",
  "CANCELLED",
  "FAILED_OFFLINE",
  "FAILED_RTC",
  "ENDED",
]);

export class CallManager {
  private readonly calls = new Map<string, CallRecord>();
  private readonly waiters = new Map<string, Array<(rec: CallRecord) => void>>();
  private activeCallId: string | null = null;
  private rtcPeer: BridgeWebRtcPeer | null = null;
  private voice: VoiceProvider | null = null;
  private ringTimer: NodeJS.Timeout | null = null;
  private rtcTimer: NodeJS.Timeout | null = null;
  private maxCallTimer: NodeJS.Timeout | null = null;
  private sendToPhoneFn: ((msg: WireEnvelope<Record<string, unknown>>) => boolean) | null = null;
  private isPhoneConnectedFn: (() => boolean) | null = null;

  constructor(private readonly config: BridgeConfig) {}

  attachSignaling(
    sendToPhone: (msg: WireEnvelope<Record<string, unknown>>) => boolean,
    isPhoneConnected: () => boolean,
  ): void {
    this.sendToPhoneFn = sendToPhone;
    this.isPhoneConnectedFn = isPhoneConnected;
  }

  getActiveCallId(): string | null {
    return this.activeCallId;
  }

  getCall(callId: string): CallRecord | undefined {
    return this.calls.get(callId);
  }

  listCalls(): CallRecord[] {
    return Array.from(this.calls.values()).sort((a, b) => b.createdAt - a.createdAt);
  }

  isPhoneConnected(): boolean {
    return this.isPhoneConnectedFn?.() ?? false;
  }

  async triggerCall(req: TriggerCallRequest): Promise<CallRecord> {
    if (this.activeCallId) {
      const existing = this.calls.get(this.activeCallId);
      if (existing) {
        throw new Error(`Call already active (${existing.callId}, state=${existing.state}). Cancel or wait first.`);
      }
    }

    const callId = crypto.randomBytes(6).toString("hex");
    const rec: CallRecord = {
      callId,
      state: "IDLE",
      callerName: req.callerName ?? this.config.defaultCallerName,
      title: req.title,
      summary: req.summary,
      question: req.question,
      urgency: req.urgency,
      createdAt: Date.now(),
      transcript: [],
    };
    this.calls.set(callId, rec);

    if (!this.isPhoneConnected()) {
      this.finishCall(callId, "FAILED_OFFLINE", "phone_not_connected");
      return rec;
    }

    this.activeCallId = callId;
    rec.state = "RINGING";

    const sent = this.sendToPhone(
      makeMessage(
        "call.ring",
        {
          callId,
          callerName: rec.callerName,
          title: rec.title,
          summary: rec.summary,
          question: rec.question ?? null,
          urgency: rec.urgency,
          expiresAt: Date.now() + this.config.ringTimeoutSec * 1000,
        },
        callId,
      ),
    );

    if (!sent) {
      this.finishCall(callId, "FAILED_OFFLINE", "send_failed");
      return rec;
    }

    console.log(`[call ${callId}] RINGING -> ${rec.callerName} | "${rec.title}"`);

    // Pre-warm audio-worker + warm agy CLI + opening greeting TTS WHILE the phone rings!
    const prewarmProvider = this.createVoiceProvider();
    this.voice = prewarmProvider;
    if (prewarmProvider.prepare) {
      void prewarmProvider
        .prepare({
          callId: rec.callId,
          callerName: rec.callerName,
          title: rec.title,
          summary: rec.summary,
          question: rec.question,
        })
        .catch((err) => {
          console.error(`[call ${callId}] Pre-warm failed:`, err);
        });
    }

    this.ringTimer = setTimeout(() => {
      if (this.activeCallId === callId && rec.state === "RINGING") {
        this.sendToPhone(makeMessage("call.cancel", { callId, reason: "timeout" }, callId));
        this.finishCall(callId, "MISSED", "ring_timeout");
      }
    }, this.config.ringTimeoutSec * 1000);

    if (req.wait) {
      return this.waitForCompletion(callId, req.waitTimeoutSec);
    }
    return rec;
  }

  async cancelCall(callId?: string, reason = "caller_cancelled"): Promise<CallRecord | null> {
    const targetId = callId ?? this.activeCallId;
    if (!targetId) return null;
    const rec = this.calls.get(targetId);
    if (!rec) return null;
    if (TERMINAL_STATES.has(rec.state)) return rec;

    if (rec.state === "RINGING") {
      this.sendToPhone(makeMessage("call.cancel", { callId: targetId, reason }, targetId));
      await this.finishCall(targetId, "CANCELLED", reason);
    } else {
      this.sendToPhone(makeMessage("call.end", { callId: targetId, reason }, targetId));
      await this.finishCall(targetId, "ENDED", reason);
    }
    return rec;
  }

  async handlePhoneMessage(msg: WireEnvelope<Record<string, unknown>>): Promise<void> {
    const callId = msg.callId ?? (typeof msg.payload.callId === "string" ? msg.payload.callId : undefined);
    if (!callId || callId !== this.activeCallId) return;
    const rec = this.calls.get(callId);
    if (!rec) return;

    switch (msg.type) {
      case "call.accept": {
        if (rec.state !== "RINGING") return;
        this.clearRingTimer();
        rec.state = "CONNECTING";
        rec.acceptedAt = Date.now();
        console.log(`[call ${callId}] ACCEPTED — negotiating WebRTC...`);
        await this.startWebRtc(callId);
        break;
      }

      case "call.decline": {
        if (rec.state !== "RINGING") return;
        const reason = typeof msg.payload.reason === "string" ? msg.payload.reason : "user_declined";
        if (typeof msg.payload.reply === "string" && msg.payload.reply.trim()) {
          rec.userReply = msg.payload.reply.trim();
        }
        await this.finishCall(callId, "DECLINED", reason);
        break;
      }

      case "rtc.answer": {
        const sdp = typeof msg.payload.sdp === "string" ? msg.payload.sdp : "";
        if (sdp && this.rtcPeer) {
          await this.rtcPeer.setAnswerSdp(sdp);
        }
        break;
      }

      case "rtc.ice": {
        const candidate = typeof msg.payload.candidate === "string" ? msg.payload.candidate : "";
        const sdpMid = typeof msg.payload.sdpMid === "string" ? msg.payload.sdpMid : null;
        const sdpMLineIndex = typeof msg.payload.sdpMLineIndex === "number" ? msg.payload.sdpMLineIndex : null;
        if (candidate && this.rtcPeer) {
          await this.rtcPeer.addRemoteIceCandidate(candidate, sdpMid, sdpMLineIndex);
        }
        break;
      }

      case "call.end": {
        const reason = typeof msg.payload.reason === "string" ? msg.payload.reason : "phone_hangup";
        await this.finishCall(callId, "ENDED", reason);
        break;
      }
    }
  }

  async handlePhoneDisconnected(): Promise<void> {
    if (!this.activeCallId) return;
    const rec = this.calls.get(this.activeCallId);
    if (!rec) return;
    if (rec.state === "ACTIVE" || rec.state === "CONNECTING") {
      await this.finishCall(rec.callId, "ENDED", "phone_disconnected");
    }
  }

  waitForCompletion(callId: string, timeoutSec: number): Promise<CallRecord> {
    const rec = this.calls.get(callId);
    if (!rec || TERMINAL_STATES.has(rec.state)) {
      return Promise.resolve(rec!);
    }
    return new Promise((resolve) => {
      const list = this.waiters.get(callId) ?? [];
      const timer = setTimeout(() => {
        resolve(this.calls.get(callId)!);
      }, timeoutSec * 1000);
      list.push((doneRec) => {
        clearTimeout(timer);
        resolve(doneRec);
      });
      this.waiters.set(callId, list);
    });
  }

  private async startWebRtc(callId: string): Promise<void> {
    this.rtcTimer = setTimeout(() => {
      if (this.activeCallId === callId && this.calls.get(callId)?.state === "CONNECTING") {
        this.sendToPhone(makeMessage("call.end", { callId, reason: "rtc_timeout" }, callId));
        void this.finishCall(callId, "FAILED_RTC", "rtc_timeout");
      }
    }, 12_000);

    const peer = new BridgeWebRtcPeer(this.config.rtcUdpMin, this.config.rtcUdpMax, {
      onIceCandidate: (c) => {
        this.sendToPhone(makeMessage("rtc.ice", { callId, ...c }, callId));
      },
      onConnected: () => {
        if (this.activeCallId !== callId) return;
        this.clearRtcTimer();
        const rec = this.calls.get(callId);
        if (!rec) return;
        rec.state = "ACTIVE";
        console.log(`[call ${callId}] ACTIVE — WebRTC audio connected (${this.config.voiceProvider})`);

        this.maxCallTimer = setTimeout(() => {
          if (this.activeCallId === callId) {
            this.sendToPhone(makeMessage("call.end", { callId, reason: "max_duration" }, callId));
            void this.finishCall(callId, "ENDED", "max_duration");
          }
        }, this.config.maxCallDurationSec * 1000);

        void this.startVoice(rec);
      },
      onDisconnected: (reason) => {
        if (this.activeCallId === callId) {
          void this.finishCall(callId, "ENDED", reason);
        }
      },
      onUserPcm48k: (samples) => {
        this.voice?.pushUserPcm48k(samples);
      },
    });
    this.rtcPeer = peer;

    try {
      const offerSdp = await peer.createOfferSdp();
      this.sendToPhone(makeMessage("rtc.offer", { callId, sdp: offerSdp }, callId));
    } catch (err) {
      console.error(`[call ${callId}] Failed to create WebRTC offer:`, err);
      await this.finishCall(callId, "FAILED_RTC", "offer_failed");
    }
  }

  private async startVoice(rec: CallRecord): Promise<void> {
    const provider = this.voice ?? this.createVoiceProvider();
    this.voice = provider;

    try {
      await provider.start(
        {
          callId: rec.callId,
          callerName: rec.callerName,
          title: rec.title,
          summary: rec.summary,
          question: rec.question,
        },
        {
          onAiPcm48k: (samples) => this.rtcPeer?.enqueueAiPcm48k(samples),
          onFlushOutput: () => this.rtcPeer?.flushAiAudio(),
          getQueuedAudioMs: () => this.rtcPeer?.getQueuedAudioMs() ?? 0,
          onTranscript: (speaker, text, final) => {
            rec.transcript.push({ speaker, text, final, ts: Date.now() });
            if (speaker === "user" && final) rec.userReply = text;
            this.sendToPhone(
              makeMessage("call.transcript", { callId: rec.callId, speaker, text, final }, rec.callId),
            );
          },
          onAiState: (aiState) => {
            this.sendToPhone(makeMessage("call.state", { callId: rec.callId, aiState }, rec.callId));
          },
          onRequestEndCall: (decision, reason) => {
            rec.decision = decision;
            this.sendToPhone(makeMessage("call.end", { callId: rec.callId, reason }, rec.callId));
            void this.finishCall(rec.callId, "ENDED", reason);
          },
        },
      );
    } catch (err) {
      console.error(`[call ${rec.callId}] Voice provider (${provider.name}) failed to start:`, err);
      this.sendToPhone(
        makeMessage(
          "call.transcript",
          {
            callId: rec.callId,
            speaker: "ai",
            text: `Voice engine error: ${(err as Error).message}`,
            final: true,
          },
          rec.callId,
        ),
      );
    }
  }

  private createVoiceProvider(): VoiceProvider {
    if (this.config.voiceProvider === "agy-hybrid") {
      return new AgyHybridVoiceProvider({
        agyBin: this.config.agyBin,
        agyModel: this.config.agyModel,
        audioWorkerUrl: this.config.audioWorkerUrl,
      });
    }
    if (this.config.voiceProvider === "openai-compat") {
      return new OpenAiCompatVoiceProvider({
        baseUrl: this.config.llmBaseUrl,
        apiKey: this.config.llmApiKey,
        model: this.config.llmModel,
        audioWorkerUrl: this.config.audioWorkerUrl,
      });
    }
    return new LoopbackVoiceProvider();
  }

  private async finishCall(callId: string, state: CallState, reason: string): Promise<void> {
    const rec = this.calls.get(callId);
    if (!rec || TERMINAL_STATES.has(rec.state)) return;

    this.clearRingTimer();
    this.clearRtcTimer();
    this.clearMaxCallTimer();

    rec.state = state;
    rec.endReason = reason;
    rec.endedAt = Date.now();

    if (this.activeCallId === callId) {
      this.activeCallId = null;
    }

    if (this.voice) {
      const voiceRes = await this.voice.stop(reason);
      if (voiceRes.decision && !rec.decision) rec.decision = voiceRes.decision;
      if (voiceRes.userReply && !rec.userReply) rec.userReply = voiceRes.userReply;
      this.voice = null;
    }

    if (this.rtcPeer) {
      this.rtcPeer.close();
      this.rtcPeer = null;
    }

    this.persistCallRecord(rec);
    console.log(`[call ${callId}] ${state} (${reason})`);

    const list = this.waiters.get(callId) ?? [];
    this.waiters.delete(callId);
    for (const fn of list) fn(rec);
  }

  private persistCallRecord(rec: CallRecord): void {
    try {
      const dir = path.join(DATA_DIR, "calls");
      fs.mkdirSync(dir, { recursive: true });
      fs.writeFileSync(path.join(dir, `${rec.callId}.json`), JSON.stringify(rec, null, 2), "utf8");
    } catch {
      // non-fatal
    }
  }

  private sendToPhone(msg: WireEnvelope<Record<string, unknown>>): boolean {
    return this.sendToPhoneFn?.(msg) ?? false;
  }

  private clearRingTimer(): void {
    if (this.ringTimer) {
      clearTimeout(this.ringTimer);
      this.ringTimer = null;
    }
  }

  private clearRtcTimer(): void {
    if (this.rtcTimer) {
      clearTimeout(this.rtcTimer);
      this.rtcTimer = null;
    }
  }

  private clearMaxCallTimer(): void {
    if (this.maxCallTimer) {
      clearTimeout(this.maxCallTimer);
      this.maxCallTimer = null;
    }
  }
}
