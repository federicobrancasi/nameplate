"""Chalk on slate, rendered with numpy: the slate's tooth, chalk strokes dragged over it, and dust.

Everything here works in raster pixels; strokes come in as polylines already scaled to the raster.
"""
import math

import numpy as np
from scipy import ndimage


def rng(seed):
    return np.random.default_rng(seed)


def ranked(a):
    """Map an array to uniform [0, 1] by rank, so thresholds mean the same at every scale."""
    flat = a.ravel()
    order = np.argsort(flat, kind="stable")
    out = np.empty(flat.size, dtype=np.float32)
    out[order] = np.linspace(0, 1, flat.size, dtype=np.float32)
    return out.reshape(a.shape)


def blurred(shape, sigma, seed):
    a = ndimage.gaussian_filter(rng(seed).random(shape).astype(np.float32), sigma, mode="wrap")
    a -= a.mean()
    return a / max(1e-6, a.std())


def grain(shape, R, seed=7):
    """The slate's tooth: where chalk catches and where it skips. Uniform in [0, 1]."""
    g = blurred(shape, 0.32 * R, seed) * 0.8 + blurred(shape, 1.3 * R, seed + 1) * 0.45 + blurred(shape, 5 * R, seed + 2) * 0.25
    return ranked(g)


def resample(pts, step):
    """Points along a polyline every `step` units, with their arc lengths."""
    p = np.asarray(pts, dtype=np.float64)
    if len(p) < 2:
        return p, np.zeros(len(p))
    seg = np.hypot(*np.diff(p, axis=0).T)
    s = np.concatenate([[0], np.cumsum(seg)])
    L = s[-1]
    if L <= 1e-9:
        return p[:1], np.zeros(1)
    n = max(2, int(math.ceil(L / step)) + 1)
    t = np.linspace(0, L, n)
    return np.stack([np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])], 1), t


_kcache = {}


def kernels(width, comb_seed, n_angles=24):
    """Chalk tip footprints, one per direction (over 180 degrees): a round-ended bar across the stroke whose
    density is uneven across its width (a fixed random 'comb'), so dragging it leaves streaks along the stroke."""
    key = (round(width, 2), comb_seed, n_angles)
    if key in _kcache:
        return _kcache[key]
    r = rng(comb_seed)
    n = 24
    comb = 0.78 + 0.22 * ndimage.gaussian_filter1d(r.random(n), 0.9)
    comb = (comb - comb.min()) / max(1e-6, comb.max() - comb.min()) * 0.32 + 0.68
    tc = np.linspace(-1, 1, n)
    half = width / 2
    rad = int(math.ceil(half + 2))
    yy, xx = np.mgrid[-rad:rad + 1, -rad:rad + 1].astype(np.float32)
    ks = []
    for i in range(n_angles):
        a = math.pi * i / n_angles
        dx, dy = math.cos(a), math.sin(a)
        along = xx * dx + yy * dy
        across = -xx * dy + yy * dx
        u = across / half
        r2 = u * u + (along / (half * 0.7)) ** 2
        bump = np.clip(1 - r2, 0, 1) ** 0.45
        c = np.interp(np.clip(u, -1, 1), tc, comb).astype(np.float32)
        ks.append((bump * c).astype(np.float32))
    _kcache[key] = (ks, rad)
    return ks, rad


def _blit_max(canvas, k, xi, yi, rad, p):
    h, w = canvas.shape
    x0, y0, x1, y1 = xi - rad, yi - rad, xi + rad + 1, yi + rad + 1
    if x1 <= 0 or y1 <= 0 or x0 >= w or y0 >= h:
        return
    kx0, ky0 = max(0, -x0), max(0, -y0)
    kx1, ky1 = k.shape[1] - max(0, x1 - w), k.shape[0] - max(0, y1 - h)
    sub = canvas[max(0, y0):min(h, y1), max(0, x0):min(w, x1)]
    np.maximum(sub, k[ky0:ky1, kx0:kx1] * p, out=sub)


def stroke(canvas, pts, width, seed, pressure=0.9, step=0.6):
    """Drag a chalk tip along one polyline (raster px), max-compositing its pressure into `canvas`.

    Pressure wanders along the stroke and eases in and out at its ends; the tip's width breathes a little."""
    p, s = resample(pts, step)
    if len(p) == 0:
        return
    r = rng(seed)
    L = s[-1] if len(s) else 0.0
    n_angles = 24
    if len(p) > 2:
        d = np.gradient(p, axis=0)
    else:
        d = np.array([[1.0, 0.0]] * len(p))
    # Low-frequency wander along the stroke (period ~ 3-8 widths).
    ph = r.random(3) * 6.28
    wl = width * np.array([3.1, 5.3, 8.9])
    wander = sum(np.sin(s / wl[i] * 6.28 + ph[i]) for i in range(3)) / 3
    P = pressure * (1 + 0.12 * wander)
    ease = width * 0.9
    if L > 3 * ease:
        P = P * (0.72 + 0.28 * np.clip(s / ease, 0, 1)) * (0.6 + 0.4 * np.clip((L - s) / (ease * 1.6), 0, 1))
    P = np.clip(P, 0, 1.08)
    ks, rad = kernels(width, int(seed) % 997, n_angles)
    for (x, y), (dx, dy), pp in zip(p, d, P):
        a = math.atan2(dy, dx) % math.pi
        k = ks[int(round(a / math.pi * n_angles)) % n_angles]
        _blit_max(canvas, k, int(round(x)), int(round(y)), rad, pp)


def dot(canvas, x, y, width, seed, pressure=0.95):
    """A chalk tap: a small, slightly irregular blob."""
    r = rng(seed)
    half = width / 2
    rad = int(math.ceil(half + 2))
    yy, xx = np.mgrid[-rad:rad + 1, -rad:rad + 1].astype(np.float32)
    xx -= (x - round(x))
    yy -= (y - round(y))
    ang = np.arctan2(yy, xx)
    wob = 1 + 0.12 * np.sin(3 * ang + r.random() * 6) + 0.08 * np.sin(5 * ang + r.random() * 6)
    rr = np.hypot(xx, yy) / (half * wob)
    k = (np.clip(1 - rr * rr, 0, 1) ** 0.45).astype(np.float32)
    _blit_max(canvas, k, int(round(x)), int(round(y)), rad, pressure)


def deposit(P, g, soft=0.12):
    """Chalk left on the slate where the tip's pressure beats the slate's tooth."""
    a = np.clip((P * 1.2 - g * 0.96) / soft, 0, 1)
    return a * np.clip(P * 5, 0, 1)


def dust(shape, cover, R, seed, amount=1.0):
    """Loose chalk around fresh strokes: a soft haze plus a few stray specks."""
    r = rng(seed)
    haze = ndimage.gaussian_filter(cover, 2.4 * R) * 0.10 + ndimage.gaussian_filter(cover, 0.8 * R) * 0.07
    near = ndimage.gaussian_filter(cover, 3 * R)
    specks = (r.random(shape) < near * 0.012 * amount).astype(np.float32)
    specks = np.maximum(specks, ndimage.gaussian_filter(specks, 0.45 * R) * 2.2)
    return np.clip(haze * amount + specks * 0.5, 0, 1)
