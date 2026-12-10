#!/usr/bin/env python3
"""Typing…: your profile as a short chat thread.

    node bin/nameplate.mjs build --name "Ada Lovelace" --role "…" --designs typing

How it works on GitHub
- The banner (header + the whole conversation) is ONE SVG with width="100%" and no viewBox, so its user
  units are CSS pixels: the visitor's bubbles hug the right edge (x="100%") and yours the left, at real
  chat size, on an 846 px desktop column and on a 308 px phone column alike.
- Every message runs on one clock (T below), so they land in order. Every element rests in its final
  look, so screenshots show it all.
- The chat comes from the config: "Hi! I'm <first name> 👋", then the role and the "before" line as
  their own bubbles (each left out when empty). It ends with your reply "Right here, say hi anytime 😊";
  your links follow as quick-reply chips, one small SVG each (links/<i>-<theme>.svg), that pop in on the
  same clock (GitHub loads every README image at once).
- Text is drawn as glyph outlines (Inter, OFL) and emoji are Fluent Emoji (MIT): nothing loads late.
"""
import math
import os
import re

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

import nameplate as NP
import nptext

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = NP.cache_dir()
INTER = NP.font('Inter', 'Inter[opsz,wght].ttf')   # Inter, OFL (static instances cached in NAMEPLATE_CACHE)
EMOJI_DIR = os.path.join(HERE, 'emoji')

CFG = NP.config()


def drawable(text):
    """Inter covers most scripts; anything it can't draw is folded to ASCII rather than shown as boxes."""
    if not nptext.missing(INTER, text):
        return text
    return ''.join(NP.fold(c) if nptext.missing(INTER, c) else c for c in text)


NAME = drawable(CFG['name'])
FIRST = NP.first_name(NAME)

# ---------------------------------------------------------------- type

FACES = {
    'r': {'wght': 400, 'opsz': 17},   # bubble text
    'm': {'wght': 500, 'opsz': 14},   # small labels
    'd': {'wght': 650, 'opsz': 32},   # the name
}


class Face:
    def __init__(self, key):
        os.makedirs(FONT_DIR, exist_ok=True)
        path = os.path.join(FONT_DIR, f'inter-{key}.ttf')
        if not os.path.exists(path):
            f = TTFont(INTER)
            instancer.instantiateVariableFont(f, FACES[key], inplace=True)
            f.save(path + '.tmp')
            os.replace(path + '.tmp', path)
        self.key = key
        self.tt = TTFont(path)
        self.glyphs = self.tt.getGlyphSet()
        self.order = self.tt.getGlyphOrder()
        hbface = hb.Face(hb.Blob.from_file_path(path))
        self.font = hb.Font(hbface)
        self.upem = hbface.upem
        self.outlines = {}

    def shape(self, text):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.font, buf, {'kern': True, 'liga': True, 'calt': True})
        return [(self.order[i.codepoint], p.x_advance, p.x_offset, p.y_offset)
                for i, p in zip(buf.glyph_infos, buf.glyph_positions)]

    def width(self, text, size):
        return sum(a for _, a, _, _ in self.shape(text)) * size / self.upem

    def outline(self, name):
        if name not in self.outlines:
            pen = SVGPathPen(self.glyphs)
            self.glyphs[name].draw(pen)
            self.outlines[name] = pen.getCommands()
        return self.outlines[name]


FACE = {k: Face(k) for k in FACES}


def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def f2(v):
    return f'{v:.2f}'.rstrip('0').rstrip('.')

# ---------------------------------------------------------------- emoji (Fluent Emoji, MIT)

EMOJI_FILES = {
    '👋': 'waving_hand_color_default.svg',
    '😊': 'smiling_face_with_smiling_eyes_color.svg',
}

# ---------------------------------------------------------------- motion


def spring(t, zeta=0.58, w0=16.0):
    wd = w0 * math.sqrt(1 - zeta * zeta)
    return 1 - math.exp(-zeta * w0 * t) * (math.cos(wd * t) + zeta * w0 / wd * math.sin(wd * t))


def spring_keyframes(name, dur, s0, dy):
    rows = []
    n = 26
    for i in range(n + 1):
        t = dur * i / n
        p = 1.0 if i == n else spring(t)
        o = min(1.0, t / 0.09)
        rows.append(f"{f2(100 * i / n)}%{{opacity:{f2(o)};transform:translate(0,{f2(dy * (1 - p))}px) scale({s0 + (1 - s0) * p:.4f})}}")
    return f"@keyframes {name}{{{''.join(rows)}}}"


POP = 0.62
MOTION_CSS = ''.join([
    '@keyframes hide{from,to{opacity:0}}',
    spring_keyframes('pop', POP, 0.45, 12),
    spring_keyframes('popa', 0.8, 0.2, 0),
    '@keyframes fade{from{opacity:0}to{opacity:1}}',
    '@keyframes up{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}',
    '@keyframes dot{0%,60%,100%{transform:translateY(0);opacity:.45}25%{transform:translateY(-6px);opacity:1}}',
    '@keyframes wave{0%,100%{transform:rotate(0)}12%{transform:rotate(16deg)}26%{transform:rotate(-8deg)}'
    '40%{transform:rotate(14deg)}54%{transform:rotate(-4deg)}68%{transform:rotate(10deg)}82%{transform:rotate(0)}}',
    '@media (prefers-reduced-motion:reduce){*{animation:none!important}.typ{visibility:hidden}}',
])
DURS = {'pop': (POP, 'linear'), 'popa': (0.8, 'linear'),
        'fade': (0.45, 'ease-out'), 'up': (0.55, 'cubic-bezier(.2,.8,.2,1)')}

# One clock for the whole conversation, in seconds after the page loads.
T = {
    'avatar': 0.05, 'name': 0.20, 'status': 0.32, 'time': 0.42,
    'q1': 0.62,
    'a1_typing': 0.98, 'a1': [1.85, 2.22, 2.60],
    'q2': 3.75, 'read': 4.25,
    'a2_typing': 4.50, 'a2': [5.40],
    'tap': 5.95,
}

# ---------------------------------------------------------------- palette

THEMES = {
    'light': {
        'recv': '#e9e9eb', 'recvText': '#0b0b0d', 'fg': '#1f2328', 'sec': '#656d76', 'ter': '#8c959f',
        'dots': '#8e8e93', 'online': '#34c759', 'ring': '#ffffff', 'avatarShadow': .38,
        'avatarA': '#ffb36b', 'avatarB': '#ff5c8a', 'avatarC': '#8b5cf6',
    },
    'dark': {
        'recv': '#262a31', 'recvText': '#f2f4f7', 'fg': '#f0f6fc', 'sec': '#9198a1', 'ter': '#7d8590',
        'dots': '#9aa1ab', 'online': '#32d74b', 'ring': '#0d1117', 'avatarShadow': .30,
        'avatarA': '#ffad5c', 'avatarB': '#ff4f86', 'avatarC': '#8b5cf6',
    },
}

# The visitor's bubbles drift from blue to violet down the thread, like Messenger's gradient.
SENT = [('#2f8cff', '#1a74f2'), ('#4a74ff', '#4a5cf0'), ('#6a63ff', '#7b4ff0')]
SENT_TEXT = '#ffffff'

COL = 308         # GitHub's README column on a 390 px phone; no image is wider, so nothing shrinks
FONT_SIZE = 16.5
LINE = 21
PAD_X = 13
PAD_Y = 8
RADIUS = 18.5
GAP = 3           # between bubbles of one speaker
TURN = 8          # extra space when the speaker changes
READ = 35         # from the visitor's last bubble to your reply: room for 'Read 9:42' and the heart above the reply
SIDE = 8          # room for the bubble tails at the column edges
MAX_TEXT = COL - SIDE - 2 - 2 * PAD_X

# ---------------------------------------------------------------- SVG document


class Doc:
    def __init__(self, theme, title, width, height, viewbox=True):
        self.theme, self.title, self.c = theme, title, THEMES[theme]
        self.width, self.height, self.viewbox = width, height, viewbox
        self.defs, self.body, self.css = [], [], []
        self.glyph_ids = {}
        self.n = 0
        self.emoji_n = 0
        self.motion = False

    def uid(self, p='g'):
        self.n += 1
        return f'{p}{self.n}'

    def text(self, x, y, s, face, size, fill, anchor='start'):
        """A run of text as glyph outlines (one <use> per glyph, outlines shared in <defs>)."""
        F = FACE[face]
        glyphs = F.shape(s)
        total = sum(a for _, a, _, _ in glyphs)
        k = size / F.upem
        if anchor == 'middle':
            x -= total * k / 2
        elif anchor == 'end':
            x -= total * k
        uses, pen_x = [], 0
        for name, adv, xo, yo in glyphs:
            if F.outline(name):
                key = (face, name)
                if key not in self.glyph_ids:
                    gid = f'{face}{len(self.glyph_ids)}'
                    self.glyph_ids[key] = gid
                    self.defs.append(f'<path id="{gid}" d="{F.outline(name)}"/>')
                ux = pen_x + xo
                uy = f' y="{-yo}"' if yo else ''
                uses.append(f'<use href="#{self.glyph_ids[key]}" x="{ux}"{uy}/>')
            pen_x += adv
        return f'<g fill="{fill}" transform="translate({f2(x)} {f2(y)}) scale({k:.6f} {-k:.6f})">{"".join(uses)}</g>'

    def emoji(self, ch, x, y, size):
        src = open(os.path.join(EMOJI_DIR, EMOJI_FILES[ch]), encoding='utf8').read()
        inner = re.sub(r'^.*?<svg[^>]*>', '', src, flags=re.S)
        inner = re.sub(r'</svg>\s*$', '', inner.strip())
        self.emoji_n += 1
        pre = f'e{self.emoji_n}_'
        inner = re.sub(r'id="([^"]+)"', lambda m: f'id="{pre}{m.group(1)}"', inner)
        inner = re.sub(r'url\(#([^)]+)\)', lambda m: f'url(#{pre}{m.group(1)})', inner)
        inner = re.sub(r'>\s+<', '><', inner)
        return f'<svg x="{f2(x)}" y="{f2(y)}" width="{f2(size)}" height="{f2(size)}" viewBox="0 0 32 32" fill="none">{inner}</svg>'

    def render(self):
        css = (MOTION_CSS if self.motion else '') + ''.join(self.css)
        if self.viewbox:
            size = f'width="{self.width}" height="{self.height}" viewBox="0 0 {self.width} {self.height}"'
        else:
            size = f'width="100%" height="{self.height}"'
        return (f'<svg xmlns="http://www.w3.org/2000/svg" {size} role="img" aria-label="{esc(self.title)}">'
                f'<title>{esc(self.title)}</title><style>{css}</style><defs>{"".join(self.defs)}</defs>'
                f'{"".join(self.body)}</svg>')


def around(ox, oy, style, inner, cls=''):
    """Wrap `inner` so a CSS animation on it scales/rotates around (ox, oy)."""
    c = f' class="{cls}"' if cls else ''
    return (f'<g transform="translate({f2(ox)} {f2(oy)})"><g{c} style="{style}">'
            f'<g transform="translate({f2(-ox)} {f2(-oy)})">{inner}</g></g></g>')


def entrance(name, delay):
    """Hidden from the first frame until `delay`, then animate in and stay."""
    dur, timing = DURS[name]
    return f'animation:{name} {dur}s {timing} {delay:.2f}s both'


def animated(name, delay, ox, oy, inner, still=False):
    return inner if still else around(ox, oy, entrance(name, delay), inner)


# ---------------------------------------------------------------- bubbles


def tail(x, y, w, h, side):
    """iMessage-style tail at the bottom outer corner of a bubble."""
    X = (lambda d: x + d) if side == 'l' else (lambda d: x + w - d)
    b = y + h
    return (f'M{f2(X(0.5))} {f2(b - 20)}'
            f'C{f2(X(0.5))} {f2(b - 8)} {f2(X(-2))} {f2(b - 2.6)} {f2(X(-6.2))} {f2(b - 0.9)}'
            f'Q{f2(X(-7.4))} {f2(b - 0.2)} {f2(X(-6))} {f2(b + 0.1)}'
            f'C{f2(X(-0.5))} {f2(b + 0.9)} {f2(X(6))} {f2(b - 0.2)} {f2(X(11.5))} {f2(b - 3.6)}'
            f'L{f2(X(16))} {f2(b - 20)}Z')


def split_emoji(text):
    for e in EMOJI_FILES:
        if text.endswith(e):
            return text[: -len(e)].rstrip(), e
    return text, None


def wrap(text, maxw):
    lines, cur = [], ''
    for w in text.split(' '):
        trial = (cur + ' ' + w).strip()
        if cur and FACE['r'].width(trial, FONT_SIZE) > maxw:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    lines.append(cur)
    # no single word alone on the last line ("…writing the first / program."): bring one more word down
    if len(lines) > 1 and ' ' not in lines[-1] and lines[-2].count(' ') >= 2:
        head, word = lines[-2].rsplit(' ', 1)
        if FACE['r'].width(f'{word} {lines[-1]}', FONT_SIZE) <= maxw:
            lines[-2:] = [head, f'{word} {lines[-1]}']
    return lines


ESIZE = FONT_SIZE * 1.32


def measure(text):
    body, emo = split_emoji(text)
    lines = wrap(body, MAX_TEXT - (ESIZE + 5 if emo else 0))
    widths = [FACE['r'].width(l, FONT_SIZE) for l in lines]
    if emo:
        widths[-1] += 5 + ESIZE
    return lines, emo, max(widths) + 2 * PAD_X, len(lines) * LINE + 2 * PAD_Y


def bubble(doc, x, y, text, side, fill, text_fill, with_tail, wave_at=None):
    """Draw one bubble. For side 'r', x is the bubble's right edge."""
    lines, emo, bw, bh = measure(text)
    if side == 'r':
        x -= bw
    out = [f'<rect x="{f2(x)}" y="{f2(y)}" width="{f2(bw)}" height="{f2(bh)}" rx="{RADIUS}" fill="{fill}"/>']
    if with_tail:
        out.append(f'<path d="{tail(x, y, bw, bh, side)}" fill="{fill}"/>')
    for i, l in enumerate(lines):
        out.append(doc.text(x + PAD_X, y + PAD_Y + LINE * i + LINE / 2 + FONT_SIZE * 0.35, l, 'r', FONT_SIZE, text_fill))
    if emo:
        ex = x + PAD_X + FACE['r'].width(lines[-1], FONT_SIZE) + 5
        ecy = y + PAD_Y + LINE * (len(lines) - 1) + LINE / 2
        e = doc.emoji(emo, ex, ecy - ESIZE / 2 - 0.5, ESIZE)
        if wave_at is not None:
            e = around(ex + ESIZE * 0.72, ecy + ESIZE * 0.42, f'animation:wave 1.6s ease-in-out {wave_at:.2f}s', e)
        out.append(e)
    return ''.join(out), bw, bh


def typing(doc, x, y, t0, t1):
    """iMessage typing bubble: pops in at t0, dots bounce, shrinks away at t1 as the answer lands."""
    c = doc.c
    w, h = 62, 37
    period = 0.96
    n = max(1, math.ceil((t1 - t0) / period))
    dots = []
    for i in range(3):
        cx = x + 18 + i * 13
        d = f'<circle cx="{cx}" cy="{y + h / 2}" r="4.3" fill="{c["dots"]}"/>'
        dots.append(around(cx, y + h / 2, f'animation:dot {period}s ease-in-out {t0 + 0.12 + i * 0.15:.2f}s {n}', d))
    body = (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{RADIUS}" fill="{c["recv"]}"/>'
            f'<circle cx="{x + 3}" cy="{y + h - 3}" r="7" fill="{c["recv"]}"/>'
            f'<circle cx="{x - 3.5}" cy="{y + h + 5}" r="3.2" fill="{c["recv"]}"/>' + ''.join(dots))
    inner = around(x, y + h, f'animation:pop {POP}s linear {t0:.2f}s both', body)
    # Its resting style is hidden; it is visible only between t0 and t1.
    name = doc.uid('ty')
    total = t1 - t0 + 0.16
    k = 100 * (t1 - t0) / total
    doc.css.append(f'@keyframes {name}{{0%,{k:.1f}%{{opacity:1;transform:scale(1)}}100%{{opacity:0;transform:scale(.6)}}}}')
    return around(x + 4, y + h, f'opacity:0;animation:{name} {total:.2f}s ease-in {t0:.2f}s', inner, 'typ')


def sent(doc, y, text, idx, delay=None):
    """The visitor's bubble, right-aligned to the column edge (nested <svg x="100%">)."""
    lines, emo, bw, bh = measure(text)
    gid = doc.uid('s')
    top, bot = SENT[idx]
    doc.defs.append(f'<linearGradient id="{gid}" x1="0" y1="{y}" x2="0" y2="{y + bh}" gradientUnits="userSpaceOnUse">'
                    f'<stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bot}"/></linearGradient>')
    inner, _, _ = bubble(doc, -SIDE, y, text, 'r', f'url(#{gid})', SENT_TEXT, True)
    g = animated('pop', delay, -SIDE, y + bh, inner, delay is None)
    return f'<svg x="100%" y="0" overflow="visible"><g class="R">{g}</g></svg>', bh


def received(doc, y, texts, t_typing=None, t_msgs=None, wave=None):
    """The owner's bubbles at the left edge, after the typing dots (no times: drawn still)."""
    c = doc.c
    still = t_msgs is None
    out = [] if still else [typing(doc, SIDE, y, t_typing, t_msgs[0])]
    for i, t in enumerate(texts):
        d = None if still else t_msgs[i]
        wave_at = d + 0.25 if (wave == i and not still) else None
        inner, bw, bh = bubble(doc, SIDE, y, t, 'l', c['recv'], c['recvText'], i == len(texts) - 1, wave_at)
        out.append(animated('pop', d, SIDE, y + bh, inner, still))
        y += bh + GAP
    return f'<g class="L">{"".join(out)}</g>', y - GAP


def read_receipt(doc, y, delay):
    t = doc.text(-SIDE - 4, y, 'Read 9:42', 'm', 12, doc.c['ter'], 'end')
    return f'<svg x="100%" y="0" overflow="visible"><g class="R"><g style="{entrance("fade", delay)}">{t}</g></g></svg>'


def tapback(doc, right, top, delay):
    """iMessage tapback: the visitor hearts the owner's last message (a blue bubble on its top-right corner)."""
    cx, cy, r = right + 5, top - 3, 13.5
    a, b = SENT[2]
    gid = doc.uid('tb')
    doc.defs.append(f'<linearGradient id="{gid}" x1="0" y1="{cy - r}" x2="0" y2="{cy + r}" gradientUnits="userSpaceOnUse">'
                    f'<stop offset="0" stop-color="{a}"/><stop offset="1" stop-color="{b}"/></linearGradient>')
    ring = THEMES[doc.theme]['ring']
    heart = (f'M{cx} {cy + 6.2}C{cx - 1.2} {cy + 5.2} {cx - 7.6} {cy + 1} {cx - 7.6} {cy - 3}'
             f'C{cx - 7.6} {cy - 6.2} {cx - 5.2} {cy - 7.8} {cx - 3.2} {cy - 7.8}C{cx - 1.6} {cy - 7.8} {cx - 0.5} {cy - 6.9} {cx} {cy - 5.8}'
             f'C{cx + 0.5} {cy - 6.9} {cx + 1.6} {cy - 7.8} {cx + 3.2} {cy - 7.8}C{cx + 5.2} {cy - 7.8} {cx + 7.6} {cy - 6.2} {cx + 7.6} {cy - 3}'
             f'C{cx + 7.6} {cy + 1} {cx + 1.2} {cy + 5.2} {cx} {cy + 6.2}Z')
    body = (f'<circle cx="{cx}" cy="{cy}" r="{r + 2.5}" fill="{ring}"/>'
            f'<circle cx="{cx - r * 0.78}" cy="{cy + r * 0.86}" r="5.2" fill="{ring}"/>'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="url(#{gid})"/>'
            f'<circle cx="{cx - r * 0.78}" cy="{cy + r * 0.86}" r="3.4" fill="url(#{gid})"/>'
            f'<circle cx="{cx - r * 1.12}" cy="{cy + r * 1.28}" r="1.7" fill="url(#{gid})"/>'
            f'<path d="{heart}" fill="#fff" transform="translate({f2(cx)} {f2(cy + .5)}) scale(.9) translate({f2(-cx)} {f2(-cy)})"/>')
    # The heart pops onto the reply, then beats once (SMIL runs on the same clock as the CSS). It rests in
    # its final look, so every screenshot shows it.
    beat = ('<animateTransform attributeName="transform" type="scale" values="1;1.32;.92;1.16;1" '
            f'keyTimes="0;.22;.45;.7;1" dur=".9s" begin="{delay + 0.45:.2f}s" calcMode="spline" '
            'keySplines=".3 0 .4 1;.3 0 .4 1;.3 0 .4 1;.3 0 .4 1"/>')
    heart = (f'<g transform="translate({f2(cx)} {f2(cy)})"><g class="beat">{beat}'
             f'<g transform="translate({f2(-cx)} {f2(-cy)})">{body}</g></g></g>')
    return animated('popa', delay, cx, cy, heart)


# The name in the header: 34 px, smaller only if it would not fit the desktop column. On a phone it shrinks
# for long names, so it always fits the 308 px column.
INITIAL = next((ch for ch in NAME if ch.isalnum()), NAME[0]).upper()
NAME_MAX_W = 780
NAME_SIZE = min(34.0, 34.0 * NAME_MAX_W / max(1.0, FACE['d'].width(NAME, 34)))
NAME_PHONE = min(1.0, 292 / max(1.0, FACE['d'].width(NAME, NAME_SIZE)))

NARROW_CSS = (f'@media (max-width:520px){{.nm{{transform:scale({NAME_PHONE:.3g})}}}}'
              '@media (max-width:300px){.L{transform:scale(.9)}.R{transform:scale(.9)}.C{transform:scale(.9)}}')

# ---------------------------------------------------------------- header


# The header's rows: the avatar's centre and radius, then the baselines of the name, the status and the time.
AV_Y, AV_R = 38, 32
NAME_Y = AV_Y + AV_R + 36
STATUS_Y = NAME_Y + 22
TIME_Y = STATUS_Y + 23


def header(doc):
    c = doc.c
    cx, cy, r = 0, AV_Y, AV_R
    g, hl, sh = doc.uid('av'), doc.uid('hl'), doc.uid('sh')
    doc.defs.append(f'<linearGradient id="{g}" x1="{cx - r}" y1="{cy - r}" x2="{cx + r}" y2="{cy + r}" gradientUnits="userSpaceOnUse">'
                    f'<stop offset="0" stop-color="{c["avatarA"]}"/><stop offset=".55" stop-color="{c["avatarB"]}"/>'
                    f'<stop offset="1" stop-color="{c["avatarC"]}"/></linearGradient>')
    doc.defs.append(f'<radialGradient id="{hl}" cx="{cx - r * 0.35}" cy="{cy - r * 0.55}" r="{r * 1.1}" gradientUnits="userSpaceOnUse">'
                    f'<stop offset="0" stop-color="#fff" stop-opacity=".38"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>')
    doc.defs.append(f'<filter id="{sh}" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="{f2(r * 0.19)}"/></filter>')
    isz = r * 1.04
    fw = FACE['d'].width(INITIAL, isz)
    av = (f'<ellipse cx="{cx}" cy="{f2(cy + r * 0.29)}" rx="{f2(r * 0.82)}" ry="{f2(r * 0.7)}" fill="{c["avatarB"]}" opacity="{c["avatarShadow"]}" filter="url(#{sh})"/>'
          f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="url(#{g})"/>'
          f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="url(#{hl})"/>'
          + doc.text(cx - fw / 2 + 1, cy + isz * 0.36, INITIAL, 'd', isz, '#ffffff')
          + f'<circle cx="{f2(cx + r * 0.72)}" cy="{f2(cy + r * 0.72)}" r="{f2(r * 0.22)}" fill="{c["ring"]}"/>'
          + f'<circle cx="{f2(cx + r * 0.72)}" cy="{f2(cy + r * 0.72)}" r="{f2(r * 0.146)}" fill="{c["online"]}"/>')
    out = [animated('popa', T['avatar'], cx, cy, av)]
    name = around(cx, NAME_Y - 12, '', doc.text(cx, NAME_Y, NAME, 'd', NAME_SIZE, c['fg'], 'middle'), 'nm')
    out.append(f'<g style="{entrance("up", T["name"])}">{name}</g>')
    end = T['a2'][-1] + 0.3
    windows = [(T['a1_typing'], T['a1'][0]), (T['a2_typing'], T['a2'][0])]

    def toggle(name, during):
        # 'Active now' fades out, then 'typing…' fades in (and back), so the two never overlap.
        f = 0.1
        rows = [(0, 1 - during)]
        for a, b in windows:
            if during:
                rows += [(a + f, 0), (a + 2 * f, 1), (b, 1), (b + f, 0)]
            else:
                rows += [(a, 1), (a + f, 0), (b + f, 0), (b + 2 * f, 1)]
        rows.append((end, 1 - during))
        kf = ''.join(f'{100 * t / end:.2f}%{{opacity:{o}}}' for t, o in rows)
        doc.css.append(f'@keyframes {name}{{{kf}}}')
        return f'opacity:{1 - during};animation:{name} {end:.2f}s linear'

    def status(label, dot_fill, style):
        w = FACE['m'].width(label, 14)
        sx = cx - (w + 12.5) / 2
        return (f'<g style="{style}"><circle cx="{f2(sx + 4)}" cy="{f2(STATUS_Y - 4.7)}" r="3.8" fill="{dot_fill}"/>'
                + doc.text(sx + 12.5, STATUS_Y, label, 'm', 14, c['sec']) + '</g>')
    st = (status('Active now', c['online'], toggle(doc.uid('st'), 0))
          + status('typing…', c['online'], toggle(doc.uid('st'), 1)))
    out.append(f'<g style="{entrance("up", T["status"])}">{st}</g>')
    tm = doc.text(cx, TIME_Y, 'Today 9:41', 'm', 12, c['ter'], 'middle')
    out.append(f'<g style="{entrance("fade", T["time"])}">{tm}</g>')
    return f'<svg x="50%" y="0" overflow="visible"><g class="C">{"".join(out)}</g></svg>', TIME_Y + 4

# ---------------------------------------------------------------- the two adaptive chat images

Q = ['hey, who are you?', 'where can I find you?']
A1 = [f'Hi! I’m {FIRST} 👋'] + [drawable(NP.plain(CFG[k])) for k in ('role', 'before') if CFG[k]]
A2 = ['Right here, say hi anytime 😊']
TITLE = f'{NAME}. {NP.plain(CFG["role"])}' if CFG['role'] else f'{NAME}, a chat. Hi! I’m {FIRST}.'


def hero(theme):
    """Header and the whole conversation, on one clock, so every message lands in order."""
    doc = Doc(theme, TITLE, None, 0, viewbox=False)
    doc.motion = True
    parts = []
    h, y = header(doc)
    parts.append(h)
    y = y + TURN
    g, bh = sent(doc, y, Q[0], 0, T['q1'])
    parts.append(g)
    y += bh + TURN
    g, y = received(doc, y, A1, T['a1_typing'], T['a1'][:len(A1)], wave=0)
    parts.append(g)
    y += TURN + GAP
    g, bh = sent(doc, y, Q[1], 2, T['q2'])
    parts.append(g)
    y += bh
    parts.append(read_receipt(doc, y + 13, T['read']))
    y += READ
    top = y
    g, y = received(doc, y, A2, T['a2_typing'], T['a2'])
    parts.append(g)
    parts.append(f'<g class="L">{tapback(doc, SIDE + measure(A2[0])[2], top, T["tap"])}</g>')
    doc.height = math.ceil(y + 3)
    doc.css.append(NARROW_CSS + '@media (prefers-reduced-motion:reduce){.beat{transform:none!important}}')
    doc.body = parts
    return doc


# ---------------------------------------------------------------- link chips

# Quick-reply chips under the chat, one per link: an icon and the label in a pale blue pill. They pop in
# right after your last reply ("say hi anytime"), on the chat's page-load clock (GitHub loads every README
# image at once), one after another.
CHIP = {
    'light': {'fill': '#eef4ff', 'stroke': '#d3e2ff', 'text': '#0b63d6'},
    'dark': {'fill': '#13233b', 'stroke': '#1e3658', 'text': '#7cb6ff'},
}
CHIP_ICONS = {'github': 'repo', 'linkedin': 'linkedin', 'x': 'x', 'email': 'mail', 'website': 'globe'}
CHIP_T, CHIP_STEP = 5.80, 0.08   # the first chip lands 0.4 s after the last reply (T['a2']), the rest 0.08 s apart
CHIP_H, CHIP_SIZE, CHIP_MIN = 34, 15, 13
CHIP_M = 4                       # side margin: with the README's space between them, chips sit 12 px apart
CHIP_TEXT_MAX = 300 - 2 * CHIP_M - 14 - 18 - 8 - 16
CHIP_CSS = (spring_keyframes('popa', 0.8, 0.2, 0)
            + '@media (prefers-reduced-motion:reduce){*{animation:none!important}}')


def chip_icon(name, x, y, col, bg):
    """18 px icons, top-left at (x, y)."""
    sw = 'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" fill="none"'
    if name == 'repo':
        return (f'<g transform="translate({f2(x)} {f2(y)})" stroke="{col}" {sw}><path d="M4 3.5h9.5a1 1 0 0 1 1 1V13H5.2A1.7 1.7 0 0 0 3.5 14.7V4.2a.7.7 0 0 1 .5-.7z"/>'
                f'<path d="M3.5 14.7A1.7 1.7 0 0 0 5.2 16.4H14.5V13"/><path d="M7 3.5v5l1.6-1.1L10.2 8.5v-5"/></g>')
    if name == 'linkedin':
        return (f'<g transform="translate({f2(x)} {f2(y)})"><rect x="1.5" y="1.5" width="15" height="15" rx="3.2" fill="{col}"/>'
                f'<circle cx="5.6" cy="5.4" r="1.25" fill="{bg}"/><path d="M5.6 8v5.2M8.6 13.2V8M8.6 10.4c0-1.5 1-2.5 2.2-2.5s2 .8 2 2.4v2.9" '
                f'stroke="{bg}" stroke-width="1.7" stroke-linecap="round" fill="none"/></g>')
    if name == 'x':
        return (f'<g transform="translate({f2(x)} {f2(y)})"><path d="M3 2.5h3.9l8.6 13H11.6z" fill="{col}"/>'
                f'<path d="M14.8 2.6 9.9 8.2M8.1 9.9 3.3 15.4" stroke="{col}" stroke-width="1.7" stroke-linecap="round"/></g>')
    if name == 'mail':
        return (f'<g transform="translate({f2(x)} {f2(y)})" stroke="{col}" {sw}><rect x="1.8" y="3.6" width="14.4" height="11" rx="2.4"/>'
                f'<path d="m2.6 4.8 6.4 5 6.4-5"/></g>')
    return (f'<g transform="translate({f2(x)} {f2(y)})" stroke="{col}" {sw}><circle cx="9" cy="9" r="7.2"/>'
            f'<path d="M1.8 9h14.4M9 1.8c2 2 2.9 4.4 2.9 7.2S11 14.2 9 16.2M9 1.8C7 3.8 6.1 6.2 6.1 9s.9 5.2 2.9 7.2"/></g>')


def chip_label(label, kind):
    """(text, size). An X link labelled just "X" is the logo alone, as in the original. Long labels shrink
    from 15 to 13 px, then are cut with an ellipsis."""
    text = drawable(label)
    kept = ''.join(ch for ch in text if not nptext.missing(INTER, ch))
    if kept != text:
        kept = kept.rstrip(' -–—:;,|·/')
    text = ' '.join(kept.split()) or '?'
    if kind == 'x' and text.lower() == 'x':
        return '', CHIP_SIZE
    F = FACE['m']
    w = F.width(text, CHIP_SIZE)
    if w <= CHIP_TEXT_MAX:
        return text, CHIP_SIZE
    size = max(CHIP_MIN, CHIP_SIZE * CHIP_TEXT_MAX / w)
    if F.width(text, size) <= CHIP_TEXT_MAX + 0.01:
        return text, size
    base = text
    while F.width(base + '…', size) > CHIP_TEXT_MAX and len(base) > 1:
        base = base[:-1].rstrip()
    head = base.rsplit(' ', 1)[0].rstrip(',;:-–— ')
    return (head if ' ' in base and len(head) >= 0.6 * len(base) else base) + '…', size


def chip(theme, i, link):
    text, size = chip_label(link['label'], link['kind'])
    cw = math.ceil(14 + 18 + 8 + FACE['m'].width(text, size) + 16) if text else 56
    doc = Doc(theme, link['label'], cw + 2 * CHIP_M, CHIP_H + 4)
    doc.css.append(CHIP_CSS)
    c = CHIP[theme]
    x, y = CHIP_M, 2
    inner = (f'<rect x="{x + 0.5}" y="{y + 0.5}" width="{cw - 1}" height="{CHIP_H - 1}" rx="{CHIP_H / 2 - 0.5}" '
             f'fill="{c["fill"]}" stroke="{c["stroke"]}"/>'
             + chip_icon(CHIP_ICONS.get(link['kind'], 'globe'), x + (14 if text else (cw - 18) / 2), y + (CHIP_H - 18) / 2, c['text'], c['fill'])
             + (doc.text(x + 40, y + CHIP_H / 2 + size * 0.36, text, 'm', size, c['text']) if text else ''))
    doc.body.append(animated('popa', CHIP_T + CHIP_STEP * i, x + cw / 2, y + CHIP_H / 2, inner))
    return doc


# ---------------------------------------------------------------- banner


def main():
    for theme in THEMES:
        doc = hero(theme)
        NP.write(theme, doc.render())
        for i, link in enumerate(CFG['links']):
            NP.write_link(i, theme, chip(theme, i, link).render())
    print(f'{NAME}: {len(A1)} answer bubbles, {doc.height} px tall, name at {NAME_SIZE:.1f} px')


if __name__ == '__main__':
    main()
