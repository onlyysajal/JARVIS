"""Separate Google Antigravity and VS Code adapters behind a unified IDEIntegrationManager."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any

from core.dev_event_bus import EVENT_BUS, DevEventBus

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None


def _find_windows_exe(candidates: list[Path], path_names: tuple[str, ...]) -> str | None:
    for c in candidates:
        if c.is_file():
            return str(c)
    for name in path_names:
        found = shutil.which(name)
        if found:
            return found
    return None


def _running_ide_windows(process_tokens: tuple[str, ...]) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    if psutil is not None:
        for p in psutil.process_iter(["pid", "name", "cmdline"]):
            try:
                nm = (p.info.get("name") or "").lower()
                if any(tok in nm for tok in process_tokens):
                    hits.append({"pid": p.info["pid"], "name": p.info.get("name")})
            except Exception:
                continue
    titles: list[str] = []
    try:
        import pygetwindow as gw
        for w in gw.getAllWindows():
            t = str(w.title or "").strip()
            if t and any(tok in t.lower() for tok in process_tokens):
                titles.append(t[:160])
    except Exception:
        pass
    return [{"processes_count": len(hits), "pids": [h["pid"] for h in hits[:10]], "windows": titles[:10]}]


class BaseIDEAdapter:
    name = "ide"
    process_tokens: tuple[str, ...] = ()

    def detect_executable(self) -> str | None:
        raise NotImplementedError

    def status(self) -> dict[str, Any]:
        exe = self.detect_executable()
        proc_info = _running_ide_windows(self.process_tokens)[0]
        return {
            "ide": self.name,
            "installed": bool(exe),
            "executable": exe or "",
            "running": proc_info["processes_count"] > 0,
            "processes_count": proc_info["processes_count"],
            "windows": proc_info["windows"],
        }

    def open_path(self, target: Path, line: int = 1, column: int = 1) -> dict[str, Any]:
        exe = self.detect_executable()
        if not exe:
            return {"ok": False, "error": f"{self.name} executable not found on this system."}
        p = Path(target).expanduser().resolve()
        if not p.exists():
            return {"ok": False, "error": f"Path does not exist: {p}"}
        args = [exe]
        if p.is_file():
            args.extend(["--goto", f"{p}:{max(1, line)}:{max(1, column)}"])
        else:
            args.append(str(p))
        try:
            proc = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
            return {"ok": True, "ide": self.name, "pid": proc.pid, "path": str(p)}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}


class AntigravityAdapter(BaseIDEAdapter):
    name = "antigravity"
    process_tokens = ("antigravity",)

    def detect_executable(self) -> str | None:
        if platform.system() == "Windows":
            local = Path(os.environ.get("LOCALAPPDATA", ""))
            pf = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            return _find_windows_exe(
                [
                    local / "Programs" / "antigravity" / "Antigravity.exe",
                    local / "Programs" / "Antigravity" / "Antigravity.exe",
                    pf / "Antigravity" / "Antigravity.exe",
                ],
                ("antigravity.exe", "antigravity", "agy"),
            )
        return _find_windows_exe([], ("antigravity", "agy"))


class VSCodeAdapter(BaseIDEAdapter):
    name = "vscode"
    process_tokens = ("code.exe", "visual studio code")

    def detect_executable(self) -> str | None:
        if platform.system() == "Windows":
            local = Path(os.environ.get("LOCALAPPDATA", ""))
            pf = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
            return _find_windows_exe(
                [
                    local / "Programs" / "Microsoft VS Code" / "bin" / "code.cmd",
                    local / "Programs" / "Microsoft VS Code" / "Code.exe",
                    pf / "Microsoft VS Code" / "bin" / "code.cmd",
                    pf / "Microsoft VS Code" / "Code.exe",
                ],
                ("code.cmd", "code.exe", "code"),
            )
        return _find_windows_exe(
            [Path("/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code")],
            ("code",),
        )

    def open_path(self, target: Path, line: int = 1, column: int = 1) -> dict[str, Any]:
        exe = self.detect_executable()
        if not exe:
            return {"ok": False, "error": "VS Code executable not found on this system."}
        p = Path(target).expanduser().resolve()
        if not p.exists():
            return {"ok": False, "error": f"Path does not exist: {p}"}
        args = [exe, "--reuse-window"]
        if p.is_file():
            args.extend(["--goto", f"{p}:{max(1, line)}:{max(1, column)}"])
        else:
            args.append(str(p))
        try:
            proc = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
            return {"ok": True, "ide": self.name, "pid": proc.pid, "path": str(p)}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}

    def list_extensions(self) -> dict[str, Any]:
        exe = self.detect_executable()
        if not exe:
            return {"ok": False, "error": "VS Code not found."}
        try:
            r = subprocess.run(
                [exe, "--list-extensions"],
                capture_output=True, text=True, timeout=12,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
            exts = [ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()]
            return {"ok": r.returncode == 0, "count": len(exts), "extensions": exts[:100]}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}


class IDEIntegrationManager:
    """Coordinates both Antigravity and VS Code adapters with real event telemetry."""

    def __init__(self, bus: DevEventBus | None = None):
        self.bus = bus or EVENT_BUS
        self.antigravity = AntigravityAdapter()
        self.vscode = VSCodeAdapter()
        self._adapters: dict[str, BaseIDEAdapter] = {
            "antigravity": self.antigravity,
            "vscode": self.vscode,
            "code": self.vscode,
            "agy": self.antigravity,
        }

    def status_all(self) -> dict[str, Any]:
        return {
            "antigravity": self.antigravity.status(),
            "vscode": self.vscode.status(),
        }

    def open_in_ide(self, ide: str, path: str, *, line: int = 1, column: int = 1) -> dict[str, Any]:
        adapter = self._adapters.get(str(ide or "antigravity").strip().lower())
        if adapter is None:
            return {"ok": False, "error": f"Unknown IDE '{ide}'. Use 'antigravity' or 'vscode'."}
        p = Path(path).expanduser().resolve()
        res = adapter.open_path(p, line=line, column=column)
        proj = str(p if p.is_dir() else p.parent)
        self.bus.emit(
            "ide", "open_path",
            status="completed" if res.get("ok") else "failed",
            actor=adapter.name,
            project=proj,
            target=str(p),
            detail=res,
        )
        if res.get("ok"):
            self.bus.set_current(active_ide=adapter.name, active_project=proj, status="idle")
        return res

    def active_sessions(self) -> dict[str, Any]:
        statuses = self.status_all()
        active = [name for name, info in statuses.items() if info.get("running")]
        return {"active_ides": active, "details": statuses}
