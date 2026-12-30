"""Acceptance test suite covering every row in voice_kit/Antigravity_Sukuna_Prompt.md."""

from __future__ import annotations

import os
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

from core import local_voice as lv
from core.action_loader import discover_actions


def _write_audible_wav(path: Path, sr: int = 22050, dur_s: float = 0.2) -> None:
    t = np.linspace(0, dur_s, int(sr * dur_s), endpoint=False, dtype=np.float32)
    pcm = (np.sin(2 * np.pi * 220.0 * t) * 14000.0).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


class HinglishSpeechTests(unittest.TestCase):
    def test_roman_ready(self):
        self.assertEqual(lv.prepare_speech_text("Haan, system ready hai."), "हाँ, सिस्टम रेडी है।")

    def test_meeting_time(self):
        self.assertEqual(lv.prepare_speech_text("Meeting kal 3:30 PM par hai."), "मीटिंग कल दोपहर साढ़े तीन बजे है।")

    def test_negation_preserved(self):
        out = lv.prepare_speech_text("Payment nahi hua.")
        self.assertEqual(out, "पेमेंट नहीं हुआ।")
        self.assertIn("नहीं", out)

    def test_currency_and_acronyms(self):
        out = lv.prepare_speech_text("₹1,250 baaki hain. AI API GPU check karo.")
        self.assertIn("एक हज़ार दो सौ पचास रुपये", out)
        self.assertIn("ए आई", out)
        self.assertIn("ए पी आई", out)
        self.assertIn("जी पी यू", out)

    def test_ambiguous_english_words_untouched(self):
        s = "This is my main file, I am going to do it."
        out = lv.prepare_speech_text(s)
        self.assertIn("main", out)
        self.assertIn("is", out)
        self.assertIn("am", out)
        self.assertIn("do", out)

    def test_secret_url_and_code_stripped(self):
        raw = "Check https://secret.example.com api_key=AIzaSyFakeSecret1234567890123456\n```python\nprint('x')\n```"
        out = lv.prepare_speech_text(raw)
        self.assertNotIn("AIza", out)
        self.assertNotIn("https://", out)
        self.assertNotIn("print", out)
        self.assertEqual(out, "कोड स्क्रीन पर है।")

    def test_display_speech_json_and_negation_fact_guard(self):
        good = '{"display":"Payment nahi hua.","speech":"पेमेंट नहीं हुआ।"}'
        disp, sp = lv.parse_display_and_speech(good)
        self.assertEqual(disp, "Payment nahi hua.")
        self.assertEqual(sp, "पेमेंट नहीं हुआ।")

        # Flipped negation MUST fall back to original display text!
        flipped = '{"display":"Payment nahi hua.","speech":"पेमेंट हो गया।"}'
        disp2, sp2 = lv.parse_display_and_speech(flipped)
        self.assertIn("नहीं", sp2)
        self.assertEqual(disp2, "Payment nahi hua.")


class LocalVoiceEngineTests(unittest.TestCase):
    def test_deduplication_and_streaming_deltas_ignored(self):
        eng = lv.LocalVoiceEngine(mode="piper")
        with patch.object(eng, "start"):
            # Streaming delta (is_final=False) ignored
            self.assertFalse(eng.enqueue("Haan", turn_id="t1", is_final=False))
            # Final reply queued once; duplicate ignored
            self.assertTrue(eng.enqueue("Haan, system ready hai.", turn_id="t1", is_final=True))
            self.assertFalse(eng.enqueue("Haan, system ready hai.", turn_id="t1", is_final=True))
            self.assertEqual(eng._queue.qsize(), 1)
        eng.close()

    def test_rvc_failure_falls_back_to_piper_once(self):
        played: list[Path] = []
        statuses: list[str] = []
        starts_ends: list[str] = []
        eng = lv.LocalVoiceEngine(
            mode="sukuna",
            on_start=lambda: starts_ends.append("start"),
            on_end=lambda: starts_ends.append("end"),
            on_status=lambda m: statuses.append(m),
        )

        def fake_piper(_txt, out_wav: Path):
            _write_audible_wav(out_wav)
            return {"gen_s": 0.05, "duration_s": 0.2}

        with patch.object(eng, "_synthesize_piper_wav", side_effect=fake_piper), \
             patch.object(eng, "_run_rvc", side_effect=RuntimeError("rvc_missing")), \
             patch.object(eng, "_play_wav", side_effect=lambda p, _g: played.append(p)):
            eng._process_item({"turn_id": "t2", "speech": "हाँ, सिस्टम रेडी है।", "use_rvc": True, "gen_id": 0})

        self.assertEqual(len(played), 1, "Must play Piper fallback exactly once!")
        self.assertEqual(starts_ends, ["start", "end"], "Mic/echo hooks must always pair & restore!")
        self.assertTrue(any("falling back to Piper" in s for s in statuses))

    def test_mute_during_conversion_produces_no_audio_or_fallback(self):
        muted = {"v": False}
        played: list[Path] = []
        eng = lv.LocalVoiceEngine(mode="sukuna", is_muted=lambda: muted["v"])

        def fake_piper(_txt, out_wav: Path):
            _write_audible_wav(out_wav)
            return {"gen_s": 0.05, "duration_s": 0.2}

        def mute_during_rvc(_src, _dst, _g):
            muted["v"] = True
            raise InterruptedError("cancelled")

        with patch.object(eng, "_synthesize_piper_wav", side_effect=fake_piper), \
             patch.object(eng, "_run_rvc", side_effect=mute_during_rvc), \
             patch.object(eng, "_play_wav", side_effect=lambda p, _g: played.append(p)):
            eng._process_item({"turn_id": "t3", "speech": "हाँ।", "use_rvc": True, "gen_id": 0})

        self.assertEqual(played, [], "Must stay silent if muted during conversion!")

    def test_stop_and_shutdown_no_overlap(self):
        active = {"n": 0, "max": 0}
        lock = threading.Lock()
        eng = lv.LocalVoiceEngine(mode="piper")

        def fake_piper(_txt, out_wav: Path):
            _write_audible_wav(out_wav, dur_s=0.1)
            return {"gen_s": 0.01, "duration_s": 0.1}

        def fake_play(_p, _g):
            with lock:
                active["n"] += 1
                active["max"] = max(active["max"], active["n"])
            time.sleep(0.08)
            with lock:
                active["n"] -= 1

        with patch.object(eng, "_synthesize_piper_wav", side_effect=fake_piper), \
             patch.object(eng, "_play_wav", side_effect=fake_play):
            eng.enqueue("One.", turn_id="a")
            eng.enqueue("Two.", turn_id="b")
            time.sleep(0.35)
            eng.stop()
            eng.close()
        self.assertLessEqual(active["max"], 1, "Audio overlapped!")

    def test_voice_mode_tool_discovered(self):
        reg = discover_actions(Path(__file__).resolve().parent.parent / "actions", logger=lambda _m: None)
        self.assertTrue(reg.has("voice_mode"))

    def test_wav_validation_catches_silent_and_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "good.wav"
            bad = Path(tmp) / "silent.wav"
            _write_audible_wav(good)
            with wave.open(str(bad), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(22050)
                wf.writeframes(b"\x00" * 4410)
            self.assertTrue(lv.validate_wav(good)[0])
            self.assertFalse(lv.validate_wav(bad)[0])

    def test_deep_tone_shaping_and_wav_callback(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "tone.wav"
            _write_audible_wav(p, dur_s=0.3)
            res = lv.apply_deep_tone(p, semitones=-2.0, bass_boost_db=3.5, presence_db=1.5)
            self.assertTrue(res["applied"])
            ok, meta = lv.validate_wav(p)
            self.assertTrue(ok, f"Invalid WAV after deep tone: {meta}")
            # -2 semitones shifts duration up by 2^(2/12) ≈ 1.122x (compensated by Piper length_scale)
            self.assertGreater(meta["duration_s"], 0.32)

        played_cb: list[Path] = []
        eng = lv.LocalVoiceEngine(
            mode="piper",
            deep_tone=True,
            pitch_semitones=-2.0,
            on_wav_play=lambda wp: played_cb.append(wp),
        )

        def fake_piper(_txt, out_wav: Path):
            self.assertTrue(getattr(eng, "_active_pitch_comp", False))
            _write_audible_wav(out_wav, dur_s=0.25)
            return {"gen_s": 0.02, "duration_s": 0.25}

        with patch.object(eng, "_synthesize_piper_wav", side_effect=fake_piper), \
             patch.object(eng, "_play_wav"):
            eng._process_item({"turn_id": "dt1", "speech": "हाँ, सिस्टम रेडी है।", "use_rvc": False, "gen_id": 0})

        self.assertEqual(len(played_cb), 1)
        m = eng.last_metrics()
        self.assertTrue(m["deep_tone"])
        self.assertEqual(m["pitch_semitones"], -2.0)


if __name__ == "__main__":
    unittest.main()
