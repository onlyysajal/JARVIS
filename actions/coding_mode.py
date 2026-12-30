"""Auto-discovered SUKUNA tool for safe, practical coding mode & IDE control.

Separates read, edit, execute, editor launch, language guides, and verifiable
project-scoped learning lessons. Respects `coding_mode_enabled` in api_keys.json
so disabling coding mode leaves normal chat and voice completely intact.
"""

from __future__ import annotations

import json
from typing import Any

from core.coding_guides import get_guide, list_guides
from core.coding_lessons import LESSON_STORE
from core.coding_mode import CODING_ENGINE, inventory_toolchains
from memory.config_manager import get_coding_mode_enabled, save_coding_mode_enabled


def _out(payload: dict[str, Any], spoken_hint: str = "") -> str:
    if spoken_hint and "spoken_summary" not in payload:
        payload = {**payload, "spoken_summary": spoken_hint}
    return json.dumps(payload, ensure_ascii=False, indent=2)


def coding_mode(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "status")).strip().lower()

    # Toggle & status always work even when coding mode is disabled.
    if action == "set_enabled":
        enabled = bool(params.get("enabled", True))
        save_coding_mode_enabled(enabled)
        return _out(
            {"ok": True, "coding_mode_enabled": enabled},
            "Coding mode enabled." if enabled else "Coding mode disabled; chat and voice remain active.",
        )

    if action == "status":
        return _out(
            {
                "ok": True,
                "coding_mode_enabled": get_coding_mode_enabled(),
                "lessons_enabled": LESSON_STORE.enabled,
                "workspaces": CODING_ENGINE.list_workspaces().get("workspaces", {}),
                "toolchains": inventory_toolchains(),
                "guides": list_guides(),
            },
            "Coding mode status ready on screen.",
        )

    if not get_coding_mode_enabled():
        return _out(
            {
                "ok": False,
                "status": "disabled",
                "error": "Coding mode is currently disabled. Chat and voice remain unaffected.",
            },
            "Coding mode is off. Enable it to run coding actions.",
        )

    ws_id = str(params.get("workspace_id", "")).strip()

    # ── Workspaces & discovery ───────────────────────────────────────────────
    if action == "register_workspace":
        res = CODING_ENGINE.register_workspace(
            ws_id,
            str(params.get("root", "")),
            trusted=bool(params.get("trusted", False)),
            label=str(params.get("label", "")),
        )
        return _out(res, f"Workspace {ws_id} registered." if res.get("ok") else res.get("error", ""))

    if action == "list_workspaces":
        return _out(CODING_ENGINE.list_workspaces(), "Registered workspaces shown on screen.")

    if action == "discover_project":
        res = CODING_ENGINE.discover_project(ws_id, str(params.get("subdir", "")))
        langs = ", ".join(res.get("languages", [])) or "unknown"
        return _out(res, f"Detected {langs} project." if res.get("ok") else res.get("error", ""))

    # ── Read & navigate ──────────────────────────────────────────────────────
    if action == "list_dir":
        return _out(CODING_ENGINE.list_dir(ws_id, str(params.get("subdir", ""))))

    if action == "read_range":
        return _out(
            CODING_ENGINE.read_range(
                ws_id,
                str(params.get("path", "")),
                int(params.get("start_line", 1) or 1),
                int(params.get("end_line", 120) or 120),
            )
        )

    if action == "search_text":
        return _out(CODING_ENGINE.search_text(ws_id, str(params.get("query", "")), str(params.get("subdir", ""))))

    if action == "find_symbol":
        return _out(CODING_ENGINE.find_symbol(ws_id, str(params.get("symbol", ""))))

    # ── Editors ──────────────────────────────────────────────────────────────
    if action == "open_editor":
        res = CODING_ENGINE.open_editor(
            ide=str(params.get("ide", "vscode")),
            workspace_id=ws_id,
            rel_path=str(params.get("path", "")),
            line=int(params.get("line", 1) or 1),
            column=int(params.get("column", 1) or 1),
            diff_other=str(params.get("diff_other", "")),
        )
        hint = "Editor launch request sent." if res.get("launch_sent") else res.get("error", "Editor unavailable.")
        return _out(res, hint)

    if action == "antigravity_handoff":
        res = CODING_ENGINE.antigravity_handoff(
            workspace_id=ws_id,
            task=str(params.get("task", "")),
            rel_files=list(params.get("files") or []),
            constraints=str(params.get("constraints", "")),
            current_failure=str(params.get("current_failure", "")),
        )
        return _out(res, "Antigravity handoff ready on screen.")

    # ── Edits ────────────────────────────────────────────────────────────────
    if action == "propose_edit":
        res = CODING_ENGINE.propose_edit(
            workspace_id=ws_id,
            rel_path=str(params.get("path", "")),
            new_content=str(params.get("content", "")),
            summary=str(params.get("summary", "")),
        )
        return _out(res, "Diff ready for review on screen." if res.get("ok") else res.get("error", ""))

    if action == "apply_edit":
        res = CODING_ENGINE.apply_edit(str(params.get("edit_id", "")), approved=bool(params.get("approved", False)))
        hint = "Approved edit applied and verified." if res.get("ok") else res.get("error", "")
        return _out(res, hint)

    if action == "preview_reverse":
        return _out(CODING_ENGINE.preview_reverse(str(params.get("edit_id", ""))))

    # ── Fast Website Scaffolder & Background npm ────────────────────────────
    if action == "scaffold_web_project":
        res = CODING_ENGINE.scaffold_web_project(
            path=str(params.get("root") or params.get("path") or ""),
            name=str(params.get("label") or params.get("name") or "sukuna-3d-site"),
            template=str(params.get("template") or "nextjs-threejs-node"),
            open_vscode=bool(params.get("open_vscode", True)),
        )
        return _out(res, f"3D website ({res.get('template', '')}) scaffolded." if res.get("ok") else res.get("error", ""))

    # ── Dedicated 3D Web Knowledge Module ───────────────────────────────────
    if action == "web3d_guide":
        from core.web3d_knowledge import get_web3d_topic
        return _out(get_web3d_topic(str(params.get("topic", ""))), "3D web development guide shown on screen.")

    if action == "web3d_diagnose":
        from core.web3d_knowledge import diagnose_3d_symptom
        return _out(diagnose_3d_symptom(str(params.get("symptom") or params.get("query") or "")), "3D debugging checklist ready.")

    if action == "web3d_compat":
        from core.web3d_knowledge import check_r3f_compat
        res = check_r3f_compat(
            str(params.get("react_version", "19")),
            str(params.get("r3f_version", "9")),
            str(params.get("drei_version", "")),
        )
        return _out(res, "Compatible." if res.get("compatible") else "Version mismatch detected — see screen.")

    if action == "web3d_templates":
        return _out({
            "ok": True,
            "templates": {
                "nextjs-threejs-node": "Interactive 3D Product Viewer (3-point studio lighting, ACESFilmic, camera lerp, Node /api/products)",
                "studio-showcase": "Kinetic 3D Hero Landing Page (torus knot, starfield, scroll-linked camera, Node /api/showcase)",
                "r3f-nextjs": "React 19 + React Three Fiber v9 starter (useFrame delta, OrbitControls, Node /api/products)",
                "portfolio-creative": "Dark Editorial 3D Portfolio (crystalline hero, filters, accessible modal, validated /api/contact, zero-dep preview)",
                "portfolio-minimal": "Architectural Systems 3D Portfolio (wireframe lattice hero, timeline, filters, validated /api/contact, zero-dep preview)",
            },
        }, "Available 3D web and portfolio templates shown on screen.")

    # ── Dedicated 3D Portfolio Website Capability ────────────────────────────
    if action == "portfolio_guide":
        from core.portfolio_knowledge import get_portfolio_topic
        return _out(get_portfolio_topic(str(params.get("topic", ""))), "3D portfolio guide shown on screen.")

    if action == "portfolio_plan":
        from core.portfolio_knowledge import plan_portfolio_spec
        res = plan_portfolio_spec(
            owner_name=str(params.get("owner_name") or params.get("label") or "Developer"),
            role=str(params.get("role") or "Creative Full-Stack Developer"),
            archetype=str(params.get("archetype") or "creative-developer"),
            accent=str(params.get("accent") or ""),
            projects=params.get("projects") if isinstance(params.get("projects"), list) else None,
        )
        return _out(res, f"Portfolio plan ready for {res['owner_name']} ({res['template']}).")

    if action == "scaffold_portfolio":
        res = CODING_ENGINE.scaffold_portfolio_project(
            path=str(params.get("root") or params.get("path") or ""),
            name=str(params.get("name") or params.get("label") or "sukuna-portfolio"),
            template=str(params.get("template") or "portfolio-creative"),
            owner_name=str(params.get("owner_name") or "Sajal Srivastava"),
            role=str(params.get("role") or "Creative Full-Stack Developer"),
            tagline=str(params.get("tagline") or ""),
            accent=str(params.get("accent") or ""),
            projects=params.get("projects") if isinstance(params.get("projects"), list) else None,
            open_vscode=bool(params.get("open_vscode", True)),
        )
        hint = (
            f"3D portfolio ({res.get('template', '')}) created with audit {res.get('audit', {}).get('score', '?')}."
            if res.get("ok") else res.get("error", "")
        )
        return _out(res, hint)

    if action == "portfolio_audit":
        from core.portfolio_knowledge import audit_portfolio_dir
        target = str(params.get("root") or params.get("path") or "").strip()
        if not target and ws_id:
            try:
                _e, resolved = CODING_ENGINE._resolve_workspace(ws_id)
                target = str(resolved)
            except Exception as exc:
                return _out({"ok": False, "error": str(exc)})
        res = audit_portfolio_dir(target)
        hint = f"Portfolio audit score: {res.get('score', '?')}." if res.get("ok") else res.get("error", "")
        return _out(res, hint)

    if action == "portfolio_preview_test":
        from core.portfolio_knowledge import verify_portfolio_preview
        target = str(params.get("root") or params.get("path") or "").strip()
        if not target and ws_id:
            try:
                _e, resolved = CODING_ENGINE._resolve_workspace(ws_id)
                target = str(resolved)
            except Exception as exc:
                return _out({"ok": False, "error": str(exc)})
        res = verify_portfolio_preview(
            target,
            timeout_s=float(params.get("timeout_s", 25.0) or 25.0),
            screenshot_path=str(params.get("screenshot_path") or "").strip() or None,
        )
        hint = (
            f"Live portfolio preview passed in {res.get('browser_channel', 'browser')}."
            if res.get("ok") else f"Portfolio preview check issue: {res.get('error', 'see screen')}"
        )
        return _out(res, hint)

    if action == "run_npm_bg":
        res = CODING_ENGINE.run_npm_bg(workspace_id=ws_id, script=str(params.get("script", "test")))
        return _out(res, f"Started npm {params.get('script', 'test')} in background." if res.get("ok") else res.get("error", ""))

    if action == "job_status":
        return _out(CODING_ENGINE.job_status(str(params.get("job_id", ""))))

    if action == "task_state":
        from core.active_task_state import ACTIVE_TASK_STATE
        return _out({"ok": True, "state": ACTIVE_TASK_STATE.snapshot()}, "Active task state retrieved.")

    # ── Tasks & cancellation ─────────────────────────────────────────────────
    if action == "run_task":
        res = CODING_ENGINE.run_task(
            workspace_id=ws_id,
            target_id=str(params.get("target_id", "")),
            mode=str(params.get("mode", "test")),
            timeout_s=float(params.get("timeout_s", 30.0) or 30.0),
            event_id=str(params.get("event_id", "")),
        )
        st = res.get("status", "unknown")
        sm = res.get("summary", st)
        return _out(res, f"Task {st}: {sm[:80]}")

    if action == "cancel_job":
        res = CODING_ENGINE.cancel_job(params.get("job_id"))
        return _out(res, res.get("message", "Stop signal sent."))

    if action == "list_jobs":
        return _out(CODING_ENGINE.list_jobs())

    # ── Language / framework guides ──────────────────────────────────────────
    if action == "guide":
        topic = str(params.get("topic", "")).strip()
        if not topic:
            return _out({"ok": True, **list_guides()}, "Available language guides shown on screen.")
        return _out(get_guide(topic), f"{topic} guide shown on screen.")

    # ── Verifiable project-scoped lessons ────────────────────────────────────
    if action == "lesson_enable":
        res = LESSON_STORE.set_enabled(bool(params.get("enabled", True)))
        return _out(res, res.get("message", ""))

    if action == "lesson_record":
        res = LESSON_STORE.record_pending(
            workspace_id=ws_id,
            skill=str(params.get("skill", "")),
            fingerprint=str(params.get("fingerprint", "")),
            symptom=str(params.get("symptom", "")),
            explanation=str(params.get("explanation", "")),
            test_id=str(params.get("test_id", "")),
        )
        return _out(res, "Recorded as pending practice." if res.get("ok") else res.get("error", ""))

    if action == "lesson_verify":
        res = LESSON_STORE.verify_and_save(
            workspace_id=ws_id,
            skill=str(params.get("skill", "")),
            fingerprint=str(params.get("fingerprint", "")),
            symptom=str(params.get("symptom", "")),
            explanation=str(params.get("explanation", "")),
            fix_summary=str(params.get("fix_summary", "")),
            test_id=str(params.get("test_id", "")),
            evidence=str(params.get("evidence", "")),
            passed_original=bool(params.get("passed_original", False)),
            passed_changed=bool(params.get("passed_changed", False)),
            lesson_id=params.get("lesson_id"),
        )
        return _out(res, "Verified lesson saved." if res.get("ok") else res.get("error", ""))

    if action == "lesson_list":
        res = LESSON_STORE.retrieve(
            workspace_id=ws_id,
            fingerprint=params.get("fingerprint"),
            skill=params.get("skill"),
            include_pending=bool(params.get("include_pending", False)),
        )
        return _out(res, f"{len(res.get('verified', []))} verified lessons found.")

    if action == "lesson_forget":
        res = LESSON_STORE.forget(
            lesson_id=params.get("lesson_id"),
            workspace_id=ws_id or None,
            skill=params.get("skill"),
        )
        return _out(res, "Lesson deleted." if res.get("ok") else res.get("error", ""))

    return _out({
        "ok": False,
        "error": f"Unknown action '{action}'.",
        "actions": [
            "status", "set_enabled", "register_workspace", "list_workspaces",
            "discover_project", "list_dir", "read_range", "search_text", "find_symbol",
            "open_editor", "antigravity_handoff", "propose_edit", "apply_edit",
            "preview_reverse", "scaffold_web_project", "web3d_templates", "web3d_guide",
            "web3d_diagnose", "web3d_compat", "portfolio_guide", "portfolio_plan",
            "scaffold_portfolio", "portfolio_audit", "portfolio_preview_test",
            "run_npm_bg", "job_status", "task_state",
            "run_task", "cancel_job", "list_jobs", "guide",
            "lesson_enable", "lesson_record", "lesson_verify", "lesson_list", "lesson_forget",
        ],
    })


TOOL = {
    "name": "coding_mode",
    "description": (
        "Safe, local, workspace-bounded coding & IDE tool (English or Hinglish). "
        "Supports workspace registration/trust, project & toolchain discovery, bounded file reading/search/symbols, "
        "VS Code (--new-window/--goto/--diff) and Antigravity IDE open/handoff, revision-aware diff/edit/reverse-patch, "
        "constrained task execution (no raw shell, shell=False), owned-job cancellation, language/framework guides, "
        "and verifiable project-scoped coding lessons. Never leaks secrets or runs commands in untrusted workspaces."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "status | set_enabled | register_workspace | list_workspaces | discover_project | list_dir | read_range | search_text | find_symbol | open_editor | antigravity_handoff | propose_edit | apply_edit | preview_reverse | scaffold_web_project | web3d_templates | web3d_guide | web3d_diagnose | web3d_compat | portfolio_guide | portfolio_plan | scaffold_portfolio | portfolio_audit | portfolio_preview_test | run_npm_bg | job_status | task_state | run_task | cancel_job | list_jobs | guide | lesson_*"},
            "template": {"type": "STRING", "description": "nextjs-threejs-node | studio-showcase | r3f-nextjs | portfolio-creative | portfolio-minimal"},
            "owner_name": {"type": "STRING", "description": "Portfolio owner full name."},
            "role": {"type": "STRING", "description": "Portfolio owner role/title."},
            "tagline": {"type": "STRING", "description": "Portfolio hero tagline."},
            "accent": {"type": "STRING", "description": "6-digit hex accent color (e.g. #ff1744)."},
            "archetype": {"type": "STRING", "description": "creative-developer | systems-engineer | ui-ux-designer | 3d-artist"},
            "projects": {"type": "ARRAY", "items": {"type": "OBJECT"}, "description": "Optional custom portfolio project entries."},
            "screenshot_path": {"type": "STRING", "description": "Optional screenshot output path for portfolio_preview_test."},
            "react_version": {"type": "STRING", "description": "React version for web3d_compat"},
            "r3f_version": {"type": "STRING", "description": "@react-three/fiber version for web3d_compat"},
            "drei_version": {"type": "STRING", "description": "Optional @react-three/drei version for web3d_compat"},
            "script": {"type": "STRING", "description": "For run_npm_bg: install | build | dev | test"},
            "name": {"type": "STRING", "description": "Project name for scaffold_web_project"},
            "open_vscode": {"type": "BOOLEAN", "description": "Open VS Code after scaffold_web_project"},
            "enabled": {"type": "BOOLEAN", "description": "For set_enabled or lesson_enable."},
            "workspace_id": {"type": "STRING", "description": "Registered workspace alias."},
            "root": {"type": "STRING", "description": "Absolute project folder path (never home dir)."},
            "trusted": {"type": "BOOLEAN", "description": "Whether workspace execution/edits are trusted."},
            "label": {"type": "STRING", "description": "Friendly workspace label."},
            "subdir": {"type": "STRING", "description": "Optional relative subfolder."},
            "path": {"type": "STRING", "description": "Relative file path inside workspace."},
            "start_line": {"type": "INTEGER", "description": "Start line for read_range."},
            "end_line": {"type": "INTEGER", "description": "End line for read_range."},
            "query": {"type": "STRING", "description": "Search query text."},
            "symbol": {"type": "STRING", "description": "Identifier for find_symbol."},
            "ide": {"type": "STRING", "description": "vscode | antigravity"},
            "line": {"type": "INTEGER", "description": "Line number for open_editor."},
            "column": {"type": "INTEGER", "description": "Column number for open_editor."},
            "diff_other": {"type": "STRING", "description": "Second relative file path for VS Code --diff."},
            "task": {"type": "STRING", "description": "Task description for antigravity_handoff."},
            "files": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "Relative file list."},
            "constraints": {"type": "STRING", "description": "Constraints for handoff."},
            "current_failure": {"type": "STRING", "description": "Current failure summary."},
            "content": {"type": "STRING", "description": "Proposed full file content for propose_edit."},
            "summary": {"type": "STRING", "description": "Short summary of proposed edit."},
            "edit_id": {"type": "STRING", "description": "Edit ID from propose_edit."},
            "approved": {"type": "BOOLEAN", "description": "Explicit user approval bound to edit_id."},
            "target_id": {"type": "STRING", "description": "Discovered target ID (e.g. python.unit)."},
            "mode": {"type": "STRING", "description": "test | build | run"},
            "timeout_s": {"type": "NUMBER", "description": "Timeout seconds (1..180)."},
            "event_id": {"type": "STRING", "description": "Deduplication ID for streaming events."},
            "job_id": {"type": "STRING", "description": "Owned job ID for cancel_job."},
            "topic": {"type": "STRING", "description": "Language/framework guide topic."},
            "skill": {"type": "STRING", "description": "Lesson skill identifier."},
            "fingerprint": {"type": "STRING", "description": "Toolchain fingerprint."},
            "symptom": {"type": "STRING", "description": "Observed bug symptom."},
            "explanation": {"type": "STRING", "description": "Root cause explanation."},
            "fix_summary": {"type": "STRING", "description": "Concise fix description."},
            "test_id": {"type": "STRING", "description": "Independent test identifier."},
            "evidence": {"type": "STRING", "description": "Observed verification evidence."},
            "passed_original": {"type": "BOOLEAN", "description": "Original failing case now passed."},
            "passed_changed": {"type": "BOOLEAN", "description": "Changed/unseen case also passed."},
            "lesson_id": {"type": "STRING", "description": "Lesson ID for forget/update."},
            "include_pending": {"type": "BOOLEAN", "description": "Include unverified pending failures."},
        },
        "required": ["action"],
    },
    "handler": coding_mode,
}
