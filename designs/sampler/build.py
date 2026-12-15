#!/usr/bin/env python3
"""Sampler: the name worked in cross stitch on a needlework sampler.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs sampler

The cloth is aida (blocks and holes, an SVG pattern). The name is set in a hand-drawn Roman sampler alphabet
(alphabet.py), 12 stitches tall, inside a border of a flowering vine. Every cross stitch is two half stitches,
each a twisted floss thread with sheen, twist and a shadow: SVG patterns, one per colour and direction, so
the whole sampler is a few dozen paths. The name starts as the blue print of a stamped kit and is stitched
letter by letter: each letter is a stroke of the stitch pattern along a scan of its rows, clipped to its
cells, and revealed one cell at a time by a stepped stroke-dashoffset animation (the / pass, then the \\ pass
crossing it). Then the role is backstitched in script (Hershey), the needle is parked in the cloth, and from
then on a soft sheen runs over the silk every few seconds. The cloth has pinking-shear edges.
"""
import math
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import alphabet as AB
import hershey
import nameplate as NP

CFG = NP.config()
W = 846
CMAX = 6.6  # largest stitch (cell) in px
E, BT = 2, 5  # bare cloth at the edge, border band (cells)
GX, GY = 4, 3  # inner gap between the border and the content (cells), sideways and up/down
LEAD = 3  # rows between two name lines
S_ROLE = 0.86  # script size (px per Hershey unit) for the role
S_BEFORE = 0.74
SCRIPT = hershey.load("scripts")
SLANT = 0.25

# ---- timing (s) --------------------------------------------------------------
T0 = 0.35  # first stitch
NAME_T = 5.4  # the whole name (longer names stitch faster)
PASS = 1.15  # one pass (/ or \) over one letter
CROSS_LAG = 0.32  # the \ pass starts this long after the / pass of the same letter
SHEEN = 11.0  # light runs over the finished name once every SHEEN seconds

THEMES = {
    "light": dict(
        bg="#ebe2cd", block="#f5efe1", hole="#c4b48f", weave="#8a6d3b", weave_a=0.06,
        vignette="#7a5a2a", vig_a=0.10, cast="#5a4320", stamp="#3f6fb8", stamp_a=0.6, shadow_a=0.30, sheen=0.30,
        thread={"n": "#9c1c2c", "g": "#5f7a4c", "l": "#97ab78", "r": "#c0545a", "p": "#d99aa0",
                "y": "#cf9e44", "b": "#3c5a8a"},
        role="#2a3150", emph="#9c1c2c", before="#6b5d48", needle="#c9ccd2",
    ),
    "dark": dict(
        bg="#14161b", block="#1e2128", hole="#060708", weave="#ffffff", weave_a=0.025,
        vignette="#000000", vig_a=0.3, cast="", stamp="#8fb4ec", stamp_a=0.38, shadow_a=0.55, sheen=0.42,
        thread={"n": "#f2e6cf", "g": "#3c9a6a", "l": "#8cc26e", "r": "#e8566a", "p": "#f29aa6",
                "y": "#f0bd4f", "b": "#6f9fe0"},
        role="#dfe6f0", emph="#f0bd4f", before="#9aa3b2", needle="#d7dbe2",
    ),
}

# ---- the border: a flowering vine (one period, 16 stitches long, 5 deep; row 0 is the outer edge) ----------
VINE_Y = [2, 3, 3, 4, 4, 4, 3, 3, 2, 1, 1, 0, 0, 0, 1, 1]
PERIOD = len(VINE_Y)
BAND = {}
for _x, _y in enumerate(VINE_Y):
    BAND[(_x, _y)] = "g"
for (_x, _y), _k in {
    # a flower standing on the outer side of each trough, on a short stem
    (4, 3): "g", (4, 0): "r", (3, 1): "r", (4, 1): "y", (5, 1): "r", (4, 2): "r",
    # a bud hanging on the inner side of each crest
    (12, 1): "g", (12, 2): "p", (11, 3): "p", (12, 3): "y", (13, 3): "p", (12, 4): "p",
    # leaves at the turns
    (7, 1): "l", (9, 3): "l", (15, 3): "l", (1, 1): "l",
}.items():
    BAND[(_x, _y)] = _k
CORNER = [
    "..r..",
    ".rpr.",
    "rpypr",
    ".rpr.",
    "..r..",
]


def band_cell(along, across, length):
    """Colour key of the border at (along, across) on a band `length` cells long, or None. The vine is centred
    on a standing flower, so both ends of every band match."""
    x = (along - length // 2 + 4) % PERIOD
    return BAND.get((x, across))


# ---- text: the role in backstitch script ---------------------------------------------------------------------
def script_words(runs):
    words, pending = [], False
    for text, emph in runs:
        for i, w in enumerate(text.split(" ")):
            if i > 0:
                pending = True
            if w:
                words.append([w, emph, pending and bool(words)])
                pending = False
    return words


SPACE = SCRIPT[" "][1] - SCRIPT[" "][0]


def wrap_script(text, max_units):
    words = script_words(NP.spans(text))
    lines, cur, cw = [], [], 0.0
    for w, e, sp in words:
        ww = hershey.word(SCRIPT, w, slant=SLANT)[2]
        add = ww + (SPACE if cur and sp else 0)
        if cur and cw + add > max_units:
            lines.append(cur)
            cur, cw = [(w, e, False)], ww
        else:
            cur.append((w, e, sp and bool(cur)))
            cw += ww + (SPACE if sp and cur[:-1] else 0)
    if cur:
        lines.append(cur)
    out = []
    for ln in lines:
        x, strokes = 0.0, []
        for w, e, sp in ln:
            if sp:
                x += SPACE
            st, dots, ww = hershey.word(SCRIPT, w, slant=SLANT)
            strokes.append((e, [[(px + x, py) for px, py in s] for s in st], [(px + x, py) for px, py in dots]))
            x += ww
        out.append((strokes, x))
    return out


# ---- layout --------------------------------------------------------------------------------------------------
def plan():
    name = CFG["name"]
    one = AB.layout(name.upper())
    frame = 2 * (E + BT + GX)
    if W / (one[1] + frame) >= 6.2 or len(NP.words(name)) < 2:
        texts = [name.upper()]
    else:
        texts = [t.upper() for t in NP.split_two(name)]
    lines = [AB.layout(t) for t in texts]
    need = max(l[1] for l in lines) + frame
    cols = max(need, math.ceil(W / CMAX))
    c = W / cols
    inner_px = (cols - frame) * c

    # role and "before" lines: one line each if they fit at their size (or a little smaller), else wrapped
    blocks = []
    for key, size in (("role", S_ROLE), ("before", S_BEFORE)):
        if not CFG[key]:
            continue
        whole = wrap_script(CFG[key], 1e9)
        if whole[0][1] * size <= inner_px:
            blocks.append((key, size, whole))
        elif whole[0][1] * size * 0.86 <= inner_px:
            blocks.append((key, inner_px / whole[0][1], whole))
        else:
            blocks.append((key, size, wrap_script(CFG[key], inner_px / size)))

    # rows
    y = E + BT + GY
    name_rows = []
    for i, (cells, w, top, bot, spans) in enumerate(lines):
        if i:
            y += LEAD
        y0 = y - top  # cap line row
        name_rows.append(y0)
        y = y0 + bot + 1
    text_lines = []  # (key, size, strokes, width px, baseline px)
    if blocks:
        base, prev = None, None
        for key, s, ls in blocks:
            for strokes, wu in ls:
                base = (y + 2.7) * c + 21 * s if base is None else base + (29 if key == prev else 35) * s
                text_lines.append((key, s, strokes, wu * s, base))
                prev = key
        y = math.ceil((base + 12 * s) / c) + 1
    rows = y + GY + BT + E
    return dict(c=c, cols=cols, rows=rows, lines=lines, name_rows=name_rows, text_lines=text_lines)


# ---- geometry helpers ---------------------------------------------------------------------------------------
def f(v):
    s = ("%.2f" % v).rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def runs_path(cells, c):
    """Rectangles of cells, merged into horizontal runs, as one path."""
    rows = {}
    for x, y in cells:
        rows.setdefault(y, []).append(x)
    out = []
    for y in sorted(rows):
        xs = sorted(rows[y])
        start = prev = xs[0]
        for x in xs[1:] + [None]:
            if x is not None and x == prev + 1:
                prev = x
                continue
            out.append(f"M{f(start * c)} {f(y * c)}h{f((prev - start + 1) * c)}v{f(c)}h{f(-(prev - start + 1) * c)}z")
            if x is not None:
                start = prev = x
    return "".join(out)


def thread(p0, p1, wm, we):
    """A half stitch: a thread from p0 to p1, wm wide in the middle, we at the holes (round ends)."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(dx, dy)
    ux, uy = dx / L, dy / L
    nx, ny = -uy, ux
    r = we / 2
    k = wm - r
    mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
    A = (p0[0] + nx * r, p0[1] + ny * r)
    B = (p1[0] + nx * r, p1[1] + ny * r)
    C = (p1[0] - nx * r, p1[1] - ny * r)
    D = (p0[0] - nx * r, p0[1] - ny * r)
    K1 = (mx + nx * k, my + ny * k)
    K2 = (mx - nx * k, my - ny * k)
    P = lambda p: f"{f(p[0])} {f(p[1])}"
    return (f"M{P(A)}Q{P(K1)} {P(B)}A{f(r)} {f(r)} 0 0 0 {P(C)}Q{P(K2)} {P(D)}A{f(r)} {f(r)} 0 0 0 {P(A)}Z",
            (ux, uy), (nx, ny), (mx, my))


VX, VY = 3, 2  # stitch variants per pattern tile


def stitch_defs(c, th):
    """Shared shapes for the two half-stitch directions, and one pattern per thread colour and direction."""
    rnd = random.Random(7)
    defs = []
    for d in (0, 1):  # 0: '/', 1: '\'
        shapes, shades, ridges, shadows, grads = [], [], [], [], []
        for j in range(VY):
            for i in range(VX):
                ox, oy = i * c, j * c
                e = 0.085 + rnd.uniform(-0.02, 0.02)
                e2 = 0.085 + rnd.uniform(-0.02, 0.02)
                jx = rnd.uniform(-0.03, 0.03)
                if d == 0:
                    p0 = (ox + (e + jx) * c, oy + (1 - e) * c)
                    p1 = (ox + (1 - e2 + jx) * c, oy + e2 * c)
                else:
                    p0 = (ox + (e - jx) * c, oy + e * c)
                    p1 = (ox + (1 - e2 - jx) * c, oy + (1 - e2) * c)
                wm = c * (0.47 + rnd.uniform(-0.03, 0.03))
                we = c * 0.22
                dpath, u, n, m = thread(p0, p1, wm, we)
                shapes.append(dpath)
                sd, _, _, _ = thread((p0[0] + 0.05 * c, p0[1] + 0.09 * c), (p1[0] + 0.05 * c, p1[1] + 0.09 * c), wm * 1.12, we * 1.2)
                shadows.append(sd)
                gid = f"g{d}{i}{j}"
                g0 = (m[0] + n[0] * wm / 2, m[1] + n[1] * wm / 2)
                g1 = (m[0] - n[0] * wm / 2, m[1] - n[1] * wm / 2)
                grads.append(
                    f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{f(g0[0])}" y1="{f(g0[1])}" '
                    f'x2="{f(g1[0])}" y2="{f(g1[1])}"><stop offset="0" stop-opacity=".42"/>'
                    f'<stop offset=".35" stop-opacity=".08"/><stop offset=".55" stop-color="#fff" stop-opacity="0"/>'
                    f'<stop offset=".8" stop-color="#fff" stop-opacity=".34"/><stop offset="1" stop-color="#fff" stop-opacity=".12"/>'
                    f'</linearGradient>')
                shades.append(f'<path fill="url(#{gid})" d="{dpath}"/>')
                # the twist of the floss: short slanted grooves across the thread
                L = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
                ph = rnd.uniform(-0.04, 0.04)
                rd = []
                for t in (0.24, 0.36, 0.48, 0.60, 0.72):
                    t += ph
                    hw = (we / 2 + (wm - we) / 2 * 4 * t * (1 - t)) * 0.82
                    px, py = p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t
                    sl = hw * 0.7
                    a = (px + n[0] * hw + u[0] * sl, py + n[1] * hw + u[1] * sl)
                    b = (px - n[0] * hw - u[0] * sl, py - n[1] * hw - u[1] * sl)
                    rd.append(f"M{f(a[0])} {f(a[1])}L{f(b[0])} {f(b[1])}")
                ridges.append("".join(rd))
        defs += grads
        defs.append(f'<path id="h{d}" fill="#000" fill-opacity="{th["shadow_a"]}" d="{"".join(shadows)}"/>')
        defs.append(f'<path id="t{d}" d="{"".join(shapes)}"/>')
        defs.append(f'<g id="s{d}">{"".join(shades)}</g>')
        defs.append(f'<path id="r{d}" fill="none" stroke="#000" stroke-opacity=".26" stroke-width="{f(0.06 * c)}" '
                    f'stroke-linecap="round" d="{"".join(ridges)}"/>')
    pats = []
    for key, col in th["thread"].items():
        for d in (0, 1):
            pats.append(f'<pattern id="p{key}{d}" patternUnits="userSpaceOnUse" width="{f(VX * c)}" height="{f(VY * c)}">'
                        f'<use href="#h{d}"/><use href="#t{d}" fill="{col}"/><use href="#s{d}"/><use href="#r{d}"/></pattern>')
    return "".join(defs) + "".join(pats)


def cloth_defs(c, th):
    h = 0.11 * c
    b0, b1 = 0.12 * c, 0.76 * c
    weave = "".join(f"M{f(b0)} {f(t * c)}h{f(b1)}M{f(t * c)} {f(b0)}v{f(b1)}" for t in (0.37, 0.63))
    return (
        f'<pattern id="cl" patternUnits="userSpaceOnUse" width="{f(c)}" height="{f(c)}">'
        f'<rect width="{f(c)}" height="{f(c)}" fill="{th["bg"]}"/>'
        f'<rect x="{f(b0)}" y="{f(b0)}" width="{f(b1)}" height="{f(b1)}" rx="{f(0.16 * c)}" fill="{th["block"]}"/>'
        f'<path d="{weave}" stroke="{th["weave"]}" stroke-opacity="{th["weave_a"]}" stroke-width="{f(0.07 * c)}"/>'
        f'<path fill="{th["hole"]}" d="M0 0h{f(h)}v{f(h)}h{f(-h)}zM{f(c - h)} 0h{f(h)}v{f(h)}h{f(-h)}zM0 {f(c - h)}h{f(h)}v{f(h)}h{f(-h)}z'
        f'M{f(c - h)} {f(c - h)}h{f(h)}v{f(h)}h{f(-h)}z"/></pattern>'
        f'<pattern id="st" patternUnits="userSpaceOnUse" width="{f(c)}" height="{f(c)}">'
        f'<path d="M{f(0.2 * c)} {f(0.2 * c)}L{f(0.8 * c)} {f(0.8 * c)}M{f(0.8 * c)} {f(0.2 * c)}L{f(0.2 * c)} {f(0.8 * c)}" '
        f'stroke="{th["stamp"]}" stroke-opacity="{th["stamp_a"]}" stroke-width="{f(0.075 * c)}" stroke-linecap="round"/></pattern>'
        f'<radialGradient id="vg" cx=".5" cy=".45" r=".75"><stop offset=".55" stop-color="{th["vignette"]}" stop-opacity="0"/>'
        f'<stop offset="1" stop-color="{th["vignette"]}" stop-opacity="{th["vig_a"]}"/></radialGradient>'
    )


# ---- the sampler -------------------------------------------------------------------------------------------
def pinked(w, h, m=1.0, a=2.6, p=6.4):
    """The cloth's outline, cut with pinking shears: a zigzag edge all round."""
    pts = []
    nx, ny = max(2, round((w - 2 * m) / p)), max(2, round((h - 2 * m) / p))
    sx, sy = (w - 2 * m) / nx, (h - 2 * m) / ny
    for i in range(nx):
        pts += [(m + i * sx, m), (m + (i + 0.5) * sx, m + a)]
    for j in range(ny):
        pts += [(w - m, m + j * sy), (w - m - a, m + (j + 0.5) * sy)]
    for i in range(nx):
        pts += [(w - m - i * sx, h - m), (w - m - (i + 0.5) * sx, h - m - a)]
    for j in range(ny):
        pts += [(m, h - m - j * sy), (m + a, h - m - (j + 0.5) * sy)]
    return "M" + "L".join(f"{f(x)} {f(y)}" for x, y in pts) + "Z"


def border_cells(P):
    cols, rows = P["cols"], P["rows"]
    cells = {}
    x0, x1 = E + BT, cols - E - BT  # top/bottom band runs between the corner squares
    y0, y1 = E + BT, rows - E - BT
    for x in range(x0, x1):
        for a in range(BT):
            k = band_cell(x - x0, a, x1 - x0)
            if k:
                cells[(x, E + a)] = k
                cells[(x, rows - 1 - E - a)] = k
    for y in range(y0, y1):
        for a in range(BT):
            k = band_cell(y - y0, a, y1 - y0)
            if k:
                cells[(E + a, y)] = k
                cells[(cols - 1 - E - a, y)] = k
    for cx, cy in ((E, E), (cols - E - BT, E), (E, rows - E - BT), (cols - E - BT, rows - E - BT)):
        for j, line in enumerate(CORNER):
            for i, k in enumerate(line):
                if k != ".":
                    cells[(cx + i, cy + j)] = k
    return cells


def name_letters(P):
    """[(cells, (x0, x1, y0, y1))] per letter, in reading order, on the banner grid."""
    out = []
    for (cells, w, top, bot, spans), y0 in zip(P["lines"], P["name_rows"]):
        x0 = (P["cols"] - w) // 2
        for s0, s1 in spans:
            lc = {(x0 + x, y0 + y) for x, y in cells if s0 <= x < s1}
            if lc:
                ys = [y for _, y in lc]
                out.append((lc, (x0 + s0, x0 + s1 - 1, min(ys), max(ys))))
    return out


def scan(box, c):
    """A boustrophedon path over the letter's rows (one cell wider than the letter on both sides, where the
    turns happen out of the clip). Returns (d, length, cells)."""
    x0, x1, y0, y1 = box
    a, b = (x0 - 1) * c, (x1 + 2) * c
    parts, n = [], 0
    for k, y in enumerate(range(y0, y1 + 1)):
        yc = (y + 0.5) * c
        if k == 0:
            parts.append(f"M{f(a)} {f(yc)}")
        else:
            parts.append(f"v{f(c)}")
            n += 1
        parts.append(f"H{f(b if k % 2 == 0 else a)}")
        n += x1 - x0 + 3
    return "".join(parts), n * c, n


def g1(v):
    s = ("%.1f" % v).rstrip("0").rstrip(".")
    s = "0" if s in ("-0", "") else s
    return s.replace("0.", ".", 1) if s.startswith(("0.", "-0.")) else s


def hpath(strokes, ox=0.0, oy=0.0):
    """Hershey strokes (font units) as a compact path: absolute moves, relative lines, 0.1 unit precision."""
    out = []
    for st in strokes:
        pts = [(round((ox + x) * 10), round((oy + y) * 10)) for x, y in st]
        d = [f"M{g1(pts[0][0] / 10)} {g1(pts[0][1] / 10)}l"]
        prev = pts[0]
        seg = []
        for p in pts[1:]:
            seg.append(f"{g1((p[0] - prev[0]) / 10)} {g1((p[1] - prev[1]) / 10)}")
            prev = p
        out.append(d[0] + " ".join(seg).replace(" -", "-"))
    return "".join(out)


def build(theme, P):
    th = THEMES[theme]
    c, cols, rows = P["c"], P["cols"], P["rows"]
    H = rows * c
    defs = [cloth_defs(c, th), stitch_defs(c, th)]
    edge = pinked(W, H - 5)
    defs.append(f'<path id="cp" d="{edge}"/>')
    body = []
    if th["cast"]:
        body.append(f'<g fill="{th["cast"]}"><use href="#cp" y="1" fill-opacity=".10"/><use href="#cp" y="2" fill-opacity=".06"/>'
                    f'<use href="#cp" y="3" fill-opacity=".03"/></g>')
    body += ['<use href="#cp" fill="url(#cl)"/>', '<use href="#cp" fill="url(#vg)"/>']

    # border, already stitched
    border = border_cells(P)
    for d in (0, 1):
        for key in th["thread"]:
            cs = [p for p, k in border.items() if k == key]
            if cs:
                body.append(f'<path fill="url(#p{key}{d})" d="{runs_path(cs, c)}"/>')

    # the name: printed, then stitched letter by letter
    letters = name_letters(P)
    allc = set().union(*[l[0] for l in letters]) if letters else set()
    name_d = runs_path(allc, c)
    defs.append(f'<path id="nm" d="{name_d}"/>')
    body.append('<use class="pr" href="#nm" fill="url(#st)"/>')
    css = []
    n = len(letters)
    step = (NAME_T - PASS - CROSS_LAG) / max(1, n - 1) if n > 1 else 0
    step = min(step, 0.55)
    end = T0
    layers = {0: [], 1: []}
    for i, (cells, box) in enumerate(letters):
        defs.append(f'<clipPath id="k{i}"><path d="{runs_path(cells, c)}"/></clipPath>')
        d, L, ncell = scan(box, c)
        t = T0 + i * step
        for lay in (0, 1):
            t1 = t + lay * CROSS_LAG
            layers[lay].append(
                f'<path class="sw" clip-path="url(#k{i})" fill="none" stroke="url(#pn{lay})" stroke-width="{f(c + 0.6)}" '
                f'stroke-dasharray="{f(L + 1)} {f(L + 1)}" stroke-dashoffset="{f(L + 1)}" '
                f'style="animation:sw {PASS}s steps({ncell},end) {t1:.2f}s forwards" d="{d}"/>')
            end = max(end, t1 + PASS)
    body += layers[0] + layers[1]
    css.append("@keyframes sw{to{stroke-dashoffset:0}}")
    # once it is all stitched, light runs over the silk now and then
    ys = [y for _, y in allc] or [0]
    sy0, sy1 = min(ys) * c, (max(ys) + 1) * c
    band = 150
    defs.append('<clipPath id="kn"><use href="#nm"/></clipPath>'
                f'<linearGradient id="shg" x1="0" y1="0" x2="1" y2=".35"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
                f'<stop offset=".5" stop-color="#fff" stop-opacity="{th["sheen"]}"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>')
    body.append(f'<g clip-path="url(#kn)"><rect class="sh" x="{-band}" y="{f(sy0)}" width="{band}" height="{f(sy1 - sy0)}" fill="url(#shg)" '
                f'style="animation-delay:{end + 3.2:.2f}s"/></g>')
    css.append(f".sh{{animation:sh {SHEEN}s linear infinite both}}@keyframes sh{{0%{{transform:translateX(0)}}"
               f"{int(100 * 2.6 / SHEEN)}%,100%{{transform:translateX({W + band}px)}}}}")

    # role and before: printed, then backstitched line by line
    t_role = end - 0.25
    last_pt, last_line = None, None
    for li, (key, s, strokes, wpx, base) in enumerate(P["text_lines"]):
        ink = key
        ox = (W - wpx) / 2
        dl = {False: [], True: []}
        dots = []
        for emph, st, dt in strokes:
            dl[emph and key == "role"].append(hpath(st))
            dots += dt
            if st:
                last_pt = (ox + st[-1][-1][0] * s, base - 9 * s + st[-1][-1][1] * s)
        tr = f'translate({f(ox)} {f(base - 9 * s)}) scale({s:.4f})'
        ids = []
        for emph in (False, True):
            if dl[emph]:
                defs.append(f'<path id="b{li}{int(emph)}" d="{"".join(dl[emph])}"/>')
                ids.append((emph, f"b{li}{int(emph)}"))
        sw = 1.75  # in font units: about 1.5 px
        dur = 0.5 + wpx / 520
        y_top, y_bot = base - 26 * s, base + 14 * s
        defs.append(f'<clipPath id="rc{li}"><rect x="{f(ox - 4)}" y="{f(y_top)}" width="0" height="{f(y_bot - y_top)}">'
                    f'<animate attributeName="width" from="0" to="{f(wpx + 8)}" begin="{t_role:.2f}s" dur="{dur:.2f}s" fill="freeze"/>'
                    f'</rect></clipPath>')
        uses = lambda: "".join(f'<use href="#{i}"/>' for _, i in ids)
        body.append(f'<g class="pr" transform="{tr}" fill="none" stroke="{th["stamp"]}" stroke-opacity="{th["stamp_a"] * 0.8:.2f}" '
                    f'stroke-width=".8" stroke-linecap="round" stroke-linejoin="round">{uses()}</g>')
        g = [f'<g class="rv" style="clip-path:url(#rc{li})"><g transform="{tr}" fill="none" stroke-linecap="round" stroke-linejoin="round">']
        g.append(f'<g stroke="#000" stroke-opacity="{th["shadow_a"] * 0.7:.2f}" stroke-width="{f(sw * 1.15)}" transform="translate(.5 .7)">{uses()}</g>')
        for emph, i in ids:
            col = th["emph"] if emph else th[ink]
            g.append(f'<use href="#{i}" stroke="{col}" stroke-width="{f(sw)}"/>')
        g.append(f'<g stroke="#fff" stroke-opacity=".3" stroke-width="{f(sw * 0.35)}" stroke-dasharray="4.5 3" '
                 f'stroke-linecap="butt" transform="translate(-.3 -.35)">{uses()}</g>')
        for x, y in dots:
            g.append(f'<circle cx="{g1(x)}" cy="{g1(y)}" r="{f(sw * 0.85)}" fill="{th[ink]}"/>')
        g.append("</g></g>")
        body.append("".join(g))
        t_role += dur
        last_line = (ox, ox + wpx, base, th[ink])
    if last_line and last_pt:
        body.append(needle(th, P, (last_pt[0] + 0.55 * c, last_pt[1] + 0.25 * c), last_line, t_role))

    css.append("@keyframes nd{from{opacity:0;transform:translate(var(--dx),var(--dy))}to{opacity:1;transform:none}}")
    css.append("@media (prefers-reduced-motion:reduce){.sw{animation:none!important;stroke-dasharray:none!important}"
               ".rv{clip-path:none!important}.nd,.sh{animation:none!important}.sh{visibility:hidden}}")
    label = NP.esc(CFG["name"] + (f" — {NP.plain(CFG['role'])}" if CFG["role"] else ""))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {f(H)}" width="100%" role="img" aria-label="{label}">'
        f'<title>{label}</title><style>{"".join(css)}</style><defs>{"".join(defs)}</defs>{"".join(body)}</svg>'
    )


def bez_len(p):
    n, L, prev = 40, 0.0, p[0]
    for k in range(1, n + 1):
        t = k / n
        q = [(1 - t) ** 3 * p[0][i] + 3 * (1 - t) ** 2 * t * p[1][i] + 3 * (1 - t) * t * t * p[2][i] + t ** 3 * p[3][i] for i in (0, 1)]
        L += math.hypot(q[0] - prev[0], q[1] - prev[1])
        prev = q
    return L


def needle(th, P, end_pt, line, t):
    """The needle, parked in the cloth after the last stitched line: woven under four blocks, its thread running
    from the last stitch to the eye. It slides in when the backstitching is done."""
    c, cols = P["c"], P["cols"]
    x0, x1, base, ink = line
    right = (cols - E - BT - 1) * c
    left = (E + BT + 1) * c
    head, hidden, tip = 6.6 * c, 1.5 * c, 2.7 * c
    ca, sa = math.cos(math.radians(10)), math.sin(math.radians(10))
    gap = 3.2 * c  # from the end of the text to the eye
    span = (gap + head + hidden + tip) * ca
    if right - x1 >= span:
        sgn, hx = 1, x1 + (gap + head) * ca
    elif x0 - left >= span:
        sgn, hx = -1, x0 - (gap + head) * ca
    else:
        return ""
    hy = base - 0.35 * c - (head - 1.1 * c) * sa
    ang = -10 if sgn > 0 else -170
    ux, uy = sgn * ca, -sa
    eye = (hx - ux * (head - 1.15 * c), hy - uy * (head - 1.15 * c))
    hw = 0.2 * c
    # local shapes (x along the needle, from the hole where it goes under the cloth)
    hd = (f"M0 {f(-hw * 0.85)}L{f(-head + hw)} {f(-hw)}A{f(hw)} {f(hw)} 0 0 0 {f(-head + hw)} {f(hw)}L0 {f(hw * 0.85)}Z"
          f"M{f(-head + 0.55 * c)} {f(-0.06 * c)}h{f(1.25 * c)}a{f(0.06 * c)} {f(0.06 * c)} 0 0 1 0 {f(0.12 * c)}h{f(-1.25 * c)}"
          f"a{f(0.06 * c)} {f(0.06 * c)} 0 0 1 0 {f(-0.12 * c)}Z")
    tp = (f"M{f(hidden)} {f(-hw * 0.85)}L{f(hidden + tip - 1.3 * c)} {f(-hw)}Q{f(hidden + tip)} {f(-0.06 * c)} "
          f"{f(hidden + tip)} 0Q{f(hidden + tip)} {f(0.06 * c)} {f(hidden + tip - 1.3 * c)} {f(hw)}L{f(hidden)} {f(hw * 0.85)}Z")
    grad = (f'<linearGradient id="ng" gradientUnits="userSpaceOnUse" x1="0" y1="{f(-hw)}" x2="0" y2="{f(hw)}">'
            f'<stop offset="0" stop-color="#5d636b"/><stop offset=".28" stop-color="#fff"/><stop offset=".5" stop-color="{th["needle"]}"/>'
            f'<stop offset=".85" stop-color="#6b7179"/><stop offset="1" stop-color="#3d4248"/></linearGradient>')
    holes = (f'<path d="M0 {f(-hw * 1.1)}L{f(hidden)} {f(-hw * 1.1)}L{f(hidden)} {f(hw * 1.6)}L0 {f(hw * 1.6)}Z" fill="#000" fill-opacity=".1"/>'
             f'<circle r="{f(0.2 * c)}" fill="#000" fill-opacity=".4"/><circle cx="{f(hidden)}" r="{f(0.2 * c)}" fill="#000" fill-opacity=".4"/>')
    tr = f"translate({f(hx)} {f(hy)}) rotate({ang:.2f})"
    shadow = f'<g transform="translate({f(hx + 0.9)} {f(hy + 1.8)}) rotate({ang:.2f})" fill="#000" fill-opacity="{th["shadow_a"] * 0.8:.2f}" fill-rule="evenodd"><path d="{hd}{tp}"/></g>'
    metal = f'<g transform="{tr}">{holes}<path fill="url(#ng)" fill-rule="evenodd" d="{hd}{tp}"/></g>'
    # the thread: from the last stitch, a loose curve over the cloth to the eye, and a short tail through it
    ex, ey = eye
    dx = ex - end_pt[0]
    p = [end_pt, (end_pt[0] + 0.25 * dx, end_pt[1] + 2.4 * c), (ex - 0.45 * dx, ey + 2.6 * c), (ex, ey)]
    tail = [(ex, ey), (ex + ux * 0.6 * c, ey - 0.9 * c), (ex - ux * 1.6 * c, ey - 1.4 * c), (ex - ux * 2.3 * c, ey - 0.2 * c)]
    L1, L2 = bez_len(p), bez_len(tail)
    P_ = lambda q: f"{f(q[0])} {f(q[1])}"
    d = f"M{P_(p[0])}C{P_(p[1])} {P_(p[2])} {P_(p[3])}"
    d2 = f"M{P_(tail[0])}C{P_(tail[1])} {P_(tail[2])} {P_(tail[3])}"
    sw = 1.55
    thr = (f'<g fill="none" stroke-linecap="round">'
           f'<path class="sw" d="{d}" stroke="#000" stroke-opacity="{th["shadow_a"] * 0.6:.2f}" stroke-width="{f(sw * 1.2)}" transform="translate(.5 .8)" '
           f'stroke-dasharray="{f(L1 + 1)} {f(L1 + 1)}" stroke-dashoffset="{f(L1 + 1)}" style="animation:sw .55s ease-out {t:.2f}s forwards"/>'
           f'<path class="sw" d="{d}" stroke="{ink}" stroke-width="{f(sw)}" stroke-dasharray="{f(L1 + 1)} {f(L1 + 1)}" '
           f'stroke-dashoffset="{f(L1 + 1)}" style="animation:sw .55s ease-out {t:.2f}s forwards"/>'
           f'<path class="sw" d="{d2}" stroke="{ink}" stroke-width="{f(sw)}" stroke-dasharray="{f(L2 + 1)} {f(L2 + 1)}" '
           f'stroke-dashoffset="{f(L2 + 1)}" style="animation:sw .3s ease-out {t + 0.5:.2f}s forwards"/></g>')
    return (f'<defs>{grad}</defs><g class="nd" style="animation:nd .6s cubic-bezier(.2,.7,.3,1) {t + 0.25:.2f}s both;'
            f'--dx:{f(-ux * 9)}px;--dy:{f(-uy * 9)}px">{shadow}{metal}</g>{thr}')


FUTURAL = hershey.load("futural")


def link_svg(theme, label, kind):
    """A link button: a little patch of the same aida with a running-stitch edge and the label backstitched."""
    th = THEMES[theme]
    s = 0.6
    strokes, dots, w = hershey.word(FUTURAL, NP.fold(label) if not label.isascii() else label)
    xs = [x for st in strokes for x, _ in st] or [0, w]
    wl = max(xs) - min(xs)
    pad = 14
    Wb = min(300, math.ceil(wl * s + 2 * pad))
    Hb = 34
    k = min(1.0, (Wb - 2 * pad) / max(1e-6, wl * s))
    sc = s * k
    ox = (Wb - wl * sc) / 2 - min(xs) * sc
    oy = Hb / 2 + 1.5 * sc + 0.5  # centre the band from cap line to baseline
    c = 4.2
    h = 0.12 * c
    cloth = (f'<pattern id="c" patternUnits="userSpaceOnUse" width="{f(c)}" height="{f(c)}"><rect width="{f(c)}" height="{f(c)}" fill="{th["bg"]}"/>'
             f'<rect x="{f(0.13 * c)}" y="{f(0.13 * c)}" width="{f(0.74 * c)}" height="{f(0.74 * c)}" rx="{f(0.15 * c)}" fill="{th["block"]}"/>'
             f'<path fill="{th["hole"]}" d="M0 0h{f(h)}v{f(h)}h{f(-h)}zM{f(c - h)} 0h{f(h)}v{f(h)}h{f(-h)}zM0 {f(c - h)}h{f(h)}v{f(h)}h{f(-h)}z'
             f'M{f(c - h)} {f(c - h)}h{f(h)}v{f(h)}h{f(-h)}z"/></pattern>')
    d = hpath(strokes)
    tr = f"translate({f(ox)} {f(oy)}) scale({sc:.4f})"
    sw = 1.55 / sc
    edge = th["thread"]["n"]
    ink = th["role"]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wb}" height="{Hb}" viewBox="0 0 {Wb} {Hb}" role="img" aria-label="{NP.esc(label)}">'
        f'<defs>{cloth}<path id="l" d="{d}"/></defs>'
        f'<rect x=".5" y=".5" width="{Wb - 1}" height="{Hb - 1}" rx="2.5" fill="url(#c)" stroke="#000" stroke-opacity=".12"/>'
        f'<rect x="3.5" y="3.5" width="{Wb - 7}" height="{Hb - 7}" rx="1" fill="none" stroke="{edge}" stroke-width="1.3" '
        f'stroke-dasharray="3.2 2.2" stroke-linecap="round"/>'
        f'<g transform="{tr}" fill="none" stroke-linecap="round" stroke-linejoin="round">'
        f'<use href="#l" stroke="#000" stroke-opacity="{th["shadow_a"] * 0.6:.2f}" stroke-width="{f(sw * 1.15)}" transform="translate(.6 .9)"/>'
        f'<use href="#l" stroke="{ink}" stroke-width="{f(sw)}"/>'
        f'<use href="#l" stroke="#fff" stroke-opacity=".3" stroke-width="{f(sw * 0.35)}" stroke-dasharray="6 4" stroke-linecap="butt" transform="translate(-.4 -.5)"/>'
        + "".join(f'<circle cx="{f(x)}" cy="{f(y)}" r="{f(sw * 0.8)}" fill="{ink}"/>' for x, y in dots)
        + '</g></svg>'
    )


def main():
    P = plan()
    for theme in ("dark", "light"):
        NP.write(theme, build(theme, P))
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"], link["kind"]))
    print(f"{CFG['name']}: {P['cols']} x {P['rows']} cells of {P['c']:.2f} px, banner {W} x {P['rows'] * P['c']:.0f}")


if __name__ == "__main__":
    main()
