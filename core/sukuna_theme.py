"""SUKUNA UI visual theme, typography loader, and custom vector emblems.

Keeps all Sukuna-specific visual tokens, custom font registration, and crisp
QPainter vector icons/frames in one modular file so `ui.py` stays maintainable
while preserving 100% of existing backend functionality.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush, QColor, QFont, QFontDatabase, QLinearGradient,
    QPainter, QPainterPath, QPen, QRadialGradient,
)


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


ASSETS_DIR = _base_dir() / "assets"
FONTS_DIR  = ASSETS_DIR / "fonts"

SCENE_PATH    = ASSETS_DIR / "sukuna_scene.png"
ENV_BG_PATH   = ASSETS_DIR / "sukuna_env_bg.png"
CUTOUT_PATH   = ASSETS_DIR / "sukuna_cutout.png"
PORTRAIT_PATH = ASSETS_DIR / "sukuna_portrait.png"
EMBLEM_PATH   = ASSETS_DIR / "sukuna_emblem.png"
ICON_PATH     = ASSETS_DIR / "sukuna.ico"

# Exact eye iris & crimson moon positions inside `sukuna_scene.png` (1028 x 750)
SCENE_EYE_LEFT   = (0.5224, 0.3440)
SCENE_EYE_RIGHT  = (0.6712, 0.3453)
SCENE_MARK_LEFT  = (0.4844, 0.3680)
SCENE_MARK_RIGHT = (0.7111, 0.3707)
SCENE_MOON_POS     = (0.1171, 0.7649)
# Exact center & radius (normalized to width) of the painted crimson halo ring
# behind Sukuna's head inside `sukuna_scene.png` (1028 x 750)
SCENE_RING_CENTER  = (0.5953, 0.3627)
SCENE_RING_R_W     = 0.2720

# Subtle orbiting cursed-technique glyphs for the holographic ring
HUD_JP_GLYPHS = ("両", "面", "宿", "儺", "術", "式", "咒", "印")


def prefers_reduced_motion() -> bool:
    """Check OS reduced-motion setting (Windows SPI_GETCLIENTAREAANIMATION)."""
    try:
        if sys.platform == "win32":
            import ctypes
            enabled = ctypes.c_int(1)
            # SPI_GETCLIENTAREAANIMATION = 0x1042
            ok = ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
            if ok and enabled.value == 0:
                return True
    except Exception:
        pass
    return False

# Official SUKUNA color tokens
PALETTE = {
    "BG":       "#050203",   # primary background
    "DARK":     "#0a0305",   # header / sidebar base
    "PANEL":    "#100407",   # secondary background
    "PANEL2":   "#130509",   # panel background
    "BAR_BG":   "#1f070e",   # progress track
    "BORDER":   "#4a0f20",   # thin muted crimson border
    "BORDER_A": "#6e1028",   # active crimson frame
    "BORDER_B": "#b90032",   # secondary accent / strong border
    "PRI":      "#ff1744",   # primary accent
    "PRI_DIM":  "#b90032",   # secondary accent
    "PRI_GHO":  "#2d0611",   # subtle crimson wash
    "GLOW":     "#ff315c",   # glow accent
    "ACC":      "#ff315c",   # speaking / energy highlight
    "ACC2":     "#ffb52e",   # warning / processing
    "GREEN":    "#00e58a",   # success
    "GREEN_D":  "#009e60",
    "RED":      "#ff1744",
    "MUTED_C":  "#e0244b",
    "TEXT":     "#f5e8ec",   # primary text
    "TEXT_DIM": "#7d606a",
    "TEXT_MED": "#a58c96",   # secondary text
    "WHITE":    "#f5e8ec",
}


# ── Custom Font Loading ───────────────────────────────────────────────────────
_FONTS_LOADED = False
_FONT_TITLE   = "Permanent Marker"
_FONT_DISPLAY = "Orbitron"
_FONT_UI      = "Rajdhani"
_FONT_MONO    = "JetBrains Mono"
_FONT_JP      = "Reggae One"


def ensure_fonts_loaded() -> None:
    """Register bundled fonts from `assets/fonts/` once per process."""
    global _FONTS_LOADED, _FONT_TITLE, _FONT_DISPLAY, _FONT_UI, _FONT_MONO, _FONT_JP
    if _FONTS_LOADED:
        return
    _FONTS_LOADED = True

    if FONTS_DIR.is_dir():
        loaded_fams: set[str] = set()
        for ttf in sorted(FONTS_DIR.glob("*.ttf")):
            try:
                fid = QFontDatabase.addApplicationFont(str(ttf))
                if fid >= 0:
                    loaded_fams.update(QFontDatabase.applicationFontFamilies(fid))
            except Exception:
                pass
    else:
        loaded_fams = set()

    all_fams = set(QFontDatabase.families()) | loaded_fams

    def _pick(*candidates: str) -> str:
        for name in candidates:
            if name in all_fams:
                return name
        return "Segoe UI"

    _FONT_TITLE   = _pick("Permanent Marker", "Reggae One", "Impact", "Arial Black")
    _FONT_DISPLAY = _pick("Orbitron", "Arial Black", "Impact", "Segoe UI")
    _FONT_UI      = _pick("Rajdhani", "Segoe UI", "Arial")
    _FONT_MONO    = _pick("JetBrains Mono", "Cascadia Mono", "Consolas", "Courier New")
    _FONT_JP      = _pick("Reggae One", "Yu Gothic", "MS Gothic", "Meiryo")


def _make_font(family: str, size: int, weight: QFont.Weight,
               spacing: float | None = None, italic: bool = False) -> QFont:
    ensure_fonts_loaded()
    f = QFont(family, size, weight)
    f.setItalic(italic)
    if spacing is not None:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f


def font_title(size: int = 24, spacing: float = 2.0) -> QFont:
    ensure_fonts_loaded()
    return _make_font(_FONT_TITLE, size, QFont.Weight.Bold, spacing=spacing, italic=True)


def font_display(size: int = 12, weight: QFont.Weight = QFont.Weight.Bold,
                 spacing: float = 1.2) -> QFont:
    ensure_fonts_loaded()
    return _make_font(_FONT_DISPLAY, size, weight, spacing=spacing)


def font_ui(size: int = 9, weight: QFont.Weight = QFont.Weight.DemiBold,
            spacing: float = 0.6) -> QFont:
    ensure_fonts_loaded()
    return _make_font(_FONT_UI, size, weight, spacing=spacing)


def font_mono(size: int = 8, weight: QFont.Weight = QFont.Weight.Normal,
              spacing: float | None = None) -> QFont:
    ensure_fonts_loaded()
    return _make_font(_FONT_MONO, size, weight, spacing=spacing)


def font_jp(size: int = 22) -> QFont:
    ensure_fonts_loaded()
    return _make_font(_FONT_JP, size, QFont.Weight.Bold)


def qc(hex_str: str, alpha: int = 255) -> QColor:
    c = QColor(hex_str)
    c.setAlpha(max(0, min(255, int(alpha))))
    return c


# ── Custom Chamfered Frame Painting ───────────────────────────────────────────
def chamfer_path(rect: QRectF, cut: float = 10.0,
                 tl: bool = True, tr: bool = True,
                 br: bool = True, bl: bool = True) -> QPainterPath:
    """Return a sharp sci-fi chamfered rectangle path."""
    x0, y0, x1, y1 = rect.left(), rect.top(), rect.right(), rect.bottom()
    c = min(cut, rect.width() * 0.25, rect.height() * 0.25)
    path = QPainterPath()
    path.moveTo(x0 + (c if tl else 0), y0)
    path.lineTo(x1 - (c if tr else 0), y0)
    if tr:
        path.lineTo(x1, y0 + c)
    path.lineTo(x1, y1 - (c if br else 0))
    if br:
        path.lineTo(x1 - c, y1)
    path.lineTo(x0 + (c if bl else 0), y1)
    if bl:
        path.lineTo(x0, y1 - c)
    path.lineTo(x0, y0 + (c if tl else 0))
    path.closeSubpath()
    return path


def draw_chamfer_panel(
    p: QPainter,
    rect: QRectF,
    bg_col: QColor,
    border_col: QColor,
    cut: float = 10.0,
    border_w: float = 1.2,
    accent_col: QColor | None = None,
    glow: bool = False,
) -> None:
    """Draw a sharp dark crimson-framed panel with optional corner highlights."""
    path = chamfer_path(rect, cut=cut)
    if glow:
        for extra, alpha in ((3.2, 26), (1.8, 48)):
            gc = QColor(border_col)
            gc.setAlpha(alpha)
            p.setPen(QPen(gc, extra))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)

    p.setBrush(QBrush(bg_col))
    p.setPen(QPen(border_col, border_w))
    p.drawPath(path)

    if accent_col is not None:
        p.setPen(QPen(accent_col, 1.8))
        arm = min(16.0, rect.width() * 0.14)
        x0, y0, x1, y1 = rect.left(), rect.top(), rect.right(), rect.bottom()
        # Top-left & bottom-right razor accent ticks
        p.drawLine(QPointF(x0 + cut, y0), QPointF(x0 + cut + arm, y0))
        p.drawLine(QPointF(x1 - cut - arm, y1), QPointF(x1 - cut, y1))


# ── Custom Vector Emblems & Icons ─────────────────────────────────────────────
def draw_sukuna_emblem(
    p: QPainter,
    rect: QRectF,
    color: QColor,
    glow_color: QColor | None = None,
    intensity: float = 1.0,
) -> None:
    """Draw the sharp crimson Sukuna cursed-crest trident emblem."""
    cx, cy = rect.center().x(), rect.center().y()
    s = min(rect.width(), rect.height()) * 0.48
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    # Center blade
    blade = QPainterPath()
    blade.moveTo(cx, cy - s * 1.00)
    blade.lineTo(cx + s * 0.22, cy - s * 0.12)
    blade.lineTo(cx, cy + s * 1.02)
    blade.lineTo(cx - s * 0.22, cy - s * 0.12)
    blade.closeSubpath()

    # Left curved horn (Sukuna forehead mark inspired)
    l_horn = QPainterPath()
    l_horn.moveTo(cx - s * 0.72, cy - s * 0.62)
    l_horn.lineTo(cx - s * 0.34, cy - s * 0.02)
    l_horn.lineTo(cx - s * 0.18, cy + s * 0.62)
    l_horn.lineTo(cx - s * 0.62, cy + s * 0.12)
    l_horn.lineTo(cx - s * 0.88, cy - s * 0.16)
    l_horn.closeSubpath()

    # Right curved horn (mirrored)
    r_horn = QPainterPath()
    r_horn.moveTo(cx + s * 0.72, cy - s * 0.62)
    r_horn.lineTo(cx + s * 0.34, cy - s * 0.02)
    r_horn.lineTo(cx + s * 0.18, cy + s * 0.62)
    r_horn.lineTo(cx + s * 0.62, cy + s * 0.12)
    r_horn.lineTo(cx + s * 0.88, cy - s * 0.16)
    r_horn.closeSubpath()

    # Soft radial aura
    if glow_color is not None and intensity > 0.05:
        grad = QRadialGradient(cx, cy, s * 1.35)
        gc0 = QColor(glow_color)
        gc0.setAlpha(int(95 * min(1.3, intensity)))
        gc1 = QColor(glow_color)
        gc1.setAlpha(0)
        grad.setColorAt(0.0, gc0)
        grad.setColorAt(1.0, gc1)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawEllipse(QRectF(cx - s * 1.35, cy - s * 1.35, s * 2.7, s * 2.7))

    p.setPen(QPen(QColor(glow_color or color).lighter(120), max(0.8, s * 0.06)))
    p.setBrush(QBrush(color))
    for path in (blade, l_horn, r_horn):
        p.drawPath(path)

    # Tiny inner eye diamond
    eye = QPainterPath()
    eye.moveTo(cx, cy - s * 0.24)
    eye.lineTo(cx + s * 0.09, cy)
    eye.lineTo(cx, cy + s * 0.24)
    eye.lineTo(cx - s * 0.09, cy)
    eye.closeSubpath()
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(qc(PALETTE["TEXT"], 235)))
    p.drawPath(eye)
    p.restore()


def draw_protocol_shield_icon(p: QPainter, rect: QRectF, color: QColor) -> None:
    """Geometric crimson crest shield for the PROTOCOL SUKUNA badge."""
    cx, cy = rect.center().x(), rect.center().y()
    r = min(rect.width(), rect.height()) * 0.44
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    # Outer shield pentagon
    sh = QPainterPath()
    sh.moveTo(cx, cy - r)
    sh.lineTo(cx + r * 0.88, cy - r * 0.45)
    sh.lineTo(cx + r * 0.62, cy + r * 0.55)
    sh.lineTo(cx, cy + r)
    sh.lineTo(cx - r * 0.62, cy + r * 0.55)
    sh.lineTo(cx - r * 0.88, cy - r * 0.45)
    sh.closeSubpath()

    fill = QColor(color)
    fill.setAlpha(45)
    p.setBrush(QBrush(fill))
    p.setPen(QPen(color, 1.5))
    p.drawPath(sh)

    # Mini inner Sukuna emblem
    draw_sukuna_emblem(p, QRectF(cx - r * 0.62, cy - r * 0.62, r * 1.24, r * 1.24),
                       color, color, intensity=0.55)
    p.restore()


def draw_core_reticle_icon(p: QPainter, rect: QRectF, color: QColor, phase: float = 0.0) -> None:
    """Glowing crimson target reticle for the AI CORE ACTIVE badge."""
    cx, cy = rect.center().x(), rect.center().y()
    r = min(rect.width(), rect.height()) * 0.42
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    # Glow
    g = QRadialGradient(cx, cy, r * 1.35)
    gc = QColor(color); gc.setAlpha(95)
    g.setColorAt(0.0, gc)
    g.setColorAt(1.0, QColor(color.red(), color.green(), color.blue(), 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(g))
    p.drawEllipse(QRectF(cx - r * 1.35, cy - r * 1.35, r * 2.7, r * 2.7))

    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(color, 1.8))
    p.drawEllipse(QRectF(cx - r, cy - r, r * 2, r * 2))

    # 4 cardinal ticks rotating slightly
    for i in range(4):
        a = phase + i * (math.pi / 2.0)
        ca, sa = math.cos(a), math.sin(a)
        p.drawLine(QPointF(cx + ca * r * 0.55, cy + sa * r * 0.55),
                   QPointF(cx + ca * r * 1.22, cy + sa * r * 1.22))

    p.setBrush(QBrush(color))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(QPointF(cx, cy), r * 0.28, r * 0.28)
    p.restore()


def draw_lock_icon(p: QPainter, rect: QRectF, color: QColor) -> None:
    """Sharp padlock icon for SEC LOCKED."""
    cx, cy = rect.center().x(), rect.center().y()
    s = min(rect.width(), rect.height()) * 0.40
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    # Shackle
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(color, 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    shackle = QRectF(cx - s * 0.52, cy - s * 0.92, s * 1.04, s * 1.04)
    p.drawArc(shackle, 0, 180 * 16)

    # Body
    body = QRectF(cx - s * 0.78, cy - s * 0.18, s * 1.56, s * 1.18)
    p.setBrush(QBrush(color))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(body, 2.5, 2.5)

    # Keyhole
    p.setBrush(QBrush(qc(PALETTE["PANEL2"], 255)))
    p.drawEllipse(QPointF(cx, cy + s * 0.28), s * 0.16, s * 0.16)
    p.drawRect(QRectF(cx - s * 0.08, cy + s * 0.32, s * 0.16, s * 0.36))
    p.restore()


def draw_cloud_upload_icon(p: QPainter, rect: QRectF, color: QColor, glow: bool = False) -> None:
    """Crimson glowing cloud-upload vector icon matching reference FILE UPLOAD."""
    cx, cy = rect.center().x(), rect.center().y()
    s = min(rect.width(), rect.height()) * 0.44
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    if glow:
        g = QRadialGradient(cx, cy, s * 1.65)
        gc = QColor(color); gc.setAlpha(105)
        g.setColorAt(0.0, gc)
        g.setColorAt(1.0, QColor(color.red(), color.green(), color.blue(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(QRectF(cx - s * 1.65, cy - s * 1.65, s * 3.3, s * 3.3))

    cloud = QPainterPath()
    cloud.moveTo(cx - s * 0.90, cy + s * 0.55)
    cloud.lineTo(cx + s * 0.90, cy + s * 0.55)
    cloud.cubicTo(cx + s * 1.25, cy + s * 0.55, cx + s * 1.32, cy - s * 0.08, cx + s * 0.78, cy - s * 0.14)
    cloud.cubicTo(cx + s * 0.72, cy - s * 0.85, cx - s * 0.18, cy - s * 0.98, cx - s * 0.45, cy - s * 0.38)
    cloud.cubicTo(cx - s * 1.12, cy - s * 0.36, cx - s * 1.28, cy + s * 0.55, cx - s * 0.90, cy + s * 0.55)

    p.setBrush(QBrush(color))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPath(cloud)

    # Up arrow carved out in dark bg
    cut = qc(PALETTE["PANEL2"], 255)
    p.setPen(QPen(cut, max(2.2, s * 0.22), Qt.PenStyle.SolidLine,
                  Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawLine(QPointF(cx, cy + s * 0.34), QPointF(cx, cy - s * 0.26))
    p.drawLine(QPointF(cx - s * 0.32, cy + s * 0.02), QPointF(cx, cy - s * 0.28))
    p.drawLine(QPointF(cx + s * 0.32, cy + s * 0.02), QPointF(cx, cy - s * 0.28))
    p.restore()
