"""Hershey single-stroke fonts (fonts/hershey/*.jhf, see fonts/hershey/LICENCE.txt).

    import hershey
    g = hershey.load("scripts")                       # or "futural"
    strokes, dots, width = hershey.word(g, "Zoë")      # font units, y down, baseline at y = 9

The .jhf fonts cover ASCII only. Letters with accents are drawn as the base letter plus pen strokes for the
accent (é, è, ê, ë, ñ, å, č, ç, ā …), so names keep their accents; other characters fall back to nameplate.fold().
"""
import math
import os

from nameplate import FONTS, accents, fold

# Vertical metrics shared by the Hershey fonts used here (font units, y down).
BASELINE = 9
X_TOP = 0      # top of lowercase letters
CAP_TOP = -12  # top of capitals and ascenders


def load(name):
    glyphs = {}
    with open(os.path.join(FONTS, "hershey", name + ".jhf")) as f:
        lines = [l.rstrip("\n") for l in f if l.strip()]
    for i, line in enumerate(lines):
        nverts = int(line[5:8])
        left = ord(line[8]) - ord("R")
        right = ord(line[9]) - ord("R")
        data = line[10:]
        strokes, cur = [], []
        for j in range(nverts - 1):
            pair = data[2 * j: 2 * j + 2]
            if pair == " R":
                if len(cur) > 1:
                    strokes.append(cur)
                cur = []
                continue
            cur.append((ord(pair[0]) - ord("R"), ord(pair[1]) - ord("R")))
        if cur:
            strokes.append(cur)
        glyphs[chr(32 + i)] = (left, right, strokes)
    return glyphs


def _accent(mark, cx, top, slant):
    """Strokes (and dots) for one accent mark centred at cx, sitting just above `top` (y down)."""
    def p(x, y):  # follow the font's slant: higher points lean right
        return (cx + x + slant * (top - y), y)
    t = top - 2.0
    if mark == "acute":
        return [[p(-1.0, t), p(2.2, t - 3.2)]], []
    if mark == "grave":
        return [[p(1.0, t), p(-2.2, t - 3.2)]], []
    if mark == "circumflex":
        return [[p(-2.6, t), p(0, t - 3.0), p(2.6, t)]], []
    if mark == "caron":
        return [[p(-2.6, t - 3.0), p(0, t), p(2.6, t - 3.0)]], []
    if mark == "macron":
        return [[p(-2.8, t - 1.4), p(2.8, t - 1.4)]], []
    if mark == "tilde":
        return [[p(-3.2, t - 0.6), p(-1.6, t - 2.4), p(0, t - 1.5), p(1.6, t - 0.6), p(3.2, t - 2.4)]], []
    if mark == "ring":
        r = 1.6
        return [[p(r * math.cos(a), t - 1.6 + r * math.sin(a)) for a in [i * math.pi / 6 for i in range(13)]]], []
    if mark == "diaeresis":
        return [], [p(-2.0, t - 1.2), p(2.0, t - 1.2)]
    if mark == "cedilla":
        return [[(cx, BASELINE), (cx + 1.2, BASELINE + 2.2), (cx - 1.4, BASELINE + 4.4)]], []
    return [], []


def word(glyphs, text, slant=0.0, tracking=0.0, small_dot=4.0):
    """Lay out `text` in the order a hand writes it.

    Returns (strokes, dots, width): strokes are lists of (x, y); dots are (x, y) points to draw as round
    dots (the dots of i and j, and of diaeresis accents). `slant` (x per unit up) tilts accents to match
    script fonts (about 0.25 for "scripts").
    """
    strokes, dots = [], []
    items = []
    for ch in text:
        (base, marks), = accents(ch)
        if base in glyphs:
            items.append((base, marks))
        else:
            items += [(c if c in glyphs else "?", []) for c in (fold(ch) or "?")]
    x = 0.0
    for base, marks in items:
        left, right, st = glyphs[base]
        xs_all = []
        for s in st:
            pts = [(px - left + x, py) for px, py in s]
            xs = [q[0] for q in pts]
            ys = [q[1] for q in pts]
            xs_all += xs
            if base in "ij" and max(xs) - min(xs) < small_dot and max(ys) - min(ys) < small_dot:
                if not marks:  # an accent replaces the dot of i and j
                    dots.append((sum(xs) / len(xs), sum(ys) / len(ys)))
            else:
                strokes.append(pts)
        if marks:
            cx = (min(xs_all) + max(xs_all)) / 2 if xs_all else x + (right - left) / 2
            top = CAP_TOP if (base.isupper() or base in "bdfhklt") else X_TOP
            for m in marks:
                s2, d2 = _accent(m, cx, top, slant)
                strokes += s2
                dots += d2
                top -= 4.0
        x += right - left + tracking
    return strokes, dots, x - tracking if text else 0.0
