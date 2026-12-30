"""Real functional tests for SUKUNA Phase 2 Intelligence modules."""

from __future__ import annotations

import gc
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from core import confirm as confirm_gate
from core.action_loader import discover_actions
from core.error_recovery import ErrorRecoveryEngine, categorize_error, error_signature
from core.task_planner import TaskPlanner, TaskStep, build_dev_env_check_plan
from memory.sqlite_store import SQLiteMemoryStore, contains_sensitive_secret


class Phase2MemoryTests(unittest.TestCase):
    def test_migrates_legacy_sqlite_schema_non_destructively(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "memory.sqlite3"
            legacy_json = root / "long_term.json"
            from contextlib import closing
            with closing(sqlite3.connect(str(db))) as conn:
                conn.execute(
                    "CREATE TABLE memories (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                    "category TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, "
                    "updated_at TEXT NOT NULL, metadata TEXT NOT NULL DEFAULT '{}', "
                    "UNIQUE(category, key))"
                )
                conn.execute(
                    "INSERT INTO memories(category, key, value, updated_at) "
                    "VALUES ('projects', 'sukuna', 'PyQt6 desktop AI assistant', '2026-12-20')"
                )
                conn.commit()
            store = SQLiteMemoryStore(db, legacy_json)
            rows = store.all_entries(scope="project")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["key"], "sukuna")
            self.assertEqual(rows[0]["scope"], "project")
            del rows, store
            gc.collect()

    def test_blocks_sensitive_credentials_and_payment_data(self):
        self.assertIsNotNone(contains_sensitive_secret("My CVV is 482"))
        self.assertIsNotNone(contains_sensitive_secret("OTP: 948271"))
        self.assertIsNotNone(contains_sensitive_secret("AIzaSyFakeKeyValueThatShouldBeBlocked123456"))
        self.assertIsNone(contains_sensitive_secret("Project uses Python 3.12 and PyQt6"))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = SQLiteMemoryStore(root / "m.sqlite3", root / "none.json")
            with self.assertRaises(ValueError):
                store.upsert("notes", "card", "CVV 123")
            store.upsert("projects", "arch", "Uses SQLite FTS5", scope="project", priority=0, tags=["db", "core"])
            self.assertEqual(len(store.search("FTS5", scope="project")), 1)
            self.assertEqual(len(store.search("FTS5", scope="user")), 0)
            del store
            gc.collect()

    def test_duplicates_and_encrypted_export_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = SQLiteMemoryStore(root / "m.sqlite3", root / "none.json")
            store.upsert("projects", "p1", "Sukuna uses PyQt6 desktop interface with crimson theme")
            store.upsert("projects", "p2", "Sukuna uses PyQt6 desktop interface with crimson theme")
            dups = store.find_duplicates(threshold=0.88)
            self.assertTrue(dups)

            enc_file = root / "backup.enc.json"
            exp = store.export_data(enc_file, passphrase="test-passphrase-123")
            self.assertTrue(exp["encrypted"])

            store2 = SQLiteMemoryStore(root / "m2.sqlite3", root / "none.json")
            bad = store2.import_data(enc_file, passphrase="wrong-password")
            self.assertFalse(bad["ok"])
            good = store2.import_data(enc_file, passphrase="test-passphrase-123")
            self.assertTrue(good["ok"])
            self.assertEqual(good["imported"], 2)
            del store, store2
            gc.collect()


class Phase2TaskPlannerTests(unittest.TestCase):
    def test_parallel_safe_steps_and_dependency_ordering(self):
        with tempfile.TemporaryDirectory() as tmp:
            planner = TaskPlanner(db_path=Path(tmp) / "planner.sqlite3", max_workers=3)
            order = []
            lock = threading.Lock()

            def make_step(sid, sleep_s=0.05):
                def _fn(_ctx):
                    time.sleep(sleep_s)
                    with lock:
                        order.append(sid)
                    return sid
                return _fn

            def _step_c(ctx):
                with lock:
                    order.append("c")
                return f"{ctx['a']}+{ctx['b']}"

            steps = [
                TaskStep(id="a", title="Step A", action=make_step("a")),
                TaskStep(id="b", title="Step B", action=make_step("b")),
                TaskStep(id="c", title="Step C", action=_step_c, depends_on=["a", "b"], verify=lambda r: "+" in r),
            ]
            res = planner.execute("Parallel test", steps)
            self.assertEqual(res["status"], "completed")
            self.assertEqual(order[-1], "c")
            self.assertEqual(len(planner.recent_runs(limit=5)), 1)

    def test_cycle_rejected_and_privileged_step_requires_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            planner = TaskPlanner(db_path=Path(tmp) / "planner.sqlite3")
            with self.assertRaises(ValueError):
                planner.execute("Bad DAG", [
                    TaskStep(id="x", title="X", action=lambda _c: 1, depends_on=["y"]),
                    TaskStep(id="y", title="Y", action=lambda _c: 2, depends_on=["x"]),
                ])

            ran = {"privileged": False}

            def _priv(_ctx):
                ran["privileged"] = True
                return "should not run automatically"

            with patch.object(confirm_gate, "request", return_value="[CONFIRMATION_PENDING]") as req:
                res = planner.execute("Approval gate test", [
                    TaskStep(id="p", title="Install system package", action=_priv, risk="privileged"),
                    TaskStep(id="after", title="Post-check", action=lambda _c: "ok", depends_on=["p"]),
                ])
            self.assertFalse(ran["privileged"])
            self.assertTrue(req.called)
            self.assertEqual(res["status"], "awaiting_approval")
            by_id = {s["id"]: s for s in res["steps"]}
            self.assertEqual(by_id["after"]["status"], "skipped")

    def test_retry_and_real_dev_env_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            planner = TaskPlanner(db_path=Path(tmp) / "planner.sqlite3")
            calls = {"n": 0}

            def _flaky(_ctx):
                calls["n"] += 1
                if calls["n"] < 2:
                    raise RuntimeError("transient network hiccup")
                return "recovered"

            res = planner.execute("Retry test", [
                TaskStep(id="r", title="Flaky step", action=_flaky, retries=2, retry_delay_s=0.02)
            ])
            self.assertEqual(res["status"], "completed")
            self.assertEqual(res["steps"][0]["attempts"], 2)

            env_res = planner.execute("Check dev env", build_dev_env_check_plan())
            self.assertEqual(env_res["status"], "completed")


class Phase2ErrorRecoveryTests(unittest.TestCase):
    def test_categorize_record_and_recall_verified_fix(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = SQLiteMemoryStore(root / "m.sqlite3", root / "none.json")
            engine = ErrorRecoveryEngine(store)
            self.assertEqual(categorize_error("socket timeout talking to host"), "network")
            self.assertEqual(
                error_signature("Timeout after 30s at 0x1234"),
                error_signature("Timeout after 60s at 0xABCD"),
            )
            engine.save_resolution(
                "ModuleNotFoundError: No module named 'pyserial'",
                "Install pyserial using: python -m pip install pyserial",
                context="hardware_module",
                verified=True,
            )
            analysis = engine.analyze_and_record("ModuleNotFoundError: No module named 'pyserial'")
            self.assertEqual(analysis["category"], "missing_dependency")
            self.assertFalse(analysis["auto_code_edit_allowed"])
            self.assertIn("pyserial", analysis["recommended_action"])
            del store
            gc.collect()


class Phase2ToolDiscoveryTests(unittest.TestCase):
    def test_action_loader_discovers_new_tools(self):
        reg = discover_actions(Path(__file__).resolve().parent.parent / "actions", logger=lambda _m: None)
        self.assertTrue(reg.has("memory_admin"))
        self.assertTrue(reg.has("task_planner"))
        self.assertTrue(reg.has("system_enhancements"))


if __name__ == "__main__":
    unittest.main()
