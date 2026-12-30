"""Multi-shell terminal & background dev-server manager with real event telemetry."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Any

from core.dev_event_bus import EVENT_BUS, DevEventBus
from core.error_recovery import categorize_error

_DANGEROUS_PATTERNS = (
    re.compile(r"\bformat\s+[a-z]:", re.IGNORECASE),
    re.compile(r"\brm\s+-rf\s+/\s*$", re.IGNORECASE),
    re.compile(r"\bdel\s+/[sqf]+\s+[a-z]:\\windows", re.IGNORECASE),
    re.compile(r"\breg\s+delete\s+hklm\\", re.IGNORECASE),
)


def detect_shells() -> dict[str, str]:
    out: dict[str, str] = {}
    for label, names in (
        ("powershell", ("pwsh", "powershell")),
        ("cmd", ("cmd.exe", "cmd")),
        ("bash", ("bash.exe", "bash")),
        ("python", ("python", "python3")),
        ("node", ("node",)),
        ("flutter", ("flutter",)),
        ("dart", ("dart",)),
        ("java", ("java",)),
    ):
        for n in names:
            p = shutil.which(n)
            if p:
                out[label] = p
                break
    return out


class ManagedServer:
    def __init__(self, server_id: str, label: str, command: str, cwd: str, proc: subprocess.Popen):
        self.server_id = server_id
        self.label = label
        self.command = command
        self.cwd = cwd
        self.proc = proc
        self.started_at = time.time()
        self.output: deque[str] = deque(maxlen=120)
        self._reader = threading.Thread(target=self._pump, daemon=True)
        self._reader.start()

    def _pump(self) -> None:
        if self.proc.stdout is None:
            return
        try:
            for line in self.proc.stdout:
                txt = line.rstrip("\r\n")
                if txt:
                    self.output.append(txt[:400])
        except Exception:
            pass

    def info(self) -> dict[str, Any]:
        rc = self.proc.poll()
        return {
            "server_id": self.server_id,
            "label": self.label,
            "pid": self.proc.pid,
            "running": rc is None,
            "exit_code": rc,
            "command": self.command,
            "cwd": self.cwd,
            "uptime_s": round(time.time() - self.started_at, 1),
            "tail": list(self.output)[-15:],
        }


class TerminalManager:
    """Executes real commands across shells and supervises independent background servers."""

    def __init__(self, bus: DevEventBus | None = None):
        self.bus = bus or EVENT_BUS
        self._lock = threading.RLock()
        self._history: deque[dict[str, Any]] = deque(maxlen=150)
        self._servers: dict[str, ManagedServer] = {}

    @staticmethod
    def is_dangerous(command: str) -> bool:
        return any(p.search(command) for p in _DANGEROUS_PATTERNS)

    def _wrap_shell(self, command: str, shell: str) -> list[str]:
        sh = shell.strip().lower()
        if sh == "cmd":
            return ["cmd.exe", "/c", command]
        if sh == "bash":
            bash = shutil.which("bash") or "bash"
            return [bash, "-lc", command]
        # Default: PowerShell
        pw = shutil.which("pwsh") or "powershell"
        return [pw, "-NoProfile", "-NonInteractive", "-Command", command]

    def run_command(
        self,
        command: str,
        *,
        cwd: str | Path | None = None,
        shell: str = "powershell",
        timeout: float = 45.0,
        actor: str = "terminal",
    ) -> dict[str, Any]:
        cmd_str = str(command or "").strip()
        if not cmd_str:
            return {"ok": False, "error": "Empty command."}
        if self.is_dangerous(cmd_str):
            return {"ok": False, "error": "Blocked destructive system command."}

        work_dir = Path(cwd or Path.cwd()).resolve()
        if not work_dir.is_dir():
            return {"ok": False, "error": f"Working directory does not exist: {work_dir}"}

        evt_id = uuid.uuid4().hex[:10]
        self.bus.emit(
            "terminal", "command_start",
            status="running", actor=actor, project=str(work_dir), target=cmd_str[:160],
            detail={"shell": shell, "run_id": evt_id},
        )
        t0 = time.monotonic()
        try:
            r = subprocess.run(
                self._wrap_shell(cmd_str, shell),
                cwd=str(work_dir),
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=timeout,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
            dur = round(time.monotonic() - t0, 3)
            out = (r.stdout or "").strip()
            err = (r.stderr or "").strip()
            ok = r.returncode == 0
            rec = {
                "run_id": evt_id,
                "ok": ok,
                "exit_code": r.returncode,
                "shell": shell,
                "cwd": str(work_dir),
                "command": cmd_str[:240],
                "duration_s": dur,
                "stdout": out[-4000:],
                "stderr": err[-2000:],
                "error_category": "" if ok else categorize_error(err or out),
            }
        except subprocess.TimeoutExpired:
            rec = {
                "run_id": evt_id,
                "ok": False,
                "exit_code": 124,
                "shell": shell,
                "cwd": str(work_dir),
                "command": cmd_str[:240],
                "duration_s": round(time.monotonic() - t0, 3),
                "stdout": "",
                "stderr": f"Command timed out after {timeout}s",
                "error_category": "network",
            }
        except Exception as exc:
            rec = {
                "run_id": evt_id,
                "ok": False,
                "exit_code": 1,
                "shell": shell,
                "cwd": str(work_dir),
                "command": cmd_str[:240],
                "duration_s": round(time.monotonic() - t0, 3),
                "stdout": "",
                "stderr": str(exc),
                "error_category": categorize_error(str(exc)),
            }

        with self._lock:
            self._history.append(rec)
        self.bus.emit(
            "terminal", "command_end",
            status="completed" if rec["ok"] else "failed",
            actor=actor, project=str(work_dir), target=cmd_str[:160],
            detail={"exit_code": rec["exit_code"], "duration_s": rec["duration_s"], "error_category": rec["error_category"]},
        )
        return rec

    def start_server(self, label: str, command: str, *, cwd: str | Path, shell: str = "powershell") -> dict[str, Any]:
        """Start an independent managed background dev server (prevents duplicate labels)."""
        lbl = str(label or "").strip()
        if not lbl:
            return {"ok": False, "error": "Provide a server label."}
        if self.is_dangerous(command):
            return {"ok": False, "error": "Blocked destructive command."}
        with self._lock:
            existing = self._servers.get(lbl)
            if existing and existing.proc.poll() is None:
                return {"ok": True, "already_running": True, "server": existing.info()}

        work_dir = Path(cwd).resolve()
        if not work_dir.is_dir():
            return {"ok": False, "error": f"Folder not found: {work_dir}"}
        proc = subprocess.Popen(
            self._wrap_shell(command, shell),
            cwd=str(work_dir),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        srv = ManagedServer(uuid.uuid4().hex[:8], lbl, command, str(work_dir), proc)
        with self._lock:
            self._servers[lbl] = srv
        self.bus.emit("terminal", "server_started", status="running", actor="devops", project=str(work_dir), target=lbl, detail=srv.info())
        return {"ok": True, "already_running": False, "server": srv.info()}

    def stop_server(self, label: str) -> dict[str, Any]:
        with self._lock:
            srv = self._servers.get(label)
        if not srv:
            return {"ok": False, "error": f"No managed server named '{label}'."}
        if srv.proc.poll() is None:
            # Kill full process tree so child servers (python/node/vite) never orphan
            try:
                import psutil
                parent = psutil.Process(srv.proc.pid)
                procs = parent.children(recursive=True) + [parent]
                for p in procs:
                    try:
                        p.terminate()
                    except Exception:
                        pass
                _gone, alive = psutil.wait_procs(procs, timeout=3.0)
                for p in alive:
                    try:
                        p.kill()
                    except Exception:
                        pass
            except Exception:
                srv.proc.terminate()
                try:
                    srv.proc.wait(timeout=3.0)
                except Exception:
                    srv.proc.kill()
        if srv.proc.stdout is not None:
            try:
                srv.proc.stdout.close()
            except Exception:
                pass
        info = srv.info()
        self.bus.emit("terminal", "server_stopped", status="stopped", actor="devops", project=srv.cwd, target=label, detail=info)
        return {"ok": True, "server": info}

    def list_servers(self) -> list[dict[str, Any]]:
        with self._lock:
            return [s.info() for s in self._servers.values()]

    def history(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._history)[-max(1, min(150, limit)):]


TERMINAL_MANAGER = TerminalManager()
