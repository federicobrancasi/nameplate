#!/usr/bin/env python3
"""Sheet 1 of 1 · Extruded: a name cut as a solid part, then extruded into depth, on a drafting-film sheet.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs extruded

One SVG per theme: the film is a static WebP rendered here with numpy; everything else is vector, drawn with
stroke-dashoffset and CSS keyframes. Needs numpy, scipy and Pillow.

How the solid is drawn (pure SVG, no 3D maths at view time): each letter is its construction skeleton (lines and
arcs, sheet.py) stroked twice, a wide ink stroke under a slightly narrower face-coloured stroke, which leaves exactly
the outline of the solid letter. The extrusion is 9 copies of that pair stacked back to front, each offset a little
further up and to the right; every copy hides the ones behind it, so only thin slivers of their outlines show, and
those slivers become the shaded side walls. The role is the sheet's general note.
"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nameplate as NP
from sheet import (BASE_CSS, LINK_MAX_W, _noise, angle_dim, anim, arrowhead, bisector, ellipse_d, f, fit_notes,
                   fit_phone, glyph, hex_rgb, ink_extent, layout_word, link_arrow, link_delay, link_doc, link_label,
                   name_rows, num, pen_tracks, pick_arc, pick_vertex, PenTimeline, poly_d, poly_len, scale_label, stems,
                   stroke_d, stroke_points, svg_doc, text_strokes, title, title_block, webp_uri, word_width,
                   DETAIL_SCALES)

CFG = NP.config()

W = 860
FX0, FY0, FX1 = 24, 24, 836                      # drawing frame (the bottom edge follows the sheet height)
GAP = 25                                         # letter spacing in glyph units (wider than ISO so the walls have room)
HW = 13.0                                        # stroke width of the solid letters, glyph units
LW = 1.7                                         # outline weight of the front face
NL = 9                                           # number of layers behind the face
STEP = (1.6, -1.6)                               # offset per layer at scale 1 (cabinet oblique, up and to the right)
NX = 94                                          # left edge of the name (centre line of the first stem)
BAND = (104, 302)                                # cap line of the first row .. baseline of the last
ROW_GAP = 50                                     # between rows, glyph units
S_MAX = {2: 1.0, 1: 1.45}                        # cap height 80 on two rows at most (the band keeps it a little under)
SOLID_X1 = 630                                   # the solid (walls included) stays left of Detail A
LIFT = 9                                         # accents sit higher than on the thin-pen sheets
NOTE_Y, PHONE_Y = 362, 370                       # first baseline of the role: desktop, phone
SHEET_H = 460                                    # sheet height with a two-line role and a 'before' line
PHONE_W = 700                                    # phone role width (it runs under Detail A, as the title block hides)
DR, DX, DY = 76.0, 750, 176                      # Detail A

THEMES = {
    'dark': dict(
        ink='#eef3f8', ink2='rgba(232,239,247,.72)', ink3='rgba(226,234,244,.48)',
        con='rgba(102,178,255,.5)', con2='rgba(102,178,255,.26)',
        grid1='rgba(102,178,255,.045)', grid2='rgba(102,178,255,.09)',
        trim='rgba(232,239,247,.32)',
        face='#263241', wall0='#1c2531', wall1='#10151c', contour0='rgba(238,243,248,.34)', contour1='rgba(238,243,248,.07)',
        cut='#ffb35c',
        paper=dict(c0='#18202a', c1='#0f141a', tooth=2.6, mottle=2.2),
    ),
    'light': dict(
        ink='#1b2330', ink2='rgba(27,35,48,.74)', ink3='rgba(27,35,48,.5)',
        con='rgba(52,140,228,.55)', con2='rgba(52,140,228,.3)',
        grid1='rgba(52,140,228,.06)', grid2='rgba(52,140,228,.12)',
        trim='rgba(27,35,48,.32)',
        face='#ffffff', wall0='#f0f2f5', wall1='#dbe1e8', contour0='rgba(27,35,48,.5)', contour1='rgba(27,35,48,.17)',
        cut='#e0601f',
        paper=dict(c0='#fdfcf9', c1='#f2f0ea', tooth=1.6, mottle=1.4),
    ),
}


def mix(c0, c1, u):
    a, b = hex_rgb(c0), hex_rgb(c1)
    c = a + (b - a) * u
    return '#' + ''.join(f'{int(round(v)):02x}' for v in c)


def mix_rgba(s0, s1, u):
    def parse(s):
        return [float(v) for v in s[s.index('(') + 1:-1].split(',')]
    a, b = parse(s0), parse(s1)
    c = [a[i] + (b[i] - a[i]) * u for i in range(4)]
    return f'rgba({int(c[0])},{int(c[1])},{int(c[2])},{c[3]:.3f})'


def film_texture(theme, w, h, scale=1.5, seed=5):
    p = THEMES[theme]['paper']
    W2, H2 = int(w * scale), int(h * scale)
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H2, 0:W2].astype(np.float32)
    u, v = xx / W2, yy / H2
    r = np.sqrt(((u - .3) / 1.1) ** 2 + ((v - .25) / .9) ** 2)
    g = np.clip(r / 1.0, 0, 1) ** 1.5
    c0, c1 = hex_rgb(p['c0']), hex_rgb(p['c1'])
    img = c0[None, None, :] * (1 - g[..., None]) + c1[None, None, :] * g[..., None]
    lum = p['mottle'] * (.6 * _noise(H2, W2, 70 * scale, rng) + .4 * _noise(H2, W2, 18 * scale, rng))
    lum += p['tooth'] * _noise(H2, W2, .6, rng)
    img = img + lum[..., None]
    return webp_uri(img, 78)


def layer_colors(t, k):
    u = k / NL
    return mix(t['wall0'], t['wall1'], u), mix_rgba(t['contour0'], t['contour1'], u)


# --------------------------------------------------------------------------------------------
# Layout from the config
# --------------------------------------------------------------------------------------------

def name_layout():
    """Rows of the name, their tops and the scale (glyph units -> px)."""
    rows = name_rows(CFG['name'])
    options = [rows] + ([[' '.join(rows)]] if len(rows) > 1 else [])
    solid_u = HW / 2 + STEP[0] * NL               # half a stroke plus the walls, right of the last centre line
    best = None
    for rr in options:
        n = len(rr)
        tops_u = [ink_extent(layout_word(r, 0, 0, 1.0, GAP, LIFT)[0], 0, 1.0)[0] for r in rr]
        gaps = [ROW_GAP + max(0.0, -tops_u[i + 1] - 14) for i in range(n - 1)]   # a row with accents sits lower
        hu = -min(0.0, tops_u[0]) + 80 * n + sum(gaps)
        wu = max(word_width(r, 1.0, GAP) for r in rr)
        s = min(S_MAX[n], (SOLID_X1 - NX) / (wu + solid_u), (BAND[1] - BAND[0]) / hu)
        if best is None or s > best[2] + 1e-9:
            best = (rr, gaps, s, tops_u, hu)
    rr, gaps, s, tops_u, hu = best
    s = round(s, 9)
    top = BAND[0] + (BAND[1] - BAND[0] - hu * s) / 2 - min(0.0, tops_u[0]) * s
    tops = [top]
    for g in gaps:
        tops.append(tops[-1] + (80 + g) * s)
    return list(zip(rr, tops)), s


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


def notes_layout(S):
    """Desktop notes, phone role and the sheet height they need."""
    notes, nh = fit_notes(CFG['role'], CFG['before'], 450, 16, 29, 9.6, 34, 15, SHEET_H - 34 - NOTE_Y)
    phone_text = CFG['role'] or CFG['before']
    phone, pcap, ph = fit_phone_balanced(phone_text, PHONE_W, 26, 40, SHEET_H - 30 - PHONE_Y)
    if not notes and not phone:
        return notes, phone, pcap, 450
    return notes, phone, pcap, math.ceil(max(450, NOTE_Y + nh + 34, PHONE_Y + ph + 30))


# --------------------------------------------------------------------------------------------
# Hero
# --------------------------------------------------------------------------------------------

def hero(theme, rows_at, S, notes, phone, pcap, HH):
    t = THEMES[theme]
    CAP = 80 * S
    R_PX = HW * S / 2
    STP = (STEP[0] * S, STEP[1] * S)
    FY1 = HH - 24
    body, css, defs = [], [BASE_CSS], []
    uri, nbytes = film_texture(theme, W, HH)
    body.append(f'<image href="{uri}" x="0" y="0" width="{W}" height="{HH}" preserveAspectRatio="none"/>')
    defs.append(f'<pattern id="gm" width="10" height="10" patternUnits="userSpaceOnUse" x="{FX0}" y="{FY0}">'
                f'<path d="M10 0V10M0 10H10" fill="none" stroke="{t["grid1"]}" stroke-width=".6"/></pattern>'
                f'<pattern id="gM" width="50" height="50" patternUnits="userSpaceOnUse" x="{FX0}" y="{FY0}">'
                f'<path d="M50 0V50M0 50H50" fill="none" stroke="{t["grid2"]}" stroke-width=".7"/></pattern>')
    body.append(f'<g class="fi grid" {anim(.3, 1.0)}><rect x="{FX0}" y="{FY0}" width="{FX1 - FX0}" height="{FY1 - FY0}" fill="url(#gm)"/>'
                f'<rect x="{FX0}" y="{FY0}" width="{FX1 - FX0}" height="{FY1 - FY0}" fill="url(#gM)"/></g>')

    # -- frame and zones ----------------------------------------------------------------------
    fr = [f'<path class="d" pathLength="1" {anim(0, .9, "ease-in-out")} d="M8 8H{W - 8}V{HH - 8}H8Z" stroke="{t["trim"]}" stroke-width=".8" fill="none"/>',
          f'<path class="d" pathLength="1" {anim(.1, 1.0, "ease-in-out")} d="M{FX0} {FY0}H{FX1}V{FY1}H{FX0}Z" stroke="{t["ink"]}" stroke-width="1.5" fill="none"/>']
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
    fr.append(f'<g class="fi zones" {anim(.5, .7)}><path d="{"".join(zt)}" stroke="{t["ink2"]}" stroke-width=".75" fill="none"/>'
              f'<path d="{poly_d(zl)}" stroke="{t["ink2"]}" stroke-width=".75" fill="none" stroke-linecap="round" stroke-linejoin="round"/></g>')
    body.append('<g>' + ''.join(fr) + '</g>')

    rows = []
    for word, top in rows_at:
        placed, x_end = layout_word(word, NX, top, S, GAP, LIFT)
        rows.append((word, top, placed, x_end))
    name_x1 = max(r[3] for r in rows)

    # -- construction in non-photo blue ----------------------------------------------------------
    con = []
    for i, (word, top, placed, x_end) in enumerate(rows):
        for j, yy in enumerate((top, top + CAP / 2, top + CAP)):
            col = t['con'] if j != 1 else t['con2']
            con.append(f'<path class="d" pathLength="1" {anim(.45 + .1 * i + .06 * j, .75, "ease-out")} d="M{FX0 + 14} {f(yy)}H{f(FX1 - 14 if j != 1 else name_x1 + 30)}" stroke="{col}" stroke-width=".65" fill="none"/>')
    cells = []
    for word, top, placed, x_end in rows:
        for ch, x, strokes, circles, nb in placed:
            if ch == ' ':
                continue
            w = glyph(ch)[0] * S
            for xx in sorted({x, x + w}):
                cells.append(f'M{f(xx)} {f(top + CAP + 8)}V{f(top + CAP + 16)}')
    con.append(f'<path class="fi" {anim(.9, .5)} d="{"".join(cells)}" stroke="{t["con"]}" stroke-width=".7" fill="none"/>')
    k, marks = 0, []
    for word, top, placed, x_end in rows:
        for ch, x, strokes, circles, nb in placed:
            for (cx, cy, rx, ry) in circles:
                con.append(f'<path class="d" pathLength="1" {anim(.85 + .04 * k, .4, "ease-in-out")} d="{ellipse_d(cx, cy, rx, ry, 90)}" stroke="{t["con"]}" stroke-width=".65" fill="none"/>')
                marks.append(f'M{f(cx - 5)} {f(cy)}H{f(cx + 5)}M{f(cx)} {f(cy - 5)}V{f(cy + 5)}')
                k += 1
    if marks:
        con.append(f'<path class="fi" {anim(1.15, .5)} d="{"".join(marks)}" stroke="{t["con"]}" stroke-width=".7" fill="none"/>')
    body.append('<g class="con">' + ''.join(con) + '</g>')

    # -- the cutter traces the skeleton: the front face appears behind it ----------------------------
    T_START = 1.2
    pen = PenTimeline(start=(-40, 120), t0=.5, v_down=2500, v_up=4200, ease_down=(.33, 0, .67, 1), ease_up=(.5, 0, .5, 1),
                      base_down=.02, base_up=.02, lift=.01)
    sk = [(st, x, top) for word, top, placed, x_end in rows for ch, x, strokes, circles, nb in placed for st in strokes]
    first_pt = stroke_points(sk[0][0], sk[0][1], sk[0][2], S)[0]
    pen.travel(first_pt, speed=1100, n=16, pause=0)
    pen.t = max(pen.t, T_START)
    ink_paths, face_paths, plain = [], [], []
    for st, x, top in sk:
        pts = stroke_points(st, x, top, S, 2.0)
        d0, dur = pen.draw(pts)
        d = stroke_d(st, x, top, S)
        a = anim(d0, dur, pen.e_down.css)
        ink_paths.append(f'<path class="d" pathLength="1" {a} d="{d}"/>')
        face_paths.append(f'<path class="d" pathLength="1" {a} d="{d}"/>')
        plain.append(f'<path d="{d}"/>')
    T_NAME = pen.t
    pen.travel((W + 40, 150), speed=1400, n=16, pause=.1)

    # back layers (static geometry, slid into place by one transform animation each)
    defs.append(f'<g id="sk">{"".join(plain)}</g>')
    T_EXT, D_EXT = T_NAME + .05, 1.15
    layers = []
    for kk in range(NL, 0, -1):
        wall, contour = layer_colors(t, kk)
        dx, dy = STP[0] * kk, STP[1] * kk
        css.append(f'.l{kk}{{transform:translate({dx:.2f}px,{dy:.2f}px)}}'
                   f'@keyframes x{kk}{{from{{opacity:1;transform:translate(0px,0px)}}to{{opacity:1;transform:translate({dx:.2f}px,{dy:.2f}px)}}}}'
                   f'.l{kk}{{animation:x{kk} {D_EXT:.2f}s cubic-bezier(.16,.84,.3,1) {T_EXT + .012 * kk:.3f}s forwards}}')
        sw_ink = 2 * R_PX + (.9 if kk < NL else 1.3)
        layers.append(f'<g class="lay l{kk}"><use href="#sk" stroke="{contour if kk < NL else t["ink2"]}" stroke-width="{f(sw_ink)}"/>'
                      f'<use href="#sk" stroke="{wall}" stroke-width="{f(2 * R_PX - (.9 if kk < NL else 1.3))}"/></g>')
    body.append(f'<g fill="none" stroke-linecap="round" stroke-linejoin="round">{"".join(layers)}</g>')
    css.append('.lay{opacity:0}')
    body.append(f'<g fill="none" stroke="{t["ink"]}" stroke-width="{f(2 * R_PX + LW)}" stroke-linecap="round" stroke-linejoin="round">{"".join(ink_paths)}</g>')
    body.append(f'<g fill="none" stroke="{t["face"]}" stroke-width="{f(2 * R_PX - LW)}" stroke-linecap="round" stroke-linejoin="round">{"".join(face_paths)}</g>')

    # -- dimensions ----------------------------------------------------------------------------
    dim = []
    dt = T_EXT + .55
    top0, last = rows[0][1], rows[-1]
    long_row = max(rows, key=lambda r: r[3])
    ink0 = ink_extent(rows[0][2], top0, S)[0]
    depth = -STP[1] * NL
    yd = round(ink0 - R_PX - depth - 31.1, 2)       # follows the top of the solid (52 in the original)

    def ext_from(top, letter):
        # an extension line starts 16 px above the cap line, or above the accents of the letter it leaves
        if len(letter[2]) > letter[4]:
            return min(top - 16, ink_extent([letter], top, S)[0] - R_PX - depth - 4)
        return top - 16
    ext = (f'M{f(NX - R_PX)} {f(ext_from(top0, rows[0][2][0]))}V{f(yd - 7)}'
           f'M{f(name_x1 + R_PX)} {f(ext_from(long_row[1], long_row[2][-1]))}V{f(yd - 7)}')
    dim.append(f'<path class="d" pathLength="1" {anim(dt, .45)} d="{ext}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>')
    xa, xb = NX - R_PX, name_x1 + R_PX
    mid = (xa + xb) / 2
    for xe in (xa, xb):
        dim.append(f'<path class="d" pathLength="1" {anim(dt + .25, .45, "ease-out")} d="M{f(mid)} {f(yd)}H{f(xe)}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>')
    dim.append(f'<path class="fi" {anim(dt + .62, .25)} d="{arrowhead(xa, yd, 180)}{arrowhead(xb, yd, 0)}" fill="{t["ink2"]}"/>')
    tl, _ = text_strokes(f'{(xb - xa) / 8:.1f}', mid, yd - 6, 10.5, .8, 1, 'middle')
    dim.append(f'<path class="d" pathLength="1" {anim(dt + .65, .35)} d="{poly_d(tl)}" stroke="{t["ink"]}" stroke-width="1.05" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
    # height of each row of the solid, on the left
    xd = 62
    chain = [(top - R_PX, top + CAP + R_PX) for word, top, placed, x_end in rows]
    ext = ''.join(f'M{f(NX - R_PX - 12)} {f(y)}H{xd - 7}' for ab in chain for y in ab)
    dim.append(f'<path class="d" pathLength="1" {anim(dt + .1, .45)} d="{ext}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>')
    for i, (ya, yb) in enumerate(chain):
        dd = dt + .3 + .12 * i
        dim.append(f'<path class="d" pathLength="1" {anim(dd, .35, "ease-out")} d="M{xd} {f(ya)}V{f(yb)}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>')
        dim.append(f'<path class="fi" {anim(dd + .3, .25)} d="{arrowhead(xd, ya, -90)}{arrowhead(xd, yb, 90)}" fill="{t["ink2"]}"/>')
        tl, _ = text_strokes(f'{(yb - ya) / 8:.1f}', 0, 0, 10.5, .8, 1, 'middle')
        cy = (ya + yb) / 2
        rot = [[(xd - 6 + py, cy - px) for px, py in ln] for ln in tl]
        dim.append(f'<path class="d dimtxt" pathLength="1" {anim(dd + .35, .3)} d="{poly_d(rot)}" stroke="{t["ink"]}" stroke-width="1.05" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
    # depth: an aligned dimension along the extrusion, at the corner of the last letter that leads into it
    lch, lx, lstrokes, _, lnb = last[2][-1]
    pts = [(lx + px * S, last[1] + py * S) for st in lstrokes[:lnb] for px, py in stroke_points(st, 0, 0, 1.0, 3.0)]
    if pts:
        cx_, cy_ = max(pts, key=lambda p: (round(p[0] - p[1], 6), p[0]))
        p_front = (cx_ + R_PX * .7071, cy_ - R_PX * .7071)
        ddx, ddy = STP[0] * NL, STP[1] * NL
        off = 18
        nx_, ny_ = .7071 * off, .7071 * off   # perpendicular, to the lower right
        a1 = (p_front[0] + nx_, p_front[1] + ny_)
        a2 = (a1[0] + ddx, a1[1] + ddy)
        dlen = math.hypot(ddx, ddy)
        ext = (f'M{f(p_front[0] + .7071 * 4)} {f(p_front[1] + .7071 * 4)}L{f(a1[0] + .7071 * 5)} {f(a1[1] + .7071 * 5)}'
               f'M{f(p_front[0] + ddx + .7071 * 4)} {f(p_front[1] + ddy + .7071 * 4)}L{f(a2[0] + .7071 * 5)} {f(a2[1] + .7071 * 5)}')
        ext_d = (f'M{f(a1[0] - .7071 * 14)} {f(a1[1] + .7071 * 14)}L{f(a1[0])} {f(a1[1])}'
                 f'M{f(a2[0] + .7071 * 14)} {f(a2[1] - .7071 * 14)}L{f(a2[0])} {f(a2[1])}')
        dt2 = T_EXT + D_EXT * .7
        dim.append(f'<path class="d" pathLength="1" {anim(dt2, .35)} d="{ext}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>')
        dim.append(f'<path class="d" pathLength="1" {anim(dt2 + .25, .35)} d="{ext_d}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>')
        dim.append(f'<path class="fi" {anim(dt2 + .5, .25)} d="{arrowhead(a1[0], a1[1], -45)}{arrowhead(a2[0], a2[1], 135)}" fill="{t["ink2"]}"/>')
        tl, _ = text_strokes(f'{dlen / 8:.1f}', 0, 0, 10, .8, 1, 'start')
        tx0, ty0 = a2[0] + .7071 * 18, a2[1] - .7071 * 18
        rot = [[(tx0 + (px * .7071 + py * .7071), ty0 + (-px * .7071 + py * .7071)) for px, py in ln] for ln in tl]
        dim.append(f'<path class="d dimtxt" pathLength="1" {anim(dt2 + .55, .3)} d="{poly_d(rot)}" stroke="{t["ink"]}" stroke-width="1.05" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
    # -- detail A: a round letter magnified (the O, for Federico), or a corner; static copy of the finished solid --
    letters = [(lt, top) for word, top, placed, x_end in rows for lt in placed]
    top_of = {id(lt): top for lt, top in letters}
    arc = pick_arc([lt for lt, _ in letters], angles=(-38, -58, -20, -75, -90, -120, 38, 58, 90, 120))
    if arc:
        lt, prim, ang = arc
        ltop = top_of[id(lt)]
        ocx, ocy = lt[1] + prim[1] * S, ltop + prim[2] * S
        r_out = prim[3] * S + R_PX
        SC = min(4.4, max(1.1, 2.2 * 30.5 / r_out))   # 2.2 for the O of Federico, labelled 2 : 1
        vx, vy = ocx + 8 * S, ocy - 6 * S              # centre of the magnified area: the walls show up and right
    else:
        lt, vtx, a1_, a2_, vang = pick_vertex([lt for lt, _ in letters])
        ltop = top_of[id(lt)]
        SC = min(4.4, max(1.1, 2.2 * 30.5 / (24 * S + R_PX)))
        bx_, by_ = bisector(a1_, a2_)
        ocx, ocy = lt[1] + vtx[0] * S, ltop + vtx[1] * S
        vx, vy = ocx + bx_ * .3 * DR / SC + 8 * S, ocy + by_ * .3 * DR / SC - 6 * S
    # stroke width, on the first stem of the last row that stands on the baseline (the B, for Federico),
    # not on the letter Detail A magnifies
    st_x = stems([p for p in last[2] if p is not lt], last[1], S) or stems(last[2], last[1], S)
    if st_x:
        ix0, ix1 = st_x[0] - R_PX, st_x[0] + R_PX
        yb_ = last[1] + CAP + R_PX
        yw = yb_ + 18
        dim.append(f'<path class="d" pathLength="1" {anim(dt + .5, .35)} d="M{f(ix0)} {f(yb_ + 4)}V{f(yw + 6)}M{f(ix1)} {f(yb_ + 4)}V{f(yw + 6)}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>')
        dim.append(f'<path class="d" pathLength="1" {anim(dt + .75, .3)} d="M{f(ix0 - 18)} {f(yw)}H{f(ix0)}M{f(ix1 + 18)} {f(yw)}H{f(ix1)}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>')
        dim.append(f'<path class="fi" {anim(dt + .95, .25)} d="{arrowhead(ix0, yw, 0)}{arrowhead(ix1, yw, 180)}" fill="{t["ink2"]}"/>')
        tl, _ = text_strokes(f'{2 * R_PX / 8:.2f}', ix1 + 22, yw + 4, 9.5, .8, 1)
        dim.append(f'<path class="d dimtxt" pathLength="1" {anim(dt + 1.0, .3)} d="{poly_d(tl)}" stroke="{t["ink"]}" stroke-width="1" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')

    label_sc = min(DETAIL_SCALES + (1.0,), key=lambda v: abs(v - SC))
    rr = DR / SC
    dd0 = T_EXT + D_EXT + .1
    lab = text_strokes('A', vx + rr * .72 + 4, vy - rr * .72 - 2, 9.5, .8)[0]
    dim.append(f'<g class="fi" {anim(dd0, .5)}><circle cx="{f(vx)}" cy="{f(vy)}" r="{f(rr)}" stroke="{t["ink2"]}" stroke-width=".8" fill="none" stroke-dasharray="5 2.5"/>'
               f'<path d="{poly_d(lab)}" stroke="{t["ink"]}" stroke-width="1.1" fill="none" stroke-linecap="round" stroke-linejoin="round"/></g>')
    o_d = ''.join(stroke_d(st, lt[1], ltop, S) for st in lt[2][:lt[4]])
    det = []
    for kk in range(NL, -1, -1):
        wall, contour = layer_colors(t, kk) if kk else (t['face'], t['ink'])
        lwk = (.9 if kk < NL else 1.3) if kk else LW
        if kk == NL:
            contour = t['ink2']
        dx, dy = STP[0] * kk, STP[1] * kk
        det.append(f'<g transform="translate({f(dx)} {f(dy)})"><path d="{o_d}" stroke="{contour}" stroke-width="{f(2 * R_PX + lwk / SC * 1.6)}"/>'
                   f'<path d="{o_d}" stroke="{wall}" stroke-width="{f(2 * R_PX - lwk / SC * 1.6)}"/></g>')
    trf = f'translate({DX} {DY}) scale({f(SC)}) translate({f(-vx)} {f(-vy)})'
    gl = max(60.0, rr * 1.7)                      # centre lines across the whole view
    view = (f'<g clip-path="url(#dclip)"><g transform="{trf}" fill="none" stroke-linecap="round">'
            f'<path d="M{f(vx - gl)} {f(ocy)}H{f(vx + gl)}M{f(ocx)} {f(vy - gl)}V{f(vy + gl)}" stroke="{t["con"]}" stroke-width="{f(.7 / SC)}" stroke-dasharray="{f(8 / SC)} {f(2 / SC)} {f(1.5 / SC)} {f(2 / SC)}"/>'
            f'{"".join(det)}</g></g>')
    defs.append(f'<clipPath id="dclip"><circle cx="{DX}" cy="{DY}" r="{f(DR - .6)}"/></clipPath>')
    ccx, ccy = DX + (ocx - vx) * SC, DY + (ocy - vy) * SC
    if arc:
        # radius callout on the outer edge of the arc
        R_out = r_out * SC
        px_, py_ = ccx + R_out * math.cos(math.radians(ang)), ccy + R_out * math.sin(math.radians(ang))
        lx_, ly_ = DX + DR * .46, (DY - DR * 1.0) if ang < 0 else (DY + DR + 3)
        rt = text_strokes(f'R {r_out / 8:.1f}', lx_ + 4, ly_ - 3, 9, .8, 1)[0]
        ann = (f'<path d="M{f(lx_ + 38)} {f(ly_)}H{f(lx_)}L{f(px_)} {f(py_)}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>'
               f'<path d="{arrowhead(px_, py_, math.degrees(math.atan2(py_ - ly_, px_ - lx_)))}" fill="{t["ink2"]}"/>'
               f'<path d="{poly_d(rt)}" stroke="{t["ink"]}" stroke-width="1" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
    else:
        arc_p, heads, atl = angle_dim(ccx, ccy, a1_, a2_, DR * .62, f'{num(vang)}°')
        ann = (f'<path d="{arc_p}" stroke="{t["ink2"]}" stroke-width=".8" fill="none"/>'
               f'<path d="{heads}" fill="{t["ink2"]}"/>'
               f'<path d="{poly_d(atl)}" stroke="{t["ink"]}" stroke-width="1" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
    cap1 = text_strokes('DETAIL A', DX, DY + DR + 25, 11, .8, 1.7, 'middle')[0]
    cap2 = text_strokes(f'SCALE {scale_label(label_sc)}', DX, DY + DR + 41, 7, .8, 1.2, 'middle')[0]
    dim.append(f'<g class="detail">'
               f'<path class="d" pathLength="1" {anim(dd0 + .1, .7, "ease-in-out")} d="{ellipse_d(DX, DY, DR, DR, -90)}" stroke="{t["ink"]}" stroke-width="1.15" fill="none"/>'
               f'<g class="fi" {anim(dd0 + .4, .7)}>{view}</g>'
               f'<g class="fi dimtxt" {anim(dd0 + .8, .5)}>{ann}</g>'
               f'<path class="d" pathLength="1" {anim(dd0 + .6, .5)} d="{poly_d(cap1)}" stroke="{t["ink"]}" stroke-width="1.2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
               f'<path class="fi" {anim(dd0 + .8, .4)} d="{poly_d(cap2)}" stroke="{t["ink2"]}" stroke-width=".8" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
               f'</g>')
    body.append('<g class="dims">' + ''.join(dim) + '</g>')

    # -- general notes: the role ---------------------------------------------------------------
    nt = T_NAME + .3
    out = []
    for s_, dy, cap, is_role in notes:
        col, swt = (t['ink'], 1.7 * cap / 16) if is_role else (t['ink2'], 1.1 * cap / 9.6)
        tl, _ = text_strokes(s_, NX - R_PX, NOTE_Y + dy, cap, .78, cap * .16)
        dur = poly_len(tl) / 4400
        out.append(f'<path class="d" pathLength="1" {anim(nt, dur)} d="{poly_d(tl)}" stroke="{col}" stroke-width="{f(swt)}" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
        nt += dur + .05
    body.append('<g class="notes">' + ''.join(out) + '</g>')
    ph = []
    for s_, dy in phone:
        tl, _ = text_strokes(s_, NX - R_PX, PHONE_Y - 26 + pcap + dy, pcap, .8, 3 * pcap / 26)
        ph.append(f'<path d="{poly_d(tl)}"/>')
    body.append(f'<g class="phone"><g class="fi" {anim(T_NAME + .2, .6)} fill="none" stroke="{t["ink"]}" stroke-width="{f(2.6 * pcap / 26)}" stroke-linecap="round" stroke-linejoin="round">{"".join(ph)}</g></g>')

    # -- title block ---------------------------------------------------------------------------
    tb = []
    bx0, by0, bx1, by1 = 548, FY1 - 86, FX1, FY1
    tbt = T_NAME + .45
    tb.append(title_block(t, bx0, by0, bx1, by1, tbt, CFG, 2, 1.05))
    # an oblique-projection symbol: a small extruded square
    pcx, pcy = 811, by0 + 17
    sym = (f'M{pcx - 10} {pcy - 4}h13v13h-13z'
           f'M{pcx - 10} {pcy - 4}l7 -7h13l-7 7M{pcx + 3} {pcy + 9}l7 -7v-13')
    tb.append(f'<path class="d" pathLength="1" {anim(tbt + .55, .6)} d="{sym}" stroke="{t["ink"]}" stroke-width=".85" fill="none" stroke-linejoin="round"/>')
    body.append('<g class="tblock">' + ''.join(tb) + '</g>')

    # -- the cutter ----------------------------------------------------------------------------
    css.append(pen_tracks(pen, 'cut'))
    rc = R_PX + LW / 2 + 2.5
    cutter = (f'<circle r="{f(rc)}" fill="none" stroke="{t["cut"]}" stroke-width="1.3"/>'
              f'<path d="M{f(-rc - 14)} 0H{f(-rc + 3)}M{f(rc - 3)} 0H{f(rc + 14)}M0 {f(-rc - 14)}V{f(-rc + 3)}M0 {f(rc - 3)}V{f(rc + 14)}" stroke="{t["cut"]}" stroke-width="1.1"/>'
              f'<circle r="2" fill="{t["cut"]}"/>'
              f'<circle class="cut-dn" r="{f(rc + 4)}" fill="none" stroke="{t["cut"]}" stroke-width=".8" stroke-dasharray="2 3"/>')
    body.append(f'<g class="pen"><g class="cut">{cutter}</g></g>')

    css.append('.phone{visibility:hidden}')
    hide = '.notes,.tblock,.zones,.grid rect:first-child,.dimtxt' if phone else '.notes,.zones,.grid rect:first-child,.dimtxt'
    css.append(f'@media (max-width:520px){{.phone{{visibility:visible}}{hide}{{visibility:hidden}}}}')
    css.append('@media (prefers-reduced-motion:reduce){*{animation:none!important}.lay{opacity:1}.pen{visibility:hidden}}')
    svg = svg_doc(W, HH, ''.join(defs), ''.join(css), ''.join(body), title(CFG))
    return svg, dict(name_end=T_NAME, ext_start=T_EXT, ext_end=T_EXT + D_EXT, paper_kb=nbytes // 1024)


# --------------------------------------------------------------------------------------------
# Link buttons: small extruded plates, like the name
# --------------------------------------------------------------------------------------------

def link_plate(theme, label, delay):
    """A link button: a rounded plate extruded five layers up and to the right, the label in capitals and a ↗ in
    the cutter's colour on its face. 52 px tall, with a little air on top so the row keeps its distance from the sheet;
    the width follows the label. It arrives with the name's extrusion: at `delay` the flat plate fades in (.2 s) and
    its layers slide out up and to the right on the name's curve (.4 s), then it rests."""
    t = THEMES[theme]
    cap0, h, pad = 12.5, 52, 22
    nl, st = 5, (1.1, -1.1)
    x0, y0 = 2, 4 + nl * -st[1]
    ph_ = h - 6 - nl * -st[1]
    cy = y0 + ph_ / 2
    tl, tw, cap = link_label(label, x0 + pad, cy, cap0, 2.5, LINK_MAX_W - 78)
    w = round(tw + 2 * pad + 24 + nl * st[0] + 4)
    pw = w - 4 - nl * st[0]

    def rect(dx, dy):
        xa, xb, ya, yb = x0 + dx, x0 + dx + pw, y0 + dy, y0 + dy + ph_
        return (f'M{f(xa + 4)} {f(ya)}H{f(xb - 4)}Q{f(xb)} {f(ya)} {f(xb)} {f(ya + 4)}V{f(yb - 4)}'
                f'Q{f(xb)} {f(yb)} {f(xb - 4)} {f(yb)}H{f(xa + 4)}Q{f(xa)} {f(yb)} {f(xa)} {f(yb - 4)}V{f(ya + 4)}'
                f'Q{f(xa)} {f(ya)} {f(xa + 4)} {f(ya)}Z')

    body = []
    css = [f'@keyframes fade{{from{{opacity:0}}to{{opacity:1}}}}.plate{{animation:fade .2s ease-out {delay:.3f}s both}}']
    for kk in range(nl, -1, -1):
        wall, contour = layer_colors(t, kk * NL / nl) if kk else (t['face'], t['ink'])
        sw = 1.4 if kk == 0 else (1.1 if kk == nl else .8)
        if kk == nl:
            contour = t['ink2']
        cls = ''
        if kk:
            # the layer starts under the face and slides out to where it is drawn
            css.append(f'@keyframes x{kk}{{from{{transform:translate({f(-st[0] * kk)}px,{f(-st[1] * kk)}px)}}to{{transform:none}}}}'
                       f'.x{kk}{{animation:x{kk} .4s cubic-bezier(.16,.84,.3,1) {delay + .08 + .012 * kk:.3f}s both}}')
            cls = f' class="x{kk}"'
        body.append(f'<path{cls} d="{rect(st[0] * kk, st[1] * kk)}" fill="{wall}" stroke="{contour}" stroke-width="{sw}"/>')
    body.append(f'<g fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="{poly_d(tl)}" stroke="{t["ink"]}" '
                f'stroke-width="{f(1.6 * cap / cap0)}"/><path d="{link_arrow(x0 + pad + tw + 12, cy)}" '
                f'stroke="{t["cut"]}" stroke-width="1.4"/></g>')
    return link_doc(w, h, '', f'<g class="plate">{"".join(body)}</g>', label, ''.join(css))


def main():
    rows_at, S = name_layout()
    notes, phone, pcap, HH = notes_layout(S)
    n = len(CFG['links'])
    for th in THEMES:
        svg, info = hero(th, rows_at, S, notes, phone, pcap, HH)
        NP.write(th, svg)
        for i, link in enumerate(CFG['links']):
            NP.write_link(i, th, link_plate(th, link['label'], link_delay(info['ext_start'], i, n)))
        print(f'{th}: {len(svg) // 1024} KB (film {info["paper_kb"]} KB), name ends {info["name_end"]:.2f}s, extruded {info["ext_end"]:.2f}s')
    print(f'{CFG["name"]}: rows {[r for r, _ in rows_at]}, scale {S:.3f}, sheet 860x{HH}')


if __name__ == '__main__':
    main()
