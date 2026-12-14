"""Shared drawing code for the 'Sheet 1 of 1' designs (plotter, extruded, compass).

The three design folders each keep an identical copy of this file (designs can't share files).

- Small text in Hershey "Sans 1-stroke" (futural) via lib/hershey.py, which draws accents as pen strokes.
- The name's construction lettering: capitals built from lines and circular arcs (ISO 3098 type B proportions),
  A to Z, with accents drawn the same way and any other character taken from futural.
- A pen timeline: strokes plotted with an eased speed profile, sampled so that a moving pen and the
  stroke-dashoffset drawing stay in step.
- Paper textures rendered with numpy and embedded as one static WebP.
- The text that comes from the config: role notes, title-block cells, the accessible title.
- Link buttons: the label in capitals (shrunk or cut short to fit), the '↗' and a fixed-size SVG wrapper.
"""
import base64
import io
import math
import re

import numpy as np
from PIL import Image
from scipy import ndimage

import hershey
import nameplate as NP


def f(v):
    s = f'{v:.2f}'.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def num(v, nd=1):
    """A dimension figure: 12 -> '12', 7.3125 -> '7.3'."""
    s = f'{v:.{nd}f}'.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


# --------------------------------------------------------------------------------------------
# Hershey single-stroke text (fonts/hershey/futural.jhf through lib/hershey.py)
# --------------------------------------------------------------------------------------------

FONT = dict(hershey.load('futural'))
for _ch in '.,':
    _l, _r, _st = FONT[_ch]
    FONT[_ch] = (_l, _r, [[(x, y + 3) for x, y in s] for s in _st])
FONT[' '] = (-6, 6, [])
FONT['·'] = (-4, 4, [[(0, -2), (-1, -1), (0, 0), (1, -1), (0, -2)]])
FONT['↗'] = (-9, 9, [[(-6, 6), (6, -6)], [(-1, -6), (6, -6), (6, 1)]])
FONT['→'] = (-11, 11, [[(-8, 0), (8, 0)], [(3, -4), (8, 0), (3, 4)]])
FONT['°'] = (-5, 5, [[(2.2 * math.cos(a), -9.5 + 2.2 * math.sin(a)) for a in [i * math.pi / 6 for i in range(13)]]])

CAP_UNITS = 21.0  # cap height of futural; its baseline is at y = 9


def _dot(cx, cy, r=1.1):
    return [(cx - r, cy), (cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)]


def _char(ch):
    """(strokes, advance) of one character in font units, x from 0. Diaeresis dots are set 9 units apart."""
    st, dots, w = hershey.word(FONT, ch)
    if len(dots) == 2 and abs(dots[0][1] - dots[1][1]) < .01:
        cx = (dots[0][0] + dots[1][0]) / 2
        dots = [(cx + (x - cx) * 2.25, y - .3) for x, y in dots]
    return st + [_dot(x, y) for x, y in dots], w


def text_strokes(s, x, y, cap, wx=0.8, track=0.0, anchor='start'):
    """(list of polylines, width) for text with its baseline at y."""
    k = cap / CAP_UNITS
    chars = [_char(ch) for ch in s]
    width = sum(w * k * wx for _, w in chars) + track * max(0, len(chars) - 1)
    if anchor == 'middle':
        x -= width / 2
    elif anchor == 'end':
        x -= width
    lines, pen = [], x
    for st, w in chars:
        for ln in st:
            lines.append([(pen + px * k * wx, y + (py - 9) * k) for px, py in ln])
        pen += w * k * wx + track
    return lines, width


def text_width(s, cap, wx=0.8, track=0.0):
    k = cap / CAP_UNITS
    return sum(_char(ch)[1] * k * wx for ch in s) + track * max(0, len(s) - 1)


def wrap(text, cap, width, wx=0.8, track=0.0):
    """Greedy word wrap of Hershey text."""
    lines, cur = [], ''
    for word in text.split():
        trial = (cur + ' ' + word).strip()
        if cur and text_width(trial, cap, wx, track) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + ([cur] if cur else [])


def poly_d(lines):
    out = []
    for ln in lines:
        if len(ln) < 2:
            continue
        out.append('M' + f(ln[0][0]) + ' ' + f(ln[0][1]) + ''.join(f'L{f(px)} {f(py)}' for px, py in ln[1:]))
    return ''.join(out)


def poly_len(lines):
    return sum(math.dist(a, b) for ln in lines for a, b in zip(ln, ln[1:]))


def transform_lines(lines, fn):
    return [[fn(x, y) for x, y in ln] for ln in lines]


# --------------------------------------------------------------------------------------------
# Construction lettering for the name (designed on a cap height of 80, y down, cap top at 0)
# --------------------------------------------------------------------------------------------

def L(x1, y1, x2, y2):
    return ('L', x1, y1, x2, y2)


def A(cx, cy, rx, ry, a0, a1):
    return ('A', cx, cy, rx, ry, a0, a1)


def arc_pt(cx, cy, rx, ry, a):
    t = math.radians(a)
    return cx + rx * math.cos(t), cy + ry * math.sin(t)


_O = [A(24, 24, 24, 24, 0, -180), L(0, 24, 0, 56), A(24, 56, 24, 24, 180, 0), L(48, 56, 48, 24)]
GLYPHS = {
    'A': (48, [[L(0, 80, 24, 0), L(24, 0, 48, 80)], [L(7.8, 54, 40.2, 54)]]),
    'B': (48, [[L(0, 0, 0, 80)],
               [L(0, 0, 29, 0), A(29, 19, 19, 19, -90, 90), L(29, 38, 27, 38), A(27, 59, 21, 21, -90, 90), L(27, 80, 0, 80)],
               [L(0, 38, 27, 38)]]),
    'C': (48, [[A(24, 24, 24, 24, -38, -180), L(0, 24, 0, 56), A(24, 56, 24, 24, 180, 38)]]),
    'D': (48, [[L(0, 0, 0, 80)],
               [L(0, 0, 24, 0), A(24, 24, 24, 24, -90, 0), L(48, 24, 48, 56), A(24, 56, 24, 24, 0, 90), L(24, 80, 0, 80)]]),
    'E': (40, [[L(40, 0, 0, 0), L(0, 0, 0, 80), L(0, 80, 40, 80)], [L(0, 40, 33, 40)]]),
    'F': (40, [[L(0, 0, 0, 80)], [L(0, 0, 40, 0)], [L(0, 40, 32, 40)]]),
    'G': (48, [[A(24, 24, 24, 24, -38, -180), L(0, 24, 0, 56), A(24, 56, 24, 24, 180, 0), L(48, 56, 48, 44), L(48, 44, 27, 44)]]),
    'H': (48, [[L(0, 0, 0, 80)], [L(48, 0, 48, 80)], [L(0, 40, 48, 40)]]),
    'I': (0, [[L(0, 0, 0, 80)]]),
    'J': (40, [[L(40, 0, 40, 60), A(20, 60, 20, 20, 0, 180), L(0, 60, 0, 55)]]),
    'K': (48, [[L(0, 0, 0, 80)], [L(48, 0, 0, 52)], [L(17, 33.58, 48, 80)]]),
    'L': (40, [[L(0, 0, 0, 80), L(0, 80, 40, 80)]]),
    'M': (56, [[L(0, 80, 0, 0), L(0, 0, 28, 56), L(28, 56, 56, 0), L(56, 0, 56, 80)]]),
    'N': (48, [[L(0, 80, 0, 0), L(0, 0, 48, 80), L(48, 80, 48, 0)]]),
    'O': (48, [_O]),
    'P': (48, [[L(0, 80, 0, 0), L(0, 0, 27, 0), A(27, 21, 21, 21, -90, 90), L(27, 42, 0, 42)]]),
    'Q': (48, [_O, [L(30, 60, 50, 82)]]),
    'R': (48, [[L(0, 80, 0, 0), L(0, 0, 27, 0), A(27, 21, 21, 21, -90, 90), L(27, 42, 0, 42)], [L(24, 42, 48, 80)]]),
    'S': (48, [[A(24, 19, 22, 19, -28, -270), A(24, 59, 24, 21, -90, 150)]]),
    'T': (48, [[L(0, 0, 48, 0)], [L(24, 0, 24, 80)]]),
    'U': (48, [[L(0, 0, 0, 56), A(24, 56, 24, 24, 180, 0), L(48, 56, 48, 0)]]),
    'V': (48, [[L(0, 0, 24, 80), L(24, 80, 48, 0)]]),
    'W': (64, [[L(0, 0, 16, 80), L(16, 80, 32, 0), L(32, 0, 48, 80), L(48, 80, 64, 0)]]),
    'X': (48, [[L(0, 0, 48, 80)], [L(48, 0, 0, 80)]]),
    'Y': (48, [[L(0, 0, 24, 40), L(24, 40, 48, 0)], [L(24, 40, 24, 80)]]),
    'Z': (48, [[L(0, 0, 48, 0), L(48, 0, 0, 80), L(0, 80, 48, 80)]]),
    'Ø': (48, [_O, [L(-4, 86, 52, -6)]]),
    'Ł': (40, [[L(0, 0, 0, 80), L(0, 80, 40, 80)], [L(-8, 50, 14, 32)]]),
    'Đ': (48, [[L(0, 0, 0, 80)],
               [L(0, 0, 24, 0), A(24, 24, 24, 24, -90, 0), L(48, 24, 48, 56), A(24, 56, 24, 24, 0, 90), L(24, 80, 0, 80)],
               [L(-8, 40, 18, 40)]]),
    ' ': (10, []),
    '-': (24, [[L(0, 44, 24, 44)]]),
    "'": (0, [[L(0, 0, 0, 16)]]),
    '’': (0, [[L(0, 0, 0, 16)]]),
    '.': (0, [[L(0, 77.5, 0, 80)]]),
}
GAP = 16  # letter spacing, 2/10 h


def _mark(m, w, lift=0.0):
    """Accent strokes above a letter of width w (cedilla below), drawn with the same pen.

    `lift` raises the marks above the cap line (bold lettering needs more air between letter and accent)."""
    cx, h = w / 2, min(12.0, 6 + w / 8)
    if m == 'cedilla':
        return [[L(cx, 80, cx + 3, 88), L(cx + 3, 88, cx - 5, 93)]]
    out = []
    if m == 'acute':
        out = [[L(cx - 6, -8, cx + 6, -20)]]
    elif m == 'grave':
        out = [[L(cx + 6, -8, cx - 6, -20)]]
    elif m == 'circumflex':
        out = [[L(cx - h, -8, cx, -20), L(cx, -20, cx + h, -8)]]
    elif m == 'caron':
        out = [[L(cx - h, -20, cx, -8), L(cx, -8, cx + h, -20)]]
    elif m == 'macron':
        out = [[L(cx - h - 2, -14, cx + h + 2, -14)]]
    elif m == 'diaeresis':
        out = [[L(cx - h, -14, cx - h, -13.4)], [L(cx + h, -14, cx + h, -13.4)]]
    elif m == 'tilde':
        out = [[A(cx - 6, -13, 6, 6, 180, 360), A(cx + 6, -13, 6, 6, 180, 0)]]
    elif m == 'ring':
        out = [[A(cx, -15, 6, 6, 90, 450)]]
    if lift:
        out = [[(p[0], p[1], p[2] - lift, p[3], p[4] - lift) if p[0] == 'L' else (p[0], p[1], p[2] - lift) + p[3:] for p in st]
               for st in out]
    return out


def _hershey_glyph(ch):
    """A character with no construction drawing (digits, &, …): futural's strokes, scaled to the cap height."""
    _, _, st = FONT.get(ch, FONT['?'])
    pts = [p for s in st for p in s]
    if not pts:
        return 10, []
    k = 80 / CAP_UNITS
    x0, x1 = min(p[0] for p in pts), max(p[0] for p in pts)
    prims = []
    for s in st:
        seg = [L((a[0] - x0) * k * .85, (a[1] + 12) * k, (b[0] - x0) * k * .85, (b[1] + 12) * k)
               for a, b in zip(s, s[1:]) if a != b]
        if seg:
            prims.append(seg)
    return (x1 - x0) * k * .85, prims


def glyph(ch, lift=0.0):
    """(width, strokes, n_base): strokes[:n_base] are the letter, the rest its accents (raised by `lift`)."""
    if ch in GLYPHS:
        w, st = GLYPHS[ch]
        return w, st, len(st)
    (base, marks), = NP.accents(ch)
    if base in GLYPHS:
        w, st = GLYPHS[base]
        above = [m for m in marks if m != 'cedilla']
        acc = [s for m in marks for s in _mark(m, w, lift + (16 * above.index(m) if m in above else 0))]
        return w, st + acc, len(st)
    w, st = _hershey_glyph(ch)
    return w, st, len(st)


def name_text(text):
    """The name as the construction lettering spells it: capitals, letters with no drawing folded."""
    out = []
    for ch in text.upper():
        (base, _), = NP.accents(ch)
        if ch in GLYPHS or base in GLYPHS:
            out.append(ch)
        else:
            out.append(NP.fold(ch) or '?')
    return ''.join(out)


def prim_points(p, step_deg=3.0):
    if p[0] == 'L':
        return [(p[1], p[2]), (p[3], p[4])]
    _, cx, cy, rx, ry, a0, a1 = p
    n = max(2, int(math.ceil(abs(a1 - a0) / step_deg)))
    return [arc_pt(cx, cy, rx, ry, a0 + (a1 - a0) * i / n) for i in range(n + 1)]


def stroke_points(prims, ox=0.0, oy=0.0, s=1.0, step_deg=3.0):
    pts = []
    for p in prims:
        pp = [(ox + x * s, oy + y * s) for x, y in prim_points(p, step_deg)]
        if pts and math.dist(pts[-1], pp[0]) < 1e-6:
            pp = pp[1:]
        pts += pp
    return pts


def stroke_d(prims, ox=0.0, oy=0.0, s=1.0):
    """SVG path for one stroke, with true arcs."""
    p0 = prim_points(prims[0])[0]
    out = [f'M{f(ox + p0[0] * s)} {f(oy + p0[1] * s)}']
    for p in prims:
        if p[0] == 'L':
            out.append(f'L{f(ox + p[3] * s)} {f(oy + p[4] * s)}')
        else:
            _, cx, cy, rx, ry, a0, a1 = p
            sweep = 1 if a1 > a0 else 0
            parts = max(1, math.ceil(abs(a1 - a0) / 170))
            for i in range(1, parts + 1):
                ex, ey = arc_pt(cx, cy, rx, ry, a0 + (a1 - a0) * i / parts)
                out.append(f'A{f(rx * s)} {f(ry * s)} 0 0 {sweep} {f(ox + ex * s)} {f(oy + ey * s)}')
    return ''.join(out)


def layout_word(word, ox, oy, s=1.0, gap=GAP, lift=0.0):
    """[(letter, x, strokes, circles, n_base)], right edge. Glyph units are scaled by s.

    `circles` are the construction circles of the letter itself (not of its accents).
    """
    placed, x = [], ox
    for ch in word:
        w, strokes, nb = glyph(ch, lift)
        circles = []
        for st in strokes[:nb]:
            for p in st:
                if p[0] == 'A':
                    c = (x + p[1] * s, oy + p[2] * s, p[3] * s, p[4] * s)
                    if c not in circles:
                        circles.append(c)
        placed.append((ch, x, strokes, circles, nb))
        x += (w + gap) * s
    return placed, x - gap * s


def word_width(word, s=1.0, gap=GAP):
    return (sum(glyph(c)[0] for c in word) + gap * (len(word) - 1)) * s if word else 0.0


def ink_extent(placed, oy, s):
    """(top, bottom) of everything a row draws, accents included."""
    ys = [oy + y * s for _, _, strokes, _, _ in placed for st in strokes for p in st for _, y in prim_points(p, 10)]
    return (min(ys), max(ys)) if ys else (oy, oy + 80 * s)


def in_arc(p, ang):
    """Does the arc primitive p pass through the angle `ang` (degrees)?"""
    lo, hi = sorted((p[5], p[6]))
    return any(lo - 1e-6 <= ang + 360 * k <= hi + 1e-6 for k in range(-3, 4))


ARC_ORDER = 'OQGCDBRPSUJ'


def pick_arc(letters, angles=(-38,)):
    """The round letter a detail view shows: (letter, prim, angle) for the first letter in ARC_ORDER whose
    construction arc passes through one of `angles`, else any arc. None when the name has no arcs."""
    best = None
    for rank, want in enumerate(ARC_ORDER):
        for lt in letters:
            ch, x, strokes, circles, nb = lt
            if NP.accents(ch)[0][0] != want:
                continue
            for st in strokes[:nb]:
                for p in st:
                    if p[0] != 'A':
                        continue
                    for a in angles:
                        if in_arc(p, a):
                            return lt, p, a
                    if best is None:
                        best = (lt, p, (p[5] + p[6]) / 2)
    return best


def pick_vertex(letters):
    """For names with no arcs: a corner where two straight segments of one stroke meet, the one nearest a
    right angle (it leaves the most room for its angle dimension).

    Returns (letter, (x, y) in glyph units, direction 1, direction 2, angle in degrees) or None."""
    best = None
    for lt in letters:
        ch, x, strokes, circles, nb = lt
        for st in strokes[:nb]:
            for p, q in zip(st, st[1:]):
                if p[0] != 'L' or q[0] != 'L' or (p[3], p[4]) != (q[1], q[2]):
                    continue
                u = (p[1] - p[3], p[2] - p[4])
                v = (q[3] - q[1], q[4] - q[2])
                nu, nv = math.hypot(*u), math.hypot(*v)
                if nu < 20 or nv < 20:
                    continue
                ang = math.degrees(math.acos(max(-1, min(1, (u[0] * v[0] + u[1] * v[1]) / (nu * nv)))))
                if ang > 150:
                    continue
                if best is None or abs(ang - 80) < abs(best[4] - 80) - 1e-6:
                    best = (lt, (p[3], p[4]), math.degrees(math.atan2(u[1], u[0])), math.degrees(math.atan2(v[1], v[0])), ang)
    return best


def bisector(a1, a2):
    """Unit vector halfway between directions a1 and a2 (degrees)."""
    x = math.cos(math.radians(a1)) + math.cos(math.radians(a2))
    y = math.sin(math.radians(a1)) + math.sin(math.radians(a2))
    n = math.hypot(x, y) or 1.0
    return x / n, y / n


DETAIL_SCALES = (4.0, 3.0, 2.5, 2.0, 1.5, 1.25)


def detail_scale(r_px, dr, k=1.36):
    """The largest standard scale at which a circle of radius r_px still fits a detail view of radius dr."""
    return next((sc for sc in DETAIL_SCALES if dr / sc >= k * r_px), 1.0)


def stems(letters, oy, s):
    """x positions (px) of vertical strokes that stand on the baseline, in reading order."""
    out = []
    for ch, x, strokes, circles, nb in letters:
        for st in strokes[:nb]:
            for p in st:
                if p[0] == 'L' and abs(p[1] - p[3]) < 1e-6 and max(p[2], p[4]) >= 80 - 1e-6 and abs(p[2] - p[4]) >= 40:
                    out.append(x + p[1] * s)
    return out


def scale_label(sc):
    return {4.0: '4 : 1', 3.0: '3 : 1', 2.5: '5 : 2', 2.0: '2 : 1', 1.5: '3 : 2', 1.25: '5 : 4', 1.0: '1 : 1'}.get(sc, f'{num(sc, 2)} : 1')


# --------------------------------------------------------------------------------------------
# Easing and the pen timeline
# --------------------------------------------------------------------------------------------

def cubic_bezier(x1, y1, x2, y2):
    """CSS cubic-bezier timing function: u (time 0..1) -> progress."""
    def bx(t):
        return 3 * (1 - t) ** 2 * t * x1 + 3 * (1 - t) * t * t * x2 + t ** 3

    def by(t):
        return 3 * (1 - t) ** 2 * t * y1 + 3 * (1 - t) * t * t * y2 + t ** 3

    def fn(u):
        if u <= 0:
            return 0.0
        if u >= 1:
            return 1.0
        lo, hi = 0.0, 1.0
        for _ in range(40):
            mid = (lo + hi) / 2
            if bx(mid) < u:
                lo = mid
            else:
                hi = mid
        return by((lo + hi) / 2)
    fn.css = f'cubic-bezier({x1},{y1},{x2},{y2})'
    return fn


class Polyline:
    def __init__(self, pts):
        self.pts = pts
        self.cum = [0.0]
        for a, b in zip(pts, pts[1:]):
            self.cum.append(self.cum[-1] + math.dist(a, b))
        self.length = self.cum[-1]

    def at(self, s):
        if s <= 0:
            return self.pts[0]
        if s >= self.length:
            return self.pts[-1]
        lo, hi = 0, len(self.cum) - 1
        while hi - lo > 1:
            m = (lo + hi) // 2
            if self.cum[m] <= s:
                lo = m
            else:
                hi = m
        a, b = self.pts[lo], self.pts[hi]
        seg = self.cum[hi] - self.cum[lo]
        u = 0 if seg == 0 else (s - self.cum[lo]) / seg
        return a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u


class PenTimeline:
    """Plot strokes one after another.  Records (time, x, y, down) samples and each stroke's timing."""

    def __init__(self, start, t0, v_down=900.0, v_up=1800.0, ease_down=(.4, 0, .6, 1), ease_up=(.55, 0, .45, 1),
                 base_down=.05, base_up=.06, lift=.03):
        self.pos = start
        self.t = t0
        self.v_down, self.v_up = v_down, v_up
        self.e_down = cubic_bezier(*ease_down)
        self.e_up = cubic_bezier(*ease_up)
        self.base_down, self.base_up, self.lift = base_down, base_up, lift
        self.samples = [(t0, start[0], start[1], False)]
        self.strokes = []  # (delay, dur)

    def travel(self, to, speed=None, n=10, pause=None):
        d = math.dist(self.pos, to)
        if d < .3:
            self.pos = to
            return
        pause = self.lift if pause is None else pause
        self.t += pause
        self.samples.append((self.t, self.pos[0], self.pos[1], False))
        dur = self.base_up + d / (speed or self.v_up)
        x0, y0 = self.pos
        for k in range(1, n + 1):
            p = self.e_up(k / n)
            self.samples.append((self.t + dur * k / n, x0 + (to[0] - x0) * p, y0 + (to[1] - y0) * p, False))
        self.t += dur
        self.pos = to

    def dwell(self, dt):
        self.t += dt
        self.samples.append((self.t, self.pos[0], self.pos[1], False))

    def draw(self, pts, speed=None, per=2.5):
        pl = Polyline(pts)
        self.travel(pts[0])
        self.t += self.lift
        self.samples.append((self.t, pts[0][0], pts[0][1], True))
        dur = self.base_down + pl.length / (speed or self.v_down)
        n = max(6, int(pl.length / per))
        n = min(n, 60)
        for k in range(1, n + 1):
            u = k / n
            x, y = pl.at(self.e_down(u) * pl.length)
            self.samples.append((self.t + dur * u, x, y, True))
        self.strokes.append((self.t, dur))
        self.t += dur
        self.pos = pts[-1]
        return self.strokes[-1]

    def down_changes(self):
        """[(time, down)] each time the pen goes up or down."""
        out, cur = [], None
        for (tt, _, _, d) in self.samples:
            if d != cur:
                out.append((tt, d))
                cur = d
        return out


# --------------------------------------------------------------------------------------------
# SVG helpers
# --------------------------------------------------------------------------------------------

def ellipse_d(cx, cy, rx, ry, start=-90):
    p0 = arc_pt(cx, cy, rx, ry, start)
    p1 = arc_pt(cx, cy, rx, ry, start + 180)
    return (f'M{f(p0[0])} {f(p0[1])}A{f(rx)} {f(ry)} 0 1 1 {f(p1[0])} {f(p1[1])}'
            f'A{f(rx)} {f(ry)} 0 1 1 {f(p0[0])} {f(p0[1])}')


def arc_d(cx, cy, r, a0, a1):
    """A circular arc from angle a0 to a1 (degrees, y down), split so no piece is over 170 degrees."""
    p0 = arc_pt(cx, cy, r, r, a0)
    out = [f'M{f(p0[0])} {f(p0[1])}']
    parts = max(1, math.ceil(abs(a1 - a0) / 170))
    for i in range(1, parts + 1):
        p = arc_pt(cx, cy, r, r, a0 + (a1 - a0) * i / parts)
        out.append(f'A{f(r)} {f(r)} 0 0 {1 if a1 > a0 else 0} {f(p[0])} {f(p[1])}')
    return ''.join(out)


def arrowhead(x, y, ang, ln=9.0, half=1.7):
    a = math.radians(ang)
    bx, by = x - ln * math.cos(a), y - ln * math.sin(a)
    px, py = -math.sin(a) * half, math.cos(a) * half
    return f'M{f(x)} {f(y)}L{f(bx + px)} {f(by + py)}L{f(bx - px)} {f(by - py)}Z'


def angle_dim(cx, cy, a1, a2, r, label, cap=9.5):
    """An angular dimension between directions a1 and a2 (degrees) about (cx, cy).

    Returns (arc path, arrowheads path, label polylines)."""
    d = (a2 - a1 + 540) % 360 - 180
    a2 = a1 + d
    arc = arc_d(cx, cy, r, a1, a2)
    sgn = 1 if d > 0 else -1
    p1, p2 = arc_pt(cx, cy, r, r, a1), arc_pt(cx, cy, r, r, a2)
    heads = arrowhead(p1[0], p1[1], a1 - 90 * sgn, 7, 1.5) + arrowhead(p2[0], p2[1], a2 + 90 * sgn, 7, 1.5)
    mid = math.radians(a1 + d / 2)
    lx, ly = cx + (r + 8 + cap * .6) * math.cos(mid), cy + (r + 8 + cap * .6) * math.sin(mid)
    tl, _ = text_strokes(label, lx, ly + cap / 2, cap, .8, 1, 'middle')
    return arc, heads, tl


def anim(d, t, ease=None):
    e = f';--e:{ease}' if ease else ''
    return f'style="--d:{d:.3f}s;--t:{t:.3f}s{e}"'


BASE_CSS = (
    '.d{stroke-dasharray:1 2;animation:draw var(--t,.6s) var(--e,linear) var(--d,0s) both}'
    '@keyframes draw{from{stroke-dashoffset:1.002}to{stroke-dashoffset:0}}'
    '.fi{animation:fade var(--t,.5s) ease-out var(--d,0s) both}'
    '@keyframes fade{from{opacity:0}to{opacity:1}}'
)


def svg_doc(w, h, defs, css, body, title):
    t = NP.esc(title)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {f(w)} {f(h)}" width="100%" role="img" aria-label="{t}">'
            f'<title>{t}</title><defs>{defs}</defs><style>{css}</style>{body}</svg>')


# --------------------------------------------------------------------------------------------
# Paper texture (static raster, embedded once)
# --------------------------------------------------------------------------------------------

def _noise(h, w, sigma, rng, aniso=None):
    n = rng.standard_normal((h, w)).astype(np.float32)
    if aniso:
        n = ndimage.gaussian_filter(n, aniso, mode='wrap')
    else:
        n = ndimage.gaussian_filter(n, sigma, mode='wrap')
    n -= n.mean()
    sd = n.std()
    return n / sd if sd > 0 else n


def webp_uri(rgb, quality=82):
    im = Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), 'RGB')
    buf = io.BytesIO()
    im.save(buf, 'WEBP', quality=quality, method=6)
    return 'data:image/webp;base64,' + base64.b64encode(buf.getvalue()).decode('ascii'), len(buf.getvalue())


def hex_rgb(h):
    h = h.lstrip('#')
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float32)


# --------------------------------------------------------------------------------------------
# CSS keyframe tracks (used instead of SMIL: WebKit runs CSS animations reliably inside <img> SVGs)
# --------------------------------------------------------------------------------------------

_NUM = re.compile(r'-?\d+(?:\.\d+)?')


def lean(frames, tol=.03):
    """The frames without those that the browser's linear interpolation between their neighbours already gives to
    within tol, in each number's own unit (px, deg, scale): the same motion in far fewer keyframes (a straight run
    needs only its ends). Frames that differ in more than their numbers are all kept."""
    if len(frames) < 3 or len({_NUM.sub('#', d) for _, d in frames}) != 1:
        return frames
    vals = [[float(x) for x in _NUM.findall(d)] for _, d in frames]
    keep = [False] * len(frames)
    keep[0] = keep[-1] = True
    todo = [(0, len(frames) - 1)]
    while todo:
        a, b = todo.pop()
        ta, tb = frames[a][0], frames[b][0]
        worst, at = tol, None
        for k in range(a + 1, b):
            u = (frames[k][0] - ta) / (tb - ta) if tb > ta else 0.0
            e = max(abs(va + (vb - va) * u - vk) for va, vb, vk in zip(vals[a], vals[b], vals[k]))
            if e > worst:
                worst, at = e, k
        if at is not None:
            keep[at] = True
            todo += [(a, at), (at, b)]
    return [fr for fr, k in zip(frames, keep) if k]


def css_track(name, frames, timing='linear', t0=None, t1=None):
    """frames: [(time s, css declarations)].  Returns CSS for @keyframes plus the .name animation rule."""
    t0 = frames[0][0] if t0 is None else t0
    t1 = frames[-1][0] if t1 is None else t1
    span = max(t1 - t0, 1e-3)
    if timing == 'linear':
        frames = lean(frames)
    stops, last = [], -1.0
    for tt, decl in frames:
        p = (tt - t0) / span * 100
        if p <= last:
            p = last + .0001
        p = min(p, 100.0)
        if p <= last:
            continue
        last = p
        stops.append(f'{p:.4f}'.rstrip('0').rstrip('.') + f'%{{{decl}}}')
    return (f'@keyframes {name}{{{"".join(stops)}}}'
            f'.{name}{{animation:{name} {span:.3f}s {timing} {t0:.3f}s both}}')


def tr(x, y):
    return f'transform:translate({x:.2f}px,{y:.2f}px)'


def pen_tracks(pen, name, project=lambda x, y: (x, y)):
    """CSS for a pen that follows a PenTimeline: .name moves, .name-dn shows while down, .name-up while up."""
    css = [css_track(name, [(tt, tr(*project(x, y))) for (tt, x, y, _) in pen.samples])]
    ch = pen.down_changes()
    t0, t1 = pen.samples[0][0], pen.samples[-1][0]
    css.append(css_track(f'{name}-dn', [(tt, f'opacity:{1 if d else 0}') for tt, d in ch] + [(t1, 'opacity:0')], 'step-end', t0, t1))
    css.append(css_track(f'{name}-up', [(tt, f'opacity:{0 if d else 1}') for tt, d in ch] + [(t1, 'opacity:1')], 'step-end', t0, t1))
    return ''.join(css)


# --------------------------------------------------------------------------------------------
# Text from the config
# --------------------------------------------------------------------------------------------

def name_rows(name):
    """Two rows (first name / last name) or one, each as the lettering spells it."""
    return [name_text(r) for r in NP.split_two(name)]


def title(cfg):
    parts = [cfg['name'].rstrip('.') + '.']
    for k in ('role', 'before'):
        if cfg[k]:
            parts.append(NP.plain(cfg[k]))
    return ' '.join(parts)


def drawn_by(name):
    w = NP.words(name)
    return (f'{w[0][0]}. {w[-1]}' if len(w) > 1 else w[0]).upper()


def initials(name):
    w = NP.words(name)
    return NP.fold(''.join(x[0] for x in ([w[0], w[-1]] if len(w) > 1 else w[:1]))).upper()


def org(role):
    """'… engineer at Microsoft, …' -> 'MICROSOFT': the capitalised words after ' at ', if any."""
    m = re.search(r"\bat ((?:[A-Z0-9][\w&.'’-]*)(?: (?:[A-Z0-9&][\w&.'’-]*))*)", NP.plain(role))
    return m.group(1).rstrip('.').upper() if m else ''


def dept(role):
    """The emphasised words of the role ('*AI in VS Code*'), if any."""
    em = ' '.join(t.strip() for t, e in NP.spans(role) if e).strip(' .,;:')
    return em.upper()


def fit_cap(text, cap, width, wx=.8, track_ratio=.14, min_cap=5.0):
    """The cap height at which `text` fits in `width` (never above cap); 0 when it would be below min_cap."""
    if not text:
        return 0.0
    w = text_width(text, cap, wx, cap * track_ratio)
    if w <= width:
        return cap
    c = cap * width / w
    return c if c >= min_cap else 0.0


def fit_notes(role, before, width, cap, pitch, b_cap, b_gap, b_pitch, room, wx=.78, track=.16, min_scale=.7):
    """Wrap the role and 'before' lines (in capitals) to `width`, shrinking until they fit in `room`
    (from the first baseline to the last). Returns ([(text, dy, cap, is_role)], height)."""
    role, before = NP.plain(role).upper(), NP.plain(before).upper()
    scale = 1.0
    while True:
        c, bc = cap * scale, b_cap * scale
        out = [(ln, i * pitch * scale, c, True) for i, ln in enumerate(wrap(role, c, width, wx, c * track))]
        y = out[-1][1] + b_gap * scale if out else 0.0
        for j, ln in enumerate(wrap(before, bc, width, wx, bc * track)):
            out.append((ln, y + j * b_pitch * scale, bc, False))
        h = out[-1][1] if out else 0.0
        if h <= room or scale <= min_scale + 1e-9:
            return out, h
        scale = max(min_scale, scale - .04)


def fit_phone(text, width, cap, pitch, room, wx=.8, track=3.0, min_cap=18.0):
    """The role, large, for the phone column: ([(text, dy)], cap, height)."""
    text = NP.plain(text).upper()
    if not text:
        return [], cap, 0.0
    c = cap
    while True:
        lines = wrap(text, c, width, wx, track * c / cap)
        h = (len(lines) - 1) * pitch * c / cap
        if h <= room or c <= min_cap:
            return [(ln, i * pitch * c / cap) for i, ln in enumerate(lines)], c, h
        c = max(min_cap, c - 1)


def title_block(t, bx0, by0, bx1, by1, tbt, cfg, sheet_no, grid_sw=1.1):
    """The ISO title block (lower right): grid, cell labels and values from the config. Returns SVG.

    Sheet n of the series gets drawing number '<initials>-0n' and revision 'A', 'B', 'C'…  Values that don't fit
    their cell are set smaller (with a finer pen), never cut."""
    r1, r2 = by0 + 34, by0 + 60
    grid_d = (f'M{bx0} {by1}V{by0}H{bx1}M{bx0} {r1}H{bx1}M{bx0} {r2}H{bx1}'
              f'M786 {by0}V{r1}M648 {r1}V{r2}M736 {r1}V{by1}M786 {r1}V{by1}')
    out = [f'<path class="d" pathLength="1" {anim(tbt, .9, "ease-in-out")} d="{grid_d}" stroke="{t["ink"]}" stroke-width="{f(grid_sw)}" fill="none"/>']
    labels, values, small = [], [], []

    def cell(lbl, val, x, y, x_end, cap=8.0, vy=22):
        labels.extend(text_strokes(lbl, x + 5, y + 9, 4.7, .8, .9)[0])
        c = fit_cap(val, cap, x_end - x - 9)
        if c >= cap - 1e-9:
            values.extend(text_strokes(val, x + 5, y + vy, c, .8, c * .14)[0])
        elif c:
            small.append((text_strokes(val, x + 5, y + vy, c, .8, c * .14)[0], .95 * c / cap))

    cell('TITLE', 'GITHUB PROFILE', bx0, by0, 786, 11.5, 27)
    cell('DRAWN BY', drawn_by(cfg['name']), bx0, r1, 648)
    cell('ORG.', org(cfg['role']), 648, r1, 736)
    cell('SCALE', '1 : 1', 736, r1, 786)
    cell('SHEET', '1 OF 1', 786, r1, bx1)
    cell('DEPT.', dept(cfg['role']), bx0, r2, 736)
    cell('DWG NO.', f'{initials(cfg["name"])}-{sheet_no:02d}', 736, r2, 786)
    cell('REV.', 'ABCDEFGH'[sheet_no - 1], 786, r2, bx1)
    out.append(f'<path class="fi" {anim(tbt + .45, .5)} d="{poly_d(labels)}" stroke="{t["ink3"]}" stroke-width=".7" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
    out.append(f'<path class="d" pathLength="1" {anim(tbt + .5, 1.0)} d="{poly_d(values)}" stroke="{t["ink"]}" stroke-width=".95" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
    for lines, sw in small:
        out.append(f'<path class="d" pathLength="1" {anim(tbt + .5, 1.0)} d="{poly_d(lines)}" stroke="{t["ink"]}" stroke-width="{f(sw)}" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
    return ''.join(out)


# --------------------------------------------------------------------------------------------
# Link buttons: one small SVG per link and theme, each with a fixed size in px
# --------------------------------------------------------------------------------------------

LINK_MAX_W = 300  # widest a button may be (px)
LINK_STEP, LINK_SPAN = .12, .6  # buttons arrive .12 s apart, the last at most .6 s after the first


def link_delay(t0, i, n):
    """When button i of n starts to arrive, in s after the page loads. GitHub loads every README image at once, so
    the buttons run on the banner's clock: the first at t0 (as the name completes), the others a little after it."""
    return t0 + i * min(LINK_STEP, LINK_SPAN / max(n - 1, 1))


def link_label(label, x, cy, cap, track, room, wx=.8, min_scale=.8):
    """A link's label in capitals, its cap height centred on cy: (polylines, width, cap used).

    A label wider than `room` px is set smaller, down to min_scale of `cap`, then cut short with three dots."""
    s = ' '.join(label.upper().split()) or '?'
    w = text_width(s, cap, wx, track)
    if w > room:
        k = max(min_scale, room / w)
        cap, track = cap * k, track * k
    y = cy + cap / 2
    lines, w = text_strokes(s, x, y, cap, wx, track)
    if w <= room + 1e-6:
        return lines, w, cap
    dots = text_width('...', cap, wx)
    while len(s) > 1 and text_width(s, cap, wx, track) + track + dots > room:
        s = s[:-1].rstrip()
    lines, w = text_strokes(s, x, y, cap, wx, track)
    lines += text_strokes('...', x + w + track, y, cap, wx)[0]
    return lines, w + track + dots, cap


def link_arrow(ax, ay):
    """The '↗' after each label (10 px square, its left end at ax, centred on ay)."""
    return f'M{f(ax)} {f(ay + 5)}L{f(ax + 10)} {f(ay - 5)}M{f(ax + 3)} {f(ay - 5)}H{f(ax + 10)}V{f(ay + 2)}'


def link_doc(w, h, defs, body, label, css=''):
    """A link button as a standalone SVG of w x h px. `css` animates its arrival (fill-mode both, ending in the
    final look); with reduced motion the button shows its final look from the start."""
    t = NP.esc(label)
    style = f'<style>{css}@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}</style>' if css else ''
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
            f'aria-label="{t}"><title>{t}</title>' + (f'<defs>{defs}</defs>' if defs else '') + f'{style}{body}</svg>')
