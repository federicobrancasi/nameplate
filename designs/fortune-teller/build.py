#!/usr/bin/env python3
"""Pick a Colour: a paper fortune teller that plays itself next to your name.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs fortune-teller

The fortune teller (cootie catcher) is a small 3D model (teller.py): four beaks whose closed shape follows
the paper's real lengths, two halves that hinge open side to side and front to back. The build plays the
game (a pencil circles "yellow", the teller spells it in six strokes, counts five, and the pencil circles the
number it lands on, while the role, the fortune, gets underlined), samples it into keyframes and writes every
paper facet as a vector path animated with SMIL (<animate> on `d` and on its shade), so it plays at full
speed in Safari too. The numbers and colour names written on the paper ride their facets through four
additive <animateTransform>s (translate, rotate, scale, skewX): the exact affine map from the flat paper to
the screen at every keyframe. The name is set in Young Serif; the fortune is hand-written in Caveat.

Experiments: NP_CAM="elevation,azimuth" (degrees) moves the camera.
"""
import math
import os
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nameplate as NP
import svgpath as SP
import teller as TL
from nptext import measure, text_path

CFG = NP.config()
NAME = CFG["name"]

SERIF = NP.font("YoungSerif", "YoungSerif-Regular.ttf")
HAND = NP.font("Caveat", "Caveat[wght].ttf")

W = 846
LOOP = 11.0  # one game, in seconds
FPS = 14  # keyframes per second while the paper moves
OPEN = math.radians(34)  # how far each half swings open
CAM = [float(v) for v in os.environ.get("NP_CAM", "72,10").split(",")]
SCALE = 92.0  # px per unit (unit: half the folded square's side)

# The four squares, by beak (sx, sy): back left, back right, front left, front right.
PAPERS = {(-1, -1): "#ff7a59", (1, -1): "#2fb3a1", (-1, 1): "#6152f5", (1, 1): "#f9c444"}
COLOUR_NAMES = {(-1, -1): "coral", (1, -1): "teal", (-1, 1): "violet", (1, 1): "yellow"}
INNER = "#fbf8f0"

# text: the name; fortune: the role's ink; emph: its *emphasis*; under: the underline; ink: the numbers inside
THEMES = {
    "light": {"text": "#1c1a17", "fortune": "#283463", "muted": "#7a7368", "emph": "#1d2650", "under": "#ff6a45",
              "ink": "#283463", "pencil": "#3d4049", "shadow": "#3a2a10", "shadow_a": 0.24, "amb": 0.52, "dif": 0.60},
    "dark": {"text": "#f3efe6", "fortune": "#e4dfd4", "muted": "#9d978c", "emph": "#ffffff", "under": "#ff7a59",
             "ink": "#283463", "pencil": "#3d4049", "shadow": "#000000", "shadow_a": 0.45, "amb": 0.48, "dif": 0.60},
}


# ---- the game -----------------------------------------------------------------------------------------------
STROKE = 0.42  # one count: open one way, or snap shut and open the other way
HOLD_FOR = 3.0  # how long it stays open on the picked flap
PICK_COLOUR = "yellow"
COLOUR_STROKES = len(PICK_COLOUR)  # y-e-l-l-o-w
NUMBER_STROKES = 5  # a number seen inside after the colour; odd, so it ends open side to side


def schedule():
    """[(t0, t1, from, to)] and the time the game ends open: spell a colour, then count a number."""
    segs, t = [], 1.0
    cur = "C"

    def stroke(to, d):
        nonlocal t, cur
        segs.append((t, t + d, cur, to))
        t += d
        cur = to

    stroke("X", 0.30)
    for _ in range(COLOUR_STROKES - 1):
        stroke("Y" if cur == "X" else "X", STROKE)
    t += 1.0
    for _ in range(NUMBER_STROKES):
        stroke("Y" if cur == "X" else "X", STROKE)
    hold = t
    t += HOLD_FOR
    stroke("C", 0.40)
    return segs, hold


SEGS, HOLD = schedule()
CLOSE = SEGS[-1][0]  # the teller closes again
VEC = {"C": (0.0, 0.0), "X": (1.0, 0.0), "Y": (0.0, 1.0)}


def opening(t):
    """(ax, ay) at time t."""
    state = "C"
    for t0, t1, a, b in SEGS:
        if t < t0:
            break
        if t <= t1:
            u = TL.ease((t - t0) / (t1 - t0))
            va, vb = VEC[a], VEC[b]
            d1, d2 = max(va), max(vb)
            p = u * (d1 + d2)
            if p < d1:
                k = 1 - p / d1
                return va[0] * k * OPEN, va[1] * k * OPEN
            k = (p - d1) / d2 if d2 else 0.0
            return vb[0] * k * OPEN, vb[1] * k * OPEN
        state = b
    v = VEC[state]
    return v[0] * OPEN, v[1] * OPEN


SWAY = (2.2, 1.3)  # degrees: the hands turn the teller a little about the vertical, and tip it, while counting


def sway(t):
    """Rotation of the whole teller at time t: still at rest and while the number is circled."""
    t_a, t_b = SEGS[0][0], HOLD
    if not (t_a < t < t_b):
        return np.eye(3)
    env = min(1.0, (t - t_a) / 0.35, (t_b - t) / 0.5)
    env = env * env * (3 - 2 * env)
    u = t - t_a
    rz = math.radians(SWAY[0]) * env * math.sin(2 * math.pi * u / 1.7)
    rx = math.radians(SWAY[1]) * env * math.sin(2 * math.pi * u / 1.15 + 0.9)
    cz, sz, cx, sx = math.cos(rz), math.sin(rz), math.cos(rx), math.sin(rx)
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    return Rx @ Rz


def frames_at(t):
    """Every facet's world vertices and normal at time t (opening and sway)."""
    R = sway(t)
    return {k: ([R @ p for p in v], R @ n) for k, (v, n) in TL.face_frames(*opening(t)).items()}


def points_at(t):
    R = sway(t)
    o = opening(t)
    return {b: {k: R @ p for k, p in TL.place(*b, *o).items()} for b in TL.BEAKS}


def key_times():
    ts = {0.0, LOOP}
    for t0, t1, _, _ in SEGS:
        n = max(2, math.ceil((t1 - t0) * FPS))
        for i in range(n + 1):
            ts.add(round(t0 + (t1 - t0) * i / n, 4))
    return sorted(ts)


def shade_times():
    """Shades change slowly: key them at the start, middle and end of every stroke only."""
    ts = {0.0, LOOP}
    for t0, t1, _, _ in SEGS:
        ts |= {round(t0, 4), round((t0 + t1) / 2, 4), round(t1, 4)}
    return sorted(ts)


# ---- small helpers ------------------------------------------------------------------------------------------
def lin(h):
    c = np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)]) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def srgb(c):
    c = np.clip(c, 0, 1)
    c = np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)
    return "#%02x%02x%02x" % tuple(int(round(v * 255)) for v in c)


def fmt(v, nd=1):
    s = f"{v:.{nd}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def kt_str(ts):
    return ";".join(SP.num(t / LOOP, 4) for t in ts)


def anim(attr, values, kt, extra=""):
    return (f'<animate attributeName="{attr}" values="{";".join(values)}" keyTimes="{kt}" dur="{fmt(LOOP)}s" '
            f'repeatCount="indefinite"{extra}/>')


def tri_d(pts):
    """A facet as path data that keeps one structure in every keyframe (SMIL interpolates it number by number)."""
    (x0, y0), (x1, y1), (x2, y2) = [(round(p[0], 1), round(p[1], 1)) for p in pts]
    n = lambda v: SP.num(v, 1)  # noqa: E731
    return f"M{n(x0)} {n(y0)}l{n(x1 - x0)} {n(y1 - y0)} {n(x2 - x1)} {n(y2 - y1)}z"


def path_bounds(d):
    xs, ys = [], []
    for sp in SP.parse(d):
        for seg in sp:
            if seg[0] != "Z":
                xs += seg[1][0::2]
                ys += seg[1][1::2]
    return min(xs), min(ys), max(xs), max(ys)


def decompose(a, b, c, d):
    """2x2 [[a c] [b d]] -> rotate (deg), scale (sx, sy), skewX (deg), applied in that order."""
    sx = math.hypot(a, b)
    th = math.atan2(b, a)
    k = (a * c + b * d) / sx
    sy = (a * d - b * c) / sx
    return math.degrees(th), sx, sy, math.degrees(math.atan2(k, sx))


# ---- the model, sampled -------------------------------------------------------------------------------------
class Model:
    def __init__(self, cx, cy, times=None):
        self.cam = TL.Camera(CAM[0], CAM[1], SCALE, cx, cy)
        self.times = times or key_times()
        self.toward = self.cam.toward()
        Lc = np.array([-0.48, -0.66, 0.58])
        self.light = self.cam.M.T @ (Lc / np.linalg.norm(Lc))
        self.order = TL.beak_order(self.cam)
        self.frames = [frames_at(t) for t in self.times]
        self.points = [points_at(t) for t in self.times]

    def screen(self, p):
        return self.cam.screen(p)

    def bounds(self):
        xs, ys = [], []
        for fr in self.frames:
            for (v, n) in fr.values():
                for p in v:
                    s = self.screen(p)
                    xs.append(s[0])
                    ys.append(s[1])
        return min(xs), min(ys), max(xs), max(ys)

    def shift(self, dx, dy):
        self.cam.cx += dx
        self.cam.cy += dy


def shade(theme, key, n, light, toward):
    c = THEMES[theme]
    inner = key[2][0] == "i"
    base = INNER if inner else PAPERS[key[:2]]
    ndl = max(0.0, float(np.dot(n, light)))
    if inner:  # light bounces round the white mouth, but less of it gets deep inside
        f = (0.66 + 0.42 * ndl) * (1.0 - 0.22 * (1.0 - min(1.0, abs(float(np.dot(n, toward))) * 1.25)))
    else:
        f = c["amb"] + c["dif"] * ndl
    # warm shadows: red falls off slower than blue, so yellow darkens to amber, not olive
    return srgb(lin(base) * np.array([f ** 0.82, f ** 1.0, f ** 1.18]))


def rim(col, k=0.22):
    """The paper's edge: the facet's shade, lifted towards white (folds and cut edges catch the light)."""
    return srgb(lin(col) * (1 - k) + k)


def keep_indices(vis):
    """Keyframes worth keeping for a facet: where it shows, plus one on each side."""
    n = len(vis)
    return [i for i in range(n) if i in (0, n - 1) or vis[i] or (i > 0 and vis[i - 1]) or (i + 1 < n and vis[i + 1])]


def visibility_anim(model, vis, dots):
    """A discrete opacity animation that switches where the facet turns edge-on ('' if it always shows)."""
    switches = []
    for i in range(1, len(vis)):
        if vis[i] != vis[i - 1]:
            a, b = dots[i - 1], dots[i]
            t = model.times[i - 1] + (model.times[i] - model.times[i - 1]) * (a / (a - b))
            switches.append((t, vis[i]))
    if not switches:
        return ""
    vals, kts = ["1" if vis[0] else "0"], [0.0]
    for t, on in switches:
        vals.append("1" if on else "0")
        kts.append(t)
    return (f'<animate attributeName="opacity" calcMode="discrete" values="{";".join(vals)}" '
            f'keyTimes="{kt_str(kts)}" dur="{fmt(LOOP)}s" repeatCount="indefinite"/>')


# ---- numbers on the inner flaps -----------------------------------------------------------------------------
DIGITS = {}


def digit_glyph(n):
    """The hand-written number n (Caveat at 100 px) as compact path data centred on (0, 0), and its height."""
    if n not in DIGITS:
        d, _, _, _ = text_path(HAND, str(n), 100, variations={"wght": 560})
        x0, y0, x1, y1 = path_bounds(d)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        d = SP.emit(SP.transform(d, lambda p: (p[0] - cx, p[1] - cy)), 0)
        DIGITS[n] = (d, y1 - y0)
    return DIGITS[n]


def inner_numbers(model):
    """Which number each inner face carries: 1..8 clockwise from twelve o'clock, as seen open."""
    keys = []
    for sx, sy in TL.BEAKS:
        for f in ("ix", "iy"):
            ax, ay = (OPEN, 0.0) if f == "ix" else (0.0, OPEN)
            v, _ = TL.face_frames(ax, ay)[(sx, sy, f)]
            c = sum(model.screen(p) for p in v) / 3 - np.array([model.cam.cx, model.cam.cy])
            keys.append(((math.atan2(c[0], -c[1]) + 2 * math.pi) % (2 * math.pi), (sx, sy, f)))
    keys.sort()
    return {k: i + 1 for i, (_, k) in enumerate(keys)}


def face_affine(model, key):
    """A frame drawn on a facet's flat paper, as affine(i) -> (2x2, origin): that frame on the screen at
    keyframe i; and the facet's inradius. On an inner face the frame sits at the incentre and reads upright
    when the teller is open; on an outer face it sits at the centroid and runs along the crease P-K."""
    sx, sy, f = key
    names = TL.FACES[f]
    rest = TL.beak_points(sx, sy)
    P0 = [rest[n] for n in names]
    a = np.linalg.norm(P0[1] - P0[2])
    b = np.linalg.norm(P0[0] - P0[2])
    c = np.linalg.norm(P0[0] - P0[1])
    O = (a * P0[0] + b * P0[1] + c * P0[2]) / (a + b + c)  # incentre
    outer = f[0] == "o"
    if outer:
        O = (P0[0] + P0[1] + P0[2]) / 3
    nrm = np.cross(P0[1] - P0[0], P0[2] - P0[0])
    area = np.linalg.norm(nrm) / 2
    nrm /= np.linalg.norm(nrm)
    e1 = (P0[2] - P0[1]) / np.linalg.norm(P0[2] - P0[1])
    e2 = np.cross(nrm, e1)
    Mb = np.array([P0[0] - P0[2], P0[1] - P0[2]]).T

    def bary(p):
        l, *_ = np.linalg.lstsq(Mb, p - P0[2], rcond=None)
        return np.array([l[0], l[1], 1 - l[0] - l[1]])

    def mapper(pts):
        return lambda p: sum(w * model.screen(pts[names[j]]) for j, w in enumerate(bary(p)))

    ax, ay = (0.0, 0.0) if outer else (OPEN, 0.0) if f == "ix" else (0.0, OPEN)
    show = mapper(TL.place(sx, sy, ax, ay))
    o_s = show(O)
    E1, E2 = show(O + e1) - o_s, show(O + e2) - o_s
    beta = math.atan2(-E1[1], E2[1])
    r = math.cos(beta) * e1 + math.sin(beta) * e2
    if outer:
        r = rest["K"] - rest["P"]
        r /= np.linalg.norm(r)
    if (show(O + r) - o_s)[0] < 0:
        r = -r
    dn = np.cross(nrm, r)
    if (show(O + dn) - o_s)[1] < 0:
        dn = -dn

    def affine(i):
        m = mapper(model.points[i][(sx, sy)])
        o = m(O)
        return np.array([m(O + r) - o, m(O + dn) - o]).T, o

    return affine, 2 * area / (a + b + c)


WORDS = {}


def word_glyph(word):
    """A colour name, hand-written (Caveat), centred on (0, 0): (path data, width, height) in px at 100 px."""
    if word not in WORDS:
        d, _, _, _ = text_path(HAND, word, 100, variations={"wght": 600})
        x0, y0, x1, y1 = path_bounds(d)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        WORDS[word] = (SP.flatten(SP.emit(SP.transform(d, lambda p: (p[0] - cx, p[1] - cy)), 2), 0.5, 0), x1 - x0, y1 - y0)
    return WORDS[word]


def word_face(model, b):
    """The outer face of beak b that shows most over the loop: the one its colour name is written on."""
    best = None
    for f in ("ox", "oy"):
        tot = 0.0
        for fr in model.frames:
            v, n = fr[(*b, f)]
            if float(np.dot(n, model.toward)) <= 0:
                continue
            p = [model.screen(q) for q in v]
            e1, e2 = p[1] - p[0], p[2] - p[0]
            tot += abs(e1[0] * e2[1] - e1[1] * e2[0])
        if best is None or tot > best[0]:
            best = (tot, f)
    return best[1]


def word_transform(M, o, word):
    _, gw, gh = word_glyph(word)
    s = min(0.60 / gw, 0.17 / gh)
    return o, decompose(M[0, 0] * s, M[1, 0] * s, M[0, 1] * s, M[1, 1] * s)


def number_transform(M, o, inradius, n):
    _, gh = digit_glyph(n)
    s = 0.95 * inradius / gh
    return o, decompose(M[0, 0] * s, M[1, 0] * s, M[0, 1] * s, M[1, 1] * s)


# ---- facets -------------------------------------------------------------------------------------------------
def word_ink(b):
    """Marker on the coloured paper: dark on the light colours, white on the dark one."""
    lum = float(np.dot(lin(PAPERS[b]), [0.2126, 0.7152, 0.0722]))
    return ' fill="#1c1a17" fill-opacity=".62"' if lum > 0.25 else ' fill="#ffffff" fill-opacity=".8"'


def mark_transform(M, o, inradius, mark):
    kind, val = mark
    return number_transform(M, o, inradius, val) if kind == "n" else word_transform(M, o, val)


def mark_use(theme, key, mark, transform=""):
    kind, val = mark
    paint = f' fill="{THEMES[theme]["ink"]}"' if kind == "n" else word_ink(key[:2])
    return f'<use href="#{kind}{val}"{paint}{transform}/>'


def facet_svg(model, theme, key, mark=None):
    """One facet: its path, shade and visibility through the loop, and what is written on it (a number on an
    inner face, the colour's name on an outer one): mark = ("n", 7) or ("w", "teal")."""
    ds, dots = [], []
    for fr in model.frames:
        v, n = fr[key]
        ds.append(tri_d([model.screen(p) for p in v]))
        dots.append(float(np.dot(n, model.toward)))
    vis = [d > 0.0 for d in dots]
    keep = keep_indices(vis)
    kt = kt_str([model.times[i] for i in keep])
    # shades on their own, sparser keyframes
    sts = shade_times()
    cols = [shade(theme, key, frames_at(t)[key][1], model.light, model.toward) for t in sts]
    rims = [rim(c) for c in cols]
    face = [f'<path d="{ds[0]}" color="{cols[0]}" stroke="{rims[0]}">']
    if len(set(ds[i] for i in keep)) > 1:
        face.append(anim("d", [ds[i] for i in keep], kt))
    if len(set(cols)) > 1:
        face.append(anim("color", cols, kt_str(sts)))
        face.append(anim("stroke", rims, kt_str(sts)))
    face.append("</path>")
    va = visibility_anim(model, vis, dots)
    hide = ' opacity="0"' if not vis[0] else ""
    if mark is None:
        if va:
            return f"<g{hide}>{va}{''.join(face)}</g>"
        return "".join(face)
    affine, inradius = face_affine(model, key)
    tr, ro, sc, sk = [], [], [], []
    prev = None
    for i in keep:
        M, o = affine(i)
        o, (th, s1, s2, k) = mark_transform(M, o, inradius, mark)
        if prev is not None:
            th += 360 * round((prev - th) / 360)
        prev = th
        tr.append(f"{fmt(o[0])} {fmt(o[1])}")
        ro.append(fmt(th, 1))
        sc.append(f"{SP.num(s1, 3)} {SP.num(s2, 3)}")
        sk.append(fmt(k, 1))

    def at(kind, vals):
        return (f'<animateTransform attributeName="transform" type="{kind}" values="{";".join(vals)}" keyTimes="{kt}" '
                f'dur="{fmt(LOOP)}s" repeatCount="indefinite" additive="sum"/>')

    loop = ""
    if mark == ("w", PICK_COLOUR):
        s1, s2 = [float(v) for v in sc[0].split()]
        loop = colour_loop(theme, PICK_COLOUR, s1, s2)
    writing = ('<g stroke="none">' + at("translate", tr) + at("rotate", ro) + at("scale", sc) + at("skewX", sk)
               + mark_use(theme, key, mark) + loop + "</g>")
    return f"<g{hide}>{va}{''.join(face)}{writing}</g>"


def marks_of(model, numbers):
    """What is written where: {facet: ("n", number) | ("w", colour name)}."""
    out = {k: ("n", n) for k, n in numbers.items()}
    for b in TL.BEAKS:
        out[(*b, word_face(model, b))] = ("w", COLOUR_NAMES[b])
    return out


def teller_svg(model, theme, marks):
    out = []
    for b in model.order:
        for f in ("ix", "iy", "ox", "oy"):
            key = (*b, f)
            out.append(facet_svg(model, theme, key, marks.get(key)))
    return "".join(out)


# ---- the pencil circle round the picked number -------------------------------------------------------------
def picked(model):
    """(keyframe, face) of the number that gets circled: the biggest one in view when the game holds open."""
    hi = min(range(len(model.times)), key=lambda i: abs(model.times[i] - (HOLD + 0.2)))
    best = None
    for b in TL.BEAKS:
        for f in ("ix", "iy"):
            v, n = model.frames[hi][(*b, f)]
            if float(np.dot(n, model.toward)) <= 0.05:
                continue
            p = [model.screen(q) for q in v]
            e1, e2 = p[1] - p[0], p[2] - p[0]
            area = abs(e1[0] * e2[1] - e1[1] * e2[0]) / 2
            if best is None or area > best[0]:
                best = (area, (*b, f))
    return hi, best[1]


def loop_points(rx, ry, n=36):
    """A quick hand-drawn pencil loop round (0, 0): a little more than one turn, slightly wobbly."""
    pts = []
    for j in range(n + 1):
        u = j / n
        a = -2.3 + 1.14 * 2 * math.pi * u
        k = 1.0 + 0.06 * math.sin(3 * a + 0.7) + 0.10 * u
        pts.append(np.array([k * rx * math.cos(a), k * ry * math.sin(a)]))
    return pts


def pencil_style(theme, width):
    return (f'fill="none" stroke="{THEMES[theme]["pencil"]}" stroke-width="{fmt(width, 2)}" stroke-linecap="round" '
            f'stroke-linejoin="round"')


def pencil_anim(t0, t1, t2):
    """Drawn on between t0 and t1, gone at t2."""
    draw = anim("stroke-dashoffset", ["1", "1", "0", "0"], kt_str([0, t0, t1, LOOP]))
    show = (f'<animate attributeName="opacity" calcMode="discrete" values="0;.85;0" keyTimes="{kt_str([0, t0, t2])}" '
            f'dur="{fmt(LOOP)}s" repeatCount="indefinite"/>')
    return draw + show


def colour_loop(theme, word, s1, s2, still=False):
    """The pencil loop round the picked colour's name, in the name's own (glyph) coordinates."""
    _, gw, gh = word_glyph(word)
    pts = loop_points(gw / 2 + 0.22 * gh, gh / 2 + 0.38 * gh)
    d = SP.emit([[("M", tuple(pts[0]))] + [("L", tuple(p)) for p in pts[1:]]], 0)
    style = pencil_style(theme, 2.2 / ((abs(s1) + abs(s2)) / 2))
    if still:
        return f'<path {style} opacity=".85" d="{d}"/>'
    return (f'<path {style} opacity="0" pathLength="1" stroke-dasharray="1 1" stroke-dashoffset="1" d="{d}">'
            + pencil_anim(0.25, 0.8, CLOSE) + "</path>")


def pencil_loop(model, theme, still=False):
    hi, key = picked(model)
    affine, inradius = face_affine(model, key)
    M, o = affine(hi)
    pts = [o + M @ p for p in loop_points(inradius * 1.06, inradius * 0.94)]
    d = SP.emit([[("M", tuple(pts[0]))] + [("L", tuple(p)) for p in pts[1:]]], 1)
    style = pencil_style(theme, 2.3)
    if still:
        return f'<path {style} opacity=".85" d="{d}"/>'
    t0, t1, t2 = HOLD + 0.30, HOLD + 0.90, CLOSE
    return f'<path {style} opacity="0" pathLength="1" stroke-dasharray="1 1" stroke-dashoffset="1" d="{d}">{pencil_anim(t0, t1, t2)}</path>'


def still_svg(model, theme, marks):
    """prefers-reduced-motion: the teller held open as the game ends, its number circled, drawn once."""
    hi, _ = picked(model)
    m = Model(model.cam.cx, model.cam.cy, times=[model.times[hi]])
    out = []
    for b in m.order:
        for f in ("ix", "iy", "ox", "oy"):
            key = (*b, f)
            v, n = m.frames[0][key]
            if float(np.dot(n, m.toward)) <= 0:
                continue
            col = shade(theme, key, n, m.light, m.toward)
            out.append(f'<path d="{tri_d([m.screen(q) for q in v])}" color="{col}" stroke="{rim(col)}"/>')
            if key in marks:
                affine, inradius = face_affine(m, key)
                M, o = affine(0)
                o, (th, s1, s2, k) = mark_transform(M, o, inradius, marks[key])
                tf = (f' stroke="none" transform="translate({fmt(o[0])} {fmt(o[1])}) rotate({fmt(th)}) '
                      f'scale({SP.num(s1, 3)} {SP.num(s2, 3)}) skewX({fmt(k)})"')
                out.append(mark_use(theme, key, marks[key], tf))
                if marks[key] == ("w", PICK_COLOUR):
                    out.append(f'<g{tf}>{colour_loop(theme, PICK_COLOUR, s1, s2, still=True)}</g>')
    return "".join(out) + pencil_loop(model, theme, still=True)


def shadow_svg(model, theme):
    """A soft shadow on the page, down and to the right of the teller, that follows its outline as it opens."""
    c = THEMES[theme]
    if not c["shadow_a"]:
        return ""
    ring = [((-1, -1), "K"), ((-1, -1), "SY"), ((1, -1), "K"), ((1, -1), "SX"), ((1, 1), "K"), ((1, 1), "SY"),
            ((-1, 1), "K"), ((-1, 1), "SX")]
    ds = []
    for pts in model.points:
        q = [model.screen(pts[b][k]) + np.array([9.0, 15.0]) for b, k in ring]
        ds.append("M" + " ".join(f"{fmt(p[0])} {fmt(p[1])}" for p in q) + "z")
    keep = [i for i in range(len(ds)) if i in (0, len(ds) - 1) or ds[i] != ds[i - 1] or ds[i] != ds[i + 1]]
    a = anim("d", [ds[i] for i in keep], kt_str([model.times[i] for i in keep]))
    hi, _ = picked(model)
    style = f'fill="{c["shadow"]}" fill-opacity="{c["shadow_a"]}" filter="url(#sh)"'
    return (f'<filter id="sh" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="10"/></filter>'
            f'<path class="an" d="{ds[0]}" {style}>{a}</path><path class="st" d="{ds[hi]}" {style}/>')


# ---- text ---------------------------------------------------------------------------------------------------
NAME_MAX = 92.0
ROLE_SIZE = 31.0
PHONE_ROLE = 44.0
BEFORE_SIZE = 23.0
ROLE_VAR = {False: {"wght": 500}, True: {"wght": 700}}
BEFORE_VAR = {False: {"wght": 400}, True: {"wght": 600}}


def name_block(width):
    """The name in Young Serif, on two lines when it has two words or more. (svg, last baseline, size)."""
    lines = NP.split_two(NAME)
    top = NAME_MAX if len(lines) > 1 else NAME_MAX * 1.3  # a one-word name gets the room of two lines
    size = min([top] + [top * width / measure(SERIF, ln, top) for ln in lines])
    out, y = [], 0.0
    for i, ln in enumerate(lines):
        d, _, _, _ = text_path(SERIF, ln, size)
        y = 0.75 * size + i * 0.98 * size
        out.append(f'<path transform="translate(0 {fmt(y, 2)})" d="{SP.compact(d, 1)}"/>')
    return "".join(out), y, size


def words_of(text):
    """'*emphasis*' text -> [(word, emphasised, glued)]; glued: no space before it ('Code' + '.')."""
    out, gap = [], True
    for part, emph in NP.spans(text):
        for k, w in enumerate(re.split(r"(\s+)", part)):
            if not w:
                continue
            if w.isspace():
                gap = True
                continue
            out.append((w, emph, bool(out) and not gap))
            gap = False
    return out


def balanced(words, size, width, var):
    """Break words into the fewest lines that fit, as even as possible, and not inside an emphasis."""
    def w_of(ws):
        return measure(HAND, "".join((" " if k and not g else "") + w for k, (w, _, g) in enumerate(ws)), size,
                       variations=var[False])

    n = len(words)
    best = {n: (0.0, [])}
    for i in range(n - 1, -1, -1):
        cand = None
        for j in range(i + 1, n + 1):
            lw = w_of(words[i:j])
            if lw > width and j > i + 1:
                break
            rest = best.get(j)
            if rest is None:
                continue
            cost = 1.0 + ((width - lw) / width) ** 2
            if j < n and words[j - 1][1] and words[j][1]:
                cost += 0.6  # a break inside the emphasis
            if j < n and words[j][2]:
                cost += 9.0  # never between a word and the punctuation glued to it
            total = (cost + rest[0], [words[i:j]] + rest[1])
            if cand is None or total[0] < cand[0]:
                cand = total
        best[i] = cand
    return best[0][1] if words else []


def hand_lines(text, size, width, fills, var):
    """Hand-written lines (Caveat), *emphasis* bolder. [(svg, width, [(x0, x1) of each emphasis])], baselines at 0."""
    out = []
    space = measure(HAND, " ", size, variations=var[False])
    for ws in balanced(words_of(text), size, width, var):
        runs = []
        for k, (w, e, g) in enumerate(ws):
            sep = "" if (g or not k) else " "
            if runs and runs[-1][1] == e:
                runs[-1][0] += sep + w
            else:
                runs.append([w, e, bool(sep)])
        x, parts, spans = 0.0, [], []
        for t, e, sp in runs:
            if sp:
                x += space
            d, rw, _, _ = text_path(HAND, t, size, variations=var[e])
            if e:
                spans.append((x, x + rw))
            if d:
                parts.append(f'<path fill="{fills[e]}" transform="translate({fmt(x, 1)} 0)" d="{SP.flatten(d, 0.14, 1)}"/>')
            x += rw
        out.append(("".join(parts), x, spans))
    return out


def swoosh(x0, x1, y, size, seed):
    """A quick marker underline from x0 to x1 under baseline y, flicked up at its end."""
    L = x1 - x0
    pts = []
    for j in range(13):
        u = j / 12
        x = x0 - 0.08 * size + u * (L + 0.22 * size)
        yy = y + 0.19 * size + 0.04 * size * math.sin(u * math.pi * 1.3 + seed) - 0.14 * size * (max(0.0, u - 0.9) / 0.1) ** 2
        pts.append((x, yy))
    return SP.emit([[("M", pts[0])] + [("L", p) for p in pts[1:]]], 1)


def underline_svg(theme, unders, still=False):
    """The fortune's emphasis gets underlined in red as the number is circled; it fades when the next game starts."""
    if not unders:
        return ""
    c = THEMES[theme]
    style = f'fill="none" stroke="{c["under"]}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"'
    d = "".join(unders)
    if still:
        return f'<path {style} d="{d}"/>'
    t0, t1 = HOLD + 0.35, HOLD + 0.95
    style = 'class="an" ' + style
    # (it fades as the next game starts, at 1.0 s)
    draw = anim("stroke-dashoffset", ["0", "0", "1", "0", "0"], kt_str([0, t0 - 0.01, t0, t1, LOOP]))
    fade = anim("opacity", ["1", "1", "0", "0", "1", "1"], kt_str([0, 1.0, 1.3, t0 - 0.01, t0, LOOP]))
    return (f'<path {style} pathLength="1" stroke-dasharray="1 1" d="{d}">{draw}{fade}</path>'
            + underline_svg(theme, unders, still=True).replace("<path ", '<path class="st" ', 1))


def text_block(theme, width, phone=False, still=False):
    """Name, the fortune (role) and the 'before' line. (svg, height), y = 0 at the name's cap height."""
    c = THEMES[theme]
    name, y, nsize = name_block(width)
    out = [f'<g fill="{c["text"]}">{name}</g>']
    unders = []
    if CFG["role"]:
        rs = PHONE_ROLE if phone else ROLE_SIZE
        fills = {False: c["fortune"], True: c["emph"]}
        y += 0.36 * nsize
        for i, (svg, _, spans) in enumerate(hand_lines(CFG["role"], rs, width, fills, ROLE_VAR)):
            y += 0.66 * rs if i == 0 else 1.0 * rs
            out.append(f'<g transform="translate(0 {fmt(y, 2)})">{svg}</g>')
            unders += [swoosh(a, b, y, rs, i * 1.7) for a, b in spans]
        y += 0.22 * rs
    if CFG["before"] and not phone:
        fills = {False: c["muted"], True: c["muted"]}
        y += 0.36 * BEFORE_SIZE
        for i, (svg, _, _) in enumerate(hand_lines(CFG["before"], BEFORE_SIZE, width, fills, BEFORE_VAR)):
            y += 0.66 * BEFORE_SIZE if i == 0 else 1.05 * BEFORE_SIZE
            out.append(f'<g transform="translate(0 {fmt(y, 2)})">{svg}</g>')
        y += 0.22 * BEFORE_SIZE
    return underline_svg(theme, unders, still) + "".join(out), y


# ---- buttons ------------------------------------------------------------------------------------------------
TABS = ["#ff7a59", "#2fb3a1", "#6152f5", "#f9c444"]


def link_svg(theme, label, i):
    """A square of the teller's paper, creased on its diagonal, with the label hand-written on it."""
    base = TABS[i % 4]
    pad = 14
    size = min(21.0, 21.0 * (300 - 2 * pad) / max(1.0, measure(HAND, label, 21, variations={"wght": 650})))
    d, w, _, _ = text_path(HAND, label, size, variations={"wght": 650})
    bw, bh = min(300, max(42, math.ceil(w + 2 * pad))), 34
    light, dark = srgb(lin(base) * 1.05), srgb(lin(base) * 0.82)
    lum = float(np.dot(lin(base), [0.2126, 0.7152, 0.0722]))
    ink = "#1c1a17" if lum > 0.25 else "#ffffff"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{bw}" height="{bh}" viewBox="0 0 {bw} {bh}" role="img" '
            f'aria-label="{NP.esc(label)}"><path fill="{light}" d="M0 0H{bw}L0 {bh}Z"/><path fill="{dark}" d="M{bw} 0V{bh}H0Z"/>'
            f'<path fill="{ink}" transform="translate({fmt((bw - w) / 2, 1)} {fmt(bh / 2 + 0.24 * size, 1)})" '
            f'd="{SP.flatten(d, 0.1, 1)}"/></svg>')


# ---- the banner ---------------------------------------------------------------------------------------------
def main():
    model = Model(0, 0)
    x0, y0, x1, y1 = model.bounds()
    teller_w, teller_h = x1 - x0, y1 - y0
    tw = W - teller_w - 58
    desk = {t: text_block(t, tw) for t in THEMES}
    phone = {t: text_block(t, tw, phone=True) for t in THEMES}
    th, ph = desk["dark"][1], phone["dark"][1]
    H = math.ceil(max(th, ph, teller_h) + 10)
    model.shift(W - 10 - x1, (H - 6 - teller_h) / 2 - y0)
    numbers = inner_numbers(model)
    _, pick_key = picked(model)
    marks = marks_of(model, numbers)
    defs = ("".join(f'<path id="n{k}" d="{digit_glyph(k)[0]}"/>' for k in range(1, 9))
            + "".join(f'<path id="w{w}" d="{word_glyph(w)[0]}"/>' for w in COLOUR_NAMES.values()))
    for theme in ("dark", "light"):
        body = teller_svg(model, theme, marks)
        label = NP.esc(f"{NAME}." + (f" {NP.plain(CFG['role'])}" if CFG["role"] else "")
                       + f" A paper fortune teller picks {PICK_COLOUR}, counts {NUMBER_STROKES} and lands on "
                       f"number {numbers[pick_key]}.")
        # .st (the still, for reduced motion) holds no animation, so display can switch it; the animated parts
        # only ever get visibility:hidden, which keeps them playing (and lets .dk/.ph hide their copies)
        css = (".ph{visibility:hidden}.st{display:none}"
               "@media (max-width:420px){.dk{visibility:hidden}.ph{visibility:visible}}"
               "@media (prefers-reduced-motion:reduce){.an{visibility:hidden}.st{display:inline}}")
        paper = 'fill="currentColor" stroke-width="1" stroke-linejoin="round"'
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
               f'aria-label="{label}"><title>{label}</title><style>{css}</style><defs>{defs}</defs>'
               + shadow_svg(model, theme)
               + f'<g class="an" {paper}>{body}{pencil_loop(model, theme)}</g>'
               + f'<g class="st" {paper}>{still_svg(model, theme, marks)}</g>'
               + f'<g class="dk" transform="translate(3 {fmt((H - 6 - th) / 2, 1)})">{desk[theme][0]}</g>'
               + f'<g class="ph" transform="translate(3 {fmt((H - 6 - ph) / 2, 1)})">{phone[theme][0]}</g>'
               + "</svg>")
        NP.write(theme, svg)
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"], i))
        print(f"{theme}: {len(svg.encode()) / 1024:.0f} KB, {W} x {H}")


if __name__ == "__main__":
    main()
