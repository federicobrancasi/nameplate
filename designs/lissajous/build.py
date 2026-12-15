#!/usr/bin/env python3
"""Lissajous: the name on an oscilloscope in X-Y mode.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs lissajous

The banner is a green-phosphor oscilloscope screen in its bezel (dark in the dark theme, light grey in the
light one). From the first frame the beam rings up out of a flat trace into the name, written in Hershey's
single-stroke sans the way a vector display writes text, and holds it while a bright write spot with a
comet tail runs along it. Then the trace collapses, the name's afterglow fades, and the beam dances through
a turning 3:2 Lissajous figure that tunes to 5:4, folds back into a flat trace and rings up into the name
again.
All vector, played by SMIL: the beam is one path per figure whose `d` is morphed, drawn several times
through <use> for the glow; the write spot follows the name with <animateMotion>. Only the soft bloom
around the still name and the readouts is a small pre-blurred WebP. The role and the "before" line are
the scope's readouts, the emphasis in inverse video.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hershey
import nameplate as NP

CFG = NP.config()
NAME = CFG["name"]
G = hershey.load("futural")

# ---- geometry (px) ------------------------------------------------------------
W = 846
NAME_W = 600.0      # widest name line
CAP_MAX = 84.0      # cap height of the name
READ_CAP = 14.0     # cap height of the readouts
BEZEL = 12.0        # frame around the screen
FOOT = 6.0          # empty space under the frame, so the buttons sit at the right distance

# ---- timing (s) -----------------------------------------------------------------
# The loop opens on the name: it rings up out of a flat trace from the very first frame and holds; then the
# trace collapses, the Lissajous figure plays and folds back into a flat trace as wide as the name's, which
# hands over to the name's own flat trace just before the loop starts again.
T = 16.4
NAME_HOLD = 1.45                    # the ring-up ends
NAME_OFF0, NAME_OFF1 = 10.0, 10.35  # the name collapses
LIS_ON0, LIS_ON1 = 10.4, 11.2       # the Lissajous figure rings up
LIS_MORPH0, LIS_MORPH1 = 13.4, 14.1 # 3:2 tunes to 5:4
LIS_OFF0, LIS_OFF1 = 15.4, 15.85    # the figure collapses to a flat trace
SWAP = 16.05                        # the name's flat trace takes over
TAIL = 14           # dots in the write spot's comet tail

_SCREEN = {
    "glass0": "#0b130e", "glass1": "#030604", "lip": "#000000",
    "grid": "#3a6a50", "grid_op": ".5",
    "halo": "#00ff66", "mid": "#3dff90", "core": "#e6fff0", "ghost": "#4fe08a",
    "read": "#8dffb6", "inv_bg": "#7dffab", "inv_fg": "#03130a",
    "glow": [(14, ".05"), (8, ".10"), (4.4, ".30"), (2.6, ".85")], "core_w": 1.25,
}
THEMES = {
    "dark": dict(_SCREEN, bezel0="#1a2025", bezel1="#0f1317", bezel_line="#2b3339", bevel0="#05080a", bevel1="#323b42"),
    "light": dict(_SCREEN, bezel0="#eef0ed", bezel1="#d6dad5", bezel_line="#bfc4be", key_ink="#1f2a24",
                  bevel0="#9aa09a", bevel1="#fbfcfa"),
}


def fmt(v):
    s = f"{v:.1f}"
    if s.endswith(".0"):
        s = s[:-2]
    if s == "-0":
        s = "0"
    return s


def fmt3(v):
    return f"{v:.4f}".rstrip("0").rstrip(".") if v else "0"


# ---- text as beam strokes -------------------------------------------------------
def _turn(a, b, c):
    v1 = (b[0] - a[0], b[1] - a[1])
    v2 = (c[0] - b[0], c[1] - b[1])
    l1, l2 = math.hypot(*v1), math.hypot(*v2)
    if l1 == 0 or l2 == 0:
        return 180
    return math.degrees(math.acos(max(-1, min(1, (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)))))


def smooth(pts, scale):
    """Catmull-Rom through the Hershey vertices (font units), keeping sharp corners sharp."""
    n = len(pts)
    if n < 3:
        return pts
    closed = pts[0] == pts[-1]
    corner = [False] * n
    for i in range(1, n - 1):
        corner[i] = _turn(pts[i - 1], pts[i], pts[i + 1]) > 50
    if closed:
        corner[0] = corner[-1] = _turn(pts[-2], pts[0], pts[1]) > 50
    else:
        corner[0] = corner[-1] = True

    def prev(i):
        if corner[i]:
            return (2 * pts[i][0] - pts[i + 1][0], 2 * pts[i][1] - pts[i + 1][1])
        return pts[i - 1] if i > 0 else pts[-2]

    def nxt(i):
        if corner[i]:
            return (2 * pts[i][0] - pts[i - 1][0], 2 * pts[i][1] - pts[i - 1][1])
        return pts[i + 1] if i < n - 1 else pts[1]

    out = [pts[0]]
    for i in range(n - 1):
        p1, p2 = pts[i], pts[i + 1]
        if corner[i] and corner[i + 1]:
            out.append(p2)
            continue
        p0, p3 = prev(i), nxt(i + 1)
        k = max(1, min(6, round(math.hypot(p2[0] - p1[0], p2[1] - p1[1]) * scale / 4.5)))
        for j in range(1, k + 1):
            t = j / k
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * (2 * p1[c] + (-p0[c] + p2[c]) * t + (2 * p0[c] - 5 * p1[c] + 4 * p2[c] - p3[c]) * t2
                                    + (-p0[c] + 3 * p1[c] - 3 * p2[c] + p3[c]) * t3) for c in range(2)))
    return out


def text_strokes(text, cap, x0, baseline, align="left", smooth_it=True):
    """Strokes in px for `text` in Hershey futural with cap height `cap`. Returns (strokes, width)."""
    s = cap / 21.0
    strokes, dots, w = hershey.word(G, text)
    if align == "center":
        x0 -= w * s / 2
    elif align == "right":
        x0 -= w * s
    out = []
    for st in strokes:
        pts = smooth(st, s) if smooth_it else st
        out.append([(x0 + px * s, baseline + (py - hershey.BASELINE) * s) for px, py in pts])
    for dx, dy in dots:
        r = max(0.12 * s, 0.75)
        if cap < 30:  # small text: the two dots of a diaeresis would merge, so spread them a little
            pair = [q for q in dots if q != (dx, dy) and abs(q[1] - dy) < 0.1 and abs(q[0] - dx) < 5]
            if pair:
                dx += 1.3 if dx > pair[0][0] else -1.3
                dy -= 2.6
                r = 0.5
        x, y = x0 + dx * s, baseline + (dy - hershey.BASELINE) * s
        out.append([(x + r * math.cos(a * math.pi / 2), y + r * math.sin(a * math.pi / 2)) for a in range(5)])
    return out, w * s


def text_width(text, cap):
    return hershey.word(G, text)[2] * cap / 21.0


def path_d(strokes, cx=0.0, cy=0.0, gx=1.0, gy=1.0):
    """One path: M per stroke, relative l between points, rounded on absolute positions so nothing drifts."""
    parts = []
    for st in strokes:
        pts = [(round((cx + gx * (x - cx)) * 10), round((cy + gy * (y - cy)) * 10)) for x, y in st]
        nums = " ".join(f"{fmt((bx - ax) / 10)} {fmt((by - ay) / 10)}" for (ax, ay), (bx, by) in zip(pts, pts[1:]))
        parts.append(f"M{fmt(pts[0][0] / 10)} {fmt(pts[0][1] / 10)}l{nums}")
    return "".join(parts).replace(" -", "-")


def wrap_runs(runs, cap, max_w):
    """Word-wrap [(text, emph)] runs. Returns lines of [(text, emph, space_before)]."""
    words, pending = [], False
    for text, emph in runs:
        for i, w in enumerate(text.split(" ")):
            if i > 0:
                pending = True
            if w:
                words.append((w, emph, pending and bool(words)))
                pending = False
    lines, cur = [], []

    def width(ws):
        return text_width("".join((" " if sp and k else "") + w for k, (w, _, sp) in enumerate(ws)), cap)

    for w in words:
        if cur and width(cur + [w]) > max_w:
            lines.append(cur)
            cur = [(w[0], w[1], False)]
        else:
            cur.append(w)
    if cur:
        lines.append(cur)
    out = []
    for ws in lines:
        line = []
        for w, e, sp in ws:
            if line and line[-1][1] == e:
                line[-1] = (line[-1][0] + (" " if sp else "") + w, e, line[-1][2])
            else:
                line.append((w, e, sp and bool(line)))
        out.append(line)
    return out


# ---- layout ---------------------------------------------------------------------
def layout():
    lines = NP.split_two(NAME)
    widths = [hershey.word(G, l)[2] for l in lines]
    s = min(NAME_W / max(widths), CAP_MAX / 21.0)
    cap = 21 * s
    pitch = 31 * s if len(lines) > 1 else 0
    name_h = cap + pitch
    top_row = BEZEL + 30.0                 # baseline of the top readouts
    name_top = top_row + 40
    baselines = [name_top + cap + i * pitch for i in range(len(lines))]
    name_bottom = baselines[-1] + 7 * s    # descenders
    cx, cy = W / 2, name_top + name_h / 2
    strokes = []
    for l, b in zip(lines, baselines):
        strokes += text_strokes(l, cap, cx, b, align="center")[0]
    rows = []
    y = name_bottom + 34
    for key in ("role", "before"):
        if CFG[key]:
            for line in wrap_runs(NP.spans(CFG[key]), READ_CAP, W - 2 * BEZEL - 110):
                rows.append((line, y))
                y += READ_CAP * 1.9
    bottom = math.ceil((rows[-1][1] if rows else name_bottom) + 20 + BEZEL)
    return dict(lines=lines, s=s, cap=cap, cx=cx, cy=cy, strokes=strokes, rows=rows, H=bottom + int(FOOT), HF=bottom,
                top_row=top_row, name_w=max(widths) * s, name_h=name_h)


def lissajous(n, ax, ay, cx, cy, a, b, phi):
    return [[(cx + ax * math.sin(a * 2 * math.pi * i / n + phi), cy - ay * math.sin(b * 2 * math.pi * i / n))
             for i in range(n + 1)]]


def bloom_uri(strokes, H, layers, rgb, k=0.5):
    """The phosphor bloom around static strokes, pre-blurred into a small WebP (cheap to draw while animating)."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    import base64
    import io
    w, h = math.ceil(W * k), math.ceil(H * k)
    acc = Image.new("L", (w, h), 0)
    for width, blur, gain in layers:
        im = Image.new("L", (w * 2, h * 2), 0)
        dr = ImageDraw.Draw(im)
        r = width * k
        for st in strokes:
            pts = [(x * k * 2, y * k * 2) for x, y in st]
            dr.line(pts, fill=255, width=max(1, round(width * k * 2)), joint="curve")
            for x, y in (pts[0], pts[-1]):
                dr.ellipse([x - r, y - r, x + r, y + r], fill=255)
        im = im.resize((w, h), Image.LANCZOS).filter(ImageFilter.GaussianBlur(blur * k))
        acc = ImageChops.add(acc, im.point(lambda v, g=gain: min(255, int(v * g))))
    out = Image.new("RGBA", (w, h), tuple(rgb) + (0,))
    out.putalpha(acc)
    buf = io.BytesIO()
    out.save(buf, "WEBP", quality=80, alpha_quality=80, method=6)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


def glass_uri(w, h, k=0.5):
    """The screen's glass: a lit centre, darker edges and a soft reflection top left, baked into one small WebP
    so the animation doesn't refill three gradients every frame."""
    import numpy as np
    from PIL import Image, ImageDraw
    import base64
    import io
    pw, ph = math.ceil(w * k), math.ceil(h * k)
    u = (np.arange(pw) + 0.5)[None, :] / pw
    v = (np.arange(ph) + 0.5)[:, None] / ph
    g0, g1 = np.array(hex_rgb(_SCREEN["glass0"]), float), np.array(hex_rgb(_SCREEN["glass1"]), float)
    d = np.clip(np.hypot(u - 0.5, v - 0.46) / 0.72, 0, 1)[..., None]
    rgb = g0 + (g1 - g0) * d
    vig = np.clip((np.hypot(u - 0.5, v - 0.5) / 0.75 - 0.55) / 0.45, 0, 1) * 0.55
    rgb *= (1 - vig)[..., None]
    dg = np.hypot(u - 0.22, (v - 0.05) / 0.9) / 0.5
    glare = np.interp(dg, [0, 0.6, 1], [0.075, 0.02, 0])
    rgb = rgb + (255 - rgb) * glare[..., None]
    img = Image.fromarray(np.clip(rgb + 0.5, 0, 255).astype("uint8"), "RGB").convert("RGBA")
    mask = Image.new("L", (pw * 4, ph * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, pw * 4 - 1, ph * 4 - 1], radius=16 * k * 4, fill=255)
    img.putalpha(mask.resize((pw, ph), Image.LANCZOS))
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=92, alpha_quality=90, method=6)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode()


def hex_rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


# ---- SVG pieces ---------------------------------------------------------------------
EASE = "0.4 0 0.2 1"


def anim(attr, kt, vals, splines=None, discrete=False):
    mode = 'calcMode="discrete" ' if discrete else (f'calcMode="spline" keySplines="{";".join(splines)}" ' if splines else "")
    return (f'<animate attributeName="{attr}" dur="{fmt3(T)}s" repeatCount="indefinite" {mode}'
            f'keyTimes="{";".join(fmt3(k / T) for k in kt)}" values="{";".join(str(v) for v in vals)}"/>')


def beam_layers(c, href, grad=None):
    out = []
    for w, op in c["glow"]:
        col = c["halo"] if w > 6 else (f"url(#{grad})" if grad and w < 4 else c["mid"])
        out.append(f'<use href="#{href}" stroke="{col}" stroke-opacity="{op}" stroke-width="{w}"/>')
    out.append(f'<use href="#{href}" stroke="{c["core"] if not grad else "url(#" + grad + "c)"}" stroke-width="{c["core_w"]}"/>')
    return "".join(out)


def readout(runs, x, baseline, c, cap=READ_CAP, align="left"):
    """Readout text drawn by the beam, emphasised runs in inverse video. runs: [(text, emph, space)].
    Returns (svg, strokes) so the caller can add the bloom."""
    total = text_width("".join((" " if sp else "") + t for t, _, sp in runs), cap)
    xx = x - total / 2 if align == "center" else (x - total if align == "right" else x)
    paths, inv, all_st = [], [], []
    for t, e, sp in runs:
        if sp:
            xx += text_width(" ", cap)
        st, w = text_strokes(t, cap, xx, baseline)
        d = path_d(st)
        if e:
            pad = 4.5
            inv.append(f'<rect x="{fmt(xx - pad)}" y="{fmt(baseline - cap - 4.5)}" width="{fmt(w + 2 * pad)}" '
                       f'height="{fmt(cap + 9)}" rx="1.5" fill="{c["inv_bg"]}"/>'
                       f'<path d="{d}" stroke="{c["inv_fg"]}" stroke-width="1.5"/>')
            all_st.append([(xx - pad, baseline - cap / 2), (xx + w + pad, baseline - cap / 2)])
        else:
            paths.append(d)
            all_st += st
        xx += w
    svg = f'<path d="{"".join(paths)}"/>' + "".join(inv)
    return svg, all_st


def build_svg(theme, L, blooms):
    c = THEMES[theme]
    H, HF, cx, cy, strokes = L["H"], L["HF"], L["cx"], L["cy"], L["strokes"]
    full = path_d(strokes)

    # the name: flat trace -> rings up (from the first frame) -> holds -> collapses -> flat until the loop ends
    ring = [1.16, 0.9, 1.05, 0.985]
    flat = path_d(strokes, cx, cy, 1, 0)
    vals = [flat] + [path_d(strokes, cx, cy, 1, g) for g in ring] + [full, full, flat, flat]
    kt = [0] + [NAME_HOLD * f for f in (0.26, 0.5, 0.71, 0.86)] + [NAME_HOLD, NAME_OFF0, NAME_OFF1, T]
    name_anim = anim("d", kt, vals, ["0.2 0.7 0.4 1"] + [EASE] * (len(kt) - 2))

    # the Lissajous figure: flat -> rings up -> 3:2 turns -> becomes 5:4 -> collapses to the name's flat width
    ay = L["name_h"] / 2 + 16
    ax = min(L["name_w"] / 2 + 10, ay * 2.1)
    n = 360
    lv = [path_d(lissajous(n, L["name_w"] / 2, 0, cx, cy, 3, 2, math.pi / 2))] * 2
    lk = [0, LIS_ON0]
    lv.append(path_d(lissajous(n, ax, ay * 1.14, cx, cy, 3, 2, math.pi / 2)))
    lk.append(LIS_ON0 + (LIS_ON1 - LIS_ON0) * 0.55)
    seq = [(3, 2, math.pi / 2 + math.pi * 0.6 * k / 8, LIS_ON1 + (LIS_MORPH0 - LIS_ON1) * k / 8) for k in range(9)]
    seq += [(5, 4, math.pi * 0.25 + math.pi * 0.3 * k / 5, LIS_MORPH1 + (LIS_OFF0 - LIS_MORPH1) * k / 5) for k in range(6)]
    for a, b, phi, t in seq:
        lv.append(path_d(lissajous(n, ax, ay, cx, cy, a, b, phi)))
        lk.append(t)
    last = seq[-1]
    lv += [path_d(lissajous(n, L["name_w"] / 2, 0, cx, cy, last[0], last[1], last[2]))] * 2
    lk += [LIS_OFF1, T]
    ls = ["0 0 1 1" if LIS_ON1 <= lk[i] < LIS_OFF0 and not (LIS_MORPH0 <= lk[i] < LIS_MORPH1) else EASE
          for i in range(len(lk) - 1)]
    lis_anim = anim("d", lk, lv, ls)

    def vis(on, off):
        return anim("opacity", [0, on, off], [0 if on > 0 else 1, 1, 0], discrete=True)

    gk = [0, NAME_OFF0, NAME_OFF0 + 0.25, NAME_OFF0 + 0.8, NAME_OFF0 + 1.6, NAME_OFF0 + 2.8, T]
    ghost_anim = anim("opacity", gk, [0, 0, 0.55, 0.28, 0.1, 0, 0])
    bk = [0, NAME_HOLD * 0.5, NAME_HOLD + 0.3, NAME_OFF0, NAME_OFF0 + 0.3, T]
    bloom_anim = anim("opacity", bk, [0, 0, 1, 1, 0, 0])

    # where the beam stops and turns it dwells longer, so stroke ends glow brighter
    ends = []
    for st in strokes:
        if math.hypot(st[0][0] - st[-1][0], st[0][1] - st[-1][1]) > 1:
            ends += [st[0], st[-1]]
    hot = "".join(f"M{fmt(x)} {fmt(y)}h.01" for x, y in ends)

    # the write spot: a glowing dot that runs along the name (animateMotion jumps over pen-up moves)
    sp = T / 7
    passes = int((NAME_OFF0 - NAME_HOLD) // sp)
    spot = (f'<g opacity="0">{anim("opacity", [0, NAME_HOLD, NAME_HOLD + passes * sp], [0, 1, 0], discrete=True)}'
            + "".join(f'<g opacity="{fmt3(0.55 * (1 - k / TAIL) ** 1.4)}"><circle r="{fmt(2.9 - 1.5 * k / TAIL)}" fill="{c["core"]}"/>'
                      f'<animateMotion dur="{fmt3(sp)}s" begin="{fmt3(NAME_HOLD - 0.0055 * k)}s" repeatCount="indefinite" '
                      f'calcMode="paced"><mpath href="#ng"/></animateMotion></g>' for k in range(TAIL, 0, -1))
            + f'<g><circle r="16" fill="url(#sg)"/><circle r="2.6" fill="#fff"/>'
            f'<animateMotion dur="{fmt3(sp)}s" begin="{fmt3(NAME_HOLD)}s" repeatCount="indefinite" calcMode="paced">'
            f'<mpath href="#ng"/></animateMotion></g></g>')
    # and one that runs round the Lissajous figure (a single subpath, so a moving dash works)
    lspot = "".join(f'<use href="#lj" stroke="{col}" stroke-width="{w}" stroke-opacity="{op}" stroke-dasharray="{ln} 200">'
                    f'<animate attributeName="stroke-dashoffset" dur="1.6s" repeatCount="indefinite" values="{ln};{ln - 100}"/></use>'
                    for ln, w, col, op in ((6, 3.2, c["core"], ".45"), (0.6, 4.6, "#ffffff", "1")))

    # the screen
    B = BEZEL
    sx0, sy0, sx1, sy1 = B, B, W - B, HF - B
    frame = (f'<rect x=".75" y=".75" width="{W - 1.5}" height="{HF - 1.5}" rx="{B + 14}" fill="url(#bz)" '
             f'stroke="{c["bezel_line"]}" stroke-width="1.5"/>'
             f'<rect x="{sx0 - 1.5}" y="{sy0 - 1.5}" width="{sx1 - sx0 + 3}" height="{sy1 - sy0 + 3}" rx="17.5" fill="{c["lip"]}"/>')
    glass = (f'<image x="{sx0}" y="{sy0}" width="{sx1 - sx0}" height="{sy1 - sy0}" preserveAspectRatio="none" href="{blooms["glass"]}"/>'
             f'<rect x="{sx0 - 2.5}" y="{sy0 - 2.5}" width="{sx1 - sx0 + 5}" height="{sy1 - sy0 + 5}" rx="18.5" fill="none" '
             f'stroke="url(#bv)" stroke-width="1.2"/>')
    div = (W - 2 * B - 70) / 10
    xs = [cx + k * div for k in range(-5, 6)]
    nrows = max(1, int(((HF - 2 * B - 24) / 2) // div))
    ys = [cy + k * div for k in range(-nrows, nrows + 1)]
    grid = [f"M{fmt(x)} {fmt(ys[0])}V{fmt(ys[-1])}" for x in xs] + [f"M{fmt(xs[0])} {fmt(y)}H{fmt(xs[-1])}" for y in ys]
    ticks = [f"M{fmt(cx + k * div / 5)} {fmt(cy - 4)}v8" for k in range(-25, 26)]
    ticks += [f"M{fmt(cx - 4)} {fmt(cy + k * div / 5)}h8" for k in range(-5 * nrows, 5 * nrows + 1)]
    grid_svg = (f'<g stroke="{c["grid"]}" stroke-opacity="{c["grid_op"]}"><path d="{"".join(grid)}" stroke-dasharray="1 3.4"/>'
                f'<path d="{"".join(ticks)}"/></g>')

    rd = blooms["readouts_svg"]
    rx = cx + text_width("X-Y", READ_CAP) / 2 + text_width("  ", READ_CAP)
    mid = (LIS_MORPH0 + LIS_MORPH1) / 2
    ratio = (f'<g opacity="0">{vis(NAME_OFF1, mid)}{readout([("3:2", False, False)], rx, L["top_row"], c)[0]}</g>'
             f'<g opacity="0">{vis(mid, SWAP)}{readout([("5:4", False, False)], rx, L["top_row"], c)[0]}</g>')
    title = NAME + (f" — {NP.plain(CFG['role'])}" if CFG["role"] else "")
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="{NP.esc(title)}">
<title>{NP.esc(title)}</title>
<defs>
<linearGradient id="bz" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["bezel0"]}"/><stop offset="1" stop-color="{c["bezel1"]}"/></linearGradient>
<linearGradient id="bv" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["bevel0"]}"/><stop offset="1" stop-color="{c["bevel1"]}"/></linearGradient>
<radialGradient id="sg"><stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset=".25" stop-color="{c["mid"]}" stop-opacity=".55"/><stop offset="1" stop-color="{c["halo"]}" stop-opacity="0"/></radialGradient>
<radialGradient id="lg" gradientUnits="userSpaceOnUse" cx="{fmt(cx)}" cy="{fmt(cy)}" r="{fmt(ax * 1.08)}" gradientTransform="translate(0 {fmt(cy)}) scale(1 {fmt3(ay / ax)}) translate(0 {fmt(-cy)})"><stop offset=".2" stop-color="{c["halo"]}"/><stop offset="1" stop-color="{c["mid"]}"/></radialGradient>
<radialGradient id="lgc" gradientUnits="userSpaceOnUse" cx="{fmt(cx)}" cy="{fmt(cy)}" r="{fmt(ax * 1.08)}" gradientTransform="translate(0 {fmt(cy)}) scale(1 {fmt3(ay / ax)}) translate(0 {fmt(-cy)})"><stop offset=".15" stop-color="{c["mid"]}"/><stop offset=".85" stop-color="{c["core"]}"/><stop offset="1" stop-color="#fff"/></radialGradient>
<path id="nm" d="{full}">{name_anim}</path>
<path id="lj" pathLength="100" d="{lv[0]}">{lis_anim}</path>
<path id="ng" d="{full}"/>
<image id="bn" href="{blooms["name"]}" width="{W}" height="{H}" preserveAspectRatio="none"/>
<path id="hs" d="{hot}" stroke="#fff" stroke-width="3" stroke-opacity=".7"/>
</defs>
<style>.st{{visibility:hidden}}@media (prefers-reduced-motion:reduce){{.mv{{visibility:hidden}}.st{{visibility:visible}}}}</style>
{frame}{glass}
<g fill="none" stroke-width="1" stroke-linecap="round" stroke-linejoin="round">
{grid_svg}
<image href="{blooms["readouts"]}" width="{W}" height="{H}" preserveAspectRatio="none" opacity=".8"/>
<g stroke="{c["read"]}" stroke-width="1.35">{rd}<g class="mv">{ratio}</g></g>
<g class="mv">
<g opacity="0">{bloom_anim}<use href="#bn"/></g>
<g stroke="{c["ghost"]}" stroke-width="2.4" opacity="0">{ghost_anim}<use href="#ng"/></g>
<g>{anim("opacity", [0, NAME_OFF1, SWAP], [1, 0, 1], discrete=True)}{beam_layers(c, "nm")}</g>
<g opacity="0">{bloom_anim}<use href="#hs"/></g>
{spot}
<g opacity="0">{vis(NAME_OFF1, SWAP)}{beam_layers(c, "lj", grad="lg")}{lspot}</g>
</g>
<g class="st"><use href="#bn"/>{beam_layers(c, "ng")}<use href="#hs"/></g>
</g>
</svg>'''


def link_svg(theme, label):
    """A front-panel key: the label in the readout font, glowing on a dark key (dark) or printed on a grey key (light)."""
    c = THEMES[theme]
    pad = 14
    cap = min(10.5, 10.5 * (300 - 2 * pad) / max(1.0, text_width(label.upper(), 10.5)))
    st, w = text_strokes(label.upper(), cap, 0, 0)
    Wb, Hb = math.ceil(w + 2 * pad), 30
    d = path_d([[(x + pad, y + 20) for x, y in s] for s in st])
    if theme == "dark":
        body = (f'<rect x="1" y="1" width="{Wb - 2}" height="{Hb - 2}" rx="6" fill="{c["glass1"]}" stroke="{c["bezel_line"]}" '
                f'stroke-width="1.5"/><g fill="none" stroke-linecap="round" stroke-linejoin="round">'
                f'<path d="{d}" stroke="{c["halo"]}" stroke-opacity=".25" stroke-width="4"/>'
                f'<path d="{d}" stroke="{c["read"]}" stroke-width="1.4"/></g>')
    else:
        body = (f'<rect x="1" y="1" width="{Wb - 2}" height="{Hb - 2}" rx="6" fill="url(#k)" stroke="{c["bezel_line"]}" '
                f'stroke-width="1.5"/><path d="M7 {Hb - 1.75}H{Wb - 7}" stroke="#a9aea8" stroke-width="1"/>'
                f'<path d="{d}" fill="none" stroke="{c["key_ink"]}" stroke-width="1.45" stroke-linecap="round" stroke-linejoin="round"/>')
        body = (f'<defs><linearGradient id="k" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["bezel0"]}"/>'
                f'<stop offset="1" stop-color="{c["bezel1"]}"/></linearGradient></defs>' + body)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wb}" height="{Hb}" viewBox="0 0 {Wb} {Hb}" role="img" '
            f'aria-label="{NP.esc(label)}">{body}</svg>')


def main():
    L = layout()
    c = THEMES["dark"]
    cx = L["cx"]
    rd, rd_st = [], []
    div = (W - 2 * BEZEL - 70) / 10
    x0, x1 = cx - 5 * div, cx + 5 * div
    items = [([("CH1 1V  CH2 1V", False, False)], x0 + 6, L["top_row"], "left"),
             ([("X-Y", False, False)], cx, L["top_row"], "center")]
    if CFG["website"]:
        items.append(([(CFG["website"], False, False)], x1 - 6, L["top_row"], "right"))
    items += [(line, cx, y, "center") for line, y in L["rows"]]
    for runs, x, y, al in items:
        svg, st = readout(runs, x, y, c, align=al)
        rd.append(svg)
        rd_st += st
    blooms = {
        "glass": glass_uri(W - 2 * BEZEL, L["HF"] - 2 * BEZEL),
        "readouts_svg": "".join(rd),
        "readouts": bloom_uri(rd_st, L["H"], [(2.0, 2.5, 0.5)], hex_rgb(c["halo"])),
        "name": bloom_uri(L["strokes"], L["H"], [(3.0, 2.5, 0.75), (5.0, 9.0, 0.32), (10.0, 34.0, 0.16)], hex_rgb(c["halo"])),
    }
    for theme in ("dark", "light"):
        NP.write(theme, build_svg(theme, L, blooms))
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"]))
    print(f"{NAME}: {sum(len(s) for s in L['strokes'])} beam points, H {L['H']}")


if __name__ == "__main__":
    main()
