"""Real acceptance tests (1-12) for SUKUNA's Autonomous IDE Development Agent."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import requests

from core.action_loader import discover_actions
from core.checkpoint_manager import CheckpointManager
from core.dev_dashboard import DashboardController
from core.dev_event_bus import DevEventBus
from core.ide_adapters import IDEIntegrationManager
from core.multi_agent_orchestrator import AGENT_ROLES, AgentTask, MultiAgentOrchestrator
from core.project_intelligence import analyze_project
from core.terminal_manager import TerminalManager, detect_shells


class IDEAgentAcceptanceTests(unittest.TestCase):
    def test_01_11_ide_detection_antigravity_and_vscode(self):
        with tempfile.TemporaryDirectory() as tmp:
            bus = DevEventBus(db_path=Path(tmp) / "events.sqlite3")
            mgr = IDEIntegrationManager(bus=bus)
            st = mgr.status_all()
            self.assertIn("antigravity", st)
            self.assertIn("vscode", st)
            # Both Antigravity and VS Code are installed on this Windows machine
            self.assertTrue(st["antigravity"]["installed"], f"Antigravity missing: {st}")
            self.assertTrue(st["vscode"]["installed"], f"VS Code missing: {st}")
            shells = detect_shells()
            self.assertIn("powershell", shells)
            self.assertIn("python", shells)

    def test_02_03_05_project_analysis_edit_and_syntax_error_detection_fix(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "sample_app"
            proj.mkdir()
            (proj / "app.py").write_text("def greet():\n    return 'hello'\n", encoding="utf-8")
            (proj / "requirements.txt").write_text("fastapi\nuvicorn\n", encoding="utf-8")

            bus = DevEventBus(db_path=Path(tmp) / "events.sqlite3")
            rep1 = analyze_project(proj, persist=False, bus=bus)
            self.assertTrue(rep1["ok"])
            self.assertIn("Python", rep1["languages"])
            self.assertEqual(rep1["python_syntax_errors"], [])

            # Introduce real syntax error -> verify analyzer catches it
            (proj / "broken.py").write_text("def bad(:\n    pass\n", encoding="utf-8")
            rep2 = analyze_project(proj, persist=False, bus=bus)
            self.assertEqual(len(rep2["python_syntax_errors"]), 1)
            self.assertEqual(rep2["python_syntax_errors"][0]["file"], "broken.py")

            # Fix error -> re-verify cleanly
            (proj / "broken.py").write_text("def good():\n    return 42\n", encoding="utf-8")
            rep3 = analyze_project(proj, persist=False, bus=bus)
            self.assertEqual(rep3["python_syntax_errors"], [])

    def test_04_12_terminal_and_independent_server_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            bus = DevEventBus(db_path=Path(tmp) / "events.sqlite3")
            tm = TerminalManager(bus=bus)
            r = tm.run_command(f'& "{sys.executable}" -c "print(123+456)"', cwd=tmp, shell="powershell")
            self.assertTrue(r["ok"], r)
            self.assertIn("579", r["stdout"])

            # Start real lightweight HTTP server independently & verify live status + stop
            srv = tm.start_server("test_http", f'& "{sys.executable}" -m http.server 18089 --bind 127.0.0.1', cwd=tmp)
            self.assertTrue(srv["ok"])
            try:
                time.sleep(0.8)
                resp = requests.get("http://127.0.0.1:18089/", timeout=3)
                self.assertEqual(resp.status_code, 200)
                running = [s for s in tm.list_servers() if s["label"] == "test_http"]
                self.assertTrue(running and running[0]["running"])
            finally:
                stop_res = tm.stop_server("test_http")
                self.assertTrue(stop_res["ok"])
                self.assertFalse(stop_res["server"]["running"])

    def test_06_07_checkpoint_diff_conflict_protection_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "proj"
            proj.mkdir()
            f1 = proj / "main.py"
            f1.write_text("x = 1\ny = 2\n", encoding="utf-8")

            bus = DevEventBus(db_path=root / "events.sqlite3")
            cm = CheckpointManager(root_dir=root / "cps", bus=bus)
            cp = cm.create_checkpoint(proj, [f1], task_name="Refactor math")
            cid = cp["checkpoint_id"]

            # Agent edits file
            f1.write_text("x = 10\ny = 2\nz = 3\n", encoding="utf-8")
            cm.mark_after_hashes(cid, verification="verified")

            diff = cm.diff_checkpoint(cid)
            self.assertTrue(diff["ok"])
            self.assertTrue(diff["files"][0]["changed"])
            self.assertEqual(diff["files"][0]["added"], 2)
            self.assertEqual(diff["files"][0]["removed"], 1)
            self.assertTrue(diff["files"][0]["side_by_side"])

            # User makes a newer external edit -> safe restore MUST refuse silent overwrite
            f1.write_text("x = 10\ny = 999\nz = 3\n", encoding="utf-8")
            conflict_res = cm.restore_checkpoint(cid, force=False)
            self.assertFalse(conflict_res["ok"])
            self.assertIn("main.py", conflict_res["conflicts"])
            self.assertIn("999", f1.read_text(encoding="utf-8"))

            # Force restore -> cleanly reverts to original checkpoint
            forced = cm.restore_checkpoint(cid, force=True)
            self.assertTrue(forced["ok"])
            self.assertEqual(f1.read_text(encoding="utf-8"), "x = 1\ny = 2\n")

            # Real event bus recorded checkpoint events
            self.assertTrue(bus.recent(category="checkpoint"))

    def test_08_09_multi_agent_parallel_file_locks_and_stop_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            bus = DevEventBus(db_path=Path(tmp) / "events.sqlite3")
            orch = MultiAgentOrchestrator(bus=bus, max_workers=4, mode="balanced")
            self.assertEqual(len(AGENT_ROLES), 8)

            overlap = {"count": 0, "max_overlap": 0}
            lock = threading.Lock()

            def make_writer(name: str, shared_file: str):
                def _fn(_ctx, _stop):
                    with lock:
                        overlap["count"] += 1
                        overlap["max_overlap"] = max(overlap["max_overlap"], overlap["count"])
                    time.sleep(0.08)
                    with lock:
                        overlap["count"] -= 1
                    return {"ok": True, "operations": [f"wrote {name}"], "files_affected": [shared_file]}
                return _fn

            # Two agents targeting the SAME file MUST NOT run simultaneously (file lock!)
            res = orch.run_plan(
                "Coordinate frontend & backend",
                [
                    AgentTask("fe", "frontend_dev", "Update UI", make_writer("fe", "shared.txt"), files=["shared.txt"]),
                    AgentTask("be", "backend_dev", "Update API", make_writer("be", "shared.txt"), files=["shared.txt"]),
                    AgentTask("qa", "tester", "Verify app", lambda _c, _s: {"ok": True, "operations": ["tested"]}, depends_on=["fe", "be"]),
                ],
                project=tmp,
            )
            self.assertEqual(res["status"], "completed")
            self.assertEqual(overlap["max_overlap"], 1, "File lock failed — two agents overlapped on the same file!")

            # Stop mid-run test (TEST 9)
            def _slow(_ctx, stop_evt):
                stop_evt.wait(2.0)
                return {"ok": True}

            t = threading.Thread(
                target=lambda: orch.run_plan("Stoppable run", [AgentTask("d1", "debugger", "Long task", _slow)]),
                daemon=True,
            )
            t.start()
            time.sleep(0.15)
            orch.stop_all()
            t.join(timeout=3.0)
            self.assertFalse(t.is_alive())
            self.assertTrue(any(r["status"] == "stopped" for r in orch.snapshot()["last_results"]))

    def test_10_event_bus_persists_across_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "events.sqlite3"
            bus1 = DevEventBus(db_path=db)
            bus1.emit("agent", "saved_work", status="completed", actor="project_manager", project="sukuna", target="task-42")
            # Simulate restart with fresh DevEventBus pointing to same SQLite DB
            bus2 = DevEventBus(db_path=db)
            items = bus2.recent(category="agent")
            self.assertTrue(any(e["target"] == "task-42" for e in items))

    def test_dashboard_http_and_tool_discovery(self):
        dash = DashboardController(port=18088)
        st = dash.start()
        self.assertTrue(st["ok"])
        try:
            time.sleep(0.9)
            html = requests.get("http://127.0.0.1:18088/", timeout=4)
            self.assertEqual(html.status_code, 200)
            self.assertIn("SUKUNA", html.text)
            api = requests.get("http://127.0.0.1:18088/api/state", timeout=4)
            self.assertEqual(api.status_code, 200)
            data = api.json()
            self.assertIn("orchestrator", data)
            self.assertEqual(len(data["orchestrator"]["agents"]), 8)
            self.assertIn("ides", data)
        finally:
            dash.stop()

        reg = discover_actions(Path(__file__).resolve().parent.parent / "actions", logger=lambda _m: None)
        self.assertTrue(reg.has("ide_agent"))


if __name__ == "__main__":
    unittest.main()
