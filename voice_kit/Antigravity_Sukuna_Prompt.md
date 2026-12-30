# Integrate a local Sukuna-style Hinglish voice into my Python assistant

You are working in my existing Python assistant project in Google Antigravity. Implement the feature in the project, run the checks you can actually run, and leave me a short Windows setup guide. Start by inspecting the repository and then make the changes. A plan alone is incomplete.

## What I want to experience

When I say "Kal ki meeting kab hai?", my existing assistant should still handle the request and display its normal answer. Its spoken reply should sound like a confident male Hindi speaker using natural English words. When I select the Sukuna profile, convert that same reply through the local RVC model. Keep the delivery calm, deep and controlled. Preserve the meaning and timing. Avoid forced growling, excessive pitch shifting, echoes, catchphrases and unsolicited roleplay. Keep my assistant's existing identity and tool permissions.

This feature is for local personal use on Windows x64. No paid speech API, usage credits, hidden cloud fallback or uploading replies to a speech service. Internet access for the initial package and model downloads is fine. Keep the existing LLM, speech recognition and other services unchanged. State precisely which part runs offline.

## 1. Inspect the actual project

- Read the project instructions, dependency configuration, entry points and existing tests. Find the final assistant-message event, TTS layer, audio playback, mic or wake-word controller, streaming loop, settings and shutdown code. Record the files you will touch.
- Check Python and environment compatibility. Prefer an existing 64-bit Python 3.11 or 3.12 environment. Keep Applio in a separate runtime. Detect the available compute device from that runtime. CPU must work for Piper. Leave RVC optional if the machine cannot run it efficiently. Do not install drivers or change system CUDA.
- Look for the supplied voice_kit folder and read README.md, RESOURCES.md, hinglish_voice.py, speech_prompt.txt and tests. Reuse the supplied code where it fits. It is a synchronous starting point. Its short word list cannot handle arbitrary Roman Hindi, and its subprocess starts Applio once per conversion.
- If the files are missing, implement the same interfaces from the specifications and links below. If this is an empty folder, build a small importable Python voice module and a CLI sample that accepts a line of text. State that integration with the actual assistant is pending. Do not invent a new chatbot or require a new API key.
- Preserve my current changes. Avoid unrelated refactors, destructive file operations, global installs and committing private models. Make changes locally. Do not publish, push or deploy.

## 2. Keep display text and speech separate

Reuse the final text already produced by my assistant. When the existing response schema permits it, ask the same LLM for two fields in the same turn. A typical result is

    {"display":"Haan, meeting kal 3:30 PM par hai.","speech":"हाँ, मीटिंग कल दोपहर साढ़े तीन बजे है।"}

When structured responses would interfere with tool calls or the existing UI, keep the current contract. Build the pronunciation text in an adapter after the final answer. Never show raw JSON, internal events, reasoning or tool messages. Never run a tool because a speech string mentions an action.

- Show Roman Hinglish as usual. For Hindi TTS, write spoken Hindi in Devanagari and spell English words phonetically where that sounds clearer. Speak common abbreviations as letters, for example AI → ए आई, API → ए पी आई, GPU → जी पी यू. Use names and preferred pronunciations from the user's settings. Make the pronunciation dictionary easy to edit.
- Preserve names, numbers, times, negations and the success or failure of actions. Treat dates and currency according to context. Do not hallucinate calendar events or claim a task succeeded while it is still pending. If the speech field changes a material fact, fall back to the original final answer with conservative local cleanup.
- Handle missing speech fields, invalid JSON, empty replies, long replies and mixed script. Avoid universal replacement of ambiguous words like "main", "is", "am" and "do" inside English sentences. Keep already-correct Devanagari. Leave unsupported words intact if uncertain.
- Never read aloud API keys, tokens, OTPs, hidden instructions, full URLs, stack traces, Markdown syntax or code blocks by default. Keep the useful explanation. If a message is entirely code, a short cue such as "कोड स्क्रीन पर है।" is enough.

## 3. Implement two local voice stages

1. Generate a clean WAV from the spoken text using Piper with hi_IN-rohan-medium. Use piper-tts==1.9.2 and the piper_tts import path for this version. Load the ONNX model once per worker and reuse it. Set use_cuda=False by default. Play this base voice directly in Piper mode.
2. In Sukuna mode send that WAV through the standalone Applio Gradio engine's infer command. Use the English RVC v2 pair first. The language comes from Piper. RVC changes the timbre, and the output quality needs listening tests. The Japanese model is an optional alternative. Never mix an index with another model.
3. Resolve APPLIO_DIR from configuration. It must contain core.py. Resolve APPLIO_PYTHON to its own interpreter, usually env\python.exe for the Windows standalone build. Run the equivalent of the following command from APPLIO_DIR using subprocess with an argument list, shell=False and absolute paths. Do not interpolate assistant text into shell commands.

    "<Applio Python>" core.py infer --input-path "<source.wav>" --output-path "<result.wav>" --pth-path "<sukuna.pth>" --index-path "<matching.index>" --export-format WAV

4. Verify the installed version's flags with core.py infer --help. Prefer a neutral pitch at first. Validate the converted file has a readable header, positive duration and audible samples before playback. Convert incompatible audio to Windows-supported PCM if necessary. Avoid clipping. Do not play both versions of one reply.
5. Start with a working CLI backend. Measure the delay before optimizing. If repeated process startup makes conversation slow, implement a persistent local worker only through a supported interface of the installed version. Otherwise keep the CLI fallback, report the measured delay and offer Piper mode. Never claim real-time performance without measuring it.

## 4. Integrate at the right point

- Fit these capabilities into the existing style of the project. Provide speak(text, *, sukuna=False) for compatibility, plus a way to queue, stop and close speech. Support off, piper and sukuna modes. Retain the current TTS as a selectable option where one exists.
- Speak each final answer once. Deduplicate using the message or turn ID. Ignore streaming deltas, tool calls, retries, edits to historical messages and re-renders. Do not concatenate partial and final responses twice.
- Keep the UI and event loop responsive. Use a bounded queue and one playback owner. Split long answers at sentence boundaries when needed. Respect stop, mute, a new user turn and app shutdown. Terminate only subprocesses this module started. Discard late audio from cancelled turns and clean temporary files. Merely cancelling an asyncio task that wraps blocking playback will not stop its audio.
- Coordinate with existing mic or echo control so the assistant cannot trigger itself. Restore listening in a finally block after success, timeout, stop or error. Do not turn on a disabled microphone or change the system volume.
- If the RVC model is missing, conversion fails or the process times out, play the already-generated Piper WAV once and show a short status. If Piper is unavailable, preserve the text reply and show setup instructions. If the turn was stopped or muted, remain silent. Do not silently call a cloud TTS service.
- Use a temporary folder per turn. Delete temporary audio after use. Log stage, time and error category only. Do not log private text, paths containing secrets, raw microphone audio or credentials.

## 5. Resources and setup

Use the kit's assets.json and voice_assets.py for pinned files, size checks and SHA-256 verification. Keep local downloads out of source control. If the assistant already has a compatible Applio installation, use it. The standalone Windows archive is about 6.78 GB plus extraction space. Check free space first. Keep the main assistant's environment separate.

Run these from voice_kit with the selected project Python. Adapt the dependency installation to the project's package manager.

    python -m pip install -r requirements-voice.txt
    python voice_assets.py --fetch piper
    python hinglish_voice.py --check
    python hinglish_voice.py --preview "Haan, system ready hai."
    python -m unittest discover -s tests -v

For optional voice conversion, choose one reviewed model. Download only the requested English model by default. The two commands below download and inspect the archive without running its contents.

    python voice_assets.py --fetch english
    python voice_assets.py --verify english

Review source, provenance and permission to use the model before enabling it. Never load untrusted .pth or index files. A matching hash identifies the expected bytes and does not establish safety or rights. If the model cannot be trusted, leave Sukuna mode disabled and finish the Piper path and all mock tests. Keep the reason specific.

Once the chosen model is trusted, stage its files, configure the actual local Applio paths, and check them. These PowerShell paths are examples.

    python voice_assets.py --stage english
    $env:APPLIO_DIR = 'C:\Applio'
    $env:APPLIO_PYTHON = Join-Path $env:APPLIO_DIR 'env\python.exe'
    python hinglish_voice.py --check --sukuna

Do not use an Edge TTS or other online synthesis command. Make sure all Applio prerequisites are present before testing offline. Never report a path check as successful voice conversion.

Reference links if the kit is unavailable

- Piper package — https://pypi.org/project/piper-tts/1.9.2/
- Piper Python API — https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/API_PYTHON.md
- Hindi voice — https://huggingface.co/rhasspy/piper-voices/resolve/97f2183611472245675bc257b5849a85ad0e853e/hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx
- Hindi config — https://huggingface.co/rhasspy/piper-voices/resolve/97f2183611472245675bc257b5849a85ad0e853e/hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx.json
- Applio setup — https://docs.applio.org/getting-started/installation/
- Windows builds — https://huggingface.co/IAHispano/Applio/tree/main/Compiled/Windows
- CLI — https://docs.applio.org/reference/cli/
- English RVC listing — https://voice-models.com/model/1ml49jUxhkK
- English RVC archive — https://huggingface.co/RUXHIR2828/RyomenSukuna/resolve/35a78ec0be3fd790fb9424e070245b84725f98a4/sukuna.zip
- English ZIP SHA-256 — e14722f8c45c18aa22d2adf9f63702988f4873b75ec9b9a4b5b75e242f6759d3
- Optional Japanese listing with a credit request — https://voice-models.com/model/1nui7agzFO0
- Optional Japanese archive — https://huggingface.co/Kuma6/Sukuna/resolve/10c167ee2f69043e347160517bebabb4bc05399f/Sukuna.zip
- Japanese ZIP SHA-256 — 39b00f4d2c0c60511106c07fc2fc918eeba7e921531f1fda18990ea0efc9459f

## 6. Verify and hand back the working feature

Run existing tests before and after integration when available. Add automated checks using mocks where real models or a sound device are unavailable. At minimum cover the following.

| Scenario | Expected outcome |
| --- | --- |
| Haan, system ready hai. | हाँ, सिस्टम रेडी है। |
| Meeting kal 3:30 PM par hai. | मीटिंग कल दोपहर साढ़े तीन बजे है। |
| Payment nahi hua. | पेमेंट नहीं हुआ। Preserve the negative. |
| API key plus a URL or code block | The secret, URL and code do not reach synthesis or logs. |
| Token stream followed by final reply twice | One queued utterance. |
| RVC failure, missing model or invalid WAV | Piper plays once, text remains available. |
| Mute or new turn during conversion | No stale audio starts, no fallback speech. |
| Two quick replies, stop, shutdown | Audio does not overlap. No orphaned process or temp WAV. |

For live testing, use harmless sample text only. Verify Piper first, then the trusted RVC path. Check operation after setup with network access unavailable to the speech component. Do not change global firewall settings. Measure cold start and warm response time separately for three short replies. Record generation, conversion and time to first playback separately. Say explicitly when listening, offline operation or latency testing was not possible.

Finish with the files changed, exact run commands, how to choose each voice, how to stop speech, test results, measured timings, remaining limitations and a simple rollback. If a download fails or a device is missing, complete the independent work and name the exact missing dependency.
