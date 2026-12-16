#!/usr/bin/env python3
"""Chalk Talk: the name written in chalk on a slate blackboard, stroke by stroke, then wiped for the next lecture.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs chalk-talk

The name is set in Hershey's single-stroke script, the role and the "before" line in Hershey's simplex roman
(the emphasis in yellow chalk, underlined), the website signed in pink script where a short line leaves room,
each letter nudged a little so it reads as handwriting. The chalk is rendered once with numpy: a round-ended
tip with an uneven face is dragged along every stroke over the slate's tooth, so the strokes come out grainy,
streaked and broken at the edges, with loose dust around them (a few WebP images). In the SVG, every stroke
has a matching vector path in a mask whose dash grows with CSS keyframes, so the chalk appears exactly where a
floating stick of chalk (vector, moved by the same keyframes' clock) is writing. At the end a felt eraser
wipes the board in a zigzag (one more dash-animated mask) and leaves a soft smear that fades as the next
lecture starts. Needs numpy, scipy and Pillow.
"""
import base64
import io
import math
import os
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chalk as C
import hershey
import nameplate as NP

CFG = NP.config()
NAME = CFG["name"]

# ---- geometry (banner px) ------------------------------------------------------------------------------
W = 846
FR = 14           # oak frame width
INSET = 4         # the frame stands this far in from the ledge's ends
LEDGE = 24        # chalk ledge under the board
FOOT = 8          # empty space under the ledge (the README's gap to the buttons is a little short without it)
PAD_X = 40        # board edge to the writing
PAD_TOP = 22      # board edge to the top of the name's capitals
PAD_BOT = 26      # last line's descenders to the ledge
NAME_CAP = 72     # tallest the name's capitals get (px)
NAME_MIN = 52     # below this cap height a long name goes on two lines
ROLE_CAP = 25     # role capitals
ROLE_W = 3.9      # chalk width of the role (px)
ROLE_TRACK = -0.05  # print letters a little tighter than Hershey's spacing (per cap height)
BEFORE_CAP = 18.5
BEFORE_W = 3.2
WEB_CAP = 30
R = 2.0           # chalk raster px per banner px
RB = 2.0          # board raster px per banner px
RS = 0.5          # smear raster px per banner px

# ---- timing (s) ---------------------------------------------------------------------------------------
T = 24.0
START = 0.55      # the chalk leaves the ledge
HOLD = 6.5        # the finished board stays this long
ERASE = 2.6       # one zigzag of the eraser
SPEED = {"name": 760.0, "under": 1500.0, "role": 940.0, "before": 1050.0, "web": 700.0, "emph": 820.0, "eunder": 1000.0}

THEMES = {
    "dark": dict(page="#0d1117", slate=(30, 34, 33), slate_hi=(52, 57, 55), wood=(120, 78, 44), wood_hi=(160, 110, 66),
                 wood_lo=(78, 48, 26), chalk=(241, 239, 230), yellow=(244, 212, 104), pink=(240, 160, 170),
                 smear=0.9, ghost=0.06, label="#e9e6dc", tile="#202524", rim="#7a4f2c"),
    "light": dict(page="#ffffff", slate=(44, 74, 60), slate_hi=(60, 92, 76), wood=(196, 150, 96), wood_hi=(226, 186, 130),
                  wood_lo=(150, 106, 60), chalk=(243, 242, 234), yellow=(246, 216, 110), pink=(244, 170, 178),
                  smear=1.0, ghost=0.05, label="#f2f0e6", tile="#2d4a3c", rim="#c4955c"),
}
INK = {"white": "chalk", "yellow": "yellow", "pink": "pink"}
PIECES = [(0.105, 44, "white", 1), (0.19, 31, "yellow", 2), (0.232, 15, "white", 3), (0.565, 24, "pink", 4)]


def fmt(v, nd=2):
    s = f"{v:.{nd}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# ---- text as chalk strokes -----------------------------------------------------------------------------
SCRIPT = hershey.load("scripts")
PRINT = hershey.load("futural")
SLANT = {id(SCRIPT): 0.25, id(PRINT): 0.0}


def chaikin(pts, n=2):
    p = np.asarray(pts, dtype=np.float64)
    for _ in range(n):
        if len(p) < 3:
            break
        q = p[:-1] * 0.75 + p[1:] * 0.25
        r = p[:-1] * 0.25 + p[1:] * 0.75
        mid = np.empty((2 * len(q), 2))
        mid[0::2], mid[1::2] = q, r
        p = np.vstack([p[:1], mid[1:-1], p[-1:]])
    return p


def advance(g, text, cap, track=0.0):
    return sum(hershey.word(g, ch, slant=SLANT[id(g)])[2] for ch in text) * cap / 21.0 + track * max(0, len(text) - 1)


def set_line(g, text, cap, rs, jit=1.0, track=0.0):
    """One line of handwriting: [{ch, strokes, dots, word}] in px, baseline at y = 0, pen starting at x = 0.

    Each letter is turned, scaled and lifted a little at random, the way a hand never repeats itself."""
    k = cap / 21.0
    shear = 0.07 if g is PRINT else 0.0  # print leans a little, as handwriting does
    x, word, out = 0.0, 0, []
    for ch in text:
        s, d, w = hershey.word(g, ch, slant=SLANT[id(g)])
        (base_ch, marks), = NP.accents(ch)
        if g is PRINT and marks and base_ch.islower():
            # Hershey's accents sit on the script's x-height; the roman's is taller, so lift them clear of it.
            nb = len(hershey.word(g, base_ch)[0])
            s = s[:nb] + [[(px, py - 4.5) for px, py in st_] for st_ in s[nb:]]
            d = [(px, py - 4.5) for px, py in d]
        if ch == " ":
            word += 1
        elif s or d:
            cx, cy = x + w * k / 2, -cap * 0.45
            th = math.radians(rs.normal(0, 1.6 * jit))
            sc = 1 + rs.normal(0, 0.03 * jit)
            dy = rs.normal(0, 0.03 * jit) * cap
            ct, st = math.cos(th), math.sin(th)

            def tf(p, x=x, cx=cx, cy=cy, ct=ct, st=st, sc=sc, dy=dy):
                px, py = x + p[0] * k - cx - shear * (p[1] - 9) * k, (p[1] - 9) * k - cy
                return (cx + sc * (px * ct - py * st), cy + dy + sc * (px * st + py * ct))
            out.append(dict(ch=ch, word=word, strokes=[chaikin([tf(p) for p in st_]) for st_ in s],
                            dots=[tf(p) for p in d]))
        x += w * k + track + (rs.normal(0, 0.012 * cap * jit) if ch != " " else 0)
    return out, x


def place(chars, x0, y0, angle_deg):
    a = math.radians(angle_deg)
    ca, sa = math.cos(a), math.sin(a)
    m = lambda p: np.stack([x0 + p[..., 0] * ca - p[..., 1] * sa, y0 + p[..., 0] * sa + p[..., 1] * ca], -1)
    for c in chars:
        c["strokes"] = [m(np.asarray(s)) for s in c["strokes"]]
        c["dots"] = [tuple(m(np.asarray(d))) for d in c["dots"]]
    return chars


def ink_box(chars):
    xs = [p[0] for c in chars for s in c["strokes"] for p in s] + [d[0] for c in chars for d in c["dots"]]
    ys = [p[1] for c in chars for s in c["strokes"] for p in s] + [d[1] for c in chars for d in c["dots"]]
    return (min(xs), min(ys), max(xs), max(ys)) if xs else (0, 0, 0, 0)


def wobble(pts, amp, rs):
    """A slow sideways tremor along a stroke (px)."""
    p, s = C.resample(pts, 1.0)
    if len(p) < 3 or amp <= 0:
        return p
    t = np.gradient(p, axis=0)
    n = np.stack([-t[:, 1], t[:, 0]], 1)
    n /= np.maximum(1e-9, np.hypot(n[:, 0], n[:, 1]))[:, None]
    ph = rs.random(2) * 6.28
    off = amp * (0.6 * np.sin(s / 23.0 + ph[0]) + 0.4 * np.sin(s / 9.0 + ph[1]))
    return p + n * off[:, None]


def rdp(p, eps):
    p = np.asarray(p)
    if len(p) < 3:
        return p
    a, b = p[0], p[-1]
    ab = b - a
    L = math.hypot(*ab)
    if L < 1e-9:
        d = np.hypot(*(p - a).T)
    else:
        d = np.abs(ab[0] * (p[:, 1] - a[1]) - ab[1] * (p[:, 0] - a[0])) / L
    i = int(np.argmax(d))
    if d[i] > eps:
        return np.vstack([rdp(p[:i + 1], eps)[:-1], rdp(p[i:], eps)])
    return np.vstack([a, b])


def plength(p):
    return float(np.hypot(*np.diff(p, axis=0).T).sum()) if len(p) > 1 else 0.0


def split_words(runs):
    """[(text, emph)] runs -> [(word, emph, space_before)]."""
    words, pending = [], False
    for text, emph in runs:
        for i, w in enumerate(text.split(" ")):
            if i > 0:
                pending = True
            if w:
                words.append((w, emph, pending and bool(words)))
                pending = False
    return words


def wrap_runs(runs, g, cap, max_w, track=0.0):
    """Greedy word wrap of [(text, emph)] runs. Returns [[(word, emph, space_before)]] lines."""
    words = split_words(runs)
    lines, cur, cur_w = [], [], 0.0
    sp = advance(g, " ", cap, track)
    for w, e, s in words:
        ww = advance(g, w, cap, track)
        add = (sp if (s and cur) else 0) + ww
        if cur and cur_w + add > max_w:
            lines.append(cur)
            cur, cur_w = [(w, e, False)], ww
        else:
            cur.append((w, e, s and bool(cur)))
            cur_w += add
    return lines + ([cur] if cur else [])


class Board:
    """Everything written on the board, in writing order: marks = strokes and dots with their look."""

    def __init__(self):
        self.marks = []

    def add_chars(self, chars, group, width, ink="white", pressure=0.92, rs=None, amp=0.0, layer=0):
        """Strokes of each letter in order; the dots of a word once the word is written (as a hand does)."""
        pend, word = [], None
        for c in chars:
            if word is not None and c["word"] != word:
                self.marks += pend
                pend = []
            word = c["word"]
            for s in c["strokes"]:
                pts = wobble(s, amp, rs)
                if len(pts) >= 2:
                    self.marks.append(dict(kind="stroke", pts=pts, width=width, ink=ink, p=pressure, group=group,
                                           layer=layer, seed=int(rs.integers(1 << 30)), ch=c["ch"]))
            for d in c["dots"]:
                pend.append(dict(kind="dot", pts=np.array([d]), width=width * 1.2, ink=ink, p=1.0, group=group,
                                 layer=layer, seed=int(rs.integers(1 << 30)), ch=c["ch"]))
        self.marks += pend

    def add_stroke(self, pts, group, width, ink="white", pressure=0.9, rs=None, layer=0):
        self.marks.append(dict(kind="stroke", pts=np.asarray(pts), width=width, ink=ink, p=pressure, group=group,
                               layer=layer, seed=int(rs.integers(1 << 30)), ch=""))


def swoosh(x0, x1, y, rs, rise=-5.0, sag=3.5):
    """A quick hand-drawn underline: a shallow arc that rises to the right and flicks at its end."""
    n = 60
    t = np.linspace(0, 1, n)
    xs = x0 + (x1 - x0) * t
    ys = y + rise * t + sag * np.sin(np.pi * t) * 0.6 - 2.2 * np.clip((t - 0.9) / 0.1, 0, 1) ** 2
    return np.stack([xs, ys], 1)


def write_words(b, words, g, cap, x0, base, angle, rs, group_of, ink_of, width, pressure, amp, track):
    """Lay out [(word, emph, space_before)] from x0 on one baseline and add them to the board, word by word.
    Returns the letters (for ink boxes) and [(emph, letters)] runs of one colour."""
    xpen, chars_all = 0.0, []
    for n, (w, e, sp) in enumerate(words):
        if sp:
            xpen += advance(g, " ", cap, track)
        chars, adv = set_line(g, w, cap, rs, jit=1.0, track=track)
        for c in chars:
            c["emph"], c["word"] = e, n
            c["strokes"] = [np.asarray(s) + [xpen, 0] for s in c["strokes"]]
            c["dots"] = [(d[0] + xpen, d[1]) for d in c["dots"]]
        chars_all += chars
        xpen += adv
    place(chars_all, x0, base, angle)
    runs = []
    for c in chars_all:
        if not runs or runs[-1][0] != c["emph"]:
            runs.append((c["emph"], []))
        runs[-1][1].append(c)
    for e, cs in runs:
        b.add_chars(cs, group_of(e), width, ink=ink_of(e), pressure=pressure, rs=rs, amp=amp)
        if e:
            bx = ink_box(cs)
            span = bx[2] - bx[0]
            ue = swoosh(bx[0] - 2, bx[2] + 3, bx[3] + 0.26 * cap, rs, rise=-0.008 * span, sag=1.4)
            b.add_stroke(wobble(ue, 0.35, rs), "eunder", width * 0.9, ink="yellow", pressure=0.9, rs=rs, layer=1)
    return chars_all, runs


def wrap_balanced(runs, g, cap, max_w, track):
    """Word wrap in as few lines as greedy needs, but with even lines, preferring breaks after a comma."""
    greedy = wrap_runs(runs, g, cap, max_w, track)
    words = split_words(runs)
    n, k = len(words), len(greedy)
    if k <= 1 or n > 60:
        return greedy
    sp = advance(g, " ", cap, track)
    wl = [advance(g, w[0], cap, track) for w in words]

    def width(i, j):
        return sum(wl[i:j]) + sp * (j - i - 1)

    from functools import lru_cache

    @lru_cache(None)
    def best(i, lines_left):
        if lines_left == 1:
            w = width(i, n)
            return (0.0, (n,)) if w <= max_w else (1e9, (n,))
        out = (1e9, ())
        for j in range(i + 1, n - lines_left + 2):
            w = width(i, j)
            if w > max_w:
                break
            cost = ((max_w - w) / max_w) ** 2 - (0.5 if words[j - 1][0][-1:] in ",;:" else 0)
            if j < n and words[j - 1][1] and words[j][1]:
                cost += 0.4  # don't split an emphasised phrase
            sub = best(j, lines_left - 1)
            if cost + sub[0] < out[0]:
                out = (cost + sub[0], (j,) + sub[1])
        return out
    _, cuts = best(0, k)
    if not cuts:
        return greedy
    lines, i = [], 0
    for j in cuts:
        lines.append([(w, e, s if m else False) for m, (w, e, s) in enumerate(words[i:j])])
        i = j
    return lines


def layout():
    """Writes everything on the board. Returns (board, H)."""
    rs = np.random.default_rng(sum(map(ord, NAME)) * 7919 + 13)
    b = Board()
    inner_w = W - 2 * FR - 2 * PAD_X
    x_left = FR + PAD_X
    y = FR + PAD_TOP

    # The name: one line if it can be big enough, else two.
    cap = min(NAME_CAP, inner_w * 0.97 / (advance(SCRIPT, NAME, 21.0) / 21.0))
    lines = [NAME]
    if cap < NAME_MIN and len(NAME.split()) > 1:
        lines = NP.split_two(NAME)
        cap = min(NAME_CAP * 0.8, min(inner_w * 0.9 / (advance(SCRIPT, ln, 21.0) / 21.0) for ln in lines))
    name_w = cap * 0.105
    boxes = []
    for n, ln in enumerate(lines):
        chars, adv = set_line(SCRIPT, ln, cap, rs, jit=0.9)
        base = y + cap
        place(chars, 0, base, -0.7)
        box = ink_box(chars)
        # The ink starts at the margin (the script's swashes overhang its pen position); a second line is indented.
        sx = x_left - box[0] + (cap * 0.6 if n else 0)
        for c in chars:
            c["strokes"] = [s + [sx, 0] for s in c["strokes"]]
            c["dots"] = [(d[0] + sx, d[1]) for d in c["dots"]]
        b.add_chars(chars, "name", name_w, rs=rs, amp=0.35, layer=0)
        boxes.append(ink_box(chars))
        y = base + (cap * 0.32 if n + 1 < len(lines) else 0)
    nx0 = min(bx[0] for bx in boxes)
    nx1 = max(bx[2] for bx in boxes)
    # Underline under the (last) name line, crossing any descenders on the way.
    uy = y + cap * 0.30
    u = swoosh(nx0 - 4, nx0 + (nx1 - nx0) * 0.97, uy, rs, rise=-(nx1 - nx0) * 0.011)
    b.add_stroke(wobble(u, 0.5, rs), "under", name_w * 0.78, pressure=0.88, rs=rs, layer=1)
    y = uy + 10

    # The role, in neat print; the emphasis in yellow chalk, underlined.
    rows = []
    if CFG["role"]:
        # A long role is written smaller, so it takes three lines at most.
        for rc in (ROLE_CAP, ROLE_CAP * 0.9, ROLE_CAP * 0.82):
            rl = wrap_balanced(NP.spans(CFG["role"]), PRINT, rc, inner_w * 0.96, ROLE_TRACK * rc)
            if len(rl) <= 3:
                break
        rw = ROLE_W * (0.6 + 0.4 * rc / ROLE_CAP)
        for n, line in enumerate(rl):
            base = y + rc * (1.62 if n == 0 else 1.92)
            cs, _ = write_words(b, line, PRINT, rc, x_left + rs.normal(0, 1.2), base, -0.45 + rs.normal(0, 0.15), rs,
                                lambda e: "emph" if e else "role", lambda e: "yellow" if e else "white",
                                rw, 0.95, 0.25, ROLE_TRACK * rc)
            rows.append((base, ink_box(cs)))
            y = base
        y += rc * 0.30

    if CFG["before"]:
        bl = wrap_balanced([(NP.plain(CFG["before"]), False)], PRINT, BEFORE_CAP, inner_w * 0.96, ROLE_TRACK * BEFORE_CAP)
        for n, line in enumerate(bl):
            base = y + BEFORE_CAP * (1.95 if n == 0 else 1.8)
            cs, _ = write_words(b, line, PRINT, BEFORE_CAP, x_left + 2 + rs.normal(0, 1), base, -0.4 + rs.normal(0, 0.15), rs,
                                lambda e: "before", lambda e: "white", BEFORE_W, 0.9, 0.2, ROLE_TRACK * BEFORE_CAP)
            rows.append((base - 4, ink_box(cs)))
            y = base

    # The website, signed in pink script at the right end of a short line (if one leaves room for it).
    if CFG["website"]:
        cap_w = WEB_CAP
        right = W - INSET - FR - 30
        for base, box in sorted(rows, key=lambda r: -r[0]):
            chars, adv = set_line(SCRIPT, CFG["website"], cap_w, rs, jit=0.9)
            place(chars, 0, base, -2.0)
            wb = ink_box(chars)
            dx = right - wb[2]
            if wb[0] + dx > box[2] + 56 and wb[0] + dx > x_left + inner_w * 0.45:
                for c in chars:
                    c["strokes"] = [s_ + [dx, 0] for s_ in c["strokes"]]
                    c["dots"] = [(d[0] + dx, d[1]) for d in c["dots"]]
                b.add_chars(chars, "web", cap_w * 0.118, ink="pink", pressure=0.9, rs=rs, amp=0.25, layer=1)
                wb = ink_box(chars)
                u = swoosh(wb[0] + 4, wb[2] + 2, base + cap_w * 0.36, rs, rise=-(wb[2] - wb[0]) * 0.03, sag=1.2)
                b.add_stroke(wobble(u, 0.3, rs), "eunder", cap_w * 0.095, ink="pink", pressure=0.85, rs=rs, layer=0)
                break

    ink_bot = max(p[1] for m in b.marks for p in m["pts"])
    H = int(math.ceil(ink_bot + PAD_BOT + LEDGE + FOOT))
    return b, H


# ---- timeline -----------------------------------------------------------------------------------------
def bezier_ease(x, x1=0.3, y1=0.0, x2=0.7, y2=1.0):
    """CSS cubic-bezier(x1, y1, x2, y2) evaluated at progress x (array)."""
    x = np.asarray(x, dtype=np.float64)
    t = x.copy()
    for _ in range(30):
        bx = 3 * (1 - t) ** 2 * t * x1 + 3 * (1 - t) * t * t * x2 + t ** 3
        dbx = 3 * (1 - t) ** 2 * x1 + 6 * (1 - t) * t * (x2 - x1) + 3 * t * t * (1 - x2)
        t = np.clip(t - (bx - x) / np.maximum(dbx, 1e-6), 0, 1)
    return 3 * (1 - t) ** 2 * t * y1 + 3 * (1 - t) * t * t * y2 + t ** 3


EASE = (0.32, 0.0, 0.68, 1.0)


def REST(H):
    """Where the stick of chalk lies on the ledge (its tip)."""
    return (W * 0.655, H - FOOT - LEDGE + 8.4)


def timeline(b, H):
    """Start and end time of every mark (set on the marks), the chalk's moves between them, when the writing ends
    and when the chalk is back on the ledge."""
    t = START
    rest = REST(H)
    prev, prev_ink, prev_group = None, None, None
    track = []  # segments: ("down", mark) or ("up", from, to, t0, t1, lift, ink)
    for m in b.marks:
        p0 = m["pts"][0]
        if prev is None:
            d = math.dist(rest, p0)
            dur = 0.3 + d / 3000
            track.append(("up", np.array(rest), p0, t, t + dur, 1.0, m["ink"]))
            t += dur
        else:
            d = math.dist(prev, p0)
            gap = 0.006 + d / 4000
            if m["group"] != prev_group:
                gap += 0.14
            if m["ink"] != prev_ink:
                gap += 0.3
            track.append(("up", prev, p0, t, t + gap, 0.0 if d < 24 else min(1.0, d / 80), m["ink"]))
            t += gap
        if m["kind"] == "dot":
            dur = 0.07
            m["L"] = 0.0
        else:
            m["L"] = plength(m["pts"])
            dur = max(0.02, m["L"] / SPEED[m["group"]])
        m["t0"], m["t1"] = t, t + dur
        track.append(("down", m))
        t += dur
        prev, prev_ink, prev_group = m["pts"][-1], m["ink"], m["group"]
    end_write = t
    d = math.dist(prev, rest)
    track.append(("up", prev, np.array(rest), t, t + 0.6 + d / 2600, 1.0, prev_ink))
    t_back = t + 0.6 + d / 2600
    return track, end_write, t_back


def chalk_at(track, times):
    """Where the chalk tip is (x, y), how high it is lifted (0..1) and its ink, at each time."""
    out = []
    for tt in times:
        pos, lift, ink = None, 1.0, "white"
        for seg in track:
            if seg[0] == "down":
                m = seg[1]
                if m["t0"] <= tt <= m["t1"]:
                    f = float(bezier_ease((tt - m["t0"]) / max(1e-9, m["t1"] - m["t0"]), *EASE))
                    if m["kind"] == "dot":
                        pos = m["pts"][0]
                    else:
                        p, s = C.resample(m["pts"], 0.5)
                        pos = np.array([np.interp(f * s[-1], s, p[:, 0]), np.interp(f * s[-1], s, p[:, 1])])
                    lift, ink = 0.0, m["ink"]
                    break
            else:
                _, a, bpt, t0, t1, h, ink_up = seg
                if t0 <= tt <= t1:
                    ink = ink_up
                    f = float(bezier_ease((tt - t0) / max(1e-9, t1 - t0), 0.4, 0.0, 0.6, 1.0))
                    pos = a + (bpt - a) * f
                    lift = h * math.sin(math.pi * f) ** 0.7
                    break
        out.append((pos, lift, ink))
    return out


# ---- rendering ----------------------------------------------------------------------------------------
def webp(arr, quality=80, alpha_quality=80, lossless=False):
    im = Image.fromarray(arr)
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=quality, alpha_quality=alpha_quality, method=6, lossless=lossless)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


def render_chalk(b, H, theme):
    """One RGBA image per layer (cropped to its ink), plus a soft low-res smear of everything for the eraser."""
    c = THEMES[theme]
    hh, ww = int(H * R), int(W * R)
    g = C.grain((hh, ww), R, seed=11)
    layers = sorted({m["layer"] for m in b.marks})
    out = []
    total = np.zeros((hh, ww), np.float32)
    for L in layers:
        rgb = np.zeros((hh, ww, 3), np.float32)
        alpha = np.zeros((hh, ww), np.float32)
        for ink in ("white", "yellow", "pink"):
            ms = [m for m in b.marks if m["layer"] == L and m["ink"] == ink]
            if not ms:
                continue
            P = np.zeros((hh, ww), np.float32)
            for m in ms:
                if m["kind"] == "dot":
                    x, y = m["pts"][0]
                    C.dot(P, x * R, y * R, m["width"] * R, m["seed"], m["p"])
                else:
                    C.stroke(P, m["pts"] * R, m["width"] * R, m["seed"], m["p"])
            a = C.deposit(P, g)
            a = np.maximum(a, C.dust((hh, ww), a, R, seed=len(ms) + L * 31) * 0.9)
            col = np.array(c[INK[ink]], np.float32) / 255
            rgb = rgb * (1 - a[..., None]) + col * a[..., None]
            alpha = alpha + a * (1 - alpha)
            total = np.maximum(total, a)
        # Un-premultiply.
        rgb = np.where(alpha[..., None] > 1e-4, rgb / np.maximum(alpha[..., None], 1e-4), 0)
        ys, xs = np.nonzero(alpha > 0.01)
        if not len(xs):
            continue
        x0, x1 = max(0, xs.min() - 4), min(ww, xs.max() + 5)
        y0, y1 = max(0, ys.min() - 4), min(hh, ys.max() + 5)
        x0 -= x0 % 2
        y0 -= y0 % 2
        rgba = np.dstack([rgb[y0:y1, x0:x1] * 255, alpha[y0:y1, x0:x1] * 255]).clip(0, 255).astype(np.uint8)
        out.append(dict(layer=L, x=x0 / R, y=y0 / R, w=(x1 - x0) / R, h=(y1 - y0) / R, rgba=rgba))
    # The smear: what a felt eraser leaves, a soft streaky haze where the chalk was.
    sh, sw = int(H * RS), int(W * RS)
    small = np.array(Image.fromarray((total * 255).astype(np.uint8)).resize((sw, sh), Image.BILINEAR), np.float32) / 255
    sm = ndimage.gaussian_filter(small, (3.0 * RS * 2, 9 * RS * 2))
    streak = C.blurred((sh, sw), 0.6, 5)
    streak = ndimage.gaussian_filter1d(streak, 9, axis=1)
    sm = np.clip(sm * 2.2 * (0.75 + 0.25 * streak / max(1e-6, np.abs(streak).max())), 0, 1) * 0.22 * c["smear"]
    col = np.array(c["chalk"], np.uint8)
    rgba = np.dstack([np.broadcast_to(col, (sh, sw, 3)), (sm * 255).clip(0, 255).astype(np.uint8)])
    smear = webp(rgba, 60, 60)
    return out, smear


def wood(shape, horizontal, seed, c):
    """Oak: long streaky grain with a few rays, along the rail."""
    h, w = shape
    r = np.random.default_rng(seed)
    if not horizontal:
        h, w = w, h
    base = ndimage.gaussian_filter(r.random((h, w)).astype(np.float32), (0.8, 30))
    base = (base - base.mean()) / max(1e-6, base.std())
    rings = np.sin(np.linspace(0, 1, h)[:, None] * 40 + ndimage.gaussian_filter(r.random((h, w)), (6, 80)) * 90)
    fine = ndimage.gaussian_filter(r.random((h, w)).astype(np.float32), (0.5, 6))
    fine = (fine - fine.mean()) / max(1e-6, fine.std())
    v = 0.5 + 0.20 * base + 0.12 * rings + 0.08 * fine
    v = np.clip(v, 0, 1)
    if not horizontal:
        v = v.T
    lo, mid, hi = (np.array(c[k], np.float32) for k in ("wood_lo", "wood", "wood_hi"))
    col = np.where(v[..., None] < 0.5, lo + (mid - lo) * (v[..., None] / 0.5), mid + (hi - mid) * ((v[..., None] - 0.5) / 0.5))
    return col


GHOSTS = ["y = mx + b", "f(x) = 3x - 2", "x + 7 = 12", "2(a + b) = 2a + 2b", "n = 1, 2, 3", "a = 4, b = 9",
          "(x + 1)(x - 1)", "3 / 4 = 0.75", "v = d / t", "x = 5"]


def ghost_scribbles(hh, ww, rs, x_lo, y_lo, x_hi, y_hi):
    """Faint remains of an earlier lesson: school sums, half wiped away by the eraser's arcs."""
    P = np.zeros((hh, ww), np.float32)
    y = y_lo
    order = list(rs.permutation(len(GHOSTS)))
    while y < y_hi and order:
        cap = (17 + rs.random() * 10) * RB
        text = GHOSTS[order.pop()]
        chars, adv = set_line(PRINT, text, cap, rs, jit=1.3, track=-0.05 * cap)
        x = x_lo + rs.random() * max(1.0, (x_hi - x_lo) - adv)
        place(chars, x, y + cap, rs.normal(0, 1.2))
        for ch in chars:
            for st in ch["strokes"]:
                C.stroke(P, np.asarray(st), 3.4 * RB, int(rs.integers(1 << 30)), 0.75)
        y += cap * (1.9 + rs.random() * 1.4)
    # Wiped: most of it is gone, in broad strokes.
    keep = C.ranked(C.blurred((hh, ww), (6 * RB, 40 * RB), 31))
    return P * np.clip((keep - 0.35) * 2.5, 0, 1)


def capsule(xx, yy, x0, x1, yc, r, end_rx):
    """Coverage (anti-aliased) of a cylinder lying along x, seen from the front: a band with elliptical ends."""
    cx = np.clip(xx, x0 + end_rx, x1 - end_rx)
    dx = (xx - cx) / max(1e-6, end_rx)
    dy = (yy - yc) / r
    d = (np.sqrt(dx * dx + dy * dy) - 1) * min(r, end_rx)
    return np.clip(0.5 - d, 0, 1)


def chalk_piece(img, xx, yy, x0, L, yc, r, col, lip_y, seed):
    """A piece of chalk lying on the ledge, its lower part hidden behind the ledge's front lip."""
    x1 = x0 + L
    rs = np.random.default_rng(seed)
    pad = int(r * 2 + 6)
    ys, ye = int(max(0, yc - r - 3)), int(min(img.shape[0], yc + r + 6))
    xs, xe = int(max(0, x0 - 3)), int(min(img.shape[1], x1 + pad))
    X, Y = xx[ys:ye, xs:xe], yy[ys:ye, xs:xe]
    sub = img[ys:ye, xs:xe]
    # Its shadow on the ledge's top face.
    sh = capsule(X, Y, x0 + r * 0.6, x1 + r * 0.9, yc + r * 0.55, r * 0.75, r * 0.5) * (Y < lip_y)
    sub *= (1 - 0.45 * ndimage.gaussian_filter(sh, r * 0.25))[..., None]
    cov = capsule(X, Y, x0, x1, yc, r, r * 0.38) * np.clip(lip_y - Y + 0.5, 0, 1)
    v = np.clip((Y - yc) / r, -1, 1)
    shade = 0.80 + 0.20 * np.sqrt(np.clip(1 - v * v, 0, 1)) - 0.22 * np.clip(v, 0, 1) + 0.16 * np.exp(-((v + 0.45) / 0.22) ** 2)
    tex = 1 + 0.05 * ndimage.gaussian_filter(rs.random(cov.shape), 0.6)
    face = (X > x1 - r * 0.38 * 2) & (X - (x1 - r * 0.38) > 0)
    shade = np.where(face, shade * 0.86, shade)
    colr = np.asarray(col, np.float32) * (shade * tex)[..., None]
    sub[:] = sub * (1 - cov[..., None]) + colr * cov[..., None]


def render_board(H, theme):
    """The board as one RGBA image: oak frame, slate with old smears, the ledge with a few pieces of chalk."""
    c = THEMES[theme]
    hh, ww = int(round(H * RB)), int(round(W * RB))
    rs = np.random.default_rng(5)
    fr = FR * RB
    inset = INSET * RB
    ledge_top = (H - FOOT - LEDGE) * RB
    hb = (H - FOOT) * RB  # the ledge's bottom
    yy, xx = np.mgrid[0:hh, 0:ww].astype(np.float32)
    img = np.zeros((hh, ww, 3), np.float32)
    # Slate: mottled, with the arcs of many erasings and the ghosts of earlier lectures.
    slate = np.array(c["slate"], np.float32)
    hi = np.array(c["slate_hi"], np.float32)
    mott = C.blurred((hh, ww), 40 * RB, 3) * 0.5 + C.blurred((hh, ww), 12 * RB, 4) * 0.25
    sm = np.zeros((hh, ww), np.float32)
    for _ in range(26):
        cx, cy = rs.random() * ww, rs.random() * hh
        rad = (60 + rs.random() * 260) * RB
        a0 = rs.random() * 6.28
        span = 0.6 + rs.random() * 1.6
        th = np.linspace(a0, a0 + span, 120)
        pts = np.stack([cx + rad * np.cos(th), cy + rad * np.sin(th) * 0.45], 1)
        Ptmp = np.zeros_like(sm)
        C.stroke(Ptmp, pts, (26 + rs.random() * 30) * RB, int(rs.integers(1 << 30)), 0.5 + rs.random() * 0.5, step=3)
        sm = np.maximum(sm, ndimage.gaussian_filter(Ptmp, 6 * RB) * (0.4 + rs.random() * 0.6))
    streak = ndimage.gaussian_filter(np.random.default_rng(9).random((hh, ww)).astype(np.float32), (1.2 * RB, 14 * RB))
    streak = (streak - streak.mean()) / max(1e-6, streak.std())
    gh = ghost_scribbles(hh, ww, rs, inset + fr + 30 * RB, fr + 14 * RB, ww - fr - 60 * RB, ledge_top - 20 * RB)
    gh = ndimage.gaussian_filter(gh, 1.6 * RB) * (0.5 + 0.5 * C.ranked(C.blurred((hh, ww), 18 * RB, 8)))
    tooth = C.blurred((hh, ww), 0.6 * RB, 12)
    film = np.clip((yy - ledge_top + 60 * RB) / (60 * RB), 0, 1) ** 2 * (0.6 + 0.4 * C.ranked(C.blurred((hh, ww), (3 * RB, 30 * RB), 15)))
    lum = (0.06 * mott + 0.75 * sm * (0.8 + 0.2 * streak) + c["ghost"] * 9 * gh + 0.014 * tooth + 0.22 * film)
    img[:] = slate + (hi - slate) * lum[..., None]
    # Shadow the frame casts on the slate (light from the top left).
    dist = np.minimum.reduce([xx - inset - fr, ww - inset - fr - xx, yy - fr, ledge_top - yy])
    shade = np.clip(1 - dist / (6 * RB), 0, 1) ** 2 * 0.5
    shade_tl = np.clip(1 - (yy - fr) / (11 * RB), 0, 1) ** 2 * 0.3 + np.clip(1 - (xx - inset - fr) / (9 * RB), 0, 1) ** 2 * 0.2
    img *= (1 - np.clip(np.maximum(shade, shade_tl), 0, 0.7))[..., None]
    # Oak frame: rails mitred at the top corners; the stiles stand on the ledge.
    hor = wood((hh, ww), True, 21, c)
    ver = wood((hh, ww), False, 22, c)
    top = (yy < fr) & (xx >= inset) & (xx < ww - inset)
    left = (xx >= inset) & (xx < inset + fr) & (yy < ledge_top)
    right = (xx >= ww - inset - fr) & (xx < ww - inset) & (yy < ledge_top)
    xl, xr = xx - inset, (ww - inset) - xx
    top_wins = top & ~((left & (xl < yy)) | (right & (xr < yy)))
    img[left | right] = ver[left | right]
    img[top_wins] = hor[top_wins]
    prof = np.ones((hh, ww), np.float32)
    prof = np.where(top_wins, 1.14 - 0.3 * np.clip(yy / fr, 0, 1), prof)
    prof = np.where(left & ~top_wins, 1.12 - 0.26 * np.clip(xl / fr, 0, 1), prof)
    prof = np.where(right & ~top_wins, 0.84 + 0.14 * np.clip(xr / fr, 0, 1), prof)
    mitre = (top | left | right) & (np.abs(np.where(xl < ww / 2, xl, xr) - yy) < 0.7 * RB) & (yy < fr)
    prof = np.where(mitre, prof * 0.72, prof)
    img *= prof[..., None]
    # The ledge: full width, rounded ends; a lit top face, a rounded lip, a shaded front.
    lh = hb - ledge_top
    lip_y = ledge_top + lh * 0.46
    ledge = (yy >= ledge_top) & (yy < hb)
    lw = wood((hh, ww), True, 23, c)
    img[ledge] = lw[ledge]
    ld = (yy - ledge_top) / lh
    lp = np.where(ld < 0.46, 1.06 + 0.12 * (ld / 0.46), 0.98 - 0.30 * ((ld - 0.46) / 0.54))
    lp = np.where(np.abs(yy - lip_y) < 1.0 * RB, 1.28, lp)
    lp = np.where((yy - ledge_top) < 1.5 * RB, 0.62, lp)  # the groove where the ledge meets the slate
    lp = np.where(yy > hb - 1.5 * RB, 0.7, lp)
    img = np.where(ledge[..., None], img * lp[..., None], img)
    # Chalk dust on the ledge, thickest at the back where it falls.
    dust = ndimage.gaussian_filter(rs.random((hh, ww)).astype(np.float32), (0.6, 3 * RB))
    back = np.clip(1 - (yy - ledge_top - 1.5 * RB) / (lip_y - ledge_top), 0, 1) * (yy > ledge_top + 1.5 * RB) * (yy < lip_y)
    dust = np.clip((dust - 0.42) * 5, 0, 1) * back * 0.55
    dust *= np.clip(C.blurred((hh, ww), 30 * RB, 41) * 0.5 + 0.55, 0, 1)
    chalk_col = np.array(c["chalk"], np.float32)
    img = img * (1 - dust[..., None]) + chalk_col * dust[..., None]
    r = 4.4 * RB
    yc = lip_y - r * 0.55
    for fx, ln, ink, sd in PIECES:
        chalk_piece(img, xx, yy, fx * ww, ln * RB, yc, r, c[INK[ink]], lip_y, sd)
    # Alpha: the frame's rounded corners, and the ledge's.
    alpha = np.ones((hh, ww), np.float32)
    def corner(cx, cy, rr, sel):
        d = np.hypot(xx - cx, yy - cy) - rr
        return np.where(sel, np.clip(0.5 - d, 0, 1), 1)
    rr = 3.5 * RB
    alpha *= np.where(xx < inset, 0, 1) * np.where(xx >= ww - inset, 0, 1) * (yy < ledge_top) + (yy >= ledge_top)
    alpha *= corner(inset + rr, rr, rr, (xx < inset + rr) & (yy < rr))
    alpha *= corner(ww - inset - rr, rr, rr, (xx > ww - inset - rr) & (yy < rr))
    rl = 4 * RB
    alpha *= corner(rl, ledge_top + rl, rl, (xx < rl) & (yy < ledge_top + rl) & (yy >= ledge_top))
    alpha *= corner(ww - rl, ledge_top + rl, rl, (xx > ww - rl) & (yy < ledge_top + rl) & (yy >= ledge_top))
    alpha *= corner(rl, hb - rl, rl, (xx < rl) & (yy > hb - rl))
    alpha *= corner(ww - rl, hb - rl, rl, (xx > ww - rl) & (yy > hb - rl))
    alpha *= yy < hb
    # A thin dark rim so the frame reads on a white page too.
    rim = ((xx - inset < 1 * RB) | (ww - inset - xx <= 1 * RB) | (yy < 1 * RB)) & (yy < ledge_top)
    rim |= ledge & ((xx < 1 * RB) | (xx >= ww - 1 * RB) | (yy >= hb - 1 * RB))
    img[rim] *= 0.72
    rgba = np.dstack([img.clip(0, 255), alpha * 255]).astype(np.uint8)
    return rgba


# ---- the SVG -----------------------------------------------------------------------------------------
STICK_LEN, STICK_R = 44.0, 4.4
STICK_ANGLE = 34.0  # the stick's body runs down and to the right of the tip while writing
ERASER_L, ERASER_W = 104.0, 34.0


def pct(t):
    return fmt(100.0 * t / T, 2)


def simplify_track(samples, tol):
    """Keep the fewest (t, x, y) keyframes whose linear interpolation stays within `tol` px of every sample."""
    keep = [0]
    i = 0
    n = len(samples)
    while i < n - 1:
        j = i + 2
        best = i + 1
        while j < n:
            t0, x0, y0 = samples[i]
            t1, x1, y1 = samples[j]
            ok = True
            for k in range(i + 1, j):
                tk, xk, yk = samples[k]
                f = (tk - t0) / max(1e-9, t1 - t0)
                if math.hypot(x0 + (x1 - x0) * f - xk, y0 + (y1 - y0) * f - yk) > tol:
                    ok = False
                    break
            if not ok:
                break
            best = j
            j += 1
        keep.append(best)
        i = best
    return [samples[k] for k in keep]


def path_d(p, nd=1, with_pts=False):
    """Compact path data (relative moves, rounded to nd decimals without drift); optionally the rounded points."""
    p = np.asarray(p)
    x, y = float(fmt(p[0][0], nd)), float(fmt(p[0][1], nd))
    out, pts = [f"M{fmt(x, nd)} {fmt(y, nd)}"], [(x, y)]
    for q in p[1:]:
        dx, dy = float(fmt(q[0] - x, nd)), float(fmt(q[1] - y, nd))
        if dx == 0 and dy == 0:
            continue
        out.append(f"l{fmt(dx, nd)} {fmt(dy, nd)}")
        x, y = x + dx, y + dy
        pts.append((x, y))
    d = "".join(out).replace(" -", "-")
    return (d, np.array(pts)) if with_pts else d


def erase_path(b, H):
    """The eraser's zigzag over everything written: passes right-to-left and back, scrubbing a little."""
    xs = [p[0] for m in b.marks for p in m["pts"]]
    ys = [p[1] for m in b.marks for p in m["pts"]]
    x0, x1 = min(xs) - 14, max(xs) + 14
    y0, y1 = min(ys) - 8, max(ys) + 8
    band = ERASER_L * 0.86
    n = max(1, int(math.ceil((y1 - y0) / band)))
    cy = np.linspace(y0 + band * 0.45, y1 - band * 0.45, n) if n > 1 else [(y0 + y1) / 2]
    pts = []
    for i, yc in enumerate(cy):
        xa, xb = (x1, x0) if i % 2 == 0 else (x0, x1)
        k = int(abs(xb - xa) / 6)
        for j in range(k + 1):
            f = j / k
            x = xa + (xb - xa) * f
            pts.append((x, yc + 5.0 * math.sin(f * 26.0 + i)))
    return np.array(pts), band + 10


def eraser_svg(c):
    """A felt board eraser seen from the side, its long side along x, centred on the origin: a wooden back with
    a little grain, and layers of grey felt with chalk dust in them."""
    L, Wd = ERASER_L, ERASER_W
    x0, y0 = -L / 2, -Wd / 2
    fy = Wd * 0.18  # where the felt starts
    grain = "".join(f'M{fmt(x0 + 6, 1)} {fmt(y0 + 5 + i * 4.2, 1)}c{fmt(L * 0.3, 1)} {fmt((-1) ** i * 1.6, 1)} {fmt(L * 0.6, 1)} '
                    f'{fmt((-1) ** (i + 1) * 1.2, 1)} {fmt(L - 12, 1)} {fmt((-1) ** i * 0.6, 1)}' for i in range(4))
    return (
        f'<rect x="{fmt(x0 + 1)}" y="{fmt(y0 + 4)}" width="{fmt(L)}" height="{fmt(Wd)}" rx="5" fill="#000" opacity=".3"/>'
        f'<rect x="{fmt(x0)}" y="{fmt(fy - 2)}" width="{fmt(L)}" height="{fmt(Wd / 2 - fy + 2)}" rx="3" fill="url(#ef)"/>'
        f'<path d="M{fmt(x0 + 2)} {fmt(fy + 3.6)}h{fmt(L - 4)}M{fmt(x0 + 2)} {fmt(fy + 7.4)}h{fmt(L - 4)}M{fmt(x0 + 2)} {fmt(fy + 11)}h{fmt(L - 4)}" '
        f'stroke="#000" stroke-opacity=".22" stroke-width=".9"/>'
        f'<path d="M{fmt(x0 + 3)} {fmt(Wd / 2 - 1.6)}h{fmt(L - 6)}" stroke="rgb{tuple(c["chalk"])}" stroke-opacity=".22" '
        f'stroke-width="3" stroke-dasharray="19 4 7 9 26 3 12 6"/>'
        f'<rect x="{fmt(x0)}" y="{fmt(y0)}" width="{fmt(L)}" height="{fmt(fy - y0)}" rx="5" fill="url(#ew)"/>'
        f'<path d="{grain}" fill="none" stroke="#5a3a1e" stroke-opacity=".28" stroke-width=".8"/>'
        f'<rect x="{fmt(x0 + .5)}" y="{fmt(y0 + .5)}" width="{fmt(L - 1)}" height="{fmt(fy - y0 - 1)}" rx="4.5" fill="none" '
        f'stroke="#fff" stroke-opacity=".18"/>'
    )


def stick_svg(ink_rgb, cls):
    """A stick of chalk along +x from its tip at the origin."""
    L, r = STICK_LEN, STICK_R
    lo = tuple(int(v * 0.80) for v in ink_rgb)
    mid = tuple(int(v * 0.97) for v in ink_rgb)
    gid = f"g{cls}"
    return (
        f'<linearGradient id="{gid}" x1="0" y1="{fmt(-r)}" x2="0" y2="{fmt(r)}" gradientUnits="userSpaceOnUse">'
        f'<stop offset="0" stop-color="rgb{mid}"/><stop offset=".3" stop-color="#fff"/>'
        f'<stop offset="1" stop-color="rgb{lo}"/></linearGradient>'
        f'<g class="{cls}"><path d="M1.4 {fmt(-r * 0.78)}Q-.4 0 1.4 {fmt(r * 0.78)}L6 {fmt(r)}H{fmt(L)}A1.8 {fmt(r)} 0 0 0 {fmt(L)} {fmt(-r)}H6Z" '
        f'fill="url(#{gid})"/>'
        f'<ellipse cx="{fmt(L)}" cy="0" rx="1.8" ry="{fmt(r)}" fill="rgb{lo}"/>'
        f'<ellipse cx=".9" cy=".3" rx="1" ry="{fmt(r * 0.7)}" fill="#fff" opacity=".7"/></g>'
    )


def svg(theme, b, H, track, end_write, t_back, layers, smear, board_href):
    c = THEMES[theme]
    css = []
    body = []
    defs = []
    rest = REST(H)
    eraser_rest = (W - INSET - FR - 112.0, H - FOOT - LEDGE + 0.8)
    e_start = t_back + HOLD
    ep, ew = erase_path(b, H)
    eL = plength(ep)
    e_end = e_start + 0.45 + ERASE
    smear_off = 7.0         # the smear has faded: its mask rewinds

    # Reveal masks: one dash-animated path per stroke, a tap (opacity) per dot.
    by_layer, widths = {}, {}
    for n, m in enumerate(b.marks):
        by_layer.setdefault(m["layer"], []).append((n, m))
    for L, ms in by_layer.items():
        paths = []
        for n, m in ms:
            if m["kind"] == "dot":
                x, y = m["pts"][0]
                paths.append(f'<circle class="d" cx="{fmt(x, 1)}" cy="{fmt(y, 1)}" r="{fmt(m["width"] * 0.75 + 1.4, 1)}" style="animation-name:a{n}"/>')
                css.append(f"@keyframes a{n}{{0%,{pct(m['t0'])}%{{opacity:0}}{pct(m['t0'] + 0.03)}%,to{{opacity:1}}}}")
                continue
            d, p = path_d(rdp(m["pts"], 0.5), 0, with_pts=True)
            if len(p) < 2:
                p = np.vstack([p, p + [0.01, 0]])
                d += "l.01 0"
            sw = fmt(m["width"] + 3.2, 1)
            k = widths.setdefault(sw, f"k{len(widths)}")
            # pathLength 1: the dash is the whole stroke, so one class holds the dash pattern for every stroke.
            paths.append(f'<path class="r {k}" pathLength="1" style="animation-name:a{n}" d="{d}"/>')
            css.append(f"@keyframes a{n}{{0%,{pct(m['t0'])}%{{stroke-dashoffset:1.002}}{pct(m['t1'])}%,to{{stroke-dashoffset:0}}}}")
        defs.append(f'<mask id="m{L}" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}">{"".join(paths)}</mask>')

    # The eraser's wipe: black in the chalk's mask, white in the smear's.
    ed = path_d(ep)
    e_hid = fmt(eL + 4, 1)
    defs.append(f'<mask id="e" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}"><rect width="{W}" height="{H}" fill="#fff"/>'
                f'<path class="w" stroke="#000" stroke-width="{fmt(ew)}" stroke-dasharray="{fmt(eL + 1, 1)} {fmt(eL + 40, 1)}" d="{ed}"/></mask>')
    defs.append(f'<mask id="s" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}">'
                f'<path class="w2" stroke="#fff" stroke-width="{fmt(ew + 6)}" stroke-dasharray="{fmt(eL + 1, 1)} {fmt(eL + 40, 1)}" d="{ed}"/></mask>')
    # Eraser keyframes: off the ledge, over the zigzag, back to the ledge.
    p_e, s_e = C.resample(ep, 4.0)
    e_keys = []
    lift = 0.45
    e_keys.append((0.0, eraser_rest, 0.0, 0.62))
    e_keys.append((e_start - 0.01, eraser_rest, 0.0, 0.62))
    e_keys.append((e_start + lift, tuple(p_e[0]), 90.0, 1.0))
    for (x, y), sv in zip(p_e[1:], s_e[1:]):
        e_keys.append((e_start + lift + ERASE * sv / eL, (x, y), 90.0 + 3 * math.sin(sv / 70), 1.0))
    e_keys.append((e_end + 0.55, eraser_rest, 0.0, 0.62))
    ek = []
    for t, (x, y), a, sc in simplify_eraser(e_keys):
        ek.append(f"{pct(t)}%{{transform:translate({fmt(x, 1)}px,{fmt(y, 1)}px) rotate({fmt(a, 1)}deg) scale(1,{fmt(sc, 2)})}}")
    css.append("@keyframes er{" + "".join(ek) + f"to{{transform:translate({fmt(eraser_rest[0],1)}px,{fmt(eraser_rest[1],1)}px) rotate(0deg) scale(1,.62)}}}}")
    t_wipe0 = e_start + lift
    css.append(f"@keyframes w{{0%,{pct(t_wipe0)}%{{stroke-dashoffset:{e_hid}}}{pct(t_wipe0 + ERASE)}%,to{{stroke-dashoffset:0}}}}")
    css.append(f"@keyframes w2{{0%,{pct(smear_off)}%{{stroke-dashoffset:0}}{pct(smear_off + 0.01)}%,{pct(t_wipe0)}%{{stroke-dashoffset:{e_hid}}}"
               f"{pct(t_wipe0 + ERASE)}%,to{{stroke-dashoffset:0}}}}")
    css.append(f"@keyframes sm{{0%{{opacity:.85}}{pct(smear_off - 0.2)}%,{pct(t_wipe0)}%{{opacity:0}}{pct(t_wipe0 + 0.3)}%{{opacity:1}}to{{opacity:.85}}}}")

    # The chalk: where its tip is, sampled, then thinned to the keyframes that matter.
    times = np.arange(0.0, t_back + 0.6, 1 / 60)
    st = chalk_at(track, times)
    samples, lifts, inks = [], [], []
    for tt, (pos, lift_, ink) in zip(times, st):
        if pos is None:
            pos = np.array(rest)
            lift_ = 0.0
        samples.append((float(tt), float(pos[0]), float(pos[1])))
        lifts.append((float(tt), lift_))
        inks.append(ink)
    keys = simplify_track(samples, 1.0)
    kk = [f"{pct(t)}%{{translate:{fmt(x, 1)}px {fmt(y, 1)}px}}" for t, x, y in keys]
    css.append("@keyframes ch{" + "".join(kk) + f"to{{translate:{fmt(rest[0], 1)}px {fmt(rest[1], 1)}px}}}}")
    # Lying on the ledge at rest, at the writing angle in the air; lifted higher off the slate between words.
    t_first = next(seg for seg in track if seg[0] == "down")[1]["t0"]
    css.append(f"@keyframes ca{{0%,{pct(START)}%{{transform:rotate(-2deg) scale(.96)}}{pct(t_first - 0.08)}%,{pct(end_write + 0.05)}%"
               f"{{transform:rotate({STICK_ANGLE}deg) scale(1)}}{pct(t_back)}%,to{{transform:rotate(-2deg) scale(.96)}}}}")
    lk = []
    big = [(t, l) for t, l in lifts]
    lsamp = simplify_track([(t, l * 10, 0.0) for t, l in big], 0.8)
    for t, l10, _ in lsamp:
        l = l10 / 10
        lk.append(f"{pct(t)}%{{translate:{fmt(2.5 + 6 * l, 1)}px {fmt(3 + 8 * l, 1)}px;opacity:{fmt(0.42 - 0.22 * l, 2)}}}")
    css.append("@keyframes cs{" + "".join(lk) + "}")
    # Which stick is in hand: white, or a coloured one over it (it fades in while the hand is off the slate).
    for ink, cls in (("yellow", "cy"), ("pink", "cp")):
        if ink not in inks:
            continue
        yk = []
        prev = None
        for tt, ik in zip(times, inks):
            on = 1 if ik == ink else 0
            if prev is not None and on != prev:
                yk.append(f"{pct(max(0, tt - 0.12))}%{{opacity:{prev}}}{pct(tt)}%{{opacity:{on}}}")
            prev = on
        css.append(f"@keyframes {cls}{{0%{{opacity:0}}" + "".join(yk) + f"{pct(t_back)}%,to{{opacity:0}}}}")

    # Dust: a speck now and then falls off the tip (and off the eraser).
    dust = []
    drs = np.random.default_rng(3)
    spawn = []
    for tt, (pos, lift_, ink) in zip(times[::9], st[::9]):
        if pos is not None and lift_ == 0 and drs.random() < 0.3:
            spawn.append((float(tt), pos[0] + drs.normal(0, 2), pos[1] + drs.normal(0, 2), ink))
    for (x, y), sv in list(zip(p_e, s_e))[::5]:
        if drs.random() < 0.45:
            spawn.append((t_wipe0 + ERASE * sv / eL, x + drs.normal(0, 14), y + ERASER_L * 0.42 * drs.uniform(-0.8, 0.8), "white"))
    for n, (tt, x, y, ink) in enumerate(spawn):
        v = n % 3
        dust.append(f'<circle class="p p{v}{" y" if ink == "yellow" else " k" if ink == "pink" else ""}" cx="{fmt(x, 1)}" cy="{fmt(y, 1)}" r="{fmt(0.7 + drs.random() * 0.8, 1)}" '
                    f'style="animation-delay:{fmt(tt, 2)}s"/>')
    fall = 1.1 / T * 100
    for v, (dx, dy) in enumerate(((-5, 46), (4, 60), (-1, 34))):
        steps = []
        for k in range(6):
            f = k / 5
            steps.append(f"{fmt(fall * f, 3)}%{{transform:translate({fmt(dx * f, 1)}px,{fmt(dy * f * f, 1)}px);opacity:{fmt(0.95 * (1 - f) ** 0.7, 2)}}}")
        css.append(f"@keyframes p{v}{{{''.join(steps)}{fmt(fall + 0.01, 3)}%,to{{opacity:0}}}}")

    # ---- assemble ----
    body.append(f'<image width="{W}" height="{H}" preserveAspectRatio="none" href="{board_href}"/>')
    body.append(f'<image class="sm" width="{W}" height="{H}" preserveAspectRatio="none" mask="url(#s)" href="{smear}"/>')
    imgs = "".join(f'<image x="{fmt(l["x"], 2)}" y="{fmt(l["y"], 2)}" width="{fmt(l["w"], 2)}" height="{fmt(l["h"], 2)}" '
                   f'preserveAspectRatio="none" mask="url(#m{l["layer"]})" href="{l["href"]}"/>' for l in layers)
    body.append(f'<g mask="url(#e)">{imgs}</g>')
    body.append('<g class="dust">' + "".join(dust) + "</g>")
    body.append(f'<g class="er">{eraser_svg(c)}</g>')
    white = stick_svg(c["chalk"], "sw")
    yellow = stick_svg(c["yellow"], "sy") if "yellow" in inks else ""
    pink = stick_svg(c["pink"], "sp") if "pink" in inks else ""
    sl, sr_ = STICK_LEN, STICK_R
    shadow = (f'<g class="cs"><path d="M0 0L{fmt(sl)} 0" stroke="#000" stroke-width="{fmt(2 * sr_ + 2)}" stroke-linecap="round" opacity=".5"/>'
              f'<path d="M0 0L{fmt(sl)} 0" stroke="#000" stroke-width="{fmt(2 * sr_)}" stroke-linecap="round"/></g>')
    body.append(f'<g class="ch"><g class="ca">{shadow}{white}'
                + (f'<g class="cy">{yellow}</g>' if yellow else "") + (f'<g class="cp">{pink}</g>' if pink else "") + "</g></g>")

    defs.append('<linearGradient id="ew" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#c89a64"/>'
                '<stop offset=".55" stop-color="#a87745"/><stop offset="1" stop-color="#7c532e"/></linearGradient>')
    defs.append('<linearGradient id="ef" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5c5a57"/>'
                '<stop offset=".5" stop-color="#7b7874"/><stop offset="1" stop-color="#8e8b86"/></linearGradient>')

    width_css = "".join(".%s{stroke-width:%s}" % (k, w) for w, k in widths.items())
    style = f"""
.r{{fill:none;stroke:#fff;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:1 3;animation:{fmt(T, 2)}s cubic-bezier({','.join(fmt(v) for v in EASE)}) infinite}}
.d{{fill:#fff;animation:{fmt(T, 2)}s linear infinite}}
{width_css}
.w,.w2{{fill:none;stroke-linecap:round;stroke-linejoin:round;stroke-dashoffset:{e_hid};animation:{fmt(T, 2)}s linear infinite}}
.w{{animation-name:w}}.w2{{animation-name:w2}}
.sm{{opacity:0;animation:sm {fmt(T, 2)}s linear infinite}}
.er{{transform:translate({fmt(eraser_rest[0], 1)}px,{fmt(eraser_rest[1], 1)}px) scale(1,.62);animation:er {fmt(T, 2)}s linear infinite}}
.ch{{translate:{fmt(rest[0], 1)}px {fmt(rest[1], 1)}px;animation:ch {fmt(T, 2)}s linear infinite}}
.ca{{transform:rotate(-2deg) scale(.96);animation:ca {fmt(T, 2)}s ease-in-out infinite}}
.cs{{translate:2.5px 3px;opacity:.42;animation:cs {fmt(T, 2)}s linear infinite}}
.cy,.cp{{opacity:0;animation:cy {fmt(T, 2)}s linear infinite}}.cp{{animation-name:cp}}
.p{{opacity:0;fill:rgb{tuple(c["chalk"])};animation:{fmt(T, 2)}s linear infinite}}.y{{fill:rgb{tuple(c["yellow"])}}}.k{{fill:rgb{tuple(c["pink"])}}}
.p0{{animation-name:p0}}.p1{{animation-name:p1}}.p2{{animation-name:p2}}
{chr(10).join(css)}
@media (prefers-reduced-motion:reduce){{
.r,.d,.w,.w2,.sm,.er,.ch,.ca,.cs,.cy,.cp,.p{{animation:none!important}}
}}
"""
    label = NP.esc(f"{NAME}, written in chalk on a blackboard." + (f" {NP.plain(CFG['role'])}" if CFG["role"] else ""))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
            f'aria-label="{label}"><title>{label}</title><style>{style}</style><defs>{"".join(defs)}</defs>'
            + "".join(body) + "</svg>")


def simplify_eraser(keys):
    """Drop eraser keyframes that lie on a straight, evenly timed line between their neighbours."""
    out = [keys[0]]
    for i in range(1, len(keys) - 1):
        t0, p0, a0, s0 = out[-1]
        t1, p1, a1, s1 = keys[i]
        t2, p2, a2, s2 = keys[i + 1]
        f = (t1 - t0) / max(1e-9, t2 - t0)
        ex = math.hypot(p0[0] + (p2[0] - p0[0]) * f - p1[0], p0[1] + (p2[1] - p0[1]) * f - p1[1])
        ea = abs(a0 + (a2 - a0) * f - a1)
        if ex > 0.6 or ea > 0.6 or s0 != s1 or s1 != s2:
            out.append(keys[i])
    out.append(keys[-1])
    return out


# ---- link buttons ------------------------------------------------------------------------------------
def link_svg(theme, label, idx):
    """A small slate in an oak frame with the label chalked on it, and an arrow."""
    c = THEMES[theme]
    pad, fr = 13, 3
    aw = 13
    room = 300 - (2 * pad + aw + 6)  # buttons are at most 300 px wide
    cap = 11.5
    text = label
    a0 = advance(PRINT, text, cap, ROLE_TRACK * cap)
    if a0 > room:
        cap = max(8.5, cap * room / a0)
        while len(text) > 1 and advance(PRINT, text + "...", cap, ROLE_TRACK * cap) > room:
            text = text[:-1].rstrip()
        if text != label:
            text += "..."
    rs = np.random.default_rng(sum(map(ord, label)) + idx * 101)
    chars, adv = set_line(PRINT, text, cap, rs, jit=0.7, track=ROLE_TRACK * cap)
    Wd = int(math.ceil(adv + 2 * pad + aw + 6))
    Hd = 34
    base = Hd / 2 + cap / 2 - 0.5
    place(chars, pad, base, -0.6)
    ds = []
    for ch in chars:
        for st in ch["strokes"]:
            ds.append(path_d(rdp(np.asarray(st), 0.25), 1))
        for d in ch["dots"]:
            ds.append(f"M{fmt(d[0], 1)} {fmt(d[1], 1)}h.1")
    ax = pad + adv + 7
    ay = Hd / 2
    arrow = f"M{fmt(ax, 1)} {fmt(ay + 0.5, 1)}l{aw - 2} -1.2M{fmt(ax + aw - 6, 1)} {fmt(ay - 4.2, 1)}l4.2 3.2l-4 3.6"
    lab = NP.esc(label)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wd}" height="{Hd}" viewBox="0 0 {Wd} {Hd}" role="img" aria-label="{lab}">'
        f'<defs><filter id="c" x="-2%" y="-10%" width="104%" height="120%"><feTurbulence type="fractalNoise" baseFrequency="1.3" '
        f'numOctaves="1" seed="{idx + 2}"/><feColorMatrix values="0 0 0 0 1 0 0 0 0 1 0 0 0 0 1 3 0 0 0 -0.75"/>'
        f'<feComposite in="SourceGraphic" operator="in"/></filter></defs>'
        f'<rect width="{Wd}" height="{Hd}" rx="4" fill="{c["rim"]}"/>'
        f'<rect x=".5" y=".5" width="{Wd - 1}" height="{Hd - 1}" rx="3.5" fill="none" stroke="#000" stroke-opacity=".25"/>'
        f'<rect x="{fr}" y="{fr}" width="{Wd - 2 * fr}" height="{Hd - 2 * fr}" rx="1.5" fill="{c["tile"]}"/>'
        f'<g fill="none" stroke="{c["label"]}" stroke-linecap="round" stroke-linejoin="round" filter="url(#c)">'
        f'<path stroke-width="1.9" d="{"".join(ds)}"/><path stroke-width="1.7" stroke="rgb{tuple(c["yellow"])}" d="{arrow}"/></g></svg>'
    )


def main():
    b, H = layout()
    track, end_write, t_back = timeline(b, H)
    global T
    T = round(t_back + HOLD + 0.45 + ERASE + 0.6, 1)
    print(f"{NAME}: {len(b.marks)} marks, H {H}, writing ends at {end_write:.1f}s, loop {T}s")
    for theme in ("dark", "light"):
        board = render_board(H, theme)
        layers, smear = render_chalk(b, H, theme)
        board_href = webp(board, 74, 90)
        # A very long name or role makes a lot of chalk: write it a little more coarsely to stay under 250 KB.
        for q, aq in ((82, 70), (72, 52), (62, 38), (50, 25)):
            for l in layers:
                l["href"] = webp(l["rgba"], q, aq)
            out = svg(theme, b, H, track, end_write, t_back, layers, smear, board_href)
            if len(out.encode()) <= 245 * 1024:
                break
        NP.write(theme, out)
        print(f"  {theme}: {len(out) / 1024:.0f} KB (board {len(board_href) / 1024:.0f}, chalk "
              f"{sum(len(l['href']) for l in layers) / 1024:.0f}, smear {len(smear) / 1024:.0f})")
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"], i))


if __name__ == "__main__":
    main()
