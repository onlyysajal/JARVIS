"""Persistent active-task state so SUKUNA never forgets what he is doing across
Gemini Live reconnects or app restarts.

Stores only compact non-secret working context in `runtime/active_task_state.json`:
current workspace, project path, active goal, recent files edited, last action/result,
next step, and last 8 short conversation turns.
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any

from core.runtime_paths import RUNTIME_DIR

STATE_FILE = RUNTIME_DIR / "active_task_state.json"

_SECRET_RE = re.compile(
    r"(?:\bAIza[0-9A-Za-z\-_]{16,}\b|\bgh[pousr]_[0-9A-Za-z]{16,}\b|\bsk-[0-9A-Za-z]{16,}\b"
    r"|\bAC[0-9a-fA-F]{32}\b|\b(?:api[_ -]?key|auth[_ -]?token|password|passwd|secret|otp|cvv)\s*[:=]\s*\S+)",
    re.IGNORECASE,
)


def _clean(text: str, limit: int = 200) -> str:
    s = _SECRET_RE.sub("[REDACTED]", str(text or "").strip())
    s = re.sub(r"\s+", " ", s)
    return s[:limit] + ("..." if len(s) > limit else "")


class ActiveTaskState:
    def __init__(self, path: Path | None = None):
        self._path = Path(path) if path else STATE_FILE
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._state = self._load()

    def _default(self) -> dict[str, Any]:
        return {
            "workspace_id": "",
            "project_root": "",
            "current_goal": "",
            "last_action": "",
            "last_status": "",
            "next_step": "",
            "recent_files": [],
            "recent_turns": [],
            "updated_at": "",
        }

    def _load(self) -> dict[str, Any]:
        base = self._default()
        if self._path.is_file():
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    base.update({k: v for k, v in data.items() if k in base})
            except Exception:
                pass
        return base

    def _save(self) -> None:
        self._state["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        try:
            self._path.write_text(json.dumps(self._state, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def update(
        self,
        *,
        workspace_id: str | None = None,
        project_root: str | None = None,
        current_goal: str | None = None,
        last_action: str | None = None,
        last_status: str | None = None,
        next_step: str | None = None,
        file_touched: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if workspace_id:
                self._state["workspace_id"] = _clean(workspace_id, 64)
            if project_root:
                self._state["project_root"] = _clean(project_root, 240)
            if current_goal:
                self._state["current_goal"] = _clean(current_goal, 220)
            if last_action:
                self._state["last_action"] = _clean(last_action, 160)
            if last_status:
                self._state["last_status"] = _clean(last_status, 180)
            if next_step is not None:
                self._state["next_step"] = _clean(next_step, 180)
            if file_touched:
                ft = _clean(file_touched, 180)
                rf = [x for x in self._state.get("recent_files", []) if x != ft]
                rf.insert(0, ft)
                self._state["recent_files"] = rf[:10]
            self._save()
            return dict(self._state)

    def record_turn(self, role: str, text: str) -> None:
        t = _clean(text, 160)
        if not t:
            return
        with self._lock:
            turns = list(self._state.get("recent_turns", []))
            turns.append(f"{role.upper()}: {t}")
            self._state["recent_turns"] = turns[-8:]
            self._save()

    def clear(self) -> None:
        with self._lock:
            self._state = self._default()
            self._save()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def format_prompt_block(self) -> str:
        with self._lock:
            st = self._state
            has_any = any(st.get(k) for k in ("project_root", "current_goal", "last_action", "recent_turns"))
            if not has_any:
                return ""
            lines = ["[ACTIVE_WORK_STATE — continue seamlessly across reconnects/restarts]"]
            if st.get("workspace_id") or st.get("project_root"):
                lines.append(f"Project: {st.get('workspace_id') or '-'} ({st.get('project_root') or '-'})")
            if st.get("current_goal"):
                lines.append(f"Goal: {st['current_goal']}")
            if st.get("last_action"):
                lines.append(f"Last action: {st['last_action']} -> {st.get('last_status') or '-'}")
            if st.get("next_step"):
                lines.append(f"Next step: {st['next_step']}")
            if st.get("recent_files"):
                lines.append("Recent files: " + ", ".join(st["recent_files"][:6]))
            if st.get("recent_turns"):
                lines.append("Recent conversation:")
                for ln in st["recent_turns"][-6:]:
                    lines.append("  " + ln)
            return "\n".join(lines) + "\n"


ACTIVE_TASK_STATE = ActiveTaskState()
