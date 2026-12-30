"""Automatic restore points, code-diff viewer (unified & side-by-side), and safe rollback.

Works seamlessly even when Git is NOT initialized by snapshotting target files
plus SHA-256 manifests under runtime/checkpoints/<checkpoint_id>/.
Never silently overwrites newer user edits during restoration.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import shutil
import sqlite3
import subprocess
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.dev_event_bus import EVENT_BUS, DevEventBus
from core.runtime_paths import RUNTIME_DIR, ensure_runtime_dirs

CHECKPOINT_ROOT = RUNTIME_DIR / "checkpoints"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git_head(project_root: Path) -> str:
    if not (project_root / ".git").exists():
        return ""
    try:
        r = subprocess.run(
            ["git", "-C", str(project_root), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


class CheckpointManager:
    """Manages snapshots, unified/side-by-side diffs, safe restores, and audit history."""

    def __init__(self, root_dir: Path | None = None, bus: DevEventBus | None = None):
        ensure_runtime_dirs()
        self.root_dir = Path(root_dir or CHECKPOINT_ROOT)
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root_dir / "audit.sqlite3"
        self.bus = bus or EVENT_BUS
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self) -> None:
        with closing(self._connect()) as db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS checkpoints (
                    checkpoint_id TEXT PRIMARY KEY,
                    project_root TEXT NOT NULL,
                    task_name TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    git_head TEXT NOT NULL,
                    files_json TEXT NOT NULL,
                    approved INTEGER NOT NULL DEFAULT 1,
                    verification TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    restored_at TEXT NOT NULL DEFAULT ''
                )
                """
            )
            db.commit()

    def create_checkpoint(
        self,
        project_root: str | Path,
        files: list[str | Path],
        *,
        task_name: str,
        reason: str = "Pre-modification safety checkpoint",
        approved: bool = True,
    ) -> dict[str, Any]:
        proj = Path(project_root).resolve()
        cid = f"cp_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
        snap_dir = self.root_dir / cid
        snap_dir.mkdir(parents=True, exist_ok=True)

        manifest: list[dict[str, Any]] = []
        for raw in files:
            p = Path(raw)
            full = (p if p.is_absolute() else (proj / p)).resolve()
            rel = str(full.relative_to(proj)) if full.is_relative_to(proj) else full.name
            if full.is_file():
                raw_bytes = full.read_bytes()
                dst = snap_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(raw_bytes)
                manifest.append({
                    "path": str(full),
                    "rel": rel,
                    "existed": True,
                    "orig_sha256": _sha256_bytes(raw_bytes),
                    "size": len(raw_bytes),
                    "after_sha256": "",
                })
            else:
                manifest.append({
                    "path": str(full),
                    "rel": rel,
                    "existed": False,
                    "orig_sha256": "",
                    "size": 0,
                    "after_sha256": "",
                })

        created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        git_head = _git_head(proj)
        with closing(self._connect()) as db:
            db.execute(
                "INSERT INTO checkpoints(checkpoint_id,project_root,task_name,reason,git_head,files_json,approved,verification,created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (cid, str(proj), task_name, reason, git_head, json.dumps(manifest), 1 if approved else 0, "pending", created_at),
            )
            db.commit()

        self.bus.emit(
            "checkpoint", "created",
            status="completed", actor="checkpoint_manager", project=str(proj), target=cid,
            detail={"task": task_name, "files_count": len(manifest), "git_head": git_head},
        )
        return {
            "ok": True,
            "checkpoint_id": cid,
            "project_root": str(proj),
            "task_name": task_name,
            "git_head": git_head,
            "files": manifest,
            "created_at": created_at,
        }

    def mark_after_hashes(self, checkpoint_id: str, verification: str = "verified") -> dict[str, Any]:
        """Record post-edit file hashes so restore can detect later external user edits."""
        rec = self.get_checkpoint(checkpoint_id)
        if not rec:
            return {"ok": False, "error": f"Unknown checkpoint: {checkpoint_id}"}
        files = rec["files"]
        for item in files:
            p = Path(item["path"])
            item["after_sha256"] = _sha256_bytes(p.read_bytes()) if p.is_file() else ""
        with closing(self._connect()) as db:
            db.execute(
                "UPDATE checkpoints SET files_json=?, verification=? WHERE checkpoint_id=?",
                (json.dumps(files), verification, checkpoint_id),
            )
            db.commit()
        return {"ok": True, "checkpoint_id": checkpoint_id, "verification": verification}

    def get_checkpoint(self, checkpoint_id: str) -> dict[str, Any] | None:
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM checkpoints WHERE checkpoint_id=?", (checkpoint_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["files"] = json.loads(d.pop("files_json"))
        d["approved"] = bool(d["approved"])
        return d

    def list_checkpoints(self, limit: int = 30, query: str = "") -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT * FROM checkpoints ORDER BY created_at DESC LIMIT ?", (max(1, min(200, limit)),)).fetchall()
        out = []
        q = str(query or "").strip().lower()
        for r in rows:
            d = dict(r)
            d["files"] = json.loads(d.pop("files_json"))
            d["approved"] = bool(d["approved"])
            if q and q not in (d["task_name"] + " " + d["reason"] + " " + d["checkpoint_id"]).lower():
                continue
            out.append(d)
        return out

    def diff_checkpoint(self, checkpoint_id: str, rel_file: str | None = None) -> dict[str, Any]:
        """Return real unified diff + structured side-by-side rows for a checkpoint."""
        rec = self.get_checkpoint(checkpoint_id)
        if not rec:
            return {"ok": False, "error": f"Unknown checkpoint: {checkpoint_id}"}
        snap_dir = self.root_dir / checkpoint_id
        diffs: list[dict[str, Any]] = []

        for item in rec["files"]:
            if rel_file and item["rel"] != rel_file and item["path"] != rel_file:
                continue
            snap_file = snap_dir / item["rel"]
            cur_file = Path(item["path"])
            old_text = snap_file.read_text(encoding="utf-8", errors="replace") if (item["existed"] and snap_file.is_file()) else ""
            new_text = cur_file.read_text(encoding="utf-8", errors="replace") if cur_file.is_file() else ""
            old_lines = old_text.splitlines()
            new_lines = new_text.splitlines()

            unified = list(difflib.unified_diff(
                old_lines, new_lines,
                fromfile=f"checkpoint:{item['rel']}",
                tofile=f"current:{item['rel']}",
                lineterm="",
            ))
            added = sum(1 for ln in unified if ln.startswith("+") and not ln.startswith("+++"))
            removed = sum(1 for ln in unified if ln.startswith("-") and not ln.startswith("---"))

            # Side-by-side line alignment via SequenceMatcher
            sm = difflib.SequenceMatcher(None, old_lines, new_lines)
            sbs_rows: list[dict[str, Any]] = []
            for tag, i1, i2, j1, j2 in sm.get_opcodes():
                if tag == "equal":
                    for k in range(i2 - i1):
                        sbs_rows.append({"kind": "same", "old_no": i1 + k + 1, "old": old_lines[i1 + k], "new_no": j1 + k + 1, "new": new_lines[j1 + k]})
                elif tag == "replace":
                    span = max(i2 - i1, j2 - j1)
                    for k in range(span):
                        sbs_rows.append({
                            "kind": "mod",
                            "old_no": (i1 + k + 1) if (i1 + k) < i2 else None,
                            "old": old_lines[i1 + k] if (i1 + k) < i2 else "",
                            "new_no": (j1 + k + 1) if (j1 + k) < j2 else None,
                            "new": new_lines[j1 + k] if (j1 + k) < j2 else "",
                        })
                elif tag == "delete":
                    for k in range(i2 - i1):
                        sbs_rows.append({"kind": "del", "old_no": i1 + k + 1, "old": old_lines[i1 + k], "new_no": None, "new": ""})
                elif tag == "insert":
                    for k in range(j2 - j1):
                        sbs_rows.append({"kind": "add", "old_no": None, "old": "", "new_no": j1 + k + 1, "new": new_lines[j1 + k]})

            diffs.append({
                "rel": item["rel"],
                "path": item["path"],
                "added": added,
                "removed": removed,
                "changed": bool(unified),
                "unified": "\n".join(unified[:400]),
                "side_by_side": sbs_rows[:250],
            })
        return {"ok": True, "checkpoint_id": checkpoint_id, "task_name": rec["task_name"], "files": diffs}

    def restore_checkpoint(
        self,
        checkpoint_id: str,
        *,
        rel_file: str | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """Restore file(s) from checkpoint while protecting newer user modifications."""
        rec = self.get_checkpoint(checkpoint_id)
        if not rec:
            return {"ok": False, "error": f"Unknown checkpoint: {checkpoint_id}"}
        snap_dir = self.root_dir / checkpoint_id
        restored: list[str] = []
        conflicts: list[str] = []

        for item in rec["files"]:
            if rel_file and item["rel"] != rel_file and item["path"] != rel_file:
                continue
            cur = Path(item["path"])
            cur_hash = _sha256_bytes(cur.read_bytes()) if cur.is_file() else ""
            after_hash = item.get("after_sha256") or ""
            if not force and after_hash and cur_hash != after_hash:
                conflicts.append(item["rel"])
                continue
            if item["existed"]:
                snap_file = snap_dir / item["rel"]
                if snap_file.is_file():
                    cur.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(snap_file, cur)
                    restored.append(item["rel"])
            else:
                if cur.is_file():
                    cur.unlink()
                    restored.append(f"removed:{item['rel']}")

        if restored:
            with closing(self._connect()) as db:
                db.execute(
                    "UPDATE checkpoints SET restored_at=? WHERE checkpoint_id=?",
                    (datetime.now(timezone.utc).isoformat(timespec="seconds"), checkpoint_id),
                )
                db.commit()
        status = "failed" if (conflicts and not restored) else "completed"
        self.bus.emit(
            "checkpoint", "restored",
            status=status, actor="checkpoint_manager", project=rec["project_root"], target=checkpoint_id,
            detail={"restored": restored, "conflicts": conflicts},
        )
        return {"ok": not (conflicts and not restored), "checkpoint_id": checkpoint_id, "restored": restored, "conflicts": conflicts}


CHECKPOINT_MANAGER = CheckpointManager()
