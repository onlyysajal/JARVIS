"""Robust SUKUNA process lifecycle, single-instance locks, logging, and health."""

from __future__ import annotations

import json
import logging
import os
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from core.runtime_paths import (
    BASE_DIR,
    HEALTH_FILE,
    PID_DIR,
    SERVICE_LOG,
    ensure_runtime_dirs,
    pythonw_exe,
)

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None


def get_logger(name: str = "sukuna.service") -> logging.Logger:
    """Return a rotating file logger under runtime/logs/sukuna_service.log."""
    ensure_runtime_dirs()
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    fh = RotatingFileHandler(
        str(SERVICE_LOG),
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    fh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.propagate = False
    return logger


def _creation_flags(detached: bool = True) -> int:
    if platform.system() != "Windows":
        return 0
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    if detached:
        flags |= getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
        flags |= getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
    return flags


def launch_script(
    script_path: Path,
    *,
    base_dir: Path | None = None,
    args: list[str] | None = None,
    detached: bool = True,
    windowless: bool = True,
) -> dict[str, Any]:
    """Launch a Python script independently with clean working directory & handles."""
    root = Path(base_dir or BASE_DIR).resolve()
    script = Path(script_path).resolve()
    if not script.exists():
        return {"ok": False, "error": f"Entry point not found: {script}"}

    exe = pythonw_exe() if (windowless and os.name == "nt") else sys.executable
    cmd = [exe, "-u", str(script), *(args or [])]
    env = os.environ.copy()
    env.setdefault("PYTHONUTF8", "1")
    env["SUKUNA_BASE_DIR"] = str(root)

    kwargs: dict[str, Any] = {
        "cwd": str(root),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "close_fds": True,
        "env": env,
    }
    if platform.system() == "Windows":
        kwargs["creationflags"] = _creation_flags(detached=detached)
    else:
        kwargs["start_new_session"] = detached

    try:
        proc = subprocess.Popen(cmd, **kwargs)
        return {"ok": True, "pid": proc.pid, "entry": str(script), "exe": exe}
    except OSError as exc:
        return {"ok": False, "error": str(exc)}


def launch_separate(base_dir: Path, detached: bool = True) -> dict[str, Any]:
    """Backward-compatible helper to launch SUKUNA UI independently."""
    root = Path(base_dir).resolve()
    return launch_script(root / "main.py", base_dir=root, detached=detached, windowless=True)


def launch_service(base_dir: Path | None = None, *, start_ui: bool = True) -> dict[str, Any]:
    """Start the detached SUKUNA background supervisor service."""
    root = Path(base_dir or BASE_DIR).resolve()
    extra = [] if start_ui else ["--headless"]
    return launch_script(root / "sukuna_service.py", base_dir=root, args=extra, detached=True, windowless=True)


def launch_ui(base_dir: Path | None = None, *, extra_args: list[str] | None = None) -> dict[str, Any]:
    """Start the SUKUNA main UI window (optionally managed by sukuna_service)."""
    root = Path(base_dir or BASE_DIR).resolve()
    return launch_script(root / "main.py", base_dir=root, args=extra_args or [], detached=True, windowless=True)


def is_pid_alive(pid: int, expected_token: str | None = None) -> bool:
    """Return True if *pid* is running (and optionally matches *expected_token* in cmdline)."""
    try:
        pid_i = int(pid)
    except (TypeError, ValueError):
        return False
    if pid_i <= 0:
        return False

    if psutil is not None:
        try:
            proc = psutil.Process(pid_i)
            if not proc.is_running() or proc.status() == psutil.STATUS_ZOMBIE:
                return False
            if expected_token:
                cmdline = " ".join(proc.cmdline()).lower()
                if expected_token.lower() not in cmdline:
                    return False
            return True
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            return False

    try:
        if os.name == "nt":
            result = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid_i}", "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            return str(pid_i) in result.stdout
        os.kill(pid_i, 0)
        return True
    except (ProcessLookupError, PermissionError, OSError, ValueError):
        return False


def process_status(pid: int) -> dict[str, Any]:
    """Return process liveness and lightweight CPU/memory metrics."""
    info: dict[str, Any] = {"pid": int(pid), "running": False}
    if pid <= 0:
        return info
    if psutil is not None:
        try:
            p = psutil.Process(int(pid))
            if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                mem = p.memory_info()
                info.update({
                    "running": True,
                    "name": p.name(),
                    "cpu_percent": round(p.cpu_percent(interval=None), 1),
                    "rss_mb": round(mem.rss / (1024 * 1024), 1),
                    "started_at": datetime.fromtimestamp(p.create_time(), tz=timezone.utc).isoformat(timespec="seconds"),
                })
                return info
        except Exception:
            return info
    info["running"] = is_pid_alive(pid)
    return info


class SingleInstanceLock:
    """OS-backed non-blocking single-instance lock file preventing duplicates."""

    def __init__(self, name: str, lock_dir: Path | None = None):
        ensure_runtime_dirs()
        self.name = name
        self.path = Path(lock_dir or PID_DIR) / f"{name}.lock"
        self._fh = None
        self.acquired = False

    def acquire(self) -> bool:
        if self.acquired:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.path, "a+", encoding="utf-8")
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False

        self._fh = fh
        self.acquired = True
        self._write_metadata()
        return True

    def _write_metadata(self) -> None:
        if not self._fh:
            return
        payload = {
            "name": self.name,
            "pid": os.getpid(),
            "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "argv": sys.argv,
        }
        try:
            self._fh.seek(0)
            self._fh.truncate()
            self._fh.write(json.dumps(payload))
            self._fh.flush()
        except OSError:
            pass

    def release(self) -> None:
        if not self._fh:
            return
        try:
            if os.name == "nt":
                import msvcrt
                self._fh.seek(0)
                msvcrt.locking(self._fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self._fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            self._fh.close()
        except OSError:
            pass
        self._fh = None
        self.acquired = False

    def __enter__(self) -> "SingleInstanceLock":
        if not self.acquire():
            raise RuntimeError(f"Another '{self.name}' instance is already running.")
        return self

    def __exit__(self, *_exc) -> None:
        self.release()


def read_lock_pid(name: str, lock_dir: Path | None = None) -> int | None:
    """Read the PID recorded in *name*.lock, or None if missing/invalid."""
    path = Path(lock_dir or PID_DIR) / f"{name}.lock"
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        pid = int(data.get("pid", 0))
        return pid if pid > 0 else None
    except Exception:
        return None


def write_health(payload: dict[str, Any], path: Path | None = None) -> None:
    """Atomically update runtime/health.json."""
    target = Path(path or HEALTH_FILE)
    target.parent.mkdir(parents=True, exist_ok=True)
    record = {
        **payload,
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "epoch": round(time.time(), 2),
    }
    tmp = target.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(record, indent=2), encoding="utf-8")
        tmp.replace(target)
    except OSError:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def read_health(path: Path | None = None) -> dict[str, Any]:
    target = Path(path or HEALTH_FILE)
    if not target.exists():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}
