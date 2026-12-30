export interface VoiceCallContext {
  callId: string;
  callerName: string;
  title: string;
  summary: string;
  question?: string;
}

export interface VoiceCallbacks {
  onAiPcm48k: (samples: Int16Array) => void;
  onFlushOutput: () => void;
  getQueuedAudioMs?: () => number;
  onTranscript: (speaker: "ai" | "user", text: string, final: boolean) => void;
  onAiState: (state: "speaking" | "listening" | "thinking") => void;
  onRequestEndCall: (decision: string, reason: string) => void;
}

export interface VoiceResult {
  decision?: string;
  userReply?: string;
}

export interface VoiceProvider {
  readonly name: string;
  /** Optional: pre-warm LLM + TTS while the phone is still ringing so answer-to-speech is <1s! */
  prepare?(ctx: VoiceCallContext): Promise<void>;
  start(ctx: VoiceCallContext, callbacks: VoiceCallbacks): Promise<void>;
  pushUserPcm48k(samples: Int16Array): void;
  stop(reason: string): Promise<VoiceResult>;
}
