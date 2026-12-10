#!/usr/bin/env python3
"""Glyphs · Lumen: the name as chiselled 3D letters drawn only with monospace characters.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs glyphs

The name (in capitals, one or two lines) is extruded from Anton's outlines and ray-marched in front of
a dotted wall while a warm light orbits it (lumen.py, engine.py). Every frame is turned into
JetBrains Mono glyphs (each cell takes the glyph whose shape best fits the shading under it) and
coloured in bands by distance to the light. The banner is one SVG: 192 frames, each a <g> of <text>
layers plus a tiny WebP light map that dims the wall's dots, shown one at a time by a single step-end
CSS animation, then the role and "before" lines in the same monospace voice; each link becomes a
"[ label ]" button in that voice too (link_svg). Needs numpy, scipy, Pillow, fontTools and uharfbuzz;
about a minute on 16 cores.
"""
import base64
import hashlib
import io
import json
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine as E
import lumen as S
import nameplate as NP
from nptext import measure, missing, rich_lines, text_path
from svgfont import font_face

NB = '\u00a0'
VERSION = 1  # bump when the scene changes, so cached frames are rendered again
MAX_BYTES = 2_950_000

THEMES = {
    'dark': dict(
        bg='#0d1117', bg_rgb=(13, 17, 23),
        # far from the light -> near it: indigo, violet, orchid, rose, coral, apricot, cream
        ramp=['#6a6cf0', '#9070f2', '#bb73dc', '#ea7ea8', '#ff9886', '#ffbd8e', '#ffe6c8'],
        dots='#ffd7b0',
        halo=[(0, '#ffb27a', 0.24), (0.35, '#ff8a7a', 0.10), (0.7, '#9a74ee', 0.035), (1, '#5a5fd8', 0)], halo_r=600,
        vignette=[(0, 0.0), (0.4, 0.03), (0.75, 0.14), (1, 0.24)], vig_r=1500,
        star=('#fffaf0', '#ffc38a'),
        ink='#e8e4f2', dim='#8f8cab', accent='#ffab80', bracket='#9070f2',
    ),
    'light': dict(
        bg='#ffffff', bg_rgb=(255, 255, 255),
        ramp=['#3a3794', '#5236ad', '#7a34b2', '#a8329c', '#d03c74', '#ec5a3a', '#ff8a10'],
        dots='#7d72c4',
        halo=[(0, '#ffb070', 0.22), (0.4, '#ffa08a', 0.08), (1, '#ffffff', 0)], halo_r=600,
        vignette=[(0, 0.0), (1, 0.0)], vig_r=1500,
        star=('#ff7a00', '#ffb060'),
        ink='#1d1b3f', dim='#6a6790', accent='#e2453f', bracket='#7531ab',
    ),
}

CFG = NP.config()
NAME = CFG['name']
MONO_WGHT = 500
FONTS = {False: S.MONO, True: S.MONO}
VARS = {False: {'wght': MONO_WGHT}, True: {'wght': MONO_WGHT}}

# The caption under the name, in hero units (2 units = 1 CSS px on the 846 px desktop column), set as
# <text> in an embedded JetBrains Mono 500 like the original caption image (characters the font lacks fall
# back to a system font). Desktop: 17 px lines 28 px apart, ending right under the last line, so the link
# buttons follow closely. Phone (358 px, 0.21x): the role alone, as large as fits in the desktop caption's
# height (a phone never makes the desktop banner taller), its last line where the desktop's last line is.
TEXT_W = 1600
CAP = 0.73  # JetBrains Mono's cap height, em
DESK = dict(size=34, lead=56, top=96, bottom=18)
PHONE_SIZES = (71.5, 64, 57, 52)
PHONE = dict(lead=1.3, top=20, bottom=18)  # top: the least room between the art and the capitals


def frame_cells(lay, lum, cls, hi, mt, theme, lp):
    """Glyphs and colour bands of the letters, and the wall's light map (per cell, 0..1)."""
    rows, cols = lay.rows, lay.cols
    obj = cls > 0
    if theme == 'dark':
        v = 0.13 + 0.87 * np.clip(lum / 1.55, 0, 1) ** 0.85
    else:
        v = 0.30 + 0.70 * np.clip(lum / 1.55, 0, 1) ** 0.85
    v = np.where(obj, v, 0).astype(np.float32)
    R = E.cell_regions(v, rows, cols)
    occ = E.cell_regions(obj.astype(np.float32), rows, cols).mean((2, 3))
    idx = mt(R, occ)
    chars = np.array(S.CHARS, dtype=object)[idx]
    # colour: concentric bands around the light (coherent bands keep the layers small)
    r_, c_ = np.mgrid[0:rows, 0:cols]
    d = np.hypot((c_ + 0.5) * lay.cw - lp[0], (r_ + 0.5) * lay.rh - lp[1])
    K = len(THEMES[theme]['ramp'])
    near = np.clip(1 - d / 1450, 0, 1) ** 1.5
    cbin = np.clip(np.floor(near * K), 0, K - 1).astype(int)
    # the wall's light, sampled at cell centres; letter cells are fully covered
    wl = E.cell_regions(np.where(cls == 0, lum, 0), rows, cols).mean((2, 3)) / np.maximum(1 - occ, 1e-3)
    wall = np.clip((wl - 0.18) / 1.2, 0, 1) ** 0.9
    wall = np.where(occ > 0.02, -1.0, wall)
    return chars, cbin, wall


def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


GAP = 24   # a new tspan costs about as much as 24 spaces


def layer_tspans(lay, chars, mask):
    """Runs of one colour layer, row by row; short gaps stay as spaces, y only once per row."""
    out = []
    for j in range(chars.shape[0]):
        cs = np.nonzero(mask[j] & (chars[j] != ' '))[0]
        if cs.size == 0:
            continue
        y = round(j * lay.rh + 0.96 * lay.fs)
        segs = []
        s0 = prev = cs[0]
        for c in cs[1:]:
            if c - prev > GAP:
                segs.append((s0, prev))
                s0 = c
            prev = c
        segs.append((s0, prev))
        for n, (a, b) in enumerate(segs):
            txt = ''.join(chars[j, k] if mask[j, k] else ' ' for k in range(a, b + 1))
            ya = f' y="{y}"' if n == 0 else ''
            out.append(f'<tspan x="{round(a * lay.cw)}"{ya}>{esc(txt)}</tspan>')
    return ''.join(out)


def wall_dots(lay):
    """A fixed lattice of dots over the whole wall; per-frame light maps decide how much of it shows."""
    rows, cols = lay.rows, lay.cols
    rng = np.random.default_rng(11)
    h = rng.random((rows, cols))
    r_, c_ = np.mgrid[0:rows, 0:cols]
    lattice = (c_ + (r_ % 2)) % 2 == 0
    g = np.where(h < 0.06, '+', np.where(h < 0.2, ':', '·'))
    return np.where(lattice, g, ' ').astype(object)


def light_map_webp(wall, theme):
    """Per-cell cover over the dots, in the page colour: opaque where unlit or under a letter."""
    P = THEMES[theme]
    if theme == 'dark':
        a = np.where(wall < 0, 1.0, 1 - wall)
    else:
        a = np.where(wall < 0, 1.0, 0.35 + 0.65 * np.clip(wall * 1.3, 0, 1))
    A = (np.clip(a, 0, 1) * 255).astype(np.uint8)
    rgb = np.empty(A.shape + (3,), np.uint8)
    rgb[:] = P['bg_rgb']
    im = Image.fromarray(np.dstack([rgb, A]))
    buf = io.BytesIO()
    im.save(buf, 'WEBP', quality=80, alpha_quality=70, method=6)
    return base64.b64encode(buf.getvalue()).decode()


# ---- the caption: role and "before" ------------------------------------------------------------

def text_lines(text, size):
    return rich_lines(NP.spans(text), FONTS, size, TEXT_W, VARS) if text else []


def balanced(text, size, n):
    """Wrap into exactly n lines of the most even width (a phone caption reads better balanced)."""
    runs = NP.spans(text)
    lo, hi = 0.0, TEXT_W
    best = text_lines(text, size)
    for _ in range(18):
        mid = (lo + hi) / 2
        ls = rich_lines(runs, FONTS, size, mid, VARS)
        if len(ls) <= n and max(w for _, w in ls) <= TEXT_W:
            best, hi = ls, mid
        else:
            lo = mid
    return best


def caption_block(theme, desk):
    """Centred lines of text from y = 0 (the bottom of the art). Returns (svg, height)."""
    P = THEMES[theme]
    fills = {False: None, True: P['accent']}
    out = []
    if desk:
        size, lead, y = DESK['size'], DESK['lead'], DESK['top']
        groups = [(text_lines(CFG['role'], size), P['ink']), (text_lines(CFG['before'], size), P['dim'])]
        bottom = DESK['bottom']
    else:
        # the role alone (or the "before" line if there is no role), balanced, as large as fits
        text = CFG['role'] or CFG['before']
        if not text:
            return '', 0
        colour = P['ink'] if CFG['role'] else P['dim']
        lines = None
        desk_h = caption_block(theme, True)[1]
        for size in PHONE_SIZES:
            n = len(text_lines(text, size))
            lines = balanced(text, size, n)
            first = desk_h - PHONE['bottom'] - size * PHONE['lead'] * (len(lines) - 1)
            if first - CAP * size >= PHONE['top']:
                break
        else:
            first = PHONE['top'] + CAP * size
        lead, y = size * PHONE['lead'], first
        groups = [(lines, colour)]
        bottom = PHONE['bottom']
    last = None
    for lines, colour in groups:
        for runs, w in lines:
            spans = ''.join(f'<tspan fill="{fills[e]}">{esc(t)}</tspan>' if fills[e] else esc(t) for t, e in runs)
            out.append(f'<text class="m" x="{S.WIDTH / 2:g}" y="{y:.1f}" font-size="{size:g}" fill="{colour}">{spans}</text>')
            last = y
            y += lead
    if last is None:
        return '', 0
    return ''.join(out), last + bottom


# ---- link buttons: "[ label ]" in the caption's monospace voice -------------------------------

LINK_MAX = 300  # widest a link button may be (px)
LINK_H = 24
LINK_NAMES = {'github': 'GitHub', 'linkedin': 'LinkedIn', 'x': 'X', 'email': 'Email'}


def drawable(link, font):
    """The link's label as the font can draw it: accents it lacks folded away (é -> e), other characters it has
    no glyph for left out. If nothing is left (say, a label in Japanese), the link's kind or its host."""
    def keep(s):
        s = ''.join(NP.fold(c) if missing(font, c) else c for c in ' '.join(s.split()))
        return ' '.join(''.join(c for c in s if not missing(font, c)).split())

    host = link['url'].split('://', 1)[-1].split('/', 1)[0].split('@')[-1]
    host = host[4:] if host.startswith('www.') else host
    return keep(link['label']) or LINK_NAMES.get(link.get('kind')) or keep(host) or 'Link'


def link_svg(theme, link):
    """A link as in the original README: "[ label ]", the label in JetBrains Mono 700 between brackets in 500,
    15 px on a 24 px tall button (outlined, so no font is needed). A long label drops to 13.5 px, then ends
    in "…", so the button stays within LINK_MAX."""
    P = THEMES[theme]
    bold, reg = {'wght': 700}, {'wght': MONO_WGHT}

    def width(t, s):
        return round(measure(S.MONO, t, s, 0, bold) + 4 * 0.6 * s + 3)

    text, size = drawable(link, S.MONO), 15.0
    if width(text, size) > LINK_MAX:
        size = 13.5
    if width(text, size) > LINK_MAX:
        cut = text
        while cut and width(cut.rstrip() + '…', size) > LINK_MAX:
            cut = cut[:-1]
        text = cut.rstrip() + '…'
    cw = 0.6 * size
    d, w, _, _ = text_path(S.MONO, text, size, 0, bold)
    lb = text_path(S.MONO, '[', size, 0, reg)[0]
    rb = text_path(S.MONO, ']', size, 0, reg)[0]
    W_ = width(text, size)
    base = LINK_H / 2 + size * 0.36
    x = 1.5 + 2 * cw
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W_} {LINK_H}" width="{W_}" height="{LINK_H}" '
            f'role="img" aria-label="{NP.esc(link["label"])}"><g fill="{P["bracket"]}">'
            f'<path transform="translate(1.5 {base:.2f})" d="{lb}"/>'
            f'<path transform="translate({x + w + cw:.2f} {base:.2f})" d="{rb}"/></g>'
            f'<path transform="translate({x:.2f} {base:.2f})" d="{d}" fill="{P["ink"]}"/></svg>')


def build(theme, lay, data, mt, still, step=1):
    """The banner for one theme, with every `step`-th frame (1: all 192)."""
    P = THEMES[theme]
    nf = data['lum'].shape[0]
    fr_ids = data['frames']
    dur = S.SECONDS
    K = len(P['ramp'])
    gw, gh = round(lay.cols * lay.cw), round(lay.rows * lay.rh)
    frames, nbytes_img = [], 0
    for i in range(0, nf, step):
        lp = lay.light_pos(fr_ids[i] / S.NF)
        chars, cbin, wall = frame_cells(lay, data['lum'][i], data['cls'][i], data['hi'][i], mt, theme, lp)
        b64 = light_map_webp(wall, theme)
        nbytes_img += len(b64)
        layers = [f'<image width="{gw}" height="{gh}" preserveAspectRatio="none" href="data:image/webp;base64,{b64}"/>']
        for b in range(K):
            t = layer_tspans(lay, chars, cbin == b)
            if t:
                layers.append(f'<text class="c{b}">{t}</text>')
        cls = 'f s' if i == still else 'f'
        frames.append(f'<g class="{cls}" style="animation-delay:{fr_ids[i] * dur / S.NF:.3f}s">{"".join(layers)}</g>')
    pct = 100 * step / S.NF
    # a soft halo and a spotlight falloff travel with the light (CSS transform keyframes)
    kf, kf2 = [], []
    for q in range(97):
        lp = lay.light_pos(q / 96)
        kf.append(f'{q * 100 / 96:.3f}%{{transform:translate({lp[0]:.0f}px,{lp[1]:.0f}px)}}')
        sp = lay.project(lp)
        kf2.append(f'{q * 100 / 96:.3f}%{{transform:translate({sp[0]:.0f}px,{sp[1]:.0f}px)}}')
    hstops = ''.join(f'<stop offset="{o}" stop-color="{c}" stop-opacity="{a}"/>' for o, c, a in P['halo'])
    vstops = ''.join(f'<stop offset="{o}" stop-color="{P["bg"]}" stop-opacity="{a}"/>' for o, a in P['vignette'])
    defs = (f'<radialGradient id="H">{hstops}</radialGradient>'
            f'<radialGradient id="V" gradientUnits="userSpaceOnUse" cx="0" cy="0" r="{P["vig_r"]}">{vstops}</radialGradient>')
    # the glow fades out before the image's edges, so the banner never shows a hard rectangle
    mh = S.GRID_Y0 * 2 + lay.rows * lay.rh
    defs += ('<radialGradient id="M" cx="0.5" cy="0.5" r="0.5"><stop offset="0.72" stop-color="#fff"/>'
             '<stop offset="1" stop-color="#000"/></radialGradient>'
             f'<mask id="E" maskUnits="userSpaceOnUse" x="{-S.GRID_X0:g}" y="{-S.GRID_Y0:g}" width="{S.WIDTH}" height="{mh:g}">'
             f'<rect x="{-S.GRID_X0:g}" y="{-S.GRID_Y0:g}" width="{S.WIDTH}" height="{mh:g}" fill="url(#M)"/></mask>')
    halo = f'<g mask="url(#E)"><circle class="o" r="{P["halo_r"]}" fill="url(#H)"/></g>'
    c0, c1 = P['star']
    defs += (f'<radialGradient id="S"><stop offset="0" stop-color="{c0}"/><stop offset="0.18" stop-color="{c0}" stop-opacity="0.9"/>'
             f'<stop offset="0.45" stop-color="{c1}" stop-opacity="0.35"/><stop offset="1" stop-color="{c1}" stop-opacity="0"/></radialGradient>')
    star = (f'<g class="p"><circle r="34" fill="url(#S)"/>'
            f'<path d="M0-30L3.5-3.5 30 0 3.5 3.5 0 30-3.5 3.5-30 0-3.5-3.5Z" fill="{c0}" opacity="0.85"/></g>')
    art_h = int(S.GRID_Y0 + lay.rows * lay.rh + 10)
    # the light's star and the vignette stay on the art, as when it was an image of its own, never on the caption
    defs += (f'<clipPath id="A"><rect x="{-S.GRID_X0:g}" y="{-S.GRID_Y0:g}" width="{S.WIDTH}" height="{art_h}"/></clipPath>')
    vig = (f'<rect class="o" x="-2400" y="-1600" width="4800" height="3200" fill="url(#V)"/>'
           if any(a for _, a in P['vignette']) else '')
    dots = wall_dots(lay)
    dots_text = f'<text fill="{P["dots"]}">{layer_tspans(lay, dots, dots != " ")}</text>'
    glyph_text = ''.join(S.CHARS) + '·+:' + NB
    lp0 = lay.light_pos(fr_ids[still] / S.NF)
    desk, hd = caption_block(theme, True)
    phone, hp = caption_block(theme, False)
    cap_h = int(np.ceil(max(hd, hp)))
    height = art_h + cap_h
    cap_text = NP.plain(CFG['role'] + CFG['before'])
    css = (font_face('G', 560, glyph_text, S.MONO) +
           (font_face('M', MONO_WGHT, cap_text, S.MONO) if cap_text else '') +
           f'.a{{font-family:G;font-size:{lay.fs:.3f}px}}text{{white-space:pre}}.m{{font-family:M;text-anchor:middle}}' +
           ''.join(f'.c{b}{{fill:{c}}}' for b, c in enumerate(P['ramp'])) +
           f'.f{{opacity:0;animation:k {dur:g}s step-end infinite}}'
           f'@keyframes k{{0%{{opacity:1}}{pct:.4f}%{{opacity:0}}100%{{opacity:0}}}}'
           f'.o{{animation:o {dur:g}s linear infinite}}@keyframes o{{{"".join(kf)}}}'
           f'.p{{animation:p {dur:g}s linear infinite}}@keyframes p{{{"".join(kf2)}}}'
           '.ph{visibility:hidden}@media (max-width:520px){.dk{visibility:hidden}.ph{visibility:visible}}'
           f'@media (prefers-reduced-motion:reduce){{.f,.o,.p{{animation:none}}.s{{opacity:1}}.o{{transform:translate({lp0[0]:.0f}px,{lp0[1]:.0f}px)}}'
           f'.p{{transform:translate({lay.project(lp0)[0]:.0f}px,{lay.project(lp0)[1]:.0f}px)}}}}')
    label = NP.esc(f"{NAME}, in big chiselled 3D letters made only of text characters, lit by a circling light."
                   + (f" {NP.plain(CFG['role'])}" if CFG['role'] else ''))
    # When the phone's caption needs more height than the desktop's, the desktop's moves down by the difference,
    # so it still ends right above the link buttons.
    shift = f' transform="translate(0 {cap_h - hd:.1f})"' if cap_h - hd >= 1 else ''
    caption = (f'<g transform="translate(0 {art_h})"><g class="dk"{shift}>{desk}</g><g class="ph">{phone}</g></g>'
               if cap_h else '')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {S.WIDTH} {height}" width="{S.WIDTH}" height="{height}" '
           f'role="img" aria-label="{label}"><title>{label}</title>'
           f'<style>{css}</style><defs>{defs}</defs>'
           f'<rect width="100%" height="100%" fill="{P["bg"]}"/>'
           f'<g transform="translate({S.GRID_X0:g} {S.GRID_Y0:g})">{halo}<g class="a" xml:space="preserve">{dots_text}{"".join(frames)}</g><g clip-path="url(#A)">{vig}{star}</g></g>'
           f'{caption}</svg>')
    print(f'  {theme}: light maps {nbytes_img // 1024} KB, {len(svg.encode()) // 1024} KB in all, {S.WIDTH} x {height}')
    return svg


def samples(lines, lay):
    """Ray-marched frames for these lines, cached in NAMEPLATE_CACHE."""
    key = hashlib.sha256(json.dumps([VERSION, lines] + ([lay.g] if lay.g != 1 else [])).encode()).hexdigest()[:12]
    path = os.path.join(NP.cache_dir(), f'samples-{key}.npz')
    if os.path.exists(path):
        return dict(np.load(path))
    res = S.render_all(lines)
    data = dict(lum=np.stack([r[0] for r in res]), warm=np.stack([r[1] for r in res]),
                cls=np.stack([r[2] for r in res]), hi=np.stack([r[3] for r in res]),
                frames=np.arange(S.NF))
    np.savez_compressed(path, **data)
    return data


def main():
    lines = S.name_lines(NAME)
    lay = S.Layout(lines)
    print(f'{NAME}: {" / ".join(lines)}, cap {lay.cap:.0f}, {lay.cols} x {lay.rows} cells')
    data = samples(lines, lay)
    mt = E.Matcher(S.MONO, S.CHARS, S.RAMP, weight=560, line=S.LINE)
    for theme in ('dark', 'light'):
        svg = build(theme, lay, data, mt, still=0)
        # a very long name in a fine grid could pass GitHub's 3 MB: then keep every other frame (12 fps)
        step = 1
        while len(svg.encode()) > MAX_BYTES and step < 4:
            step += 1
            svg = build(theme, lay, data, mt, still=0, step=step)
        if step > 1:
            print(f'  {theme}: kept one frame in {step}, to stay under 3 MB')
        NP.write(theme, svg)
        for i, link in enumerate(CFG['links']):
            NP.write_link(i, theme, link_svg(theme, link))


if __name__ == '__main__':
    main()
