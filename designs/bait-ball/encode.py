"""Encode the rendered loop as one small WebP per frame, under a size budget, for the banner's flipbook.

  python3 encode.py <cache> <theme> <budget in bytes, for all the frames and the still>

Reads <cache>/frames-<theme>/f*.png and writes <cache>/enc-<theme>/: fNNNN.webp, still.webp (the frame shown with
reduced motion) and meta.json (the box the frames cover, in render px, and the quality used).

Every frame is cropped to one shared box: the part of the hero that is not exactly the page colour in any frame.
All frames are opaque over that same box, so in the flipbook a frame always covers the one before it.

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
LOOP = 8.0

cache, theme, budget = sys.argv[1], sys.argv[2], int(sys.argv[3])
src = os.path.join(cache, f"frames-{theme}")
files = sorted(glob.glob(os.path.join(src, "f*.png")))
scale = json.load(open(os.path.join(src, "scale.json")))["scale"]
frames = [np.asarray(Image.open(f).convert("RGB")) for f in files]

on = None
for px in frames:
    d = (np.abs(px.astype(np.int16) - np.array(PAGE[theme])) > 2).any(axis=2)
    on = d if on is None else on | d
ys, xs = np.nonzero(on)
H, W = on.shape
x0, x1 = max(0, xs.min() - PAD) & ~1, min(W, xs.max() + 1 + PAD)
y0, y1 = max(0, ys.min() - PAD) & ~1, min(H, ys.max() + 1 + PAD)
box = [int(x0), int(y0), int(x1 - x0), int(y1 - y0)]
crops = [np.ascontiguousarray(px[y0:y1, x0:x1]) for px in frames]


def webp(im, q):
    # sns 100: spend the bits on the smooth water, where blocking would show, rather than inside the school,
    # where thousands of fish hide it.
    return encode(im, q, method=6, sns=100)


pool = ThreadPoolExecutor(os.cpu_count() or 4)
still = webp(crops[0], 88)
budget -= len(still)

# Find the highest quality that fits, on a sample of the frames, then encode them all (and step down if needed).
sample = crops[::8]
lo, hi = 5, 90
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
json.dump({"frames": len(crops), "period": LOOP, "scale": scale, "box": box, "q": q}, open(os.path.join(out, "meta.json"), "w"))
print(f"{theme}: {len(crops)} frames, box {box}, q{q}: {size / 1024:.0f} KB ({size / len(crops) / 1024:.1f} KB each)")
