import dotenv from "dotenv";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const REPO_ROOT = path.resolve(__dirname, "..", "..");
export const DATA_DIR = path.join(REPO_ROOT, "data");

dotenv.config({ path: path.join(REPO_ROOT, ".env") });

export type VoiceProviderKind = "loopback" | "agy-hybrid" | "openai-compat";

export interface BridgeConfig {
  defaultCallerName: string;
  voiceProvider: VoiceProviderKind;
  signalingPort: number;
  loopbackApiPort: number;
  rtcUdpMin: number;
  rtcUdpMax: number;
  hostIp: string;
  useTls: boolean;
  agyModel: string;
  agyBin: string;
  llmBaseUrl: string;
  llmApiKey: string;
  llmModel: string;
  audioWorkerUrl: string;
  ringTimeoutSec: number;
  maxCallDurationSec: number;
}

const VIRTUAL_IFACE_RE = /vethernet|wsl|docker|virtualbox|vmware|hyper-v|loopback|teredo|isatap|tailscale|wireguard|tun|tap/i;

export function detectLanIp(): string {
  const ifaces = os.networkInterfaces();
  const candidates: Array<{ name: string; address: string; score: number }> = [];

  for (const [name, entries] of Object.entries(ifaces)) {
    if (!entries) continue;
    for (const entry of entries) {
      if (entry.family !== "IPv4" || entry.internal) continue;
      if (entry.address.startsWith("169.254.")) continue;

      let score = 0;
      if (!VIRTUAL_IFACE_RE.test(name)) score += 50;
      if (/wi-?fi|wlan/i.test(name)) score += 30;
      if (entry.address.startsWith("192.168.")) score += 20;
      else if (entry.address.startsWith("10.")) score += 10;

      candidates.push({ name, address: entry.address, score });
    }
  }

  candidates.sort((a, b) => b.score - a.score);
  return candidates[0]?.address ?? "127.0.0.1";
}

function intEnv(name: string, fallback: number): number {
  const raw = process.env[name];
  if (!raw) return fallback;
  const n = Number.parseInt(raw, 10);
  return Number.isFinite(n) ? n : fallback;
}

export function loadConfig(): BridgeConfig {
  const rawVoice = (process.env.VOICE_PROVIDER ?? "loopback").trim();
  const voiceProvider: VoiceProviderKind =
    rawVoice === "agy-hybrid" || rawVoice === "openai-compat" ? rawVoice : "loopback";
  const hostIp = (process.env.HOST_IP ?? "").trim() || detectLanIp();

  return {
    defaultCallerName: (process.env.DEFAULT_CALLER_NAME ?? "Jarvis").trim() || "Jarvis",
    voiceProvider,
    signalingPort: intEnv("SIGNALING_PORT", 8787),
    loopbackApiPort: intEnv("LOOPBACK_API_PORT", 8788),
    rtcUdpMin: intEnv("RTC_UDP_MIN", 49152),
    rtcUdpMax: intEnv("RTC_UDP_MAX", 49252),
    hostIp,
    useTls: (process.env.USE_TLS ?? "true").toLowerCase() !== "false",
    agyModel: (process.env.AGY_MODEL ?? "Gemini Helium (Low)").trim(),
    agyBin: (process.env.AGY_BIN ?? "agy").trim(),
    llmBaseUrl: (process.env.LLM_BASE_URL ?? "https://api.groq.com/openai/v1").trim().replace(/\/+$/, ""),
    llmApiKey: (process.env.LLM_API_KEY ?? "").trim(),
    llmModel: (process.env.LLM_MODEL ?? "llama-3.1-8b-instant").trim(),
    audioWorkerUrl: (process.env.AUDIO_WORKER_URL ?? "ws://127.0.0.1:8790").trim(),
    ringTimeoutSec: intEnv("RING_TIMEOUT_SEC", 45),
    maxCallDurationSec: intEnv("MAX_CALL_DURATION_SEC", 300),
  };
}
