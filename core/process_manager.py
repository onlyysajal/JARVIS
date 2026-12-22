"""Separate JARVIS service/process helpers for desktop independence."""

from __future__ import annotations

import os
import platform
import subprocess
import sys
from pathlib import Path


def launch_separate(base_dir: Path, detached: bool = True) -> dict:
    base_dir = Path(base_dir).resolve()
    script = base_dir / "main.py"
    if not script.exists():
        return {"ok": False, "error": f"Entry point not found: {script}"}

    if platform.system() == "Windows":
        args = [sys.executable, "-u", str(script)]
        kwargs = {
            "cwd": str(base_dir),
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "close_fds": True,
        }
        if detached:
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200) | getattr(subprocess, "DETACHED_PROCESS", 0x8)
        process = subprocess.Popen(args, **kwargs)
    else:
        kwargs = {
            "cwd": str(base_dir),
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
            "start_new_session": detached,
        }
        process = subprocess.Popen([sys.executable, "-u", str(script)], **kwargs)
    return {"ok": True, "pid": process.pid, "entry": str(script)}


def process_status(pid: int) -> dict:
    try:
        if os.name == "nt":
            result = subprocess.run(
                ["tasklist", "/FI", f"PID eq {int(pid)}", "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=5,
            )
            running = str(pid) in result.stdout
        else:
            os.kill(int(pid), 0)
            running = True
    except (ProcessLookupError, PermissionError, OSError, ValueError):
        running = False
    return {"pid": int(pid), "running": running}
