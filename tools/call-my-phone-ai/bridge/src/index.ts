import qrcode from "qrcode-terminal";
import { buildPairingPayload, loadOrCreateAuth } from "./auth.js";
import { CallManager } from "./call-manager.js";
import { loadConfig } from "./config.js";
import { startLoopbackApi } from "./loopback-api.js";
import { startSignalingServer } from "./signaling-ws.js";

async function main(): Promise<void> {
  const config = loadConfig();
  const auth = loadOrCreateAuth(config.useTls, config.hostIp);
  const calls = new CallManager(config);

  const signaling = await startSignalingServer(config, auth, calls);
  const loopback = await startLoopbackApi(config, auth, calls, signaling);

  const pairingPayload = buildPairingPayload({
    useTls: config.useTls,
    hostIp: config.hostIp,
    port: config.signalingPort,
    auth,
    defaultCallerName: config.defaultCallerName,
  });

  const scheme = config.useTls ? "wss" : "ws";
  console.log("\n=== AI Caller Bridge Running ===");
  console.log(`Caller Name:    ${config.defaultCallerName}`);
  console.log(`Voice Provider: ${config.voiceProvider}`);
  console.log(`Phone WS URL:   ${scheme}://${config.hostIp}:${config.signalingPort}/ws`);
  console.log(`Web Dashboard:  http://127.0.0.1:${config.loopbackApiPort}/  (QR code + Call Now!)`);
  console.log(`Local Trigger:  http://127.0.0.1:${config.loopbackApiPort}/call`);
  console.log(`WebRTC UDP:     ${config.rtcUdpMin}-${config.rtcUdpMax}`);
  console.log("\nScan this QR code in the Android app (Pair screen):\n");
  qrcode.generate(pairingPayload, { small: true });
  console.log("\nOr paste manual pairing JSON:\n" + pairingPayload + "\n");

  const shutdown = async () => {
    console.log("\nShutting down AI Caller Bridge...");
    await calls.cancelCall(undefined, "bridge_shutdown");
    await signaling.close();
    loopback.close();
    process.exit(0);
  };

  process.on("SIGINT", () => void shutdown());
  process.on("SIGTERM", () => void shutdown());
  process.on("unhandledRejection", (reason) => {
    console.error("[bridge] Unhandled rejection (kept alive):", reason);
  });
  process.on("uncaughtException", (err) => {
    console.error("[bridge] Uncaught exception (kept alive):", err);
  });
}

main().catch((err) => {
  console.error("Fatal bridge error:", err);
  process.exit(1);
});
