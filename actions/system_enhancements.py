"""Operational controls for task queues, process independence, culture, and network fallback."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from core.cultural_context import detect_cultural_context
from core.process_manager import launch_separate, process_status
from core.task_queue import PriorityTaskQueue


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
    return "Use action=task_status, launch_independent, process_status, or cultural_context."


TOOL = {
    "name": "system_enhancements",
    "description": "Operationally independent JARVIS controls, task queue status, process status, and conservative cultural-context hints.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "task_status | launch_independent | process_status | cultural_context",
            },
            "path": {"type": "STRING", "description": "JARVIS project folder for independent launch"},
            "pid": {"type": "INTEGER", "description": "Process ID for status checks"},
            "text": {"type": "STRING", "description": "Text for cultural-context hint detection"},
        },
        "required": ["action"],
    },
    "handler": system_enhancements,
}
