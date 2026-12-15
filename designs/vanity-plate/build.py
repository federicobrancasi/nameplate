#!/usr/bin/env python3
"""Vanity Plate: the name stamped into an embossed metal licence plate.

    node bin/nameplate.mjs build --name "Ada Lovelace" --designs vanity-plate

The plate is rendered as a height field (numpy/scipy): the sheet with a rolled edge and a gentle warp, a raised
border bead, the name in fixed-pitch plate-die capitals and the small state line and slogan (the role) stamped up
with rounded bevels, bolt slots with domed chrome screws, two registration stickers (this month, this year) and
a chrome dealer frame whose bottom bar carries the website. Ink sits only on the raised tops and the slopes keep
the sheet colour, as on a roller-inked plate. Lambert + Blinn-Phong shading, a studio environment for the chrome,
ambient occlusion and ray-marched cast shadows; the picture is baked into one WebP. A second, sparse WebP holds
the raw (uninked) tops: on load a vector ink roller rolls across and a clip that follows it uncovers the inked
plate. Then, now and then, a light glints across the relief (a vector band masked by the plate's bevel map).
Pure CSS keyframes on static images, so Safari plays it at full speed.
"""
import base64
import datetime
import io
import math
import re
import unicodedata

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi

import nameplate as NP
from nptext import text_path, measure

CFG = NP.config()
NAME = CFG["name"]

F_NAME = NP.font("BarlowCondensed", "BarlowCondensed-Bold.ttf")
F_SMALL = NP.font("BarlowCondensed", "BarlowCondensed-SemiBold.ttf")

W = 846
SS = 4          # px per unit while rendering
R = 2           # px per unit in the banner's image
CAP = 0.7       # Barlow's cap height, in em

THEMES = {
    "light": {
        "sheet": (0.960, 0.765, 0.170), "ink": (0.085, 0.085, 0.095), "emph": (0.72, 0.12, 0.09),
        "hole": (0.10, 0.10, 0.11), "panel": (0.035, 0.035, 0.04), "shadow": 0.34, "amb": 0.52,
        "env": 1.0, "lamp": (1.04, 0.92), "glint": 0.85,
        "roller": ("#060607", "#26262b", "#7d7d86"), "page": "#ffffff",
    },
    "dark": {
        "sheet": (0.085, 0.170, 0.330), "ink": (0.965, 0.730, 0.220), "emph": (0.975, 0.950, 0.880),
        "hole": (0.012, 0.016, 0.024), "panel": (0.02, 0.022, 0.03), "shadow": 0.6, "amb": 0.50,
        "env": 0.86, "lamp": (1.16, 0.72), "glint": 0.8,
        "roller": ("#4a3306", "#c98f1c", "#ffe7a8"), "page": "#0d1117",
    },
}
STICKERS = ["#cf3a2c", "#24924a", "#1f6bd0", "#e27618", "#0d8a8c", "#7b45bd"]  # one colour a year, from 2026


# ----------------------------------------------------------------------------------------------- layout


def split_role(role):
    """The role as two halves, the state line (top) and the slogan (bottom): [(text, emph)] runs each.
    Splits after a comma near the middle if there is one, else at the most even word boundary."""
    words, cur = [], []
    for text, em in NP.spans(role):
        for ch in text:
            if ch == " ":
                if cur:
                    words.append(cur)
                cur = []
            else:
                cur.append((ch, em))
    if cur:
        words.append(cur)
    if not words:
        return [], []

    def runs(ws):
        out = []
        for k, w in enumerate(ws):
            seq = ([(" ", w[0][1] and ws[k - 1][-1][1])] if k else []) + w
            for ch, em in seq:
                if out and out[-1][1] == em:
                    out[-1] = (out[-1][0] + ch, em)
                else:
                    out.append((ch, em))
        return out
    if len(words) == 1:
        return runs(words), []
    total = sum(len(w) for w in words) + len(words) - 1
    best, acc = None, 0
    for i in range(1, len(words)):
        acc += len(words[i - 1]) + 1
        score = abs(acc - (total - acc))
        if words[i - 1][-1][0] in ",;:":
            score -= total * 0.2
        if best is None or score < best[0]:
            best = (score, i)
    return runs(words[:best[1]]), runs(words[best[1]:])


def layout():
    g = {}
    web = CFG["website"].upper()
    FX0, FX1, FY0 = 3.0, 843.0, 3.0
    side = 9.0
    bottom = 25.0 if web else side + 2
    OX0, OX1, OY0 = FX0 + side, FX1 - side, FY0 + side
    g.update(FX0=FX0, FX1=FX1, FY0=FY0, OX0=OX0, OX1=OX1, OY0=OY0, PX0=OX0 - 5, PX1=OX1 + 5, PY0=OY0 - 5,
             frad=15.0, orad=8.0, rad=12.0, bead_in=11.5, bead_w=2.6, web=web)
    inner = OX1 - OX0

    # the name: fixed-pitch cells, like plate dies; a word space is a narrower cell
    name = " ".join(NAME.upper().split())
    cell_em, space = 0.46, 0.7
    avail = inner - 2 * 28

    def cells(s):
        return sum(space if ch == " " else 1 for ch in s)
    lines = [name]
    size = min(avail / (cells(name) * cell_em), 80 / CAP)
    if size * CAP < 46 and " " in name:
        two = [s.upper() for s in NP.split_two(name)]
        s2 = min(avail / (max(cells(s) for s in two) * cell_em), 62 / CAP)
        if s2 > size * 1.15:
            lines, size = two, s2
    cap = size * CAP
    g.update(lines=lines, nsize=size, ncap=cap, cell=size * cell_em, space=space)

    # the role: state line on top, slogan at the bottom
    top, bot = split_role(CFG["role"]) if CFG["role"] else ([], [])
    g["top"], g["bot"] = top, bot
    band_cap, pad, gap = 17.5, 14.0, 13.0
    g["slot_dx"] = 86.0
    band_avail = inner - 2 * (g["slot_dx"] + 10 + 12)

    def width(runs, s, tr):
        t = "".join(x for x, _ in runs).upper()
        return measure(F_SMALL, t, s) + tr * s * max(0, len(t) - 1)
    for key in ("top", "bot"):
        s, tr = band_cap / CAP, 0.13
        if g[key]:
            if width(g[key], s, tr) > band_avail:
                tr = 0.07
                w = width(g[key], s, tr)
                if w > band_avail:
                    s *= band_avail / w
        g[key + "_size"], g[key + "_track"] = s, tr
    y = OY0 + pad
    g["band1"] = y + band_cap / 2
    y += band_cap + gap
    def accent(line):
        return 0.17 * size if any(unicodedata.decomposition(ch) for ch in line if ch.isalpha()) else 0
    g["baselines"] = []
    for i, line in enumerate(lines):
        y += accent(line) + (cap * 0.28 if i else 0) + cap
        g["baselines"].append(y)
    y = g["baselines"][-1] + gap
    g["band2"] = y + band_cap / 2
    y += band_cap + pad
    g["OY1"] = y
    g["PY1"] = y + 5
    g["FY1"] = y + bottom
    g["H"] = math.ceil(g["FY1"] + 10)
    sx = g["slot_dx"]
    g["slots"] = [(OX0 + sx, g["band1"]), (OX1 - sx, g["band1"]), (OX0 + sx, g["band2"]), (OX1 - sx, g["band2"])]
    return g


# ----------------------------------------------------------------------------------------------- render helpers


def smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def sd_round_rect(X, Y, x0, y0, x1, y1, r):
    """Signed distance to a rounded rectangle (negative inside)."""
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hx, hy = (x1 - x0) / 2 - r, (y1 - y0) / 2 - r
    qx, qy = np.abs(X - cx) - hx, np.abs(Y - cy) - hy
    return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r


def sdf(mask):
    """Signed distance in units (positive inside) from an 8-bit coverage mask at SS px/unit."""
    m = mask > 127
    inside = ndi.distance_transform_edt(m)
    outside = ndi.distance_transform_edt(~m)
    a = mask.astype(np.float32) / 255.0
    return (inside - outside + a - 0.5) / SS


def cov(d):
    """Anti-aliased coverage from a distance in units (positive inside)."""
    return np.clip(d * SS + 0.5, 0, 1)


_fonts = {}


def pil_font(path, size_px):
    key = (path, round(size_px))
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(path, round(size_px))
    return _fonts[key]


def draw_glyph(img, ch, font, x_px, base_px, sx=1.0):
    """Draw one character with its origin at x_px (squeezed by sx around it), baseline at base_px."""
    if sx >= 0.999:
        ImageDraw.Draw(img).text((x_px, base_px), ch, font=font, fill=255, anchor="ls")
        return
    l, t, r, b = font.getbbox(ch, anchor="ls")
    pad = 4
    tmp = Image.new("L", (int(r - l) + 2 * pad, int(b - t) + 2 * pad), 0)
    ImageDraw.Draw(tmp).text((pad - l, pad - t), ch, font=font, fill=255, anchor="ls")
    tmp = tmp.resize((max(1, round(tmp.width * sx)), tmp.height), Image.LANCZOS)
    region = Image.new("L", img.size, 0)
    region.paste(tmp, (round(x_px + (l - pad) * sx), round(base_px + t - pad)))
    img.paste(Image.fromarray(np.maximum(np.asarray(img), np.asarray(region))))


def name_mask(g, size):
    """The characters at SS px/unit, each centred in its fixed-pitch cell (wide ones squeezed to fit)."""
    m = Image.new("L", size, 0)
    f = pil_font(F_NAME, g["nsize"] * SS)
    cell = g["cell"] * SS
    for line, base in zip(g["lines"], g["baselines"]):
        widths = [cell * (g["space"] if ch == " " else 1) for ch in line]
        x = (W * SS - sum(widths)) / 2
        for ch, cw in zip(line, widths):
            if ch != " ":
                l, t, r, b = f.getbbox(ch, anchor="ls")
                ink = r - l
                sx = min(1.0, cell * 0.84 / ink) if ink > 0 else 1.0
                draw_glyph(m, ch, f, x + cw / 2 - (l + ink / 2) * sx, base * SS, sx)
            x += cw
    return np.asarray(m)


def spaced(img, runs, font_path, size, track, xc, yc, emph_img=None):
    """Tracked capitals centred on (xc, yc) in units. Emphasised runs also go into emph_img."""
    f = pil_font(font_path, size * SS)
    text = [(t.upper(), em) for t, em in runs]
    n = sum(len(t) for t, _ in text)
    total = sum(f.getlength(c) for t, _ in text for c in t) + track * size * SS * (n - 1)
    x = xc * SS - total / 2
    base = (yc + size * CAP / 2) * SS
    for t, em in text:
        for c in t:
            if c != " ":
                draw_glyph(img, c, f, x, base)
                if em and emph_img is not None:
                    draw_glyph(emph_img, c, f, x, base)
            x += f.getlength(c) + track * size * SS
    return total / SS


def noise(shape, sigma, rng):
    n = rng.standard_normal(shape).astype(np.float32)
    n = ndi.gaussian_filter(n, sigma)
    return n / (n.std() + 1e-6)


def lowfreq(shape, sigma_px, rng, k=8):
    small = (max(4, shape[0] // k), max(4, shape[1] // k))
    n = noise(small, sigma_px / k, rng)
    return np.asarray(Image.fromarray(n).resize((shape[1], shape[0]), Image.BICUBIC))


def shift(a, dx, dy):
    return ndi.shift(a, (dy, dx), order=1, mode="nearest")


def hex3(col):
    return np.array([int(col[i:i + 2], 16) / 255 for i in (1, 3, 5)], np.float32)


# ----------------------------------------------------------------------------------------------- the render


def stickers(g):
    """Two registration stickers in the top corners: this month (left) and this year (right), both in the year's
    colour, with a serial number in small print."""
    today = datetime.date.today()
    w, h = 44.0, 26.0
    y0 = g["band1"] - h / 2
    n = sum(ord(ch) * (i + 1) for i, ch in enumerate(NAME))
    return [(g["OX0"] + 12, y0, w, h, today.strftime("%b").upper(), f"{n % 9000 + 1000} {today.month:02d}",
             STICKERS[(today.year - 2026) % len(STICKERS)]),
            (g["OX1"] - 12 - w, y0, w, h, today.strftime("%y"), f"{(n * 7) % 90000 + 10000}",
             STICKERS[(today.year - 2026) % len(STICKERS)])]


def render(g):
    """Heights, materials and masks at SS px/unit, shared by both themes."""
    Hpx, Wpx = g["H"] * SS, W * SS
    ys, xs = np.mgrid[0:Hpx, 0:Wpx].astype(np.float32)
    X, Y = (xs + 0.5) / SS, (ys + 0.5) / SS
    rng = np.random.default_rng(sum(map(ord, NAME)) * 7 + 155)

    # the sheet: rolled edge, a gentle warp, a fine grain
    d_plate = -sd_round_rect(X, Y, g["PX0"], g["PY0"], g["PX1"], g["PY1"], g["rad"])
    h = -1.1 * (1 - smooth(d_plate / 4.5))
    h += 0.6 * lowfreq((Hpx, Wpx), 42 * SS, rng)
    h += 0.016 * noise((Hpx, Wpx), 0.5 * SS, rng)

    # border bead
    bd = np.abs(d_plate - g["bead_in"])
    bead = np.where(bd < g["bead_w"], 0.5 * (1 + np.cos(np.pi * np.clip(bd / g["bead_w"], 0, 1))), 0.0)

    # the name
    nm = name_mask(g, (Wpx, Hpx))
    sd_n = sdf(nm)
    k = g["ncap"] / 66
    D, B = float(np.clip(2.8 * k, 1.8, 3.2)), float(np.clip(2.2 * k, 1.4, 2.5))
    t_name = smooth(sd_n / B)
    h_name = D * (t_name + 0.08 * smooth((sd_n - B) / 5.0))

    # state line and slogan
    bm, em = Image.new("L", (Wpx, Hpx), 0), Image.new("L", (Wpx, Hpx), 0)
    for key, yc in (("top", g["band1"]), ("bot", g["band2"])):
        if g[key]:
            spaced(bm, g[key], F_SMALL, g[key + "_size"], g[key + "_track"], W / 2, yc, em)
    sd_b = sdf(np.asarray(bm))
    t_band = smooth(sd_b / 0.85)
    em = np.asarray(em)

    raised = np.maximum.reduce([1.9 * bead, h_name, 1.35 * t_band])
    h = h + raised

    # stickers: flat vinyl on the sheet
    stick = np.zeros_like(h)
    stick_rgb = np.zeros(h.shape + (3,), np.float32)
    for (x0, y0, w, hh, label, serial, col) in stickers(g):
        d = -sd_round_rect(X, Y, x0, y0, x0 + w, y0 + hh, 2.2)
        c = cov(d)
        tm = Image.new("L", (Wpx, Hpx), 0)
        spaced(tm, [(label, False)], F_NAME, 17.0, 0.03, x0 + w / 2, y0 + 10.6)
        spaced(tm, [(serial, False)], F_SMALL, 5.6, 0.14, x0 + w / 2, y0 + hh - 4.4)
        txt = np.asarray(tm).astype(np.float32) / 255
        rim = np.clip((1.3 - d) * SS, 0, 1) * c
        white = np.maximum(rim, txt)
        weave = 1 + 0.05 * np.sin((X - Y * 0.9) * (2 * np.pi / 1.6))
        sheen = 1 + 0.16 * smooth(1 - (Y - y0) / hh - 0.35 * (X - x0) / w) - 0.05
        tint = hex3(col)[None, None, :] * (weave * sheen)[..., None]
        rgb = tint * (1 - white[..., None]) + np.array([0.97, 0.97, 0.95])[None, None, :] * (sheen * white)[..., None]
        stick_rgb = np.where(c[..., None] > 0, rgb, stick_rgb)
        stick = np.maximum(stick, c)
    h = h + 0.22 * stick

    rn = noise((Hpx, Wpx), 0.8 * SS, rng)
    ink = np.maximum.reduce([
        smooth((t_name - 0.74 + 0.035 * rn) / 0.12),
        smooth((t_band - 0.70 + 0.04 * rn) / 0.16),
        smooth((bead - 0.50 + 0.05 * rn) / 0.22),
    ]) * (1 - stick)
    emph = ink * (em > 0)

    # bolt slots with domed chrome screws
    hole = np.zeros_like(h)
    screw = np.zeros_like(h)
    h_screw = np.zeros_like(h)
    for (sx_, sy_), ang in zip(g["slots"], rng.uniform(0, math.pi, len(g["slots"]))):
        hw, hh = 10.0, 4.8
        hole = np.maximum(hole, cov(-sd_round_rect(X, Y, sx_ - hw, sy_ - hh, sx_ + hw, sy_ + hh, hh)))
        rr = np.hypot(X - sx_, Y - sy_)
        Rh = 6.6
        dome = np.sqrt(np.clip(1 - (rr / Rh) ** 2, 0, 1))
        c = cov(Rh - rr)
        u = (X - sx_) * math.cos(ang) + (Y - sy_) * math.sin(ang)
        v = -(X - sx_) * math.sin(ang) + (Y - sy_) * math.cos(ang)
        groove = (1 - smooth((np.abs(v) - 0.5) / 0.45)) * (np.abs(u) < Rh * 0.8)
        hs = 2.4 + 1.7 * dome - 1.2 * groove * dome
        h_screw = np.where(c > 0, np.maximum(h_screw, hs), h_screw)
        screw = np.maximum(screw, c)
    hole_only = hole * (1 - screw)
    h = np.where(screw > 0, np.maximum(h, h_screw), h) - 2.5 * hole_only

    # the chrome frame on top: a rounded bar around the plate, a black strip with chrome letters at the bottom
    d_out = -sd_round_rect(X, Y, g["FX0"], g["FY0"], g["FX1"], g["FY1"], g["frad"])
    d_open = sd_round_rect(X, Y, g["OX0"], g["OY0"], g["OX1"], g["OY1"], g["orad"])
    ring = np.minimum(d_out, d_open)
    frame = cov(ring)
    tube = 4.5
    prof = np.sqrt(np.clip(1 - (1 - np.clip(ring / tube, 0, 1)) ** 2, 0, 1))
    h_frame = 3.2 + tube * prof + 0.2 * lowfreq((Hpx, Wpx), 30 * SS, rng)
    panel = np.zeros_like(h)
    letters = np.zeros_like(h)
    if g["web"]:
        lm = Image.new("L", (Wpx, Hpx), 0)
        yc = (g["OY1"] + g["FY1"]) / 2 + 0.5
        tw = spaced(lm, [(g["web"], False)], F_SMALL, 13.0, 0.32, W / 2, yc)
        pw = tw + 44
        d_pan = -sd_round_rect(X, Y, W / 2 - pw / 2, yc - 8.2, W / 2 + pw / 2, yc + 8.2, 8.2)
        panel = cov(d_pan)
        h_frame = h_frame - 2.2 * smooth(d_pan / 1.2)
        letters = np.asarray(lm).astype(np.float32) / 255
        sd_l = sdf(np.asarray(lm))
        h_frame = h_frame + 1.6 * smooth(sd_l / 0.6) * panel
        letters = letters * panel
    h = np.where(frame > 0, h * (1 - frame) + h_frame * frame, h)
    alpha = cov(d_out)
    chrome = np.maximum(screw * (1 - frame), frame * (1 - panel + letters * panel))
    edge = 1 - 0.4 * (1 - smooth(d_out / 0.9))
    black = frame * panel * (1 - letters)
    return dict(h=h, alpha=alpha, plate=cov(d_plate) * (1 - frame), ink=ink * (1 - frame), emph=emph * (1 - frame),
                hole=hole_only * (1 - frame), chrome=chrome, black=black, edge=edge, stick=stick * (1 - frame),
                stick_rgb=stick_rgb, D=D, X=X, Y=Y, Hu=g["H"])


def normals(h):
    gy, gx = np.gradient(h, 1.0 / SS)
    inv = 1 / np.sqrt(gx * gx + gy * gy + 1)
    return -gx * inv, -gy * inv, inv


def env(nx, ny, nz, Y, Hu, theme):
    """A studio for the chrome: bright sky above, a soft wall ahead, a dark horizon band, a warm floor. The
    elevation also drifts with height on the picture, as if seen through a lens: flat chrome fades downwards."""
    ry, rz = 2 * nz * ny, 2 * nz * nz - 1
    el = np.arctan2(-ry, np.maximum(rz, 1e-3)) + 0.55 * (0.45 - Y / Hu)
    sky, wall = np.array([1.0, 1.0, 1.0]), np.array([0.70, 0.72, 0.77])
    dark, floor = np.array([0.07, 0.075, 0.09]), np.array([0.44, 0.41, 0.38])
    e = el[..., None]
    c = np.where(e > 0.12, wall + (sky - wall) * smooth((e - 0.12) / 0.4),
                 np.where(e > -0.14, wall,
                          np.where(e > -0.45, wall + (dark - wall) * smooth((-0.14 - e) / 0.2),
                                   dark + (floor - dark) * smooth((-0.45 - e) / 0.4))))
    return c * THEMES[theme]["env"]


def shade(geo, theme, inked=True, grainy=True):
    c = THEMES[theme]
    h = geo["h"]
    nx, ny, nz = normals(h)
    L = np.array([-0.42, -0.62, 0.66])
    L = L / np.linalg.norm(L)
    ndl = nx * L[0] + ny * L[1] + nz * L[2]
    diff = c["amb"] + (1 - c["amb"]) * np.clip(ndl, 0, None) / L[2]
    Hv = (L + np.array([0, 0, 1.0]))
    Hv = Hv / np.linalg.norm(Hv)
    ndh = np.clip(nx * Hv[0] + ny * Hv[1] + nz * Hv[2], 0, 1)

    blur = ndi.gaussian_filter(h, 2.2 * SS)
    ao = 1 - 0.55 * np.clip((blur - h) / geo["D"], 0, 1)
    d2 = math.hypot(L[0], L[1])
    dirx, diry, slope = L[0] / d2, L[1] / d2, L[2] / d2
    horizon = np.full_like(h, -1e9)
    for t in np.arange(0.5, 8.0, 0.5):
        horizon = np.maximum(horizon, shift(h, -dirx * t * SS, -diry * t * SS) - t * slope)
    shadow = 1 - 0.45 * smooth((horizon - h) / 0.9)

    rng = np.random.default_rng(7)
    grain = 1 + 0.03 * noise(h.shape, 0.35 * SS, rng) if grainy else np.ones_like(h)
    mott = 1 + 0.025 * noise(h.shape, 3 * SS, rng)
    a_ink = geo["ink"][..., None] if inked else 0.0
    a_emph = geo["emph"][..., None] if inked else 0.0
    alb = np.array(c["sheet"], np.float32)[None, None, :] * grain[..., None]
    alb = alb * (1 - a_ink) + (np.array(c["ink"], np.float32)[None, None, :] * mott[..., None]) * a_ink
    alb = alb * (1 - a_emph) + (np.array(c["emph"], np.float32)[None, None, :] * mott[..., None]) * a_emph
    st = geo["stick"][..., None]
    alb = alb * (1 - st) + geo["stick_rgb"] * st
    hole = geo["hole"][..., None]
    alb = alb * (1 - hole) + np.array(c["hole"], np.float32)[None, None, :] * hole

    # light: by day a soft key from the top left; at night the plate lamp above the middle
    X, Y = geo["X"], geo["Y"]
    t0, t1 = c["lamp"]
    if theme == "dark":
        r2 = ((X - W / 2) / (W * 0.46)) ** 2 + ((Y + 30) / (geo["Hu"] * 1.25)) ** 2
        fall = t1 + (t0 - t1) * np.exp(-r2)
    else:
        fall = t0 + (t1 - t0) * smooth(Y / geo["Hu"]) - 0.04 * (X / W)

    p = 28.0
    base = Hv[2] ** p
    spec = np.clip((ndh ** p - base) / (1 - base), 0, 1)
    ks = 0.28 + 0.3 * (geo["ink"] if inked else 0)
    rgb = alb * (diff * ao * shadow * fall)[..., None] + (ks * spec * shadow)[..., None]

    # chrome and the black strip
    hl = np.clip(ndh, 0, 1) ** 90
    chrome = env(nx, ny, nz, geo["Y"], geo["Hu"], theme) * (0.55 + 0.45 * ao * shadow)[..., None] + (1.1 * hl)[..., None]
    chrome = chrome * geo["edge"][..., None]
    ch = geo["chrome"][..., None]
    rgb = rgb * (1 - ch) + chrome * ch
    blk = np.array(c["panel"])[None, None, :] * (diff * ao)[..., None] + (0.6 * spec + 0.5 * hl)[..., None]
    bk = geo["black"][..., None]
    rgb = rgb * (1 - bk) + blk * bk
    return np.clip(rgb, 0, 1)


def down(a):
    f = SS // R
    Hh, Ww = a.shape[0] // f, a.shape[1] // f
    a = a[:Hh * f, :Ww * f]
    return a.reshape((Hh, f, Ww, f) + a.shape[2:]).mean(axis=(1, 3))


def bake(geo, theme, inked=True, only=None):
    """RGBA at R px/unit. With `only`, just those pixels (the raw tops) and no drop shadow."""
    rgb = shade(geo, theme, inked, grainy=only is None)
    a0 = geo["alpha"]
    if only is None:
        sh = ndi.gaussian_filter(shift(a0, 0, 3.4 * SS), 3.6 * SS) * THEMES[theme]["shadow"]
        a = a0 + (1 - a0) * sh
        pm = rgb * a0[..., None]
    else:
        a = only * a0
        pm = rgb * a[..., None]
    a2, pm2 = down(a), down(pm)
    rgb2 = np.where(a2[..., None] > 1e-4, pm2 / np.maximum(a2[..., None], 1e-4), 0)
    out = np.dstack([np.clip(rgb2, 0, 1), np.clip(a2, 0, 1)])
    return Image.fromarray((out * 255 + 0.5).astype(np.uint8))


def glint_mask(geo):
    """Where a passing light catches: bevels, the bead, the chrome; a little everywhere. 8-bit, R px/unit."""
    nx, ny, nz = normals(geo["h"])
    s = np.clip((1 - nz) * 3.2, 0, 1) * (1 - geo["hole"])
    s = np.maximum(s, 0.16) * geo["alpha"]
    s = np.maximum(s, 0.55 * geo["chrome"])
    img = Image.fromarray((np.clip(down(s), 0, 1) * 255).astype(np.uint8)).convert("RGB")
    return img.resize((img.width // 2, img.height // 2), Image.BOX)


def webp(img, q, aq=100):
    buf = io.BytesIO()
    img.save(buf, "WEBP", quality=q, alpha_quality=aq, method=6)
    return buf.getvalue()


# ----------------------------------------------------------------------------------------------- SVG


def fmt(v, nd=2):
    s = f"{v:.{nd}f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def uri(data, mime="image/webp"):
    return f"data:{mime};base64," + base64.b64encode(data).decode()


def roller_svg(theme, g):
    """An ink brayer seen from above: the inked rubber roller across the plate, its wire yoke and a wooden
    handle trailing to the left. Drawn with the roller's axis at x = 0."""
    H = g["H"]
    y0, y1 = 1.5, H - 1.5
    ym = (g["FY0"] + g["FY1"]) / 2
    rw = 32
    hx0, hx1 = -262, -136
    yoke = (f"M-{rw / 2 - 4} {fmt(y0 + 3.5)}H-{rw / 2 + 8}C-68 {fmt(y0 + 3.5)} -96 {fmt(ym - 5)} {hx1 + 4} {fmt(ym - 5)}"
            f"M-{rw / 2 - 4} {fmt(y1 - 3.5)}H-{rw / 2 + 8}C-68 {fmt(y1 - 3.5)} -96 {fmt(ym + 5)} {hx1 + 4} {fmt(ym + 5)}")
    handle = (f"M{hx1} {fmt(ym - 7.5)}L{hx0 + 46} {fmt(ym - 10.5)}C{hx0 + 14} {fmt(ym - 11.5)} {hx0} {fmt(ym - 9)} {hx0} {fmt(ym)}"
              f"C{hx0} {fmt(ym + 9)} {hx0 + 14} {fmt(ym + 11.5)} {hx0 + 46} {fmt(ym + 10.5)}L{hx1} {fmt(ym + 7.5)}Z")
    body = (f'<path d="{yoke}" fill="none" stroke="{{o}}" stroke-width="6.4" stroke-linecap="round"/>'
            f'<path d="{yoke}" fill="none" stroke="{{s}}" stroke-width="4" stroke-linecap="round"/>'
            f'<path d="{handle}" fill="{{h}}"/>'
            f'<rect x="{hx1 - 3}" y="{fmt(ym - 9)}" width="15" height="18" rx="2.5" fill="{{f}}"/>'
            f'<rect x="-{rw / 2}" y="{fmt(y0 + 2.5)}" width="{rw}" height="{fmt(y1 - y0 - 5)}" rx="7" fill="{{r}}"/>'
            f'<rect x="-{rw / 2 - 5}" y="{fmt(y0)}" width="{rw - 10}" height="6" rx="2" fill="{{f}}"/>'
            f'<rect x="-{rw / 2 - 5}" y="{fmt(y1 - 6)}" width="{rw - 10}" height="6" rx="2" fill="{{f}}"/>')
    paint = {"o": "#2b2d31", "s": "#cfd2d8", "h": "url(#hd)", "f": "url(#cp)", "r": "url(#cy)"}
    main = shadow = body
    for k, v in paint.items():
        main = main.replace("{" + k + "}", v)
        shadow = shadow.replace("{" + k + "}", "#000")
    grain = "".join(f'<path d="M{hx1 - 6} {fmt(ym + dy)}C{hx1 - 50} {fmt(ym + dy * 1.25 + 1)} {hx0 + 70} {fmt(ym + dy * 1.3 - 1)} {hx0 + 20} {fmt(ym + dy * 1.15)}" '
                    f'fill="none" stroke="#3a1c06" stroke-opacity=".28" stroke-width=".8"/>' for dy in (-4.5, 1.5, 5.5))
    gloss = (f'<rect x="-{rw / 2 - 8}" y="{fmt(y0 + 12)}" width="4" height="{fmt(y1 - y0 - 24)}" rx="2" fill="#fff" opacity=".5"/>'
             f'<rect x="-{rw / 2 - 3}" y="{fmt(y0 + 12)}" width="1.5" height="{fmt(y1 - y0 - 24)}" rx=".75" fill="#fff" opacity=".18"/>'
             f'<path d="M{hx1 - 4} {fmt(ym - 5.5)}L{hx0 + 46} {fmt(ym - 8)}C{hx0 + 22} {fmt(ym - 8.6)} {hx0 + 8} {fmt(ym - 7)} {hx0 + 5} {fmt(ym - 4)}" '
             f'fill="none" stroke="#fff" stroke-opacity=".35" stroke-width="2" stroke-linecap="round"/>')
    return (f'<g class="rl"><g opacity="{0.2 if theme == "light" else 0.5}" transform="translate(8 7)">{shadow}</g>'
            f'{main}{grain}{gloss}</g>')


def banner_svg(theme, g, painted, raw, gmask):
    c = THEMES[theme]
    H = g["H"]
    label = NAME + (". " + NP.plain(CFG["role"]) if CFG["role"] else "")
    r0, r1, r2 = c["roller"]
    T0, DUR, END = 0.4, 2.6, W + 300
    ease = "cubic-bezier(.45,.05,.55,.95)"
    css = f"""
.rv,.rl{{animation:rv {DUR}s {T0}s {ease} both}}
.gl{{animation:gl 7s {T0 + DUR + 0.5:.1f}s cubic-bezier(.35,0,.65,1) infinite both}}
@keyframes rv{{from{{transform:translateX(-24px)}}to{{transform:translateX({END}px)}}}}
@keyframes gl{{0%{{transform:translateX(-240px)}}34%,100%{{transform:translateX({W + 200}px)}}}}
@media (prefers-reduced-motion:reduce){{.raw,.rl,.gls{{visibility:hidden}}.rv,.rl,.gl{{animation:none}}}}
"""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="{NP.esc(label)}">
<title>{NP.esc(label)}</title>
<style>{css}</style>
<defs>
<clipPath id="rc"><rect class="rv" x="0" y="0" width="{END + 60}" height="{H}"/></clipPath>
<linearGradient id="cy" x1="0" x2="1"><stop offset="0" stop-color="{r0}"/><stop offset=".22" stop-color="{r1}"/><stop offset=".36" stop-color="{r2}"/><stop offset=".5" stop-color="{r1}"/><stop offset="1" stop-color="{r0}"/></linearGradient>
<linearGradient id="cp" x1="0" x2="1"><stop offset="0" stop-color="#5a5d63"/><stop offset=".35" stop-color="#f1f2f5"/><stop offset=".6" stop-color="#9a9ea6"/><stop offset="1" stop-color="#45484e"/></linearGradient>
<linearGradient id="yk" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#f3f4f7"/><stop offset=".5" stop-color="#9ca0a8"/><stop offset="1" stop-color="#e2e4e8"/></linearGradient>
<linearGradient id="hd" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#8a4a1c"/><stop offset=".28" stop-color="#c98a4e"/><stop offset=".55" stop-color="#a5622c"/><stop offset="1" stop-color="#4f2809"/></linearGradient>
<linearGradient id="gg" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity="{c['glint']}"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
<mask id="gm" maskUnits="userSpaceOnUse" x="0" y="0" width="{W}" height="{H}"><image width="{W}" height="{H}" xlink:href="{uri(gmask)}"/></mask>
</defs>
<image width="{W}" height="{H}" xlink:href="{uri(painted)}"/>
<g clip-path="url(#rc)"><image class="raw" width="{W}" height="{H}" xlink:href="{uri(raw)}"/></g>
<g class="gls" mask="url(#gm)"><g transform="skewX(-24)"><rect class="gl" x="0" y="0" width="230" height="{H}" fill="url(#gg)"/></g></g>
{roller_svg(theme, g)}
</svg>"""


def link_svg(theme, label):
    """A small plate: the sheet, a bead, the label in raised plate capitals and two tiny bolts."""
    c = THEMES[theme]
    hexc = lambda t: "#%02x%02x%02x" % tuple(round(min(1, v) * 255) for v in t)
    sheet, ink = hexc(c["sheet"]), hexc(c["ink"])
    size = 15.5
    text = label.upper()
    d, w, _, _ = text_path(F_NAME, text, size, tracking=0.07 * size)
    d = re.sub(r"-?\d+\.\d+", lambda m: fmt(float(m.group()), 1), d)
    pad = 26
    Wb, Hb = math.ceil(w + 2 * pad), 32
    base = Hb / 2 + size * CAP / 2
    hi = "#fff7d6" if theme == "light" else "#4a6fae"
    lo = "#5a4200" if theme == "light" else "#000"
    bolt = lambda x: (f'<circle cx="{fmt(x)}" cy="{Hb / 2}" r="3.2" fill="url(#b)"/>'
                      f'<path d="M{fmt(x - 2)} {Hb / 2 - 0.9}l4 1.8" stroke="#3b3e44" stroke-width=".9"/>')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{Wb}" height="{Hb}" viewBox="0 0 {Wb} {Hb}" role="img" aria-label="{NP.esc(label)}">'
        f'<defs><radialGradient id="b" cx=".35" cy=".3" r=".8"><stop offset="0" stop-color="#fff"/><stop offset=".5" stop-color="#a9adb5"/><stop offset="1" stop-color="#4b4f56"/></radialGradient>'
        f'<linearGradient id="s" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".22"/><stop offset=".5" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".14"/></linearGradient><path id="t" d="{d}"/></defs>'
        f'<rect x=".5" y=".5" width="{Wb - 1}" height="{Hb - 1}" rx="6" fill="{sheet}"/>'
        f'<rect x=".5" y=".5" width="{Wb - 1}" height="{Hb - 1}" rx="6" fill="url(#s)"/>'
        f'<rect x="3.6" y="3.6" width="{Wb - 7.2}" height="{Hb - 7.2}" rx="3.5" fill="none" stroke="{hi}" stroke-opacity=".7" stroke-width="1"/>'
        f'<rect x="4.2" y="4.2" width="{Wb - 7.6}" height="{Hb - 7.6}" rx="3.5" fill="none" stroke="{ink}" stroke-width="1.3"/>'
        f'{bolt(12)}{bolt(Wb - 12)}'
        f'<g transform="translate({pad} {fmt(base)})">'
        f'<use href="#t" fill="{hi}" fill-opacity=".9" transform="translate(-.6 -.6)"/>'
        f'<use href="#t" fill="{lo}" fill-opacity=".45" transform="translate(.7 .8)"/>'
        f'<use href="#t" fill="{ink}"/></g></svg>'
    )


def main():
    g = layout()
    geo = render(g)
    gm = webp(glint_mask(geo), 50)
    for theme in ("dark", "light"):
        painted = bake(geo, theme, inked=True)
        raw = bake(geo, theme, inked=False, only=ndi.maximum_filter(geo["ink"], size=5))
        # the raw tops show for two seconds only: half resolution is plenty
        pb, rb = webp(painted, 80), webp(raw.resize((raw.width // 2, raw.height // 2), Image.BOX), 55, 60)
        svg = banner_svg(theme, g, pb, rb, gm)
        NP.write(theme, svg)
        print(f"{theme}: banner {len(svg) // 1024} KB (painted {len(pb) // 1024}, raw {len(rb) // 1024}, glint {len(gm) // 1024})")
        for i, link in enumerate(CFG["links"]):
            NP.write_link(i, theme, link_svg(theme, link["label"]))
    print(f"{NAME}: {len(g['lines'])} line(s), cap {g['ncap']:.1f}, H {g['H']}")


if __name__ == "__main__":
    main()
