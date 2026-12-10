"""The ink behind the name: simulate the drops, layer them into one seamless loop, tone it for each theme and
encode every frame as its own small WebP.

    frames = ink.make(cache_dir, budget_kb)    # {'dark': {'frames': [bytes], 'still': bytes, 'fps': 25}, 'light': ...}

The ink doesn't depend on the name, so the result is cached in cache_dir (keyed by the sources in this folder).

1. sim.c (compiled with the system C compiler) simulates each drop of drops.json on its own: stable fluids on a
   coarse water grid and two inks on a 4.5x finer grid with MacCormack advection. Drops run in parallel.
2. loop.json layers them: each drop instance repeats every loop at its own phase, with a life longer than the
   loop, so its faded tail overlaps its next entrance and the sum repeats exactly.
3. look.json tones them: Beer-Lambert absorption on white water, emission with a faint glow on dark water.
4. Every frame is encoded on its own (Pillow), so the banner can switch still frames with CSS: one long animated
   WebP plays in slow motion in Safari.
"""
import hashlib
import io
import json
import os
import platform
import shutil
import subprocess
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, zoom

HERE = os.path.dirname(os.path.abspath(__file__))
BG = {'light': np.array([255, 255, 255], float) / 255, 'dark': np.array([13, 17, 23], float) / 255}
SOURCES = ('sim.c', 'drops.json', 'loop.json', 'look.json', 'ink.py')


def _json(name):
    with open(os.path.join(HERE, name)) as fh:
        return json.load(fh)


# ---------------------------------------------------------------- 1. simulate
def compile_sim(work):
    exe = os.path.join(work, 'sim')
    cc = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
    if not cc:
        raise SystemExit('ink-bloom: needs a C compiler (cc, gcc or clang)')
    flags = ['-O3', '-ffast-math']
    if platform.machine() in ('x86_64', 'AMD64'):
        flags.append('-march=native')
    subprocess.run([cc, *flags, '-o', exe, os.path.join(HERE, 'sim.c'), '-lm'], check=True)
    return exe


def simulate(work, frames):
    """Run every drop for `frames` frames into work/drops/<name>/."""
    spec = _json('drops.json')
    exe = compile_sim(work)
    jobs = []
    for name, drop in spec['drops'].items():
        P = {**spec['base'], **drop}
        P['capture'] = frames * P['timeScale'] / P['fps'] + 1e-6
        P['warm'] = 0
        args = [f'{k}={v}' for k, v in P.items() if isinstance(v, (int, float))]
        for q in P['pours']:
            vals = [q['t'], q['dur'], q['x'], q['y'], q['r'], q['ink'][0], q['ink'][1], q['vy'], q['vx'], q['wob'], q['seed']]
            args.append('pour=' + ','.join(str(v) for v in vals))
        out = os.path.join(work, 'drops', name)
        os.makedirs(out, exist_ok=True)
        jobs.append((name, [exe, out] + args, out))

    def run(job):
        name, cmd, out = job
        r = subprocess.run(cmd, check=True, capture_output=True, text=True)
        meta = json.loads(r.stdout)
        with open(os.path.join(out, 'meta.json'), 'w') as fh:
            json.dump({'result': meta}, fh)
        return name, meta

    with ThreadPoolExecutor(len(jobs)) as pool:  # all drops at once: the OS shares the cores evenly
        for name, meta in pool.map(run, jobs):
            print(f"ink: drop {name} simulated, {meta['frames']} frames in {meta['seconds']} s", flush=True)


# ---------------------------------------------------------------- 2. compose and 3. tone
def vignette(h, w, look):
    """Ink fades out before every edge, more at the top and at the bottom (the text)."""
    y = np.linspace(0, 1, h)[:, None]
    x = np.linspace(0, 1, w)[None, :]

    def s(a, b, v):
        t = np.clip((v - a) / (b - a), 0, 1)
        return t * t * (3 - 2 * t)
    m = s(0.0, look['fadeTop'], y) * s(1.0, 1 - look['fadeBottom'], y) * s(0.0, look['fadeSide'], x) * s(1.0, 1 - look['fadeSide'], x)
    return m.astype(np.float32)


def blur(a, r):
    return gaussian_filter(a.astype(np.float32), r) if r > 0 else a


def shade(total, look):
    """A soft relief from the ink's thickness, lit from the upper left: the billows read as volumes."""
    t = blur(total, look['shadeBlur'])
    gy, gx = np.gradient(t)
    n = np.sqrt(gx * gx + gy * gy + look['shadeFlat'] ** 2)
    return ((-gx * 0.6 - gy * 0.8) / n).astype(np.float32)


def toe(d, k):
    """The faintest veils of old ink clear to water, so the clouds have space around them."""
    return d * d / (d + k) if k > 0 else d


def sat(d, cap):
    """Thick ink only gets a little thicker: the deepest indigo stays a colour, never black."""
    return cap * (1 - np.exp(-d / cap))


def tone(d, theme, look, mask):
    a = toe(d[..., 0], look['toe']) * mask
    c = toe(d[..., 1], look['toe']) * mask
    lk = look[theme]
    a, c = sat(a, lk['capIndigo']), sat(c, lk['capCoral'])
    lit = shade(a + c, look)
    if theme == 'light':
        # Ink on white water: Beer-Lambert absorption, so thin veils are pale and thick billows deep.
        tau = a[..., None] * np.array(lk['indigo'], np.float32) + c[..., None] * np.array(lk['coral'], np.float32)
        tau *= (1 + lk['relief'] * lit)[..., None]
        rgb = np.exp(-tau)
    else:
        # Luminous ink in black water: thin veils glow faintly, thick billows saturate toward pale light.
        ga, gc = lk['gain']
        light = (1 - np.exp(-a * ga))[..., None] * np.array(lk['indigo'], np.float32) + \
                (1 - np.exp(-c * gc))[..., None] * np.array(lk['coral'], np.float32)
        light *= (1 + lk['relief'] * lit)[..., None]
        g = lk['glow']
        if g[0] > 0:
            light = light + g[0] * np.stack([blur(light[..., k], g[1]) for k in range(3)], -1)
        light = 1 - np.exp(-light * lk['exposure'])
        rgb = BG['dark'] + (1 - BG['dark']) * light
    return np.clip(rgb * 255 + 0.5, 0, 255).astype(np.uint8)


class Drop:
    """One simulated drop's recorded life, read frame by frame."""

    def __init__(self, path):
        self.path = path
        with open(os.path.join(path, 'meta.json')) as fh:
            self.w, self.h = json.load(fh)['result']['read']
        self.n = len([f for f in os.listdir(path) if f.endswith('.u16')])
        # Soft edges on all four sides, so a drop placed anywhere has no seam.
        x = np.linspace(-1, 1, self.w)
        e = np.clip((1 - np.abs(x)) / 0.18, 0, 1)
        y = np.linspace(0, 1, self.h)
        v = np.clip(y / 0.04, 0, 1) * np.clip((1 - y) / 0.3, 0, 1)
        self.side = ((e * e * (3 - 2 * e))[None, :] * (v * v * (3 - 2 * v))[:, None]).astype(np.float32)[..., None]

    def frame(self, i):
        raw = np.fromfile(os.path.join(self.path, f'f{i:04d}.u16'), dtype='<u2').reshape(self.h, self.w, 2)
        return (raw.astype(np.float32) / 65535) ** 2 * 8 * self.side


def place(canvas, img, cx, top):
    H, W = canvas.shape[:2]
    h, w = img.shape[:2]
    x0, y0 = int(round(cx - w / 2)), int(round(top))
    a, b = max(0, x0), min(W, x0 + w)
    c, d = max(0, y0), min(H, y0 + h)
    if a < b and c < d:
        canvas[c:d, a:b] += img[c - y0:d - y0, a - x0:b - x0]


def compose(t, spec, drops):
    """Frame t of the loop: every drop instance at its own phase."""
    W, H = spec['size']
    n, life, fade = spec['frames'], spec['life'], spec['fadeOut']
    canvas = np.zeros((H, W, 2), np.float32)
    for inst in spec['instances']:
        d = drops[inst['drop']]
        k = (t - inst['phase']) % n
        while k < min(life, d.n):
            env = 1.0
            if k > life - fade:
                u = (life - k) / fade
                env = u * u * (3 - 2 * u)
            f = d.frame(k) * env * inst.get('gain', 1.0)
            if inst.get('mirror'):
                f = f[:, ::-1]
            if inst.get('coral') is not None:  # a far drop can carry its coral as indigo
                f = np.stack([f[..., 0] + (1 - inst['coral']) * f[..., 1], inst['coral'] * f[..., 1]], -1)
            s = inst.get('scale', 1.0)
            if s != 1.0:
                f = zoom(f, (s, s, 1), order=1)
            if inst.get('blur', 0) > 0:
                f = np.stack([gaussian_filter(f[..., c], inst['blur']) for c in range(2)], -1)
            place(canvas, f, inst['x'] * W, inst.get('y', 0) * H)
            k += n
    return canvas


def _render(args):
    """Compose loop frame t and write it toned for both themes (PNG, in work/loop/<theme>/)."""
    t, work = args
    spec, look = _json('loop.json'), _json('look.json')
    drops = {k: Drop(os.path.join(work, 'drops', k)) for k in {i['drop'] for i in spec['instances']}}
    W, H = spec['size']
    f = compose(t, spec, drops)
    mask = vignette(H, W, look)
    for theme in ('light', 'dark'):
        im = Image.fromarray(tone(f, theme, look, mask)).resize(tuple(spec['out']), Image.LANCZOS)
        im.save(os.path.join(work, 'loop', theme, f'{t:04d}.png'), compress_level=1)
    return t


# ---------------------------------------------------------------- 4. encode
def _webp(args):
    png, q = args
    buf = io.BytesIO()
    Image.open(png).convert('RGB').save(buf, 'WEBP', quality=q, method=6)
    return buf.getvalue()


def encode(work, theme, n, budget, pool):
    """Every frame at the highest quality that keeps all of them under `budget` bytes. The quality is found on
    every 6th frame first, then checked (and lowered if needed) on all of them."""
    look = _json('look.json')
    pngs = [os.path.join(work, 'loop', theme, f'{t:04d}.png') for t in range(n)]
    probe = pngs[::6]
    lo, hi = 20, look['quality']['max']
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if sum(map(len, pool.map(_webp, [(p, mid) for p in probe]))) * n / len(probe) <= budget * 0.97:
            lo = mid
        else:
            hi = mid - 1
    q = lo
    while True:
        frames = list(pool.map(_webp, [(p, q) for p in pngs]))
        size = sum(map(len, frames))
        if size <= budget or q <= 20:
            break
        q -= 2
    still = _webp((pngs[look['still']], min(92, q + 8)))
    print(f'ink: {theme}: {n} frames at q{q}, {size / 1024:.0f} KB (+ still {len(still) / 1024:.0f} KB)', flush=True)
    return frames, still, q


def make(cache, budget_kb):
    spec = _json('loop.json')
    h = hashlib.sha256()
    for name in SOURCES:
        with open(os.path.join(HERE, name), 'rb') as fh:
            h.update(name.encode() + fh.read())
    h.update(str(budget_kb).encode())
    key = h.hexdigest()[:12]
    done = os.path.join(cache, f'ink-{key}')
    n = spec['frames']
    for old in os.listdir(cache):
        if old.startswith('ink-') and old not in (os.path.basename(done), 'ink-work'):
            shutil.rmtree(os.path.join(cache, old), ignore_errors=True)
    if not os.path.exists(os.path.join(done, 'ok')):
        work = os.path.join(cache, 'ink-work')
        shutil.rmtree(work, ignore_errors=True)
        os.makedirs(work)
        simulate(work, spec['life'])
        for theme in ('light', 'dark'):
            os.makedirs(os.path.join(work, 'loop', theme))
        workers = os.cpu_count() or 1
        with ProcessPoolExecutor(workers) as pool:
            list(pool.map(_render, [(t, work) for t in range(n)], chunksize=4))
            print(f'ink: {n} loop frames composed and toned', flush=True)
            shutil.rmtree(os.path.join(work, 'drops'))
            shutil.rmtree(done, ignore_errors=True)
            for theme in ('light', 'dark'):
                frames, still, q = encode(work, theme, n, budget_kb * 1024, pool)
                os.makedirs(os.path.join(done, theme))
                for t, b in enumerate(frames):
                    with open(os.path.join(done, theme, f'f{t:04d}.webp'), 'wb') as fh:
                        fh.write(b)
                with open(os.path.join(done, f'still-{theme}.webp'), 'wb') as fh:
                    fh.write(still)
        shutil.rmtree(work)
        with open(os.path.join(done, 'ok'), 'w') as fh:
            fh.write(key)
    out = {}
    for theme in ('light', 'dark'):
        frames = []
        for t in range(n):
            with open(os.path.join(done, theme, f'f{t:04d}.webp'), 'rb') as fh:
                frames.append(fh.read())
        with open(os.path.join(done, f'still-{theme}.webp'), 'rb') as fh:
            still = fh.read()
        out[theme] = {'frames': frames, 'still': still, 'fps': spec['fps'], 'size': spec['out']}
    return out
