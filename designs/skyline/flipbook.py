"""The rendered loop as a flipbook: a full first frame, then small images of only the parts of the picture that change.

    from flipbook import plan, encode
    patches = plan(frames_dir, n, step, drift)  # [{"k": frame, "box": [x0, y0, x1, y1], "off", "kind", ...}]
    images = encode(frames_dir, patches, q)  # WebP bytes: the first frame, then one per patch (b"" for kind "first")

Why: one large animated WebP plays in slow motion in Safari, while small still images switched on and off by CSS
step-end animations keep time in every engine. Most of the city stands still from one frame to the next, so each
frame only adds patches over what changed. A patch holds its frame's real pixels (never a difference), and the
picture is compared with what is on screen, not with the previous frame, so small changes can't add up.

The picture is cut into TILE x TILE tiles. A tile changes when some pixel in it is more than THRESHOLD away from
what the viewer sees, or (with drift) when its pixels are that far away on average: a glow fading out by less than
THRESHOLD would otherwise stay behind in faint blocks. The changed tiles of a frame that lie within JOIN tiles of each other share a patch, as large
as their bounding box; the box's other pixels are transparent (libwebp flattens what lies under them, so they cost
little). Patches are stacked in time order, and each one is shown from its frame until every one of its tiles has
been painted over by later patches, so only a few are ever on screen at once. When the loop ends on its first
frame again (the city back in full), every patch goes off there and the first frame shows alone.

Three kinds of patch:
  first    changed tiles that are the first frame's again (a tower back at its full height): drawn with the first
           frame itself (a pattern, in the banner), no new pixels
  brief    tiles painted over again within BRIEF frames: they are only seen in motion, so they are encoded at a
           lower quality (q["brief"])
  lasting  the rest (q["lasting"])
With step > 1 only every step-th frame is drawn (a busy year's fallback, when it doesn't fit otherwise).

Each patch shows PAD px past its tiles. Scaled down in a README, a patch's edge falls inside a screen pixel and is
blended with what lies under it; two patches meeting edge to edge would let a trace of the older picture show
through along the seam. With the overlap (a screen pixel is at most 2 frame pixels, on a 1x screen), an edge always
lies over a neighbour's real pixels.
"""
import io
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image
from scipy import ndimage

TILE = 8
THRESHOLD = 4
JOIN = 8
BRIEF = 8
PAD = 2


def frame(frames_dir, k):
    with Image.open(os.path.join(frames_dir, f"{k:04d}.png")) as im:
        return np.asarray(im.convert("RGB"))


def box(ys, xs, h, w):
    return [max(0, int(xs.min()) * TILE - PAD), max(0, int(ys.min()) * TILE - PAD),
            min(w, (int(xs.max()) + 1) * TILE + PAD), min(h, (int(ys.max()) + 1) * TILE + PAD)]


def shows(p):
    """Which pixels of the patch's box show: its tiles and PAD px around them."""
    x0, y0, x1, y1 = p["box"]
    m = np.zeros((y1 - y0, x1 - x0), bool)
    for y, x in p["tiles"]:
        m[y * TILE - y0:(y + 1) * TILE - y0, x * TILE - x0:(x + 1) * TILE - x0] = True
    return ndimage.binary_dilation(m, np.ones((2 * PAD + 1,) * 2, bool)) if PAD else m


def plan(frames_dir, n, step=1, drift=None):
    base = frame(frames_dir, 0)
    h, w, _ = base.shape
    ty, tx = -(-h // TILE), -(-w // TILE)
    ring = np.ones((2 * PAD + 1,) * 2, bool)

    def tiles(px):
        """Per tile: is any pixel of px set?"""
        t = np.zeros((ty * TILE, tx * TILE), bool)
        t[:h, :w] = px
        return t.reshape(ty, TILE, tx, TILE).any(axis=(1, 3))

    def diff(a, b):
        return np.abs(a.astype(np.int16) - b).max(axis=2)

    def far(a, b):
        return diff(a, b) > THRESHOLD

    def close(a, b):
        """Per tile: does a show b (no pixel more than THRESHOLD away, nor drift on average)?"""
        d = np.zeros((ty * TILE, tx * TILE), np.int16)
        d[:h, :w] = diff(a, b)
        d = d.reshape(ty, TILE, tx, TILE)
        ok = d.max(axis=(1, 3)) <= THRESHOLD
        return ok & (d.mean(axis=(1, 3)) <= drift) if drift else ok

    end = n  # from here on the loop is its first frame again
    while end > 1 and not far(frame(frames_dir, end - 1), base).any():
        end -= 1
    shown = base.copy()
    latest = np.full((ty, tx), -1)  # each tile's latest event
    events = []  # [frame, tile y, tile x, frame it is painted over, kind]
    groups = []  # (frame, its events)
    safe = {}  # frame: the tiles that may show the first frame
    near = np.ones((2 * JOIN + 1,) * 2, bool)
    for k in range(step, end, step):  # a picture every step frames
        cur = frame(frames_dir, k)
        changed = ~close(cur, shown)
        if not changed.any():
            continue
        # Changed tiles that are the first frame's again show the first frame, if what lies within PAD px of them is
        # the first frame's too, or is painted over in this frame. Its rectangles may also take in unchanged tiles
        # that already show (nearly) the first frame: fewer, larger rectangles.
        moved = far(cur, base)
        under = changed.repeat(TILE, 0).repeat(TILE, 1)[:h, :w]
        same = close(cur, base) & ~tiles(ndimage.binary_dilation(moved & ~under, ring))
        first = changed & same
        safe[k] = first | (same & close(shown, base))
        labels, _ = ndimage.label(ndimage.binary_dilation(changed, near))
        labels[~changed] = 0
        for i, sl in enumerate(ndimage.find_objects(labels)):
            ys, xs = np.nonzero(labels[sl] == i + 1)
            ys, xs = ys + sl[0].start, xs + sl[1].start
            ids = []
            for y, x in zip(ys, xs):
                if latest[y, x] >= 0:
                    events[latest[y, x]][3] = k
                latest[y, x] = len(events)
                ids.append(len(events))
                events.append([k, y, x, end, "first" if first[y, x] else None])
            groups.append((k, ids))
            for src, sel in ((base, first[ys, xs]), (cur, ~first[ys, xs])):
                if sel.any():
                    g = {"box": box(ys[sel], xs[sel], h, w), "tiles": list(zip(ys[sel], xs[sel]))}
                    x0, y0, x1, y1 = g["box"]
                    m = shows(g)
                    shown[y0:y1, x0:x1][m] = src[y0:y1, x0:x1][m]
    # A frame's patches: one of the first frame for all its groups (it is drawn under their pictures), then the
    # pictures of each group, the brief tiles and the lasting ones apart.
    patches = []

    def patch(k, mine, kind):
        ys, xs = np.array([e[1] for e in mine]), np.array([e[2] for e in mine])
        p = {"k": k, "box": box(ys, xs, h, w), "off": max(e[3] for e in mine), "kind": kind,
             "tiles": [[int(y), int(x)] for y, x in zip(ys, xs)]}
        if kind == "first":
            p["rects"] = cover(p["tiles"], safe[k], h, w)
        patches.append(p)

    for k in sorted({k for k, _ in groups}):
        mine = [events[i] for g, ids in groups if g == k for i in ids if events[i][4] == "first"]
        if mine:
            patch(k, mine, "first")
        for _, ids in (g for g in groups if g[0] == k):
            for e in (events[i] for i in ids):
                e[4] = e[4] or ("brief" if e[3] - k <= BRIEF else "lasting")
            for kind in ("brief", "lasting"):
                mine = [events[i] for i in ids if events[i][4] == kind]
                if mine:
                    patch(k, mine, kind)
    return patches


def cover(tiles, ok, h, w):
    """Rectangles [x0, y0, x1, y1] that cover the tiles, PAD px wider all round, and lie on tiles that are ok: from
    each tile not yet covered, as far right as ok tiles go and then as far down, cut back to the tiles."""
    left = np.zeros_like(ok)
    for y, x in tiles:
        left[y, x] = True
    out = []
    for y, x in zip(*np.nonzero(left)):
        if not left[y, x]:
            continue
        x1 = x + 1
        while x1 < ok.shape[1] and ok[y, x1]:
            x1 += 1
        x1 = x + np.nonzero(left[y, x:x1])[0][-1] + 1
        y1 = y + 1
        while y1 < ok.shape[0] and ok[y1, x:x1].all():
            y1 += 1
        y1 = y + np.nonzero(left[y:y1, x:x1].any(axis=1))[0][-1] + 1
        left[y:y1, x:x1] = False
        out.append([max(0, int(x) * TILE - PAD), max(0, int(y) * TILE - PAD), min(w, int(x1) * TILE + PAD),
                    min(h, int(y1) * TILE + PAD)])
    return out


def webp(rgb, q, alpha=None):
    im = Image.fromarray(np.ascontiguousarray(rgb))
    if alpha is not None and not alpha.all():
        im.putalpha(Image.fromarray(alpha.astype(np.uint8) * 255))
    b = io.BytesIO()
    im.save(b, "WEBP", quality=q, method=6)
    return b.getvalue()


def encode(frames_dir, patches, q):
    """WebP bytes of the first frame and of every patch, in order. q: {"first", "lasting", "brief"}."""
    by_frame = {}
    for i, p in enumerate(patches):
        by_frame.setdefault(p["k"], []).append(i)
    out = [None] * len(patches)

    def one(k):
        px = frame(frames_dir, k)
        res = []
        for i in by_frame[k]:
            p = patches[i]
            x0, y0, x1, y1 = p["box"]
            res.append((i, webp(px[y0:y1, x0:x1], q[p["kind"]], shows(p)) if p["kind"] != "first" else b""))
        return res

    with ThreadPoolExecutor(os.cpu_count() or 4) as pool:
        first = pool.submit(lambda: webp(frame(frames_dir, 0), q["first"]))
        for res in pool.map(one, sorted(by_frame)):
            for i, data in res:
                out[i] = data
        return [first.result()] + out
