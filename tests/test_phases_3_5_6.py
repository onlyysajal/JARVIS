"""Real functional tests for SUKUNA Phases 3, 4B, 5, and 6 modules."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from actions import (
    api_integrator,
    finance_assistant,
    github_manager,
    hardware_manager,
    power_manager,
    telephony_manager,
    ui_accessibility,
)
from core import confirm as confirm_gate
from core.action_loader import discover_actions
from core.security_manager import SecurityManager
from core.visual_engine import analyze_image, match_template


class Phase3AccessibilityAndVisionTests(unittest.TestCase):
    def test_list_windows_and_java_access_check(self):
        wins = ui_accessibility.list_windows(limit=10)
        self.assertTrue(wins["ok"])
        self.assertIsInstance(wins["windows"], list)
        jab = ui_accessibility.java_access_status()
        self.assertIn("java_installed", jab)

    def test_opencv_layout_and_template_match(self):
        import cv2
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            img = np.zeros((240, 320, 3), dtype=np.uint8)
            cv2.rectangle(img, (20, 20), (140, 120), (255, 255, 255), -1)
            cv2.rectangle(img, (200, 150), (260, 200), (0, 23, 255), -1)
            scr = root / "screen.png"
            tpl = root / "tpl.png"
            cv2.imwrite(str(scr), img)
            cv2.imwrite(str(tpl), img[150:200, 200:260])

            info = analyze_image(scr)
            self.assertTrue(info["ok"])
            self.assertGreaterEqual(info["ui_regions_count"], 1)

            m = match_template(scr, tpl, threshold=0.9)
            self.assertTrue(m["ok"])
            self.assertTrue(m["matched"])
            self.assertGreaterEqual(m["confidence"], 0.99)


class Phase4BHardwareTests(unittest.TestCase):
    def test_serial_write_blocks_unauthorized_port(self):
        res = json.loads(hardware_manager.hardware_manager({"action": "serial_write", "port": "COM99", "data": "PING"}))
        self.assertFalse(res["ok"])
        self.assertIn("not authorized", res["error"])

    def test_list_devices_reports_serial_and_pyserial_status(self):
        res = json.loads(hardware_manager.hardware_manager({"action": "list_devices", "kind": "serial"}))
        self.assertIn("pyserial_installed", res)
        self.assertIn("authorized_ports", res)


class Phase5IntegrationsTests(unittest.TestCase):
    def test_github_push_requires_confirmation(self):
        with patch.object(confirm_gate, "request", return_value="[CONFIRMATION_PENDING]") as req:
            out = github_manager.github_manager({"action": "commit_and_push", "message": "test commit"})
        self.assertEqual(out, "[CONFIRMATION_PENDING]")
        self.assertTrue(req.called)

    def test_api_integrator_rejects_bad_scheme_and_gates_post(self):
        self.assertIn("valid", api_integrator.api_integrator({"action": "register", "name": "bad", "url": "ftp://example.com"}))
        with patch.object(confirm_gate, "request", return_value="[CONFIRMATION_PENDING]") as req:
            out = api_integrator.api_integrator({"action": "call", "method": "POST", "url": "https://example.com/hook", "payload": {"a": 1}})
        self.assertEqual(out, "[CONFIRMATION_PENDING]")
        self.assertTrue(req.called)

    def test_power_manager_validates_mac_and_gates_shutdown(self):
        bad = power_manager.send_wol_packet("not-a-mac")
        self.assertFalse(bad["ok"])
        with patch.object(confirm_gate, "request", return_value="[CONFIRMATION_PENDING]") as req:
            out = power_manager.power_manager({"action": "shutdown", "delay_seconds": 120})
        self.assertEqual(out, "[CONFIRMATION_PENDING]")
        self.assertTrue(req.called)

    def test_telephony_blocks_unapproved_contact(self):
        out = telephony_manager.telephony_manager({"action": "notify_sms", "contact": "unknown_stranger", "message": "hi"})
        self.assertIn("Refused", out)

    def test_finance_refuses_payments_and_secrets(self):
        self.assertIn("Refused", finance_assistant.finance_assistant({"action": "pay"}))
        self.assertIn("Refused", finance_assistant.finance_assistant({"action": "add_cart", "item": "My CVV is 999"}))


class Phase6SecurityTests(unittest.TestCase):
    def test_rbac_revocation_audit_and_resource_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "audit.log"
            sec = SecurityManager(audit_log=log_path, default_role="standard")
            self.assertTrue(sec.is_allowed("read"))
            self.assertFalse(sec.is_allowed("install"))
            self.assertTrue(sec.is_allowed("install", role="admin"))
            sec.revoke("read")
            self.assertFalse(sec.is_allowed("read"))
            sec.restore("read")
            self.assertTrue(sec.is_allowed("read"))
            self.assertGreaterEqual(len(log_path.read_text(encoding="utf-8").splitlines()), 5)
            budget = sec.resource_budget()
            self.assertIn("low_memory_mode", budget)

    def test_all_new_tools_auto_discovered(self):
        reg = discover_actions(Path(__file__).resolve().parent.parent / "actions", logger=lambda _m: None)
        for name in (
            "system_enhancements",
            "memory_admin",
            "task_planner",
            "system_diagnostics",
            "software_manager",
            "ui_accessibility",
            "hardware_manager",
            "github_manager",
            "api_integrator",
            "power_manager",
            "telephony_manager",
            "finance_assistant",
        ):
            self.assertTrue(reg.has(name), f"Tool '{name}' was not discovered!")


if __name__ == "__main__":
    unittest.main()
