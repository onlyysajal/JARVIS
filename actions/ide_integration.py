"""Safe, local VS Code and project workflow helpers."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


_SKIP_DIRS = {
    ".git", ".venv", "venv", "env", "node_modules", "__pycache__",
    "build", "dist", ".pytest_cache",
}


def _resolve_path(raw: str, expected: str) -> Path:
    if not str(raw or "").strip():
        raise ValueError(f"A {expected} path is required.")
    path = Path(raw).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Path does not exist: {path}")
    if expected == "folder" and not path.is_dir():
        raise ValueError(f"Expected a folder, got: {path}")
    if expected == "file" and not path.is_file():
        raise ValueError(f"Expected a file, got: {path}")
    return path


def _vscode_executable() -> str | None:
    if os.name == "nt":
        candidates = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Microsoft VS Code" / "Code.exe",
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft VS Code" / "Code.exe",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft VS Code" / "Code.exe",
        ]
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
        command = shutil.which("code.exe")
        return command

    command = shutil.which("code")
    if command:
        return command
    mac_app = Path("/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code")
    return str(mac_app) if mac_app.is_file() else None


def _open_vscode(path: Path, line: int | None = None, column: int | None = None) -> str:
    executable = _vscode_executable()
    if not executable:
        return "VS Code was not found. Install it and enable the 'code' command in PATH."
    args = [executable, "--reuse-window"]
    if path.is_file():
        target = f"{path}:{max(1, line or 1)}:{max(1, column or 1)}"
        args.extend(["--goto", target])
    else:
        args.append(str(path))
    try:
        subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return f"Opened in VS Code: {path}"
    except OSError as e:
        return f"Could not open VS Code: {e}"


def _list_files(project_dir: Path) -> str:
    files = []
    for current, dirs, names in os.walk(project_dir):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and not d.startswith("."))
        for name in sorted(names):
            full = Path(current) / name
            files.append(str(full.relative_to(project_dir)))
            if len(files) >= 100:
                break
        if len(files) >= 100:
            break
    if not files:
        return f"No project files found in {project_dir}."
    suffix = "\n(Showing the first 100 files.)" if len(files) == 100 else ""
    return f"Project files in {project_dir}:\n" + "\n".join(files) + suffix


def _git_status(project_dir: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(project_dir), "status", "--short", "--branch"],
            capture_output=True, text=True, timeout=10, check=False,
        )
    except FileNotFoundError:
        return "Git was not found. Install Git to inspect project status."
    except subprocess.TimeoutExpired:
        return "Git status timed out."
    if result.returncode:
        return f"Git status failed: {result.stderr.strip() or result.returncode}"
    return result.stdout.strip() or "Git working tree is clean."


def _test_command(project_dir: Path) -> list[str] | None:
    if (project_dir / "package.json").is_file():
        try:
            package = json.loads((project_dir / "package.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            raise ValueError(f"Could not read package.json: {e}") from e
        scripts = package.get("scripts", {})
        if isinstance(scripts, dict) and scripts.get("test"):
            npm = shutil.which("npm")
            return [npm, "test"] if npm else None
    has_python_tests = (
        (project_dir / "tests").is_dir()
        or any(project_dir.glob("test_*.py"))
        or any(project_dir.glob("*_test.py"))
    )
    if has_python_tests:
        runner = "pytest" if importlib.util.find_spec("pytest") else "unittest"
        if runner == "pytest":
            return [sys.executable, "-m", "pytest", "-q"]
        return [sys.executable, "-m", "unittest", "discover"]
    return None


def _run_tests(project_dir: Path, command: list[str] | None = None) -> str:
    command = command or _test_command(project_dir)
    if not command:
        return "No supported test suite was found, or its package manager is unavailable."
    try:
        result = subprocess.run(
            command, cwd=project_dir, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=300, check=False,
        )
    except subprocess.TimeoutExpired:
        return "Tests timed out after 300 seconds."
    except OSError as e:
        return f"Could not start the test runner: {e}"
    output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
    if len(output) > 8000:
        output = output[:8000] + "\n… output truncated"
    return f"Test command: {' '.join(command)}\nExit code: {result.returncode}\n{output or 'No test output.'}"


def ide_integration(parameters: dict, player=None, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "")).strip().lower()
    raw_path = params.get("path", "")

    try:
        if action in ("open_workspace", "list_files", "git_status", "run_tests"):
            project_dir = _resolve_path(raw_path, "folder")
            if action == "open_workspace":
                return _open_vscode(project_dir)
            if action == "list_files":
                return _list_files(project_dir)
            if action == "git_status":
                return _git_status(project_dir)
            from core import confirm
            pending = confirm.pending_title()
            if pending:
                return f"Confirmation already pending for: {pending}. Complete or cancel it first."
            command = _test_command(project_dir)
            if not command:
                return "No supported test suite was found, or its package manager is unavailable."
            return confirm.request(
                key="ide-run-tests",
                title="Run project tests",
                detail=f"Execute {' '.join(command)} in {project_dir}",
                run=lambda: _run_tests(project_dir, list(command)),
            )

        if action == "open_file":
            target = _resolve_path(raw_path, "file")
            line = int(params.get("line", 1))
            column = int(params.get("column", 1))
            if line < 1 or column < 1:
                return "Line and column numbers must be positive."
            return _open_vscode(target, line, column)

        return "Unknown action. Use open_workspace, open_file, list_files, git_status, or run_tests."
    except (OSError, ValueError) as e:
        return str(e)
    except Exception as e:
        return f"IDE integration failed: {e}"


TOOL = {
    "name": "ide_integration",
    "description": (
        "Open local projects and files in VS Code, list project files, inspect Git status, "
        "or run the project's detected tests after an on-screen user confirmation. "
        "Use only paths the user has specified or clearly identified."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "open_workspace | open_file | list_files | git_status | run_tests",
            },
            "path": {
                "type": "STRING",
                "description": "Absolute path to the project folder or file",
            },
            "line": {"type": "INTEGER", "description": "Line number when opening a file (default 1)"},
            "column": {"type": "INTEGER", "description": "Column number when opening a file (default 1)"},
        },
        "required": ["action", "path"],
    },
    "handler": ide_integration,
}
