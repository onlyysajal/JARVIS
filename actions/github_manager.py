"""Git & GitHub integration with approval gates and safe credential handling.

Local Git operations run via installed `git`.
GitHub REST API uses GITHUB_TOKEN from environment or OS keyring (if installed).
NEVER logs or prints tokens, and ALWAYS gates `commit_and_push` / `create_pr`
behind the human-only on-screen confirmation banner (core.confirm.request).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import requests

from core import confirm as confirm_gate
from core.runtime_paths import BASE_DIR


def _get_github_token() -> str | None:
    tok = os.environ.get("GITHUB_TOKEN", "").strip()
    if tok:
        return tok
    try:
        import keyring  # type: ignore
        stored = keyring.get_password("sukuna_github", "token")
        if stored:
            return stored.strip()
    except Exception:
        pass
    return None


def _run_git(args: list[str], cwd: Path, timeout: float = 20.0) -> tuple[int, str, str]:
    exe = shutil.which("git")
    if not exe:
        return 127, "", "git is not installed on PATH."
    try:
        r = subprocess.run(
            [exe, *args],
            cwd=str(cwd),
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return 124, "", f"git timed out after {timeout}s"
    except Exception as exc:
        return 1, "", str(exc)


def _gh_get(endpoint: str) -> dict[str, Any]:
    tok = _get_github_token()
    if not tok:
        return {
            "ok": False,
            "error": "GITHUB_TOKEN not configured. Set env GITHUB_TOKEN (or keyring entry 'sukuna_github'/'token').",
        }
    try:
        r = requests.get(
            f"https://api.github.com{endpoint}",
            headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"},
            timeout=10,
        )
        return {"ok": r.status_code < 400, "status_code": r.status_code, "data": r.json() if r.content else {}}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _do_commit_and_push(repo: Path, message: str) -> str:
    rc1, out1, err1 = _run_git(["add", "-A"], repo)
    if rc1 != 0:
        return f"git add failed: {err1 or out1}"
    rc2, out2, err2 = _run_git(["commit", "-m", message], repo)
    if rc2 != 0:
        return f"git commit failed: {err2 or out2}"
    rc3, out3, err3 = _run_git(["push"], repo, timeout=45.0)
    if rc3 != 0:
        return f"git push failed: {err3 or out3}"
    return f"Committed and pushed: {out3 or out2 or 'OK'}"


def github_manager(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "status")).strip().lower()
    repo_dir = Path(str(params.get("path", "")).strip() or BASE_DIR).resolve()

    if action == "status":
        rc, out, err = _run_git(["status", "--short", "--branch"], repo_dir)
        return json.dumps({
            "ok": rc == 0,
            "repo": str(repo_dir),
            "git_available": bool(shutil.which("git")),
            "github_token_configured": bool(_get_github_token()),
            "status": out if rc == 0 else err,
        }, ensure_ascii=False, indent=2)

    if action == "branches":
        rc, out, err = _run_git(["branch", "-a"], repo_dir)
        return out if rc == 0 else f"Error: {err}"

    if action == "commits":
        n = max(1, min(30, int(params.get("limit", 10))))
        rc, out, err = _run_git(["log", f"-n{n}", "--oneline", "--decorate"], repo_dir)
        return out if rc == 0 else f"Error: {err}"

    if action == "diff":
        rc, out, err = _run_git(["diff", "--stat"], repo_dir)
        return (out or "No unstaged changes.") if rc == 0 else f"Error: {err}"

    if action == "create_branch":
        name = str(params.get("branch", "")).strip()
        if not name or any(ch in name for ch in (" ", "..", "~", "^", ":")):
            return "Provide a valid branch name."
        rc, out, err = _run_git(["checkout", "-b", name], repo_dir)
        return (out or f"Created and switched to branch '{name}'.") if rc == 0 else f"Error: {err}"

    if action == "commit_and_push":
        msg = str(params.get("message", "")).strip()
        if not msg:
            return "Provide a commit 'message'."
        rc_s, st_out, _ = _run_git(["status", "--short"], repo_dir)
        preview = (st_out[:240] if rc_s == 0 else "unknown changes")
        return confirm_gate.request(
            key="git-commit-push",
            title="Commit & push changes to remote",
            detail=f"Repo: {repo_dir.name}\nMessage: {msg}\nFiles:\n{preview}",
            run=lambda: _do_commit_and_push(repo_dir, msg),
        )

    if action == "repo_info":
        repo_slug = str(params.get("repo", "")).strip()
        if "/" not in repo_slug:
            return "Provide 'repo' as 'owner/name'."
        return json.dumps(_gh_get(f"/repos/{repo_slug}"), ensure_ascii=False, indent=2)

    if action == "actions_status":
        repo_slug = str(params.get("repo", "")).strip()
        if "/" not in repo_slug:
            return "Provide 'repo' as 'owner/name'."
        res = _gh_get(f"/repos/{repo_slug}/actions/runs?per_page=5")
        if not res.get("ok"):
            return json.dumps(res, indent=2)
        runs = [
            {
                "name": r.get("name"),
                "status": r.get("status"),
                "conclusion": r.get("conclusion"),
                "branch": r.get("head_branch"),
                "url": r.get("html_url"),
            }
            for r in (res.get("data") or {}).get("workflow_runs", [])
        ]
        return json.dumps({"ok": True, "runs": runs}, ensure_ascii=False, indent=2)

    return "Use action: status | branches | commits | diff | create_branch | commit_and_push | repo_info | actions_status."


TOOL = {
    "name": "github_manager",
    "description": (
        "Git & GitHub integration: check repo status, branches, commits, diff, create branches, "
        "confirmation-gated commit_and_push, repo_info, and GitHub Actions status. "
        "GitHub API calls require GITHUB_TOKEN in env or OS keyring."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "status | branches | commits | diff | create_branch | commit_and_push | repo_info | actions_status"},
            "path": {"type": "STRING", "description": "Local git repository path"},
            "branch": {"type": "STRING", "description": "New branch name"},
            "message": {"type": "STRING", "description": "Commit message"},
            "repo": {"type": "STRING", "description": "GitHub slug 'owner/name'"},
            "limit": {"type": "INTEGER", "description": "Max commits (default 10)"},
        },
        "required": ["action"],
    },
    "handler": github_manager,
}
