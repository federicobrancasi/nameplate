"""Set type as SVG paths: instances of variable fonts (made in memory), HarfBuzz shaping (kerning), ink bounds."""
from functools import lru_cache

import uharfbuzz as hb
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont


@lru_cache(None)
def face(path, **axes):
    """A font file, at these variation axes (e.g. wght=300) when it is a variable font."""
    tt = TTFont(path)
    if axes:
        tt = instantiateVariableFont(tt, axes, inplace=False, updateFontNames=False)
    hbface = hb.Face(hb.Blob.from_file_path(path))
    font = hb.Font(hbface)
    if axes:
        font.set_variations(axes)
    return {'tt': tt, 'gs': tt.getGlyphSet(), 'order': tt.getGlyphOrder(), 'hb': font, 'upem': hbface.upem}


def shape(f, text, size, track=0.0, features=None):
    """Glyphs as (glyph_name, x, cluster) in px, and the total advance. track is in em, between glyphs."""
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(f['hb'], buf, {'kern': True, 'liga': True, 'calt': True, **(features or {})})
    k = size / f['upem']
    x, out = 0.0, []
    infos, poss = buf.glyph_infos, buf.glyph_positions
    for i, (gi, gp) in enumerate(zip(infos, poss)):
        out.append((f['order'][gi.codepoint], x + gp.x_offset * k, gi.cluster))
        x += gp.x_advance * k
        if i < len(infos) - 1:
            x += track * size
    return out, x


def num(v):
    s = f'{v:.2f}'.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def glyph_d(f, name, x, y, size):
    k = size / f['upem']
    pen = SVGPathPen(f['gs'], ntos=num)
    f['gs'][name].draw(TransformPen(pen, (k, 0, 0, -k, x, y)))
    return pen.getCommands()


def glyph_bounds(f, name, x, y, size):
    """Ink bounds (x0, y0, x1, y1) in SVG coordinates, or None for blank glyphs."""
    k = size / f['upem']
    pen = BoundsPen(f['gs'])
    f['gs'][name].draw(pen)
    if pen.bounds is None:
        return None
    x0, y0, x1, y1 = pen.bounds
    return (x + x0 * k, y - y1 * k, x + x1 * k, y - y0 * k)


def line(f, text, size, x=0.0, y=0.0, track=0.0, features=None):
    """A line of text: glyphs with absolute positions, path data, advance and ink bounds."""
    glyphs, adv = shape(f, text, size, track, features)
    items, ink = [], None
    for name, gx, cl in glyphs:
        d = glyph_d(f, name, x + gx, y, size)
        b = glyph_bounds(f, name, x + gx, y, size)
        items.append({'name': name, 'x': x + gx, 'cluster': cl, 'd': d, 'bounds': b, 'char': text[cl]})
        if b:
            ink = b if ink is None else (min(ink[0], b[0]), min(ink[1], b[1]), max(ink[2], b[2]), max(ink[3], b[3]))
    return {'glyphs': items, 'advance': adv, 'ink': ink, 'd': ''.join(g['d'] for g in items)}
