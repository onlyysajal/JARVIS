"""Smart installed-app index + recent-window/open-tab foreground switcher.

When asked to open Chrome, VS Code, Antigravity, Spotify, YouTube, etc.:
  1. Checks ALREADY-OPEN visible or minimized windows/tabs FIRST and brings the
     exact matching window to the foreground (SW_RESTORE + SetForegroundWindow).
  2. Only if NOT already open, resolves the app from a cached real index of
     installed software (Start Menu .lnk shortcuts, Windows Registry App Paths,
     and PATH) and launches it cleanly with zero duplicate windows!
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any

from core.runtime_paths import RUNTIME_DIR, ensure_runtime_dirs

APP_INDEX_FILE = RUNTIME_DIR / "installed_apps.json"

# Maps friendly voice names -> tokens to match against window titles & process names
_TITLE_HINTS: dict[str, tuple[str, ...]] = {
    "chrome": ("google chrome", "chrome"),
    "google chrome": ("google chrome", "chrome"),
    "edge": ("microsoft edge", "edge"),
    "firefox": ("mozilla firefox", "firefox"),
    "brave": ("brave",),
    "vscode": ("visual studio code", "code.exe"),
    "visual studio code": ("visual studio code", "code.exe"),
    "code": ("visual studio code", "code.exe"),
    "antigravity": ("antigravity",),
    "spotify": ("spotify",),
    "youtube": ("youtube",),
    "whatsapp": ("whatsapp",),
    "telegram": ("telegram",),
    "discord": ("discord",),
    "vlc": ("vlc media player", "vlc"),
    "notepad": ("notepad",),
    "explorer": ("file explorer",),
    "file explorer": ("file explorer",),
    "task manager": ("task manager",),
    "settings": ("settings",),
    "calculator": ("calculator",),
    "terminal": ("windows powershell", "powershell", "command prompt", "windows terminal"),
    "powershell": ("powershell",),
    "cmd": ("command prompt",),
    "sukuna": ("sukuna",),
}


def _bring_hwnd_to_front(hwnd: int) -> bool:
    if platform.system() != "Windows":
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        SW_RESTORE = 9
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def find_open_window(app_query: str) -> dict[str, Any] | None:
    """Return metadata for an already-open window/tab matching *app_query*, or None."""
    q = str(app_query or "").strip().lower()
    if not q:
        return None
    hints = _TITLE_HINTS.get(q, (q,))
    try:
        import pygetwindow as gw
        windows = gw.getAllWindows()
    except Exception:
        return None

    best: tuple[int, dict[str, Any]] | None = None
    for w in windows:
        title = str(w.title or "").strip()
        if not title:
            continue
        low = title.lower()
        score = 0
        for h in hints:
            if low == h:
                score = max(score, 100)
            elif h in low:
                score = max(score, 80)
        if score == 0 and q in low:
            score = 60
        if score > 0:
            # Prefer non-minimized visible windows slightly
            if getattr(w, "isMinimized", False):
                score -= 5
            hwnd = int(getattr(w, "_hWnd", 0) or 0)
            cand = {"title": title[:160], "hwnd": hwnd, "minimized": bool(getattr(w, "isMinimized", False)), "window_obj": w}
            if best is None or score > best[0]:
                best = (score, cand)
    return best[1] if best else None


def focus_existing_window(app_query: str) -> dict[str, Any]:
    """Focus an already-open app window/tab immediately (no duplicate launch)."""
    hit = find_open_window(app_query)
    if not hit:
        return {"ok": False, "found": False}
    ok = False
    hwnd = hit.get("hwnd", 0)
    if hwnd and _bring_hwnd_to_front(hwnd):
        ok = True
    else:
        try:
            w = hit["window_obj"]
            if getattr(w, "isMinimized", False):
                w.restore()
            w.activate()
            ok = True
        except Exception:
            ok = False
    return {"ok": ok, "found": True, "title": hit["title"], "was_minimized": hit["minimized"]}


def scan_installed_apps(*, save: bool = True) -> list[dict[str, str]]:
    """Index real installed desktop apps (Start Menu .lnk + Windows App Paths registry)."""
    found: dict[str, dict[str, str]] = {}

    if platform.system() == "Windows":
        # 1. Start Menu shortcuts (.lnk)
        roots = [
            Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
            Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        ]
        for root in roots:
            if not root.is_dir():
                continue
            for lnk in root.rglob("*.lnk"):
                name = lnk.stem.strip()
                if not name or any(skip in name.lower() for skip in ("uninstall", "readme", "help", "license", "website")):
                    continue
                key = name.lower()
                found.setdefault(key, {"name": name, "path": str(lnk), "source": "start_menu"})

        # 2. Windows App Paths registry
        try:
            import winreg
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths") as base_k:
                        i = 0
                        while True:
                            try:
                                sub_name = winreg.EnumKey(base_k, i)
                                i += 1
                                with winreg.OpenKey(base_k, sub_name) as sk:
                                    exe_path, _ = winreg.QueryValueEx(sk, "")
                                    if exe_path and Path(str(exe_path).strip('"')).exists():
                                        label = Path(sub_name).stem
                                        found.setdefault(label.lower(), {
                                            "name": label,
                                            "path": str(exe_path).strip('"'),
                                            "source": "registry",
                                        })
                            except OSError:
                                break
                except OSError:
                    continue
        except ImportError:
            pass

    apps = sorted(found.values(), key=lambda x: x["name"].lower())
    if save:
        ensure_runtime_dirs()
        try:
            APP_INDEX_FILE.write_text(json.dumps(apps, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return apps


def load_installed_apps() -> list[dict[str, str]]:
    if APP_INDEX_FILE.is_file():
        try:
            data = json.loads(APP_INDEX_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list) and data:
                return data
        except Exception:
            pass
    return scan_installed_apps(save=True)


def launch_from_index(app_query: str) -> dict[str, Any]:
    """Find best matching installed app in the cached index and launch it directly."""
    q = str(app_query or "").strip().lower()
    if not q:
        return {"ok": False, "error": "Empty app name."}
    apps = load_installed_apps()
    exact = next((a for a in apps if a["name"].lower() == q), None)
    partial = exact or next((a for a in apps if q in a["name"].lower()), None)
    if not partial:
        return {"ok": False, "error": f"'{app_query}' not found in installed apps index."}
    target = partial["path"]
    try:
        if platform.system() == "Windows":
            os.startfile(target)  # launches .lnk or .exe natively with zero console
        else:
            subprocess.Popen([target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True, "name": partial["name"], "path": target, "source": partial["source"]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
