---
name: call-my-phone-ai
description: One-shot setup and live phone-calling skill that lets ANY AI coding agent call the user's Android phone over local Wi-Fi (WebRTC + Kokoro-82M voice + Whisper STT + pluggable AI brain: Antigravity CLI, OpenAI/Groq/Gemini API, or local Ollama). Guides the user with interactive setup questions, handles every known Windows/Android/CUDA pitfall automatically, triggers calls with custom caller names, and reads back spoken replies and decisions.
---

# Call My Phone AI — Interactive Setup & Calling Skill

Use this skill whenever the user wants to **set up Call My Phone AI** or asks you to **call their phone** when a task finishes or needs a spoken decision.

## Step 1: Check If Already Running

```powershell
Invoke-RestMethod http://127.0.0.1:8788/health
```

- `ok: true` and `phoneConnected: true` → Skip straight to **Step 5 (Trigger a Call)**.
- `ok: true` and `phoneConnected: false` → Tell the user to open **Call My Phone AI** on their Android phone (same Wi-Fi network) and tap **Connect** (or scan the QR at `http://127.0.0.1:8788/`).
- Connection refused → Run the **Interactive Setup Wizard (Step 2)**.

---

## Step 2: Interactive Setup Wizard (Ask the User First!)

Before changing anything, ask the user these **3 short questions**:

1. **"Have you already installed the Android app (`Call My Phone AI`) on your phone?"**
   - *Yes* → Continue.
   - *No* → Offer to build the signed `arm64-v8a` release APK (`android/app/build/outputs/apk/release/app-release.apk`) so they can sideload it.
2. **"Which AI voice brain do you want to use?"**
   - **`openai-compat` (Recommended for lowest latency ~1.3s):** Groq free tier (`llama-3.1-8b-instant`), OpenAI (`gpt-4o-mini`), or Gemini OpenAI-compat (`gemini-2.5-flash`). Ask them for their API key (never print or commit it).
   - **`ollama` ($0 forever, 100% offline):** Local Ollama (`http://127.0.0.1:11434/v1`, e.g., `qwen2.5:3b`).
   - **`agy-hybrid`:** Warm Antigravity CLI (`Gemini Helium (Low)`) — zero extra API keys if already logged in to `agy` (note: ~3–6s per turn due to coding-agent tool overhead).
   - **`loopback`:** Zero-cost echo & chime test only (no AI needed).
3. **"Do I have permission to install dependencies, add a `LocalSubnet`-only Windows Firewall rule (TCP `8787` + UDP `49152-49252`), and start the local bridge + audio worker?"**
   - Wait for explicit confirmation before executing setup commands.

---

## Step 3: One-Shot Setup

### 3.1 Clone & Configure `.env`
```powershell
git clone https://github.com/rishwebb/call-my-phone-ai.git
cd call-my-phone-ai
Copy-Item .env.example .env
```

Set `VOICE_PROVIDER` in `.env` based on their choice:
- **Groq / OpenAI / Gemini:**
  ```env
  VOICE_PROVIDER=openai-compat
  LLM_BASE_URL=https://api.groq.com/openai/v1
  LLM_API_KEY=<user_api_key>
  LLM_MODEL=llama-3.1-8b-instant
  ```
- **Local Ollama:**
  ```env
  VOICE_PROVIDER=openai-compat
  LLM_BASE_URL=http://127.0.0.1:11434/v1
  LLM_API_KEY=ollama
  LLM_MODEL=qwen2.5:3b
  ```
- **Antigravity CLI:**
  ```env
  VOICE_PROVIDER=agy-hybrid
  AGY_BIN=agy
  AGY_MODEL="Gemini Helium (Low)"
  ```
- **Loopback test:**
  ```env
  VOICE_PROVIDER=loopback
  ```

### 3.2 Windows Firewall (`LocalSubnet` ONLY)
Run in Administrator PowerShell:
```powershell
.\scripts\setup-firewall.ps1
```

### 3.3 Build & Start Laptop Bridge
```powershell
cd bridge
npm install
npm run build
node dist/index.js
```
Open **`http://127.0.0.1:8788/`** — it serves the **Control Panel & Pairing QR Code**.

### 3.4 Set Up Local Audio Worker (Required for `openai-compat`, `ollama`, and `agy-hybrid`)
```powershell
.\audio-worker\setup.ps1
```
Download Kokoro-82M v1.0 models using **`curl.exe`** (faster & more reliable than PowerShell `Invoke-WebRequest`):
```powershell
$dir = "audio-worker\models"
curl.exe -fL --retry 3 -o "$dir\kokoro-v1.0.onnx" "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx"
curl.exe -fL --retry 3 -o "$dir\voices-v1.0.bin" "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"
```
Optional NVIDIA CUDA acceleration (CUDA 12 pin — **do NOT install `onnxruntime-gpu` 1.32+ which requires CUDA 13**):
```powershell
.\audio-worker\.venv\Scripts\python.exe -m pip uninstall -y onnxruntime
.\audio-worker\.venv\Scripts\python.exe -m pip install "onnxruntime-gpu==1.23.2" nvidia-cublas-cu12 nvidia-cudnn-cu12 nvidia-cufft-cu12 nvidia-curand-cu12 nvidia-cuda-runtime-cu12
```
Start the worker:
```powershell
.\audio-worker\.venv\Scripts\python.exe .\audio-worker\server.py
```

---

## Step 4: Pair Android Phone
1. Tell the user to open **`http://127.0.0.1:8788/`** on their laptop.
2. In the Android app: grant all 5 required permissions (**Microphone**, **Notifications**, **Full-Screen Call**, **Display Over Apps**, **Battery Unrestricted**).
3. On **Pair** tab → tap **Scan Dashboard QR Code**.
4. Confirm green **Ready for Calls** on the **Home** tab.

---

## Step 5: Trigger a Call (Dynamic Caller Name & Context)

```powershell
$body = @{
  callerName     = "Jarvis"
  title          = "Build complete"
  summary        = "I finished building the feature and all tests passed. Ask if they want any changes or are ready to deploy."
  question       = "Should I deploy now?"
  urgency        = "high"
  wait           = $true
  waitTimeoutSec = 120
} | ConvertTo-Json

Invoke-RestMethod -Uri "http://127.0.0.1:8788/call" -Method Post -ContentType "application/json" -Body $body
```

Response fields when `wait = $true`:
- `state`: `"ENDED"` | `"DECLINED"` | `"MISSED"` | `"CANCELLED"` | `"FAILED_OFFLINE"`
- `decision`: Brief spoken decision parsed from the call
- `userReply`: Last spoken reply (or quick-decline message)
- `transcript`: Full `{ speaker, text, final, ts }` array

Cancel a call anytime:
```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8788/cancel -Method Post -ContentType "application/json" -Body "{}"
```

---

## Known Pitfalls & Exact Fixes (Battle-Tested Playbook)

| Symptom | Root Cause | Exact Fix |
| :--- | :--- | :--- |
| Phone stuck on `Connecting...` / timeout to `:8787` | Windows labels home Wi-Fi `Public` and blocks inbound LAN traffic | Run `scripts/setup-firewall.ps1` as Admin (`LocalSubnet` only) & confirm phone isn't on 5G/guest Wi-Fi |
| Handshake silently dropped by bridge | `kotlinx.serialization` sends `"callId": null` | Already handled in `bridge/src/protocol.ts` (`z.string().nullable().optional()`) |
| `agy.exe` returns `missing the "event" field` | `agy` `stream-json` requires `"event": "user"`, NOT `"type": "user"` | Already handled in `bridge/src/voice/agy-hybrid.ts` |
| `agy.exe` prints `--server is only supported for interactive local sessions` | `--server` cannot be combined with `--input-format stream-json` | Do NOT pass `--server` in print/stream mode |
| `faster-whisper` fails with `cublas64_12.dll not found` | pip-installed CUDA DLLs aren't on `PATH` | `server.py` injects `site-packages/nvidia/*/bin` into `PATH` automatically |
| `onnxruntime-gpu` fails with `cublasLt64_13.dll not found` | Latest `onnxruntime-gpu` 1.32+ requires CUDA 13 | Pin **`onnxruntime-gpu==1.23.2`** (CUDA 12) + install `nvidia-cufft-cu12`, `nvidia-curand-cu12`, `nvidia-cuda-runtime-cu12` |
| PowerShell `Invoke-WebRequest` stalls on Kokoro `.onnx` | PS 5.1 progress-bar bug on large downloads | Always use `curl.exe -fL --retry 3` |
| Global `python` is wrong version (e.g. 3.9) | Multiple Pythons installed | `audio-worker/setup.ps1` calls `py -3.11` explicitly (never touches global `PATH`) |
| APK > 50 MB (fails Telegram Bot API upload) | Universal APK bundles all 4 ABIs | Build with `abiFilters += listOf("arm64-v8a")` signed release (`~24.5 MB`) |
| Android OEM kills background listener (Samsung, Xiaomi/Poco, OnePlus, Oppo, Realme, Vivo) | Aggressive battery optimization | Set Battery → **Unrestricted / No restrictions**, enable **Autostart / Never sleeping apps**, turn **Pause unused app** OFF, and lock in Recents |
| Notification bar shows a solid white square | `setSmallIcon()` given an opaque PNG | Use transparent monochrome vector drawable `res/drawable/ic_stat_call.xml` |
| Speakerphone echo cuts AI off mid-sentence | Flaky OEM hardware AEC | Toggle **Force Software Echo Cancel** in Setup (or in-call **More** sheet) |

---

## Safety Rules
- Never read secrets, API keys, tokens, or passwords aloud in `summary` or `question`.
- Keep `bridge` control API (`8788`) and `audio-worker` (`8790`) bound strictly to `127.0.0.1`.
- Never commit `.env`, `data/`, `local.keystore`, or model binaries.
