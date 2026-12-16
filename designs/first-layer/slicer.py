"""A tiny slicer: glyph outlines -> the toolpaths an FDM printer would lay for one layer of them.

For every letter: the outline (from the font, flattened), a signed distance field on a fine raster, the walls as
iso-lines of that field (outer wall first, then the inner wall), and solid infill as 45 degree lines spaced one
extrusion width apart, linked end to end into zig-zags the way a slicer links them. Units are px of the banner.
"""
import math

import numpy as np
from fontTools.pens.basePen import BasePen
from scipy import ndimage

import nptext

R = 4                      # raster cells per px for the distance field


class FlatPen(BasePen):
    """Collects a glyph's contours as polylines (curves flattened), in font units."""

    def __init__(self, glyphset, step):
        super().__init__(glyphset)
        self.contours, self.cur, self.step = [], None, step

    def _moveTo(self, p):
        self.cur = [p]

    def _lineTo(self, p):
        self.cur.append(p)

    def _curveToOne(self, p1, p2, p3):
        p0 = self.cur[-1]
        n = max(2, int(math.dist(p0, p1) + math.dist(p1, p2) + math.dist(p2, p3)) // self.step)
        for i in range(1, n + 1):
            t = i / n
            a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
            self.cur.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))

    def _qCurveToOne(self, p1, p2):
        p0 = self.cur[-1]
        n = max(2, int(math.dist(p0, p1) + math.dist(p1, p2)) // self.step)
        for i in range(1, n + 1):
            t = i / n
            a, b, c = (1 - t) ** 2, 2 * (1 - t) * t, t * t
            self.cur.append((a * p0[0] + b * p1[0] + c * p2[0], a * p0[1] + b * p1[1] + c * p2[1]))

    def _closePath(self):
        if self.cur and len(self.cur) > 2:
            self.contours.append(self.cur)
        self.cur = None

    _endPath = _closePath


def glyph_outlines(font, text, size, x0, base, variations=None):
    """[(cluster, [contour as (N, 2) px array, y down])] for each inked glyph of `text`, and the advance."""
    buf, tt, upem = nptext._shape(font, text, variations)
    gs, order = tt.getGlyphSet(), tt.getGlyphOrder()
    k = size / upem
    x, out = x0, []
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        pen = FlatPen(gs, step=max(4, upem // 250))
        gs[order[info.codepoint]].draw(pen)
        cs = []
        for c in pen.contours:
            a = np.array(c, float)
            cs.append(np.column_stack([x + (a[:, 0] + pos.x_offset) * k, base - (a[:, 1] + pos.y_offset) * k]))
        if cs:
            out.append((info.cluster, cs))
        x += pos.x_advance * k
    return out, x - x0


def area(p):
    x, y = p[:, 0], p[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def winding(contours, x0, y0, w, h):
    """Winding number of every raster cell centre (non-zero fill: variable fonts keep overlapping and even
    self-intersecting contours, which an even-odd polygon fill would punch holes into)."""
    acc = np.zeros((h, w + 1), np.int32)
    for c in contours:
        a = (c - [x0, y0]) * R
        b = np.roll(a, -1, axis=0)
        for (xa, ya), (xb, yb) in zip(a, b):
            if ya == yb:
                continue
            s = 1 if yb > ya else -1
            lo, hi = (ya, yb) if ya < yb else (yb, ya)
            r0, r1 = int(math.ceil(lo - 0.5)), int(math.ceil(hi - 0.5))
            if r1 <= r0:
                continue
            rows = np.arange(max(r0, 0), min(r1, h))
            if not len(rows):
                continue
            yc = rows + 0.5
            xc = xa + (yc - ya) * (xb - xa) / (yb - ya)
            cols = np.clip(np.ceil(xc - 0.5).astype(int), 0, w)
            np.add.at(acc, (rows, cols), s)
    return np.cumsum(acc, axis=1)[:, :w]


class Field:
    """Signed distance (px, positive inside) to a glyph's outline, on a raster R cells per px."""

    def __init__(self, contours, margin=4.0):
        allp = np.vstack(contours)
        self.x0, self.y0 = allp[:, 0].min() - margin, allp[:, 1].min() - margin
        w = int(math.ceil((allp[:, 0].max() + margin - self.x0) * R))
        h = int(math.ceil((allp[:, 1].max() + margin - self.y0) * R))
        inside = winding(contours, self.x0, self.y0, w, h) != 0
        din = ndimage.distance_transform_edt(inside)
        dout = ndimage.distance_transform_edt(~inside)
        self.f = np.where(inside, din - 0.5, -(dout - 0.5)) / R
        self.inside = inside

    def at(self, xs, ys):
        rows = (np.asarray(ys) - self.y0) * R - 0.5
        cols = (np.asarray(xs) - self.x0) * R - 0.5
        return ndimage.map_coordinates(self.f, [rows, cols], order=1, mode="constant", cval=-99.0)

    def to_px(self, rc):
        return np.column_stack([self.x0 + (rc[:, 1] + 0.5) / R, self.y0 + (rc[:, 0] + 0.5) / R])


# Marching squares: corner bits tl=8 tr=4 br=2 bl=1; edges T R B L.
_CASES = {1: [("L", "B")], 2: [("B", "R")], 3: [("L", "R")], 4: [("T", "R")], 6: [("T", "B")], 7: [("T", "L")],
          8: [("T", "L")], 9: [("T", "B")], 11: [("T", "R")], 12: [("L", "R")], 13: [("B", "R")], 14: [("L", "B")]}


def iso_lines(F, level):
    """Closed iso-lines of F at `level`, as (N, 2) arrays of (row, col)."""
    F = np.pad(F, 1, constant_values=-1e9)
    A = F >= level
    case = (A[:-1, :-1] * 8 + A[:-1, 1:] * 4 + A[1:, 1:] * 2 + A[1:, :-1] * 1).astype(np.int8)
    rows, cols = np.nonzero((case > 0) & (case < 15))

    def edge(i, j, e):
        if e == "T":
            a, b = F[i, j], F[i, j + 1]
            return ("h", i, j), (i, j + (level - a) / (b - a))
        if e == "B":
            a, b = F[i + 1, j], F[i + 1, j + 1]
            return ("h", i + 1, j), (i + 1, j + (level - a) / (b - a))
        if e == "L":
            a, b = F[i, j], F[i + 1, j]
            return ("v", i, j), (i + (level - a) / (b - a), j)
        a, b = F[i, j + 1], F[i + 1, j + 1]
        return ("v", i, j + 1), (i + (level - a) / (b - a), j + 1)

    segs, pos = [], {}
    for i, j in zip(rows.tolist(), cols.tolist()):
        c = int(case[i, j])
        if c in (5, 10):
            centre = (F[i, j] + F[i, j + 1] + F[i + 1, j] + F[i + 1, j + 1]) / 4 >= level
            if c == 5:
                pairs = [("T", "L"), ("B", "R")] if centre else [("T", "R"), ("L", "B")]
            else:
                pairs = [("T", "R"), ("L", "B")] if centre else [("T", "L"), ("B", "R")]
        else:
            pairs = _CASES[c]
        for ea, eb in pairs:
            ka, pa = edge(i, j, ea)
            kb, pb = edge(i, j, eb)
            pos[ka], pos[kb] = pa, pb
            segs.append((ka, kb))
    nb = {}
    for a, b in segs:
        nb.setdefault(a, []).append(b)
        nb.setdefault(b, []).append(a)
    seen, loops = set(), []
    for start in nb:
        if start in seen:
            continue
        loop, prev, cur = [start], None, start
        seen.add(start)
        while True:
            nxt = [n for n in nb[cur] if n != prev]
            nxt = [n for n in nxt if n not in seen] or [n for n in nxt if n == start]
            if not nxt or nxt[0] == start:
                break
            prev, cur = cur, nxt[0]
            seen.add(cur)
            loop.append(cur)
        if len(loop) > 3:
            loops.append(np.array([pos[k] for k in loop], float) - 1.0)
    return loops


def rdp(p, eps):
    """Douglas-Peucker simplification of an open polyline."""
    if len(p) < 3:
        return p
    keep = np.zeros(len(p), bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(p) - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        d = p[b] - p[a]
        L = math.hypot(*d)
        seg = p[a + 1:b] - p[a]
        dist = np.abs(seg[:, 0] * d[1] - seg[:, 1] * d[0]) / L if L > 1e-9 else np.hypot(seg[:, 0], seg[:, 1])
        k = int(np.argmax(dist))
        if dist[k] > eps:
            keep[a + 1 + k] = True
            stack += [(a, a + 1 + k), (a + 1 + k, b)]
    return p[keep]


def loop_simplify(p, eps):
    """Simplify a closed loop (first point not repeated)."""
    k = int(np.argmax(np.hypot(*(p - p[0]).T)))
    a = rdp(np.vstack([p[:k + 1]]), eps)
    b = rdp(np.vstack([p[k:], p[:1]]), eps)
    return np.vstack([a, b[1:-1]])


def length(p):
    return float(np.hypot(*np.diff(p, axis=0).T).sum()) if len(p) > 1 else 0.0


def walls(field, w, n):
    """Wall loops, outer first: for k < n, iso-lines at (k + 0.5) w. [(k, loop px array, counter-clockwise)]."""
    out = []
    for k in range(n):
        for rc in iso_lines(field.f, (k + 0.5) * w):
            p = loop_simplify(field.to_px(rc), 0.18)
            if len(p) < 4 or length(np.vstack([p, p[:1]])) < 2.2 * w:
                continue
            if area(p) > 0:          # y down: positive shoelace = clockwise on screen; run them all one way
                p = p[::-1]
            out.append((k, p))
    return out


def infill(field, w, n, angle=45.0, overlap=0.18):
    """Solid infill lines (centre lines) at `angle` degrees, one width apart, inside the innermost wall.
    Returns [(line index, s0, s1, u, nvec, c)] where points are nvec * c + u * s."""
    thr = n * w + 0.5 * w - overlap * w
    a = math.radians(angle)
    u = np.array([math.cos(a), -math.sin(a)])         # along the line, on screen (y down)
    nv = np.array([math.sin(a), math.cos(a)])
    h, wd = field.f.shape
    corners = np.array([[field.x0, field.y0], [field.x0 + wd / R, field.y0], [field.x0, field.y0 + h / R],
                        [field.x0 + wd / R, field.y0 + h / R]])
    cs, ss = corners @ nv, corners @ u
    k0 = math.floor(cs.min() / w)
    k1 = math.ceil(cs.max() / w)
    step = 0.2
    s = np.arange(ss.min(), ss.max() + step, step)
    segs = []
    for k in range(k0, k1 + 1):
        c = k * w + 0.5 * w
        pts = nv[None, :] * c + u[None, :] * s[:, None]
        v = field.at(pts[:, 0], pts[:, 1]) - thr
        ins = v >= 0
        if not ins.any():
            continue
        d = np.diff(ins.astype(np.int8))
        starts = list(np.nonzero(d == 1)[0] + 1)
        ends = list(np.nonzero(d == -1)[0])
        if ins[0]:
            starts = [0] + starts
        if ins[-1]:
            ends = ends + [len(s) - 1]
        for i0, i1 in zip(starts, ends):
            def cross(i, j):
                if 0 <= j < len(s) and v[i] != v[j]:
                    return s[i] + (s[j] - s[i]) * (v[i] / (v[i] - v[j]))
                return s[i]
            a0, a1 = cross(i0, i0 - 1), cross(i1, i1 + 1)
            if a1 - a0 >= 0.35 * w:
                segs.append((k, a0, a1))
    return segs, u, nv, thr


def link_infill(field, segs, u, nv, w, thr, start):
    """Link infill lines into zig-zags: after one line, step to the overlapping line next to it, as long as the
    connecting move stays inside. Returns a list of polylines (px), ordered from `start` by nearest neighbour."""
    def P(k, s):
        c = k * w + 0.5 * w
        return nv * c + u * s
    by_k = {}
    for i, (k, a0, a1) in enumerate(segs):
        by_k.setdefault(k, []).append(i)
    left = set(range(len(segs)))
    chains = []
    pos = np.array(start, float)
    while left:
        # The nearest free line end.
        best = min(((math.dist(pos, P(segs[i][0], segs[i][1 + e])), i, e) for i in left for e in (0, 1)))
        _, i, e = best
        k = segs[i][0]
        chain = []
        direction = None
        while True:
            left.discard(i)
            k, a0, a1 = segs[i]
            s_from, s_to = (a0, a1) if e == 0 else (a1, a0)
            chain += [P(k, s_from), P(k, s_to)]
            nxt = None
            for dk in ([direction] if direction else [1, -1]):
                cands = [j for j in by_k.get(k + dk, []) if j in left
                         and min(a1, segs[j][2]) - max(a0, segs[j][1]) > -0.6 * w]
                best_j = None
                for j in cands:
                    _, b0, b1 = segs[j]
                    end_s = b1 if e == 0 else b0       # zig-zag: continue from the same side
                    if abs(end_s - s_to) > 2.6 * w:
                        continue
                    q = P(k + dk, end_s)
                    mid = (chain[-1] + q) / 2
                    if field.at([mid[0]], [mid[1]])[0] < thr - 0.55 * w:
                        continue
                    dd = abs(end_s - s_to)
                    if best_j is None or dd < best_j[0]:
                        best_j = (dd, j)
                if best_j:
                    nxt = (dk, best_j[1])
                    break
            if not nxt:
                break
            direction, i = nxt
            e = 1 - e
        pts = np.array(chain)
        keep = [0] + [m for m in range(1, len(pts)) if math.dist(pts[m], pts[m - 1]) > 1e-6]
        chains.append(pts[keep])
        pos = pts[-1]
    return chains
