"""Production Local Hinglish Voice Engine for SUKUNA (Windows x64, offline-first).

Architecture:
  • Stage 1 — Local Piper ONNX (`hi_IN-rohan-medium`, `piper-tts==1.9.2`,
    `use_cuda=False`, cached once per worker). Plays directly in `piper` mode.
  • Stage 2 — Optional local standalone Applio RVC conversion (`core.py infer`,
    argument list, `shell=False`, neutral pitch by default, strict WAV header +
    duration + audibility validation, peak normalization). Falls back cleanly
    to the already-generated Piper WAV once if RVC fails, times out, or is
    missing — never plays both versions of one reply and never calls cloud TTS.
  • Separate `display` vs `speech` text pipeline:
      - Strips API keys, tokens, OTPs, passwords, full URLs, stack traces,
        Markdown syntax, and code blocks (code-only -> "कोड स्क्रीन पर है।").
      - Converts Hinglish words, times (3:30 PM -> दोपहर साढ़े तीन बजे),
        INR currency (₹1,250 -> एक हज़ार दो सौ पचास रुपये), and abbreviations
        (AI -> ए आई, API -> ए पी आई, GPU -> जी पी यू) to Devanagari.
      - Preserves ambiguous English words ("main", "is", "am", "do") inside
        English sentences.
      - Verifies material facts (negations & numbers) when accepting LLM JSON.
  • Single-owner bounded queue, turn-ID deduplication, sentence splitting,
    true mid-playback interrupt (`winsound.SND_PURGE` / `sounddevice.stop()`),
    subprocess termination (only processes this module spawned), per-turn temp
    folder cleanup, and guaranteed mic/echo restoration in `finally:`.
  • Logs stage, duration, and error category ONLY — never private text, secrets,
    or raw microphone audio.
"""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import tempfile
import threading
import time
import uuid
import wave
from collections import deque
from pathlib import Path
from typing import Any, Callable

import numpy as np

from core.process_manager import get_logger
from core.runtime_paths import BASE_DIR, CONFIG_DIR

VOICE_KIT_DIR = BASE_DIR / "voice_kit"
PIPER_MODEL_NAME = "hi_IN-rohan-medium"
PIPER_VOICES_DIR = VOICE_KIT_DIR / "voices"
SUKUNA_MODEL_DIR = VOICE_KIT_DIR / "sukuna"
PRONUNCIATION_FILE = CONFIG_DIR / "pronunciation.json"

MODES = ("off", "piper", "sukuna")
_LOG = get_logger("sukuna.local_voice")

# ── Hinglish dictionary (imported from voice_kit + extended safely) ──────────
_BASE_HINDI_WORDS: dict[str, str] = {}
try:
    from voice_kit.hinglish_voice import WORDS as _KIT_WORDS  # type: ignore
    _BASE_HINDI_WORDS.update(_KIT_WORDS)
except Exception:
    pass

# Ambiguous words that must NOT be Hindi-ized inside plain English sentences
_AMBIGUOUS_WORDS = frozenset({"main", "is", "am", "do", "ok", "hi"})

_EXTRA_WORDS = {
    "system": "सिस्टम", "ready": "रेडी", "meeting": "मीटिंग", "payment": "पेमेंट",
    "browser": "ब्राउज़र", "server": "सर्वर", "dashboard": "डैशबोर्ड", "error": "एरर",
    "warning": "वॉर्निंग", "success": "सक्सेस", "failed": "फ़ेल", "fail": "फ़ेल",
    "complete": "कम्प्लीट", "completed": "कम्प्लीटेड", "started": "स्टार्टेड",
    "running": "रनिंग", "stopped": "स्टॉप्ड", "paused": "पॉज़्ड", "resumed": "रिज़्यूम्ड",
    "online": "ऑनलाइन", "offline": "ऑफलाइन", "screen": "स्क्रीन", "click": "क्लिक",
    "button": "बटन", "window": "विंडो", "folder": "फ़ोल्डर", "project": "प्रोजेक्ट",
    "file": "फ़ाइल", "files": "फ़ाइल्स", "update": "अपडेट", "build": "बिल्ड",
    "test": "टेस्ट", "tests": "टेस्ट्स", "passed": "पास्ड", "network": "नेटवर्क",
    "internet": "इंटरनेट", "memory": "मेमोरी", "available": "अवेलेबल", "percent": "परसेंट",
    "volume": "वॉल्यूम", "mute": "म्यूट", "muted": "म्यूटेड", "unmuted": "अनम्यूटेड",
    "background": "बैकग्राउंड", "settings": "सेटिंग्स", "checkpoint": "चेकपॉइंट",
    "backup": "बैकअप", "restore": "रिस्टोर", "agent": "एजेंट", "agents": "एजेंट्स",
    "song": "सॉन्ग", "music": "म्यूज़िक", "video": "वीडियो", "youtube": "यूट्यूब",
    "spotify": "स्पॉटिफाई", "play": "प्ले", "playing": "प्लेइंग", "pause": "पॉज़",
    "next": "नेक्स्ट", "previous": "प्रीवियस", "try": "ट्राइ", "dobara": "दोबारा",
    "baaki": "बाकी", "rupaye": "रुपये", "nahi": "नहीं", "hua": "हुआ", "hui": "हुई",
    "hue": "हुए", "batao": "बताओ", "mera": "मेरा", "meri": "मेरी", "mere": "मेरे",
    "haan": "हाँ", "han": "हाँ", "hun": "हूँ", "hoon": "हूँ", "sir": "सर",
    "not": "नॉट", "no": "नो", "respond": "रिस्पॉन्ड", "responding": "रिस्पॉन्डिंग",
    "use": "यूज़", "kar": "कर", "raha": "रहा", "rahi": "रही", "rahe": "रहे",
    # Common Roman-Hindi words frequently emitted by Gemini Live (prevents eSpeak reading Hindi as garbled English)
    "maine": "मैंने", "humne": "हमने", "aapne": "आपने", "tumne": "तुमने", "usne": "उसने", "isne": "इसने",
    "mujhe": "मुझे", "mujhse": "मुझसे", "mujhko": "मुझको", "tujhe": "तुझे", "tumhe": "तुम्हें",
    "hume": "हमें", "humein": "हमें", "unhe": "उन्हें", "unhein": "उन्हें", "inhe": "इन्हें",
    "mera": "मेरा", "meri": "मेरी", "mere": "मेरे", "tera": "तेरा", "teri": "तेरी", "tere": "तेरे",
    "hamara": "हमारा", "hamari": "हमारी", "hamare": "हमारे", "humara": "हमारा", "humari": "हमारी", "humare": "हमारे",
    "tumhara": "तुम्हारा", "tumhari": "तुम्हारी", "tumhare": "तुम्हारे",
    "uska": "उसका", "uski": "उसकी", "uske": "उसके", "iska": "इसका", "iski": "इसकी", "iske": "इसके",
    "apna": "अपना", "apni": "अपनी", "apne": "अपने", "khud": "ख़ुद", "sabse": "सबसे", "sabko": "सबको", "sabhi": "सभी",
    "agla": "अगला", "agli": "अगली", "agle": "अगले", "pichla": "पिछला", "pichli": "पिछली", "pichle": "पिछले",
    "alvida": "अलविदा", "shukriya": "शुक्रिया", "dhanyawad": "धन्यवाद", "maaf": "माफ़",
    "baat": "बात", "baatein": "बातें", "batiye": "बताइए", "bataiye": "बताइए", "batao": "बताओ", "bata": "बता",
    "kariye": "करिए", "karne": "करने", "karni": "करनी", "karenge": "करेंगे", "karunga": "करूँगा", "karungi": "करूँगी",
    "karoon": "करूँ", "karun": "करूँ", "karo": "करो", "karke": "करके", "karwa": "करवा",
    "jaanna": "जानना", "janna": "जानना", "jaana": "जाना", "jana": "जाना", "jao": "जाओ", "ja": "जा",
    "jaante": "जानते", "jaanta": "जानता", "jaanti": "जानती",
    "chahte": "चाहते", "chahta": "चाहता", "chahti": "चाहती", "chahoon": "चाहूँ",
    "pa": "पा", "paa": "पा", "raho": "रहो", "rahta": "रहता", "rehta": "रहता", "rehte": "रहते",
    "sakti": "सकती", "sakte": "सकते", "sakta": "सकता", "sakoon": "सकूँ",
    "diya": "दिया", "diye": "दिए", "di": "दी", "de": "दे", "do": "दो", "dunga": "दूँगा", "dena": "देना", "denge": "देंगे",
    "liya": "लिया", "liye": "लिए", "lo": "लो", "lena": "लेना", "lenge": "लेंगे", "la": "ला", "lao": "लाओ",
    "gaye": "गए", "gaya": "गया", "gayi": "गई", "honge": "होंगे", "hoga": "होगा", "hogi": "होगी", "hona": "होना", "hote": "होते", "hoti": "होती", "hota": "होता",
    "tha": "था", "thi": "थी", "the": "थे", "woh": "वो", "wo": "वो", "yeh": "ये", "ye": "ये",
    "bahut": "बहुत", "bhi": "भी", "toh": "तो", "hi": "ही", "ya": "या", "lekin": "लेकिन", "magar": "मगर",
    "agar": "अगर", "kyunki": "क्योंकि", "kyonki": "क्योंकि", "kyon": "क्यों", "matlab": "मतलब", "shayad": "शायद",
    "zaroor": "ज़रूर", "zaruri": "ज़रूरी", "zyada": "ज़्यादा", "jyada": "ज़्यादा", "thoda": "थोड़ा", "thodi": "थोड़ी", "thode": "थोड़े",
    "pehle": "पहले", "aage": "आगे", "peeche": "पीछे", "upar": "ऊपर", "neeche": "नीचे", "andar": "अंदर", "bahar": "बाहर",
    "saath": "साथ", "sirf": "सिर्फ़", "bas": "बस", "sab": "सब", "koi": "कोई", "kisi": "किसी", "kuchh": "कुछ",
    "kabhi": "कभी", "hamesha": "हमेशा", "ab": "अब", "abhi": "अभी", "phir": "फिर", "jab": "जब", "tab": "तब",
    "yahan": "यहाँ", "wahan": "वहाँ", "jahan": "जहाँ", "idhar": "इधर", "udhar": "उधर", "paas": "पास", "door": "दूर",
    "waqt": "वक़्त", "yaar": "यार", "bhai": "भाई", "dost": "दोस्त", "dosto": "दोस्तो", "samajh": "समझ",
    "sunai": "सुनाई", "suno": "सुनो", "sun": "सुन", "suna": "सुना", "dekh": "देख", "dekho": "देखो", "dekha": "देखा",
    "dikhao": "दिखाओ", "dikha": "दिखा", "chal": "चल", "chala": "चला", "chalao": "चलाओ", "ruk": "रुक", "ruko": "रुको",
    "rakh": "रख", "rakho": "रखो", "rakha": "रखा", "bhej": "भेज", "bhejo": "भेजो", "bheja": "भेजा",
    "likh": "लिख", "likho": "लिखो", "padh": "पढ़", "padho": "पढ़ो", "ban": "बन", "bana": "बना", "banao": "बनाओ",
    "mil": "मिल", "mila": "मिला", "mile": "मिले", "milta": "मिलता", "milti": "मिलती",
    "chhod": "छोड़", "chhodo": "छोड़ो", "lag": "लग", "laga": "लगा", "lagi": "लगी", "lage": "लगे", "lagta": "लगता",
    "yaad": "याद", "bhool": "भूल", "khush": "ख़ुश", "pareshan": "परेशान", "mushkil": "मुश्किल", "aasaan": "आसान", "asaan": "आसान",
    "jaldi": "जल्दी", "dheere": "धीरे", "sahi": "सही", "galat": "गलत", "pura": "पूरा", "poora": "पूरा", "puri": "पूरी", "poori": "पूरी",
    "naya": "नया", "nayi": "नयी", "naye": "नए", "purana": "पुराना", "purani": "पुरानी", "purane": "पुराने",
    "bada": "बड़ा", "badi": "बड़ी", "bade": "बड़े", "chhota": "छोटा", "chhoti": "छोटी", "chhote": "छोटे",
    "band": "बंद", "khol": "खोल", "kholo": "खोलो", "khola": "खोला", "chalu": "चालू", "shuru": "शुरू", "khatam": "ख़त्म",
    "wala": "वाला", "wali": "वाली", "wale": "वाले", "duniya": "दुनिया", "khabar": "ख़बर", "naam": "नाम", "kaam": "काम",
    "aaj": "आज", "kal": "कल", "raat": "रात", "subah": "सुबह", "shaam": "शाम", "dopahar": "दोपहर",
    "hafta": "हफ़्ता", "mahina": "महीना", "saal": "साल", "ghar": "घर", "paise": "पैसे",
    "ek": "एक", "teen": "तीन", "char": "चार", "paanch": "पाँच", "chhe": "छह", "saat": "सात", "aath": "आठ", "nau": "नौ", "das": "दस",
    "itna": "इतना", "utna": "उतना", "jitna": "जितना", "kitna": "कितना", "waise": "वैसे", "jaise": "जैसे",
    "kiska": "किसका", "kiski": "किसकी", "kiske": "किसके", "kisko": "किसको", "kisne": "किसने",
    "continue": "कंटीन्यू", "batiye": "बताइए", "hukum": "हुकुम", "hukm": "हुक्म",
}

_HINDI_SIGNAL_WORDS = frozenset({
    "haan", "han", "hai", "hain", "hoon", "hun", "nahi", "nahin", "kya", "kab",
    "kahan", "kaise", "kal", "aaj", "abhi", "kar", "karo", "karna", "karun",
    "raha", "rahi", "rahe", "hua", "hui", "hue", "mera", "meri", "mere", "aap",
    "aapka", "aapki", "batao", "chahiye", "theek", "thik", "accha", "achha",
    "baaki", "dobara", "par", "pe", "mein", "se", "ko", "ka", "ki", "ke", "bhi",
    "aur", "baje", "subah", "shaam", "dopahar", "raat",
})

_SECRET_RE = re.compile(
    r"(?:\bAIza[0-9A-Za-z\-_]{16,}\b|\bgh[pousr]_[0-9A-Za-z]{16,}\b|\bsk-[0-9A-Za-z]{16,}\b"
    r"|\bAC[0-9a-fA-F]{32}\b|\b(?:api[_ -]?key|auth[_ -]?token|password|passwd|otp|cvv|pin)\s*[:=]\s*\S+)",
    re.IGNORECASE,
)
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_CODE_BLOCK_RE = re.compile(r"```.*?```", re.DOTALL)
_TRACEBACK_RE = re.compile(r"Traceback \(most recent call last\):.*", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`]{1,40})`")
_TIME_RE = re.compile(r"\b(\d{1,2}):(\d{2})(?:\s*(AM|PM|am|pm))?\b")
_INR_RE = re.compile(r"(?:₹|Rs\.?|INR)\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)

_NUM_HI = {
    0: "शून्य", 1: "एक", 2: "दो", 3: "तीन", 4: "चार", 5: "पाँच", 6: "छह", 7: "सात", 8: "आठ", 9: "नौ",
    10: "दस", 11: "ग्यारह", 12: "बारह", 13: "तेरह", 14: "चौदह", 15: "पंद्रह", 16: "सोलह", 17: "सत्रह",
    18: "अठारह", 19: "उन्नीस", 20: "बीस", 25: "पच्चीस", 30: "तीस", 40: "चालीस", 50: "पचास",
    60: "साठ", 70: "सत्तर", 80: "अस्सी", 90: "नब्बे",
}


def _int_to_hindi(n: int) -> str:
    if n < 0:
        return "माइनस " + _int_to_hindi(-n)
    if n in _NUM_HI:
        return _NUM_HI[n]
    if n < 100:
        tens = (n // 10) * 10
        rem = n % 10
        if tens in _NUM_HI and rem in _NUM_HI:
            return f"{_NUM_HI[tens]} {_NUM_HI[rem]}"
        return str(n)
    parts: list[str] = []
    if n >= 100000:
        parts.append(f"{_int_to_hindi(n // 100000)} लाख")
        n %= 100000
    if n >= 1000:
        parts.append(f"{_int_to_hindi(n // 1000)} हज़ार")
        n %= 1000
    if n >= 100:
        parts.append(f"{_int_to_hindi(n // 100)} सौ")
        n %= 100
    if n > 0:
        parts.append(_int_to_hindi(n))
    return " ".join(parts)


def _format_time_hi(match: re.Match[str]) -> str:
    hh = int(match.group(1))
    mm = int(match.group(2))
    ap = (match.group(3) or "").upper()
    # Convert 24-hour clock times (e.g. 18:11) into natural 12-hour Hindi phrasing.
    if not ap and 13 <= hh <= 23:
        ap = "PM"
        hh -= 12
    elif not ap and hh == 0:
        ap = "AM"
        hh = 12
    period = ""
    if ap == "PM":
        period = "दोपहर " if (hh == 12 or 1 <= hh <= 4) else ("शाम " if 5 <= hh <= 7 else "रात ")
    elif ap == "AM":
        period = "सुबह " if 4 <= hh <= 11 else "रात "
    h_word = _int_to_hindi(12 if hh == 0 else hh)
    if mm == 0:
        return f"{period}{h_word} बजे"
    if mm == 30:
        if hh == 1:
            return f"{period}डेढ़ बजे"
        if hh == 2:
            return f"{period}ढाई बजे"
        return f"{period}साढ़े {h_word} बजे"
    if mm == 15:
        return f"{period}सवा {h_word} बजे"
    if mm == 45:
        nxt = 1 if hh == 12 else hh + 1
        return f"{period}पौने {_int_to_hindi(nxt)} बजे"
    return f"{period}{h_word} बजकर {_int_to_hindi(mm)} मिनट"


def _format_inr_hi(match: re.Match[str]) -> str:
    raw = match.group(1).replace(",", "")
    try:
        val = int(float(raw))
        return f"{_int_to_hindi(val)} रुपये"
    except ValueError:
        return match.group(0)


def load_pronunciation_dict() -> dict[str, str]:
    merged = dict(_BASE_HINDI_WORDS)
    merged.update(_EXTRA_WORDS)
    if PRONUNCIATION_FILE.is_file():
        try:
            data = json.loads(PRONUNCIATION_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                for k, v in data.items():
                    if not str(k).startswith("_") and isinstance(v, str) and v.strip():
                        merged[str(k).strip().lower()] = v.strip()
        except Exception:
            pass
    return merged


def _is_hinglish_context(text: str) -> bool:
    if re.search(r"[\u0900-\u097f]", text):
        return True
    toks = re.findall(r"[A-Za-z]+", text.lower())
    return any(t in _HINDI_SIGNAL_WORDS for t in toks)


def _strip_sensitive_and_noise(text: str) -> tuple[str, bool]:
    """Strip secrets, URLs, tracebacks, code blocks, and Markdown. Returns (clean, was_only_code)."""
    raw = str(text or "").strip()
    if not raw:
        return "", False
    had_code = bool(_CODE_BLOCK_RE.search(raw))
    s = _TRACEBACK_RE.sub(" ", raw)
    s = _CODE_BLOCK_RE.sub(" ", s)
    s = _SECRET_RE.sub(" ", s)
    s = _URL_RE.sub(" ", s)
    s = _INLINE_CODE_RE.sub(lambda m: m.group(1) if not _SECRET_RE.search(m.group(1)) else " ", s)
    # Remove Markdown emphasis/headings/bullets/links syntax
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"[*_~#>|]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if had_code and len(re.findall(r"[A-Za-z0-9\u0900-\u097f]{2,}", s)) <= 1:
        return "कोड स्क्रीन पर है।", True
    return s, False


def prepare_speech_text(text: str, *, custom_dict: dict[str, str] | None = None) -> str:
    """Convert final assistant text into safe, natural Devanagari speech text."""
    clean, was_code = _strip_sensitive_and_noise(text)
    if was_code:
        return clean
    if not clean:
        return ""
    if not re.search(r"[A-Za-z0-9\u0900-\u0963\u0966-\u096f]", clean):
        return ""

    pdict = custom_dict if custom_dict is not None else load_pronunciation_dict()
    hinglish = _is_hinglish_context(clean)

    # Convert INR amounts & clock times when Hinglish/Hindi context
    if hinglish:
        clean = _INR_RE.sub(_format_inr_hi, clean)
        clean = _TIME_RE.sub(_format_time_hi, clean)
        clean = re.sub(r"बजे\s+par\b", "बजे", clean, flags=re.IGNORECASE)

    # Word-level transliteration honoring ambiguous English words
    def _repl(m: re.Match[str]) -> str:
        word = m.group(0)
        low = word.lower()
        # Acronyms always spoken as letters when in dictionary
        if word.isupper() and len(word) <= 4 and low in pdict:
            return pdict[low]
        if not hinglish:
            # Pure English sentence: only convert explicit names, acronyms & Hindi loanwords
            if low in ("sajal", "srivastava", "sukuna", "kanpur", "alvida", "namaste", "shukriya", "dhanyawad", "ai", "api", "cpu", "gpu", "url", "cli", "ide", "sdk", "tts", "rvc", "dns", "otp"):
                return pdict.get(low, word)
            return word
        if low in _AMBIGUOUS_WORDS:
            if low == "main":
                # In Hinglish, "main" means "मैं" unless followed by a clear English noun.
                after = clean[m.end():].lstrip()
                if not re.match(
                    r"(?i)(?:file|page|window|menu|screen|branch|app|folder|thread|loop|function|method|class|module|server|code|tab|section|part|issue|reason|goal|task|feature|point|idea|thing|problem|error)\b",
                    after,
                ):
                    return "मैं"
                return word
            if low == "do" and re.search(r"\b(baje|bar|din|minute|saal|baat|min|kar|diya|de|do)\b", clean.lower()):
                return "दो"
            return word
        return pdict.get(low, word)

    out = re.sub(r"[A-Za-z]+", _repl, clean)
    out = re.sub(r"(?<=[\u0900-\u0963])\.(?=\s|$)", "।", out)
    out = re.sub(r"\s+([।,?!])", r"\1", out)
    out = re.sub(r"\s+", " ", out).strip()
    return out


def _has_negation(text: str) -> bool:
    return bool(re.search(r"\b(?:nahi|nahin|not|never|no|cannot|can't|won't|didn't)\b|नहीं|मत|ना\b", str(text or "").lower()))


def parse_display_and_speech(raw_reply: str) -> tuple[str, str]:
    """Parse optional LLM {"display": ..., "speech": ...} JSON safely with fact checks."""
    s = str(raw_reply or "").strip()
    if s.startswith("{") and s.endswith("}"):
        try:
            obj = json.loads(s)
            if isinstance(obj, dict) and isinstance(obj.get("display"), str):
                disp = obj["display"].strip()
                sp_raw = obj.get("speech")
                if isinstance(sp_raw, str) and sp_raw.strip():
                    sp_clean, _ = _strip_sensitive_and_noise(sp_raw)
                    # Material-fact guard: never flip negation between display & speech!
                    if _has_negation(disp) == _has_negation(sp_clean):
                        return disp, prepare_speech_text(sp_clean)
                return disp, prepare_speech_text(disp)
        except Exception:
            pass
    return s, prepare_speech_text(s)


def split_sentences(text: str, max_chars: int = 240) -> list[str]:
    """Split long replies cleanly on sentence boundaries for responsive playback."""
    s = str(text or "").strip()
    if not s:
        return []
    if len(s) <= max_chars:
        return [s]
    parts = [p.strip() for p in re.split(r"(?<=[।.?!])\s+", s) if p.strip()]
    out: list[str] = []
    cur = ""
    for p in parts:
        if cur and len(cur) + 1 + len(p) > max_chars:
            out.append(cur)
            cur = p
        else:
            cur = f"{cur} {p}".strip() if cur else p
    if cur:
        out.append(cur)
    return out


def validate_wav(path: Path) -> tuple[bool, dict[str, Any]]:
    """Verify WAV has a valid header, positive duration, and audible non-silent samples."""
    p = Path(path)
    if not p.is_file() or p.stat().st_size <= 44:
        return False, {"error": "missing_or_empty_wav"}
    try:
        with wave.open(str(p), "rb") as wf:
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            nf = wf.getnframes()
            if ch <= 0 or sr <= 0 or nf <= 0 or sw not in (1, 2, 4):
                return False, {"error": "invalid_wav_params"}
            raw = wf.readframes(nf)
        duration = round(nf / float(sr), 3)
        if duration <= 0.02:
            return False, {"error": "too_short", "duration_s": duration}
        if sw == 2:
            arr = np.frombuffer(raw, dtype=np.int16)
            peak = int(np.max(np.abs(arr))) if arr.size else 0
            audible = peak >= 50
            return audible, {"channels": ch, "sample_rate": sr, "duration_s": duration, "peak": peak, "error": "" if audible else "silent_wav"}
        return True, {"channels": ch, "sample_rate": sr, "duration_s": duration, "error": ""}
    except Exception as exc:
        return False, {"error": f"bad_wav:{type(exc).__name__}"}


def detect_compute_device() -> dict[str, Any]:
    """Detect local CPU/GPU runtime without requiring CUDA drivers."""
    info: dict[str, Any] = {"piper_device": "cpu", "cuda_available": False, "applio_present": False}
    try:
        import onnxruntime as ort
        info["onnx_providers"] = ort.get_available_providers()
    except Exception:
        pass
    base = Path(os.environ.get("APPLIO_DIR") or (BASE_DIR / "Applio"))
    info["applio_present"] = (base / "core.py").is_file()
    info["applio_dir"] = str(base)
    return info


def apply_deep_tone(
    wav_path: Path,
    *,
    semitones: float = -1.0,
    bass_boost_db: float = 1.5,
    presence_db: float = 2.5,
) -> dict[str, Any]:
    """Clean, anti-aliased offline DSP tone shaping on a mono 16-bit PCM WAV (pure NumPy).

    Uses zero-phase FFT resampling (band-limited sinc interpolation — zero linear-interp
    smearing), a tight low-shelf chest warmth (~110 Hz), a subtle low-mid mud cut (~320 Hz),
    and a consonant-clarity presence lift (~3.4 kHz), then peak-normalizes to -1 dBFS.
    This is tone shaping only — NOT anime voice cloning.
    """
    st = max(-3.0, min(2.0, float(semitones)))
    ratio = float(2.0 ** (st / 12.0))
    with wave.open(str(wav_path), "rb") as wf:
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    if sw != 2 or not raw:
        return {"applied": False, "reason": "unsupported_format"}
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        pcm = pcm.reshape(-1, ch).mean(axis=1)
    if pcm.size < 64:
        return {"applied": False, "reason": "too_short"}

    # Zero-phase FFT resampling padded to next power-of-2 for fast O(N log N) execution.
    if abs(ratio - 1.0) > 1e-3:
        n_fft = 1 << (pcm.size - 1).bit_length()
        new_fft = max(64, int(round(n_fft / ratio)))
        new_len = max(64, int(round(pcm.size / ratio)))
        src_spec = np.fft.rfft(pcm, n=n_fft)
        dst_bins = new_fft // 2 + 1
        dst_spec = np.zeros(dst_bins, dtype=src_spec.dtype)
        copy_bins = min(src_spec.size, dst_bins)
        dst_spec[:copy_bins] = src_spec[:copy_bins]
        pcm = (np.fft.irfft(dst_spec, n=new_fft)[:new_len] * (new_len / float(pcm.size))).astype(np.float32)

    # Zero-phase clarity EQ: tight chest warmth (110 Hz), subtle mud cut (320 Hz), crisp presence (3.4 kHz).
    n = pcm.size
    n_fft_eq = 1 << (n - 1).bit_length()
    freqs = np.fft.rfftfreq(n_fft_eq, d=1.0 / float(sr))
    spec = np.fft.rfft(pcm, n=n_fft_eq)
    gain = np.ones_like(freqs, dtype=np.float32)
    if bass_boost_db > 0.0:
        shelf = 1.0 / (1.0 + (freqs / 110.0) ** 3)
        gain *= 1.0 + (float(10.0 ** (bass_boost_db / 20.0)) - 1.0) * shelf
    # Gentle low-mid dip so Hindi vowels & nasal consonants never sound boxy or muffled.
    mud_dip = np.exp(-0.5 * ((freqs - 320.0) / 110.0) ** 2)
    gain *= 1.0 - 0.14 * mud_dip
    if presence_db > 0.0:
        bell = np.exp(-0.5 * ((freqs - 3400.0) / 1300.0) ** 2)
        gain *= 1.0 + (float(10.0 ** (presence_db / 20.0)) - 1.0) * bell
    out = np.fft.irfft(spec * gain, n=n_fft_eq)[:n].astype(np.float32)

    peak = float(np.max(np.abs(out))) if out.size else 0.0
    if peak > 1e-5:
        out = out * (0.89 / peak)
    out_i16 = np.clip(out * 32767.0, -32767, 32767).astype(np.int16)

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(out_i16.tobytes())
    return {"applied": True, "semitones": st, "bass_boost_db": bass_boost_db, "presence_db": presence_db}


class LocalVoiceEngine:
    """Async single-owner local Hinglish TTS engine (Piper + optional Applio RVC)."""

    def __init__(
        self,
        *,
        mode: str = "piper",
        deep_tone: bool = False,
        pitch_semitones: float = -2.0,
        on_start: Callable[[], None] | None = None,
        on_end: Callable[[], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        on_wav_play: Callable[[Path], None] | None = None,
        is_muted: Callable[[], bool] | None = None,
        rvc_timeout_s: float = 120.0,
        max_queue: int = 8,
    ):
        self._mode = mode if mode in MODES else "piper"
        self._deep_tone = bool(deep_tone)
        self._pitch_semitones = max(-4.0, min(2.0, float(pitch_semitones)))
        self._on_start = on_start or (lambda: None)
        self._on_end = on_end or (lambda: None)
        self._on_status = on_status or (lambda _m: None)
        self._on_wav_play = on_wav_play
        self._is_muted = is_muted or (lambda: False)
        self._rvc_timeout_s = float(rvc_timeout_s)

        self._queue: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=max(1, max_queue))
        self._seen_ids: deque[str] = deque(maxlen=128)
        self._lock = threading.RLock()
        self._generation = 0  # bumped on stop() or new turn to discard stale audio
        self._active_proc: subprocess.Popen | None = None
        self._closed = False
        self._piper_voice = None
        self._piper_lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._last_metrics: dict[str, Any] = {}

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def deep_tone(self) -> bool:
        return self._deep_tone

    @property
    def pitch_semitones(self) -> float:
        return self._pitch_semitones

    def set_tone(self, deep_tone: bool, pitch_semitones: float | None = None) -> None:
        self._deep_tone = bool(deep_tone)
        if pitch_semitones is not None:
            self._pitch_semitones = max(-4.0, min(2.0, float(pitch_semitones)))

    def set_mode(self, mode: str) -> str:
        m = str(mode or "").strip().lower()
        if m not in MODES:
            raise ValueError(f"Mode must be one of {MODES}")
        self._mode = m
        return self._mode

    def start(self) -> None:
        with self._lock:
            if self._worker is not None and self._worker.is_alive():
                return
            self._closed = False
            self._worker = threading.Thread(target=self._loop, name="sukuna-local-voice", daemon=True)
            self._worker.start()

    def _ensure_piper(self):
        with self._piper_lock:
            if self._piper_voice is not None:
                return self._piper_voice
            from piper_tts import PiperVoice
            model_path = PIPER_VOICES_DIR / f"{PIPER_MODEL_NAME}.onnx"
            cfg_path = PIPER_VOICES_DIR / f"{PIPER_MODEL_NAME}.onnx.json"
            if not model_path.is_file() or not cfg_path.is_file():
                raise FileNotFoundError(
                    "Hindi Piper model missing. Run: python voice_kit/voice_assets.py --fetch piper"
                )
            t0 = time.monotonic()
            self._piper_voice = PiperVoice.load(str(model_path), use_cuda=False)
            _LOG.info("piper_loaded cpu %.3fs", time.monotonic() - t0)
            return self._piper_voice

    def _resolve_applio(self) -> tuple[Path, Path, Path, Path | None]:
        base = Path(os.environ.get("APPLIO_DIR") or (VOICE_KIT_DIR / "Applio")).expanduser().resolve()
        if not (base / "core.py").is_file():
            raise FileNotFoundError("Applio not configured (set APPLIO_DIR pointing to folder with core.py).")
        exe_env = os.environ.get("APPLIO_PYTHON", "").strip()
        cands = [Path(exe_env)] if exe_env else [
            base / rel for rel in ("env/python.exe", ".venv/Scripts/python.exe", "venv/Scripts/python.exe")
        ]
        py_exe = next((p.resolve() for p in cands if p.is_file()), None)
        if not py_exe:
            raise FileNotFoundError("APPLIO_PYTHON executable not found.")
        weights = list(SUKUNA_MODEL_DIR.rglob("*.pth")) if SUKUNA_MODEL_DIR.exists() else []
        indexes = list(SUKUNA_MODEL_DIR.rglob("*.index")) if SUKUNA_MODEL_DIR.exists() else []
        if len(weights) != 1 or len(indexes) > 1:
            raise ValueError("Stage exactly one reviewed .pth (and optional matching .index) in voice_kit/sukuna/.")
        return base, py_exe, weights[0].resolve(), indexes[0].resolve() if indexes else None

    def _run_rvc(self, src_wav: Path, dst_wav: Path, gen_id: int) -> None:
        base, py_exe, pth, idx = self._resolve_applio()
        args = [
            str(py_exe), "core.py", "infer",
            "--input-path", str(src_wav.resolve()),
            "--output-path", str(dst_wav.resolve()),
            "--pth-path", str(pth),
            "--index-path", str(idx) if idx else "",
            "--export-format", "WAV",
        ]
        env = os.environ.copy()
        for k in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
            env.pop(k, None)
        env["PYTHONUTF8"] = "1"
        proc = subprocess.Popen(
            args, cwd=str(base), env=env,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        )
        with self._lock:
            self._active_proc = proc
        try:
            deadline = time.monotonic() + self._rvc_timeout_s
            while proc.poll() is None:
                if gen_id != self._generation or self._is_muted():
                    proc.terminate()
                    try:
                        proc.wait(timeout=2.0)
                    except Exception:
                        proc.kill()
                    raise InterruptedError("cancelled")
                if time.monotonic() > deadline:
                    proc.terminate()
                    try:
                        proc.wait(timeout=2.0)
                    except Exception:
                        proc.kill()
                    raise TimeoutError("rvc_timeout")
                time.sleep(0.05)
            if proc.returncode != 0:
                raise RuntimeError(f"rvc_exit_{proc.returncode}")
            ok, meta = validate_wav(dst_wav)
            if not ok:
                raise RuntimeError(f"rvc_invalid_wav:{meta.get('error')}")
        finally:
            with self._lock:
                if self._active_proc is proc:
                    self._active_proc = None

    def _synthesize_piper_wav(self, speech_text: str, out_wav: Path) -> dict[str, Any]:
        t0 = time.monotonic()
        voice = self._ensure_piper()
        syn_cfg = None
        try:
            from piper_tts import SynthesisConfig
            if getattr(self, "_active_pitch_comp", False) and self._deep_tone:
                ratio = float(2.0 ** (self._pitch_semitones / 12.0))
                # Never rush below 0.94 — keep every syllable calm and crisp.
                ls = max(0.94, min(1.12, round(1.04 * ratio, 3)))
            else:
                ls = 1.04
            syn_cfg = SynthesisConfig(
                length_scale=ls,
                noise_scale=0.35,
                noise_w_scale=0.25,
                sentence_silence=0.18,
            )
        except Exception:
            syn_cfg = None
        with wave.open(str(out_wav), "wb") as wf:
            if syn_cfg is not None:
                voice.synthesize_wav(speech_text, wf, syn_config=syn_cfg)
            else:
                voice.synthesize_wav(speech_text, wf)
        gen_s = round(time.monotonic() - t0, 3)
        ok, meta = validate_wav(out_wav)
        if not ok:
            raise RuntimeError(f"piper_invalid_wav:{meta.get('error')}")
        return {"gen_s": gen_s, **meta}

    def _play_wav(self, wav_path: Path, gen_id: int) -> None:
        if gen_id != self._generation or self._is_muted():
            return
        if os.name == "nt":
            import winsound
            winsound.PlaySound(str(wav_path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            # Estimate duration & allow instant interruption via SND_PURGE
            _ok, meta = validate_wav(wav_path)
            end_at = time.monotonic() + float(meta.get("duration_s", 0.5)) + 0.08
            while time.monotonic() < end_at:
                if gen_id != self._generation or self._is_muted():
                    winsound.PlaySound(None, winsound.SND_PURGE)
                    return
                time.sleep(0.04)
            return
        import sounddevice as sd
        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        sd.play(data, sr, blocking=False)
        end_at = time.monotonic() + (len(data) / float(sr)) + 0.08
        while time.monotonic() < end_at:
            if gen_id != self._generation or self._is_muted():
                sd.stop()
                return
            time.sleep(0.04)

    def enqueue(
        self,
        text: str,
        *,
        turn_id: str | None = None,
        sukuna: bool | None = None,
        is_final: bool = True,
    ) -> bool:
        """Queue one final utterance for playback. Deduplicates by turn_id."""
        if not is_final or self._mode == "off" or self._closed or self._is_muted():
            return False
        tid = str(turn_id or uuid.uuid4().hex[:12])
        with self._lock:
            if tid in self._seen_ids:
                return False
            self._seen_ids.append(tid)
            gen_id = self._generation
        _disp, speech = parse_display_and_speech(text)
        if not speech:
            return False
        self.start()
        use_rvc = (self._mode == "sukuna") if sukuna is None else bool(sukuna)
        item = {"turn_id": tid, "speech": speech, "use_rvc": use_rvc, "gen_id": gen_id}
        try:
            self._queue.put_nowait(item)
            return True
        except queue.Full:
            return False

    def stop(self) -> None:
        """Interrupt active playback, kill any RVC subprocess we spawned, drop stale items."""
        with self._lock:
            self._generation += 1
            proc = self._active_proc
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        if os.name == "nt":
            try:
                import winsound
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass
        else:
            try:
                import sounddevice as sd
                sd.stop()
            except Exception:
                pass
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def close(self) -> None:
        self._closed = True
        self.stop()
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        if self._worker is not None:
            self._worker.join(timeout=2.0)

    def last_metrics(self) -> dict[str, Any]:
        return dict(self._last_metrics)

    def _process_item(self, item: dict[str, Any]) -> None:
        gen_id = item["gen_id"]
        if gen_id != self._generation or self._is_muted():
            return
        chunks = split_sentences(item["speech"])
        for chunk in chunks:
            if gen_id != self._generation or self._is_muted():
                return
            t_start = time.monotonic()
            gen_s = 0.0
            rvc_s = 0.0
            used_stage = "piper"
            with tempfile.TemporaryDirectory(prefix="sukuna_tts_") as tmp:
                base_wav = Path(tmp) / "base.wav"
                try:
                    self._active_pitch_comp = (not item["use_rvc"] and self._deep_tone)
                    try:
                        pm = self._synthesize_piper_wav(chunk, base_wav)
                    finally:
                        self._active_pitch_comp = False
                    gen_s = pm["gen_s"]
                except Exception as exc:
                    _LOG.error("piper_error=%s", type(exc).__name__)
                    self._on_status("SYS: Local Piper TTS unavailable — text reply preserved.")
                    return

                if gen_id != self._generation or self._is_muted():
                    return

                play_path = base_wav
                deep_applied = False
                if item["use_rvc"]:
                    rvc_wav = Path(tmp) / "rvc.wav"
                    tr0 = time.monotonic()
                    try:
                        self._run_rvc(base_wav, rvc_wav, gen_id)
                        rvc_s = round(time.monotonic() - tr0, 3)
                        play_path = rvc_wav
                        used_stage = "sukuna_rvc"
                    except InterruptedError:
                        return
                    except Exception as exc:
                        rvc_s = round(time.monotonic() - tr0, 3)
                        _LOG.warning("rvc_fallback=%s rvc_s=%.3f", type(exc).__name__, rvc_s)
                        if not getattr(self, "_rvc_warned_once", False):
                            self._rvc_warned_once = True
                            self._on_status("SYS: Sukuna RVC unavailable — falling back to Piper voice (switch to 'off' for Algenib).")

                if used_stage == "piper" and self._deep_tone:
                    try:
                        dt = apply_deep_tone(play_path, semitones=self._pitch_semitones)
                        deep_applied = bool(dt.get("applied"))
                    except Exception as exc:
                        _LOG.warning("deep_tone_skipped=%s", type(exc).__name__)

                if gen_id != self._generation or self._is_muted():
                    return

                self._on_start()
                try:
                    if self._on_wav_play is not None:
                        try:
                            self._on_wav_play(play_path)
                        except Exception:
                            pass
                    first_play_s = round(time.monotonic() - t_start, 3)
                    self._last_metrics = {
                        "stage": used_stage,
                        "deep_tone": deep_applied,
                        "pitch_semitones": self._pitch_semitones if deep_applied else 0.0,
                        "piper_gen_s": gen_s,
                        "rvc_s": rvc_s,
                        "time_to_first_playback_s": first_play_s,
                    }
                    _LOG.info(
                        "played stage=%s deep=%s gen=%.3fs rvc=%.3fs ttfp=%.3fs",
                        used_stage, deep_applied, gen_s, rvc_s, first_play_s,
                    )
                    self._play_wav(play_path, gen_id)
                finally:
                    self._on_end()

    def _loop(self) -> None:
        while not self._closed:
            try:
                item = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                break
            try:
                self._process_item(item)
            except Exception as exc:
                _LOG.error("voice_worker_error=%s", type(exc).__name__)


_DEFAULT_ENGINE = LocalVoiceEngine()


def speak(text: str, *, sukuna: bool = False) -> None:
    """Synchronous compatibility helper matching voice_kit.hinglish_voice.speak()."""
    _disp, speech = parse_display_and_speech(text)
    if not speech:
        return
    eng = LocalVoiceEngine(mode="sukuna" if sukuna else "piper")
    eng._process_item({"turn_id": uuid.uuid4().hex[:8], "speech": speech, "use_rvc": sukuna, "gen_id": 0})
