"""Dedicated 3D Web Development Knowledge Module for SUKUNA.

Covers professional visual design, cinematic cameras, physically based lighting &
materials, interactive 3D models & picking, Next.js App Router + React Three Fiber
compatibility, responsive layout, performance optimization for mid/low-RAM laptops,
accessibility, debugging checklists, and official documentation links.
"""

from __future__ import annotations

import re
from typing import Any

TOPICS: dict[str, dict[str, Any]] = {
    "visual_design": {
        "title": "Professional 3D Visual Design & Responsive Layout",
        "principles": [
            "Pick a restrained palette: 1 dark/neutral canvas, 1 surface tone, 1 accent light/CTA, crisp high-contrast text.",
            "Give the 3D hero generous negative space (55-70% canvas area on desktop, stacked cleanly above copy on mobile <=768px).",
            "Typography: strong display heading + readable body (14-16px min) + subtle monospace metadata.",
            "Never trap the user in full-viewport scroll hijacking; keep clear CTA buttons and visible keyboard focus rings.",
            "Respect `@media (prefers-reduced-motion: reduce)` by halting continuous orbit/float motion.",
        ],
        "breakpoints": {"mobile": "390x844", "tablet": "768x1024", "desktop": "1280x720+"},
        "docs": "https://threejs.org/manual/pages/responsive.html",
    },
    "camera": {
        "title": "Cinematic Camera Movements & Framing",
        "principles": [
            "Use FOV 35-48 deg for product viewers (minimal distortion) and 50-62 deg for architectural/wide scenes.",
            "Keep safe clip planes (`near: 0.1, far: 100`) — huge ratios cause Z-fighting.",
            "Damp camera transitions smoothly with exponential lerp (`1 - Math.exp(-lambda * dt)`) using elapsed delta seconds.",
            "Combine subtle pointer parallax or scroll-linked camera rig with clean reset/focus buttons.",
            "Always update `camera.aspect = w / h; camera.updateProjectionMatrix();` inside `ResizeObserver` / resize handler.",
        ],
        "snippet": (
            "const alpha = 1 - Math.exp(-5 * dt);\n"
            "camera.position.lerp(targetPos, alpha);\n"
            "camera.lookAt(targetLook);"
        ),
        "docs": "https://threejs.org/docs/#api/en/cameras/PerspectiveCamera",
    },
    "lighting": {
        "title": "Realistic 3-Point Lighting & Tone Mapping",
        "principles": [
            "Use 3-point studio lighting: strong Key directional light (warm/accent), soft Fill light (cool/low), Rim backlight for silhouette separation.",
            "Add subtle HemisphereLight (sky vs ground bounce) so dark faces never crush into pure flat black.",
            "Enable `renderer.toneMapping = THREE.ACESFilmicToneMapping`, `toneMappingExposure = 1.0..1.15`, and `outputColorSpace = THREE.SRGBColorSpace`.",
            "Keep real-time shadow maps minimal on low-RAM/integrated GPUs (`shadowMap.enabled` off unless needed; prefer soft fake contact-shadow planes).",
        ],
        "snippet": (
            "renderer.toneMapping = THREE.ACESFilmicToneMapping;\n"
            "renderer.toneMappingExposure = 1.08;\n"
            "renderer.outputColorSpace = THREE.SRGBColorSpace;"
        ),
        "docs": "https://threejs.org/manual/pages/lights.html",
    },
    "materials": {
        "title": "PBR Materials, Textures & Procedural Geometry",
        "principles": [
            "Prefer `MeshStandardMaterial` (metalness/roughness) or `MeshPhysicalMaterial` (clearcoat/transmission sparingly).",
            "Mark albedo/color textures `SRGBColorSpace`; leave normal/roughness/metalness maps linear.",
            "Build procedural fallback meshes so sites always render cleanly with zero broken external GLTF URLs.",
            "Reuse shared geometries/materials across repeated meshes and dispose only owned resources on unmount.",
        ],
        "docs": "https://threejs.org/docs/#api/en/materials/MeshStandardMaterial",
    },
    "interaction": {
        "title": "Interactive 3D Models, Raycasting & Accessibility",
        "principles": [
            "Convert pointer coords from exact `canvas.getBoundingClientRect()` bounds (`[-1, 1]` NDC) for accurate picking.",
            "Provide pointer hover cursor feedback, selection highlight (emissive/scale/color), AND an equivalent keyboard-accessible DOM button list.",
            "Handle WebGL unavailable/context-lost gracefully with a usable non-WebGL product/content UI.",
            "For GLTF/GLB assets, check load progress, missing-file error boundary, and consistent unit scale.",
        ],
        "docs": "https://threejs.org/docs/pages/Raycaster",
    },
    "r3f_nextjs": {
        "title": "Next.js App Router + React Three Fiber (R3F) Patterns",
        "principles": [
            "React 19 requires `@react-three/fiber` v9+ (`@react-three/drei` v10+); React 18 uses R3F v8.",
            "Put `<Canvas>` inside a small `'use client'` component; read `window`/DPR only after mount to avoid hydration errors.",
            "If using `next/dynamic(..., { ssr: false })` in App Router, place it inside a Client Component (not a Server Component).",
            "In R3F, animate inside `useFrame((_, delta) => ...)` using refs — NEVER call React `setState` every frame.",
            "Keep API data fetching & secrets inside Next.js Route Handlers (`export const runtime = 'nodejs'`) or Server Components.",
        ],
        "docs": "https://r3f.docs.pmnd.rs/api/hooks",
    },
    "performance": {
        "title": "Smooth 60 FPS & Low-RAM Laptop Optimization",
        "principles": [
            "Cap pixel ratio: `Math.min(window.devicePixelRatio || 1, 2)` (use `1.5` max on integrated GPUs like Intel HD 520).",
            "Pause or throttle `requestAnimationFrame` when tab is hidden (`visibilitychange`) or canvas scrolled off-screen.",
            "Avoid allocating `new THREE.Vector3()` / `new THREE.Color()` inside animation loops — reuse module/ref scratch vectors.",
            "Dispose geometries, materials, textures, listeners, `ResizeObserver`, and `renderer.dispose()` in effect cleanup.",
            "Avoid running heavy post-processing bloom passes or multiple simultaneous WebGL contexts on 4 GB RAM machines.",
        ],
        "docs": "https://threejs.org/manual/pages/cleanup.html",
    },
    "debugging": {
        "title": "3D Web Debugging Playbook",
        "blank_canvas_checklist": [
            "1. Container has non-zero width & height before renderer init (`el.clientWidth > 0 && el.clientHeight > 0`).",
            "2. WebGL context succeeded (catch constructor error & check `webglcontextlost`).",
            "3. Camera is pulled back, looking at `(0,0,0)`, with sane `near`/`far` planes.",
            "4. Lights exist for `MeshStandardMaterial`/`MeshPhysicalMaterial` (unlit looks pure black).",
            "5. Animation loop actually calls `renderer.render(scene, camera)`.",
            "6. No React StrictMode double-mount leaking extra `<canvas>` elements (clear & dispose on cleanup).",
            "7. Check browser console errors & failed `/api/*` or `.glb` network requests.",
        ],
        "docs": "https://nextjs.org/docs/app/getting-started/server-and-client-components",
    },
}

OFFICIAL_DOCS: dict[str, str] = {
    "threejs_scene": "https://threejs.org/manual/pages/creating-a-scene.html",
    "threejs_responsive": "https://threejs.org/manual/pages/responsive.html",
    "threejs_cleanup": "https://threejs.org/manual/pages/cleanup.html",
    "threejs_raycaster": "https://threejs.org/docs/pages/Raycaster",
    "r3f_hooks": "https://r3f.docs.pmnd.rs/api/hooks",
    "r3f_install": "https://r3f.docs.pmnd.rs/getting-started/installation",
    "nextjs_client_server": "https://nextjs.org/docs/app/getting-started/server-and-client-components",
    "nextjs_routes": "https://nextjs.org/docs/app/getting-started/route-handlers",
    "nextjs_lazy": "https://nextjs.org/docs/app/guides/lazy-loading",
    "react_effects": "https://react.dev/reference/react/useEffect",
    "nodejs_test": "https://nodejs.org/api/test.html",
}

_SYMPTOM_MAP: list[tuple[str, str, list[str]]] = [
    ("blank|black|empty canvas|nothing showing", "debugging", [
        "Check non-zero container size before `renderer.setSize`.",
        "Confirm lights are added (PBR materials look black without light).",
        "Verify camera position/lookAt and `renderer.render(scene, camera)` runs.",
        "Check DevTools console for WebGL or asset 404 errors.",
    ]),
    ("stretch|distort|aspect|resize", "camera", [
        "Update `camera.aspect = w / h; camera.updateProjectionMatrix();` and `renderer.setSize(w, h)` on resize.",
        "Use `ResizeObserver` on the canvas container (not only `window.resize`).",
    ]),
    ("hydration|window is not defined|ssr|mismatch", "r3f_nextjs", [
        "Add `'use client'` at the top of the viewer component.",
        "Move `window`, `document`, `devicePixelRatio`, and `WebGLRenderer` creation into `useEffect`.",
        "Keep `next/dynamic(..., { ssr: false })` inside a Client Component in App Router.",
    ]),
    ("duplicate canvas|two canvas|leak|memory|remount|lag|slow|fps", "performance", [
        "Cancel `requestAnimationFrame`, remove listeners, dispose geometries/materials/renderer, and clear container DOM in `useEffect` cleanup.",
        "Cap DPR to `Math.min(devicePixelRatio || 1, 1.5)` on integrated GPUs and reuse scratch `Vector3` objects outside the loop.",
    ]),
    ("click|pick|raycast|select|hover", "interaction", [
        "Compute NDC using `renderer.domElement.getBoundingClientRect()` (NOT `window.innerWidth`).",
        "Keep an equivalent keyboard-accessible DOM list synced with `selected` state.",
    ]),
    ("peer dep|react 19|r3f|fiber|version conflict", "r3f_nextjs", [
        "Match React 19 with `@react-three/fiber@^9` and `@react-three/drei@^10`.",
        "Match React 18 with `@react-three/fiber@^8` and `@react-three/drei@^9`.",
    ]),
]


def list_web3d_topics() -> list[str]:
    return sorted(TOPICS.keys())


def get_web3d_topic(topic: str = "") -> dict[str, Any]:
    key = str(topic or "").strip().lower()
    if not key:
        return {"ok": True, "topics": list_web3d_topics(), "official_docs": OFFICIAL_DOCS}
    aliases = {
        "design": "visual_design", "ui": "visual_design", "ux": "visual_design",
        "cam": "camera", "orbit": "camera", "scroll": "camera",
        "light": "lighting", "lights": "lighting", "shadow": "lighting",
        "mat": "materials", "pbr": "materials", "texture": "materials", "gltf": "materials",
        "pick": "interaction", "raycast": "interaction", "a11y": "interaction",
        "r3f": "r3f_nextjs", "fiber": "r3f_nextjs", "next": "r3f_nextjs", "hydration": "r3f_nextjs",
        "perf": "performance", "fps": "performance", "opt": "performance", "optimize": "performance",
        "debug": "debugging", "blank": "debugging",
    }
    norm = aliases.get(key, key)
    if norm not in TOPICS:
        return {"ok": False, "error": f"Unknown 3D web topic '{topic}'.", "available": list_web3d_topics()}
    return {"ok": True, "topic": norm, **TOPICS[norm]}


def diagnose_3d_symptom(symptom: str) -> dict[str, Any]:
    s = str(symptom or "").strip()
    if not s:
        return {"ok": False, "error": "Provide a symptom description (e.g. 'blank canvas', 'hydration error')."}
    hits: list[dict[str, Any]] = []
    for pat, topic, fixes in _SYMPTOM_MAP:
        if re.search(pat, s, re.IGNORECASE):
            hits.append({"topic": topic, "checks": fixes, "docs": TOPICS[topic].get("docs", "")})
    if not hits:
        return {
            "ok": True,
            "matched": False,
            "fallback_checklist": TOPICS["debugging"]["blank_canvas_checklist"],
            "official_docs": OFFICIAL_DOCS,
        }
    return {"ok": True, "matched": True, "diagnosis": hits}


def _major(ver: str) -> int | None:
    m = re.search(r"(\d+)", str(ver or ""))
    return int(m.group(1)) if m else None


def check_r3f_compat(react_version: str, r3f_version: str, drei_version: str = "") -> dict[str, Any]:
    """Verify React <-> @react-three/fiber <-> @react-three/drei compatibility."""
    rm = _major(react_version)
    fm = _major(r3f_version)
    dm = _major(drei_version) if drei_version else None
    issues: list[str] = []
    if rm is None or fm is None:
        return {"ok": False, "error": "Provide valid version strings for react and @react-three/fiber."}
    if rm >= 19 and fm < 9:
        issues.append(f"React {rm} requires @react-three/fiber v9+ (found v{fm}).")
    if rm == 18 and fm >= 9:
        issues.append(f"React 18 requires @react-three/fiber v8 (found v{fm}, which targets React 19).")
    if dm is not None:
        if rm >= 19 and dm < 10:
            issues.append(f"React {rm} recommends @react-three/drei v10+ (found v{dm}).")
        if rm == 18 and dm >= 10:
            issues.append(f"React 18 recommends @react-three/drei v9 (found v{dm}).")
    return {
        "ok": len(issues) == 0,
        "compatible": len(issues) == 0,
        "react_major": rm,
        "r3f_major": fm,
        "drei_major": dm,
        "issues": issues,
        "recommended": (
            {"react": "^19.0.0", "@react-three/fiber": "^9.0.0", "@react-three/drei": "^10.0.0", "three": "^0.172.0"}
            if rm >= 19
            else {"react": "^18.3.1", "@react-three/fiber": "^8.17.10", "@react-three/drei": "^9.114.0", "three": "^0.169.0"}
        ),
        "docs": OFFICIAL_DOCS["r3f_install"],
    }
