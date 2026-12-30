"""Offline Windows 10 & Windows 11 Knowledge Library for accurate OS task execution.

Instant keyword search across settings URIs, shortcuts, commands, troubleshooting,
and key differences between Windows 10 and Windows 11.
"""

from __future__ import annotations

import platform
from typing import Any

from core.local_nlp import tokenize

WINDOWS_KB: tuple[dict[str, Any], ...] = (
    {
        "topic": "settings_display",
        "os": "win10+win11",
        "keywords": "display resolution scale brightness night light monitor",
        "uri": "ms-settings:display",
        "command": "start ms-settings:display",
        "win10_note": "System > Display controls resolution, scale (100%-175%), and Night Light.",
        "win11_note": "System > Display adds rounded HDR/Refresh Rate sub-pages and Snap layouts toggle.",
    },
    {
        "topic": "settings_sound_bluetooth",
        "os": "win10+win11",
        "keywords": "sound audio volume microphone speaker bluetooth headset rockerz stereo hands-free",
        "uri": "ms-settings:sound",
        "command": "start ms-settings:sound",
        "win10_note": "Sound Control Panel separates Stereo A2DP music output from Hands-Free AG mic; never open BT mic while playing stereo music.",
        "win11_note": "Quick Settings (Win+A) toggles audio output; System > Sound > More sound settings opens classic mmsys.cpl.",
    },
    {
        "topic": "settings_bluetooth_devices",
        "os": "win10+win11",
        "keywords": "bluetooth pair device headphones wireless disconnect",
        "uri": "ms-settings:bluetooth",
        "command": "start ms-settings:bluetooth",
        "win10_note": "Settings > Devices > Bluetooth & other devices.",
        "win11_note": "Settings > Bluetooth & devices; also accessible via Win+A Quick Settings.",
    },
    {
        "topic": "settings_network_wifi",
        "os": "win10+win11",
        "keywords": "wifi network internet dns ipconfig adapter ethernet",
        "uri": "ms-settings:network-wifi",
        "command": "start ms-settings:network-wifi",
        "win10_note": "Use `ipconfig /all` or `ipconfig /flushdns` (requires approval) for DNS diagnostics.",
        "win11_note": "Settings > Network & internet > Advanced network settings replaces old Network Connections shortcut.",
    },
    {
        "topic": "settings_privacy_mic",
        "os": "win10+win11",
        "keywords": "microphone permission privacy allow desktop apps",
        "uri": "ms-settings:privacy-microphone",
        "command": "start ms-settings:privacy-microphone",
        "win10_note": "Settings > Privacy > Microphone > Allow desktop apps to access your microphone.",
        "win11_note": "Settings > Privacy & security > Microphone > Let desktop apps access your microphone.",
    },
    {
        "topic": "settings_startup_apps",
        "os": "win10+win11",
        "keywords": "startup boot autostart launch login shortcut",
        "uri": "ms-settings:startupapps",
        "command": "start ms-settings:startupapps",
        "win10_note": "Startup folder: %APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\Startup (shell:startup).",
        "win11_note": "Same shell:startup folder; Settings > Apps > Startup manages toggles.",
    },
    {
        "topic": "settings_windows_update",
        "os": "win10+win11",
        "keywords": "update windows patch restart driver",
        "uri": "ms-settings:windowsupdate",
        "command": "start ms-settings:windowsupdate",
        "win10_note": "Settings > Update & Security > Windows Update.",
        "win11_note": "Windows Update is a top-level Settings tab.",
    },
    {
        "topic": "settings_apps_installed",
        "os": "win10+win11",
        "keywords": "apps installed uninstall software programs winget",
        "uri": "ms-settings:appsfeatures",
        "command": "start ms-settings:appsfeatures",
        "win10_note": "Settings > Apps > Apps & features; CLI: `winget list`.",
        "win11_note": "Settings > Apps > Installed apps; CLI: `winget list` / `winget upgrade`.",
    },
    {
        "topic": "task_switching_and_recent_windows",
        "os": "win10+win11",
        "keywords": "switch window recent apps tabs alt tab task view minimize restore foreground",
        "uri": "",
        "command": "Alt+Tab / Win+Tab",
        "win10_note": "Always check running windows/processes FIRST and restore minimized window (SW_RESTORE) before launching duplicates.",
        "win11_note": "Same SW_RESTORE + SetForegroundWindow; Win+Z opens Snap Layouts; Win+Ctrl+Left/Right switches Virtual Desktops.",
    },
    {
        "topic": "file_explorer_and_context_menu",
        "os": "win10+win11",
        "keywords": "explorer files folder path copy context menu right click",
        "uri": "",
        "command": "explorer.exe",
        "win10_note": "Win+E opens Explorer; full classic right-click menu shown directly.",
        "win11_note": "Win+E opens tabbed Explorer; Shift+F10 opens classic 'Show more options' menu.",
    },
    {
        "topic": "terminal_and_shells",
        "os": "win10+win11",
        "keywords": "terminal powershell cmd bash admin wt shell",
        "uri": "",
        "command": "wt.exe (fallback: powershell.exe / cmd.exe)",
        "win10_note": "Default shell is PowerShell 5.1 (no && or ||; use ';' and check $LASTEXITCODE).",
        "win11_note": "Windows Terminal (`wt`) is default; PowerShell 5.1 still built in alongside optional pwsh 7+.",
    },
    {
        "topic": "system_shortcuts_core",
        "os": "win10+win11",
        "keywords": "shortcut screenshot lock task manager run clipboard emoji",
        "uri": "",
        "command": "Win+Shift+S (screenshot), Ctrl+Shift+Esc (Task Manager), Win+L (Lock), Win+V (Clipboard), Win+R (Run), Win+D (Desktop)",
        "win10_note": "All core Win+ shortcuts identical across Win10 and Win11.",
        "win11_note": "Adds Win+A (Quick Settings), Win+N (Notifications/Calendar), Win+Z (Snap Layouts), Win+W (Widgets).",
    },
    {
        "topic": "security_defender_firewall",
        "os": "win10+win11",
        "keywords": "security defender antivirus firewall virus scan",
        "uri": "windowsdefender:",
        "command": "start windowsdefender:",
        "win10_note": "Windows Security app via `windowsdefender:` URI.",
        "win11_note": "Settings > Privacy & security > Windows Security; never disable protection blindly.",
    },
)


def detect_windows_generation() -> str:
    if platform.system() != "Windows":
        return platform.system().lower()
    try:
        build = int(platform.version().split(".")[-1])
        return "win11" if build >= 22000 else "win10"
    except Exception:
        return "win10"


def search_windows_kb(query: str, *, limit: int = 4) -> list[dict[str, Any]]:
    """Return top matching Windows 10 & 11 knowledge entries for *query*."""
    toks = set(tokenize(str(query or "")))
    if not toks:
        return list(WINDOWS_KB[:limit])
    cur_os = detect_windows_generation()
    scored: list[tuple[int, dict[str, Any]]] = []
    for item in WINDOWS_KB:
        hay = set(tokenize(f"{item['topic']} {item['keywords']} {item['win10_note']} {item['win11_note']}"))
        overlap = len(toks & hay)
        if overlap > 0:
            scored.append((overlap, {**item, "detected_os": cur_os}))
    scored.sort(key=lambda t: t[0], reverse=True)
    return [item for _s, item in scored[:max(1, min(10, limit))]]
