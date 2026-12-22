"""Safe local connectors for common third-party desktop and web applications."""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
import webbrowser
from pathlib import Path


_APP_COMMANDS = {
    "terminal": {"Windows": "wt", "Linux": "x-terminal-emulator", "Darwin": "open"},
    "browser": {"Windows": "chrome", "Linux": "xdg-open", "Darwin": "open"},
    "vscode": {"Windows": "code", "Linux": "code", "Darwin": "code"},
    "browser_firefox": {"Windows": "firefox", "Linux": "firefox", "Darwin": "open"},
}


def _open_app(app: str, target: str = "") -> str:
    app = app.strip().lower()
    if app == "browser" and target:
        opened = webbrowser.open(target)
        return f"Browser opened: {target}" if opened else f"Could not open browser URL: {target}"

    command = shutil.which(app)
    if not command:
        command = shutil.which(_APP_COMMANDS.get(app, {}).get(
            "Windows" if platform.system() == "Windows" else (
                "Darwin" if platform.system() == "Darwin" else "Linux"
            ), ""
        ))
    if not command:
        return f"Application '{app}' was not found on PATH."
    args = [command]
    if app == "vscode" and target:
        args.append(target)
    elif app == "terminal" and target:
        args.extend(["-e", target])
    elif app == "browser_firefox" and target:
        args.append(target)
    try:
        subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return f"Opened {app}" + (f": {target}" if target else "")
    except OSError as exc:
        return f"Could not open {app}: {exc}"


def integration_action(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "")).strip().lower()
    app = str(params.get("app", "")).strip().lower()
    target = str(params.get("target", "")).strip()
    if action == "open":
        if not app:
            return "Specify app: browser, vscode, terminal, browser_firefox."
        if target and app in ("vscode", "browser", "browser_firefox"):
            if app == "vscode":
                path = Path(target).expanduser().resolve()
                if not path.exists():
                    return f"VS Code target does not exist: {path}"
        return _open_app(app, target)
    if action == "status":
        if not app:
            return "Specify app to check."
        return f"{app}: {'found' if shutil.which(app) else 'not found'}"
    return "Use action=open or status."


TOOL = {
    "name": "third_party_integrations",
    "description": "Safely open or check common third-party applications: browser, Firefox, VS Code, or terminal.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "open | status"},
            "app": {"type": "STRING", "description": "browser | browser_firefox | vscode | terminal"},
            "target": {"type": "STRING", "description": "Optional URL or local VS Code path"},
        },
        "required": ["action", "app"],
    },
    "handler": integration_action,
}
