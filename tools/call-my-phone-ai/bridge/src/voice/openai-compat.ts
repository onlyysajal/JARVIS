import WebSocket from "ws";
import { downsample48kTo16k, resampleTo48k } from "../webrtc/resample.js";
import type { VoiceCallbacks, VoiceCallContext, VoiceProvider, VoiceResult } from "./provider.js";

export interface OpenAiCompatOptions {
  baseUrl: string;
  apiKey: string;
  model: string;
  audioWorkerUrl: string;
}

interface ChatMessage {
  role: "system" | "user" | "assistant";
  content: string;
}

const END_CALL_RE = /\[END_CALL:\s*(.*?)\]/i;
const FILLER_ONLY_RE = /^(um+|uh+|hmm+|hm+|er+|ah+|eh+)[.,!?]*$/i;

/**
 * Fast OpenAI-compatible voice brain.
 * Works with:
 *   - Groq (free tier, ~250ms first token)
 *   - OpenAI / ChatGPT API
 *   - Google Gemini (OpenAI-compatible endpoint)
 *   - Local Ollama (http://127.0.0.1:11434/v1 — $0 forever, 100% offline!)
 *
 * Uses the exact same ring-time pre-warmed Kokoro TTS, barge-in, stale-turn abort,
 * and audio-drain hangup as `agy-hybrid`.
 */
export class OpenAiCompatVoiceProvider implements VoiceProvider {
  readonly name = "openai-compat";
  private workerWs: WebSocket | null = null;
  private callbacks: VoiceCallbacks | null = null;
  private messages: ChatMessage[] = [];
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
  private drainTimer: NodeJS.Timeout | null = null;
  private activeTurnId = 0;
  private currentAbort: AbortController | null = null;

  constructor(private readonly opts: OpenAiCompatOptions) {}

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
    this.activeTurnId = 0;

    const greeting = this.buildInstantGreeting(ctx);
    this.messages = [
      { role: "system", content: this.buildSystemPrompt(ctx) },
      { role: "assistant", content: greeting },
    ];
    this.prebufferedTranscripts.push({ speaker: "ai", text: greeting, final: true });

    this.preparePromise = (async () => {
      await this.connectAudioWorker();
      if (this.workerWs && this.workerWs.readyState === WebSocket.OPEN) {
        this.workerWs.send(JSON.stringify({ type: "speak", text: greeting }));
      }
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
      callbacks.onAiState("speaking");
      for (const chunk of this.prebufferedPcm) callbacks.onAiPcm48k(chunk);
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
    for (let i = 0; i < down.length; i++) this.pcm16Batch.push(down[i]);
    if (this.pcm16Batch.length >= 640) {
      const chunk = Int16Array.from(this.pcm16Batch);
      this.pcm16Batch.length = 0;
      this.workerWs.send(Buffer.from(chunk.buffer, chunk.byteOffset, chunk.byteLength));
    }
  }

  async stop(_reason: string): Promise<VoiceResult> {
    this.active = false;
    this.started = false;
    this.currentAbort?.abort();
    this.currentAbort = null;
    if (this.drainTimer) {
      clearInterval(this.drainTimer);
      this.drainTimer = null;
    }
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
    return {
      decision: this.pendingDecision,
      userReply: this.lastUserReply || undefined,
    };
  }

  private buildInstantGreeting(ctx: VoiceCallContext): string {
    const cleanTitle = ctx.title.trim();
    if (!cleanTitle || /^sir,\s*your ai is calling you$/i.test(cleanTitle)) {
      return `Good day, sir. ${ctx.callerName} here, ready when you are.`;
    }
    return `Good day, sir. ${ctx.callerName} here regarding ${cleanTitle.replace(/\.$/, "")}.`;
  }

  private buildSystemPrompt(ctx: VoiceCallContext): string {
    return [
      `You are ${ctx.callerName}, a sharp, concise AI assistant on a live phone call.`,
      `Background: ${ctx.summary}`,
      ctx.question ? `Question to resolve: ${ctx.question}` : "",
      `RULES: Reply in ONE short spoken sentence (8-14 words max). Plain English only. No markdown, emojis, or dashes.`,
      `ONLY append [END_CALL: <brief decision>] when the user explicitly says bye, goodbye, hang up, or cut the call.`,
    ]
      .filter(Boolean)
      .join("\n");
  }

  private cancelCurrentOutput(reason: string): void {
    if (!this.started || !this.callbacks || this.pendingEndCall) return;
    console.log(`[barge-in] Interrupting AI output (${reason})`);
    this.currentAbort?.abort();
    this.currentAbort = null;
    this.callbacks.onFlushOutput();
    if (this.workerWs && this.workerWs.readyState === WebSocket.OPEN) {
      this.workerWs.send(JSON.stringify({ type: "cancel_tts" }));
    }
    this.callbacks.onAiState("listening");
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
            console.log(`[openai-compat] TTS ready: ${msg.engine ?? "tts"} (${msg.voice ?? "default"}) @ ${this.ttsSampleRate}Hz`);
          } else if (msg.type === "barge_in") {
            this.cancelCurrentOutput("user_spoke_over_ai");
          } else if (msg.type === "transcript" && typeof msg.text === "string") {
            const text = msg.text.trim();
            if (!text || !this.started || this.pendingEndCall || FILLER_ONLY_RE.test(text)) return;
            if ((this.callbacks?.getQueuedAudioMs?.() ?? 0) > 100) {
              this.cancelCurrentOutput("new_user_turn");
            }
            const turnId = ++this.activeTurnId;
            const sttMs = typeof msg.sttMs === "number" ? msg.sttMs : 0;
            this.lastUserReply = text;
            this.callbacks?.onTranscript("user", text, true);
            this.callbacks?.onAiState("thinking");
            void this.runTurn(turnId, text, sttMs);
          }
        } catch (err) {
          console.error("[openai-compat] Worker message error:", err);
        }
      });
    });
  }

  private async runTurn(turnId: number, userText: string, sttMs: number): Promise<void> {
    this.messages.push({ role: "user", content: userText });
    const ac = new AbortController();
    this.currentAbort = ac;
    const t0 = Date.now();

    try {
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (this.opts.apiKey) headers.Authorization = `Bearer ${this.opts.apiKey}`;

      const res = await fetch(`${this.opts.baseUrl}/chat/completions`, {
        method: "POST",
        headers,
        signal: ac.signal,
        body: JSON.stringify({
          model: this.opts.model,
          messages: this.messages,
          temperature: 0.6,
          max_tokens: 90,
        }),
      });

      if (!res.ok) {
        throw new Error(`LLM HTTP ${res.status}: ${await res.text()}`);
      }
      const data = (await res.json()) as { choices?: Array<{ message?: { content?: string } }> };
      if (!this.active || turnId !== this.activeTurnId) return;

      const raw = (data.choices?.[0]?.message?.content ?? "").trim();
      if (!raw) return;

      const endMatch = raw.match(END_CALL_RE);
      const displayText = raw.replace(END_CALL_RE, "").replace(/[—–]/g, ", ").trim();
      this.messages.push({ role: "assistant", content: displayText });

      console.log(`[openai-compat] turn=${turnId} stt=${sttMs}ms llm=${Date.now() - t0}ms reply="${displayText}"`);
      this.callbacks?.onTranscript("ai", displayText, true);
      this.callbacks?.onAiState("speaking");

      if (this.workerWs && this.workerWs.readyState === WebSocket.OPEN) {
        this.workerWs.send(JSON.stringify({ type: "speak", text: displayText }));
      }

      if (endMatch) {
        this.pendingDecision = endMatch[1]?.trim() || "confirmed";
        this.pendingEndCall = true;
        this.waitForAudioDrainThenEnd();
      } else {
        this.scheduleListeningAfterDrain();
      }
    } catch (err) {
      if ((err as Error).name === "AbortError") return;
      console.error("[openai-compat] Turn error:", err);
      this.callbacks?.onAiState("listening");
    }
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
        zeroStreak = queued <= 20 ? zeroStreak + 1 : 0;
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
}
