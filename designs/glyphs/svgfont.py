"""Static, subsetted JetBrains Mono (OFL) as base64 WOFF for self-contained SVGs.

WOFF (zlib) rather than WOFF2, so the build needs no brotli module.
"""
import base64
import io

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

_cache = {}


def font_face(family, weight, text, src):
    key = (family, weight, ''.join(sorted(set(text))), src)
    if key in _cache:
        return _cache[key]
    f = TTFont(src)
    if 'fvar' in f:
        f = instancer.instantiateVariableFont(f, {'wght': weight})
    opts = subset.Options()
    opts.flavor = 'woff'
    opts.layout_features = ['kern']
    opts.hinting = False
    opts.name_IDs = []
    opts.notdef_outline = True
    sub = subset.Subsetter(opts)
    sub.populate(text=''.join(sorted(set(text + ' \u00a0'))))
    sub.subset(f)
    buf = io.BytesIO()
    f.flavor = 'woff'
    f.recalcTimestamp = False  # the same banner for the same name, byte for byte
    f.save(buf)
    b64 = base64.b64encode(buf.getvalue()).decode()
    css = f"@font-face{{font-family:'{family}';font-weight:{weight};src:url(data:font/woff;base64,{b64}) format('woff')}}"
    _cache[key] = css
    return css
