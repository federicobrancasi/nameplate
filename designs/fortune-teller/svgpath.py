"""Shorter SVG path data: relative commands, rounded coordinates, and (optionally) flattened outlines.

Glyph outlines from fontTools come as absolute M/L/H/V/Q/Z commands with two decimals. Banners are served
uncompressed, so every byte counts: `compact` rewrites them as relative commands with coordinates rounded on
an absolute grid (no drift), and `flatten` turns the curves into a polyline simplified to a tolerance in px.
"""
import re

_TOK = re.compile(r"[MLHVQCZmlhvqcz]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?")


def parse(d):
    """Absolute subpaths: [[('M', (x, y)), ('L', (x, y)), ('Q', (x1, y1, x, y)), ('C', …), …, ('Z',)], …]."""
    toks = _TOK.findall(d)
    out, cur, i = [], None, 0
    x = y = 0.0
    sx = sy = 0.0
    cmd = None
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd in "Zz":
                if cur is not None:
                    cur.append(("Z",))
                x, y = sx, sy
                continue
        n = {"M": 2, "L": 2, "H": 1, "V": 1, "Q": 4, "C": 6}[cmd.upper()]
        v = [float(t) for t in toks[i:i + n]]
        i += n
        rel = cmd.islower()
        C = cmd.upper()
        if C == "H":
            v = [v[0] + (x if rel else 0), y]
            C = "L"
        elif C == "V":
            v = [x, v[0] + (y if rel else 0)]
            C = "L"
        elif rel:
            v = [v[j] + (x if j % 2 == 0 else y) for j in range(len(v))]
        if C == "M":
            cur = [("M", tuple(v))]
            out.append(cur)
            sx, sy = v
            cmd = "l" if rel else "L"
        else:
            cur.append((C, tuple(v)))
        x, y = v[-2], v[-1]
    return out


def num(v, nd):
    s = f"{v:.{nd}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    if s.startswith("0."):
        s = s[1:]
    elif s.startswith("-0."):
        s = "-" + s[2:]
    return s


def _join(nums):
    out = ""
    for s in nums:
        if out and not s.startswith("-") and not (s.startswith(".") and ("." in out.split("-")[-1].split(" ")[-1])):
            out += " "
        out += s
    return out


def emit(subpaths, nd=1):
    """Relative path data with coordinates rounded to nd decimals on the absolute grid."""
    q = 10 ** nd
    r = lambda v: round(v * q) / q  # noqa: E731
    parts = []
    px = py = 0.0
    last = None
    for sp in subpaths:
        sx = sy = None
        for seg in sp:
            if seg[0] == "Z":
                parts.append("z")
                px, py = sx, sy
                last = "z"
                continue
            C, v = seg
            v = [r(t) for t in v]
            if C == "M":
                rel = [v[0] - px, v[1] - py]
                letter = "m" if parts else "M"
                if letter == "M":
                    rel = v
                parts.append(letter + _join([num(t, nd) for t in rel]))
                sx, sy = v
                last = "l" if letter == "m" else None  # after an absolute M, bare pairs would be absolute
            else:
                rel = [v[j] - (px if j % 2 == 0 else py) for j in range(len(v))]
                if C == "L" and abs(rel[1]) < 1e-9:
                    letter, nums = "h", [num(rel[0], nd)]
                elif C == "L" and abs(rel[0]) < 1e-9:
                    letter, nums = "v", [num(rel[1], nd)]
                else:
                    letter, nums = C.lower(), [num(t, nd) for t in rel]
                body = _join(nums)
                if letter == last:
                    parts.append(("" if body.startswith("-") else " ") + body)
                else:
                    parts.append(letter + body)
                last = letter
            px, py = v[-2], v[-1]
    return "".join(parts)


def _flat_points(sp, steps=6):
    pts = []
    for seg in sp:
        if seg[0] == "Z":
            continue
        C, v = seg
        if C in ("M", "L"):
            pts.append((v[0], v[1]))
        elif C == "Q":
            x0, y0 = pts[-1]
            for k in range(1, steps + 1):
                t = k / steps
                a, b, c = (1 - t) ** 2, 2 * (1 - t) * t, t * t
                pts.append((a * x0 + b * v[0] + c * v[2], a * y0 + b * v[1] + c * v[3]))
        elif C == "C":
            x0, y0 = pts[-1]
            for k in range(1, steps + 1):
                t = k / steps
                a, b, c, e = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
                pts.append((a * x0 + b * v[0] + c * v[2] + e * v[4], a * y0 + b * v[1] + c * v[3] + e * v[5]))
    return pts


def _dp(pts, eps):
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        (x0, y0), (x1, y1) = pts[i], pts[j]
        dx, dy = x1 - x0, y1 - y0
        L2 = dx * dx + dy * dy
        best, bi = -1.0, -1
        for k in range(i + 1, j):
            px, py = pts[k]
            if L2 == 0:
                dist = ((px - x0) ** 2 + (py - y0) ** 2) ** 0.5
            else:
                t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / L2))
                dist = ((px - x0 - t * dx) ** 2 + (py - y0 - t * dy) ** 2) ** 0.5
            if dist > best:
                best, bi = dist, k
        if best > eps:
            keep[bi] = True
            stack += [(i, bi), (bi, j)]
    return [p for p, k in zip(pts, keep) if k]


def flatten(d, eps=0.12, nd=1):
    """Curves to a polyline within eps px, as compact relative path data."""
    out = []
    for sp in parse(d):
        pts = _flat_points(sp)
        if len(pts) > 2 and pts[0] == pts[-1]:
            pts = pts[:-1]
        pts = _dp(pts + [pts[0]], eps)[:-1] if len(pts) > 2 else pts
        seg = [("M", pts[0])] + [("L", p) for p in pts[1:]] + [("Z",)]
        out.append(seg)
    return emit(out, nd)


def compact(d, nd=1):
    return emit(parse(d), nd)


def transform(d, fn):
    """Apply fn((x, y)) -> (x, y) to every point (an affine fn keeps curves exact)."""
    out = []
    for sp in parse(d):
        nsp = []
        for seg in sp:
            if seg[0] == "Z":
                nsp.append(seg)
                continue
            C, v = seg
            nv = []
            for j in range(0, len(v), 2):
                nv += list(fn((v[j], v[j + 1])))
            nsp.append((C, tuple(nv)))
        out.append(nsp)
    return out
