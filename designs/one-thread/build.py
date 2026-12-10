#!/usr/bin/env python3
"""One Thread: the name wound in a single continuous thread around nails.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs one-thread

The name is set in Anton capitals on one or two lines (thread.py picks the biggest fit), nails stand on
every letter outline, and one thread is wound through all of them by a greedy walk that fills each letter.
The banner is one SVG: the board, every chord as a <line> in groups that fade in along the winding and
flash as a glint runs along the thread (CSS keyframes, no raster), and the role and "before" lines under
the board, set in Inter and Instrument Serif. Each link becomes a thin pill led by a nail, as in the original
README (link_svg). Needs numpy, scipy, Pillow, fontTools and uharfbuzz.
"""
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nameplate as NP
import thread
from nptext import measure, missing, text_path, wrap

CFG = NP.config()
NAME = CFG["name"]
W = thread.W

T_WIND = 7.0  # seconds the thread takes to wind the whole name
T_GLINT = 12.0  # seconds a glint takes to run the whole thread
GLINT_PERIOD = 16.0
GLINT_FROM = T_WIND + 1.2
CHUNK = 12  # chords per animated group
LIGHT_ANGLE = 115  # degrees; direction the light comes along

INTER = NP.font("Inter", "Inter[opsz,wght].ttf")
SERIF_I = NP.font("InstrumentSerif", "InstrumentSerif-Italic.ttf")
MONO = NP.font("GeistMono", "GeistMono[wght].ttf")

# the thread is dyed along its length: `dye` are colour stops from the first nail to the last
THEMES = {
    "dark": dict(dye=["#ff8f3a", "#f0523b", "#e8366e"], hot="#ffe7d6", alpha=0.34, nail="#d9cdb2", nail_o=0.95,
                 board_a="#10161d", board_b="#0c1117", edge="#232d3a", screw="#1b2430",
                 fg="#e6edf3", muted="#8b949e", line="#ff5a42", hem=0.8),
    "light": dict(dye=["#d8560c", "#c4200f", "#a30f48"], hot="#ff9d86", alpha=0.50, nail="#3b352e", nail_o=0.9,
                  board_a="#f8f4ec", board_b="#f3eee3", edge="#e2dacb", screw="#e6dfd0",
                  fg="#1f2328", muted="#656d76", line="#c4200f", hem=0.85),
}

# The role and "before" lines under the board, as in the original README: Inter 500 and Instrument Serif
# italic on desktop, close under the board and close together; on a phone (the banner is shown at ~0.42x) the
# role alone, as large as fits in the same height, so it stays readable.
ROLE = dict(font=INTER, size=22, var={"wght": 500, "opsz": 22}, track=-0.2)
BEFORE = dict(font=SERIF_I, size=21, var=None, track=0.0)
TEXT_W = 780  # widest a text line may be
GAP = 24  # from the board to the first ink of the text (desktop)
LEAD = 32  # from the role's last baseline to the "before" line's
PAD = 6  # from the last ink to the bottom of the banner
PHONE_W, PHONE_GAP, PHONE_PAD = 800, 14, 10  # the same on a phone, in banner px
PHONE_SIZES = range(42, 27, -1)  # the phone's role: the largest of these that fits ...
PHONE_SLACK = 8  # ... in the desktop text's height plus this (more space under the board on desktop)
PHONE = 520  # below this image width: thicker thread, no caption, the phone text block


def fmt(v):
    s = f"{v:.1f}"
    return s[:-2] if s.endswith(".0") else s


def dye_at(stops, f):
    rgb = [tuple(int(s[i:i + 2], 16) for i in (1, 3, 5)) for s in stops]
    x = min(max(f, 0), 1) * (len(rgb) - 1)
    k = min(int(x), len(rgb) - 2)
    u = x - k
    return "#" + "".join(f"{round(rgb[k][c] + (rgb[k + 1][c] - rgb[k][c]) * u):02x}" for c in range(3))


def thread_points(data):
    """The whole thread as one list of points, the chord indices of the hops, and where each letter starts."""
    pts, starts, hops = [], [], set()
    for L in data["order"]:
        if pts:
            hops.add(len(pts) - 1)  # the hop from the last letter into this one
        starts.append(len(pts))
        hops.update(len(pts) + h for h in L["hops"])
        pts += [tuple(L["nails"][i]) for i in L["seq"]]
    return pts, starts, hops


def balanced(text, spec, size, max_w):
    """wrap() with the line count it needs at max_w, but lines as even as possible (no lone last word)."""
    lines = wrap(spec["font"], text, size, max_w, spec["track"], spec["var"])
    if len(lines) < 2:
        return lines
    lo, hi = max_w / len(lines), max_w
    for _ in range(12):
        mid = (lo + hi) / 2
        if len(wrap(spec["font"], text, size, mid, spec["track"], spec["var"])) == len(lines):
            hi = mid
        else:
            lo = mid
    return wrap(spec["font"], text, size, hi, spec["track"], spec["var"])


def ink_y(d):
    """Top and bottom of a text path's points (curve control points included, so a hair generous)."""
    ys = []
    for cmd, args in re.findall(r"([A-Za-z])([^A-Za-z]*)", d):
        v = [float(n) for n in re.findall(r"-?\d*\.?\d+", args)]
        ys += v if cmd == "V" else [] if cmd == "H" else v[1::2]
    return (min(ys), max(ys)) if ys else (0.0, 0.0)


def lines_svg(text, spec, size, max_w, fill, y0, lh):
    """Centred, wrapped lines of plain text from baseline y0. Returns (svg, last baseline, ink top, ink bottom)."""
    out, y, top, bot = [], y0 - lh, math.inf, -math.inf
    for ln in balanced(text, spec, size, max_w):
        d, w, _, _ = text_path(spec["font"], ln, size, spec["track"], spec["var"])
        y += lh
        a, b = ink_y(d)
        top, bot = min(top, y + a), max(bot, y + b)
        out.append(f'<path transform="translate({(W - w) / 2:.1f} {y:.1f})" d="{d}" fill="{fill}"/>')
    return "".join(out), y, top, bot


def text_block(theme):
    """The role and 'before' lines (desktop) and the role alone, larger (phone), in one height, each ending
    PAD above the bottom. Returns (desktop svg, phone svg, height)."""
    t = THEMES[theme]
    role, before = NP.plain(CFG["role"]), NP.plain(CFG["before"])
    desk, top, bot, y = [], math.inf, -math.inf, None
    if role:
        svg, y, top, bot = lines_svg(role, ROLE, ROLE["size"], TEXT_W, t["fg"], 0, 30)
        desk.append(svg)
    if before:
        svg, y, a, bot = lines_svg(before, BEFORE, BEFORE["size"], TEXT_W, t["muted"], y + LEAD if role else 0, 29)
        desk.append(svg)
        top = min(top, a)
    if not desk:
        return "", "", 0
    hd = GAP + bot - top + PAD
    text, spec, key = (role, ROLE, "fg") if role else (before, BEFORE, "muted")
    for size in PHONE_SIZES:
        mob, _, a, b = lines_svg(text, spec, size, PHONE_W, t[key], 0, size * 1.25)
        if PHONE_GAP + b - a + PHONE_PAD <= hd + PHONE_SLACK:
            break
    h = math.ceil(max(hd, PHONE_GAP + b - a + PHONE_PAD))
    return (f'<g transform="translate(0 {h - PAD - bot:.1f})">{"".join(desk)}</g>',
            f'<g transform="translate(0 {h - PHONE_PAD - b:.1f})">{mob}</g>', h)


def stage_svg(data, theme):
    t = THEMES[theme]
    H = data["H"]
    pts, starts, hops = thread_points(data)
    n_chords = len(pts) - 1
    lens = [math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(n_chords)]
    total = sum(lens)
    cum = [0.0]
    for v in lens:
        cum.append(cum[-1] + v)

    def lit(a, b):
        # silk catches the light by direction: chords near the light's perpendicular are bright, near its direction dim
        ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180
        d = abs(((ang - LIGHT_ANGLE) + 90) % 180 - 90)  # 0 = along the light
        return "b" if d > 55 else ("c" if d < 22 else "")

    desk, mob, block = text_block(theme)
    total_h = H + block
    BW = data["BW"]
    bx = (W - BW) / 2
    k = thread.glyphs.SCALE

    groups = (n_chords + CHUNK - 1) // CHUNK
    mobile_a = min(0.85, t["alpha"] * 1.7)
    css = f"""
.k{{color:var(--c);fill:none;stroke:currentColor;stroke-width:1.05;stroke-opacity:{t['alpha']};opacity:0;
animation:on .5s ease-out both,gl {GLINT_PERIOD}s linear infinite}}
.b{{stroke-opacity:{min(1, t['alpha'] * 1.5):.2f}}}.c{{stroke-opacity:{t['alpha'] * 0.6:.2f}}}
.h{{stroke-opacity:{t['hem']};stroke-width:1.2}}
.tp{{visibility:hidden}}
@keyframes on{{0%{{opacity:0;color:{t['hot']}}}30%{{opacity:1}}100%{{opacity:1;color:var(--c)}}}}
@keyframes gl{{0%,6%,100%{{color:var(--c)}}2.2%{{color:{t['hot']}}}}}
@media (max-width:{PHONE}px){{.k{{stroke-width:2.2;stroke-opacity:{mobile_a:.2f}}}.b{{stroke-opacity:.9}}.c{{stroke-opacity:{mobile_a * 0.6:.2f}}}.h{{stroke-width:2.6}}.cap,.td{{visibility:hidden}}.tp{{visibility:visible}}}}
@media (prefers-reduced-motion:reduce){{.k{{animation:none;opacity:1}}}}
"""
    label = NP.esc(f"{NAME}: the name wound with one continuous red thread around nails."
                   + (f" {NP.plain(CFG['role'])}" if CFG["role"] else ""))
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {total_h}" width="{W}" height="{total_h}" role="img" aria-label="{label}">',
           f"<title>{label}</title>",
           f'<defs><radialGradient id="bd" cx=".5" cy=".42" r=".78"><stop offset="0" stop-color="{t["board_a"]}"/><stop offset="1" stop-color="{t["board_b"]}"/></radialGradient></defs>',
           f"<style>{css}</style>",
           f'<rect x="{fmt(bx + .5)}" y=".5" width="{BW - 1}" height="{H - 1}" rx="12" fill="url(#bd)" stroke="{t["edge"]}"/>']
    for sx in (bx + 13, bx + BW - 13):
        for sy in (13, H - 13):
            out.append(f'<circle cx="{fmt(sx)}" cy="{sy}" r="2.8" fill="{t["screw"]}"/>')

    for g in range(groups):
        a, b = g * CHUNK, min(n_chords, (g + 1) * CHUNK)
        delay = 0.3 + T_WIND * cum[a] / total
        gdelay = GLINT_FROM + T_GLINT * a / n_chords
        items = []
        for i in range(a, b):
            p, q = pts[i], pts[i + 1]
            cls = "h" if i in hops else lit(p, q)
            c = f' class="{cls}"' if cls else ""
            items.append(f'<line{c} x1="{fmt(p[0])}" y1="{fmt(p[1])}" x2="{fmt(q[0])}" y2="{fmt(q[1])}"/>')
        col = dye_at(t["dye"], (cum[a] + cum[b]) / 2 / total)
        out.append(f'<g class="k" style="--c:{col};animation-delay:{delay:.2f}s,{gdelay:.2f}s">{"".join(items)}</g>')

    # the two loose ends of the thread
    (x0, y0), (x1, y1) = pts[0], pts[-1]

    def q(*v):
        return "q" + " ".join(fmt(c * k) for c in v)

    out.append(f'<g class="k" style="--c:{dye_at(t["dye"], 0)};animation-delay:0.2s,60s"><path class="h" stroke-linecap="round" d="M{fmt(x0)} {fmt(y0)}{q(-14, 4, -18, 20)}"/></g>')
    lb = data["order"][-1]["bbox"]
    ends_right = x1 > (lb[0] + lb[2]) / 2  # one-line names end on the right
    curl = q(12, 5, 9, 21) if ends_right else q(-12, 5, -9, 21)
    out.append(f'<g class="k" style="--c:{dye_at(t["dye"], 1)};animation-delay:{0.3 + T_WIND:.2f}s,60s"><path class="h" stroke-linecap="round" d="M{fmt(x1)} {fmt(y1)}{curl}"/></g>')

    nail_d = "".join(f"M{fmt(x)} {fmt(y)}h.01" for L in data["order"] for x, y in L["nails"])
    out.append(f'<path d="{nail_d}" fill="none" stroke="{t["nail"]}" stroke-opacity="{t["nail_o"]}" stroke-width="2.2" stroke-linecap="round"/>')
    n_nails = sum(len(L["nails"]) for L in data["order"])
    cap, cw, _, _ = text_path(MONO, f"ONE THREAD · {n_chords:,} CHORDS · {n_nails:,} NAILS", 9.5, 1.5, {"wght": 450})
    right = max(L["bbox"][2] for L in data["order"]) - (14 if ends_right else 0)
    out.append(f'<path class="cap" transform="translate({fmt(right - cw)} {H - 8})" d="{cap}" fill="{t["muted"]}" fill-opacity=".75"/>')
    if block:
        out.append(f'<g transform="translate(0 {H})"><g class="td">{desk}</g><g class="tp">{mob}</g></g>')
    out.append("</svg>")
    return "\n".join(out), n_chords, n_nails


LINK_MAX = 300  # widest a link button may be (px)
LINK_VAR = {"wght": 500}
LINK_TRACK = 1.3
LINK_NAMES = {"github": "GitHub", "linkedin": "LinkedIn", "x": "X", "email": "Email"}


def drawable(link, font):
    """The link's label as the font can draw it: accents it lacks folded away (é -> e), other characters it has
    no glyph for left out. If nothing is left (say, a label in Japanese), the link's kind or its host."""
    def keep(s):
        s = "".join(NP.fold(c) if missing(font, c) else c for c in " ".join(s.split()))
        return " ".join("".join(c for c in s if not missing(font, c)).split())

    host = link["url"].split("://", 1)[-1].split("/", 1)[0].split("@")[-1]
    host = host[4:] if host.startswith("www.") else host
    return keep(link["label"]) or LINK_NAMES.get(link.get("kind")) or keep(host) or "Link"


def link_text(label):
    """The label in capitals at the largest size that fits (12.5 px, else 11 px), else cut short with "…"."""
    text = label.upper()

    def width(t, s):
        return math.ceil(28 + measure(MONO, t, s, LINK_TRACK, LINK_VAR) + 18)

    size = 12.5 if width(text, 12.5) <= LINK_MAX else 11.0
    if width(text, size) > LINK_MAX:
        cut = text
        while cut and width(cut.rstrip() + "…", size) > LINK_MAX:
            cut = cut[:-1]
        text = cut.rstrip() + "…"
    return text, size


def link_svg(theme, link):
    """A link as in the original README: the label in Geist Mono capitals inside a thin pill of the thread's colour,
    led by one nail. The pill's outline touches the image's edges, so with the README's space between buttons
    they sit about as close as the original's."""
    t = THEMES[theme]
    text, size = link_text(drawable(link, MONO))
    d, w, _, _ = text_path(MONO, text, size, LINK_TRACK, LINK_VAR)
    hgt, left = 34, 28
    W_ = math.ceil(left + w + 18)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W_} {hgt}" width="{W_}" height="{hgt}" role="img" '
            f'aria-label="{NP.esc(link["label"])}">'
            f'<rect x=".6" y="1" width="{W_ - 1.2:.1f}" height="{hgt - 2}" rx="{(hgt - 2) / 2:g}" fill="none" stroke="{t["line"]}" '
            f'stroke-opacity=".75" stroke-width="1.2"/>'
            f'<circle cx="15" cy="{hgt / 2:g}" r="2.3" fill="{t["nail"]}"/>'
            f'<path transform="translate({left} {hgt / 2 + 4.5:g})" d="{d}" fill="{t["fg"]}"/></svg>')


def main():
    data = thread.run(NAME)
    for theme in THEMES:
        svg, chords, nails = stage_svg(data, theme)
        NP.write(theme, svg)
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link))
    print(f"{NAME}: {' / '.join(data['lines'])} at {data['size']:.0f} px, {chords} chords, {nails} nails")


if __name__ == "__main__":
    main()
