"""Verification tests for the installed `call-my-phone-ai` skill & SUKUNA tool."""

from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from actions import call_my_phone as cmp_action
from core.action_loader import discover_actions

REPO_ROOT = Path(__file__).resolve().parents[1]


class _FakeBridgeHandler(BaseHTTPRequestHandler):
    received_calls: list[dict] = []
    cancelled: int = 0

    def log_message(self, _fmt, *_args) -> None:
        return

    def _send(self, code: int, obj: dict) -> None:
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        if self.path == "/health":
            return self._send(200, {"ok": True, "phoneConnected": True})
        return self._send(404, {"error": "Not found"})

    def do_POST(self) -> None:
        ln = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(ln).decode("utf-8") or "{}") if ln else {}
        if self.path == "/call":
            self.__class__.received_calls.append(body)
            return self._send(200, {"state": "ENDED", "decision": "deploy", "userReply": "Go ahead"})
        if self.path == "/cancel":
            self.__class__.cancelled += 1
            return self._send(200, {"cancelled": True})
        return self._send(404, {"error": "Not found"})


class CallMyPhoneSkillTests(unittest.TestCase):
    def test_skill_files_and_env_safe(self) -> None:
        skill = REPO_ROOT / ".agents" / "skills" / "call-my-phone-ai" / "SKILL.md"
        self.assertTrue(skill.is_file())
        self.assertIn("call-my-phone-ai", skill.read_text(encoding="utf-8"))

        env_file = REPO_ROOT / "tools" / "call-my-phone-ai" / ".env"
        self.assertTrue(env_file.is_file())
        env_txt = env_file.read_text(encoding="utf-8")
        self.assertIn("DEFAULT_CALLER_NAME=SUKUNA", env_txt)
        self.assertIn("VOICE_PROVIDER=loopback", env_txt)
        # No real API keys leaked into .env
        self.assertNotIn("AIza", env_txt)

        prompt = (REPO_ROOT / "core" / "prompt.txt").read_text(encoding="utf-8")
        self.assertIn("call_my_phone", prompt)

    def test_tool_auto_discovered(self) -> None:
        reg = discover_actions(REPO_ROOT / "actions")
        self.assertTrue(reg.has("call_my_phone"))

    def test_status_call_cancel_and_secret_redaction(self) -> None:
        _FakeBridgeHandler.received_calls = []
        _FakeBridgeHandler.cancelled = 0
        srv = HTTPServer(("127.0.0.1", 0), _FakeBridgeHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with patch.object(cmp_action, "BRIDGE_URL", f"http://127.0.0.1:{port}"):
                st = json.loads(cmp_action.call_my_phone({"action": "status"}))
                self.assertTrue(st["ok"])
                self.assertTrue(st["phoneConnected"])

                call_res = json.loads(cmp_action.call_my_phone({
                    "action": "call",
                    "title": "Build done",
                    "summary": "Tests passed. api_key=SUPER_SECRET_12345 should never leak",
                    "question": "Deploy now?",
                }))
                self.assertTrue(call_res["ok"])
                self.assertEqual(call_res["state"], "ENDED")
                self.assertEqual(_FakeBridgeHandler.received_calls[0]["callerName"], "SUKUNA")
                self.assertNotIn("SUPER_SECRET_12345", _FakeBridgeHandler.received_calls[0]["summary"])

                can = json.loads(cmp_action.call_my_phone({"action": "cancel"}))
                self.assertTrue(can["ok"])
                self.assertEqual(_FakeBridgeHandler.cancelled, 1)

                guide = json.loads(cmp_action.call_my_phone({"action": "setup_guide"}))
                self.assertTrue(guide["ok"])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_bridge_offline_handled_gracefully(self) -> None:
        with patch.object(cmp_action, "BRIDGE_URL", "http://127.0.0.1:1"):
            st = json.loads(cmp_action.call_my_phone({"action": "status"}))
            self.assertFalse(st["ok"])
            self.assertFalse(st["bridge_online"])


if __name__ == "__main__":
    unittest.main()
