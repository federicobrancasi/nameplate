"""Encode the rendered loop for the banner's flipbook: the sky once, and every frame as its own small WebP of just
the birds, under a size budget.

  python3 encode.py <cache> <theme> <budget in bytes, for the sky, all the frames and the still>

Reads <cache>/frames-<theme>/f*.png and sky.png (the sky alone), writes <cache>/enc-<theme>/: sky.webp, fNNNN.webp,
still.webp (the frame shown with reduced motion) and meta.json (the boxes they cover, in render px, and the quality).

The sky never changes; only the birds do. So every frame is divided by the sky: what is left is white where there
are no birds and darker where a bird covers the sky, and the banner multiplies it back onto the sky
(mix-blend-mode: multiply). A frame then costs only its birds, as in the original's animated WebP, while each frame
is still its own image. Every frame is cropped to one shared box: the part of the hero where any frame has a bird.

Why a flipbook and not one animated WebP: Safari's engine decodes long animated WebPs too slowly and plays them in
slow motion, while still frames switched by a CSS animation keep time in every engine.
"""
import glob
import json
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

from webpenc import encode

PAGE = {"dark": (13, 17, 23), "light": (255, 255, 255)}
PAD = 2
STILL = 5  # the frame shown with reduced motion: the long ribbon
SETTLE = 1  # a pixel within this many levels of the sky is sky

cache, theme, budget = sys.argv[1], sys.argv[2], int(sys.argv[3])
src = os.path.join(cache, f"frames-{theme}")
files = sorted(glob.glob(os.path.join(src, "f*.png")))
meta_in = json.load(open(os.path.join(src, "scale.json")))
scale, fps = meta_in["scale"], meta_in["fps"]
sky = np.asarray(Image.open(os.path.join(src, "sky.png")).convert("RGB"))
skyf = np.maximum(sky.astype(np.float32), 1.0)


def box_of(mask):
    ys, xs = np.nonzero(mask)
    H, W = mask.shape
    x0, x1 = max(0, xs.min() - PAD) & ~1, min(W, xs.max() + 1 + PAD)
    y0, y1 = max(0, ys.min() - PAD) & ~1, min(H, ys.max() + 1 + PAD)
    return [int(x0), int(y0), int(x1 - x0), int(y1 - y0)]


def birds(path):
    """The frame divided by the sky: 255 where it is just sky."""
    px = np.asarray(Image.open(path).convert("RGB"))
    same = (np.abs(px.astype(np.int16) - sky.astype(np.int16)) <= SETTLE).all(axis=2)
    m = np.clip(px.astype(np.float32) / skyf * 255.0 + 0.5, 0, 255).astype(np.uint8)
    m[same] = 255
    return m


pool = ThreadPoolExecutor(os.cpu_count() or 4)
layers = list(pool.map(birds, files))
on = None
for m in layers:
    d = (m < 255).any(axis=2)
    on = d if on is None else on | d
box = box_of(on)
x, y, w, h = box
crops = [np.ascontiguousarray(m[y:y + h, x:x + w]) for m in layers]

sky_box = box_of((np.abs(sky.astype(np.int16) - np.array(PAGE[theme])) > 2).any(axis=2))
sx, sy, sw, sh = sky_box
# The sky is one long soft gradient: stored once at high quality, so it never shows a block.
sky_webp = encode(np.ascontiguousarray(sky[sy:sy + sh, sx:sx + sw]), 92, method=6, sns=100, sharp=True)


def webp(im, q):
    return encode(im, q, method=6, sns=50)


still = webp(crops[STILL], 88)
budget -= len(still) + len(sky_webp)

# Find the highest quality that fits, on a sample of the frames, then encode them all (and step down if needed).
sample = crops[::10]
lo, hi = 5, 95
while hi - lo > 1:
    q = (lo + hi) // 2
    est = sum(len(b) for b in pool.map(lambda im: webp(im, q), sample)) / len(sample) * len(crops)
    lo, hi = (q, hi) if est <= budget else (lo, q)
q = lo
while True:
    data = list(pool.map(lambda im: webp(im, q), crops))
    size = sum(len(b) for b in data)
    if size <= budget or q <= 5:
        break
    q -= 2

out = os.path.join(cache, f"enc-{theme}")
shutil.rmtree(out, ignore_errors=True)
os.makedirs(out)
for i, b in enumerate(data):
    with open(os.path.join(out, f"f{i:04d}.webp"), "wb") as fh:
        fh.write(b)
with open(os.path.join(out, "still.webp"), "wb") as fh:
    fh.write(still)
with open(os.path.join(out, "sky.webp"), "wb") as fh:
    fh.write(sky_webp)
json.dump({"frames": len(crops), "period": len(crops) / fps, "scale": scale, "box": box, "sky": sky_box, "q": q},
          open(os.path.join(out, "meta.json"), "w"))
print(f"{theme}: sky {len(sky_webp) / 1024:.0f} KB; {len(crops)} frames, box {box}, q{q}: {size / 1024:.0f} KB "
      f"({size / len(crops) / 1024:.1f} KB each)")
