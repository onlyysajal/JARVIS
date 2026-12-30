"""Lightweight online reinforcement-feedback & mistake-avoidance engine for SUKUNA.

Uses an SQLite FTS5 keyword-indexed experience store + exponential moving average
(EMA) action reward scores — runs in <2 ms on CPU with zero GPU or heavy ML deps.
Never silently rewrites SUKUNA's own Python source code.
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
from core.runtime_paths import RUNTIME_DIR, ensure_runtime_dirs

RL_DB_PATH = RUNTIME_DIR / "rl_feedback.sqlite3"
_ALPHA = 0.35  # EMA learning rate for action policy value updates


class RLFeedbackEngine:
    """Tracks mistakes, user corrections, rewards, and keyword-indexed behavioral lessons."""

    def __init__(self, db_path: Path | None = None):
        ensure_runtime_dirs()
        self.db_path = Path(db_path or RL_DB_PATH)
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
                CREATE TABLE IF NOT EXISTS lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    intent_key TEXT NOT NULL,
                    mistake TEXT NOT NULL,
                    correction TEXT NOT NULL,
                    keywords TEXT NOT NULL,
                    reward REAL NOT NULL DEFAULT -1.0,
                    occurrences INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL,
                    UNIQUE(intent_key, mistake)
                );

                CREATE TABLE IF NOT EXISTS action_values (
                    intent_key TEXT NOT NULL,
                    action_choice TEXT NOT NULL,
                    q_value REAL NOT NULL DEFAULT 0.0,
                    pulls INTEGER NOT NULL DEFAULT 0,
                    last_reward REAL NOT NULL DEFAULT 0.0,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(intent_key, action_choice)
                );
                """
            )
            try:
                db.executescript(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS lessons_fts USING fts5(
                        intent_key, mistake, correction, keywords,
                        content='lessons', content_rowid='id'
                    );
                    CREATE TRIGGER IF NOT EXISTS lessons_ai AFTER INSERT ON lessons BEGIN
                        INSERT INTO lessons_fts(rowid, intent_key, mistake, correction, keywords)
                        VALUES (new.id, new.intent_key, new.mistake, new.correction, new.keywords);
                    END;
                    CREATE TRIGGER IF NOT EXISTS lessons_ad AFTER DELETE ON lessons BEGIN
                        INSERT INTO lessons_fts(lessons_fts, rowid, intent_key, mistake, correction, keywords)
                        VALUES ('delete', old.id, old.intent_key, old.mistake, old.correction, old.keywords);
                    END;
                    CREATE TRIGGER IF NOT EXISTS lessons_au AFTER UPDATE ON lessons BEGIN
                        INSERT INTO lessons_fts(lessons_fts, rowid, intent_key, mistake, correction, keywords)
                        VALUES ('delete', old.id, old.intent_key, old.mistake, old.correction, old.keywords);
                        INSERT INTO lessons_fts(rowid, intent_key, mistake, correction, keywords)
                        VALUES (new.id, new.intent_key, new.mistake, new.correction, new.keywords);
                    END;
                    """
                )
            except sqlite3.OperationalError:
                pass
            db.commit()

    def _update_q(self, db: sqlite3.Connection, intent_key: str, action_choice: str, reward: float) -> float:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        row = db.execute(
            "SELECT q_value, pulls FROM action_values WHERE intent_key=? AND action_choice=?",
            (intent_key, action_choice),
        ).fetchone()
        if row:
            q_new = round((1.0 - _ALPHA) * float(row["q_value"]) + _ALPHA * float(reward), 4)
            pulls = int(row["pulls"]) + 1
        else:
            q_new = round(float(reward), 4)
            pulls = 1
        db.execute(
            """
            INSERT INTO action_values(intent_key, action_choice, q_value, pulls, last_reward, updated_at)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(intent_key, action_choice) DO UPDATE SET
                q_value=excluded.q_value,
                pulls=excluded.pulls,
                last_reward=excluded.last_reward,
                updated_at=excluded.updated_at
            """,
            (intent_key, action_choice, q_new, pulls, float(reward), now),
        )
        return q_new

    def record_mistake(
        self,
        mistake: str,
        correction: str,
        *,
        intent_key: str = "general",
        action_choice: str = "",
        reward: float = -1.0,
    ) -> dict[str, Any]:
        """Record a user-corrected mistake so SUKUNA retrieves this lesson before repeating it."""
        m = str(mistake or "").strip()[:300]
        c = str(correction or "").strip()[:400]
        if not m or not c:
            return {"ok": False, "error": "Both mistake and correction are required."}
        intent = str(intent_key or "general").strip().lower()[:60]
        kws = " ".join(sorted(set(tokenize(f"{intent} {m} {c}"))))
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        q_val = None
        with self._lock, closing(self._connect()) as db:
            db.execute(
                """
                INSERT INTO lessons(intent_key, mistake, correction, keywords, reward, occurrences, updated_at)
                VALUES (?,?,?,?,?,1,?)
                ON CONFLICT(intent_key, mistake) DO UPDATE SET
                    correction=excluded.correction,
                    keywords=excluded.keywords,
                    reward=excluded.reward,
                    occurrences=occurrences + 1,
                    updated_at=excluded.updated_at
                """,
                (intent, m, c, kws, float(reward), now),
            )
            if action_choice:
                q_val = self._update_q(db, intent, action_choice.strip().lower(), reward)
            db.commit()
        return {"ok": True, "intent_key": intent, "keywords": kws, "q_value": q_val}

    def record_reward(self, intent_key: str, action_choice: str, reward: float = 1.0) -> dict[str, Any]:
        """Reinforce a successful action choice (positive reward) or penalize failure."""
        intent = str(intent_key or "general").strip().lower()[:60]
        choice = str(action_choice or "").strip().lower()[:80]
        if not choice:
            return {"ok": False, "error": "action_choice required."}
        with self._lock, closing(self._connect()) as db:
            q_val = self._update_q(db, intent, choice, float(reward))
            db.commit()
        return {"ok": True, "intent_key": intent, "action_choice": choice, "q_value": q_val}

    def best_action(self, intent_key: str, candidates: list[str]) -> str | None:
        """Pick the highest-reward learned action among *candidates* (falls back to first)."""
        if not candidates:
            return None
        intent = str(intent_key or "general").strip().lower()[:60]
        with self._lock, closing(self._connect()) as db:
            rows = db.execute(
                "SELECT action_choice, q_value FROM action_values WHERE intent_key=?",
                (intent,),
            ).fetchall()
        scores = {r["action_choice"]: float(r["q_value"]) for r in rows}
        return max(candidates, key=lambda c: scores.get(c.strip().lower(), 0.0))

    def retrieve_lessons(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        """Fast FTS5 keyword lookup — retrieves ONLY relevant lessons without scanning all history."""
        toks = tokenize(str(query or ""))
        if not toks:
            return []
        fts_query = " OR ".join(f'"{t}"' for t in toks[:8])
        with self._lock, closing(self._connect()) as db:
            try:
                rows = db.execute(
                    """
                    SELECT l.intent_key, l.mistake, l.correction, l.reward, l.occurrences, l.updated_at
                    FROM lessons_fts
                    JOIN lessons l ON l.id = lessons_fts.rowid
                    WHERE lessons_fts MATCH ?
                    ORDER BY l.occurrences DESC, l.updated_at DESC
                    LIMIT ?
                    """,
                    (fts_query, max(1, min(15, limit))),
                ).fetchall()
            except sqlite3.OperationalError:
                rows = []
        return [dict(r) for r in rows]

    def format_lessons_for_prompt(self, query: str, limit: int = 4) -> str:
        lessons = self.retrieve_lessons(query, limit=limit)
        if not lessons:
            return ""
        lines = [
            f"- Avoid: {r['mistake']} -> Do instead: {r['correction']} (seen {r['occurrences']}x)"
            for r in lessons
        ]
        return "[LEARNED FROM PAST MISTAKES]\n" + "\n".join(lines)

    def stats(self) -> dict[str, Any]:
        with self._lock, closing(self._connect()) as db:
            lessons_n = db.execute("SELECT COUNT(*) AS c FROM lessons").fetchone()["c"]
            actions_n = db.execute("SELECT COUNT(*) AS c FROM action_values").fetchone()["c"]
            top = [
                dict(r)
                for r in db.execute(
                    "SELECT intent_key, action_choice, q_value, pulls FROM action_values ORDER BY q_value DESC LIMIT 10"
                ).fetchall()
            ]
        return {"lessons_count": lessons_n, "policy_entries": actions_n, "top_actions": top, "db_path": str(self.db_path)}


RL_ENGINE = RLFeedbackEngine()
