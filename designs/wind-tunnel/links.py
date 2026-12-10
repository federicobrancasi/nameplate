#!/usr/bin/env python3
"""Wind Tunnel's link buttons, as in the original README: an outlined pill with the label in Geist Mono capitals.

One SVG per link and theme (nameplate.write_link). Each image holds a 34 px pill with 4 px above it and 8 px under
it (the original's 12 px that space the rows when they wrap on a phone, mostly under the pill, so the row starts
right under the banner) and 1 px at each side, so with the README's space between images the pills sit 6 px
apart, as they did. Long labels set smaller, then end in an ellipsis, so no button passes 300 px.
"""
import math

import nameplate as NP
from nptext import measure, text_path

MONO = NP.font("GeistMono", "GeistMono[wght].ttf")
VAR = {"wght": 500}
SIZE, MIN_SIZE = 11.5, 10.0  # label px
TRACK = 0.08                 # em
CAP = 0.71                   # Geist Mono's cap height, em
PILL_H = 34
PAD = 11                     # text to the pill's ends
TOPM, BOTM = 4, 8            # top and bottom margins inside the image
SIDE = 1                     # margin at each side (+ the README's ~4 px space = the original's 6 px)
MAX_W = 300
THEMES = {
    "dark": {"fg": "#f0f6fc", "pill": "#3d444d"},
    "light": {"fg": "#1f2328", "pill": "#d1d9e0"},
}


def fmt(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def fit(label):
    """The label in capitals at the largest size that fits (an ellipsis when even the smallest does not)."""
    text = " ".join(label.split()).upper()
    room = MAX_W - 2 * SIDE - 2 * PAD - 2
    width = lambda t, s: measure(MONO, t, s, TRACK * s, VAR)
    if width(text, SIZE) <= room:
        return text, SIZE
    if width(text, MIN_SIZE) <= room:
        return text, SIZE * room / width(text, SIZE)
    while len(text) > 1 and width(text.rstrip() + "…", MIN_SIZE) > room:
        text = text[:-1]
    return text.rstrip() + "…", MIN_SIZE


def link_svg(theme, label):
    t = THEMES[theme]
    text, size = fit(label)
    d, tw, _, _ = text_path(MONO, text, size, TRACK * size, VAR)
    w = math.ceil(tw + 2 * PAD)
    W, H = w + 2 * SIDE, TOPM + PILL_H + BOTM
    x, y = SIDE + (w - tw) / 2, TOPM + PILL_H / 2 + size * CAP / 2
    a = NP.esc(label)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" '
            f'aria-label="{a}"><title>{a}</title>'
            f'<rect x="{fmt(SIDE + .5)}" y="{fmt(TOPM + .5)}" width="{w - 1}" height="{PILL_H - 1}" rx="{fmt((PILL_H - 1) / 2)}" '
            f'fill="none" stroke="{t["pill"]}"/>'
            f'<path transform="translate({fmt(x)} {fmt(y)})" fill="{t["fg"]}" d="{d}"/></svg>\n')


def main():
    for i, link in enumerate(NP.links()):
        for theme in THEMES:
            NP.write_link(i, theme, link_svg(theme, link["label"]))


if __name__ == "__main__":
    main()
