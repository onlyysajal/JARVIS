"""Real functional tests for SUKUNA Remote Telephony & Calling Phase."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from actions import telephony_manager as tm
from core import confirm as confirm_gate


class TelephonyPhaseTests(unittest.TestCase):
    def test_twiml_escapes_xml_and_masks_phone(self):
        xml = tm.build_twiml_say("Build <main> & tests passed!")
        self.assertIn("&lt;main&gt;", xml)
        self.assertIn("&amp;", xml)
        self.assertIn("Polly.Aditi", xml)
        self.assertEqual(tm.mask_phone("+919876543210"), "+91****3210")

    def test_twilio_signature_verification(self):
        url = "https://example.com/api/telephony/incoming"
        params = {"From": "+919876543210", "CallSid": "CA" + "a" * 32}
        tok = "secret_auth_token_123"
        payload = url + "CallSid" + params["CallSid"] + "From" + params["From"]
        valid_sig = base64.b64encode(hmac.new(tok.encode(), payload.encode(), hashlib.sha1).digest()).decode()
        self.assertTrue(tm.verify_twilio_signature(url, params, valid_sig, tok))
        self.assertFalse(tm.verify_twilio_signature(url, params, "bad_sig", tok))

    def test_contacts_permissions_and_call_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            contacts_file = root / "approved_contacts.json"
            hist_file = root / "telephony_history.jsonl"
            with patch.object(tm, "CONTACTS_PATH", contacts_file), \
                 patch.object(tm, "HISTORY_PATH", hist_file):
                # Add SMS-only contact
                add_res = tm.telephony_manager({
                    "action": "add_contact",
                    "contact": "boss",
                    "phone": "+919876543210",
                    "allow_call": False,
                    "allow_sms": True,
                })
                self.assertIn("+91****3210", add_res)

                # Outbound call blocked because allow_call=False
                blocked = tm.telephony_manager({"action": "make_call", "contact": "boss", "message": "Hi"})
                self.assertIn("disabled", blocked)

                # Enable calls, verify confirmation gate required when creds set
                tm.telephony_manager({
                    "action": "add_contact",
                    "contact": "owner",
                    "phone": "+919811112222",
                    "allow_call": True,
                    "allow_sms": True,
                })
                with patch.dict("os.environ", {
                    "TWILIO_ACCOUNT_SID": "AC" + "0" * 32,
                    "TWILIO_AUTH_TOKEN": "tok123",
                    "TWILIO_FROM_NUMBER": "+15550001111",
                }):
                    with patch.object(confirm_gate, "request", return_value="[CONFIRMATION_PENDING]") as req:
                        res = tm.telephony_manager({"action": "make_call", "contact": "owner", "message": "Build done!"})
                    self.assertEqual(res, "[CONFIRMATION_PENDING]")
                    self.assertTrue(req.called)

                    # Verify actual _place_call posts TwiML properly (mocked HTTP)
                    fake_resp = MagicMock(status_code=201, content=b'{"sid":"CA' + b'1'*32 + b'","status":"queued"}')
                    fake_resp.json.return_value = {"sid": "CA" + "1" * 32, "status": "queued"}
                    with patch("actions.telephony_manager.requests.post", return_value=fake_resp) as post:
                        out = tm._place_call("owner", "+919811112222", "Build finished cleanly")
                    self.assertIn("queued", out)
                    self.assertIn("<Say", post.call_args.kwargs["data"]["Twiml"])

                # Incoming authorized vs unauthorized caller
                tw_ok = tm.handle_incoming_caller("+919811112222")
                self.assertIn("SUKUNA is online", tw_ok)
                self.assertIn("<Gather", tw_ok)
                tw_bad = tm.handle_incoming_caller("+19999999999")
                self.assertIn("Unauthorized", tw_bad)

                # Two-way spoken voice commands from approved caller
                cmd_st = tm.handle_voice_command("+919811112222", "check system status")
                self.assertIn("RAM is", cmd_st)
                self.assertIn("<Gather", cmd_st)
                cmd_bye = tm.handle_voice_command("+919811112222", "goodbye")
                self.assertIn("Goodbye owner", cmd_bye)
                self.assertNotIn("<Gather", cmd_bye)
                cmd_unauth = tm.handle_voice_command("+19999999999", "stop agents")
                self.assertIn("Unauthorized", cmd_unauth)

                # Invalid SID rejected
                bad_sid = json.loads(tm.telephony_manager({"action": "call_status", "call_sid": "INVALID"}))
                self.assertFalse(bad_sid["ok"])

                # History recorded
                hist = json.loads(tm.telephony_manager({"action": "history"}))
                self.assertGreaterEqual(len(hist), 3)

                # Remove contact
                rm = tm.telephony_manager({"action": "remove_contact", "contact": "boss"})
                self.assertIn("Removed", rm)

    def test_real_pid_completion_watcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(tm, "HISTORY_PATH", Path(tmp) / "hist.jsonl"):
                proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.3)"])
                res = json.loads(tm.telephony_manager({
                    "action": "watch_pid",
                    "pid": proc.pid,
                    "label": "unit_build",
                    "notify_mode": "log",
                }))
                self.assertTrue(res["ok"])
                proc.wait(timeout=5)
                time.sleep(0.3)
                hist = json.loads(tm.telephony_manager({"action": "history"}))
                self.assertTrue(any(h.get("type") == "watcher_done" and h.get("label") == "unit_build" for h in hist))


if __name__ == "__main__":
    unittest.main()
