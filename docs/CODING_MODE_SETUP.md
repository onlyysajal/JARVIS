# SUKUNA Coding Mode — Setup & Usage Guide

Coding mode adds safe, local, workspace-bounded programming, IDE control, debugging, testing, language guides, and verifiable project-scoped learning directly inside SUKUNA without changing your existing AI model (`gemini-3.1-flash-live-preview`), voice (`Algenib`), chat history, wake word, UI, or non-coding tools.

## Components Added
- `core/coding_instructions.md` — Runtime coding-mode instructions loaded **once** when `coding_mode_enabled` is `true`.
- `core/coding_mode.py` — Workspace trust registry, symlink/junction-safe path guards, secret blocker, revision-aware diff/edit/reverse-patch engine, toolchain/project discovery, constrained `shell=False` task runner, owned-job cancellation, VS Code & Antigravity adapters, and prompt-injection detector.
- `core/coding_guides.py` — Retrievable guides for Python, Java, C, C++, JavaScript, TypeScript, Node.js, Next.js/React, Three.js/R3F, the Section 7B web practice spec, plus an extensible discovery registry (C#/.NET, Go, Rust, Kotlin, Swift, Dart/Flutter, PHP, Ruby, R, Scala, Lua, SQL, Bash, PowerShell, HTML/CSS, Vue, Angular, Svelte, React Native).
- `core/coding_lessons.py` — Project-scoped SQLite lesson store (`runtime/coding_lessons.sqlite3`) with toolchain-fingerprint invalidation, secret/path blocking, and `pending_practice` vs `verified` separation.
- `actions/coding_mode.py` — Auto-discovered SUKUNA tool exposing all structured coding operations.
- `.agents/skills/assistant-coding-check/SKILL.md` — Repeatable local verification procedure.
- `tests/test_coding_mode.py` — End-to-end tests covering the first working example, cross-language `second_distinct_max` challenge, security boundaries, cancellation, conflicts, lessons, IDE handling, and non-coding regression.

## How to Disable or Remove
- **Disable cleanly (keeps chat & voice active):**
  Ask SUKUNA *"coding mode band karo"*, call `coding_mode(action="set_enabled", enabled=false)`, or set `"coding_mode_enabled": false` in `config/api_keys.json`.
- **Disable persistent lessons only:**
  Call `coding_mode(action="lesson_enable", enabled=false)` (new lessons expire at shutdown).
- **Remove completely:**
  Delete `actions/coding_mode.py`, `core/coding_mode.py`, `core/coding_guides.py`, `core/coding_lessons.py`, `core/coding_instructions.md`, and remove the 8-line `[CODING_MODE_RUNTIME]` loader in `main.py`.

## Practice Commands
```powershell
python -m unittest tests\test_coding_mode.py -v
```
To run the Section 7B Next.js + Node.js + Three.js practice exercise later, install Node.js LTS first, create a separate trusted practice folder, register it via `coding_mode(action="register_workspace", ...)`, and inspect `coding_mode(action="guide", topic="section_7b_web_practice")`.

## 5 Commands You Can Try Immediately
1. `"Sukuna, VS Code mein practice project kholo. Python ka failing test pehle dikhao, phir bug fix karke dobara run karo."`
2. `"C aur C++ ka memory management difference samjhao. Koi command mat chalana."`
3. `"Sirf Python guide dikhao — mutable default bug kaise fix karte hain?"`
4. `"Antigravity mein mere project ka handoff banao."`
5. `"What did you learn from the last failed test?"`
