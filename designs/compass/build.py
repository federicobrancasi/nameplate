#!/usr/bin/env python3
"""Sheet 1 of 1 · Compass: a name constructed with rule and compass, then inked, on a Van Dyke print.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs compass

The sheet is a lettering construction plate: guide lines and letter cells in pencil, every circle of every letter
swung by a pair of compasses (seen from above: needle, knuckle, lead, shadow) one after another, centres and tangent
points marked in red pencil, then a technical pen inks the name over the construction and the dimensions, radii,
notes and title block follow. A name with no round letters gets its letter cells stepped off with the compass
instead. One SVG per theme: the paper is a static WebP rendered here with numpy (numpy, scipy, Pillow); everything
else is vector with CSS keyframes. The role is the sheet's general note.
"""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nameplate as NP
import sheet
from sheet import (A, BASE_CSS, LINK_MAX_W, _noise, anim, arc_d, arrowhead, css_track, ellipse_d, f, fit_notes, fit_phone,
                   glyph, hex_rgb, ink_extent, layout_word, link_arrow, link_delay, link_doc, link_label, name_text,
                   pen_tracks, PenTimeline, poly_d, poly_len, prim_points, stroke_d, stroke_points, svg_doc,
                   text_strokes, title, title_block, webp_uri, word_width)

# Compass-friendly S: two true circles instead of the ellipses of the other sheets.
sheet.GLYPHS['S'] = (48, [[A(24, 19.5, 19.5, 19.5, -28, -270), A(24, 59.5, 20.5, 20.5, -90, 150)]])

CFG = NP.config()

W = 860
FX0, FY0, FX1 = 24, 24, 836                      # drawing frame (the bottom edge follows the sheet height)
GAP = 16                                         # letter spacing, glyph units
WORD_GAP = 42                                    # between words, glyph units
ROW_GAP = 46                                     # between rows when a long name takes two, glyph units
X_ROOM = 914 * .79                               # widest the name may be (px): "FEDERICO BRANCASI" at scale .79
S_MAX = 1.4                                      # short names grow up to cap height 112 (the sheet grows with them)
S_TWO = .6                                       # below this scale on one line, try two lines
TOP0 = 116                                       # cap line of the first row
INK_W = 4.8
CALLOUT = {'D': (62, 26), 'O': (118, -26), 'B': (60, 24), 'S': (128, -22), 'U': (62, 26), 'C': (118, -26),
           'G': (118, -26), 'Q': (118, -26), 'J': (118, -26)}   # letter: (angle on its lowest circle, shelf side)
PREF = 'DOBSUCGQJ'

THEMES = {
    'dark': dict(
        ink='#f8ead2', ink2='rgba(248,234,210,.74)', ink3='rgba(248,234,210,.5)',
        pencil='rgba(248,234,210,.34)', pencil2='rgba(248,234,210,.15)',
        red='#ff8b66', red2='rgba(255,139,102,.7)',
        grid1='rgba(248,234,210,.04)', grid2='rgba(248,234,210,.085)',
        trim='rgba(248,234,210,.35)',
        steel='#e9e4da', steel2='#a59c8e', steel_line='rgba(30,18,10,.55)', shadow='rgba(10,5,2,.35)',
        paper=dict(c0='#4a2f1e', c1='#29190f', tooth=3.4, mottle=5.5, fiber=2.6),
    ),
    'light': dict(
        ink='#43281a', ink2='rgba(67,40,26,.76)', ink3='rgba(67,40,26,.52)',
        pencil='rgba(96,70,52,.4)', pencil2='rgba(96,70,52,.17)',
        red='#cc4127', red2='rgba(204,65,39,.72)',
        grid1='rgba(150,100,60,.06)', grid2='rgba(150,100,60,.12)',
        trim='rgba(67,40,26,.4)',
        steel='#f4f1ec', steel2='#9c968c', steel_line='rgba(50,36,26,.7)', shadow='rgba(60,40,20,.16)',
        paper=dict(c0='#fbf6ec', c1='#efe4d0', tooth=2.2, mottle=3.0, fiber=1.4),
    ),
}


def paper_texture(theme, w, h, scale=1.5, seed=23):
    p = THEMES[theme]['paper']
    W2, H2 = int(w * scale), int(h * scale)
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H2, 0:W2].astype(np.float32)
    u, v = xx / W2, yy / H2
    r = np.sqrt(((u - .42) / 1.0) ** 2 + ((v - .35) / .75) ** 2)
    g = np.clip(r / .95, 0, 1) ** 1.6
    c0, c1 = hex_rgb(p['c0']), hex_rgb(p['c1'])
    img = c0[None, None, :] * (1 - g[..., None]) + c1[None, None, :] * g[..., None]
    lum = p['mottle'] * (.55 * _noise(H2, W2, 80 * scale, rng) + .45 * _noise(H2, W2, 20 * scale, rng))
    lum += p['fiber'] * (.5 * _noise(H2, W2, None, rng, aniso=(.6, 9 * scale)) + .5 * _noise(H2, W2, None, rng, aniso=(9 * scale, .6)))
    lum += p['tooth'] * _noise(H2, W2, .7, rng)
    img = img + lum[..., None]
    return webp_uri(img, 80)


# --------------------------------------------------------------------------------------------
# Layout from the config
# --------------------------------------------------------------------------------------------

def row_units(words):
    return sum(word_width(w, 1.0, GAP) for w in words) + WORD_GAP * (len(words) - 1)


def layout():
    """The name on one line (two for long names): rows of placed words, the scale and the plate's key heights."""
    words = [name_text(w) for w in NP.words(CFG['name'])]
    rows, s = [words], min(S_MAX, X_ROOM / row_units(words))
    if len(words) > 1 and s < S_TWO:
        two = [[name_text(w) for w in NP.words(r)] for r in NP.split_two(CFG['name'])]
        s2 = min(S_MAX, X_ROOM / max(row_units(r) for r in two))
        if s2 > s:
            rows, s = two, s2
    s = round(s, 9)
    cap = 80 * s
    # accents above the first row push the plate's top dimensions up, and the name down with them
    acc0 = max(0.0, -min(ink_extent(layout_word(w, 0, 0, s, GAP)[0], 0, s)[0] for w in rows[0]))
    top = TOP0 + max(0.0, acc0 + 12 - 30)
    placed_rows = []
    for i, ws in enumerate(rows):
        if i:
            acc = max(0.0, -min(ink_extent(layout_word(w, 0, 0, s, GAP)[0], 0, s)[0] for w in ws))
            top += cap + max(ROW_GAP * s, acc + 22)
        total = row_units(ws) * s
        x = W / 2 - total / 2 + 8
        out = []
        for w in ws:
            placed, x_end = layout_word(w, x, top, s, GAP)
            out.append((w, x, placed, x_end))
            x = x_end + WORD_GAP * s
        placed_rows.append((top, out))
    return placed_rows, s, acc0


def plate_layout(rows, s):
    """Notes, phone role and the sheet height (the title block sits on the bottom edge of the frame)."""
    bottom = rows[-1][0] + 80 * s                 # baseline of the last row (179.2 for Federico)
    x0 = min(rows[0][1][0][1], 98.0)              # notes start under the name (or at the left margin)
    note_y = bottom + 96.8
    notes, nh = fit_notes(CFG['role'], CFG['before'], 548 - x0 - 12, 15.5, 27, 9.4, 29, 14, 1e9)
    phone_y = bottom + 78
    phone, pcap, ph = fit_phone(CFG['role'] or CFG['before'], min(700, FX1 - 24 - x0), 27, 42, 126)
    fy1 = bottom + 168.8
    if notes:
        fy1 = max(fy1, note_y + nh + 16)
    if phone:
        fy1 = max(fy1, phone_y + ph + 14)
    hh = math.ceil(round(fy1 + 24, 3))
    return dict(x0=x0, note_y=note_y, notes=notes, phone_y=phone_y, phone=phone, pcap=pcap, HH=hh)


# --------------------------------------------------------------------------------------------
# Hero
# --------------------------------------------------------------------------------------------

def callouts(letters, s, top):
    """Up to four radius callouts on the lowest circles of round letters in the last row, spaced apart."""
    cands = []
    for i, (ch, x, strokes, circles, nb) in enumerate(letters):
        base = NP.accents(ch)[0][0]
        if base not in CALLOUT or not circles:
            continue
        cx, cy, r, _ = max(circles, key=lambda c: c[1])
        ang, dx = CALLOUT[base]
        if dx > 0 and cx + r + dx + 80 > FX1 - 8 or dx < 0 and cx - r + dx - 80 < FX0 + 8:
            dx = -dx
            ang = 180 - ang
        px = cx + r * math.cos(math.radians(ang))
        label = f'R {r / 8:.2f}'
        tw = sheet.text_width(label, 9, .8, 1)
        lx = px + dx
        shelf = lx + (tw + 8) * (1 if dx >= 0 else -1)
        cands.append((PREF.index(base), x, i, ang, dx, label, (min(px, shelf), max(px, shelf))))
    chosen = []
    for c in sorted(cands):
        if len(chosen) == 4:
            break
        if all(c[6][1] + 6 < o[6][0] or o[6][1] + 6 < c[6][0] for o in chosen):
            chosen.append(c)
    return sorted(chosen, key=lambda c: c[1])


def hero(theme, rows, S, acc0, P):
    t = THEMES[theme]
    HH = P['HH']
    FY1 = HH - 24
    CAP = 80 * S
    TOP = rows[0][0]
    BOTTOM = rows[-1][0] + CAP
    body, css, defs = [], [BASE_CSS], []
    uri, nbytes = paper_texture(theme, W, HH)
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
    zw, zh = (FX1 - FX0) / 8, (FY1 - FY0) / 3
    for i in range(1, 8):
        x = FX0 + zw * i
        zt.append(f'M{f(x)} 8V{FY0}M{f(x)} {FY1}V{HH - 8}')
    for i in range(1, 3):
        y = FY0 + zh * i
        zt.append(f'M8 {f(y)}H{FX0}M{FX1} {f(y)}H{W - 8}')
    zt.append(f'M{W / 2} 2V{FY0 + 9}M{W / 2} {FY1 - 9}V{HH - 2}M2 {f(HH / 2)}H{FX0 + 9}M{FX1 - 9} {f(HH / 2)}H{W - 2}')
    for i in range(8):
        cx = FX0 + zw * (i + .5)
        for ly in (19.2, HH - 12.8):
            zl += text_strokes(str(i + 1), cx, ly, 6.6, .8, 0, 'middle')[0]
    for i in range(3):
        cy = FY0 + zh * (i + .5) + 3.3
        for lx in (16, W - 16):
            zl += text_strokes('ABC'[i], lx, cy, 6.6, .8, 0, 'middle')[0]
    fr.append(f'<g class="fi zones" {anim(.5, .7)}><path d="{"".join(zt)}" stroke="{t["ink2"]}" stroke-width=".75" fill="none"/>'
              f'<path d="{poly_d(zl)}" stroke="{t["ink2"]}" stroke-width=".75" fill="none" stroke-linecap="round" stroke-linejoin="round"/></g>')
    body.append('<g>' + ''.join(fr) + '</g>')

    # every letter with the cap line it stands on: (ch, x, strokes, circles, n_base, top)
    letters = [(ch, x, st, ci, nb, top) for top, words in rows for _, _, placed, _ in words for (ch, x, st, ci, nb) in placed]

    # -- pencil construction ---------------------------------------------------------------------
    pen_g = []
    k = 0
    for top, words in rows:
        for j, yy in enumerate((top, top + CAP * .5, top + CAP)):
            col = t['pencil'] if j != 1 else t['pencil2']
            pen_g.append(f'<path class="d" pathLength="1" {anim(.45 + .08 * k, .8, "ease-out")} d="M{FX0 + 12} {f(yy)}H{FX1 - 12}" stroke="{col}" stroke-width=".7" fill="none"/>')
            k += 1
    # the lettering grid: tenths of the cap height, across the name only
    tenths = ''
    for top, words in rows:
        xg0, xg1 = words[0][2][0][1] - 14, words[-1][3] + 14
        tenths += ''.join(f'M{f(xg0)} {f(top + CAP * k / 10)}H{f(xg1)}' for k in range(1, 10) if k != 5)
    pen_g.append(f'<path class="fi" {anim(.8, .8)} d="{tenths}" stroke="{t["pencil2"]}" stroke-width=".45" fill="none"/>')
    cells = []
    for ch, x, strokes, circles, nb, top in letters:
        w = glyph(ch)[0] * S
        for xx in sorted({x, x + w}):
            cells.append(f'M{f(xx)} {f(top - 12)}V{f(top + CAP + 12)}')
    pen_g.append(f'<path class="d" pathLength="1" {anim(.75, .9, "ease-in-out")} d="{"".join(cells)}" stroke="{t["pencil2"]}" stroke-width=".6" fill="none"/>')
    # diagonals extended past their ends, as drawn against a straightedge
    diag = []
    for ch, x, strokes, circles, nb, top in letters:
        for st in strokes[:nb]:
            for p in st:
                if p[0] == 'L' and abs(p[1] - p[3]) > .5 and abs(p[2] - p[4]) > .5:
                    x1, y1, x2, y2 = x + p[1] * S, top + p[2] * S, x + p[3] * S, top + p[4] * S
                    ln = math.hypot(x2 - x1, y2 - y1)
                    ux, uy = (x2 - x1) / ln, (y2 - y1) / ln
                    e = 13
                    diag.append(f'M{f(x1 - ux * e)} {f(y1 - uy * e)}L{f(x2 + ux * e)} {f(y2 + uy * e)}')
    if diag:
        pen_g.append(f'<path class="d" pathLength="1" {anim(1.0, .7, "ease-out")} d="{"".join(diag)}" stroke="{t["pencil"]}" stroke-width=".6" fill="none"/>')

    # circles, in the order the compass swings them: (cx, cy, r, start angle, sweep)
    swings = []
    for ch, x, strokes, circles, nb, top in letters:
        for (cx, cy, rx, ry) in circles:
            if all((cx, cy, rx) != sw[:3] for sw in swings):
                swings.append((cx, cy, rx, -120 + 37 * len(swings), 360))
    if not swings:
        # no round letters: the compass steps off each letter cell along the base line instead
        for ch, x, strokes, circles, nb, top in letters:
            w = glyph(ch)[0] * S
            if w > 4:
                swings.append((x, top + CAP, w, -24, 48))
    C_T0, C_SWEEP, C_HOP = 1.05, .17, .08
    comp_keys = []   # (t_start, cx, cy, r, a0, sweep)
    tc = C_T0
    for (cx, cy, r, a0, sweep) in swings:
        comp_keys.append((tc, cx, cy, r, a0, sweep))
        d = ellipse_d(cx, cy, r, r, a0) if sweep == 360 else arc_d(cx, cy, r, a0, a0 + sweep)
        pen_g.append(f'<path class="d" pathLength="1" {anim(tc, C_SWEEP)} d="{d}" stroke="{t["pencil"]}" stroke-width=".7" fill="none"/>')
        tc += C_SWEEP + C_HOP
    C_END = tc - C_HOP
    body.append('<g class="pencil">' + ''.join(pen_g) + '</g>')

    # red pencil: centres and tangent points
    red, tang = [], []
    for k, (tc_, cx, cy, r, a0, sweep) in enumerate(comp_keys):
        red.append(f'<path class="fi" {anim(tc_ + C_SWEEP, .25)} d="M{f(cx - 4)} {f(cy)}H{f(cx + 4)}M{f(cx)} {f(cy - 4)}V{f(cy + 4)}"/>')
    for ch, x, strokes, circles, nb, top in letters:
        for st in strokes[:nb]:
            for a, b in zip(st, st[1:]):
                if a[0] == 'A' or b[0] == 'A':
                    px, py = prim_points(b)[0]
                    tang.append((x + px * S, top + py * S))
            for p in (st[0], st[-1]):
                if p[0] == 'A':
                    for q in (prim_points(p)[0], prim_points(p)[-1]):
                        tang.append((x + q[0] * S, top + q[1] * S))
    body.append(f'<g class="red" stroke="{t["red2"]}" stroke-width=".8" fill="none">{"".join(red)}</g>')

    # -- ink: a technical pen follows the compass ---------------------------------------------------
    sk = [(st, x, top) for ch, x, strokes, circles, nb, top in letters for st in strokes]
    T_INK = C_T0 + min(7, len(comp_keys) // 2) * (C_SWEEP + C_HOP) + .2
    pen = PenTimeline(start=(-30, TOP + 40), t0=T_INK - .55, v_down=1900, v_up=3300, ease_down=(.33, 0, .67, 1),
                      ease_up=(.5, 0, .5, 1), base_down=.012, base_up=.015, lift=.007)
    p0 = stroke_points(sk[0][0], sk[0][1], sk[0][2], S)[0]
    pen.travel(p0, speed=900, n=16, pause=0)
    pen.t = max(pen.t, T_INK)
    ink = []
    for st, x, top in sk:
        pts = stroke_points(st, x, top, S, 2.0)
        d0, dur = pen.draw(pts)
        ink.append(f'<path class="d" pathLength="1" {anim(d0, dur, pen.e_down.css)} d="{stroke_d(st, x, top, S)}"/>')
    T_NAME = pen.t
    pen.travel((W + 30, TOP + 30), speed=1400, n=16, pause=.1)
    body.append(f'<g fill="none" stroke="{t["ink"]}" stroke-width="{INK_W}" stroke-linecap="round" stroke-linejoin="round">{"".join(ink)}</g>')
    if tang:
        tp = ''.join(f'<circle cx="{f(x)}" cy="{f(y)}" r="1.7"/>' for x, y in tang)
        body.append(f'<g class="fi" {anim(T_NAME + .05, .4)} fill="none" stroke="{t["red"]}" stroke-width=".9">{tp}</g>')

    # -- dimensions ----------------------------------------------------------------------------
    dim = []
    dt = T_NAME - .2
    first = rows[0][1]
    xa0 = first[0][2][0][1]
    x_end = max(words[-1][3] for _, words in rows)
    yd1 = TOP - max(30.0, acc0 + 12)
    yd2 = yd1 - 28

    def hdim(x0, x1, y, label, d0, ext_from, ext_from1=None):
        e1 = ext_from if ext_from1 is None else ext_from1
        out = [f'<path class="d" pathLength="1" {anim(d0, .4)} d="M{f(x0)} {f(ext_from)}V{f(y - 6)}M{f(x1)} {f(e1)}V{f(y - 6)}" stroke="{t["ink2"]}" stroke-width=".75" fill="none"/>']
        mid = (x0 + x1) / 2
        out.append(f'<path class="d" pathLength="1" {anim(d0 + .2, .4, "ease-out")} d="M{f(mid)} {f(y)}H{f(x0)}M{f(mid)} {f(y)}H{f(x1)}" stroke="{t["ink2"]}" stroke-width=".75" fill="none"/>')
        out.append(f'<path class="fi" {anim(d0 + .5, .25)} d="{arrowhead(x0, y, 180, 8, 1.6)}{arrowhead(x1, y, 0, 8, 1.6)}" fill="{t["ink2"]}"/>')
        tl, _ = text_strokes(label, mid, y - 5, 9.5, .8, 1, 'middle')
        out.append(f'<path class="d dimtxt" pathLength="1" {anim(d0 + .55, .3)} d="{poly_d(tl)}" stroke="{t["ink"]}" stroke-width="1" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
        return out

    # chain over the words of the first row (words and the spaces between them), then the overall width
    edges = []
    for _, x0, _, x1 in first:
        edges += [x0, x1]
    for i, (a, b) in enumerate(zip(edges, edges[1:])):
        dim += hdim(a, b, yd1, f'{(b - a) / 8:.1f}', dt + .1 * i, TOP - 14)
    if len(edges) > 2 or len(rows) > 1:
        top_last = rows[-1][0] if x_end > first[-1][3] + 1e-6 else TOP
        dim += hdim(xa0, x_end, yd2, f'{(x_end - xa0) / 8:.1f}', dt + .1 * (len(edges) - 2) + .15, yd1 - 4,
                    top_last - 14 if top_last != TOP else yd1 - 4)
    # cap heights on the left (with the gap between rows)
    xd = min(r[1][0][2][0][1] for r in rows) - 24
    ys = []
    for top, words in rows:
        ys += [top, top + CAP]
    ext = ''.join(f'M{f(r[1][0][2][0][1] - 8)} {f(y)}H{f(xd - 6)}' for r in rows for y in (r[0], r[0] + CAP))
    dim.append(f'<path class="d" pathLength="1" {anim(dt + .1, .4)} d="{ext}" stroke="{t["ink2"]}" stroke-width=".75" fill="none"/>')
    for i, (ya, yb) in enumerate(zip(ys, ys[1:])):
        dd = dt + .3 + .12 * i
        dim.append(f'<path class="d" pathLength="1" {anim(dd, .35, "ease-out")} d="M{f(xd)} {f(ya)}V{f(yb)}" stroke="{t["ink2"]}" stroke-width=".75" fill="none"/>')
        dim.append(f'<path class="fi" {anim(dd + .25, .25)} d="{arrowhead(xd, ya, -90, 8, 1.6)}{arrowhead(xd, yb, 90, 8, 1.6)}" fill="{t["ink2"]}"/>')
        tl, _ = text_strokes(f'{(yb - ya) / 8:.1f}', 0, 0, 9.5, .8, 1, 'middle')
        cy = (ya + yb) / 2
        rot = [[(xd - 5 + py, cy - px) for px, py in ln] for ln in tl]
        dim.append(f'<path class="d dimtxt" pathLength="1" {anim(dd + .3, .3)} d="{poly_d(rot)}" stroke="{t["ink"]}" stroke-width="1" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')

    # radius callouts below the name
    last = [lt[:5] for lt in letters if lt[5] == rows[-1][0]]
    for n, (_, _, i, ang, dx, label, _) in enumerate(callouts(last, S, rows[-1][0])):
        ch, x, strokes, circles, nb = last[i]
        cx, cy, r, _ = max(circles, key=lambda c: c[1])
        px, py = cx + r * math.cos(math.radians(ang)), cy + r * math.sin(math.radians(ang))
        ly = BOTTOM + 42
        lx = px + dx
        tl, tw = text_strokes(label, lx + (4 if dx >= 0 else -4), ly - 4, 9, .8, 1, 'start' if dx >= 0 else 'end')
        shelf = lx + (tw + 8) * (1 if dx >= 0 else -1)
        d0 = dt + .5 + .1 * n
        dim.append('<g class="callout">'
                   f'<path class="d" pathLength="1" {anim(d0, .45, "ease-out")} d="M{f(shelf)} {f(ly)}H{f(lx)}L{f(px)} {f(py)}" stroke="{t["ink2"]}" stroke-width=".75" fill="none"/>'
                   f'<path class="fi" {anim(d0 + .35, .25)} d="{arrowhead(px, py, math.degrees(math.atan2(py - ly, px - lx)), 8, 1.6)}" fill="{t["ink2"]}"/>'
                   f'<path class="d" pathLength="1" {anim(d0 + .4, .3)} d="{poly_d(tl)}" stroke="{t["ink"]}" stroke-width="1" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
                   '</g>')
    body.append('<g class="dims">' + ''.join(dim) + '</g>')

    # -- notes and title block ---------------------------------------------------------------------
    tb_y0 = FY1 - 86
    nt = T_NAME + .2
    out = []
    for s_, dy, cap, is_role in P['notes']:
        col, swt = (t['ink'], 1.65 * cap / 15.5) if is_role else (t['ink2'], 1.1 * cap / 9.4)
        tl, _ = text_strokes(s_, P['x0'], P['note_y'] + dy, cap, .78, cap * .16)
        dur = poly_len(tl) / 4400
        out.append(f'<path class="d" pathLength="1" {anim(nt, dur)} d="{poly_d(tl)}" stroke="{col}" stroke-width="{f(swt)}" fill="none" stroke-linecap="round" stroke-linejoin="round"/>')
        nt += dur + .05
    body.append('<g class="notes">' + ''.join(out) + '</g>')
    ph = []
    pcap = P['pcap']
    for s_, dy in P['phone']:
        tl, _ = text_strokes(s_, P['x0'], P['phone_y'] - 27 + pcap + dy, pcap, .8, 3 * pcap / 27)
        ph.append(f'<path d="{poly_d(tl)}"/>')
    body.append(f'<g class="phone"><g class="fi" {anim(T_NAME + .2, .6)} fill="none" stroke="{t["ink"]}" stroke-width="{f(2.7 * pcap / 27)}" stroke-linecap="round" stroke-linejoin="round">{"".join(ph)}</g></g>')

    tb = []
    bx0, by0, bx1, by1 = 548, tb_y0, FX1, FY1
    tbt = T_NAME + .4
    tb.append(title_block(t, bx0, by0, bx1, by1, tbt, CFG, 3, 1.05))
    # a little compass rose of construction: circle, centre, radius
    pcx, pcy = 811, by0 + 17
    sym = (f'M{pcx - 11} {f(pcy)}a11 11 0 1 0 22 0a11 11 0 1 0 -22 0M{pcx - 4} {f(pcy)}H{pcx + 4}M{pcx} {f(pcy - 4)}V{f(pcy + 4)}'
           f'M{pcx} {f(pcy)}L{f(pcx + 11 * math.cos(math.radians(-35)))} {f(pcy + 11 * math.sin(math.radians(-35)))}')
    tb.append(f'<path class="d" pathLength="1" {anim(tbt + .55, .6)} d="{sym}" stroke="{t["ink"]}" stroke-width=".85" fill="none"/>')
    body.append('<g class="tblock">' + ''.join(tb) + '</g>')

    # -- the compass, seen from the front and above: needle on the centre, lead on the circle, legs up to the knuckle --
    HK = 50.0                      # knuckle height on screen
    SH = (.62, .34)                # shadow direction per unit of height (light from the upper left)
    t_begin, t_end = C_T0 - .5, C_END + .55
    states = []                    # (time, needle, lead, lift)

    def lead(cx, cy, r, a):
        return cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))

    c0 = comp_keys[0]
    LIFT = 9.0
    states.append((t_begin, (c0[1] - 90, c0[2] - 70), (c0[1] - 90 + c0[3], c0[2] - 70), LIFT))
    KS = 12
    prev = None
    for (tc_, cx, cy, r, a0, sweep) in comp_keys:
        start = ((cx, cy), lead(cx, cy, r, a0))
        if prev:
            # lift off, carry, set down: the midpoint of the hop is raised off the paper
            (pn, pl) = prev
            m = lambda a, b: ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            states.append((tc_ - C_HOP / 2, m(pn, start[0]), m(pl, start[1]), LIFT))
        ks = KS if sweep == 360 else 4
        for j in range(ks + 1):
            states.append((tc_ + C_SWEEP * j / ks, (cx, cy), lead(cx, cy, r, a0 + sweep * j / ks), 0.0))
        prev = ((cx, cy), lead(cx, cy, r, a0 + sweep))
    cl = comp_keys[-1]
    states.append((t_end, (W + 70, cl[2] - 60), (W + 70 + cl[3], cl[2] - 60), LIFT))
    # Every moving part is a CSS track.  A leg is a unit segment M0 0H1 placed with translate·rotate·scaleX:
    # scaleX stretches only its length, so the stroke width stays true.
    tracks = {k: [] for k in ('sl1', 'sl2', 'sh', 'l1', 'l2', 'hd', 'kn', 'ld', 'nd')}
    prev_ang = {}

    def seg(key, tt, ax, ay, bx, by):
        ang = math.degrees(math.atan2(by - ay, bx - ax))
        if key in prev_ang:
            while ang - prev_ang[key] > 180:
                ang -= 360
            while ang - prev_ang[key] < -180:
                ang += 360
        prev_ang[key] = ang
        ln = max(math.hypot(bx - ax, by - ay), .01)
        tracks[key].append((tt, f'transform:translate({ax:.2f}px,{ay:.2f}px) rotate({ang:.2f}deg) scaleX({ln:.2f})'))

    def pt(key, tt, x, y):
        tracks[key].append((tt, f'transform:translate({x:.2f}px,{y:.2f}px)'))

    for tt, (nx_, ny_), (px_, py_), lf in states:
        mx, my = (nx_ + px_) / 2, (ny_ + py_) / 2
        hx, hy = mx, my - HK - lf
        sx, sy = mx + (HK + lf) * SH[0], my + (HK + lf) * SH[1]
        seg('sl1', tt, nx_ + lf * SH[0], ny_ + lf * SH[1], sx, sy)
        seg('sl2', tt, sx, sy, px_ + lf * SH[0], py_ + lf * SH[1])
        seg('sh', tt, sx, sy, sx + 15 * SH[0], sy + 15 * SH[1])
        seg('l1', tt, nx_, ny_ - lf, hx, hy)
        seg('l2', tt, hx, hy, px_, py_ - lf)
        pt('hd', tt, hx, hy)
        pt('kn', tt, hx, hy)
        pt('ld', tt, px_, py_ - lf)
        pt('nd', tt, nx_, ny_ - lf)
    for k, fr_ in tracks.items():
        css.append(css_track(f'c-{k}', fr_, 'linear', t_begin, t_end))
    unit = 'M0 0H1'
    compass = (f'<g class="compass" fill="none">'
               f'<g class="c-sl1"><path d="{unit}" stroke="{t["shadow"]}" stroke-width="2.6"/></g>'
               f'<g class="c-sl2"><path d="{unit}" stroke="{t["shadow"]}" stroke-width="2.6"/></g>'
               f'<g class="c-sh"><path d="{unit}" stroke="{t["shadow"]}" stroke-width="4.6"/></g>'
               f'<g class="c-l1"><path d="{unit}" stroke="{t["steel_line"]}" stroke-width="3.6"/><path d="{unit}" stroke="{t["steel"]}" stroke-width="2.2"/></g>'
               f'<g class="c-l2"><path d="{unit}" stroke="{t["steel_line"]}" stroke-width="3.6"/><path d="{unit}" stroke="{t["steel"]}" stroke-width="2.2"/></g>'
               f'<g class="c-hd"><path d="M0 0V-15" stroke="{t["steel_line"]}" stroke-width="5.6" stroke-linecap="round"/>'
               f'<path d="M0 0V-15" stroke="{t["steel2"]}" stroke-width="4" stroke-linecap="round"/></g>'
               f'<g class="c-kn"><circle r="5.2" fill="{t["steel"]}" stroke="{t["steel_line"]}" stroke-width=".9"/><circle r="2.2" fill="{t["steel2"]}"/></g>'
               f'<g class="c-ld"><circle r="1.9" fill="{t["red"]}"/></g>'
               f'<g class="c-nd"><circle r="1.5" fill="{t["steel_line"]}"/></g>'
               f'</g>')
    # the technical pen, held a little off vertical, with its shadow on the paper
    css.append(pen_tracks(pen, 'nib'))
    nib = (f'<path d="M0 0L{f(22 * SH[0] * 2.2)} {f(22 * SH[1] * 2.2)}" stroke="{t["shadow"]}" stroke-width="4.5" stroke-linecap="round"/>'
           f'<path d="M0 0L2.4 -11" stroke="{t["steel_line"]}" stroke-width="2.2" stroke-linecap="round"/>'
           f'<path d="M2.4 -11L10 -46" stroke="{t["steel_line"]}" stroke-width="7.4" stroke-linecap="round"/>'
           f'<path d="M2.4 -11L10 -46" stroke="{t["steel"]}" stroke-width="5.6" stroke-linecap="round"/>'
           f'<path d="M4.1 -19L5 -23" stroke="{t["red"]}" stroke-width="5.6"/>'
           f'<circle r="1.4" fill="{t["ink"]}"/>')
    body.append(f'<g class="tools">{compass}<g class="nib">{nib}</g></g>')

    css.append('.phone{visibility:hidden}')
    hide = '.notes,.tblock,.zones,.grid rect:first-child,.dimtxt,.callout' if P['phone'] else '.notes,.zones,.grid rect:first-child,.dimtxt,.callout'
    css.append(f'@media (max-width:520px){{.phone{{visibility:visible}}{hide}{{visibility:hidden}}}}')
    css.append('@media (prefers-reduced-motion:reduce){*{animation:none!important}.tools{visibility:hidden}}')
    svg = svg_doc(W, HH, ''.join(defs), ''.join(css), ''.join(body), title(CFG))
    return svg, dict(name_end=T_NAME, compass_end=C_END, paper_kb=nbytes // 1024)


# --------------------------------------------------------------------------------------------
# Link buttons: lettering cells, the same construction as the name
# --------------------------------------------------------------------------------------------

def link_cell(theme, label, delay):
    """A link button: a lettering cell on the same paper, inked frame with centre ticks, pencil guide lines at
    the cap and base lines, the label in capitals and a red ↗. 46 px tall; the width follows the label.
    Constructed, then inked, like the name: at `delay` the cell fades in and rises 4 px into place (.35 s), and the
    label and ↗ are inked over it .12 s later (.3 s), then it rests."""
    t = THEMES[theme]
    p = t['paper']
    cap0, h = 12.5, 46
    tl, tw, cap = link_label(label, 16, h / 2, cap0, 2.6, LINK_MAX_W - 66)
    w = round(tw + 66)
    x0, y0, x1, y1 = 3, 5, w - 3, h - 5
    body = (f'<g class="cell"><rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" fill="url(#lp)"/>'
            f'<path d="M{x0} {y0}H{x1}V{y1}H{x0}Z" fill="none" stroke="{t["ink"]}" stroke-width="1.4"/>'
            f'<path d="M{x0 + 4} {f(h / 2 - cap / 2)}H{x1 - 4}M{x0 + 4} {f(h / 2 + cap / 2)}H{x1 - 4}" '
            f'stroke="{t["pencil"]}" stroke-width=".6"/>'
            f'<path d="M{x0 - 3} {h / 2}H{x0 + 5}M{x1 - 5} {h / 2}H{x1 + 3}M{f(w / 2)} {y0 - 5}V{y0 + 5}M{f(w / 2)} '
            f'{y1 - 5}V{y1 + 5}" stroke="{t["ink2"]}" stroke-width=".8"/>'
            f'<g class="ink" fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="{poly_d(tl)}" stroke="{t["ink"]}" '
            f'stroke-width="{f(1.6 * cap / cap0)}"/><path d="{link_arrow(16 + tw + 12, h / 2)}" stroke="{t["red"]}" '
            f'stroke-width="1.4"/></g></g>')
    defs = (f'<linearGradient id="lp" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{p["c0"]}"/>'
            f'<stop offset="1" stop-color="{p["c1"]}"/></linearGradient>')
    css = ('@keyframes cell{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}'
           '@keyframes ink{from{opacity:0}to{opacity:1}}'
           f'.cell{{animation:cell .35s cubic-bezier(.2,.8,.2,1) {delay:.3f}s both}}'
           f'.ink{{animation:ink .3s ease-out {delay + .12:.3f}s both}}')
    return link_doc(w, h, defs, body, label, css)


def main():
    rows, S, acc0 = layout()
    P = plate_layout(rows, S)
    n = len(CFG['links'])
    for th in THEMES:
        svg, info = hero(th, rows, S, acc0, P)
        NP.write(th, svg)
        for i, link in enumerate(CFG['links']):
            NP.write_link(i, th, link_cell(th, link['label'], link_delay(info['name_end'], i, n)))
        print(f'{th}: {len(svg) // 1024} KB (paper {info["paper_kb"]} KB), compass ends {info["compass_end"]:.2f}s, name ends {info["name_end"]:.2f}s')
    print(f'{CFG["name"]}: rows {[[w for w, *_ in ws] for _, ws in rows]}, scale {S:.3f}, sheet 860x{P["HH"]}')


if __name__ == '__main__':
    main()
