"""The black hole, rendered on the CPU with numpy: a Schwarzschild black hole with a thin, turning accretion disk.

    python3 blackhole.py <cache> <frames>     writes <cache>/frames-<theme>/f0000.png ... for both themes

This is the same scene as the original's WebGL ray tracer (scene.json holds its settings), computed so that it needs
no GPU and stays fast:

- A light ray in Schwarzschild space stays in one plane, and its path there depends only on how far from the hole it
  is aimed (its impact parameter b): u = 1/r obeys u'' = -u + 3/2 u^2 (units: Schwarzschild radius 1). So the paths
  are integrated once, for a table of b, and every ray of the image looks its path up. A ray crosses the disk plane
  every half turn; where it crosses inside the disk it picks up light: the direct image of the disk, the far side
  bent over and under the shadow, and the thin rings of the higher orders.
- Only the disk's texture moves (layers of noise that turn at whole numbers of turns per loop, faster inside), so
  where every ray lands, and its Doppler colour, are computed once. Each frame then only evaluates the disk's texture
  on a polar grid and spreads it over the image through a sparse matrix (4 x 4 rays per pixel, folded in).
- Then the same soft bloom (a dual-filter pyramid) and filmic tone curve as the original.
"""
import json
import math
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image
from scipy import sparse

HERE = os.path.dirname(os.path.abspath(__file__))
SCENE = json.load(open(os.path.join(HERE, "scene.json")))
F32 = np.float32
TAU = 2 * math.pi


def config(theme):
    c = {**SCENE["base"], **SCENE.get(theme, {})}
    k = c["res"]
    c["width"], c["height"] = round(c["css"][0] * k), round(c["css"][1] * k)
    c["center"] = [v * k for v in c["center"]]
    c["focal"] *= k
    return c


# ---------------------------------------------------------------- noise (the shader's, in float32)

def fract(x):
    return x - np.floor(x)


def hash33(px, py, pz):
    px, py, pz = fract(px * F32(.1031)), fract(py * F32(.1030)), fract(pz * F32(.0973))
    d = px * (py + F32(33.33)) + py * (px + F32(33.33)) + pz * (pz + F32(33.33))
    px, py, pz = px + d, py + d, pz + d
    hx = fract((px + py) * pz) * F32(2) - F32(1)
    hy = fract((px + px) * py) * F32(2) - F32(1)
    hz = fract((py + px) * px) * F32(2) - F32(1)
    return hx, hy, hz


def gnoise(x, y, z):
    ix, iy, iz = np.floor(x), np.floor(y), np.floor(z)
    fx, fy, fz = x - ix, y - iy, z - iz
    ux = fx * fx * fx * (fx * (fx * F32(6) - F32(15)) + F32(10))
    uy = fy * fy * fy * (fy * (fy * F32(6) - F32(15)) + F32(10))
    uz = fz * fz * fz * (fz * (fz * F32(6) - F32(15)) + F32(10))

    def corner(cx, cy, cz):
        hx, hy, hz = hash33(ix + F32(cx), iy + F32(cy), iz + F32(cz))
        return hx * (fx - F32(cx)) + hy * (fy - F32(cy)) + hz * (fz - F32(cz))

    def mix(a, b, t):
        return a + (b - a) * t

    a, b, c, d = corner(0, 0, 0), corner(1, 0, 0), corner(0, 1, 0), corner(1, 1, 0)
    e, g, h, k = corner(0, 0, 1), corner(1, 0, 1), corner(0, 1, 1), corner(1, 1, 1)
    return mix(mix(mix(a, b, ux), mix(c, d, ux), uy), mix(mix(e, g, ux), mix(h, k, ux), uy), uz) * F32(1.6)


def fbm(x, y, z, octaves):
    s, a = np.zeros_like(x), F32(0.5)
    for _ in range(octaves):
        s += a * gnoise(x, y, z)
        x, y, z = x * F32(2.03) + F32(1.7), y * F32(2.03) + F32(9.2), z * F32(2.03) + F32(3.1)
        a *= F32(0.5)
    return s


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0, 1)
    return t * t * (3 - 2 * t)


# ---------------------------------------------------------------- the light paths

def orbit_table(bs, theta_max, h, u0):
    """u(theta) and u'(theta) for each impact parameter in `bs`, every h radians from 0 to theta_max, and the angle at
    which each ray falls into the hole (u > 1) or leaves for good (u < 0.01 on the way out): there, rows stop
    changing. Integrated with RK4 at h / 4."""
    n = round(theta_max / h)
    u = np.full(len(bs), u0)
    du = np.sqrt(np.maximum(1 / bs ** 2 - u0 ** 2, 0))
    U, D = np.empty((len(bs), n + 1), F32), np.empty((len(bs), n + 1), F32)
    end = np.full(len(bs), np.inf)
    alive = np.ones(len(bs), bool)
    U[:, 0], D[:, 0] = u, du
    acc = lambda u: -u + 1.5 * u * u
    s = h / 4
    for j in range(1, n + 1):
        for _ in range(4):
            k1u, k1d = du, acc(u)
            k2u, k2d = du + 0.5 * s * k1d, acc(u + 0.5 * s * k1u)
            k3u, k3d = du + 0.5 * s * k2d, acc(u + 0.5 * s * k2u)
            k4u, k4d = du + s * k3d, acc(u + s * k3u)
            un = u + s / 6 * (k1u + 2 * k2u + 2 * k3u + k4u)
            dn = du + s / 6 * (k1d + 2 * k2d + 2 * k3d + k4d)
            u, du = np.where(alive, un, u), np.where(alive, dn, du)
        stop = alive & ((u > 1.0) | ((u < 0.01) & (du < 0)))
        end[stop] = j * h
        alive &= ~stop
        U[:, j], D[:, j] = u, du
    return U, D, end


class Paths:
    """Looks up u = 1/r and u' at angle theta along the path of a ray with impact parameter b."""
    H = 0.01

    def __init__(self, dist):
        u0 = 1 / dist
        self.bc = 1 / math.sqrt(4 / 27 + u0 ** 3)  # the critical impact parameter: rays aimed closer fall in
        self.near = 0.3
        # Far from the critical b: evenly spaced; rays turn less than 2 pi.
        lo = np.linspace(0.0005, self.bc - self.near, round((self.bc - self.near) / 0.002))
        hi = np.linspace(self.bc + self.near, 17.0, round((17.0 - self.bc - self.near) / 0.002))
        self.far_b = np.concatenate([lo, hi])
        self.far = orbit_table(self.far_b, 2 * math.pi, self.H, u0)
        # Near it: log-spaced in |b - bc|, on each side; these rays may circle the hole a few times.
        self.lx = np.linspace(-9, math.log10(self.near) + 1e-6, 1500)
        self.below = orbit_table(self.bc - 10 ** self.lx, 7 * math.pi, self.H, u0)
        self.above = orbit_table(self.bc + 10 ** self.lx, 7 * math.pi, self.H, u0)

    @staticmethod
    def _rows(table, i0, lam, theta):
        U, D, end = table
        n = U.shape[1] - 1
        x = theta / Paths.H
        j = np.clip(np.floor(x).astype(np.int64), 0, n - 1)
        f = np.clip(x - j, 0, 1)
        h = Paths.H
        # cubic Hermite along theta on each of the two rows, then linear across them
        h00, h10, h01, h11 = 2 * f ** 3 - 3 * f ** 2 + 1, f ** 3 - 2 * f ** 2 + f, -2 * f ** 3 + 3 * f ** 2, f ** 3 - f ** 2
        out_u, out_d = 0, 0
        for i, w in ((i0, 1 - lam), (i0 + 1, lam)):
            u0, u1, d0, d1 = U[i, j], U[i, j + 1], D[i, j], D[i, j + 1]
            uu = h00 * u0 + h10 * h * d0 + h01 * u1 + h11 * h * d1
            dd = ((6 * f ** 2 - 6 * f) * u0 + (3 * f ** 2 - 4 * f + 1) * h * d0 + (-6 * f ** 2 + 6 * f) * u1
                  + (3 * f ** 2 - 2 * f) * h * d1) / h
            out_u, out_d = out_u + w * uu, out_d + w * dd
        e = (1 - lam) * end[i0] + lam * end[i0 + 1]
        valid = (theta < e) & (theta <= n * h)
        return out_u, out_d, valid

    def lookup(self, b, theta):
        u = np.zeros_like(b)
        d = np.zeros_like(b)
        ok = np.zeros(b.shape, bool)
        db = b - self.bc
        far = np.abs(db) >= self.near
        if far.any():
            fb = self.far_b
            i = np.clip(np.searchsorted(fb, b[far]) - 1, 0, len(fb) - 2)
            lam = np.clip((b[far] - fb[i]) / (fb[i + 1] - fb[i]), 0, 1)
            u[far], d[far], ok[far] = self._rows(self.far, i, lam, theta[far])
        for side, table in ((db < 0, self.below), (db > 0, self.above)):
            m = side & ~far
            if m.any():
                x = np.log10(np.maximum(np.abs(db[m]), 1e-12))
                xf = np.clip((x - self.lx[0]) / (self.lx[1] - self.lx[0]), 0, len(self.lx) - 1.000001)
                i = np.floor(xf).astype(np.int64)
                u[m], d[m], ok[m] = self._rows(table, i, xf - i, theta[m])
        return u, d, ok


# ---------------------------------------------------------------- the disk

def palette(T):
    c = np.array([[0.60, 0.09, 0.015], [1.00, 0.30, 0.045], [1.00, 0.52, 0.14], [1.00, 0.76, 0.44],
                  [1.00, 0.95, 0.86], [0.90, 0.94, 1.00]])
    T = T[..., None]
    out = np.where(T < 0.25, c[0] + (c[1] - c[0]) * smoothstep(0.08, 0.25, T),
          np.where(T < 0.45, c[1] + (c[2] - c[1]) * smoothstep(0.25, 0.45, T),
          np.where(T < 0.70, c[2] + (c[3] - c[2]) * smoothstep(0.45, 0.70, T),
          np.where(T < 1.00, c[3] + (c[4] - c[3]) * smoothstep(0.70, 1.00, T),
                   c[4] + (c[5] - c[4]) * smoothstep(1.0, 1.6, T)))))
    return out


def profile(c, r):
    """The disk's density without its texture: brighter inside, soft inner and outer edges, and faint rings."""
    rin, rout = c["rin"], c["rout"]
    prof = (rin / r) ** 2.3 * smoothstep(rin * 0.98, rin * 1.22, r) * (1 - smoothstep(rout * 0.35, rout, r))
    rr = r.astype(F32)
    rings = (0.78 + 0.22 * gnoise(rr * F32(1.9), np.full_like(rr, 3.1), np.full_like(rr, 7.7))
             + 0.12 * gnoise(rr * F32(6.3), np.full_like(rr, 1.3), np.full_like(rr, 2.9)))
    return prof * rings


NA = 600   # samples of the texture across one of its n repeats around the disk (a multiple of the frame count)
NR = 2048  # samples across the disk's radius


class Disk:
    """The disk's texture on a polar grid: n * phi (one repeat; the texture repeats n times around) by r."""

    def __init__(self, c, frames):
        assert NA % frames == 0
        self.c, self.frames = c, frames
        self.r0, self.r1 = c["rin"] * 0.95, c["rout"]
        self.rg = np.linspace(self.r0, self.r1, NR)
        ag = np.arange(NA) * (TAU / NA)
        ks = c["kin"] * (c["rin"] / self.rg) ** c["kexp"]
        self.k0 = np.floor(ks).astype(np.int64)
        self.w = ks - self.k0
        self.norm = np.sqrt((1 - self.w) ** 2 + self.w ** 2)
        self.P = profile(c, self.rg)
        kmax = int(self.k0.max()) + 1
        s = c["streak"]
        A, R = np.meshgrid(ag, self.rg, indexing="ij")
        x = (np.cos(A) * s).astype(F32)
        y = (np.sin(A) * s).astype(F32)
        self.layers = np.zeros((kmax + 1, NA, NR), F32)
        for k in range(int(self.k0.min()), kmax + 1):
            z = (R * c["radial"] + k * 7.31).astype(F32)
            self.layers[k] = fbm(x, y, z, c["oct"])

    def at(self, i):
        """Opacity and opacity x emission factor on the grid at frame i (flattened, A-major)."""
        n = self.frames
        rolled = np.empty_like(self.layers)
        for k in range(self.layers.shape[0]):
            rolled[k] = np.roll(self.layers[k], (k * i * NA // n) % NA, axis=0)
        cols = np.arange(NR)
        a = rolled[self.k0, :, cols].T
        b = rolled[self.k0 + 1, :, cols].T
        tex = ((1 - self.w) * a + self.w * b) / self.norm
        dens = self.P * np.exp(self.c["contrast"] * tex)
        alpha = np.minimum(dens * self.c["opacity"], 0.97)
        return alpha.ravel(), (alpha * (0.35 + 0.65 * smoothstep(0, 1, dens))).ravel()

    def cells(self, r, phi):
        """Bilinear weights of points (r, phi) on the grid: 4 x (index, weight)."""
        n = self.c["n"]
        a = np.mod(n * phi, TAU) / TAU * NA
        x = (r - self.r0) / (self.r1 - self.r0) * (NR - 1)
        ia, ix = np.floor(a).astype(np.int64), np.clip(np.floor(x).astype(np.int64), 0, NR - 2)
        fa, fx = a - ia, np.clip(x - ix, 0, 1)
        ia %= NA
        ib = (ia + 1) % NA
        return [(ia * NR + ix, (1 - fa) * (1 - fx)), (ib * NR + ix, fa * (1 - fx)),
                (ia * NR + ix + 1, (1 - fa) * fx), (ib * NR + ix + 1, fa * fx)]


# ---------------------------------------------------------------- the image

SHEETS = 4  # hits along a ray that are kept: direct image, the bent far side, and two orders of thin rings


class Scene:
    def __init__(self, frames):
        t0 = time.time()
        c = config("dark")
        self.c, self.frames = c, frames
        self.W, self.H = c["width"], c["height"]
        self.disk = Disk(c, frames)
        t1 = time.time()
        self.paths = Paths(c["dist"])
        t2 = time.time()
        self._geometry()
        print(f"scene: disk texture {t1 - t0:.0f}s, light paths {t2 - t1:.0f}s, rays {time.time() - t2:.0f}s", flush=True)

    def _geometry(self):
        """Where every ray (ss x ss per pixel) crosses the disk, for its first SHEETS hits: one sparse matrix per hit
        order from the disk's grid to the pixels, for opacity and for each colour channel of the emission."""
        c, W, H, P = self.c, self.W, self.H, self.disk
        n_ss = c["ss"]
        se, ce = math.sin(c["elev"]), math.cos(c["elev"])
        f = np.array([0, -se, ce])
        R = np.array([1.0, 0, 0])
        U = np.cross(f, R)
        e1 = -f
        cx, cy = c["center"]
        F = c["focal"]
        jit = (np.arange(n_ss) + 0.5) / n_ss - 0.5
        k = 1.0 / (n_ss * n_ss)
        cols = NA * NR
        blocks = [[] for _ in range(SHEETS)]
        cap = []
        rows_per = max(1, 40000 // W)
        for y0 in range(0, H, rows_per):
            ny = min(H, y0 + rows_per) - y0
            shape = (ny, W, n_ss, n_ss)
            px = np.broadcast_to(np.arange(W)[None, :, None, None] + 0.5 + jit[None, None, None, :], shape).ravel()
            py = np.broadcast_to(np.arange(y0, y0 + ny)[:, None, None, None] + 0.5 + jit[None, None, :, None], shape).ravel()
            pix = np.broadcast_to(np.arange(ny * W).reshape(ny, W, 1, 1), shape).ravel()
            qx, qy = (px - cx) / F, -(py - cy) / F
            q = np.maximum(np.hypot(qx, qy), 1e-12)
            b = c["dist"] * q / np.sqrt(1 + q * q)
            e2 = np.outer(qx / q, R) + np.outer(qy / q, U)
            th1 = np.mod(np.arctan2(-e1[1], e2[:, 1]), math.pi)
            th1[th1 == 0] = math.pi
            order = np.zeros(len(b), np.int64)
            parts = [[] for _ in range(SHEETS)]
            for m in range(SHEETS + 2):
                th = th1 + m * math.pi
                u, du, ok = self.paths.lookup(b, th)
                r = 1 / np.maximum(u, 1e-9)
                hh = np.nonzero(ok & (r > P.r0) & (r < P.r1) & (order < SHEETS))[0]
                if not len(hh):
                    continue
                rh, t = r[hh], th[hh]
                ct, st = np.cos(t)[:, None], np.sin(t)[:, None]
                er = ct * e1[None, :] + st * e2[hh]
                et = -st * e1[None, :] + ct * e2[hh]
                pc = rh[:, None] * er
                phi = np.arctan2(pc[:, 2], pc[:, 0])
                # The direction the light travels at the disk, for its Doppler shift.
                v = -du[hh, None] * er + u[hh, None] * et
                v /= np.linalg.norm(v, axis=1, keepdims=True)
                vdir = c["spin"] * np.stack([-np.sin(phi), np.zeros_like(phi), np.cos(phi)], 1)
                cosT = -(vdir * v).sum(1)
                beta = np.minimum(np.sqrt(0.5 / np.maximum(rh - 1, 0.2)), 0.75)
                delta = np.sqrt(1 - beta ** 2) / (1 - beta * cosT)
                g = (delta * np.sqrt(np.maximum(1 - 1 / rh, 0))) ** c["beam"]
                temp = (c["rin"] / rh) ** 0.75 * g
                col = palette(temp) * (c["diskGain"] * g ** 3)[:, None]
                sheet = order[hh]
                for s in range(SHEETS):
                    sel = sheet == s
                    if sel.any():
                        parts[s].append((pix[hh[sel]], rh[sel], phi[sel], col[sel]))
                order[hh] += 1
            for s in range(SHEETS):
                if not parts[s]:
                    blocks[s].append(None)
                    continue
                pp = np.concatenate([p[0] for p in parts[s]])
                rr = np.concatenate([p[1] for p in parts[s]])
                ff = np.concatenate([p[2] for p in parts[s]])
                cc = np.concatenate([p[3] for p in parts[s]])
                cells = P.cells(rr, ff)
                ri = np.concatenate([pp] * 4)
                ci = np.concatenate([idx for idx, _ in cells])
                w = np.concatenate([w for _, w in cells]) * k
                cc4 = np.concatenate([cc] * 4)
                mats = [sparse.csr_matrix((v.astype(F32), (ri, ci)), shape=(ny * W, cols))
                        for v in (w, w * cc4[:, 0], w * cc4[:, 1], w * cc4[:, 2])]
                for mm in mats:
                    mm.sum_duplicates()
                blocks[s].append(mats)
            cap.append(np.bincount(pix, weights=(b < self.paths.bc).astype(np.float64), minlength=ny * W) * k)
        self.cap = np.concatenate(cap).astype(F32)
        self.mats = []
        for s in range(SHEETS):
            if all(bl is None for bl in blocks[s]):
                break
            heights = [(min(H, y0 + rows_per) - y0) * W for y0 in range(0, H, rows_per)]
            full = [bl if bl is not None else [sparse.csr_matrix((h, cols), dtype=F32)] * 4 for bl, h in zip(blocks[s], heights)]
            mA, mR, mG, mB = (sparse.vstack([bl[j] for bl in full], format="csr") for j in range(4))
            self.mats.append((mA, (mR, mG, mB)))
        print(f"rays: {n_ss * n_ss} per pixel, {len(self.mats)} orders of images, "
              f"{sum(m[0].nnz for m in self.mats) / 1e6:.1f}M weights", flush=True)

    def hdr(self, i):
        """Linear light of frame i, and how much of each pixel looks into the hole."""
        alpha, af = self.disk.at(i)
        n = self.W * self.H
        col = np.zeros((n, 3), F32)
        trans = np.ones(n, F32)
        for mA, mE in self.mats:
            a = mA @ alpha
            for ch in range(3):
                col[:, ch] += trans * (mE[ch] @ af)
            trans *= 1 - a
        hole = self.cap * trans
        return col.reshape(self.H, self.W, 3), hole.reshape(self.H, self.W)


# ---------------------------------------------------------------- bloom and tone (as the original's shaders)

def sample(img, u, v):
    """GL texture() with linear filtering and clamp-to-edge: u, v in [0, 1] (arrays broadcastable)."""
    h, w = img.shape[:2]
    x, y = u * w - 0.5, v * h - 0.5
    x0, y0 = np.floor(x), np.floor(y)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]
    x0, y0 = x0.astype(np.int64), y0.astype(np.int64)
    xa, xb = np.clip(x0, 0, w - 1), np.clip(x0 + 1, 0, w - 1)
    ya, yb = np.clip(y0, 0, h - 1), np.clip(y0 + 1, 0, h - 1)
    return ((img[ya, xa] * (1 - fx) + img[ya, xb] * fx) * (1 - fy) + (img[yb, xa] * (1 - fx) + img[yb, xb] * fx) * fy)


def grid(w, h):
    return ((np.arange(w) + 0.5) / w)[None, :], ((np.arange(h) + 0.5) / h)[:, None]


def bloom(hdr, levels):
    downs, src = [], hdr
    w, h = hdr.shape[1], hdr.shape[0]
    for _ in range(levels):
        w, h = max(1, math.ceil(w / 2)), max(1, math.ceil(h / 2))
        u, v = grid(w, h)
        hx, hy = 0.5 / src.shape[1], 0.5 / src.shape[0]
        s = sample(src, u, v) * 4 + sample(src, u - hx, v - hy) + sample(src, u + hx, v + hy) \
            + sample(src, u + hx, v - hy) + sample(src, u - hx, v + hy)
        src = s / 8
        downs.append(src)
    prev = downs[-1]
    for i in range(levels - 2, -1, -1):
        d = downs[i]
        u, v = grid(d.shape[1], d.shape[0])
        hx, hy = 0.5 / prev.shape[1], 0.5 / prev.shape[0]
        s = (sample(prev, u - 2 * hx, v) + sample(prev, u - hx, v + hy) * 2 + sample(prev, u, v + 2 * hy)
             + sample(prev, u + hx, v + hy) * 2 + sample(prev, u + 2 * hx, v) + sample(prev, u + hx, v - hy) * 2
             + sample(prev, u, v - 2 * hy) + sample(prev, u - hx, v - hy) * 2)
        prev = s / 12 + d
    return prev


def tone(c, hdr, bl, hole):
    """The final pass: bloom added, exposure, a soft film shoulder, saturation, the scene over its background."""
    u, v = grid(hdr.shape[1], hdr.shape[0])
    b = sample(bl, u, v)
    x = (hdr + c["bloom"] / c["bloomLevels"] * b) * c["exposure"]
    x = 1 - np.exp(-x)
    lum = (x * np.array([0.2126, 0.7152, 0.0722], F32)).sum(-1, keepdims=True)
    x = np.maximum(lum + (x - lum) * c["sat"], 0)
    bg = np.array(c["bg"], F32) * (1 - hole[..., None]) + np.array(c.get("hole", c["bg"]), F32) * hole[..., None]
    lin = np.clip(1 - (1 - x) * (1 - bg), 0, 1)
    srgb = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(lin, 1 / 2.4) - 0.055)
    return np.clip(np.round(srgb * 255), 0, 255).astype(np.uint8)


def main():
    cache, frames = sys.argv[1], int(sys.argv[2])
    t0 = time.time()
    scene = Scene(frames)
    themes = {t: config(t) for t in ("dark", "light")}
    for t in themes:
        os.makedirs(os.path.join(cache, f"frames-{t}"), exist_ok=True)

    def one(i):
        hdr, hole = scene.hdr(i)
        bl = bloom(hdr, scene.c["bloomLevels"])
        for t, c in themes.items():
            Image.fromarray(tone(c, hdr, bl, hole)).save(os.path.join(cache, f"frames-{t}", f"f{i:04d}.png"), compress_level=1)

    t1 = time.time()
    with ThreadPoolExecutor(min(8, os.cpu_count() or 2)) as pool:
        list(pool.map(one, range(frames)))
    print(f"{frames} frames in {time.time() - t1:.0f}s (set-up {t1 - t0:.0f}s)")


if __name__ == "__main__":
    main()
