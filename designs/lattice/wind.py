"""Lattice winding: one thread through the name, every chord at one of two slants.

Nails stand on each letter outline. In each letter a greedy walk picks the next chord that brings the
thread's coverage closest to the letter's shape, but only chords leaning SLANT degrees left or right of
vertical are allowed, so the thread lays two crossing families of near-parallel strands (a lattice).
When a letter is full the thread runs along the outline to its exit nail and hops to the next letter:
the first line left to right, then down to the last letter of the second line and back right to left,
ending at the foot of its first letter. Accents are islands: the thread hops out to wind them and back.
"""
import numpy as np

import glyphs
import strings as S

SLANT = 18  # degrees from vertical
TOL = 5  # degrees either side
SPACING = 4.4  # px between nails
ALPHA = 0.30  # coverage of one strand
DENSITY = 3.5  # thread length per px of letter area
TARGET = 0.82
MINLEN = 10  # shortest chord (px)


def family(a, b):
    ang = np.degrees(np.arctan2(b[1] - a[1], b[0] - a[0])) % 180
    if abs(ang - (90 - SLANT)) <= TOL + 0.5:
        return "a"
    if abs(ang - (90 + SLANT)) <= TOL + 0.5:
        return "b"
    return "n"


def lead_in(nails, m4d, start, ok, cache, K, among=None):
    """The nails from `start` to where the slanted walk should begin: [start] itself, unless the chords at the
    two slants that leave it only reach a few nails (on small letters a corner nail at the end of a thin arm
    can be cut off from the rest); then a short run inside the letter to the nearest nail of the biggest
    group of nails the slanted chords connect. Fills `cache` with every nail's chords (as greedy() would)."""
    N = len(nails)
    for i in range(N):
        if i not in cache:
            cache[i] = S.chords_from(nails, i, m4d, MINLEN, K, ok)
    comp = -np.ones(N, int)
    for i in range(N):
        if comp[i] >= 0 or cache[i] is None:
            continue
        comp[i] = i
        todo = [i]
        while todo:
            u = todo.pop()
            for v in (cache[u][0] if cache[u] is not None else ()):
                if comp[v] < 0:
                    comp[v] = i
                    todo.append(int(v))
    pool = np.ones(N, bool) if among is None else among.copy()
    pool &= comp >= 0
    if not pool.any():
        return [start]
    ids, counts = np.unique(comp[pool], return_counts=True)
    big = ids[np.argmax(counts)]
    if comp[start] >= 0 and (comp[pool] == comp[start]).sum() * 2 >= counts.max():
        return [start]
    cand = np.where(pool & (comp == big))[0]
    i = int(cand[np.argmin(np.hypot(nails[cand, 0] - nails[start, 0], nails[cand, 1] - nails[start, 1]))])
    return S.route(nails, m4d, start, i) or [start, i]


def wind_letter(L, entry, exit_, seed, ok, K):
    nails = S.place_nails(L["contours"], SPACING)
    m4, m4d, m1 = S.masks(L)
    nl, parts = S.islands(nails, m4, m4d)
    main = nl == parts[0][0]
    if len(parts) == 1:
        bbox, among = L["bbox"], None
    else:
        mp = nails[main]
        bbox, among = (mp[:, 0].min(), mp[:, 1].min(), mp[:, 0].max(), mp[:, 1].max()), main
    start = S.corner_nail(nails, bbox, entry, among=among)
    end = S.corner_nail(nails, bbox, exit_, among=among)
    T = m1 * TARGET
    if len(parts) == 1:
        cache = {}
        lead = lead_in(nails, m4d, start, ok, cache, K)
        seq, _ = S.greedy(nails, m4d, T, DENSITY * float(m1.sum()), lead[-1], ALPHA, minlen=MINLEN, K=K, angle_ok=ok,
                          seed=seed, bonus=1.0, cache=cache)
        seq = lead[:-1] + seq
        hops = set()
    else:
        # the same walk, with the coverage, chord cache and random stream shared between the body and the accents
        st = dict(cache={}, D=np.zeros((S.H, S.W), np.float32), visited=np.zeros(len(nails), bool),
                  rng=np.random.default_rng(seed))
        kw = dict(minlen=MINLEN, K=K, angle_ok=ok, seed=seed, bonus=1.0, **st)
        lead = lead_in(nails, m4d, start, ok, st["cache"], K, main)
        seq, _ = S.greedy(nails, m4d, T, DENSITY * parts[0][1], lead[-1], ALPHA, **kw)
        seq = lead[:-1] + seq
        hops = set()
        body = np.where(main)[0]
        dist = lambda i, js: np.hypot(nails[js, 0] - nails[i, 0], nails[js, 1] - nails[i, 1])
        rest = sorted(parts[1:], key=lambda p: nails[nl == p[0], 0].mean())
        for n, (k, area) in enumerate(rest):
            isl = np.where(nl == k)[0]
            if n == 0:
                # run inside the letter to the nail nearest the accent, so the hop out to it is short
                d = np.hypot(nails[body, None, 0] - nails[None, isl, 0], nails[body, None, 1] - nails[None, isl, 1])
                near = int(body[np.unravel_index(np.argmin(d), d.shape)[0]])
                seq += (S.route(nails, m4d, seq[-1], near) or [seq[-1], near])[1:]
            j = int(isl[np.argmin(dist(seq[-1], isl))])
            hops.add(len(seq) - 1)
            lead = lead_in(nails, m4d, j, ok, st["cache"], K, nl == k)
            sub, _ = S.greedy(nails, m4d, T, DENSITY * area, lead[-1], ALPHA, **kw)
            seq += lead[:-1] + sub
        if rest:
            j = int(body[np.argmin(dist(seq[-1], body))])
            hops.add(len(seq) - 1)
            seq.append(j)
    tail = S.route(nails, m4d, seq[-1], end) or [seq[-1], end]
    seq += tail[1:]
    fam = ["n" if i in hops else family(nails[seq[i]], nails[seq[i + 1]]) for i in range(len(seq) - 1)]
    return nails, seq, "".join(fam)


def run(name):
    Ls, lines, size = S.letters(name)
    n1 = sum(1 for L in Ls if L["line"] == 0)
    order = Ls[:n1] + Ls[n1:][::-1]
    a1, a2 = 90 - SLANT, 90 + SLANT
    ok = lambda ang: (np.abs(ang - a1) < TOL) | (np.abs(ang - a2) < TOL)
    # samples per chord: the walk's coverage map sees a chord at K points, so bigger letters (longer chords)
    # need more of them, or long chords look emptier than they are and the thin arms of E, F, L go bare
    K = int(round(72 * max(1.0, size / glyphs.SIZE)))
    res = []
    for k, L in enumerate(order):
        entry, exit_ = ("bl", "br") if k < n1 else (("tr" if k == n1 else "br"), "bl")
        nails, seq, fam = wind_letter(L, entry, exit_, k, ok, K)
        res.append({"ch": L["ch"], "bbox": [round(v, 1) for v in L["bbox"]], "nails": nails.round(2).tolist(),
                    "seq": seq, "fam": fam})
    return {"W": S.W, "H": S.H, "BW": S.BOARD_W, "order": res, "lines": lines, "size": size}
