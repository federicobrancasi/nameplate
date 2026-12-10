#!/usr/bin/env python3
"""Ink Bloom: the name set once across the column, in front of drops of indigo ink blooming in still water.

    node bin/nameplate.mjs build --name "Ada Lovelace" --role "…" --designs ink-bloom

One SVG per theme. The ink is a real 2D fluid simulation (ink/sim.c, compiled with the system C compiler),
layered into a seamless 7.2 s loop and toned for the theme (ink/ink.py). Every frame is its own small WebP
<image>; one CSS animation with step-end shows each in turn, so the loop keeps time in Safari too. The name
(Manrope Light, as vector paths) runs exactly across the column on desktop and stacks on two lines on a phone,
with a soft halo of water around each letter. The role line sits under the water, as in the original README.
Needs numpy, scipy, Pillow, fontTools, uharfbuzz and a C compiler.
"""
import base64
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, 'ink'))
import ink  # noqa: E402
import nameplate as NP  # noqa: E402
from nptext import missing  # noqa: E402
from typeset import face, line, num  # noqa: E402
import links  # noqa: E402

FONT = 'Manrope[wght].ttf'
W = 846  # the README column on desktop
HERO_H = 340  # the water's height on every screen
INSET = 1
NAME_TRACK = -0.022
NAME_WORD = 0.85
NAME_DROP = 6  # the name sits a touch below the middle, so more ink blooms above it than under it
NAME_MAX = 1.2  # a short name grows at most this much bigger than the original's
NAME_MIN = 0.55  # below this (relative to the original) a long name takes two lines on desktop too
PHONE = 520  # at or below this image width: the phone layout
PHONE_W = 308  # the phone column the phone text is set for

THEMES = {
    'light': {'fg': '#1f2328', 'bg': '#ffffff', 'halo': .82, 'accent': '#3a3f9c', 'name': 340, 'text': 450},
    'dark': {'fg': '#f0f6fc', 'bg': '#0d1117', 'halo': .62, 'accent': '#9aa5ff', 'name': 300, 'text': 400},
}
REF = 'light'

SIZE = 16  # the role, as GitHub's body text
LEAD = 24
BASE = 17  # baseline inside a 24 px line
GAP = 16  # water to role: GitHub's paragraph gap in the original README
LIFT_MAX = 72  # on a phone the role may move this far up into the (fading) bottom of the water
HANG = {'A': 0.03, 'V': 0.03, 'W': 0.025, 'Y': 0.025, 'T': 0.02, 'v': 0.02, 'w': 0.02, 'y': 0.02}
FRAME_BUDGET_KB = 2000

CFG = NP.config()
# Manrope covers Latin, Greek and Cyrillic; anything else falls back to its plain Latin letters.
NAME = CFG['name'] if not missing(NP.font('Manrope', FONT), CFG['name']) else NP.fold(CFG['name'])


# ---------------------------------------------------------------- the name
def set_words(f, words, size, x=0.0, y=0.0):
    """Words on one line with display tracking and a narrower word space."""
    glyphs, ink_box, pen = [], None, x
    space = line(f, ' ', size)['advance'] * NAME_WORD + NAME_TRACK * size
    for word in words:
        l = line(f, word, size, x=pen, y=y, track=NAME_TRACK)
        glyphs += l['glyphs']
        i = l['ink']
        if i:
            ink_box = i if ink_box is None else (min(ink_box[0], i[0]), min(ink_box[1], i[1]), max(ink_box[2], i[2]), max(ink_box[3], i[3]))
        pen += l['advance'] + space
    return glyphs, ink_box


def fit(f, words, width):
    _, i = set_words(f, words, 100)
    return 100 * width / (i[2] - i[0])


def cap_top(f, words, size):
    """Top of the letters without accents (Ö centres like O), from the accent-free name."""
    return set_words(f, NP.fold(' '.join(words)).split(), size)[1][1]


def name_block(theme, lines, width, max_size, lead_k):
    """Lines of the name, left-aligned in a block `width` wide (the widest line fills it, up to max_size).
    Returns glyphs, the block box (x0, top, x1, last baseline) and the size."""
    t = THEMES[theme]
    f, ref = face(FONT, wght=t['name']), face(FONT, wght=THEMES[REF]['name'])
    k = min(1.0, max_size / min(fit(ref, ln.split(), width) for ln in lines))
    size_ref = min(fit(ref, ln.split(), width) for ln in lines) * k
    # each theme's weight is fitted on its own so its ink is exactly as wide as the light theme's
    size = min(fit(f, ln.split(), width) for ln in lines) * k
    widest = max(set_words(ref, ln.split(), size_ref)[1][2] - set_words(ref, ln.split(), size_ref)[1][0] for ln in lines)
    lead = size * lead_k
    glyphs = []
    for n, ln in enumerate(lines):
        _, i = set_words(f, ln.split(), size)
        g, _ = set_words(f, ln.split(), size, x=-i[0] + (width - widest) / 2, y=n * lead)
        glyphs += g
    # both themes share the light weight's cap line, so the name sits at the same height in each
    cap = -cap_top(ref, lines[0].split(), size_ref)
    return glyphs, (0.0, -cap, width, lead * (len(lines) - 1)), size


# The original's name sizes (desktop px, phone block units): other names are capped relative to them.
REF_DESK = 111.88
REF_PHONE = 103.22


def desktop_name(theme):
    """One line whose ink runs exactly across the column (as wide as the viewBox). A short name is capped and
    centred; a very long one takes two lines."""
    ref = face(FONT, wght=THEMES[REF]['name'])
    lines = [NAME]
    if fit(ref, NAME.split(), W - 2 * INSET) < NAME_MIN * REF_DESK and len(NAME.split()) > 1:
        lines = NP.split_two(NAME)
    glyphs, (x0, top, x1, last), size = name_block(theme, lines, W - 2 * INSET, NAME_MAX * REF_DESK, 0.98)
    h = last - top
    dy = (HERO_H - h) / 2 - top + NAME_DROP  # the cap box (both lines) is centred in the water, then dropped a little
    for g in glyphs:
        g['d'] = shift(g['d'], INSET, dy)
        b = g['bounds']
        if b:
            g['bounds'] = (b[0] + INSET, b[1] + dy, b[2] + INSET, b[3] + dy)
    return glyphs, size


def shift(d, dx, dy):
    """Move absolute path data (SVGPathPen output: M/L/H/V/Q/C/Z with absolute coordinates)."""
    out, cmd, k = [], 'M', 0
    for tok in re.findall(r'[MLHVQCZ]|-?[\d.]+(?:e-?\d+)?', d):
        if tok.isalpha():
            out.append(tok)
            cmd, k = tok, 0
            continue
        if cmd == 'H':
            v = float(tok) + dx
        elif cmd == 'V':
            v = float(tok) + dy
        else:
            v = float(tok) + (dx if k % 2 == 0 else dy)
        out.append(num(v) if out[-1].isalpha() else ' ' + num(v))
        k += 1
    return ''.join(out)


def phone_name(theme):
    """On a phone: the name on two lines (one for a single word), the wider one as wide as the column, as one
    block. A short name is capped and centred in the block."""
    lines = [ln for ln in NP.split_two(NAME) if ln]
    t = THEMES[theme]
    f, ref = face(FONT, wght=t['name'] + 20), face(FONT, wght=THEMES[REF]['name'] + 20)
    bw = 380  # the block's width in its own units; it is scaled to the column
    fits_ref = min(fit(ref, ln.split(), bw) for ln in lines)
    k = min(1.0, NAME_MAX * REF_PHONE / fits_ref)
    size = min(fit(f, ln.split(), bw) for ln in lines) * k
    lead = size * 0.98
    widest = max(set_words(f, ln.split(), size)[1][2] - set_words(f, ln.split(), size)[1][0] for ln in lines)
    glyphs = []
    for n, ln in enumerate(lines):
        _, i = set_words(f, ln.split(), size)
        g, _ = set_words(f, ln.split(), size, x=-i[0] + (bw - widest) / 2 * (k < 1), y=n * lead)
        glyphs += g
    cap = -cap_top(f, lines[0].split(), size)
    x1 = bw if k < 1 else widest
    return glyphs, (0.0, -cap, x1, lead * (len(lines) - 1)), size


def name_paths(glyphs, centre, cls, key):
    """One path per letter; each starts a little closer to the middle and settles outwards (as in 50)."""
    paths, keys, anim = [], [], []
    for g in glyphs:
        if not g['d']:
            continue
        b = g['bounds']
        off = (centre - (b[0] + b[2]) / 2) * 0.03
        n = len(paths)
        paths.append(f'<path class="g {cls}{n}" d="{g["d"]}"/>')
        keys.append(f'@keyframes {key}{n}{{from{{transform:translateX({num(off)}px)}}}}')
        anim.append(f'.{cls}{n}{{animation-name:{key}{n},fade}}')
    return paths, keys, anim


# ---------------------------------------------------------------- the role
def words_of(text):
    """'working on *AI in VS Code*.' -> words, each a list of (fragment, emphasised)."""
    out = [[]]
    for frag, emph in NP.spans(text):
        for i, part in enumerate(frag.split(' ')):
            if i > 0:
                out.append([])
            if part:
                out[-1].append((part, emph))
    return [w for w in out if w]


def runs_of(words):
    runs = []
    for n, w in enumerate(words):
        for m, (frag, emph) in enumerate(w):
            frag = (' ' if n and not m else '') + frag
            if runs and runs[-1][1] == emph:
                runs[-1] = (runs[-1][0] + frag, emph)
            else:
                runs.append((frag, emph))
    return runs


def advance(runs):
    f = face(FONT, wght=THEMES[REF]['text'])
    return sum(line(f, t, SIZE)['advance'] for t, _ in runs)


def wrap(text, width):
    lines, cur = [], []
    for w in words_of(text):
        if cur and advance(runs_of(cur + [w])) > width:
            lines.append(runs_of(cur))
            cur = [w]
        else:
            cur.append(w)
    return lines + ([runs_of(cur)] if cur else [])


def set_role(theme, lines):
    """The role in Manrope at 16 px, flush left; the emphasis takes the ink's indigo. In the dark theme the
    lighter weight is tracked out to the light theme's length, as in the original."""
    t = THEMES[theme]
    f, ref = face(FONT, wght=t['text']), face(FONT, wght=THEMES[REF]['text'])
    out = []
    for n, runs in enumerate(lines):
        y = n * LEAD + BASE
        first = line(ref, runs[0][0], SIZE)
        x = INSET - first['ink'][0] - HANG.get(runs[0][0][0], 0) * SIZE
        for text, emph in runs:
            r = line(ref, text, SIZE)
            track = 0.0
            if theme != REF and len(r['glyphs']) > 1:
                track = (r['advance'] - line(f, text, SIZE)['advance']) / (len(r['glyphs']) - 1) / SIZE
            l = line(f, text, SIZE, x=x, y=y, track=track)
            if l['d']:
                out.append(f'<path fill="{t["accent"] if emph else t["fg"]}" d="{l["d"]}"/>')
            x += r['advance']
    return ''.join(out)


# ---------------------------------------------------------------- the banner
def b64(data):
    return base64.b64encode(data).decode('ascii')


def build(theme, ink_frames, layout):
    t = THEMES[theme]
    desk_lines, phone_lines, total, lift = layout
    dg, size = desktop_name(theme)
    pg, (bx0, by0, bx1, by1), psize = phone_name(theme)
    dpaths, dkeys, danim = name_paths(dg, W / 2, 'n', 's')
    ppaths, pkeys, panim = name_paths(pg, (bx0 + bx1) / 2, 'p', 'q')
    pad = 0.09 * 380  # the phone block keeps a little air from the column's edges
    pvb = f'{num(bx0 - 1)} {num(by0 - pad * 3.4)} {num(bx1 - bx0 + 2)} {num(by1 - by0 + pad * 6.8)}'

    n = len(ink_frames['frames'])
    loop = n / ink_frames['fps']
    dt = loop / n
    geo = f'width="100%" height="{HERO_H}" preserveAspectRatio="xMidYMid slice"'
    frames = ''.join(
        f'<image class="f" style="animation-delay:{(k * dt - loop if k else 0):.3f}s" {geo} '
        f'href="data:image/webp;base64,{b64(data)}"/>' for k, data in enumerate(ink_frames['frames']))
    still = f'<image class="st" {geo} href="data:image/webp;base64,{b64(ink_frames["still"])}"/>'

    style = (
        '.g{fill:' + t['fg'] + '}'
        f'.f{{opacity:0;animation:v {loop:g}s step-end infinite}}'
        f'@keyframes v{{0%{{opacity:1}}{dt * 1.25 / loop * 100:.4f}%{{opacity:0}}}}'
        '.m,.st{visibility:hidden}'
        f'@media (max-width:{PHONE}px){{.d{{visibility:hidden}}.m{{visibility:visible}}}}'
        '.g{animation-duration:2.6s,1.1s;animation-timing-function:cubic-bezier(.22,.61,.36,1),ease-out;'
        'animation-fill-mode:both}'
        '@keyframes fade{from{opacity:0}}'
        + ''.join(dkeys) + ''.join(pkeys) + ''.join(danim) + ''.join(panim) +
        '@media (prefers-reduced-motion:reduce){.g,.f{animation:none}.st{visibility:visible}}'
    )
    halo = (f'<filter id="halo" x="-10%" y="-40%" width="120%" height="180%" color-interpolation-filters="sRGB">'
            f'<feMorphology in="SourceAlpha" operator="dilate" radius="2"/><feGaussianBlur stdDeviation="10" result="b"/>'
            f'<feFlood flood-color="{t["bg"]}" flood-opacity="{t["halo"]}"/><feComposite in2="b" operator="in" result="h"/>'
            f'<feMerge><feMergeNode in="h"/><feMergeNode in="SourceGraphic"/></feMerge></filter>')
    defs = halo
    body = still + frames
    role = ''
    if desk_lines:
        dh, ph = len(desk_lines) * LEAD, len(phone_lines) * LEAD
        # Desktop: the role is set for the 846 px column and shrinks with a narrower one.
        role += (f'<svg class="d" y="{HERO_H + GAP}" width="100%" height="{dh}" viewBox="0 0 {W} {dh}" '
                 f'preserveAspectRatio="xMinYMin meet">{set_role(theme, desk_lines)}</svg>')
        # Phone: set for a 308 px column (never enlarged); it moves up into the water's fading bottom.
        top = HERO_H - lift
        defs += (f'<linearGradient id="cv" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{t["bg"]}" stop-opacity="0"/>'
                 f'<stop offset="1" stop-color="{t["bg"]}"/></linearGradient>')
        if lift:
            body += (f'<g class="m"><rect y="{top - 40}" width="100%" height="40" fill="url(#cv)"/>'
                     f'<rect y="{top}" width="100%" height="{lift}" fill="{t["bg"]}"/></g>')
        role += (f'<svg class="m" y="{top + GAP}" width="100%" height="{ph}" viewBox="0 0 {PHONE_W} {ph}" '
                 f'preserveAspectRatio="xMinYMin meet">{set_role(theme, phone_lines)}</svg>')
    body += (
        f'<svg class="d" width="100%" height="{HERO_H}" viewBox="0 0 {W} {HERO_H}" preserveAspectRatio="xMidYMid meet">'
        f'<g filter="url(#halo)">{"".join(dpaths)}</g></svg>'
        f'<svg class="m" y="{-lift / 2:g}" width="100%" height="{HERO_H}" viewBox="{pvb}" preserveAspectRatio="xMidYMid meet">'
        f'<g filter="url(#halo)">{"".join(ppaths)}</g></svg>'
    ) + role
    label = NP.esc(CFG['name'] + (f'. {NP.plain(CFG["role"])}' if CFG['role'] else ''))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="{total}" role="img" aria-label="{label}">'
            f'<title>{label}</title><style>{style}</style><defs>{defs}</defs>{body}</svg>\n'), size, psize


def layout():
    """Role lines for desktop and phone, the banner's height, and how far the phone role moves up."""
    if not CFG['role']:
        return [], [], HERO_H, 0
    desk = wrap(CFG['role'], W - 2 * INSET)
    phone = wrap(CFG['role'], PHONE_W - 2 * INSET)
    dh, ph = len(desk) * LEAD, len(phone) * LEAD
    lift = max(0, min(ph - dh, LIFT_MAX))
    return desk, phone, HERO_H + GAP + max(dh, ph - lift), lift


def main():
    lay = layout()
    frames = ink.make(NP.cache_dir(), FRAME_BUDGET_KB)
    for theme in ('dark', 'light'):
        svg, size, psize = build(theme, frames[theme], lay)
        NP.write(theme, svg)
        print(f'{theme}: name {size:.1f}px (phone {psize:.1f} units), {len(svg) / 1024:.0f} KB, {lay[2]} px tall')
    links.write_all(CFG['links'], lambda w: face(FONT, wght=w))


if __name__ == '__main__':
    main()
