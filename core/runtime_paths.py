"""Centralized runtime paths, CWD anchoring, env loading, and asset synthesis.

Guarantees SUKUNA resolves every file relative to its installation directory
regardless of whether it is started from VS Code, a terminal, a desktop
shortcut, Windows Startup, or a frozen bundle.
"""

from __future__ import annotations

import math
import os
import sys
import wave
from pathlib import Path

import numpy as np


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


BASE_DIR: Path = get_base_dir()
ASSETS_DIR: Path = BASE_DIR / "assets"
CONFIG_DIR: Path = BASE_DIR / "config"
RUNTIME_DIR: Path = BASE_DIR / "runtime"
LOG_DIR: Path = RUNTIME_DIR / "logs"
PID_DIR: Path = RUNTIME_DIR / "pids"

IPC_FILE: Path = RUNTIME_DIR / "ipc.json"
HEALTH_FILE: Path = RUNTIME_DIR / "health.json"
SERVICE_LOG: Path = LOG_DIR / "sukuna_service.log"
SERVICE_LOCK: Path = PID_DIR / "service.lock"
UI_LOCK: Path = PID_DIR / "ui.lock"
ICON_PATH: Path = ASSETS_DIR / "sukuna.ico"
WAKE_SOUND_PATH: Path = ASSETS_DIR / "sukuna_wake.wav"
CUSTOM_WAKE_MODEL_DIR: Path = ASSETS_DIR / "models"


def ensure_runtime_dirs() -> None:
    for d in (RUNTIME_DIR, LOG_DIR, PID_DIR, CONFIG_DIR, ASSETS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def ensure_cwd() -> Path:
    """Anchor process CWD and sys.path to BASE_DIR for standalone execution."""
    base_str = str(BASE_DIR)
    if base_str not in sys.path:
        sys.path.insert(0, base_str)
    try:
        if Path.cwd().resolve() != BASE_DIR:
            os.chdir(BASE_DIR)
    except OSError:
        pass
    ensure_runtime_dirs()
    return BASE_DIR


def load_dotenv_if_present() -> int:
    """Load KEY=VALUE entries from BASE_DIR/.env without overriding existing env."""
    env_file = BASE_DIR / ".env"
    if not env_file.is_file():
        return 0
    loaded = 0
    try:
        for raw_line in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
                loaded += 1
    except OSError:
        return loaded
    return loaded


def python_exe() -> str:
    """Return the console Python executable suitable for scripts."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        cand = exe.with_name("python.exe")
        if cand.exists():
            return str(cand)
    return str(exe)


def pythonw_exe() -> str:
    """Return pythonw.exe on Windows (no console window), else sys.executable."""
    exe = Path(sys.executable)
    if os.name == "nt":
        cand = exe.with_name("pythonw.exe")
        if cand.exists():
            return str(cand)
    return str(exe)


def ensure_wake_sound(path: Path | None = None) -> Path:
    """Synthesize a subtle crimson activation chime WAV locally if absent."""
    target = Path(path or WAKE_SOUND_PATH)
    if target.exists() and target.stat().st_size > 1024:
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    sr = 24000
    duration = 0.42
    n = int(sr * duration)
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float32)

    # Deep resonant bass swell + sharp dark harmonic chime
    env_low = np.maximum(0.0, np.sin(np.pi * np.clip(t / 0.36, 0.0, 1.0))) ** 1.4
    env_hi = np.exp(-t * 9.5) * np.clip(t / 0.015, 0.0, 1.0)
    env_hi2 = np.exp(-(np.maximum(t - 0.09, 0.0)) * 11.0) * (t >= 0.09)

    sig = (
        0.34 * env_low * np.sin(2.0 * math.pi * (110.0 + 35.0 * t) * t)
        + 0.24 * env_hi * np.sin(2.0 * math.pi * 440.0 * t)
        + 0.16 * env_hi * np.sin(2.0 * math.pi * 659.25 * t)
        + 0.26 * env_hi2 * np.sin(2.0 * math.pi * 880.0 * (t - 0.09))
    )
    peak = float(np.max(np.abs(sig))) or 1.0
    pcm = np.clip((sig / peak) * 0.72 * 32767.0, -32767, 32767).astype(np.int16)

    with wave.open(str(target), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return target
