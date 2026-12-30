"""SUKUNA tool for multi-step task planning and adaptive error-recovery memory."""

from __future__ import annotations

import json

from core.error_recovery import ErrorRecoveryEngine
from core.task_planner import TaskPlanner, build_dev_env_check_plan
from memory import memory_manager

_planner = TaskPlanner()
_recovery = ErrorRecoveryEngine(memory_manager._sqlite_store)


def task_planner_tool(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "")).strip().lower()

    if action == "prepare_dev_env":
        target = str(params.get("path", "")).strip() or None
        steps = build_dev_env_check_plan(target)
        res = _planner.execute("Inspect development environment", steps)
        return json.dumps(res, ensure_ascii=False, indent=2)

    if action == "plan_history":
        limit = int(params.get("limit", 10))
        return json.dumps(_planner.recent_runs(limit=limit), ensure_ascii=False, indent=2)

    if action == "analyze_error":
        msg = str(params.get("error", "")).strip()
        ctx = str(params.get("context", "")).strip()
        if not msg:
            return "Provide 'error' message text to analyze."
        return json.dumps(_recovery.analyze_and_record(msg, context=ctx), ensure_ascii=False, indent=2)

    if action == "save_fix":
        msg = str(params.get("error", "")).strip()
        fix = str(params.get("resolution", "")).strip()
        ctx = str(params.get("context", "")).strip()
        if not msg or not fix:
            return "Provide both 'error' and 'resolution'."
        rec = _recovery.save_resolution(msg, fix, context=ctx, verified=bool(params.get("verified", True)))
        return json.dumps(rec, ensure_ascii=False, indent=2)

    if action == "lookup_fix":
        query = str(params.get("error", "") or params.get("query", "")).strip()
        return json.dumps(_recovery.lookup(query, limit=int(params.get("limit", 5))), ensure_ascii=False, indent=2)

    return "Use action: prepare_dev_env | plan_history | analyze_error | save_fix | lookup_fix."


TOOL = {
    "name": "task_planner",
    "description": (
        "Run multi-step autonomous plans (e.g., prepare_dev_env concurrent environment inspection), "
        "view execution history, and analyze/record/lookup verified error-recovery procedures "
        "(never auto-rewrites source code)."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "prepare_dev_env | plan_history | analyze_error | save_fix | lookup_fix"},
            "path": {"type": "STRING", "description": "Optional project folder path"},
            "error": {"type": "STRING", "description": "Error message or traceback snippet"},
            "resolution": {"type": "STRING", "description": "Verified troubleshooting procedure"},
            "context": {"type": "STRING", "description": "Optional context (module/command)"},
            "query": {"type": "STRING", "description": "Search query for lookup_fix"},
            "verified": {"type": "BOOLEAN", "description": "Whether fix was verified working"},
            "limit": {"type": "INTEGER", "description": "Max records to return"},
        },
        "required": ["action"],
    },
    "handler": task_planner_tool,
}
