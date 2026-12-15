"""Wayfinder: grow a perfect maze around a route drawn in a two-lane alphabet."""
import math
import random
from collections import defaultdict

import nameplate as NP
from nptext import fit, rich_lines, rich_path, text_path


FONT = NP.font("Geist", "Geist[wght].ttf")
W = 846
THEMES = {
    "dark": dict(wall="#3e425f", top=("#ff5e9f", "#ff8c58", "#ffe980"),
                 bottom=("#ba94ff", "#69ceff", "#6ff6c2"), trail="#ffec9d", tip="#ffffff",
                 text="#f8f5ff", accent="#ff9a66", button="#252943"),
    "light": dict(wall="#c8cde4", top=("#ee6602", "#e8284c", "#b62fa9"),
                  bottom=("#00897c", "#0675d7", "#6043d6"), trail="#8045eb", tip="#171a43",
                  text="#192347", accent="#c62758", button="#e5e9fa"),
}

# One digit per coordinate on a 5 x 7 grid. Strokes meet orthogonally so
# every pixel can lend one edge of its loop to the neighbouring pixel.
ALPHABET = {
    "A": "06004046 0343", "B": "0600303141 03333242 333444 06363545", "C": "40000646",
    "D": "060030314142 0636354542", "E": "40000646 0333", "F": "400006 0333",
    "G": "400006464323", "H": "0006 0343 4340 4346", "I": "0040 2026 2606 2646",
    "J": "0040460604", "K": "0006 0313122232314140 13142434354546",
    "L": "000646", "M": "060010122223 2232304046", "N": "06001012222434364640",
    "O": "06004042 064642", "P": "06004041 034342", "Q": "0040450500 353646",
    "R": "06004041 034342 232434354546", "S": "400003434606", "T": "0040 2026",
    "U": "00064640", "V": "000515162636354540", "W": "000616142423242434364640",
    "X": "00011112222434354546 2232314140 2414150506", "Y": "00034340 2326", "Z": "004042323323241415050646",
    "-": "0323", "'": "0001", ".": "06", "?": "0040432326",
    "0": "0006464000", "1": "01212026 2606 2646", "2": "004043030646", "3": "00404606 4313",
    "4": "000343 4340 4346", "5": "400003434606", "6": "400006464303", "7": "004046",
    "8": "0006464000 0343", "9": "43400003434606",
}


def segment(a, b):
    """Go straight from a to b, excluding a."""
    x, y = a
    dx, dy = b[0] - x, b[1] - y
    assert not (dx and dy), (a, b)
    distance = abs(dx or dy)
    for k in range(1, distance + 1):
        yield x + k * dx // distance, y + k * dy // distance


def glyph(ch):
    """Splice a square per pixel, then break the loop at the bottom left."""
    steps = {}
    for stroke in ALPHABET.get(ch, ALPHABET["?"]).split():
        points = [(int(x), int(y)) for x, y in zip(stroke[::2], stroke[1::2])]
        trail = [points[0]]
        for p in points[1:]:
            trail.extend(segment(trail[-1], p))
        for i, (x, y) in enumerate(trail):
            a, b = x * 2, y * 2
            if (a, b) in steps:
                continue
            steps.update({(a, b): (a+1, b), (a+1, b): (a+1, b+1),
                          (a+1, b+1): (a, b+1), (a, b+1): (a, b)})
            if len(steps) == 4:
                continue
            # Swap successors of facing edges to splice in the new square.
            px, py = trail[i - 1]
            u, v = {(1, 0): ((a-1, b), (a, b+1)), (-1, 0): ((a+2, b+1), (a+1, b)),
                    (0, 1): ((a, b), (a+1, b-1)), (0, -1): ((a+1, b+1), (a, b+2))}[x-px, y-py]
            steps[u], steps[v] = steps[v], steps[u]
    bottom = max(y for x, y in steps)
    port = min(p for p in steps if p[1] == bottom)
    path = [port]
    while steps[path[-1]] != port:
        path.append(steps[path[-1]])
    assert len(path) == len(steps), ch
    return path, max(x for x, y in steps) + 1


def lettering(name):
    rows = []
    for line in NP.split_two(name.upper()):
        chars, width = [], 0
        for base, marks in NP.accents(line):
            for ch in base:
                if ch == " ":
                    width += 5
                    continue
                path, advance = glyph(ch)
                chars.append((width, path, marks, advance))
                width += advance + 2
        rows.append((width - 2, chars))

    cols = max(76, 12 + max(w for w, _ in rows))
    margin = max(3, round(cols * .025))
    extra = 3 if any(m for _, chars in rows for _, _, m, _ in chars) else 0
    pitch = 20 + extra
    height = len(rows) * pitch + 2 * margin - 3
    route, accents = [], []
    for n, (width, chars) in enumerate(rows):
        top = margin + extra + n * pitch
        base = top + 16
        row = [(0, base, False)]

        def join(p):
            row.extend((x, y, False) for x, y in segment(row[-1][:2], p))

        for off, path, marks, advance in chars:
            left = (cols - width) // 2 + off
            join((left + path[0][0], base))
            join((left + path[0][0], top + path[0][1] + 1))
            row.extend((left + x, top + y, True) for x, y in path)
            join((row[-1][0], base))
            for mark in marks:
                accents.append((left + advance // 2, top - 2, mark))
        join((cols - (4 if len(rows) == 2 else 1), base))
        if n:
            row.reverse()
            route.extend((x, y, False) for x, y in segment(route[-1][:2], row[0][:2]))
            row.pop(0)
        route.extend(row)
    return cols, height, route, accents


def maze(name, cols, height, route):
    rng = random.Random(name)
    track = [(x, y) for x, y, _ in route]
    seen = set(track)
    assert len(track) == len(seen)
    # A passage is identified by the midpoint between two cell centres.
    openings = {(x + u, y + v) for (x, y), (u, v) in zip(track, track[1:])}
    # Occasionally switch fronts so the solution has plenty of false turns.
    rng.shuffle(track)
    while track:
        i = rng.randrange(len(track)) if rng.random() < .08 else -1
        x, y = track[i]
        options = [(u, v) for u, v in ((x+1, y), (x-1, y), (x, y+1), (x, y-1))
                   if 0 <= u < cols and 0 <= v < height and (u, v) not in seen]
        if not options:
            track.pop(i)
            continue
        u, v = rng.choice(options)
        seen.add((u, v))
        openings.add((x + u, y + v))
        track.append((u, v))
    assert len(seen) == cols * height == len(openings) + 1
    for x, y, _ in (route[0], route[-1]):
        openings.add((2*x + (1 if x else -1), 2*y))

    # Follow the walls from junction to junction to round off their elbows.
    walls = defaultdict(list)
    for x in range(cols + 1):
        for y in range(height + 1):
            for dx, dy in ((1, 0), (0, 1)):
                if x+dx <= cols and y+dy <= height and (2*x-dy, 2*y-dx) not in openings:
                    walls[x, y].append((x+dx, y+dy))
                    walls[x+dx, y+dy].append((x, y))
    pen, drawn = [], set()
    for start, neighbors in walls.items():
        if len(neighbors) == 2:
            continue
        for nxt in neighbors:
            if (start, nxt) in drawn:
                continue
            prev = start
            pen.append(f"M{2*start[0]} {2*start[1]}")
            while True:
                x, y = nxt
                dx, dy = x-prev[0], y-prev[1]
                if len(walls[nxt]) != 2:
                    pen.append(f"H{2*x}" if dx else f"V{2*y}")
                    drawn.add((nxt, prev))
                    break
                a, b = walls[nxt]
                after = a if b == prev else b
                if after != (x+dx, y+dy):
                    pen.append(f"H{2*x-dx}" if dx else f"V{2*y-dy}")
                    pen.append(f"q{dx} {dy} {dx+after[0]-x} {dy+after[1]-y}")
                prev, nxt = nxt, after
    return "".join(pen)


def solution(route):
    path, letters = [], []
    # Use tenths of a cell, with a quadratic bend of radius .4 at each turn.
    x, y, _ = route[0]
    path.append(f"M{x*10+5} {y*10+5}")
    # Integral of the speed along the right-angle quadratic of unit radius.
    corner_length = 1 + math.asinh(1) / math.sqrt(2)
    length = 0
    for i in range(1, len(route)-1):
        x, y, ink = route[i]
        u, v, _ = route[i-1]
        p, q, _ = route[i+1]
        dx, dy = x-u, y-v
        a, b = x*10+5, y*10+5
        if ink and not route[i-1][2]:
            letters.append(f"M{a-dx*4} {b-dy*4}")
        length += 10
        if dx != p-x or dy != q-y:
            corner = (f"H{a-dx*4}" if dx else f"V{b-dy*4}") + f"Q{a} {b} {a+4*(p-x)} {b+4*(q-y)}"
            path.append(corner)
            if ink:
                letters.append(corner)
            length -= 4 * (2 - corner_length)
        if ink and not route[i+1][2]:
            letters.append(f"L{a+4*(p-x)} {b+4*(q-y)}")
    x, y, _ = route[-1]
    path.append(f"L{x*10+5} {y*10+5}")
    return "".join(path), "".join(letters), length + 10


def caption(role, theme, phone):
    if not NP.plain(role).strip():
        return "", 0
    c = THEMES[theme]
    fonts = {False: FONT, True: FONT}
    weights = {False: {"wght": 500}, True: {"wght": 740}}
    fills = {False: c["text"], True: c["accent"]}
    size = 38 if phone else 22
    while True:
        lines = rich_lines(NP.spans(role), fonts, size, W-20, weights)
        if len(lines) * size <= (115 if phone else 60) and max(w for _, w in lines) <= W-10:
            break
        size -= 1
    if len(lines) > 1:
        for width in range(W - 40, 200, -20):
            tighter = rich_lines(NP.spans(role), fonts, size, width, weights)
            if len(tighter) > len(lines):
                break
            lines = tighter
    out = []
    for i, (runs, w) in enumerate(lines):
        text, _ = rich_path(runs, fonts, size, weights, fills)
        out.append(f'<g transform="translate({(W-w)/2:.2f} {size*(.8+i*1.2):.2f})">{text}</g>')
    return "".join(out), size * (len(lines) * 1.2 - .18) + 4


def banner(cfg, theme, cols, rows, route, accents, walls):
    c = THEMES[theme]
    d, ink, length = solution(route)
    desk, hd = caption(cfg["role"], theme, False)
    phone, hp = caption(cfg["role"], theme, True)
    maze_h = 366 if rows > 30 else 224
    height = math.ceil(maze_h + (20 + hd if desk else 0) + 3)
    sy = (height - hp - 27) / maze_h if phone else 1
    sx = (W-52) / cols
    marks = []
    for x, y, mark in accents:
        shape = {"diaeresis": "M-17 0h6M11 0h6", "acute": "M-8 4l18-11", "grave": "M8 4l-18-11",
                 "circumflex": "M-18 4L0-6 18 4", "caron": "M-18-4L0 6 18-4"}.get(mark, "M-16 0h32")
        band = "top" if y < route[0][1] else "bottom"
        marks.append(f'<path d="{shape}" transform="translate({x*10} {y*10})" stroke="{c[band][min(2, round(2*x/cols))]}"/>')
    defs = []
    for row in ("top", "bottom"):
        stops = "".join(f'<stop offset="{i/2}" stop-color="{v}"/>' for i, v in enumerate(c[row]))
        defs.append(f'<linearGradient id="{row}" gradientUnits="userSpaceOnUse" x2="{cols*10}">{stops}</linearGradient>')
    split = (route[0][1]+2)*10
    defs.append(f'<clipPath id="upper"><rect width="{cols*10}" height="{split}"/></clipPath>')
    defs.append(f'<clipPath id="lower"><rect y="{split}" width="{cols*10}" height="{rows*10}"/></clipPath>')
    gates = []
    symbols = ('<path d="M-5 0H5M0-5 5 0 0 5" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" fill="none"/>',
               '<path stroke="none" d="M-6-6h4v4h-4zM2-6h4v4H2zM-2-2h4v4h-4zM-6 2h4v4h-4zM2 2h4v4H2z"/>')
    for (x, y, _), symbol, color in zip((route[0], route[-1]), symbols, (c["top"][0], c["bottom"][0])):
        gates.append(f'<g transform="translate({W-12 if x else 12} {3 + (y+.5)*maze_h/rows:.2f})">'
                     f'<circle r="11" fill="{color}"/><g fill="{c["button"]}" stroke="{c["button"]}">{symbol}</g></g>')
    chase, keys = [], ""
    for n, (frac, colour, width) in enumerate(((.052, c["trail"], 7.4), (.012, c["tip"], 7.4), (.0001, c["tip"], 14))):
        chase.append(f'<use href="#path" stroke="{colour}" stroke-width="{width}" stroke-dasharray="{length*frac:.2f} {length*(1-frac):.2f}" '
                     f'stroke-dashoffset="{length*frac:.2f}" style="animation-name:p{n}"/>')
        keys += f'@keyframes p{n}{{to{{stroke-dashoffset:{length*(frac-1):.2f}}}}}'
    track = "".join(f'<g clip-path="url(#{clip})"><use href="#path" stroke="url(#{swap})" stroke-dasharray="{length:.2f}" class="switch"/>'
                    f'</g>' for clip, swap in (("upper", "bottom"), ("lower", "top")))
    label = NP.esc(". ".join(filter(None, [cfg["name"], NP.plain(cfg["role"])])))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {W} {height}" role="img" aria-label="{label}">
<title>{label}</title>
<style>
.phone{{visibility:hidden}}
.chase use{{animation-duration:12s;animation-iteration-count:infinite;animation-timing-function:linear}}
.switch{{animation:swap 24s infinite linear}}
@keyframes swap{{from{{stroke-dashoffset:{length:.2f}}}to{{stroke-dashoffset:{-length:.2f}}}}}
{keys}
@media(max-width:520px){{.desktop{{visibility:hidden}}.phone{{visibility:visible}}.plate{{transform:scaleY({sy:.5f})}}}}
@media(prefers-reduced-motion:reduce){{.chase,.switch{{visibility:hidden}}.chase use,.switch{{animation:none!important}}}}
</style>
<defs>{''.join(defs)}<path id="path" d="{d}"/><path id="name" d="{ink}"/>
<mask id="lettering"><use href="#name" stroke="white" stroke-width="7.6" stroke-linecap="round" stroke-linejoin="round" fill="none"/></mask></defs>
<g class="plate"><g transform="translate(26 3) scale({sx:.6f} {maze_h/rows:.6f})" fill="none" stroke-linecap="round" stroke-linejoin="round">
<path stroke="{c['wall']}" stroke-width=".35" transform="scale(.5)" d="{walls}"/>
<g transform="scale(.1)" stroke-width="7.4">
<use href="#path" stroke="{c['text']}" stroke-width="2.8" stroke-dasharray=".1 9.9" opacity=".62"/>
<use href="#name" clip-path="url(#upper)" stroke="url(#top)"/>
<use href="#name" clip-path="url(#lower)" stroke="url(#bottom)"/>
<g mask="url(#lettering)">{track}</g>
{''.join(marks)}
<g class="chase">{''.join(chase)}</g>
</g></g>{''.join(gates)}</g>
<g class="desktop" transform="translate(0 {height-hd:.2f})">{desk}</g>
<g class="phone" transform="translate(0 {height-hp:.2f})">{phone}</g>
</svg>'''


def link_svg(theme, link):
    c = THEMES[theme]
    label = link["label"]
    color = {"github": c["top"][0], "linkedin": c["top"][1], "x": c["top"][2],
             "email": c["bottom"][1], "website": c["bottom"][2]}.get(link["kind"], c["accent"])
    weight = {"wght": 600}
    size = fit(FONT, label, 15, 236, variations=weight)
    d, w, _, _ = text_path(FONT, label, size, variations=weight)
    width = math.ceil(w) + 60
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="44" viewBox="0 0 {width} 44" role="img" aria-label="{NP.esc(label)}">
<rect x="2" y="5" width="{width-4}" height="37" rx="9" fill="{c['button']}"/>
<path d="M13 27h4q2 0 2-2v-3q0-2 2-2h9m-4-4 4 4-4 4" stroke="{color}" stroke-width="2.3" stroke-linejoin="round" stroke-linecap="round" fill="none"/>
<circle cx="13" cy="27" r="2.5" fill="{color}"/>
<path fill="{c['text']}" transform="translate(38 {24+size*.32:.2f})" d="{d}"/></svg>'''


def main():
    cfg = NP.config()
    links = NP.links()
    cols, rows, route, accents = lettering(cfg["name"])
    walls = maze(cfg["name"], cols, rows, route)
    for theme in THEMES:
        NP.write(theme, banner(cfg, theme, cols, rows, route, accents, walls))
        for i, link in enumerate(links):
            NP.write_link(i, theme, link_svg(theme, link))


if __name__ == "__main__":
    main()
