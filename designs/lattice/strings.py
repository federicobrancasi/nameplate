"""String-art geometry shared by the winders: nails on outlines, letter masks, chords that stay inside a
letter, a greedy thread walk that matches a density target, and short paths between nails."""
import numpy as np
from scipy.ndimage import binary_dilation, grey_dilation, label

import glyphs
from glyphs import layout, mask_for, plan

W = 846
MAX_BLOCK = 2 * glyphs._cap() * glyphs.SIZE + glyphs.LEADING  # "FEDERICO / BRANCASI": 282 px of letters ...
MARGIN = 32 * glyphs.SCALE  # ... with this much board above and below; the board is as tall as the name needs
BOARD_W = round(glyphs.JUSTIFY + 2 * 37 * glyphs.SCALE)  # and as wide as the widest name, centred in the banner
H = 330  # set by letters()
SS = 4  # mask supersampling


def letters(name):
    """The name laid out on the board (one or two lines, biggest fit). Sets H. Returns (letters, lines, size)."""
    global H
    lines, size, tracks, leading = plan(name, MAX_BLOCK)
    top, bot = glyphs.stack(lines, size, tracks, leading)[1]
    H = int(round(bot - top + 2 * MARGIN))
    return layout(lines, size, tracks, leading, W / 2, MARGIN)[0], lines, size


def islands(nails, m4, m4d):
    """Label every nail with the connected part of the letter it stands on (accents are separate parts).

    Returns (labels per nail, [(label, area in px)] biggest first).
    """
    lab, n = label(m4d)
    if n <= 1:
        return np.ones(len(nails), int), [(1, float(m4.sum()) / SS ** 2)]
    ix = np.clip(np.rint(nails[:, 0] * SS).astype(int), 0, W * SS - 1)
    iy = np.clip(np.rint(nails[:, 1] * SS).astype(int), 0, H * SS - 1)
    nl = grey_dilation(lab, size=5)[iy, ix]
    parts = [(k, float((m4 & (lab == k)).sum()) / SS ** 2) for k in range(1, n + 1)]
    parts = [p for p in parts if (nl == p[0]).any()]
    return nl, sorted(parts, key=lambda p: -p[1])


def place_nails(contours, spacing, corner_deg=32):
    """Nails along each closed contour, one on every sharp corner and evenly spaced between corners."""
    nails = []
    for c in contours:
        c = np.array(c)
        n = len(c)
        v1 = c - np.roll(c, 1, 0)
        v2 = np.roll(c, -1, 0) - c
        a1 = np.arctan2(v1[:, 1], v1[:, 0])
        a2 = np.arctan2(v2[:, 1], v2[:, 0])
        d = np.abs((a2 - a1 + np.pi) % (2 * np.pi) - np.pi)
        corners = [i for i in range(n) if d[i] > np.radians(corner_deg)] or [0]
        for ci in range(len(corners)):
            s, e = corners[ci], corners[(ci + 1) % len(corners)]
            idx = list(range(s, e + 1)) if e > s else list(range(s, n)) + list(range(0, e + 1))
            pts = c[idx]
            seg = np.hypot(*(pts[1:] - pts[:-1]).T)
            cum = np.concatenate([[0], np.cumsum(seg)])
            k = max(1, int(round(cum[-1] / spacing)))
            for m in range(k):
                t = cum[-1] * m / k
                nails.append((np.interp(t, cum, pts[:, 0]), np.interp(t, cum, pts[:, 1])))
    return np.array(nails)


def corner_nail(nails, bbox, corner, tol=1.5, among=None):
    x0, y0, x1, y1 = bbox
    row = nails[:, 1] >= y1 - tol if corner[0] == 'b' else nails[:, 1] <= y0 + tol
    if among is not None:
        row &= among
    idx = np.where(row)[0]
    return int(idx[np.argmin(nails[idx, 0])] if corner[1] == 'l' else idx[np.argmax(nails[idx, 0])])


def masks(letter, dilate=3):
    m4 = mask_for(letter, W, H, SS)
    m4d = binary_dilation(m4, iterations=dilate) if dilate else m4
    m1 = m4.reshape(H, SS, W, SS).mean((1, 3)).astype(np.float32)
    return m4, m4d, m1


def chords_from(nails, i, allowed4, minlen, K, angle_ok=None, maxlen=None):
    """Nails reachable from nail i by a straight chord inside `allowed4`, with K sample pixels along each."""
    d = np.hypot(nails[:, 0] - nails[i, 0], nails[:, 1] - nails[i, 1])
    sel = d >= minlen
    if maxlen:
        sel &= d <= maxlen
    js = np.where(sel)[0]
    if angle_ok is not None and len(js):
        ang = np.degrees(np.arctan2(nails[js, 1] - nails[i, 1], nails[js, 0] - nails[i, 0])) % 180
        js = js[angle_ok(ang)]
    if not len(js):
        return None
    ts = np.linspace(0, 1, K)
    px = nails[i, 0] + (nails[js, 0] - nails[i, 0])[:, None] * ts[None]
    py = nails[i, 1] + (nails[js, 1] - nails[i, 1])[:, None] * ts[None]
    ix = np.clip(np.rint(px * SS).astype(int), 0, W * SS - 1)
    iy = np.clip(np.rint(py * SS).astype(int), 0, H * SS - 1)
    inside = allowed4[iy, ix]
    inside[:, :3] = True
    inside[:, -3:] = True
    ok = inside.all(1)
    if not ok.any():
        return None
    return js[ok], np.clip(np.rint(px[ok]).astype(int), 0, W - 1), np.clip(np.rint(py[ok]).astype(int), 0, H - 1)


def greedy(nails, allowed4, T, budget, start, alpha, minlen=12, K=72, bonus=1.0, seed=0, angle_ok=None,
           weight=None, max_steps=None, maxlen=None, cache=None, D=None, visited=None, rng=None):
    """Walk the thread nail to nail; each step takes the chord that brings the thread's coverage
    (1 - exp(-k * layers)) closest to the target T, with a bonus for nails not yet wrapped.
    The chord cache, coverage D, visited flags and rng may be shared between walks in one letter."""
    N = len(nails)
    cache = {} if cache is None else cache

    def get(i):
        if i not in cache:
            cache[i] = chords_from(nails, i, allowed4, minlen, K, angle_ok, maxlen)
        return cache[i]
    kk = -np.log(1 - alpha)
    D = np.zeros((H, W), np.float32) if D is None else D
    Wt = np.ones((H, W), np.float32) if weight is None else weight
    rng = np.random.default_rng(seed) if rng is None else rng
    cur = start
    seq = [cur]
    visited = np.zeros(N, bool) if visited is None else visited
    visited[cur] = True
    used = 0.0
    last = -1
    while used < budget and (max_steps is None or len(seq) <= max_steps):
        v = get(cur)
        if v is None:
            break
        js, px, py = v
        d0 = D[py, px]
        r0 = 1 - np.exp(-kk * d0)
        r1 = 1 - np.exp(-kk * (d0 + 1))
        tg = T[py, px]
        wt = Wt[py, px]
        ln = np.hypot(nails[js, 0] - nails[cur, 0], nails[js, 1] - nails[cur, 1])
        sc = (wt * ((r0 - tg) ** 2 - (r1 - tg) ** 2)).sum(1) * (ln / K) + rng.normal(0, 1e-4, len(js))
        sc = sc + bonus * ~visited[js]
        sc[js == last] -= 1e9
        b = int(np.argmax(sc))
        j = int(js[b])
        np.add.at(D, (py[b], px[b]), ln[b] / K)
        used += ln[b]
        seq.append(j)
        visited[j] = True
        last = cur
        cur = j
    return seq, D



def route(nails, allowed4, src, dst, adj=None):
    """Shortest walk (by thread length) from nail src to nail dst using chords inside the letter."""
    import heapq
    if adj is None:
        adj = {}
    dist = {src: 0.0}
    prev = {src: None}
    pq = [(0.0, src)]
    while pq:
        d, u = heapq.heappop(pq)
        if u == dst:
            break
        if d > dist[u]:
            continue
        if u not in adj:
            v = chords_from(nails, u, allowed4, 0.5, 24, maxlen=60)
            adj[u] = [] if v is None else [int(j) for j in v[0]]
        for v in adj[u]:
            nd = d + float(np.hypot(*(nails[v] - nails[u]))) + 2.0
            if nd < dist.get(v, 1e18):
                dist[v] = nd
                prev[v] = u
                heapq.heappush(pq, (nd, v))
    if dst not in prev:
        return None
    out = [dst]
    while prev[out[-1]] is not None:
        out.append(prev[out[-1]])
    return out[::-1]
