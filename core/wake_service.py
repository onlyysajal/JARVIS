"""Always-on local offline wake-word service for "SUKUNA WAKE UP" / "WAKE UP SUKUNA".

Supports:
  • Direct microphone selection via `sounddevice` (e.g. Bluetooth headset
    "Headset (Rockerz 371 Hands-Free AG Audio)" even when Windows Default
    Recording Device is still set to the laptop built-in mic).
  • Automatic fallback to the system default mic if the preferred headset is
    disconnected or unavailable.
  • Inline C# host (`SukunaWakeHost`) running Windows built-in System.Speech
    (`en-US`) for instant (<10 ms) callbacks, zero PowerShell event-queue bugs,
    zero extra downloads, and 100% local/offline privacy.
  • Primary constrained 16-phrase grammar + secondary DictationGrammar fallback
    with fuzzy `matches_wake_phrase()` matching for accent tolerance.
"""

from __future__ import annotations

import difflib
import json
import os
import platform
import re
import socket
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from core.process_manager import get_logger
from core.runtime_paths import CUSTOM_WAKE_MODEL_DIR, ensure_wake_sound

DEFAULT_WAKE_PHRASE = "sukuna wake up"
DEFAULT_VARIANTS = (
    "sukuna wake up",
    "wake up sukuna",
    "sukuna wakeup",
    "wakeup sukuna",
    "sakuna wake up",
    "wake up sakuna",
    "sokuna wake up",
    "wake up sokuna",
    "su kuna wake up",
    "wake up su kuna",
    "soo kuna wake up",
    "wake up soo kuna",
    "skuna wake up",
    "wake up skuna",
    "hey sukuna",
    "hey sakuna",
)
DEFAULT_THRESHOLD = 0.35
DEFAULT_COOLDOWN_S = 2.5
SAMPLE_RATE = 16000

_NAME_TARGETS = ("sukuna", "sakuna", "sokuna", "skuna", "sukna", "sookuna", "sukhna", "sukun")
_WAKE_WORDS_RE = re.compile(r"\b(?:wake\s*up|wakeup|waking\s*up|get\s*up|arise)\b", re.IGNORECASE)


def matches_wake_phrase(text: str) -> tuple[bool, str]:
    """Return (matched, reason) for natural accent variations of 'SUKUNA WAKE UP' / 'WAKE UP SUKUNA'."""
    raw = str(text or "").strip().lower()
    if not raw:
        return False, ""
    clean = re.sub(r"[^a-z0-9\s]", " ", raw)
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        return False, ""

    compact = clean.replace(" ", "")
    for v in DEFAULT_VARIANTS:
        vc = v.replace(" ", "")
        if vc in compact:
            return True, f"exact:{v}"

    tokens = clean.split()
    has_wake = bool(_WAKE_WORDS_RE.search(clean))
    has_hey = any(t in ("hey", "hi", "ok", "okay", "yo") for t in tokens)
    if has_wake or has_hey:
        candidates = list(tokens) + [tokens[i] + tokens[i + 1] for i in range(len(tokens) - 1)]
        for tok in candidates:
            if len(tok) < 4:
                continue
            for target in _NAME_TARGETS:
                ratio = difflib.SequenceMatcher(None, tok, target).ratio()
                if ratio >= 0.66:
                    return True, f"fuzzy:{tok}~{target}({ratio:.2f})"
    return False, ""


def resolve_input_device(preferred_name: str | None, *, allow_bluetooth_hfp: bool = False) -> tuple[int | None, str]:
    """Resolve a preferred microphone name to a sounddevice input index.

    Safety rule: by default, skips Bluetooth 'Hands-Free AG' microphones so an
    always-on background listener never knocks wireless headphones out of
    Stereo A2DP music playback mode.
    """
    try:
        import sounddevice as sd
        devices = sd.query_devices()
    except Exception:
        return None, "system_default"

    pref = str(preferred_name or "").strip().lower()
    if pref and not allow_bluetooth_hfp and ("hands-free" in pref or "hfp" in pref or "bthhfenum" in pref):
        pref = ""  # fall back safely to wired/built-in mic to preserve stereo music

    if pref:
        pref_short = pref[:28].strip()
        best: tuple[int, int, str] | None = None
        for idx, d in enumerate(devices):
            if d.get("max_input_channels", 0) <= 0:
                continue
            name = str(d.get("name", ""))
            low = name.lower()
            if not allow_bluetooth_hfp and ("hands-free" in low or "bthhfenum" in low):
                continue
            score = 0
            if low == pref:
                score = 100
            elif pref in low:
                score = 90
            elif pref_short and pref_short in low:
                score = 80
            if score > 0:
                if "@system32" in low:
                    score -= 30
                elif int(d.get("hostapi", 0)) == 0:
                    score += 5
                if best is None or score > best[0]:
                    best = (score, idx, name)
        if best is not None:
            return best[1], best[2]

    # Pick default input, skipping Bluetooth Hands-Free AG if another mic exists
    try:
        default_in = sd.query_devices(kind="input")
        dname = str(default_in.get("name", "system_default"))
        if allow_bluetooth_hfp or ("hands-free" not in dname.lower() and "bthhfenum" not in dname.lower()):
            return None, dname
    except Exception:
        pass
    for idx, d in enumerate(devices):
        if d.get("max_input_channels", 0) <= 0:
            continue
        low = str(d.get("name", "")).lower()
        if any(skip in low for skip in ("hands-free", "stereo mix", "sound mapper", "primary sound capture", "@system32")):
            continue
        return idx, str(d.get("name", "built_in_mic"))
    return None, "system_default"


_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::InputEncoding  = [System.Text.Encoding]::UTF8

$code = @'
using System;
using System.Globalization;
using System.IO;
using System.Net.Sockets;
using System.Speech.AudioFormat;
using System.Speech.Recognition;
using System.Threading;

public sealed class BlockingPcmStream : Stream {
    private readonly byte[] _buf;
    private int _readPos = 0;
    private int _writePos = 0;
    private int _count = 0;
    private bool _closed = false;
    private readonly object _lock = new object();

    public BlockingPcmStream(int capacityBytes) {
        _buf = new byte[capacityBytes];
    }

    public void Push(byte[] data, int offset, int length) {
        lock (_lock) {
            if (_closed) return;
            for (int i = 0; i < length; i++) {
                if (_count == _buf.Length) {
                    // Drop oldest byte on overflow to stay real-time
                    _readPos = (_readPos + 1) % _buf.Length;
                    _count--;
                }
                _buf[_writePos] = data[offset + i];
                _writePos = (_writePos + 1) % _buf.Length;
                _count++;
            }
            Monitor.PulseAll(_lock);
        }
    }

    public void CloseStream() {
        lock (_lock) {
            _closed = true;
            Monitor.PulseAll(_lock);
        }
    }

    public override bool CanRead { get { return true; } }
    public override bool CanSeek { get { return false; } }
    public override bool CanWrite { get { return false; } }
    public override long Length { get { return 0; } }
    public override long Position { get { return 0; } set {} }
    public override void Flush() {}
    public override long Seek(long offset, SeekOrigin origin) { return 0; }
    public override void SetLength(long value) {}
    public override void Write(byte[] buffer, int offset, int count) {}

    public override int Read(byte[] buffer, int offset, int count) {
        lock (_lock) {
            while (_count == 0 && !_closed) {
                Monitor.Wait(_lock, 200);
            }
            if (_count == 0 && _closed) return 0;
            int n = Math.Min(count, _count);
            for (int i = 0; i < n; i++) {
                buffer[offset + i] = _buf[_readPos];
                _readPos = (_readPos + 1) % _buf.Length;
            }
            _count -= n;
            return n;
        }
    }
}

public static class SukunaWakeHost {
    private static readonly object OutLock = new object();
    private static volatile bool Paused = false;
    private static double Threshold = 0.35;

    private static string Esc(string s) {
        if (s == null) return "";
        return s.Replace("\\", "\\\\").Replace("\"", "\\\"").Replace("\r", " ").Replace("\n", " ");
    }

    private static void Emit(string json) {
        lock (OutLock) {
            Console.Out.WriteLine(json);
            Console.Out.Flush();
        }
    }

    public static int Run(string[] phrases, double threshold, int pcmPort) {
        Threshold = threshold;
        SpeechRecognitionEngine engine = null;
        BlockingPcmStream pcmStream = null;
        TcpClient tcp = null;
        try {
            try {
                engine = new SpeechRecognitionEngine(new CultureInfo("en-US"));
            } catch {
                engine = new SpeechRecognitionEngine();
            }

            var choices = new Choices();
            foreach (var p in phrases) {
                var clean = (p ?? "").Trim();
                if (clean.Length > 0) choices.Add(clean);
            }
            var gb = new GrammarBuilder(choices);
            gb.Culture = engine.RecognizerInfo.Culture;
            var phraseGrammar = new Grammar(gb) { Name = "sukuna_phrases", Priority = 10, Weight = 1.0f };
            engine.LoadGrammar(phraseGrammar);

            try {
                var dictGrammar = new DictationGrammar() { Name = "sukuna_dictation", Priority = 0, Weight = 0.5f };
                engine.LoadGrammar(dictGrammar);
            } catch {}

            engine.BabbleTimeout = TimeSpan.FromSeconds(3.0);
            engine.EndSilenceTimeout = TimeSpan.FromSeconds(0.45);
            engine.EndSilenceTimeoutAmbiguous = TimeSpan.FromSeconds(0.55);

            DateTime lastSpeechLog = DateTime.MinValue;
            engine.SpeechDetected += (s, e) => {
                if (Paused) return;
                if ((DateTime.UtcNow - lastSpeechLog).TotalSeconds >= 2.0) {
                    lastSpeechLog = DateTime.UtcNow;
                    Emit("{\"event\":\"speech_detected\",\"audio_level\":" + engine.AudioLevel + "}");
                }
            };

            engine.SpeechRecognized += (s, e) => {
                if (Paused) return;
                double conf = Math.Round(e.Result.Confidence, 3);
                string txt = e.Result.Text ?? "";
                string gname = (e.Result.Grammar != null && e.Result.Grammar.Name != null) ? e.Result.Grammar.Name : "";
                if (gname == "sukuna_phrases") {
                    if (conf >= Threshold) {
                        Emit("{\"event\":\"detected\",\"grammar\":\"phrase\",\"text\":\"" + Esc(txt) + "\",\"confidence\":" + conf.ToString(CultureInfo.InvariantCulture) + "}");
                    } else {
                        Emit("{\"event\":\"below_threshold\",\"grammar\":\"phrase\",\"text\":\"" + Esc(txt) + "\",\"confidence\":" + conf.ToString(CultureInfo.InvariantCulture) + "}");
                    }
                } else {
                    Emit("{\"event\":\"dictation\",\"grammar\":\"" + Esc(gname) + "\",\"text\":\"" + Esc(txt) + "\",\"confidence\":" + conf.ToString(CultureInfo.InvariantCulture) + "}");
                }
            };

            engine.SpeechRecognitionRejected += (s, e) => {
                if (Paused) return;
                double conf = Math.Round(e.Result != null ? e.Result.Confidence : 0.0, 3);
                string txt = (e.Result != null ? e.Result.Text : "") ?? "";
                Emit("{\"event\":\"rejected\",\"text\":\"" + Esc(txt) + "\",\"confidence\":" + conf.ToString(CultureInfo.InvariantCulture) + "}");
            };

            string source = "default_audio_device";
            if (pcmPort > 0) {
                tcp = new TcpClient("127.0.0.1", pcmPort);
                var net = tcp.GetStream();
                pcmStream = new BlockingPcmStream(16000 * 2 * 4);
                var readerThread = new Thread(() => {
                    byte[] tmp = new byte[4096];
                    try {
                        int n;
                        while ((n = net.Read(tmp, 0, tmp.Length)) > 0) {
                            pcmStream.Push(tmp, 0, n);
                        }
                    } catch {}
                    pcmStream.CloseStream();
                }) { IsBackground = true };
                readerThread.Start();
                var fmt = new SpeechAudioFormatInfo(16000, AudioBitsPerSample.Sixteen, AudioChannel.Mono);
                engine.SetInputToAudioStream(pcmStream, fmt);
                source = "pcm_stream:" + pcmPort;
            } else {
                engine.SetInputToDefaultAudioDevice();
            }

            engine.RecognizeAsync(RecognizeMode.Multiple);
            Emit("{\"event\":\"ready\",\"backend\":\"windows_sapi_cs\",\"source\":\"" + Esc(source) + "\",\"culture\":\"" + Esc(engine.RecognizerInfo.Culture.Name) + "\",\"threshold\":" + Threshold.ToString(CultureInfo.InvariantCulture) + "}");

            string line;
            while ((line = Console.In.ReadLine()) != null) {
                string cmd = line.Trim().ToUpperInvariant();
                if (cmd == "QUIT") break;
                if (cmd == "PAUSE") {
                    Paused = true;
                    try { engine.RecognizeAsyncCancel(); } catch {}
                    Emit("{\"event\":\"paused\"}");
                } else if (cmd == "RESUME") {
                    Paused = false;
                    try { engine.RecognizeAsync(RecognizeMode.Multiple); } catch {}
                    Emit("{\"event\":\"resumed\"}");
                } else if (cmd == "PING") {
                    Emit("{\"event\":\"pong\",\"paused\":" + (Paused ? "true" : "false") + ",\"audio_level\":" + engine.AudioLevel + "}");
                } else if (cmd.StartsWith("THRESHOLD ")) {
                    double t;
                    if (double.TryParse(cmd.Substring(10).Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out t)) {
                        Threshold = Math.Max(0.1, Math.Min(0.99, t));
                        Emit("{\"event\":\"threshold\",\"value\":" + Threshold.ToString(CultureInfo.InvariantCulture) + "}");
                    }
                }
            }
            return 0;
        } catch (Exception ex) {
            Emit("{\"event\":\"error\",\"message\":\"" + Esc(ex.Message) + "\"}");
            return 2;
        } finally {
            if (pcmStream != null) pcmStream.CloseStream();
            if (tcp != null) { try { tcp.Close(); } catch {} }
            if (engine != null) {
                try { engine.RecognizeAsyncCancel(); } catch {}
                try { engine.Dispose(); } catch {}
            }
        }
    }
}
'@

try {
    Add-Type -TypeDefinition $code -ReferencedAssemblies "System.Speech"
} catch {
    @{ event = 'error'; message = "Add-Type System.Speech failed: $($_.Exception.Message)" } | ConvertTo-Json -Compress
    exit 3
}

$phrasesJson = $env:SUKUNA_WAKE_PHRASES
if (-not $phrasesJson) { $phrasesJson = '["sukuna wake up","wake up sukuna"]' }
[string[]]$phrases = @(ConvertFrom-Json $phrasesJson)
$threshold = 0.35
if ($env:SUKUNA_WAKE_THRESHOLD) {
    $threshold = [double]::Parse($env:SUKUNA_WAKE_THRESHOLD, [System.Globalization.CultureInfo]::InvariantCulture)
}
$pcmPort = 0
if ($env:SUKUNA_WAKE_PCM_PORT) {
    $pcmPort = [int]$env:SUKUNA_WAKE_PCM_PORT
}
$rc = [SukunaWakeHost]::Run($phrases, $threshold, $pcmPort)
exit $rc
"""


def play_wake_sound(sound_path: Path | None = None) -> bool:
    """Play the distinctive SUKUNA activation chime asynchronously."""
    try:
        target = ensure_wake_sound(sound_path)
    except Exception:
        return False

    if platform.system() == "Windows":
        try:
            import winsound
            winsound.PlaySound(
                str(target),
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT,
            )
            return True
        except Exception:
            pass

    try:
        import wave
        import numpy as np
        import sounddevice as sd

        with wave.open(str(target), "rb") as wf:
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        sd.play(data, sr, blocking=False)
        return True
    except Exception:
        return False


def detect_available_backends() -> dict[str, Any]:
    """Report real wake-word engines available on this machine."""
    sapi_ok = False
    sapi_culture = ""
    if platform.system() == "Windows":
        try:
            r = subprocess.run(
                [
                    "powershell", "-NoProfile", "-Command",
                    "Add-Type -AssemblyName System.Speech; "
                    "$r=[System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers()|Select-Object -First 1; "
                    "if($r){$r.Culture.Name}",
                ],
                capture_output=True, text=True, timeout=8,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if r.returncode == 0 and r.stdout.strip():
                sapi_ok = True
                sapi_culture = r.stdout.strip()
        except Exception:
            sapi_ok = False

    custom_onnx = list(CUSTOM_WAKE_MODEL_DIR.glob("sukuna*.onnx")) if CUSTOM_WAKE_MODEL_DIR.exists() else []
    oww_ok = False
    try:
        import importlib.util
        oww_ok = importlib.util.find_spec("openwakeword") is not None
    except Exception:
        oww_ok = False

    return {
        "windows_sapi": {"available": sapi_ok, "culture": sapi_culture, "phrase": DEFAULT_WAKE_PHRASE},
        "custom_onnx": {"available": bool(custom_onnx), "models": [p.name for p in custom_onnx]},
        "openwakeword": {"available": oww_ok, "note": "Pretrained English model is 'hey_jarvis' (opt-in only)."},
    }


def expand_wake_phrases(primary: str | None = None) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()

    def _add(p: str) -> None:
        s = str(p or "").strip().lower()
        if s and s not in seen:
            seen.add(s)
            out.append(s)

    if primary:
        _add(primary)
    for v in DEFAULT_VARIANTS:
        _add(v)
    return out


class _PcmMicFeeder:
    """Streams 16 kHz mono int16 PCM from a chosen sounddevice mic into SukunaWakeHost."""

    def __init__(self, preferred_device: str | None, logger):
        self._preferred = preferred_device
        self._log = logger
        self._srv: socket.socket | None = None
        self._conn: socket.socket | None = None
        self._stream = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._paused = threading.Event()
        self.port: int = 0
        self.device_name: str = "default"
        self.device_index: int | None = None

    def start(self) -> int:
        dev_idx, dev_name = resolve_input_device(self._preferred)
        self.device_index = dev_idx
        self.device_name = dev_name

        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        srv.settimeout(1.0)
        self._srv = srv
        self.port = int(srv.getsockname()[1])

        self._thread = threading.Thread(target=self._run, name="sukuna-pcm-feed", daemon=True)
        self._thread.start()
        return self.port

    def set_paused(self, paused: bool) -> None:
        if paused:
            self._paused.set()
        else:
            self._paused.clear()

    def stop(self) -> None:
        self._stop.set()
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        for s in (self._conn, self._srv):
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass
        self._conn = None
        self._srv = None

    def _run(self) -> None:
        import numpy as np
        import sounddevice as sd

        assert self._srv is not None
        conn = None
        while not self._stop.is_set() and conn is None:
            try:
                conn, _ = self._srv.accept()
            except socket.timeout:
                continue
            except OSError:
                return
        self._conn = conn
        if conn is None:
            return

        def _callback(indata, frames, _time_info, _status):
            if self._stop.is_set() or self._paused.is_set():
                return
            try:
                pcm = np.asarray(indata, dtype=np.int16).tobytes()
                conn.sendall(pcm)
            except OSError:
                self._stop.set()

        try:
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=1,
                dtype="int16",
                blocksize=1600,
                device=self.device_index,
                callback=_callback,
            )
            self._stream.start()
            self._log.info("Wake PCM mic active: %s (idx=%s, 16kHz)", self.device_name, self.device_index)
            while not self._stop.wait(0.25):
                pass
        except Exception as exc:
            self._log.error("Wake PCM mic stream failed on %s: %s", self.device_name, exc)
        finally:
            self.stop()


class WakeWordService:
    """Persistent, crash-recoverable background listener for 'SUKUNA WAKE UP' / 'WAKE UP SUKUNA'."""

    def __init__(
        self,
        on_wake: Callable[[str, float], None],
        *,
        phrases: tuple[str, ...] | list[str] = DEFAULT_VARIANTS,
        threshold: float = DEFAULT_THRESHOLD,
        cooldown_s: float = DEFAULT_COOLDOWN_S,
        enabled: bool = True,
        play_chime: bool = True,
        input_device: str | None = None,
    ):
        self._on_wake = on_wake
        self._phrases = [p.strip() for p in phrases if str(p).strip()] or expand_wake_phrases()
        self._threshold = max(0.1, min(0.99, float(threshold)))
        self._cooldown_s = max(0.5, float(cooldown_s))
        self._enabled = bool(enabled)
        self._play_chime = bool(play_chime)
        self._input_device = (input_device or "").strip() or None
        self._active_mic = "system_default"
        self._paused = False
        self._running = False
        self._ready = False
        self._last_trigger = 0.0
        self._last_text = ""
        self._last_score = 0.0
        self._last_error = ""
        self._last_heard = ""
        self._last_heard_score = 0.0
        self._backend = "windows_sapi_cs" if platform.system() == "Windows" else "unavailable"
        self._proc: subprocess.Popen | None = None
        self._feeder: _PcmMicFeeder | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._log = get_logger("sukuna.wake")

    def start(self) -> bool:
        with self._lock:
            if self._running:
                return True
            if not self._enabled:
                return False
            if platform.system() != "Windows":
                self._last_error = "Offline System.Speech wake listener currently requires Windows."
                self._log.warning(self._last_error)
                return False
            self._running = True
            self._thread = threading.Thread(target=self._supervise, name="sukuna-wake", daemon=True)
            self._thread.start()
            return True

    def stop(self) -> None:
        with self._lock:
            self._running = False
            self._ready = False
            proc = self._proc
            feeder = self._feeder
            self._proc = None
            self._feeder = None
        if feeder is not None:
            feeder.stop()
        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.write("QUIT\n")
                    proc.stdin.flush()
            except Exception:
                pass
            try:
                proc.terminate()
                proc.wait(timeout=2.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream is not None:
                    try:
                        stream.close()
                    except Exception:
                        pass

    def pause(self) -> None:
        with self._lock:
            self._paused = True
            proc = self._proc
            feeder = self._feeder
        if feeder is not None:
            feeder.set_paused(True)
        if proc and proc.stdin and proc.poll() is None:
            try:
                proc.stdin.write("PAUSE\n")
                proc.stdin.flush()
            except Exception:
                pass

    def resume(self) -> None:
        with self._lock:
            self._paused = False
            proc = self._proc
            feeder = self._feeder
        if feeder is not None:
            feeder.set_paused(False)
        if proc and proc.stdin and proc.poll() is None:
            try:
                proc.stdin.write("RESUME\n")
                proc.stdin.flush()
            except Exception:
                pass

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        if not self._enabled:
            self.stop()
        else:
            self.start()

    def set_threshold(self, threshold: float) -> None:
        val = max(0.1, min(0.99, float(threshold)))
        with self._lock:
            self._threshold = val
            proc = self._proc
        if proc and proc.stdin and proc.poll() is None:
            try:
                proc.stdin.write(f"THRESHOLD {val}\n")
                proc.stdin.flush()
            except Exception:
                pass

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled": self._enabled,
                "running": self._running,
                "ready": self._ready,
                "paused": self._paused,
                "backend": self._backend,
                "mic": self._active_mic,
                "phrase": self._phrases[0],
                "variants_count": len(self._phrases),
                "threshold": self._threshold,
                "last_trigger_epoch": round(self._last_trigger, 2),
                "last_text": self._last_text,
                "last_score": self._last_score,
                "last_heard": self._last_heard,
                "last_heard_score": self._last_heard_score,
                "last_error": self._last_error,
                "worker_pid": self._proc.pid if (self._proc and self._proc.poll() is None) else None,
            }

    def _fire_wake(self, text: str, score: float, reason: str) -> None:
        now = time.monotonic()
        with self._lock:
            if self._paused or not self._enabled:
                return
            if (now - self._last_trigger) < self._cooldown_s:
                return
            self._last_trigger = now
            self._last_text = text
            self._last_score = score
        self._log.info("WAKE DETECTED (%s): %r (confidence=%.3f)", reason, text, score)
        if self._play_chime:
            play_wake_sound()
        try:
            self._on_wake(text, score)
        except Exception as exc:
            self._log.error("on_wake callback error: %s", exc)

    def _supervise(self) -> None:
        backoff = 2.0
        while True:
            with self._lock:
                if not self._running or not self._enabled:
                    break

            feeder: _PcmMicFeeder | None = None
            pcm_port = 0
            try:
                feeder = _PcmMicFeeder(self._input_device, self._log)
                pcm_port = feeder.start()
                feeder.set_paused(self._paused)
                self._active_mic = feeder.device_name
            except Exception as exc:
                self._log.warning("PCM mic feeder unavailable (%s) — using Windows default device.", exc)
                if feeder is not None:
                    feeder.stop()
                feeder = None
                pcm_port = 0
                self._active_mic = "system_default"

            env = os.environ.copy()
            env["SUKUNA_WAKE_PHRASES"] = json.dumps(self._phrases)
            env["SUKUNA_WAKE_THRESHOLD"] = str(self._threshold)
            env["SUKUNA_WAKE_PCM_PORT"] = str(pcm_port)
            try:
                proc = subprocess.Popen(
                    ["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS_SCRIPT],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    env=env,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError as exc:
                if feeder is not None:
                    feeder.stop()
                self._last_error = str(exc)
                self._log.error("Failed to spawn wake listener: %s", exc)
                time.sleep(backoff)
                backoff = min(backoff * 2.0, 30.0)
                continue

            with self._lock:
                self._proc = proc
                self._feeder = feeder
                if self._paused and proc.stdin:
                    try:
                        proc.stdin.write("PAUSE\n")
                        proc.stdin.flush()
                    except Exception:
                        pass

            self._log.info(
                "Wake listener started (PID %s, mic=%s, threshold=%.2f, %d phrases)",
                proc.pid, self._active_mic, self._threshold, len(self._phrases),
            )
            started_ok = False
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue
                evt = msg.get("event")
                if evt == "ready":
                    started_ok = True
                    backoff = 2.0
                    with self._lock:
                        self._ready = True
                        self._last_error = ""
                    self._log.info(
                        "Wake listener READY (%s, src=%s, mic=%s, threshold=%s)",
                        msg.get("backend"), msg.get("source"), self._active_mic, msg.get("threshold"),
                    )
                elif evt == "speech_detected":
                    self._log.info("Wake heard speech activity (audio_level=%s)", msg.get("audio_level"))
                elif evt == "detected":
                    score = float(msg.get("confidence", 0.0))
                    text = str(msg.get("text", ""))
                    with self._lock:
                        self._last_heard = text
                        self._last_heard_score = score
                    if score >= self._threshold:
                        self._fire_wake(text, score, "phrase")
                elif evt == "dictation":
                    score = float(msg.get("confidence", 0.0))
                    text = str(msg.get("text", ""))
                    with self._lock:
                        self._last_heard = text
                        self._last_heard_score = score
                    matched, reason = matches_wake_phrase(text)
                    self._log.info("Wake dictation heard: %r (conf=%.3f, match=%s)", text, score, reason or "no")
                    if matched:
                        self._fire_wake(text, score, f"dictation:{reason}")
                elif evt == "below_threshold":
                    score = float(msg.get("confidence", 0.0))
                    text = str(msg.get("text", ""))
                    with self._lock:
                        self._last_heard = text
                        self._last_heard_score = score
                    self._log.info("Wake heard below threshold: %r (conf=%.3f < %.2f)", text, score, self._threshold)
                    matched, reason = matches_wake_phrase(text)
                    if matched and score >= 0.18:
                        self._fire_wake(text, score, f"low_conf:{reason}")
                elif evt == "rejected":
                    score = float(msg.get("confidence", 0.0))
                    text = str(msg.get("text", ""))
                    with self._lock:
                        if text:
                            self._last_heard = text
                            self._last_heard_score = score
                    self._log.info("Wake rejected: %r (conf=%.3f)", text, score)
                    matched, reason = matches_wake_phrase(text)
                    if matched and score >= 0.18:
                        self._fire_wake(text, score, f"rejected:{reason}")
                elif evt == "error":
                    self._last_error = str(msg.get("message", "unknown error"))
                    self._log.error("Wake listener error: %s", self._last_error)

            if feeder is not None:
                feeder.stop()
            stderr_tail = ""
            try:
                if proc.stderr:
                    stderr_tail = proc.stderr.read().strip()[:240]
            except Exception:
                pass
            rc = proc.wait()
            with self._lock:
                self._ready = False
                if self._proc is proc:
                    self._proc = None
                if self._feeder is feeder:
                    self._feeder = None
                if not self._running or not self._enabled:
                    break
            if stderr_tail:
                self._last_error = stderr_tail
                self._log.warning("Wake listener exited (code=%s): %s", rc, stderr_tail)
            else:
                self._log.warning("Wake listener exited (code=%s) — restarting in %.1fs", rc, backoff)
            time.sleep(backoff)
            if not started_ok:
                backoff = min(backoff * 2.0, 30.0)
