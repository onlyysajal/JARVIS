"""Adaptive error categorization, troubleshooting recall, and recovery history.

Safety invariant:
  • Records diagnostics and verified troubleshooting procedures in SQLite memory.
  • NEVER modifies or rewrites SUKUNA's own production source code automatically.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from memory.sqlite_store import SQLiteMemoryStore

_CATEGORIES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("network", ("timeout", "timed out", "getaddrinfo", "connection refused", "connectionreset", "network", "dns", "ssl", "socket")),
    ("missing_dependency", ("modulenotfounderror", "importerror", "no module named", "not recognized as an internal", "command not found")),
    ("permission", ("permissionerror", "access is denied", "unauthorized", "forbidden", "401", "403", "elevation")),
    ("audio_device", ("sounddevice", "portaudio", "sample rate", "microphone", "input device", "output device", "wasapi")),
    ("syntax_or_config", ("syntaxerror", "jsondecodeerror", "invalid_argument", "keyerror", "config", "malformed")),
    ("resource", ("memoryerror", "out of memory", "disk full", "no space left", "quota", "429", "rate limit")),
    ("file_io", ("filenotfounderror", "no such file", "directory not empty", "sharing violation")),
)

_DEFAULT_SUGGESTIONS: dict[str, str] = {
    "network": "Check internet connectivity, DNS resolution, proxy/VPN settings, and retry with backoff.",
    "missing_dependency": "Verify the active Python interpreter/PATH and install the missing package from a trusted source.",
    "permission": "Inspect file/folder ACLs or request user approval before retrying with elevated access.",
    "audio_device": "Check Windows default mic/speakers, sample rate compatibility, and verify no other app locks the device.",
    "syntax_or_config": "Validate JSON/config syntax and review recent configuration changes before restarting.",
    "resource": "Free RAM/disk or wait for rate-limit cooldown before retrying heavy tasks.",
    "file_io": "Confirm the target path exists and is not locked by another process.",
    "unknown": "Inspect runtime/logs/sukuna_service.log and capture the full traceback before attempting a fix.",
}


def categorize_error(message: str) -> str:
    low = str(message or "").lower()
    for cat, keywords in _CATEGORIES:
        if any(kw in low for kw in keywords):
            return cat
    return "unknown"


def error_signature(message: str) -> str:
    """Normalize variable numbers/paths/hex addresses into a stable signature."""
    norm = str(message or "").lower().strip()
    norm = re.sub(r"0x[0-9a-f]+", "<addr>", norm)
    norm = re.sub(r"\d+", "<n>", norm)
    norm = re.sub(r"[a-z]:\\[^\s'\"]+", "<path>", norm)
    norm = re.sub(r"\s+", " ", norm)[:240]
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:16]


class ErrorRecoveryEngine:
    def __init__(self, store: SQLiteMemoryStore):
        self.store = store

    def analyze_and_record(self, message: str, context: str = "") -> dict[str, Any]:
        """Categorize, persist, and match prior verified troubleshooting records."""
        category = categorize_error(message)
        sig = error_signature(message)
        rec = self.store.record_error(
            category=category,
            signature=sig,
            message=message,
            context=context,
        )
        prior = [
            r for r in self.store.find_error_records(query=message, category=category, limit=5)
            if r.get("verified") or r.get("resolution")
        ]
        recommendation = (
            prior[0]["resolution"]
            if prior
            else _DEFAULT_SUGGESTIONS.get(category, _DEFAULT_SUGGESTIONS["unknown"])
        )
        return {
            "category": category,
            "signature": sig,
            "occurrences": rec.get("occurrences", 1),
            "known_verified_fixes": [
                {
                    "message": r["message"][:160],
                    "resolution": r["resolution"],
                    "verified": bool(r["verified"]),
                    "occurrences": r["occurrences"],
                }
                for r in prior[:3]
            ],
            "recommended_action": recommendation,
            "auto_code_edit_allowed": False,
        }

    def save_resolution(
        self,
        message: str,
        resolution: str,
        *,
        context: str = "",
        verified: bool = True,
    ) -> dict[str, Any]:
        category = categorize_error(message)
        sig = error_signature(message)
        return self.store.record_error(
            category=category,
            signature=sig,
            message=message,
            context=context,
            resolution=resolution,
            verified=verified,
        )

    def lookup(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        cat = categorize_error(query) if query.strip() else None
        rows = self.store.find_error_records(query=query, category=cat if cat != "unknown" else None, limit=limit)
        if not rows and cat and cat != "unknown":
            rows = self.store.find_error_records(query=query, category=None, limit=limit)
        return rows
