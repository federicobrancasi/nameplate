"""Pieces shared by the Border Beam designs: number formatting, rounded-rect geometry with arc-length lookup,
colour ramps, Geist text as SVG paths (HarfBuzz shaping, em tracking), and how the config's name, role and
'before' lines are laid out on the card."""
import math
import re

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

import nameplate as NP
from nptext import missing

SANS = NP.font('Geist', 'Geist[wght].ttf')
MONO = NP.font('GeistMono', 'GeistMono[wght].ttf')
CAP = 0.71  # Geist cap height, in em


def f(v):
    s = f'{v:.2f}'.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


class RRect:
    """Rounded rectangle traced clockwise from the top centre. point(s) gives the position at arc length s."""

    def __init__(self, x0, y0, x1, y1, r):
        self.x0, self.y0, self.x1, self.y1, self.r = x0, y0, x1, y1, r
        cx = (x0 + x1) / 2
        q = math.pi * r / 2
        w = x1 - x0 - 2 * r
        h = y1 - y0 - 2 * r
        self.segs = [
            ('l', (cx, y0), (x1 - r, y0), x1 - r - cx),
            ('a', (x1 - r, y0 + r), -90, q),
            ('l', (x1, y0 + r), (x1, y1 - r), h),
            ('a', (x1 - r, y1 - r), 0, q),
            ('l', (x1 - r, y1), (x0 + r, y1), w),
            ('a', (x0 + r, y1 - r), 90, q),
            ('l', (x0, y1 - r), (x0, y0 + r), h),
            ('a', (x0 + r, y0 + r), 180, q),
            ('l', (x0 + r, y0), (cx, y0), cx - x0 - r),
        ]
        self.per = sum(s[-1] for s in self.segs)
        self.d = (f'M{f(cx)} {f(y0)}H{f(x1 - r)}A{f(r)} {f(r)} 0 0 1 {f(x1)} {f(y0 + r)}V{f(y1 - r)}'
                  f'A{f(r)} {f(r)} 0 0 1 {f(x1 - r)} {f(y1)}H{f(x0 + r)}A{f(r)} {f(r)} 0 0 1 {f(x0)} {f(y1 - r)}'
                  f'V{f(y0 + r)}A{f(r)} {f(r)} 0 0 1 {f(x0 + r)} {f(y0)}Z')

    def point(self, s):
        s %= self.per
        for seg in self.segs:
            L = seg[-1]
            if s <= L or seg is self.segs[-1]:
                if seg[0] == 'l':
                    (ax, ay), (bx, by) = seg[1], seg[2]
                    t = s / L if L else 0
                    return ax + (bx - ax) * t, ay + (by - ay) * t
                (ox, oy), a0 = seg[1], seg[2]
                ang = math.radians(a0 + 90 * s / L)
                return ox + self.r * math.cos(ang), oy + self.r * math.sin(ang)
            s -= L
        raise AssertionError


def mix(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return '#' + ''.join(f'{round(a[i] + (b[i] - a[i]) * t):02x}' for i in range(3))


def ramp(stops, t):
    t = max(0.0, min(1.0, t))
    n = len(stops) - 1
    i = min(int(t * n), n - 1)
    return mix(stops[i], stops[i + 1], t * n - i)


def svg_open(w, h, label, css=''):
    label = NP.esc(label)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{f(w)}" height="{f(h)}" viewBox="0 0 {f(w)} {f(h)}" '
            f'fill="none" role="img" aria-label="{label}"><title>{label}</title><style>{css}</style>')


def follow_keyframes(name, rr, n=180, inverse=False, offset=0.0):
    """CSS keyframes that move an element along the rounded rect at constant speed (sampled every per/n)."""
    k = [f'@keyframes {name}{{']
    for i in range(n + 1):
        x, y = rr.point(offset + rr.per * i / n)
        if inverse:
            x, y = -x, -y
        k.append(f'{f(100 * i / n)}%{{transform:translate({f(x)}px,{f(y)}px)}}')
    k.append('}')
    return ''.join(k)


# ---------------------------------------------------------------------------------------------------------------
# Text as paths
# ---------------------------------------------------------------------------------------------------------------
_faces = {}


def _face(path):
    if path not in _faces:
        with open(path, 'rb') as fh:
            _faces[path] = hb.Face(fh.read())
    return _faces[path]


def _num(v):
    s = f'{v:.2f}'.rstrip('0').rstrip('.')
    return '0' if s == '-0' else s


def safe(text, path=SANS):
    """Characters the font lacks are replaced by their ASCII fold (Geist covers Latin, so this is rare)."""
    gone = set(missing(path, text))
    return ''.join(NP.fold(c) if c in gone else c for c in text) if gone else text


class Style:
    def __init__(self, size, wght=400, tracking=0.0, mono=False, features=None):
        self.size = size
        self.wght = wght
        self.tracking = tracking  # em
        self.mono = mono
        self.path = MONO if mono else SANS
        self.face = _face(self.path)
        self.font = hb.Font(self.face)
        self.font.set_variations({'wght': wght})
        self.upem = self.face.upem
        self.features = {'kern': True, 'liga': True, **(features or {})}

    def at(self, size):
        return Style(size, self.wght, self.tracking, self.mono)

    def shape(self, text):
        buf = hb.Buffer()
        buf.add_str(safe(text, self.path))
        buf.guess_segment_properties()
        hb.shape(self.font, buf, self.features)
        s = self.size / self.upem
        glyphs, x = [], 0.0
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            glyphs.append((info.codepoint, x + pos.x_offset * s, pos.y_offset * s))
            x += pos.x_advance * s + self.tracking * self.size
        return glyphs, x - self.tracking * self.size

    def width(self, text):
        return self.shape(text)[1] if text else 0.0

    def _glyph(self, gid, x, y):
        pen = SVGPathPen(None, ntos=_num)
        s = self.size / self.upem
        self.font.draw_glyph_with_pen(gid, TransformPen(pen, (s, 0, 0, -s, x, y)))
        return pen.getCommands()

    def d(self, text, x, y, anchor='start'):
        glyphs, w = self.shape(text)
        if anchor == 'middle':
            x -= w / 2
        elif anchor == 'end':
            x -= w
        return ''.join(self._glyph(g, x + gx, y - gy) for g, gx, gy in glyphs)


def wrap_words(style, words, max_w):
    """Greedy wrap of [(word, key)] into lines, keeping each word's key (its colour)."""
    lines, cur = [], []
    for w in words:
        trial = cur + [w]
        if cur and style.width(' '.join(t for t, _ in trial)) > max_w:
            lines.append(cur)
            cur = [w]
        else:
            cur = trial
    return lines + ([cur] if cur else [])


def line_paths(style, words, cx, y, fills):
    """One centred line of [(word, key)]: consecutive words with the same key are drawn as one path."""
    runs, i = [], 0
    while i < len(words):
        j = i
        while j < len(words) and words[j][1] == words[i][1]:
            j += 1
        x = style.width(' '.join(t for t, _ in words[:i]) + ' ') if i else 0.0
        runs.append((x, ' '.join(t for t, _ in words[i:j]), words[i][1]))
        i = j
    x0 = cx - (runs[-1][0] + style.width(runs[-1][1])) / 2
    return ''.join(f'<path d="{style.d(seg, x0 + x, y)}" fill="{fills[key]}"/>' for x, seg, key in runs)


# ---------------------------------------------------------------------------------------------------------------
# The config, split the way the card shows it
# ---------------------------------------------------------------------------------------------------------------
def role_parts(role):
    """'Research engineer at Microsoft, working on *AI in VS Code*.' ->
    ('Research engineer at Microsoft,', 'working on AI in VS Code.'): the card sets the first clause bright and
    the rest muted."""
    t = NP.plain(role).strip()
    i = t.find(', ')
    if i < 0:
        return t, ''
    return t[:i + 1], t[i + 2:].strip()


def role_words(role):
    a, b = role_parts(role)
    return [(w, 'a') for w in a.split()] + [(w, 'b') for w in b.split()]


def headline(role):
    """The phone shows only the role's first clause: 'Research engineer at Microsoft'."""
    return role_parts(role)[0].rstrip(' ,;:.')


def before_parts(before):
    """'Before that, ML research at CERN and ETH Zürich.' -> ('Before that, ML research at', ['CERN', 'ETH Zürich']).

    The places after the last ' at ' become the marks; without ' at ', what follows the first comma does
    ('Before that, compilers.' -> ('Before that,', ['compilers'])): a list of short names, or one short
    phrase. When that doesn't give short, name-like marks, the whole line is the label.
    """
    t = NP.plain(before).strip().rstrip('.').strip()
    if not t:
        return '', []

    def short(m, n=4):
        return len(m.split()) <= n and len(m) <= 28

    split = lambda rest: [m.strip() for m in re.split(r',\s*(?:and\s+|&\s+)?|\s+and\s+|\s+&\s+', rest) if m.strip()]
    i = t.rfind(' at ')
    if i >= 0:
        label, marks = t[:i + 3], split(t[i + 4:])
        return (label, marks) if marks and all(short(m) for m in marks) else (t, [])
    j = t.find(', ')
    if j < 0:
        return t, []
    label, rest = t[:j + 1], t[j + 2:].strip()
    marks = split(rest)
    if len(marks) > 1 and all(short(m, 2) and m[:1].isupper() for m in marks):
        return label, marks
    return (label, [rest]) if rest and short(rest) else (t, [])


def fit_name(name, style, max_w, one_line_min):
    """Lines and size for the headline: one line, shrunk to max_w, unless that would go below
    one_line_min x the design size; then two lines (NP.split_two) at the size the wider one allows."""
    cap = style.size
    w = style.width(name)
    size = min(cap, cap * max_w / w) if w else cap
    lines = [name]
    if size < cap * one_line_min and len(NP.split_two(name)) == 2:
        lines = NP.split_two(name)
        wl = max(style.width(ln) for ln in lines)
        size = min(cap, cap * max_w / wl)
    return lines, size


_SMALL = {'a', 'an', 'and', 'at', 'by', 'for', 'from', 'in', 'of', 'on', 'or', 'the', 'to', 'with'}


def ellipsize_words(style, text, max_w):
    """Cut `text` at a word (not after a small word like 'at' or 'the') so that it and an ellipsis fit."""
    words = text.split()
    while len(words) > 1 and (style.width(' '.join(words) + '…') > max_w or words[-1].lower() in _SMALL):
        words.pop()
    return ' '.join(words).rstrip(',;:.') + '…'


def phone_role(style, role, max_w, min_size, max_lines=2):
    """The phone's role lines: the first clause, at the design size if it fits in max_lines, else smaller (down
    to min_size), else cut with an ellipsis. Returns (style, lines)."""
    text = headline(role)
    if not text:
        return style, []
    for size in (style.size, (style.size + min_size) / 2, min_size):
        st = style.at(size)
        lines = [' '.join(t for t, _ in ln) for ln in wrap_words(st, [(w, 0) for w in text.split()], max_w)]
        if len(lines) <= max_lines:
            return st, lines
    return st, lines[:max_lines - 1] + [ellipsize_words(st, ' '.join(lines[max_lines - 1:]), max_w)]


def phone_layout(name, role, name_style, pitch, role_style, role_gap, y0, y1, bias, max_w=800, pad=26):
    """The phone layout: a big name and the role's first clause, centred on the card (y0..y1) and moved down
    by `bias`. The name goes on one line or two (NP.split_two), whichever lets it be bigger within max_w and
    the card's height. `pitch` is the name's line pitch in em, `role_gap` the distance from the name's last
    baseline to the role's first. Returns dict(lines, size, ys, role_style, role_lines, role_ys)."""
    cap = name_style.size
    avail = (y1 - y0) - 2 * pad
    options = [[name]] + ([NP.split_two(name)] if len(NP.split_two(name)) == 2 else [])
    best = None
    for lines in options:
        size = min(cap, cap * max_w / max(name_style.width(ln) for ln in lines))
        name_h = CAP * size + pitch * size * (len(lines) - 1)
        room = 1 + int((avail - name_h - role_gap) // 48) if role else 0
        rs, rlines = phone_role(role_style, role, max_w, 32, max(2, min(3, room))) if role else (role_style, [])
        role_h = (role_gap + 48 * (len(rlines) - 1)) if rlines else 0
        if name_h + role_h > avail:
            size *= (avail - role_h) / name_h
        name_h = CAP * size + pitch * size * (len(lines) - 1)
        cand = (size, -len(lines), lines, rs, rlines, name_h + role_h)
        if best is None or size > best[0] + 0.5:
            best = cand
    size, _, lines, rs, rlines, block = best
    top = min((y0 + y1) / 2 - block / 2 + bias, y1 - pad - block)
    first = top + CAP * size
    ys = [first + i * pitch * size for i in range(len(lines))]
    return dict(lines=lines, size=size, ys=ys, role_style=rs, role_lines=rlines,
                role_ys=[ys[-1] + role_gap + 48 * i for i in range(len(rlines))])
