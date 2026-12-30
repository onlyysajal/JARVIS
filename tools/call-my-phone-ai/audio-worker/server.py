"""
AI Caller — Local Low-Latency Audio Worker (STT + TTS)
Runs on Python 3.11 alongside the Node 24 bridge on 127.0.0.1:8790.

TTS Priority:
  1. Kokoro-82M ONNX (natural human voice — default 'bm_george' British male for Jarvis, 24 kHz)
  2. Piper ONNX fallback (if Kokoro model files are missing, 22.05 kHz)

STT:
  faster-whisper 'base.en' (probes CUDA first; automatically uses fast CPU int8 with 8 threads if cublas64_12.dll missing)
"""

import asyncio
import glob
import json
import os
import queue
import site
import threading
import time
from pathlib import Path
from typing import Optional

# Ensure pip-installed NVIDIA CUDA DLLs (e.g. cublas64_12.dll) are discoverable on Windows
if os.name == "nt":
    for _sp in site.getsitepackages():
        for _bin in glob.glob(os.path.join(_sp, "nvidia", "*", "bin")):
            if os.path.isdir(_bin):
                try:
                    os.add_dll_directory(_bin)
                except OSError:
                    pass
                os.environ["PATH"] = _bin + os.pathsep + os.environ.get("PATH", "")

import numpy as np
import websockets

try:
    from faster_whisper import WhisperModel
except ImportError:
    WhisperModel = None  # type: ignore

try:
    from kokoro_onnx import Kokoro
except ImportError:
    Kokoro = None  # type: ignore

try:
    from piper import PiperVoice
except ImportError:
    PiperVoice = None  # type: ignore

SAMPLE_RATE = 16000
ROOT_DIR = Path(__file__).parent
MODELS_DIR = ROOT_DIR / "models"
DEFAULT_WHISPER_MODEL = os.environ.get("WHISPER_MODEL", "base.en")
DEFAULT_KOKORO_VOICE = os.environ.get("KOKORO_VOICE", "bm_george")  # Crisp British male (Jarvis!)
DEFAULT_KOKORO_SPEED = float(os.environ.get("KOKORO_SPEED", "1.08"))
DEFAULT_PIPER_VOICE = os.environ.get("PIPER_VOICE", "en_US-lessac-medium")

# Tuned for natural full-sentence turn-taking (avoids splitting mid-sentence!)
SPEECH_RMS_THRESHOLD = float(os.environ.get("VAD_RMS_THRESHOLD", "230"))
SILENCE_END_SEC = float(os.environ.get("VAD_SILENCE_SEC", "0.58"))
MIN_SPEECH_SEC = 0.25


def load_whisper():
    if WhisperModel is None:
        raise RuntimeError("faster-whisper is not installed. Run audio-worker/setup.ps1.")
    try:
        print(f"[audio-worker] Loading faster-whisper '{DEFAULT_WHISPER_MODEL}' on CUDA (int8_float16)...")
        m = WhisperModel(DEFAULT_WHISPER_MODEL, device="cuda", compute_type="int8_float16")
        segs, _ = m.transcribe(np.zeros(4000, dtype=np.float32), language="en", beam_size=1, vad_filter=False)
        list(segs)
        print("[audio-worker] CUDA STT verified OK!")
        return m
    except Exception as exc:
        print(f"[audio-worker] CUDA STT unavailable ({exc}); using CPU int8 (8 threads)...")
        return WhisperModel(DEFAULT_WHISPER_MODEL, device="cpu", compute_type="int8", cpu_threads=8)


def load_tts():
    kokoro_onnx = MODELS_DIR / "kokoro-v1.0.onnx"
    kokoro_voices = MODELS_DIR / "voices-v1.0.bin"
    if Kokoro is not None and kokoro_onnx.exists() and kokoro_voices.exists():
        os.environ.setdefault("ONNX_PROVIDER", "CUDAExecutionProvider")
        print(f"[audio-worker] Loading Kokoro-82M voice '{DEFAULT_KOKORO_VOICE}' (speed={DEFAULT_KOKORO_SPEED})...")
        k = Kokoro(str(kokoro_onnx), str(kokoro_voices))
        lang = "en-gb" if DEFAULT_KOKORO_VOICE.startswith("b") else "en-us"
        # Warm up GPU kernels twice so live call replies don't eat cuDNN compile time
        k.create("Ready, sir.", voice=DEFAULT_KOKORO_VOICE, speed=DEFAULT_KOKORO_SPEED, lang=lang)
        print(f"[audio-worker] Kokoro-82M ready (24kHz, providers={k.sess.get_providers()})!")
        return ("kokoro", k, 24000)

    if PiperVoice is not None:
        candidates = list(MODELS_DIR.glob(f"{DEFAULT_PIPER_VOICE}*.onnx"))
        if candidates:
            onnx_path = str(candidates[0])
            print(f"[audio-worker] Falling back to Piper voice: {onnx_path}")
            pv = PiperVoice.load(onnx_path)
            sr = getattr(getattr(pv, "config", None), "sample_rate", 22050)
            return ("piper", pv, sr)

    raise FileNotFoundError("No TTS model found in models/. Run Kokoro or Piper setup.")


WHISPER = None
TTS_KIND = None
TTS_ENGINE = None
TTS_SAMPLE_RATE = 24000


async def handle_client(ws):
    print("[audio-worker] Bridge connected")
    await ws.send(json.dumps({"type": "tts_config", "sampleRate": TTS_SAMPLE_RATE, "engine": TTS_KIND, "voice": DEFAULT_KOKORO_VOICE}))

    loop = asyncio.get_running_loop()
    speech_chunks: list[np.ndarray] = []
    in_speech = False
    silence_samples = 0
    speech_samples = 0
    total_samples = 0
    peak_rms = 0.0
    cancel_tts = threading.Event()
    tts_queue: "queue.Queue[Optional[str]]" = queue.Queue()
    is_tts_playing = False
    stop_flag = False

    def send_pcm_bytes(audio_bytes: bytes):
        if cancel_tts.is_set() or stop_flag:
            return
        # Stream in ~120ms slices so barge-in stops audio immediately
        slice_bytes = int(TTS_SAMPLE_RATE * 0.12) * 2
        for off in range(0, len(audio_bytes), slice_bytes):
            if cancel_tts.is_set() or stop_flag:
                break
            fut = asyncio.run_coroutine_threadsafe(ws.send(audio_bytes[off:off + slice_bytes]), loop)
            fut.result(timeout=5)

    def tts_thread_fn():
        nonlocal is_tts_playing
        lang = "en-gb" if DEFAULT_KOKORO_VOICE.startswith("b") else "en-us"
        while not stop_flag:
            text = tts_queue.get()
            if text is None:
                break
            cancel_tts.clear()
            is_tts_playing = True
            t0 = time.time()
            try:
                if TTS_KIND == "kokoro":
                    samples, _sr = TTS_ENGINE.create(
                        text,
                        voice=DEFAULT_KOKORO_VOICE,
                        speed=DEFAULT_KOKORO_SPEED,
                        lang=lang,
                    )
                    pcm = np.clip(samples * 32767.0, -32768, 32767).astype(np.int16)
                    print(f"[audio-worker] Kokoro synth {len(text)} chars in {time.time()-t0:.2f}s ({len(pcm)/TTS_SAMPLE_RATE:.2f}s audio)")
                    send_pcm_bytes(pcm.tobytes())
                else:
                    for chunk in TTS_ENGINE.synthesize(text):
                        if cancel_tts.is_set() or stop_flag:
                            break
                        audio_bytes = getattr(chunk, "audio_int16_bytes", None)
                        if audio_bytes is None:
                            audio_bytes = np.asarray(chunk, dtype=np.int16).tobytes()
                        send_pcm_bytes(audio_bytes)
            except Exception as exc:
                print(f"[audio-worker] TTS error: {exc}")
            finally:
                is_tts_playing = False

    tts_thread = threading.Thread(target=tts_thread_fn, daemon=True)
    tts_thread.start()

    async def transcribe_and_emit(audio_int16: np.ndarray):
        global WHISPER
        if len(audio_int16) < int(SAMPLE_RATE * MIN_SPEECH_SEC):
            return
        audio_f32 = audio_int16.astype(np.float32) / 32768.0
        t0 = time.time()

        def run_stt() -> str:
            global WHISPER
            try:
                segments, _ = WHISPER.transcribe(
                    audio_f32,
                    language="en",
                    beam_size=1,
                    vad_filter=False,
                    without_timestamps=True,
                )
                return " ".join(s.text.strip() for s in segments).strip()
            except Exception as exc:
                print(f"[audio-worker] STT error ({exc}); retrying on CPU int8...")
                WHISPER = WhisperModel(DEFAULT_WHISPER_MODEL, device="cpu", compute_type="int8", cpu_threads=8)
                segments, _ = WHISPER.transcribe(
                    audio_f32,
                    language="en",
                    beam_size=1,
                    vad_filter=False,
                    without_timestamps=True,
                )
                return " ".join(s.text.strip() for s in segments).strip()

        try:
            text = await loop.run_in_executor(None, run_stt)
        except Exception as exc:
            print(f"[audio-worker] STT fatal error: {exc}")
            return
        if text:
            stt_ms = int((time.time() - t0) * 1000)
            print(f"[audio-worker] STT ({stt_ms}ms): {text}")
            await ws.send(json.dumps({"type": "transcript", "text": text, "sttMs": stt_ms, "ts": int(time.time() * 1000)}))

    try:
        async for message in ws:
            if isinstance(message, bytes):
                samples = np.frombuffer(message, dtype=np.int16)
                if samples.size == 0:
                    continue
                rms = float(np.sqrt(np.mean(samples.astype(np.float32) ** 2)))
                total_samples += samples.size
                if rms > peak_rms:
                    peak_rms = rms
                if total_samples >= SAMPLE_RATE * 3:
                    print(f"[audio-worker] mic_peak_rms={peak_rms:.1f} (thr={SPEECH_RMS_THRESHOLD}, tts={is_tts_playing})")
                    total_samples = 0
                    peak_rms = 0.0

                active_threshold = SPEECH_RMS_THRESHOLD * 2.2 if is_tts_playing else SPEECH_RMS_THRESHOLD
                if rms >= active_threshold:
                    if not in_speech:
                        in_speech = True
                        silence_samples = 0
                        speech_samples = 0
                        speech_chunks.clear()
                        print(f"[audio-worker] speech_start rms={rms:.1f} (tts={is_tts_playing})")
                        if is_tts_playing:
                            cancel_tts.set()
                            while not tts_queue.empty():
                                try:
                                    tts_queue.get_nowait()
                                except queue.Empty:
                                    break
                            await ws.send(json.dumps({"type": "barge_in", "ts": int(time.time() * 1000)}))
                    speech_chunks.append(samples)
                    speech_samples += samples.size
                    silence_samples = 0
                elif in_speech:
                    speech_chunks.append(samples)
                    silence_samples += samples.size
                    if silence_samples >= int(SAMPLE_RATE * SILENCE_END_SEC):
                        utterance = np.concatenate(speech_chunks)
                        speech_chunks.clear()
                        in_speech = False
                        silence_samples = 0
                        if speech_samples >= int(SAMPLE_RATE * MIN_SPEECH_SEC):
                            asyncio.create_task(transcribe_and_emit(utterance))
            else:
                data = json.loads(message)
                mtype = data.get("type")
                if mtype == "speak":
                    text = str(data.get("text", "")).strip()
                    if text:
                        tts_queue.put(text)
                elif mtype == "cancel_tts":
                    cancel_tts.set()
                    while not tts_queue.empty():
                        try:
                            tts_queue.get_nowait()
                        except queue.Empty:
                            break
                elif mtype == "stop":
                    cancel_tts.set()
                    break
    except websockets.ConnectionClosed:
        pass
    finally:
        stop_flag = True
        cancel_tts.set()
        tts_queue.put(None)
        print("[audio-worker] Bridge disconnected")


async def main():
    global WHISPER, TTS_KIND, TTS_ENGINE, TTS_SAMPLE_RATE
    WHISPER = load_whisper()
    TTS_KIND, TTS_ENGINE, TTS_SAMPLE_RATE = load_tts()
    port = int(os.environ.get("AUDIO_WORKER_PORT", "8790"))
    print(f"[audio-worker] Ready on ws://127.0.0.1:{port} (tts={TTS_KIND} @ {TTS_SAMPLE_RATE}Hz)")
    async with websockets.serve(handle_client, "127.0.0.1", port, max_size=4 * 1024 * 1024):
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
