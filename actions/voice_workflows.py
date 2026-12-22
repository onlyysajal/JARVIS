"""User-defined voice triggers for a small allow-list of local developer actions."""

from __future__ import annotations

import json
import re
from pathlib import Path
from threading import Lock

from core.local_nlp import phrase_similarity


_BASE = Path(__file__).resolve().parent.parent
_STORE = _BASE / "config" / "custom_voice_workflows.json"
_LOCK = Lock()
_ALLOWED = {
    "open_workspace", "open_file", "list_files", "git_status", "run_tests",
    "architecture_report",
}


def _read_workflows() -> list[dict]:
    if not _STORE.exists():
        return []
    data = json.loads(_STORE.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{_STORE.name} must contain a JSON array.")
    valid = []
    for index, item in enumerate(data):
        if not isinstance(item, dict):
            raise ValueError(f"workflow entry {index + 1} must be an object.")
        if (not isinstance(item.get("name"), str)
                or not isinstance(item.get("phrase"), str)
                or item.get("workflow_action") not in _ALLOWED
                or not isinstance(item.get("path"), str)):
            raise ValueError(f"workflow entry {index + 1} has invalid fields.")
        valid.append(item)
    return valid


def _write_workflows(workflows: list[dict]) -> None:
    _STORE.parent.mkdir(parents=True, exist_ok=True)
    temporary = _STORE.with_suffix(".json.tmp")
    try:
        temporary.write_text(json.dumps(workflows, indent=2), encoding="utf-8")
        temporary.replace(_STORE)
    except OSError:
        if temporary.exists():
            temporary.unlink()
        raise


def _validate_target(action: str, raw_path: str) -> Path:
    if not str(raw_path or "").strip():
        raise ValueError("A local project or file path is required.")
    target = Path(raw_path).expanduser().resolve()
    if not target.exists():
        raise FileNotFoundError(f"Path does not exist: {target}")
    expects_file = action == "open_file"
    if expects_file and not target.is_file():
        raise ValueError(f"open_file requires a file path: {target}")
    if not expects_file and not target.is_dir():
        raise ValueError(f"{action} requires a project folder: {target}")
    return target


def _add(params: dict) -> str:
    name = str(params.get("name", "")).strip()
    phrase = str(params.get("phrase", "")).strip()
    workflow_action = str(params.get("workflow_action", "")).strip().lower()
    raw_path = str(params.get("path", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,39}", name):
        return "Workflow name must be 1–40 letters, numbers, spaces, hyphens, or underscores."
    if not phrase or len(phrase) > 120:
        return "Provide a trigger phrase between 1 and 120 characters."
    if workflow_action not in _ALLOWED:
        return "Unsupported workflow. Use open_workspace, open_file, list_files, git_status, run_tests, or architecture_report."
    try:
        target = _validate_target(workflow_action, raw_path)
        with _LOCK:
            workflows = _read_workflows()
            if any(item["name"].casefold() == name.casefold() for item in workflows):
                return f"A workflow named '{name}' already exists."
            if any(item["phrase"].casefold() == phrase.casefold() for item in workflows):
                return f"A workflow with trigger phrase '{phrase}' already exists."
            workflows.append({
                "name": name,
                "phrase": phrase,
                "workflow_action": workflow_action,
                "path": str(target),
                "pattern": str(params.get("pattern", "all")).strip().lower(),
            })
            _write_workflows(workflows)
        return f"Saved voice workflow '{name}' for the phrase '{phrase}'."
    except (OSError, ValueError, json.JSONDecodeError) as e:
        return f"Could not save voice workflow: {e}"


def _list() -> str:
    try:
        workflows = _read_workflows()
    except (OSError, ValueError, json.JSONDecodeError) as e:
        return f"Could not read voice workflows: {e}"
    if not workflows:
        return "No custom voice workflows are saved."
    return "Saved voice workflows:\n" + "\n".join(
        f"- {item['name']}: “{item['phrase']}” → {item['workflow_action']}"
        for item in workflows
    )


def _remove(params: dict) -> str:
    key = str(params.get("name", "") or params.get("phrase", "")).strip()
    if not key:
        return "Provide the workflow name or trigger phrase to remove."
    try:
        with _LOCK:
            workflows = _read_workflows()
            kept = [
                item for item in workflows
                if item["name"].casefold() != key.casefold()
                and item["phrase"].casefold() != key.casefold()
            ]
            if len(kept) == len(workflows):
                return f"No saved workflow matched '{key}'."
            _write_workflows(kept)
        return f"Removed voice workflow '{key}'."
    except (OSError, ValueError, json.JSONDecodeError) as e:
        return f"Could not remove voice workflow: {e}"


def _run(params: dict) -> str:
    query = str(params.get("phrase", "") or params.get("name", "")).strip()
    if not query:
        return "Provide the spoken trigger phrase or workflow name."
    try:
        workflows = _read_workflows()
    except (OSError, ValueError, json.JSONDecodeError) as e:
        return f"Could not read voice workflows: {e}"
    if not workflows:
        return "No custom voice workflows are saved."

    scored = []
    for item in workflows:
        score = max(
            phrase_similarity(query, item["phrase"]),
            phrase_similarity(query, item["name"]),
        )
        if item["name"].casefold() == query.casefold() or item["phrase"].casefold() == query.casefold():
            score = 1.0
        scored.append((score, item))
    scored.sort(key=lambda result: result[0], reverse=True)

    best_score, workflow = scored[0]
    if best_score < 0.72:
        return f"No saved workflow closely matched '{query}'. Say 'list my workflows' to see them."
    if len(scored) > 1 and best_score - scored[1][0] < 0.08:
        return "That phrase matches multiple workflows. Say the exact workflow name."

    try:
        from actions.ide_integration import ide_integration

        action = workflow["workflow_action"]
        if action == "architecture_report":
            from actions.architecture_validator import analyze_python_project
            return analyze_python_project(workflow["path"], workflow.get("pattern", "all"))
        return ide_integration({
            "action": action,
            "path": workflow["path"],
        })
    except Exception as e:
        return f"Voice workflow '{workflow['name']}' failed: {e}"


def voice_workflows(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "")).strip().lower()
    if action == "list":
        return _list()
    if action == "add":
        return _add(params)
    if action == "remove":
        return _remove(params)
    if action == "run":
        return _run(params)
    return "Choose action: list, add, remove, or run."


TOOL = {
    "name": "voice_workflows",
    "description": (
        "Create, list, remove, or trigger saved developer voice workflows. "
        "A workflow is limited to opening a VS Code workspace/file, listing project files, "
        "checking Git status, running confirmed tests, or local architecture analysis. "
        "Never stores arbitrary shell commands or executes project edits."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "list | add | remove | run"},
            "name": {"type": "STRING", "description": "Workflow name"},
            "phrase": {"type": "STRING", "description": "Spoken trigger phrase"},
            "workflow_action": {
                "type": "STRING",
                "description": "open_workspace | open_file | list_files | git_status | run_tests | architecture_report",
            },
            "path": {"type": "STRING", "description": "Absolute project-folder or file path"},
            "pattern": {
                "type": "STRING",
                "description": "Optional design pattern for architecture_report (default all)",
            },
        },
        "required": ["action"],
    },
    "handler": voice_workflows,
}
