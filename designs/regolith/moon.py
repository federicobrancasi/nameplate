"""The lunar ground for Regolith: a heightfield of regolith with craterlets and clasts, letters pressed into it
like boot soles, lit by a low sun with hard shadows, and seen through a shift-lens camera.

Units: one unit is the height of the name's capitals on the ground. Ground coordinates: x to the right, y away
from the camera, z up. Everything here is numpy; the build is deterministic (seeded).
"""
import math

import numpy as np
from fontTools.pens.basePen import BasePen
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

import nptext


# ---- camera -------------------------------------------------------------------------------------------------
class Camera:
    """A pinhole whose optical axis is horizontal (+y) with the principal point shifted far above the frame (a
    shift lens), so the frame looks down at the ground while vertical lines stay vertical. f, cx, cy in render px."""

    def __init__(self, f, hc, cx, cy):
        self.f, self.hc, self.cx, self.cy = f, hc, cx, cy

    def project(self, x, y, z=0.0):
        return self.cx + self.f * x / y, self.cy + self.f * (self.hc - z) / y

    def ground(self, u, v):
        y = self.f * self.hc / (v - self.cy)
        return (u - self.cx) * y / self.f, y


# ---- ground grid --------------------------------------------------------------------------------------------
class Grid:
    def __init__(self, x0, y0, g, nx, ny):
        self.x0, self.y0, self.g, self.nx, self.ny = x0, y0, g, nx, ny

    def xs(self):
        return self.x0 + self.g * np.arange(self.nx, dtype=np.float32)

    def ys(self):
        return self.y0 + self.g * np.arange(self.ny, dtype=np.float32)

    def index(self, x, y):
        return (x - self.x0) / self.g, (y - self.y0) / self.g


def spectral(rng, ny, nx, g, bands):
    """Gaussian random field from a sum of power-law bands [(lo, hi, rms, beta)] in wavelengths (units)."""
    ky = np.fft.fftfreq(ny, d=g).astype(np.float32)[:, None]
    kx = np.fft.rfftfreq(nx, d=g).astype(np.float32)[None, :]
    k = np.sqrt(kx * kx + ky * ky)
    k[0, 0] = 1e-6
    out = np.zeros((ny, nx), np.float32)
    for lo, hi, rms, beta in bands:
        amp = k ** (-beta / 2.0)
        lam = 1.0 / k
        amp = amp * (lam >= lo) * (lam <= hi)
        phase = rng.standard_normal((ny, nx // 2 + 1)).astype(np.float32) + 1j * rng.standard_normal((ny, nx // 2 + 1)).astype(np.float32)
        f = np.fft.irfft2(amp * phase, s=(ny, nx)).astype(np.float32)
        s = f.std()
        if s > 0:
            out += f * (rms / s)
    return out


def _stamp(arr, cx, cy, rad, fn, grid):
    """Add fn(dx, dy) (world units) to arr in the box of radius rad around (cx, cy)."""
    g = grid.g
    i0 = max(0, int((cx - rad - grid.x0) / g))
    i1 = min(grid.nx, int((cx + rad - grid.x0) / g) + 2)
    j0 = max(0, int((cy - rad - grid.y0) / g))
    j1 = min(grid.ny, int((cy + rad - grid.y0) / g) + 2)
    if i1 <= i0 or j1 <= j0:
        return
    xs = grid.x0 + g * np.arange(i0, i1, dtype=np.float32) - cx
    ys = grid.y0 + g * np.arange(j0, j1, dtype=np.float32) - cy
    arr[j0:j1, i0:i1] += fn(xs[None, :], ys[:, None])


def crater(R, depth, rim, soft):
    def fn(dx, dy):
        r = np.sqrt(dx * dx + dy * dy) / R
        inside = -depth + (depth + rim) * np.minimum(r, 1.0) ** (2.0 + soft)
        outside = rim * np.maximum(r, 1.0) ** -3.5
        h = np.where(r < 1.0, inside, outside) * R
        return np.where(r < 3.0, h, 0.0).astype(np.float32)

    return fn


def rock(rr, hr, seed):
    k = np.random.default_rng(seed)
    a = k.uniform(0, 2 * math.pi, 5)
    m = k.uniform(0.05, 0.22, 5)
    sq = k.uniform(0.55, 1.0)
    rot = k.uniform(0, math.pi)

    def fn(dx, dy):
        th = np.arctan2(dy, dx)
        rad = rr * (1.0 + sum(m[i] * np.cos((i + 2) * th + a[i]) for i in range(5)) * 0.6)
        c, s = math.cos(rot), math.sin(rot)
        ex = (dx * c + dy * s)
        ey = (-dx * s + dy * c) / sq
        r = np.sqrt(ex * ex + ey * ey) / rad
        dome = np.clip(1.0 - r * r, 0.0, 1.0) ** 0.45
        return (hr * dome).astype(np.float32)

    return fn


# ---- letters ------------------------------------------------------------------------------------------------
class _FlatPen(BasePen):
    def __init__(self, glyphset, xf):
        super().__init__(glyphset)
        self.xf, self.contours, self.cur = xf, [], []

    def _moveTo(self, p):
        self.cur = [self.xf(p)]

    def _lineTo(self, p):
        self.cur.append(self.xf(p))

    def _curveToOne(self, p1, p2, p3):
        p0 = self.cur[-1]
        a, b, c = self.xf(p1), self.xf(p2), self.xf(p3)
        for t in np.linspace(0, 1, 13)[1:]:
            u = 1 - t
            self.cur.append((u ** 3 * p0[0] + 3 * u * u * t * a[0] + 3 * u * t * t * b[0] + t ** 3 * c[0],
                             u ** 3 * p0[1] + 3 * u * u * t * a[1] + 3 * u * t * t * b[1] + t ** 3 * c[1]))

    def _qCurveToOne(self, p1, p2):
        p0 = self.cur[-1]
        a, c = self.xf(p1), self.xf(p2)
        for t in np.linspace(0, 1, 11)[1:]:
            u = 1 - t
            self.cur.append((u * u * p0[0] + 2 * u * t * a[0] + t * t * c[0], u * u * p0[1] + 2 * u * t * a[1] + t * t * c[1]))

    def _closePath(self):
        if len(self.cur) > 2:
            self.contours.append(np.array(self.cur, np.float64))
        self.cur = []

    _endPath = _closePath


def glyph_contours(font, text, size, tracking=0.0, variations=None):
    """[(char_index, [contour arrays (n, 2) in px, y up])] per glyph cluster, baseline at y = 0, plus the advance."""
    buf, tt, upem = nptext._shape(font, text, variations)
    gs = tt.getGlyphSet()
    order = tt.getGlyphOrder()
    scale = size / upem
    x = 0.0
    out = {}
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        ox, oy = x + pos.x_offset * scale, pos.y_offset * scale
        pen = _FlatPen(gs, lambda p, ox=ox, oy=oy: (ox + p[0] * scale, oy + p[1] * scale))
        gs[order[info.codepoint]].draw(pen)
        if pen.contours:
            out.setdefault(info.cluster, []).extend(pen.contours)
        x += pos.x_advance * scale + tracking
    return [(k, out[k]) for k in sorted(out)], x - tracking


def _area(c):
    x, y = c[:, 0], c[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def raster_letter(contours, grid, pad, ss=2):
    """Nonzero-winding mask of one letter on the grid (in a local box): (mask float32 0..1, i0, j0)."""
    allp = np.concatenate(contours)
    g = grid.g
    i0 = int(math.floor((allp[:, 0].min() - grid.x0) / g)) - pad
    j0 = int(math.floor((allp[:, 1].min() - grid.y0) / g)) - pad
    i1 = int(math.ceil((allp[:, 0].max() - grid.x0) / g)) + pad
    j1 = int(math.ceil((allp[:, 1].max() - grid.y0) / g)) + pad
    w, h = (i1 - i0) * ss, (j1 - j0) * ss
    wind = np.zeros((h, w), np.int16)
    for c in contours:
        im = Image.new("L", (w, h), 0)
        pts = [((px - grid.x0) / g * ss - i0 * ss, (py - grid.y0) / g * ss - j0 * ss) for px, py in c]
        ImageDraw.Draw(im).polygon(pts, fill=1)
        a = np.asarray(im, np.int16)
        wind += a if _area(c) > 0 else -a
    m = (wind != 0).astype(np.float32)
    m = m.reshape(h // ss, ss, w // ss, ss).mean(axis=(1, 3))
    return m, i0, j0


# ---- shading ------------------------------------------------------------------------------------------------
def shadow_margin(h, g, az, elev):
    """How far (in height units) the terrain upwind rises above the sun ray through each texel (> 0: shadow).
    Swept along rows of a grid rotated so the sun comes from its left: exact for a heightfield."""
    ny, nx = h.shape
    sx, sy = math.cos(az), math.sin(az)  # toward the sun
    dx, dy = -sx, -sy  # downwind
    px, py = -dy, dx  # perpendicular
    cx_, cy_ = (nx - 1) / 2, (ny - 1) / 2
    corners = np.array([[0, 0], [nx - 1, 0], [0, ny - 1], [nx - 1, ny - 1]], float) - [cx_, cy_]
    p = corners @ [dx, dy]
    q = corners @ [px, py]
    P = np.arange(math.floor(p.min()) - 1, math.ceil(p.max()) + 2, dtype=np.float32)
    Q = np.arange(math.floor(q.min()) - 1, math.ceil(q.max()) + 2, dtype=np.float32)
    PP, QQ = np.meshgrid(P, Q)  # rows: q, columns: p (downwind)
    X = cx_ + PP * dx + QQ * px
    Y = cy_ + PP * dy + QQ * py
    lo = float(h.min()) - 10.0
    hr = ndi.map_coordinates(h, [Y, X], order=1, mode="constant", cval=lo)
    del X, Y, PP, QQ
    t = math.tan(elev) * g
    qv = hr + np.arange(hr.shape[1], dtype=np.float32)[None, :] * t
    cm = np.maximum.accumulate(qv, axis=1)
    m = np.full_like(qv, -1.0)
    m[:, 1:] = cm[:, :-1] - qv[:, 1:]
    del hr, qv, cm
    jj, ii = np.mgrid[0:ny, 0:nx].astype(np.float32)
    ii -= cx_
    jj -= cy_
    pi = ii * dx + jj * dy - P[0]
    qi = ii * px + jj * py - Q[0]
    return ndi.map_coordinates(m, [qi, pi], order=1, mode="nearest").astype(np.float32)


def srgb(lin):
    lin = np.clip(lin, 0.0, 1.0)
    return np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * np.power(lin, 1 / 2.4) - 0.055)


def lin(c):
    c = np.asarray(c, np.float32)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def shade(h, alb, g, light, view):
    """Linear RGB (ny, nx, 3) of the ground. light: dict(az, elev, exposure, tint, shadow_rgb, fill, L)."""
    az, el = light["az"], light["elev"]
    hy, hx = np.gradient(h, g)
    nz = 1.0 / np.sqrt(hx * hx + hy * hy + 1.0)
    nx_, ny_ = -hx * nz, -hy * nz
    s = (math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el))
    mu0 = nx_ * s[0] + ny_ * s[1] + nz * s[2]
    mu = np.maximum(nx_ * view[0] + ny_ * view[1] + nz * view[2], 0.05)
    L = light["L"]
    m0 = np.maximum(mu0, 0.0)
    ll = 2 * L * m0 / (m0 + mu) + (1 - L) * m0
    flat = 2 * L * s[2] / (s[2] + view[2]) + (1 - L) * s[2]
    marg = shadow_margin(h, g, az, el)
    soft = light.get("soft", 0.6) * g * math.tan(el) + 1e-5
    lit = np.clip(0.5 - marg / soft, 0.0, 1.0)
    sun = (ll / flat) * lit * light["exposure"]
    # Light bounced off the sunlit ground fills the shadows a little (more on faces that look at lit ground).
    fill = light["fill"] * (0.55 + 0.45 * nz)
    out = np.empty(h.shape + (3,), np.float32)
    for c in range(3):
        out[..., c] = alb * (sun * light["tint"][c] + fill * light["fill_tint"][c]) + light["shadow_rgb"][c]
    return out, lit


# ---- rendering ----------------------------------------------------------------------------------------------
def bilinear(arr, fx, fy):
    """Sample arr (ny, nx, c) at fractional indices; clamps at the edges."""
    ny, nx = arr.shape[:2]
    fx = np.clip(fx, 0, nx - 1.001)
    fy = np.clip(fy, 0, ny - 1.001)
    i0 = fx.astype(np.int32)
    j0 = fy.astype(np.int32)
    wx = (fx - i0)[..., None]
    wy = (fy - j0)[..., None]
    a = arr[j0, i0]
    b = arr[j0, i0 + 1]
    c = arr[j0 + 1, i0]
    d = arr[j0 + 1, i0 + 1]
    return (a * (1 - wx) + b * wx) * (1 - wy) + (c * (1 - wx) + d * wx) * wy


def render(cam, grid, h, rgb, width, height, cols=None, rows=None, step=0.5, pad=40):
    """Heightfield render, column by column (each image column is a vertical plane through the camera): march
    away from the camera, keep the highest point drawn so far, fill the rows it uncovers. Returns (rows, cols, 3)."""
    c0, c1 = cols or (0, width)
    r0, r1 = rows or (0, height)
    stack = np.concatenate([h[..., None], rgb], axis=2).astype(np.float32)
    zmax = float(h.max())
    vs = np.arange(r1 + pad, r0 - pad - (cam.f * zmax / 10.0), -step, dtype=np.float64)
    vs = vs[vs > cam.cy + 1]
    ys = (cam.f * cam.hc / (vs - cam.cy)).astype(np.float32)  # depths where flat ground meets those rows
    out = np.zeros((r1 - r0, c1 - c0, 3), np.float32)
    rowc = np.arange(r0, r1, dtype=np.float32) + 0.5
    for a in range(c0, c1, 256):
        b = min(c1, a + 256)
        u = np.arange(a, b, dtype=np.float32) + 0.5
        X = ys[:, None] * ((u[None, :] - cam.cx) / cam.f)
        Y = np.broadcast_to(ys[:, None], X.shape)
        fx, fy = grid.index(X, Y)
        s = bilinear(stack, fx, fy)
        V = cam.cy + cam.f * (cam.hc - s[..., 0]) / ys[:, None]
        Vm = np.minimum.accumulate(V, axis=0)
        new = V <= Vm
        J = np.arange(V.shape[0])[:, None]
        arg = np.maximum.accumulate(np.where(new, J, 0), axis=0)
        for k in range(b - a):
            col = -Vm[:, k]
            j = np.searchsorted(col, -rowc, side="left")
            j = np.clip(j, 1, len(col) - 1)
            prev = arg[j - 1, k]
            vprev = Vm[j - 1, k]
            vj = V[j, k]
            t = np.clip((vprev - rowc) / np.maximum(vprev - vj, 1e-6), 0, 1)[:, None]
            out[:, a - c0 + k] = s[prev, k, 1:] * (1 - t) + s[j, k, 1:] * t
    return out


def downsample(img, f):
    h, w = img.shape[:2]
    h2, w2 = h // f, w // f
    return img[: h2 * f, : w2 * f].reshape(h2, f, w2, f, -1).mean(axis=(1, 3))
