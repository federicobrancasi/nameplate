#!/usr/bin/env python3
"""Sheet 1 of 1 · Plotter: a name plotted on a cyanotype engineering sheet by a flatbed XY plotter.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs plotter

One SVG per theme: the paper is a static WebP rendered here with numpy; everything else is vector, drawn with
stroke-dashoffset and CSS keyframes (the gantry and pen carriage follow the same timeline as the strokes).
The name is set in construction lettering (lines and arcs, sheet.py); the role is the sheet's general note.
"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nameplate as NP
from sheet import (BASE_CSS, LINK_MAX_W, _noise, angle_dim, anim, arrowhead, ellipse_d, f, fit_notes, fit_phone, glyph,
                   hex_rgb, ink_extent, layout_word, link_arrow, link_delay, link_doc, link_label, name_rows, num,
                   pen_tracks, PenTimeline, bisector, detail_scale, pick_arc, pick_vertex, poly_d, poly_len,
                   scale_label, stroke_d, stroke_points, svg_doc, text_strokes, title, title_block, webp_uri,
                   word_width)

CFG = NP.config()

W = 860
FX0, FY0, FX1 = 24, 24, 836                      # drawing frame (the bottom edge follows the sheet height)
NX = 98                                          # left edge of the name
NAME_X1 = 644                                    # the name stays left of Detail A
BAND = (82, 314)                                 # cap line of the first row .. baseline of the last
S_MAX = {2: 1.2, 1: 1.8}                         # name scale (cap height 96 on two rows, as in the original)
ROW_GAP = 40 / 1.2                               # between rows, glyph units
NOTE_Y, PHONE_Y = 360, 372                       # first baseline of the role: desktop, phone
SHEET_H = 462                                    # sheet height with a two-line role and a 'before' line
PHONE_W = 700                                    # phone role width (it runs under Detail A, as the title block hides)

THEMES = {
    'dark': dict(
        ink='#f4f8ff', ink2='rgba(234,243,255,.76)', ink3='rgba(226,238,255,.52)',
        con='rgba(206,226,255,.36)', con2='rgba(206,226,255,.2)',
        grid1='rgba(200,222,255,.05)', grid2='rgba(200,222,255,.105)',
        trim='rgba(236,244,255,.42)', bloom='rgba(190,220,255,.11)',
        arm='rgba(225,238,255,.075)', arm_line='rgba(232,242,255,.55)', arm_shadow='rgba(2,12,30,.22)',
        car='rgba(225,238,255,.12)', pen='#ffffff',
        paper=dict(c0='#15487f', c1='#0b2b54', tooth=5.0, mottle=7.0, streak=1.6, fold=5.0),
    ),
    'light': dict(
        ink='#173f8c', ink2='rgba(23,63,140,.8)', ink3='rgba(23,63,140,.56)',
        con='rgba(52,104,190,.38)', con2='rgba(52,104,190,.22)',
        grid1='rgba(52,104,190,.055)', grid2='rgba(52,104,190,.11)',
        trim='rgba(23,63,140,.45)', bloom=None,
        arm='rgba(255,255,255,.5)', arm_line='rgba(23,63,140,.6)', arm_shadow='rgba(20,50,110,.07)',
        car='rgba(255,255,255,.62)', pen='#173f8c',
        paper=dict(c0='#fdfcf9', c1='#f1efe8', tooth=2.2, mottle=2.0, streak=.9, fold=3.0),
    ),
}


# --------------------------------------------------------------------------------------------
# Layout from the config
# --------------------------------------------------------------------------------------------

def name_layout():
    """Rows of the name, its scale and where each row sits."""
    rows = name_rows(CFG['name'])
    options = [rows] + ([[' '.join(rows)]] if len(rows) > 1 else [])
    best = None
    for rr in options:
        n = len(rr)
        s = min(S_MAX[n], (NAME_X1 - NX) / max(word_width(r) for r in rr),
                (BAND[1] - BAND[0]) / (80 * n + ROW_GAP * (n - 1)))
        if best is None or s > best[1] + 1e-9:
            best = (rr, s)
    rows, s = best[0], round(best[1], 9)
    n = len(rows)
    for _ in range(60):
        cap, gap = 80 * s, ROW_GAP * s
        block = n * cap + (n - 1) * gap
        top0 = BAND[0] + (BAND[1] - BAND[0] - block) / 2
        placed = layout_word(rows[0], NX, top0, s)[0]
        ink_top = ink_extent(placed, top0, s)[0]
        if ink_top >= BAND[0] - 12 - 1e-6:
            break
        shift = BAND[0] - 12 - ink_top
        if top0 + shift + block <= BAND[1] + 1e-6:
            top0 += shift
            break
        s *= .97
    tops = [top0 + i * (cap + gap) for i in range(n)]
    return list(zip(rows, tops)), s


def fit_phone_balanced(text, width, cap, pitch, room):
    """fit_phone, then the narrowest column that keeps the same size and number of lines (no lone last word)."""
    best = fit_phone(text, width, cap, pitch, room)
    lo, hi = width / 2, width
    for _ in range(16):
        mid = (lo + hi) / 2
        trial = fit_phone(text, mid, cap, pitch, room)
        if len(trial[0]) == len(best[0]) and abs(trial[1] - best[1]) < 1e-9:
            hi = mid
        else:
            lo = mid
    return fit_phone(text, hi, cap, pitch, room)


def notes_layout():
    """Desktop notes, phone role and the sheet height they need."""
    notes, nh = fit_notes(CFG['role'], CFG['before'], 440, 16.5, 30, 10, 38, 16, SHEET_H - 34 - NOTE_Y)
    phone_text = CFG['role'] or CFG['before']
    phone, pcap, ph = fit_phone_balanced(phone_text, PHONE_W, 28, 44, SHEET_H - 36 - PHONE_Y)
    if not notes and not phone:
        return notes, phone, pcap, 450
    hh = max(450, NOTE_Y + nh + 34, PHONE_Y + ph + 36)
    return notes, phone, pcap, math.ceil(hh)


# --------------------------------------------------------------------------------------------
# Paper
# --------------------------------------------------------------------------------------------

def paper_texture(theme, w, h, scale=1.5, seed=11):
    p = THEMES[theme]['paper']
    W2, H2 = int(w * scale), int(h * scale)
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H2, 0:W2].astype(np.float32)
    u, v = xx / W2, yy / H2
    # light falls from the upper left; edges a touch darker
    r = np.sqrt(((u - .36) / 1.05) ** 2 + ((v - .3) / .9) ** 2)
    g = np.clip(r / .95, 0, 1) ** 1.35
    c0, c1 = hex_rgb(p['c0']), hex_rgb(p['c1'])
    img = c0[None, None, :] * (1 - g[..., None]) + c1[None, None, :] * g[..., None]
    lum = np.zeros((H2, W2), np.float32)
    lum += p['mottle'] * (.6 * _noise(H2, W2, 90 * scale, rng) + .4 * _noise(H2, W2, 26 * scale, rng))
    lum += p['streak'] * _noise(H2, W2, None, rng, aniso=(2.5 * scale, 60 * scale))
    lum += p['tooth'] * (.65 * _noise(H2, W2, .7, rng) + .35 * _noise(H2, W2, None, rng, aniso=(.5, 3.5 * scale)))
    # folds: a sheet folded in thirds and in half, then flattened again
    for fx in (w / 3, 2 * w / 3):
        d = (xx - fx * scale) / scale
        lum += p['fold'] * (np.exp(-(d / .9) ** 2) * .9 - np.exp(-((d - 2.6) / 2.4) ** 2) * .55)
    d = (yy - h / 2 * scale) / scale
    lum += p['fold'] * .8 * (np.exp(-(d / .9) ** 2) * .9 - np.exp(-((d + 2.4) / 2.2) ** 2) * .5)
    img = img + lum[..., None] * (1.0 if theme == 'dark' else .9)
    return webp_uri(img, 80 if theme == 'dark' else 84)


# --------------------------------------------------------------------------------------------
# Hero
# --------------------------------------------------------------------------------------------

def hero(theme, rows_at, S, notes, phone, pcap, HH):
    t = THEMES[theme]
    CAP = 80 * S
    FY1 = HH - 24
    body, css, defs = [], [BASE_CSS], []
    uri, nbytes = paper_texture(theme, W, HH)
    body.append(f'<image href="{uri}" x="0" y="0" width="{W}" height="{HH}" preserveAspectRatio="none"/>')
    defs.append(f'<pattern id="gm" width="10" height="10" patternUnits="userSpaceOnUse" x="{FX0}" y="{FY0}">'
                f'<path d="M10 0V10M0 10H10" fill="none" stroke="{t["grid1"]}" stroke-width=".6"/></pattern>'
                f'<pattern id="gM" width="50" height="50" patternUnits="userSpaceOnUse" x="{FX0}" y="{FY0}">'
                f'<path d="M50 0V50M0 50H50" fill="none" stroke="{t["grid2"]}" stroke-width=".7"/></pattern>')
    body.append(f'<g class="fi grid" {anim(.35, 1.1)}><rect x="{FX0}" y="{FY0}" width="{FX1 - FX0}" height="{FY1 - FY0}" fill="url(#gm)"/>'
                f'<rect x="{FX0}" y="{FY0}" width="{FX1 - FX0}" height="{FY1 - FY0}" fill="url(#gM)"/></g>')

    # -- frame, zones, centring marks ------------------------------------------------------------
    fr = [f'<path class="d" pathLength="1" {anim(0, .9, "ease-in-out")} d="M8 8H{W - 8}V{HH - 8}H8Z" stroke="{t["trim"]}" stroke-width=".8" fill="none"/>',
          f'<path class="d" pathLength="1" {anim(.12, 1.05, "ease-in-out")} d="M{FX0} {FY0}H{FX1}V{FY1}H{FX0}Z" stroke="{t["ink"]}" stroke-width="1.7" fill="none"/>']
    zt, zl = [], []
    zw, zh = (FX1 - FX0) / 6, (FY1 - FY0) / 4
    for i in range(1, 6):
        x = FX0 + zw * i
        zt.append(f'M{f(x)} 8V{FY0}M{f(x)} {FY1}V{HH - 8}')
    for i in range(1, 4):
        y = FY0 + zh * i
        zt.append(f'M8 {f(y)}H{FX0}M{FX1} {f(y)}H{W - 8}')
    zt.append(f'M{W / 2} 2V{FY0 + 9}M{W / 2} {FY1 - 9}V{HH - 2}M2 {f(HH / 2)}H{FX0 + 9}M{FX1 - 9} {f(HH / 2)}H{W - 2}')
    for i in range(6):
        cx = FX0 + zw * (i + .5)
        for ly in (19.2, HH - 12.8):
            zl += text_strokes(str(i + 1), cx, ly, 6.6, .8, 0, 'middle')[0]
    for i in range(4):
        cy = FY0 + zh * (i + .5) + 3.3
        for lx in (16, W - 16):
            zl += text_strokes('ABCD'[i], lx, cy, 6.6, .8, 0, 'middle')[0]
    fr.append(f'<g class="fi zones" {anim(.55, .7)}><path d="{"".join(zt)}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>'
              f'<path d="{poly_d(zl)}" stroke="{t["ink2"]}" stroke-width=".75" fill="none" stroke-linecap="round" stroke-linejoin="round"/></g>')
    body.append('<g>' + ''.join(fr) + '</g>')

    # -- name layout ---------------------------------------------------------------------------
    placed_rows = []
    for word, top in rows_at:
        placed, x_end = layout_word(word, NX, top, S)
        placed_rows.append((word, top, placed, x_end))
    name_x1 = max(r[3] for r in placed_rows)

    # construction: guide lines (cap, middle, base), letter cells, circles with centres
    con = []
    for i, (word, top, placed, x_end) in enumerate(placed_rows):
        for j, yy in enumerate((top, top + CAP / 2, top + CAP)):
            col = t['con'] if j != 1 else t['con2']
            x_end_line = FX1 - 14 if j != 1 else name_x1 + 24
            con.append(f'<path class="d" pathLength="1" {anim(.5 + .1 * i + .06 * j, .75, "ease-out")} d="M{FX0 + 14} {f(yy)}H{f(x_end_line)}" stroke="{col}" stroke-width=".65" fill="none"/>')
    cells = []
    for word, top, placed, x_end in placed_rows:
        for ch, x, strokes, circles, nb in placed:
            if ch == ' ':
                continue
            w = glyph(ch)[0] * S
            for xx in sorted({x, x + w}):
                cells.append(f'M{f(xx)} {f(top - 12)}V{f(top - 5)}M{f(xx)} {f(top + CAP + 5)}V{f(top + CAP + 12)}')
    con.append(f'<path class="fi" {anim(.95, .5)} d="{"".join(cells)}" stroke="{t["con"]}" stroke-width=".7" fill="none"/>')
    k = 0
    marks = []
    for word, top, placed, x_end in placed_rows:
        for ch, x, strokes, circles, nb in placed:
            for (cx, cy, rx, ry) in circles:
                con.append(f'<path class="d" pathLength="1" {anim(.9 + .045 * k, .4, "ease-in-out")} d="{ellipse_d(cx, cy, rx, ry, 90)}" stroke="{t["con"]}" stroke-width=".65" fill="none"/>')
                marks.append(f'M{f(cx - 4)} {f(cy)}H{f(cx + 4)}M{f(cx)} {f(cy - 4)}V{f(cy + 4)}')
                k += 1
    if marks:
        con.append(f'<path class="fi" {anim(1.2, .5)} d="{"".join(marks)}" stroke="{t["con"]}" stroke-width=".7" fill="none"/>')
    body.append('<g class="con">' + ''.join(con) + '</g>')

    # -- the plotter draws the name ----------------------------------------------------------------
    T_START = 1.15
    pen = PenTimeline(start=(-60, 150), t0=.45, v_down=2700, v_up=4400, ease_down=(.33, 0, .67, 1), ease_up=(.5, 0, .5, 1),
                      base_down=.02, base_up=.02, lift=.01)
    sk = [(st, x, top) for word, top, placed, x_end in placed_rows for ch, x, strokes, circles, nb in placed for st in strokes]
    p0 = stroke_points(sk[0][0], sk[0][1], sk[0][2], S)[0]
    pen.travel(p0, speed=1200, n=16, pause=0)
    pen.t = max(pen.t, T_START)
    strokes_svg, bloom_svg = [], []
    for st, x, top in sk:
        pts = stroke_points(st, x, top, S, 2.0)
        d0, dur = pen.draw(pts)
        d = stroke_d(st, x, top, S)
        a = anim(d0, dur, pen.e_down.css)
        strokes_svg.append(f'<path class="d" pathLength="1" {a} d="{d}"/>')
        if t['bloom']:
            bloom_svg.append(f'<path class="d" pathLength="1" {a} d="{d}"/>')
    T_NAME = pen.t
    # park on the right margin
    pen.travel((W + 40, HH - 74), speed=1300, n=16, pause=.15)
    T_PARK = pen.t
    if bloom_svg:
        body.append(f'<g fill="none" stroke="{t["bloom"]}" stroke-width="11" stroke-linecap="round" stroke-linejoin="round">' + ''.join(bloom_svg) + '</g>')
    body.append(f'<g fill="none" stroke="{t["ink"]}" stroke-width="5.6" stroke-linecap="round" stroke-linejoin="round">' + ''.join(strokes_svg) + '</g>')

    # -- dimensions ----------------------------------------------------------------------------
    dim = []
    dt = T_NAME - .25
    top0 = placed_rows[0][1]
    long_row = max(placed_rows, key=lambda r: r[3])
    ink0 = ink_extent(placed_rows[0][2], top0, S)[0]
    ink_long = ink_extent(long_row[2], long_row[1], S)[0]
    yd = round(ink0 - 24, 2)                     # the width dimension follows the top of the name (58 in the original)
    ext = f'M{NX} {f(min(top0 - 16, ink0 - 8))}V{f(yd - 7)}M{f(name_x1)} {f(min(long_row[1] - 16, ink_long - 8))}V{f(yd - 7)}'
    dim.append(f'<path class="d" pathLength="1" {anim(dt, .45)} d="{ext}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>')
    mid = (NX + name_x1) / 2
    for xe in (NX, name_x1):
        dim.append(f'<path class="d" pathLength="1" {anim(dt + .25, .45, "ease-out")} d="M{f(mid)} {f(yd)}H{f(xe)}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>')
    dim.append(f'<path class="fi" {anim(dt + .62, .25)} d="{arrowhead(NX, yd, 180)}{arrowhead(name_x1, yd, 0)}" fill="{t["ink2"]}"/>')
    wmm = (name_x1 - NX) / 8
    tl, tw = text_strokes(f'{wmm:.1f}', mid, yd - 6, 10.5, .8, 1, 'middle')
    dim.append(f'<path class="d dimtxt" pathLength="1" {anim(dt + .65, .35)} d="{poly_d(tl)}" stroke="{t["ink"]}" stroke-width="1.05" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
    xd = 66
    ys = []
    for word, top, placed, x_end in placed_rows:
        ys += [top, top + CAP]
    chain = list(zip(ys, ys[1:]))
    ext = ''.join(f'M{NX - 16} {f(y)}H{xd - 7}' for y in ys)
    dim.append(f'<path class="d" pathLength="1" {anim(dt + .1, .45)} d="{ext}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>')
    for i, (ya, yb) in enumerate(chain):
        dd = dt + .3 + .12 * i
        dim.append(f'<path class="d" pathLength="1" {anim(dd, .35, "ease-out")} d="M{xd} {f(ya)}V{f(yb)}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>')
        dim.append(f'<path class="fi" {anim(dd + .3, .25)} d="{arrowhead(xd, ya, -90)}{arrowhead(xd, yb, 90)}" fill="{t["ink2"]}"/>')
        tl, _ = text_strokes(num((yb - ya) / 8), 0, 0, 10.5, .8, 1, 'middle')
        cy = (ya + yb) / 2
        rot = [[(xd - 6 + py, cy - px) for px, py in ln] for ln in tl]
        dim.append(f'<path class="d dimtxt" pathLength="1" {anim(dd + .35, .3)} d="{poly_d(rot)}" stroke="{t["ink"]}" stroke-width="1.05" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')

    # detail A: a round letter magnified (the top of the O, for Federico), or the sharpest corner of a name with no arcs
    letters = [(lt, top) for word, top, placed, x_end in placed_rows for lt in placed]
    top_of = {id(lt): top for lt, top in letters}
    DR = 80.0
    DX, DY = 744, 172
    dd0 = T_NAME + .05
    arc = pick_arc([lt for lt, _ in letters], angles=(-58, -38, -90, -120, 58, 90, 120))
    if arc:
        lt, prim, rad_a = arc
        ltop = top_of[id(lt)]
        ocx, ocy = lt[1] + prim[1] * S, ltop + prim[2] * S
        SC = detail_scale(max(prim[3], prim[4]) * S, DR)
        rr = DR / SC
    else:
        lt, vtx, a1, a2, ang = pick_vertex([lt for lt, _ in letters])
        ltop = top_of[id(lt)]
        SC = 2.0
        rr = DR / SC
        bx, by = bisector(a1, a2)
        vx, vy = lt[1] + vtx[0] * S, ltop + vtx[1] * S
        ocx, ocy = vx + bx * .3 * rr, vy + by * .3 * rr     # the corner sits off centre so both arms show
    lab = text_strokes('A', ocx + rr * .72 + 3, ocy - rr * .72 - 2, 9.5, .8)[0]
    dim.append(f'<g class="fi" {anim(dd0, .5)}><circle cx="{f(ocx)}" cy="{f(ocy)}" r="{f(rr)}" stroke="{t["ink2"]}" stroke-width=".8" fill="none" stroke-dasharray="5 2.5"/>'
               f'<path d="{poly_d(lab)}" stroke="{t["ink"]}" stroke-width="1.1" fill="none" stroke-linecap="round" stroke-linejoin="round"/></g>')
    o_d = ''.join(stroke_d(st, lt[1], ltop, S) for st in lt[2])
    trf = f'translate({DX} {DY}) scale({f(SC)}) translate({f(-ocx)} {f(-ocy)})'
    sw = 5.6
    hatch = ''.join(f'M{f(ocx - rr + i * 1.5)} {f(ocy + rr)}l{f(2 * rr)} {f(-2 * rr)}' for i in range(-int(round(rr * 1.35)), int(round(rr * 1.4))))
    if arc:
        cx_, cy_, rx_, ry_ = ocx, ocy, prim[3] * S, prim[4] * S
        con_c = (f'<circle cx="{f(cx_)}" cy="{f(cy_)}" r="{f(rx_)}" stroke="{t["con"]}" stroke-width="{f(.7 / SC)}" fill="none"/>' if abs(rx_ - ry_) < 1e-6 else
                 f'<ellipse cx="{f(cx_)}" cy="{f(cy_)}" rx="{f(rx_)}" ry="{f(ry_)}" stroke="{t["con"]}" stroke-width="{f(.7 / SC)}" fill="none"/>')
        guides = f'M{f(ocx - rr)} {f(ltop)}H{f(ocx + rr)}M{f(ocx - rr)} {f(ocy)}H{f(ocx + rr)}M{f(ocx)} {f(ocy - rr)}V{f(ocy + rr)}'
    else:
        con_c = ''
        guides = f'M{f(ocx - rr)} {f(vy)}H{f(ocx + rr)}M{f(vx)} {f(ocy - rr)}V{f(ocy + rr)}'
    view = (f'<g clip-path="url(#dclip)"><g transform="{trf}">'
            f'<path d="{guides}" stroke="{t["con"]}" stroke-width="{f(.7 / SC)}"/>'
            f'{con_c}'
            f'<path d="{hatch}" stroke="{t["con"]}" stroke-width="{f(.6 / SC)}" mask="url(#dband)"/>'
            f'<path d="{o_d}" stroke="{t["ink"]}" stroke-width="{sw}" fill="none" stroke-linecap="round" mask="url(#dedge)"/>'
            f'<path d="{o_d}" stroke="{t["ink2"]}" stroke-width="{f(.6 / SC)}" fill="none" stroke-dasharray="{f(9 / SC)} {f(2.5 / SC)} {f(1.5 / SC)} {f(2.5 / SC)}"/>'
            f'</g></g>')
    defs.append(f'<clipPath id="dclip"><circle cx="{DX}" cy="{DY}" r="{f(DR - .6)}"/></clipPath>'
                f'<mask id="dedge" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{HH}"><rect width="{W}" height="{HH}" fill="#fff"/>'
                f'<path d="{o_d}" stroke="#000" stroke-width="{f(sw - 2 * 1.1 / SC)}" fill="none" stroke-linecap="round"/></mask>'
                f'<mask id="dband" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{HH}">'
                f'<path d="{o_d}" stroke="#fff" stroke-width="{f(sw - 2 * 1.1 / SC)}" fill="none" stroke-linecap="round"/></mask>')
    if arc:
        rx_, ry_ = DX + prim[3] * S * SC * math.cos(math.radians(rad_a)), DY + prim[4] * S * SC * math.sin(math.radians(rad_a))
        hole = min(prim[3], prim[4]) * S * SC - sw * SC / 2
        if hole >= 44:
            rtxt = text_strokes(f'R {num(prim[3] * S / 8)}', DX + 12, DY + (17 if rad_a < 0 else -8), 9.5, .8, 1)[0]
        else:
            rtxt = text_strokes(f'R {num(prim[3] * S / 8)}', DX, DY + (20 if rad_a < 0 else -11), 9.5, .8, 1, 'middle')[0]
        ann = (f'<path d="M{DX - 9} {DY}H{DX + 9}M{DX} {DY - 9}V{DY + 9}" stroke="{t["ink2"]}" stroke-width=".8"/>'
               f'<path d="M{DX} {DY}L{f(rx_)} {f(ry_)}" stroke="{t["ink2"]}" stroke-width=".8"/>'
               f'<path d="{arrowhead(rx_, ry_, rad_a)}" fill="{t["ink2"]}"/>'
               f'<path d="{poly_d(rtxt)}" stroke="{t["ink"]}" stroke-width="1.05" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
    else:
        qx, qy = DX + (vx - ocx) * SC, DY + (vy - ocy) * SC
        arc_p, heads, atl = angle_dim(qx, qy, a1, a2, DR * .62, f'{num(ang)}°')
        ann = (f'<path d="{arc_p}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>'
               f'<path d="{heads}" fill="{t["ink2"]}"/>'
               f'<path d="{poly_d(atl)}" stroke="{t["ink"]}" stroke-width="1.05" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
    cap1 = text_strokes('DETAIL A', DX, DY + DR + 25, 11, .8, 1.7, 'middle')[0]
    cap2 = text_strokes(f'SCALE {scale_label(SC)}', DX, DY + DR + 41, 7, .8, 1.2, 'middle')[0]
    dim.append(f'<g class="detail">'
               f'<path class="d" pathLength="1" {anim(dd0 + .1, .7, "ease-in-out")} d="{ellipse_d(DX, DY, DR, DR, -90)}" stroke="{t["ink"]}" stroke-width="1.15" fill="none"/>'
               f'<g class="fi" {anim(dd0 + .45, .7)}>{view}</g>'
               f'<g class="fi" {anim(dd0 + .8, .5)}>{ann}</g>'
               f'<path class="d" pathLength="1" {anim(dd0 + .7, .5)} d="{poly_d(cap1)}" stroke="{t["ink"]}" stroke-width="1.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
               f'<path class="fi" {anim(dd0 + .9, .4)} d="{poly_d(cap2)}" stroke="{t["ink2"]}" stroke-width=".8" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
               f'</g>')
    body.append('<g class="dims">' + ''.join(dim) + '</g>')

    # -- general notes: the role ---------------------------------------------------------------
    nt = T_NAME + .2
    out = []
    for s, dy, cap, is_role in notes:
        col, swt = (t['ink'], 1.75 * cap / 16.5) if is_role else (t['ink2'], 1.15 * cap / 10)
        tl, _ = text_strokes(s, NX, NOTE_Y + dy, cap, .78, cap * .16)
        dur = poly_len(tl) / 4400
        out.append(f'<path class="d" pathLength="1" {anim(nt, dur)} d="{poly_d(tl)}" stroke="{col}" stroke-width="{f(swt)}" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
        nt += dur + .05
    role_lines = [n for n in notes if n[3]]
    if role_lines:
        out.append(f'<path class="fi" {anim(T_NAME + .15, .4)} d="M{NX - 15} {f(NOTE_Y - role_lines[0][2])}V{f(NOTE_Y + role_lines[-1][1])}" stroke="{t["ink2"]}" stroke-width="1.2" fill="none"/>')
    body.append('<g class="notes">' + ''.join(out) + '</g>')

    ph = []
    for s, dy in phone:
        tl, _ = text_strokes(s, NX, PHONE_Y - 28 + pcap + dy, pcap, .8, 3 * pcap / 28)
        ph.append(f'<path d="{poly_d(tl)}"/>')
    body.append(f'<g class="phone"><g class="fi" {anim(T_NAME + .15, .6)} fill="none" stroke="{t["ink"]}" stroke-width="{f(2.7 * pcap / 28)}" stroke-linecap="round" stroke-linejoin="round">{"".join(ph)}</g></g>')

    # -- title block ---------------------------------------------------------------------------
    tb = []
    bx0, by0, bx1, by1 = 548, FY1 - 86, FX1, FY1
    tbt = T_NAME + .35
    tb.append(title_block(t, bx0, by0, bx1, by1, tbt, CFG, 1, 1.1))
    pcx, pcy = 811, by0 + 17
    sym = (f'M{pcx - 19} {pcy - 7}L{pcx - 7} {pcy - 4}V{pcy + 4}L{pcx - 19} {pcy + 7}Z'
           f'M{pcx - 23} {pcy}H{pcx - 3}'
           f'M{pcx + 5} {pcy}a7 7 0 1 0 14 0a7 7 0 1 0 -14 0m3.6 0a3.4 3.4 0 1 0 6.8 0a3.4 3.4 0 1 0 -6.8 0M{pcx + 1} {pcy}H{pcx + 23}M{pcx + 12} {pcy - 11}V{pcy + 11}')
    tb.append(f'<path class="d" pathLength="1" {anim(tbt + .55, .6)} d="{sym}" stroke="{t["ink"]}" stroke-width=".8" fill="none"/>')
    body.append('<g class="tblock">' + ''.join(tb) + '</g>')

    # -- the plotter: a bridge across the sheet that moves in X, a pen carriage that moves along it in Y --
    css.append(pen_tracks(pen, 'car'))
    css.append(pen_tracks(pen, 'arm', project=lambda x, y: (x, 0)).split('@keyframes arm-dn')[0])
    aw = 24
    arm_body = (f'<rect x="{-aw / 2 + 5}" y="-6" width="{aw}" height="{HH + 12}" fill="{t["arm_shadow"]}"/>'
                f'<rect x="{-aw / 2}" y="-6" width="{aw}" height="{HH + 12}" fill="{t["arm"]}"/>'
                f'<path d="M{-aw / 2} -6V{HH + 6}M{aw / 2} -6V{HH + 6}" stroke="{t["arm_line"]}" stroke-width=".9"/>'
                f'<path d="M-4 -6V{HH + 6}M4 -6V{HH + 6}" stroke="{t["arm_line"]}" stroke-width=".45" stroke-dasharray="1.5 3.5"/>'
                f'<rect x="{-aw / 2 - 4}" y="0" width="{aw + 8}" height="14" rx="2" fill="{t["car"]}" stroke="{t["arm_line"]}" stroke-width=".8"/>'
                f'<rect x="{-aw / 2 - 4}" y="{HH - 14}" width="{aw + 8}" height="14" rx="2" fill="{t["car"]}" stroke="{t["arm_line"]}" stroke-width=".8"/>')
    # pen up/down: a ring while it travels, a dot while it draws
    car = (f'<rect x="-17" y="-23" width="34" height="46" rx="4" fill="{t["arm_shadow"]}" transform="translate(4 3)"/>'
           f'<rect x="-17" y="-23" width="34" height="46" rx="4" fill="{t["car"]}" stroke="{t["arm_line"]}" stroke-width=".9"/>'
           f'<circle r="9.5" fill="none" stroke="{t["arm_line"]}" stroke-width=".9"/>'
           f'<path d="M-26 0H-12M12 0H26M0 -31V-12M0 12V31" stroke="{t["pen"]}" stroke-width=".9"/>'
           f'<circle class="car-dn" r="2.1" fill="{t["pen"]}"/>'
           f'<circle class="car-up" r="5" fill="none" stroke="{t["pen"]}" stroke-width="1"/>')
    body.append(f'<g class="plotter"><g class="arm">{arm_body}</g><g class="car">{car}</g></g>')

    css.append('.phone{visibility:hidden}')
    hide = '.notes,.tblock,.zones,.grid rect:first-child,.dimtxt' if phone else '.notes,.zones,.grid rect:first-child,.dimtxt'
    css.append(f'@media (max-width:520px){{.phone{{visibility:visible}}{hide}{{visibility:hidden}}}}')
    css.append('@media (prefers-reduced-motion:reduce){*{animation:none!important}.plotter{visibility:hidden}}')
    svg = svg_doc(W, HH, ''.join(defs), ''.join(css), ''.join(body), title(CFG))
    return svg, dict(name_end=T_NAME, park=T_PARK, paper_kb=nbytes // 1024)


# --------------------------------------------------------------------------------------------
# Link buttons
# --------------------------------------------------------------------------------------------

def link_tag(theme, label, delay):
    """A link button: a hang tag cut from the same paper (eyelet, inner border, the label in capitals, ↗).
    It drops onto its hook at `delay` (a 6 px slide down and a fade, .4 s), as the plotter lifts its pen off the
    finished name, and then rests. 48 px tall; the width follows the label."""
    t = THEMES[theme]
    p = t['paper']
    cap0, h, ch = 12.5, 48, 11
    tl, tw, cap = link_label(label, 38, h / 2, cap0, 2.5, LINK_MAX_W - 84)
    w = round(tw + 84)
    y0, y1 = 4, h - 4
    shape = f'M{ch + 3} {y0}H{w - 4}V{y1}H{ch + 3}L3 {y1 - ch}V{y0 + ch}Z'
    hole = '#0d1117' if theme == 'dark' else '#ffffff'
    body = (f'<path d="{shape}" fill="url(#tp)"/>'
            f'<path d="{shape}" fill="none" stroke="{t["ink"]}" stroke-width="1.5" stroke-linejoin="round"/>'
            f'<path d="M{ch + 8} {y0 + 4}H{w - 8}V{y1 - 4}H{ch + 8}" fill="none" stroke="{t["con"]}" stroke-width=".7"/>'
            f'<circle cx="20" cy="{h / 2}" r="6.4" fill="none" stroke="{t["ink2"]}" stroke-width="1"/>'
            f'<circle cx="20" cy="{h / 2}" r="3.4" fill="{hole}" stroke="{t["ink"]}" stroke-width="1.1"/>'
            f'<g fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="{poly_d(tl)}" stroke="{t["ink"]}" '
            f'stroke-width="{f(1.6 * cap / cap0)}"/><path d="{link_arrow(38 + tw + 12, h / 2)}" stroke="{t["ink2"]}" '
            f'stroke-width="1.3"/></g>')
    defs = (f'<linearGradient id="tp" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{p["c0"]}"/>'
            f'<stop offset="1" stop-color="{p["c1"]}"/></linearGradient>')
    css = ('@keyframes hang{from{opacity:0;transform:translateY(-6px)}to{opacity:1;transform:none}}'
           f'.tag{{animation:hang .4s cubic-bezier(.2,.8,.2,1) {delay:.3f}s both}}')
    return link_doc(w, h, defs, f'<g class="tag">{body}</g>', label, css)


def main():
    rows_at, S = name_layout()
    notes, phone, pcap, HH = notes_layout()
    n = len(CFG['links'])
    for th in THEMES:
        svg, info = hero(th, rows_at, S, notes, phone, pcap, HH)
        NP.write(th, svg)
        for i, link in enumerate(CFG['links']):
            NP.write_link(i, th, link_tag(th, link['label'], link_delay(info['name_end'], i, n)))
        print(f'{th}: {len(svg) // 1024} KB (paper {info["paper_kb"]} KB), name ends {info["name_end"]:.2f}s, parked {info["park"]:.2f}s')
    print(f'{CFG["name"]}: rows {[r for r, _ in rows_at]}, scale {S:.3f}, sheet 860x{HH}')


if __name__ == '__main__':
    main()
