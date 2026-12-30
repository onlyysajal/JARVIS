'use strict';
const { spawn } = require('node:child_process');
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');

const ROOT = __dirname;
const BRIDGE_DIR = path.join(ROOT, 'bridge');
const ENTRY = path.join(BRIDGE_DIR, 'dist', 'index.js');
const LOG_FILE = path.join(ROOT, 'bridge-startup.log');

function log(msg) {
  const line = `[${new Date().toISOString()}] ${msg}\n`;
  try { fs.appendFileSync(LOG_FILE, line, 'utf8'); } catch {}
}

function isBridgeAlive() {
  return new Promise((resolve) => {
    const req = http.get('http://127.0.0.1:8788/health', { timeout: 2000 }, (res) => {
      res.resume();
      resolve(res.statusCode === 200);
    });
    req.on('error', () => resolve(false));
    req.on('timeout', () => { req.destroy(); resolve(false); });
  });
}

async function run() {
  if (!fs.existsSync(ENTRY)) {
    log(`ERROR: Missing bridge entry ${ENTRY}`);
    process.exit(1);
  }
  if (await isBridgeAlive()) {
    log('Bridge already running on 127.0.0.1:8788 — exiting duplicate supervisor.');
    process.exit(0);
  }

  let delayMs = 3000;
  function launch() {
    log('Starting Call My Phone AI bridge...');
    const startedAt = Date.now();
    const out = fs.openSync(LOG_FILE, 'a');
    const child = spawn(process.execPath, [ENTRY], {
      cwd: BRIDGE_DIR,
      stdio: ['ignore', out, out],
      windowsHide: true,
    });
    child.on('error', (err) => {
      log(`Spawn error: ${err.message}`);
      try { fs.closeSync(out); } catch {}
      setTimeout(launch, delayMs);
    });
    child.on('exit', (code, signal) => {
      try { fs.closeSync(out); } catch {}
      const ranMs = Date.now() - startedAt;
      if (ranMs > 60000) delayMs = 3000;
      else delayMs = Math.min(30000, delayMs * 2);
      log(`Bridge exited (code=${code}, signal=${signal}, ran=${Math.round(ranMs / 1000)}s). Restarting in ${delayMs / 1000}s...`);
      setTimeout(async () => {
        if (await isBridgeAlive()) {
          log('Another bridge instance is alive on 127.0.0.1:8788 — supervisor exiting.');
          process.exit(0);
        }
        launch();
      }, delayMs);
    });
  }

  launch();
}

run();
