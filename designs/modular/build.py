#!/usr/bin/env python3
"""Modular: the name as the brand of a semi-modular synthesizer, and the sequencer plays it.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs modular

One vector SVG per theme: a desktop synth seen face-on (walnut cheeks, a brushed silver or black anodised
panel, knobs, jacks, LEDs, a scope and a 16-segment display) with the name as its logotype and the role as
its legend. A 16-step sequencer plays the letters of the name: each step's knob is set to its letter, the
step LEDs chase, the display shows the letter being played, the scope draws its note and the VU needle kicks.
Patch cables hang under the patch row and swing (a CSS skewX about the plugs' line). Everything moves with CSS
keyframes only, so it plays at full speed in Safari too. Phones get their own arrangement (the name on two
lines next to the display, the role larger) through a media query.
"""
import math
import random
import re

import nameplate as NP
from nptext import measure, rich_lines, rich_path, text_path

CFG = NP.config()
NAME = CFG["name"]

MICRO = NP.font("Michroma", "Michroma.ttf")
MONO = NP.font("GeistMono", "GeistMono[wght].ttf")

W = 846
STEP = 0.25  # seconds per sequencer step

THEMES = {
    "light": dict(
        panel=("#eceeef", "#d5d8db", "#c3c7cb"), brush_hi=".55", brush_lo=".07", sheen=".42", legend="#17191c", muted="#5a6068",
        accent="#e4521b", box="#2a2d31", screw=("#f4f5f6", "#8d939a"), cheek=("#7a4c2c", "#4a2b16", "#2e1a0c"),
        grain="#2a170a",
        knob=("#3a3c40", "#121315", "#050506"), knob_line="#f6f3ea", cap=("#f4f1e8", "#d7d2c6", "#a9a396"),
        cap_line="#1b1c1f", halo=".55",
        strip=("#34373c", "#1d1f22"), strip_bg="#1f2124", strip_text="#e9e6df", strip_tab="#e9e6df", floor=".28",
        vu=("#fff4d8", "#efdcae"),
    ),
    "dark": dict(
        panel=("#25272b", "#1b1c1f", "#141518"), brush_hi=".07", brush_lo=".22", sheen=".07", legend="#eeeae1", muted="#8e939b",
        accent="#ff8a3d", box="#c9c6bf", screw=("#d9dce0", "#5f656c"), cheek=("#6a4126", "#3d2312", "#211208"),
        grain="#1a0d04",
        knob=("#45474c", "#16171a", "#060607"), knob_line="#f6f3ea", cap=("#efebe1", "#cfc9bc", "#9c9588"),
        cap_line="#1b1c1f", halo=".7",
        strip=("#e3e5e8", "#b9bdc2"), strip_bg="#c9ccd0", strip_text="#17191c", strip_tab="#17191c", floor=".6",
        vu=("#ffe3a3", "#f0b44f"),
    ),
}

CABLE_COLOURS = ["#ff4b3e", "#ffc23a", "#2ec4b6", "#5b7cff", "#ff6fae", "#a46bff"]


def f1(v):
    s = f"{v:.1f}"
    return s[:-2] if s.endswith(".0") else s


def f2(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


_NUM = re.compile(r"-?\d+\.?\d*")


_TOK = re.compile(r"[MLHVQCZmlhvqcz]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?")
_ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "Q": 4, "C": 6}


def _num(v):
    t = f"{v:.1f}".rstrip("0").rstrip(".")
    if t in ("-0", ""):
        return "0"
    return t.replace("0.", ".", 1) if t.startswith(("0.", "-0.")) else t


def compact(d):
    """An absolute path (as fontTools writes it) in relative commands rounded to 0.1 px: about half the bytes.
    The current point is tracked in rounded coordinates, so rounding errors never add up."""
    toks = _TOK.findall(d)
    out, i, cmd, last = [], 0, None, None
    cx = cy = sx = sy = 0.0
    while i < len(toks):
        t = toks[i]
        if t.isalpha():
            cmd = t.upper()
            i += 1
            if cmd == "Z":
                out.append("z")
                cx, cy, last = sx, sy, "z"
                continue
        n = _ARGS[cmd]
        a = [round(float(v), 1) for v in toks[i:i + n]]
        i += n
        if cmd == "M":
            rel, cx, cy = [a[0] - cx, a[1] - cy], a[0], a[1]
            sx, sy, letter = cx, cy, "m"
            cmd = "L"
        elif cmd == "L":
            rel, cx, cy, letter = [a[0] - cx, a[1] - cy], a[0], a[1], "l"
        elif cmd == "H":
            rel, cx, letter = [a[0] - cx], a[0], "h"
        elif cmd == "V":
            rel, cy, letter = [a[0] - cy], a[0], "v"
        else:
            rel = [a[k] - (cx if k % 2 == 0 else cy) for k in range(n)]
            cx, cy, letter = a[-2], a[-1], cmd.lower()
        nums = [_num(v) for v in rel]
        body = ""
        for k, v in enumerate(nums):
            body += v if (k == 0 or v.startswith("-")) else " " + v
        if letter == last and letter != "m":
            out.append(body if body.startswith("-") else " " + body)
        else:
            out.append(letter + body)
        last = letter
    return "".join(out)


def tpath(font, s, size, tracking=0.0, variations=None):
    d, w, a, de = text_path(font, s, size, tracking=tracking, variations=variations)
    return compact(d), w, a, de


def text(font, s, size, x, y, fill, anchor="start", var=None, tracking=0.0, cls=None):
    d, w, _, _ = tpath(font, s, size, tracking=tracking, variations=var)
    if anchor == "middle":
        x -= w / 2
    elif anchor == "end":
        x -= w
    c = f' class="{cls}"' if cls else ""
    return (f'<path{c} fill="{fill}" transform="translate({f2(x)} {f2(y)})" d="{d}"/>' if d else ""), w


# ---- the letters the sequencer plays ---------------------------------------------------------------------
def letters(name):
    out = [ch for ch in NP.fold(name).upper() if "A" <= ch <= "Z"]
    return out[:16] or ["A"]


SEQ = letters(NAME)
N = len(SEQ)
LOOP = N * STEP


def initials(name):
    w = [x for x in NP.fold(name).upper().replace("-", " ").split() if x[:1].isalpha()]
    return "".join(x[0] for x in w[:2]) or "X"


# ---- 16-segment display -------------------------------------------------------------------------------------
SEG16 = {
    "A": "t1 t2 ul ur m1 m2 ll lr", "B": "t1 t2 ur lr b1 b2 uc lc m2", "C": "t1 t2 ul ll b1 b2",
    "D": "t1 t2 ur lr b1 b2 uc lc", "E": "t1 t2 ul ll b1 b2 m1 m2", "F": "t1 t2 ul ll m1",
    "G": "t1 t2 ul ll b1 b2 lr m2", "H": "ul ll ur lr m1 m2", "I": "t1 t2 uc lc b1 b2", "J": "ur lr b1 b2 ll",
    "K": "ul ll m1 dur dlr", "L": "ul ll b1 b2", "M": "ul ll ur lr dul dur", "N": "ul ll ur lr dul dlr",
    "O": "t1 t2 ul ll ur lr b1 b2", "P": "t1 t2 ul ll ur m1 m2", "Q": "t1 t2 ul ll ur lr b1 b2 dlr",
    "R": "t1 t2 ul ll ur m1 m2 dlr", "S": "t1 t2 ul m1 m2 lr b1 b2", "T": "t1 t2 uc lc", "U": "ul ll ur lr b1 b2",
    "V": "ul ll dll dur", "W": "ul ll ur lr dll dlr", "X": "dul dur dll dlr", "Y": "dul dur lc",
    "Z": "t1 t2 dur dll b1 b2",
}


def seg_shapes(w, h, t):
    """Polygons of a 16-segment digit, w x h, stroke thickness t, origin top-left, slanted later."""
    g = t * 0.32  # gap between segments
    x0, x1, xm = 0.0, w, w / 2
    y0, y1, ym = 0.0, h, h / 2
    ht = t / 2

    def hseg(xa, xb, y):
        xa, xb = xa + g, xb - g
        return [(xa, y), (xa + ht, y - ht), (xb - ht, y - ht), (xb, y), (xb - ht, y + ht), (xa + ht, y + ht)]

    def vseg(x, ya, yb):
        ya, yb = ya + g, yb - g
        return [(x, ya), (x + ht, ya + ht), (x + ht, yb - ht), (x, yb), (x - ht, yb - ht), (x - ht, ya + ht)]

    def dseg(xa, ya, xb, yb):
        # a thin parallelogram from near (xa, ya) to near (xb, yb)
        dx, dy = xb - xa, yb - ya
        L = math.hypot(dx, dy)
        ux, uy = dx / L, dy / L
        px, py = -uy * ht * 0.8, ux * ht * 0.8
        s = t * 0.95
        ax, ay = xa + ux * s, ya + uy * s
        bx, by = xb - ux * s, yb - uy * s
        return [(ax + px, ay + py), (bx + px, by + py), (bx - px, by - py), (ax - px, ay - py)]

    return {
        "t1": hseg(x0, xm, y0), "t2": hseg(xm, x1, y0), "m1": hseg(x0, xm, ym), "m2": hseg(xm, x1, ym),
        "b1": hseg(x0, xm, y1), "b2": hseg(xm, x1, y1), "ul": vseg(x0, y0, ym), "ll": vseg(x0, ym, y1),
        "ur": vseg(x1, y0, ym), "lr": vseg(x1, ym, y1), "uc": vseg(xm, y0, ym), "lc": vseg(xm, ym, y1),
        "dul": dseg(xm, ym, x0, y0), "dur": dseg(xm, ym, x1, y0), "dll": dseg(xm, ym, x0, y1), "dlr": dseg(xm, ym, x1, y1),
    }


def seg_path(shapes, names, ox, oy, slant=0.1, h=0):
    out = []
    for n in names:
        pts = shapes[n]
        out.append("M" + "L".join(f"{f1(ox + x + slant * (h - y))} {f1(oy + y)}" for x, y in pts) + "Z")
    return compact("".join(out))


# ---- the voice: a plucked note per step, for the scope ---------------------------------------------------
def note_freq(ch):
    """Letters on a pentatonic ladder, an octave and a half wide: A is the lowest note."""
    ladder = [0, 2, 4, 7, 9, 12, 14, 16, 19, 21]
    return 2 ** (ladder[(ord(ch) - 65) % len(ladder)] / 12.0)


def scope_wave(px_per_step, amp, cycles_low=2.4):
    """y(x) over one loop of the sequence, as a list of (x, y); x from 0 to N * px_per_step."""
    pts = []
    for i, ch in enumerate(SEQ):
        f = note_freq(ch) * cycles_low  # cycles per step
        n = max(30, int(f * 9))
        for j in range(n):
            u = j / n
            ph = (f * u) % 1.0
            # a slightly rounded saw through a decaying envelope
            v = math.sin(2 * math.pi * ph) + 0.28 * math.sin(4 * math.pi * ph + 0.6)
            env = math.exp(-u * 3.2) * (1 - math.exp(-u * 60))
            pts.append(((i + u) * px_per_step, -v * env * amp))
    pts.append((N * px_per_step, 0.0))
    return pts


def trace_path(pts):
    """Polyline in relative moves rounded to 0.1 px (the rounding error doesn't accumulate)."""
    out = [f"M{f1(pts[0][0])} {f1(pts[0][1])}l"]
    px, py = round(pts[0][0], 1), round(pts[0][1], 1)
    seg = []
    for x, y in pts[1:]:
        rx, ry = round(x, 1), round(y, 1)
        seg.append(f"{f1(rx - px)} {f1(ry - py)}")
        px, py = rx, ry
    s = out[0] + " ".join(seg)
    return s.replace(" -", "-")


# ---- pieces ---------------------------------------------------------------------------------------------------
def defs(theme):
    c = THEMES[theme]
    k0, k1, k2 = c["knob"]
    p0, p1, p2 = c["panel"]
    cap0, cap1, cap2 = c["cap"]
    s0, s1 = c["screw"]
    ch0, ch1, ch2 = c["cheek"]
    out = [
        f'<linearGradient id="pn" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{p0}"/><stop offset=".55" stop-color="{p1}"/><stop offset="1" stop-color="{p2}"/></linearGradient>',
        '<radialGradient id="sh" r=".5"><stop offset="0" stop-color="#000" stop-opacity=".45"/><stop offset=".6" stop-color="#000" stop-opacity=".18"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>',
        f'<linearGradient id="kb" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{k0}"/><stop offset=".5" stop-color="{k1}"/><stop offset="1" stop-color="{k2}"/></linearGradient>',
        f'<radialGradient id="kt" cx=".38" cy=".3" r=".75"><stop offset="0" stop-color="{k0}"/><stop offset=".7" stop-color="{k1}"/><stop offset="1" stop-color="{k2}"/></radialGradient>',
        f'<linearGradient id="kr" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".35"/><stop offset=".45" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#fff" stop-opacity=".06"/></linearGradient>',
        f'<radialGradient id="cp" cx=".4" cy=".32" r=".8"><stop offset="0" stop-color="{cap0}"/><stop offset=".65" stop-color="{cap1}"/><stop offset="1" stop-color="{cap2}"/></radialGradient>',
        f'<linearGradient id="cs" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{cap1}"/><stop offset="1" stop-color="{cap2}"/></linearGradient>',
        '<linearGradient id="nut" x1="0" y1="0" x2=".3" y2="1"><stop offset="0" stop-color="#fbfcfd"/><stop offset=".45" stop-color="#c3c8cd"/><stop offset=".55" stop-color="#9aa1a8"/><stop offset="1" stop-color="#e6e9ec"/></linearGradient>',
        '<linearGradient id="bush" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#7d848b"/><stop offset="1" stop-color="#e3e6e9"/></linearGradient>',
        '<radialGradient id="hole" cx=".5" cy=".38" r=".6"><stop offset="0" stop-color="#000"/><stop offset=".7" stop-color="#0b0c0d"/><stop offset="1" stop-color="#2c2f33"/></radialGradient>',
        f'<radialGradient id="scw" cx=".4" cy=".35" r=".7"><stop offset="0" stop-color="{s0}"/><stop offset="1" stop-color="{s1}"/></radialGradient>',
        f'<linearGradient id="chk" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="{ch2}"/><stop offset=".18" stop-color="{ch1}"/><stop offset=".55" stop-color="{ch0}"/><stop offset=".85" stop-color="{ch1}"/><stop offset="1" stop-color="{ch2}"/></linearGradient>',
        f'<linearGradient id="sheen" x1="0" y1="0" x2="1" y2="0"><stop offset=".02" stop-color="#fff" stop-opacity="0"/><stop offset=".2" stop-color="#fff" stop-opacity="{c["sheen"]}"/><stop offset=".42" stop-color="#fff" stop-opacity="0"/><stop offset=".66" stop-color="#fff" stop-opacity="0"/><stop offset=".8" stop-color="#fff" stop-opacity="{float(c["sheen"]) * .45:.2f}"/><stop offset=".95" stop-color="#fff" stop-opacity="0"/></linearGradient>',
        '<radialGradient id="vig" cx=".45" cy=".25" r=".8"><stop offset=".55" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".16"/></radialGradient>',
        '<filter id="glo" x="-.3" y="-.3" width="1.6" height="1.6"><feGaussianBlur stdDeviation="2.2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>',
        '<linearGradient id="lit" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".10"/><stop offset=".35" stop-color="#fff" stop-opacity="0"/><stop offset=".8" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".10"/></linearGradient>',
        '<radialGradient id="glass" cx=".3" cy="0" r="1.2"><stop offset="0" stop-color="#1b2a24"/><stop offset=".6" stop-color="#07110d"/><stop offset="1" stop-color="#030806"/></radialGradient>',
        '<radialGradient id="rglass" cx=".3" cy="0" r="1.2"><stop offset="0" stop-color="#2a0f0d"/><stop offset=".6" stop-color="#140505"/><stop offset="1" stop-color="#080202"/></radialGradient>',
        '<linearGradient id="refl" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".13"/><stop offset=".42" stop-color="#fff" stop-opacity=".03"/><stop offset=".43" stop-color="#fff" stop-opacity="0"/></linearGradient>',
        '<radialGradient id="ledon" cx=".45" cy=".4" r=".6"><stop offset="0" stop-color="#fff6e8"/><stop offset=".45" stop-color="#ff6a3d"/><stop offset="1" stop-color="#e3241a"/></radialGradient>',
        f'<radialGradient id="halo" r=".5"><stop offset="0" stop-color="#ff4a2a" stop-opacity="{c["halo"]}"/><stop offset=".35" stop-color="#ff3a20" stop-opacity=".22"/><stop offset="1" stop-color="#ff3a20" stop-opacity="0"/></radialGradient>',
        '<radialGradient id="ledg" cx=".45" cy=".4" r=".6"><stop offset="0" stop-color="#f4fff0"/><stop offset=".45" stop-color="#6dff8f"/><stop offset="1" stop-color="#14b84a"/></radialGradient>',
        f'<radialGradient id="halog" r=".5"><stop offset="0" stop-color="#4dff7a" stop-opacity="{c["halo"]}"/><stop offset=".35" stop-color="#3dff6a" stop-opacity=".2"/><stop offset="1" stop-color="#3dff6a" stop-opacity="0"/></radialGradient>',
        f'<linearGradient id="stp" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["strip"][0]}"/><stop offset="1" stop-color="{c["strip"][1]}"/></linearGradient>',
        '<radialGradient id="pg" cx=".35" cy=".3" r=".75"><stop offset="0" stop-color="#fff" stop-opacity=".35"/><stop offset=".5" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".3"/></radialGradient>',
        '<linearGradient id="cl" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#000" stop-opacity=".35"/><stop offset="1" stop-color="#000" stop-opacity="0"/></linearGradient>',
        '<linearGradient id="cr" x1="1" y1="0" x2="0" y2="0"><stop offset="0" stop-color="#000" stop-opacity=".35"/><stop offset="1" stop-color="#000" stop-opacity="0"/></linearGradient>',
        f'<radialGradient id="vuf" cx=".5" cy=".9" r=".9"><stop offset="0" stop-color="{c["vu"][0]}"/><stop offset="1" stop-color="{c["vu"][1]}"/></radialGradient>',
        '<linearGradient id="bat" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#8c939a"/><stop offset=".35" stop-color="#ffffff"/><stop offset=".6" stop-color="#c3c8cd"/><stop offset="1" stop-color="#6c737a"/></linearGradient>',
        '<radialGradient id="al" cx=".5" cy=".5" r=".5"><stop offset="0" stop-color="#f2f4f6"/><stop offset=".8" stop-color="#c9cdd2"/><stop offset="1" stop-color="#9da3aa"/></radialGradient>',
        '<linearGradient id="alr" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#7d838a"/></linearGradient>',
        '<filter id="blur" x="-.1" y="-1" width="1.2" height="3"><feGaussianBlur stdDeviation="4"/></filter>',
    ]
    # big knob: ribbed black body with a skirt (no pointer: the pointer turns per knob)
    ribs = 28
    pts = []
    for i in range(ribs * 2):
        a = math.pi * 2 * i / (ribs * 2)
        r = 18.2 if i % 2 == 0 else 17.2
        pts.append(f"{f2(r * math.cos(a))} {f2(r * math.sin(a))}")
    rib = "M" + "L".join(pts) + "Z"
    out.append(
        '<g id="K">'
        '<ellipse cx="2" cy="6" rx="27" ry="26" fill="url(#sh)"/>'
        '<circle r="23" fill="url(#kb)"/><circle r="23" fill="none" stroke="url(#kr)" stroke-width="1.2"/>'
        f'<path d="{rib}" fill="url(#kb)" stroke="#fff" stroke-opacity=".07" stroke-width=".6"/>'
        '<circle r="13.6" fill="url(#alr)"/><circle r="12.6" fill="url(#al)"/>'
        "</g>"
    )
    # small knob: cream plastic with a grey skirt
    out.append(
        '<g id="k">'
        '<ellipse cx="1.4" cy="4" rx="15" ry="14" fill="url(#sh)"/>'
        '<circle r="12" fill="url(#cs)"/>'
        '<circle r="9.2" fill="url(#cp)"/><circle r="9.2" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width=".7"/>'
        "</g>"
    )
    # jack: hex nut, bushing, hole
    hexp = "M" + "L".join(f"{f2(8.4 * math.cos(math.pi / 6 + i * math.pi / 3))} {f2(8.4 * math.sin(math.pi / 6 + i * math.pi / 3))}" for i in range(6)) + "Z"
    out.append(
        '<g id="J">'
        '<ellipse cx="1" cy="3" rx="11" ry="10.5" fill="url(#sh)"/>'
        f'<path d="{hexp}" fill="url(#nut)" stroke="#5b6168" stroke-width=".6"/>'
        '<circle r="5.4" fill="url(#bush)" stroke="#50565c" stroke-width=".5"/>'
        '<circle r="3.4" fill="url(#hole)"/>'
        "</g>"
    )
    # screw: phillips head
    out.append(
        '<g id="S">'
        '<circle cx=".6" cy="1.4" r="5.6" fill="#000" fill-opacity=".25"/>'
        '<circle r="5" fill="url(#scw)" stroke="#000" stroke-opacity=".35" stroke-width=".5"/>'
        '<path d="M-2.6 0H2.6M0 -2.6V2.6" stroke="#2b2e33" stroke-width="1.3" stroke-linecap="round"/>'
        "</g>"
    )
    # LED (off): dark dome in a bezel
    out.append(
        '<g id="L"><circle r="4.6" fill="#0b0b0c"/><circle r="3.4" fill="#5a1410"/>'
        '<circle cx="-1" cy="-1.1" r="1.1" fill="#fff" fill-opacity=".3"/></g>'
        '<g id="Lg"><circle r="4.6" fill="#0b0b0c"/><circle r="3.4" fill="#123d1e"/>'
        '<circle cx="-1" cy="-1.1" r="1.1" fill="#fff" fill-opacity=".3"/></g>'
        '<g id="O"><circle r="16" fill="url(#halo)"/><circle r="3.4" fill="url(#ledon)"/>'
        '<circle cx="-1" cy="-1.1" r="1" fill="#fff" fill-opacity=".8"/></g>'
        '<g id="Og"><circle r="16" fill="url(#halog)"/><circle r="3.4" fill="url(#ledg)"/>'
        '<circle cx="-1" cy="-1.1" r="1" fill="#fff" fill-opacity=".8"/></g>'
    )
    return out


def knob_scale(cx, cy, r0, r1, colour, n=11, opacity=".8"):
    d = []
    for i in range(n):
        a = math.radians(-225 + 270 * i / (n - 1))
        rr = r1 + (1.6 if i in (0, n - 1, (n - 1) // 2) else 0)
        d.append(f"M{f1(cx + r0 * math.cos(a))} {f1(cy + r0 * math.sin(a))}L{f1(cx + rr * math.cos(a))} {f1(cy + rr * math.sin(a))}")
    return f'<path d="{"".join(d)}" stroke="{colour}" stroke-opacity="{opacity}" stroke-width="1" stroke-linecap="round" fill="none"/>'


def big_knob(cx, cy, val, c, scale=1.0, label=None, cls=""):
    """val in 0..1 maps to -135..135 degrees. Returns svg."""
    ang = -135 + 270 * val
    out = [knob_scale(cx, cy, 27 * scale, 31 * scale, c["legend"])]
    if label:
        out.append(text(MICRO, label, 7.2 * scale, cx, cy - 39 * scale, c["legend"], "middle")[0])
    t = f"translate({f1(cx)} {f1(cy)})" + (f" scale({scale:g})" if scale != 1 else "")
    out.append(f'<use href="#K" transform="{t}"/>')
    out.append(
        f'<g transform="{t} rotate({f1(ang)})"{cls}><path d="M0 -4V-11.5" stroke="#1b1c1f" stroke-width="2" stroke-linecap="round"/>'
        f'<path d="M0 -15V-21.5" stroke="{c["knob_line"]}" stroke-width="2.2" stroke-linecap="round"/></g>'
    )
    return "".join(out)


def small_knob(cx, cy, val, c, cls=""):
    ang = -135 + 270 * val
    return (
        knob_scale(cx, cy, 14.5, 17, c["legend"], n=9, opacity=".55")
        + f'<use href="#k" x="{f1(cx)}" y="{f1(cy)}"/>'
        + f'<path transform="translate({f1(cx)} {f1(cy)}) rotate({f1(ang)})" d="M0 -2.5V-11" stroke="{c["cap_line"]}" stroke-width="1.8" stroke-linecap="round"/>'
    )


def screw(cx, cy):
    return f'<use href="#S" x="{f1(cx)}" y="{f1(cy)}"/>'


def brushed(x0, y0, w, h, c, seed=7):
    rnd = random.Random(seed)
    hi, lo = [], []
    y = y0 + 0.6
    while y < y0 + h:
        x = x0
        while x < x0 + w:
            L = rnd.uniform(40, 260)
            L = min(L, x0 + w - x)
            if rnd.random() < 0.55:
                (hi if rnd.random() < 0.5 else lo).append(f"M{f1(x)} {f1(y)}H{f1(x + L)}")
            x += L + rnd.uniform(0, 30)
        y += rnd.uniform(1.0, 2.4)
    return (
        f'<path d="{compact("".join(hi))}" stroke="#fff" stroke-opacity="{c["brush_hi"]}" stroke-width=".6" fill="none"/>'
        f'<path d="{compact("".join(lo))}" stroke="#000" stroke-opacity="{c["brush_lo"]}" stroke-width=".6" fill="none"/>'
    )


def cheek(x, y, w, h, left, c):
    """A walnut side cheek."""
    rnd = random.Random(11 if left else 23)
    r = 10
    out = [f'<rect x="{f1(x)}" y="{f1(y)}" width="{f1(w)}" height="{f1(h)}" rx="{r}" fill="url(#chk)"/>']
    grain = []
    for i in range(7):
        gx = x + 3 + (w - 6) * (i + rnd.uniform(-0.3, 0.3)) / 6
        pts = []
        yy = y + 4
        while yy < y + h - 4:
            pts.append(f"{f1(gx + math.sin(yy / rnd.uniform(18, 40) + i) * rnd.uniform(0.4, 1.6))} {f1(yy)}")
            yy += 12
        grain.append("M" + "L".join(pts))
    out.append(f'<path d="{"".join(grain)}" stroke="{c["grain"]}" stroke-opacity=".35" stroke-width=".8" fill="none"/>')
    # a rounded edge catching the light
    hx = x + (w * 0.62 if left else w * 0.38)
    out.append(f'<rect x="{f1(hx - 1.5)}" y="{f1(y + 3)}" width="3" height="{f1(h - 6)}" rx="1.5" fill="#fff" fill-opacity=".10"/>')
    return "".join(out)


def shade(hexcol, k):
    h = hexcol.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in range(0, 6, 2))
    if k < 1:
        r, g, b = (int(v * k) for v in (r, g, b))
    else:
        r, g, b = (int(v + (255 - v) * (k - 1)) for v in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"


def hang(p1, p2, depth, dx=0.0, dd=0.0):
    """A cable hanging from plug p1 to plug p2, its lowest point about `depth` px under the lower plug."""
    (x1, y1), (x2, y2) = p1, p2
    low = max(y1, y2) + depth + dd
    k1, k2 = (low - y1) / 0.75, (low - y2) / 0.75
    return f"M{f1(x1)} {f1(y1)}C{f1(x1 + dx)} {f1(y1 + k1)} {f1(x2 + dx)} {f1(y2 + k2)} {f1(x2)} {f1(y2)}"


def plug(x, y, colour, s=1.0):
    dark = shade(colour, 0.55)
    t = f"translate({f1(x)} {f1(y)})" + (f" scale({s:g})" if s != 1 else "")
    return (
        f'<g transform="{t}">'
        f'<ellipse cx="2" cy="5" rx="12.5" ry="11.5" fill="url(#sh)"/>'
        f'<circle r="9.8" fill="{dark}"/><circle r="8.8" fill="{colour}"/>'
        f'<circle r="8.8" fill="url(#pg)"/>'
        f'<circle r="5.2" fill="{shade(colour, 0.78)}" stroke="{dark}" stroke-width=".8"/>'
        f'<path d="M-6.6 -3.4A7.6 7.6 0 0 1 2.6 -7.1" stroke="#fff" stroke-opacity=".7" stroke-width="1.5" fill="none" stroke-linecap="round"/>'
        "</g>"
    )


def cable(p1, p2, colour, depth, period, delay, s=1.0):
    """A patch cable hanging between two plugs on one row. It swings like a pendulum: a CSS skewX about the
    plugs' line, so the plugs stay put and the loop's bottom moves the most. Returns (shadow, body)."""
    d = hang(p1, p2, depth)
    dark = shade(colour, 0.5)
    light = shade(colour, 1.5)
    sty = f'style="transform-origin:0 {f1(p1[1])}px;animation-duration:{period:g}s;animation-delay:{-delay:g}s"'
    shadow = f'<g class="sw" {sty}><path d="{d}" transform="translate({f1(3 * s)} {f1(10 * s)})"/></g>'
    body = (
        f'<g class="sw" {sty} fill="none" stroke-linecap="round">'
        f'<path d="{d}" stroke="{dark}" stroke-width="{f1(6.8 * s)}"/>'
        f'<path d="{d}" stroke="{colour}" stroke-width="{f1(5 * s)}"/>'
        f'<path d="{d}" stroke="{light}" stroke-opacity=".8" stroke-width="{f1(1.4 * s)}" transform="translate({f1(-1.1 * s)} {f1(-.9 * s)})"/>'
        f"</g>"
        + plug(*p1, colour, s) + plug(*p2, colour, s)
    )
    return shadow, body


def box(c, x0, x1, top, bot, title, size=7.4):
    tw = measure(MICRO, title, size) + 1.6 * (len(title) - 1)
    r = 6
    d = (f"M{f1(x0 + 14 + tw + 8)} {top}H{f1(x1 - r)}Q{f1(x1)} {top} {f1(x1)} {top + r}V{bot - r}Q{f1(x1)} {bot} {f1(x1 - r)} {bot}"
         f"H{f1(x0 + r)}Q{f1(x0)} {bot} {f1(x0)} {bot - r}V{top + r}Q{f1(x0)} {top} {f1(x0 + r)} {top}H{f1(x0 + 8)}")
    return (f'<path d="{d}" fill="none" stroke="{c["box"]}" stroke-opacity=".75" stroke-width="1"/>'
            + text(MICRO, title, size, x0 + 12, top + size * 0.38, c["legend"], tracking=1.6)[0])


def delay(i):
    return f"{-(N - i) * STEP if i else 0:g}s"


def display(c, x, y, w, h):
    """The 16-segment NOTE display: every letter of the sequence, one shown per step."""
    out = [f'<rect x="{f1(x - 3)}" y="{f1(y - 3)}" width="{f1(w + 6)}" height="{f1(h + 6)}" rx="6" fill="#050505"/>',
           f'<rect x="{f1(x)}" y="{f1(y)}" width="{f1(w)}" height="{f1(h)}" rx="4" fill="url(#rglass)"/>']
    gw, gh = w * 0.56, h * 0.66
    shapes = seg_shapes(gw, gh, gw * 0.17)
    gx, gy = x + (w - gw) / 2 - gh * 0.06, y + (h - gh) / 2
    out.append(f'<path d="{seg_path(shapes, list(shapes), gx, gy, 0.12, gh)}" fill="#ff3b2f" fill-opacity=".09"/>')
    let = []
    for i, ch in enumerate(SEQ):
        d = seg_path(shapes, SEG16.get(ch, "").split(), gx, gy, 0.12, gh)
        let.append(f'<path class="sg{" s0" if i == 0 else ""}" style="animation-delay:{delay(i)}" d="{d}"/>')
    out.append(f'<g fill="#ff4a36" filter="url(#glo)">{"".join(let)}</g>')
    out.append(f'<rect x="{f1(x)}" y="{f1(y)}" width="{f1(w)}" height="{f1(h)}" rx="4" fill="url(#refl)"/>')
    return "".join(out)


def scope(c, x, y, w, h, dfs, steps_shown=2.0):
    out = [f'<rect x="{f1(x - 3)}" y="{f1(y - 3)}" width="{f1(w + 6)}" height="{f1(h + 6)}" rx="7" fill="#050505"/>',
           f'<rect x="{f1(x)}" y="{f1(y)}" width="{f1(w)}" height="{f1(h)}" rx="5" fill="url(#glass)"/>']
    grid = [f"M{f1(x + w * i / 8)} {f1(y + 3)}V{f1(y + h - 3)}" for i in range(1, 8)]
    grid += [f"M{f1(x + 3)} {f1(y + h * i / 4)}H{f1(x + w - 3)}" for i in range(1, 4)]
    out.append(f'<path d="{"".join(grid)}" stroke="#5dffa0" stroke-opacity=".13" stroke-width=".7"/>')
    pps = w / steps_shown
    pts = scope_wave(pps, h * 0.36)
    loop_w = N * pps
    if "wv" not in "".join(dfs):
        dfs.append(f'<path id="wv" d="{trace_path(pts + [(px + loop_w, py) for px, py in pts[1:]])}"/>')
    cid = f"scr{int(x)}"
    dfs.append(f'<clipPath id="{cid}"><rect x="{f1(x)}" y="{f1(y)}" width="{f1(w)}" height="{f1(h)}" rx="5"/></clipPath>')
    tx = x + w - loop_w  # at t = 0 the right edge (now) is the start of step 0
    out.append(
        f'<g clip-path="url(#{cid})"><g transform="translate({f1(tx)} {f1(y + h / 2)})"><g class="tr" fill="none" stroke-linejoin="round">'
        f'<use href="#wv" stroke="#3dff8a" stroke-opacity=".22" stroke-width="5"/>'
        f'<use href="#wv" stroke="#c4ffdc" stroke-width="1.3"/>'
        "</g></g></g>"
    )
    out.append(f'<rect x="{f1(x)}" y="{f1(y)}" width="{f1(w)}" height="{f1(h)}" rx="5" fill="url(#refl)"/>')
    return "".join(out), loop_w


def vu(c, x, y, w, h):
    """A backlit VU meter whose needle kicks on every step."""
    cx, cy = x + w / 2, y + h + 12  # pivot, under the window
    R = h + 1
    ink = "#2a2118"

    def pol(a, r):
        a = math.radians(a - 90)
        return cx + r * math.cos(a), cy + r * math.sin(a)

    def arc(a0, a1, r):
        (xa, ya), (xb, yb) = pol(a0, r), pol(a1, r)
        return f"M{f1(xa)} {f1(ya)}A{f1(r)} {f1(r)} 0 0 1 {f1(xb)} {f1(yb)}"

    out = [f'<rect x="{f1(x - 3)}" y="{f1(y - 3)}" width="{f1(w + 6)}" height="{f1(h + 6)}" rx="6" fill="#0a0a0a"/>',
           f'<rect x="{f1(x)}" y="{f1(y)}" width="{f1(w)}" height="{f1(h)}" rx="4" fill="url(#vuf)"/>']
    ticks, red = [], []
    for i in range(16):
        a = -44 + 88 * i / 15
        big = i % 3 == 0
        (xa, ya), (xb, yb) = pol(a, R - 12), pol(a, R - 12 + (5 if big else 3))
        (red if a > 19 else ticks).append(f"M{f1(xa)} {f1(ya)}L{f1(xb)} {f1(yb)}")
    out.append(f'<path d="{arc(-44, 19, R - 12)}{"".join(ticks)}" stroke="{ink}" stroke-width=".9" fill="none"/>')
    out.append(f'<path d="{"".join(red)}" stroke="#d8321e" stroke-width=".9" fill="none"/>'
               f'<path d="{arc(19, 44, R - 10.5)}" stroke="#d8321e" stroke-width="3" fill="none"/>')
    for a, lab in ((-44, "20"), (-26.4, "10"), (-8.8, "5"), (8.8, "3"), (26.4, "0"), (44, "+3")):
        tx, ty = pol(a, R - 1)
        out.append(text(MICRO, lab, 4.6, tx, ty + 1.6, "#d8321e" if a > 19 else ink, "middle")[0])
    out.append(text(MICRO, "VU", 8, cx, y + h - 13, ink, "middle")[0])
    out.append(f'<clipPath id="vuc"><rect x="{f1(x)}" y="{f1(y)}" width="{f1(w)}" height="{f1(h)}" rx="4"/></clipPath>')
    pv = f"translate({f1(cx)}px,{f1(cy)}px)"
    out.append(f'<g clip-path="url(#vuc)"><path class="nd" style="transform:{pv} rotate(-44deg)" d="M0 0V{f1(-R + 3)}" stroke="#1a1410" stroke-width="1.1"/>'
               f'<rect x="{f1(x)}" y="{f1(y + h - 7)}" width="{f1(w)}" height="7" fill="#1a1714"/></g>')
    out.append(f'<rect x="{f1(x)}" y="{f1(y)}" width="{f1(w)}" height="{f1(h)}" rx="4" fill="url(#refl)"/>')
    keys = []
    for i, ch in enumerate(SEQ):
        lvl = 0.62 + 0.38 * ((ord(ch) - 65) % 7) / 6
        peak = -44 + 88 * lvl
        rest = -44 + 88 * lvl * 0.45
        keys.append(f"{f2(i / N * 100)}%{{transform:{pv} rotate({f1(rest if i else -40)}deg)}}" if i == 0 else "")
        keys.append(f"{f2((i + 0.16) / N * 100)}%{{transform:{pv} rotate({f1(peak)}deg)}}")
        keys.append(f"{f2((i + 0.999) / N * 100)}%{{transform:{pv} rotate({f1(rest)}deg)}}")
    keys.append(f"100%{{transform:{pv} rotate(-40deg)}}")
    css = f".nd{{animation:nd {LOOP:g}s linear infinite}}@keyframes nd{{{''.join(keys)}}}"
    return "".join(out), css


def toggle(c, x, y, label):
    """A chrome bat-handle toggle switch, up."""
    return (
        text(MICRO, label, 6, x, y - 22, c["legend"], "middle")[0]
        + f'<circle cx="{f1(x + 1)}" cy="{f1(y + 2)}" r="9.5" fill="url(#sh)"/>'
        + f'<path d="M{f1(x - 8)} {f1(y)}l4 -7h8l4 7l-4 7h-8z" fill="url(#nut)" stroke="#50565c" stroke-width=".6"/>'
        + f'<circle cx="{f1(x)}" cy="{f1(y)}" r="4.6" fill="url(#bush)" stroke="#50565c" stroke-width=".5"/>'
        + f'<path d="M{f1(x - 1.8)} {f1(y)}L{f1(x - 2.6)} {f1(y - 15)}A2.6 2.6 0 0 1 {f1(x + 2.6)} {f1(y - 15)}L{f1(x + 1.8)} {f1(y)}z" fill="url(#bat)"/>'
    )


def sequencer(c, x0, x1, top, bot, title=True, rows=2):
    out = [box(c, x0, x1, top, bot, "SEQUENCER")] if title else []
    dx, dw = x0 + 14, 50
    dh = 70
    out.append(display(c, dx, top + 18, dw, dh))
    out.append(text(MICRO, "NOTE", 6, dx + dw / 2, top + 18 + dh + 15, c["legend"], "middle")[0])
    ly = bot - 14
    out.append(f'<use href="#Lg" x="{f1(dx + 6)}" y="{f1(ly)}"/><use href="#Og" class="clk" x="{f1(dx + 6)}" y="{f1(ly)}"/>')
    out.append(text(MICRO, "CLOCK", 5.6, dx + 16, ly + 2.2, c["muted"])[0])
    gx0 = x0 + 80
    per_row = 16 // rows
    cw = (x1 - 10 - gx0) / per_row
    for i in range(16):
        row, col = divmod(i, per_row)
        cx = gx0 + cw * (col + 0.5)
        cy = top + 44 + row * 57
        active = i < N
        val = (ord(SEQ[i]) - 65) / 25 if active else 0.0
        out.append(f'<use href="#L" x="{f1(cx)}" y="{f1(cy - 22)}"/>')
        out.append(small_knob(cx, cy, val, c))
        if active:
            out.append(text(MICRO, SEQ[i], 7, cx, cy + 23.5, c["legend"], "middle")[0])
            out.append(text(MICRO, SEQ[i], 7, cx, cy + 23.5, c["accent"], "middle", cls=f'st{" s0" if i == 0 else ""}" style="animation-delay:{delay(i)}')[0])
        else:
            out.append(text(MICRO, f"{i + 1}", 5.4, cx, cy + 22.5, c["muted"], "middle")[0])
        if active:
            out.append(f'<use href="#O" class="st{" s0" if i == 0 else ""}" style="animation-delay:{delay(i)}" x="{f1(cx)}" y="{f1(cy - 22)}"/>')
    return "".join(out)


STRIP = [("CLK", 0), ("RESET", 0), ("CV", 1), ("GATE", 1), ("V/OCT", 0), ("TRIG", 0), ("FM", 0), ("OSC", 1),
         ("VCF IN", 0), ("CUTOFF", 0), ("VCF", 1), ("ENV", 1), ("VCA IN", 0), ("LFO", 1), ("VCA", 1), ("OUT", 1)]
PATCHES = [(2, 4, 0), (3, 5, 1), (7, 8, 2), (11, 9, 4), (10, 12, 3), (13, 6, 5)]


PHONE_STRIP = [("CV", 1), ("GATE", 1), ("V/OCT", 0), ("TRIG", 0), ("FM", 0), ("OSC", 1), ("VCF", 0), ("LFO", 1)]
PHONE_PATCHES = [(0, 2, 0), (1, 3, 1), (5, 6, 2), (7, 4, 5)]


def strip(c, x0, x1, y0, y1, jacks=STRIP, s=1.0):
    """The patch row: an inverted band with every jack, outputs on a printed tab. Returns (svg, jack centres)."""
    out = [f'<rect x="{f1(x0)}" y="{f1(y0)}" width="{f1(x1 - x0)}" height="{f1(y1 - y0)}" rx="{f1(7 * s)}" fill="url(#stp)"/>',
           f'<rect x="{f1(x0 + .5)}" y="{f1(y0 + .5)}" width="{f1(x1 - x0 - 1)}" height="{f1(y1 - y0 - 1)}" rx="{f1(7 * s - .5)}" fill="none" stroke="#fff" stroke-opacity=".12"/>']
    n = len(jacks)
    pitch = (x1 - x0 - 12) / n
    pos = []
    jy = y1 - 17 * s
    ls = 5.6 * s
    for i, (lab, is_out) in enumerate(jacks):
        jx = x0 + 6 + pitch * (i + 0.5)
        pos.append((jx, jy))
        ly = y0 + 11.5 * s
        if is_out:
            tw = max(measure(MICRO, lab, ls) + 8 * s, 26 * s)
            out.append(f'<rect x="{f1(jx - tw / 2)}" y="{f1(ly - 7.6 * s)}" width="{f1(tw)}" height="{f1(jy + 13 * s - ly + 7.6 * s)}" rx="{f1(4 * s)}" fill="{c["strip_tab"]}"/>')
            out.append(text(MICRO, lab, ls, jx, ly, c["strip_bg"], "middle")[0])
        else:
            out.append(text(MICRO, lab, ls, jx, ly, c["strip_text"], "middle")[0])
        t = f"translate({f1(jx)} {f1(jy)})" + (f" scale({s:g})" if s != 1 else "")
        out.append(f'<use href="#J" transform="{t}"/>')
    return "".join(out), pos


def patch(c, pos, patches, dfs, clip, prefix, s=1.0, max_depth=96, fill=None):
    """Hang the cables. Depth grows with the distance between the plugs; with `fill`, the longest reaches it."""
    shadows, bodies, low = [], [], 0
    far = max(abs(pos[a][0] - pos[b][0]) for a, b, _ in patches)
    for k, (a, b, col) in enumerate(patches):
        dist = abs(pos[a][0] - pos[b][0])
        depth = fill * (0.55 + 0.45 * dist / far) if fill else min(max_depth, 30 + dist * 0.2)
        low = max(low, max(pos[a][1], pos[b][1]) + depth)
        s_, b_ = cable(pos[a], pos[b], CABLE_COLOURS[col], depth, 2.6 + 1.4 * math.sqrt(depth / 40), k * 1.7, s)
        shadows.append(s_)
        bodies.append(b_)
    svg = (f'<g clip-path="url(#{clip})" fill="none" stroke="#000" stroke-opacity=".2" stroke-width="{f1(7 * s)}" stroke-linecap="round">{"".join(shadows)}</g>'
           + "".join(bodies))
    return svg, low


# ---- the scene ----------------------------------------------------------------------------------------------
def body_frame(c, X0, X1, Y0, Y1, CW, dfs, cid):
    PX0, PX1 = X0 + CW, X1 - CW
    dfs.append(f'<clipPath id="{cid}"><rect x="{f1(X0)}" y="{f1(Y0)}" width="{f1(X1 - X0)}" height="{f1(Y1 - Y0)}"/></clipPath>')
    out = [f'<rect x="{f1(X0 + 6)}" y="{f1(Y1 - 8)}" width="{f1(X1 - X0 - 12)}" height="14" rx="7" fill="#000" fill-opacity="{c["floor"]}" filter="url(#blur)"/>',
           f'<rect x="{f1(PX0 - 2)}" y="{f1(Y0 + 1)}" width="{f1(PX1 - PX0 + 4)}" height="{f1(Y1 - Y0 - 2)}" fill="url(#pn)"/>',
           f'<use href="#br" clip-path="url(#{cid})"/>',
           f'<rect x="{f1(PX0)}" y="{f1(Y0 + 1)}" width="{f1(PX1 - PX0)}" height="{f1(Y1 - Y0 - 2)}" fill="url(#lit)"/>',
           f'<rect x="{f1(PX0)}" y="{f1(Y0 + 1)}" width="{f1(PX1 - PX0)}" height="{f1(Y1 - Y0 - 2)}" fill="url(#sheen)"/>',
           f'<rect x="{f1(PX0)}" y="{f1(Y0 + 1)}" width="{f1(PX1 - PX0)}" height="{f1(Y1 - Y0 - 2)}" fill="url(#vig)"/>',
           f'<path d="M{f1(PX0)} {f1(Y0 + 1.6)}H{f1(PX1)}" stroke="#fff" stroke-opacity=".5" stroke-width="1.2"/>',
           f'<path d="M{f1(PX0)} {f1(Y1 - 1.5)}H{f1(PX1)}" stroke="#000" stroke-opacity=".35" stroke-width="1.5"/>',
           # the cheeks cast a little shade on the panel
           f'<rect x="{f1(PX0)}" y="{f1(Y0 + 1)}" width="7" height="{f1(Y1 - Y0 - 2)}" fill="url(#cl)"/>',
           f'<rect x="{f1(PX1 - 7)}" y="{f1(Y0 + 1)}" width="7" height="{f1(Y1 - Y0 - 2)}" fill="url(#cr)"/>']
    for sx in (PX0 + 10, PX1 - 10):
        for sy in (Y0 + 12, Y1 - 12):
            out.append(screw(sx, sy))
    out.append(cheek(X0, Y0 - 4, CW + 2, Y1 - Y0 + 8, True, c))
    out.append(cheek(X1 - CW - 2, Y0 - 4, CW + 2, Y1 - Y0 + 8, False, c))
    return "".join(out)


def legend_block(c, x, y, width, rs=11.5, bs=8.6):
    """The role (and the 'before' line) as panel legends. Returns (svg, baseline of the last line)."""
    fonts = {False: MICRO, True: MICRO}
    out, last = [], y
    if CFG["role"]:
        for line, w in rich_lines(NP.spans(CFG["role"].upper()), fonts, rs, width):
            svg, _ = rich_path(line, fonts, rs, fills={False: c["legend"], True: c["accent"]})
            svg = re.sub(r'd="([^"]+)"', lambda m: f'd="{compact(m.group(1))}"', svg)
            out.append(f'<g transform="translate({f1(x)} {f1(y)})">{svg}</g>')
            last = y
            y += rs * 1.6
        y += bs * 0.5
    if CFG["before"]:
        for line, w in rich_lines(NP.spans(NP.plain(CFG["before"]).upper()), fonts, bs, width):
            svg, _ = rich_path(line, fonts, bs, fills={False: c["muted"], True: c["muted"]})
            svg = re.sub(r'd="([^"]+)"', lambda m: f'd="{compact(m.group(1))}"', svg)
            out.append(f'<g transform="translate({f1(x)} {f1(y)})">{svg}</g>')
            last = y
            y += bs * 1.75
    return "".join(out), last


def role_size(width, size=11.5, floor=10.2):
    """The role on one line when a slightly smaller size allows it; otherwise wrapped, smaller past two lines."""
    if not CFG["role"]:
        return size
    w1 = measure(MICRO, NP.plain(CFG["role"]).upper(), size)
    if w1 > width and w1 * floor / size <= width:
        return size * width / w1 - 0.01
    n = len(rich_lines(NP.spans(CFG["role"].upper()), {False: MICRO, True: MICRO}, size, width))
    return size if n <= 2 else 9.6


def desktop(c, dfs, css):
    X0, X1, Y0, CW = 6, W - 6, 6, 22
    PX0, PX1 = X0 + CW, X1 - CW
    IX0, IX1 = PX0 + 24, PX1 - 24
    out = []
    # logotype
    size = min(66.0, (IX1 - IX0) / (measure(MICRO, NAME, 100) / 100))
    nd, nw, _, _ = tpath(MICRO, NAME, size)
    base = Y0 + 22 + size * 0.75
    out.append(f'<path fill="{c["legend"]}" transform="translate({f1(IX0 - size * 0.02)} {f1(base)})" d="{nd}"/>')
    rule = base + 17
    out.append(f'<path d="M{IX0} {f1(rule)}H{IX1}" stroke="{c["legend"]}" stroke-width="1.4"/>'
               f'<path d="M{IX0} {f1(rule + 4)}H{IX1}" stroke="{c["accent"]}" stroke-width="1.4"/>')
    # model designation, then the role in what is left of the line
    model = f"{initials(NAME)}-{N}"
    sub = f"{N}-STEP SEMI-MODULAR SYNTHESIZER"
    ms, mw = text(MICRO, model, 21, IX1, rule + 31, c["legend"], "end")
    out.append(ms)
    out.append(text(MICRO, sub, 5.6, IX1, rule + 44, c["muted"], "end", tracking=0.4)[0])
    sub_w = measure(MICRO, sub, 5.6) + 0.4 * (len(sub) - 1)
    role_w = IX1 - IX0 - max(mw, sub_w) - 28
    lg, last = legend_block(c, IX0, rule + 25, role_w, rs=role_size(role_w))
    out.append(lg)

    top = max(166, math.ceil(last + 20))
    bot = top + 136
    Y1 = bot + 80
    frame = body_frame(c, X0, X1, Y0, Y1, CW, dfs, "bd")
    sx1 = IX0 + 378
    out.append(sequencer(c, IX0, sx1, top, bot))
    vx0, vx1 = sx1 + 14, sx1 + 14 + 198
    out.append(box(c, vx0, vx1, top, bot, "VOICE"))
    sc, loop_w = scope(c, vx0 + 14, top + 18, vx1 - vx0 - 28, 54, dfs)
    out.append(sc)
    css.append(f".tr{{animation:tr {LOOP:g}s linear infinite}}@keyframes tr{{to{{transform:translateX({f1(-loop_w)}px)}}}}")
    for j, (lab, v) in enumerate((("TUNE", 0.5), ("CUTOFF", 0.64), ("DECAY", 0.36))):
        kx = vx0 + (vx1 - vx0) * (j + 0.5) / 3
        out.append(big_knob(kx, bot - 25, v, c, scale=0.6, label=lab))
    ox0 = vx1 + 14
    out.append(box(c, ox0, IX1, top, bot, "OUTPUT"))
    v_svg, v_css = vu(c, ox0 + 13, top + 18, IX1 - ox0 - 26, 56)
    out.append(v_svg)
    css.append(v_css)
    out.append(small_knob(ox0 + 32, bot - 25, 0.7, c))
    out.append(text(MICRO, "RATE", 5.6, ox0 + 32, bot - 47, c["legend"], "middle")[0])
    out.append(f'<use href="#Lg" x="{f1(ox0 + 56)}" y="{f1(bot - 40)}"/><use href="#Og" class="lfo" x="{f1(ox0 + 56)}" y="{f1(bot - 40)}"/>')
    out.append(toggle(c, ox0 + 90, bot - 22, "POWER"))
    out.append(f'<use href="#L" x="{f1(ox0 + 116)}" y="{f1(bot - 22)}"/><use href="#O" x="{f1(ox0 + 116)}" y="{f1(bot - 22)}"/>')
    # patch row and cables
    s_svg, pos = strip(c, IX0 - 4, IX1 + 4, bot + 10, Y1 - 12)
    out.append(s_svg)
    p_svg, low = patch(c, pos, PATCHES, dfs, "bd", "c")
    out.append(p_svg)
    return frame + "".join(out), math.ceil(low + 10)


def phone_role(width, room):
    """Role size for the phone: the largest that fits `room` px of height in at most three lines."""
    if not CFG["role"]:
        return 0, []
    fonts = {False: MICRO, True: MICRO}
    for size in (27, 25, 23, 21, 19, 17):
        lines = rich_lines(NP.spans(CFG["role"].upper()), fonts, size, width)
        h = size * 0.75 + (len(lines) - 1) * size * 1.55
        if len(lines) <= 3 and h <= room:
            return size, lines
    return size, lines[:3]


def phone(c, dfs, H):
    """The arrangement under 520 px: the name on two lines next to a big NOTE display, the role, a short patch row."""
    X0, X1, Y0, CW = 6, W - 6, 6, 22
    PX0, PX1 = X0 + CW, X1 - CW
    IX0, IX1 = PX0 + 26, PX1 - 26
    lines = NP.split_two(NAME)
    em = max(measure(MICRO, ln, 100) / 100 for ln in lines)
    two = len(lines) == 2

    def layout(size):
        cap = size * 0.75
        b1 = Y0 + 28 + cap
        b2 = b1 + cap + size * 0.33 if two else b1
        dh = b2 - (b1 - cap)
        dw = min(dh * 0.68, 118)
        rule = b2 + 24
        return cap, b1, b2, dh, dw, rule

    size = 104.0
    while True:
        cap, b1, b2, dh, dw, rule = layout(size)
        size_w = (IX1 - IX0 - dw - 30) / em
        if size_w < size - 0.5:
            size = size_w
            continue
        rs, rlines = phone_role(IX1 - IX0, 120)
        role_h = (rs * 0.75 + (len(rlines) - 1) * rs * 1.55) if rlines else 0
        y_role = rule + 26 + rs * 0.75
        strip_y0 = (y_role + role_h - rs * 0.75 + 26) if rlines else rule + 26
        strip_y1 = strip_y0 + 64
        Y1 = strip_y1 + 14
        need = Y1 + 58
        if need <= H or size < 60:
            break
        size -= 2
    out = []
    frame = body_frame(c, X0, X1, Y0, Y1, CW, dfs, "bdp")
    for i, ln in enumerate(lines):
        d, _, _, _ = tpath(MICRO, ln, size)
        out.append(f'<path fill="{c["legend"]}" transform="translate({f1(IX0 - size * 0.02)} {f1(b1 if i == 0 else b2)})" d="{d}"/>')
    out.append(display(c, IX1 - dw, b1 - cap, dw, dh))
    out.append(f'<path d="M{IX0} {f1(rule)}H{IX1}" stroke="{c["legend"]}" stroke-width="2.6"/>'
               f'<path d="M{IX0} {f1(rule + 7)}H{IX1}" stroke="{c["accent"]}" stroke-width="2.6"/>')
    fonts = {False: MICRO, True: MICRO}
    y = y_role
    for line, w in rlines:
        svg, _ = rich_path(line, fonts, rs, fills={False: c["legend"], True: c["accent"]})
        svg = re.sub(r'd="([^"]+)"', lambda m: f'd="{compact(m.group(1))}"', svg)
        out.append(f'<g transform="translate({f1(IX0)} {f1(y)})">{svg}</g>')
        y += rs * 1.55
    s_svg, pos = strip(c, IX0 - 4, IX1 + 4, strip_y0, strip_y1, PHONE_STRIP, s=1.7)
    out.append(s_svg)
    room = H - 12 - max(p[1] for p in pos)
    p_svg, low = patch(c, pos, PHONE_PATCHES, dfs, "bdp", "p", s=1.7, fill=max(30, room))
    out.append(p_svg)
    return frame + "".join(out)


def banner(theme):
    c = THEMES[theme]
    dfs = defs(theme)
    css = []
    desk, H = desktop(c, dfs, css)
    mob = phone(c, dfs, H)
    dfs.append(f'<g id="br">{brushed(28, 6, W - 56, H, c)}</g>')
    st = 100.0 / N
    base_css = f"""
.st,.sg{{opacity:0;animation:st {LOOP:g}s step-end infinite}}
@keyframes st{{0%{{opacity:1}}{f2(st)}%{{opacity:0}}}}
.clk{{opacity:0;animation:clk {STEP * 2:g}s step-end infinite}}
@keyframes clk{{0%{{opacity:1}}25%{{opacity:0}}}}
.lfo{{animation:lfo {LOOP / 2:g}s ease-in-out infinite alternate}}
@keyframes lfo{{from{{opacity:.05}}to{{opacity:1}}}}
.ph{{visibility:hidden}}
@media (max-width:520px){{.dk{{visibility:hidden}}.ph{{visibility:visible}}}}
.sw{{animation:sw 4s ease-in-out infinite alternate}}
@keyframes sw{{from{{transform:skewX(-2.6deg)}}to{{transform:skewX(2.6deg)}}}}
@media (prefers-reduced-motion:reduce){{.st,.sg,.clk,.lfo,.tr,.nd,.sw{{animation:none}}.s0{{opacity:1}}}}
"""
    label = NP.esc(NAME + (f". {NP.plain(CFG['role'])}" if CFG["role"] else "")
                   + " Drawn as the logotype of a synthesizer whose sequencer plays the letters of the name.")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {W} {H}" role="img" aria-label="{label}">'
        f"<title>{label}</title><style>{base_css}{''.join(css)}</style><defs>{''.join(dfs)}</defs>"
        f'<g class="dk">{desk}</g><g class="ph">{mob}</g></svg>'
    )


# ---- link buttons ------------------------------------------------------------------------------------------
def link_svg(theme, label, colour):
    """A button cut from the panel: a patched jack in the link's cable colour and the label as a panel legend."""
    c = THEMES[theme]
    size = 9.4
    d, w, _, _ = tpath(MICRO, label.upper(), size, tracking=1.2)
    h, pad_l, pad_r = 34, 36, 14
    if pad_l + w + pad_r > 300:
        size *= (300 - pad_l - pad_r) / w
        d, w, _, _ = tpath(MICRO, label.upper(), size, tracking=1.2 * size / 9.4)
    Wb = math.ceil(pad_l + w + pad_r)
    jy = h / 2
    hexp = "M" + "L".join(f"{f1(10.2 * math.cos(math.pi / 6 + i * math.pi / 3))} {f1(10.2 * math.sin(math.pi / 6 + i * math.pi / 3))}" for i in range(6)) + "Z"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wb}" height="{h}" viewBox="0 0 {Wb} {h}" role="img" aria-label="{NP.esc(label)}">'
        f'<defs><linearGradient id="bp" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{c["panel"][0]}"/><stop offset="1" stop-color="{c["panel"][2]}"/></linearGradient>'
        '<linearGradient id="nt" x1="0" y1="0" x2=".3" y2="1"><stop offset="0" stop-color="#fbfcfd"/><stop offset=".5" stop-color="#a7adb3"/><stop offset="1" stop-color="#e6e9ec"/></linearGradient></defs>'
        f'<rect x=".5" y=".5" width="{Wb - 1}" height="{h - 1}" rx="6" fill="url(#bp)" stroke="{c["box"]}" stroke-opacity=".5"/>'
        f'<g transform="translate(18 {f1(jy)})"><path d="{hexp}" fill="url(#nt)" stroke="#5b6168" stroke-width=".6"/>'
        f'<circle r="7.6" fill="{shade(colour, .5)}"/><circle r="6.7" fill="{colour}"/><circle r="3.9" fill="{shade(colour, .78)}" stroke="{shade(colour, .5)}" stroke-width=".7"/>'
        f'<path d="M-4.9 -2.6A5.8 5.8 0 0 1 2 -5.4" stroke="#fff" stroke-opacity=".7" stroke-width="1.2" fill="none" stroke-linecap="round"/></g>'
        f'<path fill="{c["legend"]}" transform="translate({pad_l} {f1(jy + size * 0.375)})" d="{d}"/></svg>'
    )


def main():
    for theme in ("dark", "light"):
        NP.write(theme, banner(theme))
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"], CABLE_COLOURS[i % len(CABLE_COLOURS)]))
    print(f"{NAME}: {N} steps ({''.join(SEQ)}), loop {LOOP:g}s")


if __name__ == "__main__":
    main()
