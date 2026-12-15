"""The art: one ring of a self-similar spiral in the Mandelbrot set, shaded like glazed glass.

Near a Misiurewicz point c0 the Mandelbrot set is asymptotically self-similar (Tan Lei, 1990): multiplying c - c0
by the multiplier λ of the repelling cycle that c0 lands on shows the same picture again. This c0 lands on the α
fixed point after 43 steps, inside the 1/3 limb, so three arms wind into it and λ³ maps each arm onto itself.
The ring between radius R/|λ⁶| and R therefore holds the whole picture: copies of it, each scaled by 1/|λ⁶| and
turned by -arg λ⁶, tile the plane down to the centre, and zooming the stack by λ⁶ moves every copy onto the next
one. The shading only measures things relative to the distance from c0, so it is self-similar too.
"""
import cmath
import io
import json
import math
import os
import subprocess

import numpy as np
from PIL import Image
from scipy import ndimage

import nameplate as NP

HERE = os.path.dirname(os.path.abspath(__file__))
SEED, PREPERIOD, PERIOD = complex(-0.0518423, 0.6795786), 43, 1
STEP = 6                    # the ring spans λ⁶: two turns of the three arms
R = 335                     # outer radius of the ring at the start of the loop (banner px)
FEATHER = .04               # the ring fades out over its outer 4 %, onto the copy under it
DEPTH = 1e-9                # |c - c0| at radius R: deep enough that the self-similarity is exact to the eye
TAU = .04                   # filaments are thickened to TAU times their distance from c0
VIEW = .7                   # turns the picture (radians)
PHASE = 1.0                 # where the three colour sectors start (radians)
LIGHT = np.array([-.55, .65, .52]) / np.linalg.norm([-.55, .65, .52])
HALF = (LIGHT + (0, 0, 1)) / np.linalg.norm(LIGHT + (0, 0, 1))
MATERIALS = {
    "sea": ["#e2ffff", "#67ffea", "#18cbc6", "#066576", "#032034", "#03344a", "#00a9b3", "#8bffe1"],
    "blue": ["#e2feff", "#7cc4df", "#245979", "#0a253e", "#03081a", "#081630", "#264a74", "#7eb3de"],
    "gold": ["#fffde0", "#fff3bf", "#ffbf5c", "#d57527", "#722d14", "#98380e", "#ee8639", "#ffdfa4"],
    "milk": ["#ffffff", "#fffbe8", "#e0e7e1", "#83a4b4", "#3b5169", "#456579", "#b0c8cc", "#e3fcff"],
}
STOPS = (0, .12, .32, .58, .79, .91, .97, 1)


def misiurewicz(seed, k, p):
    """Newton's method on f^(k+p)(0) = f^k(0); returns c0 and the multiplier of the cycle it lands on."""
    c = seed
    for _ in range(60):
        z, dz = 0j, 0j
        for n in range(1, k + p + 1):
            z, dz = z * z + c, 2 * z * dz + 1
            if n == k:
                zk, dzk = z, dz
        step = (z - zk) / (dz - dzk)
        c -= step
        if abs(step) < 1e-18:
            break
    z, lam = 0j, 1
    for n in range(1, k + p + 1):
        z = z * z + c
        if n > k:
            lam *= 2 * z
    return c, lam


C0, LAM = misiurewicz(SEED, PREPERIOD, PERIOD)
ZOOM = LAM ** STEP                                  # one loop: scale by |ZOOM|, turn by arg ZOOM (in the c-plane)
KAPPA = cmath.phase(ZOOM) / math.log(abs(ZOOM))     # how far the arms turn per e-fold of radius


def hexrgb(s):
    return np.array([int(s[i:i + 2], 16) for i in (1, 3, 5)], np.float32) / 255


def material(name, pos):
    cols = np.stack([hexrgb(c) for c in MATERIALS[name]])
    return np.stack([np.interp(pos, STOPS, cols[:, k]) for k in range(3)], -1).astype(np.float32)


def distances(unit):
    """Distance estimates (in samples) on a square grid of `unit` samples per banner px, centred on c0 and
    covering the ring with a margin for the shading. Computed by mandel.mjs on every core, in a few seconds."""
    outer = R * (1 + FEATHER) * 1.2
    n = int(math.ceil(outer * unit / 4)) * 8
    step = cmath.rect(DEPTH / R / unit, VIEW)
    path = os.path.join(NP.cache_dir(), f"mandel-{os.getpid()}")
    with open(path + ".json", "w") as f:
        json.dump(dict(cx=C0.real, cy=C0.imag, ux=step.real, uy=step.imag, w=n, h=n, x0=n / 2, y0=n / 2,
                       rmin=R / abs(ZOOM) / 1.25 * unit, rmax=outer * unit, iter=30000, out=path + ".f32"), f)
    try:
        subprocess.run(["node", os.path.join(HERE, "mandel.mjs"), path + ".json"], check=True)
        return np.fromfile(path + ".f32", np.float32).reshape(n, n)
    finally:
        for ext in (".json", ".f32"):
            if os.path.exists(path + ext):
                os.remove(path + ext)


def blur(a, sigma):
    return ndimage.gaussian_filter(a, sigma, output=np.float32)


def shade(de, unit, ground, arms, glow=0, shadow=0):
    """RGB of the thickened, lit set on the ground colour, and each sample's radius (in samples)."""
    n = de.shape[0]
    dx = (np.arange(n, dtype=np.float32) + .5 - n / 2)[None, :]
    dy = (n / 2 - .5 - np.arange(n, dtype=np.float32))[:, None]
    r = np.maximum(np.hypot(dx, dy), 1e-3)
    rel = np.where(de < 0, np.float32(1), de / r)
    s = np.clip(rel / TAU, 0, 1)
    mask = rel < TAU

    # Fine relief: a rounded ridge along every filament, as wide as its thickening.
    fy, fx = np.gradient(blur(np.sqrt(1 - s * s), .5 * unit))
    fx *= 1.6 * TAU * r
    fy *= 1.6 * TAU * r
    # Coarse relief: each arm swells into a dome, so it catches the light like a bead.
    t = np.clip(ndimage.distance_transform_edt(mask).astype(np.float32) / (.12 * r), 0, 1)
    cy, cx = np.gradient(blur(np.sqrt(1 - (1 - t) ** 2) * (.168 * r), 2 * unit))
    del t
    nx, ny = -(fx + cx), fy + cy                        # y up
    del fx, fy
    norm = np.sqrt(nx * nx + ny * ny + 1)
    nx /= norm
    ny /= norm
    nz = 1 / norm
    del norm
    diffuse = nx * LIGHT[0] + ny * LIGHT[1] + nz * LIGHT[2]
    spec = .6 * np.clip(nx * HALF[0] + ny * HALF[1] + nz * HALF[2], 0, 1) ** 30
    del nx, ny, nz
    # A broad sheen from the dome alone, like the long reflection on a glass rod.
    spec += .35 * np.clip((-cx * HALF[0] + cy * HALF[1] + HALF[2]) / np.sqrt(cx * cx + cy * cy + 1), 0, 1) ** 10
    del cx, cy
    # Where in the glass gradient each sample sits: lit faces near its bright centre, the rim at its edge.
    pos = np.clip(.6 - (diffuse - LIGHT[2]) * 1.2, .02, .9)
    del diffuse
    pos = np.maximum(pos, .8 * s)
    rim = np.clip((s - .86) / .14, 0, 1)
    pos = pos * (1 - rim) + (.9 + .1 * rim) * rim
    spec *= 1 - rim
    del s, rim

    # Colour each arm by its sector of the spiral, arg w - KAPPA ln|w|, which ZOOM leaves unchanged.
    sigma = np.mod(np.arctan2(dy, dx) + VIEW - KAPPA * np.log(r * (DEPTH / R / unit)) + PHASE, 2 * math.pi)
    sector = (sigma // (2 * math.pi / 3)).astype(np.int8) % 3
    del sigma
    # A frond that pokes across a sector line keeps the colour of the arm it grows on.
    labels, count = ndimage.label(mask)
    votes = np.bincount((labels * 3 + sector).ravel(), minlength=(count + 1) * 3).reshape(-1, 3)
    arm = np.where(labels > 0, votes.argmax(1).astype(np.int8)[labels], sector)
    del labels, sector

    col = np.zeros((n, n, 3), np.float32)
    tint = np.zeros((n, n, 3), np.float32)
    for i, name in enumerate(arms):
        sel = arm == i
        col[sel] = material(name, pos[sel])
        tint[sel] = material(name, np.full(1, .32))[0]
    del pos, arm
    col += spec[..., None]
    del spec
    cover = np.clip((1 - rel / TAU) * 6, 0, 1)[..., None]
    # Around each arm: its light scattered into the dark (glow), or its shadow on a pale ground.
    near = np.exp(-np.clip(rel / TAU - 1, 0, None) / 1.5)[..., None]
    tint *= near * glow
    tint += hexrgb(ground)
    tint *= 1 - near * shadow
    col *= cover
    col += tint * (1 - cover)
    return col, r


def ring(de, ss, density, ground, arms, glow=0, shadow=0):
    """The ring as RGBA mip levels (uint8 arrays), the first at `density` px per banner px, from distance
    estimates `de` taken at `ss` samples per ring px."""
    rgb, r = shade(de, density * ss, ground, arms, glow, shadow)
    m = rgb.shape[0] // ss
    rgb = rgb.reshape(m, ss, m, ss, 3).mean(axis=(1, 3))
    r = r.reshape(m, ss, m, ss).mean(axis=(1, 3)) / (density * ss)
    alpha = (np.clip((R * (1 + FEATHER) - r) / (R * FEATHER), 0, 1)
             * np.clip((r - R / abs(ZOOM) * .98) * density + .5, 0, 1))
    half = int(math.ceil(R * (1 + FEATHER) * density / 32)) * 32     # so every mip level halves exactly
    rgba = np.concatenate([rgb, alpha[..., None]], -1)[m // 2 - half:m // 2 + half, m // 2 - half:m // 2 + half]
    levels = [rgba]
    while levels[-1].shape[0] > 40:
        p = levels[-1]
        h = p.shape[0] // 2
        pre = np.concatenate([p[..., :3] * p[..., 3:], p[..., 3:]], -1).reshape(h, 2, h, 2, 4).mean(axis=(1, 3))
        a = pre[..., 3:]
        levels.append(np.concatenate([pre[..., :3] / np.maximum(a, 1e-6), a], -1))
    return [(np.clip(level, 0, 1) * 255 + .5).astype(np.uint8) for level in levels]


def webp(rgba, quality):
    buf = io.BytesIO()
    # The alpha only feathers the ring onto an identical copy under it, so it can be coarse.
    Image.fromarray(rgba).save(buf, "WEBP", quality=quality, method=6, alpha_quality=30)
    return buf.getvalue()
