"""A 14-segment alphanumeric display font (the kind on late-80s pinball machines), as SVG paths.

    for code in cells("BRANCA.SI"): glyph_d(code, 24, 40)   # lit segments per cell, slanted like the real tubes
    glyph_d(None, 24, 40)                                     # all segments (for the faint unlit ones)

Segments: a top, b/c right, d bottom, e/f left, g1/g2 middle halves, h/j upper diagonals, i/l centre
verticals, k/m lower diagonals, plus dp (a dot) and cm (a comma).
"""
import math

CHARS = {
    "A": "abcefg1g2", "B": "abcdg2il", "C": "adef", "D": "abcdil", "E": "adefg1", "F": "aefg1", "G": "acdefg2",
    "H": "bcefg1g2", "I": "adil", "J": "bcde", "K": "efg1jk", "L": "def", "M": "bcefhj", "N": "bcefhk",
    "O": "abcdef", "P": "abefg1g2", "Q": "abcdefk", "R": "abefg1g2k", "S": "acdfg1g2", "T": "ail", "U": "bcdef",
    "V": "efjm", "W": "bcefkm", "X": "hjkm", "Y": "hjl", "Z": "adjm",
    "0": "abcdefjm", "1": "bcj", "2": "abdeg1g2", "3": "abcdg2", "4": "bcfg1g2", "5": "adfg1k", "6": "acdefg1g2",
    "7": "abc", "8": "abcdefg1g2", "9": "abcdfg1g2",
    "-": "g1g2", "+": "g1g2il", "*": "g1g2hijklm", "/": "jm", "\\": "hk", "_": "d", "=": "dg1g2", "'": "j", "\"": "fi",
    "(": "jk", ")": "hm", "<": "jk", ">": "hm", "?": "abg2l", "!": "bcdp", ".": "dp", ",": "cm", ":": "il", ";": "icm",
    "&": "acdeghjm", "@": "abdefg2i", "#": "bcdg1g2il", "%": "cfg1g2jm", "$": "acdfg1g2il",
}
SEGS = ["a", "b", "c", "d", "e", "f", "g1", "g2", "h", "i", "j", "k", "l", "m", "dp", "cm"]


def parse(code):
    out, i = [], 0
    while i < len(code):
        for s in ("g1", "g2", "dp", "cm"):
            if code.startswith(s, i):
                out.append(s)
                i += 2
                break
        else:
            out.append(code[i])
            i += 1
    return out


def cells(text):
    """The display cells for `text`: one segment code per character cell ("" is blank). As on the real
    displays, a full stop or comma lights the dot or comma of the cell before it instead of taking a cell."""
    out = []
    for ch in text:
        code = CHARS.get(ch.upper(), "") if ch.strip() else ""
        if ch in ".," and out and out[-1] and "dp" not in out[-1] and "cm" not in out[-1]:
            out[-1] += "dp" if ch == "." else "cm"
            continue
        out.append(code)
    return out


def _fmt(v):
    s = "%.2f" % v
    s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def segment_polys(w, h, thick=None, slant=0.1):
    t = thick or w * 0.13
    g = t * 0.32           # gap between segments
    ht = t / 2
    ym = h / 2
    xm = w / 2

    def hbar(x0, x1, y):
        x0, x1 = x0 + g + ht * 0.2, x1 - g - ht * 0.2
        return [(x0, y), (x0 + ht, y - ht), (x1 - ht, y - ht), (x1, y), (x1 - ht, y + ht), (x0 + ht, y + ht)]

    def vbar(x, y0, y1):
        y0, y1 = y0 + g + ht * 0.2, y1 - g - ht * 0.2
        return [(x, y0), (x + ht, y0 + ht), (x + ht, y1 - ht), (x, y1), (x - ht, y1 - ht), (x - ht, y0 + ht)]

    def diag(x0, y0, x1, y1):
        # a bar from an outer corner to the centre, filling the box between the bars around it, cut square
        # at both ends (as on the real tubes)
        sx, sy = (1 if x1 > x0 else -1), (1 if y1 > y0 else -1)
        th = math.atan2(abs(y1 - y0), abs(x1 - x0))
        wd = t * 0.78
        dw = min(abs(x1 - x0) * 0.45, wd / math.sin(th))
        dh = min(abs(y1 - y0) * 0.45, wd / math.cos(th))
        return [(x0, y0), (x0 + sx * dw, y0), (x1, y1 - sy * dh), (x1, y1), (x1 - sx * dw, y1), (x0, y0 + sy * dh)]

    o = ht + g + t * 0.15   # inner edge of a bar, plus a hair
    xl0, xl1, xr0, xr1 = o, xm - o, xm + o, w - o
    yt0, yt1, yb0, yb1 = o, ym - o, ym + o, h - o

    polys = {
        "a": hbar(0, w, 0), "d": hbar(0, w, h), "g1": hbar(0, xm, ym), "g2": hbar(xm, w, ym),
        "f": vbar(0, 0, ym), "e": vbar(0, ym, h), "b": vbar(w, 0, ym), "c": vbar(w, ym, h),
        "i": vbar(xm, 0, ym), "l": vbar(xm, ym, h),
        "h": diag(xl0, yt0, xl1, yt1), "j": diag(xr1, yt0, xr0, yt1), "m": diag(xl0, yb1, xl1, yb0), "k": diag(xr1, yb1, xr0, yb0),
        "dp": [(w + t * 0.9, h - t * 0.6), (w + t * 1.9, h - t * 0.6), (w + t * 1.9, h + t * 0.5), (w + t * 0.9, h + t * 0.5)],
        "cm": [(w + t * 0.9, h - t * 0.6), (w + t * 1.9, h - t * 0.6), (w + t * 1.9, h + t * 0.4), (w + t * 0.6, h + t * 1.8), (w + t * 0.9, h + t * 0.5)],
    }
    out = {}
    for k, pts in polys.items():
        out[k] = [(x + slant * (h - y), y) for x, y in pts]
    return out


def glyph_d(code, w, h, thick=None, slant=0.1):
    """The lit segments of a cell code (from cells()) as one path; None draws every segment but the comma."""
    polys = segment_polys(w, h, thick, slant)
    segs = [s for s in SEGS if s != "cm"] if code is None else parse(code)
    parts = []
    for s in segs:
        pts = polys[s]
        parts.append("M" + "L".join(f"{_fmt(x)} {_fmt(y)}" for x, y in pts) + "Z")
    return "".join(parts)
