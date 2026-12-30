import qrcode from "qrcode-terminal";
import { loadConfig } from "./config.js";

const config = loadConfig();
const BASE = `http://127.0.0.1:${config.loopbackApiPort}`;

function parseFlags(args: string[]): Record<string, string | boolean> {
  const out: Record<string, string | boolean> = {};
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (!a.startsWith("--")) continue;
    const key = a.slice(2);
    const next = args[i + 1];
    if (!next || next.startsWith("--")) {
      out[key] = true;
    } else {
      out[key] = next;
      i++;
    }
  }
  return out;
}

async function main(): Promise<void> {
  const [cmd = "status", ...rest] = process.argv.slice(2);
  const flags = parseFlags(rest);

  if (cmd === "status") {
    const res = await fetch(`${BASE}/health`);
    console.log(await res.text());
    return;
  }

  if (cmd === "pair") {
    const res = await fetch(`${BASE}/pair`);
    const data = (await res.json()) as { pairing: Record<string, unknown> };
    const raw = JSON.stringify(data.pairing);
    qrcode.generate(raw, { small: true });
    console.log("\nPairing JSON:\n" + raw);
    return;
  }

  if (cmd === "cancel") {
    const res = await fetch(`${BASE}/cancel`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ callId: typeof flags.id === "string" ? flags.id : undefined }),
    });
    console.log(await res.text());
    return;
  }

  if (cmd === "call") {
    const title = typeof flags.title === "string" ? flags.title : "Task finished";
    const summary = typeof flags.summary === "string" ? flags.summary : "Your AI task just completed and needs your attention.";
    const question = typeof flags.question === "string" ? flags.question : undefined;
    const callerName = typeof flags.caller === "string" ? flags.caller : undefined;
    const wait = Boolean(flags.wait);

    const res = await fetch(`${BASE}/call`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        title,
        summary,
        question,
        callerName,
        urgency: flags.urgent ? "high" : "normal",
        wait,
      }),
    });
    const text = await res.text();
    console.log(text);
    if (!res.ok) process.exit(1);
    return;
  }

  console.error(`Unknown command: ${cmd}. Use: status | pair | call | cancel`);
  process.exit(1);
}

main().catch((err) => {
  console.error("CLI error (is bridge running?):", (err as Error).message);
  process.exit(1);
});
