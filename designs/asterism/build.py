#!/usr/bin/env python3
"""Asterism: a name charted as a new asterism on a plate from a star atlas.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs asterism

Every letter of the name is a stick figure of a few stars (an asterism is a star pattern that isn't one of the
88 official constellations). The stars are drawn the way an atlas draws them: dots sized by magnitude, tinted by
spectral type in the dark theme, the brightest ones Bayer-lettered alpha, beta, gamma... The plate has a conic
RA/Dec graticule with scale ticks, a Milky Way (a glow in the dark theme, printed isophotes in the light one),
faint field stars and deep-sky symbols. On load the constellation lines join the stars one after another like
connect-the-dots, each star lighting up as it is reached, and the finished figure glows; then the stars
scintillate and now and then a meteor crosses the plate. All vector (plus one small static WebP for the dark
sky's glow), CSS keyframes. Below 420 px wide the plate gets shorter, the lines and stars bolder, the small labels
go and the role is set larger.
"""
import base64
import hashlib
import io
import math
import random

import numpy as np
from PIL import Image

import nameplate as NP
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from nptext import _shape, measure, rich_lines

CFG = NP.config()
NAME = CFG["name"]
SEED = int(hashlib.sha256(NAME.encode("utf8")).hexdigest()[:12], 16)

SERIF = NP.font("Brygada1918", "Brygada1918[wght].ttf")
SERIF_IT = NP.font("Brygada1918", "Brygada1918-Italic[wght].ttf")

W = 846
PH = 312  # plate height (desktop)
BAND = 15  # top and bottom bands of the plate frame (RA ticks and hours)
SIDE = 6  # left and right bands (degree ticks)
CAP_GAP = 14  # plate to the caption's cap height
PAD = 6  # under the caption's last descender
DRAW_SPEED = 950.0  # px per second of constellation line
T0 = 0.5  # first line starts

THEMES = {
    "dark": dict(
        plate="#0a1222", band="#0c1527", frame="#4d628c", tick="#647ca9", label="#91a5cc",
        grid="#86a6e0", grid_a=0.22, line="#a9c7ff", line_a=0.8, halo=None,
        greek="#a3b8e2", text="#e6edf3", muted="#8b949e", emph="#a9c7ff",
        gal="#f29a92", clu="#ecd47c", neb="#86d9ad", meteor="#ffffff", ring="#bcd3ff",
        tints=["#c4d4ff", "#dfe7ff", "#f6f8ff", "#fff5e4", "#ffe0bb", "#ffc49c"],
    ),
    "light": dict(
        plate="#fbfaf5", band="#f3f0e6", frame="#1f2328", tick="#3a4250", label="#3a4250",
        grid="#4f86cf", grid_a=0.3, line="#2b5fae", line_a=0.92, halo="#fbfaf5",
        greek="#24324d", text="#1f2328", muted="#59636e", emph="#2b5fae",
        gal="#c8423a", clu="#b98b0b", neb="#2a9460", meteor="#1f2328", ring="#2b5fae",
        tints=None,
    ),
}


def fmt(v, n=1):
    s = f"{v:.{n}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# ---- the star alphabet ---------------------------------------------------------------------------------
# Each letter: (width, [polyline, ...]) in units with the cap height 10, y down (0 = cap top, 10 = baseline).
# Points shared by polylines are one star. A polyline of one point is a lone star.
def _g(w, *lines):
    return (w, [[tuple(float(v) for v in p.split(",")) for p in l.split()] for l in lines])


ALPHA = {
    "A": _g(7.2, "0,10 1.37,6.2 3.6,0 5.83,6.2 7.2,10", "1.37,6.2 5.83,6.2"),
    "B": _g(5.8, "0,10 0,4.8 0,0", "0,0 3.9,0.2 5.0,2.4 4.1,4.8 0,4.8", "4.1,4.8 5.8,7.4 4.4,9.8 0,10"),
    "C": _g(6.2, "6.2,1.6 3.4,0 0.5,2.4 0.5,7.6 3.4,10 6.2,8.4"),
    "D": _g(6.6, "0,10 0,0", "0,0 4,0.5 6.6,3.6 6.6,6.4 4,9.5 0,10"),
    "E": _g(5.8, "5.6,0 0,0 0,5 0,10 5.8,10", "0,5 4.6,5"),
    "F": _g(5.6, "5.6,0 0,0 0,5 0,10", "0,5 4.5,5"),
    "G": _g(6.6, "6.2,1.6 3.4,0 0.5,2.4 0.5,7.6 3.4,10 6.6,8.6 6.6,5.8 3.8,5.8"),
    "H": _g(6.0, "0,0 0,5 0,10", "6,0 6,5 6,10", "0,5 6,5"),
    "I": _g(0.0, "0,0 0,5 0,10"),
    "J": _g(5.0, "5,0 5,7.4 3.7,9.7 1.2,9.6 0,7.8"),
    "K": _g(6.0, "0,0 0,6.2 0,10", "5.8,0 2.0,4.06 0,6.2", "2.0,4.06 6,10"),
    "L": _g(5.2, "0,0 0,5 0,10 5.2,10"),
    "M": _g(7.6, "0,10 0,0 3.8,7 7.6,0 7.6,10"),
    "N": _g(6.2, "0,10 0,0 6.2,10 6.2,0"),
    "O": _g(7.6, "3.8,0 0.5,2.5 0.5,7.5 3.8,10 7.1,7.5 7.1,2.5 3.8,0"),
    "P": _g(5.6, "0,10 0,5.4 0,0", "0,0 4.2,0.3 5.6,2.7 4.2,5.1 0,5.4"),
    "Q": _g(7.6, "3.8,0 0.5,2.5 0.5,7.5 3.8,10 7.1,7.5 7.1,2.5 3.8,0", "4.6,7.2 7.6,10.8"),
    "R": _g(6.0, "0,10 0,5.4 0,0", "0,0 4.2,0.3 5.6,2.7 4.2,5.1 0,5.4", "4.2,5.1 6,10"),
    "S": _g(5.8, "5.8,1.6 3.0,0 0.3,1.9 0.8,4.0 5.2,6.0 5.8,8.2 3.0,10 0,8.4"),
    "T": _g(6.4, "0,0 3.2,0 6.4,0", "3.2,0 3.2,5 3.2,10"),
    "U": _g(6.2, "0,0 0,7 1.6,9.7 4.6,9.7 6.2,7 6.2,0"),
    "V": _g(6.8, "0,0 1.7,5 3.4,10 5.1,5 6.8,0"),
    "W": _g(9.2, "0,0 2.2,10 4.6,2.6 7.0,10 9.2,0"),
    "X": _g(6.2, "0,0 3.1,5 6.2,10", "6.2,0 3.1,5 0,10"),
    "Y": _g(6.4, "0,0 3.2,4.8", "6.4,0 3.2,4.8 3.2,10"),
    "Z": _g(6.0, "0,0 6,0 0,10 6,10"),
    "0": _g(6.4, "3.2,0 0.4,2.5 0.4,7.5 3.2,10 6,7.5 6,2.5 3.2,0"),
    "1": _g(2.6, "0,2.2 2.6,0 2.6,5 2.6,10"),
    "2": _g(5.6, "0.2,2.2 2.6,0 5.2,1.4 5.2,3.8 0,10 5.6,10"),
    "3": _g(5.6, "0.2,1.2 3,0 5.2,1.8 2.4,4.8 5.6,7.2 3,10 0,8.8"),
    "4": _g(6.0, "4.4,10 4.4,6.8 4.4,0 0,6.8 6,6.8"),
    "5": _g(5.6, "5.4,0 0.6,0 0.2,4.4 3.4,3.8 5.6,6.4 3.4,10 0,9"),
    "6": _g(5.6, "5,0.8 2.6,0 0.2,4 0.6,8.6 3,10 5.4,8.4 4.8,5.4 2.4,4.8 0.4,6"),
    "7": _g(5.8, "0,0 5.8,0 2,10"),
    "8": _g(5.8, "2.9,4.8 0.6,3.2 1,0.6 2.9,0 4.9,0.6 5.3,3.2 2.9,4.8 0.2,7 1,9.6 2.9,10 4.9,9.6 5.8,7 2.9,4.8"),
    "9": _g(5.6, "0.6,9.2 3,10 5.6,6 5.2,1.4 3,0 0.6,1.6 1.2,4.6 3.6,5.2 5.6,4"),
    "-": _g(3.2, "0,5.6 3.2,5.6"),
    "'": _g(0.0, "0,0 0,2.4"),
    ".": _g(0.0, "0,10"),
    ",": _g(0.6, "0.6,9.6 0,11.4"),
}
TRACK = 3.7  # units between letters
WORD = 7.0  # units for a space
LEAD = 5.2  # units between rows (cap bottom to the next cap top)


def _accent(mark, cx):
    if mark == "acute":
        return [[(cx - 0.8, -1.4), (cx + 1.0, -3.4)]]
    if mark == "grave":
        return [[(cx + 0.8, -1.4), (cx - 1.0, -3.4)]]
    if mark == "circumflex":
        return [[(cx - 1.6, -1.4), (cx, -3.2), (cx + 1.6, -1.4)]]
    if mark == "caron":
        return [[(cx - 1.6, -3.2), (cx, -1.4), (cx + 1.6, -3.2)]]
    if mark == "diaeresis":
        return [[(cx - 1.3, -2.0)], [(cx + 1.3, -2.0)]]
    if mark == "ring":
        return [[(cx, -3.6), (cx - 1.1, -1.6), (cx + 1.1, -1.6), (cx, -3.6)]]
    if mark == "tilde":
        return [[(cx - 2.0, -1.8), (cx - 0.7, -3.0), (cx + 0.7, -1.8), (cx + 2.0, -3.0)]]
    if mark == "macron":
        return [[(cx - 1.6, -2.2), (cx + 1.6, -2.2)]]
    if mark == "cedilla":
        return [[(cx, 10.0), (cx + 0.6, 11.6), (cx - 0.6, 12.6)]]
    return [[(cx, -2.2)]]


def glyphs_for(text):
    """[(width, polylines)] for each character of one line; None for a space."""
    out = []
    for ch in text:
        if ch.isspace():
            out.append(None)
            continue
        for base, marks in NP.accents(ch):
            for b in (base.upper() or "?"):
                w, lines = ALPHA.get(b) or _g(0.0, "0,6")
                lines = [list(l) for l in lines]
                for m in marks:
                    lines += _accent(m, w / 2)
                out.append((w, lines))
                marks = []
    return out


# ---- layout of the asterism ---------------------------------------------------------------------------------
def _rows(texts):
    rows = []
    for text in texts:
        x, letters = 0.0, []
        for g in glyphs_for(text):
            if g is None:
                x += WORD - TRACK
                continue
            w, lines = g
            letters.append((x, lines))
            x += w + TRACK
        rows.append((letters, x - TRACK))
    return rows


def _unit(rows, box):
    x0, y0, x1, y1 = box
    tall = len(rows) * 10 + (len(rows) - 1) * LEAD
    return min((x1 - x0) / max(r[1] for r in rows), (y1 - y0) / tall, 13.0), tall


def build_asterism(rng, box):
    """Stars and segments of the name, fitted into box = (x0, y0, x1, y1) in px: on one row or two, whichever
    draws it larger."""
    rows = _rows([NAME])
    if len(NAME.split()) > 1:
        two = _rows(NP.split_two(NAME))
        if _unit(two, box)[0] > _unit(rows, box)[0]:
            rows = two
    x0, y0, x1, y1 = box
    u, tall = _unit(rows, box)
    top = (y0 + y1) / 2 - tall * u / 2
    stars, segs, letters_out = [], [], []
    index = {}
    for ri, (letters, rw) in enumerate(rows):
        left = (x0 + x1) / 2 - rw * u / 2
        base_y = top + ri * (10 + LEAD) * u
        for li, (lx, lines) in enumerate(letters):
            ids_letter, polys = [], []
            for line in lines:
                ids = []
                for (px, py) in line:
                    key = (ri, li, round(px, 2), round(py, 2))
                    if key not in index:
                        jx, jy = rng.uniform(-0.22, 0.22), rng.uniform(-0.22, 0.22)
                        index[key] = len(stars)
                        stars.append(dict(x=left + (lx + px + jx) * u, y=base_y + (py + jy) * u, deg=0, letter=len(letters_out)))
                        ids_letter.append(index[key])
                    ids.append(index[key])
                polys.append(ids)
            for ids in polys:
                for a, b in zip(ids, ids[1:]):
                    if a != b:
                        segs.append([a, b])
                        stars[a]["deg"] += 1
                        stars[b]["deg"] += 1
            letters_out.append(dict(polys=polys, stars=ids_letter, row=ri))
    return stars, segs, letters_out, u


def magnitudes(rng, stars, letters):
    for s in stars:
        m = rng.triangular(1.7, 4.2, 3.0)
        if s["deg"] >= 3:
            m -= 0.6
        elif s["deg"] == 0:
            m = rng.uniform(3.3, 4.0)
        s["mag"] = max(0.5, m)
    order = list(range(len(letters)))
    rng.shuffle(order)
    for li in order[: max(2, len(letters) // 4)]:  # a few really bright ones, one per letter at most
        cand = [i for i in letters[li]["stars"] if stars[i]["deg"] >= 1]
        if cand:
            stars[rng.choice(cand)]["mag"] = rng.uniform(0.1, 1.2)


def star_r(m):
    return 0.6 + 4.6 * max(0.0, (7.5 - m) / 7.5) ** 2.2


def tint_of(rng):
    return rng.choices(range(6), weights=[1.4, 2.4, 3.0, 2.2, 1.4, 0.8])[0]


def timeline(stars, letters):
    """Drawing order: letter by letter at a steady beat (a letter may start before the last one is done), its
    polylines one after another at a steady pen speed. Sets each segment's start and duration and each star's
    'lit' time. Returns the segments in drawing order and the time the last line is done."""
    step = min(0.3, 4.4 / max(1, len(letters)))
    order, end = [], T0
    for li, L in enumerate(letters):
        t = T0 + li * step
        for ids in L["polys"]:
            stars[ids[0]].setdefault("lit", t)
            for a, b in zip(ids, ids[1:]):
                A, B = stars[a], stars[b]
                dur = max(0.05, math.hypot(B["x"] - A["x"], B["y"] - A["y"]) / DRAW_SPEED)
                order.append(dict(a=a, b=b, t=t, dur=dur))
                t += dur
                B.setdefault("lit", t)
            t += 0.03
        end = max(end, t)
    for s in stars:
        s.setdefault("lit", T0)
    return order, end


# ---- projection and graticule -----------------------------------------------------------------------------
class Chart:
    """Equidistant conic projection with one standard parallel (the plate's centre), north up, east to the left."""

    def __init__(self, ra0, dec0, s, cx, cy):
        self.ra0, self.p0 = math.radians(ra0), math.radians(dec0)
        self.R = s * 180 / math.pi
        self.n = math.sin(self.p0)
        self.rho0 = self.R / math.tan(self.p0)
        self.px, self.py = cx, cy - self.rho0  # the pole

    def rho(self, dec):
        return self.R * (1 / math.tan(self.p0) + self.p0 - math.radians(dec))

    def th(self, ra):
        return self.n * (math.radians(ra) - self.ra0)

    def xy(self, ra, dec):
        th, r = self.th(ra), self.rho(dec)
        return self.px - r * math.sin(th), self.py + r * math.cos(th)

    def dec_at(self, y):
        return math.degrees(self.p0 + 1 / math.tan(self.p0) - (y - self.py) / self.R)

    def ra_at(self, x, y):
        return math.degrees(math.atan2(self.px - x, y - self.py) / self.n + self.ra0)


def graticule(ch, x0, y0, x1, y1):
    """Dec arcs every 5 degrees, RA lines every 30 minutes, small ticks on them; where they meet the frame."""
    arcs, lines, ticks = [], [], []
    edge_ra, edge_dec = [], []
    dmin = math.floor(ch.dec_at(y1 + 40) / 5) * 5
    dmax = math.ceil(ch.dec_at(y0 - 40) / 5) * 5
    ra_lo, ra_hi = ch.ra_at(x1 + 60, y1), ch.ra_at(x0 - 60, y1)
    for d in range(int(dmin), int(dmax) + 1, 5):
        r = ch.rho(d)
        xa, xb = x0 - 6, x1 + 6
        ya = ch.py + math.sqrt(max(0, r * r - (ch.px - xa) ** 2))
        yb = ch.py + math.sqrt(max(0, r * r - (ch.px - xb) ** 2))
        arcs.append(f"M{fmt(xa)} {fmt(ya)}A{fmt(r)} {fmt(r)} 0 0 0 {fmt(xb)} {fmt(yb)}")
        for xe in (x0, x1):
            ye = ch.py + math.sqrt(max(0, r * r - (ch.px - xe) ** 2))
            edge_dec.append((xe, ye, d, True))
        m = math.floor(ra_lo / 2.5) - 1
        while m * 2.5 < ra_hi + 2.5:
            x, y = ch.xy(m * 2.5, d)
            if x0 + 2 < x < x1 - 2 and y0 + 2 < y < y1 - 2 and m % 3:
                th = ch.th(m * 2.5)
                rx, ry = -math.sin(th), math.cos(th)
                L = 2.2
                ticks.append(f"M{fmt(x - rx * L)} {fmt(y - ry * L)}L{fmt(x + rx * L)} {fmt(y + ry * L)}")
            m += 1
    for dd in range(int(dmin), int(dmax) + 1):  # degree ticks on the left and right frame
        r = ch.rho(dd)
        for xe in (x0, x1):
            ye = ch.py + math.sqrt(max(0, r * r - (ch.px - xe) ** 2))
            if dd % 5:
                edge_dec.append((xe, ye, dd, False))
    h = math.floor(ra_lo / 7.5) * 7.5
    while h <= ra_hi + 7.5:
        xa, ya = ch.xy(h, dmax + 8)
        xb, yb = ch.xy(h, dmin - 8)
        lines.append(f"M{fmt(xa)} {fmt(ya)}L{fmt(xb)} {fmt(yb)}")
        for dd in range(int(dmin), int(dmax) + 1):
            if dd % 5 == 0:
                continue
            x, y = ch.xy(h, dd)
            if x0 + 2 < x < x1 - 2 and y0 + 2 < y < y1 - 2:
                th = ch.th(h)
                tx, ty = math.cos(th), math.sin(th)
                ticks.append(f"M{fmt(x - tx * 2)} {fmt(y + ty * 2)}L{fmt(x + tx * 2)} {fmt(y - ty * 2)}")
        h += 7.5
    # RA ticks on the top and bottom frame: every 10 minutes
    m = math.floor(ra_lo / 2.5) - 1
    while m * 2.5 <= ra_hi + 2.5:
        ra = m * 2.5
        for yy, where in ((y0, "t"), (y1, "b")):
            r = yy - ch.py
            # point on the RA line at height yy: x = px - (y-py) tan(th)
            th = ch.th(ra)
            xx = ch.px - r * math.tan(th)
            if x0 < xx < x1:
                edge_ra.append((xx, yy, where, ra, th))
        m += 1
    return "".join(arcs), "".join(lines), "".join(ticks), edge_ra, edge_dec


# ---- geometry helpers -----------------------------------------------------------------------------------
def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0 if L2 == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


class Obstacles:
    def __init__(self, stars, segs):
        self.pts = [(s["x"], s["y"], star_r(s["mag"])) for s in stars]
        self.segs = [(stars[a]["x"], stars[a]["y"], stars[b]["x"], stars[b]["y"]) for a, b in segs]
        self.extra = []  # (x, y, r): other things placed so far

    def dist(self, x, y):
        d = 1e9
        for (sx, sy, r) in self.pts:
            d = min(d, math.hypot(x - sx, y - sy) - r)
        for (ax, ay, bx, by) in self.segs:
            d = min(d, seg_dist(x, y, ax, ay, bx, by))
        for (sx, sy, r) in self.extra:
            d = min(d, math.hypot(x - sx, y - sy) - r)
        return d


# ---- the Milky Way --------------------------------------------------------------------------------------
def milky_field(rng, w, h, scale, ph):
    """Density of the Milky Way on a w x h grid (one cell = `scale` px): a curved band with clumps and a rift."""
    yy, xx = np.mgrid[0:h, 0:w].astype(float)
    xx, yy = xx * scale, yy * scale
    ang = math.radians(rng.uniform(16, 26) * rng.choice([1, -1]))
    cx, cy = W * rng.uniform(0.6, 0.74), ph * 0.52
    ph1 = rng.uniform(0, 6)
    seed = rng.randrange(1 << 30)
    ux, uy = math.cos(ang), math.sin(ang)
    along = (xx - cx) * ux + (yy - cy) * uy
    across = -(xx - cx) * uy + (yy - cy) * ux
    across = across - 0.0004 * along ** 2
    width = 74 + 20 * np.sin(along / 150 + ph1)
    band = np.exp(-(across / width) ** 2)
    noise = np.zeros_like(xx)
    nr = np.random.default_rng(seed)
    amp = 1.0
    for octave in range(5):
        f = 1 / (190 / 2 ** octave)
        p = nr.uniform(0, 2 * math.pi, 4)
        noise += amp * np.sin(xx * f * 1.3 + p[0] + np.sin(yy * f + p[1])) * np.sin(yy * f * 1.7 + p[2] + np.cos(xx * f * 0.8 + p[3]))
        amp *= 0.55
    noise = (noise - noise.min()) / (noise.max() - noise.min())
    dens = band * (0.3 + 1.0 * noise)
    rift = np.exp(-((across + 14 * np.sin(along / 95)) / 10) ** 2) * (0.45 + 0.55 * np.sin(along / 70 + 1))
    return dens * (1 - 0.6 * np.clip(rift, 0, 1))


def mw_rng():
    return random.Random(SEED + 101)


def dark_sky_webp(ph):
    """The dark plate's sky (navy, the Milky Way's glow, a faint emission nebula, unresolved star dust) as one
    small static WebP."""
    w, h = W, ph
    rng = random.Random(SEED + 202)
    dens = np.clip(milky_field(mw_rng(), w, h, 1, ph), 0, 1.3)
    yy, xx = np.mgrid[0:h, 0:w].astype(float)
    base = np.array([7, 12, 25], float)
    lift = np.array([8, 14, 28], float)
    vign = np.clip(1 - (((xx - w / 2) / (w * 0.62)) ** 2 + ((yy - h / 2) / (h * 1.1)) ** 2), 0, 1)
    img = base + lift * vign[..., None]
    cool, warm = np.array([78, 102, 170], float), np.array([176, 160, 150], float)
    mix = np.clip((dens - 0.45) * 1.4, 0, 1)[..., None]
    img = img + (cool * (1 - mix) + warm * mix) * (0.42 * dens ** 1.6)[..., None]
    # a faint red emission nebula somewhere along the band (H-alpha)
    iy, ix = np.unravel_index(np.argmax(dens * (0.6 + 0.4 * np.sin(xx / 97 + rng.uniform(0, 6)))), dens.shape)
    blob = np.exp(-(((xx - ix) / 46) ** 2 + ((yy - iy) / 30) ** 2))
    wisp = 0.5 + 0.5 * np.sin(xx / 13 + np.sin(yy / 9) * 2.2) * np.sin(yy / 11 + xx / 31)
    img = img + np.array([120, 34, 62], float) * (0.34 * blob * (0.55 + 0.45 * wisp))[..., None]
    nr = np.random.default_rng(SEED % (1 << 30))
    n = 9000
    px = nr.uniform(0, w - 1, n * 3)
    py = nr.uniform(0, h - 1, n * 3)
    keep = nr.uniform(0, 1, n * 3) < (0.08 + 0.92 * np.clip(dens[py.astype(int), px.astype(int)], 0, 1))
    px, py = px[keep][:n], py[keep][:n]
    lum = nr.uniform(0, 1, len(px)) ** 3.2 * 95 + 10
    dust = np.zeros((h, w))
    np.add.at(dust, (py.astype(int), px.astype(int)), lum)
    img = img + np.array([0.86, 0.92, 1.0]) * dust[..., None]
    img = np.clip(img, 0, 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, "WEBP", quality=72, method=6)
    return base64.b64encode(buf.getvalue()).decode()


def isophotes(ph):
    """The printed Milky Way of the light plate: three nested isophote levels as filled paths."""
    from scipy.ndimage import gaussian_filter
    from skimage.measure import find_contours

    S = 3
    w, h = W // S + 2, ph // S + 2
    dens = gaussian_filter(milky_field(mw_rng(), w, h, S, ph), 1.3)
    dens = np.pad(dens, 1, constant_values=0)
    out = []
    for level in (0.2, 0.4, 0.62):
        parts = []
        for c in find_contours(dens, level):
            if len(c) < 10:
                continue
            pts = [((p[1] - 1) * S, (p[0] - 1) * S) for p in c[::2]]
            parts.append("M" + "L".join(f"{fmt(x)} {fmt(y)}" for x, y in pts) + "Z")
        out.append("".join(parts))
    return out


def density_sampler(ph):
    S = 6
    w, h = W // S + 1, ph // S + 1
    dens = milky_field(mw_rng(), w, h, S, ph)

    def f(x, y):
        i, j = int(min(h - 1, max(0, y / S))), int(min(w - 1, max(0, x / S)))
        return float(dens[i, j])
    return f


# ---- text: every glyph defined once in <defs>, placed with <use> -------------------------------------------
# All text is Brygada 1918 at one weight, so a glyph drawn once serves every size (captions, labels, ticks).
GS = 40.0  # glyphs are defined at this size, rounded to 0.1, and scaled into place
WGHT = {"wght": 460}
_defs = {}


def _glyph_id(fontfile, gname, tt, upem, gs=GS):
    key = (fontfile, gname)
    if key not in _defs:
        pen = SVGPathPen(tt.getGlyphSet(), ntos=lambda v: fmt(v, 1))
        k = gs / upem
        tt.getGlyphSet()[gname].draw(TransformPen(pen, (k, 0, 0, -k, 0, 0)))
        _defs[key] = (f"q{len(_defs)}", rel(pen.getCommands()))
    return _defs[key][0] if _defs[key][1] else None


def rel(d):
    """An absolute SVG path (M L H V Q C Z, 0.1 precision) rewritten with relative commands: shorter numbers."""
    import re

    toks = re.findall(r"[MLHVQCZ]|-?\d*\.?\d+", d)
    out, i, cmd = [], 0, None
    cx = cy = sx = sy = 0  # in tenths
    arity = {"M": 2, "L": 2, "H": 1, "V": 1, "Q": 4, "C": 6, "Z": 0}

    def num(v):
        t = fmt(v / 10, 1)
        return t[1:] if t.startswith("0.") else ("-" + t[2:] if t.startswith("-0.") else t)
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd == "Z":
                out.append("z")
                cx, cy = sx, sy
                continue
        n = arity[cmd]
        vals = [round(float(v) * 10) for v in toks[i:i + n]]
        i += n
        if cmd in "ML":
            dx, dy = vals[0] - cx, vals[1] - cy
            out.append(f"{cmd.lower()}{num(dx)} {num(dy)}")
            cx, cy = vals
            if cmd == "M":
                sx, sy = cx, cy
                cmd = "L"
        elif cmd == "H":
            out.append(f"h{num(vals[0] - cx)}")
            cx = vals[0]
        elif cmd == "V":
            out.append(f"v{num(vals[0] - cy)}")
            cy = vals[0]
        else:
            rel_ = [v - (cx if k % 2 == 0 else cy) for k, v in enumerate(vals)]
            out.append(cmd.lower() + " ".join(num(v) for v in rel_))
            cx, cy = vals[-2], vals[-1]
    return "".join(out).replace(" -", "-")


def label_defs():
    return "".join(f'<path id="{gid}" d="{d}"/>' for (gid, d) in _defs.values() if d)


def _run(text, italic, size, x_px, gs=GS):
    """<use>s for one run, in gs units of a group scaled by size / gs. Returns (uses, end x in px)."""
    fontfile = SERIF_IT if italic else SERIF
    buf, tt, upem = _shape(fontfile, text, WGHT)
    order = tt.getGlyphOrder()
    k = gs / upem
    xu = x_px * gs / size
    out = []
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        gid = _glyph_id(fontfile, order[info.codepoint], tt, upem, gs)
        if gid:
            out.append(f'<use href="#{gid}" x="{fmt(xu + pos.x_offset * k)}"/>')
        xu += pos.x_advance * k
    return "".join(out), xu * size / gs


def word_uses(text, size, italic, x, y, fill=None):
    """A label at (x, y) (baseline). Returns (svg, end x)."""
    uses, end = _run(text, italic, size, 0.0)
    f = f' fill="{fill}"' if fill else ""
    return f'<g transform="translate({fmt(x)} {fmt(y)}) scale({size / GS:.4g})"{f}>{uses}</g>', x + end


def wwidth(text, size, italic):
    return measure(SERIF_IT if italic else SERIF, text, size, variations=WGHT)


def runs_svg(runs, size, fills):
    """One line of [(text, emphasised)] runs at baseline 0, x from 0. Returns svg in GS units."""
    out, x = [], 0.0
    for text, emph in runs:
        uses, x = _run(text, emph, size, x)
        f = fills.get(emph)
        out.append(f'<g fill="{f}">{uses}</g>' if f else uses)
    return "".join(out)


GREEK = "αβγδεζηθικλμνξοπρστυφχψω"
FONTS = {False: SERIF, True: SERIF_IT}
VARS = {False: WGHT, True: WGHT}


def caption(theme, size, before_size, max_w, align="left"):
    """Role and 'before' lines. Returns (svg, height) from the first cap top (y = 0) to the last descender."""
    c = THEMES[theme]
    out, base, last = [], None, 0
    k = f"{size / GS:.4g}"
    if CFG["role"]:
        spans = [(t.replace(" ", "\u00a0") if e and len(t) <= 24 else t, e) for t, e in NP.spans(CFG["role"])]  # keep a short emphasis on one line
        for line, w in rich_lines(spans, FONTS, size, max_w, variations=VARS):
            svg = runs_svg(line, size, {True: c["emph"]})
            base = size * 0.69 if base is None else base + size * 1.27
            x = 0 if align == "left" else (W - w) / 2
            out.append(f'<g transform="translate({fmt(x, 2)} {fmt(base, 2)}) scale({k})" fill="{c["text"]}">{svg}</g>')
        last = size
    if CFG["before"] and before_size:
        bf = {False: SERIF_IT, True: SERIF_IT}
        kb = f"{before_size / GS:.4g}"
        for n, (line, w) in enumerate(rich_lines(NP.spans(CFG["before"]), bf, before_size, max_w, variations=VARS)):
            svg = runs_svg([(t, True) for t, _ in line], before_size, {})
            if base is None:
                base = before_size * 0.69
            else:
                base += before_size * 1.4 if n else size * 0.3 + before_size * 1.25
            x = 0 if align == "left" else (W - w) / 2
            out.append(f'<g transform="translate({fmt(x, 2)} {fmt(base, 2)}) scale({kb})" fill="{c["muted"]}">{svg}</g>')
        last = before_size
    return "".join(out), (base + 0.24 * last if out else 0.0)


# ---- the scene (theme independent) ----------------------------------------------------------------------
def compose():
    rng = random.Random(SEED)
    x0, y0, x1, y1 = SIDE, BAND, W - SIDE, PH - BAND
    stars, segs, letters, u = build_asterism(rng, (x0 + 46, y0 + 26, x1 - 46, y1 - 24))
    magnitudes(rng, stars, letters)
    for s in stars:
        s["tint"] = tint_of(rng)
    order, t_end = timeline(stars, letters)
    obs = Obstacles(stars, segs)

    ra0 = rng.uniform(0, 360)
    dec0 = rng.uniform(16, 34)
    ch = Chart(ra0, dec0, 12.5, W / 2, PH / 2)
    grid = graticule(ch, x0, y0, x1, y1)

    # field stars
    dens = density_sampler(PH)
    field = []
    lo, hi = 3.3, 7.4
    a, b = 10 ** (0.42 * lo), 10 ** (0.42 * hi)
    tries = 0
    while len(field) < 470 and tries < 20000:
        tries += 1
        x, y = rng.uniform(x0 + 3, x1 - 3), rng.uniform(y0 + 3, y1 - 3)
        if rng.random() > 0.3 + 0.7 * min(1, dens(x, y)):
            continue
        m = math.log10(a + rng.random() * (b - a)) / 0.42
        r = star_r(m)
        need = 22 if m < 4.0 else (9 if m < 5.2 else 4.5)
        if obs.dist(x, y) < need + r:
            continue
        if any(math.hypot(x - f["x"], y - f["y"]) < f["r"] + r + 2.5 for f in field if f["m"] < 5.5):
            continue
        field.append(dict(x=x, y=y, m=m, r=r, tint=tint_of(rng)))
    # deep-sky objects in the emptiest places
    dsos = []
    kinds = ["gal", "gal", "oc", "gc", "pn", "neb", "gal", "oc"]
    rng.shuffle(kinds)
    for kind in kinds[:6]:
        best = None
        for _ in range(260):
            x, y = rng.uniform(x0 + 26, x1 - 40), rng.uniform(y0 + 18, y1 - 18)
            d = obs.dist(x, y)
            d = min(d, min((math.hypot(x - f["x"], y - f["y"]) - f["r"] for f in field if f["m"] < 4.6), default=99))
            if best is None or d > best[0]:
                best = (d, x, y)
        d, x, y = best
        if d < 24:
            continue
        size = rng.uniform(5, 9) if kind != "neb" else rng.uniform(7, 11)
        dsos.append(dict(kind=kind, x=x, y=y, s=size, a=rng.uniform(-70, 70), e=rng.uniform(0.3, 0.6), num=rng.randrange(1000, 7900)))
        obs.extra.append((x, y, size + 18))

    # Bayer letters for the brightest star of each letter, then the next brightest overall
    named = []
    for L in letters:
        cand = sorted((i for i in L["stars"] if stars[i]["deg"] >= 1), key=lambda i: stars[i]["mag"])
        if cand:
            named.append(cand[0])
    rest = sorted((i for i, s in enumerate(stars) if s["deg"] >= 1 and i not in named), key=lambda i: stars[i]["mag"])
    named = sorted(named + rest[: max(0, len(GREEK) - len(named))], key=lambda i: stars[i]["mag"])[: len(GREEK)]
    labels = []
    for k, i in enumerate(named):
        s = stars[i]
        r = star_r(s["mag"])
        best = None
        for ang in range(0, 360, 30):
            ax, ay = math.cos(math.radians(ang)), -math.sin(math.radians(ang))
            dist = r + 7.0
            lx, ly = s["x"] + ax * dist, s["y"] + ay * dist
            sc = min(obs.dist(lx, ly), min((math.hypot(lx - q[0], ly - q[1]) for q in labels), default=99) - 8)
            sc += 1.2 * math.cos(math.radians(ang - 40))  # prefer the upper right, as atlases do
            if best is None or sc > best[0]:
                best = (sc, lx, ly)
        labels.append((best[1], best[2], GREEK[k], s["lit"]))
        obs.extra.append((best[1], best[2], 5))

    # keep field stars out of the labels
    boxes = [(d["x"] + d["s"] + 2, d["y"] - 7.5, d["x"] + d["s"] + 6 + wwidth(str(d["num"]), 8.5, False), d["y"] + 4.5) for d in dsos]
    boxes += [(lx - 6, ly - 8, lx + 6, ly + 6) for (lx, ly, _, _) in labels]
    field = [f for f in field if not any(b[0] - f["r"] < f["x"] < b[2] + f["r"] and b[1] - f["r"] < f["y"] < b[3] + f["r"] for b in boxes)]
    # meteors
    meteors = []
    for k in range(3):
        ang = rng.uniform(138, 158) if rng.random() < 0.6 else rng.uniform(22, 42)
        meteors.append(dict(x=rng.uniform(220, W - 220), y=rng.uniform(30, PH * 0.45), a=ang, len=rng.uniform(150, 220)))
    return dict(stars=stars, segs=segs, letters=letters, order=order, t_end=t_end, grid=grid, chart=ch,
                field=field, dsos=dsos, labels=labels, meteors=meteors, u=u)


# ---- drawing ------------------------------------------------------------------------------------------------
def dots_path(items):
    return "".join(f"M{fmt(x)} {fmt(y)}h.01" for x, y in items)


def field_svg(theme, sc, rng):
    """Field stars as round-capped zero-length strokes, grouped by size (one path per size and tint)."""
    c = THEMES[theme]
    groups, tw = {}, []
    for f in sc["field"]:
        if f["m"] < 4.6 and len(tw) < 34:
            tw.append(f)
            continue
        k = round(f["r"] * 4) / 4
        tint = f["tint"] if (theme == "dark" and f["m"] < 5.6) else 2
        groups.setdefault((k, tint), []).append((f["x"], f["y"]))
    out, css = [], []
    keys = sorted(groups)
    sizes = sorted({k for k, _ in keys})
    for si, k in enumerate(sizes):
        css.append(f".f{si}{{stroke-width:{fmt(2 * k, 2)}}}")
        css.append(f".h{si}{{stroke-width:{fmt(2 * k + 1.8, 2)}}}")
    if theme == "light":
        for si, k in enumerate(sizes):
            pts = [p for (kk, t), v in groups.items() if kk == k for p in v]
            out.append(f'<path class="fh h{si}" stroke="{c["halo"]}" d="{dots_path(pts)}"/>')
    for (k, t) in keys:
        si = sizes.index(k)
        col = c["tints"][t] if c["tints"] else "#11151c"
        op = "" if k >= 0.9 or theme == "light" else ' stroke-opacity=".8"'
        out.append(f'<path class="f{si} fd" stroke="{col}"{op} d="{dots_path(groups[(k, t)])}"/>')
    # brighter field stars twinkle
    for f in tw:
        col = c["tints"][f["tint"]] if c["tints"] else "#11151c"
        dur = rng.uniform(2.6, 5.2)
        dl = -rng.uniform(0, 5)
        halo = f' stroke="{c["halo"]}" stroke-width="1.6" paint-order="stroke"' if c["halo"] else ""
        out.append(f'<circle class="tw{rng.randrange(3)}" cx="{fmt(f["x"])}" cy="{fmt(f["y"])}" r="{fmt(f["r"], 2)}" fill="{col}"{halo} '
                   f'style="animation-duration:{dur:.2f}s;animation-delay:{dl:.2f}s"/>')
    return "".join(out), css


def dso_svg(theme, sc, ph_phone):
    """Deep-sky objects in the usual atlas symbols: galaxies (red ellipses), open clusters (dashed circles with a
    few resolved stars), globular clusters (circle and cross), planetary nebulae (ring and ticks), nebulae (squares)."""
    c = THEMES[theme]
    dark = theme == "dark"
    out, labs = [], []
    star = c["tints"][2] if dark else "#11151c"
    for d in sc["dsos"]:
        x, y, s = d["x"], d["y"], d["s"]
        k = d["kind"]
        low = ' class="dlo"' if y + s > ph_phone - BAND - 2 else ""
        g = []
        if k == "gal":
            g.append(f'<ellipse cx="{fmt(x)}" cy="{fmt(y)}" rx="{fmt(s)}" ry="{fmt(s * d["e"])}" transform="rotate({fmt(d["a"])} {fmt(x)} {fmt(y)})" '
                     f'fill="{c["gal"]}" fill-opacity="{".2" if dark else ".3"}" stroke="{c["gal"]}" stroke-width=".9"/>')
        elif k == "oc":
            g.append(f'<circle cx="{fmt(x)}" cy="{fmt(y)}" r="{fmt(s)}" fill="{c["clu"]}" fill-opacity="{"0" if dark else ".14"}" stroke="{c["clu"]}" '
                     f'stroke-width="1" stroke-dasharray="1.3 1.7"/>')
            rr = random.Random(d["num"])
            pts = []
            for _ in range(7):
                a_, r_ = rr.uniform(0, 2 * math.pi), s * 0.62 * math.sqrt(rr.random())
                pts.append((x + r_ * math.cos(a_), y + r_ * math.sin(a_)))
            g.append(f'<path d="{dots_path(pts)}" stroke="{star}" stroke-width="1.3" stroke-linecap="round"/>')
        elif k == "gc":
            r = s * 0.8
            g.append(f'<circle cx="{fmt(x)}" cy="{fmt(y)}" r="{fmt(r)}" fill="{c["clu"]}" fill-opacity="{".1" if dark else ".22"}" stroke="{c["clu"]}" stroke-width=".9"/>'
                     f'<path d="M{fmt(x - r)} {fmt(y)}h{fmt(2 * r)}M{fmt(x)} {fmt(y - r)}v{fmt(2 * r)}" stroke="{c["clu"]}" stroke-width=".8"/>')
        elif k == "pn":
            r = s * 0.45
            g.append(f'<circle cx="{fmt(x)}" cy="{fmt(y)}" r="{fmt(r)}" fill="none" stroke="{c["neb"]}" stroke-width="1"/>'
                     f'<path d="M{fmt(x - r - 3)} {fmt(y)}h3M{fmt(x + r)} {fmt(y)}h3M{fmt(x)} {fmt(y - r - 3)}v3M{fmt(x)} {fmt(y + r)}v3" stroke="{c["neb"]}" stroke-width="1"/>')
        else:
            g.append(f'<rect x="{fmt(x - s)}" y="{fmt(y - s * 0.75)}" width="{fmt(2 * s)}" height="{fmt(1.5 * s)}" fill="{c["neb"]}" fill-opacity="{".1" if dark else ".18"}" '
                     f'stroke="{c["neb"]}" stroke-width=".9"/>')
        t, _ = word_uses(str(d["num"]), 8.5, False, x + s + 3, y + 3)
        out.append(f'<g{low}>{"".join(g)}</g>' if low else "".join(g))
        labs.append(f'<g{low}>{t}</g>' if low else t)
    return "".join(out), "".join(labs)


def asterism_svg(theme, sc, rng):
    c = THEMES[theme]
    stars, order = sc["stars"], sc["order"]
    lines, glow = [], []
    for sg in order:
        A, B = stars[sg["a"]], stars[sg["b"]]
        dx, dy = B["x"] - A["x"], B["y"] - A["y"]
        L = math.hypot(dx, dy)
        ga, gb = star_r(A["mag"]) + 3.4, star_r(B["mag"]) + 3.4
        if L <= ga + gb + 2:
            continue
        ux, uy = dx / L, dy / L
        ax, ay = A["x"] + ux * ga, A["y"] + uy * ga
        bx, by = B["x"] - ux * gb, B["y"] - uy * gb
        ln = L - ga - gb
        glow.append(f"M{fmt(ax)} {fmt(ay)}L{fmt(bx)} {fmt(by)}")
        lines.append(f'<path class="sg" d="M{fmt(ax)} {fmt(ay)}L{fmt(bx)} {fmt(by)}" '
                     f'style="--L:{ln + 1:.0f};--t:{sg["t"]:.2f}s;--d:{sg["dur"]:.2f}s"/>')
    glows, flares, cores, halos = [], [], [], []
    for s in stars:
        r = star_r(s["mag"])
        lit = s["lit"]
        col = c["tints"][s["tint"]] if c["tints"] else "#11151c"
        if theme == "dark":
            if s["mag"] < 2.9:
                gr = r * (3.4 if s["mag"] < 1.6 else 2.6)
                glows.append(f'<circle class="gl" cx="{fmt(s["x"])}" cy="{fmt(s["y"])}" r="{fmt(gr)}" style="--l:{lit:.2f}s"/>')
        else:
            flares.append(f'<circle class="pg" cx="{fmt(s["x"])}" cy="{fmt(s["y"])}" r="{fmt(r + 2.5)}" style="--l:{lit:.2f}s"/>')
        tw = rng.randrange(3)
        if c["halo"]:
            halos.append(f'<circle class="ha" cx="{fmt(s["x"])}" cy="{fmt(s["y"])}" r="{fmt(r, 2)}"/>')
        cores.append(f'<circle class="as a{tw}" cx="{fmt(s["x"])}" cy="{fmt(s["y"])}" r="{fmt(r, 2)}" fill="{col}" stroke="{col}" '
                     f'style="--l:{lit:.2f}s;--w:{sc["t_end"] + rng.uniform(0.2, 4):.1f}s"/>')
    under = f'<path class="gw" d="{"".join(glow)}"/>'
    return under + "".join(lines), "".join(glows), "".join(flares), "".join(halos) + "".join(cores)


def meteors_svg(sc):
    out, css = [], []
    cycles = [(11.0, sc["t_end"] + 1.2), (17.0, sc["t_end"] + 6.5), (23.0, sc["t_end"] + 13.0)]
    for k, m in enumerate(sc["meteors"]):
        C, D = cycles[k % 3]
        L = 120
        fly = 0.8
        travel = m["len"]
        p = fly / C * 100
        css.append(f"@keyframes me{k}{{0%{{transform:translateX(0);opacity:0}}{p * 0.15:.2f}%{{opacity:1}}{p * 0.7:.2f}%{{opacity:.9}}"
                   f"{p:.2f}%{{transform:translateX({fmt(travel)}px);opacity:0}}100%{{transform:translateX({fmt(travel)}px);opacity:0}}}}")
        css.append(f".me{k}{{opacity:0;animation:me{k} {C}s linear {D:.2f}s infinite}}")
        out.append(f'<g transform="translate({fmt(m["x"])} {fmt(m["y"])}) rotate({fmt(m["a"])})"><path class="me{k}" '
                   f'd="M-{L} 0L0 -1.5A1.5 1.5 0 0 1 0 1.5Z" fill="url(#mg)"/></g>')
    return "".join(out), css


def frame_svg(theme, sc, ph, cls):
    """Double frame with RA/Dec ticks and labels, for a plate `ph` px tall."""
    c = THEMES[theme]
    x0, y0, x1, y1 = SIDE, BAND, W - SIDE, ph - BAND
    _, _, _, edge_ra, edge_dec = sc["grid"]
    ticks, labs = [], []
    for (xx, yy, where, ra, th) in edge_ra:
        if where == "b" and ph != PH:
            continue
        mins = round(ra / 0.25) % 1440  # minutes of RA
        L = 6 if mins % 60 == 0 else (4.2 if mins % 30 == 0 else 2.6)
        if where == "t":
            ticks.append(f"M{fmt(xx)} {fmt(y0)}v-{fmt(L)}")
        else:
            ticks.append(f"M{fmt(xx)} {fmt(y1)}v{fmt(L)}")
        if mins % 60 == 0 and 24 < xx < W - 24:
            hh = str((mins // 60) % 24)
            wh = wwidth(hh, 9.5, False)
            ws = wwidth("h", 6.5, False)
            ty = 11.2 if where == "t" else y1 + 11.2
            t1, _ = word_uses(hh, 9.5, False, xx - (wh + ws) / 2 + 9, ty)
            t2, _ = word_uses("h", 6.5, False, xx - (wh + ws) / 2 + 9 + wh + 0.6, ty - 3.4)
            labs.append(t1 + t2)
    for (xe, ye, d, major) in sc["grid"][4]:
        if not (y0 + 1 < ye < y1 - 1):
            continue
        L = SIDE if major else SIDE * 0.55
        if xe <= x0 + 0.1:
            ticks.append(f"M{fmt(x0)} {fmt(ye)}h-{fmt(L)}")
        else:
            ticks.append(f"M{fmt(x1)} {fmt(ye)}h{fmt(L)}")
        if major and y0 + 12 < ye < y1 - 6:
            txt = ("+" if d >= 0 else "−") + str(abs(d)) + "°"
            if xe <= x0 + 0.1:
                t, _ = word_uses(txt, 9, False, x0 + 4, ye - 3)
            else:
                t, _ = word_uses(txt, 9, False, x1 - 4 - wwidth(txt, 9, False), ye - 3)
            labs.append(t)
    bands = (f'<path fill="{c["band"]}" fill-rule="evenodd" d="M0 0H{W}V{ph}H0ZM{x0} {y0}V{y1}H{x1}V{y0}Z"/>')
    lines = (f'<rect x=".6" y=".6" width="{W - 1.2}" height="{ph - 1.2}" fill="none" stroke="{c["frame"]}" stroke-width="1.2"/>'
             f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" fill="none" stroke="{c["frame"]}" stroke-width=".8"/>')
    return (f'<g class="{cls}">{bands}{lines}<path d="{"".join(ticks)}" stroke="{c["tick"]}" stroke-width=".8" fill="none"/>'
            f'<g class="lab" fill="{c["label"]}">{"".join(labs)}</g></g>')


def legend_svg(theme, x_right, y):
    """Magnitude key: dots for magnitudes 0 to 6 with their numbers, right-aligned at x_right."""
    c = THEMES[theme]
    cell = 19
    x = x_right - 7 * cell
    word = "Magnitudes"
    ww = wwidth(word, 12, True)
    out = []
    t, _ = word_uses(word, 12, True, x - ww - 8, y + 4)
    out.append(f'<g fill="{c["muted"]}">{t}</g>')
    col = c["tints"][2] if c["tints"] else "#11151c"
    for m in range(7):
        cx = x + cell * m + cell / 2
        out.append(f'<circle cx="{fmt(cx)}" cy="{fmt(y)}" r="{fmt(star_r(m), 2)}" fill="{col}"/>')
        t, _ = word_uses(str(m), 8.5, False, cx - wwidth(str(m), 8.5, False) / 2, y + 16)
        out.append(f'<g fill="{c["muted"]}">{t}</g>')
    return "".join(out)


PHONE_ROLE = 34


def banner(theme, sc, sky_webp, iso):
    c = THEMES[theme]
    rng = random.Random(SEED + (7 if theme == "dark" else 9))
    _defs.clear()
    # desktop caption (role + before, left) and phone caption (role only, larger, centred)
    cap_d, hd = caption(theme, 19, 14.5, W - 290)
    cap_p, hp = caption(theme, PHONE_ROLE, 0, W - 40, align="center")
    has_text = bool(CFG["role"] or CFG["before"])
    H = math.ceil(PH + CAP_GAP + max(hd, 34) + PAD) if has_text else PH
    ph_p = min(PH, math.floor(H - PAD - hp - CAP_GAP + 2)) if hp else PH  # plate height on a phone: the larger role takes room
    lift = (PH - ph_p) / 2

    arcs, rlines, gticks, _, _ = sc["grid"]
    field, field_css = field_svg(theme, sc, rng)
    dso, dso_lab = dso_svg(theme, sc, ph_p)
    seg, glows, flares, cores = asterism_svg(theme, sc, rng)
    met, met_css = meteors_svg(sc)
    labels = "".join(f'<g class="bl" style="--l:{lit + 0.2:.2f}s">{word_uses(g, 11.5, True, x - 3.2, y + 3.6)[0]}</g>' for (x, y, g, lit) in sc["labels"])
    legend = legend_svg(theme, W, PH + CAP_GAP + 7) if has_text else ""
    frame_d = frame_svg(theme, sc, PH, "fdk")
    frame_p = frame_svg(theme, sc, ph_p, "fph")

    tw = (".58", ".7", ".82") if theme == "dark" else (".8", ".86", ".92")
    gw = (".22", ".12") if theme == "dark" else (".13", ".07")
    css = f"""
.sg{{fill:none;stroke:{c['line']};stroke-opacity:{c['line_a']};stroke-width:1.5;stroke-linecap:round;stroke-dasharray:var(--L);stroke-dashoffset:var(--L);animation:dr var(--d) linear var(--t) forwards}}
@keyframes dr{{to{{stroke-dashoffset:0}}}}
.gw{{fill:none;stroke:{c['line']};stroke-width:5.5;stroke-linecap:round;stroke-opacity:{gw[1]};animation:gw 2.6s ease-in-out {sc['t_end']:.2f}s both}}
@keyframes gw{{0%{{stroke-opacity:0}}35%{{stroke-opacity:{gw[0]}}}100%{{stroke-opacity:{gw[1]}}}}}
.as{{transform-box:fill-box;transform-origin:center;stroke-width:0}}
.a0{{animation:lit .9s ease-out var(--l) both,tw0 3.3s ease-in-out var(--w) infinite}}
.a1{{animation:lit .9s ease-out var(--l) both,tw1 4.4s ease-in-out var(--w) infinite}}
.a2{{animation:lit .9s ease-out var(--l) both,tw2 2.7s ease-in-out var(--w) infinite}}
.bl{{animation:fi .8s ease-out var(--l) both}}
@keyframes fi{{0%{{opacity:0}}100%{{opacity:1}}}}
@keyframes lit{{0%{{opacity:.5;transform:scale(.62)}}35%{{opacity:1;transform:scale(1.45)}}100%{{opacity:1;transform:scale(1)}}}}
.tw0,.tw1,.tw2{{animation-timing-function:ease-in-out;animation-iteration-count:infinite}}
.tw0{{animation-name:tw0}}.tw1{{animation-name:tw1}}.tw2{{animation-name:tw2}}
@keyframes tw0{{0%,100%{{opacity:1}}30%{{opacity:{tw[0]}}}38%{{opacity:.95}}64%{{opacity:{tw[1]}}}}}
@keyframes tw1{{0%,100%{{opacity:1}}22%{{opacity:{tw[2]}}}50%{{opacity:{tw[0]}}}58%{{opacity:.92}}}}
@keyframes tw2{{0%,100%{{opacity:.95}}45%{{opacity:{tw[1]}}}52%{{opacity:1}}80%{{opacity:{tw[2]}}}}}
.gl{{fill:url(#gw);transform-box:fill-box;transform-origin:center;animation:gl 1.6s ease-out var(--l) both}}
@keyframes gl{{0%{{opacity:0;transform:scale(.3)}}30%{{opacity:1;transform:scale(1.5)}}100%{{transform:scale(1)}}}}
.pg{{fill:none;stroke:{c['ring']};stroke-width:1.2;opacity:0;transform-box:fill-box;transform-origin:center;animation:pg 1.1s ease-out var(--l) both}}
@keyframes pg{{0%{{opacity:.9;transform:scale(.6)}}100%{{opacity:0;transform:scale(2.6)}}}}
.gr{{fill:none;stroke:{c['grid']};stroke-opacity:{c['grid_a']};stroke-width:.7}}
.gt{{fill:none;stroke:{c['grid']};stroke-opacity:{c['grid_a'] * 1.1:.2f};stroke-width:.6}}
.fd{{fill:none;stroke-linecap:round}}
.ha{{fill:{c['halo'] or 'none'};stroke:{c['halo'] or 'none'};stroke-width:2.4}}
.fh{{fill:none;stroke-linecap:round}}
{chr(10).join(field_css)}
{chr(10).join(met_css)}
.fph,.cp{{visibility:hidden}}
@media (max-width:420px){{
.fdk,.cd,.lg,.lab,.by,.dl,.dlo{{visibility:hidden}}
.fph,.cp{{visibility:visible}}
.pl{{clip-path:url(#clp)}}
.nm{{transform:translateY(-{fmt(lift)}px)}}
.sg{{stroke-width:3.6}}
.gw{{stroke-width:11}}
.as{{stroke-width:2.6}}
.ha{{stroke-width:5.4}}
.gr{{stroke-width:1.3}}
.gt{{visibility:hidden}}
}}
@media (prefers-reduced-motion:reduce){{
.sg,.gw,.as,.gl,.pg,.bl,.tw0,.tw1,.tw2,[class^=me]{{animation:none!important}}
.sg{{stroke-dashoffset:0!important}}
.pg,[class^=me]{{opacity:0!important}}
}}
"""
    defs = (
        f'<clipPath id="cl"><rect x="{SIDE}" y="{BAND}" width="{W - 2 * SIDE}" height="{PH - 2 * BAND}"/></clipPath>'
        f'<clipPath id="clp"><rect x="{SIDE}" y="{BAND}" width="{W - 2 * SIDE}" height="{ph_p - 2 * BAND}"/></clipPath>'
        f'<radialGradient id="gw"><stop offset="0" stop-color="#dfe9ff" stop-opacity=".55"/><stop offset=".35" stop-color="#a9c2ff" stop-opacity=".16"/>'
        f'<stop offset="1" stop-color="#a9c2ff" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="mg" gradientUnits="userSpaceOnUse" x1="-120" y1="0" x2="0" y2="0"><stop offset="0" stop-color="{c["meteor"]}" stop-opacity="0"/>'
        f'<stop offset=".7" stop-color="{c["meteor"]}" stop-opacity=".7"/><stop offset="1" stop-color="{c["meteor"]}"/></linearGradient>'
    )
    sky = ""
    if theme == "dark":
        sky = f'<image width="{W}" height="{PH}" preserveAspectRatio="none" href="data:image/webp;base64,{sky_webp}"/>'
    else:
        tones = ["#e9eff6", "#dce6f2", "#cfdcee"]
        sky = f'<rect width="{W}" height="{PH}" fill="{c["plate"]}"/>' + "".join(
            f'<path fill="{tones[i]}" fill-rule="evenodd" d="{d}"/>' for i, d in enumerate(iso) if d)
    body = (
        f'<g class="pl" clip-path="url(#cl)">{sky}'
        f'<path class="gr" d="{arcs}{rlines}"/><path class="gt" d="{gticks}"/>'
        f'{dso}<g class="dl" fill="{c["label"]}" fill-opacity=".9">{dso_lab}</g>'
        f'{field}'
        f'{met}'
        f'<g class="nm">{glows}{seg}{flares}{cores}<g class="by" fill="{c["greek"]}">{labels}</g></g>'
        f'</g>'
        f'{frame_d}{frame_p}'
        f'<g class="cd" transform="translate(0 {PH + CAP_GAP})">{cap_d}</g>'
        f'<g class="lg">{legend}</g>'
        f'<g class="cp" transform="translate(0 {fmt(ph_p + CAP_GAP - 2)})">{cap_p}</g>'
    )
    label = f"{NAME}: {NP.plain(CFG['role'])}" if CFG["role"] else NAME
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="{NP.esc(label)}">'
        f'<title>{NP.esc(label)}</title><style>{css}</style>'
        f'<defs>{defs}{label_defs()}</defs>{body}</svg>'
    )


# ---- link buttons -----------------------------------------------------------------------------------------
def link_svg(theme, label):
    """A link as a small chart tab: the plate's band colour and graduated frame, a three-star asterism, the label."""
    c = THEMES[theme]
    h, left = 30, 33
    size = min(14.5, 14.5 * (300 - left - 12) / max(1.0, wwidth(label, 14.5, False)))
    _defs.clear()
    uses, w = _run(label, False, size, 0.0, gs=20.0)
    Wb = min(300, math.ceil(left + w + 12))
    col = c["tints"][2] if c["tints"] else "#11151c"
    # graduation: dashes of a line as ticks (minor every 5 px, major every 25 px)
    ticks = (f'<path d="M5 2H{Wb - 3}M5 {h - 2}H{Wb - 3}" stroke-width="2.2" stroke-dasharray=".7 4.3"/>'
             f'<path d="M5 2.6H{Wb - 3}M5 {h - 2.6}H{Wb - 3}" stroke-width="3.4" stroke-dasharray=".7 24.3"/>')
    stars = [(9.5, 19.5, 2.6), (16.5, 11.2, 1.7), (24, 17.2, 2.1)]
    seg = []
    for (ax, ay, ar), (bx, by, br) in zip(stars, stars[1:]):
        L = math.hypot(bx - ax, by - ay)
        ux, uy = (bx - ax) / L, (by - ay) / L
        seg.append(f"M{fmt(ax + ux * (ar + 1.8), 2)} {fmt(ay + uy * (ar + 1.8), 2)}L{fmt(bx - ux * (br + 1.8), 2)} {fmt(by - uy * (br + 1.8), 2)}")
    dots = "".join(f'<circle cx="{x_}" cy="{y_}" r="{r_}"/>' for x_, y_, r_ in stars)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wb}" height="{h}" viewBox="0 0 {Wb} {h}" role="img" aria-label="{NP.esc(label)}">'
        f'<title>{NP.esc(label)}</title><defs>{label_defs()}</defs>'
        f'<rect x=".5" y=".5" width="{Wb - 1}" height="{h - 1}" fill="{c["band"]}" stroke="{c["frame"]}"/>'
        f'<g stroke="{c["tick"]}" stroke-opacity=".8" fill="none">{ticks}</g>'
        f'<path d="{"".join(seg)}" stroke="{c["line"]}" stroke-width="1.2" stroke-linecap="round"/>'
        f'<g fill="{col}">{dots}</g>'
        f'<g transform="translate({left} {fmt(15 + size * 0.34, 2)}) scale({size / 20:.4g})" fill="{c["text"]}">{uses}</g>'
        f"</svg>"
    )


def main():
    sc = compose()
    sky = dark_sky_webp(PH)
    iso = isophotes(PH)
    for theme in ("dark", "light"):
        NP.write(theme, banner(theme, sc, sky, iso))
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"]))
    print(f"{NAME}: {len(sc['stars'])} stars in the asterism, {len(sc['order'])} lines drawn by {sc['t_end']:.1f}s, "
          f"{len(sc['field'])} field stars, {len(sc['dsos'])} deep-sky objects, {len(sky) * 3 // 4 // 1024} KB sky")


if __name__ == "__main__":
    main()
