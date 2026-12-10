"""Epicycle maths: a name as a single closed curve, and its Fourier series (from designs/epicycles, plus a
weight for the closing pen-up jump, which the camera flies along while it dives in).

Everything here is plain numpy; build.py turns the result into SVG.
"""
import math

import numpy as np


def merge_close(strokes, eps=0.6):
    """Join consecutive strokes whose ends meet (the script's letters are drawn apart but touch)."""
    out = [list(strokes[0])]
    for s in strokes[1:]:
        a = out[-1][-1]
        b = s[0]
        if math.dist(a, b) <= eps:
            out[-1].extend(s[1:])
        else:
            out.append(list(s))
    return out


def resample(pts, step):
    """Equidistant points along a polyline (including both ends)."""
    pts = np.asarray(pts, float)
    seg = np.hypot(*(pts[1:] - pts[:-1]).T)
    cum = np.concatenate([[0], np.cumsum(seg)])
    n = max(2, int(round(cum[-1] / step)) + 1)
    u = np.linspace(0, cum[-1], n)
    return np.stack([np.interp(u, cum, pts[:, 0]), np.interp(u, cum, pts[:, 1])], 1)


def build_path(strokes, jump_weight=0.8, min_jump=5.0, close_frac=None):
    """Chain strokes into one closed curve.

    Returns the complex samples z (uniform in 'pen time'), the sample ranges of every stroke
    (a, b inclusive) and the number of samples per unit of drawn length. `close_frac` sets the share of
    pen time spent on the closing jump (from the last stroke back to the first).
    """
    segs = []  # (points, drawn)
    for i, s in enumerate(strokes):
        segs.append((np.asarray(s, float), True))
        nxt = strokes[(i + 1) % len(strokes)][0]
        segs.append((np.array([s[-1], nxt], float), False))
    weights = []
    for pts, drawn in segs:
        L = float(np.sum(np.hypot(*(pts[1:] - pts[:-1]).T)))
        weights.append(L if drawn else max(min_jump, L * jump_weight))
    if close_frac is not None:
        rest = sum(weights[:-1])
        weights[-1] = rest * close_frac / (1 - close_frac)
    return segs, weights


def sample_curve(segs, weights, M):
    """M samples of the closed curve, time proportional to weights. Returns z, ranges."""
    total = sum(weights)
    z = np.zeros(M, complex)
    ranges = []
    cursor = 0.0
    t_edges = []
    for (pts, drawn), w in zip(segs, weights):
        t_edges.append((cursor / total, (cursor + w) / total, pts, drawn))
        cursor += w
    taus = (np.arange(M) + 0.0) / M
    for t0, t1, pts, drawn in t_edges:
        idx = np.where((taus >= t0) & (taus < t1))[0]
        if len(idx) == 0:
            continue
        seg = np.hypot(*(pts[1:] - pts[:-1]).T)
        cum = np.concatenate([[0], np.cumsum(seg)])
        u = (taus[idx] - t0) / (t1 - t0) * cum[-1]
        x = np.interp(u, cum, pts[:, 0])
        y = np.interp(u, cum, pts[:, 1])
        z[idx] = x + 1j * y
        if drawn:
            ranges.append((int(idx[0]), int(idx[-1])))
    return z, ranges


def fourier(z, N):
    """Coefficients c_k for k = -N..N (dict k -> complex), z(t) = sum c_k exp(2 pi i k t)."""
    M = len(z)
    spec = np.fft.fft(z) / M
    return {k: spec[k % M] for k in range(-N, N + 1)}


def evaluate(coefs, t):
    """Pen position at t in [0, 1) (array)."""
    out = np.zeros_like(t, dtype=complex)
    for k, c in coefs.items():
        out += c * np.exp(2j * math.pi * k * t)
    return out
