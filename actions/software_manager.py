"""Secure software inspection, search, install, and update manager via trusted winget.

Security guarantees:
  • Uses ONLY trusted package managers (winget / msstore) — NEVER downloads or
    silently runs arbitrary installers or unverified scripts.
  • Install and upgrade operations ALWAYS display package ID, source, and plan
    behind the human-only on-screen confirmation gate (core.confirm.request).
  • Logs every install/upgrade attempt to runtime/logs/software_audit.log.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core import confirm as confirm_gate
from core.runtime_paths import LOG_DIR, ensure_runtime_dirs

_AUDIT_LOG = LOG_DIR / "software_audit.log"
_SAFE_PKG_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-+]{1,120}$")
_ALLOWED_SOURCES = ("winget", "msstore")


def _audit(entry: dict[str, Any]) -> None:
    ensure_runtime_dirs()
    line = json.dumps({"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), **entry}, ensure_ascii=False)
    try:
        with open(_AUDIT_LOG, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def _winget_path() -> str | None:
    return shutil.which("winget")


def _run_winget(args: list[str], timeout: float = 30.0) -> tuple[int, str, str]:
    exe = _winget_path()
    if not exe:
        return 127, "", "winget (Windows Package Manager) is not available on PATH."
    try:
        r = subprocess.run(
            [exe, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return 124, "", f"winget timed out after {timeout}s"
    except Exception as exc:
        return 1, "", str(exc)


def list_installed(query: str = "", limit: int = 40) -> dict[str, Any]:
    args = ["list", "--accept-source-agreements", "--disable-interactivity"]
    if query.strip():
        args.extend(["--query", query.strip()])
    rc, out, err = _run_winget(args, timeout=25.0)
    lines = [ln for ln in out.splitlines() if ln.strip()]
    return {
        "ok": rc == 0,
        "query": query,
        "count_lines": len(lines),
        "preview": lines[:max(5, min(100, limit))],
        "error": err if rc != 0 else "",
    }


def check_updates(limit: int = 30) -> dict[str, Any]:
    rc, out, err = _run_winget(["upgrade", "--accept-source-agreements", "--disable-interactivity"], timeout=30.0)
    lines = [ln for ln in out.splitlines() if ln.strip()]
    return {
        "ok": rc == 0,
        "preview": lines[:max(5, min(80, limit))],
        "error": err if rc != 0 else "",
    }


def search_packages(query: str, source: str = "winget", limit: int = 20) -> dict[str, Any]:
    q = str(query or "").strip()
    if not q:
        return {"ok": False, "error": "Provide a package name or query."}
    src = source.strip().lower()
    if src not in _ALLOWED_SOURCES:
        return {"ok": False, "error": f"Unsupported source '{src}'. Allowed: {_ALLOWED_SOURCES}"}
    rc, out, err = _run_winget(
        ["search", "--query", q, "--source", src, "--accept-source-agreements", "--disable-interactivity"],
        timeout=25.0,
    )
    lines = [ln for ln in out.splitlines() if ln.strip()]
    return {
        "ok": rc == 0,
        "source": src,
        "query": q,
        "preview": lines[:max(5, min(60, limit))],
        "error": err if rc != 0 else "",
    }


def _execute_install(package_id: str, source: str) -> str:
    rc, out, err = _run_winget(
        [
            "install", "--id", package_id, "--exact",
            "--source", source,
            "--accept-package-agreements", "--accept-source-agreements",
            "--disable-interactivity",
        ],
        timeout=300.0,
    )
    _audit({"action": "install", "package_id": package_id, "source": source, "exit_code": rc})
    return (out or err or f"exit={rc}")[-1200:]


def _execute_upgrade(package_id: str, source: str) -> str:
    rc, out, err = _run_winget(
        [
            "upgrade", "--id", package_id, "--exact",
            "--source", source,
            "--accept-package-agreements", "--accept-source-agreements",
            "--disable-interactivity",
        ],
        timeout=300.0,
    )
    _audit({"action": "upgrade", "package_id": package_id, "source": source, "exit_code": rc})
    return (out or err or f"exit={rc}")[-1200:]


def software_manager(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "")).strip().lower()

    if action == "status":
        return json.dumps({
            "winget_available": bool(_winget_path()),
            "allowed_sources": list(_ALLOWED_SOURCES),
            "audit_log": str(_AUDIT_LOG),
        }, indent=2)

    if action == "list_installed":
        return json.dumps(list_installed(str(params.get("query", "")), int(params.get("limit", 40))), ensure_ascii=False, indent=2)

    if action == "check_updates":
        return json.dumps(check_updates(int(params.get("limit", 30))), ensure_ascii=False, indent=2)

    if action == "search":
        src = str(params.get("source", "winget")).strip().lower() or "winget"
        return json.dumps(search_packages(str(params.get("query", "")), source=src, limit=int(params.get("limit", 20))), ensure_ascii=False, indent=2)

    if action in ("install", "upgrade"):
        pkg_id = str(params.get("package_id", "")).strip()
        src = str(params.get("source", "winget")).strip().lower() or "winget"
        if not _SAFE_PKG_ID_RE.match(pkg_id):
            return "Invalid package_id. Provide an exact trusted winget/msstore package ID (e.g., OpenJS.NodeJS.LTS)."
        if src not in _ALLOWED_SOURCES:
            return f"Refused: untrusted source '{src}'. Only {_ALLOWED_SOURCES} are allowed."
        detail = (
            f"Action: {action.upper()}\n"
            f"Package ID: {pkg_id}\n"
            f"Source: {src} (verified repository)\n"
            "May modify installed software or require Windows UAC prompt."
        )
        _audit({"action": f"requested_{action}", "package_id": pkg_id, "source": src})
        runner = (lambda: _execute_install(pkg_id, src)) if action == "install" else (lambda: _execute_upgrade(pkg_id, src))
        return confirm_gate.request(
            key=f"winget-{action}-{pkg_id}",
            title=f"{action.title()} {pkg_id} ({src})",
            detail=detail,
            run=runner,
        )

    return "Use action: status | list_installed | check_updates | search | install | upgrade."


TOOL = {
    "name": "software_manager",
    "description": (
        "Inspect installed apps, check updates, search, install, or upgrade software using trusted "
        "Windows Package Manager sources (winget / msstore). All installs and upgrades require "
        "explicit on-screen user approval and write an audit log."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "status | list_installed | check_updates | search | install | upgrade"},
            "query": {"type": "STRING", "description": "App name or search query"},
            "package_id": {"type": "STRING", "description": "Exact trusted package ID (e.g., OpenJS.NodeJS.LTS)"},
            "source": {"type": "STRING", "description": "winget | msstore (default winget)"},
            "limit": {"type": "INTEGER", "description": "Max output lines"},
        },
        "required": ["action"],
    },
    "handler": software_manager,
}
