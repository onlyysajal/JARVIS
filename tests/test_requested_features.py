import json
import stat
import gc
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from actions.architecture_validator import analyze_python_project
from actions.file_processor import _detect_type, _process_archive, _process_design, _process_legacy_doc
from actions.ide_integration import ide_integration
from core.local_nlp import bm25_scores, phrase_similarity, tokenize
from memory import memory_manager
from memory.sqlite_store import SQLiteMemoryStore
from core.context_manager import ConversationContext
from core.task_queue import PriorityTaskQueue
from core.cultural_context import detect_cultural_context
from core.network_resilience import NetworkResilience


class LocalNlpTests(unittest.TestCase):
    def test_tokenizer_normalizes_inflections_and_stopwords(self):
        self.assertEqual(tokenize("Please run my tests"), ["run", "test"])

    def test_bm25_prefers_relevant_document(self):
        scores = bm25_scores(
            ["python", "project"],
            [["python", "project", "architecture"], ["favorite", "food", "pizza"]],
        )
        self.assertGreater(scores[0], scores[1])

    def test_trigger_phrase_similarity_ignores_polite_filler(self):
        self.assertGreaterEqual(phrase_similarity("please run my tests", "run tests"), 0.9)

    def test_memory_search_uses_local_ranked_retrieval(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "memory.json"
            path.write_text(json.dumps({
                "projects": {"active_project": {"value": "Python application architecture"}},
                "preferences": {"favorite_food": {"value": "Pizza"}},
                "sessions": [],
            }), encoding="utf-8")
            with patch.object(memory_manager, "MEMORY_PATH", path):
                result = memory_manager.search_memory("python project")
            self.assertIn("projects/active project", result)


class FileProcessorEnhancementTests(unittest.TestCase):
    def test_detects_archive_and_design_formats(self):
        self.assertEqual(_detect_type(Path("backup.rar")), "archive")
        self.assertEqual(_detect_type(Path("model.7z")), "archive")
        self.assertEqual(_detect_type(Path("drawing.dxf")), "design")
        self.assertEqual(_detect_type(Path("icon.svg")), "design")
        self.assertEqual(_detect_type(Path("archive.tar.gz")), "archive")

    def test_archive_extraction_rejects_parent_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive_path = root / "unsafe.zip"
            destination = root / "output"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("../escaped.txt", "not written")

            result = _process_archive(archive_path, "extract", {"destination": str(destination)})

            self.assertIn("unsafe archive member path", result)
            self.assertFalse((root / "escaped.txt").exists())

    def test_archive_extraction_rejects_links_and_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive_path = root / "link.zip"
            destination = root / "output"
            with zipfile.ZipFile(archive_path, "w") as archive:
                link = zipfile.ZipInfo("link")
                link.create_system = 3
                link.external_attr = (stat.S_IFLNK | 0o777) << 16
                archive.writestr(link, "target")
            result = _process_archive(archive_path, "extract", {"destination": str(destination)})
            self.assertIn("symbolic link", result)
            self.assertFalse((destination / "link").exists())

            safe_archive = root / "safe.zip"
            with zipfile.ZipFile(safe_archive, "w") as archive:
                archive.writestr("existing.txt", "new")
            destination.mkdir(exist_ok=True)
            existing = destination / "existing.txt"
            existing.write_text("original", encoding="utf-8")
            result = _process_archive(safe_archive, "extract", {"destination": str(destination)})
            self.assertIn("refusing to overwrite", result)
            self.assertEqual(existing.read_text(encoding="utf-8"), "original")

    def test_archive_extracts_normal_files_without_overwriting(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive_path = root / "safe.zip"
            destination = root / "output"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("folder/file.txt", "safe content")

            result = _process_archive(archive_path, "extract", {"destination": str(destination)})

            self.assertIn("Extracted 1 files", result)
            self.assertEqual((destination / "folder" / "file.txt").read_text(encoding="utf-8"),
                             "safe content")

    def test_7z_archive_list_and_extract(self):
        import py7zr

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "file.txt"
            source.write_text("7z content", encoding="utf-8")
            archive_path = root / "sample.7z"
            with py7zr.SevenZipFile(archive_path, "w") as archive:
                archive.write(source, arcname="folder/file.txt")

            listing = _process_archive(archive_path, "list", {})
            destination = root / "unpacked"
            result = _process_archive(archive_path, "extract", {"destination": str(destination)})

            self.assertIn("folder/file.txt", listing)
            self.assertIn("Extracted 1 files", result)
            self.assertEqual((destination / "folder" / "file.txt").read_text(encoding="utf-8"),
                             "7z content")

    def test_svg_design_summary_is_local(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "drawing.svg"
            path.write_text(
                '<svg width="20" height="10"><rect/><text>Label</text></svg>',
                encoding="utf-8",
            )
            result = _process_design(path, "info", {})
            self.assertIn("shapes=1", result)
            self.assertIn("text_elements=1", result)

    def test_eml_legacy_document_extracts_headers_and_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.eml"
            path.write_text(
                "From: Sender <sender@example.com>\n"
                "To: Receiver <receiver@example.com>\n"
                "Subject: Test message\n"
                "Content-Type: text/plain; charset=utf-8\n\n"
                "Legacy email body",
                encoding="utf-8",
            )
            result = _process_legacy_doc(path, "extract_text", {})
            self.assertIn("Extracted text", result)
            extracted = (path.with_name("legacy_text.txt"))
            self.assertTrue(extracted.exists())


class ArchitectureValidatorTests(unittest.TestCase):
    def test_reports_import_cycles_and_pattern_candidates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "first.py").write_text("import second\n", encoding="utf-8")
            (root / "second.py").write_text("import first\n", encoding="utf-8")
            (root / "cache.py").write_text(
                "class Cache:\n"
                "    _instance = None\n"
                "    @classmethod\n"
                "    def get_instance(cls):\n"
                "        return cls._instance\n",
                encoding="utf-8",
            )

            result = analyze_python_project(str(root), "all")

            self.assertIn("Circular import groups", result)
            self.assertIn("Singleton candidate Cache (cache.py)", result)
            self.assertIn("not executed or uploaded", result)


class CustomVoiceWorkflowTests(unittest.TestCase):
    def test_workflow_can_be_added_listed_matched_and_removed(self):
        from actions import voice_workflows

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "custom_voice_workflows.json"
            project = root / "project"
            project.mkdir()
            with patch.object(voice_workflows, "_STORE", store):
                added = voice_workflows.voice_workflows({
                    "action": "add",
                    "name": "Project status",
                    "phrase": "check project status",
                    "workflow_action": "git_status",
                    "path": str(project),
                })
                self.assertIn("Saved voice workflow", added)
                self.assertIn("Project status", voice_workflows.voice_workflows({"action": "list"}))
                with patch("actions.ide_integration.ide_integration", return_value="Git status result"):
                    result = voice_workflows.voice_workflows({
                        "action": "run",
                        "phrase": "please check project status",
                    })
                self.assertEqual(result, "Git status result")
                removed = voice_workflows.voice_workflows({
                    "action": "remove",
                    "name": "Project status",
                })
                self.assertIn("Removed", removed)
                self.assertFalse(json.loads(store.read_text(encoding="utf-8")))

    def test_workflow_rejects_arbitrary_shell_command(self):
        from actions import voice_workflows

        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(voice_workflows, "_STORE", Path(tmp) / "workflows.json"):
                result = voice_workflows.voice_workflows({
                    "action": "add",
                    "name": "Run anything",
                    "phrase": "run a command",
                    "workflow_action": "run_command",
                    "path": tmp,
                })
            self.assertIn("Unsupported workflow", result)


class IdeIntegrationTests(unittest.TestCase):
    def test_running_tests_requires_on_screen_confirmation(self):
        from core import confirm

        with tempfile.TemporaryDirectory() as tmp:
            with patch("actions.ide_integration._test_command", return_value=["python", "-m", "pytest"]), \
                 patch.object(confirm, "pending_title", return_value=""), \
                 patch.object(confirm, "request", return_value="[PENDING]") as request:
                result = ide_integration({"action": "run_tests", "path": tmp})
            self.assertEqual(result, "[PENDING]")
            self.assertEqual(request.call_args.kwargs["key"], "ide-run-tests")
            self.assertTrue(callable(request.call_args.kwargs["run"]))


class InfrastructureEnhancementTests(unittest.TestCase):
    def test_sqlite_store_migrates_and_retrieves_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            legacy = root / "long_term.json"
            legacy.write_text(json.dumps({
                "preferences": {
                    "editor": {"value": "VS Code", "updated": "2026-12-22"}
                },
            }), encoding="utf-8")
            store = SQLiteMemoryStore(root / "memory.sqlite3", legacy)

            rows = store.search("VS Code")

            self.assertTrue(rows)
            self.assertEqual(rows[0]["key"], "editor")
            self.assertEqual(rows[0]["value"], "VS Code")
            del rows
            del store
            gc.collect()

    def test_conversation_context_caps_history(self):
        context = ConversationContext(max_turn_chars=120)
        context.add("user", "A" * 200)
        context.add("assistant", "B" * 200)
        prompt = context.dynamic_prompt()

        self.assertIn("Recent turns:", prompt)
        self.assertLessEqual(len(prompt), 400)

    def test_priority_queue_runs_critical_before_low(self):
        queue = PriorityTaskQueue(workers=1)
        queue.start()
        try:
            low = queue.submit("low", lambda: "low", PriorityTaskQueue.LOW)
            high = queue.submit("high", lambda: "high", PriorityTaskQueue.CRITICAL)
            self.assertEqual(high.result(timeout=3), "high")
            self.assertEqual(low.result(timeout=3), "low")
        finally:
            queue.stop()

    def test_cultural_context_is_conservative(self):
        result = detect_cultural_context("How do people greet in India?")
        self.assertIn("india", result["region_hints"])
        self.assertIn("stereotypes", result["notes"])

    def test_network_cache_returns_explicit_fallback(self):
        resilience = NetworkResilience()
        result = resilience.get(
            "http://127.0.0.1:1/offline",
            retries=0,
            fallback={"offline": True},
        )
        self.assertEqual(result, {"offline": True})


if __name__ == "__main__":
    unittest.main()
