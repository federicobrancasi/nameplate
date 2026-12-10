#!/usr/bin/env python3
"""Chrome: a name in liquid chrome, Y2K style, inside a chrome ring, with sparkles and bubbles on a sky.

    node bin/nameplate.mjs build --name "Ada Lovelace" --role "Mathematician, writing the *first program*." --designs chrome

Steps (intermediates in $NAMEPLATE_CACHE; a step is skipped when its inputs haven't changed):
  1. render.mjs   the 6 s loop, 120 frames per theme, rendered with a WebGL chrome shader in headless Chrome
                  (hero.html + hero.js), plus the hero without its moving light, and the role's pill and caption
                  on their own layers (one for desktop, one with larger type for a phone)
  2. encode.py    the base once; each frame as its own small WebP (the light it adds, or the whole frame while
                  the reflections turn); all under a size budget (the libwebp in Pillow, webpenc.py)
  3. this file    one SVG per theme: the frames as a flipbook (one step-end CSS animation, a delay per frame, so
                  it keeps full speed in Safari) and the text layers on top, switched by the banner's width

The role becomes the original's Aqua pill and the caption under it: the pill holds the role up to its first
comma ("Mathematician"), the caption the rest of it ("writing the first program") and the "before" line.
"""
import base64
import hashlib
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import links
import nameplate as NP
from nptext import missing

CFG = NP.config()
NAME = " ".join(CFG["name"].split())
CACHE = NP.cache_dir()

W = 1700  # render px; the banner shows it 846 px wide
OUT_W = 846
FPS, FRAMES = 20, 120
LOOP = FRAMES / FPS
CALM = 72  # the frame shown with reduced motion: the star of light at the top of the ring
PHONE = 520  # px: at or below this width the banner uses the phone text layer
MAX_BYTES = 2_990_000  # per theme, under the 3 MB limit; the images get what the markup leaves (in base64)
THEMES = ("dark", "light")
PAGE = {"dark": "#0d1117", "light": "#ffffff"}
UNBOUNDED = NP.font("Unbounded", "Unbounded.ttf")
SOURCES = ("hero.html", "hero.js", "field.js", "gl.js", "common.js", "render.mjs")


def clean(text):
    """Plain text of a role/before line, without its full stop."""
    t = " ".join(NP.plain(text).split())
    return t[:-1].rstrip() if t.endswith(".") and not t.endswith("..") else t


def scene():
    """What the renderer draws: the name's lines, and the role split into the pill and the caption."""
    role = clean(CFG["role"])
    head, tail = role, ""
    i = role.find(", ")
    if i > 0 and len(role[i + 2:].split()) >= 2:
        head, tail = role[:i], role[i + 2:]
    name = NAME if not missing(UNBOUNDED, NAME.upper()) else NP.fold(NAME)
    lines = [ln.upper() for ln in NP.split_two(name)]
    return {"lines": lines, "head": head, "tail": tail, "before": clean(CFG["before"]),
            "frames": FRAMES, "fps": FPS, "themes": list(THEMES)}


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
    t = time.time()
    subprocess.run(cmd, check=True, cwd=HERE)
    return time.time() - t


def render(sc):
    with open(os.path.join(CACHE, "scene.json"), "w") as fh:
        json.dump(sc, fh)
    key = digest(sc, *(os.path.join(HERE, f) for f in SOURCES))
    step("render.key", key, lambda: print(f"rendered in {run(['node', 'render.mjs', CACHE]):.0f}s"))
    return key


def encode(rkey, label):
    def one(theme):
        budget = (MAX_BYTES - len(banner(theme, label, dry=True).encode())) * 3 // 4
        key = digest(rkey, *(os.path.join(HERE, f) for f in ("encode.py", "webpenc.py")), budget)
        step(f"enc-{theme}.key", key, lambda: run([sys.executable, "encode.py", CACHE, theme, str(budget)]))

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(one, THEMES))


# ---------------------------------------------------------------- the banner

def num(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def b64(path):
    with open(path, "rb") as fh:
        return base64.b64encode(fh.read()).decode("ascii")


def banner(theme, label, dry=False):
    """The flipbook: the base, then every frame of the loop as its own <image> (the held frames' light in one
    group blended with screen, the turning frames whole), and one CSS animation, offset per frame, shows each in
    turn. (One long animated WebP plays in slow motion in Safari; switching still frames keeps time in every
    engine.) A frame stays up a quarter frame longer than its slot, under the next one, so no gap ever shows."""
    enc = os.path.join(CACHE, f"enc-{theme}")
    lay = json.load(open(os.path.join(CACHE, "layout.json")))
    H = lay["H"]
    if dry:
        boxes = {"base": [0, 0, W, H], "fg-desk": [0, 0, W, H], "fg-phone": [0, 0, W, H]}
        turn = set(lay["turn"])
        kinds = ["turn" if i in turn else "light" for i in range(FRAMES)]
        boxes.update({f"f{i:04d}": [0, 0, W, H] for i in range(FRAMES)})
    else:
        meta = json.load(open(os.path.join(enc, "meta.json")))
        boxes, kinds = meta["boxes"], meta["kinds"]
    data = (lambda k: "") if dry else (lambda k: b64(os.path.join(enc, f"{k}.webp")))

    def img(k, cls="", style=""):
        x, y, w, h = boxes[k]
        c = f' class="{cls}"' if cls else ""
        return (f'<image{c}{style} x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="none" '
                f'href="data:image/webp;base64,{data(k)}"/>')

    dt = LOOP / FRAMES
    delay = lambda i: f' style="animation-delay:{(i * dt - LOOP if i else 0):.3f}s"'
    lights = "".join(img(f"f{i:04d}", "f c" if i == CALM else "f", delay(i))
                     for i in range(FRAMES) if kinds[i] == "light")
    turns = "".join(img(f"f{i:04d}", "f", delay(i)) for i in range(FRAMES) if kinds[i] == "turn")
    text = "".join(img(k, cls) for k, cls in (("fg-desk", "dt"), ("fg-phone", "ph")) if k in boxes)
    css = (f".f{{opacity:0;animation:v {LOOP:g}s step-end infinite}}"
           f"@keyframes v{{0%{{opacity:1}}{dt * 1.25 / LOOP * 100:.4f}%{{opacity:0}}}}"
           ".lt{mix-blend-mode:screen}"
           ".ph{visibility:hidden}"
           f"@media (max-width:{PHONE}px){{.dt{{visibility:hidden}}.ph{{visibility:visible}}}}"
           "@media (prefers-reduced-motion:reduce){.f{animation:none}.c{opacity:1}}")
    h_out = H * OUT_W / W
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{OUT_W}" height="{num(h_out)}" viewBox="0 0 {W} {H}" '
            f'role="img" aria-label="{label}"><title>{label}</title><style>{css}</style>'
            f'<rect width="{W}" height="{H}" fill="{PAGE[theme]}"/>{img("base")}'
            f'<g class="lt">{lights}</g>{turns}{text}</svg>\n')


def main():
    sys.stdout.reconfigure(line_buffering=True)
    t0 = time.time()
    sc = scene()
    rkey = render(sc)
    role = " ".join(NP.plain(CFG["role"]).split())
    before = " ".join(NP.plain(CFG["before"]).split())
    label = NP.esc(" ".join(x for x in (f"{NAME}, in liquid chrome inside a chrome ring.", role, before) if x))
    encode(rkey, label)
    lay = json.load(open(os.path.join(CACHE, "layout.json")))
    for theme in THEMES:
        svg = banner(theme, label)
        NP.write(theme, svg)
        print(f"{theme}: {OUT_W}x{lay['H'] * OUT_W / W:.0f}, {len(svg) / 1024:.0f} KB")
    links.main()  # the link buttons: links.py
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
