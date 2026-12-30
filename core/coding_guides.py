"""Extensible language and framework knowledge library for SUKUNA coding mode.

Separates language, runtime, framework, and build tool. Each entry provides:
  • manifest/extension discovery signals
  • conditional run/build/test commands (never executed blindly)
  • concise teaching notes, common failure modes, and a minimal exercise
  • version-check official documentation link
"""

from __future__ import annotations

from typing import Any

GUIDES: dict[str, dict[str, Any]] = {
    "python": {
        "language": "Python",
        "manifests": ["pyproject.toml", "requirements.txt", "setup.py", "Pipfile", "pytest.ini"],
        "extensions": [".py", ".pyi"],
        "prereq": ["python"],
        "commands": {
            "test_unittest": "<python> -m unittest discover",
            "test_pytest": "<python> -m pytest",
            "check_syntax": "<python> -m py_compile <file>",
        },
        "concepts": [
            "Value vs reference semantics, mutable defaults, shallow vs deep copy",
            "Collections, comprehensions, generators, context managers (`with`)",
            "Type hints, packaging, import roots, virtual environments",
            "Exceptions, async I/O (`asyncio`), cancellation, resource cleanup",
        ],
        "debugging": [
            "Verify interpreter & venv match across editor, runner, and debugger.",
            "Check import roots (`sys.path`, package `__init__.py`) before adding deps.",
            "Look for blocking I/O on the event loop or leaked file/socket handles.",
        ],
        "exercise": (
            "Fix a mutable default argument (`def add_item(x, bucket=[])`) and prove two calls "
            "are independent; then add cancellation to a local `asyncio` task without freezing the app."
        ),
        "docs": "https://docs.python.org/3/library/venv.html",
    },
    "java": {
        "language": "Java",
        "manifests": ["pom.xml", "build.gradle", "build.gradle.kts", "mvnw.cmd", "gradlew.bat"],
        "extensions": [".java"],
        "prereq": ["java", "javac"],
        "commands": {
            "maven_test": ".\\mvnw.cmd test",
            "gradle_test": ".\\gradlew.bat test",
            "standalone_compile": "javac -d out Main.java",
            "standalone_run": "java -cp out Main",
        },
        "concepts": [
            "Classes, interfaces, composition over inheritance, generics",
            "Collections (`equals`/`hashCode`), streams, checked exceptions",
            "Try-with-resources ownership, concurrency, JUnit testing",
        ],
        "debugging": [
            "Never compare `String` content with `==`; use `.equals(...)`.",
            "Diagnose classpath, package declarations, dependency scope, and JDK version mismatch.",
        ],
        "exercise": (
            "Build a duplicate-safe inventory index tested with distinct `new String(\"SKU\")` "
            "objects of equal value, missing keys, and repeated inserts."
        ),
        "docs": "https://docs.oracle.com/en/java/javase/21/docs/specs/man/javac.html",
    },
    "c": {
        "language": "C",
        "manifests": ["CMakeLists.txt", "Makefile", "meson.build"],
        "extensions": [".c", ".h"],
        "prereq": ["gcc", "clang", "cl"],
        "commands": {
            "gcc_build": "gcc -std=c17 -Wall -Wextra -Wpedantic -g main.c -o app.exe",
            "msvc_build": "cl /std:c17 /W4 /Zi main.c /Fe:app.exe",
        },
        "concepts": [
            "Arrays, pointer lifetimes, `size_t`, structs, ownership",
            "Allocation failure checks, cleanup paths, file I/O, UB avoidance",
            "Separate compilation vs linking diagnostics",
        ],
        "debugging": [
            "Inspect compiler warnings (`-Wall -Wextra -Wpedantic`) and linker errors separately.",
            "Check buffer bounds, null termination, and freed/dangling pointers.",
        ],
        "exercise": (
            "Write a bounded line reader verifying empty line, exact fit, one byte too long, "
            "EOF without newline, and invalid input — proving null termination and cleanup."
        ),
        "docs": "https://gcc.gnu.org/onlinedocs/gcc/Warning-Options.html",
    },
    "cpp": {
        "language": "C++",
        "manifests": ["CMakeLists.txt", "CMakePresets.json", "vcpkg.json"],
        "extensions": [".cpp", ".cc", ".cxx", ".hpp", ".hh"],
        "prereq": ["g++", "clang++", "cl"],
        "commands": {
            "gpp_build": "g++ -std=c++20 -Wall -Wextra -Wpedantic -g main.cpp -o app.exe",
            "cmake_test": "ctest --test-dir build --output-on-failure",
        },
        "concepts": [
            "RAII, value semantics, references, smart pointers, move semantics",
            "STL algorithms, iterator validity, templates, concurrency",
        ],
        "debugging": [
            "Never use an iterator after `erase` without capturing the returned iterator (or use `std::erase`).",
            "Check linker undefined references and CMake build-dir/config mismatches.",
        ],
        "exercise": (
            "Erase repeated values from a `std::vector` safely across adjacent, no-match, "
            "all-match, and empty cases; explain time complexity."
        ),
        "docs": "https://learn.microsoft.com/en-us/cpp/build/reference/compiler-options",
    },
    "javascript": {
        "language": "JavaScript",
        "manifests": ["package.json", "jsconfig.json"],
        "extensions": [".js", ".mjs", ".cjs", ".jsx"],
        "prereq": ["node"],
        "commands": {
            "node_test": "node --test",
            "npm_test": "npm test",
        },
        "concepts": [
            "Scope, closures, `this` binding, promises, event-loop ordering",
            "ESM vs CommonJS boundaries, `AbortController` cancellation, DOM events",
        ],
        "debugging": [
            "Separate browser, worker, and Node runtimes — never confuse Java with JavaScript.",
            "Run lint, type-check, and tests separately; bundling does not run all three.",
        ],
        "exercise": (
            "Fix a search box race where an older async response arrives last; abort stale "
            "requests without surfacing a false error."
        ),
        "docs": "https://nodejs.org/api/packages.html",
    },
    "typescript": {
        "language": "TypeScript",
        "manifests": ["tsconfig.json", "package.json"],
        "extensions": [".ts", ".tsx", ".mts", ".cts"],
        "prereq": ["node"],
        "commands": {
            "typecheck": "npx --no-install tsc --noEmit",
            "npm_test": "npm test",
        },
        "concepts": [
            "Strict mode, narrowing, discriminated unions, generics, `unknown` validation",
            "Runtime schema checks before narrowing untrusted payloads",
        ],
        "debugging": [
            "Never suppress errors with `as any` or `@ts-ignore`; narrow via runtime guards.",
            "Check `moduleResolution`, path aliases, and `tsconfig.json` `include` scope.",
        ],
        "exercise": (
            "Validate an `unknown` JSON payload into a discriminated union with strict mode on "
            "and zero unsafe casts."
        ),
        "docs": "https://www.typescriptlang.org/docs/handbook/compiler-options.html",
    },
    "nodejs": {
        "language": "Node.js",
        "manifests": ["package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock"],
        "extensions": [".js", ".mjs", ".cjs", ".ts"],
        "prereq": ["node"],
        "commands": {
            "node_test": "node --test",
            "npm_test": "npm test",
        },
        "concepts": [
            "Event loop, nonblocking I/O, streams & backpressure, HTTP routing",
            "JSON validation, sanitized 500 errors, timeouts, graceful shutdown",
        ],
        "debugging": [
            "Check ESM/CJS mismatch (`\"type\": \"module\"`), Node version engines, and lifecycle scripts.",
            "Keep stack traces out of HTTP responses; always close loopback test servers in `finally`.",
        ],
        "exercise": (
            "Build a read-only loopback API testing valid 200, invalid query 400, missing 404, "
            "and sanitized 500, closing only its own server even on assertion failure."
        ),
        "docs": "https://nodejs.org/api/test.html",
    },
    "nextjs": {
        "language": "Next.js & React",
        "manifests": ["next.config.js", "next.config.mjs", "next.config.ts"],
        "extensions": [".tsx", ".jsx", ".ts", ".js"],
        "prereq": ["node"],
        "commands": {
            "build": "npm run build",
            "lint": "npm run lint",
            "typecheck": "npx --no-install tsc --noEmit",
        },
        "concepts": [
            "App Router vs Pages Router, Server vs Client Components, serializable props",
            "Route handlers, loading/error states, caching/revalidation, hydration safety",
            "Use `next/dynamic(..., { ssr: false })` only inside a Client Component",
        ],
        "debugging": [
            "Hydration errors: move `window`/dimension reads into `useEffect` after mount.",
            "Never migrate routers during an unrelated bug fix; keep secrets server-side only.",
            "Run typecheck, lint, test, and build separately; mark browser checks pending if no browser.",
        ],
        "exercise": (
            "Section 7B Product Viewer (separate trusted practice workspace): `GET /api/products` "
            "returning cube/sphere/cone in paise (`?id=cube`, 400 empty, 404 unknown, sanitized 500) "
            "plus interactive client viewer with loading, error, retry, keyboard selection, and INR display."
        ),
        "docs": "https://nextjs.org/docs/app/getting-started/server-and-client-components",
    },
    "threejs": {
        "language": "Three.js & React Three Fiber",
        "manifests": ["package.json"],
        "extensions": [".js", ".ts", ".jsx", ".tsx", ".glsl"],
        "prereq": ["node"],
        "commands": {
            "build": "npm run build",
        },
        "concepts": [
            "Scene, geometry, material, mesh, camera, lights, consistent unit scale",
            "Resize container + projection matrix, cap DPR, delta-seconds animation loop",
            "Raycaster picking from canvas bounds, WebGL fallback, reduced motion",
            "Clean up owned listeners, observers, geometries, materials, textures, renderer",
        ],
        "debugging": [
            "Blank canvas checklist: canvas size > 0, WebGL context, camera pos/near/far, "
            "render calls, visibility, lights, materials, failed asset requests.",
            "Check canvas count and active callbacks across 3 mount/unmount cycles.",
        ],
        "exercise": (
            "Fix aspect-ratio stretch after resize and verify no duplicate canvases or leaked "
            "RAF loops across three remounts; provide an accessible non-WebGL list fallback."
        ),
        "docs": "https://threejs.org/manual/pages/creating-a-scene.html",
    },
    "section_7b_web_practice": {
        "language": "Full-Stack Practice (Node.js + Next.js + Three.js)",
        "manifests": ["package.json", "next.config.mjs"],
        "extensions": [".ts", ".tsx", ".js"],
        "prereq": ["node", "npm"],
        "commands": {
            "build": "npm run build",
            "test": "npm test",
        },
        "concepts": [
            "Three procedural objects (Cube ₹1,299.00, Sphere ₹850.00, Cone ₹450.00)",
            "GET /api/products returning {\"items\":[{\"id\":\"cube\",\"name\":\"Cube\",\"pricePaise\":129900},...]}",
            "Query handling: ?id=cube -> single item array; empty id -> 400; unknown -> 404; failure -> sanitized 500",
            "Pointer picking + keyboard-accessible list select the same item",
            "Loading, error, retry, empty, and non-WebGL accessible states",
        ],
        "debugging": [
            "Keep product lookup decoupled from HTTP handler; confine failure simulation to tests.",
            "Verify refresh, narrow & desktop viewports, resize, retry, no-WebGL, and unmount cleanup.",
        ],
        "exercise": (
            "Run ONLY in an explicitly selected, trusted practice workspace — never inside SUKUNA's "
            "production UI. Mark browser checks pending whenever Playwright/Chromium or Node is unavailable."
        ),
        "docs": "https://nextjs.org/docs/app/getting-started/route-handlers",
    },
    "portfolio_3d": {
        "language": "3D Portfolio Websites (Node.js + Next.js + Three.js)",
        "manifests": ["package.json", "next.config.mjs", "scripts/preview.mjs"],
        "extensions": [".js", ".jsx", ".mjs", ".html", ".css"],
        "prereq": ["node", "npm"],
        "commands": {
            "preview": "npm run preview",
            "test": "npm test",
            "build": "npm run build",
        },
        "concepts": [
            "Section rhythm: sticky header -> hero + 3D centerpiece -> filterable case studies -> capabilities -> timeline -> validated contact form -> footer",
            "Two tailored templates: portfolio-creative (obsidian/crimson crystalline hero) and portfolio-minimal (slate/cyan architectural lattice)",
            "APIs: GET /api/portfolio?category=... and POST /api/contact with field validation + honeypot spam guard",
            "SEO metadata, skip link, WCAG AA contrast, Escape-closable ARIA modal, DPR <= 1.5, reduced motion, full GPU disposal",
        ],
        "debugging": [
            "Use coding_mode(action='portfolio_audit') to verify all 13 quality gates.",
            "Use coding_mode(action='portfolio_preview_test') to test desktop & mobile viewports, filters, modal, contact form, and console errors in installed Edge/Chrome.",
        ],
        "exercise": (
            "Scaffold a creative portfolio, pass node --test + live Edge/Chrome preview check, "
            "record a verified lesson, then build a distinct systems-engineer portfolio after restart."
        ),
        "docs": "https://nextjs.org/docs/app/getting-started/metadata-and-og-images",
    },
}

# Extensible discovery registry for additional languages & technologies.
EXTRA_STACK_REGISTRY: dict[str, dict[str, Any]] = {
    "csharp": {"manifests": ["*.csproj", "*.sln"], "extensions": [".cs"], "test": "dotnet test", "prereq": ["dotnet"]},
    "go": {"manifests": ["go.mod"], "extensions": [".go"], "test": "go test ./...", "prereq": ["go"]},
    "rust": {"manifests": ["Cargo.toml"], "extensions": [".rs"], "test": "cargo test", "prereq": ["cargo", "rustc"]},
    "kotlin": {"manifests": ["build.gradle.kts"], "extensions": [".kt", ".kts"], "test": ".\\gradlew.bat test", "prereq": ["java"]},
    "swift": {"manifests": ["Package.swift"], "extensions": [".swift"], "test": "swift test", "prereq": ["swift"]},
    "dart_flutter": {"manifests": ["pubspec.yaml"], "extensions": [".dart"], "test": "flutter test", "prereq": ["dart", "flutter"]},
    "php": {"manifests": ["composer.json"], "extensions": [".php"], "test": "vendor/bin/phpunit", "prereq": ["php"]},
    "ruby": {"manifests": ["Gemfile"], "extensions": [".rb"], "test": "bundle exec rspec", "prereq": ["ruby"]},
    "r": {"manifests": ["DESCRIPTION"], "extensions": [".r", ".R"], "test": "Rscript -e \"testthat::test_local()\"", "prereq": ["Rscript"]},
    "scala": {"manifests": ["build.sbt"], "extensions": [".scala"], "test": "sbt test", "prereq": ["sbt"]},
    "lua": {"manifests": ["*.rockspec"], "extensions": [".lua"], "test": "busted", "prereq": ["lua"]},
    "sql": {"manifests": ["*.sql"], "extensions": [".sql"], "test": "Use disposable local SQLite/DB only — never live data", "prereq": []},
    "bash": {"manifests": [], "extensions": [".sh"], "test": "bash -n <script>", "prereq": ["bash"]},
    "powershell": {"manifests": ["*.psd1", "*.psm1"], "extensions": [".ps1"], "test": "Invoke-Pester", "prereq": ["powershell"]},
    "html_css": {"manifests": ["index.html"], "extensions": [".html", ".css", ".scss"], "test": "Inspect in browser + validate layout/contrast", "prereq": []},
    "vue": {"manifests": ["vite.config.ts", "nuxt.config.ts"], "extensions": [".vue"], "test": "npm test", "prereq": ["node"]},
    "angular": {"manifests": ["angular.json"], "extensions": [".ts", ".html"], "test": "npm test", "prereq": ["node"]},
    "svelte": {"manifests": ["svelte.config.js"], "extensions": [".svelte"], "test": "npm test", "prereq": ["node"]},
    "react_native": {"manifests": ["app.json", "metro.config.js"], "extensions": [".tsx", ".jsx"], "test": "npm test", "prereq": ["node"]},
}


def get_guide(topic: str) -> dict[str, Any]:
    """Return a concise retrievable language/framework guide by key or alias."""
    key = str(topic or "").strip().lower()
    aliases = {
        "py": "python", "js": "javascript", "ts": "typescript", "node": "nodejs",
        "next": "nextjs", "react": "nextjs", "r3f": "threejs", "three": "threejs",
        "c++": "cpp", "web": "section_7b_web_practice", "7b": "section_7b_web_practice",
        "cs": "csharp", "c#": "csharp", ".net": "csharp", "dotnet": "csharp",
        "flutter": "dart_flutter", "dart": "dart_flutter", "ps1": "powershell",
        "html": "html_css", "css": "html_css",
        "portfolio": "portfolio_3d", "3d_portfolio": "portfolio_3d", "portfolio3d": "portfolio_3d",
    }
    norm = aliases.get(key, key)
    if norm in GUIDES:
        return {"ok": True, "topic": norm, "status": "documented_guide", **GUIDES[norm]}
    if norm in EXTRA_STACK_REGISTRY:
        return {
            "ok": True,
            "topic": norm,
            "status": "discovery_only",
            "guide": EXTRA_STACK_REGISTRY[norm],
            "note": "Consult version-matched official docs before running project commands.",
        }
    return {
        "ok": False,
        "error": f"Unknown guide '{topic}'.",
        "available": sorted(list(GUIDES.keys()) + list(EXTRA_STACK_REGISTRY.keys())),
    }


def list_guides() -> dict[str, list[str]]:
    return {
        "full_guides": sorted(GUIDES.keys()),
        "discovery_registry": sorted(EXTRA_STACK_REGISTRY.keys()),
    }
