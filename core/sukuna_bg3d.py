"""Real-time procedural 3D Malevolent Shrine background engine.

ZERO static background image — every element is computed from real 3D `(x, y, z)`
coordinates and projected through a perspective camera with smooth mouse-tracked
yaw/pitch parallax and autonomous breathing motion:

  * Deep obsidian-to-crimson atmospheric horizon dome.
  * 3D crimson blood-moon sphere suspended deep in space with glowing corona.
  * 3D infinite perspective shrine floor grid receding to the horizon vanishing
    point, with smoothly scrolling crimson energy lines.
  * Real 3D Japanese Torii gate corridor (pillars, pedestals, nuki beam, curved
    overhanging kasagi top beam) depth-sorted back-to-front gliding in 3D.
  * Floating 3D broken shrine monoliths drifting on left & right depth planes.
  * 3D floating cursed-technique kanji (`両面宿儺領域展開`) suspended at deep z.
  * 3D Z-depth ember particles flying outward toward the viewer.
  * Pure QPainter software rendering — fast, crisp, zero extra dependencies,
    smooth even on low-RAM laptops.
"""
from __future__ import annotations

import math
import random

from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush, QColor, QLinearGradient, QPainter, QPainterPath,
    QPen, QPixmap, QPolygonF, QRadialGradient,
)

from core import sukuna_theme as st

_BG_KANJI = ("両", "面", "宿", "儺", "領", "域", "展", "開")


class Shrine3DBackground:
    """Real-time perspective-projected 3D Malevolent Shrine environment."""

    def __init__(self) -> None:
        rng = random.Random(7709)
        # 3D Torii gate corridor Z positions (cycled smoothly toward viewer)
        self._torii_z = [4.2, 8.2, 12.2, 16.2, 20.2]
        # Left & right floating 3D broken shrine monolith pillars: (x, y, z, w, h, ph)
        self._pillars = [
            (s * rng.uniform(3.2, 6.8), rng.uniform(-1.2, 2.2),
             rng.uniform(5.0, 17.0), rng.uniform(0.32, 0.58),
             rng.uniform(1.6, 3.6), rng.uniform(0.0, math.tau))
            for s in (-1.0, 1.0, -1.0, 1.0, -1.0, 1.0, -1.0, 1.0)
        ]
        # Deep 3D floating kanji sigils: (x, y, z, glyph, phase)
        self._kanji = [
            (-3.8 + (i % 2) * 7.6 + rng.uniform(-0.8, 0.8),
             rng.uniform(-0.2, 2.6),
             rng.uniform(7.5, 16.0),
             _BG_KANJI[i % len(_BG_KANJI)],
             rng.uniform(0.0, math.tau))
            for i in range(8)
        ]
        # 3D Z-depth ember particles flying toward camera: (x, y, z, speed, size, alpha)
        self._embers = [
            [rng.uniform(-5.5, 5.5), rng.uniform(-2.2, 3.4),
             rng.uniform(1.2, 18.0), rng.uniform(1.4, 3.4),
             rng.uniform(0.8, 2.0), rng.uniform(0.30, 0.90)]
            for _ in range(44)
        ]
        # Cached glow sprites
        self._moon_spr: QPixmap | None = None
        self._fog_spr: QPixmap | None = None
        self._ember_spr: QPixmap | None = None

    def _ensure_sprites(self) -> None:
        if self._moon_spr is None:
            pm = QPixmap(260, 260)
            pm.fill(Qt.GlobalColor.transparent)
            mp = QPainter(pm)
            mp.setRenderHint(QPainter.RenderHint.Antialiasing)
            # Outer atmospheric eclipse corona
            g = QRadialGradient(130, 130, 128)
            g.setColorAt(0.00, QColor(255, 62, 92, 250))
            g.setColorAt(0.28, QColor(225, 18, 56, 235))
            g.setColorAt(0.38, QColor(145, 0, 32, 165))
            g.setColorAt(0.68, QColor(78, 0, 18, 56))
            g.setColorAt(1.00, QColor(5, 2, 3, 0))
            mp.setPen(Qt.PenStyle.NoPen)
            mp.setBrush(QBrush(g))
            mp.drawEllipse(QRectF(2, 2, 256, 256))
            # Subtle dark crimson surface craters/clouds on sphere
            mp.setBrush(QBrush(QColor(82, 4, 20, 75)))
            mp.drawEllipse(QRectF(96, 98, 34, 28))
            mp.drawEllipse(QRectF(132, 128, 24, 20))
            mp.drawEllipse(QRectF(110, 144, 18, 12))
            mp.end()
            self._moon_spr = pm

        if self._fog_spr is None:
            fm = QPixmap(240, 110)
            fm.fill(Qt.GlobalColor.transparent)
            fp = QPainter(fm)
            fp.setRenderHint(QPainter.RenderHint.Antialiasing)
            g = QRadialGradient(120, 55, 114)
            g.setColorAt(0.00, QColor(140, 10, 34, 68))
            g.setColorAt(0.55, QColor(42, 4, 14, 48))
            g.setColorAt(1.00, QColor(5, 2, 3, 0))
            fp.setPen(Qt.PenStyle.NoPen)
            fp.setBrush(QBrush(g))
            fp.drawEllipse(QRectF(4, 4, 232, 102))
            fp.end()
            self._fog_spr = fm

        if self._ember_spr is None:
            em = QPixmap(28, 28)
            em.fill(Qt.GlobalColor.transparent)
            ep = QPainter(em)
            ep.setRenderHint(QPainter.RenderHint.Antialiasing)
            g = QRadialGradient(14, 14, 13)
            g.setColorAt(0.00, QColor(255, 210, 220, 245))
            g.setColorAt(0.32, QColor(255, 32, 76, 185))
            g.setColorAt(0.72, QColor(185, 0, 48, 55))
            g.setColorAt(1.00, QColor(185, 0, 48, 0))
            ep.setPen(Qt.PenStyle.NoPen)
            ep.setBrush(QBrush(g))
            ep.drawEllipse(QRectF(1, 1, 26, 26))
            ep.end()
            self._ember_spr = em

    def step(self, dt: float, speed_mul: float = 1.0) -> None:
        dt_c = min(0.08, max(0.0, dt))
        # Gently drift 3D torii corridor forward toward camera
        z_spd = 1.05 * speed_mul
        for i in range(len(self._torii_z)):
            self._torii_z[i] -= z_spd * dt_c
            if self._torii_z[i] < 2.2:
                self._torii_z[i] += 20.0
        # Advance 3D ember tunnel toward camera
        for em in self._embers:
            em[2] -= em[3] * speed_mul * dt_c
            em[1] += 0.16 * speed_mul * dt_c
            if em[2] < 1.1:
                em[2] = 18.0
                em[1] = random.uniform(-2.0, 2.8)
                em[0] = random.uniform(-5.5, 5.5)

    def paint(self, p: QPainter, W: int, H: int, t: float,
              px: float, py: float, amp: float, state: str, muted: bool) -> None:
        """Render the complete procedural 3D Malevolent Shrine scene."""
        self._ensure_sprites()
        s_up = (state or "").upper()
        energy = 0.35 if muted else (
            1.35 if s_up in ("THINKING", "PROCESSING") else (
                1.20 if s_up == "SPEAKING" else (1.05 if s_up == "LISTENING" else 0.85)
            )
        )

        # Real 3D camera parameters (mouse parallax + subtle breathing!)
        cam_x = px * 0.95 + math.sin(t * 0.28) * 0.18
        cam_y = 0.38 - py * 0.42 + math.cos(t * 0.22) * 0.08
        fov   = min(W, H) * 0.92
        cx    = W * 0.50
        cy    = H * 0.54   # slightly below mid so shrine floor recedes powerfully

        def proj(x: float, y: float, z: float) -> tuple[float, float, float] | None:
            if z <= 0.35:
                return None
            sc = fov / z
            return (cx + (x - cam_x) * sc, cy - (y - cam_y) * sc, sc)

        # ── 1. Sky Dome Atmospheric Gradient ────────────────────────────────
        sky = QLinearGradient(0, 0, 0, H)
        sky.setColorAt(0.00, QColor(4, 1, 3))
        sky.setColorAt(0.42, QColor(18, 3, 8))
        sky.setColorAt(0.56, QColor(int(min(110, 56 * energy)), 6, 18))
        sky.setColorAt(0.70, QColor(20, 3, 9))
        sky.setColorAt(1.00, QColor(5, 1, 3))
        p.fillRect(QRectF(0, 0, W, H), sky)

        # Horizon crimson atmospheric glow band
        hz_g = QRadialGradient(cx - cam_x * 48.0, cy, max(W, H) * 0.56)
        hz_g.setColorAt(0.00, QColor(255, 23, 68, int(min(155, (72 + 48 * amp) * energy))))
        hz_g.setColorAt(0.42, QColor(145, 0, 34, int(min(110, 48 * energy))))
        hz_g.setColorAt(1.00, QColor(5, 2, 3, 0))
        p.fillRect(QRectF(0, 0, W, H), hz_g)

        # ── 2. 3D Crimson Blood Moon Sphere (deep space z=22) ───────────────
        if self._moon_spr is not None:
            mp = proj(-2.8, 1.55, 11.5)
            if mp is not None:
                mx, my, msc = mp
                mr = msc * (2.15 + 0.10 * math.sin(t * 0.8) + 0.08 * amp)
                p.save()
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
                p.setOpacity(0.52 if muted else min(1.0, 0.82 * energy))
                p.drawPixmap(QRectF(mx - mr, my - mr, mr * 2, mr * 2).toRect(),
                             self._moon_spr)
                p.restore()

        # ── 3. True 3D Infinite Shrine Floor Grid (y = -1.75) ───────────────
        floor_y = -1.75
        p.save()
        grid_a = 42 if muted else int(min(190, 96 * energy + 48 * amp))
        # Converging longitudinal energy rails along z=1.5..24
        for i in range(-8, 9):
            gx = i * 1.15
            p0 = proj(gx, floor_y, 1.6)
            p1 = proj(gx, floor_y, 24.0)
            if p0 and p1:
                col_f = QColor(255, 23, 68, int(grid_a * (0.85 if abs(i) <= 2 else 0.48)))
                p.setPen(QPen(col_f, 1.3 if abs(i) == 1 else 0.9))
                p.drawLine(QPointF(p0[0], p0[1]), QPointF(p1[0], p1[1]))

        # Scrolling horizontal depth slabs gliding toward viewer
        z_scroll = (t * (0.35 if muted else 1.05 * energy)) % 2.0
        for k in range(12):
            gz = 1.6 + k * 2.0 - z_scroll
            if gz < 1.3:
                continue
            pl = proj(-9.5, floor_y, gz)
            pr = proj( 9.5, floor_y, gz)
            if pl and pr:
                fade = max(0.05, min(1.0, 1.0 - gz / 24.0))
                p.setPen(QPen(QColor(255, 36, 80, int(grid_a * fade)),
                              0.8 + 1.1 * fade))
                p.drawLine(QPointF(pl[0], pl[1]), QPointF(pr[0], pr[1]))
        p.restore()

        # ── 4. Deep 3D Floating Kanji Monolith Glyphs ───────────────────────
        p.save()
        for kx, ky, kz, ch, ph in self._kanji:
            kp = proj(kx, ky + math.sin(t * 0.45 + ph) * 0.14, kz)
            if kp is None:
                continue
            k_x, k_y, k_sc = kp
            fade = max(0.05, min(1.0, 1.0 - (kz - 5.0) / 14.0))
            fs = max(10, int(k_sc * 0.65))
            p.setFont(st.font_jp(fs))
            p.setPen(QPen(QColor(255, 23, 68, int((38 if muted else 78) * fade * energy)), 1))
            p.drawText(QRectF(k_x - fs, k_y - fs, fs * 2, fs * 2),
                       Qt.AlignmentFlag.AlignCenter, ch)
        p.restore()

        # ── 5. 3D Floating Broken Shrine Pillars (depth-sorted) ─────────────
        pillar_list = sorted(self._pillars, key=lambda it: it[2], reverse=True)
        for px_b, py_b, pz_b, pw_b, ph_b, pph in pillar_list:
            bob = math.sin(t * 0.42 + pph) * 0.16
            p_tl = proj(px_b - pw_b * 0.5, py_b + ph_b * 0.5 + bob, pz_b)
            p_br = proj(px_b + pw_b * 0.5, py_b - ph_b * 0.5 + bob, pz_b)
            if not (p_tl and p_br):
                continue
            x0, y0, _ = p_tl
            x1, y1, _ = p_br
            fade = max(0.15, min(1.0, 1.0 - pz_b / 21.0))
            p.setBrush(QBrush(QColor(18, 4, 8, int(235 * fade))))
            p.setPen(QPen(QColor(255, 23, 68, int((55 if muted else 115) * fade * energy)), 1.0))
            p.drawRect(QRectF(x0, y0, x1 - x0, y1 - y0))

        # ── 6. REAL 3D Torii Gate Corridor (back-to-front depth-sorted!) ─────
        for gz in sorted(self._torii_z, reverse=True):
            self._paint_3d_torii(p, proj, gz, floor_y, energy, muted)

        # ── 7. Drifting Volumetric Mist Along Shrine Horizon ────────────────
        if self._fog_spr is not None:
            p.save()
            for i in range(6):
                fx = ((i * 0.21 + t * 0.018 * (1 if i % 2 == 0 else -1)) % 1.4) - 0.2
                fy = 0.56 + (i % 3) * 0.10
                fw_s = W * (0.34 + (i % 2) * 0.14)
                fh_s = H * 0.22
                p.setOpacity((0.28 if muted else 0.45) * (0.7 + 0.3 * math.sin(t + i)))
                p.drawPixmap(QRectF(fx * W - fw_s * 0.5, fy * H - fh_s * 0.5,
                                    fw_s, fh_s).toRect(), self._fog_spr)
            p.restore()

        # ── 8. 3D Z-Depth Ember Particle Tunnel ─────────────────────────────
        if self._ember_spr is not None:
            p.save()
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
            for ex, ey, ez, _sp, esz, ea in self._embers:
                ep = proj(ex, ey, ez)
                if ep is None:
                    continue
                xx, yy, esc = ep
                if xx < -20 or xx > W + 20 or yy < -20 or yy > H + 20:
                    continue
                fade = max(0.0, min(1.0, (1.0 - ez / 19.0) * 1.15))
                sz = max(3.0, min(26.0, esz * esc * 0.095))
                p.setOpacity(min(1.0, ea * fade * (0.35 if muted else energy)))
                p.drawPixmap(QRectF(xx - sz * 0.5, yy - sz * 0.5, sz, sz).toRect(),
                             self._ember_spr)
            p.restore()

    def _paint_3d_torii(self, p: QPainter, proj, gz: float, floor_y: float,
                        energy: float, muted: bool) -> None:
        """Draw a real perspective-projected 3D Japanese Torii gate at depth `gz`."""
        hw = 2.65       # half-width between pillars
        gh = 3.95       # total gate height
        pw = 0.24       # pillar half-thickness
        top_y = floor_y + gh
        nuki_y = top_y - 0.82

        # Perspective fade so far gates dissolve naturally into crimson mist
        fade = max(0.08, min(1.0, 1.0 - (gz - 2.0) / 19.5))
        fill_c = QColor(12 + int(22 * fade), 2, 6, int(238 * fade))
        rim_c  = QColor(255, 23, 68, int((48 if muted else 135) * fade * energy))

        def _quad(x0, y0, x1, y1, z_off: float = 0.0):
            a = proj(x0, y0, gz + z_off)
            b = proj(x1, y0, gz + z_off)
            c = proj(x1, y1, gz + z_off)
            d = proj(x0, y1, gz + z_off)
            if not (a and b and c and d):
                return None
            return QPolygonF([QPointF(a[0], a[1]), QPointF(b[0], b[1]),
                              QPointF(c[0], c[1]), QPointF(d[0], d[1])])

        p.setBrush(QBrush(fill_c))
        p.setPen(QPen(rim_c, max(0.8, 1.6 * fade)))

        # Left & right pillars + stone base pedestals
        for s in (-1.0, 1.0):
            ped = _quad(s * hw - pw * 1.45, floor_y, s * hw + pw * 1.45, floor_y + 0.36)
            pil = _quad(s * hw - pw, floor_y + 0.32, s * hw + pw, top_y - 0.25)
            if pil: p.drawPolygon(pil)
            if ped: p.drawPolygon(ped)

        # Lower tie-beam (`nuki`)
        nuki = _quad(-hw - 0.82, nuki_y - 0.16, hw + 0.82, nuki_y + 0.16, z_off=-0.06)
        if nuki: p.drawPolygon(nuki)

        # Center strut (`gakuzuka`)
        strut = _quad(-0.18, nuki_y + 0.14, 0.18, top_y - 0.24)
        if strut: p.drawPolygon(strut)

        # Curved overhanging top lintel (`kasagi`)
        pts_top = [
            proj(-hw - 1.38, top_y + 0.36, gz - 0.12),
            proj(-hw * 0.4, top_y + 0.12, gz - 0.12),
            proj( hw * 0.4, top_y + 0.12, gz - 0.12),
            proj( hw + 1.38, top_y + 0.36, gz - 0.12),
            proj( hw + 1.22, top_y - 0.18, gz - 0.12),
            proj( hw * 0.4, top_y - 0.28, gz - 0.12),
            proj(-hw * 0.4, top_y - 0.28, gz - 0.12),
            proj(-hw - 1.22, top_y - 0.18, gz - 0.12),
        ]
        if all(pts_top):
            p.drawPolygon(QPolygonF([QPointF(pt[0], pt[1]) for pt in pts_top]))
