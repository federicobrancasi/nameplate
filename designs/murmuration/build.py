#!/usr/bin/env python3
"""Murmuration: a name on the horizon at dusk, and fourteen thousand starlings wheeling in the sky above it.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs murmuration

Steps (intermediates in $NAMEPLATE_CACHE; each step is skipped when its inputs haven't changed):
  1. simulate.mjs  a 3D flocking simulation of 14,000 starlings, cut into a seamless 10 s loop (the same for every name)
  2. render.mjs    250 frames per theme, drawn on a 2D canvas in headless Chrome (sky.mjs); the birds give way
                   around the letters of the name
  3. encode.py     the sky once, and every frame as its own small WebP of just the birds (the libwebp in Pillow)
  4. this file     one SVG per theme: the sky, the frames as a flipbook over it (one step-end CSS animation, a delay
                   per frame, so it keeps full speed in Safari), the name as vector paths on top, the role under it
"""
import base64
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nameplate as NP
from typeset import face, line, num, shape
import links

CFG = NP.config()
NAME = " ".join(CFG["name"].split())
ROLE = " ".join(NP.plain(CFG["role"]).split())
CACHE = NP.cache_dir()

W = 846  # the README column on desktop
INSET = 1
FONT = NP.font("Manrope", "Manrope[wght].ttf")
NAME_TRACK = -0.022
NAME_WORD = 0.85
MAX_SIZE = 152.0  # short names stop growing here (Ada Lovelace still fits edge to edge)
TWO_LINES = 56.0  # below this size a long name breaks onto two lines

THEMES = {
    # 'phone': the name's weight when the banner is shown 520 px wide or less (a light weight thins out when small).
    "light": {"fg": "#1f2328", "bg": "#ffffff", "name": 340, "phone": 430, "text": 450},
    "dark": {"fg": "#f0f6fc", "bg": "#0d1117", "name": 300, "phone": 380, "text": 400},
}
REF = "light"
PHONE = 520  # px: at or below this width the banner uses its phone type

# The hero: sky above, the name standing on its lower edge like a horizon.
HERO_H = 440
NAME_BASE = 419
# The banner starts this far down the hero, where the sky's soft top edge begins to show (above it the sky is
# within a few levels of the page), so the banner has no empty band above the sky.
TOP = 20
# The role line, as the README showed it under the hero: 16 px, 22 px paragraph gap, 24 px lines. The banner
# ends just under it, so the link buttons follow closely.
SIZE, LEAD, GAP, BASE = 16, 24, 22, 17
# On a phone the banner is shown at ~0.42x, so the role is set larger there, in the same height: the scene moves
# up (its top is soft), and when that is not enough the role steps down in size, to no less than P_MIN.
P_SIZE, P_LEAD, P_GAP = 36, 49, 72
P_MIN = 28
P_LIFT_MAX = 64  # on a phone the scene may move up by this much to make room for the role
HANG = {"A": 0.03, "V": 0.03, "W": 0.025, "Y": 0.025, "T": 0.02, "v": 0.02, "w": 0.02, "y": 0.02}

MAX_BYTES = 2_700_000  # per theme, well under the 3 MB limit; the frames get what the name and role leave (in base64)


# ---------------------------------------------------------------- the name

def set_words(f, words, size, x=0.0, y=0.0):
    """Words on one line with display tracking and a narrower word space."""
    glyphs, ink, pen = [], None, x
    space = line(f, " ", size)["advance"] * NAME_WORD + NAME_TRACK * size
    for wd in words:
        l = line(f, wd, size, x=pen, y=y, track=NAME_TRACK)
        glyphs += l["glyphs"]
        b = l["ink"]
        if b:
            ink = b if ink is None else (min(ink[0], b[0]), min(ink[1], b[1]), max(ink[2], b[2]), max(ink[3], b[3]))
        pen += l["advance"] + space
    return glyphs, ink


def name_lines():
    """One line, edge to edge; a very long name on two lines."""
    f = face(FONT, wght=THEMES["dark"]["name"])
    _, ink = set_words(f, NAME.split(), 100)
    if 100 * (W - 2 * INSET) / (ink[2] - ink[0]) < TWO_LINES and len(NAME.split()) > 1:
        return NP.split_two(NAME)
    return [NAME]


def name_glyphs(wght):
    """The name in Manrope at this weight: its ink runs from x = INSET to x = W - INSET (short names stop at
    MAX_SIZE and start at INSET), last baseline on NAME_BASE."""
    f = face(FONT, wght=wght)
    rows = name_lines()
    size = MAX_SIZE
    for r in rows:
        _, ink = set_words(f, r.split(), 100)
        size = min(size, 100 * (W - 2 * INSET) / (ink[2] - ink[0]))
    glyphs, box = [], None
    for i, r in enumerate(rows):
        y = NAME_BASE - (len(rows) - 1 - i) * size * 1.02
        _, ink = set_words(f, r.split(), size)
        g, b = set_words(f, r.split(), size, x=INSET - ink[0], y=y)
        glyphs += g
        box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
    return [g for g in glyphs if g["d"]], size, box


def name_paths(glyphs, cls, centre):
    """Each letter drifts in a few pixels outwards once on load, as in "The Name"."""
    paths, keys = [], []
    for n, g in enumerate(glyphs):
        b = g["bounds"]
        paths.append(f'<path class="g {cls}{n}" d="{g["d"]}"/>')
        off = (centre - (b[0] + b[2]) / 2) * 0.03
        keys.append(f".{cls}{n}{{animation-name:{cls}{n},fade}}@keyframes {cls}{n}{{from{{transform:translateX({num(off)}px)}}}}")
    return "".join(paths), "".join(keys)


# ---------------------------------------------------------------- the role

def wrap(f, text, size, width):
    """Greedy word wrap, then balanced: the narrowest measure that needs no more lines (no lonely last word)."""
    def greedy(w):
        out, cur = [], ""
        for word in text.split():
            trial = (cur + " " + word).strip()
            if cur and shape(f, trial, size)[1] > w:
                out.append(cur)
                cur = word
            else:
                cur = trial
        return out + ([cur] if cur else [])

    rows = greedy(width)
    if len(rows) > 1:
        lo, hi = width * 0.4, width
        for _ in range(12):
            mid = (lo + hi) / 2
            lo, hi = (lo, mid) if len(greedy(mid)) <= len(rows) else (mid, hi)
        rows = greedy(hi)
    return rows


def text_line(theme, text, size, y):
    """One line of the role in the theme's text weight, ink starting at x = INSET. The dark theme's lighter
    weight is tracked so it runs exactly as long as the light one."""
    f = face(FONT, wght=THEMES[theme]["text"])
    ref = line(face(FONT, wght=THEMES[REF]["text"]), text, size)
    probe = line(f, text, size)
    track = 0.0
    if theme != REF and len(probe["glyphs"]) > 1:
        track = (ref["advance"] - probe["advance"]) / (len(probe["glyphs"]) - 1) / size
        probe = line(f, text, size, track=track)
    lsb = probe["ink"][0] + HANG.get(text[0], 0) * size
    return line(f, text, size, x=INSET - lsb, y=y, track=track)["d"]


def role_block(theme, size, lead, first):
    """The role's lines from baseline `first` down. Returns (path data, bottom: just under the last line's
    descenders)."""
    if not ROLE:
        return "", 0
    f = face(FONT, wght=THEMES[REF]["text"])
    rows = wrap(f, ROLE, size, W - 2 * INSET - 2)
    d = "".join(text_line(theme, r, size, first + i * lead) for i, r in enumerate(rows))
    return d, first + (len(rows) - 1) * lead + size * 0.36


def phone_role(size):
    """The phone's role at this size: (size, lead, first baseline), its spacing scaled with it."""
    k = size / P_SIZE
    return size, P_LEAD * k, NAME_BASE + P_GAP * k


def layout():
    """The banner's height is the desktop's: down to just under its role. On a phone the scene moves up (its top
    edge is soft) and, if need be, the role steps down in size, so the larger role fits in the same height."""
    _, d_bottom = role_block(REF, SIZE, LEAD, HERO_H + GAP + BASE)
    total = math.ceil(max(HERO_H + 1, d_bottom))
    for size in range(P_SIZE, P_MIN - 1, -1):
        _, p_bottom = role_block(REF, *phone_role(size))
        lift = max(0, min(P_LIFT_MAX, math.ceil(p_bottom - total)))
        if p_bottom - lift <= total:
            break
    total = max(total, math.ceil(p_bottom - lift))  # a very long role on a phone: the banner grows
    return {"total": total, "lift": lift, "p_size": size}


# ---------------------------------------------------------------- steps

def digest(*parts):
    h = hashlib.sha256()
    for p in parts:
        if isinstance(p, str) and os.path.isfile(p):
            with open(p, "rb") as fh:
                h.update(fh.read())
        else:
            h.update(json.dumps(p, sort_keys=True).encode())
    return h.hexdigest()[:16]


def step(key_file, key, fn):
    path = os.path.join(CACHE, key_file)
    if os.path.exists(path) and open(path).read() == key:
        return False
    fn()
    with open(path, "w") as fh:
        fh.write(key)
    return True


def write_name_json():
    """The name's outlines in hero coordinates, for the renderer: the birds give way around the letters."""
    out = {"W": W, "H": HERO_H, "baseline": NAME_BASE, "themes": {}}
    for theme, t in THEMES.items():
        glyphs, size, ink = name_glyphs(max(t["name"], t["phone"]))
        out["themes"][theme] = {"size": size, "ink": ink, "d": [g["d"] for g in glyphs]}
    path = os.path.join(CACHE, "name.json")
    with open(path, "w") as fh:
        json.dump(out, fh)
    return path


def run(cmd, **env):
    t = time.time()
    subprocess.run(cmd, check=True, cwd=HERE, env={**os.environ, "PYTHON": sys.executable, **env})
    return time.time() - t


def simulate():
    key = digest(*(os.path.join(HERE, f) for f in ("simulate.mjs", "boids.mjs", "match.py", "sky.mjs")))
    step("flock.key", key, lambda: run(["node", "simulate.mjs", CACHE]))
    return key


def render_and_encode(sim_key, name_json, lay):
    def one(theme):
        rkey = digest(sim_key, name_json, *(os.path.join(HERE, f) for f in ("sky.mjs", "sky.html", "render.mjs")), theme)
        step(f"frames-{theme}.key", rkey, lambda: run(["node", "render.mjs", CACHE, theme]))
        budget = (MAX_BYTES - len(banner(theme, lay, dry=True).encode())) * 3 // 4
        ekey = digest(rkey, *(os.path.join(HERE, f) for f in ("encode.py", "webpenc.py")), budget)
        step(f"enc-{theme}.key", ekey, lambda: run([sys.executable, "encode.py", CACHE, theme, str(budget)]))

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(one, THEMES))


# ---------------------------------------------------------------- the banner

def b64(path):
    with open(path, "rb") as fh:
        return base64.b64encode(fh.read()).decode("ascii")


def flipbook(theme, dry=False):
    """The sky as one image, and every frame of the loop as its own small <image> over it; one CSS animation,
    offset per frame, shows each in turn. (One long animated WebP plays in slow motion in Safari; switching still
    frames keeps time in every engine.)

    A frame holds only the birds: the sky divided out, so it is white where there are no birds, and the group of
    frames is multiplied onto the sky. Frames are opaque over the box they cover, so a frame may stay up a quarter
    frame longer than its slot, under the next one: no gap can ever show between two frames."""
    enc = os.path.join(CACHE, f"enc-{theme}")
    meta = ({"frames": 250, "period": 10.0, "scale": 1.25, "box": [0, 0, 1058, 550], "sky": [0, 0, 1058, 550]}
            if dry else json.load(open(os.path.join(enc, "meta.json"))))
    data = (lambda f: "") if dry else (lambda f: b64(os.path.join(enc, f)))
    n, loop, s = meta["frames"], meta["period"], meta["scale"]

    def geo(box):
        x, y, w, h = (v / s for v in box)
        return f'x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" preserveAspectRatio="none"'

    dt = loop / n
    sky = f'<image {geo(meta["sky"])} href="data:image/webp;base64,{data("sky.webp")}"/>'
    imgs = "".join(
        f'<image class="f" style="animation-delay:{(k * dt - loop if k else 0):.4f}s" {geo(meta["box"])} '
        f'href="data:image/webp;base64,{data(f"f{k:04d}.webp")}"/>' for k in range(n))
    imgs += f'<image class="st" {geo(meta["box"])} href="data:image/webp;base64,{data("still.webp")}"/>'
    css = (f".f{{opacity:0;animation:v {loop:g}s step-end infinite}}"
           f"@keyframes v{{0%{{opacity:1}}{dt * 1.25 / loop * 100:.4f}%{{opacity:0}}}}"
           ".birds{mix-blend-mode:multiply}")
    return sky + f'<g class="birds">{imgs}</g>', css


def banner(theme, lay, dry=False):
    t = THEMES[theme]
    imgs, css = flipbook(theme, dry)
    dglyphs, _, dink = name_glyphs(t["name"])
    pglyphs, _, pink = name_glyphs(t["phone"])
    dpaths, dkeys = name_paths(dglyphs, "d", (dink[0] + dink[2]) / 2)
    ppaths, pkeys = name_paths(pglyphs, "p", (pink[0] + pink[2]) / 2)
    drole, _ = role_block(theme, SIZE, LEAD, HERO_H + GAP + BASE)
    prole, _ = role_block(theme, *phone_role(lay["p_size"]))
    total, lift = lay["total"], lay["lift"]
    bg = t["bg"]
    # On a phone the scene moves up by `lift`; a fade in the page colour keeps its new top edge soft.
    fade = ""
    if lift:
        fade = (f'<linearGradient id="tf" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="{bg}"/>'
                f'<stop offset="1" stop-color="{bg}" stop-opacity="0"/></linearGradient>')
    style = (
        css
        + f".g,.r{{fill:{t['fg']}}}"
        ".g{animation-duration:2.6s,1.1s;animation-timing-function:cubic-bezier(.22,.61,.36,1),ease-out;"
        "animation-fill-mode:both}"
        "@keyframes fade{from{opacity:0}}"
        + dkeys + pkeys
        + ".st,.ph,.tf{visibility:hidden}"
        f"@media (max-width:{PHONE}px){{.dt{{visibility:hidden}}.ph,.tf{{visibility:visible}}"
        + (f".sc{{transform:translateY(-{lift}px)}}" if lift else "") + "}"
        "@media (prefers-reduced-motion:reduce){.g{animation:none}.f{animation:none;visibility:hidden}.st{visibility:visible}}"
    )
    label = NP.esc(NAME + (f". {ROLE}" if ROLE else ""))
    body = (
        f"<title>{label}</title>"
        + (f"<defs>{fade}</defs>" if fade else "")
        + f'<rect y="{TOP}" width="{W}" height="{total - TOP}" fill="{bg}"/>'
        + f'<g class="sc">{imgs}'
        + (f'<rect class="tf" x="0" y="{TOP + lift}" width="{W}" height="36" fill="url(#tf)"/>' if lift else "")
        + f'<g class="dt">{dpaths}</g><g class="ph">{ppaths}</g>'
        + (f'<path class="r dt" d="{drole}"/><path class="r ph" d="{prole}"/>' if ROLE else "")
        + "</g>"
    )
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{total - TOP}" '
            f'viewBox="0 {TOP} {W} {total - TOP}" role="img" aria-label="{label}"><style>{style}</style>{body}</svg>\n')


def main():
    t0 = time.time()
    lay = layout()
    name_json = write_name_json()
    sim_key = simulate()
    render_and_encode(sim_key, name_json, lay)
    for theme in THEMES:
        svg = banner(theme, lay)
        NP.write(theme, svg)
        print(f"{theme}: {W}x{lay['total'] - TOP} (phone lift {lay['lift']}, role {lay['p_size']}), {len(svg) / 1024:.0f} KB")
    links.write_all(CFG["links"], lambda w: face(FONT, wght=w))
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
