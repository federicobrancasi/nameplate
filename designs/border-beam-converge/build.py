#!/usr/bin/env python3
"""Border Beam · Converge: two beams race up the sides of a dark card, collide at the top and light up the name.

    node bin/nameplate.mjs build --name "Ada Lovelace" --role "…" --designs border-beam-converge

One SVG per theme. A cyan beam and a violet beam leave the bottom centre of the card together, race up
opposite sides along the border and collide at the top centre. The collision flashes white, throws a streak
along the top edge and a cone of light down onto the name, which lights up and slowly cools back down. Then
the next pair launches. The role sits under the name (first clause bright, the rest muted) and the 'before'
line is a mono footnote. On a phone (below 520 px) the card swaps to a big name and the role's first clause.
Pure vector: text is shaped with HarfBuzz and drawn as paths.
Each link becomes a pill button under the card: the first a solid one with an arrow, the rest ghost pills
with an icon.
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nameplate as NP
from beamkit import (CAP, RRect, Style, before_parts, f, fit_name, line_paths, link_button, phone_layout, ramp,
                     role_words, svg_open, wrap_words)

CFG = NP.config()
NAME = CFG['name']

PAL = {
    'dark': dict(
        card='#040507', cardTop='#08090d', line='#ffffff', lineA=0.08, dots='#ffffff', dotsA=0.10, dotsLitA=0.42,
        text='#ededef', muted='#a1a1aa', dim='#5f5f69', dim2='#8b8b95',
        nameRest=('#e4e4e7', '#7f7f8a'), nameLit=('#ffffff', '#cdc7ff'),
        beamL=['#0c4a6e', '#0e7490', '#06b6d4', '#22d3ee', '#a5f3fc', '#ffffff'],
        beamR=['#2e1065', '#5b21b6', '#7c3aed', '#a78bfa', '#ddd6fe', '#ffffff'],
        glowL='#22d3ee', glowR='#a78bfa', flash='#ffffff', halo='#c7d2fe', cone='#a5b4fc', coneA=0.26, rayA=0.30,
        rest='#a5b4fc', restA=0.10, rimA=0.55, spark='#ffffff',
    ),
    'light': dict(
        card='#ffffff', cardTop='#ffffff', line='#000000', lineA=0.09, dots='#000000', dotsA=0.09, dotsLitA=0.26,
        text='#0a0a0b', muted='#52525b', dim='#a1a1aa', dim2='#71717a',
        nameRest=('#18181b', '#52525b'), nameLit=('#111827', '#4f46e5'),
        beamL=['#e0f2fe', '#7dd3fc', '#38bdf8', '#0ea5e9', '#0284c7', '#075985'],
        beamR=['#ede9fe', '#c4b5fd', '#a78bfa', '#8b5cf6', '#7c3aed', '#5b21b6'],
        glowL='#0ea5e9', glowR='#8b5cf6', flash='#4f46e5', halo='#818cf8', cone='#6366f1', coneA=0.10, rayA=0.12,
        rest='#6366f1', restA=0.05, rimA=0.6, spark='#4f46e5',
    ),
}

HW = 880
M = 10
HR = 24
T = 5.0          # seconds per cycle
T_MEET = 2.9     # the beams meet at the top centre
L_BEAM = 360     # beam length (units of the border)

NAME_S = Style(94, 620, -0.046)
SUB_S = Style(21, 400, -0.005)
FOOT_S = Style(10.5, 500, 0.14, mono=True)
NAME_M = Style(146, 640, -0.05)
SUB_M = Style(40, 430, -0.012)

NAME_W = 770      # widest the desktop headline may be
SUB_W = 720       # widest a role line may be
FOOT_W = 800      # widest the footnote may be


def layout():
    """Everything that depends on the config, in card units (the card's top edge is at y = M)."""
    L = {}
    cx = HW / 2
    # desktop: the headline's cap height starts where the original's did ("Federico Brancasi" at 94, baseline 228)
    lines, size = fit_name(NAME, NAME_S, NAME_W, 0.7)
    top = 228 - CAP * 94
    base = [top + CAP * size + i * size * 1.04 for i in range(len(lines))]
    L['name'] = list(zip(lines, base))
    L['name_s'] = NAME_S.at(size)
    y = base[-1]
    sub = wrap_words(SUB_S, role_words(CFG['role']), SUB_W) if CFG['role'] else []
    L['sub'] = []
    for i, words in enumerate(sub):
        y = base[-1] + 48 + 28 * i
        L['sub'].append((words, y))
    bottom = y + (0 if sub else 22)
    label, marks = before_parts(CFG['before'])
    L['foot'] = []
    if label or marks:
        L['foot'] = footnote(label.upper(), ' · '.join(marks).upper(), cx, bottom + 108)
        y1 = L['foot'][-1][1] + 46
    else:
        y1 = bottom + 104
    L['y1'] = y1 = math.ceil(y1)
    L['HH'] = y1 + M
    # phone: a big name and the role's first clause, a little below the card's centre (the light comes from the top)
    ph = phone_layout(NAME, CFG['role'], NAME_M, 130 / 146, SUB_M, 66, M, y1, 22.17)
    L['pname'] = list(zip(ph['lines'], ph['ys']))
    L['pname_s'] = NAME_M.at(ph['size'])
    L['prole'] = list(zip(ph['role_lines'], ph['role_ys']))
    L['prole_s'] = ph['role_style']
    return L


def footnote(left, right, cx, y):
    """The mono footnote: [(runs, y)] where runs are [(text, x, tone)]. One line ('BEFORE THAT, ML RESEARCH AT
    CERN · ETH ZÜRICH', the places a shade brighter), shrunk a little or wrapped when it is long."""
    st = FOOT_S
    wl = st.width(left + '  ') if right else st.width(left)
    wr = st.width(right)
    if wl + wr > FOOT_W and (wl + wr) * 0.8 <= FOOT_W:
        st = FOOT_S.at(FOOT_S.size * FOOT_W / (wl + wr))
        wl, wr = wl * st.size / FOOT_S.size, wr * st.size / FOOT_S.size
    if wl + wr <= FOOT_W:
        fx = cx - (wl + wr) / 2
        runs = [(left, fx, 'dim')] + ([(right, fx + wl, 'dim2')] if right else [])
        return [(runs, y, st)]
    words = [(w, 'dim') for w in left.split()] + [(w, 'dim2') for w in right.split()]
    return [(words, y + 18 * i, st) for i, words in enumerate(wrap_words(st, words, FOOT_W))]


def stack(n, L, beam, alpha_fn, width_fn):
    """Stacked dashes that all end at the head: each is shorter, brighter and a little thicker than the one below,
    with opacities solved so the stack fades smoothly from head to tail."""
    lengths = [L * (k + 1) / n for k in range(n)]
    want = [alpha_fn((k + 0.5) / n) for k in range(n)]
    trans = [1 - a for a in want] + [1.0]
    items = []
    for k in range(n):
        u = lengths[k] / L
        items.append((lengths[k], ramp(beam, (1 - u) ** 2.2), width_fn(u), 1 - trans[k] / trans[k + 1]))
    items.reverse()
    return items


def hero(theme, L):
    p = PAL[theme]
    HH = L['HH']
    x0, y0, x1, y1, r = M, M, HW - M, L['y1'], HR
    cx = HW / 2
    card_d = (f'M{f(cx)} {f(y0)}H{f(x1 - r)}A{r} {r} 0 0 1 {f(x1)} {f(y0 + r)}V{f(y1 - r)}A{r} {r} 0 0 1 {f(x1 - r)} {f(y1)}'
              f'H{f(x0 + r)}A{r} {r} 0 0 1 {f(x0)} {f(y1 - r)}V{f(y0 + r)}A{r} {r} 0 0 1 {f(x0 + r)} {f(y0)}Z')
    # two half-borders from the bottom centre to the top centre
    right_d = (f'M{f(cx)} {f(y1)}H{f(x1 - r)}A{r} {r} 0 0 0 {f(x1)} {f(y1 - r)}V{f(y0 + r)}'
               f'A{r} {r} 0 0 0 {f(x1 - r)} {f(y0)}H{f(cx)}')
    left_d = (f'M{f(cx)} {f(y1)}H{f(x0 + r)}A{r} {r} 0 0 1 {f(x0)} {f(y1 - r)}V{f(y0 + r)}'
              f'A{r} {r} 0 0 1 {f(x0 + r)} {f(y0)}H{f(cx)}')
    half = (x1 - x0 - 2 * r) + (y1 - y0 - 2 * r) + math.pi * r
    P = half + L_BEAM + 40  # dash pattern period: longer than the path, so only one beam shows

    # Head position over the cycle: accelerate into the meeting point, then keep going at the final speed so the
    # tail drains into the collision.
    def head(t):
        if t <= T_MEET:
            u = t / T_MEET
            return half * (0.35 * u + 0.65 * u ** 2.2)
        v = half * (0.35 + 0.65 * 2.2) / T_MEET
        return min(half + L_BEAM + 2, half + v * (t - T_MEET))

    v_end = half * (0.35 + 0.65 * 2.2) / T_MEET
    t_drain = T_MEET + (L_BEAM + 2) / v_end
    kf = ['@keyframes run{']
    steps = 48
    for i in range(steps + 1):
        t = t_drain * i / steps
        kf.append(f'{f(100 * t / T)}%{{stroke-dashoffset:{f(P - head(t))}}}')
    kf.append(f'100%{{stroke-dashoffset:{f(P - half - L_BEAM - 2)}}}}}')
    run_kf = ''.join(kf)

    def pct(t):
        return f(100 * t / T)

    # head stars: follow each beam's head along the border (RRect runs clockwise from the top centre; the bottom
    # centre is at per/2, the right beam runs backwards from there and the left one forwards)
    rr = RRect(x0, y0, x1, y1, r)
    for name, sign in (('hr', -1), ('hl', 1)):
        k = [f'@keyframes {name}{{']
        n = 40
        for i in range(n + 1):
            t = T_MEET * i / n
            x, y = rr.point(rr.per / 2 + sign * head(t))
            op = min(1, t / .12) if i < n else 0
            k.append(f'{pct(t)}%{{transform:translate({f(x)}px,{f(y)}px);opacity:{f(op)}}}')
        x, y = rr.point(0)
        k.append(f'{pct(T_MEET + .01)}%,100%{{transform:translate({f(x)}px,{f(y)}px);opacity:0}}}}')
        run_kf += ''.join(k)

    tm = T_MEET
    D = T - tm
    css = (
        '.m{visibility:hidden}'
        '@media (max-width:520px){.d{visibility:hidden}.m{visibility:visible}.core path{stroke-width:3.6px}}'
        f'.run{{animation:run {T}s linear infinite}}.hr{{animation:hr {T}s linear infinite}}.hl{{animation:hl {T}s linear infinite}}' + run_kf +
        # ignition spark at the bottom centre
        f'.spark{{animation:spark {T}s linear infinite;transform-origin:{f(cx)}px {f(y1)}px}}'
        f'@keyframes spark{{0%{{opacity:.9;transform:scale(1)}}{pct(.45)}%{{opacity:0;transform:scale(1.8)}}100%{{opacity:0}}}}'
        # collision flash, streak and rim
        f'.flash{{animation:flash {T}s linear infinite;transform-origin:{f(cx)}px {f(y0)}px}}'
        f'@keyframes flash{{0%,{pct(tm - .06)}%{{opacity:0;transform:scale(.4)}}{pct(tm + .04)}%{{opacity:1;transform:scale(1)}}'
        f'{pct(tm + .5)}%{{opacity:.55;transform:scale(1.15)}}{pct(tm + .85 * D)}%,100%{{opacity:0;transform:scale(1.3)}}}}'
        f'.streak{{animation:streak {T}s linear infinite;transform-origin:{f(cx)}px {f(y0)}px}}'
        f'@keyframes streak{{0%,{pct(tm - .04)}%{{opacity:0;transform:scaleX(.05)}}{pct(tm + .1)}%{{opacity:1;transform:scaleX(.7)}}'
        f'{pct(tm + .45 * D)}%{{opacity:.35;transform:scaleX(1.1)}}{pct(T - .05)}%,100%{{opacity:0;transform:scaleX(1.25)}}}}'
        # the cone and the lit name fade on into the next launch and are gone before the next collision
        f'.cone{{animation:cone {T}s linear infinite}}'
        f'@keyframes cone{{0%{{opacity:.22}}{pct(tm * .5)}%,{pct(tm - .02)}%{{opacity:0}}{pct(tm + .25)}%{{opacity:1}}'
        f'{pct(tm + .5 * D)}%{{opacity:.5}}100%{{opacity:.22}}}}'
        f'.lit{{animation:lit {T}s linear infinite}}'
        f'@keyframes lit{{0%{{opacity:.38}}{pct(tm * .6)}%,{pct(tm)}%{{opacity:0}}{pct(tm + .3)}%{{opacity:1}}'
        f'{pct(tm + .45 * D)}%{{opacity:.75}}100%{{opacity:.38}}}}'
        '.r1,.r2,.r3{animation:rise 1.2s cubic-bezier(.16,1,.3,1) both}.r2{animation-delay:.1s}.r3{animation-delay:.22s}'
        '@keyframes rise{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}'
        '.still{visibility:hidden}'
        '@media (prefers-reduced-motion:reduce){.run,.hr,.hl,.spark,.flash,.streak,.cone,.lit,.r1,.r2,.r3{animation:none}'
        '.mv{visibility:hidden}.still{visibility:visible}}'
    )
    title = NAME + '.' + (f' {NP.plain(CFG["role"])}' if CFG['role'] else '') + (f' {NP.plain(CFG["before"])}' if CFG['before'] else '')
    o = [svg_open(HW, HH, title, css)]

    name_s = L['name_s']
    sub_s = SUB_S
    name_m = L['pname_s']
    name_ds = [name_s.d(ln, cx, y, 'middle') for ln, y in L['name']]
    name_md = ''.join(name_m.d(ln, cx, y, 'middle') for ln, y in L['pname'])

    # ------------------------------------------------------------------ defs
    o.append('<defs>')
    o.append(f'<clipPath id="card"><path d="{card_d}"/></clipPath>')
    o.append(f'<linearGradient id="bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{p["cardTop"]}"/>'
             f'<stop offset="1" stop-color="{p["card"]}"/></linearGradient>')
    k = name_s.size / 94
    pk = name_m.size / 146
    grads = []
    for i, (_, y) in enumerate(L['name']):
        grads += [(p['nameRest'], y - 70 * k, y + 6 * k, f'nr{i}'), (p['nameLit'], y - 70 * k, y + 6 * k, f'nl{i}')]
    py0, py1 = L['pname'][0][1] - 106 * pk, L['pname'][-1][1] + 4 * pk
    grads += [(p['nameRest'], py0, py1, 'nrm'), (p['nameLit'], py0, py1, 'nlm')]
    for (top, bot), y_top, y_bot, gid in grads:
        o.append(f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="0" y1="{f(y_top)}" x2="0" y2="{f(y_bot)}">'
                 f'<stop offset="0" stop-color="{top}"/><stop offset=".4" stop-color="{top}"/>'
                 f'<stop offset="1" stop-color="{bot}"/></linearGradient>')
    o.append(f'<pattern id="dots" width="16" height="16" patternUnits="userSpaceOnUse" x="{f(cx - 8)}" y="2">'
             f'<circle cx="8" cy="8" r=".9" fill="{p["dots"]}"/></pattern>')
    # the resting glow from above (always there) and the cone thrown by the collision
    o.append(f'<radialGradient id="rest" gradientUnits="userSpaceOnUse" cx="{f(cx)}" cy="{f(y0)}" r="420" '
             f'gradientTransform="translate({f(cx)} {f(y0)}) scale(1 .55) translate({f(-cx)} {f(-y0)})">'
             f'<stop offset="0" stop-color="{p["rest"]}" stop-opacity="{f(p["restA"])}"/>'
             f'<stop offset="1" stop-color="{p["rest"]}" stop-opacity="0"/></radialGradient>')
    o.append(f'<radialGradient id="cone" gradientUnits="userSpaceOnUse" cx="{f(cx)}" cy="{f(y0)}" r="400" '
             f'gradientTransform="translate({f(cx)} {f(y0)}) scale(1 .78) translate({f(-cx)} {f(-y0)})">'
             f'<stop offset="0" stop-color="{p["cone"]}" stop-opacity="{f(p["coneA"])}"/>'
             f'<stop offset=".35" stop-color="{p["cone"]}" stop-opacity="{f(p["coneA"] * .45)}"/>'
             f'<stop offset="1" stop-color="{p["cone"]}" stop-opacity="0"/></radialGradient>')
    o.append('<radialGradient id="dm" gradientUnits="userSpaceOnUse" cx="0" cy="0" r="1"><stop offset="0" stop-color="#fff"/>'
             '<stop offset=".5" stop-color="#fff" stop-opacity=".35"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>')
    o.append(f'<mask id="dotsfade" maskUnits="userSpaceOnUse" x="0" y="0" width="{HW}" height="{HH}">'
             f'<rect width="{HW}" height="{HH}" fill="url(#dmf)"/></mask>')
    o.append(f'<radialGradient id="dmf" gradientUnits="userSpaceOnUse" cx="{f(cx)}" cy="{f(y0)}" r="430" '
             f'gradientTransform="translate({f(cx)} {f(y0)}) scale(1 .72) translate({f(-cx)} {f(-y0)})">'
             f'<stop offset="0" stop-color="#fff"/><stop offset=".45" stop-color="#fff" stop-opacity=".4"/>'
             f'<stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>')
    o.append(f'<radialGradient id="fl"><stop offset="0" stop-color="{p["flash"]}" stop-opacity="1"/>'
             f'<stop offset=".12" stop-color="{p["flash"]}" stop-opacity=".7"/>'
             f'<stop offset=".4" stop-color="{p["halo"]}" stop-opacity=".18"/>'
             f'<stop offset="1" stop-color="{p["halo"]}" stop-opacity="0"/></radialGradient>')
    o.append(f'<linearGradient id="rim" gradientUnits="userSpaceOnUse" x1="{f(x0)}" y1="0" x2="{f(x1)}" y2="0">'
             f'<stop offset="0" stop-color="{p["glowL"]}" stop-opacity="0"/>'
             f'<stop offset=".32" stop-color="{p["glowL"]}" stop-opacity=".5"/>'
             f'<stop offset=".5" stop-color="{p["flash"]}" stop-opacity="1"/>'
             f'<stop offset=".68" stop-color="{p["glowR"]}" stop-opacity=".5"/>'
             f'<stop offset="1" stop-color="{p["glowR"]}" stop-opacity="0"/></linearGradient>')
    o.append(f'<linearGradient id="restrim" gradientUnits="userSpaceOnUse" x1="{f(x0)}" y1="0" x2="{f(x1)}" y2="0">'
             f'<stop offset=".2" stop-color="{p["line"]}" stop-opacity="0"/>'
             f'<stop offset=".5" stop-color="{p["line"]}" stop-opacity="{f(p["lineA"] * 4)}"/>'
             f'<stop offset=".8" stop-color="{p["line"]}" stop-opacity="0"/></linearGradient>')
    o.append('<filter id="soft" x="-5%" y="-10%" width="110%" height="120%"><feGaussianBlur stdDeviation="3.5"/></filter>')
    for cls, halo in (('hl', p['glowL']), ('hr', p['glowR'])):
        o.append(f'<radialGradient id="st{cls}"><stop offset="0" stop-color="{p["spark"]}" stop-opacity=".95"/>'
                 f'<stop offset=".16" stop-color="{p["spark"]}" stop-opacity=".5"/>'
                 f'<stop offset=".42" stop-color="{halo}" stop-opacity=".22"/>'
                 f'<stop offset="1" stop-color="{halo}" stop-opacity="0"/></radialGradient>')
    o.append(f'<radialGradient id="core"><stop offset="0" stop-color="{p["spark"]}" stop-opacity=".9"/>'
             f'<stop offset=".35" stop-color="{p["halo"]}" stop-opacity=".4"/>'
             f'<stop offset="1" stop-color="{p["halo"]}" stop-opacity="0"/></radialGradient>')
    o.append(f'<radialGradient id="ray" gradientUnits="userSpaceOnUse" cx="{f(cx)}" cy="{f(y0)}" r="300" '
             f'gradientTransform="translate({f(cx)} {f(y0)}) scale(.55 1.15) translate({f(-cx)} {f(-y0)})">'
             f'<stop offset="0" stop-color="{p["flash"]}" stop-opacity="{f(p["rayA"])}"/>'
             f'<stop offset=".3" stop-color="{p["cone"]}" stop-opacity="{f(p["rayA"] * .4)}"/>'
             f'<stop offset="1" stop-color="{p["cone"]}" stop-opacity="0"/></radialGradient>')
    o.append('</defs>')

    # ------------------------------------------------------------------ card
    o.append(f'<path d="{card_d}" fill="url(#bg)"/>')
    o.append('<g clip-path="url(#card)">')
    o.append(f'<rect width="{HW}" height="{HH}" fill="url(#dots)" mask="url(#dotsfade)" opacity="{f(p["dotsA"] / .1 * .1)}"/>')
    o.append(f'<rect width="{HW}" height="{HH}" fill="url(#rest)"/>')
    o.append(f'<g><g class="cone"><rect width="{HW}" height="{HH}" fill="url(#cone)"/><rect width="{HW}" height="{HH}" fill="url(#ray)"/>'
             f'<rect width="{HW}" height="{HH}" fill="url(#dots)" mask="url(#dotsfade)" opacity="{f(p["dotsLitA"])}"/></g></g>')
    o.append('</g>')
    o.append(f'<path d="{card_d}" stroke="{p["line"]}" stroke-opacity="{f(p["lineA"])}"/>')
    o.append(f'<path d="M{f(x0 + r)} {f(y0)}H{f(x1 - r)}" stroke="url(#restrim)"/>')

    # ------------------------------------------------------------------ beams
    def beam_layer(d, items, cls='run', extra=''):
        g = [f'<g class="{cls}" fill="none" {extra}>']
        for length, col, width, alpha in items:
            g.append(f'<path d="{d}" stroke="{col}" stroke-opacity="{f(min(1, alpha))}" stroke-width="{f(width)}" '
                     f'stroke-dasharray="0 {f(P - length)} {f(length)} 0"/>')
        g.append('</g>')
        return ''.join(g)

    o.append('<g class="mv">')
    for d, pal, glow in [(left_d, p['beamL'], p['glowL']), (right_d, p['beamR'], p['glowR'])]:
        items = stack(32, L_BEAM, pal, lambda v: 0.98 * (1 - v) ** 1.2, lambda u: 1.4 + 1.5 * (1 - u) ** 8)
        glow_items = [(l, glow, 9, min(1, a * 2.6)) for l, c, w, a in items[::3]]
        o.append('<g clip-path="url(#card)">' + beam_layer(d, glow_items, extra='filter="url(#soft)"') + '</g>')
        o.append('<g class="core">' + beam_layer(d, items) + '</g>')
    for cls, halo in (('hl', p['glowL']), ('hr', p['glowR'])):
        o.append(f'<g clip-path="url(#card)"><circle class="{cls}" r="30" fill="url(#st{cls})"/></g>'
                 f'<g class="{cls}"><circle r="9" fill="url(#core)"/><circle r="2.1" fill="{p["spark"]}"/></g>')
    # ignition
    o.append(f'<g clip-path="url(#card)"><g class="spark"><circle cx="{f(cx)}" cy="{f(y1)}" r="26" fill="url(#fl)"/></g></g>')
    # collision
    o.append(f'<g class="streak"><path d="M{f(x0 + r)} {f(y0)}H{f(x1 - r)}" stroke="url(#rim)" stroke-width="1.6"/>'
             f'<ellipse cx="{f(cx)}" cy="{f(y0)}" rx="400" ry="8" fill="url(#fl)"/></g>')
    o.append(f'<g clip-path="url(#card)"><g class="flash"><circle cx="{f(cx)}" cy="{f(y0)}" r="120" fill="url(#fl)"/>'
             f'<ellipse cx="{f(cx)}" cy="{f(y0)}" rx="3" ry="40" fill="url(#fl)"/></g></g>')
    o.append(f'<g class="flash"><circle cx="{f(cx)}" cy="{f(y0)}" r="9.5" fill="url(#core)"/>'
             f'<circle cx="{f(cx)}" cy="{f(y0)}" r="3" fill="{p["spark"]}"/></g>')
    o.append('</g>')

    # reduced motion: the moment after the collision, held
    o.append(f'<g class="still"><path d="M{f(x0 + r)} {f(y0)}H{f(x1 - r)}" stroke="url(#rim)" stroke-width="1.4" opacity=".6"/></g>')

    # ------------------------------------------------------------------ desktop content
    o.append('<g class="d">')
    o.append('<g class="r1">' + ''.join(f'<path d="{d}" fill="url(#nr{i})"/><path class="lit" d="{d}" fill="url(#nl{i})"/>'
                                        for i, d in enumerate(name_ds)) + '</g>')
    if L['sub']:
        o.append('<g class="r2">' + ''.join(line_paths(sub_s, words, cx, y, {'a': p['text'], 'b': p['muted']})
                                            for words, y in L['sub']) + '</g>')
    if L['foot']:
        o.append('<g class="r3">')
        for runs, y, st in L['foot']:
            if runs and len(runs[0]) == 3:
                o.append(''.join(f'<path d="{st.d(text, x, y)}" fill="{p[tone]}"/>' for text, x, tone in runs))
            else:
                o.append(line_paths(st, runs, cx, y, {'dim': p['dim'], 'dim2': p['dim2']}))
        o.append('</g>')
    o.append('</g>')

    # ------------------------------------------------------------------ phone content
    o.append('<g class="m">')
    o.append(f'<g class="r1"><path d="{name_md}" fill="url(#nrm)"/><path class="lit" d="{name_md}" fill="url(#nlm)"/></g>')
    if L['prole']:
        rs = L['prole_s']
        o.append(f'<path class="r2" d="{"".join(rs.d(ln, cx, y, "middle") for ln, y in L["prole"])}" fill="{p["muted"]}"/>')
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
