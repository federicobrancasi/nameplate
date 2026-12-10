#!/usr/bin/env python3
"""Powers of Ten: a name written by a chain of turning circles, filmed from inside the pen.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs powers-of-ten

The banner is one SVG: the Fourier machine of Epicycles (the name in Hershey's single-stroke script,
drawn by a chain of 200 or more really rotating circles), filmed by a camera. A visitor first sees the
finished name; then the camera dives 120x into the nib, pulls back exponentially while it tracks the pen
writing the name again, and holds. Time is warped with the zoom (slow motion when close), and every part
(the turning chain, the camera, the ink, the comet, the HUD) is driven from one shared time-warp tau(t),
so they always agree. The role and "before" lines sit under the plate, in Instrument Serif; each link becomes
an underlined Geist Mono button with an accent arrow, as in Epicycles (link_svg).
See epicycles.py for the Fourier maths and warp.py for the time-warp and the camera.
Needs numpy, fontTools and uharfbuzz.
"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import epicycles as E
import hershey
import nameplate as NP
import warp as WP
from nptext import fit, measure, missing, rich_lines, rich_path, text_path

CFG = NP.config()
NAME = CFG["name"]

# ---- stage geometry -----------------------------------------------------------
W = 846
H = 420  # the plate's height; compute() sets it from the name and the lines under the plate
NAME_W = 620.0  # width of the lockup in px
NAME_H = 310.0  # tallest the lockup may get ("Federico / Brancasi" is 304 px; short names hit this limit)
TOP_M, BOT_M = 48, 76  # plate top to the name, and the name to the plate's bottom (the time rule and caption)
H_MIN = 340  # a wide, short name still gets a plate this tall
MAX_H = 490  # the whole banner at most: with the link buttons under it, it fits above the fold of a laptop
TEXT_GAP = 6  # plate bottom to the role's ascenders
PAD = 3  # under the last line's descenders: the banner ends right after its ink
BARW = 300
REF_LEN = 661.0  # pen path length (font units) of "Federico / Brancasi", drawn with 200 circles
M = 8192  # samples per pass
FINE = 8  # extra sampling of the ink (it is seen 120x magnified)
SLANT = 0.25  # the script leans right; accents follow it

THEMES = {
    "dark": dict(
        ink="#e6edf3", accent="#ffb060", ring="#8da2c0", arm="#d3dcea", ghost="#8b949e",
        axis="#8b949e", label="#8b949e", grid="#8da2c0", spot="#1b2431", spot_a=0.9, text="#e6edf3",
        muted="#8b949e", bg="#0d1117", arm_a=0.78, ring_a=0.5,
        depth=[(0, "#7b93b8"), (0.45, "#c9d4e6"), (0.8, "#f3d2ad"), (1, "#ffb060")],
    ),
    "light": dict(
        ink="#1f2328", accent="#d9480f", ring="#5b6b82", arm="#364152", ghost="#57606a",
        axis="#57606a", label="#6e7781", grid="#5b6b82", spot="#e9eef5", spot_a=0.9, text="#1f2328",
        muted="#59636e", bg="#ffffff", arm_a=0.8, ring_a=0.5,
        depth=[(0, "#5b6b82"), (0.45, "#374151"), (0.8, "#8a4a2c"), (1, "#d9480f")],
    ),
}


def fmt(v, nd=2):
    s = f"{v:.{nd}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    if s in ("-0", ""):
        return "0"
    if s.startswith("0."):
        return s[1:]
    if s.startswith("-0."):
        return "-" + s[2:]
    return s


def smooth(a, b, x):
    u = np.clip((np.asarray(x, float) - a) / (b - a), 0.0, 1.0)
    return u * u * (3 - 2 * u)


# ---- the name and its Fourier series -------------------------------------------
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
    segs, weights = E.build_path(strokes_px, jump_weight=0.8, min_jump=18.0, close_frac=WP.CLOSE_FRAC)
    z, ranges = E.sample_curve(segs, weights, M)
    co = E.fourier(z, ncirc)
    return dict(strokes=strokes_px, dots=dots_px, z=z, ranges=ranges, co=co, S=S, ncirc=ncirc, length=length,
                name_h=name_h)


def pct(t, T):
    return t / T * 100.0


# ---- the chain -----------------------------------------------------------------
def chain_svg(co, warp, buckets):
    """Nested turning groups, biggest circle first (one <g> per circle, 200 deep).

    Group i sits on the tip of arm i-1 (CSS translate) and turns (k_i - k_{i-1}) * 360 * tau(t) degrees
    relative to its parent (CSS rotate, keyframes at the warp's knots with one shared cubic timing curve
    per segment), so its arm is exactly c_i exp(2 pi i k_i tau(t)) on the page.
    The first group of every size bucket also carries that bucket's stroke-opacity (inherited by the
    rings and arms below it, so the tiny circles fade in only when the camera is close enough).
    """
    order = sorted((k for k in co if k != 0), key=lambda k: -abs(co[k]))
    T = warp.T
    parts, css = [], []
    prev_k, prev_c = 0, co[0]
    seen = set()
    for n, k in enumerate(order):
        c = co[k]
        r = abs(c)
        dk = k - prev_k
        tx, ty = prev_c.real, prev_c.imag
        kf = []
        for j, (tk, tauk) in enumerate(zip(warp.kt, warp.ktau)):
            a = 360.0 * dk * tauk
            tf = warp.kbez[j] if j < len(warp.kbez) else None
            s = f"{fmt(pct(tk, T), 3)}%{{rotate:{fmt(a, 2)}deg"
            if tf:
                s += f";animation-timing-function:{tf}"
            kf.append(s + "}")
        css.append(f"@keyframes h{n}{{{''.join(kf)}}}")
        b = buckets["of"](r)
        cls, names = "h", f"h{n}"
        if b not in seen:
            seen.add(b)
            cls += f" q{b}"
            names += f",qa{b}"
        inner = f'<circle class="r" r="{fmt(r, 3)}"/><path class="a" d="M0 0L{fmt(c.real, 3)} {fmt(c.imag, 3)}"/>'
        parts.append(
            f'<g class="{cls}" style="translate:{fmt(tx, 3)}px {fmt(ty, 3)}px;animation-name:{names}">' + inner
        )
        prev_k, prev_c = k, c
    pen = (
        f'<g style="translate:{fmt(prev_c.real, 3)}px {fmt(prev_c.imag, 3)}px"><g class="pz"><g class="pm">'
        '<circle class="glow" r="17"/><circle class="pen" r="3.1"/></g></g></g>'
    )
    return "".join(parts) + pen + "</g>" * len(order), css, order


def pen_at(co, taus):
    ks = np.array([k for k in co], float)
    cs = np.array([co[k] for k in co], complex)
    out = np.zeros(len(taus), complex)
    for i in range(0, len(taus), 4096):
        tt = taus[i : i + 4096]
        with np.errstate(all="ignore"):  # spurious FP flags from some BLAS builds (macOS Accelerate)
            out[i : i + 4096] = np.exp(2j * math.pi * np.outer(tt, ks)) @ cs
    return out


def simplify(points, tol):
    """Douglas-Peucker on complex points with a per-point tolerance; returns kept indices."""
    keep = {0, len(points) - 1}
    stack = [(0, len(points) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        seg = points[j] - points[i]
        mid = points[i + 1 : j] - points[i]
        if abs(seg) < 1e-12:
            dist = np.abs(mid)
        else:
            dist = np.abs((mid * np.conj(seg)).imag) / abs(seg)
        rel = dist / tol[i + 1 : j]
        n = int(np.argmax(rel))
        if rel[n] > 1.0:
            m = i + 1 + n
            keep.add(m)
            stack.append((i, m))
            stack.append((m, j))
    return sorted(keep)


COMETS = (("c", 15.0), ("t", 50.0))  # core and tail, world px at 1x
COMET_EXP = 0.8  # windows shrink as Z^-0.8 when close (so they stay a short streak on screen)
JUMP_TAIL = 0.14


def build_trail(info, co, warp):
    T = warp.T
    ranges = info["ranges"]
    paths, css = [], []
    for j, (a, b) in enumerate(ranges):
        ia, ib = a * FINE, b * FINE
        taus = np.arange(ia, ib + 1) / (M * FINE)
        full = pen_at(co, taus)
        times = warp.t_of_tau(taus)
        zs = warp.Z(times)
        zmax_seen = np.maximum(zs, warp.zseen(full))
        tol = np.clip(0.16 / zmax_seen, 0.0015, 0.12)
        kept = simplify(full, tol)
        pts = full[kept]
        ts = times[kept]
        zk = zmax_seen[kept]
        cum = np.concatenate([[0], np.cumsum(np.abs(np.diff(pts)))])
        L = float(cum[-1])

        def nd(z):
            return 1 if z < 1.6 else (2 if z < 14 else 3)

        d = "M" + f"{fmt(pts[0].real, nd(zk[0]))} {fmt(pts[0].imag, nd(zk[0]))}L" + " ".join(
            f"{fmt(q.real, nd(zz))} {fmt(q.imag, nd(zz))}" for q, zz in zip(pts[1:], zk[1:])
        )
        stops = [0]
        last_s, last_t = 0.0, ts[0]
        for i in range(1, len(pts) - 1):
            zi = warp.Z(np.array([ts[i]]))[0]
            if cum[i] - last_s >= 9.0 or (zi > 1.01 and ts[i] - last_t >= 1 / 20) or (cum[i] - last_s) * zi >= 60:
                stops.append(i)
                last_s, last_t = cum[i], ts[i]
        stops.append(len(pts) - 1)
        ta, tb = float(ts[0]), float(ts[-1])
        zdraw = warp.Z(ts[stops])
        varying = float(zdraw.max()) > 1.01
        paths.append(dict(d=d, L=L, ta=ta, tb=tb, varying=varying))
        Lr = fmt(L, 2)
        # persistent ink: dashoffset = L - s(t); invisible until the pen arrives
        if ta <= 1e-6:
            kf = [f"0%{{stroke-dashoffset:{Lr};opacity:1;animation-timing-function:linear}}"]
        else:
            kf = [f"0%{{stroke-dashoffset:{Lr};opacity:0;animation-timing-function:step-end}}"]
            kf.append(f"{fmt(pct(ta, T), 4)}%{{stroke-dashoffset:{Lr};opacity:1;animation-timing-function:linear}}")
        for i in stops[1:]:
            kf.append(f"{fmt(pct(ts[i], T), 4)}%{{stroke-dashoffset:{fmt(L - cum[i], 3)}}}")
        kf.append("100%{stroke-dashoffset:0;opacity:1}")
        css.append(f"@keyframes k{j}{{{''.join(kf)}}}")
        # comets: a window w that ends at the pen; dasharray w G, dashoffset w - s(t)
        for tag, w0 in COMETS:
            G = L + 2 * w0
            ck = [f"0%{{stroke-dashoffset:{fmt(w0, 2)};animation-timing-function:step-end}}"]
            for n_, i in enumerate(stops):
                z = float(zdraw[n_])
                w = w0 * z ** (-COMET_EXP)
                s = f"{fmt(pct(ts[i], T), 4)}%{{stroke-dashoffset:{fmt(w - cum[i], 3)}"
                if varying:
                    s += f";stroke-dasharray:{fmt(w, 3)} {fmt(G, 1)}"
                if n_ == 0:
                    s += ";animation-timing-function:linear"
                ck.append(s + "}")
            w_end = w0 * float(zdraw[-1]) ** (-COMET_EXP)
            te = min(tb + JUMP_TAIL, T - 0.01)
            s = f"{fmt(pct(te, T), 4)}%{{stroke-dashoffset:{fmt(-L, 2)};animation-timing-function:step-end"
            if varying:
                s += f";stroke-dasharray:{fmt(w_end, 3)} {fmt(G, 1)}"
            ck.append(s + "}")
            ck.append(f"100%{{stroke-dashoffset:{fmt(w0, 2)}}}")
            css.append(f"@keyframes {tag}{j}{{{''.join(ck)}}}")
    return paths, css


def build_dots(info, co, warp):
    """i-dots: they pop in when the pen has passed the stem of the i."""
    dots, ranges, zs = info["dots"], info["ranges"], info["z"]
    T = warp.T
    css = []
    for n, (dx, dy) in enumerate(dots):
        best, bi = 1e9, None
        for a, b in ranges:
            for i in range(a, b + 1, 4):
                d = math.hypot(zs[i].real - dx, zs[i].imag - (dy + 7))
                if d < best:
                    best, bi = d, i
        t = float(warp.t_of_tau(np.array([bi / M]))[0]) + 0.1
        css.append(
            f"@keyframes d{n}{{0%,{fmt(pct(t, T), 3)}%{{opacity:0;transform:scale(0)}}{fmt(pct(t + 0.16, T), 3)}%{{opacity:1;transform:scale(1.6)}}"
            f"{fmt(pct(t + 0.45, T), 3)}%{{opacity:1;transform:scale(1)}}100%{{opacity:1;transform:scale(1)}}}}"
        )
    return dots, css


# ---- small typesetting helper ---------------------------------------------------
def runs(items, x=0.0, y=0.0):
    """items: [(text, fontfile, size, dy, tracking, variations, fill_override)] -> (svg, width)."""
    out = []
    for it in items:
        text, font, size = it[0], it[1], it[2]
        dy = it[3] if len(it) > 3 else 0.0
        tr = it[4] if len(it) > 4 else 0.0
        var = it[5] if len(it) > 5 else None
        fl = it[6] if len(it) > 6 else None
        d, w, _, _ = text_path(font, text, size, tr, var)
        a = f' fill="{fl}"' if fl else ""
        out.append(f'<path{a} transform="translate({fmt(x, 2)} {fmt(y + dy, 2)})" d="{d}"/>')
        x += w + tr
    return "".join(out), x


MONO = NP.font("GeistMono", "GeistMono[wght].ttf")
ITA = NP.font("InstrumentSerif", "InstrumentSerif-Italic.ttf")
REG = NP.font("InstrumentSerif", "InstrumentSerif-Regular.ttf")


def kf_series(name, times, values, T, prop, unit="", nd=4):
    """@keyframes with linear interpolation of one property through (time, value) samples."""
    out = []
    for t, v in zip(times, values):
        if isinstance(v, str):
            val = v
        else:
            val = f"{fmt(v, nd)}{unit}"
        out.append(f"{fmt(pct(t, T), 4)}%{{{prop}:{val}}}")
    return f"@keyframes {name}{{{''.join(out)}}}"


def grid_paths(ox, oy, s, box):
    x0, y0, x1, y1 = box
    xs = np.arange(math.ceil((x0 - ox) / s), math.floor((x1 - ox) / s) + 1) * s + ox
    ys = np.arange(math.ceil((y0 - oy) / s), math.floor((y1 - oy) / s) + 1) * s + oy
    nd = 0 if s >= 10 else 1
    d = []
    for x in xs:
        if abs(x - ox) < 1e-6:
            continue
        d.append(f"M{fmt(x, nd)} {fmt(y0, nd)}V{fmt(y1, nd)}")
    for y in ys:
        if abs(y - oy) < 1e-6:
            continue
        d.append(f"M{fmt(x0, nd)} {fmt(y, nd)}H{fmt(x1, nd)}")
    return "".join(d)


PHONE_ZOOM = 1.22  # below 420 px wide the camera is magnified about the name, up to this much
PHONE_ROLE = (42, 40, 38)  # phone role sizes to try, largest first: the first that leaves the name (about) its full zoom
PH_M, PH_PAD = 7, 9  # phone: frame edge to the name, and role to the banner's bottom
SBX, SBY = 36, 42  # the scale bar, top left
FONTS = {False: REG, True: ITA}
ROLE_W = 760  # widest a role line may be


def balanced(runs_, fonts, size, max_w):
    """rich_lines() with the line count it needs at max_w, but lines as even as possible (no lone last word)."""
    lines = rich_lines(runs_, fonts, size, max_w)
    if len(lines) < 2:
        return lines
    lo, hi = sum(w for _, w in lines) / len(lines), max_w
    for _ in range(12):
        mid = (lo + hi) / 2
        if len(rich_lines(runs_, fonts, size, mid)) == len(lines):
            hi = mid
        else:
            lo = mid
    return rich_lines(runs_, fonts, size, hi)


def text_block(theme, phone, role_size=None):
    """Role and 'before' lines under the plate. Returns (svg, height), from the top of the first line's ascenders
    (y = 0) to the bottom of the last line's descenders.

    Desktop: the role in Instrument Serif at 31 px (*emphasis* in italic) and the 'before' line in italic at
    19 px, as in the original README. Phone (the banner is shown at ~0.42x): the role alone, larger.
    """
    c = THEMES[theme]
    out, base, last = [], None, 0
    role_size = role_size or (PHONE_ROLE[0] if phone else 31)
    before_size = 0 if phone else 19
    if CFG["role"]:
        for line, w in balanced(NP.spans(CFG["role"]), FONTS, role_size, ROLE_W):
            svg, _ = rich_path(line, FONTS, role_size)
            base = role_size * 0.74 if base is None else base + role_size * 1.29
            out.append(f'<g transform="translate({fmt((W - w) / 2, 2)} {fmt(base, 2)})" fill="{c["text"]}">{svg}</g>')
        last = role_size
    if CFG["before"] and before_size:
        ita = {False: ITA, True: ITA}
        for n, (line, w) in enumerate(balanced(NP.spans(CFG["before"]), ita, before_size, ROLE_W)):
            svg, _ = rich_path(line, ita, before_size)
            if base is None:
                base = before_size * 0.74
            else:
                base += before_size * 1.47 if n else role_size * 0.36 + 3 + before_size * 1.05
            out.append(f'<g transform="translate({fmt((W - w) / 2, 2)} {fmt(base, 2)})" fill="{c["muted"]}">{svg}</g>')
        last = before_size
    return "".join(out), (base + 0.215 * last if out else 0.0)


def phone_layout(info, total_h):
    """Where things go below 420 px wide, in the banner's one height: (role size, its top, zoom, name centre,
    frame height). The role sits at the bottom, over the plate's HUD band (hidden there); the frame is cut above it."""
    name_h, best = info["name_h"], None
    for size in PHONE_ROLE:
        _, hp = text_block("dark", phone=True, role_size=size)
        top = total_h - PH_PAD - hp if hp else total_h
        frame = min(H, top - 8)
        z = min(PHONE_ZOOM, (frame - 2 * PH_M) / name_h)
        if best is None or z > best[2] + 1e-6:
            best = (size, top, z, frame)
        if z >= 0.97 * PHONE_ZOOM:  # a smaller role only when it buys the name a real part of its zoom
            break
    size, top, z, frame = best
    return size, top, z, frame / 2, frame


def stage_svg(theme, info, parts):
    c = THEMES[theme]
    warp = parts["warp"]
    T = warp.T
    ox, oy = parts["origin"].real, parts["origin"].imag
    nx, ny = parts["name_c"]
    desk, hd = text_block(theme, phone=False)
    total_h = math.ceil(H + TEXT_GAP + hd + PAD) if hd else H
    p_size, p_top, p_zoom, p_cy, p_h = phone_layout(info, total_h)
    mob, hp = text_block(theme, phone=True, role_size=p_size)
    zc = f"{fmt(nx, 1)}px,{fmt(p_cy, 1)}px"
    zn = f"{fmt(-nx, 1)}px,{fmt(-ny, 1)}px"
    css = f"""
svg{{overflow:hidden}}
.tp{{visibility:hidden}}
.r,.a,.ax,.gr,.vf,.sb{{fill:none;vector-effect:non-scaling-stroke}}
.r{{stroke:currentColor;stroke-width:.9}}
.a{{stroke:currentColor;stroke-opacity:1;stroke-width:.9;stroke-linecap:round}}
.sb{{stroke:{c['label']};stroke-width:1}}
.sbl{{animation-name:sbl}}
.sbt{{animation-name:sbt}}
.sb0{{animation-name:sb0}}
.sb1{{animation-name:sb1}}
.sb2{{animation-name:sb2}}
.ax{{stroke:{c['axis']};stroke-opacity:.5;stroke-width:.8}}
.gr{{stroke:{c['grid']};stroke-width:.8}}
.pen{{fill:{c['accent']}}}
.glow{{fill:url(#gl)}}
.iw{{stroke-width:2.1}}
.cw{{stroke-width:2.9}}
.ink{{fill:none;stroke:{c['ink']};stroke-linecap:round;stroke-linejoin:round;stroke-opacity:.95}}
.c{{fill:none;stroke:{c['accent']};stroke-linecap:butt;stroke-linejoin:round}}
.t{{fill:none;stroke:{c['accent']};stroke-linecap:butt;stroke-linejoin:round;stroke-opacity:.5}}
.dot,.dz{{transform-box:fill-box;transform-origin:center}}
.dot{{fill:{c['ink']}}}
.gh{{fill:none;stroke:{c['ghost']};stroke-opacity:.14;stroke-linecap:round;stroke-linejoin:round}}
.bar{{fill:none;stroke:{c['axis']};stroke-opacity:.42;stroke-width:.8}}
.lab{{fill:{c['label']}}}
.zm{{fill:{c['accent']}}}
.zl{{fill:none;stroke:{c['accent']};stroke-width:1.2}}
.sw{{fill:{c['accent']}}}
.vf{{stroke:{c['axis']};stroke-width:1;opacity:0}}
.h{{animation-timing-function:linear}}
.h,.ink,.c,.t,.dot,.cam,.pm,.iw,.cw,.fd,.g1,.g2,.g3,.vf,.zk,.sw,.zq,.sbl,.sbt,.sb0,.sb1,.sb2,.wl{{animation-duration:{T:.3f}s;animation-iteration-count:infinite;animation-timing-function:linear;animation-delay:{-(warp.tC - WP.LEAD):.3f}s}}
.wl{{animation-name:wl}}
.h{{animation-timing-function:linear}}
.cam{{animation-name:cam}}
.pm{{animation-name:pm}}
.iw{{animation-name:iw}}
.cw{{animation-name:cw}}
.fd{{animation-name:fd}}
.g1{{animation-name:g1;stroke-opacity:0}}
.g2{{animation-name:g2;stroke-opacity:0}}
.g3{{animation-name:g3;stroke-opacity:0}}
.vf{{animation-name:vf}}
.zk{{animation-name:zk}}
.sw{{animation-name:sw}}
.zq{{animation-name:zq}}
{parts['bucket_css'](c)}
{chr(10).join(parts['css'])}
@media (max-width:420px){{
.ph{{transform:translate({zc}) scale({p_zoom:.4f}) translate({zn})}}
.pl{{clip-path:url(#platep)}}
.r{{stroke-width:1.5}}
.a{{stroke-width:1.7}}
.ax,.gr{{stroke-width:1.5}}
.iw{{animation-name:iwm;stroke-width:4.4}}
.cw{{animation-name:cwm;stroke-width:6}}
.pz{{scale:1.9}}
.dz{{scale:1.6}}
.hud,.lab,.td{{visibility:hidden}}
.tp{{visibility:visible}}
}}
@media (prefers-reduced-motion:reduce){{
.h,.ink,.c,.t,.dot,.cam,.pm,.iw,.cw,.fd,.g1,.g2,.g3,.vf,.zk,.sw,.zq,.sbl,.sbt,.sb0,.sb1,.sb2,.wl{{animation:none!important}}
}}
"""
    defs = (
        "<defs>"
        f'<clipPath id="plate"><rect width="{W}" height="{H}"/></clipPath>'
        f'<clipPath id="platep"><rect width="{W}" height="{fmt(p_h, 1)}"/></clipPath>'
        f'<radialGradient id="gl"><stop offset="0" stop-color="{c["accent"]}" stop-opacity=".55"/><stop offset=".3" stop-color="{c["accent"]}" stop-opacity=".24"/>'
        f'<stop offset="1" stop-color="{c["accent"]}" stop-opacity="0"/></radialGradient>'
        f'<linearGradient id="lb" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["bg"]}" stop-opacity="0"/><stop offset="1" stop-color="{c["bg"]}" stop-opacity=".82"/></linearGradient>'
        f'<radialGradient id="sp" gradientUnits="userSpaceOnUse" cx="{W/2}" cy="{H/2 - 10}" r="420" '
        f'gradientTransform="translate({W/2} {H/2 - 10}) scale(1 .56) translate({-W/2} {-(H/2 - 10)})">'
        f'<stop offset="0" stop-color="{c["spot"]}" stop-opacity="{c["spot_a"]}"/><stop offset=".55" stop-color="{c["spot"]}" stop-opacity="{c["spot_a"] * 0.38:.2f}"/>'
        f'<stop offset="1" stop-color="{c["spot"]}" stop-opacity="0"/></radialGradient>'
        "</defs>"
    )
    body = [defs, f'<rect width="{W}" height="{H}" fill="url(#sp)"/>']
    world = []
    # decimal graph paper (only while zoomed): 100 px, 10 px and 1 px squares
    for lvl, s in ((1, 100.0), (2, 10.0), (3, 1.0)):
        box = parts["grid_boxes"][lvl]
        if box is None:
            continue
        world.append(f'<path class="gr g{lvl}" d="{grid_paths(ox, oy, s, box)}"/>')
    # axes with ticks every 50 px
    tx, ty = [], []
    for i in range(-12, 13):
        x = ox + i * 50
        if i and 30 < x < W - 30:
            tx.append(f"M{fmt(x, 1)} {fmt(oy - 3.5, 1)}v7")
        y = oy + i * 50
        if i and 30 < y < H - 30:
            ty.append(f"M{fmt(ox - 3.5, 1)} {fmt(y, 1)}h7")
    world.append(f'<path class="ax" d="M-400 {fmt(oy, 1)}H{W + 400}{"".join(tx)}M{fmt(ox, 1)} -300V{H + 300}{"".join(ty)}"/>')
    re_svg, re_w = runs([("Re", ITA, 15)])
    im_svg, im_w = runs([("Im", ITA, 15)])
    world.append(
        f'<g class="lab wl"><g transform="translate({fmt(W - 60 - re_w, 1)} {fmt(oy - 9, 1)})">{re_svg}</g>'
        f'<g transform="translate({fmt(ox + 9, 1)} 30)">{im_svg}</g></g>'
    )
    paths = parts["paths"]
    ink = []
    for pt in paths:
        ink.append(f'<path class="gh" d="{pt["d"]}"/>')
    fade = []
    for j, pt in enumerate(paths):
        fade.append(f'<path class="ink" style="stroke-dasharray:{fmt(pt["L"], 2)} {fmt(pt["L"], 2)};animation-name:k{j}" d="{pt["d"]}"/>')
    ink.append(f'<g class="fd">{"".join(fade)}')
    com = []
    for tag, w in COMETS[::-1]:
        for j, pt in enumerate(paths):
            com.append(
                f'<path class="{tag}" style="stroke-dasharray:{fmt(w, 1)} {fmt(pt["L"] + 2 * w, 1)};stroke-dashoffset:{fmt(w, 1)};animation-name:{tag}{j}" d="{pt["d"]}"/>'
            )
    ink.append(f'<g class="cw">{"".join(com)}</g>')
    for n, (dx, dy) in enumerate(parts["dots"]):
        ink.append(f'<g class="dz"><circle class="dot" cx="{fmt(dx, 1)}" cy="{fmt(dy, 1)}" r="2.7" style="animation-name:d{n}"/></g>')
    ink.append("</g>")
    world.append(f'<g class="iw">{"".join(ink)}</g>')
    world.append(parts["chain"])
    body.append(f'<g class="ph"><g class="cam">{"".join(world)}</g></g>')

    # ---- HUD (screen space) ----
    hud = [f'<rect y="{H - 78}" width="{W}" height="78" fill="url(#lb)"/>']
    # viewfinder corners, visible while the camera is in close
    m, l = 16, 16
    vf = (
        f"M{m} {m + l}V{m}H{m + l}M{W - m - l} {m}H{W - m}V{m + l}"
        f"M{W - m} {H - m - l}V{H - m}H{W - m - l}M{m + l} {H - m}H{m}V{H - m - l}"
        f"M{W/2 - 7} {H/2}h-7M{W/2 + 7} {H/2}h7M{W/2} {H/2 - 7}v-7M{W/2} {H/2 + 7}v7"
    )
    hud.append(f'<path class="vf" d="{vf}"/>')
    # zoom ruler (log scale) on the right
    zx, zt, zb = W - 30, parts["ruler"][0], parts["ruler"][1]
    lzmax = math.log10(WP.ZMAX)
    def zy(z):
        return zb - (zb - zt) * math.log10(z) / lzmax
    rt = []
    for dec in range(0, 3):
        for mm in range(1, 10):
            z = mm * 10 ** dec
            if z > WP.ZMAX * 1.001:
                break
            ln = 7 if mm == 1 else 3.5
            rt.append(f"M{zx} {fmt(zy(z), 2)}h{ln}")
    hud.append(f'<path class="bar" d="M{zx} {fmt(zy(WP.ZMAX), 2)}V{fmt(zb, 2)}{"".join(rt)}"/>')
    lab = []
    for z, txt in ((1, "1×"), (10, "10×"), (100, "100×")):
        s, w = runs([(txt, MONO, 9, 0, 0, {"wght": 400})])
        lab.append(f'<g transform="translate({fmt(zx - 6 - w, 1)} {fmt(zy(z) + 3.2, 1)})">{s}</g>')
    hud.append(f'<g class="lab zq">{"".join(lab)}</g>')
    hud.append(f'<g class="zk" style="translate:0px {fmt(zb, 2)}px"><path class="zm" d="M{zx + 9} 0l6 -3.6v7.2z"/></g>')
    # formula, caption, time rule
    wv = {"wght": 400}
    f_svg, f_w = runs([("z(t) = ∑ c", MONO, 11.5, 0, 0, wv), ("k", MONO, 8, 3, 0, wv), (" e", MONO, 11.5, 0, 0, wv), ("2πikt", MONO, 8, -5.5, 0, wv)])
    caption = f"{NAME}, drawn with {2 * info['ncirc']} circles."
    cap_svg, cap_w = runs([(caption, ITA, fit(ITA, caption, 17, 440, min_size=12))])
    hud.append(f'<g class="lab"><g transform="translate(30 {H - 22})">{f_svg}</g><g transform="translate({fmt((W - cap_w) / 2, 1)} {H - 22})">{cap_svg}</g></g>')
    bx, by = (W - BARW) / 2, H - 50
    ticks = "".join(f"M{fmt(bx + BARW * i / 4, 1)} {by - 3}v6" for i in range(5))
    t0_svg, t0_w = runs([("0", MONO, 9.5, 0, 0, wv)])
    t1_svg, t1_w = runs([("1", MONO, 9.5, 0, 0, wv)])
    tau_svg, tau_w = runs([("t", ITA, 14)])
    hud.append(
        f'<g class="bar"><path d="M{fmt(bx, 1)} {by}h{BARW}{ticks}"/></g>'
        f'<g class="lab"><g transform="translate({fmt(bx - 16, 1)} {by + 3.4})">{t0_svg}</g><g transform="translate({fmt(bx + BARW + 9, 1)} {by + 3.4})">{t1_svg}</g></g>'
        f'<g class="sw" style="translate:{fmt(bx, 1)}px {by}px"><circle r="2.6"/></g>'
    )
    # Powers-of-Ten scale bar: the longest power of ten (plate px) that fits, with its label
    sb = [f'<path class="sb" d="M{SBX} {SBY - 4}v8"/>', f'<g style="translate:{SBX}px {SBY}px"><path class="sb sbl" style="scale:{fmt(parts["sb_L0"], 3)} 1" d="M0 0H1"/></g>']
    sb.append(f'<g class="sbt" style="translate:{fmt(SBX + parts["sb_L0"], 2)}px 0px"><path class="sb" d="M0 {SBY - 4}v8"/></g>')
    for lvl, txt in ((2, "100 px"), (1, "10 px"), (0, "1 px")):
        s_, w_ = runs([(txt, MONO, 9.5, 0, 0, {"wght": 400})])
        op = 1 if lvl == 2 else 0  # the static (reduced-motion) frame is at 1x
        sb.append(f'<g class="sb{lvl}" style="opacity:{op}"><g transform="translate({SBX} {SBY - 9})">{s_}</g></g>')
    hud.append(f'<g class="lab zq">{"".join(sb)}</g>')
    body.append(f'<g class="hud">{"".join(hud)}</g>')
    text = (f'<g class="td" transform="translate(0 {H + TEXT_GAP})">{desk}</g>' if hd else "") + (
        f'<g class="tp" transform="translate(0 {fmt(p_top, 2)})">{mob}</g>' if hp else "")
    label = NP.esc(f"{NAME}, written in script by a chain of {2 * info['ncirc']} rotating circles, filmed by a camera "
                   "that dives into the pen and pulls back out." + (f" {NP.plain(CFG['role'])}" if CFG["role"] else ""))
    size = f'width="{W}" height="{total_h}" viewBox="0 0 {W} {total_h}"'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" {size} role="img" aria-label="{label}"><title>{label}</title>'
        f"<style>{css}</style>" + body[0] + '<g class="pl" clip-path="url(#plate)">' + "".join(body[1:]) + "</g>" + text + "</svg>"
    )


LINK_MAX = 300  # widest a link button may be (px)
LINK_NAMES = {"github": "GitHub", "linkedin": "LinkedIn", "x": "X", "email": "Email"}


def drawable(link, font):
    """The link's label as the font can draw it: accents it lacks folded away (é -> e), other characters it has
    no glyph for left out. If nothing is left (say, a label in Japanese), the link's kind or its host."""
    def keep(s):
        s = "".join(NP.fold(c) if missing(font, c) else c for c in " ".join(s.split()))
        return " ".join("".join(c for c in s if not missing(font, c)).split())

    host = link["url"].split("://", 1)[-1].split("/", 1)[0].split("@")[-1]
    host = host[4:] if host.startswith("www.") else host
    return keep(link["label"]) or LINK_NAMES.get(link.get("kind")) or keep(host) or "Link"


def link_svg(theme, link):
    """A link button as in the original README (and Epicycles): the label in Geist Mono capitals, an accent arrow,
    a hairline under it. A long label shrinks a little, then ends in "…", so the button stays within LINK_MAX."""
    c = THEMES[theme]
    pad = 12  # 12 px each side plus the README's space between buttons = the original's 28 px gap
    text = drawable(link, MONO).upper()

    def items(t, s):
        return [(t, MONO, s, 0, 1.1, {"wght": 480}), (" ↗", MONO, s, 0, 0, {"wght": 400}, c["accent"])]

    def width(t, s):
        w = measure(MONO, t, s, 1.1, {"wght": 480}) + 1.1 + measure(MONO, " ↗", s, 0, {"wght": 400})
        return math.ceil(w + 2) + 2 * pad

    size = 12.5
    if width(text, size) > LINK_MAX:
        size = 11.0
    if width(text, size) > LINK_MAX:
        cut = text
        while cut and width(cut.rstrip() + "…", size) > LINK_MAX:
            cut = cut[:-1]
        text = cut.rstrip() + "…"
    svg_t, w_t = runs(items(text, size), x=0, y=11)  # the capitals start 2 px from the top: no built-in margin above
    w = math.ceil(w_t + 2)
    W_ = w + 2 * pad
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W_}" height="28" viewBox="0 0 {W_} 28" role="img" '
        f'aria-label="{NP.esc(link["label"])}" fill="{c["text"]}"><g transform="translate({pad} 0)">{svg_t}</g>'
        f'<path d="M{pad} 18.5H{w + pad}" stroke="{c["muted"]}" stroke-opacity=".55" stroke-width="1" fill="none"/></svg>'
    )


def main():
    info = compute()
    co = info["co"]
    warp = WP.Warp(co, info["ranges"], M, W, H)
    order = sorted((k for k in co if k != 0), key=lambda k: -abs(co[k]))
    radii = [abs(co[k]) for k in order]
    buckets = WP.buckets(radii)
    chain, chain_css, _ = chain_svg(co, warp, buckets)
    paths, trail_css = build_trail(info, co, warp)
    dots, dots_css = build_dots(info, co, warp)
    warp.ruler = (70, H - 116)
    cam_css = warp.camera_css()
    xs = [p[0] for s in info["strokes"] for p in s]
    ys = [p[1] for s in info["strokes"] for p in s]
    parts = dict(
        warp=warp, origin=co[0], chain=chain, paths=paths, dots=dots,
        css=trail_css + dots_css + chain_css + cam_css,
        bucket_css=lambda c: warp.bucket_css(buckets, c),
        grid_boxes=warp.grid_boxes(), ruler=warp.ruler,
        name_c=((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2), sb_L0=100.0,
    )
    parts["css"] = parts["css"] + warp.hud_css(BARW) + warp.scalebar_css(SBX)
    for theme in ("dark", "light"):
        NP.write(theme, stage_svg(theme, info, parts))
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link))
    print(f"{NAME}: {len(order)} circles, {len(paths)} strokes, path length {info['length']:.0f}, scale {info['S']:.2f}")
    warp.report()


if __name__ == "__main__":
    main()
