"""Centralized RBAC permission policy, security audit logging, and resource budgeting."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.runtime_paths import LOG_DIR, ensure_runtime_dirs

AUDIT_LOG = LOG_DIR / "security_audit.log"

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "read_only": frozenset({"read", "inspect", "status", "search"}),
    "standard": frozenset({"read", "inspect", "status", "search", "write_memory", "open_app", "automate_ui"}),
    "admin": frozenset({"read", "inspect", "status", "search", "write_memory", "open_app", "automate_ui", "install", "git_push", "power", "hardware_io", "external_api"}),
}


class SecurityManager:
    """Enforces role-based permissions and writes tamper-friendly JSONL audit entries."""

    def __init__(self, audit_log: Path | None = None, default_role: str = "standard"):
        ensure_runtime_dirs()
        self.audit_log = Path(audit_log or AUDIT_LOG)
        self._default_role = default_role if default_role in ROLE_PERMISSIONS else "standard"
        self._revoked: set[str] = set()
        self._lock = threading.Lock()

    def is_allowed(self, permission: str, *, role: str | None = None) -> bool:
        perm = str(permission or "").strip().lower()
        eff_role = (role or self._default_role).strip().lower()
        if perm in self._revoked:
            self.audit(action="permission_check", resource=perm, role=eff_role, allowed=False, reason="revoked")
            return False
        allowed = perm in ROLE_PERMISSIONS.get(eff_role, frozenset())
        self.audit(action="permission_check", resource=perm, role=eff_role, allowed=allowed)
        return allowed

    def revoke(self, permission: str) -> None:
        with self._lock:
            self._revoked.add(str(permission or "").strip().lower())
        self.audit(action="permission_revoked", resource=permission, role="admin", allowed=True)

    def restore(self, permission: str) -> None:
        with self._lock:
            self._revoked.discard(str(permission or "").strip().lower())
        self.audit(action="permission_restored", resource=permission, role="admin", allowed=True)

    def audit(
        self,
        *,
        action: str,
        resource: str = "",
        role: str = "standard",
        allowed: bool = True,
        reason: str = "",
    ) -> None:
        rec = {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "action": action,
            "resource": resource,
            "role": role,
            "allowed": bool(allowed),
            "reason": reason,
        }
        try:
            self.audit_log.parent.mkdir(parents=True, exist_ok=True)
            with self._lock, open(self.audit_log, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass

    @staticmethod
    def resource_budget() -> dict[str, Any]:
        """Return live memory/CPU health guidance for this host."""
        import psutil
        vm = psutil.virtual_memory()
        avail_gb = round(vm.available / (1024 ** 3), 2)
        total_gb = round(vm.total / (1024 ** 3), 2)
        return {
            "ram_available_gb": avail_gb,
            "ram_total_gb": total_gb,
            "ram_used_percent": vm.percent,
            "low_memory_mode": avail_gb < 0.75,
            "recommendation": (
                "Keep heavy local ML models disabled to avoid swapping."
                if avail_gb < 0.75
                else "Normal headroom."
            ),
        }
