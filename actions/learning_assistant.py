"""Auto-discovered tool for RL mistake learning, keyword chat recall, Windows 10/11 KB, and app index."""

from __future__ import annotations

import json

from core.app_registry import focus_existing_window, load_installed_apps, scan_installed_apps
from core.rl_feedback import RL_ENGINE
from memory.chat_archive import CHAT_ARCHIVE
from memory.sqlite_store import infer_scope
from memory.windows_kb import detect_windows_generation, search_windows_kb


def learning_assistant(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "stats")).strip().lower()

    if action == "record_mistake":
        mistake = str(params.get("mistake", "")).strip()
        correction = str(params.get("correction", "")).strip()
        intent = str(params.get("intent_key", "general")).strip() or "general"
        choice = str(params.get("action_choice", "")).strip()
        res = RL_ENGINE.record_mistake(mistake, correction, intent_key=intent, action_choice=choice, reward=-1.0)
        # Also mirror high-priority lesson in SQLite persistent memory
        if res.get("ok"):
            try:
                from memory import memory_manager
                memory_manager._sqlite_store.upsert(
                    "technical",
                    f"lesson_{intent}_{abs(hash(mistake)) % 100000}",
                    f"Mistake: {mistake} | Fix: {correction}",
                    scope="technical",
                    priority=0,
                    tags=["rl_lesson", intent],
                )
            except Exception:
                pass
        return json.dumps(res, ensure_ascii=False, indent=2)

    if action == "record_success":
        return json.dumps(
            RL_ENGINE.record_reward(
                str(params.get("intent_key", "general")),
                str(params.get("action_choice", "")),
                reward=float(params.get("reward", 1.0)),
            ),
            indent=2,
        )

    if action == "recall_lessons":
        q = str(params.get("query", "")).strip()
        return json.dumps(RL_ENGINE.retrieve_lessons(q, limit=int(params.get("limit", 5))), ensure_ascii=False, indent=2)

    if action == "search_chats":
        q = str(params.get("query", "")).strip()
        return json.dumps(CHAT_ARCHIVE.search_keywords(q, limit=int(params.get("limit", 8))), ensure_ascii=False, indent=2)

    if action == "windows_help":
        q = str(params.get("query", "")).strip()
        return json.dumps(
            {"detected_os": detect_windows_generation(), "results": search_windows_kb(q, limit=int(params.get("limit", 4)))},
            ensure_ascii=False, indent=2,
        )

    if action == "focus_recent":
        app = str(params.get("app", "")).strip()
        return json.dumps(focus_existing_window(app), ensure_ascii=False, indent=2)

    if action == "refresh_apps":
        apps = scan_installed_apps(save=True)
        return json.dumps({"ok": True, "count": len(apps), "sample": [a["name"] for a in apps[:20]]}, ensure_ascii=False, indent=2)

    if action == "list_installed_apps":
        q = str(params.get("query", "")).strip().lower()
        apps = load_installed_apps()
        if q:
            apps = [a for a in apps if q in a["name"].lower()]
        return json.dumps({"count": len(apps), "apps": apps[:40]}, ensure_ascii=False, indent=2)

    if action == "stats":
        return json.dumps({
            "rl": RL_ENGINE.stats(),
            "chat_archive": CHAT_ARCHIVE.stats(),
            "detected_os": detect_windows_generation(),
            "installed_apps_cached": len(load_installed_apps()),
        }, ensure_ascii=False, indent=2)

    return "Use action: record_mistake | record_success | recall_lessons | search_chats | windows_help | focus_recent | refresh_apps | list_installed_apps | stats."


TOOL = {
    "name": "learning_assistant",
    "description": (
        "Self-improvement RL feedback engine (record mistakes/corrections & never repeat them), "
        "fast keyword-indexed chat history search, Windows 10 & Windows 11 knowledge library, "
        "recent-window focus switcher, and installed laptop app index."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "record_mistake | record_success | recall_lessons | search_chats | windows_help | focus_recent | refresh_apps | list_installed_apps | stats",
            },
            "mistake": {"type": "STRING", "description": "What went wrong"},
            "correction": {"type": "STRING", "description": "What to do instead next time"},
            "intent_key": {"type": "STRING", "description": "Task category (e.g., open_app, pronunciation, media)"},
            "action_choice": {"type": "STRING", "description": "Action strategy name to reward/penalize"},
            "reward": {"type": "NUMBER", "description": "Numeric reward (default +1.0 for success, -1.0 for mistake)"},
            "query": {"type": "STRING", "description": "Keywords for fast FTS5 lookup"},
            "app": {"type": "STRING", "description": "App/tab name to focus in recent windows"},
            "limit": {"type": "INTEGER", "description": "Max items"},
        },
        "required": ["action"],
    },
    "handler": learning_assistant,
}
