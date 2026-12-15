#!/usr/bin/env python3
"""Shadow Box: a name cut through a stack of coloured paper sheets, like a kirigami lightbox.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs shadow-box

Six sheets of paper lie under the page. The deepest one has the letters cut through it; every sheet above it
has a wider, rounder opening (the letters' outline grown by one more step), and the page itself has the
widest. So terraces step down towards the name, each a different colour, and every sheet casts a soft
shadow on the next. In light the stack is lit from the front (deeper is darker, the letters are a dark
hole); in dark it is a lightbox lit from behind (deeper is brighter, the letters glow). The box slowly turns:
every sheet slides by its depth, so the terraces open on one side and close on the other.

The openings are offset curves of the name: the glyph outlines are rasterised, turned into a signed distance
field, and each level is traced with marching squares into a vector path. Pure vector SVG, CSS keyframes.
Needs numpy, scipy, scikit-image, fontTools and uharfbuzz.
"""
import math
import os
import re
import sys

import numpy as np
from scipy import ndimage
from skimage import measure

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nameplate as NP
from nptext import fit, rich_lines, text_path

CFG = NP.config()
NAME = CFG["name"]

W = 846
SHEETS = 6            # paper sheets under the page; the last one has the letters cut through it
STEP = 7.0            # terrace width, px: each opening is the one below grown by this much
ROUND = 1.0           # wider openings are also rounded off by this times their distance (fills the gaps)
SS = 4                # raster supersampling for the distance field
MAXSIZE = 168.0       # name size, px, when it fits
LEAD, GAP = 1.12, 0.2  # least line distance and least clear gap between the two lines' ink, x cap height
SH_OFF, SH_STEPS = 3.2, 5   # shadow reach (px, down-right) and how many offset copies make its soft edge
LOOP = 14             # seconds per turn of the box
SWAY = 0.95           # px of parallax per sheet of depth
PEEL0, PEEL_STEP, PEEL_T = 0.35, 0.2, 0.32   # light: when the first cut-out comes away, the stagger, each fade

NFONT = NP.font("Fraunces", "Fraunces[SOFT,WONK,opsz,wght].ttf")
NVAR = {"opsz": 144, "wght": 900, "SOFT": 100, "WONK": 0}
TFONT = NP.font("Manrope", "Manrope[wght].ttf")


def _lin(c):
    c = c / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _oklab(hexc):
    r, g, b = _lin(np.array([int(hexc[i:i + 2], 16) for i in (1, 3, 5)], dtype=float))
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s_ = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return np.array([0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s_,
                     1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s_,
                     0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s_])


def _hex(lab):
    L, a, b = lab
    l, m, s_ = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3, (L - 0.1055613458 * a - 0.0638541728 * b) ** 3, \
        (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    rgb = np.array([4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s_,
                    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s_,
                    -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s_])
    rgb = np.clip(rgb, 0, 1)
    rgb = np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - 0.055)
    return "#" + "".join(f"{int(round(v * 255)):02x}" for v in rgb)


def ramp(keys, n):
    """n colours spread along the key colours (OKLab)."""
    labs = [_oklab(k) for k in keys]
    out = []
    for i in range(n):
        t = i / (n - 1) * (len(keys) - 1) if n > 1 else 0
        k = min(int(t), len(keys) - 2)
        f = t - k
        out.append(_hex(labs[k] * (1 - f) + labs[k + 1] * f))
    return out


THEMES = {
    # light: lit from the front, so each sheet down is a deeper colour and the letters are the darkest hole.
    "light": {
        "sheets": ramp(["#fbe3d2", "#f4b08f", "#e66d5a", "#b8324a"], SHEETS),
        "floor": "#2a1029", "floor2": "#3d1636",
        "shadow": "#5a1a1a", "shadow_a": 0.42,
        "edge": "#fff6ee", "edge_a": 0.55,
        "grain": 0.035, "peel": True,
        "role": "#2a1029", "emph": "#c43a46", "before": "#8a5a52", "label": "#2a1029", "btn_sh": 0.22,
    },
    # dark: a lightbox lit from behind, so each sheet down lets more light through and the letters glow.
    "dark": {
        "sheets": ramp(["#1d1a3d", "#4a2466", "#a8366f", "#f2775a"], SHEETS),
        "floor": "#fff4d6", "floor2": "#ffcf7a",
        "shadow": "#05030a", "shadow_a": 0.46,
        "edge": "#ffd9b0", "edge_a": 0.30,
        "grain": 0.042, "bloom": 0.35, "off": "#4a3038",
        "role": "#f6e7cf", "emph": "#ff9a6a", "before": "#a98fa3", "label": "#fff1d6", "btn_sh": 0.5,
    },
}

# ---------------------------------------------------------------- paths

_TOK = re.compile(r"[MLHVQCZmlhvqcz]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?")


def parse_path(d):
    """Absolute M/L/H/V/Q/C/Z path data (as fontTools' SVGPathPen writes it) -> [(start, [segment, …]), …],
    segments ('L', p), ('Q', c, p) or ('C', c1, c2, p)."""
    toks = _TOK.findall(d)
    i, cmd = 0, None
    contours, cur, start, pos = [], None, None, (0.0, 0.0)

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t
            i += 1
            if cmd in "Zz":
                if cur is not None:
                    contours.append((start, cur))
                cur = None
                pos = start
                continue
        if cmd == "M":
            if cur is not None:
                contours.append((start, cur))
            pos = (num(), num())
            start, cur = pos, []
            cmd = "L"
        elif cmd == "L":
            pos = (num(), num())
            cur.append(("L", pos))
        elif cmd == "H":
            pos = (num(), pos[1])
            cur.append(("L", pos))
        elif cmd == "V":
            pos = (pos[0], num())
            cur.append(("L", pos))
        elif cmd == "Q":
            c = (num(), num())
            pos = (num(), num())
            cur.append(("Q", c, pos))
        elif cmd == "C":
            c1 = (num(), num())
            c2 = (num(), num())
            pos = (num(), num())
            cur.append(("C", c1, c2, pos))
        else:
            raise ValueError(f"unsupported path command {cmd}")
    if cur:
        contours.append((start, cur))
    return contours


def shift(contours, dx, dy):
    def m(p):
        return (p[0] + dx, p[1] + dy)
    return [(m(s), [(seg[0],) + tuple(m(p) for p in seg[1:]) for seg in segs]) for s, segs in contours]


def flatten(contours, n_q=8, n_c=12):
    """Contours -> closed polylines (numpy arrays of points)."""
    out = []
    for s, segs in contours:
        pts, p0 = [s], s
        for seg in segs:
            if seg[0] == "L":
                pts.append(seg[1])
            elif seg[0] == "Q":
                c, p = seg[1], seg[2]
                for k in range(1, n_q + 1):
                    t = k / n_q
                    a, b, cc = (1 - t) ** 2, 2 * (1 - t) * t, t * t
                    pts.append((a * p0[0] + b * c[0] + cc * p[0], a * p0[1] + b * c[1] + cc * p[1]))
            else:
                c1, c2, p = seg[1], seg[2], seg[3]
                for k in range(1, n_c + 1):
                    t = k / n_c
                    a, b, cc, dd = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
                    pts.append((a * p0[0] + b * c1[0] + cc * c2[0] + dd * p[0],
                                a * p0[1] + b * c1[1] + cc * c2[1] + dd * p[1]))
            p0 = seg[-1]
        out.append(np.array(pts, dtype=float))
    return out


def num(v, nd=1):
    s = f"{v:.{nd}f}".rstrip("0").rstrip(".")
    if s.startswith("0."):
        s = s[1:]
    elif s.startswith("-0."):
        s = "-" + s[2:]
    return "0" if s in ("", "-0", "-") else s


def join_nums(vals):
    out, prev = [], None
    for v in vals:
        if prev is not None and not (v[0] == "-" or (v[0] == "." and "." in prev)):
            out.append(" ")
        out.append(v)
        prev = v
    return "".join(out)


def emit(contours, nd=1):
    """Contours -> compact relative SVG path data."""
    q = 10 ** nd
    parts, cx, cy = [], 0, 0
    for s, segs in contours:
        sx, sy = round(s[0] * q), round(s[1] * q)
        if parts:
            parts.append("m" + join_nums([num((sx - cx) / q, nd), num((sy - cy) / q, nd)]))
        else:
            parts.append("M" + join_nums([num(sx / q, nd), num(sy / q, nd)]))
        cx, cy = sx, sy
        for seg in segs:
            pts = [(round(p[0] * q), round(p[1] * q)) for p in seg[1:]]
            rel = []
            for p in pts:
                rel += [num((p[0] - cx) / q, nd), num((p[1] - cy) / q, nd)]
            parts.append(seg[0].lower() + join_nums(rel))
            cx, cy = pts[-1]
        parts.append("z")
        cx, cy = sx, sy
    return "".join(parts)


def emit_poly(polys, nd=1):
    """Closed polylines -> compact relative path data."""
    q = 10 ** nd
    parts, cx, cy = [], 0, 0
    for poly in polys:
        ip = np.round(poly * q).astype(int)
        keep = [0] + [k for k in range(1, len(ip)) if (ip[k] != ip[k - 1]).any()]
        ip = ip[keep]
        if len(ip) < 3:
            continue
        s = ip[0]
        if parts:
            head = "m" + join_nums([num((s[0] - cx) / q, nd), num((s[1] - cy) / q, nd)])
        else:
            head = "M" + join_nums([num(s[0] / q, nd), num(s[1] / q, nd)])
        d = np.diff(ip, axis=0)
        parts.append(head + "l" + join_nums([num(v / q, nd) for v in d.ravel()]) + "z")
        cx, cy = s
    return "".join(parts)


# ---------------------------------------------------------------- distance field and contours

def raster_nonzero(polys, x0, y0, w, h):
    """Polylines (unit coords) -> boolean mask (h, w) at SS px per unit, nonzero winding rule."""
    diff = np.zeros((h, w + 1), dtype=np.int32)
    for poly in polys:
        p = (poly - [x0, y0]) * SS
        a, b = p, np.roll(p, -1, axis=0)
        ya, yb = a[:, 1], b[:, 1]
        lo, hi = np.minimum(ya, yb), np.maximum(ya, yb)
        r0 = np.ceil(lo - 0.5).astype(int)
        r1 = np.ceil(hi - 0.5).astype(int)   # rows r with lo <= r + .5 < hi
        n = np.maximum(r1 - r0, 0)
        if n.sum() == 0:
            continue
        e = np.repeat(np.arange(len(p)), n)
        rows = np.concatenate([np.arange(s, s + k) for s, k in zip(r0, n) if k > 0])
        t = (rows + 0.5 - ya[e]) / (yb[e] - ya[e])
        xc = a[e, 0] + t * (b[e, 0] - a[e, 0])
        cols = np.clip(np.ceil(xc - 0.5).astype(int), 0, w)
        dirs = np.where(yb[e] > ya[e], 1, -1)
        ok = (rows >= 0) & (rows < h)
        np.add.at(diff, (rows[ok], cols[ok]), dirs[ok])
    return np.cumsum(diff, axis=1)[:, :w] != 0


def rdp(pts, eps):
    """Ramer-Douglas-Peucker on an open polyline."""
    keep = np.zeros(len(pts), dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        if j - i < 2:
            continue
        a, b = pts[i], pts[j]
        ab = b - a
        L = math.hypot(ab[0], ab[1])
        seg = pts[i + 1:j] - a
        dist = np.hypot(seg[:, 0], seg[:, 1]) if L < 1e-9 else np.abs(ab[0] * seg[:, 1] - ab[1] * seg[:, 0]) / L
        m = int(np.argmax(dist))
        if dist[m] > eps:
            k = i + 1 + m
            keep[k] = True
            stack += [(i, k), (k, j)]
    return pts[keep]


def simplify_closed(poly, eps):
    far = int(np.argmax(np.hypot(*(poly - poly[0]).T)))
    a = rdp(poly[:far + 1], eps)
    b = rdp(np.vstack([poly[far:], poly[:1]]), eps)
    return np.vstack([a[:-1], b[:-1]])


def smooth(poly, n=1):
    for _ in range(n):
        poly = (np.roll(poly, 1, axis=0) + 2 * poly + np.roll(poly, -1, axis=0)) / 4
    return poly


def area(poly):
    x, y = poly[:, 0], poly[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def offsets(polys, levels, box):
    """Outlines of the shape `polys` (nonzero) grown by each (distance, rounding) in `levels` (units): the shape
    is grown by distance + rounding and shrunk back by rounding, so wide levels also fill the gaps between
    letters and lines and come out as calmer, rounder shapes."""
    x0, y0, x1, y1 = box
    w, h = int(math.ceil((x1 - x0) * SS)), int(math.ceil((y1 - y0) * SS))
    mask = raster_nonzero(polys, x0, y0, w, h)
    sdf = (ndimage.distance_transform_edt(~mask) - ndimage.distance_transform_edt(mask)) / SS
    out = [mask]
    for lv, r in levels:
        if r > 0:
            grown = sdf < lv + r
            field = (ndimage.distance_transform_edt(~grown) - ndimage.distance_transform_edt(grown)) / SS
            at = -r
        else:
            field, at = sdf, lv
        field = np.pad(field, 1, constant_values=1e6)
        loops = []
        for lp in measure.find_contours(field, at):
            p = (lp[:, ::-1] - 1 + 0.5) / SS + [x0, y0]
            if np.hypot(*(p[0] - p[-1])) < 1e-6:
                p = p[:-1]
            if len(p) > 3 and abs(area(p)) >= 2.0:
                loops.append(p)
        # Paper islands left inside counters would float as odd little lenses: drop them, so only the letter
        # sheet keeps its counters.
        sign = np.sign(area(max(loops, key=lambda p: abs(area(p)))))
        out.append([simplify_closed(smooth(p, 2), 0.11) for p in loops
                    if np.sign(area(p)) == sign])
    return out[1:], out[0]


# ---------------------------------------------------------------- layout

def ink_rows(contours):
    pts = np.vstack(flatten(contours))
    return pts[:, 1].min(), pts[:, 1].max()


def name_shapes(size):
    """The name in two lines (or one), centred on x = 0, the first line's baseline at y = 0.
    Lines sit as close as their ink allows: a clear gap of GAP x cap height between them."""
    lines = NP.split_two(NAME)
    ref = text_path(NFONT, "H", size, variations=NVAR)[0]
    cap = -ink_rows(parse_path(ref))[0] if ref else size * 0.7
    contours, y = [], 0.0
    prev_bottom = None
    for line in lines:
        d, w, _, _ = text_path(NFONT, line, size, variations=NVAR)
        c = parse_path(d)
        if not c:
            continue
        top, bottom = ink_rows(c)
        if prev_bottom is not None:
            y += max(cap * LEAD, prev_bottom - top + GAP * cap)
        contours += shift(c, -w / 2, y)
        prev_bottom = bottom
    return contours, cap


TVAR = {False: {"wght": 600}, True: {"wght": 760}}


def text_runs(text, size, max_w, emph_ok=True):
    """Word-wrapped lines, balanced: the narrowest width that still needs no more lines than max_w does."""
    runs = NP.spans(text) if emph_ok else [(NP.plain(text), False)]
    fonts = {False: TFONT, True: TFONT}
    best = rich_lines(runs, fonts, size, max_w, variations=TVAR)
    lo, hi = max_w * 0.4, max_w
    for _ in range(14):
        mid = (lo + hi) / 2
        trial = rich_lines(runs, fonts, size, mid, variations=TVAR)
        if len(trial) <= len(best) and max(w for _, w in trial) <= mid + 0.01:
            hi = mid
        else:
            lo = mid
    return rich_lines(runs, fonts, size, hi, variations=TVAR)


def runs_contours(line, size, x, y):
    """One rich line -> [(contours, emphasised)] with the baseline at y, starting at x."""
    out = []
    for t, e in line:
        d, w, _, _ = text_path(TFONT, t, size, variations=TVAR[e])
        if d:
            out.append((shift(parse_path(d), x, y), e))
        x += w
    return out


def text_block(rs, bs, maxw):
    """Role and before lines, centred on x = W/2, the first line's cap top at y = 0. Returns (items, height)."""
    items, y = [], 0.0
    if CFG["role"]:
        for i, (line, w) in enumerate(text_runs(CFG["role"], rs, maxw)):
            y += rs * (0.72 if i == 0 else 1.32)
            items.append(("role", runs_contours(line, rs, W / 2 - w / 2, y)))
    if CFG["before"]:
        for i, (line, w) in enumerate(text_runs(CFG["before"], bs, maxw, emph_ok=False)):
            y += bs * (1.6 if i == 0 and items else 0.72 if i == 0 else 1.34)
            items.append(("before", runs_contours(line, bs, W / 2 - w / 2, y)))
    return items, (y + (bs if CFG["before"] else rs) * 0.24) if items else 0.0


def layout():
    max_out = SHEETS * STEP
    margin = 3.0
    room = W - 2 * (max_out + margin + 6)
    size = MAXSIZE
    for ln in NP.split_two(NAME):
        size = min(size, fit(NFONT, ln, size, room, variations=NVAR))
    contours, cap = name_shapes(size)
    top, bottom = ink_rows(contours)
    contours = shift(contours, W / 2, margin + max_out - top)
    well = (margin, margin + max_out * 2 + bottom - top)
    desk, hd = text_block(17.5, 14.5, 720.0)
    gap, gap_p, pad = 20.0, 24.0, 3.0
    H = math.ceil(well[1] + (gap + hd if desk else 0) + pad)
    # On a phone the banner is shown at ~0.4x: the text gets bigger and the name zooms out to make room.
    # A long role is set a little smaller rather than shrinking the name too far.
    best = None
    for rs in (31.0, 29.0, 27.0):
        phone, hp = text_block(rs, rs * 0.84, 790.0)
        p_top = H - pad - hp
        room_p = (p_top - gap_p if phone else H - pad) - margin
        z = min(1.0, room_p / (well[1] - well[0]))
        if best is None or z > best[2] + 0.01:
            best = (phone, p_top, z)
        if z >= 0.75:
            break
    phone, p_top, z = best
    return {"name": contours, "size": size, "cap": cap, "H": H, "well": well, "max_out": max_out,
            "desk": (desk, well[1] + gap), "phone": (phone, p_top), "zoom": z, "margin": margin}


# ---------------------------------------------------------------- paper grain

def grain_uri(alpha):
    """A seamless 128 px tile of paper grain (fine tooth, a few fibres, soft clouding) as a WebP data URI:
    white and black specks with low alpha."""
    import base64
    import io

    from PIL import Image

    n = 128
    rng = np.random.default_rng(11)
    fy, fx = np.meshgrid(np.fft.fftfreq(n), np.fft.fftfreq(n), indexing="ij")

    def filt(k):
        v = np.real(np.fft.ifft2(np.fft.fft2(rng.standard_normal((n, n))) * k))
        return v / v.std()

    fine = filt(np.exp(-(fx ** 2 + fy ** 2) / (2 * 0.2 ** 2)))
    fib = 0
    for a in rng.uniform(0, math.pi, 7):
        u, v = fx * math.cos(a) + fy * math.sin(a), -fx * math.sin(a) + fy * math.cos(a)
        fib = fib + filt(np.exp(-(u ** 2 / (2 * 0.01 ** 2) + v ** 2 / (2 * 0.12 ** 2))))
    cloud = filt(np.exp(-(fx ** 2 + fy ** 2) / (2 * 0.025 ** 2)))
    t = 0.7 * fine + 0.5 * fib / fib.std() + 0.25 * cloud
    t = t / t.std()
    a = np.clip(np.abs(t) * alpha * 255, 0, 255).astype(np.uint8)
    rgb = np.where(t[..., None] > 0, 255, 0).astype(np.uint8).repeat(3, axis=2)
    img = Image.fromarray(np.dstack([rgb, a]), "RGBA")
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=60, method=6)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


def bloom_image(mask, box, colour, opacity, sigma=7.0, scale=0.25):
    """The lamp's glow around the letters, pre-blurred into a small WebP so nothing is blurred at view time.
    Returns an <image> element."""
    import base64
    import io

    from PIL import Image

    f = int(round(SS / scale))
    h, w = (mask.shape[0] // f) * f, (mask.shape[1] // f) * f
    cov = mask[:h, :w].reshape(h // f, f, w // f, f).mean(axis=(1, 3))
    a = ndimage.gaussian_filter(cov, sigma * scale)
    a = np.clip(a / max(a.max(), 1e-6), 0, 1)
    rgb = np.array([int(colour[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.uint8)
    img = np.dstack([np.broadcast_to(rgb, a.shape + (3,)), (a * 255).astype(np.uint8)])
    buf = io.BytesIO()
    Image.fromarray(img, "RGBA").save(buf, "WEBP", lossless=True, quality=100, method=6)
    uri = "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()
    x0, y0 = box[0], box[1]
    return (f'<image x="{x0:.1f}" y="{y0:.1f}" width="{w / SS:.1f}" height="{h / SS:.1f}" preserveAspectRatio="none" '
            f'opacity="{opacity}" href="{uri}"/>')


# ---------------------------------------------------------------- svg

def keyframes(name, depth):
    steps = 24
    ks = []
    for i in range(steps + 1):
        a = 2 * math.pi * i / steps
        x = -depth * SWAY * math.cos(a)
        y = -depth * SWAY * 0.55 * math.sin(a)
        ks.append(f"{100 * i / steps:.2f}%{{transform:translate({x:.2f}px,{y:.2f}px)}}")
    return f"@keyframes {name}{{{''.join(ks)}}}"


def text_svg(mode, items, top, c):
    groups = {"role": [], "emph": [], "before": []}
    for kind, runs in items:
        for cont, emph in runs:
            groups["before" if kind == "before" else "emph" if emph else "role"].append(emit(shift(cont, 0, top)))
    paths = "".join(f'<path fill="{c[k]}" d="{"".join(ds)}"/>' for k, ds in groups.items() if ds)
    return f'<g class="{mode}">{paths}</g>' if paths else ""


def banner(theme, L, holes, letters_d):
    c = THEMES[theme]
    H = L["H"]
    defs, body, css = [], [], []
    rect = f"M-60-60H{W + 60}V{H + 60}H-60z"
    big = f'x="-40" y="-40" width="{W + 80}" height="{H + 80}"'
    # sheet j (1..SHEETS-1) is paper with hole j; hole 0 is the page's opening; sheet SHEETS has the letters
    for j in range(0, SHEETS):
        defs.append(f'<path id="s{j}" fill-rule="evenodd" d="{rect}{holes[j]}"/>')
    defs.append(f'<path id="nm" d="{letters_d}"/>')
    defs.append(f'<clipPath id="well"><path clip-rule="evenodd" d="{holes[0]}"/></clipPath>')
    defs.append('<clipPath id="lt"><use href="#nm"/></clipPath>')
    defs.append(f'<radialGradient id="fl" cx=".5" cy=".42" r=".62"><stop offset="0" stop-color="{c["floor"]}"/>'
                f'<stop offset="1" stop-color="{c["floor2"]}"/></radialGradient>')
    defs.append(f'<pattern id="gr" width="64" height="64" patternUnits="userSpaceOnUse"><image width="64" height="64" href="{grain_uri(c["grain"])}"/></pattern>')

    stack = []
    for j in range(SHEETS, 0, -1):
        sc = c["sheets"][j - 1]
        if j == SHEETS:
            g = [f'<rect {big} fill="{sc}"/><rect {big} fill="url(#gr)"/>']
            lamp = c.get("off") is not None
            if c.get("bloom"):
                g.append(f'<g class="lamp">{bloom_image(L["mask"], L["box"], c["floor2"], c["bloom"])}</g>')
            floor = f'<use href="#nm" fill="url(#fl)" transform="translate(-.6 -.8)"/>'
            if lamp:
                floor = (f'<use href="#nm" fill="{c["off"]}" transform="translate(-.6 -.8)"/>'
                         f'<g class="lamp">{floor}</g>')
            g.append(f'<g clip-path="url(#lt)"><rect {big} fill="{c["edge"]}"/>{floor}</g>')
        else:
            g = [f'<use href="#s{j}" fill="{c["edge"]}" fill-opacity="{c["edge_a"]}" transform="translate(-.6 -.8)"/>',
                 f'<use href="#s{j}" fill="{sc}"/>', f'<use href="#s{j}" fill="url(#gr)"/>']
        if c.get("peel"):
            # On load the sheets are still whole; their cut-outs come away one after another, top first.
            g.append(f'<g class="lid" style="animation-delay:{PEEL0 + (j - 1) * PEEL_STEP:.2f}s">'
                     f'<rect {big} fill="{sc}"/><rect {big} fill="url(#gr)"/></g>')
        # The sheet above casts its shadow on this one. Soft without a filter: a few offset copies, each a
        # little further, so nothing has to be blurred while the sheets move.
        a = 1 - (1 - c["shadow_a"] * 1.15) ** (1 / SH_STEPS)
        for k in range(SH_STEPS):
            o = SH_OFF * (0.15 + 1.2 * (k + 1) / SH_STEPS)
            g.append(f'<use href="#s{j - 1}" fill="{c["shadow"]}" fill-opacity="{a:.3f}" '
                     f'transform="translate({o * .7:.2f} {o:.2f})"/>')
        stack.append(f'<g class="z z{j}">{"".join(g)}</g>')
        css.append(keyframes(f"k{j}", j))
        css.append(f".z{j}{{animation:k{j} {LOOP}s linear infinite}}")
    if c.get("off") is not None:
        # The lightbox switches on: the lamp flickers up and the sheets, lit from behind, come up with it.
        stack.append(f'<rect class="dim" {big} fill="#06050b" opacity="0"/>')
        on = [(0, 0), (16, 0), (19, .8), (22, .12), (27, .9), (30, .3), (36, 1), (100, 1)]
        css.append("@keyframes on{" + "".join(f"{p}%{{opacity:{v}}}" for p, v in on) + "}")
        css.append("@keyframes dim{" + "".join(f"{p}%{{opacity:{.74 * (1 - v):.3f}}}" for p, v in on) + "}")
        css.append(".lamp{animation:on 2.4s linear both}.dim{animation:dim 2.4s linear both}")
    body.append(f'<g class="wl"><g clip-path="url(#well)">{"".join(stack)}</g></g>')
    z = L["zoom"]
    phone_css = ""
    if z < 0.999:
        phone_css = (f".wl{{transform:translate({W / 2:.1f}px,{L['margin']:.1f}px) scale({z:.4f}) "
                     f"translate({-W / 2:.1f}px,{-L['well'][0]:.1f}px)}}")

    for mode in ("desk", "phone"):
        items, top = L[mode]
        body.append(text_svg(mode, items, top, c))

    if c.get("peel"):
        css.append(f"@keyframes peel{{from{{opacity:1}}to{{opacity:0}}}}.lid{{opacity:0;animation:peel {PEEL_T}s ease-in backwards}}")
    css.append(".phone{visibility:hidden}")
    css.append("@media (max-width:420px){.desk{visibility:hidden}.phone{visibility:visible}" + phone_css + "}")
    css.append("@media (prefers-reduced-motion:reduce){.z,.lamp,.dim{animation:none!important}}")
    label = NP.esc(NAME + (f". {NP.plain(CFG['role'])}" if CFG["role"] else ""))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H:.0f}" width="100%" role="img" '
            f'aria-label="{label}"><title>{label}</title><style>{"".join(css)}</style>'
            f'<defs>{"".join(defs)}</defs>{"".join(body)}</svg>')


def pill(x, y, w, h):
    r = h / 2
    return (f"M{num(x + r, 2)} {num(y, 2)}H{num(x + w - r, 2)}A{num(r, 2)} {num(r, 2)} 0 0 1 {num(x + w - r, 2)} {num(y + h, 2)}"
            f"H{num(x + r, 2)}A{num(r, 2)} {num(r, 2)} 0 0 1 {num(x + r, 2)} {num(y, 2)}Z")


def link_svg(theme, label):
    """A small pill-shaped opening cut in the page, two sheets deep, the label cut through the second."""
    c = THEMES[theme]
    d, w, _, _ = text_path(TFONT, label, 13.0, variations={"wght": 700})
    bh, st = 34, 4.0
    bw = math.ceil(w + 2 * (14 + st))
    outer, inner = pill(.5, .5, bw - 1, bh - 1), pill(.5 + st, .5 + st, bw - 1 - 2 * st, bh - 1 - 2 * st)
    frame = f"M-9-9H{bw + 9}V{bh + 9}H-9Z"
    sh = f'fill="{c["shadow"]}" fill-opacity="{c["btn_sh"]}" filter="url(#s)" transform="translate(.9 1.3)"'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{bw}" height="{bh}" viewBox="0 0 {bw} {bh}" role="img" '
            f'aria-label="{NP.esc(label)}"><defs><filter id="s" x="-10%" y="-30%" width="120%" height="160%">'
            f'<feGaussianBlur stdDeviation="1.1"/></filter><clipPath id="o"><path d="{outer}"/></clipPath></defs>'
            f'<g clip-path="url(#o)"><rect width="{bw}" height="{bh}" fill="{c["sheets"][0]}"/>'
            f'<path fill-rule="evenodd" d="{frame}{inner}" fill="{c["edge"]}" fill-opacity="{c["edge_a"]}" transform="translate(-.5 -.7)"/>'
            f'<path d="{inner}" fill="{c["sheets"][1]}"/>'
            f'<path fill-rule="evenodd" d="{frame}{outer}" {sh}/><path fill-rule="evenodd" d="{frame}{inner}" {sh}/></g>'
            f'<path fill="{c["label"]}" d="{emit(shift(parse_path(d), (bw - w) / 2, 21.6))}"/></svg>')


def main():
    L = layout()
    polys = flatten(L["name"])
    allp = np.vstack(polys)
    mo = L["max_out"]
    m = mo * (1 + ROUND) + 8
    box = (allp[:, 0].min() - m, allp[:, 1].min() - m, allp[:, 0].max() + m, allp[:, 1].max() + m)
    levels = [((SHEETS - j) * STEP, ROUND * (SHEETS - j) * STEP) for j in range(SHEETS)]   # hole j, j = 0..SHEETS-1
    outs, L["mask"] = offsets(polys, levels, box)
    L["box"] = box
    holes = [emit_poly(o) for o in outs]
    letters_d = emit(L["name"])
    for theme in ("dark", "light"):
        NP.write(theme, banner(theme, L, holes, letters_d))
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"]))
    print(f"{NAME}: size {L['size']:.1f}, H {L['H']}, phone zoom {L['zoom']:.2f}, holes {sum(len(h) for h in holes)} "
          f"bytes, letters {len(letters_d)} bytes")


if __name__ == "__main__":
    main()
