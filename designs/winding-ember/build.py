#!/usr/bin/env python3
"""Winding · Ember: a barred spiral galaxy, as an infrared telescope sees it, that spins its arms into your name.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs winding-ember

The name is set in Fraunces (heavy, soft serif, as typed) and filled with stars (blue-noise points inside the
glyphs). The stars lie in the plane of a tilted disk galaxy. Three registered CSS custom properties drive the
disk: --t, the shear (1 = the galaxy, 0 = the name), and two turns shared by every star, --r and --q. Each
star sits at the angle --q + --r + --t * w(r) on its tilted orbit (w falls off as 1/r: a flat rotation curve,
so inner stars lap outer ones) and finds its place with CSS cos() and sin(). The loop opens on the galaxy,
already turning; its arms uncoil in place into the name, the name holds, then differential rotation spins it
back out into the galaxy. Every star makes one orbit per loop, so the galaxy at the end is the galaxy at the
start. Amber dust puffs ride with the stars (they light the arms, then the letters), the brightest stars
carry six-point diffraction spikes, and a blue-white bar turns in the core all the time. All vector except
the letters' ember glow (one small WebP). Light mode is a colour negative.
"""
import base64
import hashlib
import io
import math
import re

import numpy as np
from fontTools.pens.basePen import BasePen
from fontTools.pens.transformPen import TransformPen
from PIL import Image, ImageDraw
from scipy import ndimage

import nameplate as NP
from nptext import _shape, fit, rich_lines, rich_path, text_path

CFG = NP.config()
NAME = " ".join(CFG["name"].split())

W = 846
INC = 0.4  # cos(inclination): the disk is seen tilted, a circle of radius r shows as an ellipse r x INC*r
R_LIM = 408  # no star's orbit may be wider than this (it would leave the banner at the sides)
CY = math.ceil(INC * R_LIM) + 9  # galaxy centre, from the top; also the top half of the galaxy band
NAME_W = 780  # widest a name line may be
NAME_H = 236  # tallest the name may be
SS = 4  # glyph mask supersampling
STARS = 2300  # at most this many stars inside the letters (a few more on their fringe)
HAZE = 0.3  # this share of them also carries a puff of dust
HSIZES = (5.0, 7.0, 10.0)  # radii of the dust puffs
GLOW_A = {"dark": 0.46, "light": 0.26}
SPIKED = 14  # this many of the brightest stars carry diffraction spikes

# The loop (s) and its phases, as fractions of it: the galaxy turns, uncoils into the name, the name holds,
# then the disk winds it out into the galaxy again.
T = 24
P_GAL, P_NAME, P_HOLD = 2.0 / T, 8.5 / T, 16.5 / T

NAME_FONT = NP.font("Fraunces", "Fraunces[SOFT,WONK,opsz,wght].ttf")
NAME_VAR = {"wght": 760, "opsz": 48, "SOFT": 100, "WONK": 0}
GEIST = NP.font("Geist", "Geist[wght].ttf")
MONO = NP.font("GeistMono", "GeistMono[wght].ttf")

THEMES = {
    "dark": dict(
        star=("#ffffff", "#fff0d4", "#ffd08a", "#ffad5c", "#c3cfdf"), star_a=(1, 0.95, 0.92, 0.9, 0.5),
        glow=("#d7ecff", "#ffd9a8"), core="#ffffff", halo=0.3,
        knot=("#ffe0a8", "#ff9a3c"), dust=("#ffb45e", "#ff5f24"), dust_a=(0.24, 0.1, 0.03),
        glowc=("#b8321c", "#ffab45"), haze="#7f97c6", haze_a=(0.16, 0.09, 0.035, 0.0),
        bulge=("#f6fbff", "#c4e2ff", "#7295cc"), bulge_a=(1, 0.55, 0.14),
        bar=("#e8f4ff", "#9cc2ef"), bar_a=(0.5, 0.2), lane="#ff8c3a",
        shade="#06080d", shade_a=0.45, field="#c9d4e6", spike="#e8f2ff",
        text="#e6edf3", muted="#8b949e", accent="#ffb070", line="#30363d",
    ),
    "light": dict(
        star=("#05070d", "#0b1a38", "#123a7a", "#0d55a8", "#4a4236"), star_a=(1, 0.95, 0.9, 0.9, 0.55),
        glow=("#2a1606", "#0d2552"), core="#05070d", halo=0.14,
        knot=("#123f8a", "#1172c9"), dust=("#0b5bb0", "#22a6d6"), dust_a=(0.14, 0.07, 0.025),
        glowc=("#47c4e0", "#0a5fc0"), haze="#8a7044", haze_a=(0.13, 0.07, 0.025, 0.0),
        bulge=("#0b0602", "#3f2610", "#8c6a3a"), bulge_a=(0.88, 0.45, 0.1),
        bar=("#1a0f05", "#6a4c26"), bar_a=(0.42, 0.16), lane="#0b67c4",
        shade="#ffffff", shade_a=0.6, field="#362b19", spike="#1a1208",
        text="#1f2328", muted="#59636e", accent="#0b5fc0", line="#d0d7de",
    ),
}


def rel_path(d):
    """Path data (absolute M/L/H/V/Q/C/Z, as fontTools writes it) as relative commands on a 0.1 px grid."""
    toks = re.findall(r"[MLHVQCZ]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?", d)
    out, last = [], ""
    cx = cy = sx = sy = 0
    i, cmd = 0, None

    def emit(c, vals):
        nonlocal last
        body = ""
        for v in vals:
            t = fmt(v / 10)
            body += t if (not body or t.startswith("-")) else " " + t
        out.append(("" if c == last and c not in "mz" else c) + body if c != last or not body else " " + body if not body.startswith("-") else body)
        last = c

    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
            if cmd == "Z":
                out.append("z")
                last = "z"
                cx, cy = sx, sy
                continue
        n = {"M": 2, "L": 2, "H": 1, "V": 1, "Q": 4, "C": 6}[cmd]
        a = [int(round(float(v) * 10)) for v in toks[i:i + n]]
        i += n
        if cmd == "M":
            emit("m", [a[0] - cx, a[1] - cy])
            cx, cy = sx, sy = a[0], a[1]
            cmd = "L"
        elif cmd == "L":
            emit("l", [a[0] - cx, a[1] - cy])
            cx, cy = a
        elif cmd == "H":
            emit("h", [a[0] - cx])
            cx = a[0]
        elif cmd == "V":
            emit("v", [a[0] - cy])
            cy = a[0]
        else:
            emit(cmd.lower(), [v - (cx if k % 2 == 0 else cy) for k, v in enumerate(a)])
            cx, cy = a[-2], a[-1]
    return "".join(out)


def lean(svg):
    """Text paths as compact relative path data."""
    return re.sub(r' d="([^"]*)"', lambda m: f' d="{rel_path(m.group(1))}"', svg)


def fmt(v, nd=1):
    s = f"{v:.{nd}f}".rstrip("0").rstrip(".")
    if s.startswith("0."):
        s = s[1:]
    elif s.startswith("-0."):
        s = "-" + s[2:]
    return "0" if s in ("", "-0", "-") else s



# ---- the name as a star mask -----------------------------------------------------------------------------
class Flat(BasePen):
    """Collects glyph outlines as polygons (curves flattened)."""

    def __init__(self, gs):
        super().__init__(gs)
        self.contours, self.cur = [], []

    def _moveTo(self, p):
        self.cur = [p]

    def _lineTo(self, p):
        self.cur.append(p)

    def _curveToOne(self, p1, p2, p3):
        p0 = self.cur[-1]
        for i in range(1, 9):
            t = i / 8
            u = 1 - t
            self.cur.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                             u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))

    def _closePath(self):
        if len(self.cur) > 2:
            self.contours.append(self.cur)
        self.cur = []

    _endPath = _closePath


def contours(text, size):
    """Outlines of one line of text at `size` px, baseline y = 0, from x = 0. Returns (polygons, advance)."""
    buf, tt, upem = _shape(NAME_FONT, text, NAME_VAR)
    gs, order, scale = tt.getGlyphSet(), tt.getGlyphOrder(), size / upem
    x, out = 0.0, []
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        pen = Flat(gs)
        gs[order[info.codepoint]].draw(TransformPen(pen, (scale, 0, 0, -scale, x + pos.x_offset * scale, -pos.y_offset * scale)))
        out += pen.contours
        x += pos.x_advance * scale
    return out, x


def set_lines(lines, size):
    """The lines centred on (0, 0) by their ink box. Returns the polygons."""
    polys = []
    lead = size * 1.0
    for i, ln in enumerate(lines):
        c, w = contours(ln, size)
        dy = (i - (len(lines) - 1) / 2) * lead
        polys += [[(x - w / 2, y + dy) for x, y in p] for p in c]
    xs = [x for p in polys for x, _ in p]
    ys = [y for p in polys for _, y in p]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    return [[(x - cx, y - cy) for x, y in p] for p in polys]


def orbit_r(polys):
    return max(math.hypot(x, y / INC) for p in polys for x, y in p)


def layout_name():
    """One line or two (split at the most even word break), whichever is bigger once every orbit fits."""
    options = [[NAME]]
    if len(NAME.split()) > 1:
        options.append(NP.split_two(NAME))
    best = None
    for lines in options:
        size = min(fit(NAME_FONT, ln, 140, NAME_W, variations=NAME_VAR) for ln in lines)
        polys = set_lines(lines, size)
        k = min(1.0, R_LIM / orbit_r(polys))
        ys = [y for p in polys for _, y in p]
        k = min(k, NAME_H / (max(ys) - min(ys)))
        size *= k
        if best is None or size > best[0] * (1.12 if len(lines) == 2 else 1.0):
            best = (size, lines)
    size, lines = best
    polys = set_lines(lines, size)
    ys = [y for p in polys for _, y in p]
    return polys, size, (max(ys) - min(ys)) / 2, len(lines)


def mask_of(polys):
    xs = [x for p in polys for x, _ in p]
    ys = [y for p in polys for _, y in p]
    pad = 8
    x0, y0 = math.floor(min(xs)) - pad, math.floor(min(ys)) - pad
    w, h = math.ceil(max(xs)) + pad - x0, math.ceil(max(ys)) + pad - y0
    acc = np.zeros((h * SS, w * SS), np.int16)
    for p in polys:
        pts = [((x - x0) * SS, (y - y0) * SS) for x, y in p]
        area = sum(pts[i][0] * pts[i - 1][1] - pts[i - 1][0] * pts[i][1] for i in range(len(pts)))
        im = Image.new("L", (w * SS, h * SS), 0)
        ImageDraw.Draw(im).polygon(pts, fill=1)
        acc += np.asarray(im, np.int16) * (1 if area > 0 else -1)
    return acc != 0, x0, y0


def blue_noise(cand, dmin, limit):
    """Dart throwing: accept candidate points (in order) that keep `dmin` from every accepted one."""
    cell = dmin / math.sqrt(2)
    grid, out = {}, []
    for x, y in cand:
        gx, gy = int(x // cell), int(y // cell)
        ok = True
        for i in range(gx - 2, gx + 3):
            for j in range(gy - 2, gy + 3):
                q = grid.get((i, j))
                if q is not None and (q[0] - x) ** 2 + (q[1] - y) ** 2 < dmin * dmin:
                    ok = False
                    break
            if not ok:
                break
        if ok:
            grid[(gx, gy)] = (x, y)
            out.append((x, y))
            if len(out) >= limit:
                break
    return out


def make_stars():
    polys, size, half_h, nlines = layout_name()
    mask, x0, y0 = mask_of(polys)
    rng = np.random.default_rng(int(hashlib.sha256(NAME.encode()).hexdigest()[:8], 16))
    inside = ndimage.distance_transform_edt(mask) / SS
    outside = ndimage.distance_transform_edt(~mask) / SS
    area = mask.sum() / SS / SS
    dmin = max(1.0, math.sqrt(0.68 * area / STARS))

    ys, xs = np.nonzero(mask)
    pick = rng.permutation(len(xs))[:200000]
    cand = list(zip((xs[pick] + rng.random(len(pick))) / SS + x0, (ys[pick] + rng.random(len(pick))) / SS + y0))
    core = blue_noise(cand, dmin, STARS)
    # A sparse fringe just outside the letters, so they read as clusters of stars, not stencils.
    ys2, xs2 = np.nonzero((outside > 0) & (outside < 6))
    pick2 = rng.permutation(len(xs2))[:8000]
    fringe = []
    for i in pick2:
        if rng.random() < 0.55 * math.exp(-outside[ys2[i], xs2[i]] / 1.8):
            fringe.append(((xs2[i] + rng.random()) / SS + x0, (ys2[i] + rng.random()) / SS + y0))
    fringe = blue_noise(fringe, dmin * 1.8, int(len(core) * 0.1))

    stars = []
    for k, (x, y) in enumerate(core + fringe):
        is_core = k < len(core)
        depth = inside[int((y - y0) * SS), int((x - x0) * SS)] if is_core else 0.0
        u = rng.random()
        r = 0.42 + 0.95 * u ** 4.5 + (0.12 * min(depth, 3) / 3 if is_core else -0.06)
        kind = "s"
        if is_core and rng.random() < 0.02 + 0.02 * min(depth, 3) / 3:
            kind = "g"  # a bright star with a glow
        elif rng.random() < 0.014:
            kind = "k"  # a knot of star formation, glowing in the dust
        col = int(rng.choice(5, p=[0.24, 0.3, 0.16, 0.1, 0.2] if is_core else [0.05, 0.15, 0.2, 0.1, 0.5]))
        stars.append(dict(x=x, y=y, r=max(0.4, r), kind=kind, col=col))
    # The brightest stars, spread out, carry diffraction spikes.
    bright = sorted((s for s in stars if s["kind"] == "g"), key=lambda s: -s["r"])
    spiked = []
    for s in bright:
        if all((s["x"] - o["x"]) ** 2 + (s["y"] - o["y"]) ** 2 > 70 ** 2 for o in spiked):
            spiked.append(s)
        if len(spiked) >= SPIKED:
            break
    for i, s in enumerate(spiked):
        s["spike"] = i % 3
    # Dust that travels with the stars: once the name is wound, it lights the spiral arms.
    for k in rng.permutation(len(core))[: int(len(core) * HAZE)]:
        x, y = core[k]
        stars.append(dict(x=x, y=y, r=HSIZES[int(rng.integers(0, len(HSIZES)))], kind="h", col=0))
    return stars, size, half_h, nlines, dict(mask=mask, x0=x0, y0=y0)


def glow_image(glow, theme):
    """The letters' warm glow (a blurred copy of the mask), shown while the name holds: a small WebP."""
    m = glow["mask"].astype(np.float32)
    f = SS * 2  # the glow is soft: half the banner's resolution is plenty
    h, w = m.shape[0] // f, m.shape[1] // f
    a = m[: h * f, : w * f].reshape(h, f, w, f).mean(axis=(1, 3))
    pad = 7
    a = np.pad(a, pad)
    a = 0.5 * ndimage.gaussian_filter(a, 0.8) + 0.65 * ndimage.gaussian_filter(a, 2.75)
    a = np.clip(a, 0, 1)
    # Deep in the letters the glow is hot and bright; at their edges it cools into a dim halo.
    edge, hot = (np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)], np.float32) for c in THEMES[theme]["glowc"])
    u = np.clip((a - 0.25) / 0.6, 0, 1)[..., None]
    rgba = np.zeros(a.shape + (4,), np.uint8)
    rgba[..., :3] = (edge + (hot - edge) * u).round().astype(np.uint8)
    rgba[..., 3] = (np.clip(a * GLOW_A[theme], 0, 1) * 255).round().astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(rgba).save(buf, "WEBP", quality=55, method=6)
    uri = "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()
    return (f'<image class="gl" href="{uri}" x="{glow["x0"] - 2 * pad}" y="{glow["y0"] - 2 * pad}" '
            f'width="{2 * (w + 2 * pad)}" height="{2 * (h + 2 * pad)}" preserveAspectRatio="none"/>')


# ---- the galaxy ------------------------------------------------------------------------------------------
R_CORE = 84  # inside this orbit the disk turns as a solid body (the bar's region)


def disk_angle(x, y):
    """Shear (deg) of a star at screen offset (x, y) in the galaxy: flat rotation curve, solid-body core."""
    r = math.hypot(x, y / INC)
    return 128.0 * 380.0 / max(r, R_CORE)


# The turns of the loop (deg). The name winds out by the shear alone (inner stars lap outer ones). While the
# galaxy uncoils back into the name, the shear and a turn of R1 share one easing, so the middle of the disk
# stays put while its core turns back and its rim turns on (the least travel for every star). A slow carrier
# turn (DWELL while the galaxy rests, Q1 and Q3 while it winds) keeps the disk turning through the restart.
# Every star makes one orbit per loop, so the galaxy at the end is the galaxy at the start.
DWELL = 30
R1 = 260
Q1, Q3 = 40, 30
R3 = 0
assert (DWELL + Q1 + Q3 + R1 + R3) % 360 == 0

SIZES = (0.42, 0.5, 0.6, 0.72, 0.86, 1.02, 1.22, 1.45)  # star radii; each star takes the nearest
GSIZES = (2.2, 3.0, 4.0, 5.2)  # radii of the glowing stars
KSIZES = (1.4, 2.0, 2.8)  # radii of the knots
SPIKES = ((7.5, 0.5), (10.5, 0.6), (14.0, 0.7))  # length and half-width of the diffraction spikes


def star_svg(stars):
    """Stars grouped by colour and size (the radius is set in CSS); each carries its disk position and shear."""
    groups = {}
    for s in stars:
        if s["kind"] == "h":
            cls, r, sizes = "h", s["r"], HSIZES
        elif s["kind"] == "g":
            cls, r, sizes = f"g{int(s['col'] == 3)}", s["r"] * 3.6, GSIZES
        elif s["kind"] == "k":
            cls, r, sizes = "k", s["r"] * 2.0, KSIZES
        else:
            cls, r, sizes = f"c{s['col']}", s["r"], SIZES
        k = min(range(len(sizes)), key=lambda i: abs(sizes[i] - r))
        cls = f"{cls} {'q' if sizes is GSIZES else 'p' if sizes is KSIZES else 'o' if sizes is HSIZES else 's'}{k}"
        pos = f'--x:{s["x"] * 2:.0f};--y:{s["y"] / INC:.0f};--w:{disk_angle(s["x"], s["y"]):.0f}'
        groups.setdefault(cls, []).append(f'<circle style="{pos}"/>')
        if "spike" in s:
            groups.setdefault(f"x x{s['spike']}", []).append(f'<use href="#k{s["spike"]}" style="{pos}"/>')
    order = sorted(groups, key=lambda c: (not c.startswith("h"), c.startswith("x"), c))  # dust under, spikes over
    return "".join(f'<g class="{cls}">' + "".join(groups[cls]) + "</g>" for cls in order)


def spikes(x, y, L, w):
    """Six diffraction spikes (three tapered diamonds, one upright) and a faint horizontal pair."""
    out = []
    for deg, f in ((90, 1.0), (30, 1.0), (150, 1.0), (0, 0.42)):
        a = math.radians(deg)
        ux, uy, nx, ny = math.cos(a) * L * f, math.sin(a) * L * f, -math.sin(a) * w, math.cos(a) * w
        out.append(f"M{fmt(x - ux, 2)} {fmt(y - uy, 2)}L{fmt(x + nx, 2)} {fmt(y + ny, 2)}"
                   f"L{fmt(x + ux, 2)} {fmt(y + uy, 2)}L{fmt(x - nx, 2)} {fmt(y - ny, 2)}Z")
    return "".join(out)


def field_svg(theme, box):
    """Static foreground stars (a few with diffraction spikes) and faint background galaxies around the disk."""
    c = THEMES[theme]
    rng = np.random.default_rng(11)
    bx, by = box
    pts, tries = [], 0
    while len(pts) < 160 and tries < 6000:
        tries += 1
        x, y = rng.uniform(5, W - 5), rng.uniform(5, 2 * CY - 5)
        if abs(x - W / 2) < bx + 10 and abs(y - CY) < by + 12:
            continue
        pts.append((x, y))
    tw = {0: [], 1: [], 2: [], 3: []}
    for x, y in pts:
        r = 0.35 + 0.6 * rng.random() ** 3
        a = 0.22 + 0.6 * rng.random()
        tw[int(rng.integers(0, 4))].append(f'<circle cx="{fmt(x)}" cy="{fmt(y)}" r="{fmt(r, 2)}" opacity="{fmt(a, 2)}"/>')
    out = [f'<g class="f f{k}" fill="{c["field"]}">' + "".join(items) + "</g>" for k, items in tw.items()]
    # Three bright foreground stars of our own galaxy, with spikes, kept out of the name's way.
    bright = []
    for (fx, fy, s) in ((0.07, 0.16, 1.0), (0.93, 0.80, 0.8), (0.80, 0.10, 0.6)):
        x, y = fx * W, fy * 2 * CY
        bright.append(f'<circle cx="{fmt(x)}" cy="{fmt(y)}" r="{fmt(5.5 * s)}" fill="url(#sg0)"/>'
                      f'<path d="{spikes(x, y, 13 * s, .6 * s)}" fill="{c["spike"]}" opacity=".8"/>')
    out.append("<g>" + "".join(bright) + "</g>")
    # Faint, distant galaxies: tiny tilted smudges.
    gal = []
    for _ in range(7):
        for _ in range(50):
            x, y = rng.uniform(20, W - 20), rng.uniform(14, 2 * CY - 14)
            if abs(x - W / 2) < bx + 20 and abs(y - CY) < by + 24:
                continue
            break
        rx = rng.uniform(1.6, 3.4)
        gal.append(f'<ellipse cx="{fmt(x)}" cy="{fmt(y)}" rx="{fmt(rx)}" ry="{fmt(rx * rng.uniform(.3, .6))}" '
                   f'transform="rotate({rng.integers(0, 180)} {fmt(x)} {fmt(y)})"/>')
    out.append('<g fill="url(#dg)">' + "".join(gal) + "</g>")
    return "".join(out)


def defs_svg(theme):
    c = THEMES[theme]

    def stops(*s):
        return "".join(f'<stop offset="{o}" stop-color="{col}" stop-opacity="{a}"/>' for o, col, a in s)

    g0, g1 = c["glow"]
    b0, b1, b2 = c["bulge"]
    ba0, ba1, ba2 = c["bulge_a"]
    h0, h1, h2, h3 = c["haze_a"]
    d0, d1 = c["dust"]
    da0, da1, da2 = c["dust_a"]
    k0, k1 = c["knot"]
    r0, r1 = c["bar"]
    ra0, ra1 = c["bar_a"]
    spk = "".join(f'<path id="k{i}" d="{spikes(0, 0, L, w)}" fill="{c["spike"]}" fill-opacity=".85"/>'
                  for i, (L, w) in enumerate(SPIKES))
    return (
        "<defs>"
        f'<radialGradient id="hz">{stops((0, c["haze"], h0), (.28, c["haze"], h1), (.62, c["haze"], h2), (1, c["haze"], h3))}</radialGradient>'
        f'<radialGradient id="bu">{stops((0, b0, ba0), (.2, b1, ba1), (.55, b2, ba2), (1, b2, 0))}</radialGradient>'
        f'<radialGradient id="br">{stops((0, r0, ra0), (.45, r1, ra1), (1, r1, 0))}</radialGradient>'
        f'<radialGradient id="du">{stops((.58, c["shade"], 0), (.8, c["shade"], c["shade_a"]), (.9, c["shade"], c["shade_a"] * .5), (1, c["shade"], 0))}</radialGradient>'
        f'<radialGradient id="sg0">{stops((0, c["core"], 1), (.16, g0, .95), (.34, g0, c["halo"]), (1, g0, 0))}</radialGradient>'
        f'<radialGradient id="sg1">{stops((0, c["core"], 1), (.16, g1, .95), (.34, g1, c["halo"]), (1, g1, 0))}</radialGradient>'
        f'<radialGradient id="kn">{stops((0, k0, .95), (.35, k1, .5), (1, k1, 0))}</radialGradient>'
        f'<radialGradient id="hp">{stops((0, d0, da0), (.45, d1, da1), (.75, d1, da2), (1, d1, 0))}</radialGradient>'
        f'<radialGradient id="dg">{stops((0, c["field"], .55), (1, c["field"], 0))}</radialGradient>'
        f'<linearGradient id="nf" x2="0" y2="1">{stops((.42, "#fff", 0), (.62, "#fff", 1))}</linearGradient>'
        f'<mask id="near"><rect x="0" y="0" width="{W}" height="{2 * CY}" fill="url(#nf)"/></mask>'
        f"{spk}</defs>"
    )


def bar_svg(theme):
    """The bar in the disk plane: a blue-white glow with two curved dust lanes on its leading edges."""
    c = THEMES[theme]
    lane = "M-128 30C-92 6-58-14 6-26"
    lanes = "".join(
        f'<path d="{lane}" transform="rotate({rot})" fill="none" stroke="{c["lane"]}" stroke-width="{sw}" '
        f'stroke-opacity="{op}" stroke-linecap="round"/>'
        for rot in (0, 180) for sw, op in ((14, .06), (7, .1), (2.4, .18)))
    return (f'<g transform="translate({W / 2} {CY}) scale(1 {INC})"><g class="bar">'
            f'<ellipse rx="132" ry="40" fill="url(#br)"/>{lanes}</g></g>')


def kf(pairs):
    """CSS keyframe blocks from (percent list, declarations, timing function or None)."""
    out = ""
    for pcts, decl, tf in pairs:
        sel = ",".join(f"{p * 100:.4g}%" for p in pcts)
        out += f"{sel}{{{decl}" + (f";animation-timing-function:{tf}" if tf else "") + "}"
    return out


def motion_css():
    """Keyframes for the shear --t, the matched turn --r and the carrier turn --q (see R1 above)."""
    vd = DWELL / (P_GAL * T)  # deg/s while the galaxy rests
    s1 = vd * (P_NAME - P_GAL) * T / Q1
    s3 = vd * (1 - P_HOLD) * T / Q3
    q_in = f"cubic-bezier(.3,{.3 * s1:.3f},.4,1)"
    q_out = f"cubic-bezier(.4,0,.7,{1 - .3 * s3:.3f})"
    wind_in, wind_out = "cubic-bezier(.45,0,.3,1)", "cubic-bezier(.55,0,.5,1)"
    wind = kf([((0, P_GAL), f"--t:1;--r:{-R1}", wind_in), ((P_NAME, P_HOLD), "--t:0;--r:0", wind_out), ((1,), f"--t:1;--r:{R3}", None)])
    drift = kf([((0,), f"--q:{-DWELL - Q1}", "linear"), ((P_GAL,), f"--q:{-Q1}", q_in),
                ((P_NAME, P_HOLD), "--q:0", q_out), ((1,), f"--q:{Q3}", None)])
    return f"@keyframes wind{{{wind}}}@keyframes drift{{{drift}}}"


def svg_banner(theme, stars, half_h, glow):
    c = THEMES[theme]
    xs = [s["x"] for s in stars]
    box = (max(abs(min(xs)), abs(max(xs))), half_h)
    R = W / 2 - 3
    text, cap_h = caption(theme)
    H = CAP_TOP + cap_h
    sa = c["star_a"]
    star_css = "".join(f".c{i}{{fill:{col};fill-opacity:{sa[i]}}}" for i, col in enumerate(c["star"]))
    size_css = ("".join(f".s{i} circle{{r:{v}px}}" for i, v in enumerate(SIZES))
                + "".join(f".q{i} circle{{r:{v}px}}" for i, v in enumerate(GSIZES))
                + "".join(f".p{i} circle{{r:{v}px}}" for i, v in enumerate(KSIZES))
                + "".join(f".o{i} circle{{r:{v}px}}" for i, v in enumerate(HSIZES)))
    g, n, h = (f"{p * 100:.4g}" for p in (P_GAL, P_NAME, P_HOLD))
    css = f"""<![CDATA[
@property --t{{syntax:'<number>';inherits:true;initial-value:0}}
@property --r{{syntax:'<number>';inherits:true;initial-value:0}}
@property --q{{syntax:'<number>';inherits:true;initial-value:0}}
.d{{--k:1.2;animation:wind {T}s infinite,drift {T}s infinite}}
{motion_css()}
.d circle,.d use{{--a:calc((var(--q) + var(--r) + var(--t)*var(--w))*1deg);transform:translate(calc((var(--x)*cos(var(--a)) - 2*var(--y)*sin(var(--a)))*.5px),calc((var(--x)*sin(var(--a)) + 2*var(--y)*cos(var(--a)))*{INC / 2}px)) scale(var(--k))}}
{star_css}{size_css}.g0{{fill:url(#sg0)}}.g1{{fill:url(#sg1)}}.k{{fill:url(#kn)}}.h{{fill:url(#hp)}}
.c1,.c4{{animation:tw 3.7s ease-in-out infinite}}.c4{{animation-duration:5.3s;animation-delay:-2s}}
.x{{animation:tw 2.9s ease-in-out infinite}}.x1{{animation-delay:-1s}}.x2{{animation-delay:-1.9s}}
.bar{{animation:bar {T}s linear infinite}}@keyframes bar{{to{{transform:rotate(360deg)}}}}
.gl{{opacity:0;animation:gl {T}s infinite}}
@keyframes gl{{0%,{float(n) - 4:.4g}%{{opacity:0;animation-timing-function:ease-out}}{n}%,{h}%{{opacity:1;animation-timing-function:ease-in}}{float(h) + 5:.4g}%,100%{{opacity:0}}}}
.h{{animation:hd {T}s infinite}}
@keyframes hd{{0%,{g}%{{opacity:1;animation-timing-function:ease-in-out}}{n}%,{h}%{{opacity:.3;animation-timing-function:ease-in-out}}100%{{opacity:1}}}}
.gx{{opacity:1;animation:gx {T}s infinite}}
@keyframes gx{{0%,{g}%{{opacity:1;animation-timing-function:ease-in-out}}{n}%,{h}%{{opacity:.7;animation-timing-function:ease-in-out}}100%{{opacity:1}}}}
.f{{animation:tw 5.5s ease-in-out infinite}}.f1{{animation-delay:-1.4s}}.f2{{animation-delay:-2.8s}}.f3{{animation-delay:-4.1s}}.f0{{animation:none}}
@keyframes tw{{0%,100%{{opacity:1}}50%{{opacity:.5}}}}
.ph{{visibility:hidden}}
@media (max-width:420px){{.d{{--k:2}}.dk{{visibility:hidden}}.ph{{visibility:visible}}}}
@media (prefers-reduced-motion:reduce){{.d,.f,.gl,.gx,.h,.c1,.c4,.x,.bar{{animation:none}}.d{{--t:0;--r:0;--q:0}}.gl{{opacity:1}}.gx{{opacity:.7}}.h{{opacity:.3}}}}
]]>"""
    disk = (
        '<g class="gx">'
        f'<ellipse cx="{W / 2}" cy="{CY}" rx="{R:.0f}" ry="{R * INC:.1f}" fill="url(#hz)"/>'
        + bar_svg(theme)
        + f'<ellipse cx="{W / 2}" cy="{CY}" rx="74" ry="50" fill="url(#bu)"/>'
        f'<ellipse cx="{W / 2}" cy="{CY}" rx="170" ry="{170 * INC:.1f}" fill="url(#du)" mask="url(#near)"/>'
        "</g>"
    )
    label = NP.esc(f"{NAME}, written in stars: a barred spiral galaxy spins its arms into the name and out again."
                   + (f" {NP.plain(CFG['role'])}" if CFG["role"] else ""))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="{label}">'
        f"<title>{label}</title><style>{css}</style>{defs_svg(theme)}"
        + field_svg(theme, box) + disk
        + f'<g transform="translate({W / 2} {CY})">{glow_image(glow, theme)}<g class="d">{star_svg(stars)}</g></g>'
        + text + "</svg>"
    )


# ---- the caption -----------------------------------------------------------------------------------------
CAP_TOP = 2 * CY - 2
PH_ROLE = 35  # the role on a phone (the banner is shown at ~0.4x there)
FONTS2 = {False: GEIST, True: GEIST}


def wrap(text, size, maxw, v):
    """Word-wrap `text` (with *emphasis*) into lines of even length; an emphasised phrase stays on one line."""
    runs = NP.spans(text)
    glued = [(t.replace(" ", "\u00a0") if e else t, e) for t, e in runs]
    if all(rich_lines([(t, e)], FONTS2, size, 10 ** 6, variations=v)[0][1] < 0.6 * maxw for t, e in glued if e):
        runs = glued
    lines = rich_lines(runs, FONTS2, size, maxw, variations=v)
    lo = maxw
    while lo > 120:
        trial = rich_lines(runs, FONTS2, size, lo - 8, variations=v)
        if len(trial) > len(lines):
            break
        lo, lines = lo - 8, trial
    return lines


def caption(theme):
    """Desktop: the role and the 'before' line; phone (<420 px): the role alone, big. Both end at the bottom.
    Returns (svg, height of the caption band)."""
    c = THEMES[theme]
    desk, phone = [], []
    y = 0.0
    rows = []
    if CFG["role"]:
        v = {False: {"wght": 330}, True: {"wght": 540}}
        rows += [(line, w, 25, v, {False: c["text"], True: c["accent"]}) for line, w in wrap(CFG["role"], 25, 790, v)]
    nrole = len(rows)
    if CFG["before"]:
        v = {False: {"wght": 330}, True: {"wght": 460}}
        rows += [(line, w, 18, v, {False: c["muted"], True: c["muted"]}) for line, w in wrap(CFG["before"], 18, 790, v)]
    for i, (line, w, s, v, fl) in enumerate(rows):
        y += s * 0.73 if i == 0 else (s * 1.42 if (i < nrole) == (i - 1 < nrole) else 25 * 0.36 + 12 + s * 0.73)
        svg, _ = rich_path(line, FONTS2, s, variations=v, fills=fl)
        svg = lean(svg)
        desk.append((y, (W - w) / 2, svg))
    dh = y + (9 if rows else 0)
    py = 0.0
    if CFG["role"]:
        v = {False: {"wght": 380}, True: {"wght": 600}}
        for i, (line, w) in enumerate(wrap(CFG["role"], PH_ROLE, 800, v)):
            py += PH_ROLE * (0.73 if i == 0 else 1.3)
            svg, _ = rich_path(line, FONTS2, PH_ROLE, variations=v, fills={False: c["text"], True: c["accent"]})
            svg = lean(svg)
            phone.append((py, (W - w) / 2, svg))
        py += 13
    band = math.ceil(max(dh, py)) + 22 if (dh or py) else 0
    out = ['<g class="dk">'] + [f'<g transform="translate({fmt(x, 2)} {fmt(CAP_TOP + band - dh + yy, 2)})">{s}</g>' for yy, x, s in desk] + ["</g>"]
    out += ['<g class="ph">'] + [f'<g transform="translate({fmt(x, 2)} {fmt(CAP_TOP + band - py + yy, 2)})">{s}</g>' for yy, x, s in phone] + ["</g>"]
    return "".join(out), band


# ---- link buttons ----------------------------------------------------------------------------------------
def link_svg(theme, label):
    """A pill with a six-point diffraction star and the label in Geist Mono capitals."""
    c = THEMES[theme]
    d, w, _, _ = text_path(MONO, label.upper(), 12, 1.0, {"wght": 470})
    pad, star = 13, 16
    Wb = math.ceil(w + 2 * pad + star)
    Hb = 30
    sx, sy = pad + 4, Hb / 2
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wb}" height="{Hb}" viewBox="0 0 {Wb} {Hb}" role="img" aria-label="{NP.esc(label)}">'
        f'<rect x=".5" y=".5" width="{Wb - 1}" height="{Hb - 1}" rx="{(Hb - 1) / 2}" fill="none" stroke="{c["line"]}"/>'
        f'<circle cx="{sx}" cy="{sy}" r="1.6" fill="{c["accent"]}"/>'
        f'<path d="{spikes(sx, sy, 6, 1.05)}" fill="{c["accent"]}"/>'
        f'<path fill="{c["text"]}" transform="translate({pad + star} {Hb / 2 + 4.3})" d="{rel_path(d)}"/></svg>'
    )


def main():
    stars, size, half_h, nlines, glow = make_stars()
    for theme in ("dark", "light"):
        NP.write(theme, svg_banner(theme, stars, half_h, glow))
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"]))
    print(f"{NAME}: {len(stars)} stars, name {size:.0f} px in {nlines} line(s)")


if __name__ == "__main__":
    main()
