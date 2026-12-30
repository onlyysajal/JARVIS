"""Standalone windowless launcher for SUKUNA AI.

Launch this file directly from Desktop shortcut, Explorer, or Windows Startup
with pythonw.exe — zero VS Code and zero console window required.

Flags:
  --start-hidden      Start UI hidden in the system tray (wake-word active)
  --wake-only         Start only the background service + wake-word listener
  --status            Print running service health JSON
  --stop              Gracefully stop SUKUNA completely
  --restart           Restart the SUKUNA UI window
  --install-shortcut  Create Desktop (and optional --startup) shortcuts
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from core.runtime_paths import ensure_cwd, load_dotenv_if_present  # noqa: E402

ensure_cwd()
load_dotenv_if_present()

from core.ipc_bus import send_ipc  # noqa: E402
from core.process_manager import launch_service, launch_ui, read_health  # noqa: E402
from core.shortcut_manager import create_desktop_shortcut, verify_links  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="SUKUNA standalone launcher")
    parser.add_argument("--start-hidden", action="store_true")
    parser.add_argument("--wake-only", action="store_true")
    parser.add_argument("--ui-only", action="store_true")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--restart", action="store_true")
    parser.add_argument("--install-shortcut", action="store_true")
    parser.add_argument("--startup", action="store_true")
    args = parser.parse_args()

    if args.install_shortcut:
        res = create_desktop_shortcut(_HERE, include_startup=args.startup)
        print(json.dumps({**res, "links": verify_links()}, indent=2))
        return 0

    if args.status:
        resp = send_ipc("status", timeout=1.5)
        if resp.get("ok"):
            print(json.dumps(resp.get("health", {}), indent=2))
            return 0
        print(json.dumps({"service_running": False, "last_health": read_health()}, indent=2))
        return 1

    if args.stop:
        resp = send_ipc("shutdown_all", timeout=2.5)
        print(json.dumps(resp, indent=2))
        return 0 if resp.get("ok") else 1

    if args.restart:
        resp = send_ipc("restart_ui", timeout=3.0)
        if not resp.get("ok"):
            launch_service(_HERE, start_ui=True)
        return 0

    if args.ui_only:
        launch_ui(_HERE)
        return 0

    # Normal launch: if service already running, just raise UI (no duplicate process!)
    ping = send_ipc("ping", timeout=1.0)
    if ping.get("ok"):
        if not args.wake_only:
            send_ipc("show_ui", timeout=2.0)
        return 0

    # Start detached background service (which owns wake word + UI supervision)
    res = launch_service(_HERE, start_ui=not args.wake_only)
    if not res.get("ok"):
        print(f"Failed to start SUKUNA service: {res.get('error')}", file=sys.stderr)
        return 1

    # Wait briefly for IPC to come up so startup issues surface immediately
    deadline = time.monotonic() + 6.0
    while time.monotonic() < deadline:
        if send_ipc("ping", timeout=0.6).get("ok"):
            break
        time.sleep(0.25)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
