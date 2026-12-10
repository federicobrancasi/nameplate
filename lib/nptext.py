"""Text as SVG paths (HarfBuzz shaping, fontTools outlines), so banners need no fonts at view time.

    from nptext import text_path, measure, wrap, fit
    d, width, ascent, descent = text_path(font("Inter", "Inter[opsz,wght].ttf"), "Ada Lovelace", 40, variations={"wght": 600})

Paths have the baseline at y = 0 and start at x = 0. Missing glyphs fall back to the font's .notdef box,
so check `missing(font, text)` when a design uses a font with a small character set.
"""
import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

_cache = {}


def _load(path, variations=None):
    key = (path, tuple(sorted((variations or {}).items())))
    if key in _cache:
        return _cache[key]
    blob = hb.Blob.from_file_path(path)
    face = hb.Face(blob)
    hbfont = hb.Font(face)
    if variations:
        hbfont.set_variations(variations)
    tt = TTFont(path)
    if variations and "fvar" in tt:
        from fontTools.varLib.instancer import instantiateVariableFont

        tt = instantiateVariableFont(tt, variations, inplace=False)
    _cache[key] = (hbfont, tt, face.upem)
    return _cache[key]


def _shape(path, text, variations=None, features=None):
    hbfont, tt, upem = _load(path, variations)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hbfont, buf, features or {"kern": True, "liga": True})
    return buf, tt, upem


def text_path(path, text, size, tracking=0.0, variations=None, features=None):
    """Returns (d, width, ascent, descent) for `text` at `size` px."""
    buf, tt, upem = _shape(path, text, variations, features)
    gs = tt.getGlyphSet()
    order = tt.getGlyphOrder()
    scale = size / upem
    x = 0.0
    parts = []
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        pen = SVGPathPen(gs, ntos=lambda v: ("%.2f" % v).rstrip("0").rstrip("."))
        tp = TransformPen(pen, (scale, 0, 0, -scale, x + pos.x_offset * scale, -pos.y_offset * scale))
        gs[order[info.codepoint]].draw(tp)
        d = pen.getCommands()
        if d:
            parts.append(d)
        x += pos.x_advance * scale + tracking
    hhea = tt["hhea"]
    width = x - tracking if text else 0.0
    return "".join(parts), width, hhea.ascent * scale, -hhea.descent * scale


def measure(path, text, size, tracking=0.0, variations=None):
    buf, tt, upem = _shape(path, text, variations)
    adv = sum(p.x_advance for p in buf.glyph_positions) * size / upem
    return adv + tracking * max(0, len(buf.glyph_positions) - 1)


def missing(path, text):
    """Characters of `text` the font has no glyph for."""
    _, tt, _ = _load(path)
    cmap = tt.getBestCmap()
    return sorted({c for c in text if not c.isspace() and ord(c) not in cmap})


def wrap(path, text, size, max_width, tracking=0.0, variations=None):
    """Greedy word wrap. Returns a list of lines."""
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if cur and measure(path, trial, size, tracking, variations) > max_width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + ([cur] if cur else [])


def fit(path, text, size, max_width, min_size=None, tracking=0.0, variations=None):
    """The largest size <= `size` at which `text` fits in `max_width` on one line (never below min_size)."""
    w = measure(path, text, size, tracking, variations)
    if w <= max_width:
        return size
    s = size * max_width / w
    return max(min_size, s) if min_size else s


def rich_lines(runs, fonts, size, max_width, variations=None):
    """Word-wrap text made of runs [(text, emphasised)], e.g. nameplate.spans(role).

    `fonts` maps False/True to the font file for plain/emphasised text (they may be the same file with
    different `variations`, given as {False: {...}, True: {...}}). Returns [(line_runs, width)], where
    line_runs is [(text, emphasised)] with no leading or trailing spaces.
    """
    var = variations or {}
    words = []  # [text, emph, space_before]
    pending = False
    for text, emph in runs:
        for i, w in enumerate(text.split(" ")):
            if i > 0:
                pending = True
            if w:
                words.append([w, emph, pending and bool(words)])
                pending = False

    def width(line):
        return sum(measure(fonts[e], t, size, variations=var.get(e)) for t, e in line)

    def join(ws):
        line = []
        for w in ws:
            t, e, sp = w[0], w[1], w[2]
            t = (" " if sp else "") + t
            if line and line[-1][1] == e:
                line[-1] = (line[-1][0] + t, e)
            else:
                line.append((t, e))
        return line

    lines, cur = [], []
    for w in words:
        trial = cur + [w]
        if cur and width(join(trial)) > max_width:
            lines.append(cur)
            w = [w[0], w[1], False]
            cur = [w]
        else:
            cur = trial
    if cur:
        lines.append(cur)
    out = []
    for ws in lines:
        line = join(ws)
        out.append((line, width(line)))
    return out


def rich_path(line_runs, fonts, size, variations=None, fills=None):
    """SVG for one line of runs at baseline y = 0, x from 0: '<path d=…/>' per run. Returns (svg, width).

    `fills` maps False/True to a fill colour (None: inherit).
    """
    var = variations or {}
    fills = fills or {}
    x, parts = 0.0, []
    for text, emph in line_runs:
        d, w, _, _ = text_path(fonts[emph], text, size, variations=var.get(emph))
        if d:
            f = f' fill="{fills[emph]}"' if fills.get(emph) else ""
            parts.append(f'<path{f} transform="translate({x:.2f} 0)" d="{d}"/>')
        x += w
    return "".join(parts), x
