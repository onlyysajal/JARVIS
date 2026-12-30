# Resources for the Windows Python voice integration

The links below are sufficient to reconstruct the environment. Use the English profile first. The second profile is optional. File sizes use decimal units. The pinned URLs are specific revisions.

## Tools and documentation

| Resource | Where to get it |
| --- | --- |
| Google Antigravity | [Project and agent setup](https://antigravity.google/docs/getting-started/) |
| Windows Python | [Official downloads](https://www.python.org/downloads/windows/) · [Virtual environments](https://docs.python.org/3/library/venv.html) |
| Piper 1.9.2 | [Package](https://pypi.org/project/piper-tts/1.9.2/) · [Python API](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/API_PYTHON.md) · [Model licensing](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md) |
| Hindi male voice | [Rohan directory](https://huggingface.co/rhasspy/piper-voices/tree/main/hi/hi_IN/rohan/medium) · [Voice card](https://huggingface.co/rhasspy/piper-voices/blob/main/hi/hi_IN/rohan/medium/MODEL_CARD) |
| Applio with Gradio | [Installation guide](https://docs.applio.org/getting-started/installation/) · [Windows builds](https://huggingface.co/IAHispano/Applio/tree/main/Compiled/Windows) · [3.7.2 source](https://github.com/IAHispano/Applio/tree/3.7.2) |
| Applio integration | [CLI reference](https://docs.applio.org/reference/cli/) · [Add a model](https://docs.applio.org/getting-started/installing-inference-models/) · [Why Edge TTS needs internet](https://docs.applio.org/getting-started/tts/) |
| Community RVC listings | [English](https://voice-models.com/model/1ml49jUxhkK) · [Japanese](https://voice-models.com/model/1nui7agzFO0) |
| Model loading | [PyTorch guidance](https://docs.pytorch.org/docs/stable/generated/torch.load.html) |

## Pinned downloads

| Resource | Size | Kit path |
| --- | ---: | --- |
| [Hindi ONNX voice](https://huggingface.co/rhasspy/piper-voices/resolve/97f2183611472245675bc257b5849a85ad0e853e/hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx) | 63,221,984 bytes | `voices/hi_IN-rohan-medium.onnx` |
| [Voice configuration](https://huggingface.co/rhasspy/piper-voices/resolve/97f2183611472245675bc257b5849a85ad0e853e/hi/hi_IN/rohan/medium/hi_IN-rohan-medium.onnx.json) | 6,357 bytes | `voices/hi_IN-rohan-medium.onnx.json` |
| [English Sukuna RVC](https://huggingface.co/RUXHIR2828/RyomenSukuna/resolve/35a78ec0be3fd790fb9424e070245b84725f98a4/sukuna.zip) | 67,549,171 bytes | `downloads/sukuna-en.zip` |
| [Japanese Sukuna RVC](https://huggingface.co/Kuma6/Sukuna/resolve/10c167ee2f69043e347160517bebabb4bc05399f/Sukuna.zip) | 57,009,607 bytes | `downloads/sukuna-jp.zip` |
| [Applio 3.7.2 for Windows](https://huggingface.co/IAHispano/Applio/resolve/fa013c74c160d5d9964da9b128b0485f3312a105/Compiled/Windows/ApplioV3.7.2.zip) | 6,778,074,421 bytes | `downloads/ApplioV3.7.2.zip` |

The download helper verifies both byte count and SHA-256. You can also download in your browser, use the exact kit paths above and run `python voice_assets.py --verify english` or the equivalent for piper, japanese or applio. Keep both Piper files together. Neither RVC archive is an official licensed voice pack as far as we could verify. The Japanese uploader requests credit. A checksum cannot establish that a model is safe to load or that commercial use is permitted.

## SHA-256 values

- hi_IN-rohan-medium.onnx  
  `e82106e40596a508ee0fabea75cdcd0386cb2a7df87a26e81aef9b08d79eb592`
- hi_IN-rohan-medium.onnx.json  
  `1432f8a0649ffdd1ef43a78f2289028a5e2a9eecb9e4d3cb0071da26badc90ec`
- sukuna-en.zip  
  `e14722f8c45c18aa22d2adf9f63702988f4873b75ec9b9a4b5b75e242f6759d3`
- sukuna-jp.zip  
  `39b00f4d2c0c60511106c07fc2fc918eeba7e921531f1fda18990ea0efc9459f`
- ApplioV3.7.2.zip  
  `a177815f88631b28989836d6a88a6f71a3cb3f7eb6c45eefce757d8ac502c979`

## Expected model pairs

**English**

- `added_IVF80_Flat_nprobe_1_sukuna_v2.index` · 9,973,179 bytes
- `sukuna.pth` · 57,575,716 bytes

**Japanese**

- `Sukuna/added_IVF48_Flat_nprobe_1_Sukuna_v2.index` · 5,972,259 bytes
- `Sukuna/Sukuna_e600_s2400.pth` · 57,587,165 bytes

## When something goes wrong

| Symptom | Check |
| --- | --- |
| Python cannot find piper_tts | Run the install command through the same Python executable that starts the assistant. The pinned version imports piper_tts. |
| Piper cannot find its config | Run the piper fetch or verify step. Check for both .onnx and .onnx.json beside one another in voices. |
| Download interrupted | Rerun the fetch. Interrupted temporary files are discarded. If a complete file has a checksum mismatch, keep it separate and inspect the source before retrying. |
| CLI flags are rejected | Run core.py infer --help from the Applio folder using its interpreter. Older versions can have different flags. |
| APPLIO_DIR looks right but conversion fails | Confirm the folder contains core.py, the exact APPLIO_PYTHON exists and the engine prerequisites were initialized. Use a short writable path. |
| Speech sounds overly English or too robotic | Feed the speech field in Devanagari. Verify Piper first. Leave RVC pitch neutral until pronunciation is correct. |
| Long pauses | Compare Piper against RVC. The included wrapper starts a new process for each conversion. Use Piper mode while testing. |
| Freezing or echo | Move speech off the UI thread and suspend or gate microphone input while audio plays. Restore its previous state afterwards. |
| Files missing after a Git clone | The kit ignores local models and environments intentionally. Fetch them on the target machine. |
