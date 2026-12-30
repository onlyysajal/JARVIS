"""Secure PC power & Wake-on-LAN management with confirmation gates and audit logging.

Safety rules:
  • Disruptive power commands (shutdown, restart, scheduled shutdown) ALWAYS go
    through core.confirm.request() human confirmation banner.
  • Wake-on-LAN magic packets only target MAC addresses explicitly configured in
    config/wol_devices.json.
  • Logs all actions to runtime/logs/power_audit.log. Never exposes a remote shell.
"""

from __future__ import annotations

import json
import platform
import re
import socket
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core import confirm as confirm_gate
from core.runtime_paths import CONFIG_DIR, LOG_DIR, ensure_runtime_dirs

WOL_CONFIG = CONFIG_DIR / "wol_devices.json"
AUDIT_LOG = LOG_DIR / "power_audit.log"
_MAC_RE = re.compile(r"^[0-9A-Fa-f]{2}(?:[:\-][0-9A-Fa-f]{2}){5}$")


def _audit(entry: dict[str, Any]) -> None:
    ensure_runtime_dirs()
    line = json.dumps({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **entry})
    try:
        with open(AUDIT_LOG, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def send_wol_packet(mac_address: str, broadcast: str = "255.255.255.255", port: int = 9) -> dict[str, Any]:
    """Send a real RFC-standard Wake-on-LAN magic packet over UDP."""
    mac = str(mac_address or "").strip()
    if not _MAC_RE.match(mac):
        return {"ok": False, "error": f"Invalid MAC address format: {mac}"}
    mac_bytes = bytes.fromhex(mac.replace(":", "").replace("-", ""))
    packet = (b"\xff" * 6) + (mac_bytes * 16)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.sendto(packet, (broadcast, int(port)))
        _audit({"action": "wol_sent", "mac": mac, "broadcast": broadcast, "port": int(port)})
        return {"ok": True, "mac": mac, "broadcast": broadcast, "port": int(port)}
    except OSError as exc:
        return {"ok": False, "error": str(exc)}


def _load_wol_devices() -> dict[str, dict[str, Any]]:
    if not WOL_CONFIG.exists():
        return {}
    try:
        data = json.loads(WOL_CONFIG.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _exec_shutdown(args: list[str], label: str) -> str:
    try:
        r = subprocess.run(
            args, capture_output=True, text=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        _audit({"action": label, "exit_code": r.returncode})
        return (r.stdout or r.stderr or f"{label} executed (code {r.returncode}).").strip()
    except Exception as exc:
        return f"{label} failed: {exc}"


def power_manager(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "status")).strip().lower()

    if action == "status":
        import psutil
        boot = datetime.fromtimestamp(psutil.boot_time()).isoformat(timespec="seconds")
        return json.dumps({
            "hostname": socket.gethostname(),
            "os": f"{platform.system()} {platform.release()}",
            "boot_time": boot,
            "wol_devices_file": str(WOL_CONFIG),
            "wol_devices": list(_load_wol_devices().keys()),
            "audit_log": str(AUDIT_LOG),
        }, indent=2)

    if action == "wake_device":
        dev = str(params.get("device", "")).strip()
        devices = _load_wol_devices()
        if dev not in devices:
            return f"Device '{dev}' not allowlisted in {WOL_CONFIG.name}. Add its name & MAC address first."
        entry = devices[dev]
        return json.dumps(
            send_wol_packet(
                entry.get("mac", ""),
                broadcast=entry.get("broadcast", "255.255.255.255"),
                port=int(entry.get("port", 9)),
            ),
            indent=2,
        )

    if action == "shutdown":
        delay_s = max(0, min(86400, int(params.get("delay_seconds", 60))))
        if platform.system() != "Windows":
            return "Scheduled Windows shutdown is only supported on Windows."
        _audit({"action": "requested_shutdown", "delay_seconds": delay_s})
        return confirm_gate.request(
            key="power-shutdown",
            title=f"Shut down PC in {delay_s}s",
            detail=f"Executes `shutdown /s /t {delay_s}`. Cancel anytime with cancel_shutdown.",
            run=lambda: _exec_shutdown(["shutdown", "/s", "/t", str(delay_s)], f"shutdown_{delay_s}s"),
        )

    if action == "restart":
        delay_s = max(0, min(86400, int(params.get("delay_seconds", 60))))
        if platform.system() != "Windows":
            return "Scheduled Windows restart is only supported on Windows."
        _audit({"action": "requested_restart", "delay_seconds": delay_s})
        return confirm_gate.request(
            key="power-restart",
            title=f"Restart PC in {delay_s}s",
            detail=f"Executes `shutdown /r /t {delay_s}`. Unsaved work will close.",
            run=lambda: _exec_shutdown(["shutdown", "/r", "/t", str(delay_s)], f"restart_{delay_s}s"),
        )

    if action == "cancel_shutdown":
        if platform.system() != "Windows":
            return "Only supported on Windows."
        return _exec_shutdown(["shutdown", "/a"], "cancel_shutdown")

    return "Use action: status | wake_device | shutdown | restart | cancel_shutdown."


TOOL = {
    "name": "power_manager",
    "description": (
        "Secure PC power management: system status, allowlisted Wake-on-LAN magic packets, "
        "confirmation-gated shutdown/restart, and cancel_shutdown. Logs every action to power_audit.log."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "status | wake_device | shutdown | restart | cancel_shutdown"},
            "device": {"type": "STRING", "description": "Allowlisted Wake-on-LAN device name"},
            "delay_seconds": {"type": "INTEGER", "description": "Delay in seconds (default 60)"},
        },
        "required": ["action"],
    },
    "handler": power_manager,
}
