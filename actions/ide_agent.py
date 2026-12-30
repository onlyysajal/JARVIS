"""Unified voice & AI tool bridge for SUKUNA's Autonomous IDE Development Agent.

Connects:
  • Antigravity & VS Code adapters (core/ide_adapters.py)
  • Multi-shell terminal & background servers (core/terminal_manager.py)
  • Project Intelligence & persistent dev memory (core/project_intelligence.py)
  • Automatic checkpoints, diffs & safe restore (core/checkpoint_manager.py)
  • 8-Agent Multi-Agent Orchestrator (core/multi_agent_orchestrator.py)
  • Live Activity Dashboard WebSocket server (core/dev_dashboard.py)
  • Live Playwright browser testing (HTTP, console errors, network failures)
"""

from __future__ import annotations

import json
import webbrowser
from pathlib import Path
from typing import Any

from core.checkpoint_manager import CHECKPOINT_MANAGER
from core.dev_dashboard import DASHBOARD
from core.dev_event_bus import EVENT_BUS
from core.ide_adapters import IDEIntegrationManager
from core.multi_agent_orchestrator import ORCHESTRATOR, AgentTask
from core.project_intelligence import analyze_project
from core.runtime_paths import BASE_DIR
from core.terminal_manager import TERMINAL_MANAGER, detect_shells

_IDE = IDEIntegrationManager(EVENT_BUS)


def _browser_test(url: str) -> dict[str, Any]:
    """Real Playwright headless Chromium verification of a local or web URL."""
    target = str(url or "").strip()
    if not (target.startswith("http://") or target.startswith("https://")):
        return {"ok": False, "error": "Provide an http:// or https:// URL."}
    console_errors: list[str] = []
    failed_requests: list[str] = []
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            page.on("console", lambda m: console_errors.append(m.text[:200]) if m.type == "error" else None)
            page.on("requestfailed", lambda req: failed_requests.append(f"{req.method} {req.url[:120]}"))
            resp = page.goto(target, wait_until="domcontentloaded", timeout=15000)
            status = resp.status if resp else 0
            title = page.title()
            buttons = page.locator("button").count()
            inputs = page.locator("input,textarea,select").count()
            browser.close()
        ok = status < 400 and not console_errors and not failed_requests
        return {
            "ok": ok,
            "url": target,
            "http_status": status,
            "title": title,
            "buttons": buttons,
            "form_controls": inputs,
            "console_errors": console_errors[:10],
            "failed_requests": failed_requests[:10],
        }
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def ide_agent(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "ide_status")).strip().lower()
    path = str(params.get("path", "")).strip() or str(BASE_DIR)

    # ── IDE Control ──────────────────────────────────────────────────────────
    if action == "ide_status":
        return json.dumps({"ides": _IDE.status_all(), "shells": detect_shells(), "dashboard": DASHBOARD.status()}, indent=2)
    if action == "open_antigravity":
        return json.dumps(_IDE.open_in_ide("antigravity", path), indent=2)
    if action == "open_vscode":
        return json.dumps(_IDE.open_in_ide("vscode", path), indent=2)
    if action == "vscode_extensions":
        return json.dumps(_IDE.vscode.list_extensions(), indent=2)

    # ── Project Intelligence ─────────────────────────────────────────────────
    if action == "analyze_project":
        return json.dumps(analyze_project(path, persist=True), ensure_ascii=False, indent=2)

    # ── Terminal & Servers ───────────────────────────────────────────────────
    if action == "terminal_run":
        cmd = str(params.get("command", "")).strip()
        sh = str(params.get("shell", "powershell")).strip() or "powershell"
        return json.dumps(TERMINAL_MANAGER.run_command(cmd, cwd=path, shell=sh), ensure_ascii=False, indent=2)
    if action == "start_server":
        lbl = str(params.get("label", "dev-server")).strip()
        cmd = str(params.get("command", "")).strip()
        return json.dumps(TERMINAL_MANAGER.start_server(lbl, cmd, cwd=path), ensure_ascii=False, indent=2)
    if action == "stop_server":
        return json.dumps(TERMINAL_MANAGER.stop_server(str(params.get("label", "dev-server")).strip()), indent=2)
    if action == "list_servers":
        return json.dumps(TERMINAL_MANAGER.list_servers(), ensure_ascii=False, indent=2)

    # ── Checkpoints, Diffs & Restore ─────────────────────────────────────────
    if action == "checkpoint_create":
        files = params.get("files") or []
        task = str(params.get("task", "Manual checkpoint")).strip()
        return json.dumps(CHECKPOINT_MANAGER.create_checkpoint(path, list(files), task_name=task), ensure_ascii=False, indent=2)
    if action == "checkpoint_list":
        return json.dumps(CHECKPOINT_MANAGER.list_checkpoints(25, query=str(params.get("query", ""))), ensure_ascii=False, indent=2)
    if action == "checkpoint_diff":
        cid = str(params.get("checkpoint_id", "")).strip()
        return json.dumps(CHECKPOINT_MANAGER.diff_checkpoint(cid, rel_file=params.get("file")), ensure_ascii=False, indent=2)
    if action == "checkpoint_restore":
        cid = str(params.get("checkpoint_id", "")).strip()
        return json.dumps(
            CHECKPOINT_MANAGER.restore_checkpoint(cid, rel_file=params.get("file"), force=bool(params.get("force", False))),
            ensure_ascii=False, indent=2,
        )

    # ── Multi-Agent Orchestrator ─────────────────────────────────────────────
    if action == "agents_status":
        return json.dumps(ORCHESTRATOR.snapshot(), ensure_ascii=False, indent=2)
    if action == "agents_pause":
        ORCHESTRATOR.pause()
        return "All agents paused."
    if action == "agents_resume":
        ORCHESTRATOR.resume()
        return "Agents resumed."
    if action == "agents_stop":
        ORCHESTRATOR.stop_all()
        return "Stop signal sent to all active development agents."
    if action == "set_mode":
        try:
            return f"Orchestrator execution mode set to: {ORCHESTRATOR.set_mode(str(params.get('mode', 'balanced')))}"
        except ValueError as exc:
            return str(exc)

    # ── Live Activity Dashboard ──────────────────────────────────────────────
    if action == "start_dashboard":
        res = DASHBOARD.start()
        if params.get("open_browser", True) and res.get("ok"):
            webbrowser.open(res["url"])
        return json.dumps(res, indent=2)
    if action == "stop_dashboard":
        return json.dumps(DASHBOARD.stop(), indent=2)
    if action == "dashboard_status":
        return json.dumps(DASHBOARD.status(), indent=2)

    # ── Live Browser Testing ─────────────────────────────────────────────────
    if action == "browser_test":
        return json.dumps(_browser_test(str(params.get("url", ""))), ensure_ascii=False, indent=2)

    return (
        "Use action: ide_status | open_antigravity | open_vscode | vscode_extensions | analyze_project | "
        "terminal_run | start_server | stop_server | list_servers | checkpoint_create | checkpoint_list | "
        "checkpoint_diff | checkpoint_restore | agents_status | agents_pause | agents_resume | agents_stop | "
        "set_mode | start_dashboard | stop_dashboard | dashboard_status | browser_test."
    )


TOOL = {
    "name": "ide_agent",
    "description": (
        "Autonomous IDE development controller for Google Antigravity and VS Code: "
        "open/detect IDEs, analyze project architecture, run multi-shell terminal commands & dev servers, "
        "create/diff/restore file checkpoints, orchestrate 8 specialized dev agents (pause/resume/stop/mode), "
        "launch the WebSocket Live Activity Dashboard, and run headless Playwright browser tests."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "Action name (see description)"},
            "path": {"type": "STRING", "description": "Project or file path"},
            "command": {"type": "STRING", "description": "Terminal or server command"},
            "shell": {"type": "STRING", "description": "powershell | cmd | bash"},
            "label": {"type": "STRING", "description": "Managed server label"},
            "task": {"type": "STRING", "description": "Checkpoint task name"},
            "files": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "Files to checkpoint"},
            "checkpoint_id": {"type": "STRING", "description": "Checkpoint ID"},
            "file": {"type": "STRING", "description": "Optional single file relative path"},
            "force": {"type": "BOOLEAN", "description": "Force restore despite newer edits"},
            "mode": {"type": "STRING", "description": "supervised | balanced | autonomous"},
            "url": {"type": "STRING", "description": "URL for browser_test"},
            "query": {"type": "STRING", "description": "Search query for checkpoint_list"},
            "open_browser": {"type": "BOOLEAN", "description": "Open dashboard in default browser"},
        },
        "required": ["action"],
    },
    "handler": ide_agent,
}
