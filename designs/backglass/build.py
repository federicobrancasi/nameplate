#!/usr/bin/env python3
"""Backglass: the name as the title of a pinball machine, in attract mode.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs backglass

The banner is the machine's backglass: screen-printed art (a starburst with halftone rays, a comet with a 70s
rainbow streak, a ringed steel-ball planet, a big planet's horizon in halftone) with the name in fat 70s pinball
lettering (Shrikhand, warped into an arch, outlined twice, extruded, with an inline highlight), the role on a
painted ribbon, and a black display panel with two orange 14-segment plasma displays (seg14.py) and status lamps.
Everything is vector. The attract-mode light show is CSS keyframes with step timing, so lamps snap on and off
like the real thing: on arrival the letters power up one by one and blink (each with a hot spot from the bulb
behind the glass), then a short run of dark lamps chases through them, out and back; a beam turns round the rays,
flashers fire on the planet and the comet, chaser lamps run out from the middle of the panel, glints and stars
twinkle, the top display runs a message (the "before" line, else the role, then the website) and the bottom one
pages the name with PRESS START and FREE PLAY. The loops are steady, without long holds, and their periods aren't
whole seconds, so the show looks alive whenever you look (and Safari's speed check sees what Chrome sees). Under 520 px wide the title shrinks a
little, the role moves to a bigger ribbon of up to three lines and the displays grow. The buttons are the
panel's lit status lamps. Needs numpy, fontTools and uharfbuzz.
"""
import math
import os
import sys

import numpy as np
import uharfbuzz as hb
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nameplate as NP
import seg14
from nptext import fit, measure, rich_lines, text_path

CFG = NP.config()
NAME = CFG["name"]

TITLE_FONT = NP.font("Shrikhand", "Shrikhand-Regular.ttf")
SIGN = NP.font("BigShouldersDisplay", "BigShouldersDisplay[wght].ttf")

W, H = 1200, 600
FOOT = 12                  # transparent room under the glass, so the buttons sit at the right distance
TRIM = 12                  # the backbox moulding around the glass
PANEL_H = 150              # the black display panel at the bottom of the glass
ART_B = H - TRIM - PANEL_H  # bottom of the painted art
CX = W / 2

THEMES = {
    "dark": {
        "sky0": "#05041a", "sky1": "#12083a", "sky2": "#3b0b5c",
        "rayA": "#1a0c46", "rayB": "#241058", "rayDot": "#ff2f8e", "rayLit": "#ff5fb4",
        "halo": "#ff3d9a",
        "horizon0": "#0d1f6b", "horizon1": "#06103d", "rim": "#36e2ff", "hDot": "#2a6cff", "band": "#36e2ff",
        "star": "#fff6c8",
        "face0": "#fff27a", "face1": "#ffb000", "face2": "#ff3b3b", "dim": ["#ff9a5c", "#e8337a", "#8f1f9e"], "glow": "#ff4fa8", "hot": 0.6,
        "outline": "#05030f", "outer": "#4fe9ff", "ext0": "#9b1fa8", "ext1": "#3a0a55",
        "ribbon": "#ff2f8e", "ribbonDark": "#a3125a", "ribbonText": "#fff6e0", "ribbonEm": "#fff27a",
        "ribbonEdge": "#05030f",
        "panel": "#050407", "bezel": "#2a2830", "bezelHi": "#6f6c7a", "pin": "#ff2f8e",
        "seg": "#ff6a1f", "segGhost": "#1c0a06",
        "lampOff": "#3a2a24", "lampOn": "#ffcf5a", "labelOff": "#3b2820", "labelOn": "#ff8a3d",
        "trim": "#0a0a0d", "trimHi": "#6c6a75",
        "ball0": "#f4f6ff", "ball1": "#9aa3c7", "ball2": "#2b2f55", "ring": "#ffb000",
        "sheen": 0.05, "streak": ["#fff27a", "#ff8a00", "#ff2f8e"],
    },
    "light": {
        "sky0": "#fff6df", "sky1": "#ffeec6", "sky2": "#ffd9a0",
        "rayA": "#fff1d2", "rayB": "#ffe2a8", "rayDot": "#f0452b", "rayLit": "#ffb21f",
        "halo": "#ffffff",
        "horizon0": "#11a3a0", "horizon1": "#0a6a78", "rim": "#ffffff", "hDot": "#0b4f66", "band": "#ffe2a8",
        "star": "#f0452b",
        "face0": "#ffe14d", "face1": "#ff9a00", "face2": "#ea1f3d", "dim": ["#ff9466", "#ea3a6a", "#a3206e"], "glow": "#fff1a8", "hot": 0.5,
        "outline": "#16122e", "outer": "#ffffff", "ext0": "#24307a", "ext1": "#0f1640",
        "ribbon": "#1d2a78", "ribbonDark": "#0f1640", "ribbonText": "#fff6df", "ribbonEm": "#ffd23c",
        "ribbonEdge": "#16122e",
        "panel": "#0b0a0e", "bezel": "#2a2830", "bezelHi": "#9a97a4", "pin": "#11a3a0",
        "seg": "#ff5a14", "segGhost": "#1c0a06",
        "lampOff": "#3a2a24", "lampOn": "#ffcf5a", "labelOff": "#3b2820", "labelOn": "#ff8a3d",
        "trim": "#1a1820", "trimHi": "#b8b5c2",
        "ball0": "#ffffff", "ball1": "#a8b0cf", "ball2": "#33395f", "ring": "#f0452b",
        "sheen": 0.11, "streak": ["#ffd23c", "#ff7a00", "#e3122b"],
    },
}


def f1(v):
    s = "%.1f" % v
    return s[:-2] if s.endswith(".0") else ("-0" if s == "-0.0" else s)


# ---------------------------------------------------------------------------------------------------- outlines

class FlatPen(BasePen):
    """Glyph contours as polylines (font units), curves flattened."""

    def __init__(self, glyphset, tol):
        super().__init__(glyphset)
        self.contours, self.tol = [], tol

    def _moveTo(self, p):
        self.contours.append([p])

    def _lineTo(self, p):
        self.contours[-1].append(p)

    def _curveToOne(self, p1, p2, p3):
        p0 = self.contours[-1][-1]
        n = max(2, int(math.dist(p0, p1) + math.dist(p1, p2) + math.dist(p2, p3)) // self.tol)
        for i in range(1, n + 1):
            t = i / n
            a = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
            self.contours[-1].append((a[0] * p0[0] + a[1] * p1[0] + a[2] * p2[0] + a[3] * p3[0],
                                      a[0] * p0[1] + a[1] * p1[1] + a[2] * p2[1] + a[3] * p3[1]))

    def _qCurveToOne(self, p1, p2):
        p0 = self.contours[-1][-1]
        n = max(2, int(math.dist(p0, p1) + math.dist(p1, p2)) // self.tol)
        for i in range(1, n + 1):
            t = i / n
            a = (1 - t) ** 2, 2 * (1 - t) * t, t * t
            self.contours[-1].append((a[0] * p0[0] + a[1] * p1[0] + a[2] * p2[0], a[0] * p0[1] + a[1] * p1[1] + a[2] * p2[1]))

    def _closePath(self):
        pass

    _endPath = _closePath


_fonts = {}


def shaped(path, text, size, tracking=0.0):
    """[(contours as numpy arrays in px, baseline y=0, y down), x0, advance] per glyph, and the total width."""
    if path not in _fonts:
        blob = hb.Blob.from_file_path(path)
        face = hb.Face(blob)
        tt = TTFont(path)
        _fonts[path] = (hb.Font(face), tt, face.upem)
    font, tt, upem = _fonts[path]
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {"kern": True, "liga": True})
    gs, order = tt.getGlyphSet(), tt.getGlyphOrder()
    sc = size / upem
    x, out = 0.0, []
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        pen = FlatPen(gs, max(4, upem // 120))
        gs[order[info.codepoint]].draw(pen)
        cs = []
        for c in pen.contours:
            a = np.array(c, float) * [sc, -sc] + [x + pos.x_offset * sc, -pos.y_offset * sc]
            if len(a) > 2:
                cs.append(subdivide(a, 5.0))
        out.append((cs, x, pos.x_advance * sc))
        x += pos.x_advance * sc + tracking
    return out, x - tracking


def subdivide(a, step):
    pts = [a[0]]
    closed = np.vstack([a, a[:1]])
    for p, q in zip(closed[:-1], closed[1:]):
        n = max(1, int(math.ceil(math.dist(p, q) / step)))
        for i in range(1, n + 1):
            pts.append(p + (q - p) * i / n)
    return np.array(pts[:-1])


def rdp(a, eps):
    """Ramer-Douglas-Peucker on a closed ring: split at the point farthest from the first, simplify both halves."""
    if len(a) > 1 and np.allclose(a[0], a[-1]):
        a = a[:-1]
    if len(a) < 4:
        return a
    k = int(np.argmax(np.hypot(*(a - a[0]).T)))
    left = _rdp_open(a[:k + 1], eps)
    right = _rdp_open(np.vstack([a[k:], a[:1]]), eps)
    return np.vstack([left[:-1], right[:-1]])


def _rdp_open(a, eps):
    if len(a) < 3:
        return a
    keep = np.zeros(len(a), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(a) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        p, q = a[i], a[j]
        d = q - p
        n = math.hypot(*d) or 1e-9
        seg = a[i + 1:j]
        dist = np.abs(d[0] * (seg[:, 1] - p[1]) - d[1] * (seg[:, 0] - p[0])) / n
        k = int(np.argmax(dist))
        if dist[k] > eps:
            keep[i + 1 + k] = True
            stack += [(i, i + 1 + k), (i + 1 + k, j)]
    return a[keep]


def ring_d(a):
    r = np.round(a * 10).astype(int)
    out = [f"M{f1(r[0,0]/10)} {f1(r[0,1]/10)}"]
    prev = r[0]
    for p in r[1:]:
        dx, dy = p - prev
        if dx or dy:
            out.append(f"l{f1(dx/10)} {f1(dy/10)}")
        prev = p
    return "".join(out) + "z"


def poly_d(points):
    return "M" + "L".join(f"{f1(x)} {f1(y)}" for x, y in points) + "Z"


def mix(a, b, t):
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join("%02x" % round(x + (y - x) * t) for x, y in zip(pa, pb))


def pct(t, total):
    return f"{100 * t / total:.2f}".rstrip("0").rstrip(".") + "%"


# ---------------------------------------------------------------------------------------------------- title

def title_lines():
    lines = NP.split_two(NAME.upper())
    if len(lines) == 2 and measure(TITLE_FONT, NAME.upper(), 100) < 560:
        lines = [NAME.upper()]
    return lines


def warp_arch(cs, hw, cap, base, top):
    """Lift a line into a 70s arch: the baseline rises by `base` at the centre, the cap line by `top`."""
    out = []
    for a in cs:
        u = np.clip(a[:, 0] / hw, -1.2, 1.2)
        t = -a[:, 1] / cap
        lift = (1 - u * u)
        b = a.copy()
        b[:, 1] = a[:, 1] - (base + (top - base) * t) * lift
        out.append(b)
    return out


def build_title(max_w, max_cap):
    """Glyph rings per line, centred on x=0, arched, stacked from y=0. Returns (lines, height, size, cap)."""
    lines = title_lines()
    caps = 0.70  # Shrikhand's cap height / em
    if len(lines) == 1:
        max_cap *= 1.4
    size = min(max_cap / caps, *(fit(TITLE_FONT, l, 400, max_w) for l in lines))
    cap = caps * size
    placed = []
    for text in lines:
        glyphs, width = shaped(TITLE_FONT, text, size, tracking=-0.01 * size)
        hw = width / 2 + 0.06 * size
        k = min(1.0, width / (0.6 * max_w))
        rings = []
        for cs, x0, adv in glyphs:
            cs = [cc - [width / 2, 0] for cc in cs]
            cs = warp_arch(cs, hw, cap, 0.07 * cap * k, 0.17 * cap * k)
            rings.append([rdp(cc, 0.12) for cc in cs])
        allp = np.vstack([cc for g in rings for cc in g])
        placed.append({"text": text, "glyphs": rings, "top": allp[:, 1].min(), "bot": allp[:, 1].max(), "width": width})
    y = 0.0
    for p in placed:
        dy = y - p["top"]
        p["glyphs"] = [[cc + [0, dy] for cc in g] for g in p["glyphs"]]
        y += (p["bot"] - p["top"]) + 0.16 * cap
    return placed, y - 0.16 * cap, size, cap


# ---------------------------------------------------------------------------------------------------- art

def star_d(cx, cy, r, k=0.22, n=4, rot=0.0):
    pts = []
    for i in range(2 * n):
        a = rot + math.pi * i / n - math.pi / 2
        rr = r if i % 2 == 0 else r * k
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return poly_d(pts)


def dot_d(x, y, r):
    return f"M{f1(x - r)} {f1(y)}a{f1(r)} {f1(r)} 0 1 0 {f1(2*r)} 0a{f1(r)} {f1(r)} 0 1 0 {f1(-2*r)} 0"


SWEEP = 2.9   # one turn of the beam over the rays (not a multiple of a second, so it never looks stuck)
CHASE_LETTER = 0.11  # seconds per step of the dark run through the title's letters
N_RAYS = 36


def banner(theme, title, layout):
    c = THEMES[theme]
    lines, t_h, t_size, cap = title
    bx, by = layout["burst"]
    defs, body = [], []

    # -- glass, sky
    defs.append(f'<clipPath id="glass"><rect x="{TRIM}" y="{TRIM}" width="{W-2*TRIM}" height="{H-2*TRIM}" rx="6"/></clipPath>')
    defs.append(f'<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["sky0"]}"/>'
                f'<stop offset=".55" stop-color="{c["sky1"]}"/><stop offset="1" stop-color="{c["sky2"]}"/></linearGradient>')
    body.append(f'<rect x="0" y="0" width="{W}" height="{ART_B}" fill="url(#sky)"/>')
    defs.append('<radialGradient id="flash"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset=".25" stop-color="#e8f6ff" stop-opacity=".55"/>'
                '<stop offset="1" stop-color="#bfe8ff" stop-opacity="0"/></radialGradient>')

    # -- starburst: alternating solid and halftone rays from behind the title
    def wedge(k, r1, r0=0.0):
        a0 = 2 * math.pi * k / N_RAYS - math.pi / 2
        a1 = 2 * math.pi * (k + 1) / N_RAYS - math.pi / 2
        pts = [(bx + r0 * math.cos(a0), by + r0 * math.sin(a0)), (bx + r1 * math.cos(a0), by + r1 * math.sin(a0)),
               (bx + r1 * math.cos(a1), by + r1 * math.sin(a1))]
        return poly_d(pts + ([(bx + r0 * math.cos(a1), by + r0 * math.sin(a1))] if r0 else []))

    R = 760  # reaches every corner of the art from the burst
    rays = [wedge(k, R) for k in range(N_RAYS)]
    defs.append(f'<pattern id="dots" width="9" height="9" patternUnits="userSpaceOnUse" patternTransform="rotate(15)">'
                f'<circle cx="4.5" cy="4.5" r="1.9" fill="{c["rayDot"]}"/></pattern>')
    body.append(f'<path fill="{c["rayA"]}" d="{"".join(rays[0::2])}"/>')
    body.append(f'<path fill="{c["rayB"]}" d="{"".join(rays[1::2])}"/>')
    body.append(f'<path fill="url(#dots)" fill-opacity=".8" d="{"".join(wedge(k, R, 150) for k in range(1, N_RAYS, 2))}"/>')
    defs.append(f'<radialGradient id="halo" gradientUnits="userSpaceOnUse" cx="{f1(bx)}" cy="{f1(by)}" r="420">'
                f'<stop offset="0" stop-color="{c["halo"]}" stop-opacity=".55"/><stop offset=".5" stop-color="{c["halo"]}" stop-opacity=".18"/>'
                f'<stop offset="1" stop-color="{c["halo"]}" stop-opacity="0"/></radialGradient>')
    body.append(f'<rect width="{W}" height="{ART_B}" fill="url(#halo)"/>')

    # ray sweep (lamp overlays): every ray has a lit copy, a beam turns round
    defs.append(f'<radialGradient id="beam" gradientUnits="userSpaceOnUse" cx="{f1(bx)}" cy="{f1(by)}" r="700">'
                f'<stop offset=".1" stop-color="{c["rayLit"]}" stop-opacity="0"/><stop offset=".3" stop-color="{c["rayLit"]}" stop-opacity=".5"/>'
                f'<stop offset="1" stop-color="{c["rayLit"]}" stop-opacity="0"/></radialGradient>')
    sweep = [f'<path class="rs" style="animation-delay:{f1(-SWEEP * (1 - k / N_RAYS))}s" d="{wedge(k, R, 300)}"/>' for k in range(N_RAYS)]
    body.append(f'<g fill="url(#beam)">{"".join(sweep)}</g>')

    # -- stars
    r = np.random.default_rng(7)
    stars, tw = [], []
    for i in range(80):
        x, y = r.uniform(TRIM, W - TRIM), r.uniform(TRIM, ART_B - 60)
        if abs(x - bx) < 470 and y < layout["title_top"] + t_h * 0.9:
            continue
        s = r.choice([1.2, 1.6, 2.2, 3.4, 6.0], p=[.35, .3, .2, .1, .05])
        d = star_d(x, y, s * 1.8, k=0.18) if s > 3 else dot_d(x, y, s / 2)
        (tw if s >= 2.2 else stars).append(d)
    body.append(f'<path fill="{c["star"]}" fill-opacity=".75" d="{"".join(stars)}"/>')
    for i, d in enumerate(tw):
        body.append(f'<path class="tw" fill="{c["star"]}" style="animation-duration:{f1(2.3 + (i * 0.37) % 2.1)}s;animation-delay:-{f1((i * 0.91) % 3)}s" d="{d}"/>')

    # -- a comet with a 70s rainbow streak, shooting in from the top left
    hx, hy, ang, length = *layout["comet"], 330
    bands = c["streak"]
    bw = 9.0
    ux, uy = -math.cos(ang), -math.sin(ang)
    nx, ny = -uy, ux
    shapes = []
    for b, col in enumerate(bands):
        off = (b - (len(bands) - 1) / 2) * bw
        left, right = [], []
        for i in range(25):
            f = i / 24
            bend = 26 * f * f
            x = hx + ux * length * f + nx * (off * (1 - 0.35 * f) + bend)
            y = hy + uy * length * f + ny * (off * (1 - 0.35 * f) + bend)
            half = bw / 2 * (1 - f) ** 0.8 + 0.2
            left.append((x + nx * half, y + ny * half))
            right.append((x - nx * half, y - ny * half))
        shapes.append((col, poly_d(left + right[::-1])))
    keyline = "".join(d for _, d in shapes)
    body.append(f'<path stroke="{c["outline"]}" stroke-width="5" stroke-linejoin="round" d="{keyline}"/>')
    body.append("".join(f'<path fill="{col}" d="{d}"/>' for col, d in shapes))
    body.append(f'<circle cx="{f1(hx)}" cy="{f1(hy)}" r="{f1(bw * 1.9)}" fill="{c["star"]}" stroke="{c["outline"]}" stroke-width="3"/>')
    body.append(f'<path fill="{c["star"]}" d="{star_d(hx, hy, bw * 4.2, k=0.16, n=4, rot=0.3)}"/>')
    body.append(f'<circle class="fl2" cx="{f1(hx)}" cy="{f1(hy)}" r="{f1(bw * 7)}" fill="url(#flash)"/>')

    # -- the horizon of a big planet, in halftone
    hy = ART_B - 70
    defs.append(f'<linearGradient id="hz" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["horizon0"]}"/>'
                f'<stop offset="1" stop-color="{c["horizon1"]}"/></linearGradient>')
    defs.append(f'<pattern id="hdots" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(30)">'
                f'<circle cx="4" cy="4" r="1.6" fill="{c["hDot"]}"/></pattern>')
    hr = 2600
    hcy = hy + hr
    # only the visible cap of the planet, so the renderer never handles a 5000-unit circle
    def arc(r):
        pts = []
        for i in range(41):
            x = -20 + (W + 40) * i / 40
            pts.append((x, hcy - math.sqrt(r * r - (x - CX) ** 2)))
        return pts

    def arc_d(r):
        return "M" + "L".join(f"{f1(x)} {f1(y)}" for x, y in arc(r))

    cap_d = poly_d(arc(hr) + [(W + 20, ART_B + 4), (-20, ART_B + 4)])
    body.append(f'<path fill="url(#hz)" d="{cap_d}"/>')
    body.append(f'<path fill="url(#hdots)" fill-opacity=".8" d="{cap_d}"/>')
    body.append(f'<g fill="none" stroke="{c["band"]}" stroke-opacity=".55"><path stroke-width="7" d="{arc_d(hr - 24)}"/>'
                f'<path stroke-width="3" d="{arc_d(hr - 46)}"/></g>')
    body.append(f'<path fill="none" stroke="{c["rim"]}" stroke-width="3" d="{arc_d(hr)}"/>')
    body.append(f'<path fill="none" stroke="{c["rim"]}" stroke-width="2" stroke-opacity=".35" d="{arc_d(hr + 5)}"/>')

    # -- the steel ball planet with its ring
    px, py, pr = layout["ball"]
    defs.append(f'<radialGradient id="ball" cx=".38" cy=".32" r=".75"><stop offset="0" stop-color="{c["ball0"]}"/>'
                f'<stop offset=".45" stop-color="{c["ball1"]}"/><stop offset=".52" stop-color="{c["ball2"]}"/>'
                f'<stop offset=".8" stop-color="{c["ball1"]}"/><stop offset="1" stop-color="{c["ball2"]}"/></radialGradient>')
    ring = (f'<ellipse cx="{px}" cy="{py}" rx="{f1(pr*1.9)}" ry="{f1(pr*0.42)}" fill="none" stroke="{c["ring"]}" '
            f'stroke-width="{f1(pr*0.16)}" transform="rotate(-14 {px} {py})"/>')
    defs.append(f'<clipPath id="ringback"><rect x="0" y="0" width="{W}" height="{py}" transform="rotate(-14 {px} {py})"/></clipPath>')
    defs.append(f'<clipPath id="ringfront"><rect x="0" y="{py}" width="{W}" height="{H}" transform="rotate(-14 {px} {py})"/></clipPath>')
    body.append(f'<g clip-path="url(#ringback)">{ring}</g>')
    body.append(f'<circle cx="{px}" cy="{py}" r="{pr}" fill="url(#ball)" stroke="{c["outline"]}" stroke-width="3"/>')
    body.append(f'<g clip-path="url(#ringfront)">{ring}</g>')
    body.append(f'<circle class="fl" cx="{px}" cy="{py}" r="{f1(pr*2.2)}" fill="url(#flash)"/>')

    # -- the title
    tb, glows = [], []
    ext_n, ext_step = 9, max(1.4, cap * 0.022)
    s_out = max(2.5, cap * 0.07)
    s_blk = max(1.6, cap * 0.04)
    defs.append(f'<linearGradient id="face" x1="0" y1="0" x2="0" y2="1"><stop offset=".05" stop-color="{c["face0"]}"/>'
                f'<stop offset=".5" stop-color="{c["face1"]}"/><stop offset=".95" stop-color="{c["face2"]}"/></linearGradient>')
    dim = c["dim"]
    defs.append(f'<linearGradient id="dim" x1="0" y1="0" x2="0" y2="1"><stop offset=".05" stop-color="{dim[0]}"/>'
                f'<stop offset=".5" stop-color="{dim[1]}"/><stop offset=".95" stop-color="{dim[2]}"/></linearGradient>')
    defs.append(f'<radialGradient id="hot"><stop offset="0" stop-color="#fff" stop-opacity="{c["hot"]}"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>')
    defs.append(f'<radialGradient id="lglow"><stop offset="0" stop-color="{c["glow"]}" stop-opacity=".75"/><stop offset="1" stop-color="{c["glow"]}" stop-opacity="0"/></radialGradient>')
    letter = 0
    for n, p in enumerate(lines):
        ids = []
        for gi, g in enumerate(p["glyphs"]):
            if g:
                gid = f"g{n}_{gi}"
                defs.append(f'<path id="{gid}" d="{"".join(ring_d(cc) for cc in g)}"/>')
                ids.append((gid, g))
        use = "".join(f'<use href="#{i}"/>' for i, _ in ids)
        defs.append(f'<g id="L{n}">{use}</g>')
        for k in range(ext_n, 0, -1):
            col = mix(c["ext1"], c["ext0"], 1 - (k - 1) / max(1, ext_n - 1))
            tb.append(f'<use href="#L{n}" x="{f1(k*ext_step*0.25)}" y="{f1(k*ext_step)}" fill="{col}" stroke="{col}" stroke-width="{f1(2*(s_out+s_blk))}"/>')
        tb.append(f'<use href="#L{n}" fill="{c["outer"]}" stroke="{c["outer"]}" stroke-width="{f1(2*(s_out+s_blk))}"/>')
        tb.append(f'<use href="#L{n}" fill="{c["outline"]}" stroke="{c["outline"]}" stroke-width="{f1(2*s_blk)}"/>')
        y0 = min(cc[:, 1].min() for _, g in ids for cc in g)
        y1 = max(cc[:, 1].max() for _, g in ids for cc in g)
        defs.append(f'<linearGradient id="face{n}" href="#face" gradientUnits="userSpaceOnUse" x1="0" y1="{f1(y0)}" x2="0" y2="{f1(y1)}"/>')
        defs.append(f'<linearGradient id="dim{n}" href="#dim" gradientUnits="userSpaceOnUse" x1="0" y1="{f1(y0)}" x2="0" y2="{f1(y1)}"/>')
        tb.append(f'<g fill="url(#dim{n})">{use}</g>')
        lit, hot = [], []
        for gid, g in ids:
            allp = np.vstack(g)
            gx, gy, gw = allp[:, 0].mean(), allp[:, 1].mean(), np.ptp(allp[:, 0])
            glows.append(f'<ellipse class="lt l{letter}" cx="{f1(gx)}" cy="{f1(gy)}" rx="{f1(max(gw, cap) * 0.95)}" ry="{f1(cap*0.85)}"/>')
            lit.append(f'<use class="lt l{letter}" href="#{gid}"/>')
            # the bulb behind the glass shows through the ink as a hot spot
            defs.append(f'<radialGradient id="h{letter}" href="#hot" gradientUnits="userSpaceOnUse" cx="{f1(gx)}" cy="{f1(gy - cap * 0.08)}" '
                        f'r="{f1(max(gw * 0.55, cap * 0.42))}"/>')
            hot.append(f'<use class="lt l{letter}" href="#{gid}" fill="url(#h{letter})"/>')
            letter += 1
        tb.append(f'<g fill="url(#face{n})">{"".join(lit)}</g>')
        defs.append(f'<clipPath id="cl{n}">{use}</clipPath>')
        tb.append("".join(hot))
        tb.append(f'<g clip-path="url(#cl{n})" fill="none" stroke="#fff" stroke-opacity=".8" stroke-width="{f1(max(1.2, cap*0.035))}" '
                  f'transform="translate({f1(cap*0.02)} {f1(cap*0.026)})">{use}</g>')
    # glints on the lettering, like the sparkles painted on a chrome logo
    spark = []
    picks = [(0, 0, 0.22, 0.12), (len(lines) - 1, -1, 0.8, 0.14)] + ([(0, len(lines[0]["glyphs"]) // 2, 0.6, 0.1)] if len(lines[0]["glyphs"]) > 3 else [])
    for j, (ln, gi, fx, fy) in enumerate(picks):
        g = [gg for gg in lines[ln]["glyphs"] if gg]
        allp = np.vstack(g[gi])
        x = allp[:, 0].min() + fx * np.ptp(allp[:, 0])
        y = allp[:, 1].min() + fy * np.ptp(allp[:, 1])
        spark.append(f'<path class="sp" style="animation-duration:{2.9 + 0.8 * j:.1f}s;animation-delay:-{0.7 * j + 0.4:.1f}s" '
                     f'd="{star_d(x, y, cap * 0.2, k=0.13)}{star_d(x, y, cap * 0.09, k=0.3, rot=math.pi / 4)}"/>')
    tb.append(f'<g fill="#fff">{"".join(spark)}</g>')
    body.append(f'<g class="tt" transform="translate({f1(CX)} {f1(layout["title_top"])})"><g fill="url(#lglow)">{"".join(glows)}</g>{"".join(tb)}</g>')

    body.append(layout["ribbon"](c))
    body.append(layout["panel"](c, defs))

    # -- glass sheen and the moulding
    sk = 0.55
    bands = [(790, 70), (885, 26)]
    refl = "".join(poly_d([(x, 0), (x + w, 0), (x + w - sk * ART_B, ART_B), (x - sk * ART_B, ART_B)]) for x, w in bands)
    body.append(f'<path fill="#fff" fill-opacity="{c["sheen"]}" d="{refl}"/>')
    trim = (f'<rect x="{TRIM/2}" y="{TRIM/2}" width="{W-TRIM}" height="{H-TRIM}" rx="12" fill="none" stroke="{c["trim"]}" stroke-width="{TRIM}"/>'
            f'<rect x="{TRIM-1}" y="{TRIM-1}" width="{W-2*TRIM+2}" height="{H-2*TRIM+2}" rx="7" fill="none" stroke="{c["trimHi"]}" stroke-width="1.5"/>'
            f'<rect x=".75" y=".75" width="{W-1.5}" height="{H-1.5}" rx="17" fill="none" stroke="{c["trimHi"]}" stroke-opacity=".5" stroke-width="1.5"/>')

    css = lamp_css(letter) + layout["panel_css"]
    label = NP.esc(NAME + (". " + NP.plain(CFG["role"]) if CFG["role"] else "") + " The title of a pinball backglass in attract mode.")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H + FOOT}" width="100%" role="img" aria-label="{label}">'
            f'<title>{label}</title><style>{css}</style><defs>{"".join(defs)}</defs>'
            f'<g clip-path="url(#glass)">{"".join(body)}</g>{trim}</svg>')


def lamp_css(n):
    """The title's lamps. On arrival they power up: the letters light one by one and blink three times. Then the
    attract loop: all lit, with a short run of dark lamps chasing through the letters, left to right and back."""
    css = []
    up = min(0.1, 1.8 / max(1, n))
    blink0 = 0.2 + up * n + 0.3
    intro = blink0 + 3 * 0.36 + 0.5
    step = CHASE_LETTER
    gap = min(2, max(1, n // 6))
    pause = 3   # steps with no dark lamp at each end
    loop = 2 * (n + gap + pause) * step
    for i in range(n):
        keys = [(0, 0), (0.2 + up * i, 1)]
        for b in range(3):
            keys += [(blink0 + 0.36 * b, 0), (blink0 + 0.36 * b + 0.18, 1)]
        k = "".join(f"{pct(tt, intro)}{{opacity:{v}}}" for tt, v in keys)
        css.append(f"@keyframes l{i}{{{k}100%{{opacity:1}}}}")
        # the run goes out and back: letter i is dark while the run passes over it, both ways
        out_t = (i + pause) * step
        back_t = loop / 2 + (n - 1 - i + pause) * step
        k = (f"0%{{opacity:1}}{pct(out_t, loop)}{{opacity:0}}{pct(out_t + gap * step, loop)}{{opacity:1}}"
             f"{pct(back_t, loop)}{{opacity:0}}{pct(back_t + gap * step, loop)}{{opacity:1}}")
        css.append(f"@keyframes r{i}{{{k}}}.l{i}{{animation:l{i} {intro:.2f}s step-end,r{i} {loop:.2f}s step-end {intro:.2f}s infinite}}")
    css.append(".lt{opacity:0}")
    css.append(f".rs{{opacity:0;animation:rs {SWEEP:g}s step-end infinite}}@keyframes rs{{0%{{opacity:1}}{pct(SWEEP/N_RAYS*1.5, SWEEP)}{{opacity:.45}}{pct(SWEEP/N_RAYS*3, SWEEP)}{{opacity:0}}}}")
    css.append(".tw{animation:tw 3s step-end infinite}@keyframes tw{0%{opacity:1}40%{opacity:.25}55%{opacity:1}}")
    css.append(".sp{opacity:0;animation:sp 3s step-end infinite}@keyframes sp{0%{opacity:0}72%{opacity:.55}77%{opacity:1}86%{opacity:.5}91%{opacity:0}}")
    css.append(".fl{opacity:0;animation:fl 6.7s step-end infinite}@keyframes fl{0%{opacity:0}80%{opacity:1}82%{opacity:0}85%{opacity:1}87%{opacity:0}90%{opacity:1}92%{opacity:0}}")
    css.append(".fl2{opacity:0;animation:fl2 5.3s step-end -2s infinite}@keyframes fl2{0%{opacity:0}85%{opacity:1}88%{opacity:0}91%{opacity:1}94%{opacity:0}}")
    css.append("@media (prefers-reduced-motion:reduce){.lt,.rs,.tw,.sp,.fl,.fl2,.ch,.pg,.sc,.bl{animation:none!important}.lt{opacity:1}.pg0{visibility:visible!important}}")
    return "".join(css)


# ---------------------------------------------------------------------------------------------------- ribbon

RIB_FONTS = {False: SIGN, True: SIGN}
RIB_VAR = {False: {"wght": 800}, True: {"wght": 900}}


def ribbon_height(size, n):
    return size * 0.92 + size * 1.08 * (n - 1) + 22


def ribbon_text(sizes, max_w, max_h=None, max_lines=2):
    """The largest size (from `sizes`, largest first) whose wrapped role fits; returns (size, lines)."""
    runs = [(t.upper(), e) for t, e in NP.spans(CFG["role"])]
    best = None
    for size in sizes:
        lines = rich_lines(runs, RIB_FONTS, size, max_w, RIB_VAR)
        if len(lines) > 1:  # balance the lines: the narrowest measure that still gives as many lines
            lo, hi = max_w * 0.4, max_w
            for _ in range(14):
                mid = (lo + hi) / 2
                if len(rich_lines(runs, RIB_FONTS, size, mid, RIB_VAR)) > len(lines):
                    lo = mid
                else:
                    hi = mid
            lines = rich_lines(runs, RIB_FONTS, size, hi, RIB_VAR)
        best = (size, lines)
        if len(lines) <= max_lines and (max_h is None or ribbon_height(size, len(lines)) <= max_h):
            return best
    return best


def make_ribbon(top, size, lines, cls):
    """A painted scroll ribbon with the role on it, folded tails behind. Returns (svg(c), height)."""
    if not CFG["role"]:
        return (lambda c: ""), 0
    rib_h = ribbon_height(size, len(lines))
    rib_w = max(max(w for _, w in lines) + 70, 300)
    y0, x0 = top, CX - rib_w / 2

    def draw(c):
        tail, dy, bend = 46, 14, 10
        out = []
        for side in (-1, 1):
            xe = x0 if side < 0 else x0 + rib_w
            xo = xe + side * tail
            pts = [(xe - side * 2, y0 + dy), (xo, y0 + dy), (xo - side * 14, y0 + dy + rib_h / 2), (xo, y0 + dy + rib_h), (xe - side * 2, y0 + dy + rib_h)]
            out.append(f'<path d="{poly_d(pts)}" fill="{c["ribbonDark"]}" stroke="{c["ribbonEdge"]}" stroke-width="3" stroke-linejoin="round"/>')
            out.append(f'<path d="{poly_d([(xe, y0 + rib_h), (xe, y0 + rib_h + dy), (xe - side * 18, y0 + rib_h)])}" fill="{c["ribbonEdge"]}"/>')
        d = (f"M{f1(x0)} {f1(y0)}Q{f1(CX)} {f1(y0 - bend)} {f1(x0 + rib_w)} {f1(y0)}L{f1(x0 + rib_w)} {f1(y0 + rib_h)}"
             f"Q{f1(CX)} {f1(y0 + rib_h - bend)} {f1(x0)} {f1(y0 + rib_h)}Z")
        out.append(f'<path d="{d}" fill="{c["ribbon"]}" stroke="{c["ribbonEdge"]}" stroke-width="3" stroke-linejoin="round"/>')
        y = y0 + 11 + size * 0.72
        for line, w in lines:
            x = CX - w / 2
            for text, emph in line:
                dd, tw, _, _ = text_path(RIB_FONTS[emph], text, size, variations=RIB_VAR[emph])
                if dd:
                    out.append(f'<path fill="{c["ribbonEm"] if emph else c["ribbonText"]}" transform="translate({f1(x)} {f1(y - bend * 0.55)})" d="{dd}"/>')
                x += tw
            y += size * 1.08
        return f'<g class="{cls}">{"".join(out)}</g>'

    return draw, rib_h + 14


# ---------------------------------------------------------------------------------------------------- panel

COLS = 20
CW, CH = 24, 40       # a character's segment box
PITCH = 30            # character pitch
ROW_GAP = 18
SCROLL_RATE = 0.14    # seconds per character step
N_CH = 44              # chaser lamps along the top of the panel
CHASE_STEP = 0.07      # seconds per lamp
CHASE = CHASE_STEP * N_CH / 2
DSP_CY = ART_B + 22 + CH + ROW_GAP / 2


def messages():
    """The displays' attract loop: a message running through the top display (the "before" line, else the role,
    then the website) and, under it, the name taking turns with PRESS START and FREE PLAY."""
    full = NP.fold(NAME).upper()
    name = full if len(full) <= COLS else full.split()[-1][:COLS]
    parts = [NP.fold(NP.plain(CFG["before"] or CFG["role"])).upper(), NP.fold(CFG["website"]).upper()]
    marquee = "   ".join(p for p in parts if p)
    return marquee, [(name, 3.0), ("PRESS START", 1.5), ("FREE PLAY", 1.5)]


def make_panel():
    marquee, bottom = messages()
    disp_w = (COLS - 1) * PITCH + CW
    dx0 = CX - disp_w / 2
    py0 = ART_B
    ry = [py0 + 22, py0 + 22 + CH + ROW_GAP]
    seq = seg14.cells(marquee) + [""] * 6 if marquee else []
    rows = [(seg14.cells(t)[:COLS], d) for t, d in bottom]
    used = set(seq) | {k for r, _ in rows for k in r}
    used.discard("")
    loop = len(seq) * SCROLL_RATE
    cycle = sum(d for _, d in rows)

    def row_uses(text, y, start_col=None):
        if start_col is None:
            start_col = (COLS - len(text)) // 2
        return "".join(f'<use href="#s{k}" x="{f1(dx0 + (start_col + i) * PITCH)}" y="{f1(y)}"/>' for i, k in enumerate(text) if k)

    def draw(c, defs):
        out = [f'<rect x="0" y="{py0}" width="{W}" height="{H - py0}" fill="{c["panel"]}"/>']
        defs.append(f'<linearGradient id="chrome" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["bezelHi"]}"/>'
                    f'<stop offset=".45" stop-color="{c["bezel"]}"/><stop offset=".55" stop-color="#111015"/><stop offset="1" stop-color="{c["bezelHi"]}"/></linearGradient>')
        # a painted pinstripe round the panel
        out.append(f'<rect x="{TRIM + 10}" y="{py0 + 14}" width="{W - 2 * TRIM - 20}" height="{H - TRIM - py0 - 24}" rx="10" fill="none" '
                   f'stroke="{c["pin"]}" stroke-width="2" stroke-opacity=".7"/>')
        n_ch = N_CH
        xs = [TRIM + 14 + (W - 2 * TRIM - 28) * i / (n_ch - 1) for i in range(n_ch)]
        out.append(f'<path fill="{c["lampOff"]}" d="{"".join(dot_d(x, py0, 4) for x in xs)}"/>')
        defs.append(f'<radialGradient id="bulb"><stop offset="0" stop-color="#fffbe8"/><stop offset=".35" stop-color="{c["lampOn"]}"/>'
                    f'<stop offset="1" stop-color="{c["lampOn"]}" stop-opacity="0"/></radialGradient>')
        # two comets of light run out from the middle to both ends
        half = (n_ch - 1) / 2
        bulbs = []
        for i, x in enumerate(xs):
            dist = round(abs(i - half) - 0.5)
            bulbs.append(f'<circle class="ch" style="animation-delay:{dist * CHASE_STEP - CHASE:.2f}s" cx="{f1(x)}" cy="{py0}" r="9"/>')
        out.append(f'<g fill="url(#bulb)">{"".join(bulbs)}</g>')
        out.append('<g class="dsp">')
        for y in ry:
            out.append(f'<rect x="{f1(dx0 - 16)}" y="{f1(y - 8)}" width="{f1(disp_w + 32)}" height="{CH + 16}" rx="5" fill="#0d0403" stroke="url(#chrome)" stroke-width="3"/>')
        for k in sorted(used):
            defs.append(f'<path id="s{k}" d="{seg14.glyph_d(k, CW, CH)}"/>')
        defs.append(f'<path id="sall" d="{seg14.glyph_d(None, CW, CH)}"/>')
        ghost = "".join(f'<use href="#sall" x="{f1(dx0 + i * PITCH)}" y="{f1(y)}"/>' for y in ry for i in range(COLS))
        out.append(f'<g fill="{c["segGhost"]}">{ghost}</g>')
        defs.append('<filter id="glow" x="-10%" y="-40%" width="120%" height="180%"><feGaussianBlur stdDeviation="2.6" result="b"/>'
                    '<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>')
        defs.append(f'<clipPath id="dwin"><rect x="{f1(dx0 - 6)}" y="{f1(ry[0] - 6)}" width="{f1(disp_w + 12)}" height="{CH + 12}"/></clipPath>')
        if seq:  # the strip holds the message twice over, so the loop never shows a seam
            strip = seq * math.ceil((len(seq) + COLS) / len(seq))
            top = f'<g clip-path="url(#dwin)"><g class="sc">{row_uses(strip, ry[0], start_col=0)}</g></g>'
        else:
            top = row_uses(seg14.cells("GAME  OVER"), ry[0])
        pages = "".join(f'<g class="pg pg{n}">{row_uses(r, ry[1])}</g>' for n, (r, _) in enumerate(rows))
        out.append(f'<g fill="{c["seg"]}" filter="url(#glow)">{top}{pages}</g></g>')
        labels = [("GAME OVER", "go", (dx0 - 16 + TRIM) / 2, ry[0] + CH / 2 - 2), ("TILT", "ti", (dx0 - 16 + TRIM) / 2, ry[1] + CH / 2 + 2),
                  ("SHOOT AGAIN", "sa", W - (dx0 - 16 + TRIM) / 2, ry[0] + CH / 2 - 2), ("BALL IN PLAY", "bp", W - (dx0 - 16 + TRIM) / 2, ry[1] + CH / 2 + 2)]
        for text, cls, x, y in labels:
            d, w, _, _ = text_path(SIGN, text, 22, tracking=1.2, variations={"wght": 800})
            out.append(f'<rect x="{f1(x - w/2 - 12)}" y="{f1(y - 17)}" width="{f1(w + 24)}" height="34" rx="4" fill="#120c0a" stroke="url(#chrome)" stroke-width="2"/>')
            out.append(f'<path fill="{c["labelOff"]}" transform="translate({f1(x - w/2)} {f1(y + 8)})" d="{d}"/>')
            out.append(f'<path class="bl {cls}" fill="{c["labelOn"]}" filter="url(#glow)" transform="translate({f1(x - w/2)} {f1(y + 8)})" d="{d}"/>')
        return "".join(out)

    st = 100 / (N_CH // 2)  # one lamp step, in % of the loop
    tail = "".join(f"{h + k * st:.2f}%{{opacity:{v}}}" for h in (0, 50) for k, v in enumerate((1, .6, .3, 0)))
    css = [f".ch{{animation:ch {CHASE:g}s step-end infinite}}@keyframes ch{{{tail}}}", ".pg{visibility:hidden}"]
    t = 0.0
    for n, (_, d) in enumerate(rows):
        start = "0%{visibility:visible}" if t == 0 else f"0%{{visibility:hidden}}{pct(t, cycle)}{{visibility:visible}}"
        css.append(f".pg{n}{{animation:pg{n} {cycle:g}s step-end infinite}}@keyframes pg{n}{{{start}{pct(t + d, cycle)}{{visibility:hidden}}}}")
        t += d
    if seq:
        css.append(f".sc{{animation:sc {loop:.2f}s steps({len(seq)}) infinite}}@keyframes sc{{to{{transform:translateX(-{len(seq) * PITCH}px)}}}}")
    css.append(".bl{opacity:0}.go{opacity:1}.sa{animation:bl 2.2s step-end infinite}@keyframes bl{0%{opacity:1}50%{opacity:0}}")
    return draw, "".join(css), loop


# ---------------------------------------------------------------------------------------------------- buttons

def link_svg(theme, label):
    """A button as one of the panel's lit status lamps: the label glowing orange in a chrome-edged window."""
    c = THEMES[theme]
    d, w, _, _ = text_path(SIGN, label.upper(), 17, tracking=1.1, variations={"wght": 800})
    pad, Hb = 14, 34
    Wb = math.ceil(w + 2 * pad)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wb}" height="{Hb}" viewBox="0 0 {Wb} {Hb}" role="img" aria-label="{NP.esc(label)}">'
            f'<defs><linearGradient id="c" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["bezelHi"]}"/><stop offset=".45" stop-color="{c["bezel"]}"/>'
            f'<stop offset=".55" stop-color="#111015"/><stop offset="1" stop-color="{c["bezelHi"]}"/></linearGradient>'
            f'<filter id="g" x="-10%" y="-40%" width="120%" height="180%"><feGaussianBlur stdDeviation="1.8" result="b"/>'
            f'<feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>'
            f'<rect x="1" y="1" width="{Wb-2}" height="{Hb-2}" rx="5" fill="#120c0a" stroke="url(#c)" stroke-width="2"/>'
            f'<path fill="{c["labelOn"]}" filter="url(#g)" transform="translate({pad} 23.1)" d="{d}"/></svg>')


# ---------------------------------------------------------------------------------------------------- main

def main():
    title = build_title(max_w=800, max_cap=100)
    t_h, cap = title[1], title[3]
    t_vis = t_h + cap * 0.32   # the extrusion and outlines hang below the letters
    top, bot = 30, ART_B - 62  # title and ribbon sit between the glass's top and the horizon's crest
    # desktop: the role on one line if it fits, else two (balanced)
    size, lines = ribbon_text(range(30, 21, -1), 900, max_lines=1)
    if len(lines) > 1:
        size, lines = ribbon_text(range(30, 19, -1), 980, max_lines=2)
    rib_h = ribbon_height(size, len(lines)) + 14 if CFG["role"] else 0
    title_top = top + max(0.0, (bot - top - (t_vis - 4 + rib_h)) / 2)
    ribbon, _ = make_ribbon(title_top + t_vis - 4, size, lines, "rd")
    # phone: a smaller title and a bigger role, on up to three lines
    best = None
    for k in (0.9, 0.86, 0.82, 0.78, 0.74, 0.7):
        avail = ART_B - 30 - (24 + t_vis * k + 4)
        p_size, p_lines = ribbon_text(range(48, 31, -2), 960, max_h=avail, max_lines=3)
        if best is None or p_size > best[1]:
            best = (k, p_size, p_lines)
        if p_size >= 44:
            break
    k, p_size, p_lines = best
    p_rib_h = ribbon_height(p_size, len(p_lines)) + 14 if CFG["role"] else 0
    p_title_top = 24 + max(0.0, (ART_B - 30 - 24 - (t_vis * k + 4 + p_rib_h)) / 2)
    p_ribbon, _ = make_ribbon(p_title_top + t_vis * k + 4, p_size, p_lines, "rp")
    panel, panel_css, total = make_panel()
    phone_css = (f".rp{{visibility:hidden}}@media (max-width:520px){{.rd{{visibility:hidden}}.rp{{visibility:visible}}"
                 f".tt{{transform:translate({f1(CX)}px,{f1(p_title_top)}px) scale({k:g})}}"
                 f".dsp{{transform:translate({f1(CX)}px,{f1(DSP_CY)}px) scale(1.15) translate({f1(-CX)}px,{f1(-DSP_CY)}px)}}}}")
    layout = {"title_top": title_top, "burst": (CX, title_top + t_h * 0.5), "ball": (1068, 142, 56), "comet": (176, 228, math.radians(38)),
              "ribbon": lambda c: ribbon(c) + p_ribbon(c), "panel": panel, "panel_css": panel_css + phone_css}
    for theme in ("dark", "light"):
        NP.write(theme, banner(theme, title, layout))
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"]))
    print(f"{NAME}: title {len(title[0])} line(s) at {title[2]:.0f}px, role at {size}px ({len(lines)} line(s)), "
          f"phone role at {p_size}px ({len(p_lines)} lines, title x{k}), marquee loop {total:.1f}s")


if __name__ == "__main__":
    main()
