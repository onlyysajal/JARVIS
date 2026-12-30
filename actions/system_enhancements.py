"""Operational controls for task queues, process independence, culture, and network fallback."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from core.cultural_context import detect_cultural_context
from core.ipc_bus import send_ipc
from core.process_manager import launch_separate, process_status, read_health
from core.shortcut_manager import create_desktop_shortcut, verify_links
from core.task_queue import PriorityTaskQueue
from core.wake_service import detect_available_backends


_queue = PriorityTaskQueue(workers=2)
_queue.start()


def system_enhancements(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "")).strip().lower()
    if action == "task_status":
        import json
        return json.dumps(_queue.status(), ensure_ascii=False, indent=2)
    if action == "launch_independent":
        base = str(params.get("path") or Path(__file__).resolve().parent.parent)
        result = launch_separate(Path(base))
        if result["ok"]:
            return f"JARVIS started as an independent process (PID {result['pid']})."
        return f"Could not launch independent process: {result['error']}"
    if action == "process_status":
        pid = int(params.get("pid", 0))
        if pid <= 0:
            return "A positive process PID is required."
        import json
        return json.dumps(process_status(pid), indent=2)
    if action == "cultural_context":
        import json
        return json.dumps(detect_cultural_context(params.get("text", "")), ensure_ascii=False)
    if action == "service_status":
        import json
        resp = send_ipc("status", timeout=1.5)
        if resp.get("ok"):
            return json.dumps(resp.get("health", {}), ensure_ascii=False, indent=2)
        return json.dumps({"service_running": False, "last_health": read_health(), "links": verify_links()}, ensure_ascii=False, indent=2)
    if action == "restart_ui":
        resp = send_ipc("restart_ui", timeout=2.5)
        return "SUKUNA UI restart requested." if resp.get("ok") else f"Background service not running ({resp.get('error')})."
    if action == "wake_status":
        import json
        resp = send_ipc("status", timeout=1.5)
        wake_live = resp.get("health", {}).get("wake") if resp.get("ok") else None
        return json.dumps({"live": wake_live, "backends": detect_available_backends()}, ensure_ascii=False, indent=2)
    if action == "install_shortcut":
        import json
        include_startup = bool(params.get("startup", False))
        res = create_desktop_shortcut(include_startup=include_startup)
        return json.dumps(res, ensure_ascii=False, indent=2)
    return "Use action=task_status, launch_independent, process_status, cultural_context, service_status, restart_ui, wake_status, or install_shortcut."


TOOL = {
    "name": "system_enhancements",
    "description": "Operationally independent SUKUNA controls: background service health, UI restart, wake-word status, desktop shortcut creation, task queue status, process status, and cultural-context hints.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "task_status | launch_independent | process_status | cultural_context | service_status | restart_ui | wake_status | install_shortcut",
            },
            "path": {"type": "STRING", "description": "SUKUNA project folder for independent launch"},
            "pid": {"type": "INTEGER", "description": "Process ID for status checks"},
            "text": {"type": "STRING", "description": "Text for cultural-context hint detection"},
            "startup": {"type": "BOOLEAN", "description": "Also register Windows Startup shortcut (for install_shortcut)"},
        },
        "required": ["action"],
    },
    "handler": system_enhancements,
}
