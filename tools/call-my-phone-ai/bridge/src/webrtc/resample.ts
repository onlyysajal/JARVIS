/**
 * Fast, exact-ratio PCM Int16 mono resamplers for WebRTC (48kHz).
 * Zero external native dependencies.
 */

/** Downsample 48 kHz -> 16 kHz (3:1 averaging filter to avoid aliasing). */
export function downsample48kTo16k(input: Int16Array): Int16Array {
  const outLen = Math.floor(input.length / 3);
  const out = new Int16Array(outLen);
  for (let i = 0; i < outLen; i++) {
    const j = i * 3;
    const sum = input[j] + input[j + 1] + input[j + 2];
    out[i] = Math.round(sum / 3);
  }
  return out;
}

/** Upsample 22.05 kHz / 24 kHz / any rate -> 48 kHz via linear interpolation. */
export function resampleTo48k(input: Int16Array, fromRate: number): Int16Array {
  if (fromRate === 48000 || input.length === 0) return input;
  const ratio = fromRate / 48000;
  const outLen = Math.max(1, Math.round(input.length / ratio));
  const out = new Int16Array(outLen);
  const lastIdx = input.length - 1;

  for (let i = 0; i < outLen; i++) {
    const pos = i * ratio;
    const idx = Math.floor(pos);
    const frac = pos - idx;
    const s0 = input[Math.min(idx, lastIdx)];
    const s1 = input[Math.min(idx + 1, lastIdx)];
    out[i] = Math.round(s0 + (s1 - s0) * frac);
  }
  return out;
}

/** Generate a pleasant soft sine chime at 48 kHz mono (e.g., on call connect). */
export function generateConnectChime48k(): Int16Array {
  const sampleRate = 48000;
  const notes = [
    { freq: 523.25, durSec: 0.09 }, // C5
    { freq: 659.25, durSec: 0.14 }, // E5
  ];
  const totalSamples = notes.reduce((acc, n) => acc + Math.floor(sampleRate * n.durSec), 0);
  const out = new Int16Array(totalSamples);
  let offset = 0;

  for (const note of notes) {
    const len = Math.floor(sampleRate * note.durSec);
    for (let i = 0; i < len; i++) {
      const t = i / sampleRate;
      // Smooth attack/decay envelope to avoid clicks
      const env = Math.sin((Math.PI * i) / len);
      out[offset + i] = Math.round(Math.sin(2 * Math.PI * note.freq * t) * env * 9000);
    }
    offset += len;
  }
  return out;
}
