"""Automated verification for SUKUNA's 3D Website Development Upgrade.

Covers:
  - Dedicated 3D web knowledge module (`core.web3d_knowledge`)
  - Action routing (`actions.coding_mode`) for web3d_templates/guide/diagnose/compat
  - Practical training projects scaffolded via CodingModeEngine:
      1. nextjs-threejs-node (Interactive 3D Product Viewer) + live `npm test`
      2. studio-showcase (Kinetic 3D Hero Landing Page) + live `npm test`
      3. r3f-nextjs (React 19 + R3F v9 + drei v10) + compat check + live `npm test`
  - Fresh-session persistence for CodingLessonStore & ActiveTaskState
  - Prompt guidance presence check
"""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from actions import coding_mode as cm_action
from core.active_task_state import ActiveTaskState
from core.coding_lessons import CodingLessonStore, make_fingerprint
from core.coding_mode import CodingModeEngine, inventory_toolchains
from core.web3d_knowledge import (
    OFFICIAL_DOCS,
    check_r3f_compat,
    diagnose_3d_symptom,
    get_web3d_topic,
    list_web3d_topics,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _wait_bg_job(eng: CodingModeEngine, job_id: str, timeout_s: float = 20.0) -> dict:
    deadline = time.monotonic() + timeout_s
    last = {}
    while time.monotonic() < deadline:
        last = eng.job_status(job_id)
        if last.get("status") not in (None, "running"):
            return last
        time.sleep(0.1)
    return last


class Web3DKnowledgeTests(unittest.TestCase):
    def test_all_topics_and_official_docs(self) -> None:
        topics = list_web3d_topics()
        expected = {
            "visual_design",
            "camera",
            "lighting",
            "materials",
            "interaction",
            "r3f_nextjs",
            "performance",
            "debugging",
        }
        self.assertEqual(set(topics), expected)
        for t in topics:
            res = get_web3d_topic(t)
            self.assertTrue(res["ok"], f"Failed to load topic {t}")
            self.assertTrue(res.get("docs", "").startswith("https://"))

        overview = get_web3d_topic("")
        self.assertTrue(overview["ok"])
        self.assertEqual(set(overview["topics"]), expected)
        self.assertGreaterEqual(len(OFFICIAL_DOCS), 10)

    def test_topic_aliases_and_unknown(self) -> None:
        self.assertEqual(get_web3d_topic("ui")["topic"], "visual_design")
        self.assertEqual(get_web3d_topic("orbit")["topic"], "camera")
        self.assertEqual(get_web3d_topic("shadow")["topic"], "lighting")
        self.assertEqual(get_web3d_topic("gltf")["topic"], "materials")
        self.assertEqual(get_web3d_topic("raycast")["topic"], "interaction")
        self.assertEqual(get_web3d_topic("hydration")["topic"], "r3f_nextjs")
        self.assertEqual(get_web3d_topic("fps")["topic"], "performance")
        self.assertEqual(get_web3d_topic("blank")["topic"], "debugging")

        bad = get_web3d_topic("nonexistent_topic_xyz")
        self.assertFalse(bad["ok"])
        self.assertIn("available", bad)

    def test_diagnose_symptoms(self) -> None:
        cases = [
            ("blank canvas showing nothing", "debugging"),
            ("3d model looks stretched on resize", "camera"),
            ("hydration mismatch window is not defined", "r3f_nextjs"),
            ("duplicate canvas leak and slow fps", "performance"),
            ("raycast click picking is offset", "interaction"),
            ("React 19 peer dep conflict with r3f", "r3f_nextjs"),
        ]
        for symptom, exp_topic in cases:
            res = diagnose_3d_symptom(symptom)
            self.assertTrue(res["ok"], symptom)
            self.assertTrue(res["matched"], symptom)
            topics = [d["topic"] for d in res["diagnosis"]]
            self.assertIn(exp_topic, topics, f"{symptom} -> {topics}")

        self.assertFalse(diagnose_3d_symptom("")["ok"])
        unmatched = diagnose_3d_symptom("completely unrelated weather warning")
        self.assertTrue(unmatched["ok"])
        self.assertFalse(unmatched["matched"])
        self.assertTrue(unmatched["fallback_checklist"])

    def test_r3f_compat_matrix(self) -> None:
        bad19 = check_r3f_compat("19.0.0", "8.17.10", "9.114.0")
        self.assertFalse(bad19["compatible"])
        self.assertTrue(any("v9+" in i for i in bad19["issues"]))

        ok19 = check_r3f_compat("^19.0.0", "^9.0.0", "^10.0.0")
        self.assertTrue(ok19["compatible"])
        self.assertEqual(ok19["issues"], [])

        ok18 = check_r3f_compat("^18.3.1", "^8.17.10", "^9.114.0")
        self.assertTrue(ok18["compatible"])

        bad18 = check_r3f_compat("18.3.1", "9.0.0", "10.0.0")
        self.assertFalse(bad18["compatible"])

        self.assertFalse(check_r3f_compat("abc", "xyz")["ok"])


class Web3DActionAndScaffoldTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.eng = CodingModeEngine(workspaces_file=self.tmp / "workspaces.json")
        self.fake_state = ActiveTaskState(path=self.tmp / "active_task_state.json")

    def tearDown(self) -> None:
        self.eng.cancel_job()
        self._tmp.cleanup()

    def test_action_tool_routes_web3d_actions(self) -> None:
        tpl_res = json.loads(cm_action.coding_mode({"action": "web3d_templates"}))
        self.assertTrue(tpl_res["ok"])
        self.assertEqual(
            set(tpl_res["templates"].keys()),
            {
                "nextjs-threejs-node",
                "studio-showcase",
                "r3f-nextjs",
                "portfolio-creative",
                "portfolio-minimal",
            },
        )

        guide_res = json.loads(cm_action.coding_mode({"action": "web3d_guide", "topic": "lighting"}))
        self.assertTrue(guide_res["ok"])
        self.assertEqual(guide_res["topic"], "lighting")

        diag_res = json.loads(cm_action.coding_mode({"action": "web3d_diagnose", "symptom": "blank canvas"}))
        self.assertTrue(diag_res["ok"])
        self.assertTrue(diag_res["matched"])

        compat_res = json.loads(cm_action.coding_mode({
            "action": "web3d_compat",
            "react_version": "19",
            "r3f_version": "8",
        }))
        self.assertFalse(compat_res["compatible"])

        unknown_res = json.loads(cm_action.coding_mode({"action": "no_such_action"}))
        self.assertFalse(unknown_res["ok"])
        for name in ("scaffold_web_project", "web3d_templates", "web3d_guide", "web3d_diagnose", "web3d_compat"):
            self.assertIn(name, unknown_res["actions"])

    def test_training_projects_and_live_npm_tests(self) -> None:
        has_npm = "npm" in inventory_toolchains()["found"]
        with patch("core.active_task_state.ACTIVE_TASK_STATE", self.fake_state):
            # Training Project 1: Interactive 3D Product Viewer
            p1_dir = self.tmp / "proj-product-viewer"
            r1 = self.eng.scaffold_web_project(
                path=str(p1_dir),
                name="product-viewer-demo",
                template="nextjs-threejs-node",
                open_vscode=False,
            )
            self.assertTrue(r1["ok"], r1)
            viewer = (p1_dir / "src" / "components" / "ProductViewer.jsx").read_text(encoding="utf-8")
            for marker in (
                "ACESFilmicToneMapping",
                "HemisphereLight",
                "DirectionalLight",
                "MeshPhysicalMaterial",
                "Raycaster",
                "prefers-reduced-motion",
                "Math.exp(-5 * dt)",
                "renderer.dispose()",
                "devicePixelRatio || 1, 1.5",
            ):
                self.assertIn(marker, viewer)

            # Training Project 2: Independent different request — Kinetic Studio Showcase
            p2_dir = self.tmp / "proj-studio-showcase"
            r2 = self.eng.scaffold_web_project(
                path=str(p2_dir),
                name="kinetic-showcase-demo",
                template="studio-showcase",
                open_vscode=False,
            )
            self.assertTrue(r2["ok"], r2)
            hero = (p2_dir / "src" / "components" / "KineticHero.jsx").read_text(encoding="utf-8")
            for marker in (
                "TorusKnotGeometry",
                "PointsMaterial",
                "window.scrollY",
                "ACESFilmicToneMapping",
                "prefers-reduced-motion",
                "renderer.dispose()",
            ):
                self.assertIn(marker, hero)
            self.assertTrue((p2_dir / "src" / "app" / "api" / "showcase" / "route.js").is_file())

            # Training Project 3: React 19 + R3F v9 + drei v10 starter
            p3_dir = self.tmp / "proj-r3f-nextjs"
            r3 = self.eng.scaffold_web_project(
                path=str(p3_dir),
                name="r3f-starter-demo",
                template="r3f-nextjs",
                open_vscode=False,
            )
            self.assertTrue(r3["ok"], r3)
            pkg3 = json.loads((p3_dir / "package.json").read_text(encoding="utf-8"))
            deps3 = pkg3["dependencies"]
            compat3 = check_r3f_compat(deps3["react"], deps3["@react-three/fiber"], deps3["@react-three/drei"])
            self.assertTrue(compat3["compatible"], compat3)
            r3f_src = (p3_dir / "src" / "components" / "R3FScene.jsx").read_text(encoding="utf-8")
            for marker in ("useFrame", "OrbitControls", "dpr={[1, 1.5]}", "Math.min(delta, 0.05)"):
                self.assertIn(marker, r3f_src)

            # Invalid template refused cleanly
            bad_tpl = self.eng.scaffold_web_project(
                path=str(self.tmp / "bad"),
                template="unknown-tpl",
                open_vscode=False,
            )
            self.assertFalse(bad_tpl["ok"])

            # Live Node.js test execution via SUKUNA's non-blocking npm background runner
            if not has_npm:
                self.skipTest("npm not installed on this machine")

            for res in (r1, r2, r3):
                bg = self.eng.run_npm_bg(workspace_id=res["workspace_id"], script="test")
                self.assertTrue(bg["ok"], bg)
                st = _wait_bg_job(self.eng, bg["job_id"], timeout_s=25.0)
                self.assertEqual(st.get("status"), "passed", f"{res['template']} failed: {st}")
                self.assertEqual(st.get("exit_code"), 0, st)

    def test_fresh_session_persistence_and_scoping(self) -> None:
        db = self.tmp / "lessons.sqlite3"
        fp = make_fingerprint({"node": "26.x", "next": "15.x", "three": "0.172.x"})
        store1 = CodingLessonStore(db_path=db)
        saved = store1.verify_and_save(
            workspace_id="web3d_training",
            skill="r3f_react19_compat",
            fingerprint=fp,
            symptom="Peer dependency conflict with React 19 and R3F v8",
            explanation="React 19 requires @react-three/fiber v9+ and @react-three/drei v10+.",
            fix_summary="Upgrade to @react-three/fiber@^9 and @react-three/drei@^10.",
            test_id="test_training_projects_and_live_npm_tests",
            evidence="check_r3f_compat passed and node --test exited 0",
            passed_original=True,
            passed_changed=True,
        )
        self.assertTrue(saved["ok"], saved)

        # Simulate restart / fresh session
        store2 = CodingLessonStore(db_path=db)
        hit = store2.retrieve(workspace_id="web3d_training", fingerprint=fp, skill="r3f")
        self.assertEqual(len(hit["verified"]), 1)
        self.assertEqual(len(hit["needs_revalidation"]), 0)

        stale = store2.retrieve(workspace_id="web3d_training", fingerprint="different_fp_000")
        self.assertEqual(len(stale["verified"]), 0)
        self.assertEqual(len(stale["needs_revalidation"]), 1)

        other = store2.retrieve(workspace_id="unrelated_project", fingerprint=fp)
        self.assertEqual(len(other["verified"]), 0)

        # ActiveTaskState reload persistence
        state_file = self.tmp / "task_state.json"
        s1 = ActiveTaskState(path=state_file)
        s1.update(
            workspace_id="kinetic_showcase_demo",
            project_root=str(self.tmp / "proj-studio-showcase"),
            current_goal="Build studio-showcase 3D site",
            last_action="npm.test",
            last_status="passed (exit 0)",
            next_step="Run npm run build or preview in browser",
            file_touched="src/components/KineticHero.jsx",
        )
        s2 = ActiveTaskState(path=state_file)
        snap = s2.snapshot()
        self.assertEqual(snap["workspace_id"], "kinetic_showcase_demo")
        self.assertEqual(snap["last_status"], "passed (exit 0)")
        self.assertIn("src/components/KineticHero.jsx", snap["recent_files"])

    def test_prompt_references_web3d_capabilities(self) -> None:
        prompt = (REPO_ROOT / "core" / "prompt.txt").read_text(encoding="utf-8")
        for token in (
            "nextjs-threejs-node",
            "studio-showcase",
            "r3f-nextjs",
            "web3d_guide",
            "web3d_diagnose",
            "web3d_compat",
            "scaffold_web_project",
            "run_npm_bg",
        ):
            self.assertIn(token, prompt)


if __name__ == "__main__":
    unittest.main()
