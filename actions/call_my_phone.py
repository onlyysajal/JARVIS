"""Auto-discovered SUKUNA tool for calling the user's Android phone over Wi-Fi WebRTC.

Integrates the installed `call-my-phone-ai` skill (`tools/call-my-phone-ai/`).
Talks strictly to the loopback-only bridge API (`http://127.0.0.1:8788`).
Never reads secrets, API keys, tokens, or passwords aloud in call summaries.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from core.runtime_paths import BASE_DIR

BRIDGE_URL = "http://127.0.0.1:8788"
BRIDGE_DIR = BASE_DIR / "tools" / "call-my-phone-ai" / "bridge"
SKILL_MD = BASE_DIR / ".agents" / "skills" / "call-my-phone-ai" / "SKILL.md"
FIREWALL_SCRIPT = BASE_DIR / "tools" / "call-my-phone-ai" / "scripts" / "setup-firewall.ps1"

_SECRET_RE = re.compile(
    r"(?:\bAIza[0-9A-Za-z\-_]{16,}\b|\bgh[pousr]_[0-9A-Za-z]{16,}\b|\bsk-[0-9A-Za-z]{16,}\b"
    r"|\bAC[0-9a-fA-F]{32}\b|\b(?:api[_ -]?key|auth[_ -]?token|password|passwd|secret|otp|cvv)\s*[:=]\s*\S+)",
    re.IGNORECASE,
)


def _sanitize(text: str, limit: int = 500) -> str:
    s = _SECRET_RE.sub("[REDACTED]", str(text or "").strip())
    return s[:limit]


def _out(payload: dict[str, Any], spoken: str = "") -> str:
    if spoken and "spoken_summary" not in payload:
        payload = {**payload, "spoken_summary": spoken}
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _http_json(method: str, path: str, body: dict[str, Any] | None = None, timeout_s: float = 5.0) -> tuple[int, dict[str, Any]]:
    url = BRIDGE_URL.rstrip("/") + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw) if raw.strip() else {"error": str(exc)}
        except Exception:
            parsed = {"error": raw[:300] or str(exc)}
        return exc.code, parsed
    except Exception as exc:
        return 0, {"error": str(exc)}


def _start_bridge() -> dict[str, Any]:
    dist_entry = BRIDGE_DIR / "dist" / "index.js"
    if not dist_entry.is_file():
        return {
            "ok": False,
            "error": "Bridge is not built yet. Run npm install && npm run build inside tools/call-my-phone-ai/bridge.",
        }
    code, health = _http_json("GET", "/health", timeout_s=1.5)
    if code == 200 and health.get("ok"):
        return {"ok": True, "already_running": True, "health": health, "dashboard": f"{BRIDGE_URL}/"}

    node_exe = shutil.which("node")
    if not node_exe:
        return {"ok": False, "error": "node executable not found on PATH."}

    subprocess.Popen(
        [node_exe, str(dist_entry)],
        cwd=str(BRIDGE_DIR),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        shell=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
    )
    for _ in range(20):
        time.sleep(0.25)
        code, health = _http_json("GET", "/health", timeout_s=1.0)
        if code == 200 and health.get("ok"):
            return {"ok": True, "started": True, "health": health, "dashboard": f"{BRIDGE_URL}/"}
    return {"ok": False, "error": "Bridge process started but /health did not respond on 127.0.0.1:8788."}


def call_my_phone(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "status")).strip().lower()

    if action == "status":
        code, health = _http_json("GET", "/health", timeout_s=2.5)
        if code == 200:
            connected = bool(health.get("phoneConnected"))
            msg = (
                "Call bridge is online and phone is connected."
                if connected else
                "Call bridge is online, but your phone is not paired/connected yet. Open http://127.0.0.1:8788/ to scan the QR code."
            )
            return _out(
                {"ok": True, "bridge_online": True, "phoneConnected": connected, "health": health, "dashboard": f"{BRIDGE_URL}/"},
                msg,
            )
        return _out(
            {
                "ok": False,
                "bridge_online": False,
                "phoneConnected": False,
                "error": health.get("error", "Bridge offline"),
                "skill_installed": SKILL_MD.is_file(),
                "bridge_built": (BRIDGE_DIR / "dist" / "index.js").is_file(),
                "next_step": "Call call_my_phone(action='start_bridge') to start the local bridge.",
            },
            "Phone call bridge is offline. Start it to pair or call your phone.",
        )

    if action == "start_bridge":
        res = _start_bridge()
        hint = "Call bridge started — scan the QR code at http://127.0.0.1:8788/." if res.get("ok") else res.get("error", "")
        return _out(res, hint)

    if action == "cancel":
        code, res = _http_json("POST", "/cancel", {}, timeout_s=4.0)
        ok = code in (200, 201, 204)
        return _out({"ok": ok, "status_code": code, **res}, "Call cancelled." if ok else "Could not cancel call.")

    if action == "call":
        caller = _sanitize(params.get("caller_name") or params.get("callerName") or "SUKUNA", 40) or "SUKUNA"
        title = _sanitize(params.get("title") or "SUKUNA Call", 80) or "SUKUNA Call"
        summary = _sanitize(params.get("summary") or "Checking in with a status update.", 500)
        question = _sanitize(params.get("question") or "", 200)
        urgency = str(params.get("urgency") or "high").strip().lower()
        if urgency not in ("low", "normal", "high"):
            urgency = "high"
        wait = bool(params.get("wait", True))
        wait_timeout = max(15, min(300, int(params.get("wait_timeout_sec") or params.get("waitTimeoutSec") or 120)))

        body: dict[str, Any] = {
            "callerName": caller,
            "title": title,
            "summary": summary,
            "urgency": urgency,
            "wait": wait,
            "waitTimeoutSec": wait_timeout,
        }
        if question:
            body["question"] = question

        code, res = _http_json("POST", "/call", body, timeout_s=(wait_timeout + 10 if wait else 8.0))
        if code in (200, 201):
            st = str(res.get("state", "INITIATED"))
            reply = str(res.get("userReply") or res.get("decision") or "").strip()
            spoken = f"Call {st.lower()}." + (f" Reply: {reply[:100]}" if reply else "")
            return _out({"ok": True, "status_code": code, **res}, spoken)
        return _out(
            {"ok": False, "status_code": code, "error": res.get("error", f"HTTP {code}"), **res},
            f"Could not place phone call: {res.get('error', 'bridge unreachable')}",
        )

    if action == "setup_guide":
        return _out(
            {
                "ok": True,
                "skill_path": str(SKILL_MD),
                "bridge_dir": str(BRIDGE_DIR),
                "bridge_built": (BRIDGE_DIR / "dist" / "index.js").is_file(),
                "dashboard_url": f"{BRIDGE_URL}/",
                "firewall_script": str(FIREWALL_SCRIPT),
                "steps": [
                    "1. Run tools/call-my-phone-ai/scripts/setup-firewall.ps1 once in Administrator PowerShell (LocalSubnet only: TCP 8787, UDP 49152-49252).",
                    "2. Call call_my_phone(action='start_bridge') and open http://127.0.0.1:8788/ to view the pairing QR code.",
                    "3. Install the Call My Phone AI Android app (separate from SUKUNA wake app, source in tools/call-my-phone-ai/android) and scan the QR code on the same Wi-Fi.",
                    "4. Test with loopback mode first ($0), then switch VOICE_PROVIDER in tools/call-my-phone-ai/.env to openai-compat (Groq/Gemini/Ollama) if you want live AI replies on calls.",
                ],
            },
            "Call My Phone AI setup steps shown on screen.",
        )

    return _out({
        "ok": False,
        "error": f"Unknown action '{action}'.",
        "actions": ["status", "start_bridge", "call", "cancel", "setup_guide"],
    })


TOOL = {
    "name": "call_my_phone",
    "description": (
        "Call the user's Android phone over local Wi-Fi WebRTC using the installed call-my-phone-ai skill "
        "(default callerName='SUKUNA', zero Twilio fees). Actions: status | start_bridge | call | cancel | setup_guide. "
        "Never include secrets, API keys, tokens, or passwords in summary or question."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "status | start_bridge | call | cancel | setup_guide"},
            "caller_name": {"type": "STRING", "description": "Caller name displayed on phone (default: SUKUNA)."},
            "title": {"type": "STRING", "description": "Short reason/title shown on incoming call screen."},
            "summary": {"type": "STRING", "description": "Concise spoken context/summary (no secrets)."},
            "question": {"type": "STRING", "description": "Optional spoken decision question for the user."},
            "urgency": {"type": "STRING", "description": "low | normal | high"},
            "wait": {"type": "BOOLEAN", "description": "Wait for call outcome & spoken reply (default true)."},
            "wait_timeout_sec": {"type": "INTEGER", "description": "Max seconds to wait for outcome (15..300)."},
        },
        "required": ["action"],
    },
    "handler": call_my_phone,
}
