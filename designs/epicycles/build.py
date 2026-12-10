#!/usr/bin/env python3
"""Epicycles: a name written in script by a chain of turning circles.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs epicycles

The banner is one SVG. The name is set in Hershey's single-stroke script, chained into one closed curve
(pen-up jumps included), and its Fourier series drawn as a chain of really rotating circles (nested <g>
elements turned by CSS keyframes) whose last arm is the pen. The role and "before" lines sit under the
plate. Needs numpy, fontTools and uharfbuzz.
"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import epicycles as E
import hershey
import nameplate as NP
from nptext import rich_lines, rich_path, text_path, fit

CFG = NP.config()
NAME = CFG["name"]

# ---- timing (seconds) -------------------------------------------------------
P = 8.0  # one turn of the slowest circle = one pass of the pen over the whole name
T = 2 * P  # loop: pass 1 writes the name, pass 2 re-inks it, then it fades
FADE = 1.2  # trail fades out in the last FADE seconds
JUMP_TAIL = 0.14  # the comet's tail catches up with the pen at the end of a stroke

# ---- stage geometry -----------------------------------------------------------
W = 846
H = 436  # the plate's height; compute() sets it from the name and the lines under the plate
NAME_W = 620.0  # width of the lockup in px
NAME_H = 310.0  # tallest the lockup may get ("Federico / Brancasi" is 304 px; short names hit this limit)
TOP_M, BOT_M = 52, 80  # plate top to the name, and the name to the plate's bottom (the time rule and caption)
H_MIN = 340  # a wide, short name still gets a plate this tall
MAX_H = 506  # the whole banner at most: with the link buttons under it, it fits above the fold of a laptop
TEXT_GAP = 2  # plate bottom to the role's ascenders
PAD = 3  # under the last line's descenders: the banner ends right after its ink
BARW = 360  # length of the time rule under the name
REF_LEN = 661.0  # pen path length (font units) of "Federico / Brancasi", drawn with 200 circles
M = 8192  # samples per pass
SLANT = 0.25  # the script leans right; accents follow it

SERIF = NP.font("InstrumentSerif", "InstrumentSerif-Regular.ttf")
SERIF_IT = NP.font("InstrumentSerif", "InstrumentSerif-Italic.ttf")
MONO = NP.font("GeistMono", "GeistMono[wght].ttf")

THEMES = {
    "dark": dict(
        ink="#e6edf3", accent="#ffb060", ring="#8da2c0", arm="#d3dcea", ghost="#8b949e",
        axis="#8b949e", label="#8b949e", spot="#1b2431", spot_a=0.9, text="#e6edf3", muted="#8b949e",
    ),
    "light": dict(
        ink="#1f2328", accent="#d9480f", ring="#5b6b82", arm="#364152", ghost="#57606a",
        axis="#57606a", label="#6e7781", spot="#e9eef5", spot_a=0.9, text="#1f2328", muted="#59636e",
    ),
}


def compute():
    g = hershey.load("scripts")
    lines = NP.split_two(NAME)
    laid = [hershey.word(g, ln, slant=SLANT) for ln in lines]
    strokes, dots = [], []
    w0 = laid[0][2]
    for n, (s, d, w) in enumerate(laid):
        s = E.merge_close(s) if s else s
        dx = 0.0 if n == 0 else (w0 - w) / 2 + 4
        dy = 34.0 * n
        strokes += [[(x + dx, y + dy) for x, y in st] for st in s]
        dots += [(x + dx, y + dy) for x, y in d]
    xs = [p[0] for s in strokes for p in s]
    ys = [p[1] for s in strokes for p in s]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    # The plate hugs the name; a long role or "before" line leaves it less room (and the name shrinks).
    global H
    _, hd = text_block("dark", phone=False)
    below = TEXT_GAP + hd + PAD if hd else 0
    S = min(NAME_W / (x1 - x0), NAME_H / (y1 - y0), max(120.0, MAX_H - below - TOP_M - BOT_M) / (y1 - y0))
    name_h = (y1 - y0) * S
    H = round(max(H_MIN, name_h + TOP_M + BOT_M))
    ox = (W - (x1 - x0) * S) / 2 - x0 * S
    oy = TOP_M + (H - TOP_M - BOT_M - name_h) / 2 - y0 * S

    def tx(p):
        return (p[0] * S + ox, p[1] * S + oy)

    # Longer names need more circles to keep the letters crisp (200 for "Federico Brancasi").
    length = sum(math.dist(a, b) for s in strokes for a, b in zip(s, s[1:]))
    ncirc = int(round(min(160, max(100, 100 * (length / REF_LEN) ** 0.5))))
    strokes_px = [[tx(p) for p in s] for s in strokes]
    dots_px = [tx(d) for d in dots]
    segs, weights = E.build_path(strokes_px, jump_weight=0.8, min_jump=18.0)
    z, ranges = E.sample_curve(segs, weights, M)
    co = E.fourier(z, ncirc)
    return dict(strokes=strokes_px, dots=dots_px, z=z, ranges=ranges, co=co, S=S, ncirc=ncirc, length=length,
                name_top=y0 * S + oy, name_h=name_h)


def fmt(v, nd=2):
    s = f"{v:.{nd}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def chain_svg(co):
    """Nested rotating groups, biggest circle first (one <g> per circle, 200 deep).

    Group i is the frame of circle i: it sits on the tip of arm i-1 and turns by (k_i - k_{i-1}) turns per
    pass relative to its parent, so that its arm is exactly c_i * exp(i k_i w t) in the page.
    """
    order = sorted((k for k in co if k != 0), key=lambda k: -abs(co[k]))
    parts, css = [], []
    prev_k, prev_c = 0, co[0]
    for n, k in enumerate(order):
        c = co[k]
        r = abs(c)
        dk = k - prev_k
        tx, ty = prev_c.real, prev_c.imag
        sign = "" if dk > 0 else "-"
        css.append(
            f"@keyframes h{n}{{from{{transform:translate({fmt(tx,3)}px,{fmt(ty,3)}px) rotate(0deg)}}"
            f"to{{transform:translate({fmt(tx,3)}px,{fmt(ty,3)}px) rotate({sign}360deg)}}}}"
        )
        inner = []
        if n > 0 and abs(prev_c) >= 10:
            inner.append('<circle class="j" r="1.8"/>')
        if r >= 2.2:
            rc = "r1" if r >= 40 else ("r2" if r >= 10 else "r3")
            inner.append(f'<circle class="{rc}" r="{fmt(r)}"/>')
        if r >= 1.0:
            ac = "a1" if r >= 10 else ("a2" if r >= 3 else "a3")
            inner.append(f'<path class="{ac}" d="M0 0L{fmt(c.real, 2)} {fmt(c.imag, 2)}"/>')
        parts.append(
            f'<g class="h" transform="translate({fmt(tx, 3)} {fmt(ty, 3)})" '
            f'style="animation-name:h{n};animation-duration:{P / abs(dk):.7f}s">' + "".join(inner)
        )
        prev_k, prev_c = k, c
    pen = f'<g transform="translate({fmt(prev_c.real, 3)} {fmt(prev_c.imag, 3)})"><circle class="glow" r="9"/><circle class="pen" r="3.1"/></g>'
    return "".join(parts) + pen + "</g>" * len(order), css, co[0], order


def pen_positions(co, order):
    t = np.arange(M) / M
    p = co[0] * np.ones(M, complex)
    for k in order:
        p = p + co[k] * np.exp(2j * math.pi * k * t)
    return p


def pct(t):
    return t / T * 100.0


COMET_WINDOWS = (("c", 16.0), ("t", 54.0))  # core and tail


def simplify(points, eps):
    """Douglas-Peucker on a polyline of complex points; returns the kept indices."""
    keep = {0, len(points) - 1}
    stack = [(0, len(points) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        seg = points[j] - points[i]
        mid = points[i + 1 : j] - points[i]
        if abs(seg) < 1e-9:
            dist = np.abs(mid)
        else:
            dist = np.abs((mid * np.conj(seg)).imag) / abs(seg)
        n = int(np.argmax(dist))
        if dist[n] > eps:
            m = i + 1 + n
            keep.add(m)
            stack.append((i, m))
            stack.append((m, j))
    return sorted(keep)


def build_trail(info, p):
    """Per-stroke paths and the keyframes that draw them in step with the circles."""
    ranges = info["ranges"]
    paths, css = [], []
    for j, (a, b) in enumerate(ranges):
        full = np.round(p[a : b + 1] * 10) / 10
        kept = simplify(full, 0.12)
        idx = [a + i for i in kept]
        pts = full[kept]
        cum = np.concatenate([[0], np.cumsum(np.abs(np.diff(pts)))])
        L = float(cum[-1])
        times = np.array(idx) / M * P
        d = "M" + f"{fmt(pts[0].real,1)} {fmt(pts[0].imag,1)}" + "L" + " ".join(
            f"{fmt(q.real, 1)} {fmt(q.imag, 1)}" for q in pts[1:]
        )
        stops = [0]
        last = 0.0
        for i in range(1, len(idx) - 1):
            if cum[i] - last >= 9.0:
                stops.append(i)
                last = cum[i]
        stops.append(len(idx) - 1)
        ta, tb = float(times[0]), float(times[-1])
        paths.append(dict(d=d, L=L, ta=ta, tb=tb))

        # persistent ink: dashoffset = L - s(t); invisible (opacity 0) until the pen arrives
        kf = [f"0%{{stroke-dashoffset:{fmt(L,1)};opacity:0;animation-timing-function:step-end}}"]
        kf.append(f"{fmt(pct(ta),3)}%{{stroke-dashoffset:{fmt(L,1)};opacity:1;animation-timing-function:linear}}")
        for i in stops[1:]:
            kf.append(f"{fmt(pct(times[i]),3)}%{{stroke-dashoffset:{fmt(L-cum[i],1)}}}")
        kf.append(f"{fmt(pct(T-FADE),3)}%{{stroke-dashoffset:0;opacity:1}}")
        kf.append("100%{stroke-dashoffset:0;opacity:0}")
        css.append(f"@keyframes k{j}{{{''.join(kf)}}}")

        # comets: a window of length w that ends at the pen, dashoffset = w - s(t)
        for tag, w in COMET_WINDOWS:
            def one(t0):
                out = [f"{fmt(pct(t0+ta),3)}%{{stroke-dashoffset:{fmt(w,1)};animation-timing-function:linear}}"]
                for i in stops[1:]:
                    out.append(f"{fmt(pct(t0+times[i]),3)}%{{stroke-dashoffset:{fmt(w-cum[i],1)}}}")
                out.append(f"{fmt(pct(t0+tb+JUMP_TAIL),3)}%{{stroke-dashoffset:{fmt(-L,1)};animation-timing-function:step-end}}")
                return out
            ck = [f"0%{{stroke-dashoffset:{fmt(w,1)};animation-timing-function:step-end}}"]
            ck += one(0.0) + one(P)
            ck.append(f"100%{{stroke-dashoffset:{fmt(w,1)}}}")
            css.append(f"@keyframes {tag}{j}{{{''.join(ck)}}}")
    return paths, css


def build_dots(info):
    """i-dots: they appear when the pen has passed the stem of the i."""
    dots, ranges, zs = info["dots"], info["ranges"], info["z"]
    css = []
    for n, (dx, dy) in enumerate(dots):
        best, bi = 1e9, None
        for a, b in ranges:
            for i in range(a, b + 1, 4):
                d = math.hypot(zs[i].real - dx, zs[i].imag - (dy + 7))
                if d < best:
                    best, bi = d, i
        t = bi / M * P + 0.1
        css.append(
            f"@keyframes d{n}{{0%,{fmt(pct(t),3)}%{{opacity:0;transform:scale(0)}}{fmt(pct(t+0.16),3)}%{{opacity:1;transform:scale(1.6)}}"
            f"{fmt(pct(t+0.45),3)}%{{opacity:1;transform:scale(1)}}{fmt(pct(T-FADE),3)}%{{opacity:1;transform:scale(1)}}100%{{opacity:0;transform:scale(1)}}}}"
        )
    return dots, css


# ---- small typesetting helper ---------------------------------------------------
def runs(items, x=0.0, y=0.0):
    """items: [(text, fontfile, size, dy, tracking, variations, fill_override)] -> (svg, width)."""
    out = []
    for it in items:
        text, fontfile, size = it[0], it[1], it[2]
        dy = it[3] if len(it) > 3 else 0.0
        tr = it[4] if len(it) > 4 else 0.0
        var = it[5] if len(it) > 5 else None
        fl = it[6] if len(it) > 6 else None
        d, w, _, _ = text_path(fontfile, text, size, tr, var)
        a = f' fill="{fl}"' if fl else ""
        out.append(f'<path{a} transform="translate({fmt(x,2)} {fmt(y+dy,2)})" d="{d}"/>')
        x += w + tr
    return "".join(out), x


PHONE_ZOOM = 1.3  # below 420 px wide the drawing is magnified about the name, up to this much, to fill the column
PHONE_ROLE = (42, 40, 38)  # phone role sizes to try, largest first: the first that leaves the name (about) its full zoom
PH_TOP, PH_GAP, PH_PAD = 6, 26, 9  # phone: plate top to the name, name to the role, role to the banner's bottom
FONTS = {False: SERIF, True: SERIF_IT}
ROLE_W = 760  # widest a role line may be


def text_block(theme, phone, role_size=None):
    """Role and 'before' lines under the plate. Returns (svg, height), from the top of the first line's ascenders
    (y = 0) to the bottom of the last line's descenders.

    Desktop: role at 31 px and the 'before' line at 19 px, as in the original README. Phone (the banner is
    shown at ~0.42x): the role alone, larger, so it stays readable.
    """
    c = THEMES[theme]
    out, base, last = [], None, 0
    role_size = role_size or (PHONE_ROLE[0] if phone else 31)
    before_size = 0 if phone else 19
    if CFG["role"]:
        for line, w in rich_lines(NP.spans(CFG["role"]), FONTS, role_size, ROLE_W):
            svg, _ = rich_path(line, FONTS, role_size)
            base = role_size * 0.74 if base is None else base + role_size * 1.29
            out.append(f'<g transform="translate({fmt((W - w) / 2, 2)} {fmt(base, 2)})" fill="{c["text"]}">{svg}</g>')
        last = role_size
    if CFG["before"] and before_size:
        for n, (line, w) in enumerate(rich_lines(NP.spans(CFG["before"]), {False: SERIF_IT, True: SERIF_IT}, before_size, ROLE_W)):
            svg, _ = rich_path(line, {False: SERIF_IT, True: SERIF_IT}, before_size)
            if base is None:
                base = before_size * 0.74
            else:
                base += before_size * 1.47 if n else role_size * 0.36 + 3 + before_size * 1.05
            out.append(f'<g transform="translate({fmt((W - w) / 2, 2)} {fmt(base, 2)})" fill="{c["muted"]}">{svg}</g>')
        last = before_size
    return "".join(out), (base + 0.215 * last if out else 0.0)


def phone_layout(info, total_h):
    """Where things go below 420 px wide, in the banner's one height: (role size, its top, zoom, name top, plate
    height). The role sits at the bottom, over the plate's HUD band (hidden there), and the plate is cut above it."""
    name_h, best = info["name_h"], None
    for size in PHONE_ROLE:
        _, hp = text_block("dark", phone=True, role_size=size)
        top = total_h - PH_PAD - hp if hp else total_h
        room = (min(H, top - PH_GAP) if hp else H - PH_TOP) - PH_TOP
        z = min(PHONE_ZOOM, room / name_h)
        if best is None or z > best[2] + 1e-6:
            best = (size, top, z, room)
        if z >= 0.97 * PHONE_ZOOM:  # a smaller role only when it buys the name a real part of its zoom
            break
    size, top, z, room = best
    return size, top, z, PH_TOP + (room - z * name_h) / 2, min(H, top - 8)


def stage_svg(theme, info, chain, origin, paths, trail_css, dots, dots_css):
    c = THEMES[theme]
    ox, oy = origin.real, origin.imag
    vx, vy, vw, vh = 0, 0, W, H
    k = 1.0
    sw = 2.1 * k

    desk, hd = text_block(theme, phone=False)
    total_h = math.ceil(H + TEXT_GAP + hd + PAD) if hd else H
    p_size, p_top, p_zoom, p_name, p_h = phone_layout(info, total_h)
    mob, hp = text_block(theme, phone=True, role_size=p_size)
    phone_all = (f"translate({fmt(W/2,1)}px,{fmt(p_name,2)}px) scale({p_zoom:.4f}) "
                 f"translate({fmt(-W/2,1)}px,{fmt(-info['name_top'],2)}px)")

    css = f"""
svg{{overflow:hidden}}
.ax{{fill:none;stroke:url(#axh);stroke-width:{.8*k:g}}}
.ay{{fill:none;stroke:url(#axv);stroke-width:{.8*k:g}}}
.r1,.r2,.r3{{fill:none;stroke:{c['ring']}}}
.r1{{stroke-width:{.95*k:g};stroke-opacity:.44}}
.r2{{stroke-width:{.75*k:g};stroke-opacity:.32}}
.r3{{stroke-width:{.6*k:g};stroke-opacity:.17}}
.a1,.a2,.a3{{fill:none;stroke:{c['arm']}}}
.a1{{stroke-width:{.9*k:g};stroke-opacity:.72}}
.a2{{stroke-width:{.75*k:g};stroke-opacity:.4}}
.a3{{stroke-width:{.6*k:g};stroke-opacity:.17}}
.j{{fill:{c['arm']};fill-opacity:.8}}
.pen{{fill:{c['accent']}}}
.glow{{fill:{c['accent']};fill-opacity:.2}}
.ink{{fill:none;stroke:{c['ink']};stroke-width:{sw};stroke-linecap:round;stroke-linejoin:round;stroke-opacity:.95}}
.c{{fill:none;stroke:{c['accent']};stroke-width:{sw+0.9};stroke-linecap:butt;stroke-linejoin:round}}
.t{{fill:none;stroke:{c['accent']};stroke-width:{sw+0.2};stroke-linecap:butt;stroke-linejoin:round;stroke-opacity:.5}}
.dot{{fill:{c['ink']};transform-box:fill-box;transform-origin:center}}
.gh{{fill:none;stroke:{c['ghost']};stroke-width:{sw};stroke-opacity:.13;stroke-linecap:round;stroke-linejoin:round}}
.bar{{fill:none;stroke:{c['axis']};stroke-opacity:.42;stroke-width:.8}}
.pg{{fill:none;stroke:{c['accent']};stroke-width:1.3;stroke-dasharray:{BARW} {BARW};stroke-dashoffset:{BARW};animation:prog {P}s linear infinite}}
.sw{{fill:{c['accent']};animation:sweep {P}s linear infinite}}
@keyframes prog{{to{{stroke-dashoffset:0}}}}
@keyframes sweep{{to{{transform:translateX({BARW}px)}}}}
.lab{{fill:{c['label']}}}
.h{{animation-timing-function:linear;animation-iteration-count:infinite}}
.ink,.c,.t,.dot{{animation-duration:{T}s;animation-iteration-count:infinite;animation-timing-function:linear}}
.ph{{visibility:hidden}}
{chr(10).join(trail_css)}
{chr(10).join(dots_css)}
@media (max-width:420px){{
.all{{transform:{phone_all}}}
.pl{{clip-path:url(#platep)}}
.r1,.r2,.r3{{stroke-width:1.6}}
.a1,.a2,.a3{{stroke-width:1.5}}
.ink{{stroke-width:3.8}}
.gh{{stroke-width:3.8}}
.c{{stroke-width:5.2}}
.t{{stroke-width:4.2}}
.ax,.ay{{stroke-width:1.3}}
.lab,.bar,.pg,.sw{{visibility:hidden}}
.dk{{visibility:hidden}}
.ph{{visibility:visible}}
}}
@media (prefers-reduced-motion:reduce){{
.h,.ink,.c,.t,.dot,.pg,.sw{{animation:none!important}}
}}
"""
    body = []
    body.append(
        "<defs>"
        f'<clipPath id="plate"><rect width="{W}" height="{H}"/></clipPath>'
        f'<clipPath id="platep"><rect width="{W}" height="{fmt(p_h,1)}"/></clipPath>'
        f'<radialGradient id="sp" gradientUnits="userSpaceOnUse" cx="{fmt(ox,1)}" cy="{fmt(oy,1)}" r="330" '
        f'gradientTransform="translate({fmt(ox,1)} {fmt(oy,1)}) scale(1 .52) translate({fmt(-ox,1)} {fmt(-oy,1)})">'
        f'<stop offset="0" stop-color="{c["spot"]}" stop-opacity="{c["spot_a"]}"/><stop offset=".55" stop-color="{c["spot"]}" stop-opacity="{c["spot_a"]*0.38:.2f}"/>'
        f'<stop offset="1" stop-color="{c["spot"]}" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="axh" gradientUnits="userSpaceOnUse" x1="{vx}" y1="0" x2="{vx+vw}" y2="0">'
        f'<stop offset="0" stop-color="{c["axis"]}" stop-opacity="0"/><stop offset=".16" stop-color="{c["axis"]}" stop-opacity=".5"/>'
        f'<stop offset=".84" stop-color="{c["axis"]}" stop-opacity=".5"/><stop offset="1" stop-color="{c["axis"]}" stop-opacity="0"/></linearGradient>'
        f'<linearGradient id="axv" gradientUnits="userSpaceOnUse" x1="0" y1="{vy}" x2="0" y2="{vy+vh}">'
        f'<stop offset="0" stop-color="{c["axis"]}" stop-opacity="0"/><stop offset=".2" stop-color="{c["axis"]}" stop-opacity=".5"/>'
        f'<stop offset=".8" stop-color="{c["axis"]}" stop-opacity=".5"/><stop offset="1" stop-color="{c["axis"]}" stop-opacity="0"/></linearGradient>'
        "</defs>"
    )
    body.append(f'<rect x="{vx}" y="{vy}" width="{vw}" height="{vh}" fill="url(#sp)"/>')
    # axes + ticks
    step = 52
    tx, ty = [], []
    for i in range(-12, 13):
        x = ox + i * step
        if i and vx + 30 < x < vx + vw - 30:
            tx.append(f"M{fmt(x,1)} {fmt(oy-3.5,1)}v7")
        y = oy + i * step
        if i and vy + 30 < y < vy + vh - 30:
            ty.append(f"M{fmt(ox-3.5,1)} {fmt(y,1)}h7")
    body.append(f'<path class="ax" d="M{vx} {fmt(oy,1)}H{vx+vw}{"".join(tx)}"/>')
    body.append(f'<path class="ay" d="M{fmt(ox,1)} {vy}V{vy+vh}{"".join(ty)}"/>')

    lab = []
    re_svg, re_w = runs([("Re", SERIF_IT, 15)])
    im_svg, im_w = runs([("Im", SERIF_IT, 15)])
    lab.append(f'<g transform="translate({W-34-re_w} {fmt(oy-9,1)})">{re_svg}</g>')
    lab.append(f'<g transform="translate({fmt(ox+9,1)} 34)">{im_svg}</g>')
    wv = {"wght": 400}
    f_svg, f_w = runs(
        [
            ("z(t) = ∑ c", MONO, 11.5, 0, 0, wv),
            ("k", MONO, 8, 3, 0, wv),
            (" e", MONO, 11.5, 0, 0, wv),
            ("2πikt", MONO, 8, -5.5, 0, wv),
        ]
    )
    lab.append(f'<g transform="translate(28 {H-24})">{f_svg}</g>')
    caption = f"{NAME}, drawn with {2 * info['ncirc']} circles."
    cap_size = fit(SERIF_IT, caption, 17, 440, min_size=12)
    cap_svg, cap_w = runs([(caption, SERIF_IT, cap_size)])
    lab.append(f'<g transform="translate({fmt((W-cap_w)/2,1)} {H-22})">{cap_svg}</g>')
    body.append(f'<g class="lab">{"".join(lab)}</g>')

    # a time rule: the accent dot crosses it once per turn of the slowest circle (one pass of the pen)
    bx, by = (W - BARW) / 2, H - 50
    ticks = "".join(f"M{fmt(bx + BARW * i / 4, 1)} {by - 3}v6" for i in range(5))
    t0_svg, t0_w = runs([("0", MONO, 9.5, 0, 0, wv)])
    t1_svg, t1_w = runs([("T", MONO, 9.5, 0, 0, wv)])
    body.append(
        f'<g class="bar"><path d="M{fmt(bx,1)} {by}h{BARW}{ticks}"/></g>'
        f'<g class="lab"><g transform="translate({fmt(bx-18,1)} {by+3.4})">{t0_svg}</g><g transform="translate({fmt(bx+BARW+10,1)} {by+3.4})">{t1_svg}</g></g>'
        f'<path class="pg" d="M{fmt(bx,1)} {by}h{BARW}"/><circle class="sw" cx="{fmt(bx,1)}" cy="{by}" r="2.6"/>'
    )

    for j, pt in enumerate(paths):
        body.append(f'<path class="gh" d="{pt["d"]}"/>')
    for j, pt in enumerate(paths):
        body.append(
            f'<path class="ink" style="stroke-dasharray:{fmt(pt["L"],1)} {fmt(pt["L"],1)};animation-name:k{j}" d="{pt["d"]}"/>'
        )
    for tag, w in COMET_WINDOWS[::-1]:
        for j, pt in enumerate(paths):
            body.append(
                f'<path class="{tag}" style="stroke-dasharray:{fmt(w,1)} {fmt(pt["L"]+2*w,1)};stroke-dashoffset:{fmt(w,1)};animation-name:{tag}{j}" d="{pt["d"]}"/>'
            )
    for n, (dx, dy) in enumerate(dots):
        body.append(f'<circle class="dot" cx="{fmt(dx,1)}" cy="{fmt(dy,1)}" r="{2.7*k:g}" style="animation-name:d{n}"/>')
    body.append(chain)
    text = (f'<g class="dk" transform="translate(0 {H + TEXT_GAP})">{desk}</g>' if hd else "") + (
        f'<g class="ph" transform="translate(0 {fmt(p_top, 2)})">{mob}</g>' if hp else "")
    label = NP.esc(f"{NAME}, written in script by a chain of {2 * info['ncirc']} rotating circles."
                   + (f" {NP.plain(CFG['role'])}" if CFG["role"] else ""))
    size = f'width="{W}" height="{total_h}" viewBox="0 0 {W} {total_h}"'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" {size} role="img" aria-label="{label}"><title>{label}</title>'
        f"<style>{css}</style>" + body[0] + '<g class="pl" clip-path="url(#plate)"><g class="all">' + "".join(body[1:]) + "</g></g>"
        + text + "</svg>"
    )


def link_svg(theme, label):
    """A link button in the plate's style: the label in Geist Mono capitals, an accent arrow, a hairline under it."""
    c = THEMES[theme]
    items = [(label.upper(), MONO, 12.5, 0, 1.1, {"wght": 480}), (" ↗", MONO, 12.5, 0, 0, {"wght": 400}, c["accent"])]
    svg_t, w_t = runs(items, x=0, y=11)  # the capitals start 2 px from the top: no built-in margin above
    w = math.ceil(w_t + 2)
    pad = 12
    W_ = w + 2 * pad
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W_}" height="28" viewBox="0 0 {W_} 28" role="img" '
        f'aria-label="{NP.esc(label)}" fill="{c["text"]}"><g transform="translate({pad} 0)">{svg_t}</g>'
        f'<path d="M{pad} 18.5H{w + pad}" stroke="{c["muted"]}" stroke-opacity=".55" stroke-width="1" fill="none"/></svg>'
    )


def main():
    info = compute()
    co = info["co"]
    chain, chain_css, origin, order = chain_svg(co)
    p = pen_positions(co, order)
    paths, trail_css = build_trail(info, p)
    trail_css = trail_css + chain_css
    dots, dots_css = build_dots(info)
    for theme in ("dark", "light"):
        NP.write(theme, stage_svg(theme, info, chain, origin, paths, trail_css, dots, dots_css))
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"]))
    print(f"{NAME}: {len(order)} circles, {len(paths)} strokes, path length {info['length']:.0f}, scale {info['S']:.2f}")


if __name__ == "__main__":
    main()
