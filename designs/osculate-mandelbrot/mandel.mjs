// Distance estimates for the Mandelbrot set on a grid, computed in float64 on every core.
//
//   node mandel.mjs job.json
//
// job.json: {"cx", "cy", "ux", "uy", "w", "h", "x0", "y0", "rmin", "rmax", "iter", "out"}. Sample (px, py) is
// c = (cx, cy) + (a ux - b uy, a uy + b ux) with a = px - x0 + .5 and b = y0 - py - .5: (ux, uy) is one sample
// step along x, and y points down. Writes one float32 per sample to "out": the exterior distance estimate in
// samples, 0 if the orbit didn't escape within "iter" steps, or -1 if the sample lies outside the ring
// rmin..rmax (in samples) around (x0, y0) and was skipped.
import fs from 'node:fs';
import os from 'node:os';
import { Worker, isMainThread, parentPort, workerData } from 'node:worker_threads';
import { fileURLToPath } from 'node:url';

const BAIL = 1e8;

function distance(cr, ci, iter) {
	let zr = 0, zi = 0, dr = 0, di = 0;
	for (let n = 0; n < iter; n++) {
		// dz/dc <- 2 z dz/dc + 1, then z <- z^2 + c
		const t = 2 * (zr * dr - zi * di) + 1;
		di = 2 * (zr * di + zi * dr);
		dr = t;
		const nzr = zr * zr - zi * zi + cr;
		zi = 2 * zr * zi + ci;
		zr = nzr;
		const m = zr * zr + zi * zi;
		if (m > BAIL) {
			const r = Math.sqrt(m);
			return 2 * r * Math.log(r) / Math.hypot(dr, di);
		}
	}
	return 0;
}

function rows(job, buf, y0, y1) {
	const res = new Float32Array(buf);
	const step = Math.hypot(job.ux, job.uy);
	for (let py = y0; py < y1; py++) {
		for (let px = 0; px < job.w; px++) {
			const a = px - job.x0 + .5, b = job.y0 - py - .5;
			const r = Math.hypot(a, b);
			res[py * job.w + px] = r < job.rmin || r > job.rmax ? -1
				: distance(job.cx + a * job.ux - b * job.uy, job.cy + a * job.uy + b * job.ux, job.iter) / step;
		}
	}
}

if (isMainThread) {
	const job = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
	const buf = new SharedArrayBuffer(job.w * job.h * 4);
	const n = Math.max(1, Math.min(os.cpus().length, 16));
	// Thin interleaved bands, so every worker gets a fair share of the slow rows.
	const tasks = [];
	for (let y = 0; y < job.h; y += 4) tasks.push([y, Math.min(job.h, y + 4)]);
	await Promise.all(Array.from({ length: n }, (_, k) => new Promise((resolve, reject) => {
		const w = new Worker(fileURLToPath(import.meta.url), { workerData: { job, buf, tasks: tasks.filter((_, i) => i % n === k) } });
		w.on('error', reject);
		w.on('exit', resolve);
	})));
	fs.writeFileSync(job.out, Buffer.from(buf));
} else {
	const { job, buf, tasks } = workerData;
	for (const [a, b] of tasks) rows(job, buf, a, b);
	parentPort.close();
}
