"""Customizable 3D portfolio project templates for SUKUNA.

Generates two genuinely distinct, production-structured Next.js App Router +
Three.js + Node.js API portfolio projects:
  • `portfolio-creative` — Dark Editorial Creative Developer / Designer Portfolio
    (sculpted crystalline icosahedron + orbital rings, obsidian & crimson palette)
  • `portfolio-minimal` — Architectural Systems / Full-Stack Engineer Portfolio
    (precision 3D wireframe lattice + orbiting telemetry nodes, slate & cyan palette)

Every generated project also ships:
  • `scripts/preview.mjs` + `preview/index.html` — zero-dependency local Node.js
    HTTP server sharing the exact `src/lib/portfolio.mjs` API contracts and an
    offline-safe real-time 3D perspective canvas hero (no CDN dependency, zero
    console errors offline or online).
  • `tests/portfolio.test.mjs` — `node --test` unit + live loopback HTTP API tests.
"""

from __future__ import annotations

import json
import re
from typing import Any

DEFAULT_CREATIVE_PROJECTS: list[dict[str, Any]] = [
    {
        "id": "crimson-synth",
        "title": "Crimson Synth Engine",
        "category": "3d",
        "year": "2026",
        "summary": "Real-time audio-reactive WebGL visualizer running at 60 FPS on integrated laptops.",
        "problem": "Most browser audio visualizers drop frames and drain batteries on low-RAM laptops.",
        "solution": "Built pooled instanced geometry, capped DPR at 1.5, and zero-allocation frame loops.",
        "metric": "60 FPS on Intel HD 520",
        "stack": ["Three.js", "Web Audio", "Next.js"],
        "repoUrl": "https://github.com/example/crimson-synth",
        "demoUrl": "https://example.com/crimson-synth",
    },
    {
        "id": "kinetix-ui",
        "title": "Kinetix Design System",
        "category": "frontend",
        "year": "2026",
        "summary": "Accessible motion-first React component library with reduced-motion parity.",
        "problem": "Design teams needed expressive transitions without sacrificing WCAG AA or keyboard nav.",
        "solution": "Authored 28 semantic primitives with focus rings, ARIA dialogs, and fluid CSS tokens.",
        "metric": "99 Lighthouse Accessibility",
        "stack": ["React", "Next.js", "CSS"],
        "repoUrl": "https://github.com/example/kinetix-ui",
        "demoUrl": "https://example.com/kinetix-ui",
    },
    {
        "id": "pulse-api",
        "title": "Pulse Telemetry API",
        "category": "backend",
        "year": "2025",
        "summary": "Low-latency Node.js ingestion gateway with schema validation and sanitized errors.",
        "problem": "Client dashboards received inconsistent error shapes and noisy stack traces.",
        "solution": "Implemented strict input validation, structured 400 maps, and graceful shutdown.",
        "metric": "18 ms p95 latency",
        "stack": ["Node.js", "HTTP", "SQLite"],
        "repoUrl": "https://github.com/example/pulse-api",
        "demoUrl": "https://example.com/pulse-api",
    },
    {
        "id": "noir-showcase",
        "title": "Noir Product Stage",
        "category": "3d",
        "year": "2025",
        "summary": "Interactive 3D showroom with ACESFilmic lighting and keyboard-synced product picker.",
        "problem": "Pointer-only raycast viewers alienated keyboard and mobile shoppers.",
        "solution": "Paired raycasting with synchronized DOM buttons and smooth damped camera focus.",
        "metric": "+34% session engagement",
        "stack": ["Three.js", "React", "Node.js"],
        "repoUrl": "https://github.com/example/noir-showcase",
        "demoUrl": "https://example.com/noir-showcase",
    },
]

DEFAULT_MINIMAL_PROJECTS: list[dict[str, Any]] = [
    {
        "id": "atlas-mesh",
        "title": "Atlas Service Mesh",
        "category": "systems",
        "year": "2026",
        "summary": "Zero-downtime health-check router and telemetry lattice for local microservices.",
        "problem": "Background workers silently stalled and duplicated jobs across restarts.",
        "solution": "Built heartbeat supervision, idempotent event keys, and exponential backoff.",
        "metric": "99.98% uptime",
        "stack": ["Node.js", "IPC", "Linux"],
        "repoUrl": "https://github.com/example/atlas-mesh",
        "demoUrl": "https://example.com/atlas-mesh",
    },
    {
        "id": "grid-optics",
        "title": "Grid Optics Console",
        "category": "3d",
        "year": "2026",
        "summary": "3D spatial topology viewer for real-time cluster latency and node inspection.",
        "problem": "Flat log tables hid cascading bottlenecks across connected regions.",
        "solution": "Projected live node health into an interactive wireframe lattice with DPR capping.",
        "metric": "4x faster triage",
        "stack": ["Three.js", "Next.js", "WebSockets"],
        "repoUrl": "https://github.com/example/grid-optics",
        "demoUrl": "https://example.com/grid-optics",
    },
    {
        "id": "ledger-core",
        "title": "Ledger Core Engine",
        "category": "backend",
        "year": "2025",
        "summary": "Transactional API layer enforcing strict contract tests and idempotent writes.",
        "problem": "Retry storms created duplicate records under flaky mobile connections.",
        "solution": "Added validation middleware, deduplication tokens, and isolated HTTP test harnesses.",
        "metric": "0 duplicate writes",
        "stack": ["Node.js", "REST", "node:test"],
        "repoUrl": "https://github.com/example/ledger-core",
        "demoUrl": "https://example.com/ledger-core",
    },
    {
        "id": "edge-docs",
        "title": "Edge Docs Portal",
        "category": "frontend",
        "year": "2025",
        "summary": "Responsive developer documentation hub with instant filtering and keyboard shortcuts.",
        "problem": "Engineers wasted time hunting across nested pages on mobile viewports.",
        "solution": "Engineered fluid CSS Grid cards, skip links, and zero-CLS search filters.",
        "metric": "0.8s LCP mobile",
        "stack": ["Next.js", "React", "A11y"],
        "repoUrl": "https://github.com/example/edge-docs",
        "demoUrl": "https://example.com/edge-docs",
    },
]

_PORTFOLIO_LIB_JS = r"""export const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function getPortfolio(data, category) {
  const cat = category === undefined || category === null ? 'all' : String(category).trim().toLowerCase();
  const projects = !cat || cat === 'all'
    ? data.projects
    : data.projects.filter((p) => String(p.category || '').toLowerCase() === cat);
  const categories = ['all', ...new Set(data.projects.map((p) => String(p.category || '').toLowerCase()).filter(Boolean))];
  return {
    status: 200,
    body: {
      owner: data.owner,
      role: data.role,
      tagline: data.tagline,
      availability: data.availability,
      stats: data.stats,
      skills: data.skills,
      timeline: data.timeline,
      categories,
      projects,
    },
  };
}

export function validateContact(payload) {
  if (!payload || typeof payload !== 'object') {
    return { status: 400, body: { ok: false, errors: { body: 'Invalid JSON payload.' } } };
  }
  if (String(payload.website || '').trim()) {
    return { status: 400, body: { ok: false, errors: { website: 'Spam check rejected submission.' } } };
  }
  const name = String(payload.name || '').trim();
  const email = String(payload.email || '').trim();
  const message = String(payload.message || '').trim();
  const errors = {};
  if (name.length < 2 || name.length > 80) errors.name = 'Name must be between 2 and 80 characters.';
  if (!EMAIL_RE.test(email)) errors.email = 'Enter a valid email address.';
  if (message.length < 10 || message.length > 2000) errors.message = 'Message must be between 10 and 2000 characters.';
  if (Object.keys(errors).length > 0) {
    return { status: 400, body: { ok: false, errors } };
  }
  return {
    status: 201,
    body: {
      ok: true,
      id: 'msg_' + Date.now().toString(36),
      message: 'Thanks, ' + name + ' — your inquiry has been received.',
    },
  };
}
"""

_NEXT_PORTFOLIO_ROUTE = """import { NextResponse } from 'next/server';
import { PORTFOLIO_DATA, getPortfolio } from '../../../lib/portfolio.mjs';

export const runtime = 'nodejs';

export async function GET(req) {
  try {
    const url = new URL(req.url);
    const category = url.searchParams.get('category');
    const res = getPortfolio(PORTFOLIO_DATA, category);
    return NextResponse.json(res.body, { status: res.status });
  } catch {
    return NextResponse.json({ error: 'Internal server error' }, { status: 500 });
  }
}
"""

_NEXT_CONTACT_ROUTE = """import { NextResponse } from 'next/server';
import { validateContact } from '../../../lib/portfolio.mjs';

export const runtime = 'nodejs';

export async function POST(req) {
  try {
    let payload = null;
    try { payload = await req.json(); } catch { payload = null; }
    const res = validateContact(payload);
    return NextResponse.json(res.body, { status: res.status });
  } catch {
    return NextResponse.json({ ok: false, error: 'Internal server error' }, { status: 500 });
  }
}
"""

_PREVIEW_SERVER_MJS = """import http from 'node:http';
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { PORTFOLIO_DATA, getPortfolio, validateContact } from '../src/lib/portfolio.mjs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, '..');
const previewHtml = path.join(rootDir, 'preview', 'index.html');
const port = Number(process.env.PORT || 3030);

function sendJson(res, status, body) {
  const raw = JSON.stringify(body);
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'X-Content-Type-Options': 'nosniff',
  });
  res.end(raw);
}

function readJson(req) {
  return new Promise((resolve) => {
    const chunks = [];
    let size = 0;
    req.on('data', (c) => {
      size += c.length;
      if (size <= 32768) chunks.push(c);
    });
    req.on('end', () => {
      try {
        resolve(JSON.parse(Buffer.concat(chunks).toString('utf-8') || 'null'));
      } catch {
        resolve(null);
      }
    });
    req.on('error', () => resolve(null));
  });
}

const server = http.createServer(async (req, res) => {
  try {
    const u = new URL(req.url || '/', `http://127.0.0.1:${port}`);
    if (req.method === 'GET' && u.pathname === '/api/portfolio') {
      const r = getPortfolio(PORTFOLIO_DATA, u.searchParams.get('category'));
      return sendJson(res, r.status, r.body);
    }
    if (req.method === 'POST' && u.pathname === '/api/contact') {
      const payload = await readJson(req);
      const r = validateContact(payload);
      return sendJson(res, r.status, r.body);
    }
    if (req.method === 'GET' && u.pathname === '/favicon.ico') {
      res.writeHead(204);
      return res.end();
    }
    if (req.method === 'GET' && (u.pathname === '/' || u.pathname === '/index.html')) {
      const html = await fs.readFile(previewHtml, 'utf-8');
      res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      return res.end(html);
    }
    return sendJson(res, 404, { error: 'Not found' });
  } catch {
    return sendJson(res, 500, { error: 'Internal server error' });
  }
});

server.listen(port, '127.0.0.1', () => {
  console.log(`SUKUNA Portfolio preview listening on http://127.0.0.1:${port}`);
});
"""


def _safe_hex(accent: str, fallback: str) -> str:
    s = str(accent or "").strip()
    return s.lower() if re.fullmatch(r"#[0-9a-fA-F]{6}", s) else fallback


def _build_css(bg: str, surface: str, accent: str, text: str, muted: str) -> str:
    return (
        f":root{{--bg:{bg};--surface:{surface};--accent:{accent};--text:{text};--muted:{muted};"
        f"--border:{accent}44;--border-soft:#ffffff1a}}"
        "*{box-sizing:border-box;margin:0;padding:0}"
        "html{scroll-behavior:smooth}"
        "body{background:var(--bg);color:var(--text);font-family:'Segoe UI',system-ui,sans-serif;line-height:1.55;overflow-x:hidden}"
        ".skip-link{position:absolute;left:-999px;top:0;background:var(--accent);color:#050203;padding:8px 14px;z-index:100;font-weight:600}"
        ".skip-link:focus{left:12px;top:12px}"
        ".site-hdr{position:sticky;top:0;z-index:40;background:color-mix(in srgb,var(--bg) 88%,transparent);backdrop-filter:blur(10px);border-bottom:1px solid var(--border)}"
        ".nav-inner{max-width:1160px;margin:0 auto;padding:14px 20px;display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}"
        ".brand{font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--text);text-decoration:none}"
        ".nav-links{display:flex;gap:18px;align-items:center;flex-wrap:wrap}"
        ".nav-links a{color:var(--muted);text-decoration:none;font-size:.95rem}"
        ".nav-links a:hover,.nav-links a:focus-visible{color:var(--text);outline:2px solid var(--accent);outline-offset:3px;border-radius:4px}"
        ".wrap{max-width:1160px;margin:0 auto;padding:0 20px}"
        ".hero{display:grid;grid-template-columns:1.1fr 1fr;gap:28px;align-items:center;min-height:76vh;padding:42px 0}"
        ".badge{display:inline-block;padding:5px 12px;border:1px solid var(--border);border-radius:999px;color:var(--accent);font-size:.82rem;letter-spacing:.06em;text-transform:uppercase;margin-bottom:16px}"
        "h1{font-size:clamp(2.2rem,5.2vw,4.1rem);line-height:1.08;letter-spacing:-.02em;margin-bottom:14px}"
        ".lead{color:var(--muted);font-size:clamp(1rem,1.8vw,1.18rem);max-width:56ch;margin-bottom:24px}"
        ".cta-row{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:26px}"
        ".btn{display:inline-flex;align-items:center;justify-content:center;padding:11px 18px;border-radius:8px;border:1px solid var(--accent);background:var(--accent);color:#050203;font-weight:600;text-decoration:none;cursor:pointer;font-size:.95rem}"
        ".btn.ghost{background:transparent;color:var(--text);border-color:var(--border-soft)}"
        ".btn:focus-visible,.chip:focus-visible,.card:focus-visible,input:focus-visible,textarea:focus-visible{outline:2px solid var(--accent);outline-offset:2px}"
        ".stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}"
        ".stat{background:var(--surface);border:1px solid var(--border-soft);border-radius:10px;padding:12px}"
        ".stat strong{display:block;font-size:1.35rem;color:var(--text)}"
        ".stat span{font-size:.82rem;color:var(--muted)}"
        ".hero-stage{position:relative;height:410px;border-radius:16px;border:1px solid var(--border);background:radial-gradient(circle at 50% 42%,color-mix(in srgb,var(--accent) 22%,transparent),var(--surface) 68%);overflow:hidden}"
        ".hero-stage canvas{display:block;width:100%;height:100%}"
        ".fallback-msg{padding:24px;color:var(--muted)}"
        ".section{padding:54px 0;border-top:1px solid var(--border-soft)}"
        ".section h2{font-size:clamp(1.6rem,3vw,2.2rem);margin-bottom:10px}"
        ".sub{color:var(--muted);margin-bottom:22px;max-width:65ch}"
        ".filters{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:20px}"
        ".chip{padding:7px 14px;border-radius:999px;border:1px solid var(--border-soft);background:transparent;color:var(--muted);cursor:pointer;font-size:.88rem;text-transform:capitalize}"
        ".chip[aria-pressed='true'],.chip:hover{border-color:var(--accent);color:var(--text);background:color-mix(in srgb,var(--accent) 18%,transparent)}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:16px}"
        ".card{background:var(--surface);border:1px solid var(--border-soft);border-radius:12px;padding:20px;text-align:left;color:var(--text);cursor:pointer;display:flex;flex-direction:column;gap:10px;transition:transform .18s ease,border-color .18s ease}"
        ".card:hover{transform:translateY(-2px);border-color:var(--accent)}"
        ".card-top{display:flex;justify-content:space-between;align-items:center;font-size:.8rem;color:var(--muted);text-transform:uppercase;letter-spacing:.05em}"
        ".metric{color:var(--accent);font-weight:600;font-size:.88rem}"
        ".tags{display:flex;gap:6px;flex-wrap:wrap;margin-top:auto}"
        ".tag{font-size:.76rem;padding:3px 8px;border-radius:6px;background:#ffffff0d;color:var(--muted)}"
        ".skills-grid,.timeline{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}"
        ".box{background:var(--surface);border:1px solid var(--border-soft);border-radius:12px;padding:18px}"
        ".box h3{font-size:1.05rem;margin-bottom:8px;color:var(--text)}"
        ".box p,.box li{color:var(--muted);font-size:.93rem}"
        ".box ul{padding-left:18px;display:grid;gap:4px}"
        ".contact-form{display:grid;gap:14px;max-width:560px;background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:22px}"
        ".field{display:grid;gap:6px}"
        "label{font-size:.9rem;color:var(--text)}"
        "input,textarea{width:100%;padding:10px 12px;border-radius:8px;border:1px solid var(--border-soft);background:var(--bg);color:var(--text);font:inherit}"
        "textarea{min-height:110px;resize:vertical}"
        ".hp{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}"
        "#contact-status{font-size:.92rem;min-height:1.2em}"
        "#contact-status[data-state='error']{color:#ff6b81}"
        "#contact-status[data-state='success']{color:#00e58a}"
        ".site-ftr{padding:28px 0;border-top:1px solid var(--border-soft);color:var(--muted);font-size:.88rem}"
        ".ftr-inner{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}"
        ".modal-backdrop{position:fixed;inset:0;background:#000000b8;display:flex;align-items:center;justify-content:center;padding:20px;z-index:80}"
        "[hidden]{display:none !important}"
        ".modal{background:var(--surface);border:1px solid var(--accent);border-radius:14px;max-width:580px;width:100%;padding:24px;display:grid;gap:12px}"
        ".modal-hdr{display:flex;justify-content:space-between;gap:12px;align-items:flex-start}"
        ".modal p{color:var(--muted)}"
        ".modal-links{display:flex;gap:10px;flex-wrap:wrap;margin-top:6px}"
        "@media(max-width:860px){.hero{grid-template-columns:1fr;min-height:auto;padding:28px 0}.hero-stage{height:300px}.stats{grid-template-columns:1fr 1fr 1fr}}"
        "@media(max-width:480px){.nav-inner{padding:12px 16px}.wrap{padding:0 16px}.stats{grid-template-columns:1fr}}"
        "@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}.card{transition:none}}"
    )


def _build_next_hero_3d(tpl: str, accent: str) -> str:
    hex_num = "0x" + accent.lstrip("#")
    if tpl == "portfolio-minimal":
        geom_code = (
            "    const geo = new THREE.BoxGeometry(2.1, 2.1, 2.1, 3, 3, 3);\n"
            "    const wire = new THREE.WireframeGeometry(geo);\n"
            f"    const mat = new THREE.LineBasicMaterial({{ color: {hex_num}, transparent: true, opacity: 0.88 }});\n"
            "    const mesh = new THREE.LineSegments(wire, mat);\n"
            "    scene.add(mesh);\n"
            "    const coreGeo = new THREE.OctahedronGeometry(0.85, 0);\n"
            f"    const coreMat = new THREE.MeshPhysicalMaterial({{ color: {hex_num}, metalness: 0.6, roughness: 0.25, clearcoat: 0.7 }});\n"
            "    const core = new THREE.Mesh(coreGeo, coreMat);\n"
            "    scene.add(core);\n"
            "    const disposeAll = () => { geo.dispose(); wire.dispose(); mat.dispose(); coreGeo.dispose(); coreMat.dispose(); };\n"
            "    const animateObj = (dt) => { mesh.rotation.y += dt * 0.28; mesh.rotation.x += dt * 0.14; core.rotation.y -= dt * 0.48; };\n"
        )
    else:
        geom_code = (
            "    const geo = new THREE.IcosahedronGeometry(1.35, 1);\n"
            f"    const mat = new THREE.MeshPhysicalMaterial({{ color: {hex_num}, metalness: 0.55, roughness: 0.22, clearcoat: 0.85 }});\n"
            "    const mesh = new THREE.Mesh(geo, mat);\n"
            "    scene.add(mesh);\n"
            "    const ringGeo = new THREE.TorusGeometry(2.05, 0.045, 16, 80);\n"
            "    const ringMat = new THREE.MeshStandardMaterial({ color: 0xf5e8ec, metalness: 0.7, roughness: 0.25 });\n"
            "    const ring = new THREE.Mesh(ringGeo, ringMat);\n"
            "    ring.rotation.x = Math.PI * 0.36;\n"
            "    scene.add(ring);\n"
            "    const disposeAll = () => { geo.dispose(); mat.dispose(); ringGeo.dispose(); ringMat.dispose(); };\n"
            "    const animateObj = (dt) => { mesh.rotation.y += dt * 0.4; mesh.rotation.x += dt * 0.16; ring.rotation.z -= dt * 0.25; };\n"
        )
    return (
        "'use client';\n"
        "import { useEffect, useRef, useState } from 'react';\n"
        "import * as THREE from 'three';\n\n"
        "export default function PortfolioHero3D() {\n"
        "  const ref = useRef(null);\n"
        "  const [webglOk, setWebglOk] = useState(true);\n"
        "  useEffect(() => {\n"
        "    const el = ref.current; if (!el) return;\n"
        "    let renderer;\n"
        "    try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }); } catch { setWebglOk(false); return; }\n"
        "    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));\n"
        "    renderer.toneMapping = THREE.ACESFilmicToneMapping;\n"
        "    renderer.toneMappingExposure = 1.08;\n"
        "    renderer.outputColorSpace = THREE.SRGBColorSpace;\n"
        "    const scene = new THREE.Scene();\n"
        "    const camera = new THREE.PerspectiveCamera(42, Math.max(1, el.clientWidth) / Math.max(1, el.clientHeight), 0.1, 100);\n"
        "    camera.position.set(0, 0.35, 5.4);\n"
        "    renderer.setSize(Math.max(1, el.clientWidth), Math.max(1, el.clientHeight));\n"
        "    el.innerHTML = ''; el.appendChild(renderer.domElement);\n"
        "    scene.add(new THREE.HemisphereLight(0xffe8f0, 0x0b0710, 0.7));\n"
        f"    const key = new THREE.DirectionalLight({hex_num}, 2.6); key.position.set(4, 5, 5); scene.add(key);\n"
        "    const rim = new THREE.DirectionalLight(0x9bd2ff, 1.1); rim.position.set(-4, 2, -4); scene.add(rim);\n"
        + geom_code
        + "    const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;\n"
        "    let tx = 0, ty = 0;\n"
        "    const onPtr = (e) => { tx = (e.clientX / window.innerWidth - 0.5) * 0.9; ty = -(e.clientY / window.innerHeight - 0.5) * 0.5; };\n"
        "    const onResize = () => { const w = Math.max(1, el.clientWidth), h = Math.max(1, el.clientHeight); camera.aspect = w / h; camera.updateProjectionMatrix(); renderer.setSize(w, h); };\n"
        "    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(onResize) : null;\n"
        "    if (ro) ro.observe(el);\n"
        "    window.addEventListener('pointermove', onPtr, { passive: true });\n"
        "    window.addEventListener('resize', onResize);\n"
        "    let raf = 0, last = performance.now();\n"
        "    const loop = (now) => {\n"
        "      raf = requestAnimationFrame(loop);\n"
        "      const dt = Math.min(0.05, (now - last) / 1000); last = now;\n"
        "      const a = 1 - Math.exp(-4.5 * dt);\n"
        "      camera.position.x += (tx - camera.position.x) * a;\n"
        "      camera.position.y += (ty - camera.position.y) * a;\n"
        "      camera.lookAt(0, 0, 0);\n"
        "      if (!reduced) animateObj(dt);\n"
        "      renderer.render(scene, camera);\n"
        "    };\n"
        "    raf = requestAnimationFrame(loop);\n"
        "    return () => {\n"
        "      cancelAnimationFrame(raf);\n"
        "      if (ro) ro.disconnect();\n"
        "      window.removeEventListener('pointermove', onPtr);\n"
        "      window.removeEventListener('resize', onResize);\n"
        "      disposeAll();\n"
        "      renderer.dispose();\n"
        "      el.innerHTML = '';\n"
        "    };\n"
        "  }, []);\n"
        "  return (\n"
        "    <div ref={ref} className='hero-stage' aria-label='Interactive 3D showcase'>\n"
        "      {!webglOk && <p className='fallback-msg'>WebGL unavailable — interactive portfolio details remain fully accessible below.</p>}\n"
        "    </div>\n"
        "  );\n"
        "}\n"
    )


def _build_next_client_jsx() -> str:
    return (
        "'use client';\n"
        "import { useEffect, useRef, useState } from 'react';\n"
        "import PortfolioHero3D from './PortfolioHero3D';\n\n"
        "export default function PortfolioClient({ initialData }) {\n"
        "  const [category, setCategory] = useState('all');\n"
        "  const [activeProject, setActiveProject] = useState(null);\n"
        "  const [form, setForm] = useState({ name: '', email: '', message: '', website: '' });\n"
        "  const [contactState, setContactState] = useState({ state: 'idle', text: '' });\n"
        "  const lastTriggerRef = useRef(null);\n\n"
        "  const categories = ['all', ...new Set(initialData.projects.map((p) => p.category))];\n"
        "  const visible = category === 'all' ? initialData.projects : initialData.projects.filter((p) => p.category === category);\n\n"
        "  useEffect(() => {\n"
        "    if (!activeProject) return;\n"
        "    const onKey = (e) => { if (e.key === 'Escape') { setActiveProject(null); lastTriggerRef.current?.focus(); } };\n"
        "    window.addEventListener('keydown', onKey);\n"
        "    return () => window.removeEventListener('keydown', onKey);\n"
        "  }, [activeProject]);\n\n"
        "  async function onSubmit(e) {\n"
        "    e.preventDefault();\n"
        "    setContactState({ state: 'idle', text: 'Sending...' });\n"
        "    try {\n"
        "      const res = await fetch('/api/contact', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(form) });\n"
        "      const data = await res.json();\n"
        "      if (!res.ok) {\n"
        "        const msg = Object.values(data.errors || { form: 'Please check your input.' }).join(' ');\n"
        "        setContactState({ state: 'error', text: msg });\n"
        "        return;\n"
        "      }\n"
        "      setContactState({ state: 'success', text: data.message });\n"
        "      setForm({ name: '', email: '', message: '', website: '' });\n"
        "    } catch {\n"
        "      setContactState({ state: 'error', text: 'Network error — please try again.' });\n"
        "    }\n"
        "  }\n\n"
        "  return (\n"
        "    <>\n"
        "      <a href='#main' className='skip-link'>Skip to content</a>\n"
        "      <header className='site-hdr'><div className='nav-inner'>\n"
        "        <a className='brand' href='#top'>{initialData.owner}</a>\n"
        "        <nav className='nav-links' aria-label='Primary'>\n"
        "          <a href='#work'>Work</a><a href='#about'>Capabilities</a><a href='#timeline'>Timeline</a><a href='#contact'>Contact</a>\n"
        "        </nav>\n"
        "      </div></header>\n"
        "      <main id='main' className='wrap'>\n"
        "        <section id='top' className='hero'>\n"
        "          <div>\n"
        "            <span className='badge'>{initialData.availability}</span>\n"
        "            <h1>{initialData.owner} — {initialData.role}</h1>\n"
        "            <p className='lead'>{initialData.tagline}</p>\n"
        "            <div className='cta-row'><a className='btn' href='#work'>View Selected Work</a><a className='btn ghost' href='#contact'>Start a Conversation</a></div>\n"
        "            <div className='stats'>{initialData.stats.map((s) => (<div className='stat' key={s.label}><strong>{s.value}</strong><span>{s.label}</span></div>))}</div>\n"
        "          </div>\n"
        "          <PortfolioHero3D />\n"
        "        </section>\n"
        "        <section id='work' className='section'>\n"
        "          <h2>Selected Work</h2><p className='sub'>Filter by discipline or open any case study for problem, architecture, and measured impact.</p>\n"
        "          <div className='filters' role='group' aria-label='Filter projects'>\n"
        "            {categories.map((c) => (<button key={c} type='button' className='chip' data-filter={c} aria-pressed={category === c} onClick={() => setCategory(c)}>{c}</button>))}\n"
        "          </div>\n"
        "          <div className='grid'>\n"
        "            {visible.map((p) => (\n"
        "              <button key={p.id} type='button' className='card' data-project-card={p.id} onClick={(e) => { lastTriggerRef.current = e.currentTarget; setActiveProject(p); }}>\n"
        "                <div className='card-top'><span>{p.category}</span><span>{p.year}</span></div>\n"
        "                <h3>{p.title}</h3><p style={{ color: 'var(--muted)' }}>{p.summary}</p><span className='metric'>{p.metric}</span>\n"
        "                <div className='tags'>{p.stack.map((t) => <span className='tag' key={t}>{t}</span>)}</div>\n"
        "              </button>\n"
        "            ))}\n"
        "          </div>\n"
        "        </section>\n"
        "        <section id='about' className='section'>\n"
        "          <h2>Capabilities</h2><div className='skills-grid'>{initialData.skills.map((g) => (<div className='box' key={g.group}><h3>{g.group}</h3><ul>{g.items.map((it) => <li key={it}>{it}</li>)}</ul></div>))}</div>\n"
        "        </section>\n"
        "        <section id='timeline' className='section'>\n"
        "          <h2>Experience & Process</h2><div className='timeline'>{initialData.timeline.map((item) => (<div className='box' key={item.period}><span className='metric'>{item.period}</span><h3>{item.title}</h3><p>{item.detail}</p></div>))}</div>\n"
        "        </section>\n"
        "        <section id='contact' className='section'>\n"
        "          <h2>Contact</h2><p className='sub'>Send a project brief. Server validation protects against empty, malformed, and automated spam submissions.</p>\n"
        "          <form className='contact-form' onSubmit={onSubmit} noValidate>\n"
        "            <div className='field'><label htmlFor='contact-name'>Name</label><input id='contact-name' required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>\n"
        "            <div className='field'><label htmlFor='contact-email'>Email</label><input id='contact-email' type='email' required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>\n"
        "            <div className='field'><label htmlFor='contact-message'>Message</label><textarea id='contact-message' required value={form.message} onChange={(e) => setForm({ ...form, message: e.target.value })} /></div>\n"
        "            <div className='hp' aria-hidden='true'><label htmlFor='contact-website'>Website</label><input id='contact-website' tabIndex={-1} value={form.website} onChange={(e) => setForm({ ...form, website: e.target.value })} /></div>\n"
        "            <button id='contact-submit' type='submit' className='btn'>Send Message</button>\n"
        "            <p id='contact-status' data-state={contactState.state} role='status'>{contactState.text}</p>\n"
        "          </form>\n"
        "        </section>\n"
        "      </main>\n"
        "      <footer className='site-ftr'><div className='wrap ftr-inner'><span>{initialData.owner} — {initialData.role}</span><span>Built with Next.js, Three.js & Node.js</span></div></footer>\n"
        "      {activeProject && (\n"
        "        <div className='modal-backdrop' onClick={() => setActiveProject(null)}>\n"
        "          <div className='modal' role='dialog' aria-modal='true' aria-labelledby='modal-title' onClick={(e) => e.stopPropagation()}>\n"
        "            <div className='modal-hdr'><div><span className='metric'>{activeProject.category} • {activeProject.year}</span><h3 id='modal-title'>{activeProject.title}</h3></div>\n"
        "              <button type='button' className='btn ghost' onClick={() => { setActiveProject(null); lastTriggerRef.current?.focus(); }}>Close</button></div>\n"
        "            <p><strong>Problem:</strong> {activeProject.problem}</p>\n"
        "            <p><strong>Solution:</strong> {activeProject.solution}</p>\n"
        "            <p><strong>Impact:</strong> {activeProject.metric}</p>\n"
        "            <div className='tags'>{activeProject.stack.map((t) => <span className='tag' key={t}>{t}</span>)}</div>\n"
        "          </div>\n"
        "        </div>\n"
        "      )}\n"
        "    </>\n"
        "  );\n"
        "}\n"
    )


def _build_preview_html(
    *,
    owner_name: str,
    role: str,
    tagline: str,
    tpl: str,
    css: str,
    accent: str,
) -> str:
    shape_mode = "lattice" if tpl == "portfolio-minimal" else "crystal"
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{owner_name} — {role} | 3D Portfolio</title>
  <meta name="description" content="{tagline}" />
  <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='6' fill='%23060306'/%3E%3Cpath d='M16 5l9 11-9 11L7 16z' fill='{accent.replace("#", "%23")}'/%3E%3C/svg%3E" />
  <style>{css}</style>
</head>
<body>
  <a href="#main" class="skip-link">Skip to content</a>
  <header class="site-hdr">
    <div class="nav-inner">
      <a class="brand" href="#top" id="nav-brand">{owner_name}</a>
      <nav class="nav-links" aria-label="Primary">
        <a href="#work">Work</a>
        <a href="#about">Capabilities</a>
        <a href="#timeline">Timeline</a>
        <a href="#contact">Contact</a>
      </nav>
    </div>
  </header>
  <main id="main" class="wrap">
    <section id="top" class="hero">
      <div>
        <span class="badge" id="hero-badge">Available for projects</span>
        <h1 id="hero-title">{owner_name} — {role}</h1>
        <p class="lead" id="hero-lead">{tagline}</p>
        <div class="cta-row">
          <a class="btn" href="#work">View Selected Work</a>
          <a class="btn ghost" href="#contact">Start a Conversation</a>
        </div>
        <div class="stats" id="hero-stats"></div>
      </div>
      <div class="hero-stage" id="hero-stage" aria-label="Interactive 3D showcase">
        <canvas id="hero-canvas"></canvas>
      </div>
    </section>

    <section id="work" class="section">
      <h2>Selected Work</h2>
      <p class="sub">Filter by discipline or select a project to inspect the problem, solution, and measured outcome.</p>
      <div class="filters" id="project-filters" role="group" aria-label="Filter projects"></div>
      <div class="grid" id="project-grid"></div>
    </section>

    <section id="about" class="section">
      <h2>Capabilities</h2>
      <div class="skills-grid" id="skills-grid"></div>
    </section>

    <section id="timeline" class="section">
      <h2>Experience &amp; Process</h2>
      <div class="timeline" id="timeline-grid"></div>
    </section>

    <section id="contact" class="section">
      <h2>Contact</h2>
      <p class="sub">Send a project brief. Server validation protects against invalid entries and automated spam.</p>
      <form class="contact-form" id="contact-form" novalidate>
        <div class="field"><label for="contact-name">Name</label><input id="contact-name" required /></div>
        <div class="field"><label for="contact-email">Email</label><input id="contact-email" type="email" required /></div>
        <div class="field"><label for="contact-message">Message</label><textarea id="contact-message" required></textarea></div>
        <div class="hp" aria-hidden="true"><label for="contact-website">Website</label><input id="contact-website" tabindex="-1" /></div>
        <button id="contact-submit" type="submit" class="btn">Send Message</button>
        <p id="contact-status" data-state="idle" role="status"></p>
      </form>
    </section>
  </main>
  <footer class="site-ftr">
    <div class="wrap ftr-inner">
      <span id="ftr-owner">{owner_name} — {role}</span>
      <span>Built with Next.js, Three.js &amp; Node.js</span>
    </div>
  </footer>
  <div class="modal-backdrop" id="modal-backdrop" hidden>
    <div class="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title">
      <div class="modal-hdr">
        <div><span class="metric" id="modal-meta"></span><h3 id="modal-title"></h3></div>
        <button type="button" class="btn ghost" id="modal-close">Close</button>
      </div>
      <p><strong>Problem:</strong> <span id="modal-problem"></span></p>
      <p><strong>Solution:</strong> <span id="modal-solution"></span></p>
      <p><strong>Impact:</strong> <span id="modal-impact"></span></p>
      <div class="tags" id="modal-stack"></div>
    </div>
  </div>

  <script>
    (function () {{
      let portfolio = null;
      let activeCategory = 'all';
      let lastTrigger = null;

      function el(tag, cls, txt) {{
        const n = document.createElement(tag);
        if (cls) n.className = cls;
        if (txt !== undefined) n.textContent = txt;
        return n;
      }}

      function openModal(p, trigger) {{
        lastTrigger = trigger;
        document.getElementById('modal-meta').textContent = p.category + ' • ' + p.year;
        document.getElementById('modal-title').textContent = p.title;
        document.getElementById('modal-problem').textContent = p.problem;
        document.getElementById('modal-solution').textContent = p.solution;
        document.getElementById('modal-impact').textContent = p.metric;
        const st = document.getElementById('modal-stack');
        st.innerHTML = '';
        p.stack.forEach((t) => st.appendChild(el('span', 'tag', t)));
        document.getElementById('modal-backdrop').hidden = false;
        document.getElementById('modal-close').focus();
      }}

      function closeModal() {{
        const mb = document.getElementById('modal-backdrop');
        if (mb.hidden) return;
        mb.hidden = true;
        if (lastTrigger) lastTrigger.focus();
      }}

      function renderProjects() {{
        const grid = document.getElementById('project-grid');
        grid.innerHTML = '';
        const list = activeCategory === 'all'
          ? portfolio.projects
          : portfolio.projects.filter((p) => p.category === activeCategory);
        list.forEach((p) => {{
          const btn = el('button', 'card');
          btn.type = 'button';
          btn.setAttribute('data-project-card', p.id);
          const top = el('div', 'card-top');
          top.appendChild(el('span', '', p.category));
          top.appendChild(el('span', '', p.year));
          btn.appendChild(top);
          btn.appendChild(el('h3', '', p.title));
          btn.appendChild(el('p', '', p.summary));
          btn.appendChild(el('span', 'metric', p.metric));
          const tags = el('div', 'tags');
          p.stack.forEach((t) => tags.appendChild(el('span', 'tag', t)));
          btn.appendChild(tags);
          btn.addEventListener('click', () => openModal(p, btn));
          grid.appendChild(btn);
        }});
      }}

      function renderFilters() {{
        const bar = document.getElementById('project-filters');
        bar.innerHTML = '';
        portfolio.categories.forEach((c) => {{
          const b = el('button', 'chip', c);
          b.type = 'button';
          b.setAttribute('data-filter', c);
          b.setAttribute('aria-pressed', String(c === activeCategory));
          b.addEventListener('click', () => {{
            activeCategory = c;
            bar.querySelectorAll('[data-filter]').forEach((x) => x.setAttribute('aria-pressed', String(x.getAttribute('data-filter') === c)));
            renderProjects();
          }});
          bar.appendChild(b);
        }});
      }}

      async function boot() {{
        const res = await fetch('/api/portfolio');
        if (!res.ok) return;
        portfolio = await res.json();
        document.getElementById('hero-badge').textContent = portfolio.availability;
        const stats = document.getElementById('hero-stats');
        stats.innerHTML = '';
        portfolio.stats.forEach((s) => {{
          const box = el('div', 'stat');
          box.appendChild(el('strong', '', s.value));
          box.appendChild(el('span', '', s.label));
          stats.appendChild(box);
        }});
        const sk = document.getElementById('skills-grid');
        sk.innerHTML = '';
        portfolio.skills.forEach((g) => {{
          const box = el('div', 'box');
          box.appendChild(el('h3', '', g.group));
          const ul = el('ul');
          g.items.forEach((it) => ul.appendChild(el('li', '', it)));
          box.appendChild(ul);
          sk.appendChild(box);
        }});
        const tl = document.getElementById('timeline-grid');
        tl.innerHTML = '';
        portfolio.timeline.forEach((item) => {{
          const box = el('div', 'box');
          box.appendChild(el('span', 'metric', item.period));
          box.appendChild(el('h3', '', item.title));
          box.appendChild(el('p', '', item.detail));
          tl.appendChild(box);
        }});
        renderFilters();
        renderProjects();
      }}

      document.getElementById('modal-close').addEventListener('click', closeModal);
      document.getElementById('modal-backdrop').addEventListener('click', (e) => {{
        if (e.target.id === 'modal-backdrop') closeModal();
      }});
      window.addEventListener('keydown', (e) => {{
        if (e.key === 'Escape') closeModal();
      }});

      document.getElementById('contact-form').addEventListener('submit', async (e) => {{
        e.preventDefault();
        const st = document.getElementById('contact-status');
        st.setAttribute('data-state', 'idle');
        st.textContent = 'Sending...';
        const payload = {{
          name: document.getElementById('contact-name').value,
          email: document.getElementById('contact-email').value,
          message: document.getElementById('contact-message').value,
          website: document.getElementById('contact-website').value,
        }};
        try {{
          const res = await fetch('/api/contact', {{
            method: 'POST',
            headers: {{ 'Content-Type': 'application/json' }},
            body: JSON.stringify(payload),
          }});
          const data = await res.json();
          if (!res.ok) {{
            st.setAttribute('data-state', 'error');
            st.textContent = Object.values(data.errors || {{ form: 'Please review your inputs.' }}).join(' ');
            return;
          }}
          st.setAttribute('data-state', 'success');
          st.textContent = data.message;
          e.target.reset();
        }} catch {{
          st.setAttribute('data-state', 'error');
          st.textContent = 'Network error — please try again.';
        }}
      }});

      // Offline-safe real-time 3D perspective hero (zero external CDN failures)
      const canvas = document.getElementById('hero-canvas');
      const stage = document.getElementById('hero-stage');
      const ctx = canvas && canvas.getContext ? canvas.getContext('2d') : null;
      if (ctx && stage) {{
        const mode = '{shape_mode}';
        const accent = '{accent}';
        const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        const pts = [];
        const edges = [];
        if (mode === 'lattice') {{
          const n = 3;
          for (let x = -1; x <= 1; x++) for (let y = -1; y <= 1; y++) for (let z = -1; z <= 1; z++) pts.push([x * 0.9, y * 0.9, z * 0.9]);
          for (let i = 0; i < pts.length; i++) for (let j = i + 1; j < pts.length; j++) {{
            const d = Math.hypot(pts[i][0]-pts[j][0], pts[i][1]-pts[j][1], pts[i][2]-pts[j][2]);
            if (d > 0.8 && d < 0.96) edges.push([i, j]);
          }}
        }} else {{
          const rings = 36;
          for (let i = 0; i < rings; i++) {{
            const a = (i / rings) * Math.PI * 2;
            pts.push([Math.cos(a) * 1.45, Math.sin(a) * 0.55, Math.sin(a) * 1.45]);
            edges.push([i, (i + 1) % rings]);
          }}
          const base = pts.length;
          const phi = (1 + Math.sqrt(5)) / 2;
          const ico = [[-1,phi,0],[1,phi,0],[-1,-phi,0],[1,-phi,0],[0,-1,phi],[0,1,phi],[0,-1,-phi],[0,1,-phi],[phi,0,-1],[phi,0,1],[-phi,0,-1],[-phi,0,1]];
          ico.forEach(([x,y,z]) => {{ const l = Math.hypot(x,y,z); pts.push([x/l*0.95, y/l*0.95, z/l*0.95]); }});
          for (let i = 0; i < 12; i++) for (let j = i + 1; j < 12; j++) {{
            const a = pts[base+i], b = pts[base+j];
            if (Math.hypot(a[0]-b[0], a[1]-b[1], a[2]-b[2]) < 1.15) edges.push([base+i, base+j]);
          }}
        }}
        let rx = 0.45, ry = 0.25, tx = 0, ty = 0, w = 400, h = 360;
        function resize() {{
          const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
          w = Math.max(1, stage.clientWidth);
          h = Math.max(1, stage.clientHeight);
          canvas.width = Math.round(w * dpr);
          canvas.height = Math.round(h * dpr);
          ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        }}
        resize();
        window.addEventListener('resize', resize);
        window.addEventListener('pointermove', (e) => {{
          tx = (e.clientX / window.innerWidth - 0.5) * 0.6;
          ty = (e.clientY / window.innerHeight - 0.5) * 0.4;
        }}, {{ passive: true }});
        let last = performance.now();
        function frame(now) {{
          const dt = Math.min(0.05, (now - last) / 1000); last = now;
          if (!reduced) {{ ry += dt * 0.5; rx += dt * 0.16; }}
          const ax = rx + ty, ay = ry + tx;
          const cx = Math.cos(ax), sx = Math.sin(ax), cy = Math.cos(ay), sy = Math.sin(ay);
          ctx.clearRect(0, 0, w, h);
          const scale = Math.min(w, h) * 0.48;
          const proj = pts.map(([x, y, z]) => {{
            const x1 = x * cy - z * sy, z1 = x * sy + z * cy;
            const y2 = y * cx - z1 * sx, z2 = y * sx + z1 * cx;
            const persp = 3.6 / (3.6 - z2);
            return [w / 2 + x1 * scale * persp, h / 2 + y2 * scale * persp, z2];
          }});
          ctx.lineWidth = 1.4;
          edges.forEach(([i, j]) => {{
            const a = proj[i], b = proj[j];
            const depth = Math.max(0.18, Math.min(0.95, 0.55 + (a[2] + b[2]) * 0.16));
            ctx.strokeStyle = accent;
            ctx.globalAlpha = depth;
            ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
          }});
          ctx.globalAlpha = 0.92;
          ctx.fillStyle = '#f5e8ec';
          proj.forEach(([px, py, z]) => {{
            const r = Math.max(1.2, 2.4 + z * 0.8);
            ctx.beginPath(); ctx.arc(px, py, r, 0, Math.PI * 2); ctx.fill();
          }});
          ctx.globalAlpha = 1;
          requestAnimationFrame(frame);
        }}
        requestAnimationFrame(frame);
      }}

      boot();
    }})();
  </script>
</body>
</html>
"""


def build_portfolio_files(
    *,
    safe_name: str,
    template: str = "portfolio-creative",
    owner_name: str = "Sajal Srivastava",
    role: str = "Creative Full-Stack Developer",
    tagline: str = "",
    accent: str = "",
    projects: list[dict[str, Any]] | None = None,
) -> dict[str, str]:
    tpl = "portfolio-minimal" if str(template).strip().lower() == "portfolio-minimal" else "portfolio-creative"
    if tpl == "portfolio-minimal":
        bg, surface, default_accent, text, muted = "#091017", "#101b26", "#38bdf8", "#e8f1f8", "#92a7ba"
        default_projects = DEFAULT_MINIMAL_PROJECTS
        default_tagline = "Architecting reliable Node.js APIs, low-latency distributed systems, and spatial 3D interfaces."
        skills = [
            {"group": "Systems & Backend", "items": ["Node.js", "REST & IPC", "SQLite / Postgres", "Contract Testing"]},
            {"group": "Frontend & 3D", "items": ["Next.js App Router", "React 19", "Three.js", "Responsive CSS"]},
            {"group": "Reliability", "items": ["Observability", "Backoff & Retry", "WCAG AA A11y", "Security Boundaries"]},
        ]
        timeline = [
            {"period": "2026", "title": "Principal Systems Engineer", "detail": "Led resilient desktop & web architecture with automated regression suites."},
            {"period": "2025", "title": "Full-Stack Developer", "detail": "Built telemetry consoles and Node.js APIs handling sub-20 ms queries."},
            {"period": "2024", "title": "Software Engineer", "detail": "Shipped accessible React interfaces and automated CI build pipelines."},
        ]
        stats = [
            {"value": "99.98%", "label": "Service uptime"},
            {"value": "18 ms", "label": "p95 API latency"},
            {"value": "40+", "label": "Systems shipped"},
        ]
    else:
        bg, surface, default_accent, text, muted = "#060306", "#12070c", "#ff1744", "#f5e8ec", "#b79aa4"
        default_projects = DEFAULT_CREATIVE_PROJECTS
        default_tagline = "Crafting expressive, accessible 3D web experiences powered by Next.js, Three.js, and Node.js."
        skills = [
            {"group": "Interactive 3D", "items": ["Three.js", "ACESFilmic PBR", "Camera Damping", "GPU Cleanup"]},
            {"group": "Frontend Craft", "items": ["Next.js App Router", "React 19", "Motion & A11y", "Design Systems"]},
            {"group": "API & Quality", "items": ["Node.js Routes", "Input Validation", "node:test", "Responsive QA"]},
        ]
        timeline = [
            {"period": "2026", "title": "Creative Technologist", "detail": "Designed 3D product showrooms and smooth low-RAM WebGL experiences."},
            {"period": "2025", "title": "Senior Frontend Engineer", "detail": "Delivered motion-first design systems scoring 99+ Lighthouse accessibility."},
            {"period": "2024", "title": "Full-Stack Web Developer", "detail": "Connected custom React UIs with hardened Node.js API endpoints."},
        ]
        stats = [
            {"value": "60 FPS", "label": "Target frame rate"},
            {"value": "99+", "label": "Accessibility score"},
            {"value": "15+", "label": "3D launches"},
        ]

    final_accent = _safe_hex(accent, default_accent)
    final_owner = str(owner_name or "Developer").strip() or "Developer"
    final_role = str(role or "Full-Stack Developer").strip() or "Full-Stack Developer"
    final_tagline = str(tagline or "").strip() or default_tagline
    final_projects = projects if (isinstance(projects, list) and len(projects) >= 2) else default_projects

    data_obj = {
        "owner": final_owner,
        "role": final_role,
        "tagline": final_tagline,
        "availability": "Available for select 2027 projects",
        "stats": stats,
        "skills": skills,
        "timeline": timeline,
        "projects": final_projects,
    }
    css = _build_css(bg, surface, final_accent, text, muted)
    portfolio_mjs = (
        f"export const PORTFOLIO_DATA = {json.dumps(data_obj, indent=2, ensure_ascii=False)};\n\n"
        + _PORTFOLIO_LIB_JS
    )
    first_cat = str(final_projects[0].get("category", "3d")).lower()
    expected_cat_count = sum(1 for p in final_projects if str(p.get("category", "")).lower() == first_cat)

    test_mjs = (
        "import test from 'node:test';\n"
        "import assert from 'node:assert/strict';\n"
        "import { once } from 'node:events';\n"
        "import { spawn } from 'node:child_process';\n"
        "import { PORTFOLIO_DATA, getPortfolio, validateContact } from '../src/lib/portfolio.mjs';\n\n"
        "test('portfolio GET contract and category filtering', () => {\n"
        "  const all = getPortfolio(PORTFOLIO_DATA, 'all');\n"
        "  assert.equal(all.status, 200);\n"
        f"  assert.equal(all.body.projects.length, {len(final_projects)});\n"
        f"  const filtered = getPortfolio(PORTFOLIO_DATA, {json.dumps(first_cat)});\n"
        "  assert.equal(filtered.status, 200);\n"
        f"  assert.equal(filtered.body.projects.length, {expected_cat_count});\n"
        "  const empty = getPortfolio(PORTFOLIO_DATA, 'nonexistent-category');\n"
        "  assert.equal(empty.status, 200);\n"
        "  assert.equal(empty.body.projects.length, 0);\n"
        "});\n\n"
        "test('contact POST validation & honeypot guard', () => {\n"
        "  assert.equal(validateContact(null).status, 400);\n"
        "  assert.equal(validateContact({ name: 'A', email: 'bad', message: 'hi' }).status, 400);\n"
        "  assert.equal(validateContact({ name: 'Bot', email: 'b@x.com', message: 'hello world 123', website: 'http://spam' }).status, 400);\n"
        "  const ok = validateContact({ name: 'Sajal', email: 'sajal@example.com', message: 'Need a fast 3D portfolio website.' });\n"
        "  assert.equal(ok.status, 201);\n"
        "  assert.equal(ok.body.ok, true);\n"
        "});\n\n"
        "test('loopback preview server serves HTML and API routes', async () => {\n"
        "  const port = 34000 + Math.floor(Math.random() * 10000);\n"
        "  const base = `http://127.0.0.1:${port}`;\n"
        "  const child = spawn(process.execPath, ['scripts/preview.mjs'], { env: { ...process.env, PORT: String(port) }, stdio: 'ignore' });\n"
        "  try {\n"
        "    let ready = false;\n"
        "    for (let i = 0; i < 40; i++) {\n"
        "      if (child.exitCode !== null) break;\n"
        "      try {\n"
        "        const r = await fetch(`${base}/api/portfolio`, { headers: { Connection: 'close' } });\n"
        "        if (r.status === 200) { ready = true; break; }\n"
        "      } catch {}\n"
        "      await new Promise((r) => setTimeout(r, 120));\n"
        "    }\n"
        "    assert.equal(ready, true, 'Preview server did not become ready');\n"
        "    const htmlRes = await fetch(`${base}/`, { headers: { Connection: 'close' } });\n"
        "    assert.equal(htmlRes.status, 200);\n"
        "    const apiRes = await fetch(`${base}/api/portfolio`, { headers: { Connection: 'close' } });\n"
        "    assert.equal(apiRes.status, 200);\n"
        "    const badPost = await fetch(`${base}/api/contact`, { method: 'POST', headers: { 'Content-Type': 'application/json', Connection: 'close' }, body: JSON.stringify({ name: 'A' }) });\n"
        "    assert.equal(badPost.status, 400);\n"
        "    const okPost = await fetch(`${base}/api/contact`, { method: 'POST', headers: { 'Content-Type': 'application/json', Connection: 'close' }, body: JSON.stringify({ name: 'Sajal', email: 'sajal@example.com', message: 'Testing loopback portfolio contact endpoint.' }) });\n"
        "    assert.equal(okPost.status, 201);\n"
        "    const miss = await fetch(`${base}/does-not-exist`, { headers: { Connection: 'close' } });\n"
        "    assert.equal(miss.status, 404);\n"
        "  } finally {\n"
        "    if (child.exitCode === null) {\n"
        "      child.kill('SIGKILL');\n"
        "      await once(child, 'exit').catch(() => {});\n"
        "    }\n"
        "  }\n"
        "});\n"
    )

    return {
        "package.json": json.dumps({
            "name": safe_name,
            "version": "0.1.0",
            "private": True,
            "scripts": {
                "dev": "next dev",
                "build": "next build",
                "start": "next start",
                "preview": "node scripts/preview.mjs",
                "test": "node --test",
            },
            "dependencies": {
                "next": "^15.1.0",
                "react": "^19.0.0",
                "react-dom": "^19.0.0",
                "three": "^0.172.0",
            },
        }, indent=2),
        "next.config.mjs": "/** @type {import('next').NextConfig} */\nconst nextConfig = {};\nexport default nextConfig;\n",
        "src/lib/portfolio.mjs": portfolio_mjs,
        "src/app/api/portfolio/route.js": _NEXT_PORTFOLIO_ROUTE,
        "src/app/api/contact/route.js": _NEXT_CONTACT_ROUTE,
        "src/app/globals.css": css,
        "src/app/layout.js": (
            "import './globals.css';\n"
            f"export const metadata = {{\n"
            f"  title: {json.dumps(f'{final_owner} — {final_role} | 3D Portfolio')},\n"
            f"  description: {json.dumps(final_tagline)},\n"
            f"  openGraph: {{ title: {json.dumps(f'{final_owner} — 3D Portfolio')}, description: {json.dumps(final_tagline)}, type: 'website' }},\n"
            "};\n"
            "export default function RootLayout({ children }) {\n"
            "  return <html lang='en'><body>{children}</body></html>;\n"
            "}\n"
        ),
        "src/components/PortfolioHero3D.jsx": _build_next_hero_3d(tpl, final_accent),
        "src/components/PortfolioClient.jsx": _build_next_client_jsx(),
        "src/app/page.js": (
            "import PortfolioClient from '../components/PortfolioClient';\n"
            "import { PORTFOLIO_DATA } from '../lib/portfolio.mjs';\n\n"
            "export default function Page() {\n"
            "  return <PortfolioClient initialData={PORTFOLIO_DATA} />;\n"
            "}\n"
        ),
        "scripts/preview.mjs": _PREVIEW_SERVER_MJS,
        "preview/index.html": _build_preview_html(
            owner_name=final_owner,
            role=final_role,
            tagline=final_tagline,
            tpl=tpl,
            css=css,
            accent=final_accent,
        ),
        "tests/portfolio.test.mjs": test_mjs,
    }
