"""Smoke in the wind tunnel: trace streaklines (pulsed smoke wires), one red dye line and fine seeding particles
through the recorded flow, and render a seamless loop of frames for both themes.

    loop = smoke.find_loop(work, meta)         the period (and start) where the flow best repeats itself
    smoke.render(work, meta, loop, L, scale)   ->  work/frames-<theme>/f0000.png ...

The loop is seamless by construction: the velocity field is made periodic (period T) by blending the recording
with itself one period later over a short window at the start, and every emitter releases smoke on a schedule
that repeats with the same period. After a warm-up longer than the longest life of any particle, the frame at
time t and the frame at t + T are identical.
"""
import os

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

import geometry

SCENE = geometry.SCENE
HERO = SCENE['hero']
STYLE = SCENE['smoke']


def load_raw(work, meta):
	cw, ch = meta['size']
	return np.memmap(os.path.join(work, 'field.f16'), dtype=np.float16, mode='r').reshape(-1, 2, ch, cw)


# ---------------------------------------------------------------- choosing the loop
def find_loop(work, meta):
	"""The stretch of recorded flow that best repeats itself (one or more shedding periods), and how many frames
	the loop gets so the smoke drifts at the original's calm speed (in whole seconds, so the smoke's pulses loop)."""
	raw = load_raw(work, meta)
	(ox, oy), cell, rate = meta['origin'], meta['cell'], meta['rate']
	blend = int(STYLE['blend'] * rate)
	n = raw.shape[0]
	lo, hi = STYLE['periods']
	tmax = min(int(hi * rate), n - blend - 1)
	tmin = min(int(lo * rate), tmax)
	# compare the wake and the flow around the letters, at a quarter of the resolution
	step = max(1, round(4 / cell))
	x0, x1 = int((60 - ox) / cell), int((846 - ox) / cell)
	y0, y1 = int((40 - oy) / cell), int((340 - oy) / cell)
	small = np.stack([raw[i, :, y0:y1:step, x0:x1:step].astype(np.float32) for i in range(n)]).reshape(n, -1)
	norm = np.mean(np.sum((small - small.mean(0)) ** 2, 1))
	best = None
	for T in range(tmin, tmax + 1):
		d = np.sum((small[:n - T] - small[T:]) ** 2, 1) / norm   # d[s] = |F[s] - F[s + T]|^2
		c = np.convolve(d, np.ones(blend) / blend, 'valid')    # mean over the blend window starting at s
		s = int(np.argmin(c))
		if best is None or c[s] < best[0]:
			best = (float(c[s]), T, s)
	score, T, s0 = best
	fps = STYLE['fps']
	frames = int(np.clip(round(T * fps / (rate * STYLE['speed']) / fps), *STYLE['seconds'])) * fps
	print(f'wind-tunnel: loop of {T / rate:.2f} s of flow (mismatch {score:.3f}) in {frames / fps:g} s', flush=True)
	return dict(start=s0, period=T, blend=blend, score=score, frames=frames)


# ---------------------------------------------------------------- the periodic field
class Field:
	def __init__(self, work, meta, loop, mask):
		raw = load_raw(work, meta)
		(self.ox, self.oy), self.cell = meta['origin'], meta['cell']
		self.cw, self.ch = meta['size']
		self.rate = meta['rate']
		self.T = T = loop['period']
		# play the recording slower or faster: the loop (one period of the recording) lasts exactly loop['frames'] frames
		self.speed = T * STYLE['fps'] / (self.rate * loop['frames'])
		s0, B = loop['start'], loop['blend']
		scale = meta['px_per_s']   # lattice units (cells per step) -> px per second
		P = np.empty((T, 2, self.ch * self.cw), np.float32)
		for k in range(T):
			a = raw[s0 + k].astype(np.float32)
			if k < B:
				w = k / B
				w = w * w * (3 - 2 * w)
				a = w * a + (1 - w) * raw[s0 + k + T].astype(np.float32)
			P[k] = a.reshape(2, -1) * scale * self.speed
		self.P = P
		self.uinf = meta['u'] * scale * self.speed
		s = SCENE['sim']
		i0, j0 = int(round((self.ox - s['x0']) / self.cell)), int(round((self.oy - s['y0']) / self.cell))
		self.solid = mask[j0:j0 + self.ch, i0:i0 + self.cw].ravel()

	def vel(self, x, y, t):
		s = t * self.rate * self.speed
		k0 = int(np.floor(s))
		ft = s - k0
		k0 %= self.T
		k1 = (k0 + 1) % self.T
		gx = (x - self.ox) / self.cell - 0.5
		gy = (y - self.oy) / self.cell - 0.5
		inside = (gx >= 0) & (gx < self.cw - 1) & (gy >= 0) & (gy < self.ch - 1)
		gx = np.clip(gx, 0, self.cw - 1.001)
		gy = np.clip(gy, 0, self.ch - 1.001)
		i = gx.astype(np.int32)
		j = gy.astype(np.int32)
		fx = gx - i
		fy = gy - j
		idx = j * self.cw + i
		taps = ((0, (1 - fx) * (1 - fy)), (1, fx * (1 - fy)), (self.cw, (1 - fx) * fy), (self.cw + 1, fx * fy))
		out = []
		for c in (0, 1):
			a, b = self.P[k0, c], self.P[k1, c]
			v = 0
			for o, w in taps:
				v = v + w * ((1 - ft) * a[idx + o] + ft * b[idx + o])
			out.append(v)
		u, v = out
		return np.where(inside, u, self.uinf), np.where(inside, v, 0)

	def in_solid(self, x, y):
		gx = np.clip(((x - self.ox) / self.cell).astype(np.int32), 0, self.cw - 1)
		gy = np.clip(((y - self.oy) / self.cell).astype(np.int32), 0, self.ch - 1)
		return self.solid[gy * self.cw + gx]


# ---------------------------------------------------------------- rendering helpers
def splat(acc, W, H, x0, y0, x1, y1, mass, S, step=0.7):
	"""Spread each segment's mass evenly along it, bilinearly, into acc (H*W floats)."""
	if len(x0) == 0:
		return
	L = np.hypot(x1 - x0, y1 - y0) * S
	n = np.maximum(1, np.ceil(L / step)).astype(np.int64)
	seg = np.repeat(np.arange(len(n)), n)
	start = np.repeat(np.cumsum(n) - n, n)
	t = (np.arange(n.sum()) - start + 0.5) / n[seg]
	px = (x0[seg] + (x1 - x0)[seg] * t) * S - 0.5
	py = (y0[seg] + (y1 - y0)[seg] * t) * S - 0.5
	w = (mass / n)[seg]
	ok = (px >= 0) & (px < W - 1) & (py >= 0) & (py < H - 1)
	px, py, w = px[ok], py[ok], w[ok]
	i = px.astype(np.int64)
	j = py.astype(np.int64)
	fx = px - i
	fy = py - j
	k = j * W + i
	size = W * H
	acc += np.bincount(k, w * (1 - fx) * (1 - fy), size)
	acc += np.bincount(k + 1, w * fx * (1 - fy), size)
	acc += np.bincount(k + W, w * (1 - fx) * fy, size)
	acc += np.bincount(k + W + 1, w * fx * fy, size)


def smooth(a, lo, hi):
	t = np.clip((a - lo) / (hi - lo), 0, 1)
	return t * t * (3 - 2 * t)


# ---------------------------------------------------------------- the run
def render(work, meta, loop, L, mask, S):
	"""Trace the smoke through one loop and write every frame, toned for both themes, at S px per hero px."""
	themes = ['dark', 'light']
	st = STYLE
	F = Field(work, meta, loop, mask)
	fps = st['fps']
	sub = st['sub']              # substeps per frame
	dt = 1 / (fps * sub)
	nframes = loop['frames']
	life = st['life']
	Lsub = int(life / dt)
	oy, VH = HERO['view']        # the hero shows y in [oy, oy + VH] of the tunnel
	W, H = int(round(HERO['w'] * S)), int(round(VH * S))
	for theme in themes:
		os.makedirs(os.path.join(work, f'frames-{theme}'), exist_ok=True)
	ro = SCENE['obstacle'] * L['pitch']

	# streak emitters: a rake upstream, one red dye port on the full stop
	rake = st['rake']
	ys = np.arange(rake['y0'], rake['y1'] + 1e-6, rake['dy'])
	sx, sy = L['stop']
	dye = st['dye']
	emit_x = np.concatenate([np.full(len(ys), rake['x'], np.float64), [sx + ro + dye['dx']]])
	emit_y = np.concatenate([ys.astype(np.float64), [sy + dye['dy']]])
	NE = len(emit_x)
	X = np.zeros((NE, Lsub))
	Y = np.zeros((NE, Lsub))
	A = np.zeros((NE, Lsub), bool)
	M = np.ones((NE, Lsub))
	# pulsed smoke: each line carries soft beads of denser smoke, so the flow is seen moving even where it is steady
	pu = st['pulse']
	assert (nframes * sub) % pu['period'] == 0, 'pulse period must divide the loop'
	pphase = np.random.default_rng(3).uniform(0, 1, NE)
	Tsub = nframes * sub

	# seeding particles, as in particle image velocimetry: each appears once per loop at a fixed place and time,
	# drifts with the flow for a short life and fades out, so the motion shows everywhere, even inside the wake
	pv = st['piv']
	NP = pv['n']
	prng = np.random.default_rng(11)
	p_phase = prng.integers(0, Tsub, NP)
	p_x0 = prng.uniform(-10, HERO['w'] + 10, NP)
	p_y0 = prng.uniform(oy - 10, oy + VH + 10, NP)
	p_b = prng.uniform(0.3, 1.0, NP) ** 1.5
	Lp = int(pv['life'] / dt)
	PX = np.zeros(NP)
	PY = np.zeros(NP)
	PA = np.zeros(NP, bool)
	PG = np.zeros(NP, np.int64)          # age in substeps
	trail = []
	warm = max(Lsub, nframes * sub) + 4
	total = warm + Tsub

	# vignette (hero px): soft edges, and an elliptical fall-off like a light sheet lighting the middle of the tunnel
	gx = (np.arange(W) + 0.5) / S
	gy = (np.arange(H) + 0.5) / S + oy
	vg = st['vignette']
	vx = smooth(gx, 0, vg['left']) * (1 - smooth(gx, HERO['w'] - vg['right'], HERO['w']))
	vy = smooth(gy, oy, oy + vg['top']) * (1 - smooth(gy, oy + VH - vg['bottom'], oy + VH))
	vign = np.outer(vy, vx)
	el = vg['ellipse']   # [centre x, half width, half height, inner radius]
	ru = (gx - el[0]) / el[1]
	rv = (gy - (oy + VH / 2)) / el[2]
	vign *= 1 - smooth(np.sqrt(rv[:, None] ** 2 + ru[None, :] ** 2), el[3], 1)
	# quieter smoke inside the lines of the name, so the letters stay clean (the channel between them stays bright)
	quiet = np.ones((H, W))
	qa, qs = st['quiet']['amount'], st['quiet']['soft'] * L['pitch'] / HERO['pitch']
	p = L['pitch']
	for line in range(L['lines']):
		xs = [x for x, y, k in L['dots'] if k == line]
		ys = [y for x, y, k in L['dots'] if k == line]
		if not xs:
			continue
		x0, x1 = min(xs) - 0.5 * p, max(xs) + 0.5 * p
		y0, y1 = min(ys) - 0.5 * p, max(ys) + 0.5 * p
		box = np.outer(smooth(gy, y0 - qs, y0 + qs) * (1 - smooth(gy, y1 - qs, y1 + qs)),
					   smooth(gx, x0 - qs, x0 + qs) * (1 - smooth(gx, x1 - qs, x1 + qs)))
		quiet *= 1 - qa * box
	vign *= quiet

	bands = st['bands']        # [[age_s, sigma_px], ...] mass is interpolated between neighbouring bands
	frame = 0
	for n in range(total):
		t = (n - warm) * dt
		# emit
		col = n % Lsub
		X[:, col] = emit_x
		Y[:, col] = emit_y
		A[:, col] = True
		ph = (n / pu['period'] + pphase) % 1
		M[:, col] = 1 - pu['depth'] + pu['depth'] * (0.5 + 0.5 * np.cos(2 * np.pi * ph)) ** pu['sharp']
		if NP:
			born = p_phase == (n % Tsub)
			PX[born], PY[born], PA[born], PG[born] = p_x0[born], p_y0[born], True, 0
			PA &= PG < Lp
			PA[born] &= F.in_solid(p_x0[born], p_y0[born]) == 0
		# advect (midpoint)
		for (QX, QY, QA) in ((X, Y, A), (PX, PY, PA)):
			px, py = QX[QA], QY[QA]
			u, v = F.vel(px, py, t)
			u2, v2 = F.vel(px + 0.5 * dt * u, py + 0.5 * dt * v, t + 0.5 * dt)
			px = px + dt * u2
			py = py + dt * v2
			QX[QA] = px
			QY[QA] = py
			dead = (px > HERO['w'] + 30) | (py < -40) | (py > HERO['h'] + 40) | (F.in_solid(px, py) > 0)
			QA[QA] = ~dead
		if NP:
			PG += 1
			trail.append((PX.copy(), PY.copy(), PA.copy()))
			if len(trail) > pv['streak'] + 1:
				trail.pop(0)
		if n < warm or (n - warm) % sub != sub - 1:
			continue
		f = (n - warm) // sub
		# ---- render frame f
		age = ((n - np.arange(Lsub)) % Lsub) * dt          # age of each column
		order = np.argsort(age)                              # youngest first
		a0 = order[:-1]
		a1 = order[1:]
		layers = [np.zeros(W * H) for _ in bands]
		redacc = np.zeros(W * H)
		for e in range(NE):
			ok = A[e, a0] & A[e, a1]
			if not ok.any():
				continue
			i0, i1 = a0[ok], a1[ok]
			x0, y0, x1, y1 = X[e, i0], Y[e, i0] - oy, X[e, i1], Y[e, i1] - oy
			seglen = np.hypot(x1 - x0, y1 - y0)
			keep = seglen < st['maxseg']
			ag = age[i0][keep]
			m = (0.5 * (M[e, i0] + M[e, i1]))[keep]
			m *= 1 - smooth(ag, life * 0.72, life * 0.98)
			if e == NE - 1:
				m *= smooth(ag, 0, dye['fadein'])
				splat(redacc, W, H, x0[keep], y0[keep], x1[keep], y1[keep], m * dye['mass'], S)
				continue
			# split mass between neighbouring age bands
			for b in range(len(bands)):
				lo = bands[b - 1][0] if b else -1
				mid = bands[b][0]
				hi = bands[b + 1][0] if b + 1 < len(bands) else 1e9
				wgt = np.where(ag < mid, np.clip((ag - lo) / max(mid - lo, 1e-6), 0, 1), np.clip((hi - ag) / max(hi - mid, 1e-6), 0, 1))
				if b == 0:
					wgt = np.where(ag < mid, 1, wgt)
				if b == len(bands) - 1:
					wgt = np.where(ag >= mid, 1, wgt)
				sel = wgt > 0
				splat(layers[b], W, H, x0[keep][sel], y0[keep][sel], x1[keep][sel], y1[keep][sel], (m * wgt)[sel], S)
		dens = np.zeros((H, W))
		for (age_s, sig), Lr in zip(bands, layers):
			dens += gaussian_filter(Lr.reshape(H, W), sig * S / 1.75)
		red_d = gaussian_filter(redacc.reshape(H, W), dye['sigma'] * S / 1.75)
		glow = gaussian_filter(dens, st['glow'] * S)
		piv = np.zeros((H, W))
		if NP:
			(qx0, qy0, qa0), (qx1, qy1, qa1) = trail[0], trail[-1]
			ok = qa0 & qa1
			life_t = PG[ok] / Lp
			env = np.sin(np.pi * np.clip(life_t, 0, 1)) ** 0.7
			acc = np.zeros(W * H)
			splat(acc, W, H, qx0[ok], qy0[ok] - oy, qx1[ok], qy1[ok] - oy, p_b[ok] * env * pv['mass'], S, step=0.5)
			piv = gaussian_filter(acc.reshape(H, W), pv['sigma'] * S)
		for theme in themes:
			th = st['themes'][theme]
			bg = np.array(th['bg'], np.float32) / 255
			ink = np.array(th['smoke'], np.float32) / 255
			red = np.array(th['red'], np.float32) / 255
			g = st['gain'] * th.get('gain', 1)
			I = (1 - np.exp(-g * dens)) * th['smoke_max'] + (1 - np.exp(-g * glow)) * th['glow']
			I = I + (1 - np.exp(-pv.get('gain', 1) * piv)) * th.get('piv_max', 0)
			I = np.clip(I, 0, 1) * vign
			R = (1 - np.exp(-dye['gain'] * red_d)) * th['red_max'] * vign
			img = bg[None, None] * (1 - I[..., None]) + ink[None, None] * I[..., None]
			img = img * (1 - R[..., None]) + red[None, None] * R[..., None]
			Image.fromarray(np.clip(img * 255 + 0.5, 0, 255).astype(np.uint8)).save(
				os.path.join(work, f'frames-{theme}', f'f{f:04d}.png'), compress_level=1)
		frame += 1
		if frame % 50 == 0:
			print(f'wind-tunnel: smoke frame {frame}/{nframes}', flush=True)
	return W, H
