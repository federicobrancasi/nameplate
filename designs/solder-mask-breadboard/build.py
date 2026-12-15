"""Solder Mask · Breadboard: a name wired on a solderless breadboard and lit, letter by letter, by a clock."""
import math
import re

import nameplate as NP
from nptext import fit, rich_lines, rich_path, text_path


FONT = NP.font("Geist", "Geist[wght].ttf")
W = 846

# Wire glyphs on the breadboard's hole grid: 5 holes wide, 7 high. Each polyline is one bent jumper wire
# whose two bare ends are pushed into holes; semicolons start another wire.
ALPHABET = {
    "A": "0,6 0,2 2,0 4,2 4,6;0,4 4,4",
    "B": "0,6 0,0 3,0 4,1 4,2 3,3 0,3;3,3 4,4 4,5 3,6 0,6",
    "C": "4,1 3,0 1,0 0,1 0,5 1,6 3,6 4,5",
    "D": "0,6 0,0 3,0 4,1 4,5 3,6 0,6",
    "E": "4,0 0,0 0,6 4,6;0,3 3,3",
    "F": "4,0 0,0 0,6;0,3 3,3",
    "G": "4,1 3,0 1,0 0,1 0,5 1,6 3,6 4,5 4,3 2,3",
    "H": "0,0 0,6;4,0 4,6;0,3 4,3",
    "I": "0,0 2,0;1,0 1,6;0,6 2,6",
    "J": "1,0 4,0 4,5 3,6 1,6 0,5",
    "K": "0,0 0,6;4,0 1,3 0,3;1,3 4,6",
    "L": "0,0 0,6 4,6",
    "M": "0,6 0,0 2,2 4,0 4,6",
    "N": "0,6 0,0;0,1 4,5;4,0 4,6",
    "O": "1,0 3,0 4,1 4,5 3,6 1,6 0,5 0,1 1,0",
    "P": "0,6 0,0 3,0 4,1 4,2 3,3 0,3",
    "Q": "1,0 3,0 4,1 4,5 3,6 1,6 0,5 0,1 1,0;2,4 4,6",
    "R": "0,6 0,0 3,0 4,1 4,2 3,3 0,3;2,3 4,5 4,6",
    "S": "4,1 3,0 1,0 0,1 0,2 1,3 3,3 4,4 4,5 3,6 1,6 0,5",
    "T": "0,0 4,0;2,0 2,6",
    "U": "0,0 0,5 1,6 3,6 4,5 4,0",
    "V": "0,0 0,4 2,6 4,4 4,0",
    "W": "0,0 0,6 2,4 4,6 4,0",
    "X": "0,0 0,1 4,5 4,6;4,0 4,1 0,5 0,6",
    "Y": "0,0 0,1 2,3 4,1 4,0;2,3 2,6",
    "Z": "0,0 4,0 4,1 0,5 0,6 4,6",
    "-": "0,3 2,3",
    "'": "0,0 0,1",
    ".": "0,6 0,6",
    "0": "1,0 3,0 4,1 4,5 3,6 1,6 0,5 0,1 1,0;1,4 3,2",
    "1": "0,2 2,0 2,6;0,6 4,6",
    "2": "0,1 1,0 3,0 4,1 4,2 0,6 4,6",
    "3": "0,0 4,0 2,2 3,2 4,3 4,5 3,6 1,6 0,5",
    "4": "3,6 3,0 0,4 4,4",
    "5": "4,0 0,0 0,2 3,2 4,3 4,5 3,6 0,6",
    "6": "3,0 1,0 0,1 0,5 1,6 3,6 4,5 4,4 3,3 0,3",
    "7": "0,0 4,0 4,1 1,4 1,6",
    "8": "1,0 3,0 4,1 4,2 3,3 1,3 0,2 0,1 1,0;1,3 0,4 0,5 1,6 3,6 4,5 4,4 3,3",
    "9": "4,3 1,3 0,2 0,1 1,0 3,0 4,1 4,5 3,6 1,6",
}
# Five-hole-high bodies for letters that carry an accent in the two rows above them.
SHORT = {
    "A": "0,4 0,2 2,0 4,2 4,4;0,3 4,3",
    "C": "4,1 3,0 1,0 0,1 0,3 1,4 3,4 4,3",
    "E": "4,0 0,0 0,4 4,4;0,2 3,2",
    "G": "4,1 3,0 1,0 0,1 0,3 1,4 3,4 4,3 4,2 2,2",
    "I": "0,0 2,0;1,0 1,4;0,4 2,4",
    "N": "0,4 0,0 4,4 4,0",
    "O": "1,0 3,0 4,1 4,3 3,4 1,4 0,3 0,1 1,0",
    "R": "0,4 0,0 3,0 4,1 3,2 0,2;2,2 4,4",
    "S": "4,0 1,0 0,1 1,2 3,2 4,3 3,4 0,4",
    "U": "0,0 0,3 1,4 3,4 4,3 4,0",
    "Y": "0,0 2,2 4,0;2,2 2,4",
    "Z": "0,0 4,0 0,4 4,4",
}
MARKS = {
    "acute": "2,1 3,0", "grave": "2,1 1,0", "circumflex": "1,1 2,0 3,1", "caron": "1,0 2,1 3,0",
    "diaeresis": "1,0 1,1;3,0 3,1", "tilde": "0,1 1,0 3,1 4,0", "macron": "1,1 3,1",
    "ring": "1,0 3,0 3,1 1,1 1,0", "other": "2,0 2,1",
}

# Jumper-wire colours, in the order the name lights up.
SPECTRUM = ["#e63b2e", "#f5761f", "#f7b928", "#8cc63e", "#2ea95b", "#14a3a6", "#2f78e0", "#6656d8", "#a84fcf"]

THEMES = {
    "dark": dict(body=("#2b2f36", "#1f2329"), side="#0a0c0f", seam="#16191d", hole="#050607",
                 bevel="#4a505a", print="#6f7884", red="#d0473e", blue="#4f7fd6", trench=("#101317", "#2c3037"),
                 shadow=".6", lift=.45, wash=".5", glow=".28", dim=.22, glow_w=1.05, core=.14, chip=("#34383f", "#202328", "#16181b"), mark="#9aa1aa",
                 tape=("#fbfbf8", "#e9e9e4"), ink="#17150f", rim="#4b515b", clock="#b4b8bc", vignette=".5"),
    "light": dict(body=("#fdfcf8", "#efece4"), side="#cdc8bb", seam="#e2ded3", hole="#45433f",
                  bevel="#ffffff", print="#a8a49a", red="#e2463b", blue="#3b73dc", trench=("#d6d2c6", "#fbfaf5"),
                  shadow=".2", lift=.12, wash=".16", glow=".3", dim=0, glow_w=.95, core=.2, chip=("#3a3d42", "#25272b", "#18191c"), mark="#c6c9cc",
                  tape=("#fdfcf9", "#ebe9e2"), ink="#17150f", rim="#ffffff", clock="#f2f2ee", vignette=".1"),
}


def num(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


def rgb(c):
    return [int(c[i:i+2], 16) for i in (1, 3, 5)]


def mix(a, b, t):
    return "#" + "".join(f"{round(x+(y-x)*t):02x}" for x, y in zip(rgb(a), rgb(b)))


def spectrum(t):
    t = min(1, max(0, t))*(len(SPECTRUM)-1)
    i = min(int(t), len(SPECTRUM)-2)
    return mix(SPECTRUM[i], SPECTRUM[i+1], t-i)


def grad(name, colours, angle="vertical"):
    axes = {"vertical": 'x2="0" y2="1"', "horizontal": 'x2="1" y2="0"', "diagonal": 'x2=".7" y2="1"'}
    stops = "".join(f'<stop offset="{i/(len(colours)-1):.3f}" stop-color="{c}"/>'
                    for i, c in enumerate(colours))
    return f'<linearGradient id="{name}" {axes[angle]}>{stops}</linearGradient>'


def halo(name, colour, core="#ffffff", peak=".85"):
    return (f'<radialGradient id="{name}"><stop stop-color="{core}"/>'
            f'<stop offset=".18" stop-color="{colour}" stop-opacity="{peak}"/>'
            f'<stop offset=".5" stop-color="{colour}" stop-opacity=".22"/>'
            f'<stop offset="1" stop-color="{colour}" stop-opacity="0"/></radialGradient>')


def rect(x, y, w, h, paint, r=0, extra=""):
    return (f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" '
            f'rx="{num(r)}" fill="{paint}"{extra}/>')


def dot(x, y, r, paint, extra=""):
    return f'<circle cx="{num(x)}" cy="{num(y)}" r="{num(r)}" fill="{paint}"{extra}/>'


def use(name, x=0, y=0, extra=""):
    xy = (f' x="{num(x)}"' if x else "") + (f' y="{num(y)}"' if y else "")
    return f'<use href="#{name}"{xy}{extra}/>'


def short(d):
    """Text outlines at 0.1 px precision: invisible at banner size, and a third lighter."""
    return re.sub(r"-?\d+\.\d+", lambda m: num(round(float(m.group()), 1)), d)


def poly(points):
    return "M" + "L".join(f"{num(x)} {num(y)}" for x, y in points)


class Grid:
    """Hole (column, row) to pixels. Rows: 0-1 top rails, 3-9 a-g, trench, 12-18 h-n, 20-21 bottom rails."""

    def __init__(self, cols, pitch, ox, oy):
        self.cols, self.p, self.ox, self.oy = cols, pitch, ox, oy

    def x(self, c):
        return self.ox + c*self.p

    def y(self, r):
        return self.oy + r*self.p

    def xy(self, c, r):
        return self.x(c), self.y(r)


def glyph(char, marks):
    if char == " ":
        return 1, []
    spec = ALPHABET.get(char)
    if spec is None:
        return None
    shift = 0
    extra = []
    if marks:
        mark = marks[0] if marks[0] in MARKS or marks[0] == "cedilla" else "other"
        if mark == "cedilla":
            spec = SHORT.get(char, spec)
            extra = ["2,4 2,5 1,6"] if char in SHORT else []
        elif char in SHORT:
            spec, shift = SHORT[char], 2
            extra = [MARKS[mark]]
    strokes = [[tuple(int(v) for v in p.split(",")) for p in part.split()] for part in spec.split(";")]
    strokes = [[(x, y+shift) for x, y in s] for s in strokes]
    for e in extra:
        strokes += [[tuple(int(v) for v in p.split(",")) for p in part.split()] for part in e.split(";")]
    width = max(x for s in strokes for x, _ in s)
    return width, strokes


def lettering(name):
    """Rows of glyphs as (column offset, width, strokes) in hole units."""
    rows = []
    for text in NP.split_two(name.upper()):
        row, x = [], 0
        for base, marks in NP.accents(text):
            for ch in base:
                w, strokes = glyph(ch, marks) or fallback()
                row.append(dict(col=x, w=w, strokes=strokes))
                x += w + 2
        rows.append((row, max(0, x-2)))
    return rows


def fallback():
    """Characters outside the wire alphabet: one bent wire around a box, so nothing is ever missing."""
    return 4, [[(0, 6), (0, 0), (4, 0), (4, 6), (0, 6)]]


def layout(name):
    rows = lettering(name)
    name_w = max(w for _, w in rows)
    side, gap = 7, 2
    cols = name_w + 1 + 2*(side+gap)
    pitch = (W - 8) / (cols - 1 + 4.2)
    g = Grid(cols, pitch, 4 + 2.1*pitch, 4 + 1.5*pitch)
    start = side + gap
    letters = []
    for n, (row, w) in enumerate(rows):
        top = 3 if n == 0 else 12
        if len(rows) == 1:
            top = 3
        off = start + (name_w - w)//2
        for item in row:
            if not item["strokes"]:
                continue
            letters.append(dict(item, c0=off+item["col"], r0=top, row=n))
    for i, l in enumerate(letters):
        l["colour"] = spectrum(i/max(1, len(letters)-1))
    return g, letters


# ---------------------------------------------------------------- drawing

def wire_geometry(g, pts, trim=.34):
    """Pixel polyline, the insulated part (shortened at both ends) and the two bare tinned tips."""
    px = [g.xy(c, r) for c, r in pts]
    dedup = [px[0]]
    for p in px[1:]:
        if math.dist(p, dedup[-1]) > .01:
            dedup.append(p)
    if len(dedup) < 2:
        return dedup, None, []
    length = sum(math.dist(a, b) for a, b in zip(dedup, dedup[1:]))
    t = min(trim*g.p, length*.18)
    ins = list(dedup)

    def toward(a, b, d):
        L = math.dist(a, b)
        return (a[0]+(b[0]-a[0])*d/L, a[1]+(b[1]-a[1])*d/L)

    if math.dist(ins[0], ins[1]) > t*1.5:
        ins[0] = toward(ins[0], ins[1], t)
    closed = math.dist(dedup[0], dedup[-1]) < .01
    if closed:
        ins[-1] = toward(ins[-1], ins[-2], -.05*g.p)
    elif math.dist(ins[-1], ins[-2]) > t*1.5:
        ins[-1] = toward(ins[-1], ins[-2], t)
    tips = [(dedup[0], ins[0])] + ([] if closed else [(dedup[-1], ins[-1])])
    return dedup, ins, tips


def wires(g, c, items, prefix):
    """Draw bent jumper wires. items: [(points, colour)]. Returns (svg, defs, ids)."""
    p = g.p
    defs, out, ids = [], [], []
    tips = []
    for k, (pts, colour) in enumerate(items):
        full, ins, tp = wire_geometry(g, pts)
        if ins is None:
            x, y = full[0]
            out.append(dot(x, y, .3*p, "url(#tin)", f' stroke="{c["side"]}" stroke-width=".6"'))
            ids.append(None)
            continue
        tips += tp
        wid = f"{prefix}{k}"
        ids.append(wid)
        defs.append(f'<path id="{wid}" d="{poly(ins)}" pathLength="100" fill="none" stroke-linejoin="round"/>')
    tip_d = "".join(poly([a, b]) for a, b in tips)
    lay = [f'<path d="{tip_d}" stroke="{c["side"]}" stroke-width="{num(.26*p)}" opacity=".5" '
           f'transform="translate({num(.06*p)} {num(.1*p)})"/>',
           f'<path d="{tip_d}" stroke="url(#tinline)" stroke-width="{num(.2*p)}" stroke-linecap="round"/>']
    for (pts, colour), wid in zip(items, ids):
        if wid is None:
            continue
        lay.append(use(wid, extra=' class="ws"'))
        lay.append(use(wid, extra=f' class="we" stroke="{mix(colour, "#000000", .42)}"'))
        lay.append(use(wid, extra=f' class="wb" stroke="{colour}"'))
        lay.append(use(wid, extra=f' class="wh" stroke="{mix(colour, "#ffffff", .62)}"'))
    return "".join(out) + "".join(lay), "".join(defs), ids


def board(g, c):
    p = g.p
    x0, x1 = g.x(-2.1), g.x(g.cols-1+2.1)
    y0, y1 = g.y(-1.5), g.y(22.5)
    w, h = x1-x0, y1-y0
    out = []
    for k, (dy, op) in enumerate(((.9, .05), (.6, .07), (.35, .1))):
        out.append(rect(x0-dy*.6*p+.5*p*.2, y0+dy*p, w+dy*1.2*p-.1*p, h, "#000", .9*p,
                        f' opacity="{float(c["shadow"])*op/.1:.3f}"'))
    out.append(rect(x0, y0+.32*p, w, h, c["side"], .7*p))
    out.append(rect(x0, y0, w, h, "url(#body)", .7*p, f' stroke="{c["rim"]}" stroke-opacity=".5" stroke-width=".8"'))
    # the snap-off power strips and the DIP trench
    for r in (1.95, 19.05):
        out.append(f'<path d="M{num(x0+.4*p)} {num(g.y(r))}H{num(x1-.4*p)}" stroke="{c["seam"]}" stroke-width="1.2"/>')
    ty0, ty1 = g.y(10.5-.62), g.y(10.5+.62)
    out.append(rect(x0, ty0, w, ty1-ty0, "url(#trench)"))
    out.append(f'<path d="M{num(x0)} {num(ty0)}H{num(x1)}" stroke="#000" stroke-opacity=".25" stroke-width="1"/>')
    # holes
    cx0, cx1 = g.x(-.5), g.x(g.cols-.5)
    for r0, r1 in ((2.5, 9.5), (11.5, 18.5)):
        out.append(rect(cx0, g.y(r0), cx1-cx0, g.y(r1)-g.y(r0), "url(#holes)"))
    for r in (0, 1, 20, 21):
        out.append(rect(g.x(.5), g.y(r-.5), g.x(g.cols-1.5)-g.x(.5), p, "url(#rail)"))
    # rail stripes and polarity marks
    for r, col in ((-.62, c["red"]), (1.62, c["blue"]), (19.38, c["blue"]), (21.62, c["red"])):
        out.append(f'<path d="M{num(g.x(.6))} {num(g.y(r))}H{num(g.x(g.cols-1.6))}" stroke="{col}" '
                   f'stroke-width="{num(.13*p)}"/>')
    s = .22*p
    for r, sign, col in ((0, "+", c["red"]), (1, "-", c["blue"]), (20, "-", c["blue"]), (21, "+", c["red"])):
        for cc in (-.85, g.cols-1+.85):
            x, y = g.xy(cc, r)
            d = f"M{num(x-s)} {num(y)}h{num(2*s)}" + (f"M{num(x)} {num(y-s)}v{num(2*s)}" if sign == "+" else "")
            out.append(f'<path d="{d}" stroke="{col}" stroke-width="{num(.11*p)}"/>')
    out.append(rect(x0, y0, w, h, "url(#vignette)", .7*p))
    return "".join(out)


def printing(g, c, skip):
    """Column numbers and row letters, as moulded into a real board."""
    p = g.p
    size = .56*p
    out, defs, widths = [], [], {}

    def glyph_id(ch):
        if ch not in widths:
            d, w, _, _ = text_path(FONT, ch, size, variations={"wght": 520})
            widths[ch] = w
            defs.append(f'<path id="t{ch}" d="{short(d)}"/>')
        return f"t{ch}", widths[ch]

    def label(text, x, y):
        parts = [glyph_id(ch) for ch in text]
        x -= sum(w for _, w in parts)/2
        for gid, w in parts:
            out.append(use(gid, x, y+size*.36))
            x += w

    for col in range(g.cols):
        n = col + 1
        if n != 1 and n % 5:
            continue
        for r in (2.08, 18.92):
            if any((col+d, r < 10) in skip for d in (-1, 0, 1)):
                continue
            label(str(n), g.x(col), g.y(r))
    letters = "abcdefghijklmn"
    for i, r in enumerate([*range(3, 10), *range(12, 19)]):
        for cc in (-1.1, g.cols-1+1.1):
            label(letters[i], g.x(cc), g.y(r))
    return f'<g fill="{c["print"]}">{"".join(out)}</g>', "".join(defs)


def led(g, x, y, colour, horizontal=False):
    """A 3 mm LED seen from above, legs in the holes one row above and below (or left and right)."""
    p = g.p
    legs = f"M{num(x-p)} {num(y)}H{num(x+p)}" if horizontal else f"M{num(x)} {num(y-p)}V{num(y+p)}"
    out = [
        f'<path d="{legs}" stroke="url(#tinline)" stroke-width="{num(.16*p)}"/>',
        dot(x+.1*p, y+.2*p, .72*p, "#000", ' opacity=".28"'),
        dot(x, y, .7*p, mix(colour, "#000000", .35)),
        dot(x, y, .6*p, colour, ' opacity=".9"'),
        dot(x, y, .6*p, "url(#dome)"),
        rect(x-.12*p, y-.05*p, .24*p, .2*p, "#000", .03*p, ' opacity=".45"'),
        f'<ellipse cx="{num(x-.22*p)}" cy="{num(y-.25*p)}" rx="{num(.2*p)}" ry="{num(.12*p)}" '
        f'fill="#fff" opacity=".75" transform="rotate(-35 {num(x-.22*p)} {num(y-.25*p)})"/>',
    ]
    return "".join(out)


def led_lit(g, x, y, colour, hid):
    p = g.p
    return (dot(x, y, 3.2*p, f"url(#{hid})")
            + dot(x, y, .6*p, mix(colour, "#ffffff", .55))
            + dot(x, y, .34*p, "#ffffff", ' opacity=".9"'))


def chip(g, c, c0, n, label, r_top=9, r_bot=12):
    """A DIP package straddling the trench, notch to the left, legs in the holes."""
    p = g.p
    x0, x1 = g.x(c0)-.62*p, g.x(c0+n-1)+.62*p
    y0, y1 = g.y(r_top)+.32*p, g.y(r_bot)-.32*p
    out = []
    legs = "".join(f"M{num(g.x(c0+i)-.17*p)} {num(g.y(r_top)-.08*p)}h{num(.34*p)}v{num(.5*p)}h{num(-.34*p)}Z"
                   f"M{num(g.x(c0+i)-.17*p)} {num(g.y(r_bot)-.42*p)}h{num(.34*p)}v{num(.5*p)}h{num(-.34*p)}Z"
                   for i in range(n))
    out.append(f'<path d="{legs}" fill="url(#tinline)" stroke="#000" stroke-opacity=".35" stroke-width=".5"/>')
    out.append(rect(x0+.14*p, y0+.28*p, x1-x0, y1-y0, "#000", .14*p, ' opacity=".35"'))
    out.append(rect(x0, y0, x1-x0, y1-y0, "url(#chipside)", .14*p))
    out.append(rect(x0+.1*p, y0+.08*p, x1-x0-.2*p, y1-y0-.24*p, "url(#chiptop)", .1*p))
    my = (y0+y1)/2
    out.append(f'<path d="M{num(x0)} {num(my-.36*p)}a{num(.36*p)} {num(.36*p)} 0 0 1 0 {num(.72*p)}Z" fill="#0b0c0e"/>')
    out.append(dot(x0+.55*p, y1-.55*p, .14*p, "#0d0e10"))
    size = min(.62*p, (x1-x0-1.4*p)/max(1, len(label))*1.6)
    d, w, _, _ = text_path(FONT, label, size, variations={"wght": 560})
    out.append(f'<path d="{short(d)}" fill="{c["mark"]}" opacity=".85" transform="translate({num((x0+x1)/2-w/2+.2*p)} {num(my+size*.36)})"/>')
    return "".join(out)


def resistor(g, a, b, bands):
    """An axial resistor lying flat between two holes."""
    p = g.p
    (x0, y0), (x1, y1) = g.xy(*a), g.xy(*b)
    L = math.dist((x0, y0), (x1, y1))
    ang = math.degrees(math.atan2(y1-y0, x1-x0))
    mx, my = (x0+x1)/2, (y0+y1)/2
    bl = 1.75*p
    body = [f'<path d="M{num(-L/2)} 0H{num(L/2)}" stroke="url(#tinline)" stroke-width="{num(.16*p)}"/>',
            rect(-bl/2+.08*p, -.34*p+.16*p, bl, .68*p, "#000", .3*p, ' opacity=".3"'),
            rect(-bl/2, -.36*p, bl, .72*p, "url(#resbody)", .32*p)]
    for i, col in enumerate(bands):
        bx = -bl/2 + .38*p + i*.3*p + (.18*p if i == len(bands)-1 else 0)
        body.append(rect(bx, -.36*p, .14*p, .72*p, col))
    body.append(rect(-bl/2+.2*p, -.28*p, bl-.4*p, .12*p, "#fff", .06*p, ' opacity=".45"'))
    return f'<g transform="translate({num(mx)} {num(my)}) rotate({num(ang)})">{"".join(body)}</g>'


def ecap(g, c0, c1, r, legs):
    """An electrolytic capacitor lying on its side, legs bent down into two holes."""
    p = g.p
    xa, xb, y = g.x(c0), g.x(c1), g.y(r)
    R = .78*p
    out = [f'<path d="M{num(xb)} {num(y-.3*p)}L{num(g.x(legs[0][0]))} {num(g.y(legs[0][1]))}'
           f'M{num(xb)} {num(y+.3*p)}L{num(g.x(legs[1][0]))} {num(g.y(legs[1][1]))}" '
           f'stroke="url(#tinline)" stroke-width="{num(.15*p)}" stroke-linecap="round"/>',
           rect(xa+.14*p, y-R+.28*p, xb-xa, 2*R, "#000", .3*p, ' opacity=".3"'),
           rect(xa, y-R, xb-xa, 2*R, "url(#capsleeve)", .3*p),
           rect(xa+.35*p, y-R*.78, xb-xa-.5*p, R*.5, "#c3ccd8", .1*p, ' opacity=".8"'),
           f'<path d="{"".join(f"M{num(xa+(.7+k*.55)*p)} {num(y-R*.53)}h{num(.25*p)}" for k in range(int((xb-xa)/p/.55)-1))}" '
           f'stroke="#1b2536" stroke-width="{num(.09*p)}"/>',
           f'<ellipse cx="{num(xa+.05*p)}" cy="{num(y)}" rx="{num(.22*p)}" ry="{num(R*.92)}" fill="url(#tin)"/>']
    return "".join(out)


def ceramic(g, a, b):
    p = g.p
    (x0, y0), (x1, y1) = g.xy(*a), g.xy(*b)
    mx, my = (x0+x1)/2, (y0+y1)/2
    return (f'<path d="M{num(x0)} {num(y0)}L{num(x1)} {num(y1)}" stroke="url(#tinline)" stroke-width="{num(.15*p)}"/>'
            + f'<ellipse cx="{num(mx+.1*p)}" cy="{num(my+.2*p)}" rx="{num(.62*p)}" ry="{num(.5*p)}" fill="#000" opacity=".3"/>'
            + f'<ellipse cx="{num(mx)}" cy="{num(my)}" rx="{num(.62*p)}" ry="{num(.5*p)}" fill="url(#ceramic)"/>')


def button(g, cx, cy):
    """A 6 mm tactile switch: held down, it feeds ones into the register."""
    p = g.p
    x, y = g.xy(cx, cy)
    s = 1.25*p
    return (rect(x-s+.14*p, y-s+.26*p, 2*s, 2*s, "#000", .2*p, ' opacity=".3"')
            + rect(x-s, y-s, 2*s, 2*s, "url(#tin)", .18*p)
            + "".join(dot(x+dx*s*.72, y+dy*s*.72, .12*p, "#6d737b") for dx in (-1, 1) for dy in (-1, 1))
            + dot(x, y, .82*p, "#15171a")
            + f'<g class="press">{dot(x, y, .66*p, "url(#knob)")}</g>')


def side_parts(g, c):
    """The clock (a 555 on the left) and the register (a 74HC164 on the right) with their few parts."""
    n = g.cols
    red, black = "#e1382e", "#2a2c30"
    out = []
    wire_items = [
        ([(1, 0), (1, 8)], red), ([(1, 20), (1, 13)], black),
        ([(n-1, 0), (n-1, 8)], red), ([(n-1, 20), (n-1, 13)], black),
    ]
    clock = [(6, 12), (6, 11.05), (6.6, 10.5), (n-8.6, 10.5), (n-8, 9.95), (n-8, 9)]
    w_svg, w_defs, ids = wires(g, c, wire_items + [(clock, c["clock"])], "pw")
    out.append(w_svg)
    out.append(resistor(g, (2, 4), (6, 4), ["#8a5a2b", "#1b1b1b", "#e2462f", "#c8a24a"]))
    out.append(resistor(g, (2, 6), (6, 6), ["#f0c02a", "#6d4ad1", "#e2462f", "#c8a24a"]))
    out.append(chip(g, c, 2, 4, "NE555"))
    out.append(ecap(g, 1.9, 4.3, 14.6, [(5, 14), (5, 15)]))
    out.append(ceramic(g, (6, 13), (6, 14)))
    out.append(chip(g, c, n-7, 7, "74HC164"))
    out.append(ceramic(g, (n-3, 13), (n-3, 14)))
    out.append(resistor(g, (n-7, 6), (n-3, 6), ["#8a5a2b", "#1b1b1b", "#e2462f", "#c8a24a"]))
    out.append(button(g, n-5.5, 16))
    pulse = use(ids[-1], extra=' class="clk"')
    return "".join(out), w_defs, pulse


def letters_svg(g, c, letters):
    body, defs_all, lit, led_svg = [], [], [], []
    for i, l in enumerate(letters):
        items = [([(l["c0"]+x, l["r0"]+y) for x, y in s], mix(l["colour"], c["body"][1], c["dim"]))
                 for s in l["strokes"]]
        svg, defs, ids = wires(g, c, items, f"w{i}_")
        body.append(f'<g>{svg}</g>')
        defs_all.append(defs)
        colour = l["colour"]
        hid = f"h{i}"
        defs_all.append(halo(hid, colour))
        cx = g.x(l["c0"] + round(l["w"]/2))
        cy = g.y(2 if l["row"] == 0 else 19)
        led_svg.append(led(g, cx, cy, colour))
        bright = mix(colour, "#ffffff", c["lift"])
        on = []
        # light washing over the board around the letter
        lx0, ly0 = g.xy(l["c0"], l["r0"])
        lx1, ly1 = g.xy(l["c0"]+l["w"], l["r0"]+6)
        glow = []
        if c["wash"] != "0":
            glow.append(f'<ellipse cx="{num((lx0+lx1)/2)}" cy="{num((ly0+ly1)/2)}" '
                      f'rx="{num((lx1-lx0)/2+2.2*g.p)}" ry="{num((ly1-ly0)/2+2*g.p)}" fill="url(#{hid})" opacity="{c["wash"]}"/>')
        glow.append(led_lit(g, cx, cy, colour, hid))
        on.append(f'<g class="lamp">{"".join(glow)}</g>')
        wids = [w for w in ids if w]
        on += [use(w, extra=f' class="fill lg" stroke="{colour}"') for w in wids]
        on += [use(w, extra=f' class="fill lb" stroke="{bright}"') for w in wids]
        on += [use(w, extra=' class="fill lc"') for w in wids]
        on += [use(w, extra=' class="bead"') for w in wids]
        lit.append(f'<g style="--t:{i}">{"".join(on)}</g>')
    return "".join(body), "".join(led_svg), "".join(lit), "".join(defs_all)


def tape(role, c, y_top):
    """The role on a strip of label-maker tape stuck under the board."""
    runs = NP.spans(role)
    fonts = {False: FONT, True: FONT}
    axes = {False: {"wght": 540}, True: {"wght": 760}}
    for size in range(27, 10, -1):
        lines = rich_lines(runs, fonts, size, 600, axes)
        if len(lines) <= 2 and all(w <= 600 for _, w in lines):
            break
    for width in range(590, 280, -10):
        narrower = rich_lines(runs, fonts, size, width, axes)
        if len(narrower) > len(lines):
            break
        lines = narrower
    widest = max((w for _, w in lines), default=0)
    lh = size*1.22
    pad_x, pad_y = size*1.1, size*.5
    tw, th = widest + 2*pad_x, len(lines)*lh + 2*pad_y
    x0 = (W - tw)/2
    out = [rect(x0+2, y_top+3, tw, th, "#000", 2, ' opacity=".22"'),
           rect(x0, y_top, tw, th, "url(#tape)", 1.5, ' stroke="#000" stroke-opacity=".12" stroke-width=".6"'),
           rect(x0, y_top+1.2, tw, th*.32, "#fff", 1.2, ' opacity=".22"')]
    for i, (row, w) in enumerate(lines):
        svg, _ = rich_path(row, fonts, size, axes, {False: c["ink"], True: c["ink"]})
        svg = short(svg)
        out.append(f'<g transform="translate({num((W-w)/2)} {num(y_top+pad_y+lh*i+size*.98)})">{svg}</g>')
    return f'<g transform="rotate(-.6 {num(W/2)} {num(y_top+th/2)})">{"".join(out)}</g>', th


def css(n, dt, ticks, hold):
    """A shift register clocked by the 555: while the button holds its input high, every tick shifts a 1 in,
    so the next letter fills with light from end to end and its LED latches on. Released, it shifts 0s in
    and the light drains out of the letters in the same order. Every letter runs the same keyframes, one
    tick later than the one before (--t)."""
    T = ticks*dt

    def pc(t):
        return f"{t/T*100:.2f}%"

    run, full = .8*dt, (n+hold)*dt
    return f"""
.ws{{stroke:#000;opacity:var(--ws);stroke-width:calc(var(--p)*.78);transform:translate(calc(var(--p)*.14),calc(var(--p)*.24))}}
.we{{stroke-width:calc(var(--p)*.7)}}.wb{{stroke-width:calc(var(--p)*.52)}}
.wh{{stroke-width:calc(var(--p)*.17);opacity:.85;transform:translate(calc(var(--p)*-.07),calc(var(--p)*-.1))}}
.lg{{stroke-width:calc(var(--p)*var(--gw));opacity:var(--go);stroke-linecap:round}}.lb{{stroke-width:calc(var(--p)*.54)}}
.lc{{stroke:#fff;stroke-width:calc(var(--p)*var(--cw));opacity:.9;transform:translate(calc(var(--p)*-.07),calc(var(--p)*-.1))}}
.fill,.bead,.lamp{{animation:fill {T:.2f}s linear infinite backwards;animation-delay:calc(var(--t)*{dt:.3f}s)}}
.fill{{stroke-dasharray:100 100}}
@keyframes fill{{0%{{stroke-dashoffset:100}}{pc(run)},{pc(full)}{{stroke-dashoffset:0}}{pc(full+run)},100%{{stroke-dashoffset:-100}}}}
.bead{{stroke:#fff;stroke-width:var(--bw);stroke-linecap:round;stroke-dasharray:7 200;animation-name:bead}}
@keyframes bead{{0%{{stroke-dashoffset:7;opacity:1}}{pc(run)}{{stroke-dashoffset:-93;opacity:1}}{pc(run+.05*dt)},100%{{stroke-dashoffset:-93;opacity:0}}}}
.lamp{{opacity:0;animation-name:lamp}}
@keyframes lamp{{0%,{pc(.7*dt)}{{opacity:0}}{pc(.85*dt)},{pc(full+.6*dt)}{{opacity:1}}{pc(full+.8*dt)},100%{{opacity:0}}}}
.clk{{stroke:#fff;stroke-width:var(--bw);stroke-linecap:round;stroke-dasharray:0 100;opacity:0;
 animation:clk {dt:.3f}s linear infinite}}
@keyframes clk{{0%{{stroke-dasharray:0 100;stroke-dashoffset:0;opacity:.9}}
 55%{{stroke-dasharray:9 100;stroke-dashoffset:-100;opacity:.9}}56%,100%{{opacity:0}}}}
.tick{{animation:tick {dt:.3f}s steps(1,end) infinite}}
@keyframes tick{{0%{{opacity:1}}45%,100%{{opacity:0}}}}
.press{{transform-box:fill-box;transform-origin:center;animation:press {T:.2f}s linear infinite}}
@keyframes press{{0%,{pc(full-.6*dt)}{{transform:scale(.84)}}{pc(full-.5*dt)},{pc(T-.1*dt)}{{transform:none}}100%{{transform:scale(.84)}}}}
@media(prefers-reduced-motion:reduce){{.fill,.lamp{{animation:none;stroke-dashoffset:0;opacity:1}}
.lg{{opacity:var(--go)}}.lc{{opacity:.9}}.bead,.clk,.tick{{animation:none;opacity:0}}.press{{animation:none}}}}
"""


def defs(g, c):
    p = g.p
    hs = .38*p
    holes = (f'<pattern id="holes" patternUnits="userSpaceOnUse" x="{num(g.ox-p/2)}" y="{num(g.oy-p/2)}" '
             f'width="{num(p)}" height="{num(p)}">'
             + rect(p/2-hs/2, p/2-hs/2+.5, hs, hs, c["bevel"], .06*p, ' opacity=".35"')
             + rect(p/2-hs/2, p/2-hs/2, hs, hs, c["hole"], .06*p) + '</pattern>')
    rail = (f'<pattern id="rail" patternUnits="userSpaceOnUse" x="{num(g.x(1)-p/2)}" y="{num(g.oy-p/2)}" '
            f'width="{num(6*p)}" height="{num(p)}">'
            + "".join(rect(k*p+p/2-hs/2, p/2-hs/2+.5, hs, hs, c["bevel"], .06*p, ' opacity=".35"')
                      + rect(k*p+p/2-hs/2, p/2-hs/2, hs, hs, c["hole"], .06*p) for k in range(5))
            + '</pattern>')
    return "".join([
        grad("body", c["body"]),
        f'<radialGradient id="vignette" cx=".5" cy=".45" r=".75"><stop offset=".45" stop-opacity="0"/>'
        f'<stop offset="1" stop-opacity="{c["vignette"]}"/></radialGradient>', grad("trench", c["trench"]), holes, rail,
        grad("tin", ("#f4f5f2", "#a9adb0", "#dfe1e0", "#8c9094")),
        grad("tinline", ("#e9ebe8", "#9ea3a7", "#d6d8d6"), "diagonal"),
        grad("chiptop", c["chip"][:2]), grad("chipside", (c["chip"][0], c["chip"][2])),
        grad("resbody", ("#a9d0f0", "#6fa6d6", "#4b7fb3")),
        grad("ceramic", ("#ffd27a", "#e7922e", "#b86420")),
        grad("tape", c["tape"]),
        grad("capsleeve", ("#3a5274", "#22324b", "#0d1420", "#1b283c")),
        '<radialGradient id="captop" cx=".35" cy=".3"><stop stop-color="#f4f6f8"/><stop offset="1" stop-color="#9aa2ab"/></radialGradient>',
        '<radialGradient id="knob" cx=".38" cy=".32"><stop stop-color="#5a5f66"/><stop offset="1" stop-color="#1c1e22"/></radialGradient>',
        '<radialGradient id="dome" cx=".38" cy=".34"><stop stop-color="#fff" stop-opacity=".55"/>'
        '<stop offset=".55" stop-color="#fff" stop-opacity=".08"/><stop offset="1" stop-color="#000" stop-opacity=".25"/></radialGradient>',
        halo("hclock", "#ff3b2e"),
    ])


def banner(cfg, c, theme):
    g, letters = layout(cfg["name"])
    n = len(letters)
    dt = min(.3, 4.6/max(1, n))
    hold = 6
    ticks = 2*n + hold + 2
    p = g.p
    skip = set()
    for l in letters:
        skip.add((l["c0"] + round(l["w"]/2), l["row"] == 0))
    label = NP.esc(" — ".join(filter(None, [cfg["name"], NP.plain(cfg["role"])])))
    body, leds, lit, ldefs = letters_svg(g, c, letters)
    parts, pdefs, pulse = side_parts(g, c)
    printed, tdefs = printing(g, c, skip)
    clock_led = (led(g, g.x(4), g.y(17), "#e8352b", horizontal=True)
                 + f'<g class="tick">{led_lit(g, g.x(4), g.y(17), "#e8352b", "hclock")}</g>')
    power_led = (led(g, g.x(g.cols-5), g.y(4), "#2fd46a", horizontal=True)
                 + led_lit(g, g.x(g.cols-5), g.y(4), "#2fd46a", "hpower"))
    y_bottom = g.y(22.5) + .32*p
    tape_svg, th = ("", 0)
    if cfg["role"]:
        tape_svg, th = tape(cfg["role"], c, y_bottom - .9*p)
    H = math.ceil(max(y_bottom + 4, y_bottom - .9*p + th + 6))
    style = (f"svg{{--ws:{c['shadow']};--bw:{num(.3*p)}px;--p:{p:.3f}px;--gw:{c['glow_w']};--go:{c['glow']};"
             f"--cw:{c['core']}}}" + css(n, dt, ticks, hold))
    return "".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {W} {H}" '
        f'role="img" aria-label="{label}"><title>{label}</title>',
        f'<style>{style}</style><defs>{defs(g, c)}{halo("hpower", "#2fd46a")}{ldefs}{pdefs}{tdefs}</defs>',
        board(g, c), printed, parts, body, leds, clock_led, power_led, pulse, lit, tape_svg, '</svg>',
    ])


def link_svg(label, theme):
    """A DIP chip with the link printed on its back."""
    text = label.upper()
    size = fit(FONT, text, 12.5, 230, variations={"wght": 620})
    d, width, _, _ = text_path(FONT, text, size, tracking=.6, variations={"wght": 620})
    d = re.sub(r"\d+\.\d+", lambda m: num(float(m.group())), d)
    w = max(58, math.ceil(width + 44))
    h = 46
    pitch = 10
    count = max(2, int((w - 18) // pitch))
    lx = (w - pitch*(count-1))/2
    legs = "".join(f"M{num(lx+i*pitch-2)} 2h4v9h-4ZM{num(lx+i*pitch-2)} 35h4v9h-4Z" for i in range(count))
    body_top = ("#3a3e45", "#2a2d33") if theme == "dark" else ("#34373c", "#1e2024")
    return "".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'role="img" aria-label="{NP.esc(label)}">',
        '<defs>', grad("t", ("#f2f3f1", "#a3a8ac", "#dcdedd"), "horizontal"),
        grad("b", body_top), '</defs>',
        f'<path d="{legs}" fill="url(#t)"/>',
        rect(3, 9.5, w-5, 28, "#000", 3, ' opacity=".3"'),
        rect(2, 8, w-4, 28, "#111316", 3),
        rect(3, 8.6, w-6, 25.6, "url(#b)", 2.4),
        rect(4, 9.2, w-8, 1, "#fff", .5, ' opacity=".14"'),
        '<path d="M2 16.5a5.5 5.5 0 0 1 0 11Z" fill="#0b0c0e"/>',
        dot(11.5, 30.5, 1.9, "#101114"),
        f'<path fill="#d7dadd" transform="translate({num((w-width)/2+2.5)} {num(22+.36*size)})" d="{d}"/>',
        '</svg>',
    ])


def main():
    cfg = NP.config()
    for theme, c in THEMES.items():
        NP.write(theme, banner(cfg, c, theme))
        for i, link in enumerate(NP.links()):
            NP.write_link(i, theme, link_svg(link["label"], theme))


if __name__ == "__main__":
    main()
