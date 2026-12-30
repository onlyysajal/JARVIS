"""Cross-platform standalone shortcut & Windows Startup registration helpers."""

from __future__ import annotations

import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from core.runtime_paths import BASE_DIR, ICON_PATH, pythonw_exe


def _desktop_dir() -> Path:
    home = Path.home()
    if platform.system() == "Windows":
        try:
            res = subprocess.run(
                [
                    "powershell", "-NoProfile", "-Command",
                    "[Environment]::GetFolderPath('Desktop')",
                ],
                capture_output=True, text=True, timeout=6,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            p = Path(res.stdout.strip())
            if p.is_dir():
                return p
        except Exception:
            pass
    return home / "Desktop"


def _startup_dir() -> Path:
    if platform.system() == "Windows":
        appdata = os.environ.get("APPDATA")
        if appdata:
            return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    return Path.home() / ".config" / "autostart"


def _create_lnk_windows(
    lnk: Path,
    target: str,
    arguments: str,
    work_dir: str,
    icon_loc: str,
    description: str = "SUKUNA AI Assistant",
) -> None:
    """Create a Windows .lnk shortcut silently (pywin32 or wscript VBScript)."""
    lnk.parent.mkdir(parents=True, exist_ok=True)
    try:
        from win32com.client import Dispatch  # type: ignore
        sh = Dispatch("WScript.Shell")
        sc = sh.CreateShortCut(str(lnk))
        sc.TargetPath = target
        sc.Arguments = arguments
        sc.WorkingDirectory = work_dir
        sc.Description = description
        sc.IconLocation = icon_loc
        sc.save()
        return
    except ImportError:
        pass

    def _vbs_esc(s: str) -> str:
        return s.replace('"', '""')

    vbs = "\n".join([
        'Set ws = CreateObject("WScript.Shell")',
        f'Set sc = ws.CreateShortcut("{_vbs_esc(str(lnk))}")',
        f'sc.TargetPath = "{_vbs_esc(target)}"',
        f'sc.Arguments = "{_vbs_esc(arguments)}"',
        f'sc.WorkingDirectory = "{_vbs_esc(work_dir)}"',
        f'sc.Description = "{_vbs_esc(description)}"',
        f'sc.IconLocation = "{_vbs_esc(icon_loc)}"',
        "sc.Save",
    ])
    fd, tmp_name = tempfile.mkstemp(suffix=".vbs")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(vbs)
        proc = subprocess.run(
            ["wscript.exe", "/nologo", tmp_name],
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode != 0 or not lnk.exists():
            raise RuntimeError(f"wscript exited with code {proc.returncode}")
    finally:
        try:
            Path(tmp_name).unlink(missing_ok=True)
        except OSError:
            pass


def create_desktop_shortcut(base_dir: Path | None = None, *, include_startup: bool = False) -> dict[str, Any]:
    """Create standalone SUKUNA desktop shortcut pointing to sukuna_launcher.pyw."""
    root = Path(base_dir or BASE_DIR).resolve()
    launcher = root / "sukuna_launcher.pyw"
    if not launcher.exists():
        launcher = root / "main.py"
    ico = ICON_PATH if ICON_PATH.exists() else (root / "config" / "jarvis.ico")
    desktop = _desktop_dir()
    created: list[str] = []

    if platform.system() == "Windows":
        target = pythonw_exe()
        icon_loc = str(ico) if ico.exists() else f"{target},0"
        lnk = desktop / "SUKUNA.lnk"
        _create_lnk_windows(
            lnk,
            target=target,
            arguments=f'"{launcher}"',
            work_dir=str(root),
            icon_loc=icon_loc,
            description="SUKUNA Autonomous Desktop AI Assistant",
        )
        created.append(str(lnk))

        if include_startup:
            st_lnk = _startup_dir() / "SUKUNA.lnk"
            _create_lnk_windows(
                st_lnk,
                target=target,
                arguments=f'"{launcher}" --wake-only',
                work_dir=str(root),
                icon_loc=icon_loc,
                description="SUKUNA Always-On Wake Word Service",
            )
            created.append(str(st_lnk))
    else:
        entry = desktop / "SUKUNA.desktop"
        entry.parent.mkdir(parents=True, exist_ok=True)
        entry.write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=SUKUNA\n"
            f'Exec="{sys.executable}" "{launcher}"\n'
            f"Path={root}\n"
            f"Icon={ico if ico.exists() else ''}\n"
            "Terminal=false\n"
            "Categories=Utility;ArtificialIntelligence;\n",
            encoding="utf-8",
        )
        entry.chmod(0o755)
        created.append(str(entry))

    return {"ok": True, "created": created, "launcher": str(launcher)}


def verify_links() -> dict[str, Any]:
    desktop = _desktop_dir()
    startup = _startup_dir()
    if platform.system() == "Windows":
        d_lnk = desktop / "SUKUNA.lnk"
        s_lnk = startup / "SUKUNA.lnk"
    else:
        d_lnk = desktop / "SUKUNA.desktop"
        s_lnk = startup / "SUKUNA.desktop"
    return {
        "desktop_shortcut": str(d_lnk),
        "desktop_exists": d_lnk.exists(),
        "startup_shortcut": str(s_lnk),
        "startup_exists": s_lnk.exists(),
    }


def remove_startup_link() -> bool:
    startup = _startup_dir()
    target = startup / ("SUKUNA.lnk" if platform.system() == "Windows" else "SUKUNA.desktop")
    if target.exists():
        target.unlink()
        return True
    return False
