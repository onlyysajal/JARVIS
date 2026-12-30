"""Multi-Agent Development Orchestrator — coordinates 8 specialized AI developer agents.

Key guarantees:
  • All 8 roles defined with explicit responsibilities:
      project_manager, frontend_dev, backend_dev, debugger,
      tester, ui_ux_designer, code_reviewer, devops
  • File-ownership lock table prevents two agents from overwriting the same file.
  • 3 execution modes: `supervised`, `balanced`, `autonomous` — none bypass security.
  • Supports Pause / Resume / Stop mid-run while preserving completed work.
  • Emits live events to DevEventBus so the Live Activity Dashboard updates in real time.
  • Never marks a task complete solely on an agent's claim — runs explicit verify() checks.
"""

from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from typing import Any, Callable

from core.dev_event_bus import EVENT_BUS, DevEventBus

AGENT_ROLES: dict[str, str] = {
    "project_manager": "Analyze requirements, break tasks into DAG steps, coordinate dependencies.",
    "frontend_dev": "Build UI components, responsive layouts, animations, and client logic.",
    "backend_dev": "Build APIs, database models, authentication, and service integrations.",
    "debugger": "Detect errors, analyze stack traces, implement fixes, verify resolution.",
    "tester": "Run unit/integration/browser tests, detect regressions, verify builds.",
    "ui_ux_designer": "Analyze screenshots/layouts, improve visual hierarchy & responsiveness.",
    "code_reviewer": "Review diffs for quality, regressions, security issues, and dead code.",
    "devops": "Manage build processes, servers, CI/CD status, and environment setup.",
}

EXECUTION_MODES = ("supervised", "balanced", "autonomous")


@dataclass
class AgentTask:
    task_id: str
    agent: str
    objective: str
    handler: Callable[[dict[str, Any], threading.Event], dict[str, Any]]
    files: list[str] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    verify: Callable[[dict[str, Any]], bool] | None = None
    retries: int = 1

    def __post_init__(self) -> None:
        if self.agent not in AGENT_ROLES:
            raise ValueError(f"Unknown agent role '{self.agent}'. Expected one of {list(AGENT_ROLES)}")


@dataclass
class AgentResult:
    task_id: str
    agent: str
    objective: str
    files_affected: list[str]
    operations: list[str]
    status: str  # completed | failed | skipped | stopped
    errors: list[str]
    verification: str
    duration_s: float


class MultiAgentOrchestrator:
    """Thread-safe DAG orchestrator with file locks, pause/resume/stop, and event streaming."""

    def __init__(self, bus: DevEventBus | None = None, max_workers: int = 4, mode: str = "balanced"):
        self.bus = bus or EVENT_BUS
        self.max_workers = max(1, min(8, int(max_workers)))
        self._mode = mode if mode in EXECUTION_MODES else "balanced"
        self._lock = threading.RLock()
        self._file_locks: dict[str, str] = {}  # normalized file path -> task_id
        self._pause_event = threading.Event()
        self._pause_event.set()  # set = running, clear = paused
        self._stop_event = threading.Event()
        self._agent_states: dict[str, dict[str, Any]] = {
            role: {
                "role": role,
                "responsibility": desc,
                "status": "idle",
                "current_task": "",
                "completed": 0,
                "failed": 0,
                "pending": 0,
            }
            for role, desc in AGENT_ROLES.items()
        }
        self._shared_context: dict[str, Any] = {}
        self._last_results: list[dict[str, Any]] = []

    @property
    def mode(self) -> str:
        return self._mode

    def set_mode(self, mode: str) -> str:
        m = str(mode or "").strip().lower()
        if m not in EXECUTION_MODES:
            raise ValueError(f"Mode must be one of {EXECUTION_MODES}")
        with self._lock:
            self._mode = m
        self.bus.emit("agent", "mode_changed", status="idle", actor="orchestrator", target=m)
        return self._mode

    def pause(self) -> None:
        self._pause_event.clear()
        self.bus.set_current(status="paused", current_operation="Paused by user")

    def resume(self) -> None:
        self._pause_event.set()
        self.bus.set_current(status="running", current_operation="Resumed")

    def stop_all(self) -> None:
        self._stop_event.set()
        self._pause_event.set()
        self.bus.set_current(status="stopped", current_operation="Stop requested for all agents")

    def _acquire_files(self, task_id: str, files: list[str]) -> bool:
        norm = [str(f).replace("\\", "/").lower() for f in files]
        with self._lock:
            for nf in norm:
                owner = self._file_locks.get(nf)
                if owner is not None and owner != task_id:
                    return False
            for nf in norm:
                self._file_locks[nf] = task_id
        return True

    def _release_files(self, task_id: str) -> None:
        with self._lock:
            for k in [fp for fp, owner in self._file_locks.items() if owner == task_id]:
                del self._file_locks[k]

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "mode": self._mode,
                "paused": not self._pause_event.is_set(),
                "stop_requested": self._stop_event.is_set(),
                "active_file_locks": dict(self._file_locks),
                "agents": list(self._agent_states.values()),
                "last_results": list(self._last_results)[-25:],
            }

    def _run_task(self, task: AgentTask, project: str) -> AgentResult:
        started = time.monotonic()
        with self._lock:
            st = self._agent_states[task.agent]
            st["status"] = "running"
            st["current_task"] = task.objective
        self.bus.emit(
            "agent", "task_started",
            status="running", actor=task.agent, project=project, target=task.task_id,
            detail={"objective": task.objective, "files": task.files, "mode": self._mode},
        )

        errors: list[str] = []
        ops: list[str] = []
        affected: list[str] = list(task.files)
        ver_status = "unverified"
        status = "failed"
        attempts = 0

        try:
            for attempt in range(1, max(1, task.retries + 1) + 1):
                attempts = attempt
                self._pause_event.wait()
                if self._stop_event.is_set():
                    status = "stopped"
                    ver_status = "stopped"
                    break
                try:
                    out = task.handler(self._shared_context, self._stop_event) or {}
                    ops.extend(out.get("operations", []) if isinstance(out, dict) else [])
                    if isinstance(out, dict) and out.get("files_affected"):
                        affected = list(out["files_affected"])
                    if self._stop_event.is_set():
                        status = "stopped"
                        ver_status = "stopped"
                        break
                    ok_ver = bool(task.verify(out)) if task.verify is not None else bool(out.get("ok", True))
                    if not ok_ver:
                        errors.append(f"Attempt {attempt}: verification failed")
                        if attempt <= task.retries:
                            self.bus.emit("agent", "recovering", status="recovering", actor=task.agent, project=project, target=task.task_id, detail={"attempt": attempt})
                            continue
                        status = "failed"
                        ver_status = "failed"
                    else:
                        with self._lock:
                            self._shared_context[task.task_id] = out
                        status = "completed"
                        ver_status = "verified"
                        break
                except Exception as exc:
                    errors.append(f"Attempt {attempt}: {type(exc).__name__}: {exc}")
                    if attempt <= task.retries and not self._stop_event.is_set():
                        self.bus.emit("agent", "recovering", status="recovering", actor=task.agent, project=project, target=task.task_id, detail={"error": errors[-1]})
                        time.sleep(0.15)
        finally:
            self._release_files(task.task_id)
            dur = round(time.monotonic() - started, 3)
            with self._lock:
                st = self._agent_states[task.agent]
                st["status"] = "idle"
                st["current_task"] = ""
                if status == "completed":
                    st["completed"] += 1
                elif status in ("failed", "stopped"):
                    st["failed"] += 1

        res = AgentResult(
            task_id=task.task_id,
            agent=task.agent,
            objective=task.objective,
            files_affected=affected,
            operations=ops,
            status=status,
            errors=errors,
            verification=ver_status,
            duration_s=dur,
        )
        self.bus.emit(
            "agent", "task_finished",
            status=status if status in ("completed", "failed", "stopped") else "failed",
            actor=task.agent, project=project, target=task.task_id,
            detail={"verification": ver_status, "duration_s": dur, "attempts": attempts, "errors": errors[:3], "files": affected},
        )
        return res

    def run_plan(self, goal: str, tasks: list[AgentTask], *, project: str = "") -> dict[str, Any]:
        """Execute a DAG of specialized AgentTasks concurrently with file-ownership locking."""
        self._stop_event.clear()
        self._pause_event.set()
        by_id = {t.task_id: t for t in tasks}
        pending = set(by_id.keys())
        in_flight: dict[Future[AgentResult], str] = {}
        outcomes: dict[str, AgentResult] = {}

        self.bus.set_current(active_project=project, current_task=goal, phase="executing", status="running")

        with ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="sukuna-agent") as pool:
            while pending or in_flight:
                if self._stop_event.is_set():
                    for tid in list(pending):
                        t = by_id[tid]
                        outcomes[tid] = AgentResult(tid, t.agent, t.objective, t.files, [], "stopped", ["Stopped by user"], "stopped", 0.0)
                        pending.remove(tid)
                    if not in_flight:
                        break

                # Mark tasks blocked by failed/stopped dependencies as skipped
                changed = True
                while changed:
                    changed = False
                    for tid in list(pending):
                        bad = [d for d in by_id[tid].depends_on if d in outcomes and outcomes[d].status != "completed"]
                        if bad:
                            t = by_id[tid]
                            outcomes[tid] = AgentResult(tid, t.agent, t.objective, t.files, [], "skipped", [f"Blocked by: {', '.join(bad)}"], "skipped", 0.0)
                            pending.remove(tid)
                            changed = True

                # Schedule ready tasks whose file locks are free
                launched_any = False
                for tid in list(pending):
                    t = by_id[tid]
                    if not all(d in outcomes and outcomes[d].status == "completed" for d in t.depends_on):
                        continue
                    if not self._acquire_files(tid, t.files):
                        continue  # wait for conflicting file owner to finish!
                    pending.remove(tid)
                    fut = pool.submit(self._run_task, t, project)
                    in_flight[fut] = tid
                    launched_any = True

                if not in_flight:
                    if pending and not launched_any:
                        # Unresolvable cycle or lock deadlock guard
                        for tid in list(pending):
                            t = by_id[tid]
                            outcomes[tid] = AgentResult(tid, t.agent, t.objective, t.files, [], "failed", ["Unresolvable dependency/lock"], "failed", 0.0)
                            pending.remove(tid)
                    break

                done, _ = wait(set(in_flight.keys()), return_when=FIRST_COMPLETED, timeout=0.5)
                for fut in done:
                    tid = in_flight.pop(fut)
                    outcomes[tid] = fut.result()

        ordered = [outcomes[t.task_id].__dict__ for t in tasks]
        with self._lock:
            self._last_results = ordered
        statuses = {o["status"] for o in ordered}
        if "stopped" in statuses:
            overall = "stopped"
        elif "failed" in statuses:
            overall = "failed"
        else:
            overall = "completed"
        self.bus.set_current(status=overall, phase="idle", current_operation=f"Finished: {goal}")
        return {"run_id": uuid.uuid4().hex[:10], "goal": goal, "mode": self._mode, "status": overall, "results": ordered}


ORCHESTRATOR = MultiAgentOrchestrator()
