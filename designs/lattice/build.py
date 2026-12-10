#!/usr/bin/env python3
"""One Thread · Lattice: the name wound in one thread as a lattice of crossing strands.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs lattice

The name is set in Anton capitals on one or two lines (glyphs.plan picks the biggest fit), nails stand on
every letter outline, and one thread is wound through all of them by a greedy walk that may only lay chords
leaning 18° left or right of vertical (wind.py), so each letter fills with two crossing families of strands.
The banner is one SVG: the board, the chords as polyline paths that fade in along the winding with a glowing
needle riding the front, then the two slants brighten in turn (CSS keyframes, no raster), and the role and
"before" lines under the board in Inter and Instrument Serif. Each link becomes a stitched label (link_svg).
Needs numpy, scipy, Pillow, fontTools and uharfbuzz.
"""
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nameplate as NP
import wind
from nptext import measure, missing, text_path, wrap

CFG = NP.config()
NAME = CFG["name"]

T0 = 0.35  # first chord
T_WIND = 7.2  # seconds to wind the whole name
CHUNK = 24  # chords per animated path
SHIMMER = 9.0  # seconds for the light to swing across both slants and back

INTER = NP.font("Inter", "Inter[opsz,wght].ttf")
SERIF_I = NP.font("InstrumentSerif", "InstrumentSerif-Italic.ttf")
MONO = NP.font("GeistMono", "GeistMono[wght].ttf")

THEMES = {
    "dark": dict(dye=["#ffc062", "#ff8a3d", "#ff4f4a", "#ff3f86"], hot="#fff1dc", op=0.30, hi=0.50, lo=0.16,
                 sw=0.8, board=("#141417", "#0a0a0c"), edge="#24262c", rim="#5f4a22", head="#f1d48f",
                 fg="#e6edf3", muted="#8b949e", pill="#ff7a45", pill_bg="#15161a"),
    "light": dict(dye=["#d97706", "#dc4a12", "#cf1f3a", "#b3135f"], hot="#ffb38a", op=0.40, hi=0.62, lo=0.22,
                  sw=0.8, board=("#fffdf8", "#f6f0e6"), edge="#e8dfd0", rim="#7a6338", head="#c9a55a",
                  fg="#1f2328", muted="#656d76", pill="#d4471f", pill_bg="#fffaf3"),
}

# The role and "before" lines under the board, as in the original README: Inter 500 at 21 px and, right under
# it, Instrument Serif italic at 20 px. On a phone (the banner is shown at ~0.42x) the role alone, as large as
# fits in the same height.
ROLE = dict(font=INTER, size=21, var={"wght": 500, "opsz": 22}, track=-0.2)
BEFORE = dict(font=SERIF_I, size=20, var=None, track=0.0)
TEXT_W = 780  # widest a text line may be
GAP = 24  # from the board to the first ink of the text (desktop)
LEAD = 31  # from the role's last baseline to the "before" line's
PAD = 6  # from the last ink to the bottom of the banner
PHONE_W, PHONE_GAP, PHONE_PAD = 800, 14, 10  # the same on a phone, in banner px
PHONE_SIZES = range(42, 27, -1)  # the phone's role: the largest of these that fits ...
PHONE_SLACK = 8  # ... in the desktop text's height plus this (more space under the board on desktop)
PHONE = 520  # below this image width: thicker thread and nails, the phone text block


def fmt(v):
    s = f"{v:.1f}"
    return s[:-2] if s.endswith(".0") else s


def dye_at(stops, f):
    rgb = [tuple(int(s[i:i + 2], 16) for i in (1, 3, 5)) for s in stops]
    x = min(max(f, 0), 1) * (len(rgb) - 1)
    k = min(int(x), len(rgb) - 2)
    u = x - k
    return "#" + "".join(f"{round(rgb[k][c] + (rgb[k + 1][c] - rgb[k][c]) * u):02x}" for c in range(3))


def thread(data):
    """The whole thread as points, and for each chord its family ('a', 'b', or 'n' for runs and hops)."""
    pts, fam = [], []
    for L in data["order"]:
        if pts:
            fam.append("n")  # hop to this letter
        pts += [tuple(L["nails"][i]) for i in L["seq"]]
        fam += list(L["fam"])
    return pts, fam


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


def lines_svg(text, spec, size, max_w, fill, y0, lh, W):
    """Centred, wrapped lines of plain text from baseline y0. Returns (svg, last baseline, ink top, ink bottom)."""
    out, y, top, bot = [], y0 - lh, math.inf, -math.inf
    for ln in balanced(text, spec, size, max_w):
        d, w, _, _ = text_path(spec["font"], ln, size, spec["track"], spec["var"])
        y += lh
        a, b = ink_y(d)
        top, bot = min(top, y + a), max(bot, y + b)
        out.append(f'<path transform="translate({(W - w) / 2:.1f} {y:.1f})" d="{d}" fill="{fill}"/>')
    return "".join(out), y, top, bot


def text_block(theme, W):
    """The role and 'before' lines (desktop) and the role alone, larger (phone), in one height, each ending
    PAD above the bottom. Returns (desktop svg, phone svg, height)."""
    t = THEMES[theme]
    role, before = NP.plain(CFG["role"]), NP.plain(CFG["before"])
    desk, top, bot, y = [], math.inf, -math.inf, None
    if role:
        svg, y, top, bot = lines_svg(role, ROLE, ROLE["size"], TEXT_W, t["fg"], 0, 29, W)
        desk.append(svg)
    if before:
        svg, y, a, bot = lines_svg(before, BEFORE, BEFORE["size"], TEXT_W, t["muted"], y + LEAD if role else 0, 28, W)
        desk.append(svg)
        top = min(top, a)
    if not desk:
        return "", "", 0
    hd = GAP + bot - top + PAD
    text, spec, key = (role, ROLE, "fg") if role else (before, BEFORE, "muted")
    for size in PHONE_SIZES:
        mob, _, a, b = lines_svg(text, spec, size, PHONE_W, t[key], 0, size * 1.25, W)
        if PHONE_GAP + b - a + PHONE_PAD <= hd + PHONE_SLACK:
            break
    h = math.ceil(max(hd, PHONE_GAP + b - a + PHONE_PAD))
    return (f'<g transform="translate(0 {h - PAD - bot:.1f})">{"".join(desk)}</g>',
            f'<g transform="translate(0 {h - PHONE_PAD - b:.1f})">{mob}</g>', h)


def stage_svg(data, theme):
    t = THEMES[theme]
    W, H = data["W"], data["H"]
    pts, fam = thread(data)
    n = len(pts) - 1
    lens = [math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(n)]
    cum = [0.0]
    for v in lens:
        cum.append(cum[-1] + v)
    total = cum[-1]
    end = T0 + T_WIND

    desk, mob, block = text_block(theme, W)
    total_h = H + block
    BW = data["BW"]
    bx = (W - BW) / 2
    k = wind.glyphs.SCALE

    css = f"""
.t{{fill:none;stroke-width:{t['sw']};stroke-linecap:round}}
.fa,.fb{{stroke-opacity:{t['op']}}}.fn{{stroke-opacity:{min(1, t['op'] * 1.6):.2f}}}
.fa{{animation:sa {SHIMMER}s ease-in-out {end + 0.6:.2f}s infinite}}
.fb{{animation:sb {SHIMMER}s ease-in-out {end + 0.6:.2f}s infinite}}
@keyframes sa{{0%,50%,100%{{stroke-opacity:{t['op']}}}25%{{stroke-opacity:{t['hi']}}}75%{{stroke-opacity:{t['lo']}}}}}
@keyframes sb{{0%,50%,100%{{stroke-opacity:{t['op']}}}25%{{stroke-opacity:{t['lo']}}}75%{{stroke-opacity:{t['hi']}}}}}
.k{{opacity:0;animation:on .45s ease-out both}}
@keyframes on{{0%{{opacity:0}}100%{{opacity:1}}}}
.sp{{opacity:0;animation:sp {T_WIND:.2f}s linear {T0:.2f}s both,fl .11s steps(2) {T0:.2f}s {int(T_WIND / .11)}}}
@keyframes fl{{0%{{opacity:1}}100%{{opacity:.55}}}}
.tp{{visibility:hidden}}
@media (max-width:{PHONE}px){{.t{{stroke-width:1.9}}.fa,.fb{{stroke-opacity:{min(.9, t['op'] * 1.6):.2f}}}.nl{{stroke-width:3.4}}.nh{{stroke-width:2.2}}.td{{visibility:hidden}}.tp{{visibility:visible}}}}
@media (prefers-reduced-motion:reduce){{.k,.fa,.fb{{animation:none;opacity:1}}.sp{{visibility:hidden}}}}
"""
    label = NP.esc(f"{NAME}: the name wound in one continuous thread around nails, as a lattice of crossing strands."
                   + (f" {NP.plain(CFG['role'])}" if CFG["role"] else ""))
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {total_h}" width="{W}" height="{total_h}" role="img" aria-label="{label}">',
           f"<title>{label}</title>",
           f'<defs><radialGradient id="bd" cx=".5" cy=".45" r=".75"><stop offset="0" stop-color="{t["board"][0]}"/>'
           f'<stop offset="1" stop-color="{t["board"][1]}"/></radialGradient></defs>',
           f"<style>{css}</style>",
           f'<rect x="{fmt(bx + .5)}" y=".5" width="{BW - 1}" height="{H - 1}" rx="13" fill="url(#bd)" stroke="{t["edge"]}"/>']
    style_at = 3
    groups = {"a": [], "b": [], "n": []}
    spark = []
    for a in range(0, n, CHUNK):
        b = min(n, a + CHUNK)
        delay = T0 + T_WIND * cum[a] / total
        col = dye_at(t["dye"], (cum[a] + cum[b]) / 2 / total)
        parts = {"a": [], "b": [], "n": []}
        for i in range(a, b):
            parts[fam[i]].append((pts[i], pts[i + 1]))
        for f, segs in parts.items():
            if not segs:
                continue
            d, last = [], None
            for p, q in segs:
                if last != p:
                    d.append(f"M{fmt(p[0])} {fmt(p[1])}")
                d.append(f"L{fmt(q[0])} {fmt(q[1])}")
                last = q
            groups[f].append(f'<path class="k" stroke="{col}" style="animation-delay:{delay:.2f}s" d="{"".join(d)}"/>')
        spark.append((T_WIND * cum[b] / total, pts[b]))
    for f in "nab":
        out.append(f'<g class="t f{f}">' + "".join(groups[f]) + "</g>")
    # the two loose ends of the thread; a one-line name ends on the right of its last letter
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    lb = data["order"][-1]["bbox"]
    def q(*v):
        return "q" + " ".join(fmt(c * k) for c in v)

    curl = q(11, 5, 8, 19) if x1 > (lb[0] + lb[2]) / 2 else q(-11, 5, -8, 19)
    out.append(f'<g class="t fn"><path class="k" stroke="{dye_at(t["dye"], 0)}" style="animation-delay:{T0 - 0.2:.2f}s" d="M{fmt(x0)} {fmt(y0)}{q(-12, 5, -15, 19)}"/>'
               f'<path class="k" stroke="{dye_at(t["dye"], 1)}" style="animation-delay:{end:.2f}s" d="M{fmt(x1)} {fmt(y1)}{curl}"/></g>')
    # the needle: a hot point that follows the winding front
    kf = "".join(f"{100 * tt / T_WIND:.2f}%{{transform:translate({fmt(p[0])}px,{fmt(p[1])}px)}}" for tt, p in spark)
    css_spark = f"@keyframes sp{{0%{{opacity:1;transform:translate({fmt(x0)}px,{fmt(y0)}px)}}{kf}99%{{opacity:1}}100%{{opacity:0}}}}"
    out[style_at] = out[style_at].replace("</style>", css_spark + "</style>")
    nails = [(x, y) for L in data["order"] for x, y in L["nails"]]
    rim = "".join(f"M{fmt(x)} {fmt(y)}h.01" for x, y in nails)
    head = "".join(f"M{fmt(x - .3)} {fmt(y - .3)}h.01" for x, y in nails)
    out.append(f'<path class="nl" d="{rim}" fill="none" stroke="{t["rim"]}" stroke-width="2.3" stroke-linecap="round"/>')
    out.append(f'<path class="nh" d="{head}" fill="none" stroke="{t["head"]}" stroke-width="1.45" stroke-linecap="round"/>')
    out.append(f'<g class="sp"><circle r="5" fill="{t["hot"]}" fill-opacity=".22"/><circle r="1.9" fill="{t["hot"]}"/></g>')
    if block:
        out.append(f'<g transform="translate(0 {H})"><g class="td">{desk}</g><g class="tp">{mob}</g></g>')
    out.append("</svg>")
    return "\n".join(out), n, len(nails)


LINK_MAX = 300  # widest a link button may be (px)
LINK_VAR = {"wght": 520}
LINK_TRACK = 1.4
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
    """The label in capitals at the largest size that fits (12 px, else 10.5 px), else cut short with "…"."""
    text = label.upper()

    def width(t, s):
        return math.ceil(measure(MONO, t, s, LINK_TRACK, LINK_VAR) + 30)

    size = 12.0 if width(text, 12.0) <= LINK_MAX else 10.5
    if width(text, size) > LINK_MAX:
        cut = text
        while cut and width(cut.rstrip() + "…", size) > LINK_MAX:
            cut = cut[:-1]
        text = cut.rstrip() + "…"
    return text, size


def link_svg(theme, link):
    """A link as a stitched label, as in the original README: a dashed running stitch around a soft tab, the label
    in Geist Mono capitals. The tab fills the image's width, so with the README's space between buttons they sit
    4 px apart, like the original's."""
    t = THEMES[theme]
    text, size = link_text(drawable(link, MONO))
    d, w, _, _ = text_path(MONO, text, size, LINK_TRACK, LINK_VAR)
    hgt = 34
    W_ = math.ceil(w + 30)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W_} {hgt}" width="{W_}" height="{hgt}" role="img" '
            f'aria-label="{NP.esc(link["label"])}">'
            f'<rect y="2" width="{W_}" height="{hgt - 4}" rx="7" fill="{t["pill_bg"]}"/>'
            f'<rect x="3" y="5" width="{W_ - 6}" height="{hgt - 10}" rx="4.5" fill="none" stroke="{t["pill"]}" stroke-width="1.1" '
            f'stroke-dasharray="3.2 2.6" stroke-linecap="round"/>'
            f'<path transform="translate({(W_ - w) / 2:.1f} {hgt / 2 + 4.3:g})" d="{d}" fill="{t["fg"]}"/></svg>')


def main():
    data = wind.run(NAME)
    for theme in THEMES:
        svg, chords, nails = stage_svg(data, theme)
        NP.write(theme, svg)
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link))
    print(f"{NAME}: {' / '.join(data['lines'])} at {data['size']:.0f} px, {chords} chords, {nails} nails")


if __name__ == "__main__":
    main()
