"""SUKUNA Background Service & Process Supervisor.

Runs independently of the main UI window:
  • Holds a single-instance lock so duplicate background services never spawn.
  • Hosts the authenticated localhost IPC server (allowlisted lifecycle commands).
  • Hosts the offline local wake-word listener ("SUKUNA WAKE UP").
  • Supervises main.py --managed: restarts automatically on unexpected crashes
    with capped exponential backoff (max 5 restarts per 10 min).
  • Keeps running if the UI window closes to tray; exits cleanly only when
    explicitly asked (`shutdown_all` via IPC, tray Exit, or voice shutdown).
  • Writes runtime/health.json every 5 seconds for diagnostics & monitoring.
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

# Ensure BASE_DIR is anchored before importing core modules
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from core.runtime_paths import (  # noqa: E402
    ensure_cwd,
    ensure_wake_sound,
    load_dotenv_if_present,
    pythonw_exe,
)

ensure_cwd()
load_dotenv_if_present()

from core.ipc_bus import IPCServer, send_ipc  # noqa: E402
from core.process_manager import (  # noqa: E402
    SingleInstanceLock,
    get_logger,
    process_status,
    write_health,
)
from core.wake_service import WakeWordService, expand_wake_phrases  # noqa: E402

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None

_LOG = get_logger("sukuna.service")

_MAX_RESTARTS_WINDOW = 5
_RESTART_WINDOW_S = 600.0
_BACKOFF_STEPS = (2.0, 5.0, 12.0, 25.0, 45.0)


def _read_config() -> dict[str, Any]:
    import json
    cfg_path = _HERE / "config" / "api_keys.json"
    if not cfg_path.exists():
        return {}
    try:
        return json.loads(cfg_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


class SukunaSupervisor:
    """Supervises the SUKUNA UI process, IPC server, and wake-word service."""

    def __init__(self, *, start_ui: bool = True, start_hidden: bool = False):
        self._start_ui = start_ui
        self._start_hidden = start_hidden
        self._stop_event = threading.Event()
        self._lock = threading.RLock()
        self._ui_proc: subprocess.Popen | None = None
        self._ui_intentional_stop = False
        self._restart_times: deque[float] = deque(maxlen=20)
        self._total_restarts = 0
        self._last_error = ""
        self._started_at = time.time()

        cfg = _read_config()
        wake_on = bool(cfg.get("wake_word_enabled", True))
        threshold = float(cfg.get("wake_threshold", 0.42))
        phrase = str(cfg.get("wake_phrase", "sukuna wake up") or "sukuna wake up").strip()
        variants = expand_wake_phrases(phrase)

        self._wake = WakeWordService(
            on_wake=self._on_wake_detected,
            phrases=variants,
            threshold=threshold,
            enabled=wake_on,
            play_chime=True,
            input_device=str(cfg.get("input_device") or "").strip() or None,
        )
        self._ipc = IPCServer(self._handle_ipc)
        self._ui_ipc_file = _HERE / "runtime" / "ui_ipc.json"

    def _handle_ipc(self, command: str, payload: dict[str, Any]) -> dict[str, Any]:
        if command == "ping":
            return {"ok": True, "service_pid": os.getpid(), "uptime_s": round(time.time() - self._started_at, 1)}

        if command == "status":
            return {"ok": True, "health": self._snapshot()}

        if command == "show_ui":
            self._ensure_ui_running(start_hidden=False)
            self._forward_to_ui("show_ui", payload)
            return {"ok": True, "ui_pid": self._ui_pid()}

        if command == "hide_ui":
            self._forward_to_ui("hide_ui", payload)
            self._wake.resume()
            return {"ok": True}

        if command == "wake":
            self._ensure_ui_running(start_hidden=False)
            res = self._forward_to_ui("wake", payload)
            self._wake.pause()
            return {"ok": True, "forwarded": res.get("ok", False)}

        if command == "sleep":
            res = self._forward_to_ui("sleep", payload)
            self._wake.resume()
            return {"ok": True, "forwarded": res.get("ok", False)}

        if command == "mute_toggle":
            res = self._forward_to_ui("mute_toggle", payload)
            return {"ok": True, "forwarded": res.get("ok", False)}

        if command == "restart_ui":
            self._restart_ui()
            return {"ok": True, "ui_pid": self._ui_pid()}

        if command == "shutdown_all":
            _LOG.info("Shutdown requested via IPC.")
            self._stop_event.set()
            return {"ok": True, "message": "Shutting down SUKUNA completely."}

        return {"ok": False, "error": f"unhandled_command:{command}"}

    def _forward_to_ui(self, command: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return send_ipc(command, payload or {}, timeout=1.5, ipc_file=self._ui_ipc_file)

    def _on_wake_detected(self, text: str, confidence: float) -> None:
        _LOG.info("Activating UI from wake phrase %r (%.3f)", text, confidence)
        self._wake.pause()
        was_running = self._ui_pid() is not None
        self._ensure_ui_running(start_hidden=False)
        if was_running:
            self._forward_to_ui("show_ui", {"reason": "wake_word", "text": text, "confidence": confidence})
            self._forward_to_ui("wake", {"reason": "wake_word", "text": text, "confidence": confidence})

    def _ui_pid(self) -> int | None:
        with self._lock:
            if self._ui_proc is not None and self._ui_proc.poll() is None:
                return self._ui_proc.pid
        return None

    def _ensure_ui_running(self, *, start_hidden: bool = False) -> None:
        with self._lock:
            if self._ui_proc is not None and self._ui_proc.poll() is None:
                return
            exe = pythonw_exe() if os.name == "nt" else sys.executable
            script = _HERE / "main.py"
            cmd = [exe, "-u", str(script), "--managed"]
            if start_hidden:
                cmd.append("--start-hidden")
            env = os.environ.copy()
            env.setdefault("PYTHONUTF8", "1")
            env["SUKUNA_BASE_DIR"] = str(_HERE)
            env["SUKUNA_SERVICE_PID"] = str(os.getpid())
            kwargs: dict[str, Any] = {
                "cwd": str(_HERE),
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
                "close_fds": True,
                "env": env,
            }
            if os.name == "nt":
                kwargs["creationflags"] = (
                    getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                )
            self._ui_intentional_stop = False
            try:
                self._ui_proc = subprocess.Popen(cmd, **kwargs)
                _LOG.info("Started SUKUNA UI (PID %s, hidden=%s)", self._ui_proc.pid, start_hidden)
                # Pause wake worker while active UI owns microphone (unless hidden/sleeping)
                if not start_hidden:
                    self._wake.pause()
            except OSError as exc:
                self._last_error = f"UI launch failed: {exc}"
                _LOG.error(self._last_error)

    def _restart_ui(self) -> None:
        with self._lock:
            self._ui_intentional_stop = True
            proc = self._ui_proc
        if proc and proc.poll() is None:
            self._forward_to_ui("shutdown_all")
            try:
                proc.wait(timeout=3.0)
            except Exception:
                try:
                    proc.terminate()
                    proc.wait(timeout=2.0)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        self._total_restarts += 1
        self._ensure_ui_running(start_hidden=False)

    def _snapshot(self) -> dict[str, Any]:
        svc_info = process_status(os.getpid())
        ui_pid = self._ui_pid()
        ui_info = process_status(ui_pid) if ui_pid else {"running": False, "pid": None}
        return {
            "service_pid": os.getpid(),
            "service_running": True,
            "service_rss_mb": svc_info.get("rss_mb"),
            "service_cpu_percent": svc_info.get("cpu_percent"),
            "uptime_s": round(time.time() - self._started_at, 1),
            "ipc_port": self._ipc.port,
            "ui": ui_info,
            "wake": self._wake.status(),
            "total_restarts": self._total_restarts,
            "last_error": self._last_error,
        }

    def run(self) -> None:
        ensure_wake_sound()
        port = self._ipc.start()
        _LOG.info("SUKUNA supervisor online (PID %s, IPC port %s)", os.getpid(), port)

        if self._start_ui:
            self._ensure_ui_running(start_hidden=self._start_hidden)
        if self._start_hidden or not self._start_ui:
            self._wake.start()
        else:
            # Start paused; resumes automatically when UI sleeps/closes
            self._wake.start()
            self._wake.pause()

        write_health(self._snapshot())
        last_health = time.monotonic()

        while not self._stop_event.wait(1.0):
            # Supervise UI process
            with self._lock:
                proc = self._ui_proc
                intentional = self._ui_intentional_stop

            if proc is not None and proc.poll() is not None:
                rc = proc.returncode
                with self._lock:
                    self._ui_proc = None
                _LOG.warning("SUKUNA UI exited (code=%s, intentional=%s)", rc, intentional)
                # Always keep wake listener alive while UI is closed
                self._wake.resume()

                if intentional:
                    continue
                if rc == 0:
                    # Clean user exit from UI (Exit SUKUNA Completely) stops service too
                    _LOG.info("UI exited cleanly (code 0); keeping service idle for wake word or relaunch.")
                    continue

                now = time.monotonic()
                while self._restart_times and (now - self._restart_times[0]) > _RESTART_WINDOW_S:
                    self._restart_times.popleft()
                if len(self._restart_times) >= _MAX_RESTARTS_WINDOW:
                    self._last_error = "UI crash loop detected — auto-restart paused."
                    _LOG.error(self._last_error)
                    continue
                idx = min(len(self._restart_times), len(_BACKOFF_STEPS) - 1)
                delay = _BACKOFF_STEPS[idx]
                self._restart_times.append(now)
                self._total_restarts += 1
                self._last_error = f"UI crashed (code {rc}); restarting in {delay:.0f}s."
                _LOG.warning(self._last_error)
                if self._stop_event.wait(delay):
                    break
                self._ensure_ui_running(start_hidden=False)

            if (time.monotonic() - last_health) >= 5.0:
                write_health(self._snapshot())
                last_health = time.monotonic()

    def shutdown(self) -> None:
        with self._lock:
            if getattr(self, "_shutdown_done", False):
                return
            self._shutdown_done = True
            self._ui_intentional_stop = True
            proc = self._ui_proc
        _LOG.info("Graceful shutdown initiated.")
        self._stop_event.set()
        self._wake.stop()
        if proc and proc.poll() is None:
            self._forward_to_ui("shutdown_all")
            try:
                proc.wait(timeout=3.0)
            except Exception:
                try:
                    proc.terminate()
                    proc.wait(timeout=2.0)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        self._ipc.stop()
        write_health({**self._snapshot(), "service_running": False})
        _LOG.info("SUKUNA supervisor stopped cleanly.")


def main() -> int:
    parser = argparse.ArgumentParser(description="SUKUNA background supervisor service")
    parser.add_argument("--headless", action="store_true", help="Run service + wake listener without opening UI")
    parser.add_argument("--start-hidden", action="store_true", help="Start UI hidden to tray")
    args = parser.parse_args()

    lock = SingleInstanceLock("service")
    if not lock.acquire():
        # Already running — bring existing UI up if not headless
        if not args.headless:
            send_ipc("show_ui", timeout=2.0)
        return 0

    sup = SukunaSupervisor(start_ui=not args.headless, start_hidden=args.start_hidden)

    def _sig_handler(_signum, _frame):
        sup.shutdown()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _sig_handler)
        except Exception:
            pass

    try:
        sup.run()
    finally:
        sup.shutdown()
        lock.release()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
