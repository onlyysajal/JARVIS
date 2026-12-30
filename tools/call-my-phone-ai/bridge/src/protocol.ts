import { z } from "zod";

export const WireEnvelopeSchema = z.object({
  v: z.literal(1),
  type: z.string(),
  ts: z.number(),
  callId: z.string().nullable().optional(),
  payload: z.record(z.unknown()).default({}),
});

export type WireEnvelope<T = Record<string, unknown>> = {
  v: 1;
  type: string;
  ts: number;
  callId?: string;
  payload: T;
};

export function makeMessage<T extends Record<string, unknown>>(
  type: string,
  payload: T,
  callId?: string,
): WireEnvelope<T> {
  return {
    v: 1,
    type,
    ts: Date.now(),
    ...(callId ? { callId } : {}),
    payload,
  };
}

export const AuthHelloSchema = z.object({
  token: z.string().min(1),
  deviceName: z.string().default("Android"),
  appVersion: z.string().default("0.1.0"),
});

export const TriggerCallRequestSchema = z.object({
  callerName: z.string().min(1).max(40).optional(),
  title: z.string().min(1).max(120),
  summary: z.string().min(1).max(2000),
  question: z.string().max(500).optional(),
  urgency: z.enum(["normal", "high"]).default("normal"),
  wait: z.boolean().default(false),
  waitTimeoutSec: z.number().int().min(5).max(300).default(120),
});

export type TriggerCallRequest = z.infer<typeof TriggerCallRequestSchema>;

export interface TranscriptLine {
  speaker: "ai" | "user";
  text: string;
  final: boolean;
  ts: number;
}

export type CallState =
  | "IDLE"
  | "RINGING"
  | "CONNECTING"
  | "ACTIVE"
  | "DECLINED"
  | "MISSED"
  | "CANCELLED"
  | "FAILED_OFFLINE"
  | "FAILED_RTC"
  | "ENDED";

export interface CallRecord {
  callId: string;
  state: CallState;
  callerName: string;
  title: string;
  summary: string;
  question?: string;
  urgency: "normal" | "high";
  createdAt: number;
  acceptedAt?: number;
  endedAt?: number;
  endReason?: string;
  decision?: string;
  userReply?: string;
  transcript: TranscriptLine[];
}
