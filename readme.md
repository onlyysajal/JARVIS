# J.A.R.V.I.S.

A desktop voice assistant built with Python, PyQt6, and Google Gemini. This guide
covers installing and running the project on a new Windows, macOS, or Linux PC.

Created by **Sajal Srivastava**.

## What you need

- Windows, macOS, or Linux.
- Python 3.11 or later. Python 3.11–3.13 are the tested versions; Python 3.12
  is a good default.
- Git.
- An internet connection for installation and Gemini features.
- A microphone and speakers/headphones for voice interaction.
- A Gemini API key. Create one in [Google AI Studio](https://aistudio.google.com/apikey).

Some features need additional permissions or optional system packages; see
[Platform notes](#platform-notes).

## Windows installation

1. Install Git and Python 3.12. During Python setup, enable **Add Python to PATH**.
2. Open PowerShell and run:

   ```powershell
   git clone https://github.com/onlyysajal/JARVIS.git
   cd JARVIS
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   python setup.py
   ```

3. Start the assistant:

   ```powershell
   python main.py
   ```

If PowerShell prevents virtual-environment activation, you do not need to change
your execution policy. Run the same setup and launch commands through the
environment's Python executable instead:

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe setup.py
.\.venv\Scripts\python.exe main.py
```

## macOS and Linux installation

Install Git and Python 3.11, 3.12, or 3.13 using your operating system's
installer or package manager. In a terminal, run:

```bash
git clone https://github.com/onlyysajal/JARVIS.git
cd JARVIS
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python setup.py
python main.py
```

If you installed a different supported Python version, use its matching command
to create the virtual environment (for example, `python3.11 -m venv .venv`).

## First launch and API key

On first launch, J.A.R.V.I.S. opens an initialization screen:

1. Paste your Gemini API key.
2. Check the detected operating system and select the correct one.
3. Select **INITIALISE SYSTEMS**.

The key is saved locally in `config/api_keys.json`. This file is intentionally
excluded from Git; do not commit or share it. The assistant needs internet access
to use Gemini. If the key is invalid, create or check it in Google AI Studio and
enter it again when prompted.

You do not need to create a `.env` file. Any additional credentials required by
optional plugins should be entered in that plugin's settings and kept private.

## What the setup command does

`python setup.py` installs the Python packages in `requirements.txt`. Operating
system markers select the appropriate packages for Windows, macOS, or Linux. It
also downloads Playwright's Chromium and Firefox browsers for browser
automation. Those downloads may take a few minutes.

If browser installation fails, the rest of the assistant can still run; browser
automation will be unavailable until you retry:

```bash
python -m playwright install chromium firefox
```

Use the same Python environment that you used to run `setup.py`.

## Platform notes

- **Microphone and audio:** Allow microphone access in your operating system's
  privacy settings, connect a working input and output device, and select the
  devices in J.A.R.V.I.S. settings if needed.
- **Windows:** Some desktop-control features require Windows permissions and
  may behave differently depending on the application being controlled.
- **macOS:** Grant microphone, accessibility, or screen-recording permissions
  when macOS asks, if you use the related features. Safari automation also
  requires `python -m playwright install webkit`.
- **Linux:** Some voice-controlled system actions call native tools. Install
  the tools you need using your distribution's package manager: `pactl`
  (`pulseaudio-utils`) for volume, `brightnessctl` for brightness,
  `systemd-run` or `at` for reminders, and `xdg-open` (`xdg-utils`) for URLs.
  Window listing and focusing through the desktop controls may also require
  `wmctrl` or `xdotool` on an X11 session.
- **Wake word:** “Hey Jarvis” is optional. Enable it from **Settings → WAKE
  WORD**; the app installs its package and model when you opt in.

## Developer tools

- **Windows and installer dialogs:** Ask J.A.R.V.I.S. to list or focus open
  windows. On Windows, it can inspect named UI controls in a dialog and click a
  selected button. Actions labeled **Install**, **Uninstall**, **Delete**,
  **Remove**, **Allow**, **Accept**, **Agree**, **Purchase**, or **Buy** require
  confirmation on the HUD. Windows UI Automation is not available on the
  secure UAC desktop.
- **Archives:** `file_processor` can list and safely extract ZIP, TAR, 7z, and
  RAR files. It rejects path traversal, links, duplicate paths, and overwrites.
  7z support is installed with the project; RAR extraction may also require a
  compatible system utility such as `unrar`, `unar`, or `bsdtar`.
- **Design files:** `file_processor` can inspect SVG, DXF, OBJ, STL, STEP,
  glTF/GLB, and 3MF files locally. It reports structure and basic metadata;
  it does not render or convert CAD files.
- **VS Code and project work:** `ide_integration` can open a folder or file in
  VS Code, list project files, check Git status, and run detected project tests.
  Test runs require on-screen confirmation. Install VS Code and make its `code`
  command available (Windows installations are also searched in their standard
  locations).
- **Custom voice workflows:** Ask J.A.R.V.I.S. to save a workflow name, spoken
  trigger phrase, project path, and one supported action: open a VS Code
  workspace/file, list project files, check Git status, run confirmed tests, or
  produce an architecture report. For example: “Create a workflow named
  Project Review, triggered by ‘review this project’, to analyze the Python
  architecture at `C:\Projects\MyApp`.” Say “list my workflows” or “remove the
  Project Review workflow” to manage them. Workflows cannot store shell
  commands or make code edits. Their configuration, including local paths, is
  kept in the ignored `config/custom_voice_workflows.json`.
- **Local memory and language matching:** Memory retrieval uses local token
  normalization and BM25 ranking; it does not train a model or download one.
  J.A.R.V.I.S. saves a personal fact only when you explicitly ask it to
  remember/save it. Saved memory stays in a local ignored file, but the
  assistant may include relevant saved facts in a Gemini request to personalize
  its response.
- **Architecture checks:** Ask the `architecture_validator` to analyze a
  Python project folder. It reports local import cycles, large modules, parse
  errors, and heuristic evidence for Singleton, Factory, Observer, and Strategy
  patterns. It reads source statically without executing or uploading it;
  pattern checks are hints, not proof of correctness.

## Storage and resilience upgrades

- Long-term memory is stored in both `memory/long_term.json` for compatibility
  and `memory/memory.sqlite3` for indexed SQLite retrieval. The JSON store is
  migrated once on startup; session summaries and remembered facts are written
  to both stores.
- Conversation context is bounded, retains a dynamic summary, and keeps recent
  turns available for multi-turn state. API calls use bounded retries and
  explicit timeout handling where supported.
- Screen actions include optional Tesseract OCR, UI Automation control
  discovery on Windows, and post-action pixel-change visual verification.
- JARVIS includes a prioritized in-process task queue and an independent-process
  launcher for running the desktop assistant outside VS Code or other hosting
  applications.
- The file processor now recognizes RTF, EPUB, EML, MOBI/AZW, MOBI/AZW3-class
  metadata, and existing legacy text formats. Legacy parsing is package-based
  and clearly reports missing optional parsers.
- Cultural-context hints are deliberately conservative and avoid stereotypes;
  regional information is treated as a hint only and should be verified.
- Third-party integration helpers can open or inspect browsers, Firefox,
  VS Code, and terminals. Unsupported arbitrary shell commands are not exposed.

The assistant still uses Gemini for its normal conversational responses, so
conversation context needed to answer a request is sent to Google's Gemini API.
The new architecture checks, design-file summaries, local memory ranking, and
window-control metadata do not upload project or design-file contents. The
existing `screen_find`/`screen_click` actions send a screenshot to Gemini when
you explicitly ask J.A.R.V.I.S. to locate a screen element.

## Running it later

Whenever you use the assistant, open a terminal in the project folder, activate
the virtual environment, and run the app:

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
python main.py
```

```bash
# macOS / Linux
source .venv/bin/activate
python main.py
```

To update the project, stop the app, open a terminal in the project folder, and
run `git pull`. If dependencies changed, activate the virtual environment and
run `python setup.py` again.

## Troubleshooting

- **Wrong Python version:** Check `python --version` after activating the
  environment. Create the environment with Python 3.11–3.13 if necessary.
- **Missing Python package:** Activate `.venv` and run `python setup.py` again.
- **No sound or microphone:** Check the system's microphone permissions and
  default input/output devices, then choose the correct devices in the app.
- **Browser automation unavailable:** Run
  `python -m playwright install chromium firefox` in the activated environment.
- **Gemini connection or authentication errors:** Check your internet
  connection, verify the API key in Google AI Studio, and re-enter the key in
  the app if needed.

## Keep private files private

The repository ignores API keys, TLS private keys, local memory, virtual
environments, and other machine-specific files. Keep those files out of commits
and never publish your Gemini API key.
