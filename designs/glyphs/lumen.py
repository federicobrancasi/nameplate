"""Glyphs · Lumen: the name as chiselled 3D letters in front of a dotted wall.

A warm light orbits in front of the name; the letters cast soft shadows onto the wall, and once per
loop a wave turns each letter a full turn. `render_all(lines)` returns, per frame, the luminance,
warmth, class and highlight of every sub-cell sample.
"""
import math
import os
import time
from multiprocessing import Pool

import numpy as np
from PIL import ImageFont

import engine as E
import nameplate as NP
import nptext

FONT = NP.font('Anton', 'Anton-Regular.ttf')
MONO = NP.font('JetBrainsMono', 'JetBrainsMono[wght].ttf')

# Character grid, in hero SVG units (2 units = 1 CSS px at 846 px).
WIDTH = 1692
FS = 50 / 3                        # cell 10 x 20 units: every glyph sits on whole numbers
LINE = 1.2
CW, RH = 0.6 * FS, LINE * FS
COLS = 168
SX, SY = 4, 6                      # samples per cell
GRID_X0 = (WIDTH - COLS * CW) / 2
GRID_Y0 = 10.0
NAME_W = COLS * CW
MAX_W = NAME_W - 40                # widest a line of letters may be
# A long name gets small letters; a finer grid (cells 8 x 16 or 7 x 14 units, still whole numbers, over the
# same width) keeps at least MIN_ROWS rows of characters per letter, so it stays readable.
GRIDS = (1.0, 0.8, 0.7)
MIN_ROWS = 11

CAP_TWO = 16 * RH                  # cap height of a two-line name ("FEDERICO / BRANCASI")
CAP_ONE = 22 * RH                  # a one-word name may stand taller
MARGIN = 2.5 * RH                  # wall above the first line and below the last
GAP = 3 * RH                       # between the lines, at CAP_TWO
SPACE = 0.32                       # a space between words, in caps
DEPTH, BEVEL_W, BEVEL_H = 56.0, 16.0, 12.0   # at CAP_TWO; they scale with the cap
FOCAL = 2700.0
PITCH = math.radians(-8)
WALL_Z = 150.0
FPS, SECONDS = 24, 8.0
NF = int(round(FPS * SECONDS))

CHARS = list(' .,:;-=+*#%@') + list("_^'|/\\()[]!")
RAMP = ' .:-=+*#%@'


def name_lines(name):
    """The name in capitals, one or two lines; characters Anton can't draw are folded to ASCII."""
    out = []
    for line in NP.split_two(name.upper()):
        line = ''.join(NP.fold(c).upper() if nptext.missing(FONT, c) else c for c in line)
        line = ''.join(c for c in line if c == ' ' or not nptext.missing(FONT, c))
        line = ' '.join(line.split())
        if line:
            out.append(line)
    return out or ['?']


class Layout:
    """Where the lines sit: cap height, the top of each line's cap box, and the grid's row count."""

    def __init__(self, lines):
        self.lines = lines
        f = ImageFont.truetype(FONT, 400)
        rb = f.getbbox('H')
        capref = rb[3] - rb[1]

        def width(word):  # at cap 1
            ws = [SPACE * capref if c == ' ' else f.getbbox(c)[2] - f.getbbox(c)[0] for c in word]
            return (sum(ws) + 0.13 * capref * (len(word) - 1)) / capref

        cap_max = CAP_TWO if len(lines) > 1 else CAP_ONE
        self.cap = min(cap_max, MAX_W / max(width(w) for w in lines))
        self.g = next((g for g in GRIDS if self.cap / (RH * g) >= MIN_ROWS), GRIDS[-1])
        self.fs, self.cw, self.rh = FS * self.g, CW * self.g, RH * self.g
        self.cols = int(round(COLS / self.g))
        k = self.cap / CAP_TWO
        self.depth, self.bevel_w, self.bevel_h = DEPTH * k, BEVEL_W * k, BEVEL_H * k
        self.track = 0.13 * self.cap
        gap = max(2 * RH, GAP * k)
        y, tops = MARGIN, []
        for i, word in enumerate(lines):
            boxes = [f.getbbox(c) for c in word if c != ' ']
            # round letters overshoot the cap box a little; only accents and descenders need room
            up = max([0] + [rb[1] - b[1] for b in boxes if rb[1] - b[1] > 0.04 * capref]) / capref * self.cap
            down = max([0] + [b[3] - rb[3] for b in boxes if b[3] - rb[3] > 0.04 * capref]) / capref * self.cap
            y += up
            tops.append(y)
            y += self.cap + down + (gap if i < len(lines) - 1 else 0)
        y += MARGIN
        self.rows = int(math.ceil(y / self.rh - 1e-6))
        off = (self.rows * self.rh - y) / 2
        self.tops = [t + off for t in tops]
        self.name_h = self.rows * self.rh
        self.w, self.h = self.cols * SX, self.rows * SY

    def light_pos(self, t):
        a = 2 * math.pi * t + math.radians(200)
        return np.array([NAME_W / 2 + 0.50 * NAME_W * math.cos(a),
                         self.name_h / 2 + 0.60 * self.name_h * math.sin(a), -430.0])

    def project(self, p):
        """Where a point in front of the name appears on screen (grid units)."""
        f = FOCAL / (p[2] + FOCAL)
        return np.array([NAME_W / 2 + (p[0] - NAME_W / 2) * f, self.name_h / 2 + (p[1] - self.name_h / 2) * f])


def ease(u):
    u = min(max(u, 0.0), 1.0)
    return 4 * u ** 3 if u < 0.5 else 1 - (-2 * u + 2) ** 3 / 2


def spin(line, k, t):
    """Yaw of letter k at loop time t in [0,1): one full turn per loop, as a wave."""
    start = 0.04 + 0.032 * k + 0.09 * line
    return 2 * math.pi * ease((t - start) / 0.17)


class Lumen:
    def __init__(self, lines):
        self.lay = lay = Layout(lines)
        glyphs = {c: E.letter_sdf(FONT, c, lay.cap) for c in set(''.join(lines)) if c != ' '}
        self.letters, self.meta = [], []
        reach = 140.0
        for li, word in enumerate(lines):
            ws = [lay.cap * SPACE if c == ' ' else glyphs[c]['w'] for c in word]
            total = sum(ws) + lay.track * (len(word) - 1)
            x = (NAME_W - total) / 2
            k = 0
            for c, w in zip(word, ws):
                if c != ' ':
                    Lt = E.Letter(glyphs[c], lay.depth, lay.bevel_w, lay.bevel_h)
                    Lt.base = np.array([x + w / 2, lay.tops[li] + lay.cap / 2, 0.0])
                    self.letters.append(Lt)
                    self.meta.append((li, k))
                    k += 1
                    # a turning letter reaches this far towards the camera
                    reach = max(reach, math.hypot(w / 2, lay.depth / 2 + lay.bevel_h) + 10)
                x += w + lay.track
        self.reach = reach
        self.scene = E.Scene(self.letters, WALL_Z)
        xs = (np.arange(lay.w) + 0.5) * lay.cw / SX
        ys = (np.arange(lay.h) + 0.5) * lay.rh / SY
        X, Y = np.meshgrid(xs, ys)
        self.cam = np.array([NAME_W / 2, lay.name_h / 2, -FOCAL])
        D = np.stack([X - self.cam[0], Y - self.cam[1], np.full_like(X, FOCAL)], -1).reshape(-1, 3)
        self.D = D / np.linalg.norm(D, axis=1, keepdims=True)

    def render(self, t):
        lay = self.lay
        for Lt, (li, k) in zip(self.letters, self.meta):
            Lt.c = Lt.base
            Lt.R = E.rot_y(spin(li, k, t)) @ E.rot_x(PITCH)
        sc = self.scene
        O = np.broadcast_to(self.cam, self.D.shape)
        t0 = (-self.reach - self.cam[2]) / self.D[:, 2]
        tt, hit = sc.march(O, self.D, t0, FOCAL + WALL_Z + 50, steps=110)
        P = O + self.D * tt[:, None]
        _, who = sc.sdf(P, with_id=True)
        who[~hit] = -2
        N = sc.normal(P, who)
        nz = sc.obj_normal_z(P, who)
        Lp = lay.light_pos(t)
        lv = Lp - P
        dl = np.linalg.norm(lv, axis=1, keepdims=True)
        lv /= dl
        att = 1 / (1 + (dl[:, 0] / 1050.0) ** 2)
        Pn = P + N * 0.8
        sh = sc.soft_shadow(Pn, lambda Q: ((Lp - Q) / np.linalg.norm(Lp - Q, axis=1, keepdims=True),
                                            np.linalg.norm(Lp - Q, axis=1)), k=9.0, steps=48, tmax=1400)
        ao = sc.ao(Pn, N)
        V = -self.D
        ndl = np.clip((N * lv).sum(1), 0, 1)
        hv = lv + V
        hv /= np.linalg.norm(hv, axis=1, keepdims=True)
        spec = np.clip((N * hv).sum(1), 0, 1) ** 48
        fill_dir = np.array([-0.35, -0.55, -0.75])
        fill_dir /= np.linalg.norm(fill_dir)
        fill = np.clip(N @ fill_dir, 0, 1)
        key = att * sh * (1.5 * ndl)
        hi = att * sh * 1.6 * spec
        amb = 0.10 * ao + 0.20 * fill * ao
        lum = key + hi + amb
        warm = (key + hi) / (lum + 1e-6)
        is_wall = who == -2
        cls = np.where(is_wall, 0, np.where(nz > 0.45, 1, 2)).astype(np.uint8)
        H, W = lay.h, lay.w
        return (lum.reshape(H, W).astype(np.float32), warm.reshape(H, W).astype(np.float32),
                cls.reshape(H, W), hi.reshape(H, W).astype(np.float32))


_S = None


def _init(lines):
    global _S
    _S = Lumen(lines)


def _job(i):
    return i, _S.render(i / NF)


def render_all(lines, ts=None):
    ts = list(range(NF)) if ts is None else ts
    out = [None] * len(ts)
    t0 = time.time()
    procs = int(os.environ.get('NAMEPLATE_JOBS') or 0) or min(16, os.cpu_count() or 1)
    with Pool(procs, initializer=_init, initargs=(lines,)) as pool:
        for n, (i, r) in enumerate(pool.imap_unordered(_job, ts)):
            out[ts.index(i)] = r
            if n % 48 == 0:
                print(f'  {n}/{len(ts)} frames, {time.time() - t0:.0f}s', flush=True)
    return out
