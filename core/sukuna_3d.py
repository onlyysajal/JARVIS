"""True 3D Ryomen Sukuna anime character with real-time speaking lip-sync.

Built directly on top of the existing `HoloAvatar` / MediaPipe 3D canonical
head mesh (468 face vertices + cranium + neck + real jaw & lip-spread rig), so
it requires ZERO extra dependencies, ZERO OpenGL, and runs smoothly in software
QPainter even on low-RAM laptops.

Visual design:
  * Smooth 3D vertex-normal anime-crimson lighting (no blocky flat facets).
  * Sculpted 3D swept-back pink-crimson Sukuna hair cap + ~58 jagged layered
    hair spikes framing the crown, temples, and nape — properly depth-sorted
    so every spike turns and foreshortens naturally in 3D space.
  * Razor-sharp black cursed markings anchored directly to 3D face landmarks:
    forehead horn emblem, slim bridge-of-nose band, double cheek slashes, and
    twin chin/jaw stripes that physically drop as the jaw opens to speak.
  * Sharp glowing crimson anime eyes + secondary under-eye cursed eyes with
    natural blinking, gaze tracking, and smooth state-reactive illumination.
  * Expressive articulated 3D speaking mouth (dark cavity, bright upper teeth,
    crimson tongue, clean lip outline, idle smirk) synchronized word-for-word
    to real `push_visemes()` audio output — NEVER obscured by the collar.
  * Low-cut sculpted Jujutsu dark robe collar sitting cleanly beneath the chin
    with crimson rim lighting so jaw & mouth movement stay 100% visible.
"""
from __future__ import annotations

import math
import random

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush, QColor, QLinearGradient, QPainter, QPainterPath,
    QPen, QPolygonF, QRadialGradient,
)

from core.avatar import HoloAvatar
from core.avatar_mesh import JAW_MAX, JAW_PIVOT

_CAM_D = 4.65
_LUT_N = 128

# Strong, unmistakable jaw swing so spoken words & closures read clearly in 3D
_JAW_MUL = 2.85
_BROW_LIFT_S = 0.12

# Dramatic anime-crimson skin lighting ramp (matches reference screenshot!)
_SKIN_STOPS = (
    (0.00, (24,  4,  9)),     # deep shadow
    (0.25, (92, 16, 36)),     # cool crimson shadow
    (0.50, (158, 36, 62)),    # mid crimson-rose skin
    (0.76, (214, 70, 96)),    # lit anime skin
    (1.00, (252, 126, 146)),  # sharp rim highlight
)


def _sample_ramp(stops, t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        if t <= t1:
            u = (t - t0) / max(1e-6, t1 - t0)
            return (
                int(c0[0] + (c1[0] - c0[0]) * u),
                int(c0[1] + (c1[1] - c0[1]) * u),
                int(c0[2] + (c1[2] - c0[2]) * u),
            )
    return stops[-1][1]


def _build_sukuna_hair_spikes() -> list[dict]:
    """Generate ~58 sculpted 3D swept-back spiky pink-crimson anime hair blades
    anchored low around the hairline/temples so there is NO bald dome."""
    rng = random.Random(9103)
    spikes: list[dict] = []

    def _add_spike(bx: float, by: float, bz: float,
                   dx: float, dy: float, dz: float,
                   length: float, width: float, shade: float,
                   layer: str = "back"):
        d = np.array([dx, dy, dz], dtype=np.float64)
        d /= max(1e-6, np.linalg.norm(d))
        tip = np.array([bx, by, bz], dtype=np.float64) + d * length
        up_ref = np.array([0.0, 0.22, 1.0], dtype=np.float64)
        perp = np.cross(d, up_ref)
        pn = np.linalg.norm(perp)
        if pn < 1e-4:
            perp = np.array([1.0, 0.0, 0.0])
        else:
            perp /= pn
        base = np.array([bx, by, bz], dtype=np.float64)
        b0 = base - perp * width
        b1 = base + perp * width
        mid_l = base * 0.45 + tip * 0.55 - perp * (width * 0.52)
        mid_r = base * 0.45 + tip * 0.55 + perp * (width * 0.52)
        spikes.append({
            "pts": np.array([b0, mid_l, tip, mid_r, b1], dtype=np.float32),
            "center": ((b0 + b1 + tip) / 3.0).astype(np.float32),
            "shade": float(shade),
            "layer": layer,
        })

    # 1. Outer dramatic crown fan (starts slightly lower & fans wider!)
    _add_spike(0.0, 0.44, 0.16, 0.0, 0.98, -0.22, 0.86, 0.19, 0.92, "back")
    for k, (ang_deg, length, w, sh) in enumerate((
        (12, 0.88, 0.20, 0.98),
        (24, 0.92, 0.21, 0.94),
        (36, 0.90, 0.20, 0.86),
        (48, 0.86, 0.19, 0.78),
        (60, 0.80, 0.18, 0.70),
        (72, 0.72, 0.17, 0.62),
        (85, 0.62, 0.15, 0.54),
    )):
        a = math.radians(ang_deg)
        for s in (-1.0, 1.0):
            bx = s * math.sin(a) * 0.62
            by = 0.36 + math.cos(a) * 0.18 - k * 0.045
            bz = 0.12 - k * 0.06
            dx = s * (math.sin(a) * 1.18 + rng.uniform(-0.03, 0.03))
            dy = math.cos(a) * 0.94 + rng.uniform(0.02, 0.08)
            dz = -0.26 - k * 0.04
            _add_spike(bx, by, bz, dx, dy, dz,
                       length + rng.uniform(-0.03, 0.04), w, sh, "back")

    # 2. Thick inner swept-back manga volume spikes
    for k, (ang_deg, length, w, sh) in enumerate((
        (6,  0.76, 0.18, 1.00),
        (19, 0.80, 0.19, 0.98),
        (32, 0.78, 0.18, 0.92),
        (46, 0.72, 0.17, 0.84),
        (60, 0.64, 0.15, 0.74),
    )):
        a = math.radians(ang_deg)
        for s in (-1.0, 1.0):
            bx = s * math.sin(a) * 0.54
            by = 0.44 + math.cos(a) * 0.14 - k * 0.035
            bz = 0.28 - k * 0.04
            dx = s * math.sin(a) * 1.06
            dy = math.cos(a) * 1.00 + 0.06
            dz = -0.15 - k * 0.04
            _add_spike(bx, by, bz, dx, dy, dz, length, w, sh, "back")

    # 3. Side ear/temple flares & low jawline sideburns (frames cheeks like reference!)
    for s in (-1.0, 1.0):
        _add_spike(s * 0.62, 0.22, -0.02, s * 1.04, 0.28, -0.28, 0.54, 0.14, 0.62, "back")
        _add_spike(s * 0.66, 0.08, -0.08, s * 1.04, -0.02, -0.32, 0.46, 0.13, 0.50, "back")
        _add_spike(s * 0.64, -0.08, -0.16, s * 0.90, -0.32, -0.34, 0.40, 0.12, 0.36, "back")
        # Front temple locks framing forehead hairline sharply (NO egg dome!)
        _add_spike(s * 0.48, 0.46, 0.34, s * 0.86, 0.64, -0.08, 0.54, 0.14, 0.90, "front")
        _add_spike(s * 0.58, 0.30, 0.22, s * 0.94, 0.32, -0.14, 0.44, 0.12, 0.78, "front")
        _add_spike(s * 0.62, 0.12, 0.14, s * 0.82, 0.06, -0.18, 0.32, 0.10, 0.62, "front")

    # 4. Swept-up forehead fringe peaks sitting cleanly ABOVE forehead markings
    for bx, dx, length, sh in (
        (-0.36, -0.58, 0.48, 0.92),
        (-0.20, -0.32, 0.52, 0.97),
        (-0.04, -0.08, 0.50, 1.00),
        ( 0.12,  0.16, 0.52, 0.98),
        ( 0.28,  0.42, 0.50, 0.93),
        ( 0.42,  0.66, 0.46, 0.88),
    ):
        _add_spike(bx, 0.49, 0.39, dx, 0.86, -0.18, length, 0.14, sh, "front")

    # 5. Back skull silhouette spikes (visible when turning left/right!)
    for k in range(7):
        ang = math.radians(-68 + k * 22.5)
        bx = math.sin(ang) * 0.56
        by = 0.22 + math.cos(ang) * 0.22
        bz = -0.42
        _add_spike(bx, by, bz, math.sin(ang) * 0.85, 0.36, -0.78, 0.54, 0.17, 0.44, "back")

    return spikes


def _build_hair_cap() -> np.ndarray:
    """Rounded dark-crimson hair base covering the upper forehead/crown dome."""
    pts = [
        [-0.68, 0.16,  0.04],
        [-0.64, 0.38,  0.22],
        [-0.46, 0.54,  0.34],
        [-0.22, 0.59,  0.41],
        [ 0.00, 0.58,  0.42],
        [ 0.22, 0.59,  0.41],
        [ 0.46, 0.54,  0.34],
        [ 0.64, 0.38,  0.22],
        [ 0.68, 0.16,  0.04],
        [ 0.58, 0.68, -0.02],
        [ 0.28, 0.84,  0.02],
        [ 0.00, 0.88,  0.02],
        [-0.28, 0.84,  0.02],
        [-0.58, 0.68, -0.02],
    ]
    return np.array(pts, dtype=np.float32)


def _build_low_robe_shoulders() -> list[tuple[np.ndarray, float]]:
    """Low-cut dark Jujutsu high-collar robe/shoulders sitting CLEARLY BELOW
    Sukuna's chin (y <= -1.04) so his speaking mouth & chin marks are NEVER blocked!"""
    polys: list[tuple[np.ndarray, float]] = []
    # Back inner collar curve (sits behind the neck!)
    back_l = np.array([
        [-0.86, -0.94, -0.14],
        [-0.02, -0.88, -0.52],
        [-0.02, -1.48, -0.60],
        [-1.08, -1.48, -0.22],
    ], dtype=np.float32)
    back_r = np.array([
        [ 0.86, -0.94, -0.14],
        [ 0.02, -0.88, -0.52],
        [ 0.02, -1.48, -0.60],
        [ 1.08, -1.48, -0.22],
    ], dtype=np.float32)
    # Shoulder outer cape folds (wide menacing anime silhouette!)
    sh_l = np.array([
        [-0.64, -1.02, -0.08],
        [-1.56, -1.36, -0.16],
        [-1.78, -1.78, -0.08],
        [-0.78, -1.78,  0.14],
    ], dtype=np.float32)
    sh_r = np.array([
        [ 0.64, -1.02, -0.08],
        [ 1.56, -1.36, -0.16],
        [ 1.78, -1.78, -0.08],
        [ 0.78, -1.78,  0.14],
    ], dtype=np.float32)
    # Front low V-lapels BELOW the chin (y = -1.16 at center, leaves jaw 100% exposed!)
    lapel_l = np.array([
        [-0.72, -1.02,  0.08],
        [ 0.04, -1.24,  0.34],
        [ 0.22, -1.78,  0.42],
        [-1.18, -1.78,  0.14],
    ], dtype=np.float32)
    lapel_r = np.array([
        [ 0.72, -1.02,  0.08],
        [-0.04, -1.24,  0.34],
        [-0.22, -1.78,  0.42],
        [ 1.18, -1.78,  0.14],
    ], dtype=np.float32)
    polys.extend([
        (back_l,  0.10),
        (back_r,  0.08),
        (sh_l,    0.20),
        (sh_r,    0.16),
        (lapel_r, 0.14),
        (lapel_l, 0.24),
    ])
    return polys


class Sukuna3DAvatar(HoloAvatar):
    """Real-time 3D Ryomen Sukuna anime head with clear speaking mouth."""

    shaded = True

    def __init__(self) -> None:
        super().__init__()
        self._hair = _build_sukuna_hair_spikes()
        self._hair_cap = _build_hair_cap()
        self._collar = _build_low_robe_shoulders()
        self._skin_lut: list[QBrush] | None = None
        self._eye_glow_dyn = 0.45
        self._eye_rgb_dyn = (255, 23, 68)
        self._err_flash = 0.0
        self._state_cur = "STANDBY"
        self._muted_cur = False
        self._speaking_cur = False
        self._amp_cur = 0.0
        self._base_pitch = 0.04
        self.SPAN = 2.45

    def set_reactive_params(self, eye_glow: float, eye_rgb: tuple[int, int, int],
                            err_flash: float, state: str, muted: bool,
                            speaking: bool, amp: float) -> None:
        self._eye_glow_dyn = float(eye_glow)
        self._eye_rgb_dyn = eye_rgb
        self._err_flash = float(err_flash)
        self._state_cur = (state or "").upper()
        self._muted_cur = bool(muted)
        self._speaking_cur = bool(speaking)
        self._amp_cur = float(amp)

    def _ensure_skin_lut(self) -> list[QBrush]:
        if self._skin_lut is None:
            self._skin_lut = []
            for i in range(_LUT_N):
                t = (i + 0.5) / _LUT_N
                # Smooth S-curve anime shading (silky face contours, zero harsh banding)
                t_s = t * t * (3.0 - 2.0 * t)
                r, g, b = _sample_ramp(_SKIN_STOPS, t_s)
                self._skin_lut.append(QBrush(QColor(r, g, b)))
        return self._skin_lut

    def _pose(self):
        v = self._v
        np.copyto(v, self._v0)

        if abs(self._brow) > 0.004:
            v[:, 1] += self._brow_w * (self._brow * _BROW_LIFT_S)

        if abs(self._wide) > 0.01 and self._mouth > 0.0:
            k = self._lips_w * (self._wide * self._mouth)
            v[:, 0] += k * (v[:, 0] - self._lip_c[0]) * 0.78
            v[:, 1] += k * (v[:, 1] - self._lip_c[1]) * 0.36
            v[:, 2] -= k * 0.065

        # Boosted jaw drop so Sukuna's speaking mouth & chin marks move clearly!
        if self._mouth > 0.004:
            px, py, pz = JAW_PIVOT
            ang = self._jaw * (self._mouth * JAW_MAX * _JAW_MUL)
            ca, sa = np.cos(ang), np.sin(ang)
            dy = v[:, 1] - py
            dz = v[:, 2] - pz
            v[:, 1] = py + dy * ca - dz * sa
            v[:, 2] = pz + dy * sa + dz * ca

        pitch = self._pitch + self._base_pitch
        cy, sy = math.cos(self._yaw), math.sin(self._yaw)
        cp, sp = math.cos(pitch), math.sin(pitch)
        m = np.array([
            [cy, 0.0, sy],
            [sp * sy, cp, -sp * cy],
            [-cp * sy, sp, cp * cy],
        ], dtype=np.float32)

        return v @ m.T, self._n0 @ m.T, m

    def _project(self, pts: np.ndarray, cx: float, cy: float, r: float):
        w = _CAM_D - pts[:, 2]
        np.maximum(w, 0.35, out=w)
        k = (_CAM_D / w) * r
        return cx + pts[:, 0] * k, cy - pts[:, 1] * k

    def _lm_poly(self, xs, ys, indices) -> QPolygonF:
        return QPolygonF([QPointF(float(xs[i]), float(ys[i])) for i in indices])

    def _off_pt(self, verts: np.ndarray, rot: np.ndarray, cx: float, cy: float, r: float,
                idx: int, dx: float = 0.0, dy: float = 0.0, dz: float = 0.015) -> QPointF:
        local_off = np.array([dx, dy, dz], dtype=np.float32)
        pt = verts[idx] + local_off @ rot.T
        w = max(0.35, _CAM_D - float(pt[2]))
        k = (_CAM_D / w) * r
        return QPointF(cx + float(pt[0]) * k, cy - float(pt[1]) * k)

    def paint(self, p: QPainter, cx: float, cy: float, r: float,
              primary: QColor, accent: QColor, bg: QColor | None = None) -> None:
        if bg is None:
            bg = QColor(5, 2, 3)

        verts, norms, rot = self._pose()
        xs, ys = self._project(verts, cx, cy, r)

        # Gentle torso follow matrix for shoulders & low collar
        yaw_c = self._yaw * 0.28
        cy_c, sy_c = math.cos(yaw_c), math.sin(yaw_c)
        cp_c, sp_c = math.cos(self._pitch * 0.14), math.sin(self._pitch * 0.14)
        m_c = np.array([
            [cy_c, 0.0, sy_c],
            [sp_c * sy_c, cp_c, -sp_c * cy_c],
            [-cp_c * sy_c, sp_c, cp_c * cy_c],
        ], dtype=np.float32)

        # 1. Soft crimson cursed-energy rim aura behind Sukuna
        aura_r = r * 2.05
        ag = QRadialGradient(cx, cy - r * 0.08, aura_r)
        a_boost = 0.50 if self._muted_cur else (1.0 + 0.45 * self._amp_cur)
        ag.setColorAt(0.00, QColor(255, 23, 68, int(min(130, 58 * a_boost))))
        ag.setColorAt(0.45, QColor(145, 0, 38, int(min(85, 32 * a_boost))))
        ag.setColorAt(1.00, QColor(5, 2, 3, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(ag))
        p.drawEllipse(QRectF(cx - aura_r, cy - r * 0.08 - aura_r, aura_r * 2, aura_r * 2))

        # 2. Back hair spikes (3D depth-sorted behind the head)
        self._paint_hair_layer(p, rot, cx, cy, r, "back")

        # 3. Back robe collar (drawn BEHIND the neck/jaw!)
        self._paint_robe_slice(p, m_c, cx, cy, r, self._collar[:2])

        # 4. Smooth anime-crimson 3D head mesh (vertex-normal lit!)
        self._paint_anime_surface(p, xs, ys, norms, verts)

        # 5. Subtle crisp jawline & nose contours
        self._paint_anime_contours(p, xs, ys)

        # 6. Hair cap / crown base overlapping top forehead edge (eliminates egg look!)
        self._paint_hair_cap(p, rot, cx, cy, r)

        # 7. Authentic slim razor-sharp 3D Sukuna cursed markings
        self._paint_sukuna_markings(p, verts, rot, xs, ys, cx, cy, r)

        # 8. Sharp glowing crimson anime eyes + secondary under-eye eyes
        self._paint_sukuna_eyes(p, verts, rot, xs, ys, cx, cy, r)

        # 9. Expressive articulated 3D speaking mouth (100% unobstructed!)
        self._paint_sukuna_mouth(p, xs, ys, r)

        # 10. Front swept-up hair spikes framing upper forehead & temples
        self._paint_hair_layer(p, rot, cx, cy, r, "front")

        # 11. Low-cut front Jujutsu shoulders & V-lapel (ALWAYS BELOW chin!)
        self._paint_robe_slice(p, m_c, cx, cy, r, self._collar[2:])

    def _paint_hair_cap(self, p: QPainter, rot: np.ndarray,
                        cx: float, cy: float, r: float) -> None:
        pts3 = self._hair_cap @ rot.T
        hx, hy = self._project(pts3, cx, cy, r)
        poly = QPolygonF([QPointF(float(a), float(b)) for a, b in zip(hx, hy)])
        br = poly.boundingRect()
        g = QLinearGradient(br.center().x(), br.top(), br.center().x(), br.bottom())
        dim = 0.55 if self._muted_cur else 1.0
        g.setColorAt(0.0, QColor(int(215 * dim), int(58 * dim), int(92 * dim)))
        g.setColorAt(0.6, QColor(int(128 * dim), int(20 * dim), int(48 * dim)))
        g.setColorAt(1.0, QColor(int(48 * dim), int(6 * dim), int(16 * dim)))
        p.setBrush(QBrush(g))
        p.setPen(QPen(QColor(16, 2, 6, 220), 1.4))
        p.drawPolygon(poly)

    def _paint_hair_layer(self, p: QPainter, rot: np.ndarray,
                          cx: float, cy: float, r: float, layer: str) -> None:
        items = []
        for sp in self._hair:
            if sp["layer"] != layer:
                continue
            pts3 = sp["pts"] @ rot.T
            ctr3 = sp["center"] @ rot.T
            items.append((float(ctr3[2]), pts3, sp["shade"]))
        items.sort(key=lambda x: x[0])

        dim = 0.55 if self._muted_cur else (0.94 + 0.12 * self._amp_cur)
        for _z, pts3, sh in items:
            hx, hy = self._project(pts3, cx, cy, r)
            poly = QPolygonF([QPointF(float(px), float(py)) for px, py in zip(hx, hy)])
            p_base = QPointF((float(hx[0]) + float(hx[4])) * 0.5,
                             (float(hy[0]) + float(hy[4])) * 0.5)
            p_tip = QPointF(float(hx[2]), float(hy[2]))
            g = QLinearGradient(p_base, p_tip)
            c_root = QColor(int(44 * sh * dim), int(5 * sh * dim), int(16 * sh * dim))
            c_mid  = QColor(int(min(255, 198 * sh * dim)),
                            int(min(255, 38 * sh * dim)),
                            int(min(255, 78 * sh * dim)))
            c_tip  = QColor(int(min(255, 255 * sh * dim)),
                            int(min(255, 114 * sh * dim)),
                            int(min(255, 144 * sh * dim)))
            g.setColorAt(0.0, c_root)
            g.setColorAt(0.42, c_mid)
            g.setColorAt(1.0, c_tip)
            p.setBrush(QBrush(g))
            p.setPen(QPen(QColor(16, 2, 6, 235), max(1.0, r * 0.011)))
            p.drawPolygon(poly)
            if sh > 0.72 and not self._muted_cur:
                p.setPen(QPen(QColor(255, 178, 196, int(105 * sh)), max(0.8, r * 0.006)))
                p.drawLine(QPointF(float(hx[1]), float(hy[1])), p_tip)

    def _paint_anime_surface(self, p: QPainter, xs, ys, norms, verts) -> None:
        a, b, c = self._fa, self._fb, self._fc
        # Blend smooth vertex normals (72%) with flat facet normals (28%) so
        # cheeks/forehead look silky smooth while the nose keeps crisp sculpture!
        fn = np.cross(verts[b] - verts[a], verts[c] - verts[a])
        fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-9)
        vn = (norms[a] + norms[b] + norms[c]) / 3.0
        vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-9)
        fn *= np.sign((fn * vn).sum(1))[:, None]
        sn = vn * 0.74 + fn * 0.26
        sn /= np.maximum(np.linalg.norm(sn, axis=1, keepdims=True), 1e-9)

        nz = fn[:, 2]
        area = np.abs((xs[b] - xs[a]) * (ys[c] - ys[a])
                      - (xs[c] - xs[a]) * (ys[b] - ys[a]))
        vis = np.flatnonzero((nz > 0.005) & (area > 1.8))
        if vis.size == 0:
            return
        sn = sn[vis]
        snz = sn[:, 2]

        ax, ay = xs[a][vis], ys[a][vis]
        bx, by = xs[b][vis], ys[b][vis]
        cxx, cyy = xs[c][vis], ys[c][vis]

        # Dramatic anime left-side crimson key light + rim edge highlight
        fres = np.clip(1.0 - np.abs(snz), 0.0, 1.5) ** 1.75
        lam = np.clip(sn[:, 0] * -0.58 + sn[:, 1] * 0.28 + snz * 0.56, 0.0, 1.0)
        bright = 0.24 + 0.26 * fres + 0.62 * (lam ** 1.05)
        bright *= (self._fade[a][vis] + self._fade[b][vis] + self._fade[c][vis]) / 3.0
        bright *= (0.72 if self._muted_cur else (0.98 + 0.12 * self._amp_cur))

        idx = np.clip((bright * _LUT_N).astype(np.int32), 0, _LUT_N - 1)
        fz = (verts[a, 2][vis] + verts[b, 2][vis] + verts[c, 2][vis]) * (1.0 / 3.0)
        order = np.argsort(self._fgroup[vis] * 1000.0 + fz, kind="stable")
        tris = np.stack([ax, ay, bx, by, cxx, cyy], axis=1)[order].tolist()
        shade = idx[order].tolist()
        lut = self._ensure_skin_lut()

        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.setPen(Qt.PenStyle.NoPen)
        for q, sh in zip(tris, shade):
            p.setBrush(lut[sh])
            p.drawPolygon(QPolygonF([
                QPointF(q[0], q[1]), QPointF(q[2], q[3]), QPointF(q[4], q[5])
            ]))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    def _paint_anime_contours(self, p: QPainter, xs, ys) -> None:
        p.setBrush(Qt.BrushStyle.NoBrush)
        jaw_idx = [234, 93, 132, 58, 172, 136, 150, 149, 176, 148,
                   152, 377, 400, 378, 379, 365, 397, 288, 361, 323, 454]
        p.setPen(QPen(QColor(16, 2, 6, 235), 2.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawPolyline(self._lm_poly(xs, ys, jaw_idx))

        # Crisp minimal nose tip shadow & bridge edge
        p.setPen(QPen(QColor(26, 3, 9, 175), 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawPolyline(self._lm_poly(xs, ys, [168, 6, 197, 4]))
        p.drawPolyline(self._lm_poly(xs, ys, [48, 64, 2]))
        p.drawPolyline(self._lm_poly(xs, ys, [278, 294, 2]))

    def _paint_sukuna_markings(self, p: QPainter, verts: np.ndarray, rot: np.ndarray,
                               xs, ys, cx: float, cy: float, r: float) -> None:
        face_vis = max(0.0, math.cos(self._yaw) * math.cos(self._pitch))
        if face_vis < 0.15:
            return
        ink = QColor(10, 1, 4, int(248 * min(1.0, face_vis * 1.4)))
        p.setBrush(QBrush(ink))
        p.setPen(Qt.PenStyle.NoPen)

        def _P(idx: int, dx: float = 0.0, dy: float = 0.0, dz: float = 0.016) -> QPointF:
            return self._off_pt(verts, rot, cx, cy, r, idx, dx, dy, dz)

        # 1. Forehead center sharp diamond blade (slim & regal)
        p.drawPolygon(QPolygonF([
            _P(151,  0.00,  0.09, 0.02),
            _P(151,  0.036, -0.02, 0.02),
            _P(151,  0.00, -0.13, 0.02),
            _P(151, -0.036, -0.02, 0.02),
        ]))

        # 2. Forehead twin curved devil-horn marks
        for s in (-1.0, 1.0):
            p.drawPolygon(QPolygonF([
                _P(151, s * 0.07, -0.12, 0.02),
                _P(151, s * 0.19, -0.05, 0.01),
                _P(151, s * 0.24,  0.09, -0.01),
                _P(151, s * 0.18,  0.10, -0.01),
                _P(151, s * 0.14, -0.01, 0.01),
                _P(151, s * 0.05, -0.09, 0.02),
            ]))

        # 3. Slim razor-sharp bridge-of-nose curved band (matches reference!)
        p.drawPolygon(QPolygonF([
            _P(168, -0.06, -0.03, 0.025),
            _P(168,  0.06, -0.03, 0.025),
            _P(6,    0.20, -0.09, 0.01),
            _P(6,    0.17, -0.13, 0.01),
            _P(6,    0.00, -0.05, 0.03),
            _P(6,   -0.17, -0.13, 0.01),
            _P(6,   -0.20, -0.09, 0.01),
        ]))

        # 4. Sleek jagged cheek stripes sweeping diagonally outward
        for s, u_idx in ((-1.0, 117), (1.0, 346)):
            p.drawPolygon(QPolygonF([
                _P(u_idx, -s * 0.04,  0.02, 0.02),
                _P(u_idx,  s * 0.13, -0.07, -0.02),
                _P(u_idx,  s * 0.09, -0.11, -0.01),
                _P(u_idx, -s * 0.06, -0.01, 0.02),
            ]))
            p.drawPolygon(QPolygonF([
                _P(u_idx,  s * 0.00, -0.08, 0.01),
                _P(u_idx,  s * 0.16, -0.24, -0.02),
                _P(u_idx,  s * 0.12, -0.27, -0.01),
                _P(u_idx, -s * 0.03, -0.12, 0.01),
            ]))

        # 5. Twin chin & jaw vertical cursed bands (100% VISIBLE & DROP WITH SPEECH!)
        for s, c_idx in ((-1.0, 149), (1.0, 378)):
            p.drawPolygon(QPolygonF([
                _P(c_idx, s * 0.03,  0.19, 0.02),
                _P(c_idx, s * 0.07,  0.18, 0.02),
                _P(c_idx, s * 0.02, -0.01, 0.02),
                _P(c_idx, -s * 0.02, 0.00, 0.02),
            ]))
            p.drawPolygon(QPolygonF([
                _P(152, s * 0.09,  0.22, 0.02),
                _P(152, s * 0.13,  0.21, 0.02),
                _P(152, s * 0.07,  0.03, 0.02),
                _P(152, s * 0.04,  0.04, 0.02),
            ]))
            j_idx = 172 if s < 0 else 397
            p.drawPolygon(QPolygonF([
                _P(j_idx,  s * 0.02,  0.24, 0.00),
                _P(j_idx,  s * 0.10,  0.07, -0.02),
                _P(j_idx,  s * 0.05,  0.04, -0.01),
                _P(j_idx, -s * 0.02,  0.21, 0.01),
            ]))

    def _paint_sukuna_eyes(self, p: QPainter, verts: np.ndarray, rot: np.ndarray,
                           xs, ys, cx: float, cy: float, r: float) -> None:
        face = max(0.0, math.cos(self._yaw) * math.cos(self._pitch)) ** 1.3
        if face < 0.04:
            return
        vis = max(0.04, (1.0 - self._blink) * (0.62 + 0.38 * self._lids))
        er, eg, eb = self._eye_rgb_dyn
        glow_int = self._eye_glow_dyn

        for key, side in (("eye_l", -1.0), ("eye_r", 1.0)):
            idx = self._lm[key]
            ex, ey = xs[idx], ys[idx]
            mid_y = float(ey.mean())
            # Slightly widen eye height for unmistakable sharp anime gaze
            ey = mid_y + (ey - mid_y) * (1.28 * vis)
            poly = QPolygonF([QPointF(float(a), float(b)) for a, b in zip(ex, ey)])
            br = poly.boundingRect()

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor(24, 4, 9)))
            p.drawPolygon(poly)

            if vis > 0.25:
                gx = br.center().x() + self._gaze[0] * br.width() * 0.15
                gy = br.center().y() + self._gaze[1] * br.height() * 0.16
                cpt = QPointF(gx, gy)
                irad = min(br.height() * 0.64, br.width() * 0.26)

                p.save()
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
                grad = QRadialGradient(cpt, irad * 3.0)
                grad.setColorAt(0.0, QColor(er, eg, eb, int(min(225, 130 * glow_int * face))))
                grad.setColorAt(0.4, QColor(er, eg, eb, int(min(130, 50 * glow_int * face))))
                grad.setColorAt(1.0, QColor(er, eg, eb, 0))
                p.setBrush(QBrush(grad))
                p.drawEllipse(cpt, irad * 3.0, irad * 2.0)
                p.restore()

                p.setPen(QPen(QColor(12, 1, 4), 1.1))
                p.setBrush(QBrush(QColor(er, eg, eb, int(252 * face))))
                p.drawEllipse(cpt, irad, irad * min(1.0, vis * 1.12))

                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(QColor(8, 1, 3, int(250 * face))))
                p.drawEllipse(cpt, irad * 0.38, irad * 0.38 * min(1.0, vis * 1.12))

                p.setBrush(QBrush(QColor(255, 236, 240, int(240 * face))))
                p.drawEllipse(QPointF(gx - irad * 0.30, gy - irad * 0.26),
                              max(1.3, irad * 0.22), max(1.3, irad * 0.20))

            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(10, 1, 4), max(2.6, r * 0.025),
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPolygon(poly)
            outer_x = br.left() if side < 0 else br.right()
            p.drawLine(QPointF(outer_x, br.center().y() - 1),
                       QPointF(outer_x + side * r * 0.075, br.center().y() - r * 0.032))

            if self._state_cur in ("THINKING", "PROCESSING") and not self._muted_cur:
                p.save()
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
                for k in range(3):
                    ang = self._t * 4.2 + k * (math.tau / 3.0) + (0.0 if side < 0 else 1.4)
                    sr = r * (0.10 + 0.015 * math.sin(self._t * 6.0 + k))
                    sx_e = br.center().x() + math.cos(ang) * sr
                    sy_e = br.center().y() + math.sin(ang) * sr * 0.50
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(QColor(255, 198, 210, 190)))
                    p.drawEllipse(QPointF(sx_e, sy_e), 1.9, 1.9)
                p.restore()

        # Fierce slanted anime eyebrows
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(14, 2, 5, 248), max(2.8, r * 0.028),
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for key in ("brow_l", "brow_r"):
            p.drawPolyline(self._lm_poly(xs, ys, self._lm[key]))

        # Twin secondary cursed under-eye eyes
        for u_idx in (117, 346):
            cp = self._off_pt(verts, rot, cx, cy, r, u_idx, 0.0, -0.02, 0.02)
            rw = r * 0.056
            rh = r * 0.021 * vis
            p.setPen(QPen(QColor(10, 1, 4), 1.5))
            p.setBrush(QBrush(QColor(22, 4, 9)))
            p.drawEllipse(cp, rw, max(1.0, rh))
            if vis > 0.35:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(QColor(er, eg, eb, int(min(225, 180 * glow_int)))))
                p.drawEllipse(cp, max(1.5, rh * 0.95), max(1.3, rh * 0.80))

    def _paint_sukuna_mouth(self, p: QPainter, xs, ys, r: float) -> None:
        """Crystal-clear, unmistakable 3D speaking mouth driven by real visemes."""
        face = max(0.0, math.cos(self._yaw) * math.cos(self._pitch))
        if face < 0.12:
            return

        inner = self._lm_poly(xs, ys, self._lm["lips_in"])
        outer = self._lm_poly(xs, ys, self._lm["lips_out"])
        br_in = inner.boundingRect()
        open_h = br_in.height()

        if self._mouth > 0.025 and open_h > 2.0:
            # 1. Deep burgundy-black mouth cavity
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor(22, 2, 7)))
            p.drawPolygon(inner)

            # 2. Tongue + crisp upper teeth clipped tightly inside cavity
            p.save()
            clip = QPainterPath()
            clip.addPolygon(inner)
            p.setClipPath(clip)

            tongue_h = open_h * 0.38
            tongue_r = QRectF(
                br_in.left() + br_in.width() * 0.16,
                br_in.bottom() - tongue_h * 0.82,
                br_in.width() * 0.68,
                tongue_h,
            )
            p.setBrush(QBrush(QColor(168, 30, 56, int(230 * min(1.0, self._mouth * 1.3)))))
            p.drawEllipse(tongue_r)

            ux, uy = xs[self._lip_up], ys[self._lip_up]
            th = max(2.5, open_h * 0.30)
            tpts = [QPointF(float(x), float(y) - 0.5) for x, y in zip(ux, uy)]
            tpts += [QPointF(float(x), float(y) + th) for x, y in zip(ux[::-1], uy[::-1])]
            p.setBrush(QBrush(QColor(246, 234, 238, int(242 * min(1.0, self._mouth * 1.4)))))
            p.drawPolygon(QPolygonF(tpts))
            p.restore()

            # 3. Sharp anime lip border
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(12, 1, 4, 242), max(2.0, r * 0.018),
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPolygon(inner)
            p.setPen(QPen(QColor(112, 18, 38, 130), 1.0))
            p.drawPolygon(outer)
        else:
            # Signature calm intimidating Sukuna closed smirk at rest
            ml = QPointF(float(xs[61]), float(ys[61]) - r * 0.012)
            mr = QPointF(float(xs[291]), float(ys[291]) - r * 0.018)
            mc = QPointF(float(xs[13]), float(ys[13]) + r * 0.008)
            smirk = QPainterPath()
            smirk.moveTo(ml)
            smirk.quadTo(mc, mr)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(12, 1, 4, 245), max(2.4, r * 0.020),
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawPath(smirk)

        # Anime shadow line beneath lower lip
        lip_bot = QPointF(float(xs[17]), float(ys[17]) + r * 0.032)
        p.setPen(QPen(QColor(20, 3, 7, 170), max(1.8, r * 0.016),
                      Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(lip_bot.x() - r * 0.072, lip_bot.y()),
                   QPointF(lip_bot.x() + r * 0.072, lip_bot.y()))

    def _paint_robe_slice(self, p: QPainter, m_c: np.ndarray,
                          cx: float, cy: float, r: float, slice_polys) -> None:
        for quad, shade in slice_polys:
            pts3 = quad @ m_c.T
            qx, qy = self._project(pts3, cx, cy, r)
            poly = QPolygonF([QPointF(float(a), float(b)) for a, b in zip(qx, qy)])
            c_fill = QColor(int(12 + 30 * shade), int(3 + 5 * shade), int(6 + 9 * shade))
            p.setBrush(QBrush(c_fill))
            p.setPen(QPen(QColor(10, 2, 4, 245), 1.4))
            p.drawPolygon(poly)
            p.setPen(QPen(QColor(220, 24, 64, 175 if not self._muted_cur else 85), 1.5))
            p.drawLine(QPointF(float(qx[0]), float(qy[0])), QPointF(float(qx[1]), float(qy[1])))
