"""Glyph geometry: the name set in Anton on one or two lines, as flattened letter outlines on the board."""
import numpy as np
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw

import nameplate as NP

FONT_PATH = NP.font("Anton", "Anton-Regular.ttf")

SCALE = 0.75  # the name at three quarters of its first size, so the board sits calmly on a profile page
SIZE = 205 * SCALE  # Anton size of a two-line name: "FEDERICO / BRANCASI" (cap height 132 px)
TRACK = 5.4 * SCALE  # natural tracking at SIZE
TIGHT = 5.2 * SCALE  # tightest tracking at SIZE when a long line is fitted to the width
LEADING = 24 * SCALE  # between the two lines at SIZE
JUSTIFY = 772 * SCALE  # lines are justified to this width (both lines of "FEDERICO / BRANCASI" are)
JUSTIFY_MAX = 0.09  # ... when that adds at most this much tracking (x size); shorter lines stay centred
ONE_LINE_CAP = 300 * SCALE  # tallest a one-line name may get (cap height, px)

_font = {}


def _tt(font_path):
    if font_path not in _font:
        f = TTFont(font_path)
        _font[font_path] = (f, f.getGlyphSet(), f.getBestCmap(), f["head"].unitsPerEm)
    return _font[font_path]


def flatten(rec, scale, ox, oy, steps=14):
    """Recorded pen ops -> list of closed polylines in stage px (y down)."""
    contours, cur, last = [], [], None

    def P(pt):
        return (ox + pt[0] * scale, oy - pt[1] * scale)

    for op, args in rec.value:
        if op == "moveTo":
            cur = [P(args[0])]
            last = args[0]
        elif op == "lineTo":
            cur.append(P(args[0]))
            last = args[0]
        elif op == "qCurveTo":
            pts = list(args)
            # TrueType implied on-curve points
            offs, end = pts[:-1], pts[-1]
            segs = []
            p0 = last
            for k, c in enumerate(offs):
                if k < len(offs) - 1:
                    nxt = ((c[0] + offs[k + 1][0]) / 2, (c[1] + offs[k + 1][1]) / 2)
                else:
                    nxt = end
                segs.append((p0, c, nxt))
                p0 = nxt
            for a, c, b in segs:
                for s in range(1, steps + 1):
                    t = s / steps
                    x = (1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t * t * b[0]
                    y = (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t * t * b[1]
                    cur.append(P((x, y)))
            last = end
        elif op == "curveTo":
            a = last
            c1, c2, b = args
            for s in range(1, steps + 1):
                t = s / steps
                x = (1 - t) ** 3 * a[0] + 3 * (1 - t) ** 2 * t * c1[0] + 3 * (1 - t) * t * t * c2[0] + t ** 3 * b[0]
                y = (1 - t) ** 3 * a[1] + 3 * (1 - t) ** 2 * t * c1[1] + 3 * (1 - t) * t * t * c2[1] + t ** 3 * b[1]
                cur.append(P((x, y)))
            last = b
        elif op in ("closePath", "endPath"):
            if len(cur) > 2:
                if np.hypot(cur[0][0] - cur[-1][0], cur[0][1] - cur[-1][1]) < 1e-6:
                    cur = cur[:-1]
                contours.append(cur)
            cur = []
    return contours


def letters_text(name):
    """The name in capitals, with any letter Anton lacks folded to ASCII."""
    from nptext import missing

    text = " ".join(name.split()).upper()
    lost = set(missing(FONT_PATH, text))
    if lost:
        text = "".join(NP.fold(c).upper() if c in lost else c for c in text)
        text = "".join(c for c in text if c.isspace() or c not in set(missing(FONT_PATH, text)))
    return text


def advance(line, size, font_path=FONT_PATH):
    f, gs, cmap, upm = _tt(font_path)
    sc = size / upm
    return sum(gs[cmap[ord(c)]].width * sc for c in line)


def _cap(font_path=FONT_PATH):
    f, gs, cmap, upm = _tt(font_path)
    return getattr(f["OS/2"], "sCapHeight", 0.7 * upm) / upm


def _line(text, size, track, x=0.0, base=0.0, font_path=FONT_PATH):
    """The letters of one line on baseline y = base, starting at x (spaces skipped)."""
    f, gs, cmap, upm = _tt(font_path)
    sc = size / upm
    out = []
    for c in text:
        g = gs[cmap[ord(c)]]
        pen = DecomposingRecordingPen(gs)
        g.draw(pen)
        cs = flatten(pen, sc, x, base)
        if cs:
            out.append({"ch": c, "contours": cs})
        x += g.width * sc + track
    return out


def _extent(letters):
    ys = [p[1] for L in letters for c in L["contours"] for p in c]
    return (min(ys), max(ys)) if ys else (0.0, 0.0)


def stack(lines, size, tracks, leading, font_path=FONT_PATH):
    """Baselines of the lines (the first at 0) and the nominal block (top, bottom): cap heights and leading,
    grown where accents reach above the caps or below the baseline (overshoot of round letters ignored)."""
    cap = _cap(font_path) * size
    ext = [_extent(_line(l, size, t, font_path=font_path)) for l, t in zip(lines, tracks)]
    above = [max(0.0, -top - cap * 1.06) for top, _ in ext]
    below = [max(0.0, bot - cap * 0.04) for _, bot in ext]
    bases = [0.0]
    for i in range(1, len(lines)):
        bases.append(bases[-1] + cap + leading + below[i - 1] + above[i])
    return bases, (-cap - above[0], bases[-1] + below[-1])


def plan(name, max_h, font_path=FONT_PATH):
    """Lines, size, per-line tracking and leading for the name: the biggest letters that fit, on one or two lines.

    Two lines ("FEDERICO / BRANCASI") are at most SIZE; one line is at most ONE_LINE_CAP tall; the block
    (with any accents) is at most max_h tall and every line at most JUSTIFY wide. A line is justified to
    JUSTIFY when that needs little extra tracking, else centred.
    """
    text = letters_text(name)
    cap_r = _cap(font_path)
    cands = [[text]]
    two = NP.split_two(text)
    if len(two) == 2:
        cands.append(two)
    best = None
    for lines in cands:
        top, bot = stack(lines, SIZE, [TRACK] * len(lines), LEADING, font_path)[1]
        s_h = SIZE * max_h / (bot - top)
        if len(lines) == 1:
            s_h = min(s_h, ONE_LINE_CAP / cap_r)
        s_w = min(SIZE * JUSTIFY / (advance(l, SIZE) + TIGHT * max(0, len(l) - 1)) for l in lines)
        s = min(SIZE, s_h, s_w) if len(lines) == 2 else min(s_h, s_w)
        if best is None or s > best[0] + 1e-6:
            best = (s, lines)
    size, lines = best
    tracks = []
    for l in lines:
        gaps = len(l) - 1
        need = (JUSTIFY - advance(l, size)) / gaps if gaps else None
        if need is not None and need <= JUSTIFY_MAX * size:
            tracks.append(need)
        else:
            tracks.append(TRACK * size / SIZE)
    return lines, size, tracks, LEADING * size / SIZE


def layout(lines, size, tracks, leading, cx, top, font_path=FONT_PATH):
    """The letters [{ch, line, contours, bbox}] (spaces skipped), lines centred on x = cx and the nominal
    block starting at y = top. Returns (letters, block height)."""
    bases, (b0, b1) = stack(lines, size, tracks, leading, font_path)
    out = []
    for li, (ln, tr) in enumerate(zip(lines, tracks)):
        width = advance(ln, size, font_path) + tr * (len(ln) - 1)
        for L in _line(ln, size, tr, cx - width / 2, top - b0 + bases[li], font_path):
            allp = np.array([p for c in L["contours"] for p in c])
            out.append({"ch": L["ch"], "line": li, "contours": L["contours"],
                        "bbox": (allp[:, 0].min(), allp[:, 1].min(), allp[:, 0].max(), allp[:, 1].max())})
    return out, b1 - b0


def mask_for(letter, W, H, ss=4):
    # even-odd via XOR of polygons
    acc = np.zeros((H * ss, W * ss), bool)
    for c in letter["contours"]:
        m = Image.new("L", (W * ss, H * ss), 0)
        ImageDraw.Draw(m).polygon([(x * ss, y * ss) for x, y in c], fill=255)
        acc ^= np.asarray(m) > 0
    return acc
