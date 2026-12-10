#!/usr/bin/env python3
"""Chrome's link buttons: the original's glossy Aqua gel pills, redrawn as vector SVG.

The original drew them on a 2D canvas (aquaPill in hero.js, the same pill that holds the role) at 316 x 104 and
showed them at 158 x 52 with no icon; this file draws the same layers at that size: a soft drop shadow, the
four-stop blue gel, a dark rim, the white gloss across the top and the cyan glow along the bottom, and the label
in white Open Sans Bold with its navy shadow, as paths. A pill is 150 px wide (the original's), wider for long
labels; very long ones set smaller, then end in an ellipsis, so no button passes 300 px.
"""
import math

import nameplate as NP
from nptext import measure, text_path

SANS = NP.font("OpenSans", "OpenSans.ttf")
VAR = {"wght": 700}
SIZE, MIN_SIZE = 17.0, 15.0
X0, Y0, PH = 4, 5, 40        # the pill's place and height in the image (the original's 8, 10, 80 at 2x)
PILL_W = 150                 # the original's width
PAD = 21                     # least room between the label and the pill's ends
H = 52
MAX_W = 300
BASE = 30.6                  # label baseline (caps centred a little above the pill's middle, as drawn)
BLUR = 7                     # the drop shadow's blur (the canvas's shadowBlur 28 at 2x)
SHADOW = {"dark": ("#000a28", 0.6), "light": ("#002878", 0.35)}


def fmt(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def fit(label):
    """The label at the largest size that fits a pill under MAX_W (an ellipsis when even the smallest does not)."""
    text = " ".join(label.split())
    room = MAX_W - 2 * X0 - 2 * PAD
    width = lambda t, s: measure(SANS, t, s, 0, VAR)
    if width(text, SIZE) <= room:
        return text, SIZE
    if width(text, MIN_SIZE) <= room:
        return text, SIZE * room / width(text, SIZE)
    while len(text) > 1 and width(text.rstrip() + "…", MIN_SIZE) > room:
        text = text[:-1]
    return text.rstrip() + "…", MIN_SIZE


def capsule(x, y, w, h, extra=""):
    return f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" rx="{fmt(h / 2)}"{extra}/>'


def link_svg(theme, label):
    text, size = fit(label)
    d, tw, _, _ = text_path(SANS, text, size, 0, VAR)
    w = max(PILL_W, math.ceil(tw + 2 * PAD))
    W = w + 2 * X0
    x, y, h = X0, Y0, PH
    sc, so = SHADOW[theme]
    ins = h * 0.22  # the gloss: inset from the ends, from 7% to 51% of the height
    gy, gh = y + h * 0.07, h * 0.44
    a = NP.esc(label)
    defs = (
        '<defs>'
        f'<filter id="s" x="-25%" y="-60%" width="150%" height="220%"><feGaussianBlur stdDeviation="{BLUR}"/></filter>'
        # the shadow fades out at the image's edges (the original's canvas cut it off square)
        '<filter id="f"><feGaussianBlur stdDeviation="1.5"/></filter>'
        f'<mask id="m" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}">'
        f'<rect x="2.5" y="2.5" width="{W - 5}" height="{H - 5}" rx="10" fill="#fff" filter="url(#f)"/></mask>'
        '<filter id="t" x="-10%" y="-30%" width="120%" height="160%">'
        '<feDropShadow dx="0" dy="1" stdDeviation="1" flood-color="#00195a" flood-opacity=".85"/></filter>'
        f'<linearGradient id="g" x1="0" y1="{y}" x2="0" y2="{y + h}" gradientUnits="userSpaceOnUse">'
        '<stop offset="0" stop-color="#bff3ff"/><stop offset=".45" stop-color="#29a8ff"/>'
        '<stop offset=".55" stop-color="#0058d6"/><stop offset="1" stop-color="#38d0ff"/></linearGradient>'
        f'<linearGradient id="l" x1="0" y1="{fmt(gy)}" x2="0" y2="{fmt(gy + gh)}" gradientUnits="userSpaceOnUse">'
        '<stop offset="0" stop-color="#fff" stop-opacity=".95"/><stop offset="1" stop-color="#fff" stop-opacity=".12"/></linearGradient>'
        f'<radialGradient id="b" cx="{fmt(x + w / 2)}" cy="{fmt(y + h * 1.05)}" r="{fmt(w * 0.45)}" gradientUnits="userSpaceOnUse">'
        '<stop offset="0" stop-color="#a0faff" stop-opacity=".55"/><stop offset="1" stop-color="#a0faff" stop-opacity="0"/></radialGradient>'
        f'<clipPath id="c">{capsule(x, y, w, h)}</clipPath>'
        '</defs>'
    )
    body = (
        '<g mask="url(#m)">' + capsule(x, y + h * 0.12, w, h, f' fill="{sc}" fill-opacity="{so}" filter="url(#s)"') + '</g>'
        + capsule(x, y, w, h, ' fill="url(#g)"')
        + capsule(x + 0.5, y + 0.5, w - 1, h - 1, ' fill="none" stroke="#001e6e" stroke-opacity=".75" stroke-width="1.25"')
        + capsule(x + ins, gy, w - 2 * ins, gh, ' fill="url(#l)"')
        + f'<rect x="{x}" y="{fmt(y + h / 2)}" width="{w}" height="{fmt(h / 2)}" fill="url(#b)" clip-path="url(#c)"/>'
        + f'<path filter="url(#t)" fill="#fff" transform="translate({fmt((W - tw) / 2)} {fmt(BASE)})" d="{d}"/>'
    )
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
            f'aria-label="{a}"><title>{a}</title>{defs}{body}</svg>\n')


def main():
    for i, link in enumerate(NP.links()):
        for theme in ("dark", "light"):
            NP.write_link(i, theme, link_svg(theme, link["label"]))


if __name__ == "__main__":
    main()
