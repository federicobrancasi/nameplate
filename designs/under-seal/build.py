#!/usr/bin/env python3
"""Under Seal: the name handwritten in copperplate on a cotton envelope, tied with silk and sealed in wax.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs under-seal

One SVG per theme. The envelope, its satin ribbon, the wax and the seal stamp are rendered from height
fields with numpy (wax.py) and embedded as small WebP images; the handwriting and the pen are vector. The
name is set in Pinyon Script (an engraver's copperplate) and written stroke by stroke: writing.py thins
every glyph to its pen path, and a mask of round-capped strokes, revealed in pen order by CSS keyframes,
uncovers the filled glyph while a pointed pen follows the stroke. The ink goes down blue-black and dries
dark, like iron-gall ink. Then wax pools on the ribbon, a seal stamp comes down and lifts, and a glint
keeps rolling over the seal. Everything that moves is vector CSS or a step-end switch between small
images, so Safari plays it at full speed.
"""
import base64
import io
import math
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nameplate as NP
import wax
import writing as WR
from nptext import rich_lines, measure

CFG = NP.config()
NAME = CFG["name"]

SCRIPT = NP.font("PinyonScript", "PinyonScript-Regular.ttf")
SERIF = NP.font("InstrumentSerif", "InstrumentSerif-Regular.ttf")
SERIF_IT = NP.font("InstrumentSerif", "InstrumentSerif-Italic.ttf")

# ---- geometry (banner px) -------------------------------------------------------------------------------
W = 846
EX0, EY0, EX1 = 7, 4, 839  # the envelope
EH = 372
EY1 = EY0 + EH
H = EY1 + 10  # room for the envelope's shadow
RIB_X, RIB_W = 682, 30  # the ribbon's centre line and width
SEAL_R = 47  # radius of the stamp's impression; the wax reaches ~1.3x that
SEAL_C = (RIB_X, EY0 + EH * 0.5 + 2)
AX0, AX1 = EX0 + 46, RIB_X - 96  # the writing area
NAME_MAX = 116  # largest script size
S_SEAL = 2.5  # raster px per banner px for the wax and the stamp
S_PAPER = 1.25  # ... for the paper

# ---- timing (seconds) -----------------------------------------------------------------------------------
T0 = 0.7  # the pen touches down (it glides in from the lower right before that)
PEN = 430.0  # pen speed along the stroke, px/s (scaled so a name takes between WRITE_MIN and WRITE_MAX)
WRITE_MIN, WRITE_MAX = 3.6, 5.6
LIFT = 0.06  # longest pen lift between strokes
PIECE = 24.0  # longest piece of a pen stroke that shares one mask width
MIN_DUR = 0.05  # no mask piece animates faster than this (a few frames), so none is skipped
LINE_GAP = 0.28  # between the two lines of the name
GLINT_EVERY = 7.0  # a glint rolls over the seal this often
GLINT_FRAMES = 9
GLINT_STEP = 0.075  # s per glint frame

THEMES = {
    "light": dict(
        ink="#241c19", text="#3b302a", muted="#857669", emph="#8c1a26", guide="#7d8ba6",
        paper=dict(paper="#f4eee3", cloud=0.022, fibre=0.012, tooth=0.012, falloff=0.07, vignette=0.06,
                   edge_hi=0.05, edge_lo=0.07, shadow=0.22, shadow_dy=2.2, shadow_blur=3.0,
                   shadow_rgb=(0.20, 0.16, 0.12), ribbon="#151d33", ribbon_hi="#5a6c96"),
        wax=dict(thin="#b8192b", deep="#560612", metal=0.0, gloss=1.0, spec="#ffffff", overhead=0.0, glint=0.8),
        brass="#b08a45", wood="#5a3a22", wet="#3d4d72",
        pen_wood=[(0, "#a8653a"), (.3, "#7a3c1e"), (1, "#30140a")], pen_brass=[(0, "#f4dc9a"), (.4, "#c09a52"), (1, "#5e4518")],
        pen_nib=[(0, "#fbe7b0"), (.45, "#c8a25a"), (1, "#6a4c1c")], pen_ring="#5e4518", pen_slit="#2c2112", pen_shadow=1.0,
        pen_grain="#2a1208",
        btn_bg="#f6f1e7", btn_line="#d9cfbf", btn_text="#2b221d",
    ),
    "dark": dict(
        ink="#f1ebe0", text="#ddd4c6", muted="#968c80", emph="#e0a64e", guide="#c9b99b",
        paper=dict(paper="#272523", cloud=0.05, fibre=0.03, tooth=0.03, falloff=0.10, vignette=0.12,
                   edge_hi=0.22, edge_lo=0.12, shadow=0.55, shadow_dy=2.6, shadow_blur=4.0,
                   shadow_rgb=(0.0, 0.0, 0.0), ribbon="#18030a", ribbon_hi="#5e1828", ribbon_shadow=1.6),
        wax=dict(thin="#f0c060", deep="#7a5216", metal=0.85, gloss=1.0, spec="#ffe0a0", overhead=0.32, glint=0.7),
        brass="#b9bcc2", wood="#2a1a10", wet="#9aa3b0",
        pen_wood=[(0, "#c07a48"), (.3, "#8e4a26"), (1, "#3a180b")], pen_brass=[(0, "#f4dc9a"), (.4, "#c09a52"), (1, "#5e4518")],
        pen_nib=[(0, "#fbe7b0"), (.45, "#c8a25a"), (1, "#6a4c1c")], pen_ring="#5e4518", pen_slit="#2c2112", pen_shadow=2.2,
        pen_grain="#2a1208",
        btn_bg="#1d1c1a", btn_line="#3a3732", btn_text="#efe8dc",
    ),
}


def fmt(v, nd=2):
    s = f"{v:.{nd}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def webp_crop(rgba, quality, alpha_quality, scale):
    """A layer that is mostly transparent: encoded cropped to its ink. Returns (uri, x, y, w, h) in source px."""
    a = rgba[..., 3]
    ys, xs = np.nonzero(a > 0)
    if not len(xs):
        return None
    k = 1 / scale
    x0, y0 = int(max(0, (xs.min() // k) * k - k)), int(max(0, (ys.min() // k) * k - k))
    x1, y1 = int(min(a.shape[1], xs.max() + 2 * k)), int(min(a.shape[0], ys.max() + 2 * k))
    return webp(rgba[y0:y1, x0:x1], quality, alpha_quality, scale), x0, y0, x1 - x0, y1 - y0


def webp(rgba, quality=80, alpha_quality=85, scale=1.0):
    im = Image.fromarray((np.clip(rgba, 0, 1) * 255 + 0.5).astype(np.uint8))
    if scale != 1.0:  # colour and alpha apart: Pillow's RGBA resize would blacken the colour under transparency
        size = (round(im.width * scale), round(im.height * scale))
        rgb, a = im.convert("RGB").resize(size, Image.LANCZOS), im.getchannel("A").resize(size, Image.LANCZOS)
        im = rgb.copy()
        im.putalpha(a)
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=quality, alpha_quality=alpha_quality, method=6)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


# ---- the name ---------------------------------------------------------------------------------------------
def name_lines():
    w = NAME.split()
    return NP.split_two(NAME) if len(w) >= 2 else [NAME]


def layout_name():
    """Size and position of the name: two staggered lines (first flush left, second indented), centred."""
    lines = name_lines()
    area = AX1 - AX0
    size = NAME_MAX
    for _ in range(60):
        ws = [measure(SCRIPT, l, size) for l in lines]
        indent = 0.9 * size if len(lines) == 2 else 0
        bw = max(ws[0], indent + ws[-1]) if len(lines) == 2 else ws[0]
        if bw <= area:
            break
        size *= 0.97
    lead = 0.80 * size
    x_left = AX0 + (area - bw) / 2
    xs = [x_left, x_left + indent] if len(lines) == 2 else [x_left]
    return {"lines": lines, "size": size, "xs": xs, "lead": lead, "bw": bw, "ws": ws}


def build_name(lay, base_y):
    """Glyph outlines, their masks (pen strokes) and the writing timeline."""
    size = lay["size"]
    glyphs = []
    for li, (line, x) in enumerate(zip(lay["lines"], lay["xs"])):
        y = base_y + li * lay["lead"]
        gl, _ = WR.shape(SCRIPT, line, size)
        # words, so the dots of i and j go on after each word, as a hand does
        word, spaces = 0, {i for i, ch in enumerate(line) if ch == " "}
        last_cluster = -1
        for g, gx, gy, cl in gl:
            if any(last_cluster < s <= cl for s in spaces):
                word += 1
            last_cluster = cl
            d = WR.glyph_rel_d(SCRIPT, g, size, x + gx, y + gy)
            if not d:
                continue
            polys = WR.glyph_polys(SCRIPT, g, size, x + gx, y + gy)
            strokes = WR.glyph_strokes(polys)
            allp = np.concatenate(polys)
            glyphs.append({"d": d, "strokes": strokes, "line": li, "word": (li, word),
                           "bbox": (allp.min(0), allp.max(0))})
    # timeline: strokes in order, dots after their word
    total = sum(sum(p["len"] for p in WR.pieces(s, max_len=PIECE)) for g in glyphs for s in g["strokes"])
    speed = total / min(max(total / PEN, WRITE_MIN), WRITE_MAX)
    t = T0
    prev_end, pending, seq = None, [], []

    def flush_dots():
        nonlocal t
        for gi, piece in pending:
            t += 0.08
            seq.append((gi, piece, t, MIN_DUR))
            t += 0.06
        pending.clear()

    cur_word = None
    for gi, g in enumerate(glyphs):
        if g["word"] != cur_word:
            flush_dots()
            if cur_word is not None:
                t += LINE_GAP if g["word"][0] != cur_word[0] else 0.1
                prev_end = None
            cur_word = g["word"]
        for s in g["strokes"]:
            ps = WR.pieces(s, max_len=PIECE)
            if s["dot"]:
                pending.append((gi, ps[0]))
                continue
            start = ps[0]["pts"][0]
            if prev_end is not None:
                t += min(LIFT, np.hypot(*(start - prev_end)) / (4 * speed))
            for p in ps:
                dur = p["len"] / speed
                seq.append((gi, p, t, max(dur, MIN_DUR)))
                t += dur
            prev_end = ps[-1]["pts"][-1]
    flush_dots()
    return glyphs, seq, t


def name_svg(glyphs, seq, ink, ids):
    masks = {gi: [] for gi in range(len(glyphs))}
    done = {}
    for gi, p, t0, dur in seq:
        done[gi] = max(done.get(gi, 0), t0 + dur)
        if p["dot"]:
            cx, cy = p["pts"][0]
            masks[gi].append(f'<circle class="dt" cx="{fmt(cx)}" cy="{fmt(cy)}" r="{fmt(p["w"] + 0.9)}" '
                             f'style="animation-delay:{fmt(t0, 2)}s"/>')
            continue
        L = p["len"] + 0.6
        sw = 2 * p["w"] + 1.5
        # the dash starts a cap's width before the path, so no round cap shows before the pen gets there
        masks[gi].append(f'<path d="{WR.poly_d(p["pts"])}" stroke-width="{fmt(sw, 1)}" style="stroke-dasharray:{fmt(L, 1)} {fmt(L + sw + 4, 0)};'
                         f'stroke-dashoffset:{fmt(L + sw / 2 + 1, 1)};animation:w {fmt(dur, 2)}s {fmt(t0, 2)}s linear both"/>')
    defs, body = [], []
    for gi, g in enumerate(glyphs):
        (mx0, my0), (mx1, my1) = g["bbox"]
        mid = f"{ids}{gi}"
        defs.append(f'<mask id="{mid}" maskUnits="userSpaceOnUse" x="{fmt(mx0 - 4, 1)}" y="{fmt(my0 - 4, 1)}" '
                    f'width="{fmt(mx1 - mx0 + 8, 1)}" height="{fmt(my1 - my0 + 8, 1)}"><g class="mk">{"".join(masks[gi])}</g>'
                    # once the pen has left the glyph, the few slivers the strokes missed (sharp joins) fade in
                    f'<rect class="fin" x="{fmt(mx0 - 4, 1)}" y="{fmt(my0 - 4, 1)}" width="{fmt(mx1 - mx0 + 8, 1)}" '
                    f'height="{fmt(my1 - my0 + 8, 1)}" style="animation-delay:{fmt(done.get(gi, 0) + 0.1, 2)}s"/></mask>')
        # wet ink: each glyph dries from its fresh colour once the pen has left it
        body.append(f'<path mask="url(#{mid})" style="animation-delay:{fmt(done.get(gi, 0) + 0.15, 2)}s" d="{g["d"]}"/>')
    return "".join(defs), f'<g class="ink" fill="{ink}">{"".join(body)}</g>'


def pen_track(seq, lines):
    """Where the pen tip is over time: [(t, x, y)]. Follows every mask piece, glides between strokes, writes
    the address lines along their wipe, and leaves to the lower right."""
    pts = []
    for gi, p, t0, dur in seq:
        if p["dot"]:
            pts.append((t0 - 0.03, *p["pts"][0]))
            pts.append((t0 + 0.05, *p["pts"][0]))
            continue
        P = np.asarray(p["pts"])
        seg = np.hypot(*np.diff(P, axis=0).T)
        cum = np.concatenate([[0], np.cumsum(seg)])
        tot = max(cum[-1], 1e-6)
        for k in range(len(P)):
            pts.append((t0 + dur * cum[k] / tot, P[k][0], P[k][1]))
    for x0, y0, w, t0, dur in lines:  # the address: the pen runs along each line's x-height as it is uncovered
        n = max(2, int(dur / 0.06))
        for k in range(n + 1):
            u = k / n
            pts.append((t0 + dur * u, x0 + w * u, y0 - 6 + 3.2 * math.sin(u * w / 5.5)))
    pts.sort(key=lambda q: q[0])
    return pts


def simplify_track(track, eps=0.5, dt=0.035):
    """Resample the pen track at most every dt seconds, dropping points a straight glide reproduces within eps."""
    out = [track[0]]
    for q in track[1:]:
        if q[0] - out[-1][0] >= dt:
            out.append(q)
    if out[-1] is not track[-1]:
        out.append(track[-1])
    keep = [out[0]]
    for i in range(1, len(out) - 1):
        a, b, c = keep[-1], out[i], out[i + 1]
        if c[0] - a[0] <= 1e-9:
            continue
        u = (b[0] - a[0]) / (c[0] - a[0])
        px, py = a[1] + u * (c[1] - a[1]), a[2] + u * (c[2] - a[2])
        if math.hypot(px - b[1], py - b[2]) > eps or b[0] - a[0] > 0.25:
            keep.append(b)
    keep.append(out[-1])
    return keep


PEN_ANGLE = 33  # the holder points to the lower right, this many degrees below the horizontal


def pen_svg(theme):
    """A pointed pen seen from above, tip at (0, 0): gilt nib with its slit and breather hole, a brass ferrule
    and a slim turned rosewood holder with a swelling grip. Its shadow leaves the tip and drifts away along
    the shaft (the pen is inclined toward the writer)."""
    c = THEMES[theme]
    Lp = 760  # far beyond the banner, so the holder's end is never seen

    def profile(x):  # half-width of the turned holder at x
        grip = 1.5 * math.exp(-((x - 96) / 38) ** 2)
        return 5.4 + grip + 1.1 * min(1.0, max(0.0, (x - 170) / 500))
    xs = [44 + 8 * k for k in range(int((Lp - 44) / 8) + 1)]
    top = " ".join(f"{fmt(x, 0)} {fmt(-profile(x), 1)}" for x in xs)
    bot = " ".join(f"{fmt(x, 0)} {fmt(profile(x), 1)}" for x in xs[::-1])
    shaft = f"M{top}L{bot}Z"
    hi = " ".join(f"{fmt(x, 0)} {fmt(-0.45 * profile(x), 1)}" for x in xs)
    ferrule = "M28 -4.9C30 -6 34 -6.1 46 -6.1L46 6.1C34 6.1 30 6 28 4.9Z"
    nib = ("M0 0C5 -.9 9.5 -2.6 13.5 -3.7C17 -4.6 18.5 -5.2 19.5 -5.4L31 -5.1L31 5.1L19.5 5.4"
           "C18.5 5.2 17 4.6 13.5 3.7C9.5 2.6 5 .9 0 0Z")
    rings = "".join(f'<path d="M{x} -6.1V6.1" stroke="{c["pen_ring"]}" stroke-width=".7" opacity=".75"/>' for x in (33, 35.2, 43.5))
    grain = "".join(f'<path d="M50 {y}L{Lp} {fmt(y * 1.12, 1)}" stroke="{c["pen_grain"]}" stroke-width=".5" opacity="{o}"/>'
                    for y, o in ((-2.6, .35), (1.4, .3), (3.8, .25)))
    sh = []
    for wd, op in ((12, .045), (8.5, .06), (5.5, .08)):
        sh.append(f'<path d="M0 0L{Lp} {fmt(56 - wd)}L{Lp} {fmt(56 + wd)}Z" fill="#000" opacity="{op * c["pen_shadow"]:.3f}"/>')
    return (
        f'<g class="pen"><g transform="rotate({PEN_ANGLE})">'
        f'{"".join(sh)}'
        f'<path d="{shaft}" fill="url(#pw)"/>{grain}'
        f'<path d="M{hi}" stroke="#fff" stroke-opacity=".2" stroke-width="1.4" fill="none"/>'
        f'<path d="{ferrule}" fill="url(#pb)"/>{rings}'
        f'<path d="{nib}" fill="url(#pn)"/>'
        f'<path d="M19.5 -5.3L19.5 5.3" stroke="{c["pen_slit"]}" stroke-width=".5" opacity=".5"/>'
        f'<path d="M1.2 0L11.5 0" stroke="{c["pen_slit"]}" stroke-width=".6"/><circle cx="12.4" cy="0" r="1.1" fill="{c["pen_slit"]}"/>'
        "</g></g>"
    )


def pen_defs(theme):
    c = THEMES[theme]

    def across(id_, stops):
        st = "".join(f'<stop offset="{o}" stop-color="{col}"/>' for o, col in stops)
        return f'<linearGradient id="{id_}" x1="0" y1="0" x2="0" y2="1">{st}</linearGradient>'
    return (across("pw", c["pen_wood"]) + across("pb", c["pen_brass"]) + across("pn", c["pen_nib"]))


def rich_svg(line_runs, fonts, size, fills=None):
    """One wrapped line of (text, emphasised) runs as compact paths, baseline at y = 0. Returns (svg, width)."""
    fills = fills or {}
    x, parts = 0.0, []
    for text, emph in line_runs:
        d, w = WR.text_d(fonts[emph], text, size, x, 0)
        if d.strip("m0 "):
            f = f' fill="{fills[emph]}"' if fills.get(emph) else ""
            parts.append(f'<path{f} d="{d}"/>')
        x += w
    return "".join(parts), x


# ---- the address lines --------------------------------------------------------------------------------------
ROLE_SIZE, BEFORE_SIZE = 22.5, 16.5
STAGGER = 20  # each address line starts this much further right


def address(theme):
    """The role as the address lines under the name (each indented a little more, as on an old envelope),
    and the 'before' line as a quieter last line. The role is wrapped narrow so it reads as an address
    block: the narrowest width that still keeps it to two lines (three if it is long)."""
    c = THEMES[theme]
    fonts = {False: SERIF_IT, True: SERIF_IT}
    full = AX1 - AX0 - 30
    role, before = [], []
    if CFG["role"]:
        runs = NP.spans(CFG["role"])
        one = measure(SERIF_IT, NP.plain(CFG["role"]), ROLE_SIZE)
        lines = None
        for maxl in (2, 3):
            for width in range(int(min(full, one * 0.62)), int(full) + 1, 10):
                ls = rich_lines(runs, fonts, ROLE_SIZE, width)
                if len(ls) <= maxl and all(w + k * STAGGER <= full for k, (_, w) in enumerate(ls)):
                    lines = ls
                    break
            if lines:
                break
        lines = lines or rich_lines(runs, fonts, ROLE_SIZE, full - 2 * STAGGER)
        for k, (line, w) in enumerate(lines):
            svg, _ = rich_svg(line, fonts, ROLE_SIZE, fills={True: c["emph"]})
            role.append((svg, w, ROLE_SIZE * 0.72 + k * ROLE_SIZE * 1.24, k * STAGGER))
    y0 = role[-1][2] + ROLE_SIZE * 0.5 + BEFORE_SIZE * 1.0 if role else BEFORE_SIZE * 0.72
    if CFG["before"]:
        k0 = len(role)
        for k, (line, w) in enumerate(rich_lines(NP.spans(CFG["before"]), fonts, BEFORE_SIZE, full - k0 * STAGGER)):
            svg, _ = rich_svg(line, fonts, BEFORE_SIZE, fills={True: c["emph"]})
            before.append((svg, w, y0 + k * BEFORE_SIZE * 1.3, k0 * STAGGER))
    role_h = role[-1][2] + ROLE_SIZE * 0.28 if role else 0
    total_h = before[-1][2] + BEFORE_SIZE * 0.28 if before else role_h
    role_w = max((w + dx for _, w, _, dx in role), default=0)
    return {"role": role, "before": before, "role_h": role_h, "h": total_h, "role_w": role_w}


# ---- the rasters ----------------------------------------------------------------------------------------------
def initials():
    w = NAME.split()
    letters = [w[0][0]] + ([w[-1][0]] if len(w) > 1 else [])
    return "".join(NP.fold(l).upper()[:1] or l.upper() for l in letters)


SEAL_OFF = (1.4, -1.0)  # the impression sits a little off the blob's centre


def seal_design(N, S, R, off=SEAL_OFF):
    """The stamp's face: a raised border ring, a ring of beads and the initials as an interlaced script cipher."""
    from scipy import ndimage
    yy, xx = (np.mgrid[0:N, 0:N] + 0.5 - N / 2) / S
    xx, yy = xx - off[0], yy - off[1]
    r = np.hypot(xx, yy)
    ring = ((r > 0.875 * R) & (r < 0.925 * R)).astype(float)
    beads = np.zeros((N, N))
    nb = 44
    for k in range(nb):
        a = 2 * math.pi * k / nb
        beads = np.maximum(beads, (np.hypot(xx - 0.81 * R * math.cos(a), yy - 0.81 * R * math.sin(a)) < 0.03 * R).astype(float))
    text = initials()
    gl, _ = WR.shape(SCRIPT, text, 100)
    polys = []
    for k, (g, x, y, cl) in enumerate(gl):
        # interlace: pull the second initial back over the first
        polys += WR.glyph_polys(SCRIPT, g, 100, x - 16 * k, y)
    allp = np.concatenate(polys)
    mn, mx = allp.min(0), allp.max(0)
    w, h = mx - mn
    sc = min(1.36 * R / w, 1.1 * R / h, 1.48 * R / math.hypot(w, h))
    rot = math.radians(-3)
    cr, sr = math.cos(rot), math.sin(rot)
    out = []
    for p in polys:
        q = (p - (mn + mx) / 2) * sc
        out.append(np.stack([q[:, 0] * cr - q[:, 1] * sr, q[:, 0] * sr + q[:, 1] * cr], axis=1) + [off[0] + 0.5, off[1] + 1.0])
    mono = WR.fill_nonzero(out, -N / 2 / S, -N / 2 / S, N, N, S)
    mono = ndimage.binary_dilation(mono, iterations=2).astype(float)
    return np.maximum.reduce([ring, beads, mono])


def render_wax(theme):
    c = THEMES[theme]["wax"]
    R, S = SEAL_R, S_SEAL
    N = int(math.ceil(2 * R * 1.52 * S))
    design = seal_design(N, S, R)
    thin, deep, tint = wax.lin(c["thin"]), wax.lin(c["deep"]), wax.lin(c["spec"])
    view = wax.view_dirs(N, S, cam=(W / 2 - SEAL_C[0], H / 2 - SEAL_C[1]))
    out = {}
    for key, stamped in (("pool", False), ("seal", True)):
        s = wax.seal(N, S, R, design, seed=7, stamped=stamped, off=SEAL_OFF)
        n = wax.normals(s["h"], k=S)
        t = np.clip(s["h"] / 3.6, 0, 1) if stamped else np.clip(s["h"] / 12, 0, 1)
        ao = wax.cavity(s["h"], S)
        col = wax.shade(n, thin, deep, t, gloss=c["gloss"] * (1.25 if not stamped else 1.0), metal=c["metal"],
                        ao=ao, spec_tint=tint, view=view, overhead=c["overhead"] if stamped else c["overhead"] + 0.1,
                        softbox=(-0.42, -0.5) if stamped else (-0.2, -0.26), env_size=0.34 if stamped else 0.13)
        sh = wax.drop_shadow(s["cover"], S)
        out[key] = wax.compose(col, s["cover"], sh)
        if stamped:
            out["glints"] = wax.glint_frames(s, S, GLINT_FRAMES, view, tint=tint if c["metal"] else (1, 1, 1),
                                             strength=c["glint"])
    NS = int(math.ceil(2 * R * 1.14 * S))
    out["stamp"] = wax.stamp(NS, S, R, THEMES[theme]["brass"], THEMES[theme]["wood"], cam=(W / 2 - SEAL_C[0], H / 2 - SEAL_C[1]))
    out["NS"] = NS
    return out, N


def render_paper(theme):
    pal = THEMES[theme]["paper"]
    rgba = wax.paper(H, W, S_PAPER, (EX0, EY0, EX1, EY1), (RIB_X, RIB_W), pal)
    return rgba


# ---- assembly -----------------------------------------------------------------------------------------------
def banner(theme, parts):
    c = THEMES[theme]
    lay, base_y, glyphs, seq, t_end = parts["lay"], parts["base_y"], parts["glyphs"], parts["seq"], parts["t_end"]
    mdefs, mbody = name_svg(glyphs, seq, c["ink"], "m")
    paper_uri = parts[theme]["paper"]
    pool_uri, seal_uri, N = parts[theme]["pool"], parts[theme]["seal"], parts["N"]
    half = N / S_SEAL / 2
    sx, sy = SEAL_C

    # address lines: written on line by line with a wipe; on a phone the role grows and 'before' goes
    addr_top, adr = parts["addr_top"], address(theme)
    ax = lay["xs"][0] + 12
    t_addr = t_end + 0.2
    amasks, role_svg, before_svg, pen_lines = [], [], [], []
    for k, (svg, w, y, dx, size, fill, out) in enumerate(
            [r + (ROLE_SIZE, c["text"], role_svg) for r in adr["role"]] +
            [r + (BEFORE_SIZE, c["muted"], before_svg) for r in adr["before"]]):
        dur = max(0.4, w / 720)
        x = ax + dx
        my = addr_top + y - size
        amasks.append(f'<mask id="a{k}" maskUnits="userSpaceOnUse" x="{fmt(x - 6)}" y="{fmt(my)}" width="{fmt(w + 16)}" '
                      f'height="{fmt(size * 1.6)}"><rect class="aw" x="{fmt(x - 6)}" y="{fmt(my)}" width="{fmt(w + 16)}" '
                      f'height="{fmt(size * 1.6)}" fill="#fff" style="animation-delay:{t_addr:.2f}s;animation-duration:{dur:.2f}s"/></mask>')
        out.append(f'<g mask="url(#a{k})"><g transform="translate({fmt(x)} {fmt(addr_top + y)})" fill="{fill}">{svg}</g></g>')
        pen_lines.append((x - 6, addr_top + y - size * 0.1, w + 16, t_addr, dur))
        t_addr += dur + 0.06
    t_wax = t_addr + 0.1
    # the pen: in from the lower right, along the track, out again
    track = pen_track(seq, pen_lines)
    t_first, t_last = track[0][0], track[-1][0]
    ux, uy = math.cos(math.radians(PEN_ANGLE)), math.sin(math.radians(PEN_ANGLE))

    def offstage(x, y):  # slide along the holder's axis until the nib is past the right or bottom edge
        k = min((W + 24 - x) / ux, (H + 24 - y) / uy)
        return x + k * ux, y + k * uy
    enter = (max(0.0, t_first - 0.55), *offstage(track[0][1], track[0][2]))
    leave = (t_last + 0.6, *offstage(track[-1][1], track[-1][2]))
    track = simplify_track([enter] + track + [leave])
    T_PEN = leave[0]
    pen_kf = "".join(f"{fmt(100 * t / T_PEN, 2)}%{{transform:translate({fmt(x, 1)}px,{fmt(y, 1)}px)}}" for t, x, y in track)
    pk = parts["phone_k"]
    phone_tf = (f"translate({fmt(ax)}px,{fmt(addr_top)}px) scale({pk:.3f}) translate({fmt(-ax)}px,{fmt(-addr_top)}px)")

    # letterhead: the website in spaced capitals, top left, printed before anything is written
    head = ""
    if CFG["website"]:
        d, w = WR.text_d(SERIF, CFG["website"].upper(), 10.5, tracking=2.4)
        head = f'<path fill="{c["muted"]}" transform="translate({fmt(EX1 - 22 - w)} {EY1 - 20})" d="{d}"/>'

    # pencil guide lines under each line of the name, ruled before writing and erased after the seal
    gl = []
    for li, x in enumerate(lay["xs"]):
        y = base_y + li * lay["lead"]
        w = lay["ws"][li]
        gl.append(f"M{fmt(x - 14)} {fmt(y + 0.5)}h{fmt(w + 28)}")
        gl.append(f"M{fmt(x - 14)} {fmt(y - 0.34 * lay['size'] + 0.5)}h{fmt(w + 28)}")
    guides = f'<path class="gd" d="{"".join(gl)}" stroke="{c["guide"]}"/>'

    # the wax: it pools, the stamp comes down, presses, lifts; the seal squeezes out from under it
    ix, iy = sx + SEAL_OFF[0], sy + SEAL_OFF[1]
    t_in = t_wax + 0.5
    D_ST = 1.75
    t_contact = t_in + 0.8
    t_glint = t_in + D_ST + 0.5
    hs = parts[theme]["NS"] / S_SEAL / 2
    glints = parts[theme]["glints"]
    gk = []
    span = 100 * GLINT_STEP / GLINT_EVERY
    for k in range(len(glints)):
        a0, a1 = k * span, (k + 1) * span
        gk.append(f"@keyframes g{k}{{0%{{opacity:0}}{fmt(a0, 3)}%{{opacity:1}}{fmt(a1, 3)}%{{opacity:0}}}}"
                  f".g{k}{{animation:g{k} {GLINT_EVERY}s step-end {t_glint + 0.0:.2f}s infinite}}")
    css = f"""
.mk path{{fill:none;stroke:#fff;stroke-linecap:round;stroke-linejoin:round}}
.dt{{fill:#fff;animation:dt .1s linear both}}
.fin{{fill:#fff;animation:dt .4s linear both}}
@keyframes w{{to{{stroke-dashoffset:0}}}}
@keyframes dt{{from{{opacity:0}}}}
.aw{{transform-box:fill-box;transform-origin:0 50%;animation-name:aw;animation-timing-function:linear;animation-fill-mode:both}}
@keyframes aw{{from{{transform:scaleX(0)}}}}
.gd{{fill:none;stroke-width:.6;stroke-opacity:0;animation:gd {t_wax + 1.0:.2f}s linear both}}
@keyframes gd{{0%{{stroke-opacity:.3}}{pct(t_wax, t_wax + 1.0)}%{{stroke-opacity:.3}}100%{{stroke-opacity:0}}}}
.pool{{transform-box:fill-box;transform-origin:center;animation:pool {t_contact + 0.1 - t_wax:.2f}s linear {t_wax:.2f}s both}}
@keyframes pool{{0%{{opacity:0;transform:scale(.2);animation-timing-function:cubic-bezier(.15,.75,.3,1)}}6%{{opacity:1}}45%{{transform:scale(1)}}96%{{opacity:1;transform:scale(1)}}100%{{opacity:0;transform:scale(1)}}}}
.seal{{transform-box:fill-box;transform-origin:{fmt(50 + 100 * SEAL_OFF[0] / (2 * half), 1)}% {fmt(50 + 100 * SEAL_OFF[1] / (2 * half), 1)}%;animation:seal .5s cubic-bezier(.2,.8,.3,1) {t_contact + 0.05:.2f}s both}}
@keyframes seal{{0%{{opacity:0;transform:scale(.86)}}15%{{opacity:1}}100%{{opacity:1;transform:scale(1)}}}}
.stp,.ssh{{transform-box:fill-box;transform-origin:center;opacity:0;animation:stp {D_ST}s linear {t_in:.2f}s both}}
.ssh{{animation-name:ssh}}
@keyframes stp{{0%{{opacity:0;transform:translate(150px,-170px) scale(1.34);animation-timing-function:cubic-bezier(.3,.6,.4,1)}}
12%{{opacity:1}}31%{{transform:translate(5px,-6px) scale(1.12);animation-timing-function:cubic-bezier(.6,0,1,1)}}
46%{{transform:translate(0,0) scale(1)}}50%{{transform:translate(0,0) scale(.99)}}64%{{transform:translate(0,0) scale(1);animation-timing-function:cubic-bezier(.4,0,.7,.5)}}
88%{{opacity:1}}100%{{opacity:0;transform:translate(140px,-190px) scale(1.36)}}}}
@keyframes ssh{{0%{{opacity:0;transform:translate(178px,-136px) scale(1.4);animation-timing-function:cubic-bezier(.3,.6,.4,1)}}
12%{{opacity:.5}}31%{{opacity:.6;transform:translate(19px,18px) scale(1.2);animation-timing-function:cubic-bezier(.6,0,1,1)}}
46%{{opacity:.85;transform:translate(3px,4px) scale(1.02)}}64%{{opacity:.85;transform:translate(3px,4px) scale(1.02);animation-timing-function:cubic-bezier(.4,0,.7,.5)}}
88%{{opacity:.4}}100%{{opacity:0;transform:translate(170px,-150px) scale(1.45)}}}}
.gl{{opacity:0}}
{"".join(gk)}
.ink path{{animation:dry 1.6s ease-out both}}
@keyframes dry{{from{{fill:{c["wet"]}}}}}
.pen{{animation:pen {T_PEN:.2f}s linear both}}
@keyframes pen{{{pen_kf}}}
@media (max-width:420px){{.dk{{visibility:hidden}}.ad{{transform:{phone_tf}}}
.pen{{animation:pen {T_PEN:.2f}s linear both,pf {T_PEN:.2f}s linear both}}}}
@keyframes pf{{{pct(t_end - 0.05, T_PEN)}%{{opacity:1}}{pct(t_end + 0.3, T_PEN)}%{{opacity:0}}100%{{opacity:0}}}}
@media (prefers-reduced-motion:reduce){{
.mk path,.dt,.fin,.aw,.gd,.pool,.seal,.stp,.ssh,.gl,.ink path,.pen{{animation:none!important}}
.mk path{{stroke-dashoffset:0!important}}.gd,.pool,.stp,.ssh,.gl,.pen{{opacity:0}}
}}
"""
    label = NP.esc(f"{NAME}, handwritten on a sealed envelope." + (f" {NP.plain(CFG['role'])}" if CFG["role"] else ""))
    box = f'x="{fmt(sx - half)}" y="{fmt(sy - half)}" width="{fmt(2 * half)}" height="{fmt(2 * half)}"'
    sbox = f'x="{fmt(ix - hs)}" y="{fmt(iy - hs)}" width="{fmt(2 * hs)}" height="{fmt(2 * hs)}"'
    body = [
        f'<image width="{W}" height="{H}" href="{paper_uri}"/>',
        head, guides, mbody,
        f'<g class="ad">{"".join(role_svg)}</g><g class="dk">{"".join(before_svg)}</g>',
        f'<g clip-path="url(#ev)">{pen_svg(theme)}</g>',
        f'<image class="pool" {box} href="{pool_uri}"/>',
        f'<image class="seal" {box} href="{seal_uri}"/>',
        "".join(f'<image class="gl g{k}" x="{fmt(sx - half + g[1] / S_SEAL)}" y="{fmt(sy - half + g[2] / S_SEAL)}" '
                f'width="{fmt(g[3] / S_SEAL)}" height="{fmt(g[4] / S_SEAL)}" preserveAspectRatio="none" href="{g[0]}"/>'
                for k, g in enumerate(glints) if g),
        f'<g clip-path="url(#ev)"><circle class="ssh" cx="{fmt(ix)}" cy="{fmt(iy)}" r="{fmt(1.16 * SEAL_R)}" fill="url(#ssh)"/>'
        f'<image class="stp" {sbox} href="{parts[theme]["stamp"]}"/></g>',
    ]
    # the pen and the stamp only exist over the envelope: it is the stage, so they are cropped at its edges
    grad = (f'<clipPath id="ev"><rect x="{EX0}" y="{EY0}" width="{EX1 - EX0}" height="{EH}"/></clipPath>'
            '<radialGradient id="ssh"><stop offset=".55" stop-color="#000" stop-opacity=".42"/>'
            '<stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
            f'aria-label="{label}"><title>{label}</title><style>{css}</style><defs>{grad}{pen_defs(theme)}{mdefs}{"".join(amasks)}</defs>{"".join(body)}</svg>')


def pct(t, total):
    return fmt(100 * t / total, 2)


def link_svg(theme, label, kind):
    """A small stationery tag: cotton card with an engraved hairline border, a dab of sealing wax with a
    ring pressed into it, and the label in italic."""
    c = THEMES[theme]
    size = 15.5
    d, w = WR.text_d(SERIF_IT, label, size)
    pad_l, pad_r, Hb = 34, 14, 34
    Wb = math.ceil(pad_l + w + pad_r)
    thin, deep = c["wax"]["thin"], c["wax"]["deep"]
    rng = np.random.default_rng(sum(map(ord, label)))
    ph = rng.uniform(0, 2 * math.pi, 3)
    blob = []
    for k in range(18):
        a_ = 2 * math.pi * k / 18
        r = 7.6 * (1 + 0.06 * math.cos(2 * a_ + ph[0]) + 0.05 * math.cos(3 * a_ + ph[1]) + 0.03 * math.cos(5 * a_ + ph[2]))
        blob.append((17 + r * math.cos(a_), Hb / 2 + r * math.sin(a_)))
    blob_d = "M" + "L".join(f"{fmt(x, 1)} {fmt(y, 1)}" for x, y in blob) + "Z"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wb}" height="{Hb}" viewBox="0 0 {Wb} {Hb}" role="img" aria-label="{NP.esc(label)}">'
            f'<defs><radialGradient id="g" cx=".36" cy=".32" r=".75"><stop offset="0" stop-color="{thin}"/><stop offset="1" stop-color="{deep}"/></radialGradient></defs>'
            f'<rect x=".5" y=".5" width="{Wb - 1}" height="{Hb - 1}" rx="2" fill="{c["btn_bg"]}" stroke="{c["btn_line"]}"/>'
            f'<rect x="3" y="3" width="{Wb - 6}" height="{Hb - 6}" rx="1" fill="none" stroke="{c["btn_line"]}" stroke-width=".6"/>'
            f'<path d="{blob_d}" fill="#000" opacity=".18" transform="translate(.8 1.1)"/>'
            f'<path d="{blob_d}" fill="url(#g)"/>'
            f'<circle cx="17" cy="{Hb / 2}" r="4.6" fill="none" stroke="{deep}" stroke-width=".9" opacity=".7"/>'
            f'<circle cx="17.5" cy="{Hb / 2 + 0.5}" r="4.6" fill="none" stroke="#fff" stroke-width=".5" opacity=".25"/>'
            f'<ellipse cx="14" cy="{Hb / 2 - 3.6}" rx="2.4" ry="1.2" fill="#fff" opacity=".45" transform="rotate(-25 14 {Hb / 2 - 3.6})"/>'
            f'<path fill="{c["btn_text"]}" transform="translate({pad_l} {Hb / 2 + size * 0.3:.2f})" d="{d}"/></svg>')


def main():
    lay = layout_name()
    size = lay["size"]
    # vertical layout: name block, then the address lines, centred on the envelope
    adr = address("light")
    nlines = len(lay["lines"])
    top_ext, bot_ext = 0.62 * size, 0.24 * size  # cap height and descenders of Pinyon, roughly
    gap = 0.14 * size
    block = top_ext + (nlines - 1) * lay["lead"] + bot_ext + (gap + adr["h"] if adr["h"] else 0)
    top = EY0 + (EH - block) / 2 - 2
    base_y = top + top_ext
    addr_top = base_y + (nlines - 1) * lay["lead"] + bot_ext + gap
    glyphs, seq, t_end = build_name(lay, base_y)
    # on a phone: the role alone, as large as the room under the name allows
    room_h = EY1 - 16 - addr_top
    room_w = AX1 + 20 - (lay["xs"][0] + 12)
    phone_k = min(1.7, room_h / adr["role_h"], room_w / adr["role_w"]) if adr["role"] else 1.0
    parts = {"lay": lay, "base_y": base_y, "glyphs": glyphs, "seq": seq, "t_end": t_end,
             "addr_top": addr_top, "phone_k": max(phone_k, 1.0)}
    for theme in ("dark", "light"):
        w, N = render_wax(theme)
        parts["N"] = N
        parts[theme] = {"paper": webp(render_paper(theme), quality=72), "pool": webp(w["pool"], 82), "seal": webp(w["seal"], 82),
                        "stamp": webp(w["stamp"], 80), "NS": w["NS"], "glints": [webp_crop(g, 55, 45, 2 / 3) for g in w["glints"]]}
    for theme in ("dark", "light"):
        NP.write(theme, banner(theme, parts))
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"], link["kind"]))
    print(f"{NAME}: script {size:.0f}px, {len(seq)} pen pieces, written in {t_end:.1f}s")


if __name__ == "__main__":
    main()
