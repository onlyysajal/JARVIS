"""Local Hinglish voice for a Python assistant (Windows x64, Python 3.11/3.12).

Run in your assistant's Python environment:
    python -m pip install piper-tts==1.9.2
    python hinglish_voice.py --setup
    python hinglish_voice.py --check
    python hinglish_voice.py "Haan, main ready hoon. Batao, kya karna hai?"

To add the optional Sukuna voice:
  1. Set up standalone Applio (Gradio) with core.py and its Python environment.
     https://docs.applio.org/getting-started/installation/
     Run it once to initialize its assets. In PowerShell, for example:
         $env:APPLIO_DIR = 'C:\\Applio'
     Set APPLIO_PYTHON to the full path of its Python interpreter if needed.
  2. Extract a trusted RVC model's .pth and matching .index into a subfolder
     named sukuna beside this script. The English model listing is
     https://voice-models.com/model/1ml49jUxhkK
     Community models are separate downloads. Check their usage permissions
     and provenance. Untrusted .pth files can execute code when loaded.
  3. Run python hinglish_voice.py --check --sukuna
     Then run python hinglish_voice.py --sukuna "Haan, system ready hai."

Assistant integration:
    from hinglish_voice import speak
    speak("हाँ, सिस्टम रेडी है। अब क्या करना है?", sukuna=True)

For natural Hinglish, ask your LLM for separate display and speech fields:
    "Write display in Roman Hinglish. Write speech with the same words
    phonetically in Devanagari, including English terms. Spell out numbers
    and acronyms as spoken. Omit Markdown, URLs and code from speech."
    Example: {"display":"Meeting kab hai?", "speech":"मीटिंग कब है?"}
Pass the speech field to speak(). For async code use await asyncio.to_thread(
speak, speech, sukuna=True). Playback blocks until complete. Piper is cached.
Applio starts a separate process per reply, which adds latency on CPU.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import threading
import wave
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODEL = "hi_IN-rohan-medium"
VOICES = ROOT / "voices"
LOCK = threading.Lock()

# Common short replies only. The LLM speech field handles arbitrary sentences.
WORDS = dict(pair.split("=", 1) for pair in """
aage=आगे aaj=आज aap=आप aapka=आपका aapke=आपके aapki=आपकी aapko=आपको aapne=आपने ab=अब
abhi=अभी accha=अच्छा achha=अच्छा achhe=अच्छे alarm=अलार्म assistant=असिस्टेंट aur=और
baj=बज baja=बजा baje=बजे bajkar=बजकर band=बंद bata=बता bataiye=बताइए batao=बताओ bees=बीस
bhi=भी bilkul=बिल्कुल boliye=बोलिए bolo=बोलो boss=बॉस browser=ब्राउज़र call=कॉल
chahiye=चाहिए chalo=चलो char=चार check=चेक cheez=चीज़ chrome=क्रोम close=क्लोज़ code=कोड
complete=कम्प्लीट das=दस de=दे deta=देता di=दी din=दिन dinbhar=दिनभर diya=दिया do=दो
done=डन download=डाउनलोड downloaded=डाउनलोडेड dunga=दूँगा ek=एक email=ईमेल
english=इंग्लिश file=फ़ाइल gaya=गया gayi=गई good=गुड ha=हाँ haan=हाँ haanji=हाँजी hai=है
hain=हैं hello=हेलो hindi=हिंदी ho=हो hoga=होगा hogi=होगी hoon=हूँ hu=हूँ hua=हुआ hum=हम
hun=हूँ is=इज़ jawab=जवाब ji=जी ka=का kaam=काम kab=कब kaha=कहा kahan=कहाँ kaisa=कैसा
kaise=कैसे kaisi=कैसी kal=कल kar=कर karna=करना karni=करनी karo=करो karoon=करूँ
karta=करता karu=करूँ karun=करूँ kaun=कौन ke=के khatam=ख़त्म khol=खोल ki=की kis=किस
kitna=कितना kitne=कितने kitni=कितनी ko=को kuch=कुछ kya=क्या kyu=क्यूँ kyun=क्यूँ
laptop=लैपटॉप liye=लिए madad=मदद mai=मैं mail=मेल main=मैं meeting=मीटिंग mein=में
mera=मेरा meri=मेरी message=मैसेज minute=मिनट minutes=मिनट morning=मॉर्निंग naam=नाम
nahi=नहीं nahin=नहीं namaste=नमस्ते offline=ऑफलाइन ok=ओके okay=ओके online=ऑनलाइन
open=ओपन paanch=पाँच par=पर pe=पे phir=फिर please=प्लीज़ python=पाइथन raha=रहा rahe=रहे
rahi=रही ready=रेडी reminder=रिमाइंडर sab=सब sakta=सकता save=सेव sawaal=सवाल sawal=सवाल
schedule=शेड्यूल se=से send=सेंड set=सेट shaam=शाम shuru=शुरू sir=सर start=स्टार्ट
subah=सुबह sukuna=सुकुना sun=सुन suno=सुनो system=सिस्टम tak=तक teen=तीन thanks=थैंक्स
theek=ठीक thik=ठीक time=टाइम tum=तुम tumhara=तुम्हारा tumhari=तुम्हारी update=अपडेट
ya=या yes=येस your=योर
""".split())
WORDS.update({'ai': 'ए आई', 'api': 'ए पी आई', 'cpu': 'सी पी यू', 'gpu': 'जी पी यू', 'pm': 'पी एम', 'am': 'ए एम'})


def prepare(text: str) -> str:
    """Keep Devanagari intact. Unknown Roman words are passed through."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Pass a non-empty spoken reply.")
    text = " ".join(text.split())
    if not re.search(r"[A-Za-z0-9\u0900-\u0963\u0966-\u096f]", text):
        raise ValueError("The reply has no speakable text.")
    text = re.sub(r"[A-Za-z]+", lambda m: WORDS.get(m[0].lower(), m[0]), text)
    return re.sub(r"(?<=[\u0900-\u0963])\.(?=\s|$)", "।", text)


@lru_cache(maxsize=1)
def _voice():
    from piper_tts import PiperVoice
    path = VOICES / (MODEL + ".onnx")
    if not path.is_file() or not Path(str(path) + ".json").is_file():
        raise FileNotFoundError("Run python hinglish_voice.py --setup first.")
    return PiperVoice.load(str(path), use_cuda=False)


def _applio():
    base = Path(os.environ.get("APPLIO_DIR") or ROOT / "Applio").expanduser().resolve()
    if not (base / "core.py").is_file():
        raise FileNotFoundError("Set APPLIO_DIR to your standalone Applio folder containing core.py.")
    exe = os.getenv("APPLIO_PYTHON")
    candidates = [Path(exe)] if exe else [base / item for item in (
        "env/python.exe", ".venv/Scripts/python.exe", "venv/Scripts/python.exe",
        "env/Scripts/python.exe", ".venv/bin/python", "venv/bin/python")]
    python = next((p.absolute() for p in candidates if p.is_file()), None)
    if not python:
        raise FileNotFoundError("Set APPLIO_PYTHON to Applio's Python executable.")
    folder = ROOT / "sukuna"
    weights, indexes = list(folder.rglob("*.pth")), list(folder.rglob("*.index"))
    if len(weights) != 1 or len(indexes) > 1:
        raise ValueError("Extract one trusted RVC .pth and its optional .index into " + str(folder))
    return base, python, weights[0], indexes[0] if indexes else None


def _convert(source: Path, target: Path, config: tuple) -> None:
    base, python, weights, index = config
    args = [str(python), "core.py", "infer", "--input-path", str(source),
            "--output-path", str(target), "--pth-path", str(weights),
            "--index-path", str(index) if index else "", "--export-format", "WAV"]
    env = os.environ.copy()
    for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
        env.pop(key, None)
    env["PYTHONUTF8"] = "1"
    subprocess.run(args, cwd=base, env=env, check=True, timeout=240)
    if not target.is_file() or target.stat().st_size <= 44:
        raise RuntimeError("Applio did not produce a usable WAV. Check its inference log.")


def speak(text: str, *, sukuna: bool = False) -> None:
    """Play one spoken reply on Windows. No remote TTS or text upload."""
    import winsound
    speech = prepare(text)
    with LOCK, tempfile.TemporaryDirectory(prefix="hinglish_") as tmp:
        config = _applio() if sukuna else None
        audio = Path(tmp) / "reply.wav"
        voice = _voice()
        with wave.open(str(audio), "wb") as out:
            voice.synthesize_wav(speech, out)
        if config is not None:
            result = Path(tmp) / "converted.wav"
            _convert(audio, result, config)
            audio = result
        winsound.PlaySound(str(audio), winsound.SND_FILENAME | winsound.SND_NODEFAULT)


def main() -> None:
    parser = argparse.ArgumentParser(description="Local Hinglish voice for Windows.")
    parser.add_argument("text", nargs="?", default="Haan, main ready hoon. Batao, kya karna hai?")
    parser.add_argument("--setup", action="store_true", help="Download the Hindi Piper voice once.")
    parser.add_argument("--check", action="store_true", help="Load Piper and check paths without playback.")
    parser.add_argument("--sukuna", action="store_true", help="Use your local Applio and RVC files.")
    parser.add_argument("--preview", action="store_true", help="Print pronunciation text only.")
    opts = parser.parse_args()
    if opts.preview:
        print(prepare(opts.text))
        return
    if opts.setup:
        VOICES.mkdir(exist_ok=True)
        (ROOT / "sukuna").mkdir(exist_ok=True)
        subprocess.run([sys.executable, "-m", "piper_tts.download_voices", MODEL],
                       cwd=VOICES, check=True)
    if opts.setup or opts.check:
        _voice()
        print("Piper loaded on CPU:", MODEL)
        if opts.sukuna:
            print("Applio and model paths found:", _applio()[2].name)
        return
    speak(opts.text, sukuna=opts.sukuna)


if __name__ == "__main__":
    try:
        main()
    except (ImportError, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from exc
