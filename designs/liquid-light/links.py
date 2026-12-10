#!/usr/bin/env python3
"""Liquid Light's link buttons: the original's frosted liquid-glass pills, each over its own small light.

The glass is rendered by the banner's engine (the `pill` scene in scene.js, pills.mjs) at 2x and embedded as one
small opaque WebP on the page colour, as the original pills were; the label is Geist, as vector paths, on top.
A pill is 146 x 52 px (the original's), wider for a long label; very long labels set smaller, then end in an
ellipsis, so no button passes 300 px. The colours follow what the link is, as in the original row (the site and
email azure, LinkedIn teal, X violet; GitHub takes the warm light of the original's films pill).
"""
import base64
import gzip
import hashlib
import io
import json
import math
import os
import subprocess

import numpy as np
from PIL import Image

import nameplate as NP
from nptext import measure, text_path

HERE = os.path.dirname(os.path.abspath(__file__))
GEIST = NP.font("Geist", "Geist[wght].ttf")
VAR = {"wght": 560}
H = 128                     # the original's design space: 360 x 128, shown 52 px tall
K = 52 / H                  # display px per design unit
MIN_W = 146                 # px: the original's width
MARGIN = 16                 # design units around the glass (the light spills into it)
PAD = 56                    # design units from the glass's ends to the label
SIZE, MIN_SIZE = 35.0, 30.0  # label size, design units
TRACK = -0.012              # em
BASE = H / 2 + 12           # label baseline
MAX_W = 300
INK = {"dark": "#f5f7ff", "light": "#0b1020"}
# hue and seed by kind, the original's; more links of a kind take the next hue in the list
LIGHTS = {"website": ("azure", 0.4), "github": ("ember", 2.0), "linkedin": ("teal", 1.1), "x": ("violet", 2.3),
          "email": ("azure", 3.3)}
HUES = ["azure", "violet", "teal", "ember"]
SOURCES = ("engine.js", "engine.html", "scene.js", "pills.mjs")


def fmt(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def fit(label):
    """The label at the largest size that fits a pill under MAX_W (an ellipsis when even the smallest does not)."""
    text = " ".join(label.split())
    room = MAX_W / K - 2 * (MARGIN + PAD) - 2
    width = lambda t, s: measure(GEIST, t, s, TRACK * s, VAR)
    if width(text, SIZE) <= room:
        return text, SIZE
    if width(text, MIN_SIZE) <= room:
        return text, SIZE * room / width(text, SIZE)
    while len(text) > 1 and width(text.rstrip() + "…", MIN_SIZE) > room:
        text = text[:-1]
    return text.rstrip() + "…", MIN_SIZE


def plan(links):
    """Per link: its label as a path, and the pill the engine renders for it."""
    seen = {}
    out = []
    for link in links:
        text, size = fit(link["label"])
        d, tw, _, _ = text_path(GEIST, text, size, TRACK * size, VAR)
        wd = max(MIN_W, math.ceil((tw + 2 * (MARGIN + PAD)) * K))  # px, a whole number
        hue, seed = LIGHTS[link["kind"]] if link["kind"] in LIGHTS else LIGHTS["website"]
        n = seen.get(link["kind"], 0)
        seen[link["kind"]] = n + 1
        if n:
            hue, seed = HUES[(HUES.index(hue) + n) % len(HUES)], seed + 0.9 * n
        out.append({"label": link["label"], "d": d, "tw": tw, "wd": wd,
                    "pill": {"w": round(wd / K, 3), "hue": hue, "seed": round(seed, 3)}})
    return out


def render(pills):
    """The glass for every pill and theme, at 2x, as {theme: [RGB arrays]} (rendered again only when it changes)."""
    cache = NP.cache_dir()
    job = {"scale": 2 * K, "themes": list(INK), "pills": [p["pill"] for p in pills]}
    blob = json.dumps(job, sort_keys=True)
    h = hashlib.sha256(blob.encode())
    for f in SOURCES:
        with open(os.path.join(HERE, f), "rb") as fh:
            h.update(fh.read())
    stamp, stamp_file = h.hexdigest()[:16], os.path.join(cache, "pills.stamp")
    if not (os.path.exists(stamp_file) and open(stamp_file).read() == stamp):
        with open(os.path.join(cache, "pills.json"), "w") as f:
            f.write(blob)
        subprocess.run(["node", os.path.join(HERE, "pills.mjs"), cache], check=True)
        with open(stamp_file, "w") as f:
            f.write(stamp)
    out = {}
    for th in INK:
        out[th] = []
        for i, p in enumerate(pills):
            raw = gzip.decompress(open(os.path.join(cache, "pills", f"{th}-{i}.gz"), "rb").read())
            out[th].append(np.frombuffer(raw, np.uint8).reshape(104, 2 * p["wd"], 4)[..., :3])
    return out


def link_svg(theme, p, rgb):
    buf = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(rgb)).save(buf, "WEBP", quality=88, method=6)
    W, Hd = p["wd"], round(H * K)
    x = (W - p["tw"] * K) / 2
    a = NP.esc(p["label"])
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{Hd}" viewBox="0 0 {W} {Hd}" role="img" '
            f'aria-label="{a}"><title>{a}</title>'
            f'<image width="{W}" height="{Hd}" preserveAspectRatio="none" '
            f'href="data:image/webp;base64,{base64.b64encode(buf.getvalue()).decode()}"/>'
            f'<path transform="translate({fmt(x)} {fmt(BASE * K)}) scale({K:.5f})" fill="{INK[theme]}" d="{p["d"]}"/></svg>\n')


def main():
    links = NP.links()
    if not links:
        return
    pills = plan(links)
    glass = render(pills)
    for th in INK:
        for i, p in enumerate(pills):
            NP.write_link(i, th, link_svg(th, p, glass[th][i]))


if __name__ == "__main__":
    main()
