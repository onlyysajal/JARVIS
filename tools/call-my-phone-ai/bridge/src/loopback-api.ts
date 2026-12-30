import http from "node:http";
import QRCode from "qrcode";
import type { AuthState } from "./auth.js";
import { buildPairingPayload } from "./auth.js";
import type { CallManager } from "./call-manager.js";
import type { BridgeConfig } from "./config.js";
import { TriggerCallRequestSchema } from "./protocol.js";
import type { SignalingServer } from "./signaling-ws.js";

function sendJson(res: http.ServerResponse, status: number, body: unknown): void {
  const payload = JSON.stringify(body, null, 2);
  res.writeHead(status, {
    "Content-Type": "application/json",
    "Content-Length": Buffer.byteLength(payload),
  });
  res.end(payload);
}

async function readJsonBody(req: http.IncomingMessage): Promise<unknown> {
  const chunks: Buffer[] = [];
  for await (const chunk of req) {
    chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
  }
  const raw = Buffer.concat(chunks).toString("utf8").trim();
  return raw ? JSON.parse(raw) : {};
}

function buildDashboardHtml(qrSvg: string, pairingJson: string, config: BridgeConfig): string {
  const escapedJson = pairingJson.replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>AI Caller — Control Panel</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: radial-gradient(circle at top, #0f1b38 0%, #060913 60%);
      color: #f1f5f9;
      min-height: 100vh;
      padding: 32px 20px;
    }
    .wrap { max-width: 960px; margin: 0 auto; display: grid; gap: 20px; }
    header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }
    h1 { font-size: 28px; letter-spacing: -0.5px; }
    .pill {
      display: inline-flex; align-items: center; gap: 8px;
      background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.1);
      padding: 8px 14px; border-radius: 999px; font-size: 13px; font-weight: 600;
    }
    .dot { width: 10px; height: 10px; border-radius: 50%; background: #64748b; }
    .dot.ok { background: #10b981; box-shadow: 0 0 12px #10b981; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 20px; }
    .card {
      background: rgba(16, 23, 42, 0.85); border: 1px solid rgba(255,255,255,0.08);
      border-radius: 20px; padding: 22px; display: flex; flex-direction: column; gap: 14px;
    }
    .card h2 { font-size: 15px; color: #94a3b8; text-transform: uppercase; letter-spacing: 1px; }
    .qr-box {
      background: #ffffff; padding: 14px; border-radius: 16px;
      width: fit-content; margin: 0 auto; box-shadow: 0 10px 30px rgba(0,0,0,0.4);
    }
    .qr-box svg { display: block; width: 220px; height: 220px; }
    input, textarea {
      width: 100%; background: #080d1a; color: #f8fafc;
      border: 1px solid rgba(255,255,255,0.12); border-radius: 12px;
      padding: 10px 12px; font-size: 14px; font-family: inherit;
    }
    textarea { min-height: 76px; resize: vertical; }
    .row { display: flex; gap: 10px; }
    button {
      border: 0; border-radius: 12px; padding: 12px 16px; font-weight: 700;
      cursor: pointer; font-size: 14px; transition: transform 0.1s, opacity 0.15s;
    }
    button:active { transform: scale(0.98); }
    .btn-primary { background: #10b981; color: #04100b; flex: 1; }
    .btn-cyan { background: #22d3ee; color: #041318; }
    .btn-danger { background: #ef4444; color: #fff; }
    .btn-ghost { background: rgba(255,255,255,0.08); color: #e2e8f0; }
    pre {
      background: #080d1a; padding: 10px 12px; border-radius: 10px;
      font-size: 11px; color: #94a3b8; overflow-x: auto; max-height: 90px;
    }
    .transcript { display: flex; flex-direction: column; gap: 8px; max-height: 220px; overflow-y: auto; }
    .line { padding: 9px 12px; border-radius: 12px; font-size: 13px; line-height: 1.4; }
    .line.ai { background: rgba(34,211,238,0.12); border-left: 3px solid #22d3ee; }
    .line.user { background: rgba(16,185,129,0.12); border-left: 3px solid #10b981; }
    .muted { font-size: 12px; color: #64748b; }
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>AI Caller</h1>
        <div class="muted">Local Dashboard • ${config.voiceProvider} • ${config.hostIp}:${config.signalingPort}</div>
      </div>
      <div class="pill"><span id="dot" class="dot"></span><span id="statusText">Checking...</span></div>
    </header>

    <div class="grid">
      <div class="card">
        <h2>Scan to Pair Phone</h2>
        <div class="qr-box">${qrSvg}</div>
        <button class="btn-ghost" onclick="copyPair()">Copy Pairing JSON</button>
        <pre id="pairJson">${escapedJson}</pre>
      </div>

      <div class="card">
        <h2>Trigger Call</h2>
        <input id="callerName" value="${config.defaultCallerName}" placeholder="Caller Name (e.g. Jarvis)" />
        <input id="title" value="Sir, your AI is calling you" placeholder="Call subtitle" />
        <textarea id="summary" placeholder="What should Jarvis say?">Your dentist clinic website is ready. Greet the user warmly like Jarvis, keep it short and natural, and ask if they want any changes.</textarea>
        <div class="row">
          <button class="btn-primary" onclick="triggerCall()">Call Phone Now</button>
          <button class="btn-danger" onclick="cancelCall()">Cancel</button>
        </div>
        <div id="callFeedback" class="muted"></div>
        <h2>Latest Call Transcript</h2>
        <div id="transcript" class="transcript"><div class="muted">No calls yet.</div></div>
      </div>
    </div>
  </div>
  <script>
    async function refresh() {
      try {
        const h = await fetch('/health').then(r => r.json());
        const dot = document.getElementById('dot');
        const txt = document.getElementById('statusText');
        if (h.phoneConnected) {
          dot.classList.add('ok');
          txt.textContent = 'Connected: ' + (h.deviceName || 'Phone') + (h.activeCallId ? ' • In Call' : '');
        } else {
          dot.classList.remove('ok');
          txt.textContent = 'Waiting for phone...';
        }
        const c = await fetch('/calls').then(r => r.json());
        const latest = (c.calls || [])[0];
        const box = document.getElementById('transcript');
        if (latest && latest.transcript && latest.transcript.length) {
          box.innerHTML = latest.transcript.map(l =>
            '<div class="line ' + l.speaker + '"><b>' + (l.speaker === 'ai' ? latest.callerName : 'You') + ':</b> ' +
            l.text.replace(/</g,'&lt;') + '</div>'
          ).join('');
        }
      } catch {}
    }
    async function triggerCall() {
      const fb = document.getElementById('callFeedback');
      fb.textContent = 'Ringing...';
      const body = {
        callerName: document.getElementById('callerName').value || 'Jarvis',
        title: document.getElementById('title').value || 'Sir, your AI is calling you',
        summary: document.getElementById('summary').value || 'Say hello briefly.',
        urgency: 'high',
        wait: false
      };
      const res = await fetch('/call', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body) });
      const data = await res.json();
      fb.textContent = res.ok ? ('Call ' + data.state + ' (' + data.callId + ')') : ('Error: ' + data.error);
      refresh();
    }
    async function cancelCall() {
      await fetch('/cancel', { method: 'POST', headers: {'Content-Type':'application/json'}, body: '{}' });
      document.getElementById('callFeedback').textContent = 'Cancelled.';
      refresh();
    }
    function copyPair() {
      navigator.clipboard.writeText(document.getElementById('pairJson').textContent);
      document.getElementById('callFeedback').textContent = 'Pairing JSON copied!';
    }
    refresh();
    setInterval(refresh, 2000);
  </script>
</body>
</html>`;
}

/**
 * Loopback-ONLY HTTP API + Web Dashboard (http://127.0.0.1:8788/).
 * Never exposed to the Wi-Fi network — only local browser, CLI, hooks, skills, and MCP can access it.
 */
export function startLoopbackApi(
  config: BridgeConfig,
  auth: AuthState,
  calls: CallManager,
  signaling: SignalingServer,
): Promise<http.Server> {
  return new Promise((resolve) => {
    const server = http.createServer(async (req, res) => {
      const url = new URL(req.url ?? "/", `http://127.0.0.1:${config.loopbackApiPort}`);

      try {
        if (req.method === "GET" && (url.pathname === "/" || url.pathname === "/dashboard")) {
          const pairingJson = buildPairingPayload({
            useTls: config.useTls,
            hostIp: config.hostIp,
            port: config.signalingPort,
            auth,
            defaultCallerName: config.defaultCallerName,
          });
          const qrSvg = await QRCode.toString(pairingJson, { type: "svg", margin: 1 });
          const html = buildDashboardHtml(qrSvg, pairingJson, config);
          res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
          res.end(html);
          return;
        }

        if (req.method === "GET" && url.pathname === "/health") {
          sendJson(res, 200, {
            ok: true,
            phoneConnected: calls.isPhoneConnected(),
            deviceName: signaling.getConnectedDevice(),
            activeCallId: calls.getActiveCallId(),
            voiceProvider: config.voiceProvider,
            defaultCallerName: config.defaultCallerName,
            signalingUrl: `${config.useTls ? "wss" : "ws"}://${config.hostIp}:${config.signalingPort}/ws`,
          });
          return;
        }

        if (req.method === "GET" && url.pathname === "/pair") {
          sendJson(res, 200, {
            pairing: JSON.parse(
              buildPairingPayload({
                useTls: config.useTls,
                hostIp: config.hostIp,
                port: config.signalingPort,
                auth,
                defaultCallerName: config.defaultCallerName,
              }),
            ),
          });
          return;
        }

        if (req.method === "POST" && url.pathname === "/call") {
          const body = await readJsonBody(req);
          const parsed = TriggerCallRequestSchema.safeParse(body);
          if (!parsed.success) {
            sendJson(res, 400, { error: "invalid_request", details: parsed.error.flatten() });
            return;
          }
          const rec = await calls.triggerCall(parsed.data);
          sendJson(res, 200, rec);
          return;
        }

        if (req.method === "GET" && url.pathname === "/calls") {
          sendJson(res, 200, { calls: calls.listCalls() });
          return;
        }

        const callMatch = url.pathname.match(/^\/calls\/([a-f0-9]+)$/i);
        if (req.method === "GET" && callMatch) {
          const rec = calls.getCall(callMatch[1]);
          if (!rec) {
            sendJson(res, 404, { error: "call_not_found" });
            return;
          }
          sendJson(res, 200, rec);
          return;
        }

        if (req.method === "POST" && url.pathname === "/cancel") {
          const body = (await readJsonBody(req)) as { callId?: string; reason?: string };
          const rec = await calls.cancelCall(body.callId, body.reason);
          sendJson(res, 200, { cancelled: rec !== null, call: rec });
          return;
        }

        sendJson(res, 404, { error: "not_found" });
      } catch (err) {
        sendJson(res, 409, { error: (err as Error).message });
      }
    });

    server.listen(config.loopbackApiPort, "127.0.0.1", () => resolve(server));
  });
}
