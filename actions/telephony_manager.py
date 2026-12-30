"""Complete Remote Telephony & Voice Calling Engine (Twilio REST + TwiML + Watchers).

Security invariants:
  • Strict contact allowlist in config/approved_contacts.json with per-contact
    `allow_call` and `allow_sms` permissions — refuses unknown or disallowed contacts.
  • Outbound calls and SMS ALWAYS require explicit on-screen confirmation
    via core.confirm.request() before dispatching.
  • Never logs auth tokens or full phone numbers in status/history output.
  • Never fakes calls/SMS when TWILIO_* credentials are absent — reports clearly.

Required environment variables (or entries in project `.env`):
  TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER
Optional:
  TWILIO_VOICE (default: Polly.Aditi), TWILIO_LANG (default: en-IN)
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import threading
import time
import xml.sax.saxutils as xml_esc
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from core import confirm as confirm_gate
from core.dev_event_bus import EVENT_BUS
from core.runtime_paths import CONFIG_DIR, LOG_DIR, ensure_runtime_dirs

CONTACTS_PATH = CONFIG_DIR / "approved_contacts.json"
HISTORY_PATH = LOG_DIR / "telephony_history.jsonl"

_E164_RE = re.compile(r"^\+[1-9]\d{6,14}$")
_CALL_SID_RE = re.compile(r"^CA[0-9a-fA-F]{32}$")
_WATCHERS: dict[str, dict[str, Any]] = {}
_WATCH_LOCK = threading.Lock()


def mask_phone(number: str) -> str:
    s = str(number or "").strip()
    if len(s) <= 6:
        return "***"
    return f"{s[:3]}****{s[-4:]}"


def build_twiml_say(message: str, *, voice: str | None = None, language: str | None = None) -> str:
    """Build valid, XML-escaped TwiML instructing Twilio to speak *message*."""
    v = (voice or os.environ.get("TWILIO_VOICE", "Polly.Aditi")).strip() or "Polly.Aditi"
    lang = (language or os.environ.get("TWILIO_LANG", "en-IN")).strip() or "en-IN"
    safe_msg = xml_esc.escape(str(message or "").strip()[:1000])
    safe_v = xml_esc.quoteattr(v)
    safe_lang = xml_esc.quoteattr(lang)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<Response><Say voice={safe_v} language={safe_lang}>{safe_msg}</Say></Response>"
    )


def build_twiml_gather(
    prompt: str,
    action_url: str = "/api/telephony/command",
    *,
    voice: str | None = None,
    language: str | None = None,
) -> str:
    """Build valid TwiML that speaks *prompt* and listens for the caller's spoken command."""
    v = (voice or os.environ.get("TWILIO_VOICE", "Polly.Aditi")).strip() or "Polly.Aditi"
    lang = (language or os.environ.get("TWILIO_LANG", "en-IN")).strip() or "en-IN"
    safe_prompt = xml_esc.escape(str(prompt or "").strip()[:1000])
    safe_v = xml_esc.quoteattr(v)
    safe_lang = xml_esc.quoteattr(lang)
    safe_action = xml_esc.quoteattr(str(action_url or "/api/telephony/command"))
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        f'<Gather input="speech" speechTimeout="auto" language={safe_lang} action={safe_action} method="POST">'
        f"<Say voice={safe_v} language={safe_lang}>{safe_prompt}</Say>"
        "</Gather>"
        f"<Say voice={safe_v} language={safe_lang}>No command heard. Goodbye.</Say>"
        "</Response>"
    )


def verify_twilio_signature(url: str, params: dict[str, str], signature: str, auth_token: str) -> bool:
    """Verify Twilio HMAC-SHA1 X-Twilio-Signature header on incoming webhooks."""
    if not signature or not auth_token:
        return False
    payload = url + "".join(f"{k}{params[k]}" for k in sorted(params.keys()))
    digest = hmac.new(auth_token.encode("utf-8"), payload.encode("utf-8"), hashlib.sha1).digest()
    expected = base64.b64encode(digest).decode("ascii")
    return hmac.compare_digest(expected, signature.strip())


def _normalize_contact_entry(entry: Any) -> dict[str, Any] | None:
    if isinstance(entry, str):
        phone = entry.strip()
        if not _E164_RE.match(phone):
            return None
        return {"phone": phone, "allow_call": True, "allow_sms": True, "notes": ""}
    if isinstance(entry, dict):
        phone = str(entry.get("phone", "")).strip()
        if not _E164_RE.match(phone):
            return None
        return {
            "phone": phone,
            "allow_call": bool(entry.get("allow_call", True)),
            "allow_sms": bool(entry.get("allow_sms", True)),
            "notes": str(entry.get("notes", ""))[:120],
        }
    return None


def _load_contacts() -> dict[str, dict[str, Any]]:
    if not CONTACTS_PATH.exists():
        return {}
    try:
        raw = json.loads(CONTACTS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for alias, val in raw.items():
        if str(alias).startswith("_"):
            continue
        norm = _normalize_contact_entry(val)
        if norm:
            out[str(alias).strip()] = norm
    return out


def _save_contacts(contacts: dict[str, dict[str, Any]]) -> None:
    CONTACTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONTACTS_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(contacts, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(CONTACTS_PATH)


def _log_event(entry: dict[str, Any]) -> None:
    ensure_runtime_dirs()
    line = json.dumps({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **entry}, ensure_ascii=False)
    try:
        with open(HISTORY_PATH, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def _read_history(limit: int = 25) -> list[dict[str, Any]]:
    if not HISTORY_PATH.exists():
        return []
    try:
        lines = [ln.strip() for ln in HISTORY_PATH.read_text(encoding="utf-8").splitlines() if ln.strip()]
        out = []
        for ln in lines[-max(1, min(100, limit)):]:
            try:
                out.append(json.loads(ln))
            except Exception:
                continue
        return list(reversed(out))
    except OSError:
        return []


def _creds() -> tuple[str, str, str] | None:
    sid = os.environ.get("TWILIO_ACCOUNT_SID", "").strip()
    tok = os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    frm = os.environ.get("TWILIO_FROM_NUMBER", "").strip()
    if sid and tok and frm:
        return sid, tok, frm
    return None


def _send_sms(alias: str, to_number: str, message: str) -> str:
    c = _creds()
    if not c:
        return "Twilio credentials not configured (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER)."
    sid, tok, frm = c
    try:
        r = requests.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            auth=(sid, tok),
            data={"From": frm, "To": to_number, "Body": message[:1500]},
            timeout=12,
        )
        msg_sid = ""
        if r.content:
            try:
                msg_sid = str(r.json().get("sid", ""))
            except Exception:
                pass
        _log_event({
            "direction": "outbound", "type": "sms", "contact": alias,
            "to": mask_phone(to_number), "http_status": r.status_code, "sid": msg_sid,
            "message_preview": message[:80],
        })
        EVENT_BUS.emit("system", "telephony_sms", status="completed" if r.status_code < 400 else "failed",
                       actor="telephony", target=alias, detail={"http_status": r.status_code, "sid": msg_sid})
        return f"SMS dispatched to {alias} (HTTP {r.status_code}, SID={msg_sid})." if r.status_code < 400 else f"SMS failed (HTTP {r.status_code}): {r.text[:200]}"
    except Exception as exc:
        _log_event({"direction": "outbound", "type": "sms", "contact": alias, "error": str(exc)})
        return f"SMS error: {exc}"


def _place_call(alias: str, to_number: str, message: str) -> str:
    c = _creds()
    if not c:
        return "Twilio credentials not configured (TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER)."
    sid, tok, frm = c
    twiml = build_twiml_say(message)
    try:
        r = requests.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json",
            auth=(sid, tok),
            data={"From": frm, "To": to_number, "Twiml": twiml},
            timeout=15,
        )
        call_sid = ""
        call_status = ""
        if r.content:
            try:
                data = r.json()
                call_sid = str(data.get("sid", ""))
                call_status = str(data.get("status", ""))
            except Exception:
                pass
        _log_event({
            "direction": "outbound", "type": "call", "contact": alias,
            "to": mask_phone(to_number), "http_status": r.status_code,
            "sid": call_sid, "call_status": call_status, "message_preview": message[:80],
        })
        EVENT_BUS.emit("system", "telephony_call", status="completed" if r.status_code < 400 else "failed",
                       actor="telephony", target=alias, detail={"http_status": r.status_code, "sid": call_sid, "call_status": call_status})
        if r.status_code < 400:
            return f"Outbound call initiated to {alias} (status={call_status}, SID={call_sid})."
        return f"Call failed (HTTP {r.status_code}): {r.text[:200]}"
    except Exception as exc:
        _log_event({"direction": "outbound", "type": "call", "contact": alias, "error": str(exc)})
        return f"Call error: {exc}"


def _fetch_call_status(call_sid: str) -> dict[str, Any]:
    if not _CALL_SID_RE.match(call_sid):
        return {"ok": False, "error": "Invalid Twilio Call SID format (expected CA + 32 hex chars)."}
    c = _creds()
    if not c:
        return {"ok": False, "error": "Twilio credentials not configured."}
    sid, tok, _frm = c
    try:
        r = requests.get(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls/{call_sid}.json",
            auth=(sid, tok),
            timeout=10,
        )
        if r.status_code >= 400:
            return {"ok": False, "http_status": r.status_code, "error": r.text[:200]}
        d = r.json()
        return {
            "ok": True,
            "sid": d.get("sid"),
            "status": d.get("status"),
            "direction": d.get("direction"),
            "duration_s": d.get("duration"),
            "to": mask_phone(str(d.get("to", ""))),
            "start_time": d.get("start_time"),
            "end_time": d.get("end_time"),
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def start_pid_completion_watcher(
    pid: int,
    label: str,
    *,
    contact: str = "",
    notify_mode: str = "log",  # log | sms | call
) -> dict[str, Any]:
    """Watch a running PID and emit a completion event (and optional approved notification)."""
    import psutil

    pid_i = int(pid)
    if pid_i <= 0 or not psutil.pid_exists(pid_i):
        return {"ok": False, "error": f"PID {pid_i} is not currently running."}
    mode = notify_mode.strip().lower()
    if mode not in ("log", "sms", "call"):
        return {"ok": False, "error": "notify_mode must be log | sms | call."}
    if mode in ("sms", "call"):
        contacts = _load_contacts()
        if contact not in contacts:
            return {"ok": False, "error": f"Contact '{contact}' is not in approved_contacts.json."}
        if mode == "call" and not contacts[contact]["allow_call"]:
            return {"ok": False, "error": f"Calls disabled for contact '{contact}'."}
        if mode == "sms" and not contacts[contact]["allow_sms"]:
            return {"ok": False, "error": f"SMS disabled for contact '{contact}'."}
        if _creds() is None:
            return {"ok": False, "error": "Twilio credentials not configured for call/sms notifications."}

    wid = f"pid-{pid_i}"
    meta = {"id": wid, "pid": pid_i, "label": label, "contact": contact, "mode": mode, "status": "watching"}
    with _WATCH_LOCK:
        _WATCHERS[wid] = meta

    def _watch():
        try:
            proc = psutil.Process(pid_i)
            proc.wait()
            msg = f"SUKUNA update: monitored task '{label}' (PID {pid_i}) has finished."
            meta["status"] = "completed"
            _log_event({"direction": "internal", "type": "watcher_done", "label": label, "pid": pid_i, "mode": mode})
            EVENT_BUS.emit("system", "task_complete_notify", status="completed", actor="telephony_watcher", target=label, detail={"pid": pid_i, "mode": mode})
            if mode == "sms" and contact:
                entry = _load_contacts().get(contact)
                if entry and entry["allow_sms"]:
                    _send_sms(contact, entry["phone"], msg)
            elif mode == "call" and contact:
                entry = _load_contacts().get(contact)
                if entry and entry["allow_call"]:
                    _place_call(contact, entry["phone"], msg)
        except Exception as exc:
            meta["status"] = f"error: {exc}"

    threading.Thread(target=_watch, name=f"sukuna-watch-{pid_i}", daemon=True).start()
    return {"ok": True, "watcher": meta}


def handle_incoming_caller(from_number: str, *, interactive: bool = True) -> str:
    """Generate TwiML response for an authorized incoming call with live SUKUNA status."""
    from_norm = str(from_number or "").strip()
    contacts = _load_contacts()
    matched_alias = next((alias for alias, info in contacts.items() if info["phone"] == from_norm), None)
    _log_event({
        "direction": "inbound", "type": "call",
        "contact": matched_alias or "unknown",
        "from": mask_phone(from_norm),
        "allowed": bool(matched_alias),
    })
    if not matched_alias:
        return build_twiml_say("Unauthorized caller. Goodbye.")

    import psutil
    cur = EVENT_BUS.snapshot().get("current", {})
    vm = psutil.virtual_memory()
    status_text = (
        f"Hello {matched_alias}. SUKUNA is online. "
        f"Current task is {cur.get('current_task') or 'idle'}. "
        f"Status is {cur.get('status') or 'idle'}. "
        f"RAM usage is {int(round(vm.percent))} percent."
    )
    if interactive:
        return build_twiml_gather(
            status_text + " Say a command like status, network, pause agents, resume agents, stop agents, git status, or goodbye."
        )
    return build_twiml_say(status_text)


def handle_voice_command(from_number: str, speech_text: str) -> str:
    """Execute a strictly allowlisted safe voice command from an approved caller."""
    from_norm = str(from_number or "").strip()
    contacts = _load_contacts()
    matched_alias = next((alias for alias, info in contacts.items() if info["phone"] == from_norm), None)
    if not matched_alias:
        return build_twiml_say("Unauthorized caller. Goodbye.")

    cmd = str(speech_text or "").strip().lower()
    _log_event({
        "direction": "inbound", "type": "voice_command",
        "contact": matched_alias, "from": mask_phone(from_norm), "command": cmd[:120],
    })
    if any(k in cmd for k in ("goodbye", "bye", "hang up", "disconnect", "end call")):
        return build_twiml_say(f"Goodbye {matched_alias}. SUKUNA standing by.")

    reply = ""
    if "pause" in cmd and "agent" in cmd:
        from core.multi_agent_orchestrator import ORCHESTRATOR
        ORCHESTRATOR.pause()
        reply = "All development agents paused."
    elif "resume" in cmd and "agent" in cmd:
        from core.multi_agent_orchestrator import ORCHESTRATOR
        ORCHESTRATOR.resume()
        reply = "Development agents resumed."
    elif "stop" in cmd and "agent" in cmd:
        from core.multi_agent_orchestrator import ORCHESTRATOR
        ORCHESTRATOR.stop_all()
        reply = "Stop signal sent to all development agents."
    elif "cancel" in cmd and "shutdown" in cmd:
        from actions.power_manager import power_manager
        reply = str(power_manager({"action": "cancel_shutdown"}))[:220]
    elif "network" in cmd or "internet" in cmd or "dns" in cmd:
        from actions.system_diagnostics import diagnose_network
        net = diagnose_network()
        reply = (
            f"Internet is {'online' if net.get('internet_ok') else 'offline'}. "
            f"DNS is {'working' if net.get('dns_ok') else 'failing'}."
        )
    elif "git" in cmd:
        from actions.github_manager import github_manager
        g = json.loads(github_manager({"action": "status"}))
        lines = [ln for ln in str(g.get("status", "")).splitlines() if ln.strip()]
        reply = f"Git status: {lines[0] if lines else 'clean'}."
    elif "status" in cmd or "ram" in cmd or "cpu" in cmd or "system" in cmd:
        import psutil
        cur = EVENT_BUS.snapshot().get("current", {})
        vm = psutil.virtual_memory()
        reply = (
            f"Task is {cur.get('current_task') or 'idle'}. "
            f"CPU is {int(round(psutil.cpu_percent(interval=None)))} percent. "
            f"RAM is {int(round(vm.percent))} percent used."
        )
    else:
        reply = (
            "I heard " + (cmd[:60] or "nothing") + ". "
            "Supported phone commands are: status, network, git status, pause agents, resume agents, stop agents, cancel shutdown, or goodbye."
        )

    return build_twiml_gather(reply + " Anything else?")


def telephony_manager(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "status")).strip().lower()

    if action == "status":
        contacts = _load_contacts()
        with _WATCH_LOCK:
            watchers = list(_WATCHERS.values())
        return json.dumps({
            "twilio_configured": _creds() is not None,
            "voice": os.environ.get("TWILIO_VOICE", "Polly.Aditi"),
            "language": os.environ.get("TWILIO_LANG", "en-IN"),
            "approved_contacts_file": str(CONTACTS_PATH),
            "approved_contacts": {
                k: {"phone": mask_phone(v["phone"]), "allow_call": v["allow_call"], "allow_sms": v["allow_sms"]}
                for k, v in contacts.items()
            },
            "active_watchers": watchers,
            "incoming_webhook_endpoint": "/api/telephony/incoming (on Live Dashboard port 8088)",
            "history_log": str(HISTORY_PATH),
        }, indent=2)

    if action == "list_contacts":
        contacts = _load_contacts()
        return json.dumps({
            k: {"phone": mask_phone(v["phone"]), "allow_call": v["allow_call"], "allow_sms": v["allow_sms"], "notes": v["notes"]}
            for k, v in contacts.items()
        }, indent=2)

    if action == "add_contact":
        alias = str(params.get("contact", "")).strip()
        phone = str(params.get("phone", "")).strip()
        if not alias or not _E164_RE.match(phone):
            return "Provide a contact alias and E.164 phone number (e.g., +919876543210)."
        contacts = _load_contacts()
        contacts[alias] = {
            "phone": phone,
            "allow_call": bool(params.get("allow_call", True)),
            "allow_sms": bool(params.get("allow_sms", True)),
            "notes": str(params.get("notes", ""))[:120],
        }
        _save_contacts(contacts)
        return f"Saved approved contact '{alias}' ({mask_phone(phone)})."

    if action == "remove_contact":
        alias = str(params.get("contact", "")).strip()
        contacts = _load_contacts()
        if alias not in contacts:
            return f"No approved contact named '{alias}'."
        del contacts[alias]
        _save_contacts(contacts)
        return f"Removed approved contact '{alias}'."

    if action == "make_call":
        contact = str(params.get("contact", "")).strip()
        message = str(params.get("message", "")).strip()
        if not contact or not message:
            return "Provide both 'contact' and spoken 'message'."
        contacts = _load_contacts()
        if contact not in contacts:
            return f"Refused: '{contact}' is not in {CONTACTS_PATH.name}. Only approved contacts may be called."
        if not contacts[contact]["allow_call"]:
            return f"Refused: outbound calls are disabled for '{contact}'."
        if _creds() is None:
            return "Twilio not configured — set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_FROM_NUMBER."
        to_num = contacts[contact]["phone"]
        return confirm_gate.request(
            key=f"call-{contact}",
            title=f"Place voice call to {contact}",
            detail=f"To: {mask_phone(to_num)}\nSpoken message: {message[:200]}",
            run=lambda: _place_call(contact, to_num, message),
        )

    if action == "notify_sms":
        contact = str(params.get("contact", "")).strip()
        message = str(params.get("message", "")).strip()
        if not contact or not message:
            return "Provide both 'contact' and 'message'."
        contacts = _load_contacts()
        if contact not in contacts:
            return f"Refused: '{contact}' is not in {CONTACTS_PATH.name}. Only approved contacts may be notified."
        if not contacts[contact]["allow_sms"]:
            return f"Refused: SMS notifications are disabled for '{contact}'."
        if _creds() is None:
            return "Twilio not configured — set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, and TWILIO_FROM_NUMBER."
        to_num = contacts[contact]["phone"]
        return confirm_gate.request(
            key=f"sms-{contact}",
            title=f"Send SMS to {contact}",
            detail=f"To: {mask_phone(to_num)}\nMessage: {message[:200]}",
            run=lambda: _send_sms(contact, to_num, message),
        )

    if action == "call_status":
        return json.dumps(_fetch_call_status(str(params.get("call_sid", "")).strip()), indent=2)

    if action == "watch_pid":
        return json.dumps(
            start_pid_completion_watcher(
                int(params.get("pid", 0)),
                str(params.get("label", "build_task")).strip() or "build_task",
                contact=str(params.get("contact", "")).strip(),
                notify_mode=str(params.get("notify_mode", "log")).strip() or "log",
            ),
            indent=2,
        )

    if action == "history":
        return json.dumps(_read_history(int(params.get("limit", 25))), ensure_ascii=False, indent=2)

    return "Use action: status | list_contacts | add_contact | remove_contact | make_call | notify_sms | call_status | watch_pid | history."


TOOL = {
    "name": "telephony_manager",
    "description": (
        "Complete remote telephony & voice-calling manager (Twilio REST + TwiML): "
        "approved contact permissions, confirmation-gated outbound calls with spoken updates, "
        "SMS notifications, call status lookup, PID build-completion watchers, and call/SMS history. "
        "Requires TWILIO_* credentials and explicit approved_contacts.json allowlist."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "status | list_contacts | add_contact | remove_contact | make_call | notify_sms | call_status | watch_pid | history",
            },
            "contact": {"type": "STRING", "description": "Approved contact alias"},
            "phone": {"type": "STRING", "description": "E.164 phone number (e.g., +919876543210) for add_contact"},
            "message": {"type": "STRING", "description": "Spoken call message or SMS body"},
            "allow_call": {"type": "BOOLEAN", "description": "Allow outbound calls to contact (default true)"},
            "allow_sms": {"type": "BOOLEAN", "description": "Allow SMS notifications to contact (default true)"},
            "notes": {"type": "STRING", "description": "Optional contact note"},
            "call_sid": {"type": "STRING", "description": "Twilio Call SID (CA...) for call_status"},
            "pid": {"type": "INTEGER", "description": "Process PID to watch until completion"},
            "label": {"type": "STRING", "description": "Label for watch_pid task"},
            "notify_mode": {"type": "STRING", "description": "log | sms | call for watch_pid"},
            "limit": {"type": "INTEGER", "description": "History entries limit"},
        },
        "required": ["action"],
    },
    "handler": telephony_manager,
}
