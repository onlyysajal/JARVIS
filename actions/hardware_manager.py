"""Hardware & peripheral discovery (USB, COM/UART, Bluetooth, network) with allowlisted serial I/O.

Uses built-in Windows PnP/CIM queries for discovery (zero extra installs).
Serial port read/write requires `pyserial` AND explicit allowlisting inside
`config/hardware_allowlist.json` — never touches unauthorized devices.
"""

from __future__ import annotations

import importlib.util
import json
import platform
import subprocess
from pathlib import Path
from typing import Any

from core.runtime_paths import CONFIG_DIR

ALLOWLIST_PATH = CONFIG_DIR / "hardware_allowlist.json"


def _load_allowlist() -> list[dict[str, Any]]:
    if not ALLOWLIST_PATH.exists():
        return []
    try:
        data = json.loads(ALLOWLIST_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _ps_json(cmd: str, timeout: float = 10.0) -> list[dict[str, Any]]:
    if platform.system() != "Windows":
        return []
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", f"$x = @({cmd}); if($x.Count -eq 0){{'[]'}}else{{$x | ConvertTo-Json -Compress -Depth 2}}"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if r.returncode != 0 or not r.stdout.strip():
            return []
        data = json.loads(r.stdout.strip())
        return data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
    except Exception:
        return []


def list_devices(kind: str = "all") -> dict[str, Any]:
    k = str(kind or "all").strip().lower()
    out: dict[str, Any] = {
        "pyserial_installed": importlib.util.find_spec("serial") is not None,
        "allowlist_file": str(ALLOWLIST_PATH),
    }
    if k in ("all", "usb"):
        out["usb"] = _ps_json("Get-PnpDevice -Class USB -Status OK -ErrorAction SilentlyContinue | Select-Object -First 25 FriendlyName,InstanceId")
    if k in ("all", "bluetooth"):
        out["bluetooth"] = _ps_json("Get-PnpDevice -Class Bluetooth -Status OK -ErrorAction SilentlyContinue | Select-Object -First 25 FriendlyName,InstanceId")
    if k in ("all", "network"):
        out["network"] = _ps_json("Get-PnpDevice -Class Net -Status OK -ErrorAction SilentlyContinue | Select-Object -First 20 FriendlyName,InstanceId")
    if k in ("all", "serial", "com"):
        out["serial_ports"] = _ps_json("Get-CimInstance Win32_SerialPort -ErrorAction SilentlyContinue | Select-Object DeviceID,Name,Description")
        out["authorized_ports"] = [e.get("port") for e in _load_allowlist() if isinstance(e, dict)]
    return out


def serial_write(port: str, data: str, baud: int = 9600) -> dict[str, Any]:
    p = str(port or "").strip().upper()
    allow = {str(e.get("port", "")).strip().upper(): e for e in _load_allowlist() if isinstance(e, dict)}
    if p not in allow:
        return {
            "ok": False,
            "error": f"Port '{p}' is not authorized in {ALLOWLIST_PATH.name}. Add it explicitly before communicating.",
        }
    if importlib.util.find_spec("serial") is None:
        return {"ok": False, "error": "pyserial is not installed (`python -m pip install pyserial`)."}
    import serial  # type: ignore

    eff_baud = int(allow[p].get("baud", baud))
    try:
        with serial.Serial(p, baudrate=eff_baud, timeout=2.0) as ser:
            ser.write(data.encode("utf-8"))
            ser.flush()
            reply = ser.readline().decode("utf-8", errors="replace").strip()
        return {"ok": True, "port": p, "baud": eff_baud, "reply": reply}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def hardware_manager(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "list_devices")).strip().lower()
    if action == "list_devices":
        return json.dumps(list_devices(str(params.get("kind", "all"))), ensure_ascii=False, indent=2)
    if action == "serial_write":
        return json.dumps(
            serial_write(str(params.get("port", "")), str(params.get("data", "")), int(params.get("baud", 9600))),
            ensure_ascii=False,
            indent=2,
        )
    if action == "allowlist":
        return json.dumps({"path": str(ALLOWLIST_PATH), "entries": _load_allowlist()}, ensure_ascii=False, indent=2)
    return "Use action: list_devices | serial_write | allowlist."


TOOL = {
    "name": "hardware_manager",
    "description": (
        "Discover connected USB, Bluetooth, Network, and COM/Serial devices on Windows. "
        "Serial read/write requires pyserial and explicit device allowlisting in config/hardware_allowlist.json."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "list_devices | serial_write | allowlist"},
            "kind": {"type": "STRING", "description": "all | usb | bluetooth | network | serial"},
            "port": {"type": "STRING", "description": "Authorized COM port (e.g., COM3)"},
            "data": {"type": "STRING", "description": "UTF-8 payload for serial_write"},
            "baud": {"type": "INTEGER", "description": "Baud rate (default 9600)"},
        },
        "required": ["action"],
    },
    "handler": hardware_manager,
}
