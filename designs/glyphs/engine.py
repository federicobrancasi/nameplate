"""Ray-marched 3D letters, drawn with monospace glyphs.

Letters are extrusions of real font outlines (2D signed distance fields). Rays are marched per
sub-cell sample; every sample gets a luminance and a class. Cells of the character grid are then
matched to the glyph whose shape best fits the samples under it (shape vectors after Alex Harri,
with directional contrast so edges stay crisp).
"""
import math, os, warnings
import numpy as np
from scipy import ndimage as ndi
from PIL import Image, ImageDraw, ImageFont

# numpy + Apple Accelerate raise spurious floating-point warnings inside matmul.
warnings.filterwarnings('ignore', category=RuntimeWarning)
np.seterr(all='ignore')


# ---------- letters ----------

def letter_sdf(font_path, ch, cap, scale=4.0, axes=None, ref='H', smooth=1.6):
    """2D signed distance (negative inside) of one glyph, cap height `cap` world units."""
    def mk(sz):
        f = ImageFont.truetype(font_path, sz)
        if axes:
            f.set_variation_by_axes(axes)
        return f
    f0 = mk(400)
    bb = f0.getbbox(ref)
    size = 400 * cap / (bb[3] - bb[1])
    f = mk(int(round(size * scale)))
    l, t, r, b = f.getbbox(ch)
    rb = f.getbbox(ref)
    pad = int(40 * scale)
    up = max(0, rb[1] - t)     # accents above the cap height (É, Å, Ü …)
    down = max(0, b - rb[3])   # descenders below the baseline (Q, Ç …)
    img = Image.new('L', (r - l + 2 * pad, (rb[3] - rb[1]) + 2 * pad + 40 + up + down), 0)
    # Align every letter on the reference cap box so baselines agree.
    ImageDraw.Draw(img).text((pad - l, pad + up - rb[1]), ch, font=f, fill=255)
    a = np.asarray(img, np.float32) / 255
    m = a > 0.5
    d = ndi.distance_transform_edt(~m) - ndi.distance_transform_edt(m)
    # a light blur smooths the staircase of the distance transform, so bevel normals are clean
    d = ndi.gaussian_filter(d, smooth) / scale
    w = (r - l) / scale
    h = (rb[3] - rb[1]) / scale
    adv = f.getlength(ch) / scale
    return dict(sdf=d.astype(np.float32), scale=scale, w=w, h=h, adv=adv,
                ox=pad / scale + w / 2, oy=(pad + up) / scale + h / 2,
                ry=h / 2 + max(up, down) / scale)


def sdf2(L, x, y):
    s = L['scale']
    px = (x + L['ox']) * s
    py = (y + L['oy']) * s
    Hh, Ww = L['sdf'].shape
    cx = np.clip(px, 0, Ww - 1)
    cy = np.clip(py, 0, Hh - 1)
    d = ndi.map_coordinates(L['sdf'], [cy, cx], order=1, mode='nearest')
    return d + np.hypot(px - cx, py - cy) / s


class Letter:
    """A glyph extruded to `depth`, with a chisel bevel (`bevel_w` wide, `bevel_h` high) or a round edge."""
    def __init__(self, L, depth, bevel_w=0.0, bevel_h=0.0, round_r=0.0):
        self.L, self.depth, self.bw, self.bh, self.rr = L, depth, bevel_w, bevel_h, round_r
        self.slope = math.sqrt(1 + (bevel_h / bevel_w) ** 2) if bevel_w else 1.0
        self.rad = math.sqrt((L['w'] / 2) ** 2 + L['ry'] ** 2 + (depth / 2 + bevel_h) ** 2) + 2
        self.c = np.zeros(3)
        self.R = np.eye(3)   # object -> world

    def sdf_obj(self, q):
        x, y, z = q[:, 0], q[:, 1], q[:, 2]
        d2 = sdf2(self.L, x, y)
        if self.bw:
            zlim = self.depth / 2 + self.bh * np.clip(-d2 / self.bw, 0, 1)
            return np.maximum(d2, (np.abs(z) - zlim) / self.slope)
        r = self.rr
        wx = d2 + r
        wy = np.abs(z) - self.depth / 2 + r
        return np.minimum(np.maximum(wx, wy), 0) + np.hypot(np.maximum(wx, 0), np.maximum(wy, 0)) - r


def rot_x(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def rot_y(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])


def rot_z(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


class Scene:
    """Letters plus an optional back wall (plane z = wall_z, facing the camera)."""
    def __init__(self, letters, wall_z=None):
        self.letters = letters
        self.wall_z = wall_z
        self.near = 6.0

    def sdf(self, P, with_id=False):
        n = P.shape[0]
        best = np.full(n, np.inf, np.float64)
        who = np.full(n, -1, np.int16)
        for k, Lt in enumerate(self.letters):
            q = (P - Lt.c) @ Lt.R
            r = np.sqrt((q * q).sum(1))
            d = r - Lt.rad
            near = d < self.near
            if near.any():
                d[near] = Lt.sdf_obj(q[near])
            u = d < best
            best[u] = d[u]
            who[u] = k
        if self.wall_z is not None:
            dw = self.wall_z - P[:, 2]
            u = dw < best
            best[u] = dw[u]
            who[u] = -2
        return (best, who) if with_id else best

    def normal(self, P, who):
        e = 1.0
        N = np.zeros_like(P)
        for k, Lt in enumerate(self.letters):
            m = who == k
            if not m.any():
                continue
            q = (P[m] - Lt.c) @ Lt.R
            g = np.stack([
                Lt.sdf_obj(q + [e, 0, 0]) - Lt.sdf_obj(q - [e, 0, 0]),
                Lt.sdf_obj(q + [0, e, 0]) - Lt.sdf_obj(q - [0, e, 0]),
                Lt.sdf_obj(q + [0, 0, e]) - Lt.sdf_obj(q - [0, 0, e]),
            ], 1)
            g /= np.linalg.norm(g, axis=1, keepdims=True) + 1e-9
            N[m] = g @ Lt.R.T
            # object-space |nz| tells front/back faces from side walls
        N[who == -2] = [0, 0, -1]
        return N

    def obj_normal_z(self, P, who):
        """|n_z| in each letter's own frame: ~1 on faces, ~0 on side walls."""
        out = np.zeros(P.shape[0])
        e = 1.0
        for k, Lt in enumerate(self.letters):
            m = who == k
            if not m.any():
                continue
            q = (P[m] - Lt.c) @ Lt.R
            gx = Lt.sdf_obj(q + [e, 0, 0]) - Lt.sdf_obj(q - [e, 0, 0])
            gy = Lt.sdf_obj(q + [0, e, 0]) - Lt.sdf_obj(q - [0, e, 0])
            gz = Lt.sdf_obj(q + [0, 0, e]) - Lt.sdf_obj(q - [0, 0, e])
            out[m] = np.abs(gz) / (np.sqrt(gx * gx + gy * gy + gz * gz) + 1e-9)
        return out

    def march(self, O, D, t0, tmax, steps=96, eps=0.2):
        n = D.shape[0]
        t = np.array(t0, np.float64) * np.ones(n)
        hit = np.zeros(n, bool)
        alive = np.ones(n, bool)
        idx = np.arange(n)
        for _ in range(steps):
            a = idx[alive]
            if a.size == 0:
                break
            P = O[a] + D[a] * t[a, None]
            d = self.sdf(P)
            h = d < eps
            hit[a[h]] = True
            alive[a[h]] = False
            t[a[~h]] += d[~h] * 0.9
            far = t > tmax
            alive &= ~far
        return t, hit

    def soft_shadow(self, P, Ldir_fn, k=10.0, steps=40, tmax=900.0):
        """Penumbra factor in [0,1] towards a point light. Ldir_fn(P) -> (unit dirs, distances)."""
        L, dist = Ldir_fn(P)
        self.near = 70.0   # exact distances near letters, or bounding spheres make false penumbrae
        n = P.shape[0]
        res = np.ones(n)
        t = np.full(n, 1.5)
        alive = np.ones(n, bool)
        idx = np.arange(n)
        lim = np.minimum(dist, tmax)
        for _ in range(steps):
            a = idx[alive]
            if a.size == 0:
                break
            Q = P[a] + L[a] * t[a, None]
            d = self.sdf_letters(Q)
            res[a] = np.minimum(res[a], np.clip(k * d / t[a], 0, 1))
            t[a] += np.clip(d, 1.0, 40.0)
            alive[a] = (t[a] < lim[a]) & (d > 0.05)
        self.near = 6.0
        return np.clip(res, 0, 1)

    def sdf_letters(self, P):
        wz = self.wall_z
        self.wall_z = None
        d = self.sdf(P)
        self.wall_z = wz
        return d

    def ao(self, P, N, step=6.0, n=5):
        self.near = 70.0
        occ = np.zeros(P.shape[0])
        w = 1.0
        for i in range(1, n + 1):
            h = step * i
            d = self.sdf_letters(P + N * h)
            occ += w * np.clip(h - d, 0, None) / h
            w *= 0.6
        self.near = 6.0
        return np.clip(1 - 0.55 * occ, 0, 1)


# ---------- glyph matching ----------

def shape_vectors(font_path, chars, weight, line, scale=160, gx=2, gy=3, base_em=None):
    """Coverage of each glyph in each of the gx x gy regions of a cell (0.6 em wide, `line` em tall)."""
    f = ImageFont.truetype(font_path, scale)
    try:
        f.set_variation_by_axes([weight])
    except Exception:
        pass
    cw, ch = int(round(0.6 * scale)), int(round(line * scale))
    base = (base_em if base_em is not None else (line - 1.32) / 2 + 1.02) * scale
    vecs, cov = [], []
    for c in chars:
        img = Image.new('L', (cw, ch), 0)
        ImageDraw.Draw(img).text((0, base), c, fill=255, font=f, anchor='ls')
        a = np.asarray(img, np.float32) / 255
        v = [a[j * ch // gy:(j + 1) * ch // gy, i * cw // gx:(i + 1) * cw // gx].mean() for j in range(gy) for i in range(gx)]
        vecs.append(v)
        cov.append(a.mean())
    return np.array(vecs), np.array(cov)


def cell_regions(img, rows, cols, gx=2, gy=3):
    """(rows*sy, cols*sx) samples -> (rows, cols, gy, gx) region means."""
    H, W = img.shape
    sy, sx = H // rows, W // cols
    a = img.reshape(rows, gy, sy // gy, cols, gx, sx // gx).mean(axis=(2, 5))
    return a.transpose(0, 2, 1, 3)


def directional_contrast(R, k=2.2):
    """Darken each region whose outside neighbour (across the cell edge) is brighter: crisper edges."""
    rows, cols, gy, gx = R.shape
    P = np.pad(R, ((1, 1), (1, 1), (0, 0), (0, 0)), mode='edge')
    ext = np.zeros_like(R)
    for j in range(gy):
        for i in range(gx):
            e = np.zeros((rows, cols))
            if i == 0:
                e = np.maximum(e, P[1:-1, :-2, j, gx - 1])
            if i == gx - 1:
                e = np.maximum(e, P[1:-1, 2:, j, 0])
            if j == 0:
                e = np.maximum(e, P[:-2, 1:-1, gy - 1, i])
            if j == gy - 1:
                e = np.maximum(e, P[2:, 1:-1, 0, i])
            ext[..., j, i] = e
    m = np.maximum(R, ext) + 1e-6
    return m * (R / m) ** k


class Matcher:
    """Glyph choice per cell: shape vectors at silhouettes and creases, a density ramp on smooth faces."""
    def __init__(self, font_path, chars, ramp, weight=500, line=1.2, contrast=1.6, dir_k=2.0):
        v, cov = shape_vectors(font_path, chars, weight, line)
        self.chars = list(chars)
        self.scale = v.max(axis=0)
        self.v = v / self.scale
        self.cov = cov
        self.ramp_idx = np.array([self.chars.index(c) for c in ramp])
        rc = cov[self.ramp_idx]
        self.ramp_cov = rc / rc.max()
        self.contrast, self.dir_k = contrast, dir_k
        self.space = self.chars.index(' ')

    def shape(self, R):
        rows, cols = R.shape[:2]
        if self.dir_k:
            R = directional_contrast(R, self.dir_k)
        v = R.reshape(rows * cols, -1)
        mx = v.max(axis=1, keepdims=True) + 1e-6
        vc = (v / mx) ** self.contrast * mx
        d = ((vc[:, None, :] - self.v[None]) ** 2).sum(-1)
        return d.argmin(1).reshape(rows, cols)

    def ramp(self, mean):
        r = np.abs(mean[..., None] - self.ramp_cov).argmin(-1)
        return self.ramp_idx[r]

    def __call__(self, R, occ, crease=0.4, edge_lo=0.03, edge_hi=0.97):
        mean = R.mean((2, 3))
        rng = R.max((2, 3)) - R.min((2, 3))
        shp = self.shape(R)
        rmp = self.ramp(mean / np.maximum(occ, 0.5))
        use_shape = ((occ > edge_lo) & (occ < edge_hi)) | (rng > crease)
        idx = np.where(use_shape, shp, rmp)
        idx = np.where(occ <= edge_lo, self.space, idx)
        return idx
