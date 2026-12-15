#!/usr/bin/env python3
"""Top Billing: your name in lights on an old movie-palace marquee.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs top-billing

The marquee is seen face-on: a red enamel frame ringed with chaser bulbs, a fan on top that says STARRING,
the name panel and, under it, a milk-glass attraction board. The name is built as painted channel letters:
Hershey's single-stroke Roman gives each capital's centre line, which is stroked fat (a gold trim round an
enamel face) and studded with light bulbs at an even pitch along every stroke (accents become bulbs too).
The board carries the role and the "before" line in black changeable letters (Big Shoulders Display, the
emphasis in red), each hung on the tracks by hand, a little crooked.

Motion is vector only (CSS keyframes on groups, no filters): at curtain-up the board's tubes flicker on,
its letters are hung one by one and swing to rest, the name lights letter by letter and flashes twice;
then the frame's three-phase chaser runs, the name's own running lights step along its strokes every
12 s, one tired bulb flickers and one loose letter sways now and then. With prefers-reduced-motion
everything is simply lit.
"""
import math
import random
import re
import zlib

import hershey
import nameplate as NP
from nptext import text_path

CFG = NP.config()
NAME = CFG["name"]
ROLE = CFG["role"]
BEFORE = CFG["before"]

W = 846
BOARD = NP.font("BigShouldersDisplay", "BigShouldersDisplay[wght].ttf")

# ---- the name, in font units of Hershey's simplex Roman (capitals 21 units tall) ----------------------------
CAP_U = 21.0
TRACK_U = 3.2      # extra space between letters: the strokes get fat
CONDENSE = 0.9     # marquee capitals are a little narrower than Hershey's
SW_U = 5.2         # width of a channel letter's face
STEP_U = 3.15      # bulb pitch along a stroke
BR_U = 0.95        # bulb radius
GAP_U = 8.0        # between the two lines of the name
NAME_W = 700.0     # widest a line of the name may be (px)
CAP_MAX = 72.0     # tallest capitals (px)

# ---- the frame (px) ------------------------------------------------------------------------------------------
FX0, FX1 = 5.0, 841.0
FB = 26.0          # width of the bulb band around the frame
FR = 16.0          # outer corner radius
FBULB = 19.0       # chaser pitch
CREST_RX, CREST_RY = 178.0, 52.0   # the fan on top
TOP = 30.0         # frame's top edge (the crest rises above it)
MID = 12.0         # frame between the name panel and the board
PAD_T, PAD_B = 20.0, 22.0   # name panel: top to the capitals, baseline to the transom
BPAD = 12.0        # board: glass edge to the first track, last track to the edge
BOARD_W = 712.0    # widest a board row may be
BOARD_SIZES = (28, 26, 24, 22, 20)

# ---- timing (s) ---------------------------------------------------------------------------------------------
T0 = 0.35          # first letter catches
DT = 0.13          # next letter
CHASE = 0.72       # one turn of the frame's three-phase chaser
RUN = 12.0         # the name's own running lights: one loop
RUN_FROM, RUN_TO = 0.6, 0.93    # ... run during this part of each loop (7.2 to 11.2 s, then every 12 s)
RUN_STEP = 0.24    # one step of the running lights
RUN_DELAY = 0.0    # the first loop starts with this many seconds already gone
HANG_AT = 0.55     # the first changeable letter is hung on the board
HANG_SPAN = 2.4    # ... and the last one this much later (at most)

THEMES = {
    "dark": dict(
        frame0="#94202b", frame1="#560b13", edge="#2a0408", pin="#e7b960", pin2="#7a5420",
        panel0="#1f090c", panel1="#0c0305", ray="#2a0d11", ray2="#5a3214", deco_a=".55",
        face="#b8141f", face_hi="#de3a3a", face_lo="#8a0c16", face2="#5e0710", trim="#f0c46c", ret="#160204",
        off0="#b7a28a", off1="#4a362c", sock="#2e070b",
        halo=(255, 198, 120), halo_a=0.6, halo_r=4.6,
        glass=("#ffffff", "#fff6d2", "#ffcf6a", "#ea8f1f"),
        wash=(255, 150, 60), wash_a=0.26,
        board0="#fcf3dd", board1="#ecdcb4", board_off="#4f4a45", track="#b9ab8e", track_hi="#ffffff",
        bframe="#1d1a1b", letter="#141112", red="#c3101f",
        plaque="#120607", plaque_t="#f0c46c",
    ),
    "light": dict(
        frame0="#b51e2c", frame1="#7a0e19", edge="#4a060d", pin="#ecc06a", pin2="#8a5e22",
        panel0="#fdf4e1", panel1="#efdcb6", ray="#f8ebcf", ray2="#f0d9a6", deco_a=".9",
        face="#c8151f", face_hi="#e8433c", face_lo="#9a0d18", face2="#6e0912", trim="#d6a240", ret="#5a0910",
        off0="#e4d9c6", off1="#9d8c76", sock="#5a0a12",
        halo=(255, 176, 70), halo_a=0.5, halo_r=3.8,
        glass=("#ffffff", "#fff7dc", "#ffd785", "#f0a43e"),
        wash=(255, 170, 70), wash_a=0.0,
        board0="#ffffff", board1="#f5edda", board_off="#cdc6b9", track="#cfc3a9", track_hi="#ffffff",
        bframe="#2f2a2b", letter="#151213", red="#c3101f",
        plaque="#1a0b0d", plaque_t="#f0c46c",
    ),
}


def fmt(v, nd=1):
    s = f"{v:.{nd}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# ---- the name's letters -------------------------------------------------------------------------------------
def lay_line(g, text):
    """[(strokes, dots)] per visible letter, in font units with x from 0, plus the line's width."""
    letters = []
    x = 0.0
    for ch in text:
        if ch == " ":
            x += 12.0 + TRACK_U
            continue
        s, d, w = hershey.word(g, ch)
        if not s and not d:
            x += w + TRACK_U
            continue
        xs = [p[0] for st in s for p in st] + [p[0] for p in d]
        x0 = min(xs)
        st = [[((px - x0) * CONDENSE + x, py) for px, py in stroke] for stroke in s]
        dt = [((px - x0) * CONDENSE + x, py) for px, py in d]
        ink_w = (max(xs) - x0) * CONDENSE
        letters.append((st, dt))
        x += ink_w + SW_U + TRACK_U
    width = x - SW_U - TRACK_U if letters else 0.0
    return letters, width


def resample(stroke, step):
    """Points at an even pitch along a polyline, both ends included."""
    seg = [math.dist(a, b) for a, b in zip(stroke, stroke[1:])]
    total = sum(seg)
    if total < 1e-6:
        return [stroke[0]]
    closed = math.dist(stroke[0], stroke[-1]) < 0.5
    n = max(1, round(total / step))
    out = []
    for i in range(n if closed else n + 1):
        t = total * i / n
        acc = 0.0
        for k, L in enumerate(seg):
            if acc + L >= t - 1e-9 or k == len(seg) - 1:
                a, b = stroke[k], stroke[k + 1]
                u = 0.0 if L < 1e-9 else max(0.0, min(1.0, (t - acc) / L))
                out.append((a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u))
                break
            acc += L
    return out


def name_layout():
    g = hershey.load("futural")
    text = NAME.upper()
    one = [lay_line(g, text)]
    parts = NP.split_two(text)
    two = [lay_line(g, p) for p in parts] if len(parts) == 2 else None
    s_one = min(NAME_W / max(1.0, one[0][1]), CAP_MAX / CAP_U)
    s_two = min(NAME_W / max(1.0, max(w for _, w in two)), CAP_MAX / CAP_U) if two else 0
    lines, S = (one, s_one) if s_one >= 0.86 * s_two else (two, s_two)

    letters = []
    y = 0.0
    tops, bots = [], []
    for n, (ls, w) in enumerate(lines):
        all_y = [p[1] for st, dt in ls for s in st for p in s] + [p[1] for st, dt in ls for p in dt]
        top_u = min(all_y + [hershey.CAP_TOP])
        if n:
            y += (hershey.CAP_TOP - top_u) * S  # accents above the capitals push the line down
        ox = (W - w * S) / 2
        for st, dt in ls:
            letters.append(dict(
                line=n,
                strokes=[[(ox + px * S, y + (py - hershey.CAP_TOP) * S) for px, py in s] for s in st],
                dots=[(ox + px * S, y + (py - hershey.CAP_TOP) * S) for px, py in dt],
            ))
        tops.append(y + (top_u - hershey.CAP_TOP) * S)
        bots.append(y + CAP_U * S)
        y += (CAP_U + GAP_U) * S
    step = STEP_U * S
    for L in letters:
        bulbs = []
        for s in sorted(L["strokes"], key=lambda s: -sum(math.dist(a, b) for a, b in zip(s, s[1:]))):
            for p in resample(s, step):
                if all(math.dist(p, q) > 0.7 * step for q in bulbs):
                    bulbs.append(p)
        dots = list(L["dots"])
        if len(dots) == 2 and math.dist(*dots) < 1.05 * step:  # diaeresis: two bulbs, a pitch apart
            cx, cy = (dots[0][0] + dots[1][0]) / 2, (dots[0][1] + dots[1][1]) / 2
            dots = [(cx - 0.55 * step, cy), (cx + 0.55 * step, cy)]
        bulbs += dots
        L["bulbs"] = bulbs
    return dict(letters=letters, S=S, top=min(tops) - SW_U * S / 2, bottom=max(bots) + SW_U * S / 2,
                lines=len(lines))


# ---- the attraction board -------------------------------------------------------------------------------------
_glyphs = {}


def glyph(ch, size):
    """A changeable letter: (path data rounded to 0.1 px, advance)."""
    key = (ch, size)
    if key not in _glyphs:
        d, w, _, _ = text_path(BOARD, ch, size, variations={"wght": 760})
        _glyphs[key] = (re.sub(r"-?\d+\.\d+", lambda m: fmt(float(m.group()), 1), d), w)
    return _glyphs[key]


def board_words(text):
    """[[WORD, emphasised, glued]]: glued means no space after it (runs that meet mid-word, "Code*." → "CODE.")."""
    out = []
    joined = False
    for part, emph in NP.spans(text):
        for i, w in enumerate(part.split(" ")):
            if w:
                if i == 0 and out and joined:
                    out[-1][2] = True
                out.append([w.upper(), emph, False])
        joined = not part.endswith(" ")
    return out


def word_w(w, size, track):
    return sum(glyph(c, size)[1] for c in w) + track * (len(w) - 1)


def wrap_rows(words, size, track, max_w):
    space = size * 0.32
    rows, cur, cw = [], [], 0.0
    for w in words:
        ww = word_w(w[0], size, track)
        add = ww + (0 if not cur or cur[-1][2] else space + track)
        if cur and cw + add > max_w:
            rows.append(cur)
            cur, cw = [w], ww
        else:
            cur.append(w)
            cw += add
    if cur:
        rows.append(cur)
    return rows


def balanced(words, size, track, max_w):
    """As few rows as greedy wrapping needs, then as even as they can be (the narrowest width that keeps that count)."""
    rows = wrap_rows(words, size, track, max_w)
    lo = max(word_w(w[0], size, track) for w in words)
    hi = max_w
    for _ in range(24):
        mid = (lo + hi) / 2
        if len(wrap_rows(words, size, track, mid)) <= len(rows):
            hi = mid
        else:
            lo = mid
    return wrap_rows(words, size, track, hi + 0.01)


def board_rows(size):
    track = size * 0.07
    rows = []
    if ROLE:
        rows += balanced(board_words(ROLE), size, track, BOARD_W)
    if BEFORE:
        rows += balanced(board_words(BEFORE), size, track, BOARD_W)
    return rows, track


def board_layout():
    """Pick the letter size: as big as fits in at most 3 rows (4 for long texts, at the smallest sizes)."""
    for size in BOARD_SIZES:
        rows, track = board_rows(size)
        if len(rows) <= 3 or size <= 22 and len(rows) <= 4:
            return rows, size, track
    return rows, size, track


def row_items(row, size, track, y, rng, cx):
    """The changeable letters of one row: [(x, baseline, tilt, advance, d, emphasised)], centred on cx."""
    space = size * 0.32
    widths = [word_w(w[0], size, track) for w in row]
    total = sum(widths) + sum(0 if w[2] else space + track for w in row[:-1])
    x = cx - total / 2
    out = []
    for w in row:
        for ch in w[0]:
            d, adv = glyph(ch, size)
            if d:
                out.append((x, y + rng.uniform(-0.9, 0.9), rng.uniform(-1.6, 1.6), adv, d, w[1]))
            x += adv + track + rng.uniform(-0.5, 0.5)
        x += (0 if w[2] else space)
    return out


# ---- geometry of the whole marquee ---------------------------------------------------------------------------
def layout():
    nm = name_layout()
    rows, size, track = board_layout()
    cap = size * 0.8
    row_h = cap + 15.0
    panel_top = TOP + FB
    name_dy = panel_top + PAD_T - nm["top"]
    panel_bot = nm["bottom"] + name_dy + PAD_B
    if rows:
        board_top = panel_bot + MID
        board_bot = board_top + 2 * BPAD + len(rows) * row_h
        frame_bot = board_bot + FB
    else:
        board_top = board_bot = None
        frame_bot = panel_bot + FB
    return dict(nm=nm, rows=rows, size=size, track=track, cap=cap, row_h=row_h, panel_top=panel_top,
                name_dy=name_dy, panel_bot=panel_bot, board_top=board_top, board_bot=board_bot,
                frame_bot=frame_bot, H=frame_bot + 8.0)


def ring_points(x0, y0, x1, y1, r, pitch):
    """Points at an even pitch around a rounded rectangle (centre line of the bulb band), clockwise."""
    pts = []
    straight = [(x0 + r, y0, x1 - r, y0), (x1, y0 + r, x1, y1 - r), (x1 - r, y1, x0 + r, y1), (x0, y1 - r, x0, y0 + r)]
    corners = [(x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)]
    path = []
    for (ax, ay, bx, by), (cx, cy, a0) in zip(straight, corners):
        path.append(("l", ax, ay, bx, by))
        path.append(("a", cx, cy, a0))
    lens = [math.dist(p[1:3], p[3:5]) if p[0] == "l" else r * math.pi / 2 for p in path]
    total = sum(lens)
    n = max(3, round(total / pitch / 3) * 3)
    for i in range(n):
        t = total * i / n
        for p, L in zip(path, lens):
            if t <= L:
                u = t / L if L else 0
                if p[0] == "l":
                    pts.append((p[1] + (p[3] - p[1]) * u, p[2] + (p[4] - p[2]) * u))
                else:
                    a = math.radians(p[3] + 90 * u)
                    pts.append((p[1] + r * math.cos(a), p[2] + r * math.sin(a)))
                break
            t -= L
    return pts


def arc_points(cx, cy, rx, ry, pitch):
    """Points along the upper half of an ellipse, left to right, ends excluded."""
    m = 400
    pts = [(cx - rx * math.cos(math.pi * i / m), cy - ry * math.sin(math.pi * i / m)) for i in range(m + 1)]
    seg = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
    total = sum(seg)
    n = max(2, round(total / pitch))
    out, acc, k = [], 0.0, 0
    for i in range(1, n):
        t = total * i / n
        while acc + seg[k] < t:
            acc += seg[k]
            k += 1
        u = (t - acc) / seg[k]
        a, b = pts[k], pts[k + 1]
        out.append((a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u))
    return out


def frame_bulbs(G):
    """The chaser: the ring round the frame (minus what the crest covers), the crest's arc and the transom."""
    h = FB / 2
    ring = ring_points(FX0 + h, TOP + h, FX1 - h, G["frame_bot"] - h, FR - h + 4, FBULB)
    ring = [p for p in ring if not (abs(p[0] - W / 2) < CREST_RX + 4 and p[1] < TOP + FB)]
    crest = arc_points(W / 2, TOP + FB, CREST_RX - 13, CREST_RY - 13, FBULB * 0.92)
    return ring, crest


# ---- SVG -----------------------------------------------------------------------------------------------------
def rgba(c, a):
    return f"rgba({c[0]},{c[1]},{c[2]},{fmt(a, 3)})"


def defs(c, S):
    br = BR_U * S
    fr = 3.3
    g0, g1, g2, g3 = c["glass"]
    hr = c["halo_r"]
    ha = c["halo_a"]
    return f"""<defs>
<radialGradient id="gl" cx=".42" cy=".38" r=".62"><stop offset="0" stop-color="{g0}"/><stop offset=".38" stop-color="{g1}"/><stop offset=".74" stop-color="{g2}"/><stop offset="1" stop-color="{g3}"/></radialGradient>
<radialGradient id="go" cx=".38" cy=".34" r=".7"><stop offset="0" stop-color="{c['off0']}"/><stop offset="1" stop-color="{c['off1']}"/></radialGradient>
<radialGradient id="ha"><stop offset="0" stop-color="{rgba(c['halo'], ha)}"/><stop offset=".22" stop-color="{rgba(c['halo'], ha * .62)}"/><stop offset=".5" stop-color="{rgba(c['halo'], ha * .2)}"/><stop offset="1" stop-color="{rgba(c['halo'], 0)}"/></radialGradient>
<radialGradient id="wa"><stop offset="0" stop-color="{rgba(c['wash'], c['wash_a'])}"/><stop offset=".55" stop-color="{rgba(c['wash'], c['wash_a'] * .45)}"/><stop offset="1" stop-color="{rgba(c['wash'], 0)}"/></radialGradient>
<linearGradient id="fr" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c['frame0']}"/><stop offset="1" stop-color="{c['frame1']}"/></linearGradient>
<linearGradient id="pn" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c['panel0']}"/><stop offset="1" stop-color="{c['panel1']}"/></linearGradient>
<linearGradient id="bd" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c['board0']}"/><stop offset=".55" stop-color="{c['board0']}"/><stop offset="1" stop-color="{c['board1']}"/></linearGradient>
<linearGradient id="bv" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#5a4020" stop-opacity=".16"/><stop offset=".16" stop-color="#5a4020" stop-opacity="0"/><stop offset=".84" stop-color="#5a4020" stop-opacity="0"/><stop offset="1" stop-color="#5a4020" stop-opacity=".16"/></linearGradient>
<g id="no"><circle r="{fmt(br * 1.4, 2)}" fill="{c['sock']}"/><circle r="{fmt(br, 2)}" fill="url(#go)"/><circle cx="{fmt(-br * .34, 2)}" cy="{fmt(-br * .36, 2)}" r="{fmt(br * .26, 2)}" fill="#fff" fill-opacity=".55"/></g>
<circle id="nh" r="{fmt(br * hr, 2)}" fill="url(#ha)"/>
<g id="ng"><circle r="{fmt(br, 2)}" fill="url(#gl)"/><circle cx="{fmt(-br * .3, 2)}" cy="{fmt(-br * .34, 2)}" r="{fmt(br * .24, 2)}" fill="#fff"/></g>
<g id="fo"><circle r="{fmt(fr * 1.45, 2)}" fill="{c['sock']}"/><circle r="{fr}" fill="url(#go)"/><circle cx="-1.1" cy="-1.2" r=".85" fill="#fff" fill-opacity=".55"/></g>
<g id="fg"><circle r="{fmt(fr * hr * .9, 2)}" fill="url(#ha)"/><circle r="{fr}" fill="url(#gl)"/><circle cx="-1" cy="-1.1" r=".8" fill="#fff"/></g>
</defs>"""


def use(ref, p):
    return f'<use href="#{ref}" x="{fmt(p[0])}" y="{fmt(p[1])}"/>'


def stroke_d(strokes):
    return "".join("M" + "L".join(f"{fmt(x)} {fmt(y)}" for x, y in s) for s in strokes)


def star(cx, cy, r):
    pts = []
    for i in range(10):
        a = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.42
        pts.append(f"{fmt(cx + rr * math.cos(a), 2)} {fmt(cy + rr * math.sin(a), 2)}")
    return "M" + "L".join(pts) + "Z"


def run_keyframes(k):
    """Opacity of phase k of the name's running lights over one RUN loop: two bulbs on, one off, stepping along."""
    t0 = RUN_FROM * RUN
    n = int((RUN_TO - RUN_FROM) * RUN / RUN_STEP)
    fade = 0.05
    stops = [(0.0, 1)]
    for j in range(n):
        if j % 3 != k:
            continue
        a = t0 + j * RUN_STEP
        b = a + RUN_STEP
        stops += [(a, 1), (a + fade, .22), (b, .22), (b + fade, 1)]
    stops.append((RUN, 1))
    return "".join(f"{fmt(t / RUN * 100, 3)}%{{opacity:{v}}}" for t, v in stops)


def ellipse_half(cx, cy, rx, ry):
    return f"M{fmt(cx - rx)} {fmt(cy)}A{fmt(rx)} {fmt(ry)} 0 0 1 {fmt(cx + rx)} {fmt(cy)}Z"


def banner(theme, G):
    c = THEMES[theme]
    nm = G["nm"]
    S = nm["S"]
    H = G["H"]
    dy = G["name_dy"]
    sw = SW_U * S
    body = []
    fb = G["frame_bot"]

    # the frame
    body.append(f'<rect x="{FX0}" y="{TOP}" width="{fmt(FX1 - FX0)}" height="{fmt(fb - TOP)}" rx="{FR}" fill="url(#fr)" stroke="{c["edge"]}" stroke-width="1.5"/>')
    for inset in (3.2, FB - 3.2):
        body.append(f'<rect x="{fmt(FX0 + inset)}" y="{fmt(TOP + inset)}" width="{fmt(FX1 - FX0 - 2 * inset)}" '
                    f'height="{fmt(fb - TOP - 2 * inset)}" rx="{fmt(max(2, FR - inset))}" fill="none" stroke="{c["pin"]}" stroke-width="1.3"/>')

    # the crest: a fan with STARRING on it
    cx, base = W / 2, TOP + FB
    body.append(f'<path d="{ellipse_half(cx, base, CREST_RX, CREST_RY)}" fill="url(#fr)" stroke="{c["edge"]}" stroke-width="1.5"/>')
    body.append(f'<path d="{ellipse_half(cx, base, CREST_RX - 3.2, CREST_RY - 3.2)}" fill="none" stroke="{c["pin"]}" stroke-width="1.3"/>')
    irx, iry = CREST_RX - 25, CREST_RY - 25
    body.append(f'<path d="{ellipse_half(cx, base, irx, iry)}" fill="{c["plaque"]}" stroke="{c["pin"]}" stroke-width="1.3"/>')
    rays = []
    for i in range(1, 12):
        a = math.pi * i / 12
        rays.append(f"M{fmt(cx - irx * .34 * math.cos(a))} {fmt(base - iry * .34 * math.sin(a))}L{fmt(cx - irx * math.cos(a))} {fmt(base - iry * math.sin(a))}")
    body.append(f'<path d="{"".join(rays)}" stroke="{c["pin2"]}" stroke-width="1"/>')
    word = "STARRING"
    ts, tt = 17.0, 3.4
    tw = sum(glyph(ch, ts)[1] for ch in word) + tt * (len(word) - 1)
    x = cx - tw / 2
    parts = []
    for ch in word:
        d, adv = glyph(ch, ts)
        parts.append(f'<path transform="translate({fmt(x, 2)} 0)" d="{d}"/>')
        x += adv + tt
    body.append(f'<g fill="{c["plaque_t"]}" transform="translate(0 {fmt(base - 6)})">{"".join(parts)}</g>')
    body.append(f'<path fill="{c["plaque_t"]}" d="{star(cx - tw / 2 - 14, base - 12.5, 5)}{star(cx + tw / 2 + 14, base - 12.5, 5)}"/>')

    # name panel
    px0, px1 = FX0 + FB, FX1 - FB
    pt, pb = G["panel_top"], G["panel_bot"]
    body.append(f'<rect x="{fmt(px0)}" y="{fmt(pt)}" width="{fmt(px1 - px0)}" height="{fmt(pb - pt)}" fill="url(#pn)"/>')
    rcx, rcy = W / 2, pb + 30
    rays = []
    for i in range(-20, 21, 2):
        a0 = math.radians(-90 + i * 4.6 - 1.5)
        a1 = math.radians(-90 + i * 4.6 + 1.5)
        R = 900
        rays.append(f"M{fmt(rcx)} {fmt(rcy)}L{fmt(rcx + R * math.cos(a0))} {fmt(rcy + R * math.sin(a0))}L{fmt(rcx + R * math.cos(a1))} {fmt(rcy + R * math.sin(a1))}Z")
    body.append(f'<clipPath id="pc"><rect x="{fmt(px0)}" y="{fmt(pt)}" width="{fmt(px1 - px0)}" height="{fmt(pb - pt)}"/></clipPath>')
    body.append(f'<radialGradient id="rg" gradientUnits="userSpaceOnUse" cx="{fmt(rcx)}" cy="{fmt(rcy)}" r="{fmt(pb - pt + 120)}">'
                f'<stop offset="0" stop-color="{c["ray2"]}"/><stop offset=".55" stop-color="{c["ray"]}"/><stop offset="1" stop-color="{c["ray"]}" stop-opacity=".4"/></radialGradient>')
    body.append(f'<path clip-path="url(#pc)" fill="url(#rg)" d="{"".join(rays)}"/>')
    # a deco hairline inside the panel, with stepped corners
    i0, st = 7.0, 9.0
    x0, x1, y0, y1 = px0 + i0, px1 - i0, pt + i0, pb - i0
    deco = (f"M{fmt(x0 + st)} {fmt(y0)}H{fmt(x1 - st)}V{fmt(y0 + st)}H{fmt(x1)}V{fmt(y1 - st)}H{fmt(x1 - st)}V{fmt(y1)}"
            f"H{fmt(x0 + st)}V{fmt(y1 - st)}H{fmt(x0)}V{fmt(y0 + st)}H{fmt(x0 + st)}Z")
    body.append(f'<path d="{deco}" fill="none" stroke="{c["pin"]}" stroke-opacity="{c["deco_a"]}" stroke-width="1"/>')

    letters = nm["letters"]
    # warm light the bulbs throw on the panel, one pool per line of the name
    lines = {}
    for L in letters:
        ys = [y for s in L["strokes"] for _, y in s]
        xs = [x for s in L["strokes"] for x, _ in s]
        key = round(min(ys))
        b = lines.setdefault(key, [1e9, -1e9, 1e9, -1e9])
        b[0], b[1], b[2], b[3] = min(b[0], min(xs)), max(b[1], max(xs)), min(b[2], min(ys)), max(b[3], max(ys))
    pools = "".join(f'<ellipse cx="{fmt((b[0] + b[1]) / 2)}" cy="{fmt((b[2] + b[3]) / 2 + dy)}" rx="{fmt((b[1] - b[0]) / 2 + 70)}" ry="{fmt((b[3] - b[2]) / 2 + 40)}" fill="url(#wa)"/>' for b in lines.values())
    if c["wash_a"] > 0:
        body.append(f'<g class="fl"><g class="wash">{pools}</g></g>')
    body.append(f'<path d="M{fmt(px0)} {fmt(pb - 1)}H{fmt(px1)}" stroke="{c["pin"]}" stroke-width="2"/>')

    # channel letters
    allp = "".join(stroke_d([[(x, y + dy) for x, y in s] for s in L["strokes"]]) for L in letters)
    faces, grads = [], []
    for n in sorted({L["line"] for L in letters}):
        ls = [L for L in letters if L["line"] == n]
        ys = [y + dy for L in ls for s in L["strokes"] for _, y in s]
        y0, y1 = min(ys) - sw / 2, max(ys) + sw / 2
        grads.append(f'<linearGradient id="lf{n}" gradientUnits="userSpaceOnUse" x1="0" y1="{fmt(y0)}" x2="0" y2="{fmt(y1)}">'
                     f'<stop offset="0" stop-color="{c["face_hi"]}"/><stop offset=".45" stop-color="{c["face"]}"/><stop offset="1" stop-color="{c["face_lo"]}"/></linearGradient>')
        d = "".join(stroke_d([[(x, y + dy) for x, y in s] for s in L["strokes"]]) for L in ls)
        faces.append(f'<path transform="translate(0 {fmt(-sw * .07)})" stroke="url(#lf{n})" stroke-width="{fmt(sw * .84)}" d="{d}"/>')
    body.append(f'<defs>{"".join(grads)}</defs><g fill="none" stroke-linecap="round" stroke-linejoin="round">'
                f'<path transform="translate({fmt(sw * .1)} {fmt(sw * .2)})" stroke="{c["ret"]}" stroke-opacity=".85" stroke-width="{fmt(sw + 4)}" d="{allp}"/>'
                f'<path stroke="{c["trim"]}" stroke-width="{fmt(sw + 3.4)}" d="{allp}"/>'
                f'<path stroke="{c["face2"]}" stroke-width="{fmt(sw)}" d="{allp}"/>'
                f'{"".join(faces)}</g>')
    # bulbs: unlit glass in every socket, then the lit bulbs, per letter, in three phases for the running lights
    body.append("<g>" + "".join(use("no", (x, y + dy)) for L in letters for x, y in L["bulbs"]) + "</g>")
    lit = []
    # one tired bulb flickers now and then: in the last letter but two, about a third of the way along it
    tired = (max(0, len(letters) - 3), None)
    for i, L in enumerate(letters):
        pts = [(x, y + dy) for x, y in L["bulbs"]]
        ph = []
        for k in range(3):
            q = [(j, p) for j, p in enumerate(pts) if j % 3 == k]
            if i == tired[0] and tired[1] is None and len(pts) > 4:
                j0 = len(pts) // 3 + (k - len(pts) // 3) % 3
                if j0 < len(pts):
                    tired = (i, pts[j0])
                    q = [(j, p) for j, p in q if j != j0]
            q = [p for _, p in q]
            if q:
                ph.append(f'<g class="p{k}">' + "".join(use("nh", p) for p in q) + "".join(use("ng", p) for p in q) + "</g>")
        if i == tired[0] and tired[1] is not None:
            ph.append(f'<g class="fk">{use("nh", tired[1])}{use("ng", tired[1])}</g>')
        lit.append(f'<g class="L" style="animation-delay:{fmt(T0 + i * DT, 2)}s">{"".join(ph)}</g>')
    body.append(f'<g class="fl">{"".join(lit)}</g>')

    # attraction board
    if G["rows"]:
        bx0, bx1 = FX0 + FB, FX1 - FB
        bt, bb = G["board_top"], G["board_bot"]
        body.append(f'<path d="M{fmt(px0)} {fmt(bt - 3)}H{fmt(px1)}" stroke="{c["pin"]}" stroke-width="1.3"/>')
        body.append(f'<rect x="{fmt(bx0)}" y="{fmt(bt)}" width="{fmt(bx1 - bx0)}" height="{fmt(bb - bt)}" fill="{c["board_off"]}"/>')
        body.append(f'<g class="tube"><rect x="{fmt(bx0)}" y="{fmt(bt)}" width="{fmt(bx1 - bx0)}" height="{fmt(bb - bt)}" fill="url(#bd)"/>'
                    f'<rect x="{fmt(bx0)}" y="{fmt(bt)}" width="{fmt(bx1 - bx0)}" height="{fmt(bb - bt)}" fill="url(#bv)"/></g>')
        rng = random.Random(zlib.crc32((NAME + ROLE + BEFORE).encode()))
        tracks, hi, items = [], [], []
        n = len(G["rows"])
        for k in range(n + 1):
            ty = bt + BPAD + k * G["row_h"]
            tracks.append(f"M{fmt(bx0)} {fmt(ty)}H{fmt(bx1)}")
            hi.append(f"M{fmt(bx0)} {fmt(ty + 1.6)}H{fmt(bx1)}")
        for k, row in enumerate(G["rows"]):
            ty = bt + BPAD + k * G["row_h"]
            items += row_items(row, G["size"], G["track"], ty + (G["row_h"] + G["cap"]) / 2, rng, W / 2)
        body.append(f'<path d="{"".join(tracks)}" stroke="{c["track"]}" stroke-width="2.2"/>')
        body.append(f'<path d="{"".join(hi)}" stroke="{c["track_hi"]}" stroke-opacity=".7" stroke-width="1"/>')
        step = min(0.034, HANG_SPAN / max(1, len(items)))
        hung = []
        loose = int(len(items) * .38)  # one letter hangs loose and sways now and then
        for j, (x, y, rot, adv, d, emph) in enumerate(items):
            cls = "h" + (" h2" if rng.random() < .5 else "") + (" r" if emph else "")
            p = f'<path class="{cls}" style="animation-delay:{fmt(HANG_AT + j * step, 2)}s" d="{d}"/>'
            if j == loose:
                p = f'<g class="sway">{p}</g>'
            hung.append(f'<g transform="translate({fmt(x)} {fmt(y)}) rotate({fmt(rot)} {fmt(adv / 2)} {fmt(-G["size"] * .4)})">{p}</g>')
        body.append(f'<g fill="{c["letter"]}">{"".join(hung)}</g>')
        body.append(f'<rect x="{fmt(bx0 + 1.5)}" y="{fmt(bt + 1.5)}" width="{fmt(bx1 - bx0 - 3)}" height="{fmt(bb - bt - 3)}" fill="none" stroke="{c["bframe"]}" stroke-width="3"/>')

    # the chaser
    ring, crest = frame_bulbs(G)
    seq = ring + crest
    body.append("<g>" + "".join(use("fo", p) for p in seq) + "</g>")
    phases = [[], [], []]
    dead = len(ring) * 2 // 3 + 1  # one bulb in the ring is dead, low on the right
    for lst in (ring, crest):
        for i, p in enumerate(lst):
            if lst is ring and i == dead:
                continue
            phases[i % 3].append(p)
    for k in range(3):
        body.append(f'<g class="ch" style="animation-delay:{fmt(-k * CHASE / 3, 2)}s">' + "".join(use("fg", p) for p in phases[k]) + "</g>")

    flash_at = T0 + (len(letters) - 1) * DT + 0.75
    lit_end = T0 + (len(letters) - 1) * DT + 0.5
    css = f"""
.L{{animation:lit .5s ease-out both}}
@keyframes lit{{0%{{opacity:0}}25%{{opacity:1}}45%{{opacity:.2}}65%{{opacity:1}}to{{opacity:1}}}}
.wash{{animation:wash {fmt(lit_end - T0, 2)}s {T0}s ease-in both}}
@keyframes wash{{0%{{opacity:0}}to{{opacity:1}}}}
.fl{{animation:flash 1.1s {fmt(flash_at, 2)}s linear both}}
@keyframes flash{{0%,40%,80%,to{{opacity:1}}12%,52%{{opacity:.06}}}}
.p0,.p1,.p2{{animation:{fmt(RUN)}s linear {fmt(-RUN_DELAY, 2)}s infinite}}
.p0{{animation-name:r0}}.p1{{animation-name:r1}}.p2{{animation-name:r2}}
@keyframes r0{{{run_keyframes(0)}}}
@keyframes r1{{{run_keyframes(1)}}}
@keyframes r2{{{run_keyframes(2)}}}
.fk{{animation:fk 7.3s linear 4.6s infinite}}
@keyframes fk{{0%,61%,63.5%,66%,100%{{opacity:1}}62%,64.5%{{opacity:.1}}65%{{opacity:.6}}67%,71%{{opacity:.35}}72%{{opacity:1}}}}
.ch{{animation:chase {CHASE}s linear infinite}}
@keyframes chase{{0%,60%{{opacity:1}}68%,92%{{opacity:.05}}to{{opacity:1}}}}
.tube{{animation:tube 1.6s .25s linear both}}
@keyframes tube{{0%{{opacity:0}}10%{{opacity:.85}}16%{{opacity:.1}}30%{{opacity:.1}}36%{{opacity:1}}44%{{opacity:.35}}52%,to{{opacity:1}}}}
.r{{fill:{c['red']}}}
.h{{transform-box:fill-box;transform-origin:50% 0;animation:hang .7s ease-out both}}
.h2{{animation-name:hang2}}
.sway{{transform-box:fill-box;transform-origin:50% 0;animation:sway 9s ease-in-out 5s infinite}}
@keyframes sway{{0%,70%,to{{transform:none}}73%{{transform:rotate(9deg)}}78%{{transform:rotate(-6deg)}}83%{{transform:rotate(3.5deg)}}88%{{transform:rotate(-1.8deg)}}93%{{transform:rotate(.7deg)}}}}
@keyframes hang{{0%{{opacity:0;transform:translateY(-12px) rotate(16deg)}}18%{{opacity:1}}36%{{transform:rotate(-7deg)}}58%{{transform:rotate(3deg)}}80%{{transform:rotate(-1deg)}}to{{transform:none}}}}
@keyframes hang2{{0%{{opacity:0;transform:translateY(-12px) rotate(-16deg)}}18%{{opacity:1}}36%{{transform:rotate(7deg)}}58%{{transform:rotate(-3deg)}}80%{{transform:rotate(1deg)}}to{{transform:none}}}}
@media (prefers-reduced-motion:reduce){{.L,.wash,.fl,.p0,.p1,.p2,.fk,.ch,.tube,.h,.sway{{animation:none!important}}}}
"""
    label = NP.esc(NP.plain(f"{NAME} — {ROLE}" if ROLE else NAME))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {fmt(H)}" width="100%" '
            f'role="img" aria-label="{label}"><title>{label}</title><style>{css}</style>{defs(c, S)}{"".join(body)}</svg>')


def link_svg(theme, label):
    c = THEMES[theme]
    size = 17
    text = label.upper()
    x = 0.0
    parts, shapes = [], {}
    for ch in text:
        d, adv = glyph(ch, size)
        if d:
            gid = shapes.setdefault(ch, f"c{len(shapes)}")
            parts.append(f'<use href="#{gid}" x="{fmt(x)}"/>')
        x += adv + 1.1
    tw = x - 1.1
    letters = "".join(f'<path id="{gid}" d="{glyph(ch, size)[0]}"/>' for ch, gid in shapes.items())
    pad = 22
    w = math.ceil(tw + 2 * pad)
    h = 40
    bulbs = []
    for bx in (7.5, w - 7.5):
        for by in (9.0, 20.0, 31.0):
            bulbs.append((bx, by))
    b = "".join(f'<circle cx="{fmt(x_)}" cy="{fmt(y_)}" r="5.6" fill="url(#h)"/><circle cx="{fmt(x_)}" cy="{fmt(y_)}" r="2.3" fill="url(#g)"/>' for x_, y_ in bulbs)
    g0, g1, g2, g3 = c["glass"]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{NP.esc(label)}">'
            f'<defs><linearGradient id="f" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["frame0"]}"/><stop offset="1" stop-color="{c["frame1"]}"/></linearGradient>'
            f'<radialGradient id="g" cx=".42" cy=".38" r=".62"><stop offset="0" stop-color="{g0}"/><stop offset=".4" stop-color="{g1}"/><stop offset="1" stop-color="{g3}"/></radialGradient>'
            f'<radialGradient id="h"><stop offset="0" stop-color="{rgba(c["halo"], c["halo_a"])}"/><stop offset="1" stop-color="{rgba(c["halo"], 0)}"/></radialGradient>{letters}</defs>'
            f'<rect x=".5" y=".5" width="{w - 1}" height="{h - 1}" rx="6" fill="url(#f)" stroke="{c["pin2"]}"/>'
            f'<rect x="15" y="5" width="{w - 30}" height="{h - 10}" rx="1.5" fill="{c["board0"]}" stroke="{c["bframe"]}" stroke-width="1.5"/>'
            f'{b}<g fill="{c["letter"]}" transform="translate({fmt((w - tw) / 2, 2)} {fmt(h / 2 + size * .4, 2)})">{"".join(parts)}</g></svg>')


def main():
    G = layout()
    for theme in ("dark", "light"):
        NP.write(theme, banner(theme, G))
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"]))
    nb = sum(len(L["bulbs"]) for L in G["nm"]["letters"])
    print(f"{NAME}: {G['nm']['lines']} line(s), {len(G['nm']['letters'])} letters, {nb} bulbs, scale {G['nm']['S']:.2f}, "
          f"{len(G['rows'])} board rows at {G['size']}px, height {G['H']:.0f}")


if __name__ == "__main__":
    main()
