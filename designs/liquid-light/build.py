#!/usr/bin/env python3
"""Liquid Light: a drop of liquid glass drifts over a name in an aurora of light, and bends it.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs liquid-light

Steps (intermediates in $NAMEPLATE_CACHE):
  1. this file    lays out the name and the role (Geist, as vector paths) and the drop's path, for the desktop
                  column and, when there is a role, for the phone column (the role is set larger there)
  2. render.mjs   renders the layers in headless Chrome with WebGL2 (engine.js): the aurora alone (one frame per
                  1/10 s), the halo the light takes around the text, and every 1/20 s the glass and, apart, its
                  soft shadow and caustic, each cropped to where it is (the glass refracts the aurora frame on
                  screen at that moment)
  3. this file    encodes every frame as its own small WebP (Pillow; the qualities step down if a banner would pass
                  2.9 MB) and stacks them in one SVG per theme: aurora frames, halo, the text as vector paths,
                  the drops' shadow, glass frames. One step-end CSS animation with a per-frame delay shows each
                  frame in turn, so the loop keeps full speed in Safari. The banner keeps only the rows where
                  something shows, so the link buttons sit right under it.
  4. links.py     the link buttons: the original's glass pills (pills.mjs renders them with the same engine)
"""
import base64
import gzip
import hashlib
import io
import json
import math
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

import links
import nameplate as NP
from nptext import measure, missing, text_path, wrap

HERE = os.path.dirname(os.path.abspath(__file__))
CFG = NP.config()
NAME = " ".join(CFG["name"].split())
ROLE = " ".join(NP.plain(CFG["role"]).split())
if ROLE.endswith(".") and not ROLE.endswith(".."):
    ROLE = ROLE[:-1]  # the line reads as a subtitle, without a full stop (as in the original)
CACHE = NP.cache_dir()

# ---- the original's design space (1440 x 720), shown 846 px wide ------------------------------------------
W, H = 1440, 720
U = W / 1692
K = 846 / W  # display px per design unit
PERIOD, FPS, BG_FPS = 6.0, 20, 10
BG_SCALE = 2 / 3  # the aurora: 960 px wide (it is all soft light)
TILE_SCALE = 0.85  # the glass: 1224 px wide; it carries the bent letters
PHONE_SCALE = 0.42  # the phone column shows the glass at a third of the size
SHADOW_SCALE = 0.2  # the drops' shadow and caustic are soft
HALO_SCALE = K
CALM = 1.5  # seconds into the loop shown with prefers-reduced-motion (the drop at the end of its sweep)

GEIST = NP.font("Geist", "Geist[wght].ttf")
NAME_SIZE, NAME_WGHT, NAME_TRACK = 162 * U, 600, -0.038
ROLE_SIZE, ROLE_WGHT, ROLE_TRACK = 49 * U, 480, -0.012
CAP = 0.71  # Geist's cap height, em
NAME_MAX_W = 0.8 * W  # wider names get smaller ...
NAME_MIN = 0.6  # ... down to this fraction; then the name breaks onto two lines
NAME_PITCH = 1.04  # line pitch of a two-line name, em
REF_W = 1099.7  # "Federico Brancasi": the drop sweeps 0.24 W either side of the centre over a name this wide
ROLE_LEAD = 1.3
CENTER = 370.3  # the text block's vertical centre (the original's)
DROP_DY = 16.6  # the drop rides this far below the middle of the capitals
# phone: the banner is shown at ~0.36x, so the role is set larger and may wrap
PHONE_ROLE = 58.0
PHONE_ROLE_W = 0.83 * W
PHONE_LAST = 640  # the phone's last role baseline stays above this ...
TOP_MIN = 120  # ... unless the name would have to rise above this
DESK_ROLE_W = 0.8 * W
MAX_LINES = 3
PHONE_MAX_W = 500  # px: at or below this width the banner uses its phone layout

THEMES = {
    # name ink, role ink and the alpha the original's role had (mixed in linear light there)
    "dark": {"bg": "#0d1117", "name": "#f5f7ff", "role": "#e1e8ff", "role_a": 0.72},
    "light": {"bg": "#ffffff", "name": "#0b1020", "role": "#0b1020", "role_a": 0.66},
}


def hexrgb(h):
    return np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)])


def lin(c):
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def srgb(c):
    c = np.maximum(c, 0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def role_alpha(th):
    """The original mixed the role into the light in linear light; the browser mixes in sRGB. This alpha gives
    the same colour over the page."""
    t = THEMES[th]
    c, bg = hexrgb(t["role"]), hexrgb(t["bg"])
    want = srgb(t["role_a"] * lin(c) + (1 - t["role_a"]) * lin(bg))
    return float(np.mean((want - bg) / (c - bg)))


def fmt(v, nd=2):
    s = f"{v:.{nd}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# ---- layout ------------------------------------------------------------------------------------------------
def name_lines():
    """The name on one line, smaller for long names; on two lines when one would get too small."""
    var = {"wght": NAME_WGHT}
    w = measure(GEIST, NAME, NAME_SIZE, NAME_TRACK * NAME_SIZE, var)
    if w <= NAME_MAX_W:
        return [NAME], NAME_SIZE
    s = NAME_SIZE * NAME_MAX_W / w
    lines = NP.split_two(NAME)
    if s >= NAME_SIZE * NAME_MIN or len(lines) < 2:
        return [NAME], max(s, NAME_SIZE * 0.4)
    w2 = max(measure(GEIST, ln, NAME_SIZE, NAME_TRACK * NAME_SIZE, var) for ln in lines)
    return lines, NAME_SIZE * min(1.0, NAME_MAX_W / w2)


def role_lines(size, max_w):
    """Wrap the role into balanced lines, at most MAX_LINES (smaller type when it needs more)."""
    var = {"wght": ROLE_WGHT}
    s = size
    while True:
        lines = wrap(GEIST, ROLE, s, max_w, ROLE_TRACK * s, var)
        if len(lines) <= MAX_LINES or s < size * 0.7:
            break
        s *= 0.95
    lo, hi = 0.0, max_w  # the narrowest width that needs no more lines
    while len(lines) > 1 and hi - lo > 2:
        mid = (lo + hi) / 2
        if len(wrap(GEIST, ROLE, s, mid, ROLE_TRACK * s, var)) <= len(lines):
            hi = mid
        else:
            lo = mid
    return wrap(GEIST, ROLE, s, hi, ROLE_TRACK * s, var), s


def layouts():
    """The desktop layout and, when there is a role, the phone one. The name and the drop sit in the same place
    in both (so they share the drop's shadow); only the role differs: larger on the phone, and wrapped."""
    names, ns = name_lines()
    pitch = NAME_PITCH * ns
    roles = {"d": role_lines(ROLE_SIZE, DESK_ROLE_W) if ROLE else ([], 0.0)}
    if ROLE:
        roles["p"] = role_lines(PHONE_ROLE, PHONE_ROLE_W)
    span = (len(names) - 1) * pitch  # first to last name baseline

    def role_top(rs):
        return 0.39 * ns + rs  # last name baseline to the first role baseline

    lines, rs = roles["d"]
    h = CAP * ns + span + (role_top(rs) + (len(lines) - 1) * ROLE_LEAD * rs if lines else 0)
    base = CENTER - h / 2 + CAP * ns
    if "p" in roles:  # keep the phone's longer role clear of the bottom
        lines, rs = roles["p"]
        bottom = base + span + role_top(rs) + (len(lines) - 1) * ROLE_LEAD * rs
        base -= min(max(0.0, bottom - PHONE_LAST), max(0.0, base - CAP * ns - TOP_MIN))
    last = base + span
    name_paths, widths = [], []
    for i, ln in enumerate(names):
        d, w, _, _ = text_path(GEIST, ln, ns, NAME_TRACK * ns, {"wght": NAME_WGHT})
        name_paths.append((d, (W - w) / 2, base + i * pitch))
        widths.append(w)
    drop = {
        "cx": W / 2,
        "cy": (base - CAP * ns + last) / 2 + DROP_DY,
        # the original's sweep; a little wider for names longer than his (short names clear it at both ends)
        "A": min(0.27 * W, 0.24 * W * max(1.0, max(widths) / REF_W)),
    }
    out = {}
    for key, (lines, rs) in roles.items():
        role_paths = []
        for i, ln in enumerate(lines):
            d, w, _, _ = text_path(GEIST, ln, rs, ROLE_TRACK * rs, {"wght": ROLE_WGHT})
            role_paths.append((d, (W - w) / 2, last + role_top(rs) + i * ROLE_LEAD * rs))
        out[key] = {"paths": {"name": name_paths, "role": role_paths}, "drop": drop, "name_size": ns, "role_size": rs,
                    "lines": len(names), "role_lines": len(lines)}
    return out


def ink_for(lay):
    ink = {}
    for th, t in THEMES.items():
        items = []
        for d, x, y in lay["paths"]["name"]:
            items.append({"d": d, "x": round(x, 2), "y": round(y, 2), "fill": t["name"], "alpha": 1})
        for d, x, y in lay["paths"]["role"]:
            items.append({"d": d, "x": round(x, 2), "y": round(y, 2), "fill": t["role"], "alpha": round(role_alpha(th), 4)})
        ink[th] = items
    return ink


# ---- render ------------------------------------------------------------------------------------------------
def render(variants):
    lay = lambda l: {"ink": ink_for(l), "drop": l["drop"]}
    job = {
        "period": PERIOD, "fps": FPS, "bgFps": BG_FPS, "bgScale": BG_SCALE, "themes": list(THEMES),
        "shadow": {"scale": SHADOW_SCALE, "layout": lay(variants[0][2])},
        "variants": [{"key": k, "scale": s, "haloScale": HALO_SCALE, "layout": lay(l)} for k, s, l in variants],
    }
    blob = json.dumps(job, sort_keys=True)
    h = hashlib.sha256(blob.encode())
    for f in ("engine.js", "engine.html", "scene.js", "render.mjs"):
        h.update(open(os.path.join(HERE, f), "rb").read())
    stamp = h.hexdigest()[:16]
    stamp_file = os.path.join(CACHE, "render", "stamp")
    if os.path.exists(stamp_file) and open(stamp_file).read() == stamp:
        print("render: up to date")
        return
    with open(os.path.join(CACHE, "job.json"), "w") as f:
        f.write(blob)
    t0 = time.time()
    subprocess.run(["node", os.path.join(HERE, "render.mjs"), CACHE], check=True)
    with open(stamp_file, "w") as f:
        f.write(stamp)
    print(f"render: {time.time() - t0:.0f}s")


def load(path, box):
    raw = gzip.decompress(open(path, "rb").read())
    return np.frombuffer(raw, np.uint8).reshape(box["h"], box["w"], 4)


# ---- encode ------------------------------------------------------------------------------------------------
POOL = ThreadPoolExecutor(os.cpu_count() or 4)
# WebP qualities: the aurora, the desktop glass, the phone glass, the shadow. Alpha is always lossless: lossy
# alpha quantises the soft shadow into visible rings.
QUALITY = {"bg": 90, "d": 75, "p": 65, "s": 80}
LIMIT = int(2.9 * 1048576)  # bytes per theme; the qualities step down until the banner fits


def webp(arr, q, alpha=False):
    im = Image.fromarray(np.ascontiguousarray(arr if alpha else arr[..., :3]))
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=q, method=6, **({"alpha_quality": 100} if alpha else {}))
    return buf.getvalue()


def b64(data):
    return base64.b64encode(data).decode()


class Layers:
    """The encoded layers of one theme, re-encoded at lower quality on demand."""

    def __init__(self, th, variants):
        self.th, self.variants = th, variants
        self.dir = os.path.join(CACHE, "render", th)
        self.meta = json.load(open(os.path.join(self.dir, "meta.json")))
        self.q = dict(QUALITY)
        self.enc = {}
        for part in ("bg", "s", *[k for k, _, _ in variants]):
            self.encode(part)
        self.halos = {}
        for key, _, _ in variants:
            hb = self.meta["variants"][key]["halo"]
            self.halos[key] = hb and {"box": self.box(hb, self.meta["variants"][key]["haloScale"]),
                                      "data": webp(load(os.path.join(self.dir, f"{key}-halo.gz"), hb), 90, alpha=True)}
        self.rows = crop(self, variants)

    @staticmethod
    def box(b, scale):
        return [b["x"] / scale * K, b["y"] / scale * K, b["w"] / scale * K, b["h"] / scale * K]

    def frames(self, part):
        """[(file, box, scale)] of one part: the aurora ('bg'), the shadow ('s') or a variant's glass ('d', 'p')."""
        m = self.meta
        if part == "bg":
            return [(f"bg-{i:04d}.gz", m["bg"], m["bg"]["scale"]) for i in range(m["nb"])]
        if part == "s":
            return [(f"s{i:04d}.gz", b, m["shadowScale"]) for i, b in enumerate(m["shadows"])]
        v = m["variants"][part]
        return [(f"{part}-t{i:04d}.gz", b, v["scale"]) for i, b in enumerate(v["tiles"])]

    def encode(self, part):
        q = self.q[part]
        items = self.frames(part)
        if part == "bg":
            # one crop for all aurora frames: where any of them differs from the page
            arrs = [load(os.path.join(self.dir, f), b) for f, b, _ in items]
            page = (hexrgb(THEMES[self.th]["bg"]) * 255).round()
            on = np.zeros(arrs[0].shape[:2], bool)
            for a in arrs:
                on |= (np.abs(a[..., :3].astype(np.int16) - page) > 1).any(axis=2)
            ys, xs = np.nonzero(on)
            x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
            box = self.box({"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}, items[0][2])
            self.enc[part] = [{"box": box, "data": d} for d in POOL.map(lambda a: webp(a[y0:y1, x0:x1], q), arrs)]
            return

        def one(it):
            f, b, scale = it
            return b and {"box": self.box(b, scale), "data": webp(load(os.path.join(self.dir, f), b), q, alpha=True)}

        self.enc[part] = list(POOL.map(one, items))

    def size(self, part):
        return sum(len(x["data"]) for x in self.enc[part] if x)

    def fit(self):
        """Lower the qualities until the SVG fits under LIMIT."""
        while True:
            data = svg(self.th, self, self.variants)
            if len(data) <= LIMIT:
                return data
            over = [p for p in ("d", "p", "bg") if p in self.enc and self.q[p] > 40]
            if not over:
                return data
            part = max(over, key=self.size)
            self.q[part] -= 6
            print(f"{self.th}: {len(data) / 1048576:.2f} MB, glass/aurora '{part}' down to q{self.q[part]}")
            self.encode(part)


# ---- the banner's rows -------------------------------------------------------------------------------------
# The 1440 x 720 design space has empty room above and below the aurora. The banner keeps only the rows where
# something shows over the loop (the aurora at its fullest, the drop's shadow, the glass and the text), so the
# link buttons sit right under it; the cut edges fade into the page, so the aurora keeps its soft top and bottom.
INK = 14  # a pixel shows when it differs from the page by more than this (luminance, 0..255)
TOP = 14  # px of the aurora's soft glow kept above its first ink
BOTTOM = -2  # px from the aurora's last ink (at its fullest) to the cut: its faint lowest edge goes into the bottom fade
# px: each cut edge fades into the page over this much (the top's longer, in the aurora's soft glow; the bottom's
# short, so the buttons follow closely); the glass and the text stay clear of it
FADE, FADE_BOTTOM = 10, 6
LUMA = np.array([0.299, 0.587, 0.114], np.float32)


def crop(layers, variants):
    """(y0, y1): the rows of the banner that show something over the loop, in display px."""
    page = (hexrgb(THEMES[layers.th]["bg"]) * 255).astype(np.float32)

    def rows(part):
        out = []
        for f, b, scale in layers.frames(part):
            if not b:
                continue
            a = load(os.path.join(layers.dir, f), b)
            show = (np.abs(a[..., :3].astype(np.float32) - page) * LUMA).sum(axis=2)
            if part != "bg":
                show *= a[..., 3] / 255
            ys = np.nonzero((show > INK).any(axis=1))[0]
            if len(ys):
                out.append(((b["y"] + ys[0]) / scale * K, (b["y"] + ys[-1] + 1) / scale * K))
        return out

    soft = rows("bg") + rows("s")
    solid = [r for k, _, _ in variants for r in rows(k)]
    for _, _, lay in variants:
        for kind, size in (("name", lay["name_size"]), ("role", lay["role_size"])):
            solid += [((y - 0.95 * size) * K, (y + 0.25 * size) * K) for _, _, y in lay["paths"][kind]]
    y0 = min([t - TOP for t, _ in soft] + [t - FADE for t, _ in solid])
    y1 = max([b + BOTTOM for _, b in soft] + [b + FADE_BOTTOM for _, b in solid])
    return max(0, math.floor(y0)), min(round(H * K), math.ceil(y1))


# ---- the SVG -----------------------------------------------------------------------------------------------
def image(cls, delay, box, data):
    x, y, w, h = box
    st = f' style="animation-delay:{delay:.4f}s"' if delay else ""
    c = f' class="{cls}"' if cls else ""
    return (f'<image{c}{st} x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" '
            f'preserveAspectRatio="none" href="data:image/webp;base64,{b64(data)}"/>')


def flipbook(cls, frames, calm):
    """Per-frame switching: every frame is its own <image>; one step-end animation, delayed per frame, shows each
    in turn (negative delays, so all of them run from the start)."""
    dt = PERIOD / len(frames)
    return "".join(image(f"{cls} c" if i == calm else cls, i * dt - PERIOD if i else 0, f["box"], f["data"])
                   for i, f in enumerate(frames) if f)


def text_svg(th, lay):
    t = THEMES[th]
    parts = []
    for kind in ("name", "role"):
        ps = lay["paths"][kind]
        if not ps:
            continue
        fill = f'fill="{t[kind]}"' + (f' fill-opacity="{role_alpha(th):.3f}"' if kind == "role" else "")
        inner = "".join(f'<path transform="translate({fmt(x)} {fmt(y)})" d="{d}"/>' for d, x, y in ps)
        parts.append(f"<g {fill}>{inner}</g>")
    return f'<g transform="scale({K:.6f})">{"".join(parts)}</g>'


def svg(th, layers, variants):
    WD = round(W * K)
    y0, y1 = layers.rows
    HD = y1 - y0
    bg = THEMES[th]["bg"]
    enc = layers.enc
    nb, n = len(enc["bg"]), len(enc["s"])
    calm_b, calm_g = int(CALM * BG_FPS) % nb, int(CALM * FPS) % n
    two = len(variants) > 1
    css = [
        f".b,.g{{opacity:0;animation:{fmt(PERIOD)}s step-end infinite}}",
        # aurora frames are opaque and overlap a little, so one is always on screen; glass frames must not
        f".b{{animation-name:b}}@keyframes b{{0%{{opacity:1}}{125 / nb:.5f}%{{opacity:0}}}}",
        f".g{{animation-name:g}}@keyframes g{{0%{{opacity:1}}{100 / n:.5f}%{{opacity:0}}}}",
    ]
    if two:
        css.append(f".p{{visibility:hidden}}@media (max-width:{PHONE_MAX_W}px){{.d{{visibility:hidden}}.p{{visibility:visible}}}}")
    css.append("@media (prefers-reduced-motion:reduce){.b,.g{animation:none}.c{opacity:1}}")
    label = NP.esc(f"{NAME}." + (f" {ROLE}." if ROLE else "") + " A drop of liquid glass drifts over the name in an aurora of light.")
    group = lambda key, body: (f'<g class="{key}">{body}</g>' if two else f"<g>{body}</g>")
    fade = "".join(f'<linearGradient id="{i}" x1="0" x2="0" y1="{a}" y2="{1 - a}"><stop offset="0" stop-color="{bg}"/>'
                   f'<stop offset="1" stop-color="{bg}" stop-opacity="0"/></linearGradient>' for i, a in (("t", 0), ("u", 1)))
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WD}" height="{HD}" viewBox="0 {y0} {WD} {HD}" role="img" aria-label="{label}">',
           f"<title>{label}</title><style>{''.join(css)}</style><defs>{fade}</defs>",
           f'<rect y="{y0}" width="{WD}" height="{HD}" fill="{bg}"/>',
           flipbook("b", enc["bg"], calm_b)]
    # bottom to top: the aurora, the halo and the text (per layout), the drops' shadow, the glass (per layout)
    for key, _, lay in variants:
        halo = layers.halos[key]
        out.append(group(key, (image(None, None, halo["box"], halo["data"]) if halo else "") + text_svg(th, lay)))
    out.append(flipbook("g", enc["s"], calm_g))
    for key, _, _ in variants:
        out.append(group(key, flipbook("g", enc[key], calm_g)))
    out.append(f'<rect y="{y0}" width="{WD}" height="{FADE}" fill="url(#t)"/><rect y="{y1 - FADE_BOTTOM}" width="{WD}" height="{FADE_BOTTOM}" fill="url(#u)"/>')
    out.append("</svg>")
    return "\n".join(out)


def main():
    miss = missing(GEIST, NAME + ROLE)
    if miss:
        print(f"warning: Geist has no glyph for {''.join(miss)}")
    lays = layouts()
    variants = [("d", TILE_SCALE, lays["d"])] + ([("p", PHONE_SCALE, lays["p"])] if "p" in lays else [])
    render(variants)
    for th in THEMES:
        layers = Layers(th, variants)
        data = layers.fit()
        NP.write(th, data)
        parts = ", ".join(f"{p} {layers.size(p) / 1024:.0f} KB q{layers.q[p]}" for p in layers.enc)
        print(f"{th}: {len(data) / 1048576:.2f} MB ({parts})")
    d = lays["d"]
    print(f"{NAME}: name {d['lines']} line(s) at {d['name_size'] * K:.1f} px, role {d['role_lines']} line(s)"
          + (f", {lays['p']['role_lines']} on a phone" if "p" in lays else ""))
    links.main()  # the link buttons: links.py


if __name__ == "__main__":
    main()
