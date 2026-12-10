"""Encode the rendered loop for the banner's flipbook, under a size budget.

  python3 encode.py <cache> <theme> <budget in bytes, for every image together>

Reads <cache>/layout.json and <cache>/frames-<theme>/ (base.png, f*.png, fg-desk.png, fg-phone.png); writes
<cache>/enc-<theme>/: base.webp, fNNNN.webp, fg-desk.webp, fg-phone.webp and meta.json.

The hero is the base (the hero without the light that moves) with one image per frame over it:
  - while the chrome holds still, a frame differs from the base only by light added to it (sparkles, the star
    running round the ring). That light is stored on black as L = (frame - base) / (1 - base), which the banner
    lays over the base with mix-blend-mode: screen; screen gives base + L (1 - base) = the frame, exactly.
    Mostly black, these cost a few KB each.
  - while the reflected world turns (about a quarter of the loop) a frame is stored whole, a little smaller than
    the render: it is in fast motion, which hides the softness, and the base is back at full size when it settles.

Why a flipbook and not one animated WebP: Safari's engine decodes long animated WebPs too slowly and plays them in
slow motion, while still frames switched by a CSS animation keep time in every engine.
"""
import glob
import io
import json
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

from webpenc import encode

PAD = 2
SETTLE = 2  # a held frame within this many levels of the base is the base
BASE_Q = 86
FG_Q, FG_ALPHA_Q = 80, 64
LIGHT_Q = 54
ROOM = 24  # next to white, light is stored as if there were this much room: a sparkle on white hardly shows
TURN_SCALES = (0.75, 0.7, 0.64, 0.58)  # the turn's frames, as a fraction of the render; smaller only if needed
TURN_Q = (34, 80)  # the turn's quality is searched in this range; below it, the next scale is tried

cache, theme, budget = sys.argv[1], sys.argv[2], int(sys.argv[3])
src = os.path.join(cache, f"frames-{theme}")
lay = json.load(open(os.path.join(cache, "layout.json")))
files = sorted(glob.glob(os.path.join(src, "f[0-9]*.png")))
assert len(files) == lay["frames"], (len(files), lay["frames"])
turn = set(lay["turn"])
rgb = lambda p: np.asarray(Image.open(p).convert("RGB"))
base = rgb(os.path.join(src, "base.png"))
H, W = base.shape[:2]
b16 = base.astype(np.int16)
room = np.maximum(255 - b16, ROOM).astype(np.float32)


def box_of(mask):
    ys, xs = np.nonzero(mask)
    if not len(xs):
        return None
    x0, x1 = max(0, xs.min() - PAD) & ~1, min(W, xs.max() + 1 + PAD)
    y0, y1 = max(0, ys.min() - PAD) & ~1, min(H, ys.max() + 1 + PAD)
    return [int(x0), int(y0), int(x1 - x0), int(y1 - y0)]


def light(path):
    """The light a held frame adds to the base, for screen blending, cropped to where there is any."""
    d = rgb(path).astype(np.int16) - b16
    # Differences of a level or two are rounding, not light: next to white they would become full-scale noise.
    d[d <= SETTLE] = 0
    L = np.clip(d * 255.0 / room + 0.5, 0, 255).astype(np.uint8)
    box = box_of((L > 2).any(axis=2))
    if box is None:
        return None, None
    x, y, w, h = box
    return np.ascontiguousarray(L[y:y + h, x:x + w]), box


def rgba_webp(path, q, aq):
    im = Image.open(path).convert("RGBA")
    box = box_of(np.asarray(im)[..., 3] > 0)
    if box is None:
        return None, None
    x, y, w, h = box
    b = io.BytesIO()
    im.crop((x, y, x + w, y + h)).save(b, "WEBP", quality=q, alpha_quality=aq, method=6)
    return b.getvalue(), box


pool = ThreadPoolExecutor(os.cpu_count() or 4)
out = {"base": encode(base, BASE_Q, method=6, sns=100, sharp=True)}
boxes = {"base": [0, 0, W, H]}
for v in ("desk", "phone"):
    data, box = rgba_webp(os.path.join(src, f"fg-{v}.png"), FG_Q, FG_ALPHA_Q)
    if data:
        out[f"fg-{v}"], boxes[f"fg-{v}"] = data, box

held = [i for i in range(len(files)) if i not in turn]
for i, (L, box) in zip(held, pool.map(light, [files[i] for i in held])):
    if L is not None:
        out[f"f{i:04d}"], boxes[f"f{i:04d}"] = encode(L, LIGHT_Q, method=6, sns=50), box
budget -= sum(len(b) for b in out.values())

# The turn's frames get what is left: the highest quality that fits, at the largest scale that reaches TURN_Q[0].
turns = sorted(turn)
full = {i: rgb(files[i]) for i in turns}


def small(i, s):
    return np.asarray(Image.fromarray(full[i]).resize((round(W * s), round(H * s)), Image.LANCZOS))


def enc_turn(s, q, ids):
    return list(pool.map(lambda i: encode(small(i, s), q, method=6, sns=50), ids))


chosen = None
for s in TURN_SCALES:
    if not turns:
        chosen = (s, TURN_Q[1], [])
        break
    sample = turns[::4]
    lo, hi = TURN_Q[0] - 1, TURN_Q[1] + 1
    while hi - lo > 1:
        q = (lo + hi) // 2
        est = sum(len(b) for b in enc_turn(s, q, sample)) / len(sample) * len(turns)
        lo, hi = (q, hi) if est <= budget else (lo, q)
    if lo < TURN_Q[0] and s != TURN_SCALES[-1]:
        continue
    q = max(lo, 5)
    while True:
        data = enc_turn(s, q, turns)
        if sum(len(b) for b in data) <= budget or q <= 5:
            break
        q -= 2
    chosen = (s, q, data)
    break
scale, q, data = chosen
for i, b in zip(turns, data):
    out[f"f{i:04d}"], boxes[f"f{i:04d}"] = b, [0, 0, W, H]

dest = os.path.join(cache, f"enc-{theme}")
shutil.rmtree(dest, ignore_errors=True)
os.makedirs(dest)
for k, b in out.items():
    with open(os.path.join(dest, f"{k}.webp"), "wb") as fh:
        fh.write(b)
kinds = ["turn" if i in turn else ("light" if f"f{i:04d}" in out else "none") for i in range(len(files))]
json.dump({"W": W, "H": H, "frames": len(files), "fps": lay["fps"], "kinds": kinds, "boxes": boxes,
           "turn_scale": scale, "turn_q": q}, open(os.path.join(dest, "meta.json"), "w"))
tb = sum(len(b) for b in data)
lb = sum(len(out[f"f{i:04d}"]) for i in held if f"f{i:04d}" in out)
print(f"{theme}: base {len(out['base']) / 1024:.0f} KB, light {len(held)} frames {lb / 1024:.0f} KB, "
      f"turn {len(turns)} frames at {scale:g}x q{q} {tb / 1024:.0f} KB, "
      f"text {sum(len(out[k]) for k in out if k.startswith('fg-')) / 1024:.0f} KB")
