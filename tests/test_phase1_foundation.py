"""Real functional tests for SUKUNA Phase 1 Foundation modules."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
import wave
from pathlib import Path

from core.ipc_bus import IPCServer, send_ipc
from core.process_manager import (
    SingleInstanceLock,
    is_pid_alive,
    read_health,
    write_health,
)
from core.runtime_paths import BASE_DIR, ensure_wake_sound, load_dotenv_if_present
from core.wake_service import WakeWordService, detect_available_backends, matches_wake_phrase


class RuntimePathsTests(unittest.TestCase):
    def test_wake_sound_synthesizes_valid_wav(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav_path = Path(tmp) / "wake.wav"
            out = ensure_wake_sound(wav_path)
            self.assertTrue(out.exists())
            self.assertGreater(out.stat().st_size, 4096)
            with wave.open(str(out), "rb") as wf:
                self.assertEqual(wf.getnchannels(), 1)
                self.assertEqual(wf.getframerate(), 24000)
                self.assertGreater(wf.getnframes(), 5000)

    def test_base_dir_is_absolute_project_root(self):
        self.assertTrue(BASE_DIR.is_absolute())
        self.assertTrue((BASE_DIR / "main.py").exists())


class ProcessManagerTests(unittest.TestCase):
    def test_single_instance_lock_prevents_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            lock1 = SingleInstanceLock("svc_test", lock_dir=d)
            lock2 = SingleInstanceLock("svc_test", lock_dir=d)
            self.assertTrue(lock1.acquire())
            self.assertFalse(lock2.acquire())
            lock1.release()
            self.assertTrue(lock2.acquire())
            lock2.release()

    def test_is_pid_alive_checks_token(self):
        self.assertTrue(is_pid_alive(os.getpid()))
        self.assertFalse(is_pid_alive(os.getpid(), expected_token="definitely_not_in_cmdline_xyz"))
        self.assertFalse(is_pid_alive(-1))

    def test_health_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            hp = Path(tmp) / "health.json"
            write_health({"service_running": True, "service_pid": 123}, path=hp)
            data = read_health(path=hp)
            self.assertTrue(data["service_running"])
            self.assertEqual(data["service_pid"], 123)
            self.assertIn("updated_at", data)


class IPCBusTests(unittest.TestCase):
    def test_auth_and_allowlist_enforced(self):
        with tempfile.TemporaryDirectory() as tmp:
            ipc_file = Path(tmp) / "ipc.json"
            srv = IPCServer(lambda cmd, payload: {"ok": True, "echo": cmd, "p": payload}, ipc_file=ipc_file)
            port = srv.start()
            try:
                self.assertGreater(port, 0)
                ok_resp = send_ipc("ping", {"x": 1}, ipc_file=ipc_file)
                self.assertTrue(ok_resp["ok"])
                self.assertEqual(ok_resp["echo"], "ping")

                # Disallowed command must be rejected client- and server-side
                bad_cmd = send_ipc("exec_shell", {"cmd": "whoami"}, ipc_file=ipc_file)
                self.assertFalse(bad_cmd["ok"])
                self.assertIn("disallowed", bad_cmd["error"])

                # Wrong token must be rejected by server
                import socket
                with socket.create_connection(("127.0.0.1", port), timeout=2.0) as s:
                    s.sendall((json.dumps({"token": "bad", "command": "ping"}) + "\n").encode())
                    raw = s.recv(4096).decode()
                self.assertFalse(json.loads(raw)["ok"])
                self.assertEqual(json.loads(raw)["error"], "unauthorized")
            finally:
                srv.stop()
            self.assertFalse(ipc_file.exists())


class WakeServiceTests(unittest.TestCase):
    def test_detect_backends_reports_windows_sapi(self):
        backends = detect_available_backends()
        self.assertIn("windows_sapi", backends)
        if os.name == "nt":
            self.assertTrue(backends["windows_sapi"]["available"])
            self.assertEqual(backends["windows_sapi"]["phrase"], "sukuna wake up")

    def test_matches_wake_phrase_fuzzy_and_rejects_noise(self):
        self.assertTrue(matches_wake_phrase("sukuna wake up")[0])
        self.assertTrue(matches_wake_phrase("wake up sukuna")[0])
        self.assertTrue(matches_wake_phrase("Wake up Sakuna!")[0])
        self.assertTrue(matches_wake_phrase("hey sookuna")[0])
        self.assertTrue(matches_wake_phrase("su kuna wake up")[0])
        self.assertFalse(matches_wake_phrase("what is the weather today")[0])
        self.assertFalse(matches_wake_phrase("open chrome browser")[0])
        self.assertFalse(matches_wake_phrase("wake up tomorrow at seven")[0])

    def test_wake_service_starts_pauses_resumes_and_stops_cleanly(self):
        if os.name != "nt":
            self.skipTest("Windows SAPI wake test runs on Windows")
        svc = WakeWordService(on_wake=lambda _t, _c: None, enabled=True, play_chime=False)
        try:
            self.assertTrue(svc.start())
            deadline = time.monotonic() + 10.0
            while time.monotonic() < deadline:
                if svc.status()["ready"]:
                    break
                time.sleep(0.2)
            st = svc.status()
            self.assertTrue(st["ready"], f"Wake listener failed to become ready: {st}")
            self.assertIsNotNone(st["worker_pid"])
            svc.pause()
            time.sleep(0.2)
            self.assertTrue(svc.status()["paused"])
            svc.resume()
            time.sleep(0.2)
            self.assertFalse(svc.status()["paused"])
        finally:
            svc.stop()
        self.assertFalse(svc.status()["running"])


if __name__ == "__main__":
    unittest.main()
