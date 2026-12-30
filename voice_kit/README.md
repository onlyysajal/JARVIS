# Local Hinglish voice kit

## Start in Antigravity

Extract the ZIP once. Put the entire `voice_kit` folder inside your existing Python assistant project. Keep the folder name. Open that project in Antigravity, then paste this message into the agent chat.

> Read voice_kit/Antigravity_Sukuna_Prompt.md and implement it in my existing Python assistant. Use the files and links in voice_kit. Inspect my code first, then make the changes and run the tests. Preserve my assistant's current behavior and report any steps you could not verify.

If you have only the standalone prompt, paste its full contents. It has the source links and enough instructions to recreate the integration. The kit saves the agent some work.

## What is already here

| File | Purpose |
| --- | --- |
| Antigravity_Sukuna_Prompt.md | Full engineering brief with setup, acceptance tests and handoff requirements |
| hinglish_voice.py | Existing Windows voice module with synchronous speech, Piper and optional Applio conversion |
| speech_prompt.txt | Instructions for your assistant's spoken replies, including Hinglish examples |
| requirements-voice.txt | Piper Python dependency |
| voice_assets.py and assets.json | Download, verify and stage resources using Python 3.11 or later |
| RESOURCES.md | Pinned links, exact filenames, checksums and troubleshooting |
| tests/test_voice.py | Offline tests for the supplied module and download helper |

The package does not include model weights, model archives, a Python installation or the Applio runtime. No download starts when you open it. The separate files have their own usage terms.

## Try the baseline without changing your app

On Windows x64 open PowerShell inside `voice_kit`. Use a 64-bit Python 3.11 or 3.12 installation. Replace the first command with `python -m venv .venv` if your compatible interpreter is already on PATH. You can reuse the project's environment instead.

```powershell
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements-voice.txt
& $py -m unittest discover -s tests -v
& $py voice_assets.py --fetch piper
& $py hinglish_voice.py --check
& $py hinglish_voice.py --preview "Haan, system ready hai."
```

The preview should print **हाँ, सिस्टम रेडी है।** For an audible Piper sample, run the following command with speakers connected.

```powershell
& $py hinglish_voice.py "Haan, main ready hoon. Batao, kya karna hai?"
```

## Add the voice conversion layer

1. Use the Windows standalone Applio package with Gradio and `core.py`. Keep it outside your Git project. Reuse a compatible installation if available. The optional download command is `& $py voice_assets.py --fetch applio`. It saves a 6.78 GB ZIP under downloads. Allow space for extraction and the engine assets.
2. Extract the official package into a short path outside the project. Follow the included setup instructions and start `run-applio.bat` once to initialize its prerequisites. Locate the actual folder containing `core.py`. The project does not need to keep a Gradio tab open for CLI calls.
3. Choose one model. Get the English archive with `& $py voice_assets.py --fetch english`. It is a third-party file. Review provenance, trust and use permissions before enabling it. Hashes check the bytes only. The Japanese alternative uses `japanese` in place of `english` and its creator asks for credit.
4. If you trust the chosen English package, use these commands in the same shell. Point the paths at your installation.

```powershell
& $py voice_assets.py --verify english
& $py voice_assets.py --stage english
$env:APPLIO_DIR = 'C:\Applio'
$env:APPLIO_PYTHON = Join-Path $env:APPLIO_DIR 'env\python.exe'
& $py hinglish_voice.py --check --sukuna
```

Staging copies two files into `sukuna`. It refuses to replace existing files. To switch profiles, move the current pair to a separate backup folder outside `sukuna` first. A path check does not load RVC or confirm that audio conversion works. To try the full local path, run the following.

```powershell
& $py hinglish_voice.py --sukuna "Haan, system ready hai."
```

## Call it from your project

With the kit folder at the project root, use this example from the root.

```python
from voice_kit.hinglish_voice import speak

# Use the speech field from your final reply in place of this example.
spoken_reply = "हाँ, सिस्टम रेडी है। अब क्या करना है?"
speak(spoken_reply, sukuna=True)
```

The current call blocks while speaking. For a basic async prototype use `await asyncio.to_thread(speak, spoken_reply, sukuna=True)`. To support immediate stop, queues, graceful failure, microphone coordination and streaming, use the full Antigravity prompt. Those are implementation tasks for the agent. The starter does not claim to implement them.

The offline speech path has no per-request speech credits. It still uses your computer's resources. Your existing assistant's LLM or speech recognition may have separate fees or network requirements.
