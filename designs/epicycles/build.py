#!/usr/bin/env python3
"""Epicycles: a name written in script by a chain of turning circles.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs epicycles

The banner is one SVG. The name is set in Hershey's single-stroke script, chained into one closed curve
(pen-up jumps included), and its Fourier series drawn as a chain of really rotating circles (nested <g>
elements turned by CSS keyframes) whose last arm is the pen. The role and "before" lines sit under the
plate. Needs numpy, fontTools and uharfbuzz.

Variants for experiments, through environment variables (with none set, the banner is exactly as shipped):
NP_CIRCLES (how many circles), NP_DUST and NP_SWARM (also draw the small rings, down to that radius in px),
NP_LOUPE (the magnification of a round loupe in a corner that shows the pen), NP_NIB=fine (a finer pen) and
NP_PACK (see PACK below).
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
NCIRC = 500  # harmonics per side: 1000 circles for every name (the tiniest are far below a pixel, except in close-up)
M = 8192  # samples per pass
SLANT = 0.25  # the script leans right; accents follow it

# ---- variants (environment variables; with none set the design builds exactly as shipped) ----------------
NCIRC = int(os.environ.get("NP_CIRCLES") or 2 * NCIRC) // 2  # total number of circles
DUST = float(os.environ.get("NP_DUST") or 0)  # also draw rings and arms down to this radius (px), fainter and finer
SWARM = float(os.environ.get("NP_SWARM") or 0)  # draw every ring down to this radius (px) as a warm glowing swarm
LOUPE = float(os.environ.get("NP_LOUPE") or 0)  # magnification of a round loupe in a corner that shows the pen
NIB = os.environ.get("NP_NIB") or ""  # "fine": thinner ink, a soft glow on the fresh ink, a smaller pen
# Circles that draw nothing share a group, up to this many (one transform list of translate/rotate pairs, each
# rotate at its own speed). Safari can't draw a chain of one group per circle: WebKit renders nothing nested
# deeper than ~510 elements, and it maps its paint rect through every rotated group in single precision, which
# overflows after ~230 groups (each turn can grow the rect up to 1.41x), so the end of the chain and the pen
# vanish. On as soon as any NP_ variable is set; chains are then kept at most MAX_DEPTH groups deep.
PACK = int(os.environ.get("NP_PACK") or 128)  # circles that draw nothing share a group: Safari stops drawing past ~500 nested groups
MAX_DEPTH = 200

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
    centre = None
    for n, (s, d, w) in enumerate(laid):
        s = E.smooth(E.merge_close(s)) if s else s
        # Centre every line on the first one by its ink (the script's swashes make advance widths lopsided).
        xs_line = [x for st in s for x, _ in st] or [w / 2]
        c = (min(xs_line) + max(xs_line)) / 2
        centre = c if centre is None else centre
        dx = centre - c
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

    length = sum(math.dist(a, b) for s in strokes for a, b in zip(s, s[1:]))
    ncirc = NCIRC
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
    """Nested rotating groups, biggest circle first (one <g> per circle, 1000 deep; see PACK).

    Group i is the frame of circle i: it sits on the tip of arm i-1 and turns by (k_i - k_{i-1}) turns per
    pass relative to its parent, so that its arm is exactly c_i * exp(i k_i w t) in the page.
    """
    order = sorted((k for k in co if k != 0), key=lambda k: -abs(co[k]))
    global DUST, SWARM
    body, css, depth, last = chain_groups(co, order, ring_main, arm_main, joint_main, PACK, "h")
    while PACK and depth > MAX_DEPTH and (DUST or SWARM):  # too many small rings and arms for Safari: fewer
        DUST, SWARM = DUST * 1.1, SWARM * 1.1
        body, css, depth, last = chain_groups(co, order, ring_main, arm_main, joint_main, PACK, "h")
        print(f"chain too deep for Safari: small rings and arms now from {max(DUST, SWARM):.3f} px")
    if PACK and depth > MAX_DEPTH:
        print(f"warning: the chain is {depth} groups deep; Safari may not draw its end")
    if NIB == "fine":
        nib = '<circle class="glow" r="7.5"/><circle class="glow" r="3.6"/><circle class="pen" r="2.2"/>'
    elif SWARM:
        nib = '<circle class="glow" r="6"/><circle class="pen" r="2.4"/>'
    else:
        nib = '<circle class="glow" r="9"/><circle class="pen" r="3.1"/>'
    if LOUPE:
        nib += f'<circle class="lf" r="{fmt(LOUPE_R / LOUPE, 2)}"/>'
    pen = f'<g transform="translate({fmt(last.real, 3)} {fmt(last.imag, 3)})">{nib}</g>'
    return body + pen + "</g>" * depth, css, co[0], order


def ring_main(r):
    """(class, decimals) of the ring drawn for a circle of radius r, or None."""
    if r >= 2.2:
        return ("r1" if r >= 40 else ("r2" if r >= 10 else "r3")), 2
    if SWARM and r >= SWARM:
        return f"s{bucket(r, SWARM, 2.2, len(SWARM_STYLE))}", 3
    if DUST and r >= DUST:
        return f"u{bucket(r, DUST, 2.2, len(DUST_RINGS))}", 3
    return None


def arm_main(r):
    """(class, decimals) of the arm drawn for a circle of radius r, or None."""
    if r >= 1.0:
        return ("a1" if r >= 10 else ("a2" if r >= 3 else "a3")), 2
    if DUST and r >= DUST:
        return f"v{bucket(r, DUST, 1.0, len(DUST_ARMS))}", 3
    return None


def joint_main(n, prev_c):
    return '<circle class="j" r="1.8"/>' if n > 0 and abs(prev_c) >= 10 else ""


def chain_groups(co, order, ring, arm, joint, pack, name):
    """The open groups of a chain (the caller adds what rides on the last arm and the closing tags).

    Returns (markup, keyframes, number of groups, coefficient of the last circle). With pack > 1, circles
    that draw nothing share a group, up to `pack` of them: its transform is translate/rotate pairs, one per
    circle, each rotate turning (k_i - k_{i-1}) times per pass. The first circle of a shared group may still
    have a ring: rings don't turn, so it is drawn in the previous frame, centred on that arm's tip.
    """
    parts, css = [], []
    prev_k, prev_c = 0, co[0]
    i, n, N = 0, 0, len(order)
    while i < N:
        j = i
        if pack > 1 and i > 0 and arm(abs(co[order[i]])) is None:
            while j + 1 < N and j + 1 - i < pack:
                j += 1
                rr = abs(co[order[j]])
                if ring(rr) or arm(rr):
                    break
        c = co[order[j]]
        r = abs(c)
        inner = []
        if j == i:
            k = order[i]
            dk = k - prev_k
            tx, ty = prev_c.real, prev_c.imag
            sign = "" if dk > 0 else "-"
            css.append(
                f"@keyframes {name}{n}{{from{{transform:translate({fmt(tx,3)}px,{fmt(ty,3)}px) rotate(0deg)}}"
                f"to{{transform:translate({fmt(tx,3)}px,{fmt(ty,3)}px) rotate({sign}360deg)}}}}"
            )
            inner.append(joint(i, prev_c))
            head = (f'<g class="h" transform="translate({fmt(tx, 3)} {fmt(ty, 3)})" '
                    f'style="animation-name:{name}{n};animation-duration:{P / abs(dk):.7f}s">')
        else:
            first = ring(abs(co[order[i]]))
            if first:
                parts.append(f'<circle class="{first[0]}" cx="{fmt(prev_c.real, 3)}" cy="{fmt(prev_c.imag, 3)}" '
                             f'r="{fmt(abs(co[order[i]]), first[1])}"/>')
            steps, a, b = [], [], []
            for m in range(i, j + 1):
                k = order[m]
                t = f"translate({fmt(prev_c.real, 3)}px,{fmt(prev_c.imag, 3)}px)"
                a.append(f"{t} rotate(0deg)")
                b.append(f"{t} rotate({(k - prev_k) * 360}deg)")
                steps.append(f"translate({fmt(prev_c.real, 3)} {fmt(prev_c.imag, 3)})")
                prev_k, prev_c = k, co[k]
            css.append(f"@keyframes {name}{n}{{from{{transform:{' '.join(a)}}}to{{transform:{' '.join(b)}}}}}")
            head = f'<g class="h" transform="{" ".join(steps)}" style="animation-name:{name}{n};animation-duration:{P}s">'
        rc = ring(r)
        if rc:
            inner.append(f'<circle class="{rc[0]}" r="{fmt(r, rc[1])}"/>')
        ac = arm(r)
        if ac:
            inner.append(f'<path class="{ac[0]}" d="M0 0L{fmt(c.real, ac[1])} {fmt(c.imag, ac[1])}"/>')
        parts.append(head + "".join(inner))
        prev_k, prev_c = order[j], c
        i, n = j + 1, n + 1
    return "".join(parts), css, n, prev_c


# Rings and arms below the shipped sizes, biggest bucket first: (stroke width, opacity) for NP_DUST, and
# (stroke width, opacity, how far the colour has turned from the ring's to the accent) for NP_SWARM.
DUST_RINGS = ((.5, .3), (.42, .28), (.36, .26), (.3, .24))
DUST_ARMS = ((.45, .32), (.38, .28), (.3, .25))
SWARM_STYLE = ((.5, .22, .2), (.5, .28, .4), (.55, .34, .6), (.6, .42, .8), (.65, .52, .95), (.7, .62, 1.0))


def bucket(r, lo, hi, n):
    """Which of n buckets (0 = biggest) a radius in [lo, hi) falls in, evenly on a log scale."""
    b = int(math.log(hi / r) / math.log(hi / lo) * n)
    return min(n - 1, max(0, b))


def mix(a, b, f):
    """Colour a turned by f (0..1) towards colour b ('#rrggbb')."""
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * f):02x}" for x, y in zip(ca, cb))


def pen_positions(co, order):
    t = np.arange(M) / M
    p = co[0] * np.ones(M, complex)
    for k in order:
        p = p + co[k] * np.exp(2j * math.pi * k * t)
    return p


def pct(t):
    return t / T * 100.0


COMET_WINDOWS = (("c", 16.0), ("t", 54.0))  # core and tail
if NIB == "fine":
    COMET_WINDOWS += (("g", 30.0),)  # and a soft glow under them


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


def build_trail(info, p, eps=0.12, nd=1, gap=9.0, windows=COMET_WINDOWS, prefix="", pd=3, rest=0.0):
    """Per-stroke paths and the keyframes that draw them in step with the circles.

    The loupe (NP_LOUPE) asks for a finer copy: tolerance `eps` and `nd` decimals for the points, a keyframe
    every `gap` px of ink, `pd` decimals for the times, and its own comet windows and keyframe names.
    Comets with round caps rest `rest` px clear of the stroke's ends (or their caps show as dots there).
    """
    ranges = info["ranges"]
    paths, css = [], []
    unit = 10 ** nd
    for j, (a, b) in enumerate(ranges):
        full = np.round(p[a : b + 1] * unit) / unit
        kept = simplify(full, eps)
        idx = [a + i for i in kept]
        pts = full[kept]
        cum = np.concatenate([[0], np.cumsum(np.abs(np.diff(pts)))])
        L = float(cum[-1])
        times = np.array(idx) / M * P
        d = "M" + f"{fmt(pts[0].real,nd)} {fmt(pts[0].imag,nd)}" + "L" + " ".join(
            f"{fmt(q.real, nd)} {fmt(q.imag, nd)}" for q in pts[1:]
        )
        stops = [0]
        last = 0.0
        for i in range(1, len(idx) - 1):
            if cum[i] - last >= gap:
                stops.append(i)
                last = cum[i]
        stops.append(len(idx) - 1)
        ta, tb = float(times[0]), float(times[-1])
        paths.append(dict(d=d, L=L, ta=ta, tb=tb))

        # persistent ink: dashoffset = L - s(t); invisible (opacity 0) until the pen arrives
        kf = [f"0%{{stroke-dashoffset:{fmt(L,nd)};opacity:0;animation-timing-function:step-end}}"]
        kf.append(f"{fmt(pct(ta),pd)}%{{stroke-dashoffset:{fmt(L,nd)};opacity:1;animation-timing-function:linear}}")
        for i in stops[1:]:
            kf.append(f"{fmt(pct(times[i]),pd)}%{{stroke-dashoffset:{fmt(L-cum[i],nd)}}}")
        kf.append(f"{fmt(pct(T-FADE),pd)}%{{stroke-dashoffset:0;opacity:1}}")
        kf.append("100%{stroke-dashoffset:0;opacity:0}")
        css.append(f"@keyframes {prefix}k{j}{{{''.join(kf)}}}")

        # comets: a window of length w that ends at the pen, dashoffset = w - s(t)
        for tag, w in windows:
            def one(t0):
                out = [f"{fmt(pct(t0+ta),pd)}%{{stroke-dashoffset:{fmt(w,nd)};animation-timing-function:linear}}"]
                for i in stops[1:]:
                    out.append(f"{fmt(pct(t0+times[i]),pd)}%{{stroke-dashoffset:{fmt(w-cum[i],nd)}}}")
                out.append(f"{fmt(pct(t0+tb+JUMP_TAIL),pd)}%{{stroke-dashoffset:{fmt(-L-rest,nd)};animation-timing-function:step-end}}")
                return out
            ck = [f"0%{{stroke-dashoffset:{fmt(w+rest,nd)};animation-timing-function:step-end}}"]
            ck += one(0.0) + one(P)
            ck.append(f"100%{{stroke-dashoffset:{fmt(w+rest,nd)}}}")
            css.append(f"@keyframes {prefix}{tag}{j}{{{''.join(ck)}}}")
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


def stage_svg(theme, info, chain, origin, paths, trail_css, dots, dots_css, loupe=None):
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
""" + variant_css(theme)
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
            for cls in (("g1", "g2", "g3") if tag == "g" else (tag,)):
                body.append(
                    f'<path class="{cls}" style="stroke-dasharray:{fmt(w,1)} {fmt(pt["L"]+2*w,1)};stroke-dashoffset:{fmt(w,1)};animation-name:{tag}{j}" d="{pt["d"]}"/>'
                )
    for n, (dx, dy) in enumerate(dots):
        body.append(f'<circle class="dot" cx="{fmt(dx,1)}" cy="{fmt(dy,1)}" r="{(2.0 if NIB == "fine" else 2.7)*k:g}" style="animation-name:d{n}"/>')
    body.append(chain)
    text = (f'<g class="dk" transform="translate(0 {H + TEXT_GAP})">{desk}</g>' if hd else "") + (
        f'<g class="ph" transform="translate(0 {fmt(p_top, 2)})">{mob}</g>' if hp else "")
    label = NP.esc(f"{NAME}, written in script by a chain of {2 * info['ncirc']} rotating circles."
                   + (f" {NP.plain(CFG['role'])}" if CFG["role"] else ""))
    size = f'width="{W}" height="{total_h}" viewBox="0 0 {W} {total_h}"'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" {size} role="img" aria-label="{label}"><title>{label}</title>'
        f"<style>{css}</style>" + body[0] + '<g class="pl" clip-path="url(#plate)"><g class="all">' + "".join(body[1:]) + "</g>"
        + (loupe_svg(theme, loupe) if loupe else "") + "</g>"
        + text + "</svg>"
    )


def variant_css(theme):
    """Styles for the NP_ variants (empty for the shipped design)."""
    c = THEMES[theme]
    out, phone, still = [], [], []
    if DUST:
        for i, (w, o) in enumerate(DUST_RINGS):
            out.append(f".u{i}{{fill:none;stroke:{c['ring']};stroke-width:{w:g};stroke-opacity:{o:g}}}")
            phone.append(f".u{i}{{stroke-width:{w * 2:g}}}")
        for i, (w, o) in enumerate(DUST_ARMS):
            out.append(f".v{i}{{fill:none;stroke:{c['arm']};stroke-width:{w:g};stroke-opacity:{o:g}}}")
            phone.append(f".v{i}{{stroke-width:{w * 2:g}}}")
    if SWARM:
        for i, (w, o, f) in enumerate(SWARM_STYLE):
            out.append(f".s{i}{{fill:none;stroke:{mix(c['ring'], c['accent'], f)};stroke-width:{w:g};stroke-opacity:{o:g}}}")
            phone.append(f".s{i}{{stroke-width:{w * 2:g}}}")
    if NIB == "fine":
        out.append(
            ".ink,.gh{stroke-width:1.5}.c{stroke-width:2.2;stroke-linecap:round}.t{stroke-width:1.6;stroke-linecap:round}"
            f".g1,.g2,.g3{{fill:none;stroke:{c['accent']};stroke-linecap:round;stroke-linejoin:round;"
            f"animation-duration:{T}s;animation-iteration-count:infinite;animation-timing-function:linear}}"
            ".g1{stroke-width:11;stroke-opacity:.06}.g2{stroke-width:6.5;stroke-opacity:.1}.g3{stroke-width:3.6;stroke-opacity:.14}"
        )
        phone.append(".ink,.gh{stroke-width:2.9}.c{stroke-width:4}.t{stroke-width:3.2}.g1{stroke-width:16}.g2{stroke-width:10}.g3{stroke-width:6}")
        still.append(".g1,.g2,.g3")
    if LOUPE:
        m = LOUPE
        out.append(
            f".lbg{{fill:{c['spot']}}}"
            f".lrim{{fill:none;stroke:{c['ring']};stroke-width:1.2;stroke-opacity:.8}}"
            f".lrim2{{fill:none;stroke:{c['ring']};stroke-width:.8;stroke-opacity:.22}}"
            f".lpl{{fill:{c['spot']};stroke:{c['ring']};stroke-width:1;stroke-opacity:.8}}"
            f".lgh{{fill:none;stroke:{c['ghost']};stroke-width:{4.5 / m:g};stroke-opacity:.16;stroke-linecap:round;stroke-linejoin:round}}"
            f".lk{{fill:none;stroke:{c['ink']};stroke-width:{4.5 / m:g};stroke-linecap:round;stroke-linejoin:round;stroke-opacity:.95}}"
            f".lc{{fill:none;stroke:{c['accent']};stroke-width:{6 / m:g};stroke-linecap:butt;stroke-linejoin:round}}"
            f".lk,.lc{{animation-duration:{T}s;animation-iteration-count:infinite;animation-timing-function:linear}}"
            f".lpan{{animation:lpan {P}s linear infinite}}"
            f".lr0,.lr1,.lr2,.lr3{{fill:none;stroke:{c['ring']}}}"
            f".lr0{{stroke-width:{1 / m:g};stroke-opacity:.44}}.lr1{{stroke-width:{.85 / m:g};stroke-opacity:.38}}"
            f".lr2{{stroke-width:{.75 / m:g};stroke-opacity:.34}}.lr3{{stroke-width:{.6 / m:g};stroke-opacity:.3}}"
            f".la0,.la1,.la2{{fill:none;stroke:{c['arm']};stroke-linecap:round}}"
            f".la0{{stroke-width:{1 / m:g};stroke-opacity:.72}}.la1{{stroke-width:{.85 / m:g};stroke-opacity:.5}}"
            f".la2{{stroke-width:{.7 / m:g};stroke-opacity:.32}}"
            f".lj{{fill:{c['arm']};fill-opacity:.75}}"
            f".lf{{fill:none;stroke:{c['accent']};stroke-width:.7;stroke-opacity:.6}}"
        )
        phone.append(".lp,.lf{visibility:hidden}")
        still.append(".lpan,.lk,.lc")
    if not out:
        return ""
    css = "\n".join(out) + "\n"
    if phone:
        css += "@media (max-width:420px){\n" + "".join(phone) + "\n}\n"
    if still:
        css += "@media (prefers-reduced-motion:reduce){\n" + ",".join(still) + "{animation:none!important}\n}\n"
    return css


# ---- the loupe (NP_LOUPE) ----------------------------------------------------------
LOUPE_R, LOUPE_C = 0.0, (0.0, 0.0)  # its radius and centre, set by place_loupe()
LOUPE_MARGIN = 12  # from the plate's edge to the rim
LOUPE_PILL = 8  # the "10x" label hangs this far under the rim


def place_loupe(info, origin):
    """Put the loupe in the corner of the plate where it can be biggest without covering the name or a label."""
    global LOUPE_R, LOUPE_C
    pts = np.array([complex(x, y) for s in info["strokes"] for x, y in s] + [complex(x, y) for x, y in info["dots"]])
    ox, oy = origin.real, origin.imag
    bx = (W - BARW) / 2
    rects = [  # the HUD: Re, Im, the formula, the caption, the time rule (generous boxes)
        (W - 62, oy - 24, W - 28, oy + 6), (ox, 18, ox + 34, 42), (20, H - 42, 190, H - 12),
        (W / 2 - 230, H - 42, W / 2 + 230, H - 12), (bx - 24, H - 58, bx + BARW + 26, H - 42),
    ]

    def fits(cx, cy, R):
        if np.min(np.abs(pts - complex(cx, cy))) < R + 18:  # the pen's glow passes along the ink
            return False
        for x0, y0, x1, y1 in rects:
            dx = max(x0 - cx, 0, cx - x1)
            dy = max(y0 - cy, 0, cy - (y1 + LOUPE_PILL))
            if math.hypot(dx, dy) < R + 6:
                return False
        return True

    m, b = LOUPE_MARGIN, LOUPE_MARGIN + LOUPE_PILL
    corners = (
        lambda R: (W - m - R, m + R), lambda R: (W - m - R, H - b - R),  # top right, bottom right
        lambda R: (m + R, m + R), lambda R: (m + R, H - b - R),  # top left, bottom left
    )
    best = None
    for place in corners:
        for R in range(66, 35, -1):
            if fits(*place(R), R):
                if best is None or R > best[0]:
                    best = (R, place(R))
                break
    if best is None:  # cannot happen with the name kept 113 px from the plate's sides; keep a small one anyway
        best = (36, corners[0](36))
    LOUPE_R, LOUPE_C = float(best[0]), best[1]


def pan_keys(p, eps):
    """Sample indices to keep so that linear interpolation in time follows the pen within eps px."""
    q = np.concatenate([p, p[:1]])
    keep = {0, len(q) - 1}
    stack = [(0, len(q) - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        f = (np.arange(i + 1, j) - i) / (j - i)
        err = np.abs(q[i + 1 : j] - (q[i] + (q[j] - q[i]) * f))
        n = int(np.argmax(err))
        if err[n] > eps:
            keep.add(i + 1 + n)
            stack += [(i, i + 1 + n), (i + 1 + n, j)]
    return sorted(keep), q


def build_loupe(info, co, order, p, dots):
    """The loupe: the pen's neighbourhood magnified LOUPE times, in a fixed corner of the plate.

    Inside it is a second, packed copy of the chain with finer rings and arms, the ink as a finer copy of the
    trail, and the pen; all of it is panned by keyframes that follow the pen, so the pen stays at the centre.
    The pen and the ink sit in the same panned layer, so the pen stays on the ink whatever the pan does.
    """
    mag, R = LOUPE, LOUPE_R
    cx, cy = LOUPE_C

    def ring(r):
        rl = r * mag
        if rl < ring_min:
            return None
        return ("lr0" if rl >= 40 else "lr1" if rl >= 10 else "lr2" if rl >= 2.2 else "lr3"), 4

    def arm(r):
        rl = r * mag
        if rl < arm_min:
            return None
        return ("la0" if rl >= 10 else "la1" if rl >= 3 else "la2"), 4

    def joint(i, prev_c):
        return f'<circle class="lj" r="{fmt(1.3 / mag, 3)}"/>' if i > 0 and abs(prev_c) * mag >= 8 else ""

    # Rings down to a quarter of a px and arms down to 1 px, magnified; fewer if the chain would get too deep.
    ring_min, arm_min = 0.25, 1.0
    while True:
        body, css, depth, last = chain_groups(co, order, ring, arm, joint, max(PACK, 128), "lh")
        if depth <= MAX_DEPTH:
            break
        ring_min, arm_min = ring_min * 1.1, arm_min * 1.1
    nib = f'<circle class="glow" r="{fmt(9 / mag, 3)}"/><circle class="pen" r="{fmt(3.6 / mag, 3)}"/>'
    chain = body + f'<g transform="translate({fmt(last.real, 3)} {fmt(last.imag, 3)})">{nib}</g>' + "</g>" * depth

    keys, q = pan_keys(p, 0.01)
    css.append("@keyframes lpan{" + "".join(
        f"{fmt(i / M * 100, 4)}%{{transform:translate({fmt(-q[i].real, 3)}px,{fmt(-q[i].imag, 3)}px)}}" for i in keys) + "}")

    paths, trail_css = build_trail(info, p, eps=0.012, nd=2, gap=1.0, windows=(("c", 2.4),), prefix="l", pd=4)
    css += trail_css
    ink = ["".join(f'<path class="lgh" d="{pt["d"]}"/>' for pt in paths)]
    ink += [f'<path class="lk" style="stroke-dasharray:{fmt(pt["L"], 2)} {fmt(pt["L"], 2)};animation-name:lk{j}" d="{pt["d"]}"/>'
            for j, pt in enumerate(paths)]
    ink += [f'<path class="lc" style="stroke-dasharray:2.4 {fmt(pt["L"] + 4.8, 2)};stroke-dashoffset:2.4;animation-name:lc{j}" d="{pt["d"]}"/>'
            for j, pt in enumerate(paths)]
    ink += [f'<circle class="dot" cx="{fmt(dx, 1)}" cy="{fmt(dy, 1)}" r="2.7" style="animation-name:d{n}"/>' for n, (dx, dy) in enumerate(dots)]
    body = (
        f'<clipPath id="lpc"><circle cx="{fmt(cx, 1)}" cy="{fmt(cy, 1)}" r="{fmt(R - .6, 1)}"/></clipPath>'
        f'<circle class="lbg" cx="{fmt(cx, 1)}" cy="{fmt(cy, 1)}" r="{fmt(R, 1)}"/>'
        f'<g clip-path="url(#lpc)"><g transform="translate({fmt(cx, 1)} {fmt(cy, 1)}) scale({mag:g})">'
        f'<g class="lpan">{"".join(ink)}{chain}</g></g></g>'
        f'<circle class="lrim2" cx="{fmt(cx, 1)}" cy="{fmt(cy, 1)}" r="{fmt(R - 3.5, 1)}"/>'
        f'<circle class="lrim" cx="{fmt(cx, 1)}" cy="{fmt(cy, 1)}" r="{fmt(R, 1)}"/>'
    )
    print(f"loupe: {mag:g}x, radius {R:g} at ({cx:.0f}, {cy:.0f}), rings from {ring_min:.2f} px and arms from "
          f"{arm_min:.2f} px magnified, {depth} groups deep, {len(keys)} pan keyframes")
    return dict(body=body, css=css)


def loupe_svg(theme, loupe):
    """The loupe with its "10x" label hanging from the bottom of the rim."""
    c = THEMES[theme]
    cx, cy = LOUPE_C
    t_svg, t_w = runs([(f"{LOUPE:g}×", MONO, 9.5, 0, 0.3, {"wght": 480})])
    w, h = t_w + 12, 15
    x, y = cx - w / 2, cy + LOUPE_R - h / 2 + 2
    pill = (f'<rect class="lpl" x="{fmt(x, 1)}" y="{fmt(y, 1)}" width="{fmt(w, 1)}" height="{h}" rx="7.5"/>'
            f'<g fill="{c["label"]}" transform="translate({fmt(cx - t_w / 2, 2)} {fmt(y + 10.6, 2)})">{t_svg}</g>')
    return f'<g class="lp">{loupe["body"]}{pill}</g>'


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
    if LOUPE:
        place_loupe(info, co[0])
    chain, chain_css, origin, order = chain_svg(co)
    p = pen_positions(co, order)
    paths, trail_css = build_trail(info, p, rest=8.0 if NIB == "fine" else 0.0)
    trail_css = trail_css + chain_css
    dots, dots_css = build_dots(info)
    loupe = build_loupe(info, co, order, p, dots) if LOUPE else None
    if loupe:
        trail_css = trail_css + loupe["css"]
    for theme in ("dark", "light"):
        NP.write(theme, stage_svg(theme, info, chain, origin, paths, trail_css, dots, dots_css, loupe))
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"]))
    print(f"{NAME}: {len(order)} circles, {len(paths)} strokes, path length {info['length']:.0f}, scale {info['S']:.2f}"
          + (f", {chain.count('class=' + chr(34) + 'h')} groups deep" if PACK else ""))


if __name__ == "__main__":
    main()
