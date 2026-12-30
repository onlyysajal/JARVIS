#computer_control.py
import io
import json
import platform
import re
import string
import subprocess
import sys

if platform.system() == "Windows":
    _WIN_HIDE: dict = {"creationflags": subprocess.CREATE_NO_WINDOW}
else:
    _WIN_HIDE: dict = {}
import time
import random
from pathlib import Path

try:
    import pyautogui
    pyautogui.FAILSAFE = True
    pyautogui.PAUSE    = 0.05
    _PYAUTOGUI = True
except ImportError:
    _PYAUTOGUI = False

_DPI_INITIALIZED = False


def _ensure_dpi_aware() -> None:
    """Enable Windows per-monitor DPI awareness so screenshot & click coords match 1:1."""
    global _DPI_INITIALIZED
    if _DPI_INITIALIZED or platform.system() != "Windows":
        return
    _DPI_INITIALIZED = True
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _primary_monitor_rect() -> tuple[int, int, int, int]:
    """Return (left, top, width, height) of the primary monitor in real OS pixels."""
    _ensure_dpi_aware()
    try:
        import mss
        with mss.mss() as sct:
            mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            return int(mon["left"]), int(mon["top"]), int(mon["width"]), int(mon["height"])
    except Exception:
        pass
    if _PYAUTOGUI:
        w, h = pyautogui.size()
        return 0, 0, int(w), int(h)
    return 0, 0, 1366, 768


def _parse_normalized_box_or_point(raw_text: str, mon_left: int, mon_top: int, mon_w: int, mon_h: int) -> tuple[int, int] | None:
    """Convert Gemini vision normalized [0..1000] box_2d or point output into real OS screen pixels."""
    text = str(raw_text or "").strip()
    if not text or "NOT_FOUND" in text.upper():
        return None

    json_match = re.search(r"\{.*?\}", text, re.DOTALL)
    if json_match:
        try:
            data = json.loads(json_match.group(0))
            if isinstance(data, dict):
                box = data.get("box_2d") or data.get("bbox")
                if isinstance(box, (list, tuple)) and len(box) == 4:
                    ymin, xmin, ymax, xmax = [float(v) for v in box]
                    if max(ymin, xmin, ymax, xmax) <= 1000.0 and min(ymin, xmin, ymax, xmax) >= 0.0:
                        cx = mon_left + int(round(((xmin + xmax) / 2.0) / 1000.0 * mon_w))
                        cy = mon_top + int(round(((ymin + ymax) / 2.0) / 1000.0 * mon_h))
                        return _clamp_to_monitor(cx, cy, mon_left, mon_top, mon_w, mon_h)
                if "x" in data and "y" in data:
                    vx, vy = float(data["x"]), float(data["y"])
                    coord_space = str(data.get("space", "normalized")).lower()
                    if coord_space == "normalized" or (0.0 <= vx <= 1000.0 and 0.0 <= vy <= 1000.0):
                        cx = mon_left + int(round((vx / 1000.0) * mon_w))
                        cy = mon_top + int(round((vy / 1000.0) * mon_h))
                        return _clamp_to_monitor(cx, cy, mon_left, mon_top, mon_w, mon_h)
                    return _clamp_to_monitor(int(round(vx)), int(round(vy)), mon_left, mon_top, mon_w, mon_h)
        except Exception:
            pass

    arr_match = re.search(r"\[\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)\s*\]", text)
    if arr_match:
        ymin, xmin, ymax, xmax = [float(arr_match.group(i)) for i in range(1, 5)]
        if max(ymin, xmin, ymax, xmax) <= 1000.0:
            cx = mon_left + int(round(((xmin + xmax) / 2.0) / 1000.0 * mon_w))
            cy = mon_top + int(round(((ymin + ymax) / 2.0) / 1000.0 * mon_h))
            return _clamp_to_monitor(cx, cy, mon_left, mon_top, mon_w, mon_h)

    pair = re.search(r"(\d+(?:\.\d+)?)\s*,\s*(\d+(?:\.\d+)?)", text)
    if pair:
        vx, vy = float(pair.group(1)), float(pair.group(2))
        if 0.0 <= vx <= 1000.0 and 0.0 <= vy <= 1000.0:
            cx = mon_left + int(round((vx / 1000.0) * mon_w))
            cy = mon_top + int(round((vy / 1000.0) * mon_h))
            return _clamp_to_monitor(cx, cy, mon_left, mon_top, mon_w, mon_h)
        return _clamp_to_monitor(int(round(vx)), int(round(vy)), mon_left, mon_top, mon_w, mon_h)
    return None


def _clamp_to_monitor(x: int, y: int, left: int, top: int, width: int, height: int) -> tuple[int, int]:
    cx = max(left + 1, min(left + width - 2, int(x)))
    cy = max(top + 1, min(top + height - 2, int(y)))
    return cx, cy

try:
    import pyperclip
    _PYPERCLIP = True
except ImportError:
    _PYPERCLIP = False

def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


_BASE         = _base_dir()
_CONFIG_PATH  = _BASE / "config" / "api_keys.json"
_MEMORY_PATH  = _BASE / "memory" / "long_term.json"

def _load_config() -> dict:
    try:
        return json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}

def _platform_os() -> str:
    return {"Windows": "windows", "Darwin": "mac", "Linux": "linux"}.get(
        platform.system(), "linux"
    )

def _get_os() -> str:
    return _load_config().get("os_system", _platform_os()).lower()


def _get_api_key() -> str:
    return _load_config().get("gemini_api_key", "")

_SAFE_SCREENSHOT_ROOTS = (
    Path.home(),
)

def _safe_screenshot_path(requested: str | None) -> Path:
    fallback = Path.home() / "Desktop" / "jarvis_screenshot.png"
    if not requested:
        return fallback
    try:
        p = Path(requested).expanduser().resolve()
        for root in _SAFE_SCREENSHOT_ROOTS:
            if p.is_relative_to(root.resolve()):
                p.parent.mkdir(parents=True, exist_ok=True)
                return p
    except Exception:
        pass
    return fallback

def _require_pyautogui():
    if not _PYAUTOGUI:
        raise RuntimeError("PyAutoGUI not installed. Run: pip install pyautogui")

_FIRST_NAMES = [
    "Alex", "Jordan", "Taylor", "Morgan", "Casey", "Riley", "Drew", "Quinn",
    "Avery", "Blake", "Cameron", "Dakota", "Emerson", "Finley", "Harper",
]
_LAST_NAMES = [
    "Smith", "Johnson", "Williams", "Brown", "Jones", "Garcia", "Miller",
    "Davis", "Wilson", "Moore", "Taylor", "Anderson", "Thomas", "Jackson",
]
_DOMAINS = ["gmail.com", "yahoo.com", "outlook.com", "proton.me", "mail.com"]


def _random_data(data_type: str) -> str:
    dt = data_type.lower().strip()

    if dt == "first_name":
        return random.choice(_FIRST_NAMES)

    if dt == "last_name":
        return random.choice(_LAST_NAMES)

    if dt == "name":
        return f"{random.choice(_FIRST_NAMES)} {random.choice(_LAST_NAMES)}"

    if dt == "email":
        first = random.choice(_FIRST_NAMES).lower()
        last  = random.choice(_LAST_NAMES).lower()
        num   = random.randint(10, 999)
        return f"{first}.{last}{num}@{random.choice(_DOMAINS)}"

    if dt == "username":
        return f"{random.choice(_FIRST_NAMES).lower()}{random.randint(100, 9999)}"

    if dt == "password":
        chars = string.ascii_letters + string.digits + "!@#$%"
        raw   = (
            random.choice(string.ascii_uppercase)
            + random.choice(string.digits)
            + random.choice("!@#$%")
            + "".join(random.choices(chars, k=9))
        )
        return "".join(random.sample(raw, len(raw)))

    if dt == "phone":
        return f"+1{random.randint(200,999)}{random.randint(1_000_000, 9_999_999)}"

    if dt == "birthday":
        y = random.randint(1980, 2000)
        m = random.randint(1, 12)
        d = random.randint(1, 28)
        return f"{m:02d}/{d:02d}/{y}"

    if dt == "address":
        num    = random.randint(100, 9999)
        street = random.choice(["Main St", "Oak Ave", "Park Blvd", "Elm St", "Cedar Ln"])
        return f"{num} {street}"

    if dt == "zip_code":
        return str(random.randint(10000, 99999))

    if dt == "city":
        return random.choice(["New York", "Los Angeles", "Chicago", "Houston", "Phoenix"])

    return f"random_{data_type}_{random.randint(1000, 9999)}"

def _user_profile() -> dict:
    """Read identity fields from long-term memory."""
    try:
        if _MEMORY_PATH.exists():
            data     = json.loads(_MEMORY_PATH.read_text(encoding="utf-8"))
            identity = data.get("identity", {})
            return {k: v.get("value", "") for k, v in identity.items()}
    except Exception:
        pass
    return {}

def _type(text: str, interval: float = 0.03) -> str:
    _require_pyautogui()
    time.sleep(0.3)
    pyautogui.typewrite(text, interval=interval)
    return f"Typed: {text[:60]}{'…' if len(text) > 60 else ''}"


def _smart_type(text: str, clear_first: bool = True) -> str:
    _require_pyautogui()
    if clear_first:
        _clear_field()
        time.sleep(0.1)

    if len(text) > 20 and _PYPERCLIP:
        pyperclip.copy(text)
        time.sleep(0.1)
        paste_key = "command" if _get_os() == "mac" else "ctrl"
        pyautogui.hotkey(paste_key, "v")
        return f"Smart-typed (clipboard): {text[:60]}{'…' if len(text) > 60 else ''}"

    pyautogui.typewrite(text, interval=0.04)
    return f"Smart-typed: {text[:60]}{'…' if len(text) > 60 else ''}"


def _click(x=None, y=None, button: str = "left", clicks: int = 1) -> str:
    _require_pyautogui()
    _ensure_dpi_aware()
    if x is not None and y is not None:
        left, top, width, height = _primary_monitor_rect()
        tx, ty = _clamp_to_monitor(int(round(float(x))), int(round(float(y))), left, top, width, height)
        pyautogui.moveTo(tx, ty, duration=0.08)
        time.sleep(0.04)
        pyautogui.click(tx, ty, button=button, clicks=clicks)
        return f"{'Double-c' if clicks == 2 else 'C'}licked ({tx}, {ty}) [{button}]"
    pyautogui.click(button=button, clicks=clicks)
    return f"Clicked at current position [{button}]"


def _hotkey(*keys) -> str:
    _require_pyautogui()
    pyautogui.hotkey(*keys)
    return f"Hotkey: {'+'.join(keys)}"


def _press(key: str) -> str:
    _require_pyautogui()
    pyautogui.press(key)
    return f"Pressed: {key}"


def _scroll(direction: str = "down", amount: int = 3) -> str:
    _require_pyautogui()
    vertical   = direction in ("up", "down")
    clicks     = amount if direction in ("up", "right") else -amount
    pyautogui.scroll(clicks) if vertical else pyautogui.hscroll(clicks)
    return f"Scrolled {direction} ×{amount}"


def _move(x: int, y: int, duration: float = 0.3) -> str:
    _require_pyautogui()
    pyautogui.moveTo(x, y, duration=duration)
    return f"Mouse → ({x}, {y})"


def _drag(x1: int, y1: int, x2: int, y2: int, duration: float = 0.5) -> str:
    _require_pyautogui()
    pyautogui.moveTo(x1, y1, duration=0.2)
    pyautogui.dragTo(x2, y2, duration=duration, button="left")
    return f"Dragged ({x1},{y1}) → ({x2},{y2})"


def _clipboard_get() -> str:
    if _PYPERCLIP:
        return pyperclip.paste()
    _hotkey("ctrl", "c")
    time.sleep(0.2)
    return "(copied — pyperclip unavailable for read)"


def _clipboard_paste(text: str) -> str:
    if _PYPERCLIP:
        pyperclip.copy(text)
        time.sleep(0.1)
        _require_pyautogui()
        paste_key = "command" if _get_os() == "mac" else "ctrl"
        pyautogui.hotkey(paste_key, "v")
        return f"Pasted: {text[:60]}{'…' if len(text) > 60 else ''}"
    return "pyperclip not available"


def _screenshot(save_path: str | None = None) -> str:
    _require_pyautogui()
    path = _safe_screenshot_path(save_path)
    img  = pyautogui.screenshot()
    img.save(str(path))
    return f"Screenshot saved: {path}"


def _clear_field() -> str:
    _require_pyautogui()
    select_key = "command" if _get_os() == "mac" else "ctrl"
    pyautogui.hotkey(select_key, "a")
    time.sleep(0.1)
    pyautogui.press("delete")
    return "Field cleared"

def _focus_window(title: str) -> str:
    title = str(title or "").strip()
    if not title:
        return "A window title is required."

    os_name = _get_os()

    if os_name == "windows":
        try:
            import pygetwindow

            windows = pygetwindow.getWindowsWithTitle(title)
            if not windows:
                return f"No window title matched '{title}'."
            windows[0].activate()
            time.sleep(0.3)
            return f"Focused window: {windows[0].title}"
        except Exception as e:
            return f"focus_window (Windows) failed: {e}"

    if os_name == "mac":
        try:
            subprocess.run(
                [
                    "osascript", "-e",
                    "on run argv\n"
                    "set targetName to item 1 of argv\n"
                    "tell application \"System Events\" to set frontmost of "
                    "(first process whose name contains targetName) to true\n"
                    "end run",
                    title,
                ],
                capture_output=True, text=True, timeout=5, check=True,
            )
            time.sleep(0.3)
            return f"Focused window: {title}"
        except Exception as e:
            return f"focus_window (macOS) failed: {e}"

    if os_name == "linux":
        try:
            result = subprocess.run(
                ["wmctrl", "-a", title],
                capture_output=True, timeout=5,
            )
            if result.returncode == 0:
                time.sleep(0.3)
                return f"Focused window: {title}"
        except FileNotFoundError:
            pass
        try:
            result = subprocess.run(
                ["xdotool", "search", "--name", title, "windowactivate"],
                capture_output=True, timeout=5,
            )
            if result.returncode == 0:
                time.sleep(0.3)
                return f"Focused window: {title}"
            return f"No window title matched '{title}'."
        except FileNotFoundError:
            return "focus_window (Linux) requires wmctrl or xdotool"
        except Exception as e:
            return f"focus_window (Linux) failed: {e}"

    return f"focus_window: unknown OS '{os_name}'"


def _list_windows() -> str:
    try:
        import pygetwindow

        titles = sorted({title.strip() for title in pygetwindow.getAllTitles() if title.strip()})
        if titles:
            return "Open windows:\n" + "\n".join(f"- {title}" for title in titles[:60])
    except Exception as e:
        if platform.system() != "Linux":
            return f"Could not enumerate windows: {e}"

    if platform.system() == "Linux":
        try:
            result = subprocess.run(
                ["wmctrl", "-l"], capture_output=True, text=True, timeout=5, check=True,
            )
            titles = [line.split(None, 3)[-1] for line in result.stdout.splitlines() if line.strip()]
            if titles:
                return "Open windows:\n" + "\n".join(f"- {title}" for title in titles[:60])
            return "No titled windows are open."
        except FileNotFoundError:
            try:
                listing = subprocess.run(
                    ["xdotool", "search", "--onlyvisible", "--name", "."],
                    capture_output=True, text=True, timeout=5, check=False,
                )
                window_ids = listing.stdout.splitlines()
                titles = []
                for window_id in window_ids[:60]:
                    result = subprocess.run(
                        ["xdotool", "getwindowname", window_id],
                        capture_output=True, text=True, timeout=3, check=False,
                    )
                    title = result.stdout.strip()
                    if result.returncode == 0 and title:
                        titles.append(title)
                return ("Open windows:\n" + "\n".join(f"- {title}" for title in titles)
                        if titles else "No titled windows are open.")
            except FileNotFoundError:
                return "Window listing on Linux requires pygetwindow, wmctrl, or xdotool."
            except Exception as e:
                return f"Could not enumerate windows with xdotool: {e}"
        except subprocess.CalledProcessError as e:
            return f"Could not enumerate windows: {e.stderr.strip() or e}"
        except Exception as e:
            return f"Could not enumerate windows: {e}"

    if platform.system() == "Darwin":
        script = (
            "tell application \"System Events\"\n"
            "set windowNames to {}\n"
            "repeat with proc in (every process whose background only is false)\n"
            "try\n"
            "repeat with win in windows of proc\n"
            "set end of windowNames to ((name of proc as text) & \" — \" & (name of win as text))\n"
            "end repeat\n"
            "end try\n"
            "end repeat\n"
            "end tell\n"
            "set AppleScript's text item delimiters to linefeed\n"
            "return windowNames as text"
        )
        try:
            result = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True, text=True, timeout=8, check=True,
            )
            titles = [line.strip() for line in result.stdout.splitlines() if line.strip()]
            return ("Open windows:\n" + "\n".join(f"- {title}" for title in titles[:60])
                    if titles else "No titled windows are open.")
        except Exception as e:
            return f"Could not enumerate windows on macOS: {e}"

    return "No titled windows found, or this window manager does not expose them."


def _window_controls(title: str) -> str:
    title = str(title or "").strip()
    if not title:
        return "A window title is required."
    if platform.system() != "Windows":
        return "UI Automation control inspection is currently supported on Windows only."

    try:
        from pywinauto import Desktop

        matches = Desktop(backend="uia").windows(title_re=f".*{re.escape(title)}.*")
        if not matches:
            return f"No window title matched '{title}'."
        window = matches[0]
        controls = []
        for control in window.descendants():
            info = control.element_info
            name = (info.name or "").strip()
            kind = (info.control_type or "").strip()
            if name or kind:
                controls.append(f"{kind}: {name or '(unnamed)'}")
            if len(controls) >= 60:
                break
        if not controls:
            return f"No named UI controls were found in '{window.window_text()}'."
        return f"Controls in '{window.window_text()}':\n" + "\n".join(f"- {item}" for item in controls)
    except ImportError:
        if platform.system() == "Windows":
            try:
                from actions.ui_accessibility import inspect_window_uia
                res = inspect_window_uia(title, max_elements=60)
                if not res.get("ok"):
                    return f"Could not inspect controls in '{title}': {res.get('error')}"
                lines = [
                    f"- {el.get('control_type', 'Control').replace('ControlType.', '')}: '{el.get('name', '')}'"
                    for el in res.get("elements", [])
                ]
                return (
                    f"Controls in '{res.get('window', title)}':\n" + "\n".join(lines)
                    if lines else f"No named UI controls found in '{title}'."
                )
            except Exception as uia_exc:
                return f"Windows UI Automation fallback failed: {uia_exc}"
        return "Windows UI Automation requires pywinauto. Run: python -m pip install pywinauto"
    except Exception as e:
        return f"Could not inspect controls in '{title}': {e}"


def _click_window_control(title: str, control_name: str) -> str:
    title = str(title or "").strip()
    control_name = str(control_name or "").strip()
    if not title or not control_name:
        return "Both a window title and a control name are required."
    if platform.system() != "Windows":
        return "UI Automation control clicking is currently supported on Windows only."

    clickable_types = {"Button", "CheckBox", "RadioButton", "TabItem", "MenuItem", "Hyperlink"}
    try:
        from pywinauto import Desktop

        matches = Desktop(backend="uia").windows(title_re=f".*{re.escape(title)}.*")
        if not matches:
            return f"No window title matched '{title}'."
        window = matches[0]
        candidates = [
            item for item in window.descendants()
            if item.element_info.control_type in clickable_types
            and item.element_info.name
        ]
        exact = [item for item in candidates if item.element_info.name.casefold() == control_name.casefold()]
        found = exact or [
            item for item in candidates
            if control_name.casefold() in item.element_info.name.casefold()
        ]
        if not found:
            return f"No clickable control named '{control_name}' was found in '{window.window_text()}'."
        selected = found[0]
        selected_name = selected.element_info.name
        selected_type = selected.element_info.control_type
        message = f"Clicked {selected_type} '{selected_name}' in '{window.window_text()}'."
        if re.search(r"\b(install|uninstall|delete|remove|allow|accept|agree|purchase|buy)\b",
                     selected_name, re.IGNORECASE):
            from core import confirm

            pending = confirm.pending_title()
            if pending:
                return f"Confirmation already pending for: {pending}. Complete or cancel it first."
            return confirm.request(
                key="window-control",
                title=f"Confirm '{selected_name}'",
                detail=f"Click {selected_type} '{selected_name}' in window '{window.window_text()}'.",
                run=lambda: _confirm_window_control(selected, message),
            )
        selected.click_input()
        return message
    except ImportError:
        if platform.system() == "Windows":
            try:
                from actions.ui_accessibility import click_element_uia
                res = click_element_uia(title, control_name)
                if res.get("ok"):
                    if res.get("method") == "none" and res.get("bounds"):
                        bx, by, bw, bh = res["bounds"]
                        if bw > 0 and bh > 0:
                            _click(bx + bw // 2, by + bh // 2, "left", 1)
                            return f"Clicked '{res.get('element')}' via UIA bounds center ({bx + bw // 2}, {by + bh // 2})."
                    return f"Clicked '{res.get('element')}' in '{res.get('window')}' via {res.get('method')}."
                return f"Could not click '{control_name}' in '{title}': {res.get('error')}"
            except Exception as uia_exc:
                return f"Windows UI Automation fallback failed: {uia_exc}"
        return "Windows UI Automation requires pywinauto. Run: python -m pip install pywinauto"
    except Exception as e:
        return f"Could not click '{control_name}' in '{title}': {e}"


def _confirm_window_control(control, message: str) -> str:
    try:
        control.click_input()
        return message
    except Exception as e:
        return f"Could not click the confirmed control: {e}"


def _screen_find(description: str) -> tuple[int, int] | None:
    api_key = _get_api_key()
    if not api_key:
        print("[ComputerControl] ⚠️ No API key for screen_find")
        return None

    try:
        from google.genai import types as gtypes
        import mss
        import mss.tools

        _require_pyautogui()
        _ensure_dpi_aware()

        with mss.mss() as sct:
            mon = sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0]
            mon_left, mon_top = int(mon["left"]), int(mon["top"])
            mon_w, mon_h = int(mon["width"]), int(mon["height"])
            shot = sct.grab(mon)
            image_bytes = mss.tools.to_png(shot.rgb, shot.size)

        prompt = (
            f"Locate the exact UI element described as: '{description}'. "
            "Return ONLY a JSON object using normalized 0-1000 coordinates "
            "(where 0 is top/left edge and 1000 is bottom/right edge): "
            '{"box_2d": [ymin, xmin, ymax, xmax]} '
            'If the element is not clearly visible, reply ONLY: NOT_FOUND'
        )

        from core import gemini
        response = gemini.call(
            [gtypes.Part.from_bytes(data=image_bytes, mime_type="image/png"), prompt],
            tier=gemini.FAST, timeout_ms=20_000,
        )
        if response is None:
            return None

        text = (response.text or "").strip()
        coords = _parse_normalized_box_or_point(text, mon_left, mon_top, mon_w, mon_h)
        print(f"[ComputerControl] screen_find '{description}' raw={text!r} -> {coords} (mon={mon_w}x{mon_h})")
        return coords

    except Exception as e:
        print(f"[ComputerControl] ⚠️ screen_find failed: {e}")

    return None

def computer_control(
    parameters: dict,
    response=None,
    player=None,
    session_memory=None,
) -> str:
    """
    Dispatch table for all computer control actions.

    parameters keys (all optional unless noted):
      action        : (required) one of the actions listed below
      text          : text to type or paste
      x, y          : screen coordinates
      button        : 'left' | 'right' (default: left)
      keys          : hotkey string, e.g. 'ctrl+c'
      key           : single key name, e.g. 'enter'
      direction     : 'up' | 'down' | 'left' | 'right'
      amount        : scroll amount (default: 3)
      seconds       : wait duration
      title         : window title fragment for focus_window
      description   : natural-language element description for screen_find/click
      type          : data type for random_data
      field         : memory field name for user_data
      clear_first   : bool, clear field before typing (default: true)
      path          : save path for screenshot (must be inside home dir)

    Actions:
      type          — type text at cursor
      smart_type    — clear field + type (clipboard-backed)
      click         — left click
      double_click  — double left click
      right_click   — right click
      move          — move mouse
      drag          — click-drag between two points
      hotkey        — key combination
      press         — single key
      scroll        — scroll the wheel
      copy          — read clipboard
      paste         — write + paste clipboard
      screenshot    — capture screen (safe path only)
      wait          — sleep N seconds
      clear_field   — select-all + delete
      focus_window  — bring window to foreground
      list_windows  — list titled open windows
      window_controls — inspect controls in a Windows installer/dialog
      click_window_control — click a named button or other clickable control
      screen_find   — AI element finder (returns x,y)
      screen_click  — AI element finder + click
      random_data   — generate fake form data
      user_data     — pull real data from memory
    """
    params = parameters or {}
    action = params.get("action", "").lower().strip()

    if not action:
        return "No action specified for computer_control."

    if player:
        player.write_log(f"[Computer] {action}")

    print(f"[ComputerControl] ▶ {action}  {params}")

    try:

        if action == "type":
            return _type(params.get("text", ""))

        if action == "smart_type":
            return _smart_type(
                params.get("text", ""),
                clear_first=params.get("clear_first", True),
            )

        if action in ("click", "left_click"):
            return _click(params.get("x"), params.get("y"), "left", 1)

        if action == "double_click":
            return _click(params.get("x"), params.get("y"), "left", 2)

        if action == "right_click":
            return _click(params.get("x"), params.get("y"), "right", 1)

        if action == "move":
            return _move(int(params.get("x", 0)), int(params.get("y", 0)))

        if action == "drag":
            return _drag(
                int(params.get("x1", 0)), int(params.get("y1", 0)),
                int(params.get("x2", 0)), int(params.get("y2", 0)),
            )

        if action == "hotkey":
            raw  = params.get("keys", "")
            keys = [k.strip() for k in raw.split("+")] if isinstance(raw, str) else raw
            return _hotkey(*keys)

        if action == "press":
            return _press(params.get("key", "enter"))

        if action == "scroll":
            return _scroll(
                direction=params.get("direction", "down"),
                amount=int(params.get("amount", 3)),
            )

        if action == "copy":
            return _clipboard_get()

        if action == "paste":
            return _clipboard_paste(params.get("text", ""))

        if action == "screenshot":
            return _screenshot(params.get("path"))

        if action == "screen_find":
            coords = _screen_find(params.get("description", ""))
            return f"{coords[0]},{coords[1]}" if coords else "NOT_FOUND"

        if action == "screen_click":
            desc = str(params.get("description", "")).strip()
            if not desc:
                return "No description provided for screen_click."
            # 1. Exact semantic Windows UI Automation first for short control labels
            if platform.system() == "Windows" and len(desc.split()) <= 3:
                try:
                    import pygetwindow as gw
                    from actions.ui_accessibility import click_element_uia
                    aw = gw.getActiveWindow()
                    if aw and aw.title:
                        res = click_element_uia(aw.title, desc)
                        if res.get("ok"):
                            if res.get("method") == "none" and res.get("bounds"):
                                bx, by, bw, bh = res["bounds"]
                                if bw > 0 and bh > 0:
                                    _click(bx + bw // 2, by + bh // 2, "left", 1)
                                    return f"Clicked '{res.get('element')}' accurately via UIA bounds ({bx + bw // 2}, {by + bh // 2})"
                            return f"Clicked '{res.get('element')}' accurately via UIA {res.get('method')}"
                except Exception:
                    pass
            # 2. Normalized [0..1000] Gemini box_2d visual locator -> exact OS pixel center
            coords = _screen_find(desc)
            if coords:
                time.sleep(0.15)
                _click(x=coords[0], y=coords[1])
                return f"Clicked '{desc}' at {coords}"
            return f"Element not found on screen: '{desc}'"

        if action == "ocr_find":
            try:
                from actions.screen_processor import find_text_on_screen
                matches = find_text_on_screen(params.get("description", ""))
                if not matches:
                    return "OCR found no matching text."
                first = matches[0]
                return (
                    f"Found '{first['text']}' at ({first['x']},{first['y']}) "
                    f"with confidence {first['confidence']:.0f}%."
                )
            except Exception as exc:
                return f"OCR screen search failed: {exc}"

        if action == "visual_verify":
            try:
                from actions.screen_processor import visual_verify
                verification = visual_verify(params.get("description", ""))
                return json.dumps(verification, ensure_ascii=False)
            except Exception as exc:
                return f"Visual verification failed: {exc}"

        if action == "wait":
            secs = float(params.get("seconds", 1.0))
            secs = min(secs, 30.0)
            time.sleep(secs)
            return f"Waited {secs}s"

        if action == "clear_field":
            return _clear_field()

        if action == "focus_window":
            return _focus_window(params.get("title", ""))

        if action == "list_windows":
            return _list_windows()

        if action == "window_controls":
            return _window_controls(params.get("title", ""))

        if action == "click_window_control":
            return _click_window_control(
                params.get("title", ""),
                params.get("control_name", ""),
            )

        if action == "random_data":
            dt     = params.get("type", "name")
            result = _random_data(dt)
            print(f"[ComputerControl] 🎲 random {dt} → {result}")
            return result

        if action == "user_data":
            field   = params.get("field", "name")
            profile = _user_profile()
            value   = profile.get(field, "")
            if not value:
                value = _random_data(field)
                print(f"[ComputerControl] ⚠️ No '{field}' in memory, using random: {value}")
            return value

        return f"Unknown action: '{action}'"

    except Exception as e:
        print(f"[ComputerControl] ❌ {action}: {e}")
        return f"computer_control '{action}' failed: {e}"


# ── Tool declaration (auto-discovered by core/action_loader.py) ──────────────
TOOL = {
    "name": "computer_control",
    "description": (
        "Control the desktop and manage application windows. IMPORTANT FOR ACCURATE CLICKS: "
        "always prefer `screen_click` (with `description`) or `click_window_control` (with `title` + `control_name`) "
        "over `click` with guessed x,y coordinates — screen preview frames are downscaled and raw guessed coordinates miss targets."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "type | smart_type | click | double_click | right_click | hotkey | press | scroll | move | copy | paste | screenshot | wait | clear_field | focus_window | list_windows | window_controls | click_window_control | screen_find | screen_click | ocr_find | visual_verify | random_data | user_data"
            },
            "text": {
                "type": "STRING",
                "description": "Text to type or paste"
            },
            "x": {
                "type": "INTEGER",
                "description": "X coordinate"
            },
            "y": {
                "type": "INTEGER",
                "description": "Y coordinate"
            },
            "keys": {
                "type": "STRING",
                "description": "Key combination e.g. 'ctrl+c'"
            },
            "key": {
                "type": "STRING",
                "description": "Single key e.g. 'enter'"
            },
            "direction": {
                "type": "STRING",
                "description": "up | down | left | right"
            },
            "amount": {
                "type": "INTEGER",
                "description": "Scroll amount (default: 3)"
            },
            "seconds": {
                "type": "NUMBER",
                "description": "Seconds to wait"
            },
            "title": {
                "type": "STRING",
                "description": "Window title fragment for focus_window, window_controls, or click_window_control"
            },
            "control_name": {
                "type": "STRING",
                "description": "Visible name of a clickable Windows UI control, such as a button label"
            },
            "description": {
                "type": "STRING",
                "description": "Element description for screen_find/screen_click"
            },
            "type": {
                "type": "STRING",
                "description": "Data type for random_data"
            },
            "field": {
                "type": "STRING",
                "description": "Field for user_data: name|email|city"
            },
            "clear_first": {
                "type": "BOOLEAN",
                "description": "Clear field before typing (default: true)"
            },
            "path": {
                "type": "STRING",
                "description": "Save path for screenshot"
            }
        },
        "required": [
            "action"
        ]
    },
    "handler": computer_control,
}
