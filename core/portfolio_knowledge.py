"""Dedicated 3D Portfolio Website Development Module for SUKUNA.

Provides:
  • Retrievable knowledge covering portfolio IA, visual hierarchy, hero 3D scenes,
    interactive case studies, validated Node.js contact/portfolio APIs, SEO,
    accessibility, responsiveness, performance (low-RAM safe), and test checklists.
  • Official documentation links for Next.js, Three.js, React, Node.js, MDN.
  • `plan_portfolio_spec(...)` to design tailored portfolios per user/role/archetype.
  • `audit_portfolio_dir(...)` to inspect a portfolio directory and return concrete checks.
  • `verify_portfolio_preview(...)` to launch a zero-dep Node loopback preview (if
    `scripts/preview.mjs` exists) and inspect it live in installed Edge/Chrome via
    Playwright — zero extra browser downloads!
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import time
from pathlib import Path
from typing import Any

PORTFOLIO_TOPICS: dict[str, dict[str, Any]] = {
    "architecture": {
        "title": "3D Portfolio Information Architecture",
        "section_rhythm": [
            "1. Sticky semantic header (`<header>/<nav>`) with owner brand, 3-4 anchor links, and primary CTA.",
            "2. Above-the-fold Hero combining crisp value proposition, role badge, primary/secondary CTAs, and live 3D centerpiece.",
            "3. Selected Work / Case Studies with category filters and expandable detail modal/drawer.",
            "4. About & Capabilities (skills grouped by discipline, clear impact metrics, concise bio).",
            "5. Experience / Process Timeline showing chronological progression or workflow steps.",
            "6. Contact section with validated form (`POST /api/contact`), honeypot spam guard, and direct links.",
            "7. Minimal footer with availability note, social links, and copyright.",
        ],
        "docs": "https://nextjs.org/docs/app",
    },
    "archetypes": {
        "title": "Portfolio Archetypes & Design Tokens",
        "profiles": {
            "creative-developer": {
                "template": "portfolio-creative",
                "palette": {"bg": "#060306", "surface": "#12070c", "accent": "#ff1744", "text": "#f5e8ec", "muted": "#b79aa4"},
                "hero_3d": "Sculpted crystalline torus/icosahedron surrounded by orbital rings and subtle particles.",
                "best_for": "Creative coders, frontend/WebGL engineers, interactive designers.",
            },
            "systems-engineer": {
                "template": "portfolio-minimal",
                "palette": {"bg": "#091017", "surface": "#101b26", "accent": "#38bdf8", "text": "#e8f1f8", "muted": "#92a7ba"},
                "hero_3d": "Precision architectural wireframe lattice with orbiting telemetry nodes.",
                "best_for": "Full-stack, backend, cloud, DevOps, AI/ML, and software architects.",
            },
            "ui-ux-designer": {
                "template": "portfolio-creative",
                "palette": {"bg": "#0a0810", "surface": "#161121", "accent": "#a78bfa", "text": "#f2effa", "muted": "#aba2c4"},
                "hero_3d": "Floating layered glass planes demonstrating spatial depth and motion hierarchy.",
                "best_for": "Product designers, design engineers, motion & brand directors.",
            },
            "3d-artist": {
                "template": "portfolio-creative",
                "palette": {"bg": "#070709", "surface": "#131319", "accent": "#f59e0b", "text": "#f4f4f6", "muted": "#a1a1aa"},
                "hero_3d": "Lit PBR showcase turntable with rim lighting and interactive angle presets.",
                "best_for": "Technical artists, game developers, shader & Blender specialists.",
            },
        },
        "docs": "https://threejs.org/manual/pages/materials.html",
    },
    "hero_3d": {
        "title": "Hero 3D Scene & Low-RAM Optimization",
        "principles": [
            "FOV 40-48 deg with sane near/far planes (`0.1..100`) prevents wide-angle distortion and Z-fighting.",
            "ACESFilmic tone mapping + 3-point lighting (Hemisphere bounce, Key directional, Rim backlight).",
            "Cap DPR to `Math.min(window.devicePixelRatio || 1, 1.5)` so integrated GPUs stay smooth.",
            "Use subtle pointer parallax + scroll-linked camera damping (`1 - Math.exp(-lambda * dt)`) instead of aggressive spin.",
            "Honor `prefers-reduced-motion: reduce` by freezing continuous rotation.",
            "Always provide procedural geometry fallback (zero broken external `.glb` URLs) and a clean non-WebGL fallback message.",
            "Dispose geometries, materials, listeners, `ResizeObserver`, and `renderer.dispose()` on unmount.",
        ],
        "docs": "https://threejs.org/manual/pages/cleanup.html",
    },
    "case_studies": {
        "title": "Interactive Case Studies & Filtering",
        "principles": [
            "Every project card states title, category, year, crisp summary, tech tags, and measurable impact metric.",
            "Category filter buttons update `aria-pressed` and filter synchronously with zero layout thrash.",
            "Clicking a project opens an accessible detail dialog (`role='dialog'`, `aria-modal='true'`) displaying problem, solution, stack, impact, and links.",
            "Support Escape key to close the dialog and return focus cleanly to the triggering card button.",
        ],
        "docs": "https://developer.mozilla.org/en-US/docs/Web/Accessibility/ARIA/Roles/dialog_role",
    },
    "contact_api": {
        "title": "Validated Node.js Portfolio & Contact APIs",
        "principles": [
            "`GET /api/portfolio` returns owner profile, metrics, projects (`?category=...` filter), skills, and timeline.",
            "`POST /api/contact` validates `name` (2-80 chars), `email` (RFC-ish regex), `message` (10-2000 chars), and rejects non-empty honeypot (`website`).",
            "Return `400` with structured `errors` map on bad input, `201` with confirmation ID on valid submission, and sanitized `500` on unexpected errors.",
            "Never echo stack traces, filesystem paths, API keys, or raw HTML back in API responses.",
        ],
        "docs": "https://nextjs.org/docs/app/getting-started/route-handlers",
    },
    "seo_a11y_perf": {
        "title": "SEO, Accessibility & Responsive Quality Bar",
        "principles": [
            "Provide Next.js `metadata` (title, description, OpenGraph tags) and a proper `<html lang='en'>`.",
            "Include a keyboard skip-to-content link, visible `:focus-visible` outlines, and WCAG AA contrast (>=4.5:1 body text).",
            "Maintain zero horizontal overflow across mobile `390x844`, tablet `768x1024`, and desktop `1280x720+`.",
            "Use fluid typography (`clamp(...)`), CSS Grid auto-fit cards, and single-column hero stacking on narrow screens.",
            "Keep client bundle lean: prefer direct Three.js in a small `'use client'` module when R3F overhead is unnecessary.",
        ],
        "docs": "https://nextjs.org/docs/app/getting-started/metadata-and-og-images",
    },
    "testing_checklist": {
        "title": "End-to-End Portfolio Verification Checklist",
        "checks": [
            "1. Node unit/API tests (`node --test`): GET /api/portfolio, category filter, 404/400 handling, POST /api/contact valid + invalid + honeypot.",
            "2. Static audit: SEO metadata, semantic landmarks, reduced motion, DPR cap, WebGL disposal, contact validation.",
            "3. Live browser preview (installed Edge/Chrome via Playwright): zero console errors, zero failed network requests.",
            "4. Responsive check: zero horizontal overflow at `1280x720` and `390x844`.",
            "5. Interaction check: filter projects by category, open/close case-study dialog with Escape, submit invalid + valid contact form.",
            "6. Clean shutdown: stop owned preview server process and close browser context cleanly.",
        ],
        "docs": "https://nodejs.org/api/test.html",
    },
}

PORTFOLIO_OFFICIAL_DOCS: dict[str, str] = {
    "nextjs_app": "https://nextjs.org/docs/app",
    "nextjs_metadata": "https://nextjs.org/docs/app/getting-started/metadata-and-og-images",
    "nextjs_routes": "https://nextjs.org/docs/app/getting-started/route-handlers",
    "threejs_responsive": "https://threejs.org/manual/pages/responsive.html",
    "threejs_lights": "https://threejs.org/manual/pages/lights.html",
    "threejs_cleanup": "https://threejs.org/manual/pages/cleanup.html",
    "mdn_reduced_motion": "https://developer.mozilla.org/en-US/docs/Web/CSS/@media/prefers-reduced-motion",
    "mdn_aria_dialog": "https://developer.mozilla.org/en-US/docs/Web/Accessibility/ARIA/Roles/dialog_role",
    "nodejs_test": "https://nodejs.org/api/test.html",
}

_TOPIC_ALIASES: dict[str, str] = {
    "ia": "architecture",
    "structure": "architecture",
    "layout": "architecture",
    "archetype": "archetypes",
    "styles": "archetypes",
    "themes": "archetypes",
    "3d": "hero_3d",
    "hero": "hero_3d",
    "scene": "hero_3d",
    "projects": "case_studies",
    "work": "case_studies",
    "filter": "case_studies",
    "modal": "case_studies",
    "contact": "contact_api",
    "api": "contact_api",
    "form": "contact_api",
    "seo": "seo_a11y_perf",
    "a11y": "seo_a11y_perf",
    "accessibility": "seo_a11y_perf",
    "perf": "seo_a11y_perf",
    "responsive": "seo_a11y_perf",
    "test": "testing_checklist",
    "testing": "testing_checklist",
    "checklist": "testing_checklist",
}


def list_portfolio_topics() -> list[str]:
    return sorted(PORTFOLIO_TOPICS.keys())


def get_portfolio_topic(topic: str = "") -> dict[str, Any]:
    key = str(topic or "").strip().lower()
    if not key:
        return {
            "ok": True,
            "topics": list_portfolio_topics(),
            "official_docs": PORTFOLIO_OFFICIAL_DOCS,
        }
    norm = _TOPIC_ALIASES.get(key, key)
    if norm not in PORTFOLIO_TOPICS:
        return {
            "ok": False,
            "error": f"Unknown portfolio topic '{topic}'.",
            "available": list_portfolio_topics(),
        }
    return {"ok": True, "topic": norm, **PORTFOLIO_TOPICS[norm]}


def plan_portfolio_spec(
    *,
    owner_name: str = "Developer",
    role: str = "Creative Full-Stack Developer",
    archetype: str = "creative-developer",
    accent: str = "",
    projects: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Generate a tailored architectural & visual plan for a 3D portfolio website."""
    profiles = PORTFOLIO_TOPICS["archetypes"]["profiles"]
    arch = str(archetype or "creative-developer").strip().lower()
    if arch not in profiles:
        arch = "creative-developer"
    prof = profiles[arch]
    palette = dict(prof["palette"])
    if accent and re.fullmatch(r"#[0-9a-fA-F]{6}", accent.strip()):
        palette["accent"] = accent.strip().lower()
    return {
        "ok": True,
        "owner_name": str(owner_name or "Developer").strip(),
        "role": str(role or "Creative Full-Stack Developer").strip(),
        "archetype": arch,
        "template": prof["template"],
        "palette": palette,
        "hero_3d": prof["hero_3d"],
        "sections": PORTFOLIO_TOPICS["architecture"]["section_rhythm"],
        "project_count": len(projects) if isinstance(projects, list) and projects else 4,
        "api_contracts": [
            "GET /api/portfolio?category=<all|frontend|3d|backend|systems>",
            "POST /api/contact { name, email, message, website(honeypot) }",
        ],
        "quality_gates": PORTFOLIO_TOPICS["testing_checklist"]["checks"],
    }


def _read_all_text(root: Path, globs: tuple[str, ...]) -> str:
    parts: list[str] = []
    for pat in globs:
        for p in root.rglob(pat):
            if "node_modules" in p.parts or ".next" in p.parts:
                continue
            try:
                parts.append(p.read_text(encoding="utf-8", errors="replace"))
            except Exception:
                continue
    return "\n".join(parts)


def audit_portfolio_dir(path: str | Path) -> dict[str, Any]:
    """Inspect a portfolio workspace directory against real quality gates."""
    root = Path(path).expanduser().resolve()
    if not root.is_dir():
        return {"ok": False, "error": f"Portfolio directory not found: {root}"}

    src_text = _read_all_text(root, ("*.js", "*.jsx", "*.ts", "*.tsx", "*.mjs", "*.css", "*.html"))
    checks: dict[str, bool] = {
        "has_package_json": (root / "package.json").is_file(),
        "has_seo_metadata": bool(re.search(r"export\s+const\s+metadata|<meta\s+name=['\"]description['\"]", src_text)),
        "has_semantic_landmarks": all(tag in src_text for tag in ("<header", "<main", "<footer")),
        "has_skip_link_or_aria": ("skip" in src_text.lower() or "aria-label" in src_text),
        "has_responsive_rules": "@media" in src_text and ("max-width" in src_text or "min-width" in src_text),
        "has_reduced_motion": "prefers-reduced-motion" in src_text,
        "has_dpr_cap": bool(re.search(r"devicePixelRatio\s*\|\|\s*1\s*,\s*(?:1\.5|2)", src_text)),
        "has_webgl_cleanup": "dispose()" in src_text or "cancelAnimationFrame" in src_text,
        "has_webgl_fallback": "webgl" in src_text.lower() and ("unavailable" in src_text.lower() or "fallback" in src_text.lower()),
        "has_portfolio_api": (root / "src" / "app" / "api" / "portfolio" / "route.js").is_file()
        or (root / "src" / "lib" / "portfolio.mjs").is_file(),
        "has_contact_validation": (root / "src" / "app" / "api" / "contact" / "route.js").is_file()
        and ("email" in src_text.lower() and "400" in src_text),
        "has_tests": any(root.rglob("*.test.mjs")) or any(root.rglob("*.test.js")),
        "has_preview_server": (root / "scripts" / "preview.mjs").is_file() and (root / "preview" / "index.html").is_file(),
    }
    passed = sum(1 for v in checks.values() if v)
    total = len(checks)
    missing = [k for k, v in checks.items() if not v]
    return {
        "ok": True,
        "root": str(root),
        "score": f"{passed}/{total}",
        "passed_count": passed,
        "total_count": total,
        "checks": checks,
        "missing": missing,
    }


def detect_browser_channel() -> dict[str, Any]:
    """Detect already-installed Edge or Chrome for zero-download Playwright checks."""
    candidates = [
        ("msedge", Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")),
        ("msedge", Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe")),
        ("chrome", Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")),
        ("chrome", Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe")),
    ]
    for channel, exe in candidates:
        if exe.is_file():
            return {"ok": True, "channel": channel, "executable": str(exe)}
    return {"ok": False, "channel": None, "executable": None}


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def verify_portfolio_preview(
    path: str | Path,
    *,
    timeout_s: float = 25.0,
    screenshot_path: str | None = None,
) -> dict[str, Any]:
    """Serve `scripts/preview.mjs` on loopback and verify it live in Edge/Chrome via Playwright.

    Checks:
      • HTTP 200 load & zero console/page/network errors
      • Desktop (1280x720) & Mobile (390x844) zero horizontal overflow
      • Interactive category filter updates visible project cards
      • Opening & Escape-closing the case-study dialog works
      • Contact form rejects invalid input (shows error) and accepts valid input (201)
      • Clean shutdown of owned Node server and browser context
    """
    root = Path(path).expanduser().resolve()
    preview_script = root / "scripts" / "preview.mjs"
    if not preview_script.is_file():
        return {"ok": False, "status": "missing_preview_script", "error": f"Missing {preview_script}"}

    node_exe = shutil.which("node")
    if not node_exe:
        return {"ok": False, "status": "missing_prerequisite", "error": "node executable not found on PATH."}

    browser_info = detect_browser_channel()
    if not browser_info["ok"]:
        return {
            "ok": False,
            "status": "missing_browser",
            "error": "No installed Edge or Chrome found for zero-download Playwright verification.",
        }

    try:
        from playwright.sync_api import sync_playwright  # type: ignore
    except ImportError:
        return {"ok": False, "status": "missing_prerequisite", "error": "playwright Python package not installed."}

    port = _free_port()
    url = f"http://127.0.0.1:{port}/"
    env = dict(os.environ)
    env["PORT"] = str(port)
    proc = subprocess.Popen(
        [node_exe, str(preview_script)],
        cwd=str(root),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
    )

    console_errors: list[str] = []
    page_errors: list[str] = []
    failed_requests: list[str] = []
    try:
        # Wait until loopback server responds.
        import urllib.request
        deadline = time.monotonic() + min(10.0, timeout_s)
        ready = False
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                break
            try:
                with urllib.request.urlopen(url + "api/portfolio", timeout=1.0) as resp:
                    if resp.status == 200:
                        ready = True
                        break
            except Exception:
                time.sleep(0.15)
        if not ready:
            return {"ok": False, "status": "server_start_failed", "error": "Preview server did not start on loopback."}

        with sync_playwright() as p:
            browser = p.chromium.launch(
                channel=browser_info["channel"],
                headless=True,
                args=["--use-gl=angle", "--use-angle=swiftshader-webgl", "--enable-unsafe-swiftshader"],
            )
            try:
                page = browser.new_page(viewport={"width": 1280, "height": 720})
                page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: page_errors.append(str(e)))
                page.on("requestfailed", lambda r: failed_requests.append(f"{r.method} {r.url}: {r.failure}"))

                resp = page.goto(url, wait_until="domcontentloaded", timeout=int(timeout_s * 1000))
                http_status = resp.status if resp else 0
                page.wait_for_selector("[data-project-card]", timeout=10000)

                desktop_overflow = page.evaluate(
                    "document.documentElement.scrollWidth > document.documentElement.clientWidth + 1"
                )
                title = page.title()
                has_landmarks = page.evaluate(
                    "Boolean(document.querySelector('header') && document.querySelector('main') && document.querySelector('footer'))"
                )
                initial_cards = page.locator("[data-project-card]").count()
                hero_canvas_box = page.evaluate(
                    """() => {
                      const c = document.querySelector('#hero-canvas');
                      if (!c) return null;
                      const r = c.getBoundingClientRect();
                      return { w: Math.round(r.width), h: Math.round(r.height) };
                    }"""
                )

                # Capture the above-the-fold 3D Hero screenshot before scrolling interactions
                if screenshot_path:
                    Path(screenshot_path).parent.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=screenshot_path, full_page=False)

                # Test interactive category filter (click second filter button, then back to All)
                filters = page.locator("[data-filter]")
                filter_count = filters.count()
                filtered_cards = initial_cards
                if filter_count > 1:
                    filters.nth(1).click()
                    page.wait_for_timeout(120)
                    filtered_cards = page.locator("[data-project-card]").count()
                    filters.nth(0).click()
                    page.wait_for_timeout(120)

                # Test accessible case-study modal open + Escape close
                page.locator("[data-project-card]").first.click()
                modal_visible = page.locator("[role='dialog']").is_visible()
                page.keyboard.press("Escape")
                page.wait_for_timeout(120)
                modal_closed = not page.locator("[role='dialog']").is_visible()

                # Test contact form validation (invalid -> expected HTTP 400, valid -> 201)
                pre_neg_errors = len(console_errors)
                page.fill("#contact-name", "A")
                page.fill("#contact-email", "bad-email")
                page.fill("#contact-message", "short")
                page.click("#contact-submit")
                page.wait_for_selector("#contact-status[data-state='error']", timeout=5000)
                invalid_rejected = True
                # Remove only the single expected 400 console log caused by our negative test.
                if len(console_errors) > pre_neg_errors:
                    console_errors[:] = console_errors[:pre_neg_errors] + [
                        msg for msg in console_errors[pre_neg_errors:]
                        if "status of 400" not in msg
                    ]

                page.fill("#contact-name", "Sajal Srivastava")
                page.fill("#contact-email", "sajal@example.com")
                page.fill("#contact-message", "Testing SUKUNA live portfolio contact form validation.")
                page.click("#contact-submit")
                page.wait_for_selector("#contact-status[data-state='success']", timeout=5000)
                valid_accepted = True

                # Mobile viewport responsiveness check

                page.set_viewport_size({"width": 390, "height": 844})
                page.wait_for_timeout(150)
                mobile_overflow = page.evaluate(
                    "document.documentElement.scrollWidth > document.documentElement.clientWidth + 1"
                )

                ok = (
                    http_status == 200
                    and has_landmarks
                    and not desktop_overflow
                    and not mobile_overflow
                    and initial_cards >= 3
                    and filtered_cards < initial_cards
                    and modal_visible
                    and modal_closed
                    and invalid_rejected
                    and valid_accepted
                    and len(console_errors) == 0
                    and len(page_errors) == 0
                    and len(failed_requests) == 0
                )
                return {
                    "ok": ok,
                    "browser_channel": browser_info["channel"],
                    "http_status": http_status,
                    "title": title,
                    "has_landmarks": has_landmarks,
                    "hero_canvas_box": hero_canvas_box,
                    "initial_cards": initial_cards,
                    "filtered_cards": filtered_cards,
                    "modal_open_and_escape_close": bool(modal_visible and modal_closed),
                    "contact_invalid_rejected": invalid_rejected,
                    "contact_valid_accepted": valid_accepted,
                    "desktop_overflow": desktop_overflow,
                    "mobile_overflow": mobile_overflow,
                    "console_errors": console_errors,
                    "page_errors": page_errors,
                    "failed_requests": failed_requests,
                    "screenshot_path": screenshot_path if screenshot_path else None,
                }
            finally:
                browser.close()
    except Exception as exc:
        return {
            "ok": False,
            "status": "preview_test_error",
            "error": str(exc),
            "console_errors": console_errors,
            "page_errors": page_errors,
            "failed_requests": failed_requests,
        }
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except Exception:
                proc.kill()
        for pipe in (proc.stdout, proc.stderr):
            try:
                if pipe is not None:
                    pipe.close()
            except Exception:
                pass
