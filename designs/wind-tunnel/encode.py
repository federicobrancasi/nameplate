"""Encode the rendered loop as one small WebP per frame (Pillow), under a size budget, for the banner's flipbook.

    frames, still, q = encode.theme(work, theme, budget_bytes)

Why a flipbook and not one animated WebP: Safari's engine decodes a long animated WebP too slowly and plays it
in slow motion, while still frames switched by a CSS animation keep time in every engine.
"""
import glob
import io
import os
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

Q_MIN = 20


def _webp(args):
    path, q, scale = args
    im = Image.open(path).convert('RGB')
    if scale < 1:
        im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, 'WEBP', quality=q, method=6)
    return buf.getvalue()


def _fit(pool, pngs, budget, scale):
    """The highest quality that keeps all the frames under `budget` bytes: found on every 8th frame first, then
    checked (and lowered if needed) on all of them."""
    probe = pngs[::8]
    lo, hi = Q_MIN, 90
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if sum(map(len, pool.map(_webp, [(p, mid, scale) for p in probe]))) * len(pngs) / len(probe) <= budget * 0.97:
            lo = mid
        else:
            hi = mid - 1
    q = lo
    while True:
        frames = list(pool.map(_webp, [(p, q, scale) for p in pngs]))
        size = sum(map(len, frames))
        if size <= budget or q <= Q_MIN:
            return frames, q, size
        q -= 2


def theme(work, name, budget):
    """Every frame at the highest quality that fits the budget (with the still for reduced motion). A loop so busy
    that even the lowest quality is too big is encoded a little smaller; the banner scales it back up."""
    pngs = sorted(glob.glob(os.path.join(work, f'frames-{name}', 'f*.png')))
    with ThreadPoolExecutor(os.cpu_count() or 4) as pool:
        for scale in (1.0, 0.85, 0.72):
            still = _webp((pngs[0], 85, scale))
            frames, q, size = _fit(pool, pngs, budget - len(still), scale)
            if size + len(still) <= budget:
                break
    print(f'wind-tunnel: {name}: {len(frames)} frames at q{q}{f" ({scale:g}x)" if scale < 1 else ""}, '
          f'{size / 1024:.0f} KB (+ still {len(still) / 1024:.0f} KB)', flush=True)
    return frames, still, q
