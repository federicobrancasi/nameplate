"""Pen strokes for a script font: where a hand would move the pen to write each glyph.

The glyph outlines (HarfBuzz shaping, fontTools) are filled at high resolution, thinned to a one-pixel
skeleton (Zhang-Suen), turned into a graph of strokes and walked the way a pen goes: from the left-most
loose end, always taking the branch that turns least, lifting the pen only when a branch ends. Every
stroke comes back as a polyline in SVG units with the ink's half-width along it, so the banner can reveal
the filled glyph through a mask of round-capped strokes drawn in that order.
"""
import math

import numpy as np
import uharfbuzz as hb
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont
from scipy import ndimage

RES = 6.0  # raster pixels per SVG unit


class _Flatten(BasePen):
    """Outline -> closed polylines (curves sampled finely enough for the raster)."""

    def __init__(self, glyphset, step):
        super().__init__(glyphset)
        self.step = step
        self.contours, self.cur = [], []

    def _moveTo(self, p):
        self.cur = [p]

    def _lineTo(self, p):
        self.cur.append(p)

    def _sample(self, pts, f):
        p0 = self.cur[-1]
        span = sum(math.dist(a, b) for a, b in zip([p0] + list(pts), pts))
        n = max(2, int(span / self.step))
        for i in range(1, n + 1):
            self.cur.append(f(i / n))

    def _qCurveToOne(self, p1, p2):
        p0 = self.cur[-1]
        self._sample([p1, p2], lambda t: ((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
                                          (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]))

    def _curveToOne(self, p1, p2, p3):
        p0 = self.cur[-1]

        def f(t):
            a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
            return (a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1])
        self._sample([p1, p2, p3], f)

    def _closePath(self):
        if len(self.cur) > 2:
            self.contours.append(self.cur)
        self.cur = []

    _endPath = _closePath


_FONTS = {}


def _font(path):
    if path not in _FONTS:
        blob = hb.Blob.from_file_path(path)
        face = hb.Face(blob)
        _FONTS[path] = (hb.Font(face), face.upem, TTFont(path))
    return _FONTS[path]


def shape(path, text, size, features=None):
    """Glyphs of `text` at `size` px: ([(glyph_name, x, y, cluster)], advance width). y down, baseline 0."""
    font, upem, tt = _font(path)
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, features or {"kern": True, "liga": True, "calt": True})
    order = tt.getGlyphOrder()
    scale = size / upem
    x, out = 0.0, []
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        out.append((order[info.codepoint], x + pos.x_offset * scale, -pos.y_offset * scale, info.cluster))
        x += pos.x_advance * scale
    return out, x


def glyph_polys(path, gname, size, x, y):
    font, upem, tt = _font(path)
    scale = size / upem
    gs = tt.getGlyphSet()
    pen = _Flatten(gs, step=0.25 / scale)
    gs[gname].draw(pen)
    return [np.array([(x + px * scale, y - py * scale) for px, py in c]) for c in pen.contours]


def fill_nonzero(polys, x0, y0, w, h, res):
    """Nonzero-winding fill of closed polylines on a w x h raster whose pixel (0, 0) is at (x0, y0)."""
    img = np.zeros((h, w), bool)
    segs = []
    for c in polys:
        p = (c - [x0, y0]) * res
        segs.append(np.stack([p, np.roll(p, -1, axis=0)], axis=1))
    if not segs:
        return img
    s = np.concatenate(segs)
    ax, ay, bx, by = s[:, 0, 0], s[:, 0, 1], s[:, 1, 0], s[:, 1, 1]
    for row in range(h):
        yc = row + 0.5
        up = (ay <= yc) & (by > yc)
        dn = (by <= yc) & (ay > yc)
        m = up | dn
        if not m.any():
            continue
        t = (yc - ay[m]) / (by[m] - ay[m])
        xs = ax[m] + t * (bx[m] - ax[m])
        wn = np.where(up[m], 1, -1)
        o = np.argsort(xs)
        xs, wn = xs[o], np.cumsum(wn[o])
        for i in range(len(xs) - 1):
            if wn[i] != 0:
                a, b = int(math.ceil(xs[i] - 0.5)), int(math.floor(xs[i + 1] - 0.5))
                if b >= a:
                    img[row, max(a, 0):min(b + 1, w)] = True
    return img


def thin(img):
    """Zhang-Suen thinning to an 8-connected one-pixel skeleton."""
    im = img.astype(np.uint8)
    while True:
        changed = False
        for step in (0, 1):
            P = np.pad(im, 1)
            p2, p3, p4, p5 = P[:-2, 1:-1], P[:-2, 2:], P[1:-1, 2:], P[2:, 2:]
            p6, p7, p8, p9 = P[2:, 1:-1], P[2:, :-2], P[1:-1, :-2], P[:-2, :-2]
            seq = [p2, p3, p4, p5, p6, p7, p8, p9, p2]
            B = sum(s.astype(np.int16) for s in seq[:8])
            A = sum(((seq[i] == 0) & (seq[i + 1] == 1)).astype(np.int16) for i in range(8))
            if step == 0:
                c = (p2 * p4 * p6 == 0) & (p4 * p6 * p8 == 0)
            else:
                c = (p2 * p4 * p8 == 0) & (p2 * p6 * p8 == 0)
            m = (im == 1) & (B >= 2) & (B <= 6) & (A == 1) & c
            if m.any():
                im[m] = 0
                changed = True
        if not changed:
            return im.astype(bool)


_N8 = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def _pixel_graph(sk):
    pts = set(zip(*np.nonzero(sk)))
    adj = {p: set() for p in pts}
    for (r, c) in pts:
        for dr, dc in _N8:
            q = (r + dr, c + dc)
            if q in pts:
                adj[(r, c)].add(q)
    # drop a diagonal link when a pixel 4-adjacent to both ends already joins them (staircase corners)
    for p in pts:
        for q in list(adj[p]):
            if abs(p[0] - q[0]) == 1 and abs(p[1] - q[1]) == 1:
                a, b = (p[0], q[1]), (q[0], p[1])
                if a in pts or b in pts:
                    adj[p].discard(q)
                    adj[q].discard(p)
    return adj


def _chains(adj):
    """Split the pixel graph into chains between nodes (pixels whose degree isn't 2), plus pure loops."""
    nodes = {p for p, n in adj.items() if len(n) != 2}
    seen_edges, chains = set(), []
    for n in nodes:
        for q in adj[n]:
            if (n, q) in seen_edges:
                continue
            path, prev, cur = [n], n, q
            seen_edges.add((n, q))
            while True:
                path.append(cur)
                if cur in nodes:
                    seen_edges.add((cur, prev))
                    break
                nxt = [x for x in adj[cur] if x != prev]
                if not nxt:
                    break
                seen_edges.add((cur, nxt[0]))
                seen_edges.add((nxt[0], cur))
                prev, cur = cur, nxt[0]
            chains.append(path)
    on_chain = {p for ch in chains for p in ch}
    for p in sorted(adj):
        if p in on_chain or p in nodes:
            continue
        loop, prev, cur = [p], None, p
        while True:
            nxt = [x for x in adj[cur] if x != prev and x not in loop[1:]]
            if not nxt:
                break
            prev, cur = cur, nxt[0]
            if cur == p:
                loop.append(p)
                break
            loop.append(cur)
        on_chain.update(loop)
        if len(loop) > 3:
            chains.append(loop)
    return chains


def _smooth(pts, n=2):
    pts = np.asarray(pts, float)
    if len(pts) < 5:
        return pts
    k = np.ones(5) / 5
    out = pts.copy()
    for _ in range(n):
        pad = np.concatenate([[out[0]] * 2, out, [out[-1]] * 2])
        out = np.stack([np.convolve(pad[:, i], k, mode="valid") for i in range(2)], axis=1)
        out[0], out[-1] = pts[0], pts[-1]
    return out


def _simplify(pts, eps):
    if len(pts) < 3:
        return pts
    a, b = pts[0], pts[-1]
    ab = b - a
    L = np.hypot(*ab)
    if L < 1e-9:
        d = np.hypot(*(pts - a).T)
    else:
        d = np.abs(ab[0] * (pts[:, 1] - a[1]) - ab[1] * (pts[:, 0] - a[0])) / L
    i = int(np.argmax(d))
    if d[i] > eps:
        return np.concatenate([_simplify(pts[: i + 1], eps)[:-1], _simplify(pts[i:], eps)])
    return np.array([a, b])


def glyph_strokes(polys, res=RES):
    """Pen strokes for one glyph: [{"pts": (n, 2) SVG coords in writing order, "hw": half-widths, "dot": bool}]."""
    if not polys:
        return []
    allp = np.concatenate(polys)
    x0, y0 = allp.min(0) - 2
    x1, y1 = allp.max(0) + 2
    w, h = int((x1 - x0) * res) + 1, int((y1 - y0) * res) + 1
    img = fill_nonzero(polys, x0, y0, w, h, res)
    dist = ndimage.distance_transform_edt(img)
    lab, ncomp = ndimage.label(img, structure=np.ones((3, 3)))
    comps = []
    for k in range(1, ncomp + 1):
        m = lab == k
        area = m.sum() / res ** 2
        if area < 0.5:
            continue
        rows, cols = np.nonzero(m)
        comps.append((k, area, cols.min()))
    out = []
    for k, area, cmin in sorted(comps, key=lambda c: c[2]):
        m = lab == k
        dmax = dist[m].max()
        rr, cc = np.nonzero(m)
        bw, bh = (cc.max() - cc.min()) / res, (rr.max() - rr.min()) / res
        if max(bw, bh) < 2.6 * dmax / res + 1.0:  # a dot (of i or j) or a tiny blob: one dab
            cy, cx = rr.mean() + 0.5, cc.mean() + 0.5
            out.append({"pts": np.array([[x0 + cx / res, y0 + cy / res]] * 2), "hw": np.array([max(bw, bh) / 2 + 0.3] * 2),
                        "dot": True, "area": area})
            continue
        sk = thin(m)
        adj = _pixel_graph(sk)
        chains = _chains(adj)
        chains = _prune(chains, dist)
        for s in _walk(chains):
            px = np.array([[c + 0.5, r + 0.5] for r, c in s], float)
            hw = np.array([dist[r, c] for r, c in s]) / res
            pts = _smooth(px) / res + [x0, y0]
            out.append({"pts": pts, "hw": hw, "dot": False, "area": area})
    return out


def _prune(chains, dist, rounds=3):
    """Remove short spurs: chains with a loose end whose length is small next to the ink's width there."""
    for _ in range(rounds):
        deg = {}
        for ch in chains:
            if ch[0] == ch[-1]:
                continue
            for e in (ch[0], ch[-1]):
                deg[e] = deg.get(e, 0) + 1
        keep, removed = [], False
        for ch in chains:
            loose = [e for e in (ch[0], ch[-1]) if deg.get(e, 0) == 1]
            other = [e for e in (ch[0], ch[-1]) if deg.get(e, 0) >= 3]
            if loose and other and ch[0] != ch[-1]:
                if len(ch) < 1.15 * dist[other[0]] + 3:
                    removed = True
                    continue
            keep.append(ch)
        chains = _merge(keep)
        if not removed:
            break
    return chains


def _merge(chains):
    """Join chains that meet at a node of degree 2 into one."""
    while True:
        ends = {}
        for i, ch in enumerate(chains):
            if ch[0] == ch[-1] and len(ch) > 2:
                continue
            ends.setdefault(ch[0], []).append(i)
            ends.setdefault(ch[-1], []).append(i)
        done = True
        for node, idx in ends.items():
            if len(idx) == 2 and idx[0] != idx[1]:
                a, b = chains[idx[0]], chains[idx[1]]
                if a[-1] != node:
                    a = a[::-1]
                if b[0] != node:
                    b = b[::-1]
                new = a + b[1:]
                chains = [c for j, c in enumerate(chains) if j not in idx] + [new]
                done = False
                break
        if done:
            return chains


def _dir(ch, at_start, n=8):
    """Unit vector pointing into the chain from its start (or from its end, if not at_start)."""
    seg = ch[: n + 1] if at_start else ch[::-1][: n + 1]
    a, b = np.array(seg[0], float), np.array(seg[-1], float)
    v = b - a
    L = np.hypot(*v)
    return v / L if L else v


def _walk(chains):
    """Order the chains the way a pen would write them; each comes back oriented in writing direction."""
    left = list(range(len(chains)))
    deg = {}
    for ch in chains:
        for e in (ch[0], ch[-1]):
            deg[e] = deg.get(e, 0) + 1
    strokes = []
    cur, heading = None, None
    while left:
        if cur is None:
            # pen down: the left-most loose end (or the left-most point of what is left)
            best = None
            for i in left:
                ch = chains[i]
                for rev in (False, True):
                    e = ch[-1] if rev else ch[0]
                    loose = deg.get(e, 0) == 1
                    key = (0 if loose else 1, e[1], -e[0])
                    if best is None or key < best[0]:
                        best = (key, i, rev)
            _, i, rev = best
        else:
            cand = []
            for i in left:
                ch = chains[i]
                for rev in (False, True):
                    e = ch[-1] if rev else ch[0]
                    if e == cur:
                        d = _dir(ch, at_start=False) if rev else _dir(ch, at_start=True)
                        turn = 1 - float(np.dot(d, heading)) if heading is not None else 0
                        cand.append((turn, i, rev))
            if not cand:
                cur = None
                continue
            cand.sort()
            _, i, rev = cand[0]
        ch = chains[i][::-1] if rev else chains[i]
        strokes.append(ch)
        left.remove(i)
        cur = ch[-1]
        heading = -_dir(ch, at_start=False)
    return strokes


def pieces(stroke, max_len=15.0, eps=0.18, spread=1.45):
    """Cut a stroke into pieces, each with its own mask width, so hairlines don't uncover their neighbours.

    A piece ends when it reaches max_len or when the ink under it gets much wider or narrower.
    """
    pts, hw = stroke["pts"], stroke["hw"]
    if stroke["dot"]:
        return [{"pts": pts[:1], "w": float(hw.max()), "len": 0.0, "dot": True}]
    seg = np.hypot(*np.diff(pts, axis=0).T)
    cum = np.concatenate([[0], np.cumsum(seg)])
    if cum[-1] < 1e-6:
        return [{"pts": pts[:1], "w": float(hw.max()), "len": 0.0, "dot": True}]
    hws = np.maximum(ndimage.maximum_filter1d(hw, 5), 0.35)
    out, i0 = [], 0
    while i0 < len(pts) - 1:
        lo = hi = hws[i0]
        i1 = i0 + 1
        while i1 < len(pts) - 1:
            nlo, nhi = min(lo, hws[i1]), max(hi, hws[i1])
            if cum[i1] - cum[i0] >= max_len or nhi > spread * nlo + 0.25:
                break
            lo, hi = nlo, nhi
            i1 += 1
        sub = _simplify(pts[i0: i1 + 1], eps)
        L = float(np.sum(np.hypot(*np.diff(sub, axis=0).T)))
        out.append({"pts": sub, "w": float(hws[max(0, i0 - 1): i1 + 2].max()), "len": L, "dot": False})
        i0 = i1
    return out


class _Record(BasePen):
    """Outline -> [(cmd, [(x, y), ...])] in absolute coordinates (for compact relative path data)."""

    def __init__(self, glyphset, tx):
        super().__init__(glyphset)
        self.tx, self.ops = tx, []

    def _moveTo(self, p):
        self.ops.append(("M", [self.tx(p)]))

    def _lineTo(self, p):
        self.ops.append(("L", [self.tx(p)]))

    def _qCurveToOne(self, p1, p2):
        self.ops.append(("Q", [self.tx(p1), self.tx(p2)]))

    def _curveToOne(self, p1, p2, p3):
        self.ops.append(("C", [self.tx(p1), self.tx(p2), self.tx(p3)]))

    def _closePath(self):
        self.ops.append(("Z", []))

    _endPath = _closePath


def _num(v):
    s = ("%.1f" % v).rstrip("0").rstrip(".")
    if s.startswith("0."):
        s = s[1:]
    elif s.startswith("-0."):
        s = "-" + s[2:]
    return "0" if s in ("", "-0", "-") else s


def _tokens_to_d(tokens):
    """Join path tokens with the fewest spaces: '-' and a '.' after a decimal number need none."""
    out, prev = [], None
    for t in tokens:
        if prev is not None and not t[0].isalpha() and not prev[0].isalpha():
            if not (t[0] == "-" or (t[0] == "." and "." in prev)):
                out.append(" ")
        out.append(t)
        prev = t
    return "".join(out)


def rel_d(ops, nd=1):
    """Compact relative SVG path data from absolute ops, rounded to 0.1 px without drift."""
    q = 10 ** nd
    toks, cx, cy, sx, sy, last = [], 0, 0, 0, 0, None
    for cmd, pts in ops:
        if cmd == "Z":
            toks.append("z")
            cx, cy, last = sx, sy, None
            continue
        ip = [(round(x * q), round(y * q)) for x, y in pts]
        c = cmd.lower()
        if c != last:
            toks.append(c)
        for x, y in ip:
            toks += [_num((x - cx) / q), _num((y - cy) / q)]
        if cmd == "M":
            sx, sy = ip[0]
            last = "l"  # after a moveto, more pairs are linetos
        else:
            last = c
        cx, cy = ip[-1]
    return _tokens_to_d(toks)


def text_d(path, text, size, x=0.0, y=0.0, tracking=0.0, features=None):
    """`text` shaped with HarfBuzz as one compact path (baseline at y). Returns (d, advance)."""
    font, upem, tt = _font(path)
    gl, adv = shape(path, text, size, features)
    gs = tt.getGlyphSet()
    scale = size / upem
    ops = []
    for k, (g, gx, gy, cl) in enumerate(gl):
        ox = x + gx + k * tracking
        pen = _Record(gs, lambda p, ox=ox, oy=y + gy: (ox + p[0] * scale, oy - p[1] * scale))
        gs[g].draw(pen)
        ops += pen.ops
    return rel_d(ops), adv + tracking * max(0, len(gl) - 1)


def glyph_rel_d(path, gname, size, x, y):
    font, upem, tt = _font(path)
    scale = size / upem
    gs = tt.getGlyphSet()
    pen = _Record(gs, lambda p: (x + p[0] * scale, y - p[1] * scale))
    gs[gname].draw(pen)
    return rel_d(pen.ops)


def poly_d(pts):
    """A polyline as compact relative path data."""
    ops = [("M", [tuple(pts[0])])] + [("L", [tuple(p)]) for p in pts[1:]]
    return rel_d(ops)
