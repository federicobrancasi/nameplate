"""The rendered loop as a flipbook of patches: a full first frame, then only the parts of the picture that change.

    from flipbook import plan, encode
    patches = plan(frames_dir, n_frames)          # [{"k": frame, "box": [x0, y0, x1, y1], "off": frame it is covered}]
    images = encode(frames_dir, patches, q)       # WebP bytes: the first frame, then one per patch

Why: one large animated WebP plays in slow motion in Safari, while small still images switched on and off by CSS
step-end animations keep time in every engine. Most of the city stands still from one frame to the next, so each
frame only adds patches over what changed. A patch holds its frame's real pixels (never a difference), and the
picture is compared with what is on screen, not with the previous frame, so small changes can't add up.

The picture is cut into TILE x TILE tiles. A tile changes when some pixel in it is more than THRESHOLD away from
what the viewer sees; touching changed tiles are merged into one rectangle, one patch. Patches are stacked in time
order, and each one is shown from its frame until every one of its tiles has been painted over by later patches
(or the loop ends), so only a few are ever on screen at once.

Each patch reaches PAD px past its tiles. Scaled down in a README, a patch's edge falls inside a screen pixel and
is blended with what lies under it; two patches meeting edge to edge would let a trace of the older picture show
through along the seam. With the overlap, an edge always lies over a neighbour's real pixels.
"""
import io
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image
from scipy import ndimage

TILE = 32
THRESHOLD = 4
PAD = 3


def frame(frames_dir, k, scale=1.0):
    with Image.open(os.path.join(frames_dir, f"{k:04d}.png")) as im:
        im = im.convert("RGB")
        if scale != 1.0:
            im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
        return np.asarray(im)


def plan(frames_dir, n, scale=1.0):
    shown = frame(frames_dir, 0, scale).copy()
    h, w, _ = shown.shape
    ty, tx = -(-h // TILE), -(-w // TILE)
    owner = np.full((ty, tx), -1, dtype=np.int32)  # the patch on top of each tile (-1: the first frame)
    patches, left = [], []  # left[p]: how many of p's tiles are still on top
    for k in range(1, n):
        cur = frame(frames_dir, k, scale)
        diff = np.abs(cur.astype(np.int16) - shown).max(axis=2)
        pad = np.zeros((ty * TILE, tx * TILE), dtype=diff.dtype)
        pad[:h, :w] = diff
        changed = pad.reshape(ty, TILE, tx, TILE).max(axis=(1, 3)) > THRESHOLD
        if not changed.any():
            continue
        labels, _ = ndimage.label(changed, structure=np.ones((3, 3)))
        for sl in ndimage.find_objects(labels):
            ys, xs = sl
            x0, y0, x1, y1 = xs.start * TILE, ys.start * TILE, min(w, xs.stop * TILE), min(h, ys.stop * TILE)
            box = [max(0, x0 - PAD), max(0, y0 - PAD), min(w, x1 + PAD), min(h, y1 + PAD)]
            p = len(patches)
            patches.append({"k": k, "box": box, "off": n})
            left.append((ys.stop - ys.start) * (xs.stop - xs.start))
            for q in owner[sl].ravel():
                if q >= 0:
                    left[q] -= 1
                    if left[q] == 0:
                        patches[q]["off"] = k
            owner[sl] = p
            shown[y0:y1, x0:x1] = cur[y0:y1, x0:x1]
    return patches


def webp(rgb, q):
    b = io.BytesIO()
    Image.fromarray(rgb).save(b, "WEBP", quality=q, method=6)
    return b.getvalue()


def encode(frames_dir, patches, q, n, scale=1.0, q_first=None):
    """WebP bytes of the first frame and of every patch, in order."""
    by_frame = {}
    for i, p in enumerate(patches):
        by_frame.setdefault(p["k"], []).append(i)
    out = [None] * len(patches)

    def one(k):
        px = frame(frames_dir, k, scale)
        res = []
        for i in by_frame.get(k, []):
            x0, y0, x1, y1 = patches[i]["box"]
            res.append((i, webp(np.ascontiguousarray(px[y0:y1, x0:x1]), q)))
        return res

    with ThreadPoolExecutor(os.cpu_count() or 4) as pool:
        first = pool.submit(lambda: webp(frame(frames_dir, 0, scale), q_first or min(90, q + 8)))
        for res in pool.map(one, sorted(by_frame)):
            for i, data in res:
                out[i] = data
        return [first.result()] + out
