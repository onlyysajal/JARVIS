import { spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import readline from "node:readline";
import WebSocket from "ws";
import { downsample48kTo16k, resampleTo48k } from "../webrtc/resample.js";
import type { VoiceCallbacks, VoiceCallContext, VoiceProvider, VoiceResult } from "./provider.js";

export interface AgyHybridOptions {
  agyBin: string;
  agyModel: string;
  audioWorkerUrl: string;
}

const END_CALL_RE = /\[END_CALL:\s*(.*?)\]/i;
const SENTENCE_END_RE = /^(.*?[.!?])(?:\s+|$)/s;
const FILLER_ONLY_RE = /^(um+|uh+|hmm+|hm+|er+|ah+|eh+)[.,!?]*$/i;

/**
 * Ultra-low-latency voice brain with:
 *   1. Instant opening greeting (<0.5s after answering via Kokoro pre-warm)
 *   2. Real barge-in (flushes OpusPacer + cancels Kokoro queue + drops stale agy turn tokens)
 *   3. Filler-word filter (ignores standalone "um"/"uh"/"hmm" so it never queues bogus replies)
 *   4. Exact per-stage [latency] timestamps (sttMs, agyFirstTokenMs, ttsFirstAudioMs, totalMs)
 *   5. Exact audio-drain hangup (never clips goodbye mid-sentence)
 */
export class AgyHybridVoiceProvider implements VoiceProvider {
  readonly name = "agy-hybrid";
  private agy: ChildProcessWithoutNullStreams | null = null;
  private workerWs: WebSocket | null = null;
  private callbacks: VoiceCallbacks | null = null;
  private active = false;
  private prepared = false;
  private started = false;
  private preparePromise: Promise<void> | null = null;
  private prebufferedPcm: Int16Array[] = [];
  private prebufferedTranscripts: Array<{ speaker: "ai" | "user"; text: string; final: boolean }> = [];
  private lastUserReply = "";
  private pendingDecision: string | undefined;
  private pcm16Batch: number[] = [];
  private ttsSampleRate = 24000;
  private pendingEndCall = false;
  private awaitingAgyPriming = true;
  private drainTimer: NodeJS.Timeout | null = null;

  // Barge-in & latency tracking
  private activeTurnId = 0;
  private pendingAgyTurns: number[] = [];
  private turnStartMs = 0;
  private turnSttMs = 0;
  private turnFirstTokenMs: number | null = null;
  private turnSpeakSentMs: number | null = null;
  private turnFirstAudioLogged = false;

  constructor(private readonly opts: AgyHybridOptions) {}

  async prepare(ctx: VoiceCallContext): Promise<void> {
    if (this.preparePromise) return this.preparePromise;
    this.active = true;
    this.prepared = true;
    this.started = false;
    this.prebufferedPcm = [];
    this.prebufferedTranscripts = [];
    this.lastUserReply = "";
    this.pendingDecision = undefined;
    this.pcm16Batch = [];
    this.pendingEndCall = false;
    this.awaitingAgyPriming = true;
    this.activeTurnId = 0;
    this.pendingAgyTurns = [];

    console.log(`[agy-hybrid] Pre-warming instant greeting + warm agy CLI while ringing...`);
    this.preparePromise = (async () => {
      await this.connectAudioWorker();

      const instantGreeting = this.buildInstantGreeting(ctx);
      this.prebufferedTranscripts.push({ speaker: "ai", text: instantGreeting, final: true });
      if (this.workerWs && this.workerWs.readyState === WebSocket.OPEN) {
        this.workerWs.send(JSON.stringify({ type: "speak", text: instantGreeting }));
      }

      this.startWarmAgy();
      this.sendToAgy(this.buildSystemPrimer(ctx, instantGreeting));
    })();
    return this.preparePromise;
  }

  async start(ctx: VoiceCallContext, callbacks: VoiceCallbacks): Promise<void> {
    this.callbacks = callbacks;
    this.active = true;
    this.started = true;

    if (!this.prepared) {
      await this.prepare(ctx);
    }

    if (this.prebufferedPcm.length > 0) {
      console.log(`[agy-hybrid] Instant answer! Flushing ${this.prebufferedPcm.length} pre-buffered chunks!`);
      callbacks.onAiState("speaking");
      for (const chunk of this.prebufferedPcm) {
        callbacks.onAiPcm48k(chunk);
      }
      this.prebufferedPcm = [];
      this.scheduleListeningAfterDrain();
    } else {
      callbacks.onAiState("speaking");
    }

    for (const line of this.prebufferedTranscripts) {
      callbacks.onTranscript(line.speaker, line.text, line.final);
    }
    this.prebufferedTranscripts = [];
  }

  pushUserPcm48k(samples: Int16Array): void {
    if (!this.active || !this.started || !this.workerWs || this.workerWs.readyState !== WebSocket.OPEN) return;
    const down = downsample48kTo16k(samples);
    for (let i = 0; i < down.length; i++) {
      this.pcm16Batch.push(down[i]);
    }
    if (this.pcm16Batch.length >= 640) {
      const chunk = Int16Array.from(this.pcm16Batch);
      this.pcm16Batch.length = 0;
      this.workerWs.send(Buffer.from(chunk.buffer, chunk.byteOffset, chunk.byteLength));
    }
  }

  async stop(_reason: string): Promise<VoiceResult> {
    this.active = false;
    this.started = false;
    if (this.drainTimer) {
      clearInterval(this.drainTimer);
      this.drainTimer = null;
    }
    this.prebufferedPcm = [];
    this.prebufferedTranscripts = [];
    if (this.workerWs) {
      try {
        if (this.workerWs.readyState === WebSocket.OPEN) {
          this.workerWs.send(JSON.stringify({ type: "stop" }));
        }
        this.workerWs.close();
      } catch {
        // ignore
      }
      this.workerWs = null;
    }
    if (this.agy) {
      try {
        this.agy.kill();
      } catch {
        // ignore
      }
      this.agy = null;
    }
    return {
      decision: this.pendingDecision,
      userReply: this.lastUserReply || undefined,
    };
  }

  private cancelCurrentOutput(reason: string): void {
    if (!this.started || !this.callbacks || this.pendingEndCall) return;
    console.log(`[barge-in] Interrupting AI output (${reason})`);
    this.callbacks.onFlushOutput();
    if (this.workerWs && this.workerWs.readyState === WebSocket.OPEN) {
      this.workerWs.send(JSON.stringify({ type: "cancel_tts" }));
    }
    this.callbacks.onAiState("listening");
  }

  private buildInstantGreeting(ctx: VoiceCallContext): string {
    const cleanTitle = ctx.title.trim();
    if (!cleanTitle || /^sir,\s*your ai is calling you$/i.test(cleanTitle)) {
      return `Good day, sir. ${ctx.callerName} here, ready when you are.`;
    }
    return `Good day, sir. ${ctx.callerName} here regarding ${cleanTitle.replace(/\.$/, "")}.`;
  }

  private buildSystemPrimer(ctx: VoiceCallContext, alreadySpokenGreeting: string): string {
    return [
      `You are ${ctx.callerName}, a sharp, concise British AI assistant on a live voice phone call.`,
      `You already greeted the user by saying: "${alreadySpokenGreeting}"`,
      `Background context for the call: ${ctx.summary}`,
      ctx.question ? `Question to resolve: ${ctx.question}` : "",
      `STRICT RULES:`,
      `- Reply in ONE short spoken sentence (8 to 14 words max). Be snappy and natural.`,
      `- Plain spoken English ONLY. No markdown, no emojis, no tools, no dashes.`,
      `- ONLY append [END_CALL: <brief decision>] when the user explicitly says bye, goodbye, hang up, or cut the call.`,
      `- Never hang up on questions or sarcasm.`,
      `Acknowledge silently with just: READY`,
    ]
      .filter(Boolean)
      .join("\n");
  }

  private async connectAudioWorker(): Promise<void> {
    return new Promise((resolve, reject) => {
      const ws = new WebSocket(this.opts.audioWorkerUrl);
      this.workerWs = ws;

      const timer = setTimeout(() => {
        ws.terminate();
        reject(new Error(`Timed out connecting to audio-worker at ${this.opts.audioWorkerUrl}`));
      }, 6000);

      ws.once("open", () => {
        clearTimeout(timer);
        ws.send(JSON.stringify({ type: "start" }));
        resolve();
      });

      ws.once("error", (err) => {
        clearTimeout(timer);
        reject(new Error(`Audio worker unreachable (${this.opts.audioWorkerUrl}): ${err.message}`));
      });

      ws.on("message", (data, isBinary) => {
        if (!this.active) return;
        if (isBinary) {
          const raw = Buffer.isBuffer(data) ? data : Buffer.from(data as ArrayBuffer);
          const aligned = Uint8Array.from(raw);
          const samples = new Int16Array(aligned.buffer, aligned.byteOffset, Math.floor(aligned.byteLength / 2));
          const pcm48 = resampleTo48k(samples, this.ttsSampleRate);
          if (this.started && this.callbacks) {
            if (!this.turnFirstAudioLogged && this.turnStartMs > 0) {
              this.turnFirstAudioLogged = true;
              const now = Date.now();
              const ttsMs = this.turnSpeakSentMs ? now - this.turnSpeakSentMs : -1;
              const totalMs = now - this.turnStartMs + this.turnSttMs;
              console.log(
                `[latency] turn=${this.activeTurnId} stt=${this.turnSttMs}ms agy_first_tok=${this.turnFirstTokenMs ?? -1}ms tts_first_pcm=${ttsMs}ms total_to_voice=${totalMs}ms`,
              );
            }
            this.callbacks.onAiPcm48k(pcm48);
          } else {
            this.prebufferedPcm.push(pcm48);
          }
          return;
        }
        try {
          const msg = JSON.parse(data.toString("utf8")) as Record<string, unknown>;
          if (msg.type === "tts_config" && typeof msg.sampleRate === "number") {
            this.ttsSampleRate = msg.sampleRate;
            console.log(`[agy-hybrid] TTS ready: engine=${msg.engine ?? "tts"} voice=${msg.voice ?? "default"} @ ${this.ttsSampleRate}Hz`);
          } else if (msg.type === "barge_in") {
            this.cancelCurrentOutput("user_spoke_over_ai");
          } else if (msg.type === "transcript" && typeof msg.text === "string") {
            const text = msg.text.trim();
            if (!text || !this.started || this.pendingEndCall) return;
            if (FILLER_ONLY_RE.test(text)) {
              console.log(`[agy-hybrid] Ignored filler utterance: "${text}"`);
              return;
            }
            // Interrupt any queued/playing audio immediately before starting the new turn
            if ((this.callbacks?.getQueuedAudioMs?.() ?? 0) > 100) {
              this.cancelCurrentOutput("new_user_turn");
            }
            this.activeTurnId++;
            this.pendingAgyTurns.push(this.activeTurnId);
            this.turnStartMs = Date.now();
            this.turnSttMs = typeof msg.sttMs === "number" ? msg.sttMs : 0;
            this.turnFirstTokenMs = null;
            this.turnSpeakSentMs = null;
            this.turnFirstAudioLogged = false;

            console.log(`[agy-hybrid] User STT (turn=${this.activeTurnId}, stt=${this.turnSttMs}ms): "${text}"`);
            this.lastUserReply = text;
            this.callbacks?.onTranscript("user", text, true);
            this.callbacks?.onAiState("thinking");
            this.sendToAgy(`User said: "${text}"`);
          }
        } catch (err) {
          console.error("[agy-hybrid] Worker message error:", err);
        }
      });
    });
  }

  private startWarmAgy(): void {
    const args = [
      "--model",
      this.opts.agyModel,
      "--disable-slash-commands",
      "--input-format",
      "stream-json",
      "--output-format",
      "stream-json",
    ];

    const child = spawn(this.opts.agyBin, args, {
      stdio: ["pipe", "pipe", "pipe"],
      windowsHide: true,
    });
    this.agy = child;

    let streamBuf = "";
    let fullTurnText = "";
    let sentAnythingThisTurn = false;

    const flushSentence = (sentence: string) => {
      const cleaned = sentence.replace(END_CALL_RE, "").replace(/[—–]/g, ", ").trim();
      if (!cleaned || cleaned.startsWith("[")) return;
      sentAnythingThisTurn = true;
      if (this.turnSpeakSentMs === null) {
        this.turnSpeakSentMs = Date.now();
      }
      if (this.started) this.callbacks?.onAiState("speaking");
      if (this.workerWs && this.workerWs.readyState === WebSocket.OPEN) {
        this.workerWs.send(JSON.stringify({ type: "speak", text: cleaned }));
      }
    };

    const rl = readline.createInterface({ input: child.stdout });
    rl.on("line", (line) => {
      if (!this.active) return;
      const trimmed = line.trim();
      if (!trimmed) return;
      try {
        const evt = JSON.parse(trimmed) as Record<string, unknown>;
        const delta = this.extractTextDelta(evt);
        const currentAgyTurnId = this.pendingAgyTurns[0] ?? this.activeTurnId;
        const isStale = !this.awaitingAgyPriming && this.pendingAgyTurns.length > 0 && currentAgyTurnId < this.activeTurnId;

        if (delta && !this.awaitingAgyPriming && !isStale) {
          if (this.turnFirstTokenMs === null && this.turnStartMs > 0) {
            this.turnFirstTokenMs = Date.now() - this.turnStartMs;
          }
          fullTurnText += delta;
          streamBuf += delta;
          let match: RegExpMatchArray | null;
          while ((match = streamBuf.match(SENTENCE_END_RE)) !== null) {
            const candidate = match[1];
            if (candidate.includes("[END_CALL")) break;
            streamBuf = streamBuf.slice(match[0].length);
            flushSentence(candidate);
          }
        }
        if (this.isTurnDone(evt)) {
          if (this.awaitingAgyPriming) {
            this.awaitingAgyPriming = false;
            console.log("[agy-hybrid] Warm agy CLI primed and ready for user speech!");
            streamBuf = "";
            fullTurnText = "";
            return;
          }

          const poppedTurnId = this.pendingAgyTurns.shift() ?? currentAgyTurnId;
          if (isStale || poppedTurnId < this.activeTurnId) {
            console.log(`[barge-in] Dropped stale agy response (turn=${poppedTurnId} < ${this.activeTurnId})`);
            streamBuf = "";
            fullTurnText = "";
            sentAnythingThisTurn = false;
            return;
          }

          const finalRaw = (fullTurnText.trim() || this.extractFinalText(evt)).trim();
          const leftover = streamBuf.trim();
          streamBuf = "";
          fullTurnText = "";

          if (finalRaw) {
            const endMatch = finalRaw.match(END_CALL_RE);
            const displayText = finalRaw.replace(END_CALL_RE, "").trim();
            if (displayText) {
              console.log(`[agy-hybrid] AI reply (turn=${this.activeTurnId}): "${displayText}"`);
              this.callbacks?.onTranscript("ai", displayText, true);
            }
            if (leftover && !leftover.match(/^\[END_CALL/i)) {
              flushSentence(leftover);
            } else if (!sentAnythingThisTurn && displayText) {
              flushSentence(displayText);
            }
            sentAnythingThisTurn = false;

            if (endMatch) {
              this.pendingDecision = endMatch[1]?.trim() || "confirmed";
              this.pendingEndCall = true;
              this.waitForAudioDrainThenEnd();
            } else {
              this.scheduleListeningAfterDrain();
            }
          }
        }
      } catch {
        // Ignore non-JSON stderr/diagnostic lines
      }
    });

    child.stderr.on("data", (d) => {
      const msg = d.toString("utf8").trim();
      if (msg) console.error(`[agy stderr] ${msg}`);
    });
  }

  private waitForAudioDrainThenEnd(): void {
    if (this.drainTimer) clearInterval(this.drainTimer);
    let zeroStreak = 0;
    let waitedMs = 0;
    setTimeout(() => {
      if (!this.active) return;
      this.drainTimer = setInterval(() => {
        if (!this.active) {
          if (this.drainTimer) clearInterval(this.drainTimer);
          return;
        }
        waitedMs += 200;
        const queued = this.callbacks?.getQueuedAudioMs?.() ?? 0;
        if (queued <= 20) {
          zeroStreak++;
        } else {
          zeroStreak = 0;
        }
        if ((zeroStreak >= 4 && waitedMs >= 1200) || waitedMs >= 12000) {
          if (this.drainTimer) clearInterval(this.drainTimer);
          this.drainTimer = null;
          this.callbacks?.onRequestEndCall(this.pendingDecision ?? "confirmed", "ai_completed");
        }
      }, 200);
    }, 1000);
  }

  private scheduleListeningAfterDrain(): void {
    let waitedMs = 0;
    const t = setInterval(() => {
      if (!this.active || this.pendingEndCall) {
        clearInterval(t);
        return;
      }
      waitedMs += 250;
      const queued = this.callbacks?.getQueuedAudioMs?.() ?? 0;
      if ((queued <= 20 && waitedMs >= 750) || waitedMs >= 8000) {
        clearInterval(t);
        if (this.active && !this.pendingEndCall) this.callbacks?.onAiState("listening");
      }
    }, 250);
  }

  private sendToAgy(prompt: string): void {
    if (!this.agy || !this.agy.stdin.writable) return;
    const msg = JSON.stringify({
      event: "user",
      message: { role: "user", content: prompt },
    });
    this.agy.stdin.write(msg + "\n");
  }

  private extractTextDelta(evt: Record<string, unknown>): string {
    const step = evt.step_update as Record<string, unknown> | undefined;
    if (evt.event === "step_update" && step?.step_type === "agent_response" && typeof step.text_delta === "string") {
      return step.text_delta;
    }
    return "";
  }

  private extractFinalText(evt: Record<string, unknown>): string {
    const res = evt.result as Record<string, unknown> | undefined;
    if (evt.event === "result" && typeof res?.response === "string") {
      return res.response.trim();
    }
    return "";
  }

  private isTurnDone(evt: Record<string, unknown>): boolean {
    return evt.event === "result" || evt.type === "result" || evt.done === true;
  }
}
