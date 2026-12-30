"""Project Intelligence Engine — static architecture analysis & persistent project memory."""

from __future__ import annotations

import json
import os
import py_compile
import re
from collections import Counter
from pathlib import Path
from typing import Any

from core.dev_event_bus import EVENT_BUS, DevEventBus
from memory import memory_manager

_SKIP_DIRS = {
    ".git", ".venv", "venv", "env", "node_modules", "__pycache__",
    "build", "dist", ".pytest_cache", ".next", "runtime",
}
_EXT_LANG = {
    ".py": "Python", ".pyw": "Python", ".js": "JavaScript", ".mjs": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript/React", ".jsx": "JavaScript/React",
    ".html": "HTML", ".css": "CSS", ".json": "JSON", ".sql": "SQL",
    ".dart": "Dart", ".java": "Java", ".cs": "C#", ".md": "Markdown", ".yml": "YAML", ".yaml": "YAML",
}
_ENV_REF_RE = re.compile(r"(?:os\.environ(?:\.get)?\(|process\.env\.)['\"]?([A-Z][A-Z0-9_]{2,})")
_ROUTE_RE = re.compile(r"@(?:app|router)\.(?:get|post|put|delete|patch|websocket)\(\s*['\"]([^'\"]+)")


def analyze_project(project_dir: str | Path, *, persist: bool = True, bus: DevEventBus | None = None) -> dict[str, Any]:
    """Perform real static analysis of a project directory and optionally store in SQLite memory."""
    root = Path(project_dir).expanduser().resolve()
    if not root.is_dir():
        return {"ok": False, "error": f"Project folder does not exist: {root}"}

    ev = bus or EVENT_BUS
    ev.emit("file", "project_scan_start", status="running", actor="project_intelligence", project=str(root), target=root.name)

    lang_counts: Counter[str] = Counter()
    top_dirs: set[str] = set()
    files_sample: list[str] = []
    routes: list[str] = []
    env_vars: set[str] = set()
    frameworks: set[str] = set()
    db_hints: set[str] = set()
    py_syntax_errors: list[dict[str, str]] = []
    total_files = 0

    for cur, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
        rel_cur = Path(cur).relative_to(root)
        if rel_cur.parts:
            top_dirs.add(rel_cur.parts[0])
        for nm in sorted(names):
            full = Path(cur) / nm
            total_files += 1
            ext = full.suffix.lower()
            if ext in _EXT_LANG:
                lang_counts[_EXT_LANG[ext]] += 1
            rel_s = str(full.relative_to(root))
            if len(files_sample) < 60:
                files_sample.append(rel_s)

            # Inspect small source files safely for architecture hints
            if ext in (".py", ".js", ".ts", ".tsx", ".jsx", ".json") and full.stat().st_size < 180_000:
                try:
                    txt = full.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                for m in _ENV_REF_RE.findall(txt):
                    env_vars.add(m)
                if ext == ".py":
                    for rm in _ROUTE_RE.findall(txt):
                        if len(routes) < 40:
                            routes.append(rm)
                    for kw, fw in (("PyQt6", "PyQt6"), ("fastapi", "FastAPI"), ("flask", "Flask"), ("django", "Django"), ("playwright", "Playwright"), ("google.genai", "Gemini SDK")):
                        if kw in txt:
                            frameworks.add(fw)
                    for kw, db in (("sqlite3", "SQLite"), ("sqlalchemy", "SQLAlchemy"), ("psycopg", "PostgreSQL"), ("pymongo", "MongoDB")):
                        if kw in txt:
                            db_hints.add(db)
                    if total_files <= 250:
                        try:
                            py_compile.compile(str(full), doraise=True)
                        except py_compile.PyCompileError as exc:
                            py_syntax_errors.append({"file": rel_s, "error": str(exc.msg)[:200]})
                elif ext in (".ts", ".tsx", ".js", ".jsx"):
                    for kw, fw in (("next/", "Next.js"), ("react", "React"), ("three", "Three.js"), ("express", "Express"), ("tailwindcss", "Tailwind")):
                        if kw in txt.lower():
                            frameworks.add(fw)

    deps: dict[str, Any] = {}
    req = root / "requirements.txt"
    if req.is_file():
        lines = [ln.split("#")[0].strip() for ln in req.read_text(encoding="utf-8", errors="ignore").splitlines()]
        deps["python_requirements_count"] = len([ln for ln in lines if ln])
    pkg = root / "package.json"
    if pkg.is_file():
        try:
            pd = json.loads(pkg.read_text(encoding="utf-8"))
            deps["npm_dependencies"] = sorted((pd.get("dependencies") or {}).keys())[:40]
            deps["npm_scripts"] = sorted((pd.get("scripts") or {}).keys())[:20]
        except Exception:
            pass
    pub = root / "pubspec.yaml"
    if pub.is_file():
        frameworks.add("Flutter/Dart")

    report: dict[str, Any] = {
        "ok": True,
        "project_name": root.name,
        "project_path": str(root),
        "total_files": total_files,
        "top_directories": sorted(top_dirs)[:30],
        "languages": dict(lang_counts.most_common(10)),
        "frameworks": sorted(frameworks),
        "databases": sorted(db_hints),
        "dependencies": deps,
        "api_routes_sample": sorted(set(routes))[:25],
        "env_var_names": sorted(env_vars)[:25],
        "has_git": (root / ".git").exists(),
        "python_syntax_errors": py_syntax_errors[:15],
        "files_sample": files_sample,
    }

    if persist:
        try:
            summary = (
                f"Path={root}; Langs={list(lang_counts.keys())[:4]}; "
                f"Frameworks={sorted(frameworks)[:5]}; DB={sorted(db_hints)}; "
                f"Files={total_files}; Git={report['has_git']}"
            )
            memory_manager._sqlite_store.upsert(
                "projects",
                root.name.lower().replace(" ", "_")[:48],
                summary,
                scope="project",
                priority=1,
                tags=["project", "architecture"],
            )
        except Exception:
            pass

    ev.emit(
        "file", "project_scan_done",
        status="completed", actor="project_intelligence", project=str(root), target=root.name,
        detail={"files": total_files, "frameworks": report["frameworks"], "syntax_errors": len(py_syntax_errors)},
    )
    return report
