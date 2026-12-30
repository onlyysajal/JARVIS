"""SUKUNA tool for inspecting, editing, searching, deduplicating, and exporting persistent memory."""

from __future__ import annotations

import json
from pathlib import Path

from memory import memory_manager


def memory_admin(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "")).strip().lower()
    store = memory_manager._sqlite_store

    if action == "stats":
        return json.dumps(store.stats(), ensure_ascii=False, indent=2)

    if action == "inspect":
        scope = str(params.get("scope", "")).strip() or None
        limit = int(params.get("limit", 40))
        rows = store.all_entries(scope=scope)[:max(1, min(200, limit))]
        return json.dumps(rows, ensure_ascii=False, indent=2)

    if action == "search":
        query = str(params.get("query", "")).strip()
        scope = str(params.get("scope", "")).strip() or None
        limit = int(params.get("limit", 10))
        rows = store.search(query, limit=limit, scope=scope)
        return json.dumps(rows, ensure_ascii=False, indent=2)

    if action == "upsert":
        category = str(params.get("category", "notes")).strip()
        key = str(params.get("key", "")).strip()
        value = str(params.get("value", "")).strip()
        scope = str(params.get("scope", "")).strip() or None
        priority = int(params.get("priority", 2))
        tags = str(params.get("tags", "")).strip()
        if not key or not value:
            return "Provide both 'key' and 'value'."
        try:
            store.upsert(category, key, value, scope=scope, priority=priority, tags=tags)
            return f"Saved memory [{category}/{key}] (scope={scope or 'auto'}, priority={priority})."
        except ValueError as exc:
            return f"Refused: {exc}"

    if action == "delete":
        category = str(params.get("category", "")).strip()
        key = str(params.get("key", "")).strip()
        if not category or not key:
            return "Provide both 'category' and 'key'."
        ok = store.delete(category, key)
        return f"Deleted [{category}/{key}]." if ok else f"No memory entry found for [{category}/{key}]."

    if action == "duplicates":
        threshold = float(params.get("threshold", 0.88))
        return json.dumps(store.find_duplicates(threshold=threshold), ensure_ascii=False, indent=2)

    if action == "export":
        dest = str(params.get("path", "")).strip()
        if not dest:
            dest = str(memory_manager.BASE_DIR / "runtime" / "memory_export.json")
        passphrase = str(params.get("passphrase", "")).strip() or None
        res = store.export_data(Path(dest), passphrase=passphrase)
        return json.dumps(res, ensure_ascii=False, indent=2)

    if action == "import":
        src = str(params.get("path", "")).strip()
        if not src:
            return "Provide 'path' to import from."
        passphrase = str(params.get("passphrase", "")).strip() or None
        res = store.import_data(Path(src), passphrase=passphrase)
        return json.dumps(res, ensure_ascii=False, indent=2)

    return "Use action: stats | inspect | search | upsert | delete | duplicates | export | import."


TOOL = {
    "name": "memory_admin",
    "description": (
        "Inspect, search by scope (user, project, conversation, technical), update, delete, "
        "detect duplicates, and export/import (optionally encrypted) SUKUNA's persistent SQLite memory. "
        "Automatically blocks passwords, OTPs, CVVs, API keys, and card numbers."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "stats | inspect | search | upsert | delete | duplicates | export | import"},
            "scope": {"type": "STRING", "description": "Optional scope: user | project | conversation | technical"},
            "category": {"type": "STRING", "description": "Memory category (e.g., projects, preferences, technical)"},
            "key": {"type": "STRING", "description": "Memory key"},
            "value": {"type": "STRING", "description": "Memory value"},
            "query": {"type": "STRING", "description": "Search query"},
            "priority": {"type": "INTEGER", "description": "0 (highest) to 5 (lowest), default 2"},
            "tags": {"type": "STRING", "description": "Comma-separated tags"},
            "threshold": {"type": "NUMBER", "description": "Duplicate similarity threshold (default 0.88)"},
            "limit": {"type": "INTEGER", "description": "Max rows to return"},
            "path": {"type": "STRING", "description": "Export/import file path"},
            "passphrase": {"type": "STRING", "description": "Optional encryption passphrase for export/import"},
        },
        "required": ["action"],
    },
    "handler": memory_admin,
}
