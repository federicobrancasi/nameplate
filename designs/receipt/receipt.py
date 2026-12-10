"""Helpers for the receipt: Martian Mono glyph outlines, a Code 128-B barcode, torn paper edges and small SVG
utilities."""
import random
import unicodedata

from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

import nameplate as NP

FONT_FILE = NP.font('MartianMono', 'MartianMono[wdth,wght].ttf')

# Code 128 symbol widths (bar, space, bar, space, bar, space) for values 0-106; 104 is Start B, 106 is Stop.
_C128 = ('212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 122231 '
         '113222 123122 123221 223211 221132 221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 '
         '212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 231113 231311 112133 112331 132131 '
         '113123 113321 133121 313121 211331 231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 '
         '314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 112412 122114 122411 142112 142211 '
         '241211 221114 413111 241112 134111 111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 '
         '214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 114131 311141 411131 211412 211214 '
         '211232 2331112').split()


def code128(text):
    """Code 128-B modules ('1' bar, '0' space) of printable ASCII text: start B, data, checksum, stop."""
    vals = [104] + [ord(c) - 32 for c in text]
    vals.append(sum(v * max(1, i) for i, v in enumerate(vals)) % 103)
    vals.append(106)
    out = []
    for v in vals:
        for i, w in enumerate(_C128[v]):
            out.append(('1' if i % 2 == 0 else '0') * int(w))
    return ''.join(out)


class Face:
    """One static instance of Martian Mono (a monospace face: every glyph advances 0.6 em at wdth 75)."""

    def __init__(self, wdth=75, wght=470):
        font = instancer.instantiateVariableFont(TTFont(FONT_FILE), {'wdth': wdth, 'wght': wght})
        self.gs = font.getGlyphSet()
        self.cmap = font.getBestCmap()
        self.upm = font['head'].unitsPerEm
        self.adv = font['hmtx'][self.cmap[ord('M')]][0]
        self.font = font
        self._top = {}

    def top(self, ch):
        """Highest point of a glyph, in font units (accented capitals rise above the 800-unit caps)."""
        if ch not in self._top:
            pen = BoundsPen(self.gs)
            self.gs[self.cmap[ord(ch)]].draw(pen)
            self._top[ch] = pen.bounds[3] if pen.bounds else 0
        return self._top[ch]

    def path(self, ch):
        pen = SVGPathPen(self.gs, ntos=lambda v: '%d' % round(v))
        self.gs[self.cmap[ord(ch)]].draw(pen)
        return pen.getCommands()


_FACES = {}


def face(wdth=75, wght=470):
    key = (wdth, wght)
    if key not in _FACES:
        _FACES[key] = Face(wdth, wght)
    return _FACES[key]


def printable(text, f=None):
    """Text the receipt can print: one character per cell (NFC), and anything the font lacks folded to ASCII."""
    f = f or face()
    out = []
    for ch in unicodedata.normalize('NFC', text):
        if ch == ' ' or ord(ch) in f.cmap:
            out.append(ch)
            continue
        for c in NP.fold(ch):
            out.append(c if ord(c) in f.cmap else '?')
    return ''.join(out)


class Ink:
    """Collects the glyphs one SVG uses (one <path> per glyph in <defs>) and places text with <use>."""

    def __init__(self, faces, prefix='g'):
        self.faces = faces          # style key -> Face
        self.prefix = prefix
        self.used = set()

    def cw(self, size, style='r'):
        f = self.faces[style]
        return size * f.adv / f.upm

    def run(self, s, x, base, size, fill, style='r', sx=1.0, sy=1.0, extra=''):
        """Text with its first cell's left edge at x and its baseline at `base`."""
        f = self.faces[style]
        k = size / f.upm
        uses = []
        for i, ch in enumerate(s):
            if ch == ' ':
                continue
            self.used.add((style, ch))
            uses.append('<use href="#%s%s%x" x="%d"/>' % (self.prefix, style, ord(ch), i * f.adv))
        if not uses:
            return ''
        return '<g fill="%s" transform="translate(%.2f %.2f) scale(%.5f %.5f)"%s>%s</g>' % (
            fill, x, base, k * sx, -k * sy, extra, ''.join(uses))

    def defs(self):
        return ''.join('<path id="%s%s%x" d="%s"/>' % (self.prefix, st, ord(ch), self.faces[st].path(ch))
                       for st, ch in sorted(self.used))


def stops(pairs):
    return ''.join('<stop offset="%s" stop-color="%s"/>' % p for p in pairs)


def torn(x0, x1, y, seed, depth=(5.0, 7.5), rise=(-1.0, 0.6), step=(4.4, 5.6)):
    """Zig-zag points of an edge torn on a serrated bar, from x0 to x1 around y (teeth point to +y)."""
    rnd = random.Random(seed)
    pts, x, up = [], x0, True
    while x < x1:
        pts.append((x, y + (rnd.uniform(*rise) if up else rnd.uniform(*depth))))
        x += rnd.uniform(*step)
        up = not up
    pts.append((x1, y + 1.0))
    return pts


def barcode_path(modules, x0, y0, h, module):
    """A barcode as one path; x0 is the left edge, `module` the width of one bar module."""
    out, i = [], 0
    while i < len(modules):
        if modules[i] == '1':
            j = i
            while j < len(modules) and modules[j] == '1':
                j += 1
            out.append('M%.2f %.2fh%.2fv%.2fh-%.2fz' % (x0 + module * i, y0, module * (j - i), h, module * (j - i)))
            i = j
        else:
            i += 1
    return ''.join(out)


def fmt(v):
    return ('%.2f' % v).rstrip('0').rstrip('.')
