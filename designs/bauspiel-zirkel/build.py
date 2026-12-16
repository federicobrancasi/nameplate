#!/usr/bin/env python3
"""Bauspiel · Zirkel: a name constructed with compass and ruler, one letter after the other.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs bauspiel-zirkel

The name is set in a constructed lowercase alphabet in the spirit of the Bauhaus "universal" lettering:
every letter is put together only from quarter rings, bars and small triangles on a grid (x-height 5 units,
stroke 1). Following Kandinsky's 1923 questionnaire, the round pieces are blue, the straight ones red and the
angled ones yellow. The banner draws it like a construction sheet on a drawing board, one letter after the
other: the ruler rules the letter's guidelines (baseline, x-height, and ascender or descender line if it
reaches them) and the edges of its bars and triangles as hairlines that run on past the corners; a compass is
set on a centre mark and swings once round every bowl, drawing its outer and inner circle; each piece is
inked in as soon as it is constructed (a ring quarter by quarter, behind the compass), and the letter's
hairlines go faint as the next letter starts. When the whole name stands, the construction fades away, the
name holds, then the ink lifts letter by letter and the sheet starts again. Under a rule: the role, the
"before" line and the website, in Jost, all lowercase.

One SVG, pure vector CSS keyframes (stroke-dashoffset on pathLength="1" hairlines, rotating compass arms,
fading inks), so it plays at full speed in Safari too. Characters the alphabet can't build fall back to Jost
Bold in ink.
"""
import math
import re

import nameplate as NP
from nptext import rich_lines, rich_path, text_path

CFG = NP.config()
NAME = CFG["name"]

JOST = NP.font("Jost", "Jost[wght].ttf")

W = 846
PAD = 30
NAME_X = PAD
NAME_TOP = PAD + 6         # the name's highest ink
NAME_MAX_W = W - 2 * PAD
H_MAX = 478                # the whole banner, so the profile's banner and buttons stay within 540 px
U_MAX = 21.0

T = 16.0                   # one loop, s
FIRST = 0.3                # the first letter starts
RULE_DUR = 0.18            # one ruler line
RULE_STEP = 0.04
SWEEP = 0.42               # one turn of the compass
SWEEP_STEP = 0.26          # between two compasses in one letter
INK = 0.13                 # ink fade-in
OVERLAP = 0.18             # the next letter starts this long before this one is inked
SPAN_MAX = 6.6             # all letters start within this
DIM_AFTER = 0.25           # a letter's hairlines go faint this long after it's inked ...
DIM_DUR = 0.35
DIM = 0.28                 # ... to this opacity
CLEAR = 0.5                # once the name stands, the construction fades ...
CLEAR_DUR = 1.0            # ... over this
OUT = 0.9                  # the ink lifts this long before the loop ends ...
OUT_DUR = 0.4              # ... each piece over this,
OUT_STEP = 0.025           # letter after letter
O = 0.55                   # how far construction lines run on past a corner, units
MARK = 5.0                 # half the cross marking a compass's centre, px

THEMES = {
    "light": {"sheet": "#f1ebdf", "ink": "#16130f", "muted": "#6d6558", "b": "#1d4fa3", "r": "#dc3a1f",
              "y": "#f2b50a", "k": "#16130f", "rule": "#16130f", "hair": "#7d7464", "tool": "#16130f"},
    "dark": {"sheet": "#25221d", "ink": "#efe7d6", "muted": "#a59d8c", "b": "#4a7de2", "r": "#f04d2e",
             "y": "#f7c41f", "k": "#efe7d6", "rule": "#efe7d6", "hair": "#9a9282", "tool": "#efe7d6"},
}

# ---------------------------------------------------------------------------------------------------------
# The alphabet. Grid units: baseline y = 0, x-height 5, ascender 7.5, descender -2.5, stroke 1.
# ---------------------------------------------------------------------------------------------------------
R, RI = 2.5, 1.5           # bowls
RS, RSI = 2.0, 1.0         # hooks and small arches
X_H, ASC, DESC = 5.0, 7.5, -2.5
TITTLE = 6.75


def q(cx, cy, a0, a1, ro=R, ri=RI):
    return ("q", cx, cy, a0, a1, ro, ri)


def ring(cx, cy, ro=R, ri=RI):
    return [q(cx, cy, a, a + 90, ro, ri) for a in (90, 180, 270, 0)]


def bar(x0, y0, x1, y1):
    return ("bar", x0, y0, x1, y1)


def diag(xb, yb, xt, yt, t=1.0):
    """A stroke of thickness t from (xb, yb) to (xt, yt) (centre line), cut level at both ends."""
    a = math.atan2(yt - yb, xt - xb)
    hw = t / max(0.2, abs(math.sin(a)))
    return ("poly", [(xb - hw / 2, yb), (xb + hw / 2, yb), (xt + hw / 2, yt), (xt - hw / 2, yt)])


def dot(cx, cy, s=1.5):
    h = s * math.sqrt(3) / 2
    return ("poly", [(cx - s / 2, cy - h / 3), (cx + s / 2, cy - h / 3), (cx, cy + 2 * h / 3)])


def arch(cx, ro=R, ri=RI, cy=2.5):
    return [q(cx, cy, 90, 180, ro, ri), q(cx, cy, 0, 90, ro, ri)]


GLYPHS = {
    "a": (5, lambda: ring(2.5, 2.5) + [bar(4, 0, 5, 5)]),
    "b": (5, lambda: [bar(0, 0, 1, ASC)] + ring(2.5, 2.5)),
    "c": (4.5, lambda: [q(2.5, 2.5, 40, 90), q(2.5, 2.5, 90, 180), q(2.5, 2.5, 180, 270), q(2.5, 2.5, 270, 320)]),
    "d": (5, lambda: ring(2.5, 2.5) + [bar(4, 0, 5, ASC)]),
    "e": (5, lambda: [q(2.5, 2.5, 0, 90), q(2.5, 2.5, 90, 180), q(2.5, 2.5, 180, 270), q(2.5, 2.5, 270, 325),
                      bar(0.3, 2, 4.9, 3)]),
    "f": (3.4, lambda: [bar(0.5, 0, 1.5, 5.5), q(2.5, 5.5, 90, 180, RS, RSI), bar(2.5, 6.5, 3.4, 7.5),
                        bar(0, 4, 3.1, 5)]),
    "g": (5, lambda: ring(2.5, 2.5) + [bar(4, -0.5, 5, 5), q(3, -0.5, 270, 360, RS, RSI), bar(0.6, -2.5, 3, -1.5)]),
    "h": (5, lambda: [bar(0, 0, 1, ASC)] + arch(2.5) + [bar(4, 0, 5, 2.5)]),
    "i": (1, lambda: [bar(0, 0, 1, 5), dot(0.5, TITTLE)]),
    "j": (2, lambda: [bar(1, -0.5, 2, 5), q(0, -0.5, 270, 360, RS, RSI), dot(1.5, TITTLE)]),
    "k": (4.4, lambda: [bar(0, 0, 1, ASC), diag(1.25, 1.6, 3.9, 5), diag(2.15, 2.75, 3.95, 0)]),
    "l": (1, lambda: [bar(0, 0, 1, ASC)]),
    "m": (7, lambda: [bar(0, 0, 1, 5)] + arch(2, RS, RSI, 3) + [bar(3, 0, 4, 3)] + arch(5, RS, RSI, 3)
          + [bar(6, 0, 7, 3)]),
    "n": (5, lambda: [bar(0, 0, 1, 5)] + arch(2.5) + [bar(4, 0, 5, 2.5)]),
    "o": (5, lambda: ring(2.5, 2.5)),
    "p": (5, lambda: [bar(0, DESC, 1, 5)] + ring(2.5, 2.5)),
    "q": (5, lambda: ring(2.5, 2.5) + [bar(4, DESC, 5, 5)]),
    "r": (4.1, lambda: [bar(0, 0, 1, 5), q(2.5, 2.5, 90, 180), q(2.5, 2.5, 42, 90)]),
    "s": (3.0, lambda: [q(1.5, 3.5, 20, 90, 1.5, 0.5), q(1.5, 3.5, 90, 270, 1.5, 0.5),
                        q(1.5, 1.5, 270, 450, 1.5, 0.5), q(1.5, 1.5, 200, 270, 1.5, 0.5)]),
    "t": (3.3, lambda: [bar(0.5, 2, 1.5, 6.6), q(2.5, 2, 180, 270, RS, RSI), bar(2.5, 0, 3.3, 1), bar(0, 4, 3.1, 5)]),
    "u": (5, lambda: [bar(0, 2.5, 1, 5), q(2.5, 2.5, 180, 270), q(2.5, 2.5, 270, 360), bar(4, 0, 5, 5)]),
    "v": (5, lambda: [diag(2.5, 0, 0.55, 5), diag(2.5, 0, 4.45, 5)]),
    "w": (7.6, lambda: [diag(2.0, 0, 0.5, 5), diag(2.0, 0, 3.8, 5), diag(5.6, 0, 3.8, 5), diag(5.6, 0, 7.1, 5)]),
    "x": (4.8, lambda: [diag(0.55, 0, 4.25, 5), diag(4.25, 0, 0.55, 5)]),
    "y": (5, lambda: [diag(2.45, 0.1, 0.55, 5), diag(1.0, DESC, 4.45, 5)]),
    "z": (4.6, lambda: [bar(0.1, 4, 4.5, 5), diag(0.75, 1, 3.85, 4), bar(0, 0, 4.6, 1)]),
    "-": (2.6, lambda: [bar(0, 2, 2.6, 3)]),
    ".": (1, lambda: [bar(0, 0, 1, 1)]),
    "'": (1, lambda: [bar(0, 5.5, 1, ASC)]),
    "’": (1, lambda: [bar(0, 5.5, 1, ASC)]),
}

# Optical side bearings: less space after a letter whose right side is open at the bottom.
AFTER = {"r": -0.45, "f": -0.35, "t": -0.25, "c": 0.1, "k": -0.1, "y": -0.1}
GAP = 1.05
SPACE = 3.2


def mark(name, cx):
    if name == "diaeresis":
        return [dot(cx - 1.15, TITTLE), dot(cx + 1.15, TITTLE)]
    if name == "acute":
        return [diag(cx - 0.55, 6.0, cx + 0.75, 7.6, 0.95)]
    if name == "grave":
        return [diag(cx + 0.55, 6.0, cx - 0.75, 7.6, 0.95)]
    if name == "circumflex":
        return [("poly", [(cx - 1.4, 6.0), (cx + 1.4, 6.0), (cx, 7.6)])]
    if name == "caron":
        return [("poly", [(cx - 1.4, 7.6), (cx + 1.4, 7.6), (cx, 6.0)])]
    if name == "ring":
        return ring(cx, 6.8, 0.95, 0.35)
    if name == "macron":
        return [bar(cx - 1.4, 6.2, cx + 1.4, 7.1)]
    if name == "tilde":
        return [q(cx - 0.75, 6.4, 0, 180, 0.85, 0.15), q(cx + 0.75, 7.1, 180, 360, 0.85, 0.15)]
    if name == "cedilla":
        return [bar(cx - 0.45, -1.2, cx + 0.45, 0), q(cx - 0.45, -1.2, 270, 360, 0.9, 0)]
    return [dot(cx, TITTLE)]


def fallback(ch):
    """A character the alphabet has no construction for: Jost Bold, scaled to the grid, in ink."""
    size = 1 / 0.46 * X_H
    d, w, _, _ = text_path(JOST, ch, size, variations={"wght": 700})
    return w, [("path", d, w)]


def shift(s, dx):
    k = s[0]
    if k == "q":
        return ("q", s[1] + dx) + s[2:]
    if k == "bar":
        return ("bar", s[1] + dx, s[2], s[3] + dx, s[4])
    if k == "poly":
        return ("poly", [(x + dx, y) for x, y in s[1]])
    return s


def glyph(ch):
    """(advance, [shape]) for one character of the name (already lowercase)."""
    if ch in GLYPHS:
        w, f = GLYPHS[ch]
        return w, f()
    (base, marks), = NP.accents(ch) or [(ch, [])]
    base = base.lower()
    if base in GLYPHS:
        w, f = GLYPHS[base]
        shapes = f()
        if base in "ij" and marks:
            shapes = shapes[:-1]
        cx = {"i": 0.5, "j": 1.5, "f": 1.0, "t": 1.0}.get(base, w / 2)
        for m in marks:
            shapes += mark(m, cx)
        return w, shapes
    if len(base) > 1 and all(c in GLYPHS for c in base):   # ß -> ss, æ -> ae
        out, x = [], 0.0
        for c in base:
            w, f = GLYPHS[c]
            out += [shift(s, x) for s in f()]
            x += w + GAP
        return x - GAP, out
    return fallback(ch)


def extent(s):
    """(xmin, ymin, xmax, ymax) of a shape in grid units."""
    k = s[0]
    if k == "bar":
        return s[1], s[2], s[3], s[4]
    if k == "poly":
        xs, ys = zip(*s[1])
        return min(xs), min(ys), max(xs), max(ys)
    if k == "q":
        _, cx, cy, a0, a1, ro, ri = s
        pts = []
        for i in range(17):
            a = math.radians(a0 + (a1 - a0) * i / 16)
            for rr in (ro, ri):
                pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        xs, ys = zip(*pts)
        return min(xs), min(ys), max(xs), max(ys)
    return 0, -0.3, s[2], ASC


def set_line(text):
    """[(x, shapes, ch)] in grid units, the line's advance, and its highest and lowest ink."""
    out, x = [], 0.0
    for ch in text:
        if ch.isspace():
            x += SPACE - GAP
            continue
        w, shapes = glyph(ch)
        out.append((x, shapes, ch))
        x += w + GAP + AFTER.get(ch, 0.0)
    if out:
        x -= GAP + AFTER.get(out[-1][2], 0.0)
    top = max([extent(s)[3] for _, ss, _ in out for s in ss] + [X_H])
    bot = min([extent(s)[1] for _, ss, _ in out for s in ss] + [0.0])
    return out, x, top, bot


def fmt(v, nd=1):
    s = f"{v:.{nd}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def end_keys(s):
    """The two radial end cuts of an arc, as rounded keys, to find arcs that join end to end."""
    _, cx, cy, a0, a1, ro, ri = s
    keys = []
    for a in (a0, a1):
        r = math.radians(a)
        pts = [(round(cx + rr * math.cos(r), 2), round(cy + rr * math.sin(r), 2)) for rr in (ro, ri)]
        keys.append(tuple(sorted(pts)))
    return keys


def mend(shapes, u):
    """Overlap pieces a hair where they join, so no anti-aliasing seam shows: arcs that meet end to end
    run on a little under each other, and bars grow a fraction of a pixel along their length."""
    ends = {}
    for i, s in enumerate(shapes):
        if s[0] == "q":
            for j, k in enumerate(end_keys(s)):
                ends.setdefault(k, []).append((i, j))
    out = []
    for i, s in enumerate(shapes):
        if s[0] == "q":
            _, cx, cy, a0, a1, ro, ri = s
            dd = min(7.0, math.degrees(1.1 / (max(ri, 0.45) * u)))
            k0, k1 = end_keys(s)
            if len(ends.get(k0, [])) > 1:
                a0 -= dd
            if len(ends.get(k1, [])) > 1:
                a1 += dd
            s = ("q", cx, cy, a0, a1, ro, ri)
        elif s[0] == "bar":
            _, x0, y0, x1, y1 = s
            e = 0.6 / u
            s = ("bar", x0, y0 - e, x1, y1 + e) if (y1 - y0) >= (x1 - x0) else ("bar", x0 - e, y0, x1 + e, y1)
        out.append(s)
    return out


def shape_path(s, ox, oy, u):
    """SVG path data for a shape at grid origin (ox, oy) (on the baseline), u px per unit."""
    def P(x, y):
        return ox + x * u, oy - y * u
    k = s[0]
    if k == "bar":
        x0, y0 = P(s[1], s[4])
        x1, y1 = P(s[3], s[2])
        return f"M{fmt(x0)} {fmt(y0)}H{fmt(x1)}V{fmt(y1)}H{fmt(x0)}Z"
    if k == "poly":
        return "M" + "L".join(f"{fmt(x)} {fmt(y)}" for x, y in (P(*p) for p in s[1])) + "Z"
    if k == "q":
        _, cx, cy, a0, a1, ro, ri = s
        big = 1 if (a1 - a0) > 180 else 0
        s0, s1 = math.radians(a0), math.radians(a1)
        o0 = P(cx + ro * math.cos(s0), cy + ro * math.sin(s0))
        o1 = P(cx + ro * math.cos(s1), cy + ro * math.sin(s1))
        d = f"M{fmt(o0[0])} {fmt(o0[1])}A{fmt(ro * u)} {fmt(ro * u)} 0 {big} 0 {fmt(o1[0])} {fmt(o1[1])}"
        if ri > 0:
            i1 = P(cx + ri * math.cos(s1), cy + ri * math.sin(s1))
            i0 = P(cx + ri * math.cos(s0), cy + ri * math.sin(s0))
            d += f"L{fmt(i1[0])} {fmt(i1[1])}A{fmt(ri * u)} {fmt(ri * u)} 0 {big} 1 {fmt(i0[0])} {fmt(i0[1])}Z"
        else:
            cc = P(cx, cy)
            d += f"L{fmt(cc[0])} {fmt(cc[1])}Z"
        return d
    return ""


def kind_class(s):
    return {"q": "b", "bar": "r", "poly": "y", "path": "k"}[s[0]]


# ---------------------------------------------------------------------------------------------------------
# Construction: the ruler lines and compasses that draw each letter
# ---------------------------------------------------------------------------------------------------------
def edge_lines(s):
    """The ruler lines that construct a bar or a polygon: every edge's line, run on past both corners."""
    if s[0] == "bar":
        _, x0, y0, x1, y1 = s
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    elif s[0] == "poly":
        pts = s[1]
    else:
        return []
    xs, ys = zip(*pts)
    o = O * (0.6 if max(xs) - min(xs) < 2 and max(ys) - min(ys) < 2 else 1.0)   # dots: shorter run-on
    out = []
    for i in range(len(pts)):
        (ax, ay), (bx, by) = pts[i], pts[(i + 1) % len(pts)]
        L = math.hypot(bx - ax, by - ay)
        if L < 1e-6:
            continue
        dx, dy = (bx - ax) / L, (by - ay) / L
        out.append((ax - dx * o, ay - dy * o, bx + dx * o, by + dy * o))
    return out


def guide_lines(shapes):
    """The letter's own guidelines (baseline and x-height, and the ascender or descender line if it reaches
    them), as wide as the letter and run on past it."""
    ex = [extent(s) for s in shapes if s[0] != "path"]
    if not ex:
        return []
    x0, x1 = min(e[0] for e in ex) - O, max(e[2] for e in ex) + O
    top, bot = max(e[3] for e in ex), min(e[1] for e in ex)
    lv = [ASC] if top > 6.0 else []
    lv += [X_H, 0.0] + ([DESC] if bot < -1.0 else [])
    return [(x0, y, x1, y) for y in lv]


def merge_lines(lines):
    """One ruler line per straight line (edges on the same line become one), each pointing the way it's
    drawn: down the page, or left to right if level. Ordered as a draftsman rules them: level lines (T-square)
    first, then the uprights, then the slants (set square). `lines` are ((x0, y0, x1, y1), owner); returns
    [(a, b, owners)]."""
    groups = {}
    for (x0, y0, x1, y1), owner in lines:
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy)
        dx, dy = dx / L, dy / L
        if dy > 1e-6 or (abs(dy) <= 1e-6 and dx < 0):
            dx, dy = -dx, -dy
        nx, ny = -dy, dx
        off = x0 * nx + y0 * ny
        key = (round(math.degrees(math.atan2(dy, dx)), 2), round(off, 3))
        t0, t1 = sorted((x0 * dx + y0 * dy, x1 * dx + y1 * dy))
        g = groups.setdefault(key, [dx, dy, nx, ny, off, t0, t1, set()])
        g[5], g[6] = min(g[5], t0), max(g[6], t1)
        g[7].add(owner)
    out = []
    for dx, dy, nx, ny, off, t0, t1, owners in groups.values():
        a = (nx * off + dx * t0, ny * off + dy * t0)
        b = (nx * off + dx * t1, ny * off + dy * t1)
        rank = 1 if abs(dx) < 1e-6 else (0 if abs(dy) < 1e-6 else 2)
        out.append((rank, min(a[0], b[0]), a, b, owners))
    out.sort(key=lambda r: (r[0], round(r[1], 3)))
    return [(a, b, owners) for _, _, a, b, owners in out]


def start_angle(arcs):
    """Where a compass starts (degrees, counter-clockwise from east): where its arcs begin after their
    widest gap, so it swings through the letter in one go; at the top for a full ring."""
    cov = [False] * 360
    for _, a0, a1 in arcs:
        for d in range(360):
            if (d + 0.5 - a0) % 360 < a1 - a0:
                cov[d] = True
    if all(cov):
        return 90.0
    best, run, best_end = -1, 0, 0
    for d in range(720):
        if cov[d % 360]:
            run = 0
            continue
        run += 1
        if run > best:
            best, best_end = run, d + 1
    return float(best_end % 360)


def compasses(shapes):
    """One compass per centre: the radii it draws, its start angle and the arcs it inks."""
    cs = {}
    for k, s in enumerate(shapes):
        if s[0] != "q":
            continue
        _, cx, cy, a0, a1, ro, ri = s
        c = cs.setdefault((round(cx, 3), round(cy, 3)), {"cx": cx, "cy": cy, "radii": set(), "arcs": []})
        c["radii"].update(r for r in (ro, ri) if r > 0.05)
        c["arcs"].append((k, a0, a1))
    for c in cs.values():
        c["start"] = start_angle(c["arcs"])
        c["radii"] = sorted(c["radii"])
    return list(cs.values())


def plan_letter(shapes):
    """A letter's own timeline (s from its start): when each ruler line and compass runs and each piece inks."""
    lines = merge_lines([(l, None) for l in guide_lines(shapes)]
                        + [(l, k) for k, s in enumerate(shapes) for l in edge_lines(s)])
    comps = compasses(shapes)
    rule_t = [i * RULE_STEP for i in range(len(lines))]
    rule_end = rule_t[-1] + RULE_DUR if lines else 0.0
    ink = {}
    for i, (_, _, owners) in enumerate(lines):     # a bar or triangle inks once its last edge is ruled
        for k in owners - {None}:
            ink[k] = max(ink.get(k, 0.0), rule_t[i] + RULE_DUR - 0.04)
    c0 = 0.1 if lines else 0.0
    for j, c in enumerate(comps):
        c["t"] = c0 + j * SWEEP_STEP
        for k, a0, a1 in c["arcs"]:
            rel0 = (a0 - c["start"]) % 360
            if rel0 + (a1 - a0) > 360.001:
                rel0 = 0.0
            ink[k] = c["t"] + (rel0 + 12) / 360 * SWEEP
    for k, s in enumerate(shapes):
        ink.setdefault(k, 0.1)
    end = max([rule_end] + [c["t"] + SWEEP for c in comps] + [t + INK for t in ink.values()])
    return {"lines": [(a, b) for a, b, _ in lines], "rule_t": rule_t, "comps": comps, "ink": ink, "dur": end}


# ---------------------------------------------------------------------------------------------------------
# Layout and timeline
# ---------------------------------------------------------------------------------------------------------
def layout(band):
    lines = [l.lower() for l in NP.split_two(NAME)]
    sets = [set_line(l) for l in lines]
    LG = 1.55  # gap between one line's lowest ink and the next line's highest
    width_u = max(s[1] for s in sets)
    height_u = sets[0][2] + sum(-a[3] + LG + b[2] for a, b in zip(sets, sets[1:])) - sets[-1][3]
    u = min(U_MAX, NAME_MAX_W / width_u, (H_MAX - NAME_TOP - 72 - band) / height_u)
    base = NAME_TOP + sets[0][2] * u
    letters = []
    for li, (chars, adv, ltop, lbot) in enumerate(sets):
        if li:
            base += (-sets[li - 1][3] + LG + ltop) * u
        for x, shapes, ch in chars:
            ox = NAME_X + x * u

            def P(p, ox=ox, oy=base):
                return ox + p[0] * u, oy - p[1] * u
            plan = plan_letter(shapes)
            plan["lines"] = [(P(a), P(b)) for a, b in plan["lines"]]
            for c in plan["comps"]:
                c["cx"], c["cy"] = P((c["cx"], c["cy"]))
                c["radii"] = [r * u for r in c["radii"]]
            order = {"q": 0, "path": 0, "bar": 1, "poly": 2}
            pieces = []
            for k, (s, m) in enumerate(zip(shapes, mend(shapes, u))):
                if m[0] == "path":
                    d = f'transform="translate({fmt(ox, 2)} {fmt(base, 2)}) scale({u:.4f})" d="{m[1]}"'
                else:
                    d = f'd="{shape_path(m, ox, base, u)}"'
                pieces.append((order[m[0]], k, kind_class(m), d))
            plan["pieces"] = [(k, c, d) for _, k, c, d in sorted(pieces, key=lambda p: p[0])]
            letters.append(plan)
    bottom = base - sets[-1][3] * u
    return letters, u, bottom


def schedule(letters):
    """Absolute times: letters one after another (each starts as the one before is being inked), squeezed
    if the name is long; then when the construction clears and the ink lifts."""
    t = FIRST
    for L in letters:
        L["t0"] = t
        t += max(0.2, L["dur"] - OVERLAP)
    span = letters[-1]["t0"] - FIRST if letters else 0
    if span > SPAN_MAX:
        for L in letters:
            L["t0"] = FIRST + (L["t0"] - FIRST) * SPAN_MAX / span
    done = max(L["t0"] + L["dur"] for L in letters) if letters else FIRST
    step = min(OUT_STEP, (OUT - OUT_DUR - 0.1) / max(1, len(letters) - 1))
    for i, L in enumerate(letters):
        L["dim"] = L["t0"] + L["dur"] + DIM_AFTER
        L["out"] = T - OUT + i * step
    return done, done + CLEAR


class Keyframes:
    """Every animated element gets keyframes over the whole loop (linear between stops); identical ones are
    shared."""

    def __init__(self):
        self.names, self.rules = {}, []

    def __call__(self, stops):
        out, last = [], -1.0
        for t, v in stops:
            p = round(100 * min(max(t, 0.0), T) / T, 3)
            if p <= last:
                p = last + 0.001
            last = p
            out.append(f"{fmt(p, 3)}%{{{v}}}")
        body = "".join(out)
        if body not in self.names:
            self.names[body] = f"k{len(self.names):x}"
            self.rules.append(f"@keyframes {self.names[body]}{{{body}}}")
        return self.names[body]


def hairline_stops(t0, dur, dim, clear):
    """A hairline is drawn on from t0 (its dash runs in), goes faint at `dim`, and fades out at `clear`."""
    on, faint = "opacity:1;stroke-dashoffset:0", f"opacity:{fmt(DIM, 2)};stroke-dashoffset:0"
    stops = [(0, "opacity:0;stroke-dashoffset:1"), (t0, "opacity:1;stroke-dashoffset:1"), (t0 + dur, on)]
    if dim + DIM_DUR < clear:
        stops += [(dim, on), (dim + DIM_DUR, faint), (clear, faint)]
    else:
        stops += [(clear, on)]
    return stops + [(clear + CLEAR_DUR, "opacity:0;stroke-dashoffset:0"), (T, "opacity:0;stroke-dashoffset:1")]


def circle_d(cx, cy, r, start):
    """A full circle from `start` degrees, counter-clockwise on screen (the way the compass swings)."""
    a = math.radians(start)
    x0, y0 = cx + r * math.cos(a), cy - r * math.sin(a)
    x1, y1 = cx - r * math.cos(a), cy + r * math.sin(a)
    return (f"M{fmt(x0, 2)} {fmt(y0, 2)}A{fmt(r, 2)} {fmt(r, 2)} 0 1 0 {fmt(x1, 2)} {fmt(y1, 2)}"
            f"A{fmt(r, 2)} {fmt(r, 2)} 0 1 0 {fmt(x0, 2)} {fmt(y0, 2)}")


def line_d(a, b):
    return f"M{fmt(a[0])} {fmt(a[1])}L{fmt(b[0])} {fmt(b[1])}"


def compass_svg(ro):
    """A drafting compass seen from above, pointing east: the needle leg on the centre, the pen leg on the
    circle, the hinge and its handle off to one side."""
    hx, hy = ro / 2, max(8.0, 0.42 * ro)
    return (f'<path d="M0 0L{fmt(hx)} {fmt(hy)}L{fmt(ro)} 0M{fmt(hx)} {fmt(hy)}l{fmt(hy / ro * 7)} {fmt(7)}"/>'
            f'<circle class="pn" cx="{fmt(hx)}" cy="{fmt(hy)}" r="2.8"/><circle class="pn" cx="{fmt(ro)}" r="2.3"/>'
            f'<circle class="nd" r="2.3"/>')


def construction(letters, clear, kf):
    """The hairlines (ruler lines, compass circles, centre marks), the compasses and the inks, as SVG."""
    hl, arms, inks = [], [], []
    for L in letters:
        t0 = L["t0"]
        for (a, b), t in zip(L["lines"], L["rule_t"]):
            k = kf(hairline_stops(t0 + t, RULE_DUR, L["dim"], clear))
            hl.append(f'<path class="h" pathLength="1" style="animation-name:{k}" d="{line_d(a, b)}"/>')
        for c in L["comps"]:
            ts = t0 + c["t"]
            k = kf(hairline_stops(ts, SWEEP, L["dim"], clear))
            for r in c["radii"]:
                hl.append(f'<path class="h" pathLength="1" style="animation-name:{k}" '
                          f'd="{circle_d(c["cx"], c["cy"], r, c["start"])}"/>')
            m = kf(hairline_stops(ts - 0.1, 0.1, L["dim"], clear))
            x, y, e = c["cx"], c["cy"], MARK
            hl.append(f'<path class="h" pathLength="1" style="animation-name:{m}" '
                      f'd="M{fmt(x - e)} {fmt(y)}H{fmt(x + e)}M{fmt(x)} {fmt(y - e)}V{fmt(y + e)}"/>')
            s = c["start"]
            rot = lambda a: f"transform:rotate({fmt(-a, 1)}deg)"
            k = kf([(0, f"opacity:0;{rot(s)}"), (ts - 0.08, f"opacity:0;{rot(s)}"), (ts, f"opacity:1;{rot(s)}"),
                    (ts + SWEEP, f"opacity:1;{rot(s + 360)}"), (ts + SWEEP + 0.1, f"opacity:0;{rot(s + 360)}"),
                    (T, f"opacity:0;{rot(s + 360)}")])
            ro = c["radii"][-1]
            arms.append(f'<g transform="translate({fmt(c["cx"], 2)} {fmt(c["cy"], 2)})"><g class="am" '
                        f'style="animation-name:{k}">{compass_svg(ro)}</g></g>')
        # Each piece inks in on its own; the letter lifts as one, so the pieces' overlaps never show.
        k = kf([(0, "opacity:1"), (L["out"], "opacity:1"), (L["out"] + OUT_DUR, "opacity:0"), (T, "opacity:0")])
        inks.append(f'<g class="i" style="animation-name:{k}">')
        for kk, cls, d in L["pieces"]:
            ti = t0 + L["ink"][kk]
            k = kf([(0, "opacity:0"), (ti, "opacity:0"), (ti + INK, "opacity:1"), (T, "opacity:1")])
            inks.append(f'<path class="{cls} i" style="animation-name:{k}" {d}/>')
        inks.append("</g>")
    return "".join(hl), "".join(inks), "".join(arms)


FONTS = {False: JOST, True: JOST}
VAR = {False: {"wght": 420}, True: {"wght": 560}}


def trim(svg):
    """Round the numbers in path data to 0.1 px: text outlines need no more at these sizes."""
    num = re.compile(r"-?\d+\.\d+")
    return re.sub(r'd="([^"]*)"', lambda m: 'd="' + num.sub(lambda n: fmt(float(n.group()), 1), m.group(1)) + '"', svg)


def text_lines(text, size, max_w, fill, emph_fill, lh):
    """The text in lowercase, wrapped to max_w, from y = 0 (about the ascender line) down; returns (svg, height)."""
    out = []
    lines = rich_lines(NP.spans(text.lower()), FONTS, size, max_w, variations=VAR)
    for n, (line, w) in enumerate(lines):
        svg, _ = rich_path(line, FONTS, size, variations=VAR, fills={False: fill, True: emph_fill})
        y = size * 0.72 + n * size * lh
        out.append(f'<g transform="translate(0 {fmt(y, 2)})">{svg}</g>')
    return trim("".join(out)), (size * 0.72 + (len(lines) - 1) * size * lh + size * 0.24) if lines else 0.0


def text_block(c):
    """The role, the "before" line and the website under the rule (desktop), and the role alone, larger,
    for a phone; with the height of the taller of the two."""
    tw = W - 2 * PAD
    role, before = CFG["role"], CFG["before"]
    dk, dh = "", 0.0
    site = CFG["website"].lower()
    site_svg, site_w = "", 0.0
    if site:
        d, site_w, _, _ = text_path(JOST, site, 19, variations={"wght": 600})
        d = trim(f'd="{d}"')[3:-1]
        site_svg = f'<path transform="translate({fmt(tw - site_w, 2)} {fmt(19 * 0.72, 2)})" fill="{c["ink"]}" d="{d}"/>'
    room = tw - (site_w + 36 if site else 0)
    if role:
        dk, dh = text_lines(role, 19, room, c["ink"], c["r"], 1.32)
    dk += site_svg
    dh = max(dh, 19 * 0.96 if site else 0)
    if before:
        s, h = text_lines(before, 15.5, room, c["muted"], c["muted"], 1.32)
        off = dh + 9 if dh else 0
        dk += f'<g transform="translate(0 {fmt(off, 2)})">{s}</g>'
        dh = off + h
    ph, phh = text_lines(role, 31, tw, c["ink"], c["r"], 1.22) if role else ("", 0.0)
    return dk, ph, max(dh, phh)


def banner(theme, letters, bottom, clear, band):
    c = THEMES[theme]
    dk, ph, _ = text_block(c)
    rule_y = bottom + 24
    text_y = rule_y + 8 + 16
    H = math.ceil(text_y + band + PAD - 6) if band else math.ceil(rule_y + 8 + PAD - 6)
    sheet_h = H - 8
    kf = Keyframes()
    hl, inks, arms = construction(letters, clear, kf)
    role = CFG["role"]
    label = NP.esc(f"{NAME}, constructed with compass and ruler." + (f" {NP.plain(role)}" if role else ""))
    anim = f"animation-duration:{T}s;animation-timing-function:linear;animation-iteration-count:infinite;animation-fill-mode:both"
    css = f"""
.r{{fill:{c['r']}}}.b{{fill:{c['b']}}}.y{{fill:{c['y']}}}.k{{fill:{c['k']}}}
.i,.h,.am{{{anim}}}
.h{{fill:none;stroke:{c['hair']};stroke-width:1;stroke-dasharray:1 2;opacity:0}}
.am{{opacity:0}}.am path{{fill:none;stroke:{c['tool']};stroke-width:1.7;stroke-linejoin:round;stroke-linecap:round}}.pn{{fill:{c['tool']}}}
.nd{{fill:{c['sheet']};stroke:{c['tool']};stroke-width:1.4}}
.ph{{visibility:hidden}}
{chr(10).join(kf.rules)}
@media (max-width:500px){{.dk{{visibility:hidden}}.ph{{visibility:visible}}.h{{stroke-width:2.2}}.am path{{stroke-width:2.6}}}}
@media (prefers-reduced-motion:reduce){{.i,.h,.am{{animation:none!important}}}}
"""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {W} {H}" role="img" aria-label="{label}">'
        f"<title>{label}</title><style>{css}</style>"
        f'<rect width="{W}" height="{sheet_h}" fill="{c["sheet"]}"/>'
        f"<g>{hl}</g><g>{inks}</g><g>{arms}</g>"
        + f'<rect x="{PAD}" y="{fmt(rule_y)}" width="{W - 2 * PAD}" height="8" fill="{c["rule"]}"/>'
        + f'<g class="dk" transform="translate({PAD} {fmt(text_y, 2)})">{dk}</g>'
        + f'<g class="ph" transform="translate({PAD} {fmt(text_y, 2)})">{ph}</g>'
        + "</svg>"
    ), H


# ---------------------------------------------------------------------------------------------------------
# Buttons
# ---------------------------------------------------------------------------------------------------------
def link_svg(theme, i, label):
    c = THEMES[theme]
    size = 15
    d, w, _, _ = text_path(JOST, label.lower(), size, variations={"wght": 520})
    h, icon, pad = 34, 14, 12
    Wb = math.ceil(pad + icon + 10 + w + pad)
    kind = i % 3
    ix, iy = pad, (h - icon) / 2
    if kind == 0:
        shape = f'<circle cx="{fmt(ix + icon / 2)}" cy="{fmt(h / 2)}" r="{fmt(icon / 2)}" fill="{c["b"]}"/>'
    elif kind == 1:
        shape = f'<rect x="{fmt(ix + 1)}" y="{fmt(iy + 1)}" width="{icon - 2}" height="{icon - 2}" fill="{c["r"]}"/>'
    else:
        th = icon * math.sqrt(3) / 2
        shape = (f'<path d="M{fmt(ix)} {fmt(h / 2 + th / 2)}L{fmt(ix + icon)} {fmt(h / 2 + th / 2)}L{fmt(ix + icon / 2)} '
                 f'{fmt(h / 2 - th / 2)}Z" fill="{c["y"]}"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wb}" height="{h}" viewBox="0 0 {Wb} {h}" role="img" '
        f'aria-label="{NP.esc(label)}"><rect width="{Wb}" height="{h}" fill="{c["sheet"]}"/>'
        f'<rect y="{h - 3}" width="{Wb}" height="3" fill="{c["rule"]}"/>{shape}'
        + trim(f'<path transform="translate({fmt(pad + icon + 10, 2)} {fmt(h / 2 + 4.6, 2)})" fill="{c["ink"]}" d="{d}"/>') + "</svg>"
    )


def main():
    _, _, band = text_block(THEMES["light"])
    letters, u, bottom = layout(band)
    done, clear = schedule(letters)
    H = 0
    for theme in ("dark", "light"):
        svg, H = banner(theme, letters, bottom, clear, band)
        NP.write(theme, svg)
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, i, link["label"]))
    print(f"{NAME}: {len(letters)} letters, u = {u:.2f}, {W} x {H}; first letter at {FIRST:.2f} s, name complete "
          f"at {done:.2f} s, construction gone at {clear + CLEAR_DUR:.2f} s, ink lifts at {T - OUT:.2f} s (loop {T:g} s)")


if __name__ == "__main__":
    main()
