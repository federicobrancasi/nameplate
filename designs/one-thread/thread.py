"""One thread through the whole name.

Nails stand on every letter outline. The thread starts at the foot of the first letter, and in each letter a
greedy walk picks the next chord that moves the density of thread closest to the letter's shape (chords stay
inside the letter). When a letter has enough thread it runs to its exit nail, hops across the gap to the next
letter's entry nail and goes on. The first line is wound left to right; then the thread drops to the last
letter of the second line and winds that line right to left, ending at the foot of its first letter.
Accents (the dots of Ä, the stroke of É) are islands: the thread hops out to wind them and back.
"""
from collections import deque

import numpy as np
from scipy.ndimage import binary_dilation, grey_dilation, label

import glyphs
from glyphs import layout, mask_for, plan

W = 846
MAX_BLOCK = 2 * glyphs._cap() * glyphs.SIZE + glyphs.LEADING  # "FEDERICO / BRANCASI": 282 px of letters ...
MARGIN = 32 * glyphs.SCALE  # ... with this much board above and below; the board is as tall as the name needs
BOARD_W = round(glyphs.JUSTIFY + 2 * 37 * glyphs.SCALE)  # and as wide as the widest name, centred in the banner
H = 330  # set by run()
SPACING = 4.6
DENSITY = 2.5
ALPHA = 0.32
TARGET = 0.85
MINLEN = 14
BONUS = 6.0


def place_nails(contours, spacing, corner_deg=32):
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
            for m in range(k):  # the end corner belongs to the next span
                t = cum[-1] * m / k
                nails.append((np.interp(t, cum, pts[:, 0]), np.interp(t, cum, pts[:, 1])))
    return np.array(nails)


def corner_nail(nails, bbox, corner, tol=1.5, among=None):
    """The nail at a corner of the letter: the left- or right-most one on its bottom (or top) row."""
    x0, y0, x1, y1 = bbox
    row = nails[:, 1] >= y1 - tol if corner[0] == "b" else nails[:, 1] <= y0 + tol
    if among is not None:
        row &= among
    idx = np.where(row)[0]
    return int(idx[np.argmin(nails[idx, 0])] if corner[1] == "l" else idx[np.argmax(nails[idx, 0])])


def valid_chords(nails, dist, m4d, minlen, K):
    """For each nail, the nails it can be joined to by a chord that stays inside the letter, with sample points."""
    N = len(nails)
    ts = np.linspace(0, 1, K)
    out = {}
    for i in range(N):
        js = np.where(dist[i] >= minlen)[0]
        if len(js) == 0:
            continue
        px = nails[i, 0] + (nails[js, 0] - nails[i, 0])[:, None] * ts[None]
        py = nails[i, 1] + (nails[js, 1] - nails[i, 1])[:, None] * ts[None]
        ix = np.clip(np.rint(px * 4).astype(int), 0, W * 4 - 1)
        iy = np.clip(np.rint(py * 4).astype(int), 0, H * 4 - 1)
        inside = m4d[iy, ix]
        inside[:, :3] = True  # the ends sit on the outline
        inside[:, -3:] = True
        ok = inside.all(1)
        if ok.any():
            out[i] = (js[ok], np.clip(np.rint(px[ok]).astype(int), 0, W - 1), np.clip(np.rint(py[ok]).astype(int), 0, H - 1))
    return out


def path_to(adj, src, dst):
    prev = {src: None}
    q = deque([src])
    while q:
        u = q.popleft()
        if u == dst:
            break
        for v in adj.get(u, ()):
            if v not in prev:
                prev[v] = u
                q.append(v)
    if dst not in prev:
        return None
    out = [dst]
    while prev[out[-1]] is not None:
        out.append(prev[out[-1]])
    return out[::-1]


def islands(nails, m4, m4d):
    """Label every nail with the connected part of the letter it stands on (accents are separate parts).

    Returns (labels per nail, [(label, area in px)] biggest first).
    """
    lab, n = label(m4d)
    if n <= 1:
        return np.ones(len(nails), int), [(1, float(m4.sum()) / 16)]
    ix = np.clip(np.rint(nails[:, 0] * 4).astype(int), 0, W * 4 - 1)
    iy = np.clip(np.rint(nails[:, 1] * 4).astype(int), 0, H * 4 - 1)
    nl = grey_dilation(lab, size=5)[iy, ix]
    parts = [(k, float((m4 & (lab == k)).sum()) / 16) for k in range(1, n + 1)]
    parts = [p for p in parts if (nl == p[0]).any()]
    return nl, sorted(parts, key=lambda p: -p[1])


def wind_letter(letter, entry, exit_, seed, K=72):
    """Returns (nails, seq, hops): the nail sequence of the thread in this letter, and the chord indices
    (into seq) that hop between the letter's islands."""
    nails = place_nails(letter["contours"], SPACING)
    N = len(nails)
    m4 = mask_for(letter, W, H, 4)
    m4d = binary_dilation(m4, iterations=3)
    m1 = m4.reshape(H, 4, W, 4).mean((1, 3))
    dist = np.hypot(*(nails[:, None, :] - nails[None, :, :]).transpose(2, 0, 1))
    valid = valid_chords(nails, dist, m4d, MINLEN, K)
    short = valid_chords(nails, dist, m4d, 6, 12)
    adj = {i: [int(j) for j in v[0]] for i, v in short.items()}
    nl, parts = islands(nails, m4, m4d)
    main = nl == parts[0][0]
    if len(parts) == 1:
        bbox, among = letter["bbox"], None
    else:
        mp = nails[main]
        bbox, among = (mp[:, 0].min(), mp[:, 1].min(), mp[:, 0].max(), mp[:, 1].max()), main
    start = corner_nail(nails, bbox, entry, among=among)
    end = corner_nail(nails, bbox, exit_, among=among)

    kk = -np.log(1 - ALPHA)
    D = np.zeros((H, W), np.float32)
    T = (m1 * TARGET).astype(np.float32)
    rng = np.random.default_rng(seed)
    visited = np.zeros(N, bool)
    visited[start] = True
    seq = [start]
    hops = []

    def walk(cur, budget):
        used = 0.0
        while used < budget and cur in valid:
            js, px, py = valid[cur]
            d0 = D[py, px]
            r0 = 1 - np.exp(-kk * d0)
            r1 = 1 - np.exp(-kk * (d0 + 1))
            tg = T[py, px]
            sc = ((r0 - tg) ** 2 - (r1 - tg) ** 2).sum(1) * (dist[cur, js] / K) + rng.normal(0, 1e-4, len(js))
            sc = sc + BONUS * ~visited[js]  # every nail should end up with thread around it
            b = int(np.argmax(sc))
            j = int(js[b])
            np.add.at(D, (py[b], px[b]), dist[cur, j] / K)
            used += dist[cur, j]
            seq.append(j)
            visited[j] = True
            cur = j
        return cur

    cur = walk(start, DENSITY * parts[0][1])
    rest = sorted(parts[1:], key=lambda p: nails[nl == p[0], 0].mean())
    body = np.where(main)[0]
    for n, (k, area) in enumerate(rest):
        isl = np.where(nl == k)[0]
        if n == 0:
            # run inside the letter to the nail nearest the accent, so the hop out to it is short
            sub = dist[np.ix_(body, isl)]
            near = int(body[np.unravel_index(np.argmin(sub), sub.shape)[0]])
            seq += (path_to(adj, cur, near) or [cur, near])[1:]
            cur = near
        j = int(isl[np.argmin(dist[cur, isl])])
        hops.append(len(seq) - 1)
        seq.append(j)
        visited[j] = True
        cur = walk(j, DENSITY * area)
    if rest:
        j = int(body[np.argmin(dist[cur, body])])
        hops.append(len(seq) - 1)
        seq.append(j)
        cur = j
    tail = path_to(adj, cur, end) or [cur, end]
    seq += tail[1:]
    return nails, seq, hops


def run(name):
    """Lay out the name, wind it, and return the board data (W, H, the letters in winding order)."""
    global H
    lines, size, tracks, leading = plan(name, MAX_BLOCK)
    block = glyphs.stack(lines, size, tracks, leading)[1]
    block = block[1] - block[0]
    H = int(round(block + 2 * MARGIN))
    letters, _ = layout(lines, size, tracks, leading, W / 2, (H - block) / 2)
    # samples per chord: the walk's coverage map sees a chord at K points, so bigger letters (longer chords)
    # need more of them, or long chords look emptier than they are and the thin arms of E, F, L go bare
    K = int(round(72 * max(1.0, size / glyphs.SIZE)))
    n1 = sum(1 for L in letters if L["line"] == 0)
    order = letters[:n1] + letters[n1:][::-1]
    res = []
    for k, L in enumerate(order):
        if k < n1:
            entry, exit_ = "bl", "br"
        else:
            entry, exit_ = ("tr" if k == n1 else "br"), "bl"
        nails, seq, hops = wind_letter(L, entry, exit_, seed=k, K=K)
        res.append({"ch": L["ch"], "line": L["line"], "bbox": [round(v, 1) for v in L["bbox"]],
                    "nails": nails.round(2).tolist(), "seq": seq, "hops": hops})
    return {"W": W, "H": H, "BW": BOARD_W, "order": res, "lines": lines, "size": size}
