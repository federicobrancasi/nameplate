#!/usr/bin/env python3
"""Regolith: the name pressed into the Moon's dust like a boot sole.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs regolith

A heightfield of lunar regolith (power-law roughness, craterlets with raised rims, half-buried clasts) is built in
numpy, and the name's capitals (Jost, a Futura-like face, the type of the Apollo era) are pressed into it as
sharp-walled impressions with boot-tread ribs on their floors and a ring of darker disturbed soil. A low sun lights
it with no air to soften anything: hard shadows swept exactly over the heightfield, a lunar-Lambert surface and a
little light bounced into the shadows. A shift-lens camera looks down at it; the heightfield is rendered column by
column (each image column is a vertical plane through the camera).

The banner is one SVG. The untouched ground is one WebP; every letter is a small WebP (with alpha) of the ground
right after that letter was pressed, shown in turn by step-end CSS animations, so the name is stamped letter by
letter in a slow lunar stride. Each press throws grains of dust that fly out in clean ballistic arcs (vacuum,
1/6 g) and fall straight back: vector dots moved by CSS keyframes, from real trajectories through the same camera.

NP_DEBUG=1 prints timings and keeps PNGs of the renders in the cache folder.
"""
import base64
import io
import math
import os
import sys
import time

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import moon as M
import nameplate as NP
from nptext import rich_lines, text_path

CFG = NP.config()
NAME = CFG["name"]
JOST = NP.font("Jost", "Jost[wght].ttf")
CACHE = NP.cache_dir()
DEBUG = os.environ.get("NP_DEBUG") or ""

# ---- stage (CSS px) ----------------------------------------------------------------------------------------
W = 846
R = 3  # render px per CSS px
OUT = 1.25  # image px per CSS px in the banner
TOP_M, BOT_M = 50, 44  # photo edge to the name's ink
FILL = 0.84  # the widest line spans this much of the width
TAN_A = 0.70  # tan of the angle the camera looks down at the name (how much the letters are squashed)
HEIGHT_PER_LEN = 2.3  # camera height / widest line: sets how much the strokes converge
CAP_M = 0.30  # the capitals are 30 cm tall: sets gravity in units

# ---- the impression ------------------------------------------------------------------------------------------
NAME_WGHT = 640
TRACK = 0.07  # letter spacing (em)
GAP = 0.40  # between the lines (units = cap height)
DEPTH = 0.027  # how deep the letters are pressed
WALL = 0.016  # width of the steep wall
RIB_P = 0.075  # pitch of the tread ribs
RIB_H = 0.13  # rib height as a part of the depth

# ---- time (s) ----------------------------------------------------------------------------------------------
T0 = 0.35  # first press
STEP = 0.34  # between presses (a slow, loping stride)
LINE_PAUSE = 0.30  # extra at the start of a new line
HOLD = 7.0  # the whole name holds this long after the last press
FADE = 1.6  # the impressions dissolve
REST = 0.5  # untouched ground before the next pass

CAPTION_GAP = 16  # photo to the caption's first ink
ROLE_SIZE, BEFORE_SIZE = 16.5, 14.0
PH_ROLE = 30.0  # phone (the banner is drawn at ~0.4): the role only, larger
PAD = 8
Q_BASE, Q_LAYER = 46, 52  # WebP quality

THEMES = {
    "dark": dict(
        page="#0d1117", text="#d7dce2", muted="#8b949e", accent="#e3b341", cross="#000000", cross_a=0.5,
        grain="#f6f1e7", clod="#2e2b28",
        btn_bg="#161b22", btn_stroke="#30363d", btn_text="#d7dce2", btn_mark="#8b949e",
        light=dict(az=math.radians(155), elev=math.radians(8.5), exposure=0.40, L=0.72, soft=0.7,
                   tint=(1.0, 0.955, 0.89), fill=0.016, fill_tint=(0.80, 0.90, 1.12)),
    ),
    "light": dict(
        page="#ffffff", text="#1f2328", muted="#59636e", accent="#9a6700", cross="#000000", cross_a=0.5,
        grain="#f6f1e7", clod="#2e2b28",
        btn_bg="#f6f8fa", btn_stroke="#d0d7de", btn_text="#1f2328", btn_mark="#6e7781",
        light=dict(az=math.radians(155), elev=math.radians(10.5), exposure=0.46, L=0.72, soft=0.7,
                   tint=(1.0, 0.955, 0.89), fill=0.022, fill_tint=(0.85, 0.92, 1.08)),
    ),
}


def log(*a):
    if DEBUG:
        print(f"[{time.strftime('%H:%M:%S')}]", *a, flush=True)


def fmt(v, nd=1):
    if nd == 0:
        return str(int(round(v)))
    s = f"{v:.{nd}f}".rstrip("0").rstrip(".")
    if s in ("-0", ""):
        return "0"
    return s.replace("0.", ".", 1) if s.startswith(("0.", "-0.")) else s


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


# ---- layout ------------------------------------------------------------------------------------------------
def layout():
    """Where the letters lie on the ground, and the camera."""
    from fontTools.ttLib import TTFont

    tt = TTFont(JOST)
    cap = tt["OS/2"].sCapHeight / tt["head"].unitsPerEm
    size = 1.0 / cap
    lines = [l.upper() for l in NP.split_two(NAME)]
    shaped = []
    for t in lines:
        glyphs, adv = M.glyph_contours(JOST, t, size, tracking=TRACK * size, variations={"wght": NAME_WGHT})
        shaped.append((t, glyphs, adv))
    widths = [adv for _, _, adv in shaped]
    n = len(lines)
    hc = HEIGHT_PER_LEN * max(max(widths), 4.0)
    yc = hc / TAN_A
    yb_last = yc - (n + GAP * (n - 1)) / 2
    ybs = [yb_last + (n - 1 - li) * (1 + GAP) for li in range(n)]
    letters = []
    for li, (t, glyphs, adv) in enumerate(shaped):
        for ci, cs in glyphs:
            cs = [np.column_stack([c[:, 0] - adv / 2, c[:, 1] + ybs[li]]) for c in cs]
            letters.append(dict(line=li, contours=cs))
    Wr = W * R
    f = min(FILL * Wr * ybs[li] / widths[li] for li in range(n))
    allp = np.concatenate([np.concatenate(L["contours"]) for L in letters])
    cam = M.Camera(f, hc, Wr / 2, 0.0)
    v_top = f * hc / allp[:, 1].max()
    v_bot = f * hc / allp[:, 1].min()
    cam.cy = TOP_M * R - v_top
    Hp = int(math.ceil((v_bot - v_top) / R + TOP_M + BOT_M))
    Hp += Hp % 2
    return dict(letters=letters, cam=cam, Hp=Hp, Wr=Wr, Hr=Hp * R, lines=lines, scale=max(1.0, max(widths) / 7.6))


# ---- terrain -----------------------------------------------------------------------------------------------
def make_grid(lay):
    cam, Wr, Hr = lay["cam"], lay["Wr"], lay["Hr"]
    pad = 60
    _, y_near = cam.ground(0, Hr + pad)
    _, y_far = cam.ground(0, -pad - 200)
    g = y_near / cam.f
    margin = 0.9
    x_half = (Wr / 2 + pad) / cam.f * y_far + margin
    y0, y1 = y_near - 0.3, y_far + margin
    return M.Grid(-x_half, y0, g, int(math.ceil(2 * x_half / g)), int(math.ceil((y1 - y0) / g)))


def name_distance(lay, grid):
    """Distance (units) from every texel to the nearest letter, computed on a coarse grid."""
    k = 4
    cg = M.Grid(grid.x0, grid.y0, grid.g * k, grid.nx // k + 1, grid.ny // k + 1)
    mask = np.zeros((cg.ny, cg.nx), bool)
    for L in lay["letters"]:
        m, i0, j0 = M.raster_letter(L["contours"], cg, 2, ss=1)
        hh, ww = m.shape
        mask[j0:j0 + hh, i0:i0 + ww] |= m > 0.3
    d = ndi.distance_transform_edt(~mask) * cg.g
    return d, cg


def terrain(lay, grid, seed=7):
    rng = np.random.default_rng(seed)
    g = grid.g
    big = M.spectral(rng, grid.ny, grid.nx, g, [(1.2, 60.0, 0.032, 3.2)])
    h = M.spectral(rng, grid.ny, grid.nx, g, [(0.10, 1.2, 0.0024, 3.0), (0.018, 0.10, 0.00056, 2.4)])
    alb = M.spectral(rng, grid.ny, grid.nx, g, [(0.6, 40.0, 0.07, 2.6), (0.04, 0.6, 0.04, 2.0), (0.012, 0.04, 0.035, 1.0)])
    alb = np.exp(alb).astype(np.float32)
    sp = ndi.gaussian_filter(rng.random((grid.ny, grid.nx), dtype=np.float32), 1.2)
    alb *= 1.0 + 0.6 * smoothstep(0.62, 0.66, sp) - 0.35 * smoothstep(0.38, 0.34, sp)
    dist, cg = name_distance(lay, grid)
    # the swells of the plain flatten out under the name, so its letters never fall into a slope's shadow
    dfull = ndi.zoom(dist, (grid.ny / dist.shape[0], grid.nx / dist.shape[1]), order=1)[: grid.ny, : grid.nx]
    flat = smoothstep(0.0, 2.6, dfull)
    big = big - float(np.average(big, weights=1 - flat + 1e-3))
    h += big * (0.35 + 0.65 * flat)
    del dfull

    def near_name(x, y):
        i = int((x - cg.x0) / cg.g)
        j = int((y - cg.y0) / cg.g)
        if 0 <= i < cg.nx and 0 <= j < cg.ny:
            return dist[j, i]
        return 99.0

    X0, X1 = grid.x0, grid.x0 + g * grid.nx
    Y0, Y1 = grid.y0, grid.y0 + g * grid.ny
    area = (X1 - X0) * (Y1 - Y0)
    sc = lay["scale"]  # a long name is seen from farther away: the same scene, at the same size in the frame
    for _ in range(int(area * 3.4 / sc ** 2)):  # craters: cumulative N(>R) ~ R^-1.8
        Rr = 0.035 * sc * (1 - rng.random()) ** (-1 / 1.8)
        if Rr > 1.4 * sc:
            continue
        x, y = rng.uniform(X0, X1), rng.uniform(Y0, Y1)
        if near_name(x, y) < Rr * 1.9 + 0.03:
            continue
        depth = rng.uniform(0.07, 0.19)
        M._stamp(h, x, y, Rr * 3, M.crater(Rr, depth, depth * rng.uniform(0.12, 0.25), rng.uniform(0, 1.5)), grid)
    for _ in range(int(area * 2.6 / sc ** 2)):  # clasts
        rr = 0.014 * sc * (1 - rng.random()) ** (-1 / 2.0)
        if rr > 0.13 * sc:
            continue
        x, y = rng.uniform(X0, X1), rng.uniform(Y0, Y1)
        if near_name(x, y) < rr * 2 + 0.04:
            continue
        M._stamp(h, x, y, rr * 1.4, M.rock(rr, rr * rng.uniform(0.35, 0.8), int(rng.integers(1 << 30))), grid)
    return h.astype(np.float32), alb


def letter_fields(lay, grid, h0, seed=11):
    """Per letter: a local box and the fields that press it into the ground."""
    rng = np.random.default_rng(seed)
    g = grid.g
    smooth = ndi.gaussian_filter(h0, 0.35 / g)
    pad = int(0.30 / g) + 4
    out = []
    for L in lay["letters"]:
        m, i0, j0 = M.raster_letter(L["contours"], grid, pad)
        hh, ww = m.shape
        inside = ndi.distance_transform_edt(m > 0.5) * g
        outside = ndi.distance_transform_edt(m <= 0.5) * g
        sd = (inside - outside).astype(np.float32)
        sd += 0.0028 * M.spectral(rng, hh, ww, g, [(0.012, 0.08, 1.0, 1.5)])
        ys = grid.y0 + g * np.arange(j0, j0 + hh, dtype=np.float32)[:, None]
        out.append(dict(i0=i0, j0=j0, sd=sd, ys=ys, base=smooth[j0:j0 + hh, i0:i0 + ww].copy(), mask=m,
                        crumb=M.spectral(rng, hh, ww, g, [(0.003, 0.03, 1.0, 1.0)])))
    return out


def press(h, alb, F):
    """Press one letter into h and alb (in place)."""
    j0, i0 = F["j0"], F["i0"]
    hh, ww = F["sd"].shape
    sub = h[j0:j0 + hh, i0:i0 + ww]
    asub = alb[j0:j0 + hh, i0:i0 + ww]
    sd = F["sd"]
    p = smoothstep(-WALL / 2, WALL / 2, sd)
    tri = np.abs(((F["ys"] / RIB_P) % 1.0) * 2 - 1)
    ribs = smoothstep(0.42, 0.62, 1 - tri) * RIB_H * DEPTH * smoothstep(WALL * 0.6, WALL * 2.2, sd)
    inner = F["base"] - DEPTH + ribs + 0.0012 * F["crumb"]
    d_out = np.maximum(-sd, 0.0)
    rim = 0.0055 * np.exp(-d_out / 0.022) * (0.6 + 0.5 * F["crumb"]) * (sd < 0)
    sub[:] = sub * (1 - p) + inner * p + rim * (1 - p)
    asub[:] = asub * (1 - 0.04 * p - 0.08 * np.exp(-d_out / 0.035) * (1 - p))


# ---- images ------------------------------------------------------------------------------------------------
def finish(img, lay, theme):
    """Render (linear RGB, render px) -> sRGB PIL image, with the falloff of a wide lens."""
    hh, ww = img.shape[:2]
    v = (np.arange(hh, dtype=np.float32) + 0.5)[:, None] / lay["Hr"]
    u = (np.arange(ww, dtype=np.float32) + 0.5)[None, :] / lay["Wr"]
    fall = 1.0 - 0.38 * (((u - 0.5) / 0.5) ** 2 * 0.75 + ((v - 0.5) / 0.5) ** 2 * 0.25)
    s = (np.clip(M.srgb(img * fall[..., None]), 0, 1) * 255 + 0.5).astype(np.uint8)
    return Image.fromarray(s)


def resample(im, w, h):
    return im.resize((max(1, int(round(w))), max(1, int(round(h)))), Image.LANCZOS)


def webp(im, q, alpha_q=60):
    b = io.BytesIO()
    im.save(b, "WEBP", quality=q, method=6, alpha_quality=alpha_q)
    return b.getvalue()


def b64(data):
    return base64.b64encode(data).decode("ascii")


def project_box(cam, x0, y0, x1, y1, zpad=0.0):
    us, vs = [], []
    for x in (x0, x1):
        for y in (y0, y1):
            for z in (-0.05, zpad):
                u, v = cam.project(x, y, z)
                us.append(u)
                vs.append(v)
    return min(us), min(vs), max(us), max(vs)


def renders(lay, grid, h0, alb0, fields, theme):
    """The untouched ground (PIL image) and the ground with the whole name pressed (PIL images at OUT px/CSS px)."""
    th = THEMES[theme]
    cam = lay["cam"]
    light = dict(th["light"])
    page = M.lin([int(th["page"][i:i + 2], 16) / 255 for i in (1, 3, 5)])
    light["shadow_rgb"] = tuple(float(c) * 0.9 for c in page) if theme == "dark" else (0.004, 0.0045, 0.006)
    yc = cam.hc / TAN_A
    view = np.array([0.0, -yc, cam.hc]) / math.hypot(yc, cam.hc)
    Wo, Ho = int(round(W * OUT)), int(round(lay["Hp"] * OUT))
    out = []
    h, alb = h0.copy(), alb0.copy()
    for state in ("base", "pressed"):
        if state == "pressed":
            for F in fields:
                press(h, alb, F)
        rgb, _ = M.shade(h, alb, grid.g, light, view)
        img = M.render(cam, grid, h, rgb, lay["Wr"], lay["Hr"])
        del rgb
        im = resample(finish(img, lay, theme), Wo, Ho)
        if DEBUG:
            im.save(os.path.join(CACHE, f"{theme}-{state}.png"))
        out.append(im)
    return out


def cells(lay, base, pressed):
    """Where each letter changes the ground: one region per letter (nearest letter wins), as SVG paths in CSS px,
    and the pressed image cropped to the name (smooth where no region shows it, so it costs almost nothing)."""
    from skimage import measure

    cam = lay["cam"]
    a = np.asarray(base, np.int16)
    b = np.asarray(pressed, np.int16)
    hh, ww = a.shape[:2]
    sx, sy = ww / W, hh / lay["Hp"]  # image px per CSS px
    changed = np.abs(a - b).max(axis=2) > 3
    changed = ndi.binary_dilation(changed, iterations=3)
    label = np.zeros((hh, ww), np.int32)
    from PIL import ImageDraw
    for k, L in enumerate(lay["letters"]):
        im = Image.new("L", (ww, hh), 0)
        dr = ImageDraw.Draw(im)
        for c in L["contours"]:
            u, v = cam.project(c[:, 0], c[:, 1], 0.0)
            dr.polygon(list(zip(u / R * sx, v / R * sy)), fill=1)
        label[np.asarray(im) > 0] = k + 1
    _, (ji, ii) = ndi.distance_transform_edt(label == 0, return_indices=True)
    label = label[ji, ii]
    paths, union = [], np.zeros((hh, ww), bool)
    for k in range(len(lay["letters"])):
        m = changed & (label == k + 1)
        m = ndi.binary_closing(m, iterations=2)
        m = ndi.binary_fill_holes(m)
        lab, n = ndi.label(m)
        if n > 1:
            sizes = ndi.sum(m, lab, range(1, n + 1))
            m = np.isin(lab, 1 + np.flatnonzero(sizes >= 30))
        union |= m
        d = []
        for c in measure.find_contours(np.pad(m, 1).astype(np.float32), 0.5):
            c = measure.approximate_polygon(c, tolerance=1.4)
            if len(c) < 4:
                continue
            pts = [(x - 1) / sx for x in c[:, 1]], [(y - 1) / sy for y in c[:, 0]]
            d.append("M" + "L".join(f"{x:.0f} {y:.0f}" for x, y in zip(*pts)) + "Z")
        paths.append("".join(d))
    ys, xs = np.nonzero(union)
    x0, y0 = max(0, xs.min() - 2), max(0, ys.min() - 2)
    x1, y1 = min(ww, xs.max() + 3), min(hh, ys.max() + 3)
    keep = ndi.binary_dilation(union, iterations=3)[y0:y1, x0:x1, None]
    crop = b[y0:y1, x0:x1].astype(np.float32)
    soft = ndi.gaussian_filter(crop, (14, 14, 0))
    layer = Image.fromarray(np.where(keep, crop, soft).clip(0, 255).astype(np.uint8))
    # pixel-exact with the base: both images are scaled by the same sx, sy
    return paths, (layer, x0 / sx, y0 / sy, (x1 - x0) / sx, (y1 - y0) / sy)


# ---- dust --------------------------------------------------------------------------------------------------
DIRS = 10  # grain trajectories are shared: DIRS directions x the speeds below
SPEEDS = [(0.25, 2.6), (0.6, 2.1), (1.1, 1.7), (1.7, 1.3), (2.3, 0.95)]  # (horizontal, vertical) launch speed, units/s
SPEED_P = [0.12, 0.22, 0.26, 0.24, 0.16]


def ejecta(lay, fields, grid, seed=5):
    """Grains thrown by each press. Returns (templates, grains): templates [(tf, [(t, dx, dy) css px])],
    grains [(letter, template, x, y, r)]."""
    rng = np.random.default_rng(seed)
    cam = lay["cam"]
    gu = 1.62 / CAP_M  # lunar gravity, units/s^2
    allp = np.concatenate([np.concatenate(L["contours"]) for L in lay["letters"]])
    yc = float(allp[:, 1].mean())
    templates = []
    for vh, vz in SPEEDS:
        for di in range(DIRS):
            ang = 2 * math.pi * di / DIRS
            tf = 2 * vz / gu
            u0, v0 = cam.project(0.0, yc, 0.0)
            pts = []
            for j in range(8):
                tt = tf * j / 7
                z = vz * tt - 0.5 * gu * tt * tt
                u, v = cam.project(math.cos(ang) * vh * tt, yc + math.sin(ang) * vh * tt, max(z, 0.0))
                pts.append((tt, (u - u0) / R, (v - v0) / R))
            templates.append((tf, pts))
    grains = []
    for k, (L, F) in enumerate(zip(lay["letters"], fields)):
        segs = []
        for c in L["contours"]:
            p = np.vstack([c, c[:1]])
            d = np.diff(p, axis=0)
            ln = np.hypot(d[:, 0], d[:, 1])
            segs += [(p[i], d[i], ln[i]) for i in range(len(d)) if ln[i] > 1e-6]
        cum = np.cumsum([s_[2] for s_ in segs])
        tot = float(cum[-1])
        m = F["mask"]
        for _ in range(int(np.clip(tot * 5.5, 22, 38))):
            i = min(int(np.searchsorted(cum, rng.uniform(0, tot))), len(segs) - 1)
            p0, d, ln = segs[i]
            pt = p0 + d * rng.uniform(0, 1)
            nrm = np.array([d[1], -d[0]]) / ln
            q = pt + nrm * 0.03
            qi = int((q[0] - grid.x0) / grid.g) - F["i0"]
            qj = int((q[1] - grid.y0) / grid.g) - F["j0"]
            if 0 <= qj < m.shape[0] and 0 <= qi < m.shape[1] and m[qj, qi] > 0.5:
                nrm = -nrm
            ang = math.atan2(nrm[1], nrm[0]) + rng.normal(0, 0.4)
            di = int(round(ang / (2 * math.pi) * DIRS)) % DIRS
            si = int(rng.choice(len(SPEEDS), p=SPEED_P))
            u, v = cam.project(pt[0], pt[1], 0.0)
            grains.append((k, si * DIRS + di, u / R, v / R, float(rng.uniform(0.9, 1.5) * (1.6 if rng.random() < 0.12 else 1)), int(rng.random() < 0.5), rng.random() < 0.3))
    return templates, grains


# ---- text --------------------------------------------------------------------------------------------------
FONTS = {False: JOST, True: JOST}
VAR = {False: {"wght": 400}, True: {"wght": 520}}
EM = 100  # glyphs are defined once at this size and placed with <use>


class Glyphs:
    """Text as shared glyph outlines: each glyph is one <path> in <defs>, every occurrence a <use>."""

    def __init__(self, prefix="g"):
        self.prefix, self.paths, self.ids = prefix, [], {}

    def _id(self, wght, gid, tt, upem):
        key = (wght, gid)
        if key not in self.ids:
            from fontTools.pens.svgPathPen import SVGPathPen
            from fontTools.pens.transformPen import TransformPen
            gs = tt.getGlyphSet()
            pen = SVGPathPen(gs, ntos=lambda v: str(int(round(v))))
            sc = EM / upem
            gs[tt.getGlyphOrder()[gid]].draw(TransformPen(pen, (sc, 0, 0, -sc, 0, 0)))
            d = pen.getCommands()
            self.ids[key] = f"{self.prefix}{len(self.ids)}" if d else None
            if d:
                self.paths.append(f'<path id="{self.ids[key]}" d="{d}"/>')
        return self.ids[key]

    def run(self, text, wght):
        """[(use id, x)] in EM space and the advance."""
        from nptext import _shape
        buf, tt, upem = _shape(JOST, text, {"wght": wght})
        x, out = 0.0, []
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            gid = self._id(wght, info.codepoint, tt, upem)
            if gid:
                out.append((gid, x + pos.x_offset * EM / upem))
            x += pos.x_advance * EM / upem
        return out, x

    def line(self, runs, accent):
        parts, x = [], 0.0
        for text, emph in runs:
            uses, adv = self.run(text, VAR[emph]["wght"])
            u = "".join(f'<use href="#{i}" x="{fmt(x + gx, 0)}"/>' for i, gx in uses)
            parts.append(f'<g fill="{accent}">{u}</g>' if emph else u)
            x += adv
        return "".join(parts), x

    def defs(self):
        return "".join(self.paths)


def caption(theme, glyphs, phone=False):
    """The role (and, on desktop, the before line) centred under the photo: (svg, height from the top of the first
    line's capitals to the last line's descenders). On a phone the banner is drawn at ~0.4: the role alone, larger."""
    th = THEMES[theme]
    blocks = []
    if CFG["role"]:
        blocks.append((NP.spans(CFG["role"]), ROLE_SIZE, th["text"], 1.32))
    if CFG["before"] and not phone:
        blocks.append((NP.spans(CFG["before"]), BEFORE_SIZE, th["muted"], 1.36))
    if phone and blocks:
        runs, size, colour, lh = blocks[0]
        lines = rich_lines(runs, FONTS, size, W - 80, variations=VAR)
        widest = max(w for _, w in lines)
        if len(lines) == 1 or PH_ROLE / size * widest <= W - 40:
            size = min(PH_ROLE, size * (W - 40) / widest)  # same breaks, scaled
            blocks = [(runs, size, colour, lh, lines)]
        else:
            blocks = [(runs, PH_ROLE, colour, 1.22, rich_lines(runs, FONTS, PH_ROLE, W - 40, variations=VAR))]
    parts, y, last = [], 0.0, None
    for blk in blocks:
        runs, size, colour, lh = blk[:4]
        lines = blk[4] if len(blk) > 4 else rich_lines(runs, FONTS, size, W - 80, variations=VAR)
        for line, _ in lines:
            if last is None:
                y = size * 0.70
            else:
                y += size * lh if last == size else last * 0.42 + size * 1.0
            svg, wd = glyphs.line(line, th["accent"])
            k = size / EM
            parts.append(f'<g transform="translate({fmt((W - wd * k) / 2, 2)} {fmt(y, 2)}) scale({k:.4f})" fill="{colour}">{svg}</g>')
            last = size
    if not parts:
        return "", 0.0
    return "".join(parts), y + 0.24 * last


def link_svg(theme, label, kind):
    th = THEMES[theme]
    size = 12.5
    d, w, _, _ = text_path(JOST, label.upper(), size, tracking=1.3, variations={"wght": 500})
    pad, mark = 14, 16
    Wb = int(math.ceil(w + 2 * pad + mark))
    Hb = 30
    cx, cy = pad + 4.5, Hb / 2
    cross = (f'<path d="M{fmt(cx - 4.5)} {fmt(cy)}H{fmt(cx + 4.5)}M{fmt(cx)} {fmt(cy - 4.5)}V{fmt(cy + 4.5)}" '
             f'stroke="{th["btn_mark"]}" stroke-width="1.1"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wb}" height="{Hb}" viewBox="0 0 {Wb} {Hb}" role="img" '
        f'aria-label="{NP.esc(label)}"><rect x=".5" y=".5" width="{Wb - 1}" height="{Hb - 1}" rx="3" fill="{th["btn_bg"]}" '
        f'stroke="{th["btn_stroke"]}"/>{cross}<path fill="{th["btn_text"]}" transform="translate({pad + mark} {fmt(cy + size * 0.35, 2)})" d="{d}"/></svg>'
    )


# ---- SVG ---------------------------------------------------------------------------------------------------
def timeline(lay):
    times, t = [], T0
    prev_line = 0
    for L in lay["letters"]:
        if L["line"] != prev_line:
            t += LINE_PAUSE
            prev_line = L["line"]
        times.append(t)
        t += STEP
    t_end = times[-1] + HOLD
    T = t_end + FADE + REST
    return times, t_end, T


def pct(t, T):
    return fmt(100 * t / T, 3) + "%"


def banner(theme, lay, base, clips, layer, templates, grains, times, t_end, T):
    th = THEMES[theme]
    Hp = lay["Hp"]
    glyphs = Glyphs()
    desk, hd = caption(theme, glyphs)
    mob, hm = caption(theme, glyphs, phone=True)
    cap_h = max(hd, hm)
    total = int(math.ceil(Hp + CAPTION_GAP + cap_h + PAD)) if cap_h else Hp
    Ts = fmt(T, 2) + "s"
    css, body = [], []
    rx = 6
    im, lx, ly, lw, lh = layer
    defs = [f'<clipPath id="ph"><rect width="{W}" height="{Hp}" rx="{rx}"/></clipPath>',
            f'<image id="L" x="{fmt(lx, 3)}" y="{fmt(ly, 3)}" width="{fmt(lw, 3)}" height="{fmt(lh, 3)}" preserveAspectRatio="none" '
            f'href="data:image/webp;base64,{b64(webp(im, Q_LAYER))}"/>']
    for k, d in enumerate(clips):
        defs.append(f'<clipPath id="c{k}"><path d="{d}"/></clipPath>')
    defs.append(glyphs.defs())
    body.append("<defs>" + "".join(defs) + "</defs>")
    body.append('<g clip-path="url(#ph)">')
    body.append(f'<image width="{W}" height="{Hp}" preserveAspectRatio="none" href="data:image/webp;base64,{b64(webp(base, Q_BASE))}"/>')
    body.append('<g class="pp">')
    for k in range(len(clips)):
        if clips[k]:
            body.append(f'<use href="#L" clip-path="url(#c{k})" class="k k{k}"/>')
            css.append(f".k{k}{{animation-name:s{k}}}@keyframes s{k}{{0%{{opacity:0}}{pct(times[k], T)}{{opacity:1}}}}")
    body.append("</g>")
    # grains: shared trajectories, one delay per letter
    used = sorted({g[1] for g in grains})
    for ti in used:
        tf, pts = templates[ti]
        fr = "".join(f"{fmt(100 * t / T, 2)}%{{translate:{fmt(x, 1)}px {fmt(y, 1)}px{';opacity:1' if j == len(pts) - 2 else ''}}}"
                     for j, (t, x, y) in enumerate(pts[1:]))
        css.append(f".t{ti}{{animation-name:t{ti}}}@keyframes t{ti}{{0%{{opacity:1;translate:0}}{fr}{fmt(100 * tf / T + 0.01, 2)}%,to{{opacity:0}}}}")
    body.append(f'<g class="dust" fill="{th["grain"]}">')
    for k in range(len(lay["letters"])):
        for sub in (0, 1):
            gs = [g for g in grains if g[0] == k and g[5] == sub]
            if not gs:
                continue
            css.append(f".L{k}{'ab'[sub]} circle{{animation-delay:{fmt(times[k] + 0.07 * sub, 3)}s}}")
            body.append(f'<g class="L{k}{"ab"[sub]}">' + "".join(
                f'<circle class="t{ti}{" c" if dark else ""}" cx="{fmt(x, 0)}" cy="{fmt(y, 0)}" r="{fmt(r, 1)}"/>'
                for _, ti, x, y, r, _s, dark in gs) + "</g>")
    css.append(f'.c{{fill:{th["clod"]}}}')
    body.append("</g>")
    # the reseau of a lunar surface camera: a grid of fine crosses on the film
    nxr, nyr = 7, 3
    cr = []
    for i in range(nxr):
        for j in range(nyr):
            x, y = W * (i + 0.5) / nxr, Hp * (j + 0.5) / nyr
            cr.append(f"M{fmt(x - 4)} {fmt(y)}h8M{fmt(x)} {fmt(y - 4)}v8")
    body.append(f'<path d="{"".join(cr)}" stroke="{th["cross"]}" stroke-opacity="{th["cross_a"]}" stroke-width="1" fill="none"/>')
    body.append("</g>")
    if cap_h:
        body.append(f'<g class="dk" transform="translate(0 {fmt(total - PAD - hd, 2)})">{desk}</g>')
        if hm:
            body.append(f'<g class="ph" transform="translate(0 {fmt(total - PAD - hm, 2)})">{mob}</g>')
    fade0, fade1 = 100 * t_end / T, 100 * (t_end + FADE) / T
    style = (
        f".k{{opacity:0;animation:{Ts} step-end infinite}}"
        f".pp{{animation:pf {Ts} linear infinite}}"
        f"@keyframes pf{{0%,{fmt(fade0, 3)}%{{opacity:1}}{fmt(fade1, 3)}%,100%{{opacity:0}}}}"
        f"circle{{opacity:0;animation:{Ts} linear infinite}}"
        + "".join(css)
        + ".ph{visibility:hidden}@media (max-width:480px){.dk{visibility:hidden}.ph{visibility:visible}}"
        "@media (prefers-reduced-motion:reduce){.k,.pp{animation:none;opacity:1}.dust{visibility:hidden}}"
    )
    label = NP.esc(f"{NAME}, pressed into the dust of the Moon." + (f" {NP.plain(CFG['role'])}" if CFG["role"] else ""))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {W} {total}" role="img" aria-label="{label}">'
        f"<title>{label}</title><style>{style}</style>" + "".join(body) + "</svg>"
    )


def main():
    t_start = time.time()
    lay = layout()
    grid = make_grid(lay)
    log(f"grid {grid.nx}x{grid.ny}, render {lay['Wr']}x{lay['Hr']}, photo {W}x{lay['Hp']}")
    h0, alb0 = terrain(lay, grid)
    fields = letter_fields(lay, grid, h0)
    log("terrain and letters")
    times, t_end, T = timeline(lay)
    templates, grains = ejecta(lay, fields, grid)
    for theme in ("dark", "light"):
        base, pressed = renders(lay, grid, h0, alb0, fields, theme)
        clips, layer = cells(lay, base, pressed)
        log(theme, "rendered")
        svg = banner(theme, lay, base, clips, layer, templates, grains, times, t_end, T)
        NP.write(theme, svg)
        log(theme, f"{len(svg) / 1024:.0f} KB")
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"], link["kind"]))
    print(f"{NAME}: {len(lay['letters'])} letters pressed, loop {T:.1f}s, {len(grains)} grains, {time.time() - t_start:.0f}s")


if __name__ == "__main__":
    main()
