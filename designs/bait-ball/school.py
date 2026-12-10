"""A sardine bait ball: a 3D schooling simulation that mills in a slowly turning torus, cut into a seamless loop.

Run: python3 src/school.py            -> src/.build/loop.bin, src/.build/loop.json

Units are body lengths (BL) and seconds; y points up, z away from the viewer.

Every fish follows local rules of the kind measured in real schools (Couzin et al. 2002; Katz et al. 2011):
  - it keeps a little room around itself (repulsion from neighbours closer than about one body length),
  - it matches the heading of its nearest neighbours and drifts towards them (alignment and attraction,
    topological: its K nearest, and only the ones it can see: fish are blind straight behind),
  - it cruises at its own steady speed, can only turn so fast, and prefers to swim level.
The predators that herd a bait ball are not drawn; their pressure is a soft wall around the school that keeps it
in a ring around a vertical axis. Inside it nothing is prescribed: with steady speed, a limited turning rate and
alignment the school settles into a mill, a torus of fish all circling the same way, with the hollow core real
mills have (a fish cannot turn tightly enough to swim round the axis itself).

Everything that drives the school repeats every PERIOD seconds: the ring breathes (its radius and thickness),
its axis precesses a few degrees, the ball rises and sinks a little, and a slow bulge travels round the ring.
So the school at t and t + PERIOD look alike; the seam is closed like this:
  1. pick the start where the school looks most like itself one period later,
  2. match every fish at the end of the loop to a fish at the start (an optimal one-to-one matching on position
     and velocity), and over the last BLEND seconds let each fish glide onto the path of its match.
Fish look alike, so the last frame flows into the first with no fish appearing, vanishing or jumping.

What the renderer needs per frame and fish is written out: position, heading, the fish's "up" (its roll: fish
bank into turns, and each one also rolls a little on its own, which is what makes a school flash), and the
phase of its tail beat. Everything per fish is periodic in PERIOD, and is blended across the seam like the paths.
"""
import json
import os
import sys
import time

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial import cKDTree

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.environ.get('SCHOOL_DIR') or os.path.join(HERE, '.build')

N = int(os.environ.get('N', 9000))
SEED = int(os.environ.get('SEED', 3))
FPS = 24
SUB = 3
PERIOD = 8.0
L = int(round(PERIOD * FPS))
BLEND = 2.5
B = int(round(BLEND * FPS))
WARM = float(os.environ.get('WARM', 40))
RUN = float(os.environ.get('RUN', 30))

P = dict(
    v0=4.2, dv=0.35,           # cruising speed and its spread between fish (BL/s)
    K=9,                       # neighbours each fish attends to
    rr=1.9,                    # repulsion radius (BL)
    w_rep=9.0, w_ali=2.2, w_att=0.25,
    blind=-0.55,               # cos of the edge of the blind cone behind the fish
    turn=2.4,                  # max turning rate (rad/s)
    level=1.6,                 # how strongly a fish damps its climb or dive
    speed=1.5,                 # how fast a fish returns to its cruising speed
    A=29.0, H=20.0, pw=2.25,   # the ball: horizontal and vertical radius of the free zone (BL), and its shape
    core=7.5,                  # radius of the hollow core at mid-height (BL)
    wall=3.0,                  # wall stiffness (BL/s^2 per BL outside the free zone)
    noise=0.6,
)


def drive(t):
    """The slow, periodic things the predators' pressure does to the ball."""
    ph = 2 * np.pi * t / PERIOD
    tilt = np.radians(9.0)
    axis = np.array([np.sin(tilt) * np.cos(ph), np.cos(tilt), np.sin(tilt) * np.sin(ph)])
    centre = np.array([1.6 * np.sin(ph), 1.2 * np.sin(ph + 0.9), 1.0 * np.cos(ph)])
    wide = 1 + 0.05 * np.sin(ph + 0.4)
    tall = 1 + 0.12 * np.sin(2 * ph - 0.7)
    return ph, axis, centre, P['A'] * wide, P['H'] * tall


def basis(axis):
    a = axis / np.linalg.norm(axis)
    e1 = np.cross(a, [0.0, 0.0, 1.0])
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(a, e1)
    return a, e1, e2


class School:
    def __init__(self, n, seed):
        rng = np.random.default_rng(seed)
        self.rng = rng
        self.n = n
        # Start as a loose ring already circling (anticlockwise seen from above), so it settles quickly.
        th = rng.uniform(0, 2 * np.pi, n)
        r = rng.uniform(P['core'], P['A'], n)
        y = rng.normal(0, P['H'] / 2.5, n)
        self.pos = np.stack([r * np.cos(th), y, r * np.sin(th)], 1)
        tang = np.stack([-np.sin(th), np.zeros(n), np.cos(th)], 1)
        self.v0 = P['v0'] + rng.normal(0, P['dv'], n).clip(-2 * P['dv'], 2 * P['dv'])
        self.vel = tang * self.v0[:, None] + rng.normal(0, 0.3, (n, 3))
        self.t = 0.0

    def step(self, dt):
        pos, vel, n = self.pos, self.vel, self.n
        speed = np.linalg.norm(vel, axis=1) + 1e-9
        fwd = vel / speed[:, None]
        tree = cKDTree(pos)
        d, idx = tree.query(pos, k=P['K'] + 1, workers=-1)
        d, idx = d[:, 1:], idx[:, 1:]
        rel = pos[idx] - pos[:, None, :]
        unit = rel / (d[..., None] + 1e-9)
        seen = (np.einsum('nkc,nc->nk', unit, fwd) > P['blind']).astype(float)

        close = np.clip((P['rr'] - d) / P['rr'], 0, 1) ** 1.5
        rep = -(unit * close[..., None]).sum(1)
        ws = seen.sum(1, keepdims=True) + 1e-9
        ali = (vel[idx] * seen[..., None]).sum(1) / ws - vel
        att = (unit * (seen * (d > P['rr']))[..., None]).sum(1) / ws

        ph, axis, centre, A, Hv = drive(self.t)
        a, e1, e2 = basis(axis)
        p = pos - centre
        h = np.einsum('nc,c->n', p, a)
        q = p - h[:, None] * a
        rho = np.linalg.norm(q, axis=1) + 1e-9
        qh = q / rho[:, None]
        # A slow bulge travels round the ball: it shifts shape as well as breathing.
        ang = np.arctan2(np.einsum('nc,c->n', p, e2), np.einsum('nc,c->n', p, e1))
        Al = A * (1 + 0.09 * np.sin(2 * ang - ph))
        Hv = Hv * (1 + 0.12 * np.sin(ang + ph + 0.6))
        # The outer wall: an ellipsoid. Outside it a fish is pushed back in, harder the further out it is.
        # A superellipsoid (exponent pw): rounder than a cylinder, fuller than an ellipsoid at the rim, where a
        # circling school crowds.
        pw = P['pw']
        ur, uh = rho / Al, np.abs(h) / Hv
        g = (ur ** pw + uh ** pw) ** (1 / pw)
        out = np.clip(g - 1, 0, None) * Al
        gr = ur ** (pw - 1) / Al
        gh = np.sign(h) * uh ** (pw - 1) / Hv
        gl = np.hypot(gr, gh) + 1e-9
        wall = -P['wall'] * out[:, None] * (gr[:, None] * qh + gh[:, None] * a) / gl[:, None]
        # The core: a fish that drifts in towards the axis is nudged back out (mills have a hollow centre).
        core = P['core'] * (1 - 0.35 * (h / Hv) ** 2)
        wall += P['wall'] * np.clip(core - rho, 0, None)[:, None] * qh

        acc = (P['w_rep'] * rep + P['w_ali'] * ali + P['w_att'] * att + wall
               + self.rng.normal(0, P['noise'], (n, 3)))
        acc[:, 1] -= P['level'] * vel[:, 1]
        acc += P['speed'] * (self.v0 - speed)[:, None] * fwd

        new = vel + acc * dt
        ns = np.linalg.norm(new, axis=1) + 1e-9
        nf = new / ns[:, None]
        # Limited turning: rotate the heading towards the wanted one by at most turn * dt.
        cosang = np.clip((fwd * nf).sum(1), -1, 1)
        ang = np.arccos(cosang)
        lim = P['turn'] * dt
        over = ang > lim
        if over.any():
            perp = nf[over] - cosang[over, None] * fwd[over]
            perp /= np.linalg.norm(perp, axis=1)[:, None] + 1e-9
            nf[over] = np.cos(lim) * fwd[over] + np.sin(lim) * perp
        ns = np.clip(ns, 0.5 * self.v0, 1.8 * self.v0)
        self.vel = nf * ns[:, None]
        self.pos = pos + self.vel * dt
        self.t += dt


def run():
    os.makedirs(BUILD, exist_ok=True)
    school = School(N, SEED)
    dt = 1 / (FPS * SUB)
    t0 = time.time()
    while school.t < WARM - 1e-9:
        school.step(dt)
    # Start recording at a whole number of periods, so frame f has loop phase f / L.
    while round(school.t * FPS) % L:
        for _ in range(SUB):
            school.step(dt)
    tstart = school.t
    total = int(round(RUN * FPS))
    raw = np.zeros((total, N, 3), np.float32)
    for f in range(total):
        raw[f] = school.pos
        for _ in range(SUB):
            school.step(dt)
    print(f'simulated {school.t:.0f}s of {N} fish in {time.time() - t0:.0f}s (recording from t={tstart:.2f})', flush=True)
    np.save(os.path.join(BUILD, 'raw.npy'), raw)
    return raw, tstart


def view_hist(raw):
    """A coarse side view of the school (density in x-y) plus its mean depth, to compare frames."""
    gx, gy = 28, 12
    out = []
    for f in range(raw.shape[0]):
        x, y, z = raw[f, :, 0], raw[f, :, 1], raw[f, :, 2]
        hst, _, _ = np.histogram2d(x, y, bins=[gx, gy], range=[[-32, 32], [-16, 16]])
        out.append(np.concatenate([hst.ravel() / N, [z.mean() / 20]]))
    return np.array(out)


def velocity(raw, f):
    return (raw[f + 1] - raw[f - 1]) * FPS / 2


def seam(raw):
    total = raw.shape[0]
    views = view_hist(raw)
    best = None
    for a in range(1, total - L - B - 2):
        c = sum(np.abs(views[a + s] - views[a + L + s]).sum() for s in range(0, B + 1, 6))
        if best is None or c < best[1]:
            best = (a, c)
    a, c = best
    b = a + L
    print(f'best loop: frames {a}..{b}, mismatch {c:.3f}', flush=True)
    mid = B // 2
    pe, ve = raw[b + mid], velocity(raw, b + mid)
    ps, vs = raw[a + mid], velocity(raw, a + mid)
    # Cost: squared distance, plus heading mismatch weighted as if it were half a second of swimming apart.
    cost = ((pe[:, None, :] - ps[None, :, :]) ** 2).sum(-1) + 0.25 * ((ve[:, None, :] - vs[None, :, :]) ** 2).sum(-1)
    _, perm = linear_sum_assignment(cost)
    glide = np.linalg.norm(pe - ps[perm], axis=1)
    print(f'matching: mean glide {glide.mean():.2f} BL, 95% under {np.percentile(glide, 95):.2f} BL', flush=True)
    return a, b, perm


def periodic_rolls(rng, n):
    """Each fish's own small roll and its tail beat: sums of whole harmonics of PERIOD, so they loop."""
    k = rng.integers(2, 6, (n, 2))
    amp = np.stack([rng.uniform(0.04, 0.16, n), rng.uniform(0.02, 0.08, n)], 1)
    phase = rng.uniform(0, 2 * np.pi, (n, 2))
    tail_k = rng.integers(22, 30, n)  # tail beats per loop (about 3 Hz)
    tail_ph = rng.uniform(0, 2 * np.pi, n)
    return k, amp, phase, tail_k, tail_ph


def wave_roll(p, u):
    """Flash waves. Schools under threat roll and dive in waves that run through them (Doran et al. 2022); a roll
    tilts a fish's mirror flank up into the light, so the wave shows as a band of silver. Here three slanted bands
    run round the ball against the mill, three times per loop. The roll is a function of where a fish is and of the
    loop phase only, so it passes through the seam as smoothly as the fish do."""
    ph, axis, centre, _, _ = drive(u / FPS)
    a, e1, e2 = basis(axis)
    q = p - centre
    h = np.einsum('nc,c->n', q, a)
    th = np.arctan2(np.einsum('nc,c->n', q, e2), np.einsum('nc,c->n', q, e1))
    w = np.sin(3 * th + 0.2 * h + 3 * ph)
    return WAVE * w ** 3


WAVE = 0.42


def main():
    # Recording starts on a whole period, so raw frame f has drive phase f / L.
    # `python3 src/school.py again` reuses the last run (src/.build/raw.npy) and only redoes the loop.
    raw = np.load(os.path.join(BUILD, 'raw.npy')) if 'again' in sys.argv else run()[0]
    a, b, perm = seam(raw)
    rng = np.random.default_rng(SEED + 100)
    k, amp, phase, tail_k, tail_ph = periodic_rolls(rng, N)
    size = rng.normal(1.0, 0.08, N).clip(0.8, 1.2)

    def own_roll(u):
        """Own roll (rad) and tail phase at loop time u (seconds since the loop start)."""
        w = 2 * np.pi * u / PERIOD
        roll = (amp * np.sin(k * w + phase)).sum(1)
        tail = tail_k * w + tail_ph
        return roll, tail

    pos = np.zeros((L, N, 3), np.float32)
    vel = np.zeros((L, N, 3), np.float32)
    acc = np.zeros((L, N, 3), np.float32)
    roll = np.zeros((L, N), np.float32)
    tail_s = np.zeros((L, N), np.float32)
    tail_c = np.zeros((L, N), np.float32)
    sz = np.zeros((L, N), np.float32)
    for u in range(L):
        f = a + B + u
        p, v = raw[f], velocity(raw, f)
        ac = (raw[f + 1] - 2 * raw[f] + raw[f - 1]) * FPS * FPS
        r, tl = own_roll((u + B) / FPS)
        ts, tc, s = np.sin(tl), np.cos(tl), size
        if f >= b:
            # Glide onto the matched fish's path one period earlier (smootherstep: no jolt at either end).
            x = (f - b) / B
            w = x * x * x * (x * (x * 6 - 15) + 10)
            g = f - L
            p = p + (raw[g][perm] - p) * w
            v = v + (velocity(raw, g)[perm] - v) * w
            ac2 = (raw[g + 1] - 2 * raw[g] + raw[g - 1]) * FPS * FPS
            ac = ac + (ac2[perm] - ac) * w
            r = r + (r[perm] - r) * w
            ts = ts + (ts[perm] - ts) * w
            tc = tc + (tc[perm] - tc) * w
            s = s + (s[perm] - s) * w
        # The flash wave is a function of where the fish is drawn and of the loop phase: no blending needed.
        r = r + wave_roll(p.astype(np.float64), f)
        pos[u], vel[u], acc[u], roll[u], tail_s[u], tail_c[u], sz[u] = p, v, ac, r, ts, tc, s
    # Rotate so the last frame is followed by frame 0; frames are written in loop order.
    out = np.concatenate([pos, vel, acc, roll[..., None], tail_s[..., None], tail_c[..., None], sz[..., None]], -1)
    out = out.astype(np.float32)  # (L, N, 13)
    out.tofile(os.path.join(BUILD, 'loop.bin'))
    # Check the seam: how far each fish moves between consecutive frames, and through the wrap, where fish i of
    # the last frame continues as fish perm[i] of the first.
    step = np.linalg.norm(np.diff(pos, axis=0), axis=2)
    wrap = np.linalg.norm(pos[0][perm] - pos[-1], axis=1)
    print(f'per-frame motion: median {np.median(step):.3f} BL, 99th pct {np.percentile(step, 99):.3f} BL; '
          f'through the wrap: median {np.median(wrap):.3f} BL, 99th pct {np.percentile(wrap, 99):.3f} BL')
    json.dump({'N': N, 'frames': L, 'fps': FPS, 'period': PERIOD, 'stride': 13, 'a': int(a), 'b': int(b),
               'seed': SEED, 'params': P}, open(os.path.join(BUILD, 'loop.json'), 'w'))


if __name__ == '__main__':
    main()
