"""Solder Mask: a name routed as the exposed copper of an expansion card."""
import base64
import io
import math
import random
import re

from PIL import Image

import nameplate as NP
from nptext import fit, rich_lines, rich_path, text_path


FONT = NP.font("Geist", "Geist[wght].ttf")
WEIGHT = {"wght": 650}
GOLD = "url(#gold)"
SILVER = "url(#tin)"
W, H = 846, 462

# Polylines on the 12-unit-high routing grid; semicolons start a new branch.
ALPHABET = {
    "A": "0,12 0,3 3,0 5,0 8,3 8,12;0,7 8,7",
    "B": "0,0 6,0 8,2 8,4 6,6 0,6;6,6 8,8 8,10 6,12 0,12 0,0",
    "C": "8,10 6,12 2,12 0,10 0,2 2,0 6,0 8,2",
    "D": "0,0 5,0 8,3 8,9 5,12 0,12 0,0",
    "E": "8,0 0,0 0,12 8,12;0,6 6,6",
    "F": "8,0 0,0 0,12;0,6 6,6",
    "G": "8,2 6,0 2,0 0,2 0,10 2,12 6,12 8,10 8,7 5,7",
    "H": "0,0 0,12;0,6 8,6;8,0 8,12",
    "I": "0,0 6,0;3,0 3,12;0,12 6,12",
    "J": "1,0 8,0 8,10 6,12 2,12 0,10 0,8",
    "K": "0,0 0,12;0,7 1,7 8,0;3,5 8,10 8,12",
    "L": "0,0 0,12 8,12",
    "M": "0,12 0,0 5,5 10,0 10,12",
    "N": "0,12 0,0;0,2 8,10;8,0 8,12",
    "O": "2,0 6,0 8,2 8,10 6,12 2,12 0,10 0,2 2,0",
    "P": "0,12 0,0 6,0 8,2 8,5 6,7 0,7",
    "Q": "2,0 6,0 8,2 8,10 6,12 2,12 0,10 0,2 2,0;5,9 8,12",
    "R": "0,12 0,0 6,0 8,2 8,5 6,7 0,7;4,7 8,11 8,12",
    "S": "8,2 6,0 2,0 0,2 0,4 2,6 6,6 8,8 8,10 6,12 2,12 0,10",
    "T": "0,0 8,0;4,0 4,12",
    "U": "0,0 0,10 2,12 6,12 8,10 8,0",
    "V": "0,0 0,8 4,12 8,8 8,0",
    "W": "0,0 0,12 5,7 10,12 10,0",
    "X": "0,0 0,2 8,10 8,12;8,0 8,2 0,10 0,12",
    "Y": "0,0 0,2 4,6 8,2 8,0;4,6 4,12",
    "Z": "0,0 8,0 8,2 0,10 0,12 8,12",
    "-": "0,6 5,6",
    "'": "0,2 1,1 1,0",
    ".": "0,11 0,12",
    " ": "",
}

THEMES = {
    "dark": dict(mask=("#16654e", "#0b382e", "#001f1c"), edge="#002519",
                 track="#297353", silk="#effbe8", drill="#0d1117", highlight="#93fbd3",
                 pulse="#ffd948", foil=("#ffde74", "#fff0a1", "#e4af3e", "#f3bf58", "#ffd975")),
    "light": dict(mask=("#2e64a1", "#1f4285", "#111f49"), edge="#061c47",
                  track="#4375ae", silk="#effaff", drill="#ffffff", highlight="#a4f1ff",
                  pulse="#5dfeff", foil=("#ffcf7a", "#fff5bd", "#da944d", "#eab66a", "#fdd587")),
}


def num(v):
    return f"{v:.1f}".removesuffix(".0")


def line(points):
    return "M" + " ".join(f"{num(x)},{num(y)}" for x, y in points)


def grad(name, colours, angle="vertical"):
    axes = {"vertical": 'x2="0" y2="1"', "horizontal": 'x2="1" y2="0"', "diagonal": 'x2=".8" y2="1"'}
    stops = "".join(f'<stop offset="{i/(len(colours)-1):.3f}" stop-color="{c}"/>'
                    for i, c in enumerate(colours))
    return f'<linearGradient id="{name}" {axes[angle]}>{stops}</linearGradient>'


def rect(x, y, w, h, paint, r=0, extra=""):
    return (f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" '
            f'rx="{num(r)}" fill="{paint}"{extra}/>')


def dot(x, y, r, paint, extra=""):
    return f'<circle cx="{num(x)}" cy="{num(y)}" r="{num(r)}" fill="{paint}"{extra}/>'


def use(name, x=0, y=0, extra=""):
    return f'<use href="#{name}" x="{num(x)}" y="{num(y)}"{extra}/>'


def group(body, x=0, y=0, extra=""):
    return f'<g transform="translate({num(x)} {num(y)})"{extra}>{body}</g>'


def grain():
    """A small, repeated matte surface keeps the copper and resin from looking flat."""
    rng = random.Random(131)
    tile = Image.frombytes("L", (84, 84), bytes(rng.randrange(256) for _ in range(84**2)))
    buf = io.BytesIO()
    tile.save(buf, format="PNG")
    data = base64.b64encode(buf.getvalue()).decode()
    return ('<pattern id="grain" patternUnits="userSpaceOnUse" width="84" height="84">'
            f'<image width="84" height="84" href="data:image/png;base64,{data}"/></pattern>')


def defs(c):
    return "".join([
        grad("mask", c["mask"], "diagonal"), grad("foil", c["foil"], "diagonal"),
        grad("gold", ("#e9ab42", "#fff2a0", "#e8a438", "#ffdf78", "#cb7c24"), "diagonal"),
        grad("tin", ("#696362", "#eae3cf", "#858988", "#555d5e", "#dadad0"), "horizontal"),
        grad("chip", ("#525556", "#292c2c", "#171b1c"), "diagonal"),
        grad("ceramic", ("#eed8a1", "#a68b5b", "#6c5136")),
        grad("contact", ("#bc6b1e", "#f4b94c", "#ffea84", "#d59330", "#fff099")),
        '<radialGradient id="halo"><stop stop-color="#ffffec"/>'
        f'<stop offset=".24" stop-color="{c["pulse"]}" stop-opacity=".75"/>'
        f'<stop offset="1" stop-color="{c["pulse"]}" stop-opacity="0"/></radialGradient>',
        grain(),
        '<g id="via">', dot(0, 0, 3.6, "#041e18"), dot(0, 0, 2.7, GOLD), dot(0, 0, 1.55, "#061712"), '</g>',
        '<g id="port">', dot(0, 0, 5.7, c["edge"]), dot(0, 0, 5, GOLD),
        dot(0, 0, 3, "#594522"), dot(0, .9, 2.5, c["drill"]), '</g>',
        '<g id="mount">', dot(0, 0, 17, "none", f' stroke="{c["silk"]}" stroke-width="1"'),
        dot(0, 0, 14, GOLD), dot(0, 0, 9.5, "#775129"), dot(0, 1.5, 9, c["drill"]), '</g>',
        '<g id="pad">', dot(0, 0, 1.13, "url(#foil)"), dot(0, 0, .58, "#755b39"),
        dot(0, .1, .48, "#101811"), '</g>',
        '<g id="cap">', rect(-10, -4, 21, 10, "#001a14", 2, ' opacity=".7"'),
        rect(-10, -4.5, 20, 9, SILVER, 1.8), rect(-5.8, -4, 11.6, 8, "url(#ceramic)", .9), '</g>',
        '<g id="pin">', rect(-2.4, -10, 4.8, 20, "#072822", 1), rect(-2, -9, 4, 19, SILVER, .9),
        rect(-1.6, -5.8, 3.2, 2.7, "#f9f9ef", .4), '</g>',
        '<g id="lamp">', rect(-5.2, -10, 10.4, 21, "#020d0d", 2),
        rect(-4.8, -9.3, 9.6, 18.6, SILVER, 2), rect(-4.8, -6.1, 9.6, 12.2, "#d5d8c3", 1),
        rect(-3.1, -4.9, 6.2, 9.8, c["pulse"], 2), rect(-2.4, -4, 4.8, 8, "#071320", 1, ' opacity=".55"'), '</g>',
        '<g id="lit">', dot(0, 0, 28, "url(#halo)"),
        rect(-4.2, -5.8, 8.4, 11.6, "#fffff3", 1.5), '</g>',
    ])


BOARD = ("M24 5H822Q839 5 839 22V392Q839 408 822 408H739L733 414V448L728 453H305L300 "
         "448V424Q296 420 292 424V448L287 453H118L113 448V414L107 408H24Q7 408 7 392V22Q7 5 24 5Z")


def board(c):
    out = [
        f'<path d="{BOARD}" fill="{c["edge"]}" transform="translate(0 4)"/>',
        f'<path d="{BOARD}" fill="url(#mask)" stroke="{c["track"]}" stroke-width="1.6"/>',
        '<path d="M20 7H825M9 22V391" fill="none" stroke="#fff" stroke-width="1.5" opacity=".22"/>',
    ]
    for x in (34, 812):
        for y in (32, 381):
            out.append(use("mount", x, y))
    for x in [*range(121, 280, 14), *range(308, 722, 14)]:
        out.append(f'<path d="M{x} 451v-36l2-2h7l2 2v36Z" fill="url(#contact)"/>')
        bend = -4 if x < 425 else 4
        out.append(f'<path d="M{x+5.5} 414v-8l{bend} -4v-6" fill="none" stroke="{c["track"]}" stroke-width="3"/>')
        out.append(use("via", x+5.5+bend, 395))
    return "".join(out)


def controller(c):
    pins = "".join(use("pin", i*7-31.5, -45) for i in range(10))
    return (
        rect(-47, -47, 94, 94, "none", 2, f' stroke="{c["silk"]}" stroke-width="1"')
        + "".join(f'<g transform="rotate({angle})">{pins}</g>' for angle in (0, 90, 180, 270))
        + rect(-39, -37, 84, 85, "#020809", 4, ' opacity=".55"')
        + rect(-41, -41, 82, 82, "#080e0e", 3)
        + rect(-40, -40, 80, 79, "url(#chip)", 3)
        + rect(-37, -37, 74, 73, "url(#chip)", 2, ' stroke="#383d3e"')
        + dot(-29, -29, 4, "#777775") + dot(-29, -29.7, 4, "#191b1c")
        + '<path d="M-19 5l12-17M-10 5l12-17M-1 5l12-17M8 5l12-17" stroke="#6c7271" stroke-width="4"/>'
        + '<path d="M-19 13h38" stroke="#616564" stroke-dasharray="2 1 4 2 1 3"/>'
    )


def components(c, wide_role):
    out = []
    for flip in (False, True):
        parts = [group(controller(c), 82, 179)]
        tracks = []
        for i in range(10):
            y = 147.5 + i*7
            j, direction = (i, -1) if i < 5 else (9-i, 1)
            x = 31 - j*3.8
            end = 179+direction*(65+j*9)
            tracks.append(line([(36, y), (x+4, y), (x, y+direction*4), (x, end)]))
            parts.append(use("via", x, end))
            if j in (1, 3):
                tracks.append(line([(131, y), (146, y)]))
                parts.append(use("via", 146, y))
        for i in range(20):
            x = 76 + 15*i
            parts.append(use("port", x, 23))
        for i in range(3):
            x = 389 + i*11
            y = 32 - i*7
            tracks.append(line([(371, y), (x-4, y), (x, y+4)]))
            parts.append(use("via", x, y+4))
        parts.append(rect(66, 14, 305, 18, "none", 1, f' stroke="{c["silk"]}" opacity=".75"'))
        for i in range(6):
            parts.append(use("cap", 62, 57+i*11))
            parts.append(use("cap", 62, 245+i*11))
        for i in range(5):
            parts.append(use("port", 29, 288+i*15))
            parts.append(use("port", 44, 288+i*15))
        parts.append(rect(20, 280, 32, 77, "none", 1, f' stroke="{c["silk"]}" opacity=".8"'))
        for i in range(3 if wide_role else 4):
            x = 64 + 9*i
            y = 381+i*4 if wide_role else 369+i*6
            contact = 164.5-14*i
            tracks.append(line([(contact, 391), (contact-(391-y), y), (x, y)]))
            parts.append(use("via", x, y))
        for i in range(6):
            y = 59+11*i
            tracks.append(line([(54, y), (47, y), (42, y-5), (42, y-9)]))
        parts.append('<path d="M35 129h-7v7Z" fill="#fff" opacity=".8"/>')
        paths = (f'<path d="{"".join(tracks)}" fill="none" stroke="{c["track"]}" '
                 'stroke-width="2" stroke-linejoin="round"/>')
        tx = f'translate({W} 0) scale(-1 1)' if flip else 'translate(0 0)'
        out.append(f'<g transform="{tx}">{paths}{"".join(parts)}</g>')
        d = text_path(FONT, "U2" if flip else "U1", 12, variations=WEIGHT)[0]
        out.append(group(f'<path fill="{c["silk"]}" d="{d}"/>', 755 if flip else 75, 247))
    return "".join(out)


def glyph(char, marks):
    if char not in ALPHABET:
        path, w, _, _ = text_path(FONT, char, 16, variations={"wght": 800})
        return w, f'<path stroke="none" transform="translate(0 12)" d="{path}"/>', [(0, 0), (w, 12)]
    if char == " ":
        return 3, "", []
    strokes = [[tuple(map(int, p.split(","))) for p in part.split()] for part in ALPHABET[char].split(";")]
    points = [p for s in strokes for p in s]
    width = max(p[0] for p in points)
    x = width / 2
    if marks:
        if "diaeresis" in marks:
            strokes.extend([[(x-2, -3.2), (x-2, -3)], [(x+2, -3.2), (x+2, -3)]])
        elif "acute" in marks:
            strokes.append([(x-1, -2.6), (x+1, -4)])
        elif "grave" in marks:
            strokes.append([(x+1, -2.6), (x-1, -4)])
        elif "cedilla" in marks:
            strokes.append([(x, 12), (x+1, 14), (x-1, 15)])
        else:
            strokes.append([(x-2, -2.8), (x, -4), (x+2, -2.8)])
    body = f'<path fill="none" d="{"".join(map(line, strokes))}"/>'
    return width, body, points


def lettering(name):
    rows = []
    for text in NP.split_two(name.upper()):
        row = [glyph(letter, marks) for base, marks in NP.accents(text) for letter in base]
        rows.append(row)
    out = []
    for n, row in enumerate(rows):
        width = sum(g[0]+4 for g in row)-4
        sx = min(7.4, 510/max(1, width))
        sy = min(sx*1.38, 6.15)
        if len(rows) == 1:
            sy = min(sx*1.6, 9.5)
        x = (W - sx*width)/2
        y = (179 if len(rows) == 1 else (128 if not n else 228)) - 6*sy
        for w, body, points in row:
            if body:
                side = -1 if n == 0 else 1
                anchor = max(points, key=lambda p: (side*p[1], -abs(p[0]-w/2)))
                far_end = max(points, key=lambda p: math.dist(p, anchor))
                pads = [anchor, far_end] if math.dist(anchor, far_end) > 3 else [anchor]
                out.append(dict(body=body, x=x, y=y, sx=sx, sy=sy, pads=pads,
                                ax=x+anchor[0]*sx, ay=y+anchor[1]*sy, side=side))
            x += sx*(w+4)
    return out


def route_traces(letters):
    """Assign each half-row a fan of nested wire routes, working from the outside in."""
    for side in (-1, 1):
        for right in (False, True):
            bank = [g for g in letters if g["side"] == side and (g["ax"] > W/2) == right]
            if right:
                bank.reverse()
            for index, g in enumerate(bank):
                p = index/max(1, len(bank)-1)
                pin = 113.5-7*index if len(bank) <= 6 else 113.5-35*p
                x = W-g["ax"] if right else g["ax"]
                lane = 179 + side*(103+p*30)
                elbow = min(22, abs(lane-g["ay"])*.6)
                a = min(42, (x-elbow-pin)*.61)
                route = [(pin, 179+side*50), (pin, lane-side*a), (pin+a, lane),
                         (x-elbow, lane), (x, lane-side*elbow), (x, g["ay"])]
                g["route"] = line([(W-x if right else x, y) for x, y in route])


def routing(letters, c):
    tracks, glyphs, signals = [], [], []
    for i, g in enumerate(letters):
        tracks.append(f'<path id="r{i}" pathLength="100" d="{g["route"]}"/>')
        tx = f'translate({num(g["x"])} {num(g["y"])}) scale({g["sx"]:.4f} {g["sy"]:.4f})'
        pads = "".join(use("pad", x, y) for x, y in g["pads"])
        glyphs.append(
            f'<g transform="{tx}">'
            f'<g stroke="#031411" stroke-width="2.32" opacity=".72" fill="#031411" '
            f'transform="translate(.07 .16)"><g id="g{i}">{g["body"]}</g></g>'
            + use(f"g{i}", y=-.1, extra=' stroke="#ffface" stroke-width="1.88"')
            + use(f"g{i}", extra=' stroke="url(#foil)" stroke-width="1.83"') + '</g>'
        )
        x, y = g["pads"][-1]
        delay = i*6/len(letters)-6
        signals.append(
            f'<g style="--t:{delay:.3f}s">'
            + use(f"r{i}", extra=' class="pulse glow"')
            + use(f"r{i}", extra=' class="pulse"')
            + f'<g transform="{tx}" class="hot">{use(f"g{i}")}</g>'
            + f'<g transform="{tx}">{pads}</g>'
            + dot(g["ax"], g["ay"], 36, "url(#halo)", ' class="spark"')
            + dot(g["x"]+x*g["sx"], g["y"]+y*g["sy"], 29, "url(#halo)", ' class="return"')
            + '</g>'
        )
    return (f'<g fill="none" stroke-width="5.8" stroke="#020c12" opacity=".55">{"".join(tracks)}</g>'
            + f'<g fill="none" stroke="{c["track"]}" stroke-width="3.7">'
            + "".join(use(f"r{i}") for i in range(len(letters))) + '</g>'
            + f'<g fill="url(#foil)">{"".join(glyphs)}</g>' + "".join(signals))


def role_svg(role, c, letters):
    runs = NP.spans(role)
    fonts = {False: FONT, True: FONT}
    axes = {False: {"wght": 500}, True: {"wght": 770}}
    for size in range(31, 11, -1):
        lines = rich_lines(runs, fonts, size, 655, axes)
        if len(lines) <= 2 and all(w <= 655 for _, w in lines):
            break
    for width in range(645, 306, -10):
        narrower = rich_lines(runs, fonts, size, width, axes)
        if len(narrower) > len(lines):
            break
        lines = narrower
    out = []
    factor = min(1, 655/max((w for _, w in lines), default=655), 61/(size*max(1, len(lines))))
    size *= factor
    for i, (row, _) in enumerate(lines):
        svg, w = rich_path(row, fonts, size, axes, {False: c["silk"], True: c["highlight"]})
        out.append(group(svg, (W-w)/2, 354+size*(.3+1.14*(i-(len(lines)-1)/2))))
    widest = max((w*factor for _, w in lines), default=0)
    span = (W-widest)/2-80
    rows = [[i for i, g in enumerate(letters) if g["side"] == side] for side in (-1, 1)]
    banks = []
    pitch = min(14, span/max(1, *map(len, rows)))
    if not lines:
        banks = [(range(len(letters)), W/2)]
        pitch = min(26, 630/max(1, len(letters)))
    elif pitch >= 12 and all(rows):
        banks = [(rows[0], 64+span/2), (rows[1], W-64-span/2)]
    for bank, centre in banks:
        for j, i in enumerate(bank):
            x = centre+(j-(len(bank)-1)/2)*pitch
            out.append(use("lamp", x, 351))
            out.append(use("lit", x, 351, f' class="led" style="--t:{i*6/len(letters)-6:.3f}s"'))
    return "".join(out), widest > 500


CSS = """
path{stroke-linejoin:round;stroke-linecap:round}
.pulse,.hot,.spark,.led,.return{opacity:0;animation:fire 6s linear var(--t) infinite}
.pulse{stroke:#ffffdd;stroke-width:3.8;fill:none;stroke-dasharray:15 105;animation-name:run}
.glow{stroke:var(--pulse);stroke-width:8;stroke-dasharray:17 103;stroke-opacity:.68}
.hot{stroke:#ffffef;fill:#ffffef;stroke-width:1.85}
.spark{animation-name:spark}
.return{animation-name:ground}
@keyframes run{
 0%{stroke-dashoffset:15;opacity:0}1%{opacity:1}
 8%{opacity:1}10%,100%{stroke-dashoffset:-100;opacity:0}
}
@keyframes fire{0%,7.5%{opacity:0}9%{opacity:1}15%{opacity:1}26%,100%{opacity:0}}
@keyframes spark{0%,7%{opacity:0}9%{opacity:1}15%,100%{opacity:0}}
@keyframes ground{0%,11%{opacity:0}14%{opacity:1}20%,100%{opacity:0}}
@media(prefers-reduced-motion:reduce){.pulse,.hot,.spark,.led,.return{animation:none}}
"""


def banner(cfg, c, letters):
    label = NP.esc(" — ".join(filter(None, [cfg["name"], NP.plain(cfg["role"])])))
    role, wide_role = role_svg(cfg["role"], c, letters)
    return "".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {W} {H}" '
        f'role="img" aria-label="{label}"><title>{label}</title>',
        f'<style>svg{{--pulse:{c["pulse"]}}}{CSS}</style><defs>{defs(c)}</defs>',
        board(c), routing(letters, c), components(c, wide_role), role,
        f'<path d="{BOARD}" fill="url(#grain)" opacity=".065"/></svg>',
    ])


def link_svg(c, label):
    text = label.upper()
    size = fit(FONT, text, 13, 240, variations=WEIGHT)
    d, width, _, _ = text_path(FONT, text, size, variations=WEIGHT)
    d = re.sub(r"\d+\.\d+", lambda m: num(float(m.group())), d)
    w = max(64, math.ceil(width+39))
    count = (w-22)//6
    contacts = "".join(f"M{(w-6*(count-1))/2+6*i} 33v7" for i in range(count))
    return "".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="45" viewBox="0 0 {w} 45" '
        f'role="img" aria-label="{NP.esc(label)}">',
        '<defs>', grad("mask", c["mask"], "diagonal"),
        grad("contact", ("#c97b25", "#ffdb6e", "#e79125", "#ffe892")), '</defs>',
        rect(2, 6, w-4, 36, c["edge"], 5),
        rect(2, 4, w-4, 36, "url(#mask)", 5, f' stroke="{c["track"]}"'),
        dot(10, 11, 2.3, c["drill"], ' stroke="#e8b452" stroke-width="1.5"'),
        dot(w-10, 11, 2.3, c["drill"], ' stroke="#e8b452" stroke-width="1.5"'),
        f'<path d="{contacts}" stroke="url(#contact)" stroke-width="4"/>',
        group(f'<path d="{d}" fill="{c["silk"]}"/>', (w-width)/2, 20+.36*size), '</svg>',
    ])


def main():
    cfg = NP.config()
    letters = lettering(cfg["name"])
    route_traces(letters)
    for theme, c in THEMES.items():
        NP.write(theme, banner(cfg, c, letters))
        for i, link in enumerate(NP.links()):
            NP.write_link(i, theme, link_svg(c, link["label"]))


if __name__ == "__main__":
    main()
