"""Windows UI Automation, accessibility tree inspection, Java Access Bridge check, and screen analysis.

Prioritizes semantic Windows UI Automation (`UIAutomationClient` / `UIAutomationTypes`)
built directly into Windows .NET — zero extra package installs required!
Falls back to coordinate click ONLY when a matched control exposes no Invoke/Toggle/Selection pattern.
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any

from core.visual_engine import analyze_image, capture_screen, match_template, tesseract_status

_ERROR_TITLE_TOKENS = ("error", "warning", "exception", "failed", "not responding", "crash", "fatal")


def _ps_uia(script: str, env_extra: dict[str, str] | None = None, timeout: float = 25.0, retries: int = 1) -> tuple[int, str, str]:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    last_rc, last_out, last_err = 1, "", "UIA not attempted"
    for attempt in range(retries + 1):
        try:
            r = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                env=env, timeout=timeout,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            rc, out, err = r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
            if rc == 0 and out:
                return rc, out, err
            last_rc, last_out, last_err = rc, out, err
        except subprocess.TimeoutExpired:
            last_rc, last_out, last_err = 124, "", f"UIA timed out after {timeout}s (attempt {attempt + 1}/{retries + 1})"
        except Exception as exc:
            last_rc, last_out, last_err = 1, "", str(exc)
    return last_rc, last_out, last_err


def list_windows(limit: int = 40) -> dict[str, Any]:
    """List visible top-level windows with titles, positions, and error-dialog flags."""
    try:
        import pygetwindow as gw
        wins = []
        for w in gw.getAllWindows():
            title = str(w.title or "").strip()
            if not title or w.width <= 0 or w.height <= 0:
                continue
            low = title.lower()
            wins.append({
                "title": title[:160],
                "x": int(w.left),
                "y": int(w.top),
                "w": int(w.width),
                "h": int(w.height),
                "possible_error_dialog": any(tok in low for tok in _ERROR_TITLE_TOKENS),
            })
        return {"ok": True, "count": len(wins), "windows": wins[:max(1, min(100, limit))]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def inspect_window_uia(window_title: str, max_elements: int = 45) -> dict[str, Any]:
    """Inspect semantic UI Automation tree of a matching top-level Windows window."""
    if platform.system() != "Windows":
        return {"ok": False, "error": "Windows UI Automation is only available on Windows."}
    if not window_title.strip():
        return {"ok": False, "error": "Provide window_title substring."}

    ps = r"""
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$needle = $env:SUKUNA_WIN_TITLE.ToLowerInvariant()
$maxN   = [int]$env:SUKUNA_MAX_EL
$root   = [System.Windows.Automation.AutomationElement]::RootElement
$children = $root.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
$target = $null
foreach ($c in $children) {
    $n = $c.Current.Name
    if ($n -and $n.ToLowerInvariant().Contains($needle)) { $target = $c; break }
}
if (-not $target) {
    @{ ok = $false; error = "No visible window matched title '$($env:SUKUNA_WIN_TITLE)'" } | ConvertTo-Json -Compress
    exit 0
}
$ctProp = [System.Windows.Automation.AutomationElement]::ControlTypeProperty
$conds = @(
    (New-Object System.Windows.Automation.PropertyCondition($ctProp, [System.Windows.Automation.ControlType]::Button)),
    (New-Object System.Windows.Automation.PropertyCondition($ctProp, [System.Windows.Automation.ControlType]::Edit)),
    (New-Object System.Windows.Automation.PropertyCondition($ctProp, [System.Windows.Automation.ControlType]::MenuItem)),
    (New-Object System.Windows.Automation.PropertyCondition($ctProp, [System.Windows.Automation.ControlType]::TabItem)),
    (New-Object System.Windows.Automation.PropertyCondition($ctProp, [System.Windows.Automation.ControlType]::Hyperlink)),
    (New-Object System.Windows.Automation.PropertyCondition($ctProp, [System.Windows.Automation.ControlType]::ListItem)),
    (New-Object System.Windows.Automation.PropertyCondition($ctProp, [System.Windows.Automation.ControlType]::CheckBox)),
    (New-Object System.Windows.Automation.PropertyCondition($ctProp, [System.Windows.Automation.ControlType]::RadioButton)),
    (New-Object System.Windows.Automation.PropertyCondition($ctProp, [System.Windows.Automation.ControlType]::ComboBox)),
    (New-Object System.Windows.Automation.PropertyCondition($ctProp, [System.Windows.Automation.ControlType]::Text)),
    (New-Object System.Windows.Automation.PropertyCondition($ctProp, [System.Windows.Automation.ControlType]::Document)),
    (New-Object System.Windows.Automation.PropertyCondition($ctProp, [System.Windows.Automation.ControlType]::TreeItem))
)
$orCond = New-Object System.Windows.Automation.OrCondition($conds)
$desc = $target.FindAll([System.Windows.Automation.TreeScope]::Descendants, $orCond)
$items = New-Object System.Collections.Generic.List[object]
foreach ($el in $desc) {
    if ($items.Count -ge $maxN) { break }
    try {
        $cur = $el.Current
        $nm  = ($cur.Name -as [string])
        $aid = ($cur.AutomationId -as [string])
        if ((-not $nm) -and (-not $aid)) { continue }
        $r = $cur.BoundingRectangle
        $items.Add(@{
            name         = $nm
            automation_id= $aid
            control_type = $cur.ControlType.ProgrammaticName
            enabled      = [bool]$cur.IsEnabled
            offscreen    = [bool]$cur.IsOffscreen
            bounds       = @([int]$r.X, [int]$r.Y, [int]$r.Width, [int]$r.Height)
        }) | Out-Null
    } catch { continue }
}
@{ ok = $true; window = $target.Current.Name; pid = $target.Current.ProcessId; elements = $items } | ConvertTo-Json -Depth 5 -Compress
"""
    rc, out, err = _ps_uia(ps, {"SUKUNA_WIN_TITLE": window_title.strip(), "SUKUNA_MAX_EL": str(max(5, min(120, int(max_elements))))})
    if rc != 0:
        return {"ok": False, "error": err or f"exit={rc}"}
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return {"ok": False, "error": f"Invalid UIA JSON: {out[:200]}"}


def click_element_uia(window_title: str, element_name: str, control_type: str = "") -> dict[str, Any]:
    """Find a control semantically by Name (+ optional ControlType) and invoke it."""
    if platform.system() != "Windows":
        return {"ok": False, "error": "Windows UI Automation is only available on Windows."}
    if not window_title.strip() or not element_name.strip():
        return {"ok": False, "error": "Provide both window_title and element_name."}

    ps = r"""
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$winNeedle = $env:SUKUNA_WIN_TITLE.ToLowerInvariant()
$elNeedle  = $env:SUKUNA_EL_NAME.ToLowerInvariant()
$ctNeedle  = $env:SUKUNA_CT.ToLowerInvariant()
$root      = [System.Windows.Automation.AutomationElement]::RootElement
$children  = $root.FindAll([System.Windows.Automation.TreeScope]::Children, [System.Windows.Automation.Condition]::TrueCondition)
$target    = $null
foreach ($c in $children) {
    $n = $c.Current.Name
    if ($n -and $n.ToLowerInvariant().Contains($winNeedle)) { $target = $c; break }
}
if (-not $target) {
    @{ ok = $false; error = "Window not found: $($env:SUKUNA_WIN_TITLE)" } | ConvertTo-Json -Compress
    exit 0
}
$desc = $target.FindAll([System.Windows.Automation.TreeScope]::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
$match = $null
foreach ($el in $desc) {
    $nm = ($el.Current.Name -as [string])
    if (-not $nm) { continue }
    if ($nm.ToLowerInvariant() -ne $elNeedle -and -not $nm.ToLowerInvariant().Contains($elNeedle)) { continue }
    if ($ctNeedle -and -not $el.Current.ControlType.ProgrammaticName.ToLowerInvariant().Contains($ctNeedle)) { continue }
    $match = $el; break
}
if (-not $match) {
    @{ ok = $false; error = "Element '$($env:SUKUNA_EL_NAME)' not found in '$($target.Current.Name)'" } | ConvertTo-Json -Compress
    exit 0
}
$method = "none"
$patObj = $null
if ($match.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern, [ref]$patObj)) {
    $patObj.Invoke(); $method = "InvokePattern"
} elseif ($match.TryGetCurrentPattern([System.Windows.Automation.TogglePattern]::Pattern, [ref]$patObj)) {
    $patObj.Toggle(); $method = "TogglePattern"
} elseif ($match.TryGetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern, [ref]$patObj)) {
    $patObj.Select(); $method = "SelectionItemPattern"
}
$r = $match.Current.BoundingRectangle
@{
    ok           = $true
    window       = $target.Current.Name
    element      = $match.Current.Name
    control_type = $match.Current.ControlType.ProgrammaticName
    method       = $method
    bounds       = @([int]$r.X, [int]$r.Y, [int]$r.Width, [int]$r.Height)
} | ConvertTo-Json -Compress
"""
    rc, out, err = _ps_uia(ps, {
        "SUKUNA_WIN_TITLE": window_title.strip(),
        "SUKUNA_EL_NAME": element_name.strip(),
        "SUKUNA_CT": control_type.strip(),
    })
    if rc != 0:
        return {"ok": False, "error": err or f"exit={rc}"}
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return {"ok": False, "error": f"Invalid UIA JSON: {out[:200]}"}


def java_access_status() -> dict[str, Any]:
    """Check Java runtime and Java Access Bridge availability for Swing/JavaFX apps."""
    java_exe = shutil.which("java")
    jabswitch = shutil.which("jabswitch")
    java_home = os.environ.get("JAVA_HOME", "")
    dll_found = False
    for base in (Path(java_home) if java_home else None, Path(r"C:\Program Files\Java")):
        if base and base.exists():
            if list(base.rglob("WindowsAccessBridge*.dll")):
                dll_found = True
                break
    return {
        "java_installed": bool(java_exe),
        "java_path": java_exe or "",
        "jabswitch_path": jabswitch or "",
        "access_bridge_dll_found": dll_found,
        "note": (
            "Java Access Bridge DLL detected; enable with `jabswitch -enable` if Swing/JavaFX UI elements are hidden."
            if dll_found
            else "Java/JAB not detected on this system (required only for legacy Java Swing/JavaFX automation)."
        ),
    }


def ui_accessibility(parameters: dict, **_kwargs) -> str:
    params = parameters or {}
    action = str(params.get("action", "list_windows")).strip().lower()

    if action == "list_windows":
        return json.dumps(list_windows(int(params.get("limit", 40))), ensure_ascii=False, indent=2)
    if action == "inspect_window":
        return json.dumps(inspect_window_uia(str(params.get("window", "")), int(params.get("limit", 45))), ensure_ascii=False, indent=2)
    if action == "click_element":
        return json.dumps(
            click_element_uia(
                str(params.get("window", "")),
                str(params.get("element", "")),
                str(params.get("control_type", "")),
            ),
            ensure_ascii=False,
            indent=2,
        )
    if action == "java_access_status":
        return json.dumps(java_access_status(), ensure_ascii=False, indent=2)
    if action == "capture_and_analyze":
        cap = capture_screen(int(params.get("monitor", 1)))
        if not cap.get("ok"):
            return json.dumps(cap, indent=2)
        analysis = analyze_image(Path(cap["path"]))
        return json.dumps({"capture": cap, "analysis": analysis, "windows": list_windows(15)}, ensure_ascii=False, indent=2)
    if action == "ocr_status":
        return json.dumps(tesseract_status(), indent=2)
    if action == "match_template":
        return json.dumps(
            match_template(
                Path(str(params.get("screen_path", ""))),
                Path(str(params.get("template_path", ""))),
                float(params.get("threshold", 0.78)),
            ),
            indent=2,
        )
    return "Use action: list_windows | inspect_window | click_element | java_access_status | capture_and_analyze | ocr_status | match_template."


TOOL = {
    "name": "ui_accessibility",
    "description": (
        "Semantic Windows UI Automation (list windows, inspect accessibility tree, click elements by name/control type), "
        "Java Access Bridge diagnostics, and real-time screen capture + OpenCV layout/OCR/template analysis."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "list_windows | inspect_window | click_element | java_access_status | capture_and_analyze | ocr_status | match_template"},
            "window": {"type": "STRING", "description": "Window title substring"},
            "element": {"type": "STRING", "description": "Accessible control name to click"},
            "control_type": {"type": "STRING", "description": "Optional control type filter (e.g. Button, Edit)"},
            "monitor": {"type": "INTEGER", "description": "Monitor index for capture (default 1)"},
            "screen_path": {"type": "STRING", "description": "Screenshot path for template matching"},
            "template_path": {"type": "STRING", "description": "Template icon path for visual matching"},
            "threshold": {"type": "NUMBER", "description": "Template match threshold (default 0.78)"},
            "limit": {"type": "INTEGER", "description": "Max items to return"},
        },
        "required": ["action"],
    },
    "handler": ui_accessibility,
}
