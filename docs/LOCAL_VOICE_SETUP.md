# SUKUNA Local Hinglish Voice — Windows Setup & Rollback Guide

## What Runs Offline vs Online
- **100% Offline (zero cloud credits, zero uploads):**
  - `core/local_voice.py` text conversion (`display` → Devanagari `speech`, time/currency/acronym expansion, secret/URL/code stripping).
  - **Piper ONNX TTS** (`piper-tts==1.9.2`, `hi_IN-rohan-medium.onnx` + `.onnx.json`, CPU-only `use_cuda=False`, SHA-256 verified).
  - **Optional Sukuna RVC conversion** (only when you explicitly install Applio and stage a trusted `.pth` + matching `.index` in `voice_kit/sukuna/`).
- **Still uses your existing assistant:** LLM reasoning (Gemini Live) and speech recognition remain unchanged.

## Hardware Measured on This PC
- **CPU:** Intel Core i3-6006U @ 2.00 GHz (2 cores / 4 threads)
- **GPU:** Intel HD Graphics 520 (integrated, **no CUDA GPU**)
- **RAM:** 3.89 GB total
- **Piper CPU Benchmarks (network blocked, measured live):**
  - Cold start (model load + first reply): **3.375s**
  - Warm reply 1 (`हाँ, सिस्टम रेडी है।`): **0.297s** generation for **1.985s** audio
  - Warm reply 2 (`मीटिंग कल दोपहर साढ़े तीन बजे है।`): **0.344s** generation for **2.635s** audio
  - Warm reply 3 (`पेमेंट नहीं हुआ। दोबारा ट्राइ करूँ?`): **0.468s** generation for **3.100s** audio

## Why Sukuna RVC (Applio) Was Left Optional & Disabled
1. **No trusted/licensed model:** As documented in `voice_kit/RESOURCES.md`, neither third-party RVC archive (`sukuna-en.zip` / `sukuna-jp.zip`) is an official licensed voice pack, and SHA-256 hashes only verify bytes — they cannot establish safety (`torch.load` pickle risk) or rights.
2. **Hardware fit:** Applio's Windows standalone archive is **6.78 GB download (+ ~12–15 GB extracted)** and targets systems with NVIDIA CUDA GPUs or 8–16 GB RAM. On a 2-core i3 with 3.89 GB RAM and no CUDA, Piper delivers crisp **0.3s** offline Hinglish replies cleanly.
3. **Automatic fallback:** If `local_voice_mode` is set to `"sukuna"` without Applio or a trusted model, `LocalVoiceEngine` automatically falls back to the already-generated Piper WAV **once** (never plays both, never calls cloud TTS).

## Choose Your Voice Mode
Edit `config/api_keys.json` (`local_voice_mode`) or ask SUKUNA via `voice_mode`:
- `"off"` — Existing Gemini Live voice only (default).
- `"piper"` — Local offline Hindi male voice (`hi_IN-rohan-medium`, CPU, **0.3–0.5s**).
- `"sukuna"` — Piper → local Applio RVC (falls back cleanly to Piper if unconfigured).

### Useful Commands
```powershell
# Check Piper + compute device
python -c "from actions.voice_mode import voice_mode; print(voice_mode({'action':'status'}))"

# Preview Roman Hinglish -> Devanagari speech text
python -c "from actions.voice_mode import voice_mode; print(voice_mode({'action':'preview','text':'Meeting kal 3:30 PM par hai.'}))"

# Switch to local offline Piper voice
python -c "from actions.voice_mode import voice_mode; print(voice_mode({'action':'set_mode','mode':'piper'}))"

# Speak a line directly with Piper (audible)
python voice_kit/hinglish_voice.py "Haan, system ready hai."

# Stop active local speech immediately
python -c "from actions.voice_mode import voice_mode; print(voice_mode({'action':'stop'}))"

# Optional: fetch & inspect (NOT staged/loaded!) the English RVC archive
python voice_kit/voice_assets.py --fetch english
python voice_kit/voice_assets.py --verify english
```

## Edit Pronunciation Overrides
Edit [pronunciation.json](file:///D:/Developer/Mark-LIV-main/config/pronunciation.json) or call `voice_mode(action="add_pronunciation", word="...", spoken="...")`.

## Simple Rollback
1. Set `"local_voice_mode": "off"` in `config/api_keys.json` (zero runtime overhead, Gemini Live unchanged).
2. Optional full removal: delete `core/local_voice.py`, `actions/voice_mode.py`, `config/pronunciation.json`, `tests/test_local_voice_acceptance.py`, and `voice_kit/voices/`.
