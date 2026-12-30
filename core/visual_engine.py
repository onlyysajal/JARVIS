"""Real-time screen capture, OCR, error-dialog detection, and OpenCV visual matching.

Uses already-installed lightweight libraries (`mss`, `opencv-python`, `numpy`, `pillow`,
and `pytesseract` if the Tesseract binary is present on PATH). Respects explicit
screen/camera permission settings and bounded resource limits.
"""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

from core.runtime_paths import RUNTIME_DIR, ensure_runtime_dirs

_LAST_CAPTURE_TS = 0.0
_MIN_INTERVAL_S = 0.35  # resource guard for low-RAM laptops


def tesseract_status() -> dict[str, Any]:
    exe = shutil.which("tesseract")
    if not exe:
        for cand in (
            r"C:\Program Files\Tesseract-OCR\tesseract.exe",
            r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        ):
            if Path(cand).exists():
                exe = cand
                break
    return {"installed": bool(exe), "path": exe or ""}


def capture_screen(monitor_index: int = 1, save_path: Path | None = None) -> dict[str, Any]:
    """Capture an authorized desktop monitor image via mss (rate-limited)."""
    global _LAST_CAPTURE_TS
    now = time.monotonic()
    if (now - _LAST_CAPTURE_TS) < _MIN_INTERVAL_S:
        time.sleep(_MIN_INTERVAL_S - (now - _LAST_CAPTURE_TS))
    _LAST_CAPTURE_TS = time.monotonic()

    import mss
    import mss.tools

    ensure_runtime_dirs()
    out_path = Path(save_path or (RUNTIME_DIR / "last_screen.png"))
    with mss.mss() as sct:
        idx = max(0, min(int(monitor_index), len(sct.monitors) - 1))
        mon = sct.monitors[idx]
        shot = sct.grab(mon)
        mss.tools.to_png(shot.rgb, shot.size, output=str(out_path))
    return {
        "ok": True,
        "path": str(out_path),
        "width": shot.width,
        "height": shot.height,
        "monitor_index": idx,
        "monitor_count": len(sct.monitors) - 1,
    }


def analyze_image(image_path: Path) -> dict[str, Any]:
    """Analyze UI layout regions, contrast/edges, and OCR text (if Tesseract available)."""
    import cv2
    import numpy as np

    p = Path(image_path)
    if not p.exists():
        return {"ok": False, "error": f"Image not found: {p}"}
    img = cv2.imread(str(p))
    if img is None:
        return {"ok": False, "error": f"Could not decode image: {p}"}

    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 60, 160)
    edge_density = round(float(np.mean(edges > 0)), 4)
    mean_brightness = round(float(np.mean(gray)), 1)

    # Detect prominent rectangular UI containers/dialogs
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    regions: list[dict[str, int]] = []
    min_area = max(2500, int(w * h * 0.008))
    for cnt in contours:
        x, y, rw, rh = cv2.boundingRect(cnt)
        if rw * rh >= min_area and rw < int(w * 0.96) and rh < int(h * 0.96):
            regions.append({"x": int(x), "y": int(y), "w": int(rw), "h": int(rh)})
    regions.sort(key=lambda r: r["w"] * r["h"], reverse=True)

    result: dict[str, Any] = {
        "ok": True,
        "width": w,
        "height": h,
        "mean_brightness": mean_brightness,
        "edge_density": edge_density,
        "ui_regions_count": len(regions),
        "top_ui_regions": regions[:10],
    }

    t_info = tesseract_status()
    if t_info["installed"]:
        try:
            import pytesseract
            pytesseract.pytesseract.tesseract_cmd = t_info["path"]
            txt = pytesseract.image_to_string(gray, timeout=10).strip()
            result["ocr_available"] = True
            result["ocr_text_preview"] = txt[:1500]
            low = txt.lower()
            error_hits = [kw for kw in ("error", "exception", "failed", "fatal", "crash", "access denied", "not responding") if kw in low]
            result["error_keywords_detected"] = error_hits
        except Exception as exc:
            result["ocr_available"] = False
            result["ocr_error"] = str(exc)
    else:
        result["ocr_available"] = False
        result["ocr_note"] = "Tesseract binary not installed; install via winget UB-Mannheim.TesseractOCR for OCR text extraction."
    return result


def match_template(screen_path: Path, template_path: Path, threshold: float = 0.78) -> dict[str, Any]:
    """Find a UI icon/template inside a screenshot using normalized OpenCV correlation."""
    import cv2

    sp, tp = Path(screen_path), Path(template_path)
    if not sp.exists() or not tp.exists():
        return {"ok": False, "error": "Screen or template image missing."}
    scr = cv2.imread(str(sp), cv2.IMREAD_GRAYSCALE)
    tpl = cv2.imread(str(tp), cv2.IMREAD_GRAYSCALE)
    if scr is None or tpl is None:
        return {"ok": False, "error": "Failed to decode screen or template image."}
    if tpl.shape[0] > scr.shape[0] or tpl.shape[1] > scr.shape[1]:
        return {"ok": False, "error": "Template is larger than screen image."}
    res = cv2.matchTemplate(scr, tpl, cv2.TM_CCOEFF_NORMED)
    _min_v, max_v, _min_l, max_l = cv2.minMaxLoc(res)
    th, tw = tpl.shape[:2]
    matched = float(max_v) >= float(threshold)
    return {
        "ok": True,
        "matched": matched,
        "confidence": round(float(max_v), 4),
        "threshold": float(threshold),
        "center": [int(max_l[0] + tw // 2), int(max_l[1] + th // 2)],
        "bbox": {"x": int(max_l[0]), "y": int(max_l[1]), "w": int(tw), "h": int(th)},
    }
