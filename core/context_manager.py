"""Long-context summarization and bounded cross-session state."""

from __future__ import annotations

from collections import deque
from datetime import datetime
from threading import RLock

from core import gemini


class ConversationContext:
    def __init__(self, max_turn_chars: int = 10_000, summary_chars: int = 2_400):
        self.max_turn_chars = max_turn_chars
        self.summary_chars = summary_chars
        self.summary = ""
        self.turns: deque[tuple[str, str]] = deque()
        self._lock = RLock()
        self._last_summary_len = 0

    def add(self, role: str, text: str) -> None:
        text = str(text or "").strip()
        if not text:
            return
        with self._lock:
            self.turns.append((role, text[-self.max_turn_chars:]))
            while sum(len(text) for _, text in self.turns) > self.max_turn_chars:
                self.turns.popleft()

    def dynamic_prompt(self) -> str:
        with self._lock:
            recent = "\n".join(
                f"{role.upper()}: {text}" for role, text in list(self.turns)[-12:]
            )
        return (
            (f"Conversation summary:\n{self.summary}\n\n" if self.summary else "")
            + (f"Recent turns:\n{recent}" if recent else "")
        )

    @staticmethod
    def _local_extractive_summary(lines: list[tuple[str, str]], limit: int) -> str:
        """Zero-latency offline summary fallback when API summarization times out."""
        picked: list[str] = []
        keywords = ("file", "path", "error", "fix", "build", "apk", "port", "http", "call", "decid", "prefer", "name", "project", "d:\\", "c:\\")
        for role, text in lines:
            one = " ".join(text.split())
            if not one:
                continue
            low = one.lower()
            if len(one) >= 24 and (any(k in low for k in keywords) or role.lower() == "user"):
                picked.append(f"- {role.upper()}: {one[:160]}")
        if not picked:
            picked = [f"- {r.upper()}: {' '.join(t.split())[:140]}" for r, t in lines[-8:]]
        out = "\n".join(picked[-14:])
        return out[:limit]

    def summarize_if_needed(self, threshold_chars: int = 7_500) -> str:
        with self._lock:
            snapshot = list(self.turns)
            joined = "\n".join(text for _, text in snapshot)
            if len(joined) < threshold_chars:
                return self.summary
            if self.summary and abs(len(joined) - self._last_summary_len) < 1_500:
                return self.summary
            payload = joined[-threshold_chars:]
        prompt = (
            "Summarize this conversation for future turns. Preserve names, decisions, "
            "unresolved tasks, preferences, project paths, and exact technical details. "
            "Return only a compact bullet summary.\n\n" + payload
        )
        result = gemini.text(
            prompt,
            tier=gemini.SMART,
            timeout_ms=12_000,
            default="",
        )
        if not result:
            result = self._local_extractive_summary(snapshot, self.summary_chars)
        if result:
            with self._lock:
                self.summary = result[:self.summary_chars]
                self._last_summary_len = len(joined)
                while len("\n".join(text for _, text in self.turns)) > self.max_turn_chars // 2:
                    if not self.turns:
                        break
                    self.turns.popleft()
        return self.summary

    def state(self) -> dict:
        with self._lock:
            return {
                "summary": self.summary,
                "turn_count": len(self.turns),
                "updated_at": datetime.now().isoformat(timespec="seconds"),
            }
