#!/usr/bin/env python3
"""Event Horizon: a name, edge to edge, under a black hole whose disk never stops turning.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs event-horizon

Steps (intermediates in $NAMEPLATE_CACHE; each step is skipped when its inputs haven't changed):
  1. blackhole.py  the black hole, 200 frames of a seamless 8 s loop per theme, ray traced on the CPU with numpy (the
                   same for every name)
  2. encode.py     every frame as its own small WebP, under a size budget (the libwebp in Pillow, webpenc.py)
  3. this file     one SVG per theme: the frames as a flipbook (one step-end CSS animation, a delay per frame, so it
                   keeps full speed in Safari), faint vector stars, the name as vector paths on top, the role under it

The banner is fluid, as the original: width 100% and a fixed height. At full width the hole hangs above and to the
right of the name; narrower, it shrinks in steps; at phone width it moves to the middle and the name breaks onto two
lines. In the light theme the scene is a dark plate with round corners, like a still from a film on white paper.
"""
import base64
import hashlib
import json
import os
import random
import subprocess
import sys
import time

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nameplate as NP
from typeset import face, line, num, shape
import links

CFG = NP.config()
NAME = " ".join(CFG["name"].split())
ROLE = " ".join(NP.plain(CFG["role"]).split())
CACHE = NP.cache_dir()

W = 846          # the README column on desktop
HERO_H = 420     # the hero is this tall at every width
PHONE = 440      # at or below this width the hero re-flows: black hole centred, name on two lines
PW = 320         # the phone layout's design width (it scales with the real width, up to PHONE_MAX)
PHONE_MAX = 1.15
INSET = 1
FONT = NP.font("Manrope", "Manrope[wght].ttf")
NAME_TRACK = -0.022
NAME_WORD = 0.85
MAX_SIZE = 128   # short names stop growing here, so the name never climbs into the disk ("Federico Brancasi": 121)
MIN_SIZE = 52    # below this a long name breaks onto two lines on desktop too
PHONE_MAX_SIZE = 100  # the same on a phone ("Federico" over "Brancasi": 93)

# The rendered scene: 846 x 420 CSS px (drawn at 1.5x), black hole centre at BH in that frame.
SCENE_W, SCENE_H = 846, 420
BH = (575, 185)
BH_SHIFT = BH[0] - W / 2  # on desktop the hole sits this far right of the middle
PHONE_BH_SCALE = 0.8
PHONE_BH_Y = 120
PHONE_BH_GLOW = 320  # the scene row where the disk's glow has faded out (on a phone the name starts about there)
PHONE_BH_MIN = 0.7   # on a phone the hole may shrink this far (as at 540 px) to make room for a two-line role
SQUEEZE = 10         # ... and the role may come this much closer to the name
MID_STEPS = [(780, 0.9), (660, 0.8), (540, 0.7)]  # between phone and full width the hole shrinks a little with the name
SHADOW_R = 110   # no stars within this radius of the hole (its shadow and photon ring)
STARS = 230      # candidates; the ones the disk's light would cover are dropped
FEATHER = (70, 26)  # the scene's edges fade out over this many px (baked into the frames by encode.py)

THEMES = {
    # dark: no box. Space is GitHub's own #0d1117, so the black hole floats on the page.
    "dark": {"fg": "#f0f6fc", "name_fg": "#f0f6fc", "page": "#0d1117", "name": 300, "text": 400,
             "card": None, "pad": INSET, "pad_phone": INSET, "bottom": 21},
    # light: the same scene as a deliberate dark plate on white, like a still from a film.
    "light": {"fg": "#1f2328", "name_fg": "#f3efe6", "page": "#ffffff", "name": 300, "text": 450,
              "card": "#06070a", "pad": 34, "pad_phone": 20, "bottom": 32, "radius": 14},
}
REF = "light"

# The role, as the README showed it under the hero: 16 px, 22 px paragraph gap, 24 px lines.
SIZE, LEAD, GAP, BASE = 16, 24, 22, 17
HANG = {"A": 0.03, "V": 0.03, "W": 0.025, "Y": 0.025, "T": 0.02, "v": 0.02, "w": 0.02, "y": 0.02}

FRAMES, FPS = 200, 25
MAX_BYTES = 2_700_000  # per theme, well under the 3 MB limit; the frames get what the rest leaves (in base64)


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


def fit(f, words, width):
    _, ink = set_words(f, words, 100)
    return 100 * width / (ink[2] - ink[0])


def set_lines(theme, rows, width, cap, pad, base):
    """Rows of the name, all at one size: the widest fills `width` (up to `cap`); ink starts at x = pad and the last
    baseline is on `base`."""
    f = face(FONT, wght=THEMES[theme]["name"])
    size = min([cap] + [fit(f, r.split(), width) for r in rows])
    lead = size * 0.98
    glyphs, top = [], None
    for i, r in enumerate(rows):
        y = base - (len(rows) - 1 - i) * lead
        _, ink = set_words(f, r.split(), size)
        g, b = set_words(f, r.split(), size, x=pad - ink[0], y=y)
        glyphs += g
        top = b[1] if top is None else min(top, b[1])
    return [g for g in glyphs if g["d"]], size, top


def desktop_name(theme):
    """One line, edge to edge of the hero's inner width, baseline near the bottom; a very long name on two lines."""
    t = THEMES[theme]
    f = face(FONT, wght=t["name"])
    width = W - 2 * t["pad"]
    rows = [NAME]
    if fit(f, NAME.split(), width) < MIN_SIZE and len(NAME.split()) > 1:
        rows = NP.split_two(NAME)
    return set_lines(theme, rows, width, MAX_SIZE, t["pad"], HERO_H - t["bottom"])


def phone_name(theme):
    """Two lines (or one, for a one-word name), as wide as the phone's inner width."""
    t = THEMES[theme]
    pad = t["pad_phone"]
    return set_lines(theme, NP.split_two(NAME), PW - 2 * pad, PHONE_MAX_SIZE, pad, HERO_H - t["bottom"])


def name_paths(glyphs, cls_prefix, centre):
    """Each letter drifts in a few pixels outwards once on load, as in "The Name"."""
    paths, keys = [], []
    for n, g in enumerate(glyphs):
        cls = f"{cls_prefix}{n}"
        paths.append(f'<path class="g {cls}" d="{g["d"]}"/>')
        b = g["bounds"]
        off = (centre - (b[0] + b[2]) / 2) * 0.03
        keys.append(f".{cls}{{animation-name:{cls},fade}}@keyframes {cls}{{from{{transform:translateX({num(off)}px)}}}}")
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


def text_line(theme, text, y):
    """One line of the role in the theme's text weight, ink starting at x = INSET. The dark theme's lighter weight is
    tracked so it runs exactly as long as the light one."""
    f = face(FONT, wght=THEMES[theme]["text"])
    ref = line(face(FONT, wght=THEMES[REF]["text"]), text, SIZE)
    probe = line(f, text, SIZE)
    track = 0.0
    if theme != REF and len(probe["glyphs"]) > 1:
        track = (ref["advance"] - probe["advance"]) / (len(probe["glyphs"]) - 1) / SIZE
        probe = line(f, text, SIZE, track=track)
    lsb = probe["ink"][0] + HANG.get(text[0], 0) * SIZE
    return line(f, text, SIZE, x=INSET - lsb, y=y, track=track)["d"]


def role_block(theme, width):
    """The role wrapped to `width`, first baseline at BASE. Returns (path data, height)."""
    if not ROLE:
        return "", 0
    rows = wrap(face(FONT, wght=THEMES[REF]["text"]), ROLE, SIZE, width - 2 * INSET - 2)
    d = "".join(text_line(theme, r, BASE + i * LEAD) for i, r in enumerate(rows))
    return d, BASE + (len(rows) - 1) * LEAD + round(SIZE * 0.45)


def phone_room(theme):
    """(where the disk's glow ends on a phone, free px between it and the phone name at its largest)."""
    top = BH[1] - PHONE_BH_Y / PHONE_BH_SCALE  # the scene row at the banner's top edge on a phone
    glow = (PHONE_BH_GLOW - top) * PHONE_BH_SCALE
    _, _, ntop = phone_name(theme)
    return glow, HERO_H - (HERO_H - ntop) * PHONE_MAX - glow


def phone_hole(theme, lift):
    """The hole's scale and vertical offset on a phone. When the name moves up by `lift` px, the hole shrinks
    about the banner's top edge just enough that its glow still ends where the name begins."""
    glow, room = phone_room(theme)
    k = max(PHONE_BH_MIN, PHONE_BH_SCALE * (glow - max(0.0, lift - max(0.0, room))) / glow)
    return k, -(BH[1] - PHONE_BH_Y / PHONE_BH_SCALE) * k


def layout():
    """The role sits under the hero at 16 px: at full width (it scales down with the width, as the name does), and
    on a phone wrapped to the phone's width (it scales up with the width, up to PHONE_MAX). The banner's height is
    fixed and ends under the desktop role, so when the phone's role is taller it moves up: closer to the name (by
    up to SQUEEZE), then the name moves up with it (`lift`) while the hole above shrinks a little."""
    _, hd = role_block(REF, W)
    _, hp = role_block(REF, PW)
    if not ROLE:
        return {"hd": 0, "hp": 0, "lift": 0, "rlift": 0, "total": HERO_H}
    need = max(0.0, hp * PHONE_MAX - hd)
    squeeze = min(SQUEEZE, need)
    glow = phone_room(REF)[0]
    most = min(max(0.0, phone_room(t)[1]) for t in THEMES) + glow - PHONE_BH_MIN / PHONE_BH_SCALE * glow
    lift = round(min(need - squeeze, most), 1)
    rlift = round(squeeze + lift, 1)
    return {"hd": hd, "hp": hp, "lift": lift, "rlift": rlift, "total": HERO_H + round(GAP + max(hd, hp * PHONE_MAX - rlift))}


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


def run(cmd):
    subprocess.run(cmd, check=True, cwd=HERE)


def render_and_encode(lay):
    rkey = digest(*(os.path.join(HERE, f) for f in ("blackhole.py", "scene.json")), FRAMES)
    step("frames.key", rkey, lambda: run([sys.executable, "blackhole.py", CACHE, str(FRAMES)]))
    for theme in THEMES:
        budget = (MAX_BYTES - len(banner(theme, lay, dry=True).encode())) * 3 // 4
        ekey = digest(rkey, *(os.path.join(HERE, f) for f in ("encode.py", "webpenc.py")), budget)
        step(f"enc-{theme}.key", ekey, lambda: run([sys.executable, "encode.py", CACHE, theme, str(budget), str(FPS)]))


# ---------------------------------------------------------------- the hero

def b64(path):
    with open(path, "rb") as fh:
        return base64.b64encode(fh.read()).decode("ascii")


def flipbook(theme, dry=False):
    """Every frame of the loop as its own small <image>; one CSS animation, offset per frame, shows each in turn.
    (One long animated WebP plays in slow motion in Safari; switching still frames keeps time in every engine.)
    The frames are opaque over the whole box they cover, so a frame may stay up a quarter frame longer than its
    slot, under the next one: no gap can ever show between two frames. Placed so the hole's centre is at x = 0."""
    enc = os.path.join(CACHE, f"enc-{theme}")
    meta = ({"frames": FRAMES, "period": FRAMES / FPS, "scale": 1.5, "box": [0, 0, 1269, 630]} if dry
            else json.load(open(os.path.join(enc, "meta.json"))))
    data = (lambda f: "") if dry else (lambda f: b64(os.path.join(enc, f)))
    n, loop, s = meta["frames"], meta["period"], meta["scale"]
    x, y, w, h = (v / s for v in meta["box"])
    dt = loop / n
    geo = f'x="{num(x - BH[0])}" y="{num(y)}" width="{num(w)}" height="{num(h)}"'
    imgs = "".join(
        f'<image class="f" style="animation-delay:{(k * dt - loop if k else 0):.4f}s" {geo} '
        f'href="data:image/webp;base64,{data(f"f{k:04d}.webp")}"/>' for k in range(n))
    imgs += f'<image class="st" {geo} href="data:image/webp;base64,{data("still.webp")}"/>'
    css = (f".f{{opacity:0;animation:v {loop:g}s step-end infinite}}"
           f"@keyframes v{{0%{{opacity:1}}{dt * 1.25 / loop * 100:.4f}%{{opacity:0}}}}")
    return imgs, css


def star_field(theme):
    """Faint stars as vector dots (crisp at any zoom, and they cost the animation nothing). Positions are in scene
    coordinates, shifted so the hole is at x = 0. Stars the disk or its glow would cover are dropped, using the first
    frame to see where its light is; the ones near the scene's edges fade with it."""
    still = Image.open(os.path.join(CACHE, f"frames-{theme}", "f0000.png")).convert("L")
    k = still.width / SCENE_W
    floor = still.getpixel((2, 2))
    rng = random.Random(11)
    dots = []
    for _ in range(STARS):
        x, y = rng.uniform(4, SCENE_W - 4), rng.uniform(4, SCENE_H - 4)
        b = rng.random() ** 3
        if (x - BH[0]) ** 2 + (y - BH[1]) ** 2 < SHADOW_R ** 2:
            continue
        lum = max(still.getpixel((min(still.width - 1, int((x + dx) * k)), min(still.height - 1, int((y + dy) * k))))
                  for dx in (-6, 0, 6) for dy in (-6, 0, 6))
        if lum > floor + 5:
            continue
        if y > 300 and rng.random() < 0.6:  # fewer behind the name
            continue
        warm = rng.random()
        colour = "#ffe9d2" if warm > 0.7 else "#dfe8ff" if warm < 0.3 else "#f4f4f6"
        fade = min(1, x / FEATHER[0], (SCENE_W - x) / FEATHER[0]) * min(1, y / FEATHER[1], (SCENE_H - y) / FEATHER[1])
        dots.append(f'<circle cx="{num(x - BH[0])}" cy="{num(y)}" r="{num(0.35 + 0.8 * b)}" fill="{colour}" '
                    f'opacity="{num((0.22 + 0.7 * b) * fade)}"/>')
    return "".join(dots)


def banner(theme, lay, dry=False):
    t = THEMES[theme]
    total = lay["total"]
    dglyphs, _, _ = desktop_name(theme)
    pglyphs, _, _ = phone_name(theme)
    dpaths, dkeys = name_paths(dglyphs, "d", W / 2)
    ppaths, pkeys = name_paths(pglyphs, "p", PW / 2)
    imgs, fcss = flipbook(theme, dry)

    defs = ""
    scene = f'<svg x="50%" overflow="visible"><g class="bh">{imgs}{star_field(theme)}</g></svg>'
    if t["card"]:
        # The plate's round corners: the page colour over the corners, rather than a clip path around the animation
        # (Safari redraws a clipped group on every frame). The frames' own edges are the plate's colour.
        # On a phone whose name moves up, the plate ends higher too (a second plate, shown only there).
        r = t["radius"]
        plates = [("", HERO_H)] if not lay["lift"] else [("d", HERO_H), ("m", HERO_H - lay["lift"])]
        rects, corners = "", ""
        for cls, h in plates:
            c = f' class="{cls}"' if cls else ""
            rects += f'<rect{c} width="100%" height="{num(h)}" rx="{r}" fill="{t["card"]}"/>'
            corners += (f'<g{c} fill="{t["page"]}"><path d="M0 0H{r}A{r} {r} 0 0 0 0 {r}ZM0 {num(h)}H{r}A{r} {r} 0 0 1 0 {num(h - r)}Z"/>'
                        f'<svg x="100%" overflow="visible"><path d="M0 0H-{r}A{r} {r} 0 0 1 0 {r}ZM0 {num(h)}H-{r}A{r} {r} 0 0 0 0 {num(h - r)}Z"/>'
                        '</svg></g>')
        scene = f'{rects}{scene}{corners}'
    else:
        # Without a card, an image narrower than the scene would cut the disk's glow into a hard-edged box, so below
        # the full width its own left and right edges fade into the page too.
        defs += (f'<linearGradient id="ex"><stop offset="0" stop-color="{t["page"]}"/>'
                 f'<stop offset=".08" stop-color="{t["page"]}" stop-opacity="0"/>'
                 f'<stop offset=".92" stop-color="{t["page"]}" stop-opacity="0"/>'
                 f'<stop offset="1" stop-color="{t["page"]}"/></linearGradient>')
        scene += f'<rect class="ex" width="100%" height="{HERO_H}" fill="url(#ex)"/>'

    phone_k, phone_dy = phone_hole(theme, lay["lift"])
    style = (
        fcss
        + f".g{{fill:{t['name_fg']};animation-duration:2.6s,1.1s;animation-timing-function:cubic-bezier(.22,.61,.36,1),"
        "ease-out;animation-fill-mode:both}"
        "@keyframes fade{from{opacity:0}}"
        + dkeys + pkeys
        + f".r{{fill:{t['fg']}}}"
        + f".bh{{transform:translate({num(BH_SHIFT)}px,0)}}.m,.ex,.st{{visibility:hidden}}"
        + f"@media (max-width:{W - 1}px){{.ex{{visibility:visible}}}}"
        + "".join(f"@media (max-width:{bp}px){{.bh{{transform:translate({num(BH_SHIFT * k)}px,{num(BH[1] * (1 - k))}px) "
                  f"scale({k})}}}}" for bp, k in MID_STEPS)
        + f"@media (max-width:{PHONE}px){{.d{{visibility:hidden}}.m{{visibility:visible}}"
        f".bh{{transform:translate(0,{num(phone_dy)}px) scale({num(phone_k)})}}}}"
        "@media (prefers-reduced-motion:reduce){.g{animation:none}.f{animation:none;visibility:hidden}.st{visibility:visible}}"
    )
    # The name scales with the width: a nested viewport whose viewBox is the design size, pinned bottom-left.
    dname = (f'<svg class="d" width="100%" height="{HERO_H}" viewBox="0 0 {W} {HERO_H}" '
             f'preserveAspectRatio="xMinYMax meet">{dpaths}</svg>')
    ph = HERO_H - lay["lift"]  # the phone name ends `lift` px higher
    vh = ph / PHONE_MAX  # the phone name grows with the width up to PHONE_MAX, then stops (it would reach the hole)
    pname = (f'<svg class="m" width="100%" height="{num(ph)}" viewBox="0 {num(HERO_H - vh)} {PW} {num(vh)}" '
             f'preserveAspectRatio="xMinYMax meet">{ppaths}</svg>')
    role = ""
    if ROLE:
        y = HERO_H + GAP
        rh = total - y
        py = y - lay["rlift"]  # on a phone the role starts higher (see layout)
        prh = total - py
        drole, hd = role_block(theme, W)
        prole, hp = role_block(theme, PW)
        role = (f'<svg class="d" y="{y}" width="100%" height="{rh}" viewBox="0 0 {W} {rh}" '
                f'preserveAspectRatio="xMinYMin meet"><path class="r" d="{drole}"/></svg>'
                f'<svg class="m" y="{num(py)}" width="100%" height="{num(prh)}" viewBox="0 0 {PW} {num(prh / PHONE_MAX)}" '
                f'preserveAspectRatio="xMinYMin meet"><path class="r" d="{prole}"/></svg>')
    label = NP.esc(NAME + (f". {ROLE}" if ROLE else ""))
    body = f"<title>{label}</title><defs>{defs}</defs>{scene}{dname}{pname}{role}"
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" height="{total}" role="img" '
            f'aria-label="{label}"><style>{style}</style>{body}</svg>\n')


def main():
    t0 = time.time()
    lay = layout()
    render_and_encode(lay)
    for theme in THEMES:
        svg = banner(theme, lay)
        NP.write(theme, svg)
        _, dsize, _ = desktop_name(theme)
        _, psize, _ = phone_name(theme)
        print(f"{theme}: 100% x {lay['total']}, name {dsize:.0f} px (phone {psize:.0f}), {len(svg) / 1024:.0f} KB")
    links.write_all(CFG["links"], lambda w: face(FONT, wght=w))
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
