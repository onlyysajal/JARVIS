"""Dedicated keyword-indexed chat archive inside project memory (SQLite FTS5).

Stores every chat turn with extracted keywords so SUKUNA NEVER needs to
re-analyze the entire conversation history — keyword lookups return in <2 ms.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.local_nlp import tokenize
from core.runtime_paths import BASE_DIR
from memory.sqlite_store import contains_sensitive_secret

ARCHIVE_DB_PATH = BASE_DIR / "memory" / "chat_history.sqlite3"


class ChatArchive:
    def __init__(self, db_path: Path | None = None):
        self.db_path = Path(db_path or ARCHIVE_DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self) -> None:
        with self._lock, closing(self._connect()) as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS chat_turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    text TEXT NOT NULL,
                    keywords TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_chat_session ON chat_turns(session_id);
                CREATE INDEX IF NOT EXISTS idx_chat_created ON chat_turns(created_at);
                """
            )
            try:
                db.executescript(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS chat_fts USING fts5(
                        role, text, keywords,
                        content='chat_turns', content_rowid='id'
                    );
                    CREATE TRIGGER IF NOT EXISTS chat_ai AFTER INSERT ON chat_turns BEGIN
                        INSERT INTO chat_fts(rowid, role, text, keywords)
                        VALUES (new.id, new.role, new.text, new.keywords);
                    END;
                    CREATE TRIGGER IF NOT EXISTS chat_ad AFTER DELETE ON chat_turns BEGIN
                        INSERT INTO chat_fts(chat_fts, rowid, role, text, keywords)
                        VALUES ('delete', old.id, old.role, old.text, old.keywords);
                    END;
                    """
                )
            except sqlite3.OperationalError:
                pass
            db.commit()

    def record(self, role: str, text: str, *, session_id: str = "default") -> bool:
        """Archive one chat turn indexed by keywords (skips sensitive secrets)."""
        clean = str(text or "").strip()
        if not clean or contains_sensitive_secret(clean):
            return False
        kws = " ".join(sorted(set(tokenize(clean))))
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._lock, closing(self._connect()) as db:
            db.execute(
                "INSERT INTO chat_turns(session_id, role, text, keywords, created_at) VALUES (?,?,?,?,?)",
                (str(session_id or "default")[:48], str(role or "user")[:20], clean[:2000], kws, now),
            )
            db.commit()
        return True

    def search_keywords(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        """Fast FTS5 keyword search returning ONLY matching historical turns."""
        toks = tokenize(str(query or ""))
        if not toks:
            return []
        fts_query = " OR ".join(f'"{t}"' for t in toks[:8])
        with self._lock, closing(self._connect()) as db:
            try:
                rows = db.execute(
                    """
                    SELECT c.id, c.session_id, c.role, c.text, c.keywords, c.created_at
                    FROM chat_fts
                    JOIN chat_turns c ON c.id = chat_fts.rowid
                    WHERE chat_fts MATCH ?
                    ORDER BY c.id DESC
                    LIMIT ?
                    """,
                    (fts_query, max(1, min(30, limit))),
                ).fetchall()
            except sqlite3.OperationalError:
                rows = []
        return [dict(r) for r in rows]

    def stats(self) -> dict[str, Any]:
        with self._lock, closing(self._connect()) as db:
            turns = db.execute("SELECT COUNT(*) AS c FROM chat_turns").fetchone()["c"]
            sessions = db.execute("SELECT COUNT(DISTINCT session_id) AS c FROM chat_turns").fetchone()["c"]
        return {"total_turns": turns, "total_sessions": sessions, "db_path": str(self.db_path)}


CHAT_ARCHIVE = ChatArchive()
