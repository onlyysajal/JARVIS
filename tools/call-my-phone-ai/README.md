<div align="center">

<img src="docs/assets/banner.png" alt="Call My Phone AI Banner" width="100%" />

<br /><br />

<img src="docs/assets/logo.png" alt="Call My Phone AI Logo" width="76" />

### Call My Phone AI

**When your AI coding agent finishes a task, it actually calls your Android phone.**

Zero phone numbers. Zero Twilio billing. Zero cloud audio relays.  
Direct peer-to-peer **WebRTC over your home Wi-Fi** — wideband audio, iOS-style translucent call UI, natural **Kokoro-82M** voice, and a portable **Agent Skill**.

[![License: MIT](https://img.shields.io/badge/License-MIT-10b981.svg)](LICENSE)
[![Android](https://img.shields.io/badge/Android-API%2026--35-3DDC84?logo=android&logoColor=white)](android/)
[![Node.js](https://img.shields.io/badge/Node.js-24+-339933?logo=node.js&logoColor=white)](bridge/)
[![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](audio-worker/)
[![WebRTC](https://img.shields.io/badge/WebRTC-LAN%20Direct-22d3ee)](bridge/src/webrtc/)

</div>

---

## Screenshots

<div align="center">

<img src="docs/assets/poster-call-smarter.png" alt="Call Smarter — Sleek Glass UI" width="100%" />

<br /><br />

| Incoming Call (Translucent Blur + Slide to Answer) | Active Call (Live AI Voice) |
| :---: | :---: |
| <img src="docs/assets/incoming-call.jpg" alt="Incoming Call UI — Jarvis calling with translucent blur and slide to answer" width="290" /> | <img src="docs/assets/active-call.jpg" alt="Active Call UI — Purple frosted screen with Audio, Mute, and End controls" width="290" /> |

</div>

---

## Why This Exists

Notifications are easy to miss when you step away from your desk. Phone numbers via Twilio/PSTN add carrier lag, narrowband audio, and per-minute bills.

**Call My Phone AI** turns your laptop into a local signaling + WebRTC + AI voice hub, and your Android phone into a thin ringing client:
- **\$0/min** — direct LAN WebRTC (Opus 48 kHz) over Wi-Fi.
- **Dynamic Caller Identity** — call as `Jarvis`, `Friday`, `Claude`, or any custom name + reason straight from your laptop or AI agent, with **no APK rebuild**.
- **iOS-Style Translucent Call UI** — smoked frosted blur-behind incoming call with **`slide to answer`**, transitioning to a purple frosted active-call screen with a 2×3 button grid (`Audio`, `Video`, `Mute`, `More`, `End`, `Keypad`).
- **Clean Exit** — hanging up or declining drops straight back to whatever app or lock screen you were on (never flashes the dashboard).
- **Hide Call Notification Toggle** — show only the full-screen call UI without an extra heads-up notification banner (ON by default).
- **Localhost QR Control Panel** — open `http://127.0.0.1:8788/` in your browser to scan the pairing QR, check live phone status, trigger test calls, and read live transcripts.
- **True Barge-In & Instant Greeting** — pre-warms Kokoro TTS while ringing so the opening greeting starts in **`~0.44s`** after you slide to answer, and lets you cut in mid-sentence.
- **GitHub-Ready Agent Skill** — drop `skill/ai-caller/SKILL.md` into Antigravity, Claude Code, Codex, or any skill-aware agent so it can call you automatically.

---

## Architecture

```mermaid
flowchart LR
    subgraph Agent["AI Agent / IDE (Laptop)"]
        S["skill/ai-caller/SKILL.md"]
        CLI["CLI / Hooks / Dashboard"]
    end

    subgraph Bridge["Laptop Bridge — Node 24 + TS (bridge/)"]
        API["Loopback API & QR Dashboard<br/>http://127.0.0.1:8788/"]
        CM["Call Manager & State Machine"]
        WS["Pinned WSS Signaling (:8787)"]
        RTC["Pure-TS WebRTC (werift + opusscript)<br/>48 kHz Opus, UDP 49152–49252"]
        API --> CM
        CM <--> WS
        CM <--> RTC
    end

    subgraph Voice["Pluggable Voice Brain"]
        LB["loopback mode ($0 echo test)"]
        AGY["agy-hybrid (Antigravity CLI)"]
        OAI["openai-compat (OpenAI / Groq / Gemini / Ollama)"]
    end

    subgraph Worker["Local Audio Worker — Python 3.11 (audio-worker/)"]
        STT["faster-whisper base.en (CUDA)"]
        TTS["Kokoro-82M bm_george (CUDA, 24 kHz)"]
    end

    subgraph Phone["Android App — Kotlin + Compose (android/)"]
        SVC["ListenerService (specialUse FGS)"]
        UI["CallActivity (Translucent Blur + Slide to Answer)"]
        PRTC["stream-webrtc-android + HW/SW AEC"]
        SVC --> UI --> PRTC
    end

    S --> CLI --> API
    CM <--> LB
    CM <--> AGY
    AGY <--> STT
    AGY <--> TTS
    WS <-->|"Wi-Fi WSS + SHA-256 Pin + 256-bit Token"| SVC
    RTC <-->|"Direct LAN SRTP/Opus"| PRTC
```

---

## Measured Performance (Example: Laptop GPU + Home Wi-Fi)

| Stage | Measured Latency | Notes |
| :--- | :---: | :--- |
| **Opening greeting (after swipe)** | **`0.44s`** | Pre-synthesized by Kokoro while ringing |
| **Speech-to-text (`faster-whisper base.en`)** | **`63ms – 537ms`** | CUDA `int8_float16` (avg `~380ms`) |
| **Text-to-speech (`Kokoro-82M bm_george`)** | **`562ms – 1,045ms`** | CUDA `CUDAExecutionProvider` (avg `~920ms`, 24 kHz) |
| **Transport (WebRTC LAN Opus)** | **`< 30ms`** | Direct peer-to-peer over Wi-Fi |
| **LLM (`agy` CLI, `gemini-helium-low`)** | **`3.2s – 6.1s`** | Coding-agent overhead (~14.7k tool tokens per turn) |

> **Tip:** Want sub-1.5s total turns? Because `VoiceProvider` is pluggable (`bridge/src/voice/provider.ts`), you can swap `agy-hybrid` for any direct fast LLM API or native speech-to-speech model without touching the Android app.

---

## Repository Structure

```text
call-my-phone-ai/
├── docs/assets/             # Hero banner & cropped app screenshots
├── bridge/                  # Node.js 24 + TypeScript hub (WSS signaling, WebRTC, QR dashboard, CLI)
│   └── src/
│       ├── index.ts         # Entry point, TLS cert gen, QR display, crash guards
│       ├── loopback-api.ts  # http://127.0.0.1:8788/ dashboard + REST API
│       ├── signaling-ws.ts  # Pinned WSS signaling server (:8787)
│       ├── call-manager.ts  # Call state machine, ring-time pre-warming, transcripts
│       ├── webrtc/          # werift peer + hrtime 20ms Opus pacer + resamplers
│       └── voice/           # VoiceProvider interface + loopback + agy-hybrid
├── android/                 # Native Kotlin + Jetpack Compose app (API 26–35)
│   └── app/src/main/kotlin/com/example/aicaller/
│       ├── CallActivity.kt       # Translucent blur incoming + purple active call UI
│       ├── MainActivity.kt       # Home, Pair (QR/JSON), Setup (permissions + ringtone)
│       ├── service/              # ListenerService (specialUse) + ActiveCallService
│       ├── media/                # WebRtcManager, AudioRouter, RingtoneController
│       └── net/                  # OkHttp WSS client with SHA-256 cert pinning
├── audio-worker/            # Python 3.11 local GPU STT + TTS server (:8790)
│   ├── server.py            # faster-whisper CUDA + Kokoro-82M CUDA (Piper fallback)
│   ├── setup.ps1            # Isolated py -3.11 venv installer
│   └── requirements.txt
├── skill/ai-caller/SKILL.md # Portable self-installing Agent Skill
├── scripts/
│   ├── setup-firewall.ps1   # Scoped Windows Firewall rule (LocalSubnet ONLY)
│   └── dev-check.ps1        # Local environment verification script
└── .env.example             # Configuration template (copy to .env)
```

---

## Quickstart (Windows + Android)

### 1. Clone & Configure
```powershell
git clone https://github.com/rishwebb/call-my-phone-ai.git
cd call-my-phone-ai
Copy-Item .env.example .env
```

### 2. Allow LocalSubnet Traffic (Windows, one-time)
Windows marks many home Wi-Fi networks as `Public`, blocking direct phone → laptop connections. Run the scoped firewall script in **Administrator PowerShell** (allows traffic from `LocalSubnet` **only** — never exposed to the internet):
```powershell
.\scripts\setup-firewall.ps1
```

### 3. Start the Laptop Bridge
```powershell
cd bridge
npm install
npm run build
npm run dev
```
Open **`http://127.0.0.1:8788/`** in your browser to view the **Control Panel & Pairing QR Code**.

### 4. Build & Install the Android App
Requires **JDK 17** and **Android SDK (API 36)** installed locally:
```powershell
cd android
# Generate your own personal release keystore once (gitignored):
keytool -genkeypair -v -keystore local.keystore -alias aicaller -keyalg RSA -keysize 2048 -validity 10000
.\gradlew.bat assembleRelease
```
The signed `arm64-v8a` APK is written to:
`android/app/build/outputs/apk/release/app-release.apk` (~24 MB).

On your Android phone:
1. Install the APK and open **Setup** tab → grant **Microphone**, **Notifications**, **Full-Screen Incoming Call**, **Display Over Other Apps**, and **Battery Unrestricted**.
2. Optionally pick any MP3/OGG/WAV as your custom ringtone (copied into app-private storage).
3. Open **Pair** tab → scan the QR code from **`http://127.0.0.1:8788/`**.
4. Confirm green **Connected** dot on **Home** tab.

### 5. Trigger Your First Call
From the web dashboard (**Call Phone Now**), or from a terminal:
```powershell
cd bridge
npm run call -- --caller "Jarvis" --title "Build Complete" --summary "All tests passed. Ready to deploy?" --wait
```

> By default `.env` uses `VOICE_PROVIDER=loopback` (plays a chime + echoes your voice so you can test audio & AEC with zero AI setup).

---

## Enabling AI Voice (Choose Your Brain)

Pick whichever AI backend fits your setup — **zero Android app rebuilds needed**:

### Option A — Fast Cloud API (`openai-compat`: Groq, OpenAI, or Gemini)
Set in `.env` (uses the local Whisper + Kokoro audio worker for ears & voice):
```env
VOICE_PROVIDER=openai-compat
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=your_api_key_here
LLM_MODEL=llama-3.1-8b-instant
```
*(Also works with `https://api.openai.com/v1` or `https://generativelanguage.googleapis.com/v1beta/openai`.)*

### Option B — 100% Offline Local LLM (Ollama, \$0 forever)
```env
VOICE_PROVIDER=openai-compat
LLM_BASE_URL=http://127.0.0.1:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=qwen2.5:3b
```

### Option C — Antigravity CLI (`agy-hybrid`)

1. **Install & sign in to Antigravity CLI:**
   ```powershell
   irm https://antigravity.google/cli/install.ps1 | iex
   agy login
   ```
2. **Set up the local Python 3.11 audio worker:**
   ```powershell
   .\audio-worker\setup.ps1
   ```
   Download Kokoro-82M v1.0 model files into `audio-worker/models/`:
   - `kokoro-v1.0.onnx`
   - `voices-v1.0.bin`
   *(from `thewh1teagle/kokoro-onnx` releases)*

   For NVIDIA CUDA acceleration on Windows (optional, much faster STT & TTS):
   ```powershell
   .\audio-worker\.venv\Scripts\python.exe -m pip install "onnxruntime-gpu==1.23.2" nvidia-cublas-cu12 nvidia-cudnn-cu12 nvidia-cufft-cu12 nvidia-curand-cu12 nvidia-cuda-runtime-cu12
   ```
3. **Start the audio worker:**
   ```powershell
   .\audio-worker\.venv\Scripts\python.exe .\audio-worker\server.py
   ```
4. **Enable in `.env`:**
   ```env
   VOICE_PROVIDER=agy-hybrid
   AGY_BIN=C:\Users\<you>\AppData\Local\agy\bin\agy.exe
   AGY_MODEL="Gemini Helium (Low)"
   ```
   Restart `bridge/`.

---

## Using as an Agent Skill

<div align="center">
  <img src="docs/assets/poster-ai-agent.png" alt="Let AI Call for You — Agent Skill" width="100%" />
</div>

<br />

Copy [`skill/ai-caller/`](skill/ai-caller/SKILL.md) into your agent's skills directory (e.g., Antigravity, Claude Code, Codex). Once loaded, any prompt like:

> *"Build the landing page, and call me as Jarvis when it's done."*

will automatically check `http://127.0.0.1:8788/health`, ring your phone with the summary, wait for your spoken decision, and continue working based on your answer.

---

## Security & Privacy

- **LAN-only signaling** encrypted with self-signed **TLS (`wss://`)** and **SHA-256 certificate pinning** exchanged via QR code.
- **256-bit CSPRNG pairing token** checked with `crypto.timingSafeEqual`.
- **Loopback-only trigger API (`127.0.0.1:8788`)** — unreachable from other devices on Wi-Fi.
- **Read-only voice responder** — `agy` receives no file-edit or shell execution permissions from voice transcriptions.
- **Gitignored secrets** — `.env`, `data/`, `local.keystore`, `local.properties`, and model weights never leave your machine.

---

## Troubleshooting (All Android Phones)

Works on **any Android 8.0+ (API 26+) phone** — tested and compatible across Google Pixel, Samsung Galaxy, Xiaomi/Poco/Redmi, OnePlus, Oppo, Realme, Vivo/iQOO, Nothing, and Motorola.

- **Phone disconnects when locked or minimized:**
  - **All Android phones:** Set app battery usage to **Unrestricted**, and turn **OFF** *Pause app activity if unused*.
  - **Samsung (One UI):** Battery → **Unrestricted** + add to **Never sleeping apps**.
  - **Xiaomi / Poco / Redmi (HyperOS / MIUI):** Battery saver → **No restrictions**, enable **Autostart**, and **lock the app in Recents**.
  - **OnePlus / Oppo / Realme (OxygenOS / ColorOS):** Enable **Allow background activity** & **Auto-launch**, and lock in Recents.
  - **Vivo / iQOO (FuntouchOS / OriginOS):** Enable **Autostart** & **High background power consumption**.
  - **Pixel / Nothing / Motorola:** Standard **Unrestricted** battery mode is usually all you need.
- **Speakerphone echo:** Enable **Force Software Echo Cancel** in the **Setup** tab (or inside the in-call **More** menu).
- **Phone fails to connect to `:8787`:** Confirm both devices are on the exact same Wi-Fi (not cellular data or a guest/isolated SSID) and that `scripts/setup-firewall.ps1` was run as Administrator.

---

## License

Released under the [MIT License](LICENSE).
