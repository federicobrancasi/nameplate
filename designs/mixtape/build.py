"""Side A: a two-spool tape transport behind a printed name label."""
from base64 import b64encode
from io import BytesIO
from math import ceil, sqrt
from random import Random

from fontTools.pens.boundsPen import BoundsPen
from fontTools.svgLib.path import parse_path
from PIL import Image

import nameplate as NP
from nptext import measure, rich_lines, rich_path, text_path


FONT = NP.font("Inter", "Inter[opsz,wght].ttf")
DISPLAY = {"opsz": 32, "wght": 800}
FACES = {False: FONT, True: FONT}
WEIGHTS = {False: {"wght": 560}, True: {"wght": 810}}
W, H = 846, 466
HUBS = (277, 569)
ROLLS = (136, 76)
Y = 191

THEMES = {
    "dark": dict(
        resin=("#54565a", "#333439", "#242428", "#18191c"),
        edge=("#a7a8a8", "#565557", "#141417", "#404043"),
        paper=("#fff8db", "#f2deba"), ink="#211f20", accent="#b03517",
        stripes=("#b12c21", "#f45226", "#ff8a19", "#ffbd33", "#ffdf70"),
        keys=("#ac3324", "#bd411c", "#ff9130", "#ffba2e", "#f8d868"),
    ),
    "light": dict(
        resin=("#f5f4ed", "#e5e3db", "#d1d0c8", "#bebcb4"),
        edge=("#fffcf5", "#a7a69f", "#76756e", "#cdcbc4"),
        paper=("#effbf8", "#e1ede6"), ink="#102635", accent="#00696e",
        stripes=("#183e66", "#166ea7", "#0eafc4", "#4bcebf", "#97ddd1"),
        keys=("#234567", "#146598", "#19b6cd", "#55cec1", "#9cded5"),
    ),
}


def rect(x, y, w, h, r, fill, extra=""):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" '
            f'fill="{fill}" {extra}/>')


def circle(x, y, radius, fill, extra=""):
    return f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{fill}" {extra}/>'


def gradient(key, colors, diagonal=False):
    stops = "".join(f'<stop offset="{i/(len(colors)-1):.3f}" stop-color="{c}"/>'
                    for i, c in enumerate(colors))
    return f'<linearGradient id="{key}" x2="{int(diagonal)}" y2="1">{stops}</linearGradient>'


def print_line(label, x, y, size, width, ink, style=DISPLAY, tracking=-0.018):
    d, *_ = text_path(FONT, label, size, size * tracking, style)
    pen = BoundsPen(None)
    parse_path(d, pen)
    if not pen.bounds:
        return ""
    x0, y0, x1, y1 = pen.bounds
    scale = min(1, width / (x1 - x0), 66 / (y1 - y0))
    tx = x - scale * (x0 + x1) / 2
    ty = y - scale * (y0 + y1) / 2
    return f'<path transform="translate({tx:.2f} {ty:.2f}) scale({scale:.5f})" fill="{ink}" d="{d}"/>'


def role_lines(role, colors):
    if not role:
        return '<path d="M173 287H673M173 320H673" stroke="currentColor" opacity=".45"/>'
    # Find the narrowest measure giving the same number of lines, to balance the label.
    runs = NP.spans(role)
    for size in range(32, 8, -1):
        lines = rich_lines(runs, FACES, size, 646, WEIGHTS)
        if len(lines) * size * 1.08 <= 76:
            break
    if len(lines) > 1:
        for width in range(640, 310, -10):
            trial = rich_lines(runs, FACES, size, width, WEIGHTS)
            if len(trial) > len(lines):
                break
            lines = trial
    out = []
    for i, (line, w) in enumerate(lines):
        paths, _ = rich_path(line, FACES, size, WEIGHTS, {True: colors["accent"]})
        y = 295 + size * (.33 + (i - (len(lines) - 1) / 2) * 1.1)
        scale = min(1, 646 / w)
        out.append(f'<g transform="translate({423-w*scale/2:.2f} {y:.2f}) scale({scale:.4f} 1)">'
                   f'{paths}</g>')
    if max((w for _, w in lines), default=0) < 510:
        out += [
            '<g fill="none" stroke="currentColor" stroke-width="2.4">'
            '<circle cx="117" cy="289" r="10"/><circle cx="130" cy="289" r="10"/></g>',
            print_line("STEREO", 124, 310, 11, 52, colors["ink"], tracking=.06),
            '<path d="M703 280v18l12-9Zm13 0v18l12-9Zm13 0v18l12-9Z"/>',
            print_line("TYPE I", 722, 310, 11, 51, colors["ink"], tracking=.06),
        ]
    return "".join(out)


def grain():
    rng = Random(132)
    tile = Image.frombytes("L", (80, 80), bytes(rng.randrange(256) for _ in range(6400)))
    data = BytesIO()
    tile.save(data, "PNG")
    return ('<pattern id="grain" width="80" height="80" patternUnits="userSpaceOnUse">'
            '<image width="80" height="80" href="data:image/png;base64,'
            + b64encode(data.getvalue()).decode() + '"/></pattern>')


def hardware(c):
    return "".join([
        gradient("resin", c["resin"], True),
        gradient("edge", c["edge"]),
        gradient("ramp", (c["resin"][1], c["resin"][0], c["resin"][1], c["resin"][2],
                          c["resin"][1], c["resin"][3]), True),
        gradient("bevel", ("#05060a", "#333439", "#999998")),
        gradient("steel", ("#6c6a64", "#edeadf", "#656461", "#e8e6de", "#6f6f69"), True),
        gradient("paper", c["paper"], True),
        gradient("nylon", ("#b7b8aa", "#fffcef", "#fff8d9", "#b9b6a5")),
        gradient("film", ("#251c16", "#3c312e", "#140f11", "#544546", "#160f0e"), True),
        gradient("back", ("#3d3d40", "#b9b7af", "#ece4d0", "#d7d3c9", "#8a8985")),
        gradient("housing", ("#3c3b3d", "#222327", "#131416"), True),
        '<radialGradient id="recess" cx=".52" cy=".56" r=".55">'
        '<stop offset=".72" stop-color="black" stop-opacity="0"/>'
        '<stop offset="1" stop-color="black" stop-opacity=".93"/></radialGradient>',
        '<linearGradient id="softbox" x1="0" y1="0" x2=".8" y2=".5">'
        '<stop offset="0" stop-color="white" stop-opacity=".34"/>'
        '<stop offset=".75" stop-color="white" stop-opacity="0"/></linearGradient>',
        '<filter id="shadow" color-interpolation-filters="sRGB"><feGaussianBlur stdDeviation="4"/></filter>',
        grain(),
        '<pattern id="ribs" width="4" height="4" patternUnits="userSpaceOnUse">'
        '<path stroke="white" opacity=".21" d="M0 1H4"/><path stroke="#000" opacity=".43" d="M0 2.7H4"/>'
        '</pattern>',
        '<g id="screw">',
        circle(0, 0, 15, "url(#resin)"),
        circle(0, 0, 13, "url(#bevel)", 'stroke="black" stroke-opacity=".55"'),
        circle(0, 0, 11.5, "#06070a"),
        circle(0, 0, 9, "url(#steel)"),
        circle(0, 0, 7.5, "url(#steel)", 'transform="rotate(163)"'),
        '<path stroke="#efefea" opacity=".66" stroke-width="3" d="M-6 1H6M0-5V7"/>'
        '<path fill="#111110" d="M-6-1.5H-2L-1.5-6H1.5L2-1.5H6V1.5H2L1.5 6H-1.5L-2 1.5H-6Z"/></g>',
        '<g id="capstan">',
        circle(0, 0, 17, "url(#edge)"),
        circle(0, 0, 16.2, "url(#bevel)"),
        circle(0, 0, 14, "url(#resin)"),
        circle(0, 0, 12, "#080809"),
        '</g>',
    ])


def shell(c):
    ramp = "M135 452L159 366Q161 359 168 359H678Q685 359 687 366L711 452Z"
    ribs = "".join(f"M{423+8*i} 424v19" for i in range(-8, 9))
    parts = [
        rect(40, 13, 766, 444, 24, "#000", 'filter="url(#shadow)" opacity=".42"'),
        rect(39, 5, 768, 451, 24, "url(#edge)", 'stroke="#131412" stroke-width="1"'),
        rect(42, 8, 762, 442, 21, "url(#resin)"),
        rect(44, 10, 758, 437, 19, "url(#grain)", 'opacity=".07"'),
        rect(45, 12, 756, 435, 18, "url(#ribs)", 'opacity=".54"'),
        rect(45, 12, 756, 435, 18, "none", 'stroke="#000" stroke-opacity=".35"'),
        rect(66, 28, 714, 322, 21, "url(#bevel)"),
        rect(68, 31, 710, 316, 19, "url(#resin)"),
        f'<path d="{ramp}" stroke="#000" stroke-opacity=".55" stroke-width="9" '
        'transform="translate(2 1)" stroke-linejoin="round"/>',
        f'<path d="{ramp}" fill="url(#ramp)" stroke="url(#edge)" stroke-width="5"/>',
        f'<path d="{ramp}" fill="url(#grain)" opacity=".07"/>',
        '<path stroke="black" opacity=".40" d="M144 450L168 367H678L702 450" fill="none"/>',
        '<path stroke="white" opacity=".33" d="M145 451L169 368H677L701 451" fill="none"/>',
        rect(346, 418, 154, 30, 4, "url(#bevel)"),
        rect(347, 420, 152, 27, 3, "url(#resin)"),
        f'<path d="{ribs}" stroke="black" stroke-width="3" opacity=".38"/>',
        f'<path d="{ribs}" stroke="white" transform="translate(1.5 0)" opacity=".32"/>',
    ]
    for x in (93, 753):
        parts += [
            circle(x, 384, 24, "url(#resin)"),
            circle(x, 384, 20, "url(#bevel)"),
            circle(x, 384, 18, "url(#resin)"),
            circle(x, 384, 7, "url(#edge)"),
            circle(x, 384, 6, "url(#resin)"),
        ]
    for x in (94, 654):
        parts.append(rect(x, 9, 98, 7, 2, "url(#bevel)"))
        parts.append(rect(x+2, 10, 94, 4, 1, "url(#resin)"))
    for x in (223, 623):
        parts.append(f'<use href="#capstan" x="{x}" y="417"/>')
    for x in (300, 546):
        parts.append(rect(x-16, 390, 32, 36, 10, "url(#bevel)"))
        parts.append(rect(x-14, 392, 28, 32, 8, "url(#resin)"))
        parts.append(rect(x-12, 394, 24, 28, 7, "#08090a"))
    for x, y, angle in [(63, 29, 24), (783, 29, 65), (63, 426, 47), (783, 426, 7), (423, 392, 15)]:
        parts.append(f'<use href="#screw" transform="translate({x} {y}) rotate({angle})"/>')
    return "".join(parts)


def sticker(cfg, c):
    parts = [
        rect(76, 39, 694, 303, 14, "#000", 'opacity=".5"'),
        rect(76, 37, 694, 303, 14, "url(#paper)"),
        print_line(cfg["name"], 423, 82, 85, 638, c["ink"]),
        role_lines(cfg["role"], c),
    ]
    for i, color in enumerate(c["stripes"]):
        parts.append(rect(76, 138 + i*21, 694, 21.3, 0, color))
    parts += [
        rect(104, 158, 66, 66, 5, c["ink"]),
        print_line("A", 137, 191, 64, 55, c["paper"][0]),
        print_line("60", 709, 191, 60, 87, c["ink"]),
        '<path d="M671 160H747M671 222H747" stroke="currentColor" stroke-width="3"/>',
        rect(76, 37, 694, 303, 14, "url(#grain)", 'opacity=".05"'),
    ]
    return "".join(parts)


def winding():
    # At constant tape speed the wound area changes linearly, so radius ~ sqrt(area).
    # Integrating angular velocity (speed / radius) gives angle proportional to radius change.
    times = [(80*i/16, i/16) for i in range(17)] + [(82+16*i/16, 1-i/16) for i in range(17)]
    css = []
    for i, (a, b) in enumerate((ROLLS, ROLLS[::-1])):
        for part in ("roll", "hub"):
            selector = f"{part}{i}"
            keys = []
            for t, progress in times + [(100, 0)]:
                r = sqrt(a*a + (b*b-a*a)*progress)
                if part == "roll":
                    transform = f"scale({r/a:.5f})"
                else:
                    transform = f"rotate({-1080*(r-a)/(b-a):.2f}deg)"
                keys.append(f"{t:g}%{{transform:{transform}}}")
            css.append(f".{selector}{{animation:{selector} 14s linear infinite}}"
                       f"@keyframes {selector}{{{''.join(keys)}}}")
    return "".join(css) + "@media (prefers-reduced-motion:reduce){g{animation:none!important}}"


def spindle(i, c):
    parts = [
        f'<g transform="translate({HUBS[i]} {Y})">',
        circle(0, 0, 51, "url(#bevel)"),
        circle(0, 0, 49, "#090909"),
        circle(0, 0, 45, "url(#nylon)"),
        circle(0, 0, 34, "#0a0a0d", 'stroke="#e2decb" stroke-width="2"'),
        f'<g class="hub{i}">',
    ]
    for k in range(6):
        parts += [
            f'<g transform="rotate({k*60})">',
            '<path d="M-8-35H8L7-23Q7-21 5-21H-5Q-7-21-7-23Z" fill="#b4ad9b"/>',
            '<path d="M-7-36H7L6-24Q6-23 5-23H-5Q-6-23-6-24Z" fill="#f8f5e5"/>',
            circle(0, -39, 2.5, "#817d75"),
            circle(0, -39, 1.8, "#fffcf1"),
            '</g>',
        ]
    parts += [
        circle(19.5, -34, 3.8, c["stripes"][1]),
        '</g>',
        circle(0, 0, 48, "url(#recess)"),
        '</g>',
    ]
    return "".join(parts)


def window(c):
    parts = [
        rect(195, 125, 456, 132, 62, "url(#paper)"),
        rect(201, 131, 444, 120, 57, "url(#bevel)"),
        rect(204, 134, 438, 114, 54, "url(#resin)"),
        rect(207, 137, 432, 108, 52, "url(#housing)"),
        rect(207, 137, 432, 108, 52, "url(#grain)", 'opacity=".04"'),
        '<clipPath id="glass">',
        rect(339, 151, 168, 80, 8, "white"),
        '</clipPath><g clip-path="url(#glass)">',
        rect(339, 151, 168, 80, 8, "url(#back)"),
    ]
    for i, (x, r) in enumerate(zip(HUBS, ROLLS)):
        parts += [
            f'<g transform="translate({x} {Y})"><g class="roll{i}">',
            circle(0, 0, r, "url(#film)", 'stroke="black" stroke-width="2"'),
            *[circle(0, 0, f"{r*j/40:.2f}", "none", 'stroke="#dac7b1" stroke-width=".6" stroke-opacity=".18"')
              for j in range(17, 40)],
            '</g></g>',
        ]
    parts += [
        rect(339, 151, 168, 80, 8, "url(#softbox)"),
        '<path d="M366 151H399L359 231H326ZM412 151H420L380 231H372Z" fill="white" opacity=".13"/>',
        '<path d="M343 228H503" stroke="#efeae6" stroke-width="2" opacity=".5"/>',
        rect(339, 151, 168, 80, 8, "none", 'stroke="#0a0a0b" stroke-width="6"'),
        '</g>',
    ]
    ticks = "".join(f"M{423+14*i} 140v{8 if i%5==0 else 4}" for i in range(-5, 6))
    parts.append(f'<path d="{ticks}" stroke="#fff" stroke-width="1.5"/>')
    for i in range(2):
        parts.append(spindle(i, c))
    return "".join(parts)


def banner(cfg, c):
    title = NP.esc(" — ".join(filter(None, (cfg["name"], NP.plain(cfg["role"])))))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {W} {H}" '
            f'role="img" aria-label="{title}" color="{c["ink"]}" fill="currentColor"><title>{title}</title>'
            f'<defs>{hardware(c)}</defs><style>{winding()}</style>'
            f'{shell(c)}{sticker(cfg, c)}{window(c)}</svg>')


def link_svg(c, label, i):
    font = {"wght": 710, "opsz": 18}
    text = label.upper()
    size, tracking = 13.5, .25
    length = measure(FONT, text, size, tracking, font)
    width = min(300, max(62, ceil(1.3 * length) + 38))
    i %= len(c["keys"])
    ink = "#fffaf2" if i < 2 else c["ink"]
    play = max(13, (width - length) / 2 - 9)
    return "".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="44" '
        f'viewBox="0 0 {width} 44" role="img" aria-label="{NP.esc(label)}">',
        '<defs><linearGradient id="key" x2="0" y2="1">'
        '<stop offset="0" stop-color="#fff" stop-opacity=".55"/>'
        '<stop offset=".1" stop-color="#fff" stop-opacity=".08"/>'
        '<stop offset=".65" stop-opacity="0"/>'
        '<stop offset="1" stop-opacity=".14"/></linearGradient></defs>',
        rect(1, 1, width-2, 42, 5, c["keys"][i], 'stroke="#19191b"'),
        rect(1, 1, width-2, 42, 5, "#161315", 'opacity=".52"'),
        rect(2, 2, width-4, 35, 4, c["keys"][i]),
        rect(2, 2, width-4, 35, 4, "url(#key)"),
        f'<path d="M{play:.1f} 13l10 6-10 6Z" fill="{ink}"/>',
        print_line(text, width/2 + 10, 19.5, size, width-40, ink, font, tracking/size),
        "</svg>",
    ])


def main():
    cfg = NP.config()
    for theme, colors in THEMES.items():
        NP.write(theme, banner(cfg, colors))
        for i, link in enumerate(cfg["links"]):
            NP.write_link(i, theme, link_svg(colors, link["label"], i))


if __name__ == "__main__":
    main()
