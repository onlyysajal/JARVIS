"""Long-context summarization and bounded cross-session state."""

from __future__ import annotations

from collections import deque
from datetime import datetime
from threading import RLock

from core import gemini


class ConversationContext:
    def __init__(self, max_turn_chars: int = 12_000, summary_chars: int = 2_400):
        self.max_turn_chars = max_turn_chars
        self.summary_chars = summary_chars
        self.summary = ""
        self.turns: deque[tuple[str, str]] = deque()
        self._lock = RLock()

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

    def summarize_if_needed(self, threshold_chars: int = 9_000) -> str:
        with self._lock:
            joined = "\n".join(text for _, text in self.turns)
            if len(joined) < threshold_chars:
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
            timeout_ms=20_000,
            default="",
        )
        if result:
            with self._lock:
                self.summary = result[:self.summary_chars]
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
