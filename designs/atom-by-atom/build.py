#!/usr/bin/env python3
"""Atom by Atom: a name written in single atoms by the tip of a scanning tunnelling microscope.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs atom-by-atom

The banner is the live image of a low-temperature STM looking down at a Cu(111) crystal (shaded height map,
the copper lattice as a faint texture), the way IBM wrote its logo in 35 xenon atoms in 1989. The letters are the
strokes of Hershey's single-stroke sans (Simplex Roman) in iron atoms about one bead apart, every atom on a
lattice site: stems stand on one lattice column, bars on one lattice row, curves on the nearest sites.
As many stray atoms lie scattered over the surface; each is matched to a site of the name (Hungarian assignment
on the distances), and the tip writes the name stroke by stroke in writing order: it glides to an atom, is
lowered (the cross-hair ring closes), pulls it to its site and is lifted again. As in real "pulling"
manipulation, the tip glides while the atom hops discontinuously from one lattice site to the next, and the
software leaves the tip's path on the image for a moment; small crosses mark the sites still to fill, and a
strip chart of the tip's height scrolls along, one sawtooth tooth per hop. The first atoms are pulled in real
time, then the film turns into a time-lapse (its speed in the readout). When the
whole name stands, the tip rescans the surface line by line and the surface electrons show up as standing waves
ringing round the letters (one still image computed from the atoms' positions as a sum of Friedel oscillations
with a period of 1.47 nm, lit like the rest). The name holds; then the crystal is warmed, the atoms hop back to
where they were, and the loop starts again.

One SVG: vector CSS keyframes for the tip, every atom's lattice walk, its path and the counters, plus one static
WebP under a moving cover for the standing waves, so it plays at full speed in Safari too. Atoms that move at the
same speed share keyframes (their own offset comes in as CSS variables, their start as an animation delay).
Text is IBM Plex (the STM was invented at IBM), as paths.
"""
import base64
import hashlib
import io
import math
import random
import re

import numpy as np
from PIL import Image
from scipy.optimize import linear_sum_assignment

import hershey
import nameplate as NP
from nptext import rich_lines, text_path

CFG = NP.config()
NAME = CFG["name"]

MONO = NP.font("IBMPlexMono", "IBMPlexMono-Regular.ttf")
MONO_M = NP.font("IBMPlexMono", "IBMPlexMono-Medium.ttf")
SANS = NP.font("IBMPlexSans", "IBMPlexSans[wdth,wght].ttf")

W = 846
SIDE = 34                 # the name's ink from the image's sides
INK_TOP = 38              # the name's highest ink from the image's top (room for the readouts above it)
INK_BOT = 36              # ... and its lowest ink from the image's bottom
S_MAX = 5.9               # px per Hershey font unit, at most (capitals are 21 units tall)
BEAD = 2.0                # one atom every this many font units along a stroke ...
MAX_ATOMS = 330           # ... or further apart, for at most about this many atoms
R_ATOM = 0.75            # an atom's drawn radius, in bead spacings
CROWD = 0.7               # no two atoms of the name closer than this, in bead spacings
LINE_GAP = 8.0            # font units from one line's lowest ink to the next line's highest

A_NM = 0.2556             # Cu lattice constant, nm
LAMBDA_NM = 1.47          # period of the surface-state standing waves on Cu(111) (half the Fermi wavelength), nm

FIRST = 0.35              # the tip starts moving
D0 = 0.66                 # the first atom's whole move (glide over, lower, pull, lift), s
TAU = 4.0                 # the time-lapse speeds up over about this many atoms
BUILD = 8.5               # the name is complete about this long after FIRST
DMIN_FLOOR = 0.018        # never faster than this per atom
PH = (0.34, 0.10, 0.46, 0.10)   # a move: glide to the atom, lower, pull, lift (fractions)
SCAN_DELAY = 0.45         # after the last atom, the rescan starts
SCAN = 1.6                # the scan line runs down the image
HOLD_MIN = 6.5            # the finished image stands at least this long
OUT_GRID = 0.45           # the atoms start hopping back within this of each other
OUT_DUR = (0.6, 1.0)      # ... taking this long (short walks, long walks)
REST = 0.5                # scattered again before the loop restarts

THEMES = {
    "dark": {
        "surface": "#25130a", "lat": "#3a2213", "lat_op": 0.8,
        # an atom, lit from the upper left: highlight to rim (offset, colour, opacity)
        "atom": [(0, "#fffaf0", 1), (0.1, "#ffe7b0", 1), (0.3, "#fbb560", 1), (0.55, "#d8732e", 1),
                 (0.76, "#8f3f17", 0.9), (0.9, "#552410", 0.45), (1, "#3a190c", 0)],
        "shadow": "#000000", "shadow_op": 0.55,
        "wave_lo": "#0a0402", "wave_hi": "#94522a", "wave": 0.92,
        "tip": "#7fdcff", "tm_op": 0.38, "vig": ("#000000", 0.32), "read": "#f3cf9e", "read_dim": "#b78a5f",
        "ink": "#f0e3d0", "muted": "#a3907b", "emph": "#ff9b45",
    },
    "light": {
        "surface": "#f3e6d3", "lat": "#e6d3b8", "lat_op": 0.9,
        "atom": [(0, "#ffffff", 1), (0.12, "#fdebd2", 1), (0.32, "#eaa86e", 1), (0.56, "#bf6630", 1),
                 (0.76, "#7f3514", 0.85), (0.9, "#5b2a12", 0.35), (1, "#4a220e", 0)],
        "shadow": "#5b3214", "shadow_op": 0.42,
        "wave_lo": "#cfae86", "wave_hi": "#fffdf8", "wave": 0.8,
        "tip": "#1f63d8", "tm_op": 0.34, "vig": ("#6b3a17", 0.1), "read": "#5a2a10", "read_dim": "#9a6a48",
        "ink": "#22150d", "muted": "#776455", "emph": "#c24f1a",
    },
}


def fmt(v, nd=1):
    s = f"{v:.{nd}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# ---------------------------------------------------------------------------------------------------------
# Layout on lattice sites. The columns of the triangular Cu(111) lattice run vertically, a*sqrt(3)/2 apart; a
# site is (j, m): column j, height m in half lattice constants (m and j have the same parity). The letters are
# the strokes of Hershey's single-stroke sans (Simplex Roman), in the order a hand writes them: stems on one
# lattice column with an atom every 3 lattice constants, bars on one row with an atom every 4 columns, curves
# and slants with an atom every bead along them on the nearest site.
# ---------------------------------------------------------------------------------------------------------
def accent(mark, cx, top):
    """Strokes and dots (font units, y down) for an accent centred on cx above `top`, the letter's highest ink."""
    t = top - 3.5
    if mark == "diaeresis":
        return [], [(cx - 2.5, t - 0.5), (cx + 2.5, t - 0.5)]
    if mark == "acute":
        return [[(cx - 1.0, t), (cx + 2.5, t - 3.5)]], []
    if mark == "grave":
        return [[(cx + 1.0, t), (cx - 2.5, t - 3.5)]], []
    if mark == "circumflex":
        return [[(cx - 3.0, t), (cx, t - 3.0), (cx + 3.0, t)]], []
    if mark == "caron":
        return [[(cx - 3.0, t - 3.0), (cx, t), (cx + 3.0, t - 3.0)]], []
    if mark == "macron":
        return [[(cx - 3.0, t - 1.0), (cx + 3.0, t - 1.0)]], []
    if mark == "tilde":
        return [[(cx - 3.5, t), (cx - 1.5, t - 2.0), (cx + 1.5, t), (cx + 3.5, t - 2.0)]], []
    if mark == "ring":
        return [[(cx + 2.0 * math.cos(i * math.pi / 4), t - 2.0 + 2.0 * math.sin(i * math.pi / 4)) for i in range(9)]], []
    if mark == "cedilla":
        return [[(cx, 9.0), (cx + 1.5, 11.0), (cx - 1.5, 13.0)]], []
    return [], [(cx, t - 0.5)]


def word(g, text):
    """Like hershey.word, with accents placed over Simplex Roman's own x-height: (strokes, dots, width)."""
    strokes, dots, x = [], [], 0.0
    for ch, marks in NP.accents(text):
        for k, base in enumerate(ch):
            left, right, st = g.get(base) or g["?"]
            sts = [[(px - left + x, py) for px, py in s] for s in st]
            last = k == len(ch) - 1
            if base in "ij":
                tittle = [s for s in sts if max(p[1] for p in s) - min(p[1] for p in s) < 4]
                sts = [s for s in sts if s not in tittle]
                if not (marks and last):
                    dots += [(sum(p[0] for p in s) / len(s), sum(p[1] for p in s) / len(s)) for s in tittle]
            strokes += sts
            if marks and last and sts:
                xs = [p[0] for s in sts for p in s]
                top = min(p[1] for s in sts for p in s)
                for m in marks:
                    s2, d2 = accent(m, (min(xs) + max(xs)) / 2, top)
                    strokes += s2
                    dots += d2
                    top -= 5.0
            x += right - left
    return strokes, dots, x


def layout():
    g = hershey.load("futural")
    lines = [word(g, w) for w in NP.split_two(NAME)]
    ext = []
    for strokes, dots, w in lines:
        ys = [y for st in strokes for _, y in st] + [y for _, y in dots] or [hershey.CAP_TOP, hershey.BASELINE]
        xs = [x for st in strokes for x, _ in st] + [x for x, _ in dots] or [0, 1]
        ext.append((min(xs), max(xs), min(ys), max(ys)))
    wmax = max(e[1] - e[0] for e in ext)
    # Long names get their atoms a little further apart, so the file stays light and the build quick.
    ink = sum(math.dist(p, q) for strokes, _, _ in lines for st in strokes for p, q in zip(st, st[1:]))
    bead = max(BEAD, ink / MAX_ATOMS)
    s = min(S_MAX, (W - 2 * SIDE) / (wmax + 2 * R_ATOM * bead))
    sp = bead * s
    R = R_ATOM * sp
    # Bars put an atom every 4 lattice columns, stems every 3 lattice constants (= 3.46 columns); split the
    # difference so both are about one bead apart.
    cw = sp / 4 * (4 / (3 * 2 / math.sqrt(3))) ** 0.5
    a = 2 * cw / math.sqrt(3)
    offs, y = [], 0.0
    for i, e in enumerate(ext):
        y = -e[2] if i == 0 else y + ext[i - 1][3] + LINE_GAP - e[2]
        offs.append(y)
    xl = round((W - wmax * s) / 2)
    y_top = INK_TOP + R
    L = {"R": R, "a": a, "cw": cw, "x0": xl, "y0": y_top, "px_nm": a / A_NM, "sp": sp}
    L["H_img"] = math.ceil(y_top + (offs[-1] + ext[-1][3]) * s + R + INK_BOT)

    def px(p, e, oy):
        return ((p[0] - e[0]) * s + xl, (p[1] + oy) * s + y_top)

    def near(x, y, parity=None, j=None):
        """The lattice site nearest (x, y), optionally in column j."""
        js = [j] if j is not None else [math.floor((x - xl) / cw), math.floor((x - xl) / cw) + 1]
        best = None
        for jj in js:
            m = round((y - y_top) / (a / 2))
            for mm in (m - 1, m, m + 1):
                if (mm - jj) % 2:
                    continue
                sx, sy = site_xy(L, jj, mm)
                d = math.hypot(sx - x, sy - y)
                if best is None or d < best[0]:
                    best = (d, (jj, mm))
        return best[1]

    def runs(P):
        """A stroke split into straight runs (vertical, horizontal) and everything else (curves, slants)."""
        def kind(p, q):
            return "v" if abs(p[0] - q[0]) < 1e-6 else "h" if abs(p[1] - q[1]) < 1e-6 else "c"
        out = []
        for p, q in zip(P, P[1:]):
            if math.dist(p, q) < 1e-6:
                continue
            k = kind(p, q)
            if out and out[-1][0] == k:
                out[-1][1].append(q)
            else:
                out.append([k, [p, q]])
        return out

    sites = []
    for (strokes, dots, _), e, oy in zip(lines, ext, offs):
        for st in strokes:
            P = [px(p, e, oy) for p in st]
            for k, Q in runs(P) or [["c", P[:1]]]:
                (x0, y0), (x1, y1) = Q[0], Q[-1]
                if k == "v":
                    # A stem: one lattice column, an atom every three lattice constants.
                    j, m = near(x0, y0)
                    n = round(abs(y1 - y0) / (3 * a))
                    sg = 1 if y1 > y0 else -1
                    sites += [(j, m + 6 * sg * i) for i in range(n + 1)]
                elif k == "h":
                    # A bar: one lattice row, an atom every four columns.
                    j, m = near(x0, y0)
                    n = round(abs(x1 - x0) / sp)
                    sg = 1 if x1 > x0 else -1
                    sites += [(j + 4 * sg * i, m) for i in range(n + 1)]
                else:
                    # A curve or a slant: an atom every bead along it, each on the nearest site.
                    cum = [0.0]
                    for p, q in zip(Q, Q[1:]):
                        cum.append(cum[-1] + math.dist(p, q))
                    n = max(1, round(cum[-1] / sp))
                    kk = 0
                    for i in range(n + 1):
                        d = cum[-1] * i / n
                        while kk < len(Q) - 2 and cum[kk + 1] < d:
                            kk += 1
                        (ax, ay), (bx, by) = Q[kk], Q[min(kk + 1, len(Q) - 1)]
                        f = (d - cum[kk]) / max(1e-9, cum[min(kk + 1, len(cum) - 1)] - cum[kk])
                        sites.append(near(ax + (bx - ax) * f, ay + (by - ay) * f))
        for d in dots:
            sites.append(near(*px(d, e, oy)))
    targets, placed = [], []
    for site in sites:
        x, y = site_xy(L, *site)
        if any(math.hypot(x - qx, y - qy) < CROWD * sp for qx, qy in placed):
            continue
        targets.append(site)
        placed.append((x, y))
    L["targets"] = targets
    return L


def site_xy(L, j, m):
    return L["x0"] + j * L["cw"], L["y0"] + m * L["a"] / 2


NEIGH = [(0, 2), (0, -2), (1, 1), (1, -1), (-1, 1), (-1, -1)]


def walk(L, s, t):
    """The atom's hops from site s to site t: each hop to the neighbouring site nearest the target."""
    path = [s]
    j, m = s
    tx, ty = site_xy(L, *t)
    while (j, m) != t and len(path) < 600:
        def dist(d):
            x, y = site_xy(L, j + d[0], m + d[1])
            return math.hypot(x - tx, y - ty)
        dj, dm = min(NEIGH, key=dist)
        j, m = j + dj, m + dm
        path.append((j, m))
    return path


def scatter(L, rng):
    """One stray atom per site of the name, at random lattice sites over the name's area, never two close
    together and never on a site of the name."""
    n = len(L["targets"])
    tset = set(L["targets"])
    R = L["R"]
    xa, xb = SIDE + R * 0.4, W - SIDE - R * 0.4
    ya, yb = INK_TOP + R * 0.6, L["H_img"] - INK_BOT - R * 0.6
    jmin, jmax = math.ceil((xa - L["x0"]) / L["cw"]), math.floor((xb - L["x0"]) / L["cw"])
    mmin, mmax = math.ceil((ya - L["y0"]) / (L["a"] / 2)), math.floor((yb - L["y0"]) / (L["a"] / 2))
    dmin = 0.78 * math.sqrt((xb - xa) * (yb - ya) / n)
    for _ in range(12):
        got, cells, tries = [], {}, 0
        while len(got) < n and tries < n * 400:
            tries += 1
            j, m = rng.randint(jmin, jmax), rng.randint(mmin, mmax)
            if (j - m) % 2 or (j, m) in tset:
                continue
            x, y = site_xy(L, j, m)
            key = (int(x // dmin), int(y // dmin))
            if any((qx - x) ** 2 + (qy - y) ** 2 < dmin * dmin
                   for gx in (key[0] - 1, key[0], key[0] + 1) for gy in (key[1] - 1, key[1], key[1] + 1)
                   for qx, qy in cells.get((gx, gy), ())):
                continue
            got.append((j, m))
            cells.setdefault(key, []).append((x, y))
        if len(got) == n:
            return got
        dmin *= 0.88
    raise SystemExit("atom-by-atom: could not scatter the atoms")


def plan():
    L = layout()
    rng = random.Random(int(hashlib.sha256(NAME.encode("utf8")).hexdigest()[:8], 16))
    src = scatter(L, rng)
    S = np.array([site_xy(L, *s) for s in src])
    T_ = np.array([site_xy(L, *t) for t in L["targets"]])
    cost = np.hypot(S[:, None, 0] - T_[None, :, 0], S[:, None, 1] - T_[None, :, 1])
    ri, ci = linear_sum_assignment(cost)
    of_target = {int(c): int(r) for r, c in zip(ri, ci)}
    atoms = []
    for k, t in enumerate(L["targets"]):
        s = src[of_target[k]]
        atoms.append({"t": t, "s": s, "path": walk(L, s, t)})
    return L, atoms


# ---------------------------------------------------------------------------------------------------------
# Timing
# ---------------------------------------------------------------------------------------------------------
def schedule(atoms):
    n = len(atoms)
    S = sum(math.exp(-k / TAU) for k in range(n))
    dmin = (BUILD - D0 * S) / max(1e-9, n - S)
    dmin = min(D0, max(DMIN_FLOOR, dmin))
    t = FIRST
    g, lo, pu, _ = PH
    for k, a in enumerate(atoms):
        d = dmin + (D0 - dmin) * math.exp(-k / TAU)
        a["d"] = d
        a["arrive"] = t + g * d             # the tip is over the atom
        a["pull0"] = t + (g + lo) * d       # ... lowered: the pull starts
        a["pull1"] = t + (g + lo + pu) * d  # the atom is on its site
        a["end"] = t + d                    # the tip is up again
        t += d
    done = t
    scan0 = done + SCAN_DELAY
    hold = scan0 + SCAN
    T = math.ceil(max(20.0, hold + HOLD_MIN + OUT_GRID + OUT_DUR[1] + REST) * 2) / 2
    out0 = T - REST - OUT_DUR[1] - OUT_GRID
    return {"done": done, "scan0": scan0, "hold": hold, "T": T, "out0": out0, "dmin": dmin}


class Keyframes:
    """Keyframes over one loop; identical ones are shared. Stops: (t, css); linear between stops unless the css
    sets its own timing function; stops with the same css share one selector."""

    def __init__(self, T):
        self.T, self.names, self.rules = T, {}, []

    def __call__(self, stops, nd=2):
        groups, order, last = {}, [], -1.0
        q = 10 ** -nd
        for t, v in stops:
            p = round(100 * min(max(t, 0.0), self.T) / self.T, nd)
            if p <= last:
                p = round(last + q, nd)
            last = p
            if v not in groups:
                groups[v] = []
                order.append(v)
            groups[v].append(fmt(p, nd) + "%")
        body = "".join(",".join(groups[v]) + "{" + v + "}" for v in order)
        if body not in self.names:
            n, s = len(self.names), ""
            while True:
                n, r = divmod(n, 36)
                s = "0123456789abcdefghijklmnopqrstuvwxyz"[r] + s
                if not n:
                    break
            self.names[body] = "k" + s
            self.rules.append(f"@keyframes k{s}{{{body}}}")
        return self.names[body]


# ---------------------------------------------------------------------------------------------------------
# Path data: relative commands, 0.1 px
# ---------------------------------------------------------------------------------------------------------
_TOK = re.compile(r"[MLHVQCZ]|-?\d*\.?\d+(?:e-?\d+)?", re.I)


def _n(v):
    s = fmt(v, 1)
    if s.startswith("0."):
        s = s[1:]
    elif s.startswith("-0."):
        s = "-" + s[2:]
    return s


class _Out:
    """Path data with the fewest separators: no space before a minus, or before '.5' after a number that
    already has a decimal point."""

    def __init__(self):
        self.parts, self.last = [], ""

    def cmd(self, c):
        self.parts.append(c)
        self.last = ""

    def num(self, s):
        if self.last and not (s[0] == "-" or (s[0] == "." and "." in self.last)):
            self.parts.append(" ")
        self.parts.append(s)
        self.last = s

    def __str__(self):
        return "".join(self.parts)


def rel(d, dx=0.0, dy=0.0):
    """Absolute path data (from fontTools) as compact relative path data at 0.1 px, moved by (dx, dy)."""
    toks = _TOK.findall(d)
    out = _Out()
    cx = cy = sx = sy = 0.0
    i, prev = 0, ""
    r1 = lambda v: round(v * 10) / 10
    last_abs = "M"
    while i < len(toks):
        c = toks[i]
        if c[0] in "-.0123456789":
            c = "L" if last_abs == "M" else last_abs   # an implicit repeat of the previous command
        else:
            i += 1
        last_abs = c
        if c in "Zz":
            out.cmd("z")
            cx, cy, prev = sx, sy, "z"
            continue
        n = {"M": 2, "L": 2, "H": 1, "V": 1, "Q": 4, "C": 6}[c.upper()]
        vals = [float(v) for v in toks[i:i + n]]
        i += n
        if c == "H":
            pts = [(r1(vals[0] + dx), cy)]
            c = "L"
        elif c == "V":
            pts = [(cx, r1(vals[0] + dy))]
            c = "L"
        else:
            pts = [(r1(vals[k] + dx), r1(vals[k + 1] + dy)) for k in range(0, len(vals), 2)]
        ex, ey = pts[-1]
        if c == "L" and abs(ex - cx) < 0.05:
            cmd, nums = "v", [ey - cy]
        elif c == "L" and abs(ey - cy) < 0.05:
            cmd, nums = "h", [ex - cx]
        else:
            cmd = c.lower()
            nums = [v for x, y in pts for v in (x - cx, y - cy)]
        if cmd != prev or cmd == "m":
            out.cmd(cmd)
        for v in nums:
            out.num(_n(v))
        if cmd == "m":
            sx, sy = ex, ey
        prev = cmd
        cx, cy = ex, ey
    return str(out)


# ---------------------------------------------------------------------------------------------------------
# Colour
# ---------------------------------------------------------------------------------------------------------
def hex_rgb(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float64)


# ---------------------------------------------------------------------------------------------------------
# The standing waves (the rescanned surface), shaded, as a WebP
# ---------------------------------------------------------------------------------------------------------
def wave_field(L, atoms):
    """The local density of states the rescan sees: every atom scatters the surface electrons, which ring
    round it as cos(2kr)/(kr) with a period of LAMBDA, fading over a few nanometres."""
    Hi = L["H_img"]
    ys, xs = np.mgrid[0:Hi, 0:W].astype(np.float64) + 0.5
    k = math.pi / (LAMBDA_NM * L["px_nm"])
    lphi = 6.0 * L["px_nm"]
    s = np.zeros_like(xs)
    near = np.full_like(xs, 1e9)
    for a in atoms:
        x, y = site_xy(L, *a["t"])
        r = np.hypot(xs - x, ys - y)
        s += -np.cos(2 * k * r + 0.4) * np.exp(-r / lphi) / (1.0 + k * r)
        near = np.minimum(near, r)
    ref = np.percentile(np.abs(s[near > 1.2 * L["R"]]), 97)
    h = np.tanh(np.clip(s / ref, -1.5, 1.5))
    return h * np.clip((near - 0.4 * L["R"]) / (0.6 * L["R"]), 0, 1)   # calm under the atoms


def waves_webp(L, h, c):
    gy, gx = np.gradient(h)
    v = c["wave"] * (0.6 * h + 0.4 * np.clip((gx + gy) * 4, -1, 1))      # height, and lit from the upper left
    mid, lo, hi = hex_rgb(c["surface"]), hex_rgb(c["wave_lo"]), hex_rgb(c["wave_hi"])
    v = v[..., None]
    rgb = np.where(v < 0, mid + (lo - mid) * (-v), mid + (hi - mid) * v)
    rs = np.random.RandomState(7)
    rgb += rs.normal(0, 1.0, size=rgb.shape[:2])[..., None] + rs.normal(0, 0.8, size=(rgb.shape[0], 1, 1))
    im = Image.fromarray(rgb.clip(0, 255).astype(np.uint8))
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=72, method=6)
    return base64.b64encode(buf.getvalue()).decode("ascii")


# ---------------------------------------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------------------------------------
def label(font, text, size, x, y, fill=None, anchor="start", tracking=0.0):
    d, w, _, _ = text_path(font, text, size, tracking=tracking)
    if anchor == "end":
        x -= w
    elif anchor == "middle":
        x -= w / 2
    f = f' fill="{fill}"' if fill else ""
    return f'<path{f} d="{rel(d, x, y)}"/>', w


FONTS = {False: SANS, True: SANS}
VAR = {False: {"wght": 420}, True: {"wght": 580}}


def text_lines(text, size, max_w, fill, emph_fill, lh, x=0.0, y=0.0):
    out = []
    lines = rich_lines(NP.spans(text), FONTS, size, max_w, variations=VAR)
    for n, (line, _) in enumerate(lines):
        yy = y + size * 0.75 + n * size * lh
        xx = x
        for t, e in line:
            d, w, _, _ = text_path(SANS, t, size, variations=VAR[e])
            if d:
                f = emph_fill if e else fill
                out.append(f'<path fill="{f}" d="{rel(d, xx, yy)}"/>')
            xx += w
    h = (size * 0.75 + (len(lines) - 1) * size * lh + size * 0.22) if lines else 0.0
    return "".join(out), h


def footer(c, y):
    """The role, the "before" line and the website (desktop), and the role alone, larger, for a phone."""
    role, before, site = CFG["role"], CFG["before"], CFG["website"]
    dk, dh = "", 0.0
    site_w = 0.0
    if site:
        site_svg, site_w = label(MONO_M, site, 16.5, W, y + 19 * 0.75, c["ink"], anchor="end")
    room = W - (site_w + 40 if site else 0)
    if role:
        dk, dh = text_lines(role, 19, room, c["ink"], c["emph"], 1.3, 0, y)
    if site:
        dk += site_svg
        dh = max(dh, 19 * 0.97)
    if before:
        off = dh + 7 if dh else 0
        s, h = text_lines(before, 15.5, room, c["muted"], c["muted"], 1.3, 0, y + off)
        dk += s
        dh = off + h
    ph, phh = text_lines(role, 30, W, c["ink"], c["emph"], 1.2, 0, y) if role else ("", 0.0)
    return dk, ph, max(dh, phh)


# ---------------------------------------------------------------------------------------------------------
# Motion
# ---------------------------------------------------------------------------------------------------------
def build_motion(L, atoms, S, kf):
    """The atoms, the tip's recorded paths and the tip itself."""
    T = S["T"]
    home = "translate:var(--x) var(--y)"
    out_atoms, trails = [], []
    for a in atoms:
        tx, ty = site_xy(L, *a["t"])
        sx, sy = site_xy(L, *a["s"])
        pts = [site_xy(L, *p) for p in a["path"]]
        n = len(pts) - 1
        p0, p1 = a["pull0"], a["pull1"]
        pull = p1 - p0
        # The atom's own timeline starts when the pull starts (its animation delay); the hop back starts on a
        # coarse grid, so atoms that move alike share keyframes.
        x_out = math.ceil((S["out0"] - p0) / OUT_GRID) * OUT_GRID
        long_walk = n > 5
        dur = OUT_DUR[1] if long_walk else OUT_DUR[0]
        hops = 6 if long_walk else 3
        if pull >= 0.08 and n > 1:
            # Hop by hop: the atom waits on a site until the gliding tip is halfway to the next one, then jumps.
            stops = [(0, home + ";animation-timing-function:steps(1)")]
            for h in range(1, n):
                x, y = pts[h]
                stops.append((pull * (h - 0.5) / n,
                              f"translate:{fmt(x - tx)}px {fmt(y - ty)}px;animation-timing-function:steps(1)"))
            stops.append((pull * (n - 0.5) / n, "translate:none"))
        else:
            pull_q = round(pull * 500) / 500
            stops = [(0, home), (pull_q, "translate:none")]
        stops += [(x_out, f"translate:none;animation-timing-function:steps({hops})"), (x_out + dur, home), (T, home)]
        k = kf(stops)
        out_atoms.append(f'<use href="#A" x="{fmt(tx)}" y="{fmt(ty)}" style="--x:{fmt(sx - tx, 0)}px;'
                         f'--y:{fmt(sy - ty, 0)}px;animation-name:{k};animation-delay:{fmt(p0, 3)}s"/>')
        # The tip's path, drawn while it pulls, then fading.
        if n:
            fade = min(1.0, max(0.4, 7 * a["d"]))
            pq = round(pull * 500) / 500
            k = kf([(0, "opacity:0;stroke-dashoffset:1"), (0.002, "opacity:1;stroke-dashoffset:1"),
                    (max(0.004, pq), "opacity:1;stroke-dashoffset:0"),
                    (pq + round(fade, 1), "opacity:0;stroke-dashoffset:0"), (T, "opacity:0;stroke-dashoffset:1")])
            trails.append(f'<path pathLength="1" d="M{fmt(sx)} {fmt(sy)}L{fmt(tx)} {fmt(ty)}" '
                          f'style="animation-name:{k};animation-delay:{fmt(p0, 3)}s"/>')
    # The tip: glides to the atom, waits while it is lowered, pulls, waits while it is lifted.
    R = L["R"]
    park = (W - SIDE - 2 * R, L["H_img"] - INK_BOT - R)
    pos = [(0, park), (FIRST, park)]
    ring = [(0, "scale:1"), (FIRST, "scale:1")]
    for a in atoms:
        sx, sy = site_xy(L, *a["s"])
        tx, ty = site_xy(L, *a["t"])
        if a["d"] >= 0.1:
            pos += [(a["arrive"], (sx, sy)), (a["pull0"], (sx, sy)), (a["pull1"], (tx, ty))]
            ring += [(a["arrive"], "scale:1"), (a["pull0"], "scale:.55"), (a["pull1"], "scale:.55"), (a["end"], "scale:1")]
        else:
            pos += [(a["pull0"], (sx, sy)), (a["pull1"], (tx, ty))]
            if ring[-1][1] == "scale:1":
                ring += [(a["arrive"], "scale:.7")]
    ring += [(S["done"], ring[-1][1]), (S["done"] + 0.3, "scale:1"), (T, "scale:1")]
    end = pos[-1][1]
    pos += [(S["done"] + 0.05, end), (S["done"] + 0.4, park), (T, park)]
    k_pos = kf([(t, f"translate:{fmt(x, 0)}px {fmt(y, 0)}px") for t, (x, y) in pos])
    k_ring = kf(ring)
    k_vis = kf([(0, "opacity:0"), (FIRST * 0.6, "opacity:1"), (S["done"] + 0.25, "opacity:1"),
                (S["done"] + 0.45, "opacity:0"), (T, "opacity:0")])
    tip = (f'<g class="tp" style="animation-name:{k_vis}"><g class="tq" style="animation-name:{k_pos}">'
           f'<g class="tr" style="animation-name:{k_ring}"><circle r="11"/>'
           f'<path d="M0-19v6m0 26v6m-19-19h6m26 0h6"/></g><circle class="td" r="1.6"/></g></g>')
    return "".join(out_atoms), "".join(trails), tip


def tip_trace(atoms, S, v, depth, tooth):
    """The tip's height over the loop as path data, time running right at v px/s from t = -PRE (y down: the
    lowered tip is `depth` lower; while it pulls, every hop of the atom is one tooth of a sawtooth: the tip
    sinks as it runs ahead of the atom, then jumps back up when the atom hops in under it)."""
    pre = 6.0
    d = [f"M{fmt(-pre * v)} 0"]
    t = -pre
    for a in atoms:
        hops = max(1, len(a["path"]) - 1)
        x0, x1 = a["pull0"] - 0.03 * a["d"], a["pull1"] + 0.03 * a["d"]
        dz = depth * min(1.0, a["d"] * v / 6)      # in the time-lapse the chart's pen can't follow in full
        d.append(f"h{fmt((x0 - t) * v)}l{fmt(0.03 * a['d'] * v)} {fmt(dz)}")
        span = (a["pull1"] - a["pull0"]) * v
        if span >= 6:
            n = min(hops, int(span / 1.6))
            d.append(f"l{fmt(span / n, 2)} {fmt(tooth)}v{fmt(-tooth)}" * n)
        else:
            d.append(f"h{fmt(span, 2)}")
        d.append(f"l{fmt(0.03 * a['d'] * v)} {fmt(-dz)}")
        t = x1
    d.append(f"H{fmt((S['T'] + 0.5) * v)}")
    return "".join(d)


def counter(c, x, y, size, times, total, kf, T, reset):
    """A three-digit counter of placed atoms ending at x (baseline y), counting up at `times`."""
    adv = text_path(MONO_M, "0", size)[1]
    h = size * 1.25
    strip = "".join(f'<path d="{rel(text_path(MONO_M, str(v), size)[0], 0, v * h)}"/>' for v in range(10))
    parts = []
    for p in range(3):
        unit = 10 ** (2 - p)
        stops = [(0, "translate:0;animation-timing-function:steps(1)")]
        cur = 0
        for i, t in enumerate(times):
            v = ((i + 1) // unit) % 10
            if v != cur:
                stops.append((t, f"translate:0 -{fmt(v * h, 2)}px;animation-timing-function:steps(1)"))
                cur = v
        stops += [(reset, "translate:0;animation-timing-function:steps(1)"), (T, "translate:0")]
        k = kf(stops)
        fv = (total // unit) % 10
        parts.append(f'<use href="#ds" x="{fmt(x - (3 - p) * adv, 2)}" class="dg" '
                     f'style="animation-name:{k};translate:0 -{fmt(fv * h, 2)}px"/>')
    defs = (f'<g id="ds">{strip}</g><clipPath id="dc"><rect x="{fmt(x - 3 * adv - 1, 2)}" y="{fmt(-size * 0.85, 2)}" '
            f'width="{fmt(3 * adv + 2, 2)}" height="{fmt(size * 1.1, 2)}"/></clipPath>')
    body = f'<g transform="translate(0 {fmt(y, 2)})" fill="{c["read"]}"><g clip-path="url(#dc)">{"".join(parts)}</g></g>'
    return defs, body, 3 * adv


# ---------------------------------------------------------------------------------------------------------
# The banner
# ---------------------------------------------------------------------------------------------------------
def atom_defs(c, R):
    """One atom: a soft shadow down and to the right, and a dome lit from the upper left."""
    st = "".join(f'<stop offset="{fmt(o, 2)}" stop-color="{col}"' + (f' stop-opacity="{fmt(op, 2)}"' if op < 1 else "")
                 + "/>" for o, col, op in c["atom"])
    sh = (f'<stop offset="0" stop-color="{c["shadow"]}" stop-opacity="{c["shadow_op"]}"/>'
          f'<stop offset=".55" stop-color="{c["shadow"]}" stop-opacity="{fmt(c["shadow_op"] * 0.45, 3)}"/>'
          f'<stop offset="1" stop-color="{c["shadow"]}" stop-opacity="0"/>')
    return (f'<radialGradient id="g" fx=".37" fy=".33">{st}</radialGradient>'
            f'<radialGradient id="s">{sh}</radialGradient>'
            f'<g id="A"><circle cx="{fmt(0.2 * R, 2)}" cy="{fmt(0.26 * R, 2)}" r="{fmt(1.12 * R, 2)}" fill="url(#s)"/>'
            f'<circle r="{fmt(R, 2)}" fill="url(#g)"/></g>')


def banner(theme, L, atoms, S, field):
    c = THEMES[theme]
    T, Hi, R = S["T"], L["H_img"], L["R"]
    kf = Keyframes(T)
    atoms_svg, trails_svg, tip = build_motion(L, atoms, S, kf)
    # The copper lattice, as a pattern of faint bumps.
    a, cw = L["a"], L["cw"]
    pw, ph_ = 2 * cw, a
    lr = 0.26 * a
    pat = (f'<pattern id="l" width="{fmt(pw, 3)}" height="{fmt(ph_, 3)}" patternUnits="userSpaceOnUse" '
           f'x="{fmt(L["x0"] % pw, 3)}" y="{fmt(L["y0"] % ph_, 3)}"><g fill="{c["lat"]}">'
           + "".join(f'<circle cx="{fmt(x, 2)}" cy="{fmt(y, 2)}" r="{fmt(lr, 2)}"/>'
                     for x, y in ((0, 0), (pw, 0), (0, ph_), (pw, ph_), (cw, ph_ / 2)))
           + "</g></pattern>")
    # The operator's template: a small cross on every site of the name, which the atoms then cover.
    e = 0.2 * L["sp"]
    marks = "".join(f"M{fmt(x - e)} {fmt(y)}h{fmt(2 * e)}m{fmt(-e)} {fmt(-e)}v{fmt(2 * e)}"
                    for x, y in (site_xy(L, *a["t"]) for a in atoms))
    template = f'<path class="tm" d="{marks}"/>'
    vc, vo = c["vig"]
    vig = (f'<radialGradient id="v" cx=".5" cy=".46" r=".72"><stop offset=".45" stop-color="{vc}" stop-opacity="0"/>'
           f'<stop offset="1" stop-color="{vc}" stop-opacity="{vo}"/></radialGradient>')
    # Readouts.
    fs, rd = 10.5, c["read"]
    wnm, hnm = W / L["px_nm"], Hi / L["px_nm"]
    head = "STM  Fe / Cu(111)  4 K"
    tl, tl_w = label(MONO, head, fs, 14, 21, rd, tracking=0.4)
    size_lbl, _ = label(MONO, f"{wnm:.1f} \u00d7 {hnm:.1f} nm", fs, W - 14, 21, rd, anchor="end", tracking=0.4)
    states = [("PULLING", FIRST * 0.6, S["done"] + 0.2), ("SCANNING", S["scan0"] - 0.1, S["hold"] + 0.1),
              ("TOPOGRAPH", S["hold"] + 0.1, S["out0"]), ("WARMING", S["out0"], S["T"] - REST * 0.6)]
    status = []
    for s_, a0, a1 in states:
        k = kf([(0, "opacity:0"), (a0, "opacity:0"), (a0 + 0.05, "opacity:1"), (a1, "opacity:1"),
                (a1 + 0.05, "opacity:0"), (T, "opacity:0")])
        p, _ = label(MONO_M, s_, fs, 14 + tl_w + 22, 21, None, tracking=0.9)
        status.append(f'<g class="st{" fin" if s_ == "TOPOGRAPH" else ""}" style="animation-name:{k}">{p}</g>')
    # The film's speed while the tip works: real time at first, then a time-lapse.
    sp_x = 14 + tl_w + 22 + max(text_path(MONO_M, s_, fs, tracking=0.9)[1] for s_, _, _ in states) + 16
    marks, f = [], 1
    for a in atoms:
        while D0 / a["d"] >= f * 0.999:
            marks.append((f, a["arrive"] - PH[0] * a["d"]))
            f *= 2
    for i, (f, t0) in enumerate(marks):
        t1 = marks[i + 1][1] if i + 1 < len(marks) else S["done"] + 0.2
        k = kf([(0, "opacity:0"), (max(0, t0 - 0.01), "opacity:0"), (t0, "opacity:1"), (t1, "opacity:1"),
                (t1 + 0.01, "opacity:0"), (T, "opacity:0")])
        p, _ = label(MONO, f"\u00d7{f}", fs, sp_x, 21, None, tracking=0.4)
        status.append(f'<g class="st sp" style="animation-name:{k}">{p}</g>')
    nm = next(v for v in (1, 2, 5, 10, 20) if v * L["px_nm"] >= 48)
    bl, by = nm * L["px_nm"], Hi - 15
    scale = (f'<path d="M14 {fmt(by, 2)}h{fmt(bl, 2)}M14 {fmt(by - 4, 2)}v8M{fmt(14 + bl, 2)} {fmt(by - 4, 2)}v8" '
             f'stroke="{rd}" stroke-width="1.4"/>')
    sl, _ = label(MONO, f"{nm} nm", fs, 14 + bl + 8, by + 3.6, rd, tracking=0.4)
    total = len(atoms)
    times = sorted(a["pull0"] + (a["pull1"] - a["pull0"]) * (1 - 0.5 / max(1, len(a["path"]) - 1)) for a in atoms)
    tot_lbl, tot_w = label(MONO_M, f"/{total:03d}", fs, W - 14, by + 3.6, rd, anchor="end", tracking=0.4)
    cdefs, cnt, cw_ = counter(c, W - 14 - tot_w, by + 3.6, fs, times, total, kf, T, S["out0"] + 0.6)
    at_lbl, at_w = label(MONO, "ATOMS", fs, W - 14 - tot_w - cw_ - 7, by + 3.6, c["read_dim"], anchor="end", tracking=0.9)
    # The tip's height, as a strip chart scrolling left (newest at the right edge).
    tw_, tv = 210.0, 80.0
    tx1 = W - 14 - tot_w - cw_ - 7 - at_w - 30
    tx0 = tx1 - tw_
    z_lbl, z_w = label(MONO, "Z", fs, tx0 - 9, by + 3.6, c["read_dim"], anchor="end", tracking=0.9)
    ty = by - 4.5
    k_tr = kf([(0, "translate:0"), (T, f"translate:{fmt(-T * tv)}px")])
    trace = (f'<clipPath id="tc"><rect x="{fmt(tx0)}" y="{fmt(ty - 3)}" width="{fmt(tw_)}" height="14"/></clipPath>'
             f'<g clip-path="url(#tc)"><path class="zt" style="animation-name:{k_tr}" transform="translate({fmt(tx1)} {fmt(ty)})" '
             f'd="{tip_trace(atoms, S, tv, 5.5, 2.4)}"/></g>'
             f'<path d="M{fmt(tx0)} {fmt(by + 6.5)}h{fmt(tw_)}" stroke="{c["read_dim"]}" stroke-opacity=".45"/>')

    # The rescan: a cover the colour of the bare surface slides down under the scan line and uncovers the
    # standing waves; they fade when the crystal is warmed.
    k_cover = kf([(0, "translate:0"), (S["scan0"], "translate:0"), (S["hold"], f"translate:0 {Hi}px"),
                  (T - 0.2, f"translate:0 {Hi}px"), (T - 0.19, "translate:0"), (T, "translate:0")])
    k_waves = kf([(0, "opacity:0"), (S["scan0"], "opacity:1"), (S["out0"], "opacity:1"),
                  (S["out0"] + 0.7, "opacity:0"), (T, "opacity:0")])
    k_line = kf([(0, "opacity:0;translate:0"), (S["scan0"], "opacity:0;translate:0"),
                 (S["scan0"] + 0.08, "opacity:1;translate:0 5px"),
                 (S["hold"] - 0.05, f"opacity:1;translate:0 {Hi - 5}px"),
                 (S["hold"], f"opacity:0;translate:0 {Hi}px"), (T, f"opacity:0;translate:0 {Hi}px")])

    text_y = Hi + 22
    dk, ph, band = footer(c, text_y)
    H = math.ceil(text_y + band + 2)
    role = CFG["role"]
    lab = NP.esc(f"{NAME}, written atom by atom with a scanning tunnelling microscope."
                 + (f" {NP.plain(role)}" if role else ""))
    anim = (f"animation-duration:{fmt(T, 2)}s;animation-timing-function:linear;animation-iteration-count:infinite;"
            f"animation-fill-mode:both")
    css = f"""
.at use,.pt path,.tp,.tq,.tr,.st,.dg,.cv,.wv,.sc,.zt{{{anim}}}
.zt{{fill:none;stroke:{c['tip']};stroke-width:1;stroke-linejoin:round}}
.pt path{{fill:none;stroke:{c['tip']};stroke-width:1.2;stroke-dasharray:1;opacity:0}}
.tp{{opacity:0}}.tr{{stroke:{c['tip']};fill:none;stroke-width:1.5}}.td,.st{{fill:{c['tip']}}}
.st{{opacity:0}}.st.fin{{opacity:1}}.sp{{fill:{c['read']}}}
.cv{{translate:0 {Hi}px}}.sc{{opacity:0}}.tm{{fill:none;stroke:{c['tip']};stroke-width:1;opacity:{c['tm_op']}}}
.ph{{visibility:hidden}}
{chr(10).join(kf.rules)}
@media (max-width:500px){{.dk,.ro,.lt{{visibility:hidden}}.ph{{visibility:visible}}.pt path{{stroke-width:2.6}}.tr{{stroke-width:3}}}}
@media (prefers-reduced-motion:reduce){{.at use,.pt path,.tp,.tq,.tr,.st,.dg,.cv,.wv,.sc,.zt{{animation:none!important}}}}
"""
    img = (f'<image class="wv" style="animation-name:{k_waves}" width="{W}" height="{Hi}" preserveAspectRatio="none" '
           f'href="data:image/webp;base64,{waves_webp(L, field, c)}"/>')
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {W} {H}" role="img" aria-label="{lab}">'
        f"<title>{lab}</title><defs>{atom_defs(c, R)}{pat}{vig}{cdefs}"
        f'<clipPath id="ic"><rect width="{W}" height="{Hi}"/></clipPath></defs><style>{css}</style>'
        f'<g clip-path="url(#ic)"><rect width="{W}" height="{Hi}" fill="{c["surface"]}"/>{img}'
        f'<rect class="cv" style="animation-name:{k_cover}" width="{W}" height="{Hi}" fill="{c["surface"]}"/>'
        f'<rect class="lt" width="{W}" height="{Hi}" fill="url(#l)" opacity="{c["lat_op"]}"/>'
        f'<rect width="{W}" height="{Hi}" fill="url(#v)"/>'
        f'{template}<g class="pt">{trails_svg}</g><g class="at">{atoms_svg}</g>{tip}'
        f'<g class="sc" style="animation-name:{k_line}"><rect y="-16" width="{W}" height="16" fill="{c["tip"]}" opacity=".06"/>'
        f'<rect y="-1" width="{W}" height="1.5" fill="{c["tip"]}" opacity=".9"/></g>'
        f'<g class="ro">{tl}{"".join(status)}{size_lbl}{scale}{sl}{z_lbl}{trace}{at_lbl}{cnt}{tot_lbl}</g>'
        f"</g>"
        f'<g class="dk">{dk}</g><g class="ph">{ph}</g>'
        "</svg>"
    )
    return svg, H


# ---------------------------------------------------------------------------------------------------------
# Buttons
# ---------------------------------------------------------------------------------------------------------
def link_svg(theme, text):
    c = THEMES[theme]
    size = 13
    h, pad, R = 32, 11, 7.5
    d, w, _, _ = text_path(MONO_M, text, size, tracking=0.3)
    tx = pad + 2 * R + 9
    Wb = math.ceil(tx + w + pad + 2)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wb}" height="{h}" viewBox="0 0 {Wb} {h}" role="img" '
        f'aria-label="{NP.esc(text)}"><defs>{atom_defs(c, R)}</defs>'
        f'<rect width="{Wb}" height="{h}" rx="3" fill="{c["surface"]}"/>'
        f'<use href="#A" x="{fmt(pad + R, 2)}" y="{fmt(h / 2 - 0.5, 2)}"/>'
        f'<path fill="{c["ink"]}" d="{rel(d, tx, h / 2 + 4.6)}"/>'
        f'<path d="M{fmt(tx)} {h - 7.5}h{fmt(w, 2)}" stroke="{c["tip"]}" stroke-opacity=".75"/>'
        "</svg>"
    )


def main():
    L, atoms = plan()
    S = schedule(atoms)
    field = wave_field(L, atoms)
    H = 0
    for theme in ("dark", "light"):
        svg, H = banner(theme, L, atoms, S, field)
        NP.write(theme, svg)
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"]))
    hops = sum(len(a["path"]) - 1 for a in atoms)
    print(f"{NAME}: {len(atoms)} atoms, {hops} hops, atom every {L['sp']:.1f} px, lattice {L['a']:.2f} px, {W} x {H} (image {L['H_img']}); "
          f"first move at {FIRST:.2f} s, fastest move {S['dmin'] * 1000:.0f} ms, name complete at {S['done']:.2f} s, "
          f"rescan {S['scan0']:.2f}-{S['hold']:.2f} s, atoms scatter at {S['out0']:.2f} s (loop {S['T']:g} s)")


if __name__ == "__main__":
    main()
