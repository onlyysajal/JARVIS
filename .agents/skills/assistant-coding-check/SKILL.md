---
name: assistant-coding-check
description: Run SUKUNA's local coding-mode verification suite, cross-language practice checks, and regression checks without modifying unrelated files or installing unapproved toolchains.
---

# Assistant Coding Check

1. Run SUKUNA's coding-mode automated suite:
   ```powershell
   python -m unittest tests\test_coding_mode.py -v
   ```
2. Verify existing local voice and action discovery tests still pass:
   ```powershell
   python -m unittest tests\test_local_voice_acceptance.py -v
   ```
3. Report each language/IDE separately as `live_pass`, `live_fail`, `missing_prerequisite`, `simulated`, or `blocked`. Never claim a missing compiler passed or auto-install toolchains without explicit approval.
4. Keep raw secrets (`.env`, `api_keys.json`, tokens) out of logs, outputs, and summaries.
