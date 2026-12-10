#!/usr/bin/env node
// Runs the flock and turns it into a seamless loop. The flock is the same for every name.
//
//   node simulate.mjs <cache>        -> <cache>/loop.bin (the seamless loop, float32 x,y,z per bird per frame) and loop.json
//
// 1. Simulate WARM + RUN seconds at 25 fps (2 steps per frame) and keep RUN seconds of positions.
// 2. Everything that drives the flock repeats every PERIOD seconds, so frames a and a + PERIOD look alike.
//    Pick the a where they look most alike (2D density of what the viewer sees, plus depth).
// 3. Close the remaining gap: over the last BLEND seconds every bird glides from its own path onto the
//    path of the bird that takes its place at the start (an optimal one-to-one matching, match.py).
//    Birds look alike, so the last frame flows into the first one with nobody appearing or vanishing.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Worker } from 'node:worker_threads';
import { MODEL, createFlock, forces } from './boids.mjs';
import { project } from './sky.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const build = process.argv[2] || path.join(here, '.build');
fs.mkdirSync(build, { recursive: true });

const FPS = 25, SUB = 2;
const WARM = 12, RUN = Number(process.env.RUN ?? 40), BLEND = 2.4;
const SEED = Number(process.env.SEED ?? 7);
const L = Math.round(MODEL.period * FPS);
const B = Math.round(BLEND * FPS);
const N = MODEL.N;

// The forces of each step are split over worker threads; birds don't affect each other within a step, and the
// random kicks are drawn up front in the same order, so the flock is exactly the one a single thread computes.
const threads = Math.max(1, Math.min(8, os.availableParallelism?.() ?? os.cpus().length));
const ctrl = new Int32Array(new SharedArrayBuffer(12));
let workers = [], mine = [0, N];
function parallel(S) {
	if (!workers.length && threads > 1) {
		const cut = k => Math.round(N * k / threads);
		mine = [0, cut(1)];
		workers = Array.from({ length: threads - 1 }, (_, k) => new Worker(new URL('./flock-worker.mjs', import.meta.url), { workerData: { S, ctrl, i0: cut(k + 1), i1: cut(k + 2) } }));
	}
	Atomics.store(ctrl, 1, 0);
	Atomics.add(ctrl, 0, 1);
	Atomics.notify(ctrl, 0);
	forces(MODEL, S, mine[0], mine[1]);
	for (let done; (done = Atomics.load(ctrl, 1)) < workers.length;) Atomics.wait(ctrl, 1, done);
}
const flock = createFlock(MODEL, SEED, parallel);
const total = Math.round(RUN * FPS);
const raw = new Float32Array(total * N * 3);
const t0 = performance.now();
for (let s = 0; s < WARM * FPS * SUB; s++) flock.step(1 / (FPS * SUB));
// Start recording at a whole number of periods, so frame f has loop phase f / L.
while (Math.round(flock.t * FPS) % L !== 0) for (let s = 0; s < SUB; s++) flock.step(1 / (FPS * SUB));
const tStart = flock.t;
for (let f = 0; f < total; f++) {
	raw.set(flock.pos, f * N * 3);
	for (let s = 0; s < SUB; s++) flock.step(1 / (FPS * SUB));
}
Atomics.store(ctrl, 2, 1);
Atomics.add(ctrl, 0, 1);
Atomics.notify(ctrl, 0);
await Promise.all(workers.map(w => new Promise(r => w.once('exit', r))));
console.log(`simulated ${WARM + RUN}s of ${N} birds on ${threads} threads in ${((performance.now() - t0) / 1000).toFixed(1)}s (recording from t=${tStart.toFixed(2)})`);

// What the viewer sees: a coarse density map of the projected flock, plus mean depth.
const GX = 32, GY = 14;
function view(f) {
	const h = new Float32Array(GX * GY + 3);
	let zs = 0;
	for (let i = 0; i < N; i++) {
		const o = (f * N + i) * 3, x = raw[o], y = raw[o + 1], z = raw[o + 2];
		const [qx, qy] = project(x, y, z);
		const u = qx / 846, v = qy / 440;
		const gx = Math.min(GX - 1, Math.max(0, (u * GX) | 0)), gy = Math.min(GY - 1, Math.max(0, (v * GY) | 0));
		h[gy * GX + gx] += 1 / N;
		zs += z;
	}
	h[GX * GY] = zs / N / 400;
	return h;
}
const views = Array.from({ length: total }, (_, f) => view(f));
const dist = (a, b) => { let s = 0; for (let i = 0; i < a.length; i++) s += Math.abs(a[i] - b[i]); return s; };

let best = null;
for (let a = 0; a + L + B + 1 < total; a++) {
	// Compare across the whole blend window, not just one frame.
	let c = 0;
	for (let s = 0; s <= B; s += 6) c += dist(views[a + s], views[a + L + s]);
	if (!best || c < best.c) best = { a, c };
}
const a = best.a, b = a + L;
console.log(`best loop: frames ${a}..${b} (t=${(a / FPS).toFixed(2)}s), mismatch ${best.c.toFixed(3)}`);

// Optimal matching between the birds at the end (b + B/2) and at the start (a + B/2).
const mid = Math.floor(B / 2);
const pick = f => raw.subarray(f * N * 3, (f + 1) * N * 3);
const vel = f => { const p = pick(f - 1), n = pick(f + 1), v = new Float32Array(N * 3); for (let i = 0; i < N * 3; i++) v[i] = (n[i] - p[i]) * FPS / 2; return v; };
const io = Buffer.concat([pick(b + mid), vel(b + mid), pick(a + mid), vel(a + mid)].map(x => Buffer.from(x.slice().buffer)));
fs.writeFileSync(path.join(build, 'match-in.bin'), io);
execFileSync(process.env.PYTHON || 'python3', [path.join(here, 'match.py'), build, String(N)], { stdio: 'inherit' });
const permBuf = fs.readFileSync(path.join(build, 'match-out.bin'));
const perm = new Int32Array(permBuf.buffer.slice(permBuf.byteOffset, permBuf.byteOffset + permBuf.length));

// The loop: frames a + B .. b + B - 1. In the last B of them, bird i glides onto bird perm[i]'s path.
const loop = new Float32Array(L * N * 3);
for (let u = 0; u < L; u++) {
	const f = a + B + u;
	const dst = loop.subarray(u * N * 3, (u + 1) * N * 3);
	if (f < b) { dst.set(pick(f)); continue; }
	const s = (f - b) / B, w = s * s * s * (s * (s * 6 - 15) + 10);  // smootherstep: no jolt at either end
	const own = pick(f), other = pick(f - L);
	for (let i = 0; i < N; i++) {
		const j = perm[i];
		for (let c = 0; c < 3; c++) dst[i * 3 + c] = own[i * 3 + c] + (other[j * 3 + c] - own[i * 3 + c]) * w;
	}
}
fs.writeFileSync(path.join(build, 'loop.bin'), Buffer.from(loop.buffer));
for (const f of ['match-in.bin', 'match-out.bin']) fs.rmSync(path.join(build, f), { force: true });
// Bird i at the end is bird perm[i] at the start; the renderer needs this to take velocities across the seam.
fs.writeFileSync(path.join(build, 'loop.json'), JSON.stringify({ N, frames: L, fps: FPS, a, b, blend: B, seed: SEED, perm: Array.from(perm) }));
let moved = 0;
{
	const e = pick(b + mid), s0 = pick(a + mid);
	for (let i = 0; i < N; i++) moved += Math.hypot(e[i * 3] - s0[perm[i] * 3], e[i * 3 + 1] - s0[perm[i] * 3 + 1], e[i * 3 + 2] - s0[perm[i] * 3 + 2]);
}
console.log(`loop: ${L} frames; mean glide across the seam ${(moved / N).toFixed(1)} px`);
