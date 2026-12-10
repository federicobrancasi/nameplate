// A 3D flocking model of a starling murmuration, after Reynolds' boids (1987) and Hemelrijk and
// Hildenbrandt's StarDisplay (2011): every bird copies the heading of, and keeps close to, its 7 nearest
// neighbours (a topological rule, as Ballerini et al. measured in real starlings), keeps a little room
// around itself, turns back in when it finds itself on the edge of the flock, prefers level flight at the
// flock's altitude, cruises at a steady speed and turns only so fast.
//
// That makes the flock a thin, wide sheet. What shapes it: the altitude the birds hold is a slow swell
// that travels across the sky, so the sheet ripples and folds, and wherever a fold turns edge-on to the
// viewer it reads as a dark ribbon. The flock is led along a slow closed path over the roost, and an unseen
// falcon cuts through it twice per loop, so it splits, pours and flows back together.
//
// World units are CSS pixels at the flock's mean distance, and seconds. x points right, y up, z away
// (horizontally). The viewer stands below, looking up by `pitch`. Everything that drives the flock repeats
// with the loop period, so the state after one period is close to the state at the start;
// simulate.mjs closes the remaining gap.

export const MODEL = {
	N: 14000,
	K: 7,              // topological neighbours
	rSep: 8,           // personal space
	breathe: 0.3,      // personal space swells and shrinks by this much over a loop: the cloud breathes
	breathePhase: 2.6, // timed so it opens up high in the sky and draws tight as it sweeps low
	wSep: 1400,
	wAli: 2.4,
	wCoh: 1.0,
	wEdge: 240,        // birds on the edge (all neighbours on one side) turn back in, horizontally
	wGlobal: 0.08,     // a weak pull to the flock's centre, so stragglers rejoin
	wLevel: 2.2,       // damp climbing and diving
	wAlt: 3.2,         // hold the altitude of the swell
	v0: 120, vMin: 85, vMax: 210, wSpeed: 1.4,
	aMax: 1100,        // turn and speed-change limit (px/s²)
	noise: 60,         // individual wandering (px/s², Ornstein-Uhlenbeck)
	period: 10,        // seconds; the loop length
	pitch: 0.5,        // radians the viewer looks up
	// The swell: altitude = sum of travelling waves over (x, z), each a whole number of cycles per loop.
	swell: [
		{ a: 46, kx: 0.0105, kz: 0.006, n: 1, ph: 0.3 },
		{ a: 30, kx: -0.006, kz: 0.0125, n: -2, ph: 2.1 },
		{ a: 18, kx: 0.019, kz: -0.009, n: 3, ph: 4.0 },
	],
	// The slow path over the roost (centre, amplitudes).
	roost: { x: 0, y: 0, z: 30, ax: 250, ay: 55, az: 55, w: 0.5, cap: 170 },
	// The walls of the visible sky, in the viewer's frame (screen-aligned x/y, depth d).
	walls: { x: 350, yTop: 56, yBottom: -120, dNear: -220, dFar: 240, w: 14 },
	// The falcon: two passes per loop, at these phases, through the flock's centre.
	falcon: { passes: [0.2, 0.68], speed: 640, reach: 90, w: 4200, span: 950 },
};

export function rng(seed) {
	let a = seed >>> 0;
	return () => {
		a = (a + 0x6d2b79f5) | 0;
		let t = Math.imul(a ^ (a >>> 15), 1 | a);
		t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
		return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
	};
}

const TAU = Math.PI * 2;

/** The viewer's frame: right, up and forward unit vectors in world coordinates. */
export function viewBasis(m = MODEL) {
	const c = Math.cos(m.pitch), s = Math.sin(m.pitch);
	return { right: [1, 0, 0], up: [0, c, -s], fwd: [0, s, c] };
}

/** World position -> viewer frame (x right, y up on screen, d depth from the mean distance). */
export function toView(m, x, y, z) {
	const c = Math.cos(m.pitch), s = Math.sin(m.pitch);
	return [x, y * c - z * s, y * s + z * c];
}

export function roostAt(m, t) {
	const r = m.roost, p = TAU * t / m.period;
	// A lazy figure of eight: across the sky and back, climbing on one side and diving on the other.
	return [
		r.x + r.ax * Math.sin(p) + 0.15 * r.ax * Math.sin(2 * p + 0.7),
		r.y + r.ay * Math.sin(2 * p + 0.6),
		r.z + r.az * Math.cos(p + 0.4),
	];
}

export function swellAt(m, x, z, t) {
	let h = 0, dx = 0, dz = 0;
	const p = TAU * t / m.period;
	for (const w of m.swell) {
		const a = w.kx * x + w.kz * z - w.n * p + w.ph;
		h += w.a * Math.sin(a);
		dx += w.a * w.kx * Math.cos(a);
		dz += w.a * w.kz * Math.cos(a);
	}
	return [h, dx, dz];
}

/** The falcon's position and velocity at time t, passing through the flock centre c, or null between passes. */
export function falconAt(m, t, c) {
	const f = m.falcon;
	const ph = ((t / m.period) % 1 + 1) % 1;
	const dur = f.span / f.speed / m.period;
	for (let i = 0; i < f.passes.length; i++) {
		let u = ph - f.passes[i];
		if (u < 0) u += 1;
		if (u > dur) continue;
		const s = (u / dur - 0.5) * f.span;
		// Each pass comes from a different side, stooping slightly.
		const ang = i === 0 ? 0.35 : Math.PI - 0.6;
		const dx = Math.cos(ang), dy = -0.3, dz = Math.sin(ang);
		const n = Math.hypot(dx, dy, dz);
		const d = [dx / n, dy / n, dz / n];
		return { i, p: [c[0] + d[0] * s, c[1] + d[1] * s, c[2] + d[2] * s], v: d.map(x => x * f.speed) };
	}
	return null;
}

/**
 * The acceleration of birds i0 .. i1 - 1 in this step (and their wandering). Birds don't affect each other within a
 * step, so slices can run in parallel (simulate.mjs runs them on worker threads) and give exactly the same flock.
 * S: the shared arrays (pos, vel, wan, acc, G = this step's random kicks, gridStart, gridItems, cellOf) and P, this
 * step's numbers (see PARAMS).
 */
export function forces(m, S, i0, i1) {
	const { pos, vel, wan, acc, G, gridStart, gridItems, cellOf, P } = S;
	const gx = P[0], gy = P[1], gz = P[2], rSep = P[3], rSep2 = P[4], decay = P[5], kick = P[6], t = P[7];
	const roost = [P[8], P[9], P[10]], centre = [P[11], P[12], P[13]];
	const falcon = P[14] ? { p: [P[15], P[16], P[17]] } : null;
	const V = viewBasis(m), W = m.walls, F = m.falcon;
	const nbD = new Float32Array(m.K), nbI = new Int32Array(m.K);
	for (let i = i0; i < i1; i++) {
		const px = pos[i * 3], py = pos[i * 3 + 1], pz = pos[i * 3 + 2];
		const vx = vel[i * 3], vy = vel[i * 3 + 1], vz = vel[i * 3 + 2];
		let ax = 0, ay = 0, az = 0;

		// The K nearest neighbours in the 27 surrounding cells, and separation from anyone too close.
		let n = 0, sx = 0, sy = 0, sz = 0;
		const c = cellOf[i];
		const ix = c % gx, iy = ((c / gx) | 0) % gy, iz = (c / (gx * gy)) | 0;
		for (let dz = -1; dz <= 1; dz++) {
			const zz = iz + dz;
			if (zz < 0 || zz >= gz) continue;
			for (let dy = -1; dy <= 1; dy++) {
				const yy = iy + dy;
				if (yy < 0 || yy >= gy) continue;
				for (let dx = -1; dx <= 1; dx++) {
					const xx = ix + dx;
					if (xx < 0 || xx >= gx) continue;
					const cc = (zz * gy + yy) * gx + xx;
					for (let q = gridStart[cc], e = gridStart[cc + 1]; q < e; q++) {
						const j = gridItems[q];
						if (j === i) continue;
						const ox = pos[j * 3] - px, oy = pos[j * 3 + 1] - py, oz = pos[j * 3 + 2] - pz;
						const d2 = ox * ox + oy * oy + oz * oz;
						if (d2 < rSep2 && d2 > 1e-6) {
							const d = Math.sqrt(d2), s = (1 - d / rSep) / d;
							sx -= ox * s; sy -= oy * s; sz -= oz * s;
						}
						if (n < m.K || d2 < nbD[m.K - 1]) {
							let k = n < m.K ? n++ : m.K - 1;
							while (k > 0 && nbD[k - 1] > d2) { nbD[k] = nbD[k - 1]; nbI[k] = nbI[k - 1]; k--; }
							nbD[k] = d2; nbI[k] = j;
						}
					}
				}
			}
		}
		ax += sx * m.wSep; ay += sy * m.wSep; az += sz * m.wSep;
		if (n > 0) {
			let mx = 0, my = 0, mz = 0, ux = 0, uy = 0, uz = 0, ex = 0, ez = 0;
			for (let k = 0; k < n; k++) {
				const j = nbI[k];
				const ox = pos[j * 3] - px, oy = pos[j * 3 + 1] - py, oz = pos[j * 3 + 2] - pz;
				const hd = Math.hypot(ox, oz) + 1e-6;
				mx += ox; my += oy; mz += oz;
				ex += ox / hd; ez += oz / hd;
				ux += vel[j * 3]; uy += vel[j * 3 + 1]; uz += vel[j * 3 + 2];
			}
			// Centrality (StarDisplay): the mean horizontal direction to the neighbours is long at the edge.
			const el = Math.hypot(ex, ez) / n, edge = el * el * m.wEdge / (el * n + 1e-6);
			ax += mx / n * m.wCoh + ex * edge + (ux / n - vx) * m.wAli;
			ay += my / n * m.wCoh + (uy / n - vy) * m.wAli;
			az += mz / n * m.wCoh + ez * edge + (uz / n - vz) * m.wAli;
		}
		ax += (centre[0] - px) * m.wGlobal; az += (centre[2] - pz) * m.wGlobal;

		// Led along the roost path (horizontally), capped, so the flock is led rather than pulled.
		{
			const ox = roost[0] - px, oz = roost[2] - pz;
			const d = Math.hypot(ox, oz), s = Math.min(d, m.roost.cap) / (d + 1e-6) * m.roost.w;
			ax += ox * s; az += oz * s;
		}

		// Altitude: follow the swell, and fly level.
		const [h, hx, hz] = swellAt(m, px, pz, t);
		// The swell's own slope along the bird's heading is the climb it should have.
		const climb = hx * vx + hz * vz;
		ay += (roost[1] + h - py) * m.wAlt + (climb - vy) * m.wLevel;

		// Cruise speed.
		const sp = Math.hypot(vx, vy, vz) + 1e-6;
		const ds = (m.v0 - sp) * m.wSpeed;
		ax += vx / sp * ds; ay += vy / sp * ds; az += vz / sp * ds;

		// Soft walls around the visible sky, in the viewer's frame.
		{
			const qy = py * V.up[1] + pz * V.up[2], qd = py * V.fwd[1] + pz * V.fwd[2];
			let wx = 0, wy = 0, wd = 0;
			if (px > W.x) wx = -(px - W.x); else if (px < -W.x) wx = -(px + W.x);
			if (qy > W.yTop) wy = -(qy - W.yTop); else if (qy < W.yBottom) wy = -(qy - W.yBottom);
			if (qd > W.dFar) wd = -(qd - W.dFar); else if (qd < W.dNear) wd = -(qd - W.dNear);
			ax += wx * W.w;
			ay += (wy * V.up[1] + wd * V.fwd[1]) * W.w;
			az += (wy * V.up[2] + wd * V.fwd[2]) * W.w;
		}

		// The falcon: birds near it break away from it, hard.
		if (falcon) {
			const ox = px - falcon.p[0], oy = py - falcon.p[1], oz = pz - falcon.p[2];
			const d = Math.hypot(ox, oy, oz);
			if (d < F.reach) {
				const s = (1 - d / F.reach) ** 1.5 * F.w / (d + 1e-6);
				ax += ox * s; ay += oy * s * 0.5; az += oz * s;
			}
		}

		// Individual wandering.
		wan[i * 3] = wan[i * 3] * decay + kick * G[i * 3];
		wan[i * 3 + 1] = wan[i * 3 + 1] * decay + kick * G[i * 3 + 1] * 0.4;
		wan[i * 3 + 2] = wan[i * 3 + 2] * decay + kick * G[i * 3 + 2];
		ax += wan[i * 3]; ay += wan[i * 3 + 1]; az += wan[i * 3 + 2];

		const a = Math.hypot(ax, ay, az);
		if (a > m.aMax) { const s = m.aMax / a; ax *= s; ay *= s; az *= s; }
		acc[i * 3] = ax; acc[i * 3 + 1] = ay; acc[i * 3 + 2] = az;
	}

}

export const PARAMS = 18;

const shared = (T, n) => new T(typeof SharedArrayBuffer === 'function' ? new SharedArrayBuffer(n * T.BYTES_PER_ELEMENT) : n);
const GRID = 1 << 22;  // grid cells the shared grid holds; a step that needs more runs on one thread

/**
 * The flock. `run(S)` computes the forces of one step (default: forces(m, S, 0, N) on this thread); S's arrays are
 * shared memory, so another implementation can hand slices of it to worker threads.
 */
export function createFlock(m = MODEL, seed = 7, run = null) {
	const rand = rng(seed);
	const gauss = () => {
		const u = Math.max(rand(), 1e-9), v = rand();
		return Math.sqrt(-2 * Math.log(u)) * Math.cos(TAU * v);
	};
	const N = m.N;
	const pos = shared(Float32Array, N * 3), vel = shared(Float32Array, N * 3), wan = shared(Float32Array, N * 3);
	const r0 = roostAt(m, 0);
	for (let i = 0; i < N; i++) {
		pos[i * 3] = r0[0] + gauss() * 120;
		pos[i * 3 + 1] = r0[1] + gauss() * 12;
		pos[i * 3 + 2] = r0[2] + gauss() * 90;
		vel[i * 3] = m.v0 + gauss() * 10;
		vel[i * 3 + 1] = gauss() * 4;
		vel[i * 3 + 2] = gauss() * 10;
	}

	const cell = m.rSep * (1 + m.breathe) * 1.25;
	const sharedGrid = shared(Int32Array, GRID + 1);
	const S = {
		pos, vel, wan, acc: shared(Float32Array, N * 3), G: shared(Float64Array, N * 3), P: shared(Float64Array, PARAMS),
		gridStart: sharedGrid, gridItems: shared(Int32Array, N), cellOf: shared(Int32Array, N),
	};
	const { acc, G, P, gridItems, cellOf } = S;
	const centre = [0, 0, 0];
	let t = 0;

	function step(dt) {
		let cx = 0, cy = 0, cz = 0;
		let minX = Infinity, minY = Infinity, minZ = Infinity, maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
		for (let i = 0; i < N; i++) {
			const x = pos[i * 3], y = pos[i * 3 + 1], z = pos[i * 3 + 2];
			cx += x; cy += y; cz += z;
			if (x < minX) minX = x; if (x > maxX) maxX = x;
			if (y < minY) minY = y; if (y > maxY) maxY = y;
			if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
		}
		centre[0] = cx / N; centre[1] = cy / N; centre[2] = cz / N;

		// Uniform grid, filled by counting sort.
		const gx = Math.max(1, Math.ceil((maxX - minX) / cell) + 1);
		const gy = Math.max(1, Math.ceil((maxY - minY) / cell) + 1);
		const gz = Math.max(1, Math.ceil((maxZ - minZ) / cell) + 1);
		const cells = gx * gy * gz;
		const local = cells + 1 > sharedGrid.length;
		S.gridStart = local ? new Int32Array(cells + 1) : sharedGrid;
		const gridStart = S.gridStart;
		gridStart.fill(0, 0, cells + 1);
		for (let i = 0; i < N; i++) {
			const ix = ((pos[i * 3] - minX) / cell) | 0, iy = ((pos[i * 3 + 1] - minY) / cell) | 0, iz = ((pos[i * 3 + 2] - minZ) / cell) | 0;
			const c = (iz * gy + iy) * gx + ix;
			cellOf[i] = c;
			gridStart[c + 1]++;
		}
		for (let c = 0; c < cells; c++) gridStart[c + 1] += gridStart[c];
		const fill = gridStart.slice(0, cells);
		for (let i = 0; i < N; i++) gridItems[fill[cellOf[i]]++] = i;

		const roost = roostAt(m, t);
		const rSep = m.rSep * (1 + m.breathe * Math.sin(TAU * t / m.period - m.breathePhase)), rSep2 = rSep * rSep;
		const falcon = falconAt(m, t, centre);
		const decay = Math.exp(-dt / 0.6), kick = m.noise * Math.sqrt(1 - decay * decay);
		P.set([gx, gy, gz, rSep, rSep2, decay, kick, t, ...roost, ...centre, falcon ? 1 : 0, ...(falcon ? falcon.p : [0, 0, 0])]);
		// Every bird's random kicks for this step, drawn in the order the birds are visited.
		for (let i = 0; i < N * 3; i++) G[i] = gauss();
		if (run && !local) run(S);
		else forces(m, S, 0, N);

		for (let i = 0; i < N; i++) {
			let vx = vel[i * 3] + acc[i * 3] * dt, vy = vel[i * 3 + 1] + acc[i * 3 + 1] * dt, vz = vel[i * 3 + 2] + acc[i * 3 + 2] * dt;
			const sp = Math.hypot(vx, vy, vz);
			const c = sp > m.vMax ? m.vMax / sp : sp < m.vMin ? m.vMin / sp : 1;
			vx *= c; vy *= c; vz *= c;
			vel[i * 3] = vx; vel[i * 3 + 1] = vy; vel[i * 3 + 2] = vz;
			pos[i * 3] += vx * dt; pos[i * 3 + 1] += vy * dt; pos[i * 3 + 2] += vz * dt;
		}
		t += dt;
	}

	return { N, pos, vel, centre, step, S, get t() { return t; } };
}
