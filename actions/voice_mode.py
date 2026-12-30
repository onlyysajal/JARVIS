"""Auto-discovered SUKUNA tool for local offline Hinglish TTS (Piper + optional Sukuna RVC)."""

from __future__ import annotations

import json

from core.local_voice import (
    MODES,
    PRONUNCIATION_FILE,
    LocalVoiceEngine,
    detect_compute_device,
    load_pronunciation_dict,
    prepare_speech_text,
)
from memory.config_manager import load_api_keys

_ENGINE = LocalVoiceEngine(mode="piper")


def _save_mode(mode: str) -> None:
    from memory.config_manager import CONFIG_FILE
    cfg = load_api_keys()
    cfg["local_voice_mode"] = mode
    CONFIG_FILE.write_text(json.dumps(cfg, indent=4), encoding="utf-8")


def voice_mode(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "status")).strip().lower()

    if action == "status":
        cfg = load_api_keys()
        saved = str(cfg.get("local_voice_mode", "off")).strip().lower()
        return json.dumps({
            "local_voice_mode": saved if saved in MODES else "off",
            "local_voice_deep_tone": bool(cfg.get("local_voice_deep_tone", True)),
            "local_voice_pitch_semitones": float(cfg.get("local_voice_pitch_semitones", -1.0)),
            "available_modes": list(MODES),
            "compute": detect_compute_device(),
            "pronunciation_file": str(PRONUNCIATION_FILE),
            "dictionary_entries": len(load_pronunciation_dict()),
            "last_metrics": _ENGINE.last_metrics(),
        }, ensure_ascii=False, indent=2)

    if action == "set_mode":
        mode = str(params.get("mode", "")).strip().lower()
        if mode not in MODES:
            return f"Invalid mode '{mode}'. Choose one of: {', '.join(MODES)}."
        if mode == "sukuna":
            comp = detect_compute_device()
            if not comp.get("applio_present"):
                return (
                    "Sukuna RVC (Applio) is not installed on this PC yet — keeping your current voice mode "
                    "so you don't get fallback errors. Use 'off' (Gemini Live Algenib — recommended) or 'piper'."
                )
        _ENGINE.set_mode(mode)
        from memory.config_manager import CONFIG_FILE
        cfg = load_api_keys()
        cfg["local_voice_mode"] = mode
        if "deep_tone" in params:
            cfg["local_voice_deep_tone"] = bool(params["deep_tone"])
        if "pitch_semitones" in params:
            cfg["local_voice_pitch_semitones"] = max(-4.0, min(2.0, float(params["pitch_semitones"])))
        CONFIG_FILE.write_text(json.dumps(cfg, indent=4), encoding="utf-8")
        return (
            f"Local voice mode set to '{mode}' "
            f"(deep_tone={cfg.get('local_voice_deep_tone', True)}, "
            f"pitch={cfg.get('local_voice_pitch_semitones', -1.0)} st; zero cloud TTS credits)."
        )

    if action == "preview":
        txt = str(params.get("text", "")).strip()
        return prepare_speech_text(txt)

    if action == "speak":
        txt = str(params.get("text", "")).strip()
        if not txt:
            return "Provide 'text' to speak."
        ok = _ENGINE.enqueue(txt, sukuna=(params.get("mode") == "sukuna"))
        return "Queued local speech." if ok else "Skipped (muted, off, or empty)."

    if action == "stop":
        _ENGINE.stop()
        return "Local speech stopped."

    if action == "add_pronunciation":
        word = str(params.get("word", "")).strip().lower()
        spoken = str(params.get("spoken", "")).strip()
        if not word or not spoken:
            return "Provide both 'word' and 'spoken' (Devanagari)."
        data = {}
        if PRONUNCIATION_FILE.is_file():
            try:
                data = json.loads(PRONUNCIATION_FILE.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        data[word] = spoken
        PRONUNCIATION_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return f"Saved pronunciation: {word} -> {spoken}"

    return "Use action: status | set_mode | preview | speak | stop | add_pronunciation."


TOOL = {
    "name": "voice_mode",
    "description": (
        "Control offline local Hinglish TTS (modes: off | piper | sukuna). "
        "Check CPU/GPU & Applio status, preview Devanagari pronunciation, "
        "edit pronunciation overrides, speak locally, or stop playback immediately."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "status | set_mode | preview | speak | stop | add_pronunciation"},
            "mode": {"type": "STRING", "description": "off | piper | sukuna"},
            "deep_tone": {"type": "BOOLEAN", "description": "Enable/disable deeper male pitch+bass tone shaping on Piper"},
            "pitch_semitones": {"type": "NUMBER", "description": "Pitch shift in semitones (-4.0 to 2.0, default -2.0)"},
            "text": {"type": "STRING", "description": "Text to preview or speak"},
            "word": {"type": "STRING", "description": "Word to override in pronunciation dictionary"},
            "spoken": {"type": "STRING", "description": "Devanagari pronunciation"},
        },
        "required": ["action"],
    },
    "handler": voice_mode,
}
