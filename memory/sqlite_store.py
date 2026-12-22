"""SQLite-backed persistent memory with indexed FTS search and JSON migration."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from threading import RLock
from typing import Iterable


class SQLiteMemoryStore:
    def __init__(self, db_path: Path, legacy_json_path: Path):
        self.db_path = Path(db_path)
        self.legacy_json_path = Path(legacy_json_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = RLock()
        self._initialize()
        self.migrate_json_once()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(str(self.db_path), timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def _initialize(self) -> None:
        with self._lock, self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    metadata TEXT NOT NULL DEFAULT '{}',
                    UNIQUE(category, key)
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    summary TEXT NOT NULL,
                    language TEXT NOT NULL DEFAULT '',
                    metadata TEXT NOT NULL DEFAULT '{}'
                );

                CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category);
                CREATE INDEX IF NOT EXISTS idx_memories_updated ON memories(updated_at);
                CREATE INDEX IF NOT EXISTS idx_sessions_started ON sessions(started_at);
                """
            )
            try:
                db.executescript(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
                        category, key, value, updated_at,
                        content='memories', content_rowid='id'
                    );

                    CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
                        INSERT INTO memory_fts(rowid, category, key, value, updated_at)
                        VALUES (new.id, new.category, new.key, new.value, new.updated_at);
                    END;
                    CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
                        INSERT INTO memory_fts(memory_fts, rowid, category, key, value, updated_at)
                        VALUES ('delete', old.id, old.category, old.key, old.value, old.updated_at);
                    END;
                    CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
                        INSERT INTO memory_fts(memory_fts, rowid, category, key, value, updated_at)
                        VALUES ('delete', old.id, old.category, old.key, old.value, old.updated_at);
                        INSERT INTO memory_fts(rowid, category, key, value, updated_at)
                        VALUES (new.id, new.category, new.key, new.value, new.updated_at);
                    END;
                    """
                )
            except sqlite3.OperationalError:
                pass

    def migrate_json_once(self) -> int:
        if not self.legacy_json_path.exists():
            return 0
        marker = self.db_path.with_suffix(".migrated")
        if marker.exists():
            return 0
        try:
            data = json.loads(self.legacy_json_path.read_text(encoding="utf-8"))
        except Exception:
            return 0
        migrated = 0
        now = datetime.now().strftime("%Y-%m-%d")
        with self._lock, self._connect() as db:
            for category, items in data.items():
                if category == "sessions" or not isinstance(items, dict):
                    continue
                for key, entry in items.items():
                    value = entry.get("value") if isinstance(entry, dict) else str(entry or "")
                    if not str(value or "").strip():
                        continue
                    updated = entry.get("updated", now) if isinstance(entry, dict) else now
                    db.execute(
                        """
                        INSERT INTO memories(category, key, value, updated_at)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(category, key) DO UPDATE SET
                            value=excluded.value,
                            updated_at=excluded.updated_at
                        """,
                        (category, key, str(value).strip(), str(updated)),
                    )
                    migrated += 1
            for entry in data.get("sessions", []) if isinstance(data.get("sessions", []), list) else []:
                if not isinstance(entry, dict):
                    continue
                db.execute(
                    "INSERT INTO sessions(started_at, summary, language, metadata) VALUES (?, ?, ?, '{}')",
                    (entry.get("date", now), str(entry.get("summary", ""))[:280],
                     str(entry.get("language", ""))),
                )
        marker.write_text(json.dumps({"migrated": migrated, "at": datetime.now().isoformat()}),
                         encoding="utf-8")
        return migrated

    def upsert(self, category: str, key: str, value: str, metadata: dict | None = None) -> None:
        with self._lock, self._connect() as db:
            db.execute(
                """
                INSERT INTO memories(category, key, value, updated_at, metadata)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(category, key) DO UPDATE SET
                    value=excluded.value,
                    updated_at=excluded.updated_at,
                    metadata=excluded.metadata
                """,
                (category, key, value, datetime.now().strftime("%Y-%m-%d"),
                 json.dumps(metadata or {}, ensure_ascii=False)),
            )

    def delete(self, category: str, key: str) -> bool:
        with self._lock, self._connect() as db:
            cursor = db.execute(
                "DELETE FROM memories WHERE category=? AND key=?", (category, key)
            )
            return cursor.rowcount > 0

    def search(self, query: str, limit: int = 8) -> list[dict]:
        query = str(query or "").strip()
        with self._lock, self._connect() as db:
            if not query:
                return [dict(row) for row in db.execute(
                    "SELECT category,key,value,updated_at,metadata FROM memories "
                    "ORDER BY updated_at DESC LIMIT ?", (max(1, limit),)
                )]
            escaped = " ".join(
                f'"{token.replace(chr(34), chr(34)*2)}"'
                for token in query.replace('"', " ").split()
                if token
            )
            try:
                rows = db.execute(
                    """
                    SELECT m.category,m.key,m.value,m.updated_at,m.metadata,
                           bm25(memory_fts) AS rank
                    FROM memory_fts
                    JOIN memories m ON m.id=memory_fts.rowid
                    WHERE memory_fts MATCH ?
                    ORDER BY rank LIMIT ?
                    """,
                    (escaped, max(1, limit)),
                ).fetchall()
            except sqlite3.OperationalError:
                rows = []
            if not rows:
                terms = tuple(f"%{token}%" for token in query.lower().split())
                sql = (
                    "SELECT category,key,value,updated_at,metadata,0 AS rank "
                    "FROM memories WHERE "
                    + " AND ".join("LOWER(category || ' ' || key || ' ' || value) LIKE ?" for _ in terms)
                    + " ORDER BY updated_at DESC LIMIT ?"
                )
                rows = db.execute(sql, (*terms, max(1, limit))).fetchall()
            return [dict(row) for row in rows]

    def all_entries(self) -> list[dict]:
        with self._lock, self._connect() as db:
            return [dict(row) for row in db.execute(
                "SELECT category,key,value,updated_at,metadata FROM memories "
                "ORDER BY updated_at DESC"
            )]

    def save_session(self, summary: str, language: str = "", metadata: dict | None = None) -> None:
        with self._lock, self._connect() as db:
            db.execute(
                "INSERT INTO sessions(started_at,ended_at,summary,language,metadata) "
                "VALUES(?,?,?,?,?)",
                (datetime.now().strftime("%Y-%m-%d"), datetime.now().strftime("%Y-%m-%d"),
                 summary[:280], language, json.dumps(metadata or {}, ensure_ascii=False)),
            )

    def latest_sessions(self, limit: int = 3) -> list[dict]:
        with self._lock, self._connect() as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM sessions ORDER BY id DESC LIMIT ?", (max(1, limit),)
            )]
