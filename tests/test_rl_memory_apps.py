"""Real functional tests for RL feedback, keyword chat archive, Windows 10/11 KB, and smart app switching."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from actions import open_app as open_app_mod
from core.action_loader import discover_actions
from core.app_registry import scan_installed_apps
from core.rl_feedback import RLFeedbackEngine
from memory.chat_archive import ChatArchive
from memory.windows_kb import detect_windows_generation, search_windows_kb


class RLFeedbackAndArchiveTests(unittest.TestCase):
    def test_rl_records_mistakes_rewards_and_recalls_by_keyword(self):
        with tempfile.TemporaryDirectory() as tmp:
            rl = RLFeedbackEngine(db_path=Path(tmp) / "rl.sqlite3")
            res = rl.record_mistake(
                "Opened Bluetooth Hands-Free mic during music playback",
                "Always use built-in Realtek mic when Rockerz 371 stereo music is playing",
                intent_key="audio_mic",
                action_choice="use_bt_hfp",
                reward=-1.0,
            )
            self.assertTrue(res["ok"])
            self.assertLess(res["q_value"], 0.0)

            rl.record_reward("audio_mic", "use_builtin_mic", reward=1.0)
            best = rl.best_action("audio_mic", ["use_bt_hfp", "use_builtin_mic"])
            self.assertEqual(best, "use_builtin_mic")

            lessons = rl.retrieve_lessons("bluetooth music rockerz")
            self.assertTrue(lessons)
            self.assertIn("Realtek", lessons[0]["correction"])
            prompt_block = rl.format_lessons_for_prompt("bluetooth music")
            self.assertIn("LEARNED FROM PAST MISTAKES", prompt_block)

    def test_chat_archive_keyword_fts_and_secret_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            arc = ChatArchive(db_path=Path(tmp) / "chat.sqlite3")
            self.assertTrue(arc.record("user", "Remember my Kanpur school project uses Python and PyQt6", session_id="s1"))
            self.assertTrue(arc.record("assistant", "Noted. Sukuna dashboard runs on port 8088.", session_id="s1"))
            self.assertFalse(arc.record("user", "My CVV is 482 and OTP 998877", session_id="s1"))

            hits = arc.search_keywords("Kanpur Python")
            self.assertEqual(len(hits), 1)
            self.assertIn("PyQt6", hits[0]["text"])
            self.assertEqual(arc.search_keywords("CVV"), [])
            self.assertEqual(arc.stats()["total_turns"], 2)


class WindowsKBAndSmartAppsTests(unittest.TestCase):
    def test_windows_kb_covers_win10_and_win11(self):
        os_gen = detect_windows_generation()
        self.assertIn(os_gen, ("win10", "win11", "darwin", "linux"))
        bt = search_windows_kb("bluetooth headset stereo music")
        self.assertTrue(bt)
        self.assertIn("win10_note", bt[0])
        self.assertIn("win11_note", bt[0])
        mic = search_windows_kb("microphone privacy allow")
        self.assertEqual(mic[0]["uri"], "ms-settings:privacy-microphone")

    def test_installed_apps_scan_finds_real_windows_apps(self):
        apps = scan_installed_apps(save=False)
        self.assertGreater(len(apps), 5, "Expected real installed apps on Windows!")

    def test_open_app_focuses_recent_window_before_launching(self):
        with patch("core.app_registry.focus_existing_window", return_value={"ok": True, "found": True, "title": "YouTube - Google Chrome"}), \
             patch.object(open_app_mod, "_launch_windows") as launch:
            res = open_app_mod.open_app({"app_name": "Chrome"})
        self.assertIn("Switched to already-open", res)
        self.assertIn("Google Chrome", res)
        launch.assert_not_called()

    def test_learning_assistant_auto_discovered(self):
        reg = discover_actions(Path(__file__).resolve().parent.parent / "actions", logger=lambda _m: None)
        self.assertTrue(reg.has("learning_assistant"))


if __name__ == "__main__":
    unittest.main()
