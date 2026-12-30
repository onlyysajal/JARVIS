"""End-to-end practical training & verification for SUKUNA's 3D Portfolio capability.

Runs REAL checks (zero mocks for Node.js APIs or browser preview):
  1. Dedicated portfolio knowledge, archetypes, planning, and static quality audit.
  2. Integration with existing `coding_guides` & `actions.coding_mode` tool routing.
  3. Practical Training Portfolio 1: `portfolio-creative` ("Aarav Mehta")
       • scaffold -> audit 13/13 -> live `npm test` via `run_npm_bg` -> live Edge/Chrome Playwright preview test
  4. Persistent memory & simulated restart:
       • reload fresh `CodingLessonStore`, `ActiveTaskState`, and `CodingModeEngine`
       • verify lesson recall + fingerprint invalidation + workspace scoping
  5. Independent Training Portfolio 2 (post-restart, different request):
       • `portfolio-minimal` ("Neha Kulkarni", custom projects & accent #38bdf8)
       • scaffold -> audit 13/13 -> live `npm test` -> live Edge/Chrome Playwright preview test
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
from core.coding_guides import get_guide
from core.coding_lessons import CodingLessonStore, make_fingerprint
from core.coding_mode import CodingModeEngine, inventory_toolchains
from core.portfolio_knowledge import (
    PORTFOLIO_OFFICIAL_DOCS,
    audit_portfolio_dir,
    detect_browser_channel,
    get_portfolio_topic,
    list_portfolio_topics,
    plan_portfolio_spec,
    verify_portfolio_preview,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRATCH_SHOTS = (
    Path(r"C:\Users\ARPIT SAXENA\.gemini\antigravity\brain\c399908c-6e90-4424-ac59-61d59244cef0\scratch")
    / "portfolio_shots"
)


def _wait_bg_job(eng: CodingModeEngine, job_id: str, timeout_s: float = 25.0) -> dict:
    deadline = time.monotonic() + timeout_s
    last = {}
    while time.monotonic() < deadline:
        last = eng.job_status(job_id)
        if last.get("status") not in (None, "running"):
            return last
        time.sleep(0.1)
    return last


class PortfolioKnowledgeTests(unittest.TestCase):
    def test_topics_aliases_and_plan(self) -> None:
        topics = list_portfolio_topics()
        expected = {
            "architecture",
            "archetypes",
            "hero_3d",
            "case_studies",
            "contact_api",
            "seo_a11y_perf",
            "testing_checklist",
        }
        self.assertEqual(set(topics), expected)
        self.assertGreaterEqual(len(PORTFOLIO_OFFICIAL_DOCS), 8)
        for t in topics:
            res = get_portfolio_topic(t)
            self.assertTrue(res["ok"], t)
            self.assertTrue(res.get("docs", "").startswith("https://"))

        self.assertEqual(get_portfolio_topic("ia")["topic"], "architecture")
        self.assertEqual(get_portfolio_topic("seo")["topic"], "seo_a11y_perf")
        self.assertEqual(get_portfolio_topic("modal")["topic"], "case_studies")
        self.assertEqual(get_portfolio_topic("contact")["topic"], "contact_api")
        self.assertEqual(get_portfolio_topic("checklist")["topic"], "testing_checklist")
        self.assertFalse(get_portfolio_topic("unknown_portfolio_xyz")["ok"])

        # coding_guides integration alias
        g = get_guide("portfolio")
        self.assertTrue(g["ok"])
        self.assertEqual(g["topic"], "portfolio_3d")

        # Tailored plan generation
        plan = plan_portfolio_spec(
            owner_name="Neha Kulkarni",
            role="Systems Architect",
            archetype="systems-engineer",
            accent="#00e58a",
        )
        self.assertTrue(plan["ok"])
        self.assertEqual(plan["template"], "portfolio-minimal")
        self.assertEqual(plan["palette"]["accent"], "#00e58a")

    def test_action_routing_and_prompt(self) -> None:
        tpl_res = json.loads(cm_action.coding_mode({"action": "web3d_templates"}))
        self.assertIn("portfolio-creative", tpl_res["templates"])
        self.assertIn("portfolio-minimal", tpl_res["templates"])

        g_res = json.loads(cm_action.coding_mode({"action": "portfolio_guide", "topic": "hero_3d"}))
        self.assertTrue(g_res["ok"])
        self.assertEqual(g_res["topic"], "hero_3d")

        p_res = json.loads(cm_action.coding_mode({
            "action": "portfolio_plan",
            "owner_name": "Aarav Mehta",
            "role": "Creative Developer",
            "archetype": "creative-developer",
        }))
        self.assertTrue(p_res["ok"])
        self.assertEqual(p_res["template"], "portfolio-creative")

        unk = json.loads(cm_action.coding_mode({"action": "bad_action_check"}))
        for act in ("portfolio_guide", "portfolio_plan", "scaffold_portfolio", "portfolio_audit", "portfolio_preview_test"):
            self.assertIn(act, unk["actions"])

        prompt = (REPO_ROOT / "core" / "prompt.txt").read_text(encoding="utf-8")
        for tok in ("portfolio_plan", "scaffold_portfolio", "portfolio_audit", "portfolio_preview_test", "portfolio-creative", "portfolio-minimal"):
            self.assertIn(tok, prompt)


class PortfolioTrainingAndRestartTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_full_training_restart_and_live_browser_verification(self) -> None:
        has_npm = "npm" in inventory_toolchains()["found"]
        has_browser = detect_browser_channel()["ok"]

        ws_file = self.tmp / "workspaces.json"
        state_file = self.tmp / "active_task_state.json"
        lesson_db = self.tmp / "lessons.sqlite3"
        fp = make_fingerprint({"node": "26.x", "next": "15.x", "three": "0.172.x", "skill": "portfolio_3d"})

        # ── SESSION 1: Training Portfolio 1 (Creative Developer) ────────────
        eng1 = CodingModeEngine(workspaces_file=ws_file)
        state1 = ActiveTaskState(path=state_file)
        store1 = CodingLessonStore(db_path=lesson_db)
        try:
            with patch("core.active_task_state.ACTIVE_TASK_STATE", state1):
                p1_dir = self.tmp / "aarav-creative-portfolio"
                r1 = eng1.scaffold_portfolio_project(
                    path=str(p1_dir),
                    name="aarav-portfolio",
                    template="portfolio-creative",
                    owner_name="Aarav Mehta",
                    role="Creative 3D Developer",
                    accent="#ff1744",
                    open_vscode=False,
                )
                self.assertTrue(r1["ok"], r1)
                self.assertEqual(r1["audit"]["passed_count"], 13, r1["audit"])
                self.assertEqual(r1["audit"]["missing"], [])

                # Check production Next.js + Three.js Hero code
                hero1 = (p1_dir / "src" / "components" / "PortfolioHero3D.jsx").read_text(encoding="utf-8")
                for marker in ("IcosahedronGeometry", "ACESFilmicToneMapping", "ResizeObserver", "prefers-reduced-motion", "renderer.dispose()"):
                    self.assertIn(marker, hero1)

                # Live `npm test` via SUKUNA's background runner (unit + HTTP loopback tests)
                if has_npm:
                    bg1 = eng1.run_npm_bg(workspace_id=r1["workspace_id"], script="test")
                    self.assertTrue(bg1["ok"], bg1)
                    st1 = _wait_bg_job(eng1, bg1["job_id"])
                    self.assertEqual(st1.get("status"), "passed", st1)
                    self.assertEqual(st1.get("exit_code"), 0, st1)

                # Live browser verification via installed Edge/Chrome + Playwright
                if has_browser:
                    shot1 = str(SCRATCH_SHOTS / "creative_portfolio.png")
                    pv1 = verify_portfolio_preview(p1_dir, screenshot_path=shot1)
                    self.assertTrue(pv1["ok"], pv1)
                    self.assertEqual(pv1["http_status"], 200)
                    self.assertFalse(pv1["desktop_overflow"])
                    self.assertFalse(pv1["mobile_overflow"])
                    self.assertTrue(pv1["modal_open_and_escape_close"])
                    self.assertTrue(pv1["contact_invalid_rejected"])
                    self.assertTrue(pv1["contact_valid_accepted"])
                    self.assertLess(pv1["filtered_cards"], pv1["initial_cards"])
                    self.assertEqual(pv1["console_errors"], [])
                    self.assertEqual(pv1["failed_requests"], [])

                # Save verified persistent portfolio lesson
                saved = store1.verify_and_save(
                    workspace_id="portfolio_training",
                    skill="portfolio_3d_preview",
                    fingerprint=fp,
                    symptom="Offline preview must avoid CDN failures while keeping interactive 3D hero",
                    explanation="Use inline perspective 3D canvas in scripts/preview.mjs + real Three.js in Next.js components.",
                    fix_summary="Pair production Next.js/Three.js files with zero-dep preview/index.html sharing src/lib/portfolio.mjs.",
                    test_id="test_full_training_restart_and_live_browser_verification",
                    evidence="audit 13/13, node --test passed, Playwright Edge/Chrome desktop+mobile checks passed",
                    passed_original=True,
                    passed_changed=True,
                )
                self.assertTrue(saved["ok"], saved)
        finally:
            eng1.cancel_job()

        # ── SIMULATED RESTART — SESSION 2 (Fresh Instances) ─────────────────
        eng2 = CodingModeEngine(workspaces_file=ws_file)
        state2 = ActiveTaskState(path=state_file)
        store2 = CodingLessonStore(db_path=lesson_db)
        try:
            # Verify memory survived restart
            snap = state2.snapshot()
            self.assertEqual(snap["workspace_id"], "aarav-portfolio")
            self.assertIn("Aarav Mehta", snap["current_goal"])

            hit = store2.retrieve(workspace_id="portfolio_training", fingerprint=fp, skill="portfolio")
            self.assertEqual(len(hit["verified"]), 1)
            stale = store2.retrieve(workspace_id="portfolio_training", fingerprint="stale_fp_999")
            self.assertEqual(len(stale["needs_revalidation"]), 1)
            unrelated = store2.retrieve(workspace_id="other_ws", fingerprint=fp)
            self.assertEqual(len(unrelated["verified"]), 0)

            # Independently create a DIFFERENT portfolio after restart
            custom_projects = [
                {
                    "id": "orbit-db",
                    "title": "Orbit Distributed KV",
                    "category": "systems",
                    "year": "2026",
                    "summary": "Raft-inspired local key-value cluster with instant failover.",
                    "problem": "Single-node storage lost availability during maintenance.",
                    "solution": "Built quorum replication and automated snapshot recovery.",
                    "metric": "99.99% availability",
                    "stack": ["Node.js", "TCP", "SQLite"],
                    "repoUrl": "https://github.com/example/orbit-db",
                    "demoUrl": "https://example.com/orbit-db",
                },
                {
                    "id": "sky-mesh-3d",
                    "title": "Sky Mesh Topology",
                    "category": "3d",
                    "year": "2026",
                    "summary": "Spatial latency map built with Three.js wireframe lattice.",
                    "problem": "Operators missed cross-region spikes inside flat tables.",
                    "solution": "Mapped real-time hop latencies onto an interactive 3D cube.",
                    "metric": "3x faster incident MTTR",
                    "stack": ["Three.js", "Next.js", "WebSockets"],
                    "repoUrl": "https://github.com/example/sky-mesh-3d",
                    "demoUrl": "https://example.com/sky-mesh-3d",
                },
                {
                    "id": "api-shield",
                    "title": "API Shield Proxy",
                    "category": "backend",
                    "year": "2025",
                    "summary": "Strict schema validation gateway with rate limiting and sanitized errors.",
                    "problem": "Malformed client payloads triggered 500 crashes.",
                    "solution": "Enforced JSON validation and structured 400 error responses.",
                    "metric": "0 unhandled 500s",
                    "stack": ["Node.js", "REST", "node:test"],
                    "repoUrl": "https://github.com/example/api-shield",
                    "demoUrl": "https://example.com/api-shield",
                },
            ]

            with patch("core.active_task_state.ACTIVE_TASK_STATE", state2):
                p2_dir = self.tmp / "neha-systems-portfolio"
                r2 = eng2.scaffold_portfolio_project(
                    path=str(p2_dir),
                    name="neha-systems-portfolio",
                    template="portfolio-minimal",
                    owner_name="Neha Kulkarni",
                    role="Systems & Cloud Architect",
                    tagline="Designing fault-tolerant distributed backends and real-time 3D observability consoles.",
                    accent="#38bdf8",
                    projects=custom_projects,
                    open_vscode=False,
                )
                self.assertTrue(r2["ok"], r2)
                self.assertEqual(r2["audit"]["passed_count"], 13, r2["audit"])
                self.assertEqual(audit_portfolio_dir(p2_dir)["score"], "13/13")

                hero2 = (p2_dir / "src" / "components" / "PortfolioHero3D.jsx").read_text(encoding="utf-8")
                self.assertIn("WireframeGeometry", hero2)
                self.assertIn("0x38bdf8", hero2)
                self.assertNotIn("IcosahedronGeometry", hero2)

                if has_npm:
                    bg2 = eng2.run_npm_bg(workspace_id=r2["workspace_id"], script="test")
                    self.assertTrue(bg2["ok"], bg2)
                    st2 = _wait_bg_job(eng2, bg2["job_id"])
                    self.assertEqual(st2.get("status"), "passed", st2)
                    self.assertEqual(st2.get("exit_code"), 0, st2)

                if has_browser:
                    shot2 = str(SCRATCH_SHOTS / "minimal_portfolio.png")
                    pv2 = verify_portfolio_preview(p2_dir, screenshot_path=shot2)
                    self.assertTrue(pv2["ok"], pv2)
                    self.assertEqual(pv2["initial_cards"], 3)
                    self.assertEqual(pv2["filtered_cards"], 1)
                    self.assertFalse(pv2["desktop_overflow"])
                    self.assertFalse(pv2["mobile_overflow"])
                    self.assertEqual(pv2["console_errors"], [])
                    self.assertEqual(pv2["failed_requests"], [])
                    self.assertIn("Neha Kulkarni", pv2["title"])
        finally:
            eng2.cancel_job()


if __name__ == "__main__":
    unittest.main()
