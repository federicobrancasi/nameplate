"""Wax, paper and ribbon, rendered from height fields with numpy (no GPU, no 3D library).

The renderers (paper, compose, stamp, glint_frames) return float RGBA arrays (straight alpha, sRGB colour
in 0..1) at S pixels per banner px; build.py encodes them as WebP. The light comes from the upper left for every object, so the
wax, the stamp, the ribbon and the paper's edges agree.
"""
import math

import numpy as np
from scipy import ndimage

LIGHT = np.array([-0.52, -0.62, 0.59])
LIGHT = LIGHT / np.linalg.norm(LIGHT)


def srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= 0.0031308, 12.92 * c, 1.055 * np.power(c, 1 / 2.4) - 0.055)


def lin(hex_or_rgb):
    if isinstance(hex_or_rgb, str):
        h = hex_or_rgb.lstrip("#")
        c = np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])
    else:
        c = np.asarray(hex_or_rgb, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def angular_noise(theta, rng, terms=((2, .05), (3, .035), (5, .02), (8, .012), (13, .006))):
    out = np.zeros_like(theta)
    for k, a in terms:
        out += a * np.cos(k * theta + rng.uniform(0, 2 * np.pi))
    return out


def field_noise(shape, rng, sigma):
    n = rng.standard_normal(shape)
    n = ndimage.gaussian_filter(n, sigma, mode="wrap")
    return n / (n.std() + 1e-9)


def normals(h, k=1.0):
    gy, gx = np.gradient(h)
    n = np.stack([-gx * k, -gy * k, np.ones_like(h)], axis=-1)
    return n / np.linalg.norm(n, axis=-1, keepdims=True)


def env(rx, ry, rz, softbox=(-0.42, -0.5), size=0.34, overhead=0.06):
    """A studio: a big soft window up-left, a dim fill from the right, a ceiling, dark below."""
    sx, sy = softbox
    d2 = (rx - sx) ** 2 + (ry - sy) ** 2
    win = np.exp(-d2 / (2 * size ** 2)) * (rz > 0)
    core = np.exp(-d2 / (2 * (size * 0.38) ** 2)) * (rz > 0)
    fill = 0.1 * np.exp(-((rx - 0.65) ** 2 + (ry + 0.1) ** 2) / (2 * 0.3 ** 2))
    sky = overhead * smoothstep(0.3, 1.0, rz) * (1 + 0.6 * np.clip(-rx - ry, -1, 1))
    return 0.55 * win + 0.9 * core + fill + sky


def view_dirs(N, S, cam=(0.0, 0.0), dist=520.0):
    """Unit vectors from each pixel to a camera `dist` px above the point `cam` (relative to the image centre)."""
    yy, xx = (np.mgrid[0:N, 0:N] + 0.5 - N / 2) / S
    v = np.stack([cam[0] - xx, cam[1] - yy, np.full_like(xx, dist)], axis=-1)
    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def shade(n, albedo_thin, albedo_deep, thick, gloss=1.0, metal=0.0, spec_tint=(1, 1, 1),
          light=LIGHT, softbox=(-0.42, -0.5), env_size=0.34, ao=None, view=None, overhead=0.06):
    """Colour of a glossy wax surface: wrapped diffuse with a thin-to-deep tint, and an environment reflection."""
    ndl = np.clip(np.einsum("...k,k->...", n, light), -1, 1)
    wrap = np.clip((ndl + 0.35) / 1.35, 0, 1)
    t = np.clip(thick, 0, 1)[..., None]
    alb = albedo_thin * (1 - t) + albedo_deep * t
    diffuse = alb * (0.14 + 0.95 * wrap[..., None])
    if view is None:
        view = np.zeros_like(n)
        view[..., 2] = 1
    ndv = np.clip(np.einsum("...k,...k->...", n, view), 0, 1)
    r = 2 * ndv[..., None] * n - view
    e = env(r[..., 0], r[..., 1], r[..., 2], softbox, env_size, overhead)
    fres = 0.045 + 0.955 * (1 - ndv) ** 5
    tint = np.asarray(spec_tint, float)
    if metal:
        mt = alb * metal + (1 - metal) * tint
        spec = e[..., None] * (0.25 + 0.9 * fres[..., None]) * mt * gloss * 2.4
        diffuse = diffuse * (1 - 0.8 * metal)
    else:
        spec = (np.clip(e - 0.1, 0, None) * (fres * 3.4 + 0.08))[..., None] * gloss * tint
    col = diffuse + spec
    if ao is not None:
        col = col * ao[..., None]
    return col


def disc_relief(design, S):
    """The stamp's engraving as a height map inside the impression (0..1), from a raster `design` mask."""
    d = ndimage.gaussian_filter(design.astype(float), 0.42 * S)
    d = smoothstep(0.22, 0.78, d)
    return ndimage.gaussian_filter(d, 0.22 * S)


def seal(N, S, R, design, seed=3, stamped=True, rim=1.0, off=(0.0, 0.0)):
    """Height field and masks of a wax seal (or the molten pool before the stamp) on an N x N grid.

    R is the impression radius in banner px; the blob reaches about 1.3 R. `off` moves the impression off
    the blob's centre (a hand never presses dead centre). Returns h (px), the coverage (0..1) and more.
    """
    rng = np.random.default_rng(seed)
    yy, xx = (np.mgrid[0:N, 0:N] + 0.5 - N / 2) / S
    r = np.hypot(xx, yy)
    th = np.arctan2(yy, xx)
    if not stamped:
        rb = R * (1.0 + angular_noise(th, rng, ((2, .025), (3, .02), (5, .01))) * 1.0)
        sd = rb - r
        cover = np.clip(sd * S + 0.5, 0, 1)
        menis = 1 - np.exp(-np.clip(sd, 0, None) / 3.6)
        dome = 5.2 * menis * (1 - 0.3 * (r / R) ** 2)
        dome += 0.22 * field_noise((N, N), rng, 6.0 * S) * menis  # still liquid: a slow wobble on the surface
        return {"h": dome, "cover": cover, "sd": sd, "face": np.zeros_like(r), "rb": rb}
    rb = R * (1.27 + angular_noise(th, rng) * 0.9)
    for _ in range(3):  # a few overflows where the wax ran further
        c = rng.uniform(0, 2 * np.pi)
        dth = np.angle(np.exp(1j * (th - c)))
        rb += R * rng.uniform(0.04, 0.1) * np.exp(-(dth / rng.uniform(0.18, 0.32)) ** 2)
    sd = rb - r  # > 0 inside the blob, in px
    cover = np.clip(sd * S + 0.5, 0, 1)
    menis = 1 - np.exp(-np.clip(sd, 0, None) / 2.4)
    xi, yi = xx - off[0], yy - off[1]
    ri = np.hypot(xi, yi)
    thi = np.arctan2(yi, xi)
    noise = field_noise((N, N), rng, 4.5 * S)
    u = np.clip((ri - R) / np.maximum(rb - R, 1e-3), 0, 1)
    ripple = 0.16 * np.sin(2 * np.pi * u * 2.6 + 1.3 * np.sin(3 * thi)) * u * (1 - u) * 4
    rim_h = (3.3 + 0.28 * noise + ripple) * rim * (1 - u ** 1.5) ** 0.75
    h_out = np.maximum(rim_h, 0) * menis + 0.5 * menis
    face = 1.15 + 0.05 * field_noise((N, N), rng, 7 * S)
    relief = disc_relief(design, S)
    h_in = face + 1.9 * relief
    wall = smoothstep(R - 0.8, R + 0.8, ri)
    h = h_in * (1 - wall) + h_out * wall
    h += 0.4 * np.exp(-((ri - R - 1.0) / 0.9) ** 2) * rim  # the lip at the top of the wall
    return {"h": h, "cover": cover, "sd": sd, "face": 1 - wall, "relief": relief, "rb": rb}


def drop_shadow(cover, S, dx=2.4, dy=3.2, blur=3.2, strength=0.5, contact=0.35):
    sh = ndimage.shift(cover, (dy * S, dx * S), order=1, mode="constant")
    sh = ndimage.gaussian_filter(sh, blur * S) * strength
    ct = ndimage.gaussian_filter(cover, 0.9 * S) * contact
    return np.clip(np.maximum(sh, ct), 0, 1)


def compose(col_lin, cover, shadow, shadow_rgb=(0.05, 0.02, 0.02)):
    """Wax over its own shadow: straight-alpha RGBA in sRGB."""
    a_sh = shadow * (1 - cover)
    a = cover + a_sh
    rgb = (srgb(col_lin) * cover[..., None] + np.asarray(shadow_rgb) * a_sh[..., None]) / np.maximum(a, 1e-6)[..., None]
    return np.concatenate([rgb, a[..., None]], axis=-1)


def cavity(h, S, sigma=1.3, k=0.75):
    """Ambient occlusion from the height field: darker where the surface lies below its surroundings."""
    b = ndimage.gaussian_filter(h, sigma * S)
    return np.clip(1 - k * np.clip(b - h, 0, None), 0.35, 1)


def rounded_rect(H, W, S, x0, y0, x1, y1, rad):
    """Anti-aliased coverage of a rounded rectangle (banner px) on an H x W raster at S px per banner px."""
    yy, xx = (np.mgrid[0:H, 0:W] + 0.5) / S
    qx = np.maximum(np.maximum(x0 + rad - xx, xx - (x1 - rad)), 0)
    qy = np.maximum(np.maximum(y0 + rad - yy, yy - (y1 - rad)), 0)
    inside = np.minimum(np.maximum(np.maximum(x0 - xx, xx - x1), np.maximum(y0 - yy, yy - y1)), 0)
    d = np.hypot(qx, qy) - rad + inside  # signed distance, < 0 inside
    return np.clip(0.5 - d * S, 0, 1), d


def paper(H, W, S, rect, ribbon, pal, seed=11):
    """The envelope (and its ribbon) as one RGBA raster, with its shadow on the page.

    rect = (x0, y0, x1, y1) in banner px; ribbon = (cx, width) or None; pal: colours (hex) and amounts.
    """
    rng = np.random.default_rng(seed)
    h, w = int(round(H * S)), int(round(W * S))
    x0, y0, x1, y1 = rect
    cov, sd = rounded_rect(h, w, S, x0, y0, x1, y1, 1.6)
    yy, xx = (np.mgrid[0:h, 0:w] + 0.5) / S
    # cotton stock: cloudy formation, a few long fibres, fine tooth
    cloud = field_noise((h, w), rng, 7 * S) * 0.6 + field_noise((h, w), rng, 2.2 * S) * 0.4
    fib = np.zeros((h, w))
    for ang in rng.uniform(0, np.pi, 5):
        n = rng.standard_normal((h, w))
        c, s_ = math.cos(ang), math.sin(ang)
        # stretch the noise along one direction: blur, rotate the anisotropy by blurring a sheared copy
        n = ndimage.gaussian_filter(n, (0.5 * S + 2.6 * S * abs(s_), 0.5 * S + 2.6 * S * abs(c)))
        fib += n / (n.std() + 1e-9)
    fib /= 5 ** 0.5
    tooth = field_noise((h, w), rng, 0.55 * S)
    tex = cloud * pal["cloud"] + fib * pal["fibre"] + tooth * pal["tooth"]
    # light from the upper left, a soft falloff to the lower right
    u = (xx - x0) / (x1 - x0)
    v = (yy - y0) / (y1 - y0)
    light = pal["falloff"] * (0.5 - 0.55 * u - 0.45 * v) + pal.get("vignette", 0) * -((u - 0.42) ** 2 + (v - 0.45) ** 2)
    base = lin(pal["paper"])
    col = base[None, None, :] * (1 + tex[..., None] + light[..., None])
    # folded edges: a bright top edge, a shaded bottom and right edge
    inner = -sd  # px from the edge, inside
    edge_t = np.exp(-np.clip(yy - y0, 0, None) / 0.9) * (inner > 0)
    edge_b = np.exp(-np.clip(y1 - yy, 0, None) / 1.4) * (inner > 0)
    edge_r = np.exp(-np.clip(x1 - xx, 0, None) / 1.4) * (inner > 0)
    edge_l = np.exp(-np.clip(xx - x0, 0, None) / 0.9) * (inner > 0)
    col = col * (1 + pal["edge_hi"] * (edge_t + 0.6 * edge_l))[..., None] * (1 - pal["edge_lo"] * (edge_b + edge_r))[..., None]
    if ribbon:
        rcx, rw = ribbon
        col, rcov = _ribbon(col, xx, yy, S, rcx, rw, y0, y1, pal, rng)
    # shadow on the page
    sh = ndimage.shift(cov, (pal["shadow_dy"] * S, 0), order=1, mode="constant")
    sh = ndimage.gaussian_filter(sh, pal["shadow_blur"] * S) * pal["shadow"]
    contact = ndimage.gaussian_filter(cov, 0.8 * S) * pal["shadow"] * 0.5
    sh = np.maximum(sh, contact)
    a_sh = sh * (1 - cov)
    a = cov + a_sh
    shadow_rgb = np.asarray(pal.get("shadow_rgb", (0, 0, 0)), float)
    rgb = (srgb(col) * cov[..., None] + shadow_rgb * a_sh[..., None]) / np.maximum(a, 1e-6)[..., None]
    return np.concatenate([rgb, a[..., None]], axis=-1)


def _ribbon(col, xx, yy, S, cx, rw, y0, y1, pal, rng):
    """A satin ribbon pulled flat round the envelope: a soft lengthwise sheen, a fine warp, bright selvedges."""
    half = rw / 2
    u = (xx - cx) / half
    inside = np.clip((1 - np.abs(u)) * half * S + 0.5, 0, 1) * ((yy > y0 - 0.6) & (yy < y1 + 0.6))
    uu = np.clip(u, -1, 1)
    t = (yy - y0) / (y1 - y0)
    # the ribbon is not perfectly flat: slow waves along it tilt the satin toward and away from the light
    wave = 0.5 * np.sin(2 * np.pi * (t * 1.1 + 0.05)) + 0.22 * np.sin(2 * np.pi * (t * 2.7 + 0.6)) + 0.08 * np.sin(2 * np.pi * (t * 5.9 + 0.2))
    tilt = wave + 0.35 * (0.5 - t) + 0.1 * uu
    sheen = np.exp(-((tilt - 0.45) / 0.55) ** 2)
    sheen = sheen * (0.75 + 0.25 * (1 - uu ** 2)) + 0.12 * (1 - uu ** 2)
    warp = rng.standard_normal(xx.shape[1])
    warp = ndimage.gaussian_filter1d(warp, 0.4 * S)
    warp = (warp / (warp.std() + 1e-9))[None, :]
    lo, hi = lin(pal["ribbon"]), lin(pal["ribbon_hi"])
    k = np.clip(0.06 + 0.94 * sheen, 0, 1)[..., None]
    rc = lo * (1 - k) + hi * k
    rc = rc * (1 + 0.018 * warp[..., None] * (0.4 + k))
    edge = (1 - np.abs(uu)) * half  # px from the selvedge
    wrapd = np.exp(-np.clip(np.minimum(yy - y0, y1 - yy), 0, None) / 2.2)[..., None]  # it turns round the edge
    rc = rc * (1 - 0.45 * wrapd)
    sel = np.exp(-edge / 0.6)[..., None]
    lit = np.where(uu < 0, 1.0, 0.3)[..., None]
    rc = rc * (1 - 0.3 * sel) + hi * sel * 0.7 * lit
    dist = np.abs(xx - cx) - half
    sh = (np.exp(-np.clip(dist, 0, None) / 1.5) * np.where(xx > cx, 0.30, 0.12)) * (dist > 0)
    col = col * (1 - sh[..., None] * pal.get("ribbon_shadow", 1.0))
    m = inside[..., None]
    return col * (1 - m) + rc * m, inside


def stamp(N, S, R, brass, wood, seed=5, cam=(0.0, 0.0)):
    """A brass seal stamp seen from straight above: the head's rim round a turned wooden knob."""
    rng = np.random.default_rng(seed)
    yy, xx = (np.mgrid[0:N, 0:N] + 0.5 - N / 2) / S
    r = np.hypot(xx, yy)
    Rh, Rk = 1.1 * R, 0.62 * R
    head = 7.0 * smoothstep(Rh + 0.2, Rh - 2.4, r)
    head += 0.04 * np.sin(2 * np.pi * r / 0.85)  # turned on a lathe
    collar = 1.6 * np.exp(-((r - Rk - 2.6) / 1.5) ** 2)  # a brass collar under the knob
    knob = 7.5 + 30 * np.sqrt(np.clip(1 - (r / Rk) ** 2, 0, 1)) ** 0.9
    is_knob = smoothstep(Rk + 0.6, Rk - 0.6, r)
    h = (head + collar) * (1 - is_knob) + knob * is_knob
    n = normals(h, k=S)
    view = view_dirs(N, S, cam=cam, dist=520.0)
    # brass
    b_lin = lin(brass)
    col_b = shade(n, b_lin, b_lin * 0.6, np.zeros_like(h), gloss=1.0, metal=1.0, spec_tint=b_lin,
                  view=view, overhead=0.45)
    # wood: end grain rings on the knob's crown, a varnished sheen
    noise = field_noise((N, N), rng, 5 * S)
    fine = field_noise((N, N), rng, 0.8 * S)
    rings = 0.5 + 0.5 * np.sin(2 * np.pi * (r * 0.8 + 2.2 * noise) / 4.2)
    w_lin = lin(wood)
    alb = w_lin[None, None, :] * (0.85 + 0.22 * rings[..., None] + 0.06 * fine[..., None])
    col_w = shade(n, alb, alb, np.zeros_like(h), gloss=0.4, view=view, spec_tint=(1.0, 0.82, 0.62))
    col_w = col_w * (0.35 + 0.65 * smoothstep(Rk, 0.7 * Rk, r))[..., None]  # the knob turns away at its edge
    # the knob shades the brass toward the lower right
    ks = ndimage.gaussian_filter(ndimage.shift(is_knob, (6 * S, 5 * S), order=1), 3 * S)
    col_b = col_b * (1 - 0.55 * ks)[..., None]
    col = col_b * (1 - is_knob[..., None]) + col_w * is_knob[..., None]
    cover = smoothstep(Rh + 0.4, Rh - 0.4, r)
    rgb = srgb(col)
    return np.concatenate([rgb, cover[..., None]], axis=-1)


def glint_frames(geo, S, k, view, tint=(1, 1, 1), strength=1.0):
    """k frames of a bright strip light sweeping across the seal, as white-ish layers with alpha."""
    h = geo["h"]
    n = normals(h, k=S)
    ndv = np.clip(np.einsum("...k,...k->...", n, view), 0, 1)
    r = 2 * ndv[..., None] * n - view
    fres = 0.06 + 0.94 * (1 - ndv) ** 5
    cover = geo["cover"]
    frames = []
    for i in range(k):
        p = -0.75 + 1.5 * i / (k - 1)
        # a long soft strip, tilted like a window bar, moving left to right in reflection space
        d = (r[..., 0] - p) * 0.92 + (r[..., 1] + 0.1) * 0.39
        e = np.exp(-(d / 0.075) ** 2) * (r[..., 2] > 0)
        a = np.clip(e * (0.16 + 2.6 * fres) * strength, 0, 1) * cover
        a = np.where(a < 0.025, 0, a)
        rgb = np.broadcast_to(np.asarray(tint, float), a.shape + (3,))
        frames.append(np.concatenate([srgb(rgb), a[..., None]], axis=-1))
    return frames
