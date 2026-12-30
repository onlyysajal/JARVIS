import http from "node:http";
import https from "node:https";
import os from "node:os";
import { WebSocket, WebSocketServer } from "ws";
import { verifyToken, type AuthState } from "./auth.js";
import type { CallManager } from "./call-manager.js";
import type { BridgeConfig } from "./config.js";
import { AuthHelloSchema, makeMessage, WireEnvelopeSchema, type WireEnvelope } from "./protocol.js";

export interface SignalingServer {
  close(): Promise<void>;
  getConnectedDevice(): string | null;
}

export function startSignalingServer(
  config: BridgeConfig,
  auth: AuthState,
  calls: CallManager,
): Promise<SignalingServer> {
  return new Promise((resolve) => {
    const server =
      config.useTls && auth.tlsCertPem && auth.tlsKeyPem
        ? https.createServer({ cert: auth.tlsCertPem, key: auth.tlsKeyPem })
        : http.createServer();

    const wss = new WebSocketServer({ server, path: "/ws" });
    let phoneSocket: WebSocket | null = null;
    let phoneDeviceName: string | null = null;
    let isAlive = false;

    const sendToPhone = (msg: WireEnvelope<Record<string, unknown>>): boolean => {
      if (!phoneSocket || phoneSocket.readyState !== WebSocket.OPEN) return false;
      phoneSocket.send(JSON.stringify(msg));
      return true;
    };

    calls.attachSignaling(sendToPhone, () => phoneSocket !== null && phoneSocket.readyState === WebSocket.OPEN);

    const heartbeat = setInterval(() => {
      if (!phoneSocket) return;
      if (!isAlive) {
        console.warn("[ws] Phone heartbeat missed — closing socket");
        phoneSocket.terminate();
        return;
      }
      isAlive = false;
      phoneSocket.ping();
    }, 15_000);

    wss.on("connection", (ws, req) => {
      let authed = false;
      const remoteIp = req.socket.remoteAddress ?? "unknown";

      const authTimer = setTimeout(() => {
        if (!authed) {
          ws.close(4001, "auth_timeout");
        }
      }, 6000);

      ws.on("pong", () => {
        if (ws === phoneSocket) isAlive = true;
      });

      ws.on("message", (raw) => {
        let parsed: WireEnvelope<Record<string, unknown>>;
        try {
          const json = JSON.parse(raw.toString("utf8"));
          parsed = WireEnvelopeSchema.parse(json) as WireEnvelope<Record<string, unknown>>;
        } catch (err) {
          console.warn(`[ws] Dropped invalid message from ${remoteIp}:`, (err as Error).message);
          return;
        }

        if (!authed) {
          if (parsed.type !== "auth.hello") {
            ws.close(4001, "expected_auth_hello");
            return;
          }
          const hello = AuthHelloSchema.safeParse(parsed.payload);
          if (!hello.success || !verifyToken(auth.token, hello.data.token)) {
            console.warn(`[ws] Rejected unauthenticated connection from ${remoteIp}`);
            ws.close(4001, "invalid_token");
            return;
          }

          clearTimeout(authTimer);
          authed = true;

          // Replace stale previous phone connection cleanly
          if (phoneSocket && phoneSocket !== ws && phoneSocket.readyState === WebSocket.OPEN) {
            phoneSocket.close(4000, "replaced_by_new_session");
          }
          phoneSocket = ws;
          phoneDeviceName = hello.data.deviceName;
          isAlive = true;
          console.log(`[ws] Phone connected: ${phoneDeviceName} (${remoteIp})`);

          ws.send(
            JSON.stringify(
              makeMessage("auth.ok", {
                serverName: os.hostname(),
                defaultCallerName: config.defaultCallerName,
                voiceProvider: config.voiceProvider,
                activeCallId: calls.getActiveCallId(),
              }),
            ),
          );
          return;
        }

        isAlive = true;
        if (parsed.type === "ping") {
          ws.send(JSON.stringify(makeMessage("pong", { seq: parsed.payload.seq ?? 0 })));
          return;
        }

        void calls.handlePhoneMessage(parsed);
      });

      ws.on("close", () => {
        clearTimeout(authTimer);
        if (ws === phoneSocket) {
          console.log(`[ws] Phone disconnected: ${phoneDeviceName ?? remoteIp}`);
          phoneSocket = null;
          phoneDeviceName = null;
          void calls.handlePhoneDisconnected();
        }
      });

      ws.on("error", () => {
        // handled by close
      });
    });

    server.listen(config.signalingPort, "0.0.0.0", () => {
      resolve({
        getConnectedDevice: () => phoneDeviceName,
        close: () =>
          new Promise((res) => {
            clearInterval(heartbeat);
            wss.close(() => server.close(() => res()));
          }),
      });
    });
  });
}
