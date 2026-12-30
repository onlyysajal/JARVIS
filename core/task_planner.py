"""Multi-step autonomous task planner & DAG execution engine.

Features:
  • Breaks complex tasks into ordered TaskSteps with explicit dependencies.
  • Executes independent 'safe' steps concurrently via ThreadPoolExecutor.
  • Retries transient errors with bounded backoff.
  • Runs optional post-step verify() callbacks to confirm real outcomes.
  • Forces 'privileged' / 'destructive' steps behind core.confirm approval gate
    (never auto-executed without explicit user authorization).
  • Persists execution history to runtime/planner.sqlite3.
"""

from __future__ import annotations

import json
import platform
import shutil
import sqlite3
import subprocess
import sys
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from core import confirm as confirm_gate
from core.runtime_paths import RUNTIME_DIR, ensure_runtime_dirs

_VALID_RISKS = ("safe", "privileged", "destructive")


@dataclass
class TaskStep:
    id: str
    title: str
    action: Callable[[dict[str, Any]], Any]
    depends_on: list[str] = field(default_factory=list)
    risk: str = "safe"  # safe | privileged | destructive
    retries: int = 0
    retry_delay_s: float = 0.5
    verify: Callable[[Any], bool] | None = None
    detail: str = ""

    def __post_init__(self) -> None:
        if self.risk not in _VALID_RISKS:
            raise ValueError(f"Invalid step risk '{self.risk}' (expected one of {_VALID_RISKS})")


@dataclass
class StepOutcome:
    id: str
    title: str
    status: str  # completed | failed | skipped | awaiting_approval
    risk: str
    attempts: int
    duration_s: float
    output: str = ""
    error: str = ""
    verified: bool | None = None


class TaskPlanner:
    """DAG task runner with concurrent safe execution, retries, verification, and SQLite logs."""

    def __init__(self, db_path: Path | None = None, max_workers: int = 3):
        ensure_runtime_dirs()
        self.db_path = Path(db_path or (RUNTIME_DIR / "planner.sqlite3"))
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.max_workers = max(1, min(8, int(max_workers)))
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
                CREATE TABLE IF NOT EXISTS plan_runs (
                    run_id TEXT PRIMARY KEY,
                    goal TEXT NOT NULL,
                    status TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    summary_json TEXT NOT NULL
                )
                """
            )
            db.commit()

    def _save_run(self, run_id: str, goal: str, status: str, started_at: str, summary: dict[str, Any]) -> None:
        with closing(self._connect()) as db:
            db.execute(
                """
                INSERT INTO plan_runs(run_id, goal, status, started_at, finished_at, summary_json)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    status=excluded.status,
                    finished_at=excluded.finished_at,
                    summary_json=excluded.summary_json
                """,
                (
                    run_id,
                    goal,
                    status,
                    started_at,
                    datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    json.dumps(summary, ensure_ascii=False),
                ),
            )
            db.commit()

    def recent_runs(self, limit: int = 10) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT run_id, goal, status, started_at, finished_at, summary_json "
                "FROM plan_runs ORDER BY started_at DESC LIMIT ?",
                (max(1, limit),),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["summary"] = json.loads(d.pop("summary_json"))
            except Exception:
                d["summary"] = {}
            out.append(d)
        return out

    @staticmethod
    def _validate_dag(steps: list[TaskStep]) -> dict[str, TaskStep]:
        by_id: dict[str, TaskStep] = {}
        for s in steps:
            if s.id in by_id:
                raise ValueError(f"Duplicate step id: {s.id}")
            by_id[s.id] = s
        for s in steps:
            for dep in s.depends_on:
                if dep not in by_id:
                    raise ValueError(f"Step '{s.id}' depends on unknown step '{dep}'")
        # Cycle check via DFS coloring
        color: dict[str, int] = {}

        def dfs(nid: str) -> None:
            color[nid] = 1
            for dep in by_id[nid].depends_on:
                st = color.get(dep, 0)
                if st == 1:
                    raise ValueError(f"Cycle detected involving step '{nid}' -> '{dep}'")
                if st == 0:
                    dfs(dep)
            color[nid] = 2

        for sid in by_id:
            if color.get(sid, 0) == 0:
                dfs(sid)
        return by_id

    def _run_step(self, step: TaskStep, context: dict[str, Any]) -> StepOutcome:
        if step.risk in ("privileged", "destructive"):
            msg = confirm_gate.request(
                key=f"planner-{step.id}",
                title=f"Approve step: {step.title}",
                detail=step.detail or f"Risk level: {step.risk}. Explicit approval required.",
                run=lambda: str(step.action(context)),
            )
            return StepOutcome(
                id=step.id,
                title=step.title,
                status="awaiting_approval",
                risk=step.risk,
                attempts=0,
                duration_s=0.0,
                output=msg,
                verified=None,
            )

        started = time.monotonic()
        last_err = ""
        attempts = 0
        max_attempts = max(1, step.retries + 1)
        for attempt in range(1, max_attempts + 1):
            attempts = attempt
            try:
                res = step.action(context)
                verified = bool(step.verify(res)) if step.verify is not None else True
                if not verified:
                    last_err = "Post-step verification returned False."
                    if attempt < max_attempts:
                        time.sleep(step.retry_delay_s * attempt)
                        continue
                    return StepOutcome(
                        id=step.id,
                        title=step.title,
                        status="failed",
                        risk=step.risk,
                        attempts=attempts,
                        duration_s=round(time.monotonic() - started, 3),
                        output=str(res)[:800],
                        error=last_err,
                        verified=False,
                    )
                context[step.id] = res
                return StepOutcome(
                    id=step.id,
                    title=step.title,
                    status="completed",
                    risk=step.risk,
                    attempts=attempts,
                    duration_s=round(time.monotonic() - started, 3),
                    output=str(res)[:800],
                    verified=True,
                )
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                if attempt < max_attempts:
                    time.sleep(step.retry_delay_s * attempt)
        return StepOutcome(
            id=step.id,
            title=step.title,
            status="failed",
            risk=step.risk,
            attempts=attempts,
            duration_s=round(time.monotonic() - started, 3),
            error=last_err,
            verified=False,
        )

    def execute(self, goal: str, steps: list[TaskStep]) -> dict[str, Any]:
        by_id = self._validate_dag(steps)
        run_id = uuid.uuid4().hex[:12]
        started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        context: dict[str, Any] = {}
        outcomes: dict[str, StepOutcome] = {}
        pending = set(by_id.keys())
        in_flight: dict[Future[StepOutcome], str] = {}

        with ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="sukuna-plan") as pool:
            while pending or in_flight:
                # Skip steps whose dependency failed or paused for approval
                progressed = True
                while progressed:
                    progressed = False
                    for sid in list(pending):
                        deps = by_id[sid].depends_on
                        bad = [d for d in deps if d in outcomes and outcomes[d].status != "completed"]
                        if bad:
                            outcomes[sid] = StepOutcome(
                                id=sid,
                                title=by_id[sid].title,
                                status="skipped",
                                risk=by_id[sid].risk,
                                attempts=0,
                                duration_s=0.0,
                                error=f"Blocked by dependency: {', '.join(bad)}",
                            )
                            pending.remove(sid)
                            progressed = True

                # Submit all ready steps concurrently
                for sid in list(pending):
                    deps = by_id[sid].depends_on
                    if all(d in outcomes and outcomes[d].status == "completed" for d in deps):
                        pending.remove(sid)
                        fut = pool.submit(self._run_step, by_id[sid], context)
                        in_flight[fut] = sid

                if not in_flight:
                    break
                done, _ = wait(set(in_flight.keys()), return_when=FIRST_COMPLETED)
                for fut in done:
                    sid = in_flight.pop(fut)
                    outcomes[sid] = fut.result()

        ordered = [outcomes[s.id].__dict__ for s in steps]
        statuses = {o["status"] for o in ordered}
        if "failed" in statuses:
            overall = "failed"
        elif "awaiting_approval" in statuses:
            overall = "awaiting_approval"
        else:
            overall = "completed"

        summary = {"run_id": run_id, "goal": goal, "status": overall, "steps": ordered}
        self._save_run(run_id, goal, overall, started_at, summary)
        return summary


def _tool_version(cmd: list[str]) -> str:
    exe = shutil.which(cmd[0])
    if not exe:
        return "MISSING"
    try:
        r = subprocess.run(
            [exe, *cmd[1:]],
            capture_output=True, text=True, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = (r.stdout or r.stderr or "").strip().splitlines()
        return out[0][:120] if out else "installed"
    except Exception as exc:
        return f"error: {exc}"


def build_dev_env_check_plan(target_dir: str | None = None) -> list[TaskStep]:
    """Real multi-step read-only developer environment analysis plan."""
    root = Path(target_dir or Path.cwd()).resolve()

    def _check_python(_ctx):
        return {
            "executable": sys.executable,
            "version": platform.python_version(),
            "os": f"{platform.system()} {platform.release()}",
        }

    def _check_tools(_ctx):
        return {
            "git": _tool_version(["git", "--version"]),
            "node": _tool_version(["node", "--version"]),
            "npm": _tool_version(["npm", "--version"]),
            "winget": _tool_version(["winget", "--version"]),
            "code": _tool_version(["code", "--version"]),
        }

    def _check_packages(_ctx):
        import importlib.util
        key_mods = ("PyQt6", "google.genai", "sounddevice", "numpy", "psutil", "playwright", "cryptography", "openwakeword", "pywinauto", "serial", "keyring")
        status = {m: (importlib.util.find_spec(m) is not None) for m in key_mods}
        return {"installed": [k for k, v in status.items() if v], "missing": [k for k, v in status.items() if not v]}

    def _check_resources(_ctx):
        import psutil
        vm = psutil.virtual_memory()
        du = shutil.disk_usage(str(root))
        return {
            "ram_total_gb": round(vm.total / (1024 ** 3), 2),
            "ram_available_gb": round(vm.available / (1024 ** 3), 2),
            "disk_free_gb": round(du.free / (1024 ** 3), 2),
        }

    def _summarize(ctx):
        missing = ctx["packages"]["missing"]
        recs = []
        if missing:
            recs.append(f"Optional/phase packages not installed: {', '.join(missing)}")
        for tool, ver in ctx["tools"].items():
            if ver == "MISSING":
                recs.append(f"CLI tool not on PATH: {tool}")
        return {
            "project_root": str(root),
            "recommendations": recs or ["Environment looks healthy."],
        }

    return [
        TaskStep(id="python", title="Inspect Python & OS runtime", action=_check_python, verify=lambda r: bool(r.get("version"))),
        TaskStep(id="tools", title="Inspect CLI tools (git, node, winget, code)", action=_check_tools),
        TaskStep(id="packages", title="Inspect key Python packages", action=_check_packages),
        TaskStep(id="resources", title="Check RAM & disk capacity", action=_check_resources),
        TaskStep(
            id="plan_summary",
            title="Synthesize environment recommendations",
            action=_summarize,
            depends_on=["python", "tools", "packages", "resources"],
        ),
    ]
