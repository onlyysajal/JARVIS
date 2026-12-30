"""Run with python -m unittest discover -s tests -v. No audio or network needed."""
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hinglish_voice as voice
import voice_assets as assets


class TextTests(unittest.TestCase):
    def test_roman(self):
        self.assertEqual(voice.prepare("Haan, system ready hai."), "हाँ, सिस्टम रेडी है।")

    def test_mixed(self):
        self.assertEqual(voice.prepare("Meeting कब है?"), "मीटिंग कब है?")

    def test_already_spoken(self):
        text = "पेमेंट नहीं हुआ। मीटिंग कल दोपहर साढ़े तीन बजे है।"
        self.assertEqual(voice.prepare(text), text)

    def test_acronyms(self):
        self.assertEqual(voice.prepare("API  GPU"), "ए पी आई जी पी यू")

    def test_reject_empty(self):
        for text in [None, "", "  ", "...", "?!"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                voice.prepare(text)


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="assistant check ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.app = self.root / "Applio folder"
        (self.app / "env").mkdir(parents=True)
        (self.app / "env/python.exe").touch()
        (self.app / "core.py").touch()
        self.model = self.root / "sukuna"
        self.model.mkdir()
        self.enterContext(patch.object(voice, "ROOT", self.root))
        self.enterContext(patch.dict(os.environ, {"APPLIO_DIR": str(self.app), "APPLIO_PYTHON": ""}))

    def test_missing_model(self):
        with self.assertRaises(ValueError):
            voice._applio()

    def test_multiple_models(self):
        for name in ("A.pth", "B.pth"):
            (self.model / name).touch()
        with self.assertRaises(ValueError):
            voice._applio()

    def test_arguments_and_missing_result(self):
        for name in ("sukuna.pth", "match.index"):
            (self.model / name).touch()
        config = voice._applio()
        source, target = self.root / "input sample.wav", self.root / "missing.wav"
        with patch.object(voice.subprocess, "run") as run:
            with self.assertRaises(RuntimeError):
                voice._convert(source, target, config)
        argv = run.call_args.args[0]
        self.assertIsInstance(argv, list)
        self.assertEqual(argv[1:3], ["core.py", "infer"])
        for flag, expected in [("--input-path", source), ("--output-path", target),
                               ("--pth-path", config[2]), ("--index-path", config[3])]:
            self.assertEqual(argv[argv.index(flag) + 1], str(expected))
        self.assertEqual(run.call_args.kwargs["cwd"], self.app)
        self.assertFalse(run.call_args.kwargs.get("shell", False))
        self.assertGreater(run.call_args.kwargs["timeout"], 0)


class AssetTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.enterContext(patch.object(assets, "ROOT", self.root))

    def test_cache_and_wrong_hash(self):
        target = self.root / "sample"
        target.write_bytes(b"123")
        spec = {"path": "sample", "size": 3, "sha256": hashlib.sha256(b"123").hexdigest()}
        with patch.object(assets.urllib.request, "urlopen") as net:
            self.assertEqual(assets.fetch(spec), target)
            target.write_bytes(b"456")
            with self.assertRaises(ValueError):
                assets.fetch(spec)
            net.assert_not_called()

    def test_reject_external_path(self):
        with self.assertRaises(ValueError):
            assets.location({"path": "../unexpected"})

    def make_archive(self, extra=False):
        archive = self.root / "example.zip"
        members = {"Folder/sample.pth": 1, "Folder/sample.index": 1}
        with zipfile.ZipFile(archive, "w") as z:
            for name in members:
                z.writestr(name, b"x")
            if extra:
                z.writestr("unexpected.txt", b"?")
        return {"path": archive.name, "size": archive.stat().st_size, "members": members,
                "sha256": hashlib.sha256(archive.read_bytes()).hexdigest()}

    def test_reject_extra_entries(self):
        with self.assertRaises(ValueError):
            assets.stage(self.make_archive(extra=True))

    def test_stage_and_keep_existing(self):
        spec = self.make_archive()
        assets.stage(spec)
        self.assertEqual({f.name for f in (self.root / "sukuna").iterdir()},
                         {"sample.pth", "sample.index"})
        with self.assertRaises(ValueError):
            assets.stage(spec)


if __name__ == "__main__":
    unittest.main()
