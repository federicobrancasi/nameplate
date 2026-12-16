#!/usr/bin/env python3
"""Slipstick: the name engraved as the maker's mark on a precision slide rule.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs slipstick

A close-up of the left end of a slide rule that runs off the banner's right edge (and fades into the page): a
metal end brace, an upper stock with a cm ruler on its bevel, the initials in a maker's lozenge, the name engraved
over the K and A scales, the slide with B, CI and C, and a lower stock with D and L. Every tick and numeral sits at
its exact logarithm (one decade of C/D is L px long). A glass cursor with a red hairline in a metal frame rides
over it all. The rule works real problems in a 24 s loop: 1.5 x 2.2 = 3.3, a reading of pi with its square and
cube, 3 / 2 = 1.5. The slide and the cursor glide (CSS keyframes on two <g> transforms), the hairline settles on
each reading, and a small readout under the rule builds the sum in step. Pure vector, so Safari plays it at full
speed. Every glyph is drawn once in <defs> and placed with <use>, which keeps the file small.

On a phone (a media query) the rule shrinks a little and the role is set larger under it; the "before" line and
the readout are left out.
"""
import math

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

import nameplate as NP
from nptext import rich_lines, text_path

CFG = NP.config()
NAME = CFG["name"]
JOST = NP.font("Jost", "Jost[wght].ttf")

W = 846
L = 1200.0          # length of one C/D decade in px: the rule is far longer than the banner
S0 = 104.0          # x of the left index (1 on C and D)
RX = 12.0           # outer edge of the end brace
FX = 30.0           # the stock faces and the slide start here
PHONE_K_MIN = 0.8   # on a phone the rule shrinks (never below this) to make room for a larger role
XR = math.ceil(W / PHONE_K_MIN) + 6  # the rule is drawn out to here (past the banner's right edge, which crops it)
XMAX = XR - S0      # scale positions past this never show (the slide only ever moves right)

# ---- vertical layout (px) ---------------------------------------------------------------------------------
TOP = 14            # top edge of the rule
BEV = 26            # bottom of the top bevel (the cm ruler)
K_ROOT = 136        # K: ticks rise from here
A_ROOT = 168        # A: ticks rise from the upper groove
SL0, SL1 = 170, 264  # the slide
CI_ROOT = 202       # CI: ticks hang from here
D_ROOT = 266        # D: ticks hang from the lower groove
L_ROOT = 304        # L: ticks hang from here
BOT = 348           # bottom edge of the rule's face
SIDE = 4            # the rule's lower side face, seen from slightly above
NAME_TOP, NAME_BOT = BEV, 118  # the band the name is engraved in

T = 24.0            # one loop (s)
FADE = 60           # the rule fades into the page over its last px at the right edge

THEMES = {
    "light": dict(
        face0="#f6efdb", face1="#efe5c9", slide0="#f8f2e0", slide1="#f1e8cf", bevel0="#fbf6e8", bevel1="#e4d8b8",
        ink="#23201b", red="#c4361c", groove="#6d604a", chan0="#3b2416", chan1="#6e4128", edge="#c9bb98",
        metal=["#f4f5f6", "#c9cdd2", "#e9ebee", "#a4aab1", "#d5d9dd"], metal_edge="#8b9198", screw="#7d838a",
        glass="#d6efe9", glass_a=0.22, glass_edge="#8fbcb3", hair="#d0101e", shadow="#3a2e14", shadow_a=0.24,
        text="#1f2328", muted="#59636e", emph="#b8321a", lip="#ffffff", hl="#ffffff", hl_a=0.9, rim="#d6c9a6", page="#ffffff", bar_hl=0.9,
        side0="#d8caa3", side1="#b9a67a", age="#a8823c", age_a=0.16, gloss=0.32, grain="#2a1a0c", grain_a=0.28,
    ),
    "dark": dict(
        face0="#1f2125", face1="#18191c", slide0="#222428", slide1="#1a1c1f", bevel0="#2c2f34", bevel1="#17181b",
        ink="#ede3c8", red="#ff6a45", groove="#050607", chan0="#050607", chan1="#0b0c0e", edge="#3a3d43",
        metal=["#9aa2ab", "#4f565e", "#7d858e", "#30353b", "#5c636b"], metal_edge="#262a2f", screw="#2b3035",
        glass="#bfe6ff", glass_a=0.07, glass_edge="#7fa9a4", hair="#ff3b30", shadow="#000000", shadow_a=0.55,
        text="#e6edf3", muted="#8b949e", emph="#ff7b57", lip="#000000", hl="#ffffff", hl_a=0.13, rim="#3b3f45", page="#0d1117", bar_hl=0.35,
        side0="#0c0d0f", side1="#060708", age="#000000", age_a=0.35, gloss=0.045, grain="#ffffff", grain_a=0.035,
    ),
}


def f(v, nd=2):
    s = f"{v:.{nd}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# ---- glyphs: every glyph is drawn once in <defs> and placed with <use> ---------------------------------------
REF = 40.0          # glyphs are defined at this size; text at other sizes is a scaled group


class Face:
    """One weight of Jost (optionally slanted): shapes text with HarfBuzz and places each glyph with <use>."""

    def __init__(self, prefix, wght, slant=0.0):
        blob = hb.Blob.from_file_path(JOST)
        face = hb.Face(blob)
        self.hb = hb.Font(face)
        self.hb.set_variations({"wght": wght})
        self.upem = face.upem
        self.tt = instantiateVariableFont(TTFont(JOST), {"wght": wght}, inplace=False)
        self.gs, self.names = self.tt.getGlyphSet(), self.tt.getGlyphOrder()
        self.prefix, self.slant, self.defs = prefix, slant, {}

    def shape(self, text):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.hb, buf, {"kern": True, "liga": True})
        k = REF / self.upem
        return [(i.codepoint, p.x_advance * k, p.x_offset * k) for i, p in zip(buf.glyph_infos, buf.glyph_positions)]

    def width(self, text, size, tracking=0.0):
        g = self.shape(text)
        return sum(a for _, a, _ in g) * size / REF + tracking * max(0, len(g) - 1)

    def _glyph(self, gid):
        if gid not in self.defs:
            pen = SVGPathPen(self.gs, ntos=lambda v: ("%.1f" % v).rstrip("0").rstrip("."))
            k = REF / self.upem
            self.gs[self.names[gid]].draw(TransformPen(pen, (k, 0, -self.slant * k, -k, 0, 0)))
            self.defs[gid] = pen.getCommands()
        return f"{self.prefix}{gid}" if self.defs[gid] else None

    def uses(self, text, tracking_ref=0.0):
        """<use>s for `text` at REF size from x = 0, and the advance (REF units)."""
        out, x = [], 0.0
        for gid, adv, dx in self.shape(text):
            ref = self._glyph(gid)
            if ref:
                out.append(f'<use href="#{ref}" x="{f(x + dx, 1)}"/>' if abs(x + dx) > 0.04 else f'<use href="#{ref}"/>')
            x += adv + tracking_ref
        return "".join(out), x - (tracking_ref if out else 0)

    def text(self, text, size, x, y, anchor="start", tracking=0.0, attrs=""):
        """Text at `size` px with its baseline-left (or centre/end) at (x, y). Returns (svg, width px)."""
        k = size / REF
        body, adv = self.uses(text, tracking / k)
        w = adv * k
        x0 = x - w / 2 if anchor == "middle" else (x - w if anchor == "end" else x)
        tr = f"translate({f(x0, 2)} {f(y, 2)})" + (f" scale({f(k, 4)})" if abs(k - 1) > 1e-6 else "")
        return f'<g transform="{tr}"{attrs}>{body}</g>', w

    def svg(self):
        return "".join(f'<path id="{self.prefix}{gid}" d="{d}"/>' for gid, d in self.defs.items() if d)


NUM = Face("n", 500)              # scale numerals
FINE = Face("t", 440)             # small numerals, formulas
SLANT = Face("s", 500, slant=0.2)  # CI numerals lean left, as on the old rules
LAB = Face("b", 600)              # scale names, initials
NAMEF = Face("m", 520)            # the name
ROLE = Face("r", 400)             # role and "before"
EMPH = Face("e", 560)             # *emphasis* in the role
FACES = (NUM, FINE, SLANT, LAB, NAMEF, ROLE, EMPH)


def num(text, size, x, y, face=None, anchor="middle"):
    face = face or (NUM if size >= 10 else FINE)
    return face.text(text, size, x, y, anchor=anchor)[0]


# ---- scales -------------------------------------------------------------------------------------------------
def log_ticks(decades, segs, extra=()):
    """[(value, level)] for a log scale over `decades` decades. segs: [(a, b, step, [(modulus, level), ...])]
    within one decade (1..10); a tick gets the level of the first modulus that divides it."""
    out = []
    for dec in range(decades):
        m = 10 ** dec
        for a, b, step, levels in segs:
            for k in range(round((b - a) / step)):
                v = a + k * step
                lev = levels[-1][1]
                for mod, lv in levels:
                    r = v / mod
                    if abs(r - round(r)) < 1e-6:
                        lev = lv
                        break
                out.append((v * m, lev))
    out.append((10 ** decades, 0))
    return out + list(extra)


CD_SEGS = [(1, 2, 0.01, [(1, 0), (0.5, 1), (0.1, 2), (0.05, 3), (0.01, 4)]),
           (2, 4, 0.02, [(1, 0), (0.5, 1), (0.1, 2), (0.02, 4)]),
           (4, 10, 0.05, [(1, 0), (0.5, 1), (0.1, 2), (0.05, 4)])]
AB_SEGS = [(1, 2, 0.02, [(1, 0), (0.5, 1), (0.1, 2), (0.02, 4)]),
           (2, 5, 0.05, [(1, 0), (0.5, 1), (0.1, 2), (0.05, 4)]),
           (5, 10, 0.1, [(1, 0), (0.5, 1), (0.1, 4)])]
K_SEGS = [(1, 3, 0.05, [(1, 0), (0.5, 1), (0.1, 2), (0.05, 4)]),
          (3, 6, 0.1, [(1, 0), (0.5, 1), (0.1, 4)]),
          (6, 10, 0.2, [(1, 0), (0.2, 4)])]

LOG = math.log10
PI = math.pi


def pos_cd(v):
    return LOG(v) * L


def pos_ab(v):
    return LOG(v) / 2 * L


def pos_k(v):
    return LOG(v) / 3 * L


def pos_ci(v):
    return (1 - LOG(v)) * L


def pos_l(v):
    return v * L


def cd_labels():
    out = [(v, str(v % 10 or 1), 12.5) for v in range(1, 11)]
    out += [(1 + k / 10, str(k), 8.5) for k in range(1, 10)]
    out += [(2.5, "2.5", 7.5), (3.5, "3.5", 7.5)]
    return out


def ab_labels():
    out = []
    for dec in (1, 10):
        out += [(v * dec, str(v), 11) for v in range(1, 10)]
        out += [(1.5 * dec, "1.5", 7.5)]
    return out + [(100, "1", 11)]


def k_labels():
    out = []
    for dec in (1, 10, 100):
        out += [(v * dec, str(v), 10) for v in range(1, 10)]
    return out + [(1000, "1", 10)]


def l_labels():
    return [(k / 10, str(k), 9.5) for k in range(0, 11)]


LENS = {
    "cd": [13, 10.5, 8.5, 7, 5],
    "ab": [12, 9.5, 7.5, 6, 4.5],
    "k": [11, 8.5, 7, 5.5, 4.5],
    "l": [11, 8, 6.5, 5, 3.5],
}


def scale(ticks, pos, root, direction, lens, labels, face=None, gap=2.6):
    """Ticks and numerals of one scale, x from 0 at the left index. direction: -1 ticks rise from root, +1 they
    hang. Returns (heavy tick path d, fine tick path d, numerals svg)."""
    heavy, fine = [], []
    for v, lev in ticks:
        x = pos(v)
        if x < -1 or x > XMAX:
            continue
        seg = f"M{f(x, 1)} {root}v{f(direction * lens[lev], 1)}"
        (heavy if lev == 0 else fine).append(seg)
    nums = []
    for v, text, size in labels:
        x = pos(v)
        if x < -10 or x > XMAX:
            continue
        cap = size * 0.7
        tip = lens[0] if size >= 10 else lens[1]
        if direction < 0:
            y = root - tip - gap
        else:
            y = root + tip + gap + cap
        nums.append(num(text, size, x, y, face=face))
    return "".join(heavy), "".join(fine), "".join(nums)


# ---- animation -----------------------------------------------------------------------------------------------
def x_cd(v):
    return S0 + pos_cd(v)


def slide_for(c_value, d_value):
    """Slide offset that puts C `c_value` over D `d_value`."""
    return pos_cd(d_value) - pos_cd(c_value)


# (start s, duration s, cursor x or None, slide offset or None)
PROGRAM = [
    (0.4, 1.5, x_cd(1.5), None),            # find 1.5 on D
    (2.6, 1.7, None, slide_for(1, 1.5)),    # bring the C index to it
    (5.0, 1.7, x_cd(3.3), None),            # 2.2 on C: read 3.3 on D
    (9.4, 1.9, x_cd(PI), 0.0),              # close the rule, read pi (A: pi^2, K: pi^3)
    (13.4, 1.5, x_cd(3), None),             # 3 on D
    (15.6, 1.7, None, slide_for(2, 3)),     # set 2 on C over it
    (18.0, 1.6, x_cd(1.5), None),           # the C index: 3 / 2 = 1.5
    (20.8, 2.0, x_cd(1), 0.0),              # home
]
CURSOR_HOME, SLIDE_HOME = x_cd(1), 0.0
REST_CURSOR, REST_SLIDE = x_cd(3.3), slide_for(1, 1.5)  # the still frame (reduced motion): 1.5 x 2.2 = 3.3


def keyframes(name, idx, home, overshoot):
    pts = [(0.0, home, None)]
    cur = home
    for t0, dur, *targets in PROGRAM:
        target = targets[idx]
        if target is None:
            continue
        over = target + max(-overshoot, min(overshoot, (target - cur) * 0.012))
        pts.append((t0, cur, "cubic-bezier(.5,0,.28,1)"))
        pts.append((t0 + dur * 0.8, over, "cubic-bezier(.4,0,.4,1)"))
        pts.append((t0 + dur, target, None))
        cur = target
    pts.append((T, cur, None))
    rules = []
    for t, x, ease in pts:
        e = f";animation-timing-function:{ease}" if ease else ""
        rules.append(f"{f(t / T * 100, 3)}%{{transform:translateX({f(x)}px){e}}}")
    return f"@keyframes {name}{{{''.join(rules)}}}"


# ---- drawing -------------------------------------------------------------------------------------------------
def screw(cx, cy, r, c, angle):
    a = math.radians(angle)
    dx, dy = math.cos(a) * r * 0.72, math.sin(a) * r * 0.72
    return (f'<circle cx="{f(cx)}" cy="{f(cy)}" r="{f(r)}" fill="url(#scr)" stroke="{c["metal_edge"]}" stroke-width=".6"/>'
            f'<path d="M{f(cx - dx)} {f(cy - dy)}L{f(cx + dx)} {f(cy + dy)}" stroke="{c["screw"]}" stroke-width="1.3" stroke-linecap="round"/>')


def initials():
    w = [x for x in NP.fold(NAME).replace("-", " ").split() if x[:1].isalpha()]
    if not w:
        return NAME[:1].upper()
    return (w[0][0] + (w[-1][0] if len(w) > 1 else "")).upper()


def emblem(c, cy):
    """The maker's lozenge in the margin left of the name: the initials inside a double-ruled diamond."""
    cx, rx, ry = (FX + S0) / 2 - 1, 27, 21
    ini = initials()
    size = 13.5 if len(ini) > 1 else 15
    ini_svg, _ = LAB.text(ini, size, cx, cy + size * 0.35, anchor="middle", tracking=0.6, attrs=f' fill="{c["red"]}"')
    dia = lambda k: f"M{f(cx - rx * k)} {f(cy)}L{f(cx)} {f(cy - ry * k)}L{f(cx + rx * k)} {f(cy)}L{f(cx)} {f(cy + ry * k)}Z"
    return (f'<path d="{dia(1)}{dia(.84)}" fill="none" stroke="{c["red"]}" stroke-width="1" stroke-linejoin="miter"/>'
            + ini_svg)


def name_block():
    """The name at the largest size (up to 56 px) that fits the band: (<use>s at REF size, width, size, baseline)."""
    size = 56.0
    w = NAMEF.width(NAME, size, tracking=size * 0.01)
    room = W - FADE - 12 - S0
    if w > room:
        size = max(30.0, size * room / w)
    body, adv = NAMEF.uses(NAME, tracking_ref=REF * 0.01)
    cap = size * 0.7
    base = NAME_TOP + (NAME_BOT - NAME_TOP + cap) / 2 - 2
    return body, adv * size / REF, size, base


FONTS = {False: JOST, True: JOST}
VARS = {False: {"wght": 400}, True: {"wght": 560}}


def rich_line(runs, size, fills):
    """One wrapped line of [(text, emphasised)] at `size`, baseline-left at 0: (<use>s in a scaled group)."""
    k = size / REF
    parts, x = [], 0.0
    for text, emph in runs:
        face = EMPH if emph else ROLE
        body, adv = face.uses(text)
        if body:
            fill = f' fill="{fills[emph]}"' if fills.get(emph) else ""
            parts.append(f'<g transform="translate({f(x, 1)} 0)"{fill}>{body}</g>' if x else f"<g{fill}>{body}</g>")
        x += adv
    return f'<g transform="scale({f(k, 4)})">{"".join(parts)}</g>'


def keep_together(runs):
    """Short emphasised phrases don't break across lines (their spaces become no-break spaces)."""
    return [(t.replace(" ", "\u00a0") if e and len(t) <= 28 else t, e) for t, e in runs]


def role_block(c, size, before_size, width):
    """Role (and 'before') lines at x = 0, from y = 0 at the top of the first line's capitals. Returns (svg, height
    to the bottom of the last line's descenders)."""
    out, y, last, last_w = [], None, 0, 0.0
    if CFG["role"]:
        for line, lw in rich_lines(keep_together(NP.spans(CFG["role"])), FONTS, size, width, VARS):
            last_w = lw
            y = size * 0.7 if y is None else y + size * 1.28
            svg = rich_line(line, size, {True: c["emph"]})
            out.append(f'<g transform="translate(0 {f(y)})" fill="{c["text"]}">{svg}</g>')
        last = size
    if CFG["before"] and before_size:
        for n, (line, lw) in enumerate(rich_lines(NP.spans(CFG["before"]), FONTS, before_size, width, VARS)):
            last_w = lw
            y = before_size * 0.7 if y is None else y + (before_size * 1.45 if n else size * 0.42 + before_size * 1.1)
            svg = rich_line(line, before_size, {})
            out.append(f'<g transform="translate(0 {f(y)})" fill="{c["muted"]}">{svg}</g>')
        last = before_size
    return "".join(out), (y + last * 0.24 if out else 0.0), (last_w, y or 0.0)


TEXT_GAP = 28       # the rule's bottom edge to the top of the role's capitals
RULE_BOT = BOT + SIDE + 10  # the bottom of the rule's shadow
PH_ROLE = (34, 31, 28, 26)  # phone: role sizes to try, largest first (shown at ~0.4x)
PH_GAP = 18         # phone: the rule's shadow to the role


def texts(c):
    """Desktop and phone text blocks, placed; the banner height; the rule's scale on a phone."""
    desk, hd, (last_w, last_base) = role_block(c, 20, 15, W - S0 - 24)
    desk_top = BOT + TEXT_GAP
    h = math.ceil(desk_top + hd + 4) if hd else BOT + 14
    best = None
    for size in PH_ROLE:
        k = 1.0
        for _ in range(3):  # the wrap width depends on the scale, which depends on the height
            mob, hp, _ = role_block(c, size, 0, W - S0 * k - 24)
            k = min(1.0, (h - 3 - hp - PH_GAP) / RULE_BOT)
        best = (mob, hp, k)
        if k >= 0.86 or not hp:
            break
    mob, hp, k = best
    k = max(PHONE_K_MIN, k) if hp else 1.0
    ph_top = h - 3 - hp
    svg = ((f'<g class="dk" transform="translate({f(S0)} {f(desk_top)})">{desk}</g>' if hd else "")
           + (f'<g class="ph" transform="translate({f(S0 * k)} {f(ph_top)})">{mob}</g>' if hp else ""))
    # the readout sits at the right end of the last line of text, if that line leaves room for it
    ro_svg, ro_css = readout(c, desk_top + last_base, S0 + last_w + 36) if hd else ("", "")
    return svg + ro_svg, h, k, ro_css


RO_SIZE = 15
RO_FADE = 0.3
# What the hairline has just read, built up in step with PROGRAM: [(pieces, off)], pieces [(text, result?, on)]
READOUTS = [
    ([("1.5 × ", False, 1.9), ("2.2 = ", False, 6.7), ("3.3", True, 6.7)], 9.4),
    ([("π² = ", False, 11.3), ("9.87", True, 11.3), ("    π³ = ", False, 11.3), ("31.0", True, 11.3)], 13.4),
    ([("3 ÷ ", False, 14.9), ("2 = ", False, 17.3), ("1.5", True, 19.6)], 20.8),
]


def readout(c, base, min_x):
    """Small text right-aligned under the rule's right end. Returns (svg, css); nothing if it doesn't fit."""
    k = RO_SIZE / REF
    rows = []
    for pieces, off in READOUTS:
        widths = [(EMPH if res else ROLE).width(t, RO_SIZE) for t, res, _ in pieces]
        rows.append((pieces, off, widths, sum(widths)))
    if W - 24 - max(r[3] for r in rows) < min_x:
        return "", ""
    svg, css, n = [], [], 0
    for r, (pieces, off, widths, total) in enumerate(rows):
        x = W - 24 - total
        for (text, res, on), w in zip(pieces, widths):
            body, _ = (EMPH if res else ROLE).uses(text)
            fill = c["emph"] if res else c["muted"]
            svg.append(f'<g class="q q{n}" transform="translate({f(x, 2)} {f(base, 2)}) scale({f(k, 4)})" fill="{fill}">{body}</g>')
            a, b = on / T * 100, off / T * 100
            fa, fb = (on + RO_FADE) / T * 100, (off + RO_FADE) / T * 100
            css.append(f"@keyframes q{n}{{0%,{f(a, 3)}%{{opacity:0}}{f(fa, 3)}%,{f(b, 3)}%{{opacity:1}}{f(fb, 3)}%,100%{{opacity:0}}}}"
                       f".q{n}{{animation-name:q{n}" + (";opacity:1" if r == 0 else "") + "}")
            x += w
            n += 1
    css.insert(0, f".q{{opacity:0;animation-duration:{T:g}s;animation-iteration-count:infinite;animation-timing-function:linear}}")
    return '<g class="dk">' + "".join(svg) + "</g>", "".join(css)


def geometry():
    g = {}
    k = scale(log_ticks(3, K_SEGS), pos_k, K_ROOT, -1, LENS["k"], k_labels())
    a = scale(log_ticks(2, AB_SEGS, [(PI, 1)]), pos_ab, A_ROOT, -1, LENS["ab"], ab_labels())
    b = scale(log_ticks(2, AB_SEGS, [(PI, 1)]), pos_ab, SL0, 1, LENS["ab"], ab_labels())
    ci = scale(log_ticks(1, CD_SEGS), pos_ci, CI_ROOT, 1, LENS["cd"], cd_labels(), face=SLANT)
    cc = scale(log_ticks(1, CD_SEGS, [(PI, 1)]), pos_cd, SL1, -1, LENS["cd"], cd_labels())
    dd = scale(log_ticks(1, CD_SEGS, [(PI, 1)]), pos_cd, D_ROOT, 1, LENS["cd"], cd_labels())
    lt = [(i / 200, 0 if i % 20 == 0 else 1 if i % 10 == 0 else 2 if i % 2 == 0 else 4) for i in range(201)]
    ll = scale(lt, pos_l, L_ROOT, 1, LENS["l"], l_labels())
    g.update(k=k, a=a, b=b, ci=ci, c=cc, d=dd, l=ll)
    # the pi labels
    g["pi_a"] = num("π", 10, pos_ab(PI), A_ROOT - LENS["ab"][1] - 2.4)
    g["pi_b"] = num("π", 10, pos_ab(PI), SL0 + LENS["ab"][1] + 2.4 + 7)
    g["pi_c"] = num("π", 11, pos_cd(PI), SL1 - LENS["cd"][1] - 2.4)
    g["pi_d"] = num("π", 11, pos_cd(PI), D_ROOT + LENS["cd"][1] + 2.4 + 7.7)
    # the cm ruler on the top bevel: 1 mm = L / 250
    mm = L / 250
    cm = []
    n = 0
    while S0 + n * mm < XR:
        ln = 6.5 if n % 10 == 0 else 4.5 if n % 5 == 0 else 3
        cm.append(f"M{f(n * mm)} {TOP + 0.5}v{ln}")
        n += 1
    g["cm"] = "".join(cm)
    g["cm_nums"] = "".join(num(str(i), 6.5, i * 10 * mm + 1.6, BEV - 3, face=NUM, anchor="start")
                           for i in range(0, int((XR - S0) / (10 * mm)) + 1))
    return g


LABELS_X = (50, 86)  # where the scale names (left) and their functions sit, left of the index


def scale_names(rows):
    out = []
    for y, name, fn in rows:
        out.append(num(name, 11, LABELS_X[1], y, face=LAB))
        if fn:
            out.append(num(fn, 9, LABELS_X[0], y, face=FINE))
    return "".join(out)


def grain(c):
    """Fine grain along the channel (mahogany in the ivory rule, a faint sheen in the black one)."""
    out, y, k = [], A_ROOT + 6, 0
    while y < D_ROOT - 4:
        amp, ph = 1.2 + (k * 37 % 5) * 0.3, k * 1.7
        pts = [f"{f(FX + i * 60)} {f(y + amp * math.sin(i * 0.9 + ph), 1)}" for i in range(math.ceil((XR - FX) / 60) + 1)]
        out.append("M" + "L".join(pts))
        y += 5 + (k * 13 % 7)
        k += 1
    return f'<path d="{"".join(out)}" fill="none" stroke="{c["grain"]}" stroke-opacity="{c["grain_a"]}" stroke-width="1"/>'


def banner(theme, g):
    c = THEMES[theme]
    nd, nw, nsize, nbase = name_block()
    text, H, phone_k, ro_css = texts(c)
    m = c["metal"]

    defs = (
        f'<linearGradient id="fu" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["face0"]}"/><stop offset="1" stop-color="{c["face1"]}"/></linearGradient>'
        f'<linearGradient id="fs" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["slide0"]}"/><stop offset="1" stop-color="{c["slide1"]}"/></linearGradient>'
        f'<linearGradient id="bv" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["bevel0"]}"/><stop offset="1" stop-color="{c["bevel1"]}"/></linearGradient>'
        f'<linearGradient id="ch" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["chan0"]}"/><stop offset=".5" stop-color="{c["chan1"]}"/><stop offset="1" stop-color="{c["chan0"]}"/></linearGradient>'
        f'<linearGradient id="mb" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{m[3]}"/><stop offset=".14" stop-color="{m[0]}"/>'
        f'<stop offset=".22" stop-color="{m[2]}"/><stop offset=".78" stop-color="{m[4]}"/><stop offset=".88" stop-color="{m[1]}"/><stop offset="1" stop-color="{m[3]}"/></linearGradient>'
        f'<linearGradient id="mv" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{m[0]}"/><stop offset=".45" stop-color="{m[2]}"/>'
        f'<stop offset=".55" stop-color="{m[1]}"/><stop offset="1" stop-color="{m[4]}"/></linearGradient>'
        f'<radialGradient id="scr" cx=".35" cy=".35" r=".8"><stop offset="0" stop-color="{m[0]}"/><stop offset="1" stop-color="{m[3]}"/></radialGradient>'
        f'<linearGradient id="sh" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["shadow"]}" stop-opacity="{c["shadow_a"]}"/>'
        f'<stop offset="1" stop-color="{c["shadow"]}" stop-opacity="0"/></linearGradient>'
        f'<linearGradient id="gl" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{c["glass"]}" stop-opacity="{c["glass_a"] * 1.6:.3f}"/>'
        f'<stop offset=".35" stop-color="{c["glass"]}" stop-opacity="{c["glass_a"] * .6:.3f}"/><stop offset=".6" stop-color="#ffffff" stop-opacity="{c["glass_a"] * .9:.3f}"/>'
        f'<stop offset="1" stop-color="{c["glass"]}" stop-opacity="{c["glass_a"] * 1.4:.3f}"/></linearGradient>'
        f'<linearGradient id="gs" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        f'<stop offset=".38" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity="{c["gloss"]}"/>'
        f'<stop offset=".62" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
        f'<linearGradient id="sd" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["side0"]}"/><stop offset="1" stop-color="{c["side1"]}"/></linearGradient>'
        f'<radialGradient id="vg" gradientUnits="userSpaceOnUse" cx="{S0 + 180}" cy="{TOP + 40}" r="760" gradientTransform="translate({S0 + 180} {TOP + 40}) scale(1 .55) translate({-S0 - 180} {-TOP - 40})">'
        f'<stop offset=".35" stop-color="{c["age"]}" stop-opacity="0"/><stop offset="1" stop-color="{c["age"]}" stop-opacity="{c["age_a"]}"/></radialGradient>'
        f'<linearGradient id="fd" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{c["page"]}" stop-opacity="0"/>'
        f'<stop offset=".55" stop-color="{c["page"]}" stop-opacity=".55"/><stop offset="1" stop-color="{c["page"]}"/></linearGradient>'
        f'<linearGradient id="bs" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["shadow"]}" stop-opacity="{c["shadow_a"] * .8:.3f}"/>'
        f'<stop offset="1" stop-color="{c["shadow"]}" stop-opacity="0"/></linearGradient>'
        f'<linearGradient id="cs" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{c["shadow"]}" stop-opacity="{c["shadow_a"] * .7:.3f}"/>'
        f'<stop offset="1" stop-color="{c["shadow"]}" stop-opacity="0"/></linearGradient>'
    )

    ink, red = c["ink"], c["red"]
    body = []
    # shadow under the rule
    body.append(f'<rect x="{RX + 3}" y="{BOT + SIDE}" width="{XR}" height="11" fill="url(#sh)"/>')
    body.append(f'<rect x="{FX}" y="{BOT}" width="{XR - FX}" height="{SIDE}" fill="url(#sd)"/>')
    # the channel the slide runs in (seen when the slide is pulled out)
    body.append(f'<rect x="{FX}" y="{A_ROOT}" width="{XR - FX}" height="{D_ROOT - A_ROOT}" fill="url(#ch)"/>')
    body.append(grain(c))
    # upper stock
    body.append(f'<rect x="{FX}" y="{TOP}" width="{XR - FX}" height="{A_ROOT - TOP}" fill="url(#fu)"/>')
    body.append(f'<rect x="{FX}" y="{TOP}" width="{XR - FX}" height="{BEV - TOP}" fill="url(#bv)"/>')
    body.append(f'<path d="M{FX} {BEV}H{XR}" stroke="{c["edge"]}" stroke-width=".8"/>')
    # lower stock
    body.append(f'<rect x="{FX}" y="{D_ROOT}" width="{XR - FX}" height="{BOT - D_ROOT}" fill="url(#fu)"/>')
    body.append(f'<rect x="{FX}" y="{BOT - 5}" width="{XR - FX}" height="5" fill="url(#bv)" opacity=".7"/>')
    # groove edges
    body.append(f'<path d="M{FX} {A_ROOT - .5}H{XR}M{FX} {D_ROOT + .5}H{XR}" stroke="{c["groove"]}" stroke-width="1"/>')

    # fixed scales (upper and lower stocks)
    fixed = []
    fixed.append(f'<g transform="translate({S0} 0)">')
    fixed.append(f'<path d="{g["cm"]}" stroke="{ink}" stroke-width=".7"/>')
    fixed.append(f'<g fill="{ink}">{g["cm_nums"]}</g>')
    for key, root in (("k", K_ROOT), ("a", A_ROOT), ("d", D_ROOT), ("l", L_ROOT)):
        heavy, fine, nums = g[key]
        fixed.append(f'<path d="{heavy}" stroke="{ink}" stroke-width="1.1"/><path d="{fine}" stroke="{ink}" stroke-width=".75"/>')
        fixed.append(f'<g fill="{ink}">{nums}</g>')
    fixed.append(f'<path d="M{f(pos_ab(PI))} {A_ROOT}v-{LENS["ab"][1]}M{f(pos_cd(PI))} {D_ROOT}v{LENS["cd"][1]}" stroke="{red}" stroke-width="1"/>')
    fixed.append(f'<g fill="{red}">{g["pi_a"]}{g["pi_d"]}</g>')
    fixed.append(f'<path d="M-4 {K_ROOT}H{XMAX}M-4 {L_ROOT}H{XMAX}" stroke="{ink}" stroke-width=".6"/>')
    fixed.append("</g>")
    body.append("".join(fixed))
    body.append(f'<g fill="{ink}">' + scale_names([(K_ROOT - 6, "K", "x³"), (A_ROOT - 6, "A", "x²"),
                                                   (D_ROOT + 13, "D", "x"), (L_ROOT + 13, "L", "lg x")]) + "</g>")

    # the name, engraved in the upper stock: the cut catches the light on its lower edge
    k = f(nsize / REF, 4)
    body.append(f'<use href="#nm" transform="translate({S0 - 2} {f(nbase + 0.9)}) scale({k})" fill="{c["lip"]}"/>')
    body.append(f'<use href="#nm" transform="translate({S0 - 2} {f(nbase)}) scale({k})" fill="{ink}"/>')
    body.append(emblem(c, nbase - nsize * 0.35))
    if CFG["website"]:
        site = NP.fold(CFG["website"]).upper()
        if S0 + nw + 40 + LAB.width(site, 10, 2.2) < W - FADE - 8:
            body.append(LAB.text(site, 10, W - FADE - 8, nbase, anchor="end", tracking=2.2, attrs=f' fill="{ink}" fill-opacity=".8"')[0])

    # the slide
    sl = [f'<g class="sl">']
    sl.append(f'<rect x="{FX}" y="{SL0}" width="{XR + 400}" height="{SL1 - SL0}" fill="url(#fs)"/>')
    sl.append(f'<path d="M{FX} {SL0 + .5}H{XR + 430}M{FX} {SL1 - .5}H{XR + 430}" stroke="{c["edge"]}" stroke-width="1"/>')
    sl.append(f'<rect x="{FX - 2.5}" y="{SL0}" width="3" height="{SL1 - SL0}" fill="{c["edge"]}"/>')
    sl.append(f'<path d="M{FX + 1} {SL0 + 1.6}H{XR + 430}" stroke="{c["hl"]}" stroke-opacity="{c["hl_a"]}" stroke-width="1"/>')
    sl.append(f'<g transform="translate({S0} 0)">')
    for key in ("b", "c"):
        heavy, fine, nums = g[key]
        sl.append(f'<path d="{heavy}" stroke="{ink}" stroke-width="1.1"/><path d="{fine}" stroke="{ink}" stroke-width=".75"/>')
        sl.append(f'<g fill="{ink}">{nums}</g>')
    heavy, fine, nums = g["ci"]
    sl.append(f'<path d="{heavy}" stroke="{red}" stroke-width="1.1"/><path d="{fine}" stroke="{red}" stroke-width=".75"/>')
    sl.append(f'<g fill="{red}">{nums}</g>')
    sl.append(f'<path d="M-4 {CI_ROOT}H{XMAX}" stroke="{red}" stroke-width=".6"/>')
    sl.append(f'<path d="M{f(pos_ab(PI))} {SL0}v{LENS["ab"][1]}M{f(pos_cd(PI))} {SL1}v-{LENS["cd"][1]}" stroke="{red}" stroke-width="1"/>')
    sl.append(f'<g fill="{red}">{g["pi_b"]}{g["pi_c"]}</g>')
    sl.append("</g>")
    sl.append(f'<g fill="{ink}">' + scale_names([(SL0 + 22, "B", "x²"), (SL1 - 6, "C", "x")]) + "</g>")
    sl.append(f'<g fill="{red}">' + scale_names([(CI_ROOT + 17, "CI", "1/x")]) + "</g>")
    sl.append("</g>")
    body.append("".join(sl))

    # highlights where the light catches the edges of the stocks and the slide
    hl = f"M{FX} {TOP + .6}H{XR}M{FX} {D_ROOT + 1.6}H{XR}M{FX} {BEV + 1.2}H{XR}"
    body.append(f'<path d="{hl}" stroke="{c["hl"]}" stroke-opacity="{c["hl_a"]}" stroke-width="1"/>')
    # a soft gloss on the celluloid (the light is fixed, so it doesn't move with the slide), and its age
    body.append(f'<rect x="{FX}" y="{TOP}" width="{XR - FX}" height="{BOT - TOP}" fill="url(#gs)"/>')
    body.append(f'<rect x="{FX}" y="{TOP}" width="{XR - FX}" height="{BOT - TOP}" fill="url(#vg)"/>')
    body.append(f'<path d="M{FX} {TOP + .4}H{XR}" stroke="{c["rim"]}" stroke-width=".8"/>')
    # the end brace
    body.append(f'<rect x="{RX}" y="{TOP - 1}" width="{FX - RX + 2}" height="{BOT - TOP + 2}" rx="4" fill="url(#mb)" stroke="{c["metal_edge"]}" stroke-width=".8"/>')
    body.append(screw((RX + FX + 2) / 2, (TOP + A_ROOT) / 2 + 10, 4.2, c, 35) + screw((RX + FX + 2) / 2, (D_ROOT + BOT) / 2, 4.2, c, -20))

    # the cursor: glass, hairline, a metal bar over each edge of the rule
    cw, bar = 74, 20
    y0, y1 = TOP - 8, BOT + 8
    cu = ['<g class="cu">']
    cu.append(f'<rect x="{cw / 2}" y="{y0 + bar}" width="7" height="{y1 - y0 - 2 * bar}" fill="url(#cs)"/>')
    cu.append(f'<rect x="{-cw / 2}" y="{y0 + bar}" width="{cw}" height="{y1 - y0 - 2 * bar}" fill="url(#gl)"/>')
    cu.append(f'<path d="M{-cw / 2 + 1} {y0 + bar}V{y1 - bar}M{cw / 2 - 1} {y0 + bar}V{y1 - bar}" stroke="{c["glass_edge"]}" stroke-width="2" stroke-opacity=".55"/>')
    cu.append(f'<path d="M1.1 {y0 + bar}V{y1 - bar}" stroke="{c["shadow"]}" stroke-opacity=".18" stroke-width="1"/>')
    cu.append(f'<path class="hr" d="M0 {y0 + bar}V{y1 - bar}" stroke="{c["hair"]}" stroke-width="1.1"/>')
    cu.append(f'<rect x="{-cw / 2}" y="{y0 + bar}" width="{cw}" height="5" fill="url(#bs)"/>')
    for yb in (y0, y1 - bar):
        cu.append(f'<rect x="{-cw / 2 - 4}" y="{yb}" width="{cw + 8}" height="{bar}" rx="3" fill="url(#mv)" stroke="{c["metal_edge"]}" stroke-width=".8"/>')
        cu.append(f'<path d="M{-cw / 2 - 1} {yb + 1.3}H{cw / 2 + 1}" stroke="#fff" stroke-opacity="{c["bar_hl"]}" stroke-width=".8"/>')
        cu.append(screw(-cw / 2 + 6, yb + bar / 2, 3.6, c, 20) + screw(cw / 2 - 6, yb + bar / 2, 3.6, c, -50))
    cu.append("</g>")
    body.append("".join(cu))

    body = ['<g class="rule">'] + body + ["</g>", text]
    if FADE:
        body.append(f'<rect class="fd" x="{W - FADE}" y="0" width="{FADE}" height="{RULE_BOT + 2}" fill="url(#fd)"/>')
    glyph_defs = "".join(face.svg() for face in FACES)

    sl_kf = keyframes("sl", 1, SLIDE_HOME, 2.0)
    cu_kf = keyframes("cu", 0, CURSOR_HOME, 3.0)
    css = (
        f".sl{{transform:translateX({f(REST_SLIDE)}px);animation:sl {T:g}s infinite}}"
        f".cu{{transform:translateX({f(REST_CURSOR)}px);animation:cu {T:g}s infinite}}"
        f"{sl_kf}{cu_kf}{ro_css}"
        ".ph{visibility:hidden}"
        f"@media (max-width:520px){{.rule{{transform:scale({phone_k:.4f})}}.fd{{transform:scale(1,{phone_k:.4f})}}.dk{{visibility:hidden}}.ph{{visibility:visible}}.hr{{stroke-width:2.6}}}}"
        "@media (prefers-reduced-motion:reduce){.sl,.cu,.q{animation:none!important}}"
    )
    label = NP.esc(f"{NAME}, engraved on a slide rule." + (f" {NP.plain(CFG['role'])}" if CFG["role"] else "")
                   + (f" {NP.plain(CFG['before'])}" if CFG["before"] else ""))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {W} {H}" role="img" aria-label="{label}">'
        f"<title>{label}</title><style>{css}</style><defs>{defs}{glyph_defs}<g id=\"nm\">{nd}</g></defs>" + "".join(body) + "</svg>"
    )


def link_svg(theme, label, kind):
    c = THEMES[theme]
    size = 12.5
    d, w, _, _ = text_path(JOST, label.upper(), size, tracking=1.3, variations={"wght": 540})
    pad = 14
    bw = math.ceil(w + 2 * pad + 8)
    h = 32
    ticks = "".join(f"M{f(x)} {h - 1.5}v-{4 if i % 5 == 0 else 2.2}" for i, x in enumerate(range(8, bw - 6, 4)))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{bw}" height="{h}" viewBox="0 0 {bw} {h}" role="img" aria-label="{NP.esc(label)}">'
        f'<rect x=".5" y=".5" width="{bw - 1}" height="{h - 1}" rx="3" fill="{c["face0"]}" stroke="{c["edge"]}"/>'
        f'<path d="{ticks}" stroke="{c["ink"]}" stroke-width=".7" stroke-opacity=".6"/>'
        f'<path d="M{pad - 5} 6V{h - 8}" stroke="{c["hair"]}" stroke-width="1.2"/>'
        f'<path transform="translate({pad + 4} {f(h / 2 + size * 0.35 - 1.5)})" fill="{c["ink"]}" d="{d}"/></svg>'
    )


def main():
    g = geometry()
    for theme in ("dark", "light"):
        NP.write(theme, banner(theme, g))
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"], link["kind"]))


if __name__ == "__main__":
    main()
