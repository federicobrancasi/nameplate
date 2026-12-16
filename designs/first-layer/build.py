#!/usr/bin/env python3
"""First Layer: the name, printed by an FDM 3D printer as the first layer of a print.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs first-layer

Seen straight down on the printer's build sheet. The name is set in Geist Black and sliced for real (slicer.py):
every letter gets a wall (an iso-line of its distance field, half a bead in from the outline) and solid infill
(45 degree lines one bead apart, linked into zig-zags). First the sliced toolpaths show up as a faint preview; the
printer lays a purge line (it is the rule above the role), then prints the letters one after the other the way
a slicer's "sequential" mode does, each wall first, then its infill, travelling between them, while a readout
counts up to 100 %. When the whole name stands the head parks, a glint runs over the print and it holds; then
the part is lifted off the sheet and the job starts again.

One SVG, pure vector CSS keyframes: every bead is a stroke revealed with stroke-dashoffset (pathLength="1") at the
speed of its feature, a short bright dash rides behind the tip (the bead still molten), and the nozzle rides the
whole job path with offset-path / offset-distance on the same clock, so it is always on the tip of the bead it
lays. Plays at full speed in Safari too.
"""
import math
import random
import re

import numpy as np

import nameplate as NP
import slicer as SL
from nptext import measure, missing, rich_lines, rich_path, text_path

CFG = NP.config()
NAME = CFG["name"]

GEIST = NP.font("Geist", "Geist[wght].ttf")
MONO = NP.font("GeistMono", "GeistMono[wght].ttf")
NAME_VAR = {"wght": 900}

W = 846
PAD = 34
NAME_TOP = 30              # the name's highest ink
SIZE_MAX = 178             # font size of the name, px
H_MAX = 478                # the banner, so banner and buttons stay within 540 px on the profile

T = 16.0                   # one loop, s
START = 0.55               # the nozzle starts the purge line
BUILD_END = 8.9            # ... and the last bead of the last letter is laid
PARK = 0.45                # then it lifts and parks
LIFT = 1.35                # the part is lifted off this long before the loop ends ...
LIFT_DUR = 0.55            # ... over this
HOME = 0.75                # the nozzle travels home this long before the loop ends
HOT = 34.0                 # the molten bead behind the nozzle, px
GLINT = (0.7, 0.6, 0.55)   # once the name stands: a glint runs over it after this long, across it in this, each letter lit this long
BOTTOM = 6                 # clear space under the sheet, px
MAX_BYTES = 245_000        # a very long name drops the molten dash to stay under GitHub-friendly weight

# Relative speeds, as a slicer sets them (outer wall slowest, travel fastest).
SPEED = {"purge": 0.9, "outer": 1.0, "inner": 1.4, "infill": 2.4, "travel": 4.0}
WALLS = 1                  # walls per letter (then solid infill)
GHOST = (0.06, 0.42)       # the sliced toolpaths show up, left to right, over this, s

THEMES = {
    # Dark: a black textured PEI sheet, orange PLA.
    "dark": {"plate": "#232529", "speck": "#d8d2c4", "pit": "#000000", "lit": 0.07, "shade": 0.1,
             "f0": "#b9430c", "f1": "#f36b1c", "f2": "#ffd2a8", "f2_op": 0.42, "hot": "#fff1c4",
             "shadow": "#000000", "shadow_op": 0.55, "ink": "#ece9e2", "muted": "#8f8b84", "emph": "#ff7a2e",
             "travel": "#4cb6ff", "brass": ("#f4d27a", "#b8862f", "#6b4a12"), "hair": "#e9e4d8", "tick": "#4a4c52",
             "glow": "#ff8a3d", "glow_op": 0.22, "g_outer": "#8a909a", "g_infill": "#4d525b"},
    # Light: a pale satin sheet, the same orange PLA.
    "light": {"plate": "#e7e3dc", "speck": "#ffffff", "pit": "#6d655a", "lit": 0.5, "shade": 0.07,
              "f0": "#c2470b", "f1": "#f56d1d", "f2": "#ffd9b5", "f2_op": 0.5, "hot": "#fff6d8",
              "shadow": "#5a3a1c", "shadow_op": 0.32, "ink": "#1d1a16", "muted": "#6f685e", "emph": "#d4520f",
              "travel": "#1f6fe0", "brass": ("#ffe9a8", "#c9962f", "#6b4a12"), "hair": "#2a2520", "tick": "#b3aca1",
              "glow": "#ff9a52", "glow_op": 0.28, "g_outer": "#a59d91", "g_infill": "#cbc4b9"},
}


def fmt(v, nd=1):
    s = f"{v:.{nd}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# ---------------------------------------------------------------------------------------------------------
# Layout: the name in two lines, sliced
# ---------------------------------------------------------------------------------------------------------
def ink_extent(gl):
    pts = np.vstack([c for _, cs in gl for c in cs]) if gl else np.zeros((1, 2))
    return pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max()


def name_text(line):
    return NP.fold(line) if missing(GEIST, line) else line


def layout():
    lines = [name_text(l) for l in NP.split_two(NAME)]
    widths = [measure(GEIST, l, 100, variations=NAME_VAR) for l in lines]
    size = min(SIZE_MAX, (W - 2 * PAD) / max(widths) * 100)
    while True:
        gls, base = [], None
        for li, line in enumerate(lines):
            gl, _ = SL.glyph_outlines(GEIST, line, size, 0, 0, NAME_VAR)
            x0, y0, x1, y1 = ink_extent(gl)
            if base is None:
                base = NAME_TOP - y0
            else:
                base = gls[-1][2] + size * 0.1 - y0
            gl, _ = SL.glyph_outlines(GEIST, line, size, PAD - x0, base, NAME_VAR)
            gls.append((gl, base, base + y1))
        bottom = gls[-1][2]
        if bottom <= H_MAX - 118 or size < 40:
            break
        size *= 0.96
    return gls, size, bottom


def bead_width(size):
    return max(3.4, min(5.0, size * 0.0298))


def slice_name(gls, w):
    """Every letter's runs in print order: [(kind, points)], each list starting near where the last one ended."""
    letters = []
    pos = np.array([PAD, NAME_TOP])
    for gl, _, _ in gls:
        for _, cs in gl:
            f = SL.Field(cs)
            n = WALLS
            ws = SL.walls(f, w, n)
            runs = []
            for k in range(n):
                loops = [p for kk, p in ws if kk == k]
                while loops:
                    j = min(range(len(loops)), key=lambda j: np.min(np.hypot(*(loops[j] - pos).T)))
                    p = loops.pop(j)
                    s = int(np.argmin(np.hypot(*(p - pos).T)))
                    p = np.vstack([p[s:], p[:s + 1]])
                    runs.append(("outer" if k == 0 else "inner", np.round(p, 1)))
                    pos = p[-1]
            segs, u, nv, thr = SL.infill(f, w, n)
            for ch in SL.link_infill(f, segs, u, nv, w, thr, pos):
                runs.append(("infill", np.round(ch, 1)))
                pos = ch[-1]
            if runs:
                letters.append(runs)
    return letters


# ---------------------------------------------------------------------------------------------------------
# The job: purge line, letters, park; times and the nozzle's path
# ---------------------------------------------------------------------------------------------------------
def plan(letters, purge, park):
    """Times for every run and travel, scaled so the last bead is laid at BUILD_END."""
    home = np.round(np.array([purge[0][0] - 22, purge[0][1] + 12]), 1)
    jobs = [("purge", purge, -1)] + [(kind, p, li) for li, L in enumerate(letters) for kind, p in L]
    raw, pos = 0.0, home                    # the job's time at an outer-wall speed of 1 px/s
    for kind, p, _ in jobs:
        raw += math.dist(pos, p[0]) / SPEED["travel"] + SL.length(p) / SPEED[kind]
        pos = p[-1]
    v = raw / (BUILD_END - START)
    t, pos = START, home
    runs, travels = [], []
    for kind, p, li in jobs:
        dist = math.dist(pos, p[0])
        if dist > 0.5:
            dt = dist / (SPEED["travel"] * v)
            travels.append({"a": pos, "b": p[0], "t0": t, "t1": t + dt})
            t += dt
        dt = SL.length(p) / (SPEED[kind] * v)
        runs.append({"kind": kind, "pts": p, "t0": t, "t1": t + dt, "letter": li})
        t += dt
        pos = p[-1]
    end = t
    travels.append({"a": pos, "b": park, "t0": end + 0.05, "t1": end + PARK, "park": True})
    travels.append({"a": park, "b": home, "t0": T - HOME, "t1": T - HOME + 0.5, "home": True})
    return runs, travels, home, end, v


def job_path(runs, travels, home):
    """The nozzle's whole path as one polyline (travels and runs in order), and (time, distance) stops."""
    events = sorted([(r["t0"], "run", r) for r in runs] + [(tr["t0"], "travel", tr) for tr in travels],
                    key=lambda e: e[0])
    pts = [home]
    dist = 0.0
    stops = [(0.0, 0.0)]
    for _, kind, e in events:
        seq = e["pts"] if kind == "run" else np.array([e["a"], e["b"]])
        if math.dist(pts[-1], seq[0]) > 1e-6:      # never happens: travels close the gaps
            seq = np.vstack([pts[-1:], seq])
        stops.append((e["t0"], dist))
        for q in seq[1:]:
            dist += math.dist(pts[-1], q)
            pts.append(q)
        stops.append((e["t1"], dist))
    stops.append((T, dist))
    return np.array(pts), stops


class Keyframes:
    def __init__(self):
        self.names, self.rules = {}, []

    def __call__(self, stops):
        """Keyframes from (time s, declarations) stops; the last value holds to the end of the loop (without a 100%
        stop, CSS would run back to the element's own value)."""
        if stops[-1][0] < T:
            stops = list(stops) + [(T, stops[-1][1])]
        out, last = [], -1.0
        for t, v in stops:
            p = round(100 * min(max(t, 0.0), T) / T, 2)
            if p <= last:
                if last >= 100:
                    continue
                p = min(100.0, last + 0.01)
            last = p
            out.append(f"{fmt(p, 2)}%{{{v}}}")
        body = "".join(out)
        if body not in self.names:
            self.names[body] = f"k{len(self.names):x}"
            self.rules.append(f"@keyframes {self.names[body]}{{{body}}}")
        return self.names[body]


def num(v):
    """A number at 0.1 px, as short as it gets: 12.0 -> 12, 0.5 -> .5, -0.4 -> -.4."""
    s = f"{v:.1f}"
    if s.endswith(".0"):
        s = s[:-2]
    if s in ("-0", ""):
        return "0"
    return s.replace("-0.", "-.") if s.startswith("-0.") else (s[1:] if s.startswith("0.") else s)


def poly_d(p):
    """A polyline as path data in relative moves (points are on the 0.1 px grid, so nothing drifts)."""
    q = np.round(np.asarray(p, float) * 10).astype(int)
    out = [f"M{num(q[0][0] / 10)} {num(q[0][1] / 10)}"]
    run = []
    for (ax, ay), (bx, by) in zip(q[:-1], q[1:]):
        dx, dy = num((bx - ax) / 10), num((by - ay) / 10)
        run.append(dx + ("" if dy.startswith("-") else " ") + dy)
    if run:
        out.append("l" + " ".join(run).replace(" -", "-"))
    return "".join(out)


_CMD = re.compile(r"[MLHVQCZmlhvqcz]")


def rel_path(d):
    """Absolute path data (M L H V Q C Z, as fontTools writes it) as relative commands on a 0.1 px grid."""
    toks = re.findall(r"[MLHVQCZmlhvqcz]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?", d)
    out, i = [], 0
    cx = cy = sx = sy = 0                      # in tenths of a px
    cmd = None
    arity = {"M": 2, "L": 2, "H": 1, "V": 1, "Q": 4, "C": 6, "Z": 0}

    def q(v):
        return int(round(float(v) * 10))

    def pair(dx, dy):
        a, b = num(dx / 10), num(dy / 10)
        return a + ("" if b.startswith("-") else " ") + b
    while i < len(toks):
        t = toks[i]
        if _CMD.fullmatch(t):
            cmd = t.upper()
            i += 1
            if cmd == "Z":
                out.append("z")
                cx, cy = sx, sy
                continue
        n = arity[cmd]
        args = toks[i:i + n]
        i += n
        if cmd == "M":
            x, y = q(args[0]), q(args[1])
            out.append("m" + pair(x - cx, y - cy))
            cx, cy = sx, sy = x, y
            cmd = "L"
        elif cmd == "L":
            x, y = q(args[0]), q(args[1])
            out.append("l" + pair(x - cx, y - cy))
            cx, cy = x, y
        elif cmd == "H":
            x = q(args[0])
            out.append("h" + num((x - cx) / 10))
            cx = x
        elif cmd == "V":
            y = q(args[0])
            out.append("v" + num((y - cy) / 10))
            cy = y
        else:
            pts = [pair(args_x - cx, args_y - cy) for args_x, args_y in
                   ((q(args[k]), q(args[k + 1])) for k in range(0, n, 2))]
            out.append(cmd.lower() + pts[0] + "".join(p if p.startswith("-") else " " + p for p in pts[1:]))
            cx, cy = q(args[-2]), q(args[-1])
    return "".join(out)


def trim(svg):
    """Text outlines as relative path data on a 0.1 px grid: they need no more at these sizes."""
    return re.sub(r' d="([^"]*)"', lambda m: ' d="' + rel_path(m.group(1)) + '"', svg)


# ---------------------------------------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------------------------------------
NOTCHES = (0.17, 0.83)


def plate_d(H):
    """The spring-steel sheet: a rounded rectangle with two locating notches in its back (top) edge."""
    r, nw, nd = 14, 30, 9
    d = f"M{r} 0"
    for f in NOTCHES:
        cx = round(W * f)
        a, b = cx - nw / 2, cx + nw / 2
        d += (f"H{fmt(a - 4)}Q{fmt(a)} 0 {fmt(a)} 4V{nd - 4}Q{fmt(a)} {nd} {fmt(a + 4)} {nd}H{fmt(b - 4)}"
              f"Q{fmt(b)} {nd} {fmt(b)} {nd - 4}V4Q{fmt(b)} 0 {fmt(b + 4)} 0")
    d += f"H{W - r}Q{W} 0 {W} {r}V{H - r}Q{W} {H} {W - r} {H}H{r}Q0 {H} 0 {H - r}V{r}Q0 0 {r} 0Z"
    return d


def speckles(c, seed=7):
    """The textured PEI coat: one 90 px tile of tiny bright grains and dark pits, in three strengths each."""
    rnd = random.Random(seed)
    out = []
    for col, n, ops in ((c["speck"], 75, (0.1, 0.18, 0.3)), (c["pit"], 45, (0.12, 0.2, 0.3))):
        for op in ops:
            d = ""
            for _ in range(n // 3):
                x, y, s = rnd.uniform(0, 89), rnd.uniform(0, 89), rnd.choice((0.8, 1.0, 1.2, 1.5))
                d += f"M{fmt(x)} {fmt(y)}h{fmt(s)}v{fmt(s)}h-{fmt(s)}z"
            out.append(f'<path fill="{col}" opacity="{op}" d="{d}"/>')
    return "".join(out)


def ticks(c, H):
    """The sheet's printed scale: a tick every 10 px along the back and left edges, longer every 50."""
    d = ""
    x = 40
    while x < W - 30:
        if not any(abs(x - W * f) < 24 for f in NOTCHES):
            L = 6 if x % 50 == 0 else 3
            d += f"M{x} 0v{L}"
        x += 10
    y = 30
    while y < H - 20:
        d += f"M0 {y}h{6 if y % 50 == 0 else 3}"
        y += 10
    return f'<path class="tk" d="{d}"/>'


def nozzle_svg(c):
    """The hot-end seen from above: a brass hex nozzle with molten filament in its orifice, its shadow and a
    warm glow on the sheet, and the machine's X and Y axis hairlines through it."""
    hi, mid, lo = c["brass"]
    hexa = " ".join(f"{fmt(11 * math.cos(math.radians(a)), 2)},{fmt(11 * math.sin(math.radians(a)), 2)}"
                    for a in range(30, 390, 60))
    return (f'<path class="ax" d="M-900 0H900M0 -600V600"/>'
            f'<circle r="26" fill="url(#glow)"/>'
            f'<circle class="nsh" cx="6" cy="8" r="11.5"/>'
            f'<polygon points="{hexa}" fill="url(#brass)" stroke="{lo}" stroke-width=".9"/>'
            f'<circle r="6.2" fill="none" stroke="{lo}" stroke-opacity=".5" stroke-width="1"/>'
            f'<circle r="4.2" fill="url(#tip)"/>')


READOUT = (12.5, 58)        # the progress readout: digit size and bar length, px


def readout_width():
    return READOUT[1] + 9 + 4 * measure(MONO, "0", READOUT[0], variations={"wght": 500})


def text_block(c):
    """The role, the "before" line and the website under the purge line (desktop), with the printer's progress
    readout at the right of the second line; the role alone, larger, for a phone. Returns (desktop svg, phone
    svg, height, readout baseline)."""
    tw = W - 2 * PAD
    FONTS = {False: GEIST, True: GEIST}
    VAR = {False: {"wght": 430}, True: {"wght": 620}}

    def lines(text, size, max_w, fill, emph, lh):
        out = []
        ls = rich_lines(NP.spans(text), FONTS, size, max_w, variations=VAR)
        for n, (line, _) in enumerate(ls):
            svg, _ = rich_path(line, FONTS, size, variations=VAR, fills={False: fill, True: emph})
            out.append(f'<g transform="translate(0 {fmt(size * 0.74 + n * size * lh, 2)})">{svg}</g>')
        h = (size * 0.74 + (len(ls) - 1) * size * lh + size * 0.24) if ls else 0.0
        return trim("".join(out)), h

    site = CFG["website"]
    site_svg, site_w = "", 0.0
    if site:
        d, site_w, _, _ = text_path(MONO, site, 15, variations={"wght": 500})
        site_svg = trim(f'<path transform="translate({fmt(tw - site_w, 2)} {fmt(15 * 0.74 + 2, 2)})" fill="{c["ink"]}" d="{d}"/>')
    room = tw - max(site_w, readout_width()) - 36
    dk, dh = "", 0.0
    if CFG["role"]:
        dk, dh = lines(CFG["role"], 19, room, c["ink"], c["emph"], 1.3)
    dk += site_svg
    dh = max(dh, 17 if site else 0)
    if CFG["before"]:
        s, h = lines(CFG["before"], 15.5, room, c["muted"], c["muted"], 1.3)
        off = dh + 7 if dh else 0
        dk += f'<g transform="translate(0 {fmt(off, 2)})">{s}</g>'
        dh = off + h
    ry = (site and 15 * 0.74 + 2 or 19 * 0.74) + 23.5
    dh = max(dh, ry + 4)
    ph, phh = "", 0.0
    if CFG["role"]:
        for size in (31, 28, 25, 22):           # a phone shows the role alone, large, in at most two lines
            if len(rich_lines(NP.spans(CFG["role"]), FONTS, size, tw, variations=VAR)) <= 2:
                break
        ph, phh = lines(CFG["role"], size, tw, c["ink"], c["emph"], 1.2)
    return dk, ph, max(dh, phh), ry


def progress_svg(c, kf, t0, t1, reset):
    """The printer's progress, as it shows on its screen: a bar and the percentage, counting up while it prints
    (each digit slot holds the ten digits, switched step by step)."""
    size, bar = READOUT
    adv = measure(MONO, "0", size, variations={"wght": 500})
    digits = []
    for n in range(10):
        d, _, _, _ = text_path(MONO, str(n), size, variations={"wght": 500})
        digits.append(trim(f'<path id="n{n}" d="{d}"/>')[0:])
    pct, _, _, _ = text_path(MONO, "%", size, variations={"wght": 500})

    def at(p):                                 # the time the readout reaches p percent
        return t0 + (t1 - t0) * p / 100

    def steps(show):
        """Opacity keyframes for a glyph shown at the percentages where show(p) is true (p = 0..100)."""
        out, last = [(0, "opacity:" + ("1" if show(0) else "0"))], show(0)
        for p in range(1, 101):
            v = show(p)
            if v != last:
                out.append((at(p), "opacity:" + ("1" if v else "0")))
                last = v
        if show(0) != last:
            out.append((reset, "opacity:" + ("1" if show(0) else "0")))
        return out

    x0 = bar + 9
    slots = []
    for slot in range(3):
        for n in range(10):
            if slot == 0:
                show = (lambda p, n=n: p == 100 and n == 1)
            elif slot == 1:
                show = (lambda p, n=n: (p >= 10 and (p // 10) % 10 == n))
            else:
                show = (lambda p, n=n: p % 10 == n)
            st = steps(show)
            if len(st) == 1 and st[0][1] == "opacity:0":
                continue
            k = kf(st)
            cls = "dg d100" if show(100) else "dg"
            slots.append(f'<use href="#n{n}" class="{cls}" x="{fmt(x0 + slot * adv, 2)}" style="animation-name:{k}"/>')
    grow = kf([(0, "transform:scaleX(0)"), (t0, "transform:scaleX(0)"), (t1, "transform:scaleX(1)"),
               (reset, "transform:scaleX(1)"), (reset + 0.01, "transform:scaleX(0)")])
    return ("<defs>" + "".join(digits) + "</defs>"
            f'<rect y="-5" width="{bar}" height="3" rx="1.5" fill="{c["muted"]}" opacity=".35"/>'
            f'<rect class="a pb" y="-5" width="{bar}" height="3" rx="1.5" fill="{c["emph"]}" style="animation-name:{grow}"/>'
            f'<g fill="{c["muted"]}">{"".join(slots)}'
            + trim(f'<path transform="translate({fmt(x0 + 3 * adv, 2)} 0)" d="{pct}"/>') + "</g>")


def banner(theme, ctx):
    c = THEMES[theme]
    runs, travels, w, H = ctx["runs"], ctx["travels"], ctx["w"], ctx["H"]
    kf = Keyframes()
    defs, layers, ghosts = [], {"sh": [], "b0": [], "b1": [], "b2": [], "hot": []}, {}
    for i, r in enumerate(runs):
        defs.append(f'<path id="r{i:x}" pathLength="1" d="{poly_d(r["pts"])}"/>')
        k = kf([(0, "stroke-dashoffset:1"), (r["t0"], "stroke-dashoffset:1"), (r["t1"], "stroke-dashoffset:0")])
        use = f'<use href="#r{i:x}" style="animation-name:{k}"/>'
        if r["kind"] == "purge":
            use = use.replace("<use ", '<use class="pg" ')
        if r["kind"] in ("outer", "purge"):
            layers["sh"].append(use)
        for key in ("b0", "b1"):
            layers[key].append(use)
        layers["b2"].append((r["letter"], use))
        if r["letter"] >= 0:
            ghosts.setdefault(r["letter"], []).append(f'<use class="g{r["kind"][0]}" href="#r{i:x}"/>')
        # The fresh bead right behind the nozzle is still molten: a short bright dash rides with the tip, then
        # shrinks into the run's end as it cools.
        if not ctx["hot"]:
            continue
        L = SL.length(r["pts"])
        a = min(0.6, HOT / max(L, 1e-6))
        cool = min(0.25, (r["t1"] - r["t0"]) * a + 0.05)
        k = kf([(0, f"stroke-dashoffset:{fmt(a + 0.02, 3)}"), (r["t0"], f"stroke-dashoffset:{fmt(a + 0.02, 3)}"),
                (r["t1"], f"stroke-dashoffset:{fmt(a - 1, 3)}"), (r["t1"] + cool, "stroke-dashoffset:-1.02")])
        layers["hot"].append(f'<use href="#r{i:x}" style="stroke-dasharray:{fmt(a, 3)} 3;animation-name:{k}"/>')
    lift0 = T - LIFT
    gh = []
    x_lo, x_hi = PAD, W - PAD
    for li, us in ghosts.items():
        x = float(np.mean([runs[j]["pts"][:, 0].mean() for j, r in enumerate(runs) if r["letter"] == li]))
        t = GHOST[0] + (GHOST[1] - GHOST[0]) * (x - x_lo) / (x_hi - x_lo)
        k = kf([(0, "opacity:0"), (t, "opacity:0"), (t + 0.12, "opacity:1"), (lift0, "opacity:1"),
                (lift0 + LIFT_DUR, "opacity:0"), (T, "opacity:0")])
        gh.append(f'<g class="a" style="animation-name:{k}">{"".join(us)}</g>')
    # The highlights, one group per letter, so a glint can run across the finished name.
    hl, cur, xs = [], None, {}
    for li, use in layers["b2"]:
        if li != cur:
            if cur is not None:
                hl.append("</g>")
            cur = li
            x = xs.setdefault(li, float(np.mean([r["pts"][:, 0].mean() for r in runs if r["letter"] == li])))
            if li < 0:
                hl.append("<g>")
            else:
                tg = ctx["end"] + GLINT[0] + GLINT[1] * (x - x_lo) / (x_hi - x_lo)
                op, hi_op = fmt(c["f2_op"], 2), fmt(min(1.0, c["f2_op"] * 2.3), 2)
                k = kf([(0, f"stroke-opacity:{op}"), (tg, f"stroke-opacity:{op}"), (tg + GLINT[2] * 0.3, f"stroke-opacity:{hi_op}"),
                        (tg + GLINT[2], f"stroke-opacity:{op}")])
                hl.append(f'<g class="a" style="animation-name:{k}">')
        hl.append(use)
    if cur is not None:
        hl.append("</g>")
    tv = []
    for tr in travels:
        if tr.get("home") or math.dist(tr["a"], tr["b"]) < 14:
            continue
        k = kf([(0, "opacity:0"), (tr["t0"], "opacity:0"), (tr["t0"] + 0.01, "opacity:.85"), (tr["t1"] + 0.35, "opacity:0")])
        tv.append(f'<path style="animation-name:{k}" d="{poly_d([tr["a"], tr["b"]])}"/>')
    nz = kf([(t, f"offset-distance:{fmt(d, 1)}px") for t, d in ctx["stops"]])
    up = "transform:translate(-5px,-12px) scale(1.018)"
    lift = kf([(0, "opacity:1;transform:none"), (lift0, "opacity:1;transform:none"),
               (lift0 + LIFT_DUR * 0.55, f"opacity:1;{up}"), (lift0 + LIFT_DUR, f"opacity:0;{up}"), (T, f"opacity:0;{up}")])
    drop = kf([(0, "transform:none"), (lift0, "transform:none"), (lift0 + LIFT_DUR * 0.55, "transform:translate(9px,13px)"),
               (T, "transform:translate(9px,13px)")])
    dk, ph, _, ry = text_block(c)
    text_y = ctx["text_y"]
    rx = W - 2 * PAD - readout_width()
    dk += f'<g transform="translate({fmt(rx, 2)} {fmt(ry, 2)})">{progress_svg(c, kf, START, ctx["end"], lift0 + LIFT_DUR)}</g>'
    label = NP.esc(f"{NAME}, printed by a 3D printer, one letter after the other." +
                   (f" {NP.plain(CFG['role'])}" if CFG["role"] else ""))
    anim = (f"animation-duration:{T}s;animation-timing-function:linear;animation-iteration-count:infinite;"
            f"animation-fill-mode:both")
    o1, o2 = -0.08 * w, -0.17 * w
    bead = "fill:none;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:1 2"
    css = f"""
.a,.pr use,.tv path{{{anim}}}
.sh use{{{bead};stroke:{c['shadow']};stroke-opacity:{c['shadow_op']};stroke-width:{fmt(w * 1.2, 2)}}}
.b0 use{{{bead};stroke:{c['f0']};stroke-width:{fmt(w * 1.06, 2)}}}
.b1 use{{{bead};stroke:{c['f1']};stroke-width:{fmt(w * 0.8, 2)}}}
.b2 use{{{bead};stroke:{c['f2']};stroke-width:{fmt(w * 0.24, 2)}}}.b2 g{{stroke-opacity:{fmt(c['f2_op'], 2)}}}
.hot use{{fill:none;stroke:{c['hot']};stroke-opacity:.8;stroke-width:{fmt(w * 0.5, 2)};stroke-linecap:round;stroke-linejoin:round}}
.sh .pg{{stroke-width:{fmt(w * 1.45, 2)}}}.b0 .pg{{stroke-width:{fmt(w * 1.32, 2)}}}.b1 .pg{{stroke-width:{fmt(w * 1.0, 2)}}}.b2 .pg{{stroke-width:{fmt(w * 0.3, 2)}}}
.gh{{fill:none;stroke-width:.9;stroke-linejoin:round}}.go{{stroke:{c['g_outer']}}}.gi{{stroke:{c['g_infill']}}}
.tv path{{fill:none;stroke:{c['travel']};stroke-width:1;stroke-dasharray:3 3;opacity:0}}
.nz{{offset-path:path('{ctx["job_d"]}');offset-rotate:0deg;animation-name:{nz}}}
.ax{{fill:none;stroke:{c['hair']};stroke-opacity:.2;stroke-width:1;stroke-dasharray:2 4}}
.nsh{{fill:{c['shadow']};opacity:.4}}
.cur{{fill:none;stroke:{c['emph']};stroke-width:3}}
.tk{{fill:none;stroke:{c['tick']};stroke-width:1}}
.pr{{transform-box:view-box;transform-origin:{W / 2}px {fmt(ctx['mid_y'])}px;animation-name:{lift}}}
.dr{{animation-name:{drop}}}
.dg{{animation-duration:{T}s;animation-timing-function:step-end;animation-iteration-count:infinite;animation-fill-mode:both}}
.pb{{transform-box:fill-box;transform-origin:0 0}}
.ph{{visibility:hidden}}
{chr(10).join(kf.rules)}
@media (max-width:500px){{.dk{{visibility:hidden}}.ph{{visibility:visible}}.ax{{stroke-width:2.4}}.tv path{{stroke-width:2.2}}.gh{{stroke-width:1.6}}.cur{{stroke-width:5}}.tk{{stroke-width:2}}}}
@media (prefers-reduced-motion:reduce){{.a,.pr use,.tv path,.dg{{animation:none!important}}.nz,.tv,.gh,.hot,.dg{{visibility:hidden}}.d100{{visibility:visible}}}}
"""
    hi, mid, lo = c["brass"]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {W} {H + BOTTOM}" role="img" aria-label="{label}">'
        f"<title>{label}</title><style>{css}</style>"
        f'<defs><pattern id="tex" width="90" height="90" patternUnits="userSpaceOnUse">{speckles(c)}</pattern>'
        f'<linearGradient id="lit" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity="{c["lit"]}"/>'
        f'<stop offset=".55" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity="{c["shade"]}"/></linearGradient>'
        f'<linearGradient id="brass" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{hi}"/>'
        f'<stop offset=".55" stop-color="{mid}"/><stop offset="1" stop-color="{lo}"/></linearGradient>'
        f'<radialGradient id="tip"><stop offset="0" stop-color="{c["f2"]}"/><stop offset=".7" stop-color="{c["f1"]}"/>'
        f'<stop offset="1" stop-color="{c["f0"]}"/></radialGradient>'
        f'<radialGradient id="glow"><stop offset="0" stop-color="{c["glow"]}" stop-opacity="{c["glow_op"]}"/>'
        f'<stop offset="1" stop-color="{c["glow"]}" stop-opacity="0"/></radialGradient>'
        f'<clipPath id="plate"><path d="{plate_d(H)}"/></clipPath>'
        f'<clipPath id="scale"><path d="M0 0H{W}V7H7V{H}H0Z"/></clipPath>'
        + "".join(defs) + "</defs>"
        f'<path d="{plate_d(H)}" fill="{c["plate"]}"/>'
        f'<g clip-path="url(#plate)"><rect width="{W}" height="{H}" fill="url(#tex)"/><rect width="{W}" height="{H}" fill="url(#lit)"/>'
        + ticks(c, H) +
        f'<g class="dk" transform="translate({PAD} {fmt(text_y, 2)})">{dk}</g>'
        f'<g class="ph" transform="translate({PAD} {fmt(text_y, 2)})">{ph}</g>'
        f'<g class="gh">{"".join(gh)}</g>'
        f'<g class="a pr"><g class="sh" transform="translate(1.2 1.7)"><g class="a dr">{"".join(layers["sh"])}</g></g>'
        f'<g class="b0">{"".join(layers["b0"])}</g>'
        f'<g class="b1" transform="translate({fmt(o1, 2)} {fmt(o1, 2)})">{"".join(layers["b1"])}</g>'
        f'<g class="b2" transform="translate({fmt(o2, 2)} {fmt(o2, 2)})">{"".join(hl)}</g>'
        f'<g class="hot" transform="translate({fmt(o1, 2)} {fmt(o1, 2)})">{"".join(layers["hot"])}</g></g>'
        f'<g class="tv">{"".join(tv)}</g>'
        f'<g clip-path="url(#scale)"><g class="a nz"><path class="cur" d="M-1000 0H1000M0 -1000V1000"/></g></g>'
        f'<g class="a nz">{nozzle_svg(c)}</g></g>'
        + "</svg>"
    )


# ---------------------------------------------------------------------------------------------------------
# Buttons
# ---------------------------------------------------------------------------------------------------------
def link_svg(theme, label):
    c = THEMES[theme]
    size = 14
    d, tw, _, _ = text_path(GEIST, label, size, variations={"wght": 560})
    h, pad, bead = 34, 12, 14
    Wb = math.ceil(pad + bead + 9 + tw + pad)
    y = h / 2
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wb}" height="{h}" viewBox="0 0 {Wb} {h}" role="img" '
        f'aria-label="{NP.esc(label)}"><rect width="{Wb}" height="{h}" rx="7" fill="{c["plate"]}"/>'
        f'<path d="M{pad + 1} {fmt(y)}H{pad + bead - 1}" stroke="{c["f0"]}" stroke-width="5.2" stroke-linecap="round"/>'
        f'<path d="M{pad + 1} {fmt(y - 0.5)}H{pad + bead - 1}" stroke="{c["f1"]}" stroke-width="3.4" stroke-linecap="round"/>'
        f'<path d="M{pad + 1} {fmt(y - 1)}H{pad + bead - 1}" stroke="{c["f2"]}" stroke-opacity=".85" stroke-width="1.1" stroke-linecap="round"/>'
        f'<path transform="translate({pad + bead + 9} {fmt(y + size * 0.36, 2)})" fill="{c["ink"]}" d="{d}"/></svg>'
    )


def main():
    gls, size, bottom = layout()
    w = bead_width(size)
    letters = slice_name(gls, w)
    purge_y = bottom + 20
    purge = np.round(np.array([[PAD + 2, purge_y], [W - PAD - 2, purge_y]]), 1)
    park = np.round(np.array([W - PAD + 12, NAME_TOP + 6]), 1)
    runs, travels, home, end, v = plan(letters, purge, park)
    pts, stops = job_path(runs, travels, home)
    text_y = purge_y + 18
    _, _, band, _ = text_block(THEMES["light"])
    H = math.ceil(text_y + band + 22) if band else math.ceil(purge_y + 24)
    ctx = {"runs": runs, "travels": travels, "w": w, "H": H, "stops": stops, "job_d": poly_d(pts), "end": end,
           "text_y": text_y, "mid_y": (NAME_TOP + bottom) / 2}
    for theme in ("dark", "light"):
        ctx["hot"] = True
        svg = banner(theme, ctx)
        if len(svg.encode()) > MAX_BYTES:
            ctx["hot"] = False
            svg = banner(theme, ctx)
        NP.write(theme, svg)
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"]))
    first = runs[1]["t0"] if len(runs) > 1 else START
    print(f"{NAME}: {len(letters)} letters, {len(runs)} runs, size {size:.0f}, bead {w:.2f} px, outer wall "
          f"{v:.0f} px/s; purge at {START:.2f} s, first letter at {first:.2f} s, name complete at {end:.2f} s, "
          f"lifted at {T - LIFT:.2f} s (loop {T:g} s); {W} x {H}")


if __name__ == "__main__":
    main()
