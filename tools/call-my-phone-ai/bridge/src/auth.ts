import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import selfsigned from "selfsigned";
import { DATA_DIR } from "./config.js";

export interface AuthState {
  token: string;
  serverId: string;
  tlsCertPem?: string;
  tlsKeyPem?: string;
  certPinSha256?: string;
}

const AUTH_FILE = path.join(DATA_DIR, "auth.json");

function ensureDir(): void {
  fs.mkdirSync(DATA_DIR, { recursive: true });
}

export function sha256CertPin(certPem: string): string {
  const x509 = new crypto.X509Certificate(certPem);
  return x509.fingerprint256.replace(/:/g, "").toLowerCase();
}

export function loadOrCreateAuth(useTls: boolean, hostIp: string): AuthState {
  ensureDir();

  if (fs.existsSync(AUTH_FILE)) {
    const existing = JSON.parse(fs.readFileSync(AUTH_FILE, "utf8")) as AuthState;
    if (!useTls || (existing.tlsCertPem && existing.tlsKeyPem && existing.certPinSha256)) {
      return existing;
    }
    const generated = generateTls(hostIp);
    const updated: AuthState = { ...existing, ...generated };
    fs.writeFileSync(AUTH_FILE, JSON.stringify(updated, null, 2), "utf8");
    return updated;
  }

  const state: AuthState = {
    token: crypto.randomBytes(32).toString("hex"),
    serverId: crypto.randomBytes(8).toString("hex"),
    ...(useTls ? generateTls(hostIp) : {}),
  };

  fs.writeFileSync(AUTH_FILE, JSON.stringify(state, null, 2), "utf8");
  return state;
}

function generateTls(hostIp: string): { tlsCertPem: string; tlsKeyPem: string; certPinSha256: string } {
  const pems = selfsigned.generate([{ name: "commonName", value: "ai-caller.local" }], {
    algorithm: "sha256",
    days: 3650,
    keySize: 2048,
    extensions: [
      {
        name: "subjectAltName",
        altNames: [
          { type: 2, value: "ai-caller.local" },
          { type: 7, ip: hostIp },
          { type: 7, ip: "127.0.0.1" },
        ],
      },
    ],
  });

  return {
    tlsCertPem: pems.cert,
    tlsKeyPem: pems.private,
    certPinSha256: sha256CertPin(pems.cert),
  };
}

export function verifyToken(expected: string, provided: string): boolean {
  const a = Buffer.from(expected, "utf8");
  const b = Buffer.from(provided, "utf8");
  if (a.length !== b.length) return false;
  return crypto.timingSafeEqual(a, b);
}

export function buildPairingPayload(params: {
  useTls: boolean;
  hostIp: string;
  port: number;
  auth: AuthState;
  defaultCallerName: string;
}): string {
  const scheme = params.useTls ? "wss" : "ws";
  return JSON.stringify({
    v: 1,
    serverId: params.auth.serverId,
    url: `${scheme}://${params.hostIp}:${params.port}/ws`,
    token: params.auth.token,
    certPin: params.auth.certPinSha256 ?? null,
    callerName: params.defaultCallerName,
  });
}
