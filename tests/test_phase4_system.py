"""Real functional tests for SUKUNA Phase 4 System Diagnostics, Software Manager, and BT audio guard."""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from actions import software_manager as sw
from actions import system_diagnostics as sd_diag
from core import confirm as confirm_gate
from core.action_loader import discover_actions
from core.wake_service import resolve_input_device
from pathlib import Path


class Phase4DiagnosticsTests(unittest.TestCase):
    def test_bluetooth_hfp_skipped_by_default_to_preserve_stereo_music(self):
        idx, name = resolve_input_device("Headset (Rockerz 371 Hands-Free AG Audio)", allow_bluetooth_hfp=False)
        self.assertNotIn("hands-free", name.lower())
        self.assertNotIn("bthhfenum", name.lower())

    def test_env_redacts_secrets_and_reports_os(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": "sk-should-be-redacted-123456"}):
            env = sd_diag.diagnose_env()
        self.assertEqual(env["env_summary"].get("OPENAI_API_KEY"), "<REDACTED>")
        self.assertIn("python", env)

    def test_full_report_and_dns_flush_gate(self):
        rep = sd_diag.full_report()
        self.assertIn("network", rep)
        self.assertIn("audio", rep)
        self.assertIn("permissions", rep)
        self.assertIn("system", rep)

        with patch.object(confirm_gate, "request", return_value="[CONFIRMATION_PENDING]") as req:
            out = sd_diag.system_diagnostics({"action": "flush_dns"})
        self.assertEqual(out, "[CONFIRMATION_PENDING]")
        self.assertTrue(req.called)


class Phase4SoftwareManagerTests(unittest.TestCase):
    def test_rejects_untrusted_source_and_bad_id(self):
        self.assertIn("Invalid package_id", sw.software_manager({"action": "install", "package_id": "bad; rm -rf /"}))
        self.assertIn("untrusted source", sw.software_manager({"action": "install", "package_id": "OpenJS.NodeJS.LTS", "source": "random_url"}))

    def test_install_requires_confirmation_gate(self):
        with patch.object(confirm_gate, "request", return_value="[CONFIRMATION_PENDING]") as req:
            res = sw.software_manager({"action": "install", "package_id": "OpenJS.NodeJS.LTS", "source": "winget"})
        self.assertEqual(res, "[CONFIRMATION_PENDING]")
        self.assertTrue(req.called)
        self.assertIn("OpenJS.NodeJS.LTS", req.call_args.kwargs["detail"])

    def test_status_reports_winget_availability(self):
        data = json.loads(sw.software_manager({"action": "status"}))
        self.assertIn("winget_available", data)
        self.assertEqual(data["allowed_sources"], ["winget", "msstore"])


class Phase4ToolDiscoveryTests(unittest.TestCase):
    def test_action_loader_discovers_phase4_tools(self):
        reg = discover_actions(Path(__file__).resolve().parent.parent / "actions", logger=lambda _m: None)
        self.assertTrue(reg.has("system_diagnostics"))
        self.assertTrue(reg.has("software_manager"))


if __name__ == "__main__":
    unittest.main()
