import OpusScript from "opusscript";

export const OPUS_SAMPLE_RATE = 48000;
export const OPUS_CHANNELS = 1;
export const OPUS_FRAME_SAMPLES = 960; // 20 ms @ 48 kHz
const FRAME_INTERVAL_NS = 20_000_000n;

/**
 * Encodes/decodes 48 kHz mono PCM <-> Opus and paces outbound RTP packets
 * using a monotonic hrtime clock (avoids Windows setInterval 15.6 ms drift).
 */
export class OpusPacer {
  private readonly encoder: OpusScript;
  private readonly decoder: OpusScript;
  private readonly pcmQueue: number[] = [];
  private timer: NodeJS.Timeout | null = null;
  private nextTickNs = 0n;
  private seq = Math.floor(Math.random() * 65535);
  private timestamp = Math.floor(Math.random() * 0x7fffffff);
  private ssrc = Math.floor(Math.random() * 0xffffffff);
  private readonly onPacket: (payload: Buffer, seq: number, timestamp: number, ssrc: number, marker: boolean) => void;
  private isSpeaking = false;

  constructor(onPacket: (payload: Buffer, seq: number, timestamp: number, ssrc: number, marker: boolean) => void) {
    this.encoder = new OpusScript(OPUS_SAMPLE_RATE, OPUS_CHANNELS, OpusScript.Application.VOIP);
    this.decoder = new OpusScript(OPUS_SAMPLE_RATE, OPUS_CHANNELS, OpusScript.Application.VOIP);
    this.onPacket = onPacket;
  }

  start(): void {
    if (this.timer) return;
    this.nextTickNs = process.hrtime.bigint() + FRAME_INTERVAL_NS;
    this.scheduleNext();
  }

  stop(): void {
    if (this.timer) {
      clearTimeout(this.timer);
      this.timer = null;
    }
    this.pcmQueue.length = 0;
  }

  /** Queue 48 kHz mono Int16 PCM samples for paced RTP transmission. */
  enqueuePcm48k(samples: Int16Array): void {
    for (let i = 0; i < samples.length; i++) {
      this.pcmQueue.push(samples[i]);
    }
  }

  /** Instantly drop all queued outbound audio (used for barge-in). */
  flush(): void {
    this.pcmQueue.length = 0;
    this.isSpeaking = false;
  }

  /** Remaining queued outbound audio in milliseconds (used to avoid clipping goodbye lines). */
  getQueuedDurationMs(): number {
    return Math.round((this.pcmQueue.length / OPUS_SAMPLE_RATE) * 1000);
  }

  /** Decode incoming Opus RTP payload into 48 kHz mono Int16 PCM. */
  decode(opusPayload: Buffer): Int16Array {
    const pcmBuffer = this.decoder.decode(opusPayload);
    const aligned = Uint8Array.from(pcmBuffer);
    return new Int16Array(aligned.buffer, aligned.byteOffset, Math.floor(aligned.byteLength / 2));
  }

  private scheduleNext(): void {
    const now = process.hrtime.bigint();
    const delayMs = Number(this.nextTickNs - now) / 1_000_000;
    const clampedMs = Math.max(0, Math.min(delayMs, 25));

    this.timer = setTimeout(() => {
      this.tick();
      this.nextTickNs += FRAME_INTERVAL_NS;
      // If event loop stalled heavily, snap clock forward instead of bursting stale packets
      const after = process.hrtime.bigint();
      if (this.nextTickNs < after - FRAME_INTERVAL_NS * 3n) {
        this.nextTickNs = after + FRAME_INTERVAL_NS;
      }
      if (this.timer !== null) {
        this.scheduleNext();
      }
    }, clampedMs);
  }

  private tick(): void {
    if (this.pcmQueue.length < OPUS_FRAME_SAMPLES) {
      this.isSpeaking = false;
      this.timestamp = (this.timestamp + OPUS_FRAME_SAMPLES) >>> 0;
      return;
    }

    const frame = new Int16Array(OPUS_FRAME_SAMPLES);
    for (let i = 0; i < OPUS_FRAME_SAMPLES; i++) {
      frame[i] = this.pcmQueue[i];
    }
    this.pcmQueue.splice(0, OPUS_FRAME_SAMPLES);

    const pcmBytes = Buffer.from(frame.buffer, frame.byteOffset, frame.byteLength);
    const opusPacket = this.encoder.encode(pcmBytes, OPUS_FRAME_SAMPLES);

    const marker = !this.isSpeaking;
    this.isSpeaking = true;
    this.seq = (this.seq + 1) & 0xffff;
    this.timestamp = (this.timestamp + OPUS_FRAME_SAMPLES) >>> 0;

    this.onPacket(Buffer.from(opusPacket), this.seq, this.timestamp, this.ssrc, marker);
  }
}
