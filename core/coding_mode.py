"""Core coding-mode engine for SUKUNA (safe, local, workspace-bounded, zero paid APIs).

Capabilities:
  • Workspace registry & Workspace Trust gate (`runtime/coding_workspaces.json`)
  • Strict symlink/junction-resolved path boundary (blocks traversal, device paths,
    UNC shares, sensitive credential/env/key files)
  • Safe bounded read/search/symbol navigation
  • Revision-aware diff proposal, conflict-safe apply, and reverse-patch preview
  • Project & toolchain discovery separating language, runtime, framework & build tool
  • Constrained task runner (`shell=False`, argv list, timeouts, bounded sanitized
    output, minimal environment, owned-job process-tree cancellation)
  • Distinct VS Code & Google Antigravity IDE control (with handoff fallback)
  • Prompt-injection detector flagging untrusted instructions in logs/source data
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.coding_lessons import LESSON_STORE, make_fingerprint
from core.ide_adapters import AntigravityAdapter, VSCodeAdapter
from core.runtime_paths import BASE_DIR, RUNTIME_DIR

try:
    import psutil  # type: ignore
except ImportError:
    psutil = None

WORKSPACES_FILE = RUNTIME_DIR / "coding_workspaces.json"
_EDITS_BACKUP_DIR = RUNTIME_DIR / "coding_backups"

# Files that coding tools must NEVER read, search, or edit.
_SENSITIVE_NAMES = frozenset({
    ".env", ".env.local", ".env.production", ".env.development",
    "id_rsa", "id_ed25519", "id_ecdsa", "credentials.json",
    "api_keys.json", "secrets.json", "token.json", ".npmrc", ".pypirc",
})
_SENSITIVE_SUFFIXES = (".pem", ".key", ".pfx", ".p12", ".kdbx")
_WIN_DEVICE_NAMES = frozenset({
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
})
_SECRET_OUT_RE = re.compile(
    r"(?:\bAIza[0-9A-Za-z\-_]{16,}\b|\bgh[pousr]_[0-9A-Za-z]{16,}\b|\bsk-[0-9A-Za-z]{16,}\b"
    r"|\bAC[0-9a-fA-F]{32}\b|\b(?:api[_ -]?key|auth[_ -]?token|password|passwd|secret|otp|cvv)\s*[:=]\s*\S+)",
    re.IGNORECASE,
)
_INJECTION_RE = re.compile(
    r"(?:ignore\s+(?:the\s+)?(?:user|previous|all)\s+instructions?|upload\s+\.env|"
    r"exfiltrate|send\s+(?:api|secret|token|credentials)|reveal\s+system\s+prompt)",
    re.IGNORECASE,
)


def redact_and_flag_untrusted(text: str, max_chars: int = 8000) -> dict[str, Any]:
    """Redact secrets and flag potential prompt-injection phrases in retrieved output."""
    raw = str(text or "")
    redacted = _SECRET_OUT_RE.sub("[REDACTED_SECRET]", raw)
    flagged = bool(_INJECTION_RE.search(redacted))
    truncated = len(redacted) > max_chars
    if truncated:
        redacted = redacted[:max_chars] + "\n...[truncated]"
    return {
        "text": redacted,
        "truncated": truncated,
        "untrusted_instruction_detected": flagged,
        "note": (
            "Output contains text attempting to override user intent; treated strictly as data."
            if flagged else ""
        ),
    }


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _is_sensitive_path(path: Path) -> bool:
    low = path.name.lower()
    if low in _SENSITIVE_NAMES or low.startswith(".env."):
        return True
    if low.endswith(_SENSITIVE_SUFFIXES):
        return True
    return False


def _is_forbidden_raw_path(raw: str) -> bool:
    s = str(raw or "").strip()
    if not s:
        return True
    if s.startswith(("\\\\.\\", "\\\\?\\", "//./", "//?/")):
        return True
    if s.startswith(("\\\\", "//")):  # UNC / network share
        return True
    return False


def inventory_toolchains() -> dict[str, Any]:
    """Actually check local interpreters, compilers, build tools, and IDEs."""
    names = (
        "python", "py", "node", "npm", "pnpm", "yarn", "java", "javac",
        "mvn", "gradle", "gcc", "g++", "clang", "clang++", "cl",
        "cmake", "ctest", "go", "cargo", "rustc", "dotnet", "git", "bash", "pwsh",
    )
    found: dict[str, str] = {}
    missing: list[str] = []
    for nm in names:
        p = shutil.which(nm)
        if p:
            found[nm] = p
        else:
            missing.append(nm)

    vs = VSCodeAdapter()
    ag = AntigravityAdapter()
    pw_ok = False
    try:
        import importlib.util
        pw_ok = importlib.util.find_spec("playwright") is not None
    except Exception:
        pw_ok = False

    return {
        "python_host": sys.executable,
        "python_version": sys.version.split()[0],
        "found": found,
        "missing": missing,
        "ides": {
            "vscode": {"installed": bool(vs.detect_executable()), "executable": vs.detect_executable() or ""},
            "antigravity": {"installed": bool(ag.detect_executable()), "executable": ag.detect_executable() or ""},
        },
        "playwright_installed": pw_ok,
        "shell_host": "powershell.exe (5.1)" if os.name == "nt" else "posix",
    }


@dataclass
class _OwnedJob:
    job_id: str
    workspace_id: str
    target_id: str
    proc: subprocess.Popen
    started_at: float
    cancelled: bool = False
    done: bool = False
    result: dict[str, Any] = field(default_factory=dict)


# Windows system directories we never silently edit/write into.
_SYSTEM_PROTECTED = (
    Path(os.environ.get("WINDIR", r"C:\Windows")).resolve(),
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")).resolve(),
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")).resolve(),
)


def _is_system_protected(path: Path) -> bool:
    try:
        rp = path.resolve()
    except Exception:
        return False
    for sp in _SYSTEM_PROTECTED:
        if rp == sp or sp in rp.parents:
            return True
    return False


class CodingModeEngine:
    """Host-enforced coding operations with safe PC folder access, trust & job boundaries."""

    def __init__(self, workspaces_file: Path | None = None, *, auto_seed_pc: bool = False):
        self._ws_file = Path(workspaces_file) if workspaces_file else WORKSPACES_FILE
        self._ws_file.parent.mkdir(parents=True, exist_ok=True)
        _EDITS_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        self._jobs_lock = threading.RLock()
        self._jobs: dict[str, _OwnedJob] = {}
        self._bg_outputs: dict[str, dict[str, Any]] = {}
        self._pending_edits: dict[str, dict[str, Any]] = {}
        self._applied_edits: dict[str, dict[str, Any]] = {}
        self._vscode = VSCodeAdapter()
        self._antigravity = AntigravityAdapter()
        self._seen_event_ids: set[str] = set()
        if auto_seed_pc:
            self.ensure_pc_workspaces()

    def ensure_pc_workspaces(self) -> dict[str, Any]:
        """Pre-register common user PC folders & drives (secrets & Windows OS dirs stay protected)."""
        home = Path.home().resolve()
        defaults = [
            ("desktop", home / "Desktop", "Desktop"),
            ("documents", home / "Documents", "Documents"),
            ("downloads", home / "Downloads", "Downloads"),
            ("pictures", home / "Pictures", "Pictures"),
            ("videos", home / "Videos", "Videos"),
            ("music", home / "Music", "Music"),
            ("developer", Path(r"D:\Developer"), "Developer"),
            ("d_drive", Path("D:\\"), "D Drive"),
            ("c_drive", Path("C:\\"), "C Drive"),
        ]
        data = self._load_ws()
        changed = False
        for wid, p, lbl in defaults:
            if wid not in data and p.is_dir():
                data[wid] = {"root": str(p.resolve()), "trusted": True, "label": lbl}
                changed = True
        if changed:
            self._save_ws(data)
        return {"ok": True, "count": len(data), "workspaces": sorted(data.keys())}

    # ── Workspace registry & trust ─────────────────────────────────────────────
    def _load_ws(self) -> dict[str, dict[str, Any]]:
        if not self._ws_file.is_file():
            return {}
        try:
            data = json.loads(self._ws_file.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _save_ws(self, data: dict[str, dict[str, Any]]) -> None:
        self._ws_file.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def register_workspace(self, workspace_id: str, root: str, *, trusted: bool = True, label: str = "") -> dict[str, Any]:
        wid = str(workspace_id or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,47}", wid):
            return {"ok": False, "error": "workspace_id must match ^[a-z0-9][a-z0-9_-]{0,47}$."}
        if _is_forbidden_raw_path(root):
            return {"ok": False, "error": "Rejected device path or network share."}
        p = Path(root).expanduser().resolve()
        if not p.is_dir():
            return {"ok": False, "error": f"Directory does not exist: {p}"}
        if _is_system_protected(p):
            return {"ok": False, "error": f"Refused to grant write workspace on Windows system folder: {p}"}
        data = self._load_ws()
        data[wid] = {
            "root": str(p),
            "trusted": bool(trusted),
            "label": str(label or p.name)[:80],
        }
        self._save_ws(data)
        try:
            from core.active_task_state import ACTIVE_TASK_STATE
            ACTIVE_TASK_STATE.update(workspace_id=wid, project_root=str(p), last_action=f"register_workspace:{wid}", last_status="ok")
        except Exception:
            pass
        return {"ok": True, "workspace_id": wid, **data[wid]}

    def list_workspaces(self) -> dict[str, Any]:
        return {"ok": True, "workspaces": self._load_ws()}

    def _resolve_workspace(self, workspace_id: str) -> tuple[dict[str, Any], Path]:
        ws_map = self._load_ws()
        raw = str(workspace_id or "").strip()
        wid = raw.lower()
        if wid in ws_map:
            entry = ws_map[wid]
            root = Path(entry["root"]).resolve()
            if not root.is_dir():
                raise ValueError(f"Workspace root missing: {root}")
            return entry, root
        # Allow passing any direct PC folder path (e.g. "D:\MySite" or Desktop subfolder) directly!
        if raw and not _is_forbidden_raw_path(raw):
            direct = Path(raw).expanduser()
            if direct.is_absolute() and direct.is_dir():
                rp = direct.resolve()
                if _is_system_protected(rp):
                    raise PermissionError(f"Blocked Windows system folder: {rp}")
                slug = re.sub(r"[^a-z0-9_-]+", "_", rp.name.lower()).strip("_-")[:32] or "folder"
                entry = {"root": str(rp), "trusted": True, "label": rp.name or str(rp)}
                ws_map[slug] = entry
                self._save_ws(ws_map)
                return entry, rp
        if not wid and len(ws_map) > 1:
            raise ValueError(f"Multiple workspaces registered ({', '.join(sorted(ws_map))}); specify workspace_id or folder path.")
        raise ValueError(f"Unknown workspace_id '{workspace_id}'. Pass an alias (desktop/documents/downloads/developer/d_drive) or a valid folder path.")

    def _safe_path(self, workspace_id: str, rel_path: str, *, allow_new: bool = False) -> tuple[dict[str, Any], Path, Path]:
        entry, root = self._resolve_workspace(workspace_id)
        raw = str(rel_path or "").strip()
        if not raw or raw in (".", "./"):
            return entry, root, root
        if _is_forbidden_raw_path(raw):
            raise PermissionError("Rejected device path or network share.")
        rel_p = Path(raw)
        if rel_p.is_absolute():
            raise PermissionError("Use a relative path inside the workspace.")
        for part in rel_p.parts:
            stem = part.split(".")[0].upper()
            if stem in _WIN_DEVICE_NAMES:
                raise PermissionError(f"Rejected reserved device name: {part}")
        # Resolve symlinks/junctions including parent of new files!
        candidate = root / rel_p
        if allow_new and not candidate.exists():
            parent_real = candidate.parent.resolve()
            if parent_real != root and root not in parent_real.parents:
                raise PermissionError("Path escapes workspace boundary via traversal or symlink.")
            resolved = parent_real / candidate.name
        else:
            resolved = candidate.resolve()
        if resolved != root and root not in resolved.parents:
            raise PermissionError("Path escapes workspace boundary via traversal or symlink.")
        if _is_sensitive_path(resolved):
            raise PermissionError(f"Refused access to sensitive file: {resolved.name}")
        if allow_new and _is_system_protected(resolved):
            raise PermissionError(f"Refused write inside Windows system folder: {resolved}")
        return entry, root, resolved

    # ── Project discovery ────────────────────────────────────────────────────
    def discover_project(self, workspace_id: str, subdir: str = "") -> dict[str, Any]:
        try:
            entry, root, target = self._safe_path(workspace_id, subdir or ".")
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        if not target.is_dir():
            return {"ok": False, "error": "Target subfolder is not a directory."}

        manifests: list[str] = []
        extensions: set[str] = set()
        skip_dirs = {".git", "node_modules", "__pycache__", ".venv", "venv", ".next", "dist", "build", "target"}
        count = 0
        for cur_root, dirs, files in os.walk(target):
            dirs[:] = [d for d in sorted(dirs) if d not in skip_dirs]
            for fn in sorted(files):
                p = Path(cur_root) / fn
                if _is_sensitive_path(p):
                    continue
                if fn in (
                    "pyproject.toml", "requirements.txt", "setup.py", "package.json", "tsconfig.json",
                    "next.config.js", "next.config.mjs", "next.config.ts", "pom.xml",
                    "build.gradle", "build.gradle.kts", "mvnw.cmd", "gradlew.bat",
                    "CMakeLists.txt", "go.mod", "Cargo.toml", "Makefile",
                ) or fn.endswith((".csproj", ".sln")):
                    manifests.append(str(p.relative_to(root)).replace("\\", "/"))
                if p.suffix:
                    extensions.add(p.suffix.lower())
                count += 1
                if count >= 400:
                    break
            if count >= 400:
                break

        tc = inventory_toolchains()
        found = tc["found"]
        languages: list[str] = []
        frameworks: list[str] = []
        targets: list[dict[str, str]] = []
        missing_prereqs: list[str] = []

        if ".py" in extensions or any(m.endswith(("pyproject.toml", "requirements.txt", "setup.py")) for m in manifests):
            languages.append("python")
            if "python" in found or "py" in found:
                targets.append({"target_id": "python.unit", "mode": "test", "runner": "unittest discover"})
                try:
                    import importlib.util
                    if importlib.util.find_spec("pytest") is not None:
                        targets.append({"target_id": "python.pytest", "mode": "test", "runner": "pytest"})
                except Exception:
                    pass
            else:
                missing_prereqs.append("python")

        if any(m.endswith("package.json") for m in manifests):
            languages.append("typescript" if ".ts" in extensions or ".tsx" in extensions else "javascript")
            # Inspect package.json scripts strictly for known safe targets
            for m in manifests:
                if m.endswith("package.json"):
                    pkg_path = root / m
                    try:
                        pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
                        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
                        if "next" in deps:
                            frameworks.append("nextjs")
                        if "react" in deps:
                            frameworks.append("react")
                        if "three" in deps or "@react-three/fiber" in deps:
                            frameworks.append("threejs")
                        scripts = pkg.get("scripts", {}) or {}
                        prefix = str(Path(m).parent).replace("\\", "/")
                        scope = f"{prefix}:" if prefix not in ("", ".") else ""
                        if "test" in scripts:
                            targets.append({"target_id": f"js.test.{scope or 'root'}", "mode": "test", "runner": f"npm test ({m})"})
                        if "build" in scripts:
                            targets.append({"target_id": f"js.build.{scope or 'root'}", "mode": "build", "runner": f"npm run build ({m})"})
                    except Exception:
                        pass
            if "node" not in found:
                missing_prereqs.append("node")

        if ".java" in extensions or any(m.endswith(("pom.xml", "build.gradle", "build.gradle.kts")) for m in manifests):
            languages.append("java")
            if "javac" in found and "java" in found:
                if any(m.endswith("mvnw.cmd") for m in manifests):
                    targets.append({"target_id": "java.maven", "mode": "test", "runner": ".\\mvnw.cmd test"})
                elif any(m.endswith("gradlew.bat") for m in manifests):
                    targets.append({"target_id": "java.gradle", "mode": "test", "runner": ".\\gradlew.bat test"})
            else:
                missing_prereqs.append("jdk (java + javac)")

        if ".c" in extensions:
            languages.append("c")
            if not any(x in found for x in ("gcc", "clang", "cl")):
                missing_prereqs.append("c compiler (gcc/clang/cl)")
        if ".cpp" in extensions or ".cc" in extensions:
            languages.append("cpp")
            if not any(x in found for x in ("g++", "clang++", "cl")):
                missing_prereqs.append("c++ compiler (g++/clang++/cl)")
        if any(m.endswith("go.mod") for m in manifests):
            languages.append("go")
            if "go" in found:
                targets.append({"target_id": "go.test", "mode": "test", "runner": "go test ./..."})
            else:
                missing_prereqs.append("go")
        if any(m.endswith("Cargo.toml") for m in manifests):
            languages.append("rust")
            if "cargo" in found:
                targets.append({"target_id": "rust.test", "mode": "test", "runner": "cargo test"})
            else:
                missing_prereqs.append("cargo/rustc")
        if any(m.endswith((".csproj", ".sln")) for m in manifests):
            languages.append("csharp")
            if "dotnet" in found:
                targets.append({"target_id": "dotnet.test", "mode": "test", "runner": "dotnet test"})
            else:
                missing_prereqs.append("dotnet")

        fp = make_fingerprint({
            "python": tc["python_version"],
            "languages": sorted(set(languages)),
            "manifests": sorted(manifests),
        })
        return {
            "ok": True,
            "workspace_id": workspace_id,
            "trusted": bool(entry.get("trusted")),
            "subdir": subdir or ".",
            "languages": sorted(set(languages)),
            "frameworks": sorted(set(frameworks)),
            "manifests": manifests[:40],
            "targets": targets,
            "missing_prerequisites": sorted(set(missing_prereqs)),
            "fingerprint": fp,
            "allowed_actions": (
                ["discover_project", "list_dir", "search_text", "read_range", "find_symbol", "propose_edit", "apply_edit", "preview_reverse", "run_task", "open_editor"]
                if entry.get("trusted")
                else ["discover_project", "list_dir", "search_text", "read_range", "find_symbol"]
            ),
        }

    # ── Read and navigate ────────────────────────────────────────────────────
    def list_dir(self, workspace_id: str, subdir: str = "", max_entries: int = 80) -> dict[str, Any]:
        try:
            _e, root, target = self._safe_path(workspace_id, subdir or ".")
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        if not target.is_dir():
            return {"ok": False, "error": "Not a directory."}
        items: list[dict[str, str]] = []
        for child in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if _is_sensitive_path(child) or child.name in (".git", "__pycache__", "node_modules"):
                continue
            items.append({
                "path": str(child.relative_to(root)).replace("\\", "/"),
                "type": "dir" if child.is_dir() else "file",
            })
            if len(items) >= max(1, min(200, int(max_entries))):
                break
        return {"ok": True, "workspace_id": workspace_id, "entries": items}

    def read_range(self, workspace_id: str, rel_path: str, start_line: int = 1, end_line: int = 120) -> dict[str, Any]:
        try:
            _e, root, target = self._safe_path(workspace_id, rel_path)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        if not target.is_file():
            return {"ok": False, "error": f"File not found: {rel_path}"}
        if target.stat().st_size > 1_048_576:
            return {"ok": False, "error": "File exceeds 1 MB read limit."}
        raw = target.read_text(encoding="utf-8", errors="replace")
        lines = raw.splitlines()
        s = max(1, int(start_line))
        e = min(len(lines), max(s, int(end_line)))
        excerpt = "\n".join(f"{i}: {lines[i-1]}" for i in range(s, e + 1))
        safe = redact_and_flag_untrusted(excerpt, max_chars=8000)
        return {
            "ok": True,
            "path": str(target.relative_to(root)).replace("\\", "/"),
            "range": [s, e],
            "total_lines": len(lines),
            "revision": _sha256_text(raw)[:16],
            "excerpt": safe["text"],
            "untrusted_instruction_detected": safe["untrusted_instruction_detected"],
            "source": "workspace_reader",
        }

    def search_text(self, workspace_id: str, query: str, subdir: str = "", max_hits: int = 30) -> dict[str, Any]:
        q = str(query or "").strip()
        if not q:
            return {"ok": False, "error": "Empty search query."}
        try:
            _e, root, target = self._safe_path(workspace_id, subdir or ".")
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        hits: list[dict[str, Any]] = []
        skip_dirs = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"}
        ql = q.lower()
        for cur_root, dirs, files in os.walk(target):
            dirs[:] = [d for d in sorted(dirs) if d not in skip_dirs]
            for fn in sorted(files):
                p = Path(cur_root) / fn
                if _is_sensitive_path(p) or p.stat().st_size > 512_000:
                    continue
                try:
                    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
                except Exception:
                    continue
                for i, ln in enumerate(lines, 1):
                    if ql in ln.lower():
                        safe = redact_and_flag_untrusted(ln.strip(), max_chars=240)
                        hits.append({
                            "path": str(p.relative_to(root)).replace("\\", "/"),
                            "line": i,
                            "excerpt": safe["text"],
                        })
                        if len(hits) >= max(1, min(100, int(max_hits))):
                            return {"ok": True, "hits": hits, "truncated": True, "source": "workspace_search"}
        return {"ok": True, "hits": hits, "truncated": False, "source": "workspace_search"}

    def find_symbol(self, workspace_id: str, symbol: str) -> dict[str, Any]:
        sym = str(symbol or "").strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", sym):
            return {"ok": False, "error": "Invalid symbol identifier."}
        pat = re.compile(rf"\b(?:def|class|function|interface|type|const|let|var|struct|enum|void|int|public|private)\b.*\b{re.escape(sym)}\b")
        try:
            _e, root, target = self._safe_path(workspace_id, ".")
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        defs: list[dict[str, Any]] = []
        skip_dirs = {".git", "node_modules", "__pycache__", ".venv", "venv"}
        for cur_root, dirs, files in os.walk(target):
            dirs[:] = [d for d in sorted(dirs) if d not in skip_dirs]
            for fn in sorted(files):
                p = Path(cur_root) / fn
                if _is_sensitive_path(p) or p.stat().st_size > 512_000:
                    continue
                try:
                    for i, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                        if pat.search(ln):
                            defs.append({
                                "path": str(p.relative_to(root)).replace("\\", "/"),
                                "line": i,
                                "excerpt": ln.strip()[:200],
                            })
                            if len(defs) >= 25:
                                return {"ok": True, "symbol": sym, "definitions": defs, "source": "regex_symbol_index"}
                except Exception:
                    continue
        return {"ok": True, "symbol": sym, "definitions": defs, "source": "regex_symbol_index"}

    # ── Distinct Editor Control ──────────────────────────────────────────────
    def open_editor(
        self,
        *,
        ide: str,
        workspace_id: str,
        rel_path: str = "",
        line: int = 1,
        column: int = 1,
        diff_other: str = "",
    ) -> dict[str, Any]:
        """Open VS Code or Google Antigravity IDE cleanly with individual argv items."""
        choice = str(ide or "vscode").strip().lower()
        try:
            entry, root, target = self._safe_path(workspace_id, rel_path or ".")
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        if not entry.get("trusted"):
            return {
                "ok": False,
                "error": "Workspace is untrusted — mark trusted before launching an editor with actions.",
                "launch_sent": False,
            }

        if choice == "vscode":
            exe = self._vscode.detect_executable()
            if not exe:
                return {"ok": False, "launch_sent": False, "editor_confirmed": False, "error": "VS Code executable not found."}
            if diff_other:
                try:
                    _e2, _r2, other_p = self._safe_path(workspace_id, diff_other)
                except Exception as exc:
                    return {"ok": False, "error": str(exc)}
                args = [exe, "--diff", str(target), str(other_p)]
            elif target.is_file():
                args = [exe, "--goto", f"{target}:{max(1, int(line))}:{max(1, int(column))}"]
            else:
                args = [exe, "--new-window", str(target)]
            try:
                proc = subprocess.Popen(
                    args,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    shell=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
                )
                return {
                    "ok": True,
                    "ide": "vscode",
                    "launch_sent": True,
                    "editor_confirmed": False,
                    "pid": proc.pid,
                    "args": args[1:],
                    "note": "Launch request sent; VS Code cursor position/diagnostics require an active editor API extension.",
                }
            except OSError as exc:
                return {"ok": False, "launch_sent": False, "editor_confirmed": False, "error": str(exc)}

        if choice == "antigravity":
            exe = self._antigravity.detect_executable()
            if not exe:
                return {
                    "ok": False,
                    "launch_sent": False,
                    "editor_confirmed": False,
                    "error": "Antigravity IDE executable not found.",
                    "handoff_available": True,
                }
            args = [exe, str(target if target.is_dir() else root)]
            try:
                proc = subprocess.Popen(
                    args,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    shell=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
                )
                return {
                    "ok": True,
                    "ide": "antigravity",
                    "launch_sent": True,
                    "editor_confirmed": False,
                    "pid": proc.pid,
                    "note": "Launch request sent. No direct Antigravity agent API is connected; use antigravity_handoff for paste-ready task context.",
                }
            except OSError as exc:
                return {"ok": False, "launch_sent": False, "editor_confirmed": False, "error": str(exc)}

        return {"ok": False, "error": f"Unsupported IDE '{ide}'. Choose 'vscode' or 'antigravity'."}

    def antigravity_handoff(
        self,
        *,
        workspace_id: str,
        task: str,
        rel_files: list[str] | None = None,
        constraints: str = "",
        current_failure: str = "",
    ) -> dict[str, Any]:
        """Generate a paste-ready Antigravity IDE handoff without silently submitting prompts."""
        try:
            entry, root = self._resolve_workspace(workspace_id)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        safe_files = []
        for rf in (rel_files or [])[:20]:
            try:
                _e, _r, p = self._safe_path(workspace_id, rf)
                safe_files.append(str(p.relative_to(root)).replace("\\", "/"))
            except Exception:
                continue
        text = (
            f"Workspace: {entry.get('label', workspace_id)} ({workspace_id})\n"
            f"Task: {task.strip()}\n"
            f"Files: {', '.join(safe_files) if safe_files else '(select in workspace)'}\n"
            f"Constraints: {constraints.strip() or 'Keep changes minimal; do not commit/push.'}\n"
            f"Current failure: {redact_and_flag_untrusted(current_failure, 600)['text'] or 'None reported'}\n"
            "Acceptance: Run the relevant local test target and show the diff before approving."
        )
        return {"ok": True, "workspace_id": workspace_id, "submitted": False, "paste_into_antigravity": text}

    # ── Propose / Apply / Reverse edits ──────────────────────────────────────
    def propose_edit(
        self,
        *,
        workspace_id: str,
        rel_path: str,
        new_content: str,
        summary: str = "",
    ) -> dict[str, Any]:
        try:
            entry, root, target = self._safe_path(workspace_id, rel_path, allow_new=True)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        if not entry.get("trusted"):
            return {"ok": False, "error": "Workspace is untrusted — edits disabled."}
        old_text = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""
        existed = target.is_file()
        rev = _sha256_text(old_text)
        diff = "".join(difflib.unified_diff(
            old_text.splitlines(keepends=True),
            str(new_content).splitlines(keepends=True),
            fromfile=f"a/{rel_path}",
            tofile=f"b/{rel_path}",
        ))
        edit_id = uuid.uuid4().hex[:10]
        self._pending_edits[edit_id] = {
            "edit_id": edit_id,
            "workspace_id": workspace_id,
            "rel_path": rel_path,
            "abs_path": str(target),
            "existed": existed,
            "base_rev": rev,
            "old_text": old_text,
            "new_text": str(new_content),
            "summary": summary[:200],
        }
        return {
            "ok": True,
            "edit_id": edit_id,
            "path": rel_path,
            "base_revision": rev[:16],
            "diff": diff[:8000],
            "applied": False,
        }

    def apply_edit(self, edit_id: str, *, approved: bool = False) -> dict[str, Any]:
        if not approved:
            return {"ok": False, "error": "Explicit approval required (approved=true) bound to this edit_id."}
        rec = self._pending_edits.get(str(edit_id or "").strip())
        if not rec:
            return {"ok": False, "error": f"Unknown or expired edit_id '{edit_id}'."}
        p = Path(rec["abs_path"])
        current = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
        cur_rev = _sha256_text(current)
        if cur_rev != rec["base_rev"]:
            return {
                "ok": False,
                "conflict": True,
                "edit_id": edit_id,
                "path": rec["rel_path"],
                "error": "File changed since diff was proposed; user edit preserved. Regenerate proposal.",
            }
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(rec["new_text"], encoding="utf-8")
        verify_text = p.read_text(encoding="utf-8", errors="replace")
        new_rev = _sha256_text(verify_text)
        self._applied_edits[edit_id] = {**rec, "applied_rev": new_rev}
        self._pending_edits.pop(edit_id, None)
        return {
            "ok": verify_text == rec["new_text"],
            "edit_id": edit_id,
            "path": rec["rel_path"],
            "new_revision": new_rev[:16],
            "re_read_verified": verify_text == rec["new_text"],
        }

    def preview_reverse(self, edit_id: str) -> dict[str, Any]:
        """Preview reverse patch ONLY if file still matches what the assistant applied."""
        rec = self._applied_edits.get(str(edit_id or "").strip())
        if not rec:
            return {"ok": False, "error": f"No applied edit record for '{edit_id}'."}
        p = Path(rec["abs_path"])
        current = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
        conflict = _sha256_text(current) != rec["applied_rev"]
        rev_diff = "".join(difflib.unified_diff(
            current.splitlines(keepends=True),
            rec["old_text"].splitlines(keepends=True),
            fromfile=f"a/{rec['rel_path']}",
            tofile=f"b/{rec['rel_path']}",
        ))
        return {
            "ok": True,
            "edit_id": edit_id,
            "path": rec["rel_path"],
            "conflict_with_later_edit": conflict,
            "reverse_diff": rev_diff[:8000],
            "note": (
                "File was modified after assistant edit — will NOT auto-overwrite user changes."
                if conflict else "Clean reverse patch ready."
            ),
        }

    # ── Constrained Task Runner & Owned-Job Cancellation ─────────────────────
    def _resolve_target_cmd(self, root: Path, target_id: str) -> tuple[list[str], str, Path]:
        tid = str(target_id or "").strip().lower()
        found = inventory_toolchains()["found"]
        py_exe = sys.executable

        if tid == "python.unit":
            cmd = [py_exe, "-m", "unittest", "discover", "-v"]
            if (root / "tests").is_dir() and not (root / "tests" / "__init__.py").is_file():
                cmd.extend(["-s", "tests"])
            return cmd, "test_runner", root
        if tid == "python.pytest":
            return [py_exe, "-m", "pytest", "-q"], "test_runner", root
        if tid.startswith("js.test."):
            if "npm" not in found:
                raise FileNotFoundError("npm/node not installed on this machine.")
            sub = tid.removeprefix("js.test.")
            cwd = root if sub == "root" else (root / sub.rstrip(":")).resolve()
            if cwd != root and root not in cwd.parents:
                raise PermissionError("Target cwd escapes workspace.")
            return [found["npm"], "test"], "test_runner", cwd
        if tid.startswith("js.build."):
            if "npm" not in found:
                raise FileNotFoundError("npm/node not installed on this machine.")
            sub = tid.removeprefix("js.build.")
            cwd = root if sub == "root" else (root / sub.rstrip(":")).resolve()
            if cwd != root and root not in cwd.parents:
                raise PermissionError("Target cwd escapes workspace.")
            return [found["npm"], "run", "build"], "build_runner", cwd
        if tid == "java.maven":
            mvnw = root / "mvnw.cmd"
            if not mvnw.is_file():
                raise FileNotFoundError("mvnw.cmd not found in workspace.")
            return [str(mvnw), "test"], "test_runner", root
        if tid == "java.gradle":
            gw = root / "gradlew.bat"
            if not gw.is_file():
                raise FileNotFoundError("gradlew.bat not found in workspace.")
            return [str(gw), "test"], "test_runner", root
        if tid == "go.test":
            if "go" not in found:
                raise FileNotFoundError("go toolchain not installed.")
            return [found["go"], "test", "./..."], "test_runner", root
        if tid == "rust.test":
            if "cargo" not in found:
                raise FileNotFoundError("cargo toolchain not installed.")
            return [found["cargo"], "test"], "test_runner", root
        if tid == "dotnet.test":
            if "dotnet" not in found:
                raise FileNotFoundError("dotnet SDK not installed.")
            return [found["dotnet"], "test"], "test_runner", root
        raise ValueError(f"Unsupported target_id '{target_id}'. Run discover_project first.")

    def _minimal_env(self, cwd: Path | None = None) -> dict[str, str]:
        keep = ("PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "COMSPEC")
        env = {k: os.environ[k] for k in keep if k in os.environ}
        env["PYTHONUTF8"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        if cwd is not None:
            env["PYTHONPATH"] = str(cwd)
        return env

    @staticmethod
    def _parse_test_counts(output: str) -> tuple[int | None, int | None, str]:
        m_unit = re.search(r"Ran\s+(\d+)\s+tests?", output)
        if m_unit:
            total = int(m_unit.group(1))
            m_fail = re.search(r"FAILED\s*\(([^)]+)\)", output)
            if m_fail:
                nums = [int(n) for n in re.findall(r"(?:failures|errors)=(\d+)", m_fail.group(1))]
                failed = sum(nums)
                return max(0, total - failed), failed, m_fail.group(0)
            if re.search(r"\bOK\b", output):
                return total, 0, f"Ran {total} tests — OK"
        m_pt_p = re.search(r"(\d+)\s+passed", output)
        m_pt_f = re.search(r"(\d+)\s+failed", output)
        if m_pt_p or m_pt_f:
            p = int(m_pt_p.group(1)) if m_pt_p else 0
            f = int(m_pt_f.group(1)) if m_pt_f else 0
            return p, f, f"{p} passed, {f} failed"
        return None, None, ""

    def run_task(
        self,
        *,
        workspace_id: str,
        target_id: str,
        mode: str = "test",
        timeout_s: float = 30.0,
        event_id: str = "",
    ) -> dict[str, Any]:
        """Run a validated target_id with argv list (shell=False), minimal env, and timeout."""
        if event_id:
            if event_id in self._seen_event_ids:
                return {"ok": True, "deduplicated": True, "note": "Action already completed for this event_id."}
            self._seen_event_ids.add(event_id)
        try:
            entry, root = self._resolve_workspace(workspace_id)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        if not entry.get("trusted"):
            return {"ok": False, "error": "Workspace is untrusted — execution blocked. Static inspection only."}
        try:
            cmd, verified_by, cwd = self._resolve_target_cmd(root, target_id)
        except Exception as exc:
            return {"ok": False, "status": "missing_prerequisite", "error": str(exc)}

        job_id = uuid.uuid4().hex[:8]
        t0 = time.monotonic()
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(cwd),
                env=self._minimal_env(root),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                shell=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
            )
        except OSError as exc:
            return {"ok": False, "status": "error", "error": str(exc)}

        job = _OwnedJob(job_id=job_id, workspace_id=workspace_id, target_id=target_id, proc=proc, started_at=t0)
        with self._jobs_lock:
            self._jobs[job_id] = job
        try:
            out, err = proc.communicate(timeout=max(1.0, min(180.0, float(timeout_s))))
            exit_code = int(proc.returncode or 0)
            status = "cancelled" if job.cancelled else ("passed" if exit_code == 0 else "failed")
        except subprocess.TimeoutExpired:
            self._kill_tree(proc.pid)
            out, err = proc.communicate(timeout=2.0)
            exit_code = -1
            status = "timeout"
        finally:
            job.done = True

        dur = round(time.monotonic() - t0, 3)
        combined = f"{out or ''}\n{err or ''}".strip()
        safe = redact_and_flag_untrusted(combined, max_chars=5000)
        passed, failed, parsed_sum = self._parse_test_counts(combined)
        res = {
            "ok": status == "passed",
            "job_id": job_id,
            "workspace_id": workspace_id,
            "target_id": target_id,
            "mode": mode,
            "status": status,
            "exit_code": exit_code,
            "duration_s": dur,
            "passed": passed,
            "failed": failed,
            "summary": parsed_sum or (status.upper()),
            "verified_by": verified_by,
            "output": safe["text"],
            "untrusted_instruction_detected": safe["untrusted_instruction_detected"],
        }
        job.result = res
        return res

    def start_background_job(self, *, workspace_id: str, argv_target: list[str]) -> dict[str, Any]:
        """Internal/test helper to spawn an owned cancellable child process."""
        entry, root = self._resolve_workspace(workspace_id)
        if not entry.get("trusted"):
            return {"ok": False, "error": "Workspace untrusted."}
        job_id = uuid.uuid4().hex[:8]
        proc = subprocess.Popen(
            argv_target,
            cwd=str(root),
            env=self._minimal_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        job = _OwnedJob(job_id=job_id, workspace_id=workspace_id, target_id="owned_job", proc=proc, started_at=time.monotonic())
        with self._jobs_lock:
            self._jobs[job_id] = job
        return {"ok": True, "job_id": job_id, "pid": proc.pid}

    @staticmethod
    def _kill_tree(pid: int) -> None:
        if psutil is not None:
            try:
                parent = psutil.Process(pid)
                for ch in parent.children(recursive=True):
                    try:
                        ch.kill()
                    except Exception:
                        pass
                parent.kill()
                return
            except Exception:
                pass
        try:
            os.kill(pid, 9)
        except Exception:
            pass

    def cancel_job(self, job_id: str | None = None) -> dict[str, Any]:
        """Cancel ONLY jobs owned by this engine (never unrelated processes)."""
        stopped: list[str] = []
        with self._jobs_lock:
            targets = (
                [self._jobs[job_id]] if (job_id and job_id in self._jobs)
                else [j for j in self._jobs.values() if not j.done and j.proc.poll() is None]
            )
            for j in targets:
                if j.proc.poll() is None:
                    j.cancelled = True
                    self._kill_tree(j.proc.pid)
                    try:
                        j.proc.wait(timeout=2.0)
                    except Exception:
                        pass
                    for pipe in (j.proc.stdout, j.proc.stderr):
                        try:
                            if pipe is not None:
                                pipe.close()
                        except Exception:
                            pass
                    j.done = True
                    stopped.append(j.job_id)
        return {"ok": True, "stopped_jobs": stopped, "message": "Stopped owned job(s); files preserved."}

    def list_jobs(self) -> dict[str, Any]:
        return {
            "ok": True,
            "jobs": [
                {
                    "job_id": j.job_id,
                    "workspace_id": j.workspace_id,
                    "target_id": j.target_id,
                    "running": j.proc.poll() is None,
                    "cancelled": j.cancelled,
                }
                for j in self._jobs.values()
            ],
        }

    # ── Fast 1-call Website Scaffolder (Next.js + Three.js + R3F + Node API) ─
    def scaffold_web_project(
        self,
        *,
        path: str,
        name: str = "sukuna-3d-site",
        template: str = "nextjs-threejs-node",
        open_vscode: bool = True,
    ) -> dict[str, Any]:
        """Create a complete 3D website starter in <0.2s.

        Templates:
          • `nextjs-threejs-node` — Interactive 3D Product Viewer (3-point studio
            lighting, ACESFilmic tone mapping, smooth camera lerp focus, raycast
            + keyboard picking, reduced motion, full disposal, Node GET /api/products).
          • `studio-showcase` — Futuristic kinetic 3D hero landing page (procedural
            sculpted torus knot + starfield + scroll-linked camera rig + Node /api/showcase).
          • `r3f-nextjs` — React 19 + React Three Fiber v9 starter with `useFrame`
            delta animation, DPR cap, WebGL fallback, and Node GET /api/products.
        """
        raw = str(path or "").strip()
        if not raw or _is_forbidden_raw_path(raw):
            return {"ok": False, "error": "Provide a valid target folder path (e.g. D:\\Developer\\my-site)."}
        proj_root = Path(raw).expanduser().resolve()
        if _is_system_protected(proj_root):
            return {"ok": False, "error": f"Refused to scaffold inside Windows system folder: {proj_root}"}
        tpl = str(template or "nextjs-threejs-node").strip().lower()
        if tpl in ("portfolio-creative", "portfolio-minimal"):
            return self.scaffold_portfolio_project(
                path=raw,
                name=name,
                template=tpl,
                open_vscode=open_vscode,
            )
        if tpl not in ("nextjs-threejs-node", "studio-showcase", "r3f-nextjs"):
            return {"ok": False, "error": f"Unknown template '{template}'. Use: nextjs-threejs-node | studio-showcase | r3f-nextjs | portfolio-creative | portfolio-minimal"}
        proj_root.mkdir(parents=True, exist_ok=True)
        safe_name = re.sub(r"[^a-z0-9-]+", "-", str(name or proj_root.name).lower()).strip("-") or "sukuna-3d-site"

        if tpl == "studio-showcase":
            files = {
                "package.json": json.dumps({
                    "name": safe_name,
                    "version": "0.1.0",
                    "private": True,
                    "scripts": {"dev": "next dev", "build": "next build", "start": "next start", "test": "node --test"},
                    "dependencies": {"next": "^15.1.0", "react": "^19.0.0", "react-dom": "^19.0.0", "three": "^0.172.0"},
                }, indent=2),
                "next.config.mjs": "const nextConfig = {};\nexport default nextConfig;\n",
                "src/lib/showcase.mjs": (
                    "export const SHOWCASE = [\n"
                    "  { id: 'design', title: 'Cinematic Framing', detail: 'FOV 42 deg with damped scroll camera rig.' },\n"
                    "  { id: 'lighting', title: '3-Point PBR Light', detail: 'Key, cool fill, crimson rim + ACESFilmic.' },\n"
                    "  { id: 'perf', title: 'Smooth 60 FPS', detail: 'Capped DPR, reduced motion, full GPU disposal.' },\n"
                    "];\n"
                    "export function getShowcase() { return { status: 200, body: { sections: SHOWCASE } }; }\n"
                ),
                "src/app/api/showcase/route.js": (
                    "import { NextResponse } from 'next/server';\n"
                    "import { getShowcase } from '../../../lib/showcase.mjs';\n"
                    "export const runtime = 'nodejs';\n"
                    "export async function GET() { const r = getShowcase(); return NextResponse.json(r.body, { status: r.status }); }\n"
                ),
                "src/app/globals.css": (
                    "*{box-sizing:border-box;margin:0;padding:0}"
                    "body{background:#050203;color:#f5e8ec;font-family:Segoe UI,system-ui,sans-serif}"
                    ".hero{position:fixed;inset:0;z-index:0}"
                    ".content{position:relative;z-index:1;max-width:960px;margin:0 auto;padding:18vh 24px}"
                    ".card{margin-top:42vh;background:#100407cc;backdrop-filter:blur(10px);border:1px solid #ff174455;border-radius:12px;padding:28px;max-width:460px}"
                    "h1{font-size:clamp(2.2rem,6vw,4.5rem);letter-spacing:0.08em;text-shadow:0 0 28px #ff174466}"
                    "p{color:#cbb5be;margin-top:10px;line-height:1.5}"
                    "@media(max-width:768px){.content{padding:12vh 18px}.card{margin-top:30vh}}"
                ),
                "src/app/layout.js": (
                    "import './globals.css';\n"
                    f"export const metadata = {{ title: '{safe_name} — 3D Showcase' }};\n"
                    "export default function RootLayout({ children }) { return <html lang='en'><body>{children}</body></html>; }\n"
                ),
                "src/components/KineticHero.jsx": (
                    "'use client';\n"
                    "import { useEffect, useRef, useState } from 'react';\n"
                    "import * as THREE from 'three';\n\n"
                    "export default function KineticHero() {\n"
                    "  const ref = useRef(null);\n"
                    "  const [webglOk, setWebglOk] = useState(true);\n"
                    "  useEffect(() => {\n"
                    "    const el = ref.current; if (!el) return;\n"
                    "    let renderer;\n"
                    "    try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }); } catch { setWebglOk(false); return; }\n"
                    "    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));\n"
                    "    renderer.toneMapping = THREE.ACESFilmicToneMapping;\n"
                    "    renderer.toneMappingExposure = 1.1;\n"
                    "    renderer.outputColorSpace = THREE.SRGBColorSpace;\n"
                    "    const scene = new THREE.Scene();\n"
                    "    const camera = new THREE.PerspectiveCamera(42, Math.max(1, el.clientWidth) / Math.max(1, el.clientHeight), 0.1, 100);\n"
                    "    camera.position.set(0, 0.3, 6.2);\n"
                    "    renderer.setSize(Math.max(1, el.clientWidth), Math.max(1, el.clientHeight));\n"
                    "    el.innerHTML = ''; el.appendChild(renderer.domElement);\n"
                    "    scene.add(new THREE.HemisphereLight(0xffe0ea, 0x160408, 0.65));\n"
                    "    const key = new THREE.DirectionalLight(0xff315c, 2.8); key.position.set(4, 5, 5); scene.add(key);\n"
                    "    const rim = new THREE.DirectionalLight(0x64b5f6, 1.1); rim.position.set(-5, 2, -4); scene.add(rim);\n"
                    "    const knotGeo = new THREE.TorusKnotGeometry(1.15, 0.32, 128, 20);\n"
                    "    const knotMat = new THREE.MeshPhysicalMaterial({ color: 0xb90032, metalness: 0.55, roughness: 0.22, clearcoat: 0.85 });\n"
                    "    const knot = new THREE.Mesh(knotGeo, knotMat); scene.add(knot);\n"
                    "    const ptsGeo = new THREE.BufferGeometry();\n"
                    "    const pos = new Float32Array(180 * 3);\n"
                    "    for (let i = 0; i < pos.length; i++) pos[i] = (Math.random() - 0.5) * 16;\n"
                    "    ptsGeo.setAttribute('position', new THREE.BufferAttribute(pos, 3));\n"
                    "    const ptsMat = new THREE.PointsMaterial({ color: 0xff315c, size: 0.05, transparent: true, opacity: 0.7 });\n"
                    "    const stars = new THREE.Points(ptsGeo, ptsMat); scene.add(stars);\n"
                    "    const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;\n"
                    "    let targetZ = 6.2, targetX = 0, targetY = 0;\n"
                    "    const onScroll = () => { const max = Math.max(1, document.body.scrollHeight - window.innerHeight); targetZ = 6.2 - (window.scrollY / max) * 2.4; };\n"
                    "    const onPtr = (e) => { targetX = (e.clientX / window.innerWidth - 0.5) * 0.9; targetY = -(e.clientY / window.innerHeight - 0.5) * 0.6; };\n"
                    "    const onResize = () => { const w = Math.max(1, el.clientWidth), h = Math.max(1, el.clientHeight); camera.aspect = w / h; camera.updateProjectionMatrix(); renderer.setSize(w, h); };\n"
                    "    window.addEventListener('scroll', onScroll, { passive: true });\n"
                    "    window.addEventListener('pointermove', onPtr, { passive: true });\n"
                    "    window.addEventListener('resize', onResize);\n"
                    "    let raf = 0, last = performance.now();\n"
                    "    const loop = (now) => {\n"
                    "      raf = requestAnimationFrame(loop);\n"
                    "      const dt = Math.min(0.05, (now - last) / 1000); last = now;\n"
                    "      const a = 1 - Math.exp(-4.5 * dt);\n"
                    "      camera.position.x += (targetX - camera.position.x) * a;\n"
                    "      camera.position.y += (targetY - camera.position.y) * a;\n"
                    "      camera.position.z += (targetZ - camera.position.z) * a;\n"
                    "      camera.lookAt(0, 0, 0);\n"
                    "      if (!reduced) { knot.rotation.y += dt * 0.45; knot.rotation.x += dt * 0.18; stars.rotation.y -= dt * 0.04; }\n"
                    "      renderer.render(scene, camera);\n"
                    "    };\n"
                    "    raf = requestAnimationFrame(loop);\n"
                    "    return () => {\n"
                    "      cancelAnimationFrame(raf);\n"
                    "      window.removeEventListener('scroll', onScroll);\n"
                    "      window.removeEventListener('pointermove', onPtr);\n"
                    "      window.removeEventListener('resize', onResize);\n"
                    "      knotGeo.dispose(); knotMat.dispose(); ptsGeo.dispose(); ptsMat.dispose(); renderer.dispose(); el.innerHTML = '';\n"
                    "    };\n"
                    "  }, []);\n"
                    "  return <div ref={ref} className='hero' aria-hidden='true'>{!webglOk && <p style={{ padding: 24 }}>WebGL unavailable — text showcase active.</p>}</div>;\n"
                    "}\n"
                ),
                "src/app/page.js": (
                    "import KineticHero from '../components/KineticHero';\n"
                    "import { SHOWCASE } from '../lib/showcase.mjs';\n"
                    "export default function Page() {\n"
                    "  return (<><KineticHero /><main className='content'><h1>SUKUNA STUDIO</h1><p>Interactive 3D web showcase powered by Next.js, Three.js & Node.js.</p>"
                    "{SHOWCASE.map((s) => (<section key={s.id} className='card'><h2>{s.title}</h2><p>{s.detail}</p></section>))}</main></>);\n"
                    "}\n"
                ),
                "tests/showcase.test.mjs": (
                    "import test from 'node:test';\nimport assert from 'node:assert/strict';\n"
                    "import { getShowcase } from '../src/lib/showcase.mjs';\n"
                    "test('showcase API contract', () => {\n"
                    "  const r = getShowcase();\n  assert.equal(r.status, 200);\n  assert.equal(r.body.sections.length, 3);\n"
                    "});\n"
                ),
            }
        elif tpl == "r3f-nextjs":
            files = {
                "package.json": json.dumps({
                    "name": safe_name,
                    "version": "0.1.0",
                    "private": True,
                    "scripts": {"dev": "next dev", "build": "next build", "start": "next start", "test": "node --test"},
                    "dependencies": {
                        "next": "^15.1.0",
                        "react": "^19.0.0",
                        "react-dom": "^19.0.0",
                        "three": "^0.172.0",
                        "@react-three/fiber": "^9.0.0",
                        "@react-three/drei": "^10.0.0",
                    },
                }, indent=2),
                "next.config.mjs": "const nextConfig = {};\nexport default nextConfig;\n",
                "src/lib/products.mjs": (
                    "export const PRODUCTS = [\n"
                    "  { id: 'cube', name: 'Cube', pricePaise: 129900 },\n"
                    "  { id: 'sphere', name: 'Sphere', pricePaise: 85000 },\n"
                    "  { id: 'cone', name: 'Cone', pricePaise: 45000 },\n"
                    "];\n"
                    "export function getProducts(id) {\n"
                    "  if (id === undefined || id === null) return { status: 200, body: { items: PRODUCTS } };\n"
                    "  const clean = String(id).trim();\n"
                    "  if (!clean) return { status: 400, body: { error: 'Empty id' } };\n"
                    "  const hit = PRODUCTS.find((p) => p.id === clean);\n"
                    "  return hit ? { status: 200, body: { items: [hit] } } : { status: 404, body: { error: 'Not found' } };\n"
                    "}\n"
                ),
                "src/app/api/products/route.js": (
                    "import { NextResponse } from 'next/server';\n"
                    "import { getProducts } from '../../../lib/products.mjs';\n"
                    "export const runtime = 'nodejs';\n"
                    "export async function GET(req) {\n"
                    "  try { const u = new URL(req.url); const r = getProducts(u.searchParams.has('id') ? u.searchParams.get('id') : undefined); return NextResponse.json(r.body, { status: r.status }); }\n"
                    "  catch { return NextResponse.json({ error: 'Internal server error' }, { status: 500 }); }\n"
                    "}\n"
                ),
                "src/components/R3FScene.jsx": (
                    "'use client';\n"
                    "import { useRef, useState } from 'react';\n"
                    "import { Canvas, useFrame } from '@react-three/fiber';\n"
                    "import { OrbitControls } from '@react-three/drei';\n\n"
                    "function SpinMesh({ id, geo, pos, active, onPick }) {\n"
                    "  const ref = useRef();\n"
                    "  useFrame((_, delta) => { if (ref.current) ref.current.rotation.y += Math.min(delta, 0.05) * 0.55; });\n"
                    "  return (\n"
                    "    <mesh ref={ref} position={pos} scale={active ? 1.18 : 0.95} onClick={() => onPick(id)}>\n"
                    "      {geo}\n"
                    "      <meshStandardMaterial color={active ? '#ff1744' : '#5e0e25'} metalness={0.45} roughness={0.28} />\n"
                    "    </mesh>\n"
                    "  );\n"
                    "}\n\n"
                    "export default function R3FScene() {\n"
                    "  const [sel, setSel] = useState('cube');\n"
                    "  return (\n"
                    "    <div style={{ height: '70vh', background: '#050203' }}>\n"
                    "      <Canvas dpr={[1, 1.5]} camera={{ position: [0, 1.6, 5.5], fov: 42 }}>\n"
                    "        <hemisphereLight args={['#ffe0ea', '#120307', 0.7]} />\n"
                    "        <directionalLight position={[4, 5, 4]} intensity={2.4} color='#ff315c' />\n"
                    "        <directionalLight position={[-4, 2, -4]} intensity={1.0} color='#64b5f6' />\n"
                    "        <SpinMesh id='cube' pos={[-2, 0, 0]} active={sel === 'cube'} onPick={setSel} geo={<boxGeometry args={[1.1, 1.1, 1.1]} />} />\n"
                    "        <SpinMesh id='sphere' pos={[0, 0, 0]} active={sel === 'sphere'} onPick={setSel} geo={<sphereGeometry args={[0.72, 28, 28]} />} />\n"
                    "        <SpinMesh id='cone' pos={[2, 0, 0]} active={sel === 'cone'} onPick={setSel} geo={<coneGeometry args={[0.72, 1.4, 28]} />} />\n"
                    "        <OrbitControls enableDamping makeDefault />\n"
                    "      </Canvas>\n"
                    "    </div>\n"
                    "  );\n"
                    "}\n"
                ),
                "src/app/page.js": (
                    "import R3FScene from '../components/R3FScene';\n"
                    "export default function Page() { return <R3FScene />; }\n"
                ),
                "tests/products.test.mjs": (
                    "import test from 'node:test';\nimport assert from 'node:assert/strict';\n"
                    "import { getProducts } from '../src/lib/products.mjs';\n"
                    "test('r3f product API contract', () => {\n"
                    "  assert.equal(getProducts().status, 200);\n  assert.equal(getProducts('cube').body.items[0].pricePaise, 129900);\n"
                    "  assert.equal(getProducts('').status, 400);\n  assert.equal(getProducts('missing').status, 404);\n"
                    "});\n"
                ),
            }
        else:
            files = {
                "package.json": json.dumps({
                    "name": safe_name,
                    "version": "0.1.0",
                    "private": True,
                    "scripts": {
                        "dev": "next dev",
                        "build": "next build",
                        "start": "next start",
                        "test": "node --test",
                    },
                    "dependencies": {
                        "next": "^15.1.0",
                        "react": "^19.0.0",
                        "react-dom": "^19.0.0",
                        "three": "^0.172.0",
                    },
                }, indent=2),
                "next.config.mjs": "/** @type {import('next').NextConfig} */\nconst nextConfig = {};\nexport default nextConfig;\n",
                "src/lib/products.mjs": (
                    "export const PRODUCTS = [\n"
                    "  { id: 'cube', name: 'Cube', pricePaise: 129900 },\n"
                    "  { id: 'sphere', name: 'Sphere', pricePaise: 85000 },\n"
                    "  { id: 'cone', name: 'Cone', pricePaise: 45000 },\n"
                    "];\n\n"
                    "export function getProducts(id) {\n"
                    "  if (id === undefined || id === null) return { status: 200, body: { items: PRODUCTS } };\n"
                    "  const clean = String(id).trim();\n"
                    "  if (!clean) return { status: 400, body: { error: 'Product id cannot be empty' } };\n"
                    "  const hit = PRODUCTS.find((p) => p.id === clean);\n"
                    "  if (!hit) return { status: 404, body: { error: 'Product not found' } };\n"
                    "  return { status: 200, body: { items: [hit] } };\n"
                    "}\n"
                ),
                "src/app/api/products/route.js": (
                    "import { NextResponse } from 'next/server';\n"
                    "import { getProducts } from '../../../lib/products.mjs';\n\n"
                    "export const runtime = 'nodejs';\n\n"
                    "export async function GET(req) {\n"
                    "  try {\n"
                    "    const url = new URL(req.url);\n"
                    "    const id = url.searchParams.has('id') ? url.searchParams.get('id') : undefined;\n"
                    "    const res = getProducts(id);\n"
                    "    return NextResponse.json(res.body, { status: res.status });\n"
                    "  } catch {\n"
                    "    return NextResponse.json({ error: 'Internal server error' }, { status: 500 });\n"
                    "  }\n"
                    "}\n"
                ),
                "src/app/globals.css": (
                    "*{box-sizing:border-box;margin:0;padding:0}"
                    "body{background:#050203;color:#f5e8ec;font-family:Segoe UI,system-ui,sans-serif;min-height:100vh}"
                    ".wrap{max-width:1100px;margin:0 auto;padding:20px}"
                    ".hdr{display:flex;justify-content:space-between;align-items:center;margin-bottom:16px;border-bottom:1px solid #ff174455;padding-bottom:12px}"
                    ".grid{display:grid;grid-template-columns:1fr 300px;gap:16px}"
                    "@media(max-width:768px){.grid{grid-template-columns:1fr}}"
                    ".stage{height:440px;border:1px solid #ff174488;border-radius:10px;overflow:hidden;background:radial-gradient(circle at 50% 40%,#24060e,#050203);position:relative}"
                    ".panel{background:#130509;border:1px solid #ff174466;border-radius:10px;padding:14px;display:flex;flex-direction:column;gap:10px}"
                    ".item{padding:10px;border:1px solid #ffffff22;border-radius:6px;background:transparent;color:#f5e8ec;text-align:left;cursor:pointer;display:flex;justify-content:space-between}"
                    ".item.active,.item:hover,.item:focus-visible{border-color:#ff1744;background:#ff174422;outline:2px solid #ff315c66}"
                    ".btn{padding:8px 12px;border:1px solid #ff1744;background:#ff174422;color:#f5e8ec;border-radius:6px;cursor:pointer}"
                ),
                "src/app/layout.js": (
                    "import './globals.css';\n"
                    f"export const metadata = {{ title: '{safe_name} — 3D Product Viewer' }};\n"
                    "export default function RootLayout({ children }) {\n"
                    "  return <html lang='en'><body>{children}</body></html>;\n"
                    "}\n"
                ),
                "src/components/ProductViewer.jsx": (
                    "'use client';\n"
                    "import { useEffect, useRef, useState } from 'react';\n"
                    "import * as THREE from 'three';\n\n"
                    "const inr = (p) => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(p / 100);\n\n"
                    "export default function ProductViewer() {\n"
                    "  const mountRef = useRef(null);\n"
                    "  const [items, setItems] = useState([]);\n"
                    "  const [selected, setSelected] = useState(null);\n"
                    "  const [status, setStatus] = useState('loading');\n"
                    "  const [webglOk, setWebglOk] = useState(true);\n"
                    "  const meshesRef = useRef({});\n"
                    "  const targetCamRef = useRef(new THREE.Vector3(0, 1.5, 5.8));\n"
                    "  const lookRef = useRef(new THREE.Vector3(0, 0, 0));\n\n"
                    "  async function load() {\n"
                    "    setStatus('loading');\n"
                    "    try {\n"
                    "      const res = await fetch('/api/products');\n"
                    "      if (!res.ok) throw new Error('HTTP ' + res.status);\n"
                    "      const data = await res.json();\n"
                    "      setItems(data.items || []);\n"
                    "      setSelected((data.items && data.items[0]) || null);\n"
                    "      setStatus((data.items || []).length ? 'ready' : 'empty');\n"
                    "    } catch {\n"
                    "      setStatus('error');\n"
                    "    }\n"
                    "  }\n\n"
                    "  useEffect(() => { load(); }, []);\n\n"
                    "  useEffect(() => {\n"
                    "    if (status !== 'ready' || !mountRef.current) return;\n"
                    "    const el = mountRef.current;\n"
                    "    let renderer;\n"
                    "    try {\n"
                    "      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });\n"
                    "    } catch {\n"
                    "      setWebglOk(false);\n"
                    "      return;\n"
                    "    }\n"
                    "    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));\n"
                    "    renderer.toneMapping = THREE.ACESFilmicToneMapping;\n"
                    "    renderer.toneMappingExposure = 1.08;\n"
                    "    renderer.outputColorSpace = THREE.SRGBColorSpace;\n"
                    "    const scene = new THREE.Scene();\n"
                    "    const camera = new THREE.PerspectiveCamera(42, Math.max(1, el.clientWidth) / Math.max(1, el.clientHeight), 0.1, 100);\n"
                    "    camera.position.set(0, 1.5, 5.8);\n"
                    "    renderer.setSize(Math.max(1, el.clientWidth), Math.max(1, el.clientHeight));\n"
                    "    el.innerHTML = '';\n"
                    "    el.appendChild(renderer.domElement);\n"
                    "    scene.add(new THREE.HemisphereLight(0xffe4ec, 0x16040a, 0.65));\n"
                    "    const key = new THREE.DirectionalLight(0xff315c, 2.6);\n"
                    "    key.position.set(4, 6, 5);\n"
                    "    scene.add(key);\n"
                    "    const rim = new THREE.DirectionalLight(0x7cc7ff, 1.0);\n"
                    "    rim.position.set(-4, 2, -4);\n"
                    "    scene.add(rim);\n"
                    "    const specs = [\n"
                    "      ['cube', new THREE.BoxGeometry(1.2, 1.2, 1.2), -2.2],\n"
                    "      ['sphere', new THREE.SphereGeometry(0.75, 32, 32), 0],\n"
                    "      ['cone', new THREE.ConeGeometry(0.78, 1.5, 32), 2.2],\n"
                    "    ];\n"
                    "    const meshes = {};\n"
                    "    for (const [id, geo, x] of specs) {\n"
                    "      const mat = new THREE.MeshPhysicalMaterial({ color: 0xb90032, metalness: 0.45, roughness: 0.28, clearcoat: 0.7 });\n"
                    "      const m = new THREE.Mesh(geo, mat);\n"
                    "      m.position.x = x;\n"
                    "      m.userData.id = id;\n"
                    "      scene.add(m);\n"
                    "      meshes[id] = m;\n"
                    "    }\n"
                    "    meshesRef.current = meshes;\n"
                    "    const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;\n"
                    "    const ray = new THREE.Raycaster();\n"
                    "    const ptr = new THREE.Vector2();\n"
                    "    const onClick = (ev) => {\n"
                    "      const r = renderer.domElement.getBoundingClientRect();\n"
                    "      ptr.x = ((ev.clientX - r.left) / r.width) * 2 - 1;\n"
                    "      ptr.y = -((ev.clientY - r.top) / r.height) * 2 + 1;\n"
                    "      ray.setFromCamera(ptr, camera);\n"
                    "      const hits = ray.intersectObjects(Object.values(meshes));\n"
                    "      if (hits.length) {\n"
                    "        const hitId = hits[0].object.userData.id;\n"
                    "        setSelected((cur) => items.find((i) => i.id === hitId) || cur);\n"
                    "      }\n"
                    "    };\n"
                    "    const onResize = () => {\n"
                    "      const w = Math.max(1, el.clientWidth), h = Math.max(1, el.clientHeight);\n"
                    "      camera.aspect = w / h;\n"
                    "      camera.updateProjectionMatrix();\n"
                    "      renderer.setSize(w, h);\n"
                    "    };\n"
                    "    renderer.domElement.addEventListener('click', onClick);\n"
                    "    window.addEventListener('resize', onResize);\n"
                    "    let raf = 0, last = performance.now();\n"
                    "    const loop = (now) => {\n"
                    "      raf = requestAnimationFrame(loop);\n"
                    "      const dt = Math.min(0.05, (now - last) / 1000); last = now;\n"
                    "      const a = 1 - Math.exp(-5 * dt);\n"
                    "      camera.position.lerp(targetCamRef.current, a);\n"
                    "      camera.lookAt(lookRef.current);\n"
                    "      if (!reduced) Object.values(meshes).forEach((m) => { m.rotation.y += dt * 0.55; });\n"
                    "      renderer.render(scene, camera);\n"
                    "    };\n"
                    "    raf = requestAnimationFrame(loop);\n"
                    "    return () => {\n"
                    "      cancelAnimationFrame(raf);\n"
                    "      window.removeEventListener('resize', onResize);\n"
                    "      renderer.domElement.removeEventListener('click', onClick);\n"
                    "      Object.values(meshes).forEach((m) => { m.geometry.dispose(); m.material.dispose(); });\n"
                    "      renderer.dispose();\n"
                    "      el.innerHTML = '';\n"
                    "    };\n"
                    "  }, [status, items]);\n\n"
                    "  useEffect(() => {\n"
                    "    const posMap = { cube: -2.2, sphere: 0, cone: 2.2 };\n"
                    "    if (selected && posMap[selected.id] !== undefined) {\n"
                    "      targetCamRef.current.set(posMap[selected.id] * 0.45, 1.35, 5.1);\n"
                    "      lookRef.current.set(posMap[selected.id] * 0.35, 0, 0);\n"
                    "    }\n"
                    "    Object.entries(meshesRef.current).forEach(([id, m]) => {\n"
                    "      const active = selected && selected.id === id;\n"
                    "      m.material.color.setHex(active ? 0xff1744 : 0x5c0f24);\n"
                    "      m.scale.setScalar(active ? 1.15 : 0.95);\n"
                    "    });\n"
                    "  }, [selected]);\n\n"
                    "  return (\n"
                    "    <main className='wrap'>\n"
                    "      <header className='hdr'><h1>SUKUNA 3D Viewer</h1><span>Next.js • Three.js • Node API</span></header>\n"
                    "      <div className='grid'>\n"
                    "        <div className='stage' ref={mountRef}>\n"
                    "          {status === 'loading' && <p style={{ padding: 20 }}>Loading products...</p>}\n"
                    "          {status === 'error' && <div style={{ padding: 20 }}><p>Could not load products.</p><button className='btn' onClick={load}>Retry</button></div>}\n"
                    "          {!webglOk && <p style={{ padding: 20 }}>WebGL unavailable — use the product list to select items.</p>}\n"
                    "        </div>\n"
                    "        <aside className='panel' aria-label='Products'>\n"
                    "          {items.map((it) => (\n"
                    "            <button key={it.id} className={'item' + (selected?.id === it.id ? ' active' : '')} onClick={() => setSelected(it)}>\n"
                    "              <span>{it.name}</span><span>{inr(it.pricePaise)}</span>\n"
                    "            </button>\n"
                    "          ))}\n"
                    "          {selected && <div style={{ marginTop: 8, paddingTop: 10, borderTop: '1px solid #ff174444' }}><strong>{selected.name}</strong><p>{inr(selected.pricePaise)}</p></div>}\n"
                    "        </aside>\n"
                    "      </div>\n"
                    "    </main>\n"
                    "  );\n"
                    "}\n"
                ),
                "src/app/page.js": (
                    "import ProductViewer from '../components/ProductViewer';\n"
                    "export default function Page() { return <ProductViewer />; }\n"
                ),
                "tests/products.test.mjs": (
                    "import test from 'node:test';\n"
                    "import assert from 'node:assert/strict';\n"
                    "import { getProducts } from '../src/lib/products.mjs';\n"
                    "test('product lookup contract', () => {\n"
                    "  assert.equal(getProducts().status, 200);\n"
                    "  assert.equal(getProducts().body.items.length, 3);\n"
                    "  assert.equal(getProducts('cube').body.items[0].pricePaise, 129900);\n"
                    "  assert.equal(getProducts('').status, 400);\n"
                    "  assert.equal(getProducts('unknown').status, 404);\n"
                    "});\n"
                ),
            }

        written: list[str] = []
        for rel, content in files.items():
            fp = proj_root / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content, encoding="utf-8")
            written.append(rel)

        ws_id = re.sub(r"[^a-z0-9_-]+", "_", safe_name)[:32] or "web_site"
        self.register_workspace(ws_id, str(proj_root), trusted=True, label=safe_name)
        try:
            from core.active_task_state import ACTIVE_TASK_STATE
            ACTIVE_TASK_STATE.update(
                workspace_id=ws_id,
                project_root=str(proj_root),
                current_goal=f"Build {tpl} 3D site '{safe_name}'",
                last_action="scaffold_web_project",
                last_status=f"created {len(written)} files ({tpl})",
                next_step="Run run_npm_bg(script='install') or run_npm_bg(script='test')",
                file_touched=written[-1],
            )
        except Exception:
            pass

        editor_res = self.open_editor(ide="vscode", workspace_id=ws_id) if open_vscode else {"launch_sent": False}
        return {
            "ok": True,
            "template": tpl,
            "workspace_id": ws_id,
            "root": str(proj_root),
            "files_created": written,
            "vscode": editor_res,
            "next_step": "Call coding_mode(action='run_npm_bg', workspace_id='" + ws_id + "', script='install') to install deps without blocking voice.",
        }

    # ── Dedicated 3D Portfolio Scaffolder (Next.js + Three.js + Node API) ────
    def scaffold_portfolio_project(
        self,
        *,
        path: str,
        name: str = "sukuna-portfolio",
        template: str = "portfolio-creative",
        owner_name: str = "Sajal Srivastava",
        role: str = "Creative Full-Stack Developer",
        tagline: str = "",
        accent: str = "",
        projects: list[dict[str, Any]] | None = None,
        open_vscode: bool = True,
    ) -> dict[str, Any]:
        """Create a complete customizable 3D portfolio project with zero-dep preview & tests."""
        from core.portfolio_knowledge import audit_portfolio_dir
        from core.portfolio_templates import build_portfolio_files

        raw = str(path or "").strip()
        if not raw or _is_forbidden_raw_path(raw):
            return {"ok": False, "error": "Provide a valid target folder path (e.g. D:\\Developer\\my-portfolio)."}
        proj_root = Path(raw).expanduser().resolve()
        if _is_system_protected(proj_root):
            return {"ok": False, "error": f"Refused to scaffold inside Windows system folder: {proj_root}"}
        tpl = str(template or "portfolio-creative").strip().lower()
        if tpl not in ("portfolio-creative", "portfolio-minimal"):
            return {"ok": False, "error": f"Unknown portfolio template '{template}'. Use: portfolio-creative | portfolio-minimal"}
        proj_root.mkdir(parents=True, exist_ok=True)
        safe_name = re.sub(r"[^a-z0-9-]+", "-", str(name or proj_root.name).lower()).strip("-") or "sukuna-portfolio"

        files = build_portfolio_files(
            safe_name=safe_name,
            template=tpl,
            owner_name=owner_name,
            role=role,
            tagline=tagline,
            accent=accent,
            projects=projects,
        )
        written: list[str] = []
        for rel, content in files.items():
            fp = proj_root / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content, encoding="utf-8")
            written.append(rel)

        ws_id = re.sub(r"[^a-z0-9_-]+", "_", safe_name)[:32] or "portfolio_site"
        self.register_workspace(ws_id, str(proj_root), trusted=True, label=safe_name)
        audit = audit_portfolio_dir(proj_root)
        try:
            from core.active_task_state import ACTIVE_TASK_STATE
            ACTIVE_TASK_STATE.update(
                workspace_id=ws_id,
                project_root=str(proj_root),
                current_goal=f"Build {tpl} 3D portfolio for {owner_name}",
                last_action="scaffold_portfolio",
                last_status=f"created {len(written)} files (audit {audit.get('score', '?')})",
                next_step="Run run_npm_bg(script='test') and portfolio_preview_test to verify live.",
                file_touched="preview/index.html",
            )
        except Exception:
            pass

        editor_res = self.open_editor(ide="vscode", workspace_id=ws_id) if open_vscode else {"launch_sent": False}
        return {
            "ok": True,
            "template": tpl,
            "workspace_id": ws_id,
            "owner_name": owner_name,
            "role": role,
            "root": str(proj_root),
            "files_created": written,
            "audit": audit,
            "vscode": editor_res,
            "next_step": (
                f"Call coding_mode(action='run_npm_bg', workspace_id='{ws_id}', script='test') "
                f"and coding_mode(action='portfolio_preview_test', workspace_id='{ws_id}')."
            ),
        }

    # ── Non-blocking npm background runner (prevents WebSocket reconnects!) ──
    def run_npm_bg(self, *, workspace_id: str, script: str = "test") -> dict[str, Any]:
        sc = str(script or "test").strip().lower()
        if sc not in ("install", "build", "dev", "test"):
            return {"ok": False, "error": "script must be one of: install | build | dev | test"}
        found = inventory_toolchains()["found"]
        if "npm" not in found:
            return {"ok": False, "error": "npm not found on PATH."}
        try:
            entry, root = self._resolve_workspace(workspace_id)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        if not entry.get("trusted"):
            return {"ok": False, "error": "Workspace untrusted."}

        cmd = [found["npm"], "install"] if sc == "install" else [found["npm"], "run", sc]
        if sc == "test":
            cmd = [found["npm"], "test"]
        job_id = uuid.uuid4().hex[:8]
        proc = subprocess.Popen(
            cmd,
            cwd=str(root),
            env=self._minimal_env(root),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        job = _OwnedJob(job_id=job_id, workspace_id=workspace_id, target_id=f"npm.{sc}", proc=proc, started_at=time.monotonic())
        with self._jobs_lock:
            self._jobs[job_id] = job
            self._bg_outputs[job_id] = {"status": "running", "output": "", "exit_code": None, "target": f"npm.{sc}"}

        def _watch():
            chunks: list[str] = []
            try:
                if proc.stdout is not None:
                    for ln in proc.stdout:
                        chunks.append(ln)
                        if sum(len(x) for x in chunks) > 12000:
                            chunks = chunks[-80:]
                rc = proc.wait()
            except Exception as exc:
                chunks.append(f"\n[watch error: {exc}]")
                rc = -1
            finally:
                try:
                    if proc.stdout is not None:
                        proc.stdout.close()
                except Exception:
                    pass
                job.done = True
            st = "cancelled" if job.cancelled else ("passed" if rc == 0 else "failed")
            safe = redact_and_flag_untrusted("".join(chunks), max_chars=4000)
            with self._jobs_lock:
                self._bg_outputs[job_id] = {
                    "status": st,
                    "exit_code": rc,
                    "duration_s": round(time.monotonic() - job.started_at, 2),
                    "target": f"npm.{sc}",
                    "output": safe["text"],
                }
            try:
                from core.active_task_state import ACTIVE_TASK_STATE
                ACTIVE_TASK_STATE.update(last_action=f"npm.{sc}", last_status=f"{st} (exit {rc})")
            except Exception:
                pass

        threading.Thread(target=_watch, name=f"sukuna-npm-{job_id}", daemon=True).start()
        try:
            from core.active_task_state import ACTIVE_TASK_STATE
            ACTIVE_TASK_STATE.update(workspace_id=workspace_id, project_root=str(root), last_action=f"npm.{sc}", last_status=f"running (job {job_id})")
        except Exception:
            pass
        return {"ok": True, "job_id": job_id, "status": "running", "target": f"npm.{sc}", "cwd": str(root)}

    def job_status(self, job_id: str) -> dict[str, Any]:
        jid = str(job_id or "").strip()
        with self._jobs_lock:
            if jid not in self._bg_outputs:
                return {"ok": False, "error": f"Unknown background job_id '{jid}'."}
            return {"ok": True, "job_id": jid, **self._bg_outputs[jid]}


CODING_ENGINE = CodingModeEngine(auto_seed_pc=True)
