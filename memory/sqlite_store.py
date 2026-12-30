"""SQLite-backed persistent contextual memory with FTS5, scopes, encryption, and safety guards.

Scopes supported:
  • user          — identity, preferences, relationships, wishes, communication style
  • project       — projects, architecture, directories, decisions, pending tasks, bugs
  • conversation  — session summaries, ongoing instructions, historical context
  • technical     — error logs, verified resolutions, configs, dependencies, API metadata
"""

from __future__ import annotations

import base64
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from threading import RLock
from typing import Any

from core.local_nlp import phrase_similarity

SCOPE_MAP = {
    "identity": "user",
    "preferences": "user",
    "relationships": "user",
    "wishes": "user",
    "user": "user",
    "projects": "project",
    "project": "project",
    "notes": "user",
    "sessions": "conversation",
    "conversation": "conversation",
    "technical": "technical",
    "errors": "technical",
    "configs": "technical",
}

_SENSITIVE_PATTERNS = (
    re.compile(r"\b(?:cvv|cvc)\s*(?:is|code|[:=#-])?\s*\d{3,4}\b", re.IGNORECASE),
    re.compile(r"\b(?:otp|one[- ]time[- ]pass(?:word|code)?)\s*(?:is|code|[:=#-])?\s*\d{4,8}\b", re.IGNORECASE),
    re.compile(r"\b(?:bank(?:ing)?\s+password|atm\s+pin|upi\s+pin)\s*(?:is|[:=#-])?\s*\S+", re.IGNORECASE),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
    re.compile(r"\bgh[pousr]_[0-9A-Za-z]{20,}\b"),
    re.compile(r"\bsk-[0-9A-Za-z]{20,}\b"),
    re.compile(r"\b(?:\d[ -]*?){13,19}\b"),  # credit/debit card length sequence
)


def infer_scope(category: str) -> str:
    return SCOPE_MAP.get(str(category or "").strip().lower(), "user")


def contains_sensitive_secret(text: str) -> str | None:
    """Return reason string if *text* looks like credentials/payment secrets."""
    s = str(text or "")
    for pat in _SENSITIVE_PATTERNS:
        if pat.search(s):
            return "Blocked sensitive credential or payment secret from memory storage."
    return None


def _derive_fernet_key(passphrase: str, salt: bytes) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=200_000,
    )
    return base64.urlsafe_b64encode(kdf.derive(passphrase.encode("utf-8")))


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

    def _db_ctx(self):
        return closing(self._connect())

    def _initialize(self) -> None:
        with self._lock, self._db_ctx() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    metadata TEXT NOT NULL DEFAULT '{}',
                    scope TEXT NOT NULL DEFAULT 'user',
                    priority INTEGER NOT NULL DEFAULT 2,
                    tags TEXT NOT NULL DEFAULT '',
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

                CREATE TABLE IF NOT EXISTS error_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    signature TEXT NOT NULL,
                    message TEXT NOT NULL,
                    context TEXT NOT NULL DEFAULT '',
                    resolution TEXT NOT NULL DEFAULT '',
                    verified INTEGER NOT NULL DEFAULT 0,
                    occurrences INTEGER NOT NULL DEFAULT 1,
                    first_seen TEXT NOT NULL,
                    last_seen TEXT NOT NULL,
                    UNIQUE(category, signature)
                );

                CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category);
                CREATE INDEX IF NOT EXISTS idx_memories_updated ON memories(updated_at);
                CREATE INDEX IF NOT EXISTS idx_sessions_started ON sessions(started_at);
                CREATE INDEX IF NOT EXISTS idx_errors_category ON error_records(category);
                """
            )
            # Non-destructive migration for pre-Phase-2 databases
            cols = {row["name"] for row in db.execute("PRAGMA table_info(memories)").fetchall()}
            if "scope" not in cols:
                db.execute("ALTER TABLE memories ADD COLUMN scope TEXT NOT NULL DEFAULT 'user'")
                for row in db.execute("SELECT id, category FROM memories").fetchall():
                    db.execute("UPDATE memories SET scope=? WHERE id=?", (infer_scope(row["category"]), row["id"]))
            if "priority" not in cols:
                db.execute("ALTER TABLE memories ADD COLUMN priority INTEGER NOT NULL DEFAULT 2")
            if "tags" not in cols:
                db.execute("ALTER TABLE memories ADD COLUMN tags TEXT NOT NULL DEFAULT ''")
            db.execute("CREATE INDEX IF NOT EXISTS idx_memories_scope ON memories(scope)")
            db.execute("CREATE INDEX IF NOT EXISTS idx_memories_priority ON memories(priority)")
            db.commit()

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
        with self._lock, self._db_ctx() as db:
            for category, items in data.items():
                if category == "sessions" or not isinstance(items, dict):
                    continue
                scope = infer_scope(category)
                for key, entry in items.items():
                    value = entry.get("value") if isinstance(entry, dict) else str(entry or "")
                    if not str(value or "").strip():
                        continue
                    if contains_sensitive_secret(str(value)):
                        continue
                    updated = entry.get("updated", now) if isinstance(entry, dict) else now
                    db.execute(
                        """
                        INSERT INTO memories(category, key, value, updated_at, scope)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(category, key) DO UPDATE SET
                            value=excluded.value,
                            updated_at=excluded.updated_at,
                            scope=excluded.scope
                        """,
                        (category, key, str(value).strip(), str(updated), scope),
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
            db.commit()
        marker.write_text(
            json.dumps({"migrated": migrated, "at": datetime.now().isoformat()}),
            encoding="utf-8",
        )
        return migrated

    def upsert(
        self,
        category: str,
        key: str,
        value: str,
        metadata: dict | None = None,
        *,
        scope: str | None = None,
        priority: int = 2,
        tags: list[str] | str = "",
    ) -> None:
        val_str = str(value or "").strip()
        blocked = contains_sensitive_secret(val_str) or contains_sensitive_secret(key)
        if blocked:
            raise ValueError(blocked)
        eff_scope = (scope or infer_scope(category)).strip().lower()
        if eff_scope not in ("user", "project", "conversation", "technical"):
            eff_scope = infer_scope(category)
        prio = max(0, min(5, int(priority)))
        tags_str = ",".join(t.strip() for t in tags if str(t).strip()) if isinstance(tags, (list, tuple)) else str(tags or "").strip()
        with self._lock, self._db_ctx() as db:
            db.execute(
                """
                INSERT INTO memories(category, key, value, updated_at, metadata, scope, priority, tags)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(category, key) DO UPDATE SET
                    value=excluded.value,
                    updated_at=excluded.updated_at,
                    metadata=excluded.metadata,
                    scope=excluded.scope,
                    priority=excluded.priority,
                    tags=excluded.tags
                """,
                (
                    category,
                    key,
                    val_str,
                    datetime.now().strftime("%Y-%m-%d"),
                    json.dumps(metadata or {}, ensure_ascii=False),
                    eff_scope,
                    prio,
                    tags_str,
                ),
            )
            db.commit()

    def delete(self, category: str, key: str) -> bool:
        with self._lock, self._db_ctx() as db:
            cursor = db.execute(
                "DELETE FROM memories WHERE category=? AND key=?", (category, key)
            )
            db.commit()
            return cursor.rowcount > 0

    def search(self, query: str, limit: int = 8, *, scope: str | None = None) -> list[dict]:
        query = str(query or "").strip()
        scope_filter = scope.strip().lower() if scope else None
        with self._lock, self._db_ctx() as db:
            if not query:
                if scope_filter:
                    return [dict(row) for row in db.execute(
                        "SELECT category,key,value,updated_at,metadata,scope,priority,tags FROM memories "
                        "WHERE scope=? ORDER BY priority ASC, updated_at DESC LIMIT ?",
                        (scope_filter, max(1, limit)),
                    )]
                return [dict(row) for row in db.execute(
                    "SELECT category,key,value,updated_at,metadata,scope,priority,tags FROM memories "
                    "ORDER BY priority ASC, updated_at DESC LIMIT ?",
                    (max(1, limit),),
                )]
            escaped = " ".join(
                f'"{token.replace(chr(34), chr(34)*2)}"'
                for token in query.replace('"', " ").split()
                if token
            )
            try:
                if scope_filter:
                    rows = db.execute(
                        """
                        SELECT m.category,m.key,m.value,m.updated_at,m.metadata,m.scope,m.priority,m.tags,
                               bm25(memory_fts) AS rank
                        FROM memory_fts
                        JOIN memories m ON m.id=memory_fts.rowid
                        WHERE memory_fts MATCH ? AND m.scope=?
                        ORDER BY rank, m.priority ASC LIMIT ?
                        """,
                        (escaped, scope_filter, max(1, limit)),
                    ).fetchall()
                else:
                    rows = db.execute(
                        """
                        SELECT m.category,m.key,m.value,m.updated_at,m.metadata,m.scope,m.priority,m.tags,
                               bm25(memory_fts) AS rank
                        FROM memory_fts
                        JOIN memories m ON m.id=memory_fts.rowid
                        WHERE memory_fts MATCH ?
                        ORDER BY rank, m.priority ASC LIMIT ?
                        """,
                        (escaped, max(1, limit)),
                    ).fetchall()
            except sqlite3.OperationalError:
                rows = []
            if not rows:
                terms = tuple(f"%{token}%" for token in query.lower().split())
                where = " AND ".join("LOWER(category || ' ' || key || ' ' || value || ' ' || tags) LIKE ?" for _ in terms)
                params: list[Any] = list(terms)
                if scope_filter:
                    where += " AND scope=?"
                    params.append(scope_filter)
                params.append(max(1, limit))
                sql = (
                    "SELECT category,key,value,updated_at,metadata,scope,priority,tags,0 AS rank "
                    f"FROM memories WHERE {where} ORDER BY priority ASC, updated_at DESC LIMIT ?"
                )
                rows = db.execute(sql, tuple(params)).fetchall()
            return [dict(row) for row in rows]

    def all_entries(self, *, scope: str | None = None) -> list[dict]:
        with self._lock, self._db_ctx() as db:
            if scope:
                return [dict(row) for row in db.execute(
                    "SELECT category,key,value,updated_at,metadata,scope,priority,tags FROM memories "
                    "WHERE scope=? ORDER BY priority ASC, updated_at DESC",
                    (scope.strip().lower(),),
                )]
            return [dict(row) for row in db.execute(
                "SELECT category,key,value,updated_at,metadata,scope,priority,tags FROM memories "
                "ORDER BY priority ASC, updated_at DESC"
            )]

    def find_duplicates(self, threshold: float = 0.88) -> list[dict[str, Any]]:
        """Detect near-duplicate memory values inside the same scope."""
        entries = self.all_entries()
        dups: list[dict[str, Any]] = []
        seen_pairs: set[tuple[str, str, str, str]] = set()
        for i in range(len(entries)):
            a = entries[i]
            for j in range(i + 1, len(entries)):
                b = entries[j]
                if a["scope"] != b["scope"]:
                    continue
                sim = phrase_similarity(a["value"], b["value"])
                if sim >= threshold:
                    pair_key = (a["category"], a["key"], b["category"], b["key"])
                    if pair_key not in seen_pairs:
                        seen_pairs.add(pair_key)
                        dups.append({
                            "similarity": round(sim, 3),
                            "keep": f"{a['category']}/{a['key']}",
                            "duplicate": f"{b['category']}/{b['key']}",
                            "value_preview": b["value"][:120],
                        })
        return dups

    def stats(self) -> dict[str, Any]:
        with self._lock, self._db_ctx() as db:
            by_scope = {
                row["scope"]: row["cnt"]
                for row in db.execute("SELECT scope, COUNT(*) AS cnt FROM memories GROUP BY scope").fetchall()
            }
            sessions = db.execute("SELECT COUNT(*) AS cnt FROM sessions").fetchone()["cnt"]
            errors = db.execute("SELECT COUNT(*) AS cnt FROM error_records").fetchone()["cnt"]
            total = sum(by_scope.values())
        return {
            "total_memories": total,
            "by_scope": by_scope,
            "sessions": sessions,
            "error_records": errors,
            "db_path": str(self.db_path),
        }

    def export_data(self, dest_path: Path, passphrase: str | None = None) -> dict[str, Any]:
        """Export memories, sessions, and error records to JSON (optionally Fernet-encrypted)."""
        with self._lock, self._db_ctx() as db:
            payload = {
                "version": 2,
                "exported_at": datetime.now().isoformat(timespec="seconds"),
                "memories": [dict(r) for r in db.execute("SELECT category,key,value,updated_at,metadata,scope,priority,tags FROM memories")],
                "sessions": [dict(r) for r in db.execute("SELECT started_at,ended_at,summary,language,metadata FROM sessions")],
                "error_records": [dict(r) for r in db.execute("SELECT category,signature,message,context,resolution,verified,occurrences,first_seen,last_seen FROM error_records")],
            }
        raw = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        out = Path(dest_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        encrypted = False
        if passphrase:
            from cryptography.fernet import Fernet
            salt = os.urandom(16)
            key = _derive_fernet_key(passphrase, salt)
            token = Fernet(key).encrypt(raw)
            envelope = {
                "encrypted": True,
                "alg": "PBKDF2-SHA256-Fernet",
                "salt": base64.b64encode(salt).decode("ascii"),
                "data": token.decode("ascii"),
            }
            out.write_text(json.dumps(envelope, indent=2), encoding="utf-8")
            encrypted = True
        else:
            out.write_bytes(raw)
        return {"ok": True, "path": str(out), "encrypted": encrypted, "memories": len(payload["memories"])}

    def import_data(self, src_path: Path, passphrase: str | None = None) -> dict[str, Any]:
        """Import memories from a plain or encrypted export created by export_data()."""
        src = Path(src_path)
        if not src.exists():
            return {"ok": False, "error": f"File not found: {src}"}
        text = src.read_text(encoding="utf-8")
        envelope = json.loads(text)
        if isinstance(envelope, dict) and envelope.get("encrypted"):
            if not passphrase:
                return {"ok": False, "error": "Passphrase required for encrypted memory export."}
            from cryptography.fernet import Fernet, InvalidToken
            salt = base64.b64decode(envelope["salt"])
            key = _derive_fernet_key(passphrase, salt)
            try:
                raw = Fernet(key).decrypt(envelope["data"].encode("ascii"))
            except InvalidToken:
                return {"ok": False, "error": "Incorrect passphrase or corrupted export."}
            payload = json.loads(raw.decode("utf-8"))
        else:
            payload = envelope

        imported = 0
        skipped_sensitive = 0
        for row in payload.get("memories", []):
            try:
                self.upsert(
                    str(row["category"]),
                    str(row["key"]),
                    str(row["value"]),
                    metadata=json.loads(row.get("metadata") or "{}") if isinstance(row.get("metadata"), str) else row.get("metadata"),
                    scope=row.get("scope"),
                    priority=int(row.get("priority", 2)),
                    tags=row.get("tags", ""),
                )
                imported += 1
            except ValueError:
                skipped_sensitive += 1
        return {"ok": True, "imported": imported, "skipped_sensitive": skipped_sensitive}

    def record_error(
        self,
        category: str,
        signature: str,
        message: str,
        context: str = "",
        resolution: str = "",
        verified: bool = False,
    ) -> dict[str, Any]:
        now = datetime.now().isoformat(timespec="seconds")
        with self._lock, self._db_ctx() as db:
            db.execute(
                """
                INSERT INTO error_records(category, signature, message, context, resolution, verified, occurrences, first_seen, last_seen)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
                ON CONFLICT(category, signature) DO UPDATE SET
                    occurrences = occurrences + 1,
                    last_seen = excluded.last_seen,
                    message = excluded.message,
                    context = CASE WHEN excluded.context != '' THEN excluded.context ELSE context END,
                    resolution = CASE WHEN excluded.resolution != '' THEN excluded.resolution ELSE resolution END,
                    verified = CASE WHEN excluded.verified = 1 THEN 1 ELSE verified END
                """,
                (category, signature, str(message)[:500], str(context)[:500], str(resolution)[:800], 1 if verified else 0, now, now),
            )
            row = db.execute(
                "SELECT * FROM error_records WHERE category=? AND signature=?",
                (category, signature),
            ).fetchone()
            db.commit()
        return dict(row) if row else {}

    def find_error_records(self, query: str = "", category: str | None = None, limit: int = 8) -> list[dict]:
        with self._lock, self._db_ctx() as db:
            if category:
                rows = db.execute(
                    "SELECT * FROM error_records WHERE category=? ORDER BY verified DESC, occurrences DESC, last_seen DESC LIMIT ?",
                    (category, max(1, limit)),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM error_records ORDER BY verified DESC, occurrences DESC, last_seen DESC LIMIT ?",
                    (max(1, limit * 3),),
                ).fetchall()
        records = [dict(r) for r in rows]
        if not query.strip():
            return records[:limit]
        scored = [
            (phrase_similarity(query, f"{r['category']} {r['message']} {r['context']} {r['resolution']}"), r)
            for r in records
        ]
        scored.sort(key=lambda t: (t[1]["verified"], t[0]), reverse=True)
        return [r for s, r in scored[:limit] if s >= 0.12 or not category]

    def save_session(self, summary: str, language: str = "", metadata: dict | None = None) -> None:
        with self._lock, self._db_ctx() as db:
            db.execute(
                "INSERT INTO sessions(started_at,ended_at,summary,language,metadata) "
                "VALUES(?,?,?,?,?)",
                (datetime.now().strftime("%Y-%m-%d"), datetime.now().strftime("%Y-%m-%d"),
                 summary[:280], language, json.dumps(metadata or {}, ensure_ascii=False)),
            )
            db.commit()

    def latest_sessions(self, limit: int = 3) -> list[dict]:
        with self._lock, self._db_ctx() as db:
            return [dict(row) for row in db.execute(
                "SELECT * FROM sessions ORDER BY id DESC LIMIT ?", (max(1, limit),)
            )]
