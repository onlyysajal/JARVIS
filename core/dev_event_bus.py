"""Real-time persistent event bus connecting SUKUNA's dev engines & Live Activity Dashboard."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from collections import deque
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from core.runtime_paths import RUNTIME_DIR, ensure_runtime_dirs

_VALID_STATUSES = (
    "idle", "planning", "running", "waiting_approval",
    "completed", "failed", "recovering", "paused", "stopped",
)


class DevEventBus:
    """Thread-safe pub/sub event bus with ring buffer & SQLite persistence."""

    def __init__(self, db_path: Path | None = None, maxlen: int = 500):
        ensure_runtime_dirs()
        self.db_path = Path(db_path or (RUNTIME_DIR / "dev_events.sqlite3"))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._events: deque[dict[str, Any]] = deque(maxlen=maxlen)
        self._subscribers: list[Callable[[dict[str, Any]], None]] = []
        self._state_lock = threading.RLock()
        self.current_state: dict[str, Any] = {
            "active_ide": "none",
            "active_project": "",
            "current_task": "Idle",
            "current_operation": "",
            "phase": "idle",
            "status": "idle",
        }
        self._init_db()
        self._load_recent()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self) -> None:
        with closing(self._connect()) as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS dev_events (
                    id TEXT PRIMARY KEY,
                    ts TEXT NOT NULL,
                    category TEXT NOT NULL,
                    action TEXT NOT NULL,
                    status TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    project TEXT NOT NULL,
                    target TEXT NOT NULL,
                    detail_json TEXT NOT NULL
                )
                """
            )
            db.execute("CREATE INDEX IF NOT EXISTS idx_dev_events_ts ON dev_events(ts)")
            db.commit()

    def _load_recent(self, limit: int = 120) -> None:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT * FROM dev_events ORDER BY ts DESC LIMIT ?", (limit,)
            ).fetchall()
        for r in reversed(rows):
            try:
                detail = json.loads(r["detail_json"])
            except Exception:
                detail = {}
            self._events.append({
                "id": r["id"],
                "ts": r["ts"],
                "category": r["category"],
                "action": r["action"],
                "status": r["status"],
                "actor": r["actor"],
                "project": r["project"],
                "target": r["target"],
                "detail": detail,
            })

    def subscribe(self, fn: Callable[[dict[str, Any]], None]) -> None:
        with self._state_lock:
            if fn not in self._subscribers:
                self._subscribers.append(fn)

    def unsubscribe(self, fn: Callable[[dict[str, Any]], None]) -> None:
        with self._state_lock:
            if fn in self._subscribers:
                self._subscribers.remove(fn)

    def set_current(self, **updates: Any) -> dict[str, Any]:
        with self._state_lock:
            for k, v in updates.items():
                if k in self.current_state:
                    self.current_state[k] = v
            snap = dict(self.current_state)
        self.emit("system", "state_update", status=snap.get("status", "idle"), actor="orchestrator",
                  project=snap.get("active_project", ""), target=snap.get("current_task", ""), detail=snap)
        return snap

    def emit(
        self,
        category: str,
        action: str,
        *,
        status: str = "running",
        actor: str = "sukuna",
        project: str = "",
        target: str = "",
        detail: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        st = status if status in _VALID_STATUSES else "running"
        evt = {
            "id": uuid.uuid4().hex[:12],
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "category": str(category),
            "action": str(action),
            "status": st,
            "actor": str(actor),
            "project": str(project),
            "target": str(target),
            "detail": detail or {},
        }
        with self._state_lock:
            self._events.append(evt)
            subs = list(self._subscribers)
        try:
            with closing(self._connect()) as db:
                db.execute(
                    "INSERT OR REPLACE INTO dev_events(id,ts,category,action,status,actor,project,target,detail_json) "
                    "VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        evt["id"], evt["ts"], evt["category"], evt["action"], evt["status"],
                        evt["actor"], evt["project"], evt["target"], json.dumps(evt["detail"], ensure_ascii=False)[:4000],
                    ),
                )
                db.commit()
        except Exception:
            pass
        for fn in subs:
            try:
                fn(evt)
            except Exception:
                pass
        return evt

    def recent(self, category: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        with self._state_lock:
            items = list(self._events)
        if category:
            items = [e for e in items if e["category"] == category]
        return items[-max(1, min(500, limit)):]

    def snapshot(self) -> dict[str, Any]:
        with self._state_lock:
            return {
                "current": dict(self.current_state),
                "events": list(self._events)[-80:],
                "file_activity": [e for e in self._events if e["category"] == "file"][-30:],
                "terminal_activity": [e for e in self._events if e["category"] == "terminal"][-30:],
                "agent_activity": [e for e in self._events if e["category"] == "agent"][-40:],
                "checkpoints": [e for e in self._events if e["category"] == "checkpoint"][-20:],
            }


# Shared global bus instance
EVENT_BUS = DevEventBus()
