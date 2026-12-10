#!/usr/bin/env python3
"""Border Beam · Afterglow: a dev-tool hero card whose border beam is a real light source.

    node bin/nameplate.mjs build --name "Ada Lovelace" --role "…" --designs border-beam-afterglow

One SVG per theme. As the comet runs around the card's edge it lights a pool of the surface, the grid lines
near it, the letters of the name it passes and the hairline border behind it (a long faint afterglow). The
name is the Geist headline; the role sits under it (first clause bright, the rest muted) and the 'before'
line becomes the logo band at the bottom. On a phone (below 520 px) the card swaps to a big two-line name
and the role's first clause. Pure vector: text is shaped with HarfBuzz and drawn as paths.
Each link becomes a pill button under the card: the first a solid one with an arrow, the rest ghost pills
with an icon.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nameplate as NP
from beamkit import (CAP, RRect, Style, before_parts, f, fit_name, follow_keyframes, line_paths, link_button,
                     phone_layout, ramp, role_words, svg_open, wrap_words)

CFG = NP.config()
NAME = CFG['name']

PAL = {
    'dark': dict(
        page='#0d1117', card='#060709', cardTop='#0b0d12', line='#ffffff', lineA=0.09, grid='#ffffff', gridA=0.055,
        lit='#bfdbfe', litA=0.55, cross='#ffffff', crossA=0.24,
        text='#ededef', muted='#a1a1aa', dim='#71717a', mark='#7c7c86',
        nameTop='#ffffff', nameMid='#e4e4e7', nameBot='#8b8b96',
        glow='#3b82f6', glowA=0.30, glow2='#e0f2fe', glow2A=0.07,
        rim='#ffffff', rimA=0.45,
        beam=['#312e81', '#4f46e5', '#3b82f6', '#38bdf8', '#7dd3fc', '#e0f2fe', '#ffffff'],
        after='#60a5fa', afterA=0.8,
        pool='#3b82f6', poolA=0.24, letter='#93c5fd', letterA=0.75, bloom='#60a5fa', bloomA=0.75, star='#ffffff', starHalo='#93c5fd', starR=46,
        band='#000000', bandA=0.32,
    ),
    'light': dict(
        page='#ffffff', card='#ffffff', cardTop='#ffffff', line='#000000', lineA=0.1, grid='#000000', gridA=0.06,
        lit='#2563eb', litA=0.34, cross='#000000', crossA=0.26,
        text='#0a0a0b', muted='#52525b', dim='#71717a', mark='#a1a1aa',
        nameTop='#09090b', nameMid='#18181b', nameBot='#55555f',
        glow='#3b82f6', glowA=0.12, glow2='#93c5fd', glow2A=0.10,
        rim='#3b82f6', rimA=0.0,
        beam=['#eef2ff', '#c7d2fe', '#a5b4fc', '#818cf8', '#60a5fa', '#3b82f6', '#1d4ed8'],
        after='#3b82f6', afterA=0.6,
        pool='#3b82f6', poolA=0.085, letter='#2563eb', letterA=0.8, bloom='#3b82f6', bloomA=0.30, star='#1d4ed8', starHalo='#60a5fa', starR=28,
        band='#f4f4f5', bandA=0.55,
    ),
}

HW = 880
M = 14            # margin around the card, so the glow can spill onto the page (and fade out before the image edge)
HR = 24
SPEED = RRect(M, M, HW - M, 440 - M, HR).per / 7.5   # units/s: one lap of the original 852 x 412 card took 7.5 s

NAME_S = Style(92, 640, -0.046)
SUB_S = Style(21, 400, -0.005)
LABEL_S = Style(11, 500, 0.12, mono=True)
MARK_S = Style(21, 650, -0.012)
NAME_M = Style(150, 650, -0.05)
SUB_M = Style(40, 430, -0.012)

NAME_W = 760      # widest the desktop headline may be
SUB_W = 720       # widest a role line may be
BAND_W = 780      # widest the logo band may be


def layout():
    """Everything that depends on the config, in card units (the card's top edge is at y = M)."""
    L = {}
    x0, x1 = M, HW - M
    cx = HW / 2
    # desktop: the headline's cap height starts where the original's did ("Federico Brancasi" at 92, baseline 200)
    lines, size = fit_name(NAME, NAME_S, NAME_W, 0.7)
    ns = NAME_S.at(size)
    top = 200 - CAP * 92
    base = [top + CAP * size + i * size * 1.04 for i in range(len(lines))]
    L['name'] = [(ln, y) for ln, y in zip(lines, base)]
    L['name_s'] = ns
    y = base[-1]
    sub = wrap_words(SUB_S, role_words(CFG['role']), SUB_W) if CFG['role'] else []
    L['sub'] = []
    for i, words in enumerate(sub):
        y = base[-1] + 48 + 28 * i
        L['sub'].append((words, y))
    bottom = y + (0 if sub else 22)
    label, marks = before_parts(CFG['before'])
    L['band'] = None
    if label or marks:
        band_y = bottom + 88
        L['band'] = band_strip(label, marks, cx, band_y + 56)
        L['band_y'] = band_y
        y1 = band_y + 90
        if L['band']['k'] < 0.85:
            # too long for one row at a readable size: the caption (wrapped if need be) over the marks
            L['band'] = band_rows(label, marks, cx, band_y)
            y1 = L['band']['bottom']
    else:
        y1 = bottom + 96
    L['y1'] = y1 = math.ceil(y1)
    L['HH'] = y1 + M
    # phone: a big name and the role's first clause, centred on the card (the original's sits 4.75 units low)
    ph = phone_layout(NAME, CFG['role'], NAME_M, 134 / 150, SUB_M, 78, M, y1, 4.75)
    L['pname'] = list(zip(ph['lines'], ph['ys']))
    L['pname_s'] = NAME_M.at(ph['size'])
    L['prole'] = list(zip(ph['role_lines'], ph['role_ys']))
    L['prole_s'] = ph['role_style']
    return L


def band_strip(label, marks, cx, marks_y):
    """The logo band: a mono caption ('BEFORE THAT, ML RESEARCH AT') and the places as marks, scaled to fit."""
    label = label.upper()
    lw = LABEL_S.width(label) if label else 0
    ws = [MARK_S.width(m) for m in marks]
    g1, g2 = (36 if label and marks else 0), 32
    total = lw + g1 + sum(ws) + g2 * max(0, len(marks) - 1)
    k = min(1.0, BAND_W / total) if total else 1.0
    return dict(label=label, marks=marks, lw=lw, ws=ws, g1=g1, g2=g2, total=total, k=k, cx=cx, y=marks_y)


def band_rows(label, marks, cx, band_y):
    """The logo band on two rows or more: the mono caption, wrapped to BAND_W, then the marks scaled to fit."""
    label = label.upper()
    lines = [' '.join(t for t, _ in ln) for ln in wrap_words(LABEL_S, [(w, 0) for w in label.split()], BAND_W)]
    ws = [MARK_S.width(m) for m in marks]
    g2 = 32
    total = sum(ws) + g2 * max(0, len(marks) - 1)
    k = min(1.0, BAND_W / total) if total else 1.0
    first = band_y + (40 if marks else 46)
    ys = [first + 18 * i for i in range(len(lines))]
    marks_y = (ys[-1] if ys else band_y + 20) + 36
    bottom = (marks_y if marks else ys[-1] + 4) + 34
    return dict(rows=True, lines=lines, ys=ys, marks=marks, ws=ws, g2=g2, total=total, k=k, cx=cx, y=marks_y,
                bottom=bottom)


def hero(theme, L):
    p = PAL[theme]
    HH, y1v = L['HH'], L['y1']
    rr = RRect(M, M, HW - M, y1v, HR)
    card_d, per = rr.d, rr.per
    x0, y0, x1, y1 = rr.x0, rr.y0, rr.x1, rr.y1
    cx = HW / 2
    T = per / SPEED

    name_s = L['name_s']
    sub_s = SUB_S
    label_s = LABEL_S
    mark_s = MARK_S
    band_y = L.get('band_y')
    name_d = ''.join(name_s.d(ln, cx, y, 'middle') for ln, y in L['name'])

    css = (
        '.m{visibility:hidden}'
        '@media (max-width:520px){.d{visibility:hidden}.m{visibility:visible}.core path{stroke-width:3.6px}}'
        f'.bm{{animation:bm {f(T)}s linear infinite}}'
        f'@keyframes bm{{from{{stroke-dashoffset:0}}to{{stroke-dashoffset:{f(-per)}}}}}'
        f'.hd{{animation:hd {f(T)}s linear infinite}}.hi{{animation:hi {f(T)}s linear infinite}}'
        + follow_keyframes('hd', rr) + follow_keyframes('hi', rr, inverse=True) +
        '.r1,.r2,.r3{animation:rise 1.2s cubic-bezier(.16,1,.3,1) both}.r2{animation-delay:.1s}.r3{animation-delay:.22s}'
        '@keyframes rise{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}'
        '.still{visibility:hidden}'
        '@media (prefers-reduced-motion:reduce){.bm,.hd,.hi,.r1,.r2,.r3{animation:none}.mv{visibility:hidden}.still{visibility:visible}}'
    )
    title = NAME + '.' + (f' {NP.plain(CFG["role"])}' if CFG['role'] else '') + (f' {NP.plain(CFG["before"])}' if CFG['before'] else '')
    o = [svg_open(HW, HH, title, css)]

    # ---------------------------------------------------------------- defs
    o.append('<defs>')
    o.append(f'<clipPath id="card"><path d="{card_d}"/></clipPath>')
    o.append(f'<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{p["cardTop"]}"/>'
             f'<stop offset="1" stop-color="{p["card"]}"/></linearGradient>')
    o.append(f'<radialGradient id="gf" gradientUnits="userSpaceOnUse" cx="{f(cx)}" cy="150" r="470" '
             f'gradientTransform="translate({f(cx)} 150) scale(1 .6) translate({f(-cx)} -150)">'
             f'<stop offset="0" stop-color="{p["grid"]}" stop-opacity="{f(p["gridA"])}"/>'
             f'<stop offset=".55" stop-color="{p["grid"]}" stop-opacity="{f(p["gridA"] * .5)}"/>'
             f'<stop offset="1" stop-color="{p["grid"]}" stop-opacity="0"/></radialGradient>')
    o.append(f'<radialGradient id="spot" gradientUnits="userSpaceOnUse" cx="{f(cx)}" cy="-40" r="460" '
             f'gradientTransform="translate({f(cx)} -40) scale(1 .62) translate({f(-cx)} 40)">'
             f'<stop offset="0" stop-color="{p["glow"]}" stop-opacity="{f(p["glowA"])}"/>'
             f'<stop offset=".45" stop-color="{p["glow"]}" stop-opacity="{f(p["glowA"] * .33)}"/>'
             f'<stop offset="1" stop-color="{p["glow"]}" stop-opacity="0"/></radialGradient>')
    o.append(f'<radialGradient id="spot2" gradientUnits="userSpaceOnUse" cx="{f(cx)}" cy="-6" r="250" '
             f'gradientTransform="translate({f(cx)} -6) scale(1 .5) translate({f(-cx)} 6)">'
             f'<stop offset="0" stop-color="{p["glow2"]}" stop-opacity="{f(p["glow2A"])}"/>'
             f'<stop offset="1" stop-color="{p["glow2"]}" stop-opacity="0"/></radialGradient>')
    o.append(f'<linearGradient id="rim" gradientUnits="userSpaceOnUse" x1="{f(x0)}" y1="0" x2="{f(x1)}" y2="0">'
             f'<stop offset=".18" stop-color="{p["rim"]}" stop-opacity="0"/><stop offset=".5" stop-color="{p["rim"]}" stop-opacity="{f(p["rimA"])}"/>'
             f'<stop offset=".82" stop-color="{p["rim"]}" stop-opacity="0"/></linearGradient>')
    # the headline's top-to-bottom gradient, one per line
    k = name_s.size / 92
    for i, (_, y) in enumerate(L['name']):
        o.append(f'<linearGradient id="nm{i}" gradientUnits="userSpaceOnUse" x1="0" y1="{f(y - 72 * k)}" x2="0" y2="{f(y + 8 * k)}">'
                 f'<stop offset="0" stop-color="{p["nameTop"]}"/><stop offset=".45" stop-color="{p["nameMid"]}"/>'
                 f'<stop offset="1" stop-color="{p["nameBot"]}"/></linearGradient>')
    pk = L['pname_s'].size / 150
    o.append(f'<linearGradient id="nmm" gradientUnits="userSpaceOnUse" x1="0" y1="{f(L["pname"][0][1] - 92 * pk)}" '
             f'x2="0" y2="{f(L["pname"][-1][1] + 24 * pk)}">'
             f'<stop offset="0" stop-color="{p["nameTop"]}"/><stop offset=".5" stop-color="{p["nameMid"]}"/>'
             f'<stop offset="1" stop-color="{p["nameBot"]}"/></linearGradient>')
    o.append(f'<linearGradient id="sep" gradientUnits="userSpaceOnUse" x1="{f(x0)}" y1="0" x2="{f(x1)}" y2="0">'
             f'<stop offset="0" stop-color="{p["line"]}" stop-opacity="0"/><stop offset=".5" stop-color="{p["line"]}" stop-opacity="{f(p["lineA"] * 1.5)}"/>'
             f'<stop offset="1" stop-color="{p["line"]}" stop-opacity="0"/></linearGradient>')
    # moving lights (all centred on 0,0 and carried along the edge by the .hd keyframes)
    o.append(f'<radialGradient id="pool"><stop offset="0" stop-color="{p["pool"]}" stop-opacity="{f(p["poolA"])}"/>'
             f'<stop offset=".4" stop-color="{p["pool"]}" stop-opacity="{f(p["poolA"] * .45)}"/>'
             f'<stop offset="1" stop-color="{p["pool"]}" stop-opacity="0"/></radialGradient>')
    o.append(f'<radialGradient id="bloom"><stop offset="0" stop-color="{p["star"]}" stop-opacity=".9"/>'
             f'<stop offset=".3" stop-color="{p["bloom"]}" stop-opacity="{f(p["bloomA"] * .6)}"/>'
             f'<stop offset="1" stop-color="{p["bloom"]}" stop-opacity="0"/></radialGradient>')
    o.append(f'<radialGradient id="star"><stop offset="0" stop-color="{p["star"]}" stop-opacity=".95"/>'
             f'<stop offset=".18" stop-color="{p["star"]}" stop-opacity=".55"/>'
             f'<stop offset=".45" stop-color="{p["starHalo"]}" stop-opacity=".16"/>'
             f'<stop offset="1" stop-color="{p["starHalo"]}" stop-opacity="0"/></radialGradient>')
    o.append(f'<radialGradient id="ll"><stop offset="0" stop-color="{p["letter"]}" stop-opacity="{f(p["letterA"])}"/>'
             f'<stop offset=".5" stop-color="{p["letter"]}" stop-opacity="{f(p["letterA"] * .3)}"/>'
             f'<stop offset="1" stop-color="{p["letter"]}" stop-opacity="0"/></radialGradient>')
    o.append(f'<clipPath id="nc"><path d="{name_d}"/></clipPath>')
    o.append('<radialGradient id="litm"><stop offset="0" stop-color="#fff"/><stop offset=".5" stop-color="#fff" stop-opacity=".45"/>'
             '<stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>')
    o.append('<mask id="lm" maskUnits="userSpaceOnUse" x="-220" y="-220" width="440" height="440">'
             '<circle r="220" fill="url(#litm)"/></mask>')
    o.append('<filter id="soft" x="-5%" y="-10%" width="110%" height="120%"><feGaussianBlur stdDeviation="3.5"/></filter>')
    o.append('</defs>')

    # ---------------------------------------------------------------- grid geometry
    gx = [cx + 20 + 40 * k for k in range(-12, 12) if x0 < cx + 20 + 40 * k < x1]
    gy = [30 + 40 * k for k in range(0, 40) if y0 < 30 + 40 * k < y1]
    grid_d = ''.join(f'M{f(x)} {f(y0)}V{f(y1)}' for x in gx) + ''.join(f'M{f(x0)} {f(y)}H{f(x1)}' for y in gy)

    # ---------------------------------------------------------------- card surface
    o.append(f'<path d="{card_d}" fill="url(#bg)"/>')
    o.append('<g clip-path="url(#card)">')
    o.append(f'<path d="{grid_d}" stroke="url(#gf)" stroke-width="1"/>')
    # lit grid: a group carried with the head, masked by a soft disc, whose content is carried back the other way
    o.append(f'<g class="mv"><g class="hd" mask="url(#lm)"><g class="hi">'
             f'<path d="{grid_d}" stroke="{p["lit"]}" stroke-opacity="{f(p["litA"])}" stroke-width="1"/></g></g></g>')
    # crosshairs: on the second grid row and on the last row that keeps clear of the band (or the card's foot)
    gx0, gx1 = gx[2], gx[-3]
    low = [g for g in gy if g <= (band_y if band_y else y1) - 56 and g > gy[1] + 80]
    for cyh in [gy[1]] + low[-1:]:
        for cxh in (gx0, gx1):
            o.append(f'<path d="M{f(cxh - 6)} {f(cyh)}h12M{f(cxh)} {f(cyh - 6)}v12" stroke="{p["cross"]}" '
                     f'stroke-opacity="{f(p["crossA"])}" stroke-width="1"/>')
    if band_y:
        o.append(f'<rect class="d" y="{f(band_y)}" width="{HW}" height="{f(HH - band_y)}" fill="{p["band"]}" fill-opacity="{f(p["bandA"])}"/>')
    o.append(f'<rect width="{HW}" height="{HH}" fill="url(#spot)"/><rect width="{HW}" height="{HH}" fill="url(#spot2)"/>')
    o.append('<g class="mv"><circle class="hd" r="260" fill="url(#pool)"/></g>')
    o.append('</g>')
    o.append(f'<path d="{card_d}" stroke="{p["line"]}" stroke-opacity="{f(p["lineA"])}" stroke-width="1"/>')
    if p['rimA']:
        o.append(f'<path d="M{f(x0 + HR)} {f(y0)}H{f(x1 - HR)}" stroke="url(#rim)" stroke-width="1"/>')
    if band_y:
        o.append(f'<path class="d" d="M{f(x0)} {f(band_y)}H{f(x1)}" stroke="url(#sep)" stroke-width="1"/>')

    # ---------------------------------------------------------------- the beam
    # Stacked dashes that all end at the head; each is shorter, whiter and a little thicker than the one below,
    # with opacities solved so the stack fades smoothly from head to tail.
    def stack(n, L_, alpha_fn, color_fn, width_fn):
        lengths = [L_ * (k + 1) / n for k in range(n)]
        want = [alpha_fn((k + 0.5) / n) for k in range(n)]
        trans = [1 - a for a in want] + [1.0]
        items = []
        for k in range(n):
            u = lengths[k] / L_
            items.append((lengths[k], color_fn(u), width_fn(u), 1 - trans[k] / trans[k + 1]))
        items.reverse()
        return items

    def layer(items, cls='bm', extra=''):
        g = [f'<g class="{cls}" fill="none" {extra}>']
        for length, col, width, alpha in items:
            g.append(f'<path d="{card_d}" stroke="{col}" stroke-opacity="{f(min(1, alpha))}" stroke-width="{f(width)}" '
                     f'stroke-dasharray="0 {f(per - length)} {f(length)} 0"/>')
        g.append('</g>')
        return ''.join(g)

    beam = stack(40, 520, lambda v: 0.98 * (1 - v) ** 1.3, lambda u: ramp(p['beam'], (1 - u) ** 2.4),
                 lambda u: 1.35 + 1.5 * (1 - u) ** 8)
    after = stack(9, min(1400, per * 0.6), lambda v: p['afterA'] * (1 - v) ** 1.6, lambda u: p['after'], lambda u: 1.3)
    glow = [(l, c, 8, min(1, a * 3)) for l, c, w, a in beam[::4]]
    o.append(f'<g class="mv">{layer(after)}</g>')
    glow_svg = layer(glow, extra='filter="url(#soft)"')
    o.append(f'<g class="mv">{glow_svg}</g>')
    o.append(f'<g class="mv core">{layer(beam)}</g>')
    o.append(f'<g class="mv" clip-path="url(#card)"><circle class="hd" r="{p["starR"]}" fill="url(#star)"/></g>')
    o.append(f'<g class="mv"><g class="hd"><circle r="12" fill="url(#bloom)"/><circle r="1.9" fill="{p["star"]}"/></g></g>')
    # reduced motion: the beam rests on the top edge
    hx, hy = rr.point(260)
    o.append('<g class="still" stroke-dashoffset="-260">' + layer(after, cls='st') + glow_svg.replace('class="bm"', 'class="st"')
             + layer(beam, cls='st') + f'<circle cx="{f(hx)}" cy="{f(hy)}" r="12" fill="url(#bloom)"/>'
             f'<circle cx="{f(hx)}" cy="{f(hy)}" r="1.9" fill="{p["star"]}"/></g>')

    # ---------------------------------------------------------------- desktop content
    o.append('<g class="d">')
    fills = ''.join(f'<path d="{name_s.d(ln, cx, y, "middle")}" fill="url(#nm{i})"/>' for i, (ln, y) in enumerate(L['name']))
    o.append(f'<g class="r1">{fills}<g clip-path="url(#nc)" class="mv"><circle class="hd" r="300" fill="url(#ll)"/></g></g>')
    if L['sub']:
        o.append('<g class="r2">' + ''.join(line_paths(sub_s, words, cx, y, {'a': p['text'], 'b': p['muted']})
                                            for words, y in L['sub']) + '</g>')
    b = L['band']
    if b and b.get('rows'):
        o.append('<g class="r3">')
        o.append(''.join(f'<path d="{label_s.d(ln, cx, y, "middle")}" fill="{p["dim"]}"/>' for ln, y in zip(b['lines'], b['ys'])))
        kk = b['k']
        ms = mark_s.at(mark_s.size * kk)
        g2 = b['g2'] * kk
        mx, my = cx - b['total'] * kk / 2, b['y']
        for i, (m, w) in enumerate(zip(b['marks'], b['ws'])):
            if i:
                o.append(f'<circle cx="{f(mx - g2 / 2)}" cy="{f(my - 7.5 * kk)}" r="{f(1.7 * kk)}" fill="{p["mark"]}" fill-opacity=".7"/>')
            o.append(f'<path d="{ms.d(m, mx, my)}" fill="{p["mark"]}"/>')
            mx += w * kk + g2
        o.append('</g>')
    elif b:
        kk = b['k']
        ls, ms = label_s.at(label_s.size * kk), mark_s.at(mark_s.size * kk)
        lw, ws, g1, g2 = b['lw'] * kk, [w * kk for w in b['ws']], b['g1'] * kk, b['g2'] * kk
        lx = cx - b['total'] * kk / 2
        my = b['y']
        o.append('<g class="r3">')
        if b['label']:
            o.append(f'<path d="{ls.d(b["label"], lx, my - 4 * kk)}" fill="{p["dim"]}"/>')
        mx = lx + lw + g1
        for i, (m, w) in enumerate(zip(b['marks'], ws)):
            if i:
                o.append(f'<circle cx="{f(mx - g2 / 2)}" cy="{f(my - 7.5 * kk)}" r="{f(1.7 * kk)}" fill="{p["mark"]}" fill-opacity=".7"/>')
            o.append(f'<path d="{ms.d(m, mx, my)}" fill="{p["mark"]}"/>')
            mx += w + g2
        o.append('</g>')
    o.append('</g>')

    # ---------------------------------------------------------------- phone content (the image is ~0.35x there)
    o.append('<g class="m">')
    pn = L['pname_s']
    o.append(f'<path class="r1" d="{"".join(pn.d(ln, cx, y, "middle") for ln, y in L["pname"])}" fill="url(#nmm)"/>')
    if L['prole']:
        rs = L['prole_s']
        o.append(f'<path class="r2" d="{"".join(rs.d(ln, cx, y, "middle") for ln, y in L["prole"])}" fill="{p["text"]}"/>')
    o.append('</g>')

    o.append('</svg>')
    return ''.join(o)


def main():
    L = layout()
    for theme in ('dark', 'light'):
        NP.write(theme, hero(theme, L))
        for i, link in enumerate(CFG['links']):
            NP.write_link(i, theme, link_button(theme, link, primary=i == 0))
    print(f'{NAME}: {HW}x{L["HH"]}, name {L["name_s"].size:.1f}px on {len(L["name"])} line(s), '
          f'{len(L["sub"])} role line(s), phone name {L["pname_s"].size:.1f}px')


if __name__ == '__main__':
    main()
