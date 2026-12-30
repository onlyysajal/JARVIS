"""Intelligent system configuration, network, DNS, audio, and environment diagnostics.

Never modifies critical system configurations blindly:
  • Read-only checks run immediately.
  • System-altering actions (e.g., DNS cache flush) require explicit approval via
    core.confirm.request().
  • Environment variable output strictly redacts secret-looking keys.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from core import confirm as confirm_gate
from core.runtime_paths import BASE_DIR

_SECRET_ENV_TOKENS = ("key", "token", "secret", "password", "passwd", "auth", "cred")


def _safe_run(args: list[str], timeout: float = 8.0) -> tuple[int, str, str]:
    try:
        r = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except FileNotFoundError:
        return 127, "", f"Command not found: {args[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", f"Timed out after {timeout}s"
    except Exception as exc:
        return 1, "", str(exc)


def diagnose_network(host: str = "google.com") -> dict[str, Any]:
    """Real DNS resolution, TCP reachability, and latency check."""
    result: dict[str, Any] = {"target_host": host, "dns_ok": False, "internet_ok": False, "issues": [], "recommendations": []}

    t0 = time.monotonic()
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        ips = sorted({str(i[4][0]) for i in infos})
        result["dns_ok"] = True
        result["resolved_ips"] = ips[:5]
        result["dns_ms"] = round((time.monotonic() - t0) * 1000, 1)
    except socket.gaierror as exc:
        result["issues"].append(f"DNS lookup failed for {host}: {exc}")
        result["recommendations"].append("Run flush_dns (requires confirmation) or check router/DNS settings (e.g., 1.1.1.1 / 8.8.8.8).")

    t1 = time.monotonic()
    try:
        with socket.create_connection((host, 443), timeout=3.5):
            result["internet_ok"] = True
            result["tcp_443_ms"] = round((time.monotonic() - t1) * 1000, 1)
    except OSError as exc:
        result["issues"].append(f"TCP 443 connection to {host} failed: {exc}")
        result["recommendations"].append("Check Wi-Fi/Ethernet status, firewall, or proxy/VPN configuration.")

    # Direct IP reachability differentiates DNS failure from full outage
    if not result["dns_ok"]:
        try:
            with socket.create_connection(("1.1.1.1", 443), timeout=2.5):
                result["ip_reachable_without_dns"] = True
                result["recommendations"].append("Internet works by IP but DNS failed — flush DNS or switch DNS server.")
        except OSError:
            result["ip_reachable_without_dns"] = False

    return result


def diagnose_env() -> dict[str, Any]:
    """Verify PATH entries, Python runtime, and redacted environment summary."""
    path_entries = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p.strip()]
    missing_paths = [p for p in path_entries if not Path(p).exists()]
    redacted_vars: dict[str, str] = {}
    for k in sorted(os.environ.keys()):
        if k.upper() in ("PATH", "PATHEXT", "COMSPEC", "OS", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "VIRTUAL_ENV", "CONDA_DEFAULT_ENV", "PYTHONUTF8", "SUKUNA_BASE_DIR"):
            redacted_vars[k] = os.environ[k][:180]
        elif any(tok in k.lower() for tok in _SECRET_ENV_TOKENS):
            redacted_vars[k] = "<REDACTED>"

    return {
        "os": f"{platform.system()} {platform.release()} ({platform.version()})",
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "python_exe": sys.executable,
        "base_dir": str(BASE_DIR),
        "path_entries_total": len(path_entries),
        "path_entries_missing": missing_paths[:10],
        "env_summary": redacted_vars,
    }


def diagnose_audio() -> dict[str, Any]:
    """Detect active input/output devices and warn about Bluetooth HFP music conflicts."""
    info: dict[str, Any] = {"inputs": [], "outputs": [], "warnings": []}
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        seen_in: set[str] = set()
        seen_out: set[str] = set()
        for d in devices:
            name = str(d.get("name", ""))
            low = name.lower()
            if "@system32" in low or "mapper" in low or "primary sound" in low:
                continue
            if d.get("max_input_channels", 0) > 0 and name not in seen_in:
                seen_in.add(name)
                info["inputs"].append(name)
            if d.get("max_output_channels", 0) > 0 and name not in seen_out:
                seen_out.add(name)
                info["outputs"].append(name)
        has_bt_hfp = any("hands-free" in n.lower() for n in info["inputs"])
        has_bt_stereo = any("stereo" in n.lower() and "headphone" in n.lower() for n in info["outputs"])
        if has_bt_hfp and has_bt_stereo:
            info["warnings"].append(
                "Bluetooth headset detected with both Stereo (music) and Hands-Free (mic) profiles. "
                "Keep background wake word on the built-in laptop mic so stereo music is never cut off."
            )
    except Exception as exc:
        info["error"] = str(exc)
    return info


def diagnose_permissions() -> dict[str, Any]:
    """Check write access to project runtime dirs and Windows mic privacy setting."""
    checks = {}
    for label, path in (
        ("base_dir_writable", BASE_DIR),
        ("runtime_dir_writable", BASE_DIR / "runtime"),
        ("config_dir_writable", BASE_DIR / "config"),
    ):
        try:
            path.mkdir(parents=True, exist_ok=True)
            probe = path / ".perm_probe.tmp"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink()
            checks[label] = True
        except OSError:
            checks[label] = False

    if platform.system() == "Windows":
        rc, out, _ = _safe_run([
            "powershell", "-NoProfile", "-Command",
            "(Get-ItemProperty -Path 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\CapabilityAccessManager\\ConsentStore\\microphone' -ErrorAction SilentlyContinue).Value",
        ])
        checks["windows_mic_permission"] = out.strip() if rc == 0 else "unknown"
    return checks


def full_report() -> dict[str, Any]:
    """Run all read-only diagnostics together."""
    import psutil
    vm = psutil.virtual_memory()
    du = shutil.disk_usage(str(BASE_DIR))
    net = diagnose_network()
    env = diagnose_env()
    aud = diagnose_audio()
    perms = diagnose_permissions()
    return {
        "system": {
            "os": env["os"],
            "python": env["python"],
            "ram_available_gb": round(vm.available / (1024 ** 3), 2),
            "ram_total_gb": round(vm.total / (1024 ** 3), 2),
            "disk_free_gb": round(du.free / (1024 ** 3), 2),
        },
        "network": net,
        "audio": aud,
        "permissions": perms,
        "missing_path_entries": env["path_entries_missing"],
    }


def _flush_dns() -> str:
    if platform.system() == "Windows":
        rc, out, err = _safe_run(["ipconfig", "/flushdns"])
        return out or err or f"exit={rc}"
    if platform.system() == "Darwin":
        rc, out, err = _safe_run(["dscacheutil", "-flushcache"])
        return out or err or f"exit={rc}"
    return "DNS flush depends on your Linux resolver (e.g., resolvectl flush-caches)."


def system_diagnostics(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "full_report")).strip().lower()

    if action == "full_report":
        return json.dumps(full_report(), ensure_ascii=False, indent=2)
    if action == "network":
        host = str(params.get("host", "google.com")).strip() or "google.com"
        return json.dumps(diagnose_network(host), ensure_ascii=False, indent=2)
    if action == "env":
        return json.dumps(diagnose_env(), ensure_ascii=False, indent=2)
    if action == "audio":
        return json.dumps(diagnose_audio(), ensure_ascii=False, indent=2)
    if action == "permissions":
        return json.dumps(diagnose_permissions(), ensure_ascii=False, indent=2)
    if action == "flush_dns":
        return confirm_gate.request(
            key="diag-flush-dns",
            title="Flush OS DNS cache",
            detail="Clears cached DNS lookups via `ipconfig /flushdns`. Low risk, reversible.",
            run=_flush_dns,
        )
    return "Use action: full_report | network | env | audio | permissions | flush_dns."


TOOL = {
    "name": "system_diagnostics",
    "description": (
        "Analyze OS configuration, network/DNS connectivity, environment variables (secrets redacted), "
        "audio devices (warns about Bluetooth HFP vs stereo music conflicts), and permissions. "
        "Sensitive actions like flush_dns always ask on-screen confirmation."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "full_report | network | env | audio | permissions | flush_dns"},
            "host": {"type": "STRING", "description": "Optional hostname for network/DNS test (default google.com)"},
        },
        "required": ["action"],
    },
    "handler": system_diagnostics,
}
