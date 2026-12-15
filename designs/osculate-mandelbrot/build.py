"""Kissing Circles · Mandelbrot: the name beside an endless dive into a spiral of the Mandelbrot set.

The art is one ring of the set around a Misiurewicz point (see ring.py), embedded as WebP mip levels and
repeated inwards with <use>. A CSS animation zooms and turns the whole stack by exactly one ring every LOOP
seconds, so every copy lands on the next one and the dive never ends. The dots on the i's and in the buttons
are small Mandelbrot sets made of the same glass.
"""

import base64
import cmath
import math
import re
import unicodedata

import nameplate as NP
import ring as RING
from nptext import fit, measure, rich_lines, rich_path, text_path


WIDTH, HEIGHT = 846, 412
FONT = NP.font("Geist", "Geist[wght].ttf")
DISPLAY = NP.font("BricolageGrotesque", "BricolageGrotesque.ttf")
FONTS = {False: FONT, True: FONT}
WEIGHTS = {False: {"wght": 460}, True: {"wght": 650}}
CENTER = (655, 207)
DENSITY = 2.0               # ring px per banner px: one per device px on a 2x screen, where the ring is largest
SUPERSAMPLE = 2             # samples per ring px, in each direction
LOOP = 3                    # seconds per ring; much shorter loops play in slow motion in Safari
QUALITY = (70, 60)          # WebP quality of the first mip level, and of the smaller ones

THEMES = {
    "dark": dict(bg="#09141e", ground="#01070e", ink="#f3fbff", text="#c8d7e3",
                 accent="#f9c784", border="#385064", key="#101f2e",
                 arms=("gold", "sea", "milk"), glow=.3, shadow=0),
    "light": dict(bg="#f4f2ed", ground="#e0ddd8", ink="#102436", text="#304960",
                  accent="#9e4210", border="#aac1cb", key="#f1f5f7",
                  arms=("gold", "sea", "blue"), glow=0, shadow=.25),
}


def gradient(kind, name, attrs, stops):
    return (f'<{kind}Gradient id="{name}" {attrs}>'
            + "".join(f'<stop offset="{position}" stop-color="{color}" stop-opacity="{opacity}"/>'
                      for position, color, opacity in stops)
            + f'</{kind}Gradient>')


def pearls(materials=None):
    return "".join(
        gradient("radial", name, 'cx=".5" cy=".5" r=".5" fx=".29" fy=".22"',
                 [(pos, col, 1) for pos, col in zip(RING.STOPS, colors)])
        for name, colors in RING.MATERIALS.items() if not materials or name in materials
    ) + gradient("linear", "shine", 'x1="0" x2=".25" y2="1"',
                 [(0, "#fff", .85), (.38, "#fff", .21), (1, "#fff", 0)]) + (
        '<g id="gleam">'
        '<path d="M-90-20C-62-111 47-109 82-34Q60-65 18-55C-32-41-15-10-90-20" fill="url(#shine)" opacity=".67"/>'
        '<ellipse transform="translate(-51 -59) rotate(-40)" rx="14" ry="5" fill="#fff" opacity=".88"/>'
        '<circle cx="-68" cy="-42" r="3.5" fill="#fff" opacity=".72"/>'
        '<path d="M90-16Q102 80-25 92Q67 81 90-16" fill="#fff" opacity=".21"/>'
        '</g>')


def bulbs():
    """The Mandelbrot set as kissing pearls: the main cardioid, the period-2 disc and the largest bulbs."""
    cardioid = [cmath.exp(1j * t) / 2 - cmath.exp(2j * t) / 4 for t in (i * math.pi / 32 for i in range(64))]
    discs = [(-1, .25), (-1.3107, .0607)]
    for p, q in ((1, 3), (1, 4), (1, 5), (2, 5)):
        t = 2 * math.pi * p / q
        root = cmath.exp(1j * t) / 2 - cmath.exp(2j * t) / 4
        normal = cmath.exp(1j * t) * (1 - cmath.exp(1j * t))
        r = math.sin(math.pi * p / q) / q**2
        centre = root + r * normal / abs(normal)
        discs += [(centre, r), (centre.conjugate(), r)]
    return cardioid, discs


CARDIOID, DISCS = bulbs()


def mandel_pearl(center, k, material, room=math.inf):
    """A small Mandelbrot set made of pearls, drawn at k px per unit of c, with its main cardioid centred on
    `center`. The period-2 disc and the antenna reach left of it, as far as `room` px allows."""
    x0 = center.real + .25 * k
    y0 = center.imag

    def pt(z):
        return f"{x0 + z.real * k:.2f} {y0 - z.imag * k:.2f}"

    reach = room / k - .25          # the leftmost c that fits
    out = []
    if reach > 1.45:
        # The antenna along the real axis, out to the tip at -2.
        tip = max(-2, -reach)
        out.append(f'<path d="M{pt(complex(-1.24, .016))}L{pt(complex(tip, 0))}L{pt(complex(-1.24, -.016))}Z" '
                   f'fill="url(#{material})"/>')
    out.append(f'<path d="M{" ".join(pt(z) for z in CARDIOID)}Z" fill="url(#{material})"/>')
    for c, r in DISCS:
        if r * k >= .35 and c.real - r >= -reach:
            out.append(f'<circle cx="{x0 + c.real * k:.2f}" cy="{y0 - c.imag * k:.2f}" r="{r * k:.2f}" '
                       f'fill="url(#{material})"/>')
    # The gleam of a pearl, on the cardioid and the period-2 disc.
    for c, r in ((complex(-.2, 0), .55), (complex(-1, 0), .25)):
        if k > 5 and c.real - r >= -reach:
            out.append(f'<use href="#gleam" transform="translate({x0 + c.real * k:.2f} {y0 - c.imag * k:.2f}) '
                       f'scale({r * k / 100:.4f})"/>')
    return "".join(out)


def outline(d):
    """The polyline through every point of an absolute SVG path (curves by their control points)."""
    out, x, y = [], 0.0, 0.0
    for cmd, args in re.findall(r"([MLHVQCZ])([^MLHVQCZ]*)", d):
        v = [float(t) for t in re.findall(r"-?\d*\.?\d+(?:e-?\d+)?", args)]
        if cmd == "M":
            out.append(None)
        if cmd == "H":
            v = [(t, y) for t in v]
        elif cmd == "V":
            v = [(x, t) for t in v]
        else:
            v = list(zip(v[::2], v[1::2]))
        for x, y in v:
            out.append((x, y))
    return out


def room_left(points, cx, top, bottom):
    """How far left of cx the band top..bottom (y) is free of ink."""
    edge = -math.inf
    for a, b in zip(points, points[1:]):
        if a and b and min(a[1], b[1]) <= bottom and max(a[1], b[1]) >= top:
            for x in (a[0], b[0]):
                if x < cx - 1e-6:
                    edge = max(edge, x)
    return cx - edge


def image(i, rgba):
    size = rgba.shape[0] / DENSITY * 2 ** i
    data = base64.b64encode(RING.webp(rgba, QUALITY[i > 0])).decode()
    return (f'<image id="m{i}" x="{-size / 2:.3f}" y="{-size / 2:.3f}" width="{size:.3f}" height="{size:.3f}" '
            f'href="data:image/webp;base64,{data}"/>')


def drawing(levels):
    """The ring repeated inwards. Copy k is shrunk by |ZOOM|^k, so it can use a smaller mip level. During one
    loop each copy grows into the place of the one outside it; when that place uses a sharper level, the sharper
    level fades in on top, so nothing changes at the seam."""
    scale, turn = abs(RING.ZOOM), -math.degrees(cmath.phase(RING.ZOOM))

    def level(k):
        return min(len(levels) - 1, max(0, int(k * math.log(scale) / math.log(2))))

    # Copies smaller than the opaque centre of the depth fade (5 px) are left out.
    count = int(math.log(RING.R * scale / 5) / math.log(scale)) + 1
    copies = []
    for k in range(count):
        at = f'transform="rotate({-k * turn:.3f}) scale({scale ** -k:.6f})"'
        copies.append(f'<use href="#m{level(k)}" {at}/>')
        if level(k - 1) < level(k):
            copies.append(f'<use class="sharpen" href="#m{level(k - 1)}" {at} opacity="0"/>')
    return "".join(copies)


def styles():
    scale, turn = abs(RING.ZOOM), -math.degrees(cmath.phase(RING.ZOOM))
    zoom = "".join(
        f"{i * 5}%{{transform:rotate({turn * i / 20:.4f}deg) scale({scale ** (i / 20):.6f})}}"
        for i in range(21)
    )
    return f"""
    @keyframes dive{{{zoom}}}
    @keyframes sharpen{{from{{opacity:0}}to{{opacity:1}}}}
    #spiral{{animation:dive {LOOP}s linear infinite}}
    .sharpen{{animation:sharpen {LOOP}s linear infinite}}
    .mobile{{visibility:hidden}}
    @media(max-width:510px){{.desktop{{visibility:hidden}} .mobile{{visibility:visible}}}}
    @media(prefers-reduced-motion:reduce){{#spiral,.sharpen{{animation:none}}}}
    """


def compact(path):
    return re.sub(r"\d+\.\d+", lambda m: f"{float(m[0]):.1f}".removesuffix(".0"), path)


def role_lines(text, mobile):
    width, size, count = (422, 33, 4) if mobile else (400, 24, 3)
    # Keep short emphatic phrases together instead of breaking on the last word.
    runs = [(s.replace(" ", "\u00a0") if e and measure(FONT, s, size, 0, WEIGHTS[e]) <= width else s, e)
            for s, e in NP.spans(text)]
    while size > 12:
        lines = rich_lines(runs, FONTS, size, width, WEIGHTS)
        if len(lines) <= count and all(w <= width for _, w in lines):
            return size, lines
        size -= 1
    lines = rich_lines(runs, FONTS, size, width, WEIGHTS)
    scale = min(1, count / len(lines), width / max(w for _, w in lines))
    return size * scale, lines


def typography(cfg, theme, mobile=False):
    name_lines = NP.split_two(unicodedata.normalize("NFC", cfg["name"]))
    weight = {"wght": 695}
    tracking = -.006
    width = max(measure(DISPLAY, s, 1, tracking, weight) for s in name_lines)
    size = min(108, (410 if mobile else 380) / max(.1, width))
    step = size * .94
    start = 27 if mobile else 42
    gap = 32
    role_size, lines = role_lines(cfg["role"], mobile)
    h = size * .73 + step * (len(name_lines) - 1)
    if lines:
        h += gap + role_size * (len(lines) * 1.22 - .28)
    base = (HEIGHT - h) / 2 + size * .73
    parts = []
    for i, line in enumerate(name_lines):
        s = line.replace("i", "ı")
        d, _, _, _ = text_path(DISPLAY, s, size, tracking * size, weight)
        parts.append(f'<g transform="translate({start-4} {base + step*i:.2f})"><path fill="{theme["ink"]}" d="{compact(d)}"/>')
        ink = outline(d)
        k = .125 * size
        for j, ch in enumerate(line):
            if ch == "i":
                end = measure(DISPLAY, s[:j+1], size, tracking * size, weight)
                x = end - .5 * measure(DISPLAY, "ı", size, 0, weight)
                room = room_left(ink, x, -.65 * size - .8 * k, -.65 * size + .8 * k) - .04 * size
                parts.append(mandel_pearl(complex(x, -.65*size), k, theme["arms"][i % 2], room))
        parts.append("</g>")
    base += step * (len(name_lines) - 1) + gap + .73 * role_size
    for i, (line, _) in enumerate(lines):
        body, _ = rich_path(line, FONTS, role_size, WEIGHTS, {False: theme["text"], True: theme["accent"]})
        parts.append(f'<g transform="translate({start} {base + role_size * 1.22*i:.2f})">{compact(body)}</g>')
    css = "mobile" if mobile else "desktop"
    return f'<g class="{css}">{"".join(parts)}</g>'


def banner(cfg, theme, levels):
    label = NP.esc(". ".join(filter(None, (cfg["name"], NP.plain(cfg["role"])))))
    screen = gradient("linear", "wash", "", [(.475, theme["bg"], 1), (.523, theme["bg"], .96),
                                             (.565, theme["bg"], .75), (.61, theme["bg"], .35),
                                             (.657, theme["bg"], .08), (.7, theme["bg"], 0)])
    depth = gradient("radial", "depth", f'gradientUnits="userSpaceOnUse" cx="{CENTER[0]}" cy="{CENTER[1]}" r="116"',
                     [(.045, theme["ground"], 1), (.35, theme["ground"], .43), (1, theme["ground"], 0)])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" height="{HEIGHT}" viewBox="0 0 {WIDTH} {HEIGHT}" '
        f'role="img" aria-label="{label}"><title>{label}</title>'
        f'<style>{styles()}</style><defs>{pearls()}{"".join(image(i, l) for i, l in enumerate(levels))}{screen}{depth}'
        f'<clipPath id="frame"><rect width="{WIDTH}" height="{HEIGHT}" rx="22"/></clipPath>'
        f'</defs><g clip-path="url(#frame)">'
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="{theme["ground"]}"/>'
        f'<g transform="translate({CENTER[0]} {CENTER[1]})"><g id="spiral">{drawing(levels)}</g></g>'
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="url(#depth)"/>'
        f'<rect width="{WIDTH}" height="{HEIGHT}" fill="url(#wash)"/>'
        f'{typography(cfg, theme)}{typography(cfg, theme, True)}</g></svg>'
    )


def button(label, theme, color):
    weight = {"wght": 580}
    size = fit(FONT, label, 14, 236, variations=weight)
    path, width, _, _ = text_path(FONT, label, size, variations=weight)
    w = math.ceil(width + 52)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="48" viewBox="0 0 {w} 48" '
        f'role="img" aria-label="{NP.esc(label)}">'
        f'<rect x="1.5" y="8.5" rx="18" width="{w-3}" height="36" stroke="{theme["border"]}" fill="{theme["key"]}"/>'
        f'<defs>{pearls([color])}</defs>{mandel_pearl(complex(22, 26.5), 8.5, color)}'
        f'<path transform="translate(34 {26+size*.35:.2f})" fill="{theme["ink"]}" d="{compact(path)}"/></svg>'
    )


def main():
    cfg = NP.config()
    de = RING.distances(DENSITY * SUPERSAMPLE)
    for name, colors in THEMES.items():
        levels = RING.ring(de, SUPERSAMPLE, DENSITY, colors["ground"], colors["arms"], colors["glow"], colors["shadow"])
        NP.write(name, banner(cfg, colors, levels))
        for i, link in enumerate(cfg["links"]):
            NP.write_link(i, name, button(link["label"], colors, colors["arms"][i % 3]))


if __name__ == "__main__":
    main()
